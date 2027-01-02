#!/usr/bin/env python3
"""Suppression depuis la page : aucune écriture directe dans la bibliothèque Kodi (remediation-suppression-verrou-kodi, 27/12/2026).

Défaut P2 de la matrice d'audit du 26/12 : serveur.supprimer appelait kodi_retirer (VideoLibrary.RemoveMovie/RemoveTVShow) sans tenir
compte de KODI-VERROU ni d'une lecture en cours. Attendu : une ligne « Delete » dans data/biblio-file.jsonl (format de biblio._supprimer),
traitée par scripts/kodi-biblio-file.py sous KODI-VERROU et hors lecture.

Essai HORS LIGNE : les fonctions sont extraites de serveur.py (ast) et exécutées avec de faux Radarr/Sonarr/Kodi ; rien n'est importé du
serveur, aucune requête réseau, rien n'est écrit hors d'un dossier temporaire. Le consommateur kodi-biblio-file.py est simulé de même
(main() extrait, faux rpc), pour vérifier qu'il diffère bien la ligne quand le verrou est pris ou qu'une lecture est en cours.
usage : python3 -I suppression-verrou-kodi-test.py [--app <dossier app>] [--scripts <dossier scripts>]   code 0 : tout vert."""
import argparse, ast, json, os, shutil, sys, tempfile, threading, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
P = argparse.ArgumentParser()
P.add_argument("--app", default=os.path.join(PILE, "config", "demandes", "app"))
P.add_argument("--scripts", default=os.path.join(PILE, "scripts"))
A = P.parse_args()
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond)
    KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + ("" if cond or not detail else " : " + str(detail)[:300]), flush=True)


def extraire(chemin, noms):
    arbre = ast.parse(open(chemin, encoding="utf-8").read())
    garde = [n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name in noms]
    return compile(ast.Module(body=garde, type_ignores=[]), chemin, "exec"), {n.name for n in garde}


class Erreur(Exception):
    def __init__(self, m, code=""):
        super().__init__(m)


