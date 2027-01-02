#!/usr/bin/env python3
"""Essai hors ligne de la lecture des noms de scripts/qualite/import-noms-debrid.py (import-noms-motifs-20261229). Tous les titres sont
INVENTÉS. Faux Radarr et faux Sonarr en mémoire (chaine_faux), état dans un dossier temporaire, aucun réseau.
Vérifie les lectures (saison en lettres, numéro absolu, numéro dans la saison, « Partie 2 », titre français contre titre d'origine,
année absente) et surtout ce que l'outil NE fait PAS : aucune écriture hors --appliquer, aucune proposition lue par l'outil envoyée sans
--confirmer, jamais d'import ni de simulation de fusion pour un titre du Trident. Code 0 si tout passe, 1 sinon."""
import json, os, shutil, sys, tempfile
TMP = tempfile.mkdtemp(prefix="import-noms-motifs-test-")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chaine_faux import FauxArr, bilan, charger, cl, element, verifier   # noqa: E402
os.environ["IMPORT_NOMS_ETAT"] = TMP
ind = charger("qualite/import-noms-debrid.py", "import_noms_debrid")

# ---------------------------------------------------------------- lectures pures
S = ind.lire_saison
verifier("saison : S03, Saison 2, Saison.Deux, Season Two, 2e saison, Troisième saison",
         [S("Les.Lanternes.de.Brume.S03.MULTI.1080p"), S("Le.Phare.Saison.2.MULTI"), S("Le.Phare.Saison.Deux.1080p"), S("The Lighthouse Season Two"),
          S("Le Phare - 2e saison"), S("Le Phare, Troisième saison")] == [3, 2, 2, 2, 2, 3])
verifier("saison : S01E02 n'est pas une saison de dossier, deux saisons différentes = aucune, rien = aucune",
         [S("Le.Phare.S01E02.1080p"), S("Le.Phare.S01.S02.1080p"), S("Le Phare 1080p")] == [None, None, None])
verifier("partie : Partie 2, Part II, 2ème partie, Deuxième partie, 1ere partie ; rien",
         [ind.lire_partie(x) for x in ("Le Hibou Partie 2", "The Owl Part II", "Le Hibou - 2ème partie", "Le Hibou, Deuxième partie",
                                       "243-Le Serment du Hibou - 1ere partie.mkv", "Le Hibou")] == [2, 2, 2, 2, 1, None])
E = ind.lire_episode
verifier("épisode : numéro en tête (« 241-Titre », « 01 - Titre », « 072.Titre »)",
         [E(x)["numero"] for x in ("241-Le marché aux horloges.mkv", "01 - Les Clés du gardien.mkv", "072.Le dernier bac.mkv")] == [241, 1, 72])
verifier("épisode : « Partie 2 » et « 2éme partie » ne sont jamais le numéro",
         [E(x)["numero"] for x in ("243-Le Serment du Hibou - 1ere partie.mkv", "244-Le Serment du Hibou - 2éme partie.mkv",
                                   "Le Hibou Partie 2 - 14.mkv", "Le Hibou - Part II.mkv")] == [243, 244, 14, None])
verifier("épisode : « Titre - 241 » des animés, crochets, version v2, résolution et son ignorés",
         [E(x)["numero"] for x in ("[Groupe] Les Lanternes de Brume - 241 [1080p][A1B2C3D4].mkv", "Les Lanternes de Brume - 09v2 (BD 1080p AAC 2.0).mkv",
                                   "Les.Lanternes.de.Brume.-.045.1080p.x264.AAC.2.0.mkv")] == [241, 9, 45])
verifier("épisode : « Épisode 12 », « E07 » avec une année, « #09 », « Ep.3 »",
         [E(x)["numero"] for x in ("Les Lanternes Épisode 12 VOSTFR 1080p x264.mkv", "Les.Jardins.de.Verre.E07.1991.FRENCH.1080i.BluRay.REMUX.AVC.mkv",
                                   "Les Lanternes #09.mkv", "Les.Lanternes.Ep.3.720p.mkv")] == [12, 7, 9, 3])
