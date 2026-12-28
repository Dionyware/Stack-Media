#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""episodes_fr.py : titres d'épisode en français, durée, résumé et image des séries possédées (vague 3, lot 7, partie données, 26/12/2026).

Relevé de NUIT, avec un cache local et un budget d'appels, lu ensuite sans réseau par fiches.py (fiches/serie-<tmdb>.json).
Métadonnées seulement : aucun lien avec les versions (ni recherche, ni indexeur, ni débrideur, ni réglage de Radarr ou Sonarr).

Sources, par ordre :
  1. TMDb, langue fr-FR, UN appel par saison (/tv/<id>/season/<n>) : titre, résumé, durée, image (still w300).
     Seulement si une clé TMDb personnelle existe dans secrets/tmdb.env (TMDB_API_KEY, clé v3) ; elle n'est jamais affichée.
  2. Sans clé (cas du 26/12/2026) : TMDb lu par Ombi (même voie que le moteur « Pour toi », aucune clé personnelle), UN appel par série
     (/api/v2/Search/tv/moviedb/<id>) : titres français seulement ; durée et image de l'épisode lues chez Sonarr (127.0.0.1, lecture),
     image = capture d'épisode de TheTVDB que Sonarr référence. Pas de résumé français par cette voie : resume_fr reste absent.
Correspondance des numéros : Sonarr suit TheTVDB, TMDb a parfois une autre numérotation ; (saison, épisode) n'est retenu que si la date
de diffusion concorde à 2 jours près, sinon l'épisode est cherché par sa date (unique, ou même rang dans la journée) ; sinon rien.
Un titre « Épisode 12 » ou vide n'est pas retenu (le titre anglais reste en repli côté page).

Budget et cache (fichier /var/lib/media-fonctions/episodes-fr.json) :
  - une série est relue au plus tous les 7 jours si elle est en cours ou s'il manque un titre français à un épisode présent, tous les 30 jours
    sinon, et la nuit suivante si ses fichiers ont changé ; une série en échec est réessayée le lendemain ;
  - au plus EPISODES_FR_SERIES séries (40) et EPISODES_FR_APPELS appels TMDb (120) par passage, EPISODES_FR_IMAGES images (600) par passage,
    pause de 0,25 s entre deux appels distants, 8 minutes au plus par passage ;
  - images : épisodes PRÉSENTS seulement, 300 px de large en WebP (q 70), sous data/fonctions/images/serie-<tmdb>-ep-<s>-<e>.webp,
    plafond EPISODES_FR_PLAFOND_MO (400 Mo) pour l'ensemble ; une image en échec est réessayée le lendemain ;
  - le réseau n'est utilisé que la nuit (00:00-07:00), sauf --forcer : les autres passages de la minuterie ne font rien.
Titres français des films des sagas (finitions du 26/12, « The Marvels », « Thor: Love and Thunder ») : pour un volet de saga dont aucun
titre français n'est déjà gardé (cache de la page dispo.db, ou ce relevé), UN appel Ombi (/api/v2/Search/movie/<id>, base de films en
français, même voie que la page) ; au plus EPISODES_FR_FILMS (30) films par passage, dans le même budget d'appels et de durée ; un échec
est réessayé le lendemain, un titre gardé est relu après 60 jours. Cache : /var/lib/media-fonctions/titres-films-fr.json, lu par sagas.py.

usage : episodes_fr.py --simuler [--series 1396,1399] [--forcer]   dit ce qui serait relu, n'écrit rien, n'appelle que Sonarr (local)
        episodes_fr.py --appliquer [--series …] [--forcer]           relève, écrit le cache et les images
        episodes_fr.py --retour                                      met le cache et les images d'épisode de côté (sauvegardes), rien d'autre
