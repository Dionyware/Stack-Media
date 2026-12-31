#!/usr/bin/env python3
"""Essai hors ligne de scripts/durees-taches.py (durees-taches-20261228) : faux systemctl (list-units et show servis depuis un fichier
JSON), exécutions fabriquées. Aucun vrai systemd interrogé, rien d'écrit hors d'un dossier temporaire. L'environnement est nettoyé au
départ (NOTIFS_POLITIQUE, NTFY_ESSAI et variables DUREES_TACHES_* d'une autre session écartées) et MEDIA_STACK_RACINE fixé sur le dépôt
qui contient cet essai (arbre de travail compris). Code 0 si tout passe, 1 sinon."""
import contextlib, gzip, importlib.util, io, json, os, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
for k in list(os.environ):
    if k in ("NOTIFS_POLITIQUE", "NTFY_ESSAI") or k.startswith("DUREES_TACHES_"):
        del os.environ[k]
os.environ["MEDIA_STACK_RACINE"] = os.path.dirname(SCRIPTS)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="durees-taches-test-")
DOSSIER, DONNEES, FAUX = TMP + "/durees", TMP + "/systemd.json", TMP + "/systemctl"
os.environ.update({"DUREES_TACHES_DOSSIER": DOSSIER, "DUREES_TACHES_SYSTEMCTL": FAUX, "FAUX_SYSTEMCTL_DONNEES": DONNEES})
ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


# ---------------------------------------------------------------- faux systemctl
with open(FAUX, "w") as h:
    h.write(r'''#!/usr/bin/python3 -I
import json, os, sys
d = json.load(open(os.environ["FAUX_SYSTEMCTL_DONNEES"]))
a = sys.argv[1:]
open(os.environ["FAUX_SYSTEMCTL_DONNEES"] + ".appels", "a").write(" ".join(a[:1]) + "\n")
if a[:1] == ["list-units"]:
    for u, p in d.items():
        print("%s loaded %s %s Tâche" % (u, p.get("ActiveState", "inactive"), p.get("SubState", "dead")))
elif a[:1] == ["show"]:
    props = [x[2:] for x in a if x.startswith("-p")]
    for u in [x for x in a[1:] if not x.startswith("-")]:
        if u not in d:
            continue
        for k in props:
            print("%s=%s" % (k, u if k == "Id" else d[u].get(k, "")))
        print()
else:
    sys.exit(1)
''')
os.chmod(FAUX, 0o755)

spec = importlib.util.spec_from_file_location("durees_taches", SCRIPTS + "/durees-taches.py")
dt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dt)

J = lambda h, m=0, jour=28: int(time.mktime((2026, 12, jour, h, m, 0, 0, 0, -1)))
M = J(8)


def unite(debut, fin, res="success", code=0, etat="inactive", sous="dead", pre=0, cpu=2_500_000_000, lu=4096, ecrit=8192, mc=1, main=True):
    return {"ActiveState": etat, "SubState": sous, "Result": res, "ExecMainStartTimestamp": ("@%d" % (debut + pre)) if main else "",
            "ExecMainExitTimestamp": ("@%d" % (fin - 1)) if main else "", "ExecMainCode": str(mc), "ExecMainStatus": str(code),
            "InactiveExitTimestamp": "@%d" % debut, "InactiveEnterTimestamp": "@%d" % fin, "CPUUsageNSec": str(cpu),
            "IOReadBytes": str(lu) if lu is not None else "[not set]", "IOWriteBytes": str(ecrit) if ecrit is not None else "[not set]"}


def poser(d):
    json.dump(d, open(DONNEES, "w"))


# 1. exécution d'une unité
e = dt.execution(dict(unite(J(3), J(3, 30), pre=5), Id="media-son-animation.service"))
verifier("exécution : début = sortie de l'état inactif (ExecStartPre compris), fin = retour à l'inactif",
         e and e["debut"] == J(3) and e["fin"] == J(3, 30) and e["duree"] == 1800 and e["tache"] == "son-animation")
verifier("exécution : CPU en secondes, E/S en octets, résultat et code", e["cpu"] == 2.5 and e["lu"] == 4096 and e["ecrit"] == 8192
         and e["resultat"] == "success" and e["code"] == 0)
verifier("exécution : en cours -> rien", dt.execution(dict(unite(J(3), J(3, 30), etat="activating", sous="start"), Id="media-x.service")) is None)
verifier("exécution : sautée par une condition -> rien",
         dt.execution(dict(unite(J(3), J(3, 1), res="exec-condition", main=False), Id="media-x.service")) is None)
