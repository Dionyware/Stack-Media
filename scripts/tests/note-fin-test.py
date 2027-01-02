#!/usr/bin/env python3
"""Essais hors Kodi de la question « Ton avis ? » à la fin d'un film (service.reperes.saut 1.4.0).
Kodi est simulé (fenêtres, lecteur, JSON-RPC, horloge accélérée) ; le VRAI service.py du kit tourne, et ses requêtes vont au VRAI notes.py et au VRAI
foyer.py de la station, sur une base temporaire. Aucun accès à la box, à la station ni au réseau.
usage : python3 -I scripts/tests/note-fin-test.py [dossier du kit]   (code 0 = tout passe)"""
import ast, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time, types
import xml.etree.ElementTree as ET
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
KIT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else R + "/plan/am6b/kit"
AD, APP = KIT + "/service.reperes.saut", os.environ.get("NOTE_FIN_APP") or R + "/config/demandes/app"
AF3 = os.environ.get("NOTE_FIN_AF3", "/srv/media-stack/sauvegardes/af3-copie/skin.arctic.fuse.3")
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="note-fin-")
os.environ.update(DEMANDES_ETAT=TMP + "/etat.db", NOTES_DB=TMP + "/notes.db")
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        print("ÉCHEC : %s\n  fenêtres %s\n  écritures %s\n  avis %s\n  journal %s" % (m, len(E.fenetres), E.ecrits, E.avis, E.journal[-6:]), flush=True)
        os._exit(1)


class Horloge:
    """Horloge accélérée : très vite pendant le film, moins pendant la question."""
    def __init__(self): self.v, self.r, self.t = 100.0, time.monotonic(), 1e6
    def monotonic(self): return self.t + (time.monotonic() - self.r) * self.v
    def vitesse(self, v): self.t, self.r, self.v = self.monotonic(), time.monotonic(), v
    def time(self): return 1.8e9 + self.monotonic() + E.avance
    def sleep(self, s): time.sleep(s / self.v)


class E: pass
E.avance = 0
H = Horloge()


# ------------------------------------------------------------------ faux Kodi
def film(i=7, **k):
    d = {"movieid": i, "title": "Dune", "year": 2021, "uniqueid": {"tmdb": "438631"}, "userrating": 0, "art": {"poster": "image://p"}, "resume": {"position": 0}}
    d.update(k); return d


def neuf(**k):
    E.film, E.item, E.fichier = film(), {"type": "movie", "id": 7}, "smb://h/media/Dune (2021)/Dune.mkv"
    E.props = {}; E.profil = "home"; E.reglages = {}; E.video = False; E.duree = 9000; E.base = 0.0; E.t0 = 0.0; E.fige = None
    E.fenetres, E.ecrits, E.avis, E.journal, E.builtins, E.posts = [], [], [], [], [], []
    E.appuis, E.modal, E.ecosysteme, E.liste, E.muette, E.ancienne, E.muette_post, E.kodi_casse, E.reperes = [], False, False, [], False, False, False, False, {}
    E.avance += 100 * 86400
    N._ecrire({"posees": {}, "file": []})
    c = notes.con(); c.execute("DELETE FROM notes"); c.commit(); c.close(); notes._MEMO.clear()
    tv("parent")
    L._ETAT["muet_jusqua"] = 0.0
    for a, b in k.items(): setattr(E, a, b)


class Player:
    def isPlaying(self): return E.video
    def isPlayingVideo(self): return E.video
    def getPlayingFile(self): return E.fichier
    def getTotalTime(self):
        if not E.video: raise RuntimeError("rien")
        return E.duree
    def getTime(self):
        if not E.video: raise RuntimeError("rien")
        return E.base + (H.monotonic() - E.t0)
    def stop(self): arreter()
    def seekTime(self, t): saut(t)
class Monitor:
    def waitForAbort(self, t=0): H.sleep(t); return False
    def abortRequested(self): return False
