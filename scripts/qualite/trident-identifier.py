#!/usr/bin/env python3
"""trident-identifier.py (trident-identifier-20261228) : propose une identification pour les fichiers du Trident que Kodi ne connaît pas.

Constat de kodi-coherence.py : des fichiers de Films/ et de Séries/ du Trident portent encore leur nom d'origine ; ni Radarr ni Sonarr ne
les connaissent, kodi-rattrapage.py ne les voit donc pas, et Kodi ne les a jamais reconnus. Cet outil les liste (même logique que
kodi-coherence.py, dont il réutilise l'analyse), propose pour chacun un titre, une année, une fiche TMDb, un niveau de confiance et une
action, et n'écrit un .nfo que pour les lignes « sûr » que le propriétaire a cochées lui-même.

AUCUN NOM NE SORT DE LA STATION SANS LISTE VALIDÉE (sortie-privee-20261229). Par défaut l'outil ne consulte AUCUNE base de fiches : il fait
le relevé local, relit son cache sur disque, et écrit A-VALIDER.txt, une ligne « - [ ] » par titre candidat. Une consultation (Radarr
movie/lookup, qui interroge l'extérieur, ou TMDb) n'est faite QUE pour les lignes cochées « [x] » à la main dans ce fichier, et seulement
avec l'option explicite --chercher-valides. Le filtre « enregistrement personnel » reste appliqué en plus : une ligne cochée qui y
ressemble (ou un bonus, un épisode, une clé inconnue, un titre retouché) est refusée, et l'outil le dit.

usage : trident-identifier.py [--simuler] [--releve FICHIER]   (défaut) relevé local, AUCUNE demande à une base de fiches ; écrit A-VALIDER.txt
                                                               (candidats à cocher), PROPOSITIONS.md, PROPOSITIONS.json et CHOIX.md d'après
                                                               le seul cache (rien de coché ; les coches déjà posées sont gardées)
        trident-identifier.py [--simuler] --chercher-valides [--releve FICHIER]
                                                               même relevé, et consulte la base de fiches pour les SEULS titres cochés
                                                               « [x] » dans A-VALIDER.txt ; les refus sont affichés
        trident-identifier.py --appliquer                      écrit SEULEMENT les .nfo des lignes « sûr » ET cochées dans CHOIX.md ; journal
                                                               de retour sous sauvegardes/trident-identifier/
        trident-identifier.py --retour [JOURNAL]               retire les .nfo écrits par le dernier --appliquer (ou par le journal nommé),
                                                               seulement s'ils sont restés tels qu'écrits
        --releve FICHIER : relevé Kodi déjà enregistré (même forme que kodi-coherence.py --releve) ; la box n'est alors pas interrogée.

Ce que l'outil fait, et rien d'autre :
  - liste : relevé Kodi en LECTURE SEULE (les quatre lectures de kodi-coherence.py, mêmes gardes : verrou, lecture en cours, télécommande),
    puis parcours de Films/ et Séries/ du Trident. Les dossiers privés (« Dossier privé 1 », « Dossier privé 2 », « Dossier privé 3 », tout nom
    contenant « priv » ou « coffre », dossiers cachés) sont écartés AVANT d'être ouverts : jamais listés, jamais lus ;
  - nom -> titre et année : analyseur maison (guessit n'est pas installé sur la station) ;
  - fiche : la base de fiches TMDb. Clé TMDb personnelle (secrets/tmdb.env, TMDB_API_KEY, jamais affichée) si elle existe ; sinon la
    consultation de fiches de Radarr (GET movie/lookup : métadonnées seulement, aucun indexeur, aucune recherche de version, rien n'est
    ajouté à Radarr), comme arrivee-disques.py. Une pause entre deux demandes, un cache sur disque : un second passage ne redemande rien.
    Seulement avec --chercher-valides, et seulement pour les titres cochés dans A-VALIDER.txt (le terme envoyé est le titre lu de la ligne,
    avec son année, puis sans, puis sans l'article de tête) ;
  - jamais demandé à l'extérieur, même coché : un enregistrement personnel (nom horodaté d'un appareil, « spectacle » : filtre heuristique,
    d'où la liste à valider), un bonus, un épisode de série, un fichier d'un dossier privé ;
  - durée : ffprobe sur les en-têtes seulement (conteneur media-dovi:1 sans réseau, Films/ monté en lecture seule, ionice -c3 nice -n19) ;
  - confiance : « sûr » = titre exact ET (année du nom exacte, ou un seul film de ce titre et durée concordante) ; « probable » = titre
    exact sans seconde preuve, ou titre approchant ; « inconnu » = le reste. Une série, un bonus, une partie (CD1, Partie 2) ne sont
    jamais « sûr » ;
  - action proposée : « nfo » (adresse de la fiche TMDb, même forme que les .nfo d'arrivee-disques.py : Kodi complète en français au scan
    suivant) ou « laisser hors de Kodi » (bonus, extrait, partie, enregistrement personnel, doublon d'un titre déjà dans Kodi, série) ;
  - --appliquer : n'écrit que des .nfo NEUFS (jamais de remplacement), à côté d'un fichier inchangé depuis le rapport ; aucun fichier
    média n'est déplacé, renommé, modifié ni supprimé ; aucun scan Kodi n'est demandé ; --retour ne retire que ce que l'outil a écrit.
Code 0 : fait (ou relevé reporté : box occupée) ; 1 : erreur ; 2 : usage."""
import collections, difflib, hashlib, importlib.util, json, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.dirname(ICI))
E = os.environ.get
CHANTIER = "trident-identifier-20261228"
FILMS = E("TRIDENT_ID_FILMS", "/srv/media/trident/Films").rstrip("/")
SERIES = E("TRIDENT_ID_SERIES", "/srv/media/trident/Séries").rstrip("/")
MONTAGE = E("TRIDENT_ID_MONTAGE", "/srv/media/trident")           # vide : pas de contrôle de montage (essais)
SORTIE = E("TRIDENT_ID_SORTIE", PILE + "/plan/" + CHANTIER)
SAUV = E("TRIDENT_ID_SAUVEGARDES", PILE + "/sauvegardes/trident-identifier")
CACHE = E("TRIDENT_ID_CACHE", SAUV + "/cache.json")
FAUX = E("TRIDENT_ID_FAUX", "")                                   # essais : JSON {"fiches": {terme: [fiches]}, "durees": {chemin: secondes}} ; ni réseau ni docker
PAUSE = float(E("TRIDENT_ID_PAUSE_S", "1.0"))
RADARR = E("TRIDENT_ID_RADARR", "http://127.0.0.1:7878/api/v3")
TMDB = "https://api.themoviedb.org/3"
IMAGE_SONDE = "media-dovi:1"
UID, GID = 985, 966                                               # compte media (PUID / PGID de la pile)

