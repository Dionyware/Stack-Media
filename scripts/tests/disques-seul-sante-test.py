#!/usr/bin/env python3
"""Essais de « Mes disques » : films présents sur ce seul disque, et santé des disques (disques-seul-sante-20261230).
Sans box : inventaire version 1 et sortie de garder-propositions.py inventés, faux Kodi, fausse station sur 127.0.0.1 (port libre).
Titres inventés, aucune IP réelle. usage : python3 -I scripts/tests/disques-seul-sante-test.py"""
import http.server, json, os, runpy, sys, tempfile, threading, time, types
R = os.environ.get("DISQUES_RACINE") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
ADD = R + "/plan/am6b/kit/plugin.video.mes.disques"
sys.dont_write_bytecode = True
sys.path.insert(0, ADD)
n = 0


def ok(c, m):
    global n
    n += 1
    if not c:
        sys.exit("ÉCHEC : " + str(m))


import seul as SE  # noqa: E402

MAINTENANT = 1798549200
J = 86400


def disque(i, nom, fichiers, titres=(), **k):
    d = {"id": "uuid:FAUX%04d" % i, "nom": nom, "montage": "/var/media/" + nom, "present": True, "systeme": "exfat", "ecriture": True,
         "taille": 500 * 10 ** 9, "libre": 200 * 10 ** 9, "statut": "connu", "copies": True, "source_racine": False, "vu_le": MAINTENANT,
         "perimetre": ["Films", "Séries"], "fichiers_complets": True,
         "fichiers": [{"chemin": c, "taille": 10 ** 9, "modifie": MAINTENANT - J} for c in fichiers], "titres": list(titres)}
    d.update(k)
    return d


def titre(fr, tmdb, chemin, sur_station=False, annee=2031, **k):
    return dict({"titre_fr": fr, "titre_origine": fr, "annee": annee, "tmdb": tmdb, "fichiers": [chemin], "par_outil": True, "sur_station": sur_station}, **k)


def inv(*disques, releve=MAINTENANT):
    return {"version": 1, "releve": releve, "box": "box-essai", "lecture_en_cours": False, "disques": list(disques)}


F = lambda nom: "Films/%s/%s.mkv" % (nom, nom)
PHARE, BRUME, ROCHE, COMETE = F("Le Phare Inventé (2031)"), F("Brume Fictive (2032)"), F("La Roche Imaginaire (2033)"), F("Comète de Papier (2034)")


def monde():
    """BOX-01 : Phare (seul), Brume (aussi sur BOX-02), Roche (aussi sur la station), Comète (station : lien AllDebrid seulement)."""
    a = disque(1, "BOX-01", [PHARE, BRUME, ROCHE, COMETE, PHARE[:-4] + ".nfo"],
               [titre("Le Phare Inventé", 900001, PHARE), titre("Brume Fictive", 900002, BRUME, annee=2032), titre("La Roche Imaginaire", 900003, ROCHE, True, annee=2033),
                titre("Comète de Papier", 900004, COMETE, True, annee=2034)])
    b = disque(2, "BOX-02", [BRUME, "Films/Brume/Brume.strm"], [titre("Brume Fictive", 900002, BRUME, annee=2032)])
    return a, b


GARDER = {"version": 1, "maj": MAINTENANT - 3600, "a_garder": [{"cle": "film:7", "type": "film", "titre": "Comète de Papier (2034)", "tmdb": 900004}], "non_retenus": [], "a_rendre": []}


def verdicts(r, disque_n=0):
    return {t["nom"]: (t["verdict"], t["raison"], t["ou"]) for t in r["disques"][disque_n]["titres"]}


