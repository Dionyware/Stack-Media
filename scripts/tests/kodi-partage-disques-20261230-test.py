#!/usr/bin/env python3
"""Essais HORS LIGNE de kodi-partage-disques-20261230 : kodi-biblio-file.py et kodi-nettoyage-cible.py connaissent les disques de la
vitrine (smb://<station>/disques/<films|series>/<alias>/), lus à UN seul endroit : lib_commun.correspondances_vitrine (dossiers de la
vitrine, volumes de compose.yaml, partages de config/samba/config.yml).

Tout se passe dans un dossier temporaire : fausse pile (MEDIA_STACK_RACINE : compose.yaml et config Samba factices), fausse vitrine
(MEDIA_VITRINE), fausse table des montages (MEDIA_MOUNTINFO), faux Kodi en mémoire, titres inventés. Aucun réseau, rien d'écrit ailleurs.

1. Sans vitrine (cas d'aujourd'hui) : aucune correspondance, tables et périmètres d'avant à l'identique, une fiche smb://…/disques/ reste
   hors périmètre (ni analysée, ni retirée) ; vitrine posée mais ni volume ni partage Samba : rien non plus (rien n'est inventé).
2. Avec vitrine, volumes et partage : correspondances hôte, conteneur (radarr, sonarr) et Kodi, films et séries ; un film importé par
   Radarr sous la vitrine est analysé (dossier du film, pas la racine du disque).
3. Bout en bout : film de la vitrine sur un disque DÉBRANCHÉ = fiche gardée (kodi-biblio-file et kodi-nettoyage-cible) ; même disque
   PRÉSENT, fichier effacé = fiche retirée ; témoin : sans montage attendu, la fiche du disque débranché aurait été retirée.
usage : python3 -I kodi-partage-disques-20261230-test.py"""
import io, json, os, shutil, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="kodi-partage-disques-essai-")
P = T + "/pile"
V = T + "/vitrine"
MI = T + "/mountinfo"
for d in ("/pile/secrets", "/pile/sauvegardes", "/pile/config/samba", "/pile/config/demandes/data"):
    os.makedirs(T + d)
os.environ.update(MEDIA_STACK_RACINE=P, KODI_VERROU_CHEMIN=T + "/KODI-VERROU", MEDIA_VITRINE=V, MEDIA_MOUNTINFO=MI,
                  MEDIA_DISQUES=P + "/config/disques.json")
os.environ.pop("KIT_STATION_IP", None)
os.environ.pop("MEDIA_SAMBA_CONFIG", None)
sys.path.insert(0, PILE + "/scripts")
import lib_commun as lc

OK = KO = 0
ST = "10.0.0.10"


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:600] if detail and not cond else ""), flush=True)


def montes(*points):
    with open(MI, "w", encoding="utf-8") as h:
        h.write("22 1 259:2 / / rw,relatime shared:1 - ext4 /dev/racine rw\n")
        for i, p in enumerate(points):
            h.write("%d 22 8:%d / %s rw,relatime shared:%d - ext4 /dev/essai%d rw\n" % (100 + i, i, p.replace(" ", "\\040"), 10 + i, i))


def charger(rel):
    m = types.ModuleType("m_" + os.path.basename(rel).replace("-", "_").replace(".py", "")); m.__file__ = PILE + "/" + rel
    src = open(m.__file__, encoding="utf-8").read().replace("/srv/media-stack", P)
    exec(compile(src.replace('if __name__ == "__main__":', "if False:"), m.__file__, "exec"), m.__dict__)
    return m


def compose(vitrine):
    """compose.yaml factice : volumes de la bibliothèque ; ceux de la vitrine (patch compose-vitrine) seulement si `vitrine`."""
    v = lambda cible, ro="": ("      - type: bind\n        source: %s\n        target: %s\n%s" % (V, cible, "        read_only: true\n" if ro else "")) if vitrine else ""
    open(P + "/compose.yaml", "w", encoding="utf-8").write(
        "services:\n"
        "  radarr:\n    image: essai\n    volumes:\n      - %s/biblio:/data/library\n%s"
        "  sonarr:\n    image: essai\n    volumes:\n      - %s/biblio:/data/library\n%s"
        "  samba:\n    image: essai\n    volumes:\n      - type: bind\n        source: %s/biblio\n        target: /srv-media\n%s"
        % (T, v("/data/disques"), T, v("/data/disques"), T, v("/srv-disques", "ro")))


