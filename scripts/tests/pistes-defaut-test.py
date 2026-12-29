#!/usr/bin/env python3
"""Essai HORS LIGNE de scripts/qualite/pistes-defaut.py (st-suite-20261228) : rapport des pistes par défaut contraires aux préférences.
Jamais la vraie bibliothèque : faux Radarr et faux Sonarr HTTP sur la boucle locale (GET seulement, toute autre méthode est notée),
faux ffprobe (carte chemin -> pistes, appels tracés), dossier de données temporaire, fausse écoute des langues.

1. règles : mêmes catégories et même langue voulue que scripts/pistes-audio.py (parité) ; préférences de la maison
2. jugement d'un fichier : contredit, sans drapeau, langue absente, non jugé, commentaire, français forcé, langue entendue
3. bout à bout : rapport, épisodes regroupés, AllDebrid non lu, hors périmètre jamais lu, cache (2e passage : aucun ffprobe ; fichier
   changé : relu seul), --limite, --sans-cache, --simuler n'écrit pas de rapport, --appliquer l'écrit, panne d'ensemble non mise en cache,
   aucune écriture vers Radarr/Sonarr, --retour
usage : python3 -I pistes-defaut-test.py"""
import http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(ICI, ".."))
SCRIPT = os.path.join(SCRIPTS, "qualite", "pistes-defaut.py")
T = tempfile.mkdtemp(prefix="pistes-defaut-essai-")
for v in [k for k in os.environ if k.startswith("PISTES_DEFAUT_")]:
    os.environ.pop(v)
os.environ["PISTES_DEFAUT_DONNEES"] = T + "/fonctions/pistes-defaut"
sp = importlib.util.spec_from_file_location("pd", SCRIPT); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:1200] if detail != "" and not cond else ""), flush=True)


print("1. règles")
verif("prise de vues réelles anglaise : VO anglaise + ST FR", M.regle(False, False, "eng") == ("vo-stfr", "eng", True))
verif("film français : VF, pas de sous-titres voulus", M.regle(False, False, "fre") == ("francais", "fre", False))
verif("animé : japonais + ST FR", M.regle(True, True, "jpn") == ("anime", "jpn", True) and M.regle(True, True, "und")[1] == "jpn")
verif("dessin animé occidental : anglais + ST FR", M.regle(True, False, "eng") == ("dessin-anime", "eng", True))
verif("dessin animé français : VF", M.regle(True, False, "fre") == ("dessin-anime", "fre", False))
verif("film japonais en prises de vues réelles : VO japonaise + ST FR", M.regle(False, True, "jpn") == ("vo-stfr", "jpn", True))
verif("langue d'origine inconnue : non jugé", M.regle(False, False, "und") == ("inconnue", None, False))
sys.path.insert(0, SCRIPTS)
try:
    spa = importlib.util.spec_from_file_location("pa", os.path.join(SCRIPTS, "pistes-audio.py")); PA = importlib.util.module_from_spec(spa); spa.loader.exec_module(PA)
    ecarts = [(a, j, vo) for a in (False, True) for j in (False, True) for vo in ("eng", "fre", "jpn", "kor", "spa")
              if (PA.regle(a, j, vo)[0], PA.regle(a, j, vo)[1][0]) != M.regle(a, j, vo)[:2]]
    verif("parité avec pistes-audio.py (catégorie et première langue voulue, 20 cas)", ecarts == [], ecarts)
    verif("mêmes langues d'origine que pistes-audio.py", M.ORIGINES == PA.ISO1_2)
except Exception as x:
    verif("pistes-audio.py chargé pour la parité", False, repr(x))
verif("ffprobe réel : dans le conteneur Bazarr, nice 19, ionice idle, 60 s au plus",
      M.FFPROBE == ["docker", "exec", "media-bazarr", "nice", "-n", "19", "ionice", "-c3", "timeout", "60", "ffprobe"], M.FFPROBE)

print("2. jugement d'un fichier")


def son(langue, defaut=False, titre="", comment=False):
    return {"codec_type": "audio", "codec_name": "ac3", "disposition": {"default": int(defaut), "comment": int(comment)}, "tags": {"language": langue, "title": titre}}


def st(langue, defaut=False, force=False, titre=""):
    return {"codec_type": "subtitle", "codec_name": "subrip", "disposition": {"default": int(defaut), "forced": int(force)}, "tags": {"language": langue, "title": titre}}


