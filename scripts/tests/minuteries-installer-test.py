#!/usr/bin/env python3
"""Essai HORS LIGNE de scripts/minuteries-20261229-installer.sh (minuteries-finitions-20261229) : pose, contrôle et retrait des minuteries
media-pistes-defaut-lot et media-st-traduire-jour. Tout se passe dans un dossier temporaire : faux /etc/systemd/system, faux dossier de
sauvegarde, faux systemctl et faux systemd-analyze (ils notent leurs appels). Le vrai /etc n'est ni lu ni écrit, aucune unité n'est
activée, lancée ni arrêtée. Les unités copiées sont celles du dépôt.
usage : python3 -I minuteries-installer-test.py"""
import filecmp, glob, os, re, shutil, subprocess, sys, tempfile

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTIL = os.path.join(SCRIPTS, "minuteries-20261229-installer.sh")
T = os.path.realpath(tempfile.mkdtemp(prefix="minuteries-installer-essai-"))
ETC, SAUV, APPELS = T + "/etc", T + "/sauv", T + "/appels.txt"
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (str(detail)[:500],)))


def faux(nom, corps):
    p = os.path.join(T, nom)
    with open(p, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\necho \"%s $*\" >> '%s'\n%s\n" % (nom, APPELS, corps))
    os.chmod(p, 0o755)
    return p


SYSTEMCTL = faux("systemctl", 'case "$1" in is-enabled) echo disabled; exit 1;; is-active) echo inactive; exit 3;; esac; exit 0')
ANALYSE = faux("systemd-analyze", 'exit "${FAUX_ANALYSE:-0}"')


def lancer(*args, depot=SCRIPTS, **env):
    e = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "MINUTERIES_DEPOT": depot, "MINUTERIES_ETC": ETC, "MINUTERIES_SAUV": SAUV,
         "MINUTERIES_SYSTEMCTL": SYSTEMCTL, "MINUTERIES_ANALYSE": ANALYSE}
    e.update(env)
    return subprocess.run(["/bin/bash", OUTIL] + list(args), capture_output=True, text=True, env=e, timeout=60)


def appels(vider=True):
    try:
        a = open(APPELS, encoding="utf-8").read().splitlines()
    except OSError:
        a = []
    if vider and os.path.exists(APPELS):
        os.unlink(APPELS)
    return a


def arbre(d):
    return sorted(os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs)


