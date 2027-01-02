#!/usr/bin/env python3
"""films-rattachement-test.py (films-rattachement-20261230) : fichiers de film peut-être rattachés au mauvais film dans Radarr. Hors ligne :
faux Radarr (serveur HTTP local qui note chaque méthode reçue), titres INVENTÉS, tout dans un dossier temporaire.
  1. lecture des noms : titre et année d'une publication, d'un nom « Titre (2015) », d'un nom sans année, rang « 05 - », marques
     techniques, « (France) », année-titre (« 1999 (2019) »), marque d'édition longue ;
  2. ressemblance : accents, articles, chiffres romains, pluriel, mots soudés, inclusion (un mot seul refusé en mode strict) ;
  3. règles : autre film, suite confondue, remake (même titre, autre année), titre sans rapport, durée longue / courte, même fichier ;
     faux positifs écartés : titre étranger (année et durée d'accord), année du nom fausse (durée d'accord), durée exacte, durée du film
     rattaché, numéro sans saga, édition marquée, version longue probable, runtime TMDB douteux, même taille seule ;
  4. de bout en bout contre le faux Radarr : GET uniquement, historique paginé, rapport écrit seulement avec --appliquer, clé jamais
     affichée, Radarr injoignable -> 1, usage -> 2.
usage : python3 -I films-rattachement-test.py"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(SCRIPTS, "films-rattachement.py")
TMP = tempfile.mkdtemp(prefix="films-rattachement-test-")
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


sp = importlib.util.spec_from_file_location("fr", SCRIPT)
fr = importlib.util.module_from_spec(sp)
sp.loader.exec_module(fr)

# ---------------------------------------------------------------- 1. lecture des noms
L = lambda n: fr.lire_nom(n)[:2]
verifier("publication à points", L("Le.Phare.Lointain.2014.MULTi.1080p.BluRay.x264-GROUPE.mkv") == ("Le Phare Lointain", 2014))
verifier("« Titre (2015) »", L("Les Cerfs-Volants de Brume (2015).mkv") == ("Les Cerfs-Volants de Brume", 2015))
verifier("sans année", L("Le Jardin Inventé.avi") == ("Le Jardin Inventé", None))
verifier("rang « 05 - » retiré", L("05 - La Lanterne Bleue.avi") == ("La Lanterne Bleue", None))
verifier("« (France) » retiré", L("Le Marin Distrait (France) (2017).avi") == ("Le Marin Distrait", 2017))
verifier("titre fait d'une année : « 1999 (2019) »", L("1999 (2019) MULTi 1080p.mkv") == ("1999", 2019))
verifier("année seule sans titre : titre lu tel quel, pas d'année", L("1999.mkv") == ("1999", None))
verifier("« [Groupe] » en tête retiré", L("[Groupe] Ville Fictive 2011 720p.mkv") == ("Ville Fictive", 2011))
verifier("marque d'édition lue, hors du titre", fr.lire_nom("Royaume.Fictif.2003.EXTENDED.1080p.mkv") == ("Royaume Fictif", 2003, "EXTENDED"))
verifier("Director's Cut lu", fr.lire_nom("Royaume Fictif (2003) Director's Cut.mkv")[2].lower().startswith("director"))
verifier("année future hors plage : pas une année", L("Cité 2099.mkv") == ("Cité 2099", None))

# ---------------------------------------------------------------- 2. ressemblance
R = lambda a, b, **k: fr.ressemblance(fr.mots(a), fr.mots(b), **k)
verifier("accents et articles", R("Le Phare Lointain", "Phare lointain (le)") >= 0.9)
verifier("romain II = 2", fr.numeros(fr.mots("La Forge II")) == {2} and fr.numeros(fr.mots("La Forge 2")) == {2})
verifier("pluriel : « Chat Bottés » / « Chats Botté »", R("Chat Bottés", "Chats Botté") >= 0.9)
verifier("mots soudés : « Ventsoufflé » / « Vent Soufflé »", R("Ventsouffle", "Vent Soufflé") == 1.0)
verifier("inclusion : « Auteur Inventé - Brumaire » / « Brumaire »", R("Auteur Inventé - Brumaire", "Brumaire") >= fr.SEUIL_TITRE)
verifier("inclusion d'un mot refusée en mode strict", R("Brumaire et la fleur", "Brumaire", strict=True) < fr.SEUIL_AUTRE)
verifier("titres sans rapport", R("Le Phare Lointain", "Un Désert Pourpre") == 0)
verifier("« s » isolé ignoré (« Witch.s »)", "s" not in fr.mots("Gardien.s Flower"))


# ---------------------------------------------------------------- 3. règles, sur une bibliothèque inventée
def film(i, titre, annee, runtime, duree, origine, alt=(), edition="", taille=None, rel=None, original=None):
    h, m = divmod(int(duree), 60)
    return {"id": i, "title": titre, "year": annee, "runtime": runtime, "hasFile": True, "originalTitle": original or titre,
            "alternateTitles": [{"title": a} for a in alt], "inCinemas": "%d-05-01T00:00:00Z" % annee,
            "movieFile": {"id": 100 + i, "relativePath": rel or "%s (%d) {tmdb-%d} [x].mkv" % (titre, annee, i), "path": "/f/%d.mkv" % i,
                          "size": taille or (2000000000 + i), "originalFilePath": origine, "edition": edition,
                          "mediaInfo": {"runTime": "%d:%02d:00" % (h, m)}}}


B = [
    film(1, "Le Phare Lointain", 2014, 100, 101, "Le.Phare.Lointain.2014.1080p.mkv"),                                 # ok
    film(2, "Rouge Brique", 2013, 105, 104, "Brick.Red.2013.FRENCH.1080p.mkv"),                                       # titre étranger
    film(3, "La Forge", 2001, 110, 96,  "Divers/La Forge 2 (2005).mkv"),                                               # suite confondue (4 existe)
    film(4, "La Forge 2", 2005, 95, 96, "La Forge 2 (2005) Autre.mkv"),
    film(5, "Le Marin Distrait", 2018, 90, 90, "Le Marin Distrait (1971).mkv"),                                        # année du nom fausse
    film(6, "La Course Pâle", 2013, 90, 124, "La Course Pâle (1972).mkv"),                                             # remake possible
    film(7, "Le Jardin Inventé", 2010, 95, 121,"Ville Fictive (2011).mkv"),                                             # autre film (8)
    film(8, "Ville Fictive", 2011, 120, 121, "Ville.Fictive.2011.mkv"),
    film(9, "Royaume Fictif", 2003, 180, 230, "Royaume.Fictif.2003.1080p.mkv"),                                        # version longue probable
    film(10, "Royaume Second", 2004, 150, 200, "x.mkv", edition="EXTENDED",
         rel="Royaume Second (2004) {tmdb-10} {edition-Extended} [x].mkv"),                                              # édition marquée
    film(11, "Désert Pourpre", 2016, 100, 160, "Désert Pourpre (2016).mkv"),                                           # durée longue (× 1,6)
    film(12, "Spectacle Inventé", 2018, 240, 113, "Spectacle Inventé.mkv"),                                            # runtime douteux
    film(13, "Courte Brume", 2012, 100, 30, "Courte Brume (2012).mkv"),                                                # durée courte
    film(14, "Bleu Hiver", 2009, 90, 90, "Bleu Hiver.avi", taille=733000000),                                          # taille seule
    film(15, "Rose Automne", 2010, 100, 101, "Rose Automne.avi", taille=733000000),
    film(16, "Jumeau Un", 2008, 100, 100, "Tri/Jumeau.avi", taille=900000000),                                         # même empreinte
    film(17, "Jumeau Deux", 2009, 100, 100, "Tri/Jumeau Deux.avi", taille=900000000),
    film(18, "Chien Brumeux", 2012, 87, 87, "Chat Lunaire (1994).mkv"),                                                # durée exacte
    film(19, "Pierre Haute", 2015, 100, 140, "Torrent Inconnu (2003).mkv"),                                            # titre sans rapport + durée
    film(20, "Saga Lente", 2010, 100, 100, "Saga Lente 1.mkv"),                                                        # numéro sans saga
    film(21, "Dans les Couloirs", 2016, 88, 88, "Dans les Couloirs 2014.mkv"),                                         # durée du rattaché
    film(22, "Les Poings contre les Couloirs", 2014, 106, 106, "Les Poings contre les Couloirs.mkv"),
]
res = fr.analyser(B, [])
G = {}
for c in res["constats"]:
    G.setdefault(c["film_id"], []).append(c)
E = {}
for e in res["ecartes"]:
    E.setdefault(e["film_id"], []).append(e["regle"])
g = lambda i: [c["genre"] for c in G.get(i, [])]
verifier("accord : rien à signaler", 1 not in G and 8 not in G and 4 not in G, (G.get(1), G.get(8)))
verifier("titre étranger, année et durée d'accord : écarté", 2 not in G and "titre-etranger" in E.get(2, []), (G.get(2), E.get(2)))
verifier("suite confondue : « La Forge 2 » rattaché à « La Forge », la suite est là -> forte", g(3) == ["suite-confondue"] and G[3][0]["confiance"] == "forte"
         and G[3][0]["propose"]["film_id"] == 4, G.get(3))
verifier("année du nom fausse, durée d'accord : écartée", 5 not in G and "annee-du-nom" in E.get(5, []), (G.get(5), E.get(5)))
verifier("même titre, autre année, durée différente : remake possible, moyenne", g(6) == ["annee-differente"] and G[6][0]["confiance"] == "moyenne", G.get(6))
verifier("titre d'un autre film de la bibliothèque : autre-film, avec le film proposé", g(7) == ["autre-film"] and G[7][0]["propose"]["film_id"] == 8, G.get(7))
verifier("version longue sans marque, titre et année d'accord, × 1,28 : édition normale",
         9 not in G and any(e["film_id"] == 9 and not e["marque"] for e in res["editions_normales"]), G.get(9))
verifier("édition « Extended » marquée ({edition-X}, movieFile.edition) : édition normale",
         10 not in G and any(e["film_id"] == 10 and e["marque"] for e in res["editions_normales"]), G.get(10))
verifier("× 1,6 sans marque : durée longue signalée", g(11) == ["duree-longue"], G.get(11))
verifier("runtime TMDB plus long qu'un long métrage d'accord au titre : écarté", 12 not in G and "runtime-douteux" in E.get(12, []), (G.get(12), E.get(12)))
verifier("30 min pour 100 : durée courte, moyenne", g(13) == ["duree-courte"] and G[13][0]["confiance"] == "moyenne", G.get(13))
verifier("même taille, durées différentes : pas le même fichier", 14 not in G and 15 not in G and "taille-seule" in E.get(14, []), (G.get(14), E.get(14)))
verifier("même empreinte (taille et durée) : signalé des deux côtés", g(16) == ["meme-fichier"] and g(17) == ["meme-fichier"], (G.get(16), G.get(17)))
verifier("titre et année sans rapport, durée exacte du film rattaché : écarté", 18 not in G and "duree-exacte" in E.get(18, []), (G.get(18), E.get(18)))
verifier("titre et année sans rapport, durée hors : titre-different forte", g(19) == ["titre-different"] and G[19][0]["confiance"] == "forte", G.get(19))
verifier("numéro « 1 » sans autre film de la saga : écarté", 20 not in G and "suite-sans-saga" in E.get(20, []), (G.get(20), E.get(20)))
verifier("un mot seul en commun ne désigne pas un autre film (« Dans les Couloirs » / « Les Poings contre les Couloirs »)",
         21 not in G, G.get(21))
verifier("chaque constat dit « à vérifier » et une confiance en mots", all("à vérifier" in c["detail"] and c["confiance"] in ("forte", "moyenne", "faible")
                                                                         for c in res["constats"]))
verifier("comptes : 22 films avec fichier, 2 éditions normales", res["comptes"]["avec-fichier"] == 22 and res["comptes"]["edition-normale"] == 2, res["comptes"])
# durée du film rattaché contre celle du film proposé
B2 = [film(31, "Le Jardin Inventé", 2010, 95, 96, "Ville Fictive (2011).mkv"), film(32, "Ville Fictive", 2011, 120, 121, "Ville.Fictive.2011.mkv")]
r2 = fr.analyser(B2, [])
verifier("nom d'un autre film, mais durée du film rattaché et pas de l'autre : écarté (duree-du-rattache)",
         not r2["constats"] and [e["regle"] for e in r2["ecartes"]] == ["duree-du-rattache"], (r2["constats"], r2["ecartes"]))
B3 = [film(41, "Le Jardin Inventé", 2010, 95, 121, "Ville Fictive (2011).mkv"), film(42, "Ville Fictive", 2011, 120, 120, "Ville.Fictive.2011.mkv")]
r3 = fr.analyser(B3, [])
verifier("nom d'un autre film et durée de l'autre : forte", [c["confiance"] for c in r3["constats"] if c["film_id"] == 41] == ["forte"], r3["constats"])
# historique : nom d'import retrouvé par le chemin, en remontant un renommage, même si l'identifiant du fichier a changé
f5 = film(51, "Le Phare Lointain", 2014, 100, 101, "")
f5["movieFile"]["path"] = "/f/actuel.mkv"
H = [{"eventType": "downloadFolderImported", "date": "2026-01-01", "sourceTitle": "Un.Desert.Pourpre.2016.1080p",
      "data": {"fileId": "999", "droppedPath": "/dl/Un.Desert.Pourpre.2016.1080p/Un.Desert.Pourpre.2016.1080p.mkv", "importedPath": "/f/ancien.mkv"}},
     {"eventType": "movieFileRenamed", "date": "2026-01-02", "data": {"sourcePath": "/f/ancien.mkv", "path": "/f/actuel.mkv"}}]
lu = fr.lecture(f5, {"id": {}, "chemin": {"/f/ancien.mkv": [H[0]]}, "renommage": {"/f/actuel.mkv": "/f/ancien.mkv"}})[0]
verifier("import retrouvé par le chemin importé et la chaîne des renommages", lu and lu["titre"] == "Un Desert Pourpre" and lu["annee"] == 2016, lu)
verifier("nom fait par Radarr ({tmdb-…}) jamais lu comme nom d'origine",
         fr.lecture(film(52, "Le Phare", 2014, 100, 100, "Autre Film (2014) {tmdb-52}/Autre Film (2014) {tmdb-52}.mkv"), {"id": {}, "chemin": {}, "renommage": {}})[0] is None)

# ---------------------------------------------------------------- 4. de bout en bout contre le faux Radarr
METHODES, CHEMINS = [], []
HIST = [{"eventType": "downloadFolderImported", "date": "2026-01-0%d" % (1 + i % 9), "movieId": 7, "sourceTitle": "Ville.Fictive.2011.%d" % i,
         "data": {"fileId": "107", "droppedPath": "/dl/Ville.Fictive.2011.mkv", "downloadUrl": "http://indexeur/telecharger?apikey=secret-indexeur"}}
        for i in range(3)]


class Faux(BaseHTTPRequestHandler):
    def _tout(self):
        METHODES.append(self.command)
        chemin, _, q = self.path.partition("?")
        CHEMINS.append(self.path)
        if self.command != "GET" or self.headers.get("X-Api-Key") != "cle-de-test":
            self.send_response(405 if self.command != "GET" else 401)
            self.end_headers()
            return
        p = dict(x.split("=", 1) for x in q.split("&") if "=" in x)
        if chemin == "/api/v3/movie":
            d = B + [{"id": 99, "title": "Sans Fichier", "year": 2000, "hasFile": False}]
        elif chemin == "/api/v3/history":
            page, taille = int(p.get("page", 1)), int(p.get("pageSize", 10))
            d = {"totalRecords": len(HIST), "records": HIST[(page - 1) * taille:page * taille]}
        else:
            self.send_response(404)
            self.end_headers()
            return
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    do_GET = do_POST = do_PUT = do_DELETE = _tout

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.makedirs(TMP + "/secrets")
with open(TMP + "/secrets/apps.env", "w") as f:
    f.write("RADARR_API_KEY=cle-de-test\n")
ENV = dict(os.environ, FILMS_RADARR_URL="http://127.0.0.1:%d" % srv.server_port, FILMS_SECRETS=TMP + "/secrets", FILMS_SORTIE=TMP + "/sortie")


def lancer(*args, env=ENV):
    o = subprocess.run([sys.executable, "-I", SCRIPT] + list(args), capture_output=True, text=True, timeout=60, env=env)
    return o.returncode, o.stdout, o.stderr


fr.PAGE = 2
films_lus, hist_lu = fr.lire_tout(lambda c: json.load(__import__("urllib.request").request.urlopen(
    __import__("urllib.request").request.Request(ENV["FILMS_RADARR_URL"] + "/api/v3" + c, headers={"X-Api-Key": "cle-de-test"}))))
verifier("historique paginé lu en entier (3 enregistrements, pages de 2)", len(hist_lu) == 3 and sum("/history" in c for c in CHEMINS) == 2, CHEMINS)
verifier("historique : rien d'autre que les champs utiles (aucune adresse d'indexeur gardée)", "secret-indexeur" not in json.dumps(hist_lu))
del CHEMINS[:]
code, out, err = lancer("--simuler", "--json")
d = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
verifier("faux Radarr : contrôle fait (code 0)", code == 0, (code, out[-400:], err[-400:]))
verifier("faux Radarr : 22 films avec fichier sur 23, constats comptés", d.get("comptes", {}).get("avec-fichier") == 22 and d.get("total", 0) >= 8, d)
verifier("faux Radarr : le nom de l'historique fait du film 7 un autre-film", "autre-film" in d.get("par_genre", {}), d)
verifier("simulation : rien écrit", not os.path.exists(TMP + "/sortie"))
verifier("la clé et l'adresse d'indexeur n'apparaissent dans aucune sortie", "cle-de-test" not in out + err and "secret-indexeur" not in out + err)
code, out, err = lancer("--appliquer")
r = json.load(open(TMP + "/sortie/films-rattachement.json")) if os.path.exists(TMP + "/sortie/films-rattachement.json") else {}
md = open(TMP + "/sortie/films-rattachement.md", encoding="utf-8").read() if r else ""
verifier("--appliquer : rapport JSON et Markdown écrits (local), constats à vérifier", code == 0 and r.get("total", 0) >= 8 and "à vérifier" in md
         and "Ville Fictive" in md, (code, out[-300:], err[-300:]))
verifier("le faux Radarr n'a reçu que des GET, sur /movie et /history", METHODES and set(METHODES) == {"GET"}
         and {c.partition("?")[0] for c in CHEMINS} <= {"/api/v3/movie", "/api/v3/history"}, (set(METHODES), set(CHEMINS)))
verifier("le script ne sait rien envoyer : aucune méthode ni corps dans son code",
         not any(m in open(SCRIPT, encoding="utf-8").read() for m in ("method=", "data=", '"POST"', '"PUT"', '"DELETE"', "/command", "/release", "/indexer")))
srv.shutdown()
srv.server_close()
code, out, err = lancer("--simuler", "--json")
verifier("Radarr injoignable : code 1 et « erreur » en JSON, sans trace d'exécution",
         code == 1 and "erreur" in json.loads(out.strip().splitlines()[-1]) and "Traceback" not in err, (code, out, err))
verifier("usage refusé : code 2", lancer("--retour")[0] == 2)

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