def sonde(*pistes_):
    return {"streams": [{"index": 0, "codec_type": "video"}] + [dict(p, index=i + 1) for i, p in enumerate(pistes_)]}


def J(voulue, st_fr, *pistes_, entendues=None):
    return [(c["quoi"], c["niveau"]) for c in M.juger(voulue, st_fr, M.pistes(sonde(*pistes_), entendues))]


verif("VO par défaut + ST FR par défaut : conforme", J("eng", True, son("eng", True), son("fre"), st("fre", True)) == [])
verif("VF par défaut alors que la VO est là : contredit", J("eng", True, son("fre", True), son("eng")) == [("son", "contredit")])
c = M.juger("eng", True, M.pistes(sonde(son("fre", True), son("eng"))))
verif("le constat dit la piste par défaut et la piste attendue", c[0]["texte"] == "son par défaut : français (piste 1) ; attendu : anglais (piste 2)", c)
verif("deux pistes par défaut : la première compte", J("eng", False, son("fre", True), son("eng", True)) == [("son", "contredit")]
      and J("eng", False, son("eng", True), son("fre", True)) == [])
verif("aucun drapeau, VO en premier : conforme", J("eng", False, son("eng"), son("fre")) == [])
verif("aucun drapeau, VF en premier : sans drapeau", J("eng", False, son("fre"), son("eng")) == [("son", "sans-drapeau")])
verif("VF seule : langue absente, pas une affaire de drapeau, sous-titres non jugés", J("eng", True, son("fre", True), st("eng", True)) == [("son", "absente")])
verif("commentaire par défaut : contredit", J("eng", False, son("eng", True, "Director's Commentary"), son("eng")) == [("son", "contredit")]
      and J("eng", False, son("eng", True, comment=True), son("eng")) == [("son", "contredit")])
verif("pistes sans étiquette : non jugé", J("eng", False, son("und", True), son("")) == [("son", "non-juge")])
verif("film français, VO par défaut : contredit", J("fre", False, son("eng", True), son("fre")) == [("son", "contredit")])
verif("film français, VF par défaut : conforme, sous-titres non jugés", J("fre", False, son("fre", True), st("eng", True)) == [])
verif("animé, VF par défaut alors que le japonais est là : contredit", J("jpn", True, son("fre", True), son("jpn")) == [("son", "contredit")])
verif("étiquettes « fra », « fr », « fr-CA », « ja » reconnues", J("jpn", True, son("ja", True), son("fra"), st("fr-CA", True)) == []
      and J("fre", False, son("fr", True)) == [])
verif("ST anglais par défaut alors que le français complet est là : contredit", J("eng", True, son("eng", True), st("eng", True), st("fre")) == [("st", "contredit")])
verif("ST français FORCÉ par défaut alors que le complet est là : contredit",
      J("eng", True, son("eng", True), st("fre", True, True), st("fre")) == [("st", "contredit")]
      and J("eng", True, son("eng", True), st("fre", True, titre="Français (forcés)"), st("fre")) == [("st", "contredit")])
verif("ST français forcé par défaut, pas de complet intégré : rien à dire", J("eng", True, son("eng", True), st("fre", True, True)) == [])
verif("ST français complet sans drapeau : sans drapeau", J("eng", True, son("eng", True), st("eng"), st("fre")) == [("st", "sans-drapeau")])
verif("aucun ST français intégré, aucun drapeau : rien à dire (un .fr.srt externe n'a pas de drapeau)", J("eng", True, son("eng", True), st("eng")) == [])
verif("ST anglais par défaut, aucun français intégré : contredit, et c'est dit",
      "aucun français complet intégré" in M.juger("eng", True, M.pistes(sonde(son("eng", True), st("eng", True))))[0]["texte"])
verif("langue ENTENDUE : piste étiquetée français mais entendue anglaise -> conforme", J("eng", False, son("fre", True), son("eng"), entendues={0: "eng", 1: "fre"}) == [])
verif("niveau du fichier : le plus grave", M.niveau([{"niveau": "sans-drapeau"}, {"niveau": "contredit"}]) == "contredit" and M.niveau([]) == "conforme")
verif("périmètre : bibliothèque oui ; dossiers privés du Trident, autres chemins et « .. » non",
      not M.hors_perimetre("/data/library/movies/A/a.mkv") and not M.hors_perimetre("/data/trident/series/S/e.mkv")
      and M.hors_perimetre("/data/trident/Dossier privé 1/x.mkv") and M.hors_perimetre("/srv/media/trident/Dossier privé 2/x.mkv")
      and M.hors_perimetre("/data/library/../../etc/passwd") and M.hors_perimetre("/etc/passwd") and M.hors_perimetre(""))

