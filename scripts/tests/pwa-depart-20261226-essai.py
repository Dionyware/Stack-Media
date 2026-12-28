#!/usr/bin/env python3
"""Vague 3, lot 16 et constat 4 (26/12/2026) : essai de NAVIGATEUR du démarrage d'un second profil adulte et du menu Plus par profil.
LECTURE SEULE : garde-fous de pwa_essai_commun (POST /w/noter simulé), POST /w/profil simulé, GET /w/gouts/depart simulé (titres tirés de
pour-toi.json, lu sur le disque), aucune écriture. Page et scripts servis depuis le dossier de l'application (ou PWA_COPIE).
Vérifie : la ligne « Note dix titres que tu connais » sur l'accueil du second adulte, « Passer » retenu ; la grille (2 colonnes au moins, toucher
J'aime puis J'adore, « Je n'aime pas », une note = un envoi simulé), une seule action en couleur, rien ne déborde, « C'est fait » retenu ;
jamais chez les Enfants ; menu Plus : Santé, Cette nuit, Mes disques absents chez le second adulte, présents chez Parent ; aucune erreur.
usage : venv-playwright/bin/python pwa-depart-20261226-essai.py [webkit|chromium]    code 0 : conforme."""
import json, os, re, sys, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(ICI, "..")))
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

B = os.environ.get("PWA_BASE", "http://127.0.0.1:8480")
APP = os.environ.get("PWA_COPIE") or os.path.abspath(os.path.join(ICI, "..", "..", "config", "demandes", "app"))
# données lues (lecture seule) : PWA_DONNEES, sinon celles de l'arbre de l'essai, sinon celles de la pile (essai lancé hors de l'arbre)
# essais-racine-20261227 : le dernier repli vise exprès les données RÉELLES de la station (lecture seule) : chemin fixe, hors MEDIA_STACK_RACINE
DONNEES = os.environ.get("PWA_DONNEES") or next((d for d in (os.path.join(ICI, "..", "..", "config", "demandes", "data"), os.path.join(APP, "..", "data"),
                                                             "/srv/media-stack/config/demandes/data") if os.path.isfile(os.path.join(d, "fonctions", "pour-toi.json"))), "")
MOTEUR = sys.argv[1] if len(sys.argv) > 1 else "webkit"
SECOND = os.environ.get("PWA_SECOND", "camille")
CAPT = os.environ.get("PWA_CAPTURES", "")
SOUCIS = []
OBS = """s=>{const c=document.querySelector(s);window.__n=0;if(window.__o)window.__o.disconnect();if(!c)return false;
 window.__o=new MutationObserver(L=>{window.__n+=L.length});window.__o.observe(c,{childList:true,subtree:true,characterData:true,attributes:true});return true}"""


def titres():
    try:
        d = json.load(open(os.path.join(DONNEES, "fonctions", "pour-toi.json"), encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    out = []
    for r in (d.get("profils") or {}).get("parent", {}).get("rayons") or []:
        for x in r.get("titres") or []:
            a = (x.get("affiche_locale") or {}).get("petite") or ""
            if x.get("genre") in ("movie", "tv") and x.get("tmdb") and not x.get("a_venir"):
                out.append({"type": x["genre"], "tmdb": x["tmdb"], "titre": x.get("titre") or "", "annee": x.get("annee"),
                            "poster": "/w/img/" + a.rsplit("/", 1)[-1] if a else ""})
    if len(out) < 10:          # sans pour-toi.json lisible : titres d'essai (affiches absentes : la tuile montre le titre)
        out = [{"type": "movie", "tmdb": 900001 + i, "titre": "Titre d'essai %d" % (i + 1), "annee": 2000 + i, "poster": ""} for i in range(12)]
    return out[:16]


DEP = titres()


def servir(route):
    p = urllib.parse.urlsplit(route.request.url).path
    if p in ("/", "/index.html"):
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=open(APP + "/page.html", encoding="utf-8").read())
    m = re.match(r"^/([a-z_]+\.js)$", p)
    if m and os.path.exists(APP + "/" + m.group(1)):
        return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(APP + "/" + m.group(1), encoding="utf-8").read())
    return route.fallback()


def verifier(nom, cond, detail=""):
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    if not cond:
        SOUCIS.append(nom)


