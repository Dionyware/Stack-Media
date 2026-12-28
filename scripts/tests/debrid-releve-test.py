#!/usr/bin/env python3
"""Essai hors ligne de scripts/debrid-releve.py (releve-debrid-20261228) : faux /proc (liens fd, fdinfo, cgroup, net/tcp), fausse API rc
de rclone (serveur HTTP sur la boucle locale), faux noms Docker, faux journal de rclone. Aucun docker, aucun montage, rien d'écrit hors
d'un dossier temporaire. L'environnement est nettoyé au départ (variables DEBRID_RELEVE_* et BILAN_SANTE_* d'une autre session écartées)
et MEDIA_STACK_RACINE fixé sur le dépôt qui contient cet essai (arbre de travail compris). Code 0 si tout passe, 1 sinon."""
import builtins, gzip, http.server, importlib.util, json, os, subprocess, sys, tempfile, threading, time

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(ICI)
for k in list(os.environ):
    if k.startswith(("DEBRID_RELEVE_", "BILAN_SANTE_")):
        del os.environ[k]
os.environ["MEDIA_STACK_RACINE"] = os.path.dirname(SCRIPTS)
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="debrid-releve-test-")
PROC, DOSSIER = TMP + "/proc", TMP + "/releve"
MDP = "MotDePasseRcFictif-" + "Z" * 12
os.environ.update({"DEBRID_RELEVE_PROC": PROC, "DEBRID_RELEVE_DOSSIER": DOSSIER, "DEBRID_RELEVE_NOMS_DOCKER": TMP + "/noms.json",
                   "DEBRID_RELEVE_CONFIG": TMP + "/config.json", "DEBRID_RELEVE_JOURNAL": TMP + "/rclone.log"})
ECHECS, N = [], [0]


def verifier(nom, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + nom)
    if not cond:
        ECHECS.append(nom)


# ---------------------------------------------------------------- fausse API rc
API = {"core/stats": {"bytes": 1000, "elapsedTime": 100.0, "speed": 5e6, "transferring": [{"name": "__all__/Film.A/film.a.mkv", "bytes": 100, "size": 9000}]},
       "vfs/stats": {"diskCache": {"bytesUsed": 4000, "files": 3}},
       "core/transferred": {"transferred": []}}
AUTH = []
PANNE = [False]


