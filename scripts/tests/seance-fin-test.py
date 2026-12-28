#!/usr/bin/env python3
"""Essais hors Kodi de service.seance.cinema 1.3.0 (carton avec heure de fin, « Séance » à la demande) et de l'entrée du menu d'actions.
Les modules xbmc sont simulés, le VRAI code du kit est exécuté (main.py, service.py, seance_*.py). Aucun accès à la box ni au réseau.
usage : python3 -I scripts/tests/seance-fin-test.py [dossier du kit]   (code 0 = tout passe)"""
import calendar, importlib.util, json, os, re, runpy, shutil, sys, tempfile, time, types
import xml.etree.ElementTree as ET
KIT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "plan", "am6b", "kit"))
AD = os.path.join(KIT, "service.seance.cinema")
sys.dont_write_bytecode = True
os.environ["TZ"] = "Europe/Paris"; time.tzset()
TMP = tempfile.mkdtemp(prefix="seance-fin-"); VITESSE = 40.0


class E:                                                    # état du faux Kodi, remis à neuf par cas()
    pass


def neuf(**kw):
    E.props, E.rpc, E.builtins, E.joue, E.notifs, E.cartons, E.selects, E.ordre = {}, [], [], [], [], [], [], []
    E.video = False; E.profil = "home"; E.reglages = {}; E.appuis = []; E.choix = []; E.station = [True]; E.dialog_casse = False
    E.films = {7: film(7)}; E.liste = []; E.pos = 0; E.temps = 0; E.fichier = ""; E.sauts = []; E.pendant = None; E.infos = {}
    for f in ("etat.json", "manifeste.json"):
        if os.path.exists(TMP + "/" + f): os.remove(TMP + "/" + f)
    for k, v in kw.items(): setattr(E, k, v)


def film(i, **kw):
    d = {"movieid": i, "title": "Dune", "file": "smb://h/media/Dune (2021)/Dune.mkv", "runtime": 9300, "resume": {"position": 0, "total": 0},
         "streamdetails": {"video": [{"duration": 9300, "width": 3840, "hdrtype": "dolbyvision"}], "audio": [{"codec": "truehd_atmos"}]},
         "art": {"fanart": "image://f"}, "uniqueid": {"tmdb": "438631"}}
    d.update(kw); return d


# ------------------------------------------------------------------ faux modules
class ListItem:
    def __init__(self, label="", label2="", path="", offscreen=False): self.label, self.path, self.p, self.tag = label, path, {}, {}
    def getVideoInfoTag(self):
        li = self
        class T:
            def __getattr__(s, n): return lambda *a: li.tag.__setitem__(n, a[0] if a else None)
        return T()
    def setProperty(self, k, v): self.p[k] = v
    def setArt(self, a): pass
    def setContentLookup(self, b): pass
class PlayList:
    def __init__(self, i): pass
    def clear(self): E.liste.clear(); E.ordre.append("clear")
    def unshuffle(self): pass
    def add(self, u, li=None): E.liste.append((u, li))
    def size(self): return len(E.liste)
    def getposition(self): return E.pos
class Player:
    def play(self, x=None, li=None): E.joue.append(list(E.liste)); E.ordre.append("play")
    def isPlaying(self): return E.video
    def isPlayingVideo(self): return E.video
    def getPlayingFile(self): return E.fichier
    def getTotalTime(self): return 9300
    def getTime(self): return E.temps
    def seekTime(self, t): E.sauts.append(t)
    def stop(self): pass
class Monitor:
    def waitForAbort(self, t=0): time.sleep(t / VITESSE); return False
    def abortRequested(self): return False
def condition(c):
    if c in ("Player.HasVideo", "Player.HasMedia"): return E.video
    return bool(E.infos.get(c))