verifier("épisode : saison et épisode écrits (S02E05, 2x05, « Saison Deux Épisode 5 », S02E05E06)",
         [E(x)["se"] for x in ("Le.Phare.S02E05.1080p.mkv", "Le Phare 2x05.mkv", "Le Phare Saison Deux Épisode 5.mkv", "Le.Phare.S02E05E06.mkv")]
         == [[(2, 5)], [(2, 5)], [(2, 5)], [(2, 5), (2, 6)]])
verifier("épisode : rien à lire (titre seul, « 1080p AAC 2.0 », année seule), deux numéros en tête = fichier double, « 118-3 horloges » = 118",
         [E(x)["numero"] for x in ("Bonus.mkv", "Les Lanternes 1080p AAC 2.0.mkv", "Les Lanternes 2019.mkv", "01-02 - Ouverture.mkv", "118-3 horloges.mkv")]
         == [None, None, None, None, 118] and "plusieurs épisodes" in E("01-02 - Ouverture.mkv")["forme"])


def ep(ident, saison, numero, absolu=None):
    return {"id": ident, "seasonNumber": saison, "episodeNumber": numero, "absoluteEpisodeNumber": absolu, "sceneAbsoluteEpisodeNumber": absolu,
            "title": "Episode %d" % numero}


S8 = [ep(800 + i, 8, i, 240 + i) for i in range(1, 5)]                  # saison 8 : numéros absolus 241 à 244
corr, lecture, defaut = ind.rapprocher_noms(["/d/241-Le marché aux horloges.mkv", "/d/242-La pluie sur les toits.mkv", "/d/243-La Marée.mkv",
                                             "/d/244-Le Serment du Hibou - 2éme partie.mkv"], S8, 8)
verifier("pack d'animé : numéro absolu, chaque fichier sur son épisode",
         defaut is None and lecture.startswith("numéro absolu") and [corr[c]["id"] for c in sorted(corr)] == [801, 802, 803, 804])
S2 = [ep(200 + i, 2, i, 10 + i) for i in range(1, 4)]                   # saison 2 : épisodes 1 à 3, absolus 11 à 13
corr, lecture, defaut = ind.rapprocher_noms(["/d/01 - Le Nord.mkv", "/d/02 - Le Sud.mkv", "/d/03 - L'Est.mkv"], S2, 2)
verifier("pack « Saison Deux » : numéro dans la saison", defaut is None and lecture.startswith("numéro dans la saison 2")
         and [corr[c]["id"] for c in sorted(corr)] == [201, 202, 203])
S1 = [ep(100 + i, 1, i, i) for i in range(1, 4)]
corr, lecture, defaut = ind.rapprocher_noms(["/d/01 - A.mkv", "/d/02 - B.mkv"], S1)
verifier("saison 1 : numéro absolu et numéro dans la saison disent la même chose (une lecture, pas de refus), épisode manquant admis",
         defaut is None and [corr[c]["id"] for c in sorted(corr)] == [101, 102])
DEUX = [ep(301, 1, 1, 1), ep(302, 1, 2, 2), ep(311, 2, 1, 13), ep(312, 2, 2, 14)]
verifier("refus : deux lectures possibles qui ne donnent pas les mêmes épisodes",
         "double lecture" in (ind.rapprocher_noms(["/d/01 - A.mkv", "/d/02 - B.mkv"], DEUX, 2)[2] or ""))
verifier("refus : deux fichiers sur le même épisode", "même épisode" in (ind.rapprocher_noms(["/d/241-A.mkv", "/d/241 - A bis.mkv"], S8)[2] or ""))
verifier("refus : un numéro qui n'est celui d'aucun épisode pris", "aucun épisode pris" in (ind.rapprocher_noms(["/d/241-A.mkv", "/d/299-Z.mkv"], S8)[2] or ""))
verifier("refus : un fichier sans numéro, un fichier double", "aucun numéro" in (ind.rapprocher_noms(["/d/241-A.mkv", "/d/Bonus.mkv"], S8)[2] or "")
         and "plusieurs épisodes" in (ind.rapprocher_noms(["/d/01-02 - A.mkv"], S1)[2] or ""))
verifier("refus : le dossier dit une saison où rien n'a été pris, et les numéros ne sont pas absolus",
         ind.rapprocher_noms(["/d/01 - A.mkv", "/d/02 - B.mkv"], S2, 5)[0] is None)
