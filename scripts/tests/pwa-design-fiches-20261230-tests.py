#!/usr/bin/env python3
"""Fiches d'un film et d'une série, style Verre (30/12/2026, demande du propriétaire). Garde-fous HORS LIGNE (aucun réseau, aucun navigateur).
1. Portée : chaque sélecteur de <style id="fiches-20261230"> commence par html[data-style="verre"] body:not(.enfants) : Classique et Enfants ne
   reçoivent rien. L'image 1280 du haut de fiche suit la même condition.
2. Cibles d'au moins 44 px, échelle de texte de la maison, laiton lisible (AA), aucun émoji, aucune ressource externe.
3. Matière et mouvement : ni flou, ni transition ; seule animation : la place réservée qui se referme.
4. Rien n'est caché ni retiré ; plusOptions() n'est pas concerné ; bannière de 260 px (≥ 1100) et lecture en haut de fiche gardées.
Usage : python3 -I pwa-design-fiches-20261230-tests.py [DOSSIER_APP]"""
import os, re, sys

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0
PORTEE = 'html[data-style="verre"] body:not(.enfants) '


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:400]))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


page = lire("page.html")
blocs = re.findall(r'<style id="fiches-20261230">(.*?)</style>', page, re.S)
verifier("un seul bloc fiches-20261230, dernière feuille avant </head>", len(blocs) == 1 and page.count('id="fiches-20261230"') == 1
         and 0 < page.find('id="verre-20261228"') < page.find('id="fiches-base-20261231"') < page.find('id="fiches-20261230"') < page.find("</head>")
         and "<style" not in page[page.find('id="fiches-20261230"'):page.find("</head>")], len(blocs))
css = blocs[0] if blocs else ""
nu = re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def regles(texte, ctx=""):
    """-> [(contexte @, sélecteur, déclarations)]"""
    R, i = [], 0
    while True:
        m = re.compile(r"\s*([^{}]+)\{").match(texte, i)
        if not m:
            break
        tete, j = m.group(1).strip(), m.end()
        if tete.startswith("@"):
            n, k = 1, j
            while n and k < len(texte):
                n += {"{": 1, "}": -1}.get(texte[k], 0)
                k += 1
            if not tete.startswith("@keyframes"):
                R += regles(texte[j:k - 1], tete)
            i = k
        else:
            k = texte.index("}", j)
            R.append((ctx, tete, texte[j:k]))
            i = k + 1
    return R


def couper(sel):
    L, n, d = [], 0, 0
    for i, c in enumerate(sel):
        n += {"(": 1, ")": -1}.get(c, 0)
        if c == "," and not n:
            L.append(sel[d:i].strip())
            d = i + 1
    return L + [sel[d:].strip()]


R = regles(nu)
SEL = [s for _, t, _ in R for s in couper(t)]


def decl(fin, ctx=None):
    """déclarations des règles dont un sélecteur, portée retirée, vaut « fin »"""
    return ";".join(d for c, t, d in R if any(s[len(PORTEE):] == fin for s in couper(t)) and (ctx is None or ctx == c))


TEL = "@media(max-width:899px)"
# ---------- 1. portée
verifier("feuille lue en entier (%d règles, accolades équilibrées)" % len(R), len(R) >= 40 and nu.count("{") == nu.count("}"))
hors = [s for s in SEL if not s.startswith(PORTEE)]
verifier("chaque sélecteur est borné à Verre, hors Enfants (%d) : Classique et Enfants ne reçoivent rien" % len(SEL), SEL and not hors, hors[:3])
ailleurs = [s for s in SEL if not re.match(r"#(f-corps|d-principal|fiche)\b", s[len(PORTEE):])]
verifier("rien hors de la fiche", not ailleurs, ailleurs[:3])
verifier("aucun script ne connaît la feuille", not [n for n in os.listdir(APP) if n.endswith(".js") and "fiches-20261230" in lire(n)])
m = re.search(r"const fondG=(.*?);\n\s*const fond=(.*?);\n", page, re.S)
verifier("image 1280 : seulement en Verre et hors Enfants ; l'image d'avant reste dessous (et seule sinon)", bool(m) and m.group(1).startswith('document.documentElement.dataset.style==="verre"&&profil!=="enfants"&&')
         and m.group(1).endswith(':""') and "url('${cssUrl(f.fanart)}')" in m.group(2), m and m.group(0))