# cache écrit en route : toutes les SAUVE_TOUS_LES nouvelles lectures (ici 2), jamais sans la fonction d'écriture
_l, _s, _n = M.lister, M.sonder, M.SAUVE_TOUS_LES
M.lister = lambda films, series: [{"genre": "film", "groupe": "G%d" % k, "titre": "G%d" % k, "etiquette": "", "chemin": "/data/library/movies/G%d.mkv" % k,
                                   "taille": k, "date": "d", "categorie": "vo-stfr", "voulue": "eng", "st_fr": True} for k in range(5)]
M.sonder = lambda chemin: (sonde(son("eng", True)), None)
M.SAUVE_TOUS_LES = 2
ecrits = []
OPT = {"limite": 0, "duree_max": 20, "debrid": False, "films": True, "series": True}
r_, cache_ = M.collecter(OPT, sauver=lambda c_: ecrits.append(len(c_)))
verif("cache écrit en route toutes les 2 lectures (2 puis 4 fichiers), complet à la fin (5)", ecrits == [2, 4] and len(cache_) == 5, (ecrits, len(cache_)))
r_, cache_ = M.collecter(OPT)
verif("sans fonction d'écriture (--sans-cache) : rien n'est écrit en route", len(cache_) == 5 and not os.path.exists(M.DONNEES))
M.lister, M.sonder, M.SAUVE_TOUS_LES = _l, _s, _n

print("3. bout à bout (faux Radarr, faux Sonarr, faux ffprobe)")
BIB = T + "/bib"; os.makedirs(BIB + "/movies/F10"); os.makedirs(BIB + "/movies/F1")
open(BIB + "/movies/F1/F1.mkv", "w").write("vidéo d'essai")
os.symlink("/mnt/debrid/alldebrid/__all__/F10/F10.mkv", BIB + "/movies/F10/F10.mkv")


def film(i, orig="English", genres=("Action",), chemin=None, taille=1000):
    return {"id": i, "title": "F%d" % i, "year": 2020, "hasFile": True, "originalLanguage": {"name": orig}, "genres": list(genres),
            "movieFile": {"path": chemin or "/data/library/movies/F%d/F%d.mkv" % (i, i), "size": taille + i, "dateAdded": "2026-12-01T10:00:00Z"}}


FILMS = [film(1), film(2), film(3), film(4, "French"), film(5, "French"), film(6, "Japanese", ("Animation",)), film(7, "English", ("Animation",)),
         film(8), film(9), film(10), film(11, chemin="/data/trident/Dossier privé 1/F11.mkv"), film(12), film(13),
         dict(film(14), hasFile=False)]
SERIES = [{"id": 5, "title": "Animé Essai", "seriesType": "anime", "genres": ["Animation"], "originalLanguage": {"name": "Japanese"}, "statistics": {"episodeFileCount": 4}},
          {"id": 6, "title": "Série Vide", "seriesType": "standard", "genres": [], "originalLanguage": {"name": "English"}, "statistics": {"episodeFileCount": 0}}]
EPISODES = {5: [{"id": 50 + k, "path": "/data/library/tv/Animé Essai/Season 01/Animé Essai - S01E0%d.mkv" % k, "size": 500 + k, "dateAdded": "2026-12-02T10:00:00Z"} for k in (1, 2, 3, 4)]}
P = "/data/library/movies/F%d/F%d.mkv"
CARTE = {
    P % (1, 1): sonde(son("fre", True), son("eng")),
    P % (2, 2): sonde(son("eng", True), son("fre"), st("eng", True), st("fre")),
    P % (3, 3): sonde(son("eng", True), st("fre", True, True), st("fre")),
    P % (4, 4): sonde(son("eng", True), son("fre")),
    P % (5, 5): sonde(son("fre", True)),
    P % (6, 6): sonde(son("fre", True), son("jpn"), st("fre", True)),
    P % (7, 7): sonde(son("fre", True), son("eng"), st("fre", True)),
    P % (8, 8): sonde(son("fre", True)),
    P % (9, 9): sonde(son("eng"), son("fre"), st("fre")),
    P % (12, 12): sonde(son("fre", True), son("eng"), st("fre", True)),
    P % (13, 13): "ERREUR",
}
for e in EPISODES[5]:
    CARTE[e["path"]] = sonde(son("fre", True), son("jpn"), st("fre", True))
