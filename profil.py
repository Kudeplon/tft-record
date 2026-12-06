"""
Onglet Profil
-------------
1. Vos compos : vos dernières parties lues dans l'API Riot (même sans enregistrement), regroupées par compo
   et comparées à la méta (donnees/compos.json).
2. Votre progression : notes et erreurs qui reviennent, d'après les résumés des parties analysées
   (donnees/resumes, gardés après la suppression des captures).

Usage : python profil.py   (met à jour donnees/profil.json)
"""

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "donnees" / "profil.json"
RESUMES = ICI / "donnees" / "resumes"
COMPOS = ICI / "donnees" / "compos.json"
FILES = {1100: "Classée", 1090: "Normale"}   # Hyper roll / Double up : plateaux trop différents, ignorés
NB_PARTIES = 40


def _lire(chemin: Path):
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except Exception:
        return None


def maj_parties(progression=print) -> dict:
    """Lit vos NB_PARTIES dernières parties dans l'API Riot et écrit donnees/profil.json."""
    import erreurs
    from noms import Objets
    from stats_riot import LimiteurRiot, partie

    if not (erreurs.FICHIER_CLE.exists() and erreurs.FICHIER_JOUEUR.exists()):
        raise RuntimeError("Clé API ou Riot ID manquant (onglet Réglages).")
    api = LimiteurRiot(erreurs.FICHIER_CLE.read_text(encoding="utf-8-sig").strip())
    nom, _, tag = erreurs.FICHIER_JOUEUR.read_text(encoding="utf-8-sig").strip().partition("#")
    base = f"https://{erreurs.REGION}.api.riotgames.com"
    puuid = api.get(f"{base}/riot/account/v1/accounts/by-riot-id/{nom}/{tag}")["puuid"]
    ids = api.get(f"{base}/tft/match/v1/matches/by-puuid/{puuid}/ids", count=NB_PARTIES)
    table = Objets()
    toutes = (_lire(COMPOS) or {}).get("compos", [])
    lues = []
    for i, m in enumerate(ids, 1):
        progression(f"{i}/{len(ids)} parties lues")
        info = partie(api, m).get("info", {})
        if info.get("queue_id") not in FILES:
            continue
        moi = next((p for p in info["participants"] if p["puuid"] == puuid), None)
        if not moi:
            continue
        plateau = erreurs.decrire_plateau(moi, table)
        ref = erreurs.compo_de_reference(moi, toutes, table)
        lues.append({
            "id": m, "set": info.get("tft_set_number"),
            "date": dt.datetime.fromtimestamp(info["game_datetime"] / 1000).strftime("%d/%m/%Y %H:%M"),
            "horodatage": info["game_datetime"],
            "file": FILES[info["queue_id"]], "placement": moi["placement"], "niveau": moi.get("level"),
            "style": erreurs.mon_style(moi, table),
            "traits": plateau["traits"][:2], "carry": plateau["carry"], "unites": plateau["unites"],
            "reference": ref and {"nom": ref["nom"], "style": ref.get("style"), "place_moy": ref["place_moy"],
                                  "top4": ref["top4"], "manquants": [
                                      u["nom"] for u in ref.get("plateau", []) if u["part"] >= 60
                                      and u["id"] not in {x["id"] for x in plateau["unites"]}]},
        })
    if lues:   # set actuel seulement
        dernier = max(p["set"] or 0 for p in lues)
        lues = [p for p in lues if (p["set"] or 0) == dernier]
    d = {"maj": dt.datetime.now().strftime("%d/%m/%Y %H:%M"), "joueur": f"{nom}#{tag}", "parties": lues}
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def _stats(places: list) -> dict:
    n = len(places)
    return {"n": n, "place_moy": round(sum(places) / n, 2), "top4": round(100 * sum(p <= 4 for p in places) / n),
            "victoires": sum(p == 1 for p in places)}


