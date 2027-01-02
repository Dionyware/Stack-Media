#!/usr/bin/env python3
"""Essai de scripts/qualite/trident-fusion.py (trident-fusion-20261228) : de PETITS mkv fabriqués pour l'essai (60 s, ffmpeg de l'image de
sonde media-dovi:1, sans réseau) avec un décalage CONNU entre l'ancienne copie et le nouveau fichier, un faux Radarr en mémoire, et tout
l'état (Trident, corbeille, verrous, journal) dans un dossier temporaire. Rien n'est lu ni écrit dans la vraie pile ; aucune requête
vers Radarr, Sonarr ou la box. Vérifie les refus (durées, décalage non constant, corrélation faible, place, piste perdue), la fusion
complète (pistes, pistes par défaut, recalage ~ 0 ms, ancienne copie gardée, file vidée sans liste noire) et le retour arrière.
trident-fusion-series-20261229 : faux Sonarr, une saison de 2 épisodes dans un seul téléchargement, dont un refusé (autre doublage) :
verdict par épisode, un lot pour la saison, RescanSeries, l'élément ne quitte la file que quand les deux épisodes sont traités, retour
du lot.
trident-fusion-absolus-20261229 : faux Sonarr avec /parse, fichiers arrivés nommés par leur numéro absolu (« Série - 001.mkv ») : épisode
reconnu, série différente, plusieurs épisodes, numéro lu sans série reconnue, Sonarr qui ne répond pas (règles d'avant).
Code 0 si tout passe, 1 sinon. Durée : une à deux minutes."""
import contextlib, fcntl, io, json, os, shutil, subprocess, sys, tempfile

TMP = tempfile.mkdtemp(prefix="trident-fusion-test-")     # TMPDIR : un dossier que le démon Docker voit (pas le /tmp privé d'une unité)
os.chmod(TMP, 0o755)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chaine_faux import FauxArr, bilan, charger, element, verifier   # noqa: E402

FILMS = TMP + "/trident/Films"
DOSSIER = "Film Essai (2020) {tmdb-1}"
ANCIEN = DOSSIER + " [Bluray-720p][AC3 5.1][x264]"
FINAL = DOSSIER + " [WEBDL-1080p][AAC 2.0][x264].mkv"
ARRIVE = TMP + "/arrive/Film Essai - Film.mkv"
for k in list(os.environ):
    if k.startswith("TRIDENT_FUSION_"):
        del os.environ[k]
os.environ.update({"TRIDENT_FUSION_RACINES": json.dumps({"/data/trident/films/": FILMS + "/", "/data/trident/series/": TMP + "/trident/Séries/"}), "TRIDENT_FUSION_ETAT": TMP + "/etat",
                   "TRIDENT_FUSION_MARGE_GO": "0", "TRIDENT_FUSION_COPIE": '["cat"]', "TRIDENT_FUSION_KODI": "non",
                   "TRIDENT_FUSION_KODI_VERROU": TMP + "/KODI-VERROU", "TRIDENT_FUSION_VERROU_RAPATRIEMENT": TMP + "/rapatriement/.verrou",
                   "TRIDENT_FUSION_PROPRIETAIRE": "non"})
tf = charger("qualite/trident-fusion.py", "trident_fusion")

# ------------------------------------------------------------------------------------------------ règles pures (sans fichier)
import numpy   # noqa: E402


def piste(t, n, codec, langue="", canaux=0, debit=0, **plus):
    return dict({"t": t, "n": n, "codec": codec, "profil": "", "langue": langue, "canaux": canaux, "debit": debit, "titre": "", "defaut": False,
                 "force": False, "commentaire": False, "malentendants": False, "l": 0, "h": 0, "hdr": False}, **plus)


def fiche_(pistes, duree=6000.0, chapitres=0):
    return {"chemin": "", "duree": duree, "taille": 10 ** 9, "chapitres": chapitres, "pistes": pistes}


rng = numpy.random.default_rng(1)
bruit = rng.standard_normal(8000 * 30)
d, c = tf.correlation(bruit[37:], bruit[:-37])       # l'ancien est en AVANCE de 37 échantillons : il faut l'ajouter à ses temps
verifier("corrélation : signe et valeur du décalage (+37 échantillons = +4,6 ms), corrélation ~ 1", abs(d - 4.625) < 0.01 and c > 0.99)
d, c = tf.correlation(bruit[:-37], bruit[37:])
verifier("corrélation : ancien en retard -> décalage négatif", abs(d + 4.625) < 0.01)
verifier("corrélation : deux sons sans rapport -> faible", tf.correlation(bruit, rng.standard_normal(8000 * 30))[1] < 0.2)
verifier("mesures : médiane retenue quand tout concorde", tf.juger_mesures([(10, 14.9, 0.97), (50, 15.0, 0.95), (90, 15.2, 0.96)]) == 15.0)
for nom, mesures, mot in (("décalage non constant", [(10, 0.0, 0.97), (50, 200.0, 0.95), (90, 200.0, 0.96)], "non constant"),
                          ("corrélation faible à un seul endroit", [(10, 15.0, 0.97), (50, 15.0, 0.60), (90, 15.0, 0.96)], "corrélation faible")):
    try:
        tf.juger_mesures(mesures)
        verifier("mesures : %s -> refus" % nom, False)
    except tf.Refus as e:
        verifier("mesures : %s -> refus motivé" % nom, mot in str(e))
A = tf.au_moins_aussi_bonne
verifier("son : AAC stéréo ne vaut pas AC3 5.1 ; EAC3 5.1 640 vaut AC3 5.1 448 ; AC3 5.1 384 ne vaut pas DTS 5.1 1509 ; TrueHD vaut AC3",
         not A(piste("a", 0, "aac", "fre", 2, 160000), piste("a", 0, "ac3", "fre", 6, 448000))
         and A(piste("a", 0, "eac3", "fre", 6, 640000), piste("a", 0, "ac3", "fre", 6, 448000))
         and not A(piste("a", 0, "ac3", "fre", 6, 384000), piste("a", 0, "dts", "fre", 6, 1509000))
         and A(piste("a", 0, "truehd", "fre", 6), piste("a", 0, "ac3", "fre", 6, 640000)))
verifier("son : débit inconnu -> dans le doute l'ancienne est reprise ; sans perte ne se remplace pas par du compressé",
         not A(piste("a", 0, "aac", "fre", 2), piste("a", 0, "ac3", "fre", 2, 192000))
         and not A(piste("a", 0, "eac3", "fre", 6, 768000), piste("a", 0, "dts", "fre", 6, 3000000, profil="DTS-HD MA")))
vieux = fiche_([piste("v", 0, "h264", l=1280, h=688), piste("a", 0, "ac3", "fre", 6, 448000, titre="VFi", defaut=True)], chapitres=18)
neuf = fiche_([piste("v", 0, "h264", "jpn", l=1904, h=1024), piste("a", 0, "aac", "jpn", 2, 159618, defaut=True), piste("a", 1, "aac", "fre", 2, 159615),
               piste("s", 0, "hdmv_pgs_subtitle", "fre"), piste("s", 1, "subrip", "fre")])
p = tf.planifier(vieux, neuf, "jpn", True, "Bluray-720p")
verifier("plan type (animé japonais) : la VF 5.1 de l'ancienne copie est reprise, nommée, entre le japonais et la VF stéréo",
         [(f, x["codec"], x["langue"]) for f, x in p["ordre"] if x["t"] == "a"] == [(0, "aac", "jpn"), (1, "ac3", "fre"), (0, "aac", "fre")]
         and p["reprises"][0]["titre_final"] == "Français 5.1 (VFi, Bluray-720p)")
verifier("plan type (animé japonais) : japonais par défaut, sous-titres français en TEXTE par défaut, calage sur les deux pistes françaises, chapitres de l'ancienne",
         p["defaut_son"][1]["langue"] == "jpn" and p["defaut_st"][1]["codec"] == "subrip" and p["reference"] == (0, 1, "fre")
         and p["chapitres_anciens"] is True)
verifier("nom final : format de Radarr, qualité de la version prise",
         tf.nom_final("Film Essai (2020) {tmdb-1} [Bluray-720p][AC3 5.1][x264].mkv", "WEBDL-1080p", p,
                      "Film.Essai.2020.MULTI.VFF.1080p.WEB.AAC.2.0.x264-Film")
         == "Film Essai (2020) {tmdb-1} [WEBDL-1080p][AAC 2.0][x264].mkv")
