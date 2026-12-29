#!/usr/bin/env python3
"""Essai HORS LIGNE de « l'unité est-elle en cours ? » (attente-unite-en-cours-20261229).

Défaut corrigé : `systemctl is-active --quiet U` rend 3 pour une unité Type=oneshot qui TOURNE (état « activating ») ; les attentes
écrites avec is-active ne se déclenchaient jamais (son-animation devant le rapatriement ou l'intégrité, rapatriement devant l'intégrité…).
Faux systemctl (réponses servies depuis un fichier JSON) et faux /proc : aucune vraie unité lue ni lancée, aucun réseau.
Vérifie :
  - lib_commun.unite_en_cours pour activating, active, reloading, inactive, failed, deactivating, unité inconnue, motif, systemctl muet ;
  - une unité qui ne fait qu'ATTENDRE un verrou flock (processus principal « flock » sans enfant) n'est pas « en cours », sauf
    attente_comprise=True ; flock qui a lancé sa commande = en cours ; même chose sur un VRAI flock(1) et le vrai /proc ;
  - pas d'interblocage : son-animation, qui tient le verrou commun de nuit, ne voit pas remux-file qui attend ce verrou, mais voit le
    rapatriement et l'intégrité en cours ; toutes les attentes sont bornées (lecture du code) ;
  - les endroits corrigés (rapatrier.integrite_actif, dv-cm, arte, versions-reelles, remplacements-langue, file-remux, précédemment,
    kodi-attendre-libre, les deux scripts shell) passent par la fonction commune et plus par is-active.
Lancer : python3 -I scripts/tests/attente-unite-en-cours-test.py   (code 0 = tout vert)"""
import ast, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(ICI, ".."))
TMP = tempfile.mkdtemp(prefix="attente-unite-test-")
FAUX = TMP + "/systemctl"
DONNEES = TMP + "/unites.json"
PROC = TMP + "/proc"
os.makedirs(PROC)

# ---------------------------------------------------------------- faux systemctl : « show » seulement (lecture seule)
open(FAUX, "w").write(r'''#!/usr/bin/env python3
import fnmatch, json, os, sys
a = sys.argv[1:]
open(os.environ["FAUX_SYSTEMCTL_DONNEES"] + ".appels", "a").write(" ".join(a) + "\n")
if not a or a[0] != "show":
    sys.exit(64)
d = json.load(open(os.environ["FAUX_SYSTEMCTL_DONNEES"]))
if d.get("__muet__"):
    sys.exit(1)
props, valeur, noms, i = [], False, [], 1
while i < len(a):
    if a[i] == "-p": props.append(a[i + 1]); i += 2
    elif a[i] == "--value": valeur = True; i += 1
    elif a[i] == "--": noms += a[i + 1:]; break
    else: noms.append(a[i]); i += 1
blocs = []
for n in noms:
    if any(c in n for c in "*?["):
        trouves = [u for u in sorted(d) if fnmatch.fnmatch(u, n)]          # un motif ne rend que les unités chargées
    else:
        trouves = [n if "." in n else n + ".service"]
    for u in trouves:
        e = dict({"Id": u, "ActiveState": "inactive", "SubState": "dead", "MainPID": "0"}, **d.get(u, {}))
        blocs.append("\n".join((str(e[p]) if valeur else "%s=%s" % (p, e[p])) for p in props if p in e))
print("\n\n".join(blocs))
''')
os.chmod(FAUX, 0o755)
os.environ.update({"LIB_COMMUN_SYSTEMCTL": FAUX, "LIB_COMMUN_PROC": PROC, "FAUX_SYSTEMCTL_DONNEES": DONNEES,
                   "SA_DONNEES": TMP + "/sa", "SA_FILE": TMP + "/sa-file.json", "RL_DONNEES": TMP + "/rl"})
os.makedirs(TMP + "/sa"); os.makedirs(TMP + "/rl")

sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import lib_commun as lc   # noqa: E402

OK, KO = 0, []


def verifier(lib, cond, detail=""):
    global OK
    if cond:
        OK += 1; print("  ok  ", lib)
    else:
        KO.append(lib); print("  ÉCHEC", lib, detail)


def unites(**u):
    """Écrit l'état servi par le faux systemctl : unites(**{'media-x.service': ('activating', 'start', 0)})."""
    json.dump({k: ({"ActiveState": v[0], "SubState": v[1], "MainPID": str(v[2] if len(v) > 2 else 0)} if isinstance(v, tuple) else v)
               for k, v in u.items()}, open(DONNEES, "w"))