# ------------------------------------------------------------ 1. seul disque : calcul
a, b = monde()
r = SE.calculer(inv(a, b), GARDER, {}, {"uuid:FAUX0001", "uuid:FAUX0002"}, MAINTENANT)
V = verdicts(r)
ok(r["etat"] == "ok" and V["Le Phare Inventé (2031)"][0] == SE.SEUL, "station répondue, tout relevé : seul (%s)" % V)
ok(V["Brume Fictive (2032)"][0] == SE.AILLEURS and V["Brume Fictive (2032)"][2] == ["BOX-02"], "double sur un autre disque : ailleurs, dit où")
ok(V["La Roche Imaginaire (2033)"][0] == SE.AILLEURS and V["La Roche Imaginaire (2033)"][2] == ["la station"], "vraie copie de la station : ailleurs")
ok(V["Comète de Papier (2034)"][0] == SE.SEUL, "station sur un lien AllDebrid (sortie de garder-propositions) : pas un exemplaire (%s)" % (V["Comète de Papier (2034)"],))
ok(len(V) == 4, "le .nfo n'est pas un titre ; %s" % list(V))
ok(len(verdicts(r, 1)) == 1, "un .strm n'est pas un exemplaire")
r2 = SE.calculer(inv(a, b), None, {}, set(), MAINTENANT)
ok(verdicts(r2)["Comète de Papier (2034)"][0] == SE.AILLEURS, "sans la sortie de garder : la station dit avoir le titre, on la croit")

# station muette, relevé refusé
r = SE.calculer(None, GARDER, {}, set(), MAINTENANT)
ok(r["etat"] == "muette" and not r["disques"], "station muette : rien n'est dit seul")
for nom, mal in (("version 2", lambda i: i.update(version=2)), ("version vraie", lambda i: i.update(version=True)), ("id en double", lambda i: i["disques"][1].update(id="UUID:faux0001")),
                 ("vu_le en texte", lambda i: i["disques"][0].update(vu_le="hier")), ("perimetre manquant", lambda i: i["disques"][0].pop("perimetre")),
                 ("source_racine manquant", lambda i: i["disques"][0].pop("source_racine")), ("chemin ..", lambda i: i["disques"][0]["fichiers"][0].update(chemin="Films/../x.mkv")),
                 ("chemin absolu", lambda i: i["disques"][0]["fichiers"][0].update(chemin="/etc/x.mkv")), ("statut inconnu", lambda i: i["disques"][0].update(statut="peut-etre")),
                 ("sur_station en texte", lambda i: i["disques"][0]["titres"][0].update(sur_station="oui")), ("pas un objet", lambda i: i.clear())):
    a, b = monde(); i = inv(a, b); mal(i)
    r = SE.calculer(i if i else [], GARDER, {}, set(), MAINTENANT)
    ok(r["etat"] == "illisible" and not r["disques"] and "illisible" in r["raisons"][0], "%s : fichier refusé en entier (%s)" % (nom, r["raisons"]))

# relevé incomplet, ancien, futur, disque absent, disque connu hors relevé
CAS = [
    ("plus de 24 h", dict(releve=MAINTENANT - J - 1), None, "plus de 24 h"),
    ("daté du futur", dict(releve=MAINTENANT + 3601), None, "futur"),
    ("relevé en partie", {}, lambda a, b: b.update(fichiers_complets=False), "en partie"),
    ("Films hors périmètre", {}, lambda a, b: b.update(perimetre=["Séries"]), "hors du relevé"),
    ("disque absent", {}, lambda a, b: b.update(present=False, vu_le=MAINTENANT - 9 * J), "débranché"),
    ("vidéo non identifiée ailleurs", {}, lambda a, b: b["fichiers"].append({"chemin": "Films/Inconnu/x.mkv", "taille": 1, "modifie": 1}), "non identifiée"),
]
for nom, k, mal, mot in CAS:
    a, b = monde()
    if mal:
        mal(a, b)
    r = SE.calculer(inv(a, b, **k), GARDER, {}, {"uuid:FAUX0001"}, MAINTENANT)
    V = verdicts(r)
    ok(V["Le Phare Inventé (2031)"][0] == SE.VERIFIER and mot in V["Le Phare Inventé (2031)"][1], "%s : à vérifier, raison dite (%s)" % (nom, V["Le Phare Inventé (2031)"]))
    ok(SE.SEUL not in {v[0] for v in V.values()}, "%s : aucun titre dit seul" % nom)
