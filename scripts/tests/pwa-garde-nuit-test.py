#!/usr/bin/env python3
"""pwa-garde-nuit-test.py (vague3-20261226, lot 1) : garde de nuit de la page « Mes demandes » avec le contrôle de non-régression.
Hors ligne : pwa-qualite.py et pwa-regressions.py sont remplacés par un faux script (aucun navigateur, aucune requête vers la page) ;
notifications capturées (lib_commun.ntfy remplacé), état dans un dossier temporaire.
Vérifie : lecture des lignes « RÉGRESSION », une seule notification pour défaut d'usage + régression, mode rapide les nuits de matrice
réduite, contrôle interrompu signalé, retour au vert, matrice complète décidée sur le seul résultat de pwa-qualite."""
import datetime, importlib.util, json, os, shutil, sys, tempfile, time

TMP = tempfile.mkdtemp(prefix="garde-nuit-test-")
os.environ["STATE_DIRECTORY"] = TMP + "/etat"
os.makedirs(TMP + "/etat")
SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("garde_nuit", os.path.join(SCRIPTS, "pwa-garde-nuit.py"))
gn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gn)
# essais-racine-20261227 : arbre de travail essayé sans montage : la garde des essais de lib_commun (racine et scripts réels figés sur
# /srv/media-stack) le prendrait pour une copie et rangerait tout en « essai » ; elle voit ici cet arbre comme la pile (aucun effet la nuit)
if os.path.realpath(SCRIPTS) != "/srv/media-stack/scripts":
    gn.lc.RACINE, gn.lc.SCRIPTS_REELS = "/srv/media-stack", os.path.realpath(SCRIPTS) + "/"
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    OK, KO = OK + bool(cond), KO + (not cond)
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond else " : %s" % (detail,)))


# ---------------------------------------------------------------- 1. lecture du journal de pwa-regressions
LOG = """  note : aucune série en cours à essayer
  RÉGRESSION série en cours « Fool Night » · chromium 390 : manque : entrée des versions
  RÉGRESSION série en cours « Fool Night » · webkit 390 : manque : entrée des versions
  RÉGRESSION film · chromium 1440 : disparu : bloc : #f-options, partager
  RÉGRESSION écran calendrier · chromium 390 : absent : lien Séance de la semaine
  RÉGRESSION Enfants : dessin animé « Toy Story » · chromium 390 : interdit au profil Enfants : entrée des versions
  RÉGRESSION séries en cours illisibles : URLError
pwa-regressions : 21 écran(s) et des séries en cours, 6 souci(s)"""
P = gn.lire_regressions(LOG)
verifier("une ligne par écran et par défaut (3 navigateurs = 1 ligne)", len(P) == 5, P)
verifier("fiche série en cours nommée, repère disparu dit « absent »",
         P[0] == "Fiche série en cours « Fool Night » : absent : entrée des versions (chromium 390, webkit 390)", P[0])
verifier("écran Sorties nommé pour jmorin", any(x.startswith("Écran Sorties (calendrier) : absent : lien Séance") for x in P), P)
verifier("profil Enfants nommé", any(x.startswith("Profil Enfants : dessin animé « Toy Story » : interdit") for x in P), P)
verifier("ligne sans écran gardée telle quelle", "séries en cours illisibles : URLError" in P, P)
verifier("journal sans régression : rien", gn.lire_regressions("pwa-regressions : 21 écran(s), 0 souci(s)") == [])

