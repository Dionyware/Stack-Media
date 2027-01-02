#!/usr/bin/env python3
"""rangement-normalise-test.py (rangement-normalise-20261229) : essais HORS LIGNE de scripts/rangement-normalise.py, le contrôleur qui propose
un rangement normalisé sans rien déplacer. Titres INVENTÉS, dossiers temporaires et inventaires de box fabriqués ; aucun disque de la
médiathèque n'est lu, aucun réseau. Couvre : noms interdits en NTFS/exFAT, éditions, films en plusieurs parties, numérotation absolue des
animés, spéciaux, disque de box toléré, plage horaire, et les garde-fous (aucune écriture dans la racine, lien jamais suivi, pas de mode
d'écriture, cases toutes décochées).
usage : python3 -I scripts/tests/rangement-normalise-test.py    (code 0 = vert)"""
import importlib.util, json, os, subprocess, sys, tempfile

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
SCRIPT = PILE + "/scripts/rangement-normalise.py"
spec = importlib.util.spec_from_file_location("rangement_normalise", SCRIPT)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
N, ECHECS = [0], []


def verifier(nom, ok, detail=""):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  [%s]" % detail))
    if not ok:
        ECHECS.append(nom)


def lancer(args, heure="10:00"):
    env = dict(os.environ, RANGEMENT_HEURE=heure)
    r = subprocess.run([sys.executable, "-I", SCRIPT] + args, capture_output=True, text=True, timeout=120, env=env)
    return r.returncode, r.stdout + r.stderr


def elements(sortie):
    rap = json.load(open(os.path.join(sortie, "PROPOSITIONS.json"), encoding="utf-8"))
    return rap, {e["ancien"]: e for d in rap["disques"] for e in d["elements"]}


def instantane(racine):
    out = []
    for d, ds, fs in os.walk(racine, followlinks=False):
        for x in ds + fs:
            p = os.path.join(d, x)
            st = os.lstat(p)
            out.append((p, st.st_size, st.st_mtime_ns, os.path.islink(p)))
    return sorted(out)


G = 1_000_000_000

# ------------------------------------------------------------------------------------------------------------------ fonctions pures
verifier("NTFS : deux-points, point d'interrogation, guillemets, barre -> remplacés",
         R.nom_sur('Mission: Minuit? "Le retour" / 2') == "Mission - Minuit Le retour - 2", R.nom_sur('Mission: Minuit? "Le retour" / 2'))
verifier("NTFS : nom réservé de Windows suffixé (« NUL.mkv », « com1 »)", R.nom_sur("NUL.mkv") == "NUL_.mkv" and R.nom_sur("com1") == "com1_")
verifier("NTFS : point et espace finaux retirés", R.nom_sur("Le Dernier Phare. ") == "Le Dernier Phare")
verifier("NTFS : défauts nommés (caractère, nom réservé, point final, substitut SMB)",
         R.defauts_nom("A:B") and R.defauts_nom("AUX.srt") and R.defauts_nom("Saison 6.") and R.defauts_nom("Saison 6\uf028")
         and not R.defauts_nom("La Cité des Lanternes (2016)"))
verifier("longueur : composante de plus de 255 caractères signalée", any("255" in x for x in R.defauts_nom("a" * 256)))
verifier("édition lue : IMAX, version longue, director's cut, marque {edition-X}",
         R.edition_de("Orbite Basse 2021 IMAX 2160p") == "IMAX" and R.edition_de("Le Fort Version Longue") == "Extended"
         and R.edition_de("Le Fort Directors Cut") == "Directors Cut" and R.edition_de("X (2001) {edition-Final Cut}") == "Final Cut"
         and R.edition_de("Le Maximum (2003)") is None)
verifier("année sûre seulement entre parenthèses ; « … 1984 » nu reste douteux",
         R.lire_film("Le Phare (1999)") == ("Le Phare", 1999, True) and R.lire_film("Le Rêve 1984") == ("Le Rêve", 1984, False)
         and R.lire_film("Le Rêve 2099 (2021)")[:2] == ("Le Rêve 2099", 2021) and R.lire_film("Sans Annee") is None)
