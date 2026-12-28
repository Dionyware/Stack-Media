#!/usr/bin/env python3
"""Vague 3, lot 4 (26/12) : édition et langue du film possédé lisibles sous le titre de la fiche, AFFICHAGE SEUL.
Préférences de jmorin : IMAX de préférence, version longue par défaut ; VO sous-titrée (prise de vues réelles), VF (film français),
japonais sous-titré (animé), VF et VO (dessin animé). La langue vient des pistes MESURÉES, jamais d'un nom de fichier.
Essai HORS LIGNE, sans requête ni donnée réelle. Usage : python3 -I pwa-vague3-reperes-tests.py [DOSSIER_APP]"""
import os, re, sys, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
os.environ.setdefault("PISTES_AUDIO", "/nonexistent/pistes-audio.json")


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


import regarder as R, versions_lib as VL
E, L = R.edition_fiche, R.langue_fiche
verifier("IMAX dit tel quel", E("IMAX", 150, 150) == "IMAX")
verifier("version longue d'après le nom", E(R.edition({"edition": "Version longue", "nom": "Film.2016.EXTENDED.2160p"}), 180, 150) == "Version longue")
verifier("version longue d'après la durée (nom muet, 12 min de plus)", E("", 179, 150) == "Version longue" and E("", 155, 150) == "")
verifier("« à vérifier » quand la durée est celle de la version cinéma", E("Version longue (Extended)", 151, 150) == "Version longue (à vérifier)")
verifier("Director's Cut gardé, version cinéma explicite gardée, le reste tu", E("Director's Cut", 0, 0) == "Director's Cut" and E("Version cinéma", 0, 0) == "Version cinéma" and E("Remasterisée", 0, 0) == "")
cat = VL.categorie
verifier("film étranger, VO anglaise et sous-titres FR : conforme", L(["eng"], ["fre"], cat("eng", ["Drama"])) == ("conforme", "VO anglaise sous-titrée, comme tu préfères"))
verifier("film étranger en VF seule : dit, avec la règle, sans bouton", L(["fre"], [], cat("eng", ["Action"])) == ("hors", "VF seule ; tu préfères la VO sous-titrée"))
verifier("film français en VF : conforme", L(["fre"], [], cat("fre", ["Comedy"])) == ("conforme", "En français, comme tu préfères"))
verifier("animé en VF seule : la règle du japonais sous-titré", L(["fre"], [], cat("jpn", ["Animation"])) == ("hors", "VF seule ; pour un animé, tu préfères le japonais sous-titré"))
verifier("animé en japonais sous-titré : conforme", L(["jpn", "fre"], ["fre"], cat("jpn", ["Animation"]))[1] == "Japonais sous-titré, comme tu préfères")
verifier("dessin animé MULTi : conforme", L(["fre", "eng"], [], cat("eng", ["Animation", "Family"])) == ("conforme", "VF et VO, comme tu préfères"))
verifier("pistes non mesurées : aucune phrase", L([], ["fre"], "vo") == ("", "") and L(["und", "zxx"], [], "vo") == ("", ""))

# ---------------------------------------------------------------- reperes_fiche : mesures d'abord, mediaInfo ensuite, rien sinon
FILM = {"titre": {"movieFile": {"mediaInfo": {"runTime": "2:59:00"}}}, "duree": 150, "orig": "eng", "genres": ["Drama"],
        "actuelles": [{"edition": "", "nom": "Film.2016.2160p", "reel": True, "langues_audio": ["fre"], "sous_titres": ["fre"]}]}
sys.modules["versions"] = types.SimpleNamespace(cible=lambda g, t: FILM)
sys.modules["versions_lib"] = VL
sys.modules["son_lib"] = types.SimpleNamespace(_index=lambda: {7: {"pistes": [["truehd", "eng"], ["ac3", "fre"]]}})
r = R.reperes_fiche(7)
verifier("pistes mesurées par la station d'abord ; longue d'après la durée", r == {"edition": "Version longue", "langue": "VO anglaise sous-titrée, comme tu préfères", "langue_niveau": "conforme"}, r)
r = R.reperes_fiche(8)
verifier("sans mesure de la station : mediaInfo du fichier", r["langue"] == "VF seule ; tu préfères la VO sous-titrée", r)
FILM["actuelles"][0]["reel"] = False
verifier("ni mesure ni mediaInfo : aucune phrase (jamais d'après le nom)", R.reperes_fiche(8)["langue"] == "")
FILM["actuelles"] = []
verifier("film sans fichier : rien", R.reperes_fiche(8) == {})

# ---------------------------------------------------------------- serveur et page
p, po = open(os.path.join(APP, "page.html"), encoding="utf-8").read(), open(os.path.join(APP, "portail.py"), encoding="utf-8").read()
verifier("portail : repères pour un film possédé seulement, jamais pour Enfants", 'genre == "movie" and s.get("code") == "bib" and profil != "enfants" and not (f_ and f_.enfant(profil))' in po
         and 'sortie["reperes"] = r_.reperes_fiche(tmdb)' in po)
verifier("page : une ligne sous le titre, dans le gabarit (aucun observateur)", 'id="f-edlang"' in p and "(f.reperes||{})" in p and 'profil!=="enfants"' in p and "body.enfants .f-edlang{display:none}" in p)
verifier("page : aucun bouton dans la ligne", not re.search(r'id="f-edlang">[^`]*<button', p))
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
