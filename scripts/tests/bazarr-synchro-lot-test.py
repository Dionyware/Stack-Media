#!/usr/bin/env python3
"""Essais HORS LIGNE (home-cinema-st-20261226, lot L, point 4) de scripts/bazarr-synchro-lot.py (recalage Bazarr des sous-titres
signalés « desynchro ») et de son effet sur le rapport de scripts/integrite-biblio.py.

Cause mesurée le 27/12 (lecture seule, 102 tentatives, toutes « inchange ») : 99 .srt encore présents, dont 62 RÉÉCRITS par Bazarr
2 à 72 s APRÈS la mesure « après » (30 ne sont plus signalés, 32 encore signalés) et 37 identiques à la copie : l'appel
PATCH /api/subtitles?action=sync rend la main avant l'écriture (travail en file chez Bazarr) ; et la durée de la vidéo n'était plus
lue depuis le passage du contrôle au format 1:55:00 (24/12 ; durée absente pour 67 tentatives) : « corrige » était impossible.
Ici : faux Bazarr / Radarr / Sonarr EN MÉMOIRE (fonction http remplacée) qui réécrit le .srt dans un fil, en retard, comme le vrai ;
dossier temporaire ; aucune requête réseau, aucun fichier de la station.
Lancer : python3 -I scripts/tests/bazarr-synchro-lot-test.py   (code 0 = tout vert)"""
import importlib.util, json, os, sys, tempfile, threading, time, urllib.error, urllib.parse

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
T = tempfile.mkdtemp(prefix="bazarr-synchro-lot-")
ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (str(detail)[:400],)), flush=True)