neuf_bon = fiche_([piste("v", 0, "hevc", l=3840, h=1600), piste("a", 0, "eac3", "eng", 6, 768000), piste("a", 1, "eac3", "fre", 6, 768000),
                   piste("s", 0, "subrip", "fre", force=True), piste("s", 1, "subrip", "fre")])
p2 = tf.planifier(vieux, neuf_bon, "eng", True)
verifier("VF du nouveau fichier au moins aussi bonne : rien n'est repris, anglais + ST FR complets par défaut (pas le forcé)",
         p2["reprises"] == [] and p2["defaut_son"][1]["langue"] == "eng" and p2["defaut_st"][1]["n"] == 1 and len(p2["non_reprises"]) == 1)
p3 = tf.planifier(vieux, neuf_bon, "fre", False)
verifier("film français : VF par défaut, sous-titres forcés par défaut", p3["defaut_son"][1]["langue"] == "fre" and p3["defaut_st"][1]["force"])
vieux2 = fiche_([piste("v", 0, "h264", l=1280, h=688), piste("a", 0, "ac3", "fre", 6, 448000), piste("a", 1, "ac3", "fre", 2, 192000, commentaire=True),
                 piste("s", 0, "dvd_subtitle", "eng")])
p4 = tf.planifier(vieux2, neuf_bon, "eng", True)
verifier("commentaire et sous-titres sans équivalent de l'ancienne copie : repris", [(x["t"], x["langue"]) for x in p4["reprises"]] == [("a", "fre"), ("s", "eng")])
sans_langue = fiche_([piste("v", 0, "h264", l=1280, h=688), piste("a", 0, "ac3", "und", 6, 448000)])
p5 = tf.planifier(sans_langue, neuf, "jpn", True)
verifier("ancienne copie sans étiquette de langue, une seule piste : supposée française, reprise et étiquetée, calage sur la VF du nouveau fichier",
         p5["reference"] == (0, 1, "fre") and p5["reprises"][0].get("supposee") and p5["reprises"][0]["langue"] == "fre"
         and "supposée française" in " ".join(p5["lignes"]))
for nom, a, n, voulue, mot in (
        ("le nouveau fichier n'apporte pas la VO", vieux, fiche_([piste("v", 0, "h264", l=1920, h=1080), piste("a", 0, "aac", "fre", 2)]), "eng", "VO"),
        ("image plus petite", fiche_([piste("v", 0, "h264", l=1920, h=1080), piste("a", 0, "ac3", "fre", 6)]),
         fiche_([piste("v", 0, "h264", l=1280, h=720), piste("a", 0, "aac", "eng", 2), piste("a", 1, "aac", "fre", 2)]), "eng", "plus petite"),
        ("HDR perdu", fiche_([piste("v", 0, "hevc", l=3840, h=2160, hdr=True), piste("a", 0, "ac3", "fre", 6)]),
         fiche_([piste("v", 0, "hevc", l=3840, h=2160), piste("a", 0, "aac", "eng", 2), piste("a", 1, "aac", "fre", 2)]), "eng", "HDR"),
        ("aucune langue commune", fiche_([piste("v", 0, "h264", l=1280, h=720), piste("a", 0, "ac3", "fre", 6)]),
         fiche_([piste("v", 0, "h264", l=1920, h=1080), piste("a", 0, "aac", "eng", 2)]), "eng", "aucune langue commune")):
    try:
        tf.planifier(a, n, voulue, True)
        verifier("plan : %s -> refus" % nom, False)
    except tf.Refus as e:
        verifier("plan : %s -> refus motivé" % nom, mot in str(e))
with contextlib.redirect_stderr(io.StringIO()):
    usages = [tf.principal(x) for x in ([], ["--radarr-id", "1", "--download-id", "ABCDEF123456"], ["--download-id", "x;rm"], ["--tout"],
                                    ["--appliquer"], ["--retour", "lot", "--radarr-id", "1"])]
verifier("usage : sans identifiant, avec les deux, identifiant mal formé, option inconnue -> code 2", usages == [2] * 6)

# ------------------------------------------------------------------------------------------------ fabrication des mkv d'essai
SON = "0.25*sin(2*PI*(300+8*t)*t)+0.2*sin(2*PI*(1200-5*t)*t)*(0.6+0.4*sin(2*PI*0.7*t))+0.15*sin(2*PI*700*t+3*sin(2*PI*0.31*t))"
SON_VO = "0.3*sin(2*PI*(500+5*t)*t)+0.2*sin(2*PI*(2000-9*t)*t)"
SON_AUTRE = "0.3*sin(2*PI*(900-4*t)*t)+0.2*sin(2*PI*(250+11*t)*t)*(0.5+0.5*sin(2*PI*1.3*t))"
CINQ_UN = "pan=5.1|FL=c0|FR=c0|FC=c0|LFE=0*c0|BL=0.3*c0|BR=0.3*c0"
SRC = TMP + "/src"
os.makedirs(SRC)
with open(SRC + "/fr.srt", "w", encoding="utf-8") as f:
    f.write("1\n00:00:02,000 --> 00:00:05,000\nBonjour.\n\n2\n00:00:40,000 --> 00:00:44,000\nAu revoir.\n")


def ffmpeg(*a):
    r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--user", "%d:%d" % (os.getuid(), os.getgid()), "-v", SRC + ":/t",
                        "--entrypoint", "ffmpeg", tf.IMAGE, "-v", "error", "-y"] + list(a), capture_output=True, timeout=300)
    if r.returncode != 0:
        print(r.stderr.decode(errors="replace")[-400:])
    return r.returncode == 0


def ancien(nom, son=SON, filtre="adelay=120:all=1", duree=60, codec=("-c:a", "ac3", "-b:a", "448k")):
    return ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x240:r=24:d=%d" % duree, "-f", "lavfi", "-i", "aevalsrc=%s:s=48000:d=%d" % (son, duree),
                  "-filter_complex", "[1:a]%s,%s[a]" % (filtre, CINQ_UN), "-map", "0:v", "-map", "[a]", "-c:v", "mpeg4", "-q:v", "25", *codec,
                  "-metadata:s:a:0", "language=fre", "-metadata:s:a:0", "title=VFi", "-disposition:a:0", "default", "-t", str(duree), "/t/" + nom)


def nouveau(nom, codec=("-c:a", "aac", "-b:a", "160k")):
    return ffmpeg("-f", "lavfi", "-i", "testsrc=s=640x360:r=24:d=60", "-f", "lavfi", "-i", "aevalsrc=%s:s=48000:d=60" % SON_VO,
                  "-f", "lavfi", "-i", "aevalsrc=%s:s=48000:d=60" % SON, "-i", "/t/fr.srt", "-map", "0:v", "-map", "2:a", "-map", "1:a", "-map", "3:s",
                  "-c:v", "mpeg4", "-q:v", "25", *codec, "-ac", "2", "-c:s", "srt", "-metadata:s:a:0", "language=fre", "-metadata:s:a:1", "language=jpn",
                  "-metadata:s:s:0", "language=fre", "-disposition:a:0", "default", "-disposition:a:1", "0", "-disposition:s:0", "0", "-t", "60", "/t/" + nom)


PCM = ("-c:a", "pcm_s16le")
SAUT = "asplit[x][y];[x]atrim=0:20[p1];[y]atrim=20,asetpts=PTS-STARTPTS,adelay=200:all=1[p2];[p1][p2]concat=n=2:v=0:a=1"
pret = (ancien("ancien.mkv") and nouveau("nouveau.mkv") and ancien("ancien-pcm.mkv", codec=PCM) and nouveau("nouveau-pcm.mkv", codec=PCM)
        and ancien("ancien-long.mkv", duree=70) and ancien("ancien-autre.mkv", son=SON_AUTRE) and ancien("ancien-saut.mkv", filtre=SAUT, codec=PCM))
verifier("fabrication des 7 mkv d'essai (image de sonde %s)" % tf.IMAGE, pret)
if not pret:
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(bilan())

# ------------------------------------------------------------------------------------------------ scène et faux Radarr
QUALITE = {"quality": {"id": 3, "name": "WEBDL-1080p"}}
VERSION = "Film.Essai.2020.MULTI.VFF.1080p.WEB.AAC.2.0.x264-Film"


