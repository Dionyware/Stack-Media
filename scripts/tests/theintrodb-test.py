#!/usr/bin/env python3
"""Essais hors ligne du lot G « TheIntroDB, source de secours des repères » (30/12/2026).
Un faux TheIntroDB écoute sur 127.0.0.1 et note chaque demande reçue (URL et en-têtes) : on prouve que rien ne part quand REPERES_TIDB est
absente, vide ou « 0 », que la demande allumée porte exactement tmdb_id (+ season, episode), qu'il n'y en a qu'une par titre en 10 jours,
qu'un 404 ne donne rien, et que TheIntroDB ne passe jamais devant les chapitres ou l'empreinte. Aucun secret lu, aucune box, aucun réseau.
usage : python3 -I scripts/tests/theintrodb-test.py   (code 0 = tout passe)"""
import atexit, http.server, importlib.util, json, os, shutil, sqlite3, sys, tempfile, threading, types, urllib.parse, urllib.request

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
REP = R + "/scripts/reperes"
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="theintrodb-")
atexit.register(shutil.rmtree, TMP, True)
os.environ.pop("REPERES_TIDB", None)
n = 0


def ok(c, m):
    global n
    n += 1
    print(("ok     " if c else "ÉCHEC  ") + m, flush=True)
    if not c:
        sys.exit(1)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nom] = m
    spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------ faux TheIntroDB local
RECU = []
REPONSES = {}