e = dt.execution(dict(unite(J(3), J(3, 1), res="exit-code", main=False, etat="failed", sous="failed"), Id="media-x.service"))
verifier("exécution : ExecStartPre en échec -> notée en échec", e and e["resultat"] == "exit-code" and e["duree"] == 60)
e = dt.execution(dict(unite(J(3), J(5), res="timeout", code=15, mc=2, etat="failed", sous="failed"), Id="media-x.service"))
verifier("exécution : tuée par un signal -> SIGTERM noté", e and e.get("signal") == "SIGTERM" and e["resultat"] == "timeout")
e = dt.execution(dict(unite(J(3), J(3, 1), lu=None, ecrit=None, etat="active", sous="exited"), Id="media-stack.service"))
verifier("exécution : RemainAfterExit (active/exited) notée, E/S non comptées -> null", e and e["lu"] is None and e["fin"] == J(3, 1) - 1)
verifier("exécution : jamais lancée -> rien", dt.execution({"Id": "media-x.service", "ActiveState": "inactive", "SubState": "dead",
                                                            "Result": "success"}) is None)

# 2. relevé écrit, sans doublon
SYST = {"media-st-traduire.service": unite(J(1), J(1, 40)), "media-dv-cm.service": unite(J(5, 55), J(6, 18)),
        "media-pwa-garde.service": unite(J(5, 46), J(6, 22)), "media-assistant.service": dict(unite(J(0), J(0)), ActiveState="active",
                                                                                               SubState="running", ExecMainExitTimestamp=""),
        "media-durees-taches.service": unite(J(7, 52), J(7, 52)), "media-vus.service": unite(J(7), J(7), res="exec-condition", main=False)}
poser(SYST)
verifier("relevé : dossier absent avant le premier passage", not os.path.exists(DOSSIER))
out = io.StringIO()
with contextlib.redirect_stdout(out):
    dt.main(["--simuler"])
verifier("--simuler : 3 exécutions terminées, rien d'écrit", "3 avec une exécution terminée" in out.getvalue() and not os.path.exists(DOSSIER))
verifier("--simuler : tâches lourdes marquées, exemple de ligne JSON", "dv-cm *" in out.getvalue() and '"tache":' in out.getvalue())
verifier("appliquer : code 0", dt.appliquer(M) == 0)
F = DOSSIER + "/2026-12.jsonl"
lignes = [json.loads(l) for l in open(F)]
verifier("appliquer : 3 lignes (ni le service en cours, ni le relevé lui-même, ni la tâche sautée)",
         sorted(l["tache"] for l in lignes) == ["dv-cm", "pwa-garde", "st-traduire"])
etat = json.load(open(DOSSIER + "/etat.json"))
verifier("appliquer : etat.json (dernier passage, début vu par unité)", etat["dernier"] == M and etat["vu"]["media-dv-cm.service"] == J(5, 55))
dt.appliquer(M + 900)
verifier("deuxième passage : aucun doublon", len(open(F).readlines()) == 3)
SYST["media-st-traduire.service"] = unite(J(8, 5), J(8, 9), res="exit-code", code=1, etat="failed", sous="failed")
poser(SYST)
dt.appliquer(M + 1800)
verifier("nouvelle exécution d'une tâche : une ligne de plus", len(open(F).readlines()) == 4)
os.remove(DOSSIER + "/etat.json")
dt.appliquer(M + 2700)
verifier("etat.json perdu : clés relues dans les fichiers, aucun doublon", len(open(F).readlines()) == 4
         and os.path.exists(DOSSIER + "/etat.json"))
appels = open(DONNEES + ".appels").read().split()
verifier("faux systemctl : seulement list-units et show (lecture seule)", set(appels) == {"list-units", "show"})
with open(F, "a") as h:
    h.write('{"unite":"media-x.service","debut":12')        # ligne tronquée (arrêt brutal)
verifier("ligne tronquée ignorée à la lecture", len(dt.lire_executions(J(0), M + 3600)) == 4)

# 3. entretien : mois passés compressés, au-delà de 90 jours supprimés
os.makedirs(DOSSIER, exist_ok=True)
with open(DOSSIER + "/2026-11.jsonl", "w") as h:
    h.write(json.dumps({"unite": "media-dv-cm.service", "tache": "dv-cm", "debut": J(5, 0, 1) - 30 * 86400, "fin": J(5, 10, 1) - 30 * 86400,
                        "duree": 600, "resultat": "success", "code": 0}) + "\n")
