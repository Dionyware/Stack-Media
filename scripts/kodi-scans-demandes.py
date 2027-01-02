#!/usr/bin/env python3
"""kodi-scans-demandes.py : lecteur des demandes de scan Kodi ciblé (kodi-scans-demandes-20261230). Tourne sur la STATION, parle à la box
par JSON-RPC. Fonctionnement, pose et retour : plan/kodi-scans-demandes-20261230/FONCTIONNEMENT.md.

Émetteurs : disques-evenements.py (disque branché ou revenu) et rattachement-corriger.py (épisodes réimportés).
Demande (format v1), <SCANS>/<id>.json, 50 dossiers au plus :
  {"v":1,"id","motif":"retour"|"ajout","disque","montage","cree":<époque>,"dossiers":[{"genre":"tv"|"movie","kodi":"smb://…/","local":"/…/"}]}
Réponse, <SCANS>/<id>.resultat.json (fichier temporaire, fsync, renommage, fsync du dossier) :
  {"v":1,"id","resultat":"fait"|"reporte"|"refus","raison","le":<époque>,"complet":bool,"dossiers":[détail par dossier]}
  « fait » et « refus » sont définitifs (jamais rejoués) ; « reporte » sert aussi de repère d'avancement : les dossiers déjà faits n'y sont
  pas refaits au passage suivant.

Garde-fous :
  - rien de 02:30 (compris) à 04:45 (exclu) : ni lecture de la file, ni écriture, ni appel à la box ; aucun dossier commencé si son attente
    maximale peut entrer dans cette plage ;
  - KODI-VERROU pris (kodi_verrou) et rendu ; aucune lecture (pause comprise), box au repos depuis 2 min, aucune analyse déjà en cours,
    revérifiés avant CHAQUE dossier ; box muette ou réponse illisible = occupée ;
  - montage du disque ET dossier demandé présents, montés, non vides ; sinon reporté (jamais un refus avant 7 jours) ;
    liaison de vitrine en lecture seule (disque en quarantaine) : reporté aussi ;
  - VideoLibrary.Scan d'UN dossier de titre à la fois, jamais une racine ; jamais VideoLibrary.Clean, aucune fiche retirée ni modifiée : les
    fiches dont le fichier n'existe plus sont seulement listées, avec l'état (vu, reprise, note) à reporter plus tard ;
  - un seul passage à la fois (flock) ; durée d'un passage bornée (BUDGET_S), le reste au passage suivant.

usage : kodi-scans-demandes.py [--simuler | --appliquer | --etat]
  --simuler (défaut) : dit ce qui serait fait ; n'écrit rien, ne prend aucun verrou, ne lance aucun scan (la box n'est que lue) ;
  --etat : demandes et réponses, d'après les fichiers seulement (la box n'est pas appelée).
Code 0 : traité, reporté ou rien à faire ; 1 : un refus ou un dossier en échec NOUVEAU dans ce passage, ou erreur ; 2 : usage.
Variables d'essai : KODI_SCANS_DOSSIER, KODI_SCANS_VERROU, KODI_VERROU_CHEMIN, KODI_RPC_HOTE,
KODI_SCANS_MOUNTINFO, MEDIA_MOUNTINFO, MEDIA_STACK_RACINE."""
import fcntl, importlib.util, json, os, re, stat, sys, tempfile, time
sys.dont_write_bytecode = True                            # --simuler n'écrit rien, pas même un .pyc
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc
import kodi_verrou as kv
import verrous

