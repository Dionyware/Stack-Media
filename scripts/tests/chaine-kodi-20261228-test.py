#!/usr/bin/env python3
"""Essais HORS LIGNE du lot chaine-kodi-20261228 (de la bibliothèque rangée à l'écran de la box). Faux Kodi en mémoire, faux secrets, disques
d'essai dans un dossier temporaire : jamais la vraie box, jamais le vrai KODI-VERROU, aucun réseau.

1. kodi-coherence.py : fichiers absents de Kodi (cause), fiches périmées, lien suivi comme media-samba, racine indisponible = périmètre sauté,
   illustrations (manquantes, adresse avec espace, image locale disparue), épisodes pas en français, fichier de deux épisodes pas « en double »,
   disque USB hors rapport, rapport en français ; relevé : rien n'est lu sous KODI-VERROU, pendant une lecture, télécommande en main.
2. kodi-art-reparer.py : simulation gardée pendant une lecture, saisons lues en un appel, adresse encodée écrite, verrou PRIS pendant
   l'écriture et rendu, verrou d'un autre respecté et laissé, lecture qui démarre = arrêt, rien à réparer = ni verrou ni journal.
3. kodi-nettoyage-cible.py : fichier de plusieurs épisodes remplacé reconnu pour chacun de ses épisodes, journal durable des retraits,
   séries vides par le compte d'épisodes (une seule lecture des épisodes), aussi en simulation.
4. kodi-fonds-demarrage.py : bibliothèque lue une fois pour les deux profils ; simulation gardée pendant une lecture.
5. kit de la box (préparé, pas installé) : le patch mes-suggestions-1.3.4 s'applique au greffon du kit ; un cache par spectateur.
usage : python3 -I chaine-kodi-20261228-test.py"""
import contextlib, io, json, os, shutil, sys, tempfile, time, types

ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="chaine-kodi-essai-")
os.makedirs(T + "/secrets"); os.makedirs(T + "/sauvegardes")
os.environ.update(MEDIA_STACK_RACINE=T, KODI_VERROU_CHEMIN=T + "/KODI-VERROU", BOX_ABSENCE_INTERRUPTEUR=T + "/BOX-ABSENTE-inexistant",
                  KODI_RPC_HOTE="127.0.0.1:9", KODI_ART_SANS_CONTROLE="1")
open(T + "/secrets/media.env", "w").write("COREELEC_HOST=127.0.0.1\nCOREELEC_PASSWORD=essai\n")
open(T + "/secrets/apps.env", "w").write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai\n")
sys.path.insert(0, PILE + "/scripts")
import lib_commun as lc
VERROU = T + "/KODI-VERROU"
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:500] if detail and not cond else ""), flush=True)


def charger(rel, *args):
    m = types.ModuleType("m_" + os.path.basename(rel).replace("-", "_").replace(".py", "")); m.__file__ = PILE + "/" + rel
    sys.argv = [rel, *args]
    exec(compile(open(m.__file__, encoding="utf-8").read().replace("/srv/media-stack", T).replace('if __name__ == "__main__":', "if False:"),
                 rel, "exec"), m.__dict__)
    return m


def lancer(f, *a):
    """-> (code, sortie)"""
    s = io.StringIO()
    with contextlib.redirect_stdout(s), contextlib.redirect_stderr(s):
        c = f(*a)
    return c, s.getvalue()


class Kodi:
    """Faux JSON-RPC. `lecture` : un lecteur actif dès le départ ; `apres` : un film démarre après ce nombre d'écritures ; `occupe` : télécommande
    en main (System.IdleTime faux). Note les méthodes appelées, les écritures et la présence du verrou à chaque écriture."""
    def __init__(self, lecture=False, apres=None, occupe=False, **reponses):
        self.lecture, self.apres, self.occupe, self.reponses = lecture, apres, occupe, reponses
        self.appels, self.ecrits, self.verrou_vu = [], [], []

    def __call__(self, methode, params=None, *a, **k):
        self.appels.append(methode)
        if methode == "Player.GetActivePlayers":
            return [{"playerid": 1}] if self.lecture or (self.apres is not None and len(self.ecrits) >= self.apres) else []
        nom = methode.split(".")[1]
        if nom == "Ping":
            return "pong"
        if nom == "GetInfoBooleans":
            return {b: not self.occupe for b in params["booleans"]}
        if nom == "GetCurrentProfile":
            return {"label": "Master user"}
        if nom.startswith(("Remove", "Set")) or nom == "Scan":
            self.ecrits.append((nom, params)); self.verrou_vu.append(os.path.exists(VERROU)); return "OK"
        return self.reponses.get(nom, {})

    def lus(self):
        return [m.split(".")[1] for m in self.appels if m.startswith("VideoLibrary.Get")]


def ecrire(p, texte="x"):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(texte)


# ------------------------------------------------------------------------------------------------------------------ 1. kodi-coherence
print("1. kodi-coherence.py")
C = charger("scripts/kodi-coherence.py")
D = T + "/disques"
F, S, MORT = D + "/films/", D + "/series/", D + "/absent/"
PER = [("smb://st/films/", F, "films", "film", [D + "/films"], None), ("smb://st/series/", S, "series", "serie", [D + "/series"], None),
       ("smb://st/absent/", MORT, "absent", "film", [D + "/absent"], None)]