corr, lecture, defaut = ind.rapprocher_noms(["/d/Le.Phare.S02E02.mkv", "/d/Le Phare 2x03.mkv"], S2)
verifier("saison et épisode écrits : rattachés sans interprétation", defaut is None and [corr[c]["id"] for c in sorted(corr)] == [203, 202])

FILM = {"title": "La Nuit des Cerfs-Volants", "originalTitle": "Kite Night", "year": 2017,
        "alternateTitles": [{"title": "Kite Night: Part II"}, {"title": "L'Âge des Cerfs-Volants & du Vent"}]}
C = ind.titres_connus(FILM)
R = lambda n: ind.titre_reconnu(n, C, 2017)   # noqa: E731
verifier("titre : français contre titre d'origine, les deux reconnus", R("La Nuit des Cerfs-Volants [4K].mkv") == "La Nuit des Cerfs-Volants"
         and R("Kite.Night.2017.MULTI.1080p.WEB.x264-EQUIPE.mkv") == "Kite Night")
verifier("titre : année absente admise, année voisine admise, autre année refusée",
         R("kite night.mkv") == "Kite Night" and R("Kite Night (2018).mkv") == "Kite Night" and R("Kite Night 2009 1080p.mkv") is None)
verifier("titre : « Partie 2 » = « Part II » = « 2ème partie », jamais confondu avec le titre nu ni avec une autre partie",
         R("Kite Night Partie 2.mkv") == "Kite Night: Part II" and R("Kite.Night.2eme.Partie.1080p.mkv") == "Kite Night: Part II"
         and R("Kite Night Part 3.mkv") is None and R("Kite Night 2.mkv") is None)
verifier("titre : accents, apostrophe ou point, « & » contre « et », trait d'union",
         R("L.Age.des.Cerfs.Volants.et.du.Vent.VOF.2160p.mkv") == "L'Âge des Cerfs-Volants & du Vent" and R("La Nuit des Cerfs Volants.mkv") is not None
         and R("La nuit des cerfsvolants 2017.mkv") is not None)
verifier("titre : un mot de plus, un autre titre, un nom vide : rien", [R("Kite Night Returns.mkv"), R("Le Jour des Cerfs.mkv"), R("")] == [None] * 3)

# ---------------------------------------------------------------- bout en bout, faux Radarr et faux Sonarr
T = cl.epoch("2026-12-28T14:00:00Z")
Q = {"quality": {"id": 3, "name": "WEBDL-1080p", "source": "webdl", "resolution": 1080}, "revision": {"version": 1}}
PACK = ("Single episode file contains all episodes in seasons. Review file name or manually import",
        "One or more episodes expected in this release were not imported or missing from the release")
PAR_ID = ("Found matching movie via grab history, but release was matched to movie by ID. Manual Import required.",)
SYM = "/data/library/.decypharr-symlinks/"
FUSIONS = []
ind.simuler_fusion = lambda dl, episode=None: FUSIONS.append(dl) or {"verdict": "refus", "raison": "essai"}


def grab(dl, cle, ident, titre, episode=None):
    x = {"eventType": "grabbed", "downloadId": dl, cle: ident, "sourceTitle": titre, "quality": Q, "languages": [{"id": 2, "name": "French"}],
         "date": "2026-12-28T02:00:00Z", "data": {"releaseGroup": "EQUIPE", "downloadUrl": "http://faux/download?apikey=SECRETSECRET"}}
    return dict(x, episodeId=episode) if episode else x


def cand(chemin, rejets=(PACK[0],), **plus):
    return dict({"path": chemin, "size": 1000, "rejections": [{"reason": r, "type": "permanent"} for r in rejets], "indexerFlags": 0}, **plus)


def lignes(ident, titre, dossier, dl, eps, messages=PACK, chemin=None):
    return [dict(element("sonarr", ident, titre, dossier, dl, "2026-12-28T02:00:00Z", messages=messages, chemin=chemin, saison=e["seasonNumber"],
                         episode=e["episodeNumber"]), episodeId=e["id"]) for e in eps]