try:
    src = open(OUTIL, "rb").read()
    txt = src.decode("utf-8")
    print("1. forme du script")
    verif("fins de ligne LF, set -euo pipefail, exécutable", b"\r" not in src and "\nset -euo pipefail\n" in txt and os.access(OUTIL, os.X_OK))
    verif("bash -n", subprocess.run(["/bin/bash", "-n", OUTIL], capture_output=True).returncode == 0)
    fichiers = re.search(r"^FICHIERS=\(([^)]*)\)", txt, re.M | re.S).group(1).split()
    du_depot = sorted(os.path.relpath(f, SCRIPTS) for motif in ("media-pistes-defaut-lot.*", "media-st-traduire-jour.*")
                      for g in glob.glob(os.path.join(SCRIPTS, motif))
                      for f in ([g] if os.path.isfile(g) else [os.path.join(g, x) for x in os.listdir(g)]))
    verif("la liste posée est exactement celle des fichiers des deux unités dans le dépôt (fichier d'ajustement compris)", sorted(fichiers) == du_depot,
          (sorted(fichiers), du_depot))
    verif("seules les deux minuteries sont activées", re.search(r"^MINUTERIES=\(([^)]*)\)", txt, re.M).group(1).split()
          == ["media-pistes-defaut-lot.timer", "media-st-traduire-jour.timer"])
    code = "\n".join(l for l in txt.splitlines() if not l.lstrip().startswith("#"))
    verif("aucun service n'est lancé, relancé ni arrêté par le script ; ni horaire ni taille de lot dans le script",
          not re.search(r"\b(start|restart|try-restart|stop|kill)\b", code) and "OnCalendar" not in code and "PISTES_LOT_N" not in code)
    verif("chemins par défaut : dépôt de main, /etc/systemd/system, dossier de sauvegarde du chantier",
          "DEPOT=${MINUTERIES_DEPOT:-/srv/media-stack/scripts}" in txt and "ETC=${MINUTERIES_ETC:-/etc/systemd/system}" in txt
          and "SAUV=${MINUTERIES_SAUV:-/var/lib/autre-service/sauvegardes/minuteries-20261229}" in txt)

    print("2. usage et simulation")
    r = lancer()
    verif("sans argument : usage, code 2, rien d'appelé ni d'écrit", r.returncode == 2 and "usage" in r.stderr and not appels() and not os.path.exists(ETC))
    r = lancer("--help")
    verif("argument inconnu : usage, code 2", r.returncode == 2 and not appels() and not os.path.exists(ETC))
    r = lancer("--simuler")
    a = appels()
    verif("--simuler : cinq fichiers « serait créé », code 0", r.returncode == 0 and r.stdout.count("serait créé : ") == 5, r.stdout + r.stderr)
    verif("--simuler : rien écrit (ni faux /etc, ni sauvegarde)", not os.path.exists(ETC) and not os.path.exists(SAUV))
    verif("--simuler : systemd seulement interrogé (is-enabled, is-active), unités du dépôt vérifiées",
          all(x.startswith(("systemctl is-enabled ", "systemctl is-active ", "systemd-analyze verify ")) for x in a)
          and any(x.startswith("systemd-analyze verify ") and x.count(SCRIPTS + "/media-") == 4 for x in a), a)

    print("3. pose")
    r = lancer("--appliquer", FAUX_ANALYSE="1")
    verif("--appliquer : vérification en échec -> rien posé, rien activé, code non nul", r.returncode != 0 and not os.path.exists(ETC)
          and not any(x.startswith("systemctl") for x in appels()), r.stdout + r.stderr)
    vide = T + "/depot-incomplet"
    os.makedirs(vide)
    shutil.copy(SCRIPTS + "/media-pistes-defaut-lot.service", vide)
    r = lancer("--appliquer", depot=vide)
    verif("--appliquer : fichier absent du dépôt -> rien posé, rien activé, code non nul", r.returncode != 0 and "ABSENT du dépôt" in r.stderr
          and not os.path.exists(ETC) and not appels(), r.stdout + r.stderr)
    r = lancer("--appliquer")
    a = appels()
    verif("--appliquer : code 0, cinq fichiers posés, identiques au dépôt, mode 644", r.returncode == 0 and arbre(ETC) == sorted(fichiers)
          and all(filecmp.cmp(os.path.join(SCRIPTS, f), os.path.join(ETC, f), shallow=False) and os.stat(os.path.join(ETC, f)).st_mode & 0o777 == 0o644
                  for f in fichiers), (r.stdout + r.stderr, arbre(ETC)))
    sysctl = [x for x in a if x.startswith("systemctl")]
    verif("--appliquer : daemon-reload, puis enable --now des DEUX MINUTERIES seulement, puis list-timers ; rien d'autre",
          sysctl == ["systemctl daemon-reload", "systemctl enable --now media-pistes-defaut-lot.timer media-st-traduire-jour.timer",
                     "systemctl list-timers --no-pager media-pistes-defaut-lot.timer media-st-traduire-jour.timer"], sysctl)
    poses = [d for d in os.listdir(SAUV)]
    verif("--appliquer : copie de ce qui est posé (pose-<horodatage>/), aucune « copie d'avant » à la première pose",
          len(poses) == 1 and poses[0].startswith("pose-") and arbre(os.path.join(SAUV, poses[0])) == sorted(fichiers), poses)
    r = lancer("--simuler")
    appels()
    verif("--simuler après la pose : cinq fichiers « identique, rien à faire »", r.stdout.count("identique, rien à faire : ") == 5, r.stdout)
    shutil.rmtree(SAUV)
    with open(ETC + "/media-pistes-defaut-lot.timer", "a", encoding="utf-8") as f:
        f.write("# ligne ajoutée à la main\n")
    r = lancer("--simuler")
    appels()
    verif("--simuler : un fichier installé différent est dit « SERAIT REMPLACÉ », rien écrit", r.stdout.count("SERAIT REMPLACÉ") == 1
          and r.stdout.count("identique, rien à faire : ") == 4 and not os.path.exists(SAUV), r.stdout)
    r = lancer("--appliquer")
    appels()
    avant = [d for d in os.listdir(SAUV) if d.startswith("avant-")]
    verif("--appliquer sur un fichier différent : copie d'avant gardée (ce seul fichier), puis remplacé par celui du dépôt",
          r.returncode == 0 and len(avant) == 1 and arbre(os.path.join(SAUV, avant[0])) == ["media-pistes-defaut-lot.timer"]
          and "ligne ajoutée à la main" in open(os.path.join(SAUV, avant[0], "media-pistes-defaut-lot.timer"), encoding="utf-8").read()
          and filecmp.cmp(SCRIPTS + "/media-pistes-defaut-lot.timer", ETC + "/media-pistes-defaut-lot.timer", shallow=False), (r.stdout + r.stderr, avant))

    print("4. retour")
    shutil.rmtree(SAUV)
    with open(ETC + "/autre-chose.service", "w", encoding="utf-8") as f:
        f.write("[Unit]\nDescription=unité voisine, jamais touchée\n")
    with open(ETC + "/media-st-traduire-jour.service", "a", encoding="utf-8") as f:
        f.write("# ligne ajoutée à la main\n")
    r = lancer("--retour")
    a = appels()
    verif("--retour : minuteries désactivées, puis daemon-reload ; rien d'autre",
          a == ["systemctl disable --now media-pistes-defaut-lot.timer media-st-traduire-jour.timer", "systemctl daemon-reload"], a)
    verif("--retour : les cinq fichiers et le dossier .service.d retirés, le reste du dossier intact", r.returncode == 0 and arbre(ETC) == ["autre-chose.service"]
          and not os.path.exists(ETC + "/media-st-traduire-jour.service.d"), arbre(ETC))
    gardes = [d for d in os.listdir(SAUV)] if os.path.isdir(SAUV) else []
    verif("--retour : le fichier qui différait du dépôt est gardé (retour-<horodatage>/)",
          len(gardes) == 1 and gardes[0].startswith("retour-") and arbre(os.path.join(SAUV, gardes[0])) == ["media-st-traduire-jour.service"], gardes)
    verif("--retour : dit comment remettre les drapeaux et où lire le retour des traductions", "pistes-defaut-corriger.py --retour" in r.stdout
          and "st-traduire-nuit.py" in r.stdout and "VERROU_NUIT" in r.stdout)
    r = lancer("--retour")
    appels()
    verif("--retour une seconde fois : sans erreur", r.returncode == 0 and arbre(ETC) == ["autre-chose.service"], r.stdout + r.stderr)
    r = lancer("--appliquer")
    appels()
    verif("pose après un retour : les cinq fichiers reviennent", r.returncode == 0 and arbre(ETC) == sorted(fichiers + ["autre-chose.service"]))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("minuteries-installer : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
