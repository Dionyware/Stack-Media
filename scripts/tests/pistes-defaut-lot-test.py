#!/usr/bin/env python3
"""Essai HORS LIGNE du lot de nuit des pistes par défaut (pistes-nuit-20261229) : unité scripts/media-pistes-defaut-lot.{service,timer}
et mode --nuit de scripts/qualite/pistes-defaut-corriger.py (cache rafraîchi, lot borné, résumé d'une ligne pour le bilan du matin).
Jamais la vraie bibliothèque, jamais /etc, aucune unité lancée : petits .mkv FABRIQUÉS dans un dossier temporaire (mkvmerge depuis un son
WAV d'une seconde et de petits .srt), faux Radarr HTTP sur la boucle locale (GET seulement), faux ffprobe (mkvmerge -J des copies d'essai,
appels tracés), fausse réponse de la box, faux mkvpropedit pour la panne. Le vrai mkvpropedit travaille sur ces copies d'essai.

1. l'unité (lecture du dépôt) : verrou commun, lot réglable, codes, gardes, et le bac à sable comparé aux chemins que l'outil écrit
2. passage de nuit : cache vide rafraîchi d'abord (AllDebrid jamais lu), N fichiers corrigés, résumé écrit ; nuits suivantes : la suite
3. un fichier refusé par une garde ne prend pas la place d'un autre ; ce n'est pas un échec
4. la box lit : passage sauté, rien de lu ni d'écrit, code 3 ; réponse anormale : code 1
5. cache non rafraîchi : dit, le passage continue ; échec de vérification : code 1 ; usage ; résumé d'un passage à la main
usage : python3 -I pistes-defaut-lot-test.py"""
import fcntl, http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading, wave

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(ICI, ".."))
SCRIPT = os.path.join(SCRIPTS, "qualite", "pistes-defaut-corriger.py")
T = os.path.realpath(tempfile.mkdtemp(prefix="pistes-defaut-lot-essai-"))
BIB, TF, TS = T + "/bib", T + "/trident-films", T + "/trident-series"
DON, JDIR, GRAVES, OUT = T + "/donnees", T + "/journaux", T + "/graves", T + "/outils"
RESUME = DON + "/corriger-resume.json"
for v in [k for k in os.environ if k.startswith("PISTES_DEFAUT_")]:
    os.environ.pop(v)
RACINES = {"/data/library/": BIB + "/", "/data/trident/films/": TF + "/", "/data/trident/series/": TS + "/"}
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:1500] if detail != "" and not cond else ""), flush=True)


