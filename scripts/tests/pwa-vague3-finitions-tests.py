#!/usr/bin/env python3
"""Vague 3, lot 12 (26/12) : finitions de l'audit A. Essai HORS LIGNE, sans requête ni donnée réelle.
  - notifs.phrase : adresse nue ou coupée retirée (constat 12) ;
  - constat 16 : épisodes écrits « S1 · É2 » dans les textes affichés, et chaque analyse de texte lit les DEUX écritures
    (vus.js, options.js, design.js, gouts.py, intelligence.py, une.py) ;
  - lien « voir le détail » du Bilan à 44 px ; sw.js : une nouvelle version d'un script remplace l'ancienne.
audits-20261227 (lot pwa-affichage) : titre d'origine sur la fiche ; barre du bas sans « order » ; télécommande « Box : … », « Vol − / Vol + » ;
  contraste des titres des paysages (calcul sur image blanche) ; deux caches d'images dans sw.js ; « S1 · É2 » dans le Bilan et /w/reprendre ;
  GET à effet de bord refusés depuis un autre site (tvlg.py, vlc.py ; faux appelant, rien n'est joint).
Usage : python3 -I pwa-vague3-finitions-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0
sys.path.insert(0, APP)
sys.dont_write_bytecode = True


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


import notifs
ph = lambda p: notifs.phrase({"phrase": p, "titre": ""})
verifier("adresse nue retirée", ph("Release prête https://github.com/x/y/releases/tag/v1 à installer.") in ("Release prête à installer.", "Version prête à installer."))   # lexique : « release » dit « version »
verifier("adresse entre parenthèses retirée, ponctuation gardée", ph("Voir (https://a.b/c) maintenant.") == "Voir maintenant.")
verifier("adresse coupée en fin de phrase retirée", ph("Release T5a (ht") in ("Release T5a", "Version T5a") and ph("ok (https://x") == "Ok")
verifier("épisode dit « S1 · É2 »", ph("Nouvel épisode S01E02 prêt") == "Nouvel épisode S1 · É2 prêt")

# ---------------------------------------------------------------- constat 16 : analyses
FORMES = ("S01E02", "S1 · É2")
src = {n: lire(n) for n in ("vus.js", "options.js", "design.js", "gouts.py", "intelligence.py", "une.py", "portail.py", "biblio.py", "assistant.py", "options.py")}
m = re.search(r"const m=/(S\(\\d\+\)\(\?:E\| · É\)\(\\d\+\))/\.exec\(o\.sous", src["vus.js"])
verifier("vus.js : appui long sur Reprendre, les deux écritures", m is not None)
m2 = re.search(r"const m=/(S\(\\d\+\)\(\?:E\| · É\)\(\\d\+\))/\.exec\(o\.sous", src["options.js"])
verifier("options.js : identifiant d'une tuile, les deux écritures", m2 is not None)
verifier("design.js : retrait des lignes d'essai, les deux écritures", "(\\s*S\\d+(?:E| · É)\\d+)?/g" in src["design.js"])
if shutil.which("node") and m:
    q = subprocess.run(["node", "-e", "const r=/%s/;console.log(JSON.stringify(%s.map(s=>{const x=r.exec(s);return x?[+x[1],+x[2]]:null})))" % (m.group(1), json.dumps(FORMES + ("Prochain : S02E05", "Saison 3")))],
                       capture_output=True, text=True)
    verifier("expression de vus.js et options.js (node)", q.stdout.strip() == "[[1,2],[1,2],[2,5],null]", q.stdout + q.stderr)
g = re.search(r'ep = re\.search\(r"([^"]+)", ev\.get\("texte"', src["gouts.py"])
verifier("gouts.py : résumé des sorties, les deux écritures", g and all(re.search(g.group(1), "Nouvel épisode %s (lundi)" % f) for f in FORMES), g and g.group(1))
i = re.search(r'm = re\.match\(r"([^"]+)", str\(su\["episode"\]\)\)', src["intelligence.py"])
verifier("intelligence.py : suite prête, les deux écritures", i and [re.match(i.group(1), f).groups() for f in FORMES] == [("1", "2"), ("1", "2")], i and i.group(1))
import une
verifier("une.py : Reprendre, les deux écritures", [une._se(x) for x in FORMES + ("Prochain : S02E05", "", None)] == [(1, 2), (1, 2), (2, 5), (None, None), (None, None)])

# ---------------------------------------------------------------- constat 16 : textes affichés
verifier("Sorties (portail) : « S1 · É2 », plage « à É5 »", '"S%d · É%d" % (s0, e0) + (" à É%d" % eps_[-1][1]' in src["portail.py"])
verifier("gouts, biblio, assistant, options : « S1 · É2 »", "Nouvel épisode S%d · É%d" in src["gouts.py"] and '"dernier": "S%d · É%d"' in src["biblio.py"]
         and '" (S%d · É%d)"' in src["assistant.py"] and 'quoi = "S%d · É%d"' in src["options.py"])
verifier("noms de fichiers et clés inchangés (mobile.py)", 'nom = "%s - S%02dE%02d - %s"' in lire("mobile.py") and 'code = "S%02dE%02d"' in lire("mobile.py"))

# ---------------------------------------------------------------- page et service worker
p, sw = lire("page.html"), lire("sw.js")
verifier("Bilan : lien « voir le détail » à 44 px", ".sante a{color:inherit;min-height:44px;display:inline-flex;align-items:center" in p)
verifier("sw.js : la constante CACHE est la seule source du nom", len(re.findall(r"^const CACHE = \"demandes-v\d+\"", sw, re.M)) == 1)
verifier("sw.js : anciennes versions d'un script retirées après la nouvelle", "async function retirerAnciennes(c, u)" in sw and "then(() => retirerAnciennes(c, u))" in sw
         and "x.pathname === u.pathname && x.search !== u.search" in sw)
if shutil.which("node"):
    for n in ("vus.js", "options.js", "design.js", "sw.js"):
        q = subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True, text=True)
        verifier("syntaxe de " + n, q.returncode == 0, q.stderr[-200:])

# ---------------------------------------------------------------- audits-20261227 (lot pwa-affichage)
import tempfile, types
p = lire("page.html")
verifier("fiche : titre d'origine sous le titre, masqué pour le profil Enfants", 'class="f-orig"' in p and "(String(f.titre_orig||\"\").trim())" in p
         and "body.enfants .f-orig{display:none}" in p)
mo, mn = re.search(r"^const norm=.*$", p, re.M), re.search(r'\$\{\((O=>profil!=="enfants".*?)\)\(String\(f\.titre_orig\|\|""\)\.trim\(\)\)\}', p)
if shutil.which("node") and mo and mn:
    CAS = [("parent", "Le Voyage de Chihiro", "千と千尋の神隠し", True), ("parent", "Dune", "Dune", False), ("parent", "L'Été", "l ete", False),
           ("parent", "Aquaman", "", False), ("enfants", "Le Voyage de Chihiro", "千と千尋の神隠し", False), ("parent", "Les Évadés", "The Shawshank Redemption", True)]
    js = "const esc=s=>String(s);%s\nconst R=%s.map(([profil,t,o])=>{const f={titre:t};return (%s)(o.trim())!==\"\"});console.log(JSON.stringify(R))" % (
        mo.group(0), json.dumps([c[:3] for c in CAS]), mn.group(1))
    q = subprocess.run(["node", "-e", js], capture_output=True, text=True)
    verifier("fiche : titre d'origine montré seulement s'il diffère (node)", q.stdout.strip() == json.dumps([c[3] for c in CAS]).replace(" ", ""), q.stdout + q.stderr[-300:])
else:
    verifier("fiche : expression du titre d'origine trouvée", bool(mo and mn))
# audits-20261227 (reprise après contre-vérification) : sur téléphone, affiche.js range la fiche avec « order » ; sans règle, .f-orig (order 0)
#   passait au-dessus du titre et coupait « #f-titre+.meta » (la ligne année · durée remontait aussi sans tagline)
verifier("fiche (téléphone) : titre d'origine rangé après le titre, ligne année · durée gardée", "@media(max-width:899px){#f-corps .fiche-in .f-orig{order:1}#f-corps .fiche-in .f-orig+.meta{order:2}}" in p
         and "#f-corps #f-titre{order:1" in lire("affiche.js"))
PW = os.environ.get("ESSAI_PLAYWRIGHT", "")      # python d'un venv avec Playwright (facultatif : rendu réel à 390 px, rien n'est joint)
if PW and os.path.exists(PW):
    af, vi = lire("affiche.js"), lire("vitrine.js")
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", p.split("<body", 1)[0], re.S)).replace('body{visibility:hidden}', '')
    css += af.split("css.textContent=`", 1)[1].split("`;", 1)[0] + vi.split('<style id="vitrine-style">', 1)[1].split("</style>`", 1)[0]

    def fiche(tag):
        return ('<div id="f-corps"><div class="fiche-haut" id="f-haut" style="height:120px"></div><div class="fiche-in"><img alt="" style="height:60px">'
                '<div><h3 id="f-titre">Le Voyage de Chihiro</h3><div class="f-orig">千と千尋の神隠し</div>%s<div class="meta">2001 · 2 h 05</div>'
                '<div class="meta">Animation</div></div></div><div class="fiche-act">Actions</div></div>' % ('<div class="tagline">Accroche</div>' if tag else ""))
    rep = tempfile.mkdtemp(prefix="fiche-essai-")
    for tag in (True, False):
        with open(os.path.join(rep, "f%d.html" % tag), "w", encoding="utf-8") as fh:
            fh.write("<!doctype html><html><head><meta charset=utf-8><style>%s</style></head><body>%s</body></html>" % (css, fiche(tag)))
    js = ("import json,sys\nfrom playwright.sync_api import sync_playwright\nR={}\nwith sync_playwright() as p:\n b=p.chromium.launch(args=['--no-sandbox']);g=b.new_page(viewport={'width':390,'height':844})\n"
          " for t in (1,0):\n  g.goto('file://%s/f%%d.html'%%t);R[t]=g.evaluate(\"['#f-titre','.f-orig','.f-orig~.meta'].map(s=>Math.round(document.querySelector(s).getBoundingClientRect().y))\")\n"
          " b.close()\nprint(json.dumps(R))\n" % rep)
    q = subprocess.run([PW, "-c", js], capture_output=True, text=True, timeout=120)
    try:
        R = json.loads(q.stdout.strip().splitlines()[-1])
    except Exception:
        R = None
    verifier("fiche (rendu 390 px) : titre, puis titre d'origine, puis année · durée, avec et sans tagline", R is not None and all(v[0] < v[1] < v[2] for v in R.values()), (R, q.stderr[-300:]))
    shutil.rmtree(rep, ignore_errors=True)
else:
    print("  (rendu de la fiche à 390 px sauté : ESSAI_PLAYWRIGHT absent)")

d = lire("design.js")
nav = re.search(r'<nav class="vues"[^>]*>(.*?)</nav>', p, re.S).group(1)
verifier("barre du bas : aucun « order » sur nav.vues (ordre affiché = ordre du document)", not re.search(r"nav\.vues[^{]*\{[^}]*\border:\d", d), re.findall(r"nav\.vues[^{]*\{[^}]*\border:\d[^}]*\}", d)[:2])
verifier("barre du bas : Accueil, Sorties (calendrier), Ma liste dans le document, comme navigation.js", re.findall(r'data-v="(accueil|calendrier|ma-liste)"', nav) == ["accueil", "calendrier", "ma-liste"]
         and "[acc,med,cal,liste,bp].forEach(x=>{if(x)nav.appendChild(x)})" in lire("navigation.js"))

r = lire("remote.js")
verifier("télécommande : « Box : connectée / injoignable », plus de « télé connectée »", '"Box : connectée"' in r and '"Box : injoignable"' in r and "télé connectée" not in r)
verifier("télécommande : « Vol − » et « Vol + »", 'aria-label="Volume moins">${ic("volume-1")} Vol −</button>' in r and 'aria-label="Volume plus">${ic("volume-2")} Vol +</button>' in r)

a = lire("accueil.js")
g = re.search(r"\.pay \.ac-i::after\{[^}]*height:(\d+)%;background:linear-gradient\(to bottom,transparent,rgba\(0,0,0,\.(\d+)\) (\d+)%,rgba\(0,0,0,\.(\d+)\)\)", a)
verifier("paysages : voile 64 % et ombre du titre", g is not None and "text-shadow:0 1px 2px rgba(0,0,0,.6)" in re.search(r"\.ac-it\{[^}]*\}", a).group(0), g and g.group(0))
if g:
    def lum(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    TXT = .2126 * lum(0xF2) + .7152 * lum(0xEE) + .0722 * lum(0xE6)
    h, a1, s1, a2 = int(g.group(1)) / 100, float("." + g.group(2)), int(g.group(3)) / 100, float("." + g.group(4))   # « .9 » vaut 0,9 (pas 0,09)
    pire = 99
    for w in (240, 300):                       # largeurs des cartes (téléphone, ordinateur), image entièrement blanche (pire cas)
        H = w * 9 / 16
        for bas in (10, 18):                   # titre seul, ou au-dessus de la barre de progression
            haut = bas + 17                     # haut de la ligne de 14 px
            t = 1 - haut / (H * h)              # position dans le voile (0 en haut, 1 en bas)
            al = a1 * t / s1 if t <= s1 else a1 + (a2 - a1) * (t - s1) / (1 - s1)
            fond = 255 * (1 - al)
            pire = min(pire, (TXT + .05) / (lum(fond) + .05))
    verifier("paysages : contraste du titre ≥ 4,5 sur image blanche (haut de la ligne, calcul)", pire >= 4.5, round(pire, 2))

sw = lire("sw.js")
verifier("sw.js : images tierces dans leur propre cache, plafond propre", 'IMG_T = "demandes-img-tiers-v1", MAX_TIERS = 200' in sw and "caches.open(IMG_T)" in sw
         and "elaguer(IMG_T, MAX_TIERS)" in sw and "elaguer(IMG, MAX_IMG)" in sw and "n !== CACHE && n !== IMG && n !== IMG_T" in sw)
verifier("sw.js : les tierces rangées avant la séparation quittent le cache local", "new URL(x.url).origin !== location.origin" in sw)
verifier("sw.js : version du cache relevée, scripts relevés dans la page", re.search(r'^const CACHE = "demandes-v(\d+)"', sw, re.M) and int(re.search(r'^const CACHE = "demandes-v(\d+)"', sw, re.M).group(1)) >= 86
         and all(int((re.search(r'src="/%s\.js\?v=(\d+)"' % n, p) or [0, 0])[1]) >= v for n, v in (("remote", 6), ("design", 34), ("accueil", 5))))   # audits-20261227 : « au moins », une autre vague peut relever ces versions

po, re_ = lire("portail.py"), lire("retro.py")
verifier("/w/reprendre : « S1 · É2 » (station et repli Kodi), plus de S01E02 à l'écran", 'ep, reste = "S%d · É%d"' in po and '"sous": "S%d · É%d · reste %s"' in po
         and '"sous": "Prochain : S%d · É%d"' in po and '"S%02dE%02d' not in po.split("def reprendre", 1)[1].split("\ndef duree_txt", 1)[0])
verifier("Bilan, plus longue soirée : « Série (S1 · É2) »", '"%s (S%d · É%d)" % (e.get("serie")' in re_ and '"%s S%02dE%02d"' not in re_)
verifier("une.py lit encore « Prochain : S1 · É2 »", une._se("Prochain : S2 · É5") == (2, 5) and une._se("S1 · É2 · reste 7 min") == (1, 2))


class FauxGet:
    def __init__(self, chemin, origine):
        self.path, self._o, self.sortie = chemin, origine, []

    def exiger_web(self):
        return True

    def origine_ok(self):
        return self._o

    def envoyer(self, code, corps, *a, **k):
        self.sortie.append((code, corps))


os.environ["TVLG_DIR"] = tempfile.mkdtemp(prefix="tvlg-essai-")
import tvlg
appels = []
tvlg.rafraichir = lambda *a, **k: appels.append("frais") or {"etat": "allumee"}
h = FauxGet("/w/tv/lg?frais=1", False)
verifier("GET /w/tv/lg?frais=1 depuis un autre site : 403, aucune demande déposée", tvlg.route(h, "GET", "/w/tv/lg") and h.sortie[0][0] == 403 and not appels
         and not os.listdir(os.environ["TVLG_DIR"]), (h.sortie, appels))
h = FauxGet("/w/tv/lg?frais=1", True)
verifier("GET /w/tv/lg?frais=1 de la page : rafraîchi", tvlg.route(h, "GET", "/w/tv/lg") and h.sortie[0][0] == 200 and appels == ["frais"], (h.sortie, appels))
h = FauxGet("/w/tv/lg", False)
verifier("GET /w/tv/lg sans rafraîchissement : lecture seule, servie", tvlg.route(h, "GET", "/w/tv/lg") and h.sortie[0][0] == 200 and appels == ["frais"], h.sortie)
shutil.rmtree(os.environ["TVLG_DIR"], ignore_errors=True)

sys.modules.setdefault("mobile", types.SimpleNamespace(Refus=type("Refus", (Exception,), {}), entier=lambda v: int(v or 0)))
import vlc
vus_ = []
vlc.verifier = lambda h, g, i: vus_.append((g, i)) or {"ok": True}
h = FauxGet("/w/mobile/verifier?type=movie&id=3", False)
verifier("GET /w/mobile/verifier depuis un autre site : 403, aucun essai de lecture", vlc.route(h, "GET", "/w/mobile/verifier", {"type": "movie", "id": "3"}) and h.sortie[0][0] == 403 and not vus_, h.sortie)
h = FauxGet("/w/mobile/verifier?type=movie&id=3", True)
verifier("GET /w/mobile/verifier de la page : vérifié", vlc.route(h, "GET", "/w/mobile/verifier", {"type": "movie", "id": "3"}) and h.sortie[0][0] == 200 and vus_ == [("movie", 3)], (h.sortie, vus_))
if shutil.which("node"):
    for n in ("remote.js", "accueil.js"):
        q = subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True, text=True)
        verifier("syntaxe de " + n, q.returncode == 0, q.stderr[-200:])
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
