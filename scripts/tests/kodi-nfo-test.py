#!/usr/bin/env python3
"""Essais HORS LIGNE des NFO d'épisode écrits par kodi-biblio-file.py et de l'arrêt des remises en file de kodi-rattrapage.py (kodi-nfo-20261225).
Faux Kodi, faux Sonarr et faux Ombi (titres français) HTTP locaux, dossier temporaire : ni la box, ni Sonarr, ni les vrais disques. Le faux Kodi se comporte comme le vrai :
une analyse crée la fiche d'un fichier si son numéro est connu de « TMDb » ou s'il a un NFO d'épisode lisible, sinon il l'ignore sans rien dire.
audits-20261227 : rattrapage sauté (code 0, rien lu, rien en file) quand la box est occupée (lecture, télécommande utilisée).
kodi-rattrapage-20261228 : absent jamais abandonné tant que son fichier est sur la station (délai croissant 1 h, 6 h, 24 h, puis tous les jours),
fichier introuvable jamais remis en file, rapport regroupé par série ou film (titre propre), passage --auto (complet une fois par jour, léger
entre deux, rien lu quand rien n'est dû), « absent depuis N jours » et note du contrôle de la nuit après 3 jours, jamais urgente.
usage : python3 -I kodi-nfo-test.py    (KODI_NFO_SCRIPTS=dossier : essayer une autre copie des deux scripts)"""
import contextlib, http.server, importlib.util, io, json, os, re, shutil, sys, tempfile, threading, time
import xml.etree.ElementTree as ET
ICI = os.path.dirname(os.path.abspath(__file__))
S = os.path.dirname(ICI)
SRC = os.environ.get("KODI_NFO_SCRIPTS", S)
sys.path[:0] = [S, S + "/qualite"]
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:500] if detail and not cond else ""))


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sys.modules[nom] = m; sp.loader.exec_module(m); return m


T = tempfile.mkdtemp(prefix="kodi-nfo-essai-")
os.environ["BOX_ABSENCE_INTERRUPTEUR"] = T + "/BOX-ABSENTE"
import lib_commun as lc
lc.env = lambda cle, defaut="", fichiers=None: "essai" if cle.startswith("KODI_WEB_") else defaut
KB = charger("kb_essai", SRC + "/kodi-biblio-file.py")
KR = charger("kr_essai", SRC + "/kodi-rattrapage.py")
SMB, ARR = "smb://10.0.0.10/", "/data/"
RACINES = {"trident/series/": T + "/trident/Séries/", "media/tv/": T + "/library/tv/"}
ARRS = {"trident/series/": ARR + "trident/series/", "media/tv/": ARR + "library/tv/"}


def local(kodi):
    for r, l in RACINES.items():
        if kodi.startswith(SMB + r): return l + kodi[len(SMB + r):]


class Monde:
    """État commun des deux faux serveurs."""
    def __init__(s): s.vider()
    def vider(s):
        s.fiches, s.scans, s.series, s.fichiers, s.episodes, s.tmdb = {}, [], [], {}, {}, set()
        s.lecture_apres_scan = s.lecture = s.sonarr_mort = s.menus = False; s.sonarr_appels = []; s.n = 0
        s.cache, s.relus, s.parent_vide = set(), [], False       # tele-complete-20261227 : dossiers que Kodi croit inexistants (liste en mémoire)
        s.ombi, s.ombi_appels, s.ombi_pause = None, [], 0
    def scan(s, d):
        s.scans.append(d)
        if d in s.cache: return                             # « Process directory … does not exist - skipping scan »
        for base, _, noms in os.walk(local(d)):
            for n in sorted(noms):
                if not n.endswith(".mkv"): continue
                v = os.path.join(base, n); k = d + os.path.relpath(v, local(d))
                m = re.search(r"S(\d+)E(\d+)", n); num = (int(m[1]), int(m[2])); nfo = v[:-4] + ".nfo"
                if k in s.fiches: continue
                if os.path.exists(nfo):
                    e = ET.parse(nfo).getroot(); num = (int(e.findtext("season")), int(e.findtext("episode"))); titre = e.findtext("title")
                elif num in s.tmdb: titre = "TMDb"
                else: continue
                s.n += 1
                s.fiches[k] = {"episodeid": s.n, "file": k, "season": num[0], "episode": num[1], "title": titre, "playcount": 0,
                               "resume": {"position": 0, "total": 0}, "dateadded": "", "lastplayed": "", "tvshowid": 1}
        if s.lecture_apres_scan: s.lecture = True
    def kodi(s, m, p):
        if m == "Player.GetActivePlayers": return [{"playerid": 1}] if s.lecture else []
        if m == "XBMC.GetInfoBooleans": return {"Library.IsScanningVideo": False, "System.IdleTime(120)": not s.menus}   # audits-20261227 : repos 2 min
        if m == "VideoLibrary.Scan": s.scan(p["directory"]); return "OK"
        if m == "Files.GetDirectory":
            d = p["directory"]; s.relus.append(d)
            if s.parent_vide: return {"files": []}
            s.cache = {c for c in s.cache if not c.startswith(d)}
            return {"files": [{"file": d + n + "/", "filetype": "directory", "label": n} for n in sorted(os.listdir(local(d)))]}
        if m == "VideoLibrary.GetMovies": return {"movies": []}
        if m == "VideoLibrary.GetEpisodes":
            d = (p.get("filter") or {}).get("value", ""); return {"episodes": [f for k, f in s.fiches.items() if k.startswith(d)]}
        if m == "VideoLibrary.RemoveEpisode": s.fiches = {k: f for k, f in s.fiches.items() if f["episodeid"] != p["episodeid"]}; return "OK"
        if m == "VideoLibrary.SetEpisodeDetails":
            next(f for f in s.fiches.values() if f["episodeid"] == p["episodeid"]).update({k: v for k, v in p.items() if k != "episodeid"}); return "OK"
        return "pong"
    def sonarr(s, chemin):
        s.sonarr_appels.append(chemin)
        q = re.search(r"seriesId=(\d+)", chemin)
        return s.series if chemin == "/series" else (s.fichiers if chemin.startswith("/episodefile") else s.episodes)[int(q[1])]


