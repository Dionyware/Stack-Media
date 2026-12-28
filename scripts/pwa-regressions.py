#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pwa-regressions.py : garde-fou (libellés des rubriques sans compteur ni liste : « Avant (2) » → « Avant » ; « Audio : … », liste repliée selon le nombre de langues, ignorée)
 contre les régressions d'affichage (26/12/2026). LECTURE SEULE : garde-fous de pwa_essai_commun, rien vers la box.
Ouvre des fiches comme un toucher depuis l'accueil (window.ouvrirFiche, pas de lien direct) et les écrans principaux, puis vérifie :
  1. l'écran est au repos : plus aucune modification en boucle (une réécriture permanente empêche les rangements de se faire, panne du 25/12 au soir) ;
  2. les repères et boutons présents dans la référence sont toujours là ;
  3. aucune erreur JavaScript.
vague3-20261226 (lot 1) : lancé aussi chaque nuit par pwa-garde-nuit.py (après pwa-qualite garde). Écrans ajoutés, comparés à des repères FIXES
(la référence enregistrée ne change pas) : la série en cours Fool Night (fiche du défaut du 25/12, « Choisir la version » disparu), le profil
Enfants sur un dessin animé (repères attendus, et entrée des versions interdite) et l'écran Sorties (titre, compte, Séance de la semaine).
usage : venv-playwright/bin/python pwa-regressions.py --verifier | --reference     (--reference : enregistre ce qui est à l'écran comme attendu)
vague4-20261227 : un repère qui dépend des DONNÉES (rayon « Du même réalisateur » #mr-…, rayon « Dans la même saga » #ms-…) n'est exigé que si sa
route renvoie des éléments pour ce titre au moment de l'essai ; sinon il est noté « absent, sans données » en information (le rayon réalisateur
retire volontairement les titres déjà dans la saga : Spider-Man: Far From Home n'en a plus depuis que la saga est complète). Référence inchangée.
code 0 : rien à signaler ; 1 : régression."""
import json, os, re, sys, urllib.parse, urllib.request
sys.path.insert(0, "/srv/media-stack/scripts")
import pwa_essai_commun as C
try:
    from playwright.sync_api import sync_playwright
except ImportError:          # essais unitaires hors du venv-playwright : seules les règles pures servent
    sync_playwright = None

B = os.environ.get("PWA_BASE", "http://127.0.0.1:8480")
COPIE = os.environ.get("PWA_COPIE", "")      # dossier d'une copie de travail : page et scripts servis depuis elle, données du service
SEULE = os.environ.get("PWA_RAPIDE", "")     # « 1 » : Chromium 390 seulement
REF = "/srv/media-stack/scripts/tests/pwa-regressions-reference.json"
FICHES = (("film", "movie", 438631), ("film à plusieurs versions", "movie", 429617), ("série", "tv", 1396), ("série à plusieurs versions", "tv", 46260), ("film pas chez soi", "movie", 429))
VUES = ("accueil", "mediatheque", "calendrier", "ma-liste", "collections", "bilan", "demandes")
REPOS_MAX = 6          # modifications tolérées en 2,5 s une fois l'écran posé (une boucle en fait 40 et plus)
OBS = """s=>{const c=document.querySelector(s);window.__n=0;window.__q={};if(window.__o)window.__o.disconnect();if(!c)return false;
 window.__o=new MutationObserver(L=>{for(const r of L){window.__n++;const t=r.target,k=(t.id?'#'+t.id:t.tagName+'.'+(t.getAttribute&&t.getAttribute('class')||'')).slice(0,60);window.__q[k]=(window.__q[k]||0)+1}});
 window.__o.observe(c,{childList:true,subtree:true,characterData:true});return true}"""
REPERES = """()=>{const f=document.querySelector('#fiche[open]');if(!f)return null;const o=new Set();
 f.querySelectorAll('details>summary').forEach(x=>{const b=x.querySelector('b,h3,h4,.d-lib');{const t=((b||x).childNodes[0].textContent||'').split(':')[0].replace(/\\s*\\(\\d+\\)\\s*$/,'').trim().slice(0,30);if(!/^(Audio|Sous-titres)$/.test(t))o.add('rubrique : '+t)}});
 f.querySelectorAll('[id]').forEach(x=>{if(/^(vi-|d-plus-opt|d-principal|vu-ligne|ms-bloc|mr-|tel-film|f-options|se-)/.test(x.id)&&!/\\d/.test(x.id))o.add('bloc : #'+x.id)});
 if(f.querySelector('.d-plus-ep'))o.add('menu des épisodes');if(f.querySelector('[data-vx-ouvrir]'))o.add('entrée des versions');if(f.querySelector('[data-a="partager"]'))o.add('partager');
 return [...o].filter(x=>x.length>12).sort()}"""


COURS = "série en cours"         # choisies à chaque passage dans « Reprendre » : elles changent, donc comparées à un minimum fixe et non à la référence
MINIMUM = ("menu des épisodes", "entrée des versions", "bloc : #f-options", "bloc : #vu-ligne", "bloc : #d-principal")
# vague3-20261226 (lot 1) : toujours essayée, même sortie de « Reprendre » (son état change à chaque épisode vu : comparée au MINIMUM)
SUIVIE = ("%s « Fool Night »" % COURS, "tv", 326247)
# profil Enfants (localStorage et cookie « profil », comme pwa-qualite) : repères attendus, et repères réservés aux grands qui ne doivent pas y être
ENFANTS = (("Enfants : dessin animé « Toy Story »", "movie", 862),)
ENFANTS_MINIMUM = ("bloc : #d-principal", "bloc : #vi-une")                 # bouton principal et affiche (relevé du 26/12 à 14:25)
ENFANTS_INTERDITS = ("entrée des versions", "bloc : #d-plus-opt")            # « Choisir la version » et « Plus d'options » : réservés aux grands
# écrans dont le contenu est vérifié (sélecteurs dans #vue-<vue>) ; « calendrier » est l'écran Sorties
VUES_REPERES = {"calendrier": (("titre « Sorties »", "#so-titre"), ("compte des sorties", "#so-compte"), ("lien Séance de la semaine", ".so-seance"))}
# vague4-20261227 : repères dont la présence dépend des données du moment -> (route, nombre d'éléments qui font afficher le bloc, seuil)
# (mêmes filtres que la page : ce_soir.js garde les éléments avec tmdb et titre ; memesaga.js n'affiche la saga qu'à partir de 2 films)
DONNEES = (("bloc : #mr-", "/w/meme-realisateur?type={type}&tmdb={tmdb}", lambda d: len([x for x in d.get("items") or [] if isinstance(x, dict) and str(x.get("tmdb") or "").isdigit() and int(x["tmdb"]) and x.get("titre")]), 1),
           ("bloc : #ms-", "/w/meme-saga?tmdb={tmdb}", lambda d: len([x for x in d.get("films") or [] if isinstance(x, dict) and str(x.get("tmdb") or "").isdigit() and int(x["tmdb"])]), 2))


def lire_route(route):
    q = urllib.request.Request(B + route, headers={"X-Essai-Navigateur": "1", "X-Profil": "parent"})
    return json.loads(urllib.request.urlopen(q, timeout=60).read())


def exige(repere, genre, tmdb, lire=lire_route, memo=None):
    """Le repère de la référence doit-il être à l'écran ? True si oui ; False s'il dépend des données et que sa route ne renvoie rien d'assez
    pour ce titre (« absent, sans données »). Route illisible ou réponse inattendue : exigé (prudence, la garde reste rouge)."""
    for debut, modele, compte, seuil in DONNEES:
        if not repere.startswith(debut):
            continue
        if not genre or not tmdb:
            return True
        route = modele.format(type=genre, tmdb=int(tmdb))
        memo = {} if memo is None else memo
        try:
            if route not in memo:
                memo[route] = lire(route)
            d = memo[route]
            return compte(d) >= seuil if isinstance(d, dict) else True
        except Exception:
            return True
    return True


def fiche_de(cle):
    """« film à plusieurs versions · chromium 390 » -> ("movie", 429617) d'après FICHES ; (None, None) si l'écran n'est pas une fiche fixe."""
    nom = cle.split(" · ")[0]
    for n, g, t in FICHES:
        if n == nom:
            return g, t
    return None, None


def comparer(ref, vu, lire=lire_route, seule=False):
    """Référence contre écran -> (soucis, notes). Les repères dépendant des données absents, sans données pour le titre, vont dans notes."""
    soucis, notes, memo = [], [], {}
    for k, L in ref.items():
        if seule and "chromium 390" not in k:
            continue
        g, t = fiche_de(k)
        m, sd = [], []
        for x in L:
            if x in vu.get(k, []):
                continue
            (m if exige(x, g, t, lire, memo) else sd).append(x)
        if m:
            soucis.append("%s : disparu : %s" % (k, ", ".join(m)))
        if sd:
            notes.append("%s : absent, sans données : %s" % (k, ", ".join(sd)))
    return soucis, notes


def en_cours(n=2):
    """Séries à reprendre du moment (bloc « Épisode suivant », absent des fiches fixes : boucle vue le 26/12)."""
    q = urllib.request.Request(B + "/w/accueil", headers={"X-Essai-Navigateur": "1", "X-Profil": "parent"})
    d = json.loads(urllib.request.urlopen(q, timeout=60).read())
    return tuple(("%s « %s »" % (COURS, x.get("titre") or x["tmdb"]), "tv", x["tmdb"]) for x in d.get("reprendre") or []
                 if x.get("type") == "tv" and x.get("tmdb") and x["tmdb"] != SUIVIE[2])[:n]


def copie(route):
    p = urllib.parse.urlsplit(route.request.url).path
    if p in ("/", "/index.html"):
        return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=open(COPIE + "/page.html", encoding="utf-8").read())
    m = re.match(r"^/([a-z_]+\.js)$", p)
    if m and os.path.exists(COPIE + "/" + m.group(1)):
        return route.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=open(COPIE + "/" + m.group(1), encoding="utf-8").read())
    return route.fallback()


