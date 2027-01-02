#!/usr/bin/env python3
"""sauvegarde-retention-20270102 : essai hors ligne de depot_prive (scripts/sauvegarde-github.sh), faux GitHub, aucune requête.

Constat du 30/12/2026 05:10 : une panne réseau passait pour un dépôt « NON PRIVÉ », sans nouvel essai. Vérifie : privé confirmé -> 0 ;
private:false ou 404 -> 1 sans nouvel essai ; injoignable -> nouveaux essais espacés, puis 0 si GitHub revient, 2 sinon ; jeton refusé -> 3
sans nouvel essai ; le code de sortie 3 du script (rien n'envoyé) vient avec la bonne raison."""
import os, re, subprocess, sys, tempfile
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
src = open(os.path.join(PILE, "scripts", "sauvegarde-github.sh"), encoding="utf-8").read()
debut = src.index("depot_prive_une_fois() {")
fin = src.index("\n", src.index("raison_depot() {"))
fonctions = src[debut:fin]
ok = ko = 0


def v(nom, cond, info=""):
    global ok, ko
    if cond:
        ok += 1; print("ok   ", nom)
    else:
        ko += 1; print("ÉCHEC", nom, info)


T = tempfile.mkdtemp()


def jouer(reponses):
    """reponses : liste de (code_curl, corps) rendus tour à tour par le faux gh ; -> (code depot_prive, appels, sommes, stderr, raison)."""
    f = os.path.join(T, "rep"); open(f, "w").write("\n".join("%d\t%s" % r for r in reponses) + "\n")
    c = os.path.join(T, "n"); open(c, "w").write("0")
    script = r'''set -euo pipefail
API=https://x; DEPOT=a/b
gh() { local n; n=$(cat %(c)s); echo $((n+1)) > %(c)s; local l; l=$(sed -n "$((n+1))p" %(f)s); [[ -n $l ]] || l=$(tail -1 %(f)s); printf '%%s' "${l#*$'\t'}"; return "${l%%%%$'\t'*}"; }
sleep() { echo "$1" >> %(s)s; }
%(fn)s
c=0; depot_prive || c=$?; echo "CODE=$c RAISON=$(raison_depot $c)"
''' % {"c": c, "f": f, "s": os.path.join(T, "s"), "fn": fonctions}
    if os.path.exists(os.path.join(T, "s")):
        os.remove(os.path.join(T, "s"))
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=dict(os.environ, SAUV_GITHUB_ATTENTES="60 180 600"))
    m = re.search(r"CODE=(\d+) RAISON=(.*)", r.stdout)
    attentes = open(os.path.join(T, "s")).read().split() if os.path.exists(os.path.join(T, "s")) else []
    return (int(m.group(1)) if m else None), int(open(c).read()), attentes, r.stderr, (m.group(2) if m else r.stdout + r.stderr)


code, n, att, err, rai = jouer([(0, '{"private": true}')])
v("privé confirmé : 0, un seul appel, aucune attente", (code, n, att) == (0, 1, []), (code, n, att, err))
code, n, att, err, rai = jouer([(0, '{"private": false}')])
v("private:false : 1, sans nouvel essai", (code, n) == (1, 1) and "NON PRIVÉ" in rai, (code, n, rai))
code, n, att, err, rai = jouer([(22, '{"message": "Not Found"}')])
v("404 (introuvable) : 1, sans nouvel essai", (code, n) == (1, 1), (code, n))
code, n, att, err, rai = jouer([(6, ""), (7, ""), (0, '{"private": true}')])
v("injoignable deux fois puis revenu : 0 après 3 appels et 2 attentes (60, 180)", (code, n, att) == (0, 3, ["60", "180"]), (code, n, att, err))
code, n, att, err, rai = jouer([(6, "")])
v("toujours injoignable : 2 après 4 appels, attentes 60/180/600, raison « INJOIGNABLE »", (code, n, att) == (2, 4, ["60", "180", "600"]) and "INJOIGNABLE" in rai, (code, n, att, rai))
code, n, att, err, rai = jouer([(22, '{"message": "Server Error"}'), (0, '{"private": true}')])
v("erreur 5xx de GitHub : réessayée", (code, n) == (0, 2), (code, n))
code, n, att, err, rai = jouer([(22, '{"message": "Bad credentials"}')])
v("jeton refusé : 3, sans nouvel essai, raison « REFUSÉ »", (code, n, att) == (3, 1, []) and "REFUSÉ" in rai, (code, n, att, rai))
code, n, att, err, rai = jouer([(0, "<html>proxy</html>")])
v("réponse illisible : traitée comme injoignable (jamais comme privée)", code == 2, code)
v("aucun appel du script principal sans garde : les 4 appels passent par depot_prive",
  len(re.findall(r"depot_prive \|\| c=\$\?", src)) == 4 and not re.search(r"^\s*depot_prive \|\| \{", src, re.M))
print("sauvegarde-depot-prive : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
