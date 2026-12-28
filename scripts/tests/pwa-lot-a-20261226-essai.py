#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""essai-lot-A.py (lot A, 26/12/2026) : essai navigateur de la copie de travail de la page, LECTURE SEULE (garde-fous de pwa_essai_commun).
Ouvre depuis l'accueil : film, série en cours, Médiathèque, Collections, Bilan, Notifications et « Ce soir » hors ligne, quota du stockage local,
retour au premier plan. usage : venv-playwright/bin/python essai-lot-A.py <copie|-> [chromium|webkit ...]   (« - » : page en service)"""
import json, os, re, sys, time, urllib.parse
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")   # essais-racine-20261227 : racine essayable (arbre de travail), défaut inchangé
sys.path.insert(0, PILE + "/scripts")
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

B = "http://127.0.0.1:8480"
COPIE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] != "-" else ""
MOTEURS = sys.argv[2:] or ["chromium", "webkit"]
OK = KO = 0
RES = []


def verifier(nom, cond, det=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    l = ("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond or not det else " : " + str(det)[:300])
    print(l, flush=True)
    RES.append(l)


def copie(route):
    p = urllib.parse.urlsplit(route.request.url).path
    if p in ("/", "/index.html"):
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=open(COPIE + "/page.html", encoding="utf-8").read())
    m = re.match(r"^/([a-z_]+\.js)$", p)
    if m and os.path.exists(COPIE + "/" + m.group(1)):
        return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(COPIE + "/" + m.group(1), encoding="utf-8").read())
    return route.fallback()


def contexte(nav, moteur):
    c, J = C.nouveau_contexte(nav, moteur, 390, "sombre", profil="parent")
    if COPIE:
        c.route("**/*", copie)
    pg = c.new_page()
    err, req = [], []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.on("request", lambda r: req.append((time.time(), r.method, urllib.parse.urlsplit(r.url).path, urllib.parse.urlsplit(r.url).query)))
    return c, J, pg, err, req


def ouvrir(pg):
    pg.goto(B + "/", wait_until="domcontentloaded")
    pg.wait_for_timeout(4000)


HORS = []


def couper(c):
    def h(route):
        if urllib.parse.urlsplit(route.request.url).path.startswith("/w/"):
            HORS.append(route.request.url)
            return route.abort("internetdisconnected")
        return route.fallback()
    c.route("**/*", h)


def essai(nav, moteur):
    t = moteur + " 390"
    # 1. film et série en cours depuis l'accueil : « Choisir la version »
    for nom, g, tm in (("film Dune", "movie", 438631), ("série en cours Fool Night", "tv", 326247), ("série Breaking Bad", "tv", 1396)):
        c, J, pg, err, req = contexte(nav, moteur)
        try:
            ouvrir(pg)
            pg.evaluate("([g,t])=>window.ouvrirFiche({type:g,tmdb:t,titre:''})", [g, tm])
            pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000)
            pg.wait_for_timeout(6000)
            n = pg.evaluate("()=>document.querySelectorAll('#fiche[open] [data-vx-ouvrir]').length")
            txt = pg.evaluate("()=>[...document.querySelectorAll('#fiche[open] [data-vx-ouvrir]')].map(x=>x.textContent.trim()).slice(0,3)")
            verifier("%s : %s : entrée « Choisir la version » présente" % (t, nom), n > 0, txt)
            verifier("%s : %s : aucune erreur JavaScript, garde-fous" % (t, nom), not err and not J.controle(), (err, J.controle()))
        except Exception as e:
            verifier("%s : %s" % (t, nom), False, str(e).splitlines()[0])
        finally:
            c.close()
    # 2. Médiathèque, Collections, Bilan
    c, J, pg, err, req = contexte(nav, moteur)
    try:
        ouvrir(pg)
        pg.evaluate("()=>window.montrerVue('mediatheque')")
        pg.wait_for_timeout(5000)
        y = pg.evaluate("()=>{const e=document.querySelector('#md-grille>li');return e?Math.round(e.getBoundingClientRect().top+scrollY):null}")
        verifier("%s : Médiathèque : première affiche à moins de 450 px (constat 13)" % t, y is not None and y < 450, y)
        verifier("%s : Médiathèque : rayon Collections sous la grille" % t, pg.evaluate("()=>{const g=document.querySelector('#md-grille'),c=document.querySelector('#md-coll');return !!(g&&c&&(g.compareDocumentPosition(c)&Node.DOCUMENT_POSITION_FOLLOWING))}"))
        pg.evaluate("()=>window.montrerVue('collections')")
        pg.wait_for_timeout(5000)
        n0 = len([r for r in req if r[2] == "/w/collections"])
        verifier("%s : Collections : explication derrière (i)" % t, pg.evaluate("()=>{const p=document.querySelector('#coll-intro');return !!p&&p.hidden&&!!document.querySelector('#vue-collections h2 .d-aide')}"))
        txt = pg.evaluate("()=>document.querySelector('#vue-collections').innerText")
        if os.environ.get("ESSAI_DV"):   # données du serveur (collec.py) : seulement après redémarrage de media-demandes
            verifier("%s : Collections : ni « DV MEL » ni « DV FEL » écrits" % t, "DV MEL" not in txt and "DV FEL" not in txt)
        verifier("%s : Collections : rayons affichés" % t, pg.evaluate("()=>document.querySelectorAll('#coll-liste .coll-sec[data-cid] .rangee').length") > 3)
        # relecture au bout de 5 min : horloge avancée, liste modifiée par le serveur simulé, position horizontale gardée
        def modif(route):
            r = route.fetch()
            d = r.json()
            if d.get("collections"):
                d["collections"] = d["collections"][:]
                d["collections"][0] = dict(d["collections"][0], titre=d["collections"][0].get("titre", "") + " (essai)")
            return route.fulfill(response=r, body=json.dumps(d), content_type="application/json")
        c.route("**/w/collections?*", modif)
        pg.evaluate("()=>{const r=document.querySelector('#coll-liste .coll-sec[data-cid] .rangee');r.scrollLeft=300;window.__x=r.scrollLeft;window.__cid=r.closest('.coll-sec').dataset.cid}")
        pg.evaluate("()=>{const o=Date.now.bind(Date);Date.now=()=>o()+400000}")
        pg.evaluate("()=>document.dispatchEvent(new Event('retour-app'))")
        pg.wait_for_timeout(3000)
        n1 = len([r for r in req if r[2] == "/w/collections"])
        x = pg.evaluate("()=>{const s=[...document.querySelectorAll('#coll-liste .coll-sec[data-cid]')].find(e=>e.dataset.cid===window.__cid);return [window.__x,s?s.querySelector('.rangee').scrollLeft:null]}")
        verifier("%s : Collections : une relecture après 5 min (#4 bis)" % t, n1 - n0 == 1, (n0, n1))
        verifier("%s : Collections : redessinées, position horizontale du rayon gardée" % t, x[0] > 0 and x[1] == x[0], x)
        verifier("%s : Collections : redessin visible (essai)" % t, "(essai)" in pg.evaluate("()=>document.querySelector('#coll-liste').innerText"))
        c.unroute("**/w/collections?*", modif)
        # Bilan
        pg.evaluate("()=>window.montrerVue('bilan')")
        pg.wait_for_timeout(7000)
        h = pg.evaluate("()=>document.querySelector('#vue-bilan').scrollHeight")
        st = pg.evaluate("()=>({sm:!!document.querySelector('#sm-repli'),smo:document.querySelector('#sm-repli')&&document.querySelector('#sm-repli').open,smr:(document.querySelector('#sm-res')||{}).textContent,sf:!!document.querySelector('#sf-repli'),sfo:document.querySelector('#sf-repli')&&document.querySelector('#sf-repli').open,sfr:(document.querySelector('#sf-res')||{}).textContent,sfh:document.querySelector('#s-sante-f')&&document.querySelector('#s-sante-f').hidden})")
        verifier("%s : Bilan : moins de 4 000 px (constat 10)" % t, h < 4000, h)
        verifier("%s : Bilan : deux sections Santé repliées avec résumé" % t, st["sm"] and not st["smo"] and st["smr"] and (st["sfh"] or (st["sf"] and not st["sfo"] and st["sfr"] is not None)), st)
        pg.evaluate("()=>window.montrerVue('accueil')")
        pg.wait_for_timeout(800)
        pg.evaluate("()=>window.santeOuvrir()")
        pg.wait_for_timeout(1500)
        o = pg.evaluate("()=>({o:document.querySelector('#sm-repli').open,v:document.body.dataset.vue,top:Math.round(document.querySelector('#s-sante-m').getBoundingClientRect().top)})")
        verifier("%s : Plus › Santé : Bilan ouvert, section dépliée et visible" % t, o["o"] and o["v"] == "bilan" and -5 < o["top"] < 300, o)
        pg.evaluate("()=>{document.querySelector('#sm-repli').open=false;document.querySelector('#sf-repli')&&(document.querySelector('#sf-repli').open=true)}")
        pg.wait_for_timeout(500)
        verifier("%s : Santé des fichiers : se déplie" % t, pg.evaluate("()=>{const s=document.querySelector('#sf-corps');return !s||s.offsetHeight>0||document.querySelector('#s-sante-f').hidden}"))
        verifier("%s : Médiathèque, Collections, Bilan : aucune erreur JavaScript, garde-fous" % t, not err and not J.controle(), (err, J.controle()))
    except Exception as e:
        verifier("%s : Médiathèque / Collections / Bilan" % t, False, str(e).splitlines()[0])
    finally:
        c.close()
    # 3. retour au premier plan : lectures après une absence longue, puis brève
    c, J, pg, err, req = contexte(nav, moteur)
    try:
        ouvrir(pg)
        pg.wait_for_timeout(4000)
        pg.evaluate("()=>{window.__h=false;Object.defineProperty(document,'hidden',{configurable:true,get:()=>window.__h});Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>window.__h?'hidden':'visible'});"
                    "window.__o=Date.now.bind(Date);window.__d=0;Date.now=()=>window.__o()+window.__d}")
        def retour(absence):
            pg.evaluate("()=>{window.__h=true;document.dispatchEvent(new Event('visibilitychange'))}")
            pg.evaluate("a=>{window.__d+=a}", absence)
            t0 = time.time()
            pg.evaluate("()=>{window.__h=false;document.dispatchEvent(new Event('visibilitychange'))}")
            pg.wait_for_timeout(3500)
            return [r[2] for r in req if r[0] >= t0 and r[2].startswith("/w/") and r[1] == "GET"]
        long_ = retour(10 * 60 * 1000)
        print("    lectures après 10 min d'absence : %d %s" % (len(long_), sorted(set(long_))))
        bref = retour(5000)
        print("    lectures après 5 s d'absence : %d %s" % (len(bref), sorted(set(bref))))
        RES.append("    %s : retour long %d lectures %s ; bref %d" % (t, len(long_), sorted(set(long_)), len(bref)))
        if COPIE:
            verifier("%s : retour bref (5 s) : aucune lecture dans les 3,5 s" % t, len(bref) == 0, bref)
            verifier("%s : retour long : les lectures repartent (vue)" % t, "/w/vue" in long_, long_)
        verifier("%s : retour au premier plan : aucune erreur JavaScript" % t, not err and not J.controle(), (err, J.controle()))
    except Exception as e:
        verifier("%s : retour au premier plan" % t, False, str(e).splitlines()[0])
    finally:
        c.close()
    # 4. hors ligne : notifications et « Ce soir »
    c, J, pg, err, req = contexte(nav, moteur)
    try:
        ouvrir(pg)
        pg.evaluate("()=>window.montrerVue('notifications')")
        pg.wait_for_timeout(3500)
        en_ligne = pg.evaluate("()=>document.querySelectorAll('#nc-liste .nc-e').length")
        pg.evaluate("()=>{const b=document.querySelector('#s-cesoir button');if(b)b.click()}")
        pg.wait_for_timeout(3500)
        cs_en_ligne = pg.evaluate("()=>{const f=document.querySelector('#cs-feuille');return f?f.innerText.slice(0,120):''}")
        cles = pg.evaluate("()=>Object.keys(localStorage).filter(k=>/:(nc|cs):/.test(k))")
        verifier("%s : copies gardées (notifications, Ce soir)" % t, any(":nc:" in k for k in cles) and any(":cs:" in k for k in cles), cles)
        couper(c)
        ouvrir(pg)
        pg.evaluate("()=>window.montrerVue('notifications')")
        pg.wait_for_timeout(3500)
        hl = pg.evaluate("()=>({n:document.querySelectorAll('#nc-liste .nc-e').length,txt:document.querySelector('#nc-liste').innerText.slice(0,80),tout:document.querySelector('#nc-tout').hidden})")
        verifier("%s : hors ligne : notifications lisibles (%d en ligne)" % (t, en_ligne), hl["n"] > 0 and hl["n"] >= min(en_ligne, 1) and "Pas lisible" not in hl["txt"], hl)
        verifier("%s : hors ligne : « Tout marquer comme lu » caché" % t, hl["tout"], hl)
        pg.evaluate("()=>window.montrerVue('accueil')")
        pg.wait_for_timeout(800)
        pg.evaluate("()=>{const b=document.querySelector('#s-cesoir button');if(b)b.click()}")
        pg.wait_for_timeout(3500)
        cs = pg.evaluate("()=>{const f=document.querySelector('#cs-feuille');return f?f.innerText.slice(0,160):''}")
        verifier("%s : hors ligne : « Ce soir » montre la dernière réponse" % t, cs and "Pas lisible" not in cs and cs[:40] == cs_en_ligne[:40], (cs_en_ligne[:60], cs[:60]))
        verifier("%s : hors ligne : coupure effective" % t, len(HORS) > 0)
        verifier("%s : hors ligne : aucune erreur JavaScript, garde-fous" % t, not err and not J.controle(), (err, J.controle()))
    except Exception as e:
        verifier("%s : hors ligne" % t, False, str(e).splitlines()[0])
    finally:
        c.close()
    # 5. quota du stockage local (G1)
    c, J, pg, err, req = contexte(nav, moteur)
    try:
        ouvrir(pg)
        r = pg.evaluate("""()=>{const gros='x'.repeat(256*1024);let n=0;
          try{for(;n<400;n++)localStorage.setItem('c:enfants:/w/essai-'+n+'?',JSON.stringify({t:1000+n,d:gros}))}catch(e){}
          let plein=false;try{localStorage.setItem('essai-plein','x'.repeat(512*1024));localStorage.removeItem('essai-plein')}catch(e){plein=true}
          return {n,plein}}""")
        pg.evaluate("()=>window.montrerVue('mediatheque')")
        pg.wait_for_timeout(5000)
        e = pg.evaluate("""()=>{const k=Object.keys(localStorage).find(k=>k.startsWith('c:parent:/w/mediatheque'));
          let theme=true;try{localStorage.setItem('theme','sombre')}catch(x){theme=false}
          return {copie:!!k,theme,restants:Object.keys(localStorage).filter(k=>k.startsWith('c:enfants:/w/essai-')).length}}""")
        verifier("%s : quota plein (%d blocs de 256 k, plein=%s) : copie de la Médiathèque écrite, thème écrivable" % (t, r["n"], r["plein"]), e["copie"] and e["theme"], e)
        verifier("%s : quota : seules quelques copies d'un autre profil retirées (%d restent sur %d)" % (t, e["restants"], r["n"]), 0 < e["restants"] < r["n"] or not r["plein"], e)
        verifier("%s : quota : aucune erreur JavaScript" % t, not err and not J.controle(), (err, J.controle()))
    except Exception as e:
        verifier("%s : quota" % t, False, str(e).splitlines()[0])
    finally:
        c.close()


with sync_playwright() as p:
    for m in MOTEURS:
        nav = p.webkit.launch() if m == "webkit" else p.chromium.launch(args=["--no-sandbox"])
        try:
            essai(nav, m)
        finally:
            nav.close()
print("essai-lot-A (%s) : %d ok, %d échec(s)" % (COPIE or "page en service", OK, KO))
sys.exit(1 if KO else 0)
