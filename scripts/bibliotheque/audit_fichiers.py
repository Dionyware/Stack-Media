#!/usr/bin/env python3
"""audit_fichiers.py (bibliotheque-reconciliation-20261226, lot K de l'audit du 26/12 ; reprise-20261227) : audit EN LECTURE SEULE des
fichiers DÉJÀ présents dans la bibliothèque.

Compare trois sources, sans rien changer :
  1. ce que Radarr/Sonarr ANNONCENT : films et séries enregistrés, fichiers connus (requêtes GET seulement, 127.0.0.1) ;
  2. ce qui est SUR LE DISQUE : pool WD /srv/media/library/{movies,tv,trident-series,arrivee-disques,documentaires-arte,seance}
     (les séries du Trident déplacées sur le pool sont derrière des liens /srv/media/trident/Séries/<Série> -> /data/library/trident-series/…),
     dossiers des titres gérés sur le Trident (listage seulement) ;
  3. ce que KODI connaît : copie locale du relevé (config/demandes/data/biblio-releve.json). La box n'est JAMAIS contactée.
Constats : doublons (fichiers d'un film, épisodes, fiches Kodi, titres enregistrés deux fois), fichiers du pool gérés par aucune application
(orphelins), liens symboliques cassés, mauvaises associations (dossier {tmdb-N} / {tvdb-N} contre l'identifiant de Radarr/Sonarr, fichier hors
du dossier du titre), fichiers annoncés mais absents, tailles inattendues ; audits-20261227 : métadonnées et nommage en information (affiche
absente, résumé vide ou anglais, fiche Kodi sans genre, dossier sans {tmdb-N} / {tvdb-N}, nom de fichier hors schéma), titres possédés seulement. Les dossiers « <film> - Version IMAX|VF|longue » (garder-les-deux.py)
sont des versions VOULUES (protégées) et sont rangés à part ; les liens vers le montage distant (débrideur) sont comptés à part du stockage
local et ne sont PAS suivis (aucun accès au montage distant, donc aucune requête au débrideur), sauf --distant.
# reprise-20261227 : HORS PÉRIMÈTRE, volontairement : titres ou épisodes pas encore possédés (manquants, saisons, pas sortis) et toute
# recherche ou choix de version auprès des indexeurs (décision du coordinateur) ; aucune recommandation ne propose de « Rechercher ».

AUCUNE action : rien n'est supprimé, déplacé, renommé ni recherché. Chaque constat porte une recommandation à appliquer à la main.
Sorties : <sortie>/audit-fichiers.json (borné : AUDIT_PLAFOND exemples par catégorie) et <sortie>/audit-fichiers.md (court, en français).

usage : audit_fichiers.py [--sortie DOSSIER] [--sans-trident] [--distant] [--stdout]
        --sortie       dossier de sortie (défaut AUDIT_SORTIE ou /var/lib/media-audit-fichiers)
        --sans-trident ne liste pas les dossiers des titres rangés sur le disque Trident
        --distant      vérifie aussi que la cible des liens du montage distant existe (accès au montage : à éviter la nuit)
        --stdout       affiche le résumé en français
Code de retour : 0 audit écrit ; 1 audit écrit mais incomplet (Radarr ou Sonarr injoignable) ; 2 usage ; 3 erreur inattendue (l'unité
échoue : l'interpréteur sort lui aussi en 1 sur une exception, que SuccessExitStatus=1 aurait sinon fait passer pour un succès).
Minuteur : scripts/media-audit-fichiers.timer (hebdomadaire), non installé par ce lot."""
import datetime, json, os, re, sys, tempfile, time, urllib.parse, urllib.request

PILE = os.environ.get("AUDIT_PILE", "/srv/media-stack")
POOL = os.environ.get("AUDIT_POOL", "/srv/media/library").rstrip("/")
TRIDENT = os.environ.get("AUDIT_TRIDENT", "/srv/media/trident").rstrip("/")
DEBRID = os.environ.get("AUDIT_DEBRID", "/srv/media/debrid").rstrip("/")
# préfixes vus par les conteneurs Radarr/Sonarr (compose.yaml) ; AUDIT_CONTENEUR permet aux essais d'utiliser un préfixe qui n'existe pas
CONT = os.environ.get("AUDIT_CONTENEUR", "/data").rstrip("/")
CONT_DEBRID = os.environ.get("AUDIT_CONTENEUR_DEBRID", "/mnt/debrid").rstrip("/")
SECRETS = os.environ.get("AUDIT_SECRETS", PILE + "/secrets")
RADARR = os.environ.get("AUDIT_RADARR_URL", "http://127.0.0.1:7878").rstrip("/")
SONARR = os.environ.get("AUDIT_SONARR_URL", "http://127.0.0.1:8989").rstrip("/")
RELEVE = os.environ.get("AUDIT_RELEVE", PILE + "/config/demandes/data/biblio-releve.json")
GARDES = os.environ.get("AUDIT_GARDES", PILE + "/config/qualite/garder-les-deux.json")
ARTE_FILE = os.environ.get("AUDIT_ARTE_FILE", PILE + "/config/arte/file.json")
SORTIE = os.environ.get("AUDIT_SORTIE", "/var/lib/media-audit-fichiers")
PLAFOND = int(os.environ.get("AUDIT_PLAFOND", "200"))      # exemples détaillés par catégorie dans le JSON
PLAFOND_MD = int(os.environ.get("AUDIT_PLAFOND_MD", "8"))  # lignes par catégorie dans le résumé
RACINES_POOL = ("movies", "tv", "trident-series", "arrivee-disques", "documentaires-arte", "seance")
VIDEO = re.compile(r"\.(mkv|mp4|avi|m2ts|ts|m4v|mov|wmv|mpg|mpeg|divx|webm|iso)$", re.I)
EXTRAS = re.compile(r"(^|[ ._\-\[(])(sample|trailer|bande[- ]annonce|featurette|extras?|bonus|behind the scenes)([ ._\-\])]|$)", re.I)
DECHET = re.compile(r"(\.part|\.partial~?|\.!qb|\.!ut|\.tmp|\.crdownload)$", re.I)
VERSION_GARDEE = re.compile(r"^(?P<principal>.+) - Version (?P<version>.+)$")
ID_TMDB, ID_TVDB = re.compile(r"\{tmdb-(\d+)\}"), re.compile(r"\{tvdb-(\d+)\}")
EPISODE = re.compile(r"S(\d{1,3})E(\d{1,4})", re.I)
MO = 1024 * 1024
ARRIVEE_ANCIENNE_H = 48
KODI_ANCIEN_H = 72