D = tempfile.mkdtemp(prefix="suppr-verrou-kodi-")
try:
    # ------------------------------------------------------------ 1. producteur : serveur.supprimer
    code, trouves = extraire(os.path.join(A.app, "serveur.py"), {"supprimer", "file_biblio_retrait", "kodi_retirer", "libelle", "_tourner_file_biblio"})
    verif("serveur.py : supprimer() présent", "supprimer" in trouves)

    def monde(protege=True, fichiers=("/data/library/movies/Film (2020)/Film.mkv",)):
        g = {"__builtins__": __builtins__, "os": os, "json": json, "time": time, "Erreur": Erreur, "VERROU": threading.Lock(),
             "FILE_BIBLIO": os.path.join(D, "biblio-file.jsonl"), "FILE_BIBLIO_MAX": 4194304, "FILE_BIBLIO_PLEINE": [0],   # rotation-file-kodi v2 (_tourner_file_biblio, extraite si présente)
             "BASE_KODI_OK": "smb://10.0.0.10/media/", "journal_": [], "kodi_": [], "arr_": []}
        g["protection"] = lambda genre, t: (True, "") if protege else (False, "refus d'essai")
        g["file_attente"] = lambda genre: []
        g["fichiers_titre"] = lambda genre, t: list(fichiers)
        g["arr"] = lambda genre, chemin, methode="GET", corps=None: g["arr_"].append((methode, chemin))

        def kodi(m, params=None):
            g["kodi_"].append(m)
            if m == "VideoLibrary.GetMovies":
                return {"movies": [{"movieid": 7, "uniqueid": {"tmdb": "11"}, "file": "smb://10.0.0.10/media/movies/Film (2020)/Film.mkv"}]}
            if m == "VideoLibrary.GetTVShows":
                return {"tvshows": [{"tvshowid": 3, "uniqueid": {"tvdb": "22"}, "file": "smb://10.0.0.10/media/tv/Serie/"}]}
            if m == "Player.GetActivePlayers":
                return [{"playerid": 1}]          # une lecture est en cours sur la box
            return "OK"
        g["kodi"] = kodi
        g["kodi_en_lecture"] = lambda: True
        g["journaliser"] = lambda source, genre, nom, quoi: g["journal_"].append(quoi)
        g["log"] = lambda m: None
        g["affiche"] = lambda t, large=False: ""
        g["notes"] = types.SimpleNamespace(enregistrer_suppression=lambda *a, **k: None)
        if "libelle" not in trouves:
            g["libelle"] = lambda t: t.get("title", "?")
        exec(code, g)
        return g

    if os.path.exists(os.path.join(D, "biblio-file.jsonl")):
        os.unlink(os.path.join(D, "biblio-file.jsonl"))
    film = {"id": 5, "tmdbId": 11, "title": "Film", "year": 2020, "path": "/data/library/movies/Film (2020)"}
    g = monde()
    ok, msg = g["supprimer"]("movie", film, "web")
    ecritures = [m for m in g["kodi_"] if not m.startswith(("VideoLibrary.Get", "Player.Get", "JSONRPC."))]
    verif("film : suppression acceptée", ok, msg)
    verif("film : aucune écriture directe dans Kodi pendant une lecture (Remove*/Scan)", not ecritures, ecritures)
    verif("film : aucun appel Kodi du tout depuis la page", not g["kodi_"], g["kodi_"])
    verif("film : Radarr supprime bien le titre", any(m == "DELETE" and c.startswith("movie/5?deleteFiles=true") for m, c in g["arr_"]), g["arr_"])
    lignes = [json.loads(l) for l in open(g["FILE_BIBLIO"], encoding="utf-8")] if os.path.exists(g["FILE_BIBLIO"]) else []
    verif("film : une ligne « Delete » dans biblio-file.jsonl", len(lignes) == 1 and lignes[0].get("ev") == "Delete", lignes)
    if lignes:
        l = lignes[0]
        verif("film : ligne au format de biblio._supprimer", l.get("genre") == "movie" and l.get("tmdb") == 11 and l.get("dossier") == film["path"]
              and l.get("anciens") == ["/data/library/movies/Film (2020)/Film.mkv"] and l.get("nouveaux") == [] and l.get("upgrade") is False, l)
    verif("film : message clair, sans promettre un retrait déjà fait", "retirée de la box" not in msg and "box" in msg, msg)
    verif("film : journal « supprimé »", g["journal_"] == ["supprimé"], g["journal_"])

    if os.path.exists(g["FILE_BIBLIO"]):
        os.unlink(g["FILE_BIBLIO"])
    serie = {"id": 9, "tmdbId": 33, "tvdbId": 22, "title": "Série", "path": "/data/library/tv/Serie"}
    g = monde(fichiers=["/data/library/tv/Serie/Season 01/S01E01.mkv", "/data/library/tv/Serie/Season 01/S01E02.mkv"])
    ok, msg = g["supprimer"]("tv", serie, "ntfy")
    lignes = [json.loads(l) for l in open(g["FILE_BIBLIO"], encoding="utf-8")] if os.path.exists(g["FILE_BIBLIO"]) else []
    verif("série : aucun appel Kodi depuis la page", ok and not g["kodi_"], g["kodi_"])
    verif("série : ligne « Delete » avec les deux épisodes", len(lignes) == 1 and lignes[0].get("genre") == "tv" and len(lignes[0].get("anciens", [])) == 2, lignes)

    if os.path.exists(g["FILE_BIBLIO"]):
        os.unlink(g["FILE_BIBLIO"])
    g = monde()
    ok, msg = g["supprimer"]("tv", serie, "TV", avec_kodi=False)
    verif("TV (l'add-on retire lui-même la fiche) : ni Kodi ni ligne", ok and not g["kodi_"] and not os.path.exists(g["FILE_BIBLIO"]))

    g = monde(protege=False)
    ok, msg = g["supprimer"]("movie", film, "web")
    verif("titre protégé : refus, rien dans Radarr, ni Kodi ni ligne", not ok and not g["arr_"] and not g["kodi_"] and not os.path.exists(g["FILE_BIBLIO"]))

    if "file_biblio_retrait" in trouves:
        g = monde()
        with open(g["FILE_BIBLIO"], "w") as f:
            f.write("x" * 4194305)
        g["file_biblio_retrait"]("movie", film, [])
        verif("file pleine (> 4 Mio) : tournée en .1, nouvelle ligne seule", os.path.getsize(g["FILE_BIBLIO"] + ".1") == 4194305
              and len(open(g["FILE_BIBLIO"]).read().splitlines()) == 1)
        os.unlink(g["FILE_BIBLIO"] + ".1")
        os.unlink(g["FILE_BIBLIO"])

    # ------------------------------------------------------------ 2. consommateur : kodi-biblio-file.py (simulé, faux rpc)
    cons = os.path.join(A.scripts, "kodi-biblio-file.py")
    src = open(cons, encoding="utf-8").read()
    arbre = ast.parse(src)
    # intégration vague 3 (27/12) : le consommateur de la base a gagné la reprise de rotation (reprise-20261227 : recuperer_rotation, file de
    # reprise, rebuts, essais par dossier) : toutes ses fonctions sont prises, sauf celles que l'essai remplace par des faux (rpc, log, Kodi…).
    FAUX = {"rpc", "log", "env", "existe", "attendre_scan", "fiches", "reporter", "etat", "cle", "completer_nfo"}
    ccode, ctrouves = extraire(cons, {n.name for n in arbre.body if isinstance(n, ast.FunctionDef)} - FAUX)
    consts = [n for n in arbre.body if isinstance(n, ast.ClassDef) or (isinstance(n, ast.Assign) and all(isinstance(c, ast.Name) and c.id in ("STATION", "ARR_KODI", "KODI_LOCAL", "REGROUPEMENT", "ESSAIS_MAX", "REPRISE_NOM", "REJETS_NOM", "INTERNES", "PROPS_M", "PROPS_E") for c in n.targets))]
    film_ligne = {"t": 1, "genre": "movie", "ev": "Delete", "tmdb": 11, "dossier": film["path"], "nouveaux": [], "anciens": ["/data/library/movies/Film (2020)/Film.mkv"], "upgrade": False}

    class _SansMontage:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def passage(verrou_pris, lecture):
        d = os.path.join(D, "c%d%d" % (verrou_pris, lecture))
        os.makedirs(d)
        f = os.path.join(d, "biblio-file.jsonl")
        with open(f, "w") as h:
            h.write(json.dumps(film_ligne) + "\n")
        os.utime(f, (time.time() - 120, time.time() - 120))
        verrou = os.path.join(d, "KODI-VERROU")
        if verrou_pris:
            open(verrou, "w").write("soiree-maison 2026-12-27\n")
        appels = []

        def rpc(m, params=None, timeout=60):
            appels.append(m)
            if m == "Player.GetActivePlayers":
                return [{"playerid": 1}] if lecture else []
            if m == "VideoLibrary.GetMovies":
                return {"movies": [{"movieid": 7, "file": "smb://10.0.0.10/media/movies/Film (2020)/Film.mkv", "title": "Film", "uniqueid": {"tmdb": "11"}}]}
            return "OK"
        g = {"__builtins__": __builtins__, "os": os, "json": json, "time": types.SimpleNamespace(time=time.time, sleep=lambda s: None, strftime=time.strftime),
             "sys": sys, "FILES": [f], "VERROU": verrou, "JOURNAL": os.path.join(d, "j"), "ECHECS": os.path.join(d, "echecs"), "HOTES": ["kodi-faux"],
             "HOTE": None, "rpc": rpc, "log": lambda m: None, "existe": lambda p: False, "attendre_scan": lambda limite=180: True,
             "fiches": lambda genre, dossier: [dict(m, _id=m["movieid"]) for m in rpc("VideoLibrary.GetMovies")["movies"]],
             "reporter": lambda *a: "", "etat": lambda f: {}, "cle": lambda genre, f: "11", "completer_nfo": lambda *a: None,
             "verrous": types.SimpleNamespace(surveiller=lambda *a, **k: None),
             # fiches-montage-absent-20261230 : traiter() fige les montages pour l'inventaire et les relit avant le retrait (lib_commun) ;
             # ici aucun disque n'est absent, rien n'est lu de la station
             "lc": types.SimpleNamespace(passage_montages=_SansMontage,
                                         montage_absent=lambda *a, **k: None, chemin_lisible=lambda p, **k: p)}
        exec(compile(ast.Module(body=consts, type_ignores=[]), cons, "exec"), g)
        exec(ccode, g)
        sys.argv = ["kodi-biblio-file.py", "--appliquer"]
        g["main"]()
        reste = open(f).read() if os.path.exists(f) else ""
        return appels, reste, os.path.exists(verrou)

    appels, reste, v = passage(True, False)
    verif("consommateur : KODI-VERROU pris -> ligne conservée, aucun retrait", "Delete" in reste and not any(a.startswith("VideoLibrary.Remove") for a in appels), appels)
    verif("consommateur : verrou d'autrui laissé en place", v)
    appels, reste, v = passage(False, True)
    verif("consommateur : lecture en cours -> ligne conservée, aucun retrait", "Delete" in reste and not any(a.startswith("VideoLibrary.Remove") for a in appels), appels)
    appels, reste, v = passage(False, False)
    verif("consommateur : box libre -> RemoveMovie ciblé puis scan du seul dossier", "VideoLibrary.RemoveMovie" in appels and "VideoLibrary.Scan" in appels and reste == "", appels)
    verif("consommateur : KODI-VERROU rendu après traitement", not v)
finally:
    shutil.rmtree(D, ignore_errors=True)

print("bilan : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