def rpc(t):
    q = json.loads(t); m, p = q["method"], q["params"]; E.rpc.append((m, p)); r = {}
    if m == "VideoLibrary.GetMovieDetails":
        r = {"moviedetails": E.films[p["movieid"]]} if p["movieid"] in E.films else {}
    elif m == "VideoLibrary.GetMovies": r = {"movies": [f for f in E.films.values() if f["title"] == p["filter"]["value"]]}
    elif m == "VideoLibrary.GetEpisodeDetails": r = {"episodedetails": {"file": "smb://h/e.mkv", "resume": {"position": 0}, "title": "Pilote", "showtitle": "Série"}}
    elif m == "Playlist.Add": E.liste.append((p["item"], None))
    elif m == "Player.Open": E.ordre.append("open")
    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": r})
class Window:
    def __init__(self, i=0): pass
    def setProperty(self, k, v): E.props[k] = v
    def getProperty(self, k): return E.props.get(k, "")
    def clearProperty(self, k): E.props.pop(k, None)
class Action:
    def __init__(self, i): self.i = i
    def getId(self): return self.i
class WindowXMLDialog:
    """doModal : onInit puis les appuis prévus [(secondes, action)] ; « ferme » = Kodi ferme la fenêtre."""
    def __init__(self, xml, dossier, *a):
        if E.dialog_casse: raise RuntimeError("fenêtre impossible")
        assert os.path.isfile(os.path.join(dossier, "resources/skins/default/1080i", xml)), "XML introuvable"
        self.w, self.ouvert, self.reste, self.pct = {}, True, [], []
    def setProperty(self, k, v):
        self.w[k] = v
        if k == "Reste": self.reste.append(v)
    def getProperty(self, k): return self.w.get(k, "")
    def setFocusId(self, i): pass
    def getControl(self, i):
        assert i == 20; c = self
        class P:
            def setPercent(s, v): c.pct.append(v)
        return P()
    def close(self): self.ouvert = False
    def show(self): pass
    def doModal(self):
        E.cartons.append(self); t = time.monotonic(); self.onInit(); ap = list(E.appuis)
        if E.pendant: E.pendant()
        while self.ouvert:
            s = (time.monotonic() - t) * VITESSE
            assert s < 60, "carton jamais fermé"
            while ap and s >= ap[0][0] and self.ouvert:
                a = ap.pop(0)[1]
                if a == "ferme": self.ouvert = False
                elif a == "video": E.video = True
                else: self.onAction(Action(a))
            time.sleep(0.001)
        self.duree_affichee = (time.monotonic() - t) * VITESSE
class Dialog:
    def select(self, t, l, **k): E.selects.append((t, list(l))); return E.choix.pop(0) if E.choix else -1
    def notification(self, *a): E.notifs.append(a[1])
class Addon:
    def __init__(self, i=None): self.i = i
    def getSettingBool(self, k): return E.reglages.get(k, DEF[k])
    def getSettingInt(self, k): return E.reglages.get(k, DEF[k])
    def getSetting(self, k): return "/inexistant/" if k == "dossier_local" else ""
    def getAddonInfo(self, k): return ""
DEF = {}
for s in ET.parse(AD + "/resources/settings.xml").iter("setting"):
    d = s.findtext("default"); DEF[s.get("id")] = {"boolean": lambda x: x == "true", "integer": lambda x: int(x)}.get(s.get("type"), str)(d) if d is not None else None

def builtin(c, attendre=False): E.builtins.append(c); E.ordre.append(c.split("(")[0])
xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, PLAYLIST_VIDEO=1, log=lambda *a: None, executebuiltin=builtin, executeJSONRPC=rpc, getCondVisibility=condition,
                             getInfoLabel=lambda k: E.profil if k == "System.ProfileName" else E.infos.get(k, ""), PlayList=PlayList, Player=Player, Monitor=Monitor, sleep=lambda ms: None)