def processus(pid, comm, enfants=""):
    d = "%s/%d/task/%d" % (PROC, pid, pid)
    os.makedirs(d, exist_ok=True)
    open("%s/%d/comm" % (PROC, pid), "w").write(comm + "\n")
    open(d + "/children", "w").write(enfants)


def charger(nom, chemin):
    s = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


verifier("la bibliothèque essayée est celle de cet arbre, avec le faux systemctl et le faux /proc",
         os.path.dirname(os.path.abspath(lc.__file__)) == SCRIPTS and lc.SYSTEMCTL == FAUX and lc.PROC == PROC)

# ---------------------------------------------------------------- 1. les états
print("1. états systemd")
U = "media-essai.service"
for etat, sous, attendu in (("activating", "start", True), ("activating", "start-pre", True), ("active", "running", True),
                            ("active", "exited", True), ("reloading", "reload", True), ("inactive", "dead", False),
                            ("failed", "failed", False), ("deactivating", "stop-sigterm", False)):
    unites(**{U: (etat, sous)})
    verifier("%s / %s : %s" % (etat, sous, "en cours" if attendu else "pas en cours"), lc.unite_en_cours(U) is attendu)
unites(**{U: ("activating", "start")})
verifier("le défaut : un oneshot en cours est « activating » (is-active rendait 3), vu en cours", lc.unite_en_cours(U))
verifier("nom sans suffixe .service accepté", lc.unite_en_cours("media-essai"))
verifier("unité inconnue de systemd : pas en cours", lc.unite_en_cours("media-jamais-vue.service") is False)
unites(**{"media-lot-a.service": ("inactive", "dead"), "media-lot-b.service": ("activating", "start")})
verifier("motif : vrai si l'une des unités tourne", lc.unite_en_cours("media-lot-*") and len(lc.etats_unites("media-lot-*")) == 2)
verifier("motif sans aucune unité : pas en cours", lc.unite_en_cours("media-rien-*") is False and lc.etats_unites("media-rien-*") == [])
unites(__muet__=True)
verifier("systemctl en erreur : pas en cours (on ne bloque pas sur un systemctl muet)", lc.unite_en_cours(U) is False)
ancien = lc.SYSTEMCTL
lc.SYSTEMCTL = TMP + "/absent"
verifier("systemctl introuvable : pas en cours, aucune exception", lc.unite_en_cours(U) is False)
lc.SYSTEMCTL = ancien

# ---------------------------------------------------------------- 2. attente d'un verrou flock
print("2. unité qui attend un verrou flock")
processus(101, "flock")                    # flock sans enfant : attend encore le verrou
processus(102, "flock", "555 ")            # flock avec un enfant : la commande tourne
processus(103, "python3")                  # pas de flock
verifier("flock sans enfant : attend un verrou", lc.attend_un_verrou(101) and lc.attend_un_verrou("101"))
verifier("flock avec un enfant : n'attend plus", not lc.attend_un_verrou(102))
verifier("autre processus, pid 0, pid disparu, valeur illisible : jamais « attend »",
         not any(lc.attend_un_verrou(p) for p in (103, 0, 999, "", None, "x")))
unites(**{U: ("activating", "start", 101)})
verifier("oneshot qui attend son verrou : PAS en cours par défaut", lc.unite_en_cours(U) is False)
verifier("... mais en cours avec attente_comprise=True", lc.unite_en_cours(U, attente_comprise=True) is True)
unites(**{U: ("activating", "start", 102)})
verifier("oneshot sous flock qui a obtenu le verrou : en cours", lc.unite_en_cours(U) is True)
unites(**{U: ("activating", "start", 103)})
verifier("oneshot sans flock : en cours", lc.unite_en_cours(U) is True)
unites(**{U: ("activating", "start-pre", 0)})
verifier("oneshot dans son ExecStartPre (pas encore de processus principal) : en cours", lc.unite_en_cours(U) is True)

