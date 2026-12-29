#!/usr/bin/env python3
"""bazarr-prioritaires-test.py (audits-20261227, I5.7) : essai HERMÉTIQUE de scripts/bazarr-prioritaires.py (sous-titres FR des séries en cours).

Faux Sonarr et faux Bazarr HTTP sur 127.0.0.1 (port libre), dossier d'état temporaire, horloge et pauses simulées, ntfy capturé (rien envoyé),
box « absente » ou ancres Kodi fournies directement : aucun vrai service, aucun réseau hors de la boucle locale. Le script est LU, jamais modifié.
Couvre : choix des titres prioritaires (3 épisodes suivants après l'ancre, puis le reste de la saison en cours ; série en diffusion sans ancre ;
épisodes avec FR déjà là, intégré compris, jamais recherchés ; série absente de Bazarr ignorée), plafond de recherches (--n), silence de 24 h,
simulation sans recherche ni écriture, repli box injoignable (ancres mémorisées + historique Sonarr), notification seulement pour un « suivant » trouvé.
Usage : python3 -I bazarr-prioritaires-test.py (sous unshare -n : lo seule)."""
import importlib.util, json, os, re, shutil, socket, sys, tempfile, threading, urllib.parse
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
D = tempfile.mkdtemp(prefix="bazarr-prio-essai-")
OK, KO = [0], []


def verifier(nom, cond, detail=""):
    OK[0] += 1
    print(("  ok    " if cond else "  ÉCHEC ") + nom + ("" if cond else " : " + str(detail)[:300]), flush=True)
    if not cond:
        KO.append(nom)


# ------------------------------------------------------------------ faux Sonarr / Bazarr
FR_EXT = {"code2": "fr", "forced": False, "path": "/x.fr.srt"}
FR_INT = {"code2": "fr", "forced": False, "path": None}
FR_FORCE = {"code2": "fr", "forced": True, "path": "/x.fr.forced.srt"}
AUJ = date.today()
SONARR_SERIES = [{"id": 1, "title": "Serie A", "tvdbId": 1001, "alternateTitles": []},
                 {"id": 2, "title": "Serie B", "tvdbId": 1002, "alternateTitles": []},
                 {"id": 3, "title": "Serie C", "tvdbId": 1003, "alternateTitles": []}]      # C : absente de Bazarr


def ep(sid, eid, s, e, subs=(), path=True):
    return {"sonarrSeriesId": sid, "sonarrEpisodeId": eid, "season": s, "episode": e, "path": "/data/s/%d/%d.mkv" % (sid, eid) if path else None,
            "subtitles": list(subs)}


EPISODES = {1: [ep(1, 101, 1, 1), ep(1, 102, 1, 2), ep(1, 103, 1, 3, [FR_EXT]), ep(1, 104, 1, 4), ep(1, 105, 1, 5, [FR_FORCE]),
                ep(1, 106, 1, 6), ep(1, 107, 1, 7, [FR_INT]), ep(1, 108, 1, 8, path=False), ep(1, 110, 2, 1), ep(1, 100, 0, 1)],
            2: [ep(2, 201, 3, 4, [FR_EXT]), ep(2, 202, 3, 5), ep(2, 203, 3, 6)]}
ETAT_SRV = {"patch": [], "trouvables": set(), "requetes": []}


