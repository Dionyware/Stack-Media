#!/usr/bin/env python3
"""Essais de l'écran « Sagas » de la télé : module de la station (vrais modules de la page, données inventées) et add-on (faux Kodi, vrai HTTP en local).
Aucun accès à la box ni au service. usage : python3 -I scripts/tests/sagas-box-test.py [--mutations]
--mutations : casse le code, une façon à la fois, et vérifie que les essais échouent à chaque fois."""
import atexit, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time, types, urllib.parse
R = os.environ.get("SAGAS_RACINE") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP, PROP, ADD = R + "/config/demandes/app", R + "/plan/lumiere-20261227/sagas", R + "/plan/am6b/kit/plugin.video.mes.demandes"
sys.dont_write_bytecode = True
ST, BO, CO, MA, VI = PROP + "/sagas_box.py", ADD + "/mes_sagas.py", ADD + "/mes_collections.py", ADD + "/main.py", ADD + "/vitrine.py"
MUTATIONS = [
    (ST, "(v.get(\"enfants\") is not True or refuse(i, titre))", "refuse(i, titre)"),
    (ST, "(v.get(\"enfants\") is not True or refuse(i, titre))", "v.get(\"enfants\") is not True"),
    (ST, " or (isinstance(f, dict) and not C.ok_enfants(i, f))", ""),
    (ST, "(?:18|19|20)\\d\\d-", "\\d{4}-"),
    (ST, "key=lambda i: bool(films[i].get(\"avenir\") and not films[i][\"date\"])", "key=lambda i: 0"),
    (ST, "if len(hist) >= 2 else sortie", "if False else sortie"),
    (ST, "date > auj if date else", "False if date else"),
    (ST, "or i in chez", ""),
    (ST, "if len(films) < 2 or not any(f.get(\"la\") for f in films.values()):", "if False:"),
    (ST, "or h.profil_impose() == \"enfants\"", ""),
    (ST, "q.get(\"profil\") == \"enfants\" or ", ""),
    (ST, "    if not h.autorise_api() and not h.exiger_web():", "    if False:"),
    (BO, "or (enfant and d.get(\"enfant\") is not True)", ""),
    (BO, "and (d.get(\"enfant\") is not True or f.get(\"enfants\") is True)", ""),
    (BO, "or f.getProperty(\"QuiRegarde.Enfant\") == \"1\"", ""),
    (BO, "            C._ecrire(muette, {\"t\": time.time()})\n", ""),
    (BO, "                if enfant or not pid or d.get(\"profil\") == pid:", "                if True:"),
    (BO, "    if 0 <= _age(f) < DUREE:", "    if False:"),
    (BO, "if f.get(\"la\") and not f.get(\"vu\")", "if not f.get(\"vu\")"),
    (BO, "if f.get(\"la\") and not f.get(\"vu\")", "if f.get(\"la\")"),
    (BO, "0 if vu and suivant(s[\"films\"]) else 1 if vu else 2", "0"),
    (BO, "-(s.get(\"dernier\") or 0) if rang < 2 else 0", "0"),
    (BO, "                f[\"la\"] = True\n", "                pass\n"),
    (BO, "    if not xbmc.Player().isPlaying():\n        return False\n", "    return False\n"),
    (BO, "    if xbmc.Player().isPlaying():\n        return\n", ""),
    (BO, " or d.get(\"enfant\") or profil_local()[1]", ""),
    (BO, ", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN", ""),
    (BO, "        return C.collections_du_groupe(handle, \"sagas\")", "        return xbmcplugin.endOfDirectory(handle)"),
    (BO, "m[\"playcount\"] = 1 if f.get(\"vu\") else 0", "pass"),
    (CO, "lien(action=\"sagas\") if g == \"sagas\" else ", ""),
    (VI, "        decor(li)\n", "        pass\n"),
    (MA, "                mes_sagas.films(HANDLE, p.get(\"id\", \"\")) if a == \"saga\" else mes_sagas.liste(HANDLE)", "                mes_sagas.liste(HANDLE)"),
]


