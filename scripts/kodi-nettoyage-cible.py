#!/usr/bin/env python3
"""Nettoyage CIBLE de la bibliothèque Kodi (AM6B+) : retire les fiches dont le fichier a disparu DE LA STATION.

Pourquoi pas VideoLibrary.Clean : vérifié sur Kodi 21.3 (JSON-RPC 13.10), le paramètre « directory » ne limite PAS le
nettoyage (un Clean « directory » sur la station a supprimé le film d'un faux disque USB /var/media). Ici on décide nous-mêmes :
  - périmètre = uniquement les fiches dont le chemin commence par smb://<station>/media/ ou smb://<station>/trident/ ;
    tout le reste (/var/media/..., plugin://, /storage/...) est IGNORÉ ;
  - une fiche est retirée seulement si son fichier est absent sur la station (symlinks Decypharr suivis) ;
  - retrait par VideoLibrary.RemoveMovie / RemoveEpisode / RemoveTVShow (base uniquement, aucun fichier supprimé).
Garde-fous : racine indisponible (disque Trident, pool, montage AllDebrid) = rien pour ce périmètre ; plafond de retraits
(par périmètre : max(10, 3 %) sauf --max ; dépassé = rien retiré pour ce périmètre, code 0 + une notification ntfy de niveau 3,
V1-09) ; code 1 seulement si une racine est indisponible ; verrou KODI-VERROU respecté ; Kodi injoignable = report sans erreur.

usage : kodi-nettoyage-cible.py (--simuler|--appliquer) [--max N] [--ignorer-verrou]
Secrets lus dans secrets/*.env, jamais affichés.

chaine-kodi-20261228 :
  - chaque retrait est écrit dans sauvegardes/kodi-nettoyage-cible/AAAAMM.jsonl (date, type, identifiant, titre, chemin, motif) : depuis le
    24/12 la sortie normale de l'unité est écartée (StandardOutput=null), si bien qu'aucune trace ne disait quelle fiche avait été retirée ;
  - un fichier de plusieurs épisodes (« S01E01-E02 ») remplacé par un autre tient lieu de CHACUN de ses épisodes : avant, seul le premier
    numéro était reconnu, le second comptait comme fiche orpheline (dans le plafond) ;
  - séries vides : lues par le compte d'épisodes de VideoLibrary.GetTVShows (un appel) au lieu d'une seconde lecture de tous les épisodes,
    et listées aussi en simulation.

kodi-partage-disques-20261230 : chaque disque de la vitrine partagé par Samba (smb://<station>/disques/<films|series>/<alias>/) est un
périmètre de plus, « vitrine-<films|series>-<alias> », lu par lib_commun.correspondances_vitrine (rien en dur ici). Son plafond est le
sien. Disque débranché : le périmètre n'est pas sauté (ce n'est pas une panne), ses fiches sont gardées par montage_absent. Vitrine
absente : PERIMETRES seuls, comme avant.
"""
import base64, json, os, re, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import kodi_verrou as kv, verrous   # reprise-20261227 (lot kodi-verrous) : KODI-VERROU PRIS pendant les retraits, plus seulement testé

PILE = "/srv/media-stack"
SECRETS = os.environ.get("KIT_SECRETS", PILE + "/secrets")
STATION = os.environ.get("KIT_STATION_IP", "10.0.0.10")
HTTP_PORT = int(os.environ.get("KIT_KODI_PORT", "8080"))
# préfixe Kodi -> dossier station (mêmes correspondances que le conteneur media-samba)
PERIMETRES = [
    (f"smb://{STATION}/media/", "/srv/media/library/", "pool"),
    (f"smb://{STATION}/trident/films/", "/srv/media/trident/Films/", "trident-films"),
    (f"smb://{STATION}/trident/series/", "/srv/media/trident/Séries/", "trident-series"),
]
_VITRINE = None        # kodi-partage-disques-20261230 : périmètres de la vitrine, lus une fois par processus
SYMLINK_CONTENEUR = ("/mnt/debrid/", "/srv/media/debrid/")   # chemin vu par le conteneur -> chemin hôte
RACINES_SAINES = {   # une racine doit répondre et être non vide, sinon le périmètre est sauté
    "pool": ["/srv/media/library/movies", "/srv/media/library/tv", "/srv/media/debrid/alldebrid/__all__"],
    "trident-films": ["/srv/media/trident/Films"],
    "trident-series": ["/srv/media/trident/Séries"],
}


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