def condition(c):
    if "|" in c: return any(condition(x.strip()) for x in c.split("|"))
    if c == "Player.HasMedia": return E.video
    if c == "System.HasActiveModalDialog": return E.modal
    if c == "System.ScreenSaverActive": return E.ecosysteme
    assert c in ("Window.IsActive(fullscreenvideo)", "Player.Paused", "Window.IsActive(videoosd)", "Window.IsActive(seekbar)") or "upnext" in c, "condition non simulée : " + c
    return False
def rpc(t):
    q = json.loads(t); m, p = q["method"], q["params"]; r = {}
    if m == "Player.GetActivePlayers": r = [{"playerid": 1, "type": "video"}] if E.video else []
    elif m == "Player.GetItem": r = {"item": dict({"uniqueid": E.film["uniqueid"], "file": E.fichier}, **E.item)}
    elif m == "Player.GetProperties": r = {"position": 0, "playlistid": 1}
    elif m == "Playlist.GetItems": r = {"items": [{"file": "a"}] + E.liste}
    elif m == "VideoLibrary.GetMovies":
        r = {"movies": [dict(E.film, file="smb://h/media/Dune (2021)/Dune.mkv")]}
        if "filter" in p and p["filter"]["value"] != "Dune.mkv": r = {}
    elif m == "VideoLibrary.GetMovieDetails": r = {"moviedetails": {k: E.film[k] for k in p["properties"]}}
    elif m == "VideoLibrary.SetMovieDetails":
        ok(not E.video, "jamais d'écriture dans Kodi pendant une lecture"); E.ecrits.append(p)
        if not E.kodi_casse: E.film["userrating"] = p["userrating"]
        r = "OK"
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
    """doModal : onInit puis les appuis prévus [(secondes, action)]. Gauche, droite et OK suivent les boutons du VRAI XML."""
    def __init__(self, xml, dossier, *a):
        rac = ET.parse(os.path.join(dossier, "resources/skins/default/1080i", xml)).getroot()
        self.b = {c.get("id"): c for c in rac.iter("control") if c.get("type") == "button"}
        self.w, self.ouvert, self.foyer = {}, True, None
    def setProperty(self, k, v): self.w[k] = v
    def getProperty(self, k): return self.w.get(k, "")
    def setFocusId(self, i): self.foyer = str(i)
    def close(self): self.ouvert = False
    def show(self): pass
    def doModal(self):
        ok(not E.video and not E.modal, "jamais ouverte par-dessus une lecture ou une autre fenêtre")
        self.ouvert = True; E.fenetres.append(self); t = H.monotonic(); self.onInit(); ap = list(E.appuis)
        while self.ouvert:
            s = H.monotonic() - t
            if s >= 200: ok(False, "fenêtre jamais fermée")
            while ap and s >= ap[0][0] and self.ouvert:
                a = ap.pop(0)[1]
                if callable(a): a()
                elif a == "reinit": self.onInit()
                else:
                    self.onAction(Action(a))
                    if a in (1, 2): self.foyer = self.b[self.foyer].findtext("onleft" if a == 1 else "onright")
                    if a == 7: self.onClick(int(self.foyer))
            time.sleep(0.0005)
        self.duree = H.monotonic() - t
class Dialog:
    def notification(self, *a): E.avis.append(a[1])
    def select(self, *a): return 0
class Addon:
    def __init__(self, i=None): self.i = i
    def getSetting(self, k): return E.reglages.get(k, "")
def module(nom, **k):
    m = types.ModuleType(nom); m.__dict__.update(k); sys.modules[nom] = m
module("xbmc", Player=Player, Monitor=Monitor, getCondVisibility=condition, executeJSONRPC=rpc, executebuiltin=lambda c: E.builtins.append(c), LOGINFO=1, LOGWARNING=2, LOGDEBUG=0,
       LOGERROR=3, log=lambda m, l=1: E.journal.append(m), getInfoLabel=lambda k: E.profil if k == "System.ProfileName" else "", sleep=lambda ms: None)
