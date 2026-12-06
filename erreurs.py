"""
Repérage des erreurs d'une partie TFT, à partir des captures et de l'API Riot.

Chaque erreur (ou point fort) est un « constat » pédagogique :
    ce qui s'est passé / pourquoi c'est un problème / la correction / la capture du moment.

Catégories : Économie, Niveaux, Objets, Combat (PV et séries), Rolls, Compo.
"""

import datetime as dt
import json
import os
import re
import statistics
from collections import Counter
from pathlib import Path

import requests
from PIL import Image

import lecture_hud
from noms import Objets, champion_fr, choisir_carry, nom_trait, trait_fr, traits_principaux
from noms import trait_canonique as normaliser_trait
from styles import DESCRIPTION, FENETRE_ROLL, REPERES_NIVEAUX, style_plateau

ICI = Path(__file__).resolve().parent
FICHIER_CLE = ICI / "cle_riot.txt"
FICHIER_JOUEUR = ICI / "joueur.txt"      # votre Riot ID, ex. Pseudo#TAG
REGION = "europe"

TOLERANCE_ROUNDS = 2      # rounds de retard tolérés sur les montées de niveau
OR_DORMANT = 60           # au-delà de 50 PO, l'or ne rapporte plus d'intérêts
DEPENSE_ROLL = 20         # PO dépensés dans un round (sans monter de niveau) pour parler de « gros roll »
VERSION_LECTURE = 5       # à changer si la lecture des captures change (invalide le cache)

CATEGORIES = ["Combat", "Économie", "Niveaux", "Rolls", "Objets", "Unités", "Compo", "Duo"]


# ----------------------------- Outils -----------------------------
def stage_en_nombre(stage: str) -> int:
    """'3-2' -> 32, pour comparer facilement deux rounds."""
    a, b = stage.split("-")
    return int(a) * 10 + int(b)


def index_round(stage: str) -> int:
    """Numéro de round approximatif (3 rounds au stage 1, puis 7 par stage)."""
    a, b = (int(x) for x in stage.split("-"))
    return (3 + (a - 2) * 7 + b) if a >= 2 else b


def ecart_rounds(repere: str, quand: str) -> int:
    return index_round(quand) - index_round(repere)


def round_de_combat(stage: str) -> bool:
    """Combat contre un joueur : pas le stage 1, ni le carrousel (x-4), ni les monstres (x-7)."""
    a, b = (int(x) for x in stage.split("-"))
    return a >= 2 and b not in (4, 7)


def secondes_capture(chemin: Path) -> int:
    m = re.search(r"_(\d+)s\.jpg$", chemin.name)
    return int(m.group(1)) if m else 0


def constat(categorie, gravite, titre, quoi, pourquoi="", correction="", stage=None, capture=None):
    """gravite : 0 = point fort, 1 = à améliorer, 2 = erreur importante."""
    return {"categorie": categorie, "gravite": gravite, "titre": titre, "quoi": quoi,
            "pourquoi": pourquoi, "correction": correction, "stage": stage, "capture": capture}


# ----------------------------- Lecture des captures -----------------------------
def lire_partie(dossier: Path, icones: dict, progression=None, double_up=False) -> list:
    """Lit chaque capture (stage, or, niveau, PV, composants sur le banc). Résultat mis en cache.
    double_up : les PV lus sont ceux de l'équipe (affichage différent dans le classement)."""
    cache = dossier / "lecture.json"
    if cache.exists():
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("version") == VERSION_LECTURE:
            if double_up and not d.get("pv_double_up"):   # partie lue avant la gestion du Double Up : PV seulement
                for i, l in enumerate(d["captures"]):
                    if l.get("pv") is None:
                        try:
                            l["pv"] = lecture_hud.lire_pv(Image.open(dossier / l["capture"]), double_up=True)
                        except Exception:
                            pass
                    if progression and i % 10 == 0:
                        progression(i + 1, len(d["captures"]))
                d["pv_double_up"] = True
                cache.write_text(json.dumps(d), encoding="utf-8")
            return d["captures"]
        if d.get("version") == 4:   # lecture v4 : il ne manque que la boutique
            for l in d["captures"]:
                try:
                    l["boutique"] = lecture_hud.lire_boutique(Image.open(dossier / l["capture"]))
                except Exception:
                    l["boutique"] = None
            cache.write_text(json.dumps({"version": VERSION_LECTURE, "captures": d["captures"]}), encoding="utf-8")
            return d["captures"]
    from concurrent.futures import ThreadPoolExecutor

    from analyse import composants_sur_capture
    captures = sorted(dossier.glob("*.jpg"))

    def lire(i_c):
        i, c = i_c
        try:
            img = Image.open(c)
            img.load()
            hud = lecture_hud.lire_hud(img)
            pv = lecture_hud.lire_pv(img, double_up=double_up)
            comp = composants_sur_capture(img, icones)
        except Exception:
            return None
        try:   # traits actifs : une capture sur deux suffit (lecture plus lente)
            traits = lecture_hud.lire_traits(img) if i % 2 == 0 else None
        except Exception:
            traits = None
        try:
            boutique = lecture_hud.lire_boutique(img)
        except Exception:
            boutique = None
        return {"capture": c.name, "t": secondes_capture(c), "stage": hud["stage"], "or": hud["or"],
                "niveau": hud["niveau"], "pv": pv, "composants": dict(comp), "traits": traits, "boutique": boutique}

    # Lecture en parallèle (un moteur d'OCR par fil) : environ 6 fois plus rapide qu'une capture après l'autre.
    lectures = []
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        for i, l in enumerate(ex.map(lire, enumerate(captures))):
            if l:
                lectures.append(l)
            if progression and i % 10 == 0:
                progression(i + 1, len(captures))
    cache.write_text(json.dumps({"version": VERSION_LECTURE, "captures": lectures, "pv_double_up": double_up}),
                     encoding="utf-8")
    return lectures


def _lisser(valeurs: list) -> list:
    """Retire les lectures isolées aberrantes (erreur d'OCR) : écart > 15 avec les deux voisines."""
    propres = []
    for i, v in enumerate(valeurs):
        voisins = [valeurs[j] for j in (i - 1, i + 1) if 0 <= j < len(valeurs)]
        if voisins and all(abs(v - w) > 15 for w in voisins):
            continue
        propres.append(v)
    return propres