# catégorie : (titre, niveau, recommandation) ; niveaux : a-traiter (le foyer ne peut pas regarder), a-verifier (à regarder), info
CATS = {
    # reprise-20261227 : « film-manquant », « saison-manquante », « episodes-manquants », « specials-manquants » et « film-pas-sorti »
    # retirés : lister ce qui n'est pas encore possédé est hors périmètre (pas d'invitation à rechercher auprès des indexeurs).
    "fichier-absent": ("Fichier annoncé mais absent du disque", "a-traiter",
                       "Dans Radarr/Sonarr : « Actualiser et analyser » le titre (relit le disque, ne recherche rien) ; s'il reste absent, voir à la main d'où vient l'écart."),
    "lien-casse": ("Lien symbolique cassé", "a-traiter",
                   "Titre géré : « Actualiser et analyser » dans Radarr/Sonarr puis décider à la main ; lien hors application : le retirer à la main."),
    "association": ("Dossier associé au mauvais identifiant", "a-traiter",
                    "Vérifier le titre dans Radarr/Sonarr (Modifier > dossier) ou renommer le dossier à la main, hors lecture en cours."),
    "doublon-arr": ("Titre enregistré deux fois dans Radarr/Sonarr", "a-traiter",
                    "Retirer l'entrée en trop dans Radarr/Sonarr SANS supprimer les fichiers, après avoir vérifié laquelle porte le bon dossier."),
    "doublon-film": ("Plusieurs vidéos dans le dossier d'un film", "a-verifier",
                     "Garder une seule version à la main ; une version voulue en plus va dans « <film> - Version … » (garder-les-deux) ; rien n'est retiré automatiquement."),
    # reprise-20261227 : catégorie qui manquait (le relevé plantait sur KeyError dès qu'une fiche Kodi était en double)
    "doublon-kodi": ("Fiche Kodi en double", "a-verifier",
                     "Retirer la fiche en trop par la file de nettoyage Kodi (kodi-nettoyage), jamais pendant une lecture ; aucun fichier à toucher."),
    "doublon-episode": ("Plusieurs fichiers pour le même épisode", "a-verifier",
                        "Garder une seule version à la main ; l'autre peut partir à la corbeille après vérification (jamais automatiquement)."),
    "orphelin": ("Vidéo du pool gérée par aucune application", "a-verifier",
                 "S'il est voulu : « Import manuel » dans Radarr/Sonarr ; sinon corbeille à la main après vérification."),
    "orphelin-arte": ("Documentaire hors de la file ARTE", "a-verifier",
                      "Vérifier dans la page (onglet ARTE) : le rattacher ou le retirer à la main."),
    "dechet": ("Fichier résiduel (téléchargement interrompu, ._*, vidéo vide)", "a-verifier",
               "Retirer à la main après avoir vérifié qu'aucun transfert n'est en cours."),
    "taille": ("Taille inattendue", "a-verifier",
               "Vérifier le fichier à la main (échantillon, fichier coupé, version allégée) et son état dans « Santé des fichiers » ; rien n'est remplacé automatiquement."),
    "taille-ecart": ("Taille sur le disque différente de celle connue de Radarr/Sonarr", "a-verifier",
                     "« Actualiser et analyser » le titre dans Radarr/Sonarr ; si l'écart reste, contrôler le fichier (santé des fichiers)."),
    "version-gardee-hors-registre": ("Dossier « - Version … » absent du registre garder-les-deux", "a-verifier",
                                     "Vérifier son origine ; c'est peut-être une version voulue : rien n'est retiré automatiquement."),
    "version-gardee-sans-principal": ("Version gardée dont le film principal n'est plus dans Radarr", "a-verifier",
                                      "Vérifier le film dans Radarr ; la version gardée reste protégée."),
    "absent-kodi": ("Titre sur le disque mais absent de Kodi", "a-verifier",
                    "Mise à jour de la bibliothèque Kodi pour ce dossier (file kodi-biblio), jamais pendant une lecture."),
    "arrivee-en-attente": ("Fichier en attente dans arrivee-disques", "info",
                           "Rien si l'import de disque est en cours ; au-delà de 48 h, vérifier arrivee-disques (journal)."),
    "seance-ancienne": ("Fichier d'une ancienne séance", "info", "Peut être retiré à la main quand la séance est passée."),
    "version-gardee": ("Version gardée à côté (garder-les-deux)", "info", "Rien à faire : version voulue, protégée."),
    "kodi-seul": ("Fiche Kodi sans titre dans Radarr/Sonarr", "info",
                  "Souvent un film du Trident non géré : rien à faire en général."),
    "source-indisponible": ("Source non relue", "a-verifier", "Relancer le relevé quand le service ou le disque est disponible."),
    # audits-20261227 : métadonnées et nommage, en information seulement (lecture seule ; titres dont un fichier est présent)
    "meta-affiche": ("Affiche absente (Radarr/Sonarr)", "info",
                     "Choisir l'affiche à la main (Radarr/Sonarr : Modifier, ou poster.jpg dans le dossier) ; rien n'est remplacé automatiquement."),
    "meta-resume": ("Résumé vide ou en anglais (Radarr)", "info",
                    "« Actualiser et analyser » le titre (relit TMDb, ne recherche rien) ; si TMDb n'a pas de résumé français, le saisir à la main dans Kodi."),
    "meta-genres": ("Fiche Kodi sans genre", "info",
                    "Compléter les genres de la fiche dans Kodi (Modifier les informations) ; aucun fichier à toucher."),
    "nom-sans-id": ("Dossier sans identifiant {tmdb-N} / {tvdb-N}", "info",
                    "Renommer le dossier depuis Radarr/Sonarr (Modifier > dossier), hors lecture en cours ; rien n'est renommé automatiquement."),
    "nom-hors-schema": ("Nom de fichier hors schéma", "info",
                        "« Renommer les fichiers » dans Radarr/Sonarr (aperçu d'abord), hors lecture en cours ; rien n'est renommé automatiquement."),
}
ANGLAIS = re.compile(r"\b(the|and|with|his|her|their)\b", re.I)      # audits-20261227 : même heuristique que kodi-series-fr.py --anglais
FRANCAIS = re.compile(r"\b(le|la|les|des|une|est|dans)\b", re.I)
NIVEAU_ORDRE = {"a-traiter": 0, "a-verifier": 1, "info": 2}