a, b = monde()
r = SE.calculer(inv(a, b), GARDER, {}, {"uuid:FAUX0001", "uuid:FAUX0002", "uuid:FAUX0009"}, MAINTENANT)
ok(verdicts(r)["Le Phare Inventé (2031)"][0] == SE.VERIFIER and "absent(s) du relevé" in verdicts(r)["Le Phare Inventé (2031)"][1], "disque connu de la box mais pas dans le relevé : à vérifier")
a, b = monde(); b.update(present=False, vu_le=MAINTENANT - 9 * J)
r = SE.calculer(inv(a, b), GARDER, {}, set(), MAINTENANT)
V = verdicts(r)
dit = json.dumps(r, ensure_ascii=False)
ok(V["Brume Fictive (2032)"][0] == SE.VERIFIER and V["Brume Fictive (2032)"][1].startswith("aussi sur BOX-02 (débranché, vu le ") and V["Brume Fictive (2032)"][1].endswith(", à vérifier"),
   "seule autre copie sur un disque débranché : « aussi sur X (débranché, vu le …), à vérifier » (%s)" % (V["Brume Fictive (2032)"],))
ok(r["disques"][1]["vu_le"] == MAINTENANT - 9 * J and r["disques"][1]["titres"], "disque absent : dernière date gardée, titres gardés")
ok("supprim" not in dit.lower(), "jamais « supprimé »")

# relevé ancien ou daté du futur : une copie ailleurs n'est jamais dite sans réserve (relecture 825df3, point 1)
for nom, t in (("vieux de 30 jours", MAINTENANT - 30 * J), ("daté du futur", MAINTENANT + 2 * 3600)):
    a, b = monde()
    V = verdicts(SE.calculer(inv(a, b, releve=t), None, {}, set(), MAINTENANT))
    jour = time.strftime("%d/%m", time.localtime(t))
    ok(V["La Roche Imaginaire (2033)"][0] == SE.VERIFIER and V["La Roche Imaginaire (2033)"][1] == "le %s, il était aussi sur la station" % jour, "relevé %s, sur_station : à vérifier, daté (%s)" % (nom, V["La Roche Imaginaire (2033)"],))
    ok(V["Brume Fictive (2032)"][0] == SE.VERIFIER and V["Brume Fictive (2032)"][1] == "le %s, il était aussi sur BOX-02" % jour, "relevé %s, autre disque : à vérifier, daté" % nom)
    ok(SE.AILLEURS not in {v[0] for v in V.values()} and SE.SEUL not in {v[0] for v in V.values()}, "relevé %s : ni « ailleurs » ni « seul »" % nom)
a, b = monde(); b.update(present=False, vu_le=MAINTENANT - 9 * J); c = disque(3, "BOX-03", [BRUME], [titre("Brume Fictive", 900002, BRUME, annee=2032)])
V = verdicts(SE.calculer(inv(a, b, c), None, {}, set(), MAINTENANT))
ok(V["Brume Fictive (2032)"][0] == SE.AILLEURS and V["Brume Fictive (2032)"][2][0] == "BOX-03", "une copie sûre sur un disque branché : ailleurs, la débranchée dite après")

# propositions.json : âge contrôlé (point 3) ; a_rendre dit comme tel (point 4)
for nom, maj in (("sans maj", None), ("de plus de 24 h", MAINTENANT - J - 1), ("daté du futur", MAINTENANT + 7200), ("maj en texte", "hier")):
    g = dict(GARDER); g.pop("maj")
    if maj is not None:
        g["maj"] = maj
    a, b = monde()
    V = verdicts(SE.calculer(inv(a, b), g, {}, set(), MAINTENANT))
    ok(V["Comète de Papier (2034)"][0] == SE.AILLEURS, "propositions.json %s : ignoré (le lien n'est plus su) (%s)" % (nom, V["Comète de Papier (2034)"],))
a, b = monde(); a["titres"][0].pop("sur_station")
V = verdicts(SE.calculer(inv(a, b), dict(GARDER, a_rendre=[{"type": "film", "tmdb": 900001}]), {}, set(), MAINTENANT))
ok(V["Le Phare Inventé (2031)"][0] == SE.AILLEURS and V["Le Phare Inventé (2031)"][2] == ["la station (copie proposée à rendre)"], "a_rendre : « la station (copie proposée à rendre) » (%s)" % (V["Le Phare Inventé (2031)"],))
ok("la station" not in [o for x in SE.calculer(inv(a, b), dict(GARDER, a_rendre=[{"type": "film", "tmdb": 900001}]), {}, set(), MAINTENANT)["disques"][0]["titres"] if x["nom"].startswith("Le Phare") for o in x["ou"]],
   "a_rendre : jamais « la station » tout court")

