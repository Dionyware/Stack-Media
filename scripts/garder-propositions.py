#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""garder-propositions.py (garder-intelligent-20261229) : PROPOSEUR de « Garder sur la station ». Il calcule ce qu'il serait intelligent de
garder sur le disque de la station, ou d'y libérer, et NE DÉCLENCHE RIEN : la copie reste une demande du propriétaire, titre par titre
(décision du 19/12), par scripts/rapatrier.py. Ici : aucune copie, aucune suppression, aucune écriture vers Radarr, Sonarr ou la box,
aucune recherche, aucune autre version. Seule la copie à l'octet de la version DÉJÀ prise est proposée (rapatrier.py --ajouter), ou son
retour au lien AllDebrid d'origine (rapatrier.py --retour). Jamais de version allégée ni réencodée.

usage : garder-propositions.py [--simuler] | --appliquer        (lancer avec python3 -I)
  --simuler   (défaut) calcule et affiche le résumé ; n'écrit RIEN
  --appliquer écrit UNIQUEMENT <données>/garder/propositions.json (0640, groupe du dossier 0750 root:media, écriture atomique)
  --json      affiche le JSON complet sur la sortie standard (avec --simuler)

Sources, toutes en LECTURE :
  Radarr /movie, Sonarr /series et /episodefile?seriesId= (GET seulement ; clés lues dans secrets/apps.env, jamais affichées) ;
  ma-liste.json (Ma liste) ; fonctions/reprises.json (en cours, prochain épisode) ; fonctions/sagas.json (volet suivant d'une saga) ;
  fonctions/vus/<profil>.json (déjà vu, et depuis quand ; le journal de visionnage y est déjà compté) ;
  liens/etat.json (veille des liens : lien déjà tombé) ; qualite/versions-gardees.json (double version) ;
  config/rapatriement/registre.json (copies faites par rapatrier.py) et etat.json (titres déjà en file) ; config/seuils-espace.json par
  seuils_espace.py (échelle des seuils) ; statvfs (place libre) et fonctions/espace.json d'espace.py (projection : le plus bas des N jours
  à venir, modèle prudent). Les sagas suivent la règle de pertinence.py (volet suivant = premier volet pas encore vu, déjà dans sagas.json).

« À garder » : un film ou une saison dont le fichier courant est un lien AllDebrid vivant. Score = somme des poids de config/garder.json,
chaque raison dite en mots. Retenus par score décroissant tant que le budget (budget_go) n'est pas dépassé et que la place libre du disque
écrit reste au-dessus du plancher. Le plancher n'est JAMAIS sous arret_essentiel_go (pool) ni sous arret_go (Trident) de seuils_espace.py.

