#!/usr/bin/env python3
"""st-films-20261228-test.py : file de traduction de nuit par paliers (séries en cours, films « à voir » ou récents, reste), 2 films au plus
par nuit, aucun film après 06:00, rien de nouveau après 06:30, priorité reconnue par la clé TMDB (L'Attaque des Titans), classement de la
couverture des films, contrôle de qualité et bilan appliqués aux films.
HORS LIGNE : faux Bazarr, Sonarr, Radarr et ntfy en mémoire, dossiers temporaires ; aucun service, aucune traduction.
Lancer : python3 -I scripts/tests/st-films-20261228-test.py"""
import datetime, importlib.util, json, os, sys, tempfile, time

# environnement propre au départ (la suite peut tourner avec la politique isolée, NTFY_ESSAI…)
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
TMP = tempfile.mkdtemp(prefix="st-films-20261228-")
os.environ.update(ST_TRADUIRE_ETAT=TMP + "/etat", ST_TRADUIRE_PRIO_SERIES=TMP + "/prio.json", ST_TRADUIRE_MA_LISTE=TMP + "/ma-liste.json",
                  ST_TRADUIRE_OCR=TMP + "/ocr", ST_TRADUIRE_RELAIS="http://127.0.0.1:9")
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st_films", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp)
sp.loader.exec_module(st)
st.PRIORITE = TMP + "/priorite.json"
KO, N = [], [0]


def verif(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        KO.append(nom)


def ecrire(chemin, d):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)


# ---------------------------------------------------------------- données : la situation du 28/12 en petit
ecrire(st.PRIORITE, {"titres": [{"cle": "serie-90001", "titre": "Série exemple", "pourquoi_bientot": "série en cours (camille)"},
                                {"cle": "serie-1429", "titre": "L'Attaque des Titans", "pourquoi_bientot": "série en cours (parent)"},
                                {"cle": "serie-31910", "titre": "Naruto Shippuden", "pourquoi_bientot": "dans Ma liste (parent)"},
                                {"cle": "film-57158", "titre": "Le Hobbit : La Désolation de Smaug", "pourquoi_bientot": "goûts"}]})
ecrire(TMP + "/prio.json", {"ancres": {"267440": [4, 7, "L'Attaque des Titans"], "354539": [1, 1, "The Passage"]}})
ecrire(TMP + "/ma-liste.json", {"parent": [{"type": "movie", "tmdb": 500}, {"type": "tv", "tmdb": 31910}], "enfants": [{"type": "movie", "tmdb": 501}]})

# ---------------------------------------------------------------- priorité : clé TMDB et titres normalisés
r = st.rangs()
verif("priorite.json : la clé serie-1429 donne le rang de L'Attaque des Titans", st.rang_de(r, "tv:1429", 267440, "Attack on Titan") == 1)
verif("avant le correctif, le titre anglais seul ne trouvait rien (rang 10^6)", st.rang_de(r, "Attack on Titan") == 10**6)
verif("titre normalisé (accents, apostrophe, casse)", st.rang_de(r, "l’attaque des TITANS") == 1 or st.rang_de(r, "L'attaque des titans") == 1)
verif("film reconnu par sa clé film-<tmdb>", st.rang_de(r, "movie:57158") == 3)
EC = st.series_en_cours()
AOT = {"id": 23, "title": "Attack on Titan", "tvdbId": 267440, "tmdbId": 1429, "seriesType": "anime", "originalLanguage": {"name": "Japanese"},
       "genres": ["Animation", "Anime"], "path": "/data/trident/series/L'Attaque des Titans"}
NAR = {"id": 7, "title": "Naruto Shippuden", "tvdbId": 79824, "tmdbId": 31910, "seriesType": "anime", "originalLanguage": {"name": "Japanese"},
       "genres": ["Animation"], "path": "/data/trident/series/Naruto Shippuden"}
GREY = {"id": 9, "title": "Série exemple", "tvdbId": 1, "tmdbId": 90001, "originalLanguage": {"name": "English"}, "genres": ["Drama"], "path": "/x/Grey"}
verif("séries en cours : AoT par son tvdb (ancre de la box)", st.en_cours(EC, AOT))
verif("séries en cours : Série exemple par priorite.json (tmdb)", st.en_cours(EC, GREY))
verif("Naruto Shippuden (dans Ma liste, pas regardée) : pas en cours", not st.en_cours(EC, NAR))
verif("série en cours reconnue par le nom de son dossier", st.en_cours({st.norm("L'Attaque des Titans")}, dict(AOT, tvdbId=0, tmdbId=0)))
verif("Ma liste : films de tous les profils, pas les séries", st.films_a_voir() == {"500", "501"})

