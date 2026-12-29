#!/usr/bin/env python3
"""Rouge fabriqué, de bout en bout (fiabilite-disques-20261223, audit du 23/12 M7 : « un test rouge à 05:30 part sur le sujet de nuit sans
abonnement ; tout repose sur la reprise par le bilan du matin, jamais éprouvée avec un vrai rouge »).

Chaîne réelle, éléments factices seulement aux deux bouts :
  tout-lancer.py (vraie fonction lancer, avec une série qui échoue exprès et une qui passe)
  -> lib_commun.ntfy (vraie fonction) -> faux serveur ntfy local (HTTP sur 127.0.0.1, port libre, sujet stocké en mémoire)
  -> bilan-matin.py (vraies fonctions ntfy_messages, sante, composer) qui relit ce serveur et l'état des tests.
Vérifie : code 3 du lanceur, dernier.json avec le rouge, message publié sur le sujet de nuit pendant les heures calmes (pas sur le
téléphone), et le bilan du matin qui le reprend : essai nommé dans la santé la première nuit, point à regarder « tests en rouge 2 nuits de
suite : faux-rouge » la deuxième (bilan-juste-20261229) + « message de la nuit repris ».
Puis la même chose en journée : message sur le sujet habituel. Aucun service réel, rien écrit hors d'un dossier temporaire."""
import base64, datetime, http.server, importlib.util, json, os, re, socketserver, sys, tempfile, threading, time, types

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond):
    global OK, KO
    if cond:
        OK += 1
        print("ok    " + nom)
    else:
        KO += 1
        print("ÉCHEC " + nom)


# ---------------------------------------------------------------- faux ntfy
MESSAGES = []


def dec(v):
    m = re.fullmatch(r"=\?UTF-8\?B\?(.*)\?=", v or "")
    return base64.b64decode(m.group(1)).decode() if m else (v or "")


class Ntfy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(n).decode("utf-8", "replace")
        parts = self.path.strip("/").split("/")
        if self.headers.get("Content-Type", "").startswith("application/json"):
            j = json.loads(corps)
            m = {"topic": j.get("topic"), "title": j.get("title"), "message": j.get("message"), "priority": j.get("priority"), "tags": j.get("tags") or []}
        else:
            m = {"topic": parts[0], "title": dec(self.headers.get("Title")), "message": corps, "priority": int(self.headers.get("Priority") or 3),
                 "tags": [t for t in dec(self.headers.get("Tags")).split(",") if t]}
        m.update({"event": "message", "id": "m%d" % len(MESSAGES), "time": int(time.time()), "sequence_id": parts[1] if len(parts) > 1 else None})
        MESSAGES.append(m)
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

    def do_GET(self):
        sujets = self.path.strip("/").split("/")[0].split(",")
        lignes = "".join(json.dumps(m) + "\n" for m in MESSAGES if m["topic"] in sujets)
        self.send_response(200); self.end_headers(); self.wfile.write(lignes.encode())


srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Ntfy)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]

# ---------------------------------------------------------------- vraies bibliothèques, branchées sur le faux ntfy
import lib_commun as lc
import nuit_calme
lc.FICHIERS_ENV = []                    # aucun vrai secret lu
os.environ["NTFY_TOKEN"], os.environ["NTFY_TOPIC"], os.environ["NUIT_CALME"] = "jeton-factice", "media", "1"
lc.NTFY_URL = URL + "/"


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


tmp = tempfile.mkdtemp(prefix="rouge-bout-en-bout-")
tl = charger("tout_lancer", os.path.join(ICI, "tout-lancer.py"))
tl.ETAT, tl.TRAVAIL, tl.RAPPORTS = tmp + "/etat", tmp + "/travail", tmp + "/rapports"
tl.secrets_reels = lambda: set()
tl.prendre_verrou_machine = lambda: open(os.devnull)   # outillage-20261228 : fausses séries : pas d'attente du verrou machine (suite ou essai lourd en cours)
tl.priorite_basse = lambda: None
tl.SERIES = [("faux-vert", [sys.executable, "-I", "-c", "print('ok')"], 30, False, "nuit"),
             ("faux-rouge", [sys.executable, "-I", "-c", "import sys; print('rouge fabriqué exprès'); sys.exit(1)"], 30, False, "nuit")]
bm = charger("bilan_matin", os.path.join(SCRIPTS, "bilan-matin.py"))
bm.NTFY_LOCAL = URL
lire_vrai = bm.lire_json
bm.lire_json = lambda f: lire_vrai(tl.ETAT + "/dernier.json") if f == "/var/lib/media-tests-nuit/dernier.json" else lire_vrai(f)