open(DOSSIER + "/2026-08.jsonl", "w").write("{}\n")
open(DOSSIER + "/2026-09.jsonl", "w").write("{}\n")
open(DOSSIER + "/2026-10.jsonl", "w").write("{}\n")
J2 = int(time.mktime((2027, 1, 2, 8, 0, 0, 0, 0, -1)))
dt.entretenir(J2, DOSSIER)
reste = sorted(os.listdir(DOSSIER))
verifier("entretien : août et septembre supprimés (fin le 01/10, plus de 90 jours avant le 02/01), novembre et décembre compressés",
         "2026-08.jsonl" not in reste and "2026-09.jsonl.gz" not in reste and "2026-09.jsonl" not in reste and "2026-11.jsonl.gz" in reste and "2026-12.jsonl.gz" in reste and "2026-11.jsonl" not in reste)
verifier("entretien : octobre gardé (fin le 01/11, moins de 90 jours)", "2026-10.jsonl.gz" in reste)
verifier("lecture des mois compressés", len(dt.lire_executions(J(0, 0, 1) - 31 * 86400, M + 3600)) == 5)
os.remove(DOSSIER + "/2026-12.jsonl.gz")
for f in ("2026-11.jsonl.gz", "2026-10.jsonl.gz"):
    os.remove(DOSSIER + "/" + f)


# 4. résumé et analyse de la nuit (exécutions fabriquées)
def ex(tache, d, f, res="success", code=0):
    return {"unite": "media-%s.service" % tache, "tache": tache, "debut": d, "fin": f, "duree": f - d, "cpu": 1.0, "lu": 0, "ecrit": 0,
            "resultat": res, "code": code}


histo = []
for j in range(21, 28):                                   # 7 nuits d'habitude : dv-cm 10 min, remux-file 5 min, garde-canal 2 s
    histo += [ex("dv-cm", J(5, 0, j), J(5, 10, j)), ex("remux-file", J(3, 0, j), J(3, 5, j)), ex("garde-canal", J(3, 2, j), J(3, 2, j) + 2)]
nuit_ok = [ex("dv-cm", J(5), J(5, 12)), ex("remux-file", J(3), J(3, 6)), ex("garde-canal", J(3, 2), J(3, 2) + 5),
           ex("reperes", J(1), J(1, 10)), ex("st-traduire", J(1, 5), J(1, 20))]
a = dt.analyser_nuit(histo + nuit_ok, M)
verifier("nuit normale : pas d'échec, pas de lente, pas de chevauchement lourd (reperes n'est pas lourde)",
         not a["echecs"] and not a["lentes"] and not a["lourdes"])
verifier("nuit normale : tâche la plus longue = st-traduire 15 min", a["plus_longue"][:2] == ("st-traduire", 900) and a["executions"] == 5)
verifier("garde-canal 5 s au lieu de 2 s : pas « lente » (moins d'1 min d'écart)", not any(x[0] == "garde-canal" for x in a["lentes"]))
nuit_ko = [ex("dv-cm", J(5), J(5, 45)), ex("pwa-garde", J(5, 30), J(6, 10)), ex("remux-file", J(3), J(3, 6), res="exit-code", code=1)]
a = dt.analyser_nuit(histo + nuit_ko, M)
verifier("dv-cm 45 min au lieu de 10 : lente", [x[0] for x in a["lentes"]] == ["dv-cm"] and a["lentes"][0][2] == 600)
verifier("remux-file en échec (code 1)", a["echecs"] == [("remux-file", J(3), "exit-code", 1)])
verifier("dv-cm et pwa-garde (lourdes) en même temps 15 min", len(a["lourdes"]) == 1 and a["lourdes"][0]["duree"] == 900)
# relecture-20261228 : sous le verrou commun de nuit (après sa pose le 28/12 14:17), une tâche qui attend l'autre n'est pas un
# chevauchement ; un passage sauté (code 75) n'est ni lent ni « le plus long »
J29 = lambda h, m=0: J(h, m, 29)
M29 = J29(8)
sous_verrou = [ex("son-animation", J29(3, 21), J29(3, 51)), ex("bazarr-synchro-lot", J29(3, 35), J29(4, 8)),
               dict(ex("remux-file", J29(3, 10), J29(3, 55)), saute=True)]
