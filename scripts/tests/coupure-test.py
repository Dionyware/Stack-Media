#!/usr/bin/env python3
"""Essais hors box du lot B « position rendue après une coupure de courant » (service.reperes.saut 1.5.0, resources/lib/coupure.py).
Kodi est simulé par de faux modules minimaux (aucune dépendance à la version de Kodi : seuls Files.GetFileDetails / SetFileDetails,
Player.HasMedia et Library.IsScanningVideo sont joués) ; addon_data est un dossier temporaire. Aucun accès à la box ni au réseau.
usage : python3 -I scripts/tests/coupure-test.py   (code 0 = tout passe)"""
import atexit, importlib.util, shutil, json, os, sys, tempfile, threading, time, types

R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
AD = R + "/plan/am6b/kit/service.reperes.saut"
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="coupure-")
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


C = charger("coupure", AD + "/resources/lib/coupure.py")
FILM = "smb://192.0.2.10/media/Films/Sables (2031)/Sables.mkv"
LOCAL = os.path.join(TMP, "usb", "Sables.mkv")


class Kodi:
    """Faux Kodi : une fiche par fichier, conditions, journal des écritures."""
    def __init__(self, **fiches):
        self.fiches = {FILM: {"resume": {"position": 0, "total": 0}, "playcount": 0, "id": 7}}
        self.fiches.update(fiches)
        self.cond, self.ecrits, self.appels = {}, [], []

    def rpc(self, m, p):
        self.appels.append(m)
        if m == "Files.GetFileDetails":
            d = self.fiches.get(p["file"])
            return {"filedetails": dict(d, file=p["file"])} if d else {}
        if m == "Files.SetFileDetails":
            assert not self.cond.get("Player.HasMedia"), "écriture pendant une lecture"
            self.ecrits.append(p)
            if p["file"] in self.fiches and "resume" in p:
                self.fiches[p["file"]]["resume"] = dict(p["resume"])
            return "OK"
        raise AssertionError("méthode non simulée : " + m)

    def condition(self, c):
        return bool(self.cond.get(c))


class Horloge:
    def __init__(self, t=1000.0): self.t = t
    def __call__(self): return self.t


def chemin(profil="parent"):
    return os.path.join(TMP, "profils", profil, "addon_data", "service.reperes.saut", "coupure.json")


def poser(d, profil="parent"):
    p = chemin(profil)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(d if isinstance(d, str) else json.dumps(d))
    return p


def releve(pos=3000, total=9000, fichier=FILM, genre="movie", profil="parent", **k):
    return dict({"fichier": fichier, "pos": pos, "total": total, "genre": genre, "profil": profil, "id": 7, "titre": "Sables", "quand": int(time.time())}, **k)


def attente(profil="parent"):
    return os.path.join(os.path.dirname(chemin(profil)), C.ATTENTE)


def en_attente_disque(profil="parent"):
    try:
        return [x["fichier"] for x in json.load(open(attente(profil), encoding="utf-8"))["positions"]]
    except OSError:
        return []


def essai(d, kodi=None, profil="parent", existe=lambda p: True, horloge=None, garder=False):
    if not garder:
        C.effacer(attente(profil))
    p = poser(d) if d is not None else chemin(profil)
    k = kodi or Kodi()
    h = horloge or Horloge()
    r = C.Reprise(p if profil == "parent" else chemin(profil), profil, h)
    notes = []
    return r, k, h, notes, (lambda: r.tenter(k.rpc, k.condition, existe, notes.append))


# ------------------------------------------------------------------ 1. la seule écriture dans Kodi
k = Kodi()
ok(C.ecrire_kodi(k.rpc, FILM, 2990, 9000) and k.ecrits == [{"file": FILM, "media": "video", "resume": {"position": 2990, "total": 9000}}],
   "ecrire_kodi : reprise écrite par Files.SetFileDetails")