M = Monde()
ATTENDRE = time.sleep


class Http(http.server.BaseHTTPRequestHandler):
    def log_message(s, *a): pass
    def rendre(s, o, code=200):
        b = json.dumps(o).encode(); s.send_response(code); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_POST(s):
        r = json.loads(s.rfile.read(int(s.headers["Content-Length"])))
        if s.path == "/api/v1/token": M.ombi_appels.append(s.path); return s.rendre({"access_token": "jeton"}) if M.ombi is not None else s.rendre({}, 503)
        s.rendre({"jsonrpc": "2.0", "id": 1, "result": M.kodi(r["method"], r.get("params") or {})})
    def do_GET(s):
        if s.path.startswith("/api/v2/Search/tv/moviedb/"):
            M.ombi_appels.append(s.path); ATTENDRE(M.ombi_pause)
            try: return s.rendre({"seasonRequests": M.ombi} if s.headers.get("Authorization") == "Bearer jeton" else {}, 200)
            except OSError: return
        s.rendre({}, 503) if M.sonarr_mort else s.rendre(M.sonarr(s.path))


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Http); threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
os.environ["KODI_RPC_HOTE"] = "127.0.0.1:%d" % PORT
DATA, JOURNAL = T + "/data", T + "/journal"
KB.HOTES, KB.SONARR, KB.OMBI = ["127.0.0.1:%d" % PORT], "http://127.0.0.1:%d" % PORT, "http://127.0.0.1:%d" % PORT
KB.PILE, KB.FILES, KB.VERROU, KB.JOURNAL, KB.ECHECS = T, [DATA + "/biblio-file.jsonl", DATA + "/biblio-signalements.jsonl"], T + "/KODI-VERROU", JOURNAL, JOURNAL + "/echecs"
KB.NFO_RACINES = [(SMB + r, l) for r, l in RACINES.items()]
KB.KODI_LOCAL = KB.NFO_RACINES
KB.time.sleep = lambda s: None                          # module time partagé : aucune attente dans ce processus
KB.verrous.surveiller = KR.verrous.surveiller = lambda *a, **k: True
KR.FILE, KR.DVERROU, KR.JOURNAL, KR.FAITS = DATA + "/biblio-file.jsonl", T + "/DEMANDES-VERROU", T + "/rattrapage", JOURNAL + "/biblio-file.jsonl.fait-*"
KR.ARR_LOCAL = KR.ARR_DISQUE = [(ARRS[r], l) for r, l in RACINES.items()]
KR.DEBRID = ("/mnt/debrid/", T + "/debrid/")          # kodi-rattrapage-20261228 : cibles des liens, vues de l'« hôte »
HORLOGE = [None]
KR.MAINTENANT = lambda: HORLOGE[0] if HORLOGE[0] is not None else time.time()
NTFY = []
KR.Q.ntfy = lambda *a, **k: NTFY.append(a)
KR.Q.Arr = lambda nom: (lambda methode, chemin, corps=None, delai=0: [] if nom == "radarr" else M.sonarr(chemin))


def neuf():
    for d in ("trident", "library", "data", "journal", "rattrapage", "debrid"): shutil.rmtree(T + "/" + d, ignore_errors=True)
    HORLOGE[0] = None
    for d in list(RACINES.values()) + [DATA, JOURNAL]: os.makedirs(d)
    M.vider(); NTFY.clear()


def serie(racine, nom, numeros, sid=1, lien=True):
    """Série de Sonarr et ses fichiers ; lien=True : lien symbolique vers /mnt/debrid (cible absente de l'hôte). -> chemins Arr"""
    a = ARRS[racine] + nom; M.series.append({"id": sid, "title": nom + " & Cie", "path": a, "tmdbId": 1, "statistics": {"episodeFileCount": len(numeros)}})
    M.fichiers[sid], M.episodes[sid], out = [], [], []
    for i, (s, e) in enumerate(numeros, 1):
        rel = "Season %02d/%s - S%02dE%02d.mkv" % (s, nom, s, e); v = RACINES[racine] + nom + "/" + rel; os.makedirs(os.path.dirname(v), exist_ok=True)
        os.symlink("/mnt/debrid/essai/%d.mkv" % i, v) if lien else open(v, "w").close()
        M.fichiers[sid].append({"id": i, "path": a + "/" + rel, "relativePath": rel, "seasonNumber": s,
                                "dateAdded": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7200))})
        M.episodes[sid].append({"episodeFileId": i, "seasonNumber": s, "episodeNumber": e, "title": "Titre <%d> & fin" % e, "airDate": "2010-01-21", "overview": "Résumé é", "tvdbId": 1000 + i})
        out.append(a + "/" + rel)
    return out