ecrire(F + "Alpha (2020) {tmdb-1}/Alpha (2020) {tmdb-1}.mkv")
ecrire(F + "Alpha (2020) {tmdb-1}/Alpha (2020) {tmdb-1}-trailer.mkv")            # bande-annonce : jamais comptée
ecrire(F + "Alpha (2020) {tmdb-1}/poster.jpg")
ecrire(F + "Beta (2021) {tmdb-2}/Beta (2021) {tmdb-2}.mkv")                      # rangé, pas dans Kodi
ecrire(F + "Tri/vieux.film.1999.avi")                                           # jamais identifié
ecrire(F + "Tri/Extras/bonus.mkv")                                              # dossier de bonus : ignoré
ecrire(F + "Tri/.cache/x.mkv")                                                  # dossier caché : ignoré
os.makedirs(D + "/debrid/a"); ecrire(D + "/debrid/a/gamma.mkv")
os.makedirs(F + "Gamma (2022) {tmdb-3}")
os.symlink("/mnt/debrid/a/gamma.mkv", F + "Gamma (2022) {tmdb-3}/Gamma (2022) {tmdb-3}.mkv")      # lien vu du conteneur : présent
os.makedirs(F + "Delta (2023) {tmdb-4}")
os.symlink("/mnt/debrid/a/parti.mkv", F + "Delta (2023) {tmdb-4}/Delta (2023) {tmdb-4}.mkv")      # lien mort
ecrire(S + "Serie A/Season 01/Serie A - S01E01-E02 - Double.mkv")
ecrire(S + "Serie A/Season 01/Serie A - S01E03 - Trois.mkv"); ecrire(S + "Serie A/Season 01/Serie A - S01E03 - Trois.nfo")
ecrire(S + "Serie A/Season 01/Serie A - S01E04 - Quatre.mkv")                    # sans .nfo, pas dans Kodi
ecrire(S + "Serie A/Episode 53 - sans numero.mkv")                              # pas de SxxEyy
C.DEBRID = ("/mnt/debrid/", D + "/debrid/")
montage_vrai = getattr(C, "montage_debrid", lambda *a, **k: "contrôle du montage absent du script")
C.montage_debrid = lambda *a, **k: ""           # montage AllDebrid sain (le vrai contrôle est essayé plus bas, contre-lecture-20261229 M2)
img = lambda u: "image://" + C.urllib.parse.quote(u, safe="") + "/"
RELEVE = {
    "movies": {"movies": [
        {"movieid": 1, "title": "Alpha", "label": "Alpha", "file": "smb://st/films/Alpha (2020) {tmdb-1}/Alpha (2020) {tmdb-1}.mkv", "uniqueid": {"tmdb": "1"},
         "art": {"poster": img("smb://st/films/Alpha (2020) {tmdb-1}/poster.jpg"), "fanart": img("smb://st/films/Alpha (2020) {tmdb-1}/fanart.jpg")}},
        {"movieid": 3, "title": "Gamma", "label": "Gamma", "file": "smb://st/films/Gamma (2022) {tmdb-3}/Gamma (2022) {tmdb-3}.mkv", "uniqueid": {"tmdb": "3"},
         "art": {"poster": img("https://image.tmdb.org/t/p/original/g.jpg")}},
        {"movieid": 5, "title": "Parti", "label": "Parti", "file": "smb://st/films/Parti (2000) {tmdb-5}/Parti.mkv", "uniqueid": {"tmdb": "5"},
         "art": {"poster": img("https://x/p.jpg"), "fanart": img("https://x/f.jpg")}},
        {"movieid": 6, "title": "Sur disque USB", "label": "Sur disque USB", "file": "/var/media/USB/film.mkv", "art": {}},
        {"movieid": 7, "title": "Racine absente", "label": "Racine absente", "file": "smb://st/absent/x/x.mkv", "uniqueid": {"tmdb": "7"},
         "art": {"poster": img("https://x/p.jpg"), "fanart": img("https://x/f.jpg")}}]},
    "tvshows": {"tvshows": [{"tvshowid": 10, "title": "Série A", "label": "Série A", "file": "smb://st/series/Serie A/", "episode": 3,
                             "uniqueid": {"tmdb": "100"}, "art": {"poster": img("https://x/p.jpg"), "fanart": img("https://x/f.jpg")}},
                            {"tvshowid": 11, "title": "Série vide", "label": "Série vide", "file": "smb://st/series/Vide/", "episode": 0,
                             "art": {"poster": img("https://x/p.jpg"), "fanart": img("https://x/f.jpg")}}]},
    "seasons": {"seasons": [{"seasonid": 20, "tvshowid": 10, "season": 1,
                             "art": {"poster": img("https://x/s1.jpg"), "landscape": img("https://assets.fanart.tv/fanart/Serie A (2).jpg"),
                                     "tvshow.landscape": img("https://assets.fanart.tv/fanart/herite (9).jpg")}},
                            {"seasonid": 21, "tvshowid": 10, "season": 2, "art": {}}]},
    "episodes": {"episodes": [
        {"episodeid": 30, "tvshowid": 10, "season": 1, "episode": 1, "title": "Le Départ", "label": "1x01", "plot": "Un résumé écrit en français pour les essais.",
         "file": "smb://st/series/Serie A/Season 01/Serie A - S01E01-E02 - Double.mkv"},
        {"episodeid": 31, "tvshowid": 10, "season": 1, "episode": 2, "title": "The Return of the King", "label": "1x02", "plot": "",
         "file": "smb://st/series/Serie A/Season 01/Serie A - S01E01-E02 - Double.mkv"},
        {"episodeid": 32, "tvshowid": 10, "season": 1, "episode": 3, "title": "Épisode 3", "label": "1x03", "plot": "When the team is sent to the island, they find what they were looking for.",
         "file": "smb://st/series/Serie A/Season 01/Serie A - S01E03 - Trois.mkv"},
        {"episodeid": 33, "tvshowid": 99, "season": 1, "episode": 1, "title": "Episode 1", "label": "usb", "plot": "", "file": "/var/media/USB/s/e.mkv"}]},
}
R = C.analyser(RELEVE, PER, 0)
a = {x["fichier"]: x["cause"] for x in R["absents_de_kodi"]["fichiers"]}
verif("absents : film rangé, film jamais identifié, lien mort, épisodes ; bande-annonce, bonus et dossier caché ignorés",
      set(a) == {"Beta (2021) {tmdb-2}/Beta (2021) {tmdb-2}.mkv", "Tri/vieux.film.1999.avi", "Delta (2023) {tmdb-4}/Delta (2023) {tmdb-4}.mkv",
                 "Serie A/Season 01/Serie A - S01E04 - Quatre.mkv", "Serie A/Episode 53 - sans numero.mkv"}, a)
