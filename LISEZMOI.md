# tft-record

Enregistre automatiquement vos parties TFT en captures d'écran, pour les analyser **après** la partie.
Rien ne s'affiche pendant la partie, le programme ne touche ni au jeu ni à sa mémoire et ne clique jamais.

## Avant la première utilisation

0. Installez Python 3 (Microsoft Store ou python.org, en cochant « Add Python to PATH »).
   Au premier lancement, les fichiers `.bat` installent tout seuls les modules nécessaires.
1. Dans TFT : **Paramètres → Vidéo → Mode fenêtre : « Sans bordure »**.
   En plein écran exclusif, les captures risquent d'être noires.
2. Double-cliquez sur **Tester la capture.bat**.
   Une image `test_....jpg` apparaît dans le dossier `parties`. Ouvrez-la pour vérifier qu'elle montre bien tout l'écran, en 2560×1440.

## L'application

Double-cliquez sur le raccourci **tft-record** du Bureau (ou sur **Lancer tft-record.bat**, qui vérifie aussi les modules).
L'enregistreur démarre avec l'application ; laissez-la ouverte (vous pouvez la réduire) pendant que vous jouez.

- **Accueil** : état de l'enregistreur (bouton Démarrer / Arrêter), dernière partie analysée, top 5 de la méta, journal.
- **Analyse** : axe de progrès n°1, courbes de PV, d'or et de niveau (comparé au repère de votre style),
  puis chaque erreur expliquée (ce qui s'est passé, pourquoi, quoi faire) avec la capture du moment, les points forts,
  vos composants du début et les 10 compos qui collaient le mieux.
- **Méta** : les compos du moment par style (Hyper roll, Reroll, Fast 8, Fast 9, Fast 10), avec leurs 3 augments les plus adaptés.
  Une recherche classe les compos du plus haut au plus bas taux de victoire (1re place).
- **Placement** (fiche compo de la Méta et page Préparer) : où poser vos unités, pour chaque niveau et le plateau final.
  L'API Riot ne donne pas les positions : le placement est calculé. Le rôle de chaque unité vient des objets des meilleurs
  joueurs, classés d'après leurs stats officielles (fichiers du jeu via CommunityDragon, `donnees/objets_stats.json`) ;
  la portée vient des données officielles de Riot (`donnees/portees.json`, corrigées dans `placement.py` pour TFT).
  Le plateau est modifiable par glisser-déposer (par exemple pour reproduire un placement vu sur Blitz.gg, bouton dans la fiche) :
  votre placement est enregistré pour la compo (`donnees/placements_perso.json`, non versionné). Placez le plateau final :
  les niveaux précédents reprennent les mêmes cases. « revenir au calcul » efface votre placement.
  Le carry est dans le coin, les 3 cases autour de lui occupées (garde du corps + unités à distance) contre les assassins.
- **Historique** : vos parties enregistrées, rangées par type, avec la place, le style, une note par domaine et l'axe de progrès. L'onglet « Classées et normales » indique le type de chaque partie ;
  l'onglet « Double Up » montre vos parties en duo et les compos jouées par vous et votre partenaire.
- **Profil** : statistiques de vos parties classées (par défaut), normales ou Double Up (place d'équipe, top 2, partenaires).

À chaque ouverture, l'application lit vos 60 dernières parties dans l'API Riot (classées, normales, Double Up),
puis met à jour les stats de la méta. Vos parties sont aussi relues à chaque fin d'enregistrement.
- **Réglages** : Riot ID et clé API Riot.

Analyses faites : économie (intérêts, or qui dort), montées de niveau selon le style, gros rolls (moment et pertinence),
composants qui dorment sur le banc, PV et séries (moment où la partie bascule), compo contestée par d'autres joueurs,
choix de compo par rapport aux composants du début.
Le 1er augment est lu sur les captures (écran de choix, puis icône au-dessus du plateau) : il oriente les compos conseillées
et l'analyse vérifie que la compo finale l'a exploité. Si la lecture n'est pas sûre, cliquez sur le bon augment dans l'analyse.
En Double Up : PV de l'équipe, plateau du partenaire, unités en commun, équilibre du duo.

Icônes et noms français des champions et des traits : Data Dragon (données officielles de Riot).
À chaque nouveau set, lancez `python icones_champions.py`, puis relancez l'application (les stats de la méta se recalculent à l'ouverture).
À chaque patch, lancez aussi `python augments.py` (liste officielle des augments, pour les fiches compo),
et vérifiez `donnees/deblocages.json` (champions à débloquer par quête).

`enregistreur.py` fonctionne encore seul en console (`python enregistreur.py`) : il ouvre alors `rapport.txt` à la fin de chaque partie.

## Fonctionnement de l'enregistreur

1. Jouez normalement. L'enregistreur :
   - repère l'écran de partie (stage en haut, « Niv. » en bas) : les menus et le salon ne sont **pas** enregistrés ;
   - prend une capture toutes les 4 secondes pendant la partie ;
   - s'arrête tout seul à la fin de la partie (60 s sans écran de partie, stage qui revient en arrière au début d'une nouvelle partie, ou jeu fermé), puis affiche l'analyse ;
   - recommence à la partie suivante, sans avoir à fermer TFT.
   La fenêtre de TFT doit être sur l'écran principal.
