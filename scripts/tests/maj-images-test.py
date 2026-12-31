#!/usr/bin/env python3
"""maj-images-20261229 : scripts/maj-images.py contre un faux docker, un faux registre, de fausses API et un dépôt git temporaire (jamais la pile).
usage : maj-images-test.py              tous les scénarios
        maj-images-test.py --mutations [MOT]  (environ 15 min) casse une à une les gardes de l'outil (copies) et vérifie que les scénarios le voient"""
import hashlib, http.server, json, os, shutil, signal, sqlite3, subprocess, sys, tempfile, threading, time, urllib.parse

ICI = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PILE = os.environ.get("MEDIA_STACK_RACINE", ICI)
OUTIL = os.environ.get("MAJ_IMAGES_OUTIL", PILE + "/scripts/maj-images.py")
ok = ko = 0
MIDI = time.mktime((2026, 12, 29, 11, 0, 0, 0, 0, -1))
H = lambda x: "sha256:" + hashlib.sha256(x.encode()).hexdigest()
APPLIS = {"radarr": ("lscr.io/linuxserver/radarr", "7.1.2"), "sonarr": ("lscr.io/linuxserver/sonarr", "4.0.20"),
          "prowlarr": ("lscr.io/linuxserver/prowlarr", "3.2.1"), "bazarr": ("lscr.io/linuxserver/bazarr", "1.6.2"),
          "homepage": ("ghcr.io/gethomepage/homepage", "v2.10.0"), "ntfy": ("binwiederhier/ntfy", "v2.38.4"),
          "samba": ("crazymax/samba", "4.23.8"), "decypharr": ("cy01/blackhole", "v2.7.2")}


def verifier(m, c, info=""):
    global ok, ko
    if c:
        ok += 1
        print("ok    " + m)
    else:
        ko += 1
        print("ÉCHEC " + m + ((" : " + str(info)[-1500:]) if info != "" else ""))


# faux docker : l'état des conteneurs est un fichier ; « up » migre la base, tombe malade, ou tue l'outil selon scenario.json
FAUX_DOCKER = r'''#!/usr/bin/env python3
import json, os, re, signal, sqlite3, sys
B = os.environ["FAUX_BASE"]; a = sys.argv[1:]
open(B + "/docker.log", "a").write(" ".join(a) + "\n")
E = json.load(open(B + "/conteneurs.json")); S = json.load(open(B + "/scenario.json"))
def fin(c=0, m=""):
    json.dump(E, open(B + "/conteneurs.json", "w"))
    if m: print(m, file=sys.stderr)
    sys.exit(c)
def tuer(quoi):
    if S.get("tuer") == quoi:
        S.pop("tuer"); json.dump(S, open(B + "/scenario.json", "w")); json.dump(E, open(B + "/conteneurs.json", "w"))
        os.kill(os.getppid(), signal.SIGKILL); sys.exit(1)
if a[0] == "inspect":
    c = E.get(a[-1])
    if not c: fin(1, "absent")
    print(json.dumps([{"Config": {"Image": c["image"], "Labels": {"org.opencontainers.image.version": re.search(r":([^@:]+)@", c["image"]).group(1)}},
                       "State": {"Running": c["marche"], "Health": {"Status": c["sante"]}}}])); fin()
if a[0] == "pull":
    if S.get("apres_pull") == "lecture": S["lecture"] = True; json.dump(S, open(B + "/scenario.json", "w"))
    fin(1 if S.get("pull_ko") else 0, "pull ko" if S.get("pull_ko") else "")
if a[0] == "stop":
    E[a[1]]["marche"] = False; tuer("stop"); fin()
f = a[a.index("-f") + 1]; t = open(f).read()
if "config" in a: fin(1 if S.get("config_ko") else 0, "compose invalide" if S.get("config_ko") else "")
if "up" in a:
    assert a[-2] == "--no-deps" and a[-3] == "-d", a
    app = a[-1]; img = re.search(r"\n  %s:\n(?:    .*\n)*?    image: (\S+)" % app, t).group(1); v = re.search(r":v?([^@:]+)@", img).group(1)
    if S.get("tuer_version") == v: tuer("avant-up")
    x = S.get(v, {}); c = E["media-" + app]; c.update(image=img, marche=True, sante=x.get("sante", "healthy"))
    db = "%s/pile/config/%s/%s.db" % (B, app, app)
    if os.path.exists(db):
        k = sqlite3.connect(db)
        if x.get("migre"): k.execute("create table if not exists nouvelle(x)"); k.execute("insert into VersionInfo values(999)")
        if x.get("reglage"): k.execute("update reglages set v='0'")
        k.commit(); n = k.execute("select max(Version) from VersionInfo").fetchone()[0]; k.close()
        if n == 999 and not x.get("migre"): c["sante"] = "unhealthy"        # comme en vrai : l'ancienne version refuse une base plus récente
    if x.get("verrou"): open(B + "/pile/DEMANDES-VERROU", "w").write("autre session\n")
    if x.get("autrui"): open(B + "/pile/compose.yaml", "a").write("# travail d'une autre session\n")
    if S.get("tuer_version") == v: tuer("apres-up")
    fin(1 if x.get("up_ko") else 0, "up ko" if x.get("up_ko") else "")
fin(1, "commande inattendue " + " ".join(a))
'''


