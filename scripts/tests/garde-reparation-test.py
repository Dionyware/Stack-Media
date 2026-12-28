#!/usr/bin/env python3
"""Essais HORS LIGNE du lot M (auto-reparation-20261226) : media-garde-canal.sh (surveillance de tous les conteneurs media-*, « starting »
trop long, conteneurs ignorés, preuve du témoin), scripts/garde/auto-reparation.py (relance bornée, liste blanche, interdits, gardes de
lecture) et scripts/garde/restauration-cause.sh (cause d'un échec de l'essai de restauration remise au journal, reprise par
journal-erreurs-unites.py).
Faux docker / curl / systemctl en tête du PATH, faux lib_commun.py (notifications écrites dans un fichier ; échec simulé par FAUX_NTFY_KO) ;
rien d'envoyé, aucun vrai conteneur, aucune requête réseau hors du faux serveur « prêt » de l'essai (127.0.0.1, port libre)."""
import http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(ICI, ".."))
GARDE = os.path.join(SCRIPTS, "media-garde-canal.sh")
REPA = os.path.join(SCRIPTS, "garde", "auto-reparation.py")
CAUSE = os.path.join(SCRIPTS, "garde", "restauration-cause.sh")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else "  [%s]" % str(detail)[:600]))
    OK, KO = OK + bool(cond), KO + (not cond)


TMP = tempfile.mkdtemp(prefix="garde-reparation-test-")
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)
PILE = os.path.join(TMP, "pile")
os.makedirs(os.path.join(PILE, "scripts"))
NOTIFS = os.path.join(PILE, "scripts", "notifs.jsonl")
SCEN = os.path.join(TMP, "docker.json")


def ecrire(chemin, texte, mode=0o755):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)


ecrire(os.path.join(BIN, "docker"), r'''#!/usr/bin/python3 -I
import json, os, sys
a = sys.argv[1:]
if os.environ.get("FAUX_DOCKER_PANNE"):
    sys.exit(1)
S = os.environ["FAUX_DOCKER"]
d = json.load(open(S))
open(S + ".log", "a").write(" ".join(a) + "\n")
if a[0] == "ps":
    print("\n".join(sorted(d)))
    sys.exit(0)
if a[0] == "inspect":
    i = a.index("--format") if "--format" in a else a.index("-f")
    fmt, noms, rc = a[i + 1], a[i + 2:], 0
    for n in noms:
        if n not in d:
            sys.stderr.write("Error: No such object: %s\n" % n); rc = 1; continue
        c = d[n]
        if ".State.Running" in fmt:                     # autonomie-locale-20261228 : heure de lancement (code périmé)
            print("%s %s" % ("true" if c["statut"] == "running" else "false", c.get("depuis", "2026-12-26T10:00:00.123456789Z")))
        elif "{{.Name}}" in fmt:
            print("/%s|%s|%s" % (n, c["statut"], c["sante"]))
        elif "StartedAt" in fmt:
            print("%s/%s|%s" % (c["statut"], c["sante"], c.get("depuis", "2026-12-26T10:00:00.123456789Z")))
        else:
            print("%s/%s" % (c["statut"], c["sante"]))
    sys.exit(rc)
if a[0] == "restart":
    rc = int(os.environ.get("FAUX_RESTART_RC", "0"))
    if rc == 0:
        d[a[-1]]["sante"] = "starting"
        json.dump(d, open(S, "w"))
    sys.exit(rc)
sys.exit(2)
''')
ecrire(os.path.join(BIN, "curl"), r'''#!/bin/bash
# audits-20261227 : sondes « prêt » -> faux serveur local de l'essai. Remarques : seul ce serveur (FAUX_PRET_BASE) est joint ; toute autre
# sonde « prêt » (la vraie porte par défaut, 127.0.0.1:8480/__porte/pret ; le port 9) n'atteint jamais le réseau, même lancé à la main hors
# espace réseau privé : « injoignable » simulé (code 000, comme curl -w sans connexion).
for x in "$@"; do [[ -n ${FAUX_PRET_BASE:-} && $x == "$FAUX_PRET_BASE"/* ]] && exec /usr/bin/curl "$@"; done
for x in "$@"; do [[ $x == http*://*/pret ]] && { printf 000; exit 7; }; done
for x in "$@"; do [[ $x == */v1/health ]] && { [[ -n ${FAUX_NTFY_MORT:-} ]] && exit 7; echo '{"healthy":true}'; exit 0; }; done
cfg=$(cat); echo "PING ${cfg} DATA ${@: -1}" >> "$FAUX_PINGS"
''')
ecrire(os.path.join(BIN, "systemctl"), '''#!/bin/bash
if [[ -n ${FAUX_SYSTEMD:-} ]]; then                     # autonomie-locale-20261228 : « show » lit FAUX_SYSTEMD/<unité>, le reste est noté
  [[ $1 == show ]] && { cat "$FAUX_SYSTEMD/$3" 2>/dev/null; exit 0; }
  echo "$*" >> "$FAUX_SYSTEMD/appels"; exit 0
fi
[[ -n ${FAUX_STACK_KO:-} ]] && exit 0
exit 1
''')
ecrire(os.path.join(PILE, "scripts", "lib_commun.py"), r'''import json, os, sys
n = int(os.environ.get("FAUX_NTFY_KO", "0"))          # reprise-20261227 : les n premiers envois échouent (ntfy qui redémarre)
c = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ntfy-essais")
k = int(open(c).read()) if os.path.exists(c) else 0
open(c, "w").write(str(k + 1))
if k < n:
    sys.exit(1)
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "notifs.jsonl"), "a").write(json.dumps({"args": sys.argv[1:], "texte": sys.stdin.read()}) + "\n")
''', 0o644)


def scenario(**c):
    d = {n: {"statut": v[0], "sante": v[1], **({"depuis": v[2]} if len(v) > 2 else {})} for n, v in c.items()}
    json.dump(d, open(SCEN, "w"))


def notifs():
    try:
        return [json.loads(l) for l in open(NOTIFS)]
    except OSError:
        return []


def raz_journaux():
    for f in (NOTIFS, SCEN + ".log", os.path.join(TMP, "pings.log"), os.path.join(PILE, "scripts", "ntfy-essais")):
        if os.path.exists(f):
            os.remove(f)


def restarts():
    try:
        return [l.split()[-1] for l in open(SCEN + ".log") if l.startswith("restart")]
    except OSError:
        return []


