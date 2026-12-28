#!/usr/bin/env python3
"""profil-vf-20261228 : film dont toutes les pistes sont étiquetées français, langue inconnue pour Bazarr. Hors ligne."""
import importlib.util, os, sys
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("p", os.path.join(ICI, "bazarr-profil-audio.py"))
p = importlib.util.module_from_spec(sp); sp.loader.exec_module(p)
ko = 0


def film(langues, pistes=None, original="English"):
    """Profil voulu pour un film sans langue connue de Bazarr ; pistes : langues entendues (confiance haute) ou None."""
    m = {"id": 1, "originalLanguage": {"name": original}, "genres": [],
         "movieFile": {"path": "/x.mkv", "size": 9, "mediaInfo": {"audioLanguages": langues}}}
    p.arr, p.cle = lambda *a: [m], lambda *a: "k"
    etat = {"/x.mkv": {"taille": 9, "pistes": [{"n": i, "langue": l, "confiance": "haute"} for i, l in enumerate(pistes)]}} if pistes else {}
    r, fr, an = p.pistes_films(etat)
    return p.cible([], r[1][0], 1 in fr, 1 in an, False, False, r[1][1])


def verif(nom, ok):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom)


verif("piste étiquetée français : VF", film("fre") == p.P_VF)
verif("deux pistes françaises : VF", film("fre/fre") == p.P_VF)
verif("français + piste sans étiquette : VO, comme avant", film("fre/und") == p.P_VO)
verif("sans étiquette : VO, comme avant", film("und") == p.P_VO and film("") == p.P_VO)
verif("français + anglais : VO, comme avant", film("fre/eng") == p.P_VO)
verif("étiquette française contredite à l'écoute : VO", film("fre", ["eng"]) == p.P_VO)
verif("production française : rien à chercher", film("fre", None, "French") == p.P_RIEN)
sys.exit(1 if ko else 0)