sys.modules.update(xbmc=xbmc, xbmcgui=types.SimpleNamespace(ListItem=ListItem, Window=Window, WindowXMLDialog=WindowXMLDialog, Dialog=Dialog),
                   xbmcvfs=types.SimpleNamespace(translatePath=lambda p: TMP + "/", exists=lambda p: p.startswith("smb://")), xbmcaddon=types.SimpleNamespace(Addon=Addon), xbmcplugin=types.SimpleNamespace())
sys.path.insert(0, AD + "/resources/lib")
import seance_commun as C, seance_carton as K, seance_fin as F, seance_liste as S      # noqa: E402,E401
K.time = types.SimpleNamespace(monotonic=lambda: time.monotonic() * VITESSE, time=time.time)
C.station_joignable = lambda m, d=0: E.station.pop(0) if len(E.station) > 1 else E.station[0]

n = 0
def ok(c, m):
    global n
    n += 1
    if not c:
        print("ÉCHEC :", m, flush=True); shutil.rmtree(TMP, ignore_errors=True); os._exit(1)

def manifeste(nb=2, **kw):
    mer = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    m = {"semaine": "2026-S52", "mercredi": mer, "_recu": time.time(), "clips": {k: {"chemin_smb": "smb://h/media/seance/clips/%s.mkv" % k} for k in ("ouverture", "annonce", "intro_neutre", "intro_dv_atmos")},
         "demos": [], "items": [{"type": "movie", "tmdb_id": 100 + i, "titre": "BA%d" % i, "duree_s": 100, "chemin_smb": "smb://h/media/seance/%d.mkv" % i} for i in range(nb)]}
    m.update(kw); return m

E.jour = {"jour": time.localtime().tm_wday}
def lancer(q, m=None, **kw):
    r = dict({"jour": 2}, **kw.pop("reglages", {})); neuf(reglages=r, **kw)
    if m is not False: json.dump(m or manifeste(), open(TMP + "/manifeste.json", "w"))
    sys.argv = ["plugin://service.seance.cinema/", "-1", "?" + q]
    runpy.run_path(AD + "/main.py", run_name="__main__")
def vue(): return json.load(open(TMP + "/etat.json")).get("semaine_vue") if os.path.exists(TMP + "/etat.json") else None
def ouvertures(): return [p for m, p in E.rpc if m == "Player.Open"]
OK, RETOUR, STOP = 7, 92, 13

