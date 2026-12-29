#!/usr/bin/env python3
"""menage-pool.py (menage-pool-20261228) : inventaire et ménage PRUDENT du pool de la médiathèque (/srv/media/library, mergerfs).

usage : menage-pool.py [--simuler]            (défaut) inventaire en LECTURE SEULE : compteurs et exemples ; n'écrit rien sur le pool
        menage-pool.py --appliquer            DÉPLACE (jamais de suppression) les seules catégories sûres vers une corbeille datée
        menage-pool.py --retour [LOT]         remet tout en place d'après le journal du lot (défaut : le dernier lot)
options : --rapport FICHIER.md   écrit l'inventaire en Markdown (20 exemples au plus par catégorie, toutes les fiches douteuses)
          --json FICHIER         écrit l'inventaire complet en JSON
          --age-heures N         âge minimal d'un élément pour être déplacé (défaut 48 ; date de modification)
          --sans-arr             n'interroge pas Radarr / Sonarr (les dossiers de titres vides ne sont alors jamais déplacés)
          --exemples N           exemples affichés par catégorie (défaut 20)

Voisin : scripts/bibliotheque/audit_fichiers.py (audit hebdomadaire en lecture seule, vu du côté de Radarr / Sonarr). Cet outil en REPREND
les lectures (GET seulement vers 127.0.0.1, clé en mémoire, chemins conteneur -> hôte, dossiers canoniques) et ajoute ce qu'il ne fait
pas : la vue du côté du DISQUE (dossiers vides, parasites, fiches douteuses dossier par dossier) et le déplacement réversible.

Catégories SÛRES, seules traitées par --appliquer (toutes : plus vieilles que --age-heures) :
  dossier-vide     dossier sans aucun fichier (sous-dossiers vides compris ; seul le plus haut est déplacé)
  part-tmp         téléchargement interrompu : .part, .partial, .tmp, .!qb, .!ut, .crdownload
  zero-octet       fichier ordinaire de 0 octet, HORS .srt et hors fichiers cachés (marqueurs)
  dechet-systeme   .DS_Store, Thumbs.db, ehthumbs.db, desktop.ini, ._*
Catégories en RAPPORT SEULEMENT (jamais déplacées) :
  dossier-vide-titre     dossier vide qui est le dossier d'un titre de Radarr / Sonarr (en attente d'import) ou non jugé (*arr muet)
  dossier-vide-fantome   dossiers vides VOULUS de trailers-trident/ (scripts/trailarr-fenetre.py, compose.yaml)
  recent                 élément d'une catégorie sûre mais trop récent (transfert peut-être en cours)
  nfo-orphelin           .nfo sans vidéo (aucune vidéo dans le dossier, ou aucune du même nom)
  echantillon            vidéo « sample »
  texte-release          .txt et .url de release
  fiche-douteuse         dossier dont l'identifiant ou le titre contredit Radarr / Sonarr, fiche sans identifiant, fiche inconnue

Garde-fous :
  - seules les zones média du pool sont parcourues (movies, tv, trident-series, arrivee-disques, documentaires-arte, seance,
    trailers-trident) ; les dossiers cachés de la racine (.corbeille, dossier privé caché, .decypharr-symlinks, .cache-debrid, sauvegardes)
    et lost+found ne sont jamais ouverts ;
  - les dossiers privés (« Dossier privé 1 », « Dossier privé 2 », « Dossier privé 3 », tout nom contenant « priv ») ne sont JAMAIS lus ni
    listés, où qu'ils soient ; le disque Trident et le montage du débrideur ne sont jamais parcourus (refus de toute racine qui s'y
    trouve ou dont le système de fichiers est rclone) ;
  - aucun lien symbolique n'est suivi ni testé (aucun accès au débrideur) ; on ne change pas de système de fichiers (équivalent de
    find -xdev) ; priorité basse (nice 19, ionice idle) ;
  - les .srt ne sont JAMAIS touchés (326 .fr.srt vidés exprès le 28/12 : le français est gravé dans l'image) ; ils sont seulement comptés ;
  - les noms de fichiers sont des données : jamais interprétés, neutralisés dans le rapport ;
  - --appliquer : os.rename seulement (même système de fichiers vérifié, jamais de copie puis suppression), chaque élément revérifié
    juste avant, journal écrit AVANT chaque déplacement, rien n'est écrasé.

Corbeille : <pool>/.corbeille/menage-pool/<AAAAMMJJ-HHMMSS>/<chemin d'origine relatif au pool>, à côté de celles de Radarr et de
Sonarr (<pool>/.corbeille/radarr, …/sonarr) et datée comme les lots du Trident ; journal du lot : journal.jsonl dans le lot. Délai de
garde : corbeille.JOURS (config/demandes/app/corbeille.py, 7 jours), écrit dans le journal. CE SCRIPT NE PURGE RIEN et ne crée aucun
minuteur : passé le délai, le lot est à vider à la main (ou par une purge à décider par le propriétaire).

Retour arrière : menage-pool.py --retour (dernier lot) ou --retour <AAAAMMJJ-HHMMSS> ; rien n'est écrasé : un chemin réapparu entre-temps
est laissé et signalé. Codes de retour : 0 bon ; 1 au moins un déplacement refusé ou en échec ; 2 usage, racine refusée ou verrou tenu.
Variables d'essai (absentes en service) : MENAGE_POOL, MENAGE_CORBEILLE, MENAGE_ARR_FICHIER (JSON {"radarr": [...], "sonarr": [...]}),
MENAGE_MAINTENANT (secondes), MENAGE_INTERDITS (préfixes refusés, séparés par « : »)."""
import argparse, difflib, fcntl, importlib.util, json, os, re, stat, subprocess, sys, time, unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
POOL = os.environ.get("MENAGE_POOL", "/srv/media/library").rstrip("/")
CORBEILLE = os.environ.get("MENAGE_CORBEILLE", POOL + "/.corbeille/menage-pool").rstrip("/")
ARR_FICHIER = os.environ.get("MENAGE_ARR_FICHIER", "")
MAINTENANT = float(os.environ.get("MENAGE_MAINTENANT", "0") or 0) or time.time()
INTERDITS = tuple(x.rstrip("/") for x in os.environ.get("MENAGE_INTERDITS", "/srv/media/trident:/srv/media/debrid:/mnt/debrid").split(":") if x)

