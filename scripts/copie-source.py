#!/usr/bin/env python3
"""copie-source.py : SOURCE côté station, REGISTRE DES COPIES et contrôle des DEMANDES pour « Copier sur la box » (copie-source-box-20261229).

Ce que fait cet outil : il retrouve, par Radarr ou Sonarr en LECTURE, le fichier d'un titre sur la station (Trident ou pool), dit d'où il
vient, prépare le MANIFESTE de la copie (source, taille, sha256, nom proposé sur le disque de la box, annexes, autres copies connues) et
répond à la box, avant un effacement, si la station a encore la source. Il ne copie RIEN, n'écrit ni vers la box, ni vers Kodi, ni vers
Radarr/Sonarr (les appels passent par api() de rapatrier.py, qui refuse tout ce qui n'est pas un GET hors --appliquer, et cet outil ne
le met jamais en mode écriture). Décision du 29/12 (D10) : AllDebrid n'est PAS une source ; un titre qui n'est qu'un lien est refusé
(« le garder d'abord sur la station »). D5 : l'original reste toujours sur la station. D4 : 20 Go toujours libres sur le disque de la box.

Commandes (lecture seule, sauf « preparer --appliquer » qui écrit UN fichier : le manifeste)
  copie-source.py resoudre film:<radarrId> | episode:<sonarrEpisodeId>
        -> JSON : origine (trident | pool | lien), chemin lisible sur la station, taille, état du lien (vivant ou mort) ;
  copie-source.py preparer film:<id> | episode:<id> --simuler | --appliquer  [--disque auto|uuid:<UUID>] [--inventaire FICHIER]
        --simuler : source, taille, disque choisi, place après copie (marge D4), durée estimée ; rien n'est lu en entier ni écrit ;
        --appliquer : sha256 COMPLET de la source et des annexes, puis écriture du manifeste dans <données>/manifestes/<id>.json ;
        refus : lien AllDebrid, plage 02:30-04:45, place insuffisante, disque inconnu/absent/non « connu »/sans « copies », disque à
        ranger (source_racine), FAT32 et fichier de plus de 4 Go, nom déjà pris, relevé de plus de 24 h,
        épisode (D3 : seul le film est ouvert au premier lot ; --simuler reste permis) ;
  copie-source.py source-existe uuid:<UUID> <chemin relatif au volume>
        -> « oui » (code 0) ou « non » (code 1). « non » aussi quand le registre ou la source est illisible : dans le doute, la box garde ;
  copie-source.py demande FICHIER.json [--visee FICHIER_VISE.json]
        -> contrôle d'une demande de la page (plan/copie-source-box-20261229/FORMAT-DEMANDES.md) et résolution par Radarr (GET) ; rien d'écrit.
        « annuler » : la demande visée (--visee, sinon <cible>.json à côté de FICHIER) doit venir du même profil, sinon refus.

Réutilisé de rapatrier.py (import, rien n'y est changé) : réglages et chemins (RAPATRIER_*), sec() (secrets/*.env, jamais affichés),
api()/radarr()/sonarr() en GET, resoudre(), valider_ticket_externe(), hote(), est_lien_debrid(), cible_hote(), Source (HEAD WebDAV),
trident_vers_pool(), rel_pool(), branche_de(), libre(), relire() (sha256 au débit limité), annexes()/ANNEXES/VIDEO, lire_json(),
ecrire_json(), fsync_dossier(), Refus, TitreAbsent, RESEAU.

Nom sur le disque (décision du 29/12) : Films/<Titre français> (Année)/<Titre français> (Année)[ {edition-X}].ext, titre français de
Radarr (« title » ; relevé du 30/12 sur 22 films réels), sinon <title> du .nfo de la station, sinon le titre d'origine (titre_source et
titre_raison dans le manifeste). NFC, caractères interdits en NTFS/exFAT/FAT remplacés, noms réservés de Windows évités, 255 octets par
composante ; comparaisons sans casse ni forme Unicode. Collision (autre film de Radarr, ou dossier déjà pris sur le disque) : « {tmdb-N} »
ajouté au dossier ; jamais d'écrasement. Le nom est calculé UNE fois, à la préparation, puis inscrit au registre : jamais recalculé.
Empreinte : toujours le sha256 COMPLET du fichier (aucune empreinte partielle). source-existe ne relit pas l'empreinte (une réponse doit
venir en moins d'une seconde) : disque de la station monté, vrai fichier, taille inscrite, même date de modification.
Codes de sortie : 0 fait (ou « oui »), 1 refus (ou « non »), 2 usage, 3 registre illisible. Lancer avec python3 -I.
"""
import datetime, fcntl, hashlib, json, os, re, sys, time, unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
if ICI not in sys.path:
    sys.path.insert(0, ICI)
sys.dont_write_bytecode = True                   # aucun __pycache__ laissé dans scripts/
import rapatrier as R                            # noqa: E402  (réglages lus à l'import : RAPATRIER_* de l'environnement)
import seuils_espace                             # noqa: E402

E = os.environ.get
DONNEES = E("COPIE_BOX_DONNEES", "/var/lib/media-copie-box")
REGISTRE = E("COPIE_BOX_REGISTRE", DONNEES + "/registre.json")
MANIFESTES = E("COPIE_BOX_MANIFESTES", DONNEES + "/manifestes")
INVENTAIRE = E("COPIE_BOX_INVENTAIRE", R.PILE + "/config/demandes/data/disque-box/inventaire.json")
REGISTRE_RAPATRIEMENT = E("COPIE_BOX_REGISTRE_RAPATRIEMENT", R.REGISTRE)
FENETRE = tuple((E("COPIE_BOX_FENETRE") or "02:30-04:45").split("-"))     # début compris, fin exclue (comme trident-fusion-demandes)
DEBIT_ENVOI_MO = float(E("COPIE_BOX_DEBIT_MO", "20"))                     # plafond du plan (§ 2.5) tant qu'aucun débit n'est mesuré
DEBIT_CONTROLE_MO = float(E("COPIE_BOX_DEBIT_CONTROLE_MO", "60"))         # relecture sur la box, hypothèse basse du plan
DEBIT_EMPREINTE_MO = float(E("COPIE_BOX_DEBIT_EMPREINTE_MO", "160"))      # sha256 de la source sur la station (priorité de rapatrier)
RELEVE_MAX_S = 24 * 3600
VERSION_MANIFESTE = 1
VERSION_REGISTRE = 1
VERSION_INVENTAIRE = 1
STATUTS_BOX = ("connu", "nouveau", "refuse", "question")
ETATS_COPIE = ("en_cours", "verifie", "retrait_en_cours", "retire")
INVENTAIRE_MAX = 2000000                                                 # 2 Mo au plus : au-delà, refus du fichier entier
PROFIL_ENFANTS = "enfants"
FAT_MAX = 4294967295                                                     # plus gros fichier possible en FAT32 (vfat)
RESERVES = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}
MONTES_ESSAI = [x for x in E("COPIE_BOX_MONTES", "").split(":") if x]  # essais : racines tenues pour montées (vide en service)
LOT_SAISONS_OUVERT = E("COPIE_BOX_SAISONS", "non") == "oui"              # D3 : les saisons viendront au second lot
RX_UUID = re.compile(r"^uuid:[0-9A-Za-z-]{4,64}$")
RX_SHA = re.compile(r"^[0-9a-f]{64}$")
SOUS_TITRES = re.compile(r"\.(srt|ass|ssa|sub|idx|sup)$", re.I)
IMAGES = re.compile(r"\.(jpg|jpeg|png|tbn)$", re.I)
INTERDITS = re.compile(r'[\\/*?"<>|\x00-\x1f]')

