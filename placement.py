"""
Placement conseillé des unités d'une compo (plateau de 4 rangées x 7 cases).

L'API Riot ne donne pas la position des unités : le placement est donc calculé, avec deux données réelles.
1. La portée de chaque champion (corps à corps ou distance) : donnée officielle de League of Legends
   (Data Dragon, champion.json), corrigée à la main pour les champions qui diffèrent dans TFT
   ou n'existent pas dans LoL (PORTEES_TFT).
2. Le rôle de chaque unité : d'après les objets que lui mettent les meilleurs joueurs dans toutes les compos
   de la méta (objets de tank -> devant ; objets de dégâts -> carry).

Règles de placement (celles qu'on apprend en jouant) :
- le carry à distance dans un coin de la dernière rangée, les autres unités à distance à côté de lui ;
- les tanks en première rangée, devant le carry d'abord ;
- les carrys au corps à corps en 2e rangée, derrière les tanks, du côté du carry.

Usage : python placement.py   (télécharge les portées dans donnees/portees.json et affiche un exemple)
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

OBJETS_TANK = {"Armure roncière", "Griffe de dragon", "Linceul de la congruence", "Lithoplastron de gargouille",
               "Vœu du protecteur", "Visage spirituel", "Cœur intrépide", "Cape solaire", "Armure de Warmog",
               "Casque adaptatif"}
OBJETS_NEUTRES = {"Gants de voleur", "Couronne de la reine", "Détermination du titan", "Mercure"}

RANGEES, COLONNES = 4, 7
# Rangée 0 = première ligne (vers l'adversaire), rangée 3 = dernière ligne. Le carry est à gauche (colonne 0).
CASES_DISTANCE = [(3, 0), (3, 1), (2, 0), (3, 2), (3, 6), (3, 5), (2, 1), (3, 3), (3, 4), (2, 6), (2, 5), (2, 2)]
CASES_TANK = [(0, 1), (0, 2), (0, 0), (0, 3), (0, 4), (0, 5), (0, 6)]
CASES_CORPS_A_CORPS = [(1, 1), (1, 2), (1, 0), (1, 3), (1, 5), (1, 4), (1, 6)]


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


def roles(compos: list) -> dict:
    """{id: {"tank": n, "degats": n}} : objets habituels de chaque champion dans toutes les compos de la méta."""
    sortie = defaultdict(lambda: {"tank": 0, "degats": 0})
    for c in compos:
        for u in c.get("plateau", []):
            for o in u.get("objets", []):
                if o in OBJETS_TANK:
                    sortie[u["id"]]["tank"] += 1
                elif o not in OBJETS_NEUTRES:
                    sortie[u["id"]]["degats"] += 1
    return dict(sortie)


def _a_distance(u: dict, distances: dict) -> bool:
    if u["nom"] in PORTEES_TFT:
        return PORTEES_TFT[u["nom"]]
    return distances.get(u["nom"], False)


def placer(unites: list, roles_: dict, distances: dict, carrys=()) -> list:
    """[{id, nom, rangee, colonne, role}] pour les unités d'un plateau.
    carrys : ids des carrys de la compo (ils prennent le coin, même sur les plateaux des premiers niveaux)."""
    libres = {(r, c) for r in range(RANGEES) for c in range(COLONNES)}
    sortie = []

    def poser(u, cases, role):
        case = next((x for x in cases if x in libres), None) or min(libres)
        libres.discard(case)
        sortie.append({"id": u["id"], "nom": u["nom"], "rangee": case[0], "colonne": case[1], "role": role})

    infos = []
    for u in unites:
        r = roles_.get(u["id"], {"tank": 0, "degats": 0})
        distance = _a_distance(u, distances)
        principal = u.get("carry") or u["id"] in carrys
        tank = r["tank"] > r["degats"] and not principal
        carry = principal or (r["degats"] > r["tank"] and r["degats"] >= 2)
        infos.append((u, distance, tank, carry))
    infos.sort(key=lambda x: not (x[0].get("carry") or x[0]["id"] in carrys))   # carrys de la compo d'abord
    # Les objets de tank l'emportent sur la portée (Swain, Thresh : à distance dans LoL, tanks dans TFT).
    # Ordre : carrys à distance (le premier carry de la compo dans le coin), autres unités à distance,
    # tanks devant, carrys au corps à corps derrière eux.
    for u, distance, tank, carry in infos:
        if distance and carry and not tank:
            poser(u, CASES_DISTANCE, "carry")
    for u, distance, tank, carry in infos:
        if distance and not carry and not tank:
            poser(u, CASES_DISTANCE, "soutien")
    for u, distance, tank, carry in infos:
        if tank or (not distance and not carry):
            poser(u, CASES_TANK + CASES_CORPS_A_CORPS, "tank")
    for u, distance, tank, carry in infos:
        if not distance and carry and not tank:
            poser(u, CASES_CORPS_A_CORPS + CASES_TANK, "carry")
    ordre = {u["id"]: i for i, u in enumerate(unites)}
    sortie.sort(key=lambda x: ordre.get(x["id"], 99))
    return sortie


def pour_compos(compos: list) -> None:
    """Ajoute "placement" au plateau final et à chaque plateau par niveau de chaque compo."""
    try:
        distances = portees()
    except Exception:
        distances = {}
    roles_ = roles(compos)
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
