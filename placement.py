"""
Placement conseillé des unités d'une compo (plateau de 4 rangées x 7 cases).

L'API Riot ne donne pas la position des unités : le placement est donc calculé, avec trois données réelles.
1. La portée de chaque champion (corps à corps ou distance) : donnée officielle de League of Legends
   (Data Dragon, champion.json), corrigée à la main pour les champions qui diffèrent dans TFT
   ou n'existent pas dans LoL (PORTEES_TFT).
2. Les stats officielles de chaque objet (armure, résistance magique, PV, AD, AP, vitesse d'attaque...),
   tirées des fichiers du jeu publiés par CommunityDragon : objet de tank, de dégâts ou de combattant.
3. Le rôle de chaque unité : d'après les objets que lui mettent les meilleurs joueurs dans toutes les compos.

Règles de placement :
- le carry à distance dans le coin de la dernière rangée, et les 3 cases autour de lui occupées
  (un garde du corps au contact + des unités à distance) : un assassin qui saute dans le dos de l'équipe
  ne peut pas se poser à côté du carry et doit d'abord passer par ces unités ;
- les tanks en première rangée, en commençant par le côté du carry ;
- les combattants (objets mixtes) et les carrys au corps à corps en 2e rangée, derrière les tanks.

Usage : python placement.py   (télécharge les données si besoin et affiche un exemple)
"""

import json
from collections import defaultdict
from pathlib import Path

import requests

ICI = Path(__file__).resolve().parent
PORTEES = ICI / "donnees" / "portees.json"
CHAMPIONS = ICI / "donnees" / "champions.json"

# Champions qui n'existent pas dans LoL ou dont la portée dans TFT diffère de LoL (True = à distance).
PORTEES_TFT = {"Kayle": True, "Alune": True, "Smeech": False, "Kobuko": False, "Tibbers": False,
               "Baron Nashor": False}
DISTANCE_LOL = 300   # au-delà de cette portée d'attaque (LoL), le champion est considéré à distance

OBJETS_STATS = ICI / "donnees" / "objets_stats.json"
CDRAGON = "https://raw.communitydragon.org/latest/cdragon/tft/fr_fr.json"

