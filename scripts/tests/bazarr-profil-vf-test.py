#!/usr/bin/env python3
"""profil-vf-20261228 : film dont toutes les pistes sont étiquetées français, langue inconnue pour Bazarr. Hors ligne.
Partie 2 (controles-episodes-profils-20261229) : --simuler / --appliquer / --retour de bout en bout contre un faux Bazarr local (qui note
chaque écriture), faux Radarr et Sonarr, titres inventés, dossier temporaire : exceptions décidées par le propriétaire
(config/bazarr-profils-exceptions.json : jamais changé, sauf vers le profil de l'exception ; fichier absent, vide, mal formé) et film en
profil 3 « forcés seulement » qui a aussi un .fr.srt complet (jamais changé pour cela)."""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("p", os.path.join(ICI, "bazarr-profil-audio.py"))
p = importlib.util.module_from_spec(sp); sp.loader.exec_module(p)
ko = 0


def film(langues, pistes=None, original="English"):
    """Profil voulu pour un film sans langue connue de Bazarr ; pistes : langues entendues (confiance haute) ou None."""
    m = {"id": 1, "originalLanguage": {"name": original}, "genres": [],
         "movieFile": {"path": "/x.mkv", "size": 9, "mediaInfo": {"audioLanguages": langues}}}
    p.arr, p.cle = lambda *a: [m], lambda *a: "k"
    etat = {"/x.mkv": {"taille": 9, "pistes": [{"n": i, "langue": l, "confiance": "haute"} for i, l in enumerate(pistes)]}} if pistes else {}
    r, fr, an = p.pistes_films(etat)
    return p.cible([], r[1][0], 1 in fr, 1 in an, False, False, r[1][1])


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else " : %s" % (detail,)))


verif("piste étiquetée français : VF", film("fre") == p.P_VF)
verif("deux pistes françaises : VF", film("fre/fre") == p.P_VF)
verif("français + piste sans étiquette : VO, comme avant", film("fre/und") == p.P_VO)
verif("sans étiquette : VO, comme avant", film("und") == p.P_VO and film("") == p.P_VO)
verif("français + anglais : VO, comme avant", film("fre/eng") == p.P_VO)
verif("étiquette française contredite à l'écoute : VO", film("fre", ["eng"]) == p.P_VO)
verif("production française : rien à chercher", film("fre", None, "French") == p.P_RIEN)

# ---------------------------------------------------------------- 2. exceptions du propriétaire et .fr.srt complet, faux Bazarr
TMP = tempfile.mkdtemp(prefix="bazarr-profil-exceptions-test-")
PROFILS = [{"profileId": n, "name": "Profil %d" % n, "items": []} for n in (1, 2, 3, 4, 5, 6, 7)]
ST_COMPLET = [{"name": "French", "code2": "fr", "code3": "fre", "forced": False, "hi": False, "path": "/data/library/films/Film Forcés Et Complet/Film Forcés Et Complet.fr.srt", "file_size": 91234},
              {"name": "French", "code2": "fr", "code3": "fre", "forced": True, "hi": False, "path": "/data/library/films/Film Forcés Et Complet/Film Forcés Et Complet.fr.forced.srt", "file_size": 812}]
#          id : [titre, profil, langue audio Bazarr, pistes Radarr, sous-titres]
FILMS0 = {1: ["Film Tronqué", 2, "fr", "fre", []],            # règle : 3 ; exception « ne jamais toucher »
          2: ["Film Décidé", 3, "en", "eng", []],             # règle : 2 ; exception vers 5
          3: ["Film Ordinaire", 2, "fr", "fre", []],          # règle : 3, pas d'exception
          4: ["Film Déjà Posé", 5, "fr", "fre", []],          # exception vers 5, déjà posé
          5: ["Film Profil Un", 1, "en", "eng", []],          # profil 1 (jamais géré) ; exception vers 2
          6: ["Film Profil Fantôme", 3, "en", "eng", []],     # exception vers un profil qui n'existe pas
          7: ["Film Forcés Et Complet", 3, "fr", "fre", ST_COMPLET]}   # VF en profil 3 avec un .fr.srt complet : rien à changer
SERIES0 = {1: ["Série Gardée", 2, "fr", "fre", []],           # règle : 7 ; exception « ne jamais toucher »
           2: ["Série Ordinaire", 2, "fr", "fre", []]}        # règle : 7
ETAT = {}
RECU = []   # (méthode, chemin, corps)


def remise():
    ETAT["film"], ETAT["serie"] = json.loads(json.dumps(FILMS0)), json.loads(json.dumps(SERIES0))
    ETAT["film"] = {int(i): v for i, v in ETAT["film"].items()}
    ETAT["serie"] = {int(i): v for i, v in ETAT["serie"].items()}
    del RECU[:]
    shutil.rmtree(TMP + "/journal", ignore_errors=True)


