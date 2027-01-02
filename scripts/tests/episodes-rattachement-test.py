#!/usr/bin/env python3
"""episodes-rattachement-test.py (controles-episodes-profils-20261229) : fichiers d'épisode rattachés au mauvais épisode. Hors ligne :
faux Sonarr (serveur HTTP local qui note chaque méthode reçue), titres inventés, tout dans un dossier temporaire.
  1. lecture des noms : SxxEyy, doubles, NxNN, « Saison N épisode M », numéro absolu jamais lu, définition d'image jamais lue ;
  2. comparaison : accord, inversion, inversion dite par le dossier, autre saison, autre épisode, dossier d'une autre saison (sauf numéro
     absolu qui tient : intégrale d'animé découpée autrement), épisodes
     doubles, numérotation « scène », fichier sans épisode ;
  2 bis. contenu (--contenu, rattachement-titre-duree-20261230) : titre lu dans le nom d'origine, normalisation (accents, articles,
     « (1) », « Partie N »), titres génériques, mot commun isolé écarté, décalage probable, double épisode à la durée (médiane si la
     saison entière dure plus que prévu), numéro ambigu (absolus permutés), lot douteux ; toujours « à vérifier » ;
  3. de bout en bout contre le faux Sonarr : comptes, rapport écrit seulement avec --appliquer, GET uniquement, Sonarr injoignable -> 1,
     --contenu (historique lu en GET, seulement avec --contenu).
usage : python3 -I episodes-rattachement-test.py"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SCRIPTS, "episodes-rattachement.py")
TMP = tempfile.mkdtemp(prefix="episodes-rattachement-test-")
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


sp = importlib.util.spec_from_file_location("er", SCRIPT)
er = importlib.util.module_from_spec(sp)
sp.loader.exec_module(er)

# ---------------------------------------------------------------- 1. lecture des noms
L = lambda n: (lambda r: r and (r[0], sorted(r[1]), r[3]))(er.lire_nom(n))
verifier("SxxEyy", L("Série Fictive (2001) - S02E17 - Titre [SDTV].avi") == (2, [17], "SxxEyy"))
verifier("SxxEyy suivi d'un numéro absolu : l'absolu est ignoré", L("Animé Fictif (1999) - S02E01 - 083 - Titre [SDTV].avi") == (2, [1], "SxxEyy"))
verifier("double S01E01-E02 suivi de deux absolus", L("Animé Fictif - S01E01-E02 - 001-002 - Titre.mkv") == (1, [1, 2], "SxxEyy"))
verifier("double S01E01E02", L("Serie.Fictive.S01E01E02.MULTi.1080p.mkv") == (1, [1, 2], "SxxEyy"))
verifier("plage S01E01-03 : trois épisodes", sorted(er.lire_nom("Série Fictive S01E01-03.mkv")[2]) == [1, 2, 3])
verifier("S01E05-720p : la définition n'est pas un second épisode", L("Serie.Fictive.S01E05-720p.mkv") == (1, [5], "SxxEyy"))
verifier("s02e17 en minuscules, avec points", L("serie.fictive.s02.e17.vff.mkv") == (2, [17], "SxxEyy"))
verifier("NxNN", L("Série Fictive 2x17 - Titre.mp4") == (2, [17], "NxNN"))
verifier("NNxN (01x2)", L("Série Fictive 01x2 - Titre.mp4") == (1, [2], "NxNN"))
verifier("définition d'image jamais lue comme NxNN", L("Série Fictive [1920x1080] x264.mkv") is None and L("Série Fictive 720x576.avi") is None)
verifier("x264 / x265 jamais lus", L("Serie.Fictive.Film.x265.10bit.mkv") is None)
verifier("« Saison 2 Épisode 17 »", L("Série Fictive Saison 2 Épisode 17 - Titre.avi") == (2, [17], "Saison N épisode M"))
verifier("« Season 3 - Episode 4 »", L("Serie Fictive Season 3 - Episode 4.mkv") == (3, [4], "Saison N épisode M"))
verifier("numéro absolu seul : jamais lu", L("Animé Fictif - 083 - Titre.mkv") is None and L("[Groupe] Anime Fictif - 1071 [1080p].mkv") is None)
verifier("titre seul : rien", L("Un Titre Sans Numéro.mkv") is None)
verifier("dossier « Season 02 »", er.saison_dossier("Season 02/x.mkv") == 2)
verifier("dossier « Série Fictive Saison 2 FR »", er.saison_dossier("Série Fictive Saison 2 FR/x.mp4") == 2)
verifier("dossier « Specials » = saison 0", er.saison_dossier("Specials/x.mkv") == 0)
verifier("fichier à la racine : pas de saison de dossier", er.saison_dossier("x.mkv") is None)

# ---------------------------------------------------------------- 2. comparaison
C = lambda rel, r, scene=(): er.comparer(rel, r, scene)[0]
verifier("accord", C("Season 02/Série Fictive - S02E17 - T.avi", [(2, 17)]) == "ok")
verifier("inversion : S02E17 rattaché à S17E02", C("Série Fictive - S02E17 - T.avi", [(17, 2)]) == "inversion")
v, d = er.comparer("Série Fictive Saison 2 FR/Série Fictive 17x2 - T.mp4", [(17, 2)])
verifier("inversion dite par le dossier : « 17x2 » en saison 2, rattaché à S17E02 -> épisode de la saison 2, peut-être S02E17",
         v == "inversion-dossier" and "S02E17" in d and "saison 2" in d, (v, d))
verifier("inversion dite par le dossier : l'épisode n'est qu'une piste, à vérifier au titre (jamais « sans doute »)",
         "à vérifier au titre" in d and "peut-être" in d and "sans doute" not in d, d)
verifier("« 02x2 » en saison 2, rattaché à S02E02 : accord", C("Série Fictive Saison 2 FR/Série Fictive 02x2 - T.mp4", [(2, 2)]) == "ok")
verifier("« 12x1 » en saison 2, rattaché à S12E01 : dossier d'une autre saison", C("Série Fictive Saison 2 FR/Série Fictive 12x1 - T.mp4", [(12, 1)]) == "dossier")
verifier("autre saison", C("Série Fictive - S03E04.mkv", [(5, 9)]) == "saison")
verifier("autre épisode de la même saison", C("Season 03/Série Fictive - S03E04.mkv", [(3, 5)]) == "episode")
verifier("S01E01 rattaché à S01E01 n'est pas une inversion", C("Season 01/S - S01E01.mkv", [(1, 1)]) == "ok")
verifier("fichier double rattaché à ses deux épisodes", C("Season 01/S - S01E01-E02 - 001-002.mkv", [(1, 1), (1, 2)]) == "ok")
verifier("nom simple, épisode double dans Sonarr", C("Season 01/S - S01E01.mkv", [(1, 1), (1, 2)]) == "ok")
verifier("plage S01E01-03 rattachée aux trois", C("Season 01/S - S01E01-03.mkv", [(1, 1), (1, 2), (1, 3)]) == "ok")
verifier("double rattaché à deux autres épisodes : écart", C("Season 01/S - S01E01-E02.mkv", [(1, 5), (1, 6)]) == "episode")
verifier("numéro absolu seul : sans numéro, pas d'écart", C("Season 04/Animé Fictif - 083 - T.mkv", [(4, 1)]) == "sans-numero")
verifier("numéro absolu seul dans le dossier d'une autre saison : dossier", C("Season 04/Animé Fictif - 083 - T.mkv", [(2, 1)]) == "dossier")
# intégrale d'animé rangée par le diffuseur en « Saison 1 / Saison 2 » : le numéro absolu du nom tient, le dossier suit un autre découpage
CA = lambda rel, r, absolus: er.comparer(rel, r, (), absolus)[0]
verifier("numéro absolu qui tient, dossier d'un autre découpage : pas d'écart", CA("Animé Fictif - Saison 1/Animé Fictif - 41 - Le duel.mp4", [(2, 15)], [41]) == "sans-numero")
verifier("numéro absolu « scène » qui tient : pas d'écart", CA("Anime Fictif Season 11 Ep(222-242)/[Groupe] Anime Fictif - 222 - Un titre [720p].mp4", [(10, 26)], [225, 222]) == "sans-numero")
verifier("« Anime.Fictif.E288 » et « Épisode 97 » : absolu lu", CA("Season 12/Anime.Fictif.E288.MULTi.1080p.x264-Groupe.mkv", [(13, 28)], [288]) == "sans-numero"
         and CA("Animé Fictif Saison 2/Animé Fictif Épisode 97.mp4", [(4, 19)], [97]) == "sans-numero")
verifier("fichier double « 036-037 » aux absolus 36 et 37 : pas d'écart", CA("Animé Fictif Saison 3/Animé Fictif 36-37.mp4", [(2, 4), (2, 5)], [36, 37]) == "sans-numero")
verifier("numéro absolu qui ne tient PAS, dossier d'une autre saison : toujours « dossier »", CA("Animé Fictif - Saison 1/Animé Fictif - 41 - Le duel.mp4", [(2, 15)], [57]) == "dossier")
verifier("définition d'image et année ne sont pas des absolus", CA("Animé Fictif - Saison 1/Animé Fictif (1999) - Le duel [1080p] x264.mp4", [(2, 15)], [57]) == "dossier"
         and not er.absolu_dans_nom("Animé Fictif - Le duel [1080p] x264.mp4", [108, 264, 26]))
verifier("absolu qui tient mais nom SxxEyy d'une autre saison : l'écart reste signalé", CA("Season 03/Animé Fictif - S03E04 - 041 - T.mkv", [(2, 15)], [41]) == "saison")
verifier("numérotation « scène » connue de Sonarr : accord", C("S - S02E05.mkv", [(1, 30)], [(2, 5)]) == "ok")
verifier("épisode spécial : dossier Specials, S00E03", C("Specials/S - S00E03.mkv", [(0, 3)]) == "ok")
verifier("fichier rattaché à aucun épisode : compté à part", C("Season 01/S - S01E01.mkv", []) == "sans-episode")

# ---------------------------------------------------------------- 2 bis. contenu : titre et durée (--contenu, rattachement-titre-duree-20261230)
T = er.titre_du_nom
verifier("titre après SxxEyy, avant les marques techniques", T("Serie.Fictive.S03E07.Le.Grand.Depart.1080p.WEB-DL.x264-GRP.mkv") == "Le Grand Depart", T("Serie.Fictive.S03E07.Le.Grand.Depart.1080p.WEB-DL.x264-GRP.mkv"))
verifier("titre après NxNN, suffixe de site coupé", T("Série Fictive 04x2 - L'Horloge de Verre-WwW.Exemple.Ws.mp4") == "L'Horloge de Verre", T("Série Fictive 04x2 - L'Horloge de Verre-WwW.Exemple.Ws.mp4"))
verifier("titre après un numéro absolu seul, année ignorée", T("Animé Fictif (1999) - 083 - Le duel.mkv") == "Le duel", T("Animé Fictif (1999) - 083 - Le duel.mkv"))
verifier("titre après SxxEyy et absolu, « (2) » gardé, crochets coupés", T("Série Fictive (2001) - S02E05 - 041 - Un Titre (2) [WEBDL-1080p].mkv") == "Un Titre (2)")
verifier("nom sans titre : vide", T("Serie.Fictive.S01E02.1080p.WEB.x264.mkv") == "")
M = er.mots
verifier("normalisation : accents, articles, ponctuation, élision", M("L'Été des Cendres !") == ["ete", "cendres"], M("L'Été des Cendres !"))
verifier("normalisation : « (1) », « Partie 2 », chiffre final des noms de Sonarr", M("Le Retour (1)") == M("Le Retour - Partie 2") == M("Le Retour 2") == ["retour"])
verifier("normalisation : apostrophe anglaise collée (She's -> shes)", M("She's Gone") == M("Shes.Gone".replace(".", " ")) == ["shes", "gone"])
verifier("normalisation : mots du titre de la série retirés", M("Série Fictive en péril", {"serie", "fictive"}) == ["peril"])
verifier("titres génériques : jamais comparés", not any(er.signifiant(M(t)) for t in ("Épisode 5", "TBA", "Partie 2", "Saison 1", "Chapter 3", "")) and er.signifiant(M("Le Phare")))
R = er.ressemblance
verifier("ressemblance : mêmes mots = 1", R("The Glass Clock", "Glass.Clock".replace(".", " ")) == 1.0 and R("Le Phare (1)", "Le Phare - Partie 2") == 1.0)
verifier("ressemblance : mots proches d'une langue à l'autre (cristal / crystal, super-héros / superheroes)",
         R("Le Dragon de Cristal", "The Crystal Dragon") == 1.0 and R("Le Super-Héros", "The Superheroes") == 1.0, (R("Le Dragon de Cristal", "The Crystal Dragon"), R("Le Super-Héros", "The Superheroes")))
verifier("ressemblance : mots courts jamais « proches » (time / tide)", R("Time Out", "Tide Out") == 0.5 and R("Time", "Tide") == 0.0)
verifier("durée : « 43:13 », « 1:22:35 », vide, nulle", abs(er.duree_minutes("43:13") - 43.2167) < 0.01 and abs(er.duree_minutes("1:22:35") - 82.583) < 0.01
         and er.duree_minutes("") is None and er.duree_minutes("0:00") is None and er.duree_minutes("abc") is None)


def EP(s, e, titre, f=0, rt=40, ab=None, sab=None):
    return {"seasonNumber": s, "episodeNumber": e, "title": titre, "episodeFileId": f, "runtime": rt, "absoluteEpisodeNumber": ab,
            "sceneAbsoluteEpisodeNumber": sab}


def FI(i, rel, duree="40:00", scene=None, saison=None):
    return {"id": i, "relativePath": rel, "path": "/data/series/x/" + rel, "sceneName": scene, "seasonNumber": saison,
            "mediaInfo": {"runTime": duree}}


# Série A : un fichier double en S03E03 qui décale les deux suivants (titres inventés), un titre générique, un mot commun isolé
SA = {"id": 1, "title": "Série Fictive", "runtime": 40}
EA = [EP(3, 1, "Le Phare", 301), EP(3, 2, "La Tempête", 302), EP(3, 3, "Le Retour (1)", 303), EP(3, 4, "Le Retour (2)", 304),
      EP(3, 5, "Minuit Pile", 305), EP(3, 6, "Ton Dernier Mot"), EP(3, 7, "Les Cendres", 307), EP(3, 8, "TBA", 308)]
FA = [FI(301, "Season 03/Série Fictive - S03E01 - Le Phare.mkv", "41:02", saison=3),
      FI(302, "Season 03/Série Fictive - S03E02 - La Tempête.mkv", "40:10", "Serie.Fictive.S03E02.Le.Phare.Englouti.1080p.WEB", 3),
      FI(303, "Season 03/Série Fictive - S03E03 - Le Retour 1.mkv", "1:21:40", "Serie.Fictive.S03E03.Le.Retour.1080p.WEB", 3),
      FI(304, "Season 03/Série Fictive - S03E04 - Le Retour 2.mkv", "40:30", None, 3),
      FI(305, "Season 03/Série Fictive - S03E05 - Minuit Pile.mkv", "40:00", None, 3),
      FI(307, "Season 03/Série Fictive - S03E07 - Les Cendres.mkv", "39:00", None, 3),
      FI(308, "Season 03/Série Fictive - S03E08 - Episode 8.mkv", "40:00", None, 3)]
HA = [{"eventType": "downloadFolderImported", "date": "2026-01-01T00:00:00Z", "data": {"fileId": "304", "droppedPath": "/dl/Serie.Fictive.S03/Serie.Fictive.S03E04.Minuit.Pile.1080p.WEB.mkv"}},
      {"eventType": "episodeFileRenamed", "date": "2026-01-02T00:00:00Z", "data": {"path": "/data/series/x/Season 03/Série Fictive - S03E05 - Minuit Pile.mkv",
                                                                                    "sourcePath": "/data/series/x/Season 03/Serie.Fictive.S03E05.Ton.Dernier.Mot.720p.mkv",
                                                                                    "sourceRelativePath": "Season 03/Serie.Fictive.S03E05.Ton.Dernier.Mot.720p.mkv"}}]
ca, xa, sa = er.analyser_contenu(SA, FA, EA, HA)
G = lambda l, fid: [c for c in l if c["fichier_id"] == fid]
d304, d305, d303 = G(ca, 304), G(ca, 305), G(ca, 303)
verifier("nom d'origine : import (droppedPath) d'abord, sinon nom d'avant renommage",
         er.noms_origine(FA, HA)[304][0][1] == "import" and er.noms_origine(FA, HA)[305][0] == ("Season 03/Serie.Fictive.S03E05.Ton.Dernier.Mot.720p.mkv", "renommage")
         and er.noms_origine(FA, HA)[302][0][1] == "publication" and er.noms_origine(FA, HA)[301][0][1] == "nom actuel")
verifier("décalage : titre d'origine « Minuit Pile » sur S03E04 -> S03E05 proposé, confiance forte, « à vérifier »",
         len(d304) == 1 and d304[0]["genre"] == "decalage-probable" and d304[0]["propose"] == [[3, 5]] and d304[0]["confiance"] == "forte"
         and "à vérifier" in d304[0]["detail"] and "décalage probable" in d304[0]["detail"], d304)
verifier("décalage : nom d'avant renommage « Ton Dernier Mot » sur S03E05 -> S03E06 (épisode sans fichier) proposé",
         len(d305) == 1 and d305[0]["propose"] == [[3, 6]] and d305[0]["provenance"] == "renommage", d305)
verifier("double : 82 min pour 40, couvre S03E03 + S03E04, confiance forte (le suivant est décalé), « à vérifier »",
         len(d303) == 1 and d303[0]["genre"] == "double-possible" and d303[0]["propose"] == [[3, 3], [3, 4]] and d303[0]["confiance"] == "forte"
         and "S03E04 a déjà un fichier" in d303[0]["detail"] and "à vérifier" in d303[0]["detail"], d303)
verifier("« Le Retour » contre « Le Retour (1) » et « (2) » : pas un décalage (parties normalisées)", not [c for c in d303 if c["genre"] == "decalage-probable"])
verifier("un seul mot commun (« Phare ») : écarté, pas de constat, compté à part", not G(ca, 302) and [x["fichier_id"] for x in xa] == [302], (G(ca, 302), xa))
verifier("titre générique (« Episode 8 » contre « TBA ») et fichier qui tient : rien", not G(ca, 308) and not G(ca, 301) and not G(ca, 307))
verifier("jamais de correction proposée comme faite : chaque constat dit « à vérifier » et une confiance en mots",
         all("à vérifier" in c["detail"] and c["confiance"] in ("forte", "moyenne", "faible") for c in ca))
verifier("comptes : titres lisibles et confirmés", sa["titre-lisible"] == 6 and sa["titre-confirme"] == 2, sa)
# durée : saison entière plus longue que prévu (durée annoncée fausse ou mal lue) : la médiane fait foi ; un vrai double reste vu
EB = [EP(4, i, "Titre Inventé %s" % w, 400 + i, rt=30) for i, w in enumerate(("Alpha", "Bravo", "Charlie", "Delta", "Echo"), 1)]
FB = [FI(400 + i, "Season 04/Série Fictive - S04E%02d.mkv" % i, d, saison=4) for i, d in enumerate(("52:00", "55:10", "57:00", "49:30", "54:00"), 1)]
verifier("durée : saison entière à 50-57 min pour 30 prévues : aucun double", not er.analyser_contenu(SA, FB, EB, [])[0])
FB[1]["mediaInfo"]["runTime"] = "1:50:00"
cb = er.analyser_contenu(SA, FB, EB, [])[0]
verifier("durée : un fichier de 110 min dans cette saison (médiane 54) : double possible, S04E02 + S04E03, médiane dite",
         len(cb) == 1 and cb[0]["propose"] == [[4, 2], [4, 3]] and "médiane" in cb[0]["detail"], cb)
FB[1]["mediaInfo"]["runTime"] = "3:20:00"
cb = er.analyser_contenu(SA, FB, EB, [])[0]
verifier("durée : × 3,7 : plusieurs épisodes ou un bonus, confiance faible", len(cb) == 1 and cb[0]["confiance"] == "faible" and "bonus" in cb[0]["detail"], cb)
verifier("durée : fichier double rattaché à ses deux épisodes : rien", not er.analyser_contenu(SA, [FI(501, "Season 05/S - S05E01E02.mkv", "1:20:00", saison=5)],
                                                                                              [EP(5, 1, "Un", 501), EP(5, 2, "Deux", 501), EP(5, 3, "Trois")], [])[0])
# numéro ambigu : absolus permutés par TVDB dans une petite zone (numéro de l'épisode pris pour l'absolu) ; saison 2 décalée : rien
SC = {"id": 3, "title": "Animé Fictif", "runtime": 24}
EC = [EP(1, 9, "Neuf", 609, 24, 9, 9), EP(1, 10, "Le Lac Gelé", 610, 24, 12, 10), EP(1, 11, "La Forge", 611, 24, 13, 11),
      EP(1, 12, "Les Lanternes", 612, 24, 10, 12), EP(1, 13, "La Fête Foraine", 613, 24, 11, 13),
      EP(2, 1, "Le Départ", 621, 24, 36, None), EP(2, 36, "Bien Plus Loin", 0, 24, 71, None)]
FC = [FI(609, "Season 01/Animé Fictif - 009 - Neuf.mkv", "23:00"), FI(610, "Saison 1/Animé Fictif - 012 - Les Lanternes.mkv", "23:00"),
      FI(611, "Saison 1/Animé Fictif - 013 - Fête foraine.mkv", "23:00"), FI(612, "Saison 1/Animé Fictif - 010 - Un lac gelé.mkv", "23:00"),
      FI(613, "Saison 1/Animé Fictif - 011 - Chez le forgeron.mkv", "23:00"), FI(621, "Saison 2/Animé Fictif - 036 - Un départ.mkv", "23:00")]
cc_, xc, _ = er.analyser_contenu(SC, FC, EC, [])
amb = {c["fichier_id"]: c for c in cc_ if c["genre"] == "numero-ambigu"}
dec = {c["fichier_id"]: c for c in cc_ if c["genre"] == "decalage-probable"}
verifier("numéro ambigu : « 012 » rattaché par l'absolu 12 à S01E10, S01E12 (absolu 10) existe -> S01E12 proposé",
         (610 in dec and dec[610]["propose"] == [[1, 12]]) or (610 in amb and amb[610]["propose"] == [[1, 12]]), cc_)
verifier("numéro ambigu : les quatre fichiers de la zone permutée sont signalés, appuyés par l'absolu « scène »",
         set(amb) | set(dec) == {610, 611, 612, 613} and all(c["confiance"] in ("forte", "moyenne") for c in amb.values()), (amb, dec))
verifier("numéro ambigu : saison 2 entière décalée (S02E01 = absolu 36, S02E36 = absolu 71) : rien ; épisode 9 qui tient : rien",
         621 not in amb and 609 not in amb and 621 not in dec)
# lot : un dossier « Saison 2 » numéroté « NNx2 », tous de travers sauf « 02x2 », d'accord par coïncidence
SD = {"id": 4, "title": "Série Lot", "runtime": 22}
ED = [EP(2, i, t, 0, 22) for i, t in enumerate(("Alpha Run", "Brave Hearts", "Cedar Lake", "Dune Walkers", "Ember Night", "Frozen Garden",
                                                 "Golden Lantern", "Harbor Lights"), 1)] + [EP(s, 2, "Hors Lot %d" % s, 700 + s, 22) for s in (1, 3, 4, 5)]
ED[1]["episodeFileId"] = 702
FD = [FI(700 + n, "Série Lot Saison 2 FR/Série Lot %02dx2 - %s-WwW.Exemple.Ws.mp4" % (n, t), "22:00")
      for n, t in ((1, "Dune Walkers"), (2, "Une Nuit Ardente"), (3, "Frozen Garden"), (4, "Golden Lantern"), (5, "Harbor Lights"))]
cd_ = er.analyser_contenu(SD, FD, ED, [])[0]
lot = [c for c in cd_ if c["genre"] == "lot-douteux"]
verifier("lot : « 02x2 » d'accord par le numéro, mais les 4 autres du lot de travers : lot douteux, confiance faible, piste S02E05 (+3)",
         len(lot) == 1 and lot[0]["fichier_id"] == 702 and lot[0]["confiance"] == "faible" and lot[0]["propose"] == [[2, 5]]
         and "à vérifier" in lot[0]["detail"], lot)
verifier("lot : les fichiers de travers au titre lisible sont signalés en décalage (S02E04 proposé pour « 01x2 »)",
         [c["propose"] for c in cd_ if c["fichier_id"] == 701 and c["genre"] == "decalage-probable"] == [[[2, 4]]], cd_)
verifier("lot de moins de 4 fichiers : jamais douteux", not [c for c in er.analyser_contenu(SD, FD[:3], ED, [])[0] if c["genre"] == "lot-douteux"])

# ---------------------------------------------------------------- 3. de bout en bout, faux Sonarr
FICHIERS = {
    1: [(11, "Season 01/Série Fictive (2001) - S01E01 - Pilote.mkv", [(1, 1)]),
        (12, "Season 01/Série Fictive (2001) - S01E02-E03 - Double.mkv", [(1, 2), (1, 3)]),
        (13, "Season 02/Série Fictive (2001) - S02E04 - Titre.mkv", [(2, 5)])],                         # autre épisode
    2: [(27, "Animé Fictif Saison 1 FR/Animé Fictif 041 - Le duel.avi", [(2, 15)]),                     # absolu 41 = S02E15 : pas un écart
        (21, "Season 01/Animé Fictif (1999) - S01E01 - 001 - Départ.avi", [(1, 1)]),
        (22, "Season 02/Animé Fictif (1999) - S02E01 - 083 - Retour.avi", [(2, 1)]),
        (23, "Animé Fictif Saison 2 FR/Animé Fictif 17x2 - Sur l'île.mp4", [(17, 2)]),                  # inversion dite par le dossier
        (24, "Animé Fictif Saison 2 FR/Animé Fictif 02x2 - Un match.mp4", [(2, 2)]),
        (25, "Season 03/Animé Fictif - 120 - Sans saison.mkv", [(3, 2)]),                              # absolu seul : laissé tranquille
        (26, "Season 05/Animé Fictif (1999) - S05E02 - Inverse.mkv", [(2, 5)])],                       # inversion
    3: [],
}
METHODES, CHEMINS = [], []
HISTORIQUE, EP_TITRES = {}, {}


class Faux(BaseHTTPRequestHandler):
    def _tout(self):
        METHODES.append(self.command)
        chemin, _, q = self.path.partition("?")
        CHEMINS.append(chemin)
        sid = int(q.split("=")[1]) if q.startswith("seriesId=") else None
        if self.command != "GET" or self.headers.get("X-Api-Key") != "cle-de-test":
            self.send_response(405 if self.command != "GET" else 401)
            self.end_headers()
            return
        if chemin == "/api/v3/series":
            d = [{"id": 1, "title": "Série Fictive"}, {"id": 2, "title": "Animé Fictif"}, {"id": 3, "title": "Série Vide"}]
        elif chemin == "/api/v3/episodefile":
            d = [{"id": i, "relativePath": rel, "path": "/data/x/" + rel, "mediaInfo": {"runTime": "40:00"}} for i, rel, _ in FICHIERS[sid]]
        elif chemin == "/api/v3/episode":
            d = [{"episodeFileId": i, "seasonNumber": s, "episodeNumber": e, "absoluteEpisodeNumber": 41 if i == 27 else None,
                  "title": EP_TITRES.get((sid, s, e), "Titre %d-%d" % (s, e)), "runtime": 40}
                 for i, _, eps in FICHIERS[sid] for s, e in eps]
            d.append({"episodeFileId": 0, "seasonNumber": 9, "episodeNumber": 9})   # épisode sans fichier
        elif chemin == "/api/v3/history/series":
            d = HISTORIQUE.get(sid, [])
        else:
            self.send_response(404)
            self.end_headers()
            return
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    do_GET = do_POST = do_PUT = do_DELETE = _tout

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.makedirs(TMP + "/secrets")
with open(TMP + "/secrets/apps.env", "w") as f:
    f.write("SONARR_API_KEY=cle-de-test\n")
ENV = dict(os.environ, EPISODES_SONARR_URL="http://127.0.0.1:%d" % srv.server_port, EPISODES_SECRETS=TMP + "/secrets", EPISODES_SORTIE=TMP + "/sortie")


def lancer(*args, env=ENV):
    o = subprocess.run([sys.executable, "-I", SCRIPT] + list(args), capture_output=True, text=True, timeout=60, env=env)
    return o.returncode, o.stdout, o.stderr


code, out, err = lancer("--simuler", "--json")
d = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
verifier("faux Sonarr : contrôle fait (code 0)", code == 0, (code, out, err))
verifier("faux Sonarr : 3 écarts sur 10 fichiers", d.get("ecarts") == 3 and d["comptes"]["fichiers"] == 10, d)
verifier("faux Sonarr : une inversion, une inversion dite par le dossier, un autre épisode",
         (d["comptes"]["inversion"], d["comptes"]["inversion-dossier"], d["comptes"]["episode"]) == (1, 1, 1), d)
verifier("faux Sonarr : numéros absolus seuls comptés « sans numéro » (dont celui d'un dossier d'un autre découpage), double et absolu après SxxEyy d'accord",
         d["comptes"]["sans-numero"] == 2 and d["comptes"]["ok"] == 5 and d["comptes"]["dossier"] == 0, d)
verifier("la ligne du contrôle de la nuit dit le rapport dans ses 200 premiers caractères (dossier réel)",
         "episodes-rattachement.md" in d["phrase"].replace(TMP + "/sortie", "/var/lib/media-controle")[:200] and "Animé Fictif 2" in d["phrase"], d.get("phrase"))
verifier("simulation : rien écrit", not os.path.exists(TMP + "/sortie"))
verifier("la clé n'apparaît dans aucune sortie", "cle-de-test" not in out + err)
code, out, err = lancer("--appliquer")
r = json.load(open(TMP + "/sortie/episodes-rattachement.json")) if os.path.exists(TMP + "/sortie/episodes-rattachement.json") else {}
md = open(TMP + "/sortie/episodes-rattachement.md", encoding="utf-8").read() if r else ""
verifier("--appliquer : rapport JSON et Markdown écrits", code == 0 and r.get("ecarts_total") == 3 and "peut-être S02E17" in md and "décider au titre" in md and "Animé Fictif 17x2" in md, (code, out, err))
verifier("--appliquer : chaque écart porte la série, le fichier et l'identifiant du fichier",
         sorted(e["fichier_id"] for e in r.get("ecarts", [])) == [13, 23, 26] and all(e["serie"] and e["detail"] for e in r.get("ecarts", [])), r.get("ecarts"))
verifier("le faux Sonarr n'a reçu que des GET", METHODES and set(METHODES) == {"GET"}, set(METHODES))
verifier("le script ne sait rien envoyer : aucune méthode ni corps dans son code",
         not any(m in open(SCRIPT, encoding="utf-8").read() for m in ("method=", "data=", '"POST"', '"PUT"', '"DELETE"', "/command")))
verifier("sans --contenu : l'historique n'est pas lu", "/api/v3/history/series" not in CHEMINS, set(CHEMINS))
# --contenu de bout en bout : un fichier dont le nom d'import porte le titre de l'épisode suivant
HISTORIQUE[1] = [{"eventType": "downloadFolderImported", "date": "2026-01-01T00:00:00Z",
                  "data": {"fileId": "11", "droppedPath": "/dl/Serie.Fictive.S01E01.Grand.Double.Saut.1080p.WEB.mkv"}}]
EP_TITRES[(1, 1, 1)], EP_TITRES[(1, 1, 2)], EP_TITRES[(1, 1, 3)] = "Pilote Fictif", "Grand Double Saut", "Autre Fin"
del METHODES[:]
code, out, err = lancer("--simuler", "--contenu", "--json")
d = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
verifier("--contenu : contrôle fait, mêmes 3 écarts de numéros, 1 décalage probable, historique lu en GET",
         code == 0 and d.get("ecarts") == 3 and d.get("contenu", {}).get("decalage-probable") == 1 and "/api/v3/history/series" in CHEMINS
         and set(METHODES) == {"GET"}, (code, d, err[-300:]))
verifier("--contenu : constat affiché « à vérifier », sans la clé", "à vérifier" in out and "decalage-probable" in out and "cle-de-test" not in out + err, out[-600:])
code, out, err = lancer("--appliquer", "--contenu")
md = open(TMP + "/sortie/episodes-rattachement.md", encoding="utf-8").read() if code == 0 else ""
verifier("--appliquer --contenu : section « Contrôle du contenu » au rapport, constat à vérifier",
         "Contrôle du contenu" in md and "Grand Double Saut" in md and "à vérifier" in md, (code, out[-300:], err[-300:]))
HISTORIQUE.clear()
FICHIERS[2] = [x for x in FICHIERS[2] if x[0] not in (23, 26)]
FICHIERS[1] = FICHIERS[1][:2]
code, out, err = lancer("--simuler", "--json")
d = json.loads(out.strip().splitlines()[-1])
verifier("après correction à la main : aucun écart", code == 0 and d["ecarts"] == 0 and "aucun écart" in d["phrase"], d)
srv.shutdown()
srv.server_close()
code, out, err = lancer("--simuler", "--json")
verifier("Sonarr injoignable : code 1 et « erreur » en JSON, sans trace d'exécution", code == 1 and "erreur" in json.loads(out.strip().splitlines()[-1]) and "Traceback" not in err, (code, out, err))
verifier("usage refusé : code 2", lancer("--retour")[0] == 2)

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