def mutations():
    rates = 0
    if subprocess.run([sys.executable, "-I", os.path.abspath(__file__)], capture_output=True).returncode:
        sys.exit("les essais échouent déjà sans mutation")
    for i, (f, a, b) in enumerate(MUTATIONS, 1):
        with tempfile.TemporaryDirectory(prefix="sagas-mut-") as T:
            for d in (APP, PROP, ADD):
                shutil.copytree(d, T + d[len(R):], ignore=shutil.ignore_patterns("__pycache__", "*.png"))
            g = T + f[len(R):]; s = open(g, encoding="utf-8").read()
            if s.count(a) != 1:
                sys.exit("mutation %d : texte introuvable" % i)
            open(g, "w", encoding="utf-8").write(s.replace(a, b))
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__)], env=dict(os.environ, SAGAS_RACINE=T), capture_output=True, text=True)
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


T = tempfile.mkdtemp(prefix="sagas-box-"); atexit.register(lambda: shutil.rmtree(T, ignore_errors=True))
MAINT = int(time.time()); LOIN = "%d-11-24" % (time.localtime().tm_year + 1); PASSE = "2001-05-02"


def ecrire(nom, x):
    f = T + "/data/" + nom; os.makedirs(os.path.dirname(f), exist_ok=True)
    json.dump(x, open(f, "w", encoding="utf-8"), ensure_ascii=False)


def volet(t, la=True, enf=False, sortie=PASSE, **k):
    return dict({"tmdb": t, "titre": "Film %d" % t, "annee": int(sortie[:4]), "sortie": sortie, "affiche": "https://i/%d.jpg" % t, "possede": la, "enfants": enf, "vu": {}},
                **(dict({"a_venir": False, "date": sortie, "phrase": "Pas chez toi."}, **k) if not la else k))


def saga(sid, nom, V, histoire=None): return {"id": sid, "nom": nom, "univers": sid[0] == "u", "ordre_sortie": [v["tmdb"] for v in V], "ordre_histoire": histoire, "volets": {str(v["tmdb"]): v for v in V}}


SAGAS = [
    saga("saga-1", "Zorro", [volet(10), volet(11), volet(12, la=False), volet(13, la=False, sortie=LOIN, a_venir=True, phrase="Sort en salle bientôt.")]),   # commencée, suite chez toi
    saga("saga-2", "Le Bal", [volet(20), volet(21, la=False)]),                                             # commencée, suite manquante
    saga("saga-3", "Abeilles", [volet(30, enf=True), volet(31, enf=True), volet(32), volet(33, enf=True), volet(34, enf=True)]),     # pas commencée par Parent
    saga("saga-4", "Tout vu", [volet(40), volet(41), volet(42, la=False, sortie="0001-01-01", a_venir=True, date=None, annee=1, phrase="Annoncé.")]),
    saga("univers-5", "Univers", [volet(50, sortie="1999-01-01"), volet(51)], [51, 50]),
    saga("saga-6", "Zygote", [volet(60), volet(61)]),                                                    # commencée plus récemment que Zorro
    saga("saga-7", "L'Âne", [volet(70, enf=True), volet(71, la=False)]),                                     # Enfants : un seul film, pas de saga
    saga("saga-8", "Absente", [volet(80, la=False), volet(81, la=False)]),                                # rien chez toi
]
SAGAS[3]["ordre_sortie"] = [42, 40, 41]             # sans date, la base écrit 0001 : le film arrive en tête
for s in SAGAS:
    ecrire("fonctions/sagas/%s.json" % s["id"], s)
ecrire("fonctions/sagas.json", {"maj": MAINT, "sagas": [{"id": s["id"]} for s in SAGAS] + [{"id": "../x"}, {"id": "saga-999"}, 3]})
vuf = lambda t, q=5: {"cle": "film-%d" % t, "tmdb": t, "titre": "x", "quand": MAINT - 90000 + q, "origine": "journal"}
ecrire("fonctions/vus/parent.json", {"maj": MAINT, "films": [vuf(10), vuf(20), vuf(40), vuf(41), vuf(60, 50)], "series": [], "entames": []})
ecrire("fonctions/vus/camille.json", {"maj": MAINT, "films": [], "series": [], "entames": []})
ecrire("fonctions/vus/enfants.json", {"maj": MAINT, "films": [vuf(30)], "series": [], "entames": []})
ecrire("profils/profils.json", {"version": 1, "profils": [{"id": "parent", "nom": "Parent"}, {"id": "camille", "nom": "Camille"}, {"id": "enfants", "nom": "Enfants", "enfant": True}]})
os.environ.update(DEMANDES_ETAT=T + "/data/etat.db", VUS_DB=T + "/data/vus.db")
sys.path[:0] = [APP, PROP]
import foyer, accueil, vues, sagas_box as B   # noqa: E401,E402
sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, i, *a: i == 33)
sys.modules["collec"] = types.SimpleNamespace(donnees=lambda: {"films": {"34": {}, "30": {}}}, ok_enfants=lambda i, f: i != 34)
sys.modules["dispo"] = types.SimpleNamespace(titres_arr=lambda g: [{"tmdbId": 21, "id": 1, "hasFile": False}, {"tmdbId": 31, "id": 2, "hasFile": True}, {"tmdbId": 12, "id": 3, "hasFile": False}],
                                             file_arr=lambda g: [{"movieId": 3}])