class Banc:
    """Une pile complète et jetable : dépôt, compose, bases, services."""
    def __init__(self, nom, tags=None, notes=None, scenario=None, ages=None):
        self.nom, self.d = nom, tempfile.mkdtemp(prefix="maj-images-")
        self.p, self.recus, self.maintenant = self.d + "/pile", [], MIDI
        self.tags, self.notes, self.ages = tags or {}, notes or {}, ages or {}
        self.scenario(**(scenario or {}))
        os.makedirs(self.p + "/scripts")
        os.makedirs(self.p + "/secrets")
        os.makedirs(self.d + "/bin")
        shutil.copy(PILE + "/scripts/poser-sur-main.py", self.p + "/scripts/")
        open(self.p + "/scripts/diun-preparer.py", "w").write("import sys; open(%r, 'a').write('diun\\n')\n" % (self.d + "/diun.log"))
        open(self.p + "/secrets/apps.env", "w").write("NTFY_TOKEN=faux\nKODI_WEB_USER=u\nKODI_WEB_PASSWORD=p\n")
        for a in ("radarr", "sonarr", "prowlarr"):
            open(self.p + "/secrets/%s.env" % a, "w").write("%s__AUTH__APIKEY=faux-%s\n" % (a.upper(), a))
        open(self.p + "/secrets/homepage.env", "w").write("HOMEPAGE_VAR_BAZARR_KEY=faux-bazarr\n")
        lignes, self.img = ["name: media", "x-commun: &commun", "  restart: unless-stopped", "", "services:"], {}
        for a, (dep, v) in APPLIS.items():
            self.img[a] = "%s:%s@%s" % (dep, v, H(a + v))
            lignes += ["  %s:" % a, "    <<: *commun", "    image: " + self.img[a], "    container_name: media-" + a, "    volumes: [ ./config/%s:/config ]" % a, ""]
        lignes += ["  demandes:", "    image: python:3.13.11-alpine3.23@" + H("py"), "    container_name: media-demandes", "  trailers:", "    image: media-trailers:actuel", "",
                   "networks:", "  media-net:", "    name: media-net", ""]
        open(self.p + "/compose.yaml", "w").write("\n".join(lignes))
        json.dump({"media-" + a: {"image": i, "marche": True, "sante": "healthy"} for a, i in self.img.items()}, open(self.d + "/conteneurs.json", "w"))
        for a in APPLIS:
            c = self.p + "/config/" + a
            os.makedirs(c)
            if a in ("radarr", "sonarr", "prowlarr", "ntfy"):
                k = sqlite3.connect("%s/%s.db" % (c, a))
                k.executescript("pragma journal_mode=wal; create table VersionInfo(Version int); insert into VersionInfo values(243);"
                                "create table reglages(k, v); insert into reglages values('recycleBinCleanupDays', '14');")
                k.commit()
                k.close()
            open(c + "/config.xml", "w").write("<Config><Port>1</Port></Config>\n")
        os.makedirs(self.p + "/config/bazarr/db")
        os.makedirs(self.p + "/config/bazarr/config")
        shutil.copy(self.p + "/config/radarr/radarr.db", self.p + "/config/bazarr/db/bazarr.db")
        open(self.p + "/config/bazarr/config/config.yaml", "w").write("general: {}\n")
        open(self.d + "/bin/docker", "w").write(FAUX_DOCKER)
        os.chmod(self.d + "/bin/docker", 0o755)
        open(self.p + "/.gitignore", "w").write("/config/\n/secrets/\nDEMANDES-VERROU\n")
        self.srv = [self._serveur(a) for a in ("radarr", "sonarr", "prowlarr", "bazarr", "homepage", "registre", "kodi", "ntfy")]
        port = {s.nom: s.server_address[1] for s in self.srv}
        reg = "http://127.0.0.1:%d" % port["registre"]
        self.env = {"PATH": self.d + "/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": self.d, "FAUX_BASE": self.d, "MEDIA_STACK_RACINE": self.p,
                    "MAJ_IMAGES_ETAT": self.d + "/etat", "MAJ_IMAGES_SAUV": self.d + "/sauv", "MAJ_IMAGES_VERROU": self.d + "/verrou", "MAJ_IMAGES_REGISTRE": reg,
                    "MAJ_IMAGES_GITHUB": reg, "MAJ_IMAGES_NTFY": "http://127.0.0.1:%d/" % port["ntfy"], "MAJ_IMAGES_SANTE_S": "2", "MAJ_IMAGES_PAUSE_S": "0.05",
                    "MAJ_IMAGES_PORTS": " ".join("%s=%d" % (a, port[a]) for a in ("radarr", "sonarr", "prowlarr", "bazarr", "homepage")),
                    "KODI_RPC_HOTE": "127.0.0.1:%d" % port["kodi"], "BOX_ABSENCE_INTERRUPTEUR": self.d + "/BOX-ABSENTE", "BOX_ABSENCE_ETAT": self.d + "/absence",
                    "LIB_COMMUN_SYSTEMCTL": "/bin/true", "POSER_JOURNAL": self.d + "/poses.jsonl", "GIT_CONFIG_NOSYSTEM": "1", "NTFY_ESSAI": "1"}
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("-c", "user.name=e", "-c", "user.email=e@exemple.invalid", "commit", "-qm", "départ")

    def scenario(self, **k):
        json.dump(k, open(self.d + "/scenario.json", "w"))

    def sc(self):
        return json.load(open(self.d + "/scenario.json"))

    def git(self, *a):
        return subprocess.run(["git", "-C", self.p] + list(a), env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def _serveur(self, nom):
        b = self

        class G(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def rendre(self, x, code=200):
                c = x if isinstance(x, bytes) else json.dumps(x).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(c)))
                self.end_headers()
                self.wfile.write(c)

            def do_POST(self):
                corps = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if nom == "kodi":
                    s = b.sc()
                    return self.rendre(b"pas du json" if s.get("box_illisible") else {"id": 1, "result": [{"playerid": 1}] if s.get("lecture") else []})
                if nom == "ntfy" and not b.sc().get("ntfy_ko"):
                    b.recus.append((self.headers.get("Title"), corps.decode(), self.path))
                    return self.rendre({})
                b.ecrits = getattr(b, "ecrits", []) + [nom + self.path]          # tout POST vers une appli est une faute
                self.rendre({}, 500)

            def do_GET(self):
                r = b.reponse(nom, urllib.parse.urlsplit(self.path).path, self.headers)
                self.rendre({} if r is None else r, 404 if r is None else 200)
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), G)
        s.nom = nom
        threading.Thread(target=s.serve_forever, args=(0.01,), daemon=True).start()
        return s

    def reponse(self, nom, ch, h):
        s = self.sc()
        if nom == "ntfy":
            return b""
        if nom == "registre":
            if ch.startswith("/repos/"):
                app = {"radarr": "radarr", "sonarr": "sonarr", "prowlarr": "prowlarr", "bazarr": "bazarr", "homepage": "homepage", "ntfy": "ntfy"}[ch.split("/")[3].lower()]
                return [{"tag_name": v, "body": t, "prerelease": False} for v, t in self.notes.get(app, [])]
            if ch == "/token":
                return {"token": "x"}
            depot, _, reste = ch[4:].partition("/tags/") if "/tags/" in ch else ch[4:].partition("/manifests/") if "/manifests/" in ch else ch[4:].partition("/blobs/")
            app = next(a for a, (d, _) in APPLIS.items() if d.endswith(depot))
            if s.get("registre_ko") == app:
                return b"<html>"
            if "/tags/" in ch:
                return {"tags": [APPLIS[app][1], "latest", "7.9.9-develop", "develop-9.9.9"] + self.tags.get(app, [])}
            if "/manifests/" in ch:
                return self.manifeste(app, reste)
            v = bytes.fromhex(reste.split(":")[1]).decode().strip("\0")
            t = self.ages.get(v, 10)
            return {"created": t if isinstance(t, str) else time.strftime("%Y-%m-%dT%H:%M:%S.123456789Z", time.gmtime(MIDI - t * 86400))}
        c = json.load(open(self.d + "/conteneurs.json"))["media-" + nom]
        v = c["image"].split("@")[0].rsplit(":", 1)[1]
        x = s.get(v.lstrip("v"), {})
        if not c["marche"] or s.get("muette") == nom:
            return None
        ch = ch.replace("/api/v3/", "").replace("/api/v1/", "").replace("/api/", "")
        if nom == "homepage":
            return b"up" if ch == "healthcheck" else [{"name": "G", "services": [{"name": "Tuile"}]}]
        if h.get("X-Api-Key") != "faux-" + nom:
            return None
        if nom == "bazarr":
            four = x.get("fournisseurs", ["gestdown", "yify", "tsukihime"])
            return {"system/status": {"data": {"bazarr_version": v}}, "system/health": {"data": [{"object": o, "issue": i} for o, i in x.get("sante_bazarr", [])]},
                    "providers": {"data": [{"name": n} for n in four]}, "system/languages/profiles": [], "system/jobs": {"data": []},
                    "system/settings": {"general": {"utf8_encode": x.get("utf8", True), "enabled_providers": four, "external_webhook_password": "x"}}}.get(ch)
        base = sqlite3.connect("file:%s/config/%s/%s.db?mode=ro" % (self.p, nom, nom), uri=True)
        jours = base.execute("select v from reglages").fetchone()[0]
        base.close()
        neuf = {"champAjoute": 1} if v != APPLIS[nom][1] else {}
        return {"system/status": {"version": x.get("version_api", v) + ".11103"}, "health": [{"source": "UpdateCheck", "type": "warning"}] + ([{"source": "X", "type": "error"}] if x.get("alerte") else []),
                "command": [{"name": "RssSync", "status": "started"}] if s.get("commande") == nom else [{"name": "RssSync", "status": "completed"}],
                "queue": {"totalRecords": 1, "records": [{"trackedDownloadState": s["file"][1]}]} if s.get("file", [0])[0] == nom else {"totalRecords": 0, "records": []},
                "config/mediamanagement": dict(neuf, recycleBinCleanupDays=jours), "config/naming": {"a": 1}, "config/downloadclient": {}, "config/indexer": {},
                "indexer": [{"id": 1, "name": "I", "enable": True, "enableRss": not x.get("indexeur")}], "downloadclient": [{"id": 1, "name": "C", "enable": True}],
                "rootfolder": [{"path": "/data", "accessible": True, "freeSpace": time.time()}], "qualityprofile": [], "customformat": [], "notification": [], "applications": [],
                "indexerstatus": [{"indexerId": 1}] if x.get("site_en_panne") else [], "movie": [{}] * (50 if x.get("perte") else 100), "series": [{}] * 5}.get(ch)

    def manifeste(self, app, ref):
        """index -> manifeste amd64 -> configuration dont l'empreinte porte la version (pour retrouver l'âge)."""
        m = lambda v: json.dumps({"config": {"digest": "sha256:" + v.encode().ljust(32, b"\0").hex()}}).encode()
        connus = [APPLIS[app][1]] + self.tags.get(app, [])
        for v in connus:
            if ref == "sha256:" + hashlib.sha256(m(v)).hexdigest():
                return m(v)
            if ref == v:
                return json.dumps({"manifests": [{"digest": "sha256:" + hashlib.sha256(m(v)).hexdigest(), "platform": {"architecture": "amd64", "os": "linux"}}]}).encode()

    def empreinte(self, app, v):
        return "sha256:" + hashlib.sha256(self.manifeste(app, v)).hexdigest()

    def lancer(self, *a, **env):
        r = subprocess.run([sys.executable, "-I", OUTIL] + list(a), env=dict(self.env, MAJ_IMAGES_MAINTENANT=str(self.maintenant), **env), capture_output=True, text=True, timeout=90)
        self.sortie = r.stdout + r.stderr
        return r.returncode

    def etat(self):
        try:
            return json.load(open(self.d + "/etat/etat.json"))
        except FileNotFoundError:
            return {}

    def compose(self):
        return open(self.p + "/compose.yaml").read()

    def tourne(self, a="radarr"):
        return json.load(open(self.d + "/conteneurs.json"))["media-" + a]

    def docker_log(self):
        try:
            return open(self.d + "/docker.log").read()
        except FileNotFoundError:
            return ""

    def base(self, a="radarr"):
        k = sqlite3.connect("%s/config/%s/%s.db" % (self.p, a, a))
        r = k.execute("select max(Version) from VersionInfo").fetchone()[0], k.execute("select v from reglages").fetchone()[0]
        k.close()
        return r

    def propre(self):
        return self.git("status", "--porcelain") == ""

    def intact(self):
        """Rien n'a bougé : ni conteneur, ni compose, ni commit, ni sauvegarde laissée."""
        return (self.tourne()["image"] == self.img["radarr"] and self.img["radarr"] in self.compose() and self.git("rev-list", "--count", "main") == "1"
                and " up " not in self.docker_log() and not (os.path.isdir(self.d + "/sauv") and os.listdir(self.d + "/sauv")))

    def fermer(self):
        for s in self.srv:
            s.shutdown()
            s.server_close()
        shutil.rmtree(self.d, ignore_errors=True)