verifier("pile de Kodi : cd1/part2 oui, « Captain » non", R.pile_de("Le Phare (1999) cd1") and R.pile_de("Le Phare part2")
         and not R.pile_de("Captain Brume (2010) [x264]"))
verifier("épisode : SxxEyy, double épisode, 1x02", R.lire_episode("Serie (2001) - S01E02-E03 - Titre")[:2] == (1, [2, 3])
         and R.lire_episode("serie.1x02.titre")[:2] == (1, [2]) and R.lire_episode("Film 1920x1080") is None)
verifier("numérotation absolue : « Titre - 127 », « [Grp] Titre - 0127 [1080p] »", R.numero_seul("Kitsune no Michi - 127")
         and R.numero_seul("[Grp] Kitsune no Michi - 0127 [1080p]") and not R.numero_seul("Le Phare 2019 1080p x264"))
verifier("dossier de saison : « Season NN », « Specials » pour la saison 0", R.nom_saison(3) == "Season 03" and R.nom_saison(0) == "Specials"
         and R.saison_du_dossier("Saison 1") == 1 and R.saison_du_dossier("Serie Season 2 720p") == 2 and R.saison_du_dossier("Specials") == 0)

# ------------------------------------------------------------------------------------------------------------------ plage horaire
with tempfile.TemporaryDirectory() as t:
    os.makedirs(t + "/Films")
    for h in ("02:30", "03:40", "04:45"):
        c, out = lancer(["--racine", t + "/Films", "--simuler", "--sortie", t + "/sortie"], heure=h)
        verifier("plage horaire : refus à %s (code 4, rien écrit)" % h, c == 4 and not os.path.exists(t + "/sortie"), "%s %s" % (c, out))
    for h in ("02:29", "04:46"):
        c, out = lancer(["--racine", t + "/Films", "--simuler", "--sortie", t + "/sortie"], heure=h)
        verifier("plage horaire : accepté à %s" % h, c == 0, "%s %s" % (c, out))