def lire(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def cles(texte, cle):
    return [l.split("=", 1)[1] for l in texte.splitlines() if l.startswith(cle + "=")]


# ------------------------------------------------------------------------------------------------ 1. l'unité
print("1. l'unité media-pistes-defaut-lot (fichiers du dépôt)")
S, TI = lire(SCRIPTS + "/media-pistes-defaut-lot.service"), lire(SCRIPTS + "/media-pistes-defaut-lot.timer")
src, src_pd = lire(SCRIPT), lire(SCRIPTS + "/qualite/pistes-defaut.py")
ex = cles(S, "ExecStart")
verif("un seul ExecStart : verrou commun de nuit, puis l'outil en --appliquer --nuit --limite ${PISTES_LOT_N} --exiger-st-fr", ex == [
    "/usr/bin/flock -o --verbose -w 900 -E 75 /run/media-nuit-gpu.lock /usr/bin/python3 -I /srv/media-stack/scripts/qualite/pistes-defaut-corriger.py "
    "--appliquer --nuit --limite ${PISTES_LOT_N} --exiger-st-fr"], ex)
verif("lot de 40 par défaut, réglable par un fichier d'ajustement (Environment=PISTES_LOT_N)", "PISTES_LOT_N=40" in cles(S, "Environment"), cles(S, "Environment"))
verif("jamais --debrid, --fichier, --sans-drapeau ni --marquer-forces dans l'unité", not any(x in ex[0] for x in ("--debrid", "--fichier", "--sans-drapeau", "--marquer")))
verif("fichier du verrou et dossier des journaux créés hors bac à sable", "+/usr/bin/touch /run/media-nuit-gpu.lock" in cles(S, "ExecStartPre")
      and any(p.startswith("+/usr/bin/install -d ") for p in cles(S, "ExecStartPre")), cles(S, "ExecStartPre"))
verif("codes 75 (verrou) et 3 (la box lit) = passage sauté ; 1 et 2 restent des échecs", cles(S, "SuccessExitStatus") == ["75 3"], cles(S, "SuccessExitStatus"))
verif("échec notifié : OnFailure=media-notifier-echec@%n.service", cles(S, "OnFailure") == ["media-notifier-echec@%n.service"])
verif("disques : montages exigés, garde « disques présents » des deux disques, arrêt si un disque est démonté",
      sorted(cles(S, "ConditionPathIsMountPoint")) == ["/srv/media/library", "/srv/media/trident"]
      and cles(S, "ExecCondition") == ["+/usr/bin/python3 -I /srv/media-stack/scripts/disques-veille.py --garde trident pool"]
      and "srv-media-trident.mount" in cles(S, "PartOf")[0] and "srv-media-library.mount" in cles(S, "PartOf")[0])
verif("pas de box-absence-condition.sh (l'unité ne commande rien à la box ; la box absente n'empêche pas d'écrire)",
      not any("box-absence-condition" in l for l in S.splitlines() if not l.startswith("#")))
verif("priorité basse, délai borné", cles(S, "Nice") == ["15"] and cles(S, "IOSchedulingClass") == ["idle"] and cles(S, "TimeoutStartSec") == ["45min"])
verif("minuterie : 05:25 chaque nuit, étalée de 2 min, sans rattrapage", cles(TI, "OnCalendar") == ["*-*-* 05:25:00"]
      and cles(TI, "RandomizedDelaySec") == ["2min"] and cles(TI, "Persistent") == ["false"] and "WantedBy=timers.target" in TI)
# le bac à sable, comparé à ce que l'outil écrit vraiment (valeurs par défaut lues dans le code, pas dans l'environnement d'essai)
rw = re.findall(r'"([^"]+)"|(\S+)', cles(S, "ReadWritePaths")[0])
rw = [a or b for a, b in rw]
racines = re.findall(r'"/data/[^"]+": "(/srv/media/[^"]+)"', src_pd)
jdir = re.search(r'JDIR = E\("PISTES_DEFAUT_CORRIGER_DIR", "([^"]+)"\)', src).group(1)
donnees = re.search(r'DONNEES = os.environ.get\("PISTES_DEFAUT_DONNEES", "([^"]+)"\)', src_pd).group(1)
sous = lambda p, d: (p.rstrip("/") + "/").startswith(d.rstrip("/") + "/")
verif("système en lecture seule sauf exceptions (ProtectSystem=strict, ProtectHome=yes)", cles(S, "ProtectSystem") == ["strict"] and cles(S, "ProtectHome") == ["yes"])
verif("les trois racines de la bibliothèque (pool, Films et Séries du Trident) sont ouvertes en écriture", len(racines) == 3
      and all(any(sous(r, d) for d in rw) for r in racines), (racines, rw))
verif("le Trident entier n'est PAS ouvert (dossiers privés en lecture seule)", "/srv/media/trident" not in rw and "/srv/media" not in rw
      and all(d.startswith(("/srv/media/library", "/srv/media/trident/Films", "/srv/media/trident/Séries", "/var/lib/")) for d in rw), rw)
verif("dossier des journaux de l'outil ouvert en écriture (%s)" % jdir, jdir in rw and ("+/usr/bin/install -d -m 0700 " + jdir) in cles(S, "ExecStartPre"), rw)
verif("cache et résumé : StateDirectory = dossier de données de pistes-defaut.py (%s)" % donnees, donnees == "/var/lib/" + cles(S, "StateDirectory")[0])
verif("résumé écrit dans ce même dossier (aucun autre chemin d'écriture)", 'os.path.join(PD.DONNEES, RESUME)' in src and 'RESUME = "corriger-resume.json"' in src)
verif("AllDebrid invisible, dossiers de la station IA invisibles", all(x in cles(S, "InaccessiblePaths")[0] for x in ("-/srv/media/debrid", "-/etc/autre-service", "-/srv/autre-service-secrets")))
caps = cles(S, "CapabilityBoundingSet")[0].split()
verif("garde « fichier ouvert » gardée entière : CAP_SYS_PTRACE, /proc et /dev non masqués, pas d'espace d'utilisateurs", "CAP_SYS_PTRACE" in caps
      and "CAP_DAC_OVERRIDE" in caps and not any(cles(S, k) for k in ("ProtectProc", "ProcSubset", "PrivateUsers", "PrivatePIDs", "PrivateDevices", "PrivateNetwork")),
      caps)
verif("pas de capacité d'administration (CAP_SYS_ADMIN, CAP_NET_ADMIN, CAP_CHOWN…)", set(caps) <= {"CAP_DAC_OVERRIDE", "CAP_DAC_READ_SEARCH", "CAP_FOWNER",
                                                                                              "CAP_SYS_PTRACE"}, caps)
verif("réseau : boucle locale, box et socket de Docker", cles(S, "RestrictAddressFamilies") == ["AF_UNIX AF_INET AF_INET6 AF_NETLINK"])
kit = lire(os.path.join(SCRIPTS, "..", "installation", "serveur", "kit.py"))
verif("kit : minuterie classée propre à la station (PROPRES_STATION)", '"media-pistes-defaut-lot.timer": "' in kit.split("PROPRES_STATION = {")[1].split("\n}")[0])
plan = lire(ICI + "/planning-nuit-test.py")
_verr = plan.split("VERROUILLEES", 1)[1].split("]", 1)[0] if "VERROUILLEES" in plan else ""
verif("planning de nuit : unité inscrite (VERROUILLEES, HORAIRES_ATTENDUS 05:25)", '"media-pistes-defaut-lot"' in _verr and '"media-pistes-defaut-lot": ["05:25"]' in plan)
seules = [f for f in os.listdir(SCRIPTS) if f.endswith(".service") and "pistes-defaut-corriger.py" in lire(os.path.join(SCRIPTS, f))]
verif("une seule unité lance l'outil d'écriture", seules == ["media-pistes-defaut-lot.service"], seules)
if shutil.which("systemd-analyze") and os.path.exists("/srv/media-stack/scripts/qualite/pistes-defaut-corriger.py"):
    r = subprocess.run(["systemd-analyze", "verify", SCRIPTS + "/media-pistes-defaut-lot.service", SCRIPTS + "/media-pistes-defaut-lot.timer"],
                       capture_output=True, text=True, timeout=60)
    dit = [l for l in (r.stdout + r.stderr).splitlines() if "media-pistes-defaut-lot" in l]
    verif("systemd-analyze verify : rien à redire sur les deux fichiers", not dit, dit)
else:
    print("  info  systemd-analyze verify non lancé (outil ou /srv/media-stack absent)")

# ------------------------------------------------------------------------------------------------ fabrique
os.environ.update(PISTES_DEFAUT_DONNEES=DON, PISTES_DEFAUT_CORRIGER_DIR=JDIR, PISTES_DEFAUT_CORRIGER_GRAVES=GRAVES,
                  PISTES_DEFAUT_CORRIGER_ESSAI="1", PISTES_DEFAUT_RACINES=json.dumps(RACINES), PISTES_DEFAUT_CLE="cle-factice",
                  PISTES_DEFAUT_ENTENDUES=T + "/ecoute-absente.json")
for d in (BIB + "/movies", TF, TS, GRAVES, T + "/src", T + "/debrid", OUT):
    os.makedirs(d)
WAV = T + "/src/son.wav"
with wave.open(WAV, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000)
SRT = T + "/src/st.srt"
open(SRT, "w").write("1\n00:00:00,100 --> 00:00:00,900\nBonjour.\n")


def mkv(chemin, *pistes_):
    """pistes_ : (type son|st, langue, défaut, forcé, titre)."""
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    cmd = ["/usr/bin/mkvmerge", "-q", "-o", chemin]
    for ty, langue, defaut, force, titre in pistes_:
        cmd += ["--language", "0:" + langue, "--default-track-flag", "0:%d" % defaut, "--forced-display-flag", "0:%d" % force]
        if titre:
            cmd += ["--track-name", "0:" + titre]
        cmd.append(WAV if ty == "son" else SRT)
    subprocess.run(cmd, check=True, timeout=120)
    return chemin


def J(p):
    return json.loads(subprocess.run(["/usr/bin/mkvmerge", "-J", p], capture_output=True, text=True, timeout=120).stdout)


def flags(p):
    return [(t["type"][:3], t["properties"]["language"], t["properties"]["default_track"], t["properties"]["forced_track"]) for t in J(p)["tracks"]]


MULTI = (("son", "fre", 1, 0, "VFF"), ("son", "eng", 0, 0, "VO"), ("st", "fre", 1, 1, "FR Forced"), ("st", "fre", 0, 0, "FR Full"))
BON = [("aud", "fre", False, False), ("aud", "eng", True, False), ("sub", "fre", False, True), ("sub", "fre", True, False)]
F = {}
for i, cle in enumerate("abcdef"):                                                # six films à corriger, dans l'ordre du passage
    F[cle] = mkv(BIB + "/movies/%s (200%d)/%s (200%d).mkv" % (cle.upper(), i, cle.upper(), i), *MULTI)
F["m"] = mkv(BIB + "/movies/M (2011)/M (2011).mkv", ("son", "fre", 1, 0, ""), ("son", "eng", 0, 0, ""), ("st", "fre", 1, 1, "Forced"))   # pas de FR complet
F["t"] = mkv(TF + "/T (2012)/T (2012).mkv", *MULTI)                               # sur le « Trident »
F["z"] = mkv(BIB + "/movies/Z (2013)/Z (2013).mkv", ("son", "eng", 1, 0, ""), ("son", "fre", 0, 0, ""), ("st", "fre", 1, 0, "Full"))   # conforme
os.makedirs(BIB + "/movies/X (2014)"); F["x"] = BIB + "/movies/X (2014)/X (2014).mkv"
os.symlink("/mnt/debrid/essai-absent/X (2014).mkv", F["x"])                       # « sur AllDebrid » : lien (readlink seulement, jamais suivi)
CONT = {v: k for k, v in RACINES.items()}


def cont(h):
    for hote, c in CONT.items():
        if h.startswith(hote):
            return c + h[len(hote):]


FILMS = [{"title": "Film %s" % k.upper(), "year": 2000, "hasFile": True, "originalLanguage": {"name": "English"}, "genres": ["Action"],
          "movieFile": {"path": cont(F[k]), "size": 1000 + ord(k), "dateAdded": "2026-12-01T00:00:00Z"}} for k in sorted(F)]
ECRITURES = []


class Arr(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        b = json.dumps(FILMS if self.path.startswith("/radarr/movie") else []).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def _autre(self):
        ECRITURES.append((self.command, self.path)); self.send_response(405); self.end_headers()
    do_POST = do_PUT = do_DELETE = do_PATCH = _autre


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Arr); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]
# faux ffprobe : même forme de sortie que ffprobe, tirée de mkvmerge -J de la copie d'essai ; chaque appel est tracé
FAUX_FF, TRACE = OUT + "/faux-ffprobe.py", OUT + "/ffprobe.trace"
open(FAUX_FF, "w").write('''import json, subprocess, sys
RACINES, TRACE = %r, %r
c = sys.argv[-1]
open(TRACE, "a").write(c + "\\n")
h = next((v + c[len(k):] for k, v in RACINES.items() if c.startswith(k)), c)
j = json.loads(subprocess.run(["/usr/bin/mkvmerge", "-J", h], capture_output=True, text=True).stdout or "{}")
out = []
for t in j.get("tracks") or []:
    ty = {"audio": "audio", "subtitles": "subtitle"}.get(t.get("type"))
    p = t.get("properties") or {}
    if ty:
        out.append({"index": t["id"], "codec_type": ty, "codec_name": t.get("codec"), "tags": {"language": p.get("language"), "title": p.get("track_name")},
                    "disposition": {"default": int(bool(p.get("default_track"))), "forced": int(bool(p.get("forced_track"))), "comment": 0, "hearing_impaired": 0}})
print(json.dumps({"streams": out}))
sys.exit(0 if out else 1)
''' % (RACINES, TRACE))
KODI = OUT + "/kodi.json"
open(KODI, "w").write("[]")
ENV = dict(os.environ, PISTES_DEFAUT_RADARR_URL=URL + "/radarr", PISTES_DEFAUT_SONARR_URL=URL + "/sonarr",
           PISTES_DEFAUT_FFPROBE=json.dumps([sys.executable, FAUX_FF]), PISTES_DEFAUT_CORRIGER_KODI=KODI)