def samba(disques):
    open(P + "/config/samba/config.yml", "w", encoding="utf-8").write(
        "share:\n  - name: media\n    path: /srv-media\n" + ("  - name: disques\n    path: /srv-disques\n    readonly: yes\n" if disques else ""))


def recharger_tables():
    KB._VITRINE = None
    KN._VITRINE = None


FILM_A = "Le Phare Oublie (2031) {tmdb-910001}"
FILM_B = "Les Falaises de Brume (2032) {tmdb-910002}"
SERIE = "La Baie Lente"
K_FILMS = "smb://%s/disques/films/Disque-Alpha/" % ST
K_SERIES = "smb://%s/disques/series/Disque-Alpha/" % ST
K_A = K_FILMS + "%s/%s.mkv" % (FILM_A, FILM_A)
K_B = K_FILMS + "%s/%s.mkv" % (FILM_B, FILM_B)
K_EP = K_SERIES + "%s/Saison 01/%s - S01E01.mkv" % (SERIE, SERIE)

compose(True); samba(True)
KB = charger("scripts/kodi-biblio-file.py")
KN = charger("scripts/kodi-nettoyage-cible.py")
KN.journaliser = lambda *a: None
JOURNAL_KN = []
KN.log = JOURNAL_KN.append
KB.log = lambda m: None
KB.attendre_scan = lambda *a, **k: True
KB.franciser = KB.relier_bande_annonce = lambda *a, **k: None
KB.relire_parent = lambda d: True
ARR_AVANT, LOCAL_AVANT, PERI_AVANT = list(KB.ARR_KODI), list(KB.KODI_LOCAL), list(KN.PERIMETRES)


class FauxKodi:
    """Faux Kodi en mémoire : les fiches données (films, épisodes, séries) ; les retraits et analyses demandés sont gardés."""
    def __init__(self, films=(), episodes=(), series=()):
        self.films, self.episodes, self.series, self.retraits, self.scans = list(films), list(episodes), list(series), [], []

    def __call__(self, methode, params=None, timeout=60):
        filtre = ((params or {}).get("filter") or {}).get("value")
        garder = lambda f: filtre is None or f.startswith(filtre)
        if methode == "VideoLibrary.GetMovies":
            return {"movies": [{"movieid": i, "label": t, "title": t, "file": f} for i, t, f in self.films if garder(f)]}
        if methode == "VideoLibrary.GetEpisodes":
            return {"episodes": [{"episodeid": i, "label": t, "title": t, "file": f, "season": 1, "episode": 1, "tvshowid": 9}
                                 for i, t, f in self.episodes if garder(f)]}
        if methode == "VideoLibrary.GetTVShows":
            return {"tvshows": [{"tvshowid": i, "label": t, "file": f, "episode": 0} for i, t, f in self.series]}
        if methode.startswith("VideoLibrary.Remove"):
            self.retraits.append((methode.split(".")[1], list(params.values())[0]))
        if methode == "VideoLibrary.Scan":
            self.scans.append(params["directory"])
        return [] if methode == "Player.GetActivePlayers" else {}


def ligne_radarr(film):
    return {"_source": "biblio-file.jsonl", "t": 1, "genre": "movie", "ev": "Download", "dossier": "/data/disques/films/Disque-Alpha/" + film,
            "nouveaux": ["/data/disques/films/Disque-Alpha/%s/%s.mkv" % (film, film)], "anciens": []}


def passe_biblio(fiches, dossier, appliquer=True):
    KB.rpc = k = FauxKodi(films=fiches)
    KB.traiter(dossier, {"genre": "movie", "anciens": set(), "nouveaux": set(), "lignes": []}, appliquer, io.StringIO())
    return k


def passe_nettoyage(**fiches):
    del JOURNAL_KN[:]
    KN.rpc = k = FauxKodi(**fiches)
    code = KN.nettoyer(True, None)
    return k, code


# ------------------------------------------------------------------------------------------------ 1. sans vitrine
verif("sans vitrine : aucun point, aucune correspondance", lc.points_vitrine() == [] and lc.correspondances_vitrine() == [])
verif("sans vitrine : montages attendus = montages connus seuls (comme avant)",
      [a["montage"] for a in lc.montages_attendus(registre={})] == sorted(lc.MONTAGES_CONNUS, key=lambda x: (-len(x), x)))
