#!/usr/bin/env python3
"""Essais de « Mon bilan » : module de la station (avec les vrais modules de la page, données inventées) et add-on (faux Kodi, vrai HTTP en local).
Aucun accès à la box ni au service. usage : python3 -I scripts/tests/bilan-box-test.py [--mutations]
--mutations : casse le code de 17 façons, une à la fois, et vérifie que les essais échouent à chaque fois."""
import http.server, importlib, json, os, shutil, subprocess, sys, tempfile, threading, time, types, urllib.parse
R = os.environ.get("BILAN_RACINE") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP, PROP, ADD = R + "/config/demandes/app", R + "/plan/lumiere-20261227/bilan-box", R + "/plan/am6b/kit/plugin.video.mon.bilan"
sys.dont_write_bytecode = True

MUTATIONS = [
    (PROP + "/bilan_box.py", "PART, MIN_S = 0.70, 180", "PART, MIN_S = 0.10, 180"),
    (PROP + "/bilan_box.py", "        if not x.get(\"termine\"):\n            continue\n", ""),
    (PROP + "/bilan_box.py", "total += max(0, b - max(a, fin))", "total += b - a"),
    (PROP + "/bilan_box.py", "return not x.get(\"reconstitue\") and x.get(\"origine\") != \"marquage\" and _n(x.get(\"vu_s\")) > 0", "return True"),
    (PROP + "/bilan_box.py", "if x.get(\"qui\") != pid:", "if False:"),
    (PROP + "/bilan_box.py", "if not G.refuse(x[\"genre\"], x[\"tmdb\"], x[\"titre\"])", ""),
    (PROP + "/bilan_box.py", "if not v or not vu(g, t, se):", "if not v:"),
    (PROP + "/bilan_box.py", "        cours = []\n    return out", "    return out"),
    (PROP + "/bilan_box.py", "    if h.profil_impose() == \"enfants\" and not F.enfant(pid):\n        pid = \"enfants\"\n", ""),
    (ADD + "/donnees.py", "and (not e or x.get(\"enfants\") is True)", ""),
    (ADD + "/donnees.py", "or (enfant and d.get(\"enfant\") is not True)", ""),
    (ADD + "/donnees.py", "        return \"enfants\", True", "        return \"\", False"),
    (ADD + "/donnees.py", "    if kodi_pos and abs(kodi_pos - pos) <= 120:\n        return kodi_pos\n", ""),
    (ADD + "/donnees.py", "(not fraiche or maintenant - kodi_t < 180)", "True"),
    (ADD + "/donnees.py", "            accueil().setProperty(\"MonBilan.Muette\", str(time.time()))\n", ""),
    (ADD + "/main.py", "    if xbmc.Player().isPlaying():", "    if False:"),
    (ADD + "/main.py", "            li.setProperty(\"StartOffset\", str(pos))", "            pass"),
]


def mutations():
    rates = 0
    for i, (f, a, b) in enumerate(MUTATIONS, 1):
        with tempfile.TemporaryDirectory(prefix="bilan-mut-") as T:
            for d in (APP, PROP, ADD):
                shutil.copytree(d, T + d[len(R):], ignore=shutil.ignore_patterns("__pycache__", "*.png"))
            g = T + f[len(R):]; s = open(g, encoding="utf-8").read()
            if s.count(a) != 1:
                sys.exit("mutation %d : texte introuvable" % i)
            open(g, "w", encoding="utf-8").write(s.replace(a, b))
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__)], env=dict(os.environ, BILAN_RACINE=T), capture_output=True, text=True)
            m = (r.stderr.strip() or r.stdout.strip()).splitlines()[-1:]
            print("%2d %s  %s" % (i, "vue   " if r.returncode else "RATÉE ", m[0][:150] if m else ""))
            rates += not r.returncode
    print("%d mutations, %d ratée(s)" % (len(MUTATIONS), rates))
    return 1 if rates else 0


if "--mutations" in sys.argv:
    sys.exit(mutations())
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        sys.exit("ÉCHEC : " + m)


