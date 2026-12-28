#!/usr/bin/env python3
"""controle-sautees-test.py (vague3-20261226, lot 2) : essais de nuit muets et tâches toujours sautées. Hors ligne, aucun envoi.
  1. controle-nuit : unités toujours sautées par leur condition (fausse sortie de systemctl, état dans un dossier temporaire) ;
  2. controle-nuit : messages d'essai arrivés sur un vrai sujet ntfy (fausse base ntfy en lecture seule) ;
  3. verrous : verrou d'un banc sous /run/media-tests-nuit -> sujet des essais ; vrai verrou -> sujet de la politique (media-nuit la nuit) ;
  4. tout-lancer : chaque série reçoit NTFY_ESSAI=1 ; la notification du lanceur lui-même n'est pas rendue muette."""
import datetime, importlib.util, json, os, shutil, sqlite3, sys, tempfile, time

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="controle-sautees-test-")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cn = charger("controle_nuit_sautees", os.path.join(SCRIPTS, "controle-nuit.py"))
import lib_commun as lc
# essais-racine-20261227 : arbre de travail essayé sans montage : la garde des essais de lib_commun (racine et scripts réels figés sur
# /srv/media-stack) le prendrait pour une copie et rangerait tout en « essai » ; elle voit ici cet arbre comme la pile (aucun effet la nuit)
if os.path.realpath(SCRIPTS) != "/srv/media-stack/scripts":
    lc.RACINE, lc.SCRIPTS_REELS = "/srv/media-stack", os.path.realpath(SCRIPTS) + "/"

# ---------------------------------------------------------------- 1. unités toujours sautées
SORTIE = """Id=media-vus.service
ConditionResult=no
ConditionTimestamp=Sat 2026-12-26 13:44:54 CET
ExecCondition={ path=/srv/media-stack/scripts/vus-condition.sh ; argv[]=/srv/media-stack/scripts/vus-condition.sh ; ignore_errors=no }

Id=media-ssd-usure.service
ConditionResult=no
ConditionTimestamp=
ExecCondition=

Id=media-x.service
ConditionResult=no
ConditionTimestamp=Sat 2026-12-26 06:00:00 CET
ExecCondition={ path=/bin/false ; argv[]=/bin/false ; ignore_errors=no }

Id=media-ecran-noir.service
ConditionResult=no
ConditionTimestamp=Sat 2026-12-26 06:00:01 CET
ExecCondition={ path=/srv/media-stack/scripts/box-absence-condition.sh ; argv[]=/srv/media-stack/scripts/box-absence-condition.sh ecran-noir ; ignore_errors=no }

Id=media-kodi-biblio.service
ConditionResult=yes
ConditionTimestamp=Sat 2026-12-26 13:44:26 CET
ExecCondition="""
U = cn.lire_unites(SORTIE)
verifier("sortie de systemctl show lue : 5 unités", [u["Id"] for u in U] == ["media-vus.service", "media-ssd-usure.service", "media-x.service",
                                                                           "media-ecran-noir.service", "media-kodi-biblio.service"], U)


def u(nom, quand, res="no", cond=""):
    return {"Id": nom, "ConditionResult": res, "ConditionTimestamp": quand, "ExecCondition": cond}


T0 = 1798250000
sig, etat = cn.taches_sautees(U, {}, T0)
verifier("1er passage : rien signalé, unités sautées retenues", sig == [] and sorted(etat) == ["media-ecran-noir.service", "media-vus.service", "media-x.service"], (sig, etat))
verifier("jamais lancée depuis le démarrage (sans horodatage) : ignorée", "media-ssd-usure.service" not in etat)
verifier("condition vraie : ignorée", "media-kodi-biblio.service" not in etat)
e = {}
for i in range(3):
    sig, e = cn.taches_sautees([u("media-x.service", "passage %d" % i)], e, T0 + i * 86400)
verifier("sautée à 3 passages en 48 h : signalée", [s[0] for s in sig] == ["media-x.service"] and sig[0][1] == 3, sig)
_, e2 = cn.taches_sautees([u("media-x.service", "passage 9")], {}, T0)
for i in range(3):
    sig2, e2 = cn.taches_sautees([u("media-x.service", "passage 9")], e2, T0 + i * 86400)
verifier("même passage revu 3 fois (minuterie hebdomadaire) : pas signalée", sig2 == [] and e2["media-x.service"]["vus"] == ["passage 9"], e2)
e3 = {}
for i in range(4):
    sig3, e3 = cn.taches_sautees([u("media-x.service", "p%d" % i)], e3, T0 + i * 3600)
