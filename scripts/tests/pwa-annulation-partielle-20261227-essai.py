# -*- coding: utf-8 -*-
"""Essai navigateur (27/12, remédiation annulation partielle). LECTURE SEULE : garde-fous de pwa_essai_commun (service worker bloqué, tout POST
simulé, box et TV bloquées, en-tête X-Essai-Navigateur: 1). Page et scripts servis depuis une COPIE ; /w/options d'une série figurée (rien n'est lu
de la vraie médiathèque pour ce bloc) ; POST /w/action intercepté ici (corps noté, réponse simulée).
usage : venv-playwright/bin/python essai.py APP SORTIE"""
import json, os, sys, urllib.parse, hashlib, re

sys.path.insert(0, "/srv/media-stack/scripts")
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

APP, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
B = "http://127.0.0.1:8480"
TMDB = 1396
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def construire():
    lire = lambda n: open(os.path.join(APP, n), "rb").read()
    emp = lambda b: hashlib.sha1(b).hexdigest()[:10]
    page = lire("page.html").decode()
    page = re.sub(r'src="/([a-z_]+\.js)\?v=[^"]*"', lambda m: 'src="/%s?v=%s"' % (m.group(1), emp(lire(m.group(1)))), page)
    ms = [m for m in re.finditer(r'<script src="/([a-z_]+\.js)\?v=[^"]*"></script>', page) if m.group(1) != "profils.js"]
    paquet = b"\n;\n".join(lire(m.group(1)) for m in ms)
    page = page[:ms[0].start()] + '<script src="/paquet.js?v=%s"></script>' % emp(paquet) + page[ms[-1].end():]
    ms = list(re.finditer(r'<script data-plus-tard src="/([a-z_]+\.js)\?v=[^"]*"></script>', page))
    suite = b"\n;\n".join(lire(m.group(1)) for m in ms)
    for m in reversed(ms):
        page = page[:m.start()] + page[m.end():]
    i = page.rfind("</body>")
    page = page[:i] + ('<script>(function(){function go(){var s=document.createElement("script");s.src="/paquet_suite.js?v=%s";document.body.appendChild(s)}'
                       'if(document.readyState==="complete")setTimeout(go,0);else addEventListener("load",function(){setTimeout(go,0)})})()</script>' % emp(suite)) + page[i:]
    return {"/": (page.encode(), "text/html; charset=utf-8"), "/paquet.js": (paquet, "text/javascript; charset=utf-8"), "/paquet_suite.js": (suite, "text/javascript; charset=utf-8")}


CONSTR = construire()
REG = lambda: {"possible": True, "option": None}


def options(saison):
    eps = [{"s": 2, "e": 1, "eid": 201, "titre": "Déjà là", "date": "2026-01-01", "date_fr": "1 janv.", "diffuse": True, "surveille": True, "regarder": REG(),
            "fichier": {"qualite": "2160p", "provenance": "A"}, "telecharger": {"possible": False, "en_attente": False}},
           {"s": 2, "e": 2, "eid": 202, "titre": "Attendu", "date": "2026-01-08", "date_fr": "8 janv.", "diffuse": True, "surveille": True, "regarder": REG(),
            "fichier": None, "telecharger": {"possible": True, "en_attente": True}},
           {"s": 2, "e": 3, "eid": 203, "titre": "À venir", "date": "2099-01-15", "date_fr": "15 janv.", "diffuse": False, "surveille": True, "regarder": {"possible": False},
            "fichier": None, "telecharger": {"possible": False, "en_attente": False}}]
    return {"code": "bib", "detail": "", "saisons": [{"n": 1, "episodes": 1, "fichiers": 1}, {"n": 2, "episodes": 3, "fichiers": 1}], "saison": 2, "episodes": eps,
            "telecharger_saison": {"possible": False, "manquants": 1}, "reference_qualite": [], "message": "", "suivie": True, "trident": False, "taille_totale": ""}