S = {**env(SECRETS + "/media.env"), **env(SECRETS + "/apps.env")}
HOTE = os.environ.get("KIT_KODI_HOTE", S.get("COREELEC_HOST", ""))
AUTH = base64.b64encode(f"{S.get('KODI_WEB_USER','')}:{S.get('KODI_WEB_PASSWORD','')}".encode()).decode()


def rpc(methode, params=None, timeout=60):
    # lib_commun.kodi_rpc (22/12/2026) : repli CPL, liste noire (jamais Clean). KIT_KODI_HOTE / KIT_KODI_PORT = essais contre le faux hôte.
    essai = "KIT_KODI_HOTE" in os.environ or "KIT_KODI_PORT" in os.environ
    return lc.kodi_rpc(methode, params, timeout=timeout, hote=f"{HOTE}:{HTTP_PORT}" if essai else None)


def perimetres_vitrine():
    """kodi-partage-disques-20261230 : [(préfixe Kodi, dossier station, nom)] des disques de la vitrine. Erreur de lecture : []."""
    global _VITRINE
    if globals().get("_VITRINE") is None:      # absent : module chargé en partie (essais qui extraient des fonctions)
        try:
            _VITRINE = [(c["kodi"], c["hote"], "vitrine-%s-%s" % (c["genre"], c["alias"]))
                        for c in lc.correspondances_vitrine(station=STATION) if c["kodi"]]
        except Exception as e:
            log(f"correspondances de la vitrine illisibles ({type(e).__name__}) : périmètres d'avant seuls")
            _VITRINE = []
    return _VITRINE


def perimetres():
    return PERIMETRES + perimetres_vitrine()


def perimetre(chemin):
    for pref, racine, nom in perimetres():
        if chemin.startswith(pref):
            return nom, racine + chemin[len(pref):]
    return None, None


def racine_saine(nom):
    v = next((r for p, r, n in perimetres_vitrine() if n == nom), None)
    if v is not None:                   # kodi-partage-disques-20261230 : point de la vitrine présent ; disque absent = fiches gardées (existe)
        return os.path.isdir(v)
    for d in RACINES_SAINES[nom]:
        try:
            if not os.path.isdir(d) or not os.listdir(d):
                return False
        except OSError:
            return False
    if nom.startswith("trident") and not os.path.ismount("/srv/media/trident"):
        return False
    if nom == "pool" and not os.path.ismount("/srv/media/library"):
        return False
    return True


def existe(p):
    """Fichier présent sur la station ; un lien symbolique est suivi (cible Decypharr vue de l'hôte).
    chemins-conteneur-hote-20261229 : le fichier d'une série du Trident déplacée sur le pool (dossier en lien vers /data/library/…) est cherché par
    lib_commun.chemin_lisible : sans le lien /data/library de la station, ses fiches ne sont plus dites « fichier disparu ».
    fiches-montage-absent-20261230 : un fichier sous un montage attendu qui manque (lib_commun.montage_absent) est tenu pour présent."""
    if lc.montage_absent(p):            # fiches-montage-absent-20261230 : disque attendu absent (dossier vide d'une liaison) = présent, fiche gardée
        return True
    try:
        p = lc.chemin_lisible(p)
        if os.path.islink(p):
            cible = os.readlink(p)
            if cible.startswith(SYMLINK_CONTENEUR[0]):
                cible = SYMLINK_CONTENEUR[1] + cible[len(SYMLINK_CONTENEUR[0]):]
            elif not os.path.isabs(cible):
                cible = os.path.join(os.path.dirname(p), cible)
            return os.path.exists(cible)
        return os.path.exists(p)
    except OSError:
        return True   # doute = on garde