verif("causes : rangé = à analyser, nom d'origine = jamais identifié, lien mort, épisode sans .nfo, épisode sans SxxEyy",
      a.get("Beta (2021) {tmdb-2}/Beta (2021) {tmdb-2}.mkv", "").startswith("à analyser") and a.get("Tri/vieux.film.1999.avi", "").startswith("jamais identifié")
      and a.get("Delta (2023) {tmdb-4}/Delta (2023) {tmdb-4}.mkv", "").startswith("lien mort")
      and a.get("Serie A/Season 01/Serie A - S01E04 - Quatre.mkv") == "à analyser (sans fiche .nfo)"
      and "SxxEyy" in a.get("Serie A/Episode 53 - sans numero.mkv", ""), a)
verif("lien /mnt/debrid suivi comme media-samba : Gamma présent, ni absent ni périmé",
      not any("Gamma" in x for x in a) and not any("Gamma" in f["titre"] for f in R["fiches_perimees"]["fiches"]))
verif("fiche périmée : le seul film dont le fichier a disparu", [f["titre"] for f in R["fiches_perimees"]["fiches"]] == ["Parti"], R["fiches_perimees"])
verif("racine indisponible : périmètre sauté et signalé, sa fiche n'est pas dite périmée",
      R["racines_indisponibles"] == ["absent"] and R["perimetres"]["absent"]["sain"] is False and R["perimetres"]["absent"]["fiches_kodi"] == 1)
verif("disque USB de la box : hors rapport (2 fiches comptées à part)", R["hors_perimetre"] == 2, R["hors_perimetre"])
il = R["illustrations"]
verif("illustrations manquantes : film sans fond, saison sans affiche", {(m["type"], m["titre"], tuple(m["manque"])) for m in il["manquantes"]}
      == {("film", "Gamma", ("fanart",)), ("saison", "Série A S02", ("poster",))}, il["manquantes"])
verif("adresse avec espace : celle de la saison seulement (l'héritée « tvshow. » n'est pas comptée deux fois)",
      [(x["titre"], x["art"]) for x in il["adresses_fautives"]] == [("Série A S01", "landscape")], il["adresses_fautives"])
verif("image locale disparue : le fond d'Alpha (fanart.jpg absent), pas son affiche", [(x["titre"], x["art"]) for x in il["images_locales_disparues"]] == [("Alpha", "fanart")],
      il["images_locales_disparues"])
e = R["episodes_fr"]
verif("épisodes : 1 titre anglais, 1 générique, 1 sans résumé, 1 résumé anglais ; l'épisode du disque USB n'est pas compté",
      e["total"] == {"episodes": 3, "titre_anglais": 1, "sans_resume": 1, "titre_generique": 1, "resume_anglais": 1}, e["total"])
verif("un fichier de deux épisodes n'est pas un doublon", R["episodes_en_double"] == [])
verif("série vide et fiche sans TMDb signalées", R["series_vides"] == ["Série vide"] and R["sans_tmdb"] == [{"type": "série", "titre": "Série vide"}], R["sans_tmdb"])
t = C.texte(R)
verif("rapport en français : sections, racine indisponible, renvoi vers kodi-art-reparer", all(x in t for x in (
    "1. Fichiers de la station absents de Kodi : 5", "2. Fiches Kodi dont le fichier a disparu de la station : 1", "RACINE INDISPONIBLE",
    "1 adresse refusée par Kodi (espace)", "kodi-art-reparer.py --appliquer", "1 titre générique", "série vide : Série vide")), t)
verif("le rapport se sérialise (JSON)", bool(json.dumps(R, ensure_ascii=False)))
verif("titres : « Épisode 12 », « Chapter 3 », vide = génériques ; « Chapitre 7 : La confrontation » non", all(C.GENERIQUE.match(x) for x in ("Épisode 12", "Episode 4", "Chapter 3", "", "12"))
      and not C.GENERIQUE.match("Chapitre 7 : La confrontation") and C.anglais("Chapter 15: The Believer") and not C.anglais("Le petit paradis")
      and not C.anglais("Dulcinea"))
# contre-lecture-20261229 (M2) : montage AllDebrid tombé -> les fiches liées au débrideur ne sont pas jugées
os.makedirs(D + "/debrid/alldebrid"); ecrire(D + "/debrid/alldebrid/__all__/x")
MI = T + "/mountinfo"
ecrire(MI, "36 25 0:31 / /srv/autre rw - ext4 /dev/x rw\n812 30 0:77 / %s/debrid/alldebrid rw,nosuid - fuse.rclone alldebrid rw\n" % D)
verif("M2 : montage présent dans mountinfo et racine lisible = sain", montage_vrai(mountinfo=MI) == "", montage_vrai(mountinfo=MI))
ecrire(T + "/mountinfo-sans", "36 25 0:31 / /srv/autre rw - ext4 /dev/x rw\n")
verif("M2 : point de montage absent de mountinfo = « n'est pas monté » (rien n'est lu sur le dossier)",
      "n'est pas monté" in montage_vrai(mountinfo=T + "/mountinfo-sans"), montage_vrai(mountinfo=T + "/mountinfo-sans"))
