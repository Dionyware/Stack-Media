#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trident-fusion.py (trident-fusion-20261228) : un film du Trident en VF seule, dont une MULTi est DÉJÀ arrivée par AllDebrid et reste
bloquée dans la file de Radarr (« Unable to parse file ») -> un seul fichier, SANS réencodage : l'image, la VO, la VF et les sous-titres
du nouveau fichier, plus les pistes de l'ancienne copie qui n'ont pas d'équivalent au moins aussi bon (ex. VF AC3 5.1 face à une VF AAC
stéréo), recalées du décalage mesuré. C'est la recette d'abord faite à la main sur un film d'animation japonais.

Ce que fait l'outil pour un FILM (Radarr ; les épisodes de Sonarr : plus bas) :
  1. retrouve l'élément de la file (--radarr-id ou --download-id), le fichier arrivé (GET /manualimport : exactement une vidéo, aucun
     autre motif de refus que le nom illisible), la version prise (événement « grabbed » du même identifiant) et l'ancienne copie ;
  2. contrôles, en lecture : pistes des deux fichiers (ffprobe) ; durées égales à DUREE_TOL_S près ; le nouveau fichier apporte bien la
     VO ; image au moins aussi grande et pas de perte du HDR ; décalage entre les deux pistes de même langue (français d'abord) mesuré
     par corrélation croisée (extraits mono 8 kHz de 300 s à 15 %, 50 % et 85 % du film) : corrélation >= 0,85 à chaque endroit et
     décalage constant à 50 ms près (sinon : montage différent, refus) ; place libre sur le Trident ;
  3. --appliquer seulement : copie locale du fichier AllDebrid (docker exec media-radarr cat : le montage n'existe que dans les
     conteneurs), relue et comparée ; fusion par mkvmerge (--sync du décalage sur les pistes reprises de l'ancienne copie) ; contrôle du
     résultat (toutes les pistes attendues, durée, recalage mesuré dans le fichier final ~ 0 ms) ; l'ancienne copie part dans
     <Trident>/.corbeille-doublons/a-garder/<lot>/ (jamais purgé) avec LISEZMOI.txt et retour.json ; nouveau fichier en media:media 664,
     .nfo et sous-titres voisins renommés ; RescanMovie ; l'élément quitte la file (removeFromClient, sans liste noire, sans relance).
Pistes par défaut selon les préférences de jmorin (mêmes règles que pistes-defaut.py) : animés japonais = japonais + ST FR ; prise de
vues réelles = VO + ST FR ; films français = VF ; dessins animés occidentaux = VO + ST FR.

ÉPISODES (trident-fusion-series-20261229, Sonarr, séries sous /data/trident/series) : --sonarr-episode-id N, ou --download-id d'un élément
de la file de Sonarr (un épisode ou une saison entière ; les deux options ensemble : ce seul épisode de ce téléchargement). Chaque
épisode est traité SEUL, avec son verdict : possible / refus / erreur / déjà fait. Rapprochement fichier par fichier entre l'arrivée et
le fichier d'épisode existant (episodefile de Sonarr) : épisodes donnés par Sonarr (GET /manualimport), sinon SxxEyy ou NxNN lus dans le
nom du fichier arrivé, sinon (trident-fusion-absolus-20261229) épisode que Sonarr reconnaît dans ce nom (GET /parse?title=<nom>, lecture
seule : numéro absolu d'animé « Série - 105.mkv »), retenu seulement si la série reconnue est celle de l'élément de file et s'il n'y a
qu'UN épisode (autre série ou plusieurs épisodes : fichier refusé, avec sa raison ; série non reconnue ou Sonarr muet : règles d'avant,
jamais de rapprochement sur le numéro seul), sinon « un seul épisode attendu, un seul fichier » ; jamais un fichier pour deux épisodes ni
deux fichiers pour un épisode. Mêmes contrôles et mêmes refus que pour un film (durées, VO, image, corrélation, décalage constant, place) : un fichier
rattaché au mauvais épisode ne passe pas la corrélation. --appliquer : les épisodes possibles sont fusionnés l'un après l'autre dans UN
lot (<Trident>/.corbeille-doublons/a-garder/<lot>/Séries/<série>/…, retour.json du lot), puis RescanSeries ; l'élément ne quitte la file
(sans liste noire, sans relance) que si TOUS les épisodes du téléchargement sont traités (fusionnés, maintenant ou par un lot précédent)
et vus par Sonarr : un seul épisode refusé et l'élément reste dans la file, le fichier arrivé n'est pas perdu.

Ce qu'il ne fait jamais : aucune recherche, aucune prise de version, aucun réencodage, aucune suppression de l'ancienne copie, aucune
requête d'écriture vers la box. Rien n'est lancé par une minuterie : --appliquer est un geste de jmorin, titre par titre.

usage : python3 -I trident-fusion.py [--simuler | --appliquer] (--radarr-id N | --download-id ID) [--json]
        python3 -I trident-fusion.py [--simuler | --appliquer] (--sonarr-episode-id N | --download-id ID [--sonarr-episode-id N]) [--json]
        python3 -I trident-fusion.py --retour <lot>
        python3 -I trident-fusion.py --comparer <ancien> <nouveau> [--vo CODE] [--animation] [--json]
  --simuler (défaut) : contrôles et plan de fusion, n'écrit RIEN (ni fichier, ni journal, ni Radarr).
  --appliquer        : fait la fusion. Verrou propre (un seul passage à la fois) ; refuse de démarrer si KODI-VERROU est tenu, si le
                       rapatriement travaille (son verrou est tenu, puis gardé pendant la fusion) ou si la box lit ce film.
  --download-id      : cherché dans la file de Radarr, puis dans celle de Sonarr.
  --retour <lot>     : remet l'ancienne copie d'un lot fait par cet outil (retour.json) ; le fichier fusionné n'est pas supprimé, il
                       est rangé dans le lot. L'élément retiré de la file ne revient pas (le fichier AllDebrid n'est pas repris).
                       Lot d'une série : TOUS les épisodes du lot sont remis, puis RescanSeries.
  --comparer         : lecture seule, sans Radarr : mêmes contrôles et même plan sur deux fichiers donnés (chemins de l'hôte ou des
                       conteneurs). --vo : code de la langue d'origine (jpn, eng…) ; --animation : c'est un film d'animation.
  --json             : dernier mot sur la sortie standard = une ligne JSON (verdict, raison, mesures, plan, commande) ; pour Sonarr :
                       verdict d'ensemble et « episodes » : [{episode_id, nom, verdict, raison, mesures, plan, commande…}].
                       Avec --retour : {verdict: « retour fait » | « retour partiel » | « refus » | « report », raison, lot}.
Codes : 0 fusion possible (simulation) ou faite (série : au moins un épisode) ; 1 erreur technique (Radarr, Sonarr, docker, mkvmerge) ;
2 usage ; 3 refus motivé (série : aucun épisode fusionnable) (durées
différentes, décalage non constant, corrélation faible, place insuffisante, piste perdue…) ; 4 report (verrou tenu, lecture en cours).
Journal (--appliquer, --retour) : /var/lib/media-trident-fusion/journal.log. Essais : python3 -I scripts/tests/trident-fusion-test.py.
Variables d'essai : TRIDENT_FUSION_ETAT, _RACINES (JSON {conteneur: hôte}), _CORBEILLE, _TRAVAIL, _MARGE_GO, _COPIE (commande JSON),
_IMAGE, _KODI=non, _KODI_VERROU, _VERROU_RAPATRIEMENT, _PROPRIETAIRE=non ; Radarr : CHAINE_RADARR_URL / CHAINE_RADARR_CLE ; Sonarr :
CHAINE_SONARR_URL / CHAINE_SONARR_CLE."""
import fcntl, importlib.util, json, os, re, shutil, subprocess, sys, time, unicodedata, urllib.error, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
import chaine_lib as cl   # noqa: E402
import lib_commun as lc   # noqa: E402

E = os.environ.get
ETAT = E("TRIDENT_FUSION_ETAT", "/var/lib/media-trident-fusion")
JOURNAL, VERROU = ETAT + "/journal.log", ETAT + "/.verrou"
RACINES = json.loads(E("TRIDENT_FUSION_RACINES") or "null") or {
    "/data/trident/films/": "/srv/media/trident/Films/", "/data/trident/series/": "/srv/media/trident/Séries/"}
TRIDENT = os.path.dirname(os.path.dirname(list(RACINES.values())[0]))            # /srv/media/trident
CORBEILLE = E("TRIDENT_FUSION_CORBEILLE", TRIDENT + "/.corbeille-doublons/a-garder")
TRAVAIL = E("TRIDENT_FUSION_TRAVAIL", TRIDENT + "/.fusion-travail")              # même disque que le film : pose par simple renommage
MARGE = int(float(E("TRIDENT_FUSION_MARGE_GO", "300")) * 1e9)                    # place gardée libre sur le Trident (seuil d'arrêt des copies)
COPIE = json.loads(E("TRIDENT_FUSION_COPIE") or "null") or ["docker", "exec", "media-radarr", "cat"]
COPIE_SERIES = json.loads(E("TRIDENT_FUSION_COPIE") or "null") or ["docker", "exec", "media-sonarr", "cat"]
IMAGE = E("TRIDENT_FUSION_IMAGE", "media-dovi:1")                                # ffmpeg / ffprobe pour un fichier de l'hôte (qualite_lib.IMAGE_SONDE)
CONTENEUR = ["docker", "exec", "-i", "media-bazarr", "nice", "-n", "19", "ionice", "-c3"]   # ffmpeg / ffprobe pour un chemin des conteneurs
KODI_VERROU = E("TRIDENT_FUSION_KODI_VERROU", "/srv/media-stack/KODI-VERROU")
VERROU_RAPATRIEMENT = E("TRIDENT_FUSION_VERROU_RAPATRIEMENT", "/srv/media-stack/config/rapatriement/.verrou")
DUREE_TOL_S = 1.0
EXTRAIT_S, FREQ, FENETRE_S = 300, 8000, 2.0       # extraits mono 8 kHz ; décalage cherché dans +-2 s (les durées sont égales à 1 s près)
ENDROITS = (0.15, 0.50, 0.85)
CORR_MIN, CONSTANCE_MS, RECALAGE_MS = 0.85, 50.0, 5.0
RX_ILLISIBLE = re.compile(r"unable to parse file", re.I)
RX_EXTRAIT = re.compile(r"sample|trailer", re.I)
RX_COMMENTAIRE = re.compile(r"(?i)comment")
RX_SE = re.compile(r"(?i)(?<![a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,3})(?!\d)")        # S01E02, s01.e02
RX_NXNN = re.compile(r"(?i)(?<![a-z0-9])(\d{1,2})x(\d{1,3})(?![a-z0-9])")         # 1x02 (pas « 1920x1080 », pas « x264 »)
RX_DOUBLE = re.compile(r"(?i)(?<![a-z0-9])s\d{1,2}[ ._-]?e\d{1,3}[ ._]?(?:-?e|-)\d{1,3}(?![\dp])")   # S01E01E02, S01E01-E02, S01E01-02
PARSE_S = 20                                       # GET /parse de Sonarr (repli des noms sans SxxEyy ni NxNN)
RESCAN_SERIE_S = 600                               # RescanSeries relit tout le dossier de la série sur le Trident
SANS_PERTE = ("truehd", "mlp", "flac", "alac")
POIDS = {"aac": 1.6, "opus": 1.8, "eac3": 1.3, "ac3": 1.0, "mp3": 1.0, "vorbis": 1.3, "dts": 0.7, "mp2": 0.8}   # débit utile à codec égal
NOM_CODEC = {"aac": "AAC", "ac3": "AC3", "eac3": "EAC3", "dts": "DTS", "truehd": "TrueHD", "flac": "FLAC", "opus": "Opus", "mp3": "MP3",
             "mp2": "MP2", "vorbis": "Vorbis", "alac": "ALAC"}
LANGUES = {"fre": "Français", "eng": "Anglais", "jpn": "Japonais", "ger": "Allemand", "spa": "Espagnol", "ita": "Italien", "kor": "Coréen",
           "chi": "Chinois", "rus": "Russe", "por": "Portugais"}
HDR = ("smpte2084", "arib-std-b67")
ECRIRE = [False]


class Refus(Exception):
    """Refus motivé : la fusion ne doit pas se faire (code 3)."""


class Report(Exception):
    """Le moment est mauvais (verrou, lecture) : à relancer plus tard (code 4)."""


class Panne(Exception):
    """Erreur technique (code 1)."""


def log(m):
    lc.journal(m, JOURNAL if ECRIRE[0] else None, afficher=not SILENCE[0])


SILENCE = [False]


def _pd():
    spec = importlib.util.spec_from_file_location("pistes_defaut", os.path.join(ICI, "pistes-defaut.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PD = _pd()      # regle(), code3(), ORIGINES : les mêmes préférences que le rapport des pistes par défaut


# ---------------------------------------------------------------------------------------------------- lecture des fichiers
def vers_hote(chemin):
    for c, h in RACINES.items():
        if chemin.startswith(c):
            return h + chemin[len(c):]
    return chemin


def lecteur(outil, chemin):
    """-> (commande, chemin vu par la commande). Fichier présent sur l'hôte : image de sonde, dossier monté en lecture seule, sans réseau ;
    sinon (lien AllDebrid, montage des conteneurs) : dans le conteneur Bazarr, qui a les mêmes chemins que Radarr."""
    h = vers_hote(chemin)
    if os.path.isfile(h):
        d, st = os.path.dirname(os.path.abspath(h)), os.stat(h)
        if ":" in d:
            raise Panne("dossier avec « : » dans son nom, non montable : %s" % d)
        return (["docker", "run", "--rm", "-i", "--network", "none", "--user", "%d:%d" % (st.st_uid, st.st_gid), "--cap-drop", "ALL",
                 "--security-opt", "no-new-privileges", "--read-only", "--memory", "768m", "--cpu-shares", "64", "-v", d + ":/e:ro",
                 "--entrypoint", outil, IMAGE], "/e/" + os.path.basename(h))
    return CONTENEUR + [outil], chemin


def sonder(chemin):
    cmd, vu = lecteur("ffprobe", chemin)
    r = subprocess.run(cmd + ["-v", "error", "-show_entries",
                              "format=duration,size,start_time:stream=index,codec_type,codec_name,profile,channels,bit_rate,width,height,color_transfer"
                              ":stream_tags=language,title,BPS:stream_disposition=default,forced,comment,hearing_impaired,attached_pic",
                              "-show_chapters", "-of", "json", vu], capture_output=True, timeout=180)
    if r.returncode != 0:
        raise Panne("ffprobe a échoué sur %s : %s" % (os.path.basename(chemin), r.stderr.decode(errors="replace").strip()[-200:]))
    return fiche(json.loads(r.stdout or b"{}"), chemin)


def fiche(sonde, chemin=""):
    """Sortie de ffprobe -> {duree, taille, chapitres, pistes: [{t, n, codec, profil, langue, canaux, debit, titre, defaut, force, ...}]}.
    n = rang de la piste dans son type (0:a:n de ffmpeg) ; les images jointes (affiches) et les flux de données ne sont pas des pistes."""
    f = sonde.get("format") or {}
    pistes, rang = [], {}
    for s in sonde.get("streams") or []:
        t = {"video": "v", "audio": "a", "subtitle": "s"}.get(s.get("codec_type"))
        d, tags = s.get("disposition") or {}, {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        if not t or d.get("attached_pic"):
            continue
        n = rang.get(t, 0)
        rang[t] = n + 1
        debit = s.get("bit_rate") or tags.get("bps")
        pistes.append({"t": t, "n": n, "codec": (s.get("codec_name") or "").lower(), "profil": s.get("profile") or "",
                       "langue": PD.code3(tags.get("language")), "canaux": int(s.get("channels") or 0),
                       "debit": int(debit) if str(debit or "").isdigit() else 0, "titre": tags.get("title") or "",
                       "defaut": bool(d.get("default")), "force": bool(d.get("forced")) or bool(PD.RE_FORCE.search(tags.get("title") or "")),
                       "commentaire": bool(d.get("comment")) or bool(RX_COMMENTAIRE.search(tags.get("title") or "")),
                       "malentendants": bool(d.get("hearing_impaired")), "l": int(s.get("width") or 0), "h": int(s.get("height") or 0),
                       "hdr": (s.get("color_transfer") or "") in HDR})
    try:
        duree = float(f.get("duration"))
    except (TypeError, ValueError):
        raise Panne("durée illisible dans %s" % os.path.basename(chemin))
    try:
        debut = float(f.get("start_time") or 0)
    except ValueError:
        debut = 0.0
    return {"chemin": chemin, "duree": duree, "debut": debut, "taille": int(f.get("size") or 0), "chapitres": len(sonde.get("chapters") or []), "pistes": pistes}


def extrait(chemin, n, debut, duree):
    """Extrait mono 8 kHz (s16le) de la piste son n, lu sur la sortie de ffmpeg : rien n'est écrit sur le disque.
    aresample=async=1:first_pts=0 : le premier échantillon rendu est EXACTEMENT à `debut` (sans lui, ffmpeg coupe au paquet près : jusqu'à
    32 ms d'erreur avec de l'AC3, mesuré sur les mkv d'essai : -128 / -107 ms pour un décalage réel de -120 ms)."""
    import numpy
    cmd, vu = lecteur("ffmpeg", chemin)
    r = subprocess.run(cmd + ["-v", "error", "-nostdin", "-ss", "%.3f" % debut, "-t", "%.3f" % duree, "-i", vu, "-map", "0:a:%d" % n,
                              "-vn", "-sn", "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", str(FREQ), "-f", "s16le", "-"], capture_output=True, timeout=900)
    if r.returncode != 0:
        raise Panne("ffmpeg a échoué sur %s : %s" % (os.path.basename(chemin), r.stderr.decode(errors="replace").strip()[-200:]))
    return numpy.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], dtype="<i2").astype("float64")