# mêmes noms que scripts/qualite/menage-pool.py et scripts/trident/doublons-liste.py ; le motif couvre aussi les dossiers cachés privés, « Privé », « private »
PRIVES = ("Dossier privé 1", "Dossier privé 2", "Dossier privé 3", "$RECYCLE.BIN", "System Volume Information")
RX_PRIVE = re.compile(r"priv|coffre(?![a-z])|" + "|".join("^%s$" % re.escape(x) for x in PRIVES[:3]), re.I)   # « Coffret » (de films) n'est pas privé ; 3 premiers noms de PRIVES, sans la casse
# jamais envoyé à une base de fiches : enregistrement personnel
RX_PERSO = re.compile(r"^\d{4}-\d{2}-\d{2}[ _]\d{2}[.h:]\d{2}|^(IMG|VID|MVI|DSC|MOV|GOPR)[_-]?\d{3,}|spectacle", re.I)
RX_BONUS = re.compile(r"\[bonus\]|(?:^|[ ._-])(bonus|making[ ._-]?of|bande[ ._-]annonce|teaser)(?:[ ._-]|$)", re.I)
RX_PARTIE = re.compile(r"(?:^|[ ._-])(?:cd[ ._-]?0?(\d)|partie[ ._-]?(\d+)|part[ ._-]?(\d+)|(\d)-\d)(?=[ ._-]|$)", re.I)
RX_AN = re.compile(r"(?<!\d)(19\d\d|20\d\d)(?!\d)")
RX_ID = re.compile(r"[{\[](tmdb|tvdb|imdb)-(\w+)[}\]]", re.I)
RX_TECH = re.compile(r"(?:^|(?<=[ ._\-(\[]))(2160p|1080[pi]|720p|480p|576p|4k|uhd|hdr\d*|bluray|blu-ray|bdrip|brrip|dbdrip|dvdrip|dvd|webrip|web-dl|web|"
                     r"hdtv|tvrip|remux|x26[45]|h26[45]|hevc|xvid|divx|multi|truefrench|french|vff|vfq|vfi|vf|vostfr|vost|vo|iso|hd|complet|entier|"
                     r"integral|documentaire|documentary|tf1|doc)(?=$|[ ._\-)\]])", re.I)
RX_CHAINE = re.compile(r"^(?:france ?[2-5o]|arte|tf1|m6|canal ?\+?)\s+-\s+", re.I)
RX_SAGA = re.compile(r"^marvel studios \d+\s+", re.I)
RX_PAYS = re.compile(r"\((?:france|usa|uk|us|fr)\)", re.I)
SXXEYY = re.compile(r"\bS(\d{1,3})[-_. ]?E(\d{1,4})", re.I)
AN_MAX = time.localtime().tm_year + 1
RX_VALIDER = re.compile(r"^- \[([ xX])\] ([0-9a-f]{8}) \| (.*?) \| (\d{4}|-) \| ")      # A-VALIDER.txt : case, clé, titre lu, année lue
RX_LIGNE = re.compile(r"^- \[([ xX])\] ([0-9a-f]{8}) \| ([^|]+?) \| tmdb-(\d+) \| ")
ENTETE_NFO = "https://www.themoviedb.org/movie/%d\n"


class Usage(Exception):
    pass


# --------------------------------------------------------------------------------------------------------------------------- dossiers privés
def prive(nom):
    return nom in PRIVES or bool(RX_PRIVE.search(nom))


def chemin_prive(chemin):
    return any(prive(x) for x in chemin.split("/") if x)


def coherence():
    """Module kodi-coherence.py (nom à tiret), avec un parcours qui écarte les dossiers privés avant de les ouvrir."""
    s = importlib.util.spec_from_file_location("kodi_coherence", os.path.join(os.path.dirname(ICI), "kodi-coherence.py"))
    kc = importlib.util.module_from_spec(s)
    s.loader.exec_module(kc)

    def fichiers_station(p):
        out = []
        if chemin_prive(p[1]):
            return out
        for r, ds, fs in os.walk(p[1]):
            ds[:] = sorted(d for d in ds if d.lower() not in kc.DOSSIERS_BONUS and not d.startswith(".") and not prive(d))
            for f in sorted(fs):
                if f.lower().endswith(kc.VIDEOS) and not f.startswith(".") and not kc.BONUS.search(os.path.splitext(f)[0]):
                    loc = os.path.join(r, f)
                    out.append((p[0] + loc[len(p[1]):], loc))
        return out
    kc.fichiers_station = fichiers_station
    return kc


def perimetres(kc):
    films, series = (next(p for p in kc.PERIMETRES if p[2] == n) for n in ("trident-films", "trident-series"))
    return [(films[0], FILMS + "/", films[2], "film", [FILMS], MONTAGE or None),
            (series[0], SERIES + "/", series[2], "serie", [SERIES], MONTAGE or None)]