module("xbmcgui", Window=Window, WindowXMLDialog=WindowXMLDialog, Dialog=Dialog, NOTIFICATION_INFO="i", NOTIFICATION_WARNING="w")
module("xbmcaddon", Addon=Addon)
module("xbmcvfs", translatePath=lambda c: c.replace("special://profile", TMP), exists=lambda c: False)


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sys.modules[nom] = m; sp.loader.exec_module(m); return m


# ------------------------------------------------------------------ vraie station (notes.py, foyer.py), sans HTTP
PATCH = R + "/plan/lumiere-20261227/note-fin/api-noter-profil.patch"
if "noter_profil" not in open(APP + "/notes.py", encoding="utf-8").read():      # patch de la station pas encore branché : essayé sur une copie
    shutil.copytree(APP, TMP + "/station/config/demandes/app")
    r = subprocess.run(["patch", "-p1", "-d", TMP + "/station", "-i", PATCH], capture_output=True, text=True); APP = TMP + "/station/config/demandes/app"
    ok(r.returncode == 0, "le patch de la station s'applique : " + r.stdout)
sys.path.insert(0, APP)
import foyer, notes
foyer._ecrire("profils.json", {"profils": foyer.SOCLE + [{"id": "adulte2", "nom": "Camille", "couleur": "prune", "enfant": False}, {"id": "petit", "nom": "Petit", "enfant": True}]})
notes.statut = lambda g, t, p: {"garder_possible": False}
class Requete:
    def __init__(self, chemin, corps): self.path, self.corps, self.rep = chemin, corps, None
    def autorise_api(self): return True
    def exiger_web(self): return True
    def corps_json(self): return self.corps
    def envoyer(self, code, d, *a): self.rep = (code, json.loads(json.dumps(d)))
def station(meth, chemin, corps=None):
    h = Requete(chemin, corps); ok(notes.route(h, meth, chemin.split("?")[0]) or foyer.route(h, meth, chemin.split("?")[0]), "route servie : " + chemin); return h.rep
def tv(pid): E.tv = pid
foyer.tv_vue = lambda *a: {"profil": E.tv, "nom": foyer.trouver(E.tv)["nom"], "enfant": foyer.enfant(E.tv)}
def appeler(methode, chemin, corps=None, delai=2.0):
    if chemin.startswith("/api/reperes?"): return {"trouve": bool(E.reperes), "reperes": E.reperes}
    if chemin.startswith("/api/reperes") or chemin.startswith("/api/suite"): return {}
    if E.muette or (E.muette_post and methode == "POST"): return {}
    if methode == "POST": E.posts.append(corps)
    code, d = station(methode, chemin, corps)
    if E.ancienne: d.pop("noter_profil", None)
    return d if code == 200 else dict(d, _http=code)


V = charger("service_reperes", AD + "/service.py"); N, L = V.N, V.L
L.appeler = appeler; V.time = N.time = H; N.RELEVE_S = 0.001
m = V.Moteur()


# ------------------------------------------------------------------ scénarios
def demarrer(depart=0.0, vite=60000.0):
    H.vitesse(50.0); E.base, E.t0, E.video = depart, H.monotonic(), True
    m.onPlayBackStarted(); m.onAVStarted()
    fil = m.fil = [t for t in threading.enumerate() if getattr(t, "_target", None) == m.note.suivre][-1]
    time.sleep(0.03); H.vitesse(vite); return fil
def position(): return E.base + (H.monotonic() - E.t0)
def saut(t): E.base, E.t0 = t, H.monotonic()
def jusque(t):
    while position() < t: time.sleep(0.0003)
    time.sleep(0.004)
def arreter(cause="arret"):
    H.vitesse(100.0); E.video = False
    {"arret": m.onPlayBackStopped, "fin": m.onPlayBackEnded, "erreur": m.onPlayBackError}[cause]()
def attendre(fil):
    fil.join(8); ok(not fil.is_alive(), "le suivi du film se termine")