D8, D2, DT = "Les.Lanternes.de.Brume.S08.MULTI.VFF.1080p.WEB-EQUIPE", "Le.Phare.des.Sept.Vents.Saison.Deux.MULTI.1080p-EQUIPE", "Les.Marais.S08.MULTI-EQUIPE"
file_s = (lignes(60, "Les Lanternes de Brume", D8, "C0DE0060", S8) + lignes(61, "Le Phare des Sept Vents", D2, "C0DE0061", S2)
          + lignes(62, "Les Marais Immobiles", DT, "C0DE0062", S8, chemin="/data/trident/series/Les Marais Immobiles")
          + lignes(63, "Un Seul Bloc", "Un.Seul.Bloc.S01-EQUIPE", "C0DE0063", S1)
          + lignes(64, "Il En Manque", "Il.En.Manque.S01-EQUIPE", "C0DE0064", S1, messages=PACK[1:]))
histo_s = {60: [grab("C0DE0060", "seriesId", 60, D8.replace("S08", "2011.S08"), e["id"]) for e in S8],
           61: [grab("C0DE0061", "seriesId", 61, "Le.Phare.des.Sept.Vents.2014.S02.MULTI.1080p-EQUIPE", e["id"]) for e in S2],
           62: [grab("C0DE0062", "seriesId", 62, DT, e["id"]) for e in S8],
           63: [grab("C0DE0063", "seriesId", 63, "Un.Seul.Bloc.S01-EQUIPE", e["id"]) for e in S1],
           64: [grab("C0DE0064", "seriesId", 64, "Il.En.Manque.S01-EQUIPE", e["id"]) for e in S1]}
N8 = ["241-Le marché aux horloges.mkv", "242-La pluie sur les toits.mkv", "243-Le Serment du Hibou - 1ere partie.mkv", "244-Le Serment du Hibou - 2éme partie.mkv"]
manuel_s = {"C0DE0060": [cand(SYM + "sonarr/%s/%s" % (D8, n), episodes=[{"id": e["id"]} for e in S8]) for n in N8],     # l'application a lu le dossier
            "C0DE0061": [cand(SYM + "sonarr/%s/%02d - Titre %d.mkv" % (D2, i, i), rejets=("Unable to parse file",)) for i in (1, 2, 3)],
            "C0DE0062": [cand(SYM + "sonarr/%s/%s" % (DT, n)) for n in N8],
            "C0DE0063": [cand(SYM + "sonarr/Un.Seul.Bloc.S01-EQUIPE/Un Seul Bloc integrale.mkv", episodes=[{"id": e["id"]} for e in S1])]}
episodes = {60: S8, 61: S2, 62: S8, 63: S1, 64: S1}

file_r = [element("radarr", 70, "La Nuit des Cerfs-Volants", "Kite Night [4K].mkv", "C0DE0070", "2026-12-28T02:00:00Z", messages=PAR_ID),
          element("radarr", 71, "Le Film Sans Rapport", "Tout Autre Chose.mkv", "C0DE0071", "2026-12-28T02:00:00Z", messages=PAR_ID),
          element("radarr", 72, "La Nuit des Cerfs-Volants", "Kite Night.mkv", "C0DE0072", "2026-12-28T02:00:00Z", messages=PAR_ID,
                  chemin="/data/trident/films/La Nuit des Cerfs-Volants")]
for r in file_r:
    r["movie"]["year"] = 2017
fiches = {70: dict(FILM, id=70), 71: {"id": 71, "title": "Le Film Sans Rapport", "originalTitle": "The Unrelated Film", "year": 2017, "alternateTitles": []},
          72: dict(FILM, id=72)}
histo_r = {i: [grab("C0DE00%d" % i, "movieId", i, "Version.Prise.2017.MULTI.1080p.WEB-EQUIPE")] for i in (70, 71, 72)}
manuel_r = {"C0DE0070": [cand(SYM + "radarr/Kite Night [4K]/Kite Night [4K].mkv", rejets=PAR_ID)],
            "C0DE0071": [cand(SYM + "radarr/Tout Autre Chose/Tout Autre Chose.mkv", rejets=())],
            "C0DE0072": [cand(SYM + "radarr/Kite Night/Kite Night.mkv", rejets=())]}


