#!/usr/bin/env python3
"""Essais de « Mes disques » : éjection (faux montages, fausses commandes udevil / umount / systemctl / hdparm), registre, liste, propriétés du skin (faux Kodi),
et vrai service usb-bibliotheque dans un fil pour prouver qu'une éjection ne lui fait rien retirer ni réanalyser. Aucun accès à la box ni à un vrai disque.
usage : python3 -I scripts/tests/mes-disques-test.py [--mutations]
--mutations : retire les garde-fous un par un et vérifie que les essais échouent à chaque fois."""
import errno, importlib, importlib.util, json, os, runpy, shutil, subprocess, sys, tempfile, time, types, urllib.parse
R = os.environ.get("DISQUES_RACINE") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
ICI = os.path.abspath(os.path.dirname(os.path.abspath(__file__)))
ADD = R + "/plan/am6b/kit/plugin.video.mes.disques"
PATCH = R + "/plan/am6b/kit/af3-patchs/patch-disque-absent.py"
sys.dont_write_bytecode = True

SY, MA, RE, CO, SE = (ADD + "/" + x for x in ("systeme.py", "main.py", "registre.py", "commun.py", "service.py"))
MUTATIONS = [
    (SY, "    if q:\n        return \"occupe\", \", \".join(q)\n", ""),
    (SY, "s not in fixes.values() and re.search(r\"/usb\\d+/\", s) and all(sous_media(x) for x in d.dossiers)", "re.search(r\"/usb\\d+/\", s)"),   # deux barrières qui se recouvrent sur la clé de démarrage : retirées ensemble
    (SY, "    if not (fixes.get(\"/flash\") and fixes.get(\"/storage\")):       # démarrage non identifié : dans le doute, rien\n        return []\n", ""),
    (SY, "re.search(r\"/usb\\d+/\", s) and ", ""),
    (SY, " and all(sous_media(x) for x in d.dossiers)", ""),
    (SY, "os.path.dirname(p) if os.path.exists(p + \"/partition\") else p", "p"),
    (SY, "    r = garde()\n    if r:\n        return r, \"\"\n", ""),
    (SY, "        if garde():\n            return False\n", ""),
    (SY, "(\"umount\", dossier)", "(\"umount\", \"-l\", dossier)"),
    (SY, "(\"udevil\", \"--umount\", source)", "(\"udevil\", \"--umount\", \"-f\", source)"),
    (SY, "            if not monte(source, dossier):\n", "            if True:\n"),
    (SY, "    if not commande(\"sync\", delai=120):\n        return \"ecriture\", \"\"\n", ""),
    (SY, "    if not libere(d.dev):\n        return \"retenu\", \"\"\n", ""),
    (SY, "    commande(\"hdparm\", \"-y\", d.dev)", "    pass"),
    (SY, "not any(d == dossier for _, d, _ in montages()) and ", ""),
    (SY, " and set(os.listdir(oct_(dossier))) <= {oct_(MARQUE)}", ""),
    (SY, "vues.get(s) or ", ""),
    (SY, " - {oct_(MARQUE)}:", ":"),
    (CO, "rpc(\"Player.GetActivePlayers\") != [] or xbmc.Player().isPlaying() or xbmc.getCondVisibility(\"Player.HasMedia\")", "False"),
    (CO, "        journal(\"lecteur illisible : %r\" % (e,), xbmc.LOGWARNING)\n        return \"lecture\"\n", "        pass\n"),
    (CO, "        return \"analyse\"\n", "        return \"\"\n"),
    (CO, "\"enfant\" in nom or \"kids\" in nom or ", ""),
    (CO, " or xbmcgui.Window(10000).getProperty(\"QuiRegarde.Enfant\") == \"1\"", ""),
    (MA, "            if not C.enfant():\n                ejecter", "            if True:\n                ejecter"),
    (MA, "def liste():\n    if C.enfant():\n        return ligne(\"Non disponible dans ce profil\", \"\", lien(action=\"rien\"))\n", "def liste():\n"),
    (MA, "    if C.garde() == \"lecture\":\n        return ligne(\"La liste", "    if False:\n        return ligne(\"La liste"),
    (MA, "    if raison:\n        return dlg.ok(TITRE, MESSAGES[raison])\n", ""),
    (MA, "            if not C.enfant():\n                copies", "            if True:\n                copies"),
    (MA, "    if not nom or raison:\n", "    if not nom:\n"),
    (MA, "    raison = C.garde() or (\"profil\" if C.enfant() else \"\")", "    raison = C.garde()"),
    (MA, "    raison = C.garde() or (\"profil\" if C.enfant() else \"\")", "    raison = \"profil\" if C.enfant() else \"\""),
    (MA, "yeslabel=\"Autoriser\" if oui else \"Ne plus autoriser\", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN", "yeslabel=\"Autoriser\" if oui else \"Ne plus autoriser\""),
    (RE, "d[\"fait\"] is True", "d[\"fait\"]"),
    (RE, " and f.get(\"copies\") is True", ""),
    (SE, "            if accorder and not C.garde():", "            if accorder:"),
    (SE, "accorder = not question_effacer.A.accorder()", "accorder = question_effacer.A.accorder() is None"),
    (RE, " and not (u & la)", ""),
    (RE, " and v.get(\"statut\") in (\"connu\", \"choix\")", ""),
    (RE, "\"1\" if len(la) <= PLACES else \"\"", "\"1\""),
    (SE, "            C.effacer()                                       # état inconnu", "            pass  #"),
]