def serie_disparue(local):
    """Dossier d'une série sans épisode vraiment parti de la station (fiche à retirer).
    chemins-conteneur-hote-20261229 : le dossier d'une série du Trident déplacée sur le pool EST un lien écrit avec un chemin de conteneur
    (/data/library/…) ; chemin_reel le suit jusqu'au pool (chemin_lisible ne suit pas le dernier élément) : sans le lien /data/library de la
    station, la fiche d'une telle série encore sans épisode n'est plus retirée.
    fiches-montage-absent-20261230 : le chemin écrit ou une cible de ses liens sous un montage attendu absent (disque de la vitrine
    débranché), une boucle ou un lien illisible : la série est gardée."""
    if lc.montage_absent(local):
        return False
    try:
        return not os.path.isdir(lc.chemin_reel(local))
    except Exception:
        return False   # doute = on garde


def garde_retrait(local, libelle):
    """fiches-montage-absent-20261230 : juste avant un retrait effectif, montages RELUS (mountinfo, registre, vitrine) sans le passage de
    l'inventaire : un disque débranché entre-temps garde ses fiches. Vrai = ne pas retirer."""
    a = lc.montage_absent(local, frais=True) if local else None
    if a:
        log(f"    gardé : {libelle} (montage absent au moment du retrait : {a})")
    return bool(a)


VIDEOS = (".mkv", ".mp4", ".avi", ".m2ts", ".ts", ".iso")
# Réparation 18/12 : une bande-annonce ou un bonus local (« movie-trailer.mp4 », « -sample », « -featurette »…) ne tient pas lieu du film.
BONUS = re.compile(r"(?:^|[-._ ])(trailer|sample|featurette|behindthescenes|deleted|deletedscene|interview|scene|short|extra|other|bonus)$", re.I)


def remplace(typ, local, saison, episode):
    """Vrai si une AUTRE vidéo présente tient lieu de ce fichier (même dossier ; même SxxEyy pour un épisode).
    Cas d'une version remplacée par une meilleure : la fiche est périmée, pas perdue, et ne compte pas dans le plafond."""
    d = os.path.dirname(lc.chemin_lisible(local))      # chemins-conteneur-hote-20261229
    try:
        noms = os.listdir(d)
    except OSError:
        return False
    for f in noms:
        if (f.lower().endswith(VIDEOS) and not BONUS.search(os.path.splitext(f)[0]) and f != os.path.basename(local)
                and (typ != "episode" or (saison, episode) in episodes_du_nom(f)) and existe(os.path.join(d, f))):
            return True
    return False


MULTI = re.compile(r"S(\d{1,3})((?:[-_. ]?E\d{1,4})+)(?!\d)", re.I)


def episodes_du_nom(nom):
    """{(saison, épisode)} portés par un nom de fichier : « S01E01-E02 », « S01E01E02 », « S01E01-E03 » (plage de trois) compris."""
    out = set()
    for m in MULTI.finditer(nom):
        s, nums = int(m.group(1)), [int(x) for x in re.findall(r"E(\d{1,4})", m.group(2), re.I)]
        out.update((s, n) for n in nums)
        if len(nums) == 2 and "-" in m.group(2) and 0 < nums[1] - nums[0] <= 12:   # « E01-E03 » = E01, E02, E03
            out.update((s, n) for n in range(nums[0], nums[1] + 1))
    return out


JOURNAL = PILE + "/sauvegardes/kodi-nettoyage-cible"


