#!/usr/bin/env python3
"""Essai HORS LIGNE de scripts/media-lingarr-relais-installer.sh (relais-installeur-20261229) : pose, report, retour automatique et --retour
de la copie installée du relais de traduction. Tout se passe dans un dossier temporaire : fausse copie installée, fausse source, faux
dossier de sauvegarde, faux journal, faux verrou, faux systemctl (il note ses appels et « redémarre » un faux relais) et faux relais
(petit serveur HTTP sur 127.0.0.1, port libre, qui ne sert que la route d'état). Le vrai service, la vraie copie installée, le vrai
journal et le vrai relais (11435) ne sont ni lus ni touchés ; aucune traduction n'est demandée, le modèle n'est jamais appelé.
Le faux relais obéit à des marques posées dans le fichier « installé » au moment du redémarrage :
  CASSE_SERVICE = le service tombe ; CASSE_ETAT = actif mais route d'état muette ; CASSE_PRET = pas de ligne « prêt » au journal ;
  CASSE_APRES = démarre bien puis tombe une demi-seconde plus tard.
usage : python3 -I media-lingarr-relais-installer-test.py"""
import fcntl, hashlib, http.server, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTIL = os.path.join(SCRIPTS, "media-lingarr-relais-installer.sh")
T = os.path.realpath(tempfile.mkdtemp(prefix="relais-installeur-essai-"))
LIB, DEPOT, SAUV, ETAT = T + "/lib", T + "/depot", T + "/sauv", T + "/etat"
POSE, SOURCE = LIB + "/media-lingarr-relais.py", DEPOT + "/media-lingarr-relais.py"
JOURNAL, VERROU, APPELS, UNITE = T + "/relais.log", T + "/verrou", T + "/appels.txt", T + "/unite.service"
SERVICE = "media-lingarr-relais.service"
V1 = "# relais d'avant (v1)\nprint('v1')\n"
V2 = "# relais neuf (v2)\nprint('v2')\n"
# « maintenant » de l'outil : aujourd'hui 11:00, heure locale (hors fenêtre de nuit)
L = time.localtime()
ONZE = int(time.mktime((L.tm_year, L.tm_mon, L.tm_mday, 11, 0, 0, 0, 0, -1)))
ko = n = 0


def verif(nom, ok, detail=""):
    global ko, n
    n += 1
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  %s" % (str(detail)[-900:],)))


