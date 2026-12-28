#!/usr/bin/env python3
"""bibliotheque-reconciliation-20261226 (lot K ; reprise-20261227) : audit EN LECTURE SEULE des fichiers déjà dans la bibliothèque
(scripts/bibliotheque/audit_fichiers.py).
Arbre temporaire (pool, Trident, montage distant vide), faux Radarr / Sonarr HTTP sur 127.0.0.1, faux relevé Kodi, fausse clé dans un dossier
de secrets temporaire. Préfixe « conteneur » inexistant (/donnees-essai-reco) : rien ne peut retomber sur les vrais chemins de la pile.
Vérifie chaque constat (doublons, orphelins, liens cassés, associations, tailles, versions gardées, distant/local, Kodi), l'ABSENCE de toute
liste de titres ou d'épisodes manquants et de toute invitation à « Rechercher » (hors périmètre),
le bornage des sorties, les requêtes GET seules (clé transmise, jamais affichée) et qu'aucun fichier de l'arbre n'a changé.
audits-20261227 : métadonnées et nommage en information (affiche absente, résumé vide ou anglais, fiche Kodi sans genre, dossier sans identifiant,
nom hors schéma), jamais pour un titre sans fichier."""
import http.server, importlib.util, io, json, os, socket, sys, tempfile, threading, time, contextlib

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("AUDIT_SCRIPT", os.path.join(ICI, "..", "bibliotheque", "audit_fichiers.py"))
T = tempfile.mkdtemp(prefix="audit-fichiers-essai-")
POOL, TRI, DEB, SEC, OUT = (os.path.join(T, x) for x in ("pool", "trident", "debrid", "secrets", "sortie"))
CONT = "/donnees-essai-reco"
CLE = "cle-factice-0123456789"
MO = 1024 * 1024
ok = ko = 0


def verifier(nom, cond):
    global ok, ko
    print(("  ok  " if cond else "  ÉCHEC  ") + nom)
    ok, ko = ok + bool(cond), ko + (not cond)