# ---------------------------------------------------------------- candidats de bout en bout (faux Bazarr / Sonarr / Radarr)
SUB_EN = [{"code2": "en", "forced": False, "path": None, "embedded_track_id": 2, "id": 1}]
MISS = [{"code2": "fr", "forced": False}]
EPISODES = {1770: (AOT, "4x29"), 1771: (AOT, "4x30"), 801: (NAR, "3x2"), 802: (NAR, "3x3"), 803: (NAR, "3x4")}
FILMS = {  # radarrId : (tmdb, titre, âge en heures)
    61: (500, "Film Ma liste", 300), 62: (57158, "Le Hobbit", 300), 63: (600, "Film récent", 100), 64: (700, "Vieux film A", 800),
    65: (701, "Vieux film B", 900), 66: (702, "Vieux film C", 1000)}   # plus de FILM_RECENT_J (30 j)
AGES = {}


class FauxBazarr:
    def get(self, chemin, params=None):
        if chemin == "/api/episodes/wanted":
            return {"data": [{"sonarrEpisodeId": i, "sonarrSeriesId": s["id"], "seriesTitle": s["title"], "episode_number": n,
                              "seriesType": s["seriesType"], "missing_subtitles": MISS} for i, (s, n) in EPISODES.items()]}
        if chemin == "/api/episodes":
            return {"data": [{"sonarrEpisodeId": i, "path": "/data/x/e%d.mkv" % i, "audio_language": [{"code2": "ja", "code3": "jpn"}],
                              "subtitles": SUB_EN} for i in params["episodeid[]"]]}
        if chemin == "/api/movies/wanted":
            return {"data": [{"radarrId": i, "title": t, "missing_subtitles": MISS} for i, (_, t, _) in FILMS.items()]}
        if chemin == "/api/movies":
            return {"data": [{"radarrId": i, "path": "/data/f/m%d.mkv" % i, "audio_language": [{"code2": "en", "code3": "eng"}],
                              "subtitles": SUB_EN} for i in params["radarrid[]"]]}
        raise AssertionError(chemin)


def faux_arr(base, cle, chemin):
    if chemin == "/series":
        return [AOT, NAR, GREY]
    return [{"id": i, "tmdbId": tm, "title": t, "originalLanguage": {"name": "English"}, "genres": ["Drama"], "hasFile": True}
            for i, (tm, t, _) in FILMS.items()]


for i in EPISODES:
    AGES["/data/x/e%d.mkv" % i] = 130 if i > 1000 else 350
for i, (_, _, a) in FILMS.items():
    AGES["/data/f/m%d.mkv" % i] = a
st.arr = faux_arr
st.vers_hote = lambda c: c
st.age_h = lambda c, m: AGES.get(c)
st.LE.charger = lambda: {}
st.deja_vf = lambda e, c: False
st.codecs_integres = lambda c: {2: "subrip"}
st.station_libre = lambda: (True, "")
st.lecture_en_cours = lambda: (False, "aucune lecture")
T0 = time.time()
liste, _ = st.candidats(FauxBazarr(), {"tentatives": {}, "faits": []}, T0)
titres = [c["titre"] for c in liste]
verif("AoT S04E29 et S04E30 en tête (série en cours), dans l'ordre", titres[:2] == ["Attack on Titan 4x29", "Attack on Titan 4x30"]
      and all(c["palier"] == 0 for c in liste[:2]))
verif("puis les films : Hobbit (priorite.json), Ma liste, récent", titres[2:5] == ["Le Hobbit (film)", "Film Ma liste (film)", "Film récent (film)"]
      and all(c["palier"] == 1 for c in liste[2:5]))
verif("puis le reste : Naruto (rang priorite.json) avant les vieux films", titres[5:8] == ["Naruto Shippuden 3x2", "Naruto Shippuden 3x3",
                                                                                          "Naruto Shippuden 3x4"] and liste[8]["palier"] == 2)
choisis = st.avec_source(liste, 20)
verif("simulation : 2 films au plus parmi 20 places", sum(c["type"] == "movie" for c in choisis) == 2 and len(choisis) == 7)
verif("simulation : les deux films pris sont les premiers du palier 1", [c["titre"] for c in choisis if c["type"] == "movie"] ==
      ["Le Hobbit (film)", "Film Ma liste (film)"])
ec = []
st.avec_source(liste, 20, True, ec)
verif("simulation --tous : le refus des films suivants est dit", any("film(s) cette nuit" in r for _, r in ec))
verif("plafond N respecté (6) : AoT, 2 films, 2 Naruto", [c["titre"] for c in st.avec_source(liste, 6)] ==
      ["Attack on Titan 4x29", "Attack on Titan 4x30", "Le Hobbit (film)", "Film Ma liste (film)", "Naruto Shippuden 3x2", "Naruto Shippuden 3x3"])
