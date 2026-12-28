#!/usr/bin/env python3
"""outillage-20261228 : scripts/essai-lourd.sh (essai lourd sous le verrou machine des suites, priorité basse). Verrou temporaire,
aucune vraie suite, aucun navigateur : la « commande lourde » est un petit shell."""
import fcntl, os, subprocess, sys, tempfile, threading, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
OUTIL = PILE + "/scripts/essai-lourd.sh"
LANCEUR = PILE + "/scripts/tests/tout-lancer.py"
ok = ko = 0


def verifier(m, c, info=""):
    global ok, ko
    if c:
        ok += 1
        print("ok    " + m)
    else:
        ko += 1
        print("ÉCHEC " + m + ((" : " + str(info)[:300]) if info else ""))


D = tempfile.mkdtemp(prefix="essai-lourd-")
VERROU = D + "/v/.suite-machine"
os.environ.pop("TESTS_SUITE_PARENT", None)   # lancé par la suite de nuit : la marque de la suite parente fausserait les cas 2 à 4


def lancer(cmd, attente=5, parent=None):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "TESTS_SUITE_VERROU": VERROU, "ESSAI_LOURD_ATTENTE": str(attente)}
    if parent:
        env["TESTS_SUITE_PARENT"] = parent
    t0 = time.monotonic()
    r = subprocess.run([OUTIL, "sh", "-c", cmd], env=env, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr, time.monotonic() - t0


# 1. verrou libre : la commande tourne en priorité basse, son code est rendu, le porteur est noté
code, out, err, _ = lancer("nice; exit 7")
verifier("verrou libre : code de la commande rendu (7)", code == 7, (code, err))
try:
    verifier("priorité basse : nice 15 au moins dans la commande", int(out.split()[0]) >= 15, out)
except (ValueError, IndexError):
    verifier("priorité basse : nice 15 au moins dans la commande", False, out)
qui = open(VERROU + ".qui").read() if os.path.exists(VERROU + ".qui") else ""
verifier("le porteur est noté (essai lourd sh)", "essai lourd sh" in qui, qui)
verifier("E/S « idle » demandées (ionice -c3)", "ionice -c3" in open(OUTIL).read())

# 2. verrou tenu (par une suite : même verrou flock que tout-lancer) : attente épuisée -> 75, rien lancé, porteur cité
tenu = open(VERROU, "a+")
fcntl.flock(tenu, fcntl.LOCK_EX)
open(VERROU + ".qui", "w").write("pid 4242, racine /srv/media-stack, depuis 05:30\n")
code, out, err, duree = lancer("echo LANCE", attente=1)
verifier("verrou pris : code 75 après l'attente, commande non lancée", code == 75 and "LANCE" not in out, (code, out, err))
verifier("verrou pris : le porteur est cité", "pid 4242" in err, err)

# 3. verrou rendu pendant l'attente : la commande part ensuite
threading.Timer(1.5, lambda: fcntl.flock(tenu, fcntl.LOCK_UN)).start()
code, out, err, duree = lancer("echo LANCE", attente=20)
verifier("verrou rendu pendant l'attente : commande lancée ensuite", code == 0 and "LANCE" in out and duree >= 1.0, (code, duree, err))

# 4. appelé depuis une série d'une suite (TESTS_SUITE_PARENT) : pas d'attente du verrou de la suite parente
fcntl.flock(tenu, fcntl.LOCK_EX)
code, out, err, duree = lancer("echo LANCE", attente=20, parent="1")
verifier("depuis une suite : lancé tout de suite malgré le verrou tenu", code == 0 and "LANCE" in out and duree < 10, (code, duree, err))
fcntl.flock(tenu, fcntl.LOCK_UN)

# 5. pendant l'essai lourd, le verrou est tenu : une suite (même fichier, flock) ne peut pas le prendre
p = subprocess.Popen([OUTIL, "sh", "-c", "sleep 3"], env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "TESTS_SUITE_VERROU": VERROU})
time.sleep(1)
essai = open(VERROU, "a+")
try:
    fcntl.flock(essai, fcntl.LOCK_EX | fcntl.LOCK_NB)
    pris = False
    fcntl.flock(essai, fcntl.LOCK_UN)
except BlockingIOError:
    pris = True
p.wait(timeout=30)
verifier("pendant l'essai lourd, le verrou des suites est tenu", pris)
try:
    fcntl.flock(essai, fcntl.LOCK_EX | fcntl.LOCK_NB)
    libre = True
except BlockingIOError:
    libre = False
verifier("… et rendu à la fin de l'essai", libre)
verifier("même fichier de verrou que tout-lancer.py", "/var/lib/media-tests-nuit/.suite-machine" in open(OUTIL).read()
         and "/var/lib/media-tests-nuit/.suite-machine" in open(LANCEUR).read())

print("=> %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
