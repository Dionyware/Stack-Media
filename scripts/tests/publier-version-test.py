#!/usr/bin/env python3
"""publier-version-test.py : essais HORS LIGNE de scripts/publier-version.sh. Faux dépôt en ligne (dépôt nu), fausse API GitHub sur 127.0.0.1,
clés jetables. Ni GitHub, ni la vraie copie publique, ni la vraie clé.
usage : python3 -I scripts/tests/publier-version-test.py    (code 0 = vert)"""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading

PILE = os.environ.get("MEDIA_STACK_RACINE") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = PILE + "/scripts/publier-version.sh"
W = tempfile.mkdtemp(prefix="publier-version.", dir="/tmp")
N, KO, RELEASES, POSTS = [0], [], {}, []
PANNE = [False]


def verifier(nom, ok, detail=""):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else " : " + str(detail)[-400:]))
    if not ok:
        KO.append(nom)


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def rendre(self, code, d):
        b = json.dumps(d).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        t = self.path.rsplit("/", 1)[1]
        self.rendre(200, RELEASES[t]) if t in RELEASES else self.rendre(404, {})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        POSTS.append(d)
        if PANNE[0]:
            return self.rendre(500, {})
        RELEASES[d["tag_name"]] = dict(d, html_url="http://essai/" + d["tag_name"])
        self.rendre(201, RELEASES[d["tag_name"]])


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
threading.Thread(target=srv.serve_forever, daemon=True).start()
D, O = W + "/copie", W + "/origine.git"


def sh(c, **k):
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + c], capture_output=True, text=True, timeout=60, **k)


def git(*a):
    return subprocess.run(["git", "-C", D, "-c", "user.name=essai", "-c", "user.email=essai@exemple.invalid", *a], capture_output=True, text=True, check=True).stdout.strip()


def lancer(*a, cle="cle", **e):
    env = dict(os.environ, PUBLIER_ESSAI_DEST=D, PUBLIER_ESSAI_ORIGINE=O, PUBLIER_ESSAI_CLE=W + "/" + cle, PUBLIER_ESSAI_API="http://127.0.0.1:%d" % srv.server_port, **e)
    r = subprocess.run(["bash", SCRIPT, *a], capture_output=True, text=True, timeout=60, env=env)
    return r.returncode, r.stdout + r.stderr


def en_ligne():
    return subprocess.run(["git", "ls-remote", "--tags", "--refs", O], capture_output=True, text=True).stdout