def ecrire(p, texte, mode=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(texte)
    if mode is not None:
        os.chmod(p, mode)


def lire(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def quand(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


class Relais(http.server.BaseHTTPRequestHandler):
    """Faux relais : GET /etat seulement, muet (503) si le faux service n'est pas actif ou si etat/muet existe."""
    demandes = []

    def do_GET(self):
        Relais.demandes.append(("GET", self.path))
        actif = os.path.exists(ETAT + "/actif") and lire(ETAT + "/actif").strip() == "active"
        if self.path != "/etat" or not actif or os.path.exists(ETAT + "/muet"):
            self.send_response(503)
            self.end_headers()
            return
        corps = lire(ETAT + "/reponse.json").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):   # une demande de traduction serait une faute de l'outil : notée, refusée
        Relais.demandes.append(("POST", self.path))
        self.send_response(500)
        self.end_headers()

    def log_message(self, *a):
        pass


SERVEUR = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Relais)
PORT = SERVEUR.server_address[1]
threading.Thread(target=SERVEUR.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/etat" % PORT

FAUX_SYSTEMCTL = T + "/systemctl"
ecrire(FAUX_SYSTEMCTL, """#!/bin/sh
E='%(etat)s'
case "$1" in
  is-active) cat "$E/actif"; [ "$(cat "$E/actif")" = active ] && exit 0; exit 3 ;;
  list-units) cat "$E/unites.txt"; exit 0 ;;
  list-timers) cat "$E/minuteries.txt"; exit 0 ;;
esac
echo "systemctl $*" >> '%(appels)s'
if [ "$1" = restart ] && [ "$2" = %(service)s ]; then
  sha256sum '%(pose)s' | cut -d' ' -f1 > "$E/en-service"
  rm -f "$E/muet"
  if grep -q CASSE_SERVICE '%(pose)s'; then echo failed > "$E/actif"; exit 0; fi
  echo active > "$E/actif"
  if grep -q CASSE_ETAT '%(pose)s'; then : > "$E/muet"; fi
  if ! grep -q CASSE_PRET '%(pose)s'; then echo "$(date '+%%Y-%%m-%%d %%H:%%M:%%S') prêt : faux relais" >> '%(journal)s'; fi
  if grep -q CASSE_APRES '%(pose)s'; then (sleep 0.5; echo failed > "$E/actif") >/dev/null 2>&1 & fi
  exit 0
fi
exit 0
""" % {"etat": ETAT, "appels": APPELS, "service": SERVICE, "pose": POSE, "journal": JOURNAL}, 0o755)


def remise(installe=V1, source=V2, droits=0o640):
    """État de départ : relais v1 en service et sain, source v2, aucune traduction, journal calme, pas de sauvegarde."""
    for d in (LIB, DEPOT, SAUV, ETAT):
        shutil.rmtree(d, ignore_errors=True)
    for f in (JOURNAL, VERROU, APPELS, UNITE):
        if os.path.exists(f):
            os.unlink(f)
    ecrire(POSE, installe, droits)
    ecrire(SOURCE, source, 0o775)
    ecrire(ETAT + "/actif", "active\n")
    ecrire(ETAT + "/unites.txt", "media-st-traduire-bilan.service loaded inactive dead Bilan\nmedia-st-traduire-jour.service loaded inactive dead Jour\n"
                                 "media-st-traduire.service loaded inactive dead Nuit\n")
    ecrire(ETAT + "/minuteries.txt", "%s CET 1h 5min - - media-st-traduire-jour.timer media-st-traduire-jour.service\n" % time.strftime("%a %Y-%m-%d %H:%M:%S", time.localtime(ONZE + 3900)))
    ecrire(ETAT + "/reponse.json", json.dumps({"pret": True, "raison": "", "modele": "faux", "charge": False}))
    ecrire(JOURNAL, "%s prêt : faux relais\n%s ok : /v1/chat/completions 21.0 s\n" % (quand(ONZE - 7200), quand(ONZE - 2400)))
    ecrire(VERROU, "")
    Relais.demandes.clear()


def lancer(*args, **env):
    e = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "RELAIS_INSTALLER_SOURCE": SOURCE, "RELAIS_INSTALLER_POSE": POSE, "RELAIS_INSTALLER_SAUV": SAUV,
         "RELAIS_INSTALLER_JOURNAL": JOURNAL, "RELAIS_INSTALLER_VERROU": VERROU, "RELAIS_INSTALLER_ETAT_URL": URL, "RELAIS_INSTALLER_UNITE": UNITE,
         "RELAIS_INSTALLER_SYSTEMCTL": FAUX_SYSTEMCTL, "RELAIS_INSTALLER_ESSAI": "", "RELAIS_INSTALLER_EPOCH": str(ONZE),
         "RELAIS_INSTALLER_ATTENTE_S": "1", "RELAIS_INSTALLER_PAS_S": "0.1", "RELAIS_INSTALLER_STABLE_S": "0"}
    e.update(env)
    e = {k: v for k, v in e.items() if v is not None}
    return subprocess.run(["/bin/bash", OUTIL] + list(args), capture_output=True, text=True, env=e, timeout=90)


def appels(vider=True):
    try:
        a = lire(APPELS).splitlines()
    except OSError:
        a = []
    if vider and os.path.exists(APPELS):
        os.unlink(APPELS)
    return a


def photo():
    """Tout ce que l'outil pourrait écrire : contenu, droits et date de chaque fichier (hors notes du faux systemctl)."""
    r = {}
    for d in (LIB, DEPOT, SAUV, ETAT):
        for rac, ds, fs in os.walk(d):
            for x in ds + fs:
                p = os.path.join(rac, x)
                s = os.stat(p)
                r[p] = (s.st_mode, s.st_mtime_ns, sha(p) if os.path.isfile(p) else "")
    for p in (JOURNAL, VERROU):
        s = os.stat(p)
        r[p] = (s.st_mode, s.st_mtime_ns, sha(p))
    return r


def dossiers(prefixe):
    return sorted(os.path.join(SAUV, d) for d in os.listdir(SAUV) if d.startswith(prefixe)) if os.path.isdir(SAUV) else []


def rien_touche(avant, r, code, gardes=()):
    return r.returncode == code and photo() == avant and not appels() and dossiers("") == list(gardes)


RESTART = "systemctl restart " + SERVICE

try:
    src = open(OUTIL, "rb").read()
    txt = src.decode("utf-8")
    print("1. forme du script")
    verif("fins de ligne LF, set -euo pipefail, exécutable", b"\r" not in src and "\nset -euo pipefail\n" in txt and os.access(OUTIL, os.X_OK))
    verif("bash -n", subprocess.run(["/bin/bash", "-n", OUTIL], capture_output=True).returncode == 0)
    garde = lire(os.path.join(SCRIPTS, "garde", "auto-reparation.py"))
    m = re.search(r'"media-lingarr-relais\.service": \("([^"]+)", "([^"]+)"\)', garde)
    verif("mêmes chemins que la garde d'écart de copie (COPIES de garde/auto-reparation.py) : copie installée et source du dépôt",
          bool(m) and "NOM=media-lingarr-relais.py" in txt and m.group(1) == "/usr/local/lib/media-lingarr-relais/media-lingarr-relais.py"
          and "POSE=${RELAIS_INSTALLER_POSE:-/usr/local/lib/media-lingarr-relais/$NOM}" in txt and m.group(2) == "scripts/media-lingarr-relais.py"
          and "SOURCE=${RELAIS_INSTALLER_SOURCE:-/srv/media-stack/scripts/$NOM}" in txt, m and m.groups())
    verif("même critère que la garde : comparaison octet à octet (cmp), jamais la date", "open(pose, \"rb\").read() != open(" in garde
          and 'cmp -s "$SOURCE" "$POSE"' in txt)
    verif("défauts de la maison : dossier de sauvegarde, service, journal, verrou, seuils 5 min et 01:00-07:30, code 75",
          all(x in txt for x in ("SAUV=${RELAIS_INSTALLER_SAUV:-/var/lib/autre-service/sauvegardes/media-lingarr-relais}", "SERVICE=${RELAIS_INSTALLER_SERVICE:-media-lingarr-relais.service}",
                                 "JOURNAL=${RELAIS_INSTALLER_JOURNAL:-/var/lib/media-lingarr-relais/relais.log}", "VERROU=${RELAIS_INSTALLER_VERROU:-/run/media-nuit-gpu.lock}",
                                 "CALME_MIN=${RELAIS_INSTALLER_CALME_MIN:-5}", "NUIT_DEBUT=${RELAIS_INSTALLER_NUIT_DEBUT:-0100}", "NUIT_FIN=${RELAIS_INSTALLER_NUIT_FIN:-0730}", "exit 75")))
    code = "\n".join(l for l in txt.splitlines() if not l.lstrip().startswith("#") and not l.lstrip().startswith("echo "))
    verif("une seule commande d'action sur systemd : restart du service du relais ; ni daemon-reload, ni enable, ni stop, ni autre unité",
          re.findall(r'"\$SYSTEMCTL" (\S+)', code).count("restart") == 1 and set(re.findall(r'"\$SYSTEMCTL" (\S+)', code)) == {"is-active", "list-units", "list-timers", "restart"}
          and '"$SYSTEMCTL" restart "$SERVICE"' in code)
    verif("aucune demande au modèle : le seul appel réseau est un GET de la route d'état", code.count('"$CURL"') == 1 and "-X" not in code and "--data" not in code
          and "/etat" in txt and "chat" not in code and "11434" not in code)
    if shutil.which("shellcheck"):
        r = subprocess.run(["shellcheck", "-S", "warning", OUTIL], capture_output=True, text=True)
        verif("shellcheck (niveau avertissement) : rien", r.returncode == 0, r.stdout)
    else:
        print("note  shellcheck absent de la machine : contrôle non fait")

    print("2. usage : sans argument ou argument inconnu, rien n'est fait")
    remise()
    avant = photo()
    for args in ((), ("--help",), ("--installer",), ("--appliquer", "--bidule"), ("--appliquer", "/tmp/dossier"), ("--appliquer", "--retour"),
                 ("--retour", "--calme", "x"), ("--simuler", "--retour", "a", "b"), ("", )):
        r = lancer(*args)
        verif("%s : ligne d'usage, code 2, rien lu ni écrit ni appelé" % (" ".join(args) or "(sans argument)" if args != ("",) else "(argument vide)",),
              rien_touche(avant, r, 2) and r.stderr.startswith("usage : ") and r.stdout == "" and not Relais.demandes, (r.returncode, r.stdout, r.stderr))

    print("3. simulation : n'écrit rien, dit ce qui serait fait")
    remise()
    avant = photo()
    r = lancer("--simuler")
    verif("--simuler : code 0, rien écrit (contenus, droits, dates), aucun dossier de sauvegarde, aucun redémarrage, pas de __pycache__",
          rien_touche(avant, r, 0) and not os.path.exists(DEPOT + "/__pycache__"), (r.returncode, r.stdout, r.stderr))
    verif("--simuler : empreintes de la copie en service et de la source affichées, écart dit", sha(POSE) in r.stdout and sha(SOURCE) in r.stdout
          and "DIFFÈRE de la source" in r.stdout and "compilation : bonne" in r.stdout, r.stdout)
    verif("--simuler : les six contrôles du moment sont bons et dits", r.stdout.count("\n  ok      ") == 6 and "REPORT" not in r.stdout, r.stdout)
    verif("--simuler : plan exact (copie datée, fichier temporaire, droits et propriétaire de l'ancienne, renommage, restart, contrôle, retour automatique)",
          all(x in r.stdout for x in ("SIMULATION : rien n'est écrit", SAUV + "/avant-<date-heure>/", LIB + "/.media-lingarr-relais.py.pose-<pid>",
                                      "chown %d:%d, chmod 640" % (os.getuid(), os.getgid()), "renommage en " + POSE, FAUX_SYSTEMCTL + " restart " + SERVICE,
                                      "GET " + URL, "retour automatique", "--appliquer")), r.stdout)
    verif("--simuler : le relais n'a reçu que des GET /etat", Relais.demandes and set(Relais.demandes) == {("GET", "/etat")}, Relais.demandes)
    ecrire(UNITE, "[Service]\nEnvironment=LINGARR_RELAIS_ECOUTE=127.0.0.1:%d\nEnvironment=LINGARR_RELAIS_MODELE=faux\n" % PORT)
    r = lancer("--simuler", RELAIS_INSTALLER_ETAT_URL=None)
    verif("sans adresse imposée : la route d'état est celle de l'unité installée (LINGARR_RELAIS_ECOUTE)", r.returncode == 0 and "GET " + URL in r.stdout
          and "route d'état %s : aucune demande en cours" % URL in r.stdout, r.stdout)
    os.unlink(UNITE)

    print("4. report (code 75) : traduction en cours ou récente, chacun des critères ; rien n'est touché")

    def report(nom, motif, preparer, args=("--appliquer",), **env):
        remise()
        tenu = preparer()
        avant, gardes = photo(), dossiers("")
        r = lancer(*args, **env)
        verif("%s : code 75, motif dit, rien touché, aucun redémarrage" % nom, rien_touche(avant, r, 75, gardes) and "REPORT (code 75)" in r.stderr and motif in r.stderr
              and sha(POSE) == hashlib.sha256(V1.encode()).hexdigest(), (r.returncode, r.stdout, r.stderr))
        r = lancer("--simuler", *(args if args[0] == "--retour" else args[1:]), **env)
        verif("%s : la simulation dit qu'elle reporterait, puis le plan « au moment sûr », code 0, rien touché" % nom, rien_touche(avant, r, 0, gardes)
              and "REPORTERAIT (code 75)" in r.stdout and motif in r.stdout and "Au moment sûr, l'outil ferait" in r.stdout and "Lancé maintenant, l'outil ferait" not in r.stdout,
              (r.returncode, r.stdout, r.stderr))
        if hasattr(tenu, "close"):
            tenu.close()

    def unite(etat):
        def f():
            ecrire(ETAT + "/unites.txt", "media-st-traduire-jour.service loaded %s Jour\nmedia-st-traduire.service loaded inactive dead Nuit\n" % etat)
        return f

    def verrou_tenu():
        h = open(VERROU)
        fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return h

    report("unité de traduction active", "media-st-traduire-jour.service (active)", unite("active running"))
    report("unité de traduction en activation (attente du verrou)", "media-st-traduire-jour.service (activating)", unite("activating start"))
    report("verrou commun de nuit tenu", "verrou commun de nuit tenu", verrou_tenu)
    report("route d'état : une traduction est en cours", "une traduction est en cours",
           lambda: ecrire(ETAT + "/reponse.json", json.dumps({"pret": False, "raison": "une traduction est en cours", "modele": "faux", "charge": True})))
    report("route d'état muette alors que le service est actif (doute)", "route d'état muette", lambda: ecrire(ETAT + "/muet", ""))
    report("dernière ligne du journal vieille de 2 min", "dernière ligne du journal du relais il y a 2 min",
           lambda: ecrire(JOURNAL, "%s ok : /v1/chat/completions 15.0 s\n" % quand(ONZE - 120)))
    report("passage de traduction prévu dans 6 min", "passage de traduction prévu",
           lambda: ecrire(ETAT + "/minuteries.txt", "%s CET 6min - - media-st-traduire-jour.timer media-st-traduire-jour.service\n" % time.strftime("%a %Y-%m-%d %H:%M:%S", time.localtime(ONZE + 360))))
    report("fenêtre de nuit (03:00)", "fenêtre de nuit 01:00-07:30", lambda: None, RELAIS_INSTALLER_EPOCH=str(ONZE - 8 * 3600),
           )
    report("fenêtre de nuit (07:29, contrôle du matin)", "fenêtre de nuit 01:00-07:30", lambda: None, RELAIS_INSTALLER_EPOCH=str(ONZE - 3 * 3600 - 31 * 60))
    def retour_occupe():
        unite("active running")()
        ecrire(SAUV + "/avant-20261229-100000/media-lingarr-relais.py", "# plus vieux\n")

    report("--retour pendant une traduction", "media-st-traduire-jour.service (active)", retour_occupe, args=("--retour",))

    print("5. ce qui n'est PAS un report")
    remise()
    avant = photo()
    for nom, env, args in (("07:30 : la fenêtre de nuit est finie", {"RELAIS_INSTALLER_EPOCH": str(ONZE - 3 * 3600 - 30 * 60)}, ()),
                           ("00:59 : avant la fenêtre de nuit", {"RELAIS_INSTALLER_EPOCH": str(ONZE - 10 * 3600 - 60)}, ()),
                           ("03:00 avec --de-nuit", {"RELAIS_INSTALLER_EPOCH": str(ONZE - 8 * 3600)}, ("--de-nuit",))):
        ecrire(JOURNAL, "%s ok : vieux\n" % quand(ONZE - 86400))
        avant = photo()
        r = lancer("--simuler", *args, **env)
        verif(nom + " : la simulation déroule le plan", rien_touche(avant, r, 0) and "REPORTERAIT" not in r.stdout and "Lancé maintenant, l'outil ferait" in r.stdout, r.stdout)
    remise()
    ecrire(JOURNAL, "%s ok : /v1/chat/completions 15.0 s\n%s prêt : faux relais\n" % (quand(ONZE - 1800), quand(ONZE - 30)))
    r = lancer("--simuler")
    verif("une ligne « prêt » récente (redémarrage) n'est pas une traduction : pas de report", r.returncode == 0 and "REPORTERAIT" not in r.stdout, r.stdout)
    ecrire(JOURNAL, "%s ok : /v1/chat/completions 15.0 s\n" % quand(ONZE - 180))
    r1, r2, r3 = lancer("--simuler"), lancer("--simuler", "--calme", "2"), lancer("--simuler", RELAIS_INSTALLER_CALME_MIN="2")
    verif("seuil réglable : ligne de 3 min reportée à 5 min (défaut), acceptée à 2 min (--calme 2 ou variable)",
          "REPORTERAIT" in r1.stdout and "REPORTERAIT" not in r2.stdout and "REPORTERAIT" not in r3.stdout, r2.stdout)
    ecrire(ETAT + "/reponse.json", json.dumps({"pret": False, "raison": "un modèle de la station est en mémoire", "modele": "faux", "charge": False}))
    r = lancer("--simuler", "--calme", "1")
    verif("relais « pas prêt » parce que la station travaille : ce n'est pas une traduction, pas de report", "REPORTERAIT" not in r.stdout and "Lancé maintenant, l'outil ferait" in r.stdout, r.stdout)
    remise()
    ecrire(ETAT + "/actif", "failed\n")
    r = lancer("--simuler")
    verif("relais arrêté et muet : noté, pas de report (aucune traduction possible)", r.returncode == 0 and "REPORTERAIT" not in r.stdout and "n'est pas actif" in r.stdout, r.stdout)
    remise()
    unite("active running")()
    avant = photo()
    r = lancer("--simuler", "--forcer")
    verif("--forcer : les motifs sont dits puis ignorés (simulation)", rien_touche(avant, r, 0) and "--forcer : 1 motif(s) de report ignoré(s)" in r.stdout
          and "Lancé maintenant, l'outil ferait" in r.stdout, r.stdout)

    print("6. source refusée : rien n'est touché")
    remise(source="def casse(:\n")
    avant = photo()
    for mode in ("--appliquer", "--simuler"):
        r = lancer(mode)
        verif("%s, source qui ne compile pas : code 1, rien touché, pas de __pycache__" % mode, rien_touche(avant, r, 1) and "la source ne compile pas" in r.stderr
              and not os.path.exists(DEPOT + "/__pycache__"), (r.returncode, r.stdout, r.stderr))
    remise()
    ecrire(T + "/essai-rouge.py", "import os, sys\nprint('ÉCHEC', os.environ.get('LINGARR_RELAIS_FICHIER'))\nsys.exit(1)\n")
    ecrire(T + "/essai-vert.py", "import os, sys\nprint('37 vérifications vertes, 0 rouge sur', os.environ['LINGARR_RELAIS_FICHIER'], 'sans __pycache__' if sys.dont_write_bytecode else '')\n")
    avant = photo()
    r = lancer("--appliquer", RELAIS_INSTALLER_ESSAI=T + "/essai-rouge.py")
    verif("essai hors ligne du relais rouge sur la source : code 1, rien touché", rien_touche(avant, r, 1) and "l'essai hors ligne du relais échoue" in r.stderr
          and SOURCE in r.stderr, (r.returncode, r.stdout, r.stderr))
    r = lancer("--simuler", RELAIS_INSTALLER_ESSAI=T + "/essai-vert.py")
    verif("essai hors ligne vert : lancé sur la source à poser, sans écrire de __pycache__ (python -B), dernière ligne recopiée", r.returncode == 0 and "essai hors ligne essai-vert.py : 37 vérifications vertes, 0 rouge sur " + SOURCE + " sans __pycache__" in r.stdout, r.stdout)
    remise()
    os.unlink(SOURCE)
    r = lancer("--appliquer")
    verif("source absente : code 1", r.returncode == 1 and "source absente" in r.stderr and not appels() and not dossiers(""), r.stderr)
    remise()
    os.unlink(POSE)
    r = lancer("--appliquer")
    verif("relais pas installé (copie absente) : code 1, rien créé", r.returncode == 1 and "n'est pas installé" in r.stderr and not os.path.exists(POSE) and not appels(), r.stderr)

    print("7. application nominale")
    remise()
    h1, h2 = sha(POSE), sha(SOURCE)
    r = lancer("--appliquer")
    a = appels()
    av = dossiers("avant-")
    verif("--appliquer : code 0, « POSÉ ET CONTRÔLÉ », copie installée = source", r.returncode == 0 and "POSÉ ET CONTRÔLÉ" in r.stdout and sha(POSE) == h2, (r.returncode, r.stdout, r.stderr))
    verif("un seul appel d'action : restart du service du relais, fait APRÈS la pose (le relais relancé est le neuf)", a == [RESTART] and lire(ETAT + "/en-service").strip() == h2, a)
    s = os.stat(POSE)
    verif("mêmes droits et propriétaire que l'ancienne copie (640, pas ceux de la source en 775) ; aucun fichier temporaire laissé",
          (s.st_mode & 0o7777) == 0o640 and (s.st_uid, s.st_gid) == (os.getuid(), os.getgid()) and os.listdir(LIB) == ["media-lingarr-relais.py"], (oct(s.st_mode), os.listdir(LIB)))
    verif("copie datée avant-<date-heure>/ : la copie d'avant, son empreinte, un fichier d'état",
          len(av) == 1 and re.fullmatch(r"avant-\d{8}-\d{6}", os.path.basename(av[0])) and sorted(os.listdir(av[0])) == ["EMPREINTE.sha256", "ETAT.txt", "media-lingarr-relais.py"]
          and sha(av[0] + "/media-lingarr-relais.py") == h1 and lire(av[0] + "/EMPREINTE.sha256").split()[0] == h1 and (os.stat(av[0]).st_mode & 0o777) == 0o750, av)
    e = lire(av[0] + "/ETAT.txt") if av else ""
    verif("fichier d'état : opération, empreintes d'avant et de la source, commande de retour, résultat", all(x in e for x in ("opération : pose de la source (--appliquer)", h1, h2, SOURCE,
          "--retour " + (av[0] if av else "?"), "résultat : fait et contrôlé")), e)
    verif("contrôle dit : cinq lignes « ok », commande de retour donnée", r.stdout.count("\n  ok     ") >= 5 and "ÉCHEC" not in r.stdout + r.stderr
          and "Retour arrière : " in r.stdout and "--retour " + av[0] in r.stdout, r.stdout)
    verif("le relais n'a reçu que des GET /etat", set(Relais.demandes) == {("GET", "/etat")}, Relais.demandes)

    print("8. déjà à jour : rien n'est fait")
    avant = photo()
    for mode in ("--appliquer", "--simuler"):
        r = lancer(mode)
        verif("%s une seconde fois : « Déjà à jour », code 0, rien écrit, aucun redémarrage, pas de nouvelle copie datée" % mode,
              r.returncode == 0 and "Déjà à jour" in r.stdout and photo() == avant and not appels() and dossiers("") == av, (r.returncode, r.stdout, r.stderr))
    unite("active running")()
    r = lancer("--appliquer")
    verif("déjà à jour pendant une traduction : toujours code 0 (rien à faire, donc rien à reporter)", r.returncode == 0 and "Déjà à jour" in r.stdout and not appels(), r.stdout + r.stderr)

    print("9. --retour")
    remise()
    r = lancer("--retour")
    verif("--retour sans aucune copie datée : code 1, rien touché", r.returncode == 1 and "aucune copie" in r.stderr and not appels() and sha(POSE) == h1, r.stderr)
    lancer("--appliquer")
    appels()
    av = dossiers("avant-")
    avant = photo()
    r = lancer("--simuler", "--retour")
    verif("--simuler --retour : plan du retour vers la dernière copie datée, rien écrit", rien_touche(avant, r, 0, av + dossiers("retour-"))
          and "Copie à remettre : " + av[0] in r.stdout and "conforme à EMPREINTE.sha256" in r.stdout and SAUV + "/retour-<date-heure>/" in r.stdout, r.stdout + r.stderr)
    r = lancer("--retour")
    a = appels()
    rt = dossiers("retour-")
    verif("--retour : la dernière copie datée est remise (v1), un seul restart, contrôle bon, code 0", r.returncode == 0 and "RETOUR FAIT" in r.stdout and sha(POSE) == h1
          and a == [RESTART] and lire(ETAT + "/en-service").strip() == h1 and (os.stat(POSE).st_mode & 0o7777) == 0o640, (r.returncode, r.stdout, r.stderr, a))
    verif("--retour : la copie retirée (v2) est gardée dans retour-<date-heure>/, avec empreinte et état ; l'écart avec le dépôt est annoncé",
          len(rt) == 1 and sha(rt[0] + "/media-lingarr-relais.py") == h2 and lire(rt[0] + "/EMPREINTE.sha256").split()[0] == h2
          and "résultat : fait et contrôlé" in lire(rt[0] + "/ETAT.txt") and "copie installée différente du dépôt" in r.stdout, (rt, r.stdout))
    avant = photo()
    r = lancer("--retour")
    verif("--retour une seconde fois : « Déjà en place », code 0, rien fait", r.returncode == 0 and "Déjà en place" in r.stdout and photo() == avant and not appels(), r.stdout + r.stderr)
    time.sleep(1.1)   # un dossier de copie par seconde : deux passages dans la même seconde sont refusés
    r = lancer("--retour", rt[0])
    a = appels()
    verif("--retour DOSSIER : la copie du dossier donné est remise (ici v2), un seul restart", r.returncode == 0 and sha(POSE) == h2 and a == [RESTART]
          and len(dossiers("retour-")) == 2, (r.returncode, r.stdout, r.stderr))
    ecrire(av[0] + "/media-lingarr-relais.py", "# copie abîmée\n")
    avant = photo()
    r = lancer("--retour", av[0])
    verif("--retour vers une copie qui n'a plus l'empreinte notée : code 1, rien touché", r.returncode == 1 and "n'a plus l'empreinte" in r.stderr and photo() == avant and not appels(), r.stderr)
    r = lancer("--retour", T + "/nulle-part")
    verif("--retour vers un dossier sans copie : code 1", r.returncode == 1 and "absent" in r.stderr and photo() == avant and not appels(), r.stderr)

    print("10. contrôle raté : retour automatique effectif")
    for marque, quoi, env in (("CASSE_SERVICE", "le service ne redémarre pas", {}), ("CASSE_ETAT", "la route d'état ne répond pas", {}),
                              ("CASSE_PRET", "pas de ligne « prêt » au journal", {}),
                              ("CASSE_APRES", "le relais tombe juste après son démarrage", {"RELAIS_INSTALLER_STABLE_S": "1.2", "RELAIS_INSTALLER_ATTENTE_S": "3"})):
        remise(source="# relais neuf fautif : %s\nprint('v2')\n" % marque)
        r = lancer("--appliquer", **env)
        a = appels()
        av = dossiers("avant-")
        e = lire(av[0] + "/ETAT.txt") if av else ""
        verif("%s : code 3, la copie d'avant est remise à l'identique (contenu, droits), deux restarts, le relais d'avant tourne" % quoi,
              r.returncode == 3 and sha(POSE) == h1 and (os.stat(POSE).st_mode & 0o7777) == 0o640 and a == [RESTART, RESTART] and lire(ETAT + "/en-service").strip() == h1
              and lire(ETAT + "/actif").strip() == "active" and os.listdir(LIB) == ["media-lingarr-relais.py"], (r.returncode, r.stdout, r.stderr, a))
        verif("%s : dit clairement (contrôle en échec, RETOUR AUTOMATIQUE, copie d'avant remise), trace dans ETAT.txt" % quoi,
              "ÉCHEC du contrôle" in r.stderr and "RETOUR AUTOMATIQUE" in r.stderr and "La copie d'avant est remise" in r.stderr and "POSÉ ET CONTRÔLÉ" not in r.stdout
              and "  ÉCHEC " in r.stdout and "résultat : contrôle RATÉ" in e and "retour automatique : réussi" in e, (r.stdout, r.stderr, e))
    remise(installe="# relais d'avant déjà malade CASSE_ETAT\nprint('v1')\n", source="# relais neuf fautif : CASSE_SERVICE\nprint('v2')\n")
    ecrire(ETAT + "/actif", "failed\n")   # malade avant la pose : muet et inactif, donc pas de report
    h0 = sha(POSE)
    r = lancer("--appliquer")
    a = appels()
    av = dossiers("avant-")
    verif("copie neuve fautive ET copie d'avant qui ne passe pas le contrôle : code 4, « ÉCHEC GRAVE », la copie d'avant est quand même remise",
          r.returncode == 4 and "ÉCHEC GRAVE" in r.stderr and sha(POSE) == h0 and a == [RESTART, RESTART] and "retour automatique : RATÉ" in lire(av[0] + "/ETAT.txt"),
          (r.returncode, r.stdout, r.stderr))
    remise(source="# relais neuf fautif : CASSE_PRET\nprint('v2')\n")
    e = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "RELAIS_INSTALLER_SOURCE": SOURCE, "RELAIS_INSTALLER_POSE": POSE, "RELAIS_INSTALLER_SAUV": SAUV,
         "RELAIS_INSTALLER_JOURNAL": JOURNAL, "RELAIS_INSTALLER_VERROU": VERROU, "RELAIS_INSTALLER_ETAT_URL": URL, "RELAIS_INSTALLER_UNITE": UNITE,
         "RELAIS_INSTALLER_SYSTEMCTL": FAUX_SYSTEMCTL, "RELAIS_INSTALLER_ESSAI": "", "RELAIS_INSTALLER_EPOCH": str(ONZE),
         "RELAIS_INSTALLER_ATTENTE_S": "60", "RELAIS_INSTALLER_PAS_S": "0.1", "RELAIS_INSTALLER_STABLE_S": "0"}
    p = subprocess.Popen(["/bin/bash", OUTIL, "--appliquer"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e)
    fin = time.time() + 20
    while time.time() < fin and RESTART not in appels(vider=False):
        time.sleep(0.05)
    time.sleep(0.3)
    p.send_signal(signal.SIGTERM)
    try:
        so, se = p.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill()
        so, se = p.communicate()
    a = appels()
    verif("outil interrompu (SIGTERM) pendant le contrôle : la copie d'avant est remise et contrôlée, code 3", p.returncode == 3 and "INTERRUPTION pendant la pose" in se
          and sha(POSE) == h1 and a == [RESTART, RESTART] and os.listdir(LIB) == ["media-lingarr-relais.py"], (p.returncode, so, se, a))

    print("11. deux passages à la fois")
    remise()
    h = os.open(LIB, os.O_RDONLY)
    fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
    r = lancer("--appliquer")
    os.close(h)
    verif("un autre passage de l'outil tient le dossier : code 1, rien posé, aucun redémarrage", r.returncode == 1 and "un autre passage" in r.stderr and sha(POSE) == h1
          and not appels() and not dossiers(""), (r.returncode, r.stdout, r.stderr))
    verif("à aucun moment le faux relais n'a reçu autre chose que GET /etat", set(Relais.demandes) <= {("GET", "/etat")}, set(Relais.demandes))
finally:
    SERVEUR.shutdown()
    shutil.rmtree(T, ignore_errors=True)

print("\n%d vérifications, %d en échec" % (n, ko))
sys.exit(1 if ko else 0)