sys.modules["progression"] = types.SimpleNamespace(etape=lambda q: "route")

# ---------------------------------------------------------------- station
d = B.calculer("parent"); S = {s["id"]: s for s in d["sagas"]}
F = lambda s: {f["tmdb"]: f for f in s["films"]}
ok(set(S) == {"saga-%d" % i for i in (1, 2, 3, 4, 6, 7)} | {"univers-5"} and d["ok"] and d["profil"] == "parent" and not d["enfant"], "sagas de Parent : %s" % list(S))
z = F(S["saga-1"])
ok(z[10].get("la") and z[10].get("vu") and z[11].get("la") and not z[11].get("vu") and z[12].get("route") and "la" not in z[12] and z[13].get("avenir") and z[13]["date"] == LOIN and "enfants" not in z[10], "états : %s" % z)
ok([f["tmdb"] for f in S["saga-4"]["films"]] == [40, 41, 42] and F(S["saga-4"])[42] == {"tmdb": 42, "titre": "Film 42", "annee": None, "affiche": "https://i/42.jpg", "date": "", "phrase": "Annoncé.", "avenir": True}, "annoncé sans date : en dernier, sans année 1")
ok([f["tmdb"] for f in S["univers-5"]["films"]] == [51, 50] and S["univers-5"]["histoire"] and not S["saga-1"]["histoire"], "ordre de l'histoire")
ok(S["saga-6"]["dernier"] > S["saga-1"]["dernier"] > 0 == S["saga-3"]["dernier"], "date du dernier film vu")
v = SAGAS[0]["volets"]["11"]; s = B.composer(dict(SAGAS[0], volets=dict(SAGAS[0]["volets"], **{"11": dict(v, possede=False)})), {}, {11}, set())
ok(F(s)[11].get("la"), "fichier arrivé depuis le calcul")
e = B.calculer("enfants")
ok([(s["id"], [f["tmdb"] for f in s["films"]]) for s in e["sagas"]] == [("saga-3", [30, 31])] and e["enfant"] and all(f["enfants"] for s in e["sagas"] for f in s["films"]), "Enfants : marque, exclusion, règle de Collections, deux films au moins : %s" % e["sagas"])
C_ = sys.modules.pop("collec"); ok(B.calculer("enfants")["sagas"] == [], "Enfants sans le module qui filtre : rien"); sys.modules["collec"] = C_
ok(B.calculer("camille")["sagas"] and not any(f.get("vu") for s in B.calculer("camille")["sagas"] for f in s["films"]), "Camille n'a rien vu")


class Poste(http.server.BaseHTTPRequestHandler):
    """Le strict nécessaire de serveur.py."""
    mode, recus, impose, maison = "ok", [], None, False
    def log_message(self, *a): pass
    def autorise_api(self): return self.headers.get("Authorization") == "Bearer JETON-ESSAI"
    def exiger_web(self):
        if Poste.maison: return True
        self.envoyer(401, {"erreur": "non"}); return False
    def profil_impose(self): return Poste.impose
    def envoyer(self, code, o):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        Poste.recus.append(self.path); c = self.path.split("?")[0]
        if c == "/api/collections":
            q = urllib.parse.parse_qs(self.path.split("?")[1]); g, i = q.get("groupe", [""])[0], q.get("id", [""])[0]
            L = [{"id": "saga-1", "groupe": "sagas", "titre": "ANCIENNE", "n": 2, "items": []}, {"id": "p", "groupe": "primes", "titre": "P", "n": 1, "items": [{"tmdb": 10}]}]
            return self.envoyer(200, {"groupes": {"sagas": "Sagas", "primes": "Primés"}, "collections": [x for x in L if g in ("", x["groupe"]) and i in ("", x["id"])]})
        if isinstance(Poste.mode, dict): return self.envoyer(200, Poste.mode)
        q = self.headers.get("X-Profil"); foyer.COURANT.qui = q if foyer.connu(q) else None
        if Poste.mode == "404" or not B.route(self, "GET", c): self.envoyer(404, {"erreur": "inconnu"})


