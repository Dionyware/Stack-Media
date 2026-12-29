#!/usr/bin/env python3
"""Essais HORS LIGNE de nfo-resumes-fr.py (kodi-resumes-fr-20261228) : résumés d'épisode en français dans les .nfo puis dans Kodi.
Faux TMDb et faux Kodi (serveurs HTTP sur 127.0.0.1), fausse base Sonarr, faux secrets, .nfo d'essai dans un dossier temporaire : jamais la
vraie box, jamais le vrai KODI-VERROU, jamais le vrai TMDb, aucun réseau hors de la boucle locale.
usage : python3 -I kodi-resumes-fr-20261228-test.py"""
import http.server, importlib.util, json, os, shutil, signal, sqlite3, subprocess, sys, tempfile, threading, time, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="resumes-fr-essai-")
CLE = "cle-d-essai-0123456789abcdef"
VERROU = T + "/KODI-VERROU"
OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:900] if detail and not cond else ""), flush=True)


# ---------------------------------------------------------------- faux TMDb : /3/tv/<id>?language=fr-FR&append_to_response=season/1,…
FR1 = "Clay reçoit une boîte de cassettes & découvre <pourquoi> son amie est morte, alors que le lycée est en deuil."
FR2 = "Les élèves de l'école partent en voyage et se perdent dans la forêt pendant la nuit."
FR6 = "Le professeur présente une nouvelle élève à la classe, mais elle cache un secret."
FR9 = "Un an après, les héros se retrouvent dans la ville pour une dernière aventure."
FR11 = "Le doyen reçoit un nouveau costume et il ne veut plus le quitter de la journée."
TMDB = {100: {1: [(1, "2020-01-01", FR1), (2, "2020-01-08", FR2), (4, "2020-01-22", ""), (6, "2020-02-05", FR6),
                  (5, "2020-01-29", "The students leave for a trip and they are lost in the woods of the old town."),
                  (10, "2019-05-05", "Un résumé français, mais celui d'un autre épisode que celui de Sonarr."), (11, "2020-03-15", FR11),
                  (12, "2020-03-22", FR2)],
              2: [(1, "2020-03-01", FR9)]},
        43513: {1: [(1, "1980-01-06", FR2)]}}


class FauxTmdb(http.server.BaseHTTPRequestHandler):
    appels = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        FauxTmdb.appels.append((u.path, q.get("language"), q.get("append_to_response")))
        if q.get("api_key") != CLE:
            self.send_response(401); self.end_headers(); return
        s = TMDB.get(int(u.path.rsplit("/", 1)[1]))
        if s is None:
            self.send_response(404); self.end_headers(); return
        d = {"seasons": [{"season_number": n} for n in s]}
        for x in (q.get("append_to_response") or "").split(","):
            n = int(x.split("/")[1]) if x else None
            if n in s:
                d[x] = {"episodes": [{"episode_number": e, "air_date": date, "overview": r, "name": "Épisode %d" % e} for e, date, r in s[n]]}
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)


# ---------------------------------------------------------------- faux Kodi : JSON-RPC
class FauxKodi(http.server.BaseHTTPRequestHandler):
    lecture, apres, occupe = False, None, False
    partiel, lent = None, 0             # contre-lecture-20261229 (I7) : relevé partiel (« absent », « court », « vide », « erreur ») ; écriture lente
    episodes, appels, ecrits, verrou_vu = [], [], [], []

    def log_message(self, *a):
        pass

    def do_POST(self):
        K = FauxKodi
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m, p = d["method"], d.get("params") or {}
        K.appels.append(m)
        if m == "JSONRPC.Ping":
            r = "pong"
        elif m == "Player.GetActivePlayers":
            r = [{"playerid": 1}] if K.lecture or (K.apres is not None and len(K.ecrits) >= K.apres) else []
        elif m == "XBMC.GetInfoBooleans":
            r = {b: not K.occupe for b in p["booleans"]}
        elif m == "VideoLibrary.GetEpisodes" and K.partiel == "absent":
            r = None                                                    # réponse sans résultat
        elif m == "VideoLibrary.GetEpisodes" and K.partiel == "court":
            r = {"episodes": [dict(x) for x in K.episodes[:2]], "limits": {"start": 0, "end": 2, "total": len(K.episodes)}}
        elif m == "VideoLibrary.GetEpisodes" and K.partiel == "vide":
            r = {"limits": {"start": 0, "end": 0, "total": 0}}
        elif m == "VideoLibrary.GetEpisodes" and K.partiel == "erreur":
            b = json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32100, "message": "Internal error."}}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
            return
        elif m == "VideoLibrary.GetEpisodes":
            a, b = p["limits"]["start"], p["limits"]["end"]
            r = {"episodes": [dict(x) for x in K.episodes[a:b]], "limits": {"start": a, "end": min(b, len(K.episodes)), "total": len(K.episodes)}}
        elif m == "VideoLibrary.SetEpisodeDetails":
            time.sleep(K.lent)
            K.ecrits.append(p); K.verrou_vu.append(os.path.exists(VERROU))
            assert set(p) == {"episodeid", "plot"}, p
            next(x for x in K.episodes if x["episodeid"] == p["episodeid"])["plot"] = p["plot"]
            r = "OK"
        else:
            r = None
            K.ecrits.append({"interdit": m})
        b = json.dumps({"jsonrpc": "2.0", "id": 1, "result": r}).encode()
        try:
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
        except OSError:
            pass                                    # client arrêté pendant l'écriture lente (essai du SIGTERM)