t0 = time.time()
fige = montage_vrai(mountinfo=MI, delai=0.4, commande=["sleep", "30"])
verif("M2 : montage figé = sonde tuée au délai, le rapport n'attend pas", "figé" in fige and time.time() - t0 < 5, (fige, time.time() - t0))
verif("M2 : montage vide ou illisible = indisponible", "vide" in montage_vrai(mountinfo=MI, commande=["true"]) and "illisible" in montage_vrai(mountinfo=MI, commande=["false"]))
os.rename(D + "/debrid/a", D + "/a-parti")       # le montage tombe : toutes les cibles des liens disparaissent d'un coup
C.montage_debrid = lambda *a, **k: montage_vrai(mountinfo=T + "/mountinfo-sans")
R2 = C.analyser(RELEVE, PER, 0)
a2 = {x["fichier"]: x["cause"] for x in R2["absents_de_kodi"]["fichiers"]}
verif("M2 : montage tombé : la fiche liée au débrideur (Gamma) n'est PAS dite périmée ; la vraie périmée (Parti) le reste",
      [f["titre"] for f in R2["fiches_perimees"]["fiches"]] == ["Parti"], R2["fiches_perimees"])
verif("M2 : montage tombé : fiches débrideur comptées « non jugées », lien non dit mort", (R2.get("montage_debrid") or {}).get("fiches_non_jugees") == 1
      and R2["montage_debrid"]["disponible"] is False and R2["resume"]["fiches_debrid_non_jugees"] == 1
      and a2.get("Delta (2023) {tmdb-4}/Delta (2023) {tmdb-4}.mkv") == "lien AllDebrid non jugé (montage indisponible)", (R2.get("montage_debrid"), a2))
verif("M2 : le rapport le dit : « montage AllDebrid indisponible, fiches débrideur non jugées »",
      "montage AllDebrid indisponible, fiches débrideur non jugées : 1" in C.texte(R2) and "n'est pas monté" in C.texte(R2), C.texte(R2))
os.rename(D + "/a-parti", D + "/debrid/a")
C.montage_debrid = lambda *a, **k: ""
verif("M2 : montage sain : rien de « non jugé », le rapport ne parle pas du montage", R.get("montage_debrid") == {"disponible": True, "raison": "", "fiches_non_jugees": 0}
      and "montage AllDebrid" not in t)
# kodi-coherence-series-20261229 : séries en lien de dossier (Trident -> pool) et fichiers de plusieurs épisodes
pe = R["perimetres"]["series"]
verif("séries : 3 fiches sur 2 fichiers (un fichier de deux épisodes), les fichiers Kodi se comptent à part",
      pe["fiches_kodi"] == 3 and pe["fichiers_kodi"] == 2 and pe["fichiers_station"] == 4, pe)
verif("séries : la ligne du rapport dit sur combien de fichiers portent les fiches",
      "4 fichiers sur la station, 3 fiches Kodi sur 2 fichiers (1 fiche de plus pour les fichiers de plusieurs épisodes)" in t, t.split("\n")[2:6])
verif("films : autant de fiches que de fichiers, la ligne reste simple", any(l.strip().startswith("films ") and l.endswith("fiches Kodi") for l in t.split("\n")), t.split("\n")[2:6])
S2 = D + "/series2/"; POOL = D + "/pool-series/"
PER2 = [("smb://st/series2/", S2, "series2", "serie", [D + "/series2"], None)]
ecrire(S2 + "Serie B/Season 01/Serie B - S01E01 - Un.mkv")
ecrire(POOL + "Serie C/Season 01/Serie C - S01E01 - Un.mkv"); ecrire(POOL + "Serie C/Season 01/Serie C - S01E02 - Deux.mkv")
ecrire(POOL + "Serie C/Season 02/Serie C - S02E01-E02 - Double.mkv"); ecrire(POOL + "Serie C/Season 02/Serie C - S02E03 - Pas dans Kodi.mkv")
ecrire(POOL + "Serie C/Extras/coulisses.mkv")
os.symlink(POOL + "Serie C", S2 + "Serie C")                                     # série déplacée sur le pool, lien de dossier laissé à sa place
os.symlink(POOL + "Serie C", S2 + "Serie C bis")                                 # deuxième lien vers le même dossier : parcouru une seule fois
os.symlink(S2.rstrip("/"), S2 + "Serie B/Season 01/boucle")                      # boucle de liens : jamais suivie
os.symlink(POOL + "Serie Partie", S2 + "Serie Partie")                           # lien de dossier sans cible
ep = lambda i, sh, sa, e, f: {"episodeid": i, "tvshowid": sh, "season": sa, "episode": e, "title": "Titre", "label": "x", "plot": "Un résumé.", "file": "smb://st/series2/" + f}
REL2 = {"tvshows": {"tvshows": [{"tvshowid": 1, "title": "Série B"}, {"tvshowid": 2, "title": "Série C"}]}, "episodes": {"episodes": [
    ep(1, 1, 1, 1, "Serie B/Season 01/Serie B - S01E01 - Un.mkv"), ep(2, 2, 1, 1, "Serie C/Season 01/Serie C - S01E01 - Un.mkv"),
    ep(3, 2, 1, 2, "Serie C/Season 01/Serie C - S01E02 - Deux.mkv"), ep(4, 2, 2, 1, "Serie C/Season 02/Serie C - S02E01-E02 - Double.mkv"),
    ep(5, 2, 2, 2, "Serie C/Season 02/Serie C - S02E01-E02 - Double.mkv")]}}