MSG_LIEN = "ce titre n'est pas sur tes disques ; le garder d'abord sur la station (Garder sur la station)"


class Refus(R.Refus):
    """Demande impossible : rien n'a été écrit."""


class RegistreIllisible(Exception):
    """registre.json existe mais ne se lit pas (ou a une forme inattendue) : aucune écriture, et source-existe répond « non »."""


# ---------------------------------------------------------------------------------------------------------------- outils
def maintenant_hm():
    return E("COPIE_BOX_MAINTENANT") or time.strftime("%H:%M")


def dans_fenetre(hm=None):
    hm = hm or maintenant_hm()
    debut, fin = FENETRE
    return debut <= hm < fin if debut <= fin else (hm >= debut or hm < fin)


def go_fr(n):
    """Octets -> « 20,00 Go » : Go décimaux (10^9), deux décimales, virgule décimale (textes affichés par la page tels quels)."""
    return ("%.2f Go" % (n / 1e9)).replace(".", ",")


def maintenant_s():
    v = E("COPIE_BOX_MAINTENANT_S")
    return float(v) if v else time.time()


def marge_box_octets():
    """D4 : place toujours libre sur un disque de la box. Entrée « box.marge_go » de config/seuils-espace.json (lue ici : seuils_espace.lire()
    ne rend que les disques qu'il connaît, et ne change pas) ; absente ou invalide : 20 Go."""
    try:
        v = (json.load(open(seuils_espace.FICHIER, encoding="utf-8")).get("box") or {}).get("marge_go")
    except (OSError, ValueError, AttributeError):
        v = None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
        v = 20
    return int(v * 1e9)


def sha256_fichier(chemin):
    return R.relire(chemin, DEBIT_EMPREINTE_MO)


def iso(t=None):
    return datetime.datetime.fromtimestamp(t if t is not None else time.time()).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------------------------- nom normalisé
def nfc(t):
    return unicodedata.normalize("NFC", t or "")


def cle_nom(t):
    """Clé de comparaison d'un nom ou d'un chemin : forme Unicode et casse ignorées (NTFS, exFAT et FAT ne distinguent pas la casse)."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFKD", t or "").casefold())


def composante(texte, maxi=255):
    """Une composante de chemin valable en NTFS, exFAT et FAT : NFC, caractères interdits remplacés (« : » -> « - »), point ou espace
    final retiré, nom réservé de Windows (CON, PRN, AUX, NUL, COM1-9, LPT1-9, avec ou sans extension) suffixé de « _ », 255 octets au plus."""
    t = nfc(texte).replace(": ", " - ").replace(":", "-")
    t = INTERDITS.sub("-", t)
    t = re.sub(r"\s+", " ", t).strip().rstrip(". ")
    while len(t.encode("utf-8")) > maxi:
        t = t[:-1].rstrip(". ")
    t = t or "Sans titre"
    tige, _, reste = t.partition(".")
    if tige.strip().upper() in RESERVES:
        t = tige.strip() + "_" + ("." + reste if reste else "")
    return t


def titre_du_film(m, nfo_titre=None):
    """Titre affiché et rangé (décision du 29/12 : le titre FRANÇAIS). -> (titre, titre_source, raison).
    Relevé du 30/12 sur 22 films réels (GET) : le champ « title » de Radarr est le titre français (« Les Cinq Légendes » pour
    titre anglais) ; les .nfo de la station ne portent que l'adresse TMDb, sans <title>. D'où l'ordre : title de Radarr,
    sinon <title> du .nfo de la station, sinon le titre d'origine (raison dite dans le manifeste)."""
    if (m.get("title") or "").strip():
        return m["title"].strip(), "radarr", None
    if (nfo_titre or "").strip():
        return nfo_titre.strip(), "nfo", "pas de titre dans Radarr : titre du .nfo de la station"
    return (m.get("originalTitle") or "Sans titre").strip(), "origine", "pas de titre français connu : titre d'origine"


def titre_nfo(chemin_video):
    """<title> du .nfo de la station à côté de la vidéo (None si absent : les .nfo de Radarr ne portent souvent que l'adresse TMDb)."""
    try:
        d = os.path.dirname(chemin_video)
        for a in sorted(os.listdir(d)):
            if a.lower().endswith(".nfo") and os.path.getsize(os.path.join(d, a)) < 1024 * 1024:
                m = re.search(r"<title>([^<]{1,300})</title>", open(os.path.join(d, a), encoding="utf-8", errors="replace").read())
                if m:
                    return m.group(1)
    except (OSError, TypeError):
        pass
    return None


def base_film(titre, annee):
    return composante("%s (%s)" % (titre, annee) if annee else titre)


def nom_film(titre, annee, ext, edition=None, tmdb=None):
    """Films/Titre (Année)[ {tmdb-N}]/Titre (Année)[ {edition-X}].ext. L'édition reste dans le nom du FICHIER (deux éditions ne
    s'écrasent pas) ; « {tmdb-N} » s'ajoute au DOSSIER seulement en cas de collision."""
    b = base_film(titre, annee)
    d = composante(b + (" {tmdb-%d}" % tmdb if tmdb else ""))
    f = b + (" {edition-%s}" % composante(edition, 60) if edition else "")
    return "Films/%s/%s" % (d, composante(f, 255 - len(ext)) + ext.lower())


def nom_episode(serie, annee, saison, episode, ext):
    """Séries/Titre (Année)/Saison NN/Titre SxxEyy.ext (second lot)."""
    b = base_film(serie, annee)
    return "Séries/%s/Saison %02d/%s" % (b, saison, composante("%s S%02dE%02d" % (serie, saison, episode), 255 - len(ext)) + ext.lower())


def nom_annexe(nom_video_propose, base_source, annexe):
    """Nom d'une annexe à côté du fichier proposé. Fichier qui reprend le nom de la vidéo (« <vidéo>.fr.srt », « <vidéo>.nfo »,
    « <vidéo>-poster.jpg ») : renommé avec elle. Autres (poster.jpg, fanart.jpg, clearlogo.png, movie.nfo) : nom gardé."""
    dossier, video = nom_video_propose.rsplit("/", 1)
    vbase = os.path.splitext(video)[0]
    if annexe.startswith(base_source) and len(annexe) > len(base_source) and annexe[len(base_source)] in ".-":
        return dossier + "/" + vbase + annexe[len(base_source):]
    return dossier + "/" + annexe


# ---------------------------------------------------------------------------------------------------------------- origine
def etat_lien(cible):
    """Lien vers AllDebrid : 'vivant' si la cible est vue sur le montage rclone ou par le WebDAV local de Decypharr (HEAD), sinon 'mort'.
    Aucune lecture du contenu, aucune recherche, rien vers AllDebrid lui-même."""
    h = R.cible_hote(cible)
    try:
        if h and os.path.exists(h):
            return "vivant", os.stat(h).st_size
    except OSError:
        pass
    if R.cible_webdav(cible):
        try:
            return "vivant", R.Source(cible, "webdav").taille()
        except Exception:
            pass
    return "mort", None


