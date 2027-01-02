#!/usr/bin/env python3
"""controle-nuit.py : contrôle de bout en bout de la pile média, chaque nuit (registre-20261219). LECTURE SEULE.
Appelé par scripts/controle-nuit.sh (modes --simuler | --appliquer | --retour | --installer).

Chaîne contrôlée sans rien déclencher : demande (Ombi, media-demandes) -> recherche (Prowlarr, indexeurs, Radarr/Sonarr) ->
cache AllDebrid (Decypharr, montage debrid, media-stream) -> import (files d'attente Radarr/Sonarr) -> fiche Kodi (file V1-08,
rattrapage) -> lecture possible (lecture de 64 Kio d'un fichier du pool, d'un lien AllDebrid et du Trident ; Samba ; box joignable).
Plus : pages web 200, adresses servies par Tailscale (HTTPS), routes à jeton 401 sans jeton, espace disque, budgets des indexeurs (24 h), unités systemd, conteneurs,
propriétaire des fichiers du Trident.
vague3-20261226 (lot 2) : tâches toujours sautées par leur condition (état gardé dans /var/lib/media-controle/sautees.json, écrit seulement
avec --appliquer) et messages d'essai arrivés sur un vrai sujet ntfy en 24 h (lecture seule de config/ntfy/cache.db).
audits-20261227 : limites mémoire atteintes par les conteneurs d'un jour à l'autre (memory.events, memory.pressure ; état memoire.json écrit
seulement avec --appliquer), secrets en clair dans les journaux texte de Bazarr/Sonarr/Radarr (nom du fichier et nombre seulement), corbeille
des Arr au moins aussi longue que corbeille.JOURS (GET). Tous « à voir ».
controles-episodes-profils-20261229 : fichiers d'épisode rattachés à un autre épisode que celui de leur nom, profils Bazarr contraires à la
langue réelle des épisodes (deux contrôles voisins, lecture seule, « à voir » ; détail dans /var/lib/media-controle/*.md). Code de sortie 1 si des anomalies n'ont pas pu être notifiées.
JAMAIS : aucune demande créée, aucune recherche d'indexeur, aucune lecture lancée sur la box, aucune écriture sur Kodi ou dans les *arr.
Sortie : /var/lib/media-controle/dernier.json (--appliquer) ; un seul message ntfy s'il y a au moins une anomalie (--appliquer) ;
tableau « Tout va bien / À voir » sur Homepage (scripts/homepage-etat.py)."""
import base64, datetime, glob, json, os, random, re, socket, sqlite3, subprocess, sys, time, urllib.error, urllib.request

PILE = "/srv/media-stack"
ETAT = "/var/lib/media-controle"
sys.path.insert(0, PILE + "/scripts/qualite")


def env(f):
    d = {}
    try:
        for l in open(f, encoding="utf-8"):
            if "=" in l and not l.startswith("#"):
                k, v = l.rstrip("\n").split("=", 1)
                d[k] = v
    except OSError:
        pass
    return d


A, DM = env(PILE + "/secrets/apps.env"), env(PILE + "/secrets/demandes.env")
R = []   # (groupe, nom, ok, detail, grave)


def note(groupe, nom, ok, detail="", grave=True):
    R.append({"groupe": groupe, "nom": nom, "ok": bool(ok), "detail": str(detail)[:200], "grave": grave})


def http(url, entetes=None, methode="GET", corps=None, delai=10):
    """-> (code, corps) ; code 0 si injoignable."""
    try:
        r = urllib.request.Request(url, method=methode, headers=entetes or {}, data=corps)
        with urllib.request.urlopen(r, timeout=delai) as f:
            return f.status, f.read(400000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, b""


def jget(url, entetes=None, delai=15):
    c, b = http(url, entetes, delai=delai)
    try:
        return c, json.loads(b) if b else None
    except ValueError:
        return c, None


def sh(*a, delai=20):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=delai).stdout
    except Exception:
        return ""


ARR = {"radarr": ("http://127.0.0.1:7878/api/v3", A.get("RADARR_API_KEY", "")), "sonarr": ("http://127.0.0.1:8989/api/v3", A.get("SONARR_API_KEY", "")),
       "prowlarr": ("http://127.0.0.1:9696/api/v1", A.get("PROWLARR_API_KEY", ""))}


def arr(app, chemin):
    base, cle = ARR[app]
    return jget(base + chemin, {"X-Api-Key": cle})


# ---------------------------------------------------------------- 1. pages web et routes à jeton
def pages():
    for nom, url in (("Mes demandes 8480", "http://127.0.0.1:8480/health"), ("media-porte 8480 (lectures téléphone)", "http://127.0.0.1:8480/__porte/sante"),   # pwa-flux-20261223
                     ("media-stream 8481", "http://127.0.0.1:8481/health"),
                     ("Bandes-annonces 8485", "http://127.0.0.1:8485/health"), ("Ombi 3579", "http://127.0.0.1:3579/"),
                     ("Homepage 3010", "http://127.0.0.1:3010/"), ("ntfy 2586", "http://127.0.0.1:2586/v1/health"),
                     ("Radarr", "http://127.0.0.1:7878/ping"), ("Sonarr", "http://127.0.0.1:8989/ping"), ("Prowlarr", "http://127.0.0.1:9696/ping"),
                     ("Bazarr", "http://127.0.0.1:6767/"), ("Decypharr", "http://127.0.0.1:8282/")):
        c, _ = http(url, delai=15)
        note("Pages", nom, c == 200, "HTTP %s" % (c or "injoignable"))
    for nom, url, m in (("/api/demandes", "http://127.0.0.1:8480/api/demandes", "GET"), ("/api/options", "http://127.0.0.1:8480/api/options?type=movie&tmdb=1", "GET"),
                        ("/api/telecharger", "http://127.0.0.1:8480/api/telecharger", "POST"),
                        ("media-stream /stream", "http://127.0.0.1:8481/stream?tmdb=1&type=movie", "GET"), ("media-stream /cache", "http://127.0.0.1:8481/cache?tmdb=1&type=movie", "GET")):
        c, _ = http(url, methode=m, corps=b"{}" if m == "POST" else None, entetes={"Content-Type": "application/json"} if m == "POST" else None)
        note("Sécurité", "%s sans jeton" % nom, c == 401, "HTTP %s (attendu 401)" % (c or "injoignable"))


# ---------------------------------------------------------------- 2. chaîne demande -> recherche -> cache -> import -> Kodi -> lecture
SIGNALER_ABSENT_JOURS = 3   # kodi-rattrapage-20261228 : même seuil que kodi-rattrapage.py (SIGNALER_JOURS)