# vrai flock(1) et vrai /proc : l'attente se lit bien comme « flock sans enfant », puis « flock avec enfant » une fois le verrou obtenu
if shutil.which("flock") and os.path.exists("/proc/self/task/%d/children" % os.getpid()):
    import fcntl
    lc.PROC = "/proc"
    v = open(TMP + "/verrou", "w")
    fcntl.flock(v, fcntl.LOCK_EX)
    p = subprocess.Popen(["flock", "-o", "-w", "30", "-E", "75", TMP + "/verrou", "sleep", "20"])
    time.sleep(0.6)
    attente = lc.attend_un_verrou(p.pid)
    fcntl.flock(v, fcntl.LOCK_UN)
    for _ in range(50):
        if not lc.attend_un_verrou(p.pid):
            break
        time.sleep(0.1)
    travail = not lc.attend_un_verrou(p.pid)
    subprocess.run(["pkill", "-P", str(p.pid)]); p.wait(timeout=10)
    lc.PROC = PROC
    verifier("vrai flock(1) : sans le verrou il « attend », verrou rendu il lance sa commande et n'attend plus", attente and travail,
             "attente=%s travail=%s" % (attente, travail))
else:
    print("  (flock ou /proc/<pid>/task/<pid>/children absent : essai réel sauté)")

# ---------------------------------------------------------------- 3. ligne de commande (scripts shell)
print("3. ligne de commande")
def cli(*a):
    return subprocess.run([sys.executable, "-I", SCRIPTS + "/lib_commun.py", "unite-en-cours", *a], capture_output=True, env=os.environ).returncode
unites(**{U: ("activating", "start", 101), "media-autre.service": ("failed", "failed")})
verifier("unite-en-cours : 3 pour une unité qui attend son verrou, 0 avec --attente-comprise, 3 pour failed, 2 sans unité",
         (cli(U), cli("--attente-comprise", U), cli("media-autre.service"), cli()) == (3, 0, 3, 2))

# ---------------------------------------------------------------- 4. son-animation : il cède, sans interblocage avec le verrou de nuit
print("4. son-animation")
SA = charger("sa_essai", SCRIPTS + "/qualite/son-animation.py")
verifier("son-animation lit la bibliothèque de cet arbre", SA.lc is lc)
unites()
verifier("rien ne tourne : aucun service prioritaire", SA.service_prioritaire() is None)
for u in ("media-rapatriement.service", "media-integrite.service"):
    unites(**{u: ("activating", "start", 103)})
    verifier("%s en cours (oneshot, « activating ») : le son le voit" % u, SA.service_prioritaire() == u)
    verifier("... et conditions() rend une raison passagère (« en cours ») avant toute requête",
             SA.conditions(None, False, []) == u + " en cours" and any(m in u + " en cours" for m in SA.RL.PASSAGERES))
unites(**{"media-rapatriement.service": ("failed", "failed"), "media-integrite.service": ("inactive", "dead")})
verifier("rapatriement en échec, intégrité finie : rien à attendre", SA.service_prioritaire() is None)
# le son tient le verrou commun de nuit ; remux-file (03:10) attend ce verrou : flock sans enfant
unites(**{"media-son-animation.service": ("activating", "start", 102), "media-remux-file.service": ("activating", "start", 101)})
verifier("INTERBLOCAGE évité : remux-file attend le verrou tenu par le son, le son ne l'attend pas", SA.service_prioritaire() is None)
unites(**{"media-remux-file.service": ("activating", "start", 102)})
verifier("remux-file qui travaille vraiment (verrou obtenu) : le son le voit", SA.service_prioritaire() == "media-remux-file.service")
verifier("le son ne s'attend pas lui-même", "media-son-animation.service" not in SA.SERVICES_PRIORITAIRES)
src_sa = open(SCRIPTS + "/qualite/son-animation.py").read()
verifier("attente du son bornée : pas de 5 min, seulement dans sa fenêtre de prise, puis arrêt propre (Arret, code 0)",
         re.search(r"if not raison or not \(nuit and RL\.dans_fenetre\(\) and any\(m in raison for m in RL\.PASSAGERES\)\):\s+break", src_sa)
         and "time.sleep(300)" in src_sa and "raise RL.Arret(raison)" in src_sa)

# ---------------------------------------------------------------- 5. verrou commun de nuit : personne n'attend qui l'attend
print("5. verrou commun de nuit")
VERROU = "/run/media-nuit-gpu.lock"
sous_verrou = {}
for f in sorted(os.listdir(SCRIPTS)):
    if f.startswith("media-") and f.endswith(".service"):
        t = open(os.path.join(SCRIPTS, f)).read()
        m = re.search(r"^ExecStart=.*flock .*-w (\d+) -E 75 " + re.escape(VERROU), t, re.M)
        if m:
            sous_verrou[f] = (int(m.group(1)), t)