# ------------------------------------------------------------------ 1. calcul de l'heure
T = lambda *a: calendar.timegm(a + (0, 0, 0))               # heure UTC
D = [{"genre": "ouverture"}, {"genre": "bande", "x": {"duree_s": 100}}, {"genre": "bande", "x": {}}, {"genre": "annonce"}, {"genre": "intro", "clip": "intro_dv_atmos"}, {"genre": "film"}]
ok(F.avant_film(D, {}) == 5 + 100 + 120 + 6 + 110, "cartons, bandes-annonces (durée absente = 120 s) et intro comptés")
ok(F.avant_film([D[4]], {"demos": [{"roles": ["intro-dv-atmos"], "duree_s": 63.5}]}) == 63.5, "durée de l'intro lue dans le catalogue")
ok(F.heure(T(2026, 12, 27, 19, 0), 3600) == "21 h 00", "heure simple")
ok(F.heure(T(2026, 12, 27, 19, 0), 3601) == "21 h 01", "minute entamée = minute suivante")
ok(F.heure(T(2026, 12, 27, 22, 30), 3600) == "0 h 30 (demain)", "passage de minuit")
ok(F.heure(T(2026, 12, 31, 22, 30), 3600) == "0 h 30 (demain)", "passage de l'année")
ok(F.heure(T(2026, 12, 27, 23, 30), 3600) == "1 h 30", "après minuit : pas de « demain »")
ok(F.heure(T(2027, 3, 28, 0, 30), 3600) == "3 h 30 (heure d'été)", "nuit du passage à l'heure d'été")
ok(F.heure(T(2026, 10, 24, 23, 30), 7200) == "2 h 30 (heure d'hiver)", "nuit du passage à l'heure d'hiver")
fin, det = F.textes(T(2026, 12, 27, 19, 0), 8, D, {}, 7200)
ok(fin == "Fin vers 22 h 06" and det == "2 bandes-annonces · intro Dolby Atmos · film de 2 h 00", "textes : %s / %s" % (fin, det))
ok(F.textes(T(2026, 12, 27, 19, 0), 0, [], {}, 7200, 3600) == ("Fin vers 21 h 00", "film de 2 h 00 · reprise à 1 h 00"), "reprise : seul le reste du film est compté")
fin, det = F.textes(T(2026, 12, 27, 19, 0), 8, D, {}, 0)
ok(fin == "Début du film vers 20 h 06" and "durée inconnue" in det, "durée inconnue : jamais de fin inventée")
ok(F.duree_film({"runtime": 0, "streamdetails": {"video": [{"duration": 5400}]}}) == 5400 and F.duree_film({"resume": {"total": 60}}) == 60 and F.duree_film({"runtime": "x"}) == 0 and F.duree_film({}) == 0, "durée : replis")
v = [{"file": "smb://h/A/A.2160p.WEB-DL.mkv"}, {"file": "smb://h/A - Version IMAX/A.IMAX.WEB-DL.mkv"}, {"file": "smb://h/A/A.2160p.Remux.mkv"}, {"file": "smb://h/A/A.Extended.WEB.mkv"}]
ok([v.index(x) for x in F.classer(v)] == [2, 1, 3, 0], "versions : remux, IMAX, longue, cinéma")
ok(not F.edition("smb://h/Maximal/Maximal.mkv")["imax"], "« Maximal » n'est pas IMAX")

# ------------------------------------------------------------------ 2. séance de la semaine (action=film)
lancer("action=film&movieid=7", appuis=[(2, OK)])
ok(len(E.joue) == 1 and len(E.joue[0]) == 6 and E.joue[0][-1][0] == {"movieid": 7}, "semaine : [ouverture, 2 BA, annonce, intro, film] : %s" % [x[0] for x in E.liste])
c = E.cartons[0]
ok(c.w["Titre"] == "Dune" and re.fullmatch(r"Fin vers \d+ h \d\d( \(.*\))?", c.w["Fin"]) and "film de 2 h 35" in c.w["Detail"], "carton : %s" % c.w)
ok(1.9 < c.duree_affichee < 5, "OK commence tout de suite (%.1f s)" % c.duree_affichee)
ok(vue() == "2026-S52" and E.props["SeanceCinema.Mode"] == "film" and E.props["SeanceCinema.N"] == "5" and json.loads(E.props["SeanceCinema.Film"])["movieid"] == 7, "état et consignes au service")
ok(E.ordre.index("Dialog.Close") < E.ordre.index("play") and "SeanceCinema.Carton" not in E.props, "carton refermé et témoin retiré")
lancer("action=film&movieid=7")
ok(len(E.joue) == 1 and 7.5 < E.cartons[0].duree_affichee < 14, "sans appui : départ au bout de 8 s")
ok(E.cartons[0].reste[0] == "Début dans 8 s" and "Début dans 1 s" in E.cartons[0].reste and E.cartons[0].pct[0] > E.cartons[0].pct[-1], "compte à rebours affiché")
for a in (RETOUR, STOP):
    lancer("action=film&movieid=7", appuis=[(2, a)])
    ok(not E.joue and not ouvertures() and vue() is None and not E.liste and "SeanceCinema.Mode" not in E.props, "Retour / Stop : rien lancé, séance toujours à voir")
