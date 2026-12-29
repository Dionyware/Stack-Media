#!/usr/bin/env python3
"""chaine_lib.py (chaine-import-20261228) : lecture commune de la chaîne « demande -> fichier rangé » pour demandes-en-route.py,
delais-chaine.py et qualite/import-noms-debrid.py.

Bibliothèque seule : aucune action à l'import, bibliothèque standard seulement, aucun secret affiché ni journalisé.
  - Arr(app)            : client Radarr / Sonarr. GET par défaut ; toute autre méthode lève EcritureInterdite tant que le client
                          n'a pas été ouvert avec ecriture=True (import-noms-debrid.py --appliquer, trident-fusion.py --appliquer / --retour).
  - file_complete(arr)  : tous les éléments de la file, page par page (un seul appel tant que la file tient en 200 éléments).
  - etape(r)            : « attente » | « telechargement » | « import » | « bloque » pour un élément de la file.
  - raison_fr(r)        : (raison en français, quoi faire) d'après les messages anglais de Radarr / Sonarr (table RAISONS).
  - nom_element(app, r) : « Film (2015) » ou « Série S01E02 », sinon le nom du téléchargement.
Essais : python3 -I scripts/tests/chaine-lib-test.py (hors ligne).
Adresses et clés surchargées pour les essais : CHAINE_RADARR_URL, CHAINE_SONARR_URL, CHAINE_RADARR_CLE, CHAINE_SONARR_CLE.
"""
import datetime, json, os, re, sys, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc   # noqa: E402

APPS = {"radarr": "http://127.0.0.1:7878/api/v3", "sonarr": "http://127.0.0.1:8989/api/v3"}
TRIDENT = ("/data/trident/",)                 # racines du Trident vues par Radarr / Sonarr : jamais d'import là (film : fusion simulée, trident-fusion.py)
VIDEO = (".mkv", ".mp4", ".m2ts", ".avi", ".ts", ".m4v", ".mov", ".wmv")


class EcritureInterdite(RuntimeError):
    pass