def lancer(*a, env=None):
    r = subprocess.run([sys.executable, "-I", "-B", SCRIPT] + list(a), capture_output=True, text=True, env=env or ENV, timeout=300)
    return r.returncode, r.stdout + r.stderr


def nuit(n, env=None):
    """Les arguments mêmes de l'unité, ${PISTES_LOT_N} remplacé."""
    return lancer(*ex[0].split("pistes-defaut-corriger.py ")[1].replace("${PISTES_LOT_N}", str(n)).split(), env=env)


def trace():
    return open(TRACE).read().splitlines() if os.path.exists(TRACE) else []


def resume():
    return json.load(open(RESUME, encoding="utf-8"))


def etat():
    """Empreinte de toutes les vidéos d'essai (taille, date, contenu)."""
    out = {}
    for r, _d, fs in os.walk(T):
        if r.startswith((DON, JDIR, OUT)):
            continue
        for f in fs:
            p = os.path.join(r, f)
            if not os.path.islink(p):
                s = os.stat(p); out[p] = (s.st_size, s.st_mtime_ns, open(p, "rb").read())
    return out


def journaux():
    return sorted(f for f in os.listdir(JDIR) if f.startswith("journal-")) if os.path.isdir(JDIR) else []


# ------------------------------------------------------------------------------------------------ 2. passage de nuit
print("2. passage de nuit : cache rafraîchi, lot borné, résumé")
verif("au départ : ni cache, ni résumé, ni journal", not os.path.exists(DON) and not os.path.exists(JDIR))
c, o = nuit(2)
R = resume()
verif("première nuit, lot de 2 : code 0, 2 corrigés", c == 0 and "bilan --appliquer : 2 corrigé(s), 0 refus ou échec(s), sur 2 fichier(s) pris" in o, o)
verif("le cache a été rafraîchi AVANT le lot : les 9 fichiers locaux lus par ffprobe", len(trace()) == 9 and os.path.exists(DON + "/cache.json"), trace())
verif("le fichier sur AllDebrid (lien) n'a jamais été lu", cont(F["x"]) not in trace() and not any("debrid" in l or "/X " in l for l in trace()), trace())
verif("les deux premiers dans l'ordre sont corrigés (VO + français complet par défaut), les suivants intacts",
      flags(F["a"]) == BON and flags(F["b"]) == BON and flags(F["c"]) != BON and flags(F["t"]) != BON, (flags(F["a"]), flags(F["c"])))