T = tempfile.mkdtemp(prefix="bilan-box-")
AT = __import__("atexit"); AT.register(lambda: shutil.rmtree(T, ignore_errors=True))
MAINT = int(time.time()); J0 = MAINT - 3 * 86400


def ecrire(nom, x):
    f = T + "/data/" + nom; os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, "w", encoding="utf-8").write(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))


def seance(h, vu, pos, duree, fin, **k):
    d = J0 + h * 3600
    return dict({"debut": d, "fin": d + max(vu, 60), "vu_s": vu, "pos_fin": pos, "duree": duree, "termine": fin, "profil": "home", "v": 1}, **k)


def film(t, **k): return dict({"type": "movie", "tmdb": t, "titre": "Film %d" % t}, **k)
def ep(t, s, e, **k): return dict({"type": "episode", "tmdb_serie": t, "tmdb": None, "serie": "Série %d" % t, "titre": "ép", "s": s, "e": e}, **k)


# h = heures après J0. TV à Parent, puis à Enfants de h=40 à h=41 (retour automatique 6 h après), puis à Camille de h=60.
JOURNAL = [
    seance(1, 6000, 6100, 6600, True, **film(10)),                                             # vu en entier
    seance(4, 700, 6500, 6600, True, **film(11)),                                              # sauté à la fin
    seance(5, 0, 6600, 6600, True, reconstitue=True, origine="marquage", **film(12)),          # marqué
    seance(6, 6000, 6100, 6600, True, reconstitue=True, **film(18)),                           # déduit de Kodi
    seance(7, 3000, 3000, 6600, False, **film(13)), seance(10, 3500, 6500, 6600, True, **film(13)),     # en deux fois
    seance(11, 3000, 3000, 6600, False, **film(14)), seance(12, 3000, 3000, 6600, False, **film(14)), seance(13, 200, 6500, 6600, True, **film(14)),   # moitié revue
    seance(14, 6000, 6100, 6600, True, **film(15)),                                            # vu, puis « non vu »
    seance(16, 6000, 6100, 6600, True, **film(10)),                                            # deuxième fois
    seance(17, 200, 6500, 6600, True, **film(13)),                                             # déjà vu, puis sauté à la fin : pas une deuxième fois
    seance(18, 2000, 2000, 6600, False, **film(16)),                                           # en cours
    seance(20, 1150, 1330, 1449, True, **ep(50, 1, 2)), seance(21, 1150, 1330, 1449, True, **ep(50, 1, 1)),
    seance(22, 700, 700, 1449, False, **ep(50, 1, 3)),                                         # épisode en cours
    seance(24, 1300, 1400, 1449, True, type="episode", tmdb=None, tmdb_serie=None, serie="Série 50", titre="x", s=1, e=4),      # série seulement nommée
    seance(26, 1300, 1400, 1449, True, type="autre", titre="?"),
    seance(27, 6400, 6500, 6600, False, **film(17)),                                           # presque tout, jamais fini
    seance(40.2, 5000, 5100, 5400, True, **film(20)), seance(42, 5000, 5100, 5400, True, **film(21)), seance(44, 1000, 1000, 5400, False, **film(22)),
    seance(60.5, 5000, 5100, 5400, True, **film(23)),
]
ecrire("visionnage/journal-%s.jsonl" % time.strftime("%Y"), "".join(json.dumps(x) + "\n" for x in JOURNAL))
ecrire("profils/profils.json", {"version": 1, "profils": [{"id": "parent", "nom": "Parent"}, {"id": "camille", "nom": "Camille"}, {"id": "enfants", "nom": "Enfants", "enfant": True}]})
ch = [{"t": int(J0 + 40 * 3600), "profil": "enfants", "par": "pwa"}, {"t": int(J0 + 60 * 3600), "profil": "camille", "par": "pwa"}]
ecrire("profils/tv-historique.jsonl", "".join(json.dumps(x) + "\n" for x in ch)); ecrire("profils/tv.json", {"profil": "camille", "depuis": ch[1]["t"], "par": "pwa"})
titres = [{"cle": "film-%d" % t, "titre": "Film %d" % t, "annee": 2000, "enfants": t in (20, 22), "affiche": "/data/fonctions/images/film-%d-affiche-342.webp" % t} for t in range(10, 24)]
ecrire("fonctions/fiches/index.json", {"titres": titres + [{"cle": "serie-50", "titre": "Série 50", "enfants": False, "affiche": ""}]})
vuf = lambda t: {"cle": "film-%d" % t, "tmdb": t, "titre": "Film %d" % t, "quand": J0, "origine": "journal"}
ent = lambda g, t, s, e, h, pos, du: {"genre": g, "tmdb": t, "s": s, "e": e, "pct": int(100 * pos / du), "t": int(J0 + h * 3600), "pos": pos, "duree": du, "reste_min": (du - pos) // 60}
ecrire("fonctions/vus/parent.json", {"maj": MAINT, "totaux": {}, "films": [vuf(t) for t in (10, 11, 12, 13, 14, 17, 18, 20)], "series": [
    {"cle": "serie-50", "tmdb": 50, "titre": "Série 50", "quand": J0, "prochain": {"s": 1, "e": 3, "etat": "reprendre", "pct": 48, "reste_min": 12}, "episodes": [{"s": 1, "e": e, "quand": J0, "origine": "journal"} for e in (1, 2, 4)]}],
    "entames": [ent("movie", 16, None, None, 18, 2000, 6600), ent("tv", 50, 1, 3, 22, 700, 1449)]})
ecrire("fonctions/vus/enfants.json", {"maj": MAINT, "totaux": {}, "films": [vuf(20), vuf(21)], "series": [], "entames": [ent("movie", 22, None, None, 44, 1000, 5400)]})
ecrire("fonctions/vus/camille.json", {"maj": MAINT, "totaux": {}, "films": [vuf(23)], "series": [], "entames": []})
carte = lambda g, t, ty, e=None, **k: dict({"cle": "%s-%d" % ("film" if g == "movie" else "serie", t), "genre": g, "tmdb": t, "titre": ("Film %d" if g == "movie" else "Série %d") % t, "type": ty, "episode": e, "quand": "2026-12-20", "enfants": t == 22}, **k)
ecrire("fonctions/reprises.json", {"maj": MAINT, "profils": {"parent": [carte("movie", 16, "reprendre", pct=30, reste_min=76), carte("tv", 50, "reprendre", "S01E03", pct=48, reste_min=12)],
                                                            "enfants": [carte("movie", 22, "reprendre", pct=18, reste_min=73), carte("movie", 16, "reprendre", pct=30, reste_min=76)], "camille": []}})
os.environ.update(DEMANDES_ETAT=T + "/data/etat.db", VUS_DB=T + "/data/vus.db")
sys.path[:0] = [APP, PROP]
import foyer, accueil, vues, retro, filtre_enfants, bilan_box as B   # noqa: E401,E402
filtre_enfants.sys.modules["portail"] = types.SimpleNamespace(exclu=lambda *a: False, ok_enfants=lambda g, t: t in (20, 22))      # filtre commun : la marque de la fiche et la règle de la fiche

# ---------------------------------------------------------------- station
d = B.calculer("parent"); F = {x["tmdb"]: x for x in d["entiers"] if x["genre"] == "movie"}
ok(set(F) == {10, 13}, "films vus en entier de Parent : %s" % sorted(F))
ok(F[10]["fois"] == 2 and F[13]["fois"] == 1, "nombre de visionnages : %s" % F)
S = [x for x in d["entiers"] if x["genre"] == "tv"]
ok(len(S) == 1 and [(e["s"], e["e"]) for e in S[0]["episodes"]] == [(1, 1), (1, 2), (1, 4)], "épisodes vus en entier : %s" % S)
ok([x["tmdb"] for x in d["entiers"]] == [50, 10, 13], "le plus récent d'abord")
ok(F[10]["affiche"] == "/w/img/film-10-affiche-342.webp", "affiche servie par la page : %s" % F[10]["affiche"])
ok({(x["genre"], x["tmdb"], x["s"], x["e"], x["pos"], x["duree"]) for x in d["en_cours"]} == {("movie", 16, None, None, 2000, 6600), ("tv", 50, 1, 3, 700, 1449)}, "en cours de Parent : %s" % d["en_cours"])
ok(d["totaux"] == {"films": 2, "series": 1, "episodes": 3} and d["depuis"] == J0 + 3600, "totaux et début de la mesure")
e = B.calculer("enfants")
ok([x["tmdb"] for x in e["entiers"]] == [20] and [x["tmdb"] for x in e["en_cours"]] == [22] and all(x["enfants"] is True for x in e["entiers"] + e["en_cours"]) and e["enfant"] is True,
   "Enfants : ni film adulte vu sous ce profil, ni titre de Parent : %s" % e)
ok([x["tmdb"] for x in B.calculer("camille")["entiers"]] == [23], "Camille n'a que ses titres")
ok(B.entiers([]) == [] and B.visionnages([{"debut": 1, "termine": True, "vu_s": 500, "pos_fin": 500, "duree": 0}]) == [], "journal vide, durée inconnue")


class Poste(http.server.BaseHTTPRequestHandler):
    """Le strict nécessaire de serveur.py : en-tête X-Profil, exiger_web, envoyer."""
    mode, recus, impose = "ok", [], None
    def log_message(self, *a): pass
    def exiger_web(self): return True
    def profil_impose(self): return Poste.impose
    def envoyer(self, code, o):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        Poste.recus.append(self.headers.get("X-Profil"))
        if Poste.mode == "html":
            self.send_response(200); self.send_header("Content-Length", "4"); self.end_headers(); return self.wfile.write(b"<ht>")
        if isinstance(Poste.mode, dict): return self.envoyer(200, Poste.mode)
        if Poste.mode == "404": return self.envoyer(404, {"erreur": "inconnu"})
        q = self.headers.get("X-Profil"); foyer.COURANT.qui = q if foyer.connu(q) else None
        if not B.route(self, "GET", self.path): self.envoyer(404, {})


foyer.tv_vue_cache = lambda: {"profil": Poste.tv}; Poste.tv = "parent"
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Poste); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_port


