"""
Déduit les traits de chaque champion à partir des plateaux finaux de l'API Riot.

Ni l'API ni Data Dragon ne donnent les traits de chaque unité pour ce set. Mais sur chaque plateau,
l'API donne le nombre d'unités de chaque trait (num_units). Un trait T appartient à l'unité U si :
  1. T est actif sur (presque) tous les plateaux où U est présente ;
  2. compter U dans T ne dépasse jamais le num_units observé (on retire les candidats qui créent des excès).
Les emblèmes (objets « ..._Emblem ») ajoutent aussi une unité au trait : on en tient compte.
"""

import re
from collections import Counter, defaultdict

from noms import nom_trait


def _emblemes(unites: list) -> Counter:
    c = Counter()
    for u in unites:
        for i in u.get("itemNames", []):
            m = re.match(r"^(?:TFT\d*_Item_|DA_)?(.+?)(?:Emblem)?Item$|^(?:DA_)?(.+?)_Emblem$", i)
            if "Emblem" in i and m:
                c[nom_trait(m.group(1) or m.group(2))] += 1
    return c


def apprendre(infos: list, min_plateaux: int = 15) -> dict:
    """Renvoie {identifiant_unité: [traits]} (traits sous forme nettoyée, ex. 'Heartsteel')."""
    plateaux = []
    for info in infos:
        for p in info.get("participants", []):
            unites = {u["character_id"] for u in p.get("units", [])}
            if not unites:
                continue
            traits = {nom_trait(t["name"]): t.get("num_units", 0) for t in p.get("traits", [])}
            plateaux.append((unites, traits, _emblemes(p.get("units", []))))

    presence = Counter()
    avec_trait = defaultdict(Counter)
    for unites, traits, _ in plateaux:
        for u in unites:
            presence[u] += 1
            for t, n in traits.items():
                if n > 0:
                    avec_trait[u][t] += 1

    # 1. Candidats : trait présent sur au moins 98 % des plateaux de l'unité.
    candidats = {u: {t for t, k in avec_trait[u].items() if k / presence[u] >= 0.98}
                 for u in presence if presence[u] >= min_plateaux}

    # 2. On retire les candidats qui font dépasser le nombre d'unités observé pour le trait :
    #    à chaque tour, seulement le plus suspect par trait (celui qui est le plus souvent dans un plateau en excès).
    for _ in range(40):
        exces = defaultdict(Counter)   # trait -> unité -> nombre de plateaux en excès
        for unites, traits, emb in plateaux:
            for t, n in traits.items():
                membres = [u for u in unites if t in candidats.get(u, ())]
                if len(membres) + emb.get(t, 0) > n:
                    for u in membres:
                        exces[t][u] += 1
        retire = False
        for t, par_unite in exces.items():
            u, k = max(par_unite.items(), key=lambda x: x[1] / presence[x[0]])
            if k / presence[u] > 0.05:
                candidats[u].discard(t)
                retire = True
        if not retire:
            break
    return {u: sorted(ts) for u, ts in candidats.items()}