class Faux(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        AUTH.append(self.headers.get("Authorization"))
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        m = self.path.strip("/")
        if PANNE[0] or m not in API:
            self.send_response(500); self.end_headers(); return
        corps = json.dumps(API[m]).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(corps)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["DEBRID_RELEVE_RC_URL"] = "http://127.0.0.1:%d/" % srv.server_address[1]

# ---------------------------------------------------------------- faux /proc
CONT = "ab" * 32


def processus(pid, fds, cgroup, comm, cmd, tcp="", fdinfo=None):
    b = "%s/%d" % (PROC, pid)
    os.makedirs(b + "/fd"); os.makedirs(b + "/fdinfo"); os.makedirs(b + "/net")
    for n, cible in fds.items():
        os.symlink(cible, "%s/fd/%s" % (b, n))
    for n, txt in (fdinfo or {}).items():
        open("%s/fdinfo/%s" % (b, n), "w").write(txt)
    open(b + "/cgroup", "w").write(cgroup + "\n")
    open(b + "/comm", "w").write(comm + "\n")
    open(b + "/cmdline", "w").write(cmd.replace(" ", "\0"))
    open(b + "/net/tcp", "w").write("  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n" + tcp)
    open(b + "/net/tcp6", "w").write("  sl  local_address rem_address   st\n")


# smbd du conteneur media-samba : film A ouvert, connecté à 10.0.0.50 (0A000032 en petit-boutiste : 3200000A)
processus(101, {"3": "/mnt/debrid/alldebrid/__all__/Film.A/film.a.mkv", "4": "socket:[555]", "5": "socket:[556]"},
          "0::/media.slice/docker-%s.scope" % CONT, "smbd", "smbd --foreground",
          tcp="   0: 0101A8C0:01BD 3200000A:C000 01 00000000:00000000 00:00000000 00000000     0        0 555 1\n"
              "   1: 0100007F:01BD 0100007F:C001 01 00000000:00000000 00:00000000 00000000     0        0 556 1\n",
          fdinfo={"3": "pos:\t123456\nflags:\t0100000\n"})
# ffprobe d'une unité de l'hôte : film B par le chemin de l'hôte
processus(102, {"7": "/srv/media/debrid/alldebrid/__all__/Film.B/b.mkv"}, "0::/system.slice/media-integrite.service", "ffprobe", "ffprobe b.mkv")
processus(103, {"1": "/etc/passwd", "2": "/srv/media/library/films/x.mkv"}, "0::/user.slice/session-2.scope", "bash", "bash")
# ffmpeg de media-bazarr lancé par « docker exec » depuis l'hôte (parent containerd-shim) ; le client docker a pour parent un outil
# Python d'une session : c'est lui le vrai lecteur
CONT2 = "cd" * 32
processus(104, {"3": "/mnt/debrid/alldebrid/__all__/Film.D/d.mkv"}, "0::/media.slice/docker-%s.scope" % CONT2, "ffmpeg",
          "ffmpeg -v error -threads 1 -ss 10.5 -i /data/trident/films/D (2019)/D.mkv -f null -")
processus(300, {}, "0::/system.slice/containerd.service", "containerd-shim", "/usr/bin/containerd-shim-runc-v2 -id x")
processus(400, {}, "0::/user.slice/user-1000.slice/session-2.scope", "docker",
          "docker exec media-bazarr nice -n 19 ffmpeg -v error -threads 1 -ss 10.5 -i /data/trident/films/D (2019)/D.mkv -f null -")
processus(500, {}, "0::/user.slice/user-1000.slice/session-2.scope", "python3", "python3 /opt/outils/grav.py tout")
processus(105, {"3": "/mnt/debrid/alldebrid/__all__/Film.E/e.mkv"}, "0::/media.slice/docker-%s.scope" % CONT2, "python3", "python3 /app/bazarr.py")
for pid, ppid in ((104, 300), (400, 500), (500, 1), (105, 300), (101, 1)):
    open("%s/%d/stat" % (PROC, pid), "w").write("%d (x y) S %d 1 1 0 -1\n" % (pid, ppid))
os.makedirs(PROC + "/self/fd")
json.dump({CONT: "media-samba", CONT2: "media-bazarr"}, open(TMP + "/noms.json", "w"))
json.dump({"mount": {"rclone": {"port": "5572"}}}, open(TMP + "/config.json", "w"))

spec = importlib.util.spec_from_file_location("debrid_releve", SCRIPTS + "/debrid-releve.py")
dr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dr)

# ---------------------------------------------------------------- 1. /proc : jamais rien lu sur le montage
touches = []
_open, _stat, _lstat, _ouvrir = builtins.open, os.stat, os.lstat, os.open


def garde(f):
    def g(chemin, *a, **k):
        if isinstance(chemin, (str, bytes)) and "/debrid/" in (chemin.decode() if isinstance(chemin, bytes) else chemin):
            touches.append(chemin)
            raise PermissionError("montage touché")
        return f(chemin, *a, **k)
    return g


builtins.open, os.stat, os.lstat, os.open = garde(_open), garde(_stat), garde(_lstat), garde(_ouvrir)
try:
    lec = dr.lecteurs(PROC)
finally:
    builtins.open, os.stat, os.lstat, os.open = _open, _stat, _lstat, _ouvrir
verifier("/proc : aucun accès au montage (ni open, ni stat)", touches == [])
verifier("/proc : quatre lecteurs (bash sans fichier du débrideur écarté, « self » ignoré)", [l["pid"] for l in lec] == [101, 102, 104, 105])
a, b = lec[:2]
verifier("/proc : chemin du conteneur ramené au remote", a["fichiers"] == [["__all__/Film.A/film.a.mkv", 123456]])
verifier("/proc : chemin de l'hôte ramené au remote", b["fichiers"] == [["__all__/Film.B/b.mkv", None]])
verifier("/proc : origine conteneur / unité", (a["genre"], a["id"], b["genre"], b["id"]) == ("conteneur", CONT, "unite", "media-integrite.service"))
verifier("/proc : pair distant de smbd (boucle locale écartée)", a["pairs"] == ["10.0.0.50"] and b["pairs"] == [])
verifier("relatif : racine seule et autres chemins -> rien", dr.relatif("/mnt/debrid/alldebrid") is None and dr.relatif("/srv/media/library/a") is None
         and dr.relatif("/mnt/debrid/alldebrid/__all__/x (deleted)") == "__all__/x")