Variables d'essai : FONCTIONS_ETAT, FONCTIONS_SORTIE, EPISODES_FR_SOURCE (fichier JSON qui remplace tout le réseau), EPISODES_FR_*.
"""
import datetime, io, json, os, re, shutil, sys, time, urllib.error, urllib.parse, urllib.request

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import fonctions_commun as F  # noqa: E402

CACHE = os.path.join(F.ETAT, "episodes-fr.json")
DOSSIER = os.path.join(F.SORTIE, "images")
SONARR, OMBI, TMDB = "http://127.0.0.1:8989/api/v3/", "http://127.0.0.1:3579", "https://api.themoviedb.org/3/"
TMDB_STILL = "https://image.tmdb.org/t/p/w300"
MAX_SERIES = int(os.environ.get("EPISODES_FR_SERIES", "40"))
MAX_APPELS = int(os.environ.get("EPISODES_FR_APPELS", "120"))
MAX_IMAGES = int(os.environ.get("EPISODES_FR_IMAGES", "600"))
MAX_FILMS = int(os.environ.get("EPISODES_FR_FILMS", "30"))
TITRES_FR = os.path.join(F.ETAT, "titres-films-fr.json")
TTL_FILM = 60 * 86400
PLAFOND = int(float(os.environ.get("EPISODES_FR_PLAFOND_MO", "400")) * 1e6)
DUREE_MAX = int(os.environ.get("EPISODES_FR_DUREE_S", "480"))
PAUSE = float(os.environ.get("EPISODES_FR_PAUSE", "0.25"))
LARGEUR, QUALITE = 300, 70
TTL_EN_COURS, TTL_FINIE, TTL_ECHEC = 7 * 86400, 30 * 86400, 20 * 3600
RESUME_MAX = 240
SAUVEGARDES = os.environ.get("FONCTIONS_SAUVEGARDES", "/var/lib/autre-service/sauvegardes/fonctions-20261225")
GENERIQUE = re.compile(r"^\s*(épisode|episode|ep\.?|folge|capitulo|capítulo)\s*\d+\s*$", re.I)
NOM = "serie-%d-ep-%d-%d.webp"


def nom_image(tmdb, s, e):
    return NOM % (int(tmdb), int(s), int(e))


def secret(cle, fichier):
    import lib_commun as lc
    return lc.env(cle, fichiers=(fichier,))


def http_json(url, entetes=None, corps=None, delai=30):
    h = dict(entetes or {}, Accept="application/json")
    if corps is not None:
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=None if corps is None else json.dumps(corps).encode(), headers=h)
    with urllib.request.urlopen(r, timeout=delai) as f:
        return json.load(f)


def resume_court(t):
    t = " ".join(str(t or "").split())
    if len(t) <= RESUME_MAX:
        return t or None
    return t[:RESUME_MAX].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def titre_ok(t):
    t = " ".join(str(t or "").split())
    return t if t and not GENERIQUE.match(t) and t.upper() != "TBA" else None


# ------------------------------------------------------------------------------------------------ sources
class Sources:
    """Accès réseau (ou faux réseau d'essai : EPISODES_FR_SOURCE). Compte les appels distants."""

    def __init__(self):
        self.appels = 0
        self.faux = F.lire_json(os.environ["EPISODES_FR_SOURCE"], {}) if os.environ.get("EPISODES_FR_SOURCE") else None
        self._ombi = None
        self.tmdb_cle = (self.faux or {}).get("tmdb_cle", "") if self.faux is not None else secret("TMDB_API_KEY", "tmdb.env")

    def sonarr_series(self):
        if self.faux is not None:
            return self.faux.get("sonarr_series") or []
        return http_json(SONARR + "series", {"X-Api-Key": secret("SONARR_API_KEY", "apps.env")}, delai=60)

    def sonarr_episodes(self, sid):
        if self.faux is not None:
            return (self.faux.get("sonarr_episodes") or {}).get(str(sid)) or []
        return http_json(SONARR + "episode?seriesId=%d&includeImages=true" % int(sid), {"X-Api-Key": secret("SONARR_API_KEY", "apps.env")}, delai=60)

    def ombi_serie(self, tmdb):
        """{(s, e): {titre, date}} des titres français de TMDb, lus par Ombi."""
        self.appels += 1
        if self.faux is not None:
            d = (self.faux.get("ombi") or {}).get(str(tmdb))
            if d is None:
                raise OSError("Ombi muet (essai)")
        else:
            if not self._ombi:
                r = http_json(OMBI + "/api/v1/token", corps={"username": secret("MEDIA_WEB_USER", "apps.env"),
                                                             "password": secret("MEDIA_WEB_PASSWORD", "apps.env"), "rememberMe": False})
                self._ombi = r.get("access_token")
            d = http_json(OMBI + "/api/v2/Search/tv/moviedb/%d" % int(tmdb), {"Authorization": "Bearer " + (self._ombi or "")}, delai=60)
        out = {}
        for sa in d.get("seasonRequests") or []:
            for e in sa.get("episodes") or []:
                if sa.get("seasonNumber") is not None and e.get("episodeNumber") is not None:
                    out[(int(sa["seasonNumber"]), int(e["episodeNumber"]))] = {"titre": e.get("title"), "date": (e.get("airDate") or "")[:10]}
        return out

    def ombi_film(self, tmdb):
        """Titre français d'un film (base de films lue par Ombi, en français), ou None."""
        self.appels += 1
        if self.faux is not None:
            d = (self.faux.get("ombi_films") or {}).get(str(tmdb))
            if d is None:
                raise OSError("Ombi muet (essai)")
        else:
            if not self._ombi:
                r = http_json(OMBI + "/api/v1/token", corps={"username": secret("MEDIA_WEB_USER", "apps.env"),
                                                             "password": secret("MEDIA_WEB_PASSWORD", "apps.env"), "rememberMe": False})
                self._ombi = r.get("access_token")
            d = http_json(OMBI + "/api/v2/Search/movie/%d" % int(tmdb), {"Authorization": "Bearer " + (self._ombi or "")}, delai=60)
        t = " ".join(str((d or {}).get("title") or "").split())
        return t[:200] or None

    def tmdb_saison(self, tmdb, s):
        """{(s, e): {titre, date, resume, duree, still}} d'une saison TMDb en fr-FR."""
        self.appels += 1
        if self.faux is not None:
            d = (self.faux.get("tmdb") or {}).get("%d/%d" % (tmdb, s))
            if d is None:
                raise OSError("TMDb muet (essai)")
        else:
            q = urllib.parse.urlencode({"api_key": self.tmdb_cle, "language": "fr-FR"})
            try:
                d = http_json(TMDB + "tv/%d/season/%d?%s" % (int(tmdb), int(s), q))
            except urllib.error.HTTPError as ex:           # message sans l'adresse (qui porte la clé)
                raise OSError("TMDb HTTP %d" % ex.code) from None
            except urllib.error.URLError as ex:
                raise OSError("TMDb injoignable (%s)" % type(ex.reason).__name__) from None
        return {(int(s), int(e["episode_number"])): {"titre": e.get("name"), "date": (e.get("air_date") or "")[:10], "resume": e.get("overview"),
                                                       "duree": e.get("runtime"), "still": (TMDB_STILL + e["still_path"]) if e.get("still_path") else None}
                for e in d.get("episodes") or [] if e.get("episode_number") is not None}

    def image(self, url):
        if self.faux is not None:
            b = (self.faux.get("images") or {}).get(url)
            if b is None:
                raise OSError("image absente (essai)")
            import base64
            return base64.b64decode(b)
        if not re.match(r"^https://(artworks\.thetvdb\.com|image\.tmdb\.org)/", url or ""):
            raise OSError("adresse d'image non admise")
        r = urllib.request.Request(url, headers={"User-Agent": "media-stack/episodes-fr"})
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.read(5_000_000)


def meme_numerotation(sonarr_eps, distants):
    """fiches-completes-20261228 (même règle que kodi-biblio-file.py) : vrai si les deux bases ont EXACTEMENT les mêmes (saison, épisode) hors
    saison 0, si au moins la moitié des dates concordent à un jour près et si aucune des autres n'est celle d'un autre épisode. Le numéro suffit alors : Les Mystérieuses Cités d'Or, 117 numéros
    communs, 39 dates de la première diffusion au Japon (1982) contre la France (1983)."""
    a = {k: v.get("date") for k, v in distants.items() if k[0] > 0}
    b = {(e["seasonNumber"], e["episodeNumber"]): (e.get("airDate") or "")[:10] for e in sonarr_eps
         if (e.get("seasonNumber") or 0) > 0 and e.get("episodeNumber") is not None}
    if not a or set(a) != set(b):
        return False
    pareil = {k for k, d in a.items() if F.jour(d) and F.jour(b[k]) and abs((F.jour(d) - F.jour(b[k])).days) <= 1}
    dates = set(b.values()) - {""}
    if any(d in dates for k, d in a.items() if k not in pareil):       # la date est celle d'un AUTRE épisode : ordre différent, le numéro ne suffit pas
        return False
    return 2 * len(pareil) >= len(a)


def apparier(sonarr_eps, distants):
    """{(s, e) Sonarr: entrée distante} : même numéro si la date concorde (2 jours), sinon par la date (unique ou même rang du jour)."""
    par_date = {}
    for k, v in sorted(distants.items()):
        if v.get("date"):
            par_date.setdefault(v["date"], []).append(k)
    son_date = {}
    for e in sorted(sonarr_eps, key=lambda x: (x.get("seasonNumber") or 0, x.get("episodeNumber") or 0)):
        if e.get("airDate"):
            son_date.setdefault(e["airDate"][:10], []).append((e["seasonNumber"], e["episodeNumber"]))
    out, memes = {}, meme_numerotation(sonarr_eps, distants)
    for e in sonarr_eps:
        k = (e.get("seasonNumber"), e.get("episodeNumber"))
        if k[0] is None or k[1] is None:
            continue
        d = (e.get("airDate") or "")[:10]
        v = distants.get(k)
        if v and (memes and k[0] > 0 or not d or not v.get("date") or abs((F.jour(d) - F.jour(v["date"])).days) <= 2):
            out[k] = v
            continue
        if d and k[0] > 0:
            cands = par_date.get(d) or []
            if len(cands) == 1:
                out[k] = distants[cands[0]]
            elif cands and len(cands) == len(son_date.get(d) or []):
                out[k] = distants[cands[son_date[d].index(k)]]
    return out


# ------------------------------------------------------------------------------------------------ relevé
def series_possedees(src, filtre=None):
    out = []
    for s in src.sonarr_series():
        st = s.get("statistics") or {}
        if not s.get("tmdbId") or not (st.get("episodeFileCount") or 0):
            continue
        if filtre and int(s["tmdbId"]) not in filtre:
            continue
        out.append({"id": s["id"], "tmdb": int(s["tmdbId"]), "titre": s.get("title"), "fini": (s.get("status") or "") == "ended",
                    "fichiers": int(st.get("episodeFileCount") or 0)})
    return out


def a_relire(c, s, maint):
    if not c:
        return True
    if c.get("echec"):
        return maint - (c.get("essai") or 0) > TTL_ECHEC
    if "fichiers" in c and c["fichiers"] != s.get("fichiers"):       # fiches-completes-20261228 : épisodes arrivés depuis : image et état sans attendre
        return True
    trou = any(x.get("present") and not x.get("titre_fr") for x in (c.get("eps") or {}).values())      # titre français absent : redemandé chaque semaine
    return maint - (c.get("maj") or 0) > (TTL_FINIE if s["fini"] and not trou else TTL_EN_COURS)


def relire_serie(src, s):
    """-> entrée de cache {maj, source, titre, eps{"s-e": {titre_fr, resume_fr, duree_min, image_url, present}}}."""
    eps = src.sonarr_episodes(s["id"])
    distants, source = {}, "ombi+sonarr"
    if src.tmdb_cle:
        source = "tmdb"
        for n in sorted({e["seasonNumber"] for e in eps if e.get("seasonNumber") is not None}):
            if src.appels >= MAX_APPELS:
                raise OSError("budget d'appels TMDb atteint")
            distants.update(src.tmdb_saison(s["tmdb"], n))
            time.sleep(PAUSE)
    else:
        distants = src.ombi_serie(s["tmdb"])
        time.sleep(PAUSE)
    app = apparier(eps, distants)
    out = {}
    for e in eps:
        k = (e.get("seasonNumber"), e.get("episodeNumber"))
        if k[0] is None or k[1] is None:
            continue
        v = app.get(k) or {}
        shot = next((i.get("remoteUrl") or i.get("url") for i in e.get("images") or [] if i.get("coverType") == "screenshot"), None)
        duree = v.get("duree") or e.get("runtime") or None
        x = {"titre_fr": titre_ok(v.get("titre")), "resume_fr": resume_court(v.get("resume")) if source == "tmdb" else None,
             "duree_min": int(duree) if duree else None, "image_url": v.get("still") or shot, "present": bool(e.get("hasFile"))}
        out["%d-%d" % k] = {a: b for a, b in x.items() if b not in (None, "")}
    return {"maj": int(F.maintenant()), "source": source, "titre": s["titre"], "fichiers": s.get("fichiers"), "eps": out}


def faire_image(src, tmdb, k, x, ecrire):
    from PIL import Image
    s, e = (int(v) for v in k.split("-"))
    chemin = os.path.join(DOSSIER, nom_image(tmdb, s, e))
    if os.path.isfile(chemin) and x.get("image_de") == x.get("image_url"):
        return 0
    b = src.image(x["image_url"])
    im = Image.open(io.BytesIO(b))
    im.load()
    im = im.convert("RGB")
    if im.width > LARGEUR:
        im = im.resize((LARGEUR, max(1, round(im.height * LARGEUR / im.width))), Image.LANCZOS)
    if not ecrire:
        return 0
    os.makedirs(DOSSIER, exist_ok=True)
    tmp = "%s.tmp-%d" % (chemin, os.getpid())
    im.save(tmp, "WEBP", quality=QUALITE, method=6)
    os.chmod(tmp, 0o644)
    F._chown(tmp)
    os.replace(tmp, chemin)
    x["image_de"] = x["image_url"]
    return os.path.getsize(chemin)


def films_des_sagas():
    """tmdb des volets des sagas de la station (fonctions/sagas/<id>.json) ; [] si rien n'est lisible."""
    d, out = os.path.join(F.SORTIE, "sagas"), []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if n.endswith(".json") and n != "par-film.json":
            v = (F.lire_json(os.path.join(d, n), {}) or {}).get("volets")
            out += [int(k) for k in (v or {}) if str(k).isdigit()] if isinstance(v, dict) else []
    return sorted(set(out))


def titres_films(src, maint, t0, ecrire):
    """Titres français manquants des volets de saga, avec plafond. -> (relus, échecs, restants)."""
    import sagas as SG
    cache = F.lire_json(TITRES_FR, {}) or {}
    C = cache.setdefault("films", {})
    ids = films_des_sagas()
    connus = SG.titres_fr(ids, cache=os.devnull)                    # cache de la page seulement : le relevé ne relit pas ce qu'elle a déjà
    dus = [i for i in ids if i not in connus and (str(i) not in C or (C[str(i)].get("echec") and maint - (C[str(i)].get("essai") or 0) > TTL_ECHEC)
                                                  or (not C[str(i)].get("echec") and maint - (C[str(i)].get("maj") or 0) > TTL_FILM))]
    if not ecrire:
        print("titres de films des sagas : %d volets, %d sans titre français gardé, %d relus au plus par passage" % (len(ids), len(dus), MAX_FILMS))
        return 0, 0, len(dus)
    relus = echecs = 0
    for i in dus[:MAX_FILMS]:
        if time.time() - t0 > DUREE_MAX or src.appels >= MAX_APPELS:
            break
        try:
            t = src.ombi_film(i)
            C[str(i)] = {"titre": t, "maj": int(maint)} if t else {"echec": "sans titre", "essai": int(maint)}
            relus += 1
        except Exception as ex:
            C[str(i)] = dict(C.get(str(i)) or {}, echec=type(ex).__name__ if not isinstance(ex, OSError) else str(ex)[:80], essai=int(maint))
            echecs += 1
        time.sleep(PAUSE)
    cache.update(maj=int(maint), forme="films{tmdb: {titre, maj} | {echec, essai}}", dernier={"relus": relus, "echecs": echecs})
    os.makedirs(os.path.dirname(TITRES_FR), exist_ok=True)
    tmp = TITRES_FR + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, TITRES_FR)
    return relus, echecs, max(0, len(dus) - relus - echecs)