class FauxBazarr(BaseHTTPRequestHandler):
    def _tout(self):
        corps = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        RECU.append((self.command, self.path, corps))
        d = None
        if self.command == "GET" and self.path == "/api/system/languages/profiles":
            d = PROFILS
        elif self.command == "GET" and self.path in ("/api/movies", "/api/series"):
            t, c = ("film", "radarrId") if self.path == "/api/movies" else ("serie", "sonarrSeriesId")
            d = {"data": [{c: i, "title": v[0], "profileId": v[1], "audio_language": [{"code2": v[2]}], "subtitles": v[4],
                           "missing_subtitles": []} for i, v in sorted(ETAT[t].items())]}
        elif self.command == "POST" and self.path in ("/api/movies", "/api/series"):
            q = urllib.parse.parse_qs(corps)
            t, c = ("film", "radarrid") if self.path == "/api/movies" else ("serie", "seriesid")
            for i in q[c]:
                ETAT[t][int(i)][1] = int(q["profileid"][0])
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200 if d is not None else 204)
        self.end_headers()
        if d is not None:
            self.wfile.write(json.dumps(d).encode())

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _tout

    def log_message(self, *a):
        pass


def faux_arr(base, k, chemin):
    if chemin == "/movie":
        return [{"id": i, "originalLanguage": {"name": "English"}, "genres": [],
                 "movieFile": {"path": "/f/%d.mkv" % i, "size": 9, "mediaInfo": {"audioLanguages": v[3]}}} for i, v in FILMS0.items()]
    if chemin == "/series":
        return [{"id": i, "originalLanguage": {"name": "English"}, "genres": []} for i in SERIES0]
    sid = int(chemin.split("=")[1])
    return [{"path": "/s/%d/%d.mkv" % (sid, n), "size": 9, "mediaInfo": {"audioLanguages": SERIES0[sid][3]}} for n in range(4)]


srv = ThreadingHTTPServer(("127.0.0.1", 0), FauxBazarr)
threading.Thread(target=srv.serve_forever, daemon=True).start()
p.URL = "http://127.0.0.1:%d" % srv.server_port
p.arr, p.cle = faux_arr, lambda nom="BAZARR_API_KEY": "cle-de-test"
p.LE.charger = lambda chemin=None: {}
p.JOURNAL_DIR, p.JOURNAL, p.COMPTE = TMP + "/journal", TMP + "/journal/journal.tsv", TMP + "/journal/injoignable.compte"
p.EXCEPTIONS = TMP + "/exceptions.json"
EXC = [{"type": "film", "id": 1, "titre": "Film Tronqué", "profil": None, "raison": "sous-titre\ttronqué,\nreprise à la main", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "film", "id": 2, "titre": "Film Décidé", "profil": 5, "raison": "essai inventé", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "film", "id": 4, "titre": "Film Déjà Posé", "profil": 5, "raison": "déjà posé", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "film", "id": 5, "titre": "Film Profil Un", "profil": 2, "raison": "hors profils gérés", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "film", "id": 6, "titre": "Film Profil Fantôme", "profil": 99, "raison": "profil absent", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "film", "id": 999, "titre": "Film Parti", "profil": None, "raison": "identifiant inconnu", "decide_le": "2026-12-29", "par": "le propriétaire"},
       {"type": "serie", "id": 1, "titre": "Série Gardée", "profil": None, "raison": "mélange voulu", "decide_le": "2026-12-29", "par": "le propriétaire"}]


def fichier(contenu):
    """contenu : None (fichier absent), texte brut, ou objet écrit en JSON."""
    if contenu is None:
        if os.path.exists(p.EXCEPTIONS):
            os.remove(p.EXCEPTIONS)
        return
    with open(p.EXCEPTIONS, "w", encoding="utf-8") as f:
        f.write(contenu if isinstance(contenu, str) else json.dumps(contenu, ensure_ascii=False))


def passage(*args):
    """-> (code, sortie, erreurs) de main() ; code None = retour normal."""
    so, se, code = io.StringIO(), io.StringIO(), None
    sys.argv = ["bazarr-profil-audio.py"] + list(args)
    try:
        with contextlib.redirect_stdout(so), contextlib.redirect_stderr(se):
            p.main()
    except SystemExit as e:
        code = e.code
    return code, so.getvalue(), se.getvalue()


def profils_poses():
    return {(t, i): v[1] for t in ("film", "serie") for i, v in ETAT[t].items()}


def ecritures():
    return [(c, urllib.parse.parse_qs(b)) for m, c, b in RECU if m != "GET"]


def journal():
    try:
        return [l.rstrip("\n").split("\t") for l in open(p.JOURNAL, encoding="utf-8")]
    except OSError:
        return []


