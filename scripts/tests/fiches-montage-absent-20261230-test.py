#!/usr/bin/env python3
"""Essais HORS LIGNE de fiches-montage-absent-20261230 : une fiche Kodi n'est jamais retirée parce que le disque qui porte son fichier
manque. Cas visé : un nouveau disque exposé par un montage de liaison (vitrine /srv/media/vitrine/<films|series>/<nom>) qui est débranché
laisse un dossier VIDE ; les gardes d'unité « trident » et « pool » passent ; sans ce correctif, kodi-biblio-file.py et
kodi-nettoyage-cible.py retiraient ses fiches (« fichier introuvable »).

Tout se passe dans un dossier temporaire : fausse table des montages (MEDIA_MOUNTINFO), fausse vitrine (MEDIA_VITRINE), faux registre
(MEDIA_DISQUES), faux Kodi en mémoire, titres et UUID inventés. Aucun réseau, rien d'écrit ailleurs.

1. lib_commun.montages_attendus / montage_absent : vitrine, registre, pool et ses branches, table illisible, chemin hors montage.
2. kodi-biblio-file.existe et kodi-nettoyage-cible.existe / nettoyer : disque absent = fiche GARDÉE ; disque présent et fichier vraiment
   parti = fiche RETIRÉE comme avant ; témoin sans le correctif : la fiche du disque absent était retirée.
3. Relecture : LIENS RÉELS (dossier temporaire). Chemin écrit ET chaque cible suivie : dossier de série en lien vers un disque absent,
   fichier en lien, lien en deux étapes, chemin de conteneur traduit (compose.yaml factice) puis suivi, dossier parent en lien, boucle,
   lien illisible (simulé) : gardés ; témoin inverse (disque présent, fichier vraiment effacé, en direct et par un lien) et lien pendant
   hors de tout montage attendu : retirés comme avant ; série vide (serie_disparue / chemin_reel) dans les mêmes cas ; montages lus une
   fois par passage et relus avant chaque retrait effectif (disque débranché entre l'inventaire et le retrait : fiche gardée).
usage : python3 -I fiches-montage-absent-20261230-test.py"""
import json, os, shutil, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="fiches-absent-essai-")
P = T + "/pile"
V = T + "/vitrine"
for d in ("/pile/secrets", "/pile/sauvegardes", "/pile/config", "/vitrine/films/Disque-Essai", "/vitrine/films/Disque-Present",
          "/disque-present/Films/Le Phare Oublie (2031) {tmdb-900001}", "/autre-disque", "/pool", "/branche-a", "/branche-b"):
    os.makedirs(T + d)
open(T + "/pool/temoin", "w").close()
open(T + "/autre-disque/temoin", "w").close()
MI = T + "/mountinfo"
REG = P + "/config/disques.json"
os.environ.update(MEDIA_STACK_RACINE=P, KODI_VERROU_CHEMIN=T + "/KODI-VERROU", MEDIA_VITRINE=V, MEDIA_MOUNTINFO=MI, MEDIA_DISQUES=REG)
sys.path.insert(0, PILE + "/scripts")
import lib_commun as lc

OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:600] if detail and not cond else ""), flush=True)


def montes(*points):
    """Fausse /proc/self/mountinfo : une ligne par point monté (champ 5)."""
    with open(MI, "w", encoding="utf-8") as h:
        h.write("22 1 259:2 / / rw,relatime shared:1 - ext4 /dev/racine rw\n")
        for i, p in enumerate(points):
            h.write("%d 22 8:%d / %s rw,relatime shared:%d - ext4 /dev/essai%d rw\n" % (100 + i, i, p.replace(" ", "\\040"), 10 + i, i))


def charger(rel):
    m = types.ModuleType("m_" + os.path.basename(rel).replace("-", "_").replace(".py", "")); m.__file__ = PILE + "/" + rel
    src = open(m.__file__, encoding="utf-8").read().replace("/srv/media-stack", P)
    exec(compile(src.replace('if __name__ == "__main__":', "if False:"), m.__file__, "exec"), m.__dict__)
    return m