def sonarr(ecriture=False):
    return FauxArr("sonarr", {"/queue": file_s, "/history/series": lambda p: histo_s.get(int(p["seriesId"]), []),
                              "/manualimport": lambda p: manuel_s.get(p["downloadId"], []),
                              "/episode": lambda p: episodes.get(int(p["seriesId"]), [])}, ecriture=ecriture)


def radarr(ecriture=False):
    routes = {"/queue": file_r, "/history/movie": lambda p: histo_r.get(int(p["movieId"]), []), "/manualimport": lambda p: manuel_r.get(p["downloadId"], [])}
    routes.update({"/movie/%d" % i: f for i, f in fiches.items()})
    return FauxArr("radarr", routes, ecriture=ecriture, titres={70, 71, 72})


ENVOIS = []
envoyer = lambda titre, msg: ENVOIS.append((titre, msg)) or True   # noqa: E731

verifier("concerne : pack aux fichiers numérotés et « rattaché par identifiant » visés ; « il manque des épisodes » seul : non",
         ind.concerne(file_s[0]) and ind.concerne(file_r[0]) and not ind.concerne(file_s[-1])
         and not ind.concerne(dict(file_s[0], statusMessages=[{"title": "x", "messages": [PACK[0], "Not an upgrade for existing episode file(s)"]}])))

arrs = {"radarr": radarr(), "sonarr": sonarr()}
code, props, refus = ind.passage("--simuler", T, arrs, envoyer)
P = {p["download_id"]: p for p in props}
X = {x["download_id"]: x for x in refus}
tous = arrs["radarr"].journal + arrs["sonarr"].journal
verifier("simulation : code 0, GET seulement, rien d'écrit, rien d'envoyé",
         code == 0 and all(j[0] == "GET" for j in tous) and os.listdir(TMP) == [] and ENVOIS == [])
verifier("simulation : seules /queue, /history, /manualimport, /episode et la fiche du film sont lues (aucune recherche, aucune commande)",
         {j[1].split("?")[0].rsplit("/", 1)[0] if j[1].startswith("/movie/") else j[1].split("?")[0] for j in tous}
         == {"/queue", "/history/movie", "/history/series", "/manualimport", "/episode", "/movie"})
p = P.get("C0DE0060") or {}
verifier("pack d'animé : proposition à confirmer, numéro absolu, un fichier par épisode (et non la saison entière lue dans le dossier)",
         p.get("a_confirmer") is True and p.get("lecture", "").startswith("numéro absolu") and [f["episodeIds"] for f in p["files"]] == [[801], [802], [803], [804]]
         and [c["episode"] for c in p["correspondances"]] == ["S08E01", "S08E02", "S08E03", "S08E04"] and p["sans_fichier"] == 0)
p = P.get("C0DE0061") or {}
verifier("pack « Saison Deux » : proposition à confirmer, numéro dans la saison 2",
         p.get("a_confirmer") is True and "dans la saison 2" in p.get("lecture", "") and [f["episodeIds"] for f in p["files"]] == [[201], [202], [203]])
x = X.get("C0DE0062") or {}
verifier("série du Trident : jamais d'import, aucune simulation de fusion, mais les noms lus sont rendus pour le geste à la main",
         "C0DE0062" not in P and "jamais d'import" in x.get("raison", "") and len(x.get("correspondances") or []) == 4 and FUSIONS == []
         and "(4 épisodes)" in x.get("nom", ""))
verifier("un seul fichier pour toute la saison : refus, à la main", "non établis" in (X.get("C0DE0063") or {}).get("raison", ""))
verifier("« il manque des épisodes » seul : ni proposition ni refus (autre blocage, hors de l'outil)", "C0DE0064" not in P and "C0DE0064" not in X)
p = P.get("C0DE0070") or {}
verifier("film rattaché par identifiant, titre d'origine reconnu dans le nom rendu : proposition à confirmer",
         p.get("a_confirmer") is True and p.get("titre_reconnu") == "Kite Night" and p["files"][0]["movieId"] == 70)