# ------------------------------------------------------------------------------------------------------------------ disque fabriqué
with tempfile.TemporaryDirectory() as t:
    F, S = t + "/disque/Films", t + "/disque/Séries"
    fichiers = {
        F + "/La Cité des Lanternes (2016)/La Cité des Lanternes (2016) [Bluray-1080p][x264].mkv": 10,
        F + "/La Cité des Lanternes (2016)/La Cité des Lanternes (2016) [Bluray-1080p][x264].nfo": 1,
        F + "/La Cité des Lanternes (2016)/La Cité des Lanternes (2016) [Bluray-1080p][x264].fr.srt": 1,
        F + "/La Cité des Lanternes (2016)/poster.jpg": 1,
        F + "/La Cité des Lanternes (2016)/fanart.jpg": 1,
        F + "/Orbite Basse (2021) {tmdb-999001} - Version IMAX/Orbite Basse (2021) {tmdb-999001} {edition-IMAX} [WEBDL-2160p].mkv": 10,
        F + "/Orbite Basse (2021) {tmdb-999001}/Orbite Basse (2021) {tmdb-999001} [Remux-2160p].mkv": 10,
        F + "/Tri/Le Fort des Brumes (1987) Version Longue.avi": 10,
        F + "/Tri/Minuit: Le Retour (2004).mkv": 10,
        F + "/Les Ombres du Port (1958)/Les Ombres du Port (1958) cd1.avi": 5,
        F + "/Les Ombres du Port (1958)/Les Ombres du Port (1958) cd2.avi": 5,
        F + "/Mission Nocturne (1999)/Mission Nocturne Partie 1.avi": 5,
        F + "/Mission Nocturne (1999)/Mission Nocturne Partie 2.avi": 5,
        F + "/Le Rêve 1984.mkv": 10,
        F + "/Le Phare (1999)/AUX.mkv": 10,
        S + "/Le Bureau des Comètes (2019) {tvdb-900001}/tvshow.nfo": 1,
        S + "/Le Bureau des Comètes (2019) {tvdb-900001}/Season 01/Le Bureau des Comètes (2019) - S01E01 - Pilote [WEBDL-1080p].mkv": 10,
        S + "/Le Bureau des Comètes (2019) {tvdb-900001}/Season 01/Le Bureau des Comètes (2019) - S01E01 - Pilote [WEBDL-1080p].fr.srt": 1,
        S + "/Le Bureau des Comètes (2019) {tvdb-900001}/Saison 0/Le Bureau des Comètes (2019) - S00E01 - Coulisses.mkv": 10,
        S + "/Le Bureau des Comètes (2019) {tvdb-900001}/Specials/Le Bureau des Comètes (2019) - S00E02 - Bêtisier.mkv": 10,
        S + "/Le Bureau des Comètes (2019) {tvdb-900001}/Season 01/Le Bureau des Comètes (2019) - S00E03 - Égaré.mkv": 10,
        S + "/Brume sur Valcourt/Saison 2/Brume.sur.Valcourt.S02E05.1080p.WEB.x264-FAUX.mkv": 10,
        S + "/Brume sur Valcourt/Season 01/Brume sur Valcourt (2011) - S01E01 - Debut.mkv": 10,
        S + "/Kitsune no Michi (2020)/Season 01/[Grp] Kitsune no Michi - 0127 [1080p].mkv": 10,
        S + "/Kitsune no Michi (2020)/Season 01/Kitsune no Michi (2020) - S01E05 - 005 - Le Renard.mkv": 10,
    }
    for p, n in fichiers.items():
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"x" * n)
    os.makedirs(F + "/Lien Distant (2010)")
    os.symlink("/mnt/debrid/alldebrid/__all__/inexistant/Lien.Distant.2010.mkv", F + "/Lien Distant (2010)/Lien Distant (2010).mkv")
    os.symlink("/mnt/debrid/alldebrid/__all__/dossier-inexistant", F + "/Dossier Lie (2011)")
    avant = instantane(t + "/disque")
    sortie = t + "/sortie"
    c, out = lancer(["--racine", F, "--racine", S, "--simuler", "--sortie", sortie])
    verifier("simulation du disque fabriqué : code 0", c == 0, out)
    verifier("AUCUNE écriture dans la racine contrôlée (noms, tailles, dates, liens identiques)", instantane(t + "/disque") == avant)
    rap, E = elements(sortie)
    g = lambda rel: E.get(rel) or {}
    verifier("film à la règle : conforme, fiche complète", g("La Cité des Lanternes (2016)/La Cité des Lanternes (2016) [Bluray-1080p][x264].mkv")
             .get("classe") == "conforme" and not g("La Cité des Lanternes (2016)/La Cité des Lanternes (2016) [Bluray-1080p][x264].mkv")["fiche_a_ecrire"])
    e = g("Orbite Basse (2021) {tmdb-999001} - Version IMAX/Orbite Basse (2021) {tmdb-999001} {edition-IMAX} [WEBDL-2160p].mkv")
    verifier("édition : dossier « - Version IMAX » (garder-les-deux) et {edition-IMAX} conformes", e.get("classe") == "conforme", e)
    verifier("édition : la version IMAX n'est pas un doublon du film principal", not rap["doublons"]["films"], rap["doublons"])
    e = g("Tri/Le Fort des Brumes (1987) Version Longue.avi")
    verifier("édition lue dans le nom : proposée en {edition-Extended}, sortie du dossier de tri",
             e.get("classe") == "renommable" and e.get("nouveau") == "Le Fort des Brumes (1987)/Le Fort des Brumes (1987) {edition-Extended}.avi", e)
    e = g("Tri/Minuit: Le Retour (2004).mkv")
    verifier("NTFS : « Minuit: Le Retour » signalé et proposé « Minuit - Le Retour (2004) »",
             e.get("nouveau") == "Minuit - Le Retour (2004)/Minuit - Le Retour (2004).mkv" and e.get("classe") == "renommable", e)
    e = g("Le Phare (1999)/AUX.mkv")
    verifier("NTFS : nom réservé « AUX.mkv » -> renommable au nom du dossier", e.get("classe") == "renommable"
             and e.get("nouveau") == "Le Phare (1999)/Le Phare (1999).mkv", e)
    verifier("plusieurs parties empilées par Kodi (cd1/cd2) : conformes",
             g("Les Ombres du Port (1958)/Les Ombres du Port (1958) cd1.avi").get("classe") == "conforme"
             and g("Les Ombres du Port (1958)/Les Ombres du Port (1958) cd2.avi").get("classe") == "conforme")
    e1, e2 = g("Mission Nocturne (1999)/Mission Nocturne Partie 1.avi"), g("Mission Nocturne (1999)/Mission Nocturne Partie 2.avi")
    verifier("« Partie 1/2 » que Kodi n'empile pas : ambigu, proposition cd1/cd2 à cocher",
             e1.get("classe") == "ambigu" and e1.get("nouveau", "").endswith("Mission Nocturne (1999) cd1.avi")
             and e2.get("nouveau", "").endswith("Mission Nocturne (1999) cd2.avi"), (e1, e2))
    e = g("Le Rêve 1984.mkv")
    verifier("année nue en fin de nom : ambigu (peut faire partie du titre)", e.get("classe") == "ambigu" and e.get("nouveau"), e)
    e = g("Lien Distant (2010)/Lien Distant (2010).mkv")
    verifier("lien vers /mnt/debrid : jamais suivi, jugé sur son nom", e.get("lien") == "débrideur (non suivi)" and e.get("classe") == "conforme", e)
    verifier("dossier lié : jamais parcouru", not any(k.startswith("Dossier Lie") for k in E))
    e = g("Le Bureau des Comètes (2019) {tvdb-900001}")
    verifier("série à la règle avec {tvdb-N} : conforme", e.get("classe") == "conforme", e)
    e = g("Le Bureau des Comètes (2019) {tvdb-900001}/Saison 0")
    verifier("spéciaux : « Saison 0 » -> « Specials »… qui existe déjà : ambigu (fusion)", e.get("classe") == "ambigu" and "existe déjà" in e.get("raison", "")
             and e.get("nouveau", "").endswith("/Specials"), e)
    verifier("spéciaux : S00E02 dans Specials conforme",
             g("Le Bureau des Comètes (2019) {tvdb-900001}/Specials/Le Bureau des Comètes (2019) - S00E02 - Bêtisier.mkv").get("classe") == "conforme")
    e = g("Le Bureau des Comètes (2019) {tvdb-900001}/Season 01/Le Bureau des Comètes (2019) - S00E03 - Égaré.mkv")
    verifier("spécial rangé dans « Season 01 » : ambigu", e.get("classe") == "ambigu", e)
    e = g("Brume sur Valcourt")
    verifier("série sans année : renommable d'après ses épisodes", e.get("classe") == "renommable" and e.get("nouveau") == "Brume sur Valcourt (2011)", e)
    e = g("Brume sur Valcourt/Saison 2/Brume.sur.Valcourt.S02E05.1080p.WEB.x264-FAUX.mkv")
    verifier("épisode en nom de version : renommable « Titre (Année) - S02E05 » dans « Season 02 »",
             e.get("classe") == "renommable" and e.get("nouveau") == "Brume sur Valcourt/Season 02/Brume sur Valcourt (2011) - S02E05.mkv", e)
    e = g("Kitsune no Michi (2020)/Season 01/[Grp] Kitsune no Michi - 0127 [1080p].mkv")
    verifier("animé en numérotation absolue : ambigu, jamais deviné (pas de nouveau nom)", e.get("classe") == "ambigu" and not e.get("nouveau"), e)
    verifier("animé au format de Sonarr (S01E05 - 005) : conforme",
             g("Kitsune no Michi (2020)/Season 01/Kitsune no Michi (2020) - S01E05 - 005 - Le Renard.mkv").get("classe") == "conforme")
    verifier("dossier de saison : la règle dit « Season NN »", rap["dossier_saison"] == "Season NN")
    choix = open(sortie + "/CHOIX.md", encoding="utf-8").read()
    verifier("CHOIX.md : des cases, toutes décochées", "- [ ] " in choix and not any(l.lstrip().lower().startswith("- [x]") for l in choix.splitlines()))
    verifier("PROPOSITIONS.json : ancien, nouveau, raison, fiche à écrire pour chaque élément",
             all(set(("ancien", "nouveau", "raison", "fiche_a_ecrire", "classe")) <= set(x) for x in E.values()))
    c, out = lancer(["--racine", F, "--simuler", "--sortie", F + "/sortie"])
    verifier("--sortie dans la racine contrôlée : refusé (code 2)", c == 2 and not os.path.exists(F + "/sortie"), out)
    c, out = lancer(["--racine", F, "--appliquer"])
    verifier("--appliquer : refusé, aucun mode d'écriture (code 2)", c == 2 and "AUCUN mode" in out, out)
    c, out = lancer(["--racine", F + "/Dossier Lie (2011)", "--simuler", "--sortie", t + "/s2"])
    verifier("--racine qui est un lien : refusé", c == 2, out)
    verifier("toujours aucune écriture dans la racine", instantane(t + "/disque") == avant)