CORRECTIF = {"radarr": [("v7.1.3.11200", "* abc Fixed: une erreur de lecture des noms de fichiers\n* def Fix typo")]}
NEUF = dict(tags={"radarr": ["7.1.3"]}, notes=CORRECTIF)
SCENARIOS = []


def scenario(f):
    SCENARIOS.append(f)
    return f


def banc(f, **k):
    return Banc(f.__name__, **dict(NEUF, **k))


@scenario
def succes(f):
    b = banc(f, tags={"radarr": ["7.1.3"], "homepage": ["v2.10.1"]}, notes=dict(CORRECTIF, homepage=[("v2.10.1", "Fix: une tuile ne s'affichait plus du tout")]))
    avant = b.compose()
    c = b.lancer("--simuler")
    verifier("simulation : dit la mise à jour, n'écrit rien", c == 0 and "mettrait à jour radarr en 7.1.3" in b.sortie and b.intact() and not os.path.exists(b.d + "/etat") and "pull" not in b.docker_log(), b.sortie)
    c = b.lancer("--appliquer")
    v = "lscr.io/linuxserver/radarr:7.1.3@" + b.empreinte("radarr", "7.1.3")
    verifier("succès : Radarr tourne en 7.1.3, étiquette et empreinte épinglées", c == 0 and b.tourne()["image"] == v and v in b.compose(), b.sortie)
    verifier("succès : compose.yaml commité, une seule ligne changée, rien de modifié ne reste", b.propre() and b.git("show", "--stat", "--format=", "main").count("|") == 1
             and [x for x in zip(avant.split("\n"), b.compose().split("\n")) if x[0] != x[1]] == [("    image: " + b.img["radarr"], "    image: " + v)])
    verifier("succès : une seule appli par passage", b.tourne("homepage")["image"] == b.img["homepage"] and b.docker_log().count(" up ") == 1)
    d = b.d + "/sauv/" + os.listdir(b.d + "/sauv")[0]
    verifier("succès : sauvegarde relue (base, config.xml, compose.yaml d'avant)", sqlite3.connect(d + "/config/radarr.db").execute("select v from reglages").fetchone()[0] == "14"
             and os.path.exists(d + "/config/config.xml") and open(d + "/compose.yaml.avant").read() == avant)
    verifier("succès : aucun secret dans le relevé d'avant ni l'état", "faux-" not in open(d + "/avant.json").read() + json.dumps(b.etat()))
    verifier("succès : notification envoyée, liste de Diun régénérée", len(b.recus) == 1 and "7.1.3" in b.recus[0][1] and os.path.exists(b.d + "/diun.log"), b.recus)
    verifier("ordre : config, pull, puis up", [x in l for x, l in zip(("config --quiet", "pull", " up "), [l for l in b.docker_log().splitlines() if "inspect" not in l])] == [True] * 3, b.docker_log())
    b.lancer("--appliquer")
    verifier("passage suivant : l'appli d'après (Homepage)", ":v2.10.1@" in b.tourne("homepage")["image"], b.sortie)
    b.lancer("--appliquer")
    verifier("puis plus rien à faire", "rien à mettre à jour" in b.sortie and b.docker_log().count(" up ") == 2, b.sortie)
    verifier("aucune écriture vers une API (pas de test d'indexeur)", not getattr(b, "ecrits", []), getattr(b, "ecrits", []))
    c = b.lancer("--retour", "radarr")
    verifier("--retour à la main : ancienne image, commit inverse, version plus retentée", c == 0 and b.tourne()["image"] == b.img["radarr"] and b.propre()
             and "7.1.3" in b.etat()["echecs"]["radarr"], b.sortie)
    return b


