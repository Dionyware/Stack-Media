#!/usr/bin/env python3
"""Essai hors ligne de scripts/delais-chaine.py (chaine-import-20261228) : faux historiques Radarr et Sonarr en mémoire, faux relevé
Bazarr, faux journal de la bibliothèque Kodi dans un dossier temporaire. Aucun réseau, rien d'écrit ailleurs. Code 0 si tout passe."""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chaine_faux import FauxArr, bilan, charger, cl, verifier   # noqa: E402
dc = charger("delais-chaine.py", "delais_chaine")

T = cl.epoch("2026-12-28T14:00:00Z")
H = lambda s: cl.iso(T - s)   # noqa: E731


def ev(type_, dl, ident, titre, il_y_a, ajoute=None, chemin="/data/library/movies/Film A (2020) {tmdb-1}", importe=None, source=""):
    d = {"indexer": "C411 (Prowlarr)", "downloadUrl": "http://prowlarr:9696/2/download?apikey=SECRETSECRET"}
    if importe:
        d = {"importedPath": importe}
    return {"eventType": type_, "downloadId": dl, "movieId": ident, "date": H(il_y_a), "sourceTitle": source or titre, "data": d,
            "movie": {"title": titre, "added": ajoute, "path": chemin}}


def evs(type_, dl, ep, saison, numero, il_y_a, importe=None):
    return {"eventType": type_, "downloadId": dl, "seriesId": 7, "episodeId": ep, "date": H(il_y_a), "sourceTitle": "Serie.S01.1080p",
            "data": {"importedPath": importe} if importe else {"indexer": "TorrentLeech (Prowlarr)"},
            "series": {"title": "Série", "added": H(40 * 86400), "path": "/data/library/tv/Série"}, "episode": {"seasonNumber": saison, "episodeNumber": numero}}


histo_r = [
    ev("grabbed", "aa", 1, "Film A", 7200, ajoute=H(7200 + 30), source="Film.A.2020.1080p.WEB-GRP"),
    ev("downloadFolderImported", "AA", 1, "Film A", 7200 - 20, ajoute=H(7230), importe="/data/library/movies/Film A (2020) {tmdb-1}/Film A.mkv"),
    ev("grabbed", "BB", 1, "Film A", 3600, ajoute=H(7230), source="Film.A.2020.2160p.REMUX-GRP"),          # remplacement : pas de « demande »
    ev("downloadFolderImported", "BB", 1, "Film A", 3590, ajoute=H(7230), importe="/data/library/movies/Film A (2020) {tmdb-1}/Film A 4K.mkv"),
    ev("movieFileDeleted", "", 1, "Film A", 3590),
    ev("grabbed", "CC", 2, "Film Échec", 5000, ajoute=H(20 * 86400)),
    ev("downloadFailed", "CC", 2, "Film Échec", 4000),
    ev("grabbed", "DD", 3, "Série Fictive", 42000, ajoute=H(14 * 86400), chemin="/data/trident/films/Série Fictive"),     # en route depuis 11 h 40
    ev("downloadFolderImported", "EE", 4, "Sans Prise Dans La Fenêtre", 100, importe="/data/library/movies/Vieux (1990)/v.mkv"),
]
histo_s = [evs("grabbed", "SS", 71, 1, 1, 900), evs("grabbed", "SS", 72, 1, 2, 900),
           evs("downloadFolderImported", "SS", 71, 1, 1, 800, "/data/library/tv/Série/Season 01/S01E01.mkv"),
           evs("downloadFolderImported", "SS", 72, 1, 2, 790, "/data/library/tv/Série/Season 01/S01E02.mkv")]
arrs = {"radarr": FauxArr("radarr", {"/history/since": histo_r}), "sonarr": FauxArr("sonarr", {"/history/since": histo_s})}
st = {("radarr", 1): [T - 9000, T - 7000, T - 100], ("sonarr", 72): [T - 300]}
kodi = [(T - 7100, "Film A (2020) {tmdb-1}"), (T - 3400, "Film A (2020) {tmdb-1}"), (T - 700, "Série"), (T - 600, "Autre")]
r = dc.releve(7, T, arrs, st, kodi)
print("   | " + dc.texte(r).replace("\n", "\n   | "))
L = {x["download_id"]: x for x in r["titres"]}
verifier("une ligne par téléchargement (identifiant sans casse)", sorted(L) == ["AA", "BB", "CC", "DD", "EE", "SS"])
a = L["AA"]
verifier("demande -> prise -> arrivée -> ST -> box", a["delais"] == {"demande_prise_s": 30, "prise_arrivee_s": 20, "arrivee_st_s": 180,
                                                                    "arrivee_box_s": 80, "total_s": 50} and a["etat"] == "arrivé")
