#!/usr/bin/env python3
"""26/12/2026 (demande jmorin) : arrivée en cours sur la fiche, par film, saison et épisode, en direct (/w/progression, progression.py + progression.js).
Essai HORS LIGNE sur un dossier temporaire : file d'attente simulée, aucune requête, aucune donnée réelle, rien n'est écrit hors du dossier temporaire.
Cas : film à 42 %, série avec trois épisodes de la saison 2 dans la file (un en route, un au rangement, un bloqué), saison complète en un seul
téléchargement, file vide, file abîmée, file illisible (panne), profil Enfants, mots de tous les jours (aucun nom de fichier, de groupe, de logiciel),
branchement (route, fichier servi, page, cache), comportement de la page (sondage arrêté, écriture seulement si le contenu change).
Usage : python3 -I pwa-progression-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys, tempfile, types

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire_app(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


D = tempfile.mkdtemp(prefix="pwa-progression-")
F = D + "/fonctions"
os.makedirs(F + "/fiches")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F)
sys.path.insert(0, APP)
sys.dont_write_bytecode = True

# file simulée (champs réels de Radarr 7 / Sonarr 4 : une ligne par épisode ; un envoi « saison complète » = N lignes, même downloadId, taille du tout)
TECH = {"title": "Le.Film.2025.2160p.UHD.BluRay.REMUX.DV.HDR-GRPX", "downloadClient": "Decypharr", "indexer": "Torznab", "protocol": "torrent",
        "outputPath": "/data/downloads/Le.Film.mkv", "errorMessage": "Radarr: no files found are eligible for import"}
FILM = dict(TECH, id=1, movieId=10, size=10_000_000_000, sizeleft=5_800_000_000, status="downloading", trackedDownloadStatus="ok",
            trackedDownloadState="downloading", timeleft="00:12:00", downloadId="DLF")
S2 = [dict(TECH, id=11, seriesId=20, episodeId=201, seasonNumber=2, size=2_000, sizeleft=1_400, status="downloading", trackedDownloadState="downloading", timeleft="00:04:30", downloadId="A"),
      dict(TECH, id=12, seriesId=20, episodeId=202, seasonNumber=2, size=2_000, sizeleft=0, status="completed", trackedDownloadState="importPending", downloadId="B"),
      dict(TECH, id=13, seriesId=20, episodeId=203, seasonNumber=2, size=2_000, sizeleft=0, status="completed", trackedDownloadStatus="warning", trackedDownloadState="importBlocked", downloadId="C")]
PACK = [dict(TECH, id=100 + i, seriesId=21, episodeId=300 + i, seasonNumber=1, size=10_000, sizeleft=5_800, status="downloading", trackedDownloadState="downloading",
             timeleft="1.02:03:04", downloadId="PACK") for i in range(1, 11)]
FILE_TV = S2 + PACK + [dict(TECH, id=99, seriesId=777, episodeId=9, seasonNumber=1, size=1, sizeleft=1)]
T_FILM = {"id": 10, "tmdbId": 550, "hasFile": False, "title": "Le Film"}
T_SERIE = {"id": 20, "tmdbId": 1396, "title": "La Série", "seasons": [{"seasonNumber": 0, "statistics": {"episodeFileCount": 3, "episodeCount": 3}},
                                                                    {"seasonNumber": 1, "statistics": {"episodeFileCount": 7, "episodeCount": 7}},
                                                                    {"seasonNumber": 2, "statistics": {"episodeFileCount": 5, "episodeCount": 10}}]}
T_PACK = {"id": 21, "tmdbId": 4000, "title": "Le Pack", "seasons": [{"seasonNumber": 1, "statistics": {"episodeFileCount": 0, "episodeCount": 10}}]}

try:
    with open(F + "/fiches/index.json", "w", encoding="utf-8") as h:
        json.dump({"titres": [{"cle": "film-550", "titre": "Le Film", "enfants": False}, {"cle": "serie-4000", "titre": "Le Pack", "enfants": True}]}, h)
    import filtre_enfants as FE, progression as P
    sys.modules["portail"] = types.SimpleNamespace(exclu=lambda g, t, *n: False, ok_enfants=lambda g, t: t == 4000)

    # ---------------------------------------------------------------- calcul pur
    r = P.calcul("movie", T_FILM, [FILM, dict(FILM, movieId=11, id=2)])
    verifier("film à 42 % : étape, pourcentage, temps restant", r["actif"] and r["film"] == {"etape": "route", "pct": 42, "texte": "En route vers chez toi", "sous": "Encore environ 12 min"}, r)
    verifier("film en route : relire dans 6 s", r["dans_s"] == 6 and r["present"] is False)
    r = P.calcul("movie", dict(T_FILM, hasFile=True), [FILM])
    verifier("film déjà là, meilleure copie en route : la copie actuelle reste", r["film"]["sous"].endswith("Ta copie actuelle reste jusqu'à son arrivée.") and r["present"], r)
    for st, ts, attendu in (("delay", "downloading", "attente"), ("queued", "", "attente"), ("paused", "", "attente"), ("completed", "importPending", "import"),
                            ("completed", "importing", "import"), ("completed", "importBlocked", "bloque"), ("warning", "downloading", "bloque"),
                            ("failed", "failed", "bloque"), ("downloadClientUnavailable", "", "bloque"), ("downloading", "failedPending", "bloque"), ("downloading", "downloading", "route"), ("", "", "route")):
        verifier("étape « %s / %s » -> %s" % (st, ts, attendu), P.etape({"status": st, "trackedDownloadState": ts}) == attendu)
    r = P.calcul("movie", T_FILM, [dict(FILM, status="completed", trackedDownloadState="importPending")])
    verifier("film au rangement : 100 %, mots simples", r["film"]["etape"] == "import" and r["film"]["pct"] == 100 and r["film"]["texte"] == "Arrivé, rangement en cours", r)
    r = P.calcul("movie", T_FILM, [dict(FILM, sizeleft=0)])
    verifier("film en route à 0 octet restant : jamais 100 % avant le rangement", r["film"]["pct"] == 99, r)

    r = P.calcul("tv", T_SERIE, FILE_TV)
    s2 = r["saisons"]
    verifier("série : une seule saison dans la file (la 2)", [x["n"] for x in s2] == [2], s2)
    s2 = s2[0]
    verifier("saison 2 : 3 épisodes, en route d'abord, comptes justes", s2["etape"] == "route" and s2["compte"] == {"route": 1, "import": 1, "attente": 0, "bloque": 1} and s2["en_cours"] == 3, s2)
    verifier("saison 2 : pourcentage sur les trois envois (600 + 2 000 + 2 000 sur 6 000)", s2["pct"] == 76, s2)
    verifier("saison 2 : phrases de tous les jours", s2["texte"] == "Saison 2 · 1 épisode en route"
             and s2["sous"] == "5 épisodes sur 10 arrivés · 1 en rangement · 1 bloqué · encore environ 4 min", s2)
    eps = {e["eid"]: (e["s"], e["etape"], e["pct"], e["texte"]) for e in r["episodes"]}
    verifier("épisodes : un par ligne, étape et barre", eps == {201: (2, "route", 30, "En route"), 202: (2, "import", 100, "Rangement en cours"), 203: (2, "bloque", 100, "Bloqué")}, eps)
    verifier("série : statistiques par saison (spéciaux exclus)", r["stats"] == [{"n": 1, "arrives": 7, "total": 7}, {"n": 2, "arrives": 5, "total": 10}] and r["present"], r["stats"])
    verifier("série : relire dans 6 s", r["actif"] and r["dans_s"] == 6)

    r = P.calcul("tv", T_PACK, FILE_TV)
    p1 = r["saisons"][0]
    verifier("saison complète en un envoi : 10 épisodes, 42 % (compté une fois)", p1["pct"] == 42 and p1["en_cours"] == 10 and p1["texte"] == "Saison 1 · 10 épisodes en route", p1)
    verifier("saison complète : temps restant de plus d'un jour lisible", p1["sous"] == "Aucun épisode arrivé sur 10 · encore environ 26 h 03", p1["sous"])
    verifier("saison complète : chaque épisode à 42 %", len(r["episodes"]) == 10 and all(e["pct"] == 42 and e["texte"] == "En route" for e in r["episodes"]))

    for nom, f_ in (("file vide", []), ("file d'un autre titre", [dict(FILM, movieId=99)])):
        r = P.calcul("movie", T_FILM, f_)
        verifier(nom + " : rien en cours, la page s'arrête", r["actif"] is False and r["film"] is None and r["dans_s"] == 0, r)
    r = P.calcul("tv", T_SERIE, [])
    verifier("série, file vide : rien en cours, statistiques gardées", r["actif"] is False and r["saisons"] == [] and r["episodes"] == [] and r["dans_s"] == 0 and len(r["stats"]) == 2, r)
    verifier("titre inconnu : rien en cours", P.calcul("movie", None, [FILM])["actif"] is False)

    abimees = [None, 3, "x", {"records": []}, [None, 3, "x", []],
               [{"movieId": 10, "size": "x", "sizeleft": None, "status": 4, "trackedDownloadState": [], "timeleft": "demain"}],
               [{"movieId": 10, "size": -5, "sizeleft": 99}, {"movieId": 10, "size": float("nan"), "sizeleft": float("inf")}, {"movieId": 10, "size": True}],
               [{"seriesId": 20, "seasonNumber": "2", "episodeId": "201"}, {"seriesId": 20, "seasonNumber": None, "episodeId": True}, {"seriesId": 20, "seasonNumber": -1, "episodeId": -4}]]
    for i, f_ in enumerate(abimees):
        for g, t in (("movie", T_FILM), ("tv", T_SERIE)):
            try:
                r = P.calcul(g, t, f_)
                ok_ = r["ok"] is True and json.dumps(r, allow_nan=False) and all(0 <= x["pct"] <= 100 for x in ([r["film"]] if r["film"] else []) + r["saisons"] + r["episodes"])
            except Exception as e:
                ok_, r = False, repr(e)
            verifier("file abîmée n° %d (%s) : jamais d'erreur, pourcentages bornés" % (i + 1, g), ok_, r)
    r = P.calcul("tv", dict(T_SERIE, seasons="x"), S2)
    verifier("saisons abîmées dans la liste : calcul quand même, sans compte d'arrivés", r["actif"] and r["stats"] == [] and not r["saisons"][0]["sous"].startswith("5 "), r)

    # ---------------------------------------------------------------- route, garde Enfants, panne
    APPELS = []

    class FauxDispo:
        CTX = {"file_attente": lambda g: APPELS.append(g) or (list(FILE_TV) if g == "tv" else [FILM])}
        panne = False

        def titres_arr(self, g):
            return [T_FILM] if g == "movie" else [T_SERIE, T_PACK]

        def memo(self, cle, ttl, f):
            assert cle in ("file:movie", "file:tv") and ttl == 5, (cle, ttl)   # même clé et même durée que dispo.file_arr : file partagée
            return None if self.panne else f()

    FD = FauxDispo()
    P.init({"dispo": FD, "log": lambda m: None})

    class H:
        def __init__(s, chemin, enfant=False, web=True):
            s.path, s.enfant, s.web, s.rep = chemin, enfant, web, None

        def profil_impose(s):
            return "enfants" if s.enfant else "parent"

        def exiger_web(s):
            return s.web

        def envoyer(s, code, corps, *a):
            s.rep = (code, FE.filtrer(s, corps))

    def get(ch, **k):
        h = H(ch, **k)
        c = ch.split("?")[0]
        if not FE.garde(h, c):
            assert P.route(h, "GET", c) is True
        return h.rep

    c, r = get("/w/progression?type=movie&tmdb=550")
    verifier("route film : 200, type et tmdb rendus (filtre commun)", c == 200 and r["ok"] and r["type"] == "movie" and r["tmdb"] == 550 and r["film"]["pct"] == 42, r)
    taille = len(json.dumps(get("/w/progression?type=tv&tmdb=4000")[1], ensure_ascii=False).encode())
    verifier("réponse de quelques Ko au plus (saison complète de 10 épisodes : %d octets)" % taille, taille < 4096, taille)
    tout = json.dumps([get("/w/progression?type=movie&tmdb=550")[1], get("/w/progression?type=tv&tmdb=1396")[1], get("/w/progression?type=tv&tmdb=4000")[1]], ensure_ascii=False)
    verifier("aucun nom de fichier, de groupe, de source ni de logiciel dans la réponse",
             not re.search(r"GRPX|REMUX|2160p|Decypharr|Torznab|torrent|usenet|\.mkv|/data/|Radarr|Sonarr|AllDebrid|downloadId|DLF|\bPACK\b|indexer|eligible", tout, re.I), tout[:300])
    verifier("route : paramètres refusés (400)", [get("/w/progression?" + q)[0] for q in ("", "type=movie", "tmdb=550", "type=x&tmdb=550", "type=movie&tmdb=x", "type=movie&tmdb=0", "type=movie&tmdb=" + "9" * 12)] == [400] * 7)
    verifier("route : identifiants exigés", get("/w/progression?type=movie&tmdb=550", web=False) is None)
    h = H("/w/progression?type=movie&tmdb=550")
    verifier("route : lecture seule (POST ignoré), autre chemin ignoré", P.route(h, "POST", "/w/progression") is False and P.route(h, "GET", "/w/progression/x") is False and h.rep is None)
    r = get("/w/progression?type=movie&tmdb=123")[1]
    verifier("titre absent de la médiathèque : rien en cours, sans lire la file", r["ok"] and r["actif"] is False, r)
    FD.panne = True
    r = get("/w/progression?type=movie&tmdb=550")[1]
    verifier("file illisible (panne) : réponse claire, jamais « Prêt » par erreur", r["ok"] is False and r["message"] == "Suivi indisponible pour l'instant." and "present" not in r, r)
    FD.panne = False
    FD.CTX = {"file_attente": lambda g: 1 / 0}

    def memo_qui_casse(cle, ttl, f):
        return f()
    FD.memo = memo_qui_casse
    c, r = get("/w/progression?type=movie&tmdb=550")
    verifier("erreur inattendue : 200 et phrase claire, sans trace", c == 200 and r["ok"] is False and "Traceback" not in json.dumps(r), r)
    del FD.memo
    FD.CTX = FauxDispo.CTX

    r = get("/w/progression?type=movie&tmdb=550", enfant=True)[1]
    verifier("Enfants : film refusé, aucune donnée", r.get("refuse") is True and "film" not in r, r)
    r = get("/w/progression?type=tv&tmdb=4000", enfant=True)[1]
    verifier("Enfants : série permise : mêmes données", r.get("ok") and r["saisons"][0]["pct"] == 42, r)
    r = get("/w/progression?type=tv&tmdb=1396&profil=enfants")[1]
    verifier("Enfants (?profil=enfants) : série refusée", r.get("refuse") is True, r)

    # ---------------------------------------------------------------- branchement
    s, pg, sw, oj, dj, js = (lire_app(n) for n in ("serveur.py", "page.html", "sw.js", "options.js", "design.js", "progression.js"))
    verifier("serveur : import, route, init, fichier servi", re.search(r"^import progression\b", s, re.M) and 'progression.route(self, "GET", chemin)' in s
             and "progression.init(" in s and 'STATIQUES["/progression.js"]' in s)
    verifier("serveur : la route passe après la garde Enfants", s.index("filtre_enfants.garde(self, chemin)") < s.index('progression.route(self, "GET", chemin)'))
    verifier("page : progression.js chargé une fois, avec les scripts « plus tard » (premier paquet inchangé)", pg.count('src="/progression.js?v=') == 1 and '<script data-plus-tard src="/progression.js?v=' in pg)
    verifier("chargé après une fiche déjà ouverte : reprise immédiate", "if(O&&O.o&&O.d&&ouverte())window.progressionApres(null,O.o,O.d)" in js)
    verifier("cache de la page : version 81 ou plus", int(re.search(r'CACHE = "demandes-v(\d+)', sw).group(1)) >= 81)
    verifier("options.js : appelle le suivi après chaque rendu", "window.progressionApres(el,o,d)" in oj)
    verifier("options.js : plus de rendu complet toutes les 8 s quand le suivi léger est là", "if(enCours&&!window.progressionApres)suivi=setTimeout(" in oj)
    verifier("options.js : remise à jour après arrivée sans nouvelle vérification", 'saison==null&&!sansVerif?"&verifier=1"' in oj and "window.blocOptions(S.o,S.o.type===\"tv\"&&S.d?S.d.saison:undefined,true)" in js)
    verifier("design.js : plus de pourcentage figé sous le bouton quand le suivi est en direct", "son arrivée est suivie en direct plus bas" in dj)
    # ---------------------------------------------------------------- comportement de la page (lecture du code)
    verifier("une seule requête, en GET, vers /w/progression", js.count("fetch(") == 1 and "/w/progression?type=" in js and not re.search(r"method\s*:", js))
    verifier("sondage : arrêt page cachée ou hors ligne, reprise au retour", "document.hidden||navigator.onLine===false" in js and '"visibilitychange"' in js and 'addEventListener("online"' in js)
    verifier("sondage : arrêt à la fermeture de la fiche, rien quand rien n'est en cours", 'addEventListener("close"' in js and "if(r.actif)" in js and "AbortController" in js)
    verifier("écritures seulement si le contenu change", "if(b.dataset.h!==html){b.dataset.h=html;b.innerHTML=html}" in js and "if(m.textContent!==mot)" in js and "i.style.width!==w" in js)
    verifier("aucun observateur, aucun intervalle permanent", "MutationObserver" not in js and "setInterval" not in js)
    verifier("aucune action : ni demande, ni annulation, ni recherche, ni version", not re.search(r"/w/action|/w/versions|annuler|relancer|versionGardee|data-vx", js))
    phrases = [x for x in re.findall(r"`[^`]*`|\"[^\"]*\"", js) if " " in x and not x.startswith("`<")] + [re.sub(r"<[^>]*>", " ", x) for x in re.findall(r"`<[^`]*`", js)]
    ui = " ".join(phrases + list(P.MOTS.values()) + list(P.COURT.values()) + list(P.SOUS.values()))
    verifier("mots de tous les jours : aucun nom de logiciel ni jargon", not re.search(r"sonarr|radarr|alldebrid|kodi|torrent|téléchargement|\bimport|queue|release", re.sub(r"/w/[a-z?=&${}.+\"]+", "", ui), re.I), ui[:300])
    verifier("aucun émoji", not re.search(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\uFE0F]", js + lire_app("progression.py")))
    verifier("une seule couleur pour la progression (laiton)", set(re.findall(r"background:var\(--([a-z0-9-]+)\)", js)) <= {"laiton", "s1", "s3"} and "--ok" not in js and "--warn" not in js)
    spr = "".join(lire_app(n) for n in os.listdir(APP) if n.endswith((".js", ".html")))
    verifier("icônes du sprite existant", all('id="i-%s"' % i in spr for i in ("circle-check", "triangle-alert", "hourglass")))
    verifier("cibles touchables de 44 px au moins (ligne de saison 56 px)", "min-height:56px" in js)
    if shutil.which("node"):
        for n in ("progression.js", "options.js", "design.js", "sw.js"):
            q = subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True, text=True)
            verifier("syntaxe de " + n, q.returncode == 0, q.stderr[-300:])
finally:
    shutil.rmtree(D, ignore_errors=True)
print("%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