R3 = C.analyser(REL2, PER2, 0)
p3 = R3["perimetres"]["series2"]
verif("lien de dossier : les fichiers de la série déplacée sont comptés, sous le chemin que Kodi connaît (5 fichiers, 5 fiches sur 4 fichiers)",
      p3["fichiers_station"] == 5 and p3["fiches_kodi"] == 5 and p3["fichiers_kodi"] == 4 and p3["dossiers_lies"] == 1, p3)
verif("lien de dossier : le fichier absent de Kodi y est cherché aussi ; bonus du dossier lié ignorés",
      [x["fichier"] for x in R3["absents_de_kodi"]["fichiers"]] == ["Serie C/Season 02/Serie C - S02E03 - Pas dans Kodi.mkv"], R3["absents_de_kodi"]["fichiers"])
verif("lien de dossier : aucune fiche dite périmée", R3["fiches_perimees"]["nombre"] == 0, R3["fiches_perimees"])
verif("boucle et deuxième lien vers le même dossier : non suivis, comptés", p3["dossiers_lies_non_suivis"] == 2, p3)
verif("lien de dossier sans cible : signalé, jamais « tout a disparu »", p3["liens_de_dossier_morts"] == ["Serie Partie"]
      and "lien sans cible" in C.texte(R3) and "Serie Partie" in C.texte(R3), (p3, C.texte(R3)))
verif("la ligne du rapport : station et fichiers Kodi se comparent (5 et 4, 1 absent), dossier lié annoncé",
      "5 fichiers sur la station, 5 fiches Kodi sur 4 fichiers (1 fiche de plus pour les fichiers de plusieurs épisodes) ; 1 dossier lié suivi" in C.texte(R3), C.texte(R3))
os.makedirs(D + "/debrid/alldebrid/Serie D"); ecrire(D + "/debrid/alldebrid/Serie D/Serie D - S01E01 - Un.mkv")
os.symlink(D + "/debrid/alldebrid/Serie D", S2 + "Serie D")                      # dossier lié au débrideur
n_sain = C.analyser(REL2, PER2, 0, debrid="")["perimetres"]["series2"]
n_tombe = C.analyser(REL2, PER2, 0, debrid="figé")["perimetres"]["series2"]
verif("dossier lié au débrideur : parcouru si le montage répond, jamais lu s'il ne répond pas",
      n_sain["fichiers_station"] == 6 and n_sain["dossiers_lies"] == 2 and n_tombe["fichiers_station"] == 5 and n_tombe["dossiers_lies_non_suivis"] == 3, (n_sain, n_tombe))
os.unlink(S2 + "Serie D")
os.symlink("/mnt/debrid/alldebrid/Serie D", S2 + "Serie D")                      # même lien, vu du conteneur : sans cible sur l'hôte
n_tombe = C.analyser(REL2, PER2, 0, debrid="figé")["perimetres"]["series2"]
verif("dossier lié au débrideur vu du conteneur, montage tombé : non jugé, pas dit mort",
      n_tombe["liens_de_dossier_morts"] == ["Serie Partie"] and n_tombe["dossiers_lies_non_suivis"] == 3, n_tombe)
os.unlink(S2 + "Serie D")
# relevé : gardes
k = Kodi(); lc.kodi_rpc = k
ecrire(VERROU, "autre 2026 pid 1\n")
r, s = lancer(C.relever)
verif("relevé : KODI-VERROU présent = aucune requête", r is None and k.appels == [] and "KODI-VERROU" in s, (k.appels, s))
os.unlink(VERROU)
k = Kodi(lecture=True); lc.kodi_rpc = k; r, s = lancer(C.relever)
verif("relevé : lecture en cours = bibliothèque non lue", r is None and k.lus() == [], k.appels)
k = Kodi(occupe=True); lc.kodi_rpc = k; r, s = lancer(C.relever)
verif("relevé : télécommande en main = bibliothèque non lue", r is None and k.lus() == [], k.appels)
k = Kodi(GetMovies={"movies": []}); lc.kodi_rpc = k; r, s = lancer(C.relever)
verif("relevé : box libre = quatre lectures, aucune écriture, lecture revérifiée avant chacune",
      r is not None and k.lus() == ["GetMovies", "GetTVShows", "GetSeasons", "GetEpisodes"] and k.ecrits == [] and k.appels.count("Player.GetActivePlayers") >= 5, k.appels)
ecrire(T + "/releve.json", json.dumps(RELEVE)); C.PERIMETRES = PER
k = Kodi(); lc.kodi_rpc = k
c, s = lancer(C.main, ["--simuler", "--releve", T + "/releve.json"])
verif("--simuler --releve : box jamais interrogée, rien d'écrit sur la station", c == 0 and k.appels == [] and not os.path.exists(T + "/sauvegardes/kodi-coherence"), (c, k.appels))
c, s = lancer(C.main, ["--appliquer", "--releve", T + "/releve.json"])
verif("--appliquer : rapport écrit (JSON du jour et dernier.txt), box jamais écrite", c == 0 and k.appels == [] and os.path.isfile(T + "/sauvegardes/kodi-coherence/dernier.txt")
      and any(f.endswith(".json") for f in os.listdir(T + "/sauvegardes/kodi-coherence")), s)
verif("usage : sans mode = code 2", lancer(C.main, [])[0] == 2)

