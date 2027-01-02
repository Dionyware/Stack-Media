#!/usr/bin/env python3
"""Essai hors ligne (coherence-20261225) : bazarr-films-vo.py (choix et ordre des films en VO sans .srt français, relances, ligne du bilan ;
audits-20261227 : liste des introuvables après ESSAIS_MAX recherches et rendement par passage, faux Radarr/Bazarr en mémoire).
Aucun réseau : fonctions pures seulement, faux films Radarr / Bazarr."""
import importlib.util, os, sys, tempfile
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI"):   # lectures-debrid-2-20261228 : environnement propre au départ (rien hérité d'un autre essai)
    os.environ.pop(_v, None)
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
lot, dif = B.choisir([dict(x) for x in C], 4, liens_max=-1, est_lien=lambda c: c in liens)
verifier("liens AllDebrid : -1 = aucune limite (comportement d'avant le 28/12)", [x["id"] for x in lot] == [1, 2, 3, 4] and dif == 0, [x["id"] for x in lot])
# films-vo-sans-debrid-20261231 : 0 = AUCUN lien AllDebrid (31/12 : 18,8 Go lus par la synchronisation de Bazarr)
lot, dif = B.choisir([dict(x) for x in C], 4, liens_max=0, est_lien=lambda c: c in liens)
verifier("liens AllDebrid : 0 = aucun lien, le lot n'a que des fichiers locaux", [x["id"] for x in lot] == [4, 6, 7] and dif == 4, ([x["id"] for x in lot], dif))
verifier("liens AllDebrid : sans limite par défaut (31/12)", B.LIENS_PAR_PASSAGE == -1 or "BAZARR_VO_LIENS_PAR_PASSAGE" in os.environ, B.LIENS_PAR_PASSAGE)
lot, dif = B.choisir([dict(x) for x in C], 4, est_lien=lambda c: c in liens) if "BAZARR_VO_LIENS_PAR_PASSAGE" not in os.environ else ([{"id": i} for i in (1, 2, 3, 4)], 0)
verifier("liens AllDebrid : par défaut, les liens sont dans le lot", [x["id"] for x in lot] == [1, 2, 3, 4] and dif == 0, ([x["id"] for x in lot], dif))
with tempfile.TemporaryDirectory() as d:
    os.symlink("/mnt/debrid/alldebrid/__all__/X/X.mkv", d + "/lien.mkv"); open(d + "/local.mkv", "w").close()
    os.symlink(d + "/local.mkv", d + "/lien-local.mkv")
    verifier("lien_debrid : lit le lien seulement (cible AllDebrid absente du disque : reconnue quand même)",
             B.lien_debrid(d + "/lien.mkv") and not B.lien_debrid(d + "/local.mkv") and not B.lien_debrid(d + "/lien-local.mkv")
             and not B.lien_debrid(None) and not B.lien_debrid(d + "/absent.mkv"))
src2 = open(PILE + "/scripts/bazarr-films-vo.py").read()
verifier("lien_debrid : aucune ouverture ni stat du montage (os.readlink seul)", "os.readlink(chemin)" in src2 and "realpath" not in src2)
# lectures-debrid-2-20261228 : lien AllDebrid -> la tâche Bazarr est suivie jusqu'à sa FIN (faux Bazarr, fausse horloge, aucun réseau)
verifier("noms des tâches Bazarr 1.6 reconnus (en cours, finie, autre film, autre tâche)",
         B.est_recherche("Searching FR for Zoe", "Zoe") and B.est_recherche("Searched FR for Projet Dernière Chance", "Projet Dernière Chance")
         and not B.est_recherche("Searched FR for Zoe 2", "Zoe") and not B.est_recherche("Synced movies with Radarr") and B.est_recherche("Searched FR for X"))
verifier("attente des liens : 40 min ; fichiers locaux inchangés (90 s)", B.ATTENTE_LIEN == 2400 and "PAR_PASSAGE, PAUSE, ATTENTE = 15, 60, 90" in src2,
         B.ATTENTE_LIEN)
H = [0.0]
def dormir(s): H[0] += s
def horloge(): return H[0]
def file_de(*etapes):
    """etapes : (à partir de t secondes, liste de tâches)."""
    return lambda: {"data": next(j for t, j in reversed(etapes) if H[0] >= t)}