# ---------- 2. tailles, contraste, contenu
petites = [(t[len(PORTEE):][:60], v) for _, t, d in R if re.search(r"button|summary|\.pers|vu-plus|d-ligne|\.lire", t) for v in re.findall(r"(?:^|;)(?:min-)?(?:height|width):(\d+)px", d) if int(v) < 44]
verifier("aucune cible sous 44 px", not petites, petites)
verifier("rond « … » de la ligne vu / note : 44 × 44", "width:44px;height:44px" in decl("#f-corps #vu-ligne .vu-plus"))
verifier("lignes repliables et « Signaler » : 56 px", "min-height:56px" in decl("#f-corps details.d-repli>summary") and "min-height:56px" in decl("#f-corps #sg-ligne>.d-ligne"))
tailles = set(re.findall(r"font-size:([^;}]+)", nu))
verifier("échelle de texte 12/14/16/20/28", tailles <= {"12px", "14px", "16px", "20px", "28px"}, tailles)
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
verifier("aucun émoji", not EMOJI.search(css), EMOJI.findall(css))
verifier("aucune ressource externe (ni url(), ni @import)", not re.search(r"url\(|@import|https?:", nu))
verifier("aucun texte ajouté par la feuille", set(re.findall(r"(?<![\w-])content:([^;}]+)", nu)) <= {'""'})


def lum(h):
    f = lambda x: x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4
    return sum(k * f(int(h[i:i + 2], 16) / 255) for k, i in ((.2126, 1), (.7152, 3), (.0722, 5)))


des = lire("design.js")
J = dict(re.findall(r"--([\w-]+):(#[0-9A-Fa-f]{6})", re.search(r":root,:root:root\{(--s0:[^}]*)\}", des).group(1)))
note = decl('#f-corps #nt-bloc .nt-rang button[aria-pressed="true"]:not([data-n="aime_pas"])')
c = (lum(J["laiton"]) + .05) / (lum(J["sur-laiton"]) + .05)
verifier("note choisie : texte sombre sur laiton, icône de la même couleur, contraste AA (%.1f)" % c, "background:var(--laiton-fond)!important" in note and "color:var(--sur-laiton)!important" in note and c >= 4.5)
verifier("aide à 70 caractères par ligne", "max-width:70ch" in decl("#f-corps :is(.tel-est,.f-resume,.pr-c p,.d-pr-sous,.nt-det)"))

# ---------- 3. matière, mouvement
verifier("aucun flou", "backdrop-filter" not in nu and "filter:" not in nu)
verifier("aucune transition ni transformation ; une seule animation, instantanée : la place réservée se referme", not re.search(r"transition|transform", nu)
         and re.findall(r"animation:([^;}]+)", nu) == ["fi-place 0s 6s forwards"] and nu.count("@keyframes") == 1)
durs = [x for x in re.findall(r"#[0-9a-fA-F]{3,8}\b(?![\w-])|rgba\([^)]*\)", re.sub(r"[^{}]+\{", "{", nu)) if x != "rgba(255,255,255,.18)"]
verifier("couleurs prises dans les jetons (sauf le contour blanc de « Retour », posé sur l'image)", not durs, durs)
verifier("appui long : -webkit-touch-callout intact", "touch-callout" not in nu)