def essai(nom, f):
    try:
        verifier(nom, f())
    except Exception as e:   # l'ancienne version n'a pas toutes les fonctions : compté comme échec, pas comme plantage
        verifier(nom, False, "%s: %s" % (type(e).__name__, e))


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def srt(chemin, fin_s, n=3):
    def t(x):
        return "%02d:%02d:%02d,000" % (x // 3600, x % 3600 // 60, x % 60)
    with open(chemin, "w", encoding="utf-8") as f:
        for i in range(n):
            a = int(fin_s) - (n - i) * 10
            f.write("%d\n%s --> %s\nligne %d\n\n" % (i + 1, t(a), t(a + 5 if i < n - 1 else int(fin_s)), i))


sys.path.insert(0, os.path.join(PILE, "scripts"))
M = charger("bsl", os.path.join(PILE, "scripts", "bazarr-synchro-lot.py"))
I = charger("integ", os.path.join(PILE, "scripts", "integrite-biblio.py"))
M.env = lambda nom: "cle-factice"
M.fin_srt = lambda: I.fin_srt
M.PAUSE = 0
M.ETAT = T + "/synchro-lot.json"
M.ETAT_INTEG = T + "/etat.json"
M.SAUV = T + "/sauv"
for k, v in (("ATTENTE_MAX", 2.0), ("ATTENTE_PAS", 0.1), ("STABLE_S", 0.2)):
    setattr(M, k, v)

D = T + "/films"
os.makedirs(D)
F = {}          # cle -> chemin du .srt
COMPORTEMENT = {}   # chemin -> ("ecrit", fin, retard) | ("rien",) | ("erreur",)
APPELS = []
PROPOSITION = "à vérifier sur un passage ; un recalage est tenté la nuit, sinon il faudra d'autres sous-titres"   # texte réel du contrôle


def nouveau(cle, fin_avant, texte_duree, comportement, typ="movie"):
    nom = "Film %s (2020) [Bluray-1080p].fr.srt" % cle.replace(":", "")
    p = os.path.join(D, nom)
    srt(p, fin_avant)
    F[cle] = p
    COMPORTEMENT[p] = comportement
    return {"type": typ, "chemin": "/data/x/%s.mkv" % cle, "titre": "Titre %s" % cle,
            "pb": [{"cat": "desynchro", "fichier_st": nom, "proposition": PROPOSITION, "texte": "%s : dernier sous-titre à 2:10:58 pour une vidéo de %s (écart de cadence 25/23,976 i/s ?)"
                    % (nom[-40:], texte_duree)}]}


def faux_http(base, cle, chemin, methode="GET", entete="X-API-KEY", delai=900):
    APPELS.append((methode, chemin))
    if chemin == "/movie":
        return [{"id": 1000 + int(k[2:]), "movieFile": {"id": int(k[2:])}} for k in F if k.startswith("m:")]
    if chemin.startswith("/api/movies?"):
        mid = int(urllib.parse.parse_qs(chemin.split("?", 1)[1])["radarrid[]"][0]) - 1000
        return {"data": [{"subtitles": [{"path": F["m:%d" % mid], "code2": "fr", "forced": False, "hi": False}]}]}
    if chemin.startswith("/episode?episodeFileId="):
        return [{"id": 5000 + int(chemin.split("=")[1])}]
    if chemin.startswith("/api/episodes?"):
        eid = int(urllib.parse.parse_qs(chemin.split("?", 1)[1])["episodeid[]"][0]) - 5000
        return {"data": [{"subtitles": [{"path": F["e:%d" % eid], "code2": "fr", "forced": False, "hi": False}]}]}
    if chemin.startswith("/api/subtitles?") and methode == "PATCH":
        q = urllib.parse.parse_qs(chemin.split("?", 1)[1])
        p = q["path"][0]
        c = COMPORTEMENT[p]
        if c[0] == "erreur":
            raise urllib.error.HTTPError("http://bazarr/api/subtitles", 500, "erreur", {}, None)
        if c[0] == "ecrit":   # comme Bazarr : la réponse part tout de suite, ffsubsync écrit plus tard
            threading.Timer(c[2], srt, (p, c[1])).start()
        return None
    raise AssertionError("appel inattendu %s %s" % (methode, chemin))


M.http = faux_http
res = {
    "m:10": nouveau("m:10", 7858, "1:55:00", ("ecrit", 6850, 0.6)),     # réécrit en retard, juste : corrige
    "m:11": nouveau("m:11", 7858, "1:55:00", ("rien",)),                # Bazarr n'écrit rien : inchange
    "m:12": nouveau("m:12", 7858, "1:55:00", ("ecrit", 7500, 0.3)),     # réécrit, toujours après la fin : insuffisant
    "m:13": nouveau("m:13", 7858, "1:55:00", ("erreur",)),              # HTTP 500 : echec
    "m:14": nouveau("m:14", 7858, "1 h 55", ("ecrit", 6890, 0.3)),      # ancien format du contrôle (avant 24/12)
    "e:20": nouveau("e:20", 2600, "41:32", ("ecrit", 2480, 0.3), "episode"),   # épisode, format mm:ss
}
arret = nouveau("m:15", 3000, "1:55:00", ("ecrit", 3000, 0.1))
arret["pb"][0]["texte"] = "%s : s'arrête à 43 %% de la vidéo (sous-titre d'un seul CD ou d'une autre version)" % arret["pb"][0]["fichier_st"][-40:]
res["m:15"] = arret
json.dump({"res": res}, open(M.ETAT_INTEG, "w"))

print("== durée de la vidéo lue dans le texte du contrôle")
essai("format 1:55:00 (contrôle depuis le 24/12)", lambda: M.duree_de("x : dernier sous-titre à 2:10:58 pour une vidéo de 1:55:00 (écart)") == 6900)
essai("format 41:32", lambda: M.duree_de("x : dernier sous-titre à 45:00 pour une vidéo de 41:32 (décalage)") == 2492)
essai("ancien format 1 h 55 / 52 min", lambda: M.duree_de("pour une vidéo de 1 h 55") == 6900 and M.duree_de("pour une vidéo de 52 min") == 3120)

print("== passage --appliquer (Bazarr écrit en retard)")
M.passage(False, 20)
time.sleep(1.0)
E = json.load(open(M.ETAT))
etats = {k: v.get("etat") for k, v in E.items()}
verifier("réécriture en retard attendue puis mesurée : « corrige » (avant : « inchange »)", etats.get("m:10") == "corrige", E.get("m:10"))
verifier("Bazarr n'écrit rien : « inchange » après l'attente", etats.get("m:11") == "inchange", E.get("m:11"))
verifier("réécrit mais encore après la fin : « insuffisant »", etats.get("m:12") == "insuffisant", E.get("m:12"))
verifier("HTTP 500 : « echec »", etats.get("m:13") == "echec", E.get("m:13"))
verifier("ancien format de durée : « corrige »", etats.get("m:14") == "corrige", E.get("m:14"))
verifier("épisode (mm:ss) : « corrige »", etats.get("e:20") == "corrige", E.get("e:20"))
verifier("« s'arrête à 43 % » : jamais envoyé à Bazarr (un recalage ne comble pas un manque)", "m:15" not in E and
         not any(F["m:15"] in urllib.parse.unquote(c) for _, c in APPELS), etats)
verifier("tentatives et empreinte notées", (E.get("m:11") or {}).get("tentatives") == 1 and len((E.get("m:11") or {}).get("empreinte_apres") or "") >= 16, E.get("m:11"))
verifier("copie du .srt d'avant gardée (retour arrière)", os.path.isfile((E.get("m:10") or {}).get("copie") or "/nul")
         and I.fin_srt(E["m:10"]["copie"]) == 7858, E.get("m:10"))

print("== passages suivants : pas de relance sans raison, une relance si un nouveau sous-titre est arrivé")
n0 = len([a for a in APPELS if a[0] == "PATCH"])
M.passage(False, 20)
verifier("rien de déjà tenté n'est relancé (même fichier)", len([a for a in APPELS if a[0] == "PATCH"]) == n0, APPELS[-5:])
srt(F["m:11"], 7900)    # Bazarr a posé un AUTRE sous-titre à la place
i0 = len(APPELS)   # indice dans APPELS (GET compris), pas un nombre de PATCH
M.passage(False, 20)
E = json.load(open(M.ETAT))
p11 = [a for a in APPELS[i0:] if a[0] == "PATCH"]
verifier("nouveau sous-titre sur m:11 : relancé une fois (2e tentative)", len(p11) == 1 and E["m:11"].get("tentatives") == 2, (p11, E.get("m:11")))
srt(F["m:11"], 7950)
n1 = len([a for a in APPELS if a[0] == "PATCH"])
M.passage(False, 20)
verifier("au plus 2 tentatives par sous-titre", len([a for a in APPELS if a[0] == "PATCH"]) == n1)

print("== --remesurer : relit les .srt déjà tentés, sans aucun appel")
E = json.load(open(M.ETAT))
for cle, fin_avant, fin_maint in (("m:30", 7858, 6880), ("m:31", 7858, None), ("m:32", 7858, 7400)):
    p = os.path.join(D, "Vieux %s.fr.srt" % cle.replace(":", ""))
    cp = os.path.join(T, "copie-%s.srt" % cle.replace(":", ""))
    srt(cp, fin_avant)
    srt(p, fin_maint or fin_avant)
    E[cle] = {"etat": "inchange", "res": "ok", "avant": fin_avant, "apres": fin_avant, "duree": None, "srt": p, "copie": cp, "date": "2026-12-25 02:50:00", "titre": cle}
    res[cle] = {"type": "movie", "chemin": "/data/x.mkv", "titre": cle, "pb": [{"cat": "desynchro", "fichier_st": os.path.basename(p), "proposition": PROPOSITION,
                "texte": "x : dernier sous-titre à 2:10:58 pour une vidéo de 1:55:00 (écart)"}]}
json.dump(E, open(M.ETAT, "w"))
json.dump({"res": res}, open(M.ETAT_INTEG, "w"))
n2 = len(APPELS)
essai("--remesurer --simuler : rien écrit", lambda: (M.remesurer(True), json.load(open(M.ETAT))["m:30"]["etat"] == "inchange")[1])
essai("--remesurer : réécrit plus tard et juste -> « corrige » (durée retrouvée dans le contrôle)",
      lambda: (M.remesurer(False), json.load(open(M.ETAT))["m:30"]["etat"] == "corrige" and json.load(open(M.ETAT))["m:30"].get("duree") == 6900)[1])
essai("--remesurer : identique à la copie -> reste « inchange »", lambda: json.load(open(M.ETAT))["m:31"]["etat"] == "inchange")
essai("--remesurer : réécrit mais encore après la fin -> « insuffisant »", lambda: json.load(open(M.ETAT))["m:32"]["etat"] == "insuffisant")
essai("--remesurer : date de remesure et état d'avant notés", lambda: json.load(open(M.ETAT))["m:30"].get("remesure", "")[:4] == time.strftime("%Y")
      and json.load(open(M.ETAT))["m:30"].get("etat_avant") == "inchange")
verifier("--remesurer : aucun appel à Bazarr, Radarr ou Sonarr", len(APPELS) == n2, APPELS[n2:])

print("== rapport du contrôle d'intégrité : le recalage déjà tenté est dit, plus de « un recalage est tenté la nuit » sans fin")
I.SYNCHRO_LOT = M.ETAT
I.EXCEPTIONS = T + "/exceptions.json"
I.LAISSES = T + "/laisses.json"
r = None
try:
    r = I.rapport({"res": res})
except Exception as e:
    verifier("rapport calculé", False, e)
pr = {p["cle"]: p for p in (r or {}).get("problemes") or []}
essai("m:11 (tenté 2 fois, encore décalé) : « déjà tenté », reste à traiter", lambda: "déjà tenté" in pr["m:11"].get("proposition", "")
      and pr["m:11"].get("recalage", {}).get("tentatives") == 2 and pr["m:11"]["niveau"] == "a-traiter")
essai("m:12 (insuffisant) : « déjà tenté » avec la date", lambda: "déjà tenté" in pr["m:12"]["proposition"] and pr["m:12"]["recalage"]["le"][:4] == time.strftime("%Y"))
pr15 = pr.get("m:15") or {}
essai("jamais tenté (m:15) : proposition d'origine inchangée", lambda: "déjà tenté" not in pr15.get("proposition", "") and "recalage" not in pr15)
res2 = json.loads(json.dumps(res))
res2["m:12"]["pb"][0]["fichier_st"] = "Autre nom.fr.srt"
essai("sous-titre d'un autre nom depuis la tentative : pas de « déjà tenté »",
      lambda: "recalage" not in {p["cle"]: p for p in I.rapport({"res": res2})["problemes"]}["m:12"])

print("bazarr-synchro-lot : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
