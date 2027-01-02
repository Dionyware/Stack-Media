#!/usr/bin/env python3
"""Essais hors box du lot A « scène cachée » (30/12/2026) : station (index des sous-titres, décision, publication), API (champ transmis)
et add-on service.reperes.saut (fenêtres, bouton jamais automatique, mention seule sous le seuil, profil Enfants).
Aucun accès à la box, à la station réelle ni au réseau : Kodi est simulé par de faux modules xbmc minimaux (aucune dépendance à la
version de Kodi), la base des repères et l'instantané publié sont dans un dossier temporaire.
usage : python3 -I scripts/tests/scene-cachee-test.py   (code 0 = tout passe)"""
import atexit, importlib.util, shutil, io, json, os, sqlite3, sys, tempfile, types

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import re as _re
HOTE = _re.search(r"^STATION = \"([^\"]+)\"", open(os.path.join(R, "config", "demandes", "app", "reperes.py")).read(), _re.M).group(1)   # adresse lue dans le code, jamais écrite ici
REP = R + "/scripts/reperes"
AD = R + "/plan/am6b/kit/service.reperes.saut"
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="scene-cachee-")
atexit.register(shutil.rmtree, TMP, True)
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


# ------------------------------------------------------------------ 1. index des sous-titres (fichier Matroska fabriqué)
sys.path.insert(0, REP)
MK = charger("mkv_index", REP + "/mkv_index.py")
el = lambda i, d: i.to_bytes((i.bit_length() + 7) // 8, "big") + (0x0100000000000000 | len(d)).to_bytes(8, "big") + d
num = lambda v: v.to_bytes(4, "big")


def piste(nn, kind, lang="", name="", forced=0, deaf=0):
    return el(0xAE, el(0xD7, bytes([nn])) + el(0x83, bytes([kind])) + el(0x86, b"S_TEXT/UTF8") + (el(0x22B59C, lang.encode()) if lang else b"")
              + (el(0x536E, name.encode()) if name else b"") + (el(0x55AA, b"\1") if forced else b"") + (el(0x55AB, b"\1") if deaf else b""))


def film_mkv(marks, scale=1000000):
    tr = el(MK.TRACKS, piste(1, 1) + piste(2, 0x11, "fre", "Full") + piste(3, 0x11, "eng", "SDH") + piste(4, 0x11, "fre", "Forcés", 1))
    info = el(MK.INFO, el(0x2AD7B1, num(scale)))
    cues = el(MK.CUES, b"".join(el(0xBB, el(0xB3, num(int(t * 1e9 / scale))) + el(0xB7, el(0xF7, bytes([k])))) for t, k in marks))
    seek = lambda at: el(MK.SEEKHEAD, el(MK.SEEK, el(MK.SEEK_ID, num(MK.CUES)) + el(MK.SEEK_AT, num(at))))
    body = info + tr + el(MK.CLUSTER, b"v" * 300000)
    return el(0x1A45DFA3, b"x" * 9) + el(MK.SEGMENT, seek(len(seek(0)) + len(body)) + body + cues)


M = [(t, 2) for t in range(100, 6000, 10)] + [(t, 3) for t in range(100, 6400, 10)] + [(50, 4)]
f = os.path.join(TMP, "film.mkv")
open(f, "wb").write(film_mkv(M))
pistes, lu = MK.lire_fichier(f, pause=0)
ok([(x["lang"], x["forced"], x["deaf"], len(x["at"])) for x in pistes] == [("fre", False, False, 590), ("eng", False, True, 630), ("fre", True, False, 1)]
   and pistes[0]["at"][:2] == [100.0, 110.0], "index : pistes et heures des répliques")
ok(lu < 400000 + os.path.getsize(f) - 300000, "index : seuls l'en-tête et l'index sont lus (%d octets)" % lu)
open(f, "wb").write(b"RIFF" * 90)
ok(MK.lire_fichier(f, pause=0)[0] == [], "fichier abîmé : rien, sans erreur")
open(f, "wb").write(film_mkv(M)[:400])
ok(MK.lire_fichier(f, pause=0)[0] == [], "fichier coupé : rien, sans erreur")
ok(MK.lire_fichier(os.path.join(TMP, "film.mp4"), pause=0) == ([], 0), "autre format : rien n'est ouvert")

# ------------------------------------------------------------------ 2. paquets de répliques et décision (heures de vrais films, sans leur nom)
L = charger("reperes_lib", REP + "/reperes_lib.py")
ok(L.best(pistes)["lang"] == "fre" and not L.best(pistes)["deaf"], "piste choisie : complète, sans malentendants, français d'abord")
talk = lambda *b: sorted(t for a, z, k in b for t in ([a + (z - a) * i / max(1, k - 1) for i in range(k)]))
body = lambda end: (60, end, 900)
A = talk(body(5530), (5680, 5701, 7), (6457, 6464, 3))
ok([(round(a), round(b)) for a, b, _ in L.groups(A, 5548, 6537)[1]] == [(5680, 5701), (6457, 6464)], "deux scènes cachées")
B = talk(body(9500), (9545, 9822, 79), (10137, 10142, 4))
e, g = L.groups(B, 9524, 10144)
ok(round(e) == 9822 and g == [], "générique annoncé trop tôt : la fin du dialogue le repousse, la signature est ignorée")
ok(L.groups(talk(body(8440), (8875, 8877, 2)), 8455, 8888)[1] == [], "film sans scène")
ok(round(L.guess(A, 6537)) == 5741, "début deviné quand personne ne l'a noté")
gen = lambda post=None: dict({"debut": 5548, "fin": 6537, "confiance": 0.95}, **({} if post is None else {"post_generique": post}))
d = L.decision_scene(A, False, gen(True), 6537, None)
ok(d["scene"] == "oui" and d["confiance"] >= L.SCENE_SEUIL and [s["debut"] for s in d["scenes"]] == [5668.0, 6445.0],
   "générique sûr + paroles après + images qui reviennent : heures publiées (bouton)")
d = L.decision_scene(A, False, gen(), 6537, True)
ok(d["confiance"] >= 0.9 and len(d["scenes"]) == 2, "générique sûr + TMDb le dit : heures publiées")
d = L.decision_scene(A, False, gen(), 6537, None)
ok(d["scene"] == "" and d["scenes"] == [], "paroles après le générique seulement : ni bouton ni mention (dans le doute, rien)")
d = L.decision_scene(A, False, None, 6537, None)
ok(d["scenes"] == [] and d["confiance"] < L.SCENE_SEUIL, "générique deviné sans témoin : aucun bouton")
d = L.decision_scene(A, False, {"debut": 5548, "post_generique": True}, 6537, None)
ok(d["scenes"] and d["scene"] == "oui", "générique d'image avec scènes revues : bouton")
d = L.decision_scene(A, True, gen(True), 6537, None)
ok(d["scene"] == "oui" and d["scenes"] == [], "piste pour malentendants : mention seule, sans bouton")
d = L.decision_scene(talk(body(5530)), False, gen(), 6537, True)
ok(d["scene"] == "oui" and d["scenes"] == [], "scène muette signalée par TMDb : mention seule")
d = L.decision_scene(talk(body(5530)), False, gen(False), 6537, False)
ok(d["scene"] == "non", "aucune parole, ni image, ni TMDb : « pas de scène »")
d = L.decision_scene(talk((60, 7000, 1100)), False, {"debut": 4600, "confiance": 0.9}, 7200, None)
ok(not d["scenes"], "heure d'une autre version du film : aucun bouton")
ok(L.decision_scene([], False, None, 6537, None) == {"scene": "", "scenes": [], "confiance": 0.0, "sure": False}, "sans sous-titres : rien")
ok(L.mots_scene([{"name": "after credits stinger"}]) is True and L.mots_scene([{"name": "war"}]) is False and L.mots_scene("x") is None,
   "mots-clés TMDb")

# ------------------------------------------------------------------ 3. station : calcul d'un film et publication (base temporaire)
# faux lib_commun et verrous : aucun secret lu, aucune box appelée
LC_LUS = []
sys.modules["lib_commun"] = types.SimpleNamespace(lire_env=lambda nom: LC_LUS.append(nom) or {}, box_absente=lambda: True,
                                                  kodi_rpc=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("box interdite")))
