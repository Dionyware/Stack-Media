#!/usr/bin/env python3
"""Essai de scripts/copie-source.py (copie-source-box-20261229), HORS LIGNE : un faux Radarr, un faux Sonarr et un faux WebDAV sur la
boucle locale, de faux disques (Trident, pool, montage AllDebrid) dans un dossier temporaire, des UUID et des titres INVENTÉS. Rien n'est
lu ni écrit dans la vraie pile, ni la box, ni Kodi, ni les Arr réels ; le vrai registre (/var/lib/media-copie-box) n'est jamais touché.
Cas : origine Trident, pool et lien ; AllDebrid toujours refusé (D10) ; lien mort ; place insuffisante (marge D4) ; plage 02:30-04:45 ;
titre français (« : », « ? »), sans titre français, collision (Radarr, disque, casse), noms réservés, NFC ; .nfo au nom de la vidéo avec
l'identifiant TMDb ; manifeste juste ; épisode (D3) ; inventaire (version, relevé, statut, copies, source_racine, FAT32, périmètre, vu_le) ;
source-existe oui et non (non monté, lien, autre version, absente) ; registre (inscription, vérification, retrait_en_cours, confirmation
de la box, inventaire qui tranche, droits, illisible, nom jamais recalculé) ; inventaire de plus de 2 Mo ; « 20,00 Go » ; demandes de la
page (profil Enfants, « annuler » du même profil) ; aucune requête autre que GET ou HEAD.
Code 0 si tout passe, 1 sinon. Durée : quelques secondes."""
import hashlib, re, http.server, importlib.util, json, os, shutil, stat, subprocess, sys, tempfile, threading, time, unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(ICI), "copie-source.py")
TMP = tempfile.mkdtemp(prefix="copie-source-test-")
POOL, TRI, DEB = TMP + "/pool", TMP + "/trident", TMP + "/debrid"
TRI_F, TRI_S = TRI + "/Films", TRI + "/Séries"
DONNEES, SECRETS, RAPA = TMP + "/copie-box", TMP + "/secrets", TMP + "/rapatriement"
INV, SEUILS = TMP + "/inventaire.json", TMP + "/seuils.json"
ECHECS, N, METHODES = [], [0], []
UUID_A, UUID_B = "uuid:FAUX0000AAAA1111", "uuid:FAUX0000BBBB2222"


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def ecrire(p, contenu=b""):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(contenu)
    return p


# ------------------------------------------------------------------------------------------------ faux disques (titres inventés)
D1 = "The Invented Lighthouse (2001) {tmdb-900001}"     # Trident, titre français avec « : » et « ? », édition IMAX, annexes
V1 = ecrire("%s/%s/%s [Remux-2160p].mkv" % (TRI_F, D1, D1), os.urandom(300000) + b"fin")
for a, c in (("%s [Remux-2160p].nfo" % D1, b"<movie><tmdbid>900001</tmdbid></movie>"), ("movie.nfo", b"<movie><title>autre</title></movie>"),
             ("%s [Remux-2160p].fr.srt" % D1, b""), ("%s [Remux-2160p].en.srt" % D1, b"1\n00:00:01,000 --> 00:00:02,000\nHello\n"),
             ("poster.jpg", b"P" * 50), ("fanart.jpg", b"F" * 60), ("clearlogo.png", b"L" * 70), ("collection.xml", b"<x/>")):
    ecrire(os.path.join(TRI_F, D1, a), c)
os.symlink(ecrire(TMP + "/ailleurs/lien.srt", b"x"), os.path.join(TRI_F, D1, "lien.srt"))
V1_POOL = ecrire("%s/movies/%s/%s [WEBDL-1080p].mkv" % (POOL, D1, D1), b"autre version" * 100)   # autre copie connue sur le pool

D2 = "Clouds Saga (1999) {tmdb-900002}"                  # pool, SANS titre français, .nfo sans identifiant TMDb
V2 = ecrire("%s/movies/%s/%s.mp4" % (POOL, D2, D2), b"film du pool" * 2000)
ecrire("%s/movies/%s/%s.nfo" % (POOL, D2, D2), b"<movie><title>Clouds Saga</title></movie>")

D3 = "Le Lien Vivant (2010) {tmdb-900003}"               # lien AllDebrid vivant (montage)
ecrire(DEB + "/alldebrid/__all__/Vivant/Vivant.mkv", b"x" * 1000)
os.makedirs("%s/movies/%s" % (POOL, D3))
L3 = "%s/movies/%s/%s.mkv" % (POOL, D3, D3)
os.symlink("/mnt/debrid/alldebrid/__all__/Vivant/Vivant.mkv", L3)
D4 = "Le Lien Mort (2011) {tmdb-900004}"                 # lien AllDebrid mort (ni montage, ni WebDAV)
os.makedirs("%s/%s" % (TRI_F, D4))
L4 = "%s/%s/%s.mkv" % (TRI_F, D4, D4)
os.symlink("/mnt/debrid/alldebrid/__all__/Mort/Mort.mkv", L4)
D5 = "Le Lien du WebDAV (2012) {tmdb-900005}"            # lien vu par le WebDAV seulement
os.makedirs("%s/movies/%s" % (POOL, D5))
L5 = "%s/movies/%s/%s.mkv" % (POOL, D5, D5)
os.symlink("/mnt/debrid/alldebrid/__all__/WebDAV/WebDAV.mkv", L5)
D6, D7 = "Double One (2005) {tmdb-900006}", "Double Two (2005) {tmdb-900007}"   # deux films, même titre français, même année
V6 = ecrire("%s/movies/%s/%s.mkv" % (POOL, D6, D6), b"six" * 500)
V7 = ecrire("%s/movies/%s/%s.mkv" % (POOL, D7, D7), b"sept" * 500)
D8 = "Big File (2008) {tmdb-900008}"                     # plus de 4 Go (fichier creux)
V8 = "%s/movies/%s/%s.mkv" % (POOL, D8, D8)
ecrire(V8)
os.truncate(V8, 4294967296 + 10)
D9 = "Unique Title (2009) {tmdb-900009}"                 # film simple du pool (collisions sur le disque)
V9 = ecrire("%s/movies/%s/%s.mkv" % (POOL, D9, D9), b"neuf" * 500)

