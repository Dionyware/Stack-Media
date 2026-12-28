#!/usr/bin/env python3
"""doublons-auto-test.py (reprise-20261227, lot essais-fiabilite ; matrice d'audit du 26/12, P2 « doublons sans essai ») : hors ligne.

  1. trident/doublons-auto.py, construire() (fonction pure) : version gérée par Radarr gardée ; version qui apporte une piste (fr, sans
     langue) ou nettement meilleure gardée des deux côtés ; groupes ⛔ et durées très différentes refusés ; copie gérée jamais déplacée ;
     dossiers gardés exprès (« <film> - Version IMAX|VF|longue », « <série> - Version VF » de garder-vf-series) jamais mis en corbeille ;
     film dont jmorin a choisi la version (choix.json, « garder mon choix ») jamais touché ; chemin hors Films/Séries ou qui sort du disque
     jamais retenu ;
  2. doublons-auto.py --appliquer, code réel dans un faux disque temporaire : les fichiers vont SEULEMENT dans la corbeille du même disque
     (.corbeille-doublons/<horodatage>/<chemin relatif>, renommage), aucun fichier supprimé, journal relu par doublons-appliquer.py
     --retour qui remet tout en place ; plafond dépassé ou import en cours = rien déplacé ;
  3. integrite-biblio.py, doublons() : deux vidéos dans le dossier d'un film, deux fichiers pour un épisode, fiche Kodi en double signalés ;
     bonus/bande-annonce non comptés ; dossier voisin « - Version IMAX » non signalé ; rien n'est supprimé ni déplacé.
Aucun vrai disque, aucun service, aucun réseau : faux modules api / trident_lib / lib_commun, dossiers temporaires."""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or detail == "" else " : %s" % (detail,)))


TMP = tempfile.mkdtemp(prefix="doublons-auto-test-")
appels_api, envois = [], []
faux_api = types.ModuleType("api")
faux_api.call = lambda *a, **k: appels_api.append(a[:3]) or ([] if a[1] == "GET" else None)
sys.modules["api"] = faux_api
faux_tl = types.ModuleType("trident_lib")
faux_tl.R, faux_tl.PLAN = TMP + "/disque", TMP + "/plan"
faux_tl.CORB = faux_tl.R + "/.corbeille-doublons"
faux_tl.go = lambda n: "%.1f Go" % (n / 1e9)
faux_tl.radarr_occupe = lambda: False
faux_tl.importeur_en_cours = lambda: False
faux_tl.ntfy = lambda *a, **k: envois.append(a[:2]) or True
faux_tl.kodi_traiter = lambda films, scans, **k: (0, 0, "")
sys.modules["trident_lib"] = faux_tl


def charger(nom, chemin, retirer_main=False):
    src = open(chemin, encoding="utf-8").read()
    if retirer_main:
        assert src.rstrip().endswith("main()")
        src = src.rstrip()[:-len("main()")]
    mod = types.ModuleType(nom)
    mod.__file__ = chemin
    exec(compile(src, chemin, "exec"), mod.__dict__)
    return mod


DA = charger("doublons_auto", os.path.join(SCRIPTS, "trident", "doublons-auto.py"))
CHOIX = TMP + "/choix.json"
if hasattr(DA, "CHOIX"):
    DA.CHOIX = CHOIX


def meta(langues="eng", duree="120"):
    return {"langues_audio": langues, "duree_min": duree}


def version(fichiers, radarr=False, reco=False, classe=5, langues="eng", taille=1000):
    return {"radarr": radarr, "reco": reco, "classe": classe, "meta": meta(langues),
            "fichiers": [{"p": p, "taille": taille, "gere": ("Radarr" if radarr and i == 0 else "")} for i, p in enumerate(fichiers)]}


def groupe_t(gid, tmdb, versions, **x):
    return dict({"id": gid, "tmdb": tmdb, "titre": "Film %s" % gid, "versions": versions}, **x)