# ---------------------------------------------------------------- chemins
def correspondances():
    return [(CONT + "/library/", POOL + "/"), (CONT + "/trident/films/", TRIDENT + "/Films/"),
            (CONT + "/trident/series/", TRIDENT + "/Séries/"), (CONT_DEBRID + "/", DEBRID + "/")]


def vers_hote(p):
    p = p or ""
    for c, h in correspondances():
        if p.startswith(c) or p + "/" == c:
            return h + p[len(c):]
    return p


def distant(p):
    return p == DEBRID or p.startswith(DEBRID + "/")


def dossier_canonique(d, prof=0):
    """Dossier hôte canonique : liens symboliques suivis un par un, cibles « conteneur » ramenées à l'hôte. Ne lit jamais le montage distant."""
    d = vers_hote(os.path.normpath(d))
    if prof > 20 or distant(d):
        return d
    parts = [x for x in d.split("/") if x]
    cur = "/"
    for i, part in enumerate(parts):
        nxt = os.path.join(cur, part)
        if os.path.islink(nxt):
            try:
                cible = os.readlink(nxt)
            except OSError:
                return d
            cible = cible if os.path.isabs(cible) else os.path.join(cur, cible)
            return dossier_canonique(os.path.join(os.path.normpath(cible), *parts[i + 1:]), prof + 1)
        cur = nxt
    return cur


def canonique(p):
    """Chemin hôte canonique d'un fichier (dossiers parents résolus, le fichier lui-même n'est pas suivi)."""
    p = vers_hote(p)
    return os.path.join(dossier_canonique(os.path.dirname(p)), os.path.basename(p))


def etat_lien(p, verifier_distant):
    """-> (stockage, cassé) pour un lien symbolique : stockage « distant » ou « local » ; cassé True/False/None (non vérifié)."""
    try:
        cible = os.readlink(p)
    except OSError:
        return "local", True
    cible = vers_hote(os.path.normpath(cible if os.path.isabs(cible) else os.path.join(os.path.dirname(p), cible)))
    if distant(cible):
        return "distant", (not os.path.exists(cible)) if verifier_distant else None
    c = canonique(cible)
    return "local", not (os.path.exists(c) or os.path.exists(cible))