def correlation(ancien, nouveau):
    """-> (décalage en ms à AJOUTER aux temps de l'ancien pour qu'il tombe sur le nouveau, corrélation normalisée 0..1).
    c[L] = somme nouveau[n + L] * ancien[n] ; le sommet L dit que ce qui est à n dans l'ancien est à n + L dans le nouveau."""
    import numpy
    n = min(len(ancien), len(nouveau))
    if n < FREQ * 5:
        return 0.0, 0.0
    a, b = ancien[:n] - ancien[:n].mean(), nouveau[:n] - nouveau[:n].mean()
    norme = float(numpy.sqrt((a * a).sum() * (b * b).sum()))
    if norme <= 0:
        return 0.0, 0.0
    taille = 1 << (2 * n - 1).bit_length()
    c = numpy.fft.irfft(numpy.fft.rfft(b, taille) * numpy.conj(numpy.fft.rfft(a, taille)), taille)
    m = int(FENETRE_S * FREQ)
    c = numpy.concatenate((c[-m:], c[:m + 1]))
    i = int(c.argmax())
    return (i - m) * 1000.0 / FREQ, float(c[i]) / norme


def mesurer(f_ancien, n_ancien, f_nouveau, n_nouveau, lire=None):
    """Décalage aux ENDROITS du film -> [(position en s, décalage ms, corrélation)].
    ffmpeg compte le temps depuis le DÉBUT du fichier (format.start_time, négatif quand une piste a un délai de codec : -21 ms pour de
    l'AAC, -5 ms pour de l'AC3). Deux fichiers qui ne commencent pas au même instant sont donc lus avec deux origines : l'écart des débuts
    est rendu à la mesure, qui devient un décalage en temps ABSOLU, celui que mkvmerge --sync applique (vérifié par les essais : -120 ms
    retrouvés à 1 ms près entre un AC3 et un AAC, là où la mesure brute donne -104 ms)."""
    lire = lire or extrait
    duree = min(f_ancien["duree"], f_nouveau["duree"])
    long_ = min(EXTRAIT_S, max(10.0, duree / 6))
    out = []
    for p in ENDROITS:
        debut = max(1.0, duree * p - long_ / 2)
        d, c = correlation(lire(f_ancien["chemin"], n_ancien, debut, long_), lire(f_nouveau["chemin"], n_nouveau, debut, long_))
        out.append((round(debut, 1), round(d + (f_nouveau.get("debut", 0.0) - f_ancien.get("debut", 0.0)) * 1000.0, 2), round(c, 3)))
    return out