def scene(vieux="ancien.mkv", neuf="nouveau.mkv"):
    for d in (TMP + "/trident", TMP + "/arrive", TMP + "/etat", TMP + "/rapatriement"):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(FILMS + "/" + DOSSIER)
    os.makedirs(TMP + "/arrive")
    os.makedirs(TMP + "/rapatriement")
    shutil.copy(SRC + "/" + vieux, "%s/%s/%s.mkv" % (FILMS, DOSSIER, ANCIEN))
    shutil.copy(SRC + "/" + neuf, ARRIVE)
    for suffixe, texte in ((".nfo", "https://www.themoviedb.org/movie/1\n"), (".fr.srt", "1\n00:00:01,000 --> 00:00:02,000\nVoisin.\n")):
        with open("%s/%s/%s%s" % (FILMS, DOSSIER, ANCIEN, suffixe), "w", encoding="utf-8") as f:
            f.write(texte)
    open("%s/%s/poster.jpg" % (FILMS, DOSSIER), "w").close()


def film(_=None):
    mkv = sorted(n for n in os.listdir(FILMS + "/" + DOSSIER) if n.endswith(".mkv"))
    d = {"id": 7, "title": "Film Essai", "year": 2020, "path": "/data/trident/films/" + DOSSIER, "hasFile": bool(mkv), "genres": ["Animation"],
         "originalLanguage": {"id": 8, "name": "Japanese"}}
    if mkv:
        d["movieFile"] = {"path": "/data/trident/films/%s/%s" % (DOSSIER, mkv[0]), "relativePath": mkv[0], "quality": {"quality": {"name": "Bluray-720p"}}}
    return d


def radarr(ecriture=False, messages=("Unable to parse file",), chemin=None, rejets=("Unable to parse file",), file_=None):
    e = element("radarr", 7, "Film Essai", "Film Essai - Film.mkv", "abcd1234ef", "2026-01-15T03:00:00Z", messages=messages,
                chemin=chemin or "/data/trident/films/" + DOSSIER)
    e["id"] = 555
    f = dict(film(), path=chemin) if chemin else None
    return FauxArr("radarr", {
        "/queue": [e] if file_ is None else file_, "/movie/7": (lambda p: f) if f else film, "/command/4242": {"status": "completed"},
        "/history/movie": [{"eventType": "grabbed", "downloadId": "ABCD1234EF", "movieId": 7, "sourceTitle": VERSION, "quality": QUALITE,
                            "date": "2026-01-15T03:00:00Z", "data": {"downloadUrl": "http://prowlarr:9696/2/download?apikey=SECRETSECRET"}}],
        "/manualimport": [{"path": ARRIVE, "rejections": [{"reason": r} for r in rejets]}, {"path": TMP + "/arrive/notes.nfo", "rejections": []}]},
        ecriture=ecriture)


def lancer(args, arr):
    s = io.StringIO()
    with contextlib.redirect_stdout(s):
        code = tf.principal(list(args) + ["--json"], arr=arr)
    try:
        return code, json.loads(s.getvalue().strip().splitlines()[-1])
    except (ValueError, IndexError):
        return code, {}


def inventaire():
    return sorted((os.path.join(d, n), os.path.getsize(os.path.join(d, n)), os.stat(os.path.join(d, n)).st_mtime_ns)
                  for d, _, fs in os.walk(TMP) if not d.startswith(SRC) for n in fs)


def en_place():
    return os.path.isfile("%s/%s/%s.mkv" % (FILMS, DOSSIER, ANCIEN)) and not os.path.exists("%s/%s/%s" % (FILMS, DOSSIER, FINAL)) \
        and not os.path.isdir(TMP + "/trident/.fusion-travail") and os.path.isfile(ARRIVE)


# ------------------------------------------------------------------------------------------------ mesure exacte (son non compressé)
scene("ancien-pcm.mkv", "nouveau-pcm.mkv")
r = radarr()
code, j = lancer(["--radarr-id", "7"], r)
verifier("décalage connu (l'ancienne copie a 120 ms de retard) : mesuré -120 ms à 1 ms près aux trois endroits, corrélation > 0,95",
         code == 0 and j.get("verdict") == "possible" and len(j["mesures"]) == 3
         and all(abs(m["decalage_ms"] + 120) <= 1 and m["correlation"] > 0.95 for m in j["mesures"]) and abs(j["decalage_ms"] + 120) <= 1)

# ------------------------------------------------------------------------------------------------ --simuler : rien d'écrit
scene()
avant, r = inventaire(), radarr()
code, j = lancer(["--simuler", "--download-id", "abcd1234EF"], r)
verifier("simulation (AC3 5.1 contre AAC stéréo, débuts de fichier différents) : fusion possible, code 0, -120 ms à 2 ms près, corrélation >= 0,85",
         code == 0 and j.get("verdict") == "possible" and abs(j["decalage_ms"] + 120) <= 2 and all(m["correlation"] >= 0.85 for m in j["mesures"]))
verifier("simulation : RIEN n'est écrit (aucun fichier créé, changé ou déplacé ; ni journal, ni verrou, ni dossier de travail)",
         inventaire() == avant and not os.path.exists(TMP + "/etat") and en_place())
verifier("simulation : GET seulement vers Radarr ; ni recherche ni commande",
         not r.ecritures() and {x[1].split("?")[0] for x in r.journal} == {"/queue", "/movie/7", "/history/movie", "/manualimport"})
verifier("simulation : la commande exacte à lancer, le nom du fichier final, le plan piste par piste",
         j["commande"] == "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --appliquer --download-id ABCD1234EF"
         and j["fichier_final"] == FINAL and len(j["plan"]) == 5 and "ancienne copie" in j["plan"][2] and "AC3 5.1" in j["plan"][2]
         and "japonais" in j["plan"][1] and "[par défaut]" in j["plan"][1] and "[par défaut]" in j["plan"][4])
verifier("simulation : aucun secret de l'historique dans la sortie", "SECRETSECRET" not in json.dumps(j))

# ------------------------------------------------------------------------------------------------ refus (code 3, raison en clair, rien de touché)
for nom, vieux, mot in (("durées différentes (70 s contre 60 s)", "ancien-long.mkv", "durées différentes"),
                        ("autre son (pas le même doublage)", "ancien-autre.mkv", "corrélation faible"),
                        ("200 ms insérés à la 20e seconde", "ancien-saut.mkv", "décalage non constant")):
    scene(vieux, "nouveau-pcm.mkv" if "saut" in vieux else "nouveau.mkv")
    for mode in ("--simuler", "--appliquer"):
        r = radarr(ecriture=True)
        code, j = lancer([mode, "--radarr-id", "7"], r)
        verifier("%s, %s : refus, code 3, « %s », rien de touché, rien d'écrit dans Radarr" % (mode, nom, mot),
                 code == 3 and j.get("verdict") == "refus" and mot in j.get("raison", "") and en_place() and not r.ecritures())
scene()
tf.MARGE = 10 ** 18
r = radarr(ecriture=True)
code, j = lancer(["--appliquer", "--radarr-id", "7"], r)
verifier("place insuffisante : refus, code 3, rien de touché", code == 3 and "place insuffisante" in j.get("raison", "") and en_place() and not r.ecritures())
tf.MARGE = 0
vraie = tf.commande_mkvmerge


def sans_ancienne_piste(*a, **k):
    cmd = vraie(*a, **k)
    i = len(cmd) - 1 - cmd[::-1].index("--audio-tracks")
    return cmd[:i] + ["--no-audio"] + cmd[i + 2:]


tf.commande_mkvmerge = sans_ancienne_piste
r = radarr(ecriture=True)
code, j = lancer(["--appliquer", "--radarr-id", "7"], r)
verifier("piste perdue (fusion qui oublie la VF 5.1) : contrôle du résultat -> refus, code 3, l'ancienne copie n'a pas bougé, travail nettoyé",
         code == 3 and "piste perdue" in j.get("raison", "") and en_place() and not r.ecritures()
         and not os.path.isdir(TMP + "/trident/.corbeille-doublons"))
tf.commande_mkvmerge = vraie
for nom, k, mot in (("film hors du Trident", {"chemin": "/data/library/movies/Film Essai"}, "pas rangé sur le Trident"),
                    ("autre blocage dans la file", {"messages": ("Unable to parse file", "Not an upgrade for existing movie file")}, "autre motif"),
                    ("autre refus sur le fichier", {"rejets": ("Unable to parse file", "Not a Custom Format upgrade")}, "autre motif de refus"),
                    ("file vide", {"file_": []}, "aucun élément dans la file")):
    r = radarr(ecriture=True, **k)
    code, j = lancer(["--appliquer", "--radarr-id", "7"], r)
    verifier("Radarr, %s : refus, code 3, rien de touché" % nom, code == 3 and mot in j.get("raison", "") and en_place() and not r.ecritures())