def vos_compos(parties: list) -> list:
    """Vos parties regroupées par compo (nom de la compo méta la plus proche, sinon vos 2 traits)."""
    groupes = defaultdict(list)
    for p in parties:
        cle = p["reference"]["nom"] if p["reference"] else " · ".join(p["traits"]) or "Compo inconnue"
        groupes[cle].append(p)
    sortie = []
    for nom, ps in groupes.items():
        ref = next((p["reference"] for p in ps if p["reference"]), None)
        manquants = Counter(u for p in ps for u in (p["reference"] or {}).get("manquants", []))
        derniere = max(ps, key=lambda p: p["horodatage"])
        sortie.append({
            "nom": nom, **_stats([p["placement"] for p in ps]),
            "style": Counter(p["style"] for p in ps).most_common(1)[0][0],
            "carrys": [c for c, _ in Counter(p["carry"] for p in ps if p["carry"]).most_common(2)],
            "meta": ref and {"place_moy": ref["place_moy"], "top4": ref["top4"], "style": ref["style"]},
            "manquants": [{"nom": u, "fois": n} for u, n in manquants.most_common(3) if n >= max(2, len(ps) / 2)],
            "unites": derniere["unites"],
            "places": [p["placement"] for p in sorted(ps, key=lambda p: p["horodatage"])],
        })
    sortie.sort(key=lambda c: (-c["n"], c["place_moy"]))
    return sortie


def _cle_erreur(c: dict) -> str:
    """Titre sans chiffres ni stages : « 40 PV perdus entre 3-5 et 4-2 » -> « PV perdus entre … et … »."""
    return c["categorie"] + "|" + re.sub(r"\s+", " ", re.sub(r"\d+(-\d+)?", "…", c["titre"])).strip()


def progression() -> dict:
    """Notes et erreurs qui reviennent sur les parties analysées (de la plus ancienne à la plus récente)."""
    RESUMES.mkdir(parents=True, exist_ok=True)
    for f in (ICI / "parties").glob("partie_*/analyse.json"):   # parties analysées avant l'onglet Profil
        cible = RESUMES / f"{f.parent.name}.json"
        if not cible.exists() and (a := _lire(f)):
            cible.write_text(json.dumps({
                "partie": a["partie"], "date": a["date"], "style": a["style"],
                "placement": a["riot"] and a["riot"]["placement"],
                "compo": a["riot"] and " · ".join(a["riot"]["traits"][:2]), "notes": a["notes"],
                "axe": a["axe"] and a["axe"]["titre"],
                "constats": [{k: c.get(k) for k in ("categorie", "gravite", "titre", "stage", "correction")}
                             for c in a["constats"]],
            }, ensure_ascii=False), encoding="utf-8")
    resumes =[r for f in sorted(RESUMES.glob("partie_*.json")) if (r := _lire(f))]
    erreurs_vues = defaultdict(list)
    for r in resumes:
        for c in r["constats"]:
            if c["gravite"] > 0:
                erreurs_vues[_cle_erreur(c)].append((r["date"], c))
    recurrentes = []
    for cle, liste in erreurs_vues.items():
        parties = {d for d, _ in liste}
        if len(parties) >= 2 or len(resumes) <= 2:
            date, exemple = liste[-1]
            recurrentes.append({"categorie": exemple["categorie"], "titre": exemple["titre"], "parties": len(parties),
                                "correction": exemple.get("correction"),
                                "gravite": max(c["gravite"] for _, c in liste), "derniere": date})
    recurrentes.sort(key=lambda e: (-e["parties"], -e["gravite"]))
    return {
        "nb": len(resumes),
        "parties": [{"date": r["date"], "placement": r["placement"], "compo": r["compo"], "style": r["style"],
                     "notes": r["notes"], "axe": r["axe"]} for r in resumes],
        "recurrentes": recurrentes[:8],
    }


def profil() -> dict:
    """Tout ce qu'affiche l'onglet Profil."""
    d = _lire(SORTIE)
    parties = (d or {}).get("parties", [])
    classees = [p for p in parties if p["file"] == "Classée"]
    styles = defaultdict(list)
    for p in parties:
        styles[p["style"]].append(p["placement"])
    return {
        "maj": d and d["maj"], "joueur": d and d["joueur"],
        "global": _stats([p["placement"] for p in parties]) if parties else None,
        "classees": _stats([p["placement"] for p in classees]) if classees else None,
        "styles": sorted(({"style": s, **_stats(pl)} for s, pl in styles.items()), key=lambda s: -s["n"]),
        "compos": vos_compos(parties),
        "dernieres": [{"date": p["date"], "placement": p["placement"], "file": p["file"]}
                      for p in sorted(parties, key=lambda p: p["horodatage"])],
        "progression": progression(),
    }


if __name__ == "__main__":
    maj_parties()
    p = profil()
    print(json.dumps({k: p[k] for k in ("global", "classees", "styles")}, ensure_ascii=False, indent=1))
    for c in p["compos"]:
        print(f"  {c['n']:>2} parties  {c['place_moy']:.2f}  {c['nom']}  (méta : {c['meta'] and c['meta']['place_moy']})")
    print(json.dumps(p["progression"]["recurrentes"], ensure_ascii=False, indent=1))
