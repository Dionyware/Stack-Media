#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fiches-cache-test (perf-chaine, 28/12/2026) : la fiche s'ouvre sans attendre TMDb, et une box injoignable ne bloque plus la page. HORS LIGNE.

Le vrai serveur de la page tourne sur la boucle locale avec de faux services : Ombi lent (300 ms la fiche, 120 ms les plateformes),
Radarr, Sonarr, et un Kodi qui accepte la connexion sans jamais répondre. Titres inventés.
usage : fiches-cache-test.py [--app DOSSIER]    --mesurer : n'affiche que les temps (sert aussi sur une version d'avant)"""
import argparse, http.client, json, os, signal, socket, sqlite3, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
A = argparse.ArgumentParser()
A.add_argument("--app", default=os.path.join(ICI, "..", "..", "config", "demandes", "app"))
A.add_argument("--mesurer", action="store_true")
ARGS = A.parse_args()
APP = os.path.realpath(ARGS.app)
PORT_SRV, LENT_FICHE, LENT_FLUX = 8080, 0.30, 0.12
KO, OK = [], [0]
PANNE, APPELS = {"ombi": False, "flux": False}, []
TAGLINE = {"v": "Accroche un"}


def verif(nom, cond, detail=""):
    if cond:
        OK[0] += 1
    else:
        KO.append(nom)
    print("  %s %s%s" % ("ok   " if cond else "ROUGE", nom, "" if cond else " : %s" % (detail,)), flush=True)


def film(n):
    return {"id": n, "title": "Film Essai %d" % n, "originalTitle": "Essai %d" % n, "originalLanguage": "en", "genres": [{"name": "Action"}], "tagline": TAGLINE["v"],
            "overview": "x" * 900, "runtime": 101, "releaseDate": "2001-02-03", "status": "Released", "voteAverage": 7.1, "voteCount": 900, "popularity": 12,
            "belongsToCollection": {"id": 5, "name": "Saga Essai"}, "imdbId": "tt0000001", "posterPath": "/a.jpg", "backdropPath": "/b.jpg",
            "credits": {"cast": [{"name": "Acteur %d" % i, "character": "Rôle %d" % i, "profile": "z" * 50} for i in range(40)],
                        "crew": [{"name": "Technicien", "job": "Editor"}, {"name": "Réalisatrice", "job": "Director"}]},
            "videos": {"results": [{"site": "YouTube", "key": "AAAAAAAAAAA", "name": "Trailer", "type": "Trailer", "iso_639_1": "en"},
                                   {"site": "YouTube", "key": "BBBBBBBBBBB", "name": "Bande-annonce VF", "type": "Trailer", "iso_639_1": "fr"},
                                   {"site": "Vimeo", "key": "CCCCCCCCCCC", "type": "Trailer", "iso_639_1": "fr"}]},
            "releaseDates": {"results": [{"isoCode": "FR", "releaseDate": [{"releaseDate": "2001-03-01T00:00:00Z", "type": 3, "certification": "12"}]}]}}


def serie(n):
    return {"id": n, "title": "Série Essai %d" % n, "tagline": TAGLINE["v"], "overview": "y" * 900, "runtime": 48, "status": "Ended", "firstAired": "2003-01-01",
            "certification": "TV-PG", "genres": [{"name": "Drama"}], "network": {"name": "Chaîne Essai"}, "trailer": "https://www.youtube.com/watch?v=DDDDDDDDDDD",
            "cast": [{"person": "Actrice %d" % i, "character": "Rôle %d" % i} for i in range(30)],
            "seasonRequests": [{"seasonNumber": i, "episodes": [{"episodeNumber": 1}] * 10} for i in range(0, 4)]}


class Faux(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def rep(self, code, d):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        try:
            self.wfile.write(b)
        except OSError:                             # page arrêtée pendant une relecture d'arrière-plan
            pass

    def tout(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        p = self.path.split("?")[0]
        if p == "/api/v1/token":
            return self.rep(200, {"access_token": "x"})
        if p.startswith("/api/v2/Search/"):
            APPELS.append(p)
            if PANNE["ombi"] or (PANNE["flux"] and "/stream/" in p):
                return self.rep(503, {})
            fin = p.rsplit("/", 1)[1]
            if "/stream/" in p:
                time.sleep(LENT_FLUX)
                return self.rep(200, [{"streamingProvider": "Plateforme B", "order": 2, "logo": "/l.png"}, {"streamingProvider": "Plateforme A", "order": 1}])
            if p.startswith("/api/v2/Search/multi/"):
                return self.rep(200, [{"mediaType": "movie", "id": str(700 + i), "title": "Zed Essai %d (2001)" % i} for i in range(5)])
            if "/collection/" in p or not fin.isdigit():
                return self.rep(200, [])
            time.sleep(LENT_FICHE)
            if fin == "999":
                return self.rep(200, {})
            return self.rep(200, serie(int(fin)) if "/tv/" in p else film(int(fin)))
        if p == "/api/v3/movie":
            return self.rep(200, [{"id": 1, "tmdbId": 501, "title": "Film Essai 501", "year": 2001, "hasFile": True, "monitored": True, "path": "/data/library/movies/f"}])
        if p == "/api/v3/series":
            return self.rep(200, [{"id": 2, "tmdbId": 601, "tvdbId": 1, "title": "Série Essai 601", "statistics": {"episodeFileCount": 3, "episodeCount": 3}, "monitored": True,
                                   "path": "/data/library/tv/s", "seasons": []}])
        if p == "/api/v3/series/lookup":
            time.sleep(0.04)
            return self.rep(200, [{"title": "Série Essai", "originalLanguage": {"name": "English"}, "year": 2003, "firstAired": "2003-01-01", "genres": ["Drama"], "tvdbId": 1}])
        return self.rep(200, {"records": []} if p == "/api/v3/queue" else [])

    do_GET = do_POST = do_PUT = tout


def faux(port, gestionnaire):
    s = ThreadingHTTPServer(("127.0.0.1", port), gestionnaire)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


def kodi_muet():
    """Accepte la connexion, ne répond jamais : ce que voit la page quand la box est bloquée ou coupée."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(64)
    gardees = []

    def boucle():
        while True:
            gardees.append(s.accept()[0])
    threading.Thread(target=boucle, daemon=True).start()
    return s.getsockname()[1]