def mutations():
    rates = 0
    for i, (f, a, b) in enumerate(MUTATIONS, 1):
        with tempfile.TemporaryDirectory(prefix="disques-mut-") as T:
            for d in (ADD, os.path.dirname(PATCH), R + "/plan/am6b/kit/usb-bibliotheque"):
                shutil.copytree(d, T + d[len(R):], ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.ttf"))
            g = T + f[len(R):]; s = open(g, encoding="utf-8").read()
            if s.count(a) != 1:
                sys.exit("mutation %d : texte trouvé %d fois" % (i, s.count(a)))
            open(g, "w", encoding="utf-8").write(s.replace(a, b))
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__)], env=dict(os.environ, DISQUES_RACINE=T), capture_output=True, text=True)
            m = (r.stderr.strip() or r.stdout.strip()).splitlines()[-1:]
            print("%2d %s  %s" % (i, "vue   " if r.returncode else "RATÉE ", m[0][:150] if m else ""), flush=True)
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
        sys.exit("ÉCHEC : " + str(m))


T = tempfile.mkdtemp(prefix="mes-disques-")
sys.path.insert(0, ADD)
import registre as RG
import systeme as S
VRAIE_LIBERATION = S.libere
MEDIA, FAUX = T + "/var/media", T + "/bin"
S.MEDIA, S.MOUNTINFO, S.PROC, S.SYS, S.UUID = MEDIA, T + "/mountinfo", T + "/proc", T + "/sys", T + "/uuid"
S.PAUSE, S.LIBERATION, RG.DOSSIER = 0, 0.2, T + "/cfg"
for d in (MEDIA, FAUX, S.PROC, S.UUID, RG.DOSSIER):
    os.makedirs(d)
JOURNAL, REGLES = T + "/journal", T + "/regles"

# fausses commandes : notent l'appel ; umount et udevil retirent la ligne de mountinfo et le contenu, sauf « occupe » ; udevil retire aussi le dossier
COMMANDE = '''#!%s
import json, os, shutil, sys
T = %r; MEDIA = T + "/var/media"
nom, a = os.path.basename(sys.argv[0]), sys.argv[1:]
open(T + "/journal", "a").write(" ".join([nom] + a) + "\\n")
R = json.load(open(T + "/regles"))
if nom == "sync": sys.exit(R.get("sync", 0))
if nom == "systemctl":
    if a[0] == "list-units": print(R.get("unites", ""))
    sys.exit(0)
if nom not in ("umount", "udevil"): sys.exit(0)
if nom == "udevil" and R.get("sans_udevil"): sys.exit(127)
force = [x for x in a if x in ("-l", "-f")]; cible = a[-1]
L = open(T + "/mountinfo").read().splitlines(); garde, fait = [], []
for l in L:
    c = l.split(); d = c[4].replace("\\\\040", " ")
    (fait if cible in (d, c[-2]) else garde).append((l, d))
if not fait or (R.get("occupe") and not force) or cible in R.get("coince", []): sys.exit(32)
open(T + "/mountinfo", "w").write("\\n".join(l for l, _ in garde) + "\\n")
for _, d in fait:
    shutil.rmtree(d)
    if nom == "umount":
        os.makedirs(d); open(d + "/.udevil-mount-point", "w").close()
        if R.get("reste"): open(d + "/film.mkv", "w").close()
if R.get("apres"): json.dump(dict(R, **R["apres"]), open(T + "/regles", "w"))
''' % (sys.executable, T)
for c in ("umount", "udevil", "systemctl", "hdparm", "sync"):
    open(FAUX + "/" + c, "w").write(COMMANDE); os.chmod(FAUX + "/" + c, 0o755)
CHEMIN = os.environ.get("PATH", ""); os.environ["PATH"] = FAUX      # SEULES les fausses : /tmp en « noexec » fait échouer l'essai, sans jamais atteindre les vraies commandes


def regles(**k):
    json.dump(k, open(REGLES, "w"))


def appels():
    return open(JOURNAL).read().splitlines() if os.path.exists(JOURNAL) else []


def monde(montages, **k):
    """montages : (partition, dossier, uuid, 'usb'|'emmc'). Recrée sysfs, mountinfo, uuid et contenus."""
    for d in (T + "/sys", S.UUID, MEDIA, T + "/fixe"):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(S.SYS + "/dev/block"); os.makedirs(S.SYS + "/class/block"); os.makedirs(S.UUID); os.makedirs(MEDIA)
    lignes = ["22 1 7:0 / / rw - squashfs /dev/loop0 ro"]
    os.makedirs(S.SYS + "/devices/virtual/block/loop0"); os.symlink(S.SYS + "/devices/virtual/block/loop0", S.SYS + "/dev/block/7:0")
    for i, (part, dossier, uuid, genre) in enumerate(montages):
        disque = part.rstrip("0123456789") if genre == "usb" else part.split("p")[0]
        p = "%s/devices/%s/%s" % (S.SYS, "platform/xhci/usb1/1-1/host0/block" if genre == "usb" else "platform/mmc0/block", disque)
        if part != disque:
            p += "/" + part; os.makedirs(p, exist_ok=True); open(p + "/partition", "w").close()
        os.makedirs(p, exist_ok=True)
        os.symlink(p, S.SYS + "/dev/block/8:%d" % i)
        if uuid:
            os.symlink("/dev/" + part, S.UUID + "/" + uuid)
        lignes.append("%d 22 8:%d / %s rw,noatime shared:%d - fuseblk /dev/%s rw" % (40 + i, i, dossier.replace(" ", "\\040"), i, part))
        if dossier.startswith(MEDIA):
            os.makedirs(dossier + "/Films"); open(dossier + "/Films/a.mkv", "w").close()
    open(S.MOUNTINFO, "w").write("\n".join(lignes) + "\n")
    if os.path.exists(JOURNAL):
        os.remove(JOURNAL)
    regles(**k)


