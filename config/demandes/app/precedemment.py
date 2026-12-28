# -*- coding: utf-8 -*-
"""precedemment : « Précédemment dans… » sur la fiche d'une série en cours (vague 4, 27/12/2026, idée n°2 de l'étude Lumière).

GET /w/precedemment?tmdb=N        (auth web, lecture seule)
  -> {ok, present, jusqu_a "S02E04", rappel, suivants[{ep "S02E05", texte}]}   present=false : rien à montrer.

Source : /data/fonctions/precedemment.json, écrit chaque nuit par scripts/fonctions/precedemment.py (texte généré par le modèle LOCAL à partir
des seuls épisodes vus ; rien ne sort de la station). Cette route ne calcule rien, ne contacte aucun modèle ni aucun service, n'écrit rien.
Profil Enfants : jamais de texte. Fichier absent ou illisible : present=false."""
import json, os, re, sys

DATA = os.environ.get("REPERES_DATA", "/data")
FICHIER = os.environ.get("PRECEDEMMENT_FICHIER", os.path.join(DATA, "fonctions", "precedemment.json"))
EP = re.compile(r"S(\d{1,3})E(\d{1,3})")


def vue(tmdb, profil):
    vide = {"ok": True, "present": False}
    if profil == "enfants":
        return vide
    try:
        with open(FICHIER, encoding="utf-8") as f:
            d = json.load(f)
        s = (d.get("series") or {}).get(str(int(tmdb))) or {}
        p = (s.get("profils") or {}).get(profil) or {}
        rappel, jusqua = p.get("rappel"), p.get("jusqu_a")
        if not isinstance(rappel, str) or not rappel.strip() or not isinstance(jusqua, str) or not EP.fullmatch(jusqua):
            return vide
        # synopsis : seulement les épisodes APRÈS le dernier vu (le fichier ne contient que ceux-là ; revérifié ici), dans l'ordre
        a = tuple(int(x) for x in EP.fullmatch(jusqua).groups())
        suiv = []
        for k, t in sorted((s.get("synopsis") or {}).items()):
            m = EP.fullmatch(k)
            if m and isinstance(t, str) and t.strip() and tuple(int(x) for x in m.groups()) > a:
                suiv.append({"ep": k, "texte": t.strip()})
        return {"ok": True, "present": True, "jusqu_a": jusqua, "rappel": rappel.strip(), "suivants": suiv[:2]}
    except (OSError, ValueError, TypeError, AttributeError):
        return vide


def route(h, meth, chemin):
    if chemin != "/w/precedemment" or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    if not str(q.get("tmdb", "")).isdigit():
        h.envoyer(400, {"ok": False, "message": "tmdb=<identifiant>"})
        return True
    f_ = sys.modules.get("foyer")
    profil = (f_.qui() if f_ else None) or "parent"
    h.envoyer(200, vue(int(q["tmdb"]), profil))
    return True