def rattrapage_kodi(dossier=None, maintenant=None):
    """Notes « Rattrapage Kodi (06:10) » (à voir) et, kodi-rattrapage-20261228, « Titres absents de Kodi depuis plus de 3 jours » (groupe
    Bibliothèque : dans la notification de la nuit, mais jamais urgente, donc jamais de sonnerie : lib_commun.CONTROLES_NON_URGENTS).
    Lit le dernier relevé COMPLET de kodi-rattrapage.py (les passages légers horaires, champ « leger », sont ignorés)."""
    dossier, t = dossier or PILE + "/sauvegardes/kodi-rattrapage", maintenant or time.time()
    # echecs-unites-20261222 : le rapport du script (sauvegardes/kodi-rattrapage/AAAAMMJJ.json, une ligne par passage) d'abord ; depuis
    # 10-journal-sobre.conf (LogLevelMax=notice) le journal ne garde plus ses lignes d'information : il ne servait plus qu'un passage périmé.
    dernier = None
    for f in sorted(glob.glob(dossier + "/[0-9]*.json"))[-2:]:
        try:
            for l in open(f, encoding="utf-8"):
                if l.strip():
                    r = json.loads(l)
                    if not r.get("leger"):
                        dernier = r
        except (OSError, ValueError):
            pass
    try:
        age = t - time.mktime(time.strptime(dernier["date"], "%Y-%m-%d %H:%M:%S")) if dernier else None
    except (KeyError, TypeError, ValueError):
        age = None
    if age is not None and age < 36 * 3600:
        manq = dernier.get("manquants") or []
        groupes = dernier.get("groupes")
        if groupes is not None:     # kodi-rattrapage-20261228 : regroupé par série ou film, titre propre
            detail = (" : " + (dernier.get("resume") or "") + " (" + ", ".join(str(g.get("titre", "?")) for g in groupes[:3]) + (", …" if len(groupes) > 3 else "") + ")") if manq else ""
        else:
            detail = (" : " + ", ".join(str(x.get("titre", "?")) for x in manq[:3])) if manq else ""
        note("Chaîne", "Rattrapage Kodi (06:10)", not manq, "%d %s ; %d absents de Kodi%s (passage du %s)" % (
            dernier.get("imports", 0), "fichiers Arr en tout" if dernier.get("complet") else "imports Arr en %g h" % dernier.get("heures", 24), len(manq),
            detail, dernier["date"][5:16]), grave=False)
        vieux = []
        for g in groupes or []:
            try:
                j = int((t - float(g["premier"])) // 86400)
            except (KeyError, TypeError, ValueError):
                continue
            if j >= SIGNALER_ABSENT_JOURS:
                quoi = "film" if g.get("genre") == "movie" else ("série entière, %d épisodes" % g.get("absents", 0) if g.get("entier")
                                                                  else "%d épisode(s) sur %d" % (g.get("absents", 0), g.get("total", 0)))
                vieux.append("%s (%s), absent depuis %d jours" % (g.get("titre", "?"), quoi, j))
        note("Bibliothèque", "Titres absents de Kodi depuis plus de %d jours" % SIGNALER_ABSENT_JOURS, not vieux,
             ("; ".join(vieux[:3]) + (" ; et %d autre(s)" % (len(vieux) - 3) if len(vieux) > 3 else "")
              + " (nouvel essai chaque jour)") if vieux else "aucun", grave=True)
    else:
        r = sh("journalctl", "-u", "media-kodi-rattrapage", "--since", "36 hours ago", "--no-pager", "-o", "cat")
        lignes = [l for l in r.splitlines() if "absent" in l.lower() and not l.startswith(("Finished", "Starting"))]
        m = re.search(r"(\d+) absents?", lignes[-1]) if lignes else None
        note("Chaîne", "Rattrapage Kodi (06:10)", not (m and int(m.group(1)) > 0), (lignes[-1][:150] if lignes else "pas de passage relevé sur 36 h"), grave=False)


MONTAGE_DEBRID = "/srv/media/debrid"
MONTAGE_RACINE = MONTAGE_DEBRID + "/alldebrid"     # point de montage réel du lecteur FUSE (rclone de Decypharr), comme bilan-sante.py
SONDE_DELAI_S = 15
LECTURE_DELAI_S = 30
MONTAGE = {"fige": False}


def lire_borne(fichier, delai=None, commande=None):
    """64 Kio d'un fichier lus dans un sous-processus borné (« head -c 65536 »). -> octets lus ; None si la lecture est figée ; texte si
    elle échoue. Même raison que lister_borne."""
    r = lister_borne(fichier, LECTURE_DELAI_S if delai is None else delai, commande or ["head", "-c", "65536", "--", fichier], brut=True)
    return len(r) if isinstance(r, bytes) else r


def est_monte(chemin, mountinfo="/proc/self/mountinfo"):
    """True si `chemin` est un point de montage d'après /proc/self/mountinfo (rien n'est lu sur le montage)."""
    try:
        with open(mountinfo, encoding="utf-8", errors="replace") as f:
            return any(len(l.split()) > 4 and l.split()[4].replace("\\040", " ") == chemin for l in f)
    except OSError:
        return False


def lister_borne(chemin, delai=None, commande=None, brut=False):
    """chaine-nuit-perf-20261228 : nombre d'entrées à la racine d'un montage, lu dans un sous-processus à part (« ls -1 -f » : un readdir,
    ni tri ni stat, aucune récursion), tué au bout de `delai` s et jamais attendu ensuite. -> entier ; None si le montage est figé ;
    texte court si la lecture échoue. Avant : os.path.ismount et os.listdir dans le contrôle lui-même : sur un lecteur FUSE bloqué (cas du
    bilan de santé le 28/12 à 11:01) le contrôle entier restait figé, insensible aux signaux, sans rapport ni notification."""
    try:
        p = subprocess.Popen(commande or ["ls", "-1", "-f", "--", chemin], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except OSError as e:
        return type(e).__name__
    try:
        out, err = p.communicate(timeout=SONDE_DELAI_S if delai is None else delai)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, 9)
        except OSError:
            pass
        for f in (p.stdout, p.stderr):
            try:
                f.close()
            except OSError:
                pass
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return None
    if p.returncode != 0:
        e = err.decode("utf-8", "replace").lower()
        return next((t for m, t in (("not connected", "transport coupé"), ("input/output", "erreur d'entrée-sortie"), ("no such file", "dossier introuvable"),
                                    ("permission denied", "accès refusé")) if m in e), "code de sortie %d" % p.returncode)
    if brut:
        return out
    return sum(1 for x in out.split(b"\n") if x and x not in (b".", b".."))


IMPORT_BLOQUE_H = 6
ETATS_BLOQUES = ("importBlocked", "importFailed", "failedPending")


def imports_bloques(records, maintenant=None):
    """Éléments de la file de Radarr ou Sonarr bloqués depuis plus de IMPORT_BLOQUE_H heures -> titres (50 caractères, raison courte).
    Bloqué = état importBlocked / importFailed / failedPending, statut « error », ou (chaine-nuit-perf-20261228) importPending avec le
    statut « warning » : l'import attend une action qui ne viendra pas seule. Cas réel du 28/12 : un film au nom illisible (« Série Fictive - Film.mkv » dans les essais), en
    importPending / warning (« Unable to parse file ») depuis 03:14, que le contrôle disait « rien de bloqué »."""
    limite = (datetime.datetime.utcfromtimestamp(maintenant or time.time()) - datetime.timedelta(hours=IMPORT_BLOQUE_H)).strftime("%Y-%m-%dT%H:%M")
    bloques = []
    for r in records or []:
        if not isinstance(r, dict):
            continue
        etat, statut = r.get("trackedDownloadState"), r.get("trackedDownloadStatus")
        if not (etat in ETATS_BLOQUES or statut == "error" or (etat == "importPending" and statut == "warning")):
            continue
        ajout = r.get("added") or ""
        if not ajout or ajout >= limite:
            continue
        raison = ""
        for m in r.get("statusMessages") or []:
            msgs = [x for x in (m.get("messages") or []) if isinstance(x, str) and x.strip()] if isinstance(m, dict) else []
            if msgs:
                raison = " (%s)" % msgs[0].strip()[:40]
                break
        bloques.append((r.get("title") or "?")[:50] + raison)
    return bloques


# audit-arr-20261229 : Radarr et Sonarr classent en « warning » (et non « error ») un indexeur mis en pause après des échecs ou un
# « API Request Limit reached » (relevé dans leurs journaux les 18, 23 et 26/12), un client de téléchargement injoignable, un dossier racine
# absent. La ligne « Santé » ne regardait que les « error » : ces cas sortaient « OK  avertissements : IndexerStatusCheck ». Ils passent
# maintenant en « à voir » (jamais une anomalie : les autres indexeurs continuent). La mise à jour disponible (UpdateCheck) n'en fait pas partie.
AVERT_UTILES = ("IndexerStatusCheck", "IndexerLongTermStatusCheck", "IndexerRssCheck", "IndexerSearchCheck", "IndexerJackettAllCheck",
                "DownloadClientCheck", "DownloadClientStatusCheck", "ImportMechanismCheck", "RootFolderCheck", "RemotePathMappingCheck",
                "MountCheck", "DownloadClientRootFolderCheck", "RecyclingBinCheck")


def avertissements_utiles(sante):
    """Réponse de GET /api/v3/health -> ["Source : message (80 car.)", …] pour les seuls avertissements de AVERT_UTILES. Ne lève jamais."""
    out = []
    for x in sante if isinstance(sante, list) else []:
        if isinstance(x, dict) and x.get("type") == "warning" and x.get("source") in AVERT_UTILES:
            out.append("%s : %s" % (x["source"], re.sub(r"\s+", " ", str(x.get("message") or ""))[:80]))
    return out


# audit-arr-20261229 : Prowlarr lit TOUS les *.yml de config/prowlarr/Definitions. Une copie de sauvegarde laissée dans ce dossier
# (torrentleech.avant-agent-20261226.yml, même « id: torrentleech » que torrentleech.yml) est lue en double à chaque démarrage, et si elle
# diverge un jour, la définition retenue dépend de l'ordre de lecture. Lecture seule (40 premières lignes de chaque fichier), « à voir ».
DEFINITIONS_PROWLARR = PILE + "/config/prowlarr/Definitions"


def definitions_prowlarr(dossier=None):
    """-> {id: [fichiers]} des identifiants de définition présents dans plusieurs fichiers (None si dossier illisible). Ne lève jamais."""
    nom = "Définitions Prowlarr en double"
    dossier = dossier or DEFINITIONS_PROWLARR
    try:
        ids = {}
        for f in sorted(glob.glob(os.path.join(dossier, "*.yml")) + glob.glob(os.path.join(dossier, "Custom", "*.yml"))):
            with open(f, encoding="utf-8", errors="replace") as fh:
                for i, l in enumerate(fh):
                    m = re.match(r"^id:\s*['\"]?([A-Za-z0-9_.-]+)", l)
                    if m:
                        ids.setdefault(m.group(1), []).append(os.path.relpath(f, dossier))
                        break
                    if i >= 40:
                        break
        if not ids:
            note("Cohérence", nom, False, "aucune définition lue dans %s" % dossier, grave=False)
            return None
        doubles = {k: v for k, v in ids.items() if len(v) > 1}
        note("Cohérence", nom, not doubles,
             ("; ".join("%s : %s" % (k, ", ".join(v)) for k, v in sorted(doubles.items())[:3])
              + " (garder un seul fichier par id ; ranger la copie dans sauvegardes/)") if doubles else "%d définitions, aucun id en double" % len(ids),
             grave=False)
        return doubles
    except Exception as e:
        note("Cohérence", nom, False, "vérification impossible (%s)" % type(e).__name__, grave=False)
        return None


def _retry_fr(v):
    """« in 5 hours » de Bazarr -> « dans 5 h » ; tout autre texte (dont « - ») -> ''."""
    m = re.match(r"^in (?:(\d+)|an?) (hour|minute|day|second)s?$", str(v or "").strip())
    return "dans %s %s" % (m.group(1) or "1", {"hour": "h", "minute": "min", "day": "j", "second": "s"}[m.group(2)]) if m else ""


def fournisseurs_bazarr(get=None):
    """chaine-nuit-perf-20261228 : fournisseurs de sous-titres de Bazarr en panne (GET /api/providers, lecture seule). Bazarr met un
    fournisseur en pause après une erreur (identifiants refusés, quota, panne) sans rien dire : le 28/12, opensubtitlescom était en
    « AuthenticationError », invisible. « À voir » (les autres fournisseurs continuent). Seuls le NOM du fournisseur et son STATUT sont
    repris, filtrés caractère par caractère ; aucun identifiant n'est lu, affiché ni modifié. Ne lève jamais."""
    nom = "Fournisseurs Bazarr"
    try:
        c, d = (get or jget)("http://127.0.0.1:6767/api/providers", {"X-API-KEY": A.get("BAZARR_API_KEY", "")})
        liste = d.get("data") if isinstance(d, dict) else None
        if c != 200 or not isinstance(liste, list):
            note("Chaîne", nom, False, "API injoignable (HTTP %s)" % (c or "injoignable"), grave=False)
            return None
        propre = lambda v, n: re.sub(r"[^A-Za-z0-9_.-]", "", str(v or ""))[:n] or "?"
        pannes = [(propre(f.get("name"), 30), propre(f.get("status"), 40), _retry_fr(f.get("retry")))
                  for f in liste if isinstance(f, dict) and str(f.get("status") or "") != "Good"]
        note("Chaîne", nom, not pannes,
             ("en pause : " + ", ".join("%s (%s%s)" % (n, st, ", nouvel essai %s" % r if r else "") for n, st, r in pannes[:4])
              + (" ; identifiants ou quota à revoir dans Bazarr (Réglages, Fournisseurs)" if any("Auth" in st for _, st, _ in pannes) else ""))
             if pannes else "%d fournisseur(s), aucun en pause" % len(liste), grave=False)
        return pannes
    except Exception as e:
        note("Chaîne", nom, False, "vérification impossible (%s)" % type(e).__name__, grave=False)
        return None


def chaine():
    # recherche : indexeurs Prowlarr actifs, pas désactivés pour échecs
    c, idx = arr("prowlarr", "/indexer")
    _, st = arr("prowlarr", "/indexerstatus")
    if c == 200 and isinstance(idx, list):
        actifs = [i["name"] for i in idx if i.get("enable")]
        coupes = {s.get("indexerId"): s.get("disabledTill") for s in st or []}
        hs = [i["name"] for i in idx if i.get("id") in coupes]
        note("Chaîne", "Indexeurs (Prowlarr)", len(actifs) >= 2 and not hs, "%d actifs%s" % (len(actifs), (" ; en pause pour échecs : " + ", ".join(hs)) if hs else ""))
    else:
        note("Chaîne", "Indexeurs (Prowlarr)", False, "API injoignable")
    for app in ("radarr", "sonarr"):
        c, h = arr(app, "/health")
        if c != 200:
            note("Chaîne", "Santé %s" % app.capitalize(), False, "API injoignable")
            continue
        err = [x.get("source") + " : " + (x.get("message") or "")[:80] for x in h or [] if x.get("type") == "error"]
        warn = [x.get("source") for x in h or [] if x.get("type") == "warning"]
        note("Chaîne", "Santé %s" % app.capitalize(), not err, "; ".join(err) or ("avertissements : " + ", ".join(warn) if warn else "aucune alerte"), grave=True)
        utiles = avertissements_utiles(h)
        note("Chaîne", "Avertissements %s (indexeurs, client, dossiers)" % app.capitalize(), not utiles,
             "; ".join(utiles[:3]) if utiles else "aucun", grave=False)
        # import : éléments bloqués dans la file depuis plus de 6 h
        c, q = arr(app, "/queue?pageSize=200")
        bloques = imports_bloques((q or {}).get("records", []) if c == 200 else [])
        note("Chaîne", "Imports %s" % app.capitalize(), not bloques, ("bloqués > 6 h : " + ", ".join(bloques[:4])) if bloques else "rien de bloqué")
    # cache AllDebrid : montage, Decypharr, media-stream
    # chaine-nuit-perf-20261228 : le lecteur FUSE est monté sur MONTAGE_DEBRID/alldebrid. Avant, le contrôle listait le dossier PARENT
    # (un dossier ordinaire, qui contient toujours « alldebrid ») : il disait « 1 entrées à la racine » même montage tombé.
    mnt = MONTAGE_RACINE
    if not est_monte(mnt):
        MONTAGE["fige"] = False
        note("Chaîne", "Montage AllDebrid", False, "absent : %s n'est pas monté" % mnt)
    else:
        n = lister_borne(mnt)
        MONTAGE["fige"] = n is None
        if n is None:
            note("Chaîne", "Montage AllDebrid", False, "figé : la racine ne répond pas en %d s (lecteur FUSE bloqué ; Decypharr : stop, fusermount, start)" % SONDE_DELAI_S)
        elif isinstance(n, int) and n > 0:
            note("Chaîne", "Montage AllDebrid", True, "monté, %d entrées à la racine" % n)
        else:
            note("Chaîne", "Montage AllDebrid", False, "monté mais illisible ou vide (%s)" % (n if n else "aucune entrée"))
    tok = DM.get("STREAM_API_TOKEN", "")
    c, d = jget("http://127.0.0.1:8481/health")
    note("Chaîne", "media-stream (lecture de secours)", c == 200, "HTTP %s" % (c or "injoignable"))
    # dispo : vérifications de la nuit (aucune recherche ici : simple lecture de l'état)
    c, d = jget("http://127.0.0.1:8480/api/dispo/etat", {"Authorization": "Bearer " + DM.get("DEMANDES_API_TOKEN", "")})
    note("Chaîne", "Vérifications de disponibilité", c == 200 and (d or {}).get("verifications", 0) > 0,
         "%s vérifications en base, %s titres disponibles, %s req/h" % ((d or {}).get("verifications"), (d or {}).get("dispo"), (d or {}).get("recherches_heure")) if c == 200 else "API injoignable", grave=False)
    # fiche Kodi : file V1-08 en souffrance, rattrapage
    vieux = []
    for f in (PILE + "/config/demandes/data/biblio-file.jsonl", PILE + "/config/demandes/data/biblio-signalements.jsonl"):
        try:
            if os.path.getsize(f) > 0 and time.time() - os.path.getmtime(f) > 6 * 3600:
                vieux.append(os.path.basename(f))
        except OSError:
            pass
    note("Chaîne", "File de la bibliothèque Kodi (V1-08)", not vieux, ("non traitée depuis > 6 h : " + ", ".join(vieux)) if vieux else "à jour")
    rattrapage_kodi()
    # lecture possible : 64 Kio d'un fichier réel (pool, lien AllDebrid, Trident)
    def lire_un(motif, nom):
        fs = [f for f in glob.glob(motif) if os.path.splitext(f)[1].lower() in (".mkv", ".mp4", ".avi", ".m4v", ".webm")]
        if not fs:
            note("Lecture", nom, False, "aucun fichier trouvé")
            return
        f = random.choice(fs)
        if os.path.islink(f):   # liens AllDebrid : cible écrite avec le chemin des conteneurs (/mnt/debrid) -> /srv/media/debrid sur l'hôte
            c = os.readlink(f)
            f = "/srv/media/debrid" + c[len("/mnt/debrid"):] if c.startswith("/mnt/debrid") else f
            nom += " (lien AllDebrid)"
            if MONTAGE["fige"] and f.startswith(MONTAGE_DEBRID + "/"):
                note("Lecture", nom, False, "non tentée : montage AllDebrid figé")     # une lecture sur un montage figé bloquerait tout le contrôle
                return
        t0 = time.time()
        n = lire_borne(f)                        # sous-processus borné : un disque ou un montage figé ne fige plus le contrôle
        if n is None:
            note("Lecture", nom, False, "lecture figée (plus de %d s) sur %s" % (LECTURE_DELAI_S, os.path.basename(os.path.dirname(f))[:60]))
        elif isinstance(n, int):
            note("Lecture", nom, n > 0, "64 Kio lus en %.1f s" % (time.time() - t0))
        else:
            note("Lecture", nom, False, "%s sur %s" % (n, os.path.basename(os.path.dirname(f))[:60]))
    lire_un("/srv/media/library/movies/*/*", "Fichier du pool ou lien AllDebrid (films)")
    lire_un("/srv/media/library/tv/*/*/*", "Épisode de la médiathèque")
    lire_un("/srv/media/trident/Films/*/*", "Fichier du Trident")
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect(("10.0.0.10", 445))
        note("Lecture", "Partage Samba (445)", True, "port ouvert")
    except OSError:
        note("Lecture", "Partage Samba (445)", False, "port fermé")
    finally:
        s.close()
    # box : joignable en lecture seule (JSONRPC.Ping), jamais de commande
    auth = "Basic " + base64.b64encode(("%s:%s" % (DM.get("KODI_USER", ""), DM.get("KODI_PASSWORD", ""))).encode()).decode()
    c, b = http("http://10.0.0.20:8080/jsonrpc", {"Content-Type": "application/json", "Authorization": auth}, "POST",
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "JSONRPC.Ping"}).encode(), delai=6)
    note("Lecture", "Box Kodi joignable", c == 200 and b"pong" in b, "répond" if c == 200 else "injoignable (Wi-Fi, ou box en panne)", grave=False)


