#!/usr/bin/env python3
"""Essais HERMÉTIQUES des gardes de lecture et de KODI-VERROU (reprise-20261227, lot kodi-verrous ; MATRICE-20261226 « Verrous Kodi »).
Jamais la vraie box, jamais le vrai verrou : faux « kodi-rpc », « curl », « ssh », « scp » dans un PATH d'essai ; copies des scripts dans une pile
temporaire (/srv/media-stack remplacé par le dossier d'essai) ; secrets factices. Aucun réseau (sauf la boucle locale, inutilisée).

1. garde-kodi.sh : états libre / lecture / muet / réponse illisible / pause d'absence (faux kodi-rpc, puis 1b : vrai transport lib_commun contre un faux Kodi HTTP local) ; création exclusive du verrou (course de 25 prises : une
   seule gagne) ; remise seulement du nôtre ; texte avec pid lu par verrous.examiner (jamais périmé tant que le porteur vit) ; --forcer.
2. kodi-trident.sh : refus pendant une lecture, verrou tenu, Kodi muet, pause d'absence, menus récents, --forcer sans terminal ; passe box libre
   (verrou tenu pendant l'arrêt de Kodi, rendu à la fin) ; --forcer au terminal passe outre « muet » mais pas une lecture ; Kodi relancé si échec.
3. dispo-kodi.sh --capture, demandes-kodi.sh, demandes-rangee.sh : Kodi muet = occupé (l'ancien grep comptait 0 lecteur) ; capture refusée
   pendant une lecture ou sous le verrou d'un autre.
4. box-hdmi-garde.sh et box-bouton-marche.sh : verrou d'un autre jamais écrasé ; --retour de hdmi-garde gardé (lecture, verrou pris).
5. soiree-verrou.sh : pid écrit, verrou jamais périmé pendant la soirée, attend le verrou d'un autre, rendu sur SIGTERM.
6. kodi_verrou.py (écrivains Python) : O_EXCL, course, remise du seul nôtre ; nettoyage-cible, trailarr, fonds le PRENNENT ; af3-patchs revérifie
   la lecture avant de relancer le service LPM.
7. (audits-20261227) installer-box.sh --retour contre un faux hôte (KODI_FAUX) : Kodi muet = refus (sauf --forcer au terminal), lecture,
   KODI-VERROU d'un autre, pause d'absence ; box libre ou Kodi arrêté : retour fait, verrou tenu pendant l'arrêt puis rendu.
8. (audits-20261227) trident_lib.verrou_prendre / verrou_rendre : pid écrit, jamais périmé tant que le porteur vit, remise ratée journalisée.
9. (audits-20261227) pause d'absence : af3-patchs.sh (code 75, aucune connexion) ; box-restauration-test.py --kodi (comparaison sautée).
10. (audits-20261227) kodi-scan-cible.py : verrou absent / d'un autre / soirée, lecture, Kodi muet, pause d'absence = refus ; verrou du parent + box libre = scan.
    (trident-ranger-genres-20261229) mode « series » : cas nominal (code 0, dossiers du manifeste de renommage), scan précédent actif (code 1 et liste), refus à 03:00.
11. (audits-20261227) reperes-calcul.py, kodi-ecran-noir.py, box-restauration-test.py passent par lib_commun.kodi_rpc (faux Kodi HTTP local).
usage : python3 -I kodi-verrous-test.py"""
import multiprocessing, os, re, shutil, signal, stat, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
S = PILE + "/scripts"
sys.path.insert(0, S)
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:600] if detail and not cond else ""), flush=True)


T = tempfile.mkdtemp(prefix="kodi-verrous-essai-")
P = T + "/pile"                       # pile d'essai : remplace /srv/media-stack dans les copies
B = T + "/bin"
for d in (B, P + "/scripts/trident", P + "/secrets", P + "/config/kodi-ssh", P + "/plan/am6b/kit/hdmi-garde", P + "/plan/am6b/kit/bouton-marche",
          P + "/plan/am6b/captures", P + "/sauvegardes"):
    os.makedirs(d, exist_ok=True)
VERROU = P + "/KODI-VERROU"
ETAT = T + "/etat"                    # état du faux Kodi : libre | lecture | muet | menus | illisible
SSH_LOG, RPC_LOG, VU = T + "/ssh.log", T + "/rpc.log", T + "/verrou-vu"


def ecrire(chemin, texte, mode=0o755):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)


def copier(rel):
    """Copie d'un script de la pile avec /srv/media-stack -> pile d'essai (jamais les vrais secrets, jamais le vrai verrou)."""
    src = open(S + "/" + rel, encoding="utf-8").read().replace("/srv/media-stack", P)
    ecrire(P + "/scripts/" + rel, src)
    return P + "/scripts/" + rel


for rel in ("garde-kodi.sh", "trident/kodi-trident.sh", "dispo-kodi.sh", "demandes-kodi.sh", "demandes-rangee.sh", "box-hdmi-garde.sh",
            "box-bouton-marche.sh", "soiree-verrou.sh", "kodi-cec-sans-veille.sh", "box-episodes-20261222.sh"):   # audits-20261227 : deux derniers
    copier(rel)
ecrire(P + "/secrets/media.env", "COREELEC_HOST=127.0.0.9\nCOREELEC_PASSWORD=FauxMdpEssai\n", 0o600)
ecrire(P + "/secrets/apps.env", "KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=FauxWebEssai\n", 0o600)
ecrire(P + "/secrets/demandes.env", "DEMANDES_API_TOKEN=FauxJeton\n", 0o600)
ecrire(P + "/plan/am6b/kit/hdmi-garde/hdmi-garde.py", "import sys\nsys.exit(0)\n")
ecrire(P + "/plan/am6b/kit/hdmi-garde/hdmi-garde.service", "[Unit]\n")
ecrire(P + "/plan/am6b/kit/bouton-marche/zz-bouton-marche-ignorer.xml", "<keymap/>\n")

# --- faux outils : jamais la box
REPONSES = r'''
import json, os, sys
etat = open(%(etat)r).read().strip() if os.path.exists(%(etat)r) else "libre"
def reponse(methode, compact):
    if etat == "muet":
        return None
    if etat == "illisible":
        return "<html>502</html>"
    if methode == "Player.GetActivePlayers":
        r = [{"playerid": 1, "playertype": "internal", "type": "video"}] if etat == "lecture" else []
    elif methode == "XBMC.GetInfoBooleans":
        r = {"System.IdleTime(120)": etat != "menus", "System.ScreenSaverActive": etat != "menus", "System.IdleTime(600)": etat != "menus"}
    else:
        r = "OK"
    return json.dumps({"id": 1, "jsonrpc": "2.0", "result": r}, separators=(",", ":") if compact else None)
'''
ecrire(B + "/kodi-rpc", "#!/usr/bin/env python3\n" + REPONSES % {"etat": ETAT} + r'''
open(%r, "a").write(" ".join(sys.argv[1:]) + "\n")
r = reponse(sys.argv[1], False)
if r is None:
    sys.exit(1)
print(r)
''' % RPC_LOG)
ecrire(B + "/curl", "#!/usr/bin/env python3\n" + REPONSES % {"etat": ETAT} + r'''
a = sys.argv[1:]
if "-K" in a and a[a.index("-K") + 1] == "-":
    sys.stdin.read()
d = a[a.index("-d") + 1] if "-d" in a else "{}"
m = json.loads(d).get("method", "")
open(%r, "a").write("curl " + m + "\n")
r = reponse(m, True)
if r is None:
    sys.exit(7)
print(r)
''' % RPC_LOG)
ecrire(B + "/ssh", r'''#!/usr/bin/env python3
import io, os, shutil, sys, tarfile
cmd = sys.argv[-1]
open(%(log)r, "a").write(cmd.replace("\n", " ") + "\n")
if not sys.stdin.isatty():
    sys.stdin.buffer.read()
if "systemctl stop" in cmd or "TakeScreenshot" in cmd:
    try:
        shutil.copy(%(verrou)r, %(vu)r)
    except OSError:
        open(%(vu)r, "w").close()
echec = os.environ.get("FAUX_SSH_ECHEC")
bascule = os.environ.get("FAUX_SSH_BASCULE", "")          # audits-20261227 : « motif=>état » : la box change d'état quand la commande contient motif
if bascule and bascule.split("=>")[0] in cmd:
    open(%(etat)r, "w").write(bascule.split("=>")[1] + "\n")
if os.environ.get("FAUX_SSH_CAT") and cmd.startswith("cat '"):
    sys.stdout.write(os.environ["FAUX_SSH_CAT"])
if echec and echec in cmd:
    sys.exit(1)
if cmd.strip() == "hostname":
    print("CoreELEC")
elif "tar -cf -" in cmd or "tar cf -" in cmd:
    b = io.BytesIO(); tarfile.open(fileobj=b, mode="w").close(); sys.stdout.buffer.write(b.getvalue())
elif "cat /storage/screenshots" in cmd:
    sys.stdout.write("PNG-ESSAI")
''' % {"log": SSH_LOG, "verrou": VERROU, "vu": VU, "etat": ETAT})
ecrire(B + "/scp", "#!/bin/sh\necho \"scp $*\" >> %s\n" % SSH_LOG)
ENV = {k: v for k, v in os.environ.items() if k not in ("INVOCATION_ID", "GARDE_KODI_RPC", "GARDE_KODI_VERROU", "BOX_ABSENCE_INTERRUPTEUR",
                                                         "KODI_VERROU_CHEMIN", "KIT_VERROU")}