RANGEES, COLONNES = 4, 7
# Rangée 0 = première ligne (vers l'adversaire), rangée 3 = dernière ligne. Le carry est à gauche (colonne 0).
# Les rangées 1 et 3 sont décalées d'une demi-case vers la droite : les voisines de (3, 0) sont (3, 1), (2, 0) et (2, 1).
COIN = (3, 0)
AUTOUR_DU_COIN = [(3, 1), (2, 0), (2, 1)]
CASES_DISTANCE = [(3, 1), (2, 0), (3, 2), (2, 2), (3, 3), (2, 3), (3, 4), (3, 5), (3, 6), (2, 4), (2, 5), (2, 6)]
CASES_TANK = [(0, 0), (0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6)]
CASES_COMBATTANT = [(1, 0), (1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (1, 6)]

def portees() -> dict:
    """{nom français: True si à distance}. Téléchargé une fois depuis Data Dragon (même version que les champions)."""
    if PORTEES.exists():
        return json.loads(PORTEES.read_text(encoding="utf-8"))
    version = json.loads(CHAMPIONS.read_text(encoding="utf-8")).get("version")
    lol = requests.get(f"https://ddragon.leagueoflegends.com/cdn/{version}/data/fr_FR/champion.json",
                       timeout=60).json()["data"]
    d = {c["name"]: c["stats"]["attackrange"] > DISTANCE_LOL for c in lol.values()}
    PORTEES.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    return d


def objets_stats() -> dict:
    """{nom français de l'objet: "tank" | "degats" | "combattant"} d'après ses stats officielles. Mis en cache."""
    if OBJETS_STATS.exists():
        return json.loads(OBJETS_STATS.read_text(encoding="utf-8"))
    import re
    items = requests.get(CDRAGON, timeout=180).json()["items"]
    sortie = {}
    for i in items:
        e = i.get("effects") or {}
        if not (i.get("name") and re.match(r"TFT_Item_[A-Za-z]+$", i.get("apiName", "")) and e) or i["name"] in sortie:
            continue
        g = lambda k: float(e.get(k) or 0)   # noqa: E731
        ad = g("AD") * 100 if g("AD") < 1 else g("AD")   # AD en part (0,15 = 15 %) ou en points
        tank = (g("Armor") + g("MagicResist") + g("Health") / 10 + g("BonusPercentHP") * 100
                + g("ShieldHealthPercent") + g("PercentHealthShield") * 50 + g("FrontlineResists"))
        degats = ad + g("AP") + g("AS") + g("CritChance") + g("DamageAmp") * 100 + g("BonusDamage") * 100
        if tank >= 25 and tank >= 2 * degats:
            sortie[i["name"]] = "tank"
        elif degats >= 2 * tank:
            sortie[i["name"]] = "degats"
        else:
            sortie[i["name"]] = "combattant"
    OBJETS_STATS.write_text(json.dumps(sortie, ensure_ascii=False, indent=0), encoding="utf-8")
    return sortie


def roles(compos: list, categories: dict) -> dict:
    """{id: {"tank": n, "degats": n, "combattant": n}} : objets habituels de chaque champion dans toutes les compos."""
    sortie = defaultdict(lambda: {"tank": 0, "degats": 0, "combattant": 0})
    for c in compos:
        for u in c.get("plateau", []):
            for o in u.get("objets", []):
                if o in categories:
                    sortie[u["id"]][categories[o]] += 1
    return dict(sortie)

def _a_distance(u: dict, distances: dict) -> bool:
    if u["nom"] in PORTEES_TFT:
        return PORTEES_TFT[u["nom"]]
    return distances.get(u["nom"], False)


def placer(unites: list, roles_: dict, distances: dict, carrys=()) -> list:
    """[{id, nom, rangee, colonne, role}] pour les unités d'un plateau.
    carrys : ids des carrys de la compo (ils gardent leur place, même sur les plateaux des premiers niveaux)."""
    libres = {(r, c) for r in range(RANGEES) for c in range(COLONNES)}
    sortie = []

    def poser(u, cases, role):
        case = next((x for x in cases if x in libres), None) or min(libres)
        libres.discard(case)
        sortie.append({"id": u["id"], "nom": u["nom"], "rangee": case[0], "colonne": case[1], "role": role})

    ordre_carrys = list(carrys)
    groupes = defaultdict(list)
    for u in sorted(unites, key=lambda u: ordre_carrys.index(u["id"]) if u["id"] in ordre_carrys
                    else (len(ordre_carrys) if u.get("carry") else 99)):
        r = roles_.get(u["id"], {"tank": 0, "degats": 0, "combattant": 0})
        distance = _a_distance(u, distances)
        if u.get("carry") or u["id"] in carrys:
            groupes["carry_distance" if distance else "carry_cac"].append(u)
        elif r["tank"] > r["degats"] + r["combattant"]:
            groupes["tank"].append(u)
        elif distance:
            groupes["soutien"].append(u)
        elif r["combattant"] + r["degats"] > 0:
            groupes["combattant"].append(u)
        else:
            groupes["tank"].append(u)   # corps à corps sans objet de dégâts : devant
    devant = groupes["tank"] + groupes["combattant"]
    # Les unités à distance qui font le plus de dégâts d'abord (la meilleure prend le coin protégé
    # quand les carrys de la compo sont au corps à corps).
    groupes["soutien"].sort(key=lambda u: -roles_.get(u["id"], {}).get("degats", 0))
    protege = groupes["carry_distance"][:1] or [u for u in groupes["soutien"][:1]
                                                if roles_.get(u["id"], {}).get("degats", 0) >= 2]
    if protege:
        principal = protege[0]
        autres = groupes["carry_distance"][1:]
        if principal in groupes["soutien"]:
            groupes["soutien"].remove(principal)
        poser(principal, [COIN], "carry" if principal in groupes["carry_distance"] else "soutien")
        for u in autres + groupes["soutien"]:
            poser(u, CASES_DISTANCE, "carry" if u in autres else "soutien")
        # Garde du corps : une unité solide au contact du carry, pour bloquer les assassins.
        if (2, 1) in libres and len(devant) >= 3:
            garde = (groupes["combattant"] or groupes["tank"])[0]
            devant.remove(garde)
            poser(garde, [(2, 1)], "garde")
        # Cases autour du carry encore vides : on les bouche si l'équipe a assez d'unités devant.
        for case in AUTOUR_DU_COIN:
            if case in libres and len(devant) >= 4:
                poser(devant.pop(), [case], "garde")
    else:
        for u in groupes["soutien"]:
            poser(u, [COIN] + CASES_DISTANCE, "soutien")
    for u in devant:
        if u in groupes["tank"]:
            poser(u, CASES_TANK + CASES_COMBATTANT, "tank")
    for u in groupes["carry_cac"]:
        poser(u, CASES_COMBATTANT + CASES_TANK, "carry")
    for u in devant:
        if u in groupes["combattant"]:
            poser(u, CASES_COMBATTANT + CASES_TANK, "combattant")
    ordre = {u["id"]: i for i, u in enumerate(unites)}
    sortie.sort(key=lambda x: ordre.get(x["id"], 99))
    return sortie

def depuis_final(calcule: list, final: list) -> list:
    """Plateau d'un niveau d'après votre plateau final : chaque unité déjà placée au final garde sa case ;
    les autres gardent leur case calculée si elle est libre, sinon la case libre la plus proche."""
    cases_final = {x["id"]: (x["rangee"], x["colonne"]) for x in final}
    prises = {cases_final[x["id"]] for x in calcule if x["id"] in cases_final}
    sortie = []
    for x in calcule:
        if x["id"] in cases_final:
            r, c = cases_final[x["id"]]
        else:
            r, c = x["rangee"], x["colonne"]
            if (r, c) in prises:
                libres = [(a, b) for a in range(RANGEES) for b in range(COLONNES) if (a, b) not in prises]
                r, c = min(libres, key=lambda k: (abs(k[0] - r) + abs(k[1] - c), k))
            prises.add((r, c))
        sortie.append({**x, "rangee": r, "colonne": c})
    return sortie


def pour_compos(compos: list) -> None:
    """Ajoute "placement" au plateau final et à chaque plateau par niveau de chaque compo."""
    try:
        distances = portees()
    except Exception:
        distances = {}
    try:
        categories = objets_stats()
    except Exception:
        categories = {}
    roles_ = roles(compos, categories)
    for c in compos:
        carrys = set(c.get("carrys_ids") or [])
        if c.get("plateau"):
            c["placement"] = placer(c["plateau"], roles_, distances, carrys)
        for e in c.get("niveaux") or []:
            e["placement"] = placer(e["unites"], roles_, distances, carrys)


if __name__ == "__main__":
    compos = json.loads((ICI / "donnees" / "compos.json").read_text(encoding="utf-8"))["compos"]
    pour_compos(compos)
    c = compos[0]
    print(c["nom"])
    grille = [["  .  "] * COLONNES for _ in range(RANGEES)]
    for p in c["placement"]:
        grille[p["rangee"]][p["colonne"]] = f"{p['nom'][:5]:^5}"
    for r, ligne in enumerate(grille):
        print(("   " if r % 2 else "") + " ".join(ligne))