# la station n'a rien dit du titre
a, b = monde(); a["titres"][0].pop("sur_station")
V = verdicts(SE.calculer(inv(a, b), GARDER, {}, set(), MAINTENANT))
ok(V["Le Phare Inventé (2031)"][0] == SE.VERIFIER and "rien dit" in V["Le Phare Inventé (2031)"][1], "titre dont la station n'a rien dit : à vérifier")
V = verdicts(SE.calculer(inv(a, b), dict(GARDER, a_garder=GARDER["a_garder"] + [{"type": "film", "tmdb": 900001}]), {}, set(), MAINTENANT))
ok(V["Le Phare Inventé (2031)"][0] == SE.SEUL, "garder-propositions dit « lien AllDebrid » : la station a répondu, pas d'exemplaire")
V = verdicts(SE.calculer(inv(a, b), {"version": 2, "a_garder": [{"type": "film", "tmdb": 900001}]}, {}, set(), MAINTENANT))
ok(V["Le Phare Inventé (2031)"][0] == SE.VERIFIER, "sortie de garder en version inconnue : ignorée")

a, b = monde(); a["fichiers"].append({"chemin": "Films/Sans Fiche/y.mkv", "taille": 1, "modifie": 1})
V = verdicts(SE.calculer(inv(a, b), GARDER, {}, set(), MAINTENANT))
ok(V["y"][0] == SE.VERIFIER and "non identifié" in V["y"][1], "titre de ce disque sans tmdb ni tvdb : à vérifier, jamais par son nom (%s)" % (V.get("y"),))

# doubles par tmdb, jamais par le nom ; identité tirée de Kodi
a = disque(1, "BOX-01", [F("Jumeaux (2035)"), F("Autre Nom (2036)")], [titre("Jumeaux", 900010, F("Jumeaux (2035)"))])
b = disque(2, "BOX-02", [F("Jumeaux (2035)"), F("Tout Autre (2036)")], [titre("Jumeaux", 900011, F("Jumeaux (2035)"))])
kodi = {"/var/media/BOX-01/" + F("Autre Nom (2036)"): {"tmdb": 900020, "titre": "Autre Nom", "annee": 2036},
        "/var/media/box-02/" + F("Tout Autre (2036)").lower(): {"tmdb": 900020, "titre": "Tout Autre", "annee": 2036}}
G2 = {"version": 1, "maj": MAINTENANT, "a_garder": [{"type": "film", "tmdb": t} for t in (900010, 900011, 900020)], "non_retenus": [], "a_rendre": []}
V = verdicts(SE.calculer(inv(a, b), G2, kodi, set(), MAINTENANT))
ok(V["Jumeaux (2031)"][0] == SE.SEUL, "même nom, autre tmdb : pas un double (%s)" % V)
ok(V["Autre Nom (2036)"][0] == SE.AILLEURS and V["Autre Nom (2036)"][2] == ["BOX-02"], "autre nom, même tmdb (lu dans Kodi, sans casse) : double")
ep = "Séries/Phare/S01E02.mkv"
a = disque(1, "BOX-01", [ep]); b = disque(2, "BOX-02", ["Séries/Le Phare/Saison 1/x.mkv"])
kodi = {"/var/media/BOX-01/" + ep: {"tvdb": 77, "saison": 1, "episode": 2, "titre": "Phare S01E02"},
        "/var/media/BOX-02/Séries/Le Phare/Saison 1/x.mkv": {"tvdb": 77, "tmdb": 5, "saison": 1, "episode": 2, "titre": "Phare S01E02"}}
ok(verdicts(SE.calculer(inv(a, b), None, kodi, set(), MAINTENANT))["Phare S01E02"][0] == SE.AILLEURS, "épisode : tvdb + saison + épisode")
# même épisode, tvdb seul sur A et tmdb seul sur B : aucune famille commune, jamais « seul » des deux côtés (point 2)
kodi = {"/var/media/BOX-01/" + ep: {"tvdb": 77, "saison": 1, "episode": 2, "titre": "Phare S01E02"},
        "/var/media/BOX-02/Séries/Le Phare/Saison 1/x.mkv": {"tmdb": 5, "saison": 1, "episode": 2, "titre": "Phare S01E02"}}