deja = {"tentatives": {"e1770": {"essais": 1, "dernier": int(T0) - 3600, "resultat": "traduit"}}, "faits": []}
verif("élément tenté il y a moins de 7 jours : écarté comme avant", "Attack on Titan 4x29" not in
      [c["titre"] for c in st.candidats(FauxBazarr(), deja, T0)[0]])

# ---------------------------------------------------------------- fenêtre : 06:00 pour les films, 06:30 pour tout
# st-suite-20261228 : ces bornes sont celles de la FIN de nuit ; l'heure limite de prise (02:30 par défaut, st-traduire-budget-test.py)
# est repoussée ici à 06:30 (« --jusqua 06:30 » : comportement d'avant) pour les essayer seules
st.LIMITE[0] = st.lire_limite("06:30")
J = datetime.datetime(2026, 12, 29)
H = lambda h, m: (J + datetime.timedelta(hours=h, minutes=m)).timestamp()
FILM, EP = {"type": "movie"}, {"type": "episode"}
verif("05:59 : un film est permis", st.film_refuse(FILM, 0, H(5, 59)) is None)
verif("06:00 : plus de film", st.film_refuse(FILM, 0, H(6, 0)) is not None)
verif("06:10 : un épisode est encore permis", st.film_refuse(EP, 5, H(6, 10)) is None and st.avant_fin(H(6, 10)))
verif("06:29 : encore un épisode ; 06:30 : rien de nouveau", st.avant_fin(H(6, 29)) and not st.avant_fin(H(6, 30)))
verif("troisième film refusé quelle que soit l'heure", st.film_refuse(FILM, 2, H(2, 0)) is not None)
verif("--hors-nuit (essai à la main) : l'heure ne compte pas, le plafond de films si", st.film_refuse(FILM, 0, H(12, 0), True) is None
      and st.film_refuse(FILM, 2, H(12, 0), True) is not None)


# ---------------------------------------------------------------- passage de nuit (traduire remplacé : rien n'est demandé à Bazarr)
def nuit(heure, resultats=None, n=20):
    pris = []
    st.Bazarr = FauxBazarr
    st.charger = lambda: {"tentatives": {}, "faits": []}
    st.sauver = lambda e: None
    st.traduire = lambda bz, c, etat: pris.append(c["titre"]) or (resultats or {}).get(c["titre"], "ok")
    av = st._avant_fin
    st.avant_fin = lambda m=None, marge=None: av(heure, marge)
    lp = st._limite_passee
    st.limite_passee = lambda m=None, marge=0: lp(heure, marge)
    st.de_nuit = lambda m=None: True
    st.BILAN_TIMER = TMP + "/bilan.timer"
    open(st.BILAN_TIMER, "w").close()
    st.passage(n, False)
    return pris


st._avant_fin = st.avant_fin
st._limite_passee = st.limite_passee
p = nuit(H(1, 30))
verif("nuit à 01:30 : AoT d'abord, 2 films, puis le reste ; aucun troisième film",
      p == ["Attack on Titan 4x29", "Attack on Titan 4x30", "Le Hobbit (film)", "Film Ma liste (film)", "Naruto Shippuden 3x2",
            "Naruto Shippuden 3x3", "Naruto Shippuden 3x4"])
p = nuit(H(1, 30), {"Le Hobbit (film)": "echec"})
verif("un film en échec compte dans les 2 films (temps passé)", sum("(film)" in t for t in p) == 2 and "Film récent (film)" not in p)
p = nuit(H(1, 30), {"Le Hobbit (film)": "existe"})
verif("un film déjà traduit (fichier présent) ne compte pas", [t for t in p if "(film)" in t] == ["Le Hobbit (film)", "Film Ma liste (film)", "Film récent (film)"])
p = nuit(H(6, 5))
verif("nuit à 06:05 : les épisodes oui, aucun film", p and not any("(film)" in t for t in p))
verif("nuit à 06:30 : rien de nouveau", nuit(H(6, 30)) == [])
verif("plafond de nuit 6 gardé", len(nuit(H(1, 30), n=6)) == 6)
st.avant_fin = st._avant_fin
st.limite_passee = st._limite_passee

