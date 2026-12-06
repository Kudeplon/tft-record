"""
Lecture de l'interface de TFT sur une capture 2560x1440 : stage, niveau, or.
Utilise l'OCR intégré à Windows (aucun logiciel externe).
"""

import asyncio
import io
import re
import threading

from PIL import Image, ImageOps
from winrt.windows.graphics.imaging import BitmapDecoder
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

# Zones en 2560x1440 (gauche, haut, droite, bas)
ZONE_STAGE = (990, 4, 1090, 46)
ZONE_NIVEAU = (455, 1172, 560, 1215)
ZONE_OR = (1352, 1172, 1425, 1220)   # juste après l'icône de pièce
ZONE_CLASSEMENT = (2370, 220, 2475, 1110)  # colonne des PV du classement, à droite

_par_fil = threading.local()


def _moteur_ocr():
    """Un moteur d'OCR par fil d'exécution : un moteur ne lit qu'une image à la fois (lecture en parallèle)."""
    if not hasattr(_par_fil, "moteur"):
        _par_fil.moteur = OcrEngine.try_create_from_user_profile_languages()
    return _par_fil.moteur


async def _ocr_async(img: Image.Image) -> str:
    tampon = io.BytesIO()
    img.save(tampon, "PNG")
    flux = InMemoryRandomAccessStream()
    ecrivain = DataWriter(flux)
    ecrivain.write_bytes(tampon.getvalue())
    await ecrivain.store_async()
    flux.seek(0)
    decodeur = await BitmapDecoder.create_async(flux)
    bitmap = await decodeur.get_software_bitmap_async()
    resultat = await _moteur_ocr().recognize_async(bitmap)
    return resultat.text


def _preparer(img: Image.Image, zone) -> Image.Image:
    morceau = img.crop(zone).convert("L")
    morceau = morceau.resize((morceau.width * 4, morceau.height * 4), Image.LANCZOS)
    morceau = ImageOps.autocontrast(morceau)
    # Texte clair sur fond sombre -> on inverse pour avoir du noir sur blanc
    return ImageOps.invert(morceau).convert("RGB")


def ocr(img: Image.Image, zone) -> str:
    return asyncio.run(_ocr_async(_preparer(img, zone)))


async def _mots_async(img: Image.Image) -> list:
    tampon = io.BytesIO()
    img.save(tampon, "PNG")
    flux = InMemoryRandomAccessStream()
    ecrivain = DataWriter(flux)
    ecrivain.write_bytes(tampon.getvalue())
    await ecrivain.store_async()
    flux.seek(0)
    decodeur = await BitmapDecoder.create_async(flux)
    bitmap = await decodeur.get_software_bitmap_async()
    resultat = await _moteur_ocr().recognize_async(bitmap)
    return [(m.text, m.bounding_rect.x, m.bounding_rect.y, m.bounding_rect.width, m.bounding_rect.height)
            for ligne in resultat.lines for m in ligne.words]


def lire_pv(img: Image.Image, double_up: bool = False):
    """Vos PV, lus dans le classement à droite.
    Votre ligne se reconnaît à son chiffre nettement plus grand que ceux des autres joueurs
    (au moins 1,4 fois en solo). En Double Up, ce sont les PV de l'équipe, entre les deux partenaires :
    le chiffre de votre équipe n'est qu'environ 1,2 fois plus grand, et décalé vers la gauche.
    Renvoie les PV, ou None si la lecture est douteuse."""
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    mots = asyncio.run(_mots_async(_preparer(img, ZONE_CLASSEMENT)))
    nombres = sorted((h, int(t), x) for t, x, y, w, h in mots if t.isdigit() and int(t) <= 100)
    if len(nombres) < 2:
        return None
    rapport = nombres[-1][0] / nombres[-2][0]
    if rapport >= 1.4:
        return nombres[-1][1]
    if double_up and 1.12 <= rapport < 1.3 and nombres[-1][2] >= 150:
        return nombres[-1][1]
    return None   # pas de chiffre nettement plus grand que les autres


ZONE_TRAITS = (140, 340, 360, 1100)   # panneau des traits, à gauche


