# -*- coding: utf-8 -*-
"""fiche_complete (fiches-completes-20261228) : complète la fiche d'un titre PRÉSENT avec ce que la station sait déjà. Stdlib, aucune requête.

La base en ligne (par Ombi) reste la première source ; ce module ne remplit que les champs vides ou illisibles :
  - Radarr / Sonarr, liste déjà en mémoire (dispo.titres_arr) : âge conseillé, durée, bande-annonce, résumé, note, saga, genres ;
  - fonctions/fiches/<cle>.json (calcul local, quatre fois par jour) : réalisation, distribution, rôles, durée, genres ;
  - images_loc : affiche et fond de la station.
La classification sert à l'AFFICHAGE seulement : le filtre du profil Enfants garde ses propres règles (portail, filtre_enfants)."""
import json, os, re, unicodedata

DOSSIER = os.environ.get("FONCTIONS_DOSSIER", "/data/fonctions")
RESUME_MAX = 1200
NON_LATIN = re.compile(r"[\u0370-\u1cff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
LATIN = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]")
# affichage en mots ; un nombre reste un nombre (la page ajoute « ans »)
AGES = {"u": "Tous publics", "tp": "Tous publics", "al": "Tous publics", "0+": "Tous publics", "g": "Tous publics", "tv-g": "Tous publics", "tv-y": "Tous publics",
        "tv-y7": "7", "tv-y7-fv": "7", "pg": "Accord parental", "tv-pg": "Accord parental", "pg-13": "13", "tv-14": "14", "tv-ma": "17", "r": "17", "nc-17": "18"}
GENRES = {"science fiction": "science-fiction", "comedy": "comédie", "adventure": "aventure", "family": "familial", "drama": "drame", "mystery": "mystère",
          "fantasy": "fantastique", "horror": "horreur", "war": "guerre", "history": "histoire", "documentary": "documentaire", "music": "musique",
          "tv movie": "téléfilm"}


def coupe(t, n):
    """Texte coupé à un mot entier, avec « … » ; inchangé s'il tient."""
    t = str(t or "").strip()
    if len(t) <= n:
        return t
    return t[:n].rsplit(None, 1)[0].rstrip(" ,;:.…") + "…"


def age(v):
    v = str(v or "").strip()
    if v.lower() in AGES:
        return AGES[v.lower()]
    m = re.fullmatch(r"-?(\d{1,2})\+?", v)
    return m.group(1) if m else ""


def _json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def locale(genre, tmdb):
    return _json(os.path.join(DOSSIER, "fiches", "%s-%d.json" % ("film" if genre == "movie" else "serie", int(tmdb))))


def _role(r):
    """Forme comparable d'un rôle : « Naruto Uzumaki (voice) » = « Uzumaki Naruto »."""
    r = unicodedata.normalize("NFKD", re.sub(r"\((?:voice|voix|uncredited|non crédité)[^)]*\)", " ", str(r or ""), flags=re.I))
    return " ".join(sorted(re.findall(r"[a-z0-9]+", r.encode("ascii", "ignore").decode().lower())))


def noms_latins(casting, roles):
    """Noms écrits en japonais, coréen… : remplacés par le nom latin connu ici pour le MÊME rôle ; sans rôle égal et unique, inchangés."""
    par = {}
    for nom, r in (roles or {}).items():
        if isinstance(nom, str) and LATIN.search(nom) and not NON_LATIN.search(nom) and _role(r):
            par.setdefault(_role(r), set()).add(nom)
    out = []
    for x in casting or []:
        if isinstance(x.get("nom"), str) and NON_LATIN.search(x["nom"]):
            c = par.get(_role(x.get("role"))) or ()
            if len(c) == 1:
                x = dict(x, nom=next(iter(c)))
        out.append(x)
    return out


def _nombre(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def completer(c, genre, tmdb, t=None, resume="", loc=None):
    """c : fiche de /w/fiche (modifiée et rendue). t : fiche Radarr/Sonarr du titre présent. resume : résumé entier de la base en ligne."""
    t = t if isinstance(t, dict) else {}
    loc = locale(genre, tmdb) if loc is None else loc
    roles = loc.get("roles") if isinstance(loc.get("roles"), dict) else {}
    r = resume or c.get("resume") or ""
    if not r.strip():
        r = t.get("overview") or ""
    c["resume"] = coupe(r, RESUME_MAX)
    titre = str(c.get("titre") or "")
    if not LATIN.search(titre) and any(x.isalpha() for x in titre):
        x = str(t.get("title") or loc.get("titre") or "")
        if LATIN.search(x) and not NON_LATIN.search(x):
            c["titre"] = x
    if not c.get("annee"):
        c["annee"] = t.get("year") or loc.get("annee")
    c["certif"] = age(c.get("certif")) or age(t.get("certification")) or age(loc.get("classification"))
    if not c.get("duree"):
        c["duree"] = int(_nombre(t.get("runtime")) or _nombre(loc.get("duree_min")))
    if not c.get("genres"):
        g = t.get("genres") or loc.get("genres") or []
        c["genres"] = list(dict.fromkeys(GENRES.get(str(x).lower(), str(x).lower()) for x in g))
    if not c.get("note"):
        c["note"] = round(_nombre(((t.get("ratings") or {}).get("tmdb") or {}).get("value")), 1)
    if not c.get("casting"):
        c["casting"] = [{"nom": n, "role": x or ""} for n, x in list(roles.items())[:8]] or [{"nom": n, "role": ""} for n in (loc.get("distribution") or [])[:8]]
    c["casting"] = noms_latins(c["casting"], roles)
    if genre == "movie":
        if not c.get("realisation"):
            c["realisation"] = list(loc.get("realisateurs") or [])[:2]
        if not c.get("saga"):
            c["saga"] = (t.get("collection") or {}).get("title") or ""
    if not (c.get("poster") and c.get("fanart")):
        try:
            import images_loc
            im = images_loc.titre(genre, tmdb)
            c["poster"] = c.get("poster") or im["affiche_g"] or im["affiche"]
            c["fanart"] = c.get("fanart") or im["paysage"]
        except Exception:
            pass
    return c