verifier("adresse IPv6 transposée d'une IPv4", dr._adresse("0000000000000000FFFF00003200000A:01BD")[0] == "10.0.0.50")

# ---------------------------------------------------------------- 2. relevés successifs (fonction pure)
T0 = int(time.mktime((2026, 12, 28, 10, 0, 0, 0, 0, -1)))
l1, e1 = dr.releve(T0, {})
verifier("relevé 1 : premier relevé, rien compté", l1["d"] is None and "f" not in l1 and l1["o"] == 1000 and l1["cache"] == [4000, 3])
verifier("relevé 1 : lecteurs nommés (conteneur par son nom)", [x["qui"] for x in l1["l"]][:2] == ["media-samba (smbd)", "media-integrite.service (ffprobe)"])
verifier("relevé 1 : « docker exec » rattaché à l'outil de la session qui l'a lancé",
         l1["l"][2]["qui"] == "media-bazarr (ffmpeg) lancé par session (python3 grav.py) via docker exec")
verifier("relevé 1 : processus propre du conteneur (parent shim, aucun client) sans lanceur", l1["l"][3]["qui"] == "media-bazarr (python3 bazarr.py)")
API["core/stats"] = {"bytes": 5000, "elapsedTime": 160.0, "transferring": [{"name": "__all__/Film.A/film.a.mkv", "bytes": 2100, "size": 9000}]}
API["core/transferred"] = {"transferred": [{"name": "__all__/Film.B/b.mkv", "bytes": 1500, "size": 2000, "started_at": "s1", "what": "transferring"},
                                           {"name": "__all__/Film.C/c.mkv", "bytes": 400, "size": 800, "started_at": "s2", "what": "transferring"},
                                           {"name": "x", "bytes": 0, "started_at": "s3", "what": "checking"}]}
l2, e2 = dr.releve(T0 + 60, e1)
verifier("relevé 2 : octets du minute", l2["d"] == 4000)
verifier("relevé 2 : par fichier (en cours + terminés - en cours avant)", l2["f"] == {"__all__/Film.A/film.a.mkv": 2000, "__all__/Film.B/b.mkv": 1500,
                                                                                    "__all__/Film.C/c.mkv": 400})
verifier("relevé 2 : attribution aux lecteurs, reste non attribué",
         l2["a"] == {"media-samba (smbd)": 2000, "media-integrite.service (ffprobe)": 1500, "non attribué": 400})
API["core/stats"] = {"bytes": 5600, "elapsedTime": 220.0, "transferring": []}
API["core/transferred"]["transferred"].append({"name": "__all__/Film.A/film.a.mkv", "bytes": 2700, "size": 9000, "started_at": "s0"})
l3, e3 = dr.releve(T0 + 120, e2, lec=[])
verifier("relevé 3 : transfert terminé compté une fois (déjà vus écartés)", l3["d"] == 600 and l3["f"] == {"__all__/Film.A/film.a.mkv": 600})
verifier("relevé 3 : attribué au lecteur du relevé précédent (fichier refermé depuis)", l3["a"] == {"media-samba (smbd)": 600})
PANNE[0] = True
l4, e4 = dr.releve(T0 + 180, e3, lec=[])
verifier("API rc en panne : ligne d'erreur, compteurs gardés", l4.get("err") and "d" not in l4 and e4["octets"] == 5600)
PANNE[0] = False
API["core/stats"] = {"bytes": 300, "elapsedTime": 10.0, "transferring": []}
API["core/transferred"] = {"transferred": []}
l5, e5 = dr.releve(T0 + 240, e4, lec=[])
verifier("rclone relancé : compteur repris de zéro", l5["d"] == 300 and l5.get("remis"))
verifier("ligne courte : instant, octets, cache seulement", set(dr.courte(l2)) <= {"t", "v", "d", "o", "cache", "err", "remis"})