# ---------------------------------------------------------------- 1. passage de 05:30 (heures calmes)
nuit_calme.heures_calmes = lambda maintenant=None: True
debut = time.time() - 1
code = tl.lancer(False)
verifier("lanceur : code 3 (rouge)", code == 3)
d = json.load(open(tl.ETAT + "/dernier.json"))
verifier("dernier.json : le rouge est noté", d["rouges"] == ["faux-rouge"] and d["total"] == 2)
verifier("rapport écrit", any(f.endswith(".md") for f in os.listdir(tl.RAPPORTS)))
nuit = [m for m in MESSAGES if m["topic"] == nuit_calme.SUJET_NUIT]
verifier("message publié sur le sujet de nuit (pas sur le téléphone)", len(nuit) == 1 and not [m for m in MESSAGES if m["topic"] == "media"])
verifier("message : titre et série rouge", nuit and nuit[0]["title"].startswith("Tests de la nuit") and "faux-rouge" in nuit[0]["message"])
# bilan du matin : vraie lecture du (faux) ntfy, vraie lecture de l'état des tests, vraie composition
msgs = bm.ntfy_messages(debut, time.time() + 1)
verifier("bilan : relit le message de la nuit", len(msgs) == 1)
s = bm.sante(debut, time.time())
verifier("bilan : santé voit le rouge", s["tests"] and s["tests"][1] == 1 and s["tests"][2] == ["faux-rouge"])
# environnement-20261225 : la composition se fait sur une santé NEUTRE (seule la partie « tests » vient de la vraie lecture ci-dessus) ;
# sinon un vrai point de la station (unité media-* en échec, disque, sauvegarde…) passe devant le rouge fabriqué et l'essai rougit à tort
# (fausse alerte du 25/12 05:31 : media-greys-retrait était en échec de 04:02 à 06:10).
NEUTRE = {"sauvegarde_age_h": 1.0, "test_sauvegarde": "ok", "restaurations": [], "pool": (50, 1000.0), "trident": (50, 1000.0),
          "disques_veille": None, "controle": None, "preuve": None, "garde_espace": None, "liens_veille": None, "plafond_nuit": None,
          "box_absence": [], "unites_ko": [], "dv_perdu": None, "regles_qualite": None, "superviseur": None, "son_animation": None, "rattrapage": None,
          "erreurs_unites": None, "sonarr_memoire": None, "signalements": None,
          "chaine_nuit": None}   # chaine-nuit-perf-20261228
verifier("bilan : santé neutre complète (aucune clé nouvelle de sante() oubliée)", not (set(s) - set(NEUTRE) - {"tests"}))
b = bm.composer({"debut": debut, "fin": time.time(), "erreurs": [], "messages": msgs, "arr": None, "langue": {}, "sante": dict(NEUTRE, tests=s["tests"])})
verifier("bilan : « tests 1/2 » dans la ligne de santé", "tests 1/2" in b["texte"])
# bilan-juste-20261229 : rouge d'une seule nuit = mention nommée dans la santé, sans point d'action ; rouge déjà la veille = point nommé
verifier("bilan : première nuit de rouge, l'essai est nommé dans la santé, sans point à regarder",
         "tests 1/2 (rouge cette nuit : faux-rouge)" in b["texte"] and "tests" not in (b["action"] or "")
         and not any("tests" in t for _, t, _ in b["pieces"]["actions"]))
_j = lambda n: (datetime.datetime.now() - datetime.timedelta(days=n)).strftime("%Y-%m-%d")
b = bm.composer({"debut": debut, "fin": time.time(), "erreurs": [], "messages": msgs, "arr": None, "langue": {}, "sante": dict(NEUTRE, tests=s["tests"]),
                 "memoire": {"essai:faux-rouge": {"premier": _j(1), "dernier": _j(1), "n": 1}}})
verifier("bilan : deuxième nuit de suite, le point à regarder cite le test rouge",
         "tests en rouge 2 nuits de suite : faux-rouge" in (b["action"] or "") and "1 point à regarder" in b["titre"])
verifier("bilan : état du lanceur avec la catégorie de chaque série ; aucune série du banc n'est « données-réelles »",
         len(s["tests"]) == 4 and s["tests"][3] == [] and all("categorie" in x for x in d["series"]))
verifier("bilan : message de la nuit repris", "message de la nuit repris" in b["texte"])

# ---------------------------------------------------------------- 2. même rouge en journée : sujet habituel ; puis retour au vert
MESSAGES.clear()
nuit_calme.heures_calmes = lambda maintenant=None: False
verifier("journée : code 3", tl.lancer(False) == 3)
verifier("journée : sujet habituel", [m["topic"] for m in MESSAGES] == ["media"])
MESSAGES.clear()
tl.SERIES = tl.SERIES[:1]
verifier("retour au vert : code 0", tl.lancer(False) == 0)
verifier("retour au vert : un message « retour au vert »", len(MESSAGES) == 1 and "retour au vert" in MESSAGES[0]["title"].lower())

# ---------------------------------------------------------------- 3. audits-20261227 : catégories, compte des vérifications, analyse statique
tl_vrai = charger("tout_lancer_vrai", os.path.join(ICI, "tout-lancer.py"))
verifier("catégories : chaque série du vrai lanceur a une catégorie connue, aucune catégorie pour une série absente",
         all(tl_vrai.categorie(x[0]) in tl_vrai.CATEGORIES for x in tl_vrai.SERIES) and not set(tl_vrai._CATEGORIE) - {x[0] for x in tl_vrai.SERIES})