k = Kodi()
ok(C.ecrire_kodi(k.rpc, FILM, vu=1) and k.ecrits == [{"file": FILM, "media": "video", "playcount": 1}], "ecrire_kodi : état vu (pour mes.disques)")
k = Kodi()
refus = [C.ecrire_kodi(k.rpc, FILM, 10, 9000, occupe=lambda: True), C.ecrire_kodi(k.rpc, FILM, -1, 9000), C.ecrire_kodi(k.rpc, FILM, 9000, 9000),
         C.ecrire_kodi(k.rpc, FILM, True, 9000), C.ecrire_kodi(k.rpc, FILM, float("nan"), 9000), C.ecrire_kodi(k.rpc, FILM, 10, None),
         C.ecrire_kodi(k.rpc, FILM, vu=True), C.ecrire_kodi(k.rpc, FILM, vu=-1), C.ecrire_kodi(k.rpc, FILM), C.ecrire_kodi(k.rpc, "", 10, 9000),
         C.ecrire_kodi(lambda *a: (_ for _ in ()).throw(RuntimeError("x")), FILM, 10, 9000)]
ok(not any(refus) and k.ecrits == [], "ecrire_kodi : lecture en cours ou valeur fausse : rien n'est écrit, jamais d'exception")
src = open(AD + "/resources/lib/coupure.py", encoding="utf-8").read() + open(AD + "/service.py", encoding="utf-8").read()
ok(src.count('"Files.SetFileDetails"') == 1 and "SetFileDetails" not in open(AD + "/resources/lib/saut.py", encoding="utf-8").read()
   and "SetFileDetails" not in open(AD + "/resources/lib/suite.py", encoding="utf-8").read(), "une seule écriture de reprise dans tout l'add-on")

# ------------------------------------------------------------------ 2. pendant la lecture
p = chemin()
rl = C.Releve(p, "parent")
ok(not rl.debut(FILM, {"type": "movie"}, 170) and not rl.debut("pvr://x", {"type": "movie"}, 9000) and not rl.debut(FILM, {"type": "unknown"}, 9000)
   and not rl.debut("/storage/seance-clips/a.mkv", {"type": "movie"}, 9000), "bande-annonce, TV, séance, fichier hors médiathèque : pas suivis")
ok(rl.noter(500, 9000) is False and not os.path.exists(p), "lecture non suivie : rien n'est écrit")
ok(rl.debut(FILM, {"type": "movie", "id": 7, "label": "Sables"}, 9000), "film de la médiathèque : suivi")
ok(rl.noter(600.4, 9000) and C.lire(p)["pos"] == 600 and C.lire(p)["profil"] == "parent", "position écrite dans addon_data du profil")
ok(not rl.noter(600.6, 9000), "pause (position inchangée) : rien n'est écrit")
ok(not [f for f in os.listdir(os.path.dirname(p)) if f.endswith(".tmp")], "écriture atomique : aucun fichier temporaire laissé")
ordre = []
vrais = (C.os.fsync, C.os.replace, C.os.open)
C.os.fsync = lambda fd: ordre.append(("fsync", "dossier" if fd in dossiers else "fichier")) or vrais[0](fd)
C.os.replace = lambda a, b: ordre.append(("replace",)) or vrais[1](a, b)
dossiers = set()
C.os.open = lambda chemin_, *a: (lambda fd: dossiers.add(fd) or fd)(vrais[2](chemin_, *a))
ok(rl.noter(650, 9000) and ordre == [("fsync", "fichier"), ("replace",), ("fsync", "dossier")],
   "écriture durable : fsync du fichier avant le rename, puis fsync du dossier")
C.os.fsync, C.os.replace, C.os.open = vrais
vieux = open(p, encoding="utf-8").read()
reel = C.json.dump
C.json.dump = lambda *a, **k: (_ for _ in ()).throw(OSError("disque plein"))
ok(not rl.noter(700, 9000) and open(p, encoding="utf-8").read() == vieux and not [f for f in os.listdir(os.path.dirname(p)) if f.endswith(".tmp")],
   "écriture interrompue : l'ancien fichier reste entier, le temporaire est retiré")