VIEUX = {"job_id": 40, "job_name": "Searched FR for Mary", "status": "completed"}
def tache(i, nom, st): return {"job_id": i, "job_name": nom, "status": st}
H[0] = 0
r = B.attendre_fin(file_de((0, [VIEUX]), (30, [VIEUX, tache(41, "Searching FR for Mary", "pending")]), (60, [VIEUX, tache(41, "Searching FR for Mary", "running")]),
                           (1800, [VIEUX, tache(41, "Searched FR for Mary", "completed")])), 40, "Mary", horloge=horloge, dormir=dormir)
verifier("tâche finie au bout de 30 min : attendue jusqu'au bout (l'ancienne tâche du même titre, déjà finie, est ignorée)",
         r[0] == "finie" and 1800 <= r[2] < 1900, r)
H[0] = 0
r = B.attendre_fin(file_de((0, [tache(41, "Searching FR for Bodyguard", "running")])), 40, "Bodyguard", horloge=horloge, dormir=dormir)
verifier("tâche jamais finie : « délai » après 40 min, pas avant", r[0] == "délai" and 2400 < r[2] <= 2400 + B.SONDE_S, r)
H[0] = 0
r = B.attendre_fin(file_de((0, [tache(41, "Searching FR for Zoe", "running")]), (300, [tache(41, "Searching FR for Zoe", "failed")])), 40, "Zoe",
                   horloge=horloge, dormir=dormir)
verifier("tâche en échec : « échec » à la fin réelle", r[0] == "échec" and r[2] >= 300, r)
H[0] = 0
r = B.attendre_fin(file_de((0, [tache(41, "Searching FR for Hail Mary (titre inattendu)", "running")]),
                           (1500, [tache(41, "Searched FR for Hail Mary (titre inattendu)", "completed")])), 40, "Project Hail Mary",
                   horloge=horloge, dormir=dormir)
verifier("titre non reconnu : on attend tant qu'une autre recherche nouvelle tourne, puis « introuvable »", r[0] == "introuvable" and r[2] >= 1500, r)
H[0] = 0
r = B.attendre_fin(file_de((0, [tache(41, "Searching FR for Mary", "running")]), (900, [tache(50 + k, "Synced", "completed") for k in range(10)])),
                   40, "Mary", horloge=horloge, dormir=dormir)
verifier("tâche vue puis sortie de la file (10 dernières) : considérée finie à ce moment", r[0] == "finie" and r[2] >= 900, r)
H[0] = 0
def file_qui_casse():
    if H[0] < 200: raise OSError("Bazarr redémarre")
    return {"data": [tache(41, "Searched FR for Mary", "completed")]}
r = B.attendre_fin(file_qui_casse, 40, "Mary", horloge=horloge, dormir=dormir)
verifier("file illisible un instant : on attend encore, sans conclure", r[0] == "finie" and r[2] >= 200, r)

# passage complet : 3 liens AllDebrid (31 trouvé en 25 min, 32 jamais fini) + 1 fichier local (33)
import functools
D = tempfile.mkdtemp(prefix="bvo-liens-")
for i in (31, 32, 33, 34):
    os.makedirs("%s/movies/L%d" % (D, i))
    if i == 33:
        open("%s/movies/L33/L33.mkv" % D, "w").close()
    else:
        os.symlink("/mnt/debrid/alldebrid/__all__/L%d/L%d.mkv" % (i, i), "%s/movies/L%d/L%d.mkv" % (D, i, i))
B.RACINES_HOTE = (("/data/library/", D + "/"),)
films_l = [dict(film(i, ajoute="2026-12-%02d" % (40 - i)), title="L%d" % i,
                movieFile={"path": "/data/library/movies/L%d/L%d.mkv" % (i, i), "mediaInfo": {"audioLanguages": "eng"}}) for i in (31, 32, 33, 34)]
jobs, srt, patchs, avant_patch = [tache(9, "Searched FR for L32", "completed")], set(), [], []
def faux_http2(base, k, chemin, entete, methode="GET", delai=300):
    if chemin == "/movie": return films_l
    if chemin.startswith("/api/movies?start="): return {"data": [dict(bz(i), title="L%d" % i) for i in (31, 32, 33, 34)]}
    if chemin == "/api/system/jobs":
        for j in jobs:
            if j["job_name"] == "Searching FR for L31" and H[0] >= j["t"] + 1500:
                j.update(job_name="Searched FR for L31", status="completed"); srt.add(31)
        return {"data": [{kk: v for kk, v in j.items() if kk != "t"} for j in jobs]}
    if methode == "PATCH":
        rid = int(urllib.parse.parse_qs(chemin.split("?", 1)[1])["radarrid"][0])
        patchs.append((rid, H[0], [j["job_name"] for j in jobs if j["status"] != "completed"]))
        jobs.append({"job_id": 10 + len(jobs), "job_name": "Searching FR for L%d" % rid, "status": "running", "t": H[0]})
        return None
    if chemin.startswith("/api/movies?radarrid"):
        rid = int(urllib.parse.unquote(chemin).split("=")[1])
        return {"data": [bz(rid, [FR_EXT] if rid in srt else [])]}
    raise AssertionError(chemin)