# ------------------------------------------------------------------------------------------------------------------ disques de box
with tempfile.TemporaryDirectory() as t:
    inv = {"version": 1, "disques": [
        {"nom": "BOX-01", "uuid": "FAUX0001", "systeme": "ntfs", "fichiers": [
            {"chemin": "Les Gardiens du Phare/Season 01/Les Gardiens du Phare (2014) - S01E01 - Un.mkv", "taille": G},
            {"chemin": "Les Gardiens du Phare/Saison 2/Gardiens.S02E01.mkv", "taille": G},
            {"chemin": "Kitsune no Michi/Kitsune no Michi - 001.mkv", "taille": G},
            {"chemin": "Kitsune no Michi/Kitsune no Michi - 002.mkv", "taille": G},
            {"chemin": "Le Grand Voyage du Hibou (2009).mkv", "taille": G},
            {"chemin": "found.000/file0000.chk", "taille": 1}]},
        {"nom": "Disque Sans Nom", "uuid": "FAUX0002", "systeme": "exfat", "fichiers": [
            {"chemin": "Films/Orbite Basse (2021)/Orbite Basse (2021).mkv", "taille": G},
            {"chemin": "Films/Minuit? (2004).mkv", "taille": G},
            {"chemin": "Films/Le Phare (1999) {tmdb-900101}/Le Phare (1999) {tmdb-900101}.mkv", "taille": G},
            {"chemin": "Films/Le Phare (1999) {tmdb-900102}/Le Phare (1999) {tmdb-900102}.mkv", "taille": G},
            {"chemin": "Films/LA CITÉ DES LANTERNES (2016)/LA CITÉ DES LANTERNES (2016).nfo", "taille": 1},
            {"chemin": "Films/La Cité des Lanternes (2016).mkv", "taille": G},
            {"chemin": "Les Gardiens du Phare/Season 03/Les Gardiens du Phare (2014) - S03E01 - Trois.mkv", "taille": G}]}]}
    json.dump(inv, open(t + "/inv.json", "w"), ensure_ascii=False)
    c, out = lancer(["--liste", t + "/inv.json", "--sortie", t + "/s"])
    verifier("inventaire de box : code 0", c == 0, out)
    rap, E = elements(t + "/s")
    d1 = [d for d in rap["disques"] if d["nom"] == "BOX-01"][0]
    verifier("box, disque actuel : séries à la racine tolérées, AUCUNE proposition de déplacement",
             E["Les Gardiens du Phare"]["classe"] == "tolere" and E["Kitsune no Michi"]["classe"] == "tolere"
             and not any(e["nouveau"] for e in d1["elements"]), d1["elements"])
    verifier("box : épisodes d'une série tolérée non listés un par un", not any(k.startswith("Les Gardiens du Phare/") for k in E))
    verifier("box : film isolé sur une source racine typée séries -> ambigu sans déplacement",
             E["Le Grand Voyage du Hibou (2009).mkv"]["classe"] == "ambigu" and not E["Le Grand Voyage du Hibou (2009).mkv"]["nouveau"])
    verifier("box : found.000 ignoré", not any("found.000" in k for k in E))
    d2 = [d for d in rap["disques"] if d["nom"] == "Disque Sans Nom"][0]
    verifier("box : racine séries + Films/ sur le même disque -> limite notée (à éprouver par la box)", any("éprouver" in n for n in d2["notes"]), d2["notes"])
    verifier("box : nom de disque hors BOX-NN signalé, sans effet sur la règle", any("BOX-NN" in n for n in d2["notes"])
             and not any("BOX-NN" in n for n in d1["notes"]))
    verifier("box : Films/ de ce disque contrôlé selon la règle (« Minuit? » proposé sans « ? »)",
             E["Films/Minuit? (2004).mkv"]["nouveau"] == "Films/Minuit (2004)/Minuit (2004).mkv", E["Films/Minuit? (2004).mkv"])
    verifier("box : deux films homonymes départagés par {tmdb-N} : conformes, pas des doublons",
             E["Films/Le Phare (1999) {tmdb-900101}/Le Phare (1999) {tmdb-900101}.mkv"]["classe"] == "conforme"
             and E["Films/Le Phare (1999) {tmdb-900102}/Le Phare (1999) {tmdb-900102}.mkv"]["classe"] == "conforme"
             and not rap["doublons"]["films"], rap["doublons"])
    e = E["Films/La Cité des Lanternes (2016).mkv"]
    verifier("box : dossier cible déjà là avec une autre casse -> ambigu (comparaison sans la casse)",
             e["classe"] == "ambigu" and "casse" in e["raison"], e)
    json.dump({"version": 1, "disques": [{"nom": "BOX-03", "fichiers": [{"chemin": "/etc/passwd", "taille": 1}]}]}, open(t + "/mauvais.json", "w"))
    c, out = lancer(["--liste", t + "/mauvais.json", "--sortie", t + "/s3"])
    verifier("box : chemin absolu dans l'inventaire refusé (code 2)", c == 2, out)
    json.dump({"version": 2, "disques": []}, open(t + "/v2.json", "w"))
    c, out = lancer(["--liste", t + "/v2.json", "--sortie", t + "/s4"])
    verifier("box : format autre que la version 1 refusé (code 2)", c == 2, out)

