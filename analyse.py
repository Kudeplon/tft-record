"""
Analyse après partie TFT - composants de début de partie -> compositions
------------------------------------------------------------------------
Lit les captures d'une partie enregistrée, repère les composants d'objets
obtenus en début de partie (colonne d'objets à gauche du plateau), puis classe
les compositions de donnees/compos.json selon les objets clés qu'ils permettaient
de construire.

Usage :
    python analyse.py                         (dernière partie enregistrée)
    python analyse.py parties\\partie_...      (une partie précise)
    python analyse.py --objets "GiantsBelt,TearOfTheGoddess,RecurveBow"
                                              (sans captures : composants donnés à la main)
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageStat

# ----------------------------- Réglages -----------------------------
FIN_DEBUT_DE_PARTIE_S = 540   # captures prises dans les 9 premières minutes (~ jusqu'au stage 2-5)
NB_COMPOS_AFFICHEES = 10
# --------------------------------------------------------------------

ICI = Path(__file__).resolve().parent
DOSSIER_PARTIES = ICI / "parties"
ICONES = ICI / "reference" / "objets"
COMPOS = ICI / "donnees" / "compos.json"
RESUMES = ICI / "donnees" / "resumes"
OBJETS = ICI / "donnees" / "objets.json"

# Colonne d'objets en 2560x1440 : 10 emplacements de 58x56 px, espacés de 72 px.
SLOT_X, SLOT_Y0, SLOT_PAS, SLOT_L, SLOT_H = 14, 349, 72, 58, 56
TAILLE_COMPARAISON = 32
SEUIL_DIFFERENCE = 45   # au-delà, l'objet ne ressemble à aucun composant
ECART_MINIMUM = 12      # écart exigé avec le 2e composant le plus proche
SEUIL_VIDE = 20         # luminosité moyenne en dessous de laquelle l'emplacement est vide


# ----------------------------- Lecture des captures -----------------------------
def _preparer(img: Image.Image) -> np.ndarray:
    w, h = img.size
    m = int(w * 0.08)  # on retire le cadre doré de l'emplacement
    return np.asarray(img.crop((m, m, w - m, h - m)).convert("RGB")
                      .resize((TAILLE_COMPARAISON, TAILLE_COMPARAISON)), dtype=np.float32)


def charger_icones() -> dict:
    return {p.stem.replace("TFT_Item_", ""): _preparer(Image.open(p)) for p in ICONES.glob("*.png")}


def composants_sur_capture(chemin, icones: dict) -> Counter:
    """Composants visibles sur le banc d'objets. `chemin` : fichier ou image déjà ouverte."""
    img = chemin if isinstance(chemin, Image.Image) else Image.open(chemin)
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    trouves = Counter()
    for i in range(10):
        y = SLOT_Y0 + SLOT_PAS * i
        case = img.crop((SLOT_X, y, SLOT_X + SLOT_L, y + SLOT_H))
        if ImageStat.Stat(case.convert("L")).mean[0] < SEUIL_VIDE:
            continue
        v = _preparer(case)
        scores = sorted((float(np.abs(v - ic).mean()), nom) for nom, ic in icones.items())
        (d1, nom1), (d2, _) = scores[0], scores[1]
        if d1 <= SEUIL_DIFFERENCE and d2 - d1 >= ECART_MINIMUM:
            trouves[nom1] += 1
    return trouves


def secondes_capture(chemin: Path) -> int:
    m = re.search(r"_(\d+)s\.jpg$", chemin.name)
    return int(m.group(1)) if m else 0


def composants_debut_de_partie(dossier: Path, icones: dict):
    """Pour chaque composant, le plus grand nombre vu en même temps, confirmé sur au moins 2 captures."""
    captures = sorted(p for p in dossier.glob("*.jpg") if secondes_capture(p) <= FIN_DEBUT_DE_PARTIE_S)
    vus = {}           # composant -> liste des quantités vues
    premiere_fois = {}  # composant -> secondes
    for c in captures:
        for nom, n in composants_sur_capture(c, icones).items():
            vus.setdefault(nom, []).append(n)
            premiere_fois.setdefault(nom, secondes_capture(c))
    total = Counter()
    for nom, quantites in vus.items():
        quantites.sort(reverse=True)
        if len(quantites) >= 2:
            total[nom] = quantites[1]
    return total, premiere_fois, len(captures)


