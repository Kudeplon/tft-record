"""
tft-record - application
------------------------
Fenêtre façon launcher (sans barre Windows) : enregistreur intégré, historique des parties,
analyses pédagogiques, méta des compositions et réglages.

Lancement : double-clic sur le raccourci du Bureau, ou  pythonw app.py
"""

import base64
import ctypes
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import webview
from PIL import Image

ICI = Path(__file__).resolve().parent
os.chdir(ICI)
sys.path.insert(0, str(ICI))

import enregistreur as E  # noqa: E402

PARTIES = ICI / "parties"
COMPOS = ICI / "donnees" / "compos.json"
PLACEMENTS_PERSO = ICI / "donnees" / "placements_perso.json"   # {compo: {"Niveau 7" | "Plateau final": [...]}}
LIENS_AUTORISES = {"blitz": "https://blitz.gg/tft/comps"}      # pages ouvertes dans le navigateur (rien n'est copié)
FICHIER_CLE = ICI / "cle_riot.txt"
FICHIER_JOUEUR = ICI / "joueur.txt"
ICONE = ICI / "icone" / "icone.ico"
ICONES_OBJETS = ICI / "reference" / "objets"

fenetre = None


FILES_RIOT = {1100: "Classée", 1090: "Normale", 1160: "Double Up"}


def _lire_json(chemin: Path):
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except Exception:
        return None