def groupe_e(gid, fichiers, gere=(), conflit=False, taille=1000):
    return {"id": gid, "sha256": "s" + gid, "taille": taille, "conflit": conflit,
            "fichiers": [{"p": p, "gere": ("Sonarr" if p in gere else ""), "mt": None} for p in fichiers]}


def construire(g, choisis=None):
    """construire() avec la protection « garder mon choix » quand elle existe (paramètre choisis : {tmdb})."""
    try:
        return DA.construire(g, choisis=choisis or set())
    except TypeError:
        return DA.construire(g)


# ---------------------------------------------------------------- 1. construire()
g = {"E": [], "T": [
    groupe_t("T1", 101, [version(["Films/A (2001)/A.1080p.mkv"], radarr=True, classe=5), version(["Films/Tri/A.720p.mkv"], reco=True, classe=3)]),
    groupe_t("T2", 102, [version(["Films/B/B.vo.mkv"], radarr=True, langues="eng"), version(["Films/Tri/B.vf.mkv"], langues="fre,eng")]),
    groupe_t("T3", 103, [version(["Films/C/C.mkv"], radarr=True, langues="eng"), version(["Films/Tri/C.mkv"], langues="und")]),
    groupe_t("T4", 104, [version(["Films/D/D.720p.mkv"], radarr=True, classe=3), version(["Films/Tri/D.2160p.mkv"], classe=8)]),
    groupe_t("T5", 105, [version(["Films/E/E.mkv"], radarr=True), version(["Films/Tri/E.mkv"])], douteux=True),
    groupe_t("T6", 106, [version(["Films/F/F.mkv"], radarr=True), version(["Films/Tri/F.long.mkv"])], alerte_duree=True),
]}
trash, deux, refus, garde = construire(g)
rels = {t["rel"] for t in trash}
verifier("T : version gérée par Radarr gardée, l'autre (sans piste en plus) en corbeille",
         "Films/Tri/A.720p.mkv" in rels and "Films/A (2001)/A.1080p.mkv" not in rels, sorted(rels))
verifier("T : version qui apporte la VF gardée des deux côtés", "Films/Tri/B.vf.mkv" not in rels and any(d[0] == "T2" for d in deux))
verifier("T : piste sans langue alors que la gardée n'a pas de fr : gardée", "Films/Tri/C.mkv" not in rels and any(d[0] == "T3" for d in deux))
verifier("T : version nettement meilleure non gérée : gardée, à arbitrer", "Films/Tri/D.2160p.mkv" not in rels and any(d[0] == "T4" for d in deux))
verifier("T : groupe ⛔ et durées très différentes refusés, rien en corbeille",
         not rels & {"Films/E/E.mkv", "Films/Tri/E.mkv", "Films/F/F.mkv", "Films/Tri/F.long.mkv"} and {r[0] for r in refus} >= {"T5", "T6"})
verifier("T : aucun fichier géré par Radarr dans la corbeille", not rels & {"Films/A (2001)/A.1080p.mkv", "Films/B/B.vo.mkv", "Films/C/C.mkv", "Films/D/D.720p.mkv"})

g = {"T": [], "E": [
    groupe_e("E1", ["Séries/S/Season 01/S.S01E01.mkv", "Séries/Tri/S.S01E01.mkv"], gere={"Séries/S/Season 01/S.S01E01.mkv"}),
    groupe_e("E2", ["Films/G/G.mkv", "Films/Tri/G.mkv"], conflit=True),
    groupe_e("E3", ["Séries/Tri/S.S01E02.mkv", "Séries/S/Season 01/S.S01E02.mkv"], gere={"Séries/S/Season 01/S.S01E02.mkv"}),
]}
trash, deux, refus, garde = construire(g)
rels = {t["rel"] for t in trash}
verifier("E : copie exacte en trop en corbeille, copie gérée par Sonarr gardée",
         {"Séries/Tri/S.S01E01.mkv"} <= rels and "Séries/S/Season 01/S.S01E01.mkv" not in rels, sorted(rels))