# ---------------------------------------------------------------- 3. authentification rc (comme Decypharr) et secret jamais écrit
verifier("rc sans identifiants (rclone rcd --rc-no-auth) : pas d'en-tête", AUTH and all(x is None for x in AUTH))
json.dump({"mount": {"rclone": {"port": "5572", "rc_user": "decy", "rc_pass": MDP}}}, open(TMP + "/config.json", "w"))
AUTH.clear()
dr.interroger_rc()
verifier("rc avec rc_user / rc_pass : Basic envoyé", AUTH and all((x or "").startswith("Basic ") for x in AUTH))
verifier("script docker : identifiants par l'entrée standard, pas en argument", "read -r A" in dr.SCRIPT_RC and MDP not in dr.SCRIPT_RC)

# ---------------------------------------------------------------- 4. --appliquer, compactage, résumé de la veille, plafond, 7 jours
env = dict(os.environ)
r = subprocess.run([sys.executable, "-I", SCRIPTS + "/debrid-releve.py", "--appliquer"], env=env, capture_output=True, text=True, timeout=60)
aujourd = dr.jour_de(time.time())
f = DOSSIER + "/%s.jsonl" % aujourd
verifier("--appliquer : muet, une ligne écrite, état écrit", r.returncode == 0 and r.stdout == "" and os.path.exists(f)
         and len(open(f).read().splitlines()) == 1 and os.path.exists(DOSSIER + "/etat.json"))
tout = "".join(open(os.path.join(DOSSIER, x), errors="replace").read() for x in os.listdir(DOSSIER) if not x.endswith(".gz"))
verifier("--appliquer : mot de passe rc nulle part (relevé, état)", MDP not in tout and MDP not in r.stdout + r.stderr)
hier = dr.jour_de(time.time() - 86400)
vieux = dr.jour_de(time.time() - 9 * 86400)
th = int(time.mktime(time.strptime(hier + " 21:30", "%Y-%m-%d %H:%M")))
with open(DOSSIER + "/%s.jsonl" % hier, "w") as h:
    h.write(json.dumps({"t": th, "d": 5 * 10**9, "o": 1, "f": {"__all__/Film.B/b.mkv": 5 * 10**9}, "a": {"media-samba (smbd)": 5 * 10**9}}) + "\n")
open(DOSSIER + "/%s.jsonl" % vieux, "w").write("{}\n")
gzip.open(DOSSIER + "/%s.jsonl.gz" % vieux, "wt").write("{}\n")
etat = json.load(open(DOSSIER + "/etat.json")); etat["jour"] = hier
json.dump(etat, open(DOSSIER + "/etat.json", "w"))
r = subprocess.run([sys.executable, "-I", SCRIPTS + "/debrid-releve.py", "--appliquer"], env=env, capture_output=True, text=True, timeout=60)
verifier("nouveau jour : veille compressée", os.path.exists(DOSSIER + "/%s.jsonl.gz" % hier) and not os.path.exists(DOSSIER + "/%s.jsonl" % hier))
rv = json.load(open(DOSSIER + "/resume-%s.json" % hier)) if os.path.exists(DOSSIER + "/resume-%s.json" % hier) else {}
verifier("nouveau jour : résumé de la veille écrit", rv.get("octets") == 5 * 10**9 and rv["lecteurs"][0]["qui"] == "media-samba (smbd)")
verifier("plus de 7 jours : supprimé", not any(x.startswith(vieux) for x in os.listdir(DOSSIER)))
verifier("aujourd'hui : non compressé, deux lignes", len(open(f).read().splitlines()) == 2)
open(f, "a").write("x" * 64 + "\n")
dr.PLAFOND_JOUR = 10
dr.appliquer(dossier=DOSSIER)
derniere = json.loads(open(f).read().splitlines()[-1])
verifier("plafond du jour atteint : ligne courte (sans lecteurs)", "l" not in derniere and "t" in derniere)
verifier("ligne illisible ignorée à la relecture", len(dr.lignes_jour(aujourd, DOSSIER)) == 3)

