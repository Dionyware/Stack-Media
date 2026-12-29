#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pwa-idees-20261226-essai.py : essai navigateur des correctifs 2 et 3 du lot « idées » du 26/12/2026 (dossier de travail interne, non publié), LECTURE SEULE
(garde-fous de pwa_essai_commun : service worker bloqué, écritures simulées, box et TV bloquées).
  2. suivi des demandes : le rappel « N demandes en route » monte juste sous « Reprendre » quand une demande est à suivre, reste en dernier
     sinon ; aucun nœud réécrit quand rien ne change ;
  3. Ma liste : « Chez toi » dans la ligne d'un titre déjà là (vue Ma liste et rayon de l'accueil), rien pour un titre à demander.
usage : venv-playwright/bin/python pwa-idees-20261226-essai.py <copie|-> [chromium|webkit ...]   (« - » : page en service)"""
import json, os, re, sys, time, urllib.parse
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé
sys.path.insert(0, PILE + "/scripts")
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

B = "http://127.0.0.1:8480"
COPIE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] != "-" else ""
MOTEURS = sys.argv[2:] or ["chromium", "webkit"]
SORTIE = os.environ.get("IDEES_CAPTURES", "")
OK = KO = 0


def verifier(nom, cond, det=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond or not det else " : " + str(det)[:300]), flush=True)


def copie(route):
    p = urllib.parse.urlsplit(route.request.url).path
    if p in ("/", "/index.html"):
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=open(COPIE + "/page.html", encoding="utf-8").read())
    m = re.match(r"^/([a-z_]+\.js)$", p)
    if m and os.path.exists(COPIE + "/" + m.group(1)):
        return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(COPIE + "/" + m.group(1), encoding="utf-8").read())
    return route.fallback()


def contexte(nav, moteur, largeur=390):
    c, J = C.nouveau_contexte(nav, moteur, largeur, "sombre", profil="parent")
    if COPIE:
        c.route("**/*", copie)
    pg = c.new_page()
    err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    return c, J, pg, err


def vue_filtree(garder):
    """/w/vue réelle, demandes filtrées (pour simuler « rien à suivre »)."""
    def h(route):
        r = route.fetch()
        try:
            d = r.json()
            d["demandes"] = [x for x in d.get("demandes") or [] if garder(x)]
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(d))
        except Exception:
            return route.fulfill(response=r)
    return h


PLACE = """()=>{const a=document.getElementById('vue-accueil');if(!a)return null;const k=[...a.children].map(e=>e.id||e.className||e.tagName);
  const i=k.indexOf('s-dm-rappel'),j=k.indexOf('s-reprendre');return {ordre:k,i,j,n:k.length,haut:(document.getElementById('s-dm-rappel')||{}).dataset?.haut||'',
  texte:(document.getElementById('dm-rappel-t')||{}).textContent||''}}"""

LISTE = {"items": [
    {"type": "movie", "tmdb": 954, "titre": "Mission : Impossible", "annee": 1996, "code": "bib", "badge": "Dans ta médiathèque", "note": 7.4, "source": "web", "dans_liste": True, "poster": ""},
    {"type": "movie", "tmdb": 1891, "titre": "L'Empire contre-attaque", "annee": 1980, "code": "dispo", "badge": "", "note": 8.4, "source": "web", "dans_liste": True, "poster": ""},
    {"type": "tv", "tmdb": 1399, "titre": "Une série demandée", "annee": 2011, "code": "encours", "badge": "Demandé", "source": "web", "dans_liste": True, "poster": ""},
    {"type": "movie", "tmdb": 1170608, "titre": "Dune : Troisième partie", "annee": 2026, "code": "cinema", "date_fr": "15 mars 2027", "source": "web", "dans_liste": True, "poster": ""},
    {"type": "tv", "tmdb": 1396, "titre": "Une série en partie là", "annee": 2008, "code": "partiel", "source": "tv-kodi", "dans_liste": True, "poster": ""}], "maj": 1}


def essai(nav, moteur, largeur):
    t = "%s %d" % (moteur, largeur)
    # 2a. données réelles : une demande en route (ou pas encore trouvée) -> rappel juste sous « Reprendre »
    c, J, pg, err = contexte(nav, moteur, largeur)
    try:
        pg.goto(B + "/#accueil", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
        r = pg.evaluate(PLACE)
        res = pg.evaluate("()=>window.dmResume?window.dmResume():null")
        if res and res.get("haut"):
            verifier("%s : demande à suivre : rappel juste sous « Reprendre »" % t, r and r["j"] >= 0 and r["i"] == r["j"] + 1 and r["haut"] == "1", r)
        else:
            verifier("%s : rien à suivre dans les données réelles : rappel en dernier" % t, r and r["i"] == r["n"] - 1 and not r["haut"], (res, r))
        if SORTIE:
            pg.evaluate("()=>{const e=document.getElementById('s-dm-rappel');if(e)e.scrollIntoView({block:'center'})}"); pg.wait_for_timeout(600)
            pg.screenshot(path="%s/apres-rappel-%s-%d.png" % (SORTIE, moteur, largeur))
        # 2b. aucune réécriture quand rien ne change (règle de la panne du 25/12)
        n = pg.evaluate("""async()=>{let n=0;const o=new MutationObserver(m=>{n+=m.length});const a=document.getElementById('vue-accueil');
          o.observe(a,{childList:true});const r=document.getElementById('s-dm-rappel');if(r)o.observe(r,{subtree:true,childList:true,characterData:true,attributes:true});
          for(let i=0;i<3;i++){window.dmRappel&&window.dmRappel()}await new Promise(x=>setTimeout(x,200));o.disconnect();return n}""")
        verifier("%s : rappel recalculé 3 fois sans changement : 0 écriture dans la page" % t, n == 0, n)
        verifier("%s : aucune erreur JavaScript, garde-fous" % t, not err and not J.controle(), (err, J.controle()))
    finally:
        c.close()
    # 2c. rien à suivre (seulement des titres « à venir » et arrivés) -> rappel en dernier, comme le 25/12
    c, J, pg, err = contexte(nav, moteur, largeur)
    try:
        c.route("**/w/vue*", vue_filtree(lambda x: x.get("section") != "encours"))
        pg.goto(B + "/#accueil", wait_until="domcontentloaded"); pg.wait_for_timeout(5000)
        r = pg.evaluate(PLACE)
        verifier("%s : rien à suivre : rappel en dernier, sans repère haut" % t, r and r["i"] == r["n"] - 1 and not r["haut"], r)
        # 2d. une demande arrive pendant que la page est ouverte : le rappel monte, sans erreur
        c.unroute("**/w/vue*")
        pg.evaluate("()=>window.chargerVue&&window.chargerVue()"); pg.wait_for_timeout(2500)
        r2 = pg.evaluate(PLACE); res = pg.evaluate("()=>window.dmResume?window.dmResume():null")
        if res and res.get("haut"):
            verifier("%s : demande apparue page ouverte : le rappel monte sous « Reprendre »" % t, r2["i"] == r2["j"] + 1, r2)
        verifier("%s : rien à suivre puis relecture : aucune erreur JavaScript, garde-fous" % t, not err and not J.controle(), (err, J.controle()))
    finally:
        c.close()
    # 3. Ma liste : « Chez toi » pour un titre déjà là, rien pour un titre à demander
    c, J, pg, err = contexte(nav, moteur, largeur)
    try:
        c.route("**/w/ma-liste*", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(LISTE)))
        pg.goto(B + "/#ma-liste", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
        pg.wait_for_timeout(1500)   # décoration des tailles (options.js, /w/fichiers) avant la lecture
        m = pg.evaluate("()=>Object.fromEntries([...document.querySelectorAll('#l-liste .tuile')].map(e=>[e.querySelector('h3').textContent.replace(/\\s*\\(\\d{4}\\)$/,''),e.querySelector('.txt>div.m').innerText]))")
        verifier("%s : Ma liste : « Chez toi » sur le titre de la médiathèque" % t, "Chez toi" in m.get("Mission : Impossible", ""), m)
        verifier("%s : Ma liste : « Chez toi » sur une série en partie là" % t, "Chez toi" in m.get("Une série en partie là", ""), m)
        verifier("%s : Ma liste : rien sur un titre à demander, demandé ou au cinéma" % t,
                 not any("Chez toi" in m.get(k, "") for k in ("L'Empire contre-attaque", "Une série demandée", "Dune : Troisième partie")) and len(m) == 5, m)
        if SORTIE:
            pg.screenshot(path="%s/apres-maliste-%s-%d.png" % (SORTIE, moteur, largeur))
        pg.goto(B + "/#accueil", wait_until="domcontentloaded"); pg.wait_for_timeout(4500)
        pg.wait_for_timeout(1500)
        a = pg.evaluate("()=>[...document.querySelectorAll('#l-maliste .tuile .txt>div.m')].map(e=>e.innerText)")
        verifier("%s : rayon « Ma liste » de l'accueil : même repère" % t, len(a) == 5 and sum("Chez toi" in x for x in a) == 2, a)
        verifier("%s : Ma liste : pas de séparateur orphelin (« · » en fin de ligne)" % t, not any(x.rstrip().endswith("·") for x in list(m.values()) + a), (m, a))
        lg = pg.evaluate("()=>document.documentElement.scrollWidth-innerWidth")
        verifier("%s : aucun débordement horizontal" % t, lg <= 0, lg)
        verifier("%s : Ma liste : aucune erreur JavaScript, garde-fous" % t, not err and not J.controle(), (err, J.controle()))
    finally:
        c.close()


with sync_playwright() as p:
    for m in MOTEURS:
        nav = getattr(p, m).launch()
        try:
            for l in ((390, 1440) if m == "webkit" else (390,)):
                essai(nav, m, l)
        finally:
            nav.close()
print("pwa-idees-20261226-essai : %d essais bons, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