S1 = "La Série Inventée (2020) {tvdb-800001}"             # épisode du Trident
E1 = ecrire("%s/%s/Season 01/%s - S01E02 - Le Départ.mkv" % (TRI_S, S1, S1), b"episode" * 3000)
ecrire("%s/%s/Season 01/%s - S01E02 - Le Départ.nfo" % (TRI_S, S1, S1), b"<episodedetails/>")
ecrire("%s/%s/Season 01/%s - S01E03 - Autre.nfo" % (TRI_S, S1, S1), b"<episodedetails/>")

ecrire(SECRETS + "/apps.env", b"RADARR_API_KEY=cle-fausse-radarr\nSONARR_API_KEY=cle-fausse-sonarr\n")
os.makedirs(RAPA)
json.dump({"film:1": {"cle": "film:1", "cible_origine": "/mnt/debrid/alldebrid/__all__/Phare/Phare.mkv"}}, open(RAPA + "/registre.json", "w"))


def arr(h):
    return h.replace(TRI_F + "/", "/data/trident/films/").replace(TRI_S + "/", "/data/trident/series/").replace(POOL + "/", "/data/library/")


def film(i, dossier, chemin, taille, titre, edition=""):
    return {"id": i, "title": titre, "originalTitle": dossier.split(" (")[0], "year": int(dossier.split("(")[1][:4]), "tmdbId": 900000 + i,
            "imdbId": "tt000%d" % i, "path": "/data/" + ("trident/films/" if "/trident/" in chemin else "library/movies/") + dossier,
            "movieFile": {"id": 100 + i, "path": chemin, "size": taille, "edition": edition}}


FILMS = {1: film(1, D1, arr(V1), os.path.getsize(V1), "Le Phare : Une Histoire ?", "IMAX"),
         2: film(2, D2, arr(V2), os.path.getsize(V2), ""),
         3: film(3, D3, arr(L3), 1000, "Le Lien Vivant"), 4: film(4, D4, arr(L4), 1000, "Le Lien Mort"),
         5: film(5, D5, arr(L5), 2000, "Le Lien du WebDAV"),
         6: film(6, D6, arr(V6), os.path.getsize(V6), "Le Double"), 7: film(7, D7, arr(V7), os.path.getsize(V7), "LE DOUBLE"),
         8: film(8, D8, arr(V8), os.path.getsize(V8), "Le Gros Fichier"), 9: film(9, D9, arr(V9), os.path.getsize(V9), "Titre Unique")}
