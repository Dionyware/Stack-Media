#!/usr/bin/env python3
"""Remédiation 27/12/2026 (défaut 3 [P2], matrice de la remédiation) : retirer une saison ou un épisode encore en attente d'une série demandée.
Essai HORS LIGNE : le vrai serveur de l'application tourne dans ce processus sur 127.0.0.1, la médiathèque (Sonarr) est une doublure qui note
chaque écriture. Aucune requête vers la vraie page, la box, la TV, les indexeurs ou le débrideur ; aucun fichier réel lu ni touché.
Usage : python3 -I pwa-annulation-partielle-20261227-tests.py [DOSSIER_APP]"""
import base64, copy, json, os, sys, tempfile, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

A = [a for a in sys.argv[1:] if a != "--app"]
ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(A[0] if A else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
D = tempfile.mkdtemp(prefix="pwa-annul-")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:600]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


# ---------------------------------------------------------------- doublure de la médiathèque
SID, TMDB = 5, 4242
BIB = D + "/data/library"


def etat_initial():
    eps = [  # saison 1 : tout est là ; saison 2 : E1 là, E2 et E3 attendus ; saison 3 : rien n'est là, E1 et E2 attendus (pack en cours)
        {"id": 101, "seasonNumber": 1, "episodeNumber": 1, "hasFile": True, "monitored": True, "airDate": "2025-01-01"},
        {"id": 201, "seasonNumber": 2, "episodeNumber": 1, "hasFile": True, "monitored": True, "airDate": "2026-01-01"},
        {"id": 202, "seasonNumber": 2, "episodeNumber": 2, "hasFile": False, "monitored": True, "airDate": "2026-01-08"},
        {"id": 203, "seasonNumber": 2, "episodeNumber": 3, "hasFile": False, "monitored": True, "airDate": "2099-01-15"},
        {"id": 301, "seasonNumber": 3, "episodeNumber": 1, "hasFile": False, "monitored": True, "airDate": "2026-06-01"},
        {"id": 302, "seasonNumber": 3, "episodeNumber": 2, "hasFile": False, "monitored": True, "airDate": "2026-06-08"},
        {"id": 303, "seasonNumber": 3, "episodeNumber": 3, "hasFile": False, "monitored": False, "airDate": "2026-06-15"}]
    serie = {"id": SID, "tmdbId": TMDB, "tvdbId": 9, "title": "Série d'essai", "year": 2025, "path": BIB + "/tv/Serie d'essai", "monitored": True,
             "statistics": {"episodeFileCount": 2}, "seasons": [{"seasonNumber": n, "monitored": True} for n in (1, 2, 3)]}
    file_ = [{"id": 900, "seriesId": SID, "episodeId": 202, "downloadId": "DL-A"},          # téléchargement de S2E2 seul
             {"id": 901, "seriesId": SID, "episodeId": 301, "downloadId": "DL-B"},          # pack S3E1 + S3E2
             {"id": 902, "seriesId": SID, "episodeId": 302, "downloadId": "DL-B"}]
    return {"eps": eps, "serie": serie, "file": file_}


ETAT = etat_initial()
ECRITS = []
VERROU = threading.Lock()


def repondre(h, d, code=200):
    b = json.dumps(d).encode()
    h.send_response(code)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Length", str(len(b)))
    h.end_headers()
    h.wfile.write(b)


