"""
Conversion des identifiants de l'API Riot en noms lisibles.
Les identifiants changent selon les sets :
  unités  : 'TFT14_Vayne', 'Sett19', 'DrMundo19'          -> 'Vayne', 'Sett', 'DrMundo'
  traits  : 'TFT14_Juggernaut', 'Heartsteel19', 'DrMundo19_UniqueTrait' -> 'Juggernaut', 'Heartsteel', 'DrMundo'
  objets  : 'TFT_Item_Redemption', 'DA_SpiritVisage', 'TFT_Item_CorruptedInfinityEdge'
            -> nom anglais de donnees/objets.json ('Spirit Visage', 'Infinity Edge')
"""

import json
import re
from pathlib import Path

OBJETS = Path(__file__).resolve().parent / "donnees" / "objets.json"


def nom_unite(identifiant: str) -> str:
    s = re.sub(r"^(TFT\d*_|DA_)", "", identifiant)
    s = re.sub(r"^\d+_", "", s)          # 'DA_19_Ahri' -> 'Ahri'
    s = re.sub(r"\d+", "", s)            # 'Seraphine19_Indie' -> 'Seraphine_Indie'
    return s.replace("_", " ").strip()


def nom_trait(identifiant: str) -> str:
    s = re.sub(r"^(TFT\d*_|DA_)", "", identifiant)
    s = re.sub(r"_UniqueTrait$", "", s)
    return re.sub(r"\d+$", "", s)


def trait_unique(identifiant: str) -> bool:
    """Traits propres à un seul champion ('DrMundo19_UniqueTrait', 'Seraphine19_SuperstarTrait')."""
    return bool(re.search(r"\d+_\w*Trait$", identifiant))


def traits_principaux(participant: dict, nombre: int = 2) -> list:
    """Traits actifs les plus forts (palier le plus haut, puis nombre d'unités), hors traits uniques."""
    traits = [t for t in participant.get("traits", [])
              if t.get("tier_current", 0) > 0 and not trait_unique(t["name"])]
    traits.sort(key=lambda t: (-t.get("style", 0), -t.get("num_units", 0)))
    return traits[:nombre]


# Objets défensifs : une unité qui en porte surtout est un tank, pas le carry.
OBJETS_TANK = {"Gargoyle Stoneplate", "Warmog's Armor", "Spirit Visage", "Sunfire Cape", "Bramble Vest",
               "Dragon's Claw", "Evenshroud", "Protector's Vow", "Steadfast Heart", "Adaptive Helm"}


def choisir_carry(unites: list, table: "Objets"):
    """Le carry : l'unité qui porte le plus d'objets offensifs (puis la plus chère, puis la mieux étoilée)."""
    def offensifs(u):
        return sum(1 for i in u.get("itemNames", []) if (n := table.nom(i)) and n not in OBJETS_TANK)
    return max(unites, key=lambda u: (offensifs(u), u.get("rarity", 0), u.get("tier", 0)), default=None)


_CHAMPIONS = None


def _donnees_champions() -> dict:
    global _CHAMPIONS
    if _CHAMPIONS is None:
        f = Path(__file__).resolve().parent / "donnees" / "champions.json"
        _CHAMPIONS = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"champions": {}, "traits": {}}
    return _CHAMPIONS


def champion_fr(identifiant: str) -> str:
    """Nom français du champion (Data Dragon), sinon le nom nettoyé de l'identifiant."""
    c = _donnees_champions()["champions"].get(identifiant)
    return c["nom"] if c else nom_unite(identifiant)


def _simple(texte: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFD", texte.lower())
    return re.sub(r"[^a-z]", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def trait_canonique(texte_lu: str):
    """Nom français officiel d'un trait à partir du texte lu par l'OCR ('Magnat de la music' -> 'Magnat de la musique').
    None si rien ne correspond."""
    import difflib
    noms = set(_donnees_champions().get("traits", {}).values())
    lu = _simple(texte_lu)
    if len(lu) < 3:
        return None
    for n in noms:   # texte tronqué par l'écran : début identique
        s = _simple(n)
        if s == lu or (len(lu) >= 6 and (s.startswith(lu) or lu.startswith(s))):
            return n
    proches = difflib.get_close_matches(lu, {_simple(n): n for n in noms}.keys(), n=1, cutoff=0.75)
    return {_simple(n): n for n in noms}[proches[0]] if proches else None


def champion_canonique(texte_lu: str):
    """Nom français officiel d'un champion lu par l'OCR dans la boutique ('Renata Glasc' -> 'Renata Glasc'), sinon None."""
    import difflib
    if not texte_lu:
        return None
    noms = {_simple(c["nom"]): c["nom"] for c in _donnees_champions()["champions"].values()}
    lu = _simple(texte_lu)
    if lu in noms:
        return noms[lu]
    proches = difflib.get_close_matches(lu, noms.keys(), n=1, cutoff=0.75)
    return noms[proches[0]] if proches else None


_DEBLOCAGES = None


def deblocages() -> dict:
    """{identifiant: {condition, type, niveau_min?, or_min?}} : champions débloqués par une quête (donnees/deblocages.json)."""
    global _DEBLOCAGES
    if _DEBLOCAGES is None:
        f = Path(__file__).resolve().parent / "donnees" / "deblocages.json"
        _DEBLOCAGES = json.loads(f.read_text(encoding="utf-8"))["champions"] if f.exists() else {}
    return _DEBLOCAGES


def couts_officiels() -> dict:
    """{identifiant: coût en PO} d'après Data Dragon (coûts 1 à 5 seulement)."""
    return {k: v["cout"] for k, v in _donnees_champions()["champions"].items() if v.get("cout") in (1, 2, 3, 4, 5)}


def trait_fr(nom: str) -> str:
    """'Heartsteel' -> 'Cœur d'acier' (Data Dragon), sinon le nom tel quel."""
    return _donnees_champions().get("traits", {}).get(nom, nom)


def _cle(texte: str) -> str:
    return re.sub(r"[^a-z]", "", texte.lower())


def _brut(identifiant: str) -> str:
    s = re.sub(r"^(TFT\d*_Item_|DA_|TFT_Item_)", "", identifiant)
    return s.replace("Corrupted", "")


class Objets:
    """Table des objets complets standards : identifiant API -> nom anglais (clé de objets.json)."""

    def __init__(self):
        donnees = json.loads(OBJETS.read_text(encoding="utf-8"))
        self.objets = donnees["objets"]
        self.composants = donnees["composants"]
        self.recettes = {nom: o["recette"] for nom, o in self.objets.items()}
        self._table = {}
        for nom, o in self.objets.items():
            self._table[_cle(nom)] = nom                                   # 'spiritvisage'
            self._table[_cle(o["api"].replace("TFT_Item_", ""))] = nom     # 'redemption'

    def nom(self, identifiant: str):
        """Nom anglais de l'objet complet, ou None (composant, artefact, emblème, objet spécial)."""
        brut = _brut(identifiant)
        if brut.startswith(("Component_", "Artifact_")):
            return None
        return self._table.get(_cle(brut))

    def composant(self, identifiant: str):
        """Nom interne du composant ('NegatronCloak') si l'identifiant est un composant posé sur une unité."""
        brut = _brut(identifiant).replace("Component_", "")
        for c in self.composants:
            if _cle(c) == _cle(brut):
                return c
        return None

    def fr(self, nom: str) -> str:
        return self.objets[nom]["fr"] if nom in self.objets else nom