SANS_EXCEPTION = {("film", 1): 3, ("film", 2): 2, ("film", 3): 3, ("film", 4): 3, ("film", 5): 1, ("film", 6): 2, ("film", 7): 3,
                  ("serie", 1): 7, ("serie", 2): 7}
# 2.1 fichier absent ou vide : comme avant
for nom, contenu in (("absent", None), ("de 0 octet", ""), ("fait d'espaces", " \n"), ("liste vide", []), ("objet vide", {}),
                     ("« exceptions » vide avec un _lisezmoi", {"_lisezmoi": "x", "exceptions": []})):
    remise()
    fichier(contenu)
    code, out, err = passage("--appliquer")
    verif("fichier d'exceptions %s : mêmes changements qu'avant, aucun message" % nom,
          code is None and profils_poses() == SANS_EXCEPTION and len(ecritures()) == 7 and not err and "exception" not in out, (code, profils_poses(), err))
verif("sans exception : journal habituel (motif « appliquer »), profil 1 jamais touché",
      {l[5] for l in journal()} == {"appliquer"} and len(journal()) == 7 and ETAT["film"][5][1] == 1, journal())
verif(".fr.srt complet à côté d'un profil 3 « forcés seulement » : film jamais changé, jamais cité",
      ETAT["film"][7][1] == 3 and "Film Forcés Et Complet" not in out and not [e for e in ecritures() if e[1].get("radarrid") == ["7"]])
verif("la liste des profils n'est pas demandée sans exception à poser", not [r for r in RECU if "profiles" in r[1]])

# 2.2 exceptions : simulation
remise()
fichier({"_lisezmoi": "essai", "exceptions": EXC})
code, out, err = passage("--simuler")
verif("--simuler avec exceptions : aucune écriture, aucun journal", code is None and not ecritures() and not journal() and "rien n'a été modifié" in out, out)
verif("--simuler : l'exception est dite avec sa raison", "exception (sous-titre tronqué, reprise à la main) : film 1 « Film Tronqué » laissé en profil 2" in out, out)

# 2.3 exceptions : application
code, out, err = passage("--appliquer")
ATTENDU = {("film", 1): 2, ("film", 2): 5, ("film", 3): 3, ("film", 4): 5, ("film", 5): 2, ("film", 6): 3, ("film", 7): 3,
           ("serie", 1): 2, ("serie", 2): 7}
verif("exception « ne jamais toucher » : film et série laissés, les titres ordinaires suivent la règle", code is None and profils_poses() == ATTENDU, profils_poses())
E = ecritures()
verif("écritures : exactement film 2 -> 5, film 3 -> 3, film 5 -> 2, série 2 -> 7",
      sorted((c, q.get("radarrid") or q.get("seriesid"), q["profileid"]) for c, q in E)
      == [("/api/movies", ["2"], ["5"]), ("/api/movies", ["3"], ["3"]), ("/api/movies", ["5"], ["2"]), ("/api/series", ["2"], ["7"])], E)
verif("exception vers un profil : posé même hors des profils gérés (profil 1), et le profil de la RÈGLE n'est jamais posé",
      ETAT["film"][5][1] == 2 and ETAT["film"][2][1] == 5)
verif("exception déjà posée : aucune écriture", not [e for e in E if e[1].get("radarrid") == ["4"]])
verif("exception vers un profil absent de Bazarr : titre laissé, dit sur la sortie d'erreur",
      ETAT["film"][6][1] == 3 and "profil 99 introuvable" in err and not [e for e in E if e[1].get("radarrid") == ["6"]], err)
verif("exception sur un identifiant absent de Bazarr : signalée, sans effet", "film 999 absent de Bazarr" in out, out)
J = {(l[1], l[2]): l for l in journal()}
verif("journal : « exception (raison) » pour le changement fait, raison sur une ligne sans tabulation",
      J[("film", "2")][3:6] == ["3", "5", "exception (essai inventé)"] and J[("film", "5")][3:6] == ["1", "2", "exception (hors profils gérés)"]
      and J[("film", "1")][3:6] == ["2", "2", "exception (sous-titre tronqué, reprise à la main) : laissé"] and all(len(l) == 6 for l in journal()) and ("film", "4") not in J, journal())
verif("journal : titre ordinaire toujours « appliquer »", J[("film", "3")][5] == "appliquer" and J[("serie", "2")][5] == "appliquer")
n1 = len(journal())
del RECU[:]
code, out, err = passage("--appliquer")
verif("passage suivant : plus aucune écriture, pas de ligne « laissé » en double", code is None and not ecritures() and len(journal()) == n1 and profils_poses() == ATTENDU, (ecritures(), len(journal()), n1))
ETAT["film"][1][1] = 4   # changé à la main dans Bazarr
code, out, err = passage("--appliquer")
verif("profil changé à la main sur un titre en exception : jamais annulé, nouvel état noté une fois",
      ETAT["film"][1][1] == 4 and not ecritures() and len(journal()) == n1 + 1 and journal()[-1][3:5] == ["4", "4"], journal()[-1])