a = dt.analyser_nuit(histo + sous_verrou, M29)
verifier("verrou de nuit : attente de bazarr-synchro-lot derrière son-animation, pas un chevauchement lourd", not a["lourdes"])
verifier("verrou de nuit : remux-file sauté (75) ni lent ni le plus long", not any(x[0] == "remux-file" for x in a["lentes"])
         and a["plus_longue"][0] == "bazarr-synchro-lot")
c = dt.chevauchements(sous_verrou, (J29(0), J29(7)))
verifier("verrou de nuit : paire marquée « verrou », le sauté ignoré", len(c) == 1 and c[0]["verrou"] and not c[0]["lourdes"])
p = dict(unite(J29(3, 10), J29(3, 55), code=75), Id="media-remux-file.service", SuccessExitStatus="75")
verifier("exécution : code 75 d'une tâche sous verrou -> sautée, réussie", dt.execution(p).get("saute") and dt.execution(p)["resultat"] == "success")
# contre-lecture-st-20261229 (M1) : st-suspects et st-ocr-jour sont lancées sous le verrou commun ; leur code 75 est un passage sauté
for u in ("st-suspects", "st-ocr-jour"):
    p = dict(unite(J29(6, 40), J29(7, 10), code=75), Id="media-%s.service" % u, SuccessExitStatus="75")
    verifier("exécution : code 75 de %s (sous verrou) -> sautée, réussie" % u, bool(dt.execution(p).get("saute")) and dt.execution(p)["resultat"] == "success")
a = dt.analyser_nuit(histo + [dict(ex("st-suspects", J29(6, 40), J29(7, 10), code=75), saute=True), ex("st-calage", J29(6, 20), J29(6, 58))], M29)
verifier("verrou de nuit : st-suspects qui attend st-calage puis renonce : ni chevauchement lourd, ni lente", not a["lourdes"]
         and not any(x[0] == "st-suspects" for x in a["lentes"]))
import glob, re as _re
sous = sorted(dt.tache_de(os.path.basename(f)) for f in glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media-*.service"))
              if _re.search(r"^ExecStart=.*flock .*-E 75 /run/media-nuit-gpu\.lock", open(f, encoding="utf-8").read(), _re.M))
# Unités préparées mais NON installées : hors de VERROU_NUIT exprès, sinon chaine-nuit dirait chaque matin « pas lancée
# (minuterie absente) ». Le jour de leur installation, les ajouter à VERROU_NUIT et les retirer d'ici.
# minuteries-finitions-20261229 : pistes-defaut-lot et st-traduire-jour sont installées (29/12/2026, 09:15) : plus aucune exemption.
PREPAREES_NON_INSTALLEES = ()
manquent = [t for t in sous if t not in dt.VERROU_NUIT and t not in PREPAREES_NON_INSTALLEES]
verifier("toute unité du dépôt lancée sous le verrou commun (flock -E 75) est dans VERROU_NUIT (hors préparées non installées) : %s" % ", ".join(manquent),
         len(sous) >= 12 and not manquent)
verifier("une unité « préparée non installée » n'est pas déjà suivie (sinon la retirer de l'exemption)",
         not any(t in dt.VERROU_NUIT for t in PREPAREES_NON_INSTALLEES))
# minuteries-finitions-20261229 : les deux minuteries installées le 29/12 sont suivies ; leur code 75 est un passage sauté, le code 3 du
# lot des pistes (« la box lit ») reste une exécution réussie ordinaire
verifier("verrou : pistes-defaut-lot et st-traduire-jour suivies, et lancées sous le verrou dans le dépôt",
         all(t in dt.VERROU_NUIT and t in sous for t in ("pistes-defaut-lot", "st-traduire-jour")))
for u, h, ses in (("pistes-defaut-lot", (5, 25), "75 3"), ("st-traduire-jour", (12, 5), "75")):
    p = dict(unite(J29(*h), J29(h[0], h[1] + 15), code=75), Id="media-%s.service" % u, SuccessExitStatus=ses)
    verifier("exécution : code 75 de %s (sous verrou) -> sautée, réussie" % u, bool(dt.execution(p).get("saute")) and dt.execution(p)["resultat"] == "success")
p = dict(unite(J29(5, 25), J29(5, 26), code=3), Id="media-pistes-defaut-lot.service", SuccessExitStatus="75 3")
verifier("exécution : code 3 de pistes-defaut-lot (la box lit) -> réussie, pas « sautée faute de verrou »",
         not dt.execution(p).get("saute") and dt.execution(p)["resultat"] == "success")