# ---------- 4. rien de perdu, rien ne saute
verifier("rien n'est caché", not re.search(r"display:none|visibility:|opacity:|clip|text-indent|font-size:0", nu))
verifier("« Plus d'options » : aucune règle propre", "d-plus-opt" not in nu)
haut = decl("#f-corps>.fiche-haut", TEL)
verifier("haut de fiche : hauteur fixée par la largeur et l'écran seulement, repli vh avant svh", re.search(r"aspect-ratio:5/4;max-height:50vh;max-height:50svh", haut), haut)
PAYS = "@media(max-width:899px) and (max-height:500px) and (orientation:landscape)"
joue = [(c_, t) for c_, t, _ in R if ".joue" in t]
verifier("téléphone à l'horizontale, pendant une lecture : vidéo sur toute la hauteur du cadre (84 % de l'écran), titre dessous", len(joue) == 3 and all(c_ == PAYS for c_, _ in joue)
         and "max-height:84vh;max-height:84svh" in decl("#f-corps>.fiche-haut.joue", PAYS) and "height:100%;max-height:none" in decl("#f-corps>.fiche-haut.joue :is(iframe,video)", PAYS)
         and "margin-top:8px" in decl("#f-corps>.fiche-haut.joue+.fiche-in #f-titre", PAYS), joue)
verifier("ailleurs, hauteur identique pendant une lecture ; la vidéo s'arrête au-dessus du titre", not [1 for c_, _ in joue if c_ != PAYS] and "calc(100% - 72px)" in decl("#f-corps>.fiche-haut :is(iframe,video)", TEL))
tit = decl("#f-corps>.fiche-in #f-titre", TEL)
logo = re.search(r"\.af-logo-f\{max-height:(\d+)px", lire("affiche.js"))
verifier("zone du titre assez haute pour le logo (le texte remplacé ne déplace rien)", logo and "min-height:%spx" % logo.group(1) in tit and "justify-content:flex-end" in tit, tit)
verifier("même place pour le titre provisoire et le titre final", any("f-provisoire>h3" in t and "#f-titre" in t and "margin-top:-64px" in d for _, t, d in R))
verifier("ordinateur : la taille de la bannière (260 px à partir de 1100) n'est pas touchée", not [1 for c_, t, d in R if "min-width:900px" in c_ and "fiche-haut" in t and re.search(r"max-height|aspect", d)]
         and "#f-corps>.fiche-haut{max-height:260px!important}" in page)
verifier("« Ton fichier », pastilles d'état et « Épisode suivant » ont un rang après le titre", "order:6" in decl("#f-corps .fiche-in>div>.fc-bloc", TEL) and "order:2" in decl("#f-corps .fiche-in>div>.badges", TEL) and "order:3" in decl("#f-corps>#se-suite", TEL))
# feuille de base (31/12) : même portée, limitée à la fiche ; Classique et Enfants ne reçoivent rien
base = re.sub(r"/\*.*?\*/", "", re.search(r'<style id="fiches-base-20261231">(.*?)</style>', page, re.S).group(1), flags=re.S)
base = re.sub(r"@(?:media|supports)[^{]*\{", "", base)
sel_base = [x.strip() for bloc in re.findall(r"([^{}]+)\{", base) for x in re.split(r",(?=html)", bloc.strip().lstrip("}").strip()) if x.strip()]
verifier("feuille de base : Verre hors Enfants, et la fiche seule (%d sélecteurs)" % len(sel_base), len(sel_base) > 8 and all(x.startswith('html[data-style="verre"]') and "body:not(.enfants)" in x and "#f-corps" in x for x in sel_base),
         [x for x in sel_base if "#f-corps" not in x or "body:not(.enfants)" not in x])
# les classes visées existent toujours dans les scripts
source = page.replace(css, "") + "".join(lire(n) for n in os.listdir(APP) if n.endswith(".js"))
mots = sorted({x for s in SEL for x in re.findall(r"[.#]([A-Za-z][\w-]*)", s[len(PORTEE):])})
morts = [x for x in mots if x not in source]
verifier("chaque classe ou identifiant visé existe encore (%d)" % len(mots), not morts, morts)
print("design-fiches : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