def file(nouveaux, dossier):
    with open(KB.FILES[0], "a") as f: f.write(json.dumps({"t": 1, "genre": "tv", "dossier": dossier, "nouveaux": nouveaux, "anciens": []}) + "\n")
    vieillir()


def vieillir():
    if os.path.exists(KB.FILES[0]): os.utime(KB.FILES[0], (1, time.time() - 120))


def passage(mod=KB, args=("--appliquer",)):
    o, e = io.StringIO(), io.StringIO(); KB.NFO_ECRITS = 0; KB._OMBI.update(jeton=None, muet=False); vieillir()          # un passage = un processus neuf
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        if mod is KB: sys.argv = ["essai"] + list(args); code = KB.main()
        else: code = KR.main(list(args))
    return code, o.getvalue(), e.getvalue()


def nfos(): return sorted(os.path.join(b, n) for r in RACINES.values() for b, _, ns in os.walk(r) for n in ns if n.endswith(".nfo"))
def en_file(): return os.path.exists(KB.FILES[0]) and os.path.getsize(KB.FILES[0]) > 0


print("1. numérotation inconnue de TMDb, vidéo = lien vers /mnt/debrid")
for racine in RACINES:
    neuf(); ch = serie(racine, "Naruto", [(7, 1), (7, 2)]); file(ch[:1], ARRS[racine] + "Naruto")
    code, o, e = passage(); n = nfos()
    verif(racine + " : la fiche du nouveau fichier est créée", code == 0 and [f["episode"] for f in M.fiches.values()] == [1], (code, o, e))
    verif(racine + " : NFO de CE fichier seulement (le voisin sans fiche n'en reçoit pas)", len(n) == 1 and n[0].endswith("S07E01.nfo"), n)
    verif(racine + " : une analyse, puis UNE seule autre", M.scans == [SMB + racine + "Naruto/"] * 2, M.scans)
    verif(racine + " : file vide, verrou rendu", not en_file() and not os.path.exists(KB.VERROU))
r = ET.parse(n[0]).getroot()
verif("contenu : titre échappé, saison, épisode, date, identifiant TVDB", (r.findtext("title"), r.findtext("season"), r.findtext("episode"), r.findtext("aired"), r.findtext("uniqueid")) == ("Titre <1> & fin", "7", "1", "2010-01-21", "1001"))
verif("propriétaire de la vidéo (lstat), droits 664", os.lstat(n[0]).st_uid == os.lstat(n[0][:-4] + ".mkv").st_uid and os.stat(n[0]).st_mode & 0o777 == 0o664)
verif("NFO créé noté pour le retour arrière", json.loads(open(JOURNAL + "/nfo-crees.journal").read())["chemin"] == n[0])
neuf(); ch = serie("media/tv/", "Lost", [(4, 13)]); M.episodes[1].append(dict(M.episodes[1][0], episodeNumber=14)); file(ch, ARR + "library/tv/Lost"); passage()
verif("fichier double : un bloc par épisode", open(nfos()[0]).read().count("<episodedetails>") == 2)

print("2. rien à faire")
neuf(); M.tmdb = {(1, 1)}; ch = serie("trident/series/", "Connue", [(1, 1)]); file(ch, ARR + "trident/series/Connue"); passage()
verif("numéro connu de TMDb : fiche TMDb, aucun NFO, une seule analyse, Sonarr non lu", len(M.fiches) == 1 and not nfos() and len(M.scans) == 1 and not M.sonarr_appels)
neuf(); ch = serie("trident/series/", "Voisine", [(1, 1), (1, 2)]); file([], ARR + "trident/series/Voisine"); passage()
verif("fichiers anciens sans fiche, aucun nouveau : aucun NFO", not nfos() and len(M.scans) == 1)
neuf(); ch = serie("trident/series/", "Partie", [(1, 1)]); os.unlink(RACINES["trident/series/"] + "Partie/Season 01/Partie - S01E01.mkv"); file(ch, ARR + "trident/series/Partie"); passage()
verif("vidéo repartie entre-temps : aucun NFO", not nfos() and len(M.scans) == 1)

print("3. NFO déjà présent")
neuf(); ch = serie("trident/series/", "Deja", [(7, 1)]); n = RACINES["trident/series/"] + "Deja/Season 07/Deja - S07E01.nfo"
MOI = "<episodedetails><title>À moi</title><season>7</season><episode>1</episode></episodedetails>"
open(n, "w").write(MOI); file(ch, ARR + "trident/series/Deja"); passage()
verif("NFO existant intact, sa fiche est créée, une analyse", open(n).read() == MOI and [f["title"] for f in M.fiches.values()] == ["À moi"] and len(M.scans) == 1)
os.unlink(n); os.symlink("/mnt/debrid/absent.nfo", n)
verif("NFO = lien cassé : compté comme présent", KB.nfo_chemin(SMB + "trident/series/Deja/Season 07/Deja - S07E01.mkv") is None and os.path.islink(n))
try: KB.ecrire_nfo(n[:-4] + ".mkv", n, "x"); refus = False
except FileExistsError: refus = True
verif("création exclusive : jamais d'écrasement, même en course", refus and os.path.islink(n))
verif("hors des racines : refusé", KB.nfo_chemin(SMB + "media/movies/F/F.mkv") is None and KB.nfo_chemin(SMB + "trident/series/../../x/F.mkv") is None)