C.json.dump = reel


class Joueur:
    def __init__(self): self.t, self.on = 120.0, True
    def isPlayingVideo(self): return self.on
    def getTime(self): return self.t
    def getTotalTime(self): return 9000.0


j, attentes, ecrits = Joueur(), [], []
vrai_ecrire = C.ecrire_fichier
C.ecrire_fichier = lambda c, d: ecrits.append(d["pos"]) or vrai_ecrire(c, d)
def attendre(s):
    attentes.append(s)
    j.t += s if len(attentes) != 3 else 0            # troisième minute : en pause
    if len(attentes) >= 5:
        j.on = False
rl.debut(FILM, {"type": "movie", "id": 7}, 9000)
rl.suivre(j, lambda: True, attendre)
C.ecrire_fichier = vrai_ecrire
ok(attentes == [60.0] * 5 and ecrits == [120, 180, 240, 300], "une écriture par minute au plus, aucune pendant la pause")
rl.fin()
ok(not os.path.exists(p), "arrêt normal : fichier effacé (Kodi garde sa reprise)")
# fin() pendant un noter() déjà parti (deux fils) : le fichier ne doit pas être recréé après fin()
rl.debut(FILM, {"type": "movie", "id": 7}, 9000)
entre, va, fini = threading.Event(), threading.Event(), threading.Event()
def ecrire_lent(c, d):
    entre.set()
    va.wait(5)
    return vrai_ecrire(c, d)
C.ecrire_fichier = ecrire_lent
fn = threading.Thread(target=rl.noter, args=(4000, 9000))
fn.start()
entre.wait(5)                                         # noter() est dans l'écriture
ff = threading.Thread(target=lambda: (rl.fin(), fini.set()))
ff.start()
time.sleep(0.2)
ok(not fini.is_set(), "fin() pendant noter() : attend la fin de l'écriture en cours")
va.set()
fn.join(5)
ff.join(5)
C.ecrire_fichier = vrai_ecrire
ok(fini.is_set() and not os.path.exists(p), "puis efface : le fichier n'est pas recréé après fin()")
ok(rl.noter(4100, 9000) is False and not os.path.exists(p), "noter() après fin() : rien n'est écrit")
rl.fin()
ok(not os.path.exists(p), "rien au repos : aucun fichier, aucune écriture")

# ------------------------------------------------------------------ 3. au démarrage
r, k, h, notes, t = essai(releve())
ok(r.en_attente() and not os.path.exists(chemin()) and en_attente_disque() == [FILM],
   "position laissée par une coupure : déplacée dans l'attente (pas effacée à la lecture)")
ok(t() == "rendue" and k.ecrits == [{"file": FILM, "media": "video", "resume": {"position": 2990, "total": 9000}}] and notes == ["Lecture interrompue : reprise à 50 min · Sables"],
   "rendue à Kodi (10 s avant), notification")
ok(not os.path.exists(attente()), "rendue : l'attente est effacée")
ok(t() == "rien" and len(k.ecrits) == 1, "une seule fois")
for pos, m in ((100, "moins de 120 s"), (8200, "plus de 90 %")):
    r, k, h, notes, t = essai(releve(pos=pos))
    ok(not r.en_attente() and t() == "rien" and not k.ecrits, "%s : rien" % m)
