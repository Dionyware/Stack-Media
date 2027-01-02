#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fabriquer-signaux.py : SIGNAUX DE TEST de la calibration de la barre de son (calibration-son-20261231).

Ce sont des signaux FABRIQUÉS par ffmpeg (sources lavfi : bruit rose, sinusoïde, fond noir), jamais des médias : aucun fichier de la
médiathèque n'est lu ni réencodé. Seul fichier relu : les voies que ce script vient de fabriquer (assemblage du « tour des voies »).

Sortie (hors git) : /srv/media/library/calibration-son/
  - vu par la box en smb://10.0.0.10/media/calibration-son/ (partage « media » en lecture seule ; HORS sources Kodi : aucune fiche, aucun scan),
  - vu par la page (media-demandes) en /data/library/calibration-son/ (montage déjà en lecture seule),
  - même rangement que /srv/media/library/seance/ (cartons de la séance). Autre dossier : variable CALIBRATION_SORTIE (essais seulement).

Fichiers (MKV : image 1920x1080 24 i/s H.264 avec le nom de la voie à l'écran ; son FLAC 7.1 48 kHz 24 bits = LPCM 7.1 sur le HDMI,
ordre FL FR FC LFE BL BR SL SR) :
  voie-FL.mkv … voie-SR.mkv   30 s, bruit rose dans UNE voie, les 7 autres en silence numérique
                              voies : bande 500 Hz - 2 kHz ; caisson (LFE) : bande 30 - 80 Hz ; -20 dBFS RMS (astats : plein échelle = carré)
  toutes-voies.mkv            tour des voies, 5 s chacune : FL FC FR SR BR BL SL LFE (sens horaire, puis le caisson)
  synchro.mkv                 60 s, flash blanc de 2 images (83 ms) ET bip 1 kHz de 83 ms au même instant, 1 par seconde (FL FC FR)
  manifeste.json              liste, durées, niveaux mesurés après fabrication, sha256 (lu par calibration.py et par --retour)

usage : fabriquer-signaux.py --simuler | --appliquer | --retour
  --simuler    contrôle (pool monté, image docker, police, place) et affiche les commandes ffmpeg ; n'écrit RIEN, ne lance pas ffmpeg
  --appliquer  fabrique dans un dossier caché temporaire de la sortie, contrôle chaque niveau, puis met en place ; un jeu précédent est
               déplacé dans .precedent-<date>/ (dossier caché, invisible par SMB)
  --retour     retire SEULEMENT les fichiers listés par manifeste.json dont l'empreinte correspond, puis le dossier s'il est vide