def chronologie(lectures: list) -> list:
    """Regroupe les lectures par round : or de fin de round, niveau, PV, composants, dépenses."""
    rounds = {}
    stage_courant = None
    for l in lectures:
        stage = l["stage"]
        # Le stage est illisible pendant certaines phases (carrousel…) : on garde le dernier lu,
        # sauf si la lecture recule (erreur d'OCR).
        if stage and (stage_courant is None or stage_en_nombre(stage) >= stage_en_nombre(stage_courant)):
            stage_courant = stage
        if not stage_courant:
            continue
        r = rounds.setdefault(stage_courant, {"stage": stage_courant, "lectures": []})
        r["lectures"].append(l)

    liste = sorted(rounds.values(), key=lambda r: stage_en_nombre(r["stage"]))
    niveau_prec, pv_prec = 0, 100
    for r in liste:
        ls = r.pop("lectures")
        r["capture"] = ls[-1]["capture"]
        niveaux = [l["niveau"] for l in ls if l["niveau"]]
        r["niveau"] = max(Counter(niveaux).most_common(1)[0][0] if niveaux else niveau_prec, niveau_prec)
        niveau_prec = r["niveau"]

        suite = [(l["or"], l["niveau"]) for l in ls if l["or"] is not None and l["or"] <= 200]
        ors = _lisser([o for o, _ in suite])
        r["or"] = ors[-1] if ors else None
        r["or_debut"] = ors[0] if ors else None
        # Dépense du round : baisses d'or entre deux lectures, sans montée de niveau (rolls + achats).
        depense = 0
        for (o1, n1), (o2, n2) in zip(suite, suite[1:]):
            if o1 in ors and o2 in ors and o2 < o1 and o1 - o2 <= 60 and (n1 == n2 or not (n1 and n2)):
                depense += o1 - o2
        r["depense"] = depense

        pvs = [l["pv"] for l in ls if l["pv"] is not None]
        pv = statistics.median(pvs) if pvs else None
        r["pv"] = int(min(pv, pv_prec)) if pv is not None else None   # les PV ne remontent pas
        if r["pv"] is not None:
            pv_prec = r["pv"]

        # Traits actifs du round : ceux vus sur au moins 40 % des lectures (écarte les moments où l'on regarde
        # le plateau d'un adversaire : le panneau affiche alors ses traits à lui), nombre le plus fréquent.
        lus = [l["traits"] for l in ls if l.get("traits")]
        vus_traits = {}
        for t in lus:
            for nom, n in t.items():
                vus_traits.setdefault(normaliser_trait(nom), []).append(n)
        r["traits"] = {}
        for nom, valeurs in vus_traits.items():
            if nom and len(valeurs) >= max(1, 0.4 * len(lus)):
                nombres = [v for v in valeurs if v]
                r["traits"][nom] = Counter(nombres).most_common(1)[0][0] if nombres else None

        # Composants sur le banc : la quantité vue sur au moins 2 lectures.
        vus = {}
        for l in ls:
            for nom, n in l["composants"].items():
                vus.setdefault(nom, []).append(n)
        r["composants"] = {nom: sorted(q, reverse=True)[1] for nom, q in vus.items() if len(q) >= 2}
    return liste


# ----------------------------- 1. Économie -----------------------------
def quetes_d_or(rounds: list) -> dict:
    """Rounds où garder beaucoup d'or sert une quête de déblocage (ex. Pyke : niveau 7 + 85 PO en fin de combat).
    Renvoie {stage: nom du champion} : rounds au bon niveau jusqu'au premier où le seuil d'or est atteint."""
    from noms import deblocages
    excuses = {}
    for cid, q in deblocages().items():
        if not q.get("or_min"):
            continue
        niveau_min = q.get("niveau_min", 1)
        candidats = [r for r in rounds if (r["niveau"] or 0) >= niveau_min and r["or"] is not None]
        atteint = next((r for r in candidats if r["or"] >= q["or_min"]), None)
        if not atteint:
            continue
        for r in candidats:
            excuses.setdefault(r["stage"], champion_fr(cid))
            if r is atteint:
                break
    return excuses


