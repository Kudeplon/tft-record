"""
Statistiques des compositions TFT calculées avec l'API officielle de Riot
-------------------------------------------------------------------------
Récupère les parties classées récentes des meilleurs joueurs du serveur
(du Challenger vers le bas, selon ce qui existe), regroupe les plateaux finaux par composition
(2 traits principaux + carry), puis écrit donnees/compos.json :
place moyenne, top 4, unités fréquentes et objets clés.

La clé API se met dans cle_riot.txt (à côté de ce fichier). Elle n'est jamais affichée.

Usage :
    python stats_riot.py          (à relancer à chaque patch, ou quand vous voulez)
"""

import argparse
import json
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

import requests

from noms import (Objets, champion_fr, choisir_carry, couts_officiels, nom_trait, nom_unite, trait_fr,
                  traits_principaux)
import traits_unites
from styles import cout, famille, nommer_fast

# ----------------------------- Réglages -----------------------------
PLATEFORME = "euw1"                      # serveur des classements (EUW)
REGION = "europe"                        # région des parties (EUW -> europe)
NB_JOUEURS = 300                         # meilleurs joueurs du serveur pris en compte
RANGS_SUIVANTS = ["DIAMOND", "EMERALD", "PLATINUM"]  # si Master+ ne suffit pas (début de set)
PARTIES_PAR_JOUEUR = 5                   # parties récentes lues par joueur
MAX_PARTIES = 1500                       # plafond de parties analysées
MIN_PLATEAUX_PAR_COMPO = 30              # une compo doit apparaître au moins autant de fois
NB_OBJETS_CLES = 10
NB_UNITES = 7
FILE_CLASSEE = 1100                      # identifiant Riot de la file classée TFT
JOURS_MAX = 14                           # parties plus anciennes ignorées (méta dépassée)
# --------------------------------------------------------------------

ICI = Path(__file__).resolve().parent
FICHIER_CLE = ICI / "cle_riot.txt"
CACHE = ICI / "donnees" / "cache_parties"
SORTIE = ICI / "donnees" / "compos.json"
OBJETS = ICI / "donnees" / "objets.json"


class LimiteurRiot:
    """Respecte les limites d'une clé de développement : 20 requêtes/s et 100 requêtes/2 min."""

    def __init__(self, cle: str):
        self.session = requests.Session()
        self.session.headers["X-Riot-Token"] = cle
        self.fenetres = [(20, 1.0, deque()), (100, 120.0, deque())]

    def _attendre(self):
        while True:
            maintenant = time.time()
            pause = 0.0
            for limite, duree, hist in self.fenetres:
                while hist and maintenant - hist[0] > duree:
                    hist.popleft()
                if len(hist) >= limite:
                    pause = max(pause, duree - (maintenant - hist[0]) + 0.05)
            if pause <= 0:
                break
            time.sleep(pause)
        for _, _, hist in self.fenetres:
            hist.append(time.time())

    def get(self, url: str, **params):
        for _ in range(5):
            self._attendre()
            r = self.session.get(url, params=params, timeout=20)
            if r.status_code == 429:
                time.sleep(int(r.headers.get("Retry-After", "10")) + 1)
                continue
            if r.status_code in (500, 502, 503, 504):
                time.sleep(5)
                continue
            if r.status_code in (401, 403):
                raise SystemExit("Clé API refusée par Riot (expirée ou invalide). "
                                 "Régénérez-la sur developer.riotgames.com et remplacez le contenu de cle_riot.txt.")
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"Riot ne répond pas : {url}")


def _ajouter(api: LimiteurRiot, entrees: list, puuids: list):
    for e in sorted(entrees, key=lambda e: -e.get("leaguePoints", 0)):
        if e.get("puuid"):
            puuids.append(e["puuid"])
        elif e.get("summonerId"):  # anciens formats de l'API
            s = api.get(f"https://{PLATEFORME}.api.riotgames.com/tft/summoner/v1/summoners/{e['summonerId']}")
            puuids.append(s["puuid"])