GE = {"version": 1, "maj": MAINTENANT, "a_garder": [], "non_retenus": [], "a_rendre": []}
a = disque(1, "BOX-01", [ep], [{"titre_fr": "Phare S01E02", "tvdb": 77, "saison": 1, "episode": 2, "fichiers": [ep], "sur_station": False}])
b = disque(2, "BOX-02", ["Séries/Le Phare/Saison 1/x.mkv"], [{"titre_fr": "Phare S01E02", "tmdb": 5, "saison": 1, "episode": 2, "fichiers": ["Séries/Le Phare/Saison 1/x.mkv"], "sur_station": False}])
r = SE.calculer(inv(a, b), GE, kodi, set(), MAINTENANT)
VA, VB = verdicts(r, 0)["Phare S01E02"], verdicts(r, 1)["Phare S01E02"]
ok(VA[0] == SE.VERIFIER and VB[0] == SE.VERIFIER and "identifié(s) autrement" in VA[1], "tvdb ici, tmdb là-bas : à vérifier des deux côtés (%s / %s)" % (VA, VB))

# ------------------------------------------------------------ 2. lecture à la station : GET seul, sans jeton
VUS = []


class Station(http.server.BaseHTTPRequestHandler):
    reponses = {}

    def do_GET(self):
        VUS.append((self.command, self.path, dict(self.headers)))
        code, corps = self.reponses.get(self.path, (404, b"{}"))
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(corps)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Station)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % srv.server_address[1]
ok(SE.lire_station(BASE, SE.ROUTE_INVENTAIRE) == (None, SE.MUETTE), "route absente (404) : station muette")
Station.reponses[SE.ROUTE_INVENTAIRE] = (200, b"{abim")
ok(SE.lire_station(BASE, SE.ROUTE_INVENTAIRE) == (None, SE.MUETTE), "JSON illisible : station muette")
ok(SE.lire_station("", SE.ROUTE_INVENTAIRE) == (None, SE.MUETTE) and SE.lire_station("file:///etc/passwd", "")[0] is None, "adresse non http : rien")
gros = json.dumps(dict(inv(*monde()), bourrage="x" * 2000000)).encode()
Station.reponses[SE.ROUTE_INVENTAIRE] = (200, gros)
ok(SE.lire_station(BASE, SE.ROUTE_INVENTAIRE) == (None, SE.TROP_GROS), "inventaire de plus de 2 000 000 octets : « relevé trop gros », pas « muette » (point 5)")
juste = json.dumps(inv(*monde())).encode(); juste += b" " * (2000000 - len(juste))
Station.reponses[SE.ROUTE_INVENTAIRE] = (200, juste)
ok(SE.lire_station(BASE, SE.ROUTE_INVENTAIRE)[1] == "", "inventaire de 2 000 000 octets tout juste : lu")
r = SE.calculer(None, None, {}, set(), MAINTENANT, absence=SE.TROP_GROS)
ok(r["etat"] == "trop-gros" and "trop gros" in r["raisons"][0] and not r["disques"], "trop gros : raison distincte, aucun disque tenu pour vide")
Station.reponses.pop(SE.ROUTE_INVENTAIRE)
ok(all(m == "GET" and not any(k.lower() in ("authorization", "cookie") for k in h) for m, _, h in VUS), "GET seul, aucun jeton envoyé")

# ------------------------------------------------------------ 3. écran dans le faux Kodi
T = tempfile.mkdtemp(prefix="disques-seul-")
K = types.SimpleNamespace(profil="home", prop={}, items=[], joueurs=[], films=[], episodes=[], series=[], rpc=[], url=BASE)


class Element:
    def __init__(self, a="", b="", offscreen=False): self.a, self.b, self.menu = a, b, []
    def getVideoInfoTag(self): return types.SimpleNamespace(setTitle=str, setTagLine=str, setPlot=str)
    def setArt(self, a): pass
    def setProperty(self, k, v): pass
    def addContextMenuItems(self, m): self.menu = m


class Fenetre:
    def __init__(self, i): pass
    def getProperty(self, k): return K.prop.get(k, "")
    def setProperty(self, k, v): K.prop[k] = v
    def clearProperty(self, k): K.prop.pop(k, None)


