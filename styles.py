"""
Styles de jeu TFT, déduits d'un plateau final de l'API Riot.

  Hyper roll : au moins 2 unités 1 coût en 3★ (on roule tôt, niveau 4-5)
  Reroll     : au moins 2 unités 3★ de 1 à 3 coûts (on roule niveau 6-7)
  Fast 10    : niveau 10 atteint
  Fast 9     : niveau 9 et carry 5 coûts
  Fast 8     : le reste (carrys 4 coûts, montée au 8)
"""

from noms import choisir_carry

STYLES = ["Hyper roll", "Reroll", "Fast 8", "Fast 9", "Fast 10"]

# Rareté dans l'API Riot : 0 = 1 coût, 1 = 2 coûts, 2 = 3 coûts, 3 = 4 coûts, 4 = 5 coûts.
def cout(unite: dict) -> int:
    return unite.get("rarity", 0) + 1


# Repères de montée de niveau, par style (stage auquel le niveau est en général atteint).
REPERES_NIVEAUX = {
    "Hyper roll": {5: "3-1", 6: "3-5", 7: "4-2", 8: "4-5"},
    "Reroll":     {5: "2-5", 6: "3-2", 7: "4-1", 8: "4-5"},
    "Fast 8":     {5: "2-5", 6: "3-2", 7: "3-5", 8: "4-2"},
    "Fast 9":     {5: "2-5", 6: "3-2", 7: "3-5", 8: "4-2", 9: "5-1"},
    "Fast 10":    {5: "2-5", 6: "3-2", 7: "3-5", 8: "4-2", 9: "5-1", 10: "5-5"},
}

# Moment habituel du gros roll (rolldown), par style : (début, fin) et niveau visé.
FENETRE_ROLL = {
    "Hyper roll": ("2-1", "3-2", "4-5"),
    "Reroll":     ("3-1", "3-5", "6-7"),
    "Fast 8":     ("4-1", "4-5", "8"),
    "Fast 9":     ("5-1", "5-3", "9"),
    "Fast 10":    ("5-2", "5-5", "10"),
}

DESCRIPTION = {
    "Hyper roll": "On reste niveau 4-5 et on roule tôt pour passer des unités 1 coût en 3★.",
    "Reroll": "On s'arrête niveau 6-7 pour passer des unités 2 ou 3 coûts en 3★.",
    "Fast 8": "On garde l'or pour monter niveau 8 vers 4-2, puis on roule pour les 4 coûts.",
    "Fast 9": "On monte niveau 9 pour jouer des carrys 5 coûts (légendaires).",
    "Fast 10": "On garde l'or pour monter jusqu'au niveau 10 et un plateau plein de 5 coûts.",
}


def famille(participant: dict) -> str:
    """'Hyper roll', 'Reroll' ou 'Fast' (montée de niveau). Pour regrouper les stats sans dépendre du niveau
    final : un joueur qui survit longtemps monte forcément plus haut, ce qui fausserait Fast 9 / Fast 10."""
    trois_etoiles = [cout(u) for u in participant.get("units", []) if u.get("tier") == 3]
    if sum(1 for c in trois_etoiles if c == 1) >= 2:
        return "Hyper roll"
    if sum(1 for c in trois_etoiles if c <= 3) >= 2:
        return "Reroll"
    return "Fast"


def nommer_fast(cout_carry: float, part_niveau_10: float) -> str:
    """Nom du style d'une compo 'Fast', d'après le coût habituel de son carry."""
    if part_niveau_10 >= 0.5:
        return "Fast 10"
    return "Fast 9" if cout_carry >= 4.5 else "Fast 8"


def style_plateau(participant: dict, table) -> str:
    unites = participant.get("units", [])
    f = famille(participant)
    if f != "Fast":
        return f
    niveau = participant.get("level", 0)
    if niveau >= 10:
        return "Fast 10"
    carry = choisir_carry(unites, table) if unites else None
    if niveau >= 9 and carry and cout(carry) >= 5:
        return "Fast 9"
    return "Fast 8"