def voir(depart=0.0, a=8700, cause="arret"):
    """Un film regardé de `depart` à `a`, puis la question éventuelle. -> nombre de fenêtres ouvertes depuis le début du cas."""
    f = demarrer(depart); jusque(a); arreter(cause); attendre(f); return len(E.fenetres)
def note(profil="parent"):
    x = notes.lire(profil, "movie", 438631); return x and x["etoiles"]
OK_, G, D, RET = 7, 1, 2, 92

neuf(appuis=[(2, D), (3, OK_)])
ok(voir() == 1 and E.ecrits == [{"movieid": 7, "userrating": 10}] and note() == 5, "J'adore : Kodi 10, station 5 étoiles")
ok(E.posts == [{"type": "movie", "tmdb": 438631, "etoiles": 5, "titre": "Dune", "annee": 2021, "source": "Kodi", "kodi": True, "profil": "parent"}], "envoi identique à « Noter », plus le profil")
w = E.fenetres[0].w
ok(w["Titre"] == "Dune" and w["Annee"] == "2021" and w["Affiche"] == "image://p" and w["Profil"] == "Avis de Parent" and E.avis == ["Noté : J'adore"], "textes de la fenêtre et confirmation")
ok(notes.lire("parent", "movie", 438631)["kodi_etat"] == "synchro", "la synchro n'a rien à réécrire")
neuf(appuis=[(2, OK_)]); ok(voir(cause="fin") == 1 and note() == 4, "fin naturelle, OK sans bouger : J'aime")
neuf(appuis=[(1, G), (1.5, G), (2, OK_)]); ok(voir() == 1 and note() == 1 and E.film["userrating"] == 2, "gauche : Je n'aime pas (butée à gauche)")
neuf(appuis=[(0.2, OK_)]); ok(voir() == 1 and not E.ecrits and not E.posts, "OK parti trop tôt : rien noté")

neuf(appuis=[(2, RET)]); ok(voir() == 1 and not E.ecrits and not E.posts and E.fenetres[0].duree < 5, "Retour : rien noté")
ok(voir(8600, 8950) == 1, "même visionnage repris au générique : pas redemandé")
E.avance += 30 * 86400; ok(voir(8600, 8950) == 1, "générique terminé un mois après : pas redemandé")
ok(voir() == 2, "film revu en entier plus tard : redemandé")
ok(voir() == 2, "revu le même soir : pas redemandé")

neuf(); ok(voir() == 1 and 28 < E.fenetres[0].duree < 36 and not E.posts, "sans appui : fermée au bout de 30 s (%.0f)" % E.fenetres[0].duree)
neuf(appuis=[(s, D if s % 40 else G) for s in range(20, 190, 20)]); ok(voir() == 1 and 88 < E.fenetres[0].duree < 97, "appuis sans fin : fermée au bout de 90 s (%.0f)" % E.fenetres[0].duree)
neuf(appuis=[(2, "reinit")]); ok(voir() == 1 and E.fenetres[0].duree < 5, "skin rechargé : fenêtre fermée")

neuf(); ok(voir(a=4500) == 0, "arrêt au milieu"); neuf(); ok(voir(a=300) == 0, "arrêt au début")
neuf(); f = demarrer(); jusque(600); saut(8500); jusque(8800); arreter(); attendre(f); ok(not E.fenetres, "saut jusqu'à la fin : pas regardé")
neuf(); f = demarrer(); jusque(3000); saut(2000); jusque(4000); saut(4400); jusque(8700); arreter(); attendre(f); ok(len(E.fenetres) == 1, "petits retours et sauts : regardé quand même")
neuf(film=film(resume={"position": 5400})); ok(voir(5400) == 1, "film repris puis terminé")
neuf(film=film(resume={"position": 5400})); f = demarrer(0.0, 50.0); time.sleep(0.05); saut(5380); time.sleep(0.02); H.vitesse(60000.0); jusque(8700); arreter(); attendre(f); ok(len(E.fenetres) == 1, "reprise par un saut de Kodi au départ : comptée")
neuf(reperes={"generique_fin": {"debut": 7600, "fin": 9000}}); ok(voir(a=7700) == 1, "générique long connu : 85 % suffit")
neuf(reperes={"generique_fin": {"debut": 8700, "fin": 9000}}); ok(voir(a=8300) == 0, "générique connu pas atteint : 92 % ne suffit pas")

