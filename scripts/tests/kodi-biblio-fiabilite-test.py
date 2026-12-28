#!/usr/bin/env python3
"""Essais HORS LIGNE de la fiabilité de la file de la bibliothèque Kodi (scripts/kodi-biblio-file.py, reprise-20261227) :
  - reprise de la rotation à 4 Mo du producteur (biblio-file.jsonl.1), même sous KODI-VERROU ou pendant une lecture, sans toucher Kodi ;
  - essais bornés par dossier, file des rebuts (biblio-file.rejets.jsonl), dossiers sains traités malgré un dossier en échec ;
  - aucun essai compté quand Kodi ne répond plus ou qu'une lecture démarre ; garde KODI-VERROU et lecture inchangées ;
  - audits-20261227 : pays et genres en français des seules fiches nouvelles (tr() de kodi-pays-genres-fr.py, valeur d'avant au journal).
Faux Kodi EN MÉMOIRE (la fonction rpc du module est remplacée) et dossier temporaire : ni la box, ni la télé, ni le réseau, ni les vrais disques.
usage : python3 -I kodi-biblio-fiabilite-test.py    (KODI_BIBLIO_SCRIPT=chemin : essayer une autre copie du script)"""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, time
ICI = os.path.dirname(os.path.abspath(__file__))
S = os.path.dirname(ICI)
SRC = os.environ.get("KODI_BIBLIO_SCRIPT", S + "/kodi-biblio-file.py")
sys.path[:0] = [S]
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:400] if detail and not cond else ""))


T = tempfile.mkdtemp(prefix="kodi-biblio-fiab-")
os.environ["BOX_ABSENCE_INTERRUPTEUR"] = T + "/BOX-ABSENTE"
sp = importlib.util.spec_from_file_location("kb_fiab", SRC); KB = importlib.util.module_from_spec(sp); sys.modules["kb_fiab"] = KB; sp.loader.exec_module(KB)
DATA, JOURNAL = T + "/data", T + "/journal"
KB.PILE, KB.FILES, KB.VERROU, KB.JOURNAL, KB.ECHECS = T, [DATA + "/biblio-file.jsonl", DATA + "/biblio-signalements.jsonl"], T + "/KODI-VERROU", JOURNAL, JOURNAL + "/echecs"
KB.HOTES = ["faux-kodi"]
KB.REGROUPEMENT = 0
KB.time.sleep = lambda s: None
KB.verrous.surveiller = lambda *a, **k: True
SMB = "smb://10.0.0.10/media/movies/"
REJETS, REPRISE, ROT = DATA + "/biblio-file.rejets.jsonl", DATA + "/biblio-file-reprise.jsonl", DATA + "/biblio-file.jsonl.1"


class Kodi:
    def __init__(s): s.vider()
    def vider(s):
        s.appels, s.casses, s.lecture, s.muet, s.lecture_apres = [], set(), False, False, None
    def rpc(s, m, p=None, timeout=60):
        s.appels.append((m, p or {}))
        if s.muet: raise OSError("Kodi injoignable (faux)")
        if m == "JSONRPC.Ping": return "pong"
        if m == "Player.GetActivePlayers": return [{"playerid": 1}] if s.lecture else []
        if m == "XBMC.GetInfoBooleans": return {"Library.IsScanningVideo": False}
        if m in ("VideoLibrary.GetMovies", "VideoLibrary.GetEpisodes"):
            d = (p or {}).get("filter", {}).get("value", "")
            if d in s.casses: raise RuntimeError("erreur Kodi (fausse) sur " + d)
            return {"movies": []} if m.endswith("Movies") else {"episodes": []}
        if m == "VideoLibrary.Scan":
            if s.lecture_apres and p["directory"] == s.lecture_apres: s.lecture = True
            return "OK"
        return "OK"
    def scans(s): return [p["directory"] for m, p in s.appels if m == "VideoLibrary.Scan"]
    def ecritures(s): return [m for m, _ in s.appels if m.startswith("VideoLibrary.") and not m.startswith("VideoLibrary.Get")]


K = Kodi()
KB.rpc = K.rpc