SCANS = os.environ.get("KODI_SCANS_DOSSIER", "/var/lib/media-disques/scans-kodi")
ANCIENS = "anciens"                                       # sous-dossier de SCANS : réponses de plus de 30 jours, avec leur demande
# Hors de SCANS : fermer un fichier ouvert en écriture dans SCANS réveillerait l'unité .path à chaque passage, sans fin.
PASSAGE = os.environ.get("KODI_SCANS_VERROU", "/run/media-kodi-scans/passage.verrou")
# Options de montage lues chez l'HÔTE (processus 1) : sous ProtectSystem=strict, /proc/self/mountinfo dit TOUT en lecture seule.
MONTAGES_HOTE = os.environ.get("KODI_SCANS_MOUNTINFO", "/proc/1/mountinfo")
SUFFIXE = ".resultat.json"
CHAMPS = {"v", "id", "motif", "disque", "montage", "cree", "dossiers"}
CHAMPS_DOSSIER = {"genre", "kodi", "local"}
MOTIFS, GENRES = ("retour", "ajout"), ("tv", "movie")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
DOSSIERS_MAX = 50
TAILLE_MAX = 256 * 1024                                   # demande ; 50 dossiers aux chemins longs tiennent largement dedans
TAILLE_RESULTAT = 16 * 1024 * 1024
AGE_MAX_S = 7 * 86400
AVANCE_MAX_S = 3600                                       # « cree » dans le futur : écart d'horloge toléré
RANGER_S = 30 * 86400
NUIT = ((2, 30), (4, 45))                                 # 02:30 compris, 04:45 exclu
REPOS_S = 120
ATTENTE_SCAN_S = 180                                      # comme kodi-biblio-file.attendre_scan
MARGE_NUIT_S = ATTENTE_SCAN_S + 60                        # un dossier commencé doit pouvoir finir avant 02:30
BUDGET_S = 15 * 60                                        # aucun dossier commencé après ; KODI-VERROU tenu > 60 min = alerte (verrous.py)
ESSAIS_MAX = 3
TERMINES = ("fait", "incomplet", "echec")                 # états définitifs d'un dossier
VIDEOS = (".mkv", ".mp4", ".avi", ".m4v", ".m2ts", ".ts", ".iso", ".wmv", ".mov", ".mpg", ".mpeg", ".webm", ".flv", ".strm")
BONUS = re.compile(r"(?:^|[-._ ])(?:trailer|sample)$|-(?:featurette|behindthescenes|deleted|deletedscene|interview|scene|short|extra|other|bonus)$", re.I)
DOSSIERS_IGNORES = {"extras", "featurettes", "sample", "samples", "trailers", "bdmv", "video_ts"}   # pas de fiche par fichier attendue
_BIBLIO = None


class Report(Exception):
    """Pas maintenant : tout ce qui reste attend le passage suivant."""


def log(m):
    print(m, flush=True)


def maintenant():
    return time.time()


def horloge():
    return time.monotonic()


def dormir(s):
    time.sleep(s)


