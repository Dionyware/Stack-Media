#!/usr/bin/env python3
"""Vague 3, lot 14 (26/12/2026) : essai de NAVIGATEUR du Bilan et de Gardés (profil Parent). LECTURE SEULE : garde-fous de pwa_essai_commun,
POST /w/profil simulé, aucune écriture. Page et scripts servis depuis le dossier de l'application (ou PWA_COPIE), données lues sur le service.
Vérifie : Bilan sans « Rien sur la période », période dans le grand chiffre, pied derrière (i), hauteur, repos ; Gardés en grille, un repère par
affiche, affiches de 44 px et plus, (i), toucher = fiche ; « Le remettre » gris dans la fiche d'un titre supprimé ; aucune erreur.
usage : venv-playwright/bin/python pwa-gardes-bilan-20261226-essai.py [webkit|chromium]    code 0 : conforme."""
import json, os, re, sys, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(ICI, "..")))
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

B = os.environ.get("PWA_BASE", "http://127.0.0.1:8480")
APP = os.environ.get("PWA_COPIE") or os.path.abspath(os.path.join(ICI, "..", "..", "config", "demandes", "app"))
MOTEUR = sys.argv[1] if len(sys.argv) > 1 else "webkit"
CAPT = os.environ.get("PWA_CAPTURES", "")
SOUCIS = []
OBS = """s=>{const c=document.querySelector(s);window.__n=0;if(window.__o)window.__o.disconnect();if(!c)return false;
 window.__o=new MutationObserver(L=>{window.__n+=L.length});window.__o.observe(c,{childList:true,subtree:true,characterData:true});return true}"""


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