SERIES = {50: {"id": 50, "title": "La Série Inventée", "year": 2020, "tvdbId": 800001, "tmdbId": 700001, "path": "/data/trident/series/" + S1}}
EPISODES = {501: {"id": 501, "seriesId": 50, "seasonNumber": 1, "episodeNumber": 2, "episodeFileId": 5001}}
EPFILES = {5001: {"id": 5001, "path": arr(E1), "size": os.path.getsize(E1)}}


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def rep(self, code, corps):
        b = json.dumps(corps).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_HEAD(self):
        METHODES.append("HEAD")
        self.send_response(200 if self.path.startswith("/webdav/") and "WebDAV" in self.path else 404)
        if "WebDAV" in self.path:
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", "2000" if "WebDAV" in self.path else "0")
        self.end_headers()

    def do_GET(self):
        METHODES.append("GET")
        if self.headers.get("X-Api-Key") not in ("cle-fausse-radarr", "cle-fausse-sonarr"):
            return self.rep(401, {"erreur": "clé"})
        p = self.path
        try:
            if p == "/radarr/api/v3/movie":
                return self.rep(200, list(FILMS.values()))
            if p.startswith("/radarr/api/v3/movie?tmdbId="):
                t = int(p.split("=")[1])
                return self.rep(200, [m for m in FILMS.values() if m["tmdbId"] == t])
            if p.startswith("/radarr/api/v3/movie/"):
                i = int(p.rsplit("/", 1)[1])
                return self.rep(200, FILMS[i]) if i in FILMS else self.rep(404, {})
            if p.startswith("/sonarr/api/v3/episode/"):
                return self.rep(200, EPISODES[int(p.rsplit("/", 1)[1])])
            if p.startswith("/sonarr/api/v3/series/"):
                return self.rep(200, SERIES[int(p.rsplit("/", 1)[1])])
            if p == "/sonarr/api/v3/series":
                return self.rep(200, list(SERIES.values()))
            if p.startswith("/sonarr/api/v3/episodefile/"):
                return self.rep(200, EPFILES[int(p.rsplit("/", 1)[1])])
        except (KeyError, ValueError):
            pass
        self.rep(404, {})

    def autre(self):
        METHODES.append(self.command)
        self.rep(405, {})

    do_POST = do_PUT = do_DELETE = do_PATCH = autre


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = "http://127.0.0.1:%d" % srv.server_address[1]

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("RAPATRIER_", "COPIE_BOX_", "MEDIA_SEUILS"))}
ENV.update({"RAPATRIER_RADARR": B + "/radarr/api/v3", "RAPATRIER_SONARR": B + "/sonarr/api/v3", "RAPATRIER_WEBDAV": B + "/webdav/",
            "RAPATRIER_POOL": POOL, "RAPATRIER_TRIDENT_FILMS": TRI_F, "RAPATRIER_TRIDENT_SERIES": TRI_S, "RAPATRIER_DEBRID_HOTE": DEB,
            "RAPATRIER_SECRETS": SECRETS, "RAPATRIER_DONNEES": RAPA, "RAPATRIER_PILE": TMP + "/pile", "RAPATRIER_APP": TMP + "/app",
            "RAPATRIER_SYSTEMCTL": "0", "RAPATRIER_KODI_URLS": "http://127.0.0.1:9/jsonrpc",
            "COPIE_BOX_DONNEES": DONNEES, "COPIE_BOX_INVENTAIRE": INV, "COPIE_BOX_MAINTENANT": "12:00", "MEDIA_SEUILS_ESPACE": SEUILS,
            "COPIE_BOX_MONTES": "%s:%s" % (TRI, POOL), "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
    ENV.pop(k, None)
json.dump({"box": {"marge_go": 0.0001}}, open(SEUILS, "w"))         # 100 000 octets gardés libres : les petits fichiers d'essai s'y voient


def lancer(*args, **env):
    r = subprocess.run([sys.executable, "-I", SCRIPT] + list(args), capture_output=True, text=True, timeout=60, env=dict(ENV, **env))
    try:
        j = json.loads(r.stdout)
    except ValueError:
        j = None
    return r.returncode, j, r.stdout, r.stderr


def disque(i, libre, statut="connu", present=True, ecriture=True, copies=True, source_racine=False, systeme="exfat",
           fichiers=None, perimetre=None, complets=True, titres=None, nom=None):
    d = {"id": i, "nom": nom or ("BOX-0%s" % i[-1]), "montage": "/var/media/" + (nom or "BOX"), "present": present, "systeme": systeme,
         "ecriture": ecriture, "taille": 10 ** 12, "libre": libre, "statut": statut, "vu_le": int(time.time()) - 60,
         "fichiers": fichiers or [], "fichiers_complets": complets, "source_racine": source_racine,
         "perimetre": ["."] if perimetre is None else perimetre, "copies": copies}
    if copies is None:
        d.pop("copies")
    if titres is not None:
        d["titres"] = titres
    return d


def inventaire(disques=None, releve=None, version=1):
    json.dump({"version": version, "releve": releve if releve is not None else time.time() - 60, "box": "box-essai", "lecture_en_cours": False,
               "disques": disques if disques is not None else [disque(UUID_A, 5 * 10 ** 6), disque(UUID_B, 9 * 10 ** 6)]}, open(INV, "w"))


def f(chemin, taille=10):
    return {"chemin": chemin, "taille": taille, "modifie": int(time.time()) - 3600}


# ------------------------------------------------------------------------------------------------ module importé (fonctions pures, registre)
os.environ.update(ENV)
sys.dont_write_bytecode = True                   # aucun __pycache__ laissé dans scripts/
spec = importlib.util.spec_from_file_location("copie_source", SCRIPT)
CS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CS)

verifier("nom : « : » et « ? » remplacés", CS.composante("Le Phare : Une Histoire ?") == "Le Phare - Une Histoire -")
verifier("nom : noms réservés de Windows évités (avec ou sans extension)", CS.composante("CON") == "CON_" and CS.composante("nul.txt") == "nul_.txt"
         and CS.composante("Com7") == "Com7_" and CS.composante("LPT1.mkv") == "LPT1_.mkv" and CS.composante("Console") == "Console")
verifier("nom : point ou espace final retiré", CS.composante("Fin. . ") == "Fin" and CS.composante("Et après...") == "Et après")
nfd = unicodedata.normalize("NFD", "Été à Noël")
verifier("nom : accents en NFC", CS.composante(nfd) == unicodedata.normalize("NFC", "Été à Noël") and CS.composante(nfd) != nfd)
verifier("comparaison : sans casse ni forme Unicode", CS.cle_nom("Films/ÉTÉ") == CS.cle_nom(unicodedata.normalize("NFD", "films/été")))
verifier("nom : 255 octets au plus par composante", len(CS.composante("é" * 300).encode()) <= 255)
verifier("nom : l'édition reste dans le nom du fichier, {tmdb} dans le dossier",
         CS.nom_film("Titre", 2000, ".MKV", "Version longue", tmdb=12) == "Films/Titre (2000) {tmdb-12}/Titre (2000) {edition-Version longue}.mkv")
verifier("titre : sans title Radarr, titre du .nfo, sinon titre d'origine avec la raison",
         CS.titre_du_film({"title": "", "originalTitle": "Orig"}, "Du nfo")[:2] == ("Du nfo", "nfo")
         and CS.titre_du_film({"title": " ", "originalTitle": "Orig"})[1:] == ("origine", "pas de titre français connu : titre d'origine"))

# ------------------------------------------------------------------------------------------------ resoudre : origines
code, j, out, err = lancer("resoudre", "film:1")
verifier("resoudre Trident : origine trident, chemin réel, taille (code %d)" % code,
         code == 0 and j["origine"] == "trident" and j["chemin"] == V1 and j["taille"] == os.path.getsize(V1) and j["edition"] == "IMAX")
verifier("resoudre : titre français de Radarr, titre d'origine, tmdb, source du titre",
         j and j["titre_fr"] == "Le Phare : Une Histoire ?" and j["titre_origine"] == "The Invented Lighthouse" and j["tmdb"] == 900001
         and j["titre_source"] == "radarr")
code, j, out, err = lancer("resoudre", "film:2")
verifier("resoudre pool, sans titre français : titre du .nfo, raison dite", code == 0 and j["origine"] == "pool" and j["titre_fr"] == "Clouds Saga"
         and j["titre_source"] == "nfo" and j["titre_raison"])
code, j, out, err = lancer("resoudre", "film:3")
verifier("resoudre lien vivant (montage) : origine lien, état vivant", code == 0 and j["origine"] == "lien" and j["lien"]["etat"] == "vivant")
code, j, out, err = lancer("resoudre", "film:4")
verifier("resoudre lien mort : origine lien, état mort", code == 0 and j["origine"] == "lien" and j["lien"]["etat"] == "mort")
code, j, out, err = lancer("resoudre", "film:5")
verifier("resoudre lien vu par le WebDAV seul : vivant, taille du HEAD", code == 0 and j["lien"]["etat"] == "vivant" and j["taille"] == 2000)
code, j, out, err = lancer("resoudre", "episode:501")
verifier("resoudre épisode du Trident : origine trident, saison et épisode", code == 0 and j["origine"] == "trident" and j["saison"] == 1
         and j["episode"] == 2 and j["titre_fr"] == "La Série Inventée")
code, j, out, err = lancer("resoudre", "film:77")
verifier("resoudre titre absent de Radarr : refus (code %d)" % code, code == 1 and "n'existe plus" in j["refus"])
code, j, out, err = lancer("resoudre", "/srv/media/x.mkv")
verifier("resoudre : un chemin n'est jamais une clé", code == 1 and "clé attendue" in j["refus"])
verifier("aucune clé fausse dans la sortie", "cle-fausse" not in out + err)

# ------------------------------------------------------------------------------------------------ AllDebrid : toujours refusé (D10)
inventaire()
for c in ("film:3", "film:5"):
    for mode in ("--simuler", "--appliquer"):
        code, j, out, err = lancer("preparer", c, mode)
        verifier("AllDebrid %s %s : refus clair « garder d'abord sur la station »" % (c, mode),
                 code == 1 and "Garder sur la station" in j["refus"] and "pas sur tes disques" in j["refus"])
code, j, out, err = lancer("preparer", "film:4", "--simuler")
verifier("lien mort : refus, rien de lu", code == 1 and "Garder sur la station" in j["refus"])
verifier("AllDebrid : aucun dossier de transit, aucun manifeste", not os.path.exists(DONNEES))

# ------------------------------------------------------------------------------------------------ plage de nuit
for hm, attendu in (("02:30", 1), ("03:59", 1), ("04:44", 1), ("04:45", 0), ("02:29", 0)):
    code, j, out, err = lancer("preparer", "film:2", "--simuler", COPIE_BOX_MAINTENANT=hm)
    verifier("plage 02:30-04:45 : %s -> code %d" % (hm, code), code == attendu and (attendu == 0 or "plage de nuit" in j["refus"]))

# ------------------------------------------------------------------------------------------------ simulation : place, disque, débit, nom
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("simulation pool : disque auto = le plus de place (B), libre après juste", code == 0 and j["cible"]["disque"] == UUID_B
         and j["cible"]["libre_apres"] == 9 * 10 ** 6 - j["total_octets"] and j["simulation"] and j["source"]["sha256"] is None)
verifier("sans titre français : nom d'après le titre du .nfo, source et raison au manifeste",
         j and j["nom_propose"] == "Films/Clouds Saga (1999)/Clouds Saga (1999).mp4" and j["titre_source"] == "nfo" and j["titre_raison"])
nfo2 = [a for a in (j or {}).get("annexes", []) if a["role"] == "nfo"]
verifier(".nfo sans identifiant TMDb : écarté, remplacé par un .nfo d'une ligne (adresse TMDb), même nom de base que la vidéo",
         len(nfo2) == 1 and nfo2[0].get("genere") and nfo2[0]["contenu"] == "https://www.themoviedb.org/movie/900002\n"
         and nfo2[0]["nom_propose"] == "Films/Clouds Saga (1999)/Clouds Saga (1999).nfo" and nfo2[0]["sha256"] == hashlib.sha256(nfo2[0]["contenu"].encode()).hexdigest()
         and j["annexes_ecartees"] == ["%s.nfo" % D2])
verifier("simulation : débit non mesuré dit, durée estimée", j and j["estimation"]["debit_mesure"] is False and j["estimation"]["debit_envoi_mo_s"] == 20)
verifier("simulation : rien d'écrit", not os.path.exists(DONNEES))
code, j, out, err = lancer("preparer", "film:2", "--simuler", "--disque", UUID_A)
verifier("disque choisi (A) respecté", code == 0 and j["cible"]["disque"] == UUID_A and j["cible"]["choix"] == UUID_A)
taille2 = os.path.getsize(V2)
inventaire([disque(UUID_A, taille2 + 50000)])
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("place insuffisante (marge D4 non gardée) : refus même en simulation", code == 1 and "place insuffisante" in j["refus"])
json.dump({"box": {"marge_go": "x"}}, open(SEUILS, "w"))
inventaire([disque(UUID_A, taille2 + 10 ** 9)])
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("marge invalide : 20 Go par défaut (D4) -> refus sur un disque de 1 Go libre", code == 1 and "20,00 Go" in j["refus"])
verifier("textes en Go : virgule décimale française, jamais « 20.00 Go »", not re.search(r"\d\.\d+ Go", j["refus"])
         and re.search(r"\d,\d\d Go à copier, \d+,\d\d Go libres", j["refus"]))
json.dump({"box": {"marge_go": 0.0001}}, open(SEUILS, "w"))

# collision : deux films de Radarr au même titre français et même année (casse différente)
inventaire()
code, j, out, err = lancer("preparer", "film:6", "--simuler")
verifier("collision Radarr (« Le Double » / « LE DOUBLE », 2005) : {tmdb-N} ajouté au dossier", code == 0
         and j["nom_propose"] == "Films/Le Double (2005) {tmdb-900006}/Le Double (2005).mkv" and j["collision"]["tmdb_ajoute"])
code, j, out, err = lancer("preparer", "film:7", "--simuler")
verifier("collision Radarr : l'autre film a aussi son {tmdb-N}", code == 0 and j["nom_propose"] == "Films/LE DOUBLE (2005) {tmdb-900007}/LE DOUBLE (2005).mkv")
# collision sur le disque : dossier déjà pris par un titre inconnu (casse et forme Unicode différentes)
inventaire([disque(UUID_A, 10 ** 9, fichiers=[f("films/TITRE UNIQUE (2009)/vieux.mkv")], perimetre=["Films"])])
code, j, out, err = lancer("preparer", "film:9", "--simuler")
verifier("collision disque (dossier pris, autre casse) : {tmdb-N} ajouté", code == 0
         and j["nom_propose"] == "Films/Titre Unique (2009) {tmdb-900009}/Titre Unique (2009).mkv" and "inconnu" in j["collision"]["disque"])
inventaire([disque(UUID_A, 10 ** 9, fichiers=[f("Films/Titre Unique (2009)/a.mkv"), f("Films/Titre Unique (2009) {tmdb-900009}/b.mkv")])])
code, j, out, err = lancer("preparer", "film:9", "--simuler")
verifier("collision disque, même avec {tmdb-N} : refus, jamais d'écrasement", code == 1 and "jamais d'écrasement" in j["refus"])
inventaire([disque(UUID_A, 10 ** 9, titres=[{"titre_fr": "Titre Unique", "tmdb": 900009, "fichiers": ["Films/Titre Unique (2009)/Titre Unique (2009).mkv"]}])])
code, j, out, err = lancer("preparer", "film:9", "--simuler")
verifier("même tmdb déjà sur le disque (titres[]) : refus « déjà sur le disque »", code == 1 and "déjà sur le disque" in j["refus"])
inventaire([disque(UUID_A, 10 ** 9, fichiers=[f("Séries/Autre (2001)/a.mkv")], perimetre=["Séries"])])
code, j, out, err = lancer("preparer", "film:9", "--simuler")
verifier("hors du périmètre relevé : rien n'est déduit, contrôle laissé au receveur", code == 0
         and j["nom_propose"] == "Films/Titre Unique (2009)/Titre Unique (2009).mkv" and "receveur" in j["collision"]["disque"])
inventaire([disque(UUID_A, 10 ** 9, fichiers=[], perimetre=["Films"], complets=False)])
code, j, out, err = lancer("preparer", "film:9", "--simuler")
verifier("relevé incomplet : aucune absence déduite (collision inconnue)", code == 0 and "receveur" in j["collision"]["disque"])

# ------------------------------------------------------------------------------------------------ inventaire : règles
cas = [("version inconnue", dict(version=2), "version inconnue"),
       ("relevé de plus de 24 h", dict(releve=time.time() - 25 * 3600), "24 h"),
       ("disque « nouveau » (D7)", dict(disques=[disque(UUID_A, 10 ** 9, statut="nouveau")]), "oui"),
       ("disque connu sans autorisation (copies false)", dict(disques=[disque(UUID_A, 10 ** 9, copies=False)]), "copies non autorisées"),
       ("disque connu, « copies » absent (= false)", dict(disques=[disque(UUID_A, 10 ** 9, copies=None)]), "copies non autorisées"),
       ("disque à ranger (source_racine)", dict(disques=[disque(UUID_A, 10 ** 9, source_racine=True)]), "doit d'abord être rangé"),
       ("disque absent", dict(disques=[disque(UUID_A, 10 ** 9, present=False)]), "disque absent"),
       ("disque en lecture seule", dict(disques=[disque(UUID_A, 10 ** 9, ecriture=False)]), "lecture seule")]
for nom, kw, motif in cas:
    inventaire(**kw)
    code, j, out, err = lancer("preparer", "film:2", "--appliquer")
    verifier("inventaire, %s : refus à l'application (code %d)" % (nom, code), code == 1 and motif in j["refus"])
inventaire(disques=[disque(UUID_A, 10 ** 9, statut="question")])
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("simulation, disque en « question » : « non fait », sans disque", code == 0 and j["cible"]["disque"] is None and j["cible"]["controle"].startswith("non fait"))
d_texte = disque(UUID_A, 10 ** 9)
d_texte["vu_le"] = "2026-12-29"
inventaire([d_texte])
code, j, out, err = lancer("preparer", "film:2", "--appliquer")
verifier("vu_le en texte : inventaire refusé (secondes Unix attendues)", code == 1 and "vu_le" in j["refus"])
d_p = disque(UUID_A, 10 ** 9)
d_p.pop("perimetre")
inventaire([d_p])
code, j, out, err = lancer("preparer", "film:2", "--appliquer")
verifier("perimetre manquant : inventaire refusé", code == 1 and "incomplet" in j["refus"])
inventaire([disque(UUID_A, 10 ** 13, systeme="vfat")])
code, j, out, err = lancer("preparer", "film:8", "--simuler")
verifier("FAT32 et fichier de plus de 4 294 967 295 octets : refus", code == 1 and "FAT32" in j["refus"])
inventaire([disque(UUID_A, 10 ** 13, systeme="vfat"), disque(UUID_B, 10 ** 12, systeme="exfat")])
code, j, out, err = lancer("preparer", "film:8", "--simuler")
verifier("FAT32 écarté du choix automatique, exFAT retenu", code == 0 and j["cible"]["disque"] == UUID_B)
inventaire([disque(UUID_A, 10 ** 9, systeme="vfat")])
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("FAT32 et petits fichiers : permis", code == 0 and j["cible"]["disque"] == UUID_A)
os.remove(INV)
code, j, out, err = lancer("preparer", "film:2", "--appliquer")
verifier("inventaire absent : refus à l'application", code == 1 and "absent" in j["refus"])
ecrire(INV, b"{pas du json")
code, j, out, err = lancer("preparer", "film:2", "--appliquer")
verifier("inventaire illisible : refus", code == 1 and "illisible" in j["refus"])
# inventaire de plus de 2 Mo : refus du fichier entier, jamais « disque vide »
gros = {"version": 1, "releve": time.time() - 60, "box": "box-essai", "lecture_en_cours": False,
        "disques": [disque(UUID_A, 10 ** 9, fichiers=[f("Films/Remplissage (2000)/%06d.mkv" % i) for i in range(40000)])]}
ecrire(INV, json.dumps(gros).encode())
verifier("inventaire d'essai de plus de 2 Mo (%d octets)" % os.path.getsize(INV), os.path.getsize(INV) > 2000000)
code, j, out, err = lancer("preparer", "film:2", "--appliquer")
verifier("inventaire de plus de 2 Mo : refus du fichier entier, raison affichable", code == 1 and "plus de 2 Mo" in j["refus"]
         and "fichier entier refusé" in j["refus"])
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("inventaire de plus de 2 Mo en simulation : contrôle non fait, aucun disque choisi, jamais « disque vide »", code == 0
         and j["cible"]["disque"] is None and "2 Mo" in j["cible"]["controle"] and "aucun disque n'est tenu pour vide" in j["cible"]["controle"])
gros["disques"][0]["fichiers"] = gros["disques"][0]["fichiers"][:100]
ecrire(INV, json.dumps(gros).encode())
code, j, out, err = lancer("preparer", "film:2", "--simuler")
verifier("même inventaire sous 2 Mo : lu (disque choisi)", code == 0 and j["cible"]["disque"] == UUID_A)
verifier("refus : aucun manifeste écrit", not os.path.exists(DONNEES + "/manifestes"))

# ------------------------------------------------------------------------------------------------ manifeste juste (Trident, titre français, édition, annexes)
inventaire()
code, j, out, err = lancer("preparer", "film:1", "--appliquer")
verifier("preparer --appliquer Trident : fait (code %d %s)" % (code, err[-200:]), code == 0 and j and j["id"])
m = json.load(open(os.path.join(DONNEES, "manifestes", j["id"] + ".json"))) if code == 0 else {}
verifier("manifeste : même contenu que la sortie", m == j)
verifier("manifeste : fichier en 0600, dossier en 0700", code == 0 and stat.S_IMODE(os.stat(os.path.join(DONNEES, "manifestes", j["id"] + ".json")).st_mode) == 0o600
         and stat.S_IMODE(os.stat(DONNEES + "/manifestes").st_mode) == 0o700)
s = m.get("source") or {}
verifier("manifeste : sha256 complet et taille de la source", s.get("sha256") == hashlib.sha256(open(V1, "rb").read()).hexdigest()
         and s.get("taille") == os.path.getsize(V1) and s.get("empreinte") == "complete" and s.get("origine") == "trident" and s.get("chemin") == V1)
verifier("manifeste : titre_fr, titre_origine, titre_source, tmdb", m.get("titre_fr") == "Le Phare : Une Histoire ?"
         and m.get("titre_origine") == "The Invented Lighthouse" and m.get("titre_source") == "radarr" and m.get("tmdb") == 900001)
dos = "Films/Le Phare - Une Histoire - (2001)"
base = dos + "/Le Phare - Une Histoire - (2001) {edition-IMAX}"
verifier("manifeste : nom français nettoyé, édition dans le nom du fichier", m.get("nom_propose") == base + ".mkv" and not m["collision"]["tmdb_ajoute"])
noms = {a["nom_propose"]: a for a in m.get("annexes", [])}
verifier("manifeste : .nfo et sous-titres au nom de base exact de la vidéo, images gardées",
         set(noms) == {base + ".nfo", base + ".fr.srt", base + ".en.srt", dos + "/poster.jpg", dos + "/fanart.jpg", dos + "/clearlogo.png"})
verifier("manifeste : le .nfo retenu est celui qui porte l'identifiant TMDb", noms.get(base + ".nfo", {}).get("source", "").endswith("[Remux-2160p].nfo"))
verifier("manifeste : rôles et empreintes des annexes", all(a["sha256"] == hashlib.sha256(open(a["source"], "rb").read()).hexdigest() for a in m.get("annexes", []))
         and noms.get(base + ".fr.srt", {}).get("role") == "sous-titre" and noms.get(base + ".fr.srt", {}).get("taille") == 0)
verifier("manifeste : .xml, lien symbolique et second .nfo écartés", m.get("annexes_ecartees") == ["collection.xml", "lien.srt", "movie.nfo"])
ac = m.get("autres_copies", [])
verifier("manifeste : autre copie du pool connue (exemplaire)", any(c["lieu"] == "pool" and c["chemin"] == V1_POOL and c["exemplaire"] for c in ac))
verifier("manifeste : lien d'origine du rapatriement noté, jamais compté comme exemplaire",
         any(c["lieu"] == "lien" and c["exemplaire"] is False and c["etat"] == "mort" for c in ac))
verifier("manifeste : disque, place après copie, marge", m.get("cible", {}).get("disque") == UUID_B and m["cible"]["libre_apres"] == 9 * 10 ** 6 - m["total_octets"]
         and m["total_octets"] == os.path.getsize(V1) + sum(a["taille"] for a in m["annexes"]) and m["cible"]["marge"] == 100000)
verifier("manifeste : règles (à l'octet, original gardé, lot 1)", m.get("regles") == {"a_l_octet": True, "reencodage": False,
         "station_garde_l_original": True, "lot": 1})
verifier("manifeste : aucune copie faite (seul le manifeste est écrit)", sorted(os.listdir(DONNEES)) == ["manifestes"])

# ------------------------------------------------------------------------------------------------ épisode (D3)
code, j, out, err = lancer("preparer", "episode:501", "--simuler")
verifier("épisode simulé : nom Séries/…/Saison 01/…, seul .nfo de l'épisode", code == 0 and
         j["nom_propose"] == "Séries/La Série Inventée (2020)/Saison 01/La Série Inventée S01E02.mkv"
         and [a["nom_propose"] for a in j["annexes"]] == ["Séries/La Série Inventée (2020)/Saison 01/La Série Inventée S01E02.nfo"]
         and j["regles"]["lot"] == 2)
code, j, out, err = lancer("preparer", "episode:501", "--appliquer")
verifier("épisode appliqué : refus, seul le film au premier lot (D3)", code == 1 and "premier lot" in j["refus"])

# ------------------------------------------------------------------------------------------------ registre (fichier temporaire)
REG = TMP + "/registre/registre.json"
ENV_REG = {"COPIE_BOX_REGISTRE": REG}
verifier("le vrai registre n'est pas la cible des essais", CS.REGISTRE == DONNEES + "/registre.json")
k = CS.inscrire_copie(m, UUID_B, registre_f=REG)
e = CS.lire_registre(REG)["copies"][k]
verifier("registre : entrée « en_cours » (uuid, chemin, taille, sha256, tmdb, titres, source, date)", e["etat"] == "en_cours" and e["disque"] == UUID_B
         and e["chemin"] == m["nom_propose"] and e["taille"] == m["source"]["taille"] and e["sha256"] == m["source"]["sha256"]
         and e["tmdb"] == 900001 and e["titre_fr"] == "Le Phare : Une Histoire ?" and e["titre_origine"] == "The Invented Lighthouse"
         and e["source"]["chemin"] == V1 and e["date"])
verifier("registre : fichier 0600, dossier 0700", stat.S_IMODE(os.stat(REG).st_mode) == 0o600 and stat.S_IMODE(os.stat(os.path.dirname(REG)).st_mode) == 0o700)
try:
    CS.inscrire_copie(m, UUID_B, chemin=m["nom_propose"].upper(), registre_f=REG)
    verifier("registre : même chemin à la casse près = même copie (double inscription refusée)", False)
except CS.Refus:
    verifier("registre : même chemin à la casse près = même copie (double inscription refusée)", True)
for mauvais in ("../etc/passwd", "/Films/x.mkv", "Autre/x.mkv", "Films/../x.mkv"):
    try:
        CS.inscrire_copie(m, UUID_A, chemin=mauvais, registre_f=REG)
        verifier("registre : chemin %r refusé" % mauvais, False)
    except CS.Refus:
        verifier("registre : chemin %r refusé" % mauvais, True)
oui, raison = CS.source_existe(UUID_B, m["nom_propose"], REG)
verifier("source-existe : copie encore en cours -> non", not oui and "en_cours" in raison)
try:
    CS.marquer_verifie(k, e["taille"], "0" * 64, REG)
    verifier("registre : empreinte relue différente -> refus, reste en cours", False)
except CS.Refus:
    verifier("registre : empreinte relue différente -> refus, reste en cours", CS.lire_registre(REG)["copies"][k]["etat"] == "en_cours")
CS.marquer_verifie(k, e["taille"], e["sha256"], REG)
verifier("registre : vérifiée", CS.lire_registre(REG)["copies"][k]["etat"] == "verifie")


def existe(chemin=None, disque_=UUID_B, **env):
    code, j, out, err = lancer("source-existe", disque_, chemin or m["nom_propose"], **dict(ENV_REG, **env))
    return code, out.strip(), err


code, rep, err = existe()
verifier("source-existe : copie vérifiée, disque monté, vrai fichier, taille inscrite -> « oui » code 0", code == 0 and rep == "oui")
code, rep, err = existe(m["nom_propose"].lower())
verifier("source-existe : chemin à une autre casse -> même copie, « oui »", code == 0 and rep == "oui")
code, rep, err = existe(disque_=UUID_A)
verifier("source-existe : autre disque -> « non »", code == 1 and rep == "non" and "inconnue" in err)
code, rep, err = existe("../" + m["nom_propose"])
verifier("source-existe : chemin hors volume -> « non »", code == 1 and rep == "non")
code, rep, err = existe(COPIE_BOX_MONTES="")
verifier("source-existe : disque de la station non monté -> « non », raison au journal", code == 1 and rep == "non" and "non monté" in err
         and "non monté" in open(DONNEES + "/journal.log").read())
ancien = open(V1, "rb").read()
open(V1, "ab").write(b"plus")
code, rep, err = existe()
verifier("source-existe : autre version (autre taille) -> « non », raison dite", code == 1 and rep == "non" and "autre version" in err)
open(V1, "wb").write(ancien)
code, rep, err = existe()
verifier("source-existe : autre version de même taille (autre date) -> « non »", code == 1 and rep == "non" and "autre version" in err)
os.utime(V1, ns=(0, m["source"]["mtime_ns"]))
os.rename(V1, V1 + ".ailleurs")
code, rep, err = existe()
verifier("source-existe : source retirée de la station -> « non »", code == 1 and rep == "non" and "absente" in err)
os.symlink(V1 + ".ailleurs", V1)
code, rep, err = existe()
verifier("source-existe : source devenue un lien -> « non »", code == 1 and rep == "non" and "lien" in err)
os.remove(V1)
os.rename(V1 + ".ailleurs", V1)
os.utime(V1, ns=(0, m["source"]["mtime_ns"]))
code, rep, err = existe()
verifier("source-existe : source revenue -> « oui »", code == 0 and rep == "oui")
code, rep, err = existe(COPIE_BOX_REGISTRE=TMP + "/absent/registre.json")
verifier("source-existe : registre absent -> « non »", code == 1 and rep == "non")
avant = open(REG, "rb").read()
REG2 = TMP + "/registre2/registre.json"
ecrire(REG2, avant[: len(avant) // 2])
code, rep, err = existe(COPIE_BOX_REGISTRE=REG2)
verifier("source-existe : registre illisible -> « non »", code == 1 and rep == "non")
try:
    CS.maj_registre(lambda reg: reg["copies"].clear(), REG2)
    verifier("registre illisible : aucune écriture", False)
except CS.RegistreIllisible:
    verifier("registre illisible : aucune écriture", open(REG2, "rb").read() == avant[: len(avant) // 2])

# nom calculé une fois : Radarr change le titre, rien n'est renommé
FILMS[1]["title"] = "Le Phare, nouveau titre"
code, j, out, err = lancer("preparer", "film:1", "--simuler", "--disque", UUID_A, **ENV_REG)
verifier("titre changé dans Radarr : une NOUVELLE préparation calcule un autre nom", code == 0 and "nouveau titre" in j["nom_propose"])
verifier("titre changé : la copie inscrite garde son chemin, source-existe répond toujours « oui »",
         CS.lire_registre(REG)["copies"][k]["chemin"] == m["nom_propose"] and existe()[1] == "oui")
FILMS[1]["title"] = "Le Phare : Une Histoire ?"

# retrait : accord de la station, effacement par la box, confirmation de la box
try:
    CS.confirmer_box(k, REG)
    verifier("retrait : la box ne peut pas confirmer avant l'accord de la station", False)
except CS.Refus:
    verifier("retrait : la box ne peut pas confirmer avant l'accord de la station", CS.lire_registre(REG)["copies"][k]["etat"] == "verifie")
open(V1, "ab").write(b"x")
try:
    CS.accord_station(k, registre_f=REG)
    verifier("retrait : accord de la station refusé si la source n'est plus là (autre version)", False)
except CS.Refus:
    verifier("retrait : accord de la station refusé si la source n'est plus là (autre version)", CS.lire_registre(REG)["copies"][k]["etat"] == "verifie")
open(V1, "wb").write(ancien)
os.utime(V1, ns=(0, m["source"]["mtime_ns"]))
CS.accord_station(k, registre_f=REG)
e = CS.lire_registre(REG)["copies"][k]
verifier("retrait : accord de la station inscrit -> « retrait_en_cours »", e["etat"] == "retrait_en_cours" and e["retrait"]["station"] and not e["retrait"]["box"])
verifier("source-existe pendant le retrait en cours : « oui » tant que la source est là", existe()[1] == "oui")
inventaire([disque(UUID_B, 10 ** 9, fichiers=[f(m["nom_propose"], m["source"]["taille"])], perimetre=["Films"])])
verifier("sans confirmation, inventaire où le fichier est encore là (même taille) -> « verifie »",
         CS.trancher_par_inventaire(CS.lire_inventaire(INV), REG) == {k: "verifie"} and CS.lire_registre(REG)["copies"][k]["etat"] == "verifie")
CS.accord_station(k, registre_f=REG)
for nom, d in (("disque absent", disque(UUID_B, 10 ** 9, present=False)), ("hors du périmètre", disque(UUID_B, 10 ** 9, perimetre=["Séries"])),
               ("relevé incomplet", disque(UUID_B, 10 ** 9, complets=False))):
    inventaire([d])
    verifier("sans confirmation, %s : rien de supposé, reste « retrait_en_cours »" % nom,
             CS.trancher_par_inventaire(CS.lire_inventaire(INV), REG) == {} and CS.lire_registre(REG)["copies"][k]["etat"] == "retrait_en_cours")
inventaire([disque(UUID_B, 10 ** 9, fichiers=[], perimetre=["Films"])])
verifier("sans confirmation, relevé complet du périmètre sans le fichier -> « retire »",
         CS.trancher_par_inventaire(CS.lire_inventaire(INV), REG) == {k: "retire"} and CS.lire_registre(REG)["copies"][k]["retire_par"] == "inventaire")
verifier("source-existe : copie retirée -> « non »", existe()[1] == "non")
k2 = CS.inscrire_copie(m, UUID_B, registre_f=REG)
CS.marquer_verifie(k2, m["source"]["taille"], m["source"]["sha256"], REG)
CS.accord_station(k2, registre_f=REG)
CS.confirmer_box(k2, REG)
e = CS.lire_registre(REG)["copies"][k2]
verifier("retrait confirmé par la box -> « retire » (accords station et box datés)", k2 == k and e["etat"] == "retire" and e["retrait"]["station"]
         and e["retrait"]["box"] and e["retire_par"] == "box")
k3 = CS.inscrire_copie(m, UUID_B, registre_f=REG)
CS.abandonner_copie(k3, REG)
verifier("registre : copie en cours abandonnée -> entrée retirée", k3 not in CS.lire_registre(REG)["copies"])
h = [json.loads(x) for x in open(os.path.dirname(REG) + "/registre-historique.jsonl")]
verifier("registre : historique de chaque changement (%d lignes), en 0600" % len(h),
         [x["evenement"] for x in h] == ["en_cours", "verifie", "retrait:station", "inventaire", "retrait:station", "inventaire",
                                         "en_cours", "verifie", "retrait:station", "retrait:box", "en_cours", "abandon"]
         and stat.S_IMODE(os.stat(os.path.dirname(REG) + "/registre-historique.jsonl").st_mode) == 0o600)
try:
    CS.inscrire_copie(dict(m, source=dict(m["source"], sha256=None)), UUID_A, registre_f=REG)
    verifier("registre : manifeste sans empreinte refusé", False)
except CS.Refus:
    verifier("registre : manifeste sans empreinte refusé", True)

# titre déjà sur le disque (registre) : refus d'une seconde copie ; autre disque permis
k4 = CS.inscrire_copie(m, UUID_B, registre_f=REG)
CS.marquer_verifie(k4, m["source"]["taille"], m["source"]["sha256"], REG)
inventaire()
code, j, out, err = lancer("preparer", "film:1", "--simuler", "--disque", UUID_B, **ENV_REG)
verifier("titre déjà sur ce disque (registre) : refus", code == 1 and "déjà sur le disque" in j["refus"])
code, j, out, err = lancer("preparer", "film:1", "--simuler", "--disque", UUID_A, **ENV_REG)
verifier("autre disque : permis, la copie de la box est une autre copie connue", code == 0 and
         any(c["lieu"] == "box" and c["disque"] == UUID_B for c in j["autres_copies"]))
code, j, out, err = lancer("preparer", "film:9", "--simuler", "--disque", UUID_B, **ENV_REG)
verifier("autre film sur ce disque : pas de collision avec un dossier différent", code == 0 and j["collision"]["disque"] == "libre")

# ------------------------------------------------------------------------------------------------ demandes de la page
def demande(fichier="demande.json", visee=None, **d):
    base_d = {"v": 1, "id": "20261229-150405-a1b2c3", "action": "copier", "type": "movie", "tmdb": 900002, "disque": "auto",
              "demande_le": "2026-12-29T15:04:05Z", "origine": "page", "profil": "invite"}
    base_d.update(d)
    p = TMP + "/" + fichier
    json.dump({k_: v for k_, v in base_d.items() if v is not None}, open(p, "w"))
    return lancer("demande", p, *(("--visee", visee) if visee else ()))


code, j, out, err = demande()
verifier("demande film valide -> clé film:2 par Radarr (GET)", code == 0 and j["cle"] == "film:2" and j["disque"] == "auto")
code, j, out, err = demande(disque=UUID_A)
verifier("demande avec un disque désigné", code == 0 and j["disque"] == UUID_A)
for nom, kw in (("un chemin", {"chemin": "/srv/media/x.mkv"}), ("disque par nom", {"disque": "BOX-01"}), ("version inconnue", {"v": 2}),
                ("action inconnue", {"action": "effacer"}), ("action de la version 2", {"action": "retirer"}), ("tmdb texte", {"tmdb": "900002"}),
                ("saison (D3)", {"type": "tv", "tmdb": None, "tvdb": 800001, "saison": 1}),
                ("origine autre que la page", {"origine": "box"}), ("identifiant libre", {"id": "../../x"})):
    code, j, out, err = demande(**kw)
    verifier("demande refusée : %s (code %d)" % (nom, code), code == 1 and "refus" in j)
code, j, out, err = demande(tmdb=123)
verifier("demande d'un titre inconnu de Radarr : refus", code == 1 and "inconnu" in j["refus"])
for prof in ("enfants", "enfants-2"):
    code, j, out, err = demande(profil=prof)
    verifier("profil %s : la station refuse aussi (texte affichable)" % prof, code == 1 and "profil Enfants" in j["refus"])
# annuler : la demande visée doit venir du même profil
VISEE = "20261229-150000-0a0b0c"
demande(fichier=VISEE + ".json", id=VISEE, profil="invite")                 # la demande visée, déposée par le profil « invite »
ANN = dict(action="annuler", type=None, tmdb=None, disque=None, cible=VISEE, fichier="annulation.json")
code, j, out, err = demande(**ANN)
verifier("demande « annuler » du même profil : acceptée, cible gardée", code == 0 and j["cible"] == VISEE)
code, j, out, err = demande(profil="autre", **ANN)
verifier("demande « annuler » d'un autre profil : refus affichable", code == 1 and j["refus"] ==
         "cette demande a été faite depuis un autre profil : seul ce profil peut l'annuler")
code, j, out, err = demande(**dict(ANN, cible="20261229-150000-ffffff"))
verifier("demande « annuler » d'une demande inconnue : refus affichable", code == 1 and "inconnue de la station" in j["refus"])
code, j, out, err = demande(visee=TMP + "/" + VISEE + ".json", **dict(ANN, fichier="ailleurs.json"))
verifier("demande « annuler » avec --visee : même profil accepté", code == 0)
code, j, out, err = demande(visee=TMP + "/demande.json", **ANN)
verifier("demande « annuler » avec --visee d'un autre identifiant : refus", code == 1 and "inconnue" in j["refus"])

# ------------------------------------------------------------------------------------------------ garde générale
verifier("seuls GET et HEAD ont été reçus (%d requêtes)" % len(METHODES), METHODES and set(METHODES) <= {"GET", "HEAD"})
verifier("le Trident et le pool d'essai sont intacts (vidéo d'origine, liens)", os.path.isfile(V1) and not os.path.islink(V1)
         and open(V1, "rb").read() == ancien and os.path.islink(L3) and os.path.islink(L4))

srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
