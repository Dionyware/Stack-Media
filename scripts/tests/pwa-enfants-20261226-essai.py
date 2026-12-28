#!/usr/bin/env python3
"""Vague 3, lot 13 (26/12/2026) : essai de NAVIGATEUR du profil Enfants. LECTURE SEULE : garde-fous de pwa_essai_commun (service worker
bloqué, liste blanche des lectures, rien vers la box ni la TV), et en plus POST /w/profil SIMULÉ (le cookie de profil n'est jamais demandé
au vrai serveur). Page et scripts servis depuis le dossier de l'application (ou PWA_COPIE), données lues sur le service (X-Essai-Navigateur).
1. parcours Enfants : accueil, fiche film, fiche série, Bientôt, Ma liste : aucun mot technique, écran au repos, aucune erreur ;
2. profil d'ouverture de l'appareil : Enfants posé à l'ouverture, un toucher pour revenir à Parent, de nouveau Enfants à l'ouverture suivante ;
   Parent demandé alors que l'appareil est resté en Enfants (un seul rechargement) ; « Demander » ; défaut inchangé ; réglage dans Profils.
usage : venv-playwright/bin/python pwa-enfants-20261226-essai.py [webkit|chromium]    code 0 : conforme."""
import json, os, re, sys, urllib.parse
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(ICI, "..")))
import pwa_essai_commun as C
from playwright.sync_api import sync_playwright

B = os.environ.get("PWA_BASE", "http://127.0.0.1:8480")
APP = os.environ.get("PWA_COPIE") or os.path.abspath(os.path.join(ICI, "..", "..", "config", "demandes", "app"))
MOTEUR = sys.argv[1] if len(sys.argv) > 1 else "webkit"
FILM, SERIES = 10191, (2355, 2000)       # Dragons ; Lilo & Stitch : la série, Ratz (rayons Enfants du 26/12)
INTERDITS = re.compile(r"Kodi|Radarr|Sonarr|Bazarr|Prowlarr|AllDebrid|d[ée]brideur|indexeur|\brelease\b|/api/|\bVOSTFR\b|\bMULTi\b|\bRemux\b|\bx26[45]\b|"
                       r"\bHEVC\b|\bDolby\b|\bAtmos\b|\bDTS\b|\bTrueHD\b|\bAAC\b|\bHDR\d*\b|\b\d+(,\d+)? ?[GM]o\b|\bMb/s\b|\b(2160|1080|720)p\b|"
                       r"Choisir la version|Version et pistes|Versions et qualité|Garder sur le disque|Trident|\bSupprimer\b|\bpistes?\b|\bfichier\b|\bcodec\b", re.I)
TEXTE = """sel=>{const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'&&+s.opacity>0.05};
 const racine=document.querySelector(sel)||document.body,out=[],w=document.createTreeWalker(racine,NodeFilter.SHOW_TEXT);let n;
 while(n=w.nextNode()){const t=n.data.replace(/\\s+/g,' ').trim();const e=n.parentElement;if(t&&e&&!['SCRIPT','STYLE','TEMPLATE'].includes(e.tagName)&&vis(e))out.push(t)}
 racine.querySelectorAll('[aria-label]').forEach(e=>{if(vis(e))out.push(e.getAttribute('aria-label'))});return out}"""
OBS = """s=>{const c=document.querySelector(s);window.__n=0;if(window.__o)window.__o.disconnect();if(!c)return false;
 window.__o=new MutationObserver(L=>{window.__n+=L.length});window.__o.observe(c,{childList:true,subtree:true,characterData:true});return true}"""
SOUCIS = []


def servir(route):
    p = urllib.parse.urlsplit(route.request.url).path
    if p in ("/", "/index.html"):
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=open(APP + "/page.html", encoding="utf-8").read())
    m = re.match(r"^/([a-z_]+\.js)$", p)
    if m and os.path.exists(APP + "/" + m.group(1)):
        return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(APP + "/" + m.group(1), encoding="utf-8").read())
    return route.fallback()