# liaison de vitrine présente : le dossier de la vitrine montre le contenu du disque (ici : un lien de dossier suffit à l'essai)
os.rmdir(V + "/films/Disque-Present")
os.symlink(T + "/disque-present/Films", V + "/films/Disque-Present")
FILM_PRESENT = V + "/films/Disque-Present/Le Phare Oublie (2031) {tmdb-900001}/Le Phare Oublie (2031) {tmdb-900001}.mkv"
FILM_PARTI = V + "/films/Disque-Present/Les Falaises de Brume (2032) {tmdb-900002}/Les Falaises de Brume (2032) {tmdb-900002}.mkv"
FILM_ABSENT = V + "/films/Disque-Essai/La Route des Sables (2033) {tmdb-900003}/La Route des Sables (2033) {tmdb-900003}.mkv"
open(FILM_PRESENT, "w").close()

# ------------------------------------------------------------------------------------------------ 1. lib_commun
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/autre-disque")
att = lc.montages_attendus(registre={})
points = [a["montage"] for a in att]
verif("montages attendus sans registre : montages connus (Trident, pool) et chaque dossier de la vitrine",
      "/srv/media/trident" in points and "/srv/media/library" in points and V + "/films/Disque-Essai" in points
      and V + "/films/Disque-Present" in points, points)
verif("montage_absent : liaison de vitrine non montée (dossier vide laissé en place) = absent",
      lc.montage_absent(FILM_ABSENT) == V + "/films/Disque-Essai")
verif("montage_absent : liaison de vitrine montée et non vide = présent", lc.montage_absent(FILM_PRESENT) is None)
verif("montage_absent : chemin hors de tout montage attendu = rien (comportement d'avant)", lc.montage_absent(T + "/ailleurs/x.mkv") is None)
REGISTRE = {"version": 1, "disques": [
    {"id": "uuid:00000000-aaaa-4bbb-8ccc-000000000001", "role": "bibliotheque-perso", "lieu": "station", "montage": T + "/disque-registre",
     "vitrine": [{"genre": "films", "point": V + "/films/Disque-Registre"}]},
    {"id": "uuid:00000000-aaaa-4bbb-8ccc-000000000002", "role": "bibliotheque-perso", "lieu": "station", "montage": T + "/autre-disque"},
    {"id": "uuid:00000000-aaaa-4bbb-8ccc-000000000003", "role": "pool", "lieu": "station", "pool": T + "/pool", "montage": T + "/branche-a"},
    {"id": "uuid:00000000-aaaa-4bbb-8ccc-000000000004", "role": "pool", "lieu": "station", "pool": T + "/pool", "montage": T + "/branche-b"},
    {"id": "uuid:00000000-aaaa-4bbb-8ccc-000000000005", "role": "box", "lieu": "box", "montage": "/var/media/BOX-01"}],
    "pools": [{"montage": T + "/pool", "branches": ["uuid:00000000-aaaa-4bbb-8ccc-000000000003", "uuid:00000000-aaaa-4bbb-8ccc-000000000004"]}]}
open(REG, "w", encoding="utf-8").write(json.dumps(REGISTRE))
points = [a["montage"] for a in lc.montages_attendus()]
verif("registre : disques de contenu, liaison de vitrine et pool attendus ; disque de la box ignoré",
      T + "/disque-registre" in points and V + "/films/Disque-Registre" in points and T + "/pool" in points and "/var/media/BOX-01" not in points, points)
verif("registre : disque de contenu absent = absent", lc.montage_absent(T + "/disque-registre/Films/x.mkv") == T + "/disque-registre")
verif("registre : liaison dont le disque source manque = absente, même si le point de liaison était monté",
      lc.montage_absent(V + "/films/Disque-Registre/x/x.mkv", montes={V + "/films/Disque-Registre"}) == V + "/films/Disque-Registre")