foyer.tv_vue_cache = lambda: {"profil": Poste.tv}; Poste.tv = "parent"
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Poste); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_port
import urllib.error, urllib.request   # noqa: E401,E402


def lire(q="", jeton=True, **h):
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(URL + "/api/sagas-box" + q, headers=dict(h, **({"Authorization": "Bearer JETON-ESSAI"} if jeton else {})))))
    except urllib.error.HTTPError as x:
        return x.code


ok(lire()["profil"] == "parent" and lire("?profil=enfants")["profil"] == "enfants" and lire(**{"X-Profil": "camille"})["profil"] == "camille", "profil de la route")
Poste.impose = "enfants"; ok(lire()["profil"] == "enfants", "Enfants imposé par la page"); Poste.impose = None
ok(lire(jeton=False) == 401, "ni jeton ni réseau de la maison"); Poste.maison = True; ok(lire(jeton=False)["ok"], "réseau de la maison"); Poste.maison = False


# ---------------------------------------------------------------- faux Kodi
class K:
    profil, joue, props, items, notes, appels, url, boites, reponse, lance, contenu = "home", False, {}, [], [], [], URL, [], False, [], ""


class Tag:
    def __init__(self): self.v = {}
    def __getattr__(self, nom):
        if nom not in ("setMediaType", "setTitle", "setTagLine", "setPlot", "setYear", "setDuration", "setDbId", "setRating", "setGenres", "setMpaa", "setPlaycount", "setUniqueIDs", "setPath"): raise AttributeError(nom)
        return lambda *x: self.v.__setitem__(nom[3:], x[0])


class Item:
    def __init__(self, label="", label2="", path="", offscreen=False): self.label, self.label2, self.p, self.art, self.tag = label, label2, {}, {}, Tag()
    def getVideoInfoTag(self): return self.tag
    def setArt(self, a): assert all(isinstance(x, str) for x in a.values()); self.art = a
    def setProperty(self, k, v): assert isinstance(v, str); self.p[k] = v


class Fen:
    def __init__(self, i): pass
    def getProperty(self, k): return K.props.get(k, "")
    def setProperty(self, k, v): K.props[k] = v


class Dialogue:
    def notification(self, *a): K.notes.append(a)
    def ok(self, t, m): K.boites.append(("ok", t, m, None))
    def yesno(self, t, m, nolabel="", yeslabel="", defaultbutton=None): K.boites.append(("yesno", t, m, defaultbutton)); return K.reponse


BIB = {10: "Film 10", 11: "Film 11", 20: "Film 20", 30: "Film 30", 31: "Film 31", 40: "Film 40", 41: "Film 41", 50: "Film 50", 51: "Film 51", 60: "Film 60", 21: "Film 21"}
del BIB[21]


def rpc(t):
    q = json.loads(t); m, p = q["method"].split(".")[1], q["params"]; K.appels.append((m, p))
    f = lambda i, t=None: {"title": t or BIB[i], "movieid": 1000 + i, "file": "smb://x/%d.mkv" % i, "art": {"poster": "image://p%d" % i}, "year": 2001, "playcount": 7, "uniqueid": {"tmdb": str(i)}, "streamdetails": {"video": [{"width": 3840}]}}
    if m == "GetMovieDetails": return json.dumps({"result": {"moviedetails": f(p["movieid"] - 1000)}})
    assert m == "GetMovies", m
    L = [f(i) for i in BIB]
    if "filter" in p:
        v = {x["value"] for x in p["filter"]["or"]}; L = [x for x in L if x["title"] in v] + [dict(f(next(iter(BIB))), movieid=5)]      # un homonyme
    return json.dumps({"result": {"movies": L}})