# ---------------------------------------------------------------- faux Kodi
class K:
    profil, joue, props, items, resolu, notes, appels, url, resume, lus, fin = "home", False, {}, [], None, [], [], URL, {}, {}, []


class Tag:
    def __init__(self): self.v = {}
    def __getattr__(self, nom):
        if nom not in ("setMediaType", "setTitle", "setTagLine", "setPlot", "setYear", "setDuration", "setTvShowTitle", "setSeason", "setEpisode", "setDbId"): raise AttributeError(nom)
        return lambda x: self.v.__setitem__(nom[3:], x)


class Item:
    def __init__(self, label="", label2="", path="", offscreen=False): self.label, self.label2, self.path, self.p, self.art, self.tag, self.menu = label, label2, path, {}, {}, Tag(), []
    def getVideoInfoTag(self): return self.tag
    def setArt(self, a): self.art = a
    def setProperty(self, k, v): self.p[k] = v
    def addContextMenuItems(self, m): self.menu = m


class Fen:
    def __init__(self, i): pass
    def getProperty(self, k): return K.props.get(k, "")
    def setProperty(self, k, v): K.props[k] = v
    def clearProperty(self, k): K.props.pop(k, None)


class Addon:
    def __init__(self, i=None): self.i = i
    def getSetting(self, k):
        if (self.i, k) != ("plugin.video.mes.demandes", "service_url"): raise RuntimeError("réglage interdit : %s" % k)
        return K.url if K.profil == "home" else ""
    def getAddonInfo(self, k): return "/icon.png"