verifier("catégories : restauration, sécurité, panne et contrat ont des séries (couverture §11)",
         all(c in {tl_vrai.categorie(x[0]) for x in tl_vrai.SERIES} for c in ("restauration", "sécurité", "panne", "contrat")))
# bilan-juste-20261229 : la seule série de nuit hors réseau privé (elle lit la vraie médiathèque) est rangée « données-réelles », sous le
# nom que lit le bilan du matin ; aucune série en réseau privé (faux services, dossiers temporaires) ne l'est
verifier("catégories : « données-réelles » = même nom que dans le bilan du matin, portée par listes-regles",
         bm.CATEGORIE_DONNEES in tl_vrai.CATEGORIES and tl_vrai.categorie("listes-regles") == bm.CATEGORIE_DONNEES)
verifier("catégories : « données-réelles » = exactement les séries de nuit hors réseau privé",
         {x[0] for x in tl_vrai.SERIES if tl_vrai.categorie(x[0]) == bm.CATEGORIE_DONNEES} == {x[0] for x in tl_vrai.SERIES if not x[3] and x[4] == "nuit"})
verifier("essais inscrits : profil Enfants, sauvegardes, composition, Bazarr prioritaires, analyse statique",
         {"pwa-enfants", "sauvegardes", "compose-config", "bazarr-prioritaires", "analyse-statique"} <= {x[0] for x in tl_vrai.SERIES})
# contre-lecture-20261229 (I6) : quatre essais de la chaîne d'import n'étaient lancés par aucune suite
_i6 = {x[0]: x for x in tl_vrai.SERIES if x[0] in ("chaine-lib", "delais-chaine", "demandes-en-route", "hors-cache-base")}
verifier("essais inscrits (I6) : chaine-lib, delais-chaine, demandes-en-route, hors-cache-base : chaque nuit, réseau privé, délai borné, fichier présent",
         sorted(_i6) == ["chaine-lib", "delais-chaine", "demandes-en-route", "hors-cache-base"]
         and all(x[4] == "nuit" and x[3] is True and 0 < x[2] <= 120 and x[1][-1].endswith("/%s-test.py" % n) and os.path.isfile(x[1][-1]) for n, x in _i6.items()))
verifier("essais inscrits (I6) : catégories (faux Radarr / Sonarr = faux-services ; base verrouillée = panne)",
         [tl_vrai.categorie(n) for n in ("chaine-lib", "delais-chaine", "demandes-en-route", "hors-cache-base")] == ["faux-services"] * 3 + ["panne"])
rap = open(os.path.join(tl.RAPPORTS, sorted(os.listdir(tl.RAPPORTS))[-1]), encoding="utf-8").read()
verifier("rapport : colonne Catégorie et compte par catégorie", "| Série | Catégorie |" in rap and "Séries par catégorie : unitaire 1," in rap)
verifier("compte : « (21 contrôles listés) » d'un sous-essai n'est pas le total (lignes ok comptées)",
         tl_vrai.compter("ok    a\nok    b (21 contrôles listés)\nok    c (0 contrôles listés)\nÉCHECS : 0\n") == 3)
verifier("compte : « 38 essais réussis » toujours lu", tl_vrai.compter("38 essais réussis, 0 en échec\n") == 38)
bac = tmp + "/analyse"


def analyse_muette(racine):         # sa sortie (« ÉCHEC casse.py » voulus) ne doit pas se mêler à celle de cette série
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        return tl_vrai.analyse_statique(racine)


def compte_analyse(racine):        # total lu par le lanceur dans la sortie de la série
    import contextlib, io
    f = io.StringIO()
    with contextlib.redirect_stdout(f):
        tl_vrai.analyse_statique(racine)
    return tl_vrai.compter(f.getvalue())


os.makedirs(bac + "/venv-x")
open(bac + "/bon.py", "w").write("x = 1\n")
open(bac + "/bon.sh", "w").write("echo ok\n")
open(bac + "/venv-x/ignore.py", "w").write("def (\n")
verifier("analyse statique : pile saine -> code 0 (venv ignoré)", analyse_muette(bac) == 0)
open(bac + "/casse.py", "w").write("def f(:\n")
open(bac + "/casse.sh", "w").write("if true; then\n")
verifier("analyse statique : .py qui ne compile pas et .sh cassé -> code 1", analyse_muette(bac) == 1)
verifier("analyse statique : une vérification par outil, pas une par fichier (audits-20261227, contre-vérification)",
         compte_analyse(bac) == 2 + bool(tl_vrai.shutil.which("ruff")) + bool(tl_vrai.shutil.which("shellcheck")))
verifier("analyse statique : aucun .pyc écrit", not [f for _, _, fs in os.walk(bac) for f in fs if f.endswith(".pyc")])

srv.shutdown()
print("%d vérifications, %d réussies, %d en échec" % (OK + KO, OK, KO))
sys.exit(1 if KO else 0)