ffmpeg : image docker de la pile (media-trailers:actuel), sans réseau, compte media, système en lecture seule, priorité basse."""
import datetime, hashlib, json, os, re, shutil, subprocess, sys, tempfile

SORTIE_DEFAUT = "/srv/media/library/calibration-son"
SORTIE = os.environ.get("CALIBRATION_SORTIE", SORTIE_DEFAUT)
POOL = "/srv/media/library"
IMAGE = "media-trailers:actuel"
DOCKER = os.environ.get("CALIBRATION_DOCKER", "docker")   # essais : binaire introuvable = docker jamais appelé
POLICE = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
UID_GID = "985:966"                       # compte media (comme seance-clips.sh)
VERSION = 1

NIVEAU_RMS_DB = -20.0                     # cible, mesurée par astats (référence : signal carré plein échelle)
TOLERANCE_DB = 0.3                        # contrôle après fabrication
DUREE_VOIE = 30
DUREE_TOUR = 5
DUREE_SYNCHRO = 60
TAUX = 48000
IPS = 24                                  # images par seconde : le flash de la seconde k commence exactement à t = k
BANDE_VOIES = (500, 2000)
BANDE_CAISSON = (30, 80)
CANAUX = ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")   # disposition ffmpeg « 7.1 » = ordre FLAC / WAVE
TOUR = ("FL", "FC", "FR", "SR", "BR", "BL", "SL", "LFE")
NOMS = {"FL": "AVANT GAUCHE", "FR": "AVANT DROITE", "FC": "CENTRE", "LFE": "CAISSON",
        "BL": "ARRIERE GAUCHE", "BR": "ARRIERE DROITE", "SL": "COTE GAUCHE", "SR": "COTE DROIT"}
GRAINE = {c: i + 11 for i, c in enumerate(CANAUX)}        # bruit reproductible : même fichier à chaque fabrication


def fichiers_attendus():
    return ["voie-%s.mkv" % c for c in CANAUX] + ["toutes-voies.mkv", "synchro.mkv"]


def bande(canal):
    return BANDE_CAISSON if canal == "LFE" else BANDE_VOIES


# ---------------------------------------------------------------- commandes ffmpeg (chemins vus DANS le conteneur : /o = dossier de travail)
def docker_prefixe(travail):
    return [DOCKER, "run", "--rm", "--network", "none", "--user", UID_GID, "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--memory", "2g", "--cpus", "4", "--cpu-shares", "128",
            "--tmpfs", "/tmp:size=64m", "-v", "%s:/o" % travail, "-v", "%s:/sans.ttf:ro" % POLICE, IMAGE, "nice", "-n", "19"]


def filtre_bande(canal):
    """Bruit rose limité en bande : deux passe-haut et deux passe-bas du 2e ordre (pente 24 dB/octave de chaque côté)."""
    b, h = bande(canal)
    return "highpass=f=%d:poles=2,highpass=f=%d:poles=2,lowpass=f=%d:poles=2,lowpass=f=%d:poles=2" % (b, b, h, h)


def cmd_bruit(canal, duree=DUREE_VOIE):
    """Passe 1 : bruit mono (flottant) dans /o/bruit-<canal>.wav ; 2 s de plus au début, coupées (régime établi des filtres)."""
    src = "anoisesrc=color=pink:sample_rate=%d:amplitude=0.5:seed=%d:duration=%d" % (TAUX, GRAINE[canal], duree + 2)
    return ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", src,
            "-af", filtre_bande(canal) + ",atrim=start=2,asetpts=PTS-STARTPTS", "-c:a", "pcm_f32le", "/o/bruit-%s.wav" % canal]


def cmd_mesure(fichier, par_canal=False):
    """Passe 2 : niveau RMS et crête (astats) ; lecture seule du fichier fabriqué."""
    af = ("astats=measure_perchannel=RMS_level+Peak_level:measure_overall=none" if par_canal
          else "astats=measure_perchannel=none:measure_overall=RMS_level+Peak_level")
    return ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info", "-i", fichier, "-map", "0:a:0", "-af", af, "-f", "null", "-"]


def texte_ecran(canal):
    b, h = bande(canal)
    return NOMS[canal] + "  " + canal, "Bruit rose %d - %d Hz   -20 dBFS RMS   calibration" % (b, h)


def video_voie(canal, duree):
    t1, t2 = texte_ecran(canal)
    return ("color=c=black:s=1920x1080:r=%d:d=%d,drawtext=fontfile=/sans.ttf:text='%s':fontcolor=0xD4A54A:fontsize=120:"
            "x=(w-text_w)/2:y=(h-text_h)/2-40,drawtext=fontfile=/sans.ttf:text='%s':fontcolor=0xAAA598:fontsize=40:"
            "x=(w-text_w)/2:y=(h/2)+90,format=yuv420p" % (IPS, duree, t1, t2))


def cmd_voie(canal, gain_db, duree=DUREE_VOIE):
    """Passe 3 : MKV final. Le bruit mono (gain corrigé, fondus de 0,25 s) part dans le seul canal `canal` ; les autres restent à zéro."""
    af = "volume=%.3fdB,afade=t=in:d=0.25,afade=t=out:st=%.2f:d=0.25,pan=7.1|%s=c0,aformat=sample_fmts=s32:channel_layouts=7.1" % (
        gain_db, duree - 0.25, canal)
    return ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", video_voie(canal, duree),
            "-i", "/o/bruit-%s.wav" % canal, "-map", "0:v", "-map", "1:a", "-af", af, "-t", str(duree),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-g", str(IPS), "-c:a", "flac", "-bits_per_raw_sample", "24",
            "-ar", str(TAUX), "-metadata", "title=Calibration %s" % NOMS[canal].title(), "-metadata:s:a:0", "title=LPCM 7.1 %s" % canal,
            "/o/voie-%s.mkv" % canal]


def cmd_tour():
    """Tour des voies : 5 premières secondes de chaque voie fabriquée, mises bout à bout (nos propres fichiers, pas des médias)."""
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    for c in TOUR:
        args += ["-t", str(DUREE_TOUR), "-i", "/o/voie-%s.mkv" % c]
    fc = "".join("[%d:v][%d:a]" % (i, i) for i in range(len(TOUR))) + "concat=n=%d:v=1:a=1[v][a]" % len(TOUR)
    return args + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-g", str(IPS),
                   "-c:a", "flac", "-bits_per_raw_sample", "24", "-ar", str(TAUX), "-metadata", "title=Calibration tour des voies",
                   "/o/toutes-voies.mkv"]


def cmd_synchro(duree=DUREE_SYNCHRO):
    """Flash blanc plein écran sur les images 0 et 1 de chaque seconde ; bip 1 kHz (-12 dBFS crête) de 2/24 s au même instant."""
    v = ("color=c=black:s=1920x1080:r=%d:d=%d,drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='lt(mod(n,%d),2)',"
         "drawtext=fontfile=/sans.ttf:text='SYNCHRO IMAGE ET SON':fontcolor=0xD4A54A:fontsize=48:x=(w-text_w)/2:y=h-120,format=yuv420p"
         % (IPS, duree, IPS))
    a = "aevalsrc=exprs='0.25*sin(2*PI*1000*t)*lt(mod(t,1),%.6f)':s=%d:d=%d" % (2.0 / IPS, TAUX, duree)
    return ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", v, "-f", "lavfi", "-i", a,
            "-af", "pan=7.1|FL=c0|FR=c0|FC=c0,aformat=sample_fmts=s32:channel_layouts=7.1", "-t", str(duree),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-g", str(IPS), "-c:a", "flac", "-bits_per_raw_sample", "24",
            "-ar", str(TAUX), "-metadata", "title=Calibration synchro image et son", "/o/synchro.mkv"]


def entrees_fichier(cmd):
    """Fichiers lus par une commande (après -i, hors lavfi) : ne doivent venir QUE du dossier de travail /o."""
    out = []
    for i, a in enumerate(cmd):
        if a == "-i" and i + 1 < len(cmd) and not (i >= 2 and cmd[i - 2] == "-f" and cmd[i - 1] == "lavfi"):
            out.append(cmd[i + 1])
    return out


def plan():
    """Liste ordonnée (étiquette, commande ou None pour une étape calculée)."""
    p = []
    for c in CANAUX:
        p.append(("bruit %s" % c, cmd_bruit(c)))
        p.append(("mesure bruit %s" % c, cmd_mesure("/o/bruit-%s.wav" % c)))
        p.append(("voie %s (gain calculé)" % c, cmd_voie(c, 0.0)))
        p.append(("contrôle voie %s" % c, cmd_mesure("/o/voie-%s.mkv" % c, par_canal=True)))
    p.append(("tour des voies", cmd_tour()))
    p.append(("synchro", cmd_synchro()))
    return p


# ---------------------------------------------------------------- lecture des mesures astats
def lire_astats(texte):
    """-> {"global": (rms, crete)} ou {"canaux": [(rms, crete), …]} lus dans la sortie d'erreur d'ffmpeg (« -inf » = silence numérique)."""
    canaux, glob = [], [None, None]
    cur = glob
    for ligne in texte.splitlines():
        if re.search(r"Channel:\s*\d+", ligne):
            cur = [None, None]
            canaux.append(cur)
            continue
        m = re.search(r"(RMS|Peak) level dB:\s*(\S+)", ligne)
        if m:
            cur[0 if m.group(1) == "RMS" else 1] = float(m.group(2))
    return {"canaux": [tuple(c) for c in canaux]} if canaux else {"global": tuple(glob)}


def controle_voie(canal, mesures):
    """Le canal visé à la cible (± TOLERANCE_DB), crête < -1 dBFS, les 7 autres en silence numérique. -> liste d'erreurs."""
    err = []
    ch = mesures.get("canaux") or []
    if len(ch) != 8:
        return ["%s : %d canaux lus au lieu de 8" % (canal, len(ch))]
    for i, (r, p) in enumerate(ch):
        nom = CANAUX[i]
        if nom == canal:
            if r is None or abs(r - NIVEAU_RMS_DB) > TOLERANCE_DB:
                err.append("%s : niveau %s dB au lieu de %.1f" % (canal, r, NIVEAU_RMS_DB))
            if p is None or p > -1.0:
                err.append("%s : crête %s dBFS (écrêtage possible)" % (canal, p))
        elif r is not None and r > -120:
            err.append("%s : le canal %s n'est pas muet (%.1f dB)" % (canal, nom, r))
    return err


