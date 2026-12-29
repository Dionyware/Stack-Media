#!/usr/bin/env python3
"""contre-lecture-st-20261229 (I3) : bazarr-arrivees.py tient sous le délai de son unité et ne fait plus d'alerte pour un Bazarr arrêté.
  1. Bazarr muet pendant une lecture (GET) : une ligne au journal, rien d'écrit, rien de demandé, code 0 ;
  2. délai d'une demande 120 s au plus ; pire cas (toutes les demandes sans réponse) sous le TimeoutStartSec de l'unité ; lectures
     lentes : arrêt propre quand le budget est épuisé, le reste est repris au passage suivant ;
  3. une demande restée sans réponse (« echec-delai ») est reprise UNE fois ; un refus de Bazarr (« echec ») ne l'est pas ;
  4. bazarr-series-vo.py et bazarr-prioritaires.py sautent un épisode dont le français a été demandé à l'arrivée depuis moins de 24 h
     (lecture seule de l'état de bazarr-arrivees, aucune recherche de plus).
HORS LIGNE : faux Bazarr en mémoire, horloge simulée, dossiers temporaires, aucun réseau, aucune attente réelle."""
import http.client, importlib.util, inspect, json, os, re, sys, tempfile, time, urllib.error

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
TMP = tempfile.mkdtemp(prefix="bazarr-arrivees-")
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
os.environ.update(ST_TRADUIRE_ETAT=TMP + "/st", BAZARR_ARRIVEES_ETAT=TMP + "/arr", BAZARR_SERIES_VO_ETAT=TMP + "/svo", BAZARR_VO_ETAT=TMP + "/vo",
                  ST_TRADUIRE_PRIO_SERIES=TMP + "/prio-series.json", ST_TRADUIRE_MA_LISTE=TMP + "/ma-liste.json", ST_TRADUIRE_OCR=TMP + "/ocr",
                  ST_TRADUIRE_CALAGE=TMP + "/calage-journal.json", RECALER_JOURNAL=TMP + "/recales.jsonl", BAZARR_PRIO_ETAT=TMP + "/prio.json")
sys.path.insert(0, SCRIPTS)
import lib_commun as lc   # noqa: E402
if os.path.realpath(SCRIPTS) != "/srv/media-stack/scripts":
    lc.RACINE, lc.SCRIPTS_REELS = "/srv/media-stack", os.path.realpath(SCRIPTS) + "/"
ko = 0


def verif(nom, ok, detail=""):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "   %s" % (str(detail)[:500],)))


def charge(nom, fic):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(SCRIPTS, fic))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


ba = charge("bazarr_arrivees", "bazarr-arrivees.py")
BIB = TMP + "/bib"
os.makedirs(BIB + "/Serie")
ba.st.HOTE_VERS_CONTENEUR = ((BIB, "/data/bib"),)
MAINT = time.time()
VW, DET = {"e": [], "m": []}, {"e": {}, "m": {}}
PATCHS, JOURNAL, DORMI = [], [], []
H = {"t": 0.0, "get": 0.0, "panne": None, "patch": "ok"}      # horloge simulée (s), coût d'une lecture, panne des lectures, issue des demandes


class FauxBazarr:
    h = {}

    def get(self, chemin, params=None):
        H["t"] += H["get"]
        if H["panne"] is not None and (H["panne"][0] is None or H["panne"][0] == chemin):
            raise H["panne"][1]
        if chemin == "/api/episodes/wanted":
            return {"data": VW["e"]}
        if chemin == "/api/movies/wanted":
            return {"data": VW["m"]}
        if chemin == "/api/episodes":
            return {"data": [DET["e"][i] for i in params["episodeid[]"] if i in DET["e"]]}
        if chemin == "/api/movies":
            return {"data": [DET["m"][i] for i in params["radarrid[]"] if i in DET["m"]]}
        raise AssertionError(chemin)

    def __getattr__(self, nom):
        raise AssertionError("appel Bazarr interdit : %s" % nom)


