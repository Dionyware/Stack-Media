#!/usr/bin/env python3
"""trailers-echecs-test.py (environnement-20261225) : échecs retenus et correspondance de 7 jours de media-trailers (config/trailers/app/serveur.py),
hors ligne : yt-dlp et Radarr/Sonarr remplacés, dossiers temporaires. Aucun appel réseau, aucun conteneur touché.
audits-20261227 : map.json sous verrou (deux fils concurrents sur /trailer, aucune clé perdue), HEAD /trailer sans résolution,
délai minimal avant de prendre une nouvelle version de yt-dlp (scripts/trailers-maj.sh --simuler sur un JSON PyPI factice)."""
import importlib.util, json, os, struct, subprocess, sys, tempfile, threading, time, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


with tempfile.TemporaryDirectory() as t:
    os.environ.update(DATA_DIR=t + "/data", CACHE_DIR=t + "/cache", TRAILERS_TOKEN="x", TRAILERS_SIGNKEY="y", NTFY_TOKEN="")
    os.makedirs(t + "/data"); os.makedirs(t + "/cache")
    sp = importlib.util.spec_from_file_location("trailers_srv", os.path.join(os.path.dirname(ICI), "..", "config", "trailers", "app", "serveur.py"))
    S = importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
    S.log = lambda m: None
    appels = []
    sortie = {"err": "ERROR: unable to download video data: HTTP Error 403: Forbidden"}

    def faux_ytdlp(args, timeout=90):
        appels.append(args[-1])
        return 1, "", sortie["err"]
    S.ytdlp = faux_ytdlp

    verifier("réglages : fichiers 30 h, 3 Go, correspondance 7 jours", S.TTL == 30 * 3600 and S.CACHE_MAX == 3000 * 1024 * 1024 and S.MAP_TTL == 7 * 86400)
    # 1. échec passager : six clients essayés une fois, puis retenu 30 min (aucun nouvel appel)
    try:
        S.telecharger("AAAAAAAAAAA")
    except RuntimeError:
        pass
    n1 = len(appels)
    verifier("échec passager : les six clients essayés", n1 == len(S.CLIENTS))
    e = json.load(open(S.ECHECS_F))["vid:AAAAAAAAAAA"]
    verifier("échec passager : retenu 30 min", abs(e["jusqua"] - e["t"] - S.ECHEC_COURT) < 2)
    t0 = time.time()
    try:
        S.telecharger("AAAAAAAAAAA"); r = None
    except RuntimeError as x:
        r = str(x)
    verifier("échec retenu : réponse immédiate, aucun appel à yt-dlp", len(appels) == n1 and r.startswith("échec retenu") and time.time() - t0 < 0.5)
    # 2. second échec dans les 24 h (après la fin des 30 min) : 24 h
    d = json.load(open(S.ECHECS_F)); d["vid:AAAAAAAAAAA"]["jusqua"] = time.time() - 1; json.dump(d, open(S.ECHECS_F, "w"))
    try:
        S.telecharger("AAAAAAAAAAA")
    except RuntimeError:
        pass
    e = json.load(open(S.ECHECS_F))["vid:AAAAAAAAAAA"]
    verifier("second échec de suite : retenu 24 h", abs(e["jusqua"] - e["t"] - S.ECHEC_LONG) < 2 and e["fois"] == 2)
    # 3. cause définitive : 24 h dès le premier échec, un seul client essayé
    sortie["err"] = "ERROR: [youtube] BBBBBBBBBBB: Private video. Sign in if you've been granted access"
    n0 = len(appels)
    try:
        S.telecharger("BBBBBBBBBBB")
    except RuntimeError:
        pass
    e = json.load(open(S.ECHECS_F))["vid:BBBBBBBBBBB"]
    verifier("vidéo privée : un seul client, retenu 24 h", len(appels) - n0 == 1 and abs(e["jusqua"] - e["t"] - S.ECHEC_LONG) < 2)
    # 4. titre : clé titre retenue, oubliée après un succès
    S.retenir_echec("titre:movie.42", "HTTP Error 403")
    verifier("titre retenu", S.echec_retenu("titre:movie.42") is not None)
    S.oublier_echec("titre:movie.42")
    verifier("titre oublié après un succès", S.echec_retenu("titre:movie.42") is None)
    # 5. correspondance titre -> vidéo : encore servie à 3 jours, plus à 8 jours
    json.dump({"movie.7": {"yt": "CCCCCCCCCCC", "t": time.time() - 3 * 86400}, "movie.8": {"yt": "DDDDDDDDDDD", "t": time.time() - 8 * 86400}}, open(S.MAP_F, "w"))
    S.metadonnees = lambda tmdb, typ: None
    verifier("correspondance de 3 jours gardée", S.trouver_video("7", "movie", "", "") == "CCCCCCCCCCC")
    verifier("correspondance de 8 jours oubliée", not S.trouver_video("8", "movie", "", ""))
    # 6. purge : un fichier de 10 h reste (avant : 6 h)
    f = os.path.join(t, "cache", "EEEEEEEEEEE.mp4"); open(f, "wb").write(b"x"); os.utime(f, (time.time() - 10 * 3600,) * 2)
    S.purger()
    verifier("fichier de 10 h gardé (préparé le matin, lu le soir)", os.path.exists(f))

    # 7. audits-20261227 : map.json sous verrou. Deux /trailer simultanés (vrai gestionnaire sur 127.0.0.1, amont remplacé) : les deux
    #    choix restent (avant : chaque fil relisait map.json au début et l'écrasait à la fin -> une clé perdue).
    json.dump({"movie.1": {"yt": "FFFFFFFFFFF", "t": time.time()}}, open(S.MAP_F, "w"))

    def metadonnees_lente(tmdb, typ):
        time.sleep(0.4)          # recherche YouTube simulée : la fenêtre où l'autre fil écrit
        return None
    S.metadonnees = metadonnees_lente
    tele_avant, S.telecharger = S.telecharger, (lambda vid: os.path.join(t, "cache", vid + ".mp4"))
    srv = S.Serveur(("127.0.0.1", 0), S.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]

    class SansSuivre(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    ouvreur = urllib.request.build_opener(SansSuivre)

    def appel(chemin, methode="GET"):
        try:
            return ouvreur.open(urllib.request.Request(base + chemin, method=methode), timeout=10).status
        except urllib.error.HTTPError as e:
            return e.code
    codes = []
    fils = [threading.Thread(target=lambda a=a: codes.append(appel("/trailer?k=x&type=movie&tmdb=%s&yt=%s" % a)))
            for a in (("201", "GGGGGGGGGGG"), ("202", "HHHHHHHHHHH"))]
    for x in fils: x.start()
    for x in fils: x.join()
    m = json.load(open(S.MAP_F))
    verifier("map.json : deux /trailer concurrents, aucune clé perdue (codes %s)" % sorted(codes),
             sorted(codes) == [302, 302] and {"movie.1", "movie.201", "movie.202"} <= set(m) and m["movie.202"]["yt"] == "HHHHHHHHHHH")
    # invalidation et mémorisation du repli passent aussi par le verrou (plus de lecture-modification-écriture nue)
    src = open(sp.origin, encoding="utf-8").read()
    verifier("map.json : aucune écriture hors map_modifier", src.count("ecrire_json(MAP_F") == 1 and "def map_modifier" in src)
    S.map_modifier(lambda c: c.pop("movie.201", None))
    verifier("map.json : invalidation sous verrou, autres clés gardées", set(json.load(open(S.MAP_F))) >= {"movie.1", "movie.202"} and "movie.201" not in json.load(open(S.MAP_F)))
    S.telecharger = tele_avant

    # 8. audits-20261227 : HEAD /trailer ne résout rien (ni recherche, ni yt-dlp) ; 302 seulement si choix mémorisé + vidéo entière en cache
    resolutions = []
    S.metadonnees = lambda tmdb, typ: resolutions.append(tmdb)
    S.rechercher = lambda *a, **k: resolutions.append("recherche") or []
    n0 = len(appels)
    verifier("HEAD /trailer sans choix mémorisé : 204, aucune résolution", appel("/trailer?k=x&type=movie&tmdb=303", "HEAD") == 204
             and not resolutions and len(appels) == n0)
    verifier("HEAD /trailer, choix mémorisé mais vidéo absente du cache : 204", appel("/trailer?k=x&type=movie&tmdb=202", "HEAD") == 204 and not resolutions)
    boite = lambda typ, corps: struct.pack(">I4s", 8 + len(corps), typ) + corps
    open(os.path.join(t, "cache", "HHHHHHHHHHH.mp4"), "wb").write(boite(b"ftyp", b"isom" * 4) + boite(b"moov", b"\0" * 64) + boite(b"mdat", b"\0" * (S.TAILLE_MIN + 1024)))
    verifier("HEAD /trailer, choix mémorisé et vidéo entière en cache : 302", appel("/trailer?k=x&type=movie&tmdb=202", "HEAD") == 302
             and not resolutions and len(appels) == n0)
    verifier("HEAD /trailer sans jeton : 403", appel("/trailer?k=mauvais&type=movie&tmdb=202", "HEAD") == 403)
    # audits-20261227 (contre-vérification) : un HEAD sur une vidéo tronquée répond 204 sans retirer le fichier (aucun effet de bord)
    tronque = os.path.join(t, "cache", "HHHHHHHHHHH.mp4")
    contenu = open(tronque, "rb").read()
    open(tronque, "wb").write(contenu[:-512])
    verifier("HEAD /trailer, vidéo tronquée : 204, fichier laissé en place", appel("/trailer?k=x&type=movie&tmdb=202", "HEAD") == 204
             and os.path.exists(tronque) and not resolutions and len(appels) == n0)
    srv.shutdown(); srv.server_close()

# 9. audits-20261227 : trailers-maj.sh ne prend plus une version de yt-dlp le jour de sa sortie (JSON PyPI factice, --simuler)
MAJ = os.path.join(os.path.dirname(ICI), "trailers-maj.sh")
VERSION_INSTALLEE = open(os.path.join(os.path.dirname(ICI), "..", "config", "trailers", "build", "ytdlp.version")).read().strip()


def pypi(versions, maintenant):
    """versions : {version: âge en jours (ou (âge, yanked))} -> JSON au format de https://pypi.org/pypi/yt-dlp/json"""
    rel = {}
    for v, a in versions.items():
        age, retiree = a if isinstance(a, tuple) else (a, False)
        quand = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(maintenant - age * 86400))
        rel[v] = [{"upload_time": quand, "upload_time_iso_8601": quand + ".000000Z", "yanked": retiree}]
    return json.dumps({"info": {"version": max(versions, key=lambda v: tuple(map(int, v.split("."))))}, "releases": rel})