ZONES = ("movies", "tv", "trident-series", "arrivee-disques", "documentaires-arte", "seance", "trailers-trident")
ZONE_FANTOMES = "trailers-trident"
ZONES_SANS_TEXTE = ("seance",)                 # les .txt de seance/ sont des fichiers de la pile (LISEZMOI des démos), pas des textes de release
# dossiers de structure : jamais candidats au déplacement même vides (les racines de zone ne le sont jamais non plus)
STRUCTURE = {"documentaires-arte/Films", "documentaires-arte/Séries", "seance/clips", "seance/clips/demos"}
# mêmes noms que scripts/trident/doublons-liste.py (PRIVES) ; le motif couvre aussi les dossiers cachés privés, « Privé », « private »
PRIVES = ("Dossier privé 1", "Dossier privé 2", "Dossier privé 3")
RX_PRIVE = re.compile("priv|" + "|".join("^%s$" % re.escape(x) for x in PRIVES), re.I)      # noms de PRIVES, sans la casse
VIDEO = re.compile(r"\.(mkv|mp4|avi|m2ts|ts|m4v|mov|wmv|mpg|mpeg|divx|webm|iso)$", re.I)      # comme audit_fichiers.VIDEO
RX_PART = re.compile(r"(\.part|\.partial~?|\.!qb|\.!ut|\.tmp|\.crdownload)$", re.I)           # comme audit_fichiers.DECHET
RX_SYSTEME = re.compile(r"^(\.DS_Store|Thumbs\.db|ehthumbs\.db|desktop\.ini|\._.*)$", re.I)
RX_SAMPLE = re.compile(r"(^|[ ._\-\[(])sample([ ._\-\])]|$)", re.I)
RX_TEXTE = re.compile(r"\.(txt|url)$", re.I)
RX_SRT = re.compile(r"\.srt$", re.I)
NFO_GENERIQUES = {"movie.nfo", "tvshow.nfo", "season.nfo", "index.nfo"}
VERSION_GARDEE = re.compile(r"^(?P<principal>.+) - Version (?P<version>.+)$")                  # garder-les-deux.py : versions voulues
ID_TMDB, ID_TVDB = re.compile(r"\{tmdb-(\d+)\}"), re.compile(r"\{tvdb-(\d+)\}")
TITRE_ANNEE = re.compile(r"^(?P<titre>.*?)\s*\((?P<annee>(?:18|19|20)\d\d)\)")
NFO_MAX = 256 * 1024

SURES = ("dossier-vide", "part-tmp", "zero-octet", "dechet-systeme")
LIBELLES = {
    "dossier-vide": "Dossiers vides",
    "part-tmp": "Téléchargements interrompus (.part, .tmp…) anciens",
    "zero-octet": "Fichiers de 0 octet (hors .srt)",
    "dechet-systeme": "Déchets système (.DS_Store, Thumbs.db, ._*)",
    "dossier-vide-titre": "Dossiers vides d'un titre de Radarr / Sonarr, ou non jugés (rapport seulement)",
    "dossier-vide-fantome": "Dossiers vides voulus de trailers-trident (rapport seulement)",
    "recent": "Éléments sûrs mais trop récents (rapport seulement)",
    "nfo-orphelin": "Fiches .nfo sans vidéo (rapport seulement)",
    "echantillon": "Échantillons « sample » (rapport seulement)",
    "texte-release": "Textes et liens de release .txt / .url (rapport seulement)",
    "fiche-douteuse": "Fiches TMDb / TVDB douteuses (rapport seulement)",
}


# ------------------------------------------------------------------------------------------------ outils
def priorite_basse():
    try:
        os.nice(19)
    except OSError:
        pass
    try:
        subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def prive(nom):
    return nom in PRIVES or bool(RX_PRIVE.search(nom))


def chemin_prive(chemin):
    return any(prive(x) for x in chemin.split("/") if x)


def systeme_de_fichiers(chemin):
    """-> (type, source) du montage qui porte `chemin` (plus long préfixe de /proc/self/mountinfo) ; ("", "") si illisible."""
    meilleur = ("", "", "")
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as f:
            for l in f:
                avant, _, apres = l.partition(" - ")
                point = avant.split()[4].replace("\\040", " ")
                if (chemin == point or chemin.startswith(point.rstrip("/") + "/")) and len(point) >= len(meilleur[0]):
                    t = apres.split()
                    meilleur = (point, t[0], t[1] if len(t) > 1 else "")
    except (OSError, IndexError):
        pass
    return meilleur[1], meilleur[2]


