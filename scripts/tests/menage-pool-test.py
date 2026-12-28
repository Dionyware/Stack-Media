#!/usr/bin/env python3
"""Essais HORS LIGNE de scripts/qualite/menage-pool.py (menage-pool-20261228) : --simuler, --appliquer, --retour.

Arborescence factice dans un dossier temporaire (faux pool, fausse corbeille, faux Radarr / Sonarr en fichier JSON). Rien de la station
n'est lu ni touché : ni le vrai pool, ni Radarr, ni Sonarr, ni le réseau. Vérifie surtout ce qui ne doit JAMAIS arriver : une
suppression, un .srt touché, un dossier privé lu ou nommé, un lien suivi, une catégorie « rapport seulement » déplacée."""
import json, os, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(ICI, "..", "qualite", "menage-pool.py"))
OK = KO = 0
MAINTENANT = int(time.time())
VIEUX = MAINTENANT - 10 * 86400
PRIVE = "Dossier privé 1"


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else "  [%s]" % str(detail)[:900]))
    OK, KO = OK + bool(cond), KO + (not cond)


TMP = tempfile.mkdtemp(prefix="menage-pool-test-")
POOL, DEHORS, ARR = os.path.join(TMP, "pool"), os.path.join(TMP, "dehors"), os.path.join(TMP, "arr.json")
CORB = os.path.join(POOL, ".corbeille", "menage-pool")
M, T = os.path.join(POOL, "movies"), os.path.join(POOL, "tv")


def f(chemin, contenu=b"x"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "wb") as h:
        h.write(contenu if isinstance(contenu, bytes) else contenu.encode())