class Api:
    """Fonctions appelées par l'interface (window.pywebview.api.<nom>)."""

    def __init__(self):
        self._thread = None
        self._analyses = {}        # partie -> {"fait", "total"} pendant une analyse lancée à la main
        self._stats = {"en_cours": False, "lignes": []}
        self._profil = None        # texte de progression pendant la mise à jour du profil

    # ---------- Fenêtre ----------
    def reduire(self):
        fenetre.minimize()

    def fermer(self):
        E.ARRET.set()
        fenetre.destroy()

    def ouvrir_dossier(self, partie=None):
        os.startfile(PARTIES / partie if partie else ICI)

    def ouvrir_lien(self, cle):
        """Ouvre une page connue dans le navigateur par défaut (l'application ne lit pas son contenu)."""
        import webbrowser
        if cle in LIENS_AUTORISES:
            webbrowser.open(LIENS_AUTORISES[cle])

    # ---------- Enregistreur ----------
    def demarrer(self):
        if self._thread and self._thread.is_alive():
            return True
        E.ARRET.clear()
        self._thread = threading.Thread(target=E.boucle_principale, daemon=True)
        self._thread.start()
        return True

    def arreter(self):
        E.ARRET.set()
        return True

    def etat(self):
        actif = bool(self._thread and self._thread.is_alive())
        etat = dict(E.ETAT)
        if not actif:
            etat["etat"] = "arrete"
        etat["journal"] = list(E.JOURNAL)[-6:]
        etat["analyses"] = dict(self._analyses)
        etat["profil"] = self._profil
        etat["stats"] = {"en_cours": self._stats["en_cours"], "lignes": self._stats["lignes"][-4:]}
        return etat

    # ---------- Parties ----------
    def parties(self):
        liste = []
        if not PARTIES.exists():
            return liste
        for d in sorted((p for p in PARTIES.glob("partie_*") if p.is_dir()), reverse=True):
            a = _lire_json(d / "analyse.json")
            riot = _lire_json(d / "riot.json")
            nb = len(list(d.glob("*.jpg")))
            if not a and nb == 0:
                continue
            liste.append({
                "nom": d.name,
                # partie_AAAA-MM-JJ_HH-MM-SS -> JJ/MM/AAAA HH:MM
                "date": f"{d.name[15:17]}/{d.name[12:14]}/{d.name[7:11]} {d.name[18:20]}:{d.name[21:23]}",
                "captures": nb,
                "analysee": bool(a),
                "placement": a and a["riot"] and a["riot"]["placement"],
                "style": a and a["style"],
                "traits": a and a["riot"] and a["riot"]["traits"][:2],
                "carry": a and a["riot"] and a["riot"]["carry"],
                "unites": a and a["riot"] and a["riot"].get("unites"),
                "duree_min": a and a["duree_min"],
                "notes": a and a["notes"],
                "axe": a and a["axe"] and a["axe"]["titre"],
                "en_cours": d.name == E.ETAT.get("partie"),
                # Type de partie, d'après l'API Riot (None tant que la partie n'est pas retrouvée).
                "file": riot and FILES_RIOT.get(riot["info"].get("queue_id"), "Autre"),
                "equipe_place": a and a.get("duo") and a["duo"]["equipe_place"],
            })
        return liste

    def analyse(self, partie):
        return _lire_json(PARTIES / partie / "analyse.json")

    def analyser(self, partie, refaire=False):
        """Lance l'analyse d'une partie en arrière-plan (suivi via etat()['analyses'])."""
        if partie in self._analyses:
            return False
        dossier = PARTIES / partie
        if refaire:
            for f in ("analyse.json", "riot.json"):
                (dossier / f).unlink(missing_ok=True)

        threading.Thread(target=self._analyser_maintenant, args=(partie,), daemon=True).start()
        return True

    def _analyser_maintenant(self, partie, automatique=False):
        """Analyse une partie (bloquant), progression visible dans etat()['analyses']."""
        import analyse
        self._analyses[partie] = {"fait": 0, "total": 1}
        try:
            analyse.analyser_partie(PARTIES / partie,
                                    lambda f, t: self._analyses.__setitem__(partie, {"fait": f, "total": t}))
            if automatique:
                E.log(f"Analyse reprise et terminée : {partie}")
        except Exception as e:
            E.log(f"Analyse impossible : {e}")
        finally:
            self._analyses.pop(partie, None)
            _js(f"app.analyseTerminee({json.dumps(partie)}, {'true' if automatique else 'false'})")

    def rattraper(self):
        """Au démarrage : analyse les parties enregistrées mais jamais analysées (application fermée pendant l'analyse…)."""
        if getattr(self, "_rattrapage", None):
            return self._rattrapage
        def tache():
            for d in sorted(PARTIES.glob("partie_*")):
                if (not d.is_dir() or (d / "analyse.json").exists() or d.name in self._analyses
                        or d.name == E.ETAT.get("partie") or not any(d.glob("*.jpg"))):
                    continue
                E.log(f"Partie pas encore analysée : {d.name}, analyse en cours...")
                self._analyser_maintenant(d.name, automatique=True)
        self._rattrapage = threading.Thread(target=tache, daemon=True)
        self._rattrapage.start()
        return self._rattrapage

    def image(self, partie, capture, largeur=960):
        """Une capture de la partie, réduite, en data URL."""
        chemin = PARTIES / partie / capture
        if not chemin.exists():
            return None
        img = Image.open(chemin)
        img.thumbnail((largeur, largeur))
        tampon = io.BytesIO()
        img.save(tampon, "JPEG", quality=82)
        return "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode()

    def captures(self, partie):
        """Toutes les captures d'une partie, avec le stage lu : [{c: fichier, t: secondes, s: stage}]."""
        d = _lire_json(PARTIES / partie / "lecture.json")
        if not d:
            return []
        stage, sortie = None, []
        for l in d["captures"]:
            stage = l.get("stage") or stage
            if (PARTIES / partie / l["capture"]).exists():
                sortie.append({"c": l["capture"], "t": l["t"], "s": stage})
        return sortie

    def icones_objets(self):
        sortie = {}
        for p in ICONES_OBJETS.glob("*.png"):
            sortie[p.stem.replace("TFT_Item_", "")] = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
        return sortie

    # ---------- Méta ----------
    def compos(self):
        from styles import DESCRIPTION, FENETRE_ROLL, REPERES_NIVEAUX
        import augments
        import placement
        donnees = _lire_json(COMPOS)
        for c in (donnees or {}).get("compos", []):
            c["augments"] = augments.pour_compo(c)   # déduits des descriptions officielles (pas de stats)
        if donnees:
            placement.pour_compos(donnees.get("compos", []))   # placement conseillé, calculé (l'API n'en donne pas)
            perso = _lire_json(PLACEMENTS_PERSO) or {}
            for c in donnees.get("compos", []):   # vos placements (glisser-déposer) remplacent le calcul
                mien = perso.get(c["nom"], {})
                if mien.get("Plateau final"):
                    c["placement"], c["placement_perso"] = mien["Plateau final"], True
                for e in c.get("niveaux") or []:
                    if mien.get(f"Niveau {e['niveau']}"):
                        e["placement"], e["placement_perso"] = mien[f"Niveau {e['niveau']}"], True
                    elif mien.get("Plateau final"):
                        # Un seul placement à faire : les niveaux reprennent les cases du plateau final.
                        e["placement"] = placement.depuis_final(e["placement"], mien["Plateau final"])
        return {"donnees": donnees, "descriptions": DESCRIPTION,
                "fenetres": {k: list(v) for k, v in FENETRE_ROLL.items()},
                "reperes": {k: {str(n): s for n, s in v.items()} for k, v in REPERES_NIVEAUX.items()}}

    def champions(self):
        """Champions du set (Data Dragon) et conditions de déblocage par quête, pour l'interface."""
        from noms import _donnees_champions, deblocages
        return {"champions": [{"id": k, "nom": v["nom"], "cout": v["cout"]}
                              for k, v in sorted(_donnees_champions()["champions"].items(),
                                                 key=lambda x: (x[1]["cout"], x[1]["nom"]))],
                "deblocages": deblocages()}

    def enregistrer_placement(self, compo, etape, cases):
        """Votre placement pour une étape d'une compo (None ou [] : retour au placement calculé)."""
        perso = _lire_json(PLACEMENTS_PERSO) or {}
        if cases:
            perso.setdefault(compo, {})[etape] = [
                {k: x[k] for k in ("id", "nom", "rangee", "colonne", "role") if k in x} for x in cases]
        else:
            perso.get(compo, {}).pop(etape, None)
            if compo in perso and not perso[compo]:
                del perso[compo]
        PLACEMENTS_PERSO.write_text(json.dumps(perso, ensure_ascii=False, indent=1), encoding="utf-8")
        return True

    def recettes(self):
        """{nom français de l'objet: [composants en français]} pour la page Préparer."""
        from noms import Objets
        t = Objets()
        return {o["fr"]: [t.composants.get(c, c) for c in o["recette"]] for o in t.objets.values()}

    def maj_stats(self):
        if self._stats["en_cours"]:
            return False
        self._stats = {"en_cours": True, "lignes": ["Démarrage…"]}

        def tache():
            try:
                p = subprocess.Popen([sys.executable.replace("pythonw", "python"), "-u", "stats_riot.py"], cwd=ICI,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                     errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for ligne in p.stdout:
                    if ligne.strip():
                        self._stats["lignes"].append(ligne.strip())
                p.wait()
                self._stats["lignes"].append("Terminé." if p.returncode == 0 else "Échec (voir le message ci-dessus).")
            except Exception as e:
                self._stats["lignes"].append(f"Échec : {e}")
            finally:
                self._stats["en_cours"] = False
                _js("app.statsTerminees()")

        threading.Thread(target=tache, daemon=True).start()
        return True

    # ---------- Profil ----------
    def profil(self, filtre="Classées"):
        import profil
        d = profil.profil(filtre)
        d["en_cours"] = self._profil
        return d

    def double_up(self):
        import profil
        d = profil.double_up()
        d["en_cours"] = self._profil
        return d

    def choisir_augment(self, partie, i):
        """Correction du 1er augment choisi (quand la lecture des captures n'est pas sûre), puis nouvelle analyse."""
        f = PARTIES / partie / "augment.json"
        d = _lire_json(f)
        if not d or not (0 <= int(i) < len(d["proposes"])):
            return False
        d["choisi_par_vous"] = int(i)
        f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        threading.Thread(target=self._analyser_maintenant, args=(partie,), daemon=True).start()
        return True

    def maj_auto(self):
        """À chaque ouverture de l'application : vos parties (Profil, Double Up), puis les stats de la méta."""
        def tache():
            if not (FICHIER_CLE.exists() and FICHIER_JOUEUR.exists()):
                return
            self.maj_profil()
            while self._profil:
                time.sleep(1)
            self.maj_stats()
        threading.Thread(target=tache, daemon=True).start()

    def maj_profil(self):
        if self._profil:
            return False
        self._profil = "Démarrage…"

        def tache():
            import profil
            try:
                profil.maj_parties(lambda t: setattr(self, "_profil", t))
                fin = "ok"
            except BaseException as e:   # SystemExit si la clé est refusée
                fin = f"Échec : {e}"
            finally:
                self._profil = None
            _js(f"app.profilTermine({json.dumps(fin)})")

        threading.Thread(target=tache, daemon=True).start()
        return True

    # ---------- Réglages ----------
    def reglages(self):
        c = _lire_json(COMPOS) or {}
        return {
            "riot_id": FICHIER_JOUEUR.read_text(encoding="utf-8-sig").strip() if FICHIER_JOUEUR.exists() else "",
            "cle_presente": FICHIER_CLE.exists() and bool(FICHIER_CLE.read_text(encoding="utf-8-sig").strip()),
            "stats": {"source": c.get("source"), "periode": c.get("periode"), "date": c.get("date_releve"),
                      "nb": len(c.get("compos", []))},
            "jours": E.JOURS_A_GARDER, "max_parties": E.PARTIES_A_GARDER,
            "intervalle": E.INTERVALLE_SECONDES, "fin_sans_hud": E.FIN_SANS_HUD_SECONDES,
        }

    def enregistrer_reglages(self, riot_id, cle):
        riot_id = (riot_id or "").strip()
        if riot_id:
            if "#" not in riot_id:
                return "Le Riot ID doit être de la forme Pseudo#TAG."
            FICHIER_JOUEUR.write_text(riot_id, encoding="utf-8")
        if cle and cle.strip():
            FICHIER_CLE.write_text(cle.strip(), encoding="utf-8")
        return "ok"


def _js(code: str):
    try:
        if fenetre:
            fenetre.evaluate_js(code)
    except Exception:
        pass


def _habiller_fenetre():
    """Icône tft-record dans la barre des tâches et coins arrondis (Windows 11)."""
    try:
        hwnd = fenetre.native.Handle.ToInt64()
        user32 = ctypes.windll.user32
        for taille, type_ in ((256, 1), (32, 0)):   # grande et petite icône
            h = user32.LoadImageW(None, str(ICONE), 1, taille if type_ else 32, taille if type_ else 32, 0x10)
            if h:
                user32.SendMessageW(hwnd, 0x0080, type_, h)  # WM_SETICON
        coin = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(coin), ctypes.sizeof(coin))
    except Exception:
        pass