verifier("unités sous le verrou commun relues dans le dépôt (son-animation et remux-file en sont)",
         {"media-son-animation.service", "media-remux-file.service", "media-dv-cm.service"} <= set(sous_verrou), sorted(sous_verrou))
verifier("chaque attente du verrou a un plafond (-w N) et une sortie propre (code 75, SuccessExitStatus=75)",
         all(n > 0 and re.search(r"^SuccessExitStatus=.*\b75\b", t, re.M) for n, t in sous_verrou.values()))
# toute unité sous verrou citée dans une liste d'attente d'un script lui-même sous verrou : en attente du verrou, elle n'est pas « en cours »
listes = {"media-son-animation.service": SA.SERVICES_PRIORITAIRES}
croisees = [(a, b) for a, l in listes.items() for b in l if b in sous_verrou]
verifier("le son (sous verrou) cite une unité sous verrou (remux-file) : cas couvert par « attend un verrou »", ("media-son-animation.service", "media-remux-file.service") in croisees)
for a, b in croisees:
    unites(**{a: ("activating", "start", 102), b: ("activating", "start", 101)})
    verifier("%s tient le verrou, %s l'attend : pas d'attente en retour" % (a, b), not lc.unite_en_cours(b))

# ---------------------------------------------------------------- 6. les autres endroits corrigés
print("6. autres endroits corrigés")
# rapatrier.integrite_actif : la fonction est extraite du source et exécutée seule (importer rapatrier.py entier n'est pas hors ligne)
src_r = open(SCRIPTS + "/rapatrier.py").read()
fn = next(n for n in ast.parse(src_r).body if isinstance(n, ast.FunctionDef) and n.name == "integrite_actif")
def integrite_actif(systemctl=True):
    g = {"SYSTEMCTL": systemctl, "os": os, "sys": sys, "__file__": SCRIPTS + "/rapatrier.py"}
    exec(compile(ast.Module([fn], []), "rapatrier.py", "exec"), g)
    return g["integrite_actif"]()
for etat, sous, attendu in (("activating", "start", True), ("active", "running", True), ("inactive", "dead", False), ("failed", "failed", False)):
    unites(**{"media-integrite.service": (etat, sous, 103)})
    verifier("rapatriement : intégrité %s -> %s" % (etat, "active" if attendu else "pas active"), integrite_actif() is attendu)
unites(**{"media-integrite.service": ("activating", "start", 103)})
verifier("rapatriement au banc (RAPATRIER_SYSTEMCTL=0) : jamais de systemctl", integrite_actif(False) is False)
verifier("rapatriement : aucune attente sur l'intégrité (forcer_integrite rend « a_forcer », --surveiller y revient)",
         re.search(r"if integrite_actif\(\):\s+return \"a_forcer\"", src_r) and re.search(r"if integrite_actif\(\):\s+return \"a_verifier\"", src_r)
         and len(re.findall(r"integrite_actif\(\)", src_r)) == 3)

DV = charger("dvcm_essai", SCRIPTS + "/qualite/dv-cm.py")
unites(**{"media-rapatriement.service": ("activating", "start", 103)})
verifier("dv-cm : rapatriement en cours vu par la garde des transferts", "media-rapatriement" in (DV.transfert_en_cours() or ""))
unites(**{"media-rapatriement.service": ("failed", "failed"), "media-sauvegarde.service": ("inactive", "dead")})
verifier("dv-cm : rien en cours, garde des transferts libre", DV.transfert_en_cours() is None)
src_dv = open(SCRIPTS + "/qualite/dv-cm.py").read()
verifier("dv-cm : attente d'un transfert bornée (10 min au plus par passage, pas de 60 s, jamais après l'heure limite), puis arrêt propre",
         DV.ATTENTE_TRANSFERT_S == 600 and "attendu < ATTENTE_TRANSFERT_S and not (limite and datetime.datetime.now() >= limite)" in src_dv
         and "attendu += 60" in src_dv)
verifier("dv-cm (sous verrou) n'attend aucune unité sous le verrou commun, ni lui-même",
         not [u for u in DV.UNITES_TRANSFERT if u + ".service" in sous_verrou] and "media-dv-cm" not in DV.UNITES_TRANSFERT)

sys.path.insert(0, SCRIPTS + "/arte")
AR = charger("arte_lib_essai", SCRIPTS + "/arte/arte_lib.py")
os.environ.pop("ARTE_SANS_GARDES", None)
unites(**{"media-integrite.service": ("activating", "start", 103)})
verifier("arte : intégrité en cours vue par la garde des transferts", AR.transfert_en_cours() == "transfert en cours (media-integrite)")
unites()
verifier("arte : rien en cours", AR.transfert_en_cours() is None)