# ------------------------------------------------------------------------------------------------------------------ liens entre disques
with tempfile.TemporaryDirectory() as t:
    A, B = t + "/a/Séries", t + "/b/pool"
    ep = B + "/series-liees/Echo Lointain/Season 01/Echo Lointain (2012) - S01E01 - Un.mkv"
    os.makedirs(os.path.dirname(ep))
    open(ep, "w").close()
    os.makedirs(A)
    os.symlink("/data/pool/series-liees/Echo Lointain", A + "/Echo Lointain")
    os.makedirs(t + "/b/pool/tv")
    perso = t + "/a/Films/Divers/2019-07-14 18.30.12 Fete.mp4"
    os.makedirs(os.path.dirname(perso))
    open(perso, "w").close()
    c, out = lancer(["--racine", A, "--racine", B + "/series-liees", "--type", "series", "--racine", t + "/a/Films", "--sortie", t + "/s"])
    rap, E = elements(t + "/s")
    e = E.get("Echo Lointain") or {}
    verifier("dossier visé par un lien d'un autre disque : ambigu, jamais renommé seul", c == 0 and e.get("classe") == "ambigu"
             and e.get("lien_entrant"), (c, out, e))
    verifier("vidéo personnelle datée : tolérée, aucune fiche proposée", (E.get("Divers/2019-07-14 18.30.12 Fete.mp4") or {}).get("classe") == "tolere")

print("=> %d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