with sync_playwright() as p:
    nav = p.webkit.launch() if MOTEUR == "webkit" else p.chromium.launch(args=["--no-sandbox"])
    c, J = C.nouveau_contexte(nav, MOTEUR, 390, "sombre", base=B, profil="parent")   # 29/12 : PWA_BASE suivi par l'aiguilleur (sinon, contre un relais, toutes les lectures étaient coupées)
    c.route("**/*", servir)
    c.route("**/w/profil", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "profil": "libre" if r.request.method == "GET" else "parent"})))
    pg = c.new_page(); err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
    print("1. Bilan (%s 390)" % MOTEUR)
    pg.evaluate("v=>window.montrerVue(v)", "bilan"); pg.wait_for_timeout(7000)
    pg.evaluate(OBS, "#vue-bilan"); pg.wait_for_timeout(2500)
    n = pg.evaluate("()=>window.__n")
    verifier("Bilan au repos (%d modification(s) en 2,5 s)" % n, n <= 6)
    r = pg.evaluate("""()=>{const v=document.getElementById('vue-bilan'),t=v.innerText;const h=document.querySelector('#wr-corps .wr-hero .h');
      const b=document.getElementById('wr-src-b'),a=document.querySelector('[data-wr-aide]');
      return {rien:/Rien sur la période|Aucune sur la période|Aucune saga sur la période/.test(t),h:h?h.textContent:'',cartes:document.querySelectorAll('#wr-corps .wr-c').length,
        vides:[...document.querySelectorAll('#wr-corps .wr-c')].filter(c=>c.children.length<2).length,bulle:b?b.hidden:null,aide:a?Math.round(a.getBoundingClientRect().height):0,
        mesure:/Mesuré(?!e)/.test(t),hauteur:v.scrollHeight}}""")
    verifier("aucune carte « Rien sur la période »", not r["rien"], r)
    verifier("aucune carte sans contenu", r["vides"] == 0, r)
    if re.search(r"\d+ h \d+", r["h"]):
        verifier("le grand chiffre dit sa période (« … en décembre » / « … cette année »)", bool(re.search(r"\d+ h \d+ (en |cette année)", r["h"])), r["h"])
    verifier("pied « Mesuré … » caché derrière (i)", r["bulle"] is True and not r["mesure"], r)
    verifier("(i) touchable (44 px)", r["aide"] >= 44, r["aide"])
    pg.click("[data-wr-aide]"); pg.wait_for_timeout(300)
    verifier("(i) ouvre la bulle", pg.evaluate("()=>!document.getElementById('wr-src-b').hidden"))
    # seuil 4 050 px : le lot A de la vague 3 (bc6f5e4) a porté le lien du Bilan à 44 px ; sans ce lot le Bilan mesure 4 134 px (26/12)
    verifier("hauteur du Bilan sous 4 500 px (%d px)" % r["hauteur"], r["hauteur"] < 4500)   # 28/12 : + section « façon Moonlight » (recalage de la session de la page, 01), demandée ; avant : 4 050
    if CAPT:
        pg.screenshot(path="%s/%s-bilan.png" % (CAPT, MOTEUR), full_page=True)
    print("2. Gardés")
    pg.evaluate("v=>window.montrerVue(v)", "gardes"); pg.wait_for_timeout(4500)
    pg.evaluate(OBS, "#vue-gardes"); pg.wait_for_timeout(2500)
    n = pg.evaluate("()=>window.__n")
    verifier("Gardés au repos (%d modification(s) en 2,5 s)" % n, n <= 6)
    g = pg.evaluate("""()=>{const T=[...document.querySelectorAll('#vue-gardes .g-t')];const lum=s=>{const m=s.match(/\\d+/g);return m?m.slice(0,3).map(Number):[0,0,0]};
      return {n:T.length,grilles:document.querySelectorAll('#vue-gardes .g-grille').length,petites:T.filter(t=>t.getBoundingClientRect().height<44||t.getBoundingClientRect().width<44).length,
        reperes:T.map(t=>t.querySelectorAll('.g-r').length).filter(x=>x>1).length,coupes:T.filter(t=>{const r=t.querySelector('.g-r');return r&&r.scrollWidth>r.clientWidth+1}).map(t=>t.querySelector('.g-r').textContent),colonnes:new Set(T.slice(0,6).map(t=>Math.round(t.getBoundingClientRect().left))).size,
        prim:document.querySelectorAll('#vue-gardes .prim').length,bulles:[...document.querySelectorAll('#vue-gardes .d-bulle')].filter(b=>!b.hidden).length,
        aides:document.querySelectorAll('#vue-gardes [data-g-aide]').length,deborde:document.documentElement.scrollWidth-innerWidth,vide:!!document.querySelector('#g-corps>.vide')}}""")
    if g["vide"]:
        verifier("Gardés vide : une seule phrase", g["n"] == 0, g)
    else:
        verifier("Gardés en grille (%d affiches, %d colonnes en haut)" % (g["n"], g["colonnes"]), g["grilles"] >= 1 and g["n"] >= 1 and g["colonnes"] >= 2, g)
        verifier("un seul repère par affiche", g["reperes"] == 0, g)
        verifier("repère lisible en entier (jamais coupé)", not g["coupes"], g["coupes"])
        verifier("affiches touchables (44 px et plus)", g["petites"] == 0, g)
        verifier("aucun bouton doré dans Gardés", g["prim"] == 0, g)
        verifier("explications derrière (i), fermées au départ", g["aides"] >= 2 and g["bulles"] == 0, g)
        verifier("aucun débordement horizontal", g["deborde"] <= 0, g)
        a = pg.query_selector("#vue-gardes [data-g-aide]")
        a.click(); pg.wait_for_timeout(300)
        verifier("(i) ouvre sa bulle", pg.evaluate("()=>[...document.querySelectorAll('#vue-gardes .d-bulle')].filter(b=>!b.hidden).length") == 1)
        if CAPT:
            pg.screenshot(path="%s/%s-gardes.png" % (CAPT, MOTEUR), full_page=True)
        pg.click("#vue-gardes .g-t")
        try:
            pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000); ok = True
        except Exception:
            ok = False
        verifier("toucher une affiche ouvre sa fiche", ok)
        pg.keyboard.press("Escape"); pg.wait_for_timeout(800)
    sup = pg.evaluate("""async()=>{try{const d=await (await fetch('/w/gardes-supprimes?profil=parent')).json();return (d.supprimes||[]).filter(x=>x.remettre)[0]||null}catch(e){return null}}""")
    if sup:
        print("3. « Le remettre » dans la fiche (%s)" % sup.get("titre"))
        pg.evaluate("([g,t])=>window.ouvrirFiche({type:g,tmdb:t,titre:''})", [sup["type"], sup["tmdb"]])
        pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000); pg.wait_for_timeout(5000)
        b = pg.evaluate("""()=>{const b=document.querySelector('#fiche[open] [data-nt="remettre"]');if(!b)return null;const s=getComputedStyle(b);
          return {prim:b.classList.contains('prim'),fond:s.backgroundColor,h:Math.round(b.getBoundingClientRect().height)}}""")
        verifier("« Le remettre » présent, gris (pas l'action dorée), 44 px", bool(b) and not b["prim"] and b["h"] >= 44 and "212, 165, 74" not in b["fond"], b)
        pg.click('#fiche[open] [data-nt="remettre"]'); pg.wait_for_timeout(800)   # confirm() refusé par le contexte : rien ne part
    else:
        print("3. aucun titre supprimé à remettre : vérification de la fiche sautée")
    verifier("aucune erreur JavaScript", not err, err)
    verifier("garde-fous (box, TV, écritures)", not J.controle(), J.controle())
    verifier("aucune écriture simulée hors profil", not [x for x in J.simulees if x.startswith("POST") and "/w/profil" not in x], J.simulees)
    c.close(); nav.close()
print("pwa-gardes-bilan (%s) : %d souci(s)" % (MOTEUR, len(SOUCIS)))
sys.exit(1 if SOUCIS else 0)
