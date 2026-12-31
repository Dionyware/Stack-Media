#!/usr/bin/env python3
"""Essai de scripts/qualite/trident-fusion-demandes.py (trident-fusion-demandes-20261229) : un FAUX dossier de demandes et un FAUX
trident-fusion (petit script qui note ses appels et répond ce que le scénario lui dicte), tout dans un dossier temporaire. Rien n'est lu
ni écrit dans la vraie pile ; ni Radarr, ni Sonarr, ni la box, ni le vrai outil. Cas : fait, refus, report horaire, box en lecture,
retour, demande mal formée, deux demandes en même temps (et deux passages en même temps), épisodes, arrêt en pleine fusion, demande
périmée, et « sans demande déposée, rien n'est appliqué » même si des verdicts de fusion existent ailleurs.
Code 0 si tout passe, 1 sinon. Durée : une dizaine de secondes."""
import json, os, shutil, signal, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(ICI), "qualite", "trident-fusion-demandes.py")
TMP = tempfile.mkdtemp(prefix="trident-fusion-demandes-test-")
PAGE, ETAT = TMP + "/page", TMP + "/etat"
DEMANDES, ETATS = PAGE + "/demandes", PAGE + "/etats"
A_TRAITER, TERMINEES, REJETS = ETAT + "/demandes/a-traiter", ETAT + "/demandes/terminees", ETAT + "/demandes/rejets"
FAUX, SCENARIO, APPELS = TMP + "/faux-trident-fusion.py", TMP + "/scenario.json", TMP + "/appels.jsonl"
ECHECS, N = [], [0]

with open(FAUX, "w", encoding="utf-8") as f:
    f.write('''import json, os, signal, sys, time
ICI = os.path.dirname(os.path.abspath(__file__))
a = sys.argv[1:]
mode = "retour" if "--retour" in a else "appliquer" if "--appliquer" in a else "simuler"
def val(o):
    return a[a.index(o) + 1] if o in a else ""
def noter(**k):
    with open(ICI + "/appels.jsonl", "a") as f:
        f.write(json.dumps(dict(k, args=a, mode=mode, pid=os.getpid(), t=time.time())) + "\\n")
def arret(*_):
    noter(evenement="arrete")
    sys.exit(143)
signal.signal(signal.SIGTERM, arret)
sc = json.load(open(ICI + "/scenario.json"))
r = None
for cle in ("%s:%s:%s" % (mode, val("--download-id") or val("--retour"), val("--sonarr-episode-id")), "%s:%s" % (mode, val("--download-id") or val("--retour")), mode):
    if cle in sc:
        r = sc[cle]
        break
noter(evenement="debut")
if r is None:
    print("scénario muet", file=sys.stderr)
    sys.exit(1)
time.sleep(r.get("dort", 0))
noter(evenement="fin")
print("ligne de journal qui n'est pas du JSON")
if "json" in r:
    print(json.dumps(r["json"]) if not isinstance(r["json"], str) else r["json"])
sys.exit(r.get("code", 0))
''')


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


def scene(**scenario):
    for d in (PAGE, ETAT):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(DEMANDES)
    if os.path.exists(APPELS):
        os.remove(APPELS)
    scenario_(**scenario)


def scenario_(**scenario):
    with open(SCENARIO, "w", encoding="utf-8") as f:
        json.dump({k.replace("__", ":"): v for k, v in scenario.items()}, f)


def env(heure="12:00", **plus):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("TRIDENT_DEMANDES_", "TRIDENT_FUSION_"))}
    e.update({"TRIDENT_DEMANDES_PAGE": PAGE, "TRIDENT_FUSION_ETAT": ETAT, "TRIDENT_DEMANDES_OUTIL": json.dumps([sys.executable, "-I", FAUX]),
              "TRIDENT_DEMANDES_MAINTENANT": heure, "TRIDENT_DEMANDES_TRIDENT": "non", "TRIDENT_DEMANDES_PROPRIETAIRE": "non",
              "TRIDENT_DEMANDES_ARRET_S": "10"})
    e.update(plus)
    return e


def passer(heure="12:00", mode="--appliquer", **plus):
    r = subprocess.run([sys.executable, "-I", SCRIPT, "--traiter", mode], env=env(heure, **plus), capture_output=True, timeout=120)
    return r.returncode, r.stdout.decode() + r.stderr.decode()