print("4. échecs")
neuf(); ch = serie("trident/series/", "Echec", [(7, 1), (7, 2)]); file(ch, ARR + "trident/series/Echec")
vrai = os.chown
def chown(p, u, g):
    if p.endswith("S07E01.nfo"): raise OSError(30, "Read-only file system")
    return vrai(p, u, g)
KB.os.chown = chown; code, o, e = passage(); KB.os.chown = vrai
verif("échec d'écriture : code 0, dit sur la sortie d'erreur", code == 0 and "Read-only file system" in e, (code, e))
verif("échec : aucun NFO incomplet laissé, l'autre fichier est traité", [os.path.basename(x) for x in nfos()] == ["Echec - S07E02.nfo"] and len(M.fiches) == 1)
verif("échec : rien ne revient dans la file, deux analyses au plus", not en_file() and len(M.scans) == 2)
neuf(); ch = serie("trident/series/", "Muet", [(7, 1)]); file(ch, ARR + "trident/series/Muet"); M.sonarr_mort = True; code, o, e = passage()
verif("Sonarr muet : code 0, file vidée, une seule analyse", code == 0 and not en_file() and len(M.scans) == 1 and "503" in e, (code, e))

print("5. pas de boucle")
neuf(); ch = serie("trident/series/", "Boucle", [(7, 1)]); M.scan = lambda d: M.scans.append(d)       # Kodi qui ne crée jamais la fiche
for _ in range(4):
    file(ch, ARR + "trident/series/Boucle"); passage()
verif("fiche jamais créée malgré le NFO : 1 NFO, 2 analyses puis 1 par demande, file vide", len(nfos()) == 1 and len(M.scans) == 5 and not en_file(), M.scans)
del M.scan
neuf(); ch = serie("trident/series/", "Lot", [(7, i) for i in range(1, 8)]); file(ch, ARR + "trident/series/Lot"); KB.NFO_MAX = 3; compte = []
while en_file() and len(compte) < 10:
    passage(); compte.append(len(nfos()))
verif("plafond par passage : 3, 6, 7 puis plus rien en file", compte == [3, 6, 7] and len(M.fiches) == 7, compte)
KB.NFO_MAX = 100
neuf(); ch = serie("trident/series/", "Lecture", [(7, 1)]); file(ch, ARR + "trident/series/Lecture"); M.lecture_apres_scan = True; passage()
verif("lecture démarrée pendant l'analyse : aucun NFO, pas de seconde analyse, fichier gardé en file", not nfos() and len(M.scans) == 1 and en_file())
passage(); verif("lecture en cours : rien n'est tenté", len(M.scans) == 1 and en_file())
M.lecture = M.lecture_apres_scan = False; passage(); verif("après la lecture : NFO et fiche", len(nfos()) == 1 and len(M.fiches) == 1 and not en_file())

print("6. état vu reporté sur le fichier de remplacement")
neuf(); ch = serie("trident/series/", "Vu", [(7, 1)]); vieux = SMB + "trident/series/Vu/Season 07/ancien.mkv"
M.fiches[vieux] = {"episodeid": 900, "file": vieux, "season": 7, "episode": 1, "title": "a", "playcount": 2, "resume": {"position": 33, "total": 99}, "dateadded": "2026-01-01 00:00:00", "lastplayed": "2026-02-02 00:00:00"}
file(ch, ARR + "trident/series/Vu"); passage(); f = list(M.fiches.values())
verif("vu et reprise suivent grâce au NFO", len(f) == 1 and f[0]["playcount"] == 2 and f[0]["resume"]["position"] == 33, f)

print("7. titre français (Ombi)")
def ombi(titre="Le vagabond", date="2010-01-21T00:00:00Z"):         # saison 0, puis 2 épisodes en saison 1 (n° 1, 2) et la suite numérotée en absolu
    e = lambda n, t, d="2009-01-01T00:00:00Z": {"episodeNumber": n, "title": t, "airDate": d}
    return [{"seasonNumber": 2, "episodes": [e(3, titre, date)]}, {"seasonNumber": 0, "episodes": [e(1, "Bonus")]}, {"seasonNumber": 1, "episodes": [e(2, "b"), e(1, "a")]}]
def essai_fr(o, absolu=3, pause=0, numeros=((7, 1),)):
    neuf(); ch = serie("trident/series/", "Fr", list(numeros)); M.ombi, M.ombi_pause = o, pause
    for i, x in enumerate(M.episodes[1]): x["absoluteEpisodeNumber"] = absolu + i if absolu else None
    file(ch, ARR + "trident/series/Fr"); code, o, e = passage(); return code, [ET.parse(n).getroot().findtext("title") for n in nfos()], o + e