# ----------------------------------------------------------------------------------------------------------------------- analyse du nom
def norme(t):
    t = "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c)).lower().replace("œ", "oe").replace("æ", "ae")
    return " ".join(x for x in re.sub(r"[\W_]+", " ", re.sub(r"['’`]", "", t)).split() if x not in ("and", "et"))


def analyser_nom(rel):
    """Chemin relatif -> {titre, annee, bonus, partie, perso}. Le nom est une donnée : il n'est que découpé, jamais interprété autrement."""
    dossiers = [d for d in os.path.dirname(rel).split("/") if d]
    stem = os.path.splitext(os.path.basename(rel))[0]
    stem = re.sub(r"\.(avi|mkv|mp4|ts)$", "", stem, flags=re.I)             # « x.avi.mp4 »
    perso = bool(RX_PERSO.search(stem)) or any(RX_PERSO.search(d) for d in dossiers)
    bonus = bool(RX_BONUS.search(stem)) or any(d.lower() == "bonus" for d in dossiers)
    m = RX_PARTIE.search(stem)
    partie = next((int(g) for g in m.groups() if g), None) if m else None
    t = RX_ID.sub(" ", stem)
    t = re.sub(r"\[[^\]]*\]", " ", t)
    if "." in t and " " not in t.strip() or t.count(".") >= 3:
        t = t.replace(".", " ")
    t = RX_PAYS.sub(" ", t.replace("_", " "))
    annee = None
    ms = list(re.finditer(r"\((19\d\d|20\d\d)\)", t)) or [x for x in RX_AN.finditer(t) if x.start() > 0]
    ms = [x for x in ms if 1900 <= int(x.group(1)) <= AN_MAX]
    if ms:
        annee, t = int(ms[-1].group(1)), t[:ms[-1].start()]
    if m:
        t = RX_PARTIE.sub(" ", t)
    x = RX_TECH.search(t)
    if x and x.start() > 0:
        t = t[:x.start()]
    t = RX_SAGA.sub("", RX_CHAINE.sub("", re.sub(r"\s+", " ", t).strip(" .-_([")))
    t = re.sub(r"\s+", " ", t.replace("’", "'")).strip(" .-_([")
    return {"titre": t, "annee": annee, "bonus": bonus, "partie": partie, "perso": perso}


# ------------------------------------------------------------------------------------------------------------------------ base de fiches
class Fiches:
    """Consultation de fiches de films, avec cache sur disque et pause entre deux demandes. Rien n'est écrit ailleurs que dans le cache."""

    def __init__(self):
        self.faux = None
        if FAUX:
            with open(FAUX, encoding="utf-8") as f:
                self.faux = json.load(f)
        try:
            with open(CACHE, encoding="utf-8") as f:
                self.cache = json.load(f)
        except (OSError, ValueError):
            self.cache = {}
        self.cache.setdefault("fiches", {})
        self.cache.setdefault("durees", {})
        self.demandes = self.du_cache = self.retenues = 0
        self.dernier = 0.0
        self.cle_tmdb = None
        self.pannes = 0

    def enregistrer(self):
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        tmp = CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False)
        os.replace(tmp, CACHE)

    def _http(self, url, entetes=None):
        attente = PAUSE - (time.time() - self.dernier)
        if attente > 0:
            time.sleep(attente)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=dict(entetes or {}, Accept="application/json")), timeout=45) as f:
                return json.load(f)
        finally:
            self.dernier = time.time()

    @staticmethod
    def _reduire(f):
        return {"title": f.get("title"), "originalTitle": f.get("originalTitle") or f.get("original_title"),
                "year": f.get("year") or int((f.get("release_date") or "0")[:4] or 0), "secondaryYear": f.get("secondaryYear"),
                "tmdbId": f.get("tmdbId") or f.get("id"), "imdbId": f.get("imdbId"), "runtime": f.get("runtime") or 0,
                "alt": [a.get("title") for a in (f.get("alternateTitles") or [])[:60] if a.get("title")]}

    def chercher(self, terme, permis=False):
        """-> [fiches réduites] pour un terme (titre, ou « titre année »). Une panne = liste vide, non gardée en cache.
        Sans « permis » (titre coché dans A-VALIDER.txt ET --chercher-valides), seul le cache répond : None = non cherché, RIEN n'est envoyé."""
        c = self.cache["fiches"].get(terme)
        if c is not None:
            self.du_cache += 1
            return c["r"]
        if not permis:                              # la seule porte vers l'extérieur (faux, TMDb, Radarr) est après cette ligne
            self.retenues += 1
            return None
        if self.faux is not None:
            self.demandes += 1
            with open(FAUX + ".demandes", "a", encoding="utf-8") as f:
                f.write(terme + "\n")
            r = [self._reduire(x) for x in self.faux.get("fiches", {}).get(terme, [])]
        else:
            if self.pannes >= 5:
                return []
            import lib_commun as lc
            if self.cle_tmdb is None:
                self.cle_tmdb = lc.env("TMDB_API_KEY", fichiers=("tmdb.env",)) or ""
            self.demandes += 1
            try:
                if self.cle_tmdb:
                    m = re.fullmatch(r"(.*) (\d{4})", terme)
                    q = {"api_key": self.cle_tmdb, "language": "fr-FR", "query": m.group(1) if m else terme}
                    if m:
                        q["year"] = m.group(2)
                    brut = (self._http(TMDB + "/search/movie?" + urllib.parse.urlencode(q)) or {}).get("results") or []
                    r = [dict(self._reduire(x), tmdbId=x.get("id"), title=x.get("title")) for x in brut[:20]]
                else:
                    brut = self._http(RADARR + "/movie/lookup?term=" + urllib.parse.quote(terme), {"X-Api-Key": lc.env("RADARR_API_KEY") or ""}) or []
                    r = [self._reduire(x) for x in brut[:20]]
            except (OSError, ValueError, urllib.error.URLError) as ex:
                self.pannes += 1
                print("  fiche indisponible (%s) : réessayée au prochain passage" % type(ex).__name__, file=sys.stderr)
                return []
        self.cache["fiches"][terme] = {"quand": time.strftime("%F"), "r": r}
        return r

    def duree(self, loc, racine):
        """Durée en secondes lue dans les en-têtes (None si illisible). Cache par chemin, taille et date."""
        try:
            st = os.stat(loc)
        except OSError:
            return None
        cle = "%s|%d|%d" % (loc, st.st_size, int(st.st_mtime))
        if cle in self.cache["durees"]:
            return self.cache["durees"][cle]
        if self.faux is not None:
            d = self.faux.get("durees", {}).get(loc[len(racine) + 1:])
        else:
            d = None
            cmd = ["docker", "run", "--rm", "--network", "none", "--log-driver", "none", "--user", "%d:%d" % (UID, GID), "--cap-drop", "ALL",
                   "--security-opt", "no-new-privileges", "--read-only", "--memory", "512m", "--cpus", "1", "--cpu-shares", "2",
                   "-v", "%s:/sonde:ro" % racine, "--entrypoint", "ionice", IMAGE_SONDE, "-c3", "nice", "-n19",
                   "ffprobe", "-v", "error", "-of", "json", "-show_entries", "format=duration", "/sonde/" + loc[len(racine) + 1:]]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=120)
                d = float(json.loads(r.stdout or "{}").get("format", {}).get("duration") or 0) or None
            except (OSError, ValueError, subprocess.TimeoutExpired):
                d = None
        self.cache["durees"][cle] = d
        return d