def rpc(t):
    q = json.loads(t); m, p = q["method"].split(".")[1], q["params"]; K.appels.append(m)
    f = lambda i: {"title": "Film %d VF" % i, "movieid": 1000 + i, "file": "smb://x/film%d.mkv" % i, "art": {"poster": "image://p%d" % i, "icon": "DefaultVideo.png"}, "year": 2001,
                   "resume": {"position": K.resume.get(i, 0)}, "lastplayed": K.lus.get(i, ""), "plot": "Résumé"}
    r = {"GetMovies": lambda: {"movies": [{"movieid": 1000 + i, "uniqueid": {"tmdb": str(i)}, "lastplayed": ""} for i in (10, 16, 20, 22)] + [{"movieid": 9, "uniqueid": {}}]},
         "GetMovieDetails": lambda: {"moviedetails": f(p["movieid"] - 1000)},
         "GetTVShows": lambda: {"tvshows": [{"tvshowid": 5, "uniqueid": {"tmdb": "50"}}]},
         "GetTVShowDetails": lambda: {"tvshowdetails": {"tvshowid": 5, "title": "Série 50 VF", "art": {}}},
         "GetEpisodes": lambda: {"episodes": [{"episodeid": 70 + i, "season": 1, "episode": i, "title": "Titre %d" % i, "showtitle": "Série 50 VF", "file": "smb://x/e%d.mkv" % i, "art": {"thumb": "image://t"},
                                               "resume": {"position": 0}, "lastplayed": ""} for i in (1, 2, 3)]}}[m]()
    return json.dumps({"id": 1, "result": r})