ENV = {"PATH": BIN + ":/usr/bin:/bin", "LC_ALL": "C.UTF-8", "FAUX_DOCKER": SCEN, "FAUX_PINGS": os.path.join(TMP, "pings.log")}

# ================================================================================================================ 1. media-garde-canal.sh
ETAT_G = os.path.join(TMP, "etat-garde")
CONF_G = os.path.join(TMP, "garde-canal.env")
ecrire(CONF_G, "GARDE_PING_URL=http://127.0.0.1:9/temoin-essai\n", 0o600)
CLES = ["media-ntfy", "media-demandes", "media-porte", "media-radarr", "media-sonarr", "media-decypharr", "media-samba"]


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000000000Z", time.gmtime(t))


# audits-20261227 : faux serveurs « prêt » (porte et trailers) sur 127.0.0.1, code rendu réglable par l'essai
PRET_CODES = {"/porte/pret": 200, "/trailers/pret": 200}


class FauxPret(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        c = PRET_CODES.get(self.path, 404)
        self.send_response(c)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


SRV_PRET = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxPret)
threading.Thread(target=SRV_PRET.serve_forever, daemon=True).start()
B_PRET = "http://127.0.0.1:%d" % SRV_PRET.server_address[1]
GARDE_PRET = "media-porte=%s/porte/pret media-trailers=%s/trailers/pret" % (B_PRET, B_PRET)
ENV["FAUX_PRET_BASE"] = B_PRET   # audits-20261227 (remarques) : seule adresse « prêt » que le faux curl laisse joindre


def garde(mode="--appliquer", maintenant=None, **env):
    env.setdefault("GARDE_PRET", GARDE_PRET)
    e = dict(ENV, GARDE_ESSAI_BIN=BIN, GARDE_ETAT=ETAT_G, GARDE_CONF=CONF_G, GARDE_PILE=PILE, **env)
    if maintenant:
        e["GARDE_MAINTENANT"] = str(int(maintenant))
    r = subprocess.run(["/bin/bash", GARDE, mode], capture_output=True, text=True, env=e, timeout=60)
    return r.returncode, r.stdout + r.stderr


def pings():
    try:
        return open(os.path.join(TMP, "pings.log")).read()
    except OSError:
        return ""


T = time.time()
sains = {c: ("running", "healthy") for c in CLES}
scenario(**sains, **{"media-stream": ("running", "healthy"), "media-diun": ("running", "aucun")})
raz_journaux()
rc, out = garde(maintenant=T)
verifier("garde-canal : tout sain -> code 0, ping « ok » du témoin", rc == 0 and "temoin-essai\"" in pings() and "/fail" not in pings(), out)

# conteneur hors CLES « unhealthy » : vu (avant le lot : ignoré), alerte ntfy au 2e passage, le témoin garde son ping « ok »
scenario(**sains, **{"media-trailers": ("running", "unhealthy")})
raz_journaux()
rc1, out1 = garde(maintenant=T)
rc2, out2 = garde(maintenant=T + 300)
n = notifs()
verifier("garde-canal : media-trailers (hors clés) unhealthy est vu", "media-trailers:running/unhealthy" in out1, out1)
verifier("garde-canal : 1er passage sans alerte, 2e passage en échec avec alerte ntfy", rc1 == 0 and rc2 == 1 and len(n) == 1
         and "media-trailers" in n[0]["texte"] and n[0]["args"][1] == "Problème : conteneur en panne", (rc1, rc2, n, out2))
verifier("garde-canal : panne hors clés -> le témoin externe reçoit « ok », jamais « /fail »", "/fail" not in pings() and pings().count("temoin-essai\"") == 2, pings())
rc3, out3 = garde(maintenant=T + 600)
verifier("garde-canal : 3e passage, même panne -> pas de 2e alerte", rc3 == 1 and len(notifs()) == 1, notifs())
# une AUTRE panne s'ajoute pendant l'incident -> nouvelle alerte
scenario(**sains, **{"media-trailers": ("running", "unhealthy"), "media-ombi": ("exited", "unhealthy")})
rc4, out4 = garde(maintenant=T + 900)
verifier("garde-canal : nouvelle panne pendant l'incident -> nouvelle alerte", rc4 == 1 and len(notifs()) == 2 and "media-ombi" in notifs()[1]["texte"], (notifs(), out4))
scenario(**sains)
rc5, out5 = garde(maintenant=T + 1200)
verifier("garde-canal : retour -> « Revenu » une fois", rc5 == 0 and len(notifs()) == 3 and notifs()[2]["args"][1].startswith("Revenu"), notifs())

# « starting » depuis plus de 10 min (clé) : panne ; depuis 3 min : normal
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
scenario(**dict(sains, **{"media-radarr": ("running", "starting", iso(T - 15 * 60))}))
rc, out = garde(maintenant=T)
verifier("garde-canal : media-radarr « starting » depuis 15 min = panne (avant : accepté sans fin)", "media-radarr:running/starting-depuis-15min" in out, out)
rc, out = garde(maintenant=T + 300)
verifier("garde-canal : panne d'un conteneur CLÉ -> « /fail » au témoin", rc == 1 and "/fail" in pings(), pings())
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
scenario(**dict(sains, **{"media-radarr": ("running", "starting", iso(T - 3 * 60))}))
rc, out = garde(maintenant=T)
verifier("garde-canal : « starting » depuis 3 min = normal", rc == 0 and "pannes : rien" in out, out)
# conteneur clé absent (docker ne le connaît pas)
s = dict(sains); s.pop("media-samba")
scenario(**s)
rc, out = garde(maintenant=T)
verifier("garde-canal : conteneur clé absent = panne", "media-samba:absent/absent" in out, out)
# simulation : rien écrit, rien envoyé
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
scenario(**sains, **{"media-trailers": ("running", "unhealthy")})
rc, out = garde("--simuler", maintenant=T)
verifier("garde-canal --simuler : n'écrit rien, n'envoie rien", rc == 0 and not os.path.exists(ETAT_G) and not notifs() and not pings()
         and "hors conteneurs clés" in out, out)