def rpc(s):
    q = json.loads(s); m = q["method"]; K.rpc.append(m)
    r = {"Player.GetActivePlayers": K.joueurs, "VideoLibrary.GetMovies": {"movies": K.films}, "VideoLibrary.GetTVShows": {"tvshows": K.series},
         "VideoLibrary.GetEpisodes": {"episodes": K.episodes}}.get(m, {"limits": {"total": 0}})
    return json.dumps({"result": r})


mod = lambda nom, **k: sys.modules.__setitem__(nom, types.SimpleNamespace(**k))
mod("xbmc", LOGINFO=1, LOGWARNING=2, LOGERROR=3, log=lambda *a: None, executeJSONRPC=rpc, Player=lambda: types.SimpleNamespace(isPlaying=lambda: False),
    getCondVisibility=lambda c: False, getInfoLabel=lambda l: K.profil if l == "System.ProfileName" else "", executebuiltin=lambda b: None, Monitor=None)
mod("xbmcgui", Window=Fenetre, Dialog=lambda: None, DialogProgressBG=None, ListItem=Element, DLG_YESNO_NO_BTN=10)
mod("xbmcaddon", Addon=lambda i="": types.SimpleNamespace(getAddonInfo=lambda x: "icone", getSetting=lambda x: K.url if (i, x) == ("plugin.video.mes.demandes", "service_url") else ""))
mod("xbmcplugin", addDirectoryItem=lambda h, u, li, d: K.items.append((li.a, li.b, u, li.menu)), setContent=lambda *a: None, endOfDirectory=lambda *a, **k: None)
import registre as RG  # noqa: E402
import systeme as SY  # noqa: E402
RG.DOSSIER = T + "/cfg"; os.makedirs(RG.DOSSIER)
json.dump({"version": 1, "a_adopter": [], "volumes": {"FAUX0001": {"label": "BOX-01", "statut": "connu"}, "FAUX0002": {"label": "BOX-02", "statut": "connu"}}}, open(RG.DOSSIER + "/disques.json", "w"))


def ecran(q):
    K.items.clear(); K.rpc.clear(); VUS.clear()
    sys.argv = ["plugin://plugin.video.mes.disques/", "1", q]
    runpy.run_path(ADD + "/main.py", run_name="__main__")
    return K.items


K.films = [{"file": "/var/media/BOX-01/" + PHARE, "uniqueid": {"tmdb": "900001"}, "title": "Le Phare Inventé", "year": 2031},
           {"file": "/var/media/BOX-02/" + BRUME, "uniqueid": {"tmdb": "900002"}, "title": "Brume Fictive", "year": 2032}]
Station.reponses[SE.ROUTE_INVENTAIRE] = (200, gros)
L = ecran("?action=seul")
ok(L and L[0][0].startswith("À vérifier : relevé de la box trop gros"), "écran : relevé trop gros, dit tel quel (%s)" % L[:1])
Station.reponses.pop(SE.ROUTE_INVENTAIRE)
L = ecran("?action=seul")
ok(L and L[0][0].startswith("À vérifier : la station n'a pas répondu") and all("Seulement sur ce disque" not in x[1] for x in L), "écran, station muette : tout à vérifier (%s)" % L[:2])
ok(any(x[0].strip() == "Le Phare Inventé" for x in L), "écran, station muette : les titres de Kodi restent listés")
a, b = monde(); i = inv(a, b, releve=int(time.time()))
Station.reponses[SE.ROUTE_INVENTAIRE] = (200, json.dumps(i).encode())
Station.reponses[SE.ROUTE_GARDER] = (200, json.dumps(dict(GARDER, maj=int(time.time()))).encode())
L = ecran("?action=seul")
D = {}
for x in L:
    D.setdefault(x[0].strip(), x[1])          # premier disque : BOX-01