# ------------------------------------------------------------------------------------------------ reports (code 4)
with open(TMP + "/KODI-VERROU", "w") as f:
    f.write("essai 2026-12-28T23:00:00+0100 pid %d (autre travail)\n" % os.getpid())
r = radarr(ecriture=True)
code, j = lancer(["--appliquer", "--radarr-id", "7"], r)
verifier("KODI-VERROU tenu par un processus vivant : report, code 4, rien de touché, le verrou de l'autre est intact",
         code == 4 and j.get("verdict") == "report" and "KODI-VERROU" in j["raison"] and en_place() and os.path.isfile(TMP + "/KODI-VERROU"))
os.remove(TMP + "/KODI-VERROU")
with open(TMP + "/rapatriement/.verrou", "a") as v:
    fcntl.flock(v, fcntl.LOCK_EX)
    code, j = lancer(["--appliquer", "--radarr-id", "7"], radarr(ecriture=True))
    verifier("rapatriement en cours (son verrou est tenu) : report, code 4, rien de touché", code == 4 and "rapatriement" in j["raison"] and en_place())
os.makedirs(TMP + "/etat", exist_ok=True)
with open(TMP + "/etat/.verrou", "a") as v:
    fcntl.flock(v, fcntl.LOCK_EX)
    code, j = lancer(["--appliquer", "--radarr-id", "7"], radarr(ecriture=True))
    verifier("une autre fusion en cours : report, code 4", code == 4 and "autre fusion" in j["raison"] and en_place())
code, j = lancer(["--appliquer", "--radarr-id", "7"], radarr(ecriture=False))
verifier("client Radarr en lecture seule : la bascule est faite, l'échec de Radarr est DIT (code 1, « à faire »)",
         code == 1 and j.get("verdict") == "fait" and j["reste"] and "Actualiser" in j["reste"][0])

# ------------------------------------------------------------------------------------------------ --appliquer : la fusion complète
scene()
r = radarr(ecriture=True)
code, j = lancer(["--appliquer", "--download-id", "ABCD1234EF"], r)
final = "%s/%s/%s" % (FILMS, DOSSIER, FINAL)
lot = j.get("lot") or "?"
garde = "%s/trident/.corbeille-doublons/a-garder/%s/Films/%s" % (TMP, lot, DOSSIER)
verifier("fusion : faite, code 0, lot nommé d'après le film et le jour", code == 0 and j.get("verdict") == "fait" and lot.startswith("film-essai-2020-fusion-20")
         and j["retour"].endswith("--retour " + lot))
ff = tf.sonder(final) if os.path.isfile(final) else {"pistes": [], "duree": 0}
sig = [(p["t"], p["codec"], p["langue"], p["canaux"], p["defaut"]) for p in ff["pistes"]]
verifier("fichier final : image du nouveau, japonais (défaut), VF AC3 5.1 de l'ancienne copie, VF AAC du nouveau, ST FR (défaut) ; aucune piste perdue",
         [x[:2] for x in sig[:1]] == [("v", "mpeg4")] and sig[1:] == [("a", "aac", "jpn", 2, True), ("a", "ac3", "fre", 6, False),
                                                                      ("a", "aac", "fre", 2, False), ("s", "subrip", "fre", 0, True)])
verifier("fichier final : image 640x360 (celle du nouveau fichier), 60 s, piste reprise nommée",
         ff["pistes"] and (ff["pistes"][0]["l"], ff["pistes"][0]["h"]) == (640, 360) and abs(ff["duree"] - 60) < 1
         and ff["pistes"][2]["titre"] == "Français 5.1 (VFi, Bluray-720p)")
m = tf.mesurer(ff, 1, ff, 2) if ff["pistes"] else []
verifier("fichier final : recalage mesuré ~ 0 ms entre la VF reprise et la VF du nouveau fichier (%s)" % ", ".join("%+.1f" % x[1] for x in m),
         m and all(abs(x[1]) <= 2 and x[2] >= 0.85 for x in m) and j.get("recalage_ms") is not None and abs(j["recalage_ms"]) <= 2)
verifier("fichier final : droits 664", os.path.isfile(final) and os.stat(final).st_mode & 0o777 == 0o664)
verifier("ancienne copie : gardée dans a-garder/<lot>/Films/<film>/ (même taille), avec LISEZMOI.txt, retour.json et une copie des voisins",
         sorted(os.listdir(garde)) == sorted([ANCIEN + ".mkv", ANCIEN + ".nfo", ANCIEN + ".fr.srt", "LISEZMOI.txt", "retour.json"])
         and os.path.getsize(garde + "/" + ANCIEN + ".mkv") == os.path.getsize(SRC + "/ancien.mkv")
         and "--retour " + lot in open(garde + "/LISEZMOI.txt", encoding="utf-8").read())
souche = FINAL[:-4]
verifier("dossier du film : fichier fusionné, .nfo et .fr.srt renommés, l'affiche intacte, plus d'ancienne copie",
         sorted(os.listdir(FILMS + "/" + DOSSIER)) == sorted([FINAL, souche + ".nfo", souche + ".fr.srt", "poster.jpg"]))
verifier("dossier de travail vidé et retiré (la copie locale du fichier arrivé n'est pas gardée)", not os.path.exists(TMP + "/trident/.fusion-travail"))
ecrits = r.ecritures()
verifier("Radarr : RescanMovie du film, puis l'élément quitte la file (removeFromClient, sans liste noire, sans relance) ; rien d'autre",
         [(x[0], x[1]) for x in ecrits] == [("POST", "/command"), ("DELETE", "/queue/555?removeFromClient=true&blocklist=false&skipRedownload=true")]
         and ecrits[0][2] == {"name": "RescanMovie", "movieId": 7})
verifier("Radarr : aucune recherche, aucune prise de version", not any("search" in json.dumps(x).lower() or "/release" in x[1] for x in r.journal))
jl = open(TMP + "/etat/journal.log", encoding="utf-8").read()
verifier("journal : la commande mkvmerge (--sync), le contrôle après fusion, la commande de retour", "--sync" in jl and "contrôle après fusion" in jl
         and "--retour " + lot in jl)
code2, j2 = lancer(["--appliquer", "--download-id", "ABCD1234EF"], radarr(ecriture=True, file_=[]))
verifier("relance après coup : la file est vide -> refus, rien n'est refait", code2 == 3 and os.path.isfile(final))

# ------------------------------------------------------------------------------------------------ --retour
r = radarr(ecriture=True)
s = io.StringIO()
with contextlib.redirect_stdout(s):
    code = tf.principal(["--retour", lot], arr=r)
verifier("retour : code 0, l'ancienne copie et ses voisins sont revenus sous leur nom, le fichier fusionné est rangé dans le lot (pas supprimé)",
         code == 0 and sorted(os.listdir(FILMS + "/" + DOSSIER)) == sorted([ANCIEN + ".mkv", ANCIEN + ".nfo", ANCIEN + ".fr.srt", "poster.jpg"])
         and os.path.isfile(garde + "/fusion-retiree/" + FINAL)
         and os.path.getsize("%s/%s/%s.mkv" % (FILMS, DOSSIER, ANCIEN)) == os.path.getsize(SRC + "/ancien.mkv"))
verifier("retour : Radarr relit le film, rien d'autre", [(x[0], x[1], x[2]) for x in r.ecritures()] == [("POST", "/command", {"name": "RescanMovie", "movieId": 7})])
with contextlib.redirect_stdout(io.StringIO()):
    codes = [tf.principal(["--retour", lot], arr=radarr(True)), tf.principal(["--retour", "lot-inconnu"], arr=radarr(True)),
             tf.principal(["--retour", "../x"], arr=radarr(True))]
verifier("retour : déjà fait, lot inconnu ou nom invalide -> refus (code 3)", codes == [3, 3, 3])
code, j = lancer(["--retour", lot], radarr(True))      # trident-fusion-demandes-20261229 : le verdict du retour est aussi rendu en JSON
verifier("retour --json : refus motivé rendu en JSON (verdict, raison « déjà fait », lot)",
         code == 3 and j.get("verdict") == "refus" and "retour déjà fait" in j.get("raison", "") and j.get("lot") == lot)

# ------------------------------------------------------------------------------------------------ séries (trident-fusion-series-20261229)
R = tf.rapprocher
att = {101: {"seasonNumber": 1, "episodeNumber": 1}, 102: {"seasonNumber": 1, "episodeNumber": 2}}
pe, perdus = R([{"path": "/d/a.mkv", "episodes": [{"id": 102}]}, {"path": "/d/Serie.S01E01.1920x1080.x264.mkv"}, {"path": "/d/c.mkv"}], att)
verifier("rapprochement : épisode donné par Sonarr, sinon SxxEyy du nom (ni « 1920x1080 » ni « x264 ») ; fichier sans épisode établi : écarté",
         [x["path"] for x in pe[102]] == ["/d/a.mkv"] and [x["path"] for x in pe[101]] == ["/d/Serie.S01E01.1920x1080.x264.mkv"]
         and [x["path"] for x in perdus] == ["/d/c.mkv"])