verif("rang absolu et date concordants : titre français dans le NFO et la fiche", essai_fr(ombi())[:2] == (0, ["Le vagabond"]) and [f["title"] for f in M.fiches.values()] == ["Le vagabond"])
verif("résumé et identifiant de Sonarr gardés", "Résumé é" in open(nfos()[0]).read() and "1001" in open(nfos()[0]).read())
verif("date différente : titre anglais", essai_fr(ombi(date="2011-05-05T00:00:00Z"))[1] == ["Titre <1> & fin"])
verif("pas de numéro absolu, ou hors liste : titre anglais", essai_fr(ombi(), None)[1] == essai_fr(ombi(), 99)[1] == ["Titre <1> & fin"])
verif("titre générique, vide ou non latin : titre anglais", all(essai_fr(ombi(t))[1] == ["Titre <1> & fin"] for t in ("Épisode 3", "Episode 3", "", "ナルト")))
code, t, o = essai_fr(None, numeros=((7, 1), (7, 2)))
verif("Ombi en panne : titres anglais, code 0, UN seul essai, deux analyses", (code, len(t), len(M.ombi_appels), len(M.scans)) == (0, 2, 1, 2) and "titres français indisponibles" in o, (code, t, o, M.ombi_appels))
KB.OMBI_DELAI = 0.3; t0 = time.time(); code, t, o = essai_fr(ombi(), pause=1.5); KB.OMBI_DELAI = 8
verif("Ombi trop lent : abandon au délai, titre anglais", code == 0 and t == ["Titre <1> & fin"] and time.time() - t0 < 1.4, (code, t, time.time() - t0))
essai_fr(ombi(), numeros=((7, 1), (7, 2), (7, 3)))
verif("une série : un jeton et une lecture d'Ombi pour tous ses fichiers", len(M.ombi_appels) == 2, M.ombi_appels)

print("8. rattrapage (kodi-rattrapage-20261228 : jamais abandonné tant que le fichier est là)")
def cibles():
    """Les liens /mnt/debrid des séries d'essai deviennent lisibles (le débrideur a le fichier)."""
    os.makedirs(T + "/debrid/essai", exist_ok=True)
    for i in range(1, 200): open(T + "/debrid/essai/%d.mkv" % i, "a").close()
def dernier_journal():
    f = sorted(x for x in os.listdir(KR.JOURNAL) if x[0].isdigit())[-1]
    return json.loads(open(KR.JOURNAL + "/" + f).read().splitlines()[-1])