def contexte(nav, stockage, enfants_serveur):
    """localStorage posé UNE fois (au premier chargement du contexte) ; cookie Enfants simulé par l'état du faux /w/profil."""
    J = C.Journal()
    kw = dict(viewport={"width": 390, "height": 844}, locale="fr-FR", timezone_id="Europe/Paris", device_scale_factor=3, user_agent=C.UA_IOS, has_touch=True)
    if MOTEUR == "chromium":
        kw["is_mobile"] = True
    c = nav.new_context(service_workers="block", accept_downloads=False, extra_http_headers={"X-Essai-Navigateur": "1"}, **kw)
    st = dict({"aide-vue": "1", "nouveautes-vues": "x", "vue": "accueil", "theme": "sombre"}, **stockage)
    c.add_init_script("try{if(!localStorage.getItem('__essai')){localStorage.setItem('__essai','1');const S=%s;for(const k in S)localStorage.setItem(k,S[k])}}catch(e){}" % json.dumps(st))
    c.add_init_script("window.confirm=()=>false;window.alert=()=>{};window.prompt=()=>null;window.open=()=>null;")
    C.installer(c, J, B)
    c.route("**/*", servir)
    etat = {"enfants": enfants_serveur, "posts": [], "chargements": 0}

    def profil(route):
        rq = route.request
        if rq.method == "POST":
            try:
                p = str(json.loads(rq.post_data or "{}").get("profil") or "")
            except ValueError:
                p = ""
            etat["posts"].append(p)
            etat["enfants"] = p == "enfants"
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "profil": "enfants" if etat["enfants"] else "parent"}))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"profil": "enfants" if etat["enfants"] else "libre"}))
    c.route("**/w/profil", profil)
    c.on("request", lambda rq: etat.__setitem__("chargements", etat["chargements"] + 1) if rq.resource_type == "document" else None)
    return c, J, etat


def verifier(nom, cond, detail=""):
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    if not cond:
        SOUCIS.append(nom)


def etat_page(pg):
    return pg.evaluate("""()=>({qui:window.QUI,enfants:document.body.classList.contains('enfants'),profil:localStorage.getItem('profil'),
      quiOuvert:!!(document.getElementById('qui-regarde')&&!document.getElementById('qui-regarde').hidden)})""")


