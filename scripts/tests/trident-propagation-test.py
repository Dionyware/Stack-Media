#!/usr/bin/env python3
"""Essai HORS LIGNE (audits-20261227, reprise après contre-vérification) : propagation d'une reconnexion du disque USB Trident vers les
montages « bind » d'un conteneur, rejouée avec des tmpfs dans un espace de noms de montage isolé (unshare -m), comme Docker les pose
(bind récursif, puis propagation réglée). Aucun vrai disque, aucun conteneur, rien de monté hors de l'espace de noms.

Ce que l'essai établit (preuve du commentaire « limite connue » de compose.yaml, au-dessus de radarr) :
  A. bind de /srv/media/trident/Films (état actuel, rprivate) : garde l'ancien disque après reconnexion ;
  B. bind de la RACINE /srv/media/trident en rslave, disque présent au démarrage (cas courant) : garde AUSSI l'ancien disque ;
  C. même bind rslave, disque ABSENT au démarrage : reçoit le disque branché ensuite ;
  D. bind du PARENT /srv/media en rslave : reçoit la reconnexion (mais exposerait tout /srv/media).
Il faut être root (CAP_SYS_ADMIN) : sinon l'essai le dit et sort en 0 (rien vérifié)."""
import os, shutil, subprocess, sys, tempfile

if os.geteuid() != 0 or not shutil.which("unshare"):
    print("non lancé : root et unshare nécessaires (0 vérification)")
    sys.exit(0)

T = tempfile.mkdtemp(prefix="trident-propagation-")
SCRIPT = r'''
set -eu
T=$1
H=$T/hote/media                                     # « /srv/media » de l'hôte (partagé, comme sous systemd)
mkdir -p $H $T/cA $T/cB $T/cC $T/cD
mount -t tmpfs media $H && mount --make-shared $H
mkdir -p $H/trident
branche() { mount -t tmpfs "$1" $H/trident; mkdir -p $H/trident/Films; touch "$H/trident/Films/$1"; }
debranche() { umount -l $H/trident; }
lie() { mount --rbind "$1" "$2"; mount --make-r"$3" "$2"; }   # comme Docker : bind récursif puis propagation
# C : conteneur démarré disque ABSENT, racine en rslave
lie $H/trident $T/cC slave
branche un
# A : Films seul (actuel, rprivate) ; B : racine en rslave, disque présent ; D : parent en rslave
lie $H/trident/Films $T/cA private
lie $H/trident $T/cB slave
lie $H $T/cD slave
# reconnexion USB : l'ancien montage meurt, un nouveau prend sa place
debranche; branche deux
v() { if [ -e "$1" ]; then echo oui; else echo non; fi; }
echo "A $(v $T/cA/deux) $(v $T/cA/un)"
echo "B $(v $T/cB/Films/deux) $(v $T/cB/Films/un)"
echo "C $(v $T/cC/Films/deux)"
echo "D $(v $T/cD/trident/Films/deux)"
'''
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else "  [%s]" % str(detail)[:600]))
    OK, KO = OK + bool(cond), KO + (not cond)


try:
    r = subprocess.run(["unshare", "-m", "--propagation", "private", "sh", "-c", SCRIPT, "sh", T], capture_output=True, text=True, timeout=30)
    # correctif 28/12 : l'unité de nuit (RestrictNamespaces=net) refuse « unshare -m » (« Opération non permise ») : 5 rouges à 05:30. Le même
    # scénario est alors rejoué dans une unité transitoire (comme kodi-faux-hote et le banc de rapatriement) : /tmp privé, sans réseau, bornée
    # à 60 s ; les tmpfs restent dans son espace de noms de montage et disparaissent avec elle.
    refus = ("non permise" in r.stderr) or ("not permitted" in r.stderr)
    if r.returncode and refus and shutil.which("systemd-run"):
        r = subprocess.run(["systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec",
                            "--unit=essai-trident-propagation-%d" % os.getpid(), "-p", "PrivateTmp=yes", "-p", "PrivateNetwork=yes",
                            "-p", "ProtectHome=yes", "-p", "NoNewPrivileges=yes", "-p", "RuntimeMaxSec=60", "-E", "LANG=C.UTF-8",
                            "unshare", "-m", "--propagation", "private", "sh", "-c", SCRIPT, "sh", "/tmp/trident-propagation"],
                           capture_output=True, text=True, timeout=90)
        print("(unshare refusé ici : scénario rejoué dans une unité transitoire)")
    res = dict((l.split()[0], l.split()[1:]) for l in r.stdout.splitlines() if l[:2] in ("A ", "B ", "C ", "D "))
    verifier("essai lancé (espace de noms isolé)", r.returncode == 0 and len(res) == 4, r.stdout + r.stderr)
    verifier("A. Films seul (actuel) : ne voit pas le disque rebranché, garde l'ancien", res.get("A") == ["non", "oui"], res)
    verifier("B. racine rslave, disque présent au démarrage : ne voit PAS le disque rebranché", res.get("B") == ["non", "oui"], res)
    verifier("C. racine rslave, disque absent au démarrage : voit le disque branché ensuite", res.get("C") == ["oui"], res)
    verifier("D. parent rslave : voit la reconnexion", res.get("D") == ["oui"], res)
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