CARTE[EPISODES[5][3]["path"]] = sonde(son("jpn", True), son("fre"), st("fre", True))       # S01E04 : conforme
FCARTE, FLOG = T + "/carte.json", T + "/ffprobe.log"
json.dump(CARTE, open(FCARTE, "w"))
FAUX = T + "/faux-ffprobe.py"
open(FAUX, "w").write("import json, sys\nopen(%r, 'a').write(sys.argv[-1] + '\\n')\nd = json.load(open(%r)).get(sys.argv[-1])\n"
                      "if d is None or d == 'ERREUR':\n    sys.stderr.write('Invalid data found when processing input\\n'); sys.exit(1)\nprint(json.dumps(d))\n" % (FLOG, FCARTE))
REQ = []


class Arr(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _tout(self):
        REQ.append((self.command, self.path))
        if self.command != "GET" or self.headers.get("X-Api-Key") != "cle-factice":
            self.send_response(405); self.end_headers(); return
        p = self.path
        if p == "/radarr/movie":
            d = FILMS
        elif p == "/sonarr/series":
            d = SERIES
        elif p.startswith("/sonarr/episodefile?seriesId="):
            d = EPISODES.get(int(p.split("=")[1]), [])
        else:
            self.send_response(404); self.end_headers(); return
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _tout


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Arr); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]
DON = T + "/donnees/pistes-defaut"
ECOUTE = T + "/ecoute.json"
json.dump({"fichiers": {P % (12, 12): {"taille": 1012, "pistes": [{"n": 0, "langue": "eng", "confiance": "haute", "etiquette": "fre"},
                                                                    {"n": 1, "langue": "fre", "confiance": "haute", "etiquette": "eng"}]}}}, open(ECOUTE, "w"))
ENV = dict(os.environ, PISTES_DEFAUT_DONNEES=DON, PISTES_DEFAUT_RADARR_URL=URL + "/radarr", PISTES_DEFAUT_SONARR_URL=URL + "/sonarr",
           PISTES_DEFAUT_CLE="cle-factice", PISTES_DEFAUT_FFPROBE=json.dumps([sys.executable, FAUX]), PISTES_DEFAUT_ENTENDUES=ECOUTE,
           PISTES_DEFAUT_RACINES=json.dumps({"/data/library/": BIB + "/", "/data/trident/films/": T + "/trident-films/", "/data/trident/series/": T + "/trident-series/"}))


def lancer(*a, env=None):
    r = subprocess.run([sys.executable, "-I", SCRIPT] + list(a), capture_output=True, text=True, env=env or ENV, timeout=120)
    return r.returncode, r.stdout + r.stderr


def sondes():
    return [l for l in open(FLOG).read().split("\n") if l] if os.path.exists(FLOG) else []


def arbre(d):
    return sorted((os.path.relpath(os.path.join(r, f), d), os.lstat(os.path.join(r, f)).st_mtime_ns) for r, _, fs in os.walk(d) for f in fs)


bib_av = arbre(BIB)
c, o = lancer("--sans-cache")
verif("sans option : simulation, code 0, rapport sur la sortie standard", c == 0 and "Pistes par défaut : rapport du" in o and "[simulation]" in o, o)
verif("--sans-cache : RIEN n'est écrit (pas même le dossier de données)", not os.path.exists(DON), os.path.exists(DON) and os.listdir(DON))
verif("compte des fichiers : 13 films + 4 épisodes ; AllDebrid non lu 1 ; hors périmètre 1 ; illisible 1",
      "Fichiers : 17 (films 13, épisodes 4)" in o and "sur AllDebrid non lus 1" in o and "illisibles 1" in o and "hors périmètre 1" in o, o)