def fichier(rel, taille=0, base=POOL, age_h=0):
    p = os.path.join(base, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb"):
        pass
    if taille:
        os.truncate(p, taille)      # fichier creux : la taille sans l'espace disque
    if age_h:
        t = time.time() - age_h * 3600
        os.utime(p, (t, t))
    return p


def lien(rel, cible, base=POOL):
    p = os.path.join(base, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    os.symlink(cible, p)
    return p


# ---------------------------------------------------------------- arbre
M = "movies/"
fichier(M + "Film A (2020) {tmdb-1}/Film A.mkv", 8000 * MO)
fichier(M + "Film P (2011) {tmdb-16}/Film P (2011) {tmdb-16} [WEBDL-1080p].mkv", 5000 * MO)   # audits-20261227 : nom au schéma
fichier(M + "Film A (2020) {tmdb-1}/movie-trailer.mp4", 30 * MO)                       # bande-annonce : ignorée
lien(M + "Film B (2021) {tmdb-2}/Film B.mkv", "/mnt/debrid-essai/alldebrid/__all__/b/b.mkv")   # distant, jamais suivi
fichier(M + "Film C (2019) {tmdb-999}/Film C.mkv", 5000 * MO)                          # Radarr : tmdb 3
fichier(M + "Film D (2018) {tmdb-4}/Film D 1080p.mkv", 5000 * MO)
fichier(M + "Film D (2018) {tmdb-4}/Film D 2160p.mkv", 9000 * MO)                       # doublon
lien(M + "Film E (2017) {tmdb-5}/Film E.mkv", POOL + "/rien/absent.mkv")               # lien local cassé, géré
fichier(M + "Film G (2016) {tmdb-7}/Film G.mkv", 10 * MO)                              # trop petit
fichier(M + "Film H (2015) {tmdb-8}/Film H.mkv", 6000 * MO)                            # Radarr dit 7000 Mo
fichier(M + "Film K (2004) {tmdb-14}/Film K.mkv", 699 * MO)                             # reprise-20261227 : rip « CD » de 115 min, pas signalé
fichier(M + "Court (2015) {tmdb-15}/Court.mkv", 69 * MO)                                # court métrage de 8 min, pas signalé
fichier(M + "Film A (2020) {tmdb-1} - Version IMAX/Film A IMAX.mkv", 9000 * MO)        # version gardée (registre)
fichier(M + "Film Z (2010) {tmdb-50} - Version VF/Film Z.mkv", 4000 * MO)              # hors registre, sans principal
fichier(M + "Orphelin (2000) {tmdb-77}/Orphelin.mkv", 3000 * MO)
fichier(M + "Film A copie {tmdb-1}/Film A.mkv", 8000 * MO)                           # reprise-20261227 : même tmdb que Film A
lien(M + "Distant Orphelin (2001) {tmdb-78}/x.mkv", "/mnt/debrid-essai/alldebrid/__all__/x/x.mkv")
fichier(M + "telechargement.mkv.part", 100)
fichier(M + "Orphelin (2000) {tmdb-77}/._Orphelin.mkv", 4096)
fichier(M + "Vide (1999) {tmdb-79}/Vide.mkv", 0)
S = "tv/Serie S (2020) {tvdb-100}/"
fichier(S + "Season 01/Serie S - S01E01.mkv", 900 * MO)
fichier(S + "Season 01/Serie S - S01E01 PROPER.mkv", 900 * MO)
fichier(S + "Season 01/Serie S - S01E02.mkv", 900 * MO)
fichier(S + "Season 01/Serie S - Pilote.mkv", 900 * MO)                                 # audits-20261227 : épisode sans SxxEyy
fichier("tv/Serie V/Season 01/Serie V - S01E01.mkv", 900 * MO)                           # audits-20261227 : dossier du pool sans {tvdb-N}
fichier("trident-series/Arrow/Season 04/Arrow - S04E01.mkv", 700 * MO)
fichier("trident-series/Arrow/Season 04/Arrow - S04E09.mkv", 700 * MO)                 # non géré
fichier("arrivee-disques/ancien.mkv", 2000 * MO, age_h=72)
fichier("arrivee-disques/recent.mkv", 2000 * MO, age_h=1)
fichier("documentaires-arte/Films/Doc/Doc.mkv", 500 * MO)
fichier("documentaires-arte/Films/Autre/Autre.mkv", 500 * MO)
fichier("seance/2026-S52/01-a.mkv", 200 * MO)
fichier("seance/2026-S51/01-vieux.mkv", 200 * MO)
fichier("seance/clips/intro-dtsx.mkv", 20 * MO)
fichier(".corbeille/radarr/cache.mkv", 20 * MO)                                         # dossier caché : jamais parcouru
fichier("seance/.travail/x.mkv", 20 * MO)
with open(os.path.join(POOL, "seance/seance.json"), "w") as f:
    json.dump({"items": [{"chemin_station": "/srv/media/library/seance/2026-S52/01-a.mkv"}]}, f)
fichier("Films/Film T (2015)/Film T.mkv", 4000 * MO, base=TRI)
lien("Séries/Arrow", CONT + "/library/trident-series/Arrow", base=TRI)
lien("Séries/Partie", CONT + "/library/trident-series/Partie", base=TRI)              # cassé
os.makedirs(DEB)
os.makedirs(SEC)
with open(os.path.join(SEC, "radarr.env"), "w") as f:
    f.write("RADARR__AUTH__APIKEY=%s\n" % CLE)
with open(os.path.join(SEC, "sonarr.env"), "w") as f:
    f.write("SONARR__AUTH__APIKEY=%s\n" % CLE)
DON = os.path.join(T, "donnees")
os.makedirs(DON)
GARDES = os.path.join(DON, "garder-les-deux.json")
json.dump({"1-imax": {"dossier": "/srv/media/library/movies/Film A (2020) {tmdb-1} - Version IMAX"}}, open(GARDES, "w"))
ARTE = os.path.join(DON, "arte.json")
json.dump({"elements": [{"etat": "telecharge", "titre": "Doc", "chemin": "Films/Doc/Doc.mkv"},
                        {"etat": "telecharge", "titre": "Parti", "chemin": "Films/Parti/Parti.mkv"}, {"etat": "en_attente", "chemin": "x"}]}, open(ARTE, "w"))
RELEVE = os.path.join(DON, "releve.json")
json.dump({"maj": int(time.time()) - 3600, "films": [{"tmdb": "1", "titre": "Film A", "annee": 2020, "genres": ["Drame"]},
                                                     {"tmdb": "2", "titre": "Film B", "annee": 2021, "genres": []},
                                                     {"tmdb": "2", "titre": "Film B", "annee": 2021, "genres": []}, {"tmdb": "999999", "titre": "Film du Trident", "annee": 1990}],
           "series": [{"tmdb": "1000", "titre": "Serie S", "genres": ["Animation"]}, {"tmdb": "4000", "titre": "Serie Kodi", "genres": []}]}, open(RELEVE, "w"))


def instantane():
    etat = {}
    for rac, dirs, fs in os.walk(T):
        if rac.startswith(OUT):
            continue
        for n in dirs + fs:
            p = os.path.join(rac, n)
            if p.startswith(OUT):       # dossiers de sortie des passes (sortie, sortie2…) : seul endroit où le relevé écrit
                continue
            st = os.lstat(p)
            etat[p] = (st.st_size, st.st_mtime_ns, os.readlink(p) if os.path.islink(p) else None)
    return etat


AVANT = instantane()

# ---------------------------------------------------------------- faux Radarr / Sonarr
CL = CONT + "/library/"


AFFICHE = [{"coverType": "poster", "url": "/MediaCover/1/poster.jpg"}, {"coverType": "fanart"}]
RESUME_FR = "Un homme est pris dans une tempête avec les siens."


def film(i, titre, tmdb, dossier, fichier_rel=None, taille=0, mon=True, dispo=True, runtime=120, base=CL + "movies/", images=AFFICHE, resume=RESUME_FR):
    f = {"id": i, "title": titre, "year": 2000 + i, "tmdbId": tmdb, "monitored": mon, "isAvailable": dispo, "status": "released" if dispo else "announced",
         "runtime": runtime, "path": base + dossier, "hasFile": bool(fichier_rel), "images": images}
    if resume is not None:
        f["overview"] = resume
    if fichier_rel:
        f["movieFile"] = {"id": 100 + i, "path": base + dossier + "/" + fichier_rel, "size": taille}
    return f


FILMS = [film(1, "Film A", 1, "Film A (2020) {tmdb-1}", "Film A.mkv", 8000 * MO),
         film(2, "Film B", 2, "Film B (2021) {tmdb-2}", "Film B.mkv", 40000 * MO),
         film(3, "Film C", 3, "Film C (2019) {tmdb-999}", "Film C.mkv", 5000 * MO),
         film(4, "Film D", 4, "Film D (2018) {tmdb-4}", "Film D 2160p.mkv", 9000 * MO),
         film(5, "Film E", 5, "Film E (2017) {tmdb-5}", "Film E.mkv", 6000 * MO),
         film(6, "Film F", 6, "Film F (2014) {tmdb-6}", "Film F.mkv", 6000 * MO),
         film(7, "Film G", 7, "Film G (2016) {tmdb-7}", "Film G.mkv", 10 * MO, images=[{"coverType": "fanart"}]),
         film(8, "Film H", 8, "Film H (2015) {tmdb-8}", "Film H.mkv", 7000 * MO, resume="The hero and his friends fight with their past."),
         film(14, "Film K", 14, "Film K (2004) {tmdb-14}", "Film K.mkv", 699 * MO, runtime=115, resume=None),
         film(16, "Film P", 16, "Film P (2011) {tmdb-16}", "Film P (2011) {tmdb-16} [WEBDL-1080p].mkv", 5000 * MO),
         film(15, "Court", 15, "Court (2015) {tmdb-15}", "Court.mkv", 69 * MO, runtime=8),
         film(9, "Film M", 9, "Film M (2013) {tmdb-9}", images=[], resume=""),
         film(10, "Film N", 10, "Film N (2027) {tmdb-10}", dispo=False),
         film(11, "Film T", 11, "Film T (2015)", "Film T.mkv", 4000 * MO, base=CONT + "/trident/films/"),
         film(12, "Film X", 12, "Film X (2012) {tmdb-12}"), film(13, "Film X bis", 12, "Film X bis", mon=False)]
SERIES = [{"id": 1, "title": "Serie S", "year": 2020, "tvdbId": 100, "tmdbId": 1000, "monitored": True, "runtime": 45, "images": AFFICHE,
           "overview": "A family and their friends with his dog.",
           "path": CL + "tv/Serie S (2020) {tvdb-100}", "statistics": {"episodeFileCount": 2},
           "seasons": [{"seasonNumber": 1, "statistics": {"episodeFileCount": 2, "episodeCount": 3}},
                       {"seasonNumber": 2, "statistics": {"episodeFileCount": 0, "episodeCount": 3}}]},
          {"id": 2, "title": "Arrow", "year": 2012, "tvdbId": 200, "tmdbId": 2000, "monitored": True, "runtime": 42,
           "path": CONT + "/trident/series/Arrow", "statistics": {"episodeFileCount": 1}, "seasons": [], "images": [], "overview": "Oliver Queen..."},
          {"id": 4, "title": "Serie V", "year": 2018, "tvdbId": 400, "tmdbId": 4000, "monitored": True, "runtime": 30, "images": AFFICHE, "overview": "",
           "path": CL + "tv/Serie V", "statistics": {"episodeFileCount": 1}, "seasons": []},
          {"id": 3, "title": "Serie W", "year": 2019, "tvdbId": 300, "tmdbId": 3000, "monitored": True, "runtime": 30,
           "path": CL + "tv/Serie W (2019) {tvdb-301}", "statistics": {"episodeFileCount": 0}, "seasons": []}]
EPFILES = {1: [{"id": 1, "path": CL + "tv/Serie S (2020) {tvdb-100}/Season 01/Serie S - S01E01.mkv", "relativePath": "Season 01/Serie S - S01E01.mkv", "size": 900 * MO},
               {"id": 2, "path": CL + "tv/Serie S (2020) {tvdb-100}/Season 01/Serie S - S01E02.mkv", "relativePath": "Season 01/Serie S - S01E02.mkv", "size": 900 * MO},
               {"id": 5, "path": CL + "tv/Serie S (2020) {tvdb-100}/Season 01/Serie S - Pilote.mkv", "relativePath": "Season 01/Serie S - Pilote.mkv", "size": 900 * MO}],
           4: [{"id": 6, "path": CL + "tv/Serie V/Season 01/Serie V - S01E01.mkv", "relativePath": "Season 01/Serie V - S01E01.mkv", "size": 900 * MO}],
           2: [{"id": 3, "path": CONT + "/trident/series/Arrow/Season 04/Arrow - S04E01.mkv", "relativePath": "Season 04/Arrow - S04E01.mkv", "size": 700 * MO}]}
PASSE, FUTUR = "2025-01-01T20:00:00Z", "2099-01-01T20:00:00Z"
MANQ = [{"seriesId": 1, "seasonNumber": 1, "episodeNumber": 3, "airDateUtc": PASSE, "monitored": True, "hasFile": False},
        {"seriesId": 1, "seasonNumber": 1, "episodeNumber": 4, "airDateUtc": FUTUR, "monitored": True, "hasFile": False}] + \
       [{"seriesId": 1, "seasonNumber": 2, "episodeNumber": e, "airDateUtc": PASSE, "monitored": True, "hasFile": False} for e in (1, 2, 3)] + \
       [{"seriesId": 1, "seasonNumber": 0, "episodeNumber": 1, "airDateUtc": PASSE, "monitored": True, "hasFile": False}]
REQUETES = []


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def repondre(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        REQUETES.append(("GET", self.server.nom, self.path, self.headers.get("X-Api-Key")))
        p = self.path
        if self.server.nom == "radarr" and p == "/api/v3/movie":
            return self.repondre(FILMS)
        if self.server.nom == "sonarr":
            if p == "/api/v3/series":
                return self.repondre(SERIES)
            if p.startswith("/api/v3/episodefile?seriesId="):
                return self.repondre(EPFILES.get(int(p.split("=")[1]), []))
            if p.startswith("/api/v3/wanted/missing?"):
                page = int(p.split("page=")[1].split("&")[0])
                return self.repondre({"page": page, "totalRecords": len(MANQ), "records": MANQ[(page - 1) * 2:page * 2]})   # pages de 2
        self.send_response(404)
        self.end_headers()

    def autre(self):
        REQUETES.append((self.command, self.server.nom, self.path, None))
        self.send_response(405)
        self.end_headers()
    do_POST = do_PUT = do_DELETE = autre


def serveur(nom):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux)
    s.nom = nom
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


RAD, SON = serveur("radarr"), serveur("sonarr")
os.environ.update({"AUDIT_PILE": os.path.join(T, "pile-absente"), "AUDIT_POOL": POOL, "AUDIT_TRIDENT": TRI, "AUDIT_DEBRID": DEB,
                   "AUDIT_CONTENEUR": CONT, "AUDIT_CONTENEUR_DEBRID": "/mnt/debrid-essai", "AUDIT_SECRETS": SEC,
                   "AUDIT_RADARR_URL": "http://127.0.0.1:%d" % RAD.server_port, "AUDIT_SONARR_URL": "http://127.0.0.1:%d" % SON.server_port,
                   "AUDIT_RELEVE": RELEVE, "AUDIT_GARDES": GARDES, "AUDIT_ARTE_FILE": ARTE, "AUDIT_SORTIE": OUT, "AUDIT_PLAFOND": "50"})
sp = importlib.util.spec_from_file_location("audit_fichiers_essai", SCRIPT)
R = importlib.util.module_from_spec(sp)
sp.loader.exec_module(R)

# ---------------------------------------------------------------- passe complète
sortie = io.StringIO()
with contextlib.redirect_stdout(sortie):
    code = R.main(["--stdout"])
texte = sortie.getvalue()
r = json.load(open(os.path.join(OUT, "audit-fichiers.json"), encoding="utf-8"))
md = open(os.path.join(OUT, "audit-fichiers.md"), encoding="utf-8").read()
C = {c["cat"]: c for c in r["categories"]}


def titres(cat):
    return [e["titre"] for e in (C.get(cat) or {}).get("exemples", [])]


def chemins(cat):
    return [e.get("chemin", "") for e in (C.get(cat) or {}).get("exemples", [])]


def n(cat):
    return (C.get(cat) or {}).get("n", 0)


verifier("code 0, relevé complet, sources ok", code == 0 and r["complet"] and r["sources"].get("radarr") == "ok" and r["sources"].get("sonarr") == "ok")
verifier("fichier connu de Radarr absent du disque (Film F) ; fichier ARTE absent (Parti)",
         any("Film F" in t for t in titres("fichier-absent")) and any("Parti" in t for t in titres("fichier-absent")))
# reprise-20261227 : hors périmètre -> aucune liste de titres/épisodes pas encore possédés, aucune requête wanted/missing, aucune invitation à rechercher
verifier("aucune catégorie de manquants (films, saisons, épisodes, spéciaux, pas sortis)",
         not {"film-manquant", "film-pas-sorti", "saison-manquante", "episodes-manquants", "specials-manquants"} & (set(C) | set(R.CATS)))
verifier("aucune requête wanted/missing ni de commande (recherche) vers Sonarr/Radarr",
         not any("wanted" in q[2] or "command" in q[2] or "release" in q[2] for q in REQUETES))
verifier("aucune recommandation n'invite à « Rechercher » ni à « Choisir la version »",
         not any(("echerch" in reco and "ne recherche rien" not in reco) or "Choisir la version" in reco for _, _, reco in R.CATS.values()))
verifier("film suivi sans fichier (Film M, Film N) : jamais signalé", not any("Film M" in e["titre"] or "Film N" in e["titre"] for c in r["categories"] for e in c["exemples"]))
verifier("compteur des épisodes manquants absent", "episodes_diffuses_manquants" not in r["compteurs"]["attendu"])
verifier("doublon dans le dossier d'un film (Film D)", any("Film D" in t for t in titres("doublon-film")))
verifier("bande-annonce du dossier pas comptée comme doublon (Film A)", not any("Film A" in t for t in titres("doublon-film")))
verifier("deux fichiers pour S01E01 (Serie S)", any("S01E01" in t for t in titres("doublon-episode")))
verifier("même tmdb deux fois dans Radarr", any("tmdb 12" in e["detail"] for e in C["doublon-arr"]["exemples"]))
verifier("deux fiches Kodi pour le même film", any("Film B" in t for t in titres("doublon-kodi")))
verifier("association : dossier {tmdb-999} contre tmdb 3 (Film C)", any("Film C" in t and "999" in e["detail"] for e, t in
                                                                  zip(C["association"]["exemples"], titres("association"))))
verifier("association : dossier {tvdb-301} contre tvdb 300 (Serie W)", any("Serie W" in t for t in titres("association")))
verifier("lien cassé d'un film géré (Film E)", any("Film E" in t for t in titres("lien-casse")))
verifier("lien du Trident vers le pool cassé (Partie) ; Arrow résolu", "Partie" in titres("lien-casse") and "Arrow" not in titres("lien-casse"))
verifier("lien du montage distant NON suivi par défaut (Film B pas cassé)", not any("Film B" in t for t in titres("lien-casse")))
verifier("taille : Film G trop petit (10 Mo)", any("Film G" in t for t in titres("taille")))
verifier("écart de taille disque / Radarr (Film H)", any("Film H" in t for t in titres("taille-ecart")))
verifier("taille : rip de 699 Mo pour 115 min et court de 69 Mo pour 8 min pas signalés (débit par minute)",
         not any("Film K" in t or "Court" in t for t in titres("taille")))
verifier("séries du Trident derrière un lien (Arrow) : aucune fausse association (dossier du titre résolu)",
         not any("Arrow" in t for t in titres("association")))
verifier("Film A : ni taille ni écart", not any("Film A" in t for t in titres("taille") + titres("taille-ecart")))
orph = chemins("orphelin")
verifier("orphelin local du pool (Orphelin.mkv)", any(p.endswith("Orphelin (2000) {tmdb-77}/Orphelin.mkv") for p in orph))
verifier("orphelin dont le tmdb est rangé ailleurs par Radarr : copie en double probable (Film A copie)",
         any("Film A copie" in e["titre"] and "copie en double" in e["detail"] for e in C["orphelin"]["exemples"])
         and not any("copie en double" in e["detail"] for e in C["orphelin"]["exemples"] if "Orphelin (2000)" in e["titre"]))
verifier("orphelin distant (lien hors application) marqué distant",
         any(e.get("stockage") == "distant" and "Distant Orphelin" in e["titre"] for e in C["orphelin"]["exemples"]))
verifier("épisode non géré derrière trident-series (S04E09) orphelin ; S04E01 (géré par le lien du Trident) non",
         any(p.endswith("Arrow - S04E09.mkv") for p in orph) and not any(p.endswith("Arrow - S04E01.mkv") for p in orph))
verifier("arrivee-disques : > 48 h orphelin, récent en attente",
         any(p.endswith("ancien.mkv") for p in orph) and any("recent" in t for t in titres("arrivee-en-attente")))
verifier("ARTE : hors file signalé, fichier de la file géré",
         any(p.endswith("Autre.mkv") for p in chemins("orphelin-arte")) and not any(p.endswith("Doc.mkv") for p in chemins("orphelin-arte") + orph))
verifier("séance : ancienne semaine en information, en cours et clips gérés",
         any(p.endswith("01-vieux.mkv") for p in chemins("seance-ancienne")) and not any("01-a.mkv" in p or "intro-dtsx" in p for p in chemins("seance-ancienne") + orph))
verifier("dossiers cachés (.corbeille, .travail) jamais parcourus", not any("/." in p.replace(T, "") for p in orph + chemins("seance-ancienne")))
verifier("versions gardées : IMAX au registre (information), VF hors registre et sans principal",
         titres("version-gardee") == ["Film A (2020) {tmdb-1} - Version IMAX"] and "Film Z (2010) {tmdb-50} - Version VF" in titres("version-gardee-hors-registre")
         and "Film Z (2010) {tmdb-50} - Version VF" in titres("version-gardee-sans-principal"))
verifier("versions gardées jamais comptées orphelines ni doublons", not any("Version" in p for p in orph) and not any("Version" in t for t in titres("doublon-film")))
verifier("déchets : .part, ._*, vidéo vide", n("dechet") == 3)
st = r["compteurs"]["disque"]["stockage"]
verifier("stockage distinct : distant / pool / Trident", st["distant"] == 1 and st["trident"] == 1 and st["pool"] >= 6)
verifier("Kodi : film sur le disque absent de Kodi (Film C) ; fiche Kodi seule (Film du Trident) ; série Arrow absente",
         any("Film C" in t for t in C["absent-kodi"]["exemples"] and titres("absent-kodi")) and any("Film du Trident" in t for t in titres("kodi-seul"))
         and any("Arrow" in t for t in titres("absent-kodi")))
# audits-20261227 : métadonnées et nommage, en information
info = [c for c in r["categories"] if c["cat"].startswith(("meta-", "nom-"))]
verifier("métadonnées et nommage : niveau information seulement", info and all(c["niveau"] == "info" for c in info))
verifier("affiche absente : Film G (Radarr) et Arrow (Sonarr) ; Film A (affiche présente) non",
         any("Film G" in t for t in titres("meta-affiche")) and any("Arrow" in t for t in titres("meta-affiche")) and not any("Film A" in t for t in titres("meta-affiche")))
verifier("résumé : vide (Film K, Serie V), anglais dans Radarr (Film H) ; anglais de Sonarr (Serie S) et français (Film A) non signalés",
         any("Film K" in t for t in titres("meta-resume")) and any("Serie V" in t for t in titres("meta-resume"))
         and any("Film H" in e["titre"] and "anglais" in e["detail"] for e in C["meta-resume"]["exemples"])
         and not any("Serie S" in t or "Film A" in t for t in titres("meta-resume")))
verifier("fiche Kodi sans genre (Film B, Serie Kodi) ; champ absent (Film du Trident) ou rempli : rien",
         any("Film B" in t for t in titres("meta-genres")) and "Serie Kodi" in titres("meta-genres")
         and not any("Trident" in t or "Film A" in t or t == "Serie S" for t in titres("meta-genres")))
verifier("dossier sans identifiant : Film T (sans {tmdb-N}) et Serie V (pool sans {tvdb-N}) ; Arrow (Trident, sous son nom) non",
         any("Film T" in t for t in titres("nom-sans-id")) and any("Serie V" in t for t in titres("nom-sans-id")) and not any("Arrow" in t for t in titres("nom-sans-id")))
verifier("nom hors schéma : film sans le {tmdb-N} du dossier (Film A), épisode sans SxxEyy (Pilote) ; Film P et S01E02 au schéma",
         any("Film A" in t for t in titres("nom-hors-schema")) and any("Pilote" in t for t in titres("nom-hors-schema"))
         and not any("Film P" in t or "S01E02" in t for t in titres("nom-hors-schema")))
verifier("titre sans fichier (Film M : ni affiche ni résumé) : aucune catégorie de métadonnées",
         not any("Film M" in e["titre"] for c in info for e in c["exemples"]))
verifier("chaque catégorie porte une recommandation et un niveau", all(c["recommandation"] and c["niveau"] in R.NIVEAU_ORDRE for c in r["categories"]))
# bornage vérifié sur une passe à part avec un plafond de 3 (la passe principale garde tous les exemples pour les vérifications ci-dessus)
R.PLAFOND = 3
with contextlib.redirect_stdout(io.StringIO()):
    R.main(["--sortie", OUT + "-borne"])
rb = json.load(open(os.path.join(OUT + "-borne", "audit-fichiers.json"), encoding="utf-8"))
R.PLAFOND = 50
verifier("bornage : 3 exemples au plus, reste compté (tronque)", all(len(c["exemples"]) <= 3 and c["tronque"] == c["n"] - len(c["exemples"]) for c in rb["categories"])
         and any(c["tronque"] > 0 for c in rb["categories"]))
verifier("à traiter d'abord dans le JSON", [c["niveau"] for c in r["categories"]] == sorted((c["niveau"] for c in r["categories"]), key=R.NIVEAU_ORDRE.get))
verifier("résumé français court (titre, que faire, moins de 200 lignes)", md.startswith("# Audit des fichiers") and "Que faire" in md and md.count("\n") < 200)
verifier("requêtes : GET seulement, vers 127.0.0.1, avec la clé du fichier de secrets", REQUETES and all(q[0] == "GET" and q[3] == CLE for q in REQUETES))
verifier("la clé n'apparaît ni à l'écran ni dans les sorties", CLE not in texte and CLE not in md and CLE not in json.dumps(r))
verifier("aucun fichier de l'arbre modifié, créé ni supprimé (lecture seule)", instantane() == AVANT)
verifier("sorties seulement dans le dossier demandé", sorted(os.listdir(OUT)) == ["audit-fichiers.json", "audit-fichiers.md"])

# ---------------------------------------------------------------- --distant : lien distant vérifié (montage vide -> cassé)
OUT2 = os.path.join(T, "sortie2")
with contextlib.redirect_stdout(io.StringIO()):
    R.main(["--sortie", OUT2, "--distant"])
r2 = json.load(open(os.path.join(OUT2, "audit-fichiers.json"), encoding="utf-8"))
C2 = {c["cat"]: c for c in r2["categories"]}
verifier("--distant : la cible absente du montage distant devient « lien cassé »",
         r2["categories"] and any("Film B" in e["titre"] for e in C2["lien-casse"]["exemples"]))

# ---------------------------------------------------------------- Sonarr injoignable : relevé écrit, incomplet, rien jugé à tort
port_mort = socket.socket()
port_mort.bind(("127.0.0.1", 0))
R.SONARR = "http://127.0.0.1:%d" % port_mort.getsockname()[1]
port_mort.close()
OUT3 = os.path.join(T, "sortie3")
with contextlib.redirect_stdout(io.StringIO()):
    code3 = R.main(["--sortie", OUT3])
r3 = json.load(open(os.path.join(OUT3, "audit-fichiers.json"), encoding="utf-8"))
C3 = {c["cat"]: c for c in r3["categories"]}
o3 = [e.get("chemin", "") for e in (C3.get("orphelin") or {}).get("exemples", [])]
verifier("Sonarr injoignable : code 1, relevé écrit, incomplet, source signalée", code3 == 1 and not r3["complet"] and "source-indisponible" in C3)
verifier("Sonarr injoignable : épisodes de tv/ et trident-series/ pas déclarés orphelins", not any("/tv/" in p or "trident-series" in p for p in o3))
R.SONARR = os.environ["AUDIT_SONARR_URL"]

# ---------------------------------------------------------------- adresse non locale : clé jamais envoyée
avant = len(REQUETES)
R.RADARR = "http://10.255.255.1:7878"
try:
    R.get("radarr", "movie")
    refuse = False
except ValueError:
    refuse = True
verifier("adresse non locale refusée avant tout envoi", refuse and len(REQUETES) == avant)
R.RADARR = os.environ["AUDIT_RADARR_URL"]

with contextlib.redirect_stdout(io.StringIO()):
    code_usage = R.main(["--supprimer"])
verifier("usage : option inconnue -> code 2, rien écrit", code_usage == 2)

# ---------------------------------------------------------------- relevé Kodi : « maj » en texte ou illisible -> jamais d'erreur
# reprise-20261227 : un « maj » non numérique faisait planter tout le relevé (TypeError)
json.dump({"maj": "pas une date", "films": [{"tmdb": "1", "titre": "Film A", "annee": 2020}], "series": []}, open(RELEVE, "w"))
OUT4 = os.path.join(T, "sortie4")
try:
    with contextlib.redirect_stdout(io.StringIO()):
        code4 = R.main(["--sortie", OUT4])
    r4 = json.load(open(os.path.join(OUT4, "audit-fichiers.json"), encoding="utf-8"))
    ok4 = code4 == 0 and "ancien" in r4["sources"].get("kodi", "")
except Exception as e:
    ok4 = False
    print("  (exception %s)" % type(e).__name__)
verifier("relevé Kodi à « maj » illisible : relevé écrit, Kodi jugé ancien (écarts en information)", ok4)
RAD.shutdown()
SON.shutdown()
import shutil
shutil.rmtree(T, ignore_errors=True)
print("Résultat : %d réussis, %d en échec" % (ok, ko))
sys.exit(1 if ko else 0)