def maj(versions, age_min=None, forcer=False):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        maintenant = time.time()
        f.write(pypi(versions, maintenant))
    env = dict(os.environ, TRAILERS_MAJ_PYPI_JSON=f.name, TRAILERS_MAJ_MAINTENANT=str(int(maintenant)))
    if age_min is not None:
        env["TRAILERS_MAJ_AGE_JOURS"] = str(age_min)
    try:
        r = subprocess.run(["bash", MAJ, "--simuler"] + (["--forcer"] if forcer else []), capture_output=True, text=True, timeout=60, env=env)
        return r.returncode, r.stdout + r.stderr
    finally:
        os.unlink(f.name)


a, b = VERSION_INSTALLEE.split(".")[0], VERSION_INSTALLEE.split(".")[1]
plus_neuve1, plus_neuve2 = "%d.1.1" % (int(a) + 1), "%d.1.5" % (int(a) + 1)
code, out = maj({VERSION_INSTALLEE: 30, plus_neuve1: 5, plus_neuve2: 0})
verifier("yt-dlp : version du jour écartée, celle de 5 j retenue", code == 0 and "retenue : %s" % plus_neuve1 in out and "trop jeune" in out
         and "construirait media-trailers:yt-%s" % plus_neuve1 in out)
code, out = maj({VERSION_INSTALLEE: 30, plus_neuve1: 1})
verifier("yt-dlp : seule une version de 1 j plus récente : rien ne change, code 0", code == 0 and "à jour" in out and "construirait" not in out)
code, out = maj({plus_neuve1: 1}, age_min=3)
verifier("yt-dlp : aucune version assez ancienne : rien ne change, code 0", code == 0 and "rien ne change" in out and "construirait" not in out)
code, out = maj({VERSION_INSTALLEE: 30, plus_neuve1: (10, True), plus_neuve2: 1})
verifier("yt-dlp : version retirée (yanked) jamais prise", code == 0 and "construirait" not in out)
code, out = maj({"%d.1.1" % (int(a) - 1): 400, VERSION_INSTALLEE: 30})
verifier("yt-dlp : jamais de retour à une version plus ancienne", code == 0 and "à jour" in out and "construirait" not in out)
code, out = maj({"%d.1.1" % (int(a) - 1): 400, VERSION_INSTALLEE: 1, plus_neuve1: 0}, forcer=True)
verifier("yt-dlp : --forcer reconstruit l'installée, jamais une plus ancienne ni une trop jeune",
         code == 0 and "construirait media-trailers:yt-%s" % VERSION_INSTALLEE in out)
code, out = maj({plus_neuve1: 1}, forcer=True)
verifier("yt-dlp : --forcer sans version assez ancienne : reconstruit l'installée", code == 0 and "construirait media-trailers:yt-%s" % VERSION_INSTALLEE in out)
code, out = maj({VERSION_INSTALLEE: 30, plus_neuve1: 2}, age_min=1)
verifier("yt-dlp : réglage du délai (1 j) respecté", code == 0 and "construirait media-trailers:yt-%s" % plus_neuve1 in out)

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