# ----------------------------- Classement des compositions -----------------------------
def meilleure_construction(objets_cles: list, recettes: dict, dispo: Counter):
    """Choisit les objets clés constructibles qui maximisent la somme des poids (objets prioritaires d'abord)."""
    candidats = [(nom, 1 / (1 + 0.15 * i)) for i, nom in enumerate(objets_cles) if nom in recettes]
    meilleur = (0.0, [])

    def explorer(k, reste, score, choisis):
        nonlocal meilleur
        if score > meilleur[0]:
            meilleur = (score, list(choisis))
        for j in range(k, len(candidats)):
            nom, poids = candidats[j]
            besoin = Counter(recettes[nom])
            if all(reste[c] >= n for c, n in besoin.items()):
                explorer(j + 1, reste - besoin, score + poids, choisis + [nom])

    explorer(0, dispo, 0.0, [])
    return meilleur


def classer_compos(dispo: Counter, augment=None):
    """Classe les compos selon les objets clés constructibles avec les composants du début, leurs stats
    et, si on le connaît, le 1er augment choisi (augment de trait : gros bonus aux compos de ce trait)."""
    compos = json.loads(COMPOS.read_text(encoding="utf-8"))
    objets = json.loads(OBJETS.read_text(encoding="utf-8"))
    recettes = {nom: o["recette"] for nom, o in objets["objets"].items()}
    resultats = []
    for c in compos["compos"]:
        score, construits = meilleure_construction(c["objets_cles"], recettes, dispo)
        # Composants restants qui entrent quand même dans un objet clé de la compo : petit bonus.
        reste = dispo - sum((Counter(recettes[o]) for o in construits), Counter())
        utiles = {x for o in c["objets_cles"] if o in recettes for x in recettes[o]}
        bonus_restes = 0.25 * sum(n for x, n in reste.items() if x in utiles)
        # Les stats comptent aussi : place moyenne 3.5 -> +0.5, 4.5 -> 0, 5.5 -> -0.5.
        bonus_stats = (4.5 - c["place_moy"]) * 0.5
        bonus_augment = 0
        if augment and augment.get("traits") and set(augment["traits"]) & set(c.get("traits_fr", [])):
            bonus_augment = 3   # un augment de trait oriente presque toute la compo de départ
        elif augment and augment.get("id"):
            import augments as aug_mod
            conseilles = aug_mod.pour_compo(c)
            if any(a["id"] == augment["id"] for k in ("objets", "style") for a in conseilles[k]):
                bonus_augment = 1
        resultats.append({
            "compo": c, "construits": construits,
            "score": score + bonus_restes + bonus_stats + bonus_augment, "score_objets": score + bonus_restes,
            "avec_augment": bonus_augment > 0,
        })
    resultats.sort(key=lambda r: -r["score"])
    return resultats, compos, objets