def titres_fiche(f):
    return {norme(t) for t in [f.get("title"), f.get("originalTitle")] + list(f.get("alt") or []) if t} - {""}


def duree_concorde(duree_s, runtime_min):
    """True / False, ou None si l'une des deux durées manque."""
    if not duree_s or not runtime_min:
        return None
    d = duree_s / 60.0
    return abs(d - runtime_min) <= max(8.0, 0.10 * runtime_min)


def identifier_film(nom, duree_s, fiches, permis=False):
    """-> (fiche ou None, confiance, raison). Ne décide de rien : une proposition. Sans « permis », seul le cache est lu."""
    titre, an = nom["titre"], nom["annee"]
    t = norme(titre)
    if len(t) < 2:
        return None, "inconnu", "aucun titre lisible dans le nom"
    candidats = collections.OrderedDict()
    # la consultation de Radarr exige tous les mots : troisième essai sans l'article de tête ni la ponctuation, seulement si rien d'exact
    nu = re.sub(r"^(les|le|la|l|un|une|the|a) ", "", t)
    exacts, non_cherche = [], False
    for terme in (["%s %d" % (titre, an)] if an else []) + [titre] + ([nu] if nu and nu != titre.lower() else []):
        if exacts and terme == nu:
            break
        trouve = fiches.chercher(terme, permis)
        if trouve is None:
            non_cherche = True
            continue
        for f in trouve:
            if f.get("tmdbId"):
                candidats.setdefault(f["tmdbId"], f)
        exacts = [f for f in candidats.values() if t in titres_fiche(f)]
    libelle = lambda f: "%s (%s)" % (f.get("title"), f.get("year") or "?")
    if an:
        bons = [f for f in exacts if an in (f.get("year"), f.get("secondaryYear"))]
        if len(bons) == 1:
            c = duree_concorde(duree_s, bons[0].get("runtime"))
            if c is False:
                return bons[0], "probable", "titre et année exacts, mais la durée du fichier (%d min) ne concorde pas avec la fiche (%d min)" % (
                    duree_s / 60, bons[0]["runtime"])
            return bons[0], "sûr", "titre et année exacts, un seul film" + (" ; durée concordante" if c else "")
        if len(bons) > 1:
            return None, "inconnu", "plusieurs films de ce titre et de cette année : " + ", ".join("%s tmdb-%s" % (libelle(f), f["tmdbId"]) for f in bons[:4])
        proches = [f for f in exacts if f.get("year") and abs(f["year"] - an) <= 1]
        if len(proches) == 1:
            return proches[0], "probable", "titre exact, année voisine (nom : %d, fiche : %s)" % (an, proches[0]["year"])
    if exacts:
        accord = [f for f in exacts if duree_concorde(duree_s, f.get("runtime"))]
        if len(exacts) == 1 and not an:
            c = duree_concorde(duree_s, exacts[0].get("runtime"))
            if c:
                return exacts[0], "sûr", "titre exact, un seul film de ce titre, durée concordante (pas d'année dans le nom)"
            return exacts[0], "probable", "titre exact, un seul film de ce titre, pas d'année dans le nom" + (
                " ; durée du fichier %d min, fiche %d min" % (duree_s / 60, exacts[0]["runtime"]) if c is False else " ; durée non vérifiable")
        if len(exacts) == 1:
            return exacts[0], "probable", "titre exact, mais l'année du nom (%s) n'est pas celle de la fiche (%s)" % (an, exacts[0].get("year"))
        if len(accord) == 1:
            return accord[0], "probable", "plusieurs films de ce titre (%s) ; la durée désigne celui-ci" % ", ".join(libelle(f) for f in exacts[:4])
        return None, "inconnu", "plusieurs films de ce titre : " + ", ".join("%s tmdb-%s" % (libelle(f), f["tmdbId"]) for f in exacts[:4])
    meilleur, note = None, 0.0
    for f in candidats.values():
        n = max((difflib.SequenceMatcher(None, t, x).ratio() for x in titres_fiche(f)), default=0.0)
        if n > note:
            meilleur, note = f, n
    if meilleur and note >= 0.88 and (not an or not meilleur.get("year") or abs(meilleur["year"] - an) <= 1):
        return meilleur, "probable", "titre approchant (%d %%)" % round(note * 100)
    if non_cherche:
        return None, "inconnu", "non cherché : titre à cocher dans A-VALIDER.txt, puis --chercher-valides (aucun nom ne sort sans liste validée)"
    return None, "inconnu", "aucune fiche de ce titre" if candidats or fiches.pannes == 0 else "base de fiches indisponible"