# reprise-20261227 : conteneur arrêté exprès (GARDE_IGNORER) -> pas d'alerte ; une clé n'est jamais ignorée
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
ecrire(CONF_G, "GARDE_PING_URL=http://127.0.0.1:9/temoin-essai\nGARDE_IGNORER=media-diun media-samba\n", 0o600)
s = dict(sains); s["media-samba"] = ("exited", "unhealthy")
scenario(**s, **{"media-diun": ("exited", "aucun")})
rc, out = garde(maintenant=T)
verifier("garde-canal : GARDE_IGNORER -> media-diun arrêté exprès sans alerte, media-samba (clé) toujours vu",
         "media-diun" not in out and "media-samba:exited/unhealthy" in out, out)
ecrire(CONF_G, "GARDE_PING_URL=http://127.0.0.1:9/temoin-essai\n", 0o600)
# preuve du témoin au niveau notice : une fois par jour, sans l'adresse
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
scenario(**sains)
rc1, out1 = garde(maintenant=T)
rc2, out2 = garde(maintenant=T + 300)
rc3, out3 = garde(maintenant=T + 86400 + 600)
verifier("garde-canal : « <5>témoin : signal reçu » au 1er passage, pas au suivant, de nouveau le lendemain, sans l'adresse",
         "<5>témoin : signal « ok » reçu" in out1 and "témoin" not in out2 and "<5>témoin" in out3 and "127.0.0.1:9" not in out1 + out3,
         (out1, out2, out3))

# audits-20261227 : sondes de préparation (/__porte/pret, /pret de trailers) lues en plus de l'état Docker
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
scenario(**sains, **{"media-trailers": ("running", "healthy")})
rc, out = garde(maintenant=T)
verifier("garde-canal : porte et trailers prêts (200) -> rien", rc == 0 and "pannes : rien" in out, out)
PRET_CODES["/porte/pret"] = 503
rc1, out1 = garde(maintenant=T)
rc2, out2 = garde(maintenant=T + 300)
n = notifs()
verifier("garde-canal : /__porte/pret en 503 vu (Docker « healthy »), 1er passage sans alerte", rc1 == 0 and "media-porte:pas-prêt-503" in out1, out1)
verifier("garde-canal : « pas prêt » au 2e passage -> alerte ntfy, témoin « ok » (pas une panne de clé)",
         rc2 == 1 and len(n) == 1 and "pas-prêt-503" in n[0]["texte"] and "/fail" not in pings(), (rc2, n, pings(), out2))
PRET_CODES["/porte/pret"] = 200
rc3, out3 = garde(maintenant=T + 600)
verifier("garde-canal : porte de nouveau prête -> « Revenu »", rc3 == 0 and len(notifs()) == 2 and notifs()[1]["args"][1].startswith("Revenu"), (notifs(), out3))
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
rc, out = garde(maintenant=T, GARDE_PRET="media-porte=%s/porte/pret media-trailers=http://127.0.0.1:9/pret" % B_PRET)
verifier("garde-canal : /pret de trailers injoignable -> « pas-prêt-000 »", "media-trailers:pas-prêt-000" in out, out)
scenario(**sains, **{"media-trailers": ("running", "unhealthy")})
rc, out = garde(maintenant=T, GARDE_PRET="media-porte=%s/porte/pret media-trailers=http://127.0.0.1:9/pret" % B_PRET)
verifier("garde-canal : trailers déjà « unhealthy » -> pas de sonde « prêt » en plus", "media-trailers:running/unhealthy" in out and "pas-prêt" not in out, out)
scenario(**sains)
rc, out = garde(maintenant=T, GARDE_PRET="media-porte=%s/porte/pret media-trailers=http://127.0.0.1:9/pret" % B_PRET)
verifier("garde-canal : trailers absent du projet (hors clés) -> pas de sonde « prêt »", rc == 0 and "pannes : rien" in out, out)
ecrire(CONF_G, "GARDE_PING_URL=http://127.0.0.1:9/temoin-essai\nGARDE_IGNORER=media-trailers\n", 0o600)
scenario(**sains, **{"media-trailers": ("running", "healthy")})
rc, out = garde("--simuler", maintenant=T, GARDE_PRET="media-porte=%s/porte/pret media-trailers=http://127.0.0.1:9/pret" % B_PRET)
verifier("garde-canal : trailers ignoré (GARDE_IGNORER) -> sa sonde « prêt » n'est pas lue", "pas-prêt" not in out, out)
ecrire(CONF_G, "GARDE_PING_URL=http://127.0.0.1:9/temoin-essai\n", 0o600)
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()
# audits-20261227 (reprise après contre-vérification) : sondes par défaut (sans GARDE_PRET) = la porte seule ; /pret de trailers (503 dès
# 3 échecs de contenu, sans délai d'oubli) ne doit plus donner de fausse panne. Le faux curl rend 8480/8485 injoignables (audits-20261227, remarques : aucune requête vers la vraie porte) : seule la porte doit apparaître.
scenario(**sains, **{"media-trailers": ("running", "healthy")})
rc, out = garde("--simuler", maintenant=T, GARDE_PRET="")
verifier("garde-canal : sondes par défaut = /__porte/pret seule, trailers jamais lu", "media-porte:pas-prêt-000" in out and "media-trailers" not in out, out)
# audits-20261227 (remarques) : un serveur qui répondrait 200 à /__porte/pret (la vraie porte, essai lancé à la main sur la station) n'est
# jamais joint par le faux curl : la vérification ci-dessus ne dépend plus d'un espace réseau privé.
SRV_AUTRE = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("Tout200", (FauxPret,), {"do_GET": lambda self: (self.send_response(200), self.end_headers())}))
threading.Thread(target=SRV_AUTRE.serve_forever, daemon=True).start()
r = subprocess.run([os.path.join(BIN, "curl"), "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "5",
                    "http://127.0.0.1:%d/__porte/pret" % SRV_AUTRE.server_address[1]], capture_output=True, text=True, env=dict(ENV), timeout=30)
verifier("faux curl : une porte « prête » hors du faux serveur de l'essai n'est pas jointe (000, aucune requête)", r.stdout == "000" and r.returncode != 0, (r.returncode, r.stdout, r.stderr))
SRV_AUTRE.shutdown()
src_g = open(GARDE).read()
unite = open(os.path.join(SCRIPTS, "media-garde-canal.service")).read()
mt = [int(x) for x in re.findall(r"--max-time (\d+)", src_g)]
essais_t = int(re.search(r"--retry (\d+)", src_g).group(1)) + 1
to = max(int(x) for x in re.findall(r"timeout (\d+) python3", src_g))
pire = mt[0] + mt[1] + (mt[2] * essais_t + sum(range(1, essais_t))) + to   # ntfy, sonde porte, témoin (+ attentes de --retry), alerte ntfy
ts = int(re.search(r"^TimeoutStartSec=(\d+)$", unite, re.M).group(1))
verifier("garde-canal : TimeoutStartSec (%d s) couvre le pire passage (%d s) avec 30 s de marge pour docker" % (ts, pire),
         mt[:3] == [8, 5, 15] and ts >= pire + 30, (mt, essais_t, to, ts))