def neuf():
    for d in ("data", "journal"): shutil.rmtree(T + "/" + d, ignore_errors=True)
    os.makedirs(DATA); os.makedirs(JOURNAL)
    for f in (KB.VERROU,):
        if os.path.exists(f): os.unlink(f)
    K.vider()


def ligne(titre, **x):
    return json.dumps(dict({"t": 1, "genre": "movie", "ev": "Download", "dossier": "/data/library/movies/" + titre,
                            "nouveaux": ["/data/library/movies/%s/%s.mkv" % (titre, titre)], "anciens": [], "upgrade": False}, **x)) + "\n"


def ecrire(chemin, texte, mode="a"):
    with open(chemin, mode, encoding="utf-8") as f: f.write(texte)
    os.utime(chemin, (time.time() - 120, time.time() - 120))


def lancer(arg="--appliquer"):
    sys.argv = ["essai", arg]; out = io.StringIO(); err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = KB.main()
    return code, out.getvalue() + err.getvalue()


def lignes(chemin):
    return [json.loads(l) for l in open(chemin, encoding="utf-8")] if os.path.exists(chemin) else []


def faits():
    return sorted(f for f in os.listdir(JOURNAL) if ".fait-" in f)


print("1. rotation à 4 Mo du producteur (biblio-file.jsonl.1)")
neuf(); ecrire(ROT, ligne("Film A") + ligne("Film B"))
code, out = lancer()
verif("rotation reprise : .1 vidé", not os.path.exists(ROT), os.listdir(DATA))
verif("rotation traitée : les deux dossiers analysés", sorted(K.scans()) == [SMB + "Film A/", SMB + "Film B/"], K.scans())
verif("file de reprise archivée sous le nom lu par kodi-rattrapage (biblio-file.jsonl.fait-*)",
      len(faits()) == 1 and faits()[0].startswith("biblio-file.jsonl.fait-") and len(lignes(JOURNAL + "/" + faits()[0])) == 2, faits())
verif("code 0, KODI-VERROU rendu", code == 0 and not os.path.exists(KB.VERROU), (code, out))

neuf(); ecrire(KB.FILES[0], ligne("Film C")); ecrire(ROT, ligne("Film D"))
code, out = lancer()
verif("file et rotation dans le même passage : une seule archive, deux lignes",
      len(faits()) == 1 and len(lignes(JOURNAL + "/" + faits()[0])) == 2 and sorted(K.scans()) == [SMB + "Film C/", SMB + "Film D/"], (faits(), K.scans()))

neuf(); ecrire(KB.VERROU, "soiree-maison 2026-12-27 20:00 (visionnage : ne rien écrire sur Kodi)\n", "w"); ecrire(ROT, ligne("Film E"))
code, out = lancer()
verif("sous KODI-VERROU d'un autre : rotation mise à l'abri dans la file de reprise", not os.path.exists(ROT) and len(lignes(REPRISE)) == 1, os.listdir(DATA))
verif("sous KODI-VERROU d'un autre : aucun appel à Kodi", K.appels == [], K.appels)
verif("sous KODI-VERROU d'un autre : verrou intact", open(KB.VERROU).read().startswith("soiree-maison"))
os.unlink(KB.VERROU); os.utime(REPRISE, (time.time() - 120, time.time() - 120))
code, out = lancer()
verif("verrou rendu : la file de reprise est traitée", K.scans() == [SMB + "Film E/"] and not os.path.exists(REPRISE), (K.scans(), os.listdir(DATA)))

neuf(); K.lecture = True; ecrire(ROT, ligne("Film F"))
code, out = lancer()
verif("pendant une lecture : rotation mise à l'abri, aucune écriture sur Kodi, verrou non pris",
      not os.path.exists(ROT) and len(lignes(REPRISE)) == 1 and K.ecritures() == [] and not os.path.exists(KB.VERROU), (K.appels, os.listdir(DATA)))

neuf(); ecrire(ROT, ligne("Film G"))
code, out = lancer("--simuler")
verif("simulation : .1 lu mais jamais déplacé, aucune écriture", os.path.exists(ROT) and K.ecritures() == [] and "Film G" in out, (out, K.appels))

