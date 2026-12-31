#!/usr/bin/env python3
"""Essais HORS LIGNE de scripts/qualite/trident-identifier.py (trident-identifier-20261228) : --simuler, --appliquer, --retour.

Faux Trident dans un dossier temporaire, faux relevé Kodi (--releve), fausse base de fiches et fausses durées (TRIDENT_ID_FAUX) : ni la
box, ni Radarr, ni TMDb, ni docker, ni le vrai Trident ne sont touchés. La fausse base de fiches note chaque terme reçu (faux.json.demandes) :
sans liste validée, zéro demande ; avec A-VALIDER.txt coché et --chercher-valides, seuls les titres cochés partent, et une ligne cochée qui
ressemble à un enregistrement personnel (ou un bonus, une série, une clé inconnue, un titre retouché) est refusée. Vérifie surtout ce qui ne doit JAMAIS arriver : un dossier privé
listé, un enregistrement personnel envoyé à la base de fiches, un .nfo écrit sans coche ou pour une ligne qui n'est pas au rapport, un .nfo
remplacé, un fichier média modifié, un --retour qui retire autre chose que ce que l'outil a écrit.
trident-identifier-97-20261229 : plusieurs propositions par fichier (ENRICHISSEMENT.json), fiche locale complète et sans adresse, pile CD1/CD2
(un seul .nfo, sur la première partie), deux coches pour un même fichier refusées, titre corrigé soumis à la même liste validée, dossiers de
genre exclus du scan de Kodi signalés ; rien n'est jamais renommé."""
import hashlib, importlib.util, json, os, shutil, subprocess, sys, tempfile
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(ICI, "..", "qualite", "trident-identifier.py"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else "  [%s]" % str(detail)[:900]))
    OK, KO = OK + bool(cond), KO + (not cond)


TMP = tempfile.mkdtemp(prefix="trident-identifier-test-")
FILMS, SERIES = TMP + "/trident/Films", TMP + "/trident/Séries"
SORTIE, SAUV, FAUX, RELEVE = TMP + "/plan", TMP + "/sauv", TMP + "/faux.json", TMP + "/releve.json"
ENV = dict(os.environ, TRIDENT_ID_FILMS=FILMS, TRIDENT_ID_SERIES=SERIES, TRIDENT_ID_MONTAGE="", TRIDENT_ID_SORTIE=SORTIE,
           TRIDENT_ID_SAUVEGARDES=SAUV, TRIDENT_ID_FAUX=FAUX, TRIDENT_ID_PAUSE_S="0", TRIDENT_ID_ENRICHI=TMP + "/plan/ENRICHISSEMENT.json",
           TRIDENT_ID_RADARR="http://127.0.0.1:9/nulle-part", KIT_STATION_IP="10.0.0.10")
SMB = "smb://10.0.0.10/trident/"


def f(chemin, contenu=b"video"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "wb") as h:
        h.write(contenu if isinstance(contenu, bytes) else contenu.encode())