verif("registre : disque de contenu monté et non vide = présent", lc.montage_absent(T + "/autre-disque/Films/x.mkv") is None)
verif("pool : une branche manque (branche-b) = tout le pool est absent (D3)", lc.montage_absent(T + "/pool/movies/x.mkv") == T + "/pool")
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
verif("pool : ses deux branches montées = présent", lc.montage_absent(T + "/pool/movies/x.mkv") is None)
open(T + "/autre-disque-vide", "w").close()
os.remove(T + "/autre-disque/temoin")
verif("disque monté mais vide (mauvais montage) = absent", lc.montage_absent(T + "/autre-disque/Films/x.mkv") == T + "/autre-disque")
open(T + "/autre-disque/temoin", "w").close()
os.environ["MEDIA_MOUNTINFO"] = T + "/introuvable"
lc.MOUNTINFO = T + "/introuvable"
verif("table des montages illisible : on ne sait pas = absent (doute : la fiche est gardée)", lc.montage_absent(FILM_PRESENT) == V + "/films/Disque-Present")
lc.MOUNTINFO = MI
open(REG, "w", encoding="utf-8").write("{ registre illisible")
verif("registre illisible : repli sur les montages connus et la vitrine (aucune erreur)",
      lc.montage_absent(FILM_ABSENT) == V + "/films/Disque-Essai" and lc.montage_absent(FILM_PRESENT) is None)
os.remove(REG)

# ------------------------------------------------------------------------------------------------ 2. les deux scripts
K_ABSENT = "smb://st/disques-films/Disque-Essai/La Route des Sables (2033) {tmdb-900003}/La Route des Sables (2033) {tmdb-900003}.mkv"
K_PRESENT = "smb://st/disques-films/Disque-Present/Le Phare Oublie (2031) {tmdb-900001}/Le Phare Oublie (2031) {tmdb-900001}.mkv"
K_PARTI = "smb://st/disques-films/Disque-Present/Les Falaises de Brume (2032) {tmdb-900002}/Les Falaises de Brume (2032) {tmdb-900002}.mkv"

KB = charger("scripts/kodi-biblio-file.py")
KB.KODI_LOCAL = [("smb://st/disques-films/", V + "/films/")]
verif("kodi-biblio-file : fichier d'un disque absent = présent (fiche gardée)", KB.existe(K_ABSENT) is True)
verif("kodi-biblio-file : disque présent, fichier là = présent ; fichier vraiment parti = absent (retiré comme avant)",
      KB.existe(K_PRESENT) is True and KB.existe(K_PARTI) is False)
sauve = lc.montage_absent
lc.montage_absent = lambda *a, **k: None
verif("kodi-biblio-file, témoin : sans le correctif, la fiche du disque absent aurait été retirée", KB.existe(K_ABSENT) is False)
lc.montage_absent = sauve


class FauxKodi:
    """Faux Kodi en mémoire : trois films (disque absent, disque présent, fichier parti) ; les retraits demandés sont gardés."""
    def __init__(self):
        self.retraits = []

    def __call__(self, methode, params=None, timeout=60):
        if methode == "VideoLibrary.GetMovies":
            return {"movies": [{"movieid": 1, "label": "La Route des Sables", "file": K_ABSENT},
                               {"movieid": 2, "label": "Le Phare Oublie", "file": K_PRESENT},
                               {"movieid": 3, "label": "Les Falaises de Brume", "file": K_PARTI}]}
        if methode in ("VideoLibrary.GetEpisodes", "VideoLibrary.GetTVShows"):
            return {"episodes": [], "tvshows": [{"tvshowid": 7, "label": "Série du disque absent", "episode": 0,
                                                 "file": "smb://st/disques-films/Disque-Essai/Serie du disque absent/"}]}
        if methode.startswith("VideoLibrary.Remove"):
            self.retraits.append((methode.split(".")[1], list(params.values())[0]))
        return [] if methode == "Player.GetActivePlayers" else {}