verif("sans vitrine : tables de kodi-biblio-file identiques à celles d'avant",
      KB.arr_kodi() == ARR_AVANT and KB.kodi_local() == LOCAL_AVANT, (KB.arr_kodi(), KB.kodi_local()))
verif("sans vitrine : périmètres de kodi-nettoyage-cible identiques à ceux d'avant", KN.perimetres() == PERI_AVANT, KN.perimetres())
ESSAIS_ARR = ["/data/library/movies/%s/%s.mkv" % (FILM_A, FILM_A), "/data/library/tv/%s/Saison 01/x.mkv" % SERIE,
              "/data/trident/films/%s/x.mkv" % FILM_B, "/data/trident/series/%s/x.mkv" % SERIE,
              "/data/disques/films/Disque-Alpha/%s/x.mkv" % FILM_A, "/ailleurs/x.mkv", ""]
ESSAIS_KODI = ["smb://%s/media/movies/%s/x.mkv" % (ST, FILM_A), "smb://%s/trident/films/%s/x.mkv" % (ST, FILM_B),
               "smb://%s/trident/series/%s/x.mkv" % (ST, SERIE), K_A, K_EP, "/var/media/BOX-01/x.mkv", "plugin://essai/"]


def temoin_arr(p):                                       # code d'avant : ARR_KODI seul
    return next((k + p[len(a):] for a, k in ARR_AVANT if p and p.startswith(a)), "")


def temoin_local(p):                                     # code d'avant : KODI_LOCAL seul
    return next((l + p[len(k):] for k, l in LOCAL_AVANT if p and p.startswith(k)), "")


verif("sans vitrine : arr_vers_kodi, kodi_vers_local et dossier_scan rendent exactement ce que rendait le code d'avant",
      [KB.arr_vers_kodi(p) for p in ESSAIS_ARR] == [temoin_arr(p) for p in ESSAIS_ARR]
      and [KB.kodi_vers_local(p) for p in ESSAIS_KODI] == [temoin_local(p) for p in ESSAIS_KODI]
      and KB.dossier_scan("movie", K_A) == "")
verif("sans vitrine : un film importé par Radarr sous /data/disques reste « hors bibliothèque » (aucune analyse), comme avant",
      KB.groupes([ligne_radarr(FILM_A)]) == {})
verif("sans vitrine : une fiche smb://…/disques/ est hors périmètre du nettoyage", KN.perimetre(K_A) == (None, None))
k, code = passe_nettoyage(films=[(1, "Le Phare Oublie", K_A)], series=[(7, "La Baie Lente", K_SERIES + SERIE + "/")])
verif("sans vitrine : nettoyage, fiche smb://…/disques/ ignorée (ni retirée, ni comptée), code 0",
      k.retraits == [] and code == 0 and any("hors périmètre (USB /var/media, etc.) ignorées : 1" in l for l in JOURNAL_KN), JOURNAL_KN)

# vitrine posée, mais compose.yaml et config Samba d'aujourd'hui (ni volume ni partage « disques ») : rien n'est inventé
os.makedirs(V + "/films/Disque-Alpha"); os.makedirs(V + "/series/Disque-Alpha")
compose(False); samba(False); recharger_tables()
c = lc.correspondances_vitrine()
verif("vitrine sans volume ni partage : points vus, mais ni chemin de conteneur ni chemin smb:// inventés",
      len(c) == 2 and all(x["conteneur"] is None and x["kodi"] is None for x in c), c)
verif("vitrine sans volume ni partage : tables et périmètres d'avant", KB.arr_kodi() == ARR_AVANT and KB.kodi_local() == LOCAL_AVANT
      and KN.perimetres() == PERI_AVANT)
compose(True); samba(False); recharger_tables()
verif("volume posé mais partage Samba absent : aucun chemin smb://, tables d'avant",
      all(x["kodi"] is None for x in lc.correspondances_vitrine()) and KB.kodi_local() == LOCAL_AVANT and KN.perimetres() == PERI_AVANT)