@scenario
def sante_mauvaise(f):
    b = banc(f, scenario={"7.1.3": {"sante": "unhealthy"}})
    c = b.lancer("--appliquer")
    verifier("échec de santé : ancienne image remise et saine, compose.yaml propre", c == 0 and b.tourne() == {"image": b.img["radarr"], "marche": True, "sante": "healthy"}
             and b.img["radarr"] in b.compose() and b.propre() and b.git("rev-list", "--count", "main") == "3", b.sortie)
    verifier("échec de santé : base non migrée, donc non restaurée", "configuration restaurée" not in b.sortie)
    verifier("échec de santé : prévenu clairement, sur le téléphone", len(b.recus) == 1 and "revenu en 7.1.2" in b.recus[0][1], b.recus)
    n = b.docker_log().count(" up ")
    b.lancer("--appliquer")
    verifier("échec de santé : cette version n'est plus retentée", b.docker_log().count(" up ") == n and "rien à mettre à jour" in b.sortie, b.sortie)
    c = b.lancer("--accorder", "radarr", "7.1.3")
    b.scenario()
    b.lancer("--appliquer")
    verifier("un accord explicite permet de retenter", c == 0 and ":7.1.3@" in b.tourne()["image"], b.sortie)
    return b


@scenario
def ecarts_attendus(f):
    """Bazarr 1.6.3 (30/12/2026) : Gestdown renommé Subvault, et une alerte pour une protection nouvelle. Déclarés pour cette version ; tout le reste annule toujours."""
    hote = ("Host name checking disabled", "general.allowed_hosts is empty, so Bazarr answers requests for any host name")
    bon = {"fournisseurs": ["subvault", "yify", "tsukihime"], "sante_bazarr": [hote]}
    for dit, v, x, garde in (("les deux écarts déclarés : gardée", "1.6.3", bon, True),
                             ("Gestdown disparu sans remplaçant : annulée", "1.6.3", dict(bon, fournisseurs=["yify", "tsukihime"]), False),
                             ("un autre fournisseur perdu : annulée", "1.6.3", dict(bon, fournisseurs=["subvault", "yify"]), False),
                             ("un autre réglage changé : annulée", "1.6.3", dict(bon, utf8=False), False),
                             ("une autre alerte : annulée", "1.6.3", dict(bon, sante_bazarr=[hote, ("Sonarr", "injoignable")]), False),
                             ("les mêmes écarts dans une autre version : annulée", "1.6.4", bon, False)):
        b = banc(f, tags={"bazarr": [v]}, notes={}, scenario={v: x})
        c = b.lancer("--accorder", "bazarr", v)
        c += b.lancer("--appliquer")
        fin = b.tourne("bazarr")
        verifier("Bazarr, " + dit, c == 0 and fin["sante"] == "healthy" and b.propre()
                 and (":%s@" % v in fin["image"] if garde else fin["image"] == b.img["bazarr"] and v in b.etat()["echecs"]["bazarr"]), b.sortie)
        b.fermer()