# ---------------------------------------------------------------- 3. environnement
def environnement():
    # socle-20261224 (constat 5) : seuils lus dans config/seuils-espace.json. Pool : alerte sous 10 % libres (inchangé : 90 % utilisés).
    # Trident : avant « 99 % utilisés » (environ 220 Go, APRÈS tous les arrêts des tâches) ; maintenant anomalie sous arret_go (300 Go : les
    # tâches qui écrivent sur le Trident sont arrêtées) et « à voir » sous alerte_go (400 Go : avant les arrêts).
    sys.path.insert(0, PILE + "/scripts")
    import seuils_espace
    S = seuils_espace.lire()
    for nom, chemin, seuil in (("Pool (médiathèque)", "/srv/media/library", 100 - S["pool"]["alerte_libre_pct"]), ("Trident", "/srv/media/trident", None), ("Système /", "/", 90)):
        try:
            st = os.statvfs(chemin)
            pc = 100 - st.f_bavail * 100 / st.f_blocks
            libre = st.f_bavail * st.f_frsize / 1e9
            if seuil is None:
                arret, alerte = S["trident"]["arret_go"], S["trident"]["alerte_go"]
                det = "%.0f %% utilisés, %.0f Go libres (alerte %d Go, arrêt des tâches %d Go)" % (pc, libre, alerte, arret)
                if libre < arret:
                    note("Environnement", "Espace %s" % nom, False, det + " : tâches d'écriture arrêtées")
                else:
                    note("Environnement", "Espace %s" % nom, libre >= alerte, det, grave=False)   # sous l alerte : « à voir »
            else:
                note("Environnement", "Espace %s" % nom, pc < seuil, "%.0f %% utilisés, %.0f Go libres (seuil %d %%)" % (pc, libre, seuil))
        except OSError:
            note("Environnement", "Espace %s" % nom, False, "non monté")
    ko = sh("systemctl", "list-units", "media-*", "prive-*", "--state=failed", "--no-legend", "--plain").split()
    ko = [u for u in ko if u.endswith((".service", ".timer", ".mount", ".path"))]
    note("Environnement", "Unités systemd media-*", not ko, ", ".join(ko) or "aucune en échec")
    lignes = sh("docker", "ps", "-a", "--filter", "name=media-", "--format", "{{.Names}}|{{.Status}}").splitlines()
    mal = [l.split("|")[0] + " (" + l.split("|")[1][:30] + ")" for l in lignes if "|" in l and ("unhealthy" in l or "Restarting" in l or "Exited" in l)]
    note("Environnement", "Conteneurs", bool(lignes) and not mal, ", ".join(mal) or "%d en marche" % len(lignes))
    # Trident rebranché (ou remonté) APRÈS le démarrage des conteneurs : leur bind (rprivate) reste sur l'ancien dossier vide ou le montage mort.
    # Hôte non vide mais conteneur vide = radarr sonarr bazarr samba demandes à recréer (résilience-20261219).
    if os.path.ismount("/srv/media/trident"):
        try:
            hote = len(os.listdir("/srv/media/trident/Films"))
        except OSError:
            hote = -1
        cont = sh("docker", "exec", "media-radarr", "sh", "-c", "ls -A /data/trident/films 2>&1 | wc -l").strip()
        ok_t = hote >= 0 and cont.isdigit() and (int(cont) > 0 or hote == 0)
        note("Environnement", "Conteneurs voient le Trident", ok_t,
             "radarr voit %s entrée(s) pour %s sur l'hôte : recréer radarr sonarr bazarr samba demandes (docker compose -p media up -d --force-recreate radarr sonarr bazarr samba demandes)" % (cont, hote) if not ok_t else "vu par radarr (%s entrées)" % cont)
    n = sh("find", "/srv/media/trident/Séries", "/srv/media/trident/Films", "-maxdepth", "4", "!", "-user", "media", "-print", delai=120).count("\n")
    note("Environnement", "Fichiers du Trident appartenant à media", n == 0, "%d entrée(s) d'un autre propriétaire (Sonarr/Radarr ne pourront pas les modifier)" % n if n else "tous à media", grave=False)
    # verrous (REVUE-CODE I-5) : tenus depuis plus de 60 min ou périmés
    sys.path.insert(0, PILE + "/scripts")
    import verrous
    for v in ("KODI-VERROU", "DEMANDES-VERROU"):
        e = verrous.examiner(PILE + "/" + v)
        note("Environnement", v, not e or (not e["perime"] and e["age_s"] < 3600),
             "libre" if not e else "%s depuis %d min%s" % (e["texte"][:60], e["age_s"] // 60, " (PÉRIMÉ)" if e["perime"] else ""))
    # budgets : requêtes Prowlarr par heure et par indexeur privé sur 24 h
    try:
        import qualite_lib as q
        con = sqlite3.connect("file:%s?mode=ro" % q.PROWLARR_DB, uri=True, timeout=10)
        rows = con.execute("SELECT IndexerId, strftime('%Y-%m-%d %H', Date), count(*) FROM History WHERE EventType IN (2, 3) "
                           "AND Date > strftime('%Y-%m-%d %H:%M:%S', 'now', '-24 hours') GROUP BY 1, 2").fetchall()
        con.close()
        pire = {}
        for i, h, nb in rows:
            if i in q.INDEXEURS_LIMITES:
                n_ = q.INDEXEURS_LIMITES[i]
                if nb > pire.get(n_, (0, ""))[0]:
                    pire[n_] = (nb, h)
        depasse = {k: v for k, v in pire.items() if v[0] > q.BUDGET_INTERACTIF}
        note("Environnement", "Budgets des indexeurs (24 h)", not depasse,
             "pire heure : " + ", ".join("%s %d req (%sh UTC)" % (k, v[0], v[1][-2:]) for k, v in sorted(pire.items())) + " ; plafonds fond %d, total %d" % (q.BUDGET_FOND, q.BUDGET_INTERACTIF))
    except Exception as e:
        note("Environnement", "Budgets des indexeurs (24 h)", False, "lecture impossible (%s)" % type(e).__name__, grave=False)
    notifications_refusees()
    memoire_conteneurs()          # audits-20261227 : limites mémoire atteintes (memory.events, memory.pressure), d'un jour à l'autre


SEUIL_429 = 5           # environnement-20261225 (audit F8) : au-delà, « à voir » (jamais une anomalie : le message reste dans ntfy local)


def notifications_refusees(texte=None):
    """environnement-20261225 (audit F8) : refus « HTTP 429 Too Many Requests » du relais public des notifications vers l'iPhone sur 24 h,
    comptés dans le journal du conteneur media-ntfy (lecture seule). « à voir » au-delà de SEUIL_429 ; `texte` : essai hors ligne."""
    if texte is None:
        o = subprocess.run(["docker", "logs", "--since", "24h", "media-ntfy"], capture_output=True, text=True, timeout=60)
        if o.returncode != 0:
            note("Environnement", "Notifications refusées par le relais (24 h)", False, "journal de media-ntfy illisible", grave=False)
            return None
        texte = o.stdout + o.stderr
    lignes = [l for l in texte.splitlines() if "429 Too Many Requests" in l]
    n = len(lignes)
    der = lignes[-1][:16] if lignes else ""
    note("Environnement", "Notifications refusées par le relais (24 h)", n <= SEUIL_429,
         ("%d refus 429 (dernier %s) : moins de messages par jour, ou regrouper davantage" % (n, der)) if n else "aucun refus 429",
         grave=False)
    return n


# ---------------------------------------------------------------- 3 ter. mémoire des conteneurs (audits-20261227, MATRICE n°79)
MEMOIRE_ETAT = ETAT + "/memoire.json"
MEMOIRE_SEUIL_MAX = 10000          # événements « max » (limite mémoire atteinte, mémoire reprise de force) par jour : « à voir » au-delà…
MEMOIRE_SEUIL_ANON_PC = 80         # … si la mémoire propre des processus (anon, non récupérable) occupe au moins 80 % de la limite
MEMOIRE_SEUIL_ATTENTE_S = 30       # secondes par jour où TOUS les processus du conteneur ont attendu la mémoire (memory.pressure « full »)


def lire_memoire_cgroup(dossier):
    """-> {"max", "oom", "oom_kill", "full_us", "anon", "limite"} d'un dossier de cgroup v2 (memory.events, memory.pressure, memory.stat,
    memory.max) ; lecture seule. None si illisible. anon et limite : octets à l'instant (0 si illisible ou sans limite)."""
    try:
        ev = dict(l.split() for l in open(os.path.join(dossier, "memory.events"), encoding="utf-8") if len(l.split()) == 2)
        r = {k: int(ev.get(k, 0)) for k in ("max", "oom", "oom_kill")}
    except (OSError, ValueError):
        return None
    r["full_us"] = 0
    try:
        for l in open(os.path.join(dossier, "memory.pressure"), encoding="utf-8"):
            if l.startswith("full "):
                r["full_us"] = int(l.split("total=")[1].split()[0])
    except (OSError, ValueError, IndexError):
        pass
    r["anon"] = r["limite"] = 0
    try:
        for l in open(os.path.join(dossier, "memory.stat"), encoding="utf-8"):
            if l.startswith("anon "):
                r["anon"] = int(l.split()[1])
        r["limite"] = int(open(os.path.join(dossier, "memory.max"), encoding="utf-8").read().strip())   # « max » (sans limite) -> 0
    except (OSError, ValueError, IndexError):
        pass
    return r


def cgroups_conteneurs():
    """-> {nom: (identifiant, dossier du cgroup)} des conteneurs media-* en marche (docker inspect, lecture seule)."""
    noms = sh("docker", "ps", "--filter", "name=media-", "--format", "{{.Names}}").split()
    out = {}
    for l in sh("docker", "inspect", "-f", "{{.Name}} {{.Id}}", *noms, delai=60).splitlines() if noms else []:
        try:
            nom, cid = l.strip().lstrip("/").split()
        except ValueError:
            continue
        d = glob.glob("/sys/fs/cgroup/*/docker-%s.scope" % cid) + glob.glob("/sys/fs/cgroup/*/*/docker-%s.scope" % cid)
        if d:
            out[nom] = (cid, d[0])
    return out


def memoire_conteneurs(conteneurs=None, ecrire=None, maintenant=None, etat=None):
    """Limite mémoire atteinte (événements « max »), processus tués faute de mémoire (oom_kill) et temps d'attente de la mémoire, par
    conteneur, depuis le passage précédent (état dans /var/lib/media-controle/memoire.json, écrit seulement avec --appliquer ; compteurs
    remis à zéro par une recréation : le nouvel identifiant repart de zéro). « À voir » seulement (jamais une alerte la nuit) : un tué,
    plus de MEMOIRE_SEUIL_MAX événements « max » quand la mémoire propre des processus (anon) occupe au moins MEMOIRE_SEUIL_ANON_PC % de
    la limite, ou plus de MEMOIRE_SEUIL_ATTENTE_S s d'attente. Ne lève jamais. `conteneurs` : {nom: (id, dossier)} (essais).
    audits-20261227 (reprise après contre-vérification) : plus de comparaison à la veille. « Plus que la veille » ne disait une saturation
    stable qu'un jour sur deux, et des millions de « max » ne sont qu'un cache de pages repris sans gêne (Bazarr : 6,5 millions, anon
    260 Mo sur 1 Go, le 27/12) : c'est la part non récupérable (anon) ou l'attente (« full ») qui sépare une vraie pression mémoire.
    Une saturation qui dure est redite chaque jour (le bilan du matin la range en « Déjà signalé »)."""
    nom_note = "Mémoire des conteneurs (depuis le dernier contrôle)"   # audits-20261227 (remarques) : plus « depuis la veille », le critère ne compare plus à la veille
    try:
        ecrire = (len(sys.argv) > 1 and sys.argv[1] == "--appliquer") if ecrire is None else ecrire
        maintenant, etat = maintenant or time.time(), etat or MEMOIRE_ETAT
        try:
            avant = json.load(open(etat, encoding="utf-8"))
        except (OSError, ValueError):
            avant = {}
        nouv, pb, info = {}, [], []
        for nom, (cid, dossier) in sorted((cgroups_conteneurs() if conteneurs is None else conteneurs).items()):
            m = lire_memoire_cgroup(dossier)
            if m is None:
                continue
            a = avant.get(nom) or {}
            base = a if a.get("id") == cid else {}
            delta = {k: max(0, m[k] - int(base.get(k, 0))) for k in ("max", "oom", "oom_kill", "full_us")}
            anon_pc = 100.0 * m["anon"] / m["limite"] if m["limite"] else 0.0
            nouv[nom] = dict(m, id=cid, quand=int(maintenant), delta_max=delta["max"] if a else 0)   # premier relevé : cumul depuis le démarrage, pas un jour
            court = nom.replace("media-", "")
            if not a:
                continue                                       # premier relevé de ce conteneur : rien à comparer
            if delta["oom_kill"]:
                pb.append("%s : %d processus tué(s) faute de mémoire" % (court, delta["oom_kill"]))
            if delta["max"] > MEMOIRE_SEUIL_MAX and anon_pc >= MEMOIRE_SEUIL_ANON_PC:
                pb.append("%s : limite atteinte %d fois, mémoire propre à %.0f %% de la limite" % (court, delta["max"], anon_pc))
            elif delta["max"]:
                info.append("%s %d" % (court, delta["max"]))
            if delta["full_us"] > MEMOIRE_SEUIL_ATTENTE_S * 1e6:
                pb.append("%s : %.0f s bloqué en attente de mémoire" % (court, delta["full_us"] / 1e6))
        if ecrire and nouv:
            os.makedirs(os.path.dirname(etat), exist_ok=True)
            with open(etat + ".tmp", "w", encoding="utf-8") as f:
                json.dump(nouv, f, ensure_ascii=False, indent=1)
            os.replace(etat + ".tmp", etat)
        if not nouv:
            note("Environnement", nom_note, True, "aucun conteneur lu", grave=False)
        elif not avant:
            note("Environnement", nom_note, True, "premier relevé (%d conteneurs) : comparaison au prochain passage" % len(nouv), grave=False)
        else:
            note("Environnement", nom_note, not pb, "; ".join(pb) + " (limites : compose.yaml, décision de jmorin)" if pb else
                 ("aucun tué ; limite atteinte (cache récupérable) : " + ", ".join(info[:5]) if info else "aucune limite atteinte"), grave=False)
        return pb
    except Exception as e:
        note("Environnement", nom_note, False, "lecture impossible (%s)" % type(e).__name__, grave=False)
        return None


# ---------------------------------------------------------------- 3 quater. secrets en clair dans les journaux (audits-20261227, MATRICE n°80)
JOURNAUX_APPS = ("config/bazarr/log", "config/sonarr/logs", "config/radarr/logs")   # fichiers texte seulement (pas les bases logs.db)
# valeur d'au moins 8 caractères : « apikey=(removed) » ou « token=*** » (déjà masqués par l'appli) ne comptent pas
MOTIF_SECRET = re.compile(r"(?i)(?<![\w])(?:apikey|api_key|token|passkey)=[A-Za-z0-9._~+/-]{8,}|Authorization:\s*(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}")


def secrets_journaux(racine=PILE):
    """Lecture seule de TOUS les journaux texte de Bazarr, Sonarr et Radarr encore sur le disque : clés ou jetons écrits en clair. Ne
    remonte que le nom du fichier et le nombre d'occurrences, JAMAIS la valeur. « À voir ».
    audits-20261227 (reprise après contre-vérification) : plus de fenêtre de 48 h. Bazarr renomme son journal chaque jour
    (bazarr.log.AAAA-MM-JJ) et garde les anciens : une clé restée sur le disque sortait du contrôle au bout de deux jours (cas réel :
    bazarr.log.2026-12-22, 2 occurrences, dit OK). Ces fichiers sont petits ; une clé est redite chaque nuit tant qu'elle y est.
    -> {fichier relatif: nombre} (None si illisible). Ne lève jamais."""
    nom = "Secrets en clair dans les journaux"
    try:
        trouve, lus = {}, 0
        for d in JOURNAUX_APPS:
            for f in sorted(glob.glob(os.path.join(racine, d, "*"))):
                if not os.path.isfile(f) or f.endswith((".db", ".db-wal", ".db-shm", ".gz", ".zip")):
                    continue
                try:
                    with open(f, encoding="utf-8", errors="replace") as x:
                        n = sum(len(MOTIF_SECRET.findall(l)) for l in x)
                    lus += 1
                except OSError:
                    continue
                if n:
                    trouve[os.path.relpath(f, os.path.join(racine, "config"))] = n
        note("Sécurité", nom, not trouve, ("; ".join("%s : %d" % kv for kv in sorted(trouve.items())[:5]) + " (constat)")
             if trouve else "aucun dans %d journal(aux)" % lus, grave=False)
        return trouve
    except Exception as e:
        note("Sécurité", nom, False, "lecture impossible (%s)" % type(e).__name__, grave=False)
        return None


# ---------------------------------------------------------------- 3 quinquies. corbeille des Arr (audits-20261227, MATRICE n°68)
def corbeille_arr(get=None):
    """La page promet « tu peux revenir jusqu'au… » avec corbeille.JOURS : Radarr et Sonarr doivent garder leur corbeille au moins aussi
    longtemps (recycleBinCleanupDays ; 0 = jamais vidée). GET seul (/config/mediamanagement). « À voir ». Ne lève jamais."""
    nom = "Corbeille de Radarr et Sonarr"
    try:
        import importlib.util
        sp = importlib.util.spec_from_file_location("corbeille", PILE + "/config/demandes/app/corbeille.py")
        cb = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(cb)
        get = get or arr
        pb, vu = [], []
        for app in ("radarr", "sonarr"):
            c, d = get(app, "/config/mediamanagement")
            if c != 200 or not isinstance(d, dict):
                pb.append("%s illisible" % app.capitalize())
                continue
            j = d.get("recycleBinCleanupDays")
            if not d.get("recycleBin"):
                pb.append("%s : pas de corbeille (suppression directe)" % app.capitalize())
            elif isinstance(j, int) and 0 < j < cb.JOURS:
                pb.append("%s vide sa corbeille après %d j, la page promet %d j" % (app.capitalize(), j, cb.JOURS))
            else:
                vu.append("%s %s" % (app.capitalize(), "jamais vidée" if not j else "%d j" % j))
        note("Cohérence", nom, not pb, "; ".join(pb) if pb else "%s (page : %d j)" % (", ".join(vu), cb.JOURS), grave=False)
        return pb
    except Exception as e:
        note("Cohérence", nom, False, "vérification impossible (%s)" % type(e).__name__, grave=False)
        return None


# ---------------------------------------------------------------- 3 sexies. épisodes mal rattachés, profils Bazarr (controles-episodes-profils-20261229)
CONTROLES_ARR = (("Épisodes rattachés au bon fichier (Sonarr)", "ecarts", ("episodes-rattachement.py",), ("--simuler",), ("--appliquer",)),
                 ("Profils Bazarr et langue des épisodes", "signales", ("bazarr-profil-audio.py", "--controler"), (), ("--ecrire",)))


def _lancer_json(args, delai=420):
    """Lance un contrôle voisin (lecture seule) ; -> dernière ligne de sa sortie, lue comme du JSON."""
    o = subprocess.run(["/usr/bin/python3", "-I"] + list(args), capture_output=True, text=True, timeout=delai)
    return json.loads(o.stdout.strip().splitlines()[-1])


def episodes_et_profils(appliquer=None, lancer=None):
    """Trous n° 4 et 6 de l'audit du 29/12, tous deux en LECTURE SEULE (GET ; ffprobe dans le conteneur Bazarr sur un échantillon local) et
    « à voir », jamais une anomalie : fichiers d'épisode rattachés à un autre épisode que celui de leur nom (scripts/episodes-rattachement.py)
    et séries dont le profil Bazarr contredit la langue réelle des épisodes (scripts/bazarr-profil-audio.py --controler). Rien n'est corrigé ;
    le détail est écrit dans /var/lib/media-controle/ (episodes-rattachement.md, profils-audio.md) seulement avec --appliquer. Ne lève jamais."""
    if appliquer is None:
        appliquer = sys.argv[1:2] == ["--appliquer"]
    for nom, champ, cmd, simuler, ecrire in CONTROLES_ARR:
        try:
            d = (lancer or _lancer_json)([PILE + "/scripts/" + cmd[0]] + list(cmd[1:]) + list(ecrire if appliquer else simuler) + ["--json"])
            if not isinstance(d, dict) or not isinstance(d.get(champ), int):
                cause = re.sub(r"[^A-Za-z]", "", str(d.get("erreur") or ""))[:30] if isinstance(d, dict) else ""
                note("Cohérence", nom, False, "vérification impossible (%s)" % (cause or "réponse illisible"), grave=False)
                continue
            # « alerte » : le contrôle voisin a lui-même un souci à dire (fichier d'exceptions des profils illisible), même sans rien à signaler
            note("Cohérence", nom, d[champ] == 0 and not d.get("alerte"), d.get("phrase") or "%d à voir" % d[champ], grave=False)
        except Exception as e:
            note("Cohérence", nom, False, "vérification impossible (%s)" % type(e).__name__, grave=False)


# ---------------------------------------------------------------- 3 bis. adresses servies par Tailscale (liens-tailscale-20261225)
PORTS_DU_TELEPHONE = {"8484": "la page", "3010": "le tableau", "2586": "les notifications"}   # liens envoyés sur le téléphone : toujours servis


def _tailscale(*a):
    """-> (code, sortie) de « tailscale … » (lecture seule) ; code 127 si le programme manque."""
    try:
        o = subprocess.run(["tailscale"] + list(a), capture_output=True, text=True, timeout=20)
        return o.returncode, o.stdout
    except FileNotFoundError:
        return 127, ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _sonder_adresse(schema, hote, port, ip, chemin):
    """-> code HTTP (0 : aucune réponse ou certificat refusé). Le nom est donné à curl (--resolve) : la station ne résout pas son propre nom."""
    o = sh("curl", "-s", "-o", "/dev/null", "-m", "8", "-w", "%{http_code}", "--resolve", "%s:%s:%s" % (hote, port, ip),
           "%s://%s:%s%s" % (schema, hote, port, chemin), delai=15).strip()
    return int(o) if o.isdigit() else 0


def adresses_tailscale(tailscale=_tailscale, sonder=_sonder_adresse, service=None, attente=3):
    """Chaque adresse de « tailscale serve status » répond-elle (HTTPS, certificat valide) ? Réponse 1xx à 4xx = le service est là ;
    0 ou 5xx, deux fois de suite = lien cassé. Tailscale arrêté exprès (« tailscale down », service arrêté) ou absent : rien n'est signalé."""
    nom = "Adresses par Tailscale"
    c, t = tailscale("status", "--json")
    try:
        etat = json.loads(t).get("BackendState") if t.strip() else None
    except ValueError:
        etat = None
    if c == 127:
        return note("Tailscale", nom, True, "Tailscale absent de cette machine : non vérifié", grave=False)
    if etat != "Running":
        actif = (service or (lambda: sh("systemctl", "is-active", "tailscaled").strip()))()
        if etat == "Stopped" or (not etat and actif == "inactive"):
            return note("Tailscale", nom, True, "Tailscale arrêté volontairement : non vérifié", grave=False)
        return note("Tailscale", nom, False, "Tailscale ne tourne pas normalement (%s, service %s) : liens du téléphone muets dehors" % (etat or "état illisible", actif or "?"))
    ip = tailscale("ip", "-4")[1].split()
    try:
        d = json.loads(tailscale("serve", "status", "--json")[1] or "{}")
    except ValueError:
        d = {}
    cibles = []
    for hp, w in (d.get("Web") or {}).items():
        hote, _, port = hp.rpartition(":")
        tcp = (d.get("TCP") or {}).get(port) or {}
        chemins = sorted((w or {}).get("Handlers") or {"/": {}})
        cibles.append(("http" if tcp.get("HTTP") and not tcp.get("HTTPS") else "https", hote, port, "/" if "/" in chemins else chemins[0]))
    if not ip or not cibles:
        return note("Tailscale", nom, False, "aucune adresse servie : liens du téléphone muets dehors")
    from concurrent.futures import ThreadPoolExecutor

    def bonne(c):
        return 0 < sonder(c[0], c[1], c[2], ip[0], c[3]) < 500
    with ThreadPoolExecutor(5) as ex:
        ko = [c for c, ok in zip(cibles, ex.map(bonne, cibles)) if not ok]
    if ko:                                             # deuxième essai : un service qui redémarre n'est pas un lien cassé
        time.sleep(attente)
        ko = [c for c in ko if not bonne(c)]
    manque = ["%s (port %s)" % (q, p) for p, q in PORTS_DU_TELEPHONE.items() if not any(c[0] == "https" and c[2] == p for c in cibles)]
    pb = (["sans réponse : port " + ", ".join(sorted((c[2] for c in ko), key=int))] if ko else []) + (["plus servis : " + ", ".join(manque)] if manque else [])
    note("Tailscale", nom, not pb, " ; ".join(pb) or "%d adresses répondent" % len(cibles))


# ---------------------------------------------------------------- 4. cohérence station <-> dépôt (audit de cohérence 22/12/2026)
def unites_rangees(rep):
    """correctif-20261226 : unités rangées dans un sous-dossier de scripts/ (fonctions/, intelligence/, push/, sorties/…) -> {nom relatif à
    /etc/systemd/system : [copies]}. La racine de scripts/ n'y est pas (elle prime) ; archives/ (unités retirées) et tests/ sont ignorés."""
    out = {}
    for rac, ds, fs in os.walk(rep):
        ds[:] = sorted(d for d in ds if not (rac == rep and (d in ("archives", "tests") or d.endswith(".d"))))
        if rac == rep:
            continue
        for f in fs:
            d = os.path.basename(rac)
            if f.endswith(".conf") and d.startswith("media-") and d.endswith(".d"):
                out.setdefault(d + "/" + f, []).append(os.path.join(rac, f))
            elif f.startswith("media-") and f.endswith((".service", ".timer", ".path", ".mount", ".socket")):
                out.setdefault(f, []).append(os.path.join(rac, f))
    return out


def ecarts_unites(etc, rep):
    """-> [écart] entre les unités posées (etc) et celles du dépôt (rep) : contenu différent, absente du dépôt, ou suivie et non installée."""
    ecarts, rangees = [], unites_rangees(rep)
    for f in sorted(glob.glob(etc + "/media-*.*") + glob.glob(etc + "/media-*.d/*") + glob.glob(etc + "/media.slice")):
        if os.path.islink(f) or not os.path.isfile(f) or not f.endswith((".service", ".timer", ".path", ".mount", ".socket", ".conf", ".slice")):
            continue
        rel = os.path.relpath(f, etc)
        g = os.path.join(rep, rel)
        copies = ([g] if os.path.exists(g) else []) + rangees.get(rel, [])     # toutes les copies du dépôt doivent être celles posées
        if not copies:
            ecarts.append(rel + " (absent de scripts/)")
            continue
        try:
            pose = open(f, "rb").read()
            if any(open(c, "rb").read() != pose for c in copies):
                ecarts.append(rel + " (différent)")
        except OSError:
            ecarts.append(rel + " (illisible)")
    noms = {os.path.basename(g) for g in glob.glob(rep + "/media-*.service") + glob.glob(rep + "/media-*.timer") + glob.glob(rep + "/media-*.path")}
    noms |= {n for n in rangees if n.endswith((".service", ".timer", ".path"))}
    return ecarts + [n + " (non installée)" for n in sorted(noms) if not os.path.exists(os.path.join(etc, n))]


def coherence():
    """Écarts qui reviennent d'eux-mêmes si on n'y prend garde : unités /etc différentes du dépôt, minuterie à date fixe échue, fichiers suivis oubliés."""
    # a. fichiers d'unité media-* de /etc/systemd/system identiques à ceux de scripts/, sous-dossiers compris (unités et drop-ins .d)
    etc, rep = "/etc/systemd/system", PILE + "/scripts"
    ecarts = ecarts_unites(etc, rep)
    note("Cohérence", "Unités /etc/systemd/system = scripts/", not ecarts, ("; ".join(ecarts[:6]) + (" … +%d" % (len(ecarts) - 6) if len(ecarts) > 6 else "")) if ecarts else "identiques")
    # b. minuterie à date fixe (OnCalendar=AAAA-MM-JJ …, sans joker) dont TOUTES les dates sont passées et qui est encore active
    echues = []
    for t in sorted(glob.glob(etc + "/media-*.timer")):
        dates = []
        for l in open(t, encoding="utf-8", errors="replace"):
            m = re.match(r"\s*OnCalendar\s*=\s*(\d{4}-\d\d-\d\d)(?:[ T](\d\d:\d\d(?::\d\d)?))?\s*$", l)
            if m:
                dates.append(datetime.datetime.strptime(m.group(1) + " " + (m.group(2) or "00:00:00")[:8].ljust(8, "0")[:5], "%Y-%m-%d %H:%M"))
        if dates and max(dates) < datetime.datetime.now() and sh("systemctl", "is-enabled", os.path.basename(t)).strip() == "enabled":
            echues.append("%s (dernière date %s)" % (os.path.basename(t), max(dates).strftime("%d/%m %H:%M")))
    note("Cohérence", "Minuteries à date fixe échues", not echues, ", ".join(echues) + " : à désactiver et archiver" if echues else "aucune")
    liens_compat()
    # c. fichiers suivis par git, modifiés depuis plus de 48 h et jamais commités (signalé, pas bloquant)
    env_git = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        out = subprocess.run(["git", "-C", PILE, "status", "--porcelain", "-uno"], capture_output=True, text=True, timeout=60, env=env_git).stdout
    except Exception:
        out = None
    if out is None:
        note("Cohérence", "Fichiers suivis modifiés depuis > 48 h sans commit", False, "git status impossible", grave=False)
    else:
        vieux = []
        for l in out.splitlines():
            chemin = l[3:].strip().strip('"')
            try:
                if time.time() - os.path.getmtime(os.path.join(PILE, chemin)) > 48 * 3600:
                    vieux.append(chemin)
            except OSError:
                pass
        note("Cohérence", "Fichiers suivis modifiés depuis > 48 h sans commit", not vieux,
             "%d fichier(s) : %s%s" % (len(vieux), ", ".join(vieux[:4]), " …" if len(vieux) > 4 else "") if vieux else "aucun", grave=False)


LIENS_COMPAT = (("/data/library", "/srv/media/library"), (PILE + "/config/samba/library", "/srv-media"))
TMPFILES_COMPAT = ("/etc/tmpfiles.d/media-liens-compat.conf", PILE + "/scripts/media-liens-compat.tmpfiles.conf")


def liens_compat(series=None, table=None):
    """socle-20261224 (constat 3) : liens de compatibilité du déplacement vers le WD, et séries du Trident devenues des liens.
    Lecture seule (readlink, stat ; aucun contenu de dossier lu).
    chemins-conteneur-hote-20261229 : deux lignes. « Lien /data/library de la station » est « à voir », jamais une anomalie : les
    conteneurs, Samba et Kodi ne passent pas par lui, seuls des scripts de la station qui lisent encore un chemin de conteneur tel quel
    en dépendent (recréé par scripts/liens-compat.sh --appliquer, déclaré dans tmpfiles.d). La ligne d'origine garde ce qui casse la
    lecture : le lien de Samba, et une série en lien dont la cible n'existe pas. Cette cible est suivie par lib_commun.chemin_reel
    (montages de compose.yaml) : elle n'est plus dite morte parce que /data/library manque sur la station.
    table : [(conteneur, station)] à la place de celle de compose.yaml (essais)."""
    def lu(l):
        try:
            return os.readlink(l)
        except OSError:
            return None

    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lib_commun as lc
        table = lc.montages_compose() if table is None else table
        reel = lambda p: lc.chemin_reel(p, table=table)
    except Exception:
        table, reel = [], os.path.realpath
    (hote, cible_hote), (samba, cible_samba) = LIENS_COMPAT
    avoir = []
    c = lu(hote)
    if c != cible_hote:
        avoir.append("%s %s ; le recréer : scripts/liens-compat.sh --appliquer" % (hote, "absent" if c is None else "-> %s (attendu %s)" % (c, cible_hote)))
    inst, rep = TMPFILES_COMPAT
    try:
        if open(inst, "rb").read() != open(rep, "rb").read():
            avoir.append("%s différent du dépôt" % inst)
    except OSError:
        avoir.append("%s non installé (scripts/liens-compat.sh --appliquer)" % inst)
    if not any(h == cible_hote for _, h in table):
        avoir.append("montage de %s introuvable dans compose.yaml : sans le lien, plus aucune traduction" % cible_hote)
    note("Cohérence", "Lien /data/library de la station (chemins des conteneurs)", not avoir,
         "; ".join(avoir)[:200] if avoir else "présent et déclaré (tmpfiles.d) ; compose.yaml donne la même traduction", grave=False)
    pb = []
    c = lu(samba)
    if c != cible_samba:
        pb.append("%s %s" % (samba, "absent" if c is None else "-> %s (attendu %s)" % (c, cible_samba)))
    racine = series or "/srv/media/trident/Séries"
    n, morts = 0, []
    if os.path.ismount("/srv/media/trident") or series:
        try:
            noms = os.listdir(racine)
        except OSError:
            noms = []
        for nom in noms:
            p = os.path.join(racine, nom)
            if os.path.islink(p):
                n += 1
                if not os.path.isdir(reel(p)):
                    morts.append(nom)
    if morts:
        pb.append("lien(s) de série mort(s) : " + ", ".join(sorted(morts)[:4]))
    note("Cohérence", "Liens de compatibilité (déplacement WD)", not pb,
         "; ".join(pb)[:200] if pb else "samba/library présent ; %d série(s) du Trident en lien, toutes résolues" % n)


def lecture_telephone():
    """pwa-vlc-20261222 : échecs de lecture sur le téléphone (VLC, Infuse, liens de streaming) des dernières 24 h, par cause, d'après le
    journal de config/demandes/app/vlc.py (lecture seule). « À voir » (jamais grave) dès qu'il y a un échec : la cause est dite en clair."""
    j = PILE + "/config/demandes/data/mobile/lectures.jsonl"
    if not os.path.exists(j):
        note("Téléphone", "Lecture VLC / Infuse (24 h)", True, "aucun essai noté", grave=False)
        return
    o = subprocess.run(["/usr/bin/python3", "-I", PILE + "/config/demandes/app/vlc.py", "--bilan", j, "24"], capture_output=True, text=True, timeout=60)
    b = json.loads(o.stdout)
    note("Téléphone", "Lecture VLC / Infuse (24 h)", b["echecs"] == 0, "%d lecture(s) reçue(s), %d échec(s)%s ; redémarrages de la page : %d" % (
        b["lectures_ok"], b["echecs"], " (" + b["resume"] + ")" if b.get("resume") else "", b["redemarrages"]), grave=False)


def calendrier():
    """bilan-matin-20261223 : collision nouvelle entre minuteries (scripts/calendrier-automatismes.py --verifier, lecture seule) : « à voir »."""
    try:
        o = subprocess.run(["/usr/bin/python3", "-I", PILE + "/scripts/calendrier-automatismes.py", "--verifier", "--json"], capture_output=True, text=True, timeout=120)
        d = json.loads(o.stdout.strip().splitlines()[-1])
    except Exception as e:
        note("Cohérence", "Calendrier des minuteries", False, "vérification impossible (%s)" % type(e).__name__, grave=False)
        return
    r = d.get("retards") or []         # automatismes-20261226 : une minuterie arrêtée ou bloquée ne produit aucun échec, donc aucune alerte
    note("Cohérence", "Minuteries en retard", not r, "; ".join(r[:4]) if r else "aucune")
    n = d.get("nouvelles") or []
    note("Cohérence", "Calendrier des minuteries", not n, ("%d collision(s) nouvelle(s) : %s ; voir plan/CALENDRIER-AUTOMATISMES-20261223.md" % (len(n), "; ".join(n[:3])))
         if n else "%d collision(s) connue(s), aucune nouvelle (référence du %s)" % (d.get("total", 0), d.get("reference") or "—"), grave=False)


# ---------------------------------------------------------------- 6. automatismes muets (vague3-20261226, lot 2 ; audit B, confort 10)
SAUTEES_ETAT = ETAT + "/sautees.json"
SAUTEES_ATTENDUES = ("media-vus.service",)   # sa condition (« rien de neuf sur la box ») la saute presque toujours : c'est son rôle
SAUTEES_FOIS, SAUTEES_DUREE_S = 3, 48 * 3600  # sautée à 3 passages distincts au moins, et depuis 48 h au moins


def lire_unites(texte):
    """Sortie de « systemctl show U1 U2 … -p Id -p ConditionResult -p ConditionTimestamp -p ExecCondition » -> [dict], une par unité."""
    out, u = [], {}
    for l in texte.splitlines() + [""]:
        if not l.strip():
            if u.get("Id"):
                out.append(u)
            u = {}
        elif "=" in l:
            k, v = l.split("=", 1)
            u[k] = v
    return out


def unites_service():
    noms = [n for n in sh("systemctl", "list-units", "media-*", "prive-*", "--all", "--type=service", "--no-legend", "--plain", delai=30).split()
            if n.endswith(".service") and not n.startswith("media-notifier-echec@")]
    if not noms:
        return []
    return lire_unites(sh("systemctl", "show", *noms, "-p", "Id", "-p", "ConditionResult", "-p", "ConditionTimestamp", "-p", "ExecCondition", delai=60))


def taches_sautees(unites, avant, maintenant, box_absente=False):
    """Une unité dont la condition (ExecCondition=, Condition…=) est fausse ne produit ni échec ni alerte : elle est invisible.
    -> (signalées [(unité, passages, depuis)], nouvel état). État : {unité: {"depuis": t, "vus": [horodatages de condition]}} ; une unité
    vue avec sa condition vraie en sort. Jamais signalées : SAUTEES_ATTENDUES, et pendant la pause d'absence de la box, les unités
    sautées par box-absence-condition.sh (c'est le but de la pause)."""
    etat, sig = {}, []
    for u in unites:
        nom, quand = u.get("Id", ""), u.get("ConditionTimestamp", "")
        if not quand or u.get("ConditionResult") != "no":       # jamais lancée depuis le démarrage, ou condition vraie au dernier passage
            continue
        e = dict(avant.get(nom) or {"depuis": maintenant, "vus": []})
        e["vus"] = (list(e.get("vus") or []) + ([quand] if quand not in (e.get("vus") or []) else []))[-10:]
        etat[nom] = e
        if nom in SAUTEES_ATTENDUES or (box_absente and "box-absence-condition" in u.get("ExecCondition", "")):
            continue
        if len(e["vus"]) >= SAUTEES_FOIS and maintenant - e["depuis"] >= SAUTEES_DUREE_S:
            sig.append((nom, len(e["vus"]), e["depuis"]))
    return sig, etat


def automatismes_sautes(unites=None, ecrire=None, maintenant=None):
    """Note « Unités toujours sautées par leur condition » (grave : une tâche qui ne tourne jamais ; non urgente pour la politique,
    nom en « Unités … » de lib_commun.CONTROLES_NON_URGENTS : sujet de la nuit, repris au bilan). Ne lève jamais (sinon le nom de la
    fonction, inconnu de la politique, ferait sonner le téléphone)."""
    try:
        return _automatismes_sautes(unites, ecrire, maintenant)
    except Exception as e:
        note("Cohérence", "Unités toujours sautées par leur condition", False, "vérification impossible (%s)" % type(e).__name__, grave=False)
        return None


def _automatismes_sautes(unites=None, ecrire=None, maintenant=None):
    ecrire = (len(sys.argv) > 1 and sys.argv[1] == "--appliquer") if ecrire is None else ecrire
    maintenant = maintenant or time.time()
    try:
        avant = json.load(open(SAUTEES_ETAT, encoding="utf-8"))
    except (OSError, ValueError):
        avant = {}
    try:
        sys.path.insert(0, PILE + "/scripts")
        import lib_commun as lc
        pause = lc.box_absente()
    except Exception:
        pause = False
    sig, etat = taches_sautees(unites_service() if unites is None else unites, avant, maintenant, pause)
    if ecrire:
        os.makedirs(ETAT, exist_ok=True)
        with open(SAUTEES_ETAT + ".tmp", "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False, indent=1)
        os.replace(SAUTEES_ETAT + ".tmp", SAUTEES_ETAT)
    attendues = sorted(n for n in etat if n not in {x[0] for x in sig})
    note("Cohérence", "Unités toujours sautées par leur condition", not sig,
         "; ".join("%s (sautée à %d passages depuis le %s)" % (n.replace(".service", ""), k, time.strftime("%d/%m %H:%M", time.localtime(d))) for n, k, d in sig[:5])
         + (" … +%d" % (len(sig) - 5) if len(sig) > 5 else "") if sig else
         "aucune" + (" (sautée%s pour l'instant : %s)" % ("s" if len(attendues) > 1 else "", ", ".join(n.replace(".service", "") for n in attendues[:4])) if attendues else ""))
    return sig


CACHE_NTFY = PILE + "/config/ntfy/cache.db"
SUJET_ESSAI = "media-essai"
# un message parti d'un banc d'essai : chemin de travail d'un banc (/run/media-tests-nuit/…, /tmp/…-banc…, /run/…banc…) ou titre d'essai
MARQUES_ESSAI = r"/run/media-tests-nuit|media-tests-nuit/travail|/(?:run|tmp|dev/shm)/[\w.-]*banc|rapatriement-banc|\[essai"


def essais_muets(base=CACHE_NTFY, maintenant=None, fenetre_s=24 * 3600):
    """Aucun message d'un essai (banc de nuit, banc d'un chantier) ne doit arriver sur un vrai sujet : ils vont sur media-essai.
    Lecture seule de la base de ntfy. -> nombre de messages fautifs (None si illisible)."""
    maintenant = maintenant or time.time()
    try:
        con = sqlite3.connect("file:%s?mode=ro" % base, uri=True, timeout=10)
        rows = con.execute("SELECT topic, time, title, message FROM messages WHERE time > ? AND topic != ? ORDER BY time",
                           (int(maintenant - fenetre_s), SUJET_ESSAI)).fetchall()
        con.close()
    except Exception as e:
        note("Cohérence", "Essais muets (24 h)", False, "base des notifications illisible (%s)" % type(e).__name__, grave=False)
        return None
    bruit = [r for r in rows if re.search(MARQUES_ESSAI, "%s %s" % (r[2], r[3]))]
    if bruit:
        der = bruit[-1]
        det = "%d message(s) d'essai sur un vrai sujet, dernier « %s » le %s sur %s" % (len(bruit), der[2][:60], time.strftime("%d/%m %H:%M", time.localtime(der[1])), der[0])
    else:
        det = "aucun message d'essai sur un vrai sujet"
    note("Cohérence", "Essais muets (24 h)", not bruit, det, grave=False)
    return len(bruit)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--simuler"
    t0 = time.time()
    for f in (pages, chaine, environnement, adresses_tailscale, coherence, lecture_telephone, calendrier, automatismes_sautes, essais_muets,
              secrets_journaux, corbeille_arr, fournisseurs_bazarr, definitions_prowlarr, episodes_et_profils):   # episodes_et_profils : controles-episodes-profils-20261229 ; definitions_prowlarr : audit-arr-20261229 ; lecture_telephone : pwa-vlc-20261222 ; calendrier : bilan-matin-20261223 ; sautes, essais : vague3-20261226 ; les deux derniers : audits-20261227
        try:
            f()
        except Exception as e:
            note("Contrôle", f.__name__, False, "erreur interne du contrôle (%s)" % type(e).__name__)
    anomalies = [r for r in R if not r["ok"] and r["grave"]]
    avoir = [r for r in R if not r["ok"] and not r["grave"]]
    res = {"quand": int(time.time()), "quand_fr": time.strftime("%d/%m/%Y %H:%M"), "duree_s": round(time.time() - t0, 1),
           "total": len(R), "anomalies": len(anomalies), "a_voir": len(avoir), "controles": R}
    for r in R:
        print("%s  %-14s %-45s %s" % ("OK " if r["ok"] else ("KO " if r["grave"] else "VOIR"), r["groupe"], r["nom"], r["detail"]))
    print("=> %d contrôles, %d anomalie(s), %d à voir, %.0f s" % (len(R), len(anomalies), len(avoir), res["duree_s"]))
    if mode != "--appliquer":
        print("(simulation : rien écrit, aucune notification)")
        return 0
    os.makedirs(ETAT, exist_ok=True)
    tmp = ETAT + "/dernier.json.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT + "/dernier.json")
    envoi_ok = True
    if anomalies:
        msg = "\n".join("• %s : %s" % (r["nom"], r["detail"]) for r in anomalies[:8]) + ("\n… et %d autre(s)" % (len(anomalies) - 8) if len(anomalies) > 8 else "")
        # 2e passe homepage-ntfy-20261222 : lib_commun.ntfy (titre harmonisé, priorité 4 = anomalie grave, lien vers la tuile Santé de Homepage)
        sys.path.insert(0, PILE + "/scripts")
        import lib_commun as lc
        # bilan-matin-20261223 : la nuit, seule une panne qui empêche de regarder (pages, chaîne, lecture, sécurité, espace disque, conteneurs)
        # est poussée ; le reste (unités, cohérence, verrous, budgets) part sur le sujet media-nuit et revient dans le bilan du matin (07:30).
        urgent = any(r["groupe"] in ("Pages", "Chaîne", "Lecture", "Sécurité") or r["nom"].startswith(("Espace", "Conteneurs")) for r in anomalies)
        try:
            import nuit_calme
            sujet = nuit_calme.sujet(urgent)
        except Exception:
            sujet = None
        envoi_ok = lc.ntfy("Contrôle de la nuit : %d point(s) à voir" % len(anomalies), msg, 4, topic=sujet)
        print("ntfy :", "envoyé" if envoi_ok else "échec de l'envoi")
    sh("/usr/bin/python3", "-I", PILE + "/scripts/homepage-etat.py", "--appliquer")
    if not envoi_ok:
        # audits-20261227 (M8) : anomalies non annoncées -> échec de l'unité, donc OnFailure (media-notifier) et le bilan du matin.
        # Sortie d'erreur : seule gardée au journal (60-journal-erreurs-socle-20261224.conf). Sans anomalie : 0, comme avant.
        print("contrôle de la nuit : %d anomalie(s), notification non partie" % len(anomalies), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