# ------------------------------------------------------------------------------------------------ 2. avec vitrine
compose(True); samba(True); recharger_tables()
c = {x["genre"]: x for x in lc.correspondances_vitrine()}
verif("correspondances films : hôte, conteneur radarr et chemin Kodi",
      c.get("films") == {"genre": "films", "alias": "Disque-Alpha", "hote": V + "/films/Disque-Alpha/", "conteneur": "/data/disques/films/Disque-Alpha/",
                         "kodi": K_FILMS}, c.get("films"))
verif("correspondances séries : hôte, conteneur sonarr et chemin Kodi",
      c.get("series") == {"genre": "series", "alias": "Disque-Alpha", "hote": V + "/series/Disque-Alpha/",
                          "conteneur": "/data/disques/series/Disque-Alpha/", "kodi": K_SERIES}, c.get("series"))
os.environ["KIT_STATION_IP"] = "10.9.9.9"
verif("chemin smb:// : adresse de la station prise dans KIT_STATION_IP par défaut, comme disques-evenements",
      lc.chemin_smb(V + "/films/Disque-Alpha") == "smb://10.9.9.9/disques/films/Disque-Alpha/")
os.environ.pop("KIT_STATION_IP")
verif("chemin smb:// : racine du partage elle-même ou chemin non partagé = None", lc.chemin_smb(V) is None and lc.chemin_smb(T + "/ailleurs") is None)
verif("kodi-biblio-file : tables d'avant gardées en tête, vitrine ajoutée ensuite",
      KB.arr_kodi()[:len(ARR_AVANT)] == ARR_AVANT and ("/data/disques/films/Disque-Alpha/", K_FILMS) in KB.arr_kodi()
      and ("/data/disques/series/Disque-Alpha/", K_SERIES) in KB.arr_kodi()
      and (K_FILMS, V + "/films/Disque-Alpha/") in KB.kodi_local() and (K_SERIES, V + "/series/Disque-Alpha/") in KB.kodi_local())
verif("kodi-biblio-file : chemins d'avant inchangés avec la vitrine",
      [KB.arr_vers_kodi(p) for p in ESSAIS_ARR[:4]] == [temoin_arr(p) for p in ESSAIS_ARR[:4]]
      and [KB.kodi_vers_local(p) for p in ESSAIS_KODI[:3]] == [temoin_local(p) for p in ESSAIS_KODI[:3]])
verif("kodi-biblio-file : chemin Radarr de la vitrine -> chemin Kodi -> chemin station",
      KB.arr_vers_kodi("/data/disques/films/Disque-Alpha/%s/%s.mkv" % (FILM_A, FILM_A)) == K_A
      and KB.kodi_vers_local(K_A) == V + "/films/Disque-Alpha/%s/%s.mkv" % (FILM_A, FILM_A))
g = KB.groupes([ligne_radarr(FILM_A)])
verif("kodi-biblio-file : un film importé par Radarr sous la vitrine est analysé, dossier du film (pas la racine du disque)",
      list(g) == [K_FILMS + FILM_A + "/"] and g[K_FILMS + FILM_A + "/"]["nouveaux"] == {K_A}, g)
verif("kodi-biblio-file : épisode de la vitrine, dossier d'analyse = la série", KB.dossier_scan("tv", K_EP) == K_SERIES + SERIE + "/")
verif("kodi-biblio-file : aucun NFO prévu sur un disque de contenu (NFO_RACINES inchangé)", KB.nfo_chemin(K_EP) is None)
verif("kodi-nettoyage-cible : périmètres d'avant en tête, un périmètre par dossier de la vitrine",
      KN.perimetres()[:len(PERI_AVANT)] == PERI_AVANT
      and (K_FILMS, V + "/films/Disque-Alpha/", "vitrine-films-Disque-Alpha") in KN.perimetres()
      and (K_SERIES, V + "/series/Disque-Alpha/", "vitrine-series-Disque-Alpha") in KN.perimetres(), KN.perimetres())
verif("kodi-nettoyage-cible : fiche de la vitrine -> son périmètre et son chemin station",
      KN.perimetre(K_A) == ("vitrine-films-Disque-Alpha", V + "/films/Disque-Alpha/%s/%s.mkv" % (FILM_A, FILM_A)))
verif("le disque de la vitrine est un montage attendu (même liste que les correspondances)",
      {V + "/films/Disque-Alpha", V + "/series/Disque-Alpha"} <= {a["montage"] for a in lc.montages_attendus(registre={})})