verif("--exiger-st-fr : le film sans sous-titre français complet est laissé", flags(F["m"]) == [("aud", "fre", True, False), ("aud", "eng", False, False),
                                                                                             ("sub", "fre", True, True)], flags(F["m"]))
verif("résumé écrit : 2 corrigés, 0 refus, 5 restants (7 à corriger), lot de nuit, code 0, journal cité",
      (R["corriges"], R["refus"], R["echecs"], R["restants"], R["nuit"], R["limite"], R["code"], R["saute"]) == (2, 0, 0, 5, True, 2, 0, "")
      and R["journal"] and os.path.exists(R["journal"]) and len(journaux()) == 1, R)
verif("résumé : une ligne lisible (corrigés, refus, restants), la même sur la sortie", "\n" not in R["ligne"] and re.match(
    r"^Pistes par défaut \(lot de nuit, \d\d/\d\d \d\d:\d\d\) : 2 corrigé\(s\), 0 refus, 5 restant\(s\)$", R["ligne"]) is not None
    and ("résumé : " + R["ligne"]) in o, R["ligne"])
verif("le dossier de données ne contient que le cache, le verrou et le résumé", sorted(os.listdir(DON)) == [".verrou", "cache.json", "corriger-resume.json"],
      os.listdir(DON))
n0 = len(trace())
c, o = nuit(2)
R = resume()
verif("deuxième nuit : les 2 corrigés de la veille sont relus (retirés du cache), puis les 2 suivants corrigés ; 3 restants",
      c == 0 and trace()[n0:] == [cont(F["a"]), cont(F["b"])] and flags(F["c"]) == BON and flags(F["d"]) == BON and flags(F["e"]) != BON
      and (R["corriges"], R["restants"]) == (2, 3), (trace()[n0:], R))