def faux_http(url, entetes=None, methode="GET", donnees=None, delai=60):
    PATCHS.append((methode, url, delai))
    quoi = H["patch"](url) if callable(H["patch"]) else H["patch"]
    if quoi == "ok":
        H["t"] += 5
        return 204, None
    if quoi == "délai":
        H["t"] += delai                                       # sans réponse : tout le délai est consommé
        raise TimeoutError("timed out")
    H["t"] += 1
    raise quoi


def voulu_ep(i, serie, num, age_s=1800, langues=("fr", "en")):
    p = os.path.join(BIB, "Serie", "e%d.mkv" % i)
    open(p, "w").close(); os.utime(p, (MAINT - age_s, MAINT - age_s))
    VW["e"].append({"sonarrEpisodeId": i, "sonarrSeriesId": 9, "seriesTitle": serie, "episode_number": num,
                    "missing_subtitles": [{"code2": l, "forced": False} for l in langues]})
    DET["e"][i] = {"sonarrEpisodeId": i, "path": "/data/bib/Serie/e%d.mkv" % i}


def remise_a_zero():
    VW["e"].clear(); VW["m"].clear(); DET["e"].clear(); DET["m"].clear(); PATCHS.clear(); JOURNAL.clear(); DORMI.clear()
    H.update(t=0.0, get=0.0, panne=None, patch="ok")
    if os.path.exists(ba.ETAT):
        os.remove(ba.ETAT)
    ba.sauver({"connus": {"e": [], "m": []}, "cherches": {}, "jour": {}, "initialise": "2026-12-28 15:10:00"})   # première passe déjà faite


def passer(appliquer=True):
    plus = {"horloge": lambda: H["t"]} if "horloge" in inspect.signature(ba.passage).parameters else {}   # absente avant la correction
    return ba.passage(appliquer, MAINT, dormir=lambda s: (DORMI.append(s), H.__setitem__("t", H["t"] + s)) and None, **plus)


ba.st.Bazarr = FauxBazarr
ba.st.age_h = lambda h, m: (m - os.lstat(h).st_mtime) / 3600 if os.path.lexists(h) else None
ba.st.http = faux_http
ba.st.lecture_en_cours = lambda: (False, "aucune lecture")
ba.st.series_en_cours = lambda: set()
ba.st.films_a_voir = lambda: set()
ba.st.rangs = lambda: {}
ba.lc.journal = lambda m, f=None, afficher=True: JOURNAL.append(m)

# ---------------------------------------------------------------- 1. Bazarr muet pendant une lecture : journal, code 0, rien d'écrit
for nom, panne in (("connexion refusée (Bazarr arrêté)", urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))),
                   ("HTTP 502 (Bazarr redémarre)", urllib.error.HTTPError("http://x", 502, "Bad Gateway", {}, None)),
                   ("lecture hors délai", TimeoutError("timed out")),
                   ("connexion coupée", http.client.RemoteDisconnected("Remote end closed connection without response")),
                   ("réponse illisible", ValueError("Expecting value"))):
    remise_a_zero()
    voulu_ep(1, "Autre", "1x1")
    avant = open(ba.ETAT, "rb").read()
    H["panne"] = (None, panne)
    try:
        r = passer()
    except BaseException as e:                                # avant la correction : l'exception sortait, code 1, alerte d'échec
        r = "exception %s" % type(e).__name__
    verif("Bazarr muet, %s : code 0, une ligne au journal, aucune demande, état intact" % nom, r == 0 and not PATCHS
          and any("Bazarr muet" in l for l in JOURNAL) and open(ba.ETAT, "rb").read() == avant, (r, JOURNAL))