def origine_de(h):
    """Chemin hôte d'un vrai fichier -> (origine, chemin lisible) ; origine 'trident' ou 'pool'. Refus sinon."""
    reel = R.trident_vers_pool(h)
    if reel:
        return "pool", reel
    if os.path.islink(h):
        h = os.path.realpath(h)
    for racine in (R.TRIDENT_FILMS, R.TRIDENT_SERIES):
        if h.startswith(racine + "/"):
            return "trident", h
    if R.rel_pool(h) is not None or any(h.startswith(b + "/") for b in R.branches()):
        return "pool", h
    raise Refus("emplacement non pris en charge (%s)" % h)


def resoudre(cle):
    """cle 'film:ID' | 'episode:ID' -> description de la source (lecture seule)."""
    if not re.match(r"^(film|episode):\d{1,9}$", cle or ""):
        raise Refus("clé attendue : film:<radarrId> ou episode:<sonarrEpisodeId>")
    item = R.resoudre(cle)
    out = {"cle": cle, "type": item["type"], "titre": item["titre"], "ids": R.ids_de(item), "chemin_arr": item.get("chemin_arr"),
           "taille_arr": item.get("taille_arr"), "fichier_id": item.get("fichier_id")}
    if item["type"] == "film":
        m = item["brut"]
        t, source_t, raison_t = titre_du_film(m, titre_nfo(R.hote(item.get("chemin_arr") or "")))
        out.update(titre_fr=t, titre_source=source_t, titre_raison=raison_t, titre_origine=m.get("originalTitle"), tmdb=m.get("tmdbId"),
                   annee=m.get("year"), edition=(m.get("movieFile") or {}).get("edition") or None, imdb=m.get("imdbId"), dossier_arr=m.get("path"))
    else:
        s = R.sonarr("GET", "/series/%d" % item["sonarr_serie_id"])
        out.update(titre_fr=(s.get("title") or s.get("originalTitle") or "Sans titre").strip(), titre_source="sonarr", titre_raison=None,
                   titre_origine=s.get("originalTitle"), tvdb=s.get("tvdbId"), tmdb=s.get("tmdbId"), annee=s.get("year"),
                   saison=item.get("saison"), episode=item.get("episode"), dossier_arr=s.get("path"))
    if not item.get("chemin_arr"):
        out.update(origine="aucune", raison="pas de fichier dans %s" % ("Radarr" if item["type"] == "film" else "Sonarr"))
        return out
    h = R.hote(item["chemin_arr"])
    out["chemin_hote"] = h
    if not h or not os.path.lexists(h):
        out.update(origine="introuvable", raison="fichier introuvable sur la station (%s)" % item["chemin_arr"])
        return out
    if R.est_lien_debrid(h):
        cible = os.readlink(h)
        etat, taille = etat_lien(cible)
        out.update(origine="lien", chemin=h, lien={"cible": cible, "etat": etat}, taille=taille)
        return out
    origine, chemin = origine_de(h)
    st = os.stat(chemin)
    out.update(origine=origine, chemin=chemin, taille=st.st_size, mtime_ns=st.st_mtime_ns)
    if item.get("taille_arr") and item["taille_arr"] != st.st_size:
        out["avertissement"] = "taille différente de celle de %s (%s octets) : Radarr/Sonarr pas encore rafraîchi ?" % (
            "Radarr" if item["type"] == "film" else "Sonarr", item["taille_arr"])
    return out


# ---------------------------------------------------------------------------------------------------------------- annexes et autres copies
RX_NFO_TMDB = re.compile(r"themoviedb\.org/movie/(\d+)|<tmdbid>\s*(\d+)\s*</tmdbid>|<uniqueid[^>]*type=\"tmdb\"[^>]*>\s*(\d+)\s*<", re.I)


def nfo_tmdb(chemin):
    """Identifiants TMDb lus dans un .nfo (adresse TMDb, <tmdbid> ou <uniqueid type="tmdb">)."""
    try:
        t = open(chemin, encoding="utf-8", errors="replace").read(1024 * 1024)
    except OSError:
        return set()
    return {int(next(g for g in m.groups() if g)) for m in RX_NFO_TMDB.finditer(t)}


def annexes_de(src, nom_propose):
    """Annexes à joindre : .nfo, sous-titres, images du dossier du film (pour un épisode : celles qui portent le nom de l'épisode).
    Un seul .nfo pour un film, renommé avec EXACTEMENT le nom de base de la vidéo proposée ; il doit porter l'identifiant TMDb du film
    (Kodi le reconnaît quel que soit le nom) : sinon le .nfo de la station est écarté et le manifeste en propose un, d'une ligne (l'adresse
    TMDb, même forme que les .nfo de Radarr), que le receveur écrira. -> (annexes [{role, source, nom_propose, taille}], ecartees [noms])."""
    dossier, base = os.path.dirname(src["chemin"]), os.path.splitext(os.path.basename(src["chemin"]))[0]
    vbase = os.path.splitext(nom_propose)[0]
    out, ecartees, nfos = [], [], []
    for a in sorted(R.annexes(dossier)):
        p = os.path.join(dossier, a)
        if os.path.islink(p):
            ecartees.append(a)
            continue
        if src["type"] == "episode" and not a.startswith(base):
            continue
        role = "nfo" if a.lower().endswith(".nfo") else "sous-titre" if SOUS_TITRES.search(a) else "image" if IMAGES.search(a) else None
        if role is None:
            ecartees.append(a)
        elif role == "nfo":
            nfos.append(a)
        else:
            out.append({"role": role, "source": p, "nom_propose": nom_annexe(nom_propose, base, a), "taille": os.path.getsize(p)})
    nfos.sort(key=lambda a: (not a.startswith(base), a))
    if src["type"] == "film":
        bon = next((a for a in nfos if src.get("tmdb") in nfo_tmdb(os.path.join(dossier, a))), None)
        ecartees += [a for a in nfos if a != bon]
        if bon:
            out.insert(0, {"role": "nfo", "source": os.path.join(dossier, bon), "nom_propose": vbase + ".nfo",
                           "taille": os.path.getsize(os.path.join(dossier, bon))})
        elif src.get("tmdb"):
            c = "https://www.themoviedb.org/movie/%d\n" % src["tmdb"]
            out.insert(0, {"role": "nfo", "source": None, "genere": True, "contenu": c, "nom_propose": vbase + ".nfo",
                           "taille": len(c.encode()), "sha256": hashlib.sha256(c.encode()).hexdigest()})
    else:
        for a in nfos[:1]:
            out.insert(0, {"role": "nfo", "source": os.path.join(dossier, a), "nom_propose": vbase + ".nfo", "taille": os.path.getsize(os.path.join(dossier, a))})
        ecartees += nfos[1:]
    return out, sorted(ecartees)


def videos_du_dossier(d):
    try:
        return sorted(os.path.join(d, f) for f in os.listdir(d) if R.VIDEO.search(f) and not re.search(r"(trailer|sample|bande-annonce)", f, re.I))
    except OSError:
        return []