class Faux(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        RECU.append({"methode": "GET", "chemin": urllib.parse.urlsplit(self.path).path, "q": q,
                     "entetes": {k.lower(): v for k, v in self.headers.items()}})
        code, corps = REPONSES.get(q.get("tmdb_id"), (404, {"error": "not found"}))
        b = json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        RECU.append({"methode": "POST"})
        self.send_response(405)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/v2/media" % srv.server_address[1]
REPONSES["1396"] = (200, {"intro": [{"start_ms": None, "end_ms": 60500}], "recap": [{"start_ms": 0, "end_ms": 2000}],
                          "credits": [{"start_ms": 2700000, "end_ms": None}]})
REPONSES["438631"] = (200, {"credits": [{"start_ms": 8900000, "end_ms": 9300000}]})

L = charger("reperes_lib", REP + "/reperes_lib.py")
L.TIDB_URL = URL

# ------------------------------------------------------------------ 1. interrupteur : éteint par défaut, refus avant tout envoi
for env, m in (({}, "variable absente"), ({"REPERES_TIDB": ""}, "vide"), ({"REPERES_TIDB": "0"}, "« 0 »"), ({"REPERES_TIDB": "oui"}, "« oui »"),
               ({"REPERES_TIDB": "1 "}, "« 1 » avec une espace")):
    try:
        L.tidb_lire({"tmdb_id": 1396}, env=env)
        refuse = False
    except L.TidbRefus:
        refuse = True
    ok(refuse and RECU == [], "interrupteur %s : demande refusée, rien n'est parti" % m)
try:
    L.tidb_lire({"tmdb_id": 1396})
    refuse = False
except L.TidbRefus:
    refuse = True
ok(refuse and RECU == [], "environnement réel de l'essai (REPERES_TIDB retirée) : refusé")
ON = {"REPERES_TIDB": "1"}
for q in ({"tmdb_id": 1396, "nom": "x"}, {"tmdb_id": "1396"}, {"tmdb_id": True}, {"tmdb_id": 1396, "season": 1}, {"chemin": "/srv/media"}, None):
    try:
        L.tidb_lire(q, env=ON)
        refuse = False
    except L.TidbRefus:
        refuse = True
    ok(refuse and RECU == [], "paramètres non permis %r : refusés avant envoi" % (q,))
ok(L.tidb_demande(1396, 1, 1) == {"tmdb_id": 1396, "season": 1, "episode": 1} and L.tidb_demande(438631) == {"tmdb_id": 438631}
   and L.tidb_demande(None) is None and L.tidb_demande(1396, 0, 1) is None and L.tidb_demande(1396, 1, None) is None and L.tidb_demande("5") is None,
   "demande : tmdb_id (+ saison et épisode) ; spécial, sans numéro ou sans identifiant : rien")

# ------------------------------------------------------------------ 2. ce qui part exactement
d = L.tidb_lire({"tmdb_id": 1396, "season": 1, "episode": 1}, env=ON)
ok(len(RECU) == 1 and RECU[0]["methode"] == "GET" and RECU[0]["chemin"] == "/v2/media" and RECU[0]["q"] == {"tmdb_id": "1396", "season": "1", "episode": "1"},
   "allumé : un seul GET, avec tmdb_id, season, episode et rien d'autre")
e = RECU[0]["entetes"]
ok(set(e) <= {"host", "user-agent", "accept", "accept-encoding", "connection"} and e["user-agent"] == "media-stack-reperes"
   and "authorization" not in e and "cookie" not in e, "en-têtes : User-Agent générique et Accept seulement (ni clé, ni cookie) : %s" % sorted(e))
ok(L.tidb_tidy(d) == {"intro": [(0.0, 60.5)], "recap": [], "credits": [(2700.0, None)]}, "tidy : intro, récap trop court écarté, générique sans fin")
RECU.clear()
ok(L.tidb_lire({"tmdb_id": 5}, env=ON) == {} and len(RECU) == 1, "titre jamais noté (404) : rien")
ok(L.tidb_lire({"tmdb_id": 5}, url="http://127.0.0.1:9/v2/media", env=ON) is None, "TheIntroDB injoignable : rien, sans erreur")
ok(all(x["methode"] == "GET" for x in RECU), "aucune contribution (aucun POST)")

# ------------------------------------------------------------------ 3. jamais devant les chapitres ni l'empreinte
sec = L.tidb_reperes(d, 3000, "ep")
ok(sec["intro"]["source"] == "tidb" and sec["intro"]["confiance"] == L.TIDB_CONFIANCE and sec["generique_fin"]["fin"] == 3000,
   "repères de secours, confiance %.2f" % L.TIDB_CONFIANCE)
ok(L.TIDB_CONFIANCE < 0.95 and L.TIDB_CONFIANCE < L.confiance_audio(2, 2, 0.1, 60, "intro"), "confiance plus basse que les chapitres et qu'une empreinte sûre")
res = {"intro": {"debut": 30, "fin": 85, "confiance": 0.95, "source": "chapitres"}, "generique_fin": {"debut": 2650, "fin": 2990, "confiance": 0.8, "source": "audio"}}
ok(L.tidb_completer(res, sec, 0.6) == [] and res["intro"]["source"] == "chapitres" and res["generique_fin"]["source"] == "audio",
   "chapitres et empreinte fiables : TheIntroDB ignoré")
res = {"intro": {"debut": 30, "fin": 85, "confiance": 0.5, "source": "audio"}}
ok(L.tidb_completer(res, sec, 0.6) == ["intro", "generique_fin"] and res["intro"]["source"] == "tidb", "type absent ou sous le seuil : complété")
ok(L.tidb_reperes({"credits": [{"start_ms": 100000}]}, 3000, "ep") == {} and L.tidb_reperes(d, 0, "ep") == {}
   and list(L.tidb_reperes(d, 3000, "film")) == ["generique_fin"], "heure invraisemblable ou durée inconnue : rien ; film : générique seul")

# ------------------------------------------------------------------ 4. dans reperes-calcul : de nuit, une demande par titre en 10 jours
LC_LUS = []
sys.modules["lib_commun"] = types.SimpleNamespace(lire_env=lambda nom: LC_LUS.append(nom) or {}, box_absente=lambda: True,
                                                  kodi_rpc=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("box interdite")))
