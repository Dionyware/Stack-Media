#!/usr/bin/env python3
"""skin-suivi-test.py : essais HORS LIGNE du suivi du skin (skin-suivi.py) et de sa pose (skin-candidate-box.sh).
Faux dépôt en file://, faux modèle local et faux relais (127.0.0.1), fausse box (dossier local, faux systemctl et JSON-RPC). Aucun réseau, aucune box, aucune notification."""
import contextlib, http.server, importlib.util, io, json, os, shutil, stat, subprocess, sys, tempfile, threading, time, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
SC = os.path.dirname(ICI)
T = tempfile.mkdtemp(prefix="skin-suivi-test-")
os.environ.update(SKIN_SUIVI_ESSAI="1", SKIN_SUIVI_CONFIG=T + "/skins.json", SKIN_SUIVI_DIR=T + "/etat", SKIN_SUIVI_VISION=T + "/vision.json")
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("skin_suivi", SC + "/skin-suivi.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
S.figer_url = lambda *a: None                     # l'API GitHub n'est jamais appelée ici
N, KO = 0, []


def ok(nom, cond, detail=""):
    global N
    N += 1
    print("  %s %s" % ("ok   " if cond else "ÉCHEC", nom) + ("" if cond else "  " + str(detail)[:400]))
    if not cond:
        KO.append(nom)


def faire_zip(chemin, addon, version, fichiers=None, exige="", special=None):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr(addon + "/addon.xml", '<addon id="%s" version="%s" name="x"><requires>%s</requires></addon>' % (addon, version, exige))
        for f, t in (fichiers or {}).items():
            z.writestr(f, t)
        if special:
            z.writestr(*special)


def index(version, exige=""):
    os.makedirs(T + "/depot", exist_ok=True)
    open(T + "/depot/addons.xml", "w").write('<addons><addon id="skin.essai" version="%s"><requires>%s</requires></addon>'
                                             '<addon id="script.dep" version="2.0.0"/></addons>' % (version, exige))


def skin(version, home, **k):
    index(version, k.get("exige", ""))
    faire_zip(T + "/depot/skin.essai-%s.zip" % version, "skin.essai", version, {"skin.essai/xml/Home.xml": home, "skin.essai/1080i/x.xml": "<window/>", "skin.essai/xml/Inc.xml": '<includes><include name="Un"/></includes>'}, **k)


def passer(appliquer=True, lecture=True, envoi=True):
    msgs, s = [], io.StringIO()
    with contextlib.redirect_stdout(s):
        S.passage(appliquer, lecture, lambda t, c: msgs.append((t, c)) or envoi)
    return msgs, s.getvalue()


FAUX = {"appels": []}
BILAN = "**À REPRENDRE**\n- Home.xml : mieux\n- Fantome.xml : inventé\nSANS INTÉRÊT\n- rien\nRISQUÉ :\n- rien"


def faux(etat=None, code=200, bilan=BILAN, vision=False):
    FAUX.update(etat=etat or {"pret": True, "raison": ""}, code=code, bilan=bilan)
    json.dump({"lecture": {"en_cours": vision, "maj": time.time()}}, open(T + "/vision.json", "w"))


class Serveur(http.server.BaseHTTPRequestHandler):
    def repondre(self, code, d):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(d).encode())

    def do_GET(self):
        self.repondre(200, FAUX["etat"])

    def do_POST(self):
        a = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FAUX["appels"].append(a)
        self.repondre(FAUX["code"], {"message": {"content": FAUX["bilan"] if "NOTES DE VERSION" in a["messages"][1]["content"] else "Home.xml : la page change"}})

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Serveur)
threading.Thread(target=srv.serve_forever, daemon=True).start()
S.OLLAMA = S.RELAIS = "http://127.0.0.1:%d" % srv.server_port
S.ATTENTE = 0


def config(actif=True, chaines=()):
    json.dump({"skins": [{"id": "skin.essai", "nom": "Essai", "actif": actif, "source": {"type": "depot-kodi", "index": "file://%s/depot/addons.xml" % T,
               "zip": "file://" + T + "/depot/skin.essai-{version}.zip", "ref": "x"},
               "dependances": {"index": "file://%s/depot/addons.xml" % T, "zip": "file://" + T + "/depot/{id}-{version}.zip", "ref": "x"},
               "reference": {"version": "1.0.0", "url": "file://%s/depot/skin.essai-1.0.0.zip" % T, "sha256": S.hashlib.sha256(open(T + "/depot/skin.essai-1.0.0.zip", "rb").read()).hexdigest()},
               "dossier_xml": "xml", "chaines": list(chaines), "versions_box": {"script.dep": "1.0.0"}, "correctifs_dependances": {}},
              {"id": "skin.dormant", "nom": "Dormant", "actif": False, "source": {"type": "github", "depot": "a/b"}}]}, open(T + "/skins.json", "w"))