VR = charger("vr_essai", SCRIPTS + "/qualite/versions-reelles.py")
unites(**{"media-qualite-audit.service": ("activating", "start", 103)})
verifier("versions-reelles : audit en cours vu", VR.obstacle({}, 2) == "media-qualite-audit.service en cours")
RL = charger("rl_essai", SCRIPTS + "/qualite/remplacements-langue.py")
verifier("remplacements-langue : audit en cours vu, avant toute requête", RL.conditions(None, None, 2, True, False) == "media-qualite-audit.service en cours")

fichiers = ["qualite/son-animation.py", "qualite/remplacements-langue.py", "qualite/versions-reelles.py", "qualite/file-remux.py",
            "qualite/dv-cm.py", "arte/arte_lib.py", "rapatrier.py", "fonctions/precedemment.py", "kodi-attendre-libre.py",
            "media-slice.sh", "retrait-unite-echue.sh"]
sans_commentaires = lambda t: "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))
# appel réel : argument 'is-active' entre guillemets (Python) ou « systemctl is-active » hors commentaire (shell) ; les explications restent
restes = [f for f in fichiers if re.search(r"['\"]is-active['\"]" if f.endswith(".py") else r"systemctl is-active",
                                           sans_commentaires(open(os.path.join(SCRIPTS, f)).read()))]
verifier("plus aucun « systemctl is-active » dans les %d fichiers corrigés" % len(fichiers), not restes, restes)
verifier("file-remux, précédemment, kodi-attendre-libre : fonction commune",
         "lc.unite_en_cours('media-qualite-audit.service')" in open(SCRIPTS + "/qualite/file-remux.py").read()
         and 'lc.unite_en_cours("media-precedemment.service", attente_comprise=True)' in open(SCRIPTS + "/fonctions/precedemment.py").read()
         and "lc.unite_en_cours(u, attente_comprise=True)" in open(SCRIPTS + "/kodi-attendre-libre.py").read())
verifier("kodi-attendre-libre : attente bornée (limite 03:00, code 3)",
         re.search(r"while datetime\.datetime\.now\(\) < LIMITE:", open(SCRIPTS + "/kodi-attendre-libre.py").read()) is not None)

# scripts shell : même règle (ActiveState lu par systemctl show), essayée avec le faux systemctl dans le PATH
os.makedirs(TMP + "/bin"); os.symlink(FAUX, TMP + "/bin/systemctl")
for sh in ("media-slice.sh", "retrait-unite-echue.sh"):
    t = open(os.path.join(SCRIPTS, sh)).read()
    l = [x for x in t.splitlines() if x.startswith("unite_en_cours() {")]
    res = []
    for etat, sous in (("activating", "start"), ("active", "running"), ("reloading", "reload"), ("inactive", "dead"), ("failed", "failed")):
        unites(**{U: (etat, sous)})
        res.append(subprocess.run(["bash", "-c", "set -euo pipefail\n" + (l[0] if l else "false") + "\nunite_en_cours " + U],
                                  env=dict(os.environ, PATH=TMP + "/bin:/usr/bin:/bin")).returncode)
    verifier("%s : activating, active, reloading = en cours ; inactive, failed = non" % sh, len(l) == 1 and res == [0, 0, 0, 1, 1], res)
    verifier("%s : bash -n" % sh, subprocess.run(["bash", "-n", os.path.join(SCRIPTS, sh)]).returncode == 0)
t = open(SCRIPTS + "/retrait-unite-echue.sh").read()
verifier("retrait-unite-echue : attente bornée (240 tours) puis refus, rien retiré", 'for _ in $(seq 1 240); do unite_en_cours "$U.service" || break;' in t
         and re.search(r'if unite_en_cours "\$U\.service"; then\s+log "REFUS', t))
t = open(SCRIPTS + "/media-slice.sh").read()
verifier("media-slice : attente bornée par la fenêtre (abandon, code 3)", "ABANDON" in t and "! dans_fenetre; then" in t)

appels = {l.split()[0] for l in open(DONNEES + ".appels").read().splitlines() if l.strip()}
verifier("faux systemctl : seulement « show » (lecture seule)", appels == {"show"}, appels)

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérifications vertes, %d rouge(s)" % (OK, len(KO)))
sys.exit(1 if KO else 0)