def serveur(classe):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), classe)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


PT, PK = serveur(FauxTmdb), serveur(FauxKodi)

# ---------------------------------------------------------------- fausse pile : secrets, Sonarr, .nfo
os.makedirs(T + "/secrets"); os.makedirs(T + "/config"); os.makedirs(T + "/tv/Show/Season 01"); os.makedirs(T + "/tv/Tom/Season 01")
open(T + "/secrets/apps.env", "w").write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai\n")
open(T + "/secrets/media.env", "w").write("COREELEC_HOST=127.0.0.1\n")
open(T + "/secrets/tmdb.env", "w").write("TMDB_API_KEY=%s\n" % CLE)
EN = "As the school mourns the death of Hannah, her friend Clay receives a box of tapes with the reasons of her choice."
COURT = "Dean Fogg gets a new suit."
c = sqlite3.connect(T + "/config/sonarr.db")
c.execute("create table Series (Id integer primary key, Title text, TmdbId integer)")
c.execute("create table Episodes (Id integer primary key, SeriesId integer, SeasonNumber integer, EpisodeNumber integer, Title text, Overview text, AirDate text, TvdbId integer)")
c.executemany("insert into Series values (?,?,?)", [(1, "Show", 100), (2, "Tom", 43513), (3, "Sans TMDb", 0)])
EPS = [(1, 1, "2020-01-01", 11), (1, 2, "2020-01-08", 12), (1, 3, "2020-01-15", 13), (1, 4, "2020-01-22", 14), (1, 5, "2020-01-29", 15), (1, 6, "2020-02-05", 16),
       (1, 7, "2020-02-12", 17), (1, 9, "2020-03-01", 19), (1, 10, "2020-03-08", 20), (1, 11, "2020-03-15", 21)]
c.executemany("insert into Episodes (SeriesId, SeasonNumber, EpisodeNumber, Title, Overview, AirDate, TvdbId) values (1,?,?,'T',?,?,?)",
              [(s, e, COURT if e == 11 else EN, d, t) for s, e, d, t in EPS])
c.execute("insert into Episodes (SeriesId, SeasonNumber, EpisodeNumber, Title, Overview, AirDate, TvdbId) values (2,1,1,'T','x','1980-01-06',31)")
c.execute("insert into Episodes (SeriesId, SeasonNumber, EpisodeNumber, Title, Overview, AirDate, TvdbId) values (3,1,1,'T','x','1990-01-01',41)")
c.commit(); c.close()


def nfo(tvdb, plot, n=1, fin="\n"):
    bloc = "<episodedetails>%s  <title>Titre &amp; suite</title>%s%s%s</episodedetails>%s" % (
        fin, fin, ("  %s%s" % (plot, fin)) if plot is not None else "", ('  <uniqueid type="tvdb" default="true">%s</uniqueid>%s' % (tvdb, fin)) if tvdb else "", fin)
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + fin + bloc * n