# ---------------------------------------------------------------- 5. résumé : heures, fichiers, lecteurs, relus
D = TMP + "/resume"
os.makedirs(D)
J = "2026-12-20"
t9 = int(time.mktime(time.strptime(J + " 09:10", "%Y-%m-%d %H:%M")))
lignes = [
    {"t": t9, "d": 100 * 10**9, "f": {"__all__/F1/a.mkv": 90 * 10**9, "__all__/F2/b.mkv": 10 * 10**9}, "taille": {"__all__/F1/a.mkv": 60 * 10**9},
     "a": {"media-bazarr (ffmpeg)": 80 * 10**9, "non attribué": 20 * 10**9}, "l": [{"qui": "media-bazarr (ffmpeg)", "pid": 1, "f": [], "pairs": []}], "cache": [500, 9]},
    {"t": t9 + 60, "d": 60 * 10**9, "f": {"__all__/F2/b.mkv": 60 * 10**9}, "a": {"media-samba (smbd)": 60 * 10**9},
     "l": [{"qui": "media-samba (smbd)", "pid": 2, "f": [], "pairs": ["10.0.0.50"]}], "cache": [400, 8]},
    {"t": t9 + 3600, "d": 1 * 10**9, "err": "API rc de rclone injoignable"},
]
open(D + "/%s.jsonl" % J, "w").write("\n".join(json.dumps(x) for x in lignes) + "\n")
open(TMP + "/journal-ev.log", "w").write(
    time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(t9 + 30)) + " INFO  : __all__/F2/b.mkv: vfs cache: removed cache file as Removing old cache file not in use\n"
    + time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(t9 + 30)) + " INFO  : webdav root '': vfs cache: cleaned: objects 1\n")
d0 = int(time.mktime(time.strptime(J, "%Y-%m-%d")))
rs = dr.resume(d0, d0 + 86399, D, journal=TMP + "/journal-ev.log")
verifier("résumé : total et heures", rs["octets"] == 161 * 10**9 and rs["par_heure"][J + " 09"] == 160 * 10**9 and rs["par_heure"][J + " 10"] == 10**9)
verifier("résumé : fichiers les plus lus", [x["nom"] for x in rs["fichiers"]] == ["__all__/F1/a.mkv", "__all__/F2/b.mkv"])
verifier("résumé : lecteurs triés, « non attribué » en dernier, pair gardé",
         [x["qui"] for x in rs["lecteurs"]] == ["media-bazarr (ffmpeg)", "media-samba (smbd)", "non attribué"] and rs["lecteurs"][1]["pairs"] == ["10.0.0.50"])
rel = {x["nom"]: x for x in rs["relus"]}
verifier("résumé : chassé du cache (journal rclone) puis relu", rel.get("__all__/F2/b.mkv", {}).get("par") == "journal" and rel["__all__/F2/b.mkv"]["octets"] == 60 * 10**9)
verifier("résumé : téléchargé au-delà de sa taille -> relu", rel.get("__all__/F1/a.mkv", {}).get("par") == "taille" and rel["__all__/F1/a.mkv"]["octets"] == 30 * 10**9)
verifier("résumé : évictions comptées, erreurs rc comptées", rs["evictions"] == 1 and rs["erreurs_rc"] == 1 and rs["cache"]["min"] == 400)
verifier("premier lecteur nommé", dr.premier_lecteur(rs) == ("media-bazarr (ffmpeg)", 80 * 10**9))
verifier("texte du résumé lisible", "Lecteurs" in dr.texte_resume(rs, "Journée") and "retéléchargés" in dr.texte_resume(rs, "Journée"))
verifier("ligne de commande masquée avant le JSONL (relecture-20261228)",
         dr.masquer("ffmpeg -headers X-Api-Key: s3cr3t -i http://h/x?apikey=" + "0123456789abcdef" * 2 + " b.mkv")   # valeur factice, composée ici
         == "ffmpeg -headers X-Api-Key: *** -i http://h/x?apikey=*** b.mkv")
verifier("nom court lisible (pas pris pour une clé)", dr.court("__all__/X/Princess.Mononoke.1997.MULTI.2160p.BluRay.REMUX.mkv") == "Princess Mononoke 1997 MULTI 2160p BluRay REMUX")