class Page:
    def __init__(self, data, arr, kodi, **plus):
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "TZ")}
        u = "http://127.0.0.1:%d" % arr
        for sous in ("mobile", "rapatriement", "library/movies", "library/tv", "seance"):
            os.makedirs(os.path.join(data, sous), exist_ok=True)
        env.update({"DEMANDES_SECRET": "s" * 40, "DEMANDES_API_TOKEN": "j" * 40, "DEMANDES_WEBHOOK_USER": "a", "DEMANDES_WEBHOOK_PASSWORD": "b" * 40, "MEDIA_WEB_USER": "e", "MEDIA_WEB_PASSWORD": "e",
                    "DEMANDES_ETAT": data + "/etat.db", "DISPO_ETAT": data + "/dispo.db", "DISPO_SOURCES_ACCUEIL": data + "/sa.json", "GOUTS_ETAT": data + "/gouts.db",
                    "GOUTS_REGLAGES": data + "/gr.json", "GARDER_DIR": data + "/rapatriement", "REPERES_DATA": data, "NOTES_DB": data + "/notes.db", "MOBILE_DATA": data + "/mobile",
                    "SEANCE_DIR": data + "/seance", "BIBLIOTHEQUE": data + "/library", "RADARR_URL": u, "RADARR_API_KEY": "x", "SONARR_URL": u, "SONARR_API_KEY": "x", "OMBI_URL": u,
                    "PROWLARR_URL": u, "PROWLARR_API_KEY": "x", "STREAM_URL": u, "STREAM_API_TOKEN": "x", "TRAILERS_URL": u, "TRAILERS_TOKEN": "x", "MOBILE_FLUX_URL": u, "MOBILE_TOKEN": "x",
                    "NTFY_URL": u, "ALLDEBRID_URL": u, "ALLDEBRID_API_KEY": "x", "KODI_HOTES": "127.0.0.1", "KODI_PORT": str(kodi), "ASSISTANT_SOCK": data + "/absent.sock",
                    "TLS_CRT": data + "/absent.crt", "TLS_KEY": data + "/absent.key", "BOX_ABSENTE": data + "/box-absente.json", "BIBLIO_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99",
                    "DISPO_RECH_FOND": "0", "PORTAIL_OMBI_DISPO": "0", "PYTHONDONTWRITEBYTECODE": "1", "FICHES_DEPART": "3600"})
        env.update(plus)
        self.journal = open(data + "/journal.log", "a+")
        self.p = subprocess.Popen([sys.executable, "-I", APP + "/serveur.py"], env=env, stdout=self.journal, stderr=subprocess.STDOUT, cwd=data)
        for _ in range(300):
            try:
                socket.create_connection(("127.0.0.1", PORT_SRV), timeout=0.2).close()
                return
            except OSError:
                if self.p.poll() is not None:
                    break
                time.sleep(0.1)
        self.journal.seek(0)
        raise SystemExit("la page à l'essai n'a pas démarré :\n" + self.journal.read()[-3000:])

    def arreter(self):
        self.p.send_signal(signal.SIGTERM)
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.journal.close()