def biblio():
    """kodi-biblio-file.py, méthode de référence : tables de chemins, rpc, fiches, cle, existe, relire_parent. Chargé au premier besoin."""
    global _BIBLIO
    if _BIBLIO is None:
        sp = importlib.util.spec_from_file_location("kodi_biblio_file", os.path.join(ICI, "kodi-biblio-file.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        _BIBLIO = m
    return _BIBLIO


def rpc(methode, params=None, timeout=60):
    return biblio().rpc(methode, params, timeout)


def nuit(t):
    h = time.localtime(t)
    return NUIT[0] <= (h.tm_hour, h.tm_min) < NUIT[1]


# ------------------------------------------------------------------------------------------------------------------- fichiers
def lire_borne(f, limite):
    """Texte d'un fichier ordinaire (jamais un lien, un tube…), ou ValueError / OSError. Un octet de trop suffit à refuser."""
    fd = os.open(f, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as h:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("pas un fichier ordinaire")
        b = h.read(limite + 1)
    if len(b) > limite:
        raise ValueError("fichier trop gros (plus de %d Kio)" % (limite // 1024))
    return b.decode("utf-8")


def ecrire_atomique(f, donnees):
    d = os.path.dirname(f)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(f) + ".", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            h.write(json.dumps(donnees, ensure_ascii=False, indent=1) + "\n")
            h.flush()
            os.fchmod(h.fileno(), 0o644)
            os.fsync(h.fileno())
        os.replace(tmp, f)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    fsync_dossier(d)


def fsync_dossier(d):
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def chemin_resultat(ident):
    return os.path.join(SCANS, ident + SUFFIXE)


def lire_resultat(ident):
    """-> None (pas de réponse), dict (réponse connue) ou False (illisible : la demande n'est alors pas rejouée, on ne sait pas si elle est faite)."""
    f = chemin_resultat(ident)
    if not os.path.lexists(f):
        return None
    try:
        r = json.loads(lire_borne(f, TAILLE_RESULTAT))
    except (OSError, ValueError, RecursionError):
        return False
    return r if isinstance(r, dict) and r.get("resultat") in ("fait", "reporte", "refus") and isinstance(r.get("dossiers"), list) else False


def definitif(r):
    return isinstance(r, dict) and r["resultat"] in ("fait", "refus")


def noms_demandes():
    try:
        noms = os.listdir(SCANS)
    except FileNotFoundError:
        return []
    out = []
    for n in sorted(n[:-5] for n in noms if n.endswith(".json") and not n.endswith(SUFFIXE) and not n.startswith(".")):
        if len(os.fsencode(n)) > 200 or not encodable(n):     # aucune réponse ne pourrait porter ce nom
            print("fichier ignoré, nom inutilisable : %s" % ascii(n)[:120], file=sys.stderr, flush=True)
        else:
            out.append(n)
    return out


def encodable(texte):
    try:
        texte.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False


def deposer(d, resultat, raison, dossiers, complet=None):
    """Écrit la réponse, sauf si elle dit déjà la même chose (l'unité .path surveille ce dossier : une réécriture à l'identique la réveillerait)."""
    r = {"v": 1, "id": d["id"], "resultat": resultat, "raison": raison, "dossiers": dossiers}
    if complet is not None:
        r["complet"] = complet
    avant = d.get("reponse")
    if isinstance(avant, dict) and {k: v for k, v in avant.items() if k != "le"} == r:
        return
    r["le"] = int(maintenant())
    ecrire_atomique(chemin_resultat(d["id"]), r)
    d["reponse"] = json.loads(json.dumps(r))


# --------------------------------------------------------------------------------------------------------- validation d'une demande
def racines():
    """[(genre, chemin Kodi, chemin station)] des dossiers qui contiennent les titres : ARR_KODI et KODI_LOCAL de kodi-biblio-file.py, puis
    les disques de la vitrine (lib_commun.correspondances_vitrine). Rien n'est inventé ici."""
    B, out = biblio(), []
    for _, k in B.ARR_KODI:
        genre = {"movies": "movie", "films": "movie", "tv": "tv", "series": "tv"}.get(k.rstrip("/").rsplit("/", 1)[-1])
        loc = [(p, h) for p, h in B.KODI_LOCAL if k.startswith(p)]
        if genre and loc:
            p, h = max(loc, key=lambda x: len(x[0]))
            out.append((genre, k, h + k[len(p):]))
    for c in lc.correspondances_vitrine(station=B.STATION):
        if c["kodi"]:
            out.append(("movie" if c["genre"] == "films" else "tv", c["kodi"], c["hote"]))
    return out


def _chemin_sur(p, debut):
    """Raison du refus d'un chemin écrit, ou "". « .. » est cherché comme élément du chemin : un titre peut finir par des points."""
    if not isinstance(p, str) or not p.startswith(debut) or len(p) > 4096:
        return "chemin invalide"
    if any(ord(c) < 32 or ord(c) == 127 for c in p) or not encodable(p):
        return "caractère interdit dans un chemin"
    els = p[len(debut):].rstrip("/").split("/")
    if ".." in els:
        return "« .. » dans un chemin"
    return "chemin non normalisé" if any(e in ("", ".") for e in els) else ""


def juger_dossier(x, R):
    """-> ("ok", "") | ("refus", raison) | ("reporte", raison). Contrôle d'un dossier de la demande : champs, chemins, correspondance, liens."""
    if not isinstance(x, dict):
        return "refus", "dossier qui n'est pas un objet"
    if set(x) != CHAMPS_DOSSIER:
        return "refus", "champ inconnu dans un dossier" if set(x) - CHAMPS_DOSSIER else "champ manquant dans un dossier"
    if x["genre"] not in GENRES:
        return "refus", "genre inconnu"
    for p, debut in ((x["kodi"], "smb://"), (x["local"], "/")):
        r = _chemin_sur(p, debut) or ("" if p.endswith("/") else "chemin de dossier sans « / » final")
        if r:
            return "refus", r
    local = x["local"]
    trouve = next((r for r in sorted(R, key=lambda r: -len(r[2])) if local.startswith(r[2])), None)
    if trouve is None:
        m = re.match(re.escape(lc.VITRINE.rstrip("/")) + r"/(films|series)/[^/]+/[^/]+/$", local)
        if m and m.group(1) == ("films" if x["genre"] == "movie" else "series"):
            return "reporte", "disque de la vitrine pas encore connu (point, volume ou partage Samba absent)"
        return "refus", "chemin hors des racines connues"
    genre, kodi, racine = trouve
    reste = local[len(racine):]
    if genre != x["genre"]:
        return "refus", "genre différent de celui de la racine"
    if reste.count("/") != 1:
        return "refus", "un seul dossier de titre est attendu, ni une racine ni un sous-dossier"
    if x["kodi"] != kodi + reste:
        return "refus", "le chemin Kodi ne correspond pas au chemin local"
    if lc.chemins_suivis(local)[1]:
        return "reporte", "lien illisible, boucle de liens ou accès refusé"
    if not dans_racines(lc.chemin_reel(local), R):
        return "refus", "lien qui sort des racines connues"
    return "ok", ""


def dans_racines(reel, R):
    return any(lc._sous(reel, r) for _, _, h in R for r in (h.rstrip("/"), os.path.realpath(h)))


def valider(ident, texte, t, R):
    """-> (demande ou None, raison du refus ou "", détail par dossier). Les raisons ne recopient jamais le contenu de la demande."""
    try:
        d = json.loads(texte)
    except (ValueError, RecursionError):
        return None, "JSON illisible", []
    if not isinstance(d, dict):
        return None, "la demande n'est pas un objet", []
    if type(d.get("v")) is not int or d["v"] != 1:
        return None, "version inconnue", []
    if set(d) - CHAMPS:
        return None, "champ inconnu", []
    if CHAMPS - set(d):
        return None, "champ manquant : " + ", ".join(sorted(CHAMPS - set(d))), []
    if d["id"] != ident:
        return None, "id différent du nom du fichier", []
    if d["motif"] not in MOTIFS:
        return None, "motif inconnu", []
    if not isinstance(d["disque"], str) or not d["disque"] or len(d["disque"]) > 200:
        return None, "disque invalide", []
    if d["montage"] != "/":                              # « / » : l'émetteur n'a pas trouvé le disque monté ; le dossier demandé tranchera
        r = _chemin_sur(d["montage"], "/")
        if r:
            return None, "montage : " + r, []
    if type(d["cree"]) is not int or d["cree"] <= 0 or d["cree"] > t + AVANCE_MAX_S:
        return None, "date de création invalide", []
    if not isinstance(d["dossiers"], list) or not d["dossiers"]:
        return None, "aucun dossier", []
    if len(d["dossiers"]) > DOSSIERS_MAX:
        return None, "plus de %d dossiers" % DOSSIERS_MAX, []
    juges = [juger_dossier(x, R) for x in d["dossiers"]]
    refus = [(i, r) for i, (e, r) in enumerate(juges) if e == "refus"]
    if refus:
        return None, "dossier %d : %s" % (refus[0][0] + 1, refus[0][1]), \
            [{"rang": i + 1, "etat": "refus" if e == "refus" else "non traité", "raison": r} for i, (e, r) in enumerate(juges)]
    if t - d["cree"] > AGE_MAX_S:
        return d, "demande de plus de 7 jours", []
    return d, "", []


# ---------------------------------------------------------------------------------------------------------------- disque et box
def montage_absent(point):
    """Raison pour laquelle le montage du disque n'est pas utilisable maintenant, ou ""."""
    p = os.path.normpath(point)
    m = lc.points_montes()
    if m is None or p not in m:
        return "disque absent : son montage n'est pas monté"
    try:
        if not os.listdir(p):
            return "disque absent : son montage est vide"
    except OSError:
        return "disque illisible"
    return "disque absent : un de ses montages manque" if lc.montage_absent(p, frais=True) else ""


def vitrine_lecture_seule(local):
    """Raison du report si le dossier (tel qu'écrit, ou là où mène son lien) est sous une liaison de vitrine en lecture seule : le disque est
    en quarantaine (disques-evenements.py). Table des montages de l'hôte illisible : doute, donc report."""
    chemins = [os.path.normpath(local), lc.chemin_reel(local)]
    points = [p for _, _, p in lc.points_vitrine() if any(lc._sous(c, p) for c in chemins)]
    if not points:
        return ""
    ro = {}
    try:
        with open(MONTAGES_HOTE, encoding="utf-8", errors="replace") as h:
            for l in h:
                c = l.split()
                if len(c) > 9 and "-" in c:               # point, options du montage ; après « - » : type, source, options du système de fichiers
                    p = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), c[4])
                    ro[p] = "ro" in c[5].split(",") or "ro" in c[-1].split(",")      # dernier montage posé sur ce point = celui qui se voit
    except OSError:
        return "options de montage de la vitrine illisibles"
    if any(p not in ro for p in points):
        return "disque absent : vitrine non liée"
    return "vitrine en lecture seule (disque en quarantaine)" if any(ro[p] for p in points) else ""


def dossier_absent(local):
    """Raison pour laquelle ce dossier ne peut pas être analysé maintenant (disque absent ou en quarantaine, dossier absent ou vide), ou ""."""
    if lc.montage_absent(local, frais=True):
        return "disque absent : le montage qui porte ce dossier manque ou est vide"
    try:
        if not os.listdir(lc.chemin_reel(local)):
            return "dossier vide"
    except OSError:
        return "dossier absent ou illisible"
    return vitrine_lecture_seule(local)


def box_occupee():
    """Raison pour laquelle la box ne peut pas être sollicitée, ou "". Seules des réponses explicites valent « libre »."""
    if lc.box_absente():
        return "box en pause d'absence"
    B = biblio()
    if not B.HOTE:
        for h in lc.kodi_hotes():
            B.HOTE = h
            try:
                rpc("JSONRPC.Ping", timeout=8)
                break
            except Exception:
                B.HOTE = None
        if not B.HOTE:
            return "Kodi ne répond pas"
    repos = "System.IdleTime(%d)" % REPOS_S
    try:
        lecteurs = rpc("Player.GetActivePlayers", timeout=10)
        if lecteurs != []:
            return "lecture en cours" if isinstance(lecteurs, list) else "réponse de Kodi illisible"
        b = rpc("XBMC.GetInfoBooleans", {"booleans": [repos, "Library.IsScanningVideo"]}, 10)
    except Exception:
        return "Kodi ne répond pas"
    if not isinstance(b, dict) or not isinstance(b.get(repos), bool) or not isinstance(b.get("Library.IsScanningVideo"), bool):
        return "réponse de Kodi illisible"
    if not b[repos]:
        return "box utilisée il y a moins de 2 min"
    return "une analyse de la bibliothèque est déjà en cours" if b["Library.IsScanningVideo"] else ""


# ------------------------------------------------------------------------------------------------------------- contenu d'un dossier
def videos(local, kodi, R):
    """Chemins Kodi des vidéos du dossier qui doivent avoir une fiche (bonus, dossiers cachés, .nomedia et disques en dossiers écartés).
    Un sous-dossier en lien n'est suivi que s'il reste dans les racines connues."""
    out, vus, pile = set(), set(), [(lc.chemin_reel(local), kodi)]
    while pile:
        d, k = pile.pop()
        if d in vus:
            continue
        vus.add(d)
        noms = os.listdir(d)
        if ".nomedia" in noms:
            continue
        for n in noms:
            p = os.path.join(d, n)
            if n.startswith("."):
                continue
            reel = lc.chemin_reel(p) if os.path.islink(p) else p
            if os.path.isdir(reel):
                if n.lower() not in DOSSIERS_IGNORES and dans_racines(reel, R):
                    pile.append((reel, k + n + "/"))
            elif n.lower().endswith(VIDEOS) and not BONUS.search(os.path.splitext(n)[0]):
                out.add(k + n)
    return out


def fiches(genre, kodi):
    """Comme kodi-biblio-file.fiches, plus la note (userrating)."""
    B = biblio()
    filtre = {"field": "path", "operator": "startswith", "value": kodi}
    methode, cle, ident, props = (("VideoLibrary.GetMovies", "movies", "movieid", B.PROPS_M) if genre == "movie"
                                  else ("VideoLibrary.GetEpisodes", "episodes", "episodeid", B.PROPS_E))
    r = rpc(methode, {"filter": filtre, "properties": props + ["userrating"]}, 180)
    if not isinstance(r, dict):
        raise RuntimeError("liste des fiches illisible")
    return [dict(f, _id=f[ident]) for f in r.get(cle) or []]


def fichiers_fiche(f):
    """Fichiers d'une fiche ; un film en plusieurs morceaux est « stack://a , b » (virgule doublée dans les noms)."""
    p = f.get("file") or ""
    return [x.replace(",,", ",") for x in p[8:].split(" , ")] if p.startswith("stack://") else [p]


def controler(x, R, apres):
    """Contrôle après l'analyse, lecture seule : vidéos sans fiche, fiches sans fichier, état à reporter plus tard."""
    B, genre = biblio(), x["genre"]
    attendues = videos(x["local"], x["kodi"], R)
    connues = {p for f in apres for p in fichiers_fiche(f)}
    with lc.passage_montages():
        parties = [f for f in apres if any(not B.existe(p) for p in fichiers_fiche(f))]
    gone = {f["_id"] for f in parties}
    presentes = {B.cle(genre, f): f for f in apres if f["_id"] not in gone}
    out = {"videos": len(attendues), "sans_fiche": sorted(attendues - connues), "fiches_sans_fichier": [], "a_reporter": []}
    for f in parties:
        base = {"type": "film" if genre == "movie" else "episode", "id": f["_id"], "titre": f.get("title"), "fichier": f.get("file")}
        if genre == "tv":
            base.update(saison=f.get("season"), episode=f.get("episode"))
        out["fiches_sans_fichier"].append(base)
        pos, n = (f.get("resume") or {}).get("position") or 0, int(f.get("playcount") or 0)
        if n or pos or f.get("userrating"):
            v = presentes.get(B.cle(genre, f))
            out["a_reporter"].append(dict(base, vu=n > 0, lectures=n, reprise=f.get("resume") or {}, note=f.get("userrating") or 0,
                                          derniere_lecture=f.get("lastplayed") or "", ajout=f.get("dateadded") or "",
                                          nouvelle_fiche=v["_id"] if v else None, nouveau_fichier=v.get("file") if v else None))
    return out


def attendre_fin():
    """Fin de l'analyse, attente bornée. Vrai si Kodi dit explicitement qu'elle est finie."""
    dormir(2)
    fin = horloge() + ATTENTE_SCAN_S
    while horloge() < fin:
        b = rpc("XBMC.GetInfoBooleans", {"booleans": ["Library.IsScanningVideo"]}, 10)
        if isinstance(b, dict) and b.get("Library.IsScanningVideo") is False:
            return True
        dormir(2)
    return False


# ------------------------------------------------------------------------------------------------------------------- traitement
def avancement(d):
    """Détail par dossier, dans l'ordre de la demande, repris de la réponse « reporte » du passage précédent (d'après genre et chemins)."""
    avant = {}
    for e in (d["reponse"] or {}).get("dossiers") or []:
        if isinstance(e, dict) and e.get("etat") in TERMINES + ("en_cours", "attente"):
            avant[(e.get("genre"), e.get("kodi"), e.get("local"))] = e
    return [dict(avant.get((x["genre"], x["kodi"], x["local"])) or dict(x, etat="attente", raison="")) for x in d["demande"]["dossiers"]]


def reporter(d, raison):
    """Demande gardée : réponse « reporte ». Les dossiers faits le restent."""
    n = sum(e["etat"] not in TERMINES for e in d["dossiers"])
    log("  %s : reporté (%s), %d dossier(s) en attente sur %d" % (d["id"], raison, n, len(d["dossiers"])))
    if d["ecrire"]:
        deposer(d, "reporte", raison, d["dossiers"])


def conclure(d):
    """Tous les dossiers sont finis : réponse définitive. -> nombre de dossiers en échec."""
    es = d["dossiers"]
    rates, trous = sum(e["etat"] == "echec" for e in es), sum(e["etat"] == "incomplet" for e in es)
    raison = "%d dossier(s) analysé(s)" % (len(es) - rates)
    if trous:
        raison += " ; %d avec des vidéos encore sans fiche" % trous
    if rates:
        raison += " ; %d en échec après %d essais" % (rates, ESSAIS_MAX)
    resultat = "refus" if rates == len(es) else "fait"
    log("  %s : %s (%s)" % (d["id"], resultat, raison))
    deposer(d, resultat, raison, es, complet=not (rates or trous))
    return rates


def garde(debut, verrou):
    """Avant chaque dossier, sous KODI-VERROU. Report si quoi que ce soit a changé."""
    t = maintenant()
    if nuit(t) or nuit(t + MARGE_NUIT_S):
        raise Report("plage de nuit (02:30 à 04:45)")
    if horloge() - debut > BUDGET_S:
        raise Report("durée maximale du passage atteinte")
    if kv.porteur() != verrou[:120]:
        raise Report("KODI-VERROU n'est plus à ce passage")
    r = box_occupee()
    if r:
        raise Report(r)


def analyser(d, e, R):
    """Un dossier : contrôle frais, repère « en_cours », scan, attente, contrôle. Modifie e ; Report si la box n'est plus disponible."""
    x = {k: e[k] for k in CHAMPS_DOSSIER}
    raison = juger_dossier(x, R)[1]                       # liens relus : le dossier a pu changer depuis la validation
    raison = raison or montage_absent(d["demande"]["montage"]) or dossier_absent(x["local"])
    if raison:
        e["raison"] = raison
        return
    coupe = e["etat"] == "en_cours"
    avant = fiches(x["genre"], x["kodi"])
    if coupe:                                             # passage précédent coupé pendant ce dossier : refait seulement si le contrôle le demande
        c = controler(x, R, avant)
        if c["videos"] and not c["sans_fiche"]:
            finir(e, c, "analyse du passage précédent terminée")
            return
    e.update(etat="en_cours", raison="analyse lancée")
    deposer(d, "reporte", "analyse en cours", d["dossiers"])       # écrit AVANT le scan : une coupure ne fait pas refaire les précédents
    notes = ""
    if not avant:                                         # dossier neuf : Kodi peut le croire inexistant (kodi-biblio-file.relire_parent)
        try:
            notes = "" if biblio().relire_parent(x["kodi"]) else "dossier invisible pour Kodi avant l'analyse"
        except Exception:
            notes = "relecture du dossier parent impossible"
    rpc("VideoLibrary.Scan", {"directory": x["kodi"], "showdialogs": False})
    if not attendre_fin():
        compter(e, "analyse toujours en cours après %d s" % ATTENTE_SCAN_S)
        raise Report("analyse trop longue : la suite au passage suivant")
    c = controler(x, R, fiches(x["genre"], x["kodi"]))
    absent = montage_absent(d["demande"]["montage"]) or dossier_absent(x["local"])
    if absent:                                            # disque parti ou mis en quarantaine pendant l'analyse : le contrôle ne vaut rien, le dossier reste à faire
        e["raison"] = absent
        return
    finir(e, c, notes)


def finir(e, c, note):
    for k in ("essais", "raison"):
        e.pop(k, None)
    e.update(c, etat="incomplet" if c["sans_fiche"] else "fait",
             raison="%d vidéo(s) sans fiche" % len(c["sans_fiche"]) if c["sans_fiche"] else "aucune vidéo dans le dossier" if not c["videos"] else "")
    if note:
        e["note_passage"] = note
    log("    %s : %s, %d vidéo(s), %d sans fiche, %d fiche(s) sans fichier" % (e["kodi"], e["etat"], c["videos"], len(c["sans_fiche"]),
                                                                              len(c["fiches_sans_fichier"])))


def compter(e, raison):
    e["essais"] = int(e.get("essais") or 0) + 1
    e.update(etat="echec" if e["essais"] >= ESSAIS_MAX else "en_cours", raison=raison)


def kodi_repond():
    try:
        return rpc("JSONRPC.Ping", timeout=8) == "pong"
    except Exception:
        return False


def traiter(d, R, debut, verrou):
    """Dossiers restants d'une demande. -> nombre de dossiers en échec si elle est finie, sinon 0. Report : la box n'est plus disponible."""
    for e in d["dossiers"]:
        if e["etat"] in TERMINES:
            continue
        garde(debut, verrou)
        try:
            analyser(d, e, R)
        except Report:
            raise
        except Exception as ex:
            print("%s, %s : %s : %s" % (d["id"], e["kodi"], type(ex).__name__, ex), file=sys.stderr, flush=True)
            if not kodi_repond():                         # box éteinte ou muette : pas un défaut du dossier, rien n'est compté
                raise Report("Kodi ne répond plus")
            absent = montage_absent(d["demande"]["montage"]) or dossier_absent(e["local"])
            if absent:
                e["raison"] = absent
            else:
                compter(e, "erreur : %s" % type(ex).__name__)
        deposer(d, "reporte", "traitement en cours", d["dossiers"])
    restes = [e for e in d["dossiers"] if e["etat"] not in TERMINES]
    if restes:
        reporter(d, restes[0]["raison"] or "dossier à reprendre")
        return 0
    return conclure(d)


# --------------------------------------------------------------------------------------------------------------------- passage
def ranger(t):
    """Réponses définitives de plus de 30 jours -> <SCANS>/anciens/, avec leur demande. La demande part D'ABORD : une coupure entre les deux
    laisse une réponse seule, jamais une demande qui paraîtrait nouvelle. Rien n'est supprimé ni écrasé."""
    try:
        noms = sorted(n for n in os.listdir(SCANS) if n.endswith(SUFFIXE) and not n.startswith("."))
    except FileNotFoundError:
        return
    for n in noms:
        ident = n[:-len(SUFFIXE)]
        r = lire_resultat(ident)
        if not definitif(r) or t - (r["le"] if type(r.get("le")) is int else os.lstat(chemin_resultat(ident)).st_mtime) <= RANGER_S:
            continue
        cible = os.path.join(SCANS, ANCIENS)
        os.makedirs(cible, mode=0o755, exist_ok=True)
        for f in (ident + ".json", n):
            if os.path.lexists(os.path.join(SCANS, f)):
                c, i = os.path.join(cible, f), 1
                while os.path.lexists(c):
                    i += 1
                    c = os.path.join(cible, "%s.%d" % (f, i))
                os.rename(os.path.join(SCANS, f), c)
                fsync_dossier(cible)
        fsync_dossier(SCANS)
        log("rangé dans %s : %s" % (ANCIENS, ident))


def charger(t, ecrire):
    """Demandes sans réponse définitive : refuse les mauvaises. -> (demandes vivantes, nombre de refus, racines)."""
    vivantes, refus, R = [], 0, None
    for ident in noms_demandes():
        rep = lire_resultat(ident)
        if definitif(rep):
            continue
        if rep is False:
            print("%s : réponse illisible, demande laissée telle quelle (à regarder à la main)" % ident, file=sys.stderr, flush=True)
            continue
        d = {"id": ident, "reponse": rep, "ecrire": ecrire, "demande": None, "dossiers": []}
        detail = []
        if not ID.fullmatch(ident):
            raison = "nom de fichier invalide"
        elif os.path.lexists(os.path.join(SCANS, ANCIENS, ident + SUFFIXE)):
            raison = "demande déjà faite (réponse rangée dans %s)" % ANCIENS
        else:
            try:
                texte = lire_borne(os.path.join(SCANS, ident + ".json"), TAILLE_MAX)
            except FileNotFoundError:
                continue
            except ValueError as ex:
                raison = "fichier illisible" if isinstance(ex, UnicodeDecodeError) else str(ex)
            except OSError as ex:
                raison = "fichier illisible (%s)" % (ex.strerror or type(ex).__name__)
            else:
                try:
                    R = racines() if R is None else R
                    d["demande"], raison, detail = valider(ident, texte, t, R)
                except Exception as ex:                   # inattendu : ni refusée ni traitée, et les autres demandes continuent
                    print("%s : contrôle impossible : %s : %s" % (ident, type(ex).__name__, ex), file=sys.stderr, flush=True)
                    continue
                if d["demande"]:
                    d["dossiers"] = detail = avancement(d)
        if raison:
            refus += 1
            log("  %s : refus (%s)" % (ident, raison))
            if ecrire:
                deposer(d, "refus", raison, detail, complet=False)
            continue
        vivantes.append(d)
    return vivantes, refus, R


def passe(appliquer):
    t = maintenant()
    if nuit(t):
        log("de 02:30 à 04:45 : rien n'est fait")
        return 0
    if appliquer:
        ranger(t)
    vivantes, refus, R = charger(t, appliquer)
    pretes = []
    for d in vivantes:
        absent = montage_absent(d["demande"]["montage"])
        for e in d["dossiers"]:
            if e["etat"] not in TERMINES:
                e["raison"] = absent or juger_dossier({k: e[k] for k in CHAMPS_DOSSIER}, R)[1] or dossier_absent(e["local"])
        restes = [e for e in d["dossiers"] if e["etat"] not in TERMINES]
        if restes and all(e["raison"] for e in restes):
            reporter(d, restes[0]["raison"])
        else:
            pretes.append(d)
    if not pretes:
        log("aucune demande à traiter maintenant" if vivantes or refus else "aucune demande")
        return 1 if refus and appliquer else 0
    if appliquer:
        return max(1 if refus else 0, passe_box(pretes, R))
    cause = "KODI-VERROU tenu (%s)" % kv.porteur().split(" ")[0] if os.path.lexists(kv.chemin()) else box_occupee()
    for d in pretes:
        if cause:
            reporter(d, cause)
            continue
        log("  %s : serait traitée" % d["id"])
        for e in d["dossiers"]:
            if e["etat"] not in TERMINES:
                log("    %s %s : %s" % (e["genre"], e["kodi"], "en attente (%s)" % e["raison"] if e["raison"] else
                                        "analyse prévue, %d vidéo(s)" % len(videos(e["local"], e["kodi"], R))))
    return 0


def passe_box(pretes, R):
    """Partie qui touche la box : KODI-VERROU pris, puis les demandes l'une après l'autre."""
    if os.path.lexists(kv.chemin()):
        verrous.surveiller(kv.chemin(), journal=log)      # verrou périmé (porteur mort) retiré avec alerte, comme kodi-biblio-file
    cause = "KODI-VERROU tenu par un autre" if os.path.lexists(kv.chemin()) else box_occupee()
    verrou = None if cause else kv.prendre("kodi-scans-demandes", "scans ciblés demandés")
    if not verrou:
        for d in pretes:
            reporter(d, cause or "KODI-VERROU tenu par un autre")
        return 0
    rates, debut = 0, horloge()
    try:
        for i, d in enumerate(pretes):
            try:
                rates += traiter(d, R, debut, verrou)
            except Report as ex:
                if all(e["etat"] in TERMINES for e in d["dossiers"]):
                    rates += conclure(d)
                    i += 1
                for y in pretes[i:]:
                    reporter(y, str(ex))
                break
    finally:
        kv.rendre(verrou)
    return 1 if rates else 0


def etat():
    """Lecture des fichiers seulement."""
    noms = noms_demandes()
    log("%d demande(s) dans %s ; KODI-VERROU : %s" % (len(noms), SCANS, kv.porteur() or "libre"))
    for ident in noms:
        r = lire_resultat(ident)
        if r is None:
            log("  %s : en attente, jamais vue" % ident)
        elif r is False:
            log("  %s : réponse illisible" % ident)
        else:
            es = [e for e in r["dossiers"] if isinstance(e, dict)]
            log("  %s : %s (%s) ; dossiers finis %d sur %d ; vidéos sans fiche %d ; fiches sans fichier %d ; états à reporter %d" % (
                ident, r["resultat"], r.get("raison"), sum(e.get("etat") in TERMINES for e in es), len(es),
                *(sum(len(e.get(k) or []) for e in es) for k in ("sans_fiche", "fiches_sans_fichier", "a_reporter"))))
    try:
        n = sum(x.endswith(SUFFIXE) for x in os.listdir(os.path.join(SCANS, ANCIENS)))
    except OSError:
        n = 0
    log("réponses rangées (plus de 30 jours) : %d" % n)
    return 0


def main(a=None):
    a = sys.argv[1:] if a is None else a
    if len(a) > 1 or (a and a[0] not in ("--simuler", "--appliquer", "--etat")):
        print(__doc__, file=sys.stderr)
        return 2
    mode = a[0] if a else "--simuler"
    if mode == "--etat":
        return etat()
    if mode == "--simuler":
        log("SIMULATION : rien n'est écrit, aucun scan n'est lancé")
        return passe(False)
    verrous.sigterm()                                     # arrêt demandé : finally exécuté, KODI-VERROU rendu
    os.makedirs(os.path.dirname(PASSAGE), exist_ok=True)
    with open(PASSAGE, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("un passage est déjà en cours : rien de plus")
            return 0
        return passe(True)


if __name__ == "__main__":
    sys.exit(main())