c, o = nuit(40)
R = resume()
verif("lot de 40 (valeur de l'unité) : tout le reste est corrigé, Trident compris ; 0 restant", c == 0 and (R["corriges"], R["refus"], R["restants"]) == (3, 0, 0)
      and all(flags(F[k]) == BON for k in "abcdeft"), R)
avant = etat(); nj = len(journaux())
c, o = nuit(40)
R = resume()
verif("nuit suivante : rien à corriger, code 0, aucune vidéo touchée, pas de journal de plus", c == 0 and "rien à corriger" in o and etat() == avant
      and len(journaux()) == nj and R["corriges"] == 0 and R["restants"] == 0 and R["ligne"].endswith(": rien à corriger, 0 restant(s)"), R)
verif("Radarr et Sonarr : GET seulement", ECRITURES == [], ECRITURES)

# ------------------------------------------------------------------------------------------------ 3. refus de garde
print("3. un fichier refusé ne prend pas la place d'un autre")
for k in "abcdef":
    os.remove(F[k]); mkv(F[k], *MULTI)                                           # remis « à corriger » ; le cache est en retard, comme en vrai
shutil.rmtree(DON)
with open(F["a"], "rb") as tenu:                                                 # le premier du lot est ouvert par un lecteur
    c, o = nuit(2)
