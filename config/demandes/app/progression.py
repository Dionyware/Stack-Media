# -*- coding: utf-8 -*-
"""progression : arrivée en cours d'un titre, sur sa fiche (26/12/2026, demande de jmorin : « barre de progression du téléchargement sur les fiches,
par saison, par épisode, et dynamique »).

LECTURE SEULE. Aucune action : ni annulation, ni relance, ni recherche, ni choix de version. Aucun nom de fichier, de groupe, de source ou de logiciel
n'est renvoyé : seulement l'étape en mots, un pourcentage, un temps restant arrondi et des comptes d'épisodes.
Coût : la file d'attente de Radarr / Sonarr déjà gardée 5 s par dispo.file_arr (une seule lecture par genre et par 5 s, quel que soit le nombre de
fiches ouvertes) et la liste des titres déjà gardée par dispo.titres_arr (TTL 20 s, adossée à titres_demandes, TTL 60 s) : jamais de relecture
des listes complètes ici (voir TTL_TITRES dans serveur.py).
Route : GET /w/progression?type=movie|tv&tmdb=N -> {ok, type, tmdb, actif, present, film|None, saisons[], episodes[], stats[], dans_s}
  - film      : {etape, pct, texte, sous} (un film en cours d'arrivée) ;
  - saisons[] : par saison qui a au moins un épisode dans la file : {n, etape, pct, en_cours, compte{route, import, attente, bloque}, texte, sous} ;
  - episodes[]: par épisode dans la file : {eid, s, etape, pct, texte} (le numéro d'épisode est retrouvé par la page, qui a la liste de la saison) ;
  - stats[]   : par saison (hors spéciaux) : {n, arrives, total} ;
  - dans_s    : délai conseillé avant la lecture suivante (0 : rien en cours, la page s'arrête).
Appel groupé (26/12, vue Demandes et rappel de l'accueil) : GET /w/progression?ids=movie:603,tv:1396 (30 titres au plus, numéros TMDb)
  -> {ok, titres: {"movie:603": {etape, pct, texte, reste, saisons[]}}, dans_s}. Seuls les titres EN COURS sont renvoyés (absent = rien en route).
  saisons[] (séries) : {n, etape, pct, texte (« Saison 2 : 3 épisodes en route »), reste}. Même file gardée 5 s, même liste gardée : un appel
  pour tous les titres affichés, jamais un appel par titre. Les clés « movie:N » passent par le filtre Enfants commun (clé refusée : retirée).
Temps restant : celui de la file (timeleft), sinon l'heure de fin annoncée (estimatedCompletionTime), sinon le débit mesuré entre deux lectures
  de la file (mémoire du module, par téléchargement) ; masqué s'il est inconnu ou incohérent (nul, négatif, plus de 7 jours).
Étapes : attente (« En attente »), route (« En route vers chez toi »), import (« Arrivé, rangement en cours »), bloque (« Bloqué »), pret (« Prêt »).
Profil Enfants : le filtre commun (filtre_enfants.garde et .filtrer) s'applique à la sortie, comme pour toute route GET /w/*."""
import re, sys, threading, time

import trident   # trident-textes-20261229 : textes du cas « arrivé, bloqué, titre du Trident » (lecture seule)
import trident_fusion   # trident-bouton-20261229 : état de la demande « Fusionner » (lecture des états de la station)
_VERROU = threading.Lock()                          # revue 27/12 : _DEBIT et _MES partagés entre les fils du serveur

CTX = {}
ROUTE = "/w/progression"
MOTS = {"attente": "En attente", "route": "En route vers chez toi", "import": "Arrivé, rangement en cours", "bloque": "Bloqué", "pret": "Prêt"}
COURT = {"attente": "En attente", "route": "En route", "import": "Rangement en cours", "bloque": "Bloqué", "pret": "Arrivé"}
SOUS = {"attente": "La station attend une meilleure copie avant de la prendre (30 min au plus).",
        "bloque": "La station a besoin d'un coup de main pour le ranger ; il est signalé dans « En cours ».",
        "import": "Il est arrivé : la station le range, c'est l'affaire de quelques instants."}