KN = charger("scripts/kodi-nettoyage-cible.py")
KN.PERIMETRES = [("smb://st/disques-films/", V + "/films/", "disques-films")]
KN.racine_saine = lambda n: True
KN.log = lambda x: None
KN.journaliser = lambda *a: None
verif("kodi-nettoyage-cible : fichier d'un disque absent = présent ; disque présent : fichier là présent, fichier parti absent",
      KN.existe(V + "/films/Disque-Essai/x/x.mkv") is True and KN.existe(FILM_PRESENT) is True and KN.existe(FILM_PARTI) is False)
KN.rpc = k = FauxKodi(); KN.nettoyer(True, None)
verif("kodi-nettoyage-cible : seul le film dont le fichier est vraiment parti (disque présent) est retiré ; disque absent : fiches et série gardées",
      k.retraits == [("RemoveMovie", 3)], k.retraits)
lc.montage_absent = lambda *a, **k: None
KN.rpc = k = FauxKodi(); KN.nettoyer(True, None)
lc.montage_absent = sauve
verif("kodi-nettoyage-cible, témoin : sans le correctif, le film et la série du disque absent étaient retirés aussi",
      ("RemoveMovie", 1) in k.retraits and ("RemoveTVShow", 7) in k.retraits, k.retraits)


# ------------------------------------------------------------------------------------------------ 3. liens réels (relecture)
B = T + "/biblio"                       # rangement de la bibliothèque (hors de tout montage attendu) : seules les cibles comptent
ABS = V + "/series/Series-Absent"       # disque de la vitrine débranché : dossier vide laissé en place, non monté
for d in ("/biblio/tv", "/biblio/films/Le Col des Orages (2034) {tmdb-900007}", "/biblio/films/Les Dunes Grises (2035) {tmdb-900008}",
          "/biblio/films/Le Gue Perdu (2036) {tmdb-900009}", "/relais", "/hote-relais", "/vitrine/series/Series-Absent",
          "/disque-present/Films/L Anse Claire (2037) {tmdb-900010}", "/disque-present/Series/La Baie Lente"):
    os.makedirs(T + d, exist_ok=True)
open(P + "/compose.yaml", "w", encoding="utf-8").write("services:\n  sonarr:\n    image: essai\n    volumes:\n      - %s:/data/conteneur-essai\n" % (T + "/hote-relais"))
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
verif("préparation : la traduction de conteneur vient du compose.yaml factice",
      lc.chemin_hote("/data/conteneur-essai/x") == T + "/hote-relais/x", lc.montages_compose())