sys.modules["verrous"] = types.SimpleNamespace(sigterm=lambda: None)
C = charger("reperes_calcul", REP + "/reperes-calcul.py")
C.PUBLIE = os.path.join(TMP, "publie", "reperes.db")
C.NUIT["actif"] = False
reseau = []
C.urllib.request.urlopen = lambda *a, **k: reseau.append(a) or (_ for _ in ()).throw(OSError("réseau interdit dans l'essai"))
c = sqlite3.connect(":memory:")
C.base(c)
c.execute("INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid) VALUES (?,?,?,?,?,?,?,?,?)",
          ("/srv/media/library/Films/F (2020)/F.mkv", "film", "film:1", "F (2020)", 42, 1, 10, 10, 0))
chap = [{"debut": 0, "fin": 5548, "titre": "Film"}, {"debut": 5548, "fin": 6537, "titre": "End Credits"}]
c.execute("INSERT INTO analyse (chemin, taille, mtime, duree, info, image, etat, algo, scenes) VALUES (?,?,?,?,?,?,?,?,?)",
          ("/srv/media/library/Films/F (2020)/F.mkv", 10, 10, 6537.0, json.dumps({"chapitres": chap, "audio": 1}),
           json.dumps({"res": {"debut": 5550, "fin": 6537, "confiance": 0.8, "source": "image", "post_generique": True, "post_debut": 5680}}),
           "fait", C.VERSION_ALGO, json.dumps({"at": A, "deaf": False, "octets": 1})))
