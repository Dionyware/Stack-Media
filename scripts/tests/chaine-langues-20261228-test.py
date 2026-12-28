#!/usr/bin/env python3
"""chaine-langues-20261228-test.py : HORS LIGNE (faux Bazarr / Sonarr / Radarr / ntfy en mémoire, dossiers temporaires, aucun réseau).
  1. bilan des traductions : une traduction recalée par st-calage.py n'est plus jugée ratée (horodatages changés exprès) ;
  2. bazarr-films-vo : fichier entendu tout en français hors file ;
  3. bazarr-series-vo : séries à sous-titres incrustés (profil Bazarr sans français) hors file ; série stérile limitée par passage ;
  4. pret-a-regarder : films en VO (sous-titre là, ou 6 h, première passe muette, fichier remplacé jamais annoncé) ;
  5. bazarr-arrivees : choix, rythme, liens AllDebrid, relevé du résultat, passage complet sur un faux Bazarr ;
  6. st-couverture : catégories, niveaux, raisons, .fr.srt vidés exprès jamais signalés, tronqués et dépassements.
Lancer : python3 -I scripts/tests/chaine-langues-20261228-test.py"""
import importlib.util, json, os, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
TMP = tempfile.mkdtemp(prefix="chaine-langues-")
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
os.environ.update(ST_TRADUIRE_ETAT=TMP + "/st", PRET_ETAT=TMP + "/pret", BAZARR_ARRIVEES_ETAT=TMP + "/arr", ST_COUVERTURE_ETAT=TMP + "/couv",
                  ST_TRADUIRE_CALAGE=TMP + "/calage-journal.json", BAZARR_VO_ETAT=TMP + "/vo", BAZARR_SERIES_VO_ETAT=TMP + "/svo",
                  ST_CALAGE_ETAT=TMP + "/calage", ST_TRADUIRE_PRIO_SERIES=TMP + "/prio.json", ST_TRADUIRE_MA_LISTE=TMP + "/ma-liste.json",
                  ST_TRADUIRE_OCR=TMP + "/ocr", RECALER_JOURNAL=TMP + "/recales.jsonl", BAZARR_PRIO_ETAT=TMP + "/prio.json")
sys.path.insert(0, SCRIPTS)
import lib_commun as lc   # noqa: E402
if os.path.realpath(SCRIPTS) != "/srv/media-stack/scripts":
    lc.RACINE, lc.SCRIPTS_REELS = "/srv/media-stack", os.path.realpath(SCRIPTS) + "/"


def charge(nom, fic):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(SCRIPTS, fic))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


N, KO = [0], []


def verifier(nom, ok, detail=""):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "   %s" % (str(detail)[:400],)))
    if not ok:
        KO.append(nom)


# ---------------------------------------------------------------- 1. bilan et calage
st = charge("st_traduire_nuit", "st-traduire-nuit.py")
src = [(1000, 2000, "Hello there, how are you?"), (3000, 4000, "I am fine, thank you.")]
dst = [(a + 2500, z + 2500, t) for (a, z, _), t in zip(src, ("Bonjour, comment vas-tu ?", "Je vais bien, merci."))]
verifier("traduction recalée, sans le correctif : jugée ratée (horodatages)", any("horodatages" in d for d in st.controle_qualite(src, dst)))
verifier("traduction recalée par st-calage : bonne", st.controle_qualite(src, dst, recale=True) == [])
verifier("recalée mais une réplique en moins : toujours ratée", any("répliques" in d for d in st.controle_qualite(src, dst[:1], recale=True)))
verifier("journal du calage absent : aucun fichier recalé", st.recales() == set())
json.dump([{"fichier": "/x/a.fr.srt"}, {"fichier": "/x/b.fr.srt", "remis": True}], open(TMP + "/calage-journal.json", "w"))
verifier("journal du calage : recalés, sauf ceux remis par --retour", st.recales() == {"/x/a.fr.srt"})
os.makedirs(TMP + "/x")
fr, en = TMP + "/x/a.fr.srt", TMP + "/x/a.en.srt"