def etat(): return json.load(open(KR.JOURNAL + "/absents.json"))
def fait(quand):
    os.replace(KB.FILES[0], JOURNAL + "/biblio-file.jsonl.fait-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(quand)))
neuf(); ch = serie("trident/series/", "Rat", [(7, i) for i in range(1, 26)])
for quoi in ("lecture", "menus"):                       # audits-20261227 : box occupée : aucune lecture de la bibliothèque Kodi, rien en file
    setattr(M, quoi, True); M.sonarr_appels = []
    code, o, e = passage(KR, ["--rattraper"])
    verif("rattrapage, box occupée (%s) : passage sauté, code 0, rien en file, Sonarr pas lu" % quoi,
          code == 0 and "rattrapage sauté" in o and not en_file() and not M.sonarr_appels, (code, o))
    setattr(M, quoi, False)
hote = os.environ["KODI_RPC_HOTE"]; os.environ["KODI_RPC_HOTE"] = "127.0.0.1:1"; M.sonarr_appels = []   # audits-20261227 (reprise) : box injoignable
code, o, e = passage(KR, ["--rattraper"]); os.environ["KODI_RPC_HOTE"] = hote
verif("rattrapage, box injoignable : échec visible (code 1, message), rien en file, Sonarr pas lu",
      code == 1 and "injoignable" in e and "sauté" not in o and not en_file() and not M.sonarr_appels, (code, o, e))
RAT = ["--rattraper", "--heures", "9999"]             # l'horloge avance de plusieurs jours : fenêtre assez large
T0 = time.time(); HORLOGE[0] = T0
code, o, e = passage(KR, RAT)
verif("fichiers introuvables sur la station (liens cassés) : rien en file, code 3, dit par titre",
      code == 3 and not en_file() and "25 fichier(s) introuvable(s)" in o and "25 fichiers introuvables sur la station" in o, (code, o))
cibles(); HORLOGE[0] = T0 + 60
code, o, e = passage(KR, RAT)
verif("fichiers présents, jamais essayés (même si vus introuvables avant) : remis en file, code 0", code == 0 and "25 ajout(s)" in o and en_file(), (code, o))
verif("(b) rapport regroupé : UNE ligne, titre propre, « 1 série entière absente (25 épisodes) »",
      o.count("  manque :") == 1 and "1 série entière absente (25 épisodes)" in o and "manque : Rat & Cie : série entière (25 épisodes)" in o, o)
der = dernier_journal()
verif("(b) journal : titre d'un fichier = série + SxxEyy (sans le nom répété), groupe entier, résumé",
      der["manquants"][0]["titre"] == "Rat & Cie S07E01" and der["groupes"][0]["entier"] and der["groupes"][0]["total"] == 25
      and der["resume"] == "1 série entière absente (25 épisodes)" and der["remis"] == 25, (der["manquants"][0]["titre"], der.get("groupes")))
verif("état : premier vu absent au 1er passage, un essai", all(x["essais"] == 1 and x["premier"] == int(T0) for x in etat().values()) and len(etat()) == 25, list(etat().values())[:1])
fait(T0 + 100)
suite = [(T0 + 60 + 1800, False, "30 min après : pas encore (délai 1 h)"), (T0 + 60 + 3600, True, "1 h après : 2e essai"),
         (T0 + 60 + 3600 + 3600, False, "1 h après le 2e : pas encore (délai 6 h)"), (T0 + 60 + 3600 + 6 * 3600, True, "6 h après le 2e : 3e essai"),
         (T0 + 60 + 7 * 3600 + 12 * 3600, False, "12 h après le 3e : pas encore (délai 24 h)"), (T0 + 60 + 7 * 3600 + 24 * 3600 - 600, True, "24 h après le 3e (à 10 min près) : 4e essai"),
         (T0 + 60 + 7 * 3600 + 48 * 3600, True, "le lendemain : 5e essai (tous les jours, jamais abandonné)")]
for quand, attendu, nom in suite:
    HORLOGE[0] = quand; code, o, e = passage(KR, RAT)
    verif("(a) " + nom, code == 3 and en_file() == attendu and ("25 ajout(s)" in o) == attendu and "DÉJÀ analysé" in o, (code, o))
    if en_file(): fait(quand + 120)
verif("(a) analysés 4 fois et plus : toujours suivis (5 essais), dits « absent depuis 2 jours »",
      all(x["essais"] == 5 for x in etat().values()) and "absente depuis 2 jours" in o and dernier_journal()["deja"] == 25, (list(etat().values())[:1], o))
verif("délai croissant : tolérance de 15 min, pas plus", KR.du({"essais": 4, "dernier": 0}, 24 * 3600 - 900) and not KR.du({"essais": 4, "dernier": 0}, 24 * 3600 - 901)
      and KR.du({"essais": 0, "dernier": 10 ** 10}, 0) and not KR.du({"essais": 1, "dernier": 0}, 2699))
n = len(NTFY); code, o, e = passage(KR, ["--verifier"])
verif("observation : code 3, rien en file, notification regroupée « 1 série entière absente … déjà analysé(s) »",
      code == 3 and not en_file() and len(NTFY) == n + 1 and "1 série entière absente (25 épisodes)" in NTFY[-1][1] and "25 déjà analysé(s)" in NTFY[-1][1]
      and "• Rat & Cie : série entière (25 épisodes), absente depuis 2 jours" in NTFY[-1][1], NTFY[-1:])
HORLOGE[0] += 3 * 86400; code, o, e = passage(KR, RAT); passage()
code, o, e = passage(KR, RAT)
verif("bout en bout : la file remise est réparée, plus aucun absent, état vidé, code 0", code == 0 and "; 0 absents" in o and len(M.fiches) == 25 and etat() == {}, (code, o, etat()))

print("8b. regroupement (films, séries incomplètes)")
G = KR.regrouper([{"genre": "movie", "dossier": "/data/library/movies/F (2020)", "nom": "F (2020)", "sur_disque": True, "premier": 0},
                  {"genre": "tv", "dossier": "/data/library/tv/S", "nom": "S (2001)", "sur_disque": True, "premier": 0},
                  {"genre": "tv", "dossier": "/data/library/tv/S", "nom": "S (2001)", "sur_disque": False, "premier": 86400}],
                 {("movie", "/data/library/movies/F (2020)"): 1, ("tv", "/data/library/tv/S"): 10}, 86400 * 4)
verif("résumé : séries incomplètes et films comptés à part", KR.resume(G) == "1 série incomplète (2 épisodes absents) ; 1 film absent", KR.resume(G))
verif("phrases : « 2 épisodes sur 10 », introuvable, « film … absent depuis 4 jours »",
      [KR.phrase(x) for x in G] == ["S (2001) : 2 épisodes sur 10, absent depuis 4 jours, 1 fichier introuvable sur la station", "film F (2020), absent depuis 4 jours"],
      [KR.phrase(x) for x in G])
verif("titre propre : année ajoutée une seule fois", KR.nom_propre("The Mysterious Cities of Gold", 1982) == "The Mysterious Cities of Gold (1982)"
      and KR.nom_propre("Lost (2004)", 2004) == "Lost (2004)" and KR.code_episode("Season 02/X (1983) - S02E01 - 040 - Back.mkv") == "S02E01")

print("8c. passage --auto (minuterie horaire)")
neuf(); ch = serie("trident/series/", "Auto", [(7, 1), (7, 2)]); cibles()
for x in M.fichiers[1]: x["dateAdded"] = "2026-01-01T00:00:00Z"
J1 = time.mktime(time.strptime("2026-12-20 05:10:00", "%Y-%m-%d %H:%M:%S"))
def auto(quand, mort=False):
    HORLOGE[0] = quand; M.sonarr_appels = []; h = os.environ["KODI_RPC_HOTE"]
    if mort: os.environ["KODI_RPC_HOTE"] = "127.0.0.1:1"
    try: return passage(KR, ["--auto"])
    finally: os.environ["KODI_RPC_HOTE"] = h
code, o, e = auto(J1, mort=True)
verif("avant 06:00, rien de suivi : rien lu (box morte sans échec), code 0", code == 0 and "aucun absent à relancer" in o and not M.sonarr_appels, (code, o, e))
code, o, e = auto(J1 + 3600)
verif("premier passage après 06:00 : relevé complet, absents anciens remis en file (tous : code 0)", code == 0 and "2 fichiers Arr en tout" in o and "2 ajout(s)" in o and en_file()
      and dernier_journal()["complet"], (code, o))
fait(J1 + 3700)
code, o, e = auto(J1 + 2 * 3600 - 300)
verif("1 h après (à 5 min près) : passage LÉGER, Sonarr pas lu, absents relus et remis en file", code == 3 and "passage léger" in o and "2 remis en file" in o
      and not M.sonarr_appels and en_file() and dernier_journal()["leger"], (code, o, M.sonarr_appels))
fait(J1 + 2 * 3600)
code, o, e = auto(J1 + 3 * 3600, mort=True)
verif("rien de dû : box et Arr non lus (box morte sans échec), code 3 (absents suivis)", code == 3 and "aucun absent à relancer" in o and not M.sonarr_appels, (code, o, e))
passage(KB, ["--appliquer"]) if en_file() else None
M.tmdb = {(7, 1), (7, 2)}; M.scan(SMB + "trident/series/Auto/")      # Kodi a enfin créé les fiches (par ailleurs)
code, o, e = auto(J1 + 8 * 3600)
verif("passage léger : fiches revenues -> sorties du suivi, rien en file, code 0", code == 0 and "2 revenu(s)" in o and etat() == {} and not en_file(), (code, o, etat()))
code, o, e = auto(J1 + 9 * 3600, mort=True)
verif("plus rien de suivi : rien lu, code 0", code == 0 and "aucun absent" in o, (code, o))
M.fiches.clear(); M.tmdb = set()
code, o, e = auto(J1 + 25 * 3600)
verif("lendemain après 06:00 : nouveau relevé complet", "fichiers Arr en tout" in o and dernier_journal()["complet"], (code, o))

print("8d. contrôle de la nuit : « absent depuis plus de 3 jours », sans sonnerie")
CN = charger("cn_essai", S + "/controle-nuit.py")
def notes(quand):
    CN.R.clear(); CN.rattrapage_kodi(KR.JOURNAL, quand); return {r["nom"]: r for r in CN.R}
r = notes(J1 + 25 * 3600 + 60)
verif("2 jours : rattrapage « à voir » regroupé, pas encore de signal", not r["Rattrapage Kodi (06:10)"]["ok"] and "1 série entière absente (2 épisodes) (Auto & Cie)" in r["Rattrapage Kodi (06:10)"]["detail"]
      and r["Titres absents de Kodi depuis plus de 3 jours"]["ok"], r)
code, o, e = auto(J1 + 3 * 86400 + 3600)
verif("rattrapage : « absente depuis 3 jours »", "absente depuis 3 jours" in o, o)
passage(KR, ["--auto"]); HORLOGE[0] += 3600; code, o, e = passage(KR, ["--auto"])        # passages légers : le contrôle les ignore
r = notes(J1 + 3 * 86400 + 4 * 3600)
x = r["Titres absents de Kodi depuis plus de 3 jours"]
verif("3 jours : signalé (grave, groupe Bibliothèque), titre, nombre de jours", not x["ok"] and x["grave"] and x["groupe"] == "Bibliothèque"
      and "Auto & Cie (série entière, 2 épisodes), absent depuis 3 jours" in x["detail"], x)
msg = "• %s : %s" % (x["nom"], x["detail"])
verif("politique : jamais urgent (pas de sonnerie), et une vraie panne reste urgente", lc.controles_urgents(msg) == [] and lc.controles_urgents(msg + "\n• Ombi 3579 : HTTP injoignable") == ["Ombi 3579"])
open(KR.JOURNAL + "/20261201.json", "w").write(json.dumps({"date": "2026-12-01 06:10:00", "heures": 24.0, "imports": 3, "manquants": [{"titre": "Ancien"}], "mode": "--verifier"}) + "\n")
for f in os.listdir(KR.JOURNAL):
    if f[0].isdigit() and f != "20261201.json": os.remove(KR.JOURNAL + "/" + f)
r = notes(time.mktime(time.strptime("2026-12-01 08:00:00", "%Y-%m-%d %H:%M:%S")))
verif("ancien format de journal (sans « groupes ») : lu comme avant, pas de signal", "Ancien" in r["Rattrapage Kodi (06:10)"]["detail"] and r["Titres absents de Kodi depuis plus de 3 jours"]["ok"], r)

print("9. dossier neuf que Kodi croit inexistant (tele-complete-20261227)")
for racine in RACINES:
    neuf(); M.tmdb = {(1, 1), (1, 2)}; ch = serie(racine, "Cites", [(1, 1), (1, 2)]); M.cache = {SMB + racine + "Cites/"}; file(ch, ARRS[racine] + "Cites"); code, o, e = passage()
    verif(racine + " : parent relu une fois, UNE analyse, toutes les fiches créées, aucun NFO inutile",
          code == 0 and len(M.fiches) == 2 and M.relus == [SMB + racine] and len(M.scans) == 1 and not nfos(), (code, o, e, M.scans, M.relus))
neuf(); ch = serie("media/tv/", "Cites", [(4, 1), (4, 2)]); M.cache = {SMB + "media/tv/Cites/"}; file(ch, ARR + "library/tv/Cites"); passage()
verif("dossier neuf ET numéros inconnus : NFO puis fiches", len(M.fiches) == 2 and len(nfos()) == 2 and len(M.scans) == 2, (M.scans, nfos()))
neuf(); ch = serie("media/tv/", "Cites", [(1, 1)]); M.tmdb = {(1, 1)}; M.cache = {SMB + "media/tv/Cites/"}; M.parent_vide = True; file(ch, ARR + "library/tv/Cites"); code, o, e = passage()
verif("dossier toujours invisible : dit sur la sortie d'erreur, pas de boucle", code == 0 and "invisible pour Kodi" in e and len(M.relus) == 1 and not en_file(), (code, o, e, M.scans))
neuf(); M.tmdb = {(1, 1), (1, 2)}; ch = serie("media/tv/", "Vue", [(1, 1)]); file(ch, ARR + "library/tv/Vue"); passage(); M.relus.clear()
v = RACINES["media/tv/"] + "Vue/Season 01/Vue - S01E02.mkv"; open(v, "w").close(); file([ARR + "library/tv/Vue/Season 01/Vue - S01E02.mkv"], ARR + "library/tv/Vue"); passage()
verif("dossier qui a déjà une fiche : parent pas relu", not M.relus and len(M.scans) == 2 and len(M.fiches) == 2)

print("10. titres français par numéro commun (tele-complete-20261227)")
def saisons(dates, decal=0): return [{"seasonNumber": 1, "episodes": [{"episodeNumber": i + 1 + decal, "title": "Le titre %d" % (i + 1), "airDate": d} for i, d in enumerate(dates)]}]
def essai_num(o, n=4):
    neuf(); ch = serie("media/tv/", "Num", [(1, i) for i in range(1, n + 1)]); M.ombi = o; file(ch, ARR + "library/tv/Num"); passage()
    return [ET.parse(x).getroot().findtext("title") for x in nfos()]
B, A = "2010-01-21T00:00:00Z", "1982-06-29T00:00:00Z"
verif("mêmes numéros, moitié des dates égales : titres français partout", essai_num(saisons([A, A, B, B])) == ["Le titre %d" % i for i in (1, 2, 3, 4)])
verif("mêmes numéros, dates presque toutes différentes : titres de Sonarr", essai_num(saisons([A, A, A, B]))[0].startswith("Titre"))
verif("numéros différents : titres de Sonarr", essai_num(saisons([B, B, B, B], 1))[0].startswith("Titre"))

print("11. relevé complet (tele-complete-20261227)")
neuf(); ch = serie("trident/series/", "Vieux", [(7, 1), (7, 2)])
for x in M.fichiers[1]: x["dateAdded"] = "2026-01-01T00:00:00Z"
code, o, e = passage(KR, ["--verifier", "--heures", "24"]); verif("fenêtre de 24 h demandée : un absent ancien n'est pas vu (comportement d'avant)", code == 0 and "; 0 absents" in o, (code, o))
code, o, e = passage(KR, ["--verifier"]); verif("sans --heures : les absents anciens sont vus et notifiés", code == 3 and "dont 2 depuis plus de 24 h" in o and len(NTFY) == 1, (code, o, NTFY))
code, o, e = passage(KR, ["--verifier"]); verif("mêmes absents le lendemain : code 3, pas de seconde notification", code == 3 and len(NTFY) == 1, (code, o, NTFY))
der = dernier_journal()
verif("journal : relevé marqué « complet », heures reste un nombre (lu par controle-nuit.py)", der["complet"] is True and der["heures"] == 0 and der["anciens"] == 2, der)
M.fichiers[1][0]["path"] += ".autre"; code, o, e = passage(KR, ["--verifier"]); verif("liste changée : nouvelle notification", code == 3 and len(NTFY) == 2, (code, o, NTFY))
code, o, e = passage(KR, ["--rattraper"]); verif("--rattraper sans --heures : toujours 24 h", code == 0 and not en_file() and "en 24 h" in o, (code, o))

print("12. nfo-titres-fr.py (tele-complete-20261227)")
NT = charger("nt_essai", S + "/nfo-titres-fr.py"); NT.KB = KB
neuf(); ch = serie("media/tv/", "Tit", [(1, 1), (1, 2)]); M.series[0]["tvdbId"] = 78783; M.ombi = None; file(ch, ARR + "library/tv/Tit"); passage(); n = nfos()
moi = n[1]; j = open(JOURNAL + "/nfo-crees.journal").read().splitlines(); open(JOURNAL + "/nfo-crees.journal", "w").write(j[0] + "\n")     # le 2e n'est plus « à nous »
avant = [open(x).read() for x in n]; M.ombi = saisons([B, B])
def outil(*a):
    KB._OMBI.update(jeton=None, muet=False); o = io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o): c = NT.main(list(a))
    return c, o.getvalue()
c, o = outil("--simuler", "78783"); verif("simulation : 1 titre annoncé, rien écrit", c == 0 and "1 titre(s)" in o and [open(x).read() for x in n] == avant, o)
c, o = outil("--appliquer", "78783"); verif("appliqué : seule la balise title de NOTRE NFO change", open(n[0]).read() == avant[0].replace("Titre &lt;1&gt; &amp; fin", "Le titre 1") != avant[0] and open(moi).read() == avant[1], o)
c, o = outil("--retour", o.rsplit("--retour ", 1)[1].strip()); verif("retour : contenu d'avant", [open(x).read() for x in n] == avant, o)
verif("rien envoyé à la télé", len(M.scans) == 2, M.scans)

srv.shutdown(); shutil.rmtree(T, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