# ------------------------------------------------------------------------------------------------------------------ 2. kodi-art-reparer
print("2. kodi-art-reparer.py")
FAUTE = "image://https%3a%2f%2fassets.fanart.tv%2ffanart%2fGreys%20Anatomy%20(10).jpg/"
BIB = dict(GetMovies={"movies": [{"movieid": 1, "title": "Film", "art": {"poster": img("https://x/ok.jpg"), "set.fanart": img("https://x/a b.jpg")}}]},
           GetTVShows={"tvshows": [{"tvshowid": 5, "title": "Série exemple", "art": {"poster": img("https://x/ok.jpg")}}]},
           GetSeasons={"seasons": [{"seasonid": 50, "tvshowid": 5, "season": 10, "art": {"landscape": FAUTE, "tvshow.poster": img("https://x/a b.jpg")}},
                                   {"seasonid": 51, "tvshowid": 5, "season": 11, "art": {"landscape": FAUTE}},
                                   {"seasonid": 52, "tvshowid": 5, "season": 12, "art": {"landscape": img("https://x/deja%20encodee.jpg")}}]})
JA = T + "/sauvegardes/kodi-art-reparer"


def art(mode, k, *plus):
    m = charger("scripts/kodi-art-reparer.py", mode, *plus); m.rpc = k; lc.kodi_rpc = k
    return lancer(m.main)


k = Kodi(lecture=True, **BIB); c, s = art("--simuler", k)
verif("simulation pendant une lecture : bibliothèque non lue", c == 0 and k.lus() == [] and "lecture en cours" in s, k.appels)
k = Kodi(**BIB); c, s = art("--simuler", k)
verif("simulation : 2 adresses à réparer, héritées (set., tvshow.) et déjà encodée laissées ; rien d'écrit, pas de verrou, pas de journal",
      c == 0 and "2 à réparer" in s and k.ecrits == [] and not os.path.exists(VERROU) and not os.path.exists(JA), s)
verif("saisons lues en UN appel (avant : un par série)", k.lus() == ["GetMovies", "GetTVShows", "GetSeasons"], k.lus())
k = Kodi(**BIB); c, s = art("--appliquer", k)
verif("appliquer : adresse encodée écrite par SetSeasonDetails pour les 2 saisons",
      c == 0 and k.ecrits == [("SetSeasonDetails", {"seasonid": 50, "art": {"landscape": "https://assets.fanart.tv/fanart/Greys%20Anatomy%20(10).jpg"}}),
                              ("SetSeasonDetails", {"seasonid": 51, "art": {"landscape": "https://assets.fanart.tv/fanart/Greys%20Anatomy%20(10).jpg"}})], k.ecrits)
verif("appliquer : KODI-VERROU tenu pendant chaque écriture, rendu à la fin", k.verrou_vu == [True, True] and not os.path.exists(VERROU), k.verrou_vu)
j = sorted(os.listdir(JA)) if os.path.isdir(JA) else []
verif("appliquer : valeurs d'avant journalisées", len(j) == 1 and json.load(open(JA + "/" + j[0]))[0]["avant"] == FAUTE, j)
# contre-lecture-20261229 (M3) : box au repos, lecture de la bibliothèque gardée, --retour
k = Kodi(occupe=True, **BIB); c, s = art("--appliquer", k)
verif("M3 : télécommande en main (box pas au repos) : bibliothèque non lue, rien d'écrit, reporté", c == 0 and k.lus() == [] and k.ecrits == [] and "reporté" in s
      and not os.path.exists(VERROU), (k.appels, s))
k = Kodi(GetMovies=None, GetTVShows=BIB["GetTVShows"], GetSeasons=BIB["GetSeasons"])
try:
    c, s = art("--simuler", k)
except Exception as ex:
    c, s = "exception", type(ex).__name__
verif("M3 : lecture de la bibliothèque sans résultat : report (code 0), pas d'erreur brute", c == 0 and "reporté" in s and k.ecrits == [], (c, s))
ENC = "https://assets.fanart.tv/fanart/Greys%20Anatomy%20(10).jpg"
APRES = dict(BIB, GetSeasons={"seasons": [{"seasonid": 50, "tvshowid": 5, "season": 10, "art": {"landscape": img(ENC)}},
                                         {"seasonid": 51, "tvshowid": 5, "season": 11, "art": {"landscape": img("https://x/choisie-depuis.jpg")}}]})
JR = JA + "/" + (j[0] if j else "absent.json")
k = Kodi(**APRES); c, s = art("--retour", k, JR, "--simuler")
verif("M3 --retour --simuler : dit ce qui serait remis, n'écrit rien", c == 0 and k.ecrits == [] and "1 adresse(s) à remettre" in s and "1 laissée(s)" in s, s)
ecrire(VERROU, "soiree 2026 pid 1\n"); k = Kodi(**APRES); c, s = art("--retour", k, JR)
verif("M3 --retour : KODI-VERROU d'un autre = aucune requête, verrou laissé", c == 0 and k.appels == [] and open(VERROU).read() == "soiree 2026 pid 1\n", (c, k.appels, s))
os.unlink(VERROU)
k = Kodi(lecture=True, **APRES); c, s = art("--retour", k, JR)
verif("M3 --retour : jamais pendant une lecture (bibliothèque non lue, rien d'écrit)", c == 0 and k.lus() == [] and k.ecrits == [] and "reporté" in s, (c, s))
k = Kodi(occupe=True, **APRES); c, s = art("--retour", k, JR)
verif("M3 --retour : box pas au repos = reporté", c == 0 and k.lus() == [] and k.ecrits == [] and "reporté" in s, (c, s))
k = Kodi(**APRES); c, s = art("--retour", k, JR)
verif("M3 --retour : l'adresse d'avant est remise là où la réparation tient encore ; l'adresse changée depuis est laissée",
      c == 0 and k.ecrits == [("SetSeasonDetails", {"seasonid": 50, "art": {"landscape": "https://assets.fanart.tv/fanart/Greys Anatomy (10).jpg"}})]
      and "1 adresse(s) remise(s)" in s, (c, k.ecrits, s))