shutil.rmtree(ETAT_G, ignore_errors=True)
raz_journaux()

# ================================================================================================================ 2. auto-reparation.py
ETAT_R = os.path.join(TMP, "etat-repa")
CONF_R = os.path.join(TMP, "auto-reparation.json")
HLS = os.path.join(TMP, "hls")
os.makedirs(HLS)
VISION = os.path.join(TMP, "visionnage.json")
VERROU_R = os.path.join(TMP, "restauration.lock")
CONF_DEPOT = os.path.join(SCRIPTS, "..", "config", "garde", "auto-reparation.json")


def conf(**c):
    base = {"mode": "actif"}
    base.update(c)
    json.dump(base, open(CONF_R, "w"))


def repa(t, mode="--appliquer", config=None, **env):
    a = [sys.executable, "-I", REPA, mode, "--pile", PILE, "--config", config or CONF_R, "--etat", ETAT_R, "--hls", HLS,
         "--vision", VISION, "--verrou-restauration", VERROU_R, "--maintenant", str(t), "--pause-ntfy", "0.05"]
    r = subprocess.run(a, capture_output=True, text=True, env=dict(ENV, **env), timeout=120)
    return r.returncode, r.stdout + r.stderr


def raz_repa():
    shutil.rmtree(ETAT_R, ignore_errors=True)
    raz_journaux()
    for f in (os.path.join(PILE, "KODI-VERROU"), VISION):
        if os.path.exists(f):
            os.remove(f)
    for d in os.listdir(HLS):
        shutil.rmtree(os.path.join(HLS, d))


def malade(nom):
    d = json.load(open(SCEN)); d[nom]["sante"] = "unhealthy"; json.dump(d, open(SCEN, "w"))


base = {"media-radarr": ("running", "healthy"), "media-decypharr": ("running", "healthy"), "media-demandes": ("running", "healthy")}

# 2a. réglages du dépôt : liste blanche du lot, mode simulation ; réglages absents -> défauts identiques, simulation
cd = json.load(open(CONF_DEPOT))
# autonomie-locale-20261228 : le mode est un choix de jmorin (« actif » depuis le 27/12) : l'essai ne le fige plus, il contrôle la liste
CONF_SIM = os.path.join(TMP, "depot-simulation.json")
json.dump(dict(cd, mode="simulation"), open(CONF_SIM, "w"))
verifier("réglages du dépôt : mode connu, liste blanche trailers/porte/mobile-flux/homepage/ntfy",
         cd["mode"] in ("simulation", "actif") and sorted(cd["conteneurs_autorises"]) == ["media-homepage", "media-mobile-flux", "media-ntfy", "media-porte",
                                                                              "media-trailers"], cd)
raz_repa()
scenario(**base, **{"media-trailers": ("running", "unhealthy")})
for k in range(5):
    rc, out = repa(T + k * 180, config=os.path.join(TMP, "absent.json"))
verifier("auto-réparation : réglages absents -> mode simulation, aucune relance", rc == 0 and not restarts() and "[simulation] relancerait media-trailers" in out
         and "illisible" in out and "<5>[simulation]" in out, out)
acts = [json.loads(l) for l in open(os.path.join(ETAT_R, "actions.jsonl"))]
verifier("auto-réparation : la relance simulée est journalisée (actions.jsonl)", any(a["action"] == "relance-simulee" and a["conteneur"] == "media-trailers"
                                                                                     for a in acts), acts)
raz_repa()
scenario(**base, **{"media-trailers": ("running", "unhealthy")})
for k in range(5):
    rc, out = repa(T + k * 180, config=CONF_SIM)
verifier("auto-réparation : réglages du dépôt en simulation -> simulation, aucune relance, aucune notification", not restarts() and not notifs()
         and "[simulation] relancerait media-trailers" in out, out)
ecrire(CONF_R, "[1, 2]", 0o644)
rc, out = repa(T, config=CONF_R)
verifier("auto-réparation : réglages qui ne sont pas un objet -> défauts, simulation, code 0", rc == 0 and "objet JSON attendu" in out, out)

# 2b. mode actif : 3 passages en 6 min -> attente ; 4e passage à 11 min -> relance, notifiée ; puis starting -> rien ; healthy -> « Revenu »
raz_repa()
conf()
scenario(**base, **{"media-trailers": ("running", "unhealthy")})
for k in range(3):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : 3 passages en 6 min -> pas encore de relance (10 min au moins)", not restarts() and "on attend" in out, out)
rc, out = repa(T + 660)
verifier("auto-réparation : 11 min et 4 passages -> une relance de media-trailers, écrite en <4>", restarts() == ["media-trailers"]
         and "<4>media-trailers relancé automatiquement" in out, (restarts(), out))
verifier("auto-réparation : relance notifiée", [n["args"][1] for n in notifs()] == ["Relance automatique : media-trailers"], notifs())
rc, out = repa(T + 840)
verifier("auto-réparation : « starting » juste après la relance -> rien", len(notifs()) == 1 and restarts() == ["media-trailers"], out)
d = json.load(open(SCEN)); d["media-trailers"]["sante"] = "healthy"; json.dump(d, open(SCEN, "w"))
rc, out = repa(T + 1020)
verifier("auto-réparation : de nouveau sain -> « Revenu : media-trailers en service »", notifs()[-1]["args"][1] == "Revenu : media-trailers en service", notifs())

# 2c. limites : retombe malade -> 1 par heure (une seule notification de limite), puis 3 par jour
malade("media-trailers")
for k in range(5):
    rc, out = repa(T + 1200 + k * 180)
nl = [n for n in notifs() if "toujours en panne" in n["args"][1]]
verifier("auto-réparation : 2e relance dans l'heure refusée, une seule notification de limite", restarts() == ["media-trailers"] and len(nl) == 1,
         (restarts(), notifs()))
t = T + 1200 + 5 * 180                   # passages toutes les 3 min (sans trou : les contrôles restent « de suite ») jusqu'à l'heure passée
while t <= T + 660 + 3700 + 180:
    rc, out = repa(t)
    t += 180