def contexte(nav, profil, appels):
    c, J = C.nouveau_contexte(nav, MOTEUR, 390, "sombre", profil=profil)
    c.route("**/*", servir)
    c.route("**/w/profil", lambda r: r.fulfill(status=200, content_type="application/json",
                                                 body=json.dumps({"ok": True, "profil": "libre" if r.request.method == "GET" else profil})))

    def dep(r):
        appels.append(profil)
        r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "montrer": True, "notes": 1, "titres": DEP}))
    c.route("**/w/gouts/depart", dep)
    return c, J


def plus(pg):
    return pg.evaluate("""()=>{const r={};document.querySelectorAll('#menu-plus [data-mv]').forEach(a=>{r[a.dataset.mv]=getComputedStyle(a).display!=='none'});return r}""")


with sync_playwright() as p:
    nav = p.webkit.launch() if MOTEUR == "webkit" else p.chromium.launch(args=["--no-sandbox"])
    verifier("titres de démarrage disponibles pour l'essai (%d)" % len(DEP), len(DEP) >= 10)
    J_ = []
    # ---------------------------------------------------------------- 1. second adulte : ligne, grille, notes
    print("1. second adulte « %s » (%s 390)" % (SECOND, MOTEUR))
    ap = []
    c, J = contexte(nav, SECOND, ap); J_.append(J)
    pg = c.new_page(); err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
    l = pg.evaluate("""()=>{const s=document.getElementById('ge-dep');if(!s)return null;const o=s.querySelector('[data-ge-dep]'),p=s.querySelector('[data-ge-dep-passer]');
      return {t:s.innerText,ho:Math.round(o.getBoundingClientRect().height),hp:Math.round(p.getBoundingClientRect().height),wp:Math.round(p.getBoundingClientRect().width),
        n:document.querySelectorAll('#ge-dep').length,vis:s.getBoundingClientRect().height>0}}""")
    verifier("ligne « Note dix titres que tu connais » sur l'accueil", bool(l) and "Note dix titres que tu connais" in l["t"] and l["vis"] and l["n"] == 1, l)
    if l:
        verifier("ligne et « Passer » touchables (≥ 44 px)", l["ho"] >= 44 and l["hp"] >= 44 and l["wp"] >= 44, l)
        pg.evaluate(OBS, "#ge-dep"); pg.wait_for_timeout(2500)
        verifier("ligne au repos (0 modification en 2,5 s)", pg.evaluate("()=>window.__n") == 0, pg.evaluate("()=>window.__n"))
    m = plus(pg)
    verifier("menu Plus : Santé, Cette nuit, Mes disques absents", m and not any(m.get(k) for k in ("sante", "nuit", "disques")), m)
    verifier("menu Plus : Gardés, Bilan, Demandes restent", all(m.get(k) for k in ("gardes", "bilan", "demandes") if k in m) and m.get("gardes"), m)
    if l and DEP:
        pg.click("[data-ge-dep]"); pg.wait_for_timeout(1200)
        g = pg.evaluate("""()=>{const f=document.getElementById('ge-dep-f');if(!f)return null;const A=[...f.querySelectorAll('.ge-dep-a')];
          const lait=getComputedStyle(document.documentElement).getPropertyValue('--laiton').trim();
          const coul=[...f.querySelectorAll('button')].filter(b=>{const c=getComputedStyle(b).backgroundColor;const d=document.createElement('i');d.style.color=lait;document.body.appendChild(d);const v=getComputedStyle(d).color;d.remove();return c===v}).length;
          return {open:f.open,n:A.length,col:new Set(A.slice(0,6).map(a=>Math.round(a.getBoundingClientRect().left))).size,petites:A.filter(a=>a.getBoundingClientRect().width<44||a.getBoundingClientRect().height<44).length,
            x:[...f.querySelectorAll('.ge-dep-x')].filter(b=>b.getBoundingClientRect().height<44).length,img:f.querySelectorAll('.ge-dep-a img').length,coul,
            deb:f.scrollWidth-f.clientWidth,t:f.innerText}}""")
        verifier("feuille ouverte, grille de %s affiches" % (g and g["n"]), bool(g) and g["open"] and g["n"] == len(DEP), g and {k: g[k] for k in ("open", "n")})
        if g:
            verifier("au moins 2 colonnes (%d)" % g["col"], g["col"] >= 2)
            verifier("affiches et « Je n'aime pas » touchables (≥ 44 px)", g["petites"] == 0 and g["x"] == 0, g)
            if any(x["poster"] for x in DEP):
                verifier("affiches visibles (%d images)" % g["img"], g["img"] >= len(DEP) // 2)
            verifier("une seule action en couleur (%d)" % g["coul"], g["coul"] == 1)
            verifier("rien ne déborde en largeur", g["deb"] <= 1, g["deb"])
            verifier("pas de mot technique", not re.search(r"\b(4K|HDR|1080p|Go|Radarr|Sonarr|TMDb|[Vv]ersions?)\b", g["t"]), g["t"][:200])
            n0 = len(J.simulees)
            pg.click('#ge-dep-f [data-dep="0"]'); pg.wait_for_timeout(700)
            b1 = pg.evaluate("()=>document.querySelector('#ge-dep-f [data-dep=\"0\"] b').textContent")
            pg.click('#ge-dep-f [data-dep="0"]'); pg.wait_for_timeout(700)
            b2 = pg.evaluate("()=>document.querySelector('#ge-dep-f [data-dep=\"0\"] b').textContent")
            pg.click('#ge-dep-f [data-dep-non="1"]'); pg.wait_for_timeout(700)
            b3 = pg.evaluate("()=>[document.querySelector('#ge-dep-f [data-dep=\"1\"] b').textContent,document.querySelector('#ge-dep-f [data-dep-non=\"1\"]').getAttribute('aria-pressed'),document.getElementById('ge-dep-pied').textContent]")
            notes = [x for x in J.simulees[n0:] if "/w/noter" in x]
            verifier("un toucher : J'aime ; deux : J'adore", b1.strip() == "J'aime" and b2.strip() == "J'adore", (b1, b2))
            verifier("« Je n'aime pas » à part", b3[0].strip() == "Je n'aime pas" and b3[1] == "true", b3)
            verifier("trois notes = trois envois simulés vers la route de note habituelle", len(notes) == 3, J.simulees[n0:])
            verifier("le pied compte les notes", b3[2].startswith("2 notés sur 10"), b3[2])
            if CAPT:
                pg.screenshot(path="%s/%s-depart-grille.png" % (CAPT, MOTEUR))
            pg.click("#ge-dep-f [data-dep-fin]"); pg.wait_for_timeout(800)
            r = pg.evaluate("""q=>({f:!!(document.getElementById('ge-dep-f')||{}).open,l:!!document.getElementById('ge-dep'),s:localStorage.getItem('gouts-depart:'+q)})""", SECOND)
            verifier("« C'est fait » ferme et retire la ligne, retenu pour ce profil", not r["f"] and not r["l"] and r["s"] == "fait", r)
            pg.reload(wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
            verifier("après rechargement : plus de ligne", not pg.evaluate("()=>!!document.getElementById('ge-dep')"))
    verifier("aucune erreur de page", not err, err)
    c.close()
    # ---------------------------------------------------------------- 2. « Passer »
    print("2. « Passer »")
    c, J = contexte(nav, SECOND, []); J_.append(J)
    pg = c.new_page(); err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
    if pg.evaluate("()=>!!document.querySelector('[data-ge-dep-passer]')"):
        n0 = len(J.simulees)
        pg.click("[data-ge-dep-passer]"); pg.wait_for_timeout(500)
        r = pg.evaluate("""q=>({l:!!document.getElementById('ge-dep'),s:localStorage.getItem('gouts-depart:'+q),j:localStorage.getItem('gouts-depart:parent')})""", SECOND)
        verifier("« Passer » retire la ligne, retenu pour ce profil seulement, sans envoi", not r["l"] and r["s"] == "passe" and r["j"] is None and len(J.simulees) == n0, r)
    else:
        verifier("« Passer » présent", False)
    verifier("aucune erreur de page", not err, err)
    c.close()
    # ---------------------------------------------------------------- 3. Enfants et Parent
    print("3. Enfants et Parent")
    ap = []
    c, J = contexte(nav, "enfants", ap); J_.append(J)
    pg = c.new_page(); err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
    verifier("Enfants : ni ligne ni lecture de la liste", not pg.evaluate("()=>!!document.getElementById('ge-dep')") and not ap, ap)
    verifier("aucune erreur de page (Enfants)", not err, err)
    c.close()
    c, J = contexte(nav, "parent", []); J_.append(J)
    pg = c.new_page(); err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
    m = plus(pg)
    verifier("Parent : menu Plus inchangé (Santé, Cette nuit, Mes disques présents)", all(m.get(k) for k in ("sante", "nuit", "disques")), m)
    verifier("aucune erreur de page (Parent)", not err, err)
    c.close()
    nav.close()
    for J in J_:
        e = J.controle()
        verifier("garde-fous : aucune écriture réelle ni hôte interdit", not e, e)
print("\n%s : %d souci(s)" % (MOTEUR, len(SOUCIS)))
sys.exit(1 if SOUCIS else 0)