# a. dossier de série en lien vers le disque absent
os.symlink(ABS + "/La Vallee Sourde", B + "/tv/La Vallee Sourde")
SA = B + "/tv/La Vallee Sourde/Saison 01/La Vallee Sourde - S01E01.mkv"
# b. fichier en lien
FB = B + "/films/Le Col des Orages (2034) {tmdb-900007}/Le Col des Orages (2034) {tmdb-900007}.mkv"
os.symlink(V + "/films/Disque-Essai/Le Col des Orages (2034) {tmdb-900007}/Le Col des Orages (2034) {tmdb-900007}.mkv", FB)
# c. lien en deux étapes (le second relatif)
os.symlink(T + "/relais/Les Iles Basses", B + "/tv/Les Iles Basses")
os.symlink("../vitrine/series/Series-Absent/Les Iles Basses", T + "/relais/Les Iles Basses")
SC = B + "/tv/Les Iles Basses/Saison 02/Les Iles Basses - S02E03.mkv"
# d. chemin de conteneur traduit puis suivi
os.symlink("/data/conteneur-essai/Le Fleuve Lent", B + "/tv/Le Fleuve Lent")
os.symlink(ABS + "/Le Fleuve Lent", T + "/hote-relais/Le Fleuve Lent")
SD = B + "/tv/Le Fleuve Lent/Saison 01/Le Fleuve Lent - S01E02.mkv"
# e. dossier PARENT en lien (le rangement entier pointe sur le disque absent)
os.symlink(ABS, B + "/tv-disque")
SE = B + "/tv-disque/Les Marais Blancs/Saison 01/Les Marais Blancs - S01E01.mkv"
# f. boucle
os.symlink("Le Cercle Sans Fin B", B + "/tv/Le Cercle Sans Fin A")
os.symlink("Le Cercle Sans Fin A", B + "/tv/Le Cercle Sans Fin B")
SF = B + "/tv/Le Cercle Sans Fin A/Saison 01/Le Cercle Sans Fin - S01E01.mkv"
# g. témoin inverse : disque présent, fichier vraiment effacé, en direct (FILM_PARTI) et par un lien
FG = B + "/films/Les Dunes Grises (2035) {tmdb-900008}/Les Dunes Grises (2035) {tmdb-900008}.mkv"
os.symlink(V + "/films/Disque-Present/Les Dunes Grises (2035) {tmdb-900008}/Les Dunes Grises (2035) {tmdb-900008}.mkv", FG)
os.symlink(V + "/films/Disque-Present/../Disque-Present/La Baie Lente", B + "/tv/La Baie Lente")     # série dont le dossier est parti
# h. lien pendant hors de tout montage attendu
FH = B + "/films/Le Gue Perdu (2036) {tmdb-900009}/Le Gue Perdu (2036) {tmdb-900009}.mkv"
os.symlink(T + "/ailleurs/Le Gue Perdu (2036) {tmdb-900009}.mkv", FH)
os.symlink(T + "/ailleurs/La Plaine Vide", B + "/tv/La Plaine Vide")
# fichier présent par un lien (disque présent) : présent, évidemment
FP = B + "/films/L Anse Claire (2037).mkv"
open(T + "/disque-present/Films/L Anse Claire (2037) {tmdb-900010}/f.mkv", "w").close()
os.symlink(V + "/films/Disque-Present/L Anse Claire (2037) {tmdb-900010}/f.mkv", FP)

GARDES = {"dossier de série en lien vers un disque absent": SA, "fichier en lien": FB, "lien en deux étapes": SC,
          "chemin de conteneur traduit puis suivi": SD, "dossier parent en lien": SE, "boucle de liens": SF}
for nom, p in GARDES.items():
    verif("liens : %s = montage absent (ou doute) : gardé" % nom, lc.montage_absent(p), lc.chemins_suivis(p))
verif("liens, témoin : sans suivre les liens (code d'avant), les cinq premiers cas n'étaient pas vus",
      all(lc.montage_absent(p, suivre=False) is None for p in (SA, FB, SC, SD, SE)))
verif("liens : le chemin suivi passe bien par la traduction de conteneur", T + "/hote-relais/Le Fleuve Lent/Saison 01/Le Fleuve Lent - S01E02.mkv"
      in lc.chemins_suivis(SD)[0], lc.chemins_suivis(SD))
verif("liens : boucle = doute (jamais de retrait)", lc.chemins_suivis(SF)[1] is True and lc.montage_absent(SF) == lc.DOUTE_LIENS)
verif("liens : disque présent, fichier effacé (direct, par un lien) et lien pendant hors montage = rien (comportement d'avant)",
      all(lc.montage_absent(p) is None for p in (FILM_PARTI, FG, FH, FP)), [lc.chemins_suivis(p) for p in (FG, FH)])
vrai_readlink = os.readlink
def readlink_refuse(p, *a, **k):
    if os.fspath(p) == B + "/tv/La Vallee Sourde":
        raise PermissionError(13, "accès refusé (essai)", p)
    return vrai_readlink(p, *a, **k)
os.readlink = readlink_refuse
verif("liens : lien illisible (accès refusé simulé) = doute : gardé", lc.montage_absent(SA) == lc.DOUTE_LIENS)
os.readlink = vrai_readlink

KB.KODI_LOCAL = [("smb://st/disques-films/", V + "/films/"), ("smb://st/biblio/", B + "/")]
def kodi(p):
    return "smb://st/biblio/" + p[len(B) + 1:]