verif("M3 --retour : KODI-VERROU tenu pendant l'écriture, rendu à la fin", k.verrou_vu == [True] and not os.path.exists(VERROU), k.verrou_vu)
ecrire(T + "/journal-faux.json", json.dumps([{"methode": "VideoLibrary.Clean", "seasonid": 50, "art": "landscape", "avant": "x", "apres": "y"}]))
k = Kodi(**APRES); c, s = art("--retour", k, T + "/journal-faux.json")
c2, _ = art("--retour", k, T + "/absent.json"); c3, _ = art("--retour", k)
verif("M3 --retour : journal avec une autre méthode, fichier absent, fichier non donné = code 2, aucune requête", (c, c2, c3) == (2, 2, 2) and k.appels == [], (c, c2, c3, k.appels))
ecrire(VERROU, "soiree 2026 pid 1\n"); k = Kodi(**BIB); c, s = art("--appliquer", k)
verif("verrou d'un autre : aucune requête, verrou laissé intact", c == 0 and k.appels == [] and open(VERROU).read() == "soiree 2026 pid 1\n", k.appels)
os.unlink(VERROU)
k = Kodi(apres=1, **BIB); c, s = art("--appliquer", k)
verif("lecture qui démarre après la 1re écriture : arrêt, verrou rendu", c == 0 and len(k.ecrits) == 1 and not os.path.exists(VERROU) and "la suite au prochain passage" in s, s)
shutil.rmtree(JA)
k = Kodi(GetMovies=BIB["GetMovies"], GetTVShows=BIB["GetTVShows"], GetSeasons={"seasons": []}); c, s = art("--appliquer", k)
verif("rien à réparer : ni écriture, ni verrou, ni journal", c == 0 and k.ecrits == [] and not os.path.exists(VERROU) and not os.path.exists(JA), s)

# ------------------------------------------------------------------------------------------------------------------ 3. kodi-nettoyage-cible
print("3. kodi-nettoyage-cible.py")
N = charger("scripts/kodi-nettoyage-cible.py", "--simuler")
N.log = lambda x: None
verif("noms : S01E01-E02, S01E01E02, plage S02E03-E05, épisode simple",
      N.episodes_du_nom("Naruto - S01E01-E02 - 001-002 - Titre.mkv") == {(1, 1), (1, 2)} and N.episodes_du_nom("X.S01E01E02.mkv") == {(1, 1), (1, 2)}
      and N.episodes_du_nom("X - S02E03-E05.mkv") == {(2, 3), (2, 4), (2, 5)} and N.episodes_du_nom("X - S01E10 - 2019.mkv") == {(1, 10)}
      and N.episodes_du_nom("X - S01E1.mkv") == {(1, 1)} and N.episodes_du_nom("film.mkv") == set())
dn = D + "/nettoyage/Serie/Season 01/"
ecrire(dn + "Serie - S01E01-E02 - Neuf [Bluray].mkv")
verif("fichier double remplacé : tient lieu de l'épisode 1 ET de l'épisode 2 (avant : le 2 comptait comme orphelin)",
      N.remplace("episode", dn + "Serie - S01E01-E02 - Vieux [SDTV].avi", 1, 1) and N.remplace("episode", dn + "Serie - S01E01-E02 - Vieux [SDTV].avi", 1, 2)
      and not N.remplace("episode", dn + "Serie - S01E03 - Vieux.avi", 1, 3))
N.PERIMETRES = [("smb://st/n/", D + "/nettoyage/", "pool")]
N.racine_saine = lambda n: True
BN = dict(GetMovies={"movies": []},
          GetEpisodes={"episodes": [{"episodeid": 1, "label": "1x01", "season": 1, "episode": 1, "tvshowid": 3, "file": "smb://st/n/Serie/Season 01/Serie - S01E01-E02 - Vieux [SDTV].avi"},
                                    {"episodeid": 2, "label": "1x02", "season": 1, "episode": 2, "tvshowid": 3, "file": "smb://st/n/Serie/Season 01/Serie - S01E01-E02 - Vieux [SDTV].avi"},
                                    {"episodeid": 3, "label": "1x09", "season": 1, "episode": 9, "tvshowid": 3, "file": "smb://st/n/Serie/Season 01/Serie - S01E09 - Parti.avi"}]},
          GetTVShows={"tvshows": [{"tvshowid": 3, "label": "Serie", "file": "smb://st/n/Serie/", "episode": 3},
                                  {"tvshowid": 4, "label": "Disparue", "file": "smb://st/n/Disparue/", "episode": 0},
                                  {"tvshowid": 5, "label": "Vide mais dossier présent", "file": "smb://st/n/Serie/", "episode": 0},
                                  {"tvshowid": 6, "label": "USB", "file": "/var/media/USB/Serie/", "episode": 0}]})