X = types.ModuleType("xbmc"); X.LOGINFO, X.LOGWARNING, X.LOGERROR = 1, 2, 3; K.journal = []
X.log = lambda m, l=1: K.journal.append((l, m)); X.executeJSONRPC = rpc; X.getInfoLabel = lambda s: K.profil if s == "System.ProfileName" else ""
X.Player = lambda: types.SimpleNamespace(isPlaying=lambda: K.joue); X.executebuiltin = lambda c: K.lance.append(c); X.Monitor = object
G = types.ModuleType("xbmcgui"); G.Window, G.ListItem, G.Dialog, G.NOTIFICATION_ERROR, G.DLG_YESNO_NO_BTN = Fen, Item, Dialogue, "e", "NON"
P = types.ModuleType("xbmcplugin"); P.addDirectoryItem = lambda h, u, li, d=False: K.items.append((u, li, d)); P.addDirectoryItems = lambda h, L, n=0: K.items.extend(L)
P.setContent = lambda h, c: setattr(K, "contenu", c); P.setPluginCategory = lambda h, c: None; P.endOfDirectory = lambda h, succeeded=True, cacheToDisc=True: K.fin.append(h)
A = types.ModuleType("xbmcaddon"); A.Addon = lambda i=None: types.SimpleNamespace(getSetting=lambda k: {"service_url": K.url, "service_token": "JETON-ESSAI"}[k], getAddonInfo=lambda k: "/icon.png")
V = types.ModuleType("xbmcvfs"); V.translatePath = lambda s: s.replace("special://profile/", T + "/kodi/%s/" % K.profil)
sys.modules.update(xbmc=X, xbmcgui=G, xbmcplugin=P, xbmcaddon=A, xbmcvfs=V)
sys.path.insert(0, ADD)
CODE = compile(open(ADD + "/main.py", encoding="utf-8").read(), "main.py", "exec")
CACHES = lambda: T + "/kodi/%s/addon_data/plugin.video.mes.demandes/collections/" % K.profil


def kodi(q, h="7"):
    """Un passage de l'add-on, comme Kodi le lance (modules relus à chaque fois)."""
    K.items, K.notes, K.appels, K.journal, K.fin, K.boites, K.lance, Poste.recus = [], [], [], [], [], [], [], []
    for m in ("mes_sagas", "mes_collections", "vitrine", "demandes_api", "demandes_etat", "reprendre"): sys.modules.pop(m, None)
    sys.argv = ["plugin://plugin.video.mes.demandes/", h, "?" + q.split("?")[-1]]
    exec(CODE, {"__name__": "__main__"})
    ok(not any(l == 3 for l, _ in K.journal) and not K.notes, "erreur Python : %s" % K.journal); ok("JETON" not in str(K.journal), "secret au journal")
    return K.items


def vieillir(s):
    for f in os.listdir(CACHES()): os.utime(CACHES() + f, (time.time() - s,) * 2)


def vider(): shutil.rmtree(T + "/kodi", ignore_errors=True)