CLE = [("sda1", "/flash", "F", "usb"), ("sda2", "/storage", "S", "usb")]
A = ("sdb2", MEDIA + "/Nouveau nom", "UA", "usb")
B = ("sdc1", MEDIA + "/Été", "UB", "usb")
libre = lambda: ""
os.sync = lambda: None
liberes = []
S.libere = lambda dev: liberes.append(dev) or True

# ------------------------------------------------------------ 1. qui peut être proposé
monde(CLE + [A, B]); ok([d.nom for d in S.ejectables()] == ["Nouveau nom", "Été"], "deux disques USB proposés")
ok(S.ejectables()[0].dev == "/dev/sdb", "le disque entier, pas la partition")
monde(CLE + [("sda3", MEDIA + "/Films clé", "C", "usb"), A]); ok([d.nom for d in S.ejectables()] == ["Nouveau nom"], "une partition de films sur la clé de démarrage n'est jamais proposée")
monde([("mmcblk0p1", "/flash", "F", "emmc"), ("mmcblk0p2", "/storage", "S", "emmc"), ("mmcblk1p1", MEDIA + "/Carte", "X", "emmc"), A])
ok([d.nom for d in S.ejectables()] == ["Nouveau nom"], "stockage interne ou carte : jamais proposés")
monde([A]); ok(S.ejectables() == [] and S.ejecter("Nouveau nom", libre)[0] == "absent" and not appels(), "démarrage non identifié : rien n'est proposé ni touché")
monde([CLE[0], A]); ok(S.ejectables() == [], "/storage non identifié : rien")
monde(CLE + [A, ("sdb1", "/mnt/autre", "Z", "usb")]); ok(S.ejectables() == [], "disque aussi monté hors de /var/media : jamais proposé")
os.remove(S.MOUNTINFO)
try:
    S.ejectables(); ok(False, "montages illisibles : exception attendue")
except S.Illisible:
    ok(True, "")

# ------------------------------------------------------------ 2. éjection
U = "udevil-mount@-dev-sda1.service loaded active exited Udevil\nudevil-mount@-dev-sdb2.service loaded active exited Udevil"
monde(CLE + [A, B], unites=U); r = S.ejecter("Nouveau nom", libre); J = appels()
ok(r == ("ok", "") and not os.path.exists(A[1]) and "Nouveau" not in open(S.MOUNTINFO).read(), "éjecté : %s" % (r,))
ok(J[0] == "sync" and J[1] == "udevil --umount /dev/sdb2" and J[-2:] == ["systemctl stop udevil-mount@-dev-sdb2.service", "hdparm -y /dev/sdb"], "ordre : sync, démontage, unité, veille : %s" % J)
ok(liberes[-1] == "/dev/sdb" and os.path.exists(B[1] + "/Films/a.mkv") and "/flash" in open(S.MOUNTINFO).read(), "les autres disques ne bougent pas")
ok(S.ejecter("Nouveau nom", libre)[0] == "absent", "déjà éjecté")
monde(CLE + [A], unites="udevil-mount@dev-sdb2.service loaded active"); S.ejecter("Nouveau nom", libre)
ok("systemctl stop udevil-mount@-dev-sdb2.service" in appels(), "unité non trouvée : nom de repli")
monde(CLE + [A], unites="autre-udevil-mount@\\x2ddev-sdb2.service x"); ok(S.unites(["/dev/sdb2"]) == ["udevil-mount@-dev-sdb2.service"], "sans correspondance : repli")
monde(CLE + [A], unites="udevil-mount@\\x2fdev\\x2fsdb2.service loaded active"); ok(S.unites(["/dev/sdb2"]) == ["udevil-mount@\\x2fdev\\x2fsdb2.service"], "le nom relevé sur la box l'emporte")

monde(CLE + [A], occupe=True); r = S.ejecter("Nouveau nom", libre)
ok(r[0] == "occupe" and os.path.exists(A[1] + "/Films/a.mkv") and not [x for x in appels() if x.startswith(("hdparm", "systemctl stop"))], "occupé : refus, rien d'autre n'est fait %s" % (r,))
ok(len([x for x in appels() if x.startswith("udevil")]) == S.ESSAIS and not any(" -l" in x or " -f" in x for x in appels()), "trois essais, jamais forcé ni paresseux")
monde(CLE + [A], sans_udevil=True); r = S.ejecter("Nouveau nom", libre)
ok(r[0] == "ok" and "umount " + A[1] in appels() and not any(" -l" in x or " -f" in x for x in appels()) and not os.path.exists(A[1]), "sans udevil : umount simple, dossier vide retiré")
monde(CLE + [A], sans_udevil=True, reste=True); S.ejecter("Nouveau nom", libre); ok(os.path.exists(A[1] + "/film.mkv") and os.path.exists(A[1] + "/.udevil-mount-point"), "un dossier qui n'est pas vide n'est pas nettoyé")
monde(CLE + [A]); shutil.rmtree(A[1] + "/Films"); open(A[1] + "/.udevil-mount-point", "w").close(); S.nettoyer(A[1]); ok(os.path.exists(A[1] + "/.udevil-mount-point"), "dossier encore monté : rien n'y est effacé")
monde(CLE + [A], sync=1); ok(S.ejecter("Nouveau nom", libre)[0] == "ecriture" and appels() == ["sync"], "écritures non terminées : arrêt")
monde(CLE + [A]); S.libere = lambda dev: False; ok(S.ejecter("Nouveau nom", libre)[0] == "retenu" and not any(x.startswith("hdparm") for x in appels()), "encore tenu après le démontage : dit, pas de veille"); S.libere = lambda dev: True
for raison in ("lecture", "analyse"):
    monde(CLE + [A]); ok(S.ejecter("Nouveau nom", lambda: raison)[0] == raison and appels() == [] and os.path.exists(A[1] + "/Films/a.mkv"), raison + " : rien n'est lancé")