@scenario
def site_en_panne(f):
    """Un site d'indexation qui tombe (ou revient) pendant la mise à jour de Prowlarr n'est pas un défaut de la nouvelle version."""
    for sens, x in (("tombe", {"3.2.2": {"site_en_panne": True}}), ("revient", {"3.2.1": {"site_en_panne": True}})):
        b = banc(f, tags={"prowlarr": ["3.2.2"]}, notes={"prowlarr": [("v3.2.2", "Fixed: une erreur d'affichage dans la liste des indexeurs")]}, scenario=x)
        c = b.lancer("--appliquer")
        verifier("Prowlarr : un site qui %s ne fait pas annuler la mise à jour" % sens, c == 0 and ":3.2.2@" in b.tourne("prowlarr")["image"] and "retour arrière" not in b.sortie, b.sortie)
        b.fermer()


@scenario
def controles(f):
    for nom, x, mot in (("version inattendue", {"version_api": "7.1.2"}, "au lieu de"), ("nouvelle alerte grave", {"alerte": True}, "alerte grave"),
                        ("indexeur désactivé", {"indexeur": True}, "indexeurs"), ("titres perdus", {"perte": True}, "titres perdus"), ("up en échec", {"up_ko": True}, "up ko"),
                        ("réglage perdu (corbeille à 14 jours)", {"reglage": True, "migre": True}, "recycleBinCleanupDays")):
        b = banc(f, scenario={"7.1.3": x})
        c = b.lancer("--appliquer")
        verifier("contrôle : %s -> retour" % nom, c == 0 and mot in b.sortie and b.tourne()["image"] == b.img["radarr"] and b.tourne()["sante"] == "healthy" and b.base() == (243, "14"), b.sortie)
        b.fermer()


@scenario
def migration(f):
    b = banc(f, scenario={"7.1.3": {"migre": True, "sante": "unhealthy"}})
    st = os.stat(b.p + "/config/radarr/radarr.db")
    c = b.lancer("--appliquer")
    s2 = os.stat(b.p + "/config/radarr/radarr.db")
    verifier("migration puis échec : base d'avant restaurée, ancienne version saine", c == 0 and b.base() == (243, "14") and b.tourne()["sante"] == "healthy" and "configuration restaurée" in b.sortie, b.sortie)
    verifier("migration : droits et propriétaire remis, base migrée gardée pour examen", (st.st_uid, st.st_gid, st.st_mode) == (s2.st_uid, s2.st_gid, s2.st_mode)
             and os.path.exists(b.d + "/sauv/" + os.listdir(b.d + "/sauv")[0] + "/apres-maj/radarr.db"))
    verifier("migration : l'appli est arrêtée avant la restauration", b.docker_log().index("stop media-radarr") < b.docker_log().rindex(" up "))
    b.fermer()
    b = banc(f, scenario={"7.1.3": {"migre": True}})
    b.lancer("--appliquer")
    verifier("migration réussie : gardée", b.base()[0] == 999 and ":7.1.3@" in b.tourne()["image"], b.sortie)
    c = b.lancer("--retour", "radarr")
    verifier("--retour refusé sans --restaurer-base si la base a migré", c == 1 and "--restaurer-base" in b.sortie and ":7.1.3@" in b.tourne()["image"], b.sortie)
    c = b.lancer("--retour", "radarr", "--restaurer-base")
    verifier("--retour --restaurer-base : base et image d'avant", c == 0 and b.base()[0] == 243 and b.tourne() == {"image": b.img["radarr"], "marche": True, "sante": "healthy"}, b.sortie)
    return b


@scenario
def retour_rate(f):
    b = banc(f, scenario={"7.1.3": {"sante": "unhealthy"}, "7.1.2": {"sante": "unhealthy"}})
    c = b.lancer("--appliquer")
    e = b.etat()
    verifier("retour raté : code 1, bloqué, alerte urgente", c == 1 and e["bloque"]["appli"] == "radarr" and not e["en_cours"] and "Il faut intervenir" in b.recus[-1][1], b.sortie)
    verifier("retour raté : la configuration a aussi été remise en dernier recours", "configuration restaurée" in b.sortie)
    n = b.docker_log().count(" up ")
    b.lancer("--appliquer")
    verifier("retour raté : plus aucune mise à jour ensuite", "bloqué" in b.sortie and b.docker_log().count(" up ") == n, b.sortie)
    b.scenario()
    c = b.lancer("--retour", "radarr")
    verifier("retour raté puis --retour : débloqué", c == 0 and not b.etat()["bloque"] and b.tourne()["sante"] == "healthy", b.sortie)
    return b


@scenario
def pas_automatique(f):
    b = banc(f, ages={"7.1.3": 2.9})
    b.lancer("--appliquer")
    verifier("version de moins de 3 jours : rien", b.intact() and "rien à mettre à jour" in b.sortie, b.sortie)
    b.lancer("--simuler")
    verifier("version trop récente : la simulation le dit", "trop récente (2.9 j sur 3)" in b.sortie, b.sortie)
    b.maintenant += 0.2 * 86400                                                             # 15:48 : 3,1 jours
    b.lancer("--appliquer")
    verifier("délai passé : prise", ":7.1.3@" in b.tourne()["image"], b.sortie)
    b.fermer()
    b = banc(f, tags={"radarr": ["7.1.3", "7.1.4"]}, ages={"7.1.4": 1}, notes={"radarr": CORRECTIF["radarr"] + [("v7.1.4.1", "Fixed: autre chose encore de petit")]})
    b.lancer("--appliquer")
    verifier("7.1.4 trop récente, 7.1.3 mûre : 7.1.3", ":7.1.3@" in b.tourne()["image"], b.sortie)
    b.fermer()
    for nom, k in (("date de fabrication absente", {"ages": {"7.1.3": ""}}), ("date de fabrication fantaisiste (1970)", {"ages": {"7.1.3": "1970-01-01T00:00:00Z"}}),
                   ("notes introuvables", {"notes": {}}), ("notes vides", {"notes": {"radarr": [("v7.1.3.1", " ")]}}),
                   ("notes qui annoncent une nouveauté", {"notes": {"radarr": [("v7.1.3.1", "* abc New: éditions Redux et Encore reconnues")]}}),
                   ("registre illisible", {"scenario": {"registre_ko": "radarr"}}), ("version de développement", {"tags": {"radarr": ["7.1.3-develop"]}})):
        b = banc(f, **k)
        c = b.lancer("--appliquer")
        verifier("%s : rien n'est pris, pas d'échec" % nom, c == 0 and b.intact(), b.sortie)
        b.fermer()


