#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fiches-completes-20261228 : fiche complète et cohérente des titres présents. HORS LIGNE (doubles, dossiers temporaires, aucune requête).
usage : python3 -I scripts/tests/fiches-completes-20261228-test.py"""
import importlib.util, json, os, socket, sqlite3, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
APP = os.path.join(os.path.dirname(SCRIPTS), "config", "demandes", "app")
T = tempfile.mkdtemp(prefix="fiches-completes-")
os.environ.update(FONCTIONS_DOSSIER=T + "/fonctions", DEMANDES_ETAT=T + "/etat.db", DISPO_ETAT=T + "/dispo.db", FONCTIONS_RACINE=T, FONCTIONS_SORTIE=T + "/fonctions",
                  FONCTIONS_ETAT=T + "/etat", FONCTIONS_SANS_CHOWN="1")
sys.dont_write_bytecode = True
sys.path[:0] = [APP, SCRIPTS + "/fonctions", SCRIPTS]


def _non(*a, **k):
    raise OSError("réseau interdit pendant les essais")


socket.socket.connect = _non
socket.create_connection = _non
OK = KO = 0


def v(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else "  " + repr(detail)[:300]))
    OK, KO = OK + bool(cond), KO + (not cond)


def ecrire(p, d):
    p = os.path.join(T, p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(d if isinstance(d, str) else json.dumps(d, ensure_ascii=False))
    return p


# ---------------------------------------------------------------- 1. la page : module de complément
import fiche_complete as FC, dispo, portail as P  # noqa: E402
v("texte coupé à un mot entier, avec le signe de coupe", FC.coupe("un deux trois quatre", 12) == "un deux…" and dispo.coupe("un deux trois quatre", 12) == "un deux…")
v("texte court inchangé", FC.coupe("Un film.", 420) == "Un film." and dispo.coupe(None, 5) == "")
v("âge en mots ou en nombre", [FC.age(x) for x in ("TP", "U", "12", "-16", "TV-MA", "TV-14", "TV-Y7", "PG", "NR", None)] == ["Tous publics", "Tous publics", "12", "16", "17", "14", "7", "Accord parental", "", ""])
cast = [{"nom": "架空花子", "role": "Akira Fictif (voice)"}, {"nom": "김가상", "role": "Inconnu"}, {"nom": "Acteur Latin", "role": "Lui-même"}]
r = FC.noms_latins(cast, {"Hanako Kaku": "Fictif Akira", "A": "Double", "B": "Double"})
v("nom japonais remplacé pour le même rôle ; sans rôle égal : inchangé ; liste reçue intacte", [x["nom"] for x in r] == ["Hanako Kaku", "김가상", "Acteur Latin"] and cast[0]["nom"] == "架空花子", r)
v("deux noms pour un même rôle : rien n'est deviné", FC.noms_latins([{"nom": "堀", "role": "Double"}], {"A": "Double", "B": "Double"})[0]["nom"] == "堀")

ecrire("fonctions/fiches/film-7.json", {"titre": "Local", "classification": "10", "realisateurs": ["R1"], "distribution": ["A1"], "roles": {"A1": "Héros"}, "duree_min": 90, "genres": ["Drame"]})
ecrire("fonctions/images.json", {"titres": {"film-7": {"paysage": "/x/film-7.webp", "affiche": {"petite": "film-7-affiche-185.webp", "grande": "film-7-affiche-342.webp"}}}})
plein = {"type": "movie", "titre": "Titre", "annee": 2000, "resume": "Court.", "certif": "12", "duree": 100, "genres": ["comédie"], "note": 7.0, "casting": [{"nom": "Z", "role": ""}],
         "realisation": ["Y"], "saga": "S", "poster": "p", "fanart": "f"}
v("fiche déjà pleine : rien n'est remplacé", FC.completer(dict(plein), "movie", 7, {"title": "Autre", "certification": "18", "runtime": 5}) == plein)
c = FC.completer({"type": "movie", "titre": "تصريح", "annee": None, "resume": "", "certif": "", "duree": 0, "genres": [], "note": 0, "casting": [], "realisation": [], "saga": "", "poster": "", "fanart": ""},
                 "movie", 7, {"title": "PERMISSION", "year": 2020, "overview": "Résumé de Radarr.", "ratings": {"tmdb": {"value": 6.26}}, "collection": {"title": "La saga"}})
v("fiche vide : tout vient de la station", (c["titre"], c["annee"], c["resume"], c["certif"], c["duree"], c["genres"], c["note"], c["casting"], c["realisation"], c["saga"])
  == ("PERMISSION", 2020, "Résumé de Radarr.", "10", 90, ["drame"], 6.3, [{"nom": "A1", "role": "Héros"}], ["R1"], "La saga"), c)
v("affiche et fond de la station", c["poster"] == "/w/img/film-7-affiche-342.webp" and c["fanart"] == "/w/img/film-7.webp", (c["poster"], c["fanart"]))
c = FC.completer({"titre": "S", "resume": "coupé au mil", "certif": "", "duree": 0}, "tv", 9, {"certification": "TV-14", "runtime": 42}, "coupé au milieu avant, entier maintenant.")
v("série : durée et âge de Sonarr, résumé entier, aucune fiche locale : pas d'erreur", (c["duree"], c["certif"], c["resume"]) == (42, "14", "coupé au milieu avant, entier maintenant."), c)

# ---------------------------------------------------------------- 2. la page : base en ligne muette, rien d'anglais gardé
FILMS = [{"tmdbId": 7, "title": "Film Sept", "year": 2001, "overview": "Texte.", "youTubeTrailerId": "abcdefghijk", "originalLanguage": {"name": "Japanese"}, "inCinemas": "2001-02-03T00:00:00Z", "genres": ["Drame"]}]
SERIES = [{"tmdbId": 9, "title": "English Title", "overview": "English text.", "year": 2010, "nextAiring": "2027-01-05T00:00:00Z", "certification": "TV-14", "runtime": 42}]


class Arr(Exception):
    pass


dispo.CTX.update(log=lambda m: None, Erreur=Arr, affiche=lambda t, large=False: "", liste_titres=lambda g: FILMS if g == "movie" else SERIES,
                 arr=lambda g, ch: SERIES if "lookup" in ch else [])
P.CTX.update(log=lambda m: None, dispo=dispo, Erreur=Arr, arr=lambda g, ch: [])
REP = {}


def ombi(chemin, *a, **k):
    if chemin not in REP:
        raise dispo.Erreur("service injoignable (essai)")
    return REP[chemin]


dispo.ombi = ombi
v("film sans cache, base muette : méta de Radarr", dispo.meta_film(7)["titre"] == "Film Sept" and dispo.meta_film(7)["langue"] == "ja")
v("elle n'est pas gardée : la base sera redemandée", dispo.lire("meta", "movie:7", 0) is None)
try:
    dispo.meta_film(8)
    v("film inconnu partout : erreur dite", False)
except dispo.Erreur:
    v("film inconnu partout : erreur dite", True)
v("série sans cache, base muette : repli anglais donné mais jamais gardé", dispo.meta_serie(9)["titre"] == "English Title" and dispo.lire("meta", "tv:9", 0) is None)
REP["/api/v2/Search/tv/moviedb/9"] = {"title": "Titre français", "overview": "Texte français.", "firstAired": "2010-01-01"}
v("base revenue : titre français, gardé", dispo.meta_serie(9)["titre"] == "Titre français" and dispo.lire("meta", "tv:9", 0)["resume"] == "Texte français.")
REP.clear()
m = dispo.meta_serie(9, forcer=True)
v("base muette de nouveau : le français gardé reste, la prochaine diffusion est à jour", m["titre"] == "Titre français" and m["prochain"] == "2027-01-05", m)
v("bande-annonce : vidéo connue de Radarr quand la fiche en ligne n'en a pas", P.choix_youtube("movie", 7, "parent", "") == ("abcdefghijk", False))
REP["/api/v2/Search/movie/7"] = {"title": "Film Sept", "videos": {"results": [{"site": "YouTube", "key": "VFVFVFVFVFV", "iso_639_1": "fr", "type": "Trailer"}]}, "overview": "Un mot " * 100}
P._MEMO.clear()
v("la vidéo française en ligne reste la première", P.choix_youtube("movie", 7, "parent", "") == ("VFVFVFVFVFV", True))
c = {"titre": "Film Sept", "resume": "Un mot", "casting": []}
P.completer_fiche(c, "movie", 7, {"code": "bib"})
v("résumé entier (700 caractères), plus coupé à 420", len(c["resume"]) == 699 and not c["resume"].endswith("…"), len(c["resume"]))
c = {"titre": "X", "resume": "R", "certif": ""}
P.completer_fiche(c, "movie", 7, {"code": "dispo"})
v("titre pas chez toi : seul le résumé change", c["certif"] == "" and len(c["resume"]) == 699)
v("le filtre Enfants n'utilise pas ces âges", P.certif_film.__code__.co_names.count("completer") == 0 and "fiche_complete" not in open(APP + "/filtre_enfants.py", encoding="utf-8").read())

# ---------------------------------------------------------------- 3. les calculs de la station
import donnees, episodes_fr as E, fiches as FI, releve as RL, completude as CP  # noqa: E402
v("durée mesurée du fichier, arrondie ; extrait trop court écarté", (RL.minutes("1:53:41"), RL.minutes("0:07:57"), RL.minutes(None)) == (114, None, None))
v("titre générique anglais en français", (FI.titre_vo("Episode 4"), FI.titre_vo("Episode of Hell"), FI.titre_vo(None)) == ("Épisode 4", "Episode of Hell", None))
os.makedirs(T + "/config/sonarr", exist_ok=True)
b = sqlite3.connect(T + "/config/sonarr/sonarr.db")
b.executescript("create table Series(Id integer, Title text, TmdbId integer, Actors text); create table Episodes(TvdbId integer, SeriesId integer, SeasonNumber integer, EpisodeNumber integer, Title text)")
b.execute("insert into Series values (1,'Show',100,?)", (json.dumps([{"name": "Actrice Fictive", "character": "Héros Fictif"}, {"x": 1}]),))
b.execute("insert into Series values (2,'Abîmée',200,'pas du json')")
b.execute("insert into Series values (3,'Tom',43513,'[]')")
b.executemany("insert into Episodes values (?,?,?,?,?)", [(11, 1, 1, 1, "The Start & More"), (12, 1, 1, 2, "Second"), (13, 1, 1, 3, "Third"), (31, 3, 1, 1, "House")])
b.commit()
v("distribution des séries lue dans la base de Sonarr ; valeur abîmée écartée", RL.acteurs_series() == {1: [["Actrice Fictive", "Héros Fictif"]]})
lus = []
RL.api = lambda base, cle, ch, delai=60: lus.append(ch) or [{"type": "cast", "personName": "Neuf", "character": "R", "order": 0}]
ecrire("etat/roles.json", {"1": [["Vieux", "R"]], "2": []})
RL.ROLES = T + "/etat/roles.json"
RL.roles([{"tmdb": 1, "id": 1, "fichier": True}, {"tmdb": 2, "id": 2, "fichier": True}], False)
v("distribution vide relue, distribution connue gardée", lus == ["credit?movieId=2"] and json.load(open(RL.ROLES))["2"] == [["Neuf", "R"]], lus)
ecrire("etat/releve.json", {"radarr": {"films": [{"tmdb": 5, "id": 5, "titre": "Seul", "fichier": True, "duree": 240, "duree_fichier": 113, "genres": []}]},
                            "sonarr": {"series": [{"id": 1, "tmdb": 100, "titre": "Space Invented", "annee": 1997, "episodes_fichiers": 1, "acteurs": [["Actrice Fictive", "Héros Fictif"]], "genres": []}]}})
ecrire("config/demandes/data/collections/collections.json", {"films": {}, "collections": []})
ecrire("config/demandes/data/collections/credits.json", {"5": {"r": ["Réalisatrice"], "a": ["Actrice"]}})
d = sqlite3.connect(T + "/config/demandes/data/dispo.db")
d.execute("create table meta (cle text primary key, maj integer, json text)")
d.execute("insert into meta values ('tv:100',1,?)", (json.dumps({"titre": "Les Inventés de l'espace", "resume": "Le texte est dans la langue.", "note": 7}),))
d.commit()
D = donnees.Donnees()
f, s = D.film(5), D.serie(100)
v("film hors de toute collection : réalisation et distribution retrouvées", (f["realisateurs"], f["acteurs"]) == (["Réalisatrice"], ["Actrice"]), f)
v("durée du fichier, plus celle de la base", f["duree_min"] == 113)
v("série : titre français de la page, distribution de Sonarr", (s["titre"], s["acteurs"]) == ("Les Inventés de l'espace", ["Actrice Fictive"]), s)

ep = lambda n, j: {"seasonNumber": 1, "episodeNumber": n, "airDate": j}
fr = lambda *js: {(1, i + 1): {"titre": "T%d" % (i + 1), "date": j} for i, j in enumerate(js)}
son = [ep(1, "1983-01-01"), ep(2, "1983-01-08"), ep(3, "1983-01-15")]
v("même numérotation, dates d'un autre pays pour une minorité : le numéro suffit", set(E.apparier(son, fr("1983-01-01", "1983-01-08", "1982-05-01"))) == {(1, 1), (1, 2), (1, 3)})
v("date d'un autre épisode : ordre différent, le numéro ne suffit plus", E.apparier(son, fr("1983-01-01", "1983-01-15", "1983-01-08"))[(1, 2)]["titre"] == "T3")
base = {"maj": 1000, "fichiers": 3, "eps": {"1-1": {"present": True, "titre_fr": "A"}}}
sr = {"fini": True, "fichiers": 3}
v("série finie et complète : 30 jours", not E.a_relire(base, sr, 1000 + 8 * 86400) and E.a_relire(base, sr, 1000 + 31 * 86400))
v("titre français absent : redemandé après 7 jours", E.a_relire(dict(base, eps={"1-1": {"present": True}}), sr, 1000 + 8 * 86400))
v("nouvel épisode arrivé : relue dès la nuit suivante", E.a_relire(base, dict(sr, fichiers=4), 1001))
v("ancien cache sans compte de fichiers : pas de relecture générale", not E.a_relire({k: x for k, x in base.items() if k != "fichiers"}, sr, 1001))

# ---------------------------------------------------------------- 4. la mesure
fi = {"film-5": {"genre": "movie", "titre": "Seul", "annee": 2000, "duree_min": 113, "genres": ["Drame"], "classification": None, "distribution": ["架空花子"], "realisateurs": []},
      "serie-100": {"genre": "tv", "titre": "Les Inventés", "annee": 1997, "duree_min": 12, "genres": ["Animation"], "classification": "TV-Y7", "distribution": ["Y"],
                    "saisons": [{"episodes": [{"e": 1, "etat": "au_niveau", "titre": "Épisode 1"}, {"e": 2, "etat": "dessous", "titre": "Two"}, {"e": 3, "etat": "absent", "titre": "Three"}]}]}}
R = CP.calculer(fi, {"film-5": {"affiche": {"petite": "x"}}}, CP.metas(), {"historique": {"2026-01-01": {"films": {}, "series": {}}}})
v("mesure : remplis, manquants et cause", R["films"]["age"]["remplis"] == 0 and R["films"]["age"]["manquants"] == ["film-5"] and "Radarr" in R["films"]["age"]["cause"]
  and R["films"]["noms_latins"]["remplis"] == 0 and R["films"]["realisation"]["manque"] == 1, R["films"])
v("mesure : épisodes présents seulement, titre générique admis", R["series"]["episodes_fr"]["remplis"] == 1 and R["series"]["episodes_fr"]["total"] == 2, R["series"]["episodes_fr"])
v("mesure : un point par jour, les anciens gardés", len(R["historique"]) == 2)
v("mesure : résumé anglais reconnu", CP.anglais("The story of a man who is lost") and not CP.anglais("Un homme est perdu dans la ville"))
pg = CP.champs_page({"type": "movie", "titre": "T", "resume": "a" * 420, "certif": "", "casting": []})
v("mesure de la page : résumé coupé sans le dire reconnu", pg["resume"] and not pg["resume_entier"] and not pg["age"])

# ---------------------------------------------------------------- 5. l'outil des .nfo (simuler, appliquer, retour) sur de faux dossiers
nfo = lambda tvdb, titre, n=1: ('<?xml version="1.0"?>\r\n' + '<episodedetails>\r\n  <title>%s</title>\r\n  <plot>Texte</plot>\r\n  <uniqueid type="tvdb" default="true">%s</uniqueid>\r\n</episodedetails>\r\n' % (titre, tvdb) * n)
W = T + "/nfo/Show/Season 01/"
for nom, t in (("a.nfo", nfo(11, "The Start &amp; More")), ("b.nfo", nfo(12, "Titre choisi à la main")), ("c.nfo", nfo(13, "Third")), ("d.nfo", nfo(11, "The Start &amp; More", 2)),
               ("e.nfo", nfo(31, "House")), ("tvshow.nfo", "https://www.thetvdb.com/?tab=series&id=1")):
    with open(ecrire("nfo/Show/Season 01/" + nom, ""), "w", encoding="utf-8", newline="") as g:
        g.write(t)
os.symlink("/mnt/debrid/absent.nfo", W + "lien.nfo")
ecrire("cache.json", {"series": {"100": {"eps": {"1-1": {"titre_fr": "Le début & <la suite>"}, "1-2": {"titre_fr": "Deux"}}}, "43513": {"eps": {"1-1": {"titre_fr": "Faux"}}}}})
env = dict(os.environ, NFO_FR_RACINES=T + "/nfo", NFO_FR_SONARR=T + "/config/sonarr/sonarr.db", NFO_FR_CACHE=T + "/cache.json", NFO_FR_SAUVEGARDES=T + "/sauv")
lance = lambda *a: subprocess.run([sys.executable, "-I", SCRIPTS + "/nfo-episodes-fr.py", *a], env=env, capture_output=True, text=True)
etat = lambda: {n: open(W + n, encoding="utf-8", newline="").read() for n in sorted(os.listdir(W)) if n != "lien.nfo"}
avant = etat()
x = lance("--simuler")
v("simulation : une fiche changerait, rien n'est écrit", x.returncode == 0 and "1 fiches changeraient" in x.stdout and etat() == avant and not os.path.exists(T + "/sauv"), x.stdout + x.stderr)
v("série douteuse laissée", "numérotation douteuse" in x.stdout)
x = lance("--appliquer")
ap = etat()
v("appliqué : seul le titre sûr change, texte protégé, fins de ligne gardées", [n for n in ap if ap[n] != avant[n]] == ["a.nfo"]
  and ap["a.nfo"] == avant["a.nfo"].replace("The Start &amp; More", "Le début &amp; &lt;la suite&gt;"), x.stdout + x.stderr)
v("second passage : plus rien à faire", "0 fiches changeraient" in lance("--simuler").stdout)
x = lance("--retour", T + "/sauv/" + sorted(os.listdir(T + "/sauv"))[0])
v("retour : contenu d'avant remis", etat() == avant and "1 fiches remises" in x.stdout, x.stdout + x.stderr)
v("sans argument : rien n'est fait", lance().returncode == 2 and etat() == avant)

print("%d réussis, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