X = types.ModuleType("xbmc"); X.LOGINFO, X.LOGWARNING, X.LOGERROR = 1, 2, 3; K.journal = []
X.log = lambda m, l=1: K.journal.append((l, m)); X.executeJSONRPC = rpc; X.getInfoLabel = lambda s: K.profil if s == "System.ProfileName" else ""
X.Player = lambda: types.SimpleNamespace(isPlaying=lambda: K.joue)
G = types.ModuleType("xbmcgui"); G.Window, G.ListItem, G.NOTIFICATION_WARNING = Fen, Item, "w"; G.Dialog = lambda: types.SimpleNamespace(notification=lambda *a: K.notes.append(a))
P = types.ModuleType("xbmcplugin"); P.addDirectoryItem = lambda h, u, li, d=False: K.items.append((u, li, d)); P.setContent = lambda h, c: None; P.setPluginCategory = lambda h, c: K.props.__setitem__("cat", c)
P.endOfDirectory = lambda h, cacheToDisc=True: K.fin.append(h); P.setResolvedUrl = lambda h, o, li: setattr(K, "resolu", (o, li))
A = types.ModuleType("xbmcaddon"); A.Addon = Addon
V = types.ModuleType("xbmcvfs"); V.translatePath = lambda s: s.replace("special://masterprofile/", T + "/kodi/").replace("special://profile/", T + "/kodi/profiles/%s/" % K.profil)
sys.modules.update(xbmc=X, xbmcgui=G, xbmcplugin=P, xbmcaddon=A, xbmcvfs=V)
cfg = T + "/kodi/profiles/home/addon_data/plugin.video.mes.demandes/settings.xml"; os.makedirs(os.path.dirname(cfg))
open(cfg, "w").write('<settings version="2"><setting id="service_token">SECRET-ESSAI</setting><setting id="service_url">%s</setting></settings>' % URL)
sys.path.insert(0, ADD)
CODE = compile(open(ADD + "/main.py", encoding="utf-8").read(), "main.py", "exec")


def kodi(q=""):
    """Un passage de l'add-on, comme Kodi le lance (modules relus à chaque fois)."""
    K.items, K.resolu, K.notes, K.appels, K.journal, K.fin, Poste.recus = [], None, [], [], [], [], []
    sys.modules.pop("donnees", None); sys.argv = ["plugin://plugin.video.mon.bilan/", "7", "?" + q.split("?")[-1] if q else ""]
    exec(CODE, {"__name__": "__main__"})
    ok(not any(l == 3 for l, _ in K.journal), "erreur Python : %s" % K.journal); ok("SECRET-ESSAI" not in str(K.journal), "secret au journal")
    return K.items