for nom, k in (("épisode", dict(item={"type": "episode", "id": 3})), ("bande-annonce", dict(item={"type": "movie", "id": -1})), ("clip de séance", dict(item={"type": "unknown"}, fichier="/storage/seance-clips/a.mkv")),
               ("clip de la station", dict(fichier="smb://h/media/seance/x.mkv")), ("fichier trailer", dict(fichier="smb://h/media/Dune/Dune-trailer.mkv")), ("court-métrage", dict(duree=900)), ("sans identifiant", dict(film=film(uniqueid={})))):
    neuf(**k); ok(voir(a=E.duree * 0.97) == 0, "rien pour : " + nom)
FICHE = "plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=%s&tmdb_id=%s"
neuf(item={"type": "unknown", "file": FICHE % ("movie", 438631)}); ok(voir() == 1, "bouton Lire de la fiche (TMDb Helper) : film reconnu")
neuf(item={"type": "unknown", "file": FICHE % ("movie", 99)}); ok(voir() == 0, "fiche d'un film hors médiathèque : rien")
neuf(item={"type": "unknown", "file": FICHE % ("tv", 438631) + "&season=1&episode=1"}); ok(voir() == 0, "fiche d'un épisode : rien")
neuf(item={"type": "unknown"}); ok(voir() == 1, "type inconnu, fichier exact de la médiathèque : film reconnu")
neuf(item={"type": "unknown"}, fichier="smb://h/autre/Dune.mkv"); ok(voir() == 0, "même nom, autre dossier : rien")
neuf(profil="Enfants"); ok(voir() == 0, "profil Kodi Enfants")
for p in ("enfants", "petit"): neuf(); tv(p); ok(voir() == 0, "« Qui regarde ? » : " + p)
neuf(muette=True, props={"QuiRegarde.Id": "petit", "QuiRegarde.Enfant": "1"}); ok(voir() == 0, "station muette, dernier profil connu enfant")
neuf(props={"QuiRegarde.Enfant": "1"}); f = demarrer(); jusque(500); E.props.clear(); jusque(8700); arreter(); attendre(f); ok(not E.fenetres, "enfant au début du film : rien, même si un adulte est choisi après")
neuf(); f = demarrer(); jusque(5000); E.props["QuiRegarde.Enfant"] = "1"; jusque(8700); arreter(); attendre(f); ok(not E.fenetres, "enfant choisi pendant le film, station pas encore au courant : rien")
neuf(muette=True); ok(voir() == 0, "qui regarde inconnu : rien")

neuf(appuis=[(2, D), (3, OK_)]); tv("adulte2"); ok(voir() == 1 and note("adulte2") == 5 and note() is None and not E.ecrits and E.fenetres[0].w["Profil"] == "Avis de Camille", "autre adulte : sa note, jamais dans Kodi ni chez Parent")
neuf(ancienne=True); tv("adulte2"); ok(voir() == 0, "station pas à jour, autre adulte : rien (la note irait à Parent)")
neuf(ancienne=True, appuis=[(2, OK_)]); ok(voir() == 1 and note() == 4, "station pas à jour, Parent : comme « Noter »")
neuf(ancienne=True); notes.noter("parent", "movie", 438631, etoiles=3, titre="Dune"); ok(voir() == 0, "station pas à jour, Parent : film déjà noté sur la page pas redemandé")
neuf(muette=True, props={"QuiRegarde.Id": "adulte2"}); ok(voir() == 0, "station muette, autre adulte : rien demandé")
neuf(film=film(userrating=8)); ok(voir() == 0, "déjà noté dans Kodi")
neuf(film=film(userrating=8), appuis=[(2, OK_)]); tv("adulte2"); ok(voir() == 1 and note("adulte2") == 4, "noté par Parent seulement : demandé à l'autre adulte")
neuf(); notes.noter("parent", "movie", 438631, etoiles=3, titre="Dune"); ok(voir() == 0, "déjà noté sur la page, pas encore dans Kodi")