verifier("E : copie gérée jamais déplacée même mal classée (c'est elle qui reste)",
         "Séries/S/Season 01/S.S01E02.mkv" not in rels and "Séries/Tri/S.S01E02.mkv" in rels and "Séries/S/Season 01/S.S01E02.mkv" in garde, sorted(rels))
verifier("E : conflit d'identité refusé", not rels & {"Films/G/G.mkv", "Films/Tri/G.mkv"} and any(r[0] == "E2" for r in refus))

# dossiers gardés exprès : garder-vf-series (« <série> - Version VF », sur le Trident) et garder-les-deux (« <film> - Version IMAX »)
VF = "Séries/Naruto (2002) - Version VF/Season 01/Naruto S01E01.mkv"
IMAX = "Films/Dune (2021) {tmdb-438631} - Version IMAX/Dune.IMAX.mkv"
LONGUE = "Films/Aliens (1986) - Version longue/Aliens.mkv"
g = {"E": [groupe_e("E1", ["Séries/Naruto (2002) - Copie/Naruto S01E01.mkv", VF]),   # la copie gardée exprès est 2e de la liste
           groupe_e("E2", [IMAX, "Films/Tri/Dune.IMAX.mkv"])],
     "T": [groupe_t("T1", 438631, [version(["Films/Dune (2021)/Dune.mkv"], radarr=True, classe=5),
                                   version([IMAX, "Films/Tri/Dune.IMAX.mkv"], classe=5)]),
           groupe_t("T2", 679, [version(["Films/Aliens (1986)/Aliens.mkv"], radarr=True, classe=5, taille=900), version([LONGUE], classe=5)])]}
trash, deux, refus, garde = construire(g)
rels = {t["rel"] for t in trash}
verifier("dossier gardé exprès « - Version VF » (garder-vf-series) : jamais en corbeille, même 2e d'un groupe exact", VF not in rels, sorted(rels))
verifier("dossier gardé exprès « - Version IMAX » : jamais en corbeille (règle T ni copie exacte)", IMAX not in rels, sorted(rels))
verifier("dossier gardé exprès « - Version longue » : jamais en corbeille", LONGUE not in rels, sorted(rels))
verifier("dossiers gardés exprès : les vraies copies en trop partent quand même (corbeille)",
         {"Séries/Naruto (2002) - Copie/Naruto S01E01.mkv", "Films/Tri/Dune.IMAX.mkv"} <= rels, sorted(rels))

# « garder mon choix » : film dont jmorin a choisi la version (choix.json, clé movie:<id Radarr>)
g = {"E": [], "T": [groupe_t("T1", 777, [version(["Films/H/H.mkv"], radarr=True, classe=5), version(["Films/Tri/H.mkv"], classe=5)])]}
trash, deux, refus, garde = construire(g, choisis={777})
verifier("version choisie par jmorin (garder mon choix) : aucune version du film en corbeille", not trash, [t["rel"] for t in trash])
verifier("version choisie : le refus est dit", any(r[0] == "T1" and "choix" in r[1] for r in refus), refus)
trash, _, _, _ = construire(g, choisis={778})
verifier("choix sur un autre film : ce film-ci reste traité", [t["rel"] for t in trash] == ["Films/Tri/H.mkv"], [t["rel"] for t in trash])

# chemins inattendus (fichier de groupes abîmé ou fabriqué)
g = {"T": [], "E": [groupe_e("E1", ["Films/I/I.mkv", "../hors-disque.mkv"]), groupe_e("E2", ["Films/J/J.mkv", "Dossier privé 1/J.mkv"]),
                    groupe_e("E3", ["Films/K/K.mkv", ".corbeille-doublons/20261201-000000/Films/K/K.mkv"])]}
trash, deux, refus, garde = construire(g)
verifier("chemin qui sort du disque, dossier privé, corbeille : jamais retenus", not trash, [t["rel"] for t in trash])