lancer("action=film&movieid=7", appuis=[(0.1, OK), (3, RETOUR)])
ok(not E.joue, "double appui sur Lecture : le carton n'est pas sauté")
lancer("action=film&movieid=7", appuis=[(2, "video")])
ok(not E.joue and not ouvertures() and vue() is None and E.liste, "lecture lancée du téléphone pendant le carton : on la laisse")
lancer("action=film&movieid=7", appuis=[(3, "ferme")]); ok(not E.joue, "accueil / fermeture par Kodi : rien lancé")
lancer("action=film&movieid=7", appuis=[(0.05, "ferme")]); ok(len(E.joue) == 1, "carton fermé aussitôt par un incident : la séance part")
lancer("action=film&movieid=7", dialog_casse=True); ok(len(E.joue) == 1 and vue(), "fenêtre impossible : séance comme avant")
lancer("action=film&movieid=7", reglages={"carton": False}); ok(len(E.joue) == 1 and not E.cartons, "carton coupé : déroulement d'avant")
lancer("action=film&movieid=7", station=[True, False], appuis=[(2, OK)])
ok(not E.joue and len(ouvertures()) == 1 and vue() is None, "station perdue pendant le carton : film direct, séance à voir")
lancer("action=film&movieid=7", station=[False]); ok(not E.cartons and len(ouvertures()) == 1, "station éteinte : film direct, sans carton (comme avant)")
lancer("action=film&movieid=7", films={7: film(7, resume={"position": 600, "total": 9300})})
ok(not E.cartons and not E.joue and ouvertures()[0]["options"]["resume"] is True, "reprise par Lecture : jamais de séance (comme avant)")
lancer("action=film&movieid=7", profil="Enfants"); ok(not E.cartons and not E.joue and len(ouvertures()) == 1, "Enfants : film direct")
lancer("action=film&movieid=7", films={7: film(7, runtime=0, streamdetails={})}, appuis=[(2, OK)])
ok(E.cartons[0].w["Fin"].startswith("Début du film vers") and len(E.joue) == 1, "durée inconnue : la séance se lance quand même")
lancer("action=episode&episodeid=3"); ok(not E.cartons and len(E.joue) == 1 and E.joue[0][-1][0] == {"episodeid": 3}, "épisode : séance d'avant, sans carton")
json_avant = json.dumps(manifeste())
neuf(reglages={"jour": 2}, props={"SeanceCinema.Carton": str(time.time())}); open(TMP + "/manifeste.json", "w").write(json_avant)
runpy.run_path(AD + "/main.py", run_name="__main__") if sys.argv.__setitem__(2, "?action=film&movieid=7") is None else None
ok(not E.builtins and not E.joue and not E.liste, "second appui, carton ouvert : ignoré sans le fermer")