def joueurs_du_haut(api: LimiteurRiot) -> list:
    """Les meilleurs joueurs du serveur, du haut du classement vers le bas, jusqu'à NB_JOUEURS.
    (En début de set, Master et au-dessus sont vides : on descend en Diamant, Émeraude…)"""
    base = f"https://{PLATEFORME}.api.riotgames.com/tft/league/v1"
    puuids = []
    for ligue in ["challenger", "grandmaster", "master"]:
        entrees = api.get(f"{base}/{ligue}", queue="RANKED_TFT").get("entries", [])
        _ajouter(api, entrees, puuids)
        print(f"  {ligue.capitalize()} : {len(entrees)} joueurs")
    for rang in RANGS_SUIVANTS:
        for division in ["I", "II", "III", "IV"]:
            if len(puuids) >= NB_JOUEURS:
                return puuids[:NB_JOUEURS]
            page, total = 1, 0
            while len(puuids) < NB_JOUEURS:
                entrees = api.get(f"{base}/entries/{rang}/{division}", queue="RANKED_TFT", page=page)
                if not entrees:
                    break
                _ajouter(api, entrees, puuids)
                total += len(entrees)
                page += 1
            print(f"  {rang.capitalize()} {division} : {total} joueurs")
    return puuids[:NB_JOUEURS]


def partie(api: LimiteurRiot, match_id: str) -> dict:
    fichier = CACHE / f"{match_id}.json"
    if fichier.exists():
        return json.loads(fichier.read_text(encoding="utf-8"))
    d = api.get(f"https://{REGION}.api.riotgames.com/tft/match/v1/matches/{match_id}")
    fichier.write_text(json.dumps(d), encoding="utf-8")
    return d


def decrire_plateau(p: dict, table: Objets):
    """Renvoie (traits principaux, carry, unités, objets complets) pour un joueur d'une partie.
    Une composition = ses 2 traits principaux ; le carry sert à la nommer."""
    unites = p.get("units", [])
    if not unites:
        return None
    carry = choisir_carry(unites, table)
    principaux = tuple(sorted(nom_trait(t["name"]) for t in traits_principaux(p, 2)))
    objets = [n for u in unites for n in (table.nom(i) for i in u.get("itemNames", [])) if n]
    return principaux, nom_unite(carry["character_id"]), [nom_unite(u["character_id"]) for u in unites], objets


COUT_MAX_PAR_NIVEAU = {4: 2, 5: 2, 6: 3, 7: 3, 8: 4, 9: 5, 10: 5}
NIVEAU_FINAL = {"Hyper roll": 8, "Reroll": 8, "Fast 8": 9, "Fast 9": 9, "Fast 10": 10}


def compter_traits(unites: list, traits_de: dict, traits_compo) -> list:
    """[[trait en français, nombre d'unités], ...] : traits de la compo d'abord, puis les autres (2 unités ou plus)."""
    compte = Counter(t for u in unites for t in traits_de.get(u, []))
    return ([[trait_fr(t), n] for t, n in compte.most_common() if t in traits_compo]
            + [[trait_fr(t), n] for t, n in compte.most_common() if n >= 2 and t not in traits_compo])


def plateaux_par_niveau(traits_compo, plateau_final, carrys_ids, traits_de, couts, style) -> list:
    """Plateau conseillé à chaque niveau (4 à 8, 9 ou 10 selon le style), chacun prolongeant le précédent.
    Estimation logique (l'API ne donne que les plateaux de fin de partie) :
      - jusqu'au niveau 7 : unités pas chères (coût plafonné) qui partagent les traits de la compo ;
      - ensuite : le plateau final des meilleurs joueurs prend le dessus."""
    dans_final = {u["id"]: u["part"] for u in plateau_final}
    precedent, sortie = [], []
    for niveau in range(4, NIVEAU_FINAL.get(style, 9) + 1):
        poids_final = 1 / 40 if niveau <= 7 else 1 / 12
        # Pas assez d'unités pas chères dans les traits de la compo : on relève le plafond de coût d'un cran.
        for plafond in range(COUT_MAX_PAR_NIVEAU[niveau], 6):
            candidats = []
            for ident, traits in traits_de.items():
                cout_u = couts.get(ident)
                if not cout_u or cout_u > plafond:
                    continue
                communs = [t for t in traits if t in traits_compo]
                if not communs and ident not in dans_final:
                    continue
                score = (2 * len(communs) + dans_final.get(ident, 0) * poids_final
                         + (1.5 if ident in precedent else 0) + (1 if ident in carrys_ids else 0) - 0.3 * cout_u)
                candidats.append((score, -cout_u, ident))
            if len(candidats) >= niveau:
                break
        candidats.sort(reverse=True)
        choisis = [ident for _, _, ident in candidats[:niveau]]
        if niveau >= 8 and len(dans_final) >= niveau - 1:
            # Niveau 8 et plus : le plateau final des meilleurs joueurs (carrys d'abord, puis les plus fréquents).
            finaux = sorted(dans_final, key=lambda u: (u not in carrys_ids, -dans_final[u]))
            choisis = finaux[:niveau]
        if len(choisis) < niveau:       # pas assez d'unités : on complète avec le plateau final
            choisis += [u for u in dans_final if u not in choisis][:niveau - len(choisis)]
        choisis.sort(key=lambda u: (couts.get(u, 9), champion_fr(u)))
        sortie.append({
            "niveau": niveau,
            "unites": [{"id": u, "nom": champion_fr(u), "cout": couts.get(u), "carry": u in carrys_ids,
                        "traits": [trait_fr(t) for t in traits_de.get(u, [])]} for u in choisis],
            "traits": compter_traits(choisis, traits_de, traits_compo),
            "traits_cles": {trait_fr(t): n for t, n in Counter(t for u in choisis for t in traits_de.get(u, [])).items()
                            if t in traits_compo},
        })
        precedent = choisis
    return sortie