pe, perdus = R([{"path": "/d/Serie 1x02.mkv"}, {"path": "/d/Serie S01E01-E02.mkv"}, {"path": "/d/Serie S01E01E02.mkv"}, {"path": "/d/Serie S02E01.mkv"},
                {"path": "/d/z.mkv", "episodes": [{"id": 101}, {"id": 999}]}, {"path": "/d/y.mkv", "episodes": [{"id": 101}, {"id": 102}]},
                {"path": "/d/Serie S01E01 - 001 - Titre.mkv"}], att)
verifier("rapprochement : NxNN lu ; autre saison, hors du téléchargement, nom de deux épisodes : écartés ; deux épisodes d'après Sonarr : rendu pour chacun",
         sorted(os.path.basename(x["path"]) for x in pe[102]) == ["Serie 1x02.mkv", "y.mkv"]
         and sorted((os.path.basename(x["path"]), len(x["_episodes"])) for x in pe[101]) == [("Serie S01E01 - 001 - Titre.mkv", 1), ("y.mkv", 2)]
         and sorted(os.path.basename(x["path"]) for x in perdus) == ["Serie S01E01-E02.mkv", "Serie S01E01E02.mkv", "Serie S02E01.mkv", "z.mkv"])
pe, perdus = R([{"path": "/d/Serie - Episode.mkv"}], {101: att[101]})
verifier("rapprochement : un seul épisode attendu, un seul fichier -> rattaché ; deux fichiers illisibles pour deux épisodes -> aucun",
         [x["path"] for x in pe[101]] == ["/d/Serie - Episode.mkv"] and R([{"path": "/d/1.mkv"}, {"path": "/d/2.mkv"}], att)[0] == {101: [], 102: []}
         and R([{"path": "/d/Serie S01E01E02.mkv"}], {101: att[101]})[0] == {101: []} and R([{"path": "/d/Serie S03E07.mkv"}], {101: att[101]})[0] == {101: []})
with contextlib.redirect_stderr(io.StringIO()):
    usages = [tf.principal(x) for x in (["--sonarr-episode-id", "101", "--radarr-id", "7"], ["--sonarr-episode-id", "abc"], ["--sonarr-episode-id", "0"],
                                    ["--retour", "lot", "--sonarr-episode-id", "101"])]
verifier("usage : épisode avec un film, identifiant d'épisode mal formé -> code 2", usages == [2] * 4)

SERIES = TMP + "/trident/Séries"
SERIE, SAISON = "Série Essai", "Season 01"
EP1 = "Série Essai (2020) - S01E01 - Un [Bluray-720p][AC3 5.1][x264]-Equipe"
EP2 = "Série Essai (2020) - S01E02 - Deux [Bluray-720p][AC3 5.1][x264]-Equipe"
FINAL1 = "Série Essai (2020) - S01E01 - Un [WEBDL-1080p][AAC 2.0][x264].mkv"
FINAL2 = "Série Essai (2020) - S01E02 - Deux [WEBDL-1080p][AAC 2.0][x264].mkv"
ARR1, ARR2 = TMP + "/arrive/Pack/Serie Essai - Premier.mkv", TMP + "/arrive/Pack/Serie Essai 1x02.mkv"
DS = "%s/%s/%s" % (SERIES, SERIE, SAISON)
VERSION_S = "Serie.Essai.S01.MULTI.VFF.1080p.WEB.AAC.2.0.x264-Equipe"


def scene_serie(ep2="ancien-autre.mkv"):
    for d in (TMP + "/trident", TMP + "/arrive", TMP + "/etat", TMP + "/rapatriement"):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(DS)
    os.makedirs(TMP + "/arrive/Pack")
    os.makedirs(TMP + "/rapatriement")
    shutil.copy(SRC + "/ancien.mkv", "%s/%s.mkv" % (DS, EP1))
    shutil.copy(SRC + "/" + ep2, "%s/%s.mkv" % (DS, EP2))
    shutil.copy(SRC + "/nouveau.mkv", ARR1)
    shutil.copy(SRC + "/nouveau.mkv", ARR2)
    for souche in (EP1, EP2):
        with open("%s/%s.fr.srt" % (DS, souche), "w", encoding="utf-8") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nVoisin de %s.\n" % souche)
    open("%s/%s/poster.jpg" % (SERIES, SERIE), "w").close()


IDS_FICHIERS = {}


def fichiers_serie(_=None):
    """episodefile du faux Sonarr : ce qui est VRAIMENT dans le dossier de la saison (un identifiant par nom de fichier)."""
    return [{"id": IDS_FICHIERS.setdefault(n, 200 + len(IDS_FICHIERS)), "seriesId": 9, "path": "/data/trident/series/%s/%s/%s" % (SERIE, SAISON, n),
             "relativePath": SAISON + "/" + n, "quality": {"quality": {"name": "Bluray-720p"}}} for n in sorted(os.listdir(DS)) if n.endswith(".mkv")]


def episodes_serie(_=None):
    fs = fichiers_serie()
    return [{"id": 100 + n, "seriesId": 9, "seasonNumber": 1, "episodeNumber": n, "title": ("Un", "Deux")[n - 1],
             "episodeFileId": next((f["id"] for f in fs if "S01E0%d" % n in f["path"]), 0)} for n in (1, 2)]


def sonarr(ecriture=False, messages=("Unable to parse file",), chemin=None, file_=None, rejets2=("Unable to parse file",)):
    q = []
    for n in (1, 2):
        e = element("sonarr", 9, SERIE, "Pack", "feed5678ab", "2026-12-29T00:10:00Z", messages=messages, saison=1, episode=n,
                    chemin=chemin or "/data/trident/series/" + SERIE)
        e.update({"id": 800 + n, "episodeId": 100 + n})
        q.append(e)
    return FauxArr("sonarr", {
        "/queue": q if file_ is None else file_, "/command/4242": {"status": "completed"},
        "/series/9": {"id": 9, "title": SERIE, "path": chemin or "/data/trident/series/" + SERIE, "seriesType": "anime", "genres": ["Animation"],
                      "originalLanguage": {"id": 8, "name": "Japanese"}},
        "/episode": episodes_serie, "/episodefile": fichiers_serie,
        "/history/series": [{"eventType": "grabbed", "downloadId": "FEED5678AB", "seriesId": 9, "episodeId": 100 + n, "sourceTitle": VERSION_S,
                             "quality": QUALITE, "date": "2026-12-29T00:10:00Z",
                             "data": {"downloadUrl": "http://prowlarr:9696/2/download?apikey=SECRETSECRET"}} for n in (1, 2)],
        "/manualimport": [{"path": ARR1, "episodes": [{"id": 101}], "rejections": [{"reason": "Unable to parse file"}]},
                          {"path": ARR2, "rejections": [{"reason": r} for r in rejets2]}, {"path": TMP + "/arrive/Pack/notes.nfo", "rejections": []}]},
        ecriture=ecriture)


def lancer_s(args, s, r=None):
    """Radarr : un faux à la file vide (jamais le vrai) ; --download-id y est cherché d'abord, puis dans Sonarr."""
    r = r or FauxArr("radarr", {"/queue": []}, ecriture=s.ecriture)
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        code = tf.principal(list(args) + ["--json"], arr=r, sonarr=s)
    try:
        return code, json.loads(sortie.getvalue().strip().splitlines()[-1]), r
    except (ValueError, IndexError):
        return code, {}, r


def saison_en_place():
    return sorted(n for n in os.listdir(DS)) == sorted([EP1 + ".mkv", EP1 + ".fr.srt", EP2 + ".mkv", EP2 + ".fr.srt"]) \
        and not os.path.isdir(TMP + "/trident/.fusion-travail") and os.path.isfile(ARR1) and os.path.isfile(ARR2)


# --simuler : un verdict par épisode, rien d'écrit
scene_serie()
avant, s = inventaire(), sonarr()
code, j, r = lancer_s(["--simuler", "--download-id", "feed5678AB"], s)
E = {e["episode_id"]: e for e in j.get("episodes") or []}
verifier("série, simulation d'une saison de 2 épisodes : code 0, verdict d'ensemble « possible », 1 possible et 1 refusé, cherché dans Radarr puis Sonarr",
         code == 0 and j.get("verdict") == "possible" and j.get("app") == "sonarr" and (j["possibles"], j["refuses"]) == (1, 1) and sorted(E) == [101, 102]
         and [x[1].split("?")[0] for x in r.journal] == ["/queue"])