# ----------------------------- Rapport -----------------------------
def rapport(dispo: Counter, premiere_fois: dict, nb_captures: int, titre: str) -> str:
    resultats, compos, objets = classer_compos(dispo)
    noms_composants = objets["composants"]
    lignes = [f"=== Analyse : {titre} ===", ""]
    lignes.append(f"Composants de début de partie (captures jusqu'à {FIN_DEBUT_DE_PARTIE_S // 60} min"
                  + (f", {nb_captures} captures lues" if nb_captures else "") + ") :")
    if not dispo:
        lignes.append("  aucun composant reconnu.")
    for nom, n in sorted(dispo.items(), key=lambda x: premiere_fois.get(x[0], 0)):
        t = premiere_fois.get(nom)
        quand = f" (vu dès {t // 60} min {t % 60:02d})" if t is not None else ""
        lignes.append(f"  - {noms_composants.get(nom, nom)} x{n}{quand}")
    lignes += ["", f"Compositions qui collaient le mieux à ces objets "
                   f"({compos['source']}, {compos.get('periode', compos.get('patch', ''))}) :", ""]
    for i, r in enumerate(resultats[:NB_COMPOS_AFFICHEES], 1):
        c = r["compo"]
        lignes.append(f"{i}. [{c.get('style', '?')}] {c['nom']}  —  place moyenne {c['place_moy']:.2f}, "
                      f"top 4 {c['top4']:.1f} %")
        if r["construits"]:
            fr = [objets["objets"][o]["fr"] for o in r["construits"]]
            lignes.append(f"   Objets clés constructibles : {', '.join(fr)}")
        else:
            lignes.append("   Aucun objet clé complet constructible avec ces composants.")
        lignes.append(f"   Unités : {', '.join(c['unites'])}")
        lignes.append("")
    lignes.append("Rappel : ceci est une analyse après la partie, pour apprendre. "
                  "Les stats viennent d'un relevé ponctuel et vieillissent à chaque patch.")
    return "\n".join(lignes)


def derniere_partie():
    parties = sorted(d for d in DOSSIER_PARTIES.glob("partie_*") if d.is_dir())
    return parties[-1] if parties else None


def composants_depuis_lectures(lectures: list):
    """Comme composants_debut_de_partie, mais à partir des lectures déjà faites (plus rapide)."""
    vus, premiere_fois, nb = {}, {}, 0
    for l in lectures:
        if l["t"] > FIN_DEBUT_DE_PARTIE_S:
            continue
        nb += 1
        for nom, n in l["composants"].items():
            vus.setdefault(nom, []).append(n)
            premiere_fois.setdefault(nom, l["t"])
    total = Counter({nom: sorted(q, reverse=True)[1] for nom, q in vus.items() if len(q) >= 2})
    return total, premiere_fois, nb