def essais_archives():
    print("== archives refusées")
    lien = zipfile.ZipInfo("skin.essai/lien")
    lien.external_attr = (stat.S_IFLNK | 0o777) << 16
    for nom, special in (("chemin ..", ("skin.essai/../../dehors.txt", "x")), ("chemin absolu", ("/tmp/dehors.txt", "x")),
                         ("lien symbolique", (lien, "/etc/passwd")), ("barre inverse", ("skin.essai\\..\\x", "x"))):
        p = T + "/mauvais/a.zip"
        faire_zip(p, "skin.essai", "9.0", special=special)
        d = tempfile.mkdtemp(dir=T) + "/x"
        try:
            S.extraire(p, d, "skin.essai")
            ok(nom, False, "accepté")
        except S.Refus:
            ok(nom, not os.path.exists(d))
    faire_zip(p, "skin.essai", "9.0", {"skin.essai/gros": "0" * 5000})
    garde, S.MAX_EXTRAIT = S.MAX_EXTRAIT, 1000
    try:
        S.extraire(p, tempfile.mkdtemp(dir=T) + "/x", "skin.essai")
        ok("archive trop grosse", False)
    except S.Refus:
        ok("archive trop grosse", True)
    S.MAX_EXTRAIT = garde
    for nom, f in (("http refusé", lambda: S.lire_url("http://example.org/", 10)), ("DTD refusée", lambda: S.analyser_xml(b'<!DOCTYPE a [<!ENTITY b "c">]><a/>', "x")),
                   ("version annoncée différente", lambda: S.telecharger("file://" + p, "skin.essai", "8.0", tempfile.mkdtemp(dir=T) + "/x")),
                   ("empreinte différente", lambda: S.telecharger("file://" + p, "skin.essai", "9.0", tempfile.mkdtemp(dir=T) + "/x", "0" * 64))):
        try:
            f()
            ok(nom, False)
        except S.Refus:
            ok(nom, True)