verifier("version et indexeur de la prise, sans « (Prowlarr) »", a["version"] == "Film.A.2020.1080p.WEB-GRP" and a["indexeur"] == "C411")
verifier("sous-titre d'avant l'arrivée ignoré (T-9000)", a["st"] == cl.iso(T - 7000))
b = L["BB"]
verifier("remplacement : pas de demande, ST et box d'après CETTE arrivée", b["demande"] is None and b["delais"]["demande_prise_s"] is None
         and b["delais"]["prise_arrivee_s"] == 10 and b["st"] == cl.iso(T - 100) and b["box"] == cl.iso(T - 3400))
verifier("échec : état, pas d'arrivée, pas de total", L["CC"]["etat"] == "échec" and L["CC"]["arrivee"] is None and L["CC"]["delais"]["total_s"] is None
         and L["CC"]["demande"] is None)
verifier("en route : total qui court, Trident signalé", L["DD"]["etat"] == "en route" and L["DD"]["delais"]["total_s"] == 42000 and L["DD"]["trident"] is True)
verifier("arrivée sans prise dans la fenêtre : gardée, délais vides", L["EE"]["etat"] == "arrivé" and L["EE"]["delais"]["prise_arrivee_s"] is None)
s = L["SS"]
verifier("pack : une ligne, nom « saison 1 (2 épisodes) », arrivée = dernier import", s["titre"] == "Série saison 1 (2 épisodes)"
         and s["delais"]["prise_arrivee_s"] == 110 and s["delais"]["arrivee_st_s"] == 490 and s["delais"]["arrivee_box_s"] == 90)
verifier("résumé : comptes et médianes sur les arrivés", r["resume"]["titres"] == 6 and r["resume"]["arrives"] == 4 and r["resume"]["echecs"] == 1
         and r["resume"]["en_route"] == 1 and r["resume"]["prise_arrivee_s"] == {"n": 3, "mediane": 20, "max": 110})
verifier("JSON sérialisable, aucun secret de l'historique", "SECRETSECRET" not in json.dumps(r) and set(r) == {"genere", "fenetre_j", "titres", "resume", "erreurs"})
verifier("2 appels aux applications, en GET", arrs["radarr"].appels + arrs["sonarr"].appels == 2 and not arrs["radarr"].ecritures())
verifier("texte : première ligne et tableau", dc.texte(r).startswith("Délais de la chaîne sur 7 jour(s) : 6 téléchargement(s), 4 arrivé(s), 1 en échec, 1 en route."))
p = dc.releve(7, T, {"radarr": FauxArr("radarr", {}, panne=True), "sonarr": FauxArr("sonarr", {"/history/since": histo_s})}, st, kodi)
verifier("Radarr en panne : dit dans erreurs, Sonarr lu", p["erreurs"] == ["Radarr illisible (OSError)"] and p["resume"]["titres"] == 1)

# ---------------------------------------------------------------- contre-lecture-20261229 (M4) : historique Bazarr page par page
import io, time, urllib.parse   # noqa: E402
os.environ["CHAINE_BAZARR_CLE"] = "cle-d-essai"
PAGES = []


def ligne(t, ident, champ="radarrId", langue="fr"):
    return {"parsed_timestamp": time.strftime("%m/%d/%y %H:%M:%S", time.localtime(t)), champ: ident, "subtitles_path": "/x.fr.srt",
            "language": {"code2": langue, "forced": False}}


# films : une ligne toutes les 10 minutes sur 21 jours (3 024 lignes, 1 008 dans la fenêtre de 7 jours) ; le sous-titre du film 77, à 5 jours,
# est la 721e ligne : hors des 400 premières
FILMS = [ligne(T - 600 * i, 77 if i == 720 else 1000 + i, langue="fr" if i == 720 else "en") for i in range(3024)]
EPISODES = [ligne(T - 3600 * i, 500 + i, "sonarrEpisodeId") for i in range(30)]