def octets_images():
    tot = 0
    for n in os.listdir(DOSSIER) if os.path.isdir(DOSSIER) else []:
        if "-ep-" in n and n.endswith(".webp"):
            tot += os.path.getsize(os.path.join(DOSSIER, n))
    return tot


def nuit(maint):
    return datetime.datetime.fromtimestamp(maint).hour < 7


def main(argv):
    mode = next((a for a in argv if a in ("--simuler", "--appliquer", "--retour")), None)
    if not mode:
        print(__doc__)
        return 2
    if mode == "--retour":
        dst = os.path.join(SAUVEGARDES, "episodes-fr-retour-%d" % int(time.time()))
        os.makedirs(dst, exist_ok=True)
        n = 0
        if os.path.isfile(CACHE):
            shutil.move(CACHE, dst)
        if os.path.isfile(TITRES_FR):
            shutil.move(TITRES_FR, dst)
        for f in os.listdir(DOSSIER) if os.path.isdir(DOSSIER) else []:
            if "-ep-" in f and f.endswith(".webp"):
                shutil.move(os.path.join(DOSSIER, f), dst)
                n += 1
        print("retour : cache et %d images d'épisode mis de côté dans %s (fiches.py n'ajoute plus rien au prochain calcul)" % (n, dst))
        return 0
    ecrire = mode == "--appliquer"
    maint, t0 = F.maintenant(), time.time()
    filtre = None
    if "--series" in argv:
        i = argv.index("--series")
        filtre = {int(x) for x in (argv[i + 1] if i + 1 < len(argv) else "").split(",") if x.strip().isdigit()}
    if not ("--forcer" in argv or nuit(maint)):
        print("episodes-fr : hors de la nuit (00:00-07:00), rien à faire (--forcer pour passer outre)")
        return 0
    cache = F.lire_json(CACHE, {}) or {}
    C = cache.setdefault("series", {})
    src = Sources()
    try:
        series = series_possedees(src, filtre)
    except Exception as ex:                                  # Sonarr absent : le cache reste tel quel
        print("episodes-fr : Sonarr illisible (%s), rien changé" % type(ex).__name__)
        return 0
    dues = [s for s in series if a_relire(C.get(str(s["tmdb"])), s, maint) or filtre]
    dues.sort(key=lambda s: (str(s["tmdb"]) in C, s["titre"] or ""))      # jamais relues d'abord
    print("episodes-fr : %d séries possédées, %d à relire (%d au plus par passage), source %s"
          % (len(series), len(dues), MAX_SERIES, "TMDb (clé personnelle)" if src.tmdb_cle else "Ombi (titres) + Sonarr (durée, image)"))
    if not ecrire:
        for s in dues[:MAX_SERIES]:
            print("  relirait : %s (tmdb %d)" % (s["titre"], s["tmdb"]))
        if not filtre:
            titres_films(src, maint, t0, False)
        return 0
    relues = echecs = 0
    for s in dues[:MAX_SERIES]:
        if time.time() - t0 > DUREE_MAX or src.appels >= MAX_APPELS:
            break
        try:
            ancien = (C.get(str(s["tmdb"])) or {}).get("eps") or {}
            nouv = relire_serie(src, s)
            for k, x in nouv["eps"].items():             # image déjà faite depuis la même adresse : pas refaite
                a = ancien.get(k) or {}
                if a.get("image_de") and a.get("image_de") == x.get("image_url"):
                    x["image_de"] = a["image_de"]
            C[str(s["tmdb"])] = nouv
            relues += 1
        except Exception as ex:
            ancien = C.get(str(s["tmdb"])) or {}
            C[str(s["tmdb"])] = dict(ancien, echec=type(ex).__name__ if not isinstance(ex, OSError) else str(ex)[:80], essai=int(maint))
            echecs += 1
        else:
            C[str(s["tmdb"])].pop("echec", None)
    # images des épisodes présents, budget et plafond
    gardees = {str(s["tmdb"]) for s in series} if not filtre else set(C)
    tot, faites, img_echecs = octets_images(), 0, 0
    for t in sorted(C):
        if t not in gardees:
            continue
        for k, x in sorted(C[t].get("eps", {}).items(), key=lambda kv: tuple(int(v) for v in kv[0].split("-"))):
            if not x.get("present") or not x.get("image_url"):
                continue
            if x.get("image_echec") and maint - x["image_echec"] < TTL_ECHEC:
                continue
            if faites >= MAX_IMAGES or tot >= PLAFOND or time.time() - t0 > DUREE_MAX:
                break
            try:
                n = faire_image(src, int(t), k, x, True)
                if n:
                    faites += 1
                    tot += n
                    x.pop("image_echec", None)
                    time.sleep(PAUSE / 2)
            except Exception:
                x["image_echec"] = int(maint)
                img_echecs += 1
    # images d'épisodes dont la série n'est plus possédée : fichiers dérivés retirés (jamais une source)
    if not filtre and os.path.isdir(DOSSIER):
        connues = {str(s["tmdb"]) for s in series}
        for n in os.listdir(DOSSIER):
            m = re.fullmatch(r"serie-(\d+)-ep-\d+-\d+\.webp", n)
            if m and m.group(1) not in connues:
                os.remove(os.path.join(DOSSIER, n))
    films = (0, 0, 0)
    if not filtre:                                      # finitions 26/12 : titres français des volets de saga, plafonnés, dans le même budget
        try:
            films = titres_films(src, maint, t0, True)
        except Exception as ex:
            print("episodes-fr : titres de films non relus (%s)" % type(ex).__name__)
    cache.update(genere=F.date_courte(F.aujourdhui()), maj=int(maint), forme="series{tmdb: {maj, source tmdb|ombi+sonarr, titre, echec?, "
                 "eps{\"s-e\": {titre_fr?, resume_fr?, duree_min?, image_url? (adresse distante), image_de?, image_echec?, present}}}}",
                 dernier={"relues": relues, "echecs": echecs, "appels": src.appels, "images": faites, "images_echecs": img_echecs,
                          "octets_images": tot, "duree_s": round(time.time() - t0, 1)})
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    tmp = CACHE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, CACHE)
    print("episodes-fr : %d séries relues, %d en échec, %d appels distants, %d images faites (%d en échec), %.1f Mo d'images d'épisode, %.1f s"
          % (relues, echecs, src.appels, faites, img_echecs, tot / 1e6, time.time() - t0))
    print("episodes-fr : titres de films des sagas : %d relus, %d en échec, %d restent pour les nuits suivantes" % films)
    return 1 if echecs > 5 and not relues else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
