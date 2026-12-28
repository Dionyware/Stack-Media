#!/usr/bin/env python3
"""idees-20261226 (correctif 2) : suivre une demande.
Depuis le 25/12 (lot « barre du bas »), « En cours » n'est plus sur l'accueil : la vue « Demandes » est sous « Plus », avec un rappel en BAS
de l'accueil (5 476 px sur 5 663 à 390 px le 26/12). Mais l'aide, le guide, la fiche de série et le message du serveur après « Demander »
renvoyaient encore à « Accueil › En cours » / « Suivi dans « En cours » », et le guide parlait d'un « bouton TV de la barre du bas ».
Après : renvois vers « Plus › Demandes » ; le rappel monte juste sous « Reprendre » tant qu'une demande est à suivre (en route, pas encore
trouvée, souci), sinon il reste en dernier ; ses textes ne sont réécrits que s'ils changent.
Essai HORS LIGNE (lecture des fichiers et petits calculs en node si présent) ; l'essai navigateur est pwa-idees-20261226-essai.py.
Usage : python3 -I pwa-idees-suivi-20261226-tests.py [DOSSIER_APP]"""
import os, re, shutil, subprocess, sys, tempfile

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else "  -> %r" % (detail,)))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def chaines(src):
    """textes entre guillemets ou accents graves (ce qui peut s'afficher), sans les commentaires de fin de ligne."""
    return re.findall(r'"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`', src)


# 1. plus aucun texte affiché ne renvoie à l'ancienne section « En cours » de l'accueil (options.js : hors périmètre, voir le rapport)
perimes = re.compile(r"Accueil › En cours|dans « En cours »|retrouves dans « En cours »|TV de la barre du bas")
for n in ("design.js", "design_suite.js", "guide.js", "serie.js", "demandes.js", "navigation.js", "portail.py"):
    trouves = [c[:90] for c in chaines(lire(n)) if perimes.search(c)]
    verifier("%s : aucun texte affiché vers « Accueil › En cours » ni le « bouton TV de la barre du bas »" % n, not trouves, trouves)
verifier("message après « Demander » : suivi dans Plus › Demandes", "Suivi dans Plus › Demandes." in lire("portail.py"))
verifier("guide : bouton TV « en haut, à côté de la loupe »", "bouton TV en haut, à côté de la loupe" in lire("guide.js"))
verifier("aide « Demander un film » et « Savoir pourquoi une demande n'arrive pas » : Plus › Demandes",
         (lire("design.js") + lire("design_suite.js")).count("Plus › Demandes") >= 3, (lire("design.js") + lire("design_suite.js")).count("Plus › Demandes"))
verifier("la vue Demandes reste sous « Plus » (décision du 25/12 inchangée)", 'a.dataset.mv="demandes"' in lire("navigation.js") and "vD.insertBefore(se" in lire("navigation.js"))

# 2. rappel : résumé « haut », place dynamique, écritures seulement si changement
dj, nj, vj = lire("demandes.js"), lire("navigation.js"), lire("vitrine.js")
verifier("demandes.js : dmResume() dit s'il y a quelque chose à suivre (en route, pas trouvé, souci)", "haut:r+c+q>0" in dj)
verifier("navigation.js : textes écrits seulement s'ils changent", "const ecrire=(el,v)=>{if(el&&el.textContent!==v)el.textContent=v}" in nj and "t.textContent=" not in nj[nj.index("function rappel"):nj.index("window.dmRappel")])
verifier("navigation.js : repère data-haut posé ou retiré seulement s'il change, puis rangement demandé", "(r.dataset.haut||\"\")===v)return" in nj and "window.accueilRanger()" in nj)
verifier("vitrine.js : rang du rappel juste après « Reprendre » quand data-haut=1, et rangement appelable", "rang.get(\"s-reprendre\")+0.5" in vj and "window.accueilRanger=plus_tard" in vj)
verifier("vitrine.js : ORDRE inchangé (rappel en dernier par défaut)", vj.count('"retour-carte","s-dm-rappel"];') == 1)
verifier("profil Enfants : rappel toujours masqué (accueil.js inchangé)", "#s-dm-rappel" in lire("accueil.js"))

# 3. calcul du rang (même code que vitrine.js, exécuté par node s'il est là)
node = shutil.which("node")
if node and "const rangDe=" in vj:
    m = re.search(r"const ORDRE=\[.*?\];", vj, re.S).group(0) + "\n" + re.search(r"const rang=new Map\(.*?\);", vj).group(0) + "\n" + \
        re.search(r"function cle\(el\)\{.*?\}\n", vj).group(0) + re.search(r"const rangDe=el=>\{.*?\};", vj).group(0)
    corps = re.search(r"let r=-1;const L=enfants\.map\(.*?\}\);", vj).group(0)
    js = m + """
const E=(id,h)=>({id,classList:{contains:()=>false},dataset:h?{haut:"1"}:{}});
function ordre(enfants){""" + corps + """return [...L].sort((a,b)=>a.r-b.r||a.i-b.i).map(x=>x.el.id||"?")}
const base=["d-une","ac-envie","s-cesoir","s-reprendre","s-nouveau","inconnu-1","s-maliste","s-dm-rappel","inconnu-fin"];
console.log(JSON.stringify([ordre(base.map(i=>E(i,false))),ordre(base.map(i=>E(i,i==="s-dm-rappel"))),ordre(["s-dm-rappel","d-une","s-reprendre","s-nouveau"].map(i=>E(i,i==="s-dm-rappel")))]));"""
    d = tempfile.mkdtemp(prefix="pwa-idees-suivi-")
    try:
        p = os.path.join(d, "rang.js")
        open(p, "w", encoding="utf-8").write(js)
        out = subprocess.run([node, p], capture_output=True, text=True, timeout=30)
        import json
        a, b, c = json.loads(out.stdout or "null") or [None, None, None]
        verifier("rang : rien à suivre -> ordre inchangé, bloc inconnu après le rappel garde sa place",
                 a == ["d-une", "ac-envie", "s-cesoir", "s-reprendre", "s-nouveau", "inconnu-1", "s-maliste", "s-dm-rappel", "inconnu-fin"], (a, out.stderr[:200]))
        verifier("rang : demande à suivre -> rappel juste après « Reprendre », le reste dans le même ordre",
                 b == ["d-une", "ac-envie", "s-cesoir", "s-reprendre", "s-dm-rappel", "s-nouveau", "inconnu-1", "s-maliste", "inconnu-fin"], b)
        verifier("rang : rappel placé avant tout le monde dans la page -> remis sous « Reprendre »", c == ["d-une", "s-reprendre", "s-dm-rappel", "s-nouveau"], c)
    finally:
        shutil.rmtree(d, ignore_errors=True)
elif node:
    verifier("rang : rangDe présent dans vitrine.js", False, "absent")
else:
    print("  (node absent : calcul du rang non rejoué)")

print("pwa-idees-suivi-20261226 : %d essais bons, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
