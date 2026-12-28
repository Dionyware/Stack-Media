#!/usr/bin/env python3
"""assistant-mesures-test.py (ia-autour-20261225, amélioration 2) : mesures de l'assistant, hors ligne.

Faux dossier Docker (journal json du conteneur media-demandes, rotation comprise), faux compteurs du relais, dossiers temporaires :
  - le collecteur compte règles / local / modèle, replis, « rien trouvé », temps médian et 95e centile ;
  - un second passage ne recompte pas les mêmes lignes (curseur) ;
  - aucune autre ligne du journal (texte possible) n'est recopiée ;
  - le relais : journal borné (3 fichiers au plus), compteur du jour (ok, refus, délai, démarrage à froid), dates en nombre ;
  - reprise-20261227 : horloge injectée au relais, une seule clé de jour, bascule à 00:30, 05:34, 23:59 et en fin de mois, jour du relais en avance écarté.
Aucun réseau, aucun service, aucun modèle."""
import importlib.util, json, os, shutil, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = (OK + 1, KO) if cond else (OK, KO + 1)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else " : %s" % detail))


T = tempfile.mkdtemp(prefix="assistant-mesures-")
try:
    os.environ.update(INTEL_RACINE=T, INTEL_SORTIE=T + "/sortie", INTEL_ETAT=T + "/etat", INTEL_SANS_CHOWN="1",
                      ASSISTANT_DOCKER_CONTENEURS=T + "/docker", ASSISTANT_MESURES_RELAIS=T + "/relais/compteurs.json", ASSISTANT_MESURES=T + "/relais")
    os.makedirs(T + "/docker/abc")
    os.makedirs(T + "/docker/autre")
    os.makedirs(T + "/relais")
    json.dump({"Name": "/media-demandes"}, open(T + "/docker/abc/config.v2.json", "w"))
    json.dump({"Name": "/media-radarr"}, open(T + "/docker/autre/config.v2.json", "w"))
    J = lambda s: json.dumps({"log": s + "\n", "stream": "stdout", "time": "2026-12-25T10:00:00Z"}) + "\n"
    open(T + "/docker/abc/abc-json.log.1", "w").write(
        J("2026-12-25 09:00:00 assistant : intention=recherche source=regles redaction=- n=5 0.2 s")
        + J("2026-12-25 09:01:00 assistant : traduction : repli (le modèle est pris)")
        + J("2026-12-25 09:01:01 assistant : intention=recherche source=regles redaction=- n=0 0.3 s repli"))
    open(T + "/docker/abc/abc-json.log", "w").write(
        J("2026-12-25 10:00:00 assistant : intention=similaire source=modèle redaction=modèle n=4 6.6 s")
        + J("2026-12-25 10:05:00 assistant : intention=recherche source=local n=3 0.1 s")
        + J("2026-12-25 10:06:00 dispo : un film avec Tom Cruise")
        + J("2026-12-25 10:07:00 assistant : intention=ce_soir source=modèle redaction=- n=2 4.0 s")
        + J("2026-12-25 10:08:00 assistant : intention=recherche source=criteres redaction=code n=5 0.1 s"))
    open(T + "/docker/autre/autre-json.log", "w").write(J("2026-12-25 10:00:00 assistant : intention=x source=regles redaction=- n=1 9.0 s"))
    spec = importlib.util.spec_from_file_location("rel", os.path.join(SCRIPTS, "media-assistant-relais.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    # reprise-20261227 : horloge figée passée à compter() (avant : horloge réelle, puis clé réécrite à la main ; rouge si les appels
    # chevauchaient minuit). Le relais et le collecteur jouent le même 25/12/2026 18:00.
    MAINTENANT = time.mktime((2026, 12, 25, 18, 0, 0, 0, 0, -1))
    MINUIT25 = str(int(time.mktime((2026, 12, 25, 0, 0, 0, 0, 0, -1))))
    R.compter("ok", 2.5, 0.1, maintenant=MAINTENANT)
    R.compter("ok", 5.7, 4.0, maintenant=MAINTENANT)
    R.compter("refus", raison="GPU occupé", maintenant=MAINTENANT)
    R.compter("delai", maintenant=MAINTENANT)
    R.compter("chauffe", maintenant=MAINTENANT)
    c = json.load(open(T + "/relais/compteurs.json"))
    verifier("relais : une seule clé de jour, celle du 25/12 (horloge injectée)", list(c["jours"]) == [MINUIT25], list(c["jours"]))
    j = c["jours"].get(MINUIT25) or {}
    verifier("relais : compteur du jour (2 ok, 1 refus, 1 délai, 1 à froid, 1 préchauffage)",
             (j.get("appels"), j.get("ok"), j.get("refus"), j.get("delais"), j.get("froids"), j.get("chauffes")) == (4, 2, {"GPU occupé": 1}, 1, 1, 1), j)
    verifier("relais : clé du jour = epoch de minuit (nombre)", all(k.isdigit() for k in c["jours"]) and isinstance(c["maj"], int))
    verifier("relais : « maj » = horloge injectée", c["maj"] == int(MAINTENANT), c["maj"])
    R.JOURNAL_MAX = 300
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        for i in range(60):
            R.log("ok : %d" % i)
    fs = sorted(f for f in os.listdir(T + "/relais") if f.startswith("relais.log"))
    verifier("relais : journal borné (3 fichiers au plus, rotation)", fs == ["relais.log", "relais.log.1", "relais.log.2"], fs)
    spec = importlib.util.spec_from_file_location("am", os.path.join(SCRIPTS, "intelligence", "assistant_mesures.py"))
    M = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.join(SCRIPTS, "intelligence"))
    spec.loader.exec_module(M)
    os.environ["INTEL_MAINTENANT"] = str(MAINTENANT)
    verifier("collecteur : passage réel", M.main(["--appliquer"]) == 0)
    s = json.load(open(T + "/sortie/assistant/mesures.json"))
    jour25 = lambda x: next(j for j in x["jours"] if j["date"] == "2026-12-25")
    d = jour25(s)
    verifier("6 demandes de la page (le journal d'un autre conteneur est ignoré)", d["demandes"] == 6, d)
    verifier("par source : règles 2, critères 1, local 1, modèle 2", d["par_source"] == {"regles": 2, "criteres": 1, "local": 1, "modele": 2}, d["par_source"])
    verifier("parts en % : 33 / 17 / 17 / 33", d["part_pct"] == {"regles": 33, "criteres": 17, "local": 17, "modele": 33}, d["part_pct"])
    verifier("1 repli, 1 « rien trouvé »", d["replis"] == 1 and d["rien_trouve"] == 1, d)
    verifier("temps médian et 95e centile des demandes", d["duree_demande_s"]["mediane"] == 0.25 and 5.0 < d["duree_demande_s"]["p95"] <= 6.6, d["duree_demande_s"])
    verifier("modèle : chiffres du relais repris (appels, médiane, à froid, refus, délais)",
             (d["modele"]["appels"], d["modele"]["froids"], d["modele"]["refus_total"], d["modele"]["delais_depasses"]) == (4, 1, 1, 1)
             and d["modele"]["mediane_s"] == 4.1, d["modele"])
    brut = open(T + "/etat/assistant-demandes.jsonl").read()
    verifier("aucun texte recopié (ni « Tom Cruise », ni « repli (le modèle »)", "Tom" not in brut and "le modèle est pris" not in brut and "Tom" not in json.dumps(s))
    verifier("dates en nombre dans la sortie", isinstance(d["jour"], int) and isinstance(s["genere"], int))
    M.main(["--appliquer"])
    s2 = json.load(open(T + "/sortie/assistant/mesures.json"))
    verifier("second passage : rien n'est compté deux fois (curseur)", jour25(s2)["demandes"] == 6, jour25(s2)["demandes"])
    open(T + "/docker/abc/abc-json.log", "a").write(J("2026-12-25 11:00:00 assistant : intention=recherche source=regles redaction=- n=2 0.2 s"))
    M.main(["--appliquer"])
    verifier("ligne nouvelle : comptée une fois", jour25(json.load(open(T + "/sortie/assistant/mesures.json")))["demandes"] == 7)
    verifier("simulation : n'écrit rien", M.main(["--simuler"]) == 0)

    # reprise-20261227 : bascule de jour, relais et collecteur à la même horloge figée (00:30, 05:34 = heure des essais de nuit, 23:59,
    # passage du 31/12 au 01/01) ; un jour du relais en avance sur « maintenant » ne passe plus en tête
    E = lambda a, mo, jo, h, mi, se=0: time.mktime((a, mo, jo, h, mi, se, 0, 0, -1))
    M0 = lambda t: str(int(time.mktime(time.localtime(t)[:3] + (0, 0, 0, 0, 0, -1))))
    dem25 = [{"quand": int(E(2026, 12, 25, 10, 0)), "intention": "recherche", "source": "regles", "redaction": "-", "n": 3, "duree_s": 0.2, "repli": False}]
    for nom, t, attendu in (("00:30", E(2026, 12, 26, 0, 30), "2026-12-26"), ("05:34", E(2026, 12, 26, 5, 34), "2026-12-26"),
                            ("23:59", E(2026, 12, 26, 23, 59, 59), "2026-12-26"), ("01/01 00:30", E(2027, 1, 1, 0, 30), "2027-01-01")):
        R.MESURES = tempfile.mkdtemp(dir=T)
        R.compter("ok", 1.0, 0.1, maintenant=t)
        c = json.load(open(R.MESURES + "/compteurs.json"))
        verifier("bascule %s : relais, une seule clé = minuit du %s" % (nom, attendu),
                 list(c["jours"]) == [M0(t)] and time.strftime("%Y-%m-%d", time.localtime(int(M0(t)))) == attendu, list(c["jours"]))
        s = M.calculer(dem25, c, t)
        verifier("bascule %s : collecteur, jour en tête = %s (appel du relais), 25/12 garde ses demandes" % (nom, attendu),
                 s["jours"][0]["date"] == attendu and s["jours"][0]["modele"]["appels"] == 1 and s["jours"][0]["demandes"] == 0
                 and any(j["date"] == "2026-12-25" and j["demandes"] == 1 for j in s["jours"]), [(j["date"], j["demandes"]) for j in s["jours"]])
    R.MESURES = tempfile.mkdtemp(dir=T)
    R.compter("ok", 1.0, 0.1, maintenant=E(2026, 12, 31, 23, 59, 30))
    R.compter("ok", 2.0, 0.1, maintenant=E(2027, 1, 1, 0, 0, 30))
    c = json.load(open(R.MESURES + "/compteurs.json"))
    verifier("fin de mois : deux clés (31/12 et 01/01), un appel chacune",
             sorted(c["jours"]) == sorted([M0(E(2026, 12, 31, 12, 0)), M0(E(2027, 1, 1, 12, 0))]) and all(v["appels"] == 1 for v in c["jours"].values()),
             {k: v["appels"] for k, v in c["jours"].items()})
    s = M.calculer([], c, E(2027, 1, 1, 0, 30))
    verifier("fin de mois : collecteur, 01/01 puis 31/12", [j["date"] for j in s["jours"]] == ["2027-01-01", "2026-12-31"], [j["date"] for j in s["jours"]])
    s = M.calculer([], c, E(2026, 12, 31, 23, 59, 59))
    verifier("relais en avance : le 01/01 n'apparaît pas quand « maintenant » est le 31/12 23:59", [j["date"] for j in s["jours"]] == ["2026-12-31"],
             [j["date"] for j in s["jours"]])
    s = M.calculer(dem25, {"jours": {M0(E(2026, 12, 26, 5, 34)): {"appels": 4}}}, MAINTENANT)
    verifier("cas de la nuit du 26/12 : relais daté du 26/12, essai figé au 25/12 → 25/12 en tête, 26/12 écarté",
             [j["date"] for j in s["jours"]] == ["2026-12-25"] and s["jours"][0]["demandes"] == 1, [j["date"] for j in s["jours"]])
finally:
    shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