class Arr(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def rep(self):
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n).decode("utf-8", "replace") if n else ""
        ch = self.path.split("?")[0]
        with VERROU:
            if self.command != "GET":
                ECRITS.append((self.command, self.path, corps))
            if self.command == "GET":
                if ch == "/api/v3/series":
                    return repondre(self, [ETAT["serie"]])
                if ch == "/api/v3/series/%d" % SID:
                    return repondre(self, copy.deepcopy(ETAT["serie"]))
                if ch == "/api/v3/episode" and "seriesId=%d" % SID in self.path:
                    return repondre(self, ETAT["eps"])
                if ch == "/api/v3/queue":
                    return repondre(self, {"records": ETAT["file"]})
                return repondre(self, [])
            if self.command == "PUT" and ch == "/api/v3/episode/monitor":
                c = json.loads(corps)
                for e in ETAT["eps"]:
                    if e["id"] in c["episodeIds"]:
                        e["monitored"] = c["monitored"]
                return repondre(self, [])
            if self.command == "PUT" and ch == "/api/v3/series/%d" % SID:
                ETAT["serie"] = json.loads(corps)
                return repondre(self, ETAT["serie"])
            if self.command == "DELETE" and ch.startswith("/api/v3/queue/"):
                q = int(ch.rsplit("/", 1)[1])
                dl = next((x["downloadId"] for x in ETAT["file"] if x["id"] == q), None)
                ETAT["file"] = [x for x in ETAT["file"] if x["downloadId"] != dl]
                return repondre(self, {})
            return repondre(self, {})
    do_GET = do_POST = do_PUT = do_DELETE = rep


def servir(H):
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


def appel(chemin, corps, enfants=False, essai=False, api=False):
    e = {"Host": "127.0.0.1:8080", "Content-Type": "application/json", "Origin": "http://127.0.0.1:8080", "X-Requested-With": "demandes"}
    e["Authorization"] = ("Bearer " + "j" * 40) if api else "Basic " + base64.b64encode(b"essai:essai-mdp").decode()
    if api:
        e["X-Api-Token"] = "j" * 40
    if enfants:
        e["Cookie"] = "dprofil=" + serveur.cookie_enfants()
    if essai:
        e["X-Essai-Navigateur"] = "1"
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT[0], chemin), data=json.dumps(corps).encode(), headers=e)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.status, json.loads(f.read() or b"null")
    except urllib.error.HTTPError as x:
        return x.code, x.read()[:200]


def ecrits_medias():
    return [x for x in ECRITS if "/api/v3/" in x[1] and not x[1].startswith("/api/v3/command")]


def remettre():
    global ETAT
    with VERROU:
        ETAT = etat_initial()
        ECRITS.clear()