k = Kodi()
k.fiches[FILM]["resume"] = {"position": 2996, "total": 9000}
r, k, h, notes, t = essai(releve(), k)
ok(t() == "rien" and not k.ecrits and not os.path.exists(attente()), "Kodi en sait plus (ou autant) : rien, attente effacée")
k = Kodi()
k.fiches[FILM]["playcount"] = 1
r, k, h, notes, t = essai(releve(), k)
ok(t() == "rien" and not k.ecrits and not os.path.exists(attente()), "film déjà marqué vu : rien, attente effacée")
k = Kodi()
del k.fiches[FILM]
r, k, h, notes, t = essai(releve(), k)
ok(t() == "attendre" and not k.ecrits, "fiche supprimée : rien n'est écrit")
h.t += C.ESSAIS_S + 1
ok(t() == "rien" and not r.en_attente() and not k.ecrits and en_attente_disque() == [FILM],
   "fiche toujours absente après 30 min : plus d'essai jusqu'au prochain démarrage, position gardée")
journal = []
for i in range(C.ATTENTE_DEMARRAGES - 1):
    r = C.Reprise(chemin(), "parent", Horloge(), journal.append)
    ok(r.en_attente() and t() != "rendue", "démarrage %d, fiche absente : toujours en attente" % (i + 2))
r = C.Reprise(chemin(), "parent", Horloge(), journal.append)
ok(not r.en_attente() and not os.path.exists(attente()) and journal and "abandon" in journal[0],
   "après %d démarrages sans succès : abandon définitif, noté au journal" % C.ATTENTE_DEMARRAGES)
