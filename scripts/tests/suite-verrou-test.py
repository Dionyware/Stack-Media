#!/usr/bin/env python3
"""outillage-20261227 : verrou MACHINE du lanceur d'essais (tout-lancer.py) : une seule suite complète à la fois.
Hors réseau, sans série lancée (toutes sautées), état et verrou dans un dossier temporaire ; ne touche ni l'état réel ni le vrai verrou."""
import fcntl, importlib.util, os, subprocess, sys, tempfile, threading, time

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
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


D = tempfile.mkdtemp(prefix="suite-verrou-")
os.environ["MEDIA_STACK_RACINE"] = PILE
spec = importlib.util.spec_from_file_location("tout_lancer", LANCEUR)
tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
toutes = ",".join(s[0] for s in tl.SERIES)
VERROU = D + "/verrou/.suite-machine"


os.environ.pop("TESTS_SUITE_PARENT", None)   # lancé par la suite de nuit : la marque de la suite parente ne doit pas fausser les cas 1 à 4


def lancer(attente, nom, parent=None, pas="0.2"):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": D, "MEDIA_STACK_RACINE": PILE,
           "TESTS_NUIT_ETAT": D + "/etat-" + nom, "TESTS_NUIT_TRAVAIL": D + "/travail-" + nom, "TESTS_NUIT_RAPPORTS": D + "/rapports-" + nom,
           "TESTS_NUIT_SAUTER": toutes, "TESTS_NUIT_SANS_NTFY": "1", "TESTS_SUITE_VERROU": VERROU,
           "TESTS_SUITE_ATTENTE": str(attente), "TESTS_SUITE_PAS": pas}
    if parent:
        env["TESTS_SUITE_PARENT"] = parent
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-I", LANCEUR, "--lancer"], env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr, time.monotonic() - t0


verifier("le chemin réel du verrou est fixe, hors de l'état choisi (TESTS_NUIT_ETAT ne le déplace pas)",
         "/var/lib/media-tests-nuit/.suite-machine" in open(LANCEUR, encoding="utf-8").read())

# 1. verrou libre : la suite passe et écrit qui la tient
code, out, _ = lancer(0, "libre")
verifier("verrou libre : suite lancée (aucune série, code 0)", code == 0, (code, out[-300:]))
try:
    qui = open(VERROU + ".qui", encoding="utf-8").read()
except OSError:
    qui = ""
verifier("le porteur est noté (pid, racine)", qui.startswith("pid ") and PILE in qui, qui)

# 2. verrou tenu par une autre suite, sans attente : rien lancé, code 75 (passage sauté, pas un échec), message clair
os.makedirs(os.path.dirname(VERROU), exist_ok=True)
tenu = open(VERROU, "a+")
fcntl.flock(tenu, fcntl.LOCK_EX)
open(VERROU + ".qui", "w").write("pid 4242, racine /ailleurs, depuis 14:40\n")
code, out, _ = lancer(0, "pris")
verifier("verrou pris : code 75 (passage sauté)", code == 75, (code, out[-300:]))
_u = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media-tests-nuit.service"), encoding="utf-8").read()
verifier("media-tests-nuit.service compte 75 comme un succès (SuccessExitStatus)",
         "75" in " ".join(l.split("=", 1)[1] for l in _u.splitlines() if l.startswith("SuccessExitStatus=")).split())
verifier("verrou pris : le message dit qui le tient", "pid 4242" in out and "rien lancé" in out, out[-300:])
verifier("verrou pris : aucun rapport écrit", not os.path.exists(D + "/rapports-pris") or not os.listdir(D + "/rapports-pris"))

# 3. verrou pris puis rendu pendant l'attente : la suite attend puis passe
threading.Timer(1.5, lambda: fcntl.flock(tenu, fcntl.LOCK_UN)).start()
code, out, duree = lancer(20, "attente")
verifier("verrou rendu pendant l'attente : la suite passe ensuite (code 0)", code == 0, (code, out[-300:]))
verifier("… après avoir attendu (au moins 1 s) et l'avoir dit", duree >= 1.0 and "attente de sa fin" in out, (duree, out[-200:]))

# 3 bis. verrou-suite-file-20261228 : attente BLOQUANTE sur le verrou, pas un sondage : même avec un pas de sondage de 60 s,
# la suite part dès que le verrou est rendu (avant : elle perdait toujours la course contre les « flock -w » d'essai-lourd.sh)
fcntl.flock(tenu, fcntl.LOCK_EX)
threading.Timer(1.5, lambda: fcntl.flock(tenu, fcntl.LOCK_UN)).start()
code, out, duree = lancer(30, "file", pas="60")
verifier("attente bloquante : la suite part dès le verrou rendu (moins de 10 s, pas de sondage de 60 s)", code == 0 and 1.0 <= duree < 10, (code, duree))

# 4. attente épuisée : abandon
fcntl.flock(tenu, fcntl.LOCK_EX)
code, out, duree = lancer(1, "epuise")
verifier("attente épuisée : code 75 après environ 1 s", code == 75 and 0.9 <= duree < 30, (code, duree))
fcntl.flock(tenu, fcntl.LOCK_UN)
tenu.close()

# 4b. lanceur rappelé par une série d'une suite (TESTS_SUITE_PARENT) : pas d'attente du verrou tenu par la suite parente
t2 = open(VERROU, "a+")
fcntl.flock(t2, fcntl.LOCK_EX)
code, out, duree = lancer(30, "imbrique", parent="1")
verifier("série d'une suite qui rappelle le lanceur : passe tout de suite malgré le verrou de la suite parente", code == 0 and duree < 20, (code, duree, out[-200:]))
verifier("le lanceur transmet TESTS_SUITE_PARENT à ses séries", 'env["TESTS_SUITE_PARENT"] = str(os.getpid())' in open(LANCEUR, encoding="utf-8").read())
fcntl.flock(t2, fcntl.LOCK_UN)
t2.close()

# 5. priorité basse : le lanceur ne remonte jamais une priorité et descend à nice 10 au moins
src = open(LANCEUR, encoding="utf-8").read()
verifier("priorité basse appelée après la prise du verrou", "machine = prendre_verrou_machine()" in src and "priorite_basse()" in src)
verifier("nice : seulement si la priorité est plus haute que 10 (jamais remontée)", "os.getpriority(os.PRIO_PROCESS, 0) < 10" in src)

print("=> %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