@scenario
def majeure(f):
    b = banc(f, tags={"radarr": ["7.2.0"], "samba": ["4.23.9"], "decypharr": ["v2.7.3"], "ntfy": ["v2.38.5"]},
             notes={"radarr": [("v7.2.0.1", "Fixed: seulement des correctifs dans ce texte")], "ntfy": [("v2.38.5", "Fixed: seulement des correctifs dans ce texte")]})
    b.lancer("--appliquer")
    verifier("2e nombre changé, et appli hors liste automatique : préparés, pas appliqués", b.intact(), b.sortie)
    verifier("préparé : une notification avec version et lien", len(b.recus) == 1 and "radarr 7.2.0 (https://github.com/Radarr/Radarr/releases/tag/v7.2.0.1)" in b.recus[0][1] and "ntfy v2.38.5" in b.recus[0][1]
             and "samba" not in b.recus[0][1], b.recus)
    b.lancer("--appliquer")
    verifier("préparé : annoncé une seule fois", len(b.recus) == 1)
    b.lancer("--etat")
    verifier("--etat : version, empreinte et lien", b.empreinte("radarr", "7.2.0") in b.sortie and "À décider : radarr 7.2.0" in b.sortie, b.sortie)
    refus = [b.lancer("--accorder", *x) for x in (("samba", "4.23.9"), ("decypharr", "v2.7.3"), ("demandes", "3.14.0"), ("trailers", "1.2.3"), ("radarr", "7.0.3"), ("radarr", "7.3.0"))]
    verifier("accord refusé : Samba, Decypharr, python, image locale, version plus ancienne ou inexistante", refus == [1] * 6 and not b.etat()["accords"], refus)
    c = b.lancer("--accorder", "radarr", "7.2.0")
    verifier("accord noté, rien n'est encore fait", c == 0 and b.intact())
    b.lancer("--appliquer")
    verifier("accordée : appliquée au passage suivant, accord consommé", ":7.2.0@" in b.tourne()["image"] and not b.etat()["accords"], b.sortie)
    b.lancer("--accorder", "ntfy", "v2.38.5")
    b.lancer("--appliquer")
    verifier("accordée : appli sans contrôle propre (conteneur sain, base sauvegardée)", ":v2.38.5@" in b.tourne("ntfy")["image"]
             and any(os.path.exists("%s/sauv/%s/config/ntfy.db" % (b.d, x)) for x in os.listdir(b.d + "/sauv")), b.sortie)
    return b


@scenario
def gardes(f):
    b = banc(f)
    cas = [("lecture en cours sur la box", {"lecture": True}, "lecture en cours"), ("réponse de la box illisible", {"box_illisible": True}, "box muette"),
           ("téléchargement en cours (Radarr)", {"file": ["radarr", "downloading"]}, "en cours"), ("import en cours (Sonarr)", {"file": ["sonarr", "importing"]}, "en cours"),
           ("file illisible", {"muette": "sonarr"}, "ne répond pas"), ("tâche en cours", {"commande": "prowlarr"}, "travaille")]
    for nom, s, mot in cas:
        b.scenario(**s)
        c = b.lancer("--appliquer")
        verifier("reporté sans échec : " + nom, c == 0 and b.intact() and "reporté" in b.sortie and mot in b.sortie, b.sortie)
    b.scenario()
    c = b.lancer("--appliquer", KODI_RPC_HOTE="127.0.0.1:1")
    verifier("reporté sans échec : box muette", c == 0 and b.intact() and "box muette" in b.sortie, b.sortie)
    for nom, h, mot in (("soir (20:00)", 9, "hors de la journée"), ("nuit (03:00)", 16, "plage interdite")):
        b.maintenant = MIDI + h * 3600
        c = b.lancer("--appliquer")
        verifier("reporté sans échec : " + nom, c == 0 and b.intact() and mot in b.sortie, b.sortie)
    b.maintenant = MIDI
    open(b.d + "/faux-systemctl", "w").write("#!/bin/sh\nprintf 'Id=x\\nActiveState=activating\\nSubState=start\\nMainPID=0\\n'\n")
    os.chmod(b.d + "/faux-systemctl", 0o755)
    b.lancer("--appliquer", LIB_COMMUN_SYSTEMCTL=b.d + "/faux-systemctl")
    verifier("reporté : sauvegarde de nuit encore en cours", b.intact() and "tourne" in b.sortie, b.sortie)
    open(b.d + "/faux-systemctl", "w").write("#!/bin/sh\ncase \"$*\" in *media-bazarr-*) printf 'Id=x\\nActiveState=activating\\nSubState=start\\nMainPID=0\\n';; "
                                             "*) printf 'Id=x\\nActiveState=inactive\\nSubState=dead\\nMainPID=0\\n';; esac\n")
    b.lancer("--appliquer", LIB_COMMUN_SYSTEMCTL=b.d + "/faux-systemctl")
    verifier("reporté : un passage media-bazarr-* écrit dans Bazarr", b.intact() and "media-bazarr-*.service tourne" in b.sortie, b.sortie)
    open(b.p + "/DEMANDES-VERROU", "w").write("autre session\n")
    b.lancer("--appliquer")
    verifier("reporté : DEMANDES-VERROU pris", b.intact() and "DEMANDES-VERROU" in b.sortie and os.path.exists(b.p + "/DEMANDES-VERROU"), b.sortie)
    os.unlink(b.p + "/DEMANDES-VERROU")
    t = b.compose()
    open(b.p + "/compose.yaml", "a").write("# travail d'une autre session\n")
    b.lancer("--appliquer")
    verifier("reporté : compose.yaml modifié par autrui, son travail intact", b.compose() == t + "# travail d'une autre session\n" and b.tourne()["image"] == b.img["radarr"] and "autre session" in b.sortie
             and "pull" not in b.docker_log(), b.sortie)
    b.git("checkout", "--", "compose.yaml")
    b.lancer("--attente", "radarr", "bascule", "manuelle")
    b.lancer("--appliquer")
    verifier("en attente (bascule manuelle) : pas touchée", b.intact() and "en attente (bascule manuelle)" in b.sortie, b.sortie)
    b.lancer("--reprendre", "radarr")
    e = json.load(open(b.d + "/conteneurs.json"))
    json.dump(dict(e, **{"media-radarr": dict(e["media-radarr"], image="autre:1.2.3@" + H("z"))}), open(b.d + "/conteneurs.json", "w"))
    b.lancer("--appliquer")
    verifier("reporté : le conteneur ne tourne pas sur l'image de compose.yaml", " up " not in b.docker_log() and "bascule en cours" in b.sortie, b.sortie)
    json.dump(e, open(b.d + "/conteneurs.json", "w"))
    open(b.d + "/BOX-ABSENTE", "w").close()
    b.lancer("--appliquer", KODI_RPC_HOTE="127.0.0.1:1")
    verifier("pause d'absence posée, départ non constaté : reporté", b.intact() and "pas encore constaté" in b.sortie, b.sortie)
    b.scenario(apres_pull="lecture")
    os.unlink(b.d + "/BOX-ABSENTE")
    b.lancer("--appliquer")
    verifier("lecture commencée pendant le téléchargement de l'image : reporté", b.intact() and "pull" in b.docker_log() and "lecture en cours" in b.sortie, b.sortie)
    b.scenario(pull_ko=True)
    c = b.lancer("--appliquer")
    verifier("image introuvable : échec dit, rien de changé", c == 1 and b.intact(), b.sortie)
    b.scenario(config_ko=True)
    c = b.lancer("--appliquer")
    verifier("compose refusé par docker : échec dit, rien de changé", c == 1 and b.intact(), b.sortie)
    b.scenario()
    p = b.p + "/config/radarr/radarr.db"
    for x in ("", "-wal", "-shm"):
        if os.path.exists(p + x):
            os.rename(p + x, p + x + ".cote")
    k = sqlite3.connect(p)                                                                   # base abîmée : lisible par l'API factice, mauvaise au contrôle
    k.executescript("pragma page_size=1024; create table VersionInfo(Version int); insert into VersionInfo values(243); create table reglages(k, v); insert into reglages values('a','14');"
                    "create table gros(x); create index i on gros(x);" + "".join("insert into gros values(%d);" % n for n in range(2000)))
    k.commit()
    n = k.execute("select rootpage from sqlite_master where name='i'").fetchone()[0]
    k.close()
    with open(p, "r+b") as g:
        g.seek((n - 1) * 1024 + 12)
        g.write(os.urandom(200))
    c = b.lancer("--appliquer")
    verifier("sauvegarde qui échoue au contrôle d'intégrité : on ne commence pas", c == 1 and " up " not in b.docker_log() and b.git("rev-list", "--count", "main") == "1", b.sortie)
    b.fermer()
    b = banc(f)
    open(b.d + "/BOX-ABSENTE", "w").close()
    os.makedirs(b.d + "/absence")
    open(b.d + "/absence/absence-constatee", "w").close()
    b.lancer("--appliquer", KODI_RPC_HOTE="127.0.0.1:1")
    verifier("box partie (absence constatée) : la mise à jour passe", ":7.1.3@" in b.tourne()["image"], b.sortie)
    return b