def autres_copies(src, registre=None):
    """Toutes les AUTRES copies connues du titre, pour que la box n'efface jamais la dernière : l'autre emplacement de la station (même
    dossier sur le Trident ou dans movies/ du pool), le lien AllDebrid d'origine noté par le rapatriement, les copies vérifiées sur les
    disques de la box (registre des copies). Un lien n'est jamais compté comme un exemplaire (« exemplaire » : false)."""
    out = []
    if src["type"] == "film" and src.get("chemin"):
        dossier = os.path.basename(os.path.dirname(src["chemin"]))
        for lieu, racine in (("trident", R.TRIDENT_FILMS), ("pool", os.path.join(R.POOL, "movies"))):
            d = os.path.join(racine, dossier)
            for v in videos_du_dossier(d):
                if os.path.realpath(v) == os.path.realpath(src["chemin"]):
                    continue
                if R.est_lien_debrid(v):
                    etat, _ = etat_lien(os.readlink(v))
                    out.append({"lieu": "lien", "chemin": v, "etat": etat, "exemplaire": False})
                elif os.path.isfile(v):
                    out.append({"lieu": lieu, "chemin": v, "taille": os.path.getsize(v), "exemplaire": True})
    e = (R.lire_json(REGISTRE_RAPATRIEMENT, {}) or {}).get(src["cle"]) or {}
    if e.get("cible_origine"):
        etat, _ = etat_lien(e["cible_origine"])
        out.append({"lieu": "lien", "cible": e["cible_origine"], "etat": etat, "exemplaire": False, "note": "lien d'origine avant « Garder »"})
    ids = src.get("ids") or {}
    for c in (registre or {}).get("copies", {}).values():
        if c.get("etat") == "verifie" and same_titre(c.get("ids") or {}, ids):
            out.append({"lieu": "box", "disque": c["disque"], "chemin": c["chemin"], "taille": c["taille"], "exemplaire": True})
    return out


def same_titre(a, b):
    if a.get("tmdb_id") and b.get("tmdb_id") and a.get("tmdb_id") == b.get("tmdb_id"):
        return a.get("saison") == b.get("saison") and a.get("episode") == b.get("episode")
    if a.get("tvdb_id") and b.get("tvdb_id") and a.get("tvdb_id") == b.get("tvdb_id"):
        return a.get("saison") == b.get("saison") and a.get("episode") == b.get("episode")
    return False


# ---------------------------------------------------------------------------------------------------------------- inventaire de la box (format v1)
_HAUT = ("version", "releve", "box", "lecture_en_cours", "disques")
_DISQUE = ("id", "nom", "montage", "present", "systeme", "ecriture", "taille", "libre", "statut", "vu_le", "fichiers", "fichiers_complets",
           "source_racine", "perimetre")


def _rel_ok(c, racine_permise=False):
    return isinstance(c, str) and ((racine_permise and c == ".") or (c and not c.startswith("/") and ".." not in c.split("/") and "\x00" not in c))


def lire_inventaire(fichier=None):
    """Inventaire de la box, format version 1 (FORMAT-DEMANDES.md § 4), validé. Refus du fichier entier : absent, illisible, version
    inconnue, champ manquant ou de type inattendu, plus de 2 Mo (jamais lu en partie : un fichier tronqué ne doit pas faire croire à un
    disque vide). « copies » absent = false (aucune autorisation)."""
    try:
        with open(fichier or INVENTAIRE, "rb") as h:
            brut = h.read(INVENTAIRE_MAX + 1)
        if len(brut) > INVENTAIRE_MAX:
            raise Refus("relevé de la box trop gros (plus de 2 Mo) : fichier entier refusé, rien n'en est déduit (aucun disque n'est tenu pour vide)")
        inv = json.loads(brut.decode("utf-8"))
    except FileNotFoundError:
        raise Refus("inventaire de la box absent : disque et place inconnus")
    except (OSError, ValueError) as e:
        raise Refus("inventaire de la box illisible (%s)" % type(e).__name__)
    if not isinstance(inv, dict) or inv.get("version") != VERSION_INVENTAIRE or isinstance(inv.get("version"), bool):
        raise Refus("inventaire de la box : version inconnue (%r)" % (inv.get("version") if isinstance(inv, dict) else None,))
    manque = [c for c in _HAUT if c not in inv]
    if manque or not isinstance(inv["disques"], list) or not isinstance(inv["releve"], (int, float)) or isinstance(inv["releve"], bool):
        raise Refus("inventaire de la box incomplet (%s)" % (", ".join(manque) or "types"))
    for i, d in enumerate(inv["disques"]):
        ou = "inventaire de la box : disque %d" % (i + 1)
        if not isinstance(d, dict) or [c for c in _DISQUE if c not in d]:
            raise Refus(ou + " incomplet")
        d.setdefault("copies", False)
        if d["statut"] not in STATUTS_BOX or not all(isinstance(d[c], bool) for c in ("present", "ecriture", "fichiers_complets", "source_racine", "copies")):
            raise Refus(ou + " de forme inattendue")
        if d["vu_le"] is not None and (not isinstance(d["vu_le"], (int, float)) or isinstance(d["vu_le"], bool)):
            raise Refus(ou + " : « vu_le » doit être une heure Unix en secondes")
        if not isinstance(d["perimetre"], list) or not all(_rel_ok(x, True) for x in d["perimetre"]):
            raise Refus(ou + " : « perimetre » doit lister des dossiers relatifs au volume")
        if not isinstance(d["fichiers"], list) or not all(isinstance(f, dict) and _rel_ok(f.get("chemin")) and isinstance(f.get("taille"), int)
                                                          for f in d["fichiers"]):
            raise Refus(ou + " : « fichiers » doit lister {chemin relatif, taille, modifie}")
        if "titres" in d and not isinstance(d["titres"], list):
            raise Refus(ou + " : « titres » doit être une liste")
    return inv


def dans_perimetre(d, chemin):
    """Le chemin (relatif au volume) est-il dans un dossier relevé ? Hors périmètre, rien n'est déduit."""
    c = cle_nom(chemin)
    return any(p == "." or c.startswith(cle_nom(p.rstrip("/")) + "/") for p in d.get("perimetre") or [])


def box_a(d, chemin, dossier=False):
    """Le disque porte-t-il ce fichier (ou, dossier=True, un fichier sous ce dossier) ? True, False, ou None quand on ne peut PAS le
    savoir : disque absent, hors du périmètre relevé, ou relevé incomplet. Comparaison sans casse ni forme Unicode."""
    if not d.get("present"):
        return None
    c = cle_nom(chemin.rstrip("/"))
    for f in d.get("fichiers") or []:
        fc = cle_nom(f["chemin"])
        if (fc.startswith(c + "/") if dossier else fc == c):
            return True
    return False if d.get("fichiers_complets") and dans_perimetre(d, chemin + ("/x" if dossier else "")) else None