P = lambda t: "<plot>%s</plot>" % t
FICHES = {"a.nfo": nfo(11, P(EN), fin="\r\n"),                       # anglais, TMDb français -> remplacé (fins de ligne Windows gardées)
          "b.nfo": nfo(12, "<plot />"),                              # vide -> rempli
          "c.nfo": nfo(13, P("Un résumé déjà en français, que personne ne doit toucher dans cette fiche.")),
          "d.nfo": nfo(14, P(EN)),                                   # TMDb sans résumé français -> laissé
          "e.nfo": nfo(15, P(EN)),                                   # « français » de TMDb en anglais -> laissé
          "f.nfo": nfo(16, None),                                    # sans balise <plot> -> posée sous le titre
          "g.nfo": nfo(17, P(EN), n=2),                              # deux épisodes -> laissé
          "h.nfo": nfo(None, None),                                  # fiche de la station, sans identifiant -> laissé
          "i.nfo": nfo(19, P(EN)),                                   # S01E09 chez Sonarr = S02E01 chez TMDb (même date) -> remplacé par la date
          "j.nfo": nfo(20, P(EN)),                                   # même numéro chez TMDb mais autre date, aucune date commune -> laissé
          "k.nfo": nfo(21, P(COURT))}                                # anglais trop court pour les mots courants, mais texte de Sonarr -> remplacé
W = T + "/tv/Show/Season 01/"
for n, t in FICHES.items():
    with open(W + n, "w", encoding="utf-8", newline="") as g:
        g.write(t)
with open(T + "/tv/Tom/Season 01/t.nfo", "w", encoding="utf-8") as g:
    g.write(nfo(31, P(EN)))                                           # série à la numérotation douteuse (liste de nfo-episodes-fr.py)
with open(T + "/tv/Tom/Season 01/u.nfo", "w", encoding="utf-8") as g:
    g.write(nfo(41, P(EN)))                                           # série sans identifiant TMDb
os.symlink("/mnt/debrid/absent.nfo", W + "lien.nfo")
etat = lambda: {n: open(W + n, encoding="utf-8", newline="").read() for n in sorted(os.listdir(W)) if n != "lien.nfo"}

KODI0 = [{"episodeid": 1, "file": "smb://essai/tv/Show/Season 01/a.mkv", "plot": EN, "label": "a"},
         {"episodeid": 2, "file": "smb://essai/tv/Show/Season 01/b.mkv", "plot": "", "label": "b"},
         {"episodeid": 6, "file": "smb://essai/tv/Show/Season 01/f.mp4", "plot": "", "label": "f"},
         {"episodeid": 9, "file": "smb://essai/tv/Show/Season 01/i.mkv", "plot": "Un texte choisi à la main dans Kodi.", "label": "i"},
         {"episodeid": 50, "file": "smb://essai/tv/Autre/x.mkv", "plot": EN, "label": "x"}]     # k.nfo : absent de Kodi
FauxKodi.episodes = [dict(x) for x in KODI0]
kodi = lambda: {x["episodeid"]: x["plot"] for x in FauxKodi.episodes}

ENV = dict(os.environ, MEDIA_STACK_RACINE=T, KODI_VERROU_CHEMIN=VERROU, BOX_ABSENCE_INTERRUPTEUR=T + "/BOX-ABSENTE", KODI_RPC_HOTE="127.0.0.1:%d" % PK,
           NFO_FR_RACINES=T + "/tv", NFO_FR_SONARR=T + "/config/sonarr.db", NFO_RESUMES_SAUVEGARDES=T + "/sauv", NFO_RESUMES_CACHE=T + "/etat/tmdb-fr.json",
           NFO_RESUMES_TMDB="http://127.0.0.1:%d/3/" % PT, NFO_RESUMES_KODI_CHEMINS="smb://essai/tv/=" + T + "/tv/", NFO_RESUMES_PAUSE="0")
ENV.pop("TMDB_API_KEY", None)


def lance(*a, **env):
    x = subprocess.run([sys.executable, "-I", SCRIPTS + "/nfo-resumes-fr.py", *a], env=dict(ENV, **env), capture_output=True, text=True, timeout=60)
    return x.returncode, x.stdout + x.stderr


def raz():
    FauxKodi.appels.clear(); FauxKodi.ecrits.clear(); FauxKodi.verrou_vu.clear(); FauxTmdb.appels.clear()


