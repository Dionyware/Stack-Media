#!/usr/bin/env python3
"""Bibliothèque Kodi par événement (V1-08, SPEC-PRODUIT § 3.8) : traite la file écrite par media-demandes.

Sources (config/demandes/data/) :
  biblio-file.jsonl          webhooks Radarr/Sonarr : import, mise à niveau, renommage (chemins Arr /data/...)
  biblio-signalements.jsonl  plugin.video.stream.alldebrid : « ancienne fiche -> nouveau fichier » vu à la lecture (chemins Kodi)
Traitement, par dossier :
  1. relève l'état des fiches à remplacer (compteur de lecture, reprise, date d'ajout, dernière lecture) ;
  2. retire ces fiches de façon CIBLÉE (VideoLibrary.RemoveMovie / RemoveEpisode, jamais Clean) ;
  3. scanne le SEUL dossier (VideoLibrary.Scan directory=...) ;
  4. série : un NOUVEAU fichier resté sans fiche (numérotation TVDB de Sonarr inconnue de TMDb : Kodi l'ignore sans message) reçoit son NFO
     d'épisode (données Sonarr, lecture seule), puis UNE seule nouvelle analyse du dossier (kodi-nfo-20261225) ;
  5. reporte l'état sur la nouvelle fiche (SetMovieDetails / SetEpisodeDetails) ;
  6. audits-20261227 : francise pays et genres des fiches NOUVELLES (film : country et genre ; série nouvelle, sans épisode avant : genre), avec les
     tables et tr() de kodi-pays-genres-fr.py, sous le KODI-VERROU déjà tenu ; valeur d'avant au journal (champ « francise » ; retour à la main
     par SetMovieDetails / SetTVShowDetails avec « avant »).
Garde-fous : regroupement 60 s (la file n'est prise que si sa dernière écriture date d'au moins 60 s) ; rien pendant une lecture ni si
KODI-VERROU est pris par un autre (la file attend la minute suivante) ; KODI-VERROU posé pendant l'écriture ; essais sur 10.0.0.20 puis le
secours ; état d'avant journalisé dans sauvegardes/kodi-biblio-file/AAAAMMJJ.jsonl (retour arrière manuel possible).
Titre du NFO en français si Ombi (TMDb fr, service local) le donne et si le rang de l'épisode ET sa date concordent avec Sonarr ; sinon titre de
Sonarr (anglais). Résumé : celui de Sonarr. Ombi muet, lent ou refusé : un seul essai par passage, jamais bloquant.
NFO : jamais d'écrasement, NFO_MAX au plus par passage (le reste revient dans la file seulement si le passage en a écrit), racines NFO_RACINES
seulement ; un échec d'écriture est journalisé et ne remet rien en file. NFO créés : sauvegardes/kodi-biblio-file/nfo-crees.journal (retour : les supprimer).
Une fiche n'est retirée que si son fichier a disparu de la station ou figure dans « anciens » (fichiers supprimés ou renommés par l'Arr).
reprise-20261227 (fiabilité des services) :
  - rotation à 4 Mo par media-demandes (biblio-file.jsonl -> biblio-file.jsonl.1, écrasé à la rotation suivante) : à chaque passage --appliquer,
    biblio-file.jsonl.1 est aussitôt repris (renommé puis ajouté à biblio-file-reprise.jsonl, traité comme la file), même pendant une lecture ou
    sous KODI-VERROU (simple déplacement de fichier local, Kodi n'est pas touché) : la rotation suivante ne peut plus rien écraser ;
  - un dossier en échec n'arrête plus les autres ; ses lignes portent un compteur « essais » (compté seulement si Kodi répond encore après l'échec,
    donc jamais pour une box éteinte ni pour une lecture qui démarre) ; au ESSAIS_MAX-ième échec elles partent dans
    config/demandes/data/biblio-file.rejets.jsonl (file des rebuts, code 1 : une alerte). Ligne illisible ou mal formée : directement au rebut.
    Retour d'une ligne : recopier son champ « ligne » (sans « essais ») dans config/demandes/data/biblio-file.jsonl.

Dossier NEUF que Kodi croit inexistant (tele-complete-20261227 ; kodi.log du 26/12 14:35 à 14:45 : « Process directory … does not exist - skipping
scan », six fois, 117 épisodes des Mystérieuses Cités d'Or sans fiche) : quand un dossier n'a encore AUCUNE fiche, le dossier parent est d'abord
relu par Files.GetDirectory (lecture seule : Kodi remplace sa liste gardée en mémoire), puis l'analyse a lieu, une seule fois comme avant.

usage : kodi-biblio-file.py --simuler | --appliquer | --etat
Code 0 : traité, reporté, ou erreur (file conservée, nouvel essai à la minute suivante) ; 1 : 3e échec consécutif, ou ligne(s) mise(s) au rebut dans ce passage (une alerte). Secrets lus dans secrets/*.env, jamais affichés.
"""
import base64, datetime, json, os, re, sys, time, urllib.request
from xml.sax.saxutils import escape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu

PILE = "/srv/media-stack"
DATA = PILE + "/config/demandes/data"
FILES = [DATA + "/biblio-file.jsonl", DATA + "/biblio-signalements.jsonl"]
VERROU = PILE + "/KODI-VERROU"
JOURNAL = PILE + "/sauvegardes/kodi-biblio-file"
STATION = "10.0.0.10"
ARR_KODI = [("/data/library/movies/", f"smb://{STATION}/media/movies/"), ("/data/library/tv/", f"smb://{STATION}/media/tv/"),
            ("/data/trident/films/", f"smb://{STATION}/trident/films/"), ("/data/trident/series/", f"smb://{STATION}/trident/series/")]
