#!/usr/bin/env python3
"""donnees_essai.py (essais-donnees-20261227) : données d'ESSAI versionnées des séries qui lisaient seulement les vraies données de la station.

Règle : les vraies données sont lues quand elles sont là (racine = MEDIA_STACK_RACINE, sinon l'arbre de l'essai) : le passage de nuit en
production garde son comportement. Les données d'essai (scripts/tests/donnees/, extraits anonymisés) ne servent que si les vraies sont
absentes (arbre de travail), ou si ESSAIS_DONNEES_ESSAI=1 (pour essayer l'extrait lui-même en production).

Catalogue de la recherche par critères : racine temporaire fabriquée depuis donnees/catalogue/catalogue.json, avec la même disposition que
la station (config/demandes/data/fonctions/fiches, intelligence/recherche/index.json, catalogue-criteres.json, config/radarr/radarr.db,
config/sonarr/sonarr.db). Profils : « parent » et « adulte2 » dans l'extrait (prénoms génériques, comme le kit public)."""
import atexit, json, os, shutil, sqlite3, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PILE_ARBRE = os.path.dirname(os.path.dirname(ICI))
DONNEES = os.path.join(ICI, "donnees")
PROFILS_REELS = ("parent", "camille")
PROFILS_ESSAI = ("parent", "adulte2")
_cache = {}


def racine_donnees(pile=None):
    """Où lire les vraies données : MEDIA_STACK_RACINE, sinon l'arbre de l'essai."""
    return os.environ.get("MEDIA_STACK_RACINE") or pile or PILE_ARBRE


def force_essai():
    return os.environ.get("ESSAIS_DONNEES_ESSAI") == "1"


def catalogue_reel(racine):
    return os.path.isfile(os.path.join(racine, "config/demandes/data/fonctions/fiches/index.json"))


def _fabriquer_racine():
    if "racine" in _cache:
        return _cache["racine"]
    src = json.load(open(os.path.join(DONNEES, "catalogue", "catalogue.json"), encoding="utf-8"))
    r = tempfile.mkdtemp(prefix="essai-catalogue-")
    atexit.register(shutil.rmtree, r, True)
    data = os.path.join(r, "config/demandes/data")
    os.makedirs(os.path.join(data, "fonctions/fiches"))
    os.makedirs(os.path.join(data, "intelligence/recherche"))
    os.makedirs(os.path.join(r, "config/radarr"))
    os.makedirs(os.path.join(r, "config/sonarr"))
    idx = src["fiches_index"]
    json.dump({"cles": [x["cle"] for x in idx], "titres": idx}, open(os.path.join(data, "fonctions/fiches/index.json"), "w", encoding="utf-8"))
    for cle, f in src["fiches"].items():
        json.dump(dict(f, cle=cle), open(os.path.join(data, "fonctions/fiches/%s.json" % cle), "w", encoding="utf-8"))
    json.dump(src["recherche"], open(os.path.join(data, "intelligence/recherche/index.json"), "w", encoding="utf-8"))
    c = sqlite3.connect(os.path.join(r, "config/radarr/radarr.db"))
    c.execute("create table MovieMetadata (TmdbId integer, Ratings text, OriginalLanguage integer, Studio text, CollectionTitle text, Keywords text)")
    c.executemany("insert into MovieMetadata values (?,?,?,?,?,?)", src["radarr"])
    c.commit(); c.close()
    c = sqlite3.connect(os.path.join(r, "config/sonarr/sonarr.db"))
    c.execute("create table Series (TmdbId integer, Ratings text, OriginalLanguage integer, Seasons text, Network text, Overview text)")
    c.executemany("insert into Series values (?,?,?,?,?,?)", src["sonarr"])
    c.commit(); c.close()
    # catalogue-criteres.json, comme le passage de nuit (criteres.py --appliquer) l'écrit en production
    import importlib.util                 # module privé : ne prend pas la place de « criteres » dans sys.modules
    sp = importlib.util.spec_from_file_location("_criteres_essai", os.path.join(PILE_ARBRE, "scripts", "intelligence", "criteres.py"))
    C = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(C)
    json.dump(C.construire_catalogue(r), open(os.path.join(data, "intelligence/recherche/catalogue-criteres.json"), "w", encoding="utf-8"))
    _cache["racine"] = r
    return r


def racine_catalogue(pile=None):
    """-> (racine, essai) : racine où construire le catalogue des critères ; essai=True si c'est l'extrait versionné."""
    r = racine_donnees(pile)
    if catalogue_reel(r) and not force_essai():
        return r, False
    return _fabriquer_racine(), True


def profils(essai):
    """(profil principal, second adulte) à utiliser avec ce catalogue."""
    return PROFILS_ESSAI if essai else PROFILS_REELS


def catalogue_criteres(pile=None):
    """-> (chemin de catalogue-criteres.json, essai) : celui de la station s'il existe, sinon celui de l'extrait."""
    r = racine_donnees(pile)
    f = os.path.join(r, "config/demandes/data/intelligence/recherche/catalogue-criteres.json")
    if os.path.isfile(f) and not force_essai():
        return f, False
    return os.path.join(_fabriquer_racine(), "config/demandes/data/intelligence/recherche/catalogue-criteres.json"), True