verifier("série, épisode 1 (rattaché par Sonarr) : possible, -120 ms à 2 ms près, nom final au format de Sonarr, japonais par défaut (série « anime »)",
         E[101]["verdict"] == "possible" and abs(E[101]["decalage_ms"] + 120) <= 2 and E[101]["fichier_final"] == FINAL1
         and E[101]["nom"] == "Série Essai S01E01" and "japonais" in E[101]["plan"][1] and "[par défaut]" in E[101]["plan"][1]
         and E[101]["nouveau"] == ARR1 and E[101]["ancien"].endswith(EP1 + ".mkv"))
verifier("série, épisode 2 (rattaché par « 1x02 » dans le nom, autre doublage) : refus motivé « corrélation faible », pour lui seul",
         E[102]["verdict"] == "refus" and "corrélation faible" in E[102]["raison"] and E[102]["nouveau"] == ARR2 and E[102]["nom"] == "Série Essai S01E02")
verifier("série, simulation : la commande du téléchargement et celle de chaque épisode",
         j["commande"] == "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --appliquer --download-id FEED5678AB"
         and E[101]["commande"] == j["commande"] + " --sonarr-episode-id 101")
verifier("série, simulation : RIEN n'est écrit ; GET seulement vers Sonarr ; ni recherche ni commande ; aucun secret de l'historique",
         inventaire() == avant and not os.path.exists(TMP + "/etat") and saison_en_place() and not s.ecritures() and "SECRETSECRET" not in json.dumps(j)
         and {x[1].split("?")[0] for x in s.journal} == {"/queue", "/series/9", "/episode", "/episodefile", "/history/series", "/manualimport"})
code, j, _ = lancer_s(["--sonarr-episode-id", "102"], sonarr())
verifier("série, --sonarr-episode-id d'un épisode refusé : code 3, un seul épisode examiné, raison reprise dans le verdict d'ensemble",
         code == 3 and j.get("verdict") == "refus" and [e["episode_id"] for e in j["episodes"]] == [102] and "corrélation faible" in j["raison"]
         and j["commande"].endswith("--download-id FEED5678AB --sonarr-episode-id 102"))
code, j, _ = lancer_s(["--download-id", "FEED5678AB", "--sonarr-episode-id", "101"], sonarr())
verifier("série, --download-id + --sonarr-episode-id : ce seul épisode, possible", code == 0 and [e["verdict"] for e in j["episodes"]] == ["possible"])
for nom, k, args, mot in (("série hors du Trident", {"chemin": "/data/library/tv/Série Essai"}, ["--download-id", "FEED5678AB"], "pas rangée sur le Trident"),
                          ("autre blocage dans la file", {"messages": ("Unable to parse file", "Not an upgrade for existing episode file(s)")},
                           ["--download-id", "FEED5678AB"], "autre motif"),
                          ("file vide", {"file_": []}, ["--sonarr-episode-id", "101"], "aucun élément dans la file de Sonarr"),
                          ("épisode absent du téléchargement", {}, ["--download-id", "FEED5678AB", "--sonarr-episode-id", "555"], "n'est pas dans le téléchargement")):
    s = sonarr(ecriture=True, **k)
    code, j, _ = lancer_s(["--appliquer"] + args, s)
    verifier("Sonarr, %s : refus d'ensemble, code 3, rien de touché" % nom, code == 3 and mot in j.get("raison", "") and saison_en_place() and not s.ecritures())
s = sonarr(ecriture=True, rejets2=("Unable to parse file", "Not an upgrade for existing episode file(s)"))
code, j, _ = lancer_s(["--simuler", "--sonarr-episode-id", "102"], s)
verifier("Sonarr, autre refus sur le fichier d'un épisode : refus de cet épisode, non contourné", code == 3 and "autre motif de refus de Sonarr" in j["raison"])

# --appliquer : l'épisode possible est fusionné, l'épisode refusé reste, l'élément reste dans la file
s = sonarr(ecriture=True)
code, j, r = lancer_s(["--appliquer", "--download-id", "FEED5678AB"], s)
E = {e["episode_id"]: e for e in j.get("episodes") or []}
lot1 = j.get("lot") or "?"
base1 = "%s/trident/.corbeille-doublons/a-garder/%s/Séries/%s" % (TMP, lot1, SERIE)
verifier("série, --appliquer : code 0, épisode 1 fait, épisode 2 refusé (corrélation faible), un lot nommé d'après la série et le jour",
         code == 0 and j.get("verdict") == "fait" and E[101]["verdict"] == "fait" and E[102]["verdict"] == "refus" and "corrélation faible" in E[102]["raison"]
         and lot1.startswith("serie-essai-serie-fusion-20") and j["retour"].endswith("--retour " + lot1) and j["reste"] == [])
ff = tf.sonder(DS + "/" + FINAL1) if os.path.isfile(DS + "/" + FINAL1) else {"pistes": []}
verifier("série, épisode 1 : japonais (défaut), VF AC3 5.1 de l'ancienne copie, VF AAC, ST FR (défaut) ; recalage ~ 0 ms ; droits 664",
         [(p["t"], p["codec"], p["langue"], p["canaux"], p["defaut"]) for p in ff["pistes"]][1:] == [
             ("a", "aac", "jpn", 2, True), ("a", "ac3", "fre", 6, False), ("a", "aac", "fre", 2, False), ("s", "subrip", "fre", 0, True)]
         and E[101].get("recalage_ms") is not None and abs(E[101]["recalage_ms"]) <= 2 and os.stat(DS + "/" + FINAL1).st_mode & 0o777 == 0o664)
verifier("série, dossier de la saison : épisode 1 fusionné et son voisin renommé ; épisode 2 et SON voisin intacts",
         sorted(os.listdir(DS)) == sorted([FINAL1, FINAL1[:-4] + ".fr.srt", EP2 + ".mkv", EP2 + ".fr.srt"])
         and os.path.getsize("%s/%s.mkv" % (DS, EP2)) == os.path.getsize(SRC + "/ancien-autre.mkv")
         and "Voisin de " + EP2 in open("%s/%s.fr.srt" % (DS, EP2), encoding="utf-8").read())
mf = json.load(open(base1 + "/retour.json", encoding="utf-8")) if os.path.isfile(base1 + "/retour.json") else {}
verifier("série, lot : a-garder/<lot>/Séries/<série>/ avec retour.json (1 épisode, « fait »), LISEZMOI.txt, et <saison>/ancienne copie + voisin",
         sorted(os.listdir(base1)) == ["LISEZMOI.txt", SAISON, "retour.json"] and sorted(os.listdir(base1 + "/" + SAISON)) == [EP1 + ".fr.srt", EP1 + ".mkv"]
         and os.path.getsize("%s/%s/%s.mkv" % (base1, SAISON, EP1)) == os.path.getsize(SRC + "/ancien.mkv")
         and [(e["episode_id"], e["etat"], e["final"]) for e in mf.get("episodes", [])] == [(101, "fait", FINAL1)] and mf.get("sonarr_id") == 9
         and "--retour " + lot1 in open(base1 + "/LISEZMOI.txt", encoding="utf-8").read())
ecrits = s.ecritures()
verifier("Sonarr : RescanSeries de la série et RIEN d'autre : l'élément RESTE dans la file (un épisode non traité), aucun retrait, aucune liste noire",
         [(x[0], x[1], x[2]) for x in ecrits] == [("POST", "/command", {"name": "RescanSeries", "seriesId": 9})] and j["retire_de_la_file"] is False
         and not r.ecritures() and os.path.isfile(ARR1) and os.path.isfile(ARR2))
verifier("Sonarr : aucune recherche, aucune prise de version", not any("search" in json.dumps(x).lower() or "/release" in x[1] for x in s.journal))
verifier("série : dossier de travail vidé et retiré", not os.path.exists(TMP + "/trident/.fusion-travail"))

# relance : l'épisode fait n'est pas refait, l'épisode refusé l'est toujours, toujours aucun retrait
s = sonarr(ecriture=True)
code, j, _ = lancer_s(["--appliquer", "--download-id", "FEED5678AB"], s)
verifier("série, relance : épisode 1 « déjà fait » (lot dit), épisode 2 toujours refusé ; code 3 ; aucune écriture dans Sonarr ; pas de nouveau lot",
         code == 3 and [(e["verdict"]) for e in j["episodes"]] == ["deja", "refus"] and lot1 in j["episodes"][0]["raison"] and not s.ecritures()
         and os.listdir(TMP + "/trident/.corbeille-doublons/a-garder") == [lot1] and j["retire_de_la_file"] is False)