def lien(chemin, cible="/nulle-part/debrid/film.mkv"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    os.symlink(cible, chemin)


def nfo(tmdb=None, tvdb=None):
    return "<movie>%s%s</movie>" % ('<uniqueid type="tmdb">%d</uniqueid>' % tmdb if tmdb else "", '<uniqueid type="tvdb">%d</uniqueid>' % tvdb if tvdb else "")


BON = os.path.join(M, "Bon Film (2020) {tmdb-100}")
lien(BON + "/Bon Film (2020) {tmdb-100}.mkv")
f(BON + "/movie.nfo", nfo(100))
f(BON + "/Bon Film (2020) {tmdb-100}.fr.srt", b"")           # vidé exprès : intouchable
f(BON + "/.DS_Store"); f(BON + "/Thumbs.db"); f(BON + "/._truc.mkv")
f(BON + "/release.txt"); f(BON + "/site.url")
f(BON + "/Sample/sample.mkv", b"y" * 10)
f(BON + "/vieux.part", b"z" * 5); f(BON + "/neuf.part", b"z" * 5); f(BON + "/reste.tmp")
f(BON + "/vide.jpg", b""); f(BON + "/.marqueur", b"")
os.makedirs(BON + "/Sous-dossier vide/niveau2")
lien(os.path.join(M, "Mauvais Titre (2019) {tmdb-200}", "a.mkv"))
lien(os.path.join(M, "Sans Id (2018)", "a.mkv"))
lien(os.path.join(M, "Inconnu (2017) {tmdb-999}", "a.mkv"))
lien(os.path.join(M, "Mal Rangé (2016) {tmdb-300}", "a.mkv"))
lien(os.path.join(M, "Nfo Faux (2015) {tmdb-400}", "a.mkv")); f(os.path.join(M, "Nfo Faux (2015) {tmdb-400}", "movie.nfo"), nfo(401))
os.makedirs(os.path.join(M, "En Attente (2026) {tmdb-500}"))
os.makedirs(os.path.join(M, "Abandon (2014)"))
f(os.path.join(M, "Orphelin Nfo (2013) {tmdb-600}", "movie.nfo"), nfo(600))
lien(os.path.join(M, "Bon Film (2020) {tmdb-100} - Version IMAX", "a.mkv"))
f(os.path.join(M, PRIVE, "secret.part")); f(os.path.join(M, PRIVE, "vide.bin"), b"")
f(os.path.join(M, ".cache", "x.tmp"))
f(os.path.join(DEHORS, ".DS_Store")); f(os.path.join(DEHORS, "dehors.part"))
os.symlink(DEHORS, os.path.join(M, "lien-dossier"))
SERIE = os.path.join(T, "Série (2021) {tvdb-700}")
lien(SERIE + "/Season 01/Série - S01E01.mkv"); f(SERIE + "/Season 01/Série - S01E01.nfo", nfo(tvdb=700))
f(SERIE + "/Season 01/Série - S01E02.nfo", nfo(tvdb=700)); f(SERIE + "/tvshow.nfo", nfo(tvdb=700))
os.makedirs(SERIE + "/Season 02")
f(os.path.join(POOL, "trident-series", "Vieille Série", "S01", "e.mkv"), b"v" * 20)
f(os.path.join(POOL, "trident-series", "Vieille Série", "tvshow.nfo"), "https://www.thetvdb.com/?tab=series&id=801\n")   # fiche « adresse », Sonarr dit 800
f(os.path.join(POOL, "trident-series", "Perdue", "x.mkv"), b"v" * 20)
lien(os.path.join(T, "Adresse (2022) {tvdb-900}", "Season 01", "Adresse - S01E01.mkv"))
f(os.path.join(T, "Adresse (2022) {tvdb-900}", "tvshow.nfo"), "https://www.thetvdb.com/?tab=series&id=900\n")               # fiche « adresse » juste
f(os.path.join(POOL, "seance", "clips", "demos", "LISEZMOI.txt"))
os.makedirs(os.path.join(POOL, "trailers-trident", "Fantôme (2000)"))
os.makedirs(os.path.join(POOL, "arrivee-disques")); os.makedirs(os.path.join(POOL, "documentaires-arte", "Films"))
f(os.path.join(POOL, ".corbeille", "radarr", "ancien.part")); f(os.path.join(POOL, ".cache-privee-essai", "y.tmp"))
for base, dossiers, fichiers in os.walk(TMP, topdown=False):
    for n in dossiers + fichiers:
        os.utime(os.path.join(base, n), (VIEUX, VIEUX), follow_symlinks=False)
os.utime(BON + "/neuf.part", (MAINTENANT - 3600, MAINTENANT - 3600))

json.dump({"radarr": [
    {"title": "Bon Film", "year": 2020, "tmdbId": 100, "path": BON},
    {"title": "Autre Chose", "year": 2019, "tmdbId": 200, "path": os.path.join(M, "Mauvais Titre (2019) {tmdb-200}")},
    {"title": "Mal Rangé", "year": 2016, "tmdbId": 301, "path": os.path.join(M, "Mal Rangé (2016) {tmdb-300}")},
    {"title": "Nfo Faux", "year": 2015, "tmdbId": 400, "path": os.path.join(M, "Nfo Faux (2015) {tmdb-400}")},
    {"title": "En Attente", "year": 2026, "tmdbId": 500, "path": os.path.join(M, "En Attente (2026) {tmdb-500}")},
    {"title": "Orphelin Nfo", "year": 2013, "tmdbId": 600, "path": os.path.join(M, "Orphelin Nfo (2013) {tmdb-600}")}],
    "sonarr": [{"title": "Série", "year": 2021, "tvdbId": 700, "path": SERIE},
               {"title": "Adresse", "year": 2022, "tvdbId": 900, "path": os.path.join(T, "Adresse (2022) {tvdb-900}")},
               {"title": "Vieille Série", "year": 2001, "tvdbId": 800, "path": os.path.join(POOL, "trident-series", "Vieille Série")}]},
    open(ARR, "w", encoding="utf-8"))


def lancer(*args, maintenant=MAINTENANT, **env):
    e = dict(os.environ, MENAGE_POOL=POOL, MENAGE_ARR_FICHIER=ARR, MENAGE_MAINTENANT=str(maintenant))
    e.pop("MENAGE_CORBEILLE", None)
    e.update(env)
    return subprocess.run([sys.executable, "-I", SCRIPT] + list(args), env=e, capture_output=True, text=True, timeout=120)


def photo(racine=TMP, sauf=()):
    """{chemin relatif: (genre, taille, mtime des fichiers)} de tout le dossier temporaire, sans suivre les liens."""
    d = {}
    for base, dossiers, fichiers in os.walk(racine):
        for n in dossiers + fichiers:
            p = os.path.join(base, n)
            r = os.path.relpath(p, racine)
            if any(r == s or r.startswith(s + os.sep) for s in sauf):
                continue
            st = os.lstat(p)
            d[r] = ("d",) if os.path.isdir(p) and not os.path.islink(p) else ("f", st.st_size, int(st.st_mtime))
    return d


def nb_fichiers(racine=TMP):
    return sum(1 for b, _, fs in os.walk(racine) for n in fs if n != "journal.jsonl")


try:
    AVANT = photo()
    N_AVANT = nb_fichiers()

    # ---------------------------------------------------------------- simulation
    J = os.path.join(TMP, "inv.json")
    r = lancer("--json", J, "--rapport", os.path.join(TMP, "rapport", "RAPPORT.md"))
    verifier("simulation : code 0", r.returncode == 0, r.stderr + r.stdout)
    inv = json.load(open(J, encoding="utf-8"))
    C = inv["compteurs"]
    cats = {k: {e["chemin"]: e["raison"] for e in v} for k, v in inv["categories"].items()}
    rel = lambda *x: os.path.relpath(os.path.join(*x), POOL)
    verifier("mode par défaut = simulation : le pool est intact", photo(sauf=("inv.json", "rapport")) == AVANT)
    verifier("simulation : aucune corbeille créée", not os.path.exists(CORB))
    verifier("dossiers vides : sous-dossier le plus haut, saison vide, dossier abandonné",
             set(cats["dossier-vide"]) == {rel(BON, "Sous-dossier vide"), rel(SERIE, "Season 02"), rel(M, "Abandon (2014)")}, cats["dossier-vide"])
    verifier("dossier vide d'un titre de Radarr : rapport seulement", set(cats["dossier-vide-titre"]) == {rel(M, "En Attente (2026) {tmdb-500}")}, cats["dossier-vide-titre"])
    verifier("dossier fantôme de trailers-trident : rapport seulement", set(cats["dossier-vide-fantome"]) == {"trailers-trident/Fantôme (2000)"}, cats["dossier-vide-fantome"])
    verifier("racines de zone et dossiers de structure jamais candidats",
             not any(x in ("arrivee-disques", "documentaires-arte/Films") for k in cats for x in cats[k]))
    verifier(".part et .tmp anciens", set(cats["part-tmp"]) == {rel(BON, "vieux.part"), rel(BON, "reste.tmp")}, cats["part-tmp"])
    verifier(".part récent : rapport seulement", set(cats["recent"]) == {rel(BON, "neuf.part")}, cats["recent"])
    verifier("0 octet : le fichier vide, ni le .srt vide ni le marqueur caché", set(cats["zero-octet"]) == {rel(BON, "vide.jpg")}, cats["zero-octet"])
    verifier(".srt comptés et laissés", inv["parcours"]["srt"] == 1 and inv["parcours"]["srt_vides"] == 1, inv["parcours"])
    verifier("déchets système", set(cats["dechet-systeme"]) == {rel(BON, ".DS_Store"), rel(BON, "Thumbs.db"), rel(BON, "._truc.mkv")}, cats["dechet-systeme"])
    verifier("échantillon", set(cats["echantillon"]) == {rel(BON, "Sample", "sample.mkv")}, cats["echantillon"])
    verifier("textes de release", set(cats["texte-release"]) == {rel(BON, "release.txt"), rel(BON, "site.url")}, cats["texte-release"])
    verifier(".nfo orphelins : dossier sans vidéo et épisode sans vidéo du même nom",
             set(cats["nfo-orphelin"]) == {rel(M, "Orphelin Nfo (2013) {tmdb-600}", "movie.nfo"), rel(SERIE, "Season 01", "Série - S01E02.nfo")}, cats["nfo-orphelin"])
    fd = cats["fiche-douteuse"]
    verifier("fiches douteuses : exactement les 8 attendues",
             set(fd) == {rel(M, x) for x in ("Mauvais Titre (2019) {tmdb-200}", "Sans Id (2018)", "Inconnu (2017) {tmdb-999}", "Mal Rangé (2016) {tmdb-300}",
                                             "Nfo Faux (2015) {tmdb-400}", "Abandon (2014)")} | {"trident-series/Perdue", "trident-series/Vieille Série"}, sorted(fd))
    verifier("raison : titre contredit", "titre du dossier" in fd.get(rel(M, "Mauvais Titre (2019) {tmdb-200}"), ""))
    verifier("raison : sans identifiant", "sans identifiant" in fd.get(rel(M, "Sans Id (2018)"), ""))
    verifier("raison : identifiant inconnu de Radarr", "inconnu de Radarr" in fd.get(rel(M, "Inconnu (2017) {tmdb-999}"), ""))
    verifier("raison : identifiant contredit par Radarr", "tmdb 301" in fd.get(rel(M, "Mal Rangé (2016) {tmdb-300}"), ""))
    verifier("raison : .nfo contredit le dossier", "tmdb 401" in fd.get(rel(M, "Nfo Faux (2015) {tmdb-400}"), ""))
    verifier("raison : fiche « adresse » thetvdb contredite par Sonarr (dossier sans identifiant)", "tvdb 801" in fd.get("trident-series/Vieille Série", ""))
    verifier("fiche « adresse » juste et .txt de seance/ : rien à signaler", not any("Adresse" in x for x in fd) and not any("LISEZMOI" in x for x in cats["texte-release"]))
    verifier("titre contredit dans le dossier de Radarr : mention « titre traduit ? »", "titre traduit" in fd.get(rel(M, "Mauvais Titre (2019) {tmdb-200}"), ""))
    verifier("raison : dossier inconnu de Sonarr", "inconnu de Sonarr" in fd.get("trident-series/Perdue", ""))
    verifier("version gardée (« - Version IMAX ») et bons dossiers : pas douteux",
             not any("Version IMAX" in x or x in (rel(BON), rel(SERIE)) for x in fd))
    tout = r.stdout + r.stderr + open(J, encoding="utf-8").read() + open(os.path.join(TMP, "rapport", "RAPPORT.md"), encoding="utf-8").read()
    verifier("dossier privé jamais nommé ni lu (écran, JSON, rapport)", PRIVE not in tout and "secret.part" not in tout and "coffre" not in tout)
    verifier("dossier privé compté comme écarté", inv["parcours"]["prives_ecartes"] == 1 and inv["parcours"]["caches_ecartes"] >= 1, inv["parcours"])
    verifier("lien vers un dossier extérieur jamais suivi", "dehors.part" not in tout)
    verifier("corbeille et dossiers cachés de la racine jamais ouverts", "ancien.part" not in tout and "y.tmp" not in tout and "x.tmp" not in tout)
    rap = open(os.path.join(TMP, "rapport", "RAPPORT.md"), encoding="utf-8").read()
    verifier("rapport : compteurs et liste des fiches douteuses avec la raison", "## Compteurs" in rap and "| Dossier | Raison |" in rap and "inconnu de Sonarr" in rap)

    r = lancer("--sans-arr", "--json", J)
    c2 = {e["chemin"] for e in json.load(open(J, encoding="utf-8"))["categories"]["dossier-vide-titre"]}
    verifier("sans Radarr / Sonarr : les dossiers de titres vides ne sont pas jugés (jamais déplacés)",
             r.returncode == 0 and {rel(M, "En Attente (2026) {tmdb-500}"), rel(M, "Abandon (2014)")} <= c2, c2)
    os.remove(J)
    r = lancer(MENAGE_INTERDITS=TMP)
    verifier("racine sous un chemin interdit (Trident, débrideur) : refus, code 2", r.returncode == 2 and "jamais parcouru" in r.stderr, r.stderr)
    r = lancer("--appliquer", "--simuler")
    verifier("--appliquer --simuler : refus, code 2, rien de fait", r.returncode == 2 and photo(sauf=("rapport",)) == AVANT, r.stderr)

    # ---------------------------------------------------------------- appliquer
    r = lancer("--appliquer")
    lots = sorted(os.listdir(CORB)) if os.path.isdir(CORB) else []
    verifier("appliquer : code 0 et un lot daté", r.returncode == 0 and len(lots) == 1 and len(lots[0]) == 15, r.stdout + r.stderr)
    LOT = os.path.join(CORB, lots[0])
    attendus = [rel(BON, "Sous-dossier vide"), rel(SERIE, "Season 02"), rel(M, "Abandon (2014)"), rel(BON, "vieux.part"), rel(BON, "reste.tmp"),
                rel(BON, "vide.jpg"), rel(BON, ".DS_Store"), rel(BON, "Thumbs.db"), rel(BON, "._truc.mkv")]
    verifier("appliquer : les 9 éléments sûrs sont dans la corbeille, au même chemin relatif, et plus à leur place",
             all(os.path.lexists(os.path.join(LOT, x)) and not os.path.lexists(os.path.join(POOL, x)) for x in attendus),
             [x for x in attendus if not os.path.lexists(os.path.join(LOT, x))])
    verifier("appliquer : sous-dossiers vides déplacés avec leur arbre", os.path.isdir(os.path.join(LOT, rel(BON, "Sous-dossier vide"), "niveau2")))
    verifier("appliquer : AUCUNE suppression (même nombre de fichiers, journal à part)", nb_fichiers() == N_AVANT + 1, (nb_fichiers(), N_AVANT))   # + rapport
    restes = ["Bon Film (2020) {tmdb-100}.fr.srt", ".marqueur", "neuf.part", "release.txt", "site.url", "movie.nfo", "Sample/sample.mkv"]
    verifier("appliquer : .srt vide, marqueur caché, .part récent, textes, .nfo et échantillon laissés en place",
             all(os.path.lexists(os.path.join(BON, x)) for x in restes))
    verifier("appliquer : rapport seulement = rien de déplacé (titre en attente, fantôme, .nfo orphelins, fiches douteuses)",
             all(os.path.lexists(p) for p in (os.path.join(M, "En Attente (2026) {tmdb-500}"), os.path.join(POOL, "trailers-trident", "Fantôme (2000)"),
                                              os.path.join(M, "Orphelin Nfo (2013) {tmdb-600}", "movie.nfo"), SERIE + "/Season 01/Série - S01E02.nfo",
                                              os.path.join(M, "Sans Id (2018)", "a.mkv"), os.path.join(POOL, "trident-series", "Perdue", "x.mkv"))))
    verifier("appliquer : dossier privé, dossier caché, cible du lien et corbeille Radarr intacts",
             all(os.path.exists(p) for p in (os.path.join(M, PRIVE, "secret.part"), os.path.join(M, PRIVE, "vide.bin"), os.path.join(M, ".cache", "x.tmp"),
                                             os.path.join(DEHORS, ".DS_Store"), os.path.join(DEHORS, "dehors.part"),
                                             os.path.join(POOL, ".corbeille", "radarr", "ancien.part"), os.path.join(POOL, ".cache-privee-essai", "y.tmp"))))
    jl = [json.loads(l) for l in open(os.path.join(LOT, "journal.jsonl"), encoding="utf-8")]
    verifier("journal : début (garde 7 jours), 9 déplacements, fin",
             jl[0]["action"] == "debut" and jl[0]["garde_jours"] == 7 and sum(1 for l in jl if l["action"] == "deplacement") == 9
             and jl[-1] == {"action": "fin", "deplaces": 9, "refus": 0}, jl[:1] + jl[-1:])
    verifier("journal et écran : dossier privé jamais nommé", PRIVE not in json.dumps(jl, ensure_ascii=False) + r.stdout)
    r = lancer("--appliquer", maintenant=MAINTENANT + 5)
    verifier("second passage : rien à déplacer, pas de nouveau lot", r.returncode == 0 and "Rien à déplacer" in r.stdout and len(os.listdir(CORB)) == 1, r.stdout)

    # ---------------------------------------------------------------- retour
    r = lancer("--retour", "--simuler")
    verifier("retour simulé : annonce 9 éléments, ne remet rien", r.returncode == 0 and "9 élément(s) à remettre" in r.stdout
             and not os.path.lexists(os.path.join(BON, "vieux.part")), r.stdout)
    r = lancer("--retour")
    verifier("retour : code 0, 9 remis", r.returncode == 0 and "9 élément(s) remis en place" in r.stdout, r.stdout + r.stderr)
    verifier("retour : le pool est revenu à l'identique (chemins, tailles, dates des fichiers)",
             photo(sauf=("rapport", os.path.relpath(CORB, TMP))) == AVANT,
             sorted(set(photo(sauf=("rapport", os.path.relpath(CORB, TMP))).items()) ^ set(AVANT.items()))[:6])
    r = lancer("--retour")
    verifier("retour rejoué : rien à refaire, code 0", r.returncode == 0 and "0 élément(s) remis" in r.stdout, r.stdout)

    # ---------------------------------------------------------------- retour : jamais d'écrasement
    r = lancer("--appliquer", maintenant=MAINTENANT + 60)
    lot2 = sorted(os.listdir(CORB))[-1]
    f(os.path.join(BON, "vieux.part"), b"NOUVEAU")
    r = lancer("--retour", lot2)
    verifier("retour : un chemin réapparu n'est pas écrasé (laissé, code 1), le reste est remis",
             r.returncode == 1 and open(os.path.join(BON, "vieux.part"), "rb").read() == b"NOUVEAU"
             and os.path.exists(os.path.join(CORB, lot2, rel(BON, "vieux.part"))) and os.path.exists(os.path.join(BON, "reste.tmp"))
             and "8 élément(s) remis" in r.stdout, r.stdout + r.stderr)
    r = lancer("--retour", "../ailleurs")
    verifier("retour : nom de lot invalide refusé, code 2", r.returncode == 2, r.stderr)

    # ---------------------------------------------------------------- un élément qui change entre l'inventaire et le déplacement
    sys.path.insert(0, os.path.dirname(SCRIPT))
    import importlib.util
    os.environ.update(MENAGE_POOL=POOL, MENAGE_ARR_FICHIER=ARR, MENAGE_MAINTENANT=str(MAINTENANT))
    spec = importlib.util.spec_from_file_location("menage_pool", SCRIPT)
    mp = importlib.util.module_from_spec(spec); spec.loader.exec_module(mp)
    dev = os.lstat(POOL).st_dev
    verifier("garde : un .srt n'est jamais valable, quelle que soit la catégorie",
             mp.encore_valable("zero-octet", BON + "/Bon Film (2020) {tmdb-100}.fr.srt", 0, dev) == "protégé")
    verifier("garde : dossier privé refusé", mp.encore_valable("part-tmp", os.path.join(M, PRIVE, "secret.part"), 0, dev) == "protégé")
    verifier("garde : dossier redevenu non vide refusé", mp.encore_valable("dossier-vide", BON, -10 ** 9, dev) == "n'est plus un dossier vide")
    verifier("garde : hors des zones (corbeille, racine) refusé",
             mp.encore_valable("part-tmp", os.path.join(POOL, ".corbeille", "radarr", "ancien.part"), 0, dev) == "hors des zones traitées"
             and mp.encore_valable("dossier-vide", os.path.join(POOL, "arrivee-disques"), 0, dev) == "hors des zones traitées")
    verifier("garde : trailers-trident jamais traité",
             mp.encore_valable("dossier-vide", os.path.join(POOL, "trailers-trident", "Fantôme (2000)"), 0, dev) == "hors des zones traitées")
    verifier("garde : parent en lien symbolique refusé",
             mp.encore_valable("part-tmp", os.path.join(M, "lien-dossier", "dehors.part"), 0, dev) == "un dossier parent est un lien symbolique")
    verifier("garde : fichier devenu non vide refusé", mp.encore_valable("zero-octet", BON + "/release.txt", 0, dev) == "n'est plus vide")
    verifier("noms neutralisés dans le rapport", "`" not in mp.neutre("a`b|c\nd") and "|" not in mp.neutre("a`b|c\nd") and "\n" not in mp.neutre("a`b|c\nd"))
    verifier("délai de corbeille lu dans config/demandes/app/corbeille.py", mp.jours_corbeille() == 7)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d réussis, %d en échec" % (OK, KO))
sys.exit(1 if KO else 0)