k = Kodi()
k.fiches[FILM]["id"] = 12
r, k, h, notes, t = essai(releve(id=7), k)
ok(t() == "rendue" and k.ecrits[0]["file"] == FILM and "movieid" not in k.ecrits[0], "identifiant Kodi changé (médiathèque refaite) : la reprise suit le fichier")
k = Kodi(**{LOCAL: {"resume": {"position": 0}, "playcount": 0}})
pret = [False]
r, k, h, notes, t = essai(releve(fichier=LOCAL), k, existe=lambda c: pret[0])
ok(t() == "attendre" and not k.ecrits, "disque pas encore prêt : nouvel essai plus tard")
ok(t() == "attendre" and k.appels == [], "pas plus d'un essai toutes les 30 s")
h.t += C.ESSAI_PAS_S
pret[0] = True
ok(t() == "rendue" and k.ecrits[0]["file"] == LOCAL, "disque prêt : rendue")
r, k, h, notes, t = essai(releve(fichier=LOCAL), Kodi(), existe=lambda c: False)
h.t += C.ESSAIS_S + 1
ok(t() == "rien" and not k.ecrits and en_attente_disque() == [LOCAL], "disque absent 30 min : plus d'essai ce démarrage-ci, position gardée")
# second démarrage avant que le disque soit prêt
pret = [False]
k = Kodi(**{LOCAL: {"resume": {"position": 0}, "playcount": 0}})
r, k, h, notes, t = essai(None, k, existe=lambda c: pret[0], garder=True)
ok(r.en_attente() and t() == "attendre" and not k.ecrits, "second démarrage, disque toujours pas prêt : la position est toujours là")
h.t += C.ESSAI_PAS_S
pret[0] = True
ok(t() == "rendue" and k.ecrits[0]["file"] == LOCAL and not os.path.exists(attente()), "disque prêt au second démarrage : rendue")
# un autre titre lu pendant l'attente n'écrase rien ; deux coupures rapprochées
AUTRE = "smb://serveur/media/Films/Autre (2020)/Autre.mkv"
pret = [False]
k = Kodi(**{LOCAL: {"resume": {"position": 0}, "playcount": 0}, AUTRE: {"resume": {"position": 0}, "playcount": 0}})
r, k, h, notes, t = essai(releve(fichier=LOCAL), k, existe=lambda c: pret[0])
ok(t() == "attendre", "première coupure : position du disque en attente")
rl2 = C.Releve(chemin(), "parent")
rl2.debut(AUTRE, {"type": "movie", "id": 9}, 7000)
rl2.noter(1800, 7000)
ok(en_attente_disque() == [LOCAL] and C.lire(chemin())["fichier"] == AUTRE, "un autre titre est lu : son relevé n'écrase pas la position en attente")
r, k, h, notes, t = essai(None, k, existe=lambda c: pret[0], garder=True)        # seconde coupure pendant cet autre titre
ok(sorted(en_attente_disque()) == sorted([LOCAL, AUTRE]) and not os.path.exists(chemin()), "deux coupures rapprochées : les deux positions sont gardées")
pret[0] = True
ok(t() == "rendue" and sorted(x["file"] for x in k.ecrits) == sorted([LOCAL, AUTRE]) and not os.path.exists(attente()), "puis les deux sont rendues")
k = Kodi()
k.cond["Player.HasMedia"] = True
r, k, h, notes, t = essai(releve(), k)
ok(t() == "attendre" and not k.ecrits, "pendant une lecture : jamais")
k.cond = {"Library.IsScanningVideo": True}
h.t += C.ESSAI_PAS_S
ok(t() == "attendre" and not k.ecrits, "pendant une analyse de la médiathèque : jamais")
k.cond = {}
h.t += C.ESSAI_PAS_S
ok(t() == "rendue", "ensuite : rendue")
r, k, h, notes, t = essai(releve())
r.oublier(FILM)
ok(t() == "rien" and not k.ecrits, "le même titre est relancé avant : Kodi gère, rien n'est écrit")
# autre profil : le fichier de parent n'est ni lu ni effacé par Enfants
p = poser(releve(profil="parent"), "enfants")
r = C.Reprise(p, "Enfants", Horloge())
ok(not r.en_attente() and os.path.exists(p), "même film lancé depuis un autre profil : son fichier n'est ni utilisé ni effacé")
C.effacer(attente("enfants"))
os.remove(p)
r = C.Reprise(chemin("enfants"), "Enfants", Horloge())
ok(not r.en_attente(), "profil sans fichier : rien")
# horloge de la box qui recule au démarrage (pas de pile : 1970 jusqu'à la synchronisation)
vrai_time = C.time.time
C.time = types.SimpleNamespace(time=lambda: 0.0, monotonic=time.monotonic)
r, k, h, notes, t = essai(releve(quand=int(vrai_time()) + 10 * 365 * 86400))
ok(t() == "rendue", "heure de la box qui recule : aucune décision sur l'heure, position rendue")
C.time = time
# fichier abîmé
for d, m in (("{pas du json", "JSON illisible"), ("[1, 2]", "liste"), (json.dumps(releve(pos="3000")), "position en texte"),
             (json.dumps(releve(pos=True)), "booléen"), (json.dumps(releve(pos=-5)), "négatif"), (json.dumps(releve(pos=99999)), "après la fin"),
             (json.dumps(releve(genre="music")), "autre genre"), (json.dumps(releve(fichier="")), "sans fichier"), ("\xff\xfe", "octets illisibles"),
             (json.dumps({k_: v for k_, v in releve().items() if k_ != "profil"}), "sans profil"), ("", "vide")):
    p = poser(d)
    try:
        r = C.Reprise(p, "parent", Horloge())
        bon = not r.en_attente() and not os.path.exists(p)
    except Exception as e:
        bon = False
    ok(bon, "fichier de position abîmé (%s) : ignoré et retiré, sans erreur" % m)

# ------------------------------------------------------------------ 4. dans le vrai service.py (faux modules xbmc minimaux)
class E:
    profil, video, t, duree, item, cond, ecrits, journal, notes = "parent", False, 0.0, 9000.0, {}, {}, [], [], []


class Player:
    def __init__(self, *a): pass
    def isPlayingVideo(self): return E.video
    def getPlayingFile(self): return FILM
    def getTime(self):
        if not E.video: raise RuntimeError("rien")
        return E.t
    def getTotalTime(self): return E.duree


class Monitor:
    def abortRequested(self): return False
    def waitForAbort(self, t=0): return False