monde(CLE + [A]); suite = iter(["", "lecture", "lecture", "lecture"]); r = S.ejecter("Nouveau nom", lambda: next(suite))
ok(r[0] == "lecture" and appels() == ["sync"] and os.path.exists(A[1]), "film lancé pendant la fin des écritures : arrêt avant le démontage")
A1 = ("sdb1", MEDIA + "/Aa", "U1", "usb")
monde(CLE + [A, A1]); ok(S.ejectables()[0].nom == "Aa + Nouveau nom" and S.ejecter("Aa + Nouveau nom", libre)[0] == "ok" and not os.path.exists(A1[1]), "deux partitions : le disque entier")
monde(CLE + [A, A1], coince=["/dev/sdb1", A1[1]]); ok(S.ejecter("Aa + Nouveau nom", libre)[0] == "partiel" and not any(x.startswith("hdparm") for x in appels()), "une partition coincée : dit, pas de veille")

# programme qui lit encore le disque
def processus(pid, nom, cible, genre="fd"):
    shutil.rmtree(S.PROC); os.makedirs("%s/%d/fd" % (S.PROC, pid)); open("%s/%d/comm" % (S.PROC, pid), "w").write(nom + "\n")
    os.symlink(cible, "%s/%d/%s" % (S.PROC, pid, "fd/3" if genre == "fd" else genre))
monde(CLE + [A, B])
for nom, cible, genre in (("kodi.bin", A[1] + "/Films/a.mkv", "fd"), ("sh", A[1], "cwd"), ("python3", A[1] + "/Films", "fd")):
    processus(77, nom, cible, genre); ok(S.ejecter("Nouveau nom", libre) == ("occupe", nom) and appels() == [], "%s ouvert par %s : refus avant toute commande" % (genre, nom))
processus(77, "kodi.bin", MEDIA + "/Nouveau nom 2/a.mkv"); ok(S.occupants([A[1]]) == [], "un nom voisin ne compte pas")
processus(77, "ntfs-3g", "/dev/sdb2"); ok(S.occupants([A[1]]) == [], "le pilote NTFS n'est pas un occupant")
processus(77, "kodi.bin", B[1] + "/x.mkv"); ok(S.occupants([B[1]]) == ["kodi.bin"], "nom accentué")
shutil.rmtree(S.PROC); os.makedirs(S.PROC)

# ouverture exclusive : attend, puis renonce
f0 = T + "/faux-disque"; open(f0, "w").close(); vrai_open, suites = os.open, []
def faux_open(p, fl, *a):
    if p == f0 and fl & os.O_EXCL and suites:
        e = suites.pop(0) if len(suites) > 1 else suites[0]
        if e: raise OSError(e, "x")
    return vrai_open(p, fl, *a)
os.open = faux_open
suites[:] = [errno.EBUSY, 0]; S.LIBERATION = 5; ok(VRAIE_LIBERATION(f0), "attend la fin d'écriture"); S.LIBERATION = 0.2
suites[:] = [errno.EBUSY]; ok(not VRAIE_LIBERATION(f0), "toujours tenu : dit non")
suites[:] = [errno.ENXIO]; ok(VRAIE_LIBERATION(f0), "déjà débranché"); os.open = vrai_open

# ------------------------------------------------------------ 3. registre et propriétés
def registre(volumes, adopter=(), etat=None):
    json.dump({"version": 1, "a_adopter": list(adopter), "volumes": volumes}, open(RG.DOSSIER + "/disques.json", "w")); json.dump(etat or {}, open(RG.DOSSIER + "/etat.json", "w"))
registre({"UA": {"label": "Nouveau nom", "statut": "connu"}, "UZ": {"label": "Séries B", "statut": "choix"}, "UR": {"label": "Perso", "statut": "refus"}, "UQ": {"label": "Vacances", "statut": "sans-reponse"}}, ["Vieux"], {".TEST-STREAM-hors-ligne": {}, "Nouveau nom": {}})
monde(CLE + [A, B]); ok(RG.debranches() == ["Séries B", "Vieux"], "débranchés : connus seulement, sans refusés ni dossiers d'essai : %s" % RG.debranches())
ok(S.presents() == {"Nouveau nom": "UA", "Été": "UB"}, "présents, avec leur identifiant")
monde(CLE + [("sdb2", MEDIA + "/Nouveau nom-2", "UA", "usb")]); ok("Nouveau nom" not in RG.debranches(), "même volume sous un autre nom de montage : pas « débranché »")
monde(CLE); os.makedirs(A[1]); open(A[1] + "/.udevil-mount-point", "w").close(); ok("Nouveau nom" in RG.debranches(), "dossier vide laissé par un montage : débranché")
os.makedirs(MEDIA + "/Dossier/x"); ok("Dossier" in S.presents(), "dossier non vide : présent, comme pour usb-bibliotheque")
monde(CLE + [B]); p = RG.proprietes(); ok(p["Suivi"] == "1" and p["Present1"] == B[1] + "/" and p["Present2"] == "-" and p["Absent1"] == A[1] + "/" and p["Nom1"] == "Nouveau nom", p)
monde(CLE + [("sd%s1" % c, MEDIA + "/D" + c, "U" + c, "usb") for c in "bcdefgh"]); ok(RG.proprietes()["Suivi"] == "", "plus de sept disques branchés : aucun titre signalé à tort")
json_ok = open(RG.DOSSIER + "/disques.json").read(); open(RG.DOSSIER + "/disques.json.bak", "w").write(json_ok); open(RG.DOSSIER + "/disques.json", "w").write("{abîmé")
ok("UZ" in RG.connus().get("Séries B", ()), "registre abîmé : copie du service"); open(RG.DOSSIER + "/disques.json", "w").write(json_ok)
ok(S.taille(1.84e12) == "1,8 To" and S.taille(320.2e9) == "320 Go", "tailles")