# l'épisode 2 devient fusionnable (bonne copie) : second lot, et l'élément quitte la file
shutil.copy(SRC + "/ancien.mkv", "%s/%s.mkv" % (DS, EP2))
s = sonarr(ecriture=True)
code, j, _ = lancer_s(["--appliquer", "--sonarr-episode-id", "102"], s)
lot2 = j.get("lot") or "?"
ecrits = s.ecritures()
verifier("série, dernier épisode traité (--sonarr-episode-id) : fait, second lot ; RescanSeries PUIS retrait des deux lignes de la file, sans liste noire",
         code == 0 and [e["verdict"] for e in j["episodes"]] == ["fait"] and lot2 not in ("?", lot1) and j["retire_de_la_file"] is True
         and [(x[0], x[1]) for x in ecrits] == [("POST", "/command"), ("DELETE", "/queue/801?removeFromClient=true&blocklist=false&skipRedownload=true"),
                                                ("DELETE", "/queue/802?removeFromClient=true&blocklist=false&skipRedownload=true")]
         and ecrits[0][2] == {"name": "RescanSeries", "seriesId": 9}
         and sorted(os.listdir(DS)) == sorted([FINAL1, FINAL1[:-4] + ".fr.srt", FINAL2, FINAL2[:-4] + ".fr.srt"]))
jl = open(TMP + "/etat/journal.log", encoding="utf-8").read()
verifier("série, journal : les refus, les fusions, « RESTE dans la file », puis « retiré de la file », les commandes de retour",
         "RESTE dans la file" in jl and "retiré de la file" in jl and "--retour " + lot1 in jl and "--retour " + lot2 in jl and "REFUS" in jl)

# --retour par lot
s = sonarr(ecriture=True)
with contextlib.redirect_stdout(io.StringIO()):
    code = tf.principal(["--retour", lot1], arr=radarr(True), sonarr=s)
verifier("série, retour du premier lot : l'épisode 1 et son voisin reviennent sous leur nom, la fusion est rangée dans le lot ; l'épisode 2 fusionné ne bouge pas",
         code == 0 and sorted(os.listdir(DS)) == sorted([EP1 + ".mkv", EP1 + ".fr.srt", FINAL2, FINAL2[:-4] + ".fr.srt"])
         and os.path.isfile("%s/%s/fusion-retiree/%s" % (base1, SAISON, FINAL1))
         and os.path.getsize("%s/%s.mkv" % (DS, EP1)) == os.path.getsize(SRC + "/ancien.mkv"))
verifier("série, retour : Sonarr relit la série, rien d'autre", [(x[0], x[1], x[2]) for x in s.ecritures()] == [("POST", "/command", {"name": "RescanSeries", "seriesId": 9})])
sortie_retour = io.StringIO()
with contextlib.redirect_stdout(io.StringIO()):
    codes = [tf.principal(["--retour", lot1], arr=radarr(True), sonarr=sonarr(True))]
with contextlib.redirect_stdout(sortie_retour):
    codes.append(tf.principal(["--retour", lot2, "--json"], arr=radarr(True), sonarr=sonarr(True)))
jr = json.loads(sortie_retour.getvalue().strip().splitlines()[-1] or "{}")
verifier("retour --json : retour fait rendu en JSON (verdict « retour fait », lot), une seule ligne sur la sortie",
         jr.get("verdict") == "retour fait" and jr.get("lot") == lot2 and len(sortie_retour.getvalue().strip().splitlines()) == 1)
verifier("série, retour : déjà fait -> refus (code 3) ; retour du second lot -> code 0, la saison est revenue à son état d'origine",
         codes == [3, 0] and sorted(os.listdir(DS)) == sorted([EP1 + ".mkv", EP1 + ".fr.srt", EP2 + ".mkv", EP2 + ".fr.srt"]))
code, j, _ = lancer_s(["--simuler", "--download-id", "FEED5678AB"], sonarr())
verifier("série, après les retours : les épisodes ne sont plus « déjà faits », la simulation les examine de nouveau",
         code == 0 and [e["verdict"] for e in j["episodes"]] == ["possible", "possible"])

# ------------------------------------------------------------------------------------------------ numéros absolus (trident-fusion-absolus-20261229)
# Repli pour un nom sans SxxEyy ni NxNN : GET /parse du faux Sonarr, qui répond comme le vrai (parsedEpisodeInfo toujours, series et
# episodes seulement quand la série est reconnue).
vus = []


def stub(reponses):
    def f(nom):
        vus.append(nom)
        return reponses.get(nom)
    return f


pe, perdus = R([{"path": "/d/Serie - 001.mkv"}, {"path": "/d/Serie - 002.mkv"}, {"path": "/d/Serie S01E01.mkv"}, {"path": "/d/b.mkv", "episodes": [{"id": 102}]}],
               att, stub({"Serie - 001.mkv": ("episode", [101], "S01E01"), "Serie - 002.mkv": ("episode", [102], "S01E02")}))
verifier("absolus, rapprochement : numéro absolu reconnu par Sonarr -> rattaché ; Sonarr n'est interrogé ni pour un SxxEyy ni pour un fichier qu'il a déjà rattaché",
         sorted(os.path.basename(x["path"]) for x in pe[101]) == ["Serie - 001.mkv", "Serie S01E01.mkv"]
         and sorted(os.path.basename(x["path"]) for x in pe[102]) == ["Serie - 002.mkv", "b.mkv"] and not perdus
         and vus == ["Serie - 001.mkv", "Serie - 002.mkv"])
un = {101: att[101]}
cas = [R([{"path": "/d/Autre - 001.mkv"}], un, stub({"Autre - 001.mkv": ("refus", "Sonarr reconnaît dans ce nom une autre série (Autre Essai)")})),
       R([{"path": "/d/Serie - 001-002.mkv"}], un, stub({"Serie - 001-002.mkv": ("refus", "Sonarr reconnaît 2 épisodes dans ce nom (S01E01, S01E02) : cas non traité")})),
       R([{"path": "/d/Serie - 007.mkv"}], un, stub({"Serie - 007.mkv": ("episode", [107], "S01E07")}))]
verifier("absolus, rapprochement : autre série, plusieurs épisodes, épisode hors du téléchargement -> écartés AVEC leur raison, même seul fichier pour un seul épisode",
         all(c[0] == {101: []} and len(c[1]) == 1 for c in cas) and "autre série (Autre Essai)" in cas[0][1][0]["_raison"]
         and "2 épisodes" in cas[1][1][0]["_raison"] and "S01E07, qui n'est pas attendu" in cas[2][1][0]["_raison"])
pe, perdus = R([{"path": "/d/Serie - 001.mkv"}], un, stub({}))
pe2, perdus2 = R([{"path": "/d/Serie - 001.mkv"}, {"path": "/d/Serie - 002.mkv"}], att, stub({}))
verifier("absolus, rapprochement : Sonarr ne dit rien -> règles d'avant (un fichier pour un épisode : rattaché ; deux fichiers à numéro seul : aucun, sans raison)",
         [x["path"] for x in pe[101]] == ["/d/Serie - 001.mkv"] and pe2 == {101: [], 102: []} and len(perdus2) == 2
         and not any("_raison" in v for v in perdus2))

ABS1, ABS2 = TMP + "/arrive/Pack/Serie Essai - 001 [1080p] & MULTi.mkv", TMP + "/arrive/Pack/Serie Essai - 002.mkv"
NOM1, NOM2 = os.path.basename(ABS1), os.path.basename(ABS2)
PEI = {"seasonNumber": 0, "episodeNumbers": [], "fullSeason": False, "isAbsoluteNumbering": True, "special": False}
S9, S5 = {"id": 9, "title": SERIE, "seriesType": "anime"}, {"id": 5, "title": "Autre Série Essai", "seriesType": "anime"}


def reponse_parse(nom, numeros, serie=None, episodes=()):
    """Forme de GET /api/v3/parse : « series » et « episodes » absents quand Sonarr ne reconnaît pas la série."""
    r = {"title": nom, "parsedEpisodeInfo": dict(PEI, releaseTitle=nom, absoluteEpisodeNumbers=list(numeros)), "customFormats": [], "customFormatScore": 0}
    if serie:
        r.update({"series": serie, "episodes": [{"id": serie["id"] * 10 + 10 + n, "seriesId": serie["id"], "seasonNumber": 1, "episodeNumber": n,
                                                 "absoluteEpisodeNumber": n} for n in episodes]})
    return r