verifier("auto-réparation : après une heure, nouvelle relance permise", restarts() == ["media-trailers"] * 2, (restarts(), out))
for h in (2, 3, 4):
    malade("media-trailers")
    for k in range(5):
        repa(T + 660 + h * 3700 + k * 180)
verifier("auto-réparation : au plus 3 relances sur 24 h", restarts() == ["media-trailers"] * 3, restarts())

# 2d. jamais : *arr, prowlarr, samba, decypharr, byparr, stream (même inscrits dans la liste), ni un conteneur hors liste
raz_repa()
interdits = ["media-radarr", "media-sonarr", "media-prowlarr", "media-bazarr", "media-samba", "media-decypharr", "media-byparr", "media-stream"]
conf(conteneurs_autorises=interdits + ["media-trailers"], passages_malade=1, duree_malade_min=0, relances_par_heure=9, relances_par_jour=9)
scenario(**{n: ("running", "unhealthy") for n in interdits + ["media-demandes", "media-trailers"]})
for k in range(8):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : *arr, prowlarr, samba, decypharr, byparr, stream jamais relancés ; demandes hors liste jamais relancé",
         set(restarts()) == {"media-trailers"}, (restarts(), out))
verifier("auto-réparation : réglages plus lâches ignorés (10 min, 2 passages au moins, 1 par heure au plus)",
         len(restarts()) == 1 and "jamais relancé automatiquement" in out and "hors de la liste" in out, (restarts(), out))
acts = [json.loads(l) for l in open(os.path.join(ETAT_R, "actions.jsonl"))]
verifier("auto-réparation : chaque interdit journalisé une fois (« alerte-seulement »)",
         sorted(a["conteneur"] for a in acts if a["action"] == "alerte-seulement") == sorted(interdits), acts)

# 2e. contrôles « de suite » : un trou de plus de 15 min entre deux passages fait recompter
raz_repa()
conf()
scenario(**{"media-homepage": ("running", "unhealthy")})
repa(T)
repa(T + 180)
rc, out = repa(T + 180 + 3600)
rc, out = repa(T + 180 + 3600 + 180)
verifier("auto-réparation : trou d'une heure entre deux passages -> on recompte (pas de relance au 4e passage)", not restarts() and "2 contrôles de suite" in out,
         (restarts(), out))

# 2f. gardes de lecture : KODI-VERROU, lecture sur la box (fraîche / périmée), « Regarder ici » ; essai de restauration
raz_repa()
conf()
scenario(**{"media-mobile-flux": ("running", "unhealthy"), "media-porte": ("running", "unhealthy"), "media-trailers": ("running", "unhealthy")})
ecrire(os.path.join(PILE, "KODI-VERROU"), "kodi-appliquer pid 1 essai\n", 0o644)
for k in range(5):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : KODI-VERROU -> mobile-flux et porte différés, trailers relancé", restarts() == ["media-trailers"]
         and "media-mobile-flux" in out and "relance différée (KODI-VERROU posé)" in out, (restarts(), out))
# correctif 28/12 : DEMANDES-VERROU (pose de la page) -> porte différée, trailers relancé
raz_repa()
scenario(**{"media-porte": ("running", "unhealthy"), "media-trailers": ("running", "unhealthy")})
ecrire(os.path.join(PILE, "DEMANDES-VERROU"), "pid 1\nessai\n", 0o644)
for k in range(5):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : DEMANDES-VERROU -> porte différée, trailers relancé", restarts() == ["media-trailers"]
         and "DEMANDES-VERROU posé" in out, (restarts(), out))
os.unlink(os.path.join(PILE, "DEMANDES-VERROU"))
raz_repa()
scenario(**{"media-mobile-flux": ("running", "unhealthy")})
json.dump({"lecture": {"en_cours": True, "pause": True, "maj": int(T), "box": "allumée"}}, open(VISION, "w"))
for k in range(5):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : lecture (en pause) sur la box -> pas de relance de media-mobile-flux", not restarts() and "lecture en cours sur la box" in out, out)
json.dump({"lecture": {"en_cours": True, "pause": False, "maj": int(T - 5 * 3600), "box": "allumée"}}, open(VISION, "w"))
rc, out = repa(T + 5 * 180)
verifier("auto-réparation : état de lecture périmé (5 h) -> relance permise", restarts() == ["media-mobile-flux"], (restarts(), out))
raz_repa()
scenario(**{"media-mobile-flux": ("running", "unhealthy")})
open(VISION, "w").write("{abîmé")
for k in range(5):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : état de visionnage illisible -> prudence, pas de relance", not restarts() and "illisible (prudence)" in out, out)
raz_repa()
scenario(**{"media-porte": ("running", "unhealthy")})
os.makedirs(os.path.join(HLS, "abc123"))
for k in range(8):                       # le flux écrit des segments -> mtime du dossier HLS suit chaque passage
    os.utime(os.path.join(HLS, "abc123"), (T + k * 180 - 30, T + k * 180 - 30))
    rc, out = repa(T + k * 180)