« Place à rendre » : une copie du registre de rapatrier.py, vue depuis longtemps, ni dans Ma liste ni en cours. Garde-fous, tous obligatoires
(sinon refus, raison dite dans « non_rendus ») : jamais un fichier du Trident ; jamais une copie que rapatrier.py n'a pas faite lui-même
(copie faite à la main, import direct, double version gardée exprès) ; jamais la seule copie connue : le lien AllDebrid d'origine doit
exister, avoir la même taille et SE LIRE (début et fin) ; le fichier en place doit être la copie du registre, et Radarr / Sonarr doivent
encore la désigner. Tout ce qui n'est pas vérifiable est refusé.
"""
import datetime, grp, json, os, re, stat, sys, time, urllib.request

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import seuils_espace  # noqa: E402

E = os.environ.get
PILE = E("GARDER_PILE", E("MEDIA_STACK_RACINE", "/srv/media-stack"))
DATA = E("GARDER_DATA", PILE + "/config/demandes/data")
SORTIE = E("GARDER_SORTIE", DATA + "/garder")
PROPOSITIONS = SORTIE + "/propositions.json"
CONFIG = E("GARDER_CONFIG", PILE + "/config/garder.json")
SECRETS = E("GARDER_SECRETS", PILE + "/secrets")
REGISTRE = E("GARDER_REGISTRE", PILE + "/config/rapatriement/registre.json")
ETAT_RAPATRIER = E("GARDER_ETAT_RAPATRIER", os.path.dirname(REGISTRE) + "/etat.json")
RADARR = E("GARDER_RADARR", "http://127.0.0.1:7878/api/v3")
SONARR = E("GARDER_SONARR", "http://127.0.0.1:8989/api/v3")
POOL = E("GARDER_POOL", "/srv/media/library").rstrip("/")
TRIDENT = E("GARDER_TRIDENT", "/srv/media/trident").rstrip("/")
DEBRID_HOTE = E("GARDER_DEBRID_HOTE", "/srv/media/debrid").rstrip("/") + "/"
DEBRID_CONT = "/mnt/debrid/"
ARR_HOTE = [("/data/library/", POOL + "/"), ("/data/trident/films/", TRIDENT + "/Films/"), ("/data/trident/series/", TRIDENT + "/Séries/")]
RAPATRIER = "python3 -I /srv/media-stack/scripts/rapatrier.py"       # chemin écrit dans les commandes proposées (jamais lancé d'ici)
GO = 1e9
RX_SE = re.compile(r"[Ss](\d{1,2})[Ee](\d{1,3})")
ECHANTILLON = 64 * 1024

# Valeurs prudentes, les mêmes que config/garder.json livré (fichier absent ou illisible : celles-ci).
DEFAUT = {
    "budget_go": 300,                # place totale que les propositions « à garder » peuvent demander, tous disques confondus
    "titre_max_go": 120,             # au-delà, un titre n'est pas proposé (il reste possible à la main)
    "nombre_max": 25,                # propositions « à garder » au plus
    "score_min": 20,                 # en dessous, pas de proposition
    "plancher_libre_go": {"pool": 1000, "trident": 500},   # place libre à laisser APRÈS les copies proposées ; jamais sous l'arrêt essentiel
    "projection_jours": 30,          # place libre retenue = le plus bas entre aujourd'hui et la projection d'espace.py sur N jours (0 = statvfs seul)
    "projection_age_max_h": 48,      # projection plus vieille : ignorée (statvfs seul), et dit
    "rendre_vu_depuis_jours": 90,    # « vue depuis longtemps »
    "poids": {"ma_liste": 50, "ma_liste_plus_tard": 15, "en_cours": 40, "prochain_episode": 35, "saga_volet_suivant": 25, "lien_deja_tombe": 40,
              "lien_tombe_supplement": 15, "deja_vu": -30, "deja_vu_ancien": -45, "double_version": -25,
              "taille_par_go": -0.2, "taille_max": -20},
}


def config(chemin=None):
    c = json.loads(json.dumps(DEFAUT))
    try:
        brut = json.load(open(chemin or CONFIG, encoding="utf-8"))
    except (OSError, ValueError):
        return c
    for k, v in c.items():
        b = brut.get(k) if isinstance(brut, dict) else None
        if isinstance(v, dict):
            for kk in v:
                if isinstance(b, dict) and isinstance(b.get(kk), (int, float)) and not isinstance(b.get(kk), bool):
                    v[kk] = b[kk]
        elif isinstance(b, (int, float)) and not isinstance(b, bool) and b >= 0:
            c[k] = b
    return c


def lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def hote(c):
    for a, b in ARR_HOTE:
        if c and c.startswith(a):
            return b + c[len(a):]
    return None


def go(octets):
    return round((octets or 0) / GO, 1)


def go_txt(x):
    return ("%d Go" % round(x)) if x >= 10 else ("%.1f Go" % x).replace(".", ",")


class Sources:
    """Tout ce que le calcul lit. La version réelle est ici ; les essais la remplacent par des données inventées."""

    _cle = {}
    _montage = None

    def _secret(self, nom):
        if not self._cle:
            try:
                for l in open(os.path.join(SECRETS, "apps.env"), encoding="utf-8"):
                    l = l.strip()
                    if "=" in l and not l.startswith("#"):
                        k, v = l.split("=", 1)
                        self._cle.setdefault(k.replace("export ", "").strip(), v.strip().strip('"').strip("'"))
            except OSError:
                pass
        return self._cle.get(nom, "")

    def _get(self, base, nom_cle, chemin):
        """GET et rien d'autre : la méthode est fixée ici, aucun corps n'est jamais envoyé."""
        r = urllib.request.Request(base + chemin, headers={"X-Api-Key": self._secret(nom_cle), "Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(r, timeout=60) as f:
            return json.load(f)

    def films(self):
        return self._get(RADARR, "RADARR_API_KEY", "/movie")

    def series(self):
        return self._get(SONARR, "SONARR_API_KEY", "/series")

    def fichiers_serie(self, serie_id):
        return self._get(SONARR, "SONARR_API_KEY", "/episodefile?seriesId=%d" % int(serie_id))

    # --- données locales
    def ma_liste(self):
        return lire_json(DATA + "/ma-liste.json", {}) or {}

    def reprises(self):
        return (lire_json(DATA + "/fonctions/reprises.json", {}) or {}).get("profils") or {}

    def sagas(self):
        return (lire_json(DATA + "/fonctions/sagas.json", {}) or {}).get("sagas") or []

    def vus(self):
        out, d = {}, DATA + "/fonctions/vus"
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if n.endswith(".json"):
                x = lire_json(os.path.join(d, n), None)
                if isinstance(x, dict):
                    out[n[:-5]] = x
        return out

    def liens(self):
        return (lire_json(DATA + "/liens/etat.json", {}) or {}).get("titres") or {}

    def versions_gardees(self):
        return (lire_json(DATA + "/qualite/versions-gardees.json", {}) or {}).get("films") or {}

    def registre(self):
        """-> dict, ou None s'il est illisible (alors RIEN n'est proposé à rendre). Absent = vide."""
        if not os.path.exists(REGISTRE):
            return {}
        d = lire_json(REGISTRE, None)
        return d if isinstance(d, dict) and all(isinstance(v, dict) for v in d.values()) else None

    def seuils(self):
        return seuils_espace.lire()

    def projection(self):
        """fonctions/espace.json d'espace.py -> (maj, [{jour, wd_libre_go, trident_libre_go}]) ; (None, []) s'il est illisible."""
        d = lire_json(DATA + "/fonctions/espace.json", {}) or {}
        pts = (d.get("projection") or {}).get("points") if isinstance(d.get("projection"), dict) else None
        return (d.get("maj") if isinstance(d.get("maj"), (int, float)) else None), (pts if isinstance(pts, list) else [])

    def en_file(self):
        """Clés déjà dans la file de rapatrier.py (file, en cours, attente), lues dans son etat.json. Illisible : None (rien proposé)."""
        if not os.path.exists(ETAT_RAPATRIER):
            return set()
        d = lire_json(ETAT_RAPATRIER, None)
        if not isinstance(d, dict):
            return None
        out = set()
        for ou in ("file", "en_cours", "attente"):
            for t in d.get(ou) or []:
                if isinstance(t, dict) and isinstance(t.get("cle"), str):
                    out.add(t["cle"])
                    ids = t.get("ids") or {}
                    if _ent(ids.get("sonarr_serie_id")) and _ent(ids.get("saison")) is not None:
                        out.add("serie:%d:%d" % (_ent(ids["sonarr_serie_id"]), _ent(ids["saison"])))
        return out

    # --- disque (métadonnées ; le contenu n'est lu que pour prouver qu'un lien AllDebrid se lit : 2 × 64 Kio)
    def cible_lien(self, h):
        """Cible du lien si h est un lien, sinon None."""
        try:
            return os.readlink(h) if os.path.islink(h) else None
        except OSError:
            return None

    def taille_fichier(self, h):
        """Taille d'un VRAI fichier (pas un lien) ; None sinon."""
        try:
            st = os.lstat(h)
        except OSError:
            return None
        return st.st_size if stat.S_ISREG(st.st_mode) else None

    def disque(self, h):
        """Disque réellement écrit par une copie en place : « trident » ou « pool » (un dossier de série du Trident peut être un lien vers le pool)."""
        reel = os.path.realpath(os.path.dirname(h))
        return "trident" if (reel + "/").startswith(os.path.realpath(TRIDENT) + "/") else "pool"

    def libre_go(self, disque):
        try:
            st = os.statvfs(TRIDENT if disque == "trident" else POOL)
            return st.f_bavail * st.f_frsize / GO
        except OSError:
            return None

    def debrid(self, cible, taille=None, lire=False):
        """État du fichier AllDebrid visé par un lien -> (ok, raison). lire : prouve aussi qu'il se lit (début et fin)."""
        if not isinstance(cible, str) or not cible.startswith(DEBRID_CONT) or "/../" in cible:
            return False, "le lien ne vise pas AllDebrid"
        if self._montage is None:                     # un seul relevé du montage par passage (un essai par cas, pas de relance)
            try:
                self._montage = "ok" if os.listdir(DEBRID_HOTE + "alldebrid/__all__") else "vide"
            except OSError:
                self._montage = "muet"
        if self._montage == "vide":
            return None, "le montage AllDebrid est vide : non vérifiable"
        if self._montage == "muet":
            return None, "le montage AllDebrid ne répond pas : non vérifiable"
        ch = DEBRID_HOTE + cible[len(DEBRID_CONT):]
        try:
            t = os.stat(ch).st_size
        except OSError:
            return False, "le lien AllDebrid n'existe plus"
        if taille is not None and t != taille:
            return False, "le fichier AllDebrid n'a plus la même taille"
        if lire:
            try:
                with open(ch, "rb") as f:
                    debut = f.read(ECHANTILLON)
                    f.seek(max(0, t - ECHANTILLON))
                    fin = f.read(ECHANTILLON)
                if len(debut) != min(t, ECHANTILLON) or len(fin) != min(t, ECHANTILLON):
                    return False, "le lien AllDebrid ne se lit pas en entier"
            except OSError:
                return False, "le lien AllDebrid existe mais ne se lit pas"
        return True, ""