def racine_refusee(pool):
    """Motif de refus de la racine, ou None : jamais le Trident, jamais le débrideur, jamais un montage rclone."""
    reel = os.path.realpath(pool)
    for p in (pool, reel):
        for i in INTERDITS:
            if p == i or p.startswith(i + "/"):
                return "racine sous %s (jamais parcouru)" % i
        if chemin_prive(p):
            return "racine dans un dossier privé"
    if not os.path.isdir(reel):
        return "racine absente"
    genre, source = systeme_de_fichiers(reel)
    if re.search(r"rclone|decypharr|alldebrid|nfs|cifs|smb|sshfs|davfs", genre + " " + source, re.I):
        return "racine sur un montage réseau ou débrideur (%s)" % genre
    return None


def neutre(texte, n=220):
    """Nom de fichier rendu inoffensif pour un affichage ou du Markdown (les noms sont des données)."""
    t = "".join(c if c.isprintable() else "?" for c in str(texte)).replace("`", "'").replace("|", "¦")
    return t if len(t) <= n else t[:n - 1] + "…"


def norme(titre):
    t = unicodedata.normalize("NFKD", str(titre or "").replace("&", " and "))
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in t if not unicodedata.combining(c)).lower())


def jours_corbeille():
    """Délai de garde de la corbeille de la médiathèque : UNE seule source, config/demandes/app/corbeille.py (JOURS)."""
    try:
        with open(os.path.join(ICI, "..", "..", "config", "demandes", "app", "corbeille.py"), encoding="utf-8") as f:
            m = re.search(r"^JOURS\s*=\s*(\d+)", f.read(), re.M)
        return int(m.group(1)) if m else 7
    except OSError:
        return 7


_AUDIT = []