verifier("auto-réparation : « Regarder ici » actif -> pas de relance de media-porte", not restarts() and "Regarder ici" in out, out)
rc, out = repa(T + 8 * 180 + 700)        # plus aucun segment depuis 11 min et plus : la lecture est finie
verifier("auto-réparation : « Regarder ici » fini (dossier HLS figé depuis 11 min) -> relance", restarts() == ["media-porte"], (restarts(), out))
raz_repa()
conf(conteneurs_lecture=[])
scenario(**{"media-mobile-flux": ("running", "unhealthy")})
ecrire(os.path.join(PILE, "KODI-VERROU"), "x pid 1\n", 0o644)
for k in range(5):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : mobile-flux protégé même si la configuration vide « conteneurs_lecture »", not restarts() and "KODI-VERROU" in out, out)
raz_repa()
conf()
scenario(**{"media-trailers": ("running", "unhealthy")})
import fcntl
fd = os.open(VERROU_R, os.O_CREAT | os.O_RDWR, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
for k in range(5):
    rc, out = repa(T + k * 180)
verifier("auto-réparation : essai de restauration en cours -> aucune relance", not restarts() and "essai de restauration en cours" in out, out)
fcntl.flock(fd, fcntl.LOCK_UN)
os.close(fd)
rc, out = repa(T + 5 * 180)
verifier("auto-réparation : verrou de l'essai rendu -> relance", restarts() == ["media-trailers"], (restarts(), out))

# 2g. media-ntfy : notification réessayée le temps que ntfy redémarre ; échec final écrit au journal
raz_repa()
scenario(**{"media-ntfy": ("running", "unhealthy")})
for k in range(5):
    rc, out = repa(T + k * 180, FAUX_NTFY_KO="2")
verifier("auto-réparation : media-ntfy relancé, notification envoyée au 3e essai", restarts() == ["media-ntfy"]
         and [n["args"][1] for n in notifs()] == ["Relance automatique : media-ntfy"], (restarts(), notifs(), out))
raz_repa()
scenario(**{"media-homepage": ("running", "unhealthy")})
for k in range(5):
    rc, out = repa(T + k * 180, FAUX_NTFY_KO="9")
verifier("auto-réparation : notification impossible -> ligne <4> au journal, code 0", rc == 0 and restarts() == ["media-homepage"]
         and "<4>notification impossible : Relance automatique : media-homepage" in out, out)

# 2h. relance en échec -> notification « impossible » ; docker en panne -> pas d'erreur
raz_repa()
scenario(**{"media-porte": ("running", "unhealthy")})
for k in range(5):
    rc, out = repa(T + k * 180, FAUX_RESTART_RC="1")
verifier("auto-réparation : relance en échec notifiée", any("impossible" in n["args"][1] for n in notifs()) and rc == 0, (notifs(), out))
rc, out = repa(T, FAUX_DOCKER_PANNE="1")
verifier("auto-réparation : docker ne répond pas -> message, code 0", rc == 0 and "docker ne répond pas" in out, out)

# 2i. --simuler : rien écrit, rien relancé, rien envoyé ; --retour : met de côté
raz_repa()
conf()
scenario(**{"media-trailers": ("running", "unhealthy")})
rc, out = repa(T, "--simuler")
verifier("auto-réparation --simuler : n'écrit rien, ne relance rien", rc == 0 and not os.path.exists(ETAT_R) and not restarts() and not notifs(), out)
repa(T)
rc, out = repa(T, "--retour")
verifier("auto-réparation --retour : état mis de côté (copie datée)", rc == 0 and not os.path.exists(os.path.join(ETAT_R, "reparation.json"))
         and any(f.startswith("reparation.json.retour-") for f in os.listdir(ETAT_R)), out)
verifier("auto-réparation : aucune trace du montage AllDebrid (hors lot)", "montage" not in open(REPA, encoding="utf-8").read().split('"""', 2)[2], "")

# ================================================================================================================ 3. cause de l'échec de l'essai
RAP = os.path.join(TMP, "rapports")
r1 = os.path.join(RAP, "20261223-055009")
ecrire(os.path.join(r1, "rapport.txt"), """[05:50:09 +0s] 1/8 pile réelle : 19 conteneurs relevés (Id, heure de démarrage)
[05:52:03 +114s] 7/8 comparaison pile réelle / copie restaurée
mesure                                              pile réelle copie restaurée  verdict
bazarr.movies                                              1075           1075  =
prowlarr.indexer                                              3 HTTP TimeoutEr  KO (ne répond pas)
1 point(s) KO
radarr.apikey=abc123def                                       1              2  KO (écart)
cleanuparr.queue                                              4              5  KO (écart)
[05:53:11 +182s] VERDICT : ÉCARTS (voir ci-dessus) ; durée totale 182 s ; rapport /var/lib/media-restauration-essai/20261223-055009/rapport.txt
""", 0o600)


def cause(**env):
    e = dict(ENV, ESSAI_RAPPORTS=RAP, **env)
    r = subprocess.run(["/bin/bash", CAUSE], capture_output=True, text=True, env=e, timeout=30)
    return r.returncode, r.stdout, r.stderr


m = os.stat(os.path.join(r1, "rapport.txt")).st_mtime
rc, so, se = cause(SERVICE_RESULT="exit-code", EXIT_STATUS="1", RESTAU_MAINTENANT=str(int(m) + 60))
L = se.strip().splitlines()
verifier("cause : au plus 3 lignes, sur la sortie d'erreur seulement", rc == 0 and so == "" and 1 <= len(L) <= 3, (so, se))
verifier("cause : le point KO (prowlarr.indexer TimeoutError) et le verdict", "prowlarr.indexer" in se and "TimeoutEr" in se and "VERDICT : ÉCARTS" in L[-1]
         and "20261223-055009" in L[-1], se)
verifier("cause : « N point(s) KO » sauté, clé masquée", "1 point(s) KO" not in se and "abc123def" not in se, se)
rc, so, se = cause(SERVICE_RESULT="success", RESTAU_MAINTENANT=str(int(m) + 60))
verifier("cause : unité réussie -> rien", rc == 0 and se == "" and so == "", se)
rc, so, se = cause(SERVICE_RESULT="exit-code", EXIT_STATUS="1", RESTAU_MAINTENANT=str(int(m) + 3 * 3600))
verifier("cause : pas de rapport récent -> échec « avant tout rapport »", "avant tout rapport" in se, se)
# reprise par journal-erreurs-unites.py : les 3 dernières lignes d'erreur avant « Failed with result »
spec = importlib.util.spec_from_file_location("jeu", os.path.join(SCRIPTS, "journal-erreurs-unites.py"))
J = importlib.util.module_from_spec(spec)
spec.loader.exec_module(J)
rc, so, se = cause(SERVICE_RESULT="exit-code", EXIT_STATUS="1", RESTAU_MAINTENANT=str(int(m) + 60))
T0 = 1_798_000_000
U = "media-restauration-essai.service"
lj = [{"MESSAGE": U + ": Main process exited, code=exited, status=1/FAILURE", "UNIT": U, "_SYSTEMD_UNIT": "init.scope", "_PID": "1", "PRIORITY": "6",
       "__REALTIME_TIMESTAMP": str(T0 * 10**6)}]
lj += [{"MESSAGE": l, "_SYSTEMD_UNIT": U, "_PID": "4242", "PRIORITY": "5", "__REALTIME_TIMESTAMP": str((T0 + 1 + i) * 10**6)} for i, l in enumerate(se.splitlines())]
lj += [{"MESSAGE": U + ": Failed with result 'exit-code'.", "UNIT": U, "_SYSTEMD_UNIT": "init.scope", "_PID": "1", "PRIORITY": "4",
        "__REALTIME_TIMESTAMP": str((T0 + 9) * 10**6)}]
ech = J.relever(lj)
verifier("erreurs-unites : la cause entre dans le relevé de l'échec", len(ech) == 1 and any("prowlarr.indexer" in s for s in ech[0]["sortie"]), ech)
causes = J.charger_causes(os.path.join(SCRIPTS, "journal-erreurs-causes.json"))
e23 = {"unite": U, "quand": 1798002791.0, "resultat": "exit-code", "detail": "exited 1/FAILURE", "sortie": []}
import datetime
e23["quand"] = datetime.datetime.fromisoformat("2026-12-23T05:53:11").timestamp()
c = J.cause_de(e23, causes)
verifier("causes : l'échec du 23/12 05:53 est expliqué (Prowlarr hors ligne, commit e5ed836)", bool(c) and "e5ed836" in c.get("correction", ""), c)
e30 = dict(e23, quand=datetime.datetime.fromisoformat("2026-12-30T05:53:00").timestamp())
verifier("causes : un échec postérieur à la correction n'est PAS couvert", J.cause_de(e30, causes) is None or J.cause_de(e30, causes) is not c, J.cause_de(e30, causes))
dropin = open(os.path.join(SCRIPTS, "media-restauration-essai.service.d", "70-cause-echec-20261226.conf")).read()
verifier("unité : ExecStopPost du relevé de cause posé (préfixe « - »)", "ExecStopPost=-/srv/media-stack/scripts/garde/restauration-cause.sh" in dropin, dropin)

# ================================================================================================================ 4. autonomie-locale-20261228
SD = os.path.join(TMP, "systemd")
TR = os.path.join(TMP, "transitoires")
PRE = os.path.join(PILE, "scripts", "media-attendre-prerequis.sh")
OPT = {"FAUX_SYSTEMD": SD}
SAINS = {"media-samba": ("running", "healthy"), "media-mobile-flux": ("running", "healthy", iso(T - 86400)), "media-porte": ("running", "healthy", iso(T - 86400))}


def raz4():
    raz_repa()
    for d in (SD, TR):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    if os.path.exists(os.path.join(PILE, "DEMANDES-VERROU")):
        os.remove(os.path.join(PILE, "DEMANDES-VERROU"))
    unite("media-stack.service", ActiveState="active", ActiveEnterTimestamp="@%d" % (T - 9000))
    prerequis("OK", "OK", "OK")
    conf(reprise_pile="actif", code_perime="actif")
    scenario(**SAINS)


def unite(u, **p):
    ecrire(os.path.join(SD, u), "".join("%s=%s\n" % x for x in p.items()), 0o644)


def prerequis(*e):
    ecrire(PRE, "#!/bin/bash\n[[ $1 == --simuler ]] || exit 9\n" + "".join("echo 'prérequis %s : %s'\n" % x for x in zip(("docker", "ip", "pool"), e)))


def passe(t, mode="--appliquer", boot=None, bid="b1"):
    a = [sys.executable, "-I", REPA, mode, "--pile", PILE, "--config", CONF_R, "--etat", ETAT_R, "--hls", HLS, "--vision", VISION, "--transitoires", TR,
         "--verrou-restauration", VERROU_R, "--maintenant", str(t), "--boot", str(boot or T - 7200), "--boot-id", bid, "--pause-ntfy", "0.05"]
    r = subprocess.run(a, capture_output=True, text=True, env=dict(ENV, **OPT), timeout=120)
    try:
        s = json.load(open(os.path.join(ETAT_R, "suites.json")))
    except OSError:
        s = {}
    return s, r.stdout + r.stderr


def appels():
    try:
        return open(os.path.join(SD, "appels")).read().splitlines()
    except OSError:
        return []


DEMARRER = ["reset-failed media-stack.service", "start --no-block media-stack.service"]
KO_PILE = dict(ActiveState="failed", Result="exit-code", UnitFileState="enabled", InactiveEnterTimestamp="@%d" % (T - 6000), ExecMainStartTimestamp="@%d" % (T - 6200))

# 4a. pile restée à terre
raz4()
s, o = passe(T)
verifier("pile : démarrée -> rien", s["pile"]["etat"] == "active" and not appels(), (s, o))
unite("media-stack.service", **KO_PILE)
prerequis("OK", "ABSENT", "OK")
s, o = passe(T + 180); s, o = passe(T + 360)
verifier("pile : en échec, adresse absente -> on attend, rien n'est lancé", s["pile"]["etat"] == "echec" and "ip" in s["pile"]["attente"] and not appels(), (s, o))
prerequis("OK", "OK", "OK")
s, o = passe(T + 540)
verifier("pile : prérequis revenus -> un passage de confirmation", not appels() and "prochain passage" in s["pile"]["attente"], (s, o))
s, o = passe(T + 600, mode="--simuler")
verifier("pile : --simuler n'agit pas", not appels() and "[simulation] relancerait la pile" in o, o)
s, o = passe(T + 720)
verifier("pile : relancée une fois (reset-failed puis start)", appels() == DEMARRER and s["pile"]["etat"] == "relancee", (appels(), o))
s, o = passe(T + 900)
verifier("pile : encore en échec dans l'heure -> plafond, une notification", appels() == DEMARRER and "limite atteinte" in s["pile"]["attente"]
         and sum("ne démarre pas" in " ".join(n["args"]) for n in notifs()) == 1, (appels(), notifs()))
unite("media-stack.service", ActiveState="active", ActiveEnterTimestamp="@%d" % (T + 1000))
s, o = passe(T + 1080)
verifier("pile : revenue -> notification « Revenu »", s["pile"]["etat"] == "active" and any("Revenu" in " ".join(n["args"]) for n in notifs()), notifs())
raz4()
unite("media-stack.service", ActiveState="inactive", Result="success", UnitFileState="enabled", InactiveEnterTimestamp="@%d" % (T - 600), ActiveEnterTimestamp="@%d" % (T - 7000))
passe(T); s, o = passe(T + 180)
verifier("pile : arrêtée exprès -> jamais relancée", s["pile"]["etat"] == "inactive" and not appels(), (s, appels()))
unite("media-stack.service", ActiveState="inactive", Result="success", UnitFileState="enabled", InactiveEnterTimestamp="", ActiveEnterTimestamp="")
passe(T + 360, boot=T); s, o = passe(T + 540, boot=T)
verifier("pile : jamais lancée depuis 9 min -> on laisse démarrer", not appels(), appels())
passe(T + 960, boot=T); s, o = passe(T + 1140, boot=T)
verifier("pile : jamais lancée depuis plus de 15 min -> relancée", appels() == DEMARRER, (appels(), o))
raz4()
unite("media-stack.service", **KO_PILE)
json.dump({"lecture": {"en_cours": True, "maj": T}}, open(VISION, "w"))
passe(T); s, o = passe(T + 180)
verifier("pile : lecture en cours et samba en marche -> différée", not appels() and "lecture" in s["pile"]["attente"], (s, o))
scenario(**dict(SAINS, **{"media-samba": ("exited", "aucun")}))
s, o = passe(T + 360)
verifier("pile : état de lecture d'avant la coupure (samba arrêté) -> relancée", appels() == DEMARRER, (appels(), o))
raz4()
conf()
unite("media-stack.service", **KO_PILE)
passe(T); s, o = passe(T + 180)
verifier("pile : sans « reprise_pile »: « actif » -> simulation même en mode actif", not appels() and "non activée" in s["pile"]["attente"], (s, o))

# 4b. code plus ancien que le dépôt
raz4()
subprocess.run(["git", "init", "-q", PILE], check=True)
F = os.path.join(PILE, "scripts", "mobile", "mobile_flux.py")
G = os.path.join(PILE, "config", "porte", "app", "porte.py")


def poser(f, texte, quand, commit=True):
    ecrire(f, texte, 0o644)
    os.utime(f, (quand, quand))
    if commit:
        subprocess.run(["git", "-C", PILE, "add", f], check=True)
        subprocess.run(["git", "-C", PILE, "-c", "user.name=e", "-c", "user.email=e@e", "commit", "-qm", "e"], check=True)


poser(F, "a = 1\n", T - 2 * 86400); poser(G, "b = 1\n", T - 2 * 86400)
s, o = passe(T)
verifier("code : à jour -> rien", s["code"] == [] and not restarts(), (s, o))
poser(F, "a = 2\n", T + 10); poser(G, "b = 2\n", T + 10)
s, o = passe(T + 180)
verifier("code : pose récente -> signalée, on laisse 6 h à la session", {c["nom"] for c in s["code"]} == {"media-mobile-flux", "media-porte"} and not restarts(), (s, o))
json.dump({"lecture": {"en_cours": True, "maj": T + 25000}}, open(VISION, "w"))
s, o = passe(T + 25000)
verifier("code : lecture en cours -> différé", not restarts() and any("différé" in c["suite"] for c in s["code"]), s)
os.remove(VISION)
poser(F, "a = 2\n# suite\n", T + 25010, commit=False)
s, o = passe(T + 25180); s, o = passe(T + 50000)
verifier("code : fichiers non commités -> pas de redémarrage", not restarts() and any("non commités" in c["suite"] for c in s["code"]), s)
poser(F, "a = (\n", T + 50010)
s, o = passe(T + 50180); s, o = passe(T + 75000)
verifier("code : erreur de syntaxe -> pas de redémarrage", not restarts() and any("syntaxe" in c["suite"] for c in s["code"]), s)
poser(F, "a = 3\n", T + 75010)
s, o = passe(T + 75180); s, o = passe(T + 99000, mode="--simuler")
verifier("code : --simuler n'agit pas", not restarts() and "[simulation] redémarrerait media-mobile-flux" in o, o)
s, o = passe(T + 99000)
verifier("code : mobile-flux redémarré une fois ; la porte (session de la page) jamais", restarts() == ["media-mobile-flux"]
         and any(c["nom"] == "media-porte" and "session" in c["suite"] for c in s["code"]), (restarts(), s, o))
s, o = passe(T + 99180)
verifier("code : au plus une fois par jour", restarts() == ["media-mobile-flux"], restarts())
scenario(**dict(SAINS, **{"media-mobile-flux": ("running", "healthy", iso(T + 99001)), "media-porte": ("running", "healthy", iso(T + 99001))}))
s, o = passe(T + 99360)
verifier("code : services relancés -> relevé vide", s["code"] == [], s)
raz4()
conf()
poser(F, "a = 4\n", T - 80000)
s, o = passe(T)
verifier("code : écriture plus récente que le lancement au tout premier passage -> vue ; sans « code_perime »: « actif » -> simulation",
         not restarts() and any("non activé" in c["suite"] for c in s["code"]), (s, o))

# 4c. surveillances éphémères
raz4()
for u in ("st-essai-garde.timer", "st-essai-garde.service", "media-tv-lg-programme.timer", "banc-x.timer"):
    ecrire(os.path.join(TR, u), "[Unit]\nDescription=x\n", 0o644)
s, o = passe(T)
verifier("éphémère : signalée et copiée ; bancs et extinction de la télé ignorés", [e["nom"] for e in s["ephemeres"]] == ["st-essai-garde.timer"]
         and sorted(os.listdir(os.path.join(ETAT_R, "ephemeres"))) == ["st-essai-garde.service", "st-essai-garde.timer"], s)
os.remove(os.path.join(TR, "st-essai-garde.timer"))
s, o = passe(T + 180, bid="b2")
verifier("éphémère : disparue après un redémarrage -> perdue", s["ephemeres"] and s["ephemeres"][0]["perdue"] == int(T + 180), s)
s, o = passe(T + 180 + 15 * 86400, bid="b2")
verifier("éphémère : oubliée après 14 jours", s["ephemeres"] == [], s)
ecrire(os.path.join(TR, "st-essai-garde.timer"), "x", 0o644)
passe(T + 360, bid="b2")
os.remove(os.path.join(TR, "st-essai-garde.timer"))
s, o = passe(T + 540, bid="b2")
verifier("éphémère : finie sans redémarrage -> plus rien", s["ephemeres"] == [], s)

# 4d. verrou contre le double lancement, retour
import fcntl
with open(os.path.join(ETAT_R, ".verrou"), "w") as v:
    fcntl.flock(v, fcntl.LOCK_EX)
    s, o = passe(T + 9999)
verifier("verrou : second passage -> rien fait", "autre passage" in o and s["maj"] == int(T + 540), (s, o))
passe(T, mode="--retour")
verifier("--retour : suites.json mis de côté", not os.path.exists(os.path.join(ETAT_R, "suites.json")), os.listdir(ETAT_R))

shutil.rmtree(TMP, ignore_errors=True)
print("%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