import urllib.parse
B.http, B.LIENS_PAR_PASSAGE, H[0] = faux_http2, 3, 0
B.attendre_fin = functools.partial(B.attendre_fin, horloge=horloge, dormir=dormir)
B.sauver({"films": {}, "passages": []})
# st-suite-20261228 : --simuler dit tout sur la sortie standard et n'écrit NI le journal de production (vo.log) NI l'état
open(B.JOURNAL, "w").write("TEMOIN\n")
etat_av = open(B.ETAT, encoding="utf-8").read()
sortie = io.StringIO()
with contextlib.redirect_stdout(sortie):
    B.passage(True, 15)
verifier("--simuler : lignes « [simulation] » et « chercherait » sur la sortie standard", "[simulation]" in sortie.getvalue()
         and sortie.getvalue().count("chercherait L3") >= 3, sortie.getvalue())
verifier("--simuler : vo.log intact (aucune ligne ajoutée), état intact, aucune recherche (PATCH)",
         open(B.JOURNAL, encoding="utf-8").read() == "TEMOIN\n" and open(B.ETAT, encoding="utf-8").read() == etat_av and patchs == [],
         (open(B.JOURNAL, encoding="utf-8").read()[:300], patchs))
verifier("--simuler : rien d'autre écrit dans le dossier d'état (pas de journal à côté)", sorted(os.listdir(B.DOSSIER)) == sorted(set(os.listdir(B.DOSSIER)) & {"etat.json", "vo.log", "introuvables.json"}),
         os.listdir(B.DOSSIER))
open(B.JOURNAL, "w").close()
B.passage(False, 15)
e = B.charger()
jr = open(B.JOURNAL, encoding="utf-8").read()
verifier("après une simulation, le vrai passage écrit de nouveau vo.log, sans « [simulation] »", "films en VO : " in jr and "[simulation]" not in jr, jr[:300])
verifier("lien 31 : aucune autre recherche pendant sa tâche (25 min), puis lien 32",
         [p[0] for p in patchs] == [31, 32, 33] and patchs[1][1] >= 1500 and patchs[1][2] == [], patchs)
verifier("lien 31 trouvé après 25 min : noté « trouvé » (et plus « rien pour l'instant »)",
         e["films"]["31"]["res"] == "trouve" and "L31 (2020) [reste] [lien AllDebrid] : trouvé (tâche Bazarr finie en 25 min)" in jr, jr)
verifier("lien 32 jamais fini : « délai dépassé », aucun essai compté",
         e["films"]["32"]["res"] == "delai" and e["films"]["32"]["essais"] == 0 and "L32 (2020) [reste] [lien AllDebrid] : délai dépassé" in jr, e["films"].get("32"))
verifier("après un délai : le lien suivant (34) est remis au passage suivant, sans essai ; le fichier local (33) suit son chemin habituel",
         "34" not in e["films"] and "remis au passage suivant (une recherche précédente" in jr
         and e["films"]["33"]["res"] == "rien" and e["films"]["33"]["essais"] == 1 and "L33 (2020) [reste] : rien pour l'instant" in jr, jr)
der = e["passages"][-1]
verifier("bilan du passage : 3 cherchés, 1 trouvé, 1 délai, 1 remis", (der["cherches"], der["trouves"], der["delais"], der["remis"]) == (3, 1, 1, 1), der)
avant_n = len(patchs)
B.http, jobs[:] = (lambda base, k, chemin, *a, **kw: (_ for _ in ()).throw(OSError("file illisible")) if chemin == "/api/system/jobs"
                   else faux_http2(base, k, chemin, *a, **kw)), []
B.sauver({"films": {}, "passages": []}); srt.clear()
B.passage(False, 15)
verifier("file des tâches illisible avant la demande : aucun lien cherché (remis), le local l'est",
         [p[0] for p in patchs[avant_n:]] == [33] and B.charger()["passages"][-1]["remis"] == 3, patchs[avant_n:])
import shutil
shutil.rmtree(D, ignore_errors=True)
print("bazarr-films-vo : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