with sync_playwright() as p:
    nav = p.webkit.launch() if MOTEUR == "webkit" else p.chromium.launch(args=["--no-sandbox"])
    print("1. parcours Enfants (%s 390)" % MOTEUR)
    c, J, etat = contexte(nav, {"qui": "enfants", "profil": "enfants"}, True)
    pg = c.new_page(); err = []
    pg.on("pageerror", lambda e: err.append(str(e)[:200]))
    pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(4500)

    def relever(nom, sel):
        pg.evaluate(OBS, sel); pg.wait_for_timeout(2500)
        n = pg.evaluate("()=>window.__n")
        mots = sorted(set(x[:80] for x in pg.evaluate(TEXTE, sel) if INTERDITS.search(x)))
        verifier(nom + " : aucun mot technique", not mots, mots)
        verifier(nom + " : écran au repos (%d modification(s) en 2,5 s)" % n, n <= 6)
    relever("accueil", "#vue-accueil")
    for nom, genre, tmdb in [("fiche film", "movie", FILM)] + [("fiche série %d" % s, "tv", s) for s in SERIES]:
        pg.evaluate("([g,t])=>window.ouvrirFiche({type:g,tmdb:t,titre:''})", [genre, tmdb])
        try:
            pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000)
        except Exception as e:
            verifier(nom + " : ouverte", False, str(e).splitlines()[0]); continue
        pg.wait_for_timeout(5000)
        if genre == "tv":   # une saison dépliée : rien de technique dedans non plus
            pg.evaluate("()=>{const b=document.querySelector('#se-bloc .se-t[aria-expanded=false]');if(b)b.click()}"); pg.wait_for_timeout(800)
        relever(nom, "#fiche[open]")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(800)
    for v in ("calendrier", "ma-liste"):
        pg.evaluate("v=>window.montrerVue(v)", v); pg.wait_for_timeout(4000)
        relever("vue " + v, "#vue-" + v)
    verifier("aucune erreur JavaScript", not err, err)
    verifier("garde-fous (box, TV, écritures)", not J.controle(), J.controle())
    c.close()

    print("2. profil d'ouverture de l'appareil")
    # a. tablette des enfants : réglée sur Enfants, laissée sur Parent la dernière fois
    c, J, etat = contexte(nav, {"qui": "parent", "profil": "parent", "qui-ouverture": "enfants"}, False)
    pg = c.new_page(); pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(3500)
    e = etat_page(pg)
    verifier("ouverture : Enfants posé avant l'affichage, sans « Qui regarde ? »", e["qui"] == "enfants" and e["enfants"] and e["profil"] == "enfants" and not e["quiOuvert"], e)
    verifier("filtre Enfants demandé par la route habituelle (simulée)", "enfants" in etat["posts"], etat["posts"])
    # un toucher : pastille, puis Parent (aucun code)
    pg.click("#d-avatar"); pg.wait_for_timeout(600)
    n0 = etat["chargements"]
    pg.click('#d-profil [data-pf="parent"]'); pg.wait_for_timeout(4000)
    e = etat_page(pg)
    verifier("un toucher : retour à Parent sans code, un rechargement", e["qui"] == "parent" and not e["enfants"] and etat["chargements"] == n0 + 1 and etat["posts"][-1] == "parent", (e, etat))
    pg.reload(); pg.wait_for_timeout(3000)
    e = etat_page(pg)
    verifier("rechargement dans la même ouverture : reste sur Parent", e["qui"] == "parent" and not e["enfants"], e)
    pg.close()
    pg = c.new_page(); pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(3500)
    e = etat_page(pg)
    verifier("ouverture suivante : de nouveau Enfants", e["qui"] == "enfants" and e["enfants"], e)
    verifier("garde-fous", not J.controle(), J.controle())
    c.close()
    # b. téléphone de Parent resté en Enfants : un seul rechargement, puis Parent
    c, J, etat = contexte(nav, {"qui": "enfants", "profil": "enfants", "qui-ouverture": "parent"}, True)
    pg = c.new_page(); pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(6000)
    e = etat_page(pg)
    verifier("Parent demandé, appareil resté en Enfants : filtre retiré, puis Parent", e["qui"] == "parent" and not e["enfants"] and etat["posts"] == ["parent"], (e, etat["posts"]))
    verifier("un seul rechargement (pas de boucle)", etat["chargements"] == 2, etat["chargements"])
    c.close()
    # c. « Demander » : à l'ouverture seulement
    c, J, etat = contexte(nav, {"qui": "parent", "profil": "parent", "qui-ouverture": "demander"}, False)
    pg = c.new_page(); pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(3500)
    verifier("« Demander » : « Qui regarde ? » à l'ouverture", etat_page(pg)["quiOuvert"])
    n0 = etat["chargements"]
    pg.click('#qui-regarde [data-pf="parent"]'); pg.wait_for_timeout(1500)
    e = etat_page(pg)
    verifier("même profil choisi : fermé sans rechargement", not e["quiOuvert"] and etat["chargements"] == n0, (e, etat["chargements"]))
    pg.reload(); pg.wait_for_timeout(3000)
    verifier("rechargement dans la même ouverture : pas redemandé", not etat_page(pg)["quiOuvert"])
    c.close()
    # d. défaut (aucun réglage) : comme avant
    c, J, etat = contexte(nav, {"qui": "parent", "profil": "parent"}, False)
    pg = c.new_page(); pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_timeout(3500)
    e = etat_page(pg)
    verifier("sans réglage : dernier profil, rien demandé, rien envoyé", e["qui"] == "parent" and not e["quiOuvert"] and not etat["posts"], (e, etat["posts"]))
    # e. le réglage : Réglages › Profils › À l'ouverture de cet appareil
    pg.evaluate("()=>window.profilsGerer()"); pg.wait_for_timeout(1500)
    lib = pg.text_content("#pf-ouv-lib") or ""
    verifier("ligne « À l'ouverture de cet appareil » : « Le dernier profil utilisé »", lib.strip() == "Le dernier profil utilisé", lib)
    pg.click("#pf-gerer [data-ouv]"); pg.wait_for_timeout(800)
    choix = pg.evaluate("()=>[...document.querySelectorAll('#pf-ouv [data-ouv-v]')].map(b=>[b.dataset.ouvV,b.getAttribute('aria-checked'),Math.round(b.getBoundingClientRect().height)])")
    verifier("choix : dernier utilisé (coché), demander, chaque profil ; cibles de 44 px et plus",
             [x[0] for x in choix][:2] == ["", "demander"] and "enfants" in [x[0] for x in choix] and choix[0][1] == "true" and all(x[2] >= 44 for x in choix), choix)
    pg.click('#pf-ouv [data-ouv-v="enfants"]'); pg.wait_for_timeout(1200)
    verifier("choix gardé sur l'appareil seulement (rien envoyé)", pg.evaluate("()=>localStorage.getItem('qui-ouverture')") == "enfants" and not etat["posts"], etat["posts"])
    lib = pg.text_content("#pf-ouv-lib") or ""
    verifier("la ligne dit « Enfants »", lib.strip() == "Enfants", lib)
    verifier("garde-fous", not J.controle(), J.controle())
    c.close()
    nav.close()
print("pwa-enfants (%s) : %d souci(s)" % (MOTEUR, len(SOUCIS)))
sys.exit(1 if SOUCIS else 0)