verif("kodi-biblio-file.existe : les six cas de liens vers le disque absent = présent",
      all(KB.existe(kodi(p)) is True for p in GARDES.values()), {n: KB.existe(kodi(p)) for n, p in GARDES.items()})
verif("kodi-biblio-file.existe : témoin inverse par lien et lien pendant hors montage = absent ; fichier présent par lien = présent",
      KB.existe(kodi(FG)) is False and KB.existe(kodi(FH)) is False and KB.existe(kodi(FP)) is True)
verif("kodi-nettoyage-cible.existe : les six cas = présent ; témoin inverse, lien pendant = absent ; présent par lien = présent",
      all(KN.existe(p) is True for p in GARDES.values()) and KN.existe(FG) is False and KN.existe(FH) is False and KN.existe(FP) is True)
SERIES = {"a": B + "/tv/La Vallee Sourde", "c": B + "/tv/Les Iles Basses", "d": B + "/tv/Le Fleuve Lent", "e": B + "/tv-disque/Les Marais Blancs",
          "f": B + "/tv/Le Cercle Sans Fin A"}
verif("série vide (serie_disparue / chemin_reel) : dossier en lien, deux étapes, conteneur traduit, parent en lien, boucle = gardée",
      not any(KN.serie_disparue(p) for p in SERIES.values()), {k: KN.serie_disparue(p) for k, p in SERIES.items()})
verif("série vide : dossier vraiment parti d'un disque présent, et lien pendant hors montage = retirée (comme avant)",
      KN.serie_disparue(B + "/tv/La Baie Lente") and KN.serie_disparue(B + "/tv/La Plaine Vide"))
verif("série vide, témoin : l'ancienne condition (montage_absent sans suivre, puis chemin_reel) retirait la série en lien vers le disque absent",
      not lc.montage_absent(SERIES["a"], suivre=False) and not os.path.isdir(lc.chemin_reel(SERIES["a"])))