def srt(cues):
    return "\n".join("%d\n00:00:%02d,%03d --> 00:00:%02d,%03d\n%s\n" % (i + 1, a // 1000, a % 1000, z // 1000, z % 1000, t) for i, (a, z, t) in enumerate(cues))


open(fr, "w").write(srt(dst)); open(en, "w").write(srt(src))
fait = {"fichier": fr, "source_hote": en}
verifier("verifier_fait : fichier non recalé et horodatages différents = ratée", st.verifier_fait(fait)[0] != [])
json.dump([{"fichier": fr}], open(TMP + "/calage-journal.json", "w"))
verifier("verifier_fait : traduction recalée = bonne", st.verifier_fait(fait) == ([], True))
json.dump([{"fichier": en}], open(TMP + "/calage-journal.json", "w"))
verifier("verifier_fait : source anglaise recalée = bonne aussi", st.verifier_fait(fait) == ([], True))

# ---------------------------------------------------------------- 2. films : VF entendue
BFV = charge("bfv", "bazarr-films-vo.py")


def film(i, audio="eng", **x):
    return dict({"id": i, "hasFile": True, "title": "Film %d" % i, "year": 2020, "tmdbId": 1000 + i, "added": "2026-12-0%d" % (i % 9 + 1),
                 "originalLanguage": {"name": "English"},
                 "movieFile": {"path": "/data/trident/films/F%d/f%d.mkv" % (i, i), "size": 100 + i, "mediaInfo": {"audioLanguages": audio}}}, **x)


def ecoute(chemin, taille, *langues, confiance="haute"):
    return {chemin: {"taille": taille, "pistes": [{"n": n, "langue": l, "confiance": confiance} for n, l in enumerate(langues)]}}


R = [film(1), film(2, "und"), film(3), film(4)]
Z = [{"radarrId": i, "title": "Film %d" % i, "subtitles": []} for i in (1, 2, 3, 4)]
ent = {}
ent.update(ecoute("/data/trident/films/F1/f1.mkv", 101, "fr"))                       # entendu français, étiqueté eng
ent.update(ecoute("/data/trident/films/F2/f2.mkv", 102, "fr", "en"))                 # MULTi entendu
ent.update(ecoute("/data/trident/films/F3/f3.mkv", 103, "fr", confiance="moyenne"))  # doute
ent.update(ecoute("/data/trident/films/F4/f4.mkv", 999, "fr"))                       # fichier changé depuis l'écoute
c, cpt = BFV.candidats(R, Z, {"films": {}}, {}, maintenant=1e9, entendues=ent)
verifier("film entendu tout en français : hors file et compté", [x["id"] for x in c] == [2, 3, 4] or sorted(x["id"] for x in c) == [2, 3, 4], (c, cpt))
verifier("compteur VF seule", cpt["vf_seule"] == 1 and cpt["vo"] == 3, cpt)
c0, cpt0 = BFV.candidats(R, Z, {"films": {}}, {}, maintenant=1e9)
verifier("sans écoute : comme avant (4 films)", len(c0) == 4 and cpt0["vf_seule"] == 0, cpt0)

# ---------------------------------------------------------------- 3. séries : profil sans français, série stérile
BSV = charge("bsv", "bazarr-series-vo.py")
PROFILS = [{"profileId": 2, "items": [{"language": "fr", "forced": "False"}, {"language": "fr", "forced": "True"}, {"language": "en", "forced": "False"}]},
           {"profileId": 3, "items": [{"language": "fr", "forced": "True"}]}, {"profileId": 5, "items": []}, {"profileId": 7, "items": []}]
verifier("profils sans français complet : 3 (forcés seuls), 5 et 7 (vides)", BSV.profils_sans_fr(PROFILS) == {3, 5, 7})
SER = [{"id": 1, "title": "Incrustes", "originalLanguage": {"name": "Japanese"}, "tmdbId": 1},
       {"id": 2, "title": "Normale", "originalLanguage": {"name": "Japanese"}, "tmdbId": 2}]
EPS = {1: [({"id": 10 + i, "seasonNumber": 1, "episodeNumber": i}, {"path": "/data/s/i%d.mkv" % i, "mediaInfo": {"audioLanguages": "jpn"}}) for i in range(1, 4)],
       2: [({"id": 20 + i, "seasonNumber": 1, "episodeNumber": i}, {"path": "/data/s/n%d.mkv" % i, "mediaInfo": {"audioLanguages": "jpn"}}) for i in range(1, 4)]}
BZ = {k: {"subtitles": []} for k in list(range(11, 14)) + list(range(21, 24))}
c, cpt = BSV.candidats(SER, EPS, BZ, {"episodes": {}}, {}, maintenant=1e9, sans_fr={1})
verifier("série à sous-titres incrustés (profil Bazarr sans français) : jamais dans la file", {x["serie"] for x in c} == {"Normale"} and cpt["profil"] == 3, cpt)
c, cpt = BSV.candidats(SER, EPS, BZ, {"episodes": {}}, {}, maintenant=1e9)
verifier("sans le profil (Bazarr muet) : comme avant", len(c) == 6 and cpt["profil"] == 0)
T = 1e9
etat = {"episodes": {str(i): {"t": T - 3600, "res": "rien", "serie": "A"} for i in range(15)}}
etat["episodes"].update({str(100 + i): {"t": T - 3600, "res": "rien", "serie": "B"} for i in range(14)})
etat["episodes"].update({str(200 + i): {"t": T - 3600, "res": "rien", "serie": "C"} for i in range(20)})
etat["episodes"]["299"] = {"t": T - 3600, "res": "trouve", "serie": "C"}
etat["episodes"].update({str(300 + i): {"t": T - 40 * 86400, "res": "rien", "serie": "D"} for i in range(20)})
verifier("stérile : 15 recherches sans rien (A) ; pas 14 (B), pas si une a trouvé (C), pas les vieilles (D)", BSV.steriles(etat, maintenant=T) == {"A"})
liste = [{"serie": "A", "eid": i} for i in range(10)] + [{"serie": "B", "eid": 100 + i} for i in range(4)] + [{"serie": "C", "eid": 200 + i} for i in range(20)]
lot = BSV.repartir(liste, 15, {"A"})
verifier("série stérile : 3 par passage, le reste aux suivantes, 15 en tout", [x["serie"] for x in lot] == ["A"] * 3 + ["B"] * 4 + ["C"] * 8, [x["serie"] for x in lot])
lot = BSV.repartir(liste[:12], 15, {"A"})
verifier("file courte : complétée par la série stérile (aucune recherche perdue)", len(lot) == 12 and [x["serie"] for x in lot][:5] == ["A"] * 3 + ["B"] * 2)
verifier("aucune série stérile : les n premiers, comme avant", BSV.repartir(liste, 15, set()) == liste[:15])

# ---------------------------------------------------------------- 4. « Prêt à regarder » : films en VO
pr = charge("pret_a_regarder", "pret-a-regarder.py")
MAINT = time.time()
ENVOIS, FILMS, ST_FILM = [], [], {}


def rfilm(i, arrive, audio="eng", origine="English", titre=None):
    return {"id": i, "title": titre or "Film %d" % i, "year": 2024, "hasFile": True, "tmdbId": 500 + i, "images": [],
            "originalLanguage": {"name": origine}, "movieFile": {"dateAdded": pr.iso(arrive), "mediaInfo": {"audioLanguages": audio}, "languages": []}}


def faux_arr(base, cle, chemin):
    if chemin == "/series":
        return []
    if chemin == "/movie":
        return FILMS
    raise AssertionError(chemin)


pr.st.arr = faux_arr
pr.st.rangs = lambda: {}
pr.st.Bazarr = lambda: object()
pr.sous_titre_fr = lambda bz, i, es, film=False: ST_FILM.get(i, (False, "aucun sous-titre français")) if film else (False, "")
pr.lc.ntfy = lambda titre, msg, *a, **k: ENVOIS.append((titre, msg, k)) or True
FILMS[:] = [rfilm(1, MAINT - 3600), rfilm(2, MAINT - 40 * 86400)]
pr.passage(True, MAINT)
e = pr.charger()
verifier("films, première passe : présents notés, aucune notification", not ENVOIS and e["films_vus"] == [1, 2] and not e.get("films"))
A = MAINT + 3600
FILMS[:] = [rfilm(1, A - 900), rfilm(2, MAINT - 40 * 86400), rfilm(3, A - 900), rfilm(4, A - 900, audio="eng / fre"), rfilm(5, A - 900, "fre", "French"),
            rfilm(6, A - 120)]
pr.passage(True, A)
e = pr.charger()
verifier("fichier remplacé (film déjà vu), VF/MULTi et film français : jamais annoncés ; VO sans sous-titre : attend", not ENVOIS and set(e["films"]) == {"3", "6"}, (ENVOIS, e.get("films")))
ST_FILM[3] = (True, "fichier x.fr.srt")
pr.passage(True, A + 900)
verifier("film en VO avec sous-titre français : UNE notification", len(ENVOIS) == 1 and ENVOIS[0][0] == "Film 3 (2024) : prêt à regarder"
         and "sous-titres français prêts" in ENVOIS[0][1] and ENVOIS[0][2].get("fiche") == ("movie", 503), ENVOIS)
verifier("règle de politique « pret-a-regarder » et catégorie « ajout » pour un film",
         lc.regle_de(ENVOIS[0][0], ENVOIS[0][1])[0] == "pret-a-regarder" and lc.famille(ENVOIS[0][0], ENVOIS[0][1])[1] == "ajout")
ENVOIS.clear()
pr.passage(True, A + 1800)
verifier("pas de doublon ; l'autre film attend son sous-titre (moins de 6 h)", not ENVOIS)
pr.passage(True, A + 6 * 3600 + 60)
verifier("au bout de 6 h : annoncé « sans sous-titres français »", len(ENVOIS) == 1 and ENVOIS[0][0] == "Film 6 (2024) : prêt à regarder"
         and "sans sous-titres français pour l'instant" in ENVOIS[0][1], ENVOIS)
ENVOIS.clear()
pr.passage(True, A + 7 * 3600)
verifier("puis plus rien", not ENVOIS)
pr.lc.ntfy = lambda *a, **k: False
FILMS.append(rfilm(7, A + 7 * 3600)); ST_FILM[7] = (True, "x")
pr.passage(True, A + 8 * 3600)
verifier("envoi raté : le film reste à annoncer", not pr.charger()["films"]["7"].get("notifie"))


def casse(base, cle, chemin):
    if chemin == "/movie":
        raise OSError("Radarr arrêté")
    return []


pr.st.arr = casse
verifier("Radarr muet : le passage continue (épisodes), sans erreur", pr.passage(True, A + 9 * 3600) == 0 and pr.charger()["films_vus"] == [1, 2, 3, 4, 5, 6, 7])

# ---------------------------------------------------------------- 5. bazarr-arrivees
ba = charge("bazarr_arrivees", "bazarr-arrivees.py")
w = {"missing_subtitles": [{"code2": "en", "forced": False}, {"code2": "fr", "forced": False}, {"code2": "fr", "forced": True}, {"code2": "es", "forced": False}]}
verifier("langues cherchées : français puis anglais, jamais les forcés ni les autres", ba.manquantes(w) == ["fr", "en"]
         and ba.manquantes({"missing_subtitles": [{"code2": "fr", "forced": True}]}) == [])
verifier("nouveaux : seuls les identifiants inconnus", ba.nouveaux([1, 2, 3], [2, 9]) == ([1, 3], {1, 2, 3}))


def cand(cle, age, prio=False, lien=False):
    return {"cle": cle, "age_h": age, "prio": prio, "lien": lien, "titre": cle}


lot, remis = ba.choisir([cand("a", 3), cand("b", 1), cand("c", 5, prio=True), cand("d", 0.5), cand("e", 2)], 3, False, 40)
verifier("ordre : suivi ou demandé d'abord, puis l'arrivée la plus récente ; 3 par passage", [x["cle"] for x in lot] == ["c", "d", "b"] and len(remis) == 2)
lot, remis = ba.choisir([cand("a", 1, lien=True), cand("b", 2, lien=True), cand("c", 3)], 3, False, 40)
verifier("un seul lien AllDebrid par passage", [x["cle"] for x in lot] == ["a", "c"] and "un seul lien" in remis[0][1])
lot, remis = ba.choisir([cand("a", 1, lien=True), cand("c", 3)], 3, True, 40)
verifier("lecture sur la box : aucun lien AllDebrid, les fichiers locaux passent", [x["cle"] for x in lot] == ["c"])
verifier("plafond du jour", len(ba.choisir([cand("a", 1), cand("b", 2)], 3, False, 1)[0]) == 1 and ba.choisir([cand("a", 1)], 3, False, 0)[0] == [])
e = {"cherches": {"e1": {"t": 1000, "res": "cherche", "langues": ["fr", "en"], "titre": "A"}, "e2": {"t": 1000, "res": "cherche", "langues": ["fr", "en"], "titre": "B"},
                  "e3": {"t": 1000, "res": "cherche", "langues": ["fr"], "titre": "C"}, "m4": {"t": 1000, "res": "cherche", "langues": ["en"], "titre": "D"}}}
L = ba.relever(e, {"e2": ["fr"], "e3": ["fr"]}, 1000 + 600)
verifier("relevé : trouvé quand Bazarr ne dit plus le français manquant ; anglais seul trouvé : on attend encore le français",
         e["cherches"]["e1"]["res"] == "trouve" and e["cherches"]["e2"]["res"] == "cherche" and e["cherches"]["e3"]["res"] == "cherche"
         and e["cherches"]["m4"]["res"] == "trouve" and len(L) == 2, (e, L))
L = ba.relever(e, {"e2": ["fr"], "e3": ["fr"]}, 1000 + 31 * 60)
verifier("relevé : « rien » après 30 min, anglais trouvé noté", e["cherches"]["e2"]["res"] == "rien" and e["cherches"]["e2"]["trouvees"] == ["en"]
         and e["cherches"]["e3"]["res"] == "rien", e)

# passage complet sur un faux Bazarr : vidéos de la bibliothèque dans un dossier temporaire
BIB = TMP + "/bib"; os.makedirs(BIB + "/Serie"); os.makedirs(BIB + "/Film {tmdb-77}")
ba.st.HOTE_VERS_CONTENEUR = ((BIB, "/data/bib"),)
MAINT = time.time()


def video(rel, age_s):
    p = os.path.join(BIB, rel); open(p, "w").close(); os.utime(p, (MAINT - age_s, MAINT - age_s))
    return "/data/bib/" + rel


VW = {"e": [], "m": []}
DET = {"e": {}, "m": {}}
PATCHS, LECTURES = [], []


class FauxBazarr:
    h = {}

    def get(self, chemin, params=None):
        LECTURES.append(chemin)
        if chemin == "/api/episodes/wanted":
            return {"data": VW["e"]}
        if chemin == "/api/movies/wanted":
            return {"data": VW["m"]}
        if chemin == "/api/episodes":
            return {"data": [DET["e"][i] for i in params["episodeid[]"] if i in DET["e"]]}
        if chemin == "/api/movies":
            return {"data": [DET["m"][i] for i in params["radarrid[]"] if i in DET["m"]]}
        raise AssertionError(chemin)


def voulu_ep(i, serie, num, chemin, langues=("fr", "en")):
    VW["e"].append({"sonarrEpisodeId": i, "sonarrSeriesId": 9, "seriesTitle": serie, "episode_number": num,
                    "missing_subtitles": [{"code2": l, "forced": False} for l in langues]})
    DET["e"][i] = {"sonarrEpisodeId": i, "path": chemin}


def voulu_film(i, titre, chemin, langues=("fr",)):
    VW["m"].append({"radarrId": i, "title": titre, "missing_subtitles": [{"code2": l, "forced": False} for l in langues]})
    DET["m"][i] = {"radarrId": i, "path": chemin}


ba.st.Bazarr = FauxBazarr
ba.st.age_h = lambda h, m: (m - os.lstat(h).st_mtime) / 3600 if os.path.lexists(h) else None   # l'essai ne peut pas dater un ctime
ba.st.http = lambda url, entetes=None, methode="GET", donnees=None, delai=60: PATCHS.append((methode, url)) or (204, None)
ba.st.lecture_en_cours = lambda: (False, "aucune lecture")
ba.st.series_en_cours = lambda: {"serie suivie"}
ba.st.films_a_voir = lambda: {"77"}
ba.st.rangs = lambda: {}
ba.lc.journal = lambda m, f=None, afficher=True: None
voulu_ep(1, "Vieille", "1x1", video("Serie/vieux.mkv", 30 * 86400))
voulu_ep(2, "Autre", "1x2", video("Serie/recent.mkv", 1800))
ba.passage(True, MAINT, dormir=lambda s: None)
e = ba.charger()
verifier("première passe : tout est noté, RIEN n'est cherché (pas de rattrapage)", not PATCHS and e["connus"]["e"] == [1, 2] and e.get("initialise"))
voulu_ep(3, "Série suivie", "2x5", video("Serie/suivi.mkv", 3600))
voulu_ep(4, "Autre", "1x3", video("Serie/autre.mkv", 600))
voulu_ep(5, "Autre", "1x4", video("Serie/jeune.mkv", 30))
voulu_ep(6, "Autre", "1x5", video("Serie/ancien.mkv", 7 * 3600))
voulu_film(7, "Film demandé", video("Film {tmdb-77}/film.mkv", 7200))
voulu_film(8, "Film forcé seul", video("Film {tmdb-77}/f8.mkv", 7200), langues=())
LECTURES.clear()
ba.passage(False, MAINT, dormir=lambda s: None)
verifier("simulation : aucune demande, aucun état écrit", not PATCHS and ba.charger()["connus"]["e"] == [1, 2])
LECTURES.clear()
ba.passage(True, MAINT, dormir=lambda s: None)
e = ba.charger()
verifier("API Bazarr seulement : 2 listes + le détail des NOUVEAUX seulement", sorted(LECTURES) == ["/api/episodes", "/api/episodes/wanted", "/api/movies", "/api/movies/wanted"], LECTURES)
urls = [u for m, u in PATCHS]
verifier("toutes les demandes sont des PATCH de recherche Bazarr", all(m == "PATCH" for m, _ in PATCHS) and all("/subtitles?" in u for u in urls))
verifier("3 éléments par passage : l'épisode suivi et le film demandé d'abord, puis l'arrivée la plus récente",
         set(e["cherches"]) == {"e3", "m7", "e4"}, sorted(e["cherches"]))
verifier("français puis anglais pour l'épisode ; français seul pour le film", sum("episodeid=3" in u for u in urls) == 2 and "language=fr" in [u for u in urls if "episodeid=3" in u][0]
         and sum("radarrid=7" in u for u in urls) == 1 and all("forced=False" in u and "hi=False" in u for u in urls), urls)
verifier("trop jeune (30 s) : pas noté, revu au passage suivant ; plus de 6 h : noté ancien, jamais cherché", 5 not in e["connus"]["e"] and 6 in e["connus"]["e"]
         and "e6" not in e["cherches"])
verifier("film sans langue complète manquante : ignoré", not any("radarrid=8" in u for u in urls))
n0 = len(PATCHS); LECTURES.clear()
os.utime(os.path.join(BIB, "Serie/jeune.mkv"), (MAINT - 400, MAINT - 400))
ba.passage(True, MAINT, dormir=lambda s: None)
e = ba.charger()
verifier("passage suivant : seul le jeune (maintenant 6 min) est cherché, les autres ne sont ni relus ni recherchés",
         set(e["cherches"]) == {"e3", "m7", "e4", "e5"} and len(PATCHS) == n0 + 2 and e["jour"]["n"] == 4, (sorted(e["cherches"]), len(PATCHS) - n0))
VW["e"] = [x for x in VW["e"] if x["sonarrEpisodeId"] != 3]           # Bazarr a trouvé : plus voulu
ba.passage(True, MAINT + 300, dormir=lambda s: None)
e = ba.charger()
verifier("résultat relevé au passage suivant : trouvé", e["cherches"]["e3"]["res"] == "trouve" and e["cherches"]["e4"]["res"] == "cherche")
ba.st.http = lambda *a, **k: (_ for _ in ()).throw(OSError("Bazarr arrêté"))
voulu_ep(9, "Autre", "1x9", video("Serie/n9.mkv", 600))
verifier("Bazarr refuse la demande : noté en échec, pas d'exception", ba.passage(True, MAINT + 400, dormir=lambda s: None) == 0 and ba.charger()["cherches"]["e9"]["res"] == "echec")
os.symlink("/mnt/debrid/alldebrid/x.mkv", BIB + "/Serie/lien.mkv")
verifier("lien AllDebrid reconnu par le lien seul (jamais le montage)", ba.lien_debrid("/data/bib/Serie/lien.mkv") and not ba.lien_debrid("/data/bib/Serie/autre.mkv"))

# ---------------------------------------------------------------- 6. st-couverture
cv = charge("st_couverture", "st-couverture.py")
verifier("catégories : français, animé, dessin animé, VO", [cv.categorie("french", False, []), cv.categorie("japanese", False, []), cv.categorie("english", True, []),
         cv.categorie("english", False, ["Animation"]), cv.categorie("korean", False, ["Drama"])] == ["francais", "anime", "anime", "dessin-anime", "vo"])
verifier("audio : la langue entendue l'emporte sur l'étiquette", cv.audio("eng", {"fre"}) == "vf-seule" and cv.audio("fre/eng", None) == "multi"
         and cv.audio("und", None) == "inconnu" and cv.audio("eng", None) == "vo" and cv.audio("fra", None) == "vf-seule")
S = lambda code, **x: dict({"code2": code, "forced": False}, **x)
verifier("français texte externe : conforme", cv.juger("vo", "vo", [S("fr", path="/a.fr.srt", file_size=30000)])[0] == "conforme")
n, e_ = cv.juger("vo", "vo", [S("fr", path="/a.fr.srt", file_size=35), S("en", path="/a.en.srt", file_size=40000)])
verifier(".fr.srt vidé exprès (français gravé dans l'image) : conforme, jamais « manque » ni « anglais seulement »", n == "conforme" and "gravé" in e_, (n, e_))
verifier("français en image seulement : conforme (box), OCR pour le téléphone", "image" in cv.juger("vo", "vo", [S("fr", embedded_track_id=3)], {3: "pgs"})[1])
verifier("français forcé seul : ne compte pas", cv.juger("vo", "vo", [dict(S("fr", path="/a.fr.forced.srt", file_size=900), forced=True)])[0] == "manque")
verifier("anglais seulement : repli ; image distinguée du texte", cv.juger("vo", "vo", [S("en", embedded_track_id=2)], {2: "subrip"}) == ("repli", "sous-titres anglais seulement (texte)")
         and cv.juger("vo", "vo", [S("en", embedded_track_id=2)], {2: "pgs"})[1].endswith("(image)"))
verifier("VF seule : repli (prise de vues réelles), écart dit pour un animé ou un dessin animé", cv.juger("vo", "vf-seule", [])[1].startswith("VF seule (pas de VO")
         and "japonais" in cv.juger("anime", "vf-seule", [])[1] and "MULTi" in cv.juger("dessin-anime", "vf-seule", [])[1])
verifier("VO sans rien : manque", cv.juger("vo", "vo", []) == ("manque", "aucun sous-titre français ni anglais"))
verifier("durée Radarr / Sonarr", cv.duree_s("1:52:03") == 6723 and cv.duree_s("23:50") == 1430 and cv.duree_s("") == 0 and cv.duree_s(None) == 0)
verifier("dernière réplique", cv.fin_srt(b"9\n00:41:02,000 --> 00:41:05,500\nFin\n") == 2465 and cv.fin_srt(b"") is None)
verifier("tronqué, dépasse, bon, inconnu", "tronqué" in cv.defaut_srt(1200, 6000) and "dépasse" in cv.defaut_srt(6100, 6000)
         and cv.defaut_srt(5990, 6000) is None and cv.defaut_srt(6020, 6000) is None and cv.defaut_srt(None, 6000) is None and cv.defaut_srt(100, 0) is None)
os.makedirs(BIB + "/c"); cv.st.HOTE_VERS_CONTENEUR = ((BIB, "/data/bib"),)
open(BIB + "/c/v.fr.srt", "w").write("1\n00:10:00,000 --> 00:10:02,000\nx\n"); open(BIB + "/c/vide.fr.srt", "w").write("1\n00:00:00,010 --> 00:00:00,020\n\u00a0\n")
subs = [S("fr", path="/data/bib/c/v.fr.srt", file_size=3000), S("fr", path="/data/bib/c/vide.fr.srt", file_size=35), S("en", path="/data/bib/c/v.fr.srt", file_size=3000)]
d = cv.controle_srt(subs, 3000)
verifier("contrôle des .fr.srt : le tronqué est signalé, le vidé exprès jamais, l'anglais non plus", len(d) == 1 and d[0][0] == "v.fr.srt" and "tronqué" in d[0][1], d)
ctx = {"file": {"e1": 0, "e2": 2}, "ecartes": {"e3": "animé sans piste japonaise"}, "tentatives": {"e4": {"essais": 2, "resultat": "introuvable"}},
       "voulu": {"e1": True, "e2": True, "e3": True, "e4": True}, "bazarr": {"e3": {"essais": 2, "date": "2026-12-27 10:00:00"}}}
EN = "sous-titres anglais seulement (texte)"
verifier("raison : dans la file de nuit, avec son palier", "file de traduction de nuit (série en cours)" in cv.raison("repli", EN, "e1", ctx))
verifier("raison : candidat mais rien à traduire (aucun anglais en texte)", "rien à traduire" in cv.raison("manque", "aucun sous-titre français ni anglais", "e2", ctx))
r = cv.raison("repli", EN, "e3", ctx)
verifier("raison : écarté de la nuit et pourquoi, recherches Bazarr comptées", "animé sans piste japonaise" in r and "cherché 2 fois par Bazarr" in r, r)
verifier("raison : traduction tentée sans succès", "traduction tentée 2 fois (introuvable)" in cv.raison("repli", EN, "e4", ctx))
verifier("raison : Bazarr ne cherche pas", "ne cherche pas le français" in cv.raison("manque", "aucun sous-titre français ni anglais", "e9", ctx))
verifier("raison : rien pour un conforme ni pour une VF seule", cv.raison("conforme", "x", "e1", ctx) == "" and cv.raison("repli", "VF seule (pas de VO dans le fichier)", "e1", ctx) == "")
rap = {"date": "2026-12-28 07:40:00", "francais_hors_rapport": {"film": 2, "episode": 5}, "calage": {"decales_laisses": ["z.fr.srt"], "indecis": 1, "en_attente": 2},
       "lignes": [{"genre": "film", "groupe": "F (2020)", "titre": "F (2020)", "cle": "m1", "niveau": "manque", "etat": "aucun sous-titre français ni anglais",
                   "raison": "cherché 2 fois par Bazarr sans résultat (dernier : 2026-12-27)", "defauts": []},
                  {"genre": "episode", "groupe": "S", "titre": "S 1x01", "cle": "e1", "niveau": "conforme", "etat": "sous-titres français (texte)", "raison": "",
                   "defauts": [("s.fr.srt", "tronqué (dernière réplique à 10 min sur 50)")]},
                  {"genre": "episode", "groupe": "S", "titre": "S 1x02", "cle": "e2", "niveau": "repli", "etat": EN, "raison": "dans la file de traduction de nuit (reste)", "defauts": []}]}
comptes, raisons, groupes = cv.resumer(rap)
verifier("résumé : comptes par genre et par série", comptes["film"]["manque"] == 1 and comptes["episode"] == {"conforme": 1, "repli": 1, "manque": 0}
         and groupes[("episode", "S")] == {"conforme": 1, "repli": 1, "manque": 0})
md = cv.markdown(rap)
verifier("rapport : tableau, raisons regroupées, série, film en manque, .srt tronqué, calage", all(x in md for x in (
    "| films | 0 | 0 | 1 |", "cherché N fois par Bazarr", "| S | 1 | 1 | 0 |", "- F (2020) : manque", "s.fr.srt", "Décalés laissés (calage pas assez net) : 1")), md)

print("\nRésultat : %d vérifications, %d en échec" % (N[0], len(KO)))
sys.exit(1 if KO else 0)
