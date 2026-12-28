"""chaine_faux.py (chaine-import-20261228) : faux Radarr / Sonarr en mémoire pour les essais hors ligne de la chaîne d'import.
Aucun réseau. Toute requête est notée dans `journal` ; une écriture (autre que GET) sur un faux ouvert en lecture seule lève
chaine_lib.EcritureInterdite, comme le vrai client."""
import importlib.util, os, sys, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
for k in list(os.environ):
    if k.startswith(("CHAINE_", "IMPORT_NOMS_", "DELAIS_CHAINE_")) or k in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_TOKEN", "NTFY_TOPIC"):
        del os.environ[k]
os.environ["MEDIA_STACK_RACINE"] = os.path.dirname(SCRIPTS)
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)
import chaine_lib as cl   # noqa: E402

ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def bilan():
    print("\n%d essai(s), %d échec(s)" % (N[0], len(ECHECS)))
    return 1 if ECHECS else 0


def charger(chemin_relatif, nom):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(SCRIPTS, chemin_relatif))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FauxArr:
    """routes : {chemin sans paramètres: valeur ou fonction(params) -> valeur}. /queue rend {records, totalRecords} à partir d'une liste."""

    def __init__(self, app, routes, ecriture=False, panne=False):
        self.app, self.routes, self.ecriture, self.panne, self.appels, self.journal = app, routes, ecriture, panne, 0, []

    def __call__(self, methode, chemin, corps=None, delai=None):
        if methode != "GET" and not self.ecriture:
            raise cl.EcritureInterdite(methode + " " + chemin)
        self.appels += 1
        self.journal.append((methode, chemin, corps))
        if self.panne:
            raise OSError("panne simulée")
        base, _, q = chemin.partition("?")
        params = dict(urllib.parse.parse_qsl(q))
        if methode != "GET":
            return {"id": 4242, "name": (corps or {}).get("name")}
        v = self.routes.get(base, [])
        v = v(params) if callable(v) else v
        if base == "/queue":
            taille, page = int(params.get("pageSize", 200)), int(params.get("page", 1))
            return {"records": v[(page - 1) * taille:page * taille], "totalRecords": len(v)}
        return v

    def get(self, chemin, **params):
        q = urllib.parse.urlencode({k: ("true" if v is True else "false" if v is False else v) for k, v in params.items()})
        return self("GET", chemin + ("?" + q if q else ""))

    def ecritures(self):
        return [j for j in self.journal if j[0] != "GET"]


def element(app, ident, titre, fichier, dl, ajoute, etat="importPending", statut="warning", messages=("Unable to parse file",), chemin=None,
            saison=None, episode=None, status="completed"):
    r = {"title": fichier, "downloadId": dl, "added": ajoute, "status": status, "trackedDownloadStatus": statut, "trackedDownloadState": etat,
         "statusMessages": [{"title": fichier, "messages": list(messages)}] if messages else []}
    if app == "radarr":
        r.update({"movieId": ident, "movie": {"id": ident, "title": titre, "year": 2015, "path": chemin or "/data/library/movies/" + titre}})
    else:
        r.update({"seriesId": ident, "series": {"id": ident, "title": titre, "path": chemin or "/data/library/tv/" + titre},
                  "episode": {"seasonNumber": saison, "episodeNumber": episode}})
    return r