f0 = C.fichiers_de(c, "1=1")[0]
ok(not C.a_faire(c, f0), "film analysé avec son index : rien à relire")
c.execute("UPDATE analyse SET scenes=NULL")
ok(C.a_faire(c, f0), "film analysé AVANT le lot A : seul son index reste à lire")
c.execute("UPDATE analyse SET scenes=?", (json.dumps({"at": A, "deaf": False, "octets": 1}),))
C.calculer_film(c, f0)
C.publier(c)
p = sqlite3.connect(C.PUBLIE)
g = json.loads(p.execute("SELECT json FROM r").fetchone()[0])["generique_fin"]
ok(g["scene"] == "oui" and g["scenes"][0]["debut"] == 5668.0 and g["scene_confiance"] >= 0.8 and g["post_generique"] is True,
   "publication : mention et heures sûres dans generique_fin")
ok(reseau == [] and "tmdb.env" not in LC_LUS, "hors passe de nuit : aucune requête TMDb, clé jamais lue")
c.execute("UPDATE analyse SET scenes=?", (json.dumps({"at": A, "deaf": True, "octets": 1}),))
C.calculer_film(c, f0)
C.publier(c)
g = json.loads(sqlite3.connect(C.PUBLIE).execute("SELECT json FROM r").fetchone()[0])["generique_fin"]
ok(g["scene"] == "oui" and "scenes" not in g, "publication sous le seuil : mention seule, aucune heure")

# ------------------------------------------------------------------ 3 bis. index illisible : nouvel essai après 3 jours, 3 essais au plus
ok(C.scenes_a_relire(None) and not C.scenes_a_relire(json.dumps({"at": [1.0], "deaf": False})), "jamais lu : à lire ; lu : jamais relu")
JOUR = 86400
ok(not C.scenes_a_relire(json.dumps({"erreur": "x", "essais": 1, "quand": 1000}), 1000 + 2 * JOUR)
   and C.scenes_a_relire(json.dumps({"erreur": "x", "essais": 1, "quand": 1000}), 1000 + 3 * JOUR), "erreur : pas avant 3 jours, puis nouvel essai")
ok(not C.scenes_a_relire(json.dumps({"erreur": "x", "essais": 3, "quand": 0, "abandon": True}), 10 * JOUR), "abandon : plus jamais relu")
ok(C.scenes_a_relire(json.dumps({"erreur": "x"}), 10 * JOUR), "erreur gardée par l'ancienne version (sans compte) : un nouvel essai")
LUES = []
def cues_casse(p):
    LUES.append(p)
    raise C.R.LectureErreur("index illisible : essai")
vrai_cues, C.R.cues = C.R.cues, cues_casse
CH = "/srv/media/library/Films/G (2021)/G.mkv"
c.execute("INSERT INTO fichier (chemin, genre, serie, titre, tmdb, radarr, taille, mtime, debrid) VALUES (?,?,?,?,?,?,?,?,?)",
          (CH, "film", "film:3", "G (2021)", 43, 3, 10, 10, 0))
c.execute("INSERT INTO analyse (chemin, taille, mtime, duree, info, image, etat, algo, scenes) VALUES (?,?,?,?,?,?,?,?,?)",
          (CH, 10, 10, 6000.0, json.dumps({"chapitres": [], "audio": 1}), json.dumps({"res": None}), "fait", C.VERSION_ALGO, None))
