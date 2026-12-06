"""
Télécharge les icônes et les noms français des champions TFT depuis Data Dragon (données officielles de Riot).
À relancer à chaque nouveau set :  python icones_champions.py

Résultat :
  interface/champions/<identifiant>.png   (icônes affichées dans l'application)
  donnees/champions.json                  ({identifiant: {"nom": ..., "cout": ...}})
"""

import io
import json
from pathlib import Path

import requests
from PIL import Image

ICI = Path(__file__).resolve().parent
DOSSIER = ICI / "interface" / "champions"
SORTIE = ICI / "donnees" / "champions.json"
TAILLE = 96   # px : assez net pour l'affichage, léger


def main():
    version = requests.get("https://ddragon.leagueoflegends.com/api/versions.json", timeout=30).json()[0]
    base = f"https://ddragon.leagueoflegends.com/cdn/{version}"
    donnees = requests.get(f"{base}/data/fr_FR/tft-champion.json", timeout=60).json()["data"]
    DOSSIER.mkdir(parents=True, exist_ok=True)
    champions = {}
    for ident, c in donnees.items():
        champions[ident] = {"nom": c["name"], "cout": c.get("cost") or c.get("tier")}
        fichier = DOSSIER / f"{ident}.png"
        if fichier.exists():
            continue
        # « icon » : portrait carré 128 px (« full » est une illustration large).
        r = requests.get(f"{base}/img/tft-champion/{c['image'].get('icon') or c['image']['full']}", timeout=30)
        if r.status_code != 200:
            print(f"  icône absente : {ident}")
            continue
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
        img.resize((TAILLE, TAILLE), Image.LANCZOS).save(fichier, optimize=True)
    from noms import nom_trait
    traits = requests.get(f"{base}/data/fr_FR/tft-trait.json", timeout=60).json()["data"]
    traits_fr = {nom_trait(ident): t["name"] for ident, t in traits.items()}   # 'Heartsteel' -> 'Cœur d'acier'
    SORTIE.write_text(json.dumps({"version": version, "champions": champions, "traits": traits_fr},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(champions)} champions (Data Dragon {version}) -> {DOSSIER}")


if __name__ == "__main__":
    main()