def contexte(nav, moteur, larg, theme, profil, POSTS):
    c, J = C.nouveau_contexte(nav, moteur, larg, theme, profil=profil)

    def h(route):
        u = urllib.parse.urlsplit(route.request.url)
        p = u.path
        if u.netloc != "127.0.0.1:8480":
            return route.fallback()
        if route.request.method == "POST" and p == "/w/action":
            corps = json.loads(route.request.post_data or "{}")
            POSTS.append(corps)
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "essai": True, "message": "Essai : rien n'a été changé."}))
        if route.request.method != "GET":
            return route.fallback()
        if p in ("/", "/index.html", "/paquet.js", "/paquet_suite.js"):
            corps, ct = CONSTR[p if p != "/index.html" else "/"]
            return route.fulfill(status=200, content_type=ct, body=corps)
        if p.endswith(".js") and p.count("/") == 1 and os.path.exists(APP + p):
            return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(APP + p, encoding="utf-8").read())
        if p == "/w/options":
            return route.fulfill(status=200, content_type="application/json; charset=utf-8", body=json.dumps(options(2), ensure_ascii=False))
        if p == "/w/progression":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "actif": False, "present": False, "film": None, "saisons": [], "episodes": [], "stats": [], "dans_s": 0}))
        return route.fallback()
    c.route("**/*", h)
    return c, J


OBS = """()=>{window.__n=0;if(window.__o)window.__o.disconnect();const c=document.querySelector('#f-corps');
 window.__o=new MutationObserver(L=>{window.__n+=L.length});window.__o.observe(c,{childList:true,subtree:true,characterData:true,attributes:true});return true}"""
TAILLES = """()=>[...document.querySelectorAll('#f-options [data-o^="retirer"]')].map(b=>{const r=b.getBoundingClientRect();return [b.dataset.o,b.dataset.e||'',Math.round(r.width),Math.round(r.height),getComputedStyle(b).color,getComputedStyle(b).backgroundColor]})"""


def lum(c):
    v = [int(x) for x in re.findall(r"[\d.]+", c)[:3]]
    f = lambda x: (x / 255) / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(v[0]) + 0.7152 * f(v[1]) + 0.0722 * f(v[2])


