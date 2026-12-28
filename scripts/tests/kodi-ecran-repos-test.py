#!/usr/bin/env python3
"""Essais HERMÉTIQUES de la garde « écran au repos, aucune fenêtre » (fiabilite-20261228) : jamais la vraie box ni les vrais secrets.
Un faux Kodi local répond comme le vrai (fenêtre inconnue = faux, économiseur noir sans fenêtre modale, économiseur Python = une fenêtre modale).
Contrôle aussi que tout fichier de la maison qui demande ReloadSkin passe par la garde. usage : python3 -I kodi-ecran-repos-test.py"""
import glob, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading
ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
GARDE = PILE + "/scripts/kodi-ecran-repos.py"
OK = KO = 0
def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:300] if detail and not cond else ""))


E = {}
class Http(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); m, p = q["method"], q["params"]; E["methodes"].append(m)
        if m == "Player.GetActivePlayers": r = E.get("joueurs", [])
        elif m == "Settings.GetSettingValue": r = {"value": E.get("mode", "screensaver.xbmc.builtin.black")}
        elif E.get("illisible"): r = {}
        else: r = {n: n in E["vrais"] for n in p["booleans"]}
        d = json.dumps({"jsonrpc": "2.0", "id": 1, "result": r}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Http); threading.Thread(target=srv.serve_forever, daemon=True).start()
T = tempfile.mkdtemp(prefix="ecran-repos-"); os.makedirs(T + "/secrets"); open(T + "/secrets/apps.env", "w").write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai\n")
ENV = {"PATH": "/usr/bin:/bin", "MEDIA_STACK_RACINE": T, "KODI_RPC_HOTE": "127.0.0.1:%d" % srv.server_address[1]}
VEILLE, IDLE, MODAL, FERME = "System.ScreenSaverActive", "System.IdleTime(600)", "System.HasActiveModalDialog", "System.HasVisibleModalDialog"
MIRAGE = "screensaver.arctic.mirage"
def f(i): return "Window.IsActive(%d)" % i
def garde(*args, env=None, **etat):
    E.clear(); E.update({"vrais": (), "methodes": []}, **etat)
    r = subprocess.run([sys.executable, "-I", GARDE, *args], capture_output=True, text=True, env=dict(ENV, **(env or {}))); return r.returncode, r.stderr.strip()


print("1. la garde")
for nom, code, args, etat in (
    ("économiseur noir de Kodi, rien d'ouvert (mesuré sur la box) : au repos", 0, (), dict(vrais=(VEILLE,))),
    ("10 min sans appui, rien d'ouvert : au repos", 0, (), dict(vrais=(IDLE,))),
    ("écran utilisé : pas au repos", 1, (), dict()),
    ("lecture en cours : pas au repos, même après 10 min", 1, (), dict(vrais=(IDLE,), joueurs=[{"playerid": 1}])),
    ("boîte modale restée ouverte 10 min : refus", 1, (), dict(vrais=(IDLE, MODAL, FERME, f(10101)))),
    ("boîte en train de se fermer : refus", 1, (), dict(vrais=(IDLE, FERME))),
    ("économiseur noir, boîte modale dessous : refus", 1, (), dict(vrais=(VEILLE, MODAL, f(12000)))),
    ("fenêtre de script NON modale (Window, WindowXML) : refus", 1, (), dict(vrais=(IDLE, f(13004)))),
    ("dernier numéro de fenêtre de script (13099) : refus", 1, (), dict(vrais=(VEILLE, f(13099)))),
    ("économiseur Python seul : au repos (la garde n'est pas toujours fausse)", 0, (), dict(mode=MIRAGE, vrais=(VEILLE, MODAL, FERME, f(13000)))),
    ("économiseur Python + autre script : refus", 1, (), dict(mode=MIRAGE, vrais=(VEILLE, MODAL, f(13000), f(13001)))),
    ("économiseur Python + boîte de Kodi : refus", 1, (), dict(mode=MIRAGE, vrais=(VEILLE, MODAL, f(13000), f(12002)))),
    ("économiseur Python choisi mais pas actif, script ouvert : refus", 1, (), dict(mode=MIRAGE, vrais=(IDLE, MODAL, f(13000)))),
    ("--fenetre : écran réveillé, rien d'ouvert : bon", 0, ("--fenetre",), dict()),
    ("--fenetre : boîte ouverte : refus", 1, ("--fenetre",), dict(vrais=(MODAL,))),
    ("--fenetre : lecture : refus", 1, ("--fenetre",), dict(joueurs=[{"playerid": 1}])),
    ("réponse illisible : 2, jamais « au repos »", 2, (), dict(illisible=True)),
    ("liste des lecteurs illisible : 2", 2, (), dict(joueurs=None)),
    ("option inconnue : 2, Kodi pas interrogé", 2, ("--autre",), dict())):
    c, s = garde(*args, **etat); verif(nom, c == code and bool(s) == bool(code), (c, s))
    verif("   lecture seule", all(m in ("Player.GetActivePlayers", "XBMC.GetInfoBooleans", "Settings.GetSettingValue") for m in E["methodes"]) and (args != ("--autre",) or not E["methodes"]), E["methodes"])
c, s = garde(env={"KODI_RPC_HOTE": "127.0.0.1:1"}); verif("Kodi muet : 2", c == 2, (c, s))
srv.shutdown(); shutil.rmtree(T)

print("2. tous les appelants de ReloadSkin")
# af3-patchs.sh : contrôle à lui (économiseur ou 10 min), à remplacer par la garde commune ; tenu par un autre chantier le 28/12
EN_ATTENTE = {"scripts/af3-patchs.sh"}
GARDES = ("kodi-ecran-repos.py", "HasActiveModalDialog", "fenetre_ouverte")
vus = []
for p in sorted(glob.glob(PILE + "/scripts/**/*", recursive=True) + glob.glob(PILE + "/outils/**/*", recursive=True) + glob.glob(PILE + "/plan/am6b/kit/**/*", recursive=True) + glob.glob(PILE + "/installation/**/*", recursive=True)):
    n = os.path.relpath(p, PILE)
    if not p.endswith((".py", ".sh")) or "/tests/" in n or not os.path.isfile(p): continue
    t = open(p, encoding="utf-8", errors="replace").read()
    if re.search(r"(?m)^[^#\n]*(kodi-send|KSEND|executebuiltin)[^\n]*ReloadSkin", t):
        vus.append(n); verif(n, any(g in t for g in GARDES) or n in EN_ATTENTE, "ReloadSkin sans contrôle de fenêtre")
verif("la recherche trouve bien les appelants connus", len(vus) >= 15 and "plan/am6b/kit/hdmi-garde/hdmi-garde.py" in vus and "scripts/kodi-ecran-noir.py" in vus, vus)
r = subprocess.run([sys.executable, "-I", PILE + "/plan/am6b/kit/hdmi-garde/hdmi-garde.py", "--essai"], capture_output=True, text=True)
verif("hdmi-garde.py --essai (fenêtre ouverte = pas de ReloadSkin)", r.returncode == 0, r.stdout + r.stderr)
print("%d vérifications, %d échec(s)" % (OK + KO, KO)); sys.exit(1 if KO else 0)