verifier("4 passages sautés en 3 h : pas encore (48 h exigées)", sig3 == [], sig3)
sig, e4 = cn.taches_sautees([u("media-x.service", "p9", "yes")], e, T0 + 5 * 86400)
verifier("condition redevenue vraie : sort de l'état (le compte repart de zéro)", sig == [] and e4 == {}, e4)
e5 = {}
for i in range(3):
    sig5, e5 = cn.taches_sautees([u("media-vus.service", "v%d" % i)], e5, T0 + i * 86400)
verifier("media-vus (liste blanche) : jamais signalée", sig5 == [] and "media-vus.service" in e5, sig5)
B = "{ path=/srv/media-stack/scripts/box-absence-condition.sh ; argv[]=… }"
e6 = e7 = {}
for i in range(3):
    sig6, e6 = cn.taches_sautees([u("media-ecran-noir.service", "b%d" % i, cond=B)], e6, T0 + i * 86400, box_absente=True)
    sig7, e7 = cn.taches_sautees([u("media-ecran-noir.service", "b%d" % i, cond=B)], e7, T0 + i * 86400, box_absente=False)
verifier("box en pause d'absence : ses unités sautées ne sont pas signalées", sig6 == [], sig6)
verifier("box revenue mais unité toujours sautée : signalée", [s[0] for s in sig7] == ["media-ecran-noir.service"], sig7)

# note du contrôle, état écrit seulement avec --appliquer
cn.ETAT, cn.SAUTEES_ETAT = TMP, TMP + "/sautees.json"
lc.box_absente = lambda: False
for i in range(3):
    cn.R.clear()
    cn.automatismes_sautes([u("media-x.service", "q%d" % i), u("media-vus.service", "w%d" % i)], ecrire=True, maintenant=T0 + i * 86400)
r = cn.R[-1]
verifier("note : « Unités toujours sautées par leur condition », grave", r["nom"] == "Unités toujours sautées par leur condition" and r["grave"] and not r["ok"], r)
verifier("note : l'unité, le nombre de passages et la date", "media-x (sautée à 3 passages depuis le " in r["detail"], r["detail"])
msg = "• %s : %s" % (r["nom"], r["detail"])
verifier("politique : contrôle non urgent (sujet de la nuit, repris au bilan, ne sonne pas)", lc.controles_urgents(msg) == [], lc.controles_urgents(msg))
verifier("état écrit (--appliquer)", sorted(json.load(open(cn.SAUTEES_ETAT))) == ["media-vus.service", "media-x.service"])
os.remove(cn.SAUTEES_ETAT)
cn.R.clear()
cn.automatismes_sautes([u("media-x.service", "z")], ecrire=False, maintenant=T0)
verifier("simulation : rien écrit", not os.path.exists(cn.SAUTEES_ETAT) and cn.R[-1]["ok"], cn.R)
cn.R.clear()
cn.automatismes_sautes([u("media-vus.service", "z")], ecrire=False, maintenant=T0)
verifier("rien de signalé : « aucune », avec les sautées du moment", cn.R[-1]["ok"] and cn.R[-1]["detail"] == "aucune (sautée pour l'instant : media-vus)", cn.R[-1])
cn.R.clear()
vrai = cn.taches_sautees
cn.taches_sautees = lambda *a: 1 / 0
cn.automatismes_sautes([], ecrire=False, maintenant=T0)
cn.taches_sautees = vrai
verifier("erreur interne : notée « à voir », jamais une exception (le nom de fonction ferait sonner)", len(cn.R) == 1 and not cn.R[0]["grave"], cn.R)

# ---------------------------------------------------------------- 2. essais muets (fausse base ntfy)
BASE = TMP + "/cache.db"
con = sqlite3.connect(BASE)
con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, topic TEXT, time INT, title TEXT, message TEXT)")
MAINT = 1798300000
for topic, age, titre, texte in (
        ("media-nuit", 3600, "KODI-VERROU périmé retiré", "Verrou « rapatriement … » retiré ; copie : /run/media-tests-nuit/travail/rapatriement-banc-20261226/a4/KODI-VERROU.perime-*."),
        ("media-essai", 3000, "KODI-VERROU périmé retiré", "copie : /run/media-tests-nuit/travail/rapatriement-banc-1/KODI-VERROU.perime-*."),
        ("media-nuit", 2000, "KODI-VERROU périmé retiré", "copie : /srv/media-stack/KODI-VERROU.perime-*."),
        ("media", 1000, "Nouvel épisode", "Fool Night S01E05 est prêt."),
        ("media-nuit", 30 * 3600, "KODI-VERROU périmé retiré", "copie : /tmp/env25-banc.T88P/coupure/KODI-VERROU.perime-*."),
        ("media", 500, "Box", "copie : /tmp/ia-autour-banc-0AhK/a4/KODI-VERROU")):
    con.execute("INSERT INTO messages (topic, time, title, message) VALUES (?, ?, ?, ?)", (topic, MAINT - age, titre, texte))