neuf(); ecrire(ROT + ".prise-1-1", ligne("Film H")[:-1])     # arrêt brutal entre renommage et ajout, dernière ligne sans fin de ligne
ecrire(REPRISE, ligne("Film I"))
code, out = lancer()
verif("reste d'un arrêt brutal (.prise-*) repris, ligne sans fin de ligne complétée",
      sorted(K.scans()) == [SMB + "Film H/", SMB + "Film I/"] and not [f for f in os.listdir(DATA) if ".prise-" in f], (K.scans(), os.listdir(DATA)))

print("2. essais bornés et file des rebuts")
neuf(); K.casses = {SMB + "Film X/"}
ecrire(KB.FILES[0], ligne("Film X") + ligne("Film Y"))
if os.geteuid() == 0: os.chown(DATA, 985, 966)
code, out = lancer()
verif("passage 1 : le dossier sain est traité malgré le dossier en échec", K.scans() == [SMB + "Film Y/"], K.scans())
q = lignes(KB.FILES[0])
verif("passage 1 : seule la ligne en échec revient, essais = 1, sans champ interne", len(q) == 1 and q[0].get("essais") == 1 and "_source" not in q[0]
      and q[0]["dossier"].endswith("Film X"), q)
verif("passage 1 : code 0 (pas encore d'alerte), compteur d'échecs = 1", code == 0 and open(KB.ECHECS).read() == "1", (code, out))
if os.geteuid() == 0:
    st = os.stat(KB.FILES[0])
    verif("ligne remise : fichier recréé au propriétaire du dossier (compte media), pas root", (st.st_uid, st.st_gid) == (985, 966), (st.st_uid, st.st_gid))
codes = [code]
for i in range(2, KB.ESSAIS_MAX + 1):
    os.utime(KB.FILES[0], (time.time() - 120, time.time() - 120)); K.appels = []
    c, out = lancer(); codes.append(c)
    if i < KB.ESSAIS_MAX:
        verif("passage %d : le dossier sain n'est pas rejoué, essais = %d" % (i, i), K.scans() == [] and lignes(KB.FILES[0])[0].get("essais") == i,
              (K.scans(), lignes(KB.FILES[0])))
verif("passage %d : ligne au rebut, file vide" % KB.ESSAIS_MAX, not lignes(KB.FILES[0]) and len(lignes(REJETS)) == 1, (lignes(KB.FILES[0]), lignes(REJETS)))
r = lignes(REJETS)[0] if lignes(REJETS) else {}
verif("rebut : ligne d'origine rejouable, raison et source", r.get("ligne", {}).get("dossier", "").endswith("Film X") and "erreur Kodi" in r.get("raison", "")
      and r.get("source") == "biblio-file.jsonl.traitement", r)
verif("alertes : 3e échec consécutif puis rebut seulement (code 1), pas une par minute", codes == [0, 0, 1, 0, 1], codes)
K.casses = set(); ecrire(KB.FILES[0], ligne("Film Z")); c, out = lancer()
verif("passage réussi ensuite : compteur d'échecs remis à zéro", c == 0 and not os.path.exists(KB.ECHECS), (c, out))

neuf(); K.casses = {SMB + "Film X/"}; ecrire(KB.FILES[0], ligne("Film X", essais=KB.ESSAIS_MAX - 1))
orig = K.rpc
def muet_apres_echec(m, p=None, timeout=60):
    if m == "JSONRPC.Ping" and any(a == "VideoLibrary.GetMovies" for a, _ in K.appels): raise OSError("box éteinte (fausse)")
    return orig(m, p, timeout)
KB.rpc = muet_apres_echec
code, out = lancer()
KB.rpc = orig
q = lignes(KB.FILES[0])
verif("Kodi muet après l'échec : rien compté, rien au rebut, ligne remise", len(q) == 1 and q[0].get("essais") == KB.ESSAIS_MAX - 1 and not os.path.exists(REJETS), (q, out))

neuf(); ecrire(KB.FILES[0], "pas du json\n" + "[1, 2]\n" + json.dumps({"genre": "movie", "dossier": 5}) + "\n" + ligne("Film S"))
code, out = lancer()
verif("lignes illisibles ou mal formées : au rebut, le reste est traité", K.scans() == [SMB + "Film S/"] and len(lignes(REJETS)) == 3, (K.scans(), lignes(REJETS)))
verif("lignes mal formées : une alerte (code 1), file vide", code == 1 and not lignes(KB.FILES[0]), (code, out))