try:
    P_ARR = servir(Arr)
    F, d = "http://127.0.0.1:%d" % P_ARR, D + "/data"
    os.makedirs(BIB + "/tv", exist_ok=True)
    for k in list(os.environ):
        if k.endswith(("_URL", "_TOKEN", "_KEY", "_PASSWORD")):
            os.environ.pop(k)
    os.environ.update({"DEMANDES_SECRET": "s" * 40, "DEMANDES_API_TOKEN": "j" * 40, "DEMANDES_WEBHOOK_PASSWORD": "w" * 20, "MEDIA_WEB_USER": "essai", "MEDIA_WEB_PASSWORD": "essai-mdp", "RADARR_API_KEY": "x", "SONARR_API_KEY": "x",
                       "DEMANDES_ETAT": d + "/etat.db", "DISPO_ETAT": d + "/dispo.db", "GOUTS_ETAT": d + "/gouts.db", "GOUTS_REGLAGES": d + "/gouts-reglages.json", "GARDER_DIR": d + "/rapatriement", "REPERES_DATA": d, "NOTES_DB": d + "/notes.db",
                       "MOBILE_DATA": d + "/mobile", "SEANCE_DIR": d, "BIBLIOTHEQUE": BIB, "FONCTIONS_DOSSIER": d + "/fonctions", "SERIES_RELEVE": d + "/qualite/series-releve.json", "PROFILS_DIR": d + "/profils",
                       "KODI_HOTES": "127.0.0.1", "KODI_PORT": "9", "ASSISTANT_SOCK": D + "/non.sock", "TLS_CRT": D + "/non", "TLS_KEY": D + "/non", "BOX_ABSENTE": d + "/box-absente.json", "BOX_REVEIL": d + "/box-reveil.json",
                       "BIBLIO_FOND": "0", "SERIES_TELE_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99", "DISPO_RECH_FOND": "0"})
    for k in ("RADARR", "SONARR", "OMBI", "PROWLARR", "STREAM", "TRAILERS", "MOBILE_FLUX", "NTFY", "ALLDEBRID"):
        os.environ[k + "_URL"] = F
    sys.path.insert(0, APP)
    sys.dont_write_bytecode = True
    import serveur
    PORT, vrai = [0], ThreadingHTTPServer

    def lance(a, H):
        s = vrai(("127.0.0.1", 0), H)
        PORT[0] = s.server_address[1]
        return s
    serveur.ThreadingHTTPServer = lance
    __import__("signal").signal = lambda *a: None
    threading.Thread(target=serveur.main, daemon=True).start()
    for _ in range(100):
        if PORT[0]:
            break
        time.sleep(0.1)
    time.sleep(1.0)

    print("== saison 2 : un épisode déjà là, deux attendus")
    remettre()
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "profil": "parent"})
    W = ecrits_medias()
    verifier("réponse ok", c == 200 and isinstance(r, dict) and r.get("ok") is True, (c, r))
    verifier("message en mots simples : ce qui est là reste", isinstance(r, dict) and "Ce qui est déjà là reste" in (r.get("message") or "") and "saison 2" in (r.get("message") or ""), r)
    mon = [json.loads(x[2]) for x in W if x[0] == "PUT" and x[1].startswith("/api/v3/episode/monitor")]
    verifier("suivi arrêté pour S2E2 et S2E3 seulement", mon == [{"episodeIds": [202, 203], "monitored": False}], W)
    verifier("téléchargement de S2E2 seul retiré (sans liste noire)", [x[1] for x in W if x[0] == "DELETE"] == ["/api/v3/queue/900?removeFromClient=true&blocklist=false"], W)
    verifier("aucune suppression de série ni de fichier", not any(("/series/" in x[1] and x[0] == "DELETE") or "episodefile" in x[1] or "deleteFiles=true" in x[1] for x in W), W)
    verifier("la saison reste suivie (elle a un fichier)", not any(x[0] == "PUT" and x[1].startswith("/api/v3/series/") for x in W), W)
    verifier("S2E1 (déjà là) toujours suivi", next(e for e in ETAT["eps"] if e["id"] == 201)["monitored"] is True)

    print("== épisode S3E1 dans un pack qui contient aussi S3E2")
    remettre()
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 3, "episode": 1, "profil": "parent"})
    W = ecrits_medias()
    verifier("réponse ok", isinstance(r, dict) and r.get("ok") is True, (c, r))
    verifier("suivi arrêté pour S3E1 seul", [json.loads(x[2]) for x in W if x[1].startswith("/api/v3/episode/monitor")] == [{"episodeIds": [301], "monitored": False}], W)
    verifier("le pack (S3E2 aussi) n'est pas retiré", not any(x[0] == "DELETE" for x in W), W)
    verifier("la saison reste suivie pour un seul épisode", not any(x[1].startswith("/api/v3/series/") for x in W), W)

    print("== saison 3 entière : rien n'est là")
    remettre()
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 3, "profil": "parent"})
    W = ecrits_medias()
    verifier("réponse ok", isinstance(r, dict) and r.get("ok") is True, (c, r))
    verifier("suivi arrêté pour S3E1 et S3E2 (S3E3 déjà non suivi)", [json.loads(x[2]) for x in W if x[1].startswith("/api/v3/episode/monitor")] == [{"episodeIds": [301, 302], "monitored": False}], W)
    verifier("le pack S3 est retiré une seule fois", [x[1] for x in W if x[0] == "DELETE"] == ["/api/v3/queue/901?removeFromClient=true&blocklist=false"], W)
    verifier("la saison 3 n'est plus suivie, les autres oui", [s["monitored"] for s in ETAT["serie"]["seasons"]] == [True, True, False], ETAT["serie"]["seasons"])
    verifier("la série elle-même reste suivie", ETAT["serie"]["monitored"] is True)

    print("== essai (en-tête X-Essai-Navigateur) : simulé")
    remettre()
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "profil": "parent"}, essai=True)
    verifier("réponse ok et marquée essai", isinstance(r, dict) and r.get("ok") is True and r.get("essai") is True and "rien n'a été changé" in r.get("message", ""), r)
    verifier("aucune écriture vers la médiathèque", ecrits_medias() == [], ecrits_medias())

    print("== profil Enfants : pas d'annulation")
    remettre()
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "profil": "enfants"})
    verifier("refusé (profil déclaré)", isinstance(r, dict) and r.get("ok") is False and "Enfants" in r.get("message", ""), r)
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "profil": "parent"}, enfants=True)
    verifier("refusé (navigateur verrouillé en Enfants)", isinstance(r, dict) and r.get("ok") is False and "Enfants" in r.get("message", ""), r)
    verifier("aucune écriture", ecrits_medias() == [], ecrits_medias())

    print("== refus")
    remettre()
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "episode": 1, "profil": "parent"})
    verifier("épisode déjà là : refusé, rien n'est touché", isinstance(r, dict) and r.get("ok") is False and "déjà là" in r.get("message", "") and ecrits_medias() == [], (r, ecrits_medias()))
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 1, "profil": "parent"})
    verifier("saison complète : rien en attente, refusé", isinstance(r, dict) and r.get("ok") is False and "Rien n'est en attente" in r.get("message", "") and ecrits_medias() == [], (r, ecrits_medias()))
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": "x", "profil": "parent"})
    verifier("saison illisible : 400", c == 400 and ecrits_medias() == [], (c, r))
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "id": SID, "profil": "parent"})
    verifier("annulation entière inchangée : série avec des fichiers refusée", isinstance(r, dict) and r.get("ok") is False and "Supprimer" in r.get("message", "") and ecrits_medias() == [], (r, ecrits_medias()))
    ETAT["serie"]["path"] = D + "/data/trident/series/Serie"
    c, r = appel("/w/action", {"action": "annuler", "type": "tv", "tmdb": TMDB, "saison": 2, "profil": "parent"})
    verifier("série gardée sur le disque de la maison : refusé", isinstance(r, dict) and r.get("ok") is False and ecrits_medias() == [], (r, ecrits_medias()))

    print("== route de la box (/api/annuler, jeton)")
    remettre()
    c, r = appel("/api/annuler", {"type": "tv", "tmdb_id": TMDB, "saison": 2, "episode": 2}, api=True, essai=True)
    verifier("simulée sous l'en-tête d'essai", c == 200 and isinstance(r, dict) and r.get("ok") is True and ecrits_medias() == [], (c, r, ecrits_medias()))
    c, r = appel("/api/annuler", {"type": "tv", "tmdb_id": TMDB, "saison": 2, "episode": 2}, api=True)
    verifier("épisode S2E2 retiré", isinstance(r, dict) and r.get("ok") is True and [json.loads(x[2]) for x in ecrits_medias() if "episode/monitor" in x[1]] == [{"episodeIds": [202], "monitored": False}], (r, ecrits_medias()))

    print("== page (options.js)")
    js = open(APP + "/options.js", encoding="utf-8").read()
    verifier("bouton par épisode attendu", 'data-o="retirer-ep"' in js and "Ne plus attendre l'épisode" in js)
    verifier("bouton par saison", 'data-o="retirer-saison"' in js and "Ne plus attendre la saison" in js)
    verifier("confirmation en mots simples (feuille avec « Annuler »)", 'confirmerFeuille("Ne plus attendre"' in js and "Ce qui est déjà là reste." in js)
    verifier("profil Enfants : aucun bouton", "sansRetrait()" in js and 'profil==="enfants"' in js)
finally:
    print("%d ok, %d échec(s)" % (OK, KO))
    sys.exit(1 if KO else 0)