def sonarr_parse(table, noms=(NOM1, NOM2), file_=None, panne=False):
    """Faux Sonarr dont les fichiers arrivés n'ont qu'un numéro absolu dans leur nom ; /parse répond d'après `table` {nom: réponse}."""
    s = sonarr(file_=file_)

    def parse(p):
        if panne:
            raise OSError("panne simulée de /parse")
        return table.get(p.get("title"), {"title": p.get("title"), "customFormatScore": 0})
    s.routes["/parse"] = parse
    s.routes["/manualimport"] = [{"path": TMP + "/arrive/Pack/" + n, "rejections": [{"reason": "Unable to parse file"}]} for n in noms]
    return s


def contexte_s(s):
    with contextlib.redirect_stdout(io.StringIO()):
        L = tf.contexte_serie(s, None, "FEED5678AB")
    return {e["episode_id"]: e for e in L["episodes"]}


scene_serie()
for f in (ARR1, ARR2):
    os.remove(f)
shutil.copy(SRC + "/nouveau.mkv", ABS1)
shutil.copy(SRC + "/nouveau.mkv", ABS2)
TABLE = {NOM1: reponse_parse(NOM1, [1], S9, [1]), NOM2: reponse_parse(NOM2, [2], S9, [2])}
s = sonarr_parse(TABLE)
with contextlib.redirect_stdout(io.StringIO()):
    lus = [tf.reconnu_par_sonarr(s, 9, NOM1), tf.reconnu_par_sonarr(s, 9, "Serie Inconnue - 105.mkv"),
           tf.reconnu_par_sonarr(sonarr_parse({NOM1: reponse_parse(NOM1, [105])}), 9, NOM1),
           tf.reconnu_par_sonarr(sonarr_parse({NOM1: reponse_parse(NOM1, [1], S9, [])}), 9, NOM1),
           tf.reconnu_par_sonarr(sonarr_parse({NOM1: reponse_parse(NOM1, [1], S5, [1])}), 9, NOM1),
           tf.reconnu_par_sonarr(sonarr_parse({NOM1: reponse_parse(NOM1, [1, 2], S9, [1, 2])}), 9, NOM1),
           tf.reconnu_par_sonarr(sonarr_parse({NOM1: ["réponse inattendue"]}), 9, NOM1), tf.reconnu_par_sonarr(sonarr_parse(TABLE, panne=True), 9, NOM1)]
verifier("absolus, /parse : un épisode de la série de la file -> retenu ; nom inconnu, NUMÉRO LU SANS SÉRIE RECONNUE, série sans épisode : rien (jamais le numéro seul)",
         lus[0] == ("episode", [101], "S01E01") and lus[1] is None and lus[2] is None and lus[3] is None)
verifier("absolus, /parse : autre série -> refus motivé (son titre) ; deux épisodes -> refus motivé ; réponse inattendue ou Sonarr muet -> rien, sans erreur",
         lus[4] == ("refus", "Sonarr reconnaît dans ce nom une autre série (Autre Série Essai)")
         and lus[5] == ("refus", "Sonarr reconnaît 2 épisodes dans ce nom (S01E01, S01E02) : cas non traité") and lus[6] is None and lus[7] is None)
verifier("absolus, /parse : une lecture (GET), le nom entier passé en « title » (espaces, crochets et « & » encodés)",
         [(m, c) for m, c, _ in s.journal] == [("GET", "/parse?title=Serie%20Essai%20-%20001%20%5B1080p%5D%20%26%20MULTi.mkv"),
                                                ("GET", "/parse?title=Serie%20Inconnue%20-%20105.mkv")])

avant, s = inventaire(), sonarr_parse(TABLE)
code, j, _ = lancer_s(["--simuler", "--download-id", "FEED5678AB"], s)
E = {e["episode_id"]: e for e in j.get("episodes") or []}
verifier("absolus, simulation d'une saison nommée « Série - 001 », « Série - 002 » : chaque fichier va à l'épisode reconnu par Sonarr (1 possible, 1 refusé pour sa corrélation)",
         code == 0 and E[101]["verdict"] == "possible" and E[101]["nouveau"] == ABS1 and abs(E[101]["decalage_ms"] + 120) <= 2
         and E[101]["fichier_final"] == FINAL1 and E[102]["verdict"] == "refus" and E[102]["nouveau"] == ABS2 and "corrélation faible" in E[102]["raison"])
verifier("absolus, simulation : RIEN n'est écrit ; GET seulement vers Sonarr, /parse compris, une fois par fichier ; ni recherche ni commande",
         inventaire() == avant and not os.path.exists(TMP + "/etat") and not s.ecritures() and all(m == "GET" for m, _, _ in s.journal)
         and {x[1].split("?")[0] for x in s.journal} == {"/queue", "/series/9", "/episode", "/episodefile", "/history/series", "/manualimport", "/parse"}
         and sum(1 for x in s.journal if x[1].startswith("/parse?")) == 2)

E = contexte_s(sonarr_parse({NOM1: reponse_parse(NOM1, [1], S5, [1]), NOM2: TABLE[NOM2]}))
verifier("absolus, série différente : le fichier est refusé avec sa raison (nom du fichier, série reconnue) ; l'autre épisode garde le sien",
         "aucun fichier arrivé n'est rattaché" in E[101].get("refus", "") and NOM1 + " : Sonarr reconnaît dans ce nom une autre série (Autre Série Essai)" in E[101]["refus"]
         and "nouveau" not in E[101] and E[102].get("nouveau") == ABS2 and not E[102].get("refus"))
E = contexte_s(sonarr_parse({NOM1: reponse_parse(NOM1, [1, 2], S9, [1, 2]), NOM2: TABLE[NOM2]}))
verifier("absolus, plusieurs épisodes dans un nom : refusé avec sa raison, rattaché à aucun des deux épisodes",
         NOM1 + " : Sonarr reconnaît 2 épisodes dans ce nom (S01E01, S01E02) : cas non traité" in E[101].get("refus", "")
         and "nouveau" not in E[101] and E[102].get("nouveau") == ABS2)
E = contexte_s(sonarr_parse({NOM1: reponse_parse(NOM1, [7], S9, [7]), NOM2: TABLE[NOM2]}))
verifier("absolus, épisode reconnu mais hors du téléchargement : refusé avec sa raison", "S01E07, qui n'est pas attendu dans ce téléchargement" in E[101].get("refus", ""))
E = contexte_s(sonarr_parse({NOM1: reponse_parse(NOM1, [1]), NOM2: reponse_parse(NOM2, [2])}))
verifier("absolus, numéros lus mais série NON reconnue : aucun rapprochement sur le numéro seul (deux fichiers, deux épisodes : aucun rattaché)",
         all("aucun fichier arrivé n'est rattaché à cet épisode (2 fichier(s) vidéo dans le téléchargement, 2 sans épisode établi)" == E[i].get("refus") for i in (101, 102)))
s = sonarr_parse(TABLE, panne=True)
E = contexte_s(s)
verifier("absolus, Sonarr ne répond pas à /parse : pas d'erreur, règles d'avant (deux fichiers à numéro seul : aucun rattaché, sans raison inventée)",
         all("2 sans épisode établi)" == E[i].get("refus", "")[-22:] for i in (101, 102)) and sum(1 for x in s.journal if x[1].startswith("/parse?")) == 2)
s = sonarr_parse(TABLE, noms=(NOM1,), file_=[r for r in sonarr().routes["/queue"] if r["episodeId"] == 101], panne=True)
E = contexte_s(s)
verifier("absolus, Sonarr ne répond pas, un seul fichier pour un seul épisode attendu : rattaché par la règle d'avant",
         sorted(E) == [101] and E[101].get("nouveau") == ABS1 and not E[101].get("refus"))
s = sonarr_parse({NOM1: reponse_parse(NOM1, [1], S5, [1])}, noms=(NOM1,), file_=[r for r in sonarr().routes["/queue"] if r["episodeId"] == 101])
E = contexte_s(s)
verifier("absolus, un seul fichier pour un seul épisode MAIS Sonarr y reconnaît une autre série : refusé, la règle d'avant ne passe pas outre",
         "autre série (Autre Série Essai)" in E[101].get("refus", "") and "nouveau" not in E[101])

shutil.rmtree(TMP, ignore_errors=True)
sys.exit(bilan())