print("3. lecture et verrou : comportement inchangé")
neuf(); K.lecture_apres = SMB + "Film L1/"
ecrire(KB.FILES[0], ligne("Film L1") + ligne("Film L2", essais=2))
code, out = lancer()
q = lignes(KB.FILES[0])
verif("lecture démarrée pendant le passage : arrêt avant le dossier suivant", K.scans() == [SMB + "Film L1/"], K.scans())
verif("lecture démarrée : le dossier non traité revient sans essai compté, le traité n'est pas rejoué",
      len(q) == 1 and q[0]["dossier"].endswith("Film L2") and q[0].get("essais") == 2, q)
verif("lecture démarrée : verrou rendu", not os.path.exists(KB.VERROU))

neuf(); ecrire(KB.FILES[0], ligne("Film V"))
vu = []
def espion(m, p=None, timeout=60):
    if m == "VideoLibrary.Scan": vu.append(open(KB.VERROU).read() if os.path.exists(KB.VERROU) else "")
    return orig(m, p, timeout)
KB.rpc = espion; code, out = lancer(); KB.rpc = orig
verif("KODI-VERROU posé par kodi-biblio-file pendant l'analyse, puis rendu", vu and vu[0].startswith("kodi-biblio-file") and not os.path.exists(KB.VERROU), vu)

neuf(); ecrire(KB.FILES[0], ligne("Film W")); K.muet = True
code, out = lancer()
verif("box injoignable : file conservée telle quelle, rien d'autre", lignes(KB.FILES[0])[0].get("essais") is None and not os.path.exists(REJETS) and code == 0, out)

neuf(); ecrire(KB.FILES[0], ligne("Film O")); ecrire(KB.FILES[0] + ".traitement", ligne("Film P"))
code, out = lancer()
verif("file orpheline (.traitement d'un arrêt brutal) remise puis traitée", sorted(K.scans()) == [SMB + "Film O/", SMB + "Film P/"], K.scans())

neuf(); ecrire(KB.FILES[0], ligne("Film E1")); ecrire(ROT, ligne("Film E2")); ecrire(REJETS, json.dumps({"ligne": {}}) + "\n")
sys.argv = ["essai", "--etat"]; out = io.StringIO()
with contextlib.redirect_stdout(out): KB.main()
verif("--etat : file, reprise, rotation et rebuts comptés", all(x in out.getvalue() for x in ("biblio-file.jsonl : 1", "biblio-file.jsonl.1 : 1", "biblio-file.rejets.jsonl : 1",
                                                                                          "biblio-file-reprise.jsonl : 0")), out.getvalue())

print("4. pays et genres en français des fiches nouvelles (audits-20261227)")
t = KB.tables_fr()
verif("tables de kodi-pays-genres-fr.py chargées sans secret ni box", t is not None and "Japan" in t.PAYS and "Drama" in t.GENRES)
verif("tr() : traduction, valeur inconnue gardée, doublons fusionnés, liste vide", t.tr(["Drama", "Drame", "Kids", "Children", "Inconnu"], t.GENRES)
      == ["Drame", "Kids", "Children", "Inconnu"] and t.tr(None, t.PAYS) == [] and t.tr(["Japan", "Atlantide"], t.PAYS) == ["Japon", "Atlantide"])
# audits-20261227 (reprise après contre-vérification) : aucun genre des listes du profil Enfants n'est traduit hors de ces listes
import ast
kit = open(os.path.join(os.path.dirname(S), "plan/am6b/kit/profil-enfants/construire.py"), encoding="utf-8").read()
g_enfants = next(ast.literal_eval(n.value) for n in ast.walk(ast.parse(kit)) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "GENRES")
verif("profil Enfants : chaque genre de ses listes (construire.py) reste dans ces listes une fois traduit", "Kids" in g_enfants
      and all(set(t.tr([g], t.GENRES)) <= set(g_enfants) for g in g_enfants), [(g, t.tr([g], t.GENRES)) for g in g_enfants])