def choisir_disque(inv, voulu, besoin, plus_gros=0):
    """-> (disque, libre_apres). Reçoit une copie seulement un disque avec un uuid:, présent, statut « connu » ET « copies » à true (D7),
    déjà rangé (source_racine false), en écriture, d'un relevé de moins de 24 h ; en FAT32 (vfat), aucun fichier de plus de 4 Go.
    « auto » : celui qui a le plus de place (D6). Place : libre - besoin >= marge D4."""
    age = maintenant_s() - inv["releve"]
    if age > RELEVE_MAX_S or age < -3600:
        raise Refus("relevé de la box de plus de 24 h (ou daté du futur) : affichage seulement, aucune copie")
    marge = marge_box_octets()
    def apte(d):
        if not (isinstance(d.get("id"), str) and RX_UUID.match(d["id"])):
            return "disque sans UUID"
        if not d["present"]:
            return "disque absent"
        if d["statut"] != "connu":
            return "disque « %s » : il faut d'abord un oui (question sur la box)" % d["statut"]
        if d.get("copies") is not True:
            return "copies non autorisées sur ce disque : il faut d'abord un oui (question sur la box)"
        if d["source_racine"]:
            return "ce disque doit d'abord être rangé"
        if not d["ecriture"]:
            return "disque en lecture seule"
        if str(d.get("systeme") or "").lower() == "vfat" and plus_gros > FAT_MAX:
            return "disque en FAT32 : un fichier de plus de 4 Go ne peut pas y être écrit"
        if not isinstance(d.get("libre"), int):
            return "place libre inconnue"
        return None
    if voulu == "auto":
        candidats = [d for d in inv["disques"] if apte(d) is None]
        if not candidats:
            raisons = sorted({apte(d) for d in inv["disques"]})
            raise Refus("aucun disque de la box ne peut recevoir cette copie (%s)" % ("; ".join(raisons) or "aucun disque"))
        d = max(candidats, key=lambda x: x["libre"])
    else:
        d = next((x for x in inv["disques"] if isinstance(x.get("id"), str) and x["id"].lower() == voulu.lower()), None)
        if d is None:
            raise Refus("disque %s inconnu de l'inventaire" % voulu)
        raison = apte(d)
        if raison:
            raise Refus(raison)
    apres = d["libre"] - besoin
    if apres < marge:
        raise Refus("place insuffisante sur le disque %s : %s à copier, %s libres, %s doivent rester libres"
                    % (d.get("nom") or d["id"], go_fr(besoin), go_fr(d["libre"]), go_fr(marge)))
    return d, apres


# ---------------------------------------------------------------------------------------------------------------- collision de noms
def collision_radarr(src, base):
    """Un AUTRE film de Radarr donnerait-il le même dossier (même titre français et même année, sans casse ni forme Unicode) ? GET seul."""
    try:
        films = R.radarr("GET", "/movie") or []
    except Exception:
        return None
    c = cle_nom(base)
    for m in films:
        if m.get("tmdbId") != src.get("tmdb") and cle_nom(base_film(titre_du_film(m)[0], m.get("year"))) == c:
            return "même nom que « %s » (tmdb %s)" % (m.get("title"), m.get("tmdbId"))
    return False


def occupe_par_autre(d, reg, dossier, tmdb):
    """Dossier du disque déjà pris par un AUTRE titre ? -> (True|False|None, raison). Registre des copies (titre connu par son tmdb) et
    inventaire (titres[] puis fichiers). None : on ne peut pas le savoir (hors périmètre) ; le receveur revérifie sur le disque."""
    cd = cle_nom(dossier) + "/"
    for c in reg.get("copies", {}).values():
        if c["disque"].lower() == d["id"].lower() and c["etat"] != "retire" and cle_nom(c["chemin"]).startswith(cd):
            return (c.get("tmdb") != tmdb), ("registre : %s" % c["chemin"])
    for t in d.get("titres") or []:
        if any(cle_nom(f).startswith(cd) for f in t.get("fichiers") or [] if isinstance(f, str)):
            return (t.get("tmdb") != tmdb), "inventaire : %s" % (t.get("titre_fr") or t.get("titre"))
    r = box_a(d, dossier, dossier=True)
    return r, "inventaire : fichiers d'un titre inconnu" if r else ("hors du périmètre relevé" if r is None else "libre")