JN = T + "/sauvegardes/kodi-nettoyage-cible"
sorties = []; N.log = sorties.append
N.rpc = k = Kodi(**BN); N.nettoyer(False, None)
verif("simulation : rien retiré, pas de journal, série vide annoncée", k.ecrits == [] and not os.path.exists(JN) and any("à retirer série vide 4" in x for x in sorties), sorties)
verif("les 2 épisodes du fichier double sont « périmés » (hors plafond), le troisième « sans fichier »", any("2 périmée(s) (version remplacée), 1 sans fichier" in x for x in sorties), sorties)
N.rpc = k = Kodi(**BN); N.nettoyer(True, None)
verif("appliquer : 3 épisodes puis la seule série vide dont le dossier a disparu (ni celle dont le dossier existe, ni le disque USB)",
      [(n, list(p.values())[0]) for n, p in k.ecrits] == [("RemoveEpisode", 1), ("RemoveEpisode", 2), ("RemoveEpisode", 3), ("RemoveTVShow", 4)], k.ecrits)
verif("épisodes lus une seule fois (avant : une seconde lecture complète pour les séries vides)", k.lus().count("GetEpisodes") == 1, k.lus())
lignes = [json.loads(l) for l in open(JN + "/" + os.listdir(JN)[0], encoding="utf-8")] if os.path.isdir(JN) else []
verif("journal durable des retraits : 4 lignes avec titre, chemin et motif", len(lignes) == 4 and lignes[0]["motif"] == "version remplacée"
      and lignes[2]["motif"] == "fichier absent de la station" and lignes[3]["type"] == "tvshow" and all(l.get("chemin") and l.get("date") for l in lignes), lignes)
N.rpc = k = Kodi(apres=1, **BN); N.nettoyer(True, None)
verif("film lancé après 1 retrait : arrêt là, série vide non touchée", [n for n, _ in k.ecrits] == ["RemoveEpisode"], k.ecrits)

# ------------------------------------------------------------------------------------------------------------------ 4. kodi-fonds-demarrage
print("4. kodi-fonds-demarrage.py")
BF = dict(GetMovies={"movies": [{"movieid": i, "title": "F%d" % i, "genre": ["Animation"], "rating": 8, "art": {"fanart": img("https://x/f%d.jpg" % i)}} for i in range(12)]},
          GetTVShows={"tvshows": []})
G = charger("scripts/kodi-fonds-demarrage.py", "--simuler"); G.rpc = k = Kodi(**BF); G.log = lambda x: None
c, s = lancer(G.main)
verif("simulation des deux profils : films et séries lus UNE fois (avant : une fois par profil)", c == 0 and k.lus() == ["GetMovies", "GetTVShows"], k.lus())
G = charger("scripts/kodi-fonds-demarrage.py", "--simuler"); G.rpc = k = Kodi(lecture=True, **BF); G.log = lambda x: None
c, s = lancer(G.main)
verif("simulation pendant une lecture : bibliothèque non lue", c == 0 and k.lus() == [], k.appels)

# ------------------------------------------------------------------------------------------------------------------ 5. kit de la box
print("5. kit plan/am6b/kit/chaine-kodi-20261228 (préparé, pas installé)")
import subprocess
KIT = PILE + "/plan/am6b/kit"
shutil.copytree(KIT + "/plugin.video.mes.suggestions", T + "/kit/plugin.video.mes.suggestions")
r = subprocess.run(["patch", "-p1", "--no-backup-if-mismatch", "-i", KIT + "/chaine-kodi-20261228/mes-suggestions-1.3.4.patch"], cwd=T + "/kit",
                   capture_output=True, text=True)
verif("le patch s'applique au greffon du kit, sans rejet", r.returncode == 0 and r.stdout.count("patching file") == 2 and "rej" not in r.stdout, r.stdout + r.stderr)
verif("version 1.3.4 dans addon.xml ; le kit du dépôt reste en 1.3.3 (rien n'est posé)", 'version="1.3.4"' in open(T + "/kit/plugin.video.mes.suggestions/addon.xml").read()
      and 'version="1.3.3"' in open(KIT + "/plugin.video.mes.suggestions/addon.xml").read())
QUI = {"id": ""}
faux = {n: types.ModuleType(n) for n in ("xbmc", "xbmcaddon", "xbmcvfs", "xbmcgui")}
faux["xbmc"].getInfoLabel = lambda x: "Master user"
faux["xbmcvfs"].translatePath = lambda p: T + "/cache-box/"
faux["xbmcgui"].Window = lambda n: types.SimpleNamespace(getProperty=lambda k: QUI["id"] if k == "QuiRegarde.Id" else "")
sys.modules.update(faux)
import importlib.util
sp = importlib.util.spec_from_file_location("lib_suggestions", T + "/kit/plugin.video.mes.suggestions/lib.py"); L = importlib.util.module_from_spec(sp); sp.loader.exec_module(L)
import hashlib
CH = "/api/pour-toi?profil=parent&section=recommandes&limite=30"
verif("sans spectateur connu : nom de cache d'avant (le cache déjà sur la box reste valable)",
      os.path.basename(L._fichier_cache(CH)) == hashlib.sha1(CH.encode()).hexdigest()[:20] + ".json")
QUI["id"] = "parent"; L.cache_ecrire(CH, {"items": ["pour parent"]})
QUI["id"] = "camille"
verif("autre spectateur : le cache du précédent n'est pas servi", L.cache_lire(CH)[0] is None)
L.cache_ecrire(CH, {"items": ["pour camille"]})
QUI["id"] = "parent"
verif("retour au premier spectateur : il retrouve son cache", (L.cache_lire(CH)[0] or {}).get("items") == ["pour parent"])
QUI["id"] = "../../x"
verif("identifiant douteux : ignoré (nom d'avant)", os.path.basename(L._fichier_cache(CH)) == hashlib.sha1(CH.encode()).hexdigest()[:20] + ".json")

shutil.rmtree(T)
print("%d vérifications, %d échec(s)" % (OK + KO, KO)); sys.exit(1 if KO else 0)