class FauxKodiLiens:
    """Faux Kodi en mémoire : une fiche par cas de lien, plus les séries vides. debrancher : le disque présent est retiré de la table des
    montages au premier « Player.GetActivePlayers » qui suit l'inventaire (celui fait juste avant chaque retrait)."""
    def __init__(self, debrancher=False):
        self.retraits, self.debrancher, self.lectures = [], debrancher, 0

    def __call__(self, methode, params=None, timeout=60):
        if methode == "VideoLibrary.GetMovies":
            films = [(11, FB), (12, FG), (13, FH), (14, FP), (15, FILM_PARTI)]
            return {"movies": [{"movieid": i, "label": "film %d" % i,
                                "file": kodi(p) if p.startswith(B) else "smb://st/disques-films/" + p[len(V + "/films/"):]} for i, p in films]}
        if methode == "VideoLibrary.GetEpisodes":
            return {"episodes": [{"episodeid": 20 + i, "label": "épisode %s" % k, "file": kodi(p), "tvshowid": 1, "season": 1, "episode": 1}
                                 for i, (k, p) in enumerate(sorted(GARDES.items())) if p not in (FB,)]}
        if methode == "VideoLibrary.GetTVShows":
            vides = dict(SERIES, g=B + "/tv/La Baie Lente", h=B + "/tv/La Plaine Vide")
            return {"tvshows": [{"tvshowid": 40 + i, "label": "série %s" % k, "episode": 0, "file": kodi(p) + "/"}
                                for i, (k, p) in enumerate(sorted(vides.items()))]}
        if methode == "Player.GetActivePlayers":
            self.lectures += 1
            if self.debrancher and self.lectures == 2:     # 1re : avant l'inventaire ; 2e : juste avant le premier retrait
                montes(T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
            return []
        if methode.startswith("VideoLibrary.Remove"):
            self.retraits.append((methode.split(".")[1], list(params.values())[0]))
        return {}


KN.PERIMETRES = [("smb://st/disques-films/", V + "/films/", "disques-films"), ("smb://st/biblio/", B + "/", "biblio")]
lectures_mi = []
vrai_points = lc.points_montes
def points_comptes(*a, **k):
    lectures_mi.append(1)
    return vrai_points(*a, **k)
lc.points_montes = points_comptes
k = FauxKodiLiens(); k(methode="Player.GetActivePlayers"); KN.rpc = k; KN.nettoyer(True, None)
attendu = [("RemoveMovie", 12), ("RemoveMovie", 13), ("RemoveMovie", 15), ("RemoveTVShow", 45), ("RemoveTVShow", 46)]   # 45 : g, 46 : h
verif("nettoyer : seuls le témoin inverse (direct et par lien), le lien pendant hors montage et les séries vraiment parties sont retirés",
      sorted(k.retraits) == attendu, sorted(k.retraits))
verif("nettoyer : mountinfo lu une fois par passage (inventaire, séries) puis relu avant chacun des 3 retraits sous un montage attendu "
      "(12, 15, 45 : disque présent ; 13 et 46, hors de tout montage, n'ont rien à relire)", len(lectures_mi) == 2 + 3, len(lectures_mi))
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
k = FauxKodiLiens(debrancher=True); k(methode="Player.GetActivePlayers"); KN.rpc = k; KN.nettoyer(True, None)
verif("nettoyer : disque débranché entre l'inventaire et le retrait = fiches de ce disque gardées (montages relus), les autres retirées",
      sorted(k.retraits) == [("RemoveMovie", 13), ("RemoveTVShow", 46)], sorted(k.retraits))
lc.points_montes = vrai_points
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
with lc.passage_montages():
    lectures_mi.clear(); lc.points_montes = points_comptes
    n = sum(KN.existe(p) for p in list(GARDES.values()) * 50)
    lc.points_montes = vrai_points
verif("passage_montages : 300 vérifications sans relire mountinfo ; toutes gardées", not lectures_mi and n == 300, (len(lectures_mi), n))


# kodi-biblio-file.traiter : même règle, montages relus juste avant le retrait effectif
import io
class FauxKodiFile:
    def __init__(self, fiches):
        self.fiches, self.retraits = fiches, []
    def __call__(self, methode, params=None, timeout=60):
        if methode == "VideoLibrary.GetMovies":
            return {"movies": [dict(movieid=i, file=p, title="film %d" % i) for i, p in self.fiches]}
        if methode.startswith("VideoLibrary.Remove"):
            self.retraits.append(list(params.values())[0])
        return {}
KB.attendre_scan = lambda *a, **k: True
KB.franciser = KB.relier_bande_annonce = lambda *a, **k: None
KB.log = lambda m: None
FICHES_FILE = [(31, kodi(SA)), (32, kodi(SD)), (33, kodi(FG)), (34, "smb://st/disques-films/" + FILM_PARTI[len(V + "/films/"):]), (35, kodi(FH))]
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
KB.rpc = k = FauxKodiFile(FICHES_FILE)
KB.traiter("smb://st/", {"genre": "movie", "anciens": [], "nouveaux": [], "lignes": []}, True, io.StringIO())
verif("kodi-biblio-file.traiter : liens vers le disque absent gardés ; témoin inverse (lien, direct) et lien pendant retirés", sorted(k.retraits) == [33, 34, 35], k.retraits)
def log_debranche(m):
    if "RETRAIT" in m:                  # inventaire fait, retrait annoncé : le disque présent est débranché à cet instant
        montes(T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")
KB.log = log_debranche
KB.rpc = k = FauxKodiFile(FICHES_FILE)
KB.traiter("smb://st/", {"genre": "movie", "anciens": [], "nouveaux": [], "lignes": []}, True, io.StringIO())
verif("kodi-biblio-file.traiter : disque débranché entre l'inventaire et le retrait = ses fiches gardées (montages relus)", k.retraits == [35], k.retraits)
KB.log = lambda m: None
montes(V + "/films/Disque-Present", T + "/pool", T + "/branche-a", T + "/branche-b", T + "/autre-disque")

shutil.rmtree(T, ignore_errors=True)
print("fiches-montage-absent : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