ok(D["Le Phare Inventé (2031)"] == "Seulement sur ce disque" and D["Brume Fictive (2032)"].startswith("Aussi ailleurs : BOX-02"), "écran : seul et ailleurs (%s)" % D)
ok(D["BOX-01"].startswith("Branché · 2 seulement ici"), D["BOX-01"])
ok([p for _, p, _ in VUS] == [SE.ROUTE_INVENTAIRE, SE.ROUTE_GARDER], "écran : deux lectures à la station, à l'ouverture seulement")
L = ecran("?action=seul&id=uuid:faux0002")
ok([x[0] for x in L if not x[0].startswith(" ")] == ["BOX-02"], "un seul disque demandé")
for pose in (dict(profil="Enfants"), dict(prop={"QuiRegarde.Enfant": "1"})):
    av = dict(K.__dict__); K.__dict__.update(pose); L = ecran("?action=seul"); K.__dict__.update(av)
    ok(len(L) == 1 and "Non disponible" in L[0][0] and not VUS and "VideoLibrary.GetMovies" not in K.rpc, "profil Enfants : aucun titre, rien lu (%s)" % L)
K.joueurs = [{"playerid": 1}]; L = ecran("?action=seul"); K.joueurs = []
ok(len(L) == 1 and "lecture" in L[0][0] and not VUS, "pendant une lecture : rien lu")

# aucune activité au repos : la liste et le service ne lisent jamais la station
SY.MOUNTINFO = T + "/mountinfo"; open(SY.MOUNTINFO, "w").write("22 1 7:0 / / rw - squashfs /dev/loop0 ro\n"); SY.MEDIA = T + "/media"; os.makedirs(SY.MEDIA)
ecran("")
ok(not VUS, "liste des disques : aucune lecture de la station")
SV = open(ADD + "/service.py", encoding="utf-8").read()
ok(not any(m in SV for m in ("seul", "sante", "urlopen", "urllib")), "service.py : ni seul, ni santé, ni réseau")

# ------------------------------------------------------------ 4. santé des disques
import sante as SA  # noqa: E402
ok(SA.lire(T + "/absent.json") == {}, "aucun fichier de mesure : rien")
A0 = SA.afficher("uuid:FAUX0001", True, {}, MAINTENANT)
ok(A0["sante"] == SA.INCONNU and "inconnue" in A0["texte"], "sans mesure : inconnu, jamais sain par défaut")
BON = {"under": [], "verdict": "ok", "temp": 30, "realloc": 0, "pending": 0}
M = lambda **e: {"uuid:faux0001": e}
af = lambda e, present=True, t=MAINTENANT: SA.afficher("uuid:FAUX0001", present, M(**e), t)
ok(af(dict(v=BON, sante_mesure_le=MAINTENANT))["sante"] == SA.SAIN, "vraie mesure, verdict ok, rien d'anormal : sain")
ok(af(dict(v=dict(BON, verdict=""), sante_mesure_le=MAINTENANT))["sante"] == SA.INCONNU, "mesure sans verdict du disque : inconnu")
ok(af(dict(v=BON))["sante"] == SA.INCONNU, "mesure non datée : inconnu")
ok(af(dict(v={}, sante_mesure_le=MAINTENANT))["sante"] == SA.INCONNU, "disque muet (réponse vide) : inconnu")
x = af(dict(v=dict(BON, pending=3), sante_mesure_le=MAINTENANT))
ok(x["sante"] == SA.SURVEILLER and "secteurs en attente" in x["detail"], "secteurs en attente : à surveiller, dit en clair (%s)" % x)
ok(af(dict(v=dict(BON, verdict="failing"), sante_mesure_le=MAINTENANT))["sante"] == SA.DANGER, "panne annoncée : en danger")
ok(af(dict(v=dict(BON, temp=61), sante_mesure_le=MAINTENANT))["raisons"] == ["hot"], "trop chaud (judge de Moonlight)")
ok(af(dict(sante="sain"))["sante"] == SA.INCONNU and af(dict(sante="sain", sante_mesure_le=MAINTENANT))["sante"] == SA.SAIN, "champ sante du registre : sain seulement avec une date de mesure")
ok(af(dict(sante="super", sante_mesure_le=MAINTENANT))["sante"] == SA.INCONNU, "valeur inconnue : inconnu")
ok(af(dict(sante="sain", sante_mesure_le=MAINTENANT + 7200))["sante"] == SA.INCONNU, "mesure datée du futur : inconnu")
x = af(dict(sante="sain", sante_mesure_le=MAINTENANT - 8 * J))
ok(x["sante"] == SA.INCONNU and "plus de 7 jours" in x["detail"], "mesure de plus de 7 jours : inconnu à l'affichage (%s)" % x)
ok(af(dict(sante="sain", sante_mesure_le=MAINTENANT - 6 * J))["sante"] == SA.SAIN, "mesure de 6 jours : gardée")
x = af(dict(sante="en-danger", sante_mesure_le=MAINTENANT), present=False)
ok(x["sante"] == SA.INCONNU and "danger" not in json.dumps(x, ensure_ascii=False) and "débranché" in x["detail"], "disque absent : inconnu, jamais sa dernière valeur (%s)" % x)
x = af(dict(sante="a-surveiller", sante_mesure_le=MAINTENANT, sante_raisons=["pending", "PENDING", "rm -rf /", "pendingé", "hot", "pending", 3]))
ok(x["raisons"] == ["pending", "hot"] and "rm" not in x["detail"] and "PENDING" not in x["detail"], "sante_raisons : liste fermée, ASCII minuscule, mot inconnu ignoré (%s)" % x)
SF = T + "/sante.json"
UNE = {"uuid:FAUX0001": {"sante": "sain", "sante_mesure_le": MAINTENANT}}
json.dump({"version": 1, "disques": UNE}, open(SF, "w")); ok(list(SA.lire(SF)) == ["uuid:faux0001"], "fichier de mesure version 1 : lu")
for mal in ({"version": 2, "disques": UNE}, {"version": True, "disques": UNE}, {"disques": UNE}, {"version": 1, "disques": [UNE]}, "texte"):
    json.dump(mal, open(SF, "w")); ok(SA.lire(SF) == {}, "fichier de mesure en version inconnue ou mal formé : ignoré (%r)" % (mal,))