def get(chemin):
    """-> (statut, objet, millisecondes)."""
    c = http.client.HTTPConnection("127.0.0.1", PORT_SRV, timeout=90)
    t = time.perf_counter()
    c.request("GET", chemin, headers={"Host": "127.0.0.1:8080", "X-Essai-Navigateur": "1"})
    r = c.getresponse()
    b = r.read()
    c.close()
    return r.status, json.loads(b or b"null"), (time.perf_counter() - t) * 1000


def fiche(genre, n):
    return get("/w/fiche?type=%s&tmdb=%d" % (genre, n))


def vieillir(data, cle, jours):
    """La copie, la méta et les dates d'un titre datent d'il y a « jours » jours."""
    t = int(time.time() - jours * 86400)
    with sqlite3.connect(data + "/dispo.db", timeout=20) as c:
        c.execute("UPDATE meta SET maj=? WHERE cle=?", (t, cle))
        c.execute("UPDATE meta SET maj=?, json=json_set(json, '$._maj', ?) WHERE cle=?", (t, t, "fiche:" + cle))


def ligne(data, cle):
    with sqlite3.connect(data + "/dispo.db", timeout=20) as c:
        r = c.execute("SELECT maj, json, length(json) FROM meta WHERE cle=?", (cle,)).fetchone()
    return r and (r[0], json.loads(r[1]), r[2])


def attendre(f, s=15):
    fin = time.time() + s
    while time.time() < fin:
        if f():
            return True
        time.sleep(0.05)
    return False


def mesurer(d, arr, kodi_ok, muet):
    L = []
    p = Page(d + "/m", arr, kodi_ok)
    L.append(("film, toute première ouverture", fiche("movie", 501)[2]))
    L.append(("série, toute première ouverture", fiche("tv", 601)[2]))
    p.arreter()
    p = Page(d + "/m", arr, kodi_ok)
    L.append(("film, après un redémarrage", fiche("movie", 501)[2]))
    L.append(("série, après un redémarrage", fiche("tv", 601)[2]))
    p.arreter()
    vieillir(d + "/m", "movie:501", 2), vieillir(d + "/m", "tv:601", 2)
    p = Page(d + "/m", arr, kodi_ok)
    L.append(("film, copie de deux jours", fiche("movie", 501)[2]))
    L.append(("série, copie de deux jours", fiche("tv", 601)[2]))
    p.arreter()
    p = Page(d + "/m", arr, muet)
    L.append(("recherche, box muette, 1re", get("/w/chercher?q=zed")[2]))
    L.append(("recherche, box muette, 2e", get("/w/chercher?q=zed")[2]))
    p.arreter()
    for nom, ms in L:
        print("  %-34s %7.0f ms" % (nom, ms))