verif("le fichier AllDebrid et le dossier privé du Trident ne sont JAMAIS lus", not [s for s in sondes() if "F10" in s or "F11" in s or "Privés" in s], sondes())
verif("15 lectures ffprobe (11 films + 4 épisodes)", len(sondes()) == 15, len(sondes()))
verif("contredisent : 9 fichiers", "CONTREDISENT la préférence : 9 fichier(s)" in o, o)
verif("F1 (VO anglaise voulue, VF par défaut)", "  F1 (2020) — son par défaut : français (piste 1) ; attendu : anglais (piste 2)" in o, o)
verif("F2 (sous-titre anglais par défaut)", "  F2 (2020) — sous-titre par défaut : anglais (piste 3) ; attendu : français (piste 4)" in o, o)
verif("F3 (français forcé par défaut)", "  F3 (2020) — sous-titre par défaut : français forcé (piste 2) ; attendu : français complet (piste 3)" in o, o)
verif("F4 (film français, VO par défaut)", "  F4 (2020) — son par défaut : anglais (piste 1) ; attendu : français (piste 2)" in o, o)
verif("F6 (animé, VF par défaut)", "  F6 (2020) — son par défaut : français (piste 1) ; attendu : japonais (piste 2)" in o, o)
verif("F7 (dessin animé occidental, VF par défaut)", "  F7 (2020) — son par défaut : français (piste 1) ; attendu : anglais (piste 2)" in o, o)
verif("épisodes d'une série regroupés sur une ligne (3 sur 4 : S01E04 est conforme)",
      "  Animé Essai — 3 épisode(s) (S01E01, S01E02, S01E03) : son par défaut : français ; attendu : japonais" in o and "S01E04" not in o, o)
verif("conformes, VF seule et langue entendue : pas dans la liste", not any(("  F%d (2020) —" % k) in o.split("Sans drapeau")[0] for k in (5, 8, 9, 12)), o)
verif("F9 : compté « sans drapeau », listé seulement avec --tout", "Sans drapeau là où la préférence en voudrait un : 1 fichier(s) (liste : --tout)" in o and "F9 (2020) —" not in o, o)
verif("rangé par catégorie", all(("[%s]" % M.CATEGORIES[k]) in o for k in ("vo-stfr", "francais", "anime", "dessin-anime")), o)
verif("illisible dit, sans arrêter le reste", "F13 (2020) — ffprobe code 1" in o, o)
c, o2 = lancer("--tout", "--sans-cache")
verif("--tout : « sans drapeau » listé", "  F9 (2020) — aucun sous-titre par défaut ; français complet présent (piste 3)" in o2, o2)

open(FLOG, "w").close()
c, o = lancer("--simuler")
verif("--simuler : écrit le cache seulement, pas de rapport", c == 0 and sorted(os.listdir(DON)) == [".verrou", "cache.json"], os.listdir(DON))
verif("données en 0700", (os.stat(DON).st_mode & 0o777) == 0o700, oct(os.stat(DON).st_mode))
n1 = len(sondes())
c, o_b = lancer("--simuler")
verif("2e passage : AUCUNE lecture ffprobe (tout vient du cache), même rapport",
      len(sondes()) == n1 == 15 and "15 depuis le cache, 0 lus à ce passage" in o_b and o_b.split("\n", 2)[2] == o.split("\n", 2)[2], (len(sondes()), o_b[:300]))
FILMS[4]["movieFile"]["size"] = 4242                      # F5 remplacé (taille) : relu, lui seul
CARTE[P % (5, 5)] = sonde(son("eng", True), son("fre")); json.dump(CARTE, open(FCARTE, "w"))
c, o = lancer("--simuler")
verif("fichier changé (taille) : relu, lui seul, et jugé de nouveau", sondes()[n1:] == [P % (5, 5)] and "CONTREDISENT la préférence : 10 fichier(s)" in o
      and "  F5 (2020) — son par défaut : anglais (piste 1) ; attendu : français (piste 2)" in o, (sondes()[n1:], o))
FILMS[0]["movieFile"]["dateAdded"] = "2026-12-28T10:00:00Z"   # F1 réimporté (date) : relu
n2 = len(sondes()); lancer("--simuler")
verif("fichier changé (date d'ajout) : relu, lui seul", sondes()[n2:] == [P % (1, 1)], sondes()[n2:])
n3 = len(sondes()); lancer("--simuler", "--films")
verif("erreur de lecture gardée en cache (pas relue avant 7 jours)", len(sondes()) == n3, sondes()[n3:])
cache = json.load(open(DON + "/cache.json"))
verif("cache : 15 fichiers, erreur de F13 notée, épisodes gardés après un passage --films", len(cache["fichiers"]) == 15
      and cache["fichiers"][P % (13, 13)].get("erreur") and EPISODES[5][0]["path"] in cache["fichiers"], len(cache["fichiers"]))