SRC = open(ADD + "/sante.py", encoding="utf-8").read()
ok(not os.path.exists(ADD + "/smart.py") and "subprocess" not in SRC and "ioctl" not in SRC, "aucun outil de mesure installé ni lancé")

# écran santé dans le faux Kodi : BOX-01 branché, BOX-02 débranché
os.makedirs(SY.MEDIA + "/BOX-01/Films")
json.dump({"version": 1, "disques": {"uuid:FAUX0001": {"sante": "sain", "sante_mesure_le": int(time.time()) - 8 * J},
                                     "uuid:FAUX0002": {"sante": "sain", "sante_mesure_le": int(time.time())}}}, open(SF, "w"))
avant = open(SF, "rb").read(); SA.FICHIER = SF
L = ecran("?action=sante"); D = {x[0]: x[1] for x in L}
ok(D["BOX-01"].startswith("Branché · Santé : inconnue") and "plus de 7 jours" in D["BOX-01"], "écran : mesure ancienne, inconnue (%s)" % D)
ok(D["BOX-02"].startswith("Débranché · Santé : inconnue") and "bonne" not in D["BOX-02"], "écran : disque absent, inconnu (%s)" % D)
ok(open(SF, "rb").read() == avant, "valeur stockée jamais changée")
ok(not VUS, "écran santé : aucune lecture de la station")
json.dump({"version": 1, "disques": {"uuid:FAUX0001": {"sante": "sain", "sante_mesure_le": int(time.time())}}}, open(SF, "w"))
ok(ecran("?action=sante")[0][1].startswith("Branché · Santé : bonne"), "écran : mesure récente, bonne")
os.remove(SF); ok(all("inconnue" in x[1] for x in ecran("?action=sante")), "écran : sans fichier de mesure, tout inconnu")
for pose in (dict(profil="Enfants"), dict(prop={"QuiRegarde.Enfant": "1"})):
    av = dict(K.__dict__); K.__dict__.update(pose); L = ecran("?action=sante"); K.__dict__.update(av)
    ok(len(L) == 1 and "Non disponible" in L[0][0], "profil Enfants : écran santé fermé")
MA = open(ADD + "/main.py", encoding="utf-8").read()
ok('menu=[("Éjecter", "RunPlugin(%s)" % u)] + (menu_copies(us[0]) if len(us) == 1 else []) + ECRANS' in MA and '("Santé des disques", "Container.Update(%s)" % lien(action="sante"))' in MA, "liste : entrées Seul et Santé dans le menu des disques branchés, après Éjecter")

srv.shutdown()
print("disques-seul-sante : %d contrôles, tout passe" % n)