RANG = {"route": 0, "import": 1, "attente": 2, "bloque": 3}      # étape principale d'un groupe : la plus avancée en mouvement d'abord
DELAI = {"route": 6, "import": 6, "attente": 20, "bloque": 30}
RESTE_MAX = 7 * 86400          # au-delà : incohérent, masqué
GROUPE_MAX = 30                # titres par appel groupé
_DEBIT = {}                    # (genre, downloadId) -> (instant, sizeleft, octets/s lissés) : débit mesuré entre deux lectures de la file
_MES = {}                      # genre -> (dernière lecture de la file mesurée, résultat)
_IDX = {"src": {}, "v": {}}    # (genre) -> (liste source, index tmdbId -> titre) : index refait seulement si la liste gardée change


def init(ctx):
    CTX.update(ctx or {})


def _dispo():
    return CTX.get("dispo") or sys.modules.get("dispo")


def _n(x):
    """Nombre positif ou 0 (file abîmée : texte, None, négatif)."""
    if isinstance(x, bool):
        return 0
    if isinstance(x, (int, float)) and x == x and x > 0:
        return float(x)
    return 0.0


# chaine-page-20261228 : un rangement qui n'aboutit pas n'est plus annoncé « en cours, l'affaire de quelques instants ». Constat du 28/12 : un film
# arrivé à 03:14, que la station ne pouvait pas ranger (nom de fichier non reconnu), est resté affiché « Arrivé, rangement en cours » plus de 12 h :
# la file le donnait « completed / importPending » avec un avertissement (trackedDownloadStatus) que personne ne lisait.
BLOCAGE_MIN = 30 * 60          # délai au-delà duquel un rangement avec avertissement (ou qui dure) est dit bloqué
_IMPORT_VU = {}                # downloadId -> premier instant où ce serveur l'a vu en rangement (mémoire du module)
RAISONS = (                    # message de la file (anglais, jamais renvoyé) -> raison en français
    (r"unable to parse|couldn'?t parse|unknown (movie|series)|unable to identify", "le nom du fichier n'est pas reconnu"),
    (r"no (video )?files? (were )?found|no files eligible|no audio tracks", "aucun fichier vidéo lisible n'a été trouvé"),
    (r"not an? (quality |custom format |revision )?upgrade|existing file|not a preferred", "la copie reçue n'est pas meilleure que celle déjà rangée"),
    (r"\bsample\b", "le fichier reçu n'est qu'un extrait"),
    (r"free space|not enough (disk )?space", "la place manque sur le disque"),
    (r"permission|access to the path|denied|read-only", "le dossier de rangement refuse l'écriture"),
    (r"wrong season|multi-season|unexpected(ly)? |was not found in the grabbed|episode .* not .*(found|requested)", "les épisodes reçus ne sont pas ceux attendus"),
    (r"matched to (movie|series) by id|title mismatch|found matching (movie|series) via", "le titre reçu ne correspond pas à coup sûr à la demande"),
    (r"path does not exist|not accessible|no longer exists", "le fichier reçu n'est plus à sa place"))


def raison(q):
    """[pur] Raison en français d'un rangement arrêté, d'après les messages de la file ; « » si aucun message connu (jamais le message d'origine)."""
    textes = [str(q.get("errorMessage") or "")]
    for m in q.get("statusMessages") if isinstance(q.get("statusMessages"), list) else []:
        if isinstance(m, dict):
            textes.extend(str(x) for x in (m.get("messages") if isinstance(m.get("messages"), list) else []))
    t = " ".join(textes).lower()
    for motif, phrase in RAISONS:
        if re.search(motif, t):
            return phrase
    return ""