class Faux(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def rep(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)
        ETAT_SRV["requetes"].append(("GET", u.path))
        if u.path.startswith("/api/v3/"):
            if self.headers.get("X-Api-Key") != "cle-sonarr":
                return self.send_error(401)
            if u.path == "/api/v3/series":
                return self.rep(SONARR_SERIES)
            if u.path == "/api/v3/calendar":      # B : épisode S03E05 sorti il y a 3 jours, fichier présent, série suivie en diffusion
                return self.rep([{"seriesId": 2, "seasonNumber": 3, "episodeNumber": 5, "hasFile": True,
                                  "series": {"monitored": True, "status": "continuing"}, "airDate": str(AUJ - timedelta(days=3))}])
            if u.path == "/api/v3/history":
                return self.rep({"records": [{"date": "2099-01-01T00:00:00", "eventType": "downloadFolderImported", "seriesId": 2}]})
            return self.send_error(404)
        if self.headers.get("X-API-KEY") != "cle-bazarr":
            return self.send_error(401)
        if u.path == "/api/series":
            return self.rep({"data": [{"sonarrSeriesId": 1}, {"sonarrSeriesId": 2}]})
        if u.path == "/api/episodes":
            if "seriesid[]" in q:
                return self.rep({"data": EPISODES.get(int(q["seriesid[]"][0]), [])})
            eid = int(q["episodeid[]"][0])
            e = dict(next(x for v in EPISODES.values() for x in v if x["sonarrEpisodeId"] == eid))
            if eid in ETAT_SRV["trouvables"] and any(p == eid for p in ETAT_SRV["patch"]):
                e["subtitles"] = e["subtitles"] + [FR_EXT]
            return self.rep({"data": [e]})
        return self.send_error(404)

    def do_PATCH(self):
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path != "/api/episodes/subtitles" or self.headers.get("X-API-KEY") != "cle-bazarr":
            return self.send_error(404)
        ETAT_SRV["patch"].append(int(q["episodeid"][0]))
        ETAT_SRV["params"] = {k: v[0] for k, v in q.items()}
        self.send_response(204)
        self.end_headers()


s = socket.socket()
s.bind(("127.0.0.1", 0))
PORT = s.getsockname()[1]
s.close()
srv = ThreadingHTTPServer(("127.0.0.1", PORT), Faux)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()

# ------------------------------------------------------------------ module chargé, dépendances remplacées
sys.path.insert(0, SCRIPTS)
import lib_commun as lc  # noqa: E402

CLES = {"BAZARR_API_KEY": "cle-bazarr", "SONARR_API_KEY": "cle-sonarr"}
lc.env = lambda nom, defaut="", fichiers=None: CLES.get(nom, defaut)
NOTIFS = []
lc.ntfy = lambda titre, message, **k: NOTIFS.append((titre, message, k.get("categorie"))) or True
BOX = {"absente": False}
lc.box_absente = lambda: BOX["absente"]
sp = importlib.util.spec_from_file_location("bazarr_prio", os.path.join(SCRIPTS, "bazarr-prioritaires.py"))
M = importlib.util.module_from_spec(sp)
sp.loader.exec_module(M)
M.BAZARR, M.SONARR = "http://127.0.0.1:%d" % PORT, "http://127.0.0.1:%d/api/v3" % PORT
M.DOSSIER = D + "/etat"
M.ETAT = M.DOSSIER + "/etat.json"
M.JOURNAL = M.DOSSIER + "/prio.log"
M.ARRIVEES = D + "/arrivees/etat.json"   # contre-lecture-st-20261229 : jamais le vrai état de bazarr-arrivees (absent ici : aucun épisode écarté)


class Horloge:
    """time simulé : sleep avance l'horloge (attente de 60 s du .fr.srt et pauses de 20 s sans attendre vraiment)."""
    def __init__(self):
        import time as t
        self._t, self.t = t, t.time()
        self.dormi = 0.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s
        self.dormi += s

    def strftime(self, *a):
        return self._t.strftime(*a)


ANCRES = {"kodi": {"1001": (1, 2, "Serie A")}}
M.vus_kodi_reel = M.vus_kodi


def remettre(kodi=True):
    shutil.rmtree(M.DOSSIER, ignore_errors=True)
    ETAT_SRV.update(patch=[], requetes=[], trouvables=set())
    NOTIFS.clear()
    M.time = Horloge()
    M.vus_kodi = (lambda: dict(ANCRES["kodi"])) if kodi else M.vus_kodi_reel


def codes(liste, role=None):
    return [(x["serie"], x["code"]) for x in liste if role is None or x["role"] == role]


# ------------------------------------------------------------------ 1. plan : choix des titres prioritaires
remettre()
source, series, liste = M.plan(M.charger(), "cle-bazarr", "cle-sonarr")
verifier("source : historique Kodi", source == "kodi", source)
verifier("après l'ancre S01E02 : suivants E04 puis S03E05 de la série en diffusion (E03 a déjà un FR externe)",
         codes(liste, "suivant") == [("Serie A", "S01E04"), ("Serie A", "S01E05"), ("Serie B", "S03E05")], codes(liste))
verifier("suivants avant le reste de la saison en cours : E06 et S03E06 en « reste » ; E07 (FR intégré) jamais cherché, E08 sans fichier écarté",
         codes(liste, "reste") == [("Serie A", "S01E06"), ("Serie B", "S03E06")] and [x["role"] for x in liste] == ["suivant"] * 3 + ["reste"] * 2,
         codes(liste))
verifier("sous-titre FR forcé seul : épisode quand même cherché (S01E05)", ("Serie A", "S01E05") in codes(liste))
verifier("saison suivante (S02E01) et spéciaux (S00) hors du passage", not any(c in ("S02E01", "S00E01") for _, c in codes(liste)), codes(liste))
verifier("série en cours absente de Bazarr (Serie C) : ignorée", all(x["serie"] != "Serie C" for x in liste))
verifier("série en diffusion sans ancre : l'épisode récent (S03E05) en suivant, S03E04 (FR) écarté",
         [c for s_, c in codes(liste) if s_ == "Serie B"] == ["S03E05", "S03E06"], codes(liste))
verifier("lecture seule pendant le plan : aucune recherche lancée", ETAT_SRV["patch"] == [])

# ------------------------------------------------------------------ 2. simulation
remettre()
M.passage(True, 30)
verifier("--simuler : aucune recherche Bazarr, aucun état écrit, aucune notification",
         ETAT_SRV["patch"] == [] and not os.path.exists(M.ETAT) and NOTIFS == [], (ETAT_SRV["patch"], os.path.exists(M.ETAT)))
# st-suite-20261228 : la simulation parle sur la sortie standard, jamais dans le journal de production (prio.log)
verifier("--simuler : prio.log non écrit (ni créé, ni dossier d'état)", not os.path.exists(M.JOURNAL) and not os.path.exists(M.DOSSIER),
         os.path.exists(M.DOSSIER) and os.listdir(M.DOSSIER))
os.makedirs(M.DOSSIER, mode=0o700); open(M.JOURNAL, "w").write("TEMOIN\n")
import io, contextlib
sortie_sim = io.StringIO()
with contextlib.redirect_stdout(sortie_sim):
    M.passage(True, 30)
verifier("--simuler : « [simulation] » et « chercherait » sur la sortie standard, prio.log existant intact",
         "[simulation]" in sortie_sim.getvalue() and "chercherait " in sortie_sim.getvalue() and open(M.JOURNAL).read() == "TEMOIN\n", sortie_sim.getvalue()[:400])

# ------------------------------------------------------------------ 3. plafond, ordre, état, notification
remettre()
ETAT_SRV["trouvables"] = {104}
M.passage(False, 2)
verifier("après une simulation, le vrai passage écrit de nouveau prio.log, sans « [simulation] »",
         os.path.exists(M.JOURNAL) and "a chercher" in open(M.JOURNAL, encoding="utf-8").read() and "[simulation]" not in open(M.JOURNAL, encoding="utf-8").read())
e = json.load(open(M.ETAT))
verifier("plafond --n 2 : deux recherches seulement, les deux premiers suivants dans l'ordre", ETAT_SRV["patch"] == [104, 105], ETAT_SRV["patch"])
verifier("recherche en français, non forcée, non malentendant", ETAT_SRV.get("params", {}).get("language") == "fr"
         and ETAT_SRV["params"].get("forced") == "False" and ETAT_SRV["params"].get("hi") == "False", ETAT_SRV.get("params"))
verifier("état : 104 trouvé, 105 rien, 3 restants pour un prochain passage",
         e["ep"]["104"]["res"] == "trouve" and e["ep"]["105"]["res"] == "rien" and e["resume"]["restants"] == 3, e.get("resume"))
verifier("pauses respectées (20 s entre deux recherches, attente du .fr.srt bornée à 60 s), horloge simulée", 60 <= M.time.dormi <= 120, M.time.dormi)
verifier("notification unique, seulement pour le « suivant » trouvé", len(NOTIFS) == 1 and "S01E04" in NOTIFS[0][1] and "S01E05" not in NOTIFS[0][1]
         and NOTIFS[0][2] == "soustitres", NOTIFS)
verifier("état en 0700, aucun .tmp laissé", (os.stat(M.DOSSIER).st_mode & 0o777) == 0o700 and not [n for n in os.listdir(M.DOSSIER) if n.endswith(".tmp")],
         (oct(os.stat(M.DOSSIER).st_mode & 0o777), os.listdir(M.DOSSIER)))

# ------------------------------------------------------------------ 4. silence de 24 h
ETAT_SRV.update(patch=[])
NOTIFS.clear()
M.time.t += 3600
M.passage(False, 30)
verifier("2e passage 1 h après : 104 et 105 non relancés, les trois autres cherchés (suivant d'abord)", ETAT_SRV["patch"] == [202, 106, 203], ETAT_SRV["patch"])
verifier("rien trouvé : aucune notification", NOTIFS == [], NOTIFS)
ETAT_SRV.update(patch=[])
M.time.t += 25 * 3600
cand, ign = M.candidats(M.plan(M.charger(), "cle-bazarr", "cle-sonarr")[2], M.charger())
verifier("25 h plus tard : tout redevient candidat (silence levé)", ign == 0 and len(cand) == 5, (ign, codes(cand)))

# ------------------------------------------------------------------ 5. box injoignable : ancres mémorisées + historique Sonarr
remettre(kodi=False)
BOX["absente"] = True
os.makedirs(M.DOSSIER, mode=0o700)
json.dump({"ep": {}, "ancres": {"1001": [1, 4, "Serie A"]}, "resume": {}}, open(M.ETAT, "w"))
source, series, liste = M.plan(M.charger(), "cle-bazarr", "cle-sonarr")
verifier("box absente : aucune requête à Kodi, repli Sonarr annoncé", source.startswith("sonarr"), source)
verifier("ancre mémorisée S01E04 reprise : suivants E05, E06 (E07 FR intégré)", codes(liste, "suivant")[:2] == [("Serie A", "S01E05"), ("Serie A", "S01E06")],
         codes(liste))
verifier("historique Sonarr : Serie B gardée sans ancre", any(x["serie"] == "Serie B" for x in liste), codes(liste))
BOX["absente"] = False

srv.shutdown()
shutil.rmtree(D, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (OK[0], len(KO)))
sys.exit(1 if KO else 0)