# --------------------------------------------------------------------------------------------------------------- contexte commun
def _ent(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


class Contexte:
    """Index des sources locales : Ma liste, en cours, prochain épisode, saga, vus, liens tombés, doubles versions."""

    def __init__(self, S, maintenant):
        self.t = maintenant
        self.liste = {"movie": set(), "tv": set()}
        for _, L in (S.ma_liste() or {}).items():
            for x in L if isinstance(L, list) else []:
                if isinstance(x, dict) and x.get("type") in self.liste and _ent(x.get("tmdb")):
                    self.liste[x["type"]].add(_ent(x["tmdb"]))
        self.en_cours_film, self.en_cours_serie, self.prochain = set(), {}, {}
        for _, L in (S.reprises() or {}).items():
            for x in L if isinstance(L, list) else []:
                if not isinstance(x, dict) or not _ent(x.get("tmdb")) or x.get("type") not in ("reprendre", "suite"):
                    continue
                tmdb, m = _ent(x["tmdb"]), RX_SE.search(str(x.get("episode") or ""))
                if x.get("genre") == "movie":
                    self.en_cours_film.add(tmdb)
                elif m:
                    (self.en_cours_serie if x["type"] == "reprendre" else self.prochain).setdefault(tmdb, (int(m.group(1)), int(m.group(2))))
        self.saga = {}
        for s in S.sagas() or []:
            for _, p in ((s.get("profils") or {}) if isinstance(s, dict) else {}).items():
                if isinstance(p, dict) and (p.get("vus") or 0) > 0 and _ent(p.get("prochain")):
                    self.saga.setdefault(_ent(p["prochain"]), str(s.get("nom") or ""))
        # vus : {tmdb: date la plus récente | 0 si la date est inconnue}
        self.film_vu, self.ep_vu = {}, {}
        for _, v in (S.vus() or {}).items():
            for f in v.get("films") or []:
                if _ent(f.get("tmdb")):
                    self._note(self.film_vu, _ent(f["tmdb"]), f.get("quand"))
            for s in v.get("series") or []:
                for e in s.get("episodes") or []:
                    if _ent(s.get("tmdb")) and _ent(e.get("s")) is not None and _ent(e.get("e")) is not None:
                        self._note(self.ep_vu, (_ent(s["tmdb"]), _ent(e["s"]), _ent(e["e"])), e.get("quand"))
        self.tombes_film, self.tombes_saison = {}, {}
        for cle, x in (S.liens() or {}).items():
            n = _ent(x.get("morts_total")) or 0 if isinstance(x, dict) else 0      # morts CONFIRMÉS par liens-veille (morts_vus = pas encore confirmé)
            if n <= 0:
                continue
            if x.get("type") == "film" and _ent(x.get("radarr_id") or cle.split(":")[-1]):
                self.tombes_film[_ent(x.get("radarr_id") or cle.split(":")[-1])] = n
            elif x.get("type") == "saison" and _ent(x.get("sonarr_id")) and _ent(x.get("saison")) is not None:
                self.tombes_saison[(_ent(x["sonarr_id"]), _ent(x["saison"]))] = n
        self.doubles, self.fichiers_doubles = {}, set()
        for tmdb, L in (S.versions_gardees() or {}).items():
            for x in L if isinstance(L, list) else []:
                if isinstance(x, dict) and _ent(tmdb):
                    self.doubles.setdefault(_ent(tmdb), []).append(x)
                    if hote(x.get("fichier")):
                        self.fichiers_doubles.add(hote(x["fichier"]))

    @staticmethod
    def _note(d, cle, quand):
        q = quand if isinstance(quand, (int, float)) and quand > 0 else 0
        d[cle] = max(d.get(cle, 0), q) if cle in d else q

    def jours(self, quand):
        return None if not quand else max(0, int((self.t - quand) // 86400))

    def favori(self, genre, tmdb, saison=None, episode=None):
        """Raison pour laquelle un titre ne doit pas être rendu, ou None."""
        if tmdb in self.liste["movie" if genre == "film" else "tv"]:
            return "dans Ma liste"
        if genre == "film":
            if tmdb in self.en_cours_film:
                return "en cours"
            if tmdb in self.saga:
                return "volet suivant d'une saga commencée"
        else:
            if tmdb in self.en_cours_serie or tmdb in self.prochain:
                return "série en cours"
        return None


def depuis_txt(j):
    if j is None:
        return "à une date inconnue"
    if j < 1:
        return "aujourd'hui"
    if j < 60:
        return "il y a %d jour%s" % (j, "s" if j > 1 else "")
    return "il y a %d mois" % round(j / 30.4)


# --------------------------------------------------------------------------------------------------------------- à garder
def _score(C, P, genre, radarr_id, sonarr_id, tmdb, saison, episodes, taille_go, ancien_j, plus_tard=False):
    """-> (score, [raisons {critere, points, texte}]). plus_tard : saison d'une série de Ma liste au-delà de la saison à voir et de la suivante."""
    R = []

    def r(critere, texte, points=None):
        R.append({"critere": critere, "points": round(P[critere] if points is None else points, 1), "texte": texte})

    if tmdb in C.liste["movie" if genre == "film" else "tv"]:
        if plus_tard:
            r("ma_liste_plus_tard", "série de Ma liste, saison à voir plus tard")
        else:
            r("ma_liste", "dans Ma liste")
    if genre == "film":
        if tmdb in C.en_cours_film:
            r("en_cours", "film commencé, pas fini")
        if tmdb in C.saga:
            r("saga_volet_suivant", "volet suivant de la saga « %s »" % C.saga[tmdb] if C.saga[tmdb] else "volet suivant d'une saga commencée")
        n = C.tombes_film.get(radarr_id, 0)
        vu = C.film_vu.get(tmdb)
        tout_vu = vu is not None
    else:
        se = C.en_cours_serie.get(tmdb)
        if se and se[0] == saison:
            r("en_cours", "épisode en cours (S%d É%d)" % se)
        se = C.prochain.get(tmdb)
        if se and se[0] == saison:
            r("prochain_episode", "prochain épisode à voir (S%d É%d)" % se)
        n = C.tombes_saison.get((sonarr_id, saison), 0)
        dates = [C.ep_vu.get((tmdb, saison, e)) for e in episodes]
        tout_vu = bool(dates) and all(d is not None for d in dates)
        vu = max(dates) if tout_vu else None
    if n:
        r("lien_deja_tombe", "lien déjà tombé %s" % ("une fois" if n == 1 else "%d fois" % n),
          P["lien_deja_tombe"] + P["lien_tombe_supplement"] * (min(n, 3) - 1))
    if tout_vu:
        j = C.jours(vu)
        if j is not None and j >= ancien_j:
            r("deja_vu_ancien", "déjà vu %s" % depuis_txt(j))
        else:
            r("deja_vu", "déjà vu %s" % depuis_txt(j))
    if genre == "film" and C.doubles.get(tmdb):
        d = C.doubles[tmdb][0]
        r("double_version", "une autre version (%s) est déjà gardée sur le disque" % (d.get("version") or "double"))
    R.append({"critere": "taille", "points": round(max(P["taille_max"], P["taille_par_go"] * taille_go), 1), "texte": go_txt(taille_go)})
    return round(sum(x["points"] for x in R), 1), R


def _phrase(R):
    return ", ".join(x["texte"] for x in R)


def demande_page(genre, action, tmdb=None, tvdb=None, saison=None, episode=None):
    """Corps que la page enverrait à POST /w/garder-local (garder_disque.py), déposé ensuite tel quel dans la file de rapatrier.py."""
    d = {"type": "movie" if genre == "film" else "tv", "action": action, "origine": "8480"}
    if genre == "film":
        d["tmdb"] = tmdb
    else:
        d["tvdb" if tvdb else "tmdb"] = tvdb or tmdb
        if saison is not None:
            d["saison"] = saison
        if episode is not None:
            d["episode"] = episode
    return d


def candidats(S, C, cfg, registre, en_file=None):
    """Films et saisons dont le fichier courant est un lien AllDebrid vivant. -> (candidats, compteurs, fichiers Radarr/Sonarr courants)."""
    P, out, en_file = cfg["poids"], [], en_file or set()
    n = {"liens": 0, "liens_go": 0.0, "liens_morts": 0, "deja_demandes": 0, "deja_en_file": 0, "vrais_fichiers_hors_registre": 0,
         "vrais_fichiers_hors_registre_go": 0.0}
    chemins_registre = {e.get(k) for e in (registre or {}).values() for k in ("chemin", "lien_origine") if e.get(k)}
    courants = {"film": {}, "serie": {}}        # ce que Radarr / Sonarr désignent aujourd'hui : {radarr_id: (id fichier, chemin hôte)}, {sonarr_id: {id fichier: chemin hôte}}

    def lien_vivant(h, taille):
        cible = S.cible_lien(h)
        if cible is None:
            if h not in chemins_registre and S.taille_fichier(h) is not None:
                n["vrais_fichiers_hors_registre"] += 1
                n["vrais_fichiers_hors_registre_go"] += taille / GO
            return False
        if not cible.startswith(DEBRID_CONT):
            return False
        if h in chemins_registre:
            n["deja_demandes"] += 1
            return False
        ok, _ = S.debrid(cible)
        if not ok:
            n["liens_morts"] += 1
            return False
        n["liens"] += 1
        n["liens_go"] += taille / GO
        return True

    for m in S.films() or []:
        f = m.get("movieFile") or {}
        h = hote(f.get("path"))
        if not h:
            continue
        courants["film"][m.get("id")] = (f.get("id"), h)
        taille = f.get("size") or 0
        if not lien_vivant(h, taille):
            continue
        tmdb, tg = _ent(m.get("tmdbId")), taille / GO
        cle = "film:%d" % m["id"]
        if cle in en_file:
            n["deja_en_file"] += 1
            continue
        score, R = _score(C, P, "film", m.get("id"), None, tmdb, None, [], tg, cfg["rendre_vu_depuis_jours"])
        out.append({"cle": cle, "type": "film", "titre": "%s (%s)" % (m.get("title"), m.get("year")), "tmdb": tmdb, "taille_go": round(tg, 1),
                    "fichiers": 1, "disque": "pool", "score": score, "pourquoi": _phrase(R), "raisons": R,
                    "commande": "%s --ajouter %s --appliquer" % (RAPATRIER, cle),
                    "demande": demande_page("film", "garder", tmdb=tmdb), "copier_box": None})
    for s in S.series() or []:
        fichiers = S.fichiers_serie(s["id"]) or []
        courants["serie"][s["id"]] = {f.get("id"): hote(f.get("path")) for f in fichiers}
        saisons = {}
        for f in fichiers:
            h = hote(f.get("path"))
            sn = _ent(f.get("seasonNumber"))
            if not h or not sn or not lien_vivant(h, f.get("size") or 0):
                continue
            x = saisons.setdefault(sn, {"octets": 0, "episodes": [], "n": 0, "disque": S.disque(h)})
            x["octets"] += f.get("size") or 0
            x["n"] += 1
            x["episodes"] += [int(e) for sa, e in RX_SE.findall(os.path.basename(h)) if int(sa) == sn]
        tmdb = _ent(s.get("tmdbId"))
        # saison à voir : celle de l'épisode en cours ou du prochain, sinon la première saison en lien pas entièrement vue
        se = C.en_cours_serie.get(tmdb) or C.prochain.get(tmdb)
        a_voir = se[0] if se else next((sn for sn, x in sorted(saisons.items())
                                        if not x["episodes"] or not all((tmdb, sn, e) in C.ep_vu for e in x["episodes"])), None)
        for sn, x in sorted(saisons.items()):
            tg = x["octets"] / GO
            cle = "serie:%d:%d" % (s["id"], sn)
            if cle in en_file or "serie:%d" % s["id"] in en_file:
                n["deja_en_file"] += 1
                continue
            score, R = _score(C, P, "saison", None, s["id"], tmdb, sn, x["episodes"], tg, cfg["rendre_vu_depuis_jours"],
                              plus_tard=a_voir is not None and sn > a_voir + 1)
            out.append({"cle": cle, "type": "saison", "titre": "%s, saison %d" % (s.get("title"), sn), "tmdb": tmdb, "tvdb": _ent(s.get("tvdbId")),
                        "saison": sn, "taille_go": round(tg, 1), "fichiers": x["n"], "disque": x["disque"], "score": score,
                        "pourquoi": _phrase(R), "raisons": R,
                        "commande": "%s --ajouter serie:%d %d --appliquer" % (RAPATRIER, s["id"], sn),
                        "demande": demande_page("saison", "garder", tmdb=tmdb, tvdb=_ent(s.get("tvdbId")), saison=sn), "copier_box": None})
    return out, n, courants


def planchers(cfg, seuils):
    """Place libre à laisser après les copies, par disque : celle de la configuration, JAMAIS sous l'arrêt essentiel de l'échelle commune."""
    p = cfg["plancher_libre_go"]
    return {"pool": max(float(p["pool"]), float(seuils["pool"]["arret_essentiel_go"])),
            "trident": max(float(p["trident"]), float(seuils["trident"]["arret_go"]))}


def libres_prudents(S, cfg, t):
    """Place libre retenue par disque = le plus bas entre statvfs maintenant et la projection d'espace.py sur projection_jours (modèle
    prudent : ce qui arrive dans le mois compte déjà). -> ({disque: Go | None}, {disque: phrase})."""
    maintenant = {d: S.libre_go(d) for d in ("pool", "trident")}
    note = {d: "place libre mesurée maintenant" for d in maintenant}
    n = int(cfg.get("projection_jours") or 0)
    if n <= 0:
        return maintenant, note
    maj, pts = S.projection()
    if not maj or not pts or t - maj > float(cfg.get("projection_age_max_h") or 48) * 3600:
        return maintenant, {d: "place libre mesurée maintenant (projection d'espace absente ou trop vieille)" for d in maintenant}
    out = dict(maintenant)
    for d, champ in (("pool", "wd_libre_go"), ("trident", "trident_libre_go")):
        vals = [p[champ] for p in pts if isinstance(p, dict) and isinstance(p.get(champ), (int, float)) and 0 <= (_ent(p.get("jour")) or 0) <= n]
        if out[d] is not None and vals and min(vals) < out[d]:
            note[d] = "le plus bas prévu dans les %d jours (%s), plus bas que maintenant (%s)" % (n, go_txt(min(vals)), go_txt(out[d]))
            out[d] = float(min(vals))
        elif out[d] is not None:
            note[d] = "place libre mesurée maintenant (la projection sur %d jours ne descend pas plus bas)" % n
    return out, note


def retenir(cands, cfg, libres, planch):
    """Par score décroissant, sous le budget et au-dessus des planchers. -> (retenus, non retenus avec motif, Go utilisés, Go par disque)."""
    retenus, ecartes, utilise, par_disque = [], [], 0.0, {"pool": 0.0, "trident": 0.0}
    positifs = ("ma_liste", "ma_liste_plus_tard", "en_cours", "prochain_episode", "saga_volet_suivant", "lien_deja_tombe")
    for c in sorted(cands, key=lambda c: (-c["score"], c["taille_go"], c["cle"])):
        if c["score"] < cfg["score_min"] or not any(r["critere"] in positifs for r in c["raisons"]):
            continue                                   # pas une proposition : aucun motif de garder
        d, motif = c["disque"], None
        libre = libres.get(d)
        if c["taille_go"] > cfg["titre_max_go"]:
            motif = "trop gros pour une proposition (%s, limite %s)" % (go_txt(c["taille_go"]), go_txt(cfg["titre_max_go"]))
        elif libre is None:
            motif = "place libre illisible sur le disque : non vérifiable"
        elif libre - par_disque[d] - c["taille_go"] < planch[d]:
            motif = "seuil d'arrêt : il ne resterait que %s libres sur %s (plancher %s)" % (
                go_txt(max(0, libre - par_disque[d] - c["taille_go"])), "le grand disque" if d == "trident" else "le disque principal", go_txt(planch[d]))
        elif utilise + c["taille_go"] > cfg["budget_go"]:
            motif = "budget atteint (%s déjà proposés sur %s)" % (go_txt(utilise), go_txt(cfg["budget_go"]))
        elif len(retenus) >= cfg["nombre_max"]:
            motif = "nombre de propositions atteint (%d)" % cfg["nombre_max"]
        if motif:
            ecartes.append(dict(c, motif=motif, commande=None, demande=None))
            continue
        utilise += c["taille_go"]
        par_disque[d] += c["taille_go"]
        retenus.append(c)
    return retenus, ecartes, round(utilise, 1), par_disque


# --------------------------------------------------------------------------------------------------------------- place à rendre
CHAMPS_COPIE = ("cible_origine", "taille", "sha256", "chemin", "source", "fichier_id")


def rendre(S, C, cfg, registre, courants):
    """Copies du registre de rapatrier.py qui pourraient redevenir un lien. -> (à rendre, non rendus avec la raison)."""
    oui, non = [], []
    if registre is None:
        return [], [{"cle": None, "titre": None, "taille_go": None, "raison": "registre de rapatrier.py illisible : rien n'est vérifiable, rien n'est proposé"}]
    for cle, e in sorted(registre.items()):
        genre = "film" if e.get("type") == "film" else "episode"
        ids = e.get("ids") or {}
        base = {"cle": cle, "type": genre, "titre": e.get("titre"), "taille_go": go(e.get("taille"))}

        def refus(raison):
            non.append(dict(base, raison=raison))

        m = re.match(r"^(film|episode):(\d+)$", str(cle))
        if e.get("etat") != "sur_le_disque" or not m:
            refus("pas une copie terminée (état « %s »)" % e.get("etat"))
            continue
        ch = e.get("chemin")
        if any(not e.get(k) for k in CHAMPS_COPIE) or not isinstance(e.get("taille"), int) or not isinstance(ch, str):
            refus("copie que l'outil de copie n'a pas faite lui-même (entrée du registre incomplète)")
            continue
        if str(e.get("cas") or "") != "pool" or (ch + "/").startswith(TRIDENT + "/") or not (ch + "/").startswith(POOL + "/") \
                or str(e.get("branche") or "").rstrip("/") == TRIDENT or S.disque(ch) == "trident":
            refus("fichier du Trident : jamais rendu")
            continue
        if ch in C.fichiers_doubles:
            refus("version gardée exprès en double : jamais rendue")
            continue
        tmdb = _ent(ids.get("tmdb_id"))
        fav = C.favori(genre, tmdb)
        if fav:
            refus("gardé : %s" % fav)
            continue
        vu = C.film_vu.get(tmdb) if genre == "film" else C.ep_vu.get((tmdb, _ent(ids.get("saison")), _ent(ids.get("episode"))))
        if vu is None:
            refus("gardé : pas encore vu")
            continue
        j = C.jours(vu)
        if j is None:
            refus("gardé : vu, mais à une date inconnue")
            continue
        if j < cfg["rendre_vu_depuis_jours"]:
            refus("gardé : vu %s (rendu proposé après %d jours)" % (depuis_txt(j), cfg["rendre_vu_depuis_jours"]))
            continue
        # garde-fous : la copie est-elle bien celle de l'outil, et n'est-elle pas la seule ?
        if S.cible_lien(ch) is not None:
            refus("déjà un lien : rien à rendre")
            continue
        if S.taille_fichier(ch) != e["taille"]:
            refus("le fichier en place n'est pas la copie du registre (absent ou taille différente) : non vérifiable")
            continue
        if genre == "film":
            courant = (courants["film"].get(_ent(m.group(2))) or (None, None))
            connu = courant[0] == e["fichier_id"] and courant[1] == ch
        else:
            connu = (courants["serie"].get(_ent(ids.get("sonarr_serie_id"))) or {}).get(e["fichier_id"]) == ch
        if not connu:
            refus("Radarr ou Sonarr ne désigne plus cette copie (autre version, titre retiré ou service muet) : non vérifiable")
            continue
        ok, raison = S.debrid(e["cible_origine"], e["taille"], lire=True)
        if not ok:
            refus("%s : ce serait la seule copie connue" % raison if ok is False else raison)
            continue
        dem = demande_page("film", "retour", tmdb=tmdb) if genre == "film" else \
            demande_page("saison", "retour", tmdb=tmdb, tvdb=_ent(ids.get("tvdb_id")), saison=_ent(ids.get("saison")), episode=_ent(ids.get("episode")))
        oui.append(dict(base, tmdb=tmdb, vu_le=time.strftime("%Y-%m-%d", time.localtime(vu)), copie_du=str(e.get("date") or "")[:10],
                        pourquoi="vu %s, ni dans Ma liste ni en cours, lien AllDebrid d'origine vérifié (présent, même taille, lisible), %s"
                                 % (depuis_txt(j), go_txt(base["taille_go"])),
                        commande="%s --retour %s --appliquer" % (RAPATRIER, cle), demande=dem))
    oui.sort(key=lambda x: (-x["taille_go"], x["cle"]))
    return oui, non


# --------------------------------------------------------------------------------------------------------------- ensemble
def calculer(S=None, cfg=None, maintenant=None):
    S, cfg = S or Sources(), cfg or config()
    t = maintenant or time.time()
    C = Contexte(S, t)
    seuils = S.seuils()
    registre = S.registre()
    en_file = S.en_file()
    cands, n, courants = candidats(S, C, cfg, registre, en_file)
    if en_file is None:                       # file de rapatrier.py illisible : on ne sait pas ce qui est déjà demandé, rien n'est proposé
        cands = []
    libres, libres_note = libres_prudents(S, cfg, t)
    planch = planchers(cfg, seuils)
    retenus, ecartes, utilise, par_disque = retenir(cands, cfg, libres, planch)
    a_rendre, non_rendus = rendre(S, C, cfg, registre, courants)
    place = {d: {"libre_go": None if libres[d] is None else round(libres[d], 1), "libre_selon": libres_note[d], "plancher_go": planch[d],
                 "propose_go": round(par_disque[d], 1),
                 "apres_go": None if libres[d] is None else round(libres[d] - par_disque[d], 1)} for d in ("pool", "trident")}
    place["pool"]["arret_essentiel_go"] = seuils["pool"]["arret_essentiel_go"]
    place["trident"]["arret_go"] = seuils["trident"]["arret_go"]
    return {
        "version": 1, "genere": datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S"), "maj": int(t),
        "regle": "Propositions seulement : rien n'est copié ni rendu sans une demande explicite, titre par titre. Seule la version déjà prise "
                 "est proposée, à l'octet : jamais une autre version, jamais une recherche, jamais une version allégée ou réencodée.",
        "forme": "a_garder[{cle film:ID|serie:ID:saison, type film|saison, titre, tmdb, tvdb?, saison?, taille_go, fichiers, disque pool|trident, "
                 "score, pourquoi, raisons[{critere, points, texte}], commande, demande{type, tmdb|tvdb, saison?, action, origine}, copier_box null}] ; "
                 "non_retenus[idem + motif ; commande et demande null] ; a_rendre[{cle film:ID|episode:ID, type, titre, tmdb, taille_go, vu_le, "
                 "copie_du, pourquoi, commande, demande}] ; non_rendus[{cle, type, titre, taille_go, raison}]",
        "reglages": cfg, "place": place,
        "budget": {"budget_go": cfg["budget_go"], "propose_go": utilise, "reste_go": round(cfg["budget_go"] - utilise, 1)},
        "totaux": {"liens_alldebrid": n["liens"], "liens_alldebrid_go": round(n["liens_go"], 1), "liens_morts_ecartes": n["liens_morts"],
                   "deja_demandes": n["deja_demandes"], "deja_en_file": n["deja_en_file"], "file_rapatrier_lisible": en_file is not None,
                   "vrais_fichiers_hors_registre": n["vrais_fichiers_hors_registre"],
                   "vrais_fichiers_hors_registre_go": round(n["vrais_fichiers_hors_registre_go"], 1),
                   "hors_registre": "jamais proposés à rendre : l'outil de copie ne les a pas faits, aucun lien d'origine connu",
                   "a_garder": len(retenus), "a_garder_go": utilise, "non_retenus": len(ecartes),
                   "non_retenus_go": round(sum(x["taille_go"] for x in ecartes), 1),
                   "copies_au_registre": len(registre or {}), "a_rendre": len(a_rendre), "a_rendre_go": round(sum(x["taille_go"] for x in a_rendre), 1),
                   "non_rendus": len(non_rendus)},
        "a_garder": retenus, "non_retenus": ecartes[:100], "a_rendre": a_rendre, "non_rendus": non_rendus,
        "actions_soeurs": {"copier_box": {"etat": "prévue, pas encore livrée", "champ": "copier_box (null tant que l'action n'existe pas)"}},
    }


def ecrire(d):
    """Seule écriture de l'outil : propositions.json, 0640, groupe du dossier (0750 root:media), atomique, sans jamais suivre un lien."""
    if not os.path.isdir(SORTIE):
        os.makedirs(SORTIE, mode=0o750)
        os.chmod(SORTIE, 0o750)
        try:
            os.chown(SORTIE, -1, grp.getgrnam(E("GARDER_GROUPE", "media")).gr_gid)
        except (KeyError, OSError):
            pass
    tmp = PROPOSITIONS + ".tmp"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    groupe = os.stat(SORTIE).st_gid
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        if os.fstat(f.fileno()).st_gid != groupe:
            try:
                os.fchown(f.fileno(), -1, groupe)
            except OSError:
                pass
        os.fchmod(f.fileno(), 0o640)
        f.write(json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    os.replace(tmp, PROPOSITIONS)


def resume(d):
    T, P = d["totaux"], d["place"]
    L = ["Liens AllDebrid vivants : %d fichier(s), %s. Copies au registre : %d. Vrais fichiers hors registre : %d (jamais rendus)."
         % (T["liens_alldebrid"], go_txt(T["liens_alldebrid_go"]), T["copies_au_registre"], T["vrais_fichiers_hors_registre"])]
    for nom, cle in (("Disque principal", "pool"), ("Grand disque", "trident")):
        p = P[cle]
        L.append("%s : %s libres, plancher %s, proposé %s." % (nom, "?" if p["libre_go"] is None else go_txt(p["libre_go"]),
                                                                go_txt(p["plancher_go"]), go_txt(p["propose_go"])))
    L.append("À garder : %d titre(s), %s (budget %s). Non retenus : %d, %s." % (T["a_garder"], go_txt(T["a_garder_go"]), go_txt(d["budget"]["budget_go"]),
                                                                              T["non_retenus"], go_txt(T["non_retenus_go"])))
    for x in d["a_garder"][:15]:
        L.append("  %5.1f  %s : %s\n         %s" % (x["score"], x["titre"], x["pourquoi"], x["commande"]))
    L.append("Place à rendre : %d copie(s), %s. Non rendues : %d." % (T["a_rendre"], go_txt(T["a_rendre_go"]), T["non_rendus"]))
    for x in d["a_rendre"][:15]:
        L.append("  %s : %s\n         %s" % (x["titre"], x["pourquoi"], x["commande"]))
    motifs = {}
    for x in d["non_rendus"]:
        k = re.sub(r"\(.*?\)|il y a .*", "", x["raison"]).strip(" :")
        motifs[k] = motifs.get(k, 0) + 1
    for k, v in sorted(motifs.items(), key=lambda kv: -kv[1]):
        L.append("  non rendues, %d : %s" % (v, k))
    return "\n".join(L)


def main(a):
    connus = {"--simuler", "--appliquer", "--json"}
    if any(x not in connus for x in a) or ("--simuler" in a and "--appliquer" in a):
        print("usage : garder-propositions.py [--simuler] [--json] | --appliquer", file=sys.stderr)
        return 2
    try:
        d = calculer()
    except Exception as e:                                    # Radarr / Sonarr injoignable… : rien n'est écrit, l'ancien fichier reste
        print("calcul impossible (%s) : rien n'est écrit" % type(e).__name__, file=sys.stderr)
        return 1
    if "--appliquer" in a:
        ecrire(d)
        print(resume(d))
        print("Écrit : %s" % PROPOSITIONS)
    elif "--json" in a:
        print(json.dumps(d, ensure_ascii=False, indent=1))
    else:
        print(resume(d))
        print("Simulation : rien n'est écrit (--appliquer écrit seulement %s)." % PROPOSITIONS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
