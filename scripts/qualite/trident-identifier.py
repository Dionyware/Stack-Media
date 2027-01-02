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
        trident-identifier.py --appliquer                      écrit SEULEMENT les .nfo des propositions cochées dans CHOIX.md (une seule par
                                                               fichier, telle qu'au rapport) ; journal de retour sous sauvegardes/trident-identifier/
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

trident-identifier-97-20261229 : PLUSIEURS propositions par fichier, fiche LOCALE, empilement.
  - ENRICHISSEMENT.json (à côté des rapports, relu à la main ou par un agent, versionné) ajoute à chaque fichier, par sa clé, des
    propositions classées : « tmdb » (numéro de fiche déjà connu : cache, bibliothèque Kodi ou Radarr), « locale » (fiche complète écrite
    dans le .nfo, pour une captation, une émission ou un concert sans fiche TMDb) ou « laisser ». Confiance : sûr / probable / incertain,
    avec la raison. Le fichier ne fait RIEN sortir de la station : un titre corrigé (« cherche ») ne part, comme les autres, que coché
    dans A-VALIDER.txt avec --chercher-valides, et jamais pour un enregistrement personnel.
  - fiche locale : <movie> complet (title, originaltitle, year, plot, runtime, genre, studio, tag), SANS adresse : Kodi le prend tel quel
    et n'appelle pas son scraper (Kodi 21 « Omega », xbmc/NfoFile.cpp, CNfoFile::Create : XML valide sans adresse = FULL_NFO ;
    xbmc/video/VideoInfoScanner.cpp, RetrieveInfoForMovie : FULL_NFO -> AddVideo, retour immédiat). Une fiche locale qui contiendrait une
    adresse est refusée (Kodi la lirait comme « mixte » et interrogerait TMDb).
  - empilement : Kodi réunit seul « X CD1.avi » + « X CD2.avi » (xbmc/settings/AdvancedSettings.cpp, m_videoStackRegExps : cd, dvd, part,
    pt, disc, disk + numéro, même début et même fin de nom) ; le .nfo de la pile est celui de la PREMIÈRE partie
    (xbmc/video/tags/VideoTagLoaderNFO.cpp, FindNFO). L'outil n'écrit donc qu'un .nfo par pile, ne renomme JAMAIS rien, et liste les
    renommages qui permettraient d'empiler le reste (« Partie 1 », « 1-6 » ne sont pas reconnus par Kodi).
  - dossiers de genre : scripts/trident/kodi-trident.sh les a EXCLUS du scan de Kodi (table path, exclude=1). Un .nfo écrit dans
    « Documentaires/ », « Animation/ », « Tri/ »… n'est donc lu par Kodi que si le film est ensuite rangé dans son propre dossier à la
    racine de Films/ (ou si l'exclusion est levée) : l'outil le dit sur chaque ligne et à l'écriture ; il ne range rien lui-même.
  - CHOIX.md liste TOUTES les propositions écrivables, la meilleure en tête de chaque fichier, cases vides ; --appliquer accepte une
    proposition cochée quelle que soit sa confiance (c'est le propriétaire qui coche), une seule par fichier, et refuse une ligne dont
    la clé, la confiance ou la référence (numéro TMDb, empreinte de la fiche locale) n'est plus celle du rapport.
Code 0 : fait (ou relevé reporté : box occupée) ; 1 : erreur ; 2 : usage."""
import collections, difflib, hashlib, importlib.util, json, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from xml.sax.saxutils import escape as xml_texte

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
ENRICHI = E("TRIDENT_ID_ENRICHI", SORTIE + "/ENRICHISSEMENT.json")   # propositions relues (fiches locales, empilements) ; absent : rien de plus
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
RX_LIGNE = re.compile(r"^- \[([ xX])\] ([0-9a-f]{8}) \| (sûr|probable|incertain) \| (tmdb-\d+|locale-[0-9a-f]{8}) \| ")
# dossiers de genre exclus du scan de Kodi par scripts/trident/kodi-trident.sh (GENRES, table path exclude=1) : même liste
GENRES_EXCLUS = ("01 - Disney", "01 - Disney - Films", "Action", "Animation", "Aventure", "Comédie", "Documentaires", "Drame", "Fantastique",
                 "Horreur", "Movies", "Other", "Romantique", "Science Fiction", "Script", "Thriller", "Tri")
CONFIANCES = ("sûr", "probable", "incertain")
# première règle d'empilement de Kodi 21 (xbmc/settings/AdvancedSettings.cpp, m_videoStackRegExps ; sans la casse, xbmc/FileItem.cpp StackFiles)
RX_PILE = re.compile(r"(.*?)([ _.-]*(?:cd|dvd|p(?:(?:ar)?t)|dis[ck])[ _.-]*[0-9]+)(.*?)(\.[^.]+)$", re.I)
VIDEOS_PILE = (".mkv", ".mp4", ".avi", ".m2ts", ".ts", ".m4v", ".wmv", ".mov", ".mpg", ".divx", ".webm", ".flv", ".iso")
RX_ADRESSE = re.compile(r"://|www\.|themoviedb|imdb\.com|tvdb", re.I)           # une fiche locale ne doit rien contenir que le scraper de Kodi prendrait pour une adresse
CHAMPS_NFO = ("title", "originaltitle", "sorttitle", "year", "premiered", "plot", "outline", "tagline", "runtime", "genre", "studio", "country", "director", "tag", "set")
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

    def fichiers_station(p, debrid="", liens=None):   # même appel que l'original ; les liens de dossier ne sont pas suivis ici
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


def charger_enrichi(chemin=None):
    """ENRICHISSEMENT.json -> {"fiches": {clé: {...}}, "groupes": {id: {...}}} ; absent ou illisible : vide (et c'est dit pour l'illisible)."""
    try:
        with open(chemin or ENRICHI, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return {"fiches": {}, "groupes": {}}
    except (OSError, ValueError) as ex:
        print("ENRICHISSEMENT.json illisible (%s) : ignoré, propositions automatiques seules" % type(ex).__name__, file=sys.stderr)
        return {"fiches": {}, "groupes": {}}
    return {"fiches": d.get("fiches") or {}, "groupes": d.get("groupes") or {}}


def pile_noms(noms):
    """True si Kodi réunirait ces noms de fichiers en UNE pile : chacun porte cd/dvd/part/pt/disc/disk + numéro, avec le même début, la même
    fin et la même extension (sans la casse), et des numéros différents. « Partie 1 », « 1-6 », un mot en plus dans un seul nom : False."""
    ms = [RX_PILE.match(n) for n in noms]
    if len(noms) < 2 or not all(ms):
        return False
    bas = lambda x: x.casefold()
    return (len({(bas(m.group(1)), bas(m.group(3)), bas(m.group(4))) for m in ms}) == 1
            and len({re.sub(r"\D", "", m.group(2)).lstrip("0") for m in ms}) == len(ms))


def pile_kodi(chemins):
    """pile_noms, et les fichiers se suivent dans leur dossier trié (Kodi compare chaque fichier au suivant) ; dossiers différents : False."""
    if len({os.path.dirname(c) for c in chemins}) != 1 or not pile_noms([os.path.basename(c) for c in chemins]):
        return False
    try:
        voisins = sorted((n for n in os.listdir(os.path.dirname(chemins[0])) if n.lower().endswith(VIDEOS_PILE) and not n.startswith(".")), key=str.casefold)
    except OSError:
        return False
    rangs = sorted(voisins.index(os.path.basename(c)) for c in chemins if os.path.basename(c) in voisins)
    return len(rangs) == len(chemins) and rangs == list(range(rangs[0], rangs[0] + len(rangs)))


def nfo_local(n, cle):
    """Fiche locale -> texte du .nfo : <movie> complet, sans adresse (Kodi : FULL_NFO, aucun appel au scraper). ValueError si la fiche
    est incomplète ou contient quelque chose qui ressemble à une adresse."""
    if not isinstance(n, dict) or not str(n.get("title") or "").strip():
        raise ValueError("fiche locale sans titre")
    inconnus = sorted(set(n) - set(CHAMPS_NFO))
    if inconnus:
        raise ValueError("champ inconnu dans la fiche locale : " + ", ".join(inconnus))
    T = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<movie>"]
    for champ in CHAMPS_NFO:
        v = n.get(champ)
        if v in (None, "", []):
            continue
        for x in (v if isinstance(v, list) else [v]):
            x = " ".join(str(x).split())
            if RX_ADRESSE.search(x) or "[scrape url]" in x:
                raise ValueError("la fiche locale contient une adresse (champ %s) : Kodi interrogerait son scraper" % champ)
            if champ in ("year", "runtime") and not re.fullmatch(r"\d{1,4}", x):
                raise ValueError("champ %s : nombre attendu" % champ)
            T.append("  <%s>%s</%s>" % (champ, xml_texte(x), champ))
    T += ['  <uniqueid type="local" default="true">trident-%s</uniqueid>' % cle, "</movie>", ""]
    return "\n".join(T)


def texte_nfo(L, P):
    """Texte exact du .nfo d'une proposition écrivable."""
    if P["type"] == "locale":
        return nfo_local(P["nfo"], L["cle"])
    return ENTETE_NFO % P["tmdb"] + ("https://www.imdb.com/title/%s\n" % P["imdb"] if re.fullmatch(r"tt\d+", P.get("imdb") or "") else "")


def reference(L, P):
    """Référence écrite dans CHOIX.md : « tmdb-N », ou « locale-<empreinte> » (la fiche cochée est celle qui sera écrite, pas une autre)."""
    if P["type"] == "tmdb":
        return "tmdb-%d" % P["tmdb"]
    return "locale-" + sha(texte_nfo(L, P))[:8]


def assembler(L, enr, groupes, films_kodi, refus_enr):
    """Propositions d'un fichier, la meilleure en tête : celles d'ENRICHISSEMENT.json dans leur ordre, celle de l'outil glissée à son rang de
    confiance. Une fiche TMDb déjà dans Kodi devient « laisser : doublon » ; rien n'est écrivable à côté d'un .nfo existant, pour une
    série, ni pour la partie 2, 3… d'une pile (la fiche est portée par la première partie)."""
    props = []
    if enr and enr.get("fichier") != L["fichier"]:
        refus_enr.append((L["cle"], "ENRICHISSEMENT.json : le fichier de cette clé n'est pas celui du relevé, propositions relues ignorées"))
        enr = None
    enr = enr or {}
    for x in enr.get("propositions") or []:
        t, c = x.get("type"), x.get("confiance")
        if t not in ("tmdb", "locale", "laisser") or c not in CONFIANCES:
            refus_enr.append((L["cle"], "ENRICHISSEMENT.json : proposition sans type ou confiance reconnus, ignorée"))
            continue
        P = {"type": t, "confiance": c, "raison": str(x.get("raison") or ""), "origine": "relecture", "titre": "", "annee": None}
        if t == "tmdb":
            if not isinstance(x.get("tmdb"), int) or x["tmdb"] <= 0:
                refus_enr.append((L["cle"], "ENRICHISSEMENT.json : proposition TMDb sans numéro, ignorée"))
                continue
            P.update(tmdb=x["tmdb"], imdb=x.get("imdb"), titre=str(x.get("titre") or ""), annee=x.get("annee"))
        elif t == "locale":
            try:
                nfo_local(x.get("nfo"), L["cle"])
            except ValueError as ex:
                refus_enr.append((L["cle"], "ENRICHISSEMENT.json : %s, proposition ignorée" % ex))
                continue
            P.update(nfo=x["nfo"], titre=str(x["nfo"]["title"]), annee=int(x["nfo"]["year"]) if x["nfo"].get("year") else None)
        props.append(P)
    if L.get("tmdb") and L["genre"] == "film" and not enr.get("auto_ecartee") and (L["action"] == "nfo" or str(L["tmdb"]) in films_kodi):
        if not any(P["type"] == "tmdb" and P["tmdb"] == int(L["tmdb"]) for P in props):
            A = {"type": "tmdb", "confiance": L["confiance"] if L["confiance"] in CONFIANCES else "incertain", "raison": L["raison"], "origine": "outil",
                 "tmdb": int(L["tmdb"]), "imdb": L.get("imdb"), "titre": L["titre"], "annee": L["annee"]}
            rang = CONFIANCES.index(A["confiance"])
            # à confiance égale, la fiche TMDb trouvée passe devant une fiche locale (plus complète : affiche, distribution), pas devant un « laisser »
            ou = next((i for i, P in enumerate(props) if CONFIANCES.index(P["confiance"]) > rang
                       or (CONFIANCES.index(P["confiance"]) == rang and P["type"] == "locale")), len(props))
            props.insert(ou, A)
    g = groupes.get(enr.get("groupe") or "") or {}
    membres = g.get("membres") or []
    L["groupe"] = None
    if g and L["cle"] in membres:
        L["groupe"] = {"id": enr["groupe"], "titre": g.get("titre") or "", "mode": g.get("mode") or "", "rang": membres.index(L["cle"]) + 1, "total": len(membres),
                       "empile_tel_quel": bool(g.get("empile_tel_quel")), "renommage": (g.get("renommages") or {}).get(L["cle"]),
                       "renommages_empilent": bool(g.get("renommages_empilent")), "note": g.get("note") or ""}
    suite_de_pile = bool(L["groupe"]) and L["groupe"]["mode"] == "pile" and L["groupe"]["empile_tel_quel"] and L["groupe"]["rang"] > 1
    for n, P in enumerate(props, 1):
        P["n"] = n
        P["bloque"] = ""
        if P["type"] == "tmdb" and str(P["tmdb"]) in films_kodi:
            P["bloque"] = "doublon : ce film est déjà dans Kodi (%s)" % os.path.basename(urllib.parse.unquote((films_kodi[str(P["tmdb"])].get("file") or "").rstrip("/")))
        elif P["type"] != "laisser":
            if L["genre"] != "film":
                P["bloque"] = "série : cet outil n'écrit pas de fiche d'épisode"
            elif L["nfo_present"]:
                P["bloque"] = "un .nfo est déjà à côté du fichier : jamais remplacé (à retirer à la main s'il est faux)"
            elif suite_de_pile:
                P["bloque"] = "partie %d d'une pile : la fiche est portée par la première partie" % L["groupe"]["rang"]
        P["ref"] = reference(L, P) if P["type"] != "laisser" else "laisser"
    return props


def ecrivable(P):
    return P["type"] in ("tmdb", "locale") and not P["bloque"]


def proposer(absents, releve, kc, perim, fiches, valides=None, suivi=None, enrichi=None):
    """Fichiers absents de Kodi -> lignes de proposition (dicts). Aucune écriture hors du cache.
    valides : {clé: (titre, année)} des lignes cochées de A-VALIDER.txt (vide ou None : aucune consultation, le cache seul).
    suivi : {"candidats": [(clé, titre lu, année lue, fichier)], "refus": [(clé, raison)]}, rempli ici."""
    valides = dict(valides or {})
    suivi = suivi if suivi is not None else {}
    candidats, refus = suivi.setdefault("candidats", []), suivi.setdefault("refus", [])
    enrichi = enrichi or {"fiches": {}, "groupes": {}}
    refus_enr = suivi.setdefault("refus_enrichi", [])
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
        enr = enrichi["fiches"].get(cle_de(a["perimetre"], rel)) or {}
        corrige = enr.get("cherche") if enr.get("fichier") == rel else None
        if isinstance(corrige, dict) and str(corrige.get("titre") or "").strip() and not nom["perso"]:
            # titre corrigé à la relecture (le nom du fichier trompe) : c'est LUI qui est proposé dans A-VALIDER.txt, aux mêmes conditions
            nom = dict(nom, titre=" ".join(str(corrige["titre"]).split()), annee=corrige.get("annee") if isinstance(corrige.get("annee"), int) else None)
        try:
            taille = os.lstat(loc).st_size
        except OSError:
            taille = None
        nfo_la = os.path.lexists(os.path.splitext(loc)[0] + ".nfo")
        L = {"cle": cle_de(a["perimetre"], rel), "perimetre": a["perimetre"], "genre": genre, "fichier": rel, "dossier": a["dossier"],
             "taille": taille, "titre_lu": nom["titre"], "annee_lue": nom["annee"], "titre": "", "annee": None, "tmdb": None, "imdb": None,
             "duree_min": None, "nfo_present": nfo_la, "confiance": "inconnu", "raison": "", "action": "laisser", "motif": "",
             "exclu_kodi": genre == "film" and rel.split("/")[0] in GENRES_EXCLUS, "constat": str(enr.get("constat") or "") if enr.get("fichier") == rel else ""}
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
    connues = {L["cle"]: L for L in lignes}
    groupes = {}
    for gid, g in enrichi["groupes"].items():       # « empilable tel quel » n'est jamais cru sur parole : recalculé avec la règle de Kodi
        g = dict(g)
        ms = [connues.get(c) for c in g.get("membres") or []]
        dit = bool(g.get("empile_tel_quel"))
        g["empile_tel_quel"] = g.get("mode") == "pile" and bool(ms) and all(m and m["genre"] == "film" for m in ms) and pile_kodi([FILMS + "/" + m["fichier"] for m in ms])
        if g.get("mode") == "pile" and dit != g["empile_tel_quel"]:
            refus_enr.append((gid, "ENRICHISSEMENT.json dit l'ensemble %s tel quel ; la règle de Kodi recalculée dit le contraire : c'est elle qui est retenue" % (
                "empilable" if dit else "non empilable")))
        nouveaux = [(g.get("renommages") or {}).get(c) for c in g.get("membres") or []]
        g["renommages_empilent"] = g.get("mode") == "pile" and all(nouveaux) and pile_noms(nouveaux)
        groupes[gid] = g
    for L in lignes:
        L["propositions"] = assembler(L, enrichi["fiches"].get(L["cle"]), groupes, films_kodi, refus_enr)
    refus_enr.extend((cle, "ENRICHISSEMENT.json : clé absente du relevé (fichier déjà connu de Kodi, déplacé ou privé), ignorée")
                     for cle in sorted(set(enrichi["fiches"]) - set(connues)))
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
         "- Outil seul (base de fiches ; tableaux ci-dessous) — confiance : **%d sûr**, **%d probable**, **%d inconnu**." % (c["sûr"], c["probable"], c["inconnu"]),
         "- Outil seul — action proposée : %d « nfo » (dont %d cochables : sûr), %d « laisser hors de Kodi »." % (a["nfo"], sum(cochable(L) for L in lignes), a["laisser"]),
         "- `CHOIX.md` liste toutes les propositions, la meilleure en tête de chaque fichier ; `--appliquer` n'écrit que celles que tu y coches (une par fichier).",
         "- Fiche TMDb : le nfo ne contient que l'adresse de la fiche (`https://www.themoviedb.org/movie/<numéro>`), Kodi complète au scan suivant. "
         "Fiche locale : le nfo est complet et sans adresse, Kodi le prend tel quel.",
         "- Meilleure proposition par fichier (relecture comprise) : %s." % (", ".join("**%d %s**" % (n, k) for k, n in bilan(lignes)) or "aucune"),
         "- **%d fichier(s) sont sous un dossier de genre exclu du scan de Kodi** (`scripts/trident/kodi-trident.sh`) : leur .nfo ne sera lu "
         "qu'une fois le film rangé dans son propre dossier à la racine de Films/, ou l'exclusion levée (colonne « Kodi »)." % sum(bool(L.get("exclu_kodi")) for L in lignes), "",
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
    T += detail(lignes)
    return "\n".join(T)


def libelle_prop(P):
    if P["type"] == "laisser":
        return "laisser hors de Kodi"
    return "%s : %s%s" % ("fiche TMDb tmdb-%d" % P["tmdb"] if P["type"] == "tmdb" else "fiche locale", cellule(P["titre"]) or "?", " (%s)" % P["annee"] if P["annee"] else "")


def mode_lisible(g):
    if g["mode"] == "pile":
        return "pile : Kodi empile ces noms tels quels" if g["empile_tel_quel"] else "parties que Kodi n'empile pas sous ces noms"
    return "versions d'un même programme, rien à empiler" if g["mode"] == "versions" else cellule(g["mode"])


def bilan(lignes):
    """[(libellé, nombre)] d'après la MEILLEURE proposition de chaque fichier."""
    c = collections.Counter()
    for L in lignes:
        P = (L.get("propositions") or [None])[0]
        if P is None:
            c["sans proposition"] += 1
        elif P["type"] == "laisser":
            c["à laisser hors de Kodi (%s)" % P["confiance"]] += 1
        elif P["bloque"]:
            c["doublon d'un film déjà dans Kodi" if P["bloque"].startswith("doublon") else "suite d'une pile (fiche portée par la 1re partie)" if P["bloque"].startswith("partie")
              else "fiche prête mais bloquée par un .nfo déjà présent" if ".nfo" in P["bloque"] else "non écrivable (série)"] += 1
        else:
            c["%s %s" % ("fiche TMDb" if P["type"] == "tmdb" else "fiche locale", P["confiance"])] += 1
    return sorted(c.items(), key=lambda x: (-x[1], x[0]))


def detail(lignes):
    """Toutes les propositions, fichier par fichier, puis les empilements et les renommages proposés (jamais faits par l'outil)."""
    if not any(L.get("propositions") for L in lignes):
        return []
    T = ["## Propositions détaillées, la meilleure en tête", "",
         "« outil » : trouvée par l'outil dans la base de fiches ; « relecture » : `ENRICHISSEMENT.json` (durée, génériques, bibliothèques locales). "
         "Kodi : « exclu » = sous un dossier de genre que Kodi ne scanne pas.", ""]
    for L in lignes:
        if not L.get("propositions"):
            continue
        T.append("### %s — `%s`" % (L["cle"], cellule(L["fichier"])))
        T.append("%s%s%s" % ("durée %d min" % L["duree_min"] if L["duree_min"] else "durée non lue", " ; Kodi : exclu (dossier de genre)" if L.get("exclu_kodi") else "",
                             " ; " + cellule(L["constat"]) if L.get("constat") else ""))
        g = L.get("groupe")
        if g:
            T.append("Ensemble « %s » : %d/%d (%s)." % (cellule(g["titre"]), g["rang"], g["total"], mode_lisible(g)))
        T.append("")
        for P in L["propositions"]:
            T.append("%d. **%s** — %s (%s) : %s%s" % (P["n"], P["confiance"], libelle_prop(P), P["origine"], cellule(P["raison"]) or "—",
                                                  " — **non écrivable** : " + cellule(P["bloque"]) if P["bloque"] else ""))
        T.append("")
    groupes = collections.OrderedDict()
    for L in lignes:
        if L.get("groupe"):
            groupes.setdefault(L["groupe"]["id"], []).append(L)
    if groupes:
        T += ["## Empilements et ensembles", "",
              "Kodi réunit seul les fichiers « … CD1 », « … CD2 » (cd, dvd, part, pt, disc, disk + numéro, même début et même fin de nom) : une seule fiche, "
              "portée par le .nfo de la première partie. « Partie 1 », « 1-6 » ou un mot en plus dans un seul des noms ne sont pas reconnus : "
              "renommage proposé ci-dessous, **jamais fait par l'outil**.", ""]
        for gid, ls in groupes.items():
            ls.sort(key=lambda L: L["groupe"]["rang"])
            g = ls[0]["groupe"]
            T.append("### %s (%s, %d fichier(s))" % (cellule(g["titre"]), mode_lisible(g), g["total"]))
            if g["note"]:
                T.append(cellule(g["note"]))
            T.append("")
            for L in ls:
                r = L["groupe"]["renommage"]
                T.append("- %d. `%s`%s" % (L["groupe"]["rang"], cellule(L["fichier"]),
                                           " → renommage proposé : `%s`" % cellule(r) if r else (" (nom déjà empilable)" if g["empile_tel_quel"] else "")))
            if g["mode"] == "pile" and not g["empile_tel_quel"]:
                T.append("- %s" % ("Ces nouveaux noms seraient empilés par Kodi (règle vérifiée)." if g["renommages_empilent"]
                                   else "Aucun renommage qui s'empile n'est proposé pour cet ensemble."))
            T.append("")
    return T


def coches(chemin):
    """-> {clé: [(confiance écrite, référence écrite)]} des lignes cochées du fichier de choix (référence : « tmdb-N » ou « locale-<empreinte> »)."""
    out = {}
    try:
        with open(chemin, encoding="utf-8") as f:
            for l in f:
                m = RX_LIGNE.match(l)
                if m and m.group(1) in "xX":
                    out.setdefault(m.group(2), []).append((m.group(3), m.group(4)))
    except OSError:
        pass
    return out


def choix(lignes, deja):
    T = ["# Choix : fichiers du Trident à faire reconnaître par Kodi", "",
         "Coche (`[x]`) AU PLUS UNE proposition par fichier, puis : `scripts/qualite/trident-identifier.py --appliquer`.",
         "Toutes les propositions sont listées, la meilleure en tête de chaque fichier ; « (rien à cocher) » : conseil de laisser, doublon, fiche",
         "déjà là ou suite d'une pile. Ne rien cocher pour un fichier = le laisser tel quel. Le détail est dans `PROPOSITIONS.md`.",
         "`tmdb-N` : le .nfo donne l'adresse de la fiche TMDb, Kodi complète. `locale-…` : fiche complète écrite dans le .nfo, sans TMDb.",
         "Ne change que la case : une ligne dont la clé, la confiance ou la référence ne correspond plus au rapport est refusée.",
         "« exclu » : le fichier est sous un dossier de genre que Kodi ne scanne pas ; le .nfo ne sera lu qu'une fois le film rangé dans son dossier.", ""]
    n = 0
    for L in lignes:
        props = L.get("propositions") or []
        if not props:
            continue
        g = L.get("groupe")
        T.append("### %s%s%s" % (cellule(L["fichier"]), " — %d min" % L["duree_min"] if L["duree_min"] else "", " — exclu" if L.get("exclu_kodi") else ""))
        if g and g["mode"] == "pile":
            T.append("ensemble « %s », partie %d/%d : %s" % (cellule(g["titre"]), g["rang"], g["total"],
                     "Kodi empile ces noms, une seule fiche pour la pile" if g["empile_tel_quel"]
                     else "une fiche par partie ; pour une seule entrée, renommer d'abord (voir PROPOSITIONS.md)"))
        for P in props:
            if ecrivable(P):
                n += 1
                x = "x" if (P["confiance"], P["ref"]) in deja.get(L["cle"], ()) else " "
                T.append("- [%s] %s | %s | %s | %s (%s) | %s" % (x, L["cle"], P["confiance"], P["ref"], cellule(P["titre"]), P["annee"] or "?", cellule(L["fichier"])))
                T.append("      %s" % cellule(P["raison"]))
            else:                                   # conseil sans case : rien à écrire (laisser, doublon, .nfo présent, suite de pile, série)
                T.append("- (rien à cocher) %s | %s : %s%s" % (P["confiance"], libelle_prop(P), cellule(P["raison"]) or "—", " — " + cellule(P["bloque"]) if P["bloque"] else ""))
        T.append("")
    if not n:
        T.append("(aucune proposition écrivable à ce passage)")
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
        lignes = proposer(R["absents_de_kodi"]["fichiers"], releve, kc, perim, fiches, deja_valides if chercher else None, suivi, charger_enrichi())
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
    ecr = [L for L in lignes if any(ecrivable(P) for P in L["propositions"])]
    print("propositions (relecture comprise) : %s ; %d fichier(s) avec au moins une proposition écrivable, dont %d sous un dossier de genre exclu du scan de Kodi" % (
        ", ".join("%d %s" % (n, k) for k, n in bilan(lignes)) or "aucune", len(ecr), sum(bool(L["exclu_kodi"]) for L in ecr)))
    for cle, raison in suivi["refus_enrichi"]:
        print("ignoré  %s : %s" % (cle, raison))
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
    for cle, cochees in sorted(voulus.items()):
        L = lignes.get(cle)
        refus = P = None
        if not L:
            refus = "clé inconnue du rapport"
        elif len(cochees) > 1:
            refus = "%d propositions cochées pour ce fichier : une seule (rien n'est écrit pour lui)" % len(cochees)
        else:
            conf, ref = cochees[0]
            P = next((x for x in L.get("propositions") or [] if x["ref"] == ref), None)
            video = FILMS + "/" + L["fichier"]
            nfo = os.path.splitext(video)[0] + ".nfo"
            try:
                st = os.lstat(video)
            except OSError:
                st = None
            if P is None:
                refus = "la référence de la ligne (%s) n'est pas, ou plus, une proposition du rapport" % ref
            elif P["confiance"] != conf:
                refus = "la confiance écrite (%s) n'est pas celle du rapport (%s)" % (conf, P["confiance"])
            elif L["genre"] != "film" or not ecrivable(P):
                refus = "proposition non écrivable (%s)" % (P["bloque"] or P["type"])
            elif chemin_prive(L["fichier"]) or ".." in L["fichier"].split("/") or not dans_films(video):
                refus = "chemin hors du dossier Films/ public"
            elif st is None or st.st_size != L["taille"]:
                refus = "le fichier a changé ou disparu depuis le rapport : relance --simuler"
            elif os.path.lexists(nfo):
                refus = "un .nfo existe déjà : jamais remplacé"
            elif len(os.path.basename(nfo).encode()) > 250:
                refus = "nom trop long pour un .nfo"
            else:
                try:
                    texte = texte_nfo(L, P)
                    if reference(L, P) != ref:
                        refus = "la fiche du rapport n'est plus celle de la ligne cochée : relance --simuler"
                except (ValueError, KeyError, TypeError) as ex:
                    refus = "fiche inutilisable (%s)" % ex
        if refus:
            J["refus"].append({"cle": cle, "fichier": L["fichier"] if L else None, "raison": refus})
            print("refusé  %s : %s" % (L["fichier"] if L else cle, refus))
            continue
        J["ecrits"].append({"cle": cle, "nfo": nfo, "sha256": sha(texte), "type": P["type"], "ref": P["ref"], "confiance": P["confiance"],
                            "tmdb": P.get("tmdb"), "etat": "prévu"})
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
        print("écrit   %s (%s, %s)%s" % (nfo, P["ref"], P["confiance"], " ; dossier de genre exclu du scan de Kodi : à ranger dans son dossier pour être vu" if L.get("exclu_kodi") else ""))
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