def deposer(ident, brut=None, nom=None, **champs):
    d = dict({"id": ident, "demande_le": "2026-12-29T15:04:05Z", "origine": "page"}, **champs)
    chemin = os.path.join(DEMANDES, nom or ident + ".json")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(brut if brut is not None else json.dumps({k: v for k, v in d.items() if v is not None}))
    return chemin


def etat(ident):
    try:
        with open(os.path.join(ETATS, ident + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def appels(evenement="debut"):
    if not os.path.exists(APPELS):
        return []
    return [x for x in map(json.loads, open(APPELS, encoding="utf-8")) if x["evenement"] == evenement]


def args_appels():
    return [x["args"] for x in appels()]


def inventaire():
    return sorted((os.path.join(d, n), os.path.getsize(os.path.join(d, n)), os.stat(os.path.join(d, n)).st_mtime_ns)
                  for d, _, fs in os.walk(TMP) for n in fs)


def liste(d):
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


LOT = "film-essai-2020-fusion-20261229"
CMD_RETOUR = "python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --retour " + LOT
POSSIBLE = {"code": 0, "json": {"outil": "trident-fusion", "verdict": "possible", "raison": "", "radarr_id": 7, "download_id": "ABCD1234EF",
                                "nom": "Film Essai (2020)", "decalage_ms": -120.0, "fichier_final": "Film Essai (2020) [WEBDL-1080p].mkv"}}
FAIT = {"code": 0, "json": dict(POSSIBLE["json"], verdict="fait", lot=LOT, retour=CMD_RETOUR, recalage_ms=0.4, reste=[])}
DL = ["--download-id", "ABCD1234EF"]

# ------------------------------------------------------------------------------------------------ sans demande : rien n'est appliqué
source = open(SCRIPT, encoding="utf-8").read()
verifier("le script n'ouvre jamais le fichier des verdicts d'import-noms-debrid (ni son nom, ni son dossier dans le code)",
         "propositions" not in source and "media-import-noms" not in source)
scene(simuler=POSSIBLE, appliquer=FAIT)
os.makedirs(ETAT, exist_ok=True)
with open(ETAT + "/propositions.json", "w") as f:      # des verdicts « fusion possible » existent : sans demande déposée, ils ne comptent pas
    json.dump({"fusions": [{"app": "radarr", "download_id": "ABCD1234EF", "radarr_id": 7, "verdict": "fusion possible"}], "refus": []}, f)
code, _ = passer()
verifier("dossier de demandes vide (des verdicts de fusion existent ailleurs) : code 0, l'outil n'est PAS appelé, aucun état écrit",
         code == 0 and appels() == [] and liste(ETATS) == [])

# ------------------------------------------------------------------------------------------------ fait (film)
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("20261229-150405-a1b2c3", download_id="abcd1234ef", radarr_id=7)
avant = inventaire()
code, sortie = passer(mode="--simuler")
verifier("--simuler : dit que la demande serait acceptée, n'écrit RIEN, n'appelle pas l'outil",
         code == 0 and "serait acceptée (film:7:ABCD1234EF)" in sortie and inventaire() == avant and appels() == [])
code, _ = passer()
e = etat("20261229-150405-a1b2c3")
verifier("film : simulation relancée PUIS fusion, dans cet ordre, avec --json et le download_id de la demande (en majuscules), rien d'autre",
         code == 0 and args_appels() == [["--simuler"] + DL + ["--json"], ["--appliquer"] + DL + ["--json"]])
verifier("film : état « fait » avec le lot, la commande de retour, le nom, le recalage ; raison vide",
         e.get("etat") == "fait" and e.get("lot") == LOT and e.get("retour") == CMD_RETOUR and e.get("nom") == "Film Essai (2020)"
         and e.get("recalage_ms") == 0.4 and e.get("raison") == "" and e.get("lots") == [{"lot": LOT, "retour": CMD_RETOUR}]
         and e.get("radarr_id") == 7 and e.get("download_id") == "ABCD1234EF" and e.get("action") == "fusion" and e.get("reste") == [])
verifier("film : le dossier de la page est vidé, la file interne aussi, le ticket est rangé dans terminees/, état lisible par la page (644)",
         liste(DEMANDES) == [] and liste(A_TRAITER) == [] and len(liste(TERMINEES)) == 1
         and os.stat(ETATS + "/20261229-150405-a1b2c3.json").st_mode & 0o777 == 0o644)
jl = open(ETAT + "/demandes.log", encoding="utf-8").read()
verifier("journal : acceptation, FAIT, commande de retour", "acceptée : film:7:ABCD1234EF (page)" in jl and "FAIT" in jl and "--retour " + LOT in jl)
code, _ = passer()
verifier("passage suivant sans nouvelle demande : rien n'est refait", code == 0 and len(appels()) == 2)

# ------------------------------------------------------------------------------------------------ fait avec un reste (code 1 de l'outil)
scene(simuler=POSSIBLE, appliquer={"code": 1, "json": dict(FAIT["json"], reste=["Radarr n'a pas répondu : « Actualiser » le film"])})
deposer("demande-reste-1", download_id="ABCD1234EF", radarr_id=7)
passer()
e = etat("demande-reste-1")
verifier("fusion faite mais Radarr à actualiser à la main (code 1 + lot) : état « fait », le reste à faire est rendu à la page",
         e.get("etat") == "fait" and e.get("lot") == LOT and e.get("reste") == ["Radarr n'a pas répondu : « Actualiser » le film"])

# ------------------------------------------------------------------------------------------------ refus
scene(simuler={"code": 3, "json": {"verdict": "refus", "raison": "durées différentes : pas le même montage", "radarr_id": 7}}, appliquer=FAIT)
deposer("demande-refus-1", download_id="ABCD1234EF", radarr_id=7)
code, _ = passer()
e = etat("demande-refus-1")
verifier("simulation « refus » : état « refus » avec la raison de l'outil, --appliquer n'est JAMAIS lancé, code 0, ticket rangé",
         code == 0 and e.get("etat") == "refus" and "durées différentes" in e.get("raison", "") and [x["mode"] for x in appels()] == ["simuler"]
         and e.get("lot") is None and liste(A_TRAITER) == [] and len(liste(TERMINEES)) == 1)
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("demande-autre-film", download_id="ABCD1234EF", radarr_id=8)
passer()
e = etat("demande-autre-film")
verifier("la simulation parle d'un autre film que la demande (radarr_id 8 demandé, 7 dans la file) : refus, pas de fusion",
         e.get("etat") == "refus" and "n'est pas celui du film 8" in e.get("raison", "") and [x["mode"] for x in appels()] == ["simuler"])
scene(simuler=POSSIBLE, appliquer={"code": 3, "json": {"verdict": "refus", "raison": "piste perdue ; rien n'a été remplacé"}})
deposer("demande-refus-2", download_id="ABCD1234EF", radarr_id=7)
passer()
verifier("refus au contrôle après fusion (code 3 de --appliquer) : état « refus », raison rendue",
         etat("demande-refus-2").get("etat") == "refus" and "piste perdue" in etat("demande-refus-2").get("raison", ""))
scene(simuler={"code": 1, "json": {"verdict": "erreur", "raison": "Panne : ffprobe a échoué"}}, appliquer=FAIT)
deposer("demande-erreur-1", download_id="ABCD1234EF", radarr_id=7)
deposer("demande-erreur-2", download_id="FFFF0000AA", radarr_id=9)
scenario_(simuler={"code": 1, "json": {"verdict": "erreur", "raison": "Panne : ffprobe a échoué"}}, simuler__FFFF0000AA={"code": 1}, appliquer=FAIT)
code, _ = passer()
verifier("erreur technique de l'outil (code 1), avec ou sans verdict JSON : état « erreur » et raison, pas de fusion, la demande suivante est traitée",
         code == 0 and etat("demande-erreur-1").get("etat") == "erreur" and "ffprobe" in etat("demande-erreur-1")["raison"]
         and etat("demande-erreur-2").get("etat") == "erreur" and "code 1" in etat("demande-erreur-2")["raison"]
         and [x["mode"] for x in appels()] == ["simuler", "simuler"])

# ------------------------------------------------------------------------------------------------ report horaire (02:30 - 04:45)
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("demande-nuit-1", download_id="ABCD1234EF", radarr_id=7)
for h in ("02:30", "03:10", "04:44"):
    code, _ = passer(h)
    e = etat("demande-nuit-1")
    verifier("à %s : report, la demande reste « en_attente » (pas d'échec, code 0), l'outil n'est pas appelé, le dossier de la page est vidé" % h,
             code == 0 and e.get("etat") == "en_attente" and "02:30" in e.get("raison", "") and "04:45" in e["raison"] and appels() == []
             and liste(DEMANDES) == [] and len(liste(A_TRAITER)) == 1 and liste(TERMINEES) == [])
verifier("reports comptés dans l'état", etat("demande-nuit-1").get("reports") == 3)
code, _ = passer("04:45")
verifier("à 04:45, passage suivant : la demande reportée est traitée (simulation puis fusion), état « fait »",
         code == 0 and etat("demande-nuit-1").get("etat") == "fait" and [x["mode"] for x in appels()] == ["simuler", "appliquer"])
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("demande-nuit-2", download_id="ABCD1234EF", radarr_id=7)
passer("02:29")
verifier("à 02:29 : la fusion est encore lancée", etat("demande-nuit-2").get("etat") == "fait")
scene(retour={"code": 0, "json": {"verdict": "retour fait", "lot": LOT}})
deposer("demande-nuit-3", action="retour", lot=LOT)
passer("03:00")
verifier("un retour demandé à 03:00 est reporté lui aussi", etat("demande-nuit-3").get("etat") == "en_attente" and appels() == [])
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("demande-montage-1", download_id="ABCD1234EF", radarr_id=7)
passer(TRIDENT_DEMANDES_TRIDENT=TMP + "/pas-un-montage")
verifier("Trident non monté : report, l'outil n'est pas appelé",
         etat("demande-montage-1").get("etat") == "en_attente" and "pas monté" in etat("demande-montage-1").get("raison", "") and appels() == [])

# ------------------------------------------------------------------------------------------------ box en lecture, verrous (code 4 de l'outil)
scene(simuler=POSSIBLE, appliquer={"code": 4, "json": {"verdict": "report", "raison": "la box lit ce film en ce moment : à relancer après la lecture"}})
deposer("demande-box-1", download_id="ABCD1234EF", radarr_id=7)
code, _ = passer()
e = etat("demande-box-1")
verifier("la box lit le titre : pas de fusion, la demande reste « en_attente » avec la raison, code 0, rien dans terminees/",
         code == 0 and e.get("etat") == "en_attente" and "la box lit ce film" in e.get("raison", "") and e.get("lot") is None
         and len(liste(A_TRAITER)) == 1 and liste(TERMINEES) == [])
scenario_(simuler=POSSIBLE, appliquer=FAIT)
passer()
verifier("la lecture est finie, passage suivant : simulation relancée, fusion faite", etat("demande-box-1").get("etat") == "fait"
         and [x["mode"] for x in appels()] == ["simuler", "appliquer", "simuler", "appliquer"])
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("demande-vieille-1", download_id="ABCD1234EF", radarr_id=7)
passer("03:00")
t = liste(A_TRAITER)[0]
d = json.load(open(A_TRAITER + "/" + t))
os.remove(A_TRAITER + "/" + t)
d["accepte"] -= 25 * 3600
json.dump(d, open("%s/%d-%s.json" % (A_TRAITER, d["accepte"], d["id"]), "w"))
passer()
verifier("demande reportée depuis plus de 24 h : « refus » (périmée), aucune fusion lancée un jour plus tard",
         etat("demande-vieille-1").get("etat") == "refus" and "périmée" in etat("demande-vieille-1").get("raison", "") and appels() == [])

# ------------------------------------------------------------------------------------------------ retour
scene(retour={"code": 0, "json": {"verdict": "retour fait", "raison": "", "lot": LOT}})
deposer("demande-retour-1", action="retour", lot=LOT)
code, _ = passer()
e = etat("demande-retour-1")
verifier("retour : l'outil est lancé avec --retour <lot> --json et rien d'autre ; état « fait », action « retour », lot rendu",
         code == 0 and args_appels() == [["--retour", LOT, "--json"]] and e.get("etat") == "fait" and e.get("action") == "retour" and e.get("lot") == LOT)
scene(retour={"code": 3, "json": {"verdict": "refus", "raison": "retour déjà fait le 2026-12-29T16:00:00Z", "lot": LOT}})
deposer("demande-retour-2", action="retour", lot=LOT)
passer()
verifier("retour déjà fait : état « refus » avec la raison de l'outil",
         etat("demande-retour-2").get("etat") == "refus" and "déjà fait" in etat("demande-retour-2").get("raison", ""))
scene(retour={"code": 4, "json": {"verdict": "report", "raison": "la box lit ce film en ce moment : à relancer après la lecture"}})
deposer("demande-retour-3", action="retour", lot=LOT)
passer()
verifier("retour pendant une lecture sur la box : reporté", etat("demande-retour-3").get("etat") == "en_attente" and len(liste(A_TRAITER)) == 1)

# ------------------------------------------------------------------------------------------------ demandes mal formées
scene(simuler=POSSIBLE, appliquer=FAIT, retour={"code": 0})
deposer("malformee-json-1", brut="{pas du json")
deposer("malformee-sans-dl", radarr_id=7)
deposer("malformee-injection", download_id="ABCD1234EF; rm -rf /", radarr_id=7)
deposer("malformee-option-1", download_id="--retour", radarr_id=7)
deposer("malformee-deux-cibles", download_id="ABCD1234EF", radarr_id=7, sonarr_episode_id=101)
deposer("malformee-sans-cible", download_id="ABCD1234EF")
deposer("malformee-id-texte", download_id="ABCD1234EF", radarr_id="7")
deposer("malformee-action", download_id="ABCD1234EF", radarr_id=7, action="supprimer")
deposer("malformee-champ-1", download_id="ABCD1234EF", radarr_id=7, commande="rm -rf /")
deposer("malformee-origine", download_id="ABCD1234EF", radarr_id=7, origine="minuterie")
deposer("malformee-date-1", download_id="ABCD1234EF", radarr_id=7, demande_le="hier")
deposer("malformee-lot-1", action="retour", lot="../../etc")
deposer("malformee-lot-2", action="retour", lot="-rf")
deposer("malformee-retour-dl", action="retour", lot=LOT, download_id="ABCD1234EF")
deposer("malformee-liste-1", brut="[1, 2]")
deposer("malformee-episodes", download_id="ABCD1234EF", sonarr_episode_ids=[101, 101])
deposer("autre-identifiant", nom="malformee-nom-1.json", download_id="ABCD1234EF", radarr_id=7)
deposer("malformee-grosse", brut=json.dumps({"id": "malformee-grosse", "x": "y" * 5000}))
deposer("x", nom="pas-un-json.txt", download_id="ABCD1234EF", radarr_id=7)
deposer("x", nom="nom avec espace.json", download_id="ABCD1234EF", radarr_id=7)
os.symlink("/etc/hostname", DEMANDES + "/malformee-lien-1.json")
deposer("x", nom=".ecriture-en-cours.json.tmp", brut="{")
code, _ = passer()
attendus = ["malformee-json-1", "malformee-sans-dl", "malformee-injection", "malformee-option-1", "malformee-deux-cibles", "malformee-sans-cible",
            "malformee-id-texte", "malformee-action", "malformee-champ-1", "malformee-origine", "malformee-date-1", "malformee-lot-1", "malformee-lot-2",
            "malformee-retour-dl", "malformee-liste-1", "malformee-episodes", "malformee-nom-1", "malformee-grosse", "malformee-lien-1"]
verifier("19 demandes mal formées (JSON cassé, champ manquant, injection, option en guise d'identifiant, lot « ../ », champ inconnu, lien, trop "
         "grosse…) : code 0, l'outil n'est JAMAIS appelé", code == 0 and appels() == [])
verifier("mal formées : chacune a son état « refus » (« demande mal formée : … ») quand son nom de fichier est un identifiant",
         all(etat(i).get("etat") == "refus" and etat(i).get("raison", "").startswith("demande mal formée") for i in attendus)
         and "download_id" in etat("malformee-injection")["raison"] and "JSON illisible" in etat("malformee-json-1")["raison"]
         and "champ(s) inconnu(s) : commande" in etat("malformee-champ-1")["raison"])
verifier("mal formées : toutes écartées dans rejets/ (21 fichiers), rien dans la file interne ; seul le fichier caché en cours d'écriture reste",
         liste(DEMANDES) == [".ecriture-en-cours.json.tmp"] and liste(A_TRAITER) == [] and len(liste(REJETS)) == 21)
verifier("mal formées : le lien symbolique est déplacé tel quel, jamais suivi (son contenu n'est dans aucun état)",
         any(os.path.islink(os.path.join(REJETS, n)) for n in liste(REJETS)) and "pas un fichier ordinaire" in etat("malformee-lien-1")["raison"])
os.utime(DEMANDES + "/.ecriture-en-cours.json.tmp", (time.time() - 3600, time.time() - 3600))
passer()
verifier("fichier caché oublié depuis plus de 10 min : écarté aussi (le dossier surveillé finit toujours vide)", liste(DEMANDES) == [])
deposer("20261229-150405-a1b2c3", download_id="ABCD1234EF", radarr_id=7)
passer()
n = len(appels())
deposer("20261229-150405-a1b2c3", download_id="ABCD1234EF", radarr_id=7)
passer()
verifier("identifiant déjà utilisé (même fichier redéposé) : écarté, l'état existant (« fait ») n'est pas écrasé, pas de seconde fusion",
         etat("20261229-150405-a1b2c3").get("etat") == "fait" and len(appels()) == n and liste(DEMANDES) == [])

# ------------------------------------------------------------------------------------------------ deux demandes en même temps
scene(simuler=dict(POSSIBLE, dort=0.3), appliquer=dict(FAIT, dort=0.5),
      simuler__FFFF0000AA=dict(POSSIBLE, dort=0.3, json=dict(POSSIBLE["json"], radarr_id=9, download_id="FFFF0000AA")),
      appliquer__FFFF0000AA=dict(FAIT, dort=0.5, json=dict(FAIT["json"], radarr_id=9, lot="autre-film-fusion-20261229")))
deposer("deux-a-1", download_id="ABCD1234EF", radarr_id=7)
deposer("deux-b-1", download_id="FFFF0000AA", radarr_id=9)
deposer("deux-a-2", download_id="ABCD1234EF", radarr_id=7)          # second appui sur le même titre
p1 = subprocess.Popen([sys.executable, "-I", SCRIPT, "--traiter", "--appliquer"], env=env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.15)
deposer("deux-c-1", download_id="FFFF0000AA", radarr_id=9)          # arrive pendant la première fusion : doublon de deux-b-1 en attente
p2 = subprocess.Popen([sys.executable, "-I", SCRIPT, "--traiter", "--appliquer"], env=env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
codes = [p1.wait(60), p2.wait(60)]
bornes = sorted((x["t"], x["evenement"], x["pid"]) for x in appels("debut") + appels("fin"))
verifier("deux demandes et deux passages en même temps : les deux titres sont faits, chacun avec son lot, codes 0",
         codes == [0, 0] and etat("deux-a-1").get("lot") == LOT and etat("deux-b-1").get("lot") == "autre-film-fusion-20261229")
verifier("deux en même temps : UN appel de l'outil à la fois (chaque appel finit avant que le suivant commence), 4 appels en tout",
         len(bornes) == 8 and all(bornes[i][1] == "debut" and bornes[i + 1][1] == "fin" and bornes[i][2] == bornes[i + 1][2] for i in range(0, 8, 2)))
verifier("deux en même temps : ordre d'arrivée respecté (simulation puis fusion du premier, puis du second)",
         [(x["mode"], x["args"][2]) for x in appels()] == [("simuler", "ABCD1234EF"), ("appliquer", "ABCD1234EF"), ("simuler", "FFFF0000AA"), ("appliquer", "FFFF0000AA")])
verifier("second appui sur le même titre pendant que le premier attend ou travaille : « refus », « déjà demandée », renvoi à la première demande",
         etat("deux-a-2").get("etat") == "refus" and etat("deux-a-2").get("doublon_de") == "deux-a-1" and "déjà demandée" in etat("deux-a-2")["raison"]
         and etat("deux-c-1").get("etat") == "refus" and etat("deux-c-1").get("doublon_de") == "deux-b-1")

# ------------------------------------------------------------------------------------------------ séries
POSSIBLE_S = {"code": 0, "json": {"outil": "trident-fusion", "app": "sonarr", "verdict": "possible", "raison": "", "sonarr_id": 9, "download_id": "FEED5678AB",
                                  "nom": "Série Essai saison 1 (2 épisode(s))", "possibles": 1, "refuses": 1,
                                  "episodes": [{"episode_id": 101, "nom": "Série Essai S01E01", "verdict": "possible", "raison": ""},
                                               {"episode_id": 102, "nom": "Série Essai S01E02", "verdict": "refus", "raison": "corrélation faible"}]}}
LOT_S = "serie-essai-serie-fusion-20261229"
FAIT_S = {"code": 0, "json": dict(POSSIBLE_S["json"], verdict="fait", lot=LOT_S, retour="python3 -I /srv/media-stack/scripts/qualite/trident-fusion.py --retour " + LOT_S,
                                  reste=[], retire_de_la_file=False,
                                  episodes=[dict(POSSIBLE_S["json"]["episodes"][0], verdict="fait", lot=LOT_S), POSSIBLE_S["json"]["episodes"][1]])}
scene(simuler=POSSIBLE_S, appliquer=FAIT_S)
deposer("serie-entiere-1", download_id="FEED5678AB", sonarr_id=9)
passer()
e = etat("serie-entiere-1")
verifier("série, tout le téléchargement (sonarr_id) : un seul appel --appliquer --download-id, un lot, le verdict de chaque épisode rendu à la page",
         args_appels() == [["--simuler", "--download-id", "FEED5678AB", "--json"], ["--appliquer", "--download-id", "FEED5678AB", "--json"]]
         and e.get("etat") == "fait" and e.get("lot") == LOT_S and e.get("retire_de_la_file") is False
         and [(x["episode_id"], x["verdict"]) for x in e.get("episodes", [])] == [(101, "fait"), (102, "refus")] and e["episodes"][1]["raison"] == "corrélation faible")
scene(simuler=dict(POSSIBLE_S, code=1, json=dict(POSSIBLE_S["json"], episodes=[POSSIBLE_S["json"]["episodes"][0],
                                                                              {"episode_id": 102, "nom": "Série Essai S01E02", "verdict": "erreur", "raison": "Panne : ffprobe"}])),
      appliquer=dict(FAIT_S, code=1))
deposer("serie-entiere-2", download_id="FEED5678AB", sonarr_id=9)
passer()
verifier("série dont un épisode est en erreur technique à la simulation (code 1, verdict d'ensemble « possible ») : les autres sont fusionnés, état « fait »",
         etat("serie-entiere-2").get("etat") == "fait" and etat("serie-entiere-2").get("lot") == LOT_S and [x["mode"] for x in appels()] == ["simuler", "appliquer"])
scene(simuler=dict(POSSIBLE, code=1), appliquer=FAIT)
deposer("film-code-1", download_id="ABCD1234EF", radarr_id=7)
passer()
verifier("film : simulation en code 1 même avec un verdict « possible » : état « erreur », pas de fusion",
         etat("film-code-1").get("etat") == "erreur" and [x["mode"] for x in appels()] == ["simuler"])
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("serie-pas-serie", download_id="ABCD1234EF", sonarr_id=9)
passer()
verifier("demande de série dont le téléchargement est un film dans la file : refus, pas de fusion",
         etat("serie-pas-serie").get("etat") == "refus" and [x["mode"] for x in appels()] == ["simuler"])


def ep(n, verdict, raison="", **plus):
    return dict({"episode_id": n, "nom": "Série Essai S01E%02d" % (n - 100), "verdict": verdict, "raison": raison}, **plus)


def serie(verdict, eps, code=0, **plus):
    return {"code": code, "json": dict({"app": "sonarr", "verdict": verdict, "raison": plus.pop("raison", ""), "sonarr_id": 9, "download_id": "FEED5678AB",
                                        "nom": "Série Essai", "episodes": eps}, **plus)}


scene(**{"simuler__FEED5678AB__101": serie("possible", [ep(101, "possible")]),
         "appliquer__FEED5678AB__101": serie("fait", [ep(101, "fait", lot="lot-ep-101")], lot="lot-ep-101", retour="cmd --retour lot-ep-101", reste=[]),
         "simuler__FEED5678AB__102": serie("refus", [ep(102, "refus", "corrélation faible")], code=3, raison="aucun épisode fusionnable : S01E02 : corrélation faible"),
         "simuler__FEED5678AB__103": serie("possible", [ep(103, "possible")]),
         "appliquer__FEED5678AB__103": serie("report", [], code=4, raison="la box lit cette série en ce moment : à relancer après la lecture")})
deposer("serie-episodes-1", download_id="FEED5678AB", sonarr_episode_ids=[101, 102, 103])
deposer("serie-un-episode", download_id="FEED5678AB", sonarr_episode_id=102)
passer()
e = etat("serie-episodes-1")
verifier("épisodes nommés : chacun sa simulation (--sonarr-episode-id) ; 101 fait, 102 refusé sans arrêter la suite, 103 reporté (box) : demande « en_attente »",
         e.get("etat") == "en_attente" and [(x["episode_id"], x["verdict"]) for x in e.get("episodes", [])] == [(101, "fait"), (102, "refus"), (103, "en_attente")]
         and e.get("lot") == "lot-ep-101" and "la box lit cette série" in e.get("raison", "")
         and [x["args"][:1] + x["args"][3:5] for x in appels()][:5] == [["--simuler", "--sonarr-episode-id", "101"], ["--appliquer", "--sonarr-episode-id", "101"],
                                                                       ["--simuler", "--sonarr-episode-id", "102"], ["--simuler", "--sonarr-episode-id", "103"],
                                                                       ["--appliquer", "--sonarr-episode-id", "103"]])
verifier("un seul épisode demandé (sonarr_episode_id) et refusé par la simulation : état « refus », raison de l'épisode",
         etat("serie-un-episode").get("etat") == "refus" and "corrélation faible" in etat("serie-un-episode").get("raison", ""))
n = len(appels())
scenario_(**{"simuler__FEED5678AB__103": serie("possible", [ep(103, "possible")]),
             "appliquer__FEED5678AB__103": serie("fait", [ep(103, "fait", lot="lot-ep-103")], lot="lot-ep-103", retour="cmd --retour lot-ep-103", reste=[])})
passer()
e = etat("serie-episodes-1")
verifier("passage suivant : seul l'épisode reporté est repris (101 et 102 ne sont pas rejoués) ; état « fait », deux lots, le refus de 102 est dit",
         e.get("etat") == "fait" and [x["lot"] for x in e.get("lots", [])] == ["lot-ep-101", "lot-ep-103"] and "S01E02 : corrélation faible" in e.get("raison", "")
         and [x["args"][4] for x in appels()[n:]] == ["103", "103"] and [(x["episode_id"], x["verdict"]) for x in e["episodes"]] == [(101, "fait"), (102, "refus"), (103, "fait")])
scene(**{"simuler__FEED5678AB__101": serie("possible", [ep(105, "possible")])})
deposer("serie-autre-episode", download_id="FEED5678AB", sonarr_episode_id=101)
passer()
verifier("la simulation répond pour un autre épisode que celui demandé : refus, pas de fusion",
         etat("serie-autre-episode").get("etat") == "refus" and [x["mode"] for x in appels()] == ["simuler"])

# ------------------------------------------------------------------------------------------------ arrêt en pleine fusion, coupure
scene(simuler=POSSIBLE, appliquer=dict(FAIT, dort=30))
deposer("demande-arret-1", download_id="ABCD1234EF", radarr_id=7)
p = subprocess.Popen([sys.executable, "-I", SCRIPT, "--traiter", "--appliquer"], env=env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
fin = time.time() + 20
while time.time() < fin and [x["mode"] for x in appels()] != ["simuler", "appliquer"]:
    time.sleep(0.05)
verifier("pendant la fusion : état « en_cours », étape « fusion »", etat("demande-arret-1").get("etat") == "en_cours" and etat("demande-arret-1").get("etape") == "fusion")
p.send_signal(signal.SIGTERM)
code = p.wait(30)
e = etat("demande-arret-1")
verifier("SIGTERM en pleine fusion : l'outil reçoit SIGTERM (il défait lui-même), code 143, la demande repasse « en_attente » et reste en file",
         code == 143 and [x["mode"] for x in appels("arrete")] == ["appliquer"] and e.get("etat") == "en_attente" and "interrompue" in e.get("raison", "")
         and len(liste(A_TRAITER)) == 1)
scenario_(simuler=POSSIBLE, appliquer=FAIT)
passer()
verifier("passage suivant après l'arrêt : la demande est reprise et faite", etat("demande-arret-1").get("etat") == "fait")
scene(simuler=POSSIBLE, appliquer=FAIT)
deposer("demande-coupure-1", download_id="ABCD1234EF", radarr_id=7)
passer("03:00")
t = A_TRAITER + "/" + liste(A_TRAITER)[0]
d = json.load(open(t))
d.update(en_cours=True, interruptions=2)                      # deux coupures déjà, et un passage tué net pendant le traitement
json.dump(d, open(t, "w"))
code, _ = passer()
verifier("passage coupé net trois fois pour la même demande : abandonnée, état « erreur », l'outil n'est plus relancé",
         code == 0 and etat("demande-coupure-1").get("etat") == "erreur" and "interrompu 3 fois" in etat("demande-coupure-1").get("raison", "") and appels() == [])
scene(simuler=POSSIBLE, appliquer={"code": 0, "json": "pas du json"})
deposer("demande-muette-1", download_id="ABCD1234EF", radarr_id=7)
passer()
verifier("l'outil finit sans verdict lisible après --appliquer : état « erreur » (jamais « fait » sans lot ni verdict)",
         etat("demande-muette-1").get("etat") == "erreur")
r = subprocess.run([sys.executable, "-I", SCRIPT], env=env(), capture_output=True)
r2 = subprocess.run([sys.executable, "-I", SCRIPT, "--traiter", "--appliquer", "--download-id", "ABCD1234EF"], env=env(), capture_output=True)
verifier("usage : sans --traiter, ou avec une option inconnue -> code 2, rien de fait", r.returncode == 2 and r2.returncode == 2)

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d essai(s), %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
