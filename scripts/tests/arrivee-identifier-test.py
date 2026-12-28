#!/usr/bin/env python3
"""disques-numerises-20261228 : essais hors ligne de scripts/arrivee_identifier.py et de son lien avec arrivee-disques.py, dans un dossier temporaire.
Vidéos de quelques secondes fabriquées (conteneur media-dovi:1, sans réseau) ; les longues durées passent par les fonctions, ou par une base de
temps étirée. Faux Radarr et Sonarr locaux qui notent chaque appel. Usage : python3 -I arrivee-identifier-test.py"""
import hashlib, http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time, urllib.parse
SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp(prefix="arrivee-identifier-", dir=os.environ.get("ARRIVEE_ESSAI_BASE"))   # suite : « docker run -v » ne voit pas le /tmp privé de l'unité (comme arrivee-disques)
os.chmod(T, 0o755)
A, DON, DATA, MOD, POOL = T + "/pool/arrivee", T + "/donnees", T + "/data", T + "/modeles", T + "/pool"
APPELS, PANNE = [], {"v": False}
ok = ko = 0


def v(nom, c, info=""):
    global ok, ko
    ok, ko = ok + bool(c), ko + (not c)
    if not c:
        print("ÉCHEC", nom, info)


def film(tmdb, titre, an, minutes, **k):
    return dict({"tmdbId": tmdb, "title": titre, "originalTitle": titre, "year": an, "runtime": minutes, "alternateTitles": [], "originalLanguage": {"name": "English"},
                 "folder": "%s (%d) {tmdb-%d}" % (titre, an, tmdb)}, **k)


FICHES = [film(1, "Inception", 2010, 148), film(2, "Heat", 1995, 170), film(3, "Heat", 1986, 101), film(4, "Dune", 2021, 155), film(5, "Dune", 1984, 150),
          film(6, "Sans Durée", 2001, 0), film(7, "Le Seigneur des anneaux : La Communauté de l'anneau", 2001, 179), film(8, "Autre Film", 2003, 148)]
SERIES = [{"id": 1, "tvdbId": 301, "title": "Lost", "year": 2004, "path": "/data/library/tv/Lost (2004)", "seriesType": "standard", "runtime": 42, "alternateTitles": [],
           "originalLanguage": {"name": "English"}}]