c = dt.chevauchements([ex("dv-cm", J29(4, 35), J29(5, 31)), ex("pistes-defaut-lot", J29(5, 25), J29(5, 40))], (J29(0), J29(7)))
verifier("verrou de nuit : pistes-defaut-lot qui attend dv-cm : paire marquée « verrou » (attente, pas un vrai chevauchement)",
         len(c) == 1 and c[0]["verrou"] and not c[0]["lourdes"])
p = dict(unite(J29(12, 6), J29(12, 36), code=2), Id="media-tests-nuit.service", SuccessExitStatus="3 75")
verifier("exécution : Result=success mais code 2 hors SuccessExitStatus (reset-failed) -> échec", dt.execution(p)["resultat"] == "exit-code")
p = dict(unite(J29(5, 45), J29(6, 20), code=1), Id="media-pwa-garde.service", SuccessExitStatus="1 75")
verifier("exécution : code 1 prévu par SuccessExitStatus -> réussie", dt.execution(p)["resultat"] == "success")
a = dt.analyser_nuit([ex("dv-cm", J(5, 0, 27), J(5, 10, 27)), ex("dv-cm", J(5), J(6))], M)
verifier("médiane sur moins de 3 autres exécutions : pas de jugement « lente »", not a["lentes"])
a = dt.analyser_nuit([ex("dv-cm", J(9, 0, 27), J(10, 0, 27)), ex("pwa-garde", J(9, 30, 27), J(10, 30, 27))], M)
verifier("chevauchement de la veille en journée : hors de la nuit jugée", not a["lourdes"] and a["executions"] == 0)
a = dt.analyser_nuit([ex("dv-cm", J(6, 50), J(7, 30))], J(6, 55))
verifier("nuit en cours (06:55) : exécution commencée comptée", a["executions"] == 1)

for f in dt.fichiers(DOSSIER):
    os.remove(f[1])
with open(DOSSIER + "/2026-12.jsonl", "w") as h:
    for e in histo + nuit_ko + [ex("dv-cm", J(14), J(15)), ex("pwa-garde", J(14), J(15))]:
        h.write(json.dumps(e) + "\n")
r = dt.resume(M - 7 * 86400, M + 7 * 3600)
verifier("résumé : médiane et max par tâche", r["taches"]["dv-cm"]["mediane"] == 600 and r["taches"]["dv-cm"]["max"] == 3600
         and r["taches"]["dv-cm"]["lourde"])
verifier("résumé : échecs listés", [x["resultat"] for x in r["taches"]["remux-file"]["echecs"]] == ["exit-code"])
derniere = [n for n in r["nuits"] if n["debut"] == J(0)][0]
verifier("résumé : chevauchement de nuit (lourdes), pas celui de 14:00",
         len(derniere["chevauchements"]) == 1 and derniere["chevauchements"][0]["lourdes"] and derniere["chevauchements"][0]["duree"] == 900)
verifier("résumé : tâches de 2 s ignorées pour les chevauchements", all("garde-canal" not in (c["a"], c["b"])
                                                                       for n in r["nuits"] for c in n["chevauchements"]))
t = dt.texte_resume(r, 7)
verifier("résumé texte : tâche, médiane, max, LOURDES", "dv-cm *" in t and "10 min" in t and "LOURDES dv-cm + pwa-garde" in t)
with contextlib.redirect_stderr(io.StringIO()):
    verifier("--resume --jours invalide -> 2", dt.main(["--resume", "--jours", "abc"]) == 2 and dt.main(["--resume", "--jours", "0"]) == 2)
    verifier("sans argument -> 2 (usage)", dt.main([]) == 2)

# 5. retour
with contextlib.redirect_stdout(io.StringIO()):
    dt.retour(DOSSIER)
verifier("--retour : dossier supprimé", not os.path.exists(DOSSIER))
verifier("environnement nettoyé : ni NOTIFS_POLITIQUE ni NTFY_ESSAI", "NOTIFS_POLITIQUE" not in os.environ and "NTFY_ESSAI" not in os.environ)
verifier("MEDIA_STACK_RACINE = dépôt de l'essai", os.environ["MEDIA_STACK_RACINE"] == os.path.dirname(SCRIPTS))

import shutil
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérification(s), %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
