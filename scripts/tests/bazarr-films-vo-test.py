#!/usr/bin/env python3
"""Essai hors ligne (coherence-20261225) : bazarr-films-vo.py (choix et ordre des films en VO sans .srt français, relances, ligne du bilan ;
audits-20261227 : liste des introuvables après ESSAIS_MAX recherches et rendement par passage, faux Radarr/Bazarr en mémoire).
Aucun réseau : fonctions pures seulement, faux films Radarr / Bazarr."""
import importlib.util, os, sys, tempfile
os.environ.setdefault("MEDIA_DECISIONS_DITES", tempfile.mkdtemp(prefix="dites-essai-"))   # environnement-20261225 : décisions « dites » des essais hors des vrais journaux (le 25/12, Digger et « Serie S08E08 » y étaient écrits)
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé
os.environ["BAZARR_VO_ETAT"] = tempfile.mkdtemp(prefix="bazarr-vo-")
sys.path.insert(0, PILE + "/scripts")
sp = importlib.util.spec_from_file_location("bvo", PILE + "/scripts/bazarr-films-vo.py"); B = importlib.util.module_from_spec(sp); sp.loader.exec_module(B)
import lib_commun as LC  # noqa: E402
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)))


def film(i, orig="English", audio="eng/fre", tmdb=None, ajoute="2026-12-01"):
    return {"id": i, "title": "F%d" % i, "year": 2020, "hasFile": True, "tmdbId": tmdb or 1000 + i, "added": ajoute,
            "originalLanguage": {"name": orig}, "movieFile": {"mediaInfo": {"audioLanguages": audio}}}


def bz(i, subs=()):
    return {"radarrId": i, "subtitles": list(subs)}

FR_EXT = {"code2": "fr", "forced": False, "path": "/x.fr.srt"}
FR_INT = {"code2": "fr", "forced": False, "path": None}
FR_FORCE = {"code2": "fr", "forced": True, "path": "/x.fr.forced.srt"}
R = [film(1), film(2, audio="und"), film(3, audio="fre"), film(4, orig="French", audio="fre"), film(5), film(6), film(7, orig="Spanish", audio="fre/eng/spa"),
     film(8, orig="German", audio="deu/fre"), film(9, ajoute="2026-12-20"), film(10, tmdb=555), film(11, tmdb=777)]
Z = [bz(1), bz(2), bz(3), bz(4), bz(5, [FR_EXT]), bz(6, [FR_INT, FR_FORCE]), bz(7), bz(8), bz(9), bz(10), bz(11)]
rangs = B.rangs_priorite({"titres": [{"cle": "serie-555"}, {"cle": "film-777"}]}, {"parent": [{"type": "movie", "tmdb": 555}, {"type": "tv", "tmdb": 777}]})
c, cpt = B.candidats(R, Z, {"films": {}}, rangs, maintenant=1e9)
ids = [x["id"] for x in c]
verifier("VF seule (« fre ») et film français : écartés", 3 not in ids and 4 not in ids, ids)
verifier("audio non étiquetée (« und ») : retenue", 2 in ids, ids)
verifier("codes à trois lettres et variantes (spa, deu) : VO reconnue", 7 in ids and 8 in ids, ids)
verifier(".srt français externe : jamais recherché (rien d'écrasé)", 5 not in ids and cpt["avec_srt"] == 1, cpt)
verifier("piste française intégrée ou .srt forcé seul : recherché (le téléphone ne s'en sert pas)", 6 in ids, ids)
verifier("ordre : bientôt regardé, puis Ma liste, puis le reste (ajouts récents d'abord)", ids[:3] == [11, 10, 9], ids)
etat = {"films": {"1": {"t": 1e9 - 86400, "essais": 1}, "2": {"t": 1e9 - 20 * 86400, "essais": 1}, "6": {"t": 1, "essais": 3}}}
c, cpt = B.candidats(R, Z, etat, {}, maintenant=1e9)
ids = [x["id"] for x in c]
verifier("sans résultat il y a 1 jour : pas relancé avant 14 jours", 1 not in ids and cpt["attente"] == 1, cpt)
verifier("sans résultat il y a 20 jours : relancé, après les jamais cherchés", 2 in ids and ids.index(2) > ids.index(7), ids)
verifier("3 essais sans résultat : abandonné", 6 not in ids and cpt["abandon"] == 1, cpt)
verifier("rythme : 15 par passage, 60 s d'écart, deux passages par jour", B.PAR_PASSAGE == 15 and B.PAUSE == 60)
d = LC.regle_de("Sous-titres français ajoutés : 12", "F1, F2")
verifier("bilan : classe B, au bilan", d and d[1] == "B" and d[2] == "bilan", d)
verifier("bilan : « Sous-titres français ajoutés : N »", LC.ligne_bilan("Sous-titres français ajoutés : 12", "F1") == "Sous-titres français ajoutés : 12",
         LC.ligne_bilan("Sous-titres français ajoutés : 12", "F1"))
src = open(PILE + "/scripts/bazarr-films-vo.py").read()
verifier("aucune génération de sous-titres ni écriture de fichier vidéo dans le script", "whisper" not in src.lower() and "ffmpeg" not in src and "/api/movies/subtitles?" in src)
# audits-20261227 : titres sans sous-titre après ESSAIS_MAX recherches -> liste « introuvables » ; rendement par passage
el = {"1": {"essais": 3, "res": "rien", "date": "2026-12-02"}, "2": {"essais": 3, "res": "trouve"}, "3": {"essais": 2, "res": "rien"},
      "4": {"essais": 4, "res": "rien", "date": "2026-12-01"}, "5": {"essais": 3, "res": "rien"}, "6": "illisible", "7": {"essais": "x"}}