# --------------------------------------------------------------------------------------------------------------------------- propositions
def cle_de(perimetre, rel):
    return hashlib.sha1(("%s/%s" % (perimetre, rel)).encode()).hexdigest()[:8]


def proposer(absents, releve, kc, perim, fiches, valides=None, suivi=None):
    """Fichiers absents de Kodi -> lignes de proposition (dicts). Aucune écriture hors du cache.
    valides : {clé: (titre, année)} des lignes cochées de A-VALIDER.txt (vide ou None : aucune consultation, le cache seul).
    suivi : {"candidats": [(clé, titre lu, année lue, fichier)], "refus": [(clé, raison)]}, rempli ici."""
    valides = dict(valides or {})
    suivi = suivi if suivi is not None else {}
    candidats, refus = suivi.setdefault("candidats", []), suivi.setdefault("refus", [])
    films_kodi = {}
    for m in (releve.get("movies") or {}).get("movies") or []:
        t = (m.get("uniqueid") or {}).get("tmdb")
        if t:
            films_kodi.setdefault(str(t), m)
    series_kodi = {}
    for s in (releve.get("tvshows") or {}).get("tvshows") or []:
        nom, loc = kc.local_de(s.get("file") or "", perim)
        if nom == "trident-series":
            series_kodi[loc[len(SERIES) + 1:].strip("/").split("/")[0]] = s
    lignes = []
    for a in absents:
        genre = "film" if a["perimetre"] == "trident-films" else "serie"
        racine = FILMS if genre == "film" else SERIES
        rel, loc = a["fichier"], racine + "/" + a["fichier"]
        if chemin_prive(rel):
            continue
        nom = analyser_nom(rel)
        try:
            taille = os.lstat(loc).st_size
        except OSError:
            taille = None
        nfo_la = os.path.lexists(os.path.splitext(loc)[0] + ".nfo")
        L = {"cle": cle_de(a["perimetre"], rel), "perimetre": a["perimetre"], "genre": genre, "fichier": rel, "dossier": a["dossier"],
             "taille": taille, "titre_lu": nom["titre"], "annee_lue": nom["annee"], "titre": "", "annee": None, "tmdb": None, "imdb": None,
             "duree_min": None, "nfo_present": nfo_la, "confiance": "inconnu", "raison": "", "action": "laisser", "motif": ""}
        lignes.append(L)
        coche = valides.pop(L["cle"], None)
        if genre == "serie":
            if coche:
                refus.append((L["cle"], "épisode ou fichier d'une série : jamais demandé à une base de fiches"))
            s = series_kodi.get(rel.split("/")[0])
            if s:
                L["titre"], L["tmdb"] = s.get("title") or s.get("label") or "", (s.get("uniqueid") or {}).get("tmdb")
            base = os.path.basename(rel)
            e = SXXEYY.search(base)
            if nom["bonus"]:
                L["raison"], L["motif"] = "bonus d'une série (dossier connu de Kodi)" if s else "bonus d'une série", "bonus : pas un épisode"
            elif e:
                L["confiance"] = "probable" if s else "inconnu"
                L["raison"] = "série du dossier" + (" connue de Kodi" if s else " inconnue de Kodi") + ", épisode S%02dE%02d lu dans le nom" % (int(e.group(1)), int(e.group(2)))
                L["motif"] = "à analyser : le nom est au bon format, Kodi n'a pas trouvé cet épisode dans la fiche de la série (numérotation différente ?)"
            elif re.search(r"(?:^|[ ._-])doc(?:[ ._-]|$)|documentaire", base, re.I):
                L["raison"], L["motif"] = "documentaire rangé dans le dossier d'une série", "hors série : pas un épisode"
            else:
                L["raison"] = "pas de numéro SxxEyy dans le nom" + (" ; fiche .nfo déjà à côté" if nfo_la else "")
                L["motif"] = "un .nfo ne suffit pas : Kodi lit le numéro d'épisode dans le NOM du fichier ; renommer est hors de cet outil"
            continue
        if nom["perso"] or RX_PERSO.search(nom["titre"]):
            if coche:
                refus.append((L["cle"], "ressemble à un enregistrement personnel (nom horodaté ou « spectacle ») : refusé bien que coché, rien n'est envoyé"))
            L["raison"], L["motif"] = "enregistrement personnel (nom horodaté ou « spectacle ») : jamais demandé à une base de fiches", "enregistrement personnel"
            continue
        if nom["bonus"]:
            if coche:
                refus.append((L["cle"], "bonus ou extrait : jamais demandé à une base de fiches"))
            L["raison"], L["motif"] = "bonus ou extrait d'un coffret (dossier ou nom)", "bonus / extrait"
            continue
        permis = False
        if len(norme(nom["titre"])) >= 2:
            ecrit = (cellule(nom["titre"]), str(nom["annee"] or "-"))
            candidats.append((L["cle"],) + ecrit + (rel,))
            if coche == ecrit:
                permis = True
            elif coche:
                refus.append((L["cle"], "le titre ou l'année de la ligne cochée n'est pas celui du relevé (ne change que la case)"))
        elif coche:
            refus.append((L["cle"], "aucun titre lisible dans le nom"))
        duree = fiches.duree(loc, FILMS) if not rel.lower().endswith(".iso") else None
        L["duree_min"] = round(duree / 60) if duree else None
        f, conf, raison = identifier_film(nom, duree, fiches, permis)
        L["confiance"], L["raison"] = conf, raison
        if f:
            L["titre"], L["annee"], L["tmdb"], L["imdb"] = f.get("title") or "", f.get("year") or None, int(f["tmdbId"]), f.get("imdbId")
        if nom["partie"] is not None:
            if L["confiance"] == "sûr":
                L["confiance"] = "probable"
            L["raison"] += " ; fichier en plusieurs parties (partie %d)" % nom["partie"]
            L["motif"] = "partie d'un ensemble : un .nfo par partie ferait plusieurs fiches"
        elif nfo_la:
            L["motif"] = "un .nfo est déjà à côté du fichier : rien à écrire ; à analyser (pourquoi Kodi l'ignore)"
        elif f and str(f["tmdbId"]) in films_kodi:
            L["motif"] = "doublon : ce film est déjà dans Kodi (%s)" % os.path.basename(urllib.parse.unquote((films_kodi[str(f["tmdbId"])].get("file") or "").rstrip("/")))
        elif f and duree and f.get("runtime") and duree / 60.0 < 0.5 * f["runtime"]:
            if L["confiance"] == "sûr":
                L["confiance"] = "probable"
            L["motif"] = "extrait probable : %d min pour un film de %d min" % (duree / 60, f["runtime"])
        elif not f:
            L["motif"] = ("court (%s) : extrait probable" % ("%d min" % (duree / 60) if duree >= 60 else "%d s" % duree)) if duree and duree < 20 * 60 else \
                "aucune fiche TMDb sûre (captation, émission, fichier de travail) ; une fiche locale sans TMDb reste possible, hors de cet outil"
        else:
            L["action"] = "nfo"
            L["motif"] = "nfo minimal à côté du fichier (adresse de la fiche tmdb-%d)" % L["tmdb"]
    refus.extend((cle, "clé inconnue du relevé (ligne ajoutée, fichier privé, déjà connu de Kodi ou disparu)") for cle in sorted(valides))
    return lignes