# ------------------------------------------------------------------ 3. « Séance » à la demande
def deja(): json.dump({"semaine_vue": "2026-S52", "vue_le": 1}, open(TMP + "/etat.json", "w"))
lancer("action=seance&movieid=7", appuis=[(2, OK)]); ok(len(E.joue) == 1 and len(E.joue[0]) == 6 and vue() == "2026-S52", "à la demande, séance due : jouée et notée vue")
neuf(appuis=[(2, OK)], reglages={"jour": 2}); deja(); json.dump(manifeste(), open(TMP + "/manifeste.json", "w")); runpy.run_path(AD + "/main.py", run_name="__main__")
ok(len(E.joue) == 1 and json.load(open(TMP + "/etat.json"))["vue_le"] == 1, "à la demande, séance déjà vue : jouée, état intact")
lancer("action=seance&movieid=7", appuis=[(2, RETOUR)]); ok(not E.joue and not ouvertures() and vue() is None, "annulation à la demande")
R = {7: film(7, resume={"position": 4320.5, "total": 9300})}
lancer("action=seance&movieid=7", films=R, choix=[0], appuis=[(2, OK)])
f = E.joue[0][-1]
ok(E.selects[0][1] == ["Reprendre à 1 h 12", "Depuis le début"] and f[0] == R[7]["file"] and f[1].p["StartOffset"] == "4320.5" and f[1].tag["setDbId"] == 7, "reprise : élément à la bonne position")
ok("reprise à 1 h 12" in E.cartons[0].w["Detail"] and json.loads(E.props["SeanceCinema.Film"])["reprise"] == 4320.5, "reprise annoncée et confiée au service")
lancer("action=seance&movieid=7", films=R, choix=[1], appuis=[(2, OK)]); ok(E.joue[0][-1][0] == {"movieid": 7} and "reprise" not in E.cartons[0].w["Detail"], "depuis le début")
lancer("action=seance&movieid=7", films=R, choix=[-1]); ok(not E.cartons and not E.joue and not E.builtins, "Retour sur la question : rien, la fiche reste")
lancer("action=seance&movieid=7", films=R, choix=[0], station=[False], appuis=[(2, OK)])
ok(not E.joue and ouvertures()[0]["options"]["resume"] is True and E.notifs, "station éteinte : film seul, à la bonne position, et on le dit")
lancer("action=seance&movieid=7", station=[True, False], appuis=[(2, OK)]); ok(not E.joue and len(ouvertures()) == 1 and vue() is None, "station perdue pendant le carton : film seul")
V = {7: film(7), 8: film(8, file="smb://h/media/Dune - Version IMAX/Dune.IMAX.mkv", runtime=9600), 9: film(9, uniqueid={"tmdb": "841"}, file="smb://h/Dune (1984).mkv")}
lancer("action=seance&movieid=7", films=V, choix=[0], appuis=[(2, OK)])
ok(len(E.selects[0][1]) == 2 and E.selects[0][1][0].startswith("IMAX") and E.joue[0][-1][0] == {"movieid": 8} and "film de 2 h 40" in E.cartons[0].w["Detail"], "versions : IMAX en tête, l'homonyme écarté, durée de la version choisie")
lancer("action=seance&movieid=7", films=V, choix=[-1]); ok(not E.joue and not E.cartons, "Retour sur les versions : rien")
lancer("action=seance&movieid=7", profil="Enfants"); ok(not E.cartons and not E.joue and len(ouvertures()) == 1, "Enfants : jamais de séance, le film")
lancer("action=seance&movieid=99"); ok(E.notifs == ["Titre introuvable"] and not E.joue, "film disparu")
lancer("action=seance&movieid=7", m=False, station=[False], appuis=[(2, OK)]); ok(len(ouvertures()) == 1, "jamais de manifeste : le film se lance")
m = manifeste(3); m["items"][0]["tmdb_id"] = 438631
lancer("action=seance&movieid=7", m=m, appuis=[(2, OK)]); ok(len(E.joue[0]) == 6, "la bande-annonce du film choisi est écartée")
lancer("action=jouer"); ok(len(E.joue) == 1 and not E.cartons and E.props["SeanceCinema.Mode"] == "libre" and len(E.joue[0]) == 3, "« Séance de la semaine » de l'accueil : inchangée, sans carton")

# ------------------------------------------------------------------ 4. service
neuf(); sp = importlib.util.spec_from_file_location("svc", AD + "/service.py"); svc = importlib.util.module_from_spec(sp); sp.loader.exec_module(svc)
def pose(age, **f):
    neuf(reglages={"interception": False}); E.props.update({"SeanceCinema.Mode": "film", "SeanceCinema.N": "2", "SeanceCinema.Pose": str(time.time() - age),
        "SeanceCinema.Film": json.dumps(dict({"movieid": 7, "file": "smb://f", "titre": "Dune"}, **f)), "SeanceCinema.Desc": "[]"})
    m = svc.Moteur(); m.onPlayBackStarted(); return m
