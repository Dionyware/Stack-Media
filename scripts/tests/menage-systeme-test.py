#!/usr/bin/env python3
"""Essais HORS LIGNE du ménage système (menage-systeme-20261228) : scripts/menage-systeme.py --simuler / --appliquer / --retour.

Faux dépôt git (vrai git, dossier temporaire) avec des worktrees de chaque sorte, faux /proc (cwd, fd, comm, cmdline), faux docker,
journalctl et apt-get en tête du PATH, faux caches pip / apt / Playwright, faux journal persistant. Rien de la station n'est lu ni touché ;
aucune requête réseau. Vérifie aussi les interdits absolus (fonction interdit) et la commande Docker exacte (jamais d'image ni de volume)."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.normpath(os.path.join(ICI, "..", ".."))
for v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI"):   # rien ne doit partir, même par erreur
    os.environ.pop(v, None)
os.environ["MEDIA_STACK_RACINE"] = RACINE
SCRIPT = os.path.join(RACINE, "scripts", "menage-systeme.py")
OK = KO = 0
VIEUX = time.time() - 10 * 86400
TROIS_JOURS = time.time() - 3 * 86400


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else "  [%s]" % str(detail)[:900]))
    OK, KO = OK + bool(cond), KO + (not cond)


TMP = tempfile.mkdtemp(prefix="menage-systeme-test-")
BIN, DEPOT, PROC, ETAT = (os.path.join(TMP, x) for x in ("bin", "depot", "proc", "etat"))
HOME, JOURNAL, APT = (os.path.join(TMP, x) for x in ("home", "journal", "apt"))
WT = os.path.join(DEPOT, ".claude", "worktrees")
APPELS = os.path.join(TMP, "appels.log")
for d in (BIN, PROC, HOME, os.path.join(TMP, "home-git")):
    os.makedirs(d)


def ecrire(chemin, texte, mode=0o644, quand=None):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)
    if quand:
        os.utime(chemin, (quand, quand))


def vieillir(chemin, quand=VIEUX):
    for base, dossiers, fichiers in os.walk(chemin, topdown=False):
        for n in dossiers + fichiers:
            os.utime(os.path.join(base, n), (quand, quand), follow_symlinks=False)
    os.utime(chemin, (quand, quand))


ENV = dict(os.environ, PATH=BIN + ":" + os.environ.get("PATH", "/usr/bin:/bin"), HOME=os.path.join(TMP, "home-git"),
           GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="essai", GIT_AUTHOR_EMAIL="essai@exemple.invalid",
           GIT_COMMITTER_NAME="essai", GIT_COMMITTER_EMAIL="essai@exemple.invalid", MENAGE_DEPOT=DEPOT, MENAGE_PROC=PROC,
           MENAGE_ETAT=ETAT, MENAGE_HOME=HOME, MENAGE_JOURNAL=JOURNAL, MENAGE_APT_CACHE=APT, FAUX_APPELS=APPELS)
ENV.pop("MENAGE_WORKTREES", None)


def g(*a, cwd=DEPOT):
    r = subprocess.run(["git"] + list(a), cwd=cwd, env=ENV, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("git %s : %s" % (a, r.stderr))
    return r.stdout.strip()


def lancer(*a):
    r = subprocess.run([sys.executable, "-I", SCRIPT] + list(a), env=ENV, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


# ------------------------------------------------------------------------------------------------ faux outils
ecrire(os.path.join(BIN, "docker"), r'''#!/usr/bin/python3 -I
import os, sys
open(os.environ["FAUX_APPELS"], "a").write("docker " + " ".join(sys.argv[1:]) + "\n")
a = sys.argv[1:]
if a[:2] == ["system", "df"]:
    print('{"Active":"0","Reclaimable":"1.5GB (12%)","Size":"12.4GB","TotalCount":"94","Type":"Build Cache"}')
    print('{"Active":"39","Reclaimable":"52.68GB (77%)","Size":"67.85GB","TotalCount":"51","Type":"Images"}')
elif a == ["builder", "prune", "--filter", "until=168h", "-f"]:
    print("Deleted build cache objects:\nabc123\n\nTotal reclaimed space: 1.5GB")
else:
    sys.exit("commande docker inattendue")
''', 0o755)
ecrire(os.path.join(BIN, "journalctl"), r'''#!/usr/bin/python3 -I
import os, sys
open(os.environ["FAUX_APPELS"], "a").write("journalctl " + " ".join(sys.argv[1:]) + "\n")
d = [a for a in sys.argv if a.startswith("--directory=")][0].split("=", 1)[1]
for base, _, noms in os.walk(d):
    for n in noms:
        if "@" in n:
            os.unlink(os.path.join(base, n))
print("Vacuuming done, freed 2.0M of archived journals from %s." % d)
''', 0o755)
ecrire(os.path.join(BIN, "apt-get"), r'''#!/usr/bin/python3 -I
import glob, os, sys
open(os.environ["FAUX_APPELS"], "a").write("apt-get " + " ".join(sys.argv[1:]) + "\n")
if sys.argv[1:] != ["clean"]:
    sys.exit(100)
for f in glob.glob(os.environ["MENAGE_APT_CACHE"] + "/archives/*.deb") + glob.glob(os.environ["MENAGE_APT_CACHE"] + "/*.bin"):
    os.unlink(f)
''', 0o755)

# ------------------------------------------------------------------------------------------------ faux dépôt et worktrees
os.makedirs(DEPOT)
g("init", "-q", "-b", "main")
ecrire(os.path.join(DEPOT, ".gitignore"), "__pycache__/\n*.db\n")
ecrire(os.path.join(DEPOT, "a.txt"), "un\n")
g("add", ".gitignore", "a.txt")
g("commit", "-q", "-m", "départ")


def worktree(nom, extra_commit=False, base="main", ou=WT):
    chemin = os.path.join(ou, nom)
    g("worktree", "add", "-q", chemin, "-b", "essai/" + nom, base)
    if extra_commit:
        ecrire(os.path.join(chemin, nom + ".txt"), nom)
        g("add", nom + ".txt", cwd=chemin)
        g("commit", "-q", "-m", nom, cwd=chemin)
    return chemin


# branches fusionnées : on les crée, on y fait un commit, puis main avance par-dessus (fusion rapide)
fusionnees = {}
for nom in ("vieux-fusionne", "pycache-seul", "recent-fusionne", "sale", "utilise-cwd", "fichier-ouvert", "ignore-db", "verrouille"):
    c = worktree(nom, extra_commit=True)
    fusionnees[nom] = g("rev-parse", "HEAD", cwd=c)
    g("merge", "-q", "--ff-only" if nom == "vieux-fusionne" else "--no-ff", "-m", "fusion " + nom, "essai/" + nom)
non_fusionne = worktree("non-fusionne", extra_commit=True)
ailleurs = worktree("ailleurs-fusionne", ou=os.path.join(TMP, "ailleurs"))
ecrire(os.path.join(WT, "pycache-seul", "__pycache__", "x.cpython.pyc"), "b")
ecrire(os.path.join(WT, "sale", "nouveau.txt"), "non suivi")
ecrire(os.path.join(WT, "ignore-db", "donnees.db"), "précieux")
g("worktree", "lock", os.path.join(WT, "verrouille"))
os.makedirs(os.path.join(WT, "pas-un-worktree"))
for n in os.listdir(WT):
    vieillir(os.path.join(WT, n))
vieillir(ailleurs)
vieillir(os.path.join(WT, "recent-fusionne", "a.txt"), time.time() - 3600)   # un fichier touché il y a une heure
os.utime(os.path.join(WT, "recent-fusionne", "a.txt"), (time.time() - 3600,) * 2)
TAILLE_VIEUX = sum(os.lstat(os.path.join(b, n)).st_blocks * 512 for b, ds, fs in os.walk(os.path.join(WT, "vieux-fusionne")) for n in ds + fs)

# ------------------------------------------------------------------------------------------------ faux /proc
def processus(pid, comm, cmdline=b"", cwd=None, fds=()):
    d = os.path.join(PROC, str(pid))
    os.makedirs(os.path.join(d, "fd"))
    ecrire(os.path.join(d, "comm"), comm + "\n")
    with open(os.path.join(d, "cmdline"), "wb") as f:
        f.write(cmdline)
    os.symlink(cwd or "/", os.path.join(d, "cwd"))
    os.symlink("/", os.path.join(d, "root"))
    for i, cible in enumerate(fds):
        os.symlink(cible, os.path.join(d, "fd", str(i + 3)))


processus(1, "systemd")
processus(2966, "unattended-upgr", b"/usr/bin/python3\0/usr/share/unattended-upgrades/unattended-upgrade-shutdown\0--wait-for-signal\0")
processus(4000, "bash", cwd=os.path.join(WT, "utilise-cwd"))
processus(4001, "python3", fds=(os.path.join(WT, "fichier-ouvert", "a.txt") + " (deleted)", "pipe:[123]", "/dev/null"))
ecrire(os.path.join(PROC, "self-pas-un-pid", "x"), "")

# ------------------------------------------------------------------------------------------------ faux caches et journal
PIP = os.path.join(HOME, ".cache", "pip")
ecrire(os.path.join(PIP, "http-v2", "a", "vieux1"), "x" * 5000, quand=VIEUX)
ecrire(os.path.join(PIP, "http-v2", "b", "vieux2"), "x" * 5000, quand=VIEUX)
ecrire(os.path.join(PIP, "http-v2", "a", "recent"), "x" * 5000)
ecrire(os.path.join(TMP, "hors-cache", "cible"), "à garder", quand=VIEUX)
os.symlink(os.path.join(TMP, "hors-cache", "cible"), os.path.join(PIP, "lien-dehors"))
os.utime(os.path.join(PIP, "lien-dehors"), (VIEUX, VIEUX), follow_symlinks=False)

PW = os.path.join(HOME, ".cache", "ms-playwright")
for n in ("chromium-1000", "chromium-1001", "webkit-5", "webkit-6", "firefox-1", "chromium_headless_shell-7", "chromium_headless_shell-8"):
    ecrire(os.path.join(PW, n, "bin", "navigateur"), "x" * 8000)
    vieillir(os.path.join(PW, n))
ecrire(os.path.join(PW, "chromium_headless_shell-7", "bin", "recent"), "r")   # ancienne version mais un fichier récent
PAQUET = os.path.join(TMP, "projet", "playwright-core")
ecrire(os.path.join(PAQUET, "browsers.json"), json.dumps({"browsers": [{"name": "webkit", "revision": "5"}]}))
ecrire(os.path.join(PW, ".links", "aaa"), PAQUET)
ecrire(os.path.join(PW, ".links", "bbb"), os.path.join(TMP, "projet-disparu"))

ecrire(os.path.join(JOURNAL, "machine", "system@0001-0002.journal"), "j" * 20000, quand=VIEUX)
ecrire(os.path.join(JOURNAL, "machine", "system.journal"), "j" * 20000)
ecrire(os.path.join(APT, "archives", "paquet.deb"), "d" * 30000)
ecrire(os.path.join(APT, "pkgcache.bin"), "b" * 10000)
os.makedirs(os.path.join(APT, "archives", "partial"))

# ================================================================================================ essais
# usage
code, out = lancer()
verifier("sans argument : code 2", code == 2, out)
code, out = lancer("--simuler", "--appliquer")
verifier("deux modes : code 2", code == 2, out)
code, out = lancer("--appliquer", "--passage", "x")
verifier("--passage sans --retour : code 2", code == 2, out)

# interdits (fonction pure)
spec = importlib.util.spec_from_file_location("menage", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
for p in ("/home/parent/.cache/pip", "/srv/media/films", "/srv/media-stack/scripts", "/srv/media-stack-copie", "/etc/apt",
          "/root/.outil/travaux/0000/tmp", "/root/projets/x", "/root/.cachette/pip", "/var/lib/autre-service/sauvegardes/x", "/mnt/disque", "/opt/autre-service/venv", "/root/Téléchargements/a",
          "/var/lib/docker/volumes/v", "/var/lib/containerd/x", "/", "/root", "/var/lib/autre-service", "/srv"):
    verifier("interdit : %s" % p, m.interdit(p))
for p in ("/root/.cache/pip/http", "/root/.cache/ms-playwright/chromium-1", "/var/cache/apt", "/var/log/journal"):
    verifier("permis : %s" % p, not m.interdit(p))
lien_interdit = os.path.join(TMP, "vers-etc")
os.symlink("/etc", lien_interdit)
verifier("interdit à travers un lien (chemin réel)", m.interdit(os.path.join(lien_interdit, "x")))
verifier("octets docker", m.octets_docker("1.5GB") == 1500000000 and m.octets_docker("0B") == 0 and m.octets_docker("512kB") == 512000)
verifier("unattended-upgrade-shutdown ne bloque pas apt", "unattended-upgr" not in m.comms() and "systemd" in m.comms())

# --simuler : rien ne bouge
etat_avant = sorted(os.listdir(WT))
code, out = lancer("--simuler")
verifier("simuler : code 0", code == 0, out)
verifier("simuler : vieux-fusionne listé", "retirait worktree vieux-fusionne" in out, out)
verifier("simuler : pycache-seul listé", "retirait worktree pycache-seul" in out, out)
verifier("simuler : rien de retiré", sorted(os.listdir(WT)) == etat_avant and os.path.exists(os.path.join(PIP, "http-v2", "a", "vieux1")))
verifier("simuler : aucun état écrit", not os.path.exists(ETAT), os.listdir(ETAT) if os.path.exists(ETAT) else "")
verifier("simuler : docker seulement interrogé", open(APPELS).read().strip() == "docker system df --format {{json .}}", open(APPELS).read())
verifier("simuler : gain docker estimé", "récupérable au plus 1,5 Go" in out, out)
verifier("simuler : total estimé", "Total estimé" in out, out)
os.unlink(APPELS)

# --appliquer
code, out = lancer("--appliquer")
print(out)
verifier("appliquer : code 0", code == 0, out)
restants = set(os.listdir(WT))
verifier("retirés : vieux-fusionne et pycache-seul", not {"vieux-fusionne", "pycache-seul"} & restants, restants)
for n, raison in (("recent-fusionne", "moins de 48 h"), ("sale", "pas propre"), ("utilise-cwd", "utilisé par le processus 4000"),
                  ("fichier-ouvert", "utilisé par le processus 4001"), ("ignore-db", "donnees.db"), ("verrouille", "verrouillé"),
                  ("non-fusionne", "non fusionnée")):
    verifier("gardé : %s (%s)" % (n, raison), n in restants and raison in [l for l in out.splitlines() if " %s " % n in l + " "][0], out)
verifier("hors du dossier : jamais vu", os.path.isdir(ailleurs) and "ailleurs-fusionne" not in out)
verifier("dossier non enregistré : intact", "pas-un-worktree" in restants)
branches = g("branch", "--format=%(refname:short)").split()
verifier("branches -d", "essai/vieux-fusionne" not in branches and "essai/pycache-seul" not in branches and "essai/sale" in branches, branches)
d = json.load(open(os.path.join(ETAT, "derniers.json")))
verifier("derniers.json : retirés", sorted(d["retires"]) == ["pycache-seul", "vieux-fusionne"], d.get("retires"))
verifier("derniers.json : une ligne par élément", all("octets" in e and "action" in e for e in d["elements"]) and len(d["elements"]) > 10)
verifier("derniers.json : docker 1,5 Go", d["par_type"].get("docker") == 1500000000, d["par_type"])
verifier("derniers.json : worktree mesuré", d["par_type"].get("worktree", 0) >= TAILLE_VIEUX > 0, (d["par_type"], TAILLE_VIEUX))
verifier("derniers.json : sans erreur", d["erreurs"] == [], d["erreurs"])
r = [json.loads(l) for l in open(os.path.join(ETAT, "retraits.jsonl"))]
verifier("retraits notés avec le commit", {x["branche"]: x["commit"] for x in r} == {
    "essai/vieux-fusionne": fusionnees["vieux-fusionne"], "essai/pycache-seul": fusionnees["pycache-seul"]}, r)
verifier("ligne de journal avec taille", any(l.startswith("retiré   worktree vieux-fusionne") and "libérés" in l for l in out.splitlines()), out)
# caches
verifier("pip : vieux effacés", not os.path.exists(os.path.join(PIP, "http-v2", "a", "vieux1")) and not os.path.exists(os.path.join(PIP, "http-v2", "b")))
verifier("pip : récent gardé", os.path.exists(os.path.join(PIP, "http-v2", "a", "recent")))
verifier("pip : lien vers l'extérieur laissé, cible intacte", os.path.lexists(os.path.join(PIP, "lien-dehors")) and os.path.exists(os.path.join(TMP, "hors-cache", "cible")))
pw = set(os.listdir(PW))
verifier("playwright : ancienne version effacée", "chromium-1000" not in pw, pw)
verifier("playwright : dernières gardées", {"chromium-1001", "webkit-6", "firefox-1", "chromium_headless_shell-8"} <= pw, pw)
verifier("playwright : version demandée par .links gardée", "webkit-5" in pw, pw)
verifier("playwright : version avec un fichier récent gardée", "chromium_headless_shell-7" in pw, pw)
verifier("apt : apt-get clean", not os.path.exists(os.path.join(APT, "archives", "paquet.deb")) and "apt-get clean" in open(APPELS).read())
verifier("journal : vacuum 7 jours", "journalctl --directory=%s --vacuum-time=7d" % JOURNAL in open(APPELS).read()
         and os.path.exists(os.path.join(JOURNAL, "machine", "system.journal")))
appels_docker = [l for l in open(APPELS).read().splitlines() if l.startswith("docker")]
verifier("docker : seule la commande prévue", appels_docker == ["docker builder prune --filter until=168h -f"], appels_docker)

# --retour
code, out = lancer("--retour", "--simuler")
verifier("retour simulé : rien recréé", code == 0 and "recréerait" in out and not os.path.exists(os.path.join(WT, "vieux-fusionne")), out)
code, out = lancer("--retour")
verifier("retour : code 0", code == 0, out)
verifier("retour : worktrees recréés", os.path.isfile(os.path.join(WT, "vieux-fusionne", "vieux-fusionne.txt"))
         and os.path.isdir(os.path.join(WT, "pycache-seul")), out)
verifier("retour : branche sur le commit noté", g("rev-parse", "essai/vieux-fusionne") == fusionnees["vieux-fusionne"])
verifier("retour : irréversible annoncé", "Irréversible" in out and "caches" in out, out)
code, out = lancer("--retour")
verifier("retour rejoué : déjà là", code == 0 and out.count("déjà là") == 2, out)

# apt bloqué par dpkg
processus(5000, "dpkg")
code, out = lancer("--simuler")
verifier("dpkg en cours : apt gardé", "garde    cache apt : apt ou dpkg en cours (dpkg)" in out, out)

# échec d'une commande : code 1, les autres étapes continuent
ecrire(os.path.join(BIN, "journalctl"), "#!/bin/sh\necho 'Failed to vacuum' >&2\nexit 1\n", 0o755)
shutil.rmtree(os.path.join(PROC, "5000"))
code, out = lancer("--appliquer")
verifier("échec journalctl : code 1 et docker lancé quand même", code == 1 and "ÉCHEC    journal persistant" in out
         and "cache de construction Docker (plus de 7 jours)" in out, out)
verifier("échec noté dans derniers.json", json.load(open(os.path.join(ETAT, "derniers.json")))["erreurs"] != [])

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