EPS = [{"seriesId": 1, "seasonNumber": 1, "episodeNumber": n, "title": {1: "Le Réveil", 2: "Épisode 2"}.get(n, "Titre %d bis" % n), "runtime": 42, "hasFile": False} for n in range(1, 11)]


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        APPELS.append((self.command, u.path))
        r = {"/r/movie": [], "/r/movie/lookup": FICHES, "/s/series": SERIES, "/s/series/lookup": SERIES, "/s/episode": EPS,
             "/r/movie/lookup/tmdb": next((f for f in FICHES if "tmdbId=%d" % f["tmdbId"] == u.query), None)}.get(u.path)
        b = json.dumps(r).encode()
        self.send_response(503 if PANNE["v"] else 200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    do_POST = do_PUT = do_DELETE = do_GET


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = "http://127.0.0.1:%d" % srv.server_port
ENV = dict(ARRIVEE_POOL=POOL, ARRIVEE_TRIDENT_FILMS=T + "/tr/Films", ARRIVEE_TRIDENT_SERIES=T + "/tr/Séries", ARRIVEE_DOSSIER=A, ARRIVEE_DONNEES=DON, ARRIVEE_DATA=DATA,
           ARRIVEE_RADARR=B + "/r", ARRIVEE_SONARR=B + "/s", ARRIVEE_MONTAGES="0", ARRIVEE_STABLE_S="0.2", MEDIA_SEUILS_ESPACE=T + "/seuils.json", MEDIA_STACK_RACINE=T + "/rien")
os.environ.update(ENV)
json.dump({"pool": {"arret_essentiel_go": 0}, "trident": {"arret_go": 0, "alerte_go": 1}}, open(T + "/seuils.json", "w"))
spec = importlib.util.spec_from_file_location("arrivee_identifier", SCRIPTS + "/arrivee_identifier.py")
I = importlib.util.module_from_spec(spec)
spec.loader.exec_module(I)
AD = I.AD


def lancer(script, *args, **env):
    time.sleep(0.3)
    r = subprocess.run([sys.executable, "-I", SCRIPTS + "/" + script] + list(args), capture_output=True, text=True, env=dict(os.environ, **env), timeout=400)
    v("sans exception : %s %s" % (script, " ".join(args)), "Traceback" not in r.stderr, r.stderr[-1500:])
    return r


def neuf():
    for d in (POOL, DON, DATA, T + "/tr"):
        shutil.rmtree(d, ignore_errors=True)
    for d in (A, POOL + "/movies", POOL + "/tv", T + "/tr/Films", T + "/tr/Séries", DATA + "/fonctions"):
        os.makedirs(d)


def poser(rel, modele):
    p = os.path.join(A, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    shutil.copyfile(MOD + "/" + modele, p)
    return p


def arbre():
    return {os.path.relpath(os.path.join(r, n), T): hashlib.sha256(open(os.path.join(r, n), "rb").read()).hexdigest() for r, _, fs in os.walk(T) for n in fs if n != ".verrou"}


def fichiers():
    return sorted(os.path.relpath(os.path.join(r, n), A) for r, _, fs in os.walk(A) for n in fs)


def ffmpeg(sortie, *args):
    subprocess.run(["docker", "run", "--rm", "--network", "none", "--log-driver", "none", "-v", MOD + ":/m", "--entrypoint", "ffmpeg", "media-dovi:1", "-v", "error", "-y"] + list(args) +
                   ["/m/" + sortie], check=True, timeout=180)


def long_(sortie, minutes, *plus, taille="1920x1080", codec=("-c:v", "libx264", "-preset", "ultrafast")):
    """Une image et un paquet de son toutes les 10 s : un fichier minuscule qui dure vraiment « minutes »."""
    d = minutes * 60
    ffmpeg(sortie, "-f", "lavfi", "-i", "testsrc2=s=%s:r=1/10:d=%d" % (taille, d), "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", str(d), "-map", "0:v", "-map", "1:a", *codec,
           "-r", "1/10", "-c:a", "flac", "-metadata:s:a:0", "language=fre", *plus)


def essais():
    # --- textes : ce que disent un nom de disque et un nom de fichier
    for t, attendu in (("INCEPTION", ("INCEPTION", None)), ("INCEPTION_t00", ("INCEPTION", None)), ("LE_SEIGNEUR_DES_ANNEAUX_DISC_1", ("LE SEIGNEUR DES ANNEAUX", None)),
                       ("title_t00", None), ("DVD_VIDEO", None), ("Heat (1995)", ("Heat", 1995)), ("HEAT_PAL", ("HEAT", None)), ("B1_t03", None), ("Nouveau dossier (2)", None)):
        v("titre lu : " + t, I.lire_titre(t) == attendu, I.lire_titre(t))
    v("ordre du disque : t2 avant t10", sorted(["a_t10.mkv", "a_t2.mkv"], key=I.rang_piste) == ["a_t2.mkv", "a_t10.mkv"])

    # --- films : la durée départage, et le doute reste un doute
    m = lambda mn, h=1080: {"duree_s": mn * 60, "hauteur": h}
    f = lambda rel, mn, interne="", h=1080: I.identifier_film(rel, interne, m(mn, h))
    a = f("INCEPTION/title_t00.mkv", 148)
    v("sûr : titre du disque et durée", a["niveau"] == "sur" and a["film"]["tmdbId"] == 1, a)
    v("sûr : titre inscrit dans le fichier", f("title_t00.mkv", 147, "Inception")["niveau"] == "sur")
    v("sûr : homonyme écarté par la durée", f("HEAT/title_t00.mkv", 170).get("film", {}).get("tmdbId") == 2 and f("HEAT/title_t00.mkv", 170)["niveau"] == "sur")
    v("sûr : DVD européen, 4 % plus court", f("INCEPTION/title_t00.mkv", 142, h=576)["niveau"] == "sur")
    v("même durée en Blu-ray : question", f("INCEPTION/title_t00.mkv", 142)["niveau"] == "douteux")
    a = f("DUNE/title_t00.mkv", 154)
    v("douteux : deux films possibles, les deux cités", a["niveau"] == "douteux" and "Dune (2021)" in a["phrase"] and "Dune (1984)" in a["phrase"], a)
    v("douteux : durée inconnue de la fiche", f("Sans Durée.mkv", 100)["niveau"] == "douteux")
    v("douteux : année contraire", f("Inception (2011).mkv", 148)["niveau"] == "douteux")
    a = f("INCEPTION/Autre Film.mkv", 148)
    v("douteux : le dossier et le nom se contredisent", a["niveau"] == "douteux", a)
    v("bonus : trop court", f("INCEPTION/title_t01.mkv", 12)["niveau"] == "bonus")
    v("rien à lire : inconnu, sans devinette", f("title_t00.mkv", 148)["niveau"] == "inconnu")
    v("titre approché : jamais sûr", f("INCEPTIO/title_t00.mkv", 148)["niveau"] == "douteux")

    # --- séries : l'ordre du disque n'est jamais une preuve
    e = lambda mn, t="": (t, m(mn))
    lot = I.lot_serie("LOST_S1_D1/title_t00.mkv", "")
    v("disque de série reconnu", (lot[0]["id"], lot[1], lot[2], lot[3]) == (1, 1, 1, None), lot)
    v("fichier seul « LOST_S1_D2_t03 »", I.lot_serie("LOST_S1_D2_t03.mkv", "")[1:3] == (1, 2))
    v("titre inscrit « Lost: Season 1 (Disc 2) »", I.lot_serie("title_t00.mkv", "Lost: Season 1 (Disc 2)")[1:3] == (1, 2))
    v("série inconnue : pas de lot", I.lot_serie("OCEANS_S1_D1/title_t00.mkv", "") is None)
    v("dossier numéroté", I.lot_serie("Lost S01E03-E05/title_t00.mkv", "")[3] == [3, 4, 5])
    r = I.identifier_lot(*lot, {"d/t%02d.mkv" % i: e(42) for i in range(4)})
    v("premier disque : une question, une plage", {x["niveau"] for x in r.values()} == {"douteux"} and len({x["phrase"] for x in r.values()}) == 1 and "S01E01-E04" in r["d/t00.mkv"]["phrase"], r)
    r = I.identifier_lot(lot[0], 1, 2, None, {"d/t%02d.mkv" % i: e(42) for i in range(4)})
    v("deuxième disque, premier pas rangé : aucune plage inventée", all("episode" not in x for x in r.values()), r)
    r = I.identifier_lot(lot[0], 1, None, [3, 4, 5], {"d/t10.mkv": e(42), "d/t2.mkv": e(41), "d/t3.mkv": e(43), "d/t4.mkv": e(5), "d/t0.mkv": e(126)})
    v("dossier numéroté : sûr, dans l'ordre, sans bonus ni « tout lire »", [r["d/%s.mkv" % x].get("episode") for x in ("t2", "t3", "t10")] == [3, 4, 5] and
      r["d/t4.mkv"]["niveau"] == r["d/t0.mkv"]["niveau"] == "bonus", r)
    r = I.identifier_lot(lot[0], 1, None, [3, 4, 5], {"d/t1.mkv": e(42), "d/t2.mkv": e(42)})
    v("dossier numéroté, un fichier manque : question", {x["niveau"] for x in r.values()} == {"douteux"})
    r = I.identifier_lot(*lot, {"d/t0.mkv": e(42, "Le Réveil"), "d/t1.mkv": e(42, "Lost S01E07"), "d/t2.mkv": e(42, "Épisode 2")})
    v("épisode écrit dans le fichier : sûr", r["d/t0.mkv"].get("episode") == 1 and r["d/t1.mkv"].get("episode") == 7 and r["d/t2.mkv"]["niveau"] == "douteux", r)
    AD._CACHE.clear()

    # --- contrôle
    son = [{"nom": "AC3 5.1", "langue": "fre"}, {"nom": "DTS 5.1", "langue": "eng"}]
    base = {"duree_s": 148 * 60, "largeur": 720, "hauteur": 576, "codec": "mpeg2video", "son": son, "langues": ["eng", "fre"], "sous_titres": ["fre"]}
    d = {"titre": "", "encodeur": "", "pixels": "16:15", "defaut": 0}
    cible = {"genre": "movie", "fiche": FICHES[0], "minutes": 148, "edition": None}
    c = lambda mm=None, dd=None, image=None, ci=cible, rel="x.mkv": " ; ".join(I.controler(rel, dict(base, **(mm or {})), dict(d, **(dd or {})), image, ci))
    v("DVD 4:3 intact : rien à signaler", c(image={"w": 720, "h": 576, "sar": "16:15", "dar": "4:3", "actif": (720, 576)}) == "", c())
    v("réencodage signalé", "HandBrake" in c(dd={"encodeur": "HandBrake"}) and "réencodée" in c({"codec": "h264"}))
    v("DVD agrandi signalé", "agrandie" in c({"largeur": 1920, "hauteur": 1080, "codec": "h264"}, rel="Film DVD.mkv"))
    v("format d'image absent signalé", "déformée" in c(dd={"pixels": "1:1"}))
    v("étirement signalé", "image :" in c(image={"w": 720, "h": 576, "sar": "1:1", "dar": "16:9", "actif": (720, 576)}))
    v("durée anormale signalée", "au lieu de" in c({"duree_s": 100 * 60}))
    v("langue absente signalée", "sans langue" in c({"son": [{"nom": "AC3 2.0", "langue": "und"}], "langues": ["und"]}) and "français" in c({"langues": ["eng"], "sous_titres": []}))
    v("pas de version originale signalée", "pas de son en" in c({"son": son[:1], "langues": ["fre"]}), c({"son": son[:1], "langues": ["fre"]}))
    I.image_origine.origine_sure = lambda *x: {"format": "4:3"}
    tv = {"genre": "tv", "fiche": SERIES[0], "eps": [{}], "minutes": 148}
    v("origine 4:3 en 16:9 : signalée", "recadrée ou étirée" in c({"largeur": 1920, "hauteur": 1080, "codec": "h264"}, image={"w": 1920, "h": 1080, "sar": "1:1", "dar": "16:9", "actif": (1920, 1080)}, ci=tv))
    v("vrai 4:3 entre deux bandes : conforme", "image" not in c({"largeur": 1920, "hauteur": 1080, "codec": "h264"}, image={"w": 1920, "h": 1080, "sar": "1:1", "dar": "16:9", "actif": (1440, 1080)}, ci=tv))

    # --- vrais fichiers, chaîne complète
    os.makedirs(MOD)
    open(MOD + "/st.srt", "w").write("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n")
    long_("film.mkv", 148)
    long_("film2.mkv", 154)
    long_("ep.mkv", 42)
    long_("ep_titre.mkv", 42, "-metadata", "title=Le Réveil")
    long_("bonus.mkv", 10)

    neuf()
    poser("INCEPTION/title_t00.mkv", "film.mkv")
    shutil.copy(MOD + "/st.srt", A + "/INCEPTION/title_t00.fr.srt")
    poser("INCEPTION/title_t01.mkv", "bonus.mkv")
    poser("DUNE/title_t00.mkv", "film2.mkv")
    poser("LOST_S1_D1/title_t00.mkv", "ep_titre.mkv")
    avant = arbre()
    r = lancer("arrivee_identifier.py", "--simuler")
    v("simulation : plan annoncé", "nommerait : INCEPTION/Inception (2010) {tmdb-1}.mkv" in r.stdout, r.stdout + r.stderr)
    v("simulation : rien d'écrit", arbre() == avant)
    r = lancer("arrivee-disques.py", "--appliquer")
    v("sans identification : le rangement marche comme avant", "Je ne reconnais pas ce titre" in r.stdout and "INCEPTION/title_t00.mkv" in fichiers(), r.stdout)
    r = lancer("arrivee_identifier.py", "--appliquer")
    v("sûrs nommés, sous-titres compris ; douteux et bonus en place", fichiers() == sorted([
        "DUNE/title_t00.mkv", "INCEPTION/Inception (2010) {tmdb-1}.fr.srt", "INCEPTION/Inception (2010) {tmdb-1}.mkv", "INCEPTION/title_t01.mkv",
        "LOST_S1_D1/Lost (2004) S01E01 {tvdb-301}.mkv"]), fichiers())
    v("aucun octet changé", sorted(x for k, x in arbre().items() if k.startswith("pool")) == sorted(x for k, x in avant.items() if k.startswith("pool")))
    r = lancer("arrivee-disques.py", "--appliquer")
    p = json.load(open(DATA + "/fonctions/arrivee.json"))
    rangs = {x["titre"]: x["phrase"] for x in p["ranges"]}
    v("rangés tout seuls au passage suivant", set(rangs) == {"Inception (2010)", "Lost S01E01"}, (rangs, r.stdout))
    v("contrôle dit dans la page", "À savoir :" in rangs.get("Inception (2010)", "") and "pas de son en anglais" in rangs["Inception (2010)"], rangs)
    q = {x["fichier"]: x["phrase"] for x in p["a_preciser"]}
    v("la question est dans la page", "Dune (2021)" in q.get("DUNE/title_t00.mkv", "") and "bonus" in q.get("INCEPTION/title_t01.mkv", ""), q)
    r = lancer("arrivee_identifier.py", "--retour", "tout")
    v("retour refusé une fois rangé, avec la marche à suivre", "arrivee-disques.py --retour" in r.stdout and "RETOUR REFUSÉ" in r.stdout, r.stdout)
    i = AD.identifiant("DUNE/title_t00.mkv")
    lancer("arrivee_identifier.py", "--confirmer", i, "--appliquer")
    v("proposition confirmée", "DUNE/Dune (2021) {tmdb-4}.mkv" in fichiers(), fichiers())
    lancer("arrivee_identifier.py", "--retour", "dernier")
    v("retour : nom d'origine", "DUNE/title_t00.mkv" in fichiers(), fichiers())
    lancer("arrivee_identifier.py", "--confirmer", "0000000000", "--appliquer")
    lancer("arrivee_identifier.py", "--appliquer")
    v("après un retour, plus rien n'est renommé seul", "DUNE/title_t00.mkv" in fichiers(), fichiers())

    # --- image vraiment mesurée : 4:3 entre deux bandes noires dans un cadre 16:9
    ffmpeg("bandes.mkv", "-f", "lavfi", "-i", "testsrc2=s=1440x1080:r=24:d=12", "-vf", "pad=1920:1080:240:0", "-c:v", "libx264", "-preset", "ultrafast")
    poser("bandes.mkv", "bandes.mkv")
    m43 = I.mesurer_image("bandes.mkv")
    v("mesure réelle : zone utile 1440 x 1080, conforme au 4:3", m43.get("actif") == (1440, 1080) and I.image_origine.verdict(m43, {"format": "4:3"})[0] == "conforme", m43)

    # --- un disque de série : une question, la réponse est le nom du dossier
    neuf()
    for k in range(3):
        poser("LOST_S1_D1/title_t%02d.mkv" % k, "ep.mkv")
    r = lancer("arrivee_identifier.py", "--appliquer")
    v("disque de série : question, rien ne bouge", r.stdout.count("S01E01-E03") >= 3 and len(fichiers()) == 3 and all("title_t" in x for x in fichiers()), r.stdout)
    os.rename(A + "/LOST_S1_D1", A + "/Lost S01E01-E03")
    lancer("arrivee_identifier.py", "--appliquer")
    v("dossier renommé : épisodes nommés", fichiers() == ["Lost S01E01-E03/Lost (2004) S01E0%d {tvdb-301}.mkv" % n for n in (1, 2, 3)], fichiers())
    lancer("arrivee-disques.py", "--appliquer")
    v("puis rangés", fichiers() == [] and len(json.load(open(DATA + "/fonctions/arrivee.json"))["ranges"]) == 3, fichiers())

    # --- copie en cours, base muette, deux fichiers pour un titre, coupure, fichier tronqué
    neuf()
    poser("INCEPTION/title_t00.mkv", "film.mkv")
    r = lancer("arrivee_identifier.py", "--appliquer", ARRIVEE_STABLE_S="300")
    v("copie en cours : rien n'est lu", fichiers() == ["INCEPTION/title_t00.mkv"] and "sur" not in r.stdout)
    PANNE["v"] = True
    lancer("arrivee_identifier.py", "--appliquer")
    PANNE["v"] = False
    v("fiches muettes : rien ne bouge", fichiers() == ["INCEPTION/title_t00.mkv"])
    r = lancer("arrivee-disques.py", "--appliquer")
    v("contrôle pas fini : le rangement attend", "Contrôle du fichier en cours" in r.stdout, r.stdout)
    r = lancer("arrivee_identifier.py", "--appliquer", ARRIVEE_COUPURE="nom")
    lancer("arrivee_identifier.py", "--appliquer")
    v("coupure pendant le changement de nom : reprise", fichiers() == ["INCEPTION/Inception (2010) {tmdb-1}.mkv"], fichiers())
    neuf()
    poser("INCEPTION/title_t00.mkv", "film.mkv")
    poser("INCEPTION/title_t01.mkv", "film.mkv")
    r = lancer("arrivee_identifier.py", "--appliquer")
    v("deux fichiers pour un film : question", "Plusieurs fichiers" in r.stdout and len(fichiers()) == 2 and "title_t00" in fichiers()[0], r.stdout)
    neuf()
    brut = open(MOD + "/film.mkv", "rb").read()
    open(A + "/INCEPTION_t00.mkv", "wb").write(brut[:len(brut) // 2])
    lancer("arrivee_identifier.py", "--appliquer")
    r = lancer("arrivee-disques.py", "--appliquer")
    v("fichier tronqué : refusé, pas renommé", "la fin manque" in r.stdout and fichiers() == ["INCEPTION_t00.mkv"], r.stdout)

    # --- registre abîmé, lectures seules
    open(DON + "/identification.json", "w").write("{abîmé")
    v("registre abîmé : arrêt", lancer("arrivee_identifier.py", "--appliquer").returncode == 1)
    v("registre abîmé : le rangement continue", lancer("arrivee-disques.py", "--simuler").returncode == 0)
    v("que des lectures", {x[0] for x in APPELS} == {"GET"} and not any("release" in x[1] or "command" in x[1] for x in APPELS), set(APPELS))
    v("sans argument : usage", lancer("arrivee_identifier.py").returncode == 2)


try:
    essais()
finally:
    srv.shutdown()
    shutil.rmtree(T, ignore_errors=True)
print("arrivee-identifier : %d essais bons, %d en échec" % (ok, ko))
sys.exit(1 if ko else 0)