def ecrans(cours=()):
    """(nom, genre, tmdb ou vue, profil) de chaque écran d'un passage, dans l'ordre."""
    return ([(n, g, t, "parent") for n, g, t in FICHES + (SUIVIE,) + tuple(cours)] + [(n, g, t, "enfants") for n, g, t in ENFANTS]
            + [("écran " + v, None, v, "parent") for v in VUES])


def passe():
    vu, soucis = {}, []
    try:
        cours = en_cours()
    except Exception as e:
        cours, soucis = (), ["séries en cours illisibles : %s" % type(e).__name__]
    if not cours:
        print("  note : aucune série en cours à essayer")
    if sync_playwright is None:
        raise SystemExit("playwright absent : lancer avec outils/venv-playwright/bin/python")
    with sync_playwright() as p:
        for moteur, larg in (("chromium", 390), ("webkit", 390), ("chromium", 1440))[:1 if SEULE else 3]:
            nav = p.webkit.launch() if moteur == "webkit" else p.chromium.launch(args=["--no-sandbox"])
            for nom, genre, tmdb, profil in ecrans(cours):
                cle = "%s · %s %d" % (nom, moteur, larg)
                c, J = C.nouveau_contexte(nav, moteur, larg, "sombre", profil=profil, base=B)   # chaine-page-20261228 : PWA_BASE respecté partout (essai contre une copie servie à part)
                if profil != "parent":
                    c.add_cookies([{"name": "profil", "value": profil, "url": B}])
                if COPIE:
                    c.route("**/*", copie)
                pg = c.new_page()
                err = []
                pg.on("pageerror", lambda e: err.append(str(e)[:200]))
                try:
                    pg.goto(B + "/", wait_until="domcontentloaded")
                    pg.wait_for_timeout(3500)
                    if genre:
                        pg.evaluate("([g,t])=>window.ouvrirFiche({type:g,tmdb:t,titre:''})", [genre, tmdb])
                        pg.wait_for_selector("#fiche[open] #f-titre", timeout=30000)
                    elif tmdb != "accueil":
                        pg.evaluate("v=>window.montrerVue(v)", tmdb)
                    pg.wait_for_timeout(6000)
                    if not pg.evaluate(OBS, "#f-corps" if genre else "#vue-" + tmdb):
                        soucis.append(cle + " : écran introuvable")
                        continue
                    pg.wait_for_timeout(2500)
                    n, q = pg.evaluate("()=>[window.__n,Object.entries(window.__q).sort((a,b)=>b[1]-a[1]).slice(0,3)]")
                    if n > REPOS_MAX:
                        soucis.append("%s : jamais au repos, %d modifications en 2,5 s, surtout %s" % (cle, n, q))
                    if genre:
                        R = pg.evaluate(REPERES) or []
                        if profil == "enfants":
                            m, x = [r for r in ENFANTS_MINIMUM if r not in R], [r for r in ENFANTS_INTERDITS if r in R]
                            if m:
                                soucis.append("%s : manque : %s" % (cle, ", ".join(m)))
                            if x:
                                soucis.append("%s : interdit au profil Enfants : %s" % (cle, ", ".join(x)))
                        elif nom.startswith(COURS):
                            m = [x for x in MINIMUM if x not in R]
                            if m:
                                soucis.append("%s : manque : %s" % (cle, ", ".join(m)))
                        else:
                            vu[cle] = R
                    elif tmdb in VUES_REPERES:
                        m = [lib for lib, sel in VUES_REPERES[tmdb] if not pg.query_selector("#vue-%s %s" % (tmdb, sel))]
                        if m:
                            soucis.append("%s : manque : %s" % (cle, ", ".join(m)))
                    soucis += ["%s : erreur JavaScript %s" % (cle, e) for e in err]
                    soucis += ["%s : garde-fou %s" % (cle, e) for e in J.controle()]
                except Exception as e:
                    soucis.append("%s : %s" % (cle, str(e).splitlines()[0][:200]))
                finally:
                    c.close()
            nav.close()
    return vu, soucis


def main():
    mode = sys.argv[1] if len(sys.argv) == 2 else ""
    if mode not in ("--verifier", "--reference"):
        print(__doc__)
        return 2
    vu, soucis = passe()
    if mode == "--reference":
        if not soucis:
            json.dump(vu, open(REF, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    else:
        try:
            ref = json.load(open(REF, encoding="utf-8"))
        except (OSError, ValueError):
            ref, soucis = {}, soucis + ["référence absente ou illisible : " + REF]
        s_, notes = comparer(ref, vu, seule=bool(SEULE))
        soucis += s_
        for n in notes:
            print("  note : " + n)
    for s in soucis:
        print("  RÉGRESSION " + s)
    print("pwa-regressions : %d écran(s) et des séries en cours, %d souci(s)%s" % ((1 if SEULE else 3) * len(ecrans()), len(soucis), " ; référence écrite" if mode == "--reference" and not soucis else ""))
    return 1 if soucis else 0


if __name__ == "__main__":
    sys.exit(main())