# ------------------------------------------------------------ 4. faux Kodi
K = types.SimpleNamespace(joueurs=[], muet=False, cond=set(), profil="home", prop={}, ok=[], choix=0, oui=True, listes=[], items=[], fichier="", ordres=[], totaux={}, filtres=[])


class Element:
    def __init__(self, a="", b="", offscreen=False): self.a, self.b, self.menu = a, b, []
    def getVideoInfoTag(self): return types.SimpleNamespace(setTitle=str, setTagLine=str, setPlot=str)
    def setArt(self, a): pass
    def setProperty(self, k, v): pass
    def addContextMenuItems(self, m): self.menu = m


class Fenetre:
    def __init__(self, i): pass
    def getProperty(self, k): return K.prop.get(k, "")
    def setProperty(self, k, v): K.prop[k] = v
    def clearProperty(self, k): K.prop.pop(k, None)


class Dialogue:
    def ok(self, t, m): K.ok.append(m); return True
    def select(self, t, o): K.listes.append(o); return K.choix
    def yesno(self, t, m, **k): K.listes.append((m, k.get("defaultbutton"))); return K.oui


def rpc(s):
    q = json.loads(s); m, p = q["method"], q.get("params", {})
    if m == "Player.GetActivePlayers":
        r = {"error": {}} if K.muet else {"result": K.joueurs}
    elif m.endswith("Details"): r = {"result": {m[16:].lower(): {"file": K.fichier}}}
    else:
        K.filtres.append(p["filter"]); r = {"result": {"limits": {"total": K.totaux.get((m[16:], p["filter"]["value"]), 0)}}}
    return json.dumps(r)


class JoueurKodi:
    def isPlaying(self): return False


mod = lambda nom, **k: sys.modules.__setitem__(nom, types.SimpleNamespace(**k))
mod("xbmc", LOGINFO=1, LOGWARNING=2, LOGERROR=3, log=lambda *a: None, executeJSONRPC=rpc, Player=JoueurKodi, getCondVisibility=lambda c: c in K.cond,
    getInfoLabel=lambda l: K.profil if l == "System.ProfileName" else "", executebuiltin=lambda b: K.ordres.append(b), Monitor=None)
mod("xbmcgui", Window=Fenetre, Dialog=Dialogue, DialogProgressBG=lambda: types.SimpleNamespace(create=lambda *a: None, close=lambda: None), ListItem=Element, DLG_YESNO_NO_BTN=10)
mod("xbmcaddon", Addon=lambda: types.SimpleNamespace(getAddonInfo=lambda i: "icone"))
mod("xbmcplugin", addDirectoryItem=lambda h, u, li, d: K.items.append((li.a, li.b, u, li.menu)), setContent=lambda *a: None, endOfDirectory=lambda *a, **k: None)
import commun as C


def lancer(q="", h="-1"):
    K.ok.clear(); K.listes.clear(); K.items.clear()
    sys.argv = ["plugin://plugin.video.mes.disques/", h, q]; runpy.run_path(ADD + "/main.py", run_name="__main__"); return K.ok[-1] if K.ok else None


EJ = "?action=ejecter"
monde(CLE + [B, A]); m = lancer(EJ); ok("tu peux le débrancher" in m and "Nouveau nom" in m and "libres sur" in K.listes[0][0] and not os.path.exists(A[1]) and K.prop["MesDisques.Absent1"] == A[1] + "/", "menu Alimentation : choisir, éjecter, dire, prévenir le skin (%s)" % m)
ok("MesDisques.Ejection" not in K.prop, "témoin d'éjection rendu")
monde(CLE + [A]); K.choix = -1; ok(lancer(EJ) is None and appels() == [], "Retour : rien"); K.choix = 0
monde(CLE); ok("Aucun disque" in lancer(EJ), "aucun disque")
for nom, pose in (("lecture ou pause", dict(joueurs=[{"playerid": 1}])), ("Kodi muet", dict(muet=True)), ("média ouvert", dict(cond={"Player.HasMedia"})), ("analyse", dict(cond={"Library.IsScanningVideo"}))):
    monde(CLE + [A]); av = dict(K.__dict__); K.__dict__.update(pose); m = lancer(EJ); K.__dict__.update(av)
    ok(("analyse" if nom == "analyse" else "lecture") in m and appels() == [] and K.listes == [] and os.path.exists(A[1]), "%s : refus clair avant toute question (%s)" % (nom, m))
for pose in (dict(profil="Enfants"), dict(prop={"QuiRegarde.Enfant": "1"})):
    monde(CLE + [A]); av = dict(K.__dict__); K.__dict__.update(pose); ok(lancer(EJ) is None and appels() == [], "profil enfant : rien ne s'ouvre"); lancer("", "1"); ok(len(K.items) == 1 and "Nouveau" not in str(K.items), "profil enfant : liste vide"); K.__dict__.update(av)