neuf(); ecrire(KB.FILES[0], ligne("Film FR"))
analyse = []
def avec_fiches(m, p=None, timeout=60):
    if m == "VideoLibrary.Scan": analyse.append(1)
    if m == "VideoLibrary.GetMovies":
        K.appels.append((m, p or {}))
        f = [{"movieid": 5, "file": "nfs://ailleurs/ancien.mkv", "title": "Ancien", "genre": ["Drama"], "country": ["Japan"]}]
        if analyse:
            f += [{"movieid": 42, "file": SMB + "Film FR/Film FR.mkv", "title": "Film FR", "genre": ["Drama", "Kids"], "country": ["Japan", "Atlantide"]},
                  {"movieid": 43, "file": SMB + "Film FR/Bonus.mkv", "title": "Déjà FR", "genre": ["Drame"], "country": ["France"]}]
        return {"movies": f}
    return orig(m, p, timeout)
KB.rpc = avec_fiches; code, out = lancer(); KB.rpc = orig
ecr = [(m, p) for m, p in K.appels if m == "VideoLibrary.SetMovieDetails"]
verif("fiche nouvelle : country et genre seuls, en français", ecr == [("VideoLibrary.SetMovieDetails", {"movieid": 42, "genre": ["Drame", "Kids"],
                                                                                                     "country": ["Japon", "Atlantide"]})], ecr)
verif("fiche déjà connue avant l'analyse ou déjà en français : jamais réécrite", not any(p.get("movieid") in (5, 43) for _, p in ecr), ecr)
jl = [json.loads(l) for f in os.listdir(JOURNAL) if f.endswith(".jsonl") and ".fait-" not in f for l in open(JOURNAL + "/" + f, encoding="utf-8")]
verif("valeur d'avant au journal", any(x.get("francise") == "movie" and x.get("id") == 42 and x["avant"] == {"genre": ["Drama", "Kids"], "country": ["Japan", "Atlantide"]}
                                       for x in jl), jl)
verif("francisé sous KODI-VERROU, verrou rendu, code 0", code == 0 and not os.path.exists(KB.VERROU), (code, out))
K.vider(); j = io.StringIO()
def series(m, p=None, timeout=60):
    K.appels.append((m, p or {}))
    if m == "VideoLibrary.GetTVShowDetails": return {"tvshowdetails": {"tvshowid": p["tvshowid"], "title": "S", "genre": ["Sci-Fi & Fantasy", "Animation"]}}
    return "OK"
KB.rpc = series
n = KB.franciser("tv", [{"_id": 1, "tvshowid": 9}], [{"_id": 1, "tvshowid": 9}, {"_id": 2, "tvshowid": 3}, {"_id": 3, "tvshowid": 3}, {"_id": 4, "tvshowid": -1}], j)
KB.rpc = orig
verif("série nouvelle : genre seul, une écriture par série", n == 1 and [x for x in K.appels if x[0] == "VideoLibrary.SetTVShowDetails"]
      == [("VideoLibrary.SetTVShowDetails", {"tvshowid": 3, "genre": ["Science-Fiction & Fantastique", "Animation"]})], K.appels)
verif("série : valeur d'avant au journal", '"avant": {"genre": ["Sci-Fi & Fantasy", "Animation"]}' in j.getvalue(), j.getvalue())
K.vider(); KB.rpc = series                              # audits-20261227 (reprise) : série déjà connue avant l'analyse, nouvel épisode
n = KB.franciser("tv", [{"_id": 1, "tvshowid": 3}], [{"_id": 1, "tvshowid": 3}, {"_id": 2, "tvshowid": 3}], io.StringIO())
KB.rpc = orig
verif("série déjà connue (un épisode avant l'analyse) : jamais réécrite, rien demandé à Kodi", n == 0 and K.appels == [], K.appels)
K.vider(); KB._TABLES_FR, garde = None, KB.PAYS_GENRES_FR
KB.PAYS_GENRES_FR = T + "/absent.py"; KB.rpc = series
n = KB.franciser("tv", [], [{"_id": 2, "tvshowid": 3}], io.StringIO())
KB.rpc, KB.PAYS_GENRES_FR, KB._TABLES_FR = orig, garde, None
verif("tables illisibles : rien écrit, rien demandé à Kodi", n == 0 and K.appels == [], K.appels)

shutil.rmtree(T, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