def journaliser(typ, ident, libelle, chemin, motif):
    """Trace durable d'un retrait (la sortie normale de l'unité est écartée). Une erreur d'écriture n'arrête pas le nettoyage."""
    try:
        os.makedirs(JOURNAL, exist_ok=True)
        with open("%s/%s.jsonl" % (JOURNAL, time.strftime("%Y%m")), "a", encoding="utf-8") as f:
            f.write(json.dumps({"date": time.strftime("%Y-%m-%d %H:%M:%S"), "type": typ, "id": ident, "titre": libelle, "chemin": chemin,
                                "motif": motif}, ensure_ascii=False) + "\n")
    except OSError as e:
        print("journal des retraits : %s" % e, file=sys.stderr)


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ("--simuler", "--appliquer"):
        print("usage : kodi-nettoyage-cible.py (--simuler|--appliquer) [--max N]", file=sys.stderr)
        return 2
    appliquer = args[0] == "--appliquer"
    plafond = int(args[args.index("--max") + 1]) if "--max" in args else None
    if os.path.exists(kv.chemin()) and "--ignorer-verrou" not in args:   # option réservée à qui détient le verrou
        log("KODI-VERROU présent : nettoyage reporté")
        return 0
    if not HOTE:
        log("ERREUR : COREELEC_HOST absent des secrets")
        return 1
    try:
        rpc("JSONRPC.Ping", timeout=10)
    except Exception as e:
        log(f"Kodi injoignable ({type(e).__name__}) : nettoyage reporté")
        return 0
    if rpc("Player.GetActivePlayers"):
        log("lecture en cours : nettoyage reporté")
        return 0
    # reprise-20261227 : --appliquer PREND le verrou (création exclusive, pid) pour toute la passe ; --ignorer-verrou = l'appelant le tient déjà
    tient = None
    if appliquer and "--ignorer-verrou" not in args:
        verrous.sigterm()
        tient = kv.prendre("kodi-nettoyage-cible", "retraits ciblés")
        if not tient:
            log("KODI-VERROU pris entre-temps (%s) : nettoyage reporté" % kv.porteur())
            return 0
    try:
        return nettoyer(appliquer, plafond)
    finally:
        kv.rendre(tient)