# ---------------------------------------------------------------- 5 bis. etat["noms"] ne grossit plus (debrid-releve-noms-20261228)
VIEUX = ["%064x" % (0xabc000 + i) for i in range(50)]            # conteneurs recréés 50 fois : identifiants qui n'existent plus
e_vieux = dict(e1, noms=dict(e1["noms"], **{v: "media-ancien-%d" % i for i, v in enumerate(VIEUX)}))
_, e_n = dr.releve(T0 + 30, e_vieux)
verifier("noms : rien d'inconnu -> mémoire inchangée, aucune relecture (comme avant)", e_n["noms"] == e_vieux["noms"])
NEUF = "%064x" % 0xfeed
json.dump({CONT: "media-samba", CONT2: "media-bazarr", NEUF: "media-nouveau"}, open(TMP + "/noms.json", "w"))
lec_neuf = [dict(lec[0]), dict(lec[0], id=NEUF, pid=901)]
l_n, e_n = dr.releve(T0 + 60, e_vieux, lec=lec_neuf)
verifier("noms : identifiant inconnu -> liste relue, les 50 identifiants disparus sont oubliés",
         e_n["noms"] == {CONT: "media-samba", CONT2: "media-bazarr", NEUF: "media-nouveau"})
verifier("noms : étiquettes du relevé inchangées", [x["qui"] for x in l_n["l"]] == ["media-samba (smbd)", "media-nouveau (smbd)"])
json.dump({CONT2: "media-bazarr"}, open(TMP + "/noms.json", "w"))                 # liste relue sans CONT, pourtant vu à ce relevé
INCONNU = "%064x" % 0xdead
l_n, e_n = dr.releve(T0 + 90, dict(e_vieux, noms=dict(e_vieux["noms"], **{CONT: "media-samba"})), lec=[dict(lec[0]), dict(lec[0], id=INCONNU, pid=902)])
verifier("noms : un identifiant vu à ce relevé garde son nom connu, même absent de la liste relue",
         e_n["noms"] == {CONT: "media-samba", CONT2: "media-bazarr"} and l_n["l"][0]["qui"] == "media-samba (smbd)"
         and l_n["l"][1]["qui"] == "conteneur %s (smbd)" % INCONNU[:12])
os.remove(TMP + "/noms.json")                                                     # liste illisible (docker injoignable)
_, e_n = dr.releve(T0 + 120, e_vieux, lec=[dict(lec[0], id=INCONNU, pid=902)])
verifier("noms : liste illisible -> mémoire gardée telle quelle (aucun nom perdu)", e_n["noms"] == e_vieux["noms"])
e_n = e_vieux
for i in range(200):                                                              # 200 recréations successives d'un même conteneur
    ident = "%064x" % (0x777000 + i)
    json.dump({CONT: "media-samba", CONT2: "media-bazarr", ident: "media-tournant"}, open(TMP + "/noms.json", "w"))
    _, e_n = dr.releve(T0 + 150 + 30 * i, e_n, lec=[dict(lec[0], id=ident, pid=903)])
verifier("noms : 200 recréations d'un conteneur -> 3 noms en mémoire (avant : 252)", len(e_n["noms"]) == 3 and "media-tournant" in e_n["noms"].values())
json.dump({CONT: "media-samba", CONT2: "media-bazarr"}, open(TMP + "/noms.json", "w"))

# ---------------------------------------------------------------- 6. --simuler n'écrit rien, --retour enlève tout
env2 = dict(env, DEBRID_RELEVE_DOSSIER=TMP + "/vierge")
r = subprocess.run([sys.executable, "-I", SCRIPTS + "/debrid-releve.py", "--simuler"], env=env2, capture_output=True, text=True, timeout=60)
verifier("--simuler : relevé affiché, rien écrit", r.returncode == 0 and "media-samba (smbd)" in r.stdout and not os.path.exists(TMP + "/vierge")
         and MDP not in r.stdout)
r = subprocess.run([sys.executable, "-I", SCRIPTS + "/debrid-releve.py", "--retour"], env=env, capture_output=True, text=True, timeout=60)
verifier("--retour : dossier supprimé", r.returncode == 0 and not os.path.exists(DOSSIER))

srv.shutdown()
import shutil
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