# ---------------------------------------------------------------- 1. langue
sp = importlib.util.spec_from_file_location("nfo_resumes_fr", SCRIPTS + "/nfo-resumes-fr.py")
os.environ.update(MEDIA_STACK_RACINE=T)
R = importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
v("langue : anglais reconnu, même court et sans « the »", R.langue(EN) == "en" and R.langue("Dany exchanges gifts in Yunkai; Brienne faces a formidable foe in Harrenhal.") == "en")
v("langue : français reconnu, noms anglais compris", R.langue(FR1) == "fr" and R.langue("Rick et le groupe de The Walking Dead quittent la ville pour la ferme.") == "fr")
v("langue : vide, et indéterminé plutôt que deviné", R.langue("  ") == "vide" and R.langue(None) == "vide" and R.langue(COURT) == "?" and R.langue("Sangoku affronte Vegeta.") == "?")
v("pose : balise remplacée, ou posée sous le titre avec le même retrait", R.poser("<a>\r\n  <title>T</title>\r\n</a>", "x & y") == "<a>\r\n  <title>T</title>\r\n  <plot>x &amp; y</plot>\r\n</a>"
  and R.poser("<title>T</title><plot />", "é") == "<title>T</title><plot>é</plot>")

# ---------------------------------------------------------------- 2. simulation
avant = etat()
code, s = lance("--simuler")
v("simulation : cinq fiches changeraient, aucun .nfo écrit, aucun journal", code == 0 and "5 fiches .nfo changeraient" in s and etat() == avant and not os.path.exists(T + "/sauv"), s)
v("simulation : raisons dites", all(x in s for x in ("TMDb sans résumé français", "pas reconnu comme français", "numérotation douteuse", "pas une fiche d'un seul épisode",
                                                    "série hors Sonarr", "déjà en français", "non retrouvé chez TMDb", "série sans identifiant TMDb")), s)
v("simulation : compte par série (2 vides, 6 anglais, 5 remplacés, 3 restent)", any(l.split() == ["Show", "2", "6", "5", "3"] for l in s.splitlines()), s)
v("simulation : Kodi lu sans rien écrire (3 à porter, 1 autre texte laissé, 1 absente)", not FauxKodi.ecrits and "3 à porter" in s and "1 autre texte" in s and "1 absente" in s
  and kodi() == {x["episodeid"]: x["plot"] for x in KODI0}, s)
v("TMDb : français demandé, deux appels pour la série (la saison 2 n'existe pas chez Sonarr), série douteuse jamais demandée",
  [a[0] for a in FauxTmdb.appels] == ["/3/tv/100", "/3/tv/100"] and all(a[1] == "fr-FR" for a in FauxTmdb.appels)
  and [a[2] for a in FauxTmdb.appels] == ["season/1", "season/2"], FauxTmdb.appels)
v("la clé TMDb n'est jamais affichée", CLE not in s)
raz()
code, s = lance("--simuler", "--sans-box")
v("cache : second passage sans aucun appel à TMDb ; --sans-box : aucune requête vers Kodi", code == 0 and not FauxTmdb.appels and not FauxKodi.appels and "5 fiches .nfo changeraient" in s, s)

# ---------------------------------------------------------------- 3. application pendant une lecture : .nfo écrits, Kodi attend
raz(); FauxKodi.lecture = True
code, s = lance("--appliquer")
ap = etat()
v("appliqué : seules les cinq fiches sûres changent", code == 0 and sorted(n for n in ap if ap[n] != avant[n]) == ["a.nfo", "b.nfo", "f.nfo", "i.nfo", "k.nfo"], s)
v("appliqué : seul <plot> change, texte protégé, fins de ligne gardées", ap["a.nfo"] == avant["a.nfo"].replace(EN, R.escape(FR1)) and "&amp; découvre &lt;pourquoi&gt;" in ap["a.nfo"]
  and ap["b.nfo"] == avant["b.nfo"].replace("<plot />", P(R.escape(FR2))) and ap["i.nfo"] == avant["i.nfo"].replace(EN, FR9) and ap["k.nfo"] == avant["k.nfo"].replace(COURT, FR11)
  and ap["f.nfo"] == avant["f.nfo"].replace("</title>\n", "</title>\n  " + P(FR6) + "\n"), ap["f.nfo"])