noms = lambda: [i[1].label for i in K.items]
G_ = {i[1].label: i for i in kodi("action=collections")}
ok("action=sagas" in G_["Sagas"][0] and "groupe=primes" in G_["Primés"][0] and G_["Primés"][1].tag.v["Plot"] == "1 collections", "Collections : le groupe Sagas ouvre le nouvel écran")
L = kodi("action=sagas")
ok(noms() == ["Zygote", "Zorro", "Le Bal", "Abeilles", "L'Âne", "Univers", "Tout vu"] and all(i[2] for i in L) and K.contenu == "sets" and K.fin == [7], "commencées en tête, la plus récente d'abord, tout vu en dernier : %s" % noms())
C = {i[1].label: i[1] for i in L}
ok(C["Zorro"].label2 == "2 sur 3 chez toi · 1 vu · 1 en route · 1 à venir (24 nov. %s)" % LOIN[:4], "compte : %s" % C["Zorro"].label2)
ok(C["Le Bal"].label2 == "1 sur 2 chez toi · 1 vu · 1 manquant" and "Tu as vu tout ce qui est chez toi." in C["Le Bal"].tag.v["Plot"], "suite manquante : %s" % C["Le Bal"].tag.v)
ok("Prochain à regarder : Film 11" in C["Zorro"].tag.v["Plot"] and "Pour commencer : Film 30" in C["Abeilles"].tag.v["Plot"] and "Pour commencer : Film 51" in C["Univers"].tag.v["Plot"] and "tous les films sortis" in C["Tout vu"].tag.v["Plot"], "prochain à regarder")
ok(C["Zorro"].art["poster"] == "https://i/11.jpg" and C["Zorro"].p["DemandeLabel"] == "1 vu sur 3" and C["Abeilles"].p["DemandeLabel"] == "5 films" and C["Zorro"].p["DemandeBarre"].endswith("p035.png"), "affiche et bandeau : %s" % C["Zorro"].p)
u = next(i[0] for i in L if i[1].label == "Zorro"); kodi(u)
ok(noms() == ["Film 10", "Film 11", "Film 12", "Film 13"] and K.contenu == "movies" and not Poste.recus and [m for m, _ in K.appels] == ["GetMovies"], "ouvrir une saga : aucun appel à la station, un à la bibliothèque : %s %s" % (Poste.recus, K.appels))
I = [i[1] for i in K.items]
ok(K.items[0][0] == "smb://x/10.mkv" and I[0].p["IsPlayable"] == "true" and I[0].tag.v["Playcount"] == 1 and I[0].label2 == "2001 · Vu · 4K" and "DemandeLabel" not in I[0].p, "film vu : %s" % I[0].label2)
ok("Playcount" not in I[1].tag.v and I[1].label2 == "2001 · Chez toi · prochain à regarder · 4K" and I[1].p["DemandeLabel"] == "Prochain à regarder" and I[1].tag.v["DbId"] == 1011, "prochain, vu par un autre (Kodi) mais pas par lui : %s %s" % (I[1].label2, I[1].p))
ok(I[2].p["DemandeLabel"] == "En route" and I[2].p["IsPlayable"] == "false" and not K.items[2][2] and I[3].p["DemandeLabel"] == I[3].label2 == "24 nov. " + LOIN[:4] and "DbId" not in I[3].tag.v and "Sort en salle" in I[3].tag.v["Plot"], "en route et à venir : %s" % I[3].label2)
M = kodi("action=saga&id=saga-2")[1]; ok(M[1].label2 == "2001 · Manquant" and M[1].p["DemandeLabel"] == "Manquant", "manquant")
kodi("action=saga&id=saga-4"); ok(K.items[2][1].label2 == "Annoncé, sans date", "annoncé sans date")
kodi("action=saga&id=saga-7"); ok(K.items[0][1].p["DemandeLabel"] == "Pas encore dans Kodi", "chez toi, pas encore dans Kodi")
kodi("action=saga&id=saga-0"); ok(len(K.items) == 1 and K.fin == [7], "saga partie : dit")
# film absent : montré, demande habituelle seulement
kodi(M[0], "-1"); ok([b[0] for b in K.boites] == ["yesno"] and K.boites[0][3] == "NON" and not K.lance, "fermer : rien n'est demandé")
K.reponse = True; kodi(M[0], "-1"); ok(K.lance == ["RunScript(script.demande.media,type=movie,tmdb_id=21,title=Film%2021,year=2001)"], "demande habituelle : %s" % K.lance)
kodi("action=saga_film&id=saga-1&tmdb=12", "-1"); ok([b[0] for b in K.boites] == ["ok"] and not K.lance, "déjà en route : pas de demande")
K.joue = True; kodi(M[0], "-1"); ok(not K.boites and not K.lance, "pendant une lecture : aucune boîte")
vieillir(9999); kodi("action=sagas"); ok(len(K.items) == 1 and "lecture" in noms()[0] and not Poste.recus and not K.appels, "pendant une lecture : une ligne")
kodi(u); ok(len(K.items) == 1 and not K.appels, "idem dans une saga"); K.joue = False
# film sur un disque branché, inconnu de la station
BIB[21] = "Film 21"; vieillir(9999); kodi("action=sagas"); ok(Poste.recus == ["/api/sagas-box"] and {i[1].label: i[1] for i in K.items}["Le Bal"].label2 == "2 sur 2 chez toi · 1 vu" and noms().index("Le Bal") < 3, "film que seul Kodi connaît"); del BIB[21]
# station muette, route absente, profils
K.url = "http://127.0.0.1:9"; vieillir(7200); kodi("action=sagas"); ok("Station injoignable : liste du" in noms()[0] and len(K.items) == 8, "station éteinte : liste gardée et datée")
t = time.time(); C0 = K.url; K.url = URL; kodi("action=sagas"); ok(not Poste.recus and "injoignable" in noms()[0], "pas de nouvel essai pendant 90 s")
os.remove(CACHES() + "station-muette.json"); Poste.mode = "404"; kodi("action=sagas"); ok("Station" in noms()[0] and len(K.items) == 8, "route retirée : liste gardée")
vider(); kodi("action=sagas"); ok(noms() == ["ANCIENNE (2)"], "route absente, rien de gardé : l'ancienne liste : %s" % noms()); Poste.mode = "ok"
vider(); K.props = {"QuiRegarde.Id": "camille", "QuiRegarde.Enfant": "0"}; kodi("action=sagas"); ok(K.items and "sagas-camille.json" not in os.listdir(CACHES()), "réponse pour un autre profil : pas gardée sous ce nom")
Poste.tv = "camille"; kodi("action=sagas"); ok("sagas-camille.json" in os.listdir(CACHES()) and noms()[0] == "Abeilles", "Camille : sa liste : %s" % noms())
K.props = {"QuiRegarde.Id": "enfants", "QuiRegarde.Enfant": "1"}; kodi("action=sagas"); ok(noms() == ["Abeilles"] and "?profil=enfants" in Poste.recus[0], "Enfants choisi au téléphone : %s" % noms())
kodi("action=saga&id=saga-3"); ok(noms() == ["Film 30", "Film 31"], "Enfants : films filtrés")
kodi("action=saga&id=saga-1"); ok(len(K.items) == 1 and "plus dans la liste" in noms()[0], "Enfants : saga adulte par son adresse")
K.props = {}; K.profil = "Enfants"; kodi("action=sagas"); ok(noms() == ["Abeilles"], "profil Kodi Enfants")
adulte = dict(B.calculer("parent")); Poste.mode = adulte; vider(); kodi("action=sagas"); ok("Zorro" not in noms(), "réponse d'adulte refusée")
Poste.mode = dict(adulte, enfant=True); vider(); kodi("action=sagas"); ok(noms() == ["Abeilles"], "films sans la marque retirés : %s" % noms())
Poste.mode = {"ok": True, "enfant": True, "profil": "enfants", "sagas": [{"id": "saga-1", "nom": "E", "films": [dict(volet(i, la=i == 90), enfants=True, la=i == 90) for i in (90, 91)]}]}
vider(); kodi("action=saga_film&id=saga-1&tmdb=91", "-1"); ok([b[0] for b in K.boites] == ["ok"] and not K.lance, "Enfants : film manquant montré, jamais de demande")
Poste.mode, K.profil, Poste.tv = "ok", "home", "parent"
for mauvais in ({"ok": True, "sagas": 3}, {"ok": True, "sagas": [3, {"id": "x/../y", "nom": "N", "films": []}, {"id": "saga-1", "nom": "N", "films": [3, {"tmdb": "1"}]}]}):
    Poste.mode = mauvais; vider(); kodi("action=sagas")