def cochable(L):
    return L["genre"] == "film" and L["confiance"] == "sûr" and L["action"] == "nfo" and bool(L["tmdb"]) and not L["nfo_present"]


def cellule(t):
    return str("" if t is None else t).replace("|", "¦").replace("\n", " ").replace("`", "'")


def rapport(lignes, quand):
    c = collections.Counter(L["confiance"] for L in lignes)
    a = collections.Counter(L["action"] for L in lignes)
    T = ["# Trident : fichiers absents de Kodi, propositions d'identification", "",
         "Relevé du %s par `scripts/qualite/trident-identifier.py --simuler`. **Rien n'a été écrit sur le Trident ni sur la box.**" % quand, "",
         "- Fichiers absents de Kodi : **%d** (%d sous Films/, %d sous Séries/)." % (
             len(lignes), sum(L["genre"] == "film" for L in lignes), sum(L["genre"] == "serie" for L in lignes)),
         "- Confiance : **%d sûr**, **%d probable**, **%d inconnu**." % (c["sûr"], c["probable"], c["inconnu"]),
         "- Action proposée : %d « nfo » (dont %d cochables : sûr), %d « laisser hors de Kodi »." % (a["nfo"], sum(cochable(L) for L in lignes), a["laisser"]),
         "- Seules les lignes « sûr » + « nfo » figurent dans `CHOIX.md` ; `--appliquer` n'écrit que celles que tu y coches.",
         "- Le nfo proposé ne contient que l'adresse de la fiche TMDb (`https://www.themoviedb.org/movie/<numéro>`) : Kodi complète au scan suivant.", "",
         "Confiance : « sûr » = titre exact et année exacte (ou un seul film de ce titre et durée concordante) ; « probable » = titre exact "
         "sans seconde preuve, ou titre approchant ; « inconnu » = rien de fiable. Les titres proposés sont ceux de la base de fiches.", ""]
    groupes = collections.OrderedDict()
    for L in lignes:
        groupes.setdefault((L["perimetre"], L["dossier"]), []).append(L)
    for (p, d), ls in groupes.items():
        T += ["## %s / %s (%d)" % ("Films" if p == "trident-films" else "Séries", cellule(d), len(ls)), "",
              "| clé | fichier | titre proposé | année | TMDb | durée | confiance | raison | action |", "|---|---|---|---|---|---|---|---|---|"]
        for L in ls:
            T.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                L["cle"], cellule(L["fichier"]), cellule(L["titre"]) or "—", L["annee"] or "—", L["tmdb"] or "—",
                ("%d min" % L["duree_min"]) if L["duree_min"] else "—", L["confiance"], cellule(L["raison"]),
                ("**nfo** : " if L["action"] == "nfo" else "laisser hors de Kodi : ") + cellule(L["motif"])))
        T.append("")
    return "\n".join(T)


def coches(chemin):
    """-> {clé: (confiance écrite, tmdb écrit)} des lignes cochées du fichier de choix."""
    out = {}
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                m = RX_LIGNE.match(l)
                if m and m.group(1) in "xX":
                    out[m.group(2)] = (m.group(3).strip(), int(m.group(4)))
    except OSError:
        pass
    return out


def choix(lignes, deja):
    T = ["# Choix : fichiers du Trident à faire reconnaître par Kodi", "",
         "Coche (`[x]`) les lignes dont tu veux le .nfo, puis : `scripts/qualite/trident-identifier.py --appliquer`.",
         "Seules les propositions « sûr » sont listées ; le détail et les autres lignes sont dans `PROPOSITIONS.md`.",
         "Ne change que la case : une ligne dont la clé ou le numéro TMDb ne correspond plus au rapport est refusée.", ""]
    for L in lignes:
        if cochable(L):
            x = "x" if deja.get(L["cle"]) == ("sûr", L["tmdb"]) else " "
            T.append("- [%s] %s | sûr | tmdb-%d | %s (%s) | %s" % (x, L["cle"], L["tmdb"], cellule(L["titre"]), L["annee"] or "?", cellule(L["fichier"])))
    if not any(cochable(L) for L in lignes):
        T.append("(aucune proposition « sûr » à ce passage)")
    return "\n".join(T) + "\n"