monde(CLE + [A], occupe=True); m = lancer(EJ); ok("encore utilisé" in m and "Ne le débranche pas" in m, m)
processus(77, "kodi.bin", A[1] + "/a.mkv"); ok("par Kodi" in lancer(EJ), "dit par qui"); shutil.rmtree(S.PROC); os.makedirs(S.PROC)
monde(CLE + [A]); os.remove(REGLES); os.remove(S.MOUNTINFO); m = lancer(EJ); ok("Ne débranche pas" in m, "montages illisibles : jamais un silence")
# liste
monde(CLE + [A, B]); K.totaux = {("Movies", A[1] + "/"): 120, ("Episodes", A[1] + "/"): 1, ("Episodes", MEDIA + "/Séries B/"): 33}; lancer("", "1"); L = {x[0]: x for x in K.items}
ok(list(L) == ["Nouveau nom", "Été", "Séries B", "Vieux"], "ordre : branchés puis débranchés %s" % list(L))
ok("Branché" in L["Nouveau nom"][1] and "120 films · 1 épisode" in L["Nouveau nom"][1] and "libres" in L["Nouveau nom"][1] and L["Séries B"][1] == "Débranché · 33 épisodes" and "rien dans la bibliothèque" in L["Vieux"][1], L)
ok(L["Nouveau nom"][3][0][0] == "Éjecter" and not L["Séries B"][3] and "rien" in L["Séries B"][2], "Éjecter : seulement s'il est branché")
q = "?" + L["Nouveau nom"][2].split("?")[1]; K.oui = False; ok(lancer(q) is None and appels() == [] and K.listes[0][1] == 10, "depuis la liste : confirmation, « Annuler » présélectionné"); K.oui = True
ok("tu peux" in lancer(q) and os.path.exists(B[1]), "depuis la liste : le bon disque")
monde(CLE + [A]); K.joueurs = [1]; K.filtres.clear(); lancer("", "1"); ok(len(K.items) == 1 and "lecture arrêtée" in K.items[0][0] and not K.filtres, "liste fermée pendant une lecture"); K.joueurs = []
monde(CLE); registre({}); lancer("", "1"); ok(K.items[0][0] == "Aucun disque connu", "liste vide : dit"); open(RG.DOSSIER + "/disques.json", "w").write(json_ok)
# brancher
monde(CLE); K.fichier = A[1] + "/Films/a.mkv"; ok("Branche « Nouveau nom »" in lancer("?action=brancher&dbtype=movie&dbid=4"), K.ok); ok("Branche le disque" in lancer("?action=brancher"), "sans fiche")
monde(CLE + [A]); ok("rebranché" in lancer("?action=brancher&dbtype=episode&dbid=4"), "rebranché entre-temps")
# service
vues = []
class Moniteur:
    pas = [lambda: None]
    def abortRequested(self): return not self.pas
    def waitForAbort(self, s): vues.append(dict(K.prop)); self.pas.pop(0)(); return not self.pas
sys.modules["xbmc"].Monitor = Moniteur
import service
compte = []; vraie = C.publier; C.publier = lambda: (compte.append(1), vraie())
Moniteur.pas = [lambda: None, lambda: monde(CLE), lambda: os.remove(S.MOUNTINFO), lambda: monde(CLE + [A]), lambda: None]
monde(CLE + [A]); K.prop.clear(); service.main()
ok([v.get("MesDisques.Suivi") for v in vues] == ["1", "1", "1", None, "1"] and vues[0]["MesDisques.Present1"] == A[1] + "/" and vues[2]["MesDisques.Nom1"] == "Nouveau nom", "service : suit les branchements, se tait si l'état est inconnu : %s" % vues)
ok(len(compte) == 3 and "MesDisques.Suivi" not in K.prop, "service : ne recalcule que sur changement, efface en partant (%d)" % len(compte))

# service : un effacement coupé est repris au démarrage et à chaque branchement, jamais pendant une lecture ni une copie
import question_effacer
class Lecteur:
    def pas(self): pass
question_effacer.Suivi = Lecteur; reprises, rep = [], [False, False, True, True]; vrai_accord = question_effacer.A.accorder
question_effacer.A.accorder = lambda: reprises.append(len(K.joueurs)) or rep.pop(0)
K.joueurs = [1]; Moniteur.pas = [lambda: None, lambda: K.joueurs.clear()] + [lambda: None] * 6; monde(CLE + [A]); service.main(); ok(reprises == [0, 0, 0], "jamais pendant une lecture ; réessayé tant que ce n'est pas fait, puis plus jamais (%d)" % len(reprises))
reprises.clear(); Moniteur.pas = [lambda: None, lambda: None, lambda: monde(CLE + [A, B]), lambda: None]; rep[:] = [True] * 9; service.main(); ok(len(reprises) == 2, "démarrage, puis branchement (%d)" % len(reprises)); question_effacer.A.accorder = vrai_accord

# recevoir les copies de la station : changer d'avis
FAUX_PY = FAUX + "/python3"
def service_copies(sortie): open(FAUX_PY, "w").write("#!/bin/sh\necho \"$@\" >> %s\nprintf '%%s\\n' '2026-01-01 journal' '%s'\n" % (JOURNAL, sortie)); os.chmod(FAUX_PY, 0o755)
def demandes(): return [x for x in appels() if x.endswith((" oui", " non"))]
FAIT, CP = '{"fait": true, "raison": ""}', "?action=copies&id=UA"
def disques_a(**k): registre({"UA": dict({"label": "Nouveau nom", "statut": "connu"}, **k), "UB": {"label": "Été", "statut": "connu"}}); monde(CLE + [A, B]); service_copies(FAIT)
disques_a(); lancer("", "1"); L = {x[0]: x for x in K.items}; ok(L["Nouveau nom"][3][1] == ("Recevoir les copies de la station", "RunPlugin(plugin://plugin.video.mes.disques/?action=copies&id=UA)") and "copies" not in L["Nouveau nom"][1], L["Nouveau nom"])
m = lancer(CP); ok("peut recevoir" in m and K.listes == [("Laisser la station copier des films sur « Nouveau nom » ?", 10)] and demandes() == ["-B %s/usb-bibliotheque.py copies UA oui" % RG.DOSSIER], "autoriser : « Annuler » choisi d'avance %s" % demandes())
disques_a(copies=True); lancer("", "1"); L = {x[0]: x for x in K.items}; ok(L["Nouveau nom"][3][1][0] == "Ne plus recevoir les copies de la station" and "reçoit les copies" in L["Nouveau nom"][1] and "copies" not in L["Été"][1], L["Nouveau nom"])
m = lancer(CP); ok("ne recevra plus" in m and "déjà copiés restent" in K.listes[0][0] and demandes()[-1].endswith("copies UA non"), "retirer l'autorisation"); av = json.load(open(RG.DOSSIER + "/disques.json")); ok(av["volumes"]["UA"]["copies"] is True, "l'add-on n'écrit jamais disques.json")
disques_a(); K.oui = False; ok(lancer(CP) is None and demandes() == [], "Annuler : rien"); K.oui = True
service_copies('{"fait": false, "raison": "il doit d%sabord être rangé"}' % "’"); ok("Rien n'est changé pour « Nouveau nom » : il doit" in lancer(CP), "refus du service : dit tel quel")
for mauvais in ("", "x", "[]", '{"fait": 1, "raison": "?"}'): service_copies(mauvais); ok("Rien n'est changé" in lancer(CP), "réponse illisible : jamais « fait » (%s)" % mauvais)
os.remove(FAUX_PY); ok("n'a pas répondu" in lancer(CP), "service absent"); service_copies(FAIT)
for pose in (dict(joueurs=[1]), dict(cond={"Library.IsScanningVideo"}), dict(muet=True)):
    disques_a(); av = dict(K.__dict__); K.__dict__.update(pose); m = lancer(CP); K.__dict__.update(av); ok(m and K.listes == [] and demandes() == [], "lecture ou analyse : refus avant la question")