def faux_bazarr(req, timeout=None):
    u = urllib.parse.urlsplit(req.full_url)
    q = dict(urllib.parse.parse_qsl(u.query))
    PAGES.append((u.path.replace("/api", ""), int(q["start"]), int(q["length"]), req.get_header("X-api-key")))
    src = FILMS if u.path.endswith("/movies/history") else EPISODES
    return io.BytesIO(json.dumps({"data": src[int(q["start"]):int(q["start"]) + int(q["length"])], "total": len(src)}).encode())


dc.urllib.request.urlopen = faux_bazarr
avis = []
h = dc.bazarr_historique(T - 7 * 86400, avertir=avis)
verifier("M4 : le sous-titre français à 5 jours (721e ligne de l'historique) est lu : la fenêtre de 7 jours est couverte",
         [int(x) for x in h.get(("radarr", 77), [])] == [int(T - 600 * 720)])
verifier("M4 : pagination jusqu'à la fenêtre, pas au-delà : 3 pages de 400 pour les films (1 200 lignes sur 3 024), 1 pour les épisodes",
         [(c, s_) for c, s_, _, _ in PAGES] == [("/movies/history", 0), ("/movies/history", 400), ("/movies/history", 800), ("/episodes/history", 0)]
         and all(l == 400 and k == "cle-d-essai" for _, _, l, k in PAGES) and avis == [])
verifier("M4 : épisodes : fin de l'historique atteinte en une page", len([k for k in h if k[0] == "sonarr"]) == 30)
del PAGES[:]
h = dc.bazarr_historique(T - 7 * 86400, pages_max=1, avertir=avis)
verifier("M4 : borne atteinte avant la fenêtre : arrêt, et c'est dit (pas de lecture sans fin)",
         len([p for p in PAGES if p[0] == "/movies/history"]) == 1 and ("radarr", 77) not in h and len(avis) == 1
         and "films lu sur 400 lignes seulement" in avis[0])
del PAGES[:]
rb = dc.releve(7, T, arrs, None, kodi)
verifier("M4 : releve(--jours 7) demande la fenêtre à Bazarr (3 pages de films), sans erreur",
         len([p for p in PAGES if p[0] == "/movies/history"]) == 3 and rb["erreurs"] == [])
del PAGES[:]
dc.releve(1, T, arrs, None, kodi)
verifier("M4 : fenêtre d'un jour : une seule page par historique (pas de lecture inutile)", [(c, s_) for c, s_, _, _ in PAGES] == [("/movies/history", 0), ("/episodes/history", 0)])
dc.BAZARR_PAGES_MAX = 1
rb = dc.releve(7, T, arrs, None, kodi)
verifier("M4 : borne atteinte dans releve : dit dans « erreurs »", any("lu sur 400 lignes seulement" in e for e in rb["erreurs"]))
dc.BAZARR_PAGES_MAX = 25

TMP = tempfile.mkdtemp(prefix="delais-chaine-test-")
with open(TMP + "/20261228.jsonl", "w", encoding="utf-8") as f:
    f.write(json.dumps({"t": T - 50, "genre": "movie", "dossier": "smb://10.0.0.10/media/movies/Film A (2020) {tmdb-1}/"}) + "\n")
    f.write(json.dumps({"t": T - 40, "genre": "tv", "dossier": "smb://10.0.0.10/trident/series/Série/Season 01/"}) + "\n")
    f.write(json.dumps({"t": T - 30, "francise": "movie", "id": 1}) + "\nligne illisible\n")
with open(TMP + "/20261101.jsonl", "w", encoding="utf-8") as f:
    f.write(json.dumps({"t": T - 57 * 86400, "dossier": "smb://10.0.0.10/media/movies/Vieux/"}) + "\n")
open(TMP + "/nfo-crees.journal", "w").close()
verifier("journal Kodi : dossier du titre (film, saison d'une série), lignes sans dossier et fichiers anciens ignorés",
         dc.kodi_passages(T - 7 * 86400, TMP) == [(T - 50, "Film A (2020) {tmdb-1}"), (T - 40, "Série")])
verifier("dossier d'un chemin importé", dc._dossier_titre("/data/library/tv/Série/Season 01/x.mkv") == "Série" and dc._dossier_titre("") == "")
verifier("usage : option inconnue ou fenêtre absurde -> code 2", dc.main(["--jours", "0"]) == 2 and dc.main(["--tout"]) == 2)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(bilan())