def blocage(q, maintenant=None):
    """Ligne de la file -> None, ou {raison, depuis_s} si le rangement est arrêté :
      - état « importBlocked » / « importFailed » : tout de suite ;
      - en attente de rangement avec une ERREUR de la file (trackedDownloadStatus) : tout de suite ;
      - en attente de rangement avec un AVERTISSEMENT de la file, pris depuis plus de 30 min (heure de prise inconnue : tout de suite) ;
      - en rangement sans avertissement, mais vu ainsi par ce serveur depuis plus de 30 min.
    depuis_s : secondes depuis la prise (ou depuis la première observation), None si inconnu."""
    if not isinstance(q, dict):
        return None
    st, ts = str(q.get("status") or "").lower(), str(q.get("trackedDownloadState") or "")
    if not (ts in ("importPending", "importing", "importBlocked", "importFailed") or st == "completed"):
        return None
    now = time.time() if maintenant is None else maintenant
    f = _fin(q.get("added"), now)
    age = -f if f is not None and f <= 0 else None
    if ts in ("importBlocked", "importFailed"):
        return {"raison": raison(q), "depuis_s": age}
    tds = str(q.get("trackedDownloadStatus") or "").lower()
    if tds == "error":
        return {"raison": raison(q), "depuis_s": age}
    if tds == "warning":
        return {"raison": raison(q), "depuis_s": age} if age is None or age >= BLOCAGE_MIN else None
    k = q.get("downloadId")
    if not isinstance(k, str) or not k:
        return None
    if len(_IMPORT_VU) > 500:
        for x in [x for x, v in list(_IMPORT_VU.items()) if now - v > 7 * 86400]:
            _IMPORT_VU.pop(x, None)
    vu = _IMPORT_VU.setdefault(k, now)
    return {"raison": "", "depuis_s": int(now - vu)} if now - vu >= BLOCAGE_MIN else None


def depuis_txt(sec):
    if not isinstance(sec, (int, float)) or isinstance(sec, bool) or sec < 60:
        return ""
    if sec < 5400:
        return "depuis %d min" % round(sec / 60)
    if sec < 48 * 3600:
        return "depuis %d h" % round(sec / 3600)
    return "depuis %d jours" % round(sec / 86400)


def phrase_blocage(b, court=False):
    """{raison, depuis_s} -> « Rangement bloqué depuis 12 h : le nom du fichier n'est pas reconnu » (court : la raison et la durée seulement)."""
    d, r = depuis_txt(b.get("depuis_s")), b.get("raison") or ""
    if court:
        return ", ".join(x for x in (r or "le rangement n'aboutit pas", d) if x)
    return "Rangement bloqué" + (" " + d if d else "") + (" : " + r if r else "")


def etape(q, maintenant=None):
    """Étape en mots d'une ligne de la file (mêmes règles que etat_titre de serveur.py)."""
    st, ts = str(q.get("status") or "").lower(), str(q.get("trackedDownloadState") or "")
    if st == "delay":
        return "attente"
    if st in ("failed", "warning", "downloadclientunavailable") or ts in ("failed", "failedPending", "importBlocked", "importFailed", "ignored"):
        return "bloque"
    if blocage(q, maintenant):
        return "bloque"
    if ts in ("importPending", "importing", "imported") or st == "completed":
        return "import"
    if st in ("queued", "paused"):
        return "attente"
    return "route"


def _secondes(tl):
    if isinstance(tl, str) and re.fullmatch(r"(\d+\.)?\d+:\d\d:\d\d", tl):
        j, _, hms = tl.rpartition(".")
        h, m, s = [int(x) for x in hms.split(":")]
        return int(j or 0) * 86400 + h * 3600 + m * 60 + s
    return None