def analyse_economie(rounds: list, style: str) -> list:
    debut_roll, fin_roll, _ = FENETRE_ROLL[style]
    perdus, dormant = [], []
    quetes = quetes_d_or(rounds)
    for r in rounds:
        if r["or"] is None or r["stage"] in quetes:
            continue
        s = stage_en_nombre(r["stage"])
        roll_prevu = stage_en_nombre(debut_roll) <= s <= stage_en_nombre(fin_roll)
        danger = r["pv"] is not None and r["pv"] <= 40
        if 25 <= s <= 41 and r["or"] < 50 and not roll_prevu and not danger:
            perdus.append((r, 5 - min(5, r["or"] // 10)))
        if s >= 31 and r["or"] >= OR_DORMANT:
            dormant.append(r)
    sortie = []
    total = sum(p for _, p in perdus)
    if total >= 4:
        pire = max(perdus, key=lambda x: x[1])[0]
        exemples = ", ".join(f"{r['stage']} ({r['or']} PO)" for r, _ in perdus[:4])
        sortie.append(constat(
            "Économie", 2 if total >= 10 else 1, "Intérêts perdus",
            f"Entre 2-5 et 4-1, vous avez fini {len(perdus)} rounds sous 50 PO : {exemples}. "
            f"Environ {total} PO d'intérêts perdus.",
            "Chaque tranche de 10 PO rapporte 1 PO par round, jusqu'à 5 PO à 50 PO. Ces PO perdues, "
            "c'est un niveau ou plusieurs rolls de moins au moment décisif.",
            "Visez 50 PO au début du stage 3 et restez-y : ne dépensez que ce qui dépasse 50, "
            "sauf si vos PV deviennent critiques (moins de 40) ou si votre plan est de roll à ce moment-là.",
            pire["stage"], pire["capture"]))
    elif len([r for r in rounds if r["or"] is not None and 25 <= stage_en_nombre(r["stage"]) <= 41]) >= 4:
        sortie.append(constat("Économie", 0, "Bonne économie",
                              "Vous avez tenu vos intérêts entre 2-5 et 4-1."))
    if dormant and style not in ("Fast 9", "Fast 10"):
        r = max(dormant, key=lambda r: r["or"])
        sortie.append(constat(
            "Économie", 2 if len(dormant) >= 3 else 1, "Or qui dort",
            "Vous aviez plus de 60 PO en " + ", ".join(f"{d['stage']} ({d['or']} PO)" for d in dormant[:5]) + ".",
            "Au-delà de 50 PO, l'or ne rapporte rien de plus. Ce surplus aurait pu acheter de l'XP "
            "ou des rolls, et rendre votre plateau plus fort plus tôt.",
            "Au-dessus de 50 PO, dépensez le surplus à chaque round : l'XP en priorité si un niveau approche, "
            "sinon quelques rolls.",
            r["stage"], r["capture"]))
    if quetes:
        nom = next(iter(quetes.values()))
        etapes = list(quetes)
        sortie.append(constat("Économie", 0, f"Or gardé pour débloquer {nom}",
                              f"De {etapes[0]} à {etapes[-1]}, votre or élevé servait la quête de {nom} : "
                              "ces rounds ne sont pas comptés comme de l'or qui dort.",
                              stage=etapes[-1]))
    return sortie


# ----------------------------- 2. Niveaux -----------------------------
def analyse_niveaux(rounds: list, style: str) -> list:
    if not rounds:
        return []
    reperes = REPERES_NIVEAUX[style]
    atteint = {}
    for r in rounds:
        for n in range(1, r["niveau"] + 1):
            atteint.setdefault(n, r)
    dernier = rounds[-1]["stage"]
    retards = []
    quetes = quetes_d_or(rounds)   # ex. rester niveau 7 pour finir un combat avec 85 PO (Pyke)
    fin_quete = max(quetes, key=stage_en_nombre) if quetes else None
    for niveau, repere in reperes.items():
        r = atteint.get(niveau)
        if fin_quete and r and stage_en_nombre(repere) <= stage_en_nombre(fin_quete) \
                and ecart_rounds(fin_quete, r["stage"]) <= 2:
            continue   # monté juste après avoir fini la quête : pas un retard
        r = atteint.get(niveau)
        if r:
            ecart = ecart_rounds(repere, r["stage"])
        elif ecart_rounds(repere, dernier) > TOLERANCE_ROUNDS:
            ecart, r = ecart_rounds(repere, dernier), rounds[-1]   # jamais atteint alors que la partie a duré
        else:
            continue
        if ecart > TOLERANCE_ROUNDS:
            retards.append((niveau, repere, r, ecart, niveau in atteint))
    sortie = []
    plan = ", ".join(f"niveau {n} en {s}" for n, s in reperes.items())
    if retards:
        n, repere, r, ecart, ok = max(retards, key=lambda x: x[3])
        details = "; ".join(f"niveau {n} {'en ' + r['stage'] if ok else 'jamais atteint'} (repère {rep})"
                            for n, rep, r, _, ok in retards)
        sortie.append(constat(
            "Niveaux", 2 if ecart >= 5 else 1, "Montées de niveau en retard",
            f"En {style}, {details}.",
            "Un niveau de plus, c'est une unité de plus sur le plateau et de meilleures chances de trouver "
            "les unités chères. En retard, votre plateau est plus faible que celui des autres : vous perdez des PV.",
            f"Repères en {style} : {plan}. Préparez l'or un round avant pour pouvoir monter au bon moment.",
            r["stage"], r["capture"]))
    elif len(atteint) >= 6:
        sortie.append(constat("Niveaux", 0, "Montées de niveau dans le rythme",
                              f"Vos montées de niveau suivent les repères du {style}."))
    # Hyper roll / reroll : monter trop tôt gaspille l'or qui devait servir à roller.
    if style in ("Hyper roll", "Reroll"):
        trop_tot = 6 if style == "Hyper roll" else 7
        r = atteint.get(trop_tot)
        if r and stage_en_nombre(r["stage"]) < stage_en_nombre(FENETRE_ROLL[style][1]):
            sortie.append(constat(
                "Niveaux", 1, "Monté trop tôt pour un " + style.lower(),
                f"Niveau {trop_tot} atteint dès {r['stage']}.",
                f"En {style.lower()}, l'or doit servir à roller pour passer vos unités en 3★, pas à monter.",
                f"Restez niveau {trop_tot - 1} et rollez jusqu'à avoir vos 3★ principaux, puis montez.",
                r["stage"], r["capture"]))
    return sortie


# ----------------------------- 3. Objets qui dorment -----------------------------
def analyse_objets_banc(rounds: list, table: Objets) -> list:
    suite, meilleure = [], []
    for r in rounds:
        if stage_en_nombre(r["stage"]) < 21:
            continue
        if sum(r["composants"].values()) >= 2:
            suite.append(r)
            if len(suite) > len(meilleure):
                meilleure = list(suite)
        else:
            suite = []
    if len(meilleure) < 4:
        if len(rounds) >= 8:
            return [constat("Objets", 0, "Objets utilisés rapidement",
                            "Vos composants n'ont pas traîné sur le banc.")]
        return []
    tous = Counter()
    for r in meilleure:
        for nom, n in r["composants"].items():
            tous[nom] = max(tous[nom], n)
    noms = ", ".join(f"{table.composants.get(k, k)}" + (f" x{n}" if n > 1 else "") for k, n in tous.items())
    possibles = [table.fr(o) for o, recette in table.recettes.items()
                 if not (Counter(recette) - tous)][:3]
    debut, fin = meilleure[0], meilleure[-1]
    return [constat(
        "Objets", 2 if len(meilleure) >= 6 else 1, "Composants qui dorment sur le banc",
        f"De {debut['stage']} à {fin['stage']} ({len(meilleure)} rounds), au moins 2 composants sont restés "
        f"sur votre banc d'objets : {noms}.",
        "Un composant sur le banc ne fait rien. Construit tout de suite, il fait gagner des combats, "
        "donc des PV, et parfois une série de victoires qui rapporte de l'or.",
        ("Construisez dès que possible" + (f", par exemple {', '.join(possibles)}" if possibles else "")
         + ". Un objet « de transition » sur un tank vaut mieux que des composants qui attendent. "
           "Ne gardez qu'1 ou 2 composants pour un objet précis, et jamais plus de 2-3 rounds."),
        debut["stage"], debut["capture"])]


# ----------------------------- 4. PV et séries -----------------------------
def analyse_combat(rounds: list) -> list:
    combats = []   # (round, PV perdus) pour chaque combat contre un joueur
    for r, suivant in zip(rounds, rounds[1:]):
        if round_de_combat(r["stage"]) and r["pv"] is not None and suivant["pv"] is not None:
            combats.append((r, r["pv"] - suivant["pv"]))
    if len(combats) < 4:
        return []
    sortie = []
    # Le moment où la partie a basculé : la plus grosse perte sur 3 combats de suite.
    pire = max(range(len(combats) - 2), key=lambda i: sum(p for _, p in combats[i:i + 3]))
    perte = sum(p for _, p in combats[pire:pire + 3])
    if perte >= 25:
        r0, r1 = combats[pire][0], combats[pire + 2][0]
        or0 = r0["or_debut"] if r0["or_debut"] is not None else r0["or"]
        aide = (f"Vous aviez {or0} PO au début de cette période : il fallait les utiliser pour renforcer "
                "le plateau (monter de niveau ou roller) avant de perdre autant."
                if or0 is not None and or0 >= 30 else
                "Votre plateau était trop faible pour ce stage : il fallait le renforcer plus tôt "
                "(objets construits, niveau, unités 2★).")
        sortie.append(constat(
            "Combat", 2 if perte >= 35 else 1, f"{perte} PV perdus entre {r0['stage']} et {r1['stage']}",
            f"Entre {r0['stage']} et {r1['stage']}, vous avez perdu {perte} PV en 3 combats "
            f"({r0['pv']} → {r0['pv'] - perte} PV).",
            "Les PV sont votre « réserve de temps ». En perdre beaucoup d'un coup vous oblige ensuite "
            "à tout dépenser pour survivre, au lieu de jouer votre plan.",
            aide, r0["stage"], r0["capture"]))
    # Séries.
    serie_def, serie_vic, meilleure_def, meilleure_vic = [], [], [], []
    for r, p in combats:
        if p > 0:
            serie_def.append(r)
            serie_vic = []
        else:
            serie_vic.append(r)
            serie_def = []
        if len(serie_def) > len(meilleure_def):
            meilleure_def = list(serie_def)
        if len(serie_vic) > len(meilleure_vic):
            meilleure_vic = list(serie_vic)
    if len(meilleure_def) >= 3:
        ors = [r["or"] for r in meilleure_def if r["or"] is not None]
        if ors and sum(ors) / len(ors) < 40:
            r = meilleure_def[0]
            sortie.append(constat(
                "Combat", 1, "Série de défaites sans économie",
                f"{len(meilleure_def)} défaites de suite de {r['stage']} à {meilleure_def[-1]['stage']}, "
                f"avec en moyenne {round(sum(ors) / len(ors))} PO.",
                "Perdre exprès (loss streak) n'est rentable que si on garde son or pour les intérêts et "
                "les bonus de série. Ici, vous perdiez des PV sans mettre d'or de côté.",
                "Choisissez : soit vous assumez l'économie (rester à 50 PO et accepter de perdre), soit vous "
                "renforcez le plateau tout de suite pour couper la série.",
                r["stage"], r["capture"]))
    if len(meilleure_vic) >= 3:
        sortie.append(constat(
            "Combat", 0, "Belle série de victoires",
            f"{len(meilleure_vic)} victoires de suite de {meilleure_vic[0]['stage']} à {meilleure_vic[-1]['stage']}."))
    # Mourir avec de l'or : à 30 PV ou moins, l'or doit servir à stabiliser (sauf or gardé pour une quête).
    quetes = quetes_d_or(rounds)
    for r in rounds:
        if r["stage"] in quetes:
            continue
        if (stage_en_nombre(r["stage"]) >= 31 and r["pv"] is not None and r["pv"] <= 30
                and r["or"] is not None and r["or"] >= 40):
            sortie.append(constat(
                "Combat", 2, "PV critiques avec de l'or en banque",
                f"En {r['stage']}, vous étiez à {r['pv']} PV avec {r['or']} PO.",
                "À ce niveau de PV, chaque combat perdu peut être le dernier : l'or gardé ne sert plus à rien "
                "si vous êtes éliminé.",
                "Sous 30-40 PV, dépensez pour stabiliser : montez de niveau ou rollez pour améliorer le plateau.",
                r["stage"], r["capture"]))
            break
    return sortie


# ----------------------------- 5. Rolls -----------------------------
def analyse_rolls(rounds: list, style: str) -> list:
    rolls = [r for r in rounds if r["depense"] >= DEPENSE_ROLL]
    debut, fin, niveau_vise = FENETRE_ROLL[style]
    s_debut, s_fin = stage_en_nombre(debut), stage_en_nombre(fin)
    sortie = []
    if style.startswith("Fast"):
        tot = [r for r in rolls if stage_en_nombre(r["stage"]) < 41 and r["pv"] is not None and r["pv"] >= 70]
        if tot:
            r = tot[0]
            sortie.append(constat(
                "Rolls", 1, "Roll trop tôt sans être en danger",
                f"En {r['stage']}, vous avez dépensé environ {r['depense']} PO sans monter de niveau "
                f"(rolls et achats), alors que vous aviez {r['pv']} PV.",
                f"En {style}, l'or gardé tôt sert à monter niveau {niveau_vise} au bon moment et à roller là-bas, "
                "où les unités recherchées sont plus fréquentes. Roller tôt sans être en danger retarde tout le plan.",
                f"Gardez votre or jusqu'à {debut} (sauf si vos PV tombent sous 50), puis faites votre gros roll "
                f"au niveau {niveau_vise}.",
                r["stage"], r["capture"]))
    a_temps = [r for r in rolls if s_debut - 1 <= stage_en_nombre(r["stage"]) <= s_fin + 2]
    partie_assez_longue = rounds and stage_en_nombre(rounds[-1]["stage"]) > s_fin
    if not a_temps and partie_assez_longue:
        r = next((x for x in rounds if stage_en_nombre(x["stage"]) >= s_debut), rounds[-1])
        sortie.append(constat(
            "Rolls", 1, "Pas de gros roll au moment clé",
            f"Aucune grosse dépense repérée entre {debut} et {fin}, le moment habituel du roll en {style}.",
            f"{DESCRIPTION[style]} Sans roll à ce moment-là, votre plateau ne trouve pas ses unités clés "
            "et prend du retard sur les autres.",
            f"En {style}, prévoyez votre roll entre {debut} et {fin} (niveau {niveau_vise}) : "
            "arrivez-y avec 50 PO ou plus pour pouvoir roller franchement.",
            r["stage"], r["capture"]))
    elif a_temps:
        r = a_temps[0]
        sortie.append(constat("Rolls", 0, "Roll au bon moment",
                              f"Gros roll en {r['stage']} (environ {r['depense']} PO), dans la fenêtre "
                              f"habituelle du {style} ({debut} à {fin}).",
                              stage=r["stage"], capture=r["capture"]))
    return sortie


# ----------------------------- API Riot -----------------------------
def ma_partie(dossier: Path):
    """Retrouve la partie de l'API Riot qui correspond à l'enregistrement. Renvoie (participant, info) ou None."""
    if not (FICHIER_CLE.exists() and FICHIER_JOUEUR.exists()):
        return None
    cache = dossier / "riot.json"
    if cache.exists():
        d = json.loads(cache.read_text(encoding="utf-8"))
        return d["moi"], d["info"]
    from stats_riot import LimiteurRiot  # gère les limites de requêtes et les réessais
    api = LimiteurRiot(FICHIER_CLE.read_text(encoding="utf-8-sig").strip())
    nom, _, tag = FICHIER_JOUEUR.read_text(encoding="utf-8-sig").strip().partition("#")
    base = f"https://{REGION}.api.riotgames.com"
    try:
        puuid = api.get(f"{base}/riot/account/v1/accounts/by-riot-id/{nom}/{tag}")["puuid"]
    except requests.HTTPError as e:
        raise RuntimeError(f"Riot ID introuvable ({e.response.status_code}). Vérifiez joueur.txt (Pseudo#TAG).")
    debut_enregistrement = dt.datetime.strptime(dossier.name, "partie_%Y-%m-%d_%H-%M-%S")
    ids = api.get(f"{base}/tft/match/v1/matches/by-puuid/{puuid}/ids", count=10)
    for m in ids:
        info = api.get(f"{base}/tft/match/v1/matches/{m}")["info"]
        # game_datetime correspond à la fin de la partie (pas au début).
        fin = dt.datetime.fromtimestamp(info["game_datetime"] / 1000)
        debut = fin - dt.timedelta(seconds=info.get("game_length", 0))
        if debut - dt.timedelta(minutes=5) <= debut_enregistrement <= fin:
            moi = next(p for p in info["participants"] if p["puuid"] == puuid)
            cache.write_text(json.dumps({"moi": moi, "info": info}), encoding="utf-8")
            return moi, info
    return None


def decrire_plateau(p: dict, table: Objets) -> dict:
    unites = p.get("units", [])
    carry = choisir_carry(unites, table) if unites else None
    traits = traits_principaux(p, 3)
    return {
        "traits": [f"{trait_fr(nom_trait(t['name']))} {t.get('num_units', '')}".strip() for t in traits],
        "traits_principaux": sorted(nom_trait(t["name"]) for t in traits[:2]),
        "carry": champion_fr(carry["character_id"]) if carry else None,
        "carry_etoiles": carry.get("tier", 1) if carry else None,
        "carry_objets": [table.fr(n) for n in (table.nom(i) for i in carry.get("itemNames", [])) if n] if carry else [],
        "unites": sorted(({"id": u["character_id"], "nom": champion_fr(u["character_id"]), "etoiles": u.get("tier", 1),
                           "cout": u.get("rarity", 0) + 1, "carry": u is carry,
                           "objets": [table.fr(n) for n in (table.nom(i) for i in u.get("itemNames", [])) if n]}
                          for u in unites), key=lambda u: (-u["carry"], u["cout"])),
    }


# ----------------------------- 6. Compo contestée -----------------------------
def analyse_contest(moi: dict, info: dict, table: Objets) -> list:
    mon = decrire_plateau(moi, table)
    rivaux = []
    for p in info.get("participants", []):
        if p["puuid"] == moi["puuid"] or meme_equipe(moi, p):
            continue
        autre = decrire_plateau(p, table)
        if (autre["traits_principaux"] == mon["traits_principaux"]
                or (mon["carry"] and autre["carry"] == mon["carry"])):
            rivaux.append((p.get("riotIdGameName", "?"), p["placement"], autre))
    if len(rivaux) < 2:
        return []
    liste = ", ".join(f"{n} ({pl}e, carry {a['carry']})" for n, pl, a in rivaux)
    return [constat(
        "Compo", 2 if len(rivaux) >= 3 else 1, "Compo contestée",
        f"{len(rivaux)} autres joueurs jouaient la même compo ou le même carry : {liste}.",
        "Les unités sont partagées entre les joueurs. À plusieurs sur les mêmes champions, chacun a moins "
        "de chances de les passer 2★ ou 3★.",
        "Regardez les plateaux adverses (scout) vers 2-5 et 3-2. Si 2 joueurs jouent déjà votre compo, "
        "pivotez vers une compo proche qui utilise les mêmes objets (voir les compos conseillées).")]


# ----------------------------- 7. Choix de compo -----------------------------
def analyse_composition(moi: dict, composants: Counter, table: Objets, conseillees: list) -> list:
    mon = decrire_plateau(moi, table)
    sortie = []
    utilises = Counter()
    for u in moi.get("units", []):
        for i in u.get("itemNames", []):
            nom = table.nom(i)
            if nom:
                utilises.update(table.recettes[nom])
            elif table.composant(i):
                utilises[table.composant(i)] += 1
    inutilises = composants - utilises
    if inutilises:
        sortie.append(constat(
            "Objets", 1, "Composants du début inutilisés",
            "On ne retrouve pas ces composants du début dans les objets du plateau final : "
            + ", ".join(f"{table.composants.get(k, k)}" + (f" x{v}" if v > 1 else "") for k, v in inutilises.items())
            + ".",
            "Les composants du début de partie orientent la compo : s'ils ne servent pas, "
            "c'est souvent le signe d'une compo choisie sans tenir compte de ses objets.",
            "Choisissez une compo dont les objets clés se construisent avec vos premiers composants "
            "(voir les compos conseillées)."))
    if conseillees:
        rang = next((i for i, c in enumerate(conseillees, 1)
                     if sorted(c["compo"].get("traits", [])) == mon["traits_principaux"]), None)
        meilleure = conseillees[0]["compo"]
        if rang and rang <= 3:
            sortie.append(constat("Compo", 0, "Bon choix de compo",
                                  f"Votre compo arrive {rang}{'re' if rang == 1 else 'e'} des compos conseillées "
                                  "pour vos composants du début."))
        else:
            ou = (f"arrive seulement {rang}e des {len(conseillees)} compos conseillées" if rang
                  else f"ne fait pas partie des {len(conseillees)} compos conseillées")
            sortie.append(constat(
                "Compo", 1, "Compo peu adaptée à vos objets",
                f"Votre compo ({' '.join(mon['traits_principaux'])}) {ou} pour vos composants du début.",
                "Une compo qui colle à vos premiers objets se renforce dès le stage 2 ; une compo qui n'en "
                "profite pas démarre en retard.",
                f"La meilleure option était {meilleure['nom']} ({meilleure['style']}, place moyenne "
                f"{meilleure['place_moy']:.2f}). Regardez vos composants vers 2-1 et choisissez une direction."))
    return sortie


# ----------------------------- 8. Vos unités -----------------------------
def compo_de_reference(moi: dict, compos: list, table: Objets):
    """La compo des stats qui correspond à votre partie : mêmes 2 traits principaux, sinon le plus d'unités en commun."""
    if not moi or not compos:
        return None
    mon = decrire_plateau(moi, table)
    mes_ids = {u["id"] for u in mon["unites"]}
    memes = [c for c in compos if sorted(c.get("traits", [])) == mon["traits_principaux"]]
    if memes:
        return max(memes, key=lambda c: c["plateaux"])
    def communs(c):
        return len(mes_ids & {u["id"] for u in c.get("plateau", [])})
    meilleure = max(compos, key=communs)
    return meilleure if communs(meilleure) >= 4 else None


def boutiques(lectures: list) -> list:
    """Boutiques successives lues sur les captures : [{stage, capture, unites: [noms], achats: [noms]}].
    Nouvelle boutique quand au moins 3 cases changent (relance ou nouveau round).
    Achat : une case passe d'une unité à vide pendant que les autres cases ne bougent pas."""
    from noms import champion_canonique
    sortie, stage = [], None
    precedente = None
    for l in lectures:
        stage = l.get("stage") or stage
        b = l.get("boutique")
        if not b or None in b:
            continue
        cases = [champion_canonique(x) if x else "" for x in b]
        if all(c == "" for c in cases):        # boutique fermée (carrousel…)
            continue
        if precedente is None or sum(1 for a, c in zip(precedente, cases) if c and a != c) >= 3:
            sortie.append({"stage": stage, "capture": l["capture"], "unites": [c for c in cases if c], "achats": []})
        else:
            for a, c in zip(precedente, cases):
                if a and c == "" and a in sortie[-1]["unites"] and \
                        sortie[-1]["achats"].count(a) < sortie[-1]["unites"].count(a):
                    sortie[-1]["achats"].append(a)
        precedente = cases
    return sortie


def suivi_boutique(liste_boutiques: list, plateau_ref: dict) -> list:
    """Pour chaque unité clé de la compo : dans combien de boutiques elle est sortie, combien de fois achetée."""
    sortie = []
    for u in sorted(plateau_ref.values(), key=lambda u: -u["part"]):
        vues = [b for b in liste_boutiques if u["nom"] in b["unites"]]
        achats = sum(b["achats"].count(u["nom"]) for b in liste_boutiques)
        sortie.append({"id": u["id"], "nom": u["nom"], "cout": u["cout"], "part": u["part"], "carry": u.get("carry"),
                       "vues": len(vues), "achats": achats,
                       "stages": sorted({b["stage"] for b in vues if b["stage"]}, key=stage_en_nombre),
                       "premiere": vues[0]["stage"] if vues else None,
                       "capture": vues[-1]["capture"] if vues else None})
    return sortie


def analyse_unites(moi: dict, rounds: list, ref: dict, table: Objets, liste_boutiques=None):
    """Compare vos traits à chaque niveau (captures) et votre plateau final (API) à la compo de référence.
    Renvoie (données pour l'onglet « Vos unités », constats)."""
    from noms import deblocages
    mon = decrire_plateau(moi, table)
    plateau_ref = {u["id"]: u for u in ref.get("plateau", [])}
    mes = {u["id"]: u for u in mon["unites"]}
    manquants = [{**u, "quete": deblocages().get(i, {}).get("condition")}
                 for i, u in plateau_ref.items() if i not in mes and u["part"] >= 60]
    communs = [u for i, u in mes.items() if i in plateau_ref]
    traits_ref = set(ref.get("traits_fr", []))
    hors = [u for i, u in mes.items() if i not in plateau_ref]
    carry_ref = next((plateau_ref[i] for i in ref.get("carrys_ids", []) if i in plateau_ref), None)
    mon_carry = next((u for u in mon["unites"] if u.get("carry")), None)

    # Progression des traits, niveau par niveau.
    progression = []
    for etape in ref.get("niveaux", []):
        niveau = etape["niveau"]
        a_ce_niveau = [r for r in rounds if r["niveau"] == niveau and r.get("traits")]
        if not a_ce_niveau:
            progression.append({"niveau": niveau, "stage": None, "vise": etape["traits_cles"], "vous": None,
                                "unites": etape["unites"], "verdict": "non atteint" if not any(
                                    (r["niveau"] or 0) >= niveau for r in rounds) else "non lu"})
            continue
        r = a_ce_niveau[-1]          # fin de ce niveau : le plateau le plus abouti
        vous = {t: r["traits"].get(t) for t in etape["traits_cles"]}
        ecarts = {t: n - (vous.get(t) or 0) for t, n in etape["traits_cles"].items()}
        retard = sum(max(0, e) for e in ecarts.values())
        progression.append({"niveau": niveau, "stage": r["stage"], "capture": r["capture"],
                            "vise": etape["traits_cles"], "vous": vous, "autres": {
                                t: n for t, n in r["traits"].items() if t not in etape["traits_cles"] and n},
                            "unites": etape["unites"], "retard": retard,
                            "verdict": "ok" if retard <= 1 else "en retard"})

    donnees = {
        "reference": {"nom": ref["nom"], "style": ref.get("style"), "place_moy": ref.get("place_moy")},
        "communs": [u["nom"] for u in communs],
        "manquants": manquants,
        "hors_compo": [u["nom"] for u in hors],
        "mon_carry": mon_carry and {"nom": mon_carry["nom"], "objets": mon_carry["objets"]},
        "carry_ref": carry_ref and {"nom": carry_ref["nom"], "objets": carry_ref["objets"]},
        "progression": progression,
        "boutique": suivi_boutique(liste_boutiques, plateau_ref) if liste_boutiques else None,
        "nb_boutiques": len(liste_boutiques or []),
    }

    constats = []
    if donnees["boutique"]:
        ratees = [s for s in donnees["boutique"]
                  if s["nom"] in {u["nom"] for u in manquants} and s["vues"] >= 2 and s["achats"] == 0]
        if ratees:
            s = ratees[0]
            constats.append(constat(
                "Unités", 2 if s["vues"] >= 4 or len(ratees) >= 2 else 1, "Unités clés vues en boutique sans être achetées",
                "Dans votre boutique sans être achetées : "
                + " ; ".join(f"{x['nom']} {x['vues']} fois ({', '.join(x['stages'][:4])})" for x in ratees[:3])
                + ". Ces unités manquaient pourtant à votre plateau final.",
                "Chaque unité clé achetée tôt, c'est un trait de plus et une étoile plus proche. La laisser passer, "
                "c'est devoir la retrouver plus tard en rollant, avec de l'or en moins.",
                f"Quand une unité de {ref['nom']} sort, achetez-la (même pour le banc), surtout "
                + " et ".join(x["nom"] for x in ratees[:2]) + ".",
                s["stages"][0] if s["stages"] else None, s["capture"]))
        jamais = [s["nom"] for s in donnees["boutique"] if s["nom"] in {u["nom"] for u in manquants} and s["vues"] == 0]
        if jamais:
            donnees["jamais_vues"] = jamais
    en_retard = [p for p in progression if p["verdict"] == "en retard" and p["niveau"] >= 5]
    if len(en_retard) >= 2:
        p = en_retard[0]
        manque = ", ".join(f"{t} {p['vous'].get(t) or 0}/{n}" for t, n in p["vise"].items() if (p["vous"].get(t) or 0) < n)
        constats.append(constat(
            "Unités", 2 if len(en_retard) >= 3 else 1, "Traits de la compo en retard",
            f"À partir du niveau {p['niveau']} ({p['stage']}), vos traits clés étaient en dessous du plateau conseillé "
            f"pour {ref['nom']} : {manque}. {len(en_retard)} niveaux concernés.",
            "Les traits actifs font la force du plateau. Avec des traits en retard, vous jouez avec un plateau "
            "plus faible que prévu à ce niveau, et vous perdez des PV.",
            "À chaque niveau, regardez l'onglet « Vos unités » : achetez en priorité les unités qui complètent les "
            "traits de votre compo, quitte à vendre des unités hors compo.",
            p["stage"], p.get("capture")))
    elif sum(1 for p in progression if p["verdict"] == "ok") >= 3:
        constats.append(constat("Unités", 0, "Traits de la compo au rendez-vous",
                                "À chaque niveau lu, vos traits clés suivaient le plateau conseillé."))
    a_acheter = [u for u in manquants if not u["quete"]]
    a_debloquer = [u for u in manquants if u["quete"]]
    if len(a_acheter) >= 2:
        constats.append(constat(
            "Unités", 1, "Unités clés absentes du plateau final",
            f"Il manquait {', '.join(u['nom'] for u in a_acheter)} (présentes dans au moins 60 % des plateaux "
            f"de {ref['nom']})."
            + (f" {', '.join(u['nom'] for u in a_debloquer)} manquai{'en' if len(a_debloquer) > 1 else ''}t aussi, mais "
               "se débloque par une quête : ce n'est pas compté comme une erreur." if a_debloquer else ""),
            "Ces unités portent les traits ou le rôle (tank, carry) qui font marcher la compo.",
            "Gardez de l'or pour les trouver en fin de partie (roll au bon niveau), et remplacez les unités hors compo."))
    for u in a_debloquer:
        constats.append(constat("Unités", 0, f"{u['nom']} : champion à débloquer",
                                f"{u['nom']} fait partie de {ref['nom']} mais se débloque par une quête "
                                f"({u['quete']}). Son absence n'est pas une erreur d'achat."))
    if carry_ref and mon_carry and carry_ref["nom"] != mon_carry["nom"] and ref.get("carrys_ids"):
        noms_ref = [champion_fr(i) for i in ref["carrys_ids"]]
        quete = deblocages().get(mon_carry["id"])
        if mon_carry["nom"] not in noms_ref and quete:
            constats.append(constat(
                "Unités", 0, f"Carry débloqué par quête : {mon_carry['nom']}",
                f"Vos objets étaient sur {mon_carry['nom']}, débloqué par sa quête ({quete['condition']}). "
                f"La compo met d'habitude ses objets sur {' ou '.join(noms_ref)} : c'est un choix, pas une erreur."))
        elif mon_carry["nom"] not in noms_ref:
            constats.append(constat(
                "Unités", 1, "Carry inhabituel pour cette compo",
                f"Vos objets étaient sur {mon_carry['nom']}, alors que la compo met d'habitude ses objets sur "
                f"{' ou '.join(noms_ref)}.",
                "Le carry est l'unité qui inflige les dégâts : ses objets décident des combats.",
                f"Mettez les objets offensifs sur {noms_ref[0]}"
                + (f" ({', '.join(carry_ref['objets'])})" if carry_ref["objets"] else "") + "."))
    return donnees, constats


# ----------------------------- 9. Carry : objets, étoiles, rolls -----------------------------
def _consecutifs(indices: list) -> list:
    """[2,3,4,7,8] -> [[2,3,4],[7,8]]"""
    groupes = []
    for i in indices:
        if groupes and i == groupes[-1][-1] + 1:
            groupes[-1].append(i)
        else:
            groupes.append([i])
    return groupes


def objets_du_carry(rounds: list, ref: dict, moi: dict, table: Objets):
    """Objets habituels du carry de la compo : depuis quand vous aviez la recette sur le banc sans la construire."""
    plateau = {u["id"]: u for u in ref.get("plateau", [])}
    carry = next((plateau[i] for i in ref.get("carrys_ids", []) if i in plateau), None)
    if not carry or not carry.get("objets"):
        return None, []
    vers_anglais = {o["fr"]: nom for nom, o in table.objets.items()}
    construits = {table.fr(n) for u in moi.get("units", []) for n in (table.nom(i) for i in u.get("itemNames", [])) if n}
    donnees, constats = [], []
    for fr in carry["objets"]:
        en = vers_anglais.get(fr)
        if not en:
            continue
        recette = Counter(table.recettes[en])
        possibles = [i for i, r in enumerate(rounds)
                     if stage_en_nombre(r["stage"]) >= 21 and not (recette - Counter(r.get("composants", {})))]
        attente = max(_consecutifs(possibles), key=len, default=[])
        d = {"objet": fr, "recette": [table.composants.get(c, c) for c in table.recettes[en]],
             "possible_des": rounds[possibles[0]]["stage"] if possibles else None,
             "attente": len(attente), "de": rounds[attente[0]]["stage"] if attente else None,
             "a": rounds[attente[-1]]["stage"] if attente else None,
             "capture": rounds[attente[0]]["capture"] if attente else None,
             "construit": fr in construits}
        donnees.append(d)
    pire = max(donnees, key=lambda d: d["attente"], default=None)
    if pire and pire["attente"] >= 3:
        constats.append(constat(
            "Objets", 2 if pire["attente"] >= 5 else 1, "Objet clé du carry pas construit",
            f"{' + '.join(pire['recette'])} étaient sur votre banc de {pire['de']} à {pire['a']} ({pire['attente']} rounds) : "
            f"de quoi faire {pire['objet']}, un objet habituel de {carry['nom']} dans {ref['nom']}.",
            "L'objet clé du carry, c'est ce qui fait gagner les combats du milieu de partie. Attendre, c'est perdre "
            "des PV pour rien : l'objet ne change pas de recette.",
            f"Dès que vous avez {' + '.join(pire['recette'])}, construisez {pire['objet']} et posez-le sur votre carry "
            f"(ou sur une unité qui le portera en attendant).",
            pire["de"], pire["capture"]))
    return {"carry": carry["nom"], "objets": donnees}, constats


def etoiles_du_carry(moi: dict, ref: dict, liste_boutiques: list, style: str, table: Objets):
    """Étoiles de fin de votre carry (API), copies vues et achetées en boutique, et objectif selon le style."""
    mon = decrire_plateau(moi, table)
    carry = next((u for u in mon["unites"] if u.get("carry")), None)
    if not carry:
        return None, []
    vues = [b for b in liste_boutiques if carry["nom"] in b["unites"]]
    copies_vues = sum(b["unites"].count(carry["nom"]) for b in liste_boutiques)
    achats, cumul, deux = 0, 0, None
    for b in liste_boutiques:
        cumul += b["achats"].count(carry["nom"])
        if cumul >= 3 and not deux:
            deux = b["stage"]
    achats = cumul
    reroll = style in ("Hyper roll", "Reroll")
    cible = 3 if reroll else 2
    quand = FENETRE_ROLL[style][1]
    d = {"nom": carry["nom"], "id": carry["id"], "cout": carry["cout"], "etoiles": carry["etoiles"], "cible": cible,
         "quand": quand, "copies_vues": copies_vues, "boutiques": len(vues), "achats": achats,
         "deux_etoiles_vers": deux, "premiere": vues[0]["stage"] if vues else None}
    constats = []
    if carry["etoiles"] < cible:
        constats.append(constat(
            "Unités", 2 if carry["etoiles"] <= cible - 2 or (reroll and carry["cout"] == 1) else 1,
            f"Carry {carry['etoiles']}★ au lieu de {cible}★",
            f"Votre carry {carry['nom']} a fini {carry['etoiles']}★. En {style}, il doit être {cible}★ vers {quand}. "
            f"Copies vues dans votre boutique : {copies_vues} (au moins), achats repérés : {achats}.",
            "Chaque étoile double à peu près la force d'une unité : un carry qui n'a pas ses étoiles "
            "ne peut pas porter le plateau, même avec les bons objets.",
            (f"En {style.lower()}, rollez à niveau {FENETRE_ROLL[style][2]} entre {FENETRE_ROLL[style][0]} et {quand} "
             f"jusqu'à avoir {carry['nom']} 3★, et gardez toutes ses copies sur le banc." if reroll else
             f"Gardez les copies de {carry['nom']} sur le banc dès le début, et faites votre gros roll "
             f"niveau {FENETRE_ROLL[style][2]} pour le passer 2★."),
            vues[-1]["stage"] if vues else None, vues[-1]["capture"] if vues else None))
    else:
        constats.append(constat("Unités", 0, f"Carry {carry['etoiles']}★ comme prévu",
                                f"{carry['nom']} a fini {carry['etoiles']}★, l'objectif du {style}."))
    return d, constats


def efficacite_rolls(rounds: list, liste_boutiques: list, ref: dict, moi: dict, style: str, table: Objets):
    """Pour chaque gros roll : or dépensé, niveau, boutiques vues, unités de la compo trouvées et prises."""
    cles = {u["nom"]: u for u in ref.get("plateau", []) if u["part"] >= 60}
    finales = {u["nom"] for u in decrire_plateau(moi, table)["unites"]}
    niveau_vise = int(FENETRE_ROLL[style][2])
    donnees = []
    for r in rounds:
        if r["depense"] < DEPENSE_ROLL:
            continue
        bs = [b for b in liste_boutiques if b["stage"] == r["stage"]]
        vues = Counter(n for b in bs for n in b["unites"] if n in cles)
        prises = Counter(n for b in bs for n in b["achats"] if n in cles)
        donnees.append({"stage": r["stage"], "depense": r["depense"], "niveau": r["niveau"], "boutiques": len(bs),
                        "vues": dict(vues), "prises": dict(prises), "capture": r["capture"],
                        "laissees": [n for n in vues if n not in prises and n not in finales]})
    constats = []
    gros = [d for d in donnees if d["depense"] >= 25]
    for d in gros:
        if d["laissees"]:
            constats.append(constat(
                "Rolls", 1, "Unités de la compo laissées pendant un roll",
                f"En {d['stage']}, vous avez dépensé environ {d['depense']} PO (niveau {d['niveau']}). "
                f"Passées dans la boutique sans être prises : {', '.join(d['laissees'])}, absentes de votre plateau final.",
                "Un roll sert justement à trouver ces unités : en laisser passer, c'est payer le roll sans en profiter.",
                "Avant de roller, listez les unités qui vous manquent (onglet Vos unités) et prenez-les dès qu'elles sortent.",
                d["stage"], d["capture"]))
            break
    from noms import deblocages
    chers = [u for u in cles.values() if u["cout"] >= 4 and u["nom"] not in finales and u["id"] not in deblocages()]
    for d in gros:
        if chers and d["niveau"] and d["niveau"] < 8 and style.startswith("Fast"):
            constats.append(constat(
                "Rolls", 1, "Roll à un niveau trop bas pour vos unités chères",
                f"En {d['stage']}, gros roll (environ {d['depense']} PO) au niveau {d['niveau']}, alors qu'il vous manquait "
                f"{', '.join(u['nom'] for u in chers)} ({chers[0]['cout']} PO).",
                "Les unités à 4 et 5 PO sortent très rarement avant le niveau 8 : rouler plus bas use l'or pour rien.",
                f"En {style}, gardez l'or jusqu'au niveau {niveau_vise}, puis rollez là-bas.",
                d["stage"], d["capture"]))
            break
    return donnees, constats


# ----------------------------- Synthèse -----------------------------
def notes(constats: list) -> dict:
    """Une note par catégorie : 'vert', 'orange' ou 'rouge' (None si rien de mesuré)."""
    sortie = {}
    for cat in CATEGORIES:
        g = [c["gravite"] for c in constats if c["categorie"] == cat]
        sortie[cat] = None if not g else ("rouge" if max(g) == 2 else "orange" if max(g) == 1 else "vert")
    return sortie


def axe_de_progres(constats: list):
    erreurs = [c for c in constats if c["gravite"] > 0]
    if not erreurs:
        return None
    return max(erreurs, key=lambda c: (c["gravite"], -CATEGORIES.index(c["categorie"])))


def mon_style(moi, table) -> str:
    return style_plateau(moi, table) if moi else "Fast 8"


# ----------------------------- Premier augment (lu sur les captures) -----------------------------
FIN_PREMIER_AUGMENT_S = 480   # le 1er choix d'augment a lieu dans les premières minutes


def premier_augment(dossier: Path, lectures: list) -> dict | None:
    """Le 1er augment : les 3 proposés (noms lus sur l'écran de choix) et celui choisi, reconnu en comparant
    l'icône qui apparaît ensuite au-dessus du plateau aux icônes des 3 cartes. Résultat mis en cache
    (augment.json) ; « choisi_par_vous » garde une correction faite dans l'application."""
    import augments
    cache = dossier / "augment.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8")) or None
    proposes = cartes = capture = None
    scores, apres = [], 0
    for l in lectures:
        if l["t"] > FIN_PREMIER_AUGMENT_S and not proposes:
            break
        try:
            img = Image.open(dossier / l["capture"])
            noms = lecture_hud.ecran_augments(img)
        except Exception:
            continue
        if noms:
            if scores:   # 2e écran de choix : on s'arrête
                break
            proposes, cartes, capture = noms, lecture_hud.icones_cartes(img), l["capture"]
            continue
        if proposes:
            apres += 1
            sig = lecture_hud.icone_augment_unique(img)
            if sig is not None:
                scores.append([float((c * sig).sum()) if c is not None else -1 for c in cartes])
            if apres >= 20 or len(scores) >= 6:
                break
    if not proposes:
        cache.write_text("null", encoding="utf-8")
        return None
    moy = [round(sum(s[i] for s in scores) / len(scores), 3) for i in range(3)] if scores else [None] * 3
    choisi, sur = None, False
    if scores:
        ordre = sorted(range(3), key=lambda i: -moy[i])
        choisi = ordre[0]
        sur = moy[ordre[0]] >= 0.35 and moy[ordre[0]] - moy[ordre[1]] >= 0.12
    d = {"proposes": [augments.trouver(n) or {"nom": n} for n in proposes], "scores": moy,
         "choisi": choisi, "sur": sur, "capture": capture}
    cache.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def augment_retenu(d: dict | None):
    """L'augment choisi (correction de l'utilisateur en priorité), ou None si inconnu / douteux."""
    if not d:
        return None
    i = d.get("choisi_par_vous", d["choisi"] if d.get("sur") else None)
    return d["proposes"][i] if i is not None and 0 <= i < len(d["proposes"]) else None


def analyse_premier_augment(aug: dict | None, moi: dict | None, table: Objets) -> list:
    """Le 1er augment lié à un trait : la compo finale l'a-t-elle exploité ?"""
    if not aug or not aug.get("traits") or not moi:
        return []
    mes_traits = {trait_fr(nom_trait(t["name"])) for t in moi.get("traits", []) if t.get("tier_current", 0) > 0}
    lies = [t for t in aug["traits"] if t in mes_traits]
    if lies:
        return [constat("Compo", 0, "Premier augment exploité",
                        f"Votre 1er augment, {aug['nom']}, renforçait {', '.join(aug['traits'])} : "
                        f"votre compo finale jouait bien {', '.join(lies)}.")]
    return [constat(
        "Compo", 1, "Premier augment pas exploité",
        f"Votre 1er augment, {aug['nom']}, renforçait {', '.join(aug['traits'])}, "
        "mais ce trait n'était pas actif dans votre compo finale.",
        "Le 1er augment est souvent le plus gros bonus de la partie. Un augment de trait abandonné, "
        "c'est un bonus perdu pour toute la partie.",
        f"Dès le 1er augment, orientez votre compo de départ vers {', '.join(aug['traits'])} "
        "(voir les compos conseillées), ou prenez un augment plus général si vous ne comptez pas jouer ce trait.")]


# ----------------------------- Double Up -----------------------------
def est_double_up(info: dict | None) -> bool:
    return bool(info) and (info.get("queue_id") == 1160 or "pairs" in str(info.get("tft_game_type", "")).lower())


def meme_equipe(a: dict, b: dict) -> bool:
    return a.get("partner_group_id") is not None and a.get("partner_group_id") == b.get("partner_group_id")


def valeur_plateau(p: dict) -> int:
    """Force approximative d'un plateau : coût de chaque unité x copies (1★ = 1, 2★ = 3, 3★ = 9)."""
    return sum((u.get("rarity", 0) + 1) * 3 ** (u.get("tier", 1) - 1) for u in p.get("units", []))


def _joueur_duo(p: dict, table: Objets) -> dict:
    plateau = decrire_plateau(p, table)
    return {"nom": p.get("riotIdGameName") or "?", "placement": p["placement"], "niveau": p.get("level"),
            "degats": p.get("total_damage_to_players"), "dernier_round": p.get("last_round"),
            "valeur": valeur_plateau(p), **plateau}


def analyse_double_up(moi: dict, info: dict, table: Objets):
    """Partie Double Up : résultat de l'équipe, plateau du partenaire, unités partagées, équilibre du duo.
    Renvoie (duo, constats)."""
    partenaire = next((p for p in info["participants"] if p is not moi and meme_equipe(moi, p)), None)
    equipes = {}
    for p in info["participants"]:
        equipes.setdefault(p.get("partner_group_id"), []).append(p)
    classement = sorted(equipes.values(), key=lambda ps: min(p["placement"] for p in ps))
    duo = {
        "equipe_place": (moi["placement"] + 1) // 2, "nb_equipes": len(classement),
        "moi": _joueur_duo(moi, table), "partenaire": partenaire and _joueur_duo(partenaire, table),
        "equipes": [{"place": i, "vous": any(p is moi for p in ps),
                     "joueurs": [{k: j[k] for k in ("nom", "placement", "niveau", "traits", "carry")}
                                 for j in (_joueur_duo(p, table) for p in sorted(ps, key=lambda p: p["placement"]))]}
                    for i, ps in enumerate(classement, 1)],
        "communes": [],
    }
    if not partenaire:
        return duo, []
    sortie = []
    mes_ids = {u["character_id"] for u in moi.get("units", [])}
    ses_ids = {u["character_id"] for u in partenaire.get("units", [])}
    communes = sorted(champion_fr(c) for c in mes_ids & ses_ids)
    duo["communes"] = communes
    m, s = duo["moi"], duo["partenaire"]
    if m["carry"] and m["carry"] == s["carry"]:
        sortie.append(constat(
            "Duo", 2, "Même carry que votre partenaire",
            f"Vous et {s['nom']} jouiez tous les deux {m['carry']} en carry.",
            "Les deux partenaires piochent dans le même stock d'unités : à deux sur le même carry, "
            "chacun a deux fois moins de chances de le passer 2★ ou 3★, et vous vous disputez les mêmes objets.",
            "Mettez-vous d'accord tôt (vers 2-1) : un carry chacun, sur des traits différents."))
    if len(communes) >= 3:
        sortie.append(constat(
            "Duo", 2 if len(communes) >= 5 else 1, "Unités en commun avec votre partenaire",
            f"{len(communes)} unités en commun sur vos plateaux finaux : {', '.join(communes)}.",
            "Chaque copie prise par votre partenaire en est une de moins pour vous : vos plateaux montent "
            "moins vite en étoiles. Et deux compos proches perdent contre les mêmes adversaires.",
            "Jouez des compos qui ne partagent presque pas d'unités. Envoyez-vous plutôt les unités "
            "dont l'autre a besoin (cadeaux, portail du partenaire)."))
    elif len(communes) <= 1 and not set(m["traits_principaux"]) & set(s["traits_principaux"]):
        sortie.append(constat("Duo", 0, "Compos complémentaires",
                              f"Vos plateaux et celui de {s['nom']} ne partageaient presque aucune unité : "
                              "pas de concurrence entre vous."))
    if m["valeur"] and s["valeur"]:
        r = m["valeur"] / s["valeur"]
        if r < 0.7:
            sortie.append(constat(
                "Duo", 1, "Plateau plus faible que celui de votre partenaire",
                f"Plateau final : {m['valeur']} points de force pour vous, {s['valeur']} pour {s['nom']} "
                "(coût des unités x étoiles).",
                "En Double Up, les PV sont communs : le plateau le plus faible fait perdre des PV à toute l'équipe.",
                "Renforcez votre plateau plus tôt (niveau, rolls), ou demandez à votre partenaire des unités "
                "ou de l'or en cadeau quand il est plus en avance."))
        elif r > 1.3:
            sortie.append(constat("Duo", 0, "Vous portiez l'équipe",
                                  f"Plateau final : {m['valeur']} points de force pour vous, "
                                  f"{s['valeur']} pour {s['nom']}."))
    return duo, sortie