v("lecture en cours : rien n'est écrit dans Kodi, ni verrou, la file attend", not FauxKodi.ecrits and not os.path.exists(VERROU) and "occupée" in s
  and len(json.load(open(T + "/sauv/kodi-file.json"))) == 5 and "VideoLibrary.GetEpisodes" not in FauxKodi.appels, s)
J = [T + "/sauv/" + n for n in sorted(os.listdir(T + "/sauv")) if n.startswith("resumes-")]
v("journal avant / après écrit", len(J) == 1 and len(open(J[0], encoding="utf-8").read().splitlines()) == 5)

# ---------------------------------------------------------------- 4. verrou d'un autre, pause d'absence, télécommande en main
raz(); FauxKodi.lecture = False
open(VERROU, "w").write("autre-script 2026-12-28 pid 1\n")
code, s = lance("--appliquer")
v("KODI-VERROU d'un autre : aucune requête, verrou laissé", code == 0 and not FauxKodi.appels and open(VERROU).read().startswith("autre-script") and "KODI-VERROU présent" in s, s)
os.unlink(VERROU)
open(T + "/BOX-ABSENTE", "w").close()
code, s = lance("--appliquer")
v("pause d'absence : aucune requête vers la box", code == 0 and not FauxKodi.appels and "pause d'absence" in s, s)
os.unlink(T + "/BOX-ABSENTE")
FauxKodi.occupe = True
code, s = lance("--appliquer")
v("télécommande en main : rien n'est écrit", code == 0 and not FauxKodi.ecrits and "occupée" in s, s)
FauxKodi.occupe = False

# ---------------------------------------------------------------- 5. box libre : portage, arrêt si une lecture démarre, reprise
raz(); FauxKodi.apres = 1
code, s = lance("--appliquer")
v("une lecture démarre après la première écriture : arrêt net, verrou rendu, le reste attend", code == 0 and len(FauxKodi.ecrits) == 1 and not os.path.exists(VERROU)
  and "une lecture a démarré" in s and len(json.load(open(T + "/sauv/kodi-file.json"))) == 2, s)
FauxKodi.apres = None
code, s = lance("--appliquer")
v("reprise : les trois fiches portées, plot seul, verrou tenu à chaque écriture puis rendu", code == 0 and len(FauxKodi.ecrits) == 3 and all(FauxKodi.verrou_vu)
  and not os.path.exists(VERROU) and all(set(e) == {"episodeid", "plot"} for e in FauxKodi.ecrits), s)
v("Kodi : textes d'avant remplacés, texte choisi à la main et autres fiches intacts", kodi() == {1: FR1, 2: FR2, 6: FR6, 9: KODI0[3]["plot"], 50: EN}, kodi())
v("file vidée, aucune fiche .nfo réécrite", json.load(open(T + "/sauv/kodi-file.json")) == {} and "aucune fiche .nfo à écrire" in s and etat() == ap, s)
raz()
code, s = lance("--appliquer")
v("second passage : plus rien à faire, la box n'est même pas interrogée", code == 0 and not FauxKodi.appels and "rien à porter" in s, s)

# ---------------------------------------------------------------- 6. retour
with open(W + "k.nfo", "a", encoding="utf-8") as g:
    g.write("<!-- modifié depuis -->")
code, s = lance("--retour", J[0])
ret = etat()
v("retour : contenu d'avant remis à l'octet, fiche modifiée depuis laissée", code == 0 and all(ret[n] == avant[n] for n in avant if n != "k.nfo") and ret["k.nfo"].endswith("depuis -->")
  and "4 fiches remises, 1 laissées" in s, s)
v("retour : Kodi retrouve ses textes d'avant, sous verrou", kodi() == {x["episodeid"]: x["plot"] for x in KODI0} and all(FauxKodi.verrou_vu) and not os.path.exists(VERROU), kodi())
v("aucune méthode autre que la lecture et SetEpisodeDetails", set(FauxKodi.appels) <= {"JSONRPC.Ping", "Player.GetActivePlayers", "XBMC.GetInfoBooleans", "VideoLibrary.GetEpisodes",
                                                                                      "VideoLibrary.SetEpisodeDetails"} and not any("interdit" in e for e in FauxKodi.ecrits), set(FauxKodi.appels))