def coches_valider(chemin):
    """-> {clé: (titre écrit, année écrite)} des lignes cochées de A-VALIDER.txt."""
    out = {}
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                m = RX_VALIDER.match(l)
                if m and m.group(1) in "xX":
                    out[m.group(2)] = (m.group(3).strip(), m.group(4))
    except OSError:
        pass
    return out


def a_valider(candidats, deja):
    T = ["# Titres du Trident à valider AVANT toute demande à une base de fiches (Radarr movie/lookup ou TMDb : l'extérieur)",
         "# Coche (« [x] ») les seules lignes dont le titre peut sortir de la station, puis :",
         "#   scripts/qualite/trident-identifier.py --chercher-valides",
         "# Sans coche, rien n'est envoyé. Ne change que la case : une ligne dont la clé, le titre ou l'année ne correspond plus au relevé",
         "# est refusée. Les enregistrements personnels reconnus, les bonus, les séries et les dossiers privés ne sont jamais listés ici,",
         "# et sont refusés même si une ligne cochée les désigne. Forme : case clé | titre envoyé | année | fichier"]
    for cle, titre, an, rel in candidats:
        T.append("- [%s] %s | %s | %s | %s" % ("x" if deja.get(cle) == (titre, an) else " ", cle, titre, an, cellule(rel)))
    if not candidats:
        T.append("# (aucun titre candidat à ce passage)")
    return "\n".join(T) + "\n"


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = "%s/.%s.tmp" % (os.path.dirname(chemin), os.path.basename(chemin))
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(tmp, chemin)


# ------------------------------------------------------------------------------------------------------------------------------- modes
def simuler(args):
    kc = coherence()
    if "--releve" in args:
        if args.index("--releve") + 1 >= len(args):
            raise Usage("--releve : fichier attendu")
        with open(args[args.index("--releve") + 1], encoding="utf-8") as f:
            releve = json.load(f)
    elif FAUX:
        raise Usage("essai hors ligne : --releve est obligatoire (la box n'est jamais interrogée)")
    else:
        releve = kc.relever()
        if releve is None:
            return 0
    perim = perimetres(kc)
    R = kc.analyser(releve, perim)
    if R["racines_indisponibles"]:
        print("racine indisponible (%s) : rien n'est proposé à ce passage" % ", ".join(R["racines_indisponibles"]))
        return 0
    fiches = Fiches()
    deja_valides = coches_valider(SORTIE + "/A-VALIDER.txt")
    chercher = "--chercher-valides" in args
    suivi = {}
    try:
        lignes = proposer(R["absents_de_kodi"]["fichiers"], releve, kc, perim, fiches, deja_valides if chercher else None, suivi)
    finally:
        fiches.enregistrer()
    ecrire(SORTIE + "/A-VALIDER.txt", a_valider(suivi["candidats"], deja_valides))
    quand = time.strftime("%d/%m/%Y %H:%M")
    ecrire(SORTIE + "/PROPOSITIONS.md", rapport(lignes, quand) + "\n")
    ecrire(SORTIE + "/PROPOSITIONS.json", json.dumps({"date": quand, "lignes": lignes}, ensure_ascii=False, indent=1) + "\n")
    deja = coches(SORTIE + "/CHOIX.md")
    ecrire(SORTIE + "/CHOIX.md", choix(lignes, deja))
    c = collections.Counter(L["confiance"] for L in lignes)
    print("%d fichiers absents de Kodi : %d sûr, %d probable, %d inconnu ; %d nfo proposés dont %d cochables ; %d à laisser hors de Kodi" % (
        len(lignes), c["sûr"], c["probable"], c["inconnu"], sum(L["action"] == "nfo" for L in lignes), sum(cochable(L) for L in lignes),
        sum(L["action"] == "laisser" for L in lignes)))
    gardees = sum(deja_valides.get(c[0]) == (c[1], c[2]) for c in suivi["candidats"])
    for cle, raison in suivi["refus"]:
        print("refusé  ligne cochée %s : %s" % (cle, raison))
    if chercher:
        print("à valider : %d titre(s) candidat(s), %d coché(s) ; seuls les titres cochés ont pu être demandés ; %d refus" % (
            len(suivi["candidats"]), gardees, len(suivi["refus"])))
    else:
        print("à valider : %d titre(s) candidat(s), %d coché(s) dans %s/A-VALIDER.txt ; AUCUNE demande envoyée (sans --chercher-valides, "
              "le cache seul répond ; %d terme(s) non cherché(s))" % (len(suivi["candidats"]), gardees, SORTIE, fiches.retenues))
    print("base de fiches : %d demande(s), %d réponse(s) du cache%s" % (fiches.demandes, fiches.du_cache, " ; %d panne(s)" % fiches.pannes if fiches.pannes else ""))
    print("rapport : %s/PROPOSITIONS.md ; choix : %s/CHOIX.md (rien n'est écrit sur le Trident)" % (SORTIE, SORTIE))
    return 0


def sha(texte):
    return hashlib.sha256(texte.encode()).hexdigest()


def dans_films(chemin):
    r = os.path.realpath(FILMS)
    return os.path.realpath(os.path.dirname(chemin)).startswith(r + "/") or os.path.realpath(os.path.dirname(chemin)) == r