sys.modules["verrous"] = types.SimpleNamespace(sigterm=lambda: None)
C = charger("reperes_calcul", REP + "/reperes-calcul.py")
C.R.TIDB_URL = URL
C.PUBLIE = os.path.join(TMP, "publie", "reperes.db")
c = sqlite3.connect(":memory:")
C.base(c)
ep = {"chemin": "/srv/media/library/Séries/X/S01E01.mkv", "tmdb": 1396, "saison": 1, "episode": 1, "episodes": "[1]"}
RECU.clear()
C.NUIT["actif"] = True
ok(C.tidb_secours(c, ep, 3000, "ep") == {} and RECU == [], "passe de nuit, interrupteur éteint : aucune demande")
os.environ["REPERES_TIDB"] = "1"
C.NUIT["actif"] = False
ok(C.tidb_secours(c, ep, 3000, "ep") == {} and RECU == [], "interrupteur allumé hors passe de nuit (15 min, à la demande) : aucune demande")
C.NUIT["actif"] = True
r1 = C.tidb_secours(c, ep, 3000, "ep")
r2 = C.tidb_secours(c, ep, 3000, "ep")
ok(r1 == r2 and "intro" in r1 and len(RECU) == 1, "de nuit, allumé : une seule demande pour ce titre, puis le cache")
c.execute("UPDATE tidb SET quand=quand-?", (L.TIDB_GARDE_S + 10,))
C.tidb_secours(c, ep, 3000, "ep")
ok(len(RECU) == 2, "cache de plus de 10 jours : nouvelle demande")
RECU.clear()
f5 = {"chemin": "/f.mkv", "tmdb": 5}
ok(C.tidb_secours(c, f5, 6000, "film") == {} and C.tidb_secours(c, f5, 6000, "film") == {} and len(RECU) == 1, "404 gardé en cache : une seule demande")
RECU.clear()
ok(C.tidb_secours(c, dict(ep, episodes="[1, 2]"), 3000, "ep") == {} and C.tidb_secours(c, dict(ep, saison=0), 3000, "ep") == {} and RECU == [],
   "fichier à plusieurs épisodes, épisode spécial : aucune demande")
RECU.clear()
c.execute("DELETE FROM tidb")
fiable = {"intro": {"confiance": 0.9}, "generique_fin": {"confiance": 0.95}}
ok(C.tidb_secours(c, ep, 3000, "ep", fiable) == {} and RECU == [], "la station a déjà des repères fiables : aucune demande")
C.TIDB_PAUSE_S = 0
C.NUIT["tidb"] = C.TIDB_MAX_NUIT
ok(C.tidb_secours(c, ep, 3000, "ep") == {} and RECU == [], "plafond de demandes de la nuit atteint : plus rien ne part")
C.NUIT["tidb"] = 0
# calcul d'un film : générique de TheIntroDB seulement sans chapitre fiable
c.execute("INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid) VALUES (?,?,?,?,?,?,?,?,?)",
          ("/srv/media/library/Films/D/D.mkv", "film", "film:2", "D", 438631, 2, 1, 1, 0))
c.execute("INSERT INTO analyse (chemin, taille, mtime, duree, info, etat, algo, scenes) VALUES (?,?,?,?,?,?,?,?)",
          ("/srv/media/library/Films/D/D.mkv", 1, 1, 9400.0, json.dumps({"chapitres": [], "audio": 1}), "fait", C.VERSION_ALGO, "{}"))
fd = C.fichiers_de(c, "chemin=?", ("/srv/media/library/Films/D/D.mkv",))[0]
C.calculer_film(c, fd)
g = c.execute("SELECT source, debut, confiance FROM repere WHERE chemin=? AND type='generique_fin'", (fd["chemin"],)).fetchone()
ok(g == ("tidb", 8900.0, L.TIDB_CONFIANCE), "film sans chapitre ni image : générique de TheIntroDB, confiance basse")
chap = [{"debut": 0, "fin": 8800, "titre": "Film"}, {"debut": 8800, "fin": 9400, "titre": "End Credits"}]
c.execute("UPDATE analyse SET info=? WHERE chemin=?", (json.dumps({"chapitres": chap, "audio": 1}), fd["chemin"]))
C.calculer_film(c, fd)
g = c.execute("SELECT source, debut FROM repere WHERE chemin=? AND type='generique_fin'", (fd["chemin"],)).fetchone()
ok(g == ("chapitres", 8800.0), "chapitre « End Credits » présent : TheIntroDB ne passe pas devant")
os.environ.pop("REPERES_TIDB", None)
RECU.clear()
c.execute("DELETE FROM tidb")
c.execute("UPDATE analyse SET info=? WHERE chemin=?", (json.dumps({"chapitres": [], "audio": 1}), fd["chemin"]))
C.calculer_film(c, fd)
ok(RECU == [] and c.execute("SELECT COUNT(*) FROM repere WHERE chemin=? AND source='tidb'", (fd["chemin"],)).fetchone()[0] == 0,
   "interrupteur retiré : aucune demande, aucun repère de TheIntroDB")
srv.shutdown()
print("theintrodb : %d vérifications, toutes vertes" % n)
