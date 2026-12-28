# -*- coding: utf-8 -*-
"""fiches_cache (perf-chaine, 28/12/2026) : la fiche d'un titre s'ouvre sans attendre TMDb. Module de media-demandes (stdlib seule).

Avant : la première ouverture d'une fiche (et la première après 12 h ou après un redémarrage) attendait deux ou trois réponses de TMDb,
relayées par Ombi : fiche complète (110 à 860 ms) puis plateformes (100 à 130 ms). Le cache n'était qu'en mémoire.
Maintenant : ce que la fiche affiche (casting, durée, vidéos, plateformes…) est gardé dans dispo.db (table meta, clé « fiche:<genre>:<id> »,
environ 2 Ko par titre) :
  - copie de moins de 12 h : servie telle quelle ;
  - copie plus vieille mais encore admise (« _max », décidé à l'écriture) : servie tout de suite, puis relue en arrière-plan ;
  - pas de copie, ou trop vieille : lue en direct, fiche et plateformes en même temps.
Le fil de fond prépare seul les titres de la médiathèque, de Ma liste et de l'accueil, un toutes les RYTHME secondes, et refait une copie
avant qu'elle ne soit trop vieille : aucune minuterie, aucun geste ; un redémarrage de la page ne perd rien.

Ce qui bouge vite n'est JAMAIS gardé ici : présence, téléchargement, qualité du fichier et Ma liste restent lus en direct. Aucun indexeur
n'est interrogé. Coupure : FICHES_FOND=0 (plus de préparation ; les copies périmées ne sont alors plus servies, on relit en direct)."""
import collections, datetime, json, os, sys, threading, time

E = os.environ
CTX = {}
ACTIF = E.get("FICHES_FOND", "1") == "1"
FRAIS = 12 * 3600                                   # même durée que le cache en mémoire d'avant
MAX_FILM, MAX_AUTRE, MAX_PROCHE = 30 * 86400, 7 * 86400, 36 * 3600
DEPART, RYTHME, PASSE = float(E.get("FICHES_DEPART", "120")), float(E.get("FICHES_RYTHME", "3")), float(E.get("FICHES_PASSE", "3600"))
ECHEC_PAUSE = 86400                                 # un titre refusé par la source n'est retenté par le fil de fond que le lendemain
_C = threading.Condition()
_FILE = collections.OrderedDict()                   # titres ouverts avec une copie périmée : relus avant toute préparation
_ECHECS = {}


def init(ctx):
    CTX.update(ctx)
    if ACTIF:
        threading.Thread(target=fond, daemon=True, name="fiches-cache").start()


def log(m):
    CTX["log"]("fiches : " + m)


def cle_de(genre, tmdb):
    return "fiche:%s:%d" % (genre, tmdb)


# ---------------------------------------------------------------- contenu gardé
def extrait(genre, d):
    """Les seuls champs lus par la fiche, sous les mêmes noms que la réponse d'origine (80 à 180 Ko -> environ 2 Ko)."""
    e = {k: d.get(k) for k in ("tagline", "runtime", "certification", "trailer", "overview")}
    e["videos"] = {"results": [{k: v.get(k) for k in ("site", "key", "name", "type", "iso_639_1")}
                               for v in (d.get("videos") or {}).get("results") or [] if v.get("site") == "YouTube" and v.get("key")]}
    if genre == "movie":
        cr = d.get("credits") or {}
        e["credits"] = {"cast": [{"name": x.get("name"), "character": x.get("character")} for x in (cr.get("cast") or [])[:8]],
                        "crew": [{"name": x.get("name"), "job": "Director"} for x in cr.get("crew") or [] if x.get("job") == "Director"][:2]}
        e["belongsToCollection"] = {"name": (d.get("belongsToCollection") or {}).get("name")}
    else:
        e["cast"] = [{"person": x.get("person"), "character": x.get("character")} for x in (d.get("cast") or [])[:8]]
        e["network"] = {"name": (d.get("network") or {}).get("name")}
        e["seasonRequests"] = [{"seasonNumber": x.get("seasonNumber")} for x in d.get("seasonRequests") or []]
    return e


def _duree_admise(genre, tmdb, m):
    """Âge maximal d'une copie servie : un film possédé ne change plus guère ; une sortie proche ou à venir change vite."""
    a = datetime.date.today()
    dates = [CTX["dispo"].jour(m.get(k)) for k in ("sortie", "cin_fr", "vid_fr", "vid_monde", "prochain")]
    if any(d and (a - d).days <= 60 for d in dates):
        return MAX_PROCHE
    return MAX_FILM if genre == "movie" and (genre, tmdb) in possedes() else MAX_AUTRE


def possedes():
    s = set()
    for genre in ("movie", "tv"):
        for t in CTX["dispo"].titres_arr(genre):
            if t.get("tmdbId") and (t.get("hasFile") if genre == "movie" else (t.get("statistics") or {}).get("episodeFileCount")):
                s.add((genre, int(t["tmdbId"])))
    return s