def appliquer():
    try:
        with open(SORTIE + "/PROPOSITIONS.json", encoding="utf-8") as f:
            lignes = {L["cle"]: L for L in json.load(f)["lignes"]}
    except (OSError, ValueError, KeyError):
        raise Usage("pas de rapport : lance d'abord --simuler")
    if MONTAGE and not os.path.ismount(MONTAGE):
        print("le Trident n'est pas monté : rien n'est écrit")
        return 1
    voulus = coches(SORTIE + "/CHOIX.md")
    if not voulus:
        print("aucune ligne cochée dans %s/CHOIX.md : rien à écrire" % SORTIE)
        return 0
    os.makedirs(SAUV, exist_ok=True)
    journal, n = "%s/applique-%s.json" % (SAUV, time.strftime("%Y%m%d-%H%M%S")), 1
    while os.path.lexists(journal):                 # deux passages dans la même seconde : jamais le journal d'un autre passage écrasé
        n += 1
        journal = "%s/applique-%s-%d.json" % (SAUV, time.strftime("%Y%m%d-%H%M%S"), n)
    J = {"chantier": CHANTIER, "date": time.strftime("%F %T"), "films": FILMS, "ecrits": [], "refus": []}
    garder = lambda: ecrire(journal, json.dumps(J, ensure_ascii=False, indent=1) + "\n")
    for cle, (conf, tmdb) in sorted(voulus.items()):
        L = lignes.get(cle)
        refus = None
        if not L:
            refus = "clé inconnue du rapport"
        elif not cochable(L) or conf != "sûr":
            refus = "la proposition n'est pas « sûr » + « nfo » (%s, %s)" % (L["confiance"], L["action"])
        elif tmdb != L["tmdb"]:
            refus = "le numéro TMDb de la ligne (%d) n'est pas celui du rapport (%d)" % (tmdb, L["tmdb"])
        else:
            video = FILMS + "/" + L["fichier"]
            nfo = os.path.splitext(video)[0] + ".nfo"
            try:
                st = os.lstat(video)
            except OSError:
                st = None
            if chemin_prive(L["fichier"]) or ".." in L["fichier"].split("/") or not dans_films(video):
                refus = "chemin hors du dossier Films/ public"
            elif st is None or st.st_size != L["taille"]:
                refus = "le fichier a changé ou disparu depuis le rapport : relance --simuler"
            elif os.path.lexists(nfo):
                refus = "un .nfo existe déjà : jamais remplacé"
            elif len(os.path.basename(nfo).encode()) > 250:
                refus = "nom trop long pour un .nfo"
        if refus:
            J["refus"].append({"cle": cle, "fichier": L["fichier"] if L else None, "raison": refus})
            print("refusé  %s : %s" % (L["fichier"] if L else cle, refus))
            continue
        texte = ENTETE_NFO % L["tmdb"] + ("https://www.imdb.com/title/%s\n" % L["imdb"] if re.fullmatch(r"tt\d+", L.get("imdb") or "") else "")
        J["ecrits"].append({"cle": cle, "nfo": nfo, "sha256": sha(texte), "tmdb": L["tmdb"], "etat": "prévu"})
        garder()                                    # l'intention d'abord : un arrêt au milieu reste rattrapable par --retour
        fd = os.open(nfo, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
        try:
            os.chown(nfo, st.st_uid, st.st_gid)
        except OSError:
            pass
        J["ecrits"][-1]["etat"] = "écrit"
        garder()
        print("écrit   %s" % nfo)
    garder()
    print("%d .nfo écrit(s), %d refus ; journal : %s ; retour : trident-identifier.py --retour" % (len(J["ecrits"]), len(J["refus"]), journal))
    print("Kodi les verra à son prochain scan de la bibliothèque (aucun scan n'est demandé ici).")
    return 0


def retour(args):
    if args:
        journal = args[0]
    else:
        try:
            cands = sorted((n for n in os.listdir(SAUV) if re.fullmatch(r"applique-\d{8}-\d{6}(-\d+)?\.json", n)),
                           key=lambda n: (n[:24], int(n[25:-5] or 1) if len(n) > 29 else 1))
        except OSError:
            cands = []
        journal = None
        for n in reversed(cands):
            with open(SAUV + "/" + n, encoding="utf-8") as f:
                j = json.load(f)
                if not j.get("retour") and j.get("ecrits"):
                    journal = SAUV + "/" + n
                    break
        if not journal:
            print("aucun --appliquer à défaire")
            return 0
    with open(journal, encoding="utf-8") as f:
        J = json.load(f)
    if J.get("chantier") != CHANTIER:
        raise Usage("ce journal n'est pas celui de trident-identifier")
    retires = laisses = 0
    for x in J.get("ecrits", []):
        nfo = x["nfo"]
        if not nfo.endswith(".nfo") or chemin_prive(nfo[len(FILMS):]) or not nfo.startswith(FILMS + "/") or not dans_films(nfo):
            print("laissé  %s : hors du dossier Films/ public" % nfo); laisses += 1
            continue
        try:
            if os.path.islink(nfo):
                raise OSError("lien")
            with open(nfo, encoding="utf-8", errors="replace") as f:
                pareil = sha(f.read()) == x["sha256"]
        except OSError:
            print("absent  %s" % nfo)
            x["etat"] = "absent"
            continue
        if not pareil:
            print("laissé  %s : modifié depuis l'écriture" % nfo); laisses += 1
            continue
        os.unlink(nfo)                              # seulement un .nfo écrit par cet outil, resté tel quel
        x["etat"] = "retiré"
        retires += 1
        print("retiré  %s" % nfo)
    J["retour"] = time.strftime("%F %T")
    ecrire(journal, json.dumps(J, ensure_ascii=False, indent=1) + "\n")
    print("%d .nfo retiré(s), %d laissé(s) ; journal : %s" % (retires, laisses, journal))
    return 0


def main(a):
    mode = a[0] if a and a[0] in ("--simuler", "--appliquer", "--retour") else "--simuler"
    reste = a[1:] if a and a[0] == mode else a
    try:
        if mode == "--simuler":
            if [x for i, x in enumerate(reste) if x not in ("--releve", "--chercher-valides") and (i == 0 or reste[i - 1] != "--releve")]:
                raise Usage("argument inconnu")
            return simuler(reste)
        if mode == "--appliquer":
            if reste:
                raise Usage("--appliquer ne prend pas d'argument")
            return appliquer()
        if len(reste) > 1:
            raise Usage("--retour [JOURNAL]")
        return retour(reste)
    except Usage as ex:
        print("%s\n\n%s" % (ex, __doc__), file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as ex:
        print("ERREUR : %s : %s" % (type(ex).__name__, ex), file=sys.stderr)
        sys.exit(1)