verifier("introuvables : essais >= 3 sans résultat, hors trouvés et résolus depuis, triés par date",
         [x["cle"] for x in B.introuvables(el, resolus={"5"})] == ["4", "1"], B.introuvables(el, resolus={"5"}))
import io, contextlib, json
films_http = [dict(film(21), movieFile={"path": "/data/library/movies/F21/F21.mkv", "mediaInfo": {"audioLanguages": "eng"}}),
              dict(film(22), movieFile={"path": "/data/library/movies/F22/F22.mkv", "mediaInfo": {"audioLanguages": "eng"}}),
              dict(film(23), movieFile={"path": "/data/library/movies/F23/F23.mkv", "mediaInfo": {"audioLanguages": "eng"}})]
appels = []
def faux_http(base, k, chemin, entete, methode="GET", delai=300):
    appels.append((methode, chemin))
    if chemin == "/movie": return films_http
    if chemin.startswith("/api/movies?start="): return {"data": [bz(21), bz(22, [FR_EXT]), bz(23)]}
    if methode == "PATCH": return None
    if chemin.startswith("/api/movies?radarrid"): return {"data": [bz(21)]}
    raise AssertionError(chemin)
B.http, B.cle, B.PAUSE, B.ATTENTE = faux_http, (lambda nom: "cle-essai"), 0, -1
B.lc.ntfy = lambda *a, **k: True
B.sauver({"films": {"21": {"t": 1, "essais": 2, "res": "rien", "titre": "F21 (2020)"}, "22": {"t": 1, "essais": 3, "res": "rien", "titre": "F22 (2020)"},
                    "23": {"t": 1, "essais": 3, "res": "rien", "titre": "F23 (2020)"}}, "passages": []})
B.passage(False, 15)
li = json.load(open(B.INTROUVABLES, encoding="utf-8"))
verifier("passage : 3e échec -> inscrit aux introuvables avec son chemin ; résolu depuis (F22) retiré ; ancien (F23) gardé, chemin repris de Radarr",
         sorted((x["cle"], x["chemin"]) for x in li["elements"]) == [("21", "/data/library/movies/F21/F21.mkv"), ("23", "/data/library/movies/F23/F23.mkv")], li)
verifier("introuvables : orientation vers sous-titres-ia ou à la main, jamais un remplacement du fichier",
         "sous-titres-ia" in li["a_faire"] and "jamais remplacé" in li["a_faire"] and li["essais_max"] == 3 and li["n"] == 2, li)
der = B.charger()["passages"][-1]
verifier("rendement du passage et nombre d'introuvables dans l'état", der.get("rendement") == 0.0 and der.get("introuvables") == 2 and der["cherches"] == 1, der)
verifier("une seule recherche (F21) : rien vers un indexeur ni Radarr en écriture", [m for m, _ in appels if m != "GET"] == ["PATCH"]
         and all("/api/movies" in c or c == "/movie" for _, c in appels), appels)
sortie = io.StringIO()
with contextlib.redirect_stdout(sortie):
    B.bilan()
verifier("--etat : introuvables présentés dans le bilan de --etat (pas le Bilan du matin)",   # audits-20261227 (remarques) : intitulé précisé
         "sous-titres introuvables après 3 recherches : 2" in sortie.getvalue() and "F21 (2020)" in sortie.getvalue()
         and "rendement 0 %" in sortie.getvalue(), sortie.getvalue())
# lectures-debrid-20261228 : au plus LIENS_PAR_PASSAGE films liés à AllDebrid par passage (la synchronisation Bazarr lit le film entier)
C = [{"id": i, "titre": "L%d" % i, "palier": 2, "chemin": "/data/library/movies/L%d/L%d.mkv" % (i, i)} for i in range(1, 8)]
liens = {"/data/library/movies/L%d/L%d.mkv" % (i, i) for i in (1, 2, 3, 5)}
lot, dif = B.choisir([dict(x) for x in C], 4, liens_max=2, est_lien=lambda c: c in liens)
verifier("liens AllDebrid : 2 au plus, les suivants remis (ordre gardé, lot complété par des fichiers locaux)",
         [x["id"] for x in lot] == [1, 2, 4, 6] and dif == 2, ([x["id"] for x in lot], dif))
lot, dif = B.choisir([dict(x) for x in C], 4, liens_max=0, est_lien=lambda c: c in liens)
verifier("liens AllDebrid : 0 = aucune limite (comportement d'avant)", [x["id"] for x in lot] == [1, 2, 3, 4] and dif == 0, [x["id"] for x in lot])
verifier("liens AllDebrid : 2 par passage par défaut", B.LIENS_PAR_PASSAGE == 2 or "BAZARR_VO_LIENS_PAR_PASSAGE" in os.environ, B.LIENS_PAR_PASSAGE)
with tempfile.TemporaryDirectory() as d:
    os.symlink("/mnt/debrid/alldebrid/__all__/X/X.mkv", d + "/lien.mkv"); open(d + "/local.mkv", "w").close()
    os.symlink(d + "/local.mkv", d + "/lien-local.mkv")
    verifier("lien_debrid : lit le lien seulement (cible AllDebrid absente du disque : reconnue quand même)",
             B.lien_debrid(d + "/lien.mkv") and not B.lien_debrid(d + "/local.mkv") and not B.lien_debrid(d + "/lien-local.mkv")
             and not B.lien_debrid(None) and not B.lien_debrid(d + "/absent.mkv"))
src2 = open(PILE + "/scripts/bazarr-films-vo.py").read()
verifier("lien_debrid : aucune ouverture ni stat du montage (os.readlink seul)", "os.readlink(chemin)" in src2 and "realpath" not in src2)
print("bazarr-films-vo : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