def jsonrpc(t):
    q = json.loads(t)
    m, prm = q["method"], q.get("params") or {}
    r = {}
    if m == "Player.GetActivePlayers":
        r = [{"playerid": 1, "type": "video"}] if E.video else []
    elif m == "Player.GetItem":
        r = {"item": dict(E.item)}
    elif m == "Files.GetFileDetails":
        r = {"filedetails": {"file": prm["file"], "resume": {"position": 0, "total": 0}, "playcount": 0}}
    elif m == "Files.SetFileDetails":
        assert not E.video
        E.ecrits.append(prm)
        r = "OK"
    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": r})


def module(nom, **k):
    m = types.ModuleType(nom)
    m.__dict__.update(k)
    sys.modules[nom] = m


ADDON_DATA = os.path.join(TMP, "service")
module("xbmc", Player=Player, Monitor=Monitor, getCondVisibility=lambda c: bool(E.cond.get(c)), executeJSONRPC=jsonrpc, executebuiltin=lambda c: None,
       log=lambda m, l=1: E.journal.append(m), getInfoLabel=lambda k: E.profil if k == "System.ProfileName" else "", LOGINFO=1, LOGWARNING=2, LOGDEBUG=0, LOGERROR=3)
module("xbmcaddon", Addon=lambda i=None: types.SimpleNamespace(getSetting=lambda k: "", getAddonInfo=lambda k: ""))
module("xbmcgui", WindowXMLDialog=object, Dialog=lambda: types.SimpleNamespace(notification=lambda *a: E.notes.append(a[1]), select=lambda *a: -1),
       Window=lambda i=0: types.SimpleNamespace(getProperty=lambda k: "", setProperty=lambda k, v: None), NOTIFICATION_INFO=0, NOTIFICATION_WARNING=1)
module("xbmcvfs", translatePath=lambda p: os.path.join(ADDON_DATA, p.split("://", 1)[-1]), exists=lambda p: True)
sys.path.insert(0, AD + "/resources/lib")
SV = charger("service_reperes", AD + "/service.py")
fichier_service = os.path.join(ADDON_DATA, C.FICHIER.split("://", 1)[-1])
SV.C.ECRITURE_S = 0.05
m = SV.Moteur()
ok(not m.reprise.en_attente(), "démarrage sans coupure : rien en attente")
appels = []
vrai_rpc = SV.S.rpc
SV.S.rpc = lambda *a: appels.append(a) or vrai_rpc(*a)
m.entretien_coupure()
ok(appels == [], "au repos : la boucle du service n'appelle rien")
E.video, E.t, E.item = True, 1500.0, {"type": "movie", "id": 7, "label": "Sables"}
th = threading.Thread(target=m.suivre_coupure, args=(m.gen,), daemon=True)
th.start()
time.sleep(0.8)
ok(C.lire(fichier_service) and C.lire(fichier_service)["pos"] == 1500, "pendant le film : position écrite par le service")
# coupure de courant : le service s'arrête sans rappel de fin ; Kodi redémarre
E.video = False
m.gen += 1
m.coupure_ev.set()
th.join(2)
m2 = SV.Moteur()
ok(m2.reprise.en_attente(), "redémarrage après la coupure : position trouvée")
m2.entretien_coupure()
ok(E.ecrits == [{"file": FILM, "media": "video", "resume": {"position": 1490, "total": 9000}}] and E.notes, "rendue à Kodi par la boucle du service")
SV.S.rpc = vrai_rpc
# arrêt normal : fichier effacé
E.video, E.ecrits = True, []
th = threading.Thread(target=m2.suivre_coupure, args=(m2.gen,), daemon=True)
th.start()
time.sleep(0.8)
ok(os.path.exists(fichier_service), "nouvelle lecture suivie")
E.video = False
m2.onPlayBackStopped()
th.join(2)
ok(not os.path.exists(fichier_service) and not th.is_alive(), "arrêt normal : fichier effacé, fil arrêté")
print("coupure : %d vérifications, toutes vertes" % n)