# ---------------------------------------------------------------- exécution
def lancer(travail, cmd):
    r = subprocess.run(docker_prefixe(travail) + cmd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise SystemExit("ffmpeg en échec (%s) : %s" % (cmd[-1], (r.stderr or "")[-600:]))
    return r.stderr


def sha256(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verifications():
    """-> liste (ok, texte). Aucune écriture."""
    v = []
    if SORTIE == SORTIE_DEFAUT:
        v.append((os.path.ismount(POOL), "pool %s monté" % POOL))
    v.append((os.path.isdir(os.path.dirname(SORTIE.rstrip("/"))), "dossier parent de %s présent" % SORTIE))
    v.append((os.path.exists(POLICE), "police %s présente" % POLICE))
    try:
        r = subprocess.run([DOCKER, "image", "inspect", "--format", "{{.Id}}", IMAGE], capture_output=True, text=True, timeout=30)
        v.append((r.returncode == 0, "image docker %s présente" % IMAGE))
    except (OSError, subprocess.TimeoutExpired):
        v.append((False, "docker joignable"))
    try:
        libre = shutil.disk_usage(os.path.dirname(SORTIE.rstrip("/")) or "/").free
        v.append((libre > 2 * 1024 ** 3, "place libre %.0f Go (2 Go demandés au plus)" % (libre / 1024 ** 3)))
    except OSError:
        v.append((False, "place libre lisible"))
    return v


def simuler():
    print("calibration-son : SIMULATION (rien n'est écrit, ffmpeg n'est pas lancé)")
    print("sortie : %s  (box : smb://10.0.0.10/media/calibration-son/ ; page : /data/library/calibration-son/)" % SORTIE)
    for ok, t in verifications():
        print("  [%s] %s" % ("ok" if ok else "!!", t))
    print("fichiers à fabriquer (%d) : %s + manifeste.json" % (len(fichiers_attendus()), ", ".join(fichiers_attendus())))
    print("niveau : %.1f dBFS RMS (astats), contrôle ± %.1f dB ; voies %d-%d Hz, caisson %d-%d Hz ; %d s par voie, tour %d x %d s, synchro %d s"
          % (NIVEAU_RMS_DB, TOLERANCE_DB, BANDE_VOIES[0], BANDE_VOIES[1], BANDE_CAISSON[0], BANDE_CAISSON[1], DUREE_VOIE, len(TOUR), DUREE_TOUR, DUREE_SYNCHRO))
    if os.path.exists(os.path.join(SORTIE, "manifeste.json")):
        print("un jeu existe déjà : il serait déplacé dans %s/.precedent-<date>/" % SORTIE)
    print("commandes (préfixe : %s) :" % " ".join(docker_prefixe("<travail>")[:4] + ["…", IMAGE]))
    for etiquette, cmd in plan():
        print("  - %s : %s" % (etiquette, " ".join(cmd)))
    return 0


def appliquer():
    v = verifications()
    ko = [t for ok, t in v if not ok]
    if ko:
        raise SystemExit("arrêt, contrôle en échec : " + " ; ".join(ko))
    os.makedirs(SORTIE, mode=0o755, exist_ok=True)
    travail = tempfile.mkdtemp(prefix=".fab-", dir=SORTIE)
    os.chmod(travail, 0o777)       # le conteneur écrit en compte media ; dossier caché, retiré en fin de passage
    try:
        niveaux = {}
        for c in CANAUX:
            lancer(travail, cmd_bruit(c))
            rms, _ = lire_astats(lancer(travail, cmd_mesure("/o/bruit-%s.wav" % c)))["global"]
            gain = NIVEAU_RMS_DB - rms
            lancer(travail, cmd_voie(c, gain))
            m = lire_astats(lancer(travail, cmd_mesure("/o/voie-%s.mkv" % c, par_canal=True)))
            e = controle_voie(c, m)
            if e:
                raise SystemExit("contrôle en échec : " + " ; ".join(e))
            niveaux[c] = {"rms_db": round(m["canaux"][CANAUX.index(c)][0], 2), "crete_db": round(m["canaux"][CANAUX.index(c)][1], 2), "gain_db": round(gain, 2)}
            os.remove(os.path.join(travail, "bruit-%s.wav" % c))
            print("voie %s : %.2f dB RMS" % (c, niveaux[c]["rms_db"]))
        lancer(travail, cmd_tour())
        lancer(travail, cmd_synchro())
        if os.path.exists(os.path.join(SORTIE, "manifeste.json")):
            prec = os.path.join(SORTIE, ".precedent-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
            os.makedirs(prec)
            for n in fichiers_attendus() + ["manifeste.json"]:
                if os.path.exists(os.path.join(SORTIE, n)):
                    os.replace(os.path.join(SORTIE, n), os.path.join(prec, n))
            print("jeu précédent déplacé dans %s" % prec)
        man = {"version": VERSION, "fabrique_le": datetime.datetime.now().isoformat(timespec="seconds"), "niveau_cible_db": NIVEAU_RMS_DB,
               "reference": "astats (plein échelle = carré)", "bande_voies_hz": BANDE_VOIES, "bande_caisson_hz": BANDE_CAISSON,
               "disposition": "7.1 " + " ".join(CANAUX), "smb": "smb://10.0.0.10/media/calibration-son", "niveaux": niveaux, "fichiers": {}}
        for n in fichiers_attendus():
            src = os.path.join(travail, n)
            os.chmod(src, 0o644)
            man["fichiers"][n] = {"octets": os.path.getsize(src), "sha256": sha256(src),
                                  "duree_s": DUREE_SYNCHRO if n == "synchro.mkv" else DUREE_TOUR * len(TOUR) if n == "toutes-voies.mkv" else DUREE_VOIE}
            os.replace(src, os.path.join(SORTIE, n))
        tmp = os.path.join(SORTIE, ".manifeste.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(man, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(SORTIE, "manifeste.json"))
        print("fait : %d fichiers dans %s ; retour : %s --retour" % (len(fichiers_attendus()), SORTIE, os.path.abspath(__file__)))
    finally:
        shutil.rmtree(travail, ignore_errors=True)
    return 0


def retour():
    mp = os.path.join(SORTIE, "manifeste.json")
    if not os.path.exists(mp):
        print("rien à retirer (pas de manifeste dans %s)" % SORTIE)
        return 0
    with open(mp, encoding="utf-8") as f:
        man = json.load(f)
    gardes = 0
    for n, d in (man.get("fichiers") or {}).items():
        p = os.path.join(SORTIE, os.path.basename(n))
        if not os.path.exists(p):
            continue
        if sha256(p) != d.get("sha256"):
            print("conservé (modifié depuis la fabrication) : %s" % p); gardes += 1; continue
        os.remove(p); print("retiré : %s" % p)
    if not gardes:
        os.remove(mp); print("retiré : %s" % mp)
    try:
        os.rmdir(SORTIE); print("dossier retiré : %s" % SORTIE)
    except OSError:
        print("dossier gardé (non vide : jeux précédents ou fichiers conservés) : %s" % SORTIE)
    return 0


def main(argv):
    if len(argv) != 2 or argv[1] not in ("--simuler", "--appliquer", "--retour"):
        print("usage : fabriquer-signaux.py --simuler | --appliquer | --retour", file=sys.stderr)
        return 2
    return {"--simuler": simuler, "--appliquer": appliquer, "--retour": retour}[argv[1]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