def _fin(eta, maintenant):
    """estimatedCompletionTime (« 2026-12-26T18:42:10Z ») -> secondes restantes, ou None."""
    if not isinstance(eta, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)?", eta.strip()):
        return None
    import datetime as dt
    try:
        x = dt.datetime.fromisoformat(eta.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if x.tzinfo is None:
        x = x.replace(tzinfo=dt.timezone.utc)
    return int(x.timestamp() - maintenant)


def coherent(sec):
    return sec if isinstance(sec, (int, float)) and not isinstance(sec, bool) and 0 < sec <= RESTE_MAX else None


def mesurer(genre, file_, maintenant=None):
    with _VERROU:
        return _mesurer(genre, file_, maintenant)


def _mesurer(genre, file_, maintenant=None):
    """Débit mesuré entre deux lectures de la file -> {downloadId: secondes restantes}. Mémoire du module seulement (aucune lecture en plus).
    Lissé (moitié ancien, moitié nouveau) ; rien tant qu'il n'y a pas deux lectures espacées d'au moins 4 s ; oublié après 15 min sans nouvelle."""
    m = _MES.get(genre)
    if m and m[0] is file_:                         # même lecture gardée (5 s) : rien de neuf à mesurer, même résultat
        return m[1]
    maintenant = time.time() if maintenant is None else maintenant
    vus, r = {}, {}
    for q in file_ if isinstance(file_, list) else []:
        if not isinstance(q, dict) or not isinstance(q.get("downloadId"), str) or etape(q) != "route":
            continue
        k = (genre, q["downloadId"])
        if k in vus:
            continue
        sl = _n(q.get("sizeleft"))
        vus[k] = sl
        p = _DEBIT.get(k)
        if not p or sl > p[1]:                      # première lecture, ou reprise du début : on repart
            _DEBIT[k] = (maintenant, sl, 0.0)
            continue
        v = p[2]
        if maintenant - p[0] >= 4:
            inst = (p[1] - sl) / (maintenant - p[0])
            v = inst if not p[2] else 0.5 * inst + 0.5 * p[2]
            _DEBIT[k] = (maintenant, sl, v)
        if v > 0 and sl > 0:
            r[q["downloadId"]] = int(sl / v)
    for k in [k for k, x in _DEBIT.items() if k[0] == genre and k not in vus and maintenant - x[0] > 900]:
        _DEBIT.pop(k, None)
    _MES[genre] = (file_, r)
    return r


def reste_txt(sec):
    if sec is None or sec <= 0:
        return ""
    if sec < 90:
        return "Encore moins de 2 min"
    if sec < 5400:
        return "Encore environ %d min" % round(sec / 60)
    return "Encore environ %d h %02d" % (sec // 3600, (sec % 3600) // 60)


def _lignes(file_, champ, id_):
    return [q for q in (file_ if isinstance(file_, list) else []) if isinstance(q, dict) and q.get(champ) == id_]


def groupe(lignes, mesure=None, maintenant=None):
    """Lignes de la file -> {etape, pct, reste_s, compte}. Un même téléchargement (saison complète en un seul envoi : une ligne par épisode, chacune
    avec la taille du tout) n'est compté qu'une fois dans le pourcentage."""
    if not lignes:
        return None
    vus, fait, total, reste = {}, 0.0, 0.0, None
    compte = {"route": 0, "import": 0, "attente": 0, "bloque": 0}
    bloc = None
    for q in lignes:
        e = etape(q, maintenant)
        compte[e] += 1
        if e == "bloque" and bloc is None:
            bloc = blocage(q, maintenant)
        k = q.get("downloadId") or ("ligne", q.get("id"))
        if k in vus:
            continue
        vus[k] = e
        taille, gauche = _n(q.get("size")), _n(q.get("sizeleft"))
        gauche = min(gauche, taille)
        if e == "import" and taille:
            gauche = 0.0
        fait += taille - gauche
        total += taille
        if e == "route":
            s = coherent(_secondes(q.get("timeleft")))                                   # 1. temps annoncé par la file
            if s is None:
                s = coherent(_fin(q.get("estimatedCompletionTime"), time.time() if maintenant is None else maintenant))   # 2. heure de fin annoncée
            if s is None and mesure:
                s = coherent(mesure.get(q.get("downloadId")))                            # 3. débit mesuré entre deux lectures
            if s is not None:
                reste = max(reste or 0, s)
    principale = min((e for e, n in compte.items() if n), key=lambda e: RANG[e])
    pct = int(100 * fait / total) if total else (100 if principale == "import" else 0)
    if principale == "route":
        pct = min(pct, 99)
    return {"etape": principale, "pct": max(0, min(100, pct)), "reste_s": reste, "compte": compte, "blocage": bloc if principale == "bloque" else None}


def film(lignes, present=False, mesure=None):
    g = groupe(lignes, mesure)
    if not g:
        return None
    e = g["etape"]
    sous = reste_txt(g["reste_s"]) if e == "route" else SOUS.get(e, "")
    texte = MOTS[e]
    if g.get("blocage"):      # chaine-page-20261228 : la raison et la durée, au lieu de « l'affaire de quelques instants »
        texte = phrase_blocage(g["blocage"]).split(" : ")[0]
        r = g["blocage"].get("raison")
        sous = "Il est arrivé mais n'a pas pu être rangé%s. La station a besoin d'un coup de main ; il est signalé dans Plus › Demandes." % (" : " + r if r else "")
    if present:
        sous = (sous + " · " if sous else "") + ("Ta copie actuelle reste en place." if e == "bloque" else "Ta copie actuelle reste jusqu'à son arrivée.")
    return {"etape": e, "pct": g["pct"], "texte": texte, "sous": sous}


def _ep(n):
    return "%d épisode%s" % (n, "s" if n > 1 else "")


def saison(n, lignes, stats, mesure=None):
    g = groupe(lignes, mesure)
    if not g:
        return None
    c, e = g["compte"], g["etape"]
    nb = sum(c.values())
    if e == "route":
        tete = "%s en route" % _ep(c["route"])
    elif e == "import":
        tete = "%s en rangement" % _ep(c["import"])
    elif e == "attente":
        tete = "%s en attente" % _ep(c["attente"])
    else:
        tete = "%s bloqué%s" % (_ep(c["bloque"]), "s" if c["bloque"] > 1 else "")
    autres = [("%d en rangement" % c["import"]) if c["import"] and e != "import" else "",
              ("%d en attente" % c["attente"]) if c["attente"] and e != "attente" else "",
              ("%d bloqué%s" % (c["bloque"], "s" if c["bloque"] > 1 else "")) if c["bloque"] and e != "bloque" else ""]
    st = stats.get(n)
    sous = [x for x in autres if x]
    if st and st["total"]:
        sous.insert(0, ("%s sur %d arrivé%s" % (_ep(st["arrives"]), st["total"], "s" if st["arrives"] > 1 else "")) if st["arrives"] else "aucun épisode arrivé sur %d" % st["total"])
    if e == "route" and g["reste_s"]:
        sous.append(reste_txt(g["reste_s"]).replace("Encore", "encore"))
    sous = " · ".join(sous)
    return {"n": n, "etape": e, "pct": g["pct"], "en_cours": nb, "compte": c, "texte": "Saison %d · %s" % (n, tete), "sous": sous[:1].upper() + sous[1:]}


def stats_saisons(t):
    r = {}
    for x in (t or {}).get("seasons") or []:
        if not isinstance(x, dict) or not isinstance(x.get("seasonNumber"), int) or x["seasonNumber"] <= 0:
            continue
        s = x.get("statistics") or {}
        a = int(_n(s.get("episodeFileCount")))
        tot = int(max(_n(s.get("episodeCount")), a))
        r[x["seasonNumber"]] = {"n": x["seasonNumber"], "arrives": a, "total": tot}
    return r


def _trident(genre, t, lignes, g):
    """trident-textes-20261229 : {court, detail} si ce titre du Trident est bloqué au rangement et que propositions.json en dit quelque chose, None sinon."""
    if not g or g.get("etape") != "bloque" or not isinstance(t, dict):
        return None
    ch = [t.get("path"), (t.get("movieFile") or {}).get("path") if isinstance(t.get("movieFile"), dict) else None]
    ids = [q.get("downloadId") for q in lignes]
    tr = trident.texte(genre, t.get("id"), ids, any(isinstance(c, str) and "trident" in c.lower() for c in ch), (g.get("blocage") or {}).get("depuis_s"))
    return trident_fusion.completer(tr, genre, t.get("id"), ids)   # trident-bouton-20261229 : état de la demande « Fusionner », si l'unité est installée


def calcul(genre, t, file_, mesure=None):
    """[pur] genre, titre Radarr/Sonarr (ou None), file d'attente du genre -> réponse de la route (sans type ni tmdb)."""
    if not t or not isinstance(t, dict):
        return {"ok": True, "actif": False, "present": False, "film": None, "saisons": [], "episodes": [], "stats": [], "dans_s": 0}
    if genre == "movie":
        L = _lignes(file_, "movieId", t.get("id"))
        present = bool(t.get("hasFile"))
        f = film(L, present, mesure)
        tr = _trident(genre, t, L, groupe(L, mesure)) if f else None
        if tr:      # le texte et le détail viennent de propositions.json (lecture seule) ; rien n'est fait sans jmorin
            f["texte"], f["sous"] = tr["court"], tr["detail"]
        return {"ok": True, "actif": bool(f), "present": present, "film": f, "saisons": [], "episodes": [], "stats": [],
                "dans_s": DELAI[f["etape"]] if f else 0}
    L = _lignes(file_, "seriesId", t.get("id"))
    stats = stats_saisons(t)
    par = {}
    for q in L:
        s = q.get("seasonNumber")
        if isinstance(s, int) and not isinstance(s, bool) and s >= 0:
            par.setdefault(s, []).append(q)
    saisons = [x for x in (saison(n, par[n], stats, mesure) for n in sorted(par)) if x]
    eps, vus = [], set()
    for q in L:
        eid = q.get("episodeId")
        if not isinstance(eid, int) or isinstance(eid, bool) or eid <= 0 or eid in vus:
            continue
        vus.add(eid)
        g = groupe([q])
        eps.append({"eid": eid, "s": q.get("seasonNumber") if isinstance(q.get("seasonNumber"), int) else None, "etape": g["etape"], "pct": g["pct"],
                    "texte": COURT[g["etape"]]})
    actif = bool(saisons)
    delai = min((DELAI[x["etape"]] for x in saisons), default=0)
    return {"ok": True, "actif": actif, "present": bool(stats and any(x["arrives"] for x in stats.values())), "film": None, "saisons": saisons,
            "episodes": eps, "stats": [stats[n] for n in sorted(stats)], "dans_s": delai}


def _index(d, genre):
    """tmdbId -> titre, d'après la liste déjà gardée par dispo (index refait seulement quand la liste gardée change)."""
    L = d.titres_arr(genre)
    if _IDX["src"].get(genre) is not L:
        _IDX["src"][genre] = L
        _IDX["v"][genre] = {x["tmdbId"]: x for x in (L if isinstance(L, list) else []) if isinstance(x, dict) and isinstance(x.get("tmdbId"), int)}
    return _IDX["v"][genre]


def _file(d, genre):
    return d.memo("file:" + genre, 5, lambda: d.CTX["file_attente"](genre))   # même clé et même durée que dispo.file_arr


def vue(genre, tmdb):
    d = _dispo()
    if not d:
        return {"ok": False, "message": "Suivi indisponible pour l'instant."}
    t = _index(d, genre).get(tmdb)
    if not t:
        r = calcul(genre, None, [])
    else:
        file_ = _file(d, genre)
        if file_ is None:
            return {"ok": False, "message": "Suivi indisponible pour l'instant."}
        r = calcul(genre, t, file_, mesurer(genre, file_))
    r.update(type=genre, tmdb=tmdb)
    return r


def _court(sec):
    return reste_txt(sec).replace("Encore", "encore")


def resume(genre, t, file_, mesure=None):
    """[pur] un titre de l'appel groupé -> {etape, pct, texte, reste, saisons[]} s'il est en cours, None sinon (données compactes)."""
    if not isinstance(t, dict):
        return None
    L = _lignes(file_, "movieId" if genre == "movie" else "seriesId", t.get("id"))
    g = groupe(L, mesure)
    if not g:
        return None
    e = g["etape"]
    r = {"etape": e, "pct": g["pct"], "texte": phrase_blocage(g["blocage"]) if g.get("blocage") else MOTS[e], "reste": _court(g["reste_s"]) if e == "route" else ""}
    tr = _trident(genre, t, L, g)
    if tr:
        r["trident"] = tr
    if genre == "tv":
        par = {}
        for q in L:
            s = q.get("seasonNumber")
            if isinstance(s, int) and not isinstance(s, bool) and s >= 0:
                par.setdefault(s, []).append(q)
        sa = []
        for n in sorted(par):
            x = saison(n, par[n], {}, mesure)
            if x:
                sa.append({"n": n, "etape": x["etape"], "pct": x["pct"], "texte": x["texte"].replace("Saison %d · " % n, "Saison %d : " % n),
                           "reste": _court(groupe(par[n], mesure)["reste_s"]) if x["etape"] == "route" else ""})
        r["saisons"] = sa
    return r


def groupee(ids):
    """[(genre, tmdb)] -> réponse de l'appel groupé. Une lecture gardée de la file par genre au plus, quel que soit le nombre de titres."""
    d = _dispo()
    if not d:
        return {"ok": False, "message": "Suivi indisponible pour l'instant."}
    titres, files = {}, {}
    for genre, tmdb in ids:
        t = _index(d, genre).get(tmdb)
        if not t:
            continue
        if genre not in files:
            f = _file(d, genre)
            if f is None:
                return {"ok": False, "message": "Suivi indisponible pour l'instant."}
            files[genre] = (f, mesurer(genre, f))
        x = resume(genre, t, *files[genre])
        if x:
            titres["%s:%d" % (genre, tmdb)] = x
    delai = min((DELAI[x["etape"]] for x in titres.values()), default=0)
    return {"ok": True, "titres": titres, "dans_s": delai}


def lire_ids(v):
    """« movie:603,tv:1396 » -> [(genre, tmdb)] (sans doublon, 30 au plus) ; None si illisible."""
    if not isinstance(v, str) or len(v) > 600:
        return None
    r = []
    for x in v.split(","):
        m = re.fullmatch(r"(movie|tv):([1-9]\d{0,8})", x.strip())
        if not m:
            return None
        k = (m.group(1), int(m.group(2)))
        if k not in r:
            r.append(k)
    return r[:GROUPE_MAX] if r else None


def route(h, meth, chemin):
    if chemin != ROUTE or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    if "ids" in q:                                            # appel groupé (vue Demandes, rappel de l'accueil)
        ids = lire_ids(q["ids"])
        if not ids:
            h.envoyer(400, {"ok": False, "message": "ids=movie:N,tv:N (30 au plus)"})
            return True
        try:
            h.envoyer(200, groupee(ids))
        except Exception as e:
            log = CTX.get("log")
            if log:
                log("progression (groupé) : %s" % type(e).__name__)
            h.envoyer(200, {"ok": False, "message": "Suivi indisponible pour l'instant."})
        return True
    genre = {"movie": "movie", "film": "movie", "tv": "tv", "serie": "tv"}.get(str(q.get("type") or q.get("genre") or ""))
    if not genre or not re.fullmatch(r"[1-9]\d{0,8}", str(q.get("tmdb") or "")):
        h.envoyer(400, {"ok": False, "message": "type=movie|tv&tmdb=<identifiant>"})
        return True
    try:
        h.envoyer(200, vue(genre, int(q["tmdb"])))
    except Exception as e:
        log = CTX.get("log")
        if log:
            log("progression : %s" % type(e).__name__)
        h.envoyer(200, {"ok": False, "message": "Suivi indisponible pour l'instant."})
    return True