2. Chaque partie est rangée dans `parties\partie_AAAA-MM-JJ_HH-MM-SS\`.
   Les fichiers sont nommés `numéro_secondes.jpg`, par exemple `0042_00168s.jpg` = 42e capture, prise 168 s après le début.
3. Pour ne pas remplir le disque, les parties de plus de 7 jours sont supprimées automatiquement, et au maximum 15 parties sont gardées.
   Le ménage se fait au démarrage de l'enregistreur et après chaque partie.

Pour quitter : fermez l'application (la croix en haut à droite).

## Analyse après partie : quelle composition jouer avec vos objets ?

À la fin de chaque partie, l'enregistreur lance l'analyse et ouvre `rapport.txt` (dans le dossier de la partie) :

- il lit la colonne d'objets à gauche du plateau sur les captures des 9 premières minutes ;
- il en déduit les composants obtenus en début de partie (Ceinture, Larme, Arc…) ;
- il classe les compositions de `donnees\compos.json` selon les objets clés que ces composants permettaient de construire, puis selon leurs statistiques.

Pour analyser une partie à la main :

```
python analyse.py                                   (dernière partie)
python analyse.py parties\partie_2026-12-05_23-38-08
python analyse.py --objets "GiantsBelt,TearOfTheGoddess,RecurveBow"
```

Le rapport contient aussi une partie **« Erreurs possibles »** :

1. **Économie** : intérêts perdus entre 2-5 et 4-1, or qui dort au-delà de 60 PO (or lu sur les captures).
2. **Montées de niveau** : comparées aux repères d'une partie standard (5 en 2-5, 6 en 3-2, 7 en 3-5, 8 en 4-2, 9 en 5-1).
   Non jugées si votre composition est un reroll.
3. **Choix de composition** : votre composition finale (via l'API Riot) comparée aux compositions conseillées
   pour vos composants de début de partie, et composants qui n'ont servi à rien.

### Fichiers à remplir

- `cle_riot.txt` : votre clé API Riot (une clé de développement expire toutes les 24 h).
- `joueur.txt` : votre Riot ID, par exemple `Pseudo#EUW`.

### Statistiques des compositions

`donnees\compos.json` est calculé avec l'API officielle de Riot, à partir des parties classées
des 300 meilleurs joueurs EUW des 14 derniers jours (en début de set, ce sont des Diamant / Émeraude).

```
python stats_riot.py            (télécharge les nouvelles parties, ~10 à 30 min ; à relancer à chaque patch)
python stats_riot.py --cache    (recalcule à partir des parties déjà téléchargées, quelques secondes)
```
Pour désactiver l'analyse automatique : `ANALYSE_AUTOMATIQUE = False` en haut de `enregistreur.py`.

## Réglages

Ouvrez `enregistreur.py` avec le Bloc-notes et modifiez les valeurs en haut du fichier :

| Réglage | Défaut | Rôle |
|---|---|---|
| `INTERVALLE_SECONDES` | 4 | Temps entre deux captures |
| `FIN_SANS_HUD_SECONDES` | 60 | Temps sans écran de partie avant de considérer la partie finie |
| `QUALITE_JPEG` | 85 | Netteté des images (plus haut = plus lourd) |
| `JOURS_A_GARDER` | 7 | Âge maximum d'une partie avant suppression |
| `PARTIES_A_GARDER` | 15 | Nombre maximum de parties conservées |

## Sécurité du compte

Testez d'abord en partie normale, ou avec un compte secondaire.
Le programme utilise la même méthode de capture que les logiciels d'enregistrement d'écran classiques. Mais Riot ne donne aucune garantie officielle pour les outils personnels.