neuf(muette=True, props={"QuiRegarde.Id": "parent", "QuiRegarde.Nom": "Parent"}, appuis=[(2, OK_)])
ok(voir() == 1 and E.film["userrating"] == 8 and "importera plus tard" in E.avis[0] and not N._lire()["file"], "station muette, Parent : notée dans Kodi, dit à l'écran")
neuf(muette_post=True, appuis=[(2, OK_)]); tv("adulte2")
ok(voir() == 1 and note("adulte2") is None and len(N._lire()["file"]) == 1 and "gardée sur la box" in E.avis[0], "station perdue après la question : note gardée, dit à l'écran")
E.ancienne = True; E.muette_post = False; N.renvoyer(); ok(len(N._lire()["file"]) == 1 and note() is None, "renvoi vers une station pas à jour : gardée")
E.ancienne = False; E.video = True; N.renvoyer(); ok(len(N._lire()["file"]) == 1, "jamais de renvoi pendant une lecture"); E.video = False
m.note.renvoi = 0; m.note.entretien(); ok(note("adulte2") == 4 and not N._lire()["file"], "station revenue : note transmise, file vide")
neuf(); N.garder({"profil": "disparu", "tmdb": 1, "etoiles": 4, "titre": "X", "annee": None}); N.renvoyer(); ok(len(N._lire()["file"]) == 1, "profil inconnu de la station : note gardée, rien perdu")
neuf(kodi_casse=True, appuis=[(2, OK_)]); voir(); ok(E.posts[0]["kodi"] is False and notes.lire("parent", "movie", 438631)["kodi_etat"] == "a_ecrire", "Kodi n'a pas pris la note : la station l'écrira")
neuf(kodi_casse=True, muette_post=True, appuis=[(2, OK_)]); voir(); ok(len(N._lire()["file"]) == 1, "ni Kodi ni station : note gardée")

def lance():
    E.base, E.t0, E.video = 0.0, H.monotonic(), True; m.onPlayBackStarted()
neuf(); f = demarrer(); jusque(8700); m.agir_suite({"action": "ouvrir", "item": {"movieid": 8}}); arreter(); attendre(f); ok(not E.fenetres, "« Film suivant ▶ » choisi : pas de question")
neuf(); f = demarrer(); jusque(8700); arreter(); H.sleep(1.5); lance(); attendre(f); ok(not E.fenetres, "autre lecture 1,5 s après : pas de question"); E.video = False
neuf(appuis=[(3, lance), (3.01, OK_)]); voir(); ok(E.fenetres[0].duree < 5 and not E.ecrits, "lecture lancée du téléphone pendant la question : fenêtre fermée, rien écrit dans Kodi pendant la lecture")
ok(len(N._lire()["file"]) <= 1 and not E.posts, "au plus une note gardée pour après"); E.video = False
neuf(appuis=[(3, lance)]); voir(); ok(E.fenetres[0].duree < 5 and "ActivateWindow(fullscreenvideo)" in E.builtins, "la lecture lancée revient en plein écran"); E.video = False
neuf(appuis=[(3, lambda: setattr(E, "ecosysteme", True))]); voir(); ok(E.fenetres[0].duree < 5, "économiseur : fenêtre fermée")
neuf(modal=True); f = demarrer(); jusque(8700); arreter(); H.sleep(8); ok(not E.fenetres, "une autre fenêtre est ouverte : on attend"); E.modal = False; attendre(f); ok(len(E.fenetres) == 1, "puis on demande")
neuf(modal=True); ok(voir() == 0, "écran occupé plus de 20 s : on renonce"); E.modal = False
neuf(liste=[{"file": "b"}]); ok(voir(cause="fin") == 0, "liste de lecture qui continue : rien")
neuf(liste=[{"file": "b"}]); ok(voir(cause="arret") == 1, "liste de lecture arrêtée à la main : question")
neuf(reglages={"note_fin": "false"}); ok(voir() == 0, "réglage coupé")
neuf(); ok(voir(cause="erreur") == 0, "erreur de lecture")
neuf(); f = demarrer(); jusque(8700); m.note.fin("auto"); arreter(); attendre(f); ok(not E.fenetres, "arrêt automatique après une longue pause : personne devant la télé")