noms = lambda: [i[1].label for i in K.items]
kodi(); ok(noms() == ["En cours", "Vu en entier"] and all(i[2] for i in K.items) and K.props["cat"] == "Bilan de Parent", "écran d'entrée : %s" % noms())
ok(K.items[0][1].label2 == "2 titres à reprendre" and K.items[1][1].label2.startswith("2 films et 3 épisodes · mesuré depuis le "), "comptes : %s" % [i[1].label2 for i in K.items])
ok(not K.appels and Poste.recus == [None] and K.fin == [7], "entrée : pas de lecture de la bibliothèque, la station choisit le profil")
C = {i[1].label: i for i in kodi("action=encours")}
ok(set(C) == {"Film 16 VF", "Série 50 VF · S1 · É3"}, "en cours : %s" % list(C))
u, li, dos = C["Film 16 VF"]
ok(li.p == {"IsPlayable": "true", "PercentPlayed": "30"} and not dos and li.label2 == "reste 1 h 16" and li.tag.v["DbId"] == 1016 and li.art["poster"] == "image://p16" and "icon" not in li.art, "film en cours : %s %s" % (li.p, li.art))
ok(li.menu[0][0] == "Lire depuis le début" and "debut=1" in li.menu[0][1], "menu : depuis le début")
ok(C["Série 50 VF · S1 · É3"][1].tag.v["DbId"] == 73 and K.appels.count("GetMovies") == 1 and K.appels.count("GetTVShows") == 1, "épisode, listes lues une fois")
jou = lambda u: (kodi(u), K.resolu)[1]
o, r = jou(u); ok(o and r.path == "smb://x/film16.mkv" and float(r.p["StartOffset"]) == 2000, "reprise à la position de la station : %s" % r.p)
K.resume[16] = 2037.5; ok(float(jou(u)[1].p["StartOffset"]) == 2037.5, "même endroit : la position de Kodi, plus précise")
hk = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
K.resume[16], K.lus[16] = 4500.0, hk(MAINT - 7200); ok(float(jou(u)[1].p["StartOffset"]) == 2000, "Kodi porte la lecture d'un autre profil : la station décide")
K.lus[16] = hk(time.time() - 40); ok(float(jou(u)[1].p["StartOffset"]) == 4500, "arrêté il y a 40 s : la station ne le sait pas encore")
ok("StartOffset" not in jou(li.menu[0][1][10:-1])[1].p, "depuis le début")
K.resume.clear(); K.lus.clear()
E = {i[1].label: i for i in kodi("action=entiers")}
ok(list(E) == ["Série 50 VF", "Film 10 VF", "Film 13"], "vus en entier : %s" % list(E))
ok(E["Film 10 VF"][1].label2.endswith("· 2 fois") and "debut=1" in E["Film 10 VF"][0] and "plus dans la bibliothèque" in E["Film 13"][1].label2 and E["Film 13"][1].p["IsPlayable"] == "false"
   and E["Film 13"][1].art["poster"] == URL + "/w/img/film-13-affiche-342.webp", "film vu deux fois, film parti")
ok(E["Série 50 VF"][2] and E["Série 50 VF"][1].label2.startswith("3 épisodes vus en entier · dernier le "), "ligne de la série")
kodi(E["Série 50 VF"][0]); ok(noms() == ["S1 · É1 · Titre 1", "S1 · É2 · Titre 2", "S1 · É4"], "épisodes de la série : %s" % noms())
ok(kodi("action=rien") == [] and K.fin == [], "ligne d'information : aucun effet")
K.joue = True; kodi("action=encours"); ok(len(K.items) == 1 and "lecture" in noms()[0] and not Poste.recus and not K.appels, "pendant une lecture : ni réseau ni bibliothèque"); K.joue = False
Poste.mode = "404"; kodi(); ok("ne propose pas encore" in noms()[0] and noms()[1:] == ["En cours", "Vu en entier"], "route absente : dit, données gardées : %s" % noms()); Poste.mode = "ok"