m = pose(5); ok(m.etat == "seance" and m.n_avant == 2, "le service prend la séance en charge")
m.lancer_film(); ok(ouvertures()[0]["options"]["resume"] is False, "séance passée : film depuis le début")
m = pose(200); ok(m.etat is None and "SeanceCinema.Mode" not in E.props, "coupure avant le départ : consigne périmée oubliée")
m = pose(5, reprise=4320.0); m.lancer_film(); ok(ouvertures()[0]["options"]["resume"] is True, "Stop pendant la séance d'un film entamé : reprise")
for temps, attendu in ((5, [4320.0]), (4322, [])):
    m = pose(5, reprise=4320.0); E.pos = 2; m.suivre(); ok(m.etat is None and m.a_reprendre, "film atteint")
    E.video, E.fichier, E.temps = True, "smb://f", temps; m.surveiller(None); ok(not E.sauts, "on laisse 3 s à Kodi")
    m.a_reprendre = m.a_reprendre[:2] + (time.time() - 4,); m.surveiller(None); m.surveiller(None); ok(E.sauts == attendu, "filet de reprise (%s)" % temps)
m = pose(5, reprise=4320.0); E.pos = 2; m.suivre(); E.video, E.fichier = True, "smb://autre"; m.a_reprendre = m.a_reprendre[:2] + (time.time() - 40,); m.surveiller(None)
ok(not E.sauts and m.a_reprendre is None, "autre lecture : jamais de saut")

# ------------------------------------------------------------------ 5. menus, fenêtre, réglages
sys.modules["demandes_api"] = types.SimpleNamespace(Erreur=Exception, appeler=lambda *a, **k: {})
sp = importlib.util.spec_from_file_location("act", KIT + "/plugin.video.mes.demandes/actions.py"); act = importlib.util.module_from_spec(sp); sp.loader.exec_module(act)
def menu(t, visible): neuf(infos={"ListItem.DBType": t, "ListItem.DBID": "7", act.COND["seance"]: visible}); return dict(act.entrees())
ok(menu("movie", True).get("Séance") == "RunPlugin(plugin://service.seance.cinema/?action=seance&movieid=7)", "menu d'actions : entrée Séance")
ok("Séance" not in menu("movie", False) and "ListItem.DBType,movie" in act.COND["seance"], "pas de Séance hors film ou en profil Enfants")
ok("ProfileName,enfant" in act.COND["seance"] and "ProfileName,kids" in act.COND["seance"], "condition : jamais en Enfants")
neuf(); sys.listitem = types.SimpleNamespace(getVideoInfoTag=lambda: types.SimpleNamespace(getDbId=lambda: 7)); runpy.run_path(AD + "/contexte.py")
ok(E.builtins == ["RunPlugin(plugin://service.seance.cinema/?action=seance&movieid=7)"], "menu contextuel natif")
r = ET.parse(AD + "/resources/skins/default/1080i/seance-carton.xml").getroot()
ok({x.text for x in r.iter("font")} <= {"font13", "font14", "font45", "font60"}, "polices communes à tous les skins")
im = {x.text for t in ("texture", "texturebg", "midtexture", "texturefocus", "texturenofocus") for x in r.iter(t)} - {"$INFO[Window.Property(Fond)]"}
ok(im and all(os.path.isfile(AD + "/resources/skins/default/media/" + x) for x in im), "images fournies par l'add-on")
ok({x.get("id") for x in r.iter("control")} >= {"10", "20"} and not list(r.iter("include")), "bouton, barre, aucun include du skin")
ids = set(re.findall(r'(?:label|help)="(\d+)"', open(AD + "/resources/settings.xml").read())) | {ET.parse(AD + "/addon.xml").find(".//item/label").text}
for l in ("fr_fr", "en_gb"): ok(ids <= set(re.findall(r'msgctxt "#(\d+)"', open(AD + "/resources/language/resource.language.%s/strings.po" % l, encoding="utf-8").read())), "textes présents (%s)" % l)
shutil.rmtree(TMP, ignore_errors=True)
print("seance-fin : %d contrôles, tout passe" % n)