JOURNAL = "# Journal\n\n## 1.0.1 (à venir)\n- plus tard\n\n## 1.0.0 (31/12/2026)\n\n- nouveauté A\n\n### Détail\n- B\n\n## 0.9.0 (01/12/2026)\n- vieux\n"
try:
    r = sh("""cd %s; ssh-keygen -q -t ed25519 -N '' -C '' -f cle; ssh-keygen -q -t ed25519 -N '' -C '' -f pirate
git init -q --bare -b main origine.git; git init -q -b main copie; mkdir -p copie/installation/serveur
cp %s/installation/serveur/etiquettes.sh %s/installation/serveur/etiquettes-publication.sh copie/installation/serveur/
echo "publication-kit namespaces=\\"git\\" $(cat cle.pub)" > copie/installation/serveur/signataires-autorises""" % (W, PILE, PILE))
    verifier("mise en place", r.returncode == 0, r.stderr)
    open(D + "/CHANGELOG.md", "w", encoding="utf-8").write(JOURNAL)
    git("add", "-A"); git("commit", "-qm", "publication"); git("push", "-q", O, "HEAD:main")
    c, s = lancer("1.0.0", "--simuler")
    verifier("sans étiquette kit-v : refus", c == 1 and "kit-v" in s, s)
    sh('. %s/installation/serveur/etiquettes.sh; . %s/installation/serveur/etiquettes-publication.sh; ep_creer %s kit-v2026.12.31 %s/cle essai' % (PILE, PILE, D, W))
    c, s = lancer("1.0.0", "--simuler")
    verifier("kit-v pas encore en ligne : refus", c == 1 and "n'est pas en ligne" in s, s)
    git("push", "-q", O, "refs/tags/kit-v2026.12.31")

    c, s = lancer("1.0.0", "--simuler")
    verifier("simulation : code 0, notes affichées", c == 0 and "nouveauté A" in s and "- B" in s and "kit-v2026.12.31" in s, s)
    verifier("simulation : seule la section demandée", "vieux" not in s and "plus tard" not in s, s)
    verifier("simulation : rien créé", "refs/tags/v1" not in en_ligne() and not POSTS and "v1.0.0" not in git("tag", "-l"))
    for a in (("1.0", "--simuler"), ("v1.0.0", "--simuler"), ("1.0.0",), ("1.0.0", "--forcer")):
        verifier("arguments refusés %s" % (a,), lancer(*a)[0] == 2)
    c, s = lancer("1.0.1", "--appliquer")
    verifier("section sans date : refus", c == 1 and "pas de section" in s and not POSTS, s)
    c, s = lancer("2.0.0", "--appliquer")
    verifier("version absente du journal : refus", c == 1 and not POSTS, s)
    c, s = lancer("1.0.0", "--appliquer", cle="pirate")
    verifier("autre clé : refus, rien en ligne", c == 1 and "refs/tags/v1" not in en_ligne(), s)

    PANNE[0] = True
    c, s = lancer("1.0.0", "--appliquer")
    verifier("Release en panne : dit, étiquette en ligne", c == 1 and "relancer" in s and "refs/tags/v1.0.0" in en_ligne(), s)
    PANNE[0] = False; avant = en_ligne()
    c, s = lancer("1.0.0", "--appliquer")
    verifier("reprise : Release créée, étiquette inchangée", c == 0 and "v1.0.0" in RELEASES and en_ligne() == avant, s)
    d = RELEASES.get("v1.0.0", {})
    verifier("Release : nom et notes", d.get("name") == "v1.0.0" and "nouveauté A" in d.get("body", "") and d.get("draft") is False and d.get("prerelease") is False, d)
    verifier("étiquette sur le même commit que kit-v", git("rev-parse", "v1.0.0^{commit}") == git("rev-parse", "kit-v2026.12.31^{commit}"))
    n = len(POSTS); c, s = lancer("1.0.0", "--appliquer")
    verifier("relance : rien de plus", c == 0 and len(POSTS) == n and en_ligne() == avant, s)
    r = sh('. %s/installation/serveur/etiquettes.sh; etq_derniere %s' % (PILE, O))
    verifier("les maisons suivent toujours kit-v", r.stdout.strip() == "kit-v2026.12.31", r.stdout)

    open(D + "/x", "w").write("x"); git("add", "-A"); git("commit", "-qm", "suivante")
    c, s = lancer("1.0.0", "--appliquer")
    verifier("copie locale différente de la tête en ligne : refus", c == 1 and "tête en ligne" in s, s)
    git("push", "-q", O, "HEAD:main")
    sh('. %s/installation/serveur/etiquettes.sh; . %s/installation/serveur/etiquettes-publication.sh; ep_creer %s kit-v2027.01.01 %s/cle essai' % (PILE, PILE, D, W)); git("push", "-q", O, "refs/tags/kit-v2027.01.01")
    c, s = lancer("1.0.0", "--appliquer")
    verifier("version déjà prise sur un autre commit : jamais déplacée", c == 1 and "jamais déplacée" in s and en_ligne().count("refs/tags/v1.0.0") == 1, s)
    texte = open(SCRIPT, encoding="utf-8").read()
    verifier("aucun envoi forcé, jeton jamais en argument", "--force" not in texte and "push -f" not in texte and "curl" not in texte)
finally:
    srv.shutdown(); shutil.rmtree(W, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (N[0], len(KO)))
sys.exit(1 if KO else 0)
