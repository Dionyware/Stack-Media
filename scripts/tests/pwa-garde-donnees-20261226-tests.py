#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pwa-garde-donnees-20261226-tests.py (lot A, 26/12/2026) : garde de pwa-qualite, « fichier de données modifié pendant l'essai ».
Deux cas : un journal changé par un VRAI client seulement (aucune ligne « essai ») -> information (lignes listées) ; une ligne de l'essai,
une ligne illisible, un fichier non JSONL ou une écriture non expliquée -> le défaut reste grave. Plus : versions.py marque « essai » ses lignes
écrites pendant une requête d'essai. Hors réseau, dossiers temporaires seulement.
usage : python3 -I pwa-garde-donnees-20261226-tests.py [dossier scripts] [dossier app]"""
import ast, json, os, re, sys, tempfile, threading, time

ICI = os.path.dirname(os.path.abspath(__file__))
A = [a for a in sys.argv[1:] if not a.startswith("--")]
SCRIPTS = os.path.abspath(A[0] if A else os.path.join(ICI, ".."))
APP = os.path.abspath(A[1] if len(A) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
sys.path.insert(0, SCRIPTS)
import pwa_essai_commun as C

ok = ko = 0


def verifier(nom, cond, det=""):
    global ok, ko
    ok, ko = ok + bool(cond), ko + (not cond)
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(det)[:300]))


T = tempfile.mkdtemp(prefix="garde-donnees-")
os.makedirs(T + "/versions")
os.makedirs(T + "/mobile")
debut = time.time() - 60
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t))


def ecrire(rel, lignes):
    with open(os.path.join(T, rel), "w", encoding="utf-8") as f:
        for l in lignes:
            f.write((l if isinstance(l, str) else json.dumps(l, ensure_ascii=False)) + "\n")


ancienne = {"quand": iso(debut - 3600), "action": "garder", "cible": "movie:1", "source": "pwa"}
reelle = {"quand": iso(debut + 30), "action": "recherche", "cible": "tv:1408:4", "qui": "parent", "titre": "House", "source": "sonarr"}

# cas 1 : vrai client seulement -> information
ecrire("versions/journal.jsonl", [ancienne, reelle])
o = C.trier_donnees({"donnees_modifiees": ["versions/journal.jsonl"], "ecritures_non_expliquees": 0}, debut, T)
verifier("vrai client seul : plus dans donnees_modifiees (plus grave)", o["donnees_modifiees"] == [], o)
v = (o.get("donnees_vrai_client") or [{}])[0]
verifier("vrai client seul : listé en information, avec la ligne (House, parent, sonarr)", v.get("fichier") == "versions/journal.jsonl" and v.get("n") == 1
         and v["lignes"][0].get("titre") == "House" and v["lignes"][0].get("qui") == "parent", o)
verifier("vrai client seul : la ligne d'avant l'essai n'est pas comptée", v.get("n") == 1, v)

# cas 2 : une ligne de l'essai -> grave
ecrire("versions/journal.jsonl", [ancienne, reelle, dict(reelle, quand=iso(debut + 40), essai=True)])
o = C.trier_donnees({"donnees_modifiees": ["versions/journal.jsonl"], "ecritures_non_expliquees": 0}, debut, T)
verifier("ligne marquée essai : le défaut reste grave", o["donnees_modifiees"] == ["versions/journal.jsonl"] and not o.get("donnees_vrai_client"), o)

# cas 3 : écriture non expliquée vue par le serveur -> grave, même sans ligne d'essai
ecrire("versions/journal.jsonl", [ancienne, reelle])
o = C.trier_donnees({"donnees_modifiees": ["versions/journal.jsonl"], "ecritures_non_expliquees": 1}, debut, T)
verifier("écriture non expliquée : le défaut reste grave", o["donnees_modifiees"] == ["versions/journal.jsonl"] and not o.get("donnees_vrai_client"), o)

# cas 4 : ligne illisible ou non datée -> grave
ecrire("versions/journal.jsonl", [ancienne, reelle, "{abîmée"])
o = C.trier_donnees({"donnees_modifiees": ["versions/journal.jsonl"], "ecritures_non_expliquees": 0}, debut, T)
verifier("ligne illisible : le défaut reste grave", o["donnees_modifiees"] == ["versions/journal.jsonl"], o)

# cas 5 : fichier changé sans ligne datée de l'essai (réécrit, tourné) -> grave
ecrire("versions/journal.jsonl", [ancienne])
o = C.trier_donnees({"donnees_modifiees": ["versions/journal.jsonl"], "ecritures_non_expliquees": 0}, debut, T)
verifier("aucune ligne datée de l'essai : le défaut reste grave", o["donnees_modifiees"] == ["versions/journal.jsonl"], o)

# cas 6 : base ou JSON (pas un journal) -> grave ; journal à date epoch (« t ») d'un vrai client -> information
ecrire("mobile/lectures.jsonl", [{"t": int(debut) - 100, "ev": "demarrage"}, {"t": int(debut) + 20, "ev": "flux", "app": "VLC"}])
o = C.trier_donnees({"donnees_modifiees": ["ma-liste.json", "mobile/lectures.jsonl"], "ecritures_non_expliquees": 0}, debut, T)
verifier("ma-liste.json reste grave, lectures.jsonl (date epoch, vrai client) en information",
         o["donnees_modifiees"] == ["ma-liste.json"] and [x["fichier"] for x in o.get("donnees_vrai_client") or []] == ["mobile/lectures.jsonl"], o)

# cas 7 (02/01/2027) : tickets de « Choisir la version ». Déposé avant l'essai et suivi par la station pendant l'essai -> information ; tout autre -> grave
os.makedirs(T + "/versions/file")
TK = "versions/file/20270102-040659-acheebb.json"
suivi = {"id": "20270102-040659-acheebb", "quand": int(debut) - 5000, "maj": int(debut) + 30, "etat": "fini", "titre": "Titre d'essai"}


def ticket(t, inexpliquees=0, rel=TK):
    with open(os.path.join(T, rel), "w", encoding="utf-8") as f:
        f.write(t if isinstance(t, str) else json.dumps(t))
    return C.trier_donnees({"donnees_modifiees": [rel], "ecritures_non_expliquees": inexpliquees}, debut, T)


o = ticket(suivi)
verifier("ticket d'avant l'essai, mis à jour par la station : information, plus grave", o["donnees_modifiees"] == []
         and [x["fichier"] for x in o.get("donnees_station") or []] == [TK] and o["donnees_station"][0]["etat"] == "fini", o)
for nom, t, n in (("déposé pendant l'essai", dict(suivi, quand=int(debut) + 10), 0), ("marqué « essai »", dict(suivi, essai=True), 0),
                  ("marqué « simulation »", dict(suivi, simulation=True), 0), ("illisible", "{abîmé", 0), ("qui n'est pas un objet", "[]", 0),
                  ("sans date de dépôt", {k: v for k, v in suivi.items() if k != "quand"}, 0), ("à date écrite en texte", dict(suivi, quand="hier"), 0),
                  ("changé sans nouvelle date de la station", dict(suivi, maj=int(debut) - 100), 0), ("avec une écriture non expliquée", suivi, 1)):
    o = ticket(t, n)
    verifier("ticket %s : le défaut reste grave" % nom, o["donnees_modifiees"] == [TK] and not o.get("donnees_station"), o)
ticket(suivi)
o = C.trier_donnees({"donnees_modifiees": ["ma-liste.json", TK], "ecritures_non_expliquees": 0}, debut, T)
verifier("ticket suivi par la station et ma-liste.json changés ensemble : ma-liste.json reste grave", o["donnees_modifiees"] == ["ma-liste.json"] and len(o.get("donnees_station") or []) == 1, o)

# versions.py : une ligne écrite pendant une requête d'essai porte « essai »: true, les autres non
src = open(APP + "/versions.py", encoding="utf-8").read()
fn = [ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "journaliser"][0]
J = T + "/versions/journal-essai.jsonl"
ess = threading.local()
G = {"time": time, "json": json, "os": os, "JOURNAL": J, "_VERROU": threading.Lock(), "log": print, "CTX": {"dispo": type("D", (), {"_ESSAI": ess})}}
exec(fn, G)
ess.oui = True
G["journaliser"]("recherche", "movie:1", {"titre": "Essai"})
ess.oui = False
G["journaliser"]("recherche", "movie:2", {"titre": "Vrai"})
L = [json.loads(x) for x in open(J, encoding="utf-8")]
verifier("versions.py : ligne d'une requête d'essai marquée essai, ligne d'un vrai client sans marque", L[0].get("essai") is True and "essai" not in L[1], L)

# pwa-qualite.py : l'information est écrite au rapport sans compter comme grave
q = open(SCRIPTS + "/pwa-qualite.py", encoding="utf-8").read()
verifier("pwa-qualite.py : donnees_station -> gravité « information »", re.search(r'serveur\.get\("donnees_station"\)\:.*?gravite="information"', q, re.S))
verifier("pwa-qualite.py : donnees_vrai_client -> gravité « information »", 'serveur.get("donnees_vrai_client")' in q and 'gravite="information"' in q)
print("pwa-garde-donnees-20261226 : %d ok, %d échec(s)" % (ok, ko))
sys.exit(1 if ko else 0)