# ---------------------------------------------------------------- lectures
def lire_json(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


def cle_api(service):
    """Clé API lue dans secrets/<service>.env, en mémoire seulement (jamais affichée, jamais écrite)."""
    nom = "%s__AUTH__APIKEY" % service.upper()
    if os.environ.get("AUDIT_CLE_" + service.upper()):
        return os.environ["AUDIT_CLE_" + service.upper()]
    try:
        with open(os.path.join(SECRETS, service + ".env"), encoding="utf-8") as f:
            for ligne in f:
                k, _, v = ligne.strip().partition("=")
                if k == nom:
                    return v.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def get(service, chemin):
    """Requête GET (et seulement GET) vers Radarr/Sonarr local ; la clé n'est envoyée qu'à 127.0.0.1 / localhost."""
    base = RADARR if service == "radarr" else SONARR
    if urllib.parse.urlsplit(base).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("adresse non locale refusée")
    req = urllib.request.Request(base + "/api/v3/" + chemin, method="GET",
                                 headers={"X-Api-Key": cle_api(service), "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


# ---------------------------------------------------------------- relevé
class Releve:
    def __init__(self, sans_trident=False, verifier_distant=False):
        self.sans_trident, self.verifier_distant = sans_trident, verifier_distant
        self.constats = {k: [] for k in CATS}
        self.compteurs = {"attendu": {}, "disque": {"stockage": {"distant": 0, "pool": 0, "trident": 0, "autre": 0}}, "kodi": {}}
        self.sources = {}
        self.geres = set()          # chemins canoniques des fichiers gérés (Radarr, Sonarr, ARTE, séance)
        self.dossiers_films = {}    # basename du dossier Radarr -> film
        self.films_tmdb = {}        # reprise-20261227 : tmdb -> (titre, dossier canonique) des films Radarr, pour nommer un orphelin en double

    def noter(self, cat, titre, detail="", chemin=None, **extra):
        e = {"titre": str(titre)[:160], "detail": str(detail)[:300]}
        if chemin:
            e["chemin"] = str(chemin)[:300]
        e.update({k: v for k, v in extra.items() if v is not None})
        self.constats[cat].append(e)

    # ---- disque disponible ?
    def disque_present(self, racine):
        try:
            return bool(os.listdir(racine))
        except OSError:
            return False

    # ---- Radarr
    def radarr(self):
        try:
            films = get("radarr", "movie")
        except Exception as e:
            self.sources["radarr"] = "injoignable (%s)" % type(e).__name__
            self.noter("source-indisponible", "Radarr", "liste des films illisible : fichiers et orphelins de movies/ non jugés")
            return None
        self.sources["radarr"] = "ok"
        a = self.compteurs["attendu"]
        a["films"] = len(films)
        a["films_suivis"] = sum(1 for f in films if f.get("monitored"))
        a["films_avec_fichier"] = sum(1 for f in films if f.get("hasFile"))
        par_tmdb, par_dossier = {}, {}
        for f in films:
            titre = "%s (%s)" % (f.get("title"), f.get("year"))
            if f.get("tmdbId"):
                par_tmdb.setdefault(f["tmdbId"], []).append(titre)
                self.films_tmdb.setdefault(int(f["tmdbId"]), (titre, dossier_canonique(f["path"]) if f.get("path") else ""))
            # reprise-20261227 : le dossier du titre est lui-même résolu (dossier_canonique, pas canonique qui laisse le dernier
            # composant) ; avant, les séries du Trident derrière un lien (Arrow, Mr Robot…) sortaient 322 fausses « associations »
            # au premier passage réel (fichier résolu sur le pool, dossier resté /srv/media/trident/Séries/<Série>)
            dossier = dossier_canonique(f["path"]) if f.get("path") else ""
            if dossier:
                par_dossier.setdefault(dossier, []).append(titre)
                self.dossiers_films[os.path.basename(dossier)] = f
                m = ID_TMDB.search(os.path.basename(dossier))
                if m and f.get("tmdbId") and int(m.group(1)) != int(f["tmdbId"]):
                    self.noter("association", titre, "dossier {tmdb-%s} mais Radarr dit tmdb %s" % (m.group(1), f["tmdbId"]), dossier, tmdb=f.get("tmdbId"))
            mf = f.get("movieFile") or {}
            if f.get("hasFile") and mf.get("path"):
                self.metadonnees("film", titre, f, dossier, f.get("tmdbId"))        # audits-20261227
                self.nommage("film", titre, mf.get("path"), dossier, f.get("tmdbId"))
                self.fichier_arr("film", titre, mf.get("path"), mf.get("size") or 0, f.get("runtime") or 0, dossier, f.get("tmdbId"))
                if dossier and not (self.sans_trident and dossier.startswith(TRIDENT + "/")):
                    self.doublons_film(titre, dossier, f.get("tmdbId"))
        for tm, l in par_tmdb.items():
            if len(l) > 1:
                self.noter("doublon-arr", l[0], "%d entrées Radarr pour tmdb %s" % (len(l), tm), tmdb=tm)
        for d, l in par_dossier.items():
            if len(l) > 1:
                self.noter("doublon-arr", l[0], "%d films Radarr dans le même dossier : %s" % (len(l), " | ".join(l)), d)
        return films

    # ---- audits-20261227 : métadonnées et nommage (information, rien n'est changé)
    def metadonnees(self, genre, titre, x, dossier, tmdb):
        """x : film Radarr ou série Sonarr dont un fichier est présent. Affiche, résumé (vide ; anglais pour Radarr seulement : Sonarr est en
        anglais par conception, Kodi lit TMDb fr-FR), dossier sans identifiant."""
        if not any((i or {}).get("coverType") == "poster" for i in x.get("images") or []):
            self.noter("meta-affiche", titre, "aucune affiche dans %s" % ("Radarr" if genre == "film" else "Sonarr"), dossier or None, tmdb=tmdb)
        resume = (x.get("overview") or "").strip()
        if not resume:
            self.noter("meta-resume", titre, "résumé vide dans %s" % ("Radarr" if genre == "film" else "Sonarr"), dossier or None, tmdb=tmdb)
        elif genre == "film" and ANGLAIS.search(resume) and not FRANCAIS.search(resume):
            self.noter("meta-resume", titre, "résumé en anglais dans Radarr : « %s »" % resume[:80], dossier or None, tmdb=tmdb)
        base = os.path.basename(dossier or "")
        if not base:
            return
        if genre == "film" and not ID_TMDB.search(base):
            self.noter("nom-sans-id", titre, "dossier « %s » sans {tmdb-N}" % base, dossier, tmdb=tmdb)
        # séries : seulement sur le pool (tv/) ; les séries du Trident sont rangées sous leur seul nom, voulu
        elif genre == "serie" and dossier.startswith(POOL + "/tv/") and not (ID_TVDB.search(base) or ID_TMDB.search(base)):
            self.noter("nom-sans-id", titre, "dossier « %s » sans {tvdb-N}" % base, dossier, tmdb=tmdb)

    def nommage(self, genre, titre, chemin, dossier, tmdb):
        """Fichier hors schéma : film dont le nom ne reprend pas le {tmdb-N} de son dossier ; épisode sans SxxEyy."""
        n = os.path.basename(chemin or "")
        if not n:
            return
        if genre == "film":
            m = ID_TMDB.search(os.path.basename(dossier or ""))
            if m and m.group(0) not in n:
                self.noter("nom-hors-schema", titre, "« %s » ne reprend pas %s du dossier" % (n, m.group(0)), vers_hote(chemin), tmdb=tmdb)
        elif not EPISODE.search(n):
            self.noter("nom-hors-schema", titre, "« %s » sans SxxEyy" % n, vers_hote(chemin), tmdb=tmdb)

    # ---- Sonarr
    def sonarr(self):
        try:
            series = get("sonarr", "series")
        except Exception as e:
            self.sources["sonarr"] = "injoignable (%s)" % type(e).__name__
            self.noter("source-indisponible", "Sonarr", "liste des séries illisible : fichiers et orphelins de tv/ et trident-series/ non jugés")
            return None
        self.sources["sonarr"] = "ok"
        a = self.compteurs["attendu"]
        a["series"] = len(series)
        a["series_suivies"] = sum(1 for s in series if s.get("monitored"))
        idx = {s.get("id"): s for s in series}
        par_tvdb, par_dossier = {}, {}
        for s in series:
            titre = "%s (%s)" % (s.get("title"), s.get("year"))
            if s.get("tvdbId"):
                par_tvdb.setdefault(s["tvdbId"], []).append(titre)
            dossier = dossier_canonique(s["path"]) if s.get("path") else ""      # reprise-20261227 : voir radarr()
            if dossier:
                par_dossier.setdefault(dossier, []).append(titre)
                base = os.path.basename(dossier)
                for rx, cle in ((ID_TVDB, "tvdbId"), (ID_TMDB, "tmdbId")):
                    m = rx.search(base)
                    if m and s.get(cle) and int(m.group(1)) != int(s[cle]):
                        self.noter("association", titre, "dossier {%s-%s} mais Sonarr dit %s %s" % (cle[:4], m.group(1), cle[:4], s[cle]), dossier,
                                   tmdb=s.get("tmdbId"))
            if not (s.get("statistics") or {}).get("episodeFileCount"):
                continue
            self.metadonnees("serie", titre, s, dossier, s.get("tmdbId"))          # audits-20261227
            try:
                fichiers = get("sonarr", "episodefile?seriesId=%d" % s["id"])
            except Exception as e:
                self.noter("source-indisponible", titre, "fichiers d'épisodes illisibles (%s)" % type(e).__name__)
                continue
            for f in fichiers:
                self.nommage("episode", "%s %s" % (s.get("title"), os.path.basename(f.get("relativePath") or "")), f.get("path"), dossier, s.get("tmdbId"))
                self.fichier_arr("episode", "%s %s" % (s.get("title"), os.path.basename(f.get("relativePath") or "")), f.get("path"),
                                 f.get("size") or 0, s.get("runtime") or 0, dossier, s.get("tmdbId"))
            if dossier and not (self.sans_trident and dossier.startswith(TRIDENT + "/")):
                self.doublons_serie(s.get("title"), dossier, s.get("tmdbId"))
        for tv, l in par_tvdb.items():
            if len(l) > 1:
                self.noter("doublon-arr", l[0], "%d entrées Sonarr pour tvdb %s" % (len(l), tv))
        for d, l in par_dossier.items():
            if len(l) > 1:
                self.noter("doublon-arr", l[0], "%d séries Sonarr dans le même dossier : %s" % (len(l), " | ".join(l)), d)
        return series

    # ---- un fichier annoncé par une application
    def fichier_arr(self, genre, titre, chemin, taille, runtime, dossier, tmdb):
        if not chemin:
            return
        c = canonique(chemin)
        self.geres.add(c)
        cle = "films_fichiers" if genre == "film" else "episodes_fichiers"
        self.compteurs["attendu"][cle] = self.compteurs["attendu"].get(cle, 0) + 1
        sur_trident = c.startswith(TRIDENT + "/")
        if sur_trident and self.sans_trident:
            return
        if dossier and not c.startswith(dossier.rstrip("/") + "/"):
            self.noter("association", titre, "fichier rangé hors du dossier du titre (%s)" % dossier, c, tmdb=tmdb)
        st = self.compteurs["disque"]["stockage"]
        if distant(c):      # chemin déjà sur le montage distant : compté, jamais lu
            st["distant"] += 1
            self.juger_taille(genre, titre, taille, runtime, c, tmdb)
            return
        if os.path.islink(c):
            stockage, casse = etat_lien(c, self.verifier_distant)
            st["distant" if stockage == "distant" else "pool"] += 1
            if casse:
                self.noter("lien-casse", titre, "fichier de %s : la cible du lien n'existe pas" % ("Radarr" if genre == "film" else "Sonarr"), c, tmdb=tmdb)
        elif os.path.exists(c):
            st["trident" if sur_trident else "pool" if c.startswith(POOL + "/") else "autre"] += 1
            try:
                reelle = os.stat(c).st_size
            except OSError:
                reelle = None
            if taille and reelle is not None and reelle != taille:
                self.noter("taille-ecart", titre, "%d Mo sur le disque, %d Mo connus de l'application" % (reelle // MO, taille // MO), c, tmdb=tmdb)
        else:
            self.noter("fichier-absent", titre, "connu de %s, introuvable sur le disque" % ("Radarr" if genre == "film" else "Sonarr"), c, tmdb=tmdb)
            return
        self.juger_taille(genre, titre, taille, runtime, c, tmdb)

    def juger_taille(self, genre, titre, taille, runtime, chemin, tmdb):
        if not taille:
            return
        mo = taille / MO
        if genre == "film":
            # reprise-20261227 : débit par minute plutôt qu'un plancher fixe de 700 Mo (premier passage réel : ~200 films du Trident
            # « CD » de 690-699 Mo et des courts métrages signalés à tort) ; 4 Mo/min ≈ 530 kbit/s tout compris
            trop_petit = (runtime >= 40 and mo / runtime < 4) or (0 < runtime < 40 and mo / runtime < 1.5) or (not runtime and mo < 300)
            trop_gros = mo > 200 * 1024
        else:
            # reprise-20261227 : idem par minute (dessins animés de 11-12 min à 26-38 Mo signalés à tort par le plancher de 40 Mo)
            trop_petit = (runtime and mo / runtime < 2) or (not runtime and mo < 40)
            trop_gros = mo > 40 * 1024
        if trop_petit or trop_gros:
            self.noter("taille", titre, "%s : %d Mo pour %s min annoncées" % ("très petit" if trop_petit else "très gros", mo, runtime or "?"), chemin, tmdb=tmdb)

    # ---- doublons dans les dossiers des titres gérés (listage seulement)
    def doublons_film(self, titre, dossier, tmdb):
        try:
            v = [n for n in os.listdir(dossier) if VIDEO.search(n) and not EXTRAS.search(n) and not n.startswith("._")]
        except OSError:
            return
        if len(v) > 1:
            self.noter("doublon-film", titre, "%d vidéos : %s" % (len(v), " | ".join(sorted(v))), dossier, tmdb=tmdb)

    def doublons_serie(self, titre, dossier, tmdb):
        ep = {}
        for rac, dirs, fs in os.walk(dossier):
            dirs[:] = [d for d in dirs if not d.startswith(".") and not EXTRAS.search(d)]
            for n in fs:
                m = EPISODE.search(n)
                if m and VIDEO.search(n) and not EXTRAS.search(n) and not n.startswith("._"):
                    ep.setdefault((int(m.group(1)), int(m.group(2))), []).append(n)
        for (s_, e_), noms in sorted(ep.items()):
            if len(noms) > 1:
                self.noter("doublon-episode", "%s S%02dE%02d" % (titre, s_, e_), "%d fichiers : %s" % (len(noms), " | ".join(sorted(noms))), dossier, tmdb=tmdb)

    # ---- outils hors Radarr/Sonarr (ARTE, séance)
    def geres_outils(self):
        n = 0
        for x in (lire_json(ARTE_FILE, {}).get("elements") or []):
            if isinstance(x, dict) and x.get("etat") == "telecharge" and x.get("chemin"):
                p = os.path.join(POOL, "documentaires-arte", x["chemin"])
                self.geres.add(canonique(p))
                n += 1
                if not os.path.lexists(p):
                    self.noter("fichier-absent", x.get("titre") or x["chemin"], "dans la file ARTE (téléchargé), introuvable sur le disque", p)
        self.compteurs["attendu"]["arte"] = n
        for nom in ("seance.json", ".precedent.json"):
            for it in (lire_json(os.path.join(POOL, "seance", nom), {}).get("items") or []):
                p = it.get("chemin_station") if isinstance(it, dict) else None
                if p:
                    self.geres.add(canonique(p.replace("/srv/media/library", POOL, 1)))

    # ---- versions gardées (garder-les-deux)
    def versions_gardees(self, d, films_ok):
        nom = os.path.basename(d)
        m = VERSION_GARDEE.match(nom)
        registre = {os.path.basename((v or {}).get("dossier") or "") for v in lire_json(GARDES, {}).values() if isinstance(v, dict)}
        if nom not in registre:
            self.noter("version-gardee-hors-registre", nom, "dossier voisin non inscrit dans config/qualite/garder-les-deux.json", d)
        else:
            self.noter("version-gardee", nom, "version %s" % m.group("version"), d)
        if films_ok and m.group("principal") not in self.dossiers_films:
            self.noter("version-gardee-sans-principal", nom, "aucun film Radarr dans « %s »" % m.group("principal"), d)

    # ---- parcours du pool
    def pool(self, films_ok, series_ok):
        if not self.disque_present(POOL):
            self.noter("source-indisponible", "pool WD", "%s vide ou absent : orphelins non jugés" % POOL)
            return
        disque = self.compteurs["disque"]
        maintenant = time.time()
        for racine in RACINES_POOL:
            base = os.path.join(POOL, racine)
            if not os.path.isdir(base):
                continue
            n_video = 0
            for rac, dirs, fs in os.walk(base):
                garde = []
                for d in dirs:
                    p = os.path.join(rac, d)
                    if os.path.islink(p):
                        if etat_lien(p, self.verifier_distant)[1]:
                            self.noter("lien-casse", d, "lien de dossier cassé", p)
                        continue
                    if d.startswith(".") or (racine != "seance" and EXTRAS.search(d)):
                        continue
                    if racine == "movies" and rac == base and VERSION_GARDEE.match(d):
                        self.versions_gardees(p, films_ok)
                    garde.append(d)
                dirs[:] = garde
                for n in fs:
                    p = os.path.join(rac, n)
                    lien = os.path.islink(p)
                    if DECHET.search(n) or n.startswith("._"):
                        self.noter("dechet", n, "fichier résiduel", p)
                        continue
                    if not VIDEO.search(n):
                        if lien and etat_lien(p, self.verifier_distant)[1]:
                            self.noter("lien-casse", n, "lien cassé (fichier annexe)", p)
                        continue
                    if EXTRAS.search(n) and racine != "seance":
                        continue
                    n_video += 1
                    if not lien:
                        try:
                            if os.path.getsize(p) == 0:
                                self.noter("dechet", n, "vidéo vide (0 octet)", p)
                                continue
                        except OSError:
                            continue
                    c = canonique(p)
                    if c in self.geres:
                        continue
                    if lien:
                        stockage, casse = etat_lien(p, self.verifier_distant)
                        if casse:
                            self.noter("lien-casse", n, "lien %s hors application, cible absente" % stockage, p)
                            continue
                    self.classer_hors(racine, base, rac, n, p, lien, films_ok, series_ok, maintenant)
            disque["videos_" + racine.replace("-", "_")] = n_video
        # liens du Trident vers le pool (séries déplacées) : seulement le premier niveau
        if not self.sans_trident:
            for sous in ("Séries", "Films"):
                d = os.path.join(TRIDENT, sous)
                try:
                    noms = os.listdir(d)
                except OSError:
                    continue
                for n in noms:
                    p = os.path.join(d, n)
                    if os.path.islink(p) and etat_lien(p, False)[1]:
                        self.noter("lien-casse", n, "lien du Trident vers le pool cassé", p)

    def classer_hors(self, racine, base, rac, n, p, lien, films_ok, series_ok, maintenant):
        rel = os.path.relpath(p, base)
        haut = rel.split("/")[0]
        if racine == "movies" and VERSION_GARDEE.match(haut):
            return      # versions gardées : rangées par versions_gardees()
        if racine == "seance":
            if haut == "clips":
                return  # clips d'ouverture de la séance (outil séance)
            self.noter("seance-ancienne", n, "hors de la séance en cours et de la précédente", p)
            return
        if racine == "arrivee-disques":
            try:
                age_h = (maintenant - os.lstat(p).st_mtime) / 3600
            except OSError:
                age_h = 0
            if age_h > ARRIVEE_ANCIENNE_H:
                self.noter("orphelin", n, "en attente dans arrivee-disques depuis %d h" % age_h, p)
            else:
                self.noter("arrivee-en-attente", n, "déposé il y a %d h" % age_h, p)
            return
        if racine == "documentaires-arte":
            self.noter("orphelin-arte", n, "absent de config/arte/file.json", p)
            return
        if (racine == "movies" and not films_ok) or (racine in ("tv", "trident-series") and not series_ok):
            return      # application injoignable : on ne juge pas
        # reprise-20261227 : un dossier {tmdb-N} hors Radarr alors que Radarr range ce même film ailleurs = copie en double probable
        double = ""
        m = ID_TMDB.search(haut) if racine == "movies" else None
        if m and int(m.group(1)) in self.films_tmdb:
            t, d = self.films_tmdb[int(m.group(1))]
            if d != os.path.join(base, haut):
                double = " ; même tmdb que « %s » rangé par Radarr dans %s : copie en double probable" % (t, d)
        self.noter("orphelin", rel, "%s, géré par aucune application%s" % ("lien vers le montage distant" if lien else "fichier local", double), p,
                   stockage="distant" if lien else "local")

    # ---- Kodi (copie locale du relevé)
    def kodi(self, films, series):
        r = lire_json(RELEVE, {})
        if not r or not isinstance(r.get("films"), list):
            self.sources["kodi"] = "relevé absent"
            return
        try:        # reprise-20261227 : « maj » entier (epoch) ; une valeur illisible = relevé très ancien, jamais une erreur
            age_h = (time.time() - float(r.get("maj") or 0)) / 3600
        except (TypeError, ValueError):
            age_h = 1e6
        self.sources["kodi"] = "relevé local (âge %d h%s)" % (age_h, ", ancien : écarts en information" if age_h > KODI_ANCIEN_H else "")
        kf = r.get("films") or []
        ks = r.get("series") or []
        self.compteurs["kodi"] = {"films": len(kf), "series": len(ks), "age_h": round(age_h, 1)}
        par = {}
        for f in kf:
            if str(f.get("tmdb") or "").isdigit():
                par.setdefault(str(f["tmdb"]), []).append(f)
        for tm, l in par.items():
            if len(l) > 1:
                self.noter("doublon-kodi", "%s (%s)" % (l[0].get("titre"), l[0].get("annee")), "%d fiches Kodi pour tmdb %s" % (len(l), tm), tmdb=int(tm))
        # audits-20261227 : fiche sans genre (champ « genres » présent mais vide : un relevé sans ce champ ne dit rien)
        for f in kf:
            if "genres" in f and not f.get("genres"):
                self.noter("meta-genres", "%s (%s)" % (f.get("titre"), f.get("annee")), "fiche film Kodi sans genre",
                           tmdb=int(f["tmdb"]) if str(f.get("tmdb") or "").isdigit() else None)
        for x in ks:
            if "genres" in x and not x.get("genres"):
                self.noter("meta-genres", x.get("titre"), "fiche série Kodi sans genre", tmdb=int(x["tmdb"]) if str(x.get("tmdb") or "").isdigit() else None)
        ancien = age_h > KODI_ANCIEN_H
        if films is not None:
            radarr_tm = {str(f.get("tmdbId")) for f in films if f.get("tmdbId")}
            for f in films:
                if f.get("hasFile") and str(f.get("tmdbId")) not in par:
                    self.noter("kodi-seul" if ancien else "absent-kodi", "%s (%s)" % (f.get("title"), f.get("year")),
                               "fichier présent, aucune fiche Kodi" + (" (relevé ancien)" if ancien else ""), tmdb=f.get("tmdbId"))
            for tm, l in par.items():
                if tm not in radarr_tm:
                    self.noter("kodi-seul", "%s (%s)" % (l[0].get("titre"), l[0].get("annee")), "fiche Kodi, pas dans Radarr", tmdb=int(tm))
        if series is not None:
            ktm = {str(s.get("tmdb")) for s in ks if s.get("tmdb")}
            for s in series:
                if (s.get("statistics") or {}).get("episodeFileCount") and s.get("tmdbId") and str(s["tmdbId"]) not in ktm:
                    self.noter("kodi-seul" if ancien else "absent-kodi", "%s (%s)" % (s.get("title"), s.get("year")),
                               "épisodes présents, aucune fiche série Kodi" + (" (relevé ancien)" if ancien else ""), tmdb=s.get("tmdbId"))

    def lancer(self):
        t0 = time.time()
        self.geres_outils()
        films = self.radarr()
        series = self.sonarr()
        self.pool(films is not None, series is not None)
        self.kodi(films, series)
        self.duree = round(time.time() - t0, 1)
        return films is not None and series is not None


# ---------------------------------------------------------------- sorties
def construire(rel, complet):
    cats = []
    for cat, l in rel.constats.items():
        if not l:
            continue
        titre, niveau, reco = CATS[cat]
        cats.append({"cat": cat, "titre": titre, "niveau": niveau, "n": len(l), "recommandation": reco,
                     "exemples": l[:PLAFOND], "tronque": max(0, len(l) - PLAFOND)})
    cats.sort(key=lambda c: (NIVEAU_ORDRE[c["niveau"]], -c["n"]))
    par_niveau = {n: sum(c["n"] for c in cats if c["niveau"] == n) for n in NIVEAU_ORDRE}
    return {"version": 1, "marqueur": "bibliotheque-reconciliation-20261226", "genere": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "duree_s": getattr(rel, "duree", None), "complet": complet, "sources": rel.sources, "compteurs": rel.compteurs,
            "par_niveau": par_niveau, "categories": cats,
            "garde_fous": "Lecture seule : requêtes GET vers Radarr/Sonarr locaux, listage des dossiers, copie locale du relevé Kodi. Rien n'est "
                          "supprimé, déplacé, renommé ni recherché ; la box et le montage distant ne sont pas contactés%s." %
                          (" (sauf vérification des liens distants demandée)" if rel.verifier_distant else "")}


def resume_md(r):
    L = ["# Audit des fichiers de la bibliothèque, %s" % r["genere"][:16].replace("T", " "), ""]
    if not r["complet"]:
        L += ["**Audit incomplet** : %s." % ", ".join("%s %s" % kv for kv in r["sources"].items() if kv[1] != "ok"), ""]
    a, d, k = r["compteurs"]["attendu"], r["compteurs"]["disque"], r["compteurs"].get("kodi") or {}
    st = d.get("stockage") or {}
    L += ["- Radarr/Sonarr : %s films avec fichier, %s fichiers d'épisodes, %s séries" %
          (a.get("films_avec_fichier", "?"), a.get("episodes_fichiers", "?"), a.get("series", "?")),
          "- Fichiers des applications : %s sur le montage distant, %s sur le pool, %s sur le Trident" %
          (st.get("distant", 0), st.get("pool", 0), st.get("trident", 0)),
          "- Kodi (relevé local) : %s films, %s séries" % (k.get("films", "?"), k.get("series", "?")),
          "- À traiter : %d · à vérifier : %d · pour information : %d" % (r["par_niveau"]["a-traiter"], r["par_niveau"]["a-verifier"], r["par_niveau"]["info"]),
          ""]
    noms = {"a-traiter": "à traiter", "a-verifier": "à vérifier", "info": "information"}
    for c in r["categories"]:
        L.append("## %s : %d (%s)" % (c["titre"], c["n"], noms[c["niveau"]]))
        L.append("Que faire : %s" % c["recommandation"])
        for e in c["exemples"][:PLAFOND_MD]:
            L.append("- %s%s" % (e["titre"], " : " + e["detail"] if e.get("detail") else ""))
        if c["n"] > PLAFOND_MD:
            L.append("- … et %d autre(s) (voir audit-fichiers.json)" % (c["n"] - PLAFOND_MD))
        L.append("")
    L.append("_%s_" % r["garde_fous"])
    return "\n".join(L) + "\n"


def ecrire(p, texte):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s." % os.path.basename(p), dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv):
    connus = {"--sortie", "--sans-trident", "--distant", "--stdout", "-h", "--help"}
    if any(x.startswith("-") and x not in connus for x in argv) or "-h" in argv or "--help" in argv:
        print(__doc__)
        return 2
    sortie = SORTIE
    if "--sortie" in argv:
        i = argv.index("--sortie")
        if i + 1 >= len(argv):
            print(__doc__)
            return 2
        sortie = argv[i + 1]
    rel = Releve(sans_trident="--sans-trident" in argv, verifier_distant="--distant" in argv)
    complet = rel.lancer()
    r = construire(rel, complet)
    md = resume_md(r)
    ecrire(os.path.join(sortie, "audit-fichiers.json"), json.dumps(r, ensure_ascii=False, indent=1))
    ecrire(os.path.join(sortie, "audit-fichiers.md"), md)
    if "--stdout" in argv:
        print(md)
    print("audit des fichiers : %d à traiter, %d à vérifier, %d pour information -> %s" %
          (r["par_niveau"]["a-traiter"], r["par_niveau"]["a-verifier"], r["par_niveau"]["info"], sortie))
    return 0 if complet else 1


if __name__ == "__main__":
    try:
        code = main(sys.argv[1:])
    except Exception:       # revue : une exception sortirait en 1 (« incomplet », accepté par l'unité) et masquerait la panne
        import traceback
        traceback.print_exc()
        code = 3
    sys.exit(code)