# ---------------------------------------------------------------- 2. texte de l'unique notification
t, m = gn.message(0, [], ["Fiche film : absent : partager (chromium 390)"], "/x")
verifier("régression seule : titre « régression d'affichage »", t == "Page Mes demandes : régression d'affichage", t)
verifier("régression seule : l'écran et le repère sont dans le texte", "• Fiche film : absent : partager" in m and "un écart" in m, m)
t, m = gn.message(2, ["accueil : élément recouvert"], ["Fiche film : absent : partager (chromium 390)"], "/x")
verifier("défaut d'usage + régression : un seul titre qui dit les deux", t == "Page Mes demandes : défauts d'usage et d'affichage", t)
verifier("défaut d'usage + régression : les deux parties dans le même texte", "2 défaut(s) grave(s)" in m and "Fiche film" in m and m.endswith("Détail : /x"), m)
t, m = gn.message(0, [], ["r%d" % i for i in range(9)], "/x")
verifier("plus de 6 écarts : la suite est comptée", "… et 3 autre(s)" in m and "• r6" not in m, m)
a0, essai, sys.argv[0] = sys.argv[0], os.environ.pop("NTFY_ESSAI", None), ""     # décision comme pour la vraie garde (pas « essai »)
MODES = {x: gn.lc.decider(x, "", maintenant=datetime.datetime(2026, 12, 27, 6, 5))["mode"]
         for x in ("Page Mes demandes : régression d'affichage", "Page Mes demandes : défauts d'usage et d'affichage", "Page Mes demandes : de nouveau sans défaut")}
sys.argv[0] = a0
if essai is not None:
    os.environ["NTFY_ESSAI"] = essai
verifier("titres rangés par la politique : bilan (B) ou journal (C), jamais un réveil", list(MODES.values()) == ["bilan", "bilan", "journal"], MODES)

# ---------------------------------------------------------------- 3. bout en bout avec un faux pwa-qualite / pwa-regressions
FAUX = TMP + "/faux.py"
open(FAUX, "w").write(r'''import json, os, sys, time
mode = os.environ["FAUX_MODE"]
open(os.environ["FAUX_TRACE"], "a").write(json.dumps({"argv": sys.argv[1:], "rapide": os.environ.get("PWA_RAPIDE")}) + "\n")
if sys.argv[1].endswith("pwa-qualite.py"):
    os.makedirs(sys.argv[3], exist_ok=True)
    d = [{"gravite": "grave", "vue": "accueil", "quoi": "élément recouvert"}] if "usage" in mode else []
    json.dump({"defauts": d}, open(sys.argv[3] + "/garde-rapport.json", "w"))
    sys.exit(1 if d else 0)
if "lent" in mode:
    time.sleep(5)
if "regression" in mode:
    print("  RÉGRESSION série en cours « Fool Night » · chromium 390 : manque : entrée des versions")
    sys.exit(1)
if "plante" in mode:
    print("Traceback (most recent call last): ...")
    sys.exit(2)
print("pwa-regressions : 21 écran(s), 0 souci(s)")
''')
TRACE = TMP + "/trace"
NOTES = []
gn.lc.ntfy = lambda titre, message, **k: NOTES.append((titre, message, k.get("topic"))) or True
gn.PY = sys.executable
gn.REGRESSIONS = gn.REGRESSIONS      # vrai chemin : passé en argument au faux script, jamais exécuté
os.environ["FAUX_TRACE"] = TRACE


def nuit(mode, complete=False):
    """Une nuit de garde, avec la matrice imposée (complète ou réduite). -> (code, état, notifications de la nuit, appels)."""
    NOTES.clear()
    for f in (TRACE,):
        if os.path.exists(f):
            os.remove(f)
    os.environ["FAUX_MODE"] = mode
    vraie = gn.matrice
    gn.matrice = lambda avant, emp, maintenant=None: (complete, [] if complete else ["--moteur", "chromium", "--themes", "sombre"])
    argv, sys.argv = sys.argv, ["pwa-garde-nuit.py", "--appliquer"]
    vrai_run = gn.subprocess.run
    gn.subprocess.run = lambda cmd, **k: vrai_run([sys.executable, FAUX] + cmd[1:], **k)
    try:
        code = gn.main()
    finally:
        sys.argv, gn.matrice, gn.subprocess.run = argv, vraie, vrai_run
    etat = json.load(open(gn.ETAT + "/etat.json"))
    appels = [json.loads(l) for l in open(TRACE)] if os.path.exists(TRACE) else []
    return code, etat, list(NOTES), appels