# ---------------------------------------------------------------- 2. --appliquer dans un faux disque
R, PLAN, CORB = faux_tl.R, faux_tl.PLAN, faux_tl.CORB
DA.R, DA.PLAN, DA.CORB = R, PLAN, CORB
os.makedirs(PLAN)


def ecrire(rel, contenu):
    p = R + "/" + rel
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(contenu)
    return p


def inventaire():
    out = {}
    for dp, dn, fn in os.walk(R):
        for f in fn:
            p = os.path.join(dp, f)
            out[os.path.relpath(p, R)] = open(p).read()
    return out


def groupes_reels():
    fs = {"radarr": "Films/L (2010)/L.1080p.mkv", "tri": "Films/Tri/L.720p.mkv", "imax": "Films/M (2019) - Version IMAX/M.mkv",
          "m": "Films/M (2019)/M.mkv", "e1": "Séries/N/Season 01/N.S01E01.mkv", "e2": "Séries/Tri/N.S01E01.mkv"}
    for k, rel in fs.items():
        ecrire(rel, "contenu " + ("N.S01E01" if k in ("e1", "e2") else k))
    t = lambda rel: os.path.getsize(R + "/" + rel)
    mt = lambda rel: int(os.stat(R + "/" + rel).st_mtime)
    T = [{"id": "T1", "tmdb": 1, "titre": "L (2010)", "versions": [
              {"radarr": True, "reco": True, "classe": 5, "meta": meta(), "fichiers": [{"p": fs["radarr"], "taille": t(fs["radarr"]), "gere": "Radarr"}]},
              {"radarr": False, "reco": False, "classe": 3, "meta": meta(), "fichiers": [{"p": fs["tri"], "taille": t(fs["tri"]), "gere": ""}]}]},
         {"id": "T2", "tmdb": 2, "titre": "M (2019)", "versions": [
              {"radarr": True, "reco": True, "classe": 5, "meta": meta(), "fichiers": [{"p": fs["m"], "taille": t(fs["m"]), "gere": "Radarr"}]},
              {"radarr": False, "reco": False, "classe": 5, "meta": meta(), "fichiers": [{"p": fs["imax"], "taille": t(fs["imax"]), "gere": ""}]}]}]
    E = [{"id": "E1", "sha256": "x", "taille": t(fs["e1"]), "conflit": False,
          "fichiers": [{"p": fs["e1"], "gere": "Sonarr", "mt": mt(fs["e1"])}, {"p": fs["e2"], "gere": "", "mt": mt(fs["e2"])}]}]
    json.dump({"genere": time.strftime("%Y-%m-%dT%H:%M:%S"), "E": E, "T": T}, open(PLAN + "/doublons-groupes.json", "w"), ensure_ascii=False)
    return fs


def lancer(*args):
    sys.argv = ["doublons-auto.py"] + list(args)
    o = io.StringIO()
    with contextlib.redirect_stdout(o):
        try:
            rc = DA.main()
        except SystemExit as e:
            rc = e.code
    return rc, o.getvalue()


fs = groupes_reels()
avant = inventaire()
rc, sortie = lancer("--simuler")
verifier("simulation : rien déplacé", rc == 0 and inventaire() == avant and not os.path.exists(CORB), sortie[-300:])
rc, sortie = lancer("--appliquer", "--plafond-fichiers", "1")
verifier("plafond dépassé : rien déplacé, avertissement", rc == 3 and inventaire() == avant and envois, sortie[-300:])
faux_tl.importeur_en_cours = DA.importeur_en_cours = lambda: True
rc, sortie = lancer("--appliquer")
verifier("import en cours : abandon, rien déplacé", rc not in (0, None) and inventaire() == avant)
DA.importeur_en_cours = lambda: False
rc, sortie = lancer("--appliquer")
apres = inventaire()
horos = os.listdir(CORB) if os.path.isdir(CORB) else []
verifier("appliquer : terminé", rc == 0 and len(horos) == 1, sortie[-400:])
horo = horos[0] if horos else "?"
dans_corb = {k[len(".corbeille-doublons/" + horo + "/"):] for k in apres if k.startswith(".corbeille-doublons/")}
verifier("appliquer : seulement la version en trop et la copie exacte, rangées dans la corbeille du même disque au même chemin relatif",
         dans_corb == {fs["tri"], fs["e2"]}, sorted(dans_corb))