def main():
    global fenetre
    try:  # icône propre dans la barre des tâches (et pas celle de Python)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("tft-record.app")
    except Exception:
        pass
    E.OUVRIR_RAPPORT = False
    api = Api()
    E.QUAND_ANALYSE_FINIE = lambda partie: _js(f"app.analyseTerminee({json.dumps(partie)}, true)")
    E.QUAND_ENREGISTREMENT_FINI = lambda partie: api.maj_profil()   # vos parties relues à chaque fin d'enregistrement
    fenetre = webview.create_window(
        "tft-record", url=str(ICI / "interface" / "index.html"), js_api=api,
        width=1320, height=840, min_size=(1100, 700), frameless=True, easy_drag=False,
        background_color="#010A13")
    fenetre.events.shown += _habiller_fenetre
    api.demarrer()   # l'enregistreur démarre avec l'application
    fenetre.events.loaded += api.rattraper   # puis on reprend les analyses interrompues
    fenetre.events.loaded += api.maj_auto    # et on met à jour vos parties et les stats de la méta
    webview.start(debug="--debug" in sys.argv)
    E.ARRET.set()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # sans console (pythonw), on montre l'erreur au lieu de se fermer en silence
        import traceback
        (ICI / "erreur_app.txt").write_text(traceback.format_exc(), encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(None, "tft-record n'a pas pu démarrer. Détails dans erreur_app.txt.",
                                         "tft-record", 0x10)