for pose in (dict(profil="Enfants"), dict(prop={"QuiRegarde.Enfant": "1"})):
    disques_a(); av = dict(K.__dict__); K.__dict__.update(pose); lancer(CP); K.__dict__.update(av); ok(K.listes == [] and K.ok == [] and demandes() == [], "profil Enfants : rien ne s'ouvre")
class Lent(Dialogue):
    def yesno(self, *a, **k): Lent.apres(); return True
sys.modules["xbmcgui"].Dialog = Lent
for apres in (lambda: K.joueurs.append(1), lambda: K.prop.__setitem__("QuiRegarde.Enfant", "1")):
    disques_a(); Lent.apres = staticmethod(apres); m = lancer(CP); K.joueurs = []; K.prop.pop("QuiRegarde.Enfant", None); ok("Rien n'est changé" in m and demandes() == [], "lecture ou profil Enfants pendant la question")
sys.modules["xbmcgui"].Dialog = Dialogue
disques_a(); ok("n'est plus branché" in lancer("?action=copies&id=INCONNU") and "n'est plus branché" in lancer("?action=copies") and demandes() == [], "identifiant inconnu ou absent"); os.remove(FAUX_PY)

# ------------------------------------------------------------ 5. condition posée dans le skin
sp = importlib.util.spec_from_file_location("patch", PATCH); P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)


def vrai(cond, fichier, prop):
    """Évalue la condition comme Kodi 21 (GUIInfoManager) : sans casse, une propriété vide « commence » tout."""
    def v(x): return fichier if x == P.F else prop.get(x[len("Window(Home).Property("):-1], "") if x.startswith("Window(Home)") else x
    for t in cond.strip("[]").split(" + "):
        non = t.startswith("!"); f, a = t.lstrip("!").split("(", 1); a = a[:-1]; i = a.rindex(",Window(") if ",Window(" in a else a.rindex(",")
        x, y = v(a[:i]).lower(), v(a[i + 1:]).lower()
        if (x.startswith(y) if f.endswith("StartsWith") else x == y) == non: return False
    return True


S.MEDIA = "/var/media"
prop = {"MesDisques." + k: v for k, v in dict({"Present%d" % i: "-" for i in range(1, 7)}, Present1="/var/media/Nouveau nom/", Suivi="1").items()}
ok(vrai(P.COND, "/var/media/Séries B/x.mkv", prop) and vrai(P.COND, "/var/media/Nouveau nom 2/x.mkv", prop), "skin : disque absent signalé, nom voisin compris")
ok(not vrai(P.COND, "/var/media/Nouveau nom/x.mkv", prop) and not vrai(P.COND, "smb://10.0.0.10/media/movies/x.mkv", prop) and not vrai(P.COND, "", prop), "skin : disque présent, station, rien : pas signalés")
ok(not vrai(P.COND, "/var/media/Séries B/x.mkv", {}) and not vrai(P.COND, "/var/media/Séries B/x.mkv", dict(prop, **{"secours.actif": "1"})), "skin : add-on absent ou secours actif : comme avant")
S.MEDIA = MEDIA

# ------------------------------------------------------------ 6. patch du skin
W = T + "/skin"; os.makedirs(W); FS = [W + "/" + x for x in ("l.xml", "a.xml", "b.xml")]
APP = '<include><!-- DISPO-BADGE-APPEL:debut --><include content="Object_DispoBadge" /><!-- DISPO-BADGE-APPEL:fin -->\n</include>\n'
SEANCE = "        <!-- SEANCE-DEPART:debut -->\n"
BASES = ["<includes>\n" + P.A_DEFS + "    </include>\n" + APP * 2 + "</includes>\n", "<includes>\n" + P.A_ACTION + "        <!-- SECOURS:debut -->\n" + P.SECOURS + SEANCE + "        <value>x</value>\n    </variable>\n</includes>\n",
         "<includes>\r\n".replace("\r", "") + P.A_LABEL + "        <value>Lire</value>\n    </variable>\n</includes>\n"]