@scenario
def verrou(f):
    import fcntl
    b = banc(f)
    with open(b.d + "/verrou", "w") as g:
        fcntl.flock(g, fcntl.LOCK_EX)
        c, d = b.lancer("--appliquer"), b.lancer("--accorder", "radarr", "7.1.3")
        verifier("verrou pris : passage reporté (0), commande humaine 75", (c, d) == (0, 75) and b.intact() and "déjà en cours" in b.sortie, (c, d, b.sortie))
    verifier("sans argument ou argument inconnu : usage, code 2, rien d'écrit", [b.lancer(), b.lancer("--help"), b.lancer("--accorder", "radarr")] == [2, 2, 2] and not os.path.exists(b.d + "/etat"))
    return b


@scenario
def pose_genee_au_retour(f):
    for x, nom in (("verrou", "DEMANDES-VERROU pris"), ("autrui", "compose.yaml modifié par autrui")):
        b = banc(f, scenario={"7.1.3": {"sante": "unhealthy", x: True}})
        c = b.lancer("--appliquer")
        verifier("retour avec %s : l'ancienne version tourne quand même" % nom, c == 0 and b.tourne() == {"image": b.img["radarr"], "marche": True, "sante": "healthy"}
                 and "radarr" in b.etat()["compose_a_remettre"], b.sortie)
        if x == "autrui":
            verifier("le travail de l'autre session est intact", b.compose().endswith("# travail d'une autre session\n"))
            b.lancer("--appliquer")
            verifier("tant qu'il est là, l'outil attend", "à remettre" in b.sortie and b.etat()["compose_a_remettre"], b.sortie)
            b.git("checkout", "--", "compose.yaml")
        else:
            os.unlink(b.p + "/DEMANDES-VERROU")
        b.lancer("--appliquer")
        verifier("passage suivant : compose.yaml remis et commité", b.img["radarr"] in b.compose() and b.propre() and not b.etat()["compose_a_remettre"], b.sortie)
        b.fermer()