fg = C.fichiers_de(c, "chemin=?", (CH,))[0]
budget = C.Budget(c, None, None, attendre=False)
budget.derniere_verif = 1e18                              # aucune question à la box pendant l'essai
vieillir = lambda: c.execute("UPDATE analyse SET scenes=json_set(scenes, '$.quand', json_extract(scenes, '$.quand') - ?) WHERE chemin=?", (3 * JOUR + 1, CH))
lire = lambda: json.loads(c.execute("SELECT scenes FROM analyse WHERE chemin=?", (CH,)).fetchone()[0])
ok(C.a_faire(c, fg), "film jamais lu : à lire")
C.analyser_fichier(c, fg, budget)
ok(lire()["essais"] == 1 and not lire()["abandon"] and lire()["erreur"] and len(LUES) == 1, "1er échec : gardé avec le compte et l'heure")
ok(not C.a_faire(c, fg), "moins de 3 jours après : pas de nouvel essai")
vieillir()
ok(C.a_faire(c, fg), "3 jours après : nouvel essai")
C.analyser_fichier(c, fg, budget)
vieillir()
C.analyser_fichier(c, fg, budget)
ok(lire()["essais"] == 3 and lire()["abandon"] is True and len(LUES) == 3, "3e échec : abandon")
ok(any("abandon" in t for (t,) in c.execute("SELECT texte FROM journal")), "abandon noté au journal de la base")
vieillir()
ok(not C.a_faire(c, fg) and (C.analyser_fichier(c, fg, budget) or True) and len(LUES) == 3, "après l'abandon : plus jamais relu")
C.R.cues = vrai_cues
c.execute("DELETE FROM fichier WHERE chemin=?", (CH,))
c.execute("DELETE FROM analyse WHERE chemin=?", (CH,))

# ------------------------------------------------------------------ 4. API : le champ passe tel quel (reperes.py inchangé)
os.environ["REPERES_DATA"] = os.path.dirname(C.PUBLIE)
C.NUIT["actif"] = False
c.execute("UPDATE analyse SET scenes=?", (json.dumps({"at": A, "deaf": False, "octets": 1}),))
C.calculer_film(c, f0)
C.publier(c)
API = charger("reperes_api", R + "/config/demandes/app/reperes.py")
x = API.chercher(API.con(), {"chemin": ["smb://%s/media/Films/F (2020)/F.mkv" % HOTE]})
v = API.vue(x)["reperes"]["generique_fin"]
ok(v.get("scenes") and v.get("scene") == "oui", "API : scene et scenes transmis à la box sans changer reperes.py")

# ------------------------------------------------------------------ 5. add-on : faux Kodi minimal
class E:
    t = 0.0
    duree = 6537.0
    seeks, notes, journal, reglages, profil, plein = [], [], [], {}, "home", True


class Player:
    def __init__(self, *a): pass
    def isPlayingVideo(self): return True
    def getTime(self): return E.t
    def getTotalTime(self): return E.duree
    def getPlayingFile(self): return "smb://%s/media/Films/F (2020)/F.mkv" % HOTE
    def seekTime(self, t): E.seeks.append(t)


def condition(c):
    return E.plein if c == "Window.IsActive(fullscreenvideo)" else False


class Monitor:
    def abortRequested(self): return False
    def waitForAbort(self, t=0): return False


class Dlg:
    def __init__(self, *a): self.p = {}
    def setProperty(self, k, v): self.p[k] = v
    def getProperty(self, k): return self.p.get(k, "")
    def setFocusId(self, i): pass
    def show(self): E.affiches.append(dict(self.p))
    def close(self): pass


class Dialog:
    def notification(self, *a): E.notes.append(a[1])
    def select(self, *a): return 2


def module(nom, **k):
    m = types.ModuleType(nom)
    m.__dict__.update(k)
    sys.modules[nom] = m


module("xbmc", Player=Player, Monitor=Monitor,
       getCondVisibility=condition, executeJSONRPC=lambda t: '{"result": {}}', executebuiltin=lambda c: None, log=lambda m, l=1: E.journal.append(m),
       getInfoLabel=lambda k: E.profil if k == "System.ProfileName" else "1", LOGINFO=1, LOGWARNING=2, LOGDEBUG=0, LOGERROR=3)
module("xbmcaddon", Addon=lambda i=None: types.SimpleNamespace(getSetting=lambda k: E.reglages.get(k, ""), getAddonInfo=lambda k: ""))
module("xbmcgui", WindowXMLDialog=Dlg, Dialog=Dialog, Window=lambda i=0: types.SimpleNamespace(getProperty=lambda k: "", setProperty=lambda k, v: None),
       NOTIFICATION_INFO=0, NOTIFICATION_WARNING=1)
module("xbmcvfs", translatePath=lambda p: os.path.join(TMP, "kodi", p.split("://", 1)[-1]), exists=lambda p: True)
sys.path.insert(0, AD + "/resources/lib")
S = charger("saut", AD + "/resources/lib/saut.py")
SV = charger("service_reperes", AD + "/service.py")