# ------------------------------------------------------------------------------------------------ 3. bout en bout
FICHES = [(1, "Le Phare Oublie", K_A), (2, "Les Falaises de Brume", K_B)]
EPISODES = [(11, "La Baie Lente S01E01", K_EP)]
SERIES = [(7, "La Baie Lente", K_SERIES + SERIE + "/")]

# a. disque DÉBRANCHÉ : points de la vitrine vides, non montés
montes()
verif("disque débranché : montage absent pour le film", lc.montage_absent(KB.kodi_vers_local(K_A)) == V + "/films/Disque-Alpha")
k = passe_biblio(FICHES, K_FILMS + FILM_A + "/")
verif("disque débranché : kodi-biblio-file garde la fiche du film (aucun retrait, l'analyse a lieu)",
      k.retraits == [] and k.scans == [K_FILMS + FILM_A + "/"], (k.retraits, k.scans))
k, code = passe_nettoyage(films=FICHES, episodes=EPISODES, series=SERIES)
verif("disque débranché : kodi-nettoyage-cible garde films, épisode et série ; périmètre non sauté (code 0) ; absence notée",
      k.retraits == [] and code == 0 and any("[vitrine-films-Disque-Alpha] disque absent" in l for l in JOURNAL_KN), (k.retraits, code, JOURNAL_KN))
sauve = lc.montage_absent
lc.montage_absent = lambda *a, **kw: None
k = passe_biblio(FICHES, K_FILMS + FILM_A + "/")
k2, _ = passe_nettoyage(films=FICHES, episodes=EPISODES, series=SERIES)
lc.montage_absent = sauve
verif("témoin : sans montage attendu, les fiches du disque débranché auraient été retirées",
      ("RemoveMovie", 1) in k.retraits and ("RemoveMovie", 1) in k2.retraits and ("RemoveTVShow", 7) in k2.retraits, (k.retraits, k2.retraits))

# b. même disque PRÉSENT (liaisons montées, non vides) ; le film A est là, le film B a été effacé, la série est là
for d in ("/films/Disque-Alpha/" + FILM_A, "/films/Disque-Alpha/" + FILM_B, "/series/Disque-Alpha/%s/Saison 01" % SERIE):
    os.makedirs(V + d)
open(V + "/films/Disque-Alpha/%s/%s.mkv" % (FILM_A, FILM_A), "w").close()
open(V + "/series/Disque-Alpha/%s/Saison 01/%s - S01E01.mkv" % (SERIE, SERIE), "w").close()
montes(V + "/films/Disque-Alpha", V + "/series/Disque-Alpha")
verif("disque présent : montage présent", lc.montage_absent(KB.kodi_vers_local(K_A)) is None)
k = passe_biblio(FICHES, K_FILMS + FILM_B + "/")
verif("disque présent, fichier effacé : kodi-biblio-file retire la fiche (et elle seule)", k.retraits == [("RemoveMovie", 2)], k.retraits)
k = passe_biblio(FICHES, K_FILMS + FILM_A + "/")
verif("disque présent, fichier là : kodi-biblio-file garde la fiche", k.retraits == [], k.retraits)
k, code = passe_nettoyage(films=FICHES, episodes=EPISODES, series=SERIES)
verif("disque présent, fichier effacé : kodi-nettoyage-cible retire la fiche du film effacé seulement, code 0",
      k.retraits == [("RemoveMovie", 2)] and code == 0, (k.retraits, code, JOURNAL_KN))


# c. débranché entre l'inventaire et le retrait : montages relus juste avant le retrait effectif
def log_debranche(m):
    JOURNAL_KN.append(m)
    if "RETRAIT" in m:
        montes()
        for d in ("films", "series"):               # le point redevient le dossier vide de la vitrine
            shutil.rmtree(V + "/%s/Disque-Alpha" % d); os.makedirs(V + "/%s/Disque-Alpha" % d)


KN.log = log_debranche
k, _ = passe_nettoyage(films=FICHES, episodes=EPISODES, series=SERIES)
KN.log = JOURNAL_KN.append
verif("disque débranché entre l'inventaire et le retrait : kodi-nettoyage-cible garde la fiche", k.retraits == [], k.retraits)

shutil.rmtree(T, ignore_errors=True)
print("kodi-partage-disques : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