R = resume()
verif("premier fichier ouvert par un autre processus : refusé, les deux suivants corrigés quand même", "fichier ouvert par" in o and flags(F["a"]) != BON
      and flags(F["b"]) == BON and flags(F["c"]) == BON and flags(F["d"]) != BON, o)
verif("un refus de garde n'est pas un échec de l'unité : code 0, compté au résumé (2 corrigés, 1 refus, 4 restants)", c == 0
      and (R["corriges"], R["refus"], R["echecs"], R["restants"]) == (2, 1, 0, 4) and "2 corrigé(s), 1 refus, 4 restant(s)" in R["ligne"], (c, R))
tenus = [open(F[k], "rb") for k in "ade"]
c, o = nuit(2)
for f in tenus:
    f.close()
R = resume()
verif("autant de refus que le lot : le passage s'arrête là (borné), code 0", c == 0 and (R["corriges"], R["refus"]) == (0, 2) and flags(F["f"]) != BON
      and "sur 2 fichier(s) pris" in o, (o, R))

# ------------------------------------------------------------------------------------------------ 4. la box
print("4. la box lit")
avant = etat(); n0 = len(trace()); nj = len(journaux()); cache_avant = open(DON + "/cache.json").read()
open(KODI, "w").write('[{"playerid": 1, "type": "video"}]')
c, o = nuit(40)
R = resume()
verif("la box lit : code 3 (passage sauté pour systemd), rien de lu (ni ffprobe ni cache), rien d'écrit, pas de journal", c == 3 and "ARRÊT : la box lit" in o
      and etat() == avant and len(trace()) == n0 and len(journaux()) == nj and open(DON + "/cache.json").read() == cache_avant, o)