def nettoyer(appliquer, plafond):
    elements = []   # (type, id, chemin, périmètre)
    for m in rpc("VideoLibrary.GetMovies", {"properties": ["file"]}, 120).get("movies", []):
        elements.append(("movie", m["movieid"], m["file"], m["label"], 0, 0))
    for e in rpc("VideoLibrary.GetEpisodes", {"properties": ["file", "tvshowid", "season", "episode"]}, 180).get("episodes", []):
        elements.append(("episode", e["episodeid"], e["file"], e["label"], e.get("season", -1), e.get("episode", -1)))
    sains = {}
    manquants, remplaces, ignores, vus = {}, {}, 0, {}
    # fiches-montage-absent-20261230 (relecture) : registre, vitrine, compose.yaml et mountinfo lus UNE fois pour l'inventaire (milliers
    # de fiches) ; les montages sont relus juste avant chaque retrait effectif (garde_retrait).
    with lc.passage_montages():
        for typ, ident, chemin, libelle, saison, episode in elements:
            nom, local = perimetre(chemin)
            if nom is None:
                ignores += 1
                continue
            vus[nom] = vus.get(nom, 0) + 1
            if nom not in sains:
                sains[nom] = racine_saine(nom)
            if not sains[nom]:
                continue
            if not existe(local):
                perimee = remplace(typ, local, saison, episode)
                (remplaces if perimee else manquants).setdefault(nom, []).append(
                    (typ, ident, chemin, libelle, "version remplacée" if perimee else "fichier absent de la station"))
    log(f"fiches : {len(elements)} ; hors périmètre (USB /var/media, etc.) ignorées : {ignores}")
    code = 0
    a_retirer = []
    depasses = []
    gardes = 0
    for nom in sorted({p[2] for p in perimetres()}):
        n = vus.get(nom, 0)
        if n and not sains.get(nom, False):
            log(f"  [{nom}] racine station indisponible : périmètre SAUTÉ ({n} fiches conservées)")
            code = 1
            continue
        liste = manquants.get(nom, [])
        perimees = remplaces.get(nom, [])
        a_retirer += perimees   # version remplacée, fichier de remplacement présent : hors plafond
        limite = plafond if plafond is not None else max(10, int(n * 0.03))
        log(f"  [{nom}] {n} fiches, {len(perimees)} périmée(s) (version remplacée), {len(liste)} sans fichier (plafond {limite})")
        absent = next((lc.montage_absent(r) for p, r, x in perimetres_vitrine() if x == nom and n), None)
        if absent:
            log(f"  [{nom}] disque absent ({absent}) : fiches gardées")
        if len(liste) > limite:
            # V1-09 (B1-10) : plafond dépassé = garde-fou qui a JOUÉ, pas une panne : code 0 + une notification ntfy (niveau 3).
            # Le code 1 reste réservé à une racine indisponible.
            log(f"  [{nom}] plafond dépassé : {len(liste)} fiche(s) orpheline(s) > {limite}, rien retiré pour ce périmètre "
                f"(contrôler, puis relancer avec --max {len(liste)})")
            depasses.append(f"{nom} : {len(liste)} > {limite}")
            continue
        a_retirer += liste
    for typ, ident, chemin, libelle, motif in a_retirer:
        log(f"  {'RETRAIT' if appliquer else 'à retirer'} {typ} {ident} : {libelle} ({chemin}) [{motif}]")
        if appliquer:
            if rpc("Player.GetActivePlayers"):          # fiabilite-20261228 : film lancé pendant l'inventaire ou les retraits
                log("lecture démarrée : la suite au prochain passage"); return code
            if garde_retrait(perimetre(chemin)[1], libelle):
                gardes += 1
                continue
            rpc({"movie": "VideoLibrary.RemoveMovie", "episode": "VideoLibrary.RemoveEpisode"}[typ],
                {{"movie": "movieid", "episode": "episodeid"}[typ]: ident})
            journaliser(typ, ident, libelle, chemin, motif)
    # séries sans aucun épisode dont le dossier station a disparu (compte d'épisodes rendu par Kodi : un seul appel)
    vides = 0
    series = rpc("VideoLibrary.GetTVShows", {"properties": ["file", "episode"]}, 120).get("tvshows", [])
    candidates = []
    with lc.passage_montages():                             # fiches-montage-absent-20261230 (relecture) : montages lus une fois
        for t in series:
            nom, local = perimetre(t["file"])
            if nom is None:
                continue
            if nom not in sains:
                sains[nom] = racine_saine(nom)
            if sains[nom] and not t.get("episode") and serie_disparue(local):
                candidates.append((t, local))
    for t, local in candidates:
        vides += 1
        log(f"  {'RETRAIT' if appliquer else 'à retirer'} série vide {t['tvshowid']} : {t['label']}")
        if appliquer:
            if rpc("Player.GetActivePlayers"):
                log("lecture démarrée : la suite au prochain passage"); return code
            if garde_retrait(local, t["label"]):
                vides -= 1
                continue
            rpc("VideoLibrary.RemoveTVShow", {"tvshowid": t["tvshowid"]})
            journaliser("tvshow", t["tvshowid"], t["label"], t["file"], "série vide, dossier absent de la station")
    if vides:
        log(f"  {vides} série(s) vide(s) {'retirée(s)' if appliquer else 'à retirer (simulation)'}")
    log(f"terminé : {len(a_retirer) - gardes} fiche(s) {'retirée(s)' if appliquer else 'à retirer (simulation)'}")
    if depasses:
        msg = ("Nettoyage Kodi : plafond dépassé, rien retiré pour " + " ; ".join(depasses)
               + ". Contrôler les fiches orphelines puis relancer kodi-nettoyage-cible.py --appliquer --max N.")
        if appliquer:
            ntfy("Nettoyage Kodi : plafond dépassé", msg)
        else:
            log("  (simulation : notification ntfy non envoyée) " + msg)
    return code


def ntfy(titre, message):
    """Une notification par lib_commun.ntfy (2e passe homepage-ntfy-20261222 : famille « box », priorité « à voir », lien vers Homepage).
    Jeton jamais affiché ; échec d'envoi = journalisé, sans erreur."""
    # bilan-matin-20261223 : heures calmes -> sujet media-nuit (repris par le bilan du matin)
    try:
        import nuit_calme; sujet = nuit_calme.sujet()
    except Exception:
        sujet = None
    if lc.ntfy(titre, message, 3, topic=sujet):
        log("  ntfy : notification envoyée")
    else:
        log("  ntfy : envoi impossible (jeton absent ou serveur injoignable)")


if __name__ == "__main__":
    sys.exit(main())