def main():
    parser = argparse.ArgumentParser(description="Statistiques des compositions via l'API Riot")
    parser.add_argument("--cache", action="store_true",
                        help="recalculer uniquement à partir des parties déjà téléchargées (aucune requête)")
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)

    if args.cache:
        puuids = []
        parties = [json.loads(f.read_text(encoding="utf-8")) for f in CACHE.glob("*.json")]
        print(f"{len(parties)} parties lues depuis le cache.")
    else:
        if not FICHIER_CLE.exists():
            raise SystemExit("Fichier cle_riot.txt introuvable à côté de stats_riot.py.")
        api = LimiteurRiot(FICHIER_CLE.read_text(encoding="utf-8-sig").strip())
        print("1/3 Meilleurs joueurs du serveur...")
        puuids = joueurs_du_haut(api)

        print(f"2/3 Parties récentes ({PARTIES_PAR_JOUEUR} par joueur, {MAX_PARTIES} au plus)...")
        ids = []
        for i, puuid in enumerate(puuids, 1):
            for m in api.get(f"https://{REGION}.api.riotgames.com/tft/match/v1/matches/by-puuid/{puuid}/ids",
                             count=PARTIES_PAR_JOUEUR):
                if m not in ids:
                    ids.append(m)
            if len(ids) >= MAX_PARTIES:
                break
            if i % 50 == 0:
                print(f"  {i}/{len(puuids)} joueurs, {len(ids)} parties trouvées")
        ids = ids[:MAX_PARTIES]
        parties = []
        for i, m in enumerate(ids, 1):
            parties.append(partie(api, m))
            if i % 100 == 0:
                print(f"  {i}/{len(ids)} parties lues")

    # On ne garde que les parties classées du set le plus récent, jouées ces JOURS_MAX derniers jours.
    # (Riot ne donne plus le numéro de patch dans les parties : on filtre par date.)
    infos = [p["info"] for p in parties if p.get("info", {}).get("queue_id") == FILE_CLASSEE]
    if not infos:
        raise SystemExit("Aucune partie classée trouvée.")
    set_actuel = max(i.get("tft_set_number", 0) for i in infos)
    limite = (time.time() - JOURS_MAX * 86400) * 1000
    infos = [i for i in infos if i.get("tft_set_number") == set_actuel and i.get("game_datetime", 0) >= limite]
    if not infos:
        raise SystemExit("Aucune partie récente du set actuel.")
    dates = sorted(i["game_datetime"] / 1000 for i in infos)
    periode = f"du {time.strftime('%d/%m/%Y', time.localtime(dates[0]))} au {time.strftime('%d/%m/%Y', time.localtime(dates[-1]))}"
    print(f"3/3 Calcul sur {len(infos)} parties classées (set {set_actuel}, {periode})...")

    table = Objets()
    stats = defaultdict(lambda: {"places": [], "unites": Counter(), "objets": Counter(), "carrys": Counter(),
                                 "niveaux": [], "couts_carry": [],
                                 "detail": defaultdict(lambda: {"n": 0, "etoiles": 0, "cout": 1, "objets": Counter()})})
    for info in infos:
        for p in info.get("participants", []):
            plateau = decrire_plateau(p, table)
            if not plateau:
                continue
            traits, carry, unites, objets = plateau
            # Mêmes traits mais style différent (ex. reroll ou fast 8) : ce sont deux compos distinctes.
            s = stats[(traits, famille(p))]
            s["places"].append(p["placement"])
            s["unites"].update(set(unites))
            s["objets"].update(objets)
            s["niveaux"].append(p.get("level", 0))
            c = choisir_carry(p["units"], table)
            s["carrys"][c["character_id"]] += 1
            s["couts_carry"].append(cout(c) if c else 4)
            # Détail par unité : fréquence, étoiles, objets complets portés.
            for u in {u["character_id"]: u for u in p["units"]}.values():
                d = s["detail"][u["character_id"]]
                d["n"] += 1
                d["etoiles"] += u.get("tier", 1)
                d["cout"] = cout(u)
                d["objets"].update(n for n in (table.nom(i) for i in u.get("itemNames", [])) if n)

    # Traits de chaque champion (déduits des plateaux) et coût, pour les plateaux de début de partie.
    traits_de = traits_unites.apprendre(infos)
    traits_achetables = traits_de
    couts = {}
    for info in infos:
        for p in info["participants"]:
            for u in p.get("units", []):
                couts[u["character_id"]] = cout(u)
    couts.update(couts_officiels())   # coût Data Dragon en priorité (la rareté de l'API ne suit pas toujours le coût)
    (ICI / "donnees" / "traits_unites.json").write_text(json.dumps(
        {u: {"nom": champion_fr(u), "cout": couts.get(u), "traits": t} for u, t in traits_de.items()},
        ensure_ascii=False, indent=1), encoding="utf-8")

    compos = []
    for (traits, style), s in stats.items():
        n = len(s["places"])
        if n < MIN_PLATEAUX_PAR_COMPO or not traits:
            continue
        if style == "Fast":
            style = nommer_fast(sum(s["couts_carry"]) / n, sum(1 for x in s["niveaux"] if x >= 10) / n)
        objets_cles = [o for o, _ in s["objets"].most_common(NB_OBJETS_CLES)]
        carrys_ids = [c for c, _ in s["carrys"].most_common(2)]
        carrys = [champion_fr(c) for c in carrys_ids]
        # Plateau type : les unités les plus jouées dans cette compo (jusqu'à 10), avec leurs objets habituels.
        plateau = []
        for ident, d in sorted(s["detail"].items(), key=lambda x: -x[1]["n"])[:10]:
            if d["n"] / n < 0.25:
                break
            plateau.append({
                "id": ident, "nom": champion_fr(ident), "cout": d["cout"],
                "part": round(100 * d["n"] / n), "etoiles": round(d["etoiles"] / d["n"], 1),
                "objets": [table.fr(o) for o, k in d["objets"].most_common(3) if k / d["n"] >= 0.15],
                "carry": ident in carrys_ids,
            })
        plateau.sort(key=lambda u: (-u["carry"], u["cout"]))
        for u in plateau:
            u["traits"] = [trait_fr(t) for t in traits_de.get(u["id"], [])]
        niveaux = plateaux_par_niveau(traits, plateau, carrys_ids, traits_achetables, couts, style)
        compos.append({
            "nom": " ".join(trait_fr(t) for t in traits) + " — " + " / ".join(carrys),
            "traits": list(traits),
            "traits_fr": [trait_fr(t) for t in traits],
            "carrys": carrys,
            "carrys_ids": carrys_ids,
            "plateau": plateau,
            "niveaux": niveaux,
            "traits_cles_final": {trait_fr(t): n for t, n in Counter(
                t for u in plateau for t in traits_de.get(u["id"], [])).items() if t in traits},
            "style": style,
            "niveau_moy": round(sum(s["niveaux"]) / n, 1),
            "place_moy": round(sum(s["places"]) / n, 2),
            "top4": round(100 * sum(1 for x in s["places"] if x <= 4) / n, 1),
            "victoires": round(100 * sum(1 for x in s["places"] if x == 1) / n, 1),   # taux de 1re place
            "plateaux": n,
            "unites": [u for u, _ in s["unites"].most_common(NB_UNITES)],
            "objets_cles": objets_cles,
        })
    compos.sort(key=lambda c: c["place_moy"])

    SORTIE.write_text(json.dumps({
        "source": f"API Riot - {len(infos)} parties classées des meilleurs joueurs {PLATEFORME.upper()}",
        "set": f"Set {set_actuel}",
        "periode": periode,
        "date_releve": time.strftime("%Y-%m-%d"),
        "compos": compos,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTerminé : {len(compos)} compositions écrites dans {SORTIE}")
    for c in compos[:10]:
        print(f"  {c['place_moy']:.2f}  top4 {c['top4']:>4.1f} %  ({c['plateaux']:>4} plateaux)  "
              f"{c['style']:<10} {c['nom']}")


if __name__ == "__main__":
    main()
