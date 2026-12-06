"""
tft-record - enregistreur automatique de parties TFT
----------------------------------------------------
- Surveille l'application TFT (ou le client LoL).
- Reconnaît l'écran de partie (stage, « Niv. ») : les menus et le salon ne sont pas enregistrés.
- Prend une capture d'écran toutes les X secondes pendant la partie.
- S'arrête tout seul à la fin de la partie (retour aux menus ou jeu fermé), puis analyse la partie.
- N'affiche RIEN en jeu, ne lit pas la mémoire du jeu, ne clique pas.

Usage :
    python enregistreur.py          (mode normal)
    python enregistreur.py --test   (une capture tout de suite, pour vérifier)
"""

import argparse
import ctypes
import datetime as dt
import os
import shutil
import sys
import threading
import time
from collections import deque
from pathlib import Path

import mss
import psutil
from PIL import Image

import lecture_hud

# ----------------------------- Réglages -----------------------------
INTERVALLE_SECONDES = 4      # temps entre deux captures
QUALITE_JPEG = 85            # 1-100 : plus haut = plus net mais plus lourd
JOURS_A_GARDER = 7           # les parties plus vieilles que ce nombre de jours sont supprimées
PARTIES_A_GARDER = 15        # au-delà de ce nombre, les parties les plus anciennes sont supprimées
RESOLUTION_ATTENDUE = (2560, 1440)
ANALYSE_AUTOMATIQUE = True   # analyse la partie et ouvre le rapport dès la fin de la partie
DETECTIONS_POUR_DEMARRER = 2 # détections de suite de l'interface de partie avant d'enregistrer
VERIFICATION_SECONDES = 3    # hors partie : temps entre deux vérifications de l'écran
FIN_SANS_HUD_SECONDES = 60   # sans interface de partie pendant ce temps : la partie est finie
# --------------------------------------------------------------------

# Processus surveillés : l'application TFT autonome, et l'ancien client de LoL (TFT y est aussi jouable).
PROCESSUS_TFT = "tftclient-win64-shipping.exe"
PROCESSUS_LOL = "league of legends.exe"
DOSSIER = Path(__file__).resolve().parent / "parties"

# Sans ça, avec une mise à l'échelle Windows (125 %, 150 %), les coordonnées seraient faussées.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

# --- Pilotage depuis l'application (app.py) ---
ARRET = threading.Event()        # demandé par l'application pour arrêter l'enregistreur
OUVRIR_RAPPORT = True            # en ligne de commande : ouvre rapport.txt ; dans l'application : non
QUAND_ANALYSE_FINIE = None       # fonction appelée avec le nom de la partie analysée
QUAND_ENREGISTREMENT_FINI = None # fonction appelée à chaque fin d'enregistrement (après l'analyse)
JOURNAL = deque(maxlen=50)       # dernières lignes du journal, affichées dans l'application
ETAT = {"etat": "arrete", "partie": None, "captures": 0, "stage": None, "analyse": None}


class Arret(Exception):
    pass


def _dormir(secondes: float) -> None:
    if ARRET.wait(secondes):
        raise Arret