def lire_traits(img: Image.Image) -> dict:
    """Traits ACTIFS affichés dans le panneau de gauche : {nom affiché: nombre d'unités}.
    1. On lit les noms (ligne du haut de chaque trait).
    2. Un trait actif a une case sombre avec un chiffre blanc à gauche du nom : on découpe ces cases,
       on les met bout à bout dans une seule image et on lit les chiffres d'un coup (l'OCR lit mal un chiffre isolé)."""
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    gris = img.convert("L")
    x0, y0, x1, _ = ZONE_TRAITS
    mots = asyncio.run(_mots_async(_preparer(img, ZONE_TRAITS)))
    groupes = []   # [y en pixels de l'écran, [(x, mot)]]
    for t, x, y, w, h in sorted(mots, key=lambda m: m[2]):
        if re.search(r"\d|/|>", t) or len(t) < 2:
            continue
        ye = y0 + y / 4                       # _preparer agrandit 4 fois
        if groupes and abs(groupes[-1][0] - ye) < 10:
            groupes[-1][1].append((x, t))
        else:
            groupes.append([ye, [(x, t)]])
    lignes = [(ye, " ".join(t for _, t in sorted(ms))) for ye, ms in groupes]
    # Case du chiffre : à gauche du nom (x 148-182), centrée un peu sous le haut du nom.
    cases, noms = [], []
    for ye, nom in lignes:
        case = gris.crop((148, int(ye) - 4, 182, int(ye) + 40))
        if max(case.getdata()) < 200:         # pas de chiffre blanc : trait inactif
            continue
        cases.append(case)
        noms.append(nom)
    if not cases:
        return {}
    # L'OCR lit mal un chiffre seul, et l'ignore s'il est décalé en hauteur par rapport au nom.
    # On recompose donc chaque ligne « 4 HEARTSTEEL » (noir sur blanc) avec le chiffre aligné sur le nom,
    # et on empile les lignes des traits actifs dans une seule image.
    def noir(im):
        return im.point(lambda v: 0 if v > 175 else 255)
    pas = 60
    pile = Image.new("L", (300, len(noms) * pas + 20), 255)
    for i, (ye, _) in enumerate([l for l in lignes if l[1] in noms]):
        ye = int(ye)
        chiffre = noir(gris.crop((146, ye - 4, 184, ye + 42)))
        nom = noir(gris.crop((186, ye - 3, 388, ye + 19)))
        bc, bn = ImageOps.invert(chiffre).getbbox(), ImageOps.invert(nom).getbbox()
        if not bc or not bn:
            continue
        haut = 10 + i * pas
        pile.paste(chiffre.crop(bc), (6, haut))
        pile.paste(nom.crop(bn), (6 + bc[2] - bc[0] + 12, haut + (bc[3] - bc[1]) - (bn[3] - bn[1])))
    pile = pile.resize((pile.width * 2, pile.height * 2), Image.LANCZOS).convert("RGB")
    par_ligne = {}
    for t, x, y, w, h in asyncio.run(_mots_async(pile)):
        i = int((y + h / 2) // (pas * 2))
        if t.isdigit() and x < 100 and i not in par_ligne:
            par_ligne[i] = int(t)
    chiffres = [par_ligne.get(i) for i in range(len(noms))]
    return {nom: (c if c and 1 <= c <= 15 else None) for nom, c in zip(noms, chiffres)}


BOUTIQUE_X0, BOUTIQUE_PAS, BOUTIQUE_NOM = 735, 269, (4, 1395, 200, 1432)   # bande du nom en bas de chaque carte


def lire_boutique(img: Image.Image) -> list:
    """Les 5 cases de la boutique : nom affiché (texte brut lu), '' si la case est vide (unité achetée),
    None si illisible. Les 5 noms sont empilés dans une seule image pour un seul passage d'OCR."""
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    gris = img.convert("L")
    gauche, haut, droite, bas = BOUTIQUE_NOM
    pas = 60
    pile = Image.new("L", (droite - gauche + 20, 5 * pas + 20), 255)
    vides = []
    for i in range(5):
        x = BOUTIQUE_X0 + i * BOUTIQUE_PAS
        bande = gris.crop((x + gauche, haut, x + droite, bas))
        vides.append(max(bande.getdata()) < 150)    # pas de texte blanc : case vide
        pile.paste(bande.point(lambda v: 0 if v > 170 else 255), (10, 10 + i * pas))
    pile = pile.resize((pile.width * 2, pile.height * 2), Image.LANCZOS).convert("RGB")
    lignes = {}
    for t, x, y, w, h in asyncio.run(_mots_async(pile)):
        i = int((y + h / 2) // (pas * 2))
        if 0 <= i < 5 and not t.isdigit():
            lignes.setdefault(i, []).append((x, t))
    return ["" if vides[i] else (" ".join(t for _, t in sorted(lignes[i])) if i in lignes else None) for i in range(5)]


def lire_hud(img: Image.Image) -> dict:
    """Renvoie {'stage': '2-1' ou None, 'niveau': int ou None, 'or': int ou None}."""
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    texte_stage = ocr(img, ZONE_STAGE)
    m = re.search(r"([1-7])\s*[-–]\s*([1-7])", texte_stage)
    stage = f"{m.group(1)}-{m.group(2)}" if m else None

    texte_niveau = ocr(img, ZONE_NIVEAU)
    m = re.search(r"(\d{1,2})", texte_niveau)
    niveau = int(m.group(1)) if m and 1 <= int(m.group(1)) <= 10 else None

    texte_or = ocr(img, ZONE_OR).replace("O", "0").replace("o", "0")
    m = re.search(r"(\d{1,3})", texte_or)
    or_ = int(m.group(1)) if m else None
    return {"stage": stage, "niveau": niveau, "or": or_}


# ----------------------------- Augments -----------------------------
ZONE_TITRE_AUGMENTS = (1000, 220, 1560, 310)            # « Choisissez-en un »
CENTRES_CARTES = (710, 1280, 1850)                      # centre des 3 cartes d'augment
ZONE_NOM_CARTE = (-260, 690, 260, 765)                  # nom de l'augment, relatif au centre de la carte
ZONE_ICONE_CARTE = (-150, 440, 150, 720)
ZONE_AUGMENTS_CHOISIS = (580, 296, 760, 358)            # icônes des augments choisis, au-dessus du plateau


def ecran_augments(img: Image.Image):
    """Écran de choix d'augment : renvoie les 3 noms proposés (texte lu, None si illisible), sinon None."""
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    if "choisissez" not in ocr(img, ZONE_TITRE_AUGMENTS).lower():
        return None
    noms = []
    for c in CENTRES_CARTES:
        g, h, d, b = ZONE_NOM_CARTE
        texte = asyncio.run(_ocr_async(img.crop((c + g, h, c + d, b)).convert("RGB"))).strip()
        noms.append(texte or None)
    return noms


def _jaune(img: Image.Image):
    import numpy as np
    a = np.asarray(img.convert("RGB")).astype(float)
    return np.clip((a[..., 0] + a[..., 1]) / 2 - a[..., 2] - 30, 0, None)


def _signature(jaune, frac=0.15):
    """Forme jaune de l'icône, recadrée et réduite à 20x20, centrée et normée (pour une corrélation)."""
    import numpy as np
    m = jaune > 40
    if m.sum() < 30:
        return None
    r, c = m.mean(axis=1), m.mean(axis=0)
    ys, xs = np.where(r > frac * r.max())[0], np.where(c > frac * c.max())[0]
    y = jaune[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    v = np.asarray(Image.fromarray(np.clip(y, 0, 255).astype("uint8")).resize((20, 20), Image.BILINEAR)).astype(float)
    v -= v.mean()
    n = np.linalg.norm(v)
    return v / n if n else None


def icones_cartes(img: Image.Image) -> list:
    """Signature de l'icône de chacune des 3 cartes proposées."""
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    g, h, d, b = ZONE_ICONE_CARTE
    return [_signature(_jaune(img.crop((c + g, h, c + d, b)))) for c in CENTRES_CARTES]


def icone_augment_unique(img: Image.Image):
    """Signature de l'icône d'augment au-dessus du plateau, s'il y en a exactement une (après le 1er choix)."""
    import numpy as np
    if img.size != (2560, 1440):
        img = img.resize((2560, 1440))
    zone = img.crop(ZONE_AUGMENTS_CHOISIS)
    # Les icônes sont posées sur un carré presque noir : on ne garde que ses colonnes (pas le cadre doré du plateau).
    sombre = (np.asarray(zone.convert("RGB")).max(axis=2) < 40).mean(axis=0) > 0.3
    xs = np.where(sombre)[0]
    if len(xs) < 15:
        return None
    y = _jaune(zone)[:, xs.min():xs.max() + 1]
    occupe = (y > 40).sum(axis=0) >= 2
    blocs, x = [], 0
    while x < len(occupe):
        if occupe[x]:
            debut = x
            while x < len(occupe) and (occupe[x] or occupe[x + 1:x + 4].any()):
                x += 1
            if x - debut >= 15:
                blocs.append((debut, x))
        x += 1
    if len(blocs) != 1 or blocs[0][1] - blocs[0][0] > 70:
        return None
    d, f = blocs[0]
    return _signature(y[:, max(0, d - 2):f + 2])