# ---------------------------------------------------------------------------------------------------------------- preparer
def preparer(cle, appliquer=False, disque="auto", inventaire=None, registre_f=None):
    """-> manifeste (dict). Simulation : pas d'empreinte, rien d'écrit. Application : sha256 complets puis manifeste écrit.
    Le nom proposé est calculé ICI, une seule fois, puis inscrit au registre avec la copie : si Radarr change le titre plus tard,
    rien n'est renommé (le chemin fait partie de l'identité de la copie)."""
    if dans_fenetre():
        raise Refus("entre %s et %s : rien ne se prépare (plage de nuit)" % FENETRE)
    if disque != "auto" and not RX_UUID.match(disque or ""):
        raise Refus("disque attendu : auto ou uuid:<UUID>")
    src = resoudre(cle)
    if src["origine"] == "lien":
        raise Refus(MSG_LIEN)
    if src["origine"] in ("aucune", "introuvable"):
        raise Refus(src["raison"])
    if src["type"] == "episode" and appliquer and not LOT_SAISONS_OUVERT:
        raise Refus("seul le film est ouvert au premier lot (D3) : les épisodes et saisons viendront ensuite")
    ext = os.path.splitext(src["chemin"])[1] or ".mkv"
    collision = {"radarr": None, "disque": None, "tmdb_ajoute": False}
    if src["type"] == "film":
        nom = nom_film(src["titre_fr"], src.get("annee"), ext, src.get("edition"))
        r = collision_radarr(src, base_film(src["titre_fr"], src.get("annee")))
        collision["radarr"] = r or (None if r is None else False)
        if r:
            nom = nom_film(src["titre_fr"], src.get("annee"), ext, src.get("edition"), tmdb=src.get("tmdb"))
            collision["tmdb_ajoute"] = True
    else:
        nom = nom_episode(src["titre_fr"], src.get("annee"), src.get("saison") or 0, src.get("episode") or 0, ext)
    ann, ecartees = annexes_de(src, nom)
    besoin = src["taille"] + sum(a["taille"] for a in ann)
    plus_gros = max([src["taille"]] + [a["taille"] for a in ann])
    try:
        reg = lire_registre(registre_f)
    except RegistreIllisible:
        if appliquer:
            raise Refus("registre des copies illisible : aucune préparation tant qu'il n'est pas réparé")
        reg = {"copies": {}}
    cible = {"disque": None, "controle": "non fait"}
    try:
        inv = lire_inventaire(inventaire)
        d, apres = choisir_disque(inv, disque, besoin, plus_gros)
        deja = [c for c in reg.get("copies", {}).values() if c.get("disque", "").lower() == d["id"].lower()
                and c.get("etat") in ("en_cours", "verifie", "retrait_en_cours") and same_titre(c.get("ids") or {}, src["ids"])]
        deja += [{"chemin": f} for t in d.get("titres") or [] if src["type"] == "film" and t.get("tmdb") == src.get("tmdb")
                 for f in (t.get("fichiers") or [])[:1]]
        if deja:
            raise Refus("ce titre est déjà sur le disque %s (%s)" % (d.get("nom") or d["id"], deja[0]["chemin"]))
        if src["type"] == "film":
            dossier = nom.rsplit("/", 1)[0]
            pris, raison = occupe_par_autre(d, reg, dossier, src.get("tmdb"))
            if pris and not collision["tmdb_ajoute"]:
                nom = nom_film(src["titre_fr"], src.get("annee"), ext, src.get("edition"), tmdb=src.get("tmdb"))
                collision["tmdb_ajoute"] = True
                ann, ecartees = annexes_de(src, nom)
                dossier = nom.rsplit("/", 1)[0]
                pris2, raison2 = occupe_par_autre(d, reg, dossier, src.get("tmdb"))
                if pris2 or box_a(d, nom):
                    raise Refus("nom déjà pris sur le disque, même avec l'identifiant TMDb (%s) : jamais d'écrasement" % raison2)
            elif pris:
                raise Refus("nom déjà pris sur le disque (%s) : jamais d'écrasement" % raison)
            collision["disque"] = raison if pris else ("libre" if pris is False else "inconnu (%s) : vérifié par le receveur avant de ranger" % raison)
        cible = {"disque": d["id"], "nom": d.get("nom"), "systeme": d.get("systeme"), "choix": disque, "libre": d["libre"],
                 "marge": marge_box_octets(), "libre_apres": apres, "releve": inv["releve"], "controle": "fait"}
    except Refus as e:
        if appliquer or any(x in str(e) for x in ("place insuffisante", "déjà sur le disque", "déjà pris", "FAT32", "rangé")):
            raise
        cible["controle"] = "non fait : %s" % e
    envoi_s, controle_s = besoin / (DEBIT_ENVOI_MO * 1e6), besoin / (DEBIT_CONTROLE_MO * 1e6)
    m = {"version": VERSION_MANIFESTE, "id": None, "cree": iso(), "cle": cle, "type": src["type"], "titre": src["titre"],
         "titre_fr": src["titre_fr"], "titre_origine": src.get("titre_origine"), "titre_source": src["titre_source"],
         "titre_raison": src.get("titre_raison"), "tmdb": src.get("tmdb"), "ids": src["ids"], "annee": src.get("annee"),
         "source": {"origine": src["origine"], "chemin": src["chemin"], "chemin_arr": src["chemin_arr"], "fichier_id": src.get("fichier_id"),
                    "taille": src["taille"], "mtime_ns": src["mtime_ns"], "sha256": None, "empreinte": "complete"},
         "nom_propose": nom, "nom_calcule_le": iso(), "nom_origine": os.path.basename(src["chemin"]), "edition": src.get("edition"),
         "collision": collision, "annexes": ann, "annexes_ecartees": ecartees, "autres_copies": autres_copies(src, reg),
         "cible": cible, "total_octets": besoin,
         "estimation": {"debit_envoi_mo_s": DEBIT_ENVOI_MO, "debit_mesure": False, "envoi_min": round(envoi_s / 60, 1),
                        "controle_box_min": round(controle_s / 60, 1), "total_min": round((envoi_s + controle_s) / 60, 1)},
         "regles": {"a_l_octet": True, "reencodage": False, "station_garde_l_original": True, "lot": 1 if src["type"] == "film" else 2}}
    if src.get("avertissement"):
        m["avertissement"] = src["avertissement"]
    if not appliquer:
        m["simulation"] = True
        return m
    st = os.stat(src["chemin"])
    m["source"]["sha256"] = sha256_fichier(src["chemin"])
    if os.stat(src["chemin"]).st_mtime_ns != st.st_mtime_ns or os.path.getsize(src["chemin"]) != src["taille"]:
        raise Refus("la source a changé pendant le calcul de l'empreinte : rien d'écrit")
    for a in ann:
        if a.get("source"):
            a["sha256"] = sha256_fichier(a["source"])
    m["id"] = "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), hashlib.sha256((cle + m["source"]["sha256"]).encode()).hexdigest()[:8])
    for x in (DONNEES, MANIFESTES):
        os.makedirs(x, mode=0o700, exist_ok=True)
    R.ecrire_json(os.path.join(MANIFESTES, m["id"] + ".json"), m, mode=0o600)
    return m


# ---------------------------------------------------------------------------------------------------------------- registre des copies
def registre_vide():
    return {"version": VERSION_REGISTRE, "copies": {}}


def chemin_volume_ok(c):
    return isinstance(c, str) and c and not c.startswith("/") and "\\" not in c and ".." not in c.split("/") \
        and cle_nom(c.split("/")[0]) in (cle_nom("Films"), cle_nom("Séries")) and "\x00" not in c


def id_copie(disque, chemin):
    """Identité d'une copie : le disque et le CHEMIN (comparé sans casse ni forme Unicode, comme le disque lui-même)."""
    return hashlib.sha256(("%s\0%s" % (disque.lower(), cle_nom(chemin))).encode()).hexdigest()[:16]


def valider_entree(e):
    return isinstance(e, dict) and isinstance(e.get("disque"), str) and RX_UUID.match(e["disque"]) and chemin_volume_ok(e.get("chemin")) \
        and isinstance(e.get("taille"), int) and e["taille"] >= 0 and not isinstance(e["taille"], bool) \
        and e.get("etat") in ETATS_COPIE and (e.get("sha256") is None or (isinstance(e["sha256"], str) and RX_SHA.match(e["sha256"]))) \
        and isinstance(e.get("source"), dict)


def lire_registre(chemin=None):
    """Registre des copies (station : source de vérité) -> dict. Absent : vide. Illisible ou de forme inattendue : RegistreIllisible."""
    p = chemin or REGISTRE
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return registre_vide()
    except (OSError, ValueError) as e:
        raise RegistreIllisible("registre des copies illisible (%s)" % type(e).__name__)
    if not isinstance(d, dict) or d.get("version") != VERSION_REGISTRE or not isinstance(d.get("copies"), dict) \
            or not all(valider_entree(e) and k == id_copie(e["disque"], e["chemin"]) for k, e in d["copies"].items()):
        raise RegistreIllisible("registre des copies de forme inattendue")
    return d


