#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vague4-20261227 : règle « repère dépendant des données » de pwa-regressions.py.
Un repère #mr-… (Du même réalisateur) ou #ms-… (Dans la même saga) de la référence n'est exigé que si sa route renvoie des éléments pour le titre ;
sinon il est noté « absent, sans données » (information, pas une régression). HORS LIGNE : routes simulées, aucun navigateur, aucune requête.
Usage : python3 -I pwa-regressions-donnees-test.py"""
import importlib.util, os, sys

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(ICI, "..", "pwa-regressions.py")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ICI, ".."))
spec = importlib.util.spec_from_file_location("pwa_regressions", SCRIPT)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


APPELS = []


def faux(reponses):
    def lire(route):
        APPELS.append(route)
        v = reponses.get(route)
        if isinstance(v, Exception):
            raise v
        return v
    return lire


MR = "/w/meme-realisateur?type=movie&tmdb=429617"
MS = "/w/meme-saga?tmdb=429617"
VIDE = faux({MR: {"titre": "", "items": []}, MS: {"nom": "Spider-Man (MCU)", "films": [{"tmdb": 1}, {"tmdb": 2}, {"tmdb": 429617}]}})
PLEIN = faux({MR: {"titre": "Du même réalisateur", "items": [{"tmdb": 5, "titre": "X"}]}, MS: {"films": [{"tmdb": 429617}]}})

# ---------------------------------------------------------------- exige()
verifier("#mr-bloc sans élément : pas exigé", R.exige("bloc : #mr-bloc", "movie", 429617, VIDE) is False)
verifier("#mr-bloc avec un élément : exigé", R.exige("bloc : #mr-bloc", "movie", 429617, PLEIN) is True)
verifier("#ms-bloc avec 3 films : exigé", R.exige("bloc : #ms-bloc", "movie", 429617, VIDE) is True)
verifier("#ms-bloc avec 1 seul film (la page n'affiche rien) : pas exigé", R.exige("bloc : #ms-bloc", "movie", 429617, PLEIN) is False)
verifier("élément sans titre ou sans tmdb ignoré comme sur la page",
         R.exige("bloc : #mr-bloc", "movie", 429617, faux({MR: {"items": [{"tmdb": 5, "titre": ""}, {"tmdb": None, "titre": "Y"}]}})) is False)
verifier("route illisible : exigé (prudence)", R.exige("bloc : #mr-bloc", "movie", 429617, faux({MR: OSError("refus")})) is True)
verifier("réponse inattendue (pas un objet) : exigé", R.exige("bloc : #mr-bloc", "movie", 429617, faux({MR: ["x"]})) is True)
APPELS.clear()
verifier("repère qui ne dépend pas des données : exigé sans requête", R.exige("bloc : #vu-ligne", "movie", 429617, VIDE) is True and not APPELS)
verifier("écran inconnu (pas de tmdb) : exigé", R.exige("bloc : #mr-bloc", None, None, VIDE) is True)
verifier("série : route réalisateur avec type=tv", (APPELS.clear(), R.exige("bloc : #mr-bloc", "tv", 1396, faux({})), APPELS)[2] == ["/w/meme-realisateur?type=tv&tmdb=1396"])

# ---------------------------------------------------------------- comparer() : le cas réel du 27/12 (garde de nuit 05:46, essai 18:10)
REF = {"film à plusieurs versions · chromium 390": ["bloc : #mr-bloc", "bloc : #ms-bloc", "bloc : #vu-ligne"],
       "film à plusieurs versions · webkit 390": ["bloc : #mr-bloc", "bloc : #vu-ligne"]}
VU = {"film à plusieurs versions · chromium 390": ["bloc : #ms-bloc", "bloc : #vu-ligne"], "film à plusieurs versions · webkit 390": ["bloc : #vu-ligne"]}
APPELS.clear()
s, n = R.comparer(REF, VU, VIDE)
verifier("Far From Home sans rayon réalisateur : 0 souci", s == [], s)
verifier("… et noté « absent, sans données » pour chaque navigateur", n == ["film à plusieurs versions · chromium 390 : absent, sans données : bloc : #mr-bloc",
                                                                          "film à plusieurs versions · webkit 390 : absent, sans données : bloc : #mr-bloc"], n)
verifier("une seule requête par route pour tous les navigateurs", APPELS.count(MR) == 1, APPELS)
s, n = R.comparer(REF, VU, PLEIN)
verifier("rayon réalisateur disparu alors que la route a des éléments : régression", len(s) == 2 and all("disparu : bloc : #mr-bloc" in x for x in s) and n == [], s)
VU2 = {"film à plusieurs versions · chromium 390": ["bloc : #mr-bloc"], "film à plusieurs versions · webkit 390": ["bloc : #mr-bloc", "bloc : #vu-ligne"]}
s, n = R.comparer(REF, VU2, VIDE)
verifier("repère fixe disparu, et saga disparue alors qu'elle a des films : régressions", s == ["film à plusieurs versions · chromium 390 : disparu : bloc : #ms-bloc, bloc : #vu-ligne"], s)
s, n = R.comparer(REF, VU, VIDE, seule=True)
verifier("mode rapide : chromium 390 seulement", all("chromium 390" in x for x in s + n) and len(n) == 1, n)
verifier("fiche_de : nom de la référence -> (genre, tmdb)", R.fiche_de("film à plusieurs versions · webkit 390") == ("movie", 429617) and R.fiche_de("écran bilan · chromium 390") == (None, None))
verifier("la référence enregistrée garde #mr-bloc (non modifiée)", "bloc : #mr-bloc" in __import__("json").load(open(R.REF, encoding="utf-8")).get("film à plusieurs versions · chromium 390", []))

print("pwa-regressions-donnees : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