class Arr:
    """Client Radarr / Sonarr. `appels` compte les requêtes (mesure avant / après)."""

    def __init__(self, app, ecriture=False, delai=60):
        self.app, self.ecriture, self.delai, self.appels = app, ecriture, delai, 0
        self.base = os.environ.get("CHAINE_%s_URL" % app.upper()) or APPS[app]
        self.cle = os.environ.get("CHAINE_%s_CLE" % app.upper()) or lc.env(app.upper() + "_API_KEY")

    def __call__(self, methode, chemin, corps=None, delai=None):
        if methode != "GET" and not self.ecriture:
            raise EcritureInterdite("%s %s refusé : client ouvert en lecture seule" % (methode, chemin.split("?")[0]))
        self.appels += 1
        req = urllib.request.Request(self.base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode(),
                                     headers={"X-Api-Key": self.cle, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=delai or self.delai) as r:
            brut = r.read()
        return json.loads(brut) if brut else None

    def get(self, chemin, **params):
        q = urllib.parse.urlencode({k: ("true" if v is True else "false" if v is False else v) for k, v in params.items()})
        return self("GET", chemin + ("?" + q if q else ""))


def epoch(s):
    """Date ISO de Radarr / Sonarr (UTC, « Z ») -> secondes ; 0.0 si absente ou illisible."""
    if not s:
        return 0.0
    try:
        d = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.timestamp()


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def duree_fr(s):
    """Durée lisible : « 45 s », « 12 min », « 3 h 20 », « 2 j 4 h »."""
    if s is None:
        return "?"
    s = int(max(0, s))
    if s < 90:
        return "%d s" % s
    if s < 5400:
        return "%d min" % round(s / 60)
    if s < 2 * 86400:
        h, m = s // 3600, (s % 3600) // 60
        return "%d h %02d" % (h, m) if m else "%d h" % h
    j, h = s // 86400, (s % 86400) // 3600
    return "%d j %d h" % (j, h) if h else "%d j" % j


def file_complete(arr, taille=200):
    """Tous les éléments de la file, avec le film ou la série et l'épisode. Un appel par page de `taille`."""
    params = {"pageSize": taille}
    if arr.app == "radarr":
        params.update({"includeUnknownMovieItems": True, "includeMovie": True})
    else:
        params.update({"includeUnknownSeriesItems": True, "includeSeries": True, "includeEpisode": True})
    sortie, page = [], 1
    while True:
        d = arr.get("/queue", page=page, **params) or {}
        recs = d.get("records") or []
        sortie.extend(recs)
        if not recs or len(sortie) >= int(d.get("totalRecords") or 0) or page >= 50:
            return sortie
        page += 1


def messages(r):
    """Messages d'état d'un élément de la file, à plat, sans doublon (errorMessage compris)."""
    vus, out = set(), []
    for bloc in r.get("statusMessages") or []:
        for m in bloc.get("messages") or []:
            m = (m or "").strip()
            if m and m not in vus:
                vus.add(m)
                out.append(m)
    e = (r.get("errorMessage") or "").strip()
    if e and e not in vus:
        out.append(e)
    return out


def etape(r):
    """Étape d'un élément de la file : attente | telechargement | import | bloque."""
    st = (r.get("status") or "").lower()
    tds = (r.get("trackedDownloadStatus") or "").lower()
    ts = (r.get("trackedDownloadState") or "").lower()
    if (tds in ("warning", "error") or ts in ("importblocked", "importfailed", "failedpending", "failed")
            or st in ("failed", "warning", "downloadclientunavailable") or (r.get("errorMessage") or "").strip()):
        return "bloque"
    if ts in ("importpending", "importing", "imported") or st == "completed":
        return "import"
    if st in ("delay", "queued", "paused"):
        return "attente"
    return "telechargement"


# (motif du message anglais, raison en français, quoi faire). Le premier motif reconnu gagne ; l'ordre va du plus précis au plus général.
OUTIL_NOMS = "scripts/qualite/import-noms-debrid.py --simuler"
RAISONS = (
    (r"unable to parse file", "nom de fichier illisible : le débrideur a rendu le fichier sous un autre nom que la version demandée, la qualité ne peut pas être lue",
     "voir la proposition d'import : " + OUTIL_NOMS),
    (r"matched to (movie|series) by id|manual import required", "rattaché par identifiant seulement : une validation à la main est demandée",
     "valider l'import dans la file (Activité) de l'application"),
    (r"no files found are eligible for import", "aucun fichier vidéo importable dans le dossier (dossier vide, lien cassé ou montage AllDebrid absent)",
     "vérifier le montage /srv/media/debrid puis laisser l'application réessayer"),
    (r"not an upgrade for existing|not a (custom format|quality revision) upgrade", "le fichier reçu n'est pas meilleur que celui déjà en place",
     "retirer l'élément de la file, ou l'importer à la main si c'est voulu"),
    (r"episode file on disk contains more episodes", "le fichier en place couvre plusieurs épisodes, celui reçu un seul",
     "import à la main des épisodes ensemble (scripts/qualite/importer-episodes.py --simuler)"),
    (r"single episode file contains all episodes|multi-season", "un seul fichier pour toute une saison, ou pack de plusieurs saisons : non importable tel quel",
     "retirer l'élément de la file"),
    (r"was not found in the grabbed release|unexpected considering the .* folder name|invalid season or episode|unable to identify correct episode",
     "les épisodes du fichier ne correspondent pas à ceux de la version demandée", "contrôler à la main dans la file de Sonarr"),
    (r"one or more episodes expected in this release were not imported or missing", "il manque des épisodes dans le téléchargement reçu",
     "contrôler à la main dans la file de Sonarr"),
    (r"unknown (movie|series)", "le téléchargement n'est rattaché à aucun titre de la bibliothèque", "le rattacher ou le retirer dans la file"),
    (r"\bsample\b", "le fichier reçu est un extrait (« sample »), pas l'œuvre", "retirer l'élément de la file"),
    (r"not enough free space", "plus assez de place sur le disque de destination", "libérer de la place puis laisser l'application réessayer"),
    (r"has the same filesize as existing file|destination already exists|already imported",
     "le même fichier est déjà en place", "retirer l'élément de la file"),
    (r"locked file|file is still being|being unpacked", "fichier encore en cours d'écriture", "attendre le passage suivant"),
    (r"no audio tracks detected|unable to read|corrupt", "fichier illisible ou sans piste audio", "retirer l'élément de la file"),
    (r"potentially dangerous file|executable", "le téléchargement contient un fichier dangereux (exécutable)", "retirer l'élément de la file"),
    (r"stalled|no connections", "téléchargement arrêté, plus aucune source", "retirer l'élément de la file"),
    (r"path does not exist|is not valid|not accessible|permission|access to the path", "dossier du téléchargement inaccessible depuis l'application",
     "vérifier le montage /srv/media/debrid et le dossier des liens"),
    (r"download client .*unavailable|failed to connect|connection refused|unable to (connect|communicate)", "le client du débrideur (Decypharr) ne répond pas",
     "vérifier le conteneur media-decypharr et le montage AllDebrid"),
    (r"not cached|torrent_not_cached", "version absente du cache AllDebrid", "rien : la liste noire de 48 h s'en occupe (hors-cache.py)"),
)


def raison_fr(r):
    """(raison en français, quoi faire, message d'origine). Message inconnu : il est cité tel quel, sans invention."""
    ms = messages(r)
    for m in ms:
        for motif, raison, quoi in RAISONS:
            if re.search(motif, m, re.I):
                return raison, quoi, m
    if ms:
        return "raison donnée par l'application, non traduite : « %s »" % ms[0][:160], "regarder la file (Activité) de l'application", ms[0]
    ts = r.get("trackedDownloadState") or r.get("status") or "?"
    return "bloqué sans message (état %s)" % ts, "regarder la file (Activité) de l'application", ""


def nom_element(app, r):
    if app == "radarr":
        m = r.get("movie") or {}
        if m.get("title"):
            return "%s (%s)" % (m["title"], m["year"]) if m.get("year") else m["title"]
    else:
        s, e = r.get("series") or {}, r.get("episode") or {}
        if s.get("title"):
            if e.get("seasonNumber") is not None and e.get("episodeNumber") is not None:
                return "%s S%02dE%02d" % (s["title"], e["seasonNumber"], e["episodeNumber"])
            return s["title"]
    return r.get("title") or "?"


def chemin_titre(app, r):
    """Dossier du film ou de la série dans l'application (chaîne vide si inconnu)."""
    return ((r.get("movie") if app == "radarr" else r.get("series")) or {}).get("path") or ""


def sur_trident(chemin):
    return any((chemin or "").startswith(p) or (chemin or "") + "/" == p for p in TRIDENT)