def maj_registre(fn, chemin=None, evenement=""):
    """Lecture-modification-écriture sous flock, écriture atomique en 0600 dans un dossier 0700, trace de chaque entrée changée dans
    registre-historique.jsonl. fn(reg) modifie reg en place. Registre illisible : rien n'est écrit (RegistreIllisible)."""
    p = chemin or REGISTRE
    d = os.path.dirname(p)
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    with open(p + ".verrou", "a") as v:
        os.chmod(p + ".verrou", 0o600)
        fcntl.flock(v, fcntl.LOCK_EX)
        reg = lire_registre(p)
        avant = json.loads(json.dumps(reg))
        r = fn(reg)
        if reg == avant:
            return r
        for k, e in reg["copies"].items():
            if not valider_entree(e) or k != id_copie(e["disque"], e["chemin"]):
                raise ValueError("entrée de registre invalide : rien d'écrit")
        R.ecrire_json(p, reg, mode=0o600)
        R.fsync_dossier(d)
        h = os.path.join(d, "registre-historique.jsonl")
        with open(h, "a", encoding="utf-8") as f:
            os.chmod(h, 0o600)
            for k in sorted(set(avant["copies"]) | set(reg["copies"])):
                if avant["copies"].get(k) != reg["copies"].get(k):
                    f.write(json.dumps({"id": k, "evenement": evenement, "date": iso(), "entree": reg["copies"].get(k)}, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return r


def inscrire_copie(manifeste, disque, chemin=None, registre_f=None):
    """Copie qui commence (état « en_cours ») : disque « uuid:… », chemin relatif au volume (par défaut le nom proposé du manifeste, calculé
    une fois à la préparation ; il n'est plus jamais recalculé). L'entrée porte le tmdb et les titres (copies_connues, inventaire titres[])."""
    chemin = nfc(chemin or manifeste["nom_propose"])
    if not RX_UUID.match(disque or "") or not chemin_volume_ok(chemin):
        raise Refus("disque ou chemin invalide")
    s = manifeste["source"]
    if not s.get("sha256"):
        raise Refus("manifeste sans empreinte : préparer avec --appliquer d'abord")
    k = id_copie(disque, chemin)
    def fn(reg):
        ex = reg["copies"].get(k)
        if ex and ex["etat"] != "retire":
            raise Refus("copie déjà inscrite (%s)" % ex["etat"])
        reg["copies"][k] = {"id": k, "disque": disque, "chemin": chemin, "taille": s["taille"], "sha256": s["sha256"],
                            "tmdb": manifeste.get("tmdb"), "ids": manifeste.get("ids") or {}, "titre": manifeste.get("titre"),
                            "titre_fr": manifeste.get("titre_fr"), "titre_origine": manifeste.get("titre_origine"), "manifeste": manifeste.get("id"),
                            "source": {"origine": s["origine"], "chemin": s["chemin"], "taille": s["taille"], "mtime_ns": s.get("mtime_ns")},
                            "date": iso(), "etat": "en_cours", "retrait": {"station": None, "box": None}}
    maj_registre(fn, registre_f, "en_cours")
    return k


def marquer_verifie(k, taille, sha256, registre_f=None):
    """Le receveur de la box a relu le fichier : même taille ET même sha256 que la source, sinon refus (l'entrée reste « en_cours »)."""
    def fn(reg):
        e = reg["copies"].get(k)
        if not e or e["etat"] != "en_cours":
            raise Refus("aucune copie en cours sous cet identifiant")
        if taille != e["taille"] or sha256 != e["sha256"]:
            raise Refus("taille ou empreinte relue sur la box différente de la source")
        e.update(etat="verifie", verifie_le=iso())
    maj_registre(fn, registre_f, "verifie")


def abandonner_copie(k, registre_f=None):
    """Copie jamais vérifiée (coupure, refus du receveur) : l'entrée « en_cours » est retirée. Rien n'existe sur le disque à protéger."""
    def fn(reg):
        e = reg["copies"].get(k)
        if not e or e["etat"] != "en_cours":
            raise Refus("seule une copie en cours peut être abandonnée")
        reg["copies"].pop(k)
    maj_registre(fn, registre_f, "abandon")


def accord_station(k, exiger_source=True, registre_f=None):
    """Retrait, étape 1 : l'accord de la STATION est inscrit (« verifie » -> « retrait_en_cours »). exiger_source (effacement après une
    lecture) : seulement si source_existe répond oui à cet instant. Ensuite seulement, la box efface puis confirme."""
    if exiger_source:
        e = lire_registre(registre_f)["copies"].get(k)
        oui, raison = source_existe(e["disque"], e["chemin"], registre_f) if e else (False, "copie inconnue")
        if not oui:
            raise Refus("accord de la station refusé : %s" % raison)
    def fn(reg):
        e = reg["copies"].get(k)
        if not e or e["etat"] != "verifie":
            raise Refus("seule une copie vérifiée peut entrer en retrait")
        e["retrait"]["station"] = iso()
        e["etat"] = "retrait_en_cours"
    maj_registre(fn, registre_f, "retrait:station")


def confirmer_box(k, registre_f=None):
    """Retrait, étape 2 : la BOX confirme qu'elle a effacé (ou mis en corbeille) le fichier : « retrait_en_cours » -> « retire »."""
    def fn(reg):
        e = reg["copies"].get(k)
        if not e or e["etat"] != "retrait_en_cours":
            raise Refus("aucun retrait en cours sous cet identifiant (l'accord de la station vient d'abord)")
        e["retrait"]["box"] = iso()
        e.update(etat="retire", retire_le=iso(), retire_par="box")
    maj_registre(fn, registre_f, "retrait:box")


def trancher_par_inventaire(inv, registre_f=None):
    """Retraits sans confirmation de la box : l'inventaire suivant tranche, jamais de « retire » supposé. Pour chaque entrée
    « retrait_en_cours » d'un disque de l'inventaire : fichier absent d'après un relevé complet de son périmètre -> « retire » ; fichier
    présent avec la taille inscrite -> « verifie » (retrait non fait) ; sinon (disque absent, hors périmètre, autre taille) : inchangé.
    -> {id: nouvel état} des entrées changées."""
    age = maintenant_s() - inv["releve"]
    if age > RELEVE_MAX_S or age < -3600:
        return {}
    disques = {d["id"].lower(): d for d in inv["disques"] if isinstance(d.get("id"), str)}
    def fn(reg):
        out = {}
        for k, e in reg["copies"].items():
            d = disques.get(e["disque"].lower())
            if e["etat"] != "retrait_en_cours" or not d:
                continue
            f = next((f for f in d.get("fichiers") or [] if cle_nom(f["chemin"]) == cle_nom(e["chemin"])), None) if d.get("present") else None
            if f and f["taille"] == e["taille"]:
                e["etat"], e["retrait"]["station"] = "verifie", None
                out[k] = "verifie"
            elif f is None and box_a(d, e["chemin"]) is False:
                e.update(etat="retire", retire_le=iso(), retire_par="inventaire")
                out[k] = "retire"
        return out
    return maj_registre(fn, registre_f, "inventaire")


def monte(origine):
    """Le disque de la station qui porte la source est-il monté ? Trident : sa racine ; pool : le montage mergerfs."""
    racine = R.TRIDENT_RACINE if origine == "trident" else R.POOL
    return os.path.ismount(racine) or racine in MONTES_ESSAI


def journal(m):
    """Raison d'un « non » : sur la sortie d'erreur, et au journal de l'outil si son dossier existe (jamais créé par une lecture)."""
    print(m, file=sys.stderr)
    if os.path.isdir(DONNEES):
        try:
            with open(os.path.join(DONNEES, "journal.log"), "a", encoding="utf-8") as f:
                f.write("%s %s\n" % (time.strftime("%F %T"), m))
        except OSError:
            pass


def source_existe(disque, chemin, registre_f=None):
    """Lecture seule. -> (oui, raison). Oui seulement si une copie « verifie » (ou « retrait_en_cours ») de ce disque et de ce chemin est au
    registre ET si, à cet instant, le disque de la station qui porte la source est monté, la source est un vrai fichier (pas un lien) et
    a la taille inscrite. Même taille mais autre date de modification : remplacée par une autre version -> non. Tout doute : non."""
    try:
        if not RX_UUID.match(disque or "") or not chemin_volume_ok(chemin):
            return False, "disque ou chemin invalide"
        e = lire_registre(registre_f)["copies"].get(id_copie(disque, chemin))
        if not e:
            return False, "copie inconnue du registre"
        if e["etat"] not in ("verifie", "retrait_en_cours"):
            return False, "copie %s" % e["etat"]
        s = e["source"]
        p = s.get("chemin")
        if not monte(s.get("origine")):
            return False, "disque de la station non monté (%s)" % s.get("origine")
        if not isinstance(p, str) or not os.path.isabs(p) or not os.path.lexists(p):
            return False, "source absente de la station"
        if os.path.islink(p) or not os.path.isfile(p):
            return False, "la source n'est plus un vrai fichier (lien)"
        st = os.stat(p)
        if st.st_size != e["taille"]:
            return False, "source remplacée par une autre version (taille %d au lieu de %d)" % (st.st_size, e["taille"])
        if s.get("mtime_ns") and st.st_mtime_ns != s["mtime_ns"]:
            return False, "source remplacée par une autre version (même taille, autre date de modification)"
        return True, "source présente (%s)" % s.get("origine")
    except Exception as x:
        return False, "lecture impossible (%s)" % type(x).__name__


# ---------------------------------------------------------------------------------------------------------------- demandes de la page
CHAMPS_DEMANDE = {"v", "id", "action", "type", "tmdb", "tvdb", "saison", "disque", "demande_le", "origine", "profil", "cible"}
RX_ID_DEMANDE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
ACTIONS = ("copier", "annuler")


def valider_demande(d):
    """Demande de la page (DONNÉES non fiables) -> demande reconstruite champ par champ ; Refus sinon. Aucun chemin n'est accepté.
    « profil » est écrit par le serveur de la page (jamais repris du navigateur) ; le profil Enfants est refusé ici aussi (la page répond
    déjà 403 et masque l'écran). Pour « annuler », le contrôle du profil de la demande visée se fait par verifier_annulation()."""
    if not isinstance(d, dict):
        raise Refus("demande : pas un objet")
    if set(d) - CHAMPS_DEMANDE:
        raise Refus("demande : champ inconnu (%s)" % ", ".join(sorted(set(d) - CHAMPS_DEMANDE))[:80])
    if d.get("v") != 1:
        raise Refus("demande : version inconnue")
    if not isinstance(d.get("id"), str) or not RX_ID_DEMANDE.match(d["id"]):
        raise Refus("demande : identifiant invalide")
    if d.get("action") not in ACTIONS:
        raise Refus("demande : action inconnue")
    if d.get("origine") != "page" or not isinstance(d.get("profil"), str) or not re.match(r"^[a-z0-9_-]{1,32}$", d["profil"]):
        raise Refus("demande : origine ou profil invalide")
    if PROFIL_ENFANTS in d["profil"]:
        raise Refus("profil Enfants : aucune copie sur la box depuis ce profil")
    out = {"v": 1, "id": d["id"], "action": d["action"], "origine": "page", "profil": d["profil"]}
    if isinstance(d.get("demande_le"), str) and re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", d["demande_le"]):
        out["demande_le"] = d["demande_le"]
    if d["action"] == "annuler":
        if not isinstance(d.get("cible"), str) or not RX_ID_DEMANDE.match(d["cible"]):
            raise Refus("demande : « annuler » sans identifiant de demande")
        out["cible"] = d["cible"]
        return out
    def ent(k):
        v = d.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and 0 < v < 10 ** 9 else None
    if d.get("disque") != "auto" and not (isinstance(d.get("disque"), str) and RX_UUID.match(d["disque"])):
        raise Refus("demande : disque attendu « auto » ou « uuid:… »")
    out["disque"] = d["disque"]
    if d.get("type") == "movie" and ent("tmdb") and "saison" not in d and "tvdb" not in d:
        out.update(type="movie", tmdb=ent("tmdb"))
        return out
    if d.get("type") == "tv" and (ent("tvdb") or ent("tmdb")) and isinstance(d.get("saison"), int) and 0 <= d["saison"] < 1000:
        if not LOT_SAISONS_OUVERT:
            raise Refus("demande : les saisons ne sont pas encore ouvertes (D3, second lot)")
        out.update(type="tv", saison=d["saison"], **({"tvdb": ent("tvdb")} if ent("tvdb") else {"tmdb": ent("tmdb")}))
        return out
    raise Refus("demande : type et identifiants attendus (movie + tmdb, ou tv + tvdb/tmdb + saison)")


def verifier_annulation(d, visee):
    """« annuler » : la demande visée (déjà validée, ou None si la station ne la connaît pas) doit venir du MÊME profil. Refus sinon,
    avec un texte affichable. Rien n'est annulé sur un refus."""
    if visee is None:
        raise Refus("demande à annuler inconnue de la station : rien n'est annulé")
    if visee.get("id") != d.get("cible"):
        raise Refus("demande à annuler inconnue de la station : rien n'est annulé")
    if visee.get("profil") != d.get("profil"):
        raise Refus("cette demande a été faite depuis un autre profil : seul ce profil peut l'annuler")
    return d


def lire_visee(f):
    """Demande visée par une annulation, relue et validée ; None si absente ou illisible (inconnue de la station)."""
    try:
        return valider_demande(R.lire_petit_json(f, 4096))
    except (Refus, R.Refus, ValueError, OSError):
        return None


def cle_de_demande(d):
    """Demande validée « copier movie » -> clé film:<radarrId> par Radarr (GET /movie?tmdbId=), via valider_ticket_externe de rapatrier."""
    t = R.valider_ticket_externe({"type": d["type"], "tmdb": d.get("tmdb")} if d["type"] == "movie" else
                                 {"type": "tv", "tvdb": d.get("tvdb"), "tmdb": d.get("tmdb")})
    if t is None:
        raise Refus("titre inconnu de Radarr/Sonarr")
    return t["cle"]


# ---------------------------------------------------------------------------------------------------------------- ligne de commande
def sortie(d):
    print(json.dumps(d, ensure_ascii=False, indent=1))


def main(a):
    if not a or a[0] not in ("resoudre", "preparer", "source-existe", "demande"):
        print(__doc__)
        return 2
    try:
        if a[0] == "resoudre" and len(a) == 2:
            sortie(resoudre(a[1]))
            return 0
        if a[0] == "preparer" and len(a) >= 3 and (("--simuler" in a) != ("--appliquer" in a)):
            def val(o, defaut):
                return a[a.index(o) + 1] if o in a and a.index(o) + 1 < len(a) else defaut
            sortie(preparer(a[1], "--appliquer" in a, val("--disque", "auto"), val("--inventaire", None)))
            return 0
        if a[0] == "source-existe" and len(a) == 3:
            oui, raison = source_existe(a[1], a[2])
            print("oui" if oui else "non")
            if oui:
                print(raison, file=sys.stderr)
            else:
                journal("source-existe %s : non : %s" % (a[1], raison))
            return 0 if oui else 1
        if a[0] == "demande" and len(a) in (2, 4) and (len(a) == 2 or a[2] == "--visee"):
            brut = R.lire_petit_json(a[1], 4096)
            d = valider_demande(brut)
            if d["action"] == "annuler":
                visee = a[3] if len(a) == 4 else os.path.join(os.path.dirname(os.path.abspath(a[1])), d["cible"] + ".json")
                verifier_annulation(d, lire_visee(visee))
            if d["action"] == "copier":
                d["cle"] = cle_de_demande(d)
            sortie(d)
            return 0
    except (Refus, R.Refus) as e:
        sortie({"refus": str(e)})
        return 1
    except RegistreIllisible as e:
        sortie({"erreur": str(e)})
        return 3
    except R.RESEAU as e:
        sortie({"refus": "Radarr/Sonarr injoignable (%s)" % type(e).__name__})
        return 1
    except ValueError as e:
        sortie({"refus": "fichier illisible (%s)" % str(e)[:80]})
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