def lancer(*args):
    r = subprocess.run([sys.executable, SCRIPT] + list(args), env=ENV, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def etat_medias():
    out = {}
    for racine in (FILMS, SERIES):
        for r, _, fs in os.walk(racine):
            for n in fs:
                if not n.endswith(".nfo"):
                    p = os.path.join(r, n)
                    with open(p, "rb") as h:
                        out[p] = (hashlib.sha256(h.read()).hexdigest(), os.stat(p).st_mtime_ns)
    return out


def fiche(titre, an, tmdb, duree, alt=(), imdb=None):
    return {"title": titre, "originalTitle": titre, "year": an, "tmdbId": tmdb, "imdbId": imdb, "runtime": duree,
            "alternateTitles": [{"title": a} for a in alt]}


# ------------------------------------------------------------------------------------------------------------------------ faux Trident
f(FILMS + "/Tri/Inception (2010).avi", b"a" * 11)                                       # sûr : titre + année
f(FILMS + "/Tri/Mon.Film.Rare.2015.MULTi.1080p.BluRay.x264.mkv", b"b" * 12)             # sûr : nom « de sortie »
f(FILMS + "/Animation/Princesse Mononoke.mkv", b"c" * 13)                               # sûr : un seul film, durée concordante
f(FILMS + "/Animation/Sans Duree.mkv", b"d" * 14)                                       # probable : un seul film, durée inconnue
f(FILMS + "/01 - Disney/Tarzan.avi", b"e" * 15)                                         # inconnu : deux films, durée muette
f(FILMS + "/Tri/Le Voyage d'Arlot.mkv", b"f" * 16)                                         # probable : titre approchant
f(FILMS + "/Tri/Deja La (2012).avi", b"g" * 17)                                         # doublon d'un film déjà dans Kodi
f(FILMS + "/Tri/Avec Fiche (2011).avi", b"h" * 18); f(FILMS + "/Tri/Avec Fiche (2011).nfo", "<movie><title>ancienne fiche</title></movie>")
f(FILMS + "/Documentaires/Ballet Rien Du Tout.mp4", b"i" * 19)                          # inconnu
f(FILMS + "/Documentaires/Gisele CD01.avi", b"j" * 20); f(FILMS + "/Documentaires/Gisele CD02.avi", b"k" * 21)
f(FILMS + "/Documentaires/Fête/2001-02-03 10.00.00 Spectacle Prenom ecole.avi", b"l" * 22)   # personnel : jamais demandé
f(FILMS + "/Action/Coffret/BONUS/JB21. Casino Royale [BONUS][1080p].mkv", b"m" * 23)
f(FILMS + "/Tri/Extrait Court.mkv", b"n" * 24)                                          # exact mais 10 min pour 120
f(FILMS + "/Connu (2000) {tmdb-900}/Connu (2000) {tmdb-900}.mkv", b"o" * 25)            # dans Kodi : hors sujet
f(FILMS + "/Dossier privé 1/Secret (1999).mkv", b"p" * 26)                        # privé : jamais listé
f(FILMS + "/Tri/Coffre-prive/Cache (1998).mkv", b"q" * 27)
f(FILMS + "/Tri/.cache/Invisible (1997).mkv", b"r" * 28)
f(SERIES + "/Ma Série/Episode 5 - Titre.mkv", b"s" * 29)
f(SERIES + "/Ma Série/Ma Série Bonus 1.mkv", b"t" * 30)
f(SERIES + "/Ma Série/Saison 1/Ma Série S01 E25.avi", b"u" * 31)
f(SERIES + "/Ma Série/Saison 1/Ma Série S01E01.mkv", b"v" * 32)                         # dans Kodi
json.dump({"movies": {"movies": [
    {"file": SMB + "films/Connu (2000) {tmdb-900}/Connu (2000) {tmdb-900}.mkv", "title": "Connu", "uniqueid": {"tmdb": "900"}},
    {"file": SMB + "films/Deja La (2012) {tmdb-700}/Deja La (2012) {tmdb-700}.mkv", "title": "Déjà là", "uniqueid": {"tmdb": "700"}}]},
    "tvshows": {"tvshows": [{"tvshowid": 1, "title": "Ma Série", "file": SMB + "series/Ma Série/", "uniqueid": {"tmdb": "555"}}]},
    "seasons": {"seasons": []},
    "episodes": {"episodes": [{"file": SMB + "series/Ma Série/Saison 1/Ma Série S01E01.mkv", "tvshowid": 1, "season": 1, "episode": 1, "title": "Un"}]}},
    open(RELEVE, "w"), ensure_ascii=False)
json.dump({"fiches": {
    "Inception 2010": [fiche("Inception", 2010, 27205, 148, imdb="tt1375666"), fiche("Inception: The Cobol Job", 2010, 64956, 15)],
    "Mon Film Rare 2015": [fiche("Mon film rare", 2015, 4242, 100)],
    "Princesse Mononoke": [fiche("Princess Mononoke", 1997, 128, 134, alt=["Princesse Mononoké"])],
    "Sans Duree": [fiche("Sans durée", 2001, 301, 0)],
    "Tarzan": [fiche("Tarzan", 1999, 37135, 88), fiche("Tarzan", 2013, 203739, 94)],
    "Le Voyage d'Arlot": [fiche("The Good Dinosaur", 2015, 105864, 93, alt=["Le Voyage d'Arlo"])],
    "Deja La 2012": [fiche("Déjà là", 2012, 700, 90)],
    "Avec Fiche 2011": [fiche("Avec fiche", 2011, 800, 81)],
    "Gisele": [fiche("Gisèle", 1996, 600, 110)],
    "Extrait Court": [fiche("Extrait court", 2005, 650, 120)]},
    "durees": {"Tri/Inception (2010).avi": 148 * 60, "Animation/Princesse Mononoke.mkv": 133 * 60, "01 - Disney/Tarzan.avi": 30 * 60,
               "Tri/Extrait Court.mkv": 600, "Documentaires/Ballet Rien Du Tout.mp4": 5400}},
    open(FAUX, "w"), ensure_ascii=False)

try:
    # ---------------------------------------------------------------------------------------------------------------- analyseur de noms
    s = importlib.util.spec_from_file_location("ti", SCRIPT)
    ti = importlib.util.module_from_spec(s)
    s.loader.exec_module(ti)
    for nom, titre, an in (("Tri/La main dans le sac (2011).avi", "La main dans le sac", 2011),
                           ("Tri/Robin des Bois (France) (2010).avi", "Robin des Bois", 2010),
                           ("Tri/Marvel.Studios.26.Shang.Chi.and.the.Legend.of.the.Ten.Rings.2021.MULTi.BLURAY.REMUX.mkv", "Shang Chi and the Legend of the Ten Rings", 2021),
                           ("Documentaires/France 2 - Les Enfants du paradis .m2ts", "Les Enfants du paradis", None),
                           ("Romantique/2000/Une Aventure d'un soir Dbdrip.mkv", "Une Aventure d'un soir", None),
                           ("Action/2010/First Man 2018.mkv", "First Man", 2018),
                           ("Animation/2010/Tex Avery Integral CD1 French.avi.mp4", "Tex Avery", None)):
        n = ti.analyser_nom(nom)
        verifier("nom : %s" % os.path.basename(nom)[:50], (n["titre"], n["annee"]) == (titre, an), n)
    verifier("nom : partie lue (CD1, Partie 2, 3-6)", [ti.analyser_nom(x)["partie"] for x in ("a/X CD01.avi", "a/X Partie 2.mp4", "a/X.3-6.TvRip.mkv", "a/X.mkv")] == [1, 2, 3, None])
    verifier("nom : enregistrement personnel reconnu", ti.analyser_nom("Documentaires/2001-02-03 10.00.00 truc.avi")["perso"] and ti.analyser_nom("a/Spectacle X.avi")["perso"]
             and not ti.analyser_nom("Tri/Inception (2010).avi")["perso"])
    verifier("privé : noms reconnus", all(ti.chemin_prive(x) for x in ("Dossier privé 1/a", "x/Dossier privé 2/a", "Dossier privé 3/a", "a/.cache-privee-essai/b", "a/Private/b"))
             and not ti.chemin_prive("Tri/Inception (2010).avi") and not ti.chemin_prive("Action/Coffret Bond/BONUS/x.mkv"))
    verifier("durée : concordance", ti.duree_concorde(148 * 60, 148) is True and ti.duree_concorde(600, 120) is False and ti.duree_concorde(None, 120) is None)

    # ------------------------------------------------------------------------------------------------------------------------ --simuler
    avant = etat_medias()
    VALIDER = SORTIE + "/A-VALIDER.txt"
    recues = lambda: open(FAUX + ".demandes").read().splitlines() if os.path.exists(FAUX + ".demandes") else []
    cases = lambda t: [l for l in t.splitlines() if l.startswith("- [")]
    # 1) sans liste validée : relevé local seulement, ZÉRO demande
    code, sortie = lancer("--releve", RELEVE)                                           # sans mode : --simuler par défaut
    av = open(VALIDER).read() if os.path.exists(VALIDER) else ""
    P0 = {L["fichier"]: L for L in json.load(open(SORTIE + "/PROPOSITIONS.json"))["lignes"]}
    verifier("sans liste : code 0 et ZÉRO demande à la base de fiches", code == 0 and recues() == [] and "AUCUNE demande envoyée" in sortie and "0 demande(s)" in sortie, sortie)
    verifier("sans liste : A-VALIDER.txt écrit, 12 titres candidats, aucun coché", len(cases(av)) == 12 and all(l.startswith("- [ ] ") for l in cases(av)), av)
    verifier("sans liste : ni personnel, ni bonus, ni série, ni privé parmi les candidats",
             not any(m in av for m in ("Prenom", "Spectacle", "Casino", "Episode", "Ma Série", "Secret", "Cache (1998)", "Invisible", "Privés", "Coffre-prive")), av)
    verifier("sans liste : rien d'identifié, c'est dit, rien de cochable", all(L["confiance"] != "sûr" and L["action"] == "laisser" for L in P0.values())
             and "non cherché" in P0["Tri/Inception (2010).avi"]["raison"] and "- [" not in open(SORTIE + "/CHOIX.md").read())
    code, sortie = lancer("--chercher-valides", "--releve", RELEVE)
    verifier("option seule, rien de coché : toujours zéro demande", code == 0 and recues() == [], sortie)
    # 2) deux titres cochés, et des coches qui ne doivent jamais partir (personnel, bonus, série, clé inconnue, titre retouché)
    cle0 = lambda k: P0[k]["cle"]
    perso = "Documentaires/Fête/2001-02-03 10.00.00 Spectacle Prenom ecole.avi"
    L2 = []
    for l in av.splitlines():
        if cle0("Tri/Inception (2010).avi") in l or cle0("01 - Disney/Tarzan.avi") in l:
            l = l.replace("- [ ]", "- [x]")
        elif cle0("Tri/Mon.Film.Rare.2015.MULTi.1080p.BluRay.x264.mkv") in l:
            l = l.replace("- [ ]", "- [x]").replace("Mon Film Rare", "Autre Chose Glissee")
        L2.append(l)
    L2 += ["- [x] %s | Spectacle Prenom ecole | 2001 | %s" % (cle0(perso), perso),
           "- [x] %s | Casino Royale | - | bonus" % cle0("Action/Coffret/BONUS/JB21. Casino Royale [BONUS][1080p].mkv"),
           "- [x] %s | Ma Série | - | serie" % cle0("Ma Série/Episode 5 - Titre.mkv"),
           "- [x] deadbeef | Secret | 1999 | Dossier privé 1/Secret (1999).mkv"]
    open(VALIDER, "w").write("\n".join(L2) + "\n")
    code, sortie = lancer("--simuler", "--chercher-valides", "--releve", RELEVE)
    verifier("liste cochée : seuls les titres cochés partent (Inception, Tarzan)", code == 0 and sorted(set(recues())) == ["Inception", "Inception 2010", "Tarzan"], recues())
    verifier("liste cochée : personnel coché refusé, et c'est dit", "refusé  ligne cochée %s : ressemble à un enregistrement personnel" % cle0(perso) in sortie
             and not any("Prenom" in t or "Spectacle" in t for t in recues()), sortie)
    verifier("liste cochée : bonus, série, clé inconnue et titre retouché refusés (5 refus)", sortie.count("refusé  ligne cochée ") == 5
             and all(m in sortie for m in ("bonus ou extrait", "série", "clé inconnue", "n'est pas celui du relevé"))
             and not any(m in t for t in recues() for m in ("Casino", "Ma S", "Secret", "Autre Chose", "Mon Film Rare")), sortie)
    av2 = open(VALIDER).read()
    verifier("liste cochée : les deux coches justes sont gardées, les lignes forgées ou retouchées ne restent pas",
             len(cases(av2)) == 12 and sum(l.startswith("- [x] ") for l in cases(av2)) == 2 and "deadbeef" not in av2 and "Prenom" not in av2 and "Autre Chose" not in av2, av2)
    n2 = len(recues())
    code, sortie = lancer("--releve", RELEVE)
    verifier("retour au défaut : coches gardées mais aucune demande de plus", code == 0 and len(recues()) == n2
             and sum(l.startswith("- [x] ") for l in cases(open(VALIDER).read())) == 2, sortie)
    # 3) tout coché : le reste de l'essai porte sur les propositions complètes
    tout = open(VALIDER).read().replace("- [ ]", "- [x]")
    open(VALIDER, "w").write(tout)
    code, sortie = lancer("--chercher-valides", "--releve", RELEVE)
    verifier("simuler (tout validé) : code 0", code == 0, sortie)
    P = {L["fichier"]: L for L in json.load(open(SORTIE + "/PROPOSITIONS.json"))["lignes"]}
    md, ch = open(SORTIE + "/PROPOSITIONS.md").read(), open(SORTIE + "/CHOIX.md").read()
    verifier("simuler : 17 fichiers absents de Kodi (14 films, 3 série)", len(P) == 17 and sum(L["genre"] == "serie" for L in P.values()) == 3, sorted(P))
    verifier("simuler : les fichiers connus de Kodi ne sont pas proposés", not any("Connu (2000)" in k or "S01E01" in k for k in P))
    verifier("privé : rien de privé ni de caché dans le rapport, le choix, le cache ni la sortie",
             not any(m in md + ch + sortie + open(SAUV + "/cache.json").read() + json.dumps(P, ensure_ascii=False) for m in ("Secret", "Cache (1998)", "Invisible", "Privés", "Coffre-prive")))
    conf = lambda k: (P[k]["confiance"], P[k]["action"], P[k]["tmdb"])
    verifier("sûr : titre et année exacts", conf("Tri/Inception (2010).avi") == ("sûr", "nfo", 27205), P["Tri/Inception (2010).avi"])
    verifier("sûr : nom de sortie", conf("Tri/Mon.Film.Rare.2015.MULTi.1080p.BluRay.x264.mkv") == ("sûr", "nfo", 4242))
    verifier("sûr : sans année, un seul film, durée concordante", conf("Animation/Princesse Mononoke.mkv") == ("sûr", "nfo", 128), P["Animation/Princesse Mononoke.mkv"])
    verifier("probable : sans année ni durée", conf("Animation/Sans Duree.mkv") == ("probable", "nfo", 301), P["Animation/Sans Duree.mkv"])
    verifier("inconnu : deux films du même titre", conf("01 - Disney/Tarzan.avi") == ("inconnu", "laisser", None), P["01 - Disney/Tarzan.avi"])
    verifier("probable : titre approchant", conf("Tri/Le Voyage d'Arlot.mkv") == ("probable", "nfo", 105864), P["Tri/Le Voyage d'Arlot.mkv"])
    verifier("doublon : laissé hors de Kodi", conf("Tri/Deja La (2012).avi")[1:] == ("laisser", 700) and "doublon" in P["Tri/Deja La (2012).avi"]["motif"])
    verifier("nfo déjà présent : rien à écrire", conf("Tri/Avec Fiche (2011).avi")[1] == "laisser" and "déjà" in P["Tri/Avec Fiche (2011).avi"]["motif"])
    verifier("parties : jamais sûr, laissées", all(P[k]["confiance"] != "sûr" and P[k]["action"] == "laisser" for k in P if "Gisele" in k))
    verifier("extrait : exact mais trop court, laissé", conf("Tri/Extrait Court.mkv")[:2] == ("probable", "laisser"), P["Tri/Extrait Court.mkv"])
    verifier("bonus : laissé, sans identification", conf("Action/Coffret/BONUS/JB21. Casino Royale [BONUS][1080p].mkv") == ("inconnu", "laisser", None))
    verifier("inconnu : aucune fiche", conf("Documentaires/Ballet Rien Du Tout.mp4") == ("inconnu", "laisser", None))
    demandes = open(FAUX + ".demandes").read()
    verifier("personnel : laissé, et jamais demandé à la base de fiches", conf(perso) == ("inconnu", "laisser", None) and "Prenom" not in demandes and "Spectacle" not in demandes, demandes)
    verifier("bonus et séries : jamais demandés non plus", "Casino" not in demandes and "Episode" not in demandes and "Ma S" not in demandes, demandes)
    verifier("série : jamais de nfo, jamais sûr", all(L["action"] == "laisser" and L["confiance"] != "sûr" for L in P.values() if L["genre"] == "serie"))
    verifier("série : rattachée à la fiche Kodi du dossier", P["Ma Série/Episode 5 - Titre.mkv"]["tmdb"] == "555" and P["Ma Série/Saison 1/Ma Série S01 E25.avi"]["confiance"] == "probable")
    verifier("choix : 5 propositions écrivables (3 sûr, 2 probable), aucune cochée", ch.count("- [ ] ") == 5 and ch.count(" | sûr | ") == 3
             and ch.count(" | probable | ") == 2 and "- [x]" not in ch.lower(), ch)
    cochables = "\n".join(l for l in ch.splitlines() if l.startswith("- ["))
    verifier("choix : ni doublon, ni nfo présent, ni partie, ni extrait, ni bonus, ni personnel, ni série parmi les cases", not any(m in cochables for m in (
        "Deja La", "Avec Fiche", "Gisele", "Extrait Court", "Casino", "Prenom", "Ma Série", "Ballet Rien")) and not any(m in ch for m in ("Prenom", "Casino", "Ma Série")), ch)
    verifier("choix : le doublon est montré sans case (rien à cocher)", "- (rien à cocher) sûr | fiche TMDb tmdb-700" in ch and "doublon" in ch, ch)
    verifier("propositions : une par fichier identifié, numérotée, avec sa référence", P["Tri/Inception (2010).avi"]["propositions"][0]["ref"] == "tmdb-27205"
             and P["Tri/Inception (2010).avi"]["propositions"][0]["n"] == 1 and P["Documentaires/Ballet Rien Du Tout.mp4"]["propositions"] == []
             and P["Tri/Deja La (2012).avi"]["propositions"][0]["bloque"].startswith("doublon"), P["Tri/Deja La (2012).avi"])
    verifier("dossier de genre : exclu du scan de Kodi signalé (Tri/, Animation/), pas un dossier de film à la racine", P["Tri/Inception (2010).avi"]["exclu_kodi"]
             and P["Animation/Princesse Mononoke.mkv"]["exclu_kodi"] and "exclu" in ch and "dossier de genre exclu du scan de Kodi" in md, md[:1500])
    verifier("rapport : compteurs en tête", "**5 sûr**, **6 probable**, **6 inconnu**" in md, md[:900])
    verifier("simuler : aucun fichier créé sur le faux Trident, aucun média touché", etat_medias() == avant
             and sorted(n for r, _, fs in os.walk(TMP + "/trident") for n in fs if n.endswith(".nfo")) == ["Avec Fiche (2011).nfo"])
    n1 = len(demandes.splitlines())
    code, sortie = lancer("--simuler", "--releve", RELEVE)
    verifier("cache : le second passage ne redemande rien", code == 0 and len(open(FAUX + ".demandes").read().splitlines()) == n1 and "0 demande(s)" in sortie, sortie)
    verifier("usage : argument inconnu = code 2", lancer("--simuler", "--nimporte")[0] == 2 and lancer("--appliquer", "x")[0] == 2)
    code, sortie = lancer("--simuler")
    verifier("hors ligne : sans --releve, refus (la box n'est jamais interrogée)", code == 2, sortie)

    # ---------------------------------------------------------------------------------------------------------------------- --appliquer
    code, sortie = lancer("--appliquer")
    verifier("appliquer sans coche : rien écrit", code == 0 and "aucune ligne cochée" in sortie and not os.path.exists(SAUV + "/applique") and etat_medias() == avant
             and not os.path.exists(FILMS + "/Tri/Inception (2010).nfo"), sortie)
    cle = lambda k: P[k]["cle"]
    lignes = ch.splitlines()
    lignes = [l.replace("- [ ]", "- [x]") if (cle("Tri/Inception (2010).avi") in l or cle("Animation/Princesse Mononoke.mkv") in l) else l for l in lignes]
    # coches forgées : une ligne « probable », une ligne à laisser (nfo présent), une clé inconnue, un numéro TMDb changé
    lignes += ["- [x] %s | sûr | tmdb-301 | Sans durée (2001) | Animation/Sans Duree.mkv" % cle("Animation/Sans Duree.mkv"),
               "- [x] %s | sûr | tmdb-800 | Avec fiche (2011) | Tri/Avec Fiche (2011).avi" % cle("Tri/Avec Fiche (2011).avi"),
               "- [x] deadbeef | sûr | tmdb-1 | Rien (2000) | ../../etc/passwd",
               "- [x] %s | sûr | tmdb-999999 | Mon film rare (2015) | x" % cle("Tri/Mon.Film.Rare.2015.MULTi.1080p.BluRay.x264.mkv")]
    open(SORTIE + "/CHOIX.md", "w").write("\n".join(lignes) + "\n")
    f(FILMS + "/Animation/Princesse Mononoke.mkv", b"c" * 99)                           # changé depuis le rapport : refusé
    avant = etat_medias()
    code, sortie = lancer("--appliquer")
    nfos = sorted(os.path.relpath(os.path.join(r, n), FILMS) for r, _, fs in os.walk(FILMS) for n in fs if n.endswith(".nfo"))
    verifier("appliquer : code 0", code == 0, sortie)
    verifier("appliquer : UN seul nfo écrit (sûr ET coché ET fichier inchangé)", nfos == ["Tri/Avec Fiche (2011).nfo", "Tri/Inception (2010).nfo"], nfos)
    verifier("appliquer : contenu = adresse de la fiche TMDb (+ IMDb)", open(FILMS + "/Tri/Inception (2010).nfo").read()
             == "https://www.themoviedb.org/movie/27205\nhttps://www.imdb.com/title/tt1375666\n")
    verifier("appliquer : nfo existant jamais remplacé", open(FILMS + "/Tri/Avec Fiche (2011).nfo").read() == "<movie><title>ancienne fiche</title></movie>")
    verifier("appliquer : 5 refus expliqués (probable, nfo présent, clé inconnue, TMDb changé, fichier changé)", sortie.count("refusé ") == 5, sortie)
    verifier("appliquer : aucun média touché, rien hors du faux Trident", etat_medias() == avant and not os.path.exists(TMP + "/etc"))
    journaux = sorted(n for n in os.listdir(SAUV) if n.startswith("applique-"))
    J = json.load(open(SAUV + "/" + journaux[-1])) if journaux else {}
    verifier("appliquer : journal de retour (1 écrit, 5 refus)", len(journaux) == 1 and len(J.get("ecrits", [])) == 1 and len(J.get("refus", [])) == 5 and J["ecrits"][0]["etat"] == "écrit", J)
    code, sortie = lancer("--appliquer")
    verifier("appliquer une seconde fois : le nfo écrit n'est pas remplacé", code == 0 and "0 .nfo écrit" in sortie and "existe déjà" in sortie, sortie)
    verifier("appliquer une seconde fois : le premier journal n'est pas écrasé", len([n for n in os.listdir(SAUV) if n.startswith("applique-")]) == 2
             and json.load(open(SAUV + "/" + journaux[-1])) == J)
    code, sortie = lancer("--simuler", "--releve", RELEVE)
    ch2 = open(SORTIE + "/CHOIX.md").read()
    verifier("simuler après coup : la ligne écrite sort du choix, rien de forgé ne reste", code == 0 and "deadbeef" not in ch2 and "| sûr | tmdb-301" not in ch2
             and "tmdb-800" not in ch2 and "tmdb-999999" not in ch2 and cle("Tri/Inception (2010).avi") not in ch2 and "Inception" not in ch2
             and "- [ ] %s | probable | tmdb-301" % cle("Animation/Sans Duree.mkv") in ch2, ch2)

    # ------------------------------------------------------------------------------------------------------------------------- --retour
    code, sortie = lancer("--retour")
    verifier("retour : le nfo écrit est retiré, l'ancien reste", code == 0 and not os.path.exists(FILMS + "/Tri/Inception (2010).nfo")
             and os.path.exists(FILMS + "/Tri/Avec Fiche (2011).nfo") and etat_medias() == avant, sortie)
    code, sortie = lancer("--retour")
    verifier("retour une seconde fois : plus rien à défaire", code == 0 and "aucun --appliquer à défaire" in sortie, sortie)
    # un nfo retouché après l'écriture n'est jamais retiré
    open(SORTIE + "/CHOIX.md", "w").write("- [x] %s | sûr | tmdb-4242 | Mon film rare (2015) | x\n" % cle("Tri/Mon.Film.Rare.2015.MULTi.1080p.BluRay.x264.mkv"))
    json.dump({"date": "x", "lignes": list(P.values())}, open(SORTIE + "/PROPOSITIONS.json", "w"), ensure_ascii=False)
    code, sortie = lancer("--appliquer")
    rare = FILMS + "/Tri/Mon.Film.Rare.2015.MULTi.1080p.BluRay.x264.nfo"
    verifier("appliquer (2e lot) : écrit", code == 0 and os.path.exists(rare), sortie)
    open(rare, "a").write("retouche à la main\n")
    code, sortie = lancer("--retour")
    verifier("retour : un nfo modifié depuis est laissé", code == 0 and os.path.exists(rare) and "modifié depuis" in sortie, sortie)
    verifier("retour : aucun média touché", etat_medias() == avant)
    # journal forgé : chemin hors de Films/, fichier qui n'est pas un .nfo
    f(TMP + "/dehors/x.nfo", "y")
    faux_journal = TMP + "/faux-journal.json"
    json.dump({"chantier": "trident-identifier-20261228", "ecrits": [
        {"nfo": TMP + "/dehors/x.nfo", "sha256": hashlib.sha256(b"y").hexdigest()},
        {"nfo": FILMS + "/Tri/Inception (2010).avi", "sha256": hashlib.sha256(b"a" * 11).hexdigest()},
        {"nfo": FILMS + "/../dehors/x.nfo", "sha256": hashlib.sha256(b"y").hexdigest()}]}, open(faux_journal, "w"))
    code, sortie = lancer("--retour", faux_journal)
    verifier("retour : journal forgé, rien retiré hors de Films/ ni autre chose qu'un .nfo", os.path.exists(TMP + "/dehors/x.nfo")
             and os.path.exists(FILMS + "/Tri/Inception (2010).avi") and etat_medias() == avant, sortie)

    # ------------------------------------------------------------- trident-identifier-97-20261229 : relecture, fiche locale, pile, plusieurs choix
    for n in os.listdir(SAUV):
        if n.startswith("applique-"):
            os.unlink(SAUV + "/" + n)
    os.unlink(rare)
    os.unlink(SORTIE + "/CHOIX.md")                                                     # coches des essais précédents : on repart de cases vides
    fiche_l = lambda titre, an=2011, **k: dict({"title": titre, "originaltitle": titre, "year": an, "plot": "Captation d'essai : « %s » & Cie <1>." % titre,
                                               "runtime": 109, "genre": ["Ballet"], "studio": ["Chaîne d'essai"], "tag": ["Trident"]}, **k)
    gis1, gis2 = "Documentaires/Gisele CD01.avi", "Documentaires/Gisele CD02.avi"
    ballet, tarzan, arlot, extrait = "Documentaires/Ballet Rien Du Tout.mp4", "01 - Disney/Tarzan.avi", "Tri/Le Voyage d'Arlot.mkv", "Tri/Extrait Court.mkv"
    ENR = {"fiches": {
        cle(gis1): {"fichier": gis1, "groupe": "giselle", "constat": "générique lu", "propositions": [
            {"type": "locale", "confiance": "probable", "raison": "générique du Bolchoï", "nfo": fiche_l("Giselle (essai)")}]},
        cle(gis2): {"fichier": gis2, "groupe": "giselle", "propositions": [
            {"type": "locale", "confiance": "probable", "raison": "générique du Bolchoï", "nfo": fiche_l("Giselle (essai)")}]},
        cle(ballet): {"fichier": ballet, "propositions": [
            {"type": "locale", "confiance": "sûr", "raison": "titre à l'écran", "nfo": fiche_l("Ballet de rien")},
            {"type": "tmdb", "confiance": "incertain", "raison": "même titre, autre distribution", "tmdb": 777, "titre": "Rien du tout", "annee": 1999},
            {"type": "laisser", "confiance": "incertain", "raison": "ou ne rien faire"},
            {"type": "locale", "confiance": "probable", "raison": "fiche piégée", "nfo": fiche_l("Piège", plot="voir https://exemple.invalid/fiche")},
            {"type": "locale", "confiance": "probable", "raison": "champ inconnu", "nfo": fiche_l("Piège 2", poster="x.jpg")},
            {"type": "tmdb", "confiance": "certain", "raison": "confiance inconnue", "tmdb": 778}]},
        cle(tarzan): {"fichier": tarzan, "propositions": [
            {"type": "tmdb", "confiance": "probable", "raison": "dossier Disney, durée proche", "tmdb": 37135, "titre": "Tarzan", "annee": 1999}]},
        cle("Tri/Deja La (2012).avi"): {"fichier": "Tri/Deja La (2012).avi", "propositions": [
            {"type": "tmdb", "confiance": "sûr", "raison": "bibliothèque Kodi", "tmdb": 700, "titre": "Déjà là", "annee": 2012}]},
        cle(arlot): {"fichier": arlot, "auto_ecartee": "ce n'est pas ce film", "propositions": [
            {"type": "laisser", "confiance": "probable", "raison": "fichier de travail"}]},
        cle(extrait): {"fichier": extrait, "cherche": {"titre": "Titre Corrige", "annee": 2005}, "propositions": []},
        cle(perso): {"fichier": perso, "cherche": {"titre": "Nom Qui Ne Doit Pas Sortir", "annee": 2001}, "propositions": [
            {"type": "locale", "confiance": "sûr", "raison": "enregistrement personnel", "nfo": fiche_l("Fête de l'école", 2001, genre=["Spectacle"])}]},
        cle("Ma Série/Episode 5 - Titre.mkv"): {"fichier": "Ma Série/Episode 5 - Titre.mkv", "propositions": [
            {"type": "locale", "confiance": "sûr", "raison": "épisode", "nfo": fiche_l("Épisode")}]},
        cle("Animation/Sans Duree.mkv"): {"fichier": "Animation/Autre Fichier.mkv", "propositions": [
            {"type": "tmdb", "confiance": "sûr", "raison": "clé recopiée d'un autre fichier", "tmdb": 4040, "titre": "Faux", "annee": 2000}]},
        "0badc0de": {"fichier": "Dossier privé 1/Secret (1999).mkv", "propositions": [
            {"type": "locale", "confiance": "sûr", "raison": "x", "nfo": fiche_l("Secret")}]}},
        "groupes": {"giselle": {"titre": "Giselle (essai)", "mode": "pile", "membres": [cle(gis1), cle(gis2)], "empile_tel_quel": True, "note": "CD01 + CD02"},
                    }}
    ENR["fiches"][cle(tarzan)]["groupe"] = "ballet2"                                    # dit « pile empilable » à tort : un seul fichier, pas de CD
    ENR["groupes"]["ballet2"] = {"titre": "Faux ensemble", "mode": "pile", "membres": [cle(ballet), cle(tarzan)], "empile_tel_quel": True}
    ENR["fiches"][cle(ballet)]["groupe"] = "ballet"
    ENR["groupes"]["ballet"] = {"titre": "Ballet de rien", "mode": "fiches", "membres": [cle(ballet)], "empile_tel_quel": False,
                                "renommages": {cle(ballet): "Ballet de rien part1.mp4"}}
    json.dump(ENR, open(ENV["TRIDENT_ID_ENRICHI"], "w"), ensure_ascii=False)
    for l in (gis1, gis2):                                                              # pas de .nfo à côté des parties, pour l'essai de pile
        if os.path.exists(FILMS + "/" + os.path.splitext(l)[0] + ".nfo"):
            os.unlink(FILMS + "/" + os.path.splitext(l)[0] + ".nfo")
    avant = etat_medias()
    n3 = len(recues())
    code, sortie = lancer("--chercher-valides", "--releve", RELEVE)
    Q = {L["fichier"]: L for L in json.load(open(SORTIE + "/PROPOSITIONS.json"))["lignes"]}
    md, ch, av = open(SORTIE + "/PROPOSITIONS.md").read(), open(SORTIE + "/CHOIX.md").read(), open(VALIDER).read()
    pr = lambda k: [(x["type"], x["confiance"], x["ref"] if x["type"] != "locale" else "locale", bool(x["bloque"])) for x in Q[k]["propositions"]]
    verifier("relecture : code 0", code == 0, sortie)
    verifier("relecture : plusieurs propositions, la meilleure en tête, dans l'ordre donné", pr(ballet) == [
        ("locale", "sûr", "locale", False), ("tmdb", "incertain", "tmdb-777", False), ("laisser", "incertain", "laisser", False)], pr(ballet))
    verifier("relecture : fiche avec adresse, champ inconnu ou confiance inconnue ignorée, et c'est dit", sortie.count("ignoré  %s : " % cle(ballet)) == 3
             and "contient une adresse" in sortie and "champ inconnu" in sortie and "Piège" not in ch + md, sortie)
    verifier("relecture : clé recopiée sur un autre fichier ignorée, clé hors relevé (privé) ignorée", "n'est pas celui du relevé" in sortie
             and "ignoré  0badc0de : " in sortie and "tmdb-4040" not in ch + md and "Secret" not in ch + md + sortie, sortie)
    verifier("relecture : proposition de l'outil gardée à son rang quand la relecture ne dit rien d'autre", pr("Animation/Sans Duree.mkv") == [("tmdb", "probable", "tmdb-301", False)])
    def rangs(conf_outil, relues):
        Lx = {"cle": "abcdef01", "fichier": "Tri/X.mkv", "genre": "film", "tmdb": 5, "imdb": None, "titre": "X", "annee": 2000, "confiance": conf_outil,
              "raison": "outil", "action": "nfo", "nfo_present": False}
        return [(P["type"], P["confiance"]) for P in ti.assembler(Lx, {"fichier": "Tri/X.mkv", "propositions": [
            dict({"type": t, "confiance": c, "raison": "r"}, **({"nfo": fiche_l("X local")} if t == "locale" else {})) for t, c in relues]}, {}, {}, [])]
    verifier("relecture : à confiance égale, la fiche TMDb trouvée passe devant la fiche locale, pas devant « laisser » ni devant plus sûr", (
        rangs("sûr", [("locale", "sûr"), ("laisser", "incertain")]), rangs("probable", [("locale", "sûr"), ("locale", "probable")]),
        rangs("sûr", [("laisser", "sûr"), ("locale", "sûr")]), rangs("incertain", [("locale", "probable")])) == (
        [("tmdb", "sûr"), ("locale", "sûr"), ("laisser", "incertain")], [("locale", "sûr"), ("tmdb", "probable"), ("locale", "probable")],
        [("laisser", "sûr"), ("tmdb", "sûr"), ("locale", "sûr")], [("locale", "probable"), ("tmdb", "incertain")]))
    verifier("relecture : proposition de l'outil écartée (auto_ecartee), reste « laisser »", pr(arlot) == [("laisser", "probable", "laisser", False)] and "tmdb-105864" not in ch
             and "- (rien à cocher) probable | laisser hors de Kodi : fichier de travail" in ch, pr(arlot))
    verifier("relecture : fiche TMDb déjà dans Kodi = doublon, non écrivable", pr("Tri/Deja La (2012).avi") == [("tmdb", "sûr", "tmdb-700", True)] and "| tmdb-700 |" not in ch)
    verifier("relecture : fiche TMDb relue écrivable sans passer par la base de fiches", pr(tarzan) == [("tmdb", "probable", "tmdb-37135", False)] and "| probable | tmdb-37135 |" in ch)
    verifier("pile : fiche sur la première partie seulement", [x[3] for x in pr(gis1)] == [False] and [x[3] for x in pr(gis2)] == [True]
             and "partie 2 d'une pile" in Q[gis2]["propositions"][0]["bloque"] and cle(gis2) not in ch and cle(gis1) in ch and "une seule fiche pour la pile" in ch
             and "- (rien à cocher) probable | fiche locale : Giselle (essai) (2011)" in ch, ch)
    verifier("pile : la règle de Kodi (cd, dvd, part, pt, disc, disk + numéro ; même début, même fin)", [ti.pile_noms(x) for x in (
        ["X CD01.avi", "X CD02.avi"], ["T CD1 Fin.avi.mp4", "T CD2 Fin.avi.mp4"], ["X part1.mkv", "x Part2.mkv", "X part3.mkv"], ["X pt 1.mkv", "X pt 2.mkv"], ["X.disc1.iso", "X.disc2.iso"],
        ["X Partie 1.mp4", "X Partie 2.mp4"], ["A.1-6.mkv", "A.2-6.mkv"], ["Essai CD01.ts", "Essai Bis CD02.ts"], ["X CD1.avi", "X CD1.avi"], ["X CD1.avi", "X CD2.mkv"], ["X CD1.avi"],
        ["2001-01-01 10.00.00 S.avi", "2001-01-01 11.00.00 S.avi"])] == [True] * 5 + [False] * 7)
    verifier("pile : « empilable tel quel » recalculé, jamais cru sur parole (ensemble « ballet » dit pile par erreur ci-dessous)", Q[gis1]["groupe"]["empile_tel_quel"] is True
             and Q[ballet]["groupe"]["empile_tel_quel"] is False and "ignoré  ballet2 : " in sortie and "la règle de Kodi recalculée" in sortie
             and Q[tarzan]["groupe"]["empile_tel_quel"] is False and not Q[tarzan]["propositions"][0]["bloque"], sortie)
    verifier("pile et renommages : listés au rapport, rien de renommé", "## Empilements et ensembles" in md and "nom déjà empilable" in md and "Kodi empile ces noms tels quels" in md
             and "renommage proposé : `Ballet de rien part1.mp4`" in md and etat_medias() == avant, md[-1500:])
    verifier("série : fiche locale jamais écrivable", pr("Ma Série/Episode 5 - Titre.mkv") == [("locale", "sûr", "locale", True)]
             and cle("Ma Série/Episode 5 - Titre.mkv") not in ch and "série : cet outil n'écrit pas de fiche d'épisode" in ch)
    verifier("personnel : fiche locale possible (rien ne sort), titre corrigé ignoré", pr(perso) == [("locale", "sûr", "locale", False)] and "Nom Qui Ne Doit" not in av
             and not any("Nom Qui" in t or "Prenom" in t for t in recues()), av)
    verifier("titre corrigé : proposé à la validation à la place du nom, pas envoyé sans coche", "| Titre Corrige | 2005 |" in av and "- [x] %s" % cle(extrait) not in av
             and not any("Titre Corrige" in t for t in recues()[n3:]), av)
    open(VALIDER, "w").write(av.replace("- [ ] %s" % cle(extrait), "- [x] %s" % cle(extrait)))
    code, sortie = lancer("--chercher-valides", "--releve", RELEVE)
    verifier("titre corrigé coché : c'est lui qui part, jamais le nom du fichier", code == 0 and sorted(set(recues()[n3:])) == ["Titre Corrige", "Titre Corrige 2005", "titre corrige"]
             or sorted(set(recues()[n3:])) == ["Titre Corrige", "Titre Corrige 2005"], recues()[n3:])
    lignes_ch = [l for l in ch.splitlines() if l.startswith("- [")]
    verifier("choix : toutes les cases vides, 9 propositions écrivables (4 de l'outil, 5 de la relecture)", all(l.startswith("- [ ] ") for l in lignes_ch)
             and len(lignes_ch) == 9 and sum("| locale-" in l for l in lignes_ch) == 3, "\n".join(lignes_ch))
    # fiche locale : texte exact, complet, sans adresse
    texte = ti.nfo_local(fiche_l("Giselle (essai)"), "abcdef12")
    x = ET.fromstring(texte.encode())
    verifier("fiche locale : <movie> complet et bien formé", x.tag == "movie" and x.findtext("title") == "Giselle (essai)" and x.findtext("year") == "2011"
             and x.findtext("runtime") == "109" and x.findtext("genre") == "Ballet" and x.findtext("studio") == "Chaîne d'essai"
             and x.findtext("plot") == "Captation d'essai : « Giselle (essai) » & Cie <1>." and x.find("uniqueid").get("type") == "local", texte)
    verifier("fiche locale : aucune adresse (Kodi n'appelle pas son scraper)", "://" not in texte and "themoviedb" not in texte and "imdb" not in texte)
    refuse = 0
    for mauvais in ({"title": ""}, {"title": "X", "plot": "www.exemple.invalid"}, {"title": "X", "year": "deux mille"}, {"title": "X", "fanart": "y"}, None):
        try:
            ti.nfo_local(mauvais, "abcdef12")
        except ValueError:
            refuse += 1
    verifier("fiche locale : sans titre, avec adresse, année non numérique, champ inconnu ou vide = refus", refuse == 5)
    # --appliquer : une fiche locale, une pile, une fiche TMDb probable ; deux coches pour un même fichier, partie 2 et fiche retouchée refusées
    L3 = []
    for l in ch.splitlines():
        if l.startswith("- [ ] ") and any(k in l for k in (cle(gis1), cle(ballet), cle(tarzan), cle(perso))):
            l = l.replace("- [ ]", "- [x]")
        L3.append(l)
    ref2 = "locale-" + hashlib.sha256(ti.nfo_local(fiche_l("Giselle (essai)"), cle(gis2)).encode()).hexdigest()[:8]
    L3 += ["- [x] %s | probable | %s | Giselle (essai) (2011) | %s" % (cle(gis2), ref2, gis2),
           "- [x] %s | probable | locale-00000000 | Fiche retouchée (2011) | x" % cle("Animation/Sans Duree.mkv"),
           "- [x] %s | sûr | tmdb-700 | Déjà là (2012) | x" % cle("Tri/Deja La (2012).avi")]
    open(SORTIE + "/CHOIX.md", "w").write("\n".join(L3) + "\n")
    code, sortie = lancer("--appliquer")
    nfos = sorted(os.path.relpath(os.path.join(r, n), FILMS) for r, _, fs in os.walk(FILMS) for n in fs if n.endswith(".nfo"))
    attendus = sorted(["Tri/Avec Fiche (2011).nfo", "Documentaires/Gisele CD01.nfo", "01 - Disney/Tarzan.nfo", os.path.splitext(perso)[0] + ".nfo"])
    verifier("appliquer (relecture) : 3 .nfo écrits, pas un de plus", code == 0 and nfos == attendus and "3 .nfo écrit(s), 4 refus" in sortie, (nfos, sortie))
    verifier("appliquer : deux coches pour un même fichier = rien pour lui", "2 propositions cochées pour ce fichier" in sortie and not os.path.exists(FILMS + "/Documentaires/Ballet Rien Du Tout.nfo"))
    verifier("appliquer : partie 2 de la pile, doublon et référence inconnue refusés", "partie 2 d'une pile" in sortie and "doublon" in sortie
             and "n'est pas, ou plus, une proposition du rapport" in sortie and not os.path.exists(FILMS + "/Documentaires/Gisele CD02.nfo"), sortie)
    ecrit = open(FILMS + "/Documentaires/Gisele CD01.nfo").read()
    verifier("appliquer : la fiche locale écrite est celle du rapport, complète, sans adresse", ecrit == ti.nfo_local(fiche_l("Giselle (essai)"), cle(gis1))
             and ET.fromstring(ecrit.encode()).findtext("title") == "Giselle (essai)" and "://" not in ecrit)
    verifier("appliquer : fiche TMDb probable cochée = adresse de la fiche", open(FILMS + "/01 - Disney/Tarzan.nfo").read() == "https://www.themoviedb.org/movie/37135\n")
    verifier("appliquer : dossier de genre exclu rappelé à l'écriture", sortie.count("dossier de genre exclu du scan de Kodi") == 3, sortie)
    verifier("appliquer : aucun média touché ni renommé", etat_medias() == avant)
    code, sortie = lancer("--simuler", "--releve", RELEVE)
    ch3 = open(SORTIE + "/CHOIX.md").read()
    verifier("simuler après coup : fichiers fichés sortis du choix, coches restantes gardées (deux pour le ballet)", code == 0 and cle(gis1) not in ch3 and cle(tarzan) not in ch3
             and ch3.count("- [x] %s" % cle(ballet)) == 2, ch3)
    code, sortie = lancer("--retour")
    verifier("retour : les 3 .nfo retirés, l'ancien reste, aucun média touché", code == 0 and "3 .nfo retiré(s)" in sortie and etat_medias() == avant
             and sorted(os.path.relpath(os.path.join(r, n), FILMS) for r, _, fs in os.walk(FILMS) for n in fs if n.endswith(".nfo")) == ["Tri/Avec Fiche (2011).nfo"], sortie)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d vérifications : %d ok, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