c, o = lancer("--appliquer")
verif("--appliquer : rapport.txt et rapport.json écrits sous les données", c == 0 and {"rapport.json", "rapport.txt"} <= set(os.listdir(DON)) and "rapport écrit" in o, o)
r = json.load(open(DON + "/rapport.json"))
verif("rapport.json : compteurs, catégories, liste complète", r["compteurs"]["fichiers"] == 17 and len(r["contredisent"]) == 10
      and r["par_categorie"]["anime"] == {"contredit": 4, "conforme": 1} and all(x["constats"] for x in r["contredisent"]), r["par_categorie"])
verif("rapport.txt : tout listé (comme --tout)", "F9 (2020) — aucun sous-titre par défaut" in open(DON + "/rapport.txt", encoding="utf-8").read())

DON2 = T + "/donnees2/pistes-defaut"; open(FLOG, "w").close()
c, o = lancer("--simuler", "--limite", "4", env=dict(ENV, PISTES_DEFAUT_DONNEES=DON2))
verif("--limite 4 : 4 lectures, le reste dit « à lire »", len(sondes()) == 4 and "4 lus à ce passage) ; restent à lire 11" in o and "pas encore lus" in o, o)
c, o = lancer("--simuler", "--limite", "4", env=dict(ENV, PISTES_DEFAUT_DONNEES=DON2))
verif("passage suivant : 4 de plus (le cache garde les premiers)", len(sondes()) == 8 and "4 depuis le cache, 4 lus à ce passage) ; restent à lire 7" in o, o)
c, o = lancer("--simuler", "--series", "--limite", "0", env=dict(ENV, PISTES_DEFAUT_DONNEES=DON2))
verif("--series : épisodes seulement", "Fichiers : 4 (films 0, épisodes 4)" in o and "F1 (2020)" not in o, o)
DON3 = T + "/donnees3/pistes-defaut"; open(FLOG, "w").close()
PANNE = T + "/panne.py"; open(PANNE, "w").write("import sys\nopen(%r, 'a').write(sys.argv[-1] + '\\n')\nsys.stderr.write('Error response from daemon: container is not running\\n'); sys.exit(1)\n" % FLOG)
c, o = lancer("--simuler", env=dict(ENV, PISTES_DEFAUT_DONNEES=DON3, PISTES_DEFAUT_FFPROBE=json.dumps([sys.executable, PANNE])))
c3 = json.load(open(DON3 + "/cache.json"))["fichiers"]
verif("panne d'ensemble (conteneur arrêté) : lecture arrêtée après 5 erreurs, dite, RIEN gardé en cache",
      c == 0 and len(sondes()) == 5 and "LECTURE ARRÊTÉE : 5 lectures en erreur de suite" in o and c3 == {} and "illisibles 0" in o and "restent à lire 15" in o, (o, c3))
c, o = lancer("--debrid", "--sans-cache")
verif("--debrid : le fichier AllDebrid est lu aussi (ici illisible : absent de la carte)", "sur AllDebrid non lus 0" in o and P % (10, 10) in sondes(), o)

verif("Radarr et Sonarr : GET seulement, aucune écriture", REQ and all(m == "GET" for m, _p in REQ), [x for x in REQ if x[0] != "GET"][:5])
verif("bibliothèque d'essai intacte (rien créé, rien modifié, lien AllDebrid non suivi)", arbre(BIB) == bib_av)
c, o = lancer("--inconnu"); c2, _ = lancer("--simuler", "--appliquer"); c3_, _ = lancer("--limite", "beaucoup")
verif("option inconnue, modes contradictoires, limite illisible : code 2", (c, c2, c3_) == (2, 2, 2), (c, c2, c3_))
c, o = lancer("--retour")
verif("--retour : dossier de données supprimé, rien d'autre", c == 0 and not os.path.exists(DON) and arbre(BIB) == bib_av, o)
c, o = lancer("--retour", env=dict(ENV, PISTES_DEFAUT_DONNEES=T + "/bib"))
verif("--retour refuse un dossier qui n'est pas le sien", c == 2 and os.path.exists(BIB + "/movies/F1/F1.mkv"), o)
src = open(SCRIPT, encoding="utf-8").read()
verif("le script ne sait faire que GET et ne lance ni mkvpropedit, ni ffmpeg, ni mkvmerge", 'method="GET"' in src
      and not any(m in src for m in ("mkvpropedit", "ffmpeg", "mkvmerge", '"POST"', '"PUT"', '"DELETE"', '"PATCH"', "os.remove", "os.rename(")))
srv.shutdown()
shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