def poser(mode): r = subprocess.run([sys.executable, "-I", PATCH, mode] + FS, capture_output=True, text=True); return r.returncode, r.stdout + r.stderr
def ecrire(b): [open(f, "w", encoding="utf-8", newline="").write(x) for f, x in zip(FS, b)]
def relire(): return [open(f, encoding="utf-8", newline="").read() for f in FS]
ecrire(BASES); ok("absent" in poser("verifier")[1], "patch absent"); ok(poser("appliquer")[0] == 0, "pose"); pose = relire()
ok(poser("verifier")[1].strip() == "present" and pose[1].index("SECOURS:fin") < pose[1].index("DISQUE-ABSENT:debut") < pose[1].index("SEANCE-DEPART") and pose[0].count('content="Object_DisqueAbsentBadge"') == 2, "après le secours, avant la séance, deux pastilles")
poser("appliquer"); ok(relire() == pose, "idempotent"); ok(poser("retour")[0] == 0 and relire() == BASES, "retour à l'octet près")
x = list(pose); x[1] = x[1].replace(P.ACTION, "").replace("        <value>x", P.ACTION + "        <value>x"); ecrire(x); ok("absent" in poser("verifier")[1], "séance reposée devant : vu"); poser("appliquer"); ok(relire() == pose, "remis en place")
x = list(BASES); x[2] = x[2].replace("Label_DialogInfo", "Autre"); ecrire(x); ok(poser("appliquer")[0] == 2 and relire() == x, "ancre absente : refus, rien écrit")

# ------------------------------------------------------------ 7. vrai service usb-bibliotheque
os.environ["DN_KIT"] = R + "/plan/am6b/kit/usb-bibliotheque"
os.environ["PATH"] = CHEMIN
sp = importlib.util.spec_from_file_location("dn", ICI + "/disque-neuf-test.py"); DN = importlib.util.module_from_spec(sp); sp.loader.exec_module(DN)
b = DN.Banc()
try:
    b.disque("Nouveau nom", "UUID-A", ["Films/Un (2001)/Un (2001).mkv", "Séries/S/S S01E01.mkv"]); b.demarrer(); b.attendre("scan terminé"); b.tourner(30)
    import sqlite3
    c = sqlite3.connect(b.profil + "/Database/MyVideos131.db"); c.execute("insert into files values (1, (select idPath from path where strPath like '%Films/'), 'Un.mkv', 1, 'hier')"); c.execute("insert into movie values (1, 1)"); c.commit(); c.close()
    def photo():
        c = sqlite3.connect(b.profil + "/Database/MyVideos131.db"); r = [c.execute("select * from " + t).fetchall() for t in ("path", "files", "movie", "episode")]; c.close()
        return r, [open(b.cfg + "/" + f).read() for f in ("disques.json", "etat.json")], open(b.profil + "/sources.xml").read()
    avant, scans, autres = photo(), list(b.scans()), [m for m, _ in b.kodi.appels if m not in ("VideoLibrary.Scan", "GUI.ShowNotification", "JSONRPC.Ping")]
    ok(avant[0][2] and len(scans) == 2 and not autres, "préparation : disque connu, analysé une fois %s" % ((scans, autres),))
    S.MEDIA, S.UUID, RG.DOSSIER = b.media, b.t + "/uuid", b.cfg
    lire = S.montages; S.MOUNTINFO = b.t + "/mountinfo"; monde_sys = T + "/sys2"; S.SYS = monde_sys
    for mm, p in (("8:0", "usb1/block/sdb"), ("9:1", "usb1/block/sda")):
        os.makedirs("%s/%s" % (monde_sys, p)); os.makedirs(monde_sys + "/dev/block", exist_ok=True); os.symlink("%s/%s" % (monde_sys, p), "%s/dev/block/%s" % (monde_sys, mm))
    S.montages = lambda: lire() + [("9:1", "/flash", "/dev/sda1"), ("9:1", "/storage", "/dev/sda2")]
    faites = []
    def commande(*a, delai=0):
        faites.append(a[0])
        if a[0] == "udevil" and refus[0]: return False
        if a[0] == "udevil": b.retirer("Nouveau nom")
        return True
    S.commande, S.unites = commande, lambda s: []
    refus = [True]; j = b.journal(); ok(S.ejecter("Nouveau nom", libre)[0] == "occupe", "service : éjection refusée"); b.tourner(60)
    ok(photo() == avant and b.scans() == scans and b.journal() == j, "éjection refusée : le service ne voit rien, n'analyse rien")
    refus[0] = False; ok(S.ejecter("Nouveau nom", libre) == ("ok", "") and "hdparm" in faites, "service : éjecté"); b.attendre("disque retiré : Nouveau nom (rien n'est supprimé"); b.tourner(60)
    ok(photo() == avant and b.scans() == scans, "éjection : ni fiche, ni « vu », ni source, ni registre changés ; aucune analyse")
    ok(not [m for m, _ in b.kodi.appels if "Clean" in m or "Remove" in m] and RG.debranches() == ["Nouveau nom"], "aucun nettoyage ; « Mes disques » le dit débranché")
    d = json.load(open(b.cfg + "/disques.json")); d["volumes"]["UUID-A"]["copies"] = True; json.dump(d, open(b.cfg + "/disques.json", "w"))
    ok(RG.copies("uuid-a") and RG.regler_copies("UUID-A", False) == "" and not RG.copies("UUID-A") and json.load(open(b.cfg + "/disques.json"))["volumes"]["UUID-A"]["copies"] is False, "vrai service : autorisation retirée par la vraie commande")
    ok("pas branché" in RG.regler_copies("UUID-A", True) and not RG.copies("UUID-A"), "vrai service : jamais autorisé sans le disque")
    json.dump(json.loads(avant[1][0]), open(b.cfg + "/disques.json", "w"))
    b.disque("Nouveau nom", "UUID-A"); b.attendre("scan terminé", 2); b.tourner(30)
    ap = photo(); ok(ap[0] == avant[0] and ap[2] == avant[2] and not b.fenetres() and RG.debranches() == [], "rebranché : reconnu sans question, mêmes fiches")
finally:
    b.fin()
shutil.rmtree(T)
print("mes-disques : %d contrôles, tout passe" % n)