def essais(d, arr, kodi_ok, muet):
    data = d + "/data"
    print("copie sur le disque")
    p = Page(data, arr, kodi_ok)
    st, f1, ms0 = fiche("movie", 501)
    verif("première ouverture : fiche complète", st == 200 and f1.get("tagline") == "Accroche un" and len(f1.get("casting") or []) == 8 and f1.get("realisation") == ["Réalisatrice"]
          and f1.get("duree") and f1.get("saga") == "Saga Essai" and f1.get("youtube") == "BBBBBBBBBBB" and f1.get("certif") == "12", f1)
    verif("plateformes dans l'ordre", [x["nom"] for x in f1.get("plateformes") or []] == ["Plateforme A", "Plateforme B"], f1.get("plateformes"))
    verif("première ouverture : fiche et plateformes en même temps", ms0 < 1000 * (2 * LENT_FICHE + LENT_FLUX) + 400, ms0)
    st, s1, _ = fiche("tv", 601)
    verif("série : complète", st == 200 and s1.get("saisons") == 3 and s1.get("chaine") == "Chaîne Essai" and s1.get("youtube") == "DDDDDDDDDDD" and s1.get("casting")[0]["nom"] == "Actrice 0", s1)
    l = ligne(data, "fiche:movie:501")
    verif("copie courte (moins de 4 Ko)", l and l[2] < 4096, l and l[2])
    verif("film possédé : copie admise 30 jours", l and l[1].get("_max") == 30 * 86400, l and l[1].get("_max"))
    verif("titre non possédé : 7 jours", fiche("movie", 502)[0] == 200 and ligne(data, "fiche:movie:502")[1].get("_max") == 7 * 86400)
    verif("classification et dates rangées avec la même réponse", ligne(data, "cert2:movie:501")[1] == {"c": "fr:12"} and ligne(data, "sorties:movie:501") is not None)
    fiche("movie", 999)
    verif("titre vide à la source : jamais gardé", ligne(data, "fiche:movie:999") is None)
    p.arreter()

    print("après un redémarrage")
    p = Page(data, arr, kodi_ok)
    n = len(APPELS)
    st, f2, ms = fiche("movie", 501)
    st2, s2, ms2 = fiche("tv", 601)
    verif("film et série servis sans attendre la source", ms < 150 and ms2 < 150 and len(APPELS) == n, (ms, ms2, APPELS[n:]))
    verif("même contenu qu'avant", f2 == f1 and s2 == s1, [k for k in f1 if f1.get(k) != f2.get(k)] + [k for k in s1 if s1.get(k) != s2.get(k)])
    p.arreter()

    print("copie périmée")
    vieillir(data, "movie:501", 3), vieillir(data, "tv:601", 3)
    TAGLINE["v"] = "Accroche deux"
    p = Page(data, arr, kodi_ok)
    ms = fiche("tv", 601)[2]
    verif("série servie tout de suite", ms < 150, ms)
    st, f3, ms = fiche("movie", 501)
    verif("servie tout de suite", ms < 150 and f3.get("tagline") == "Accroche un", (ms, f3.get("tagline")))
    verif("relue en arrière-plan, sans autre geste", attendre(lambda: ligne(data, "fiche:movie:501")[1]["detail"]["tagline"] == "Accroche deux"))
    verif("la méta est relue aussi", attendre(lambda: time.time() - ligne(data, "movie:501")[0] < 60))
    verif("l'ouverture suivante montre le nouveau contenu", fiche("movie", 501)[1].get("tagline") == "Accroche deux")
    vieillir(data, "movie:501", 31)
    TAGLINE["v"] = "Accroche trois"
    verif("trop vieille : lue en direct", fiche("movie", 501)[1].get("tagline") == "Accroche trois")
    vieillir(data, "movie:501", 3)
    PANNE["ombi"] = True
    st, f4, ms = fiche("movie", 501)
    time.sleep(0.5)
    verif("source en panne : la copie sert encore, et reste", st == 200 and f4.get("tagline") == "Accroche trois" and ligne(data, "fiche:movie:501") is not None, (st, f4))
    verif("source en panne, titre inconnu : erreur propre", fiche("movie", 503)[0] == 502)
    PANNE["ombi"] = False
    PANNE["flux"] = True
    st, f5, _ = fiche("movie", 504)
    verif("plateformes en panne : fiche affichée, copie non gardée", st == 200 and f5.get("plateformes") == [] and ligne(data, "fiche:movie:504") is None, f5)
    PANNE["flux"] = False
    p.arreter()

    print("préparation automatique")
    neuf = d + "/neuf"
    p = Page(neuf, arr, kodi_ok, FICHES_DEPART="0.5", FICHES_RYTHME="0.05", FICHES_PASSE="1")
    verif("titres de la médiathèque préparés sans ouverture", attendre(lambda: ligne(neuf, "fiche:movie:501") and ligne(neuf, "fiche:tv:601"), 30))
    st, f6, ms = fiche("movie", 501)
    verif("première ouverture immédiate", st == 200 and ms < 150 and f6.get("casting"), ms)
    attendre(lambda: False, 1.5)
    n = len([a for a in APPELS if a.endswith("/501")])
    attendre(lambda: False, 2.5)
    verif("rien n'est relu tant que la copie est jeune", len([a for a in APPELS if a.endswith("/501")]) == n)
    vieillir(neuf, "movie:501", 25)
    verif("refaite avant son âge maximal", attendre(lambda: time.time() - ligne(neuf, "fiche:movie:501")[0] < 60))
    p.arreter()
    p = Page(d + "/coupe", arr, kodi_ok, FICHES_FOND="0")
    fiche("movie", 501)
    p.arreter()
    vieillir(d + "/coupe", "movie:501", 3)
    TAGLINE["v"] = "Accroche quatre"
    p = Page(d + "/coupe", arr, kodi_ok, FICHES_FOND="0")
    verif("FICHES_FOND=0 : une copie périmée n'est jamais servie", fiche("movie", 501)[1].get("tagline") == "Accroche quatre")
    p.arreter()

    print("box qui ne répond pas")
    p = Page(d + "/box", arr, muet)
    get("/w/chercher?q=zed")                      # tout premier essai : la page ne sait encore rien
    code = "import sys,time; sys.path.insert(0,%r); import dispo as D; import threading\n" % APP + """
D.log=lambda m: None
N=[0]
def lent(): N[0]+=1; time.sleep(.5); raise D.Erreur('muet')
D._C['k']=(time.time()-400,{'7'})
t=time.time(); r=[D.memo('k',300,lent,86400) for _ in range(20)]; ms=time.time()-t
time.sleep(.9); r.append(D.memo('k',300,lent,86400))
assert r==[{'7'}]*21 and ms<.2 and N[0]==1,(ms,N)
D._C['k']=(time.time()-400,{'7'}); D.memo('k',300,lambda:{'8'},86400); time.sleep(.2); assert D.memo('k',300,lent,86400)=={'8'}
D._C['k']=(time.time()-90000,{'7'}); assert D.memo('k',300,lambda:{'9'},86400)=={'9'}
"""
    r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    verif("liste d'avant servie, une seule relecture à la fois, un nouvel essai par minute, un jour au plus", r.returncode == 0, r.stderr[-400:])
    ms = get("/w/chercher?q=zed")[2]
    verif("recherche suivante sans attente", ms < 300, ms)
    p.arreter()


def main():
    arr = faux(0, Faux)
    muet = kodi_muet()

    class Kodi(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            b = b'{"jsonrpc":"2.0","id":1,"result":{}}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    kodi_ok = faux(0, Kodi)
    with tempfile.TemporaryDirectory(prefix="fiches-cache-") as d:
        (mesurer if ARGS.mesurer else essais)(d, arr, kodi_ok, muet)
    if not ARGS.mesurer:
        print("%d contrôle(s) vert(s), %d rouge(s)%s" % (OK[0], len(KO), " : " + ", ".join(KO) if KO else ""))
        sys.exit(1 if KO else 0)


if __name__ == "__main__":
    main()