Poste.mode = "ok"; ok(True, "réponses abîmées : aucune erreur")
# liste des collections d'avant : mêmes films, même ordre (fonction partagée)
Poste.mode = "ok"; vider(); kodi("action=collection&id=p"); ok(noms() == ["Film 10"] and K.items[0][0] == "smb://x/10.mkv", "collection ordinaire : %s" % noms())
# grosse bibliothèque : 2 000 sagas, 10 000 films
BIB.clear(); BIB.update({i: "Film %d" % i for i in range(100000, 110000)})
Poste.mode = {"ok": True, "profil": "parent", "enfant": False, "sagas": [{"id": "saga-%d" % k, "nom": "Saga %d" % k, "films": [{"tmdb": 100000 + 5 * k + j, "titre": "Film %d" % (100000 + 5 * k + j), "annee": 2000, "affiche": "https://i/x.jpg", "date": PASSE, "la": True} for j in range(5)]} for k in range(2000)]}
vider(); t = time.time(); kodi("action=sagas"); t1 = time.time() - t; n1 = [m for m, _ in K.appels]; q1 = len(K.items); t = time.time(); kodi("action=saga&id=saga-1999"); t2 = time.time() - t
ok(q1 == 2000 and n1 == ["GetMovies"] and len(K.items) == 5 and len(K.appels) == 1 and len(K.appels[0][1]["filter"]["or"]) == 5 and not Poste.recus, "grosse bibliothèque : une lecture par écran")
ok(t1 < 5 and t2 < 2, "durées : %.2f et %.2f s" % (t1, t2))
print("sagas-box : %d contrôles, tout passe (2 000 sagas : liste %.2f s, une saga %.2f s ; Python %s)" % (n, t1, t2, sys.version.split()[0]))