def calculer(genre, tmdb):
    """Lit les sources, écrit la copie -> copie. Fiche et plateformes en même temps. Lève dispo.Erreur si la fiche ne répond pas (rien n'est écrit)."""
    dispo, P, flux = CTX["dispo"], CTX["portail"], {}

    def plateformes():
        try:
            flux["v"] = P.plateformes_lues(genre, tmdb)
        except Exception as e:
            flux["e"] = type(e).__name__
    th = threading.Thread(target=plateformes, daemon=True)
    th.start()
    d = dispo.ombi(("/api/v2/Search/movie/%d" if genre == "movie" else "/api/v2/Search/tv/moviedb/%d") % tmdb) or {}
    th.join(60)
    c = {"_maj": int(time.time()), "detail": extrait(genre, d), "plateformes": flux.get("v") or []}
    if not d.get("title"):
        return c                                    # réponse vide : affichée comme avant, jamais gardée
    if genre == "movie":                            # la même réponse porte la classification et les dates : rangées ici, plus jamais attendues
        if P.certif_de(d):      # vide : certif_film demandera à Radarr
            dispo.ecrire("meta", "cert2:movie:%d" % tmdb, {"c": P.certif_de(d)})
        so = sys.modules.get("sorties")
        if so:
            dispo.ecrire("meta", "sorties:movie:%d" % tmdb, dict(so._detail_film(d), _maj=int(time.time())))
    if "v" in flux:                                 # plateformes en échec : copie non gardée, la prochaine ouverture réessaie
        c["_max"] = _duree_admise(genre, tmdb, dispo.meta(genre, tmdb) or {})
        dispo.ecrire("meta", cle_de(genre, tmdb), c)
    return c


# ---------------------------------------------------------------- lecture par la fiche
def demander(genre, tmdb):
    with _C:
        _FILE[(genre, tmdb)] = True
        _FILE.move_to_end((genre, tmdb))
        while len(_FILE) > 200:
            _FILE.popitem(last=False)
        _C.notify()


def copie(genre, tmdb):
    """-> (copie, True si elle est encore fraîche) ; (None, False) s'il faut lire en direct."""
    c = CTX["dispo"].lire("meta", cle_de(genre, tmdb), 0)
    if not isinstance(c, dict) or not isinstance(c.get("detail"), dict):
        return None, False
    age = time.time() - (c.get("_maj") or 0)
    if 0 <= age < FRAIS:
        return c, True
    return (c, False) if ACTIF and 0 <= age < (c.get("_max") or 0) else (None, False)


def prendre(genre, tmdb):
    """-> (copie, durée admise pour la méta de dispo.py, None = règle habituelle). Une copie périmée est servie et mise à relire."""
    c, frais = copie(genre, tmdb)
    if c is None:
        return calculer(genre, tmdb), None
    if not frais or CTX["dispo"].lire("meta", "%s:%d" % (genre, tmdb), CTX["dispo"].TTL_META) is None:
        if ACTIF:
            demander(genre, tmdb)
    return c, (c.get("_max") if ACTIF else None)


# ---------------------------------------------------------------- fil de fond
def a_preparer(maintenant=None):
    """Titres dont la copie manque ou approche de son âge maximal : accueil et Ma liste d'abord, puis la médiathèque."""
    t, P, dispo, voulus = maintenant or time.time(), CTX["portail"], CTX["dispo"], []
    for k, v in list(P._MEMO.items()):
        if k.startswith("vitrine:") and isinstance(v[1], dict):
            voulus += [(x.get("type"), x.get("tmdb")) for s in ("pour_toi", "bientot", "dispo") for x in v[1].get(s) or []]
    try:
        for L in P.liste_lire().values():
            voulus += [(x.get("type"), x.get("tmdb")) for x in L if isinstance(x, dict)]
    except Exception as e:
        log("Ma liste : %s" % type(e).__name__)
    voulus += sorted(possedes())
    with dispo.VERROU, dispo.db() as c:
        ages = {k: (maj, mx or 0) for k, maj, mx in c.execute("SELECT cle, maj, json_extract(json, '$._max') FROM meta WHERE cle GLOB 'fiche:*'")}
    sortie = []
    for genre, n in dict.fromkeys(voulus):
        if genre not in ("movie", "tv") or not str(n).isdigit() or int(n) <= 0 or t - _ECHECS.get((genre, int(n)), 0) < ECHEC_PAUSE:
            continue
        maj, mx = ages.get(cle_de(genre, int(n)), (0, 0))
        if t - maj > 0.7 * mx:
            sortie.append((genre, int(n)))
    return sortie


def _un(genre, tmdb):
    try:
        c = calculer(genre, tmdb)
        if "_max" in c:
            _ECHECS.pop((genre, tmdb), None)
            return True
        _ECHECS[(genre, tmdb)] = time.time()
        return True                                 # la source répond, le titre n'a rien : pas une panne
    except Exception as e:
        if "HTTP 4" in str(e):                      # titre inconnu de la source
            _ECHECS[(genre, tmdb)] = time.time()
            return True
        return False


def fond():
    prochaine, reste, faits, rates = time.time() + DEPART, [], 0, 0
    while True:
        with _C:
            if not _FILE:
                _C.wait(max(0.01, prochaine - time.time()))
            vu = _FILE.popitem(last=False)[0] if _FILE else None
        try:
            if vu:
                _un(*vu)
                continue
            if time.time() < prochaine:
                continue
            if not reste:
                reste, faits, rates = a_preparer(), 0, 0
                if not reste:
                    prochaine = time.time() + PASSE
                    continue
            ok = _un(*reste.pop(0))
            faits, rates = faits + ok, 0 if ok else rates + 1
            if rates >= 3:                          # source en panne : on n'insiste pas
                log("préparation suspendue (source injoignable), %d fiche(s) faite(s)" % faits)
                reste, prochaine = [], time.time() + PASSE
            elif not reste:
                log("préparation : %d fiche(s)" % faits)
                prochaine = time.time() + PASSE
            else:
                prochaine = time.time() + RYTHME
        except Exception as e:
            log("fond : %s" % type(e).__name__)
            reste, prochaine = [], time.time() + PASSE