# ---------------------------------------------------------------- couverture des films : classement
E = lambda lg, tid=None, path=None, forced=False: {"code2": lg, "forced": forced, "path": path, "embedded_track_id": tid}
verif("FR externe : texte", st.classer_film([E("fr", path="/x.fr.srt")], {}) == "fr-texte")
verif("FR intégré PGS seulement : image", st.classer_film([E("fr", 3), E("en", 4)], {3: "pgs", 4: "subrip"}) == "fr-image")
verif("FR PGS + FR SRT : texte", st.classer_film([E("fr", 3), E("fr", 5)], {3: "hdmv_pgs_subtitle", 5: "subrip"}) == "fr-texte")
verif("FR forcé seulement + EN texte : EN seul", st.classer_film([E("fr", 3, forced=True), E("en", 4)], {3: "subrip", 4: "subrip"}) == "en-seul")
verif("EN en image seulement", st.classer_film([E("en", 4)], {4: "vobsub"}) == "en-image")
verif("rien", st.classer_film([], {}) == "rien" and st.classer_film(None, None) == "rien")

# ---------------------------------------------------------------- contrôle de qualité et bilan : un film
sp2 = importlib.util.spec_from_file_location("st_films_b", os.path.join(ICI, "st-traduire-nuit.py"))
sb = importlib.util.module_from_spec(sp2)
sp2.loader.exec_module(sb)
SRC = "1\n00:00:01,000 --> 00:00:03,000\nI don't know what you want from me.\n\n2\n00:00:04,000 --> 00:00:06,000\nWe should go now.\n"
BON = "1\n00:00:00,000 --> 00:00:01,000\n# Subtitles translated with Lingarr #\n\n2\n00:00:01,000 --> 00:00:03,000\nJe ne sais pas ce que tu veux.\n\n" \
      "3\n00:00:04,000 --> 00:00:06,000\nOn devrait y aller.\n"
# st-rapide-20261229 : une traduction n'est notée dans l'état que si elle porte la réplique de marque ; sans elle, le bilan demande
# à Bazarr d'où vient le fichier (essai : st-traduire-rapide-test.py, cas D)
RATE = "1\n00:00:00,000 --> 00:00:01,000\n# Subtitles translated with Lingarr #\n\n2\n00:00:01,000 --> 00:00:03,000\nVoici la traduction : je ne sais pas.\n"
os.makedirs(TMP + "/films", exist_ok=True)
etat = {"tentatives": {}, "faits": []}
for rid, nom, txt in ((61, "Bon film", BON), (62, "Film raté", RATE)):
    open("%s/films/%s.en.srt" % (TMP, nom), "w").write(SRC)
    open("%s/films/%s.fr.srt" % (TMP, nom), "w").write(txt)
    etat["faits"].append({"cle": "m%d" % rid, "titre": nom + " (film)", "fichier": "%s/films/%s.fr.srt" % (TMP, nom), "quand": int(time.time()) - 3600,
                          "type": "movie", "id": rid, "duree_s": 1500, "video": "/c/films/%s.mkv" % nom, "source": "externe",
                          "source_hote": "%s/films/%s.en.srt" % (TMP, nom)})
    etat["tentatives"]["m%d" % rid] = {"essais": 1, "dernier": int(time.time()) - 3600, "resultat": "traduit"}
sb.sauver(etat)
SUPPR, ENVOIS = [], []


class BazarrBilan:
    def delete(self, chemin, champs):
        SUPPR.append((chemin, champs))
        os.remove(champs["path"].replace("/c", TMP))
        return 204


sb.Bazarr = BazarrBilan
sb.HOTE_VERS_CONTENEUR = ((TMP, "/c"),)
sb.lc.ntfy = lambda t, m, **k: ENVOIS.append((t, m)) or True
sb.bilan(True)
e2 = sb.charger()
verif("bilan : film raté supprimé par Bazarr côté films (radarrid)", len(SUPPR) == 1 and SUPPR[0][0] == "/api/movies/subtitles"
      and SUPPR[0][1]["radarrid"] == "62" and SUPPR[0][1]["language"] == "fr")
verif("bilan : film raté remis en file pour la nuit suivante", e2["tentatives"]["m62"].get("relancer") is True)
verif("bilan : bon film gardé, contrôlé ok", os.path.exists(TMP + "/films/Bon film.fr.srt") and
      [f for f in e2["faits"] if f["cle"] == "m61"][0]["controle"] == "ok")
verif("bilan : UNE notification, films nommés", len(ENVOIS) == 1 and "Bon film (film)" in ENVOIS[0][1] and "Film raté (film)" in ENVOIS[0][1])
verif("bilan : le film raté compte pour le rythme (retour à 6)", sb.rythme(e2, time.time())[0] == sb.N_DEFAUT)

print("\nRésultat : %d vérifications, %d en échec" % (N[0], len(KO)))
sys.exit(1 if KO else 0)