def juger_mesures(mesures):
    """-> décalage retenu (ms, médiane). Refus si la corrélation est faible quelque part ou si le décalage n'est pas constant."""
    faibles = [m for m in mesures if m[2] < CORR_MIN]
    if faibles:
        raise Refus("corrélation faible entre les deux pistes de même langue (%s ; il faut %.2f partout) : ce n'est pas le même son, "
                    "ou pas le même montage" % (", ".join("%.2f à %s" % (m[2], hms(m[0])) for m in mesures), CORR_MIN))
    ds = sorted(m[1] for m in mesures)
    if ds[-1] - ds[0] > CONSTANCE_MS:
        raise Refus("décalage non constant (%s) : montage ou cadence différents, une piste recalée dériverait" %
                    ", ".join("%+.0f ms à %s" % (m[1], hms(m[0])) for m in mesures))
    return ds[len(ds) // 2]


def hms(s):
    s = int(s)
    return "%d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60)


# ---------------------------------------------------------------------------------------------------- plan de fusion (pur)
def classe(p):
    t = (p["codec"] + " " + p["profil"]).lower()
    sans_perte = p["codec"] in SANS_PERTE or p["codec"].startswith("pcm_") or "hd ma" in t or "dts:x" in t or "dts-x" in t
    return (2 if sans_perte else 0) + (1 if "atmos" in t or "dts:x" in t or "dts-x" in t else 0)


def au_moins_aussi_bonne(nouvelle, ancienne):
    """La piste son `nouvelle` vaut-elle au moins `ancienne` ? Dans le doute (débit inconnu), non : l'ancienne est reprise."""
    if nouvelle["canaux"] < ancienne["canaux"] or classe(nouvelle) < classe(ancienne):
        return False
    if classe(nouvelle) >= 2 or classe(nouvelle) > classe(ancienne) or nouvelle["canaux"] > ancienne["canaux"]:
        return True
    if not nouvelle["debit"] or not ancienne["debit"]:
        return nouvelle["codec"] == ancienne["codec"] and nouvelle["debit"] >= ancienne["debit"] > 0
    return nouvelle["debit"] * POIDS.get(nouvelle["codec"], 1.0) >= 0.75 * ancienne["debit"] * POIDS.get(ancienne["codec"], 1.0)


def nature_st(p):
    return "image" if p["codec"] in ("hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub") else "texte"


def canaux_txt(c):
    return {1: "1.0", 2: "2.0", 6: "5.1", 7: "6.1", 8: "7.1"}.get(c, "%d.0" % c if c else "")


def codec_txt(p):
    t = p["profil"].lower()
    if p["codec"] == "dts":
        return "DTS-X" if "dts:x" in t else "DTS-HD MA" if "hd ma" in t else "DTS-HD HRA" if "hra" in t else "DTS"
    if "atmos" in t and p["codec"] in ("truehd", "eac3"):
        return NOM_CODEC[p["codec"]] + " Atmos"
    if p["codec"].startswith("pcm_"):
        return "PCM"
    return NOM_CODEC.get(p["codec"], p["codec"].upper())


def planifier(ancien, nouveau, voulue, st_fr, source_ancienne=""):
    """-> plan {reprises, ordre, defaut_son, defaut_st, reference, chapitres_anciens, polices_anciennes, lignes}. Refus si le nouveau
    fichier ne peut pas remplacer l'ancien sans perte. Pur : ne lit que les deux fiches."""
    va = [p for p in ancien["pistes"] if p["t"] == "v"]
    vn = [p for p in nouveau["pistes"] if p["t"] == "v"]
    if len(vn) != 1:
        raise Refus("le nouveau fichier a %d piste(s) d'image : cas non traité" % len(vn))
    if va:
        if vn[0]["l"] * 1.02 < va[0]["l"] and vn[0]["h"] * 1.02 < va[0]["h"]:
            raise Refus("image du nouveau fichier plus petite (%dx%d) que celle de l'ancienne copie (%dx%d) : pas « au moins aussi bonne »"
                        % (vn[0]["l"], vn[0]["h"], va[0]["l"], va[0]["h"]))
        if va[0]["hdr"] and not vn[0]["hdr"]:
            raise Refus("l'ancienne copie est en HDR, pas le nouveau fichier : image perdue")
        if len(va) > 1:
            raise Refus("l'ancienne copie a %d pistes d'image : piste perdue, cas non traité" % len(va))
    sa = [p for p in ancien["pistes"] if p["t"] == "a"]
    sn = [p for p in nouveau["pistes"] if p["t"] == "a"]
    if not sa or not sn:
        raise Refus("pas de piste son dans %s" % ("l'ancienne copie" if not sa else "le nouveau fichier"))
    # ancienne copie sans étiquette de langue (vieux rips) : une seule piste son hors commentaire -> supposée française (la liste est celle
    # des films en VF seule) ; la corrélation avec la VF du nouveau fichier le confirme ou fait refuser
    connus = [p for p in sa if p["langue"] not in PD.INCONNUES]
    seules = [p for p in sa if not p["commentaire"]]
    if not connus and len(seules) == 1 and any(q["langue"] == "fre" for q in sn):
        seules[0].update(langue="fre", supposee=True)
    if voulue and voulue != "fre" and not any(p["langue"] == voulue for p in sn):
        raise Refus("le nouveau fichier n'apporte pas la VO (%s) : pistes son %s" % (PD.nom_langue(voulue),
                    ", ".join(PD.nom_langue(p["langue"]) for p in sn) or "aucune"))
    # paire de référence pour le calage : même langue dans les deux fichiers, français d'abord, jamais un commentaire
    reference = None
    for langue in ["fre"] + [p["langue"] for p in sa]:
        a = [p for p in sa if p["langue"] == langue and not p["commentaire"] and langue not in PD.INCONNUES]
        n = [p for p in sn if p["langue"] == langue and not p["commentaire"]]
        if a and n:
            reference = (a[0]["n"], n[0]["n"], langue)
            break
    if not reference:
        raise Refus("aucune langue commune aux pistes son des deux fichiers (%s / %s) : le calage ne peut pas être mesuré" % (
            "+".join(p["langue"] or "?" for p in sa), "+".join(p["langue"] or "?" for p in sn)))
    reprises = []
    for p in sa:
        memes = [q for q in sn if q["langue"] == p["langue"] and q["commentaire"] == p["commentaire"]]
        if p["langue"] in PD.INCONNUES or not any(p["commentaire"] or au_moins_aussi_bonne(q, p) for q in memes):
            reprises.append(p)
    for p in [p for p in ancien["pistes"] if p["t"] == "s"]:
        if not any(q["t"] == "s" and q["langue"] == p["langue"] and q["force"] == p["force"] and nature_st(q) == nature_st(p)
                   for q in nouveau["pistes"]) or p["langue"] in PD.INCONNUES:
            reprises.append(p)
    for p in reprises:
        if p["t"] == "a":
            nom = "%s %s" % (LANGUES.get(p["langue"], p["langue"] or "?"), canaux_txt(p["canaux"]))
            p["titre_final"] = "%s (%s)" % (nom.strip(), ", ".join(x for x in (p["titre"], source_ancienne or "ancienne copie") if x))
    # ordre et pistes par défaut : (fichier, piste) avec fichier 0 = nouveau, 1 = ancien
    sons = [(0, p) for p in sn] + [(1, p) for p in reprises if p["t"] == "a"]
    sts = [(0, p) for p in nouveau["pistes"] if p["t"] == "s"] + [(1, p) for p in reprises if p["t"] == "s"]

    def cle_son(x):
        p = x[1]
        return (p["commentaire"], 0 if p["langue"] == voulue else 1 if p["langue"] == "fre" else 2, -classe(p), -p["canaux"], x[0], p["n"])
    sons.sort(key=cle_son)
    defaut_son = next((x for x in sons if x[1]["langue"] == voulue and not x[1]["commentaire"]), sons[0]) if voulue else None
    if defaut_son is None:
        defaut_son = next((x for x in sons if x[0] == 0 and x[1]["defaut"]), sons[0])
    fr = [x for x in sts if x[1]["langue"] == "fre"]
    if st_fr and defaut_son[1]["langue"] != "fre":
        complets = [x for x in fr if not x[1]["force"]]
        complets.sort(key=lambda x: (x[1]["malentendants"], nature_st(x[1]) != "texte", x[0], x[1]["n"]))
        defaut_st = complets[0] if complets else None
    else:
        defaut_st = next((x for x in fr if x[1]["force"]), None)
    ordre = [(0, vn[0])] + sons + sts
    chap_anciens = not nouveau["chapitres"] and ancien["chapitres"] > 0
    polices = any(p["t"] == "s" and p["codec"] in ("ass", "ssa") for p in reprises)
    lignes = []
    for fch, p in ordre:
        marque = " [par défaut]" if any(d and d[0] == fch and d[1]["t"] == p["t"] and d[1]["n"] == p["n"]
                                        for d in (defaut_son, defaut_st)) else ""
        lignes.append("%s %s : %s" % ({"v": "image", "a": "son", "s": "sous-titres"}[p["t"]],
                                      "de l'ancienne copie (recalée)" if fch else "du nouveau fichier", decrire(p) + marque))
    perdues = [p for p in ancien["pistes"] if p["t"] != "v" and p not in reprises]
    return {"reprises": reprises, "ordre": ordre, "defaut_son": defaut_son, "defaut_st": defaut_st, "reference": reference,
            "chapitres_anciens": chap_anciens, "polices_anciennes": polices, "lignes": lignes,
            "non_reprises": ["%s : équivalent au moins aussi bon dans le nouveau fichier" % decrire(p) for p in perdues]}


def decrire(p):
    if p["t"] == "v":
        return "%s %dx%d%s" % (p["codec"], p["l"], p["h"], " HDR" if p["hdr"] else "")
    if p["t"] == "a":
        return "%s %s %s%s%s" % (PD.nom_langue(p["langue"]), codec_txt(p), canaux_txt(p["canaux"]),
                                 " %d kb/s" % round(p["debit"] / 1000) if p["debit"] else "", " (commentaire)" if p["commentaire"] else "") + \
            (" (langue non étiquetée, supposée française : à confirmer par la corrélation)" if p.get("supposee") else "")
    return "%s %s%s" % (PD.nom_langue(p["langue"]), p["codec"], " forcé" if p["force"] else "")


def attendues(nouveau, plan):
    """Signature des pistes que le fichier final doit contenir, dans l'ordre : [(type, codec, langue, canaux)]."""
    return [(p["t"], p["codec"], p["langue"], p["canaux"]) for _, p in plan["ordre"]]


def nom_final(ancien_nom, qualite, plan, version_prise=""):
    """Nom du fichier fusionné, dans le format de nommage de Radarr : « Film (2015) {tmdb-N} [Qualité][HDR][Son canaux][image].mkv »."""
    base = re.sub(r"(\s*\[[^\]]*\])+(-[^\s\[\]]*)?$", "", os.path.splitext(ancien_nom)[0]).strip()
    v, s = plan["ordre"][0][1], plan["defaut_son"][1]
    m = re.search(r"(?i)\b(x264|x265|h\.?264|h\.?265|hevc|av1|vc-?1|xvid)\b", version_prise or "")
    image = m.group(1).lower().replace(".", "") if m else {"h264": "h264", "hevc": "h265", "av1": "AV1", "mpeg2video": "MPEG2"}.get(v["codec"], v["codec"])
    image = {"hevc": "h265"}.get(image, image)
    return "%s [%s]%s[%s %s][%s].mkv" % (base, qualite, "[HDR]" if v["hdr"] else "", codec_txt(s), canaux_txt(s["canaux"]), image)


def ids_mkvmerge(chemin, f):
    """Identifiants mkvmerge des pistes de la fiche (même ordre des types exigé). -> {(type, n): id}."""
    r = subprocess.run(["mkvmerge", "-J", chemin], capture_output=True, timeout=300)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise Panne("mkvmerge ne lit pas %s" % os.path.basename(chemin))
    if not (d.get("container") or {}).get("supported", True) or r.returncode not in (0, 1):
        raise Refus("mkvmerge ne sait pas lire %s : piste perdue si on continuait" % os.path.basename(chemin))
    pistes = [(t["type"][0], t["id"]) for t in d.get("tracks") or [] if t.get("type") in ("video", "audio", "subtitles")]
    if [t for t, _ in pistes] != [p["t"] for p in f["pistes"]]:
        raise Refus("mkvmerge et ffprobe ne voient pas les mêmes pistes dans %s (%s / %s) : piste perdue si on continuait" % (
            os.path.basename(chemin), "".join(t for t, _ in pistes), "".join(p["t"] for p in f["pistes"])))
    return {(p["t"], p["n"]): i for p, (_, i) in zip(f["pistes"], pistes)}


def commande_mkvmerge(sortie, local_nouveau, local_ancien, f_nouveau, f_ancien, plan, decalage_ms, titre=None):
    idn, ida = ids_mkvmerge(local_nouveau, f_nouveau), ids_mkvmerge(local_ancien, f_ancien)
    sync = int(round(decalage_ms))

    def est(x, fch, p):
        return bool(x) and x[0] == fch and x[1]["t"] == p["t"] and x[1]["n"] == p["n"]
    cmd = ["mkvmerge", "-o", sortie] + (["--title", titre] if titre else [])
    opts = [[], []]
    for fch, p in plan["ordre"]:
        i = (idn if fch == 0 else ida)[(p["t"], p["n"])]
        if p["t"] == "a":
            opts[fch] += ["--default-track-flag", "%d:%d" % (i, 1 if est(plan["defaut_son"], fch, p) else 0)]
        elif p["t"] == "s":
            opts[fch] += ["--default-track-flag", "%d:%d" % (i, 1 if est(plan["defaut_st"], fch, p) else 0)]
        if fch == 1:
            opts[1] += ["--sync", "%d:%d" % (i, sync)]
            if p.get("titre_final"):
                opts[1] += ["--track-name", "%d:%s" % (i, p["titre_final"])]
            if p.get("supposee"):
                opts[1] += ["--language", "%d:fre" % i]
    cmd += opts[0] + [local_nouveau]
    if plan["reprises"] or plan["chapitres_anciens"]:
        a = [ida[(p["t"], p["n"])] for p in plan["reprises"] if p["t"] == "a"]
        s = [ida[(p["t"], p["n"])] for p in plan["reprises"] if p["t"] == "s"]
        cmd += opts[1] + ["--no-video", "--no-global-tags"]
        cmd += ["--audio-tracks", ",".join(map(str, a))] if a else ["--no-audio"]
        cmd += ["--subtitle-tracks", ",".join(map(str, s))] if s else ["--no-subtitles"]
        cmd += [] if plan["polices_anciennes"] else ["--no-attachments"]
        cmd += ["--chapter-sync", str(sync)] if plan["chapitres_anciens"] else ["--no-chapters"]
        cmd += [local_ancien]
    cmd += ["--track-order", ",".join("%d:%d" % (fch, (idn if fch == 0 else ida)[(p["t"], p["n"])]) for fch, p in plan["ordre"])]
    return cmd


# ---------------------------------------------------------------------------------------------------- Radarr
def contexte(arr, radarr_id=None, download_id=None):
    """Élément de la file, film, ancienne copie, fichier arrivé, version prise. GET seulement. Refus si le cas n'est pas celui de l'outil."""
    file_ = [r for r in cl.file_complete(arr) if r.get("movieId") and (
        (radarr_id and r["movieId"] == radarr_id) or (download_id and (r.get("downloadId") or "").upper() == download_id.upper()))]
    if not file_:
        raise Refus("aucun élément dans la file de Radarr%s pour %s : l'outil ne traite que des fichiers DÉJÀ arrivés" % (
            "" if radarr_id else " ni dans celle de Sonarr", "le film %d" % radarr_id if radarr_id else "le téléchargement %s" % download_id))
    dls = sorted({(r.get("downloadId") or "").upper() for r in file_})
    if len(dls) != 1:
        raise Refus("%d téléchargements dans la file pour ce film : préciser --download-id (%s)" % (len(dls), ", ".join(dls)))
    r, dl = file_[0], dls[0]
    ms = cl.messages(r)
    if (r.get("trackedDownloadState") or "").lower() not in ("importpending", "importblocked") or (r.get("status") or "").lower() != "completed":
        raise Refus("le téléchargement n'est pas arrivé ou n'est pas en attente d'import (état %s / %s)" % (r.get("status"), r.get("trackedDownloadState")))
    autres = [m for m in ms if not RX_ILLISIBLE.search(m)]
    if autres:
        raise Refus("autre motif de blocage dans Radarr, non contourné : %s" % autres[0][:160])
    film = arr.get("/movie/%d" % r["movieId"]) or {}
    if not cl.sur_trident(film.get("path") or ""):
        raise Refus("ce film n'est pas rangé sur le Trident (%s) : voir import-noms-debrid.py" % (film.get("path") or "?"))
    mf = film.get("movieFile") or {}
    if not film.get("hasFile") or not mf.get("path"):
        raise Refus("le film n'a pas de fichier sur le Trident : rien à fusionner (un import simple suffit)")
    prises = sorted([x for x in arr.get("/history/movie", movieId=r["movieId"]) or []
                     if x.get("eventType") == "grabbed" and (x.get("downloadId") or "").upper() == dl], key=lambda x: x.get("date") or "", reverse=True)
    qualite = ((((prises[0].get("quality") if prises else None) or {}).get("quality") or {}).get("name") or "").strip()
    if not qualite or qualite.lower() == "unknown":
        raise Refus("pas d'événement « grabbed » de qualité connue pour ce téléchargement : la version prise n'est pas établie")
    items = arr("GET", "/manualimport?downloadId=%s&movieId=%d&filterExistingFiles=false" % (dl, r["movieId"]), delai=200) or []
    vids = [x for x in items if (x.get("path") or "").lower().endswith(cl.VIDEO) and not RX_EXTRAIT.search(os.path.basename(x["path"]))]
    if len(vids) != 1:
        raise Refus("%d fichier(s) vidéo dans le téléchargement : il en faut exactement un" % len(vids))
    for j in vids[0].get("rejections") or []:
        if not RX_ILLISIBLE.search(j.get("reason") or ""):
            raise Refus("autre motif de refus de Radarr sur le fichier, non contourné : %s" % (j.get("reason") or "")[:160])
    vo = PD.ORIGINES.get((film.get("originalLanguage") or {}).get("name") or "", "")
    anim = "Animation" in (film.get("genres") or [])
    return {"radarr_id": r["movieId"], "download_id": dl, "file_ids": [x["id"] for x in file_ if x.get("id")],
            "nom": cl.nom_element("radarr", dict(r, movie=film)), "titre": film.get("title") or "",
            "ancien": mf["path"], "ancienne_qualite": (((mf.get("quality") or {}).get("quality") or {}).get("name") or ""),
            "nouveau": vids[0]["path"], "qualite": qualite, "version_prise": prises[0].get("sourceTitle") or "", "vo": vo, "animation": anim}


# ---------------------------------------------------------------------------------------------------- contrôles communs
def examiner(ctx, lire=None, sonde=None):
    """Contrôles en lecture + plan. -> résultat (dict). Lève Refus."""
    sonde = sonde or sonder
    fa, fn = sonde(ctx["ancien"]), sonde(ctx["nouveau"])
    categorie, voulue, st_fr = PD.regle(ctx["animation"], ctx.get("japonais", ctx["animation"] and ctx["vo"] == "jpn"), ctx["vo"])
    if abs(fa["duree"] - fn["duree"]) > DUREE_TOL_S:
        raise Refus("durées différentes : ancienne copie %s (%.1f s), nouveau fichier %s (%.1f s), écart %.1f s (tolérance %.0f s) : "
                    "pas le même montage ou pas la même cadence" % (hms(fa["duree"]), fa["duree"], hms(fn["duree"]), fn["duree"],
                                                                 abs(fa["duree"] - fn["duree"]), DUREE_TOL_S))
    plan = planifier(fa, fn, voulue, st_fr, ctx.get("ancienne_qualite") or "")
    mesures = mesurer(fa, plan["reference"][0], fn, plan["reference"][1], lire)
    decalage = juger_mesures(mesures)
    besoin = 2 * fn["taille"] + (fa["taille"] if plan["reprises"] else 0)
    ou = TRAVAIL if os.path.isdir(TRAVAIL) else os.path.dirname(TRAVAIL)
    libre = shutil.disk_usage(ou).free if os.path.isdir(ou) else 0
    if libre - besoin < MARGE:
        raise Refus("place insuffisante sur le Trident : %.1f Go libres, %.1f Go nécessaires pendant la fusion, %.0f Go à garder libres"
                    % (libre / 1e9, besoin / 1e9, MARGE / 1e9))
    return {"fa": fa, "fn": fn, "plan": plan, "mesures": mesures, "decalage_ms": decalage, "categorie": categorie, "voulue": voulue,
            "nom_final": nom_final(os.path.basename(ctx["ancien"]), ctx.get("qualite") or "Unknown", plan, ctx.get("version_prise") or "")}


def resume(ctx, x):
    L = ["%s : fusion possible" % ctx["nom"],
         "  ancienne copie : %s (%s, %.2f Go)" % (os.path.basename(ctx["ancien"]), hms(x["fa"]["duree"]), x["fa"]["taille"] / 1e9),
         "  nouveau fichier : %s (%s, %.2f Go)%s" % (os.path.basename(ctx["nouveau"]), hms(x["fn"]["duree"]), x["fn"]["taille"] / 1e9,
                                                    " ; version prise : %s" % ctx["version_prise"] if ctx.get("version_prise") else ""),
         "  calage (%s) : %s -> %+.0f ms sur les pistes reprises" % (PD.nom_langue(x["plan"]["reference"][2]),
                                                                    ", ".join("%+.1f ms à %s (corr. %.2f)" % (d, hms(p), c) for p, d, c in x["mesures"]),
                                                                    x["decalage_ms"]),
         "  règle : %s ; fichier final : %s" % (PD.CATEGORIES.get(x["categorie"], x["categorie"]), x["nom_final"])]
    L += ["    " + l for l in x["plan"]["lignes"]]
    L += ["    non reprise : " + l for l in x["plan"]["non_reprises"]]
    if x["plan"]["chapitres_anciens"]:
        L.append("    chapitres : ceux de l'ancienne copie (le nouveau fichier n'en a pas)")
    return L


def en_json(ctx, verdict, raison="", x=None, **plus):
    d = {"outil": "trident-fusion", "verdict": verdict, "raison": raison, "genere": cl.iso(time.time())}
    d.update({k: ctx.get(k) for k in ("radarr_id", "sonarr_id", "episode_id", "download_id", "nom", "ancien", "nouveau", "version_prise", "qualite", "lot")
              if ctx.get(k) is not None})
    if x:
        d.update({"decalage_ms": x["decalage_ms"], "mesures": [{"position_s": p, "decalage_ms": dd, "correlation": c} for p, dd, c in x["mesures"]],
                  "plan": x["plan"]["lignes"], "non_reprises": x["plan"]["non_reprises"], "fichier_final": x["nom_final"]})
    if ctx.get("download_id"):
        d["commande"] = "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --appliquer --download-id %s" % ctx["download_id"]
        if ctx.get("episode_id"):
            d["commande"] += " --sonarr-episode-id %d" % ctx["episode_id"]
    d.update(plus)
    return d


# ---------------------------------------------------------------------------------------------------- verrous et gardes (--appliquer, --retour)
class Gardes:
    """Verrou propre (flock, un seul passage), KODI-VERROU respecté (jamais pris : l'outil n'écrit rien sur la box), verrou de traitement
    du rapatriement pris en partage le temps du passage (le rapatriement écrit aussi sur le Trident : il attendra ou reportera)."""

    def __enter__(self):
        os.makedirs(ETAT, mode=0o700, exist_ok=True)
        self.f = open(VERROU, "a")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            raise Report("une autre fusion est en cours (verrou %s)" % VERROU)
        self.r = None
        try:
            if os.path.exists(KODI_VERROU):
                import verrous
                e = verrous.examiner(KODI_VERROU) or {}
                if not e.get("perime"):
                    raise Report("KODI-VERROU tenu (%s) : un autre travail est en cours, à relancer ensuite" % (e.get("texte") or "?"))
            if os.path.isdir(os.path.dirname(VERROU_RAPATRIEMENT)):
                self.r = open(VERROU_RAPATRIEMENT, "a")
                try:
                    fcntl.flock(self.r, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except OSError:
                    raise Report("un rapatriement vers le Trident est en cours : à relancer ensuite")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *a):
        for f in (self.r, self.f):
            if f:
                f.close()


def lecture_en_cours(dossier, entier=False):
    """La box lit-elle un fichier de ce dossier ? Box éteinte ou injoignable : non. Deux lectures JSON-RPC, aucune écriture.
    entier (séries) : le nom du dossier doit être un élément ENTIER du chemin lu (« Lost » n'est pas « Lost in Space »)."""
    if E("TRIDENT_FUSION_KODI") == "non":
        return False
    try:
        for j in lc.kodi_rpc("Player.GetActivePlayers", timeout=6) or []:
            it = (lc.kodi_rpc("Player.GetItem", {"playerid": j.get("playerid"), "properties": ["file"]}, timeout=6) or {}).get("item") or {}
            nom, lu = os.path.basename(dossier.rstrip("/")).lower(), (it.get("file") or "").lower().replace("\\", "/")
            if ("/%s/" % nom in lu) if entier else (nom in lu):
                return True
    except Exception:
        return False
    return False


def proprietaire(chemin):
    os.chmod(chemin, 0o664)
    if E("TRIDENT_FUSION_PROPRIETAIRE") == "non":
        return
    import grp, pwd
    os.chown(chemin, pwd.getpwnam("media").pw_uid, grp.getgrnam("media").gr_gid)


def slug(nom):
    t = unicodedata.normalize("NFKD", re.sub(r"\{[^}]*\}|\[[^\]]*\]", "", nom)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60] or "film"


def executer(cmd, quoi, ok=(0,), **k):
    r = subprocess.run(cmd, capture_output=True, **k)
    if r.returncode not in ok:
        raise Panne("%s a échoué (code %d) : %s" % (quoi, r.returncode, (r.stdout + r.stderr).decode(errors="replace").strip()[-300:]))
    return r


def attendre_commande(arr, c, delai=180):
    fin = time.time() + delai
    while c and c.get("id") and time.time() < fin:
        etat = (arr.get("/command/%d" % c["id"]) or {}).get("status") or ""
        if etat in ("completed", "failed", "aborted", "cancelled", "orphaned"):
            return etat
        time.sleep(2)
    return "inconnu"


# ---------------------------------------------------------------------------------------------------- --appliquer
def voisins_de(dossier, nom):
    """Fichiers qui accompagnent `nom` (même souche : .nfo, sous-titres, vignette). Jamais une autre vidéo ni ses propres voisins
    (« Ep 1.5.mkv » et « Ep 1.5.fr.srt » à côté de « Ep 1.mkv » : un dossier de saison contient plusieurs épisodes)."""
    souche = os.path.splitext(nom)[0]
    autres = [os.path.splitext(n)[0] for n in os.listdir(dossier) if n != nom and n.lower().endswith(cl.VIDEO) and n.startswith(souche + ".")]
    return sorted(n for n in os.listdir(dossier) if n.startswith(souche + ".") and n != nom and os.path.isfile(os.path.join(dossier, n))
                  and not n.lower().endswith(cl.VIDEO) and not any(n.startswith(a + ".") for a in autres))


def nom_lot(souche):
    lot = "%s-%s" % (souche, time.strftime("%Y%m%d"))
    return lot + "-" + time.strftime("%H%M%S") if os.path.exists(os.path.join(CORBEILLE, lot)) else lot


def fusionner(ctx, x, lot, garde, noter, copie):
    """Copie locale, fusion, contrôle du résultat, bascule (étapes 1 à 4) pour UN fichier. `noter(entrée)` écrit le manifeste du lot juste
    avant la bascule. -> (entrée du manifeste, recalage mesuré dans le fichier final). Rien n'est remplacé si un contrôle échoue."""
    ancien = vers_hote(ctx["ancien"])
    dossier = os.path.dirname(ancien)
    final = os.path.join(dossier, x["nom_final"])
    if not os.path.isfile(ancien):
        raise Panne("ancienne copie introuvable sur l'hôte : %s" % ancien)
    if os.path.exists(final):
        raise Refus("le fichier final existe déjà : %s" % final)
    travail = os.path.join(TRAVAIL, lot)
    os.makedirs(travail, exist_ok=True)
    local, fusion = os.path.join(travail, "nouveau" + os.path.splitext(ctx["nouveau"])[1].lower()), os.path.join(travail, "fusion.mkv")
    try:
        # 1. copie locale du fichier arrivé (le montage AllDebrid n'existe que dans les conteneurs)
        log("copie locale de %s (%.2f Go)…" % (os.path.basename(ctx["nouveau"]), x["fn"]["taille"] / 1e9))
        with open(local, "wb") as f:
            r = subprocess.run(copie + [ctx["nouveau"]], stdout=f, stderr=subprocess.PIPE)
        if r.returncode != 0 or os.path.getsize(local) != x["fn"]["taille"]:
            raise Panne("copie locale incomplète (%d octets sur %d) : %s" % (os.path.getsize(local), x["fn"]["taille"],
                                                                           r.stderr.decode(errors="replace").strip()[-200:]))
        fl = sonder(local)
        if attendues_fiche(fl) != attendues_fiche(x["fn"]) or abs(fl["duree"] - x["fn"]["duree"]) > 0.5:
            raise Panne("la copie locale n'a pas les pistes du fichier d'origine")
        # 2. fusion sans réencodage
        cmd = commande_mkvmerge(fusion, local, ancien, fl, x["fa"], x["plan"], x["decalage_ms"], ctx.get("titre") or None)
        log("mkvmerge : " + " ".join(json.dumps(c, ensure_ascii=False) if re.search(r"[\s\[\]{}()']", c) else c for c in cmd))
        r = executer(cmd, "mkvmerge", ok=(0, 1), timeout=6 * 3600)
        if r.returncode == 1:
            log("mkvmerge a fini avec des avertissements : " + " | ".join(
                l for l in r.stdout.decode(errors="replace").splitlines() if l.lower().startswith(("warning", "avertissement")))[:500])
        # 3. contrôle du résultat : aucune piste perdue, durée, recalage ~ 0
        ff = sonder(fusion)
        if attendues_fiche(ff) != attendues(x["fn"], x["plan"]):
            raise Refus("piste perdue : le fichier fusionné contient %s, attendu %s ; rien n'a été remplacé" % (
                texte_pistes(attendues_fiche(ff)), texte_pistes(attendues(x["fn"], x["plan"]))))
        if abs(ff["duree"] - x["fn"]["duree"]) > DUREE_TOL_S + abs(x["decalage_ms"]) / 1000:
            raise Refus("le fichier fusionné ne dure pas comme le nouveau fichier (%.1f s / %.1f s) ; rien n'a été remplacé" % (ff["duree"], x["fn"]["duree"]))
        recalage = None
        sons = [p for _, p in x["plan"]["ordre"] if p["t"] == "a"]
        rep = next((i for i, (fch, p) in enumerate([o for o in x["plan"]["ordre"] if o[1]["t"] == "a"]) if fch == 1), None)
        ref = next(i for i, (fch, p) in enumerate([o for o in x["plan"]["ordre"] if o[1]["t"] == "a"])
                   if fch == 0 and p["n"] == x["plan"]["reference"][1])
        if rep is not None and sons[rep]["langue"] == x["plan"]["reference"][2]:
            m = mesurer(ff, rep, ff, ref)
            recalage = sorted(d for _, d, _ in m)[len(m) // 2]
            log("contrôle après fusion : %s" % ", ".join("%+.1f ms (corr. %.2f)" % (d, c) for _, d, c in m))
            if any(abs(d) > RECALAGE_MS for _, d, _ in m) or any(c < CORR_MIN for _, _, c in m):
                raise Refus("recalage non vérifié dans le fichier fusionné (%s ; attendu 0 à %d ms près) ; rien n'a été remplacé" % (
                    ", ".join("%+.1f ms" % d for _, d, _ in m), RECALAGE_MS))
        # 4. bascule : l'ancienne copie est gardée, le fichier fusionné prend sa place
        voisins = voisins_de(dossier, os.path.basename(ancien))
        souche_a, souche_f = os.path.splitext(os.path.basename(ancien))[0], os.path.splitext(x["nom_final"])[0]
        os.makedirs(garde, exist_ok=True)
        if os.path.exists(os.path.join(garde, os.path.basename(ancien))):
            raise Refus("une copie de ce nom est déjà gardée dans le lot %s ; rien n'a été remplacé" % lot)
        entree = {"dossier": dossier, "ancien": os.path.basename(ancien), "final": x["nom_final"], "decalage_ms": x["decalage_ms"],
                  "voisins": [[n, souche_f + n[len(souche_a):]] for n in voisins], "version_prise": ctx.get("version_prise") or "",
                  "plan": x["plan"]["lignes"]}
        noter(entree)
        for n in voisins:
            shutil.copy2(os.path.join(dossier, n), os.path.join(garde, n))
        faits = []
        try:
            os.rename(ancien, os.path.join(garde, os.path.basename(ancien)))
            faits.append((os.path.join(garde, os.path.basename(ancien)), ancien))
            os.rename(fusion, final)
            faits.append((final, fusion))
            proprietaire(final)
            for n, nn in entree["voisins"]:
                os.rename(os.path.join(dossier, n), os.path.join(dossier, nn))
                faits.append((os.path.join(dossier, nn), os.path.join(dossier, n)))
        except BaseException as e:
            for ici, avant in reversed(faits):
                os.rename(ici, avant)
            raise Panne("bascule interrompue (%s) : l'ancienne copie est remise à sa place" % type(e).__name__)
        log("%s : ancienne copie gardée dans %s ; fichier fusionné posé : %s" % (ctx["nom"], garde, final))
        return entree, recalage
    finally:
        for f in (local, fusion):
            if os.path.exists(f):
                os.remove(f)
        for d in (travail, TRAVAIL):
            try:
                os.rmdir(d)
            except OSError:
                pass


def appliquer(arr, ctx, x):
    dossier = os.path.dirname(vers_hote(ctx["ancien"]))
    if lecture_en_cours(dossier):
        raise Report("la box lit ce film en ce moment : à relancer après la lecture")
    lot = nom_lot(slug(os.path.basename(dossier)) + "-fusion")
    garde = os.path.join(CORBEILLE, lot, "Films", os.path.basename(dossier))

    def noter(e):
        manifeste = dict(e, outil="trident-fusion", lot=lot, fait=cl.iso(time.time()), radarr_id=ctx["radarr_id"], nom=ctx["nom"],
                         download_id=ctx["download_id"])
        with open(os.path.join(garde, "retour.json"), "w", encoding="utf-8") as f:
            json.dump(manifeste, f, ensure_ascii=False, indent=1)
        with open(os.path.join(garde, "LISEZMOI.txt"), "w", encoding="utf-8") as f:
            f.write("%s : copie d'origine (%s), remplacée par une fusion sans réencodage\n(%s ; pistes reprises de cette copie recalées de %+d ms).\n"
                    "Version prise : %s\nRetour arrière : python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --retour %s\n"
                    "À la main : remettre ce fichier dans « %s », en retirer « %s », rendre leur nom aux fichiers voisins (retour.json), "
                    "puis « Actualiser » le film dans Radarr.\n" % (
                        time.strftime("%d/%m/%Y"), e["ancien"], " ; ".join(e["plan"]), round(e["decalage_ms"]),
                        ctx.get("version_prise") or "?", lot, dossier, e["final"]))
    _, recalage = fusionner(ctx, x, lot, garde, noter, COPIE)
    final = os.path.join(dossier, x["nom_final"])
    # 5. Radarr : relecture du dossier, puis l'élément quitte la file (sans liste noire, sans relance)
    reste = []
    try:
        etat = attendre_commande(arr, arr("POST", "/command", {"name": "RescanMovie", "movieId": ctx["radarr_id"]}))
        vu = ((arr.get("/movie/%d" % ctx["radarr_id"]) or {}).get("movieFile") or {}).get("relativePath")
        if etat != "completed" or vu != x["nom_final"]:
            reste.append("Radarr n'a pas encore pris le nouveau fichier (relecture : %s ; fichier vu : %s) : « Actualiser » le film, puis retirer "
                         "l'élément de la file à la main" % (etat, vu or "aucun"))
        else:
            for i in ctx["file_ids"]:
                arr("DELETE", "/queue/%d?removeFromClient=true&blocklist=false&skipRedownload=true" % i)
            log("Radarr : film relu, élément retiré de la file (%s)" % ", ".join(map(str, ctx["file_ids"])))
    except Exception as e:
        reste.append("Radarr n'a pas répondu après la bascule (%s) : « Actualiser » le film et retirer l'élément de la file à la main" % type(e).__name__)
    for l in reste:
        log("À FAIRE : " + l)
    return {"lot": lot, "garde": garde, "final": final, "recalage_ms": recalage, "reste": reste,
            "retour": "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --retour %s" % lot}


def attendues_fiche(f):
    return [(p["t"], p["codec"], p["langue"], p["canaux"]) for p in f["pistes"]]


def texte_pistes(sig):
    return ", ".join("%s %s %s" % (t, c, l or "?") for t, c, l, _ in sig)


# ---------------------------------------------------------------------------------------------------- --retour
def retour(lot, arr=None, sonarr=None):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", lot or ""):
        raise Refus("nom de lot invalide")
    if os.path.isdir(os.path.join(CORBEILLE, lot, "Séries")):
        return retour_serie(lot, os.path.join(CORBEILLE, lot, "Séries"), sonarr)
    base = os.path.join(CORBEILLE, lot, "Films")
    dossiers = sorted(os.listdir(base)) if os.path.isdir(base) else []
    if len(dossiers) != 1 or not os.path.isfile(os.path.join(base, dossiers[0], "retour.json")):
        raise Refus("le lot %s n'a pas de retour.json (lot fait à la main ?) : suivre son LISEZMOI.txt" % lot)
    garde = os.path.join(base, dossiers[0])
    with open(os.path.join(garde, "retour.json"), encoding="utf-8") as f:
        m = json.load(f)
    dossier, ancien, final = m["dossier"], m["ancien"], m["final"]
    if m.get("retour_fait"):
        raise Refus("retour déjà fait le %s" % m["retour_fait"])
    if not os.path.isfile(os.path.join(garde, ancien)) or not os.path.isdir(dossier):
        raise Refus("l'ancienne copie n'est plus dans le lot, ou le dossier du film a disparu : rien fait")
    if os.path.exists(os.path.join(dossier, ancien)):
        raise Refus("un fichier porte déjà le nom de l'ancienne copie dans le dossier du film : rien fait")
    if lecture_en_cours(dossier):
        raise Report("la box lit ce film en ce moment : à relancer après la lecture")
    if os.path.isfile(os.path.join(dossier, final)):
        os.makedirs(os.path.join(garde, "fusion-retiree"), exist_ok=True)
        os.rename(os.path.join(dossier, final), os.path.join(garde, "fusion-retiree", final))
    os.rename(os.path.join(garde, ancien), os.path.join(dossier, ancien))
    for n, nn in m.get("voisins") or []:
        if os.path.isfile(os.path.join(dossier, nn)) and not os.path.exists(os.path.join(dossier, n)):
            os.rename(os.path.join(dossier, nn), os.path.join(dossier, n))
    m["retour_fait"] = cl.iso(time.time())
    with open(os.path.join(garde, "retour.json"), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    log("retour du lot %s : %s remis dans %s ; le fichier fusionné est gardé dans %s/fusion-retiree" % (lot, ancien, dossier, garde))
    try:
        arr = arr or cl.Arr("radarr", ecriture=True)
        attendre_commande(arr, arr("POST", "/command", {"name": "RescanMovie", "movieId": m["radarr_id"]}))
        log("Radarr : film %s relu" % m["radarr_id"])
    except Exception as e:
        log("À FAIRE : Radarr n'a pas répondu (%s) : « Actualiser » le film %s à la main" % (type(e).__name__, m.get("nom") or m["radarr_id"]))
    return 0


# ---------------------------------------------------------------------------------------------------- Sonarr (trident-fusion-series-20261229)
def etiquette(e):
    return "S%02dE%02d" % (e.get("seasonNumber") or 0, e.get("episodeNumber") or 0)


def reconnu_par_sonarr(arr, sid, nom):
    """trident-fusion-absolus-20261229 : ce que Sonarr reconnaît dans un nom de fichier (GET /parse?title=, lecture seule ; réponse :
    parsedEpisodeInfo {seasonNumber, episodeNumbers, absoluteEpisodeNumbers…}, et, si la série est reconnue, series {id…} et episodes
    [{id, seriesId, seasonNumber, episodeNumber, absoluteEpisodeNumber}]).
    -> ("episode", [id], "SxxEyy") : un épisode de LA série de l'élément de file ; ("refus", raison) : autre série ou plusieurs épisodes ;
    None : Sonarr ne répond pas, ne reconnaît pas la série ou n'y trouve aucun épisode (un numéro lu sans série reconnue ne vaut rien)."""
    try:
        r = arr("GET", "/parse?title=" + urllib.parse.quote(nom, safe=""), delai=PARSE_S)
    except Exception as e:
        log("Sonarr n'a pas répondu à /parse pour %s (%s) : règles d'avant" % (nom, type(e).__name__))
        return None
    r = r if isinstance(r, dict) else {}
    serie = r.get("series") if isinstance(r.get("series"), dict) else {}
    eps = [e for e in r.get("episodes") or [] if isinstance(e, dict) and e.get("id")]
    if not serie.get("id"):
        return None
    if serie["id"] != sid or any((e.get("seriesId") or sid) != sid for e in eps):
        return "refus", "Sonarr reconnaît dans ce nom une autre série (%s)" % (serie.get("title") or "n° %s" % serie["id"])[:80]
    if not eps:
        return None
    if len({e["id"] for e in eps}) > 1:
        return "refus", "Sonarr reconnaît %d épisodes dans ce nom (%s) : cas non traité" % (
            len({e["id"] for e in eps}), ", ".join(sorted({etiquette(e) for e in eps})[:6]))
    return "episode", [eps[0]["id"]], etiquette(eps[0])


def rapprocher(vids, attendus, reconnaitre=None):
    """Fichier par fichier : quel fichier arrivé pour quel épisode attendu ? Pur (hors `reconnaitre`).
    vids : éléments de GET /manualimport (path, episodes) ; attendus : {episode_id: {seasonNumber, episodeNumber}}.
    reconnaitre(nom) : repli pour un nom sans SxxEyy ni NxNN (reconnu_par_sonarr) ; absent ou None rendu : règles d'avant.
    -> ({episode_id: [éléments]}, [éléments rattachés à aucun épisode attendu ; « _raison » quand elle est connue]). Un fichier que Sonarr
    rattache à plusieurs épisodes attendus est rendu pour chacun d'eux (l'appelant refuse) ; un nom de fichier qui annonce plusieurs
    épisodes n'est rattaché à aucun."""
    par_ep, perdus = {i: [] for i in attendus}, []
    for v in vids:
        ids = sorted({e.get("id") for e in v.get("episodes") or [] if e.get("id")})
        nomme, raison = False, ""
        if not ids:
            nom = os.path.basename(v.get("path") or "")
            se = {(int(a), int(b)) for a, b in RX_SE.findall(nom)} or {(int(a), int(b)) for a, b in RX_NXNN.findall(nom)}
            if RX_DOUBLE.search(nom):           # fichier de plusieurs épisodes d'après son nom : rattachement non établi
                se = {(-1, -1)}
            nomme = bool(se)
            ids = sorted(i for i, e in attendus.items() if (e.get("seasonNumber"), e.get("episodeNumber")) in se)
            if se and len(ids) != len(se):      # le nom parle aussi d'un épisode qui n'est pas attendu : rattachement non établi
                ids = []
            vu = reconnaitre(nom) if reconnaitre and not nomme else None
            if vu:                              # Sonarr s'est prononcé sur ce nom : plus de « un seul fichier pour un seul épisode »
                nomme = True
                if vu[0] == "refus":
                    raison = vu[1]
                elif set(vu[1]) <= set(attendus):
                    ids = list(vu[1])
                else:
                    raison = "Sonarr y reconnaît %s, qui n'est pas attendu dans ce téléchargement" % vu[2]
        if not ids and not nomme and len(vids) == 1 and len(attendus) == 1:      # le nom ne dit rien : un seul fichier pour un seul épisode
            ids = list(attendus)
        if not ids or not set(ids) <= set(attendus):
            perdus.append(dict(v, _raison=raison) if raison else v)
            continue
        for i in ids:
            par_ep[i].append(dict(v, _episodes=ids))
    return par_ep, perdus


def deja_faits(dl):
    """Épisodes de ce téléchargement déjà fusionnés par un lot précédent, non remis : {episode_id: (lot, entrée du manifeste)}. Lecture."""
    out = {}
    for lot in sorted(os.listdir(CORBEILLE)) if os.path.isdir(CORBEILLE) else []:
        base = os.path.join(CORBEILLE, lot, "Séries")
        for d in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            try:
                with open(os.path.join(base, d, "retour.json"), encoding="utf-8") as f:
                    m = json.load(f)
            except (OSError, ValueError):
                continue
            if (m.get("download_id") or "").upper() != dl or m.get("outil") != "trident-fusion":
                continue
            for e in m.get("episodes") or []:
                if e.get("etat") == "fait" and not e.get("retour_fait") and e.get("episode_id"):
                    out[e["episode_id"]] = (lot, e)
    return out


def contexte_serie(arr, episode_id=None, download_id=None):
    """Élément(s) de la file de Sonarr pour un téléchargement, série, et pour CHAQUE épisode : ancienne copie (episodefile), fichier arrivé,
    version prise, ou le refus de cet épisode. GET seulement. Refus d'ensemble si le cas n'est pas celui de l'outil."""
    tout = [r for r in cl.file_complete(arr) if r.get("seriesId") and r.get("episodeId")]
    if download_id:
        file_ = [r for r in tout if (r.get("downloadId") or "").upper() == download_id.upper()]
    else:
        dls = sorted({(r.get("downloadId") or "").upper() for r in tout if r["episodeId"] == episode_id})
        if len(dls) > 1:
            raise Refus("%d téléchargements dans la file pour cet épisode : préciser --download-id (%s)" % (len(dls), ", ".join(dls)))
        file_ = [r for r in tout if dls and (r.get("downloadId") or "").upper() == dls[0]]
    if not file_ or not (file_[0].get("downloadId") or ""):
        raise Refus("aucun élément dans la file de Sonarr pour %s : l'outil ne traite que des fichiers DÉJÀ arrivés" % (
            "le téléchargement %s" % download_id if download_id else "l'épisode %d" % episode_id))
    dl = (file_[0].get("downloadId") or "").upper()
    if len({r["seriesId"] for r in file_}) != 1:
        raise Refus("le téléchargement %s est rattaché à plusieurs séries : cas non traité" % dl)
    sid = file_[0]["seriesId"]
    if episode_id and episode_id not in {r["episodeId"] for r in file_}:
        raise Refus("l'épisode %d n'est pas dans le téléchargement %s" % (episode_id, dl))
    for r in file_:
        if (r.get("trackedDownloadState") or "").lower() not in ("importpending", "importblocked") or (r.get("status") or "").lower() != "completed":
            raise Refus("le téléchargement n'est pas arrivé ou n'est pas en attente d'import (état %s / %s)" % (r.get("status"), r.get("trackedDownloadState")))
        autres = [m for m in cl.messages(r) if not RX_ILLISIBLE.search(m)]
        if autres:
            raise Refus("autre motif de blocage dans Sonarr, non contourné : %s" % autres[0][:160])
    serie = arr.get("/series/%d" % sid) or {}
    if not cl.sur_trident(serie.get("path") or ""):
        raise Refus("cette série n'est pas rangée sur le Trident (%s) : voir import-noms-debrid.py" % (serie.get("path") or "?"))
    episodes = {e["id"]: e for e in arr.get("/episode", seriesId=sid) or [] if e.get("id")}
    fichiers = {f["id"]: f for f in arr.get("/episodefile", seriesId=sid) or [] if f.get("id")}
    prises = sorted([x for x in arr.get("/history/series", seriesId=sid) or []
                     if x.get("eventType") == "grabbed" and (x.get("downloadId") or "").upper() == dl], key=lambda x: x.get("date") or "", reverse=True)
    items = arr("GET", "/manualimport?downloadId=%s&seriesId=%d&filterExistingFiles=false" % (dl, sid), delai=200) or []
    vids = [x for x in items if (x.get("path") or "").lower().endswith(cl.VIDEO) and not RX_EXTRAIT.search(os.path.basename(x["path"]))]
    attendus = {}
    for r in file_:
        attendus.setdefault(r["episodeId"], episodes.get(r["episodeId"]) or dict(r.get("episode") or {}, id=r["episodeId"]))
    par_ep, perdus = rapprocher(vids, attendus, lambda nom: reconnu_par_sonarr(arr, sid, nom))
    ecartes = ["%s : %s" % (os.path.basename(v.get("path") or ""), v["_raison"]) for v in perdus if v.get("_raison")]
    faits = deja_faits(dl)
    vo = PD.ORIGINES.get((serie.get("originalLanguage") or {}).get("name") or "", "")
    anime = serie.get("seriesType") == "anime"
    genres = serie.get("genres") or []
    titre = serie.get("title") or "?"
    partage = {}
    for e in episodes.values():
        if e.get("episodeFileId"):
            partage[e["episodeFileId"]] = partage.get(e["episodeFileId"], 0) + 1
    eps, non_choisis = [], 0
    for eid in sorted(attendus, key=lambda i: (attendus[i].get("seasonNumber") or 0, attendus[i].get("episodeNumber") or 0, i)):
        e = attendus[eid]
        nom = "%s S%02dE%02d" % (titre, e.get("seasonNumber") or 0, e.get("episodeNumber") or 0)
        ctx = {"sonarr_id": sid, "episode_id": eid, "download_id": dl, "nom": nom}
        f = fichiers.get(e.get("episodeFileId") or 0) or {}
        deja = faits.get(eid)
        if deja and os.path.basename(f.get("path") or "") == deja[1].get("final"):
            ctx.update(deja=deja[0], fichier_final=deja[1].get("final"))
        if episode_id and eid != episode_id:
            non_choisis += 0 if ctx.get("deja") else 1
            continue
        eps.append(ctx)
        if ctx.get("deja"):
            continue
        mes = par_ep.get(eid) or []
        prise = next((x for x in prises if x.get("episodeId") == eid), prises[0] if prises else None)
        qualite = ((((prise or {}).get("quality") or {}).get("quality") or {}).get("name") or "").strip()
        if not f.get("path"):
            ctx["refus"] = "l'épisode n'a pas de fichier sur le Trident : rien à fusionner"
        elif partage.get(e.get("episodeFileId"), 0) > 1:
            ctx["refus"] = "l'ancienne copie couvre %d épisodes (%s) : cas non traité" % (partage[e["episodeFileId"]], os.path.basename(f["path"]))
        elif not cl.sur_trident(f["path"]):
            ctx["refus"] = "le fichier de l'épisode n'est pas sur le Trident (%s)" % f["path"]
        elif not mes:
            ctx["refus"] = "aucun fichier arrivé n'est rattaché à cet épisode (%d fichier(s) vidéo dans le téléchargement, %d sans épisode établi)" % (
                len(vids), len(perdus)) + ("".join(" ; " + t for t in ecartes[:3]) + (" ; …" if len(ecartes) > 3 else ""))[:500]
        elif len(mes) > 1:
            ctx["refus"] = "%d fichiers arrivés pour cet épisode : il en faut exactement un" % len(mes)
        elif len(mes[0]["_episodes"]) > 1:
            ctx["refus"] = "le fichier arrivé couvre %d épisodes (%s) : cas non traité" % (len(mes[0]["_episodes"]), os.path.basename(mes[0]["path"]))
        elif ((mes[0].get("series") or {}).get("id") or sid) != sid:
            ctx["refus"] = "Sonarr rattache %s à une autre série" % os.path.basename(mes[0]["path"])
        elif not qualite or qualite.lower() == "unknown":
            ctx["refus"] = "pas d'événement « grabbed » de qualité connue pour ce téléchargement : la version prise n'est pas établie"
        else:
            rejets = [j.get("reason") or "" for j in mes[0].get("rejections") or [] if not RX_ILLISIBLE.search(j.get("reason") or "")]
            if rejets:
                ctx["refus"] = "autre motif de refus de Sonarr sur le fichier, non contourné : %s" % rejets[0][:160]
        if mes and len(mes) == 1:
            ctx["nouveau"] = mes[0]["path"]
        if f.get("path"):
            ctx["ancien"] = f["path"]
        if not ctx.get("refus"):
            ctx.update({"ancienne_qualite": (((f.get("quality") or {}).get("quality") or {}).get("name") or ""), "qualite": qualite,
                        "version_prise": prise.get("sourceTitle") or "", "vo": vo, "animation": anime or "Animation" in genres or "Anime" in genres,
                        "japonais": anime or vo == "jpn",
                        "titre": "%s - S%02dE%02d%s" % (titre, e.get("seasonNumber") or 0, e.get("episodeNumber") or 0,
                                                       " - " + e["title"] if e.get("title") else "")})
    saisons = sorted({attendus[i].get("seasonNumber") for i in attendus if attendus[i].get("seasonNumber") is not None})
    return {"sonarr_id": sid, "download_id": dl, "file_ids": sorted({r["id"] for r in file_ if r.get("id")}), "titre": titre,
            "nom": "%s%s (%d épisode(s))" % (titre, " saison %s" % "+".join(map(str, saisons)) if saisons else "", len(attendus)),
            "chemin": serie.get("path") or "", "episodes": eps, "non_choisis": non_choisis, "episode_seul": episode_id,
            "fichier_recu": file_[0].get("title") or ""}


def json_episode(ep, verdict, raison="", x=None, **plus):
    d = en_json(ep, verdict, raison, x, **plus)
    d.pop("outil", None)
    if ep.get("fichier_final") and not d.get("fichier_final"):
        d["fichier_final"] = ep["fichier_final"]
    return d


def json_serie(L, verdict, raison, episodes, **plus):
    d = {"outil": "trident-fusion", "app": "sonarr", "verdict": verdict, "raison": raison, "genere": cl.iso(time.time()),
         "sonarr_id": L["sonarr_id"], "download_id": L["download_id"], "nom": L["nom"], "fichier_recu": L["fichier_recu"], "episodes": episodes,
         "possibles": sum(1 for e in episodes if e["verdict"] in ("possible", "fait")), "refuses": sum(1 for e in episodes if e["verdict"] == "refus"),
         "commande": "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --appliquer --download-id %s" % L["download_id"]}
    if L.get("episode_seul"):
        d["commande"] += " --sonarr-episode-id %d" % L["episode_seul"]
    d.update(plus)
    return d


def examiner_episode(ep, lire):
    """-> (verdict, raison, résultat de examiner ou None) pour un épisode du contexte. Ne lève pas (sauf Report)."""
    if ep.get("deja"):
        return "deja", "déjà fusionné par le lot %s" % ep["deja"], None
    if ep.get("refus"):
        return "refus", ep["refus"], None
    try:
        x = examiner(ep, lire)
        for l in resume(ep, x):
            log(l)
        return "possible", "", x
    except Refus as e:
        return "refus", str(e), None
    except (Panne, OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        return "erreur", "%s : %s" % (type(e).__name__, str(e)[:300]), None


def bilan_serie(L, episodes):
    """-> (code, verdict d'ensemble, raison) d'après les verdicts des épisodes."""
    v = [e["verdict"] for e in episodes]
    if any(x in ("possible", "fait") for x in v):
        return (1 if "erreur" in v else 0), ("fait" if "fait" in v else "possible"), ""
    if "erreur" in v:
        return 1, "erreur", " ; ".join("%s : %s" % (e["nom"], e["raison"]) for e in episodes if e["verdict"] == "erreur")[:600]
    if v and all(x == "deja" for x in v):
        return 0, "possible", "tous les épisodes demandés sont déjà fusionnés"
    return 3, "refus", ("aucun épisode fusionnable : " + " ; ".join("%s : %s" % (e["nom"].replace(L["titre"] + " ", ""), e["raison"])
                                                                   for e in episodes if e["verdict"] == "refus"))[:900]


def simuler_serie(L, lire):
    episodes = []
    for ep in L["episodes"]:
        verdict, raison, x = examiner_episode(ep, lire)
        if verdict != "possible":
            log("%s : %s : %s" % (ep["nom"], {"refus": "REFUS", "deja": "DÉJÀ FAIT", "erreur": "ERREUR"}[verdict], raison))
        episodes.append(json_episode(ep, verdict, raison, x))
    code, verdict, raison = bilan_serie(L, episodes)
    n = sum(1 for e in episodes if e["verdict"] == "possible")
    log("%s : %d épisode(s) fusionnable(s) sur %d%s" % (L["nom"], n, len(episodes), "" if not L["non_choisis"] else
                                                       " (%d autre(s) épisode(s) du téléchargement non demandé(s))" % L["non_choisis"]))
    d = json_serie(L, verdict, raison, episodes)
    if n:
        log("SIMULATION : rien n'est écrit. Pour faire la fusion : %s" % d["commande"])
    return code, d


def retirer_de_la_file(arr, ids):
    """Sonarr : une ligne de file par épisode d'un même téléchargement ; le retrait de la première retire le téléchargement entier, les
    suivantes peuvent alors ne plus exister (404). Sans liste noire, sans relance."""
    faits = 0
    for i in ids:
        try:
            arr("DELETE", "/queue/%d?removeFromClient=true&blocklist=false&skipRedownload=true" % i)
            faits += 1
        except urllib.error.HTTPError as e:
            if e.code != 404 or not faits:
                raise
    return faits


def appliquer_serie(arr, L, lire):
    """Les épisodes possibles, l'un après l'autre, dans un seul lot ; RescanSeries ; retrait de la file seulement si tout est traité."""
    dossier_serie = vers_hote(L["chemin"]).rstrip("/")
    if lecture_en_cours(dossier_serie, True):
        raise Report("la box lit cette série en ce moment : à relancer après la lecture")
    lot, base, manifeste = [None], [None], {}

    def ecrire():
        with open(os.path.join(base[0], "retour.json.tmp"), "w", encoding="utf-8") as f:
            json.dump(manifeste, f, ensure_ascii=False, indent=1)
        os.replace(os.path.join(base[0], "retour.json.tmp"), os.path.join(base[0], "retour.json"))
        with open(os.path.join(base[0], "LISEZMOI.txt"), "w", encoding="utf-8") as f:
            f.write("%s : copies d'origine de %d épisode(s) de « %s », remplacées par des fusions sans réencodage.\n%s\n"
                    "Retour arrière (tous les épisodes du lot) : python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --retour %s\n"
                    "À la main : remettre chaque fichier dans son dossier (retour.json : « dossier »), en retirer le fichier « final », rendre leur "
                    "nom aux fichiers voisins, puis « Actualiser » la série dans Sonarr.\n" % (
                        time.strftime("%d/%m/%Y"), len(manifeste["episodes"]), L["titre"],
                        "\n".join("- %s : %s -> %s (%+d ms) ; version prise : %s" % (e["nom"], e["ancien"], e["final"], round(e["decalage_ms"]),
                                                                                 e.get("version_prise") or "?") for e in manifeste["episodes"]), lot[0]))
    episodes, x_de = [], {}
    for ep in L["episodes"]:
        verdict, raison, x = examiner_episode(ep, lire)
        plus = {}
        if verdict == "possible":
            if not lot[0]:
                lot[0] = nom_lot(slug(os.path.basename(dossier_serie)) + "-serie-fusion")
                base[0] = os.path.join(CORBEILLE, lot[0], "Séries", os.path.basename(dossier_serie))
                manifeste.update({"outil": "trident-fusion", "type": "serie", "lot": lot[0], "fait": cl.iso(time.time()), "sonarr_id": L["sonarr_id"],
                                  "nom": L["titre"], "dossier_serie": dossier_serie, "download_id": L["download_id"], "episodes": []})
            rel = os.path.relpath(os.path.dirname(vers_hote(ep["ancien"])), dossier_serie)
            garde = os.path.normpath(os.path.join(base[0], rel))
            if rel.startswith("..") or not garde.startswith(base[0]):
                verdict, raison = "refus", "le fichier de l'épisode n'est pas dans le dossier de la série"
            else:
                def noter(e, ep=ep, rel=rel):
                    manifeste["episodes"].append(dict(e, episode_id=ep["episode_id"], nom=ep["nom"], garde=rel, etat="en cours"))
                    ecrire()
                try:
                    _, recalage = fusionner(ep, x, lot[0], garde, noter, COPIE_SERIES)
                    manifeste["episodes"][-1]["etat"] = "fait"
                    ecrire()
                    verdict, plus = "fait", {"recalage_ms": recalage, "lot": lot[0]}
                    x_de[ep["episode_id"]] = x
                except Refus as e:
                    verdict, raison = "refus", str(e)
                except (Panne, OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
                    verdict, raison = "erreur", "%s : %s" % (type(e).__name__, str(e)[:300])
                if verdict != "fait" and manifeste["episodes"] and manifeste["episodes"][-1].get("etat") == "en cours":
                    manifeste["episodes"].pop()          # la bascule a été défaite : cet épisode n'est pas dans le lot
                    ecrire()
        if verdict != "fait":
            log("%s : %s : %s" % (ep["nom"], {"refus": "REFUS", "deja": "DÉJÀ FAIT", "erreur": "ERREUR", "possible": "?"}[verdict], raison))
        episodes.append(json_episode(ep, verdict, raison, x, **plus))
    faits = [e for e in episodes if e["verdict"] == "fait"]
    if lot[0] and not faits:                          # lot ouvert pour rien (seul un contrôle après fusion a refusé)
        for n in ("retour.json", "LISEZMOI.txt"):   # jamais de suppression récursive ici : s'il reste autre chose, le dossier reste
            if base[0] and os.path.isfile(os.path.join(base[0], n)):
                os.remove(os.path.join(base[0], n))
        for d, _, _ in sorted(os.walk(os.path.join(CORBEILLE, lot[0]), topdown=False)) if os.path.isdir(os.path.join(CORBEILLE, lot[0])) else []:
            try:
                os.rmdir(d)
            except OSError:
                pass
        if os.path.isdir(os.path.join(CORBEILLE, lot[0])):
            log("À FAIRE : le lot %s n'a aucun épisode fusionné mais n'est pas vide : à regarder" % lot[0])
        lot[0] = None
    # Sonarr : relecture du dossier de la série, puis l'élément quitte la file si TOUS ses épisodes sont traités
    reste = []
    traites = all(e["verdict"] in ("fait", "deja") for e in episodes) and not L["non_choisis"] and bool(episodes)
    try:
        if faits:
            etat = attendre_commande(arr, arr("POST", "/command", {"name": "RescanSeries", "seriesId": L["sonarr_id"]}), RESCAN_SERIE_S)
            eps = {e["id"]: e for e in arr.get("/episode", seriesId=L["sonarr_id"]) or [] if e.get("id")}
            fichiers = {f["id"]: f for f in arr.get("/episodefile", seriesId=L["sonarr_id"]) or [] if f.get("id")}
            for e in faits:
                vu = os.path.basename((fichiers.get((eps.get(e["episode_id"]) or {}).get("episodeFileId") or 0) or {}).get("path") or "")
                if etat != "completed" or vu != e["fichier_final"]:
                    traites = False
                    reste.append("Sonarr n'a pas encore pris le nouveau fichier de %s (relecture : %s ; fichier vu : %s) : « Actualiser » la série ; "
                                 "l'élément reste dans la file" % (e["nom"], etat, vu or "aucun"))
            if not reste:
                log("Sonarr : série relue, %d épisode(s) fusionné(s) vus" % len(faits))
        if traites:
            retirer_de_la_file(arr, L["file_ids"])
            log("Sonarr : tous les épisodes du téléchargement sont traités, élément retiré de la file (%s)" % ", ".join(map(str, L["file_ids"])))
        elif not reste:
            n = sum(1 for e in episodes if e["verdict"] not in ("fait", "deja")) + L["non_choisis"]
            log("Sonarr : %d épisode(s) du téléchargement non traité(s) : l'élément RESTE dans la file (rien n'est retiré, rien en liste noire)" % n)
    except Exception as e:
        traites = False
        reste.append("Sonarr n'a pas répondu après la bascule (%s) : « Actualiser » la série ; l'élément reste dans la file (relancer la commande "
                     "le retirera si tout est traité)" % type(e).__name__)
    for l in reste:
        log("À FAIRE : " + l)
    code, verdict, raison = bilan_serie(L, episodes)
    retour_ = "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --retour %s" % lot[0] if lot[0] else None
    if lot[0]:
        log("FAIT : %s, %d épisode(s) fusionné(s) sur %d. Retour arrière : %s" % (L["nom"], len(faits), len(episodes), retour_))
    return (1 if reste else code), json_serie(L, verdict, raison, episodes, lot=lot[0], retour=retour_, reste=reste, retire_de_la_file=traites)


def retour_serie(lot, base, arr=None):
    """Retour d'un lot de série : tous les épisodes du lot. Les fichiers fusionnés ne sont pas supprimés (rangés dans le lot)."""
    dossiers = sorted(os.listdir(base))
    if len(dossiers) != 1 or not os.path.isfile(os.path.join(base, dossiers[0], "retour.json")):
        raise Refus("le lot %s n'a pas de retour.json (lot fait à la main ?) : suivre son LISEZMOI.txt" % lot)
    racine = os.path.join(base, dossiers[0])
    with open(os.path.join(racine, "retour.json"), encoding="utf-8") as f:
        m = json.load(f)
    a_faire = [e for e in m.get("episodes") or [] if not e.get("retour_fait")]
    if not a_faire:
        raise Refus("retour déjà fait pour tous les épisodes du lot %s" % lot)
    if lecture_en_cours(m.get("dossier_serie") or os.path.basename(racine), True):
        raise Report("la box lit cette série en ce moment : à relancer après la lecture")
    remis, bloques = 0, []
    for e in a_faire:
        garde, dossier, ancien, final = os.path.normpath(os.path.join(racine, e.get("garde") or ".")), e["dossier"], e["ancien"], e["final"]
        if not os.path.isfile(os.path.join(garde, ancien)) or not os.path.isdir(dossier):
            bloques.append("%s : l'ancienne copie n'est plus dans le lot, ou le dossier de la saison a disparu" % e.get("nom"))
            continue
        if os.path.exists(os.path.join(dossier, ancien)):
            bloques.append("%s : un fichier porte déjà le nom de l'ancienne copie dans le dossier" % e.get("nom"))
            continue
        if os.path.isfile(os.path.join(dossier, final)):
            os.makedirs(os.path.join(garde, "fusion-retiree"), exist_ok=True)
            os.rename(os.path.join(dossier, final), os.path.join(garde, "fusion-retiree", final))
        os.rename(os.path.join(garde, ancien), os.path.join(dossier, ancien))
        for n, nn in e.get("voisins") or []:
            if os.path.isfile(os.path.join(dossier, nn)) and not os.path.exists(os.path.join(dossier, n)):
                os.rename(os.path.join(dossier, nn), os.path.join(dossier, n))
        e["retour_fait"] = cl.iso(time.time())
        remis += 1
        with open(os.path.join(racine, "retour.json.tmp"), "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        os.replace(os.path.join(racine, "retour.json.tmp"), os.path.join(racine, "retour.json"))
        log("retour du lot %s : %s remis dans %s ; le fichier fusionné est gardé dans %s/fusion-retiree" % (lot, ancien, dossier, garde))
    for b in bloques:
        log("À FAIRE : retour impossible pour " + b)
    if not remis:
        raise Refus("aucun épisode du lot %s n'a pu être remis : %s" % (lot, " ; ".join(bloques)[:400]))
    try:
        arr = arr or cl.Arr("sonarr", ecriture=True)
        attendre_commande(arr, arr("POST", "/command", {"name": "RescanSeries", "seriesId": m["sonarr_id"]}), RESCAN_SERIE_S)
        log("Sonarr : série %s relue" % m["sonarr_id"])
    except Exception as e:
        log("À FAIRE : Sonarr n'a pas répondu (%s) : « Actualiser » la série %s à la main" % (type(e).__name__, m.get("nom") or m["sonarr_id"]))
    return 1 if bloques else 0


# ---------------------------------------------------------------------------------------------------- ligne de commande
def options(a):
    o = {"mode": "--simuler", "json": False, "animation": False}
    i = 0
    while i < len(a):
        x = a[i]
        if x in ("--simuler", "--appliquer"):
            o["mode"] = x
        elif x == "--json":
            o["json"] = True
        elif x == "--animation":
            o["animation"] = True
        elif x in ("--radarr-id", "--sonarr-episode-id", "--download-id", "--retour", "--vo") and i + 1 < len(a):
            o[x[2:]] = a[i + 1]
            i += 1
        elif x == "--comparer" and i + 2 < len(a):
            o["mode"], o["comparer"] = x, (a[i + 1], a[i + 2])
            i += 2
        else:
            return None
        i += 1
    if "retour" in o:
        o["mode"] = "--retour"
        return o if not any(k in o for k in ("radarr-id", "sonarr-episode-id", "download-id", "comparer")) else None
    if o["mode"] == "--comparer":
        return o if not any(k in o for k in ("radarr-id", "sonarr-episode-id", "download-id")) else None
    if "sonarr-episode-id" in o:           # épisode de Sonarr, seul ou avec le téléchargement qui le contient ; jamais avec un film
        if "radarr-id" in o or not o["sonarr-episode-id"].isdigit() or int(o["sonarr-episode-id"]) < 1:
            return None
    elif ("radarr-id" in o) == ("download-id" in o) or ("radarr-id" in o and not o["radarr-id"].isdigit()):
        return None
    if "download-id" in o and not re.fullmatch(r"[A-Za-z0-9]{8,64}", o["download-id"]):
        return None
    return o


def principal(a, arr=None, lire=None, sonarr=None):
    """arr / sonarr : clients injectés par les essais. Avec un Radarr injecté et pas de Sonarr, Sonarr n'est jamais consulté."""
    o = options(a)
    if o is None:
        print(__doc__.split("usage :")[1].split("Codes :")[0], file=sys.stderr)
        return 2
    SILENCE[0] = o["json"]
    ECRIRE[0] = o["mode"] in ("--appliquer", "--retour")
    ctx, x = {}, None

    def fin(code, verdict, raison="", **plus):
        if raison:
            log("%s : %s" % ({"refus": "REFUS", "report": "REPORT", "erreur": "ERREUR"}.get(verdict, verdict), raison))
        if o["json"]:
            print(json.dumps(en_json(ctx, verdict, raison, x, **plus), ensure_ascii=False))
        return code
    try:
        import verrous
        verrous.sigterm()
    except Exception:
        pass
    try:
        if o["mode"] == "--retour":
            ctx = {"lot": o["retour"]}            # trident-fusion-demandes-20261229 : --retour --json rend aussi son verdict (lot, raison)
            with Gardes():
                code = retour(o["retour"], arr, sonarr)
            return fin(code, "retour fait" if code == 0 else "retour partiel",
                       "" if code == 0 else "certains épisodes du lot n'ont pas pu être remis : voir le journal")
        if o["mode"] == "--comparer":
            ctx = {"nom": os.path.basename(o["comparer"][1]), "ancien": o["comparer"][0], "nouveau": o["comparer"][1],
                   "vo": PD.code3(o.get("vo") or ""), "animation": o["animation"]}
            x = examiner(ctx, lire)
            for l in resume(ctx, x):
                log(l)
            return fin(0, "possible")
        ecrit = o["mode"] == "--appliquer"
        serie = "sonarr-episode-id" in o
        if not serie and "radarr-id" not in o and (sonarr is not None or arr is None):
            # --download-id seul : la file de Radarr d'abord, puis celle de Sonarr
            arr = arr or cl.Arr("radarr", ecriture=ecrit)
            dl = o["download-id"].upper()
            if not any((r.get("downloadId") or "").upper() == dl and r.get("movieId") for r in cl.file_complete(arr)):
                sonarr = sonarr or cl.Arr("sonarr", ecriture=ecrit)
                serie = any((r.get("downloadId") or "").upper() == dl and r.get("seriesId") for r in cl.file_complete(sonarr))
        if serie:
            sonarr = sonarr or cl.Arr("sonarr", ecriture=ecrit)
            L = contexte_serie(sonarr, int(o["sonarr-episode-id"]) if "sonarr-episode-id" in o else None, o.get("download-id"))
            if ecrit:
                with Gardes():
                    code, d = appliquer_serie(sonarr, L, lire)
            else:
                code, d = simuler_serie(L, lire)
            if o["json"]:
                print(json.dumps(d, ensure_ascii=False))
            return code
        arr = arr or cl.Arr("radarr", ecriture=ecrit)
        ctx = contexte(arr, int(o["radarr-id"]) if "radarr-id" in o else None, o.get("download-id"))
        if o["mode"] == "--simuler":
            x = examiner(ctx, lire)
            for l in resume(ctx, x):
                log(l)
            log("SIMULATION : rien n'est écrit. Pour faire la fusion : %s" % en_json(ctx, "possible")["commande"])
            return fin(0, "possible")
        with Gardes():
            x = examiner(ctx, lire)
            for l in resume(ctx, x):
                log(l)
            r = appliquer(arr, ctx, x)
            log("FAIT : %s. Retour arrière : %s" % (ctx["nom"], r["retour"]))
            return fin(1 if r["reste"] else 0, "fait", "", lot=r["lot"], retour=r["retour"], recalage_ms=r["recalage_ms"], reste=r["reste"])
    except Refus as e:
        return fin(3, "refus", str(e))
    except Report as e:
        return fin(4, "report", str(e))
    except cl.EcritureInterdite as e:
        return fin(1, "erreur", str(e))
    except (Panne, OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
        return fin(1, "erreur", "%s : %s" % (type(e).__name__, str(e)[:300]))


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