def essais_passage():
    print("== passages")
    skin("1.0.0", "<window/>")
    config()
    faux()
    m, s = passer()
    ok("version de référence : rien à étudier", not m and "déjà étudiée" in s, s)
    ok("skin inactif jamais interrogé", "Dormant : suivi inactif" in s)
    skin("1.0.10", '<window><include>Un</include><x>$SKIN</x><onload>Skin.HasSetting(Neuf)</onload></window>', exige='<import addon="script.dep" version="2.0.0"/><import addon="xbmc.gui" version="5.17.0"/>')
    faire_zip(T + "/depot/script.dep-2.0.0.zip", "script.dep", "2.0.0")
    m, s = passer(appliquer=False)
    ok("--simuler : annonce sans rien écrire", "serait étudiée" in s and not m and not os.path.exists(T + "/etat/skin.essai"), s)
    m, s = passer(envoi=False)
    ok("envoi en échec : pas noté comme annoncé", len(m) == 1 and "retentée demain" in s, s)
    r = T + "/etat/skin.essai/1.0.10/"
    t = open(r + "rapport.txt").read()
    ok("rapport : lecture, réglage, dépendance", "À REPRENDRE" in t and "ajoutés : Neuf" in t and "script.dep : demande 2.0.0, box 1.0.0, À METTRE À JOUR" in t, t)
    man = json.load(open(r + "candidate.json"))
    ok("manifeste : dépendance avec empreinte, candidate prête", len(man["dependances_a_mettre_a_jour"]["script.dep"]["sha256"]) == 64 and man["prete"], man)
    ok("lecture : modèle local seul, réglages de Lingarr, aucun outil", FAUX["appels"] and all(a["model"] == S.MODELE and a["options"]["num_ctx"] == 8192 and "tools" not in a for a in FAUX["appels"]), FAUX["appels"][-1:])
    ok("lecture : plus aucun appel à Claude dans le script", "/usr/bin/claude" not in open(SC + "/skin-suivi.py").read() and "CLAUDE" not in open(SC + "/skin-suivi.py").read())
    ok("lecture : ligne qui cite un fichier inconnu retirée, les autres gardées", "Fantome.xml" not in t and "- Home.xml : mieux" in t and "1 ligne(s) retirée(s)" in t, t[-600:])
    m, s = passer()
    ok("annonce refaite le lendemain, sans nouvelle étude", len(m) == 1 and "déjà étudiée" in s and m[0][0].startswith("Box : "), (m, s))
    m, s = passer()
    ok("une seule annonce par version", not m, m)
    print("== lecture impossible : le rapport automatique suffit, relecture au passage suivant")
    lit = lambda v: open(T + "/etat/skin.essai/%s/rapport.txt" % v).read()
    for i, (nom, reglage) in enumerate((("station occupée", {"etat": {"pret": False, "raison": "GPU occupé"}}), ("modèle en panne (500)", {"code": 500}),
                                        ("réponse hors sujet", {"bilan": "bonjour"}), ("lecture sur la box", {"vision": True}))):
        v = "1.1.%d" % i
        skin(v, "<window><a%d/></window>" % i)
        faux(**reglage)
        n = len(FAUX["appels"])
        m, s = passer()
        ok(nom + " : annonce quand même, rapport sans lecture", len(m) == 1 and "l'étude automatique ci-dessus suffit" in lit(v), s)
        ok(nom + " : modèle appelé seulement si la station est libre", (len(FAUX["appels"]) == n) == (i in (0, 3)), len(FAUX["appels"]) - n)
    faux()
    m, s = passer()
    ok("relecture au passage suivant : rapport complété, pas de nouvelle annonce", not m and "- Home.xml : mieux" in lit("1.1.3") and lit("1.1.3").count("LECTURE PAR LE MODÈLE LOCAL") == 1, s)
    n = len(FAUX["appels"])
    passer()
    ok("relecture faite une seule fois", len(FAUX["appels"]) == n)
    skin("1.1.4", "<window><b/></window>")
    faux(etat={"pret": False, "raison": "GPU occupé"})
    for _ in range(S.LECTURE_JOURS + 1):
        passer()
    ok("relecture abandonnée après %d passages" % S.LECTURE_JOURS, "a_lire" not in json.load(open(T + "/etat/etat.json"))["skin.essai"])
    faux()
    os.makedirs(T + "/coupe/diff")
    open(T + "/coupe/diff/xml__Gros.xml.diff", "w").write("--- a\n+++ b\n" + "".join("-ote%d %s\n" % (k, "x" * 80) for k in range(300)) + "-meme\n+  meme\n" + "".join("+mis%d %s\n" % (k, "y" * 80) for k in range(300)))
    b, lus, laisses = S.morceaux(T + "/coupe")
    ok("écart trop long : coupé, dit, ajouts ET retraits gardés, ligne déplacée ignorée", len(b) == 1 and "(COUPÉ)" in b[0] and "+mis0" in b[0] and "-ote0" in b[0] and "meme" not in b[0] and (lus, laisses) == (1, 0), b[0][:200])
    skin("1.1.5", "<window/>")
    passer(lecture=False)
    ok("anciennes études retirées", len(os.listdir(T + "/etat/skin.essai")) == S.GARDER, os.listdir(T + "/etat/skin.essai"))
    skin("1.2.0", "<window><cassé></window>")
    r3 = [passer(lecture=False)[0] for _ in range(4)]
    ok("XML amont cassé : pas d'étude, panne dite une seule fois au 3e jour", [len(x) for x in r3] == [0, 0, 1, 0] and "en panne" in r3[2][0][0], r3)
    skin("1.3.0", "<window/>")
    ch = T + "/chaine.txt"
    open(ch, "w").write("fantome|fichiers|af3-patchs/patch-fond-noir.py|Absent.xml\n")
    config(chaines=[ch])
    m, _ = passer(lecture=False)
    man = json.load(open(T + "/etat/skin.essai/1.3.0/candidate.json"))
    ok("correctif en échec : candidate déclarée incomplète", not man["prete"] and "0 correctifs sur" in m[0][1], (man, m))
    am, ca = T + "/mq/amont", T + "/mq/cand"
    for d, t in ((am, "<w><!-- natif --></w>"), (ca, "<w><!-- V3-OSD-BAS --><!-- SECOURS:debut --><!-- Commentaire AF3 --></w>")):
        os.makedirs(d + "/xml")
        open(d + "/xml/a.xml", "w").write(t)
    ok("marqueurs maison seuls relevés", S.marqueurs(ca, "xml") == {"V3-OSD-BAS": 1, "SECOURS:debut": 1}, S.marqueurs(ca, "xml"))
    json.dump({"version": "1", "marqueurs": {"V3-OSD-BAS": 1, "DESIGN-TYPO": 1, "V3-SPOT": 1}, "repris_par_amont": {"V3-SPOT": {"si_present": "natif", "raison": "r"}}}, open(T + "/mq.json", "w"))
    q = {"marqueurs": T + "/mq.json", "dossier_xml": "xml"}
    ok("marqueur perdu : signalé, sauf repris par l'amont", S.controler_marqueurs(ca, am, q)[1] == ["DESIGN-TYPO (0 sur 1)"], S.controler_marqueurs(ca, am, q))
    ok("versions comparées en nombres", S.cle("3.8.10") > S.cle("3.8.9"))