con.commit()
con.close()
cn.R.clear()
n = cn.essais_muets(BASE, MAINT)
r = cn.R[-1]
verifier("messages d'un banc sur un vrai sujet (24 h) : 2 comptés", n == 2, n)
verifier("le même sur media-essai, un vrai verrou, un vrai message, un message de plus de 24 h : non comptés", n == 2)
verifier("note « Essais muets (24 h) » : à voir, dernier message nommé", r["nom"] == "Essais muets (24 h)" and not r["ok"] and not r["grave"] and "« Box »" in r["detail"], r)
cn.R.clear()
verifier("base absente : « à voir », pas d'exception", cn.essais_muets(TMP + "/absente.db", MAINT) is None and not cn.R[-1]["grave"], cn.R)

# ---------------------------------------------------------------- 3. verrous : sujet selon l'emplacement du verrou
import verrous
ENVOIS = []
vrai_ntfy = lc.ntfy
lc.ntfy = lambda titre, message, **k: ENVOIS.append((titre, k.get("topic"))) or True
try:
    verrous.ntfy("KODI-VERROU périmé retiré", "…", "/run/media-tests-nuit/travail/rapatriement-banc-20261227/a4/KODI-VERROU")
    verrous.ntfy("KODI-VERROU périmé retiré", "…", "/srv/media-stack/KODI-VERROU")
finally:
    lc.ntfy = vrai_ntfy
verifier("verrou du banc de nuit : sujet des essais (media-essai)", ENVOIS[0] == ("KODI-VERROU périmé retiré", "media-essai"), ENVOIS)
verifier("vrai verrou : sujet laissé à la politique", ENVOIS[1] == ("KODI-VERROU périmé retiré", None), ENVOIS)
a0, essai, sys.argv[0] = sys.argv[0], os.environ.pop("NTFY_ESSAI", None), ""
nuit = datetime.datetime(2026, 12, 27, 5, 42)
vrai_mode = lc.decider("KODI-VERROU périmé retiré", "", maintenant=nuit)["mode"]
os.environ["NTFY_ESSAI"] = "1"
essai_mode = lc.decider("KODI-VERROU périmé retiré", "", maintenant=nuit)["mode"]
os.environ.pop("NTFY_ESSAI")
sys.argv[0] = a0
if essai is not None:
    os.environ["NTFY_ESSAI"] = essai
verifier("vrai verrou périmé la nuit : toujours écrit (journal de la nuit, repris au bilan), pas rendu muet", vrai_mode == "journal", vrai_mode)
verifier("NTFY_ESSAI=1 : sujet des essais quel que soit le titre", essai_mode == "essai", essai_mode)

# ---------------------------------------------------------------- 4. tout-lancer : NTFY_ESSAI=1 pour chaque série
os.environ.update(TESTS_NUIT_ETAT=TMP + "/tn", TESTS_NUIT_TRAVAIL=TMP + "/tn/travail", TESTS_NUIT_RAPPORTS=TMP + "/tn/rapports")
os.makedirs(TMP + "/tn/rapports")
essai_parent = os.environ.pop("NTFY_ESSAI", None)
tl = charger("tout_lancer_sautees", os.path.join(SCRIPTS, "tests", "tout-lancer.py"))
VUS = []
tl.selection = lambda hebdo: [("faux-a", ["/bin/true"], 10, True, "nuit"), ("faux-b", ["/bin/true"], 10, True, "nuit")]
tl.lancer_serie = lambda nom, cmd, delai, prive, env: VUS.append(dict(env)) or {"nom": nom, "ok": True, "code": 0, "depasse": False, "duree": 0.0,
                                                                                 "verifications": 1, "sortie": "1 vérification, 0 échec"}
tl.travail_sur = lambda chemin, mini=6e9: chemin
# outillage-20261228 : fausses séries : ni verrou machine (sinon, lancé seul pendant une vraie suite ou un essai lourd, l'essai attendait
# jusqu'à 30 min sans rien afficher), ni changement de priorité de l'essai lui-même
tl.prendre_verrou_machine = lambda: open(os.devnull)
tl.priorite_basse = lambda: None
tl.rapport = lambda res, debut, hebdo, vals: TMP + "/tn/rapports/r.md"
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):      # la sortie du lanceur (« 2 séries, 2 vertes ») fausserait le compte de vérifications
    code = tl.lancer(False)
verifier("chaque série reçoit NTFY_ESSAI=1", code == 0 and len(VUS) == 2 and all(e.get("NTFY_ESSAI") == "1" for e in VUS), VUS)
verifier("le lanceur lui-même n'est pas rendu muet (son « Tests de la nuit » part sur le vrai sujet)", os.environ.get("NTFY_ESSAI") is None)
if essai_parent is not None:
    os.environ["NTFY_ESSAI"] = essai_parent

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