def analyser_partie(dossier: Path, progression=None) -> Path:
    """Analyse une partie : écrit analyse.json (pour l'application) et rapport.txt. Renvoie le chemin du rapport."""
    import datetime as dt

    import erreurs
    from noms import Objets

    table = Objets()
    moi = info = None
    probleme_riot = None
    try:
        res = erreurs.ma_partie(dossier)
        if res:
            moi, info = res
        else:
            probleme_riot = "Partie non retrouvée dans l'API Riot (vérifiez la clé API et votre Riot ID)."
    except BaseException as e:   # SystemExit si la clé est refusée
        probleme_riot = f"API Riot indisponible : {e}"
    double_up = erreurs.est_double_up(info)

    lectures = erreurs.lire_partie(dossier, charger_icones(), progression, double_up=double_up)
    dispo, premiere_fois, nb = composants_depuis_lectures(lectures)
    rounds = erreurs.chronologie(lectures)
    try:
        augment_lu = erreurs.premier_augment(dossier, lectures)
    except Exception:
        augment_lu = None
    augment = erreurs.augment_retenu(augment_lu)

    conseillees, source = [], None
    if COMPOS.exists():
        resultats, compos, objets = classer_compos(dispo, augment)
        conseillees = resultats[:NB_COMPOS_AFFICHEES]
        source = f"{compos['source']}, {compos.get('periode', '')}"
    style = erreurs.mon_style(moi, table)

    constats = []
    constats += erreurs.analyse_combat(rounds)
    constats += erreurs.analyse_economie(rounds, style)
    constats += erreurs.analyse_niveaux(rounds, style)
    constats += erreurs.analyse_rolls(rounds, style)
    constats += erreurs.analyse_objets_banc(rounds, table)
    vos_unites = duo = None
    if moi:
        constats += erreurs.analyse_premier_augment(augment, moi, table)
        if double_up:
            duo, c = erreurs.analyse_double_up(moi, info, table)
            constats += c
        constats += erreurs.analyse_contest(moi, info, table)
        constats += erreurs.analyse_composition(moi, dispo, table, conseillees)
        toutes = json.loads(COMPOS.read_text(encoding="utf-8"))["compos"] if COMPOS.exists() else []
        ref = erreurs.compo_de_reference(moi, toutes, table)
        if ref and ref.get("niveaux"):
            liste_b = erreurs.boutiques(lectures)
            vos_unites, c = erreurs.analyse_unites(moi, rounds, ref, table, liste_b)
            constats += c
            vos_unites["fiche"] = ref
            vos_unites["objets_carry"], c = erreurs.objets_du_carry(rounds, ref, moi, table)
            constats += c
            vos_unites["etoiles"], c = erreurs.etoiles_du_carry(moi, ref, liste_b, style, table)
            constats += c
            vos_unites["rolls"], c = erreurs.efficacite_rolls(rounds, liste_b, ref, moi, style, table)
            constats += c
            manquants = {u["nom"] for u in vos_unites["manquants"]}
            vos_unites["reperes_boutique"] = [
                {"capture": b["capture"], "stage": b["stage"], "unites": sorted(set(b["unites"]) & manquants)}
                for b in liste_b if set(b["unites"]) & manquants]
    axe = erreurs.axe_de_progres(constats)

    duree = lectures[-1]["t"] if lectures else 0
    donnees = {
        "partie": dossier.name,
        "date": dt.datetime.strptime(dossier.name, "partie_%Y-%m-%d_%H-%M-%S").strftime("%d/%m/%Y %H:%M"),
        "duree_min": round(duree / 60),
        "nb_captures": len(lectures),
        "style": style,
        "reperes_niveaux": __import__("styles").REPERES_NIVEAUX[style],
        "riot": None if not moi else {
            "placement": moi["placement"], "niveau": moi["level"],
            "file": ("Classée" if info.get("queue_id") == 1100 else "Double Up" if double_up
                     else "Normale" if info.get("queue_id") == 1090 else "Autre"),
            **erreurs.decrire_plateau(moi, table),
        },
        "probleme_riot": probleme_riot,
        "composants_debut": [
            {"id": k, "nom": table.composants.get(k, k), "n": n, "vu_a": premiere_fois.get(k)}
            for k, n in sorted(dispo.items(), key=lambda x: premiere_fois.get(x[0], 0))],
        "compos_conseillees": [{
            "nom": r["compo"]["nom"], "style": r["compo"].get("style", "?"),
            "place_moy": r["compo"]["place_moy"], "top4": r["compo"]["top4"], "plateaux": r["compo"]["plateaux"],
            "victoires": r["compo"].get("victoires"),
            "unites": r["compo"]["unites"], "construits": [table.fr(o) for o in r["construits"]],
            "plateau": r["compo"].get("plateau", []), "avec_augment": r.get("avec_augment", False),
            "niveaux": r["compo"].get("niveaux"), "niveau_moy": r["compo"].get("niveau_moy"),
            "jouee": bool(moi) and sorted(r["compo"].get("traits", []))
                     == erreurs.decrire_plateau(moi, table)["traits_principaux"],
        } for r in conseillees],
        "source_stats": source,
        "chronologie": [{k: r[k] for k in ("stage", "or", "niveau", "pv", "depense", "capture")} for r in rounds],
        "constats": constats,
        "vos_unites": vos_unites,
        "double_up": double_up,
        "duo": duo,
        "premier_augment": augment_lu and {**augment_lu, "retenu": augment},
        "notes": erreurs.notes(constats),
        "axe": axe,
        "analyse_le": dt.datetime.now().strftime("%d/%m/%Y %H:%M"),
    }
    (dossier / "analyse.json").write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    # Résumé léger, gardé après la suppression des captures (onglet Profil : progression sur plusieurs parties).
    RESUMES.mkdir(parents=True, exist_ok=True)
    (RESUMES / f"{dossier.name}.json").write_text(json.dumps({
        "partie": dossier.name, "date": donnees["date"], "style": style,
        "placement": moi and moi["placement"],
        "double_up": double_up, "equipe_place": duo and duo["equipe_place"],
        "partenaire": duo and duo["partenaire"] and duo["partenaire"]["nom"],
        "premier_augment": augment and augment["nom"],
        "compo": donnees["riot"] and " · ".join(donnees["riot"]["traits"][:2]),
        "notes": donnees["notes"], "axe": axe and axe["titre"],
        "constats": [{k: c[k] for k in ("categorie", "gravite", "titre", "stage", "correction")} for c in constats],
    }, ensure_ascii=False), encoding="utf-8")
    sortie = dossier / "rapport.txt"
    sortie.write_text(rapport_texte(donnees), encoding="utf-8")
    return sortie