ENV.update(PATH=B + ":" + os.environ.get("PATH", "/usr/bin:/bin"), LANG="C.UTF-8")


def etat(e):
    ecrire(ETAT, e + "\n", 0o644)


def raz():
    for f in (SSH_LOG, RPC_LOG, VU, VERROU, P + "/config/BOX-ABSENTE"):
        try:
            os.remove(f)
        except FileNotFoundError:
            pass


def lancer(args, terminal=False, env=None, timeout=60):
    e = dict(ENV, **(env or {}))
    if terminal:   # un humain au terminal : script(1) donne un pseudo-terminal à l'entrée standard
        cmd = ["script", "-qec", " ".join("'%s'" % a.replace("'", "'\\''") for a in args), "/dev/null"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=e, timeout=timeout, stdin=subprocess.DEVNULL)
    else:
        r = subprocess.run(args, capture_output=True, text=True, env=e, timeout=timeout, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


def lire(f):
    try:
        return open(f, encoding="utf-8", errors="replace").read()
    except FileNotFoundError:
        return ""


def gk(code, env=None, terminal=False):
    return lancer(["bash", "-c", "set -euo pipefail; . %s/scripts/garde-kodi.sh; %s" % (P, code)], terminal=terminal, env=env)


# =====================================================================================================================================
print("1. garde-kodi.sh (faux kodi-rpc dans le PATH)")
raz()
for e, attendu in (("libre", "libre"), ("lecture", "lecture"), ("muet", "inconnu"), ("illisible", "inconnu"), ("menus", "libre")):
    etat(e)
    rc, out = gk("gk_etat")
    verif("état « %s » -> %s" % (e, attendu), out.strip() == attendu, (rc, out))
etat("libre"); open(P + "/config/BOX-ABSENTE", "w").close()
n = len(lire(RPC_LOG).splitlines())
rc, out = gk("gk_etat")
verif("pause d'absence -> « absente », aucune requête envoyée", out.strip() == "absente" and len(lire(RPC_LOG).splitlines()) == n, out)
os.remove(P + "/config/BOX-ABSENTE")
for e, rc_att, motif in (("lecture", 75, "lecture en cours"), ("muet", 75, "ne répond pas"), ("menus", 75, "moins de 2 min"), ("libre", 0, "")):
    etat(e)
    rc, out = gk("gk_exiger_libre 0")
    verif("gk_exiger_libre, %s : code %d" % (e, rc_att), rc == rc_att and motif in out, (rc, out))
etat("muet")
rc, out = gk("gk_exiger_libre 1")
verif("--forcer sans terminal : refusé", rc == 75 and "réservé à un humain" in out, (rc, out))
rc, out = gk("gk_exiger_libre 1", env={"INVOCATION_ID": "abc"}, terminal=True)
verif("--forcer dans une unité systemd (INVOCATION_ID) : refusé même avec un terminal", rc == 75, (rc, out))
rc, out = gk("gk_exiger_libre 1; echo PASSE", terminal=True)
verif("--forcer au terminal, Kodi muet : passe (avec avertissement)", rc == 0 and "PASSE" in out and "ATTENTION" in out, (rc, out))
etat("lecture")
rc, out = gk("gk_exiger_libre 1", terminal=True)
verif("--forcer au terminal pendant une lecture : refusé quand même", rc == 75 and "lecture en cours" in out, (rc, out))
etat("libre"); raz()
rc, out = gk("gk_prendre_verrou essai motif && cat $GK_VERROU && gk_rendre_verrou && test ! -e $GK_VERROU && echo RENDU")
verif("verrou : « porteur date pid N (motif) », rendu à la fin", rc == 0 and re.search(r"^essai \S+ pid \d+ \(motif\)$", out.splitlines()[0]) and "RENDU" in out, out)
ecrire(VERROU, "autre 2026-12-27 pid 1\n", 0o644)
rc, out = gk("gk_prendre_verrou essai || echo REFUSE; GK_PRIS='essai x'; gk_rendre_verrou; cat $GK_VERROU")
verif("verrou d'un autre : jamais écrasé, jamais retiré", "REFUSE" in out and "autre 2026-12-27 pid 1" in out, out)
os.remove(VERROU)
# course : 25 prises simultanées, une seule doit gagner (l'ancien « test puis écriture » en laissait passer plusieurs)
course = ("for i in $(seq 25); do ( . %s/scripts/garde-kodi.sh; gk_prendre_verrou c$i && echo GAGNE$i >> %s/gagnants; sleep 1 ) & done; wait"
          % (P, T))
subprocess.run(["bash", "-c", course], env=ENV, timeout=60)
gagnants = lire(T + "/gagnants").split()
verif("course de 25 prises : une seule gagne (création exclusive)", len(gagnants) == 1, gagnants)
os.remove(VERROU); os.remove(T + "/gagnants")
# verrous.examiner (lu, pas modifié) : un verrou avec pid vivant n'est jamais périmé, même vieux de 3 h
import verrous
p = subprocess.Popen(["bash", "-c", ". %s/scripts/garde-kodi.sh; gk_prendre_verrou longue-tache; sleep 30" % P], env=ENV)
for _ in range(50):
    if os.path.exists(VERROU):
        break
    time.sleep(0.1)
os.utime(VERROU, (time.time() - 3 * 3600, time.time() - 3 * 3600))
ex = verrous.examiner(VERROU)
verif("verrous.examiner : pid lu, porteur vivant, PAS périmé après 3 h", ex and ex["pid"] == p.pid and ex["vivant"] and not ex["perime"], ex)
p.kill(); p.wait()
ex = verrous.examiner(VERROU)
verif("verrous.examiner : porteur mort -> périmé (retrait automatique permis)", ex and ex["perime"], ex)
os.remove(VERROU)
etat("lecture")
rc, out = gk("gk_garder essai 0")
verif("gk_garder pendant une lecture : refus, aucun verrou laissé", rc == 75 and not os.path.exists(VERROU), (rc, out))

print("1b. garde-kodi.sh, transport de production (lib_commun.kodi_rpc) contre un faux Kodi HTTP local")
copier("lib_commun.py")
import importlib.util
_sp = importlib.util.spec_from_file_location("fk", ICI + "/faux-kodi-telecommande.py"); fk = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(fk)
srv, FK = fk.demarrer(18093)
ENV_PROD = {"PATH": "/usr/bin:/bin", "KODI_RPC_HOTE": "127.0.0.1:18093", "KODI_WEB_USER": "essai", "KODI_WEB_PASSWORD": "essai"}
rc, out = gk("gk_etat", env=ENV_PROD)
verif("lib_commun : box libre -> « libre »", out.strip() == "libre", (rc, out))
FK["joueur"] = {"item": {"title": "x", "file": "smb://x", "type": "movie"}, "pos": 10, "pause": True, "audio": 0, "st": None}
rc, out = gk("gk_etat", env=ENV_PROD)
verif("lib_commun : film en pause -> « lecture »", out.strip() == "lecture", (rc, out))
FK["joueur"] = None; FK["idle"] = False
rc, out = gk("gk_repos || echo PAS-AU-REPOS", env=ENV_PROD)
verif("lib_commun : télécommande récente -> pas au repos", "PAS-AU-REPOS" in out, (rc, out))
srv.shutdown(); srv.server_close()
rc, out = gk("gk_etat", env=ENV_PROD)
verif("lib_commun : faux Kodi arrêté (injoignable) -> « inconnu », pas « libre »", out.strip() == "inconnu", (rc, out))

# =====================================================================================================================================
print("2. kodi-trident.sh (arrête Kodi : P1)")
KT = P + "/scripts/trident/kodi-trident.sh"


def ssh_cmds():
    return lire(SSH_LOG)


for nom, e, prep, motif in (("lecture en cours", "lecture", None, "lecture en cours"),
                            ("KODI-VERROU tenu par un autre", "libre", "verrou", "KODI-VERROU déjà pris"),
                            ("Kodi muet (ne répond pas)", "muet", None, "ne répond pas"),
                            ("pause d'absence", "libre", "absente", "pause d'absence"),
                            ("télécommande touchée < 2 min", "menus", None, "moins de 2 min")):
    raz(); etat(e)
    if prep == "verrou":
        ecrire(VERROU, "autre-agent 2026-12-27T20:00 pid 1\n", 0o644)
    if prep == "absente":
        open(P + "/config/BOX-ABSENTE", "w").close()
    for mode in (["--appliquer"], ["--retour", "20261214-101010"]):
        rc, out = lancer(["bash", KT] + mode)
        verif("%s, %s : refus code 75, motif dit" % (nom, mode[0]), rc == 75 and motif in out, (rc, out))
        verif("%s, %s : aucune connexion SSH, Kodi jamais arrêté" % (nom, mode[0]), ssh_cmds() == "", ssh_cmds())
    if prep == "verrou":
        verif("verrou de l'autre intact", lire(VERROU).startswith("autre-agent"))
raz(); etat("muet")
rc, out = lancer(["bash", KT, "--appliquer", "--forcer"])
verif("--forcer sans terminal : refusé", rc == 75 and "réservé à un humain" in out and ssh_cmds() == "", (rc, out))
raz(); etat("lecture")
rc, out = lancer(["bash", KT, "--appliquer", "--forcer"], terminal=True)
verif("--forcer au terminal pendant une lecture : refusé", rc == 75 and ssh_cmds() == "", (rc, out))
raz(); etat("lecture")
rc, out = lancer(["bash", KT, "--simuler"])
verif("--simuler (lecture seule) permis pendant une lecture", rc == 0 and "systemctl stop" not in ssh_cmds(), (rc, out))
raz(); etat("libre")
rc, out = lancer(["bash", KT, "--appliquer"])
verif("box libre : --appliquer passe (code 0)", rc == 0, (rc, out))
c = ssh_cmds()
verif("box libre : Kodi arrêté puis relancé", "systemctl stop kodi" in c and c.rindex("systemctl start kodi") > c.index("systemctl stop kodi"), c)
verif("box libre : KODI-VERROU tenu pendant l'arrêt (porteur kodi-trident, pid)", re.match(r"kodi-trident \S+ pid \d+", lire(VU)), lire(VU))
verif("box libre : KODI-VERROU rendu à la fin", not os.path.exists(VERROU))
raz(); etat("libre")
rc, out = lancer(["bash", KT, "--retour", "20261214-101010"])
verif("box libre : --retour passe, verrou tenu puis rendu", rc == 0 and lire(VU).startswith("kodi-trident") and not os.path.exists(VERROU), (rc, out))
raz(); etat("muet")
rc, out = lancer(["bash", KT, "--appliquer", "--forcer"], terminal=True)
verif("--forcer au terminal, Kodi muet : passe, verrou pris quand même", rc == 0 and lire(VU).startswith("kodi-trident") and "ATTENTION" in out, (rc, out))
raz(); etat("libre")
rc, out = lancer(["bash", KT, "--appliquer"], env={"FAUX_SSH_ECHEC": "pragma integrity_check"})
lignes = ssh_cmds().strip().splitlines()
verif("échec après l'arrêt de Kodi : Kodi relancé par la sortie, verrou rendu",
      rc != 0 and lignes and lignes[-1].strip() == "systemctl start kodi" and not os.path.exists(VERROU), (rc, lignes[-2:], out[-300:]))
rc, out = lancer(["bash", KT, "--simuler", "--forcer"])
verif("--forcer avec --simuler : refusé (usage)", rc == 2, (rc, out))

# =====================================================================================================================================
print("3. dispo-kodi.sh --capture, demandes-kodi.sh, demandes-rangee.sh (Kodi muet = occupé : P2)")
DK = P + "/scripts/dispo-kodi.sh"
for nom, e, prep, rc_att in (("lecture en cours", "lecture", None, 5), ("Kodi muet", "muet", None, 5),
                             ("KODI-VERROU tenu par un autre", "libre", "verrou", 3)):
    raz(); etat(e)
    if prep:
        ecrire(VERROU, "autre-agent 2026-12-27 pid 1\n", 0o644)
    rc, out = lancer(["bash", DK, "--capture", "essai"])
    verif("--capture, %s : refus code %d, aucune connexion, aucune capture" % (nom, rc_att),
          rc == rc_att and ssh_cmds() == "" and not os.path.exists(P + "/plan/am6b/captures/essai.png"), (rc, out, ssh_cmds()))
raz(); etat("libre")
rc, out = lancer(["bash", DK, "--capture", "essai"])
verif("--capture, box libre : capture faite", rc == 0 and "TakeScreenshot" in ssh_cmds() and lire(P + "/plan/am6b/captures/essai.png") == "PNG-ESSAI", (rc, out))
raz(); etat("libre"); ecrire(VERROU, "dispo-badges 2026-12-27 pid 1\n", 0o644)
rc, out = lancer(["bash", DK, "--capture", "essai2"])
verif("--capture sous le verrou « dispo-badges » de l'appelant : permise", rc == 0 and "TakeScreenshot" in ssh_cmds(), (rc, out))
for e in ("muet", "illisible"):
    raz(); etat(e); ecrire(VERROU, "dispo-badges 2026-12-27 pid 1\n", 0o644)
    rc, out = lancer(["bash", DK, "--skin"])
    verif("dispo-kodi --skin, Kodi %s : refus code 5 (avant : « aucune lecture »)" % e, rc == 5 and "patch-skin" not in ssh_cmds(), (rc, out))
for script, verrou, mode, signe in (("demandes-kodi.sh", "agent media-demandes", "--appliquer", "backup-claude"),
                                    ("demandes-rangee.sh", "rangee-demandes", "--fichiers", "backup-claude")):
    raz(); etat("muet"); ecrire(VERROU, verrou + " 2026-12-27 pid 1\n", 0o644)
    rc, out = lancer(["bash", P + "/scripts/" + script, mode])
    verif("%s, Kodi muet : refus code 5, rien écrit sur la box" % script, rc == 5 and signe not in ssh_cmds(), (rc, out))
    raz(); etat("lecture"); ecrire(VERROU, verrou + " 2026-12-27 pid 1\n", 0o644)
    rc, out = lancer(["bash", P + "/scripts/" + script, mode])
    verif("%s, lecture en cours : refus code 5" % script, rc == 5 and signe not in ssh_cmds(), (rc, out))
    raz(); etat("libre"); ecrire(VERROU, verrou + " 2026-12-27 pid 1\n", 0o644)
    rc, out = lancer(["bash", P + "/scripts/" + script, mode])
    verif("%s, box libre : la garde laisse passer (sauvegarde sur la box commencée)" % script, signe in ssh_cmds(), (rc, out[-400:]))

# =====================================================================================================================================
print("4. box-hdmi-garde.sh et box-bouton-marche.sh (création exclusive, --retour gardé : P3)")
HG, BM = P + "/scripts/box-hdmi-garde.sh", P + "/scripts/box-bouton-marche.sh"
for script in (HG, BM):
    nom = os.path.basename(script)
    raz(); etat("libre"); ecrire(VERROU, "autre-agent 2026-12-27 pid 1\n", 0o644)
    rc, out = lancer(["bash", script, "--appliquer"])
    verif("%s --appliquer, verrou d'un autre : refus, verrou intact, rien posé" % nom,
          rc != 0 and lire(VERROU).startswith("autre-agent") and "scp" not in ssh_cmds(), (rc, out))
    raz(); etat("libre")
    rc, out = lancer(["bash", script, "--appliquer"])
    verif("%s --appliquer, box libre : posé, verrou rendu" % nom, rc == 0 and "scp" in ssh_cmds() and not os.path.exists(VERROU), (rc, out))
raz(); etat("lecture")
rc, out = lancer(["bash", HG, "--retour"])
verif("hdmi-garde --retour pendant une lecture : refus, service laissé (avant : retiré sans garde)", rc != 0 and "systemctl stop hdmi-garde" not in ssh_cmds(), (rc, out))
raz(); etat("muet")
rc, out = lancer(["bash", HG, "--retour"])
verif("hdmi-garde --retour, Kodi muet : refus", rc != 0 and "systemctl stop hdmi-garde" not in ssh_cmds(), (rc, out))
raz(); etat("libre"); ecrire(VERROU, "autre-agent 2026-12-27 pid 1\n", 0o644)
rc, out = lancer(["bash", HG, "--retour"])
verif("hdmi-garde --retour, verrou d'un autre : refus, verrou intact", rc != 0 and lire(VERROU).startswith("autre-agent") and "systemctl stop" not in ssh_cmds(), (rc, out))
raz(); etat("libre")
rc, out = lancer(["bash", HG, "--retour"])
verif("hdmi-garde --retour, box libre : retiré sous le verrou, verrou rendu",
      rc == 0 and lire(VU).startswith("box-hdmi-garde") and " pid " in lire(VU) and not os.path.exists(VERROU), (rc, out, lire(VU)))
raz(); etat("lecture")
rc, out = lancer(["bash", BM, "--retour"])
verif("bouton-marche --retour pendant une lecture : refus", rc != 0 and "rm -f" not in ssh_cmds(), (rc, out))

# =====================================================================================================================================
print("5. soiree-verrou.sh (réservation de soirée : P2)")
raz(); etat("lecture")                  # un film tourne : la boucle ne rend pas la réservation
ecrire(B + "/sleep", "#!/bin/sh\nexec /bin/sleep 0.2\n")       # boucles accélérées (PATH d'essai seulement)
ecrire(VERROU, "autre-agent 2026-12-27 pid 1\n", 0o644)
sv = subprocess.Popen(["bash", P + "/scripts/soiree-verrou.sh", "00:00"], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(1.5)
verif("verrou d'un autre : la soirée attend sans l'écraser", lire(VERROU).startswith("autre-agent") and sv.poll() is None, lire(VERROU))
os.remove(VERROU)
for _ in range(50):
    if os.path.exists(VERROU):
        break
    time.sleep(0.1)
txt = lire(VERROU)
verif("réservation posée avec le pid du script", re.match(r"soiree-maison \S+ pid %d " % sv.pid, txt), txt)
os.utime(VERROU, (time.time() - 3 * 3600, time.time() - 3 * 3600))
ex = verrous.examiner(VERROU)
verif("après 3 h : PAS périmé (avant : retiré par kodi-biblio-file toutes les minutes)", ex and not ex["perime"] and ex["vivant"], ex)
verrous.ETAT = T + "/run-media-verrous"        # marque « tenu depuis » dans le dossier d'essai, jamais dans /run
garde = verrous.surveiller(VERROU, avec_ntfy=False, journal=lambda m: None)
verif("verrous.surveiller ne la retire pas", os.path.exists(VERROU) and garde is False and not [f for f in os.listdir(P) if ".perime-" in f])
sv.send_signal(signal.SIGTERM)
try:
    sv.wait(timeout=10)
except subprocess.TimeoutExpired:
    sv.kill()
verif("SIGTERM : réservation rendue", not os.path.exists(VERROU), lire(VERROU))
etat("libre")
os.remove(B + "/sleep")

# =====================================================================================================================================
print("6. écrivains Python (kodi_verrou.py) et af3-patchs.sh")
os.environ["KODI_VERROU_CHEMIN"] = VERROU
import kodi_verrou as kv
raz()
t = kv.prendre("essai", "motif")
verif("kodi_verrou.prendre : texte « porteur date pid N (motif) »", t and re.match(r"essai \S+ pid %d \(motif\)$" % os.getpid(), t) and lire(VERROU).strip() == t, t)
verif("kodi_verrou.prendre : déjà pris -> None", kv.prendre("autre") is None)
verif("kodi_verrou.rendre(texte d'un autre) : rien retiré", not kv.rendre("autre 2026 pid 1") and os.path.exists(VERROU))
verif("kodi_verrou.rendre(le nôtre) : retiré", kv.rendre(t) and not os.path.exists(VERROU))
with kv.tenu("bloc") as t2:
    dedans = lire(VERROU).startswith("bloc ")
verif("kodi_verrou.tenu : pris dans le bloc, rendu après", t2 and dedans and not os.path.exists(VERROU))


def _prise(i):
    import kodi_verrou
    return bool(kodi_verrou.prendre("course%d" % i))


with multiprocessing.get_context("fork").Pool(12) as pool:
    res = pool.map(_prise, range(24))
verif("course de 24 processus : un seul gagnant (O_EXCL)", sum(res) == 1, res)
raz()
for rel, motif in (("kodi-nettoyage-cible.py", "kv.prendre("), ("trailarr-kodi.py", "kv.prendre("), ("kodi-fonds-demarrage.py", "kv.prendre("),
                   ("notes-synchro.py", "kodi_verrou.prendre(")):
    src = open(S + "/" + rel, encoding="utf-8").read()
    verif("%s PREND le verrou (création exclusive) et le rend" % rel, motif in src and "rendre(" in src and "verrous.sigterm()" in src)
    code = "\n".join(l.split("#", 1)[0] for l in src.splitlines())          # commentaires exclus
    verif("%s : plus d'écriture directe du verrou (open(VERROU, \"w\"))" % rel, not re.search(r"open\(\s*VERROU\s*,\s*['\"]w", code))
mauvais = [f for f in os.listdir(S) if f.endswith(".sh") and re.search(r"grep -o '\"result\": \*\\\[\[\^\]\]' \| wc -l", open(S + "/" + f, encoding="utf-8", errors="replace").read())]
verif("plus aucun « grep result | wc -l » (Kodi muet = 0 lecteur) dans scripts/*.sh", not mauvais, mauvais)
af3 = open(S + "/af3-patchs.sh", encoding="utf-8").read()
lpm = af3[af3.index("LPM : déjà posé"):af3.index("LPM : serait reposé")]
avant = lpm[:lpm.index('"addonid":"service.languagepreferencemanager","enabled":false')]
verif("af3-patchs : relance du service LPM précédée d'une nouvelle vérification de lecture (au_repos)", "if au_repos; then" in avant.splitlines()[-1] or "if au_repos; then" in avant[-300:], avant[-300:])
rc = subprocess.run(["bash", "-n", S + "/af3-patchs.sh"]).returncode
verif("af3-patchs.sh : syntaxe bash", rc == 0)

# =====================================================================================================================================
# audits-20261227 : faux Kodi HTTP (JSON-RPC) commun aux sections 7 à 11 ; écoute 127.0.0.1 seulement, jamais la box
import http.server, json, socketserver, threading
FKH = {"etat": "libre", "appels": [], "dossiers": []}   # dossiers : paramètre « directory » de chaque VideoLibrary.Scan reçu


class _FauxKodi(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        m = corps.get("method", "")
        FKH["appels"].append(m)
        if m == "VideoLibrary.Scan":
            FKH["dossiers"].append((corps.get("params") or {}).get("directory"))
        if FKH["etat"] == "muet":
            self.send_response(503); self.end_headers(); return
        r = {"Player.GetActivePlayers": [{"playerid": 1, "type": "video"}] if FKH["etat"] == "lecture" else [],
             "Player.GetProperties": {"speed": 1}, "JSONRPC.Ping": "pong",
             "XBMC.GetInfoBooleans": {"Library.IsScanningVideo": FKH["etat"] == "scan-actif" or (FKH["etat"] == "scan-sans-fin" and "VideoLibrary.Scan" in FKH["appels"])},
             "VideoLibrary.GetMovies": {"limits": {"total": 42}}, "VideoLibrary.GetEpisodes": {"limits": {"total": 420}},
             "VideoLibrary.Scan": "OK"}.get(m, "OK")
        b = json.dumps({"id": 1, "jsonrpc": "2.0", "result": r}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)


class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


FSRV = _Srv(("127.0.0.1", 0), _FauxKodi)
FPORT = FSRV.server_address[1]
threading.Thread(target=FSRV.serve_forever, daemon=True).start()
ABS = T + "/absente-essai"                     # interrupteur d'absence des essais Python (jamais config/BOX-ABSENTE de la vraie pile)


def fk(e):
    FKH["etat"] = e
    FKH["appels"].clear()
    FKH["dossiers"].clear()


def py(code, env=None, args=(), timeout=60):
    """Code Python dans un sous-processus : secrets factices de la pile d'essai (MEDIA_STACK_RACINE), faux Kodi local (KODI_RPC_HOTE)."""
    e = dict(ENV, MEDIA_STACK_RACINE=P, KODI_RPC_HOTE="127.0.0.1:%d" % FPORT, BOX_ABSENCE_INTERRUPTEUR=ABS)
    e.update(env or {})                         # une clé donnée par l'appelant remplace celle par défaut (ex. KODI_RPC_HOTE vidé)
    r = subprocess.run([sys.executable, "-I", "-c", code] + list(args), capture_output=True, text=True, env=e, timeout=timeout,
                       stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


# =====================================================================================================================================
print("7. installer-box.sh --retour contre un faux hôte (garde de lecture et KODI-VERROU avant l'arrêt de Kodi)")
IB = P + "/installation/box"
os.makedirs(IB + "/outils", exist_ok=True)
for rel in ("installer-box.sh", "outils/kit_box.py"):
    src = open(PILE + "/installation/box/" + rel, encoding="utf-8").read().replace("/srv/media-stack", P)
    ecrire(IB + "/" + rel, src)
os.makedirs(P + "/plan/am6b/kit", exist_ok=True)
copier("garde-kodi.sh")
F = T + "/faux-box"                            # racine du faux hôte : jamais la vraie box
for d in ("bin", "run", "etc", "storage/.kodi/userdata", "storage/.kodi/addons", "storage/.config", "storage/.kit-maison"):
    os.makedirs(F + "/" + d, exist_ok=True)
ecrire(F + "/etc/os-release", 'NAME="CoreELEC"\nID="coreelec"\nVERSION="21.3-Omega (FAUX)"\n', 0o644)
ecrire(F + "/bin/pidof", "#!/bin/sh\n[ \"$1\" = kodi.bin ] && [ -f %s/run/kodi-actif ]\n" % F)
ecrire(F + "/bin/systemctl", "#!/bin/sh\necho \"$*\" >> %(f)s/run/journal-kodi\ncase \"$1\" in\n stop) cp %(v)s %(vu)s 2>/dev/null || : > %(vu)s; rm -f %(f)s/run/kodi-actif ;;\n"
       " start) : > %(f)s/run/kodi-actif ;;\nesac\nexit 0\n" % {"f": F, "v": F + "/KODI-VERROU", "vu": VU})
ecrire(F + "/storage/.kodi/userdata/guisettings.xml", "<settings/>\n", 0o644)
subprocess.run(["tar", "-cf", F + "/storage/.kit-maison/origine.tar", "-C", F + "/storage", ".kodi", ".config"], check=True)
h = subprocess.run(["sha256sum", F + "/storage/.kit-maison/origine.tar"], capture_output=True, text=True).stdout.split()[0]
ecrire(F + "/storage/.kit-maison/origine.tar.sha256", h + "  origine.tar\n", 0o644)
CB = T + "/conf-box"
os.makedirs(CB, exist_ok=True)
ecrire(CB + "/maison.env", "SERVEUR_IP=192.168.50.10\nBOX_IP=\n", 0o644)
ecrire(CB + "/secrets-maison.env", "BOX_MOT_DE_PASSE_ROOT=FauxRootEssai\n", 0o600)
ecrire(CB + "/box.env", "\n", 0o644)
BIN_ID = T + "/bin-id"                          # installer-box exige root : faux « id » seulement si l'essai ne tourne pas en root
os.makedirs(BIN_ID, exist_ok=True)
if os.geteuid() != 0:
    ecrire(BIN_ID + "/id", "#!/bin/sh\necho 0\n")
ENV_IB = {"KODI_FAUX": F, "KODI_FAUX_HTTP": str(FPORT), "MAISON_ENV": CB + "/maison.env", "SECRETS_MAISON": CB + "/secrets-maison.env",
          "BOX_ENV": CB + "/box.env", "SECRETS_DIR": P + "/secrets", "KIT_BOX_ETAT": T + "/kit-box-etat", "PATH": BIN_ID + ":" + ENV["PATH"]}
FV = F + "/KODI-VERROU"                          # en mode faux hôte, le verrou de la « station » est dans le dossier du faux hôte


def ib(*args, terminal=False, kodi="marche", e="libre"):
    for f in (F + "/run/journal-kodi", VU, FV, F + "/BOX-ABSENTE"):
        if os.path.exists(f):
            os.remove(f)
    if kodi == "marche":
        open(F + "/run/kodi-actif", "w").close()
    elif os.path.exists(F + "/run/kodi-actif"):
        os.remove(F + "/run/kodi-actif")
    fk(e)
    return lancer(["bash", IB + "/installer-box.sh", "--retour"] + list(args), terminal=terminal, env=ENV_IB, timeout=120)


def arrets():
    return lire(F + "/run/journal-kodi").count("stop")


rc, out = ib(e="muet")
verif("Kodi en marche mais muet : refus (avant : lu comme « aucune lecture »)", rc != 0 and "ne répond pas en JSON-RPC" in out, (rc, out[-600:]))
verif("Kodi muet : Kodi jamais arrêté, aucun verrou laissé", arrets() == 0 and not os.path.exists(FV), lire(F + "/run/journal-kodi"))
rc, out = ib(e="lecture")
verif("lecture en cours : refus, Kodi jamais arrêté", rc != 0 and "une lecture est en cours" in out and arrets() == 0, (rc, out[-400:]))
# verrou d'un autre et pause d'absence : posés après le nettoyage que fait ib()
for f in (F + "/run/journal-kodi", VU, F + "/BOX-ABSENTE"):
    if os.path.exists(f):
        os.remove(f)
open(F + "/run/kodi-actif", "w").close(); fk("libre"); ecrire(FV, "autre-agent 2026-12-27T20:00 pid 1\n", 0o644)
rc, out = lancer(["bash", IB + "/installer-box.sh", "--retour"], env=ENV_IB, timeout=120)
verif("KODI-VERROU d'un autre : refus, verrou intact, Kodi jamais arrêté",
      rc != 0 and "KODI-VERROU déjà pris" in out and lire(FV).startswith("autre-agent") and arrets() == 0, (rc, out[-400:]))
os.remove(FV)
for f in (F + "/run/journal-kodi", VU):
    if os.path.exists(f):
        os.remove(f)
open(F + "/BOX-ABSENTE", "w").close(); fk("libre")
rc, out = lancer(["bash", IB + "/installer-box.sh", "--retour"], env=ENV_IB, timeout=120)
verif("pause d'absence : refus, Kodi jamais arrêté", rc != 0 and "pause d'absence" in out and arrets() == 0, (rc, out[-400:]))
os.remove(F + "/BOX-ABSENTE")
rc, out = ib("--forcer", e="muet")
verif("--forcer sans terminal : refusé", rc != 0 and "réservé à un humain" in out and arrets() == 0, (rc, out[-400:]))
rc, out = ib("--forcer", terminal=True, e="lecture")
verif("--forcer au terminal pendant une lecture : refusé quand même", rc != 0 and "une lecture est en cours" in out and arrets() == 0, (rc, out[-400:]))
rc, out = ib(e="libre")
j = lire(F + "/run/journal-kodi")
verif("box libre : retour fait (code 0), Kodi arrêté puis relancé", rc == 0 and "stop kodi" in j and j.rindex("start kodi") > j.index("stop kodi"), (rc, j, out[-600:]))
verif("box libre : KODI-VERROU tenu pendant l'arrêt (installer-box, pid), rendu à la fin",
      re.match(r"installer-box \S+ pid \d+ ", lire(VU)) and not os.path.exists(FV), lire(VU))
rc, out = ib(kodi="arret", e="muet")
verif("Kodi déjà arrêté (rien ne peut être lu) : retour fait", rc == 0 and "start kodi" in lire(F + "/run/journal-kodi"), (rc, out[-400:]))
rc, out = ib("--forcer", terminal=True, e="muet")
verif("--forcer au terminal, Kodi muet : retour fait avec avertissement, verrou pris quand même",
      rc == 0 and "ATTENTION : --forcer" in out and lire(VU).startswith("installer-box"), (rc, out[-400:]))
ecrire(CB + "/secrets-maison.env", "BOX_MOT_DE_PASSE_ROOT=\n", 0o600)
rc, out = ib(e="libre")
verif("mot de passe root vide : celui d'usine est essayé ET signalé (à changer)", rc == 0 and "encore son mot de passe d'usine" in out, out[-400:])
ecrire(CB + "/secrets-maison.env", "BOX_MOT_DE_PASSE_ROOT=FauxRootEssai\n", 0o600)
rc, out = ib(e="libre")
verif("mot de passe root renseigné : aucun avertissement", rc == 0 and "mot de passe d'usine" not in out, out[-400:])
verif("installer-box : aucun secret dans la sortie", "FauxRootEssai" not in out and "FauxWebEssai" not in out)

# =====================================================================================================================================
print("8. trident_lib : verrou Kodi par kodi_verrou (pid, remise du seul nôtre, échec journalisé)")
import contextlib, io, types
_api = sys.modules.get("api")
sys.modules["api"] = types.ModuleType("api")   # faux module api (le vrai lit secrets/apps.env à l'import : jamais dans un essai)
_sp = importlib.util.spec_from_file_location("trident_lib_essai", S + "/trident/trident_lib.py")
tl = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(tl)
if _api is None:
    del sys.modules["api"]
else:
    sys.modules["api"] = _api
tl.VERROU = VERROU
raz()
verif("verrou_prendre : pris", tl.verrou_prendre("essai-trident", "scan ciblé") is True)
txt = lire(VERROU).strip()
verif("texte « agent <nom> <date> pid N (motif) »", re.match(r"agent essai-trident \S+ pid %d \(scan ciblé\)$" % os.getpid(), txt), txt)
os.utime(VERROU, (time.time() - 3 * 3600, time.time() - 3 * 3600))
ex = verrous.examiner(VERROU)
verif("verrous.examiner : porteur vivant, PAS périmé après 3 h (avant : périmé, pas de pid)", ex and ex["pid"] == os.getpid() and not ex["perime"], ex)
verif("verrou_prendre : déjà pris -> False (attente 0)", tl.verrou_prendre("autre", "x") is False)
tl.verrou_rendre("autre")
verif("verrou_rendre d'un nom jamais pris : verrou intact", lire(VERROU).strip() == txt)
tl.verrou_rendre("essai-trident")
verif("verrou_rendre : retiré", not os.path.exists(VERROU))
tl.verrou_prendre("essai-trident", "x")
ecrire(VERROU, "autre-agent 2026-12-27 pid 1\n", 0o644)
err = io.StringIO()
with contextlib.redirect_stderr(err):
    tl.verrou_rendre("essai-trident")
verif("verrou repris par un autre avant la remise : laissé ET journalisé", lire(VERROU).startswith("autre-agent") and "plus le nôtre" in err.getvalue(), err.getvalue())
raz()
tl.verrou_prendre("essai-trident", "x")
# audits-20261227 (reprise après contre-vérification) : chmod 555 n'arrête pas root, l'ancien essai passait par une branche toujours vraie.
# On fait échouer la suppression elle-même : os.unlink vu par kodi_verrou lève PermissionError, le reste de kodi_verrou est le vrai.
_kvm = tl._kv()
_os_vrai = _kvm.os
class _OsSansUnlink:
    def __getattr__(self, n):
        return getattr(_os_vrai, n)
    def unlink(self, c):
        raise PermissionError(13, "essai : suppression refusée", c)
_kvm.os = _OsSansUnlink()
err = io.StringIO()
try:
    with contextlib.redirect_stderr(err):
        tl.verrou_rendre("essai-trident")
finally:
    _kvm.os = _os_vrai
verif("remise impossible : verrou resté en place", os.path.exists(VERROU))
verif("remise impossible : journalisée (avant : except OSError: pass)", "remise impossible" in err.getvalue(), err.getvalue())
raz()

# =====================================================================================================================================
print("9. pause d'absence : af3-patchs.sh et box-restauration-test.py --kodi")
copier("af3-patchs.sh")
for mode in (["--appliquer"], ["--retour", "tout"], ["--verifier"]):
    raz(); open(P + "/config/BOX-ABSENTE", "w").close()
    rc, out = lancer(["bash", P + "/scripts/af3-patchs.sh"] + mode)
    verif("af3-patchs %s, box absente : refus code 75, aucune connexion, aucun verrou" % mode[0],
          rc == 75 and "pause d'absence" in out and ssh_cmds() == "" and lire(RPC_LOG) == "" and not os.path.exists(VERROU), (rc, out[-300:], ssh_cmds()))
raz()
BR = ('import importlib.util, json, sys\nsp = importlib.util.spec_from_file_location("br", %r)\nbr = importlib.util.module_from_spec(sp)\n'
      'sp.loader.exec_module(br)\nres = {"films": 40, "episodes": 400}\nbr.kodi(res)\nprint("RES", json.dumps(res, sort_keys=True))\n' % (S + "/box-restauration-test.py"))
open(ABS, "w").close(); fk("libre")
rc, out = py(BR)
verif("box-restauration --kodi, box absente : comparaison sautée, AUCUNE requête", "pause d'absence : comparaison sautée" in out and FKH["appels"] == [] and '"box_films"' not in out, (out, FKH["appels"]))
os.remove(ABS); fk("libre")
rc, out = py(BR)
verif("box-restauration --kodi, box présente (lib_commun.kodi_rpc, faux Kodi) : 42 films, 420 épisodes, mêmes lignes qu'avant",
      '"box_episodes": 420, "box_films": 42' in out and "box aujourd'hui : 42 films, 420 épisodes" in out and FKH["appels"] == ["VideoLibrary.GetMovies", "VideoLibrary.GetEpisodes"], (out, FKH["appels"]))
fk("muet")
rc, out = py(BR)
verif("box-restauration --kodi, Kodi muet : « comparaison impossible », jamais bloquant", rc == 0 and "comparaison avec la box impossible" in out, out)
srcbr = open(S + "/box-restauration-test.py", encoding="utf-8").read()
verif("box-restauration-test.py : plus de lire_env ni de JSON-RPC local", "def lire_env" not in srcbr and "urllib.request.Request" not in srcbr)

# =====================================================================================================================================
print("10. kodi-scan-cible.py : verrou exigé et contrôlé, lecture vérifiée (Kodi muet = refus)")
copier("kodi_verrou.py"); copier("trident/kodi-scan-cible.py")
os.makedirs(P + "/plan/trident", exist_ok=True)
ecrire(P + "/plan/trident/manifeste-films.jsonl", json.dumps({"nouveau": "Films/Essai (2020)/Essai.mkv"}) + "\n", 0o644)
ENV_SC = {"KIT_SECRETS": P + "/secrets", "KIT_KODI_HOTE": "127.0.0.1:%d" % FPORT, "KODI_VERROU_CHEMIN": VERROU,
          "KODI_SCAN_HEURE": "14:00", "KODI_SCAN_ATTENTE_S": "1", "KODI_SCAN_PAS_S": "0.2"}   # heure imposée : l'essai passe aussi la nuit
ecrire(P + "/secrets/media.env", "COREELEC_HOST=127.0.0.9\nCOREELEC_PASSWORD=FauxMdpEssai\n", 0o600)


def sc(verrou, e, *args):
    raz(); fk(e)
    if verrou:
        ecrire(VERROU, verrou + "\n", 0o644)
    return lancer([sys.executable, "-I", P + "/scripts/trident/kodi-scan-cible.py"] + list(args or ("films", "1")), env=ENV_SC)


MOI = "essai-scan 2026-12-27T21:00 pid %d (scan)" % os.getpid()
for nom, v, e, motif in (("verrou absent", None, "libre", "KODI-VERROU absent"),
                         ("verrou d'un autre processus", "autre-agent 2026-12-27 pid 1", "libre", "tenu par un autre"),
                         ("réservation de soirée", "soiree-maison 2026-12-27 pid %d" % os.getpid(), "libre", "soirée"),
                         ("lecture en cours", MOI, "lecture", "lecture en cours"),
                         ("Kodi muet", MOI, "muet", "ne répond pas")):
    rc, out = sc(v, e)
    verif("scan-cible, %s : refus code 75, aucun scan" % nom, rc == 75 and motif in out and "VideoLibrary.Scan" not in FKH["appels"], (rc, out, FKH["appels"]))
rc, out = sc(MOI, "libre")
verif("scan-cible, verrou tenu par l'appelant (parent) et box libre : scan lancé", rc == 0 and "VideoLibrary.Scan" in FKH["appels"], (rc, out))
verif("scan-cible films, tout confirmé : « scans confirmés : 1 / 1 »", "scans confirmés : 1 / 1" in out and "INCOMPLET" not in out, out)
# trident-ranger-genres-20261229 (retour de la session de la box) : plus de code 0 sur un scan incomplet, plage 02:30-04:45 refusée
rc, out = sc(MOI, "scan-actif")
verif("scan-cible films, (b) scan précédent toujours actif : code 1, aucun scan lancé, dossier listé non confirmé",
      rc == 1 and "VideoLibrary.Scan" not in FKH["appels"] and "scan précédent toujours actif" in out and "INCOMPLET : 1 dossier(s) non confirmé(s) : films/Essai (2020)/" in out, (rc, out, FKH["appels"]))
rc, out = sc(MOI, "scan-sans-fin")
verif("scan-cible films, (c) attente de fin de scan expirée : code 1, le dossier n'est pas compté confirmé",
      rc == 1 and FKH["appels"].count("VideoLibrary.Scan") == 1 and "fin non confirmée" in out and "scans confirmés : 0 / 1" in out and "INCOMPLET : 1 dossier(s)" in out, (rc, out, FKH["appels"]))
for h in ("02:30", "04:45"):
    ENV_SC["KODI_SCAN_HEURE"] = h
    rc, out = sc(MOI, "libre")
    verif("scan-cible films à %s : refus code 75, AUCUNE requête" % h, rc == 75 and "02:30 et 04:45" in out and FKH["appels"] == [], (rc, out, FKH["appels"]))
ENV_SC["KODI_SCAN_HEURE"] = "04:46"
rc, out = sc(MOI, "libre")
verif("scan-cible films à 04:46 : scan lancé", rc == 0 and "VideoLibrary.Scan" in FKH["appels"], (rc, out))
ENV_SC["KODI_SCAN_HEURE"] = "14:00"
# mode « series » (trident-ranger-genres-20261229) : il passe par la même fonction scanner() que films et lot, mais n'avait pas d'essai propre.
# Manifeste de renommage inventé : deux séries à scanner (l'une sur deux lignes : un seul scan), une ligne d'avant la date de départ par
# défaut (2026-12-13T16:55:00) et une ligne sans « nouveau », toutes deux ignorées.
SER = "smb://10.0.0.10/trident/series/"
ecrire(P + "/plan/trident/manifeste-series-renommage.jsonl", "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in (
    {"date": "2026-12-01T10:00:00", "nouveau": "Série Trop Ancienne (2001)/Saison 01/Série Trop Ancienne - S01E01.mkv"},
    {"date": "2026-12-14T09:00:00", "nouveau": "Les Phares d'Essai (2019)/Saison 01/Les Phares d'Essai - S01E01.mkv"},
    {"date": "2026-12-14T09:00:05", "nouveau": "Les Phares d'Essai (2019)/Saison 01/Les Phares d'Essai - S01E02.mkv"},
    {"date": "2026-12-15T09:00:00", "ancien": "Série Sans Suite/ep.mkv"},
    {"date": "2026-12-20T18:30:00", "nouveau": "Brume Inventée (2022)/Saison 02/Brume Inventée - S02E01.mkv"})), 0o644)
rc, out = sc(MOI, "libre", "series")
verif("scan-cible series, cas nominal : code 0, « scans confirmés : 2 / 2 », rien d'incomplet",
      rc == 0 and "2 dossiers" in out and "scans confirmés : 2 / 2" in out and "INCOMPLET" not in out and "NON " not in out, (rc, out, FKH["appels"]))
verif("scan-cible series, cas nominal : un scan par série du manifeste, dans l'ordre, ligne ancienne et ligne sans « nouveau » ignorées",
      FKH["dossiers"] == [SER + "Les Phares d'Essai (2019)/", SER + "Brume Inventée (2022)/"], FKH["dossiers"])
rc, out = sc(MOI, "libre", "series", "2026-12-20T00:00:00")
verif("scan-cible series avec date de départ : seule la série renommée depuis est scannée (code 0)",
      rc == 0 and FKH["dossiers"] == [SER + "Brume Inventée (2022)/"] and "scans confirmés : 1 / 1" in out, (rc, out, FKH["dossiers"]))
rc, out = sc(MOI, "scan-actif", "series")
verif("scan-cible series, (b) scan précédent toujours actif : code 1, aucun scan lancé, les deux séries listées non confirmées",
      rc == 1 and FKH["dossiers"] == [] and "VideoLibrary.Scan" not in FKH["appels"] and out.count("non lancé : scan précédent toujours actif") == 2
      and "scans confirmés : 0 / 2" in out
      and "INCOMPLET : 2 dossier(s) non confirmé(s) : series/Les Phares d'Essai (2019)/ | series/Brume Inventée (2022)/" in out, (rc, out, FKH["appels"]))
ENV_SC["KODI_SCAN_HEURE"] = "03:00"
rc, out = sc(MOI, "libre", "series")
verif("scan-cible series à 03:00 : refus code 75, AUCUNE requête", rc == 75 and "il est 03:00" in out and "02:30 et 04:45" in out and FKH["appels"] == [],
      (rc, out, FKH["appels"]))
ENV_SC["KODI_SCAN_HEURE"] = "14:00"
rc, out = sc("jmorin manuel 2026-12-27", "libre")
verif("scan-cible, verrou posé à la main sans pid : accepté (porteur humain)", rc == 0 and "VideoLibrary.Scan" in FKH["appels"], (rc, out))
rc, out = sc(None, "libre", "ping")
verif("scan-cible ping : sans verrou (aucun effet)", rc == 0 and FKH["appels"] == ["JSONRPC.Ping"], (rc, out, FKH["appels"]))
# audits-20261227 (reprise après contre-vérification) : pause d'absence respectée, scan comme ping, AUCUNE requête
ENV_SC["BOX_ABSENCE_INTERRUPTEUR"] = ABS
open(ABS, "w").close()
for args in (("films", "1"), ("ping",)):
    rc, out = sc(MOI, "libre", *args)
    verif("scan-cible %s, box en pause d'absence : refus code 75, AUCUNE requête" % args[0], rc == 75 and "pause d'absence" in out and FKH["appels"] == [], (rc, out, FKH["appels"]))
os.remove(ABS)
rc, out = sc(MOI, "libre")
verif("scan-cible, interrupteur d'absence retiré : scan lancé", rc == 0 and "VideoLibrary.Scan" in FKH["appels"], (rc, out))
del ENV_SC["BOX_ABSENCE_INTERRUPTEUR"]
raz()

# =====================================================================================================================================
print("11. reperes-calcul.py et kodi-ecran-noir.py : transport lib_commun.kodi_rpc (faux Kodi HTTP local)")
RP = ('import importlib.util, sys\nsys.argv = ["x"]\nsp = importlib.util.spec_from_file_location("rc", %r)\nm = importlib.util.module_from_spec(sp)\n'
      'sp.loader.exec_module(m)\nprint("LECTURE", m.lecture_en_cours())\n' % (S + "/reperes/reperes-calcul.py"))
for e, att, n in (("libre", "False", 1), ("lecture", "True", 2), ("muet", "False", None)):
    fk(e)
    rc, out = py(RP)
    verif("reperes-calcul.lecture_en_cours, Kodi %s -> %s (comportement d'avant)" % (e, att), "LECTURE " + att in out and (n is None or len(FKH["appels"]) == n), (out[-300:], FKH["appels"]))
open(ABS, "w").close(); fk("libre")
SANS_HOTE = {"KODI_RPC_HOTE": ""}               # adresse imposée retirée : lib_commun n'applique la pause qu'aux vraies adresses de la box
rc, out = py(RP, env=SANS_HOTE)
verif("reperes-calcul, box absente : aucune requête, pas de lecture", "LECTURE False" in out and FKH["appels"] == [], (out[-300:], FKH["appels"]))
os.remove(ABS)
EN = ('import importlib.util, sys\nsys.argv = ["x"]\nsp = importlib.util.spec_from_file_location("en", %r)\nm = importlib.util.module_from_spec(sp)\n'
      'sp.loader.exec_module(m)\ntry:\n    print("JOUEURS", m.rpc("Player.GetActivePlayers"))\nexcept Exception as e:\n    print("ERREUR", type(e).__name__)\n' % (S + "/kodi-ecran-noir.py"))
fk("libre"); rc, out = py(EN)
verif("kodi-ecran-noir.rpc, box libre : [] (contrat inchangé : « result »)", "JOUEURS []" in out, out[-300:])
fk("lecture"); rc, out = py(EN)
verif("kodi-ecran-noir.rpc, lecture : liste non vide", "JOUEURS [{" in out, out[-300:])
fk("muet"); rc, out = py(EN)
verif("kodi-ecran-noir.rpc, Kodi muet : exception (conditions() -> « Kodi ne répond pas »)", "ERREUR" in out, out[-300:])
open(ABS, "w").close(); fk("libre")
rc, out = py(EN, env=SANS_HOTE)
verif("kodi-ecran-noir.rpc, box absente : exception, aucune requête", "ERREUR" in out and FKH["appels"] == [], (out[-300:], FKH["appels"]))
os.remove(ABS)
FSRV.shutdown(); FSRV.server_close()

# =====================================================================================================================================
print("12. audits-20261227 : kodi-cec-sans-veille.sh (repos 2 min, revérifié avant l'arrêt de Kodi) et box-episodes-20261222.sh (lecture revérifiée)")
B2 = T + "/bin-cec"
os.makedirs(B2, exist_ok=True)
ecrire(B2 + "/timeout", '#!/bin/sh\ncase "$*" in *"/dev/tcp/"*) exit 0 ;; esac\nexec /usr/bin/timeout "$@"\n')   # port 22 de la box : « ouvert » (faux)
CEC = P + "/scripts/kodi-cec-sans-veille.sh"
ENV_CEC = {"PATH": B2 + ":" + ENV["PATH"]}
for e_, attendu in (("menus", "télécommande utilisée depuis moins de 2 min"), ("lecture", "lecture en cours")):
    raz(); etat(e_)
    rc, out = lancer(["bash", CEC, "--appliquer"], env=ENV_CEC)
    verif("kodi-cec-sans-veille %s : sortie 3 sans prise du verrou ni arrêt de Kodi" % e_, rc == 3 and attendu in out and "systemctl stop" not in lire(SSH_LOG)
          and not os.path.exists(VERROU), (rc, out[-400:], lire(SSH_LOG)))
raz(); etat("libre")
rc, out = lancer(["bash", CEC, "--appliquer"], env=dict(ENV_CEC, FAUX_SSH_CAT="<settings/>\n", FAUX_SSH_BASCULE="mkdir -p '/storage/.claude-cec-avant=>menus"))
verif("kodi-cec-sans-veille : télécommande reprise après la prise du verrou : Kodi NON arrêté, verrou rendu, sortie 3",
      rc == 3 and "Kodi NON arrêté" in out and "systemctl stop" not in lire(SSH_LOG) and not os.path.exists(VERROU), (rc, out[-500:], lire(SSH_LOG)))
raz(); etat("libre")
rc, out = lancer(["bash", CEC, "--retour", "20261201-000000"], env=dict(ENV_CEC, FAUX_SSH_BASCULE=".claude-cec-avant-20261201-000000/home=>lecture"))
verif("kodi-cec-sans-veille --retour : lecture démarrée après la prise du verrou : Kodi NON arrêté", rc == 3 and "systemctl stop" not in lire(SSH_LOG)
      and not os.path.exists(VERROU), (rc, out[-500:], lire(SSH_LOG)))
BE = P + "/scripts/box-episodes-20261222.sh"
src_be = open(BE, encoding="utf-8").read()
fonctions = "\n".join(l for l in src_be.splitlines() if l.startswith(("dit()", "lecture_vide()")))
fonctions += "\n" + src_be[src_be.index("redemarrer_addon() {"):src_be.index("\n}\n", src_be.index("redemarrer_addon() {")) + 3]
for e_, relance in (("lecture", False), ("libre", True)):
    raz(); etat(e_)
    rc, out = lancer(["bash", "-c", "set -euo pipefail; rpc() { kodi-rpc \"$@\"; }; sleep() { :; }\n%s\nredemarrer_addon service.essai" % fonctions])
    n = lire(RPC_LOG).count("Addons.SetAddonEnabled")
    verif("box-episodes redemarrer_addon, box %s : %s" % (e_, "désactivé puis réactivé" if relance else "rien relancé, dit « à refaire hors lecture »"),
          rc == 0 and (n == 2 if relance else (n == 0 and "à refaire hors lecture" in out)), (rc, out, lire(RPC_LOG)))
blocs = [i for i in range(len(src_be)) if src_be.startswith('rpc Addons.SetAddonEnabled \'{"addonid":"service.upnext","enabled":false}', i)]
verif("box-episodes : chaque bascule d'Up Next (appliquer, retour) précédée d'une nouvelle vérification de lecture",
      len(blocs) == 2 and all("if ! lecture_vide; then" in src_be[max(0, i - 400):i] for i in blocs), blocs)
verif("box-episodes-20261222.sh et kodi-cec-sans-veille.sh : syntaxe bash", all(subprocess.run(["bash", "-n", f]).returncode == 0 for f in (BE, CEC)))
raz(); etat("libre")

shutil.rmtree(T, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