# ---------------------------------------------------------------- 6 bis. contre-lecture-20261229 (I7) : relevé partiel, SIGTERM
raz(); FauxKodi.lecture = True
code, s = lance("--appliquer")                      # les .nfo sont réécrits, la file est remplie, la box (occupée) n'est pas lue
FauxKodi.lecture = False
Q0 = json.load(open(T + "/sauv/kodi-file.json"))
v("I7 : file remplie avant les relevés partiels", code == 0 and len(Q0) >= 4 and not FauxKodi.ecrits, s)
raz(); FauxKodi.lent = 3
proc = subprocess.Popen([sys.executable, "-I", SCRIPTS + "/nfo-resumes-fr.py", "--appliquer"], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
fin = time.time() + 30
while time.time() < fin and not os.path.exists(VERROU):
    time.sleep(0.05)
pose = os.path.exists(VERROU)
proc.send_signal(signal.SIGTERM)                    # systemctl stop, TimeoutStartSec : pendant une écriture, verrou tenu
try:
    s = proc.communicate(timeout=30)[0]
except subprocess.TimeoutExpired:
    proc.kill(); s = proc.communicate()[0]
v("I7 : SIGTERM pendant le portage : sortie propre (143), KODI-VERROU rendu, la file n'est pas vidée",
  pose and proc.returncode == 143 and not os.path.exists(VERROU) and json.load(open(T + "/sauv/kodi-file.json")) == Q0, (pose, proc.returncode, s))
if os.path.exists(VERROU):
    os.unlink(VERROU)                               # verrou orphelin (code d'avant) : retiré pour que la suite de l'essai reste lisible
time.sleep(3.5)                                     # l'écriture en cours chez le faux Kodi se termine
FauxKodi.lent = 0
for mode, dit in (("absent", "relevé partiel (réponse sans résultat"), ("court", "relevé partiel (2 fiches lues sur 5 annoncées"),
                  ("vide", "relevé partiel (Kodi n'annonce aucun épisode"), ("erreur", "relevé impossible")):
    raz(); FauxKodi.partiel = mode
    json.dump(Q0, open(T + "/sauv/kodi-file.json", "w"))            # chaque cas part de la même file
    code, s = lance("--appliquer")
    v("I7 : relevé %s : RIEN n'est retiré de la file, rien n'est écrit dans Kodi, aucun verrou, c'est dit" % mode,
      code == 0 and json.load(open(T + "/sauv/kodi-file.json")) == Q0 and not FauxKodi.ecrits and not os.path.exists(VERROU) and dit in s
      and "absente de Kodi" not in s, s)
FauxKodi.partiel = None; raz()
code, s = lance("--appliquer")
v("I7 : relevé complet ensuite : la file est portée puis vidée comme avant", code == 0 and json.load(open(T + "/sauv/kodi-file.json")) == {}
  and not os.path.exists(VERROU), s)

# ---------------------------------------------------------------- 7. sans clé, clé refusée, usage
raz(); os.unlink(T + "/etat/tmdb-fr.json"); os.rename(T + "/secrets/tmdb.env", T + "/secrets/tmdb.env.mis-de-cote")
x = etat()
code, s = lance("--appliquer")
v("sans clé : aucun appel à TMDb, rien n'est écrit, c'est dit", code == 0 and not FauxTmdb.appels and etat() == x and "clé TMDb absente" in s and "non vérifiées" in s, s)
open(T + "/secrets/tmdb.env", "w").write("TMDB_API_KEY=mauvaise-cle-0000\n")
code, s = lance("--appliquer", "--sans-box")
v("clé refusée : rien n'est écrit, la clé n'apparaît pas", code == 0 and etat() == x and "TMDb non lu" in s and "mauvaise-cle" not in s and "api_key" not in s, s)
n = len(FauxTmdb.appels)
code, s = lance("--simuler", "--sans-box")
v("échec gardé en cache : pas de nouvel appel avant le lendemain", len(FauxTmdb.appels) == n, FauxTmdb.appels)
v("usage : option inconnue ou retour sans journal = code 2, rien n'est fait", lance("--tout")[0] == 2 and lance("--retour")[0] == 2 and lance("--simuler", "--appliquer")[0] == 2 and etat() == x)

shutil.rmtree(T, ignore_errors=True)
print("%d réussis, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