rep = {"generique_fin": {"debut": 5548, "fin": 6537, "confiance": 0.95, "post_generique": True, "scene": "oui", "scene_confiance": 0.85,
                         "scenes": [{"debut": 5668.0, "fin": 5701.0}, {"debut": 6445.0, "fin": 6464.0}]}}
sc = S.scenes_sures(rep, 6537)
ok([(round(a), round(b), c_) for a, b, c_ in sc] == [(5560, 5648, 5668.0), (5709, 6425, 6445.0)], "fenêtres des scènes")
ok([k for k, _, _ in S.fenetres(rep, 6537)] == ["generique_fin", "scene:0", "scene:1"] and S.fenetres(rep, 6537)[0][2] == 5560,
   "le bouton du générique s'arrête où commence la première scène")
ok([S.repere_actif(rep, t, 6537) for t in (5550, 5600, 5660, 5800, 6430, 6500)] == ["generique_fin", "scene:0", None, "scene:1", None, None],
   "un seul bouton à la fois, plus rien 20 s avant la scène")
ok(abs(S.attente(rep, 5550, 6537) - 10.0) < 0.01, "le fil dort jusqu'à la fenêtre de la scène (aucune boucle)")
for bad in ({"scene_confiance": 0.7}, {"scene_confiance": "0.9"}, {"scene_confiance": None}, {"scenes": [{"debut": "x", "fin": 1}]},
            {"scenes": [{"debut": 100, "fin": 200}]}, {"scenes": "5668"}, {"scenes": [{"debut": 9000, "fin": 9100}]}):
    r2 = {"generique_fin": dict(rep["generique_fin"], **bad)}
    ok(S.scenes_sures(r2, 6537) == [] and [k for k, _, _ in S.fenetres(r2, 6537)] == ["generique_fin"], "valeur douteuse %s : aucun bouton" % bad)
sans = {"generique_fin": {"debut": 5548, "fin": 6537, "confiance": 0.95}}
ok(S.fenetres(sans, 6537) == [("generique_fin", 5547.0, 6535.0)], "champ absent : comportement d'avant, aucun bouton de scène")
ok(S.offre_fin("film", {}, False, True, "oui") == {"action": "note", "texte": "Scène après le générique : reste jusqu'au bout"},
   "rien d'autre à proposer : la mention seule, en notification")
o = S.offre_fin("film", {"saga": {"etat": "dans_mediatheque", "kodi": 3, "titre": "Suite"}}, False, False, "non")
ok(o["detail"].endswith("pas de scène après le générique"), "« Film suivant » porte la mention")
o = S.offre_fin("film", {"suggestions": [{"kodi": 9, "titre": "Adulte"}]}, True, False, "oui")
ok(o == {"action": "note", "texte": "Scène après le générique : reste jusqu'au bout"}, "profil Enfants : aucune suggestion, aucun autre titre")
ok(S.offre_fin("ep", {}, False, False, "oui") is None, "épisode : pas de mention de scène")


def moteur(rep_, auto=""):
    E.reglages = {"auto": auto}
    E.seeks, E.notes, E.affiches = [], [], []
    m = SV.Moteur()
    m.rep, m.genre, m.fichier, m.offre = json.loads(json.dumps(rep_)), "film", "f", None
    return m


m = moteur(rep, auto="true")
E.t = 5600
m.tick(E.t, E.duree)
ok(m.fenetre is not None and E.affiches[-1]["Bouton"] == "Aller à la scène ▶" and not E.seeks, "bouton affiché, jamais automatique (même « auto » vrai)")
m.agir()
ok(E.seeks == [5668.0] and m.fenetre is None, "OK : saut juste avant la scène")
m = moteur(rep)
m.tick(5600, E.duree)
m.menu()
ok(not E.seeks and m.fenetre is None and not E.notes, "menu sur la scène : le bouton se ferme, rien n'est signalé")
E.plein = False
m = moteur(rep)
ok(m.tick(5600, E.duree) == SV.INTERFACE_S and m.fenetre is None, "vidéo derrière l'interface : pas de bouton, relu plus tard")
E.plein = True
r3 = {"generique_fin": dict(rep["generique_fin"], scene_confiance=0.6)}
m = moteur(r3)
m.tick(5600, E.duree)
ok(m.fenetre is None and not E.affiches, "heure peu sûre : aucun bouton")
E.profil = "Enfants"
m = moteur(rep)
m.enfants = True
m.tick(5600, E.duree)
ok(m.fenetre is not None and E.affiches[-1]["Detail"] == "Scène après le générique", "profil Enfants : la scène de son propre film reste proposée")
E.profil = "home"
print("scène cachée : %d vérifications, toutes vertes" % n)