def log(message: str) -> None:
    ligne = f"[{dt.datetime.now():%H:%M:%S}] {message}"
    JOURNAL.append(ligne)
    if sys.stdout:   # absent quand le programme est lancé sans console (pythonw)
        print(ligne, flush=True)
    DOSSIER.mkdir(parents=True, exist_ok=True)
    with open(DOSSIER / "journal.txt", "a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def jeu_lance():
    """Renvoie 'tft' (application TFT), 'lol' (client LoL) ou None si aucun jeu n'est ouvert."""
    noms = {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
    if PROCESSUS_TFT in noms:
        return "tft"
    if PROCESSUS_LOL in noms:
        return "lol"
    return None


def ouvrir_capture():
    # mss >= 10 renomme mss.mss en mss.MSS
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def capturer(sct, chemin: Path):
    ecran = sct.monitors[1]  # écran principal
    brut = sct.grab(ecran)
    img = Image.frombytes("RGB", brut.size, brut.bgra, "raw", "BGRX")
    img.save(chemin, "JPEG", quality=QUALITE_JPEG)
    return brut.size


def date_partie(dossier: Path) -> dt.datetime:
    """Date de la partie, lue dans le nom du dossier (partie_AAAA-MM-JJ_HH-MM-SS)."""
    try:
        return dt.datetime.strptime(dossier.name, "partie_%Y-%m-%d_%H-%M-%S")
    except ValueError:
        return dt.datetime.fromtimestamp(dossier.stat().st_mtime)


def supprimer_anciennes_parties() -> None:
    parties = sorted((d for d in DOSSIER.iterdir() if d.is_dir() and d.name.startswith("partie_")),
                     key=date_partie, reverse=True)
    limite = dt.datetime.now() - dt.timedelta(days=JOURS_A_GARDER)
    for i, d in enumerate(parties):
        if date_partie(d) < limite:
            raison = f"plus de {JOURS_A_GARDER} jours"
        elif i >= PARTIES_A_GARDER:
            raison = f"plus de {PARTIES_A_GARDER} parties"
        else:
            continue
        shutil.rmtree(d)
        log(f"Ancienne partie supprimée ({raison}) : {d.name}")


def mode_test() -> None:
    chemin = DOSSIER / f"test_{dt.datetime.now():%Y%m%d_%H%M%S}.jpg"
    with ouvrir_capture() as sct:
        taille = capturer(sct, chemin)
    log(f"Capture de test enregistrée : {chemin}")
    log(f"Résolution capturée : {taille[0]}x{taille[1]} - {chemin.stat().st_size // 1024} Ko")
    if tuple(taille) != RESOLUTION_ATTENDUE:
        log(f"ATTENTION : résolution différente de {RESOLUTION_ATTENDUE[0]}x{RESOLUTION_ATTENDUE[1]}. "
            "Vérifiez l'écran principal et la résolution Windows.")


def grab(sct) -> Image.Image:
    brut = sct.grab(sct.monitors[1])  # écran principal
    return Image.frombytes("RGB", brut.size, brut.bgra, "raw", "BGRX")


def lire_ecran(img: Image.Image):
    """Renvoie (interface de partie visible ?, stage lu ou None)."""
    try:
        hud = lecture_hud.lire_hud(img)
    except Exception:
        return False, None
    return bool(hud["stage"] or hud["niveau"]), hud["stage"]


def stage_en_nombre(stage: str) -> int:
    a, b = stage.split("-")
    return int(a) * 10 + int(b)

def terminer_partie(dossier_partie: Path, captures: list, dernier_hud: float) -> None:
    # On retire les captures prises après la fin de la partie (écran de fin, menus).
    for chemin, instant in captures:
        if instant > dernier_hud + INTERVALLE_SECONDES:
            chemin.unlink(missing_ok=True)
    restantes = list(dossier_partie.glob("*.jpg"))
    taille_mo = sum(f.stat().st_size for f in restantes) / 1024 / 1024
    log(f"Partie terminée : {len(restantes)} captures, {taille_mo:.1f} Mo, dans {dossier_partie.name}")
    if not restantes:
        shutil.rmtree(dossier_partie, ignore_errors=True)
    elif ANALYSE_AUTOMATIQUE:
        try:
            import analyse
            log("Analyse de la partie en cours...")
            ETAT["etat"] = "analyse"

            def progression(fait, total):
                ETAT["analyse"] = {"partie": dossier_partie.name, "fait": fait, "total": total}

            chemin_rapport = analyse.analyser_partie(dossier_partie, progression)
            log(f"Rapport prêt : {chemin_rapport}")
            if OUVRIR_RAPPORT:
                os.startfile(chemin_rapport)  # ouvre le rapport (Bloc-notes)
            if QUAND_ANALYSE_FINIE:
                QUAND_ANALYSE_FINIE(dossier_partie.name)
        except Exception as e:  # l'analyse ne doit jamais bloquer l'enregistreur
            log(f"Analyse impossible : {e}")
        finally:
            ETAT["analyse"] = None
    if QUAND_ENREGISTREMENT_FINI and restantes:
        try:
            QUAND_ENREGISTREMENT_FINI(dossier_partie.name)
        except Exception as e:
            log(f"Mise à jour des parties impossible : {e}")
    supprimer_anciennes_parties()
    log("En attente de la partie suivante...")


def boucle_principale() -> None:
    log("tft-record démarré. En attente d'une partie...")
    supprimer_anciennes_parties()  # ménage au démarrage, même sans nouvelle partie
    # Pendant la boucle : partie = {"dossier", "captures", "t0", "stage_max"} quand une partie est en cours ;
    # en_attente = captures où le stage a reculé, en attente de confirmation (nouvelle partie ?).

    def nouvelle_partie(instant):
        nom = f"partie_{dt.datetime.now():%Y-%m-%d_%H-%M-%S}"
        dossier = DOSSIER / nom
        dossier.mkdir(parents=True, exist_ok=True)
        log(f"Partie détectée : enregistrement dans {nom}")
        return {"dossier": dossier, "captures": [], "t0": instant, "stage_max": 0}

    def enregistrer(p, img, instant):
        chemin = p["dossier"] / f"{len(p['captures']):04d}_{int(instant - p['t0']):05d}s.jpg"
        img.save(chemin, "JPEG", quality=QUALITE_JPEG)
        p["captures"].append((chemin, instant))

    ARRET.clear()
    try:
        _boucle(nouvelle_partie, enregistrer)
    except Arret:
        log("Enregistreur arrêté.")
    finally:
        ETAT.update(etat="arrete", partie=None, captures=0, stage=None)


def _boucle(nouvelle_partie, enregistrer) -> None:
    """Boucle de l'enregistreur. S'arrête (exception Arret) quand ARRET est demandé.
    Une partie interrompue par l'arrêt garde ses captures : on peut l'analyser depuis l'historique."""
    partie, detections, dernier_hud, en_attente, jeu_vu = None, 0, 0.0, [], False
    with ouvrir_capture() as sct:
        while True:
            if not jeu_lance():
                if partie:
                    log("Jeu fermé.")
                    terminer_partie(partie["dossier"], partie["captures"], dernier_hud)
                    partie, detections, en_attente = None, 0, []
                jeu_vu = False
                ETAT.update(etat="jeu_ferme", partie=None, captures=0, stage=None)
                _dormir(5)
                continue
            if not jeu_vu:
                log("Jeu ouvert. Les menus ne sont pas enregistrés, seulement les parties.")
                jeu_vu = True

            maintenant = time.time()
            try:
                img = grab(sct)
            except Exception as e:  # une capture ratée ne doit pas arrêter l'enregistreur
                log(f"Capture ratée : {e}")
                _dormir(INTERVALLE_SECONDES)
                continue
            hud, stage = lire_ecran(img)

            # Pas de partie en cours : on attend 2 détections de suite avant de commencer.
            if partie is None:
                ETAT.update(etat="attente_partie", partie=None, captures=0, stage=None)
                if hud:
                    dernier_hud = maintenant
                detections = detections + 1 if hud else 0
                if detections < DETECTIONS_POUR_DEMARRER:
                    _dormir(VERIFICATION_SECONDES)
                    continue
                partie = nouvelle_partie(maintenant)

            # Le stage recule d'au moins un stage entier (ex. 5-3 -> 1-2) : une nouvelle partie a commencé.
            # On attend 2 lectures de suite pour ne pas couper sur une erreur de lecture.
            recul = stage is not None and stage_en_nombre(stage) <= partie["stage_max"] - 10
            if recul:
                en_attente.append((img, maintenant))
                if len(en_attente) >= DETECTIONS_POUR_DEMARRER:
                    log(f"Le stage est revenu à {stage} : nouvelle partie.")
                    terminer_partie(partie["dossier"], partie["captures"], dernier_hud)
                    partie = nouvelle_partie(en_attente[0][1])
                    for im, instant in en_attente:
                        enregistrer(partie, im, instant)
                    partie["stage_max"] = stage_en_nombre(stage)
                    dernier_hud, en_attente = maintenant, []
                _dormir(INTERVALLE_SECONDES)
                continue
            for im, instant in en_attente:  # fausse alerte : ces captures restent dans la partie
                enregistrer(partie, im, instant)
            en_attente = []

            if hud:
                dernier_hud = maintenant
            if stage:
                partie["stage_max"] = max(partie["stage_max"], stage_en_nombre(stage))
            enregistrer(partie, img, maintenant)
            ETAT.update(etat="enregistrement", partie=partie["dossier"].name,
                        captures=len(partie["captures"]), stage=stage or ETAT["stage"])

            # Plus d'interface de partie depuis un moment : la partie est finie (retour aux menus).
            if maintenant - dernier_hud > FIN_SANS_HUD_SECONDES:
                terminer_partie(partie["dossier"], partie["captures"], dernier_hud)
                partie, detections = None, 0
            _dormir(INTERVALLE_SECONDES)

def main() -> None:
    parser = argparse.ArgumentParser(description="tft-record : enregistreur automatique de parties TFT")
    parser.add_argument("--test", action="store_true", help="prendre une seule capture tout de suite")
    args = parser.parse_args()

    DOSSIER.mkdir(parents=True, exist_ok=True)
    try:
        mode_test() if args.test else boucle_principale()
    except KeyboardInterrupt:
        log("tft-record arrêté.")


if __name__ == "__main__":
    main()