verif("résumé : passage sauté, restants du dernier compte", R["saute"] == "la box lit" and R["code"] == 3 and R["corriges"] == 0
      and "passage sauté, la box lit, 4 restant(s) au dernier compte" in R["ligne"], R)
open(KODI, "w").write('{"error": "x"}')
c, o = nuit(40)
verif("réponse anormale de la box : code 1 (échec notifié), rien d'écrit", c == 1 and "réponse anormale de la box" in o and etat() == avant
      and resume()["code"] == 1, o)
open(KODI, "w").write("[]")

# ------------------------------------------------------------------------------------------------ 5. pannes, usage, passage à la main
print("5. cache non rafraîchi, échec de vérification, usage, passage à la main")
os.makedirs(DON, exist_ok=True)
with open(DON + "/.verrou", "w") as v:                                           # un rapport pistes-defaut.py « en cours » : le rafraîchissement échoue
    fcntl.flock(v, fcntl.LOCK_EX)
    c, o = nuit(1)
R = resume()
verif("cache non rafraîchi : dit, le passage continue sur le cache existant (fichier relu avant écriture), code 0", c == 0 and "cache non rafraîchi (code 2" in o
      and R["corriges"] == 1 and flags(F["a"]) == BON and "cache non rafraîchi" in R["ligne"], (o, R))
FAUX = OUT + "/faux-mkvpropedit.py"
open(FAUX, "w").write('''import subprocess, sys
sys.exit(subprocess.run(["/usr/bin/mkvpropedit"] + sys.argv[1:] + ["--edit", "track:a1", "--set", "flag-forced=1"]).returncode)
''')
jd = J(F["d"])
c, o = nuit(5, env=dict(ENV, PISTES_DEFAUT_CORRIGER_MKVPROPEDIT=json.dumps([sys.executable, FAUX])))
R = resume()
verif("un drapeau imprévu a changé : retour immédiat, arrêt du passage, code 1 (échec notifié), résumé « ÉCHEC »", c == 1 and "retour immédiat fait" in o
      and J(F["d"]) == jd and (R["corriges"], R["echecs"], R["code"]) == (0, 1, 1) and "1 ÉCHEC(S) de vérification" in R["ligne"], (o[-600:], R))
for a in (("--nuit",), ("--nuit", "--limite", "2"), ("--appliquer", "--nuit"), ("--appliquer", "--nuit", "--limite", "2", "--fichier", F["d"]),
          ("--retour", "x", "--nuit")):
    c, o = lancer(*a)
    verif("usage refusé (code 2) : %s" % " ".join(a[:4]), c == 2 and flags(F["d"]) != BON, (c, o[-300:]))
c, o = lancer("--appliquer", "--limite", "1", "--exiger-st-fr")
R = resume()
verif("passage à la main : même résumé, dit « à la main », --limite compte les fichiers pris comme avant", c == 0 and R["nuit"] is False and R["corriges"] == 1
      and "Pistes par défaut (passage à la main, " in R["ligne"] and R["restants"] == 2, R)
c, o = lancer("--appliquer", "--fichier", F["e"])
R = resume()
verif("fichier désigné : restants non comptés", c == 0 and R["restants"] is None and "restant" not in R["ligne"] and flags(F["e"]) == BON, R)
c, o = lancer("--simuler", "--resume")
verif("une simulation ne touche pas au résumé", c == 0 and resume() == R)
verif("fins de ligne LF (unité, minuterie, outil, essai)", not any("\r" in x for x in (S, TI, src, lire(os.path.abspath(__file__)))))

if not os.environ.get("ESSAI_GARDER"): shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