@scenario
def coupure(f):
    for quand in ("avant-up", "apres-up"):
        b = banc(f, scenario={"tuer": quand, "tuer_version": "7.1.3"})
        c = b.lancer("--appliquer")
        verifier("coupure %s : l'état dit où on en était" % quand, c == -signal.SIGKILL and b.etat()["en_cours"]["phase"] == "demarrage")
        b.maintenant = MIDI + 9 * 3600
        c = b.lancer("--appliquer")
        verifier("coupure %s : reprise menée au bout, même hors de la journée" % quand, c == 0 and ":7.1.3@" in b.tourne()["image"] and not b.etat()["en_cours"] and b.propre(), b.sortie)
        b.fermer()
    b = banc(f, scenario={"tuer": "stop", "7.1.3": {"sante": "unhealthy", "migre": True}})
    b.lancer("--appliquer")
    verifier("coupure pendant le retour : phase « retour »", b.etat()["en_cours"]["phase"] == "retour" and not b.tourne()["marche"])
    c = b.lancer("--appliquer")
    verifier("coupure pendant le retour : retour terminé, base restaurée", c == 0 and b.base()[0] == 243 and b.tourne()["sante"] == "healthy" and b.tourne()["image"] == b.img["radarr"] and b.propre(), b.sortie)
    b.fermer()
    b = banc(f, scenario={"tuer": "avant-up", "tuer_version": "7.1.3"})
    b.lancer("--appliquer")
    e = b.etat()
    neuf = b.compose()
    e["en_cours"]["phase"] = "pose"
    json.dump(e, open(b.d + "/etat/etat.json", "w"))
    open(b.p + "/compose.yaml", "w").write(neuf.replace(e["en_cours"]["nouvelle"], e["en_cours"]["ancienne"]))    # main avancé, fichier pas encore écrit
    b.git("add", "compose.yaml")
    c = b.lancer("--appliquer")
    verifier("coupure au milieu de la pose (main avancé, fichier non écrit) : fichier remis, reprise", c == 0 and b.compose() == neuf and b.propre() and ":7.1.3@" in b.tourne()["image"], b.sortie)
    b.fermer()
    b = banc(f, scenario={"tuer": "avant-up", "tuer_version": "7.1.3"})
    b.lancer("--appliquer")
    e = b.etat()
    e["en_cours"]["reprises"] = 3
    json.dump(e, open(b.d + "/etat/etat.json", "w"))
    c = b.lancer("--appliquer")
    verifier("trois reprises coupées : bloqué et prévenu, pas de boucle", c == 1 and b.etat()["bloque"] and "Coupée trois fois" in b.recus[-1][1], b.sortie)
    return b


@scenario
def ntfy_en_panne(f):
    b = banc(f, scenario={"ntfy_ko": True, "7.1.3": {"sante": "unhealthy"}})
    c = b.lancer("--appliquer")
    verifier("notification en panne : le retour se fait, le message est gardé", c == 0 and b.tourne()["image"] == b.img["radarr"] and len(b.etat()["messages"]) == 1 and not b.recus, b.sortie)
    b.scenario()
    b.lancer("--appliquer")
    verifier("ntfy revenu : le message part, une seule fois", len(b.recus) == 1 and not b.etat()["messages"] and "revenu en 7.1.2" in b.recus[0][1], b.recus)
    b.lancer("--appliquer")
    verifier("et n'est pas répété", len(b.recus) == 1)
    return b


MUTATIONS = [("délai de 3 jours", "DELAI_J = 3 ", "DELAI_J = 0 "), ("notes de version", "        elif not f[\"correctif\"]:", "        elif False:"),
             ("2e nombre", "if x[0][:2] == ici[:2]][-3:]", "][-3:]"), ("lecture en cours", "\"lecture en cours sur la box\" if isinstance(lecteurs, list)", "\"\" if isinstance(lecteurs, list)"),
             ("box muette", "etat = \"box muette (%s)\" % type(e).__name__", "etat = \"\""), ("file de téléchargement", "if (actifs or ", "if (False and "),
             ("gardes relues après le pull", "    g = gardes()                                     # le téléchargement a pu durer", "    g = []"),
             ("compose.yaml d'autrui", "compose_disque() != compose_main() and ajoute", "False and ajoute"), ("mise en attente", "        if a in att:\n            dire(", "        if False:\n            dire("),
             ("contrôle d'intégrité", "fetchone()[0] != \"ok\"", "fetchone()[0] == \"jamais\""), ("restauration de la base migrée", "                restaurer(c[\"config\"], c[\"dossier\"])", "                pass"),
             ("contrôle des réglages", "    if ecarts:", "    if False:"), ("version attendue", "    if not re.match(re.escape(attendu)", "    if False and not re.match(re.escape(attendu)"),
             ("alertes graves", "    if nouvelles:", "    if False:"), ("version ratée non retentée", "        if f[\"version\"] in echecs:", "        if False:"),
             ("liste noire", "    if appli in JAMAIS:", "    if False:"), ("message gardé si ntfy en panne", "            reste.append(m)", "            pass"),
             ("reprise après coupure", "    if et[\"en_cours\"]:\n        return reprendre(et)", "    if False:\n        return 0"), ("plage 02:30-04:45", "INTERDIT = (\"02:30\", \"04:45\")", "INTERDIT = (\"00:00\", \"00:00\")"),
             ("blocage après retour raté", "    if et[\"bloque\"]:\n        dire(", "    if False:\n        dire("), ("bascule en cours", "    if not c or c[\"image\"] != s[\"image\"]:", "    if False:")]


def mutations(mot=""):
    """Chaque garde retirée doit faire échouer au moins un scénario."""
    source, vues, liste = open(PILE + "/scripts/maj-images.py", encoding="utf-8").read(), 0, [x for x in MUTATIONS if mot in x[0]]
    for nom, a, m in liste:
        with tempfile.TemporaryDirectory(prefix="maj-mut-") as d:
            for x in ("lib_commun.py", "nuit_calme.py"):
                shutil.copy(PILE + "/scripts/" + x, d)
            assert source.count(a) == 1, "mutation « %s » : texte trouvé %d fois" % (nom, source.count(a))
            open(d + "/maj-images.py", "w", encoding="utf-8").write(source.replace(a, m))
            r = subprocess.run([sys.executable, "-I", os.path.abspath(__file__)], env=dict(os.environ, MAJ_IMAGES_OUTIL=d + "/maj-images.py"), capture_output=True, text=True)
            rouges = [l for l in r.stdout.splitlines() if l.startswith("ÉCHEC")]
            vues += bool(rouges)
            print("%s mutation « %s » : %d vérification(s) rouge(s)%s" % ("vue   " if rouges else "RATÉE ", nom, len(rouges), " ; " + rouges[0][6:90] if rouges else ""), flush=True)
    print("=> %d mutations sur %d vues par les essais" % (vues, len(liste)))
    return 0 if vues == len(liste) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--mutations"]:
        sys.exit(mutations(*sys.argv[2:3]))
    for f in SCENARIOS:
        print("-- " + f.__name__, flush=True)
        try:
            b = f(f)
            if b:
                b.fermer()
        except Exception as e:                       # un scénario qui casse est un échec, pas la fin de la série
            verifier("%s : erreur %s" % (f.__name__, type(e).__name__), False, e)
    print("=> %d vérifications, %d échec(s)" % (ok + ko, ko))
    sys.exit(1 if ko else 0)