# ---------------------------------------------------------------- station éteinte
K.url = "http://127.0.0.1:9"; kodi("action=encours")
ok(noms()[0].startswith("Station éteinte ou injoignable : données du ") and noms()[1:] == ["Film 16 VF", "Série 50 VF · S1 · É3"], "station éteinte : dernières données : %s" % noms())
K.url = URL; kodi("action=entiers"); ok(Poste.recus == [] and len(K.items) == 4, "pas de nouvel essai avant une minute")
ok(float(jou(u)[1].p["StartOffset"]) == 2000 and not Poste.recus, "reprise station éteinte")
K.resume[16], K.lus[16] = 4500.0, hk(MAINT - 7200); ok(float(jou(u)[1].p["StartOffset"]) == 4500, "station éteinte : lecture plus récente de Kodi"); K.resume.clear(); K.lus.clear()
K.props["MonBilan.Muette"] = str(time.time() - 61); kodi(); ok(Poste.recus == [None] and len(K.items) == 2, "nouvel essai une minute après")
Poste.mode = "html"; kodi(); ok(noms()[0].startswith("Station éteinte") and len(K.items) == 3, "réponse illisible : cache"); Poste.mode = "ok"; K.props.pop("MonBilan.Muette")

# ---------------------------------------------------------------- Enfants
def enfants_seulement(m):
    for q, attendu in (("action=encours", ["Film 22 VF"]), ("action=entiers", ["Film 20 VF"])):
        kodi(q); ok([x for x in noms() if "données du" not in x] == attendu, "%s, %s : %s" % (m, q, noms()))
Poste.tv = "enfants"; enfants_seulement("Enfants choisi sur la page")
kodi(); ok(K.items[1][1].label2.startswith("1 titre"), "Enfants : compte de ses titres : %s" % K.items[1][1].label2)
Poste.tv = "parent"; K.props.update({"QuiRegarde.Id": "enfants", "QuiRegarde.Enfant": "1"}); enfants_seulement("« Qui regarde ? » dit Enfants")
ok(Poste.recus == ["enfants"], "profil enfant imposé"); K.props.clear()
K.profil = "Enfants"; enfants_seulement("profil Kodi Enfants, adresse lue dans le profil home")
Poste.mode = B.calculer("parent"); kodi("action=encours"); ok(noms()[1:] == ["Film 22 VF"] and "inutilisable" in noms()[0], "réponse d'un adulte refusée : %s" % noms())
Poste.mode = dict(B.calculer("parent"), profil="enfants"); kodi("action=encours"); ok(noms()[1:] == ["Film 22 VF"], "réponse sans « enfant » refusée : %s" % noms())
Poste.mode = dict(e, en_cours=e["en_cours"] + d["en_cours"]); kodi("action=encours"); ok(noms() == ["Film 22 VF"], "titre sans la marque Enfants retiré : %s" % noms()); Poste.mode = "ok"
kodi(); K.url = "x"; open(cfg, "w").write("<settings/>"); enfants_seulement("Enfants, station éteinte")
shutil.rmtree(T + "/kodi/profiles/Enfants"); kodi(); ok(len(K.items) == 1 and "Station éteinte" in noms()[0], "Enfants sans données gardées : rien, jamais celles d'un adulte")
K.profil, K.url = "home", "http://127.0.0.1:9"; K.props.update({"QuiRegarde.Id": "enfants", "QuiRegarde.Enfant": "1"}); K.props.pop("MonBilan.Muette", None); enfants_seulement("même profil Kodi, station éteinte")
K.props.update({"QuiRegarde.Id": "camille", "QuiRegarde.Enfant": ""}); kodi("action=entiers"); ok(len(K.items) == 1 and "Station" in noms()[0], "Camille jamais vue ici : pas les données d'un autre")
K.props.clear(); K.url = URL; Poste.impose = "enfants"; Poste.tv = "parent"; kodi("action=encours"); ok(noms() == ["Film 22 VF"], "filtre Enfants imposé par la page"); Poste.impose = None
Poste.tv = "camille"; kodi("action=encours"); ok(noms() == ["Rien en cours"], "profil sans rien en cours")
print("bilan-box : %d contrôles, tout passe" % n)