verifier("appliquer : aucun fichier supprimé (mêmes contenus, déplacés seulement)",
         sorted(apres.values()) == sorted(avant.values()) and len(apres) == len(avant))
verifier("appliquer : fichiers gérés et dossier gardé exprès en place", all(k in apres for k in (fs["radarr"], fs["m"], fs["imax"], fs["e1"])))
verifier("appliquer : même système de fichiers que le disque (renommage, pas de copie)",
         os.stat(CORB).st_dev == os.stat(R + "/Films").st_dev)
jl = [json.loads(l) for l in open(PLAN + "/doublons-journal-%s.jsonl" % horo)] if horos else []
verifier("journal : une ligne par fichier déplacé, retour possible", sorted(l["rel"] for l in jl) == sorted([fs["tri"], fs["e2"]]) and all(l["auto"] for l in jl))
# retour par l'outil de l'opérateur (doublons-appliquer.py --retour), sur le journal écrit par doublons-auto
DAP = charger("doublons_appliquer", os.path.join(SCRIPTS, "trident", "doublons-appliquer.py"), retirer_main=True)
DAP.R, DAP.CORB, DAP.P = R, CORB, PLAN
with contextlib.redirect_stdout(io.StringIO()):
    DAP.retour(horo)
remis = {k: v for k, v in inventaire().items()}
verifier("retour : tout est remis à sa place", remis == avant, sorted(set(remis) ^ set(avant)))
# « garder mon choix » lu par main() : choix.json (clé movie:<id Radarr>) + liste des films du faux Radarr
shutil.rmtree(R); shutil.rmtree(PLAN); os.makedirs(PLAN)
fs = groupes_reels()
avant = inventaire()
json.dump({"movie:10": {"titre": "L", "depuis": "2026-12-20"}}, open(CHOIX, "w"))
faux_api.call = lambda *a, **k: appels_api.append(a[:3]) or ([{"id": 10, "tmdbId": 1}] if a[:3] == ("radarr", "GET", "/movie") else [] if a[1] == "GET" else None)
rc, sortie = lancer("--appliquer")
dans_corb = {k.split("/", 2)[2] for k in inventaire() if k.startswith(".corbeille-doublons/")}
verifier("main : film « garder mon choix » (movie:10 = tmdb 1) laissé entier, la copie exacte de la série part seule",
         rc == 0 and dans_corb == {fs["e2"]} and fs["tri"] in inventaire(), sorted(dans_corb))
shutil.rmtree(R); shutil.rmtree(PLAN); os.makedirs(PLAN)
fs = groupes_reels()
avant = inventaire()
open(CHOIX, "w").write("{abîmé")
rc, sortie = lancer("--appliquer")
verifier("main : choix.json illisible = abandon en --appliquer, rien déplacé", rc not in (0, None) and inventaire() == avant, sortie[-200:])
json.dump({"movie:10": {}}, open(CHOIX, "w"))
def panne(*a, **k):
    raise OSError("Radarr injoignable")
faux_api.call = panne
rc, sortie = lancer("--appliquer")
verifier("main : Radarr injoignable alors qu'il y a des choix = abandon, rien déplacé", rc not in (0, None) and inventaire() == avant)
verifier("aucun appel réseau autre que le faux Radarr", all(a[0] in ("radarr", "sonarr") for a in appels_api))