code, etat, notes, appels = nuit("vert")
verifier("nuit verte : code 0, aucune notification", code == 0 and notes == [], (code, notes))
verifier("nuit verte : pwa-qualite puis pwa-regressions --verifier", [a["argv"][0].rsplit("/", 1)[-1] for a in appels] == ["pwa-qualite.py", "pwa-regressions.py"]
         and appels[1]["argv"][1:] == ["--verifier"], appels)
verifier("matrice réduite : régressions en mode rapide (PWA_RAPIDE=1)", appels[1]["rapide"] == "1", appels)
verifier("état : régressions comptées, journal regressions.log écrit", etat["regressions_ok"] and etat["regressions"] == 0
         and os.path.exists(etat["dossier"] + "/regressions.log"), etat)

code, etat, notes, appels = nuit("regression")
verifier("régression seule : code 1, UNE notification", code == 1 and len(notes) == 1, notes)
verifier("régression seule : titre et repère nommés", notes and notes[0][0] == "Page Mes demandes : régression d'affichage"
         and "Fiche série en cours « Fool Night » : absent : entrée des versions" in notes[0][1], notes)
verifier("régression seule : pwa-qualite reste vert (pas de matrice complète forcée)", etat["ok_qualite"] is True and etat["ok"] is False, etat)
SAMEDI = time.mktime((2026, 12, 26, 6, 0, 0, 0, 0, -1))
verifier("matrice : une régression seule ne force pas la matrice complète",
         gn.matrice({"ok": False, "ok_qualite": True, "empreinte_complete": "e", "maj_complete": SAMEDI - 3600}, "e", SAMEDI)[0] is False)
verifier("matrice : un défaut d'usage la force toujours", gn.matrice({"ok": False, "ok_qualite": False, "empreinte_complete": "e", "maj_complete": SAMEDI - 3600}, "e", SAMEDI)[0] is True)
verifier("matrice : ancien état (sans ok_qualite) lu comme avant", gn.matrice({"ok": True, "empreinte_complete": "e", "maj_complete": SAMEDI - 3600}, "e", SAMEDI)[0] is False
         and gn.matrice({"ok": False, "empreinte_complete": "e", "maj_complete": SAMEDI - 3600}, "e", SAMEDI)[0] is True)

code, etat, notes, appels = nuit("usage+regression", complete=True)
verifier("défaut d'usage + régression : UNE seule notification", len(notes) == 1 and notes[0][0] == "Page Mes demandes : défauts d'usage et d'affichage", notes)
verifier("matrice complète : régressions dans les 3 navigateurs (sans PWA_RAPIDE)", appels[1]["rapide"] is None, appels)
verifier("sujet des heures calmes (repris par le bilan de 07:30)", notes and notes[0][2] == gn.nuit_calme.sujet(urgent=False), notes)

code, etat, notes, appels = nuit("vert")
verifier("retour au vert : une notification « de nouveau sans défaut »", code == 0 and len(notes) == 1 and "de nouveau sans défaut" in notes[0][0], notes)

code, etat, notes, appels = nuit("plante")
verifier("contrôle des régressions planté : signalé comme tel, une notification", code == 1 and len(notes) == 1
         and "contrôle des régressions interrompu (2)" in notes[0][1], notes)

gn.REGRESSIONS_DELAI = 2
code, etat, notes, appels = nuit("lent")
verifier("contrôle trop long : arrêté et signalé", code == 1 and len(notes) == 1 and "délai dépassé" in notes[0][1], notes)

# simulation : rien lancé, rien écrit
os.environ["FAUX_MODE"] = "vert"
if os.path.exists(TRACE):
    os.remove(TRACE)
avant = sorted(os.listdir(gn.ETAT))
argv, sys.argv = sys.argv, ["pwa-garde-nuit.py", "--simuler"]
code = gn.main()
sys.argv = argv
verifier("--simuler : rien lancé ni écrit", code == 0 and not os.path.exists(TRACE) and sorted(os.listdir(gn.ETAT)) == avant)

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