verifier("film rattaché par identifiant, aucun titre connu dans le nom : refus, la prudence de l'application est gardée",
         "C0DE0071" not in P and "prudence" in (X.get("C0DE0071") or {}).get("raison", ""))
x = X.get("C0DE0072") or {}
verifier("film du Trident rattaché par identifiant : refus sans simulation, titre reconnu dit", "jamais d'import" in x.get("raison", "")
         and x.get("titre_reconnu") == "Kite Night" and FUSIONS == [])
verifier("aucun secret de l'historique dans les propositions ni les refus", "SECRETSECRET" not in json.dumps(props) + json.dumps(refus))

# ---------------------------------------------------------------- --signaler (la minuterie) : aucune écriture dans les applications
arrs = {"radarr": radarr(), "sonarr": sonarr()}
code, props, refus = ind.passage("--signaler", T, arrs, envoyer)
d = json.load(open(os.path.join(TMP, "propositions.json"), encoding="utf-8"))
verifier("--signaler : GET seulement, propositions.json écrit (3 propositions, 4 refus, aucune fusion)",
         code == 0 and all(j[0] == "GET" for j in arrs["radarr"].journal + arrs["sonarr"].journal)
         and (len(d["propositions"]), len(d["refus"]), d["fusions"]) == (3, 4, []))
verifier("--signaler : une notification par élément, le geste proposé nomme --confirmer et l'identifiant",
         len(ENVOIS) == 7 and all(t.startswith("Import bloqué : ") for t, _ in ENVOIS)
         and any("--appliquer --confirmer C0DE0060" in m for _, m in ENVOIS))
n = len(ENVOIS)
ind.passage("--signaler", T + 1800, {"radarr": radarr(), "sonarr": sonarr()}, envoyer)
verifier("--signaler, passage suivant : aucune notification répétée", len(ENVOIS) == n)

# ---------------------------------------------------------------- --appliquer : rien sans --confirmer
arrs = {"radarr": radarr(ecriture=True), "sonarr": sonarr(ecriture=True)}
code, props, refus = ind.passage("--appliquer", T + 3600, arrs, envoyer)
verifier("--appliquer seul : les propositions lues par l'outil ne sont PAS envoyées",
         code == 0 and not arrs["radarr"].ecritures() and not arrs["sonarr"].ecritures() and len(props) == 3)
arrs = {"radarr": radarr(ecriture=True), "sonarr": sonarr(ecriture=True)}
code, props, refus = ind.passage("--appliquer", T + 3700, arrs, envoyer, confirmer=["c0de0060"])
ecr = arrs["sonarr"].ecritures()
verifier("--appliquer --confirmer <identifiant> : UNE commande ManualImport, pour ce téléchargement seul, acceptée par l'application",
         code == 0 and not arrs["radarr"].ecritures() and len(ecr) == 1 and ecr[0][1] == "/command" and ecr[0][2]["name"] == "ManualImport"
         and {f["downloadId"] for f in ecr[0][2]["files"]} == {"C0DE0060"} and arrs["sonarr"].refus == []
         and [f["episodeIds"] for f in ecr[0][2]["files"]] == [[801], [802], [803], [804]])
verifier("--appliquer : jamais le titre du Trident, même confirmé",
         not {"C0DE0062", "C0DE0072"} & {f["downloadId"] for a in arrs.values() for j in a.ecritures() for f in (j[2] or {}).get("files") or []})
arrs = {"radarr": radarr(ecriture=True), "sonarr": sonarr(ecriture=True)}
ind.passage("--appliquer", T + 3800, arrs, envoyer, confirmer=["C0DE0062", "C0DE0072", "C0DE0071"])
verifier("--appliquer --confirmer sur un refus (Trident, titre non reconnu) : aucune écriture", not arrs["radarr"].ecritures() and not arrs["sonarr"].ecritures())
verifier("usage : --confirmer sans --appliquer, sans identifiant, ou identifiant mal formé -> code 2",
         [ind.main(a) for a in (["--simuler", "--confirmer", "C0DE0060"], ["--appliquer", "--confirmer"], ["--appliquer", "--confirmer", "pas-un-id"])] == [2, 2, 2])

shutil.rmtree(TMP, ignore_errors=True)
sys.exit(bilan())