KODI_LOCAL = [(f"smb://{STATION}/media/", "/srv/media/library/"), (f"smb://{STATION}/trident/films/", "/srv/media/trident/Films/"),
              (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/")]
SONARR = "http://127.0.0.1:8989/api/v3"
OMBI = "http://127.0.0.1:3579"
OMBI_DELAI = 8         # secondes par appel, 2 appels au plus par série
# kodi-partage-disques-20261230 : les disques de la vitrine (smb://<station>/disques/<films|series>/<alias>/) s'ajoutent à ces deux tables,
# lus par lib_commun.correspondances_vitrine (vitrine, compose.yaml, config Samba) : voir arr_kodi() et kodi_local(). Vitrine absente :
# tables inchangées. Pas de NFO_RACINES pour la vitrine : aucun NFO n'est écrit sur un disque de contenu.
_VITRINE = None        # correspondances de la vitrine, lues une fois par processus
NFO_RACINES = [(f"smb://{STATION}/media/tv/", "/srv/media/library/tv/"), (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/")]
NFO_MAX = 100          # NFO écrits au plus par passage
NFO_ECRITS = 0         # compteur du passage
REGROUPEMENT = 60
ECHECS = PILE + "/sauvegardes/kodi-biblio-file/echecs-consecutifs"
ESSAIS_MAX = 5         # reprise-20261227 : échecs d'un même dossier (Kodi joignable) avant la file des rebuts
REPRISE_NOM = "biblio-file-reprise.jsonl"   # reprise-20261227 : lignes reprises de biblio-file.jsonl.1 (même dossier que la file)
REJETS_NOM = "biblio-file.rejets.jsonl"     # reprise-20261227 : file des rebuts (même dossier que la file), jamais relue automatiquement
INTERNES = ("_source",)
PAYS_GENRES_FR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kodi-pays-genres-fr.py")   # audits-20261227 : tables PAYS/GENRES, tr()
_TABLES_FR = None      # module chargé au premier besoin ; False : indisponible (journalisé une fois)
# e2e-sintel-20261227 : bande-annonce d'une fiche film NOUVELLE reliée tout de suite (même règle que scripts/trailarr-kodi.py, qui ne passe
# qu'à 04:20, 14:00 et 21:30 : Sintel importé à 15:09 gardait jusqu'à 21:30 le lien plugin.video.youtube du NFO, désactivé sur la box).
ADDON_BA = "plugin://plugin.video.bandes.annonces/"   # service media-trailers
BA_LOCALE = "movie-trailer.mp4"                         # fichier Trailarr voisin (>= 1 Mo), prioritaire


def reprise():
    """reprise-20261227 : chemin de la file de reprise (à côté de FILES[0])."""
    return os.path.join(os.path.dirname(FILES[0]), REPRISE_NOM)


def rejets():
    """reprise-20261227 : chemin de la file des rebuts (à côté de FILES[0])."""
    return os.path.join(os.path.dirname(FILES[0]), REJETS_NOM)


def chemins():
    """reprise-20261227 : files lues par le consommateur : celles de FILES + la file de reprise de la rotation."""
    return list(FILES) + [reprise()]


def recuperer_rotation():
    """reprise-20261227 : biblio-file.jsonl.1 (rotation à 4 Mo du producteur) -> ajouté à la file de reprise. Renommage atomique d'abord : la
    rotation suivante du producteur crée un nouveau .1 au lieu d'écraser des lignes jamais traitées. Un arrêt brutal entre les deux étapes laisse
    un fichier « .prise-* » repris au passage suivant (au pire une ligne en double : le traitement d'un dossier est rejouable)."""
    import glob
    rot = FILES[0] + ".1"
    prises = glob.glob(glob.escape(rot) + ".prise-*")
    if os.path.exists(rot):
        p = rot + ".prise-%d-%d" % (time.time(), os.getpid())
        try:
            os.rename(rot, p)
            prises.append(p)
        except FileNotFoundError:
            pass
    n = 0
    for p in sorted(set(prises)):
        with open(p, "rb") as src:
            data = src.read()
        if data and not data.endswith(b"\n"):
            data += b"\n"
        if data:
            with open(reprise(), "ab") as dst:
                dst.write(data)
                dst.flush()
                os.fsync(dst.fileno())
            n += data.count(b"\n")
        os.unlink(p)
    if n:
        log("rotation : %d ligne(s) de %s reprise(s) dans %s" % (n, os.path.basename(rot), REPRISE_NOM))
    return n


def rebuter(lignes, raison):
    """reprise-20261227 : lignes définitivement en échec -> biblio-file.rejets.jsonl (jamais perdues, rejouables à la main). -> nombre de lignes."""
    if not lignes:
        return 0
    with open(rejets(), "a", encoding="utf-8") as f:
        for x in lignes:
            f.write(json.dumps({"t": int(time.time()), "raison": str(raison)[:300], "source": x.get("_source", "") if isinstance(x, dict) else "",
                                "ligne": propre(x) if isinstance(x, dict) else x}, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    print("REBUT : %d ligne(s) mise(s) de côté dans %s (%s)" % (len(lignes), REJETS_NOM, str(raison)[:200]), file=sys.stderr, flush=True)
    return len(lignes)


def propre(x):
    return {k: v for k, v in x.items() if k not in INTERNES}


def lire_lignes(chemin, source):
    """-> (lignes valides, lignes illisibles brutes). reprise-20261227 : une ligne JSON qui n'est pas un objet (TypeError) ne fait plus tomber le passage."""
    bonnes, mauvaises = [], []
    for l in open(chemin, encoding="utf-8", errors="replace"):
        if not l.strip():
            continue
        try:
            o = json.loads(l)
            if not isinstance(o, dict):
                raise ValueError("pas un objet")
            bonnes.append(dict(o, _source=source))
        except ValueError:
            mauvaises.append(l.rstrip("\n"))
    return bonnes, mauvaises


def log(m):
    print(m, flush=True)


def env(p):
    d = {}
    if os.path.isfile(p):
        for l in open(p, encoding="utf-8"):
            l = l.strip()
            if l and not l.startswith("#") and "=" in l:
                k, v = l.split("=", 1)
                d[k] = v
    return d


S = {**env(PILE + "/secrets/media.env"), **env(PILE + "/secrets/apps.env")}
HOTES = [h for h in (S.get("COREELEC_HOST", ""), S.get("COREELEC_HOST_SECOURS", "")) if h]
AUTH = "Basic " + base64.b64encode(("%s:%s" % (S.get("KODI_WEB_USER", ""), S.get("KODI_WEB_PASSWORD", ""))).encode()).decode()
HOTE = None


def rpc(methode, params=None, timeout=60):
    # lib_commun.kodi_rpc (22/12/2026) : liste noire (jamais Clean), erreurs claires. L'adresse reste choisie ici (HOTES : principale puis secours).
    return lc.kodi_rpc(methode, params, timeout=timeout, hote=HOTE)


def vitrine():
    """kodi-partage-disques-20261230 : [(chemin Arr, chemin Kodi, chemin station)] des disques de la vitrine, lus une fois. Erreur : []."""
    global _VITRINE
    if globals().get("_VITRINE") is None:      # absent : module chargé en partie (essais qui extraient des fonctions)
        try:
            _VITRINE = [(c["conteneur"], c["kodi"], c["hote"]) for c in lc.correspondances_vitrine(station=STATION) if c["kodi"]]
        except Exception as ex:
            print("correspondances de la vitrine illisibles (%s) : tables d'avant seules" % type(ex).__name__, file=sys.stderr, flush=True)
            _VITRINE = []
    return _VITRINE


def arr_kodi():
    """ARR_KODI, puis les disques de la vitrine que Radarr ou Sonarr voient (chemin de conteneur connu)."""
    return ARR_KODI + [(a, k) for a, k, _ in vitrine() if a]


def kodi_local():
    """KODI_LOCAL, puis les disques de la vitrine partagés par Samba."""
    return KODI_LOCAL + [(k, h) for _, k, h in vitrine()]


def arr_vers_kodi(p):
    for a, k in arr_kodi():
        if p and p.startswith(a):
            return k + p[len(a):]
    return ""


def kodi_vers_local(p):
    for k, l in kodi_local():
        if p and p.startswith(k):
            return l + p[len(k):]
    return ""


def existe(p):
    """Fichier présent sur la station ; un lien symbolique Decypharr (/mnt/debrid/...) est suivi vu de l'hôte. Doute = présent (on garde)."""
    loc = kodi_vers_local(p)
    if not loc:
        return True
    if lc.montage_absent(loc):          # fiches-montage-absent-20261230 : disque attendu absent (dossier vide d'une liaison) = présent, fiche gardée
        return True
    try:
        loc = lc.chemin_lisible(loc)      # chemins-conteneur-hote-20261229 : série du Trident déplacée sur le pool, vue aussi sans le lien /data/library de la station
        if os.path.islink(loc):
            cible = os.readlink(loc)
            if cible.startswith("/mnt/debrid/"):
                cible = "/srv/media/debrid/" + cible[len("/mnt/debrid/"):]
            elif not os.path.isabs(cible):
                cible = os.path.join(os.path.dirname(loc), cible)
            return os.path.exists(cible)
        return os.path.exists(loc)
    except OSError:
        return True


def dossier_scan(genre, chemin):
    """Dossier à scanner : celui du film, ou la racine de la série (pas le sous-dossier de saison)."""
    for _, k in arr_kodi():
        if chemin.startswith(k):
            reste = chemin[len(k):].split("/")
            return k + reste[0] + "/" if reste and reste[0] else ""
    return ""


def lire_files(sources=None):
    """-> (lignes, fichiers pris) si la file est « calme » depuis REGROUPEMENT secondes, sinon ([], [])."""
    presents = [f for f in (sources or chemins()) if os.path.exists(f) and os.path.getsize(f) > 0]
    if not presents:
        return [], []
    if time.time() - max(os.path.getmtime(f) for f in presents) < REGROUPEMENT:
        log("file récente (< %d s) : regroupement, traitement à la minute suivante" % REGROUPEMENT)
        return [], []
    lignes = []
    for f in presents:
        lignes += lire_lignes(f, os.path.basename(f))[0]
    return lignes, presents


def dossier_ligne(x):
    """-> (dossier Kodi ou "", genre, nouveaux, anciens) d'une ligne de file. Exception si la ligne est mal formée."""
    if x["_source"].startswith("biblio-file"):
        genre = x.get("genre")
        nouveaux = [arr_vers_kodi(p) for p in x.get("nouveaux") or []]
        anciens = [arr_vers_kodi(p) for p in x.get("anciens") or []]
        base = arr_vers_kodi(x.get("dossier", "").rstrip("/") + "/")
    else:
        genre = "movie" if x.get("type") == "movie" else "tv"
        nouveaux, anciens = [x.get("nouveau") or ""], [x.get("ancien") or ""]
        base = (nouveaux[0] or anciens[0]).rsplit("/", 1)[0] + "/"
    return dossier_scan(genre, base or (nouveaux + [""])[0]), genre, nouveaux, anciens


def groupes(lignes, rebut=None):
    """-> {dossier Kodi: {"genre", "nouveaux": set, "anciens": set, "lignes": [lignes de file]}}
    reprise-20261227 : une ligne mal formée (types inattendus) ne fait plus échouer tout le passage : elle est écartée (et ajoutée à « rebut »)."""
    g = {}
    for x in lignes:
        try:
            d, genre, nouveaux, anciens = dossier_ligne(x)
            nouveaux = {p for p in nouveaux if p}
            anciens = {p for p in anciens if p}
        except Exception as ex:
            log("  ligne mal formée écartée (%s) : %s" % (type(ex).__name__, json.dumps(propre(x), ensure_ascii=False)[:200]))
            if rebut is not None:
                rebut.append(x)
            continue
        if not d:
            log("  ignoré (chemin hors bibliothèque) : %s" % (x.get("dossier") or x.get("nouveau")))
            continue
        e = g.setdefault(d, {"genre": genre, "nouveaux": set(), "anciens": set(), "lignes": []})
        e["nouveaux"].update(nouveaux)
        e["anciens"].update(anciens)
        e["lignes"].append(x)
    return g


PROPS_M = ["file", "playcount", "resume", "dateadded", "lastplayed", "uniqueid", "title", "genre", "country", "trailer"]   # audits-20261227 : genre, country ; e2e-sintel-20261227 : trailer
PROPS_E = ["file", "playcount", "resume", "dateadded", "lastplayed", "season", "episode", "tvshowid", "title"]


def fiches(genre, dossier):
    filtre = {"field": "path", "operator": "startswith", "value": dossier}
    if genre == "movie":
        return [dict(m, _id=m["movieid"]) for m in (rpc("VideoLibrary.GetMovies", {"filter": filtre, "properties": PROPS_M}, 120) or {}).get("movies", [])]
    return [dict(e, _id=e["episodeid"]) for e in (rpc("VideoLibrary.GetEpisodes", {"filter": filtre, "properties": PROPS_E}, 180) or {}).get("episodes", [])]


def cle(genre, f):
    return str((f.get("uniqueid") or {}).get("tmdb") or f.get("title")) if genre == "movie" else (f.get("season"), f.get("episode"))


def etat(f):
    return {k: f.get(k) for k in ("playcount", "resume", "dateadded", "lastplayed")}


def reporter(genre, nouvelle, avant):
    p = {"playcount": max(int(avant.get("playcount") or 0), int(nouvelle.get("playcount") or 0))}
    r = avant.get("resume") or {}
    if r.get("position"):
        p["resume"] = {"position": float(r["position"]), "total": float(r.get("total") or 0)}
    for k in ("dateadded", "lastplayed"):
        if avant.get(k):
            p[k] = avant[k]
    if genre == "movie":
        rpc("VideoLibrary.SetMovieDetails", dict(p, movieid=nouvelle["_id"]))
    else:
        rpc("VideoLibrary.SetEpisodeDetails", dict(p, episodeid=nouvelle["_id"]))
    return p


def tables_fr():
    """audits-20261227 : module kodi-pays-genres-fr.py (PAYS, GENRES, tr()), chargé une fois ; None s'il est illisible (rien n'est francisé)."""
    global _TABLES_FR
    if _TABLES_FR is None:
        try:
            import importlib.util
            sp = importlib.util.spec_from_file_location("kodi_pays_genres_fr", PAYS_GENRES_FR)
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            _TABLES_FR = m if callable(getattr(m, "tr", None)) and isinstance(getattr(m, "PAYS", None), dict) and isinstance(getattr(m, "GENRES", None), dict) else False
        except Exception as ex:
            _TABLES_FR = False
            log("pays et genres : tables de kodi-pays-genres-fr.py illisibles (%s) : nouvelles fiches laissées telles quelles" % type(ex).__name__)
    return _TABLES_FR or None


def franciser(genre, avant, apres, journal):
    """audits-20261227 : pays et genres en français sur les SEULES fiches nouvelles (absentes avant l'analyse). Champs country et genre
    uniquement (films : SetMovieDetails ; séries des nouveaux épisodes : SetTVShowDetails, genre). Valeur d'avant au journal. -> nombre écrit."""
    t = tables_fr()
    if not t:
        return 0
    connus = {f["_id"] for f in avant}
    nouvelles = [f for f in apres if f["_id"] not in connus]
    cibles = []
    if genre == "movie":
        for f in nouvelles:
            av = {"genre": f.get("genre") or [], "country": f.get("country") or []}
            cibles.append(("movie", f["_id"], f.get("title"), av, {"genre": t.tr(av["genre"], t.GENRES), "country": t.tr(av["country"], t.PAYS)}))
    else:
        # audits-20261227 (reprise après contre-vérification) : seulement une série NOUVELLE (aucun de ses épisodes n'était dans la bibliothèque
        # avant l'analyse) ; une série déjà connue qui reçoit un épisode n'est pas réécrite (rattrapage : kodi-pays-genres-fr.py --appliquer)
        series_connues = {f.get("tvshowid") for f in avant}
        for sid in sorted({f.get("tvshowid") for f in nouvelles if isinstance(f.get("tvshowid"), int) and f.get("tvshowid") > 0} - series_connues):
            d = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": sid, "properties": ["genre", "title"]}) or {}).get("tvshowdetails") or {}
            av = {"genre": d.get("genre") or []}
            cibles.append(("tvshow", sid, d.get("title"), av, {"genre": t.tr(av["genre"], t.GENRES)}))
    n = 0
    for g, i, titre, av, nv in cibles:
        if nv == av:
            continue
        journal.write(json.dumps({"t": int(time.time()), "francise": g, "id": i, "titre": titre, "avant": av, "apres": nv}, ensure_ascii=False) + "\n")
        journal.flush()
        if g == "movie":
            rpc("VideoLibrary.SetMovieDetails", dict(nv, movieid=i))
        else:
            rpc("VideoLibrary.SetTVShowDetails", dict(nv, tvshowid=i))
        log("    pays/genres en français : %s %s (%s) : %s -> %s" % (g, i, titre, av, nv))
        n += 1
    return n


def relier_bande_annonce(genre, avant, apres):
    """e2e-sintel-20261227 : fiches film NOUVELLES seulement ; champ trailer vide ou lien plugin.video.youtube -> fichier local
    movie-trailer.mp4 s'il existe, sinon add-on « bandes annonces » (media-trailers). Champ trailer seul. -> nombre écrit."""
    if genre != "movie":
        return 0
    connus = {f["_id"] for f in avant}
    n = 0
    for f in apres:
        t = f.get("trailer") or ""
        tmdb = str((f.get("uniqueid") or {}).get("tmdb") or "")
        if f["_id"] in connus or (t and "plugin.video.youtube" not in t):
            continue
        url = None
        loc = kodi_vers_local(f["file"])
        if loc:
            c = os.path.join(os.path.dirname(loc), BA_LOCALE)
            if os.path.isfile(c) and os.path.getsize(c) >= 1_000_000:
                url = f["file"].rsplit("/", 1)[0] + "/" + BA_LOCALE
        if url is None and tmdb.isdigit():
            yt = re.search(r"video_id=([A-Za-z0-9_-]{11})$", t)
            url = "%s?type=movie&tmdb=%s%s" % (ADDON_BA, tmdb, "&yt=" + yt.group(1) if yt else "")
        if url is None or url == t:
            continue
        rpc("VideoLibrary.SetMovieDetails", {"movieid": f["_id"], "trailer": url})
        log("    bande-annonce reliée : %s (%s) -> %s" % (f["_id"], f.get("title"), "fichier local" if url.endswith(BA_LOCALE) else "service media-trailers"))
        n += 1
    return n


def attendre_scan(limite=180):
    time.sleep(2)
    fin = time.time() + limite
    while time.time() < fin:
        if not (rpc("XBMC.GetInfoBooleans", {"booleans": ["Library.IsScanningVideo"]}) or {}).get("Library.IsScanningVideo"):
            return True
        time.sleep(2)
    return False


def sonarr(chemin):
    r = urllib.request.Request(SONARR + chemin, headers={"X-Api-Key": S.get("SONARR_API_KEY", "")})
    return json.load(urllib.request.urlopen(r, timeout=60))


_OMBI = {"jeton": None, "muet": False}


def episodes_fr(tmdb):
    """-> épisodes TMDb en français par Ombi, hors saison 0, dans l'ordre [{titre, date}] ; [] au moindre défaut (et plus d'essai dans ce passage)."""
    if not tmdb or _OMBI["muet"]:
        return []

    def appel(chemin, corps=None):
        h = {"Content-Type": "application/json"}
        if _OMBI["jeton"]:
            h["Authorization"] = "Bearer " + _OMBI["jeton"]
        r = urllib.request.Request(OMBI + chemin, data=None if corps is None else json.dumps(corps).encode(), headers=h)
        return json.load(urllib.request.urlopen(r, timeout=OMBI_DELAI))
    try:
        if not _OMBI["jeton"]:
            _OMBI["jeton"] = appel("/api/v1/token", {"username": S.get("MEDIA_WEB_USER", ""), "password": S.get("MEDIA_WEB_PASSWORD", ""), "rememberMe": False})["access_token"]
        saisons = sorted((x for x in appel("/api/v2/Search/tv/moviedb/%d" % int(tmdb))["seasonRequests"] if x["seasonNumber"] > 0), key=lambda x: x["seasonNumber"])
        return [{"titre": e.get("title") or "", "date": (e.get("airDate") or "")[:10], "s": x["seasonNumber"], "e": e["episodeNumber"]} for x in saisons for e in sorted(x["episodes"], key=lambda e: e["episodeNumber"])]
    except Exception as ex:
        _OMBI["muet"] = True
        log("    titres français indisponibles (%s) : titres de Sonarr" % type(ex).__name__)
        return []


def meme_numerotation(liste, episodes):
    """tele-complete-20261227 : vrai si TMDb et Sonarr ont EXACTEMENT les mêmes (saison, épisode) hors saison 0 et si au moins la moitié des dates
    concordent (1 jour près). Le numéro suffit alors : Les Mystérieuses Cités d'Or, 117 numéros communs, 78 dates égales, 39 de la première
    diffusion au Japon (1982) contre la France (1983)."""
    a = {(x["s"], x["e"]): x["date"] for x in liste if "s" in x}
    b = {(x["seasonNumber"], x["episodeNumber"]): x.get("airDate") for x in episodes if x["seasonNumber"] > 0}
    if not a or set(a) != set(b):
        return False
    n = 0
    for k, d in a.items():
        try:
            n += abs((datetime.date.fromisoformat(d) - datetime.date.fromisoformat(b[k])).days) <= 1
        except (TypeError, ValueError):
            pass
    return 2 * n >= len(a)


def titre_fr(liste, ep):
    """Titre français de l'épisode : rang TMDb = numéro absolu TVDB, confirmé par la date de diffusion (1 jour près). Sinon None.
    tele-complete-20261227 : liste = dict {(saison, épisode): titre} quand meme_numerotation() est vrai : le numéro suffit."""
    if isinstance(liste, dict):
        t = (liste.get((ep.get("seasonNumber"), ep.get("episodeNumber"))) or "").strip()
        return t if re.search(r"[A-Za-zÀ-ÿ]", t) and not re.match(r"[ÉEé]pisode \d+$", t, re.I) else None
    try:
        x = liste[int(ep["absoluteEpisodeNumber"]) - 1] if int(ep["absoluteEpisodeNumber"]) > 0 and ep["seasonNumber"] > 0 else None
        ecart = abs((datetime.date.fromisoformat(x["date"]) - datetime.date.fromisoformat(ep["airDate"])).days)
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    t = x["titre"].strip()
    return t if ecart <= 1 and re.search(r"[A-Za-zÀ-ÿ]", t) and not re.match(r"[ÉEé]pisode \d+$", t, re.I) else None


def nfo_texte(serie, episodes, fr=()):
    """Un bloc « episodedetails » par épisode du fichier (même contenu que trident/nfo-episodes-manquants.py)."""
    x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>']
    for ep in episodes:
        x += ["<episodedetails>", "  <title>%s</title>" % escape(titre_fr(fr, ep) or ep.get("title") or "Épisode %d" % ep["episodeNumber"]),
              "  <showtitle>%s</showtitle>" % escape(serie.get("title") or ""),
              "  <season>%d</season>" % ep["seasonNumber"], "  <episode>%d</episode>" % ep["episodeNumber"]]
        if ep.get("airDate"):
            x.append("  <aired>%s</aired>" % escape(ep["airDate"]))
        if ep.get("overview"):
            x.append("  <plot>%s</plot>" % escape(ep["overview"]))
        if ep.get("tvdbId"):
            x.append('  <uniqueid type="tvdb" default="true">%d</uniqueid>' % ep["tvdbId"])
        x.append("</episodedetails>")
    return "\n".join(x) + "\n"


def nfo_chemin(video_kodi):
    """-> (vidéo, NFO) sur la station, ou None : hors des racines, vidéo partie, NFO déjà là. La vidéo peut être un lien vers /mnt/debrid (lexists)."""
    for k, l in NFO_RACINES:
        if video_kodi.startswith(k):
            v = l + video_kodi[len(k):]
            n = os.path.splitext(v)[0] + ".nfo"
            if not os.path.realpath(os.path.dirname(v)).startswith(os.path.realpath(l) + "/"):
                return None
            return (v, n) if os.path.lexists(v) and not os.path.lexists(n) else None
    return None


def ecrire_nfo(video, nfo, texte):
    """Création exclusive (« x ») ; un NFO incomplet n'est jamais laissé. Propriétaire de la vidéo (lstat : le lien, pas sa cible)."""
    f = open(nfo, "x", encoding="utf-8")
    try:
        with f:
            f.write(texte)
        st = os.lstat(video)
        os.chown(nfo, st.st_uid, st.st_gid)
        os.chmod(nfo, 0o664)
    except BaseException:
        os.unlink(nfo)
        raise


def nfo_manquants(sans_fiche):
    """Écrit le NFO des fichiers de série donnés (chemins Kodi). -> (NFO écrits, fichiers laissés par le plafond NFO_MAX). Jamais d'exception."""
    global NFO_ECRITS
    faire = [(k,) + c for k, c in ((k, nfo_chemin(k)) for k in sorted(sans_fiche)) if c]
    ecrits, reste, cache = 0, [], {}
    try:
        series = sonarr("/series") if faire else []
        for k, video, nfo in faire:
            if NFO_ECRITS >= NFO_MAX:
                reste.append(k)
                continue
            serie = next((s for s in series if k.startswith(arr_vers_kodi(s["path"].rstrip("/") + "/") or "\0")), None)
            if serie is None:
                log("    NFO impossible, série inconnue de Sonarr : %s" % os.path.basename(video))
                continue
            if serie["id"] not in cache:
                fichiers = {arr_vers_kodi(f["path"]): f["id"] for f in sonarr("/episodefile?seriesId=%d" % serie["id"])}
                tous, fr = sonarr("/episode?seriesId=%d" % serie["id"]), episodes_fr(serie.get("tmdbId"))
                if meme_numerotation(fr, tous):
                    fr = {(x["s"], x["e"]): x["titre"] for x in fr}
                cache[serie["id"]] = (fichiers, tous, fr)
            fichiers, episodes, fr = cache[serie["id"]]
            eps = sorted((x for x in episodes if k in fichiers and x.get("episodeFileId") == fichiers[k]), key=lambda x: (x["seasonNumber"], x["episodeNumber"]))
            if not eps:
                log("    NFO impossible, fichier sans épisode dans Sonarr : %s" % os.path.basename(video))
                continue
            try:
                ecrire_nfo(video, nfo, nfo_texte(serie, eps, fr))
            except OSError as ex:
                print("NFO non écrit (%s) : %s" % (ex.strerror or type(ex).__name__, nfo), file=sys.stderr, flush=True)
                continue
            ecrits += 1
            NFO_ECRITS += 1
            with open(JOURNAL + "/nfo-crees.journal", "a", encoding="utf-8") as j:
                j.write(json.dumps({"t": int(time.time()), "type": "nfo-cree", "chemin": nfo}, ensure_ascii=False) + "\n")
    except Exception as ex:             # Sonarr muet, réponse inattendue : la file reste traitée, le rattrapage signalera l'absent
        print("NFO d'épisode : %s : %s" % (type(ex).__name__, ex), file=sys.stderr, flush=True)
    return ecrits, reste


def relire_parent(dossier):
    """tele-complete-20261227 : fait relire à Kodi la liste du dossier parent (lecture seule). -> vrai si le dossier y est maintenant."""
    parent = dossier.rstrip("/").rsplit("/", 1)[0] + "/"
    vus = (rpc("Files.GetDirectory", {"directory": parent, "media": "files"}, 120) or {}).get("files") or []
    return any((f.get("file") or "").rstrip("/") == dossier.rstrip("/") for f in vus)


def completer_nfo(dossier, e, connus):
    """Nouveaux fichiers de série sans fiche après l'analyse : NFO, puis UNE nouvelle analyse. Aucune boucle : un NFO présent n'est jamais refait,
    et le surplus ne revient dans la file que si ce passage a écrit au moins un NFO (chaque retour en a donc moins à faire)."""
    sans = {p for p in e["nouveaux"] if p not in connus}
    if not sans:
        return
    lecture = bool(rpc("Player.GetActivePlayers"))      # lecture démarrée pendant l'analyse : tout revient dans la file, gardée jusqu'à la fin de la lecture
    ecrits, reste = (0, sorted(sans)) if lecture else nfo_manquants(sans)
    log("    %d nouveau(x) fichier(s) sans fiche : %d NFO écrit(s), %d laissé(s) pour la suite (plafond ou lecture)" % (len(sans), ecrits, len(reste)))
    if reste and (lecture or NFO_ECRITS):
        racine = next(a for a, k in arr_kodi() if dossier.startswith(k))
        base = arr_vers_kodi(racine)
        arr = [racine + p[len(base):] for p in reste]
        ajouter(FILES[0], json.dumps({"t": int(time.time()), "genre": "tv", "ev": "NfoSuite", "dossier": racine + dossier[len(base):].rstrip("/"),
                                      "nouveaux": arr, "anciens": [], "upgrade": False}, ensure_ascii=False) + "\n")   # reprise-20261227 : propriétaire gardé
    if ecrits:
        rpc("VideoLibrary.Scan", {"directory": dossier, "showdialogs": False})
        attendre_scan()


def traiter(dossier, e, appliquer, journal):
    genre = e["genre"]
    avant = fiches(genre, dossier)
    with lc.passage_montages():         # fiches-montage-absent-20261230 (relecture) : registre, vitrine et mountinfo lus une fois par dossier
        retirer = [f for f in avant if f["file"] in e["anciens"] or not existe(f["file"])]
    if any(not kodi_vers_local(f["file"]) for f in retirer):
        raise RuntimeError("chemin hors station dans %s : arrêt" % dossier)
    log("  [%s] %s : %d fiche(s), %d à remplacer, %d nouveau(x) fichier(s)" % (genre, dossier, len(avant), len(retirer), len(e["nouveaux"])))
    for f in retirer:
        log("    %s %s : %s (vu %s, reprise %s s)" % ("RETRAIT" if appliquer else "à retirer", f["_id"], f["file"].rsplit("/", 1)[-1],
                                                     f.get("playcount"), int((f.get("resume") or {}).get("position") or 0)))
    if not appliquer:
        log("    scan prévu : %s" % dossier)
        return
    # fiches-montage-absent-20261230 : juste avant le retrait effectif, montages RELUS (mountinfo compris) : un disque débranché depuis
    # l'inventaire garde ses fiches. Un ancien fichier remplacé par Sonarr/Radarr (« anciens ») reste retiré comme avant.
    gardes = [f for f in retirer if f["file"] not in e["anciens"] and lc.montage_absent(kodi_vers_local(f["file"]), frais=True)]
    for f in gardes:
        log("    gardé %s : %s (montage absent au moment du retrait)" % (f["_id"], f["file"].rsplit("/", 1)[-1]))
    retirer = [f for f in retirer if f not in gardes]
    for f in retirer:
        journal.write(json.dumps({"t": int(time.time()), "genre": genre, "dossier": dossier, "fiche": f}, ensure_ascii=False) + "\n")
    journal.flush()
    for f in retirer:
        rpc("VideoLibrary.RemoveMovie" if genre == "movie" else "VideoLibrary.RemoveEpisode", {("movieid" if genre == "movie" else "episodeid"): f["_id"]})
    if not avant and any(os.path.lexists(lc.chemin_lisible(kodi_vers_local(p) or "")) for p in e["nouveaux"]):
        try:                            # dossier neuf : Kodi peut le croire inexistant et sauter l'analyse sans rien créer
            if not relire_parent(dossier):
                print("dossier invisible pour Kodi alors qu'il est sur la station : %s" % dossier, file=sys.stderr, flush=True)
        except Exception as ex:         # l'analyse a lieu quand même, comme avant
            print("relecture du dossier parent, %s : %s" % (dossier, ex), file=sys.stderr, flush=True)
    rpc("VideoLibrary.Scan", {"directory": dossier, "showdialogs": False})
    if not attendre_scan():
        log("    scan toujours en cours après 180 s : report de l'état au prochain passage impossible, voir le journal")
    elif genre == "tv" and e["nouveaux"]:
        try:
            completer_nfo(dossier, e, {f["file"] for f in fiches(genre, dossier)})
        except Exception as ex:         # les anciennes fiches sont déjà retirées : ne pas rejouer la file, reporter l'état quand même
            print("NFO d'épisode, %s : %s" % (dossier, ex), file=sys.stderr, flush=True)
    liste_apres = fiches(genre, dossier)
    apres = {cle(genre, f): f for f in liste_apres}
    for f in retirer:
        n = apres.get(cle(genre, f))
        if n is None:
            log("    nouvelle fiche introuvable pour %s : état conservé dans le journal" % f["file"].rsplit("/", 1)[-1])
            continue
        p = reporter(genre, n, etat(f))
        log("    état reporté sur %s %s : %s" % (n["_id"], n["file"].rsplit("/", 1)[-1], p))
    try:                                # audits-20261227 : une traduction impossible n'est pas un échec du dossier (l'analyse est faite)
        franciser(genre, avant, liste_apres, journal)
    except Exception as ex:
        print("pays/genres en français, %s : %s" % (dossier, ex), file=sys.stderr, flush=True)
    try:                                # e2e-sintel-20261227 : même principe, une bande-annonce non reliée n'est pas un échec du dossier
        relier_bande_annonce(genre, avant, liste_apres)
    except Exception as ex:
        print("bande-annonce, %s : %s" % (dossier, ex), file=sys.stderr, flush=True)


class Echec(Exception):
    """reprise-20261227 : passage terminé, mais au moins un dossier en échec (ses lignes sont déjà remises en file ou au rebut)."""


def kodi_repond():
    """reprise-20261227 : Kodi (même hôte) répond-il encore ? Sinon l'échec n'est pas compté au dossier."""
    try:
        rpc("JSONRPC.Ping", timeout=8)
        return True
    except Exception:
        return False


def ajouter(chemin, texte):
    """reprise-20261227 : ajout en fin de file ; le fichier garde le propriétaire du dossier (compte media) : un fichier créé ici par root
    empêcherait media-demandes (compte media) d'y ajouter ses lignes."""
    with open(chemin, "a", encoding="utf-8") as f:
        f.write(texte)
    try:
        d, st = os.stat(os.path.dirname(chemin)), os.stat(chemin)
        if os.geteuid() == 0 and (st.st_uid, st.st_gid) != (d.st_uid, d.st_gid):
            os.chown(chemin, d.st_uid, d.st_gid)
    except OSError:
        pass


def remettre_en_file(lignes):
    """reprise-20261227 : remet des lignes (compteur « essais » compris) dans leur file d'origine, par simple ajout."""
    par = {}
    for x in lignes:
        par.setdefault(x["_source"].replace(".traitement", ""), []).append(propre(x))
    for nom, ls in par.items():
        ajouter(os.path.join(os.path.dirname(FILES[0]), nom), "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ls))


def archiver(n):
    """File traitée -> JOURNAL/<nom>.fait-AAAAMMJJ-HHMMSS. reprise-20261227 : la file de reprise est archivée sous le nom de biblio-file.jsonl
    (ajoutée à l'archive du même passage si elle existe) : kodi-rattrapage.py, qui ne lit que biblio-file.jsonl.fait-*, la voit aussi."""
    nom = os.path.basename(n).replace(".traitement", "")
    if nom == REPRISE_NOM:
        nom = os.path.basename(FILES[0])
    cible = JOURNAL + "/" + nom + ".fait-" + time.strftime("%Y%m%d-%H%M%S")
    if os.path.exists(cible):
        with open(n, "rb") as src, open(cible, "ab") as dst:
            dst.write(src.read())
        os.unlink(n)
    else:
        os.replace(n, cible)


def compter_echec():
    """Une seule alerte (code 1 -> OnFailure ntfy) au 3e échec consécutif, pas une par minute."""
    n = int(open(ECHECS).read() or 0) + 1 if os.path.exists(ECHECS) else 1
    open(ECHECS, "w").write(str(n))
    return 1 if n == 3 else 0


def main():
    global HOTE
    a = sys.argv[1:]
    if len(a) != 1 or a[0] not in ("--simuler", "--appliquer", "--etat"):
        print(__doc__, file=sys.stderr)
        return 2
    if a[0] == "--etat":
        for f in chemins() + [FILES[0] + ".1", rejets()]:     # reprise-20261227 : file de reprise, rotation pas encore reprise, rebuts
            n = sum(1 for _ in open(f, encoding="utf-8")) if os.path.exists(f) else 0
            log("%s : %d ligne(s)" % (os.path.basename(f), n))
        return 0
    appliquer = a[0] == "--appliquer"
    if appliquer:                                 # reprise-20261227 : avant toute garde (lecture, verrou, box) : fichiers locaux seulement, Kodi non touché
        recuperer_rotation()
    if appliquer and os.path.exists(VERROU):
        verrous.surveiller(VERROU, journal=log)   # REVUE-CODE I-5 : verrou périmé (pid mort / > 2 h sans pid) retiré avec alerte ; tenu > 60 min signalé
    if appliquer and not os.path.exists(VERROU):  # REVUE-CODE I-5 : *.traitement orphelins (arrêt brutal) remis dans la file
        for f in chemins():                       # reprise-20261227 : file de reprise comprise
            if os.path.exists(f + ".traitement"):
                with open(f + ".traitement", encoding="utf-8") as src:
                    ajouter(f, src.read())            # reprise-20261227 : propriétaire du dossier gardé
                os.unlink(f + ".traitement")
                log("file orpheline %s.traitement remise en attente" % os.path.basename(f))
    # reprise-20261227 : en simulation, la rotation non reprise est lue telle quelle (rien n'est déplacé)
    lignes, pris = lire_files(None if appliquer else chemins() + [FILES[0] + ".1"])
    if not lignes:
        return 0
    if os.path.exists(VERROU):
        log("KODI-VERROU pris par un autre : file conservée")
        return 0
    for h in HOTES:
        HOTE = h
        try:
            rpc("JSONRPC.Ping", timeout=8)
            break
        except Exception:
            HOTE = None
    if not HOTE:
        log("Kodi injoignable (%s) : file conservée" % ", ".join(HOTES))
        return 0
    if rpc("Player.GetActivePlayers"):
        log("lecture en cours : file conservée (aucun scan pendant une lecture)")
        return 0
    g = groupes(lignes)
    log("file : %d ligne(s), %d dossier(s), Kodi %s" % (len(lignes), len(g), HOTE))
    if not appliquer:
        for d, e in g.items():
            traiter(d, e, False, None)
        return 0
    try:
        fd = os.open(VERROU, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        log("KODI-VERROU pris entre-temps : file conservée")
        return 0
    os.write(fd, ("kodi-biblio-file %s pid %d\n" % (time.strftime("%F %T"), os.getpid())).encode())
    os.close(fd)
    os.makedirs(JOURNAL, exist_ok=True)
    code, rebutes, remettre = 0, 0, []
    try:
        # file prise : renommée AVANT traitement (les nouvelles lignes arrivent dans un fichier neuf)
        enc = []
        for f in pris:
            n = f + ".traitement"
            os.replace(f, n)
            enc.append(n)
        time.sleep(1)                       # une écriture en cours dans l'ancien fichier se termine dans le fichier renommé
        # reprise-20261227 : lecture tolérante (ligne illisible -> rebut), échec isolé par dossier, essais comptés, rebut au ESSAIS_MAX-ième
        lignes, illisibles = [], []
        for n in enc:
            b, m = lire_lignes(n, os.path.basename(n))
            lignes += b
            illisibles += [{"_source": os.path.basename(n), "brut": x} for x in m]
        rebut = []
        g = groupes(lignes, rebut)
        rebutes = rebuter([x["brut"] for x in illisibles], "ligne illisible") + rebuter(rebut, "ligne mal formée")
        remettre, echec = [], None
        with open(JOURNAL + "/%s.jsonl" % time.strftime("%Y%m%d"), "a", encoding="utf-8") as journal:
            dossiers = list(g.items())
            for i, (d, e) in enumerate(dossiers):
                try:
                    lecture = rpc("Player.GetActivePlayers")
                except Exception as ex:          # Kodi parti entre deux dossiers : le reste attend, rien n'est compté
                    lecture = ex
                if lecture:
                    echec = ("lecture démarrée pendant le traitement : arrêt" if not isinstance(lecture, Exception)
                             else "Kodi muet (%s) : arrêt" % type(lecture).__name__)          # rien n'est compté : la file attend
                    remettre += [x for _, r in dossiers[i:] for x in r["lignes"]]
                    break
                try:
                    traiter(d, e, True, journal)
                except Exception as ex:
                    echec = "%s : %s" % (d, ex)
                    log("ERREUR : %s : %s" % (d, ex))
                    if not kodi_repond():          # box partie ou Kodi muet : pas un défaut du dossier, rien n'est compté, on arrête là
                        remettre += [x for _, r in dossiers[i:] for x in r["lignes"]]
                        break
                    for x in e["lignes"]:
                        x["essais"] = int(x.get("essais") or 0) + 1 if str(x.get("essais") or 0).isdigit() else 1
                    fini = [x for x in e["lignes"] if x["essais"] >= ESSAIS_MAX]
                    rebutes += rebuter(fini, "%d échecs : %s" % (ESSAIS_MAX, ex))
                    remettre += [x for x in e["lignes"] if x["essais"] < ESSAIS_MAX]
        remettre_en_file(remettre)          # AVANT l'archivage : un arrêt brutal entre les deux donne au pire un doublon, jamais une perte
        for n in enc:                       # file prise : archivée avec le journal (lignes remises en file comprises : la trace reste complète)
            archiver(n)
        if echec:
            raise Echec(echec)
    except Echec as ex:
        log("ERREUR : %s : %d ligne(s) remise(s) en attente (dossiers déjà traités : archivés, non rejoués)" % (ex, len(remettre)))
        code = compter_echec()
    except Exception as ex:
        log("ERREUR : %s : la file en cours est remise en attente" % ex)
        for n in [f + ".traitement" for f in pris if os.path.exists(f + ".traitement")]:
            with open(n, encoding="utf-8") as src:
                ajouter(n.replace(".traitement", ""), src.read())   # reprise-20261227 : propriétaire du dossier gardé
            os.unlink(n)
        code = compter_echec()
    else:
        if os.path.exists(ECHECS):
            os.unlink(ECHECS)
    finally:
        if open(VERROU).read().startswith("kodi-biblio-file"):
            os.unlink(VERROU)
    if rebutes:                             # reprise-20261227 : une alerte (OnFailure ntfy) par passage qui met des lignes au rebut
        code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