def audit():
    """scripts/bibliotheque/audit_fichiers.py chargé comme module : lectures GET et chemins repris, pas recopiés."""
    if not _AUDIT:
        spec = importlib.util.spec_from_file_location("audit_fichiers", os.path.join(ICI, "..", "bibliotheque", "audit_fichiers.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _AUDIT.append(m)
    return _AUDIT[0]


def lire_arr(sans_arr):
    """-> ({"radarr": liste ou None, "sonarr": liste ou None}, {service: état}). GET seulement (audit_fichiers.get), clés jamais affichées."""
    donnees, etats = {"radarr": None, "sonarr": None}, {}
    if sans_arr:
        return donnees, {"radarr": "non interrogé (--sans-arr)", "sonarr": "non interrogé (--sans-arr)"}
    if ARR_FICHIER:
        try:
            with open(ARR_FICHIER, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        for s in donnees:
            donnees[s] = d.get(s) if isinstance(d.get(s), list) else None
            etats[s] = "ok (fichier d'essai)" if donnees[s] is not None else "illisible (fichier d'essai)"
        return donnees, etats
    for s, chemin in (("radarr", "movie"), ("sonarr", "series")):
        try:
            r = audit().get(s, chemin)
            if not isinstance(r, list):
                raise ValueError("réponse inattendue")
            donnees[s], etats[s] = r, "ok (%d titres)" % len(r)
        except Exception as e:                      # service arrêté, clé absente… : l'inventaire continue, sans juger les titres
            etats[s] = "injoignable (%s)" % type(e).__name__
    return donnees, etats


def canon_arr(chemin):
    """Chemin d'un titre vu par Radarr / Sonarr (conteneur) -> dossier hôte canonique ; avec MENAGE_ARR_FICHIER, le chemin est déjà hôte."""
    if not chemin:
        return ""
    if ARR_FICHIER:
        return os.path.normpath(chemin)
    return audit().dossier_canonique(chemin)


# ------------------------------------------------------------------------------------------------ inventaire
class Inventaire:
    def __init__(self, pool, age_s, arr, etats):
        self.pool, self.age_s, self.arr, self.etats = pool, age_s, arr, etats
        self.cats = {k: [] for k in LIBELLES}
        self.dev = os.lstat(pool).st_dev
        self.vus = {"dossiers": 0, "fichiers": 0, "liens": 0, "srt": 0, "srt_vides": 0, "prives_ecartes": 0, "caches_ecartes": 0,
                    "autres_fs_ecartes": 0, "illisibles": 0}
        self.vides = {}                 # chemin -> date de modification la plus récente du sous-arbre
        self.chemins_arr = set()
        for s in ("radarr", "sonarr"):
            for x in self.arr.get(s) or []:
                c = canon_arr(x.get("path"))
                if c:
                    self.chemins_arr.add(c)

    def rel(self, p):
        return os.path.relpath(p, self.pool)

    def noter(self, cat, chemin, raison, taille=0, mtime=0, genre="fichier"):
        self.cats[cat].append({"chemin": self.rel(chemin), "raison": raison, "taille": taille, "mtime": int(mtime), "genre": genre})

    def ancien(self, mtime):
        return MAINTENANT - mtime >= self.age_s

    def parcourir(self):
        for z in ZONES:
            racine = os.path.join(self.pool, z)
            try:
                st = os.lstat(racine)
            except OSError:
                continue
            if not stat.S_ISDIR(st.st_mode) or st.st_dev != self.dev or prive(z):
                continue
            self.visiter(racine, z)
        self.classer_vides()
        self.fiches()
        for l in self.cats.values():
            l.sort(key=lambda e: e["chemin"])
        return self

    def visiter(self, d, zone):
        """-> (vide, a_video, mtime le plus récent) du sous-arbre. Aucun lien suivi ; dossiers privés, cachés ou d'un autre disque jamais ouverts."""
        self.vus["dossiers"] += 1
        try:
            entrees = sorted(os.scandir(d), key=lambda e: e.name)
            recent = os.lstat(d).st_mtime
        except OSError:
            self.vus["illisibles"] += 1
            return False, False, MAINTENANT
        vide, a_video, nfos, videos = True, False, [], set()
        for e in entrees:
            p = os.path.join(d, e.name)
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                self.vus["illisibles"] += 1
                vide = False
                continue
            if stat.S_ISDIR(st.st_mode):
                if prive(e.name):
                    self.vus["prives_ecartes"] += 1
                    vide = False
                elif e.name.startswith(".") or e.name == "lost+found":
                    self.vus["caches_ecartes"] += 1
                    vide = False
                elif st.st_dev != self.dev:
                    self.vus["autres_fs_ecartes"] += 1
                    vide = False
                else:
                    v, av, r = self.visiter(p, zone)
                    vide, a_video, recent = vide and v, a_video or av, max(recent, r)
                    if v:
                        self.vides[p] = r
                continue
            vide = False
            if stat.S_ISLNK(st.st_mode):
                self.vus["liens"] += 1
                if VIDEO.search(e.name):
                    a_video = True
                    videos.add(os.path.splitext(e.name)[0])
                    if RX_SAMPLE.search(e.name) or RX_SAMPLE.search(os.path.basename(d)):
                        self.noter("echantillon", p, "lien vidéo « sample »", 0, st.st_mtime, "lien")
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            self.vus["fichiers"] += 1
            if RX_SRT.search(e.name):                          # jamais touchés, seulement comptés
                self.vus["srt"] += 1
                self.vus["srt_vides"] += st.st_size == 0
                continue
            cat = raison = None
            if RX_SYSTEME.match(e.name):
                cat, raison = "dechet-systeme", "déchet système"
            elif RX_PART.search(e.name):
                cat, raison = "part-tmp", "téléchargement interrompu"
            elif st.st_size == 0 and not e.name.startswith("."):
                cat, raison = "zero-octet", "fichier vide (0 octet)"
            if VIDEO.search(e.name) and cat != "part-tmp":
                a_video = True
                videos.add(os.path.splitext(e.name)[0])
            if cat:
                if self.ancien(st.st_mtime):
                    self.noter(cat, p, raison, st.st_size, st.st_mtime)
                else:
                    self.noter("recent", p, "%s, modifié il y a moins de %d h" % (raison, self.age_s // 3600), st.st_size, st.st_mtime)
            elif VIDEO.search(e.name) and (RX_SAMPLE.search(e.name) or RX_SAMPLE.search(os.path.basename(d))):
                self.noter("echantillon", p, "vidéo « sample »", st.st_size, st.st_mtime)
            elif RX_TEXTE.search(e.name) and zone not in ZONES_SANS_TEXTE:
                self.noter("texte-release", p, "texte ou lien de release", st.st_size, st.st_mtime)
            elif e.name.lower().endswith(".nfo"):
                nfos.append((p, e.name, st))
        for p, nom, st in nfos:
            if not a_video:
                self.noter("nfo-orphelin", p, "aucune vidéo dans le dossier", st.st_size, st.st_mtime)
            elif nom.lower() not in NFO_GENERIQUES and videos and os.path.splitext(nom)[0] not in videos:
                self.noter("nfo-orphelin", p, "aucune vidéo du même nom dans le dossier", st.st_size, st.st_mtime)
            elif nom.lower() not in NFO_GENERIQUES and not videos:
                self.noter("nfo-orphelin", p, "aucune vidéo à côté (vidéos seulement dans des sous-dossiers)", st.st_size, st.st_mtime)
        return vide, a_video, recent

    def classer_vides(self):
        arr_muet = any(self.arr.get(s) is None for s in ("radarr", "sonarr"))
        for p, recent in sorted(self.vides.items()):
            if os.path.dirname(p) in self.vides:                # seul le plus haut dossier vide est retenu
                continue
            rel = self.rel(p)
            zone, prof = rel.split("/")[0], rel.count("/")
            if rel in STRUCTURE:
                continue
            if zone == ZONE_FANTOMES:
                self.noter("dossier-vide-fantome", p, "dossier fantôme voulu (Trailarr)", 0, recent, "dossier")
            elif p in self.chemins_arr:
                self.noter("dossier-vide-titre", p, "dossier d'un titre de Radarr / Sonarr (sans fichier pour l'instant)", 0, recent, "dossier")
            elif arr_muet and prof == 1:
                self.noter("dossier-vide-titre", p, "non jugé : Radarr ou Sonarr n'a pas répondu", 0, recent, "dossier")
            elif not self.ancien(recent):
                self.noter("recent", p, "dossier vide, modifié il y a moins de %d h" % (self.age_s // 3600), 0, recent, "dossier")
            else:
                self.noter("dossier-vide", p, "dossier vide", 0, recent, "dossier")

    # ---- fiches TMDb / TVDB douteuses : vue du disque, dossier par dossier (rapport seulement)
    def ids_nfo(self, dossier):
        """-> (nombre de .nfo lus, {tmdb}, {tvdb}) pour les .nfo posés directement dans le dossier (fichiers ordinaires, 256 Kio lus au plus)."""
        n, tmdb, tvdb = 0, set(), set()
        try:
            noms = sorted(x.name for x in os.scandir(dossier) if x.name.lower().endswith(".nfo") and x.is_file(follow_symlinks=False))
        except OSError:
            return 0, tmdb, tvdb
        for nom in noms[:5]:
            try:
                with open(os.path.join(dossier, nom), "rb") as f:
                    t = f.read(NFO_MAX).decode("utf-8", "replace")
            except OSError:
                continue
            n += 1
            tmdb.update(int(x) for x in re.findall(r'<uniqueid[^>]*type="tmdb"[^>]*>\s*(\d+)\s*<', t, re.I))
            tmdb.update(int(x) for x in re.findall(r"<tmdbid>\s*(\d+)\s*<", t, re.I))
            tmdb.update(int(x) for x in re.findall(r"themoviedb\.org/(?:movie|tv)/(\d+)", t, re.I))
            tvdb.update(int(x) for x in re.findall(r'<uniqueid[^>]*type="tvdb"[^>]*>\s*(\d+)\s*<', t, re.I))
            tvdb.update(int(x) for x in re.findall(r"<tvdbid>\s*(\d+)\s*<", t, re.I))
            tvdb.update(int(x) for x in re.findall(r"thetvdb\.com/[^\s<\"']*?[?&]id=(\d+)", t, re.I))      # fiche « adresse » de Kodi (une ligne)
        return n, tmdb, tvdb

    def titres_possibles(self, x):
        l = [x.get("title"), x.get("originalTitle"), x.get("sortTitle")]
        l += [(a or {}).get("title") for a in x.get("alternateTitles") or []]
        return [t for t in l if t]

    def titre_contredit(self, nom, x):
        m = TITRE_ANNEE.match(nom)
        if not m:
            return None
        t, annee = norme(m.group("titre")), int(m.group("annee"))
        possibles = [norme(p) for p in self.titres_possibles(x)]
        if t and possibles and not any(t == p or difflib.SequenceMatcher(None, t, p).ratio() >= 0.85 for p in possibles if p):
            return "titre du dossier « %s » différent de « %s »" % (m.group("titre"), x.get("title"))
        if x.get("year") and abs(int(x["year"]) - annee) > 1:
            return "année du dossier %d différente de %s" % (annee, x.get("year"))
        return None

    def fiches(self):
        self.fiches_zone("movies", "radarr", "Radarr", (("tmdb", ID_TMDB, "tmdbId"),))
        self.fiches_zone("tv", "sonarr", "Sonarr", (("tvdb", ID_TVDB, "tvdbId"), ("tmdb", ID_TMDB, "tmdbId")))
        self.fiches_zone("trident-series", "sonarr", "Sonarr", ())

    def fiches_zone(self, zone, service, nom_service, cles):
        racine = os.path.join(self.pool, zone)
        try:
            dossiers = sorted(e.name for e in os.scandir(racine)
                              if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and not prive(e.name))
        except OSError:
            return
        titres = self.arr.get(service)
        par_chemin, par_id = {}, {c[0]: {} for c in cles}
        for x in titres or []:
            c = canon_arr(x.get("path"))
            if c:
                par_chemin[c] = x
            for genre, _, champ in cles:
                if x.get(champ):
                    par_id[genre].setdefault(int(x[champ]), x)
        for nom in dossiers:
            p = os.path.join(racine, nom)
            m = VERSION_GARDEE.match(nom)
            principal, version = (m.group("principal"), True) if m else (nom, False)
            raisons = []
            connu = par_chemin.get(p)
            ident = None
            for genre, rx, champ in cles:
                mm = rx.search(principal)
                if mm:
                    ident = (genre, int(mm.group(1)), champ)
                    break
            if cles and not ident:
                raisons.append("dossier sans identifiant {%s-N}" % cles[0][0]
                               + (" (%s y range « %s », %s %s)" % (nom_service, connu.get("title"), cles[0][0], connu.get(cles[0][2])) if connu else ""))
            if titres is not None:
                if ident:
                    genre, n, champ = ident
                    x = par_id[genre].get(n)
                    if connu and connu.get(champ) and int(connu[champ]) != n:
                        raisons.append("dossier {%s-%d} mais %s y range « %s » (%s %s)" % (genre, n, nom_service, connu.get("title"), genre, connu[champ]))
                    elif x is None:
                        raisons.append("{%s-%d} inconnu de %s (aucun titre géré ne porte cet identifiant)" % (genre, n, nom_service))
                    else:
                        if not version and canon_arr(x.get("path")) != p:
                            raisons.append("%s range « %s » dans un autre dossier : %s" % (nom_service, x.get("title"), neutre(canon_arr(x.get("path")))))
                        r = self.titre_contredit(principal, x)
                        if r:
                            raisons.append(r + " (%s, %s %d%s)" % (nom_service, genre, n, " ; ce dossier est pourtant celui de %s : titre traduit ? à vérifier"
                                                                   % nom_service if canon_arr(x.get("path")) == p else ""))
                elif not connu and not version:
                    raisons.append("dossier inconnu de %s (aucun titre géré n'a ce chemin)" % nom_service)
            n_nfo, tmdb, tvdb = self.ids_nfo(p)
            if n_nfo:
                trouves = {"tmdb": tmdb, "tvdb": tvdb}
                if not tmdb and not tvdb:
                    raisons.append("fiche .nfo sans identifiant tmdb ni tvdb")
                elif ident and trouves[ident[0]] and ident[1] not in trouves[ident[0]]:
                    raisons.append("fiche .nfo : %s %s, dossier : %s %d" % (ident[0], ", ".join(map(str, sorted(trouves[ident[0]]))), ident[0], ident[1]))
                elif not ident and connu:               # dossier sans identifiant (trident-series) : la fiche contre Radarr / Sonarr
                    for genre, champ in (("tvdb", "tvdbId"), ("tmdb", "tmdbId")):
                        if trouves[genre] and connu.get(champ) and int(connu[champ]) not in trouves[genre]:
                            raisons.append("fiche .nfo : %s %s, %s : %s %s" % (genre, ", ".join(map(str, sorted(trouves[genre]))), nom_service, genre, connu[champ]))
            if raisons:
                self.noter("fiche-douteuse", p, " ; ".join(raisons), 0, 0, "dossier")

    def resume(self):
        return {"pool": self.pool, "date": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(MAINTENANT)), "age_heures": self.age_s // 3600,
                "sources": self.etats, "parcours": self.vus,
                "compteurs": {k: len(v) for k, v in self.cats.items()},
                "octets": {k: sum(e["taille"] for e in v) for k, v in self.cats.items()},
                "categories": self.cats}


def inventorier(args):
    arr, etats = lire_arr(args.sans_arr)
    return Inventaire(POOL, int(args.age_heures * 3600), arr, etats).parcourir()


# ------------------------------------------------------------------------------------------------ sorties
def afficher(inv, n):
    r = inv.resume()
    print("Pool : %s   (éléments sûrs = plus vieux que %d h)" % (r["pool"], r["age_heures"]))
    print("Radarr : %s   Sonarr : %s" % (r["sources"].get("radarr"), r["sources"].get("sonarr")))
    v = r["parcours"]
    print("Parcouru : %(dossiers)d dossiers, %(fichiers)d fichiers, %(liens)d liens (non suivis) ; .srt laissés : %(srt)d dont %(srt_vides)d vides ; "
          "écartés sans être ouverts : %(prives_ecartes)d privés, %(caches_ecartes)d cachés, %(autres_fs_ecartes)d autre disque ; illisibles : %(illisibles)d" % v)
    for k, lib in LIBELLES.items():
        l = inv.cats[k]
        print("\n%-22s %5d   %s%s" % (k, len(l), lib, "   [déplacé par --appliquer]" if k in SURES else ""))
        for e in l[:n]:
            print("    %s   (%s)" % (neutre(e["chemin"]), neutre(e["raison"], 400)))
        if len(l) > n:
            print("    … et %d autres" % (len(l) - n))


def ecrire_rapport(inv, chemin, n=20):
    r = inv.resume()
    v = r["parcours"]
    L = ["# Ménage du pool : inventaire du %s" % r["date"], "",
         "Produit par `scripts/qualite/menage-pool.py --simuler --rapport` : **lecture seule**, rien n'a été déplacé, supprimé ni renommé.", "",
         "- Pool : `%s` ; zones parcourues : %s." % (r["pool"], ", ".join(ZONES)),
         "- Radarr : %s ; Sonarr : %s (GET seulement)." % (r["sources"].get("radarr"), r["sources"].get("sonarr")),
         "- Parcouru : %d dossiers, %d fichiers, %d liens symboliques (jamais suivis)." % (v["dossiers"], v["fichiers"], v["liens"]),
         "- Sous-titres `.srt` : %d, dont %d vides ; **jamais touchés** (seulement comptés)." % (v["srt"], v["srt_vides"]),
         "- Écartés sans être ouverts : %d dossier(s) privé(s), %d dossier(s) caché(s), %d sur un autre disque ; illisibles : %d."
         % (v["prives_ecartes"], v["caches_ecartes"], v["autres_fs_ecartes"], v["illisibles"]),
         "- Un élément « sûr » n'est retenu que s'il a plus de %d h (date de modification)." % r["age_heures"], "",
         "## Compteurs", "", "| Catégorie | Nombre | Taille | Traité par `--appliquer` |", "|---|---:|---:|---|"]
    for k, lib in LIBELLES.items():
        L.append("| %s (`%s`) | %d | %s | %s |" % (lib, k, r["compteurs"][k], taille_lisible(r["octets"][k]), "oui (déplacement en corbeille)" if k in SURES else "non"))
    for k, lib in LIBELLES.items():
        l = inv.cats[k]
        L += ["", "## %s : %d" % (lib, len(l)), ""]
        if not l:
            L.append("Aucun.")
            continue
        if k == "fiche-douteuse":
            L += ["| Dossier | Raison |", "|---|---|"] + ["| `%s` | %s |" % (neutre(e["chemin"]), neutre(e["raison"], 600)) for e in l]
            continue
        L += ["- `%s` : %s" % (neutre(e["chemin"]), neutre(e["raison"], 300)) for e in l[:n]]
        if len(l) > n:
            L.append("- … et %d autres (liste complète : `--json`)." % (len(l) - n))
    os.makedirs(os.path.dirname(os.path.abspath(chemin)), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def taille_lisible(o):
    for u in ("o", "Ko", "Mo", "Go"):
        if o < 1024 or u == "Go":
            return ("%d %s" % (o, u)) if u == "o" else ("%.1f %s" % (o, u)).replace(".", ",")
        o /= 1024.0


# ------------------------------------------------------------------------------------------------ appliquer / retour
def sortie2(message):
    sys.stderr.write("menage-pool : %s\n" % message)
    sys.exit(2)


def verrou(creer):
    """Verrou d'un seul passage à la fois, posé sur le dossier de la corbeille (aucun fichier créé). --retour ne crée jamais la corbeille."""
    if creer:
        os.makedirs(CORBEILLE, exist_ok=True)
    elif not os.path.isdir(CORBEILLE):
        return None
    fd = os.open(CORBEILLE, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sortie2("un autre passage de menage-pool tient le verrou (%s)" % CORBEILLE)
    return fd


def sous_arbre_vide(p, dev):
    """Vrai si p est un dossier qui ne contient QUE des dossiers (aucun fichier, aucun lien), tous sur le même disque et non privés."""
    for base, dossiers, fichiers in os.walk(p, followlinks=False):
        if fichiers or os.lstat(base).st_dev != dev:
            return False
        for d in dossiers:
            if os.path.islink(os.path.join(base, d)) or prive(d) or d.startswith("."):
                return False
    return True


def encore_valable(cat, p, age_s, dev):
    """Revérification juste avant le déplacement : l'élément est toujours ce que l'inventaire a vu. -> motif de refus ou None."""
    rel = os.path.relpath(p, POOL)
    if rel.startswith("..") or rel.split("/")[0] not in ZONES or rel.split("/")[0] == ZONE_FANTOMES or rel.count("/") < 1:
        return "hors des zones traitées"
    if chemin_prive(rel) or RX_SRT.search(p) or rel in STRUCTURE:
        return "protégé"
    if os.path.realpath(os.path.dirname(p)) != os.path.join(os.path.realpath(POOL), os.path.dirname(rel)):
        return "un dossier parent est un lien symbolique"
    try:
        st = os.lstat(p)
    except OSError:
        return "disparu"
    if st.st_dev != dev:
        return "autre système de fichiers"
    if MAINTENANT - st.st_mtime < age_s:
        return "devenu récent"
    nom = os.path.basename(p)
    if cat == "dossier-vide":
        return None if stat.S_ISDIR(st.st_mode) and sous_arbre_vide(p, dev) else "n'est plus un dossier vide"
    if not stat.S_ISREG(st.st_mode):
        return "n'est plus un fichier ordinaire"
    if cat == "zero-octet":
        return None if st.st_size == 0 and not nom.startswith(".") else "n'est plus vide"
    if cat == "part-tmp":
        return None if RX_PART.search(nom) else "nom inattendu"
    if cat == "dechet-systeme":
        return None if RX_SYSTEME.match(nom) else "nom inattendu"
    return "catégorie non traitée"


def appliquer(args):
    inv = inventorier(args)
    lot = time.strftime("%Y%m%d-%H%M%S", time.localtime(MAINTENANT))
    base = os.path.join(CORBEILLE, lot)
    if os.path.exists(base):
        sortie2("le lot %s existe déjà" % lot)
    a_faire = [(k, e) for k in SURES for e in inv.cats[k]]
    if not a_faire:
        print("Rien à déplacer.")
        return 0
    fd = verrou(True)
    if os.lstat(CORBEILLE).st_dev != inv.dev:
        sortie2("la corbeille %s n'est pas sur le même système de fichiers que le pool : rien n'est fait" % CORBEILLE)
    os.makedirs(base)
    jours = jours_corbeille()
    journal = os.path.join(base, "journal.jsonl")
    faits = refus = 0
    with open(journal, "a", encoding="utf-8") as j:
        def ecrire(d):
            j.write(json.dumps(d, ensure_ascii=False) + "\n")
            j.flush()
            os.fsync(j.fileno())
        ecrire({"action": "debut", "lot": lot, "pool": POOL, "date": int(MAINTENANT), "garde_jours": jours,
                "purge_possible_apres": time.strftime("%Y-%m-%d", time.localtime(MAINTENANT + jours * 86400))})
        for cat, e in a_faire:
            src, dst = os.path.join(POOL, e["chemin"]), os.path.join(base, e["chemin"])
            motif = encore_valable(cat, src, inv.age_s, inv.dev)
            if not motif and os.path.lexists(dst):
                motif = "déjà présent dans le lot"
            if motif:
                refus += 1
                ecrire({"action": "refus", "categorie": cat, "origine": src, "motif": motif})
                print("refusé  %s : %s" % (neutre(e["chemin"]), motif))
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            ecrire({"action": "deplacement", "categorie": cat, "origine": src, "corbeille": dst, "genre": e["genre"], "taille": e["taille"]})
            try:
                os.rename(src, dst)                 # même système de fichiers : jamais de copie, jamais de suppression
            except OSError as x:
                refus += 1
                ecrire({"action": "echec", "origine": src, "motif": "%s" % x.strerror})
                print("échec   %s : %s" % (neutre(e["chemin"]), x.strerror))
                continue
            faits += 1
            print("déplacé %s" % neutre(e["chemin"]))
        ecrire({"action": "fin", "deplaces": faits, "refus": refus})
    os.close(fd)
    print("\n%d élément(s) déplacé(s) dans %s (gardé %d jours ; ce script ne purge rien), %d refus." % (faits, base, jours, refus))
    print("Retour arrière : python3 -I %s --retour %s" % (os.path.abspath(__file__), lot))
    return 1 if refus else 0


def retour(args):
    fd = verrou(False)
    if fd is None:
        print("Aucune corbeille %s : rien à remettre." % CORBEILLE)
        return 0
    lot = args.retour
    if lot == "dernier":
        try:
            lots = sorted(x for x in os.listdir(CORBEILLE) if re.match(r"^\d{8}-\d{6}$", x) and os.path.isfile(os.path.join(CORBEILLE, x, "journal.jsonl")))
        except OSError:
            lots = []
        if not lots:
            print("Aucun lot dans %s : rien à remettre." % CORBEILLE)
            return 0
        lot = lots[-1]
    if not re.match(r"^\d{8}-\d{6}$", lot):
        sortie2("lot attendu sous la forme AAAAMMJJ-HHMMSS")
    base = os.path.join(CORBEILLE, lot)
    journal = os.path.join(base, "journal.jsonl")
    try:
        with open(journal, encoding="utf-8") as f:
            lignes = [json.loads(l) for l in f if l.strip()]
    except (OSError, ValueError):
        sortie2("journal illisible : %s" % journal)
    echecs, faits = set(), set()
    for l in lignes:
        if l.get("action") == "echec":
            echecs.add(l.get("origine"))
        if l.get("action") == "remis":
            faits.add(l.get("origine"))
    remis = laisses = 0
    with open(journal, "a", encoding="utf-8") as j:
        for l in reversed(lignes):
            if l.get("action") != "deplacement" or l["origine"] in faits:
                continue
            src, dst = l["corbeille"], l["origine"]
            if not (src.startswith(base + "/") and dst.startswith(POOL + "/")) or ".." in src.split("/") + dst.split("/"):
                print("laissé  %s : chemin du journal hors du lot ou du pool" % neutre(dst)); laisses += 1
                continue
            if not os.path.lexists(src):
                if dst not in echecs:
                    print("laissé  %s : plus dans la corbeille" % neutre(os.path.relpath(dst, POOL))); laisses += 1
                continue
            if os.path.lexists(dst):
                print("laissé  %s : un élément existe de nouveau à cet endroit (rien n'est écrasé)" % neutre(os.path.relpath(dst, POOL))); laisses += 1
                continue
            if args.simuler_retour:
                print("serait remis %s" % neutre(os.path.relpath(dst, POOL))); remis += 1
                continue
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.rename(src, dst)
            except OSError as x:
                print("échec   %s : %s" % (neutre(os.path.relpath(dst, POOL)), x.strerror)); laisses += 1
                continue
            j.write(json.dumps({"action": "remis", "origine": dst, "date": int(time.time())}, ensure_ascii=False) + "\n")
            j.flush()
            remis += 1
            print("remis   %s" % neutre(os.path.relpath(dst, POOL)))
    os.close(fd)
    print("\nLot %s : %d élément(s) %s, %d laissé(s)." % (lot, remis, "à remettre (simulation)" if args.simuler_retour else "remis en place", laisses))
    return 1 if laisses else 0


# ------------------------------------------------------------------------------------------------ principal
def principal():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--simuler", action="store_true")
    ap.add_argument("--appliquer", action="store_true")
    ap.add_argument("--retour", nargs="?", const="dernier")
    ap.add_argument("--rapport")
    ap.add_argument("--json")
    ap.add_argument("--age-heures", type=float, default=48.0)
    ap.add_argument("--sans-arr", action="store_true")
    ap.add_argument("--exemples", type=int, default=20)
    try:
        args = ap.parse_args()
    except SystemExit:
        sortie2("usage : menage-pool.py [--simuler | --appliquer | --retour [LOT]] [--rapport F.md] [--json F] [--age-heures N] [--sans-arr]")
    if args.appliquer and (args.simuler or args.retour):
        sortie2("--appliquer ne se combine ni avec --simuler ni avec --retour")
    if args.age_heures < 0:
        sortie2("--age-heures négatif")
    motif = racine_refusee(POOL)
    if motif:
        sortie2("%s : %s" % (POOL, motif))
    priorite_basse()
    args.simuler_retour = bool(args.retour and args.simuler)
    if args.retour:
        return retour(args)
    if args.appliquer:
        return appliquer(args)
    inv = inventorier(args)
    afficher(inv, max(0, args.exemples))
    if args.rapport:
        ecrire_rapport(inv, args.rapport)
        print("\nRapport écrit : %s" % args.rapport)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(inv.resume(), f, ensure_ascii=False, indent=1)
        print("Inventaire JSON écrit : %s" % args.json)
    print("\nSimulation : rien n'a été déplacé. --appliquer déplacerait %d élément(s) vers %s/<date>/."
          % (sum(len(inv.cats[k]) for k in SURES), CORBEILLE))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