verif("la clé n'apparaît dans aucune sortie", "cle-de-test" not in out + err + open(p.JOURNAL, encoding="utf-8").read())

# 2.4 --retour : une exception n'est pas remise, une ligne « exception » n'est jamais rejouée
del RECU[:]
code, out, err = passage("--retour")
E = ecritures()
verif("--retour : titres en exception laissés (films 1, 2, 5), titres ordinaires remis",
      code is None and not [e for e in E if (e[1].get("radarrid") or [""])[0] in ("1", "2", "5")] and ETAT["film"][2][1] == 5 and ETAT["film"][3][1] == 2, E)
fichier(None)
del RECU[:]
code, out, err = passage("--retour")
verif("--retour sans fichier d'exceptions : les lignes « exception » du journal ne sont pas rejouées",
      not [e for e in ecritures() if (e[1].get("radarrid") or [""])[0] in ("1", "2", "5")] and ETAT["film"][2][1] == 5 and ETAT["film"][1][1] == 4, ecritures())

# 2.5 fichier mal formé : aucun changement, message clair, jamais de plantage
MAUVAIS = {"JSON tronqué": '[{"type": "film", "id": 1', "texte quelconque": "pas du json", "nombre": "3", "chaîne": '"x"',
           "objet sans la clé attendue": {"exception": []}, "« exceptions » pas une liste": {"exceptions": {"type": "film"}},
           "entrée pas un objet": ["film 1"], "type inconnu": [dict(EXC[0], type="movie")], "id en texte": [dict(EXC[0], id="1")],
           "id booléen": [dict(EXC[0], id=True)], "id négatif": [dict(EXC[0], id=-1)], "profil en texte": [dict(EXC[0], profil="5")],
           "profil manquant": [{k: v for k, v in EXC[0].items() if k != "profil"}], "raison manquante": [{k: v for k, v in EXC[0].items() if k != "raison"}],
           "raison vide": [dict(EXC[0], raison=" ")], "titre pas un texte": [dict(EXC[0], titre=7)], "doublon": [EXC[0], dict(EXC[0], profil=5)],
           "une bonne entrée puis une mauvaise": [EXC[0], {"type": "film"}], "octets illisibles": b"\xff\xfe\x00["}
for nom, contenu in MAUVAIS.items():
    for mode in ("--appliquer", "--simuler", "--retour"):
        remise()
        if mode == "--retour":
            os.makedirs(p.JOURNAL_DIR, exist_ok=True)
            open(p.JOURNAL, "w").write("2026-12-29 10:00:00\tfilm\t3\t2\t3\tappliquer\n")
        if isinstance(contenu, bytes):
            open(p.EXCEPTIONS, "wb").write(contenu)
        else:
            fichier(contenu)
        code, out, err = passage(mode)
        verif("mal formé (%s), %s : retour normal, rien lu ni écrit dans Bazarr, message sur la sortie d'erreur" % (nom, mode),
              code is None and not RECU and profils_poses() == {k: v[1] for t in ("film", "serie") for k, v in ((((t, i)), x) for i, x in (FILMS0 if t == "film" else SERIES0).items())}
              and "fichier d'exceptions illisible" in err and "SANS AUCUN changement" in err and "Traceback" not in err
              and len(journal()) == (1 if mode == "--retour" else 0), (code, RECU, err))
verif("message d'un fichier mal formé : jamais le contenu du fichier (titre, raison)", "Film Tronqué" not in err and "tronqué" not in err, err)
os.makedirs(TMP + "/dossier.json")
p.EXCEPTIONS = TMP + "/dossier.json"
remise()
code, out, err = passage("--appliquer")
verif("chemin illisible (un dossier) : passage sans changement", code is None and not RECU and "illisible" in err, err)
p.EXCEPTIONS = TMP + "/exceptions.json"

# 2.6 le fichier livré dans le dépôt : lisible et VIDE
DEPOT = os.path.join(os.path.dirname(ICI), "config", "bazarr-profils-exceptions.json")
verif("config/bazarr-profils-exceptions.json du dépôt : lisible, aucune exception", os.path.isfile(DEPOT) and p.charger_exceptions(DEPOT) == {})
pub = open(os.path.join(ICI, "publier-github.sh"), encoding="utf-8").read().split("liste_blanche() {")[1].split("\n}")[0]
verif("le fichier d'exceptions est retiré de la liste blanche de la publication", r"^config/bazarr-profils-exceptions\.json$" in pub)
srv.shutdown()
srv.server_close()
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if ko else 0)
