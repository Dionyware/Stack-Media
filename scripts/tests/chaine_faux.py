"""chaine_faux.py (chaine-import-20261228) : faux Radarr / Sonarr en mémoire pour les essais hors ligne de la chaîne d'import.
Aucun réseau. Toute requête est notée dans `journal` ; une écriture (autre que GET) sur un faux ouvert en lecture seule lève
chaine_lib.EcritureInterdite, comme le vrai client.

contre-lecture-20261229 (I5) : le faux répondait {"id": 4242} à TOUT envoi, si bien que la charge de la commande ManualImport n'était
jamais éprouvée. POST /command « ManualImport » est maintenant contrôlé champ par champ (controle_manualimport), d'après les classes de
l'API v3 (ManualImportCommand : files, importMode ; ManualImportFile de Radarr : path, folderName, quality, languages, releaseGroup,
indexerFlags, downloadId, movieId ; de Sonarr : seriesId, episodeIds, episodeFileId, releaseType en plus) et d'après ce que
ManualImportService.Execute en fait (GetMovie(movieId) et le chemin sans garde, quality lue sans garde, downloadId qui rattache à la
file). Une charge fautive est refusée comme le ferait l'application (HTTPError 400) ; une charge valable crée une commande numérotée,
relue par GET /command/<id> (status « completed » par défaut ; `issue` = ce que la commande deviendra : dictionnaire ou fonction(corps))."""
import importlib.util, io, os, sys, urllib.error, urllib.parse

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


MODES_IMPORT = ("auto", "move", "copy")
TYPES_SORTIE = ("unknown", "singleEpisode", "multiEpisode", "seasonPack")
CHAMPS = {"radarr": {"path", "folderName", "quality", "languages", "releaseGroup", "indexerFlags", "downloadId", "movieId"},
          "sonarr": {"path", "folderName", "quality", "languages", "releaseGroup", "indexerFlags", "downloadId", "seriesId", "episodeIds",
                     "episodeFileId", "releaseType"}}


def _entier(v):
    return isinstance(v, int) and not isinstance(v, bool)


def controle_manualimport(app, corps, titres=None):
    """-> liste des défauts de la charge d'une commande ManualImport (vide : charge valable). `titres` : identifiants connus de l'application
    (films ou séries) ; None = non contrôlé."""
    if not isinstance(corps, dict):
        return ["corps : objet attendu"]
    d = []
    if corps.get("importMode") not in MODES_IMPORT:
        d.append("importMode : « auto », « move » ou « copy » attendu, reçu %r" % (corps.get("importMode"),))
    inconnus = sorted(set(corps) - {"name", "files", "importMode"})
    if inconnus:
        d.append("champ(s) inconnu(s) de la commande : " + ", ".join(inconnus))
    files = corps.get("files")
    if not isinstance(files, list) or not files:
        return d + ["files : liste non vide attendue"]
    cle = "movieId" if app == "radarr" else "seriesId"
    for i, f in enumerate(files):
        ou = "files[%d]" % i
        if not isinstance(f, dict):
            d.append(ou + " : objet attendu")
            continue
        inconnus = sorted(set(f) - CHAMPS[app])
        if inconnus:
            d.append("%s : champ(s) inconnu(s) de ManualImportFile (%s) : %s" % (ou, app, ", ".join(inconnus)))
        if not (isinstance(f.get("path"), str) and f["path"].startswith("/")):
            d.append(ou + ".path : chemin absolu attendu")
        if not (_entier(f.get(cle)) and f[cle] > 0):
            d.append("%s.%s : entier positif attendu" % (ou, cle))
        elif titres is not None and f[cle] not in titres:
            d.append("%s.%s : %d inconnu de l'application" % (ou, cle, f[cle]))
        q = f.get("quality")
        qq = q.get("quality") if isinstance(q, dict) else None
        if not (isinstance(qq, dict) and _entier(qq.get("id")) and isinstance(qq.get("name"), str) and qq["name"]):
            d.append(ou + ".quality : QualityModel attendu ({quality: {id, name}, revision})")
        elif "revision" in q and not isinstance(q["revision"], dict):
            d.append(ou + ".quality.revision : objet attendu")
        lg = f.get("languages")
        if not (isinstance(lg, list) and all(isinstance(x, dict) and _entier(x.get("id")) for x in lg)):
            d.append(ou + ".languages : liste de {id, name} attendue")
        if not (isinstance(f.get("downloadId"), str) and f["downloadId"]):
            d.append(ou + ".downloadId : identifiant de téléchargement attendu (sans lui l'import n'est pas rattaché à la file)")
        if "releaseGroup" in f and not isinstance(f["releaseGroup"], str):
            d.append(ou + ".releaseGroup : texte attendu")
        if "indexerFlags" in f and not _entier(f["indexerFlags"]):
            d.append(ou + ".indexerFlags : entier attendu")
        if "folderName" in f and not isinstance(f["folderName"], str):
            d.append(ou + ".folderName : texte attendu")
        if app == "sonarr":
            e = f.get("episodeIds")
            if not (isinstance(e, list) and e and all(_entier(x) and x > 0 for x in e)):
                d.append(ou + ".episodeIds : liste non vide d'entiers attendue")
            if "releaseType" in f and f["releaseType"] not in TYPES_SORTIE:
                d.append("%s.releaseType : %s attendu" % (ou, " | ".join(TYPES_SORTIE)))
            if f.get("episodeFileId") is not None and not _entier(f["episodeFileId"]):
                d.append(ou + ".episodeFileId : entier attendu")
    return d


