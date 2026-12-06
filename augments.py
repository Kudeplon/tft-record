"""
Augments du set (liste officielle Data Dragon) et augments qui vont bien avec une compo.

L'API Riot ne donne pas les augments choisis dans ce set : impossible d'en tirer des statistiques
(taux de victoire, place moyenne). Les augments conseillés sont donc déduits de leur description officielle :
  1. augments de trait : ils parlent d'un trait de la compo (emblème, couronne, bonus de trait) ;
  2. augments d'objet : ils donnent ou renforcent un objet habituel des unités de la compo ;
  3. augments de style : relances pour les compos reroll, XP et niveaux pour les Fast 9 / Fast 10.

Usage : python augments.py   (télécharge la liste et les icônes ; à relancer à chaque patch)
"""

import json
import re
import unicodedata
from pathlib import Path

import requests

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "donnees" / "augments.json"
ICONES = ICI / "interface" / "augments"


def telecharger():
    version = requests.get("https://ddragon.leagueoflegends.com/api/versions.json", timeout=30).json()[0]
    base = f"https://ddragon.leagueoflegends.com/cdn/{version}"
    donnees = requests.get(f"{base}/data/fr_FR/tft-augments.json", timeout=60).json()["data"]
    ICONES.mkdir(parents=True, exist_ok=True)
    augments = {}
    for k, a in donnees.items():
        if re.search(r"_1[0-8]_", k):     # restes d'anciens sets
            continue
        image = a.get("image", {}).get("full")
        if image and not (ICONES / image).exists():
            r = requests.get(f"{base}/img/tft-augment/{image}", timeout=30)
            if r.ok:
                (ICONES / image).write_bytes(r.content)
        augments[k] = {"nom": a["name"], "description": re.sub(r"\s+", " ", a["description"]).strip(),
                       "image": image if image and (ICONES / image).exists() else None}
    SORTIE.write_text(json.dumps({"version": version, "augments": augments}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"{len(augments)} augments enregistrés (Data Dragon {version}).")


def _simple(t: str) -> str:
    t = unicodedata.normalize("NFD", str(t).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _mots(t: str) -> str:
    """Texte simplifié mot à mot (« Lame enragée » -> " lame enragee ") pour chercher un nom entier."""
    t = unicodedata.normalize("NFD", str(t).lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return " " + " ".join(re.findall(r"[a-z0-9]+", t)) + " "


def _contient(texte: str, nom: str) -> bool:
    return bool(nom.strip()) and _mots(nom) in _mots(texte)


_AUGMENTS = None


def liste() -> dict:
    global _AUGMENTS
    if _AUGMENTS is None:
        _AUGMENTS = json.loads(SORTIE.read_text(encoding="utf-8"))["augments"] if SORTIE.exists() else {}
    return _AUGMENTS


def _tous_les_traits() -> dict:
    """{nom anglais simplifié: nom français simplifié} de tous les traits du set (donnees/champions.json)."""
    f = ICI / "donnees" / "champions.json"
    traits = json.loads(f.read_text(encoding="utf-8")).get("traits", {}) if f.exists() else {}
    return {_simple(en): _simple(fr) for en, fr in traits.items() if len(_simple(en)) >= 3}


def trouver(nom_lu: str):
    """Augment lu à l'écran (OCR) -> {id, nom, description, image, traits: [traits français concernés]}, ou None."""
    import difflib
    if not nom_lu:
        return None
    augments = liste()
    par_nom = {_simple(a["nom"]): k for k, a in augments.items()}
    proche = difflib.get_close_matches(_simple(nom_lu), list(par_nom), n=1, cutoff=0.75)
    if not proche:
        return None
    k = par_nom[proche[0]]
    a = augments[k]
    f = ICI / "donnees" / "champions.json"
    traits = json.loads(f.read_text(encoding="utf-8")).get("traits", {}) if f.exists() else {}
    cle, texte = _simple(k), a["nom"] + " " + a["description"]
    lies = [fr for en, fr in traits.items()
            if len(_simple(en)) >= 3 and (_simple(en) in cle or _contient(texte, fr))]
    return {"id": k, "nom": a["nom"], "description": a["description"], "image": a.get("image"), "traits": lies}


def pour_compo(compo: dict) -> dict:
    """Augments qui vont avec la compo, par catégorie : {"traits": [...], "objets": [...], "style": [...]}.
    Chaque augment : {id, nom, description, image, raison}."""
    augments = liste()
    sortie = {"traits": [], "objets": [], "style": []}
    if not augments:
        return sortie
    traits = list(zip(compo.get("traits", []), compo.get("traits_fr", [])))
    a_moi = {_simple(en) for en, _ in traits} | {_simple(fr) for _, fr in traits}
    autres = {cle: fr for cle, fr in _tous_les_traits().items() if cle not in a_moi and fr not in a_moi}
    objets_carry = [o for u in compo.get("plateau", []) if u.get("carry") for o in u.get("objets", [])]
    objets = objets_carry + [o for u in compo.get("plateau", []) if not u.get("carry") for o in u.get("objets", [])]
    style = compo.get("style", "")
    for k, a in sorted(augments.items(), key=lambda x: x[1]["nom"]):
        cle, texte = _simple(k), _simple(a["nom"] + " " + a["description"])
        a = {"id": k, **a}
        trait = next((fr for en, fr in traits if _simple(en) in cle or _contient(a["nom"] + " " + a["description"], fr)), None)
        if trait:
            sortie["traits"].append({**a, "raison": f"trait {trait}"})
            continue
        # Augment lié à un autre trait (emblème, couronne, bonus) : pas pour cette compo.
        if any(en in cle or fr in texte for en, fr in autres.items()) or re.search(r"Crown|Circlet", k):
            continue
        objet = next((o for o in objets if _simple(o) and _simple(o) in texte), None)
        if objet:
            sortie["objets"].append({**a, "raison": f"objet {objet}" + (" (carry)" if objet in objets_carry else "")})
        elif style in ("Reroll", "Hyper roll") and re.search(r"relance", a["description"], re.I):
            sortie["style"].append({**a, "raison": "reroll : relances"})
        elif style in ("Fast 9", "Fast 10") and re.search(r"\bXP\b", a["description"]):
            sortie["style"].append({**a, "raison": f"{style} : XP"})
    # Les couronnes et diadèmes d'abord dans les traits ; les objets du carry d'abord.
    sortie["traits"].sort(key=lambda x: (not re.search(r"Crown|Circlet", x["id"]), x["nom"]))
    sortie["objets"].sort(key=lambda x: ("(carry)" not in x["raison"], x["nom"]))
    sortie = {"traits": sortie["traits"][:8], "objets": sortie["objets"][:4], "style": sortie["style"][:4]}
    sortie["top3"] = top3(sortie)
    return sortie


def top3(cat: dict) -> list:
    """Les 3 augments les plus adaptés : le meilleur de chaque catégorie (trait, objet, style),
    puis on complète avec les traits. C'est une pertinence, pas une statistique de victoire."""
    choix = [cat[k][0] for k in ("traits", "objets", "style") if cat.get(k)]
    for a in cat.get("traits", [])[1:] + cat.get("objets", [])[1:]:
        if len(choix) >= 3:
            break
        if a not in choix:
            choix.append(a)
    return choix[:3]


if __name__ == "__main__":
    telecharger()