neuf(); N.garder({"profil": "adulte2", "tmdb": 438631, "etoiles": 5, "titre": "Dune", "annee": 2021}); tours = []
class Boucle(V.Moniteur):
    def abortRequested(self): tours.append(1); E.avance += 100; return len(tours) > 3
V.Moniteur, vrai = Boucle, V.Moniteur; V.main(); V.Moniteur = vrai
ok(note("adulte2") == 5 and any("service démarré (%s)" % ET.parse(AD + "/addon.xml").getroot().get("version") in j for j in E.journal), "la boucle du service renvoie les notes gardées")

# ------------------------------------------------------------------ station : route /api/noter
neuf(); c = {"type": "movie", "tmdb": 1, "etoiles": 4, "source": "Kodi", "kodi": True}
ok(station("POST", "/api/noter", c)[0] == 200 and notes.lire("parent", "movie", 1)["etoiles"] == 4, "sans profil : Parent, comme avant")
ok(station("POST", "/api/noter", dict(c, profil="petit"))[0] == 403 and station("POST", "/api/noter", dict(c, profil="enfants"))[0] == 403, "profil enfant refusé")
ok([station("POST", "/api/noter", dict(c, profil=p))[0] for p in ("x", ["parent"], None, 3)] == [400] * 4, "profil inconnu ou mal formé refusé")

# ------------------------------------------------------------------ fichiers
src = open(KIT + "/plugin.video.mes.demandes/contexte_noter.py", encoding="utf-8").read()
ok(next(ast.literal_eval(x.value) for x in ast.parse(src).body if isinstance(x, ast.Assign) and x.targets[0].id == "NIVEAUX") == N.NIVEAUX, "échelle identique à « Noter »")
rac = ET.parse(AD + "/resources/skins/default/1080i/note-fin.xml").getroot()
b = {int(c.get("id")): c.findtext("label") for c in rac.iter("control") if c.get("type") == "button"}
ok([(b[i], e) for i, e in sorted(N.BOUTONS.items())] == N.NIVEAUX, "boutons de l'écran = échelle")
ok({x.get("id") for x in ET.parse(AD + "/resources/settings.xml").getroot().iter("setting")} >= {"note_fin"}, "réglage oui/non présent")
for l in ("fr_fr", "en_gb"):
    po = open(AD + "/resources/language/resource.language.%s/strings.po" % l, encoding="utf-8").read(); ok(all(po.count('"#%d"' % i) == 1 for i in (32015, 32016)), "textes du réglage " + l)
polices = {x.text for x in rac.iter("font")}; images = {x.text for t in ("texture", "texturefocus", "texturenofocus") for x in rac.iter(t) if x.text and "$" not in x.text}
if os.path.isdir(AF3):
    inc = open(AF3 + "/1080i/Includes_Font.xml", encoding="utf-8").read(); xbt = open(AF3 + "/media/Textures.xbt", "rb").read()
    ok(all("<name>%s</name>" % p in inc for p in polices) and all(i.encode() in xbt for i in images), "polices et images présentes dans AF3 : %s %s" % (polices, images))
else:
    print("copie d'AF3 absente : polices et images NON contrôlées")
for f in ("service.py", "resources/lib/note_fin.py"): ast.parse(open(AD + "/" + f, encoding="utf-8").read(), feature_version=(3, 11))
shutil.rmtree(TMP)
print("note-fin : %d contrôles, tout passe (Python %s)" % (n, sys.version.split()[0]), flush=True)
os._exit(0)