remise_a_zero()
voulu_ep(1, "Autre", "1x1")
H["panne"] = ("/api/episodes", urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")))
try:
    r = passer()
except BaseException as e:
    r = "exception %s" % type(e).__name__
verif("Bazarr muet à la lecture du DÉTAIL (après les deux listes) : code 0, rien demandé, rien noté", r == 0 and not PATCHS
      and ba.charger()["connus"]["e"] == [] and any("Bazarr muet" in l for l in JOURNAL), (r, JOURNAL))
H["panne"] = None
r = passer()
verif("Bazarr revenu au passage suivant : l'arrivée est cherchée", r == 0 and len(PATCHS) == 2 and ba.charger()["cherches"]["e1"]["res"] == "cherche", PATCHS)
remise_a_zero()
H["panne"] = (None, urllib.error.URLError("refus"))
try:
    r = ba.main(["--appliquer"])
except BaseException as e:
    r = "exception %s" % type(e).__name__
verif("main --appliquer, Bazarr muet : code 0 (pas d'alerte d'échec de l'unité)", r == 0, r)

# ---------------------------------------------------------------- 2. délai par demande et budget du passage
unite = open(os.path.join(SCRIPTS, "media-bazarr-arrivees.service"), encoding="utf-8").read()
g = re.search(r"^TimeoutStartSec=(\d+)min$", unite, re.M)
LIMITE = int(g.group(1)) * 60 if g else 0
verif("unité : TimeoutStartSec lu (15 min), inchangé", LIMITE == 900, LIMITE)
verif("délai d'une demande : 120 s au plus", getattr(ba, "DELAI_PATCH", 180) <= 120, getattr(ba, "DELAI_PATCH", None))
verif("budget du passage borné, avec au moins 2 min de marge sous le délai de l'unité", 0 < getattr(ba, "BUDGET_S", 10 ** 9) <= LIMITE - 120,
      getattr(ba, "BUDGET_S", None))
remise_a_zero()
for i in (1, 2, 3, 4):
    voulu_ep(i, "Autre", "1x%d" % i, age_s=600 * i)
H["patch"] = "délai"                                          # pire cas : aucune demande ne reçoit de réponse
r = passer()
verif("pire cas (3 éléments, 2 langues, aucune réponse) : chaque demande part avec 120 s de délai", PATCHS and all(d <= 120 for _m, _u, d in PATCHS), PATCHS)
verif("pire cas : le passage finit sous le TimeoutStartSec de l'unité, marge de 2 min comprise", r == 0 and H["t"] <= LIMITE - 120, H["t"])
remise_a_zero()
for i in (1, 2, 3):
    voulu_ep(i, "Autre", "1x%d" % i, age_s=600 * i)
H["get"], H["patch"] = 110.0, "délai"                         # lectures très lentes (3 x 110 s), puis demandes sans réponse
r = passer()
e = ba.charger()
verif("lectures lentes : le passage finit quand même sous le délai de l'unité", r == 0 and H["t"] <= LIMITE - 120, H["t"])
verif("budget épuisé : arrêt propre dit au journal, moins de demandes que prévu", any("budget du passage épuisé" in l for l in JOURNAL) and 0 < len(PATCHS) < 6,
      (len(PATCHS), JOURNAL))
restes = [i for i in (1, 2, 3) if "e%d" % i not in e["cherches"]]
verif("budget épuisé : les éléments non demandés ne sont ni notés ni « connus » (repris au passage suivant)", restes and all(i not in e["connus"]["e"] for i in restes),
      (restes, e["connus"]))
H.update(t=0.0, get=0.0, patch="ok"); n0 = len(PATCHS)
passer()
e = ba.charger()
verif("passage suivant : les éléments remis sont demandés", all("e%d" % i in e["cherches"] for i in restes)
      and all(any("episodeid=%d&" % i in u for _m, u, _d in PATCHS[n0:]) for i in restes), sorted(e["cherches"]))

# ---------------------------------------------------------------- 3. « echec par délai » repris une fois ; refus jamais repris
remise_a_zero()
voulu_ep(5, "Autre", "2x1", langues=("fr",))
H["patch"] = "délai"
passer()
e = ba.charger()
verif("demande sans réponse dans le délai : notée « echec-delai », pas « connue »", e["cherches"].get("e5", {}).get("res") == "echec-delai" and 5 not in e["connus"]["e"],
      e["cherches"].get("e5"))
H["patch"] = "ok"
passer()
e = ba.charger()
verif("passage suivant : reprise, cette fois reçue par Bazarr", len(PATCHS) == 2 and e["cherches"]["e5"]["res"] == "cherche" and e["cherches"]["e5"].get("repris") is True
      and 5 in e["connus"]["e"], (len(PATCHS), e["cherches"]["e5"]))
passer()
verif("ensuite : plus jamais redemandé", len(PATCHS) == 2, len(PATCHS))
remise_a_zero()
voulu_ep(6, "Autre", "2x2", langues=("fr",))
H["patch"] = "délai"
passer(); passer()
e = ba.charger()
verif("deux délais de suite : une seule reprise, puis « echec-delai » définitif et « connu »", len(PATCHS) == 2 and e["cherches"]["e6"]["res"] == "echec-delai"
      and e["cherches"]["e6"].get("repris") is True and 6 in e["connus"]["e"], (len(PATCHS), e["cherches"].get("e6")))
passer(); passer()
e = ba.charger()
verif("troisième et quatrième passages : aucune demande de plus", len(PATCHS) == 2 and e["jour"]["n"] == 2, (len(PATCHS), e["jour"]))
remise_a_zero()
voulu_ep(7, "Autre", "2x3", langues=("fr",))
H["patch"] = urllib.error.HTTPError("http://x", 500, "Internal", {}, None)
passer(); passer()
e = ba.charger()
verif("refus de Bazarr (HTTP 500) : « echec », jamais repris", len(PATCHS) == 1 and e["cherches"]["e7"]["res"] == "echec" and 7 in e["connus"]["e"], (len(PATCHS), e["cherches"].get("e7")))
remise_a_zero()
voulu_ep(8, "Autre", "2x4")
H["patch"] = lambda url: "délai" if "language=fr" in url else "ok"
passer(); passer()
e = ba.charger()
verif("français sans réponse mais anglais reçu : « cherche » (suivi normal), pas de reprise", len(PATCHS) == 2 and e["cherches"]["e8"]["res"] == "cherche", (len(PATCHS), e["cherches"].get("e8")))
verif("issue : pure", ba.issue(["fr ok", "en délai"]) == ("cherche", False) and ba.issue(["fr délai"]) == ("echec-delai", False)
      and ba.issue(["fr HTTP 500"]) == ("echec", False) and ba.issue(["fr délai"], {"res": "echec-delai"}) == ("echec-delai", True)
      and ba.a_reprendre({"res": "echec-delai"}) and not ba.a_reprendre({"res": "echec-delai", "repris": True}) and not ba.a_reprendre({"res": "echec"}))
H["patch"] = urllib.error.URLError(TimeoutError("timed out"))
verif("chercher : un délai enveloppé par urllib est reconnu comme un délai", ba.chercher(FauxBazarr(), {"champs": {"episodeid": 1}, "genre": "e"}, "fr") == "délai")

# ---------------------------------------------------------------- 4. series-vo et prioritaires : pas de recherche en double
T = 2e9
ARR = {"connus": {"e": [], "m": []}, "jour": {}, "cherches": {
    "e10": {"t": T - 3600, "res": "cherche", "langues": ["fr", "en"]},        # demandé à l'arrivée il y a 1 h
    "e11": {"t": T - 25 * 3600, "res": "rien", "langues": ["fr"]},            # il y a 25 h : plus protégé
    "e12": {"t": T - 3600, "res": "echec", "langues": ["fr"]},                # refusé par Bazarr : rien n'est parti
    "e13": {"t": T - 3600, "res": "cherche", "langues": ["en"]},              # anglais seul : le français n'a pas été demandé
    "e14": {"t": T - 3600, "res": "echec-delai", "langues": ["fr"]},          # sans réponse : Bazarr l'a reçue
    "e15": {"t": T - 7200, "res": "trouve", "langues": ["fr"]},
    "m10": {"t": T - 3600, "res": "cherche", "langues": ["fr"]}}}             # film : ne concerne pas les épisodes
os.makedirs(TMP + "/arr", exist_ok=True)
with open(TMP + "/arr/etat.json", "w", encoding="utf-8") as f:
    json.dump(ARR, f)
os.utime(TMP + "/arr/etat.json", (1700000000, 1700000000))
octets = open(TMP + "/arr/etat.json", "rb").read()
attendu = {"10": T - 3600, "11": T - 25 * 3600, "14": T - 3600, "15": T - 7200}

B = charge("bsv", "bazarr-series-vo.py")
SER = [{"id": 1, "title": "S1", "tmdbId": 101, "originalLanguage": {"name": "Japanese"}}]
EPS = {1: [({"id": i, "seasonNumber": 1, "episodeNumber": i - 9}, {"path": "/data/trident/series/A/a%d.mkv" % i, "mediaInfo": {"audioLanguages": "jpn"}})
           for i in range(10, 17)]}
BZ = {i: {"subtitles": []} for i in range(10, 17)}
lu = getattr(B, "charger_arrivees", lambda: None)()
verif("series-vo : lit l'état de bazarr-arrivees (français demandé, refus et anglais seul écartés, films ignorés)", lu == attendu, lu)
try:
    c, cpt = B.candidats(SER, EPS, BZ, {}, {}, maintenant=T, arrivees=lu)
    ids = [x["eid"] for x in c]
except TypeError as e:
    ids, cpt = "candidats() ne connaît pas « arrivees » : %s" % e, {}
verif("series-vo : épisodes demandés à l'arrivée depuis moins de 24 h sautés (10, 14, 15), les autres gardés", ids == [11, 12, 13, 16] and cpt.get("arrivees") == 3, (ids, cpt))
c, cpt = B.candidats(SER, EPS, BZ, {}, {}, maintenant=T)
verif("series-vo : sans état d'arrivées, comme avant", [x["eid"] for x in c] == list(range(10, 17)))

bp = charge("bp", "bazarr-prioritaires.py")
lu = getattr(bp, "charger_arrivees", lambda: None)()
verif("prioritaires : lit l'état de bazarr-arrivees, mêmes règles", lu == attendu, lu)
liste = [{"eid": i, "serie": "S", "code": "S01E%02d" % i, "role": "suivant"} for i in range(10, 17)]
try:
    cand, ign = bp.candidats(liste, {"ep": {}}, T, arrivees=lu)
    ids = [x["eid"] for x in cand]
except TypeError as e:
    ids, ign = "candidats() ne connaît pas « arrivees » : %s" % e, None
verif("prioritaires : épisodes demandés à l'arrivée depuis moins de 24 h sautés et comptés ignorés", ids == [11, 12, 13, 16] and ign == 3, (ids, ign))
verif("prioritaires : sans état d'arrivées, comme avant", [x["eid"] for x in bp.candidats(liste, {"ep": {}}, T)[0]] == list(range(10, 17)))
s = os.stat(TMP + "/arr/etat.json")
verif("état de bazarr-arrivees : lecture seule (octets et date inchangés, aucun fichier de plus)", open(TMP + "/arr/etat.json", "rb").read() == octets
      and int(s.st_mtime) == 1700000000 and os.listdir(TMP + "/arr") == ["etat.json"], os.listdir(TMP + "/arr"))
os.remove(TMP + "/arr/etat.json")
verif("état absent : aucun épisode écarté, pas d'exception", getattr(B, "charger_arrivees", lambda: None)() == {} and getattr(bp, "charger_arrivees", lambda: None)() == {})
with open(TMP + "/arr/etat.json", "w") as f:
    f.write("{pas du json")
verif("état illisible : aucun épisode écarté, pas d'exception", getattr(B, "charger_arrivees", lambda: None)() == {} and getattr(bp, "charger_arrivees", lambda: None)() == {})
for nom in ("bazarr-series-vo.py", "bazarr-prioritaires.py"):
    src = open(os.path.join(SCRIPTS, nom), encoding="utf-8").read()
    ouvertures = re.findall(r"open\(ARRIVEES[^)]*\)", src)
    verif("%s : l'état d'arrivées n'est ouvert qu'en lecture, une fois" % nom, len(ouvertures) == 1 and '"w"' not in ouvertures[0] and '"a"' not in ouvertures[0]
          and len(re.findall(r'"PATCH"', src)) == 1, ouvertures)

print("bazarr-arrivees : %s" % ("tout est vert" if not ko else "%d ÉCHEC(S)" % ko))
sys.exit(1 if ko else 0)