# ---------------------------------------------------------------- 3. integrite-biblio.py, doublons()
spec = importlib.util.spec_from_file_location("integ", os.path.join(SCRIPTS, "integrite-biblio.py"))
IB = importlib.util.module_from_spec(spec)
sys.path.insert(0, SCRIPTS)
spec.loader.exec_module(IB)
B = TMP + "/biblio"
IB.RACINES = [("/data/library/movies/", B + "/movies/"), ("/data/library/tv/", B + "/tv/")]
IB.RELEVE = TMP + "/releve.json"


def fic(rel):
    p = B + "/" + rel
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write("x")


for rel in ("movies/Deux (2000)/Deux.1080p.mkv", "movies/Deux (2000)/Deux.720p.mkv",
            "movies/Un (2001)/Un.mkv", "movies/Un (2001)/Un-trailer.mkv", "movies/Un (2001)/Un.sample.mkv",
            "movies/Garde (2019) {tmdb-9}/Garde.mkv", "movies/Garde (2019) {tmdb-9} - Version IMAX/Garde.IMAX.mkv",
            "tv/Serie/Season 01/Serie S01E01.mkv", "tv/Serie/Season 01/Serie S01E01 copie.mkv", "tv/Serie/Season 01/Serie S01E02.mkv"):
    fic(rel)
json.dump({"films": [{"tmdb": 5, "titre": "Cinq", "annee": 2005}, {"tmdb": 5, "titre": "Cinq", "annee": 2005}, {"tmdb": 6, "titre": "Six"}]},
          open(IB.RELEVE, "w"))
items = [{"cle": "m:1", "type": "movie", "dossier": "/data/library/movies/Deux (2000)", "titre": "Deux", "tmdb": 1},
         {"cle": "m:2", "type": "movie", "dossier": "/data/library/movies/Un (2001)", "titre": "Un", "tmdb": 2},
         {"cle": "m:9", "type": "movie", "dossier": "/data/library/movies/Garde (2019) {tmdb-9}", "titre": "Garde", "tmdb": 9},
         {"cle": "e:1", "type": "episode", "dossier": "/data/library/tv/Serie", "titre": "Serie S01E01", "tmdb": 3,
          "chemin": "/data/library/tv/Serie/Season 01/Serie S01E01.mkv"},
         {"cle": "e:2", "type": "episode", "dossier": "/data/library/tv/Serie", "titre": "Serie S01E02", "tmdb": 3,
          "chemin": "/data/library/tv/Serie/Season 01/Serie S01E02.mkv"},
         {"cle": "m:x", "type": "movie", "dossier": "/data/library/movies/../../etc", "titre": "Hors", "tmdb": 8}]
avant_b = sorted(os.path.relpath(os.path.join(dp, f), B) for dp, dn, fn in os.walk(B) for f in fn)
pb = IB.doublons(items)
verifier("integrite doublons() : deux vidéos dans le dossier d'un film signalées", pb.get("m:1", {}).get("cat") == "doublon", pb.get("m:1"))
verifier("integrite doublons() : bonus et bande-annonce non comptés", "m:2" not in pb, pb.get("m:2"))
verifier("integrite doublons() : dossier voisin « - Version IMAX » gardé exprès non signalé", "m:9" not in pb, pb.get("m:9"))
verifier("integrite doublons() : deux fichiers pour le même épisode signalés (clé de l'épisode)", pb.get("e:1", {}).get("cat") == "doublon" and "e:2" not in pb,
         sorted(pb))
verifier("integrite doublons() : fiche Kodi en double signalée, à la main", pb.get("k:5", {}).get("proposition", "").endswith("à la main") and "k:6" not in pb)
verifier("integrite doublons() : dossier hors racines (« .. ») ignoré", "m:x" not in pb)
verifier("integrite doublons() : propose seulement, rien supprimé ni déplacé",
         sorted(os.path.relpath(os.path.join(dp, f), B) for dp, dn, fn in os.walk(B) for f in fn) == avant_b
         and all("à la main" in p["proposition"] for p in pb.values()))

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