def essais_pose():
    print("== pose sur une fausse box")
    b, K = T + "/box", T + "/box/.kodi"
    home = '<window/>'
    skin("2.0.0", home)
    man = {"id": "skin.essai", "version": "2.0.0", "url": "file://%s/depot/skin.essai-2.0.0.zip" % T, "chaines": [], "dossier_xml": "xml", "prete": True, "echecs": [],
           "sha256": S.hashlib.sha256(open(T + "/depot/skin.essai-2.0.0.zip", "rb").read()).hexdigest(),
           "dependances_a_mettre_a_jour": {"script.dep": {"version": "2.0.0", "url": "file://%s/depot/script.dep-2.0.0.zip" % T,
                                                          "sha256": S.hashlib.sha256(open(T + "/depot/script.dep-2.0.0.zip", "rb").read()).hexdigest()}}}
    json.dump(man, open(T + "/m.json", "w"))
    for d, v in (("skin.essai", "1.0.0"), ("script.dep", "1.0.0")):
        os.makedirs(K + "/addons/" + d)
        open(K + "/addons/%s/addon.xml" % d, "w").write('<addon id="%s" version="%s"/>' % (d, v))
    for p in ("userdata/Database", "userdata/profiles/home/addon_data/skin.essai", "userdata/addon_data/script.skinvariables"):
        os.makedirs(K + "/" + p)
    open(K + "/userdata/Database/Addons33.db", "w").write("base")
    reg = K + "/userdata/profiles/home/addon_data/skin.essai/settings.xml"
    open(reg, "w").write("mes réglages")
    open(os.path.dirname(reg) + "/autre.xml", "w").write("avant")
    os.makedirs(T + "/bin")
    os.makedirs(T + "/copie/skin.essai")
    open(T + "/copie/skin.essai/addon.xml", "w").write('<addon version="1.0.0"/>')
    copie = lambda: S.ET.parse(T + "/copie/skin.essai/addon.xml").getroot().get("version")
    # faux systemctl : « start » joue le premier chargement du skin (modifie les réglages, reconstruit les menus)
    outils = {"bin/sync": "exit 0", "bin/hostname": "echo CoreELEC", "bin/pidof": "exit 1", "bin/systemctl": 'echo "$1" >> %s/systemctl\nif [ "$1" = start ]; then echo modifié > %s; : > %s/addons/skin.essai/1080i/script-skinvariables-generator-includes-.xml; fi 2>/dev/null; exit 0' % (T, reg, K),
              "rssh": 'PATH=%s/bin:$PATH exec bash -c "$1"' % T,
              "rpc": """[ -e %s/muet ] && exit 1
case $1 in Player.GetActivePlayers) [ -e %s/film ] && echo '{"result":[{"playerid":1}]}' || echo '{"result":[]}';;
XBMC.GetInfoBooleans) echo '{"result":{"System.IdleTime(120)":true}}';;
GUI.GetProperties) echo "{\\"result\\":{\\"skin\\":{\\"id\\":\\"$(cat %s/skin-charge)\\"}}}";;
Addons.GetAddonDetails) i=$(echo "$2" | sed 's/.*addonid":"\\([^"]*\\).*/\\1/'); v=$(sed 's/.*version="\\([^"]*\\)".*/\\1/' %s/addons/$i/addon.xml); echo "{\\"result\\":{\\"addon\\":{\\"enabled\\":true,\\"version\\":\\"$v\\"}}}";; esac""" % (T, T, T, K)}
    for f, c in outils.items():
        open(T + "/" + f, "w").write("#!/bin/bash\n" + c + "\n")
        os.chmod(T + "/" + f, 0o755)
    open(T + "/skin-charge", "w").write("skin.essai")
    env = dict(os.environ, BOX_RSSH=T + "/rssh", BOX_ST=b, GARDE_KODI_RPC=T + "/rpc", GARDE_KODI_VERROU=T + "/verrou", BOX_ABSENCE_INTERRUPTEUR=T + "/absente", COPIE_LINT=T + "/copie", ATTENTE_TOURS="2", ATTENTE_PAS="0")

    def lancer(*a):
        r = subprocess.run(["bash", SC + "/skin-candidate-box.sh"] + list(a), env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout + r.stderr

    def version(d="skin.essai"):
        return S.ET.parse(K + "/addons/%s/addon.xml" % d).getroot().get("version")
    ancien = lambda: version() == "1.0.0" and version("script.dep") == "1.0.0"
    arrets = lambda: open(T + "/systemctl").read().split() if os.path.exists(T + "/systemctl") else []
    c, s = lancer("--simuler", T + "/m.json")
    ok("--simuler : versions dites, rien d'écrit, Kodi pas arrêté", c == 0 and "skin.essai : 1.0.0 -> 2.0.0" in s and ancien() and not arrets() and len(os.listdir(b)) == 1, s)
    open(T + "/film", "w")
    c, s = lancer("--appliquer", T + "/m.json")
    ok("lecture en cours : refus 75, rien envoyé", c == 75 and ancien() and not arrets() and len(os.listdir(b)) == 1, s)
    os.remove(T + "/film")
    open(T + "/verrou", "w").write("autre")
    c, s = lancer("--appliquer", T + "/m.json")
    ok("verrou d'un autre : refus, verrou laissé", c == 75 and ancien() and open(T + "/verrou").read() == "autre", s)
    os.remove(T + "/verrou")
    open(T + "/skin-charge", "w").write("skin.estuary")
    c, s = lancer("--appliquer", T + "/m.json")
    ok("skin refusé par Kodi : retour automatique, réglages rendus, Kodi relancé", c == 1 and ancien() and arrets()[-1] == "start" and not os.path.exists(T + "/verrou"), s)
    open(T + "/skin-charge", "w").write("skin.essai")
    open(reg, "w").write("mes réglages")
    time.sleep(1.1)                                # une mise de côté par seconde
    c, s = lancer("--appliquer", T + "/m.json")
    ok("pose : nouvelle version, dépendance et copie locale en place, verrou rendu", copie() == "2.0.0" and c == 0 and "menus et widgets reconstruits" in s and version() == "2.0.0" and version("script.dep") == "2.0.0" and "posé. Retour" in s and not os.path.exists(T + "/verrou"), s)
    ts = s.split("--retour ")[-1].split()[0]
    open(os.path.dirname(reg) + "/autre.xml", "w").write("changé après la pose")
    c, s = lancer("--retour", ts)
    autre = open(os.path.dirname(reg) + "/autre.xml").read()
    tar = subprocess.run(["tar", "-xOf", b + "/backup-claude-%s-skin/reglages.tar" % ts, "profiles/home/addon_data/skin.essai/settings.xml"], capture_output=True, text=True).stdout
    ok("--retour : anciennes versions, réglages et copie locale d'avant", copie() == "1.0.0" and c == 0 and ancien() and tar == "mes réglages" and autre == "avant", (s, tar, autre))
    man["dependances_a_mettre_a_jour"]["plugin.video.themoviedb.helper"] = {"version": "9.9.9"}
    json.dump(man, open(T + "/m.json", "w"))
    c, s = lancer("--appliquer", T + "/m.json")
    ok("TMDb Helper exigé : refus", c == 1 and "autre TMDb Helper" in s and ancien(), s)


try:
    essais_archives()
    essais_passage()
    essais_pose()
finally:
    shutil.rmtree(T, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (N, len(KO)))
sys.exit(1 if KO else 0)