with sync_playwright() as pw:
    for moteur in ("webkit", "chromium"):
        nav = getattr(pw, moteur).launch()
        for larg, theme in ((390, "sombre"), (1440, "clair"), (390, "clair"), (1440, "sombre")):
            cle = "%s %d %s" % (moteur, larg, theme)
            print("== " + cle)
            POSTS = []
            c, J = contexte(nav, moteur, larg, theme, "parent", POSTS)
            pg = c.new_page()
            err = []
            pg.on("pageerror", lambda e: err.append(str(e)[:200]))
            pg.goto(B + "/", wait_until="domcontentloaded")
            C.verifier_simulation(pg)
            pg.wait_for_timeout(3000)
            pg.evaluate("t=>window.ouvrirFiche({type:'tv',tmdb:t,titre:'Série d\\'essai'})", TMDB)
            pg.wait_for_selector("#f-options [data-o='retirer-saison']", timeout=30000)
            pg.wait_for_timeout(1500)
            T = pg.evaluate(TAILLES)
            verifier("boutons : saison + E02 + E03 (E01 déjà là : aucun)", sorted((x[0], x[1]) for x in T) == [("retirer-ep", "2"), ("retirer-ep", "3"), ("retirer-saison", "")], T)
            verifier("bouton de saison ≥ 44 px", all(x[2] >= 44 and x[3] >= 44 for x in T if x[0] == "retirer-saison"), T)
            verifier("épisodes : rangée sobre, l'action est dans le menu « … »", all(x[2] == 0 for x in T if x[0] == "retirer-ep"), T)
            pg.evaluate("()=>document.querySelector('#f-options [data-o=\"retirer-saison\"]').scrollIntoView({block:'center'})")
            pg.wait_for_timeout(400)
            pg.screenshot(path=os.path.join(OUT, "fiche-%s-%d-%s.png" % (moteur, larg, theme)))
            pg.evaluate(OBS)
            pg.wait_for_timeout(5000)
            n = pg.evaluate("()=>window.__n")
            verifier("au repos : aucune écriture dans la fiche en 5 s", n == 0, n)
            pg.click("#f-options [data-o='retirer-saison']")
            pg.wait_for_selector("dialog#d-conf[open]", timeout=5000)
            txt = pg.inner_text("dialog#d-conf")
            verifier("confirmation en mots simples", "Ne plus attendre" in txt and "Les 2 épisodes de la saison 2" in txt and "Ce qui est déjà là reste." in txt, txt)
            pg.screenshot(path=os.path.join(OUT, "confirmation-%s-%d-%s.png" % (moteur, larg, theme)))
            fg, bg = pg.evaluate("()=>{const b=document.querySelector('dialog#d-conf .d-conf-ok');const s=getComputedStyle(b);return [s.color,s.backgroundColor]}")
            l1, l2 = sorted((lum(fg), lum(bg)), reverse=True)
            verifier("contraste du bouton de confirmation ≥ 4,5:1", (l1 + 0.05) / (l2 + 0.05) >= 4.5, (fg, bg))
            pg.click("dialog#d-conf .d-conf-non")
            pg.wait_for_timeout(500)
            verifier("« Annuler » : rien n'est envoyé", POSTS == [], POSTS)
            pg.click("#f-options .ep[data-ep='2'] .d-plus-ep")
            pg.wait_for_timeout(600)
            it = pg.locator("dialog[open]:not(#fiche) button", has_text="Ne plus attendre")
            verifier("menu de l'épisode : « Ne plus attendre » présent", it.count() == 1, it.count())
            bb = it.first.bounding_box() if it.count() else None
            verifier("ligne du menu ≥ 44 px", bool(bb) and bb["height"] >= 44, bb)
            pg.screenshot(path=os.path.join(OUT, "menu-ep-%s-%d-%s.png" % (moteur, larg, theme)))
            it.first.click()
            pg.wait_for_selector("dialog#d-conf[open]", timeout=5000)
            txt = pg.inner_text("dialog#d-conf")
            verifier("confirmation de l'épisode", "L'épisode 2 de la saison 2" in txt, txt)
            pg.click("dialog#d-conf .d-conf-ok")
            pg.wait_for_timeout(800)
            verifier("corps envoyé : annuler S2E2 par TMDb, profil parent", POSTS == [{"profil": "parent", "action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "episode": 2}], POSTS)
            verifier("aucune erreur de page", not err, err)
            verifier("garde-fous : aucune écriture réelle, aucune faute", J.controle() == [], J.controle())
            c.close()
        # profil Enfants : aucun bouton
        POSTS = []
        c, J = contexte(nav, moteur, 390, "sombre", "enfants", POSTS)
        pg = c.new_page()
        pg.goto(B + "/?profil=enfants", wait_until="domcontentloaded")
        C.verifier_simulation(pg)
        pg.wait_for_timeout(3000)
        pg.evaluate("t=>window.ouvrirFiche({type:'tv',tmdb:t,titre:''})", 2355)   # Lilo & Stitch : la série (rayon Enfants)
        try:
            pg.wait_for_selector("#f-options .ep", timeout=30000)
            pg.wait_for_timeout(1500)
            nb = pg.evaluate("()=>document.querySelectorAll('#f-options [data-o^=\"retirer\"]').length")
        except Exception as e:
            nb = "fiche non ouverte : %s" % type(e).__name__
        verifier("%s profil Enfants : aucun bouton « Ne plus attendre »" % moteur, nb == 0, nb)
        pg.screenshot(path=os.path.join(OUT, "enfants-%s-390.png" % moteur))
        verifier("%s profil Enfants : garde-fous" % moteur, J.controle() == [] and POSTS == [], (J.controle(), POSTS))
        c.close()
        nav.close()
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