def rapport_texte(d: dict) -> str:
    """Version texte de l'analyse (rapport.txt)."""
    l = [f"=== Analyse : partie du {d['date']} ({d['duree_min']} min) ===", ""]
    if d["riot"]:
        r = d["riot"]
        l.append(f"Place : {r['placement']}e — {r['file']} — style joué : {d['style']}")
        l.append(f"Compo finale : {', '.join(r['traits'])} — carry {r['carry']} ({r['carry_etoiles']}★)"
                 f" avec {', '.join(r['carry_objets']) or 'aucun objet complet'}")
    elif d["probleme_riot"]:
        l.append(d["probleme_riot"])
    l += ["", "Composants de début de partie : "
          + (", ".join(f"{c['nom']} x{c['n']}" for c in d["composants_debut"]) or "aucun reconnu"), ""]
    if d["axe"]:
        l += ["AXE DE PROGRÈS N°1 : " + d["axe"]["titre"], "  " + d["axe"]["correction"], ""]
    l += ["=" * 60, "CE QUI S'EST PASSÉ", "=" * 60]
    for c in sorted(d["constats"], key=lambda c: -c["gravite"]):
        marque = {2: "[ERREUR]", 1: "[À AMÉLIORER]", 0: "[POINT FORT]"}[c["gravite"]]
        l += ["", f"{marque} {c['categorie']} — {c['titre']}" + (f" ({c['stage']})" if c["stage"] else ""),
              "  " + c["quoi"]]
        if c["pourquoi"]:
            l.append("  Pourquoi : " + c["pourquoi"])
        if c["correction"]:
            l.append("  À faire : " + c["correction"])
    if d["compos_conseillees"]:
        l += ["", "=" * 60, f"COMPOS QUI COLLAIENT LE MIEUX À VOS COMPOSANTS ({d['source_stats']})", "=" * 60, ""]
        for i, c in enumerate(d["compos_conseillees"], 1):
            l.append(f"{i:>2}. [{c['style']}] {c['nom']} — place moy. {c['place_moy']:.2f}, top 4 {c['top4']:.0f} %"
                     + ("  <- votre compo" if c["jouee"] else ""))
            if c["construits"]:
                l.append(f"     Objets clés constructibles : {', '.join(c['construits'])}")
    l += ["", "Analyse après partie, pour apprendre. Les stats vieillissent à chaque patch."]
    return "\n".join(l)


def main():
    p = argparse.ArgumentParser(description="Analyse après partie TFT")
    p.add_argument("dossier", nargs="?", help="dossier de la partie (par défaut : la dernière)")
    p.add_argument("--objets", help="composants séparés par des virgules, ex. GiantsBelt,TearOfTheGoddess")
    args = p.parse_args()

    if args.objets:
        dispo = Counter(x.strip() for x in args.objets.split(",") if x.strip())
        print(rapport(dispo, {}, 0, "composants saisis à la main"))
        return
    dossier = Path(args.dossier) if args.dossier else derniere_partie()
    if not dossier or not dossier.is_dir():
        print("Aucune partie trouvée dans le dossier 'parties'.")
        return
    sortie = analyser_partie(dossier)
    print(sortie.read_text(encoding="utf-8"))
    print(f"\n(Rapport enregistré dans {sortie})")


if __name__ == "__main__":
    main()