def _http(code, texte, chemin):
    return urllib.error.HTTPError("http://faux" + chemin, code, texte, {}, io.BytesIO(texte.encode()))


class FauxArr:
    """routes : {chemin sans paramètres: valeur ou fonction(params) -> valeur}. /queue rend {records, totalRecords} à partir d'une liste.
    titres : identifiants connus (None : ceux de la file). issue : devenir d'une commande ManualImport valable. commandes : {id: commande}."""

    def __init__(self, app, routes, ecriture=False, panne=False, titres=None, issue=None):
        self.app, self.routes, self.ecriture, self.panne, self.appels, self.journal = app, routes, ecriture, panne, 0, []
        self.titres, self.issue, self.commandes, self.refus = titres, issue, {}, []

    def _titres(self):
        if self.titres is not None:
            return set(self.titres)
        v = self.routes.get("/queue", [])
        cle = "movieId" if self.app == "radarr" else "seriesId"
        return {r.get(cle) for r in (v({}) if callable(v) else v)}

    def __call__(self, methode, chemin, corps=None, delai=None):
        if methode != "GET" and not self.ecriture:
            raise cl.EcritureInterdite(methode + " " + chemin)
        self.appels += 1
        self.journal.append((methode, chemin, corps))
        if self.panne:
            raise OSError("panne simulée")
        base, _, q = chemin.partition("?")
        params = dict(urllib.parse.parse_qsl(q))
        if methode == "POST" and base == "/command" and (corps or {}).get("name") == "ManualImport":
            defauts = controle_manualimport(self.app, corps, self._titres())
            if defauts:
                self.refus.append(defauts)
                raise _http(400, "ManualImport refusé : " + " ; ".join(defauts), chemin)
            ident = 4242 + len(self.commandes)
            issue = self.issue(corps) if callable(self.issue) else self.issue
            self.commandes[ident] = dict({"id": ident, "name": "ManualImport", "commandName": "Manual Import", "status": "completed",
                                          "result": "successful", "message": "Completed"}, **(issue or {}))
            return {"id": ident, "name": "ManualImport", "commandName": "Manual Import", "status": "queued", "result": "unknown"}
        if methode != "GET":
            return {"id": 4242, "name": (corps or {}).get("name")}
        if base.startswith("/command/") and base not in self.routes:
            c = self.commandes.get(int(base.rsplit("/", 1)[1])) if base.rsplit("/", 1)[1].isdigit() else None
            if c is None:
                raise _http(404, "NotFound", chemin)
            return dict(c)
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
