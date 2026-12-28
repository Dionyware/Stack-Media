#!/usr/bin/env python3
"""acces-services-test.py (acces-services-20261226, lot J) : accès par le tailnet, corps de requête de la porte, attentes bornées, bandes-annonces
entières, limiteurs d'essais par client réel, sondes /pret. ESSAIS HORS LIGNE : aucun service réel, aucun conteneur, aucun réseau hors 127.0.0.1.

  - VRAIE porte (config/porte/app/porte.py) en sous-processus devant une FAUSSE page qui vérifie l'en-tête signé avec le VRAI bloc
    pwa-flux-20261223 de config/demandes/app/serveur.py et classe l'adresse avec la VRAIE fonction client_local() (passerelle 172.31.90.1) ;
  - VRAI gestionnaire de config/trailers/app/serveur.py (yt-dlp remplacé, dossiers temporaires). media-stream : hors lot (config/stream non touché) ;
  - audits-20261227 (I7.7) : redémarrage des services maison (porte, mobile-flux, trailers, relais de l'assistant) lancés en processus locaux :
    SIGTERM pendant une requête, fin propre, relance et reprise de l'état persistant (fichiers des services lus, jamais modifiés).
Lancer : unshare -n (lo levé) puis python3 -I acces-services-test.py. ACCES_PILE=<dossier> : essayer une autre copie de la pile (état « avant »).
Code de retour : 0 tout vert, 1 au moins un échec."""
import hashlib, hmac, http.client, importlib.util, ipaddress, json, os, re, socket, struct, subprocess, sys, tempfile, threading, time, types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.environ.get("ACCES_PILE") or os.path.abspath(os.path.join(ICI, "..", ".."))
D = tempfile.mkdtemp(prefix="acces-services-")
OK, KO = [0], []


def verif(nom, cond, detail=""):
    OK[0] += 1
    print(("  ok    " if cond else "  ÉCHEC ") + nom + ("" if cond or not detail else " : " + str(detail)[:200]), flush=True)
    if not cond:
        KO.append(nom)


def essai(nom, f):
    """Une vérification qui ne doit jamais faire tomber la suite (état « avant » : fonction absente, attente sans fin)."""
    try:
        r = f()
        verif(nom, bool(r[0]) if isinstance(r, tuple) else bool(r), r[1] if isinstance(r, tuple) and len(r) > 1 else "")
    except Exception as e:      # noqa
        verif(nom, False, "%s: %s" % (type(e).__name__, str(e)[:150]))


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def requete(port, methode, chemin, entetes=None, corps=None, delai=8):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=delai)
    c.request(methode, chemin, body=corps, headers=entetes or {})
    r = c.getresponse()
    b = r.read()
    c.close()
    return r.status, dict((k.lower(), v) for k, v in r.getheaders()), b


def charger(nom, chemin, env):
    os.environ.update(env)
    sp = importlib.util.spec_from_file_location(nom, chemin)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


# ============================================================ 1. porte : tailnet, corps, /pret
print("— porte (vraie porte, fausse page avec le vrai contrôle de signature et la vraie client_local)")
SECRET = "s" * 40
src = open(os.path.join(PILE, "config", "demandes", "app", "serveur.py"), encoding="utf-8").read()
srv = types.ModuleType("serveur_bloc")
srv.__dict__.update({"hmac": hmac, "hashlib": hashlib, "ipaddress": ipaddress, "time": time, "threading": threading, "SECRET": SECRET.encode(),
                     "log": lambda m: None, "E": {}, "os": os})
exec(src[src.index("# pwa-flux-20261223:debut"):src.index("# pwa-flux-20261223:fin")], srv.__dict__)
# vraie classification de la page (serveur.py : _LOCAUX et client_local), passerelle Docker de la pile
m_loc = re.search(r"^_LOCAUX = .*$", src, re.M).group(0)
m_cl = re.search(r"^def client_local\(ip(?:, entetes=None)?\):\n(?:    .*\n)+", src, re.M).group(0)
m_mq = re.search(r"^_MARQUES_RELAIS = \((?:.*\n)+?.*\)\n", src, re.M)          # reprise-20261227 (absent avant)
exec(m_loc + "\n" + (m_mq.group(0) if m_mq else "") + m_cl, srv.__dict__)
srv._PASSERELLE = ipaddress.ip_address("172.31.90.1")
CLE_PORTE = srv.PORTE_CLE.decode()


class Page(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def parse_request(self):
        ok = super().parse_request()
        if ok:
            srv.porte_client(self)
        return ok

    def repondre(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        ip = self.client_address[0]
        try:
            loc = srv.client_local(ip, self.headers)        # reprise-20261227 : les marques de `tailscale serve` comptent aussi côté page
        except TypeError:
            loc = srv.client_local(ip)                      # état « avant »
        self.repondre({"ip": ip, "local": loc, "porte": getattr(self, "_porte", False), "xff": self.headers.get("X-Forwarded-For")})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        b = self.rfile.read(n) if n else b""
        self.repondre({"recu": len(b), "ip": self.client_address[0]})


P_PAGE, P_PORTE, P_DIST = port_libre(), port_libre(), port_libre()
page = ThreadingHTTPServer(("127.0.0.1", P_PAGE), Page)
page.daemon_threads = True
threading.Thread(target=page.serve_forever, daemon=True).start()
PORTE = os.path.join(PILE, "config", "porte", "app", "porte.py")
env_porte = dict(os.environ, PORTE_AMONT="http://127.0.0.1:%d" % P_PAGE, PORTE_PORT=str(P_PORTE), PORTE_PORT_TLS=str(port_libre()), PORTE_SECRET=CLE_PORTE,
                 PORTE_PORT_DISTANT=str(P_DIST), PORTE_ATTENTE_S="2", PORTE_CORPS_DELAI_S="2", PORTE_GROS_ATTENTE_S="0.5", PORTE_GROS_CORPS_SIMULTANES="2", PORTE_TAILNET_CONFIANCE="100.99.0.1, 100.99.0.x",
                 TLS_CRT=D + "/absent.crt", TLS_KEY=D + "/absent.key", PORTE_RESEAUX_LOCAUX="127.0.0.0/8")
porte = subprocess.Popen([sys.executable, "-I", PORTE], env=env_porte, stdout=open(D + "/porte.log", "w"), stderr=subprocess.STDOUT)
for _ in range(50):
    try:
        socket.create_connection(("127.0.0.1", P_PORTE), 0.2).close()
        break
    except OSError:
        time.sleep(0.1)
time.sleep(0.3)
TS = "station.essai-tailnet.ts.net:8484"


def vue(entetes, port=None):
    st, h, b = requete(port or P_PORTE, "GET", "/w/qui", entetes)
    return json.loads(b) if st == 200 else {"statut": st}


try:
    r = vue({"Host": "127.0.0.1:8480"})
    verif("station (127.0.0.1, sans marque de relais) : toujours locale, sans mot de passe", r.get("local") is True and r.get("porte") is True, r)
    r = vue({"Host": "10.0.0.10:8480"})
    verif("station par son adresse de la maison : locale", r.get("local") is True, r)
    r = vue({"Host": TS, "X-Forwarded-For": "100.101.102.103", "X-Forwarded-Proto": "https", "Tailscale-User-Login": "proprietaire@exemple"})
    verif("tailnet (tailscale serve : X-Forwarded-For, Tailscale-User-Login) : PAS local, adresse Tailscale transmise",
          r.get("local") is False and r.get("ip") == "100.101.102.103", r)
    r = vue({"Host": TS, "X-Forwarded-For": "10.0.0.5"})
    verif("tailnet qui prétend venir de la maison (X-Forwarded-For 10.0.0.5) : adresse « distante inconnue », pas locale",
          r.get("local") is False and r.get("ip") == "192.0.2.1", r)
    r = vue({"Host": TS})
    verif("nom Tailscale sans aucun en-tête de relais : pas local", r.get("local") is False, r)
    r = vue({"Host": "station:8480"})
    verif("nom court Tailscale : pas local", r.get("local") is False, r)
    r = vue({"Host": "10.0.0.10:8480", "X-Forwarded-For": "100.64.9.9"})
    verif("Host de la maison forgé depuis le tailnet (X-Forwarded-For présent) : pas local", r.get("local") is False and r.get("ip") == "100.64.9.9", r)
    r = vue({"Host": "127.0.0.1:8480", "X-Porte-Client": "10.0.0.5;0;%d;%s" % (time.time(), "0" * 32)})
    verif("en-tête X-Porte-Client forgé par le client : retiré (adresse de la station gardée)", r.get("ip") == "127.0.0.1", r)
    r = vue({"Host": "127.0.0.1:8480"}, P_DIST)
    verif("écoute dédiée au tailnet (PORTE_PORT_DISTANT) : tout y est distant, même sans en-tête", r.get("local") is False and r.get("ip") == "192.0.2.1", r)
    r = vue({"Host": TS, "X-Forwarded-For": "100.99.0.1", "Tailscale-User-Login": "proprietaire@exemple"})
    verif("appareil du tailnet listé dans PORTE_TAILNET_CONFIANCE : gardé sans mot de passe (marques retirées vers la page)",
          r.get("local") is True and r.get("xff") is None, r)
    r = vue({"Host": TS, "X-Forwarded-For": "100.99.0.1"}, P_DIST)
    verif("même appareil par l'écoute dédiée au tailnet : distant (la liste ne vaut que pour le relais)", r.get("local") is False, r)
    r = vue({"Host": TS, "X-Forwarded-For": "100.99.0.2", "Tailscale-User-Login": "proprietaire@exemple"})
    verif("appareil du tailnet NON listé : pas local", r.get("local") is False and r.get("ip") == "100.99.0.2", r)
    st, _, _ = requete(P_PORTE, "GET", "/__porte/etat", {"Host": TS, "X-Forwarded-For": "100.101.102.103"})
    st2, _, _ = requete(P_PORTE, "GET", "/__porte/etat", {"Host": "127.0.0.1:8480"})
    verif("/__porte/etat : refusé au tailnet (404), lisible depuis la station", st == 404 and st2 == 200, (st, st2))
except Exception as e:      # noqa
    verif("porte : classement des origines", False, "%s %s" % (type(e).__name__, e))


def signe(ip):
    t = int(time.time())
    return "%s;1;%d;%s" % (ip, t, srv.porte_signer("client", ip, "1", t))


def t_page_seule():
    """Ancienne porte (adresse du relais signée, en-têtes de `tailscale serve` transmis) : la page seule refuse déjà le « local »."""
    a = requete(P_PAGE, "GET", "/w/qui", {"X-Porte-Client": signe("172.31.90.1"), "X-Forwarded-For": "100.101.102.103",
                                          "Tailscale-User-Login": "proprietaire@exemple"})
    b = requete(P_PAGE, "GET", "/w/qui", {"X-Porte-Client": signe("172.31.90.1")})
    c = requete(P_PAGE, "GET", "/w/qui", {"X-Porte-Client": signe("10.0.0.5"), "X-Forwarded-For": "100.1.1.1"})
    ra, rb, rc = (json.loads(x[2]) for x in (a, b, c))
    return ra["local"] is False and rb["local"] is True and rc["local"] is True, (ra, rb, rc)


essai("page seule (porte d'avant) : passerelle + marques de tailscale serve -> pas locale ; station sans marque et maison inchangées", t_page_seule)


# --- corps de requête
def corps_annonce(n):
    s = socket.create_connection(("127.0.0.1", P_PORTE), 5)
    s.settimeout(5)
    s.sendall(b"POST /w/x HTTP/1.1\r\nHost: 127.0.0.1:8480\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % n)
    return s


def lire_statut(s, delai=5):
    s.settimeout(delai)
    d = b""
    while b"\r\n\r\n" not in d:
        b = s.recv(4096)
        if not b:
            break
        d += b
    s.close()
    m = re.match(rb"HTTP/1\.[01] (\d{3})", d)
    return int(m.group(1)) if m else None, d


def t_413():
    t0 = time.time()
    st, d = lire_statut(corps_annonce(16 * 1024 * 1024), 4)      # corps annoncé, jamais envoyé
    return st == 413 and time.time() - t0 < 2, (st, round(time.time() - t0, 2))


essai("corps de 16 Mio annoncé : refusé 413 AVANT lecture (aucun octet attendu)", t_413)
essai("corps de 5 Mio : refusé 413 (plafond 4 Mio)", lambda: (lambda st: (st == 413, st))(lire_statut(corps_annonce(5 * 1024 * 1024), 4)[0]))


def t_gros():
    tenus = [corps_annonce(1024 * 1024) for _ in range(2)]
    for s in tenus:
        s.sendall(b"x" * 1000)        # corps commencés : deux jetons « gros corps » tenus
    time.sleep(0.4)
    t0 = time.time()
    st, d = lire_statut(corps_annonce(1024 * 1024), 9)
    petit = requete(P_PORTE, "POST", "/w/x", {"Host": "127.0.0.1:8480", "Content-Type": "application/json"}, b"{}" * 100)
    for s in tenus:
        s.close()
    return st == 503 and b"Retry-After" in d and petit[0] == 200, (st, d[:120], petit[0], round(time.time() - t0, 1))


essai("trois gros corps à la fois : le troisième reçoit 503 + Retry-After, un petit corps passe toujours", t_gros)


def t_lent():
    s = corps_annonce(200 * 1024)
    t0 = time.time()
    try:
        for _ in range(12):
            s.sendall(b"x" * 10)
            time.sleep(0.4)
    except OSError:
        pass
    st, _ = lire_statut(s, 6)
    return st == 400 and time.time() - t0 < 8, (st, round(time.time() - t0, 1))


essai("corps envoyé au goutte-à-goutte : coupé (400) après PORTE_CORPS_DELAI_S, le jeton est rendu", t_lent)
essai("après les refus : un gros corps complet est relayé (jetons bien rendus)",
      lambda: (lambda r: (r[0] == 200 and json.loads(r[2])["recu"] == 300000, r[0]))(
          requete(P_PORTE, "POST", "/w/x", {"Host": "127.0.0.1:8480", "Content-Type": "application/json"}, b"y" * 300000)))
essai("/__porte/pret : 200 quand la page répond", lambda: (lambda r: (r[0] == 200 and json.loads(r[2])["ok"] is True, r[:1]))(
    requete(P_PORTE, "GET", "/__porte/pret", {"Host": "127.0.0.1:8480"})))
essai("/__porte/sante : vie, toujours 200", lambda: requete(P_PORTE, "GET", "/__porte/sante")[0] == 200)
page.shutdown()
page.server_close()
essai("/__porte/pret : 503 quand la page ne répond plus (sans attendre 45 s)", lambda: (lambda t0, r: (r[0] == 503 and time.time() - t0 < 5, r[0]))(
    time.time(), requete(P_PORTE, "GET", "/__porte/pret", {"Host": "127.0.0.1:8480"})))
porte.terminate()
porte.wait(10)

# retour arrière : PORTE_TAILNET_DISTANT=0 rend le comportement d'avant (module chargé, fonction origine)
try:
    hdr = http.client.parse_headers(__import__("io").BytesIO(("Host: %s\r\nX-Forwarded-For: 100.1.2.3\r\n\r\n" % TS).encode()))
    pm = charger("porte_on", PORTE, {"PORTE_TAILNET_DISTANT": "1", "PORTE_SECRET": "k"})
    pm0 = charger("porte_off", PORTE, {"PORTE_TAILNET_DISTANT": "0"})
    verif("origine() : passerelle Docker + tailscale serve -> distant", pm.origine("172.31.90.1", hdr) == ("100.1.2.3", "distant"), pm.origine("172.31.90.1", hdr))
    verif("origine() : client de la maison avec X-Forwarded-For forgé -> adresse TCP gardée", pm.origine("10.0.0.7", hdr) == ("10.0.0.7", "direct"))
    verif("retour arrière PORTE_TAILNET_DISTANT=0 : comportement d'avant (adresse du relais)", pm0.origine("172.31.90.1", hdr)[0] == "172.31.90.1")
except Exception as e:      # noqa
    verif("porte : origine() et retour arrière", False, "%s %s" % (type(e).__name__, e))
finally:
    os.environ.pop("PORTE_TAILNET_DISTANT", None)


# ============================================================ 2. trailers : fichiers entiers, attente bornée, limiteur, /pret
print("— media-trailers (vrai gestionnaire, yt-dlp remplacé)")
os.makedirs(D + "/tr/cache")
os.makedirs(D + "/tr/data")
TR = charger("trailers_srv", os.path.join(PILE, "config", "trailers", "app", "serveur.py"),
             {"DATA_DIR": D + "/tr/data", "CACHE_DIR": D + "/tr/cache", "TRAILERS_TOKEN": "k" * 32, "TRAILERS_SIGNKEY": "z" * 32, "NTFY_TOKEN": "",
              "TRAILERS_ATTENTE_S": "1"})
TR.log = lambda m: None


def boite(t, charge):
    return struct.pack(">I4s", 8 + len(charge), t) + charge


MP4 = boite(b"ftyp", b"isom" + b"\0" * 12) + boite(b"moov", b"m" * 2000) + boite(b"mdat", b"v" * 400000)
TRONQUE = MP4[:-50000]
MODE = {"contenu": TRONQUE}


def faux_ytdlp(args, timeout=90):
    sortie = args[args.index("-o") + 1].replace("%(ext)s", "mp4")
    with open(sortie, "wb") as f:
        f.write(MODE["contenu"])
    return 0, "", ""


TR.ytdlp = faux_ytdlp
dest = os.path.join(D, "tr", "cache", "TTTTTTTTTTT.mp4")


def t_tronque():
    try:
        TR.telecharger("TTTTTTTTTTT")
        servi = True
    except RuntimeError:
        servi = False
    restes = [n for n in os.listdir(D + "/tr/cache")]
    return not servi and not os.path.exists(dest) and not restes, (servi, restes)


essai("bande-annonce coupée (yt-dlp rc 0, fichier tronqué) : jamais mise en cache sous <id>.mp4, aucun reste", t_tronque)


def t_entier():
    MODE["contenu"] = MP4
    j = os.path.join(D, "tr", "data", "echecs.json")
    if os.path.exists(j):
        os.remove(j)
    p = TR.telecharger("UUUUUUUUUUU")
    restes = [n for n in os.listdir(D + "/tr/cache") if n.startswith(".")]
    return p.endswith("UUUUUUUUUUU.mp4") and open(p, "rb").read() == MP4 and not restes, restes


essai("bande-annonce entière : renommée en <id>.mp4, aucun fichier temporaire laissé", t_entier)


def t_cache_tronque():
    v = os.path.join(D, "tr", "cache", "VVVVVVVVVVV.mp4")
    open(v, "wb").write(TRONQUE)                  # reste d'une ancienne version (--no-part)
    MODE["contenu"] = MP4
    p = TR.telecharger("VVVVVVVVVVV")
    return open(p, "rb").read() == MP4


essai("<id>.mp4 tronqué déjà en cache : écarté et retéléchargé au lieu d'être servi 30 h", t_cache_tronque)
def t_mp4():
    for nom, contenu in (("entier", MP4), ("tronque", TRONQUE), ("petit", boite(b"ftyp", b"isom") + boite(b"moov", b"") + boite(b"mdat", b"v" * 100)),
                         ("sans_moov", boite(b"ftyp", b"isom") + boite(b"mdat", b"v" * 400000))):
        open(os.path.join(D, nom + ".mp4"), "wb").write(contenu)
    r = [TR.mp4_entier(os.path.join(D, n + ".mp4")) for n in ("entier", "tronque", "petit", "sans_moov")]
    return r == [True, False, False, False], r


essai("contrôle MP4 sans ffprobe : entier oui ; tronqué, minuscule, sans moov : non", t_mp4)


def t_tr_503():
    TR.SEM.acquire()
    TR.SEM.acquire()
    TR.trouver_video = lambda *a, **k: "WWWWWWWWWWW"
    TR.purger = lambda: None
    P = port_libre()
    s = TR.Serveur(("127.0.0.1", P), TR.H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        t0 = time.time()
        st, h, _ = requete(P, "GET", "/trailer?k=%s&tmdb=55&type=movie" % ("k" * 32), delai=6)
        retenu = TR.echec_retenu("titre:movie.55")
        return st == 503 and h.get("retry-after") and not retenu and time.time() - t0 < 4, (st, h.get("retry-after"), retenu)
    finally:
        TR.SEM.release()
        TR.SEM.release()
        s.shutdown()


essai("trailers : deux téléchargements en cours => 503 + Retry-After, sans échec retenu pour le titre", t_tr_503)


def t_tr_lim():
    P = port_libre()
    s = TR.Serveur(("127.0.0.1", P), TR.H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        tn = {"X-Forwarded-For": "100.80.1.2"}
        for _ in range(10):
            requete(P, "GET", "/status?k=faux", tn)
        a = requete(P, "GET", "/status?k=faux", tn)[0]
        b = requete(P, "GET", "/status?k=faux")[0]          # station (préparation du matin), même adresse TCP
        return a == 429 and b == 403, (a, b)
    finally:
        s.shutdown()


essai("trailers : limiteur par client réel (tailnet bloqué, la station garde son propre compteur)", t_tr_lim)


def t_tr_pret():
    P = port_libre()
    s = TR.Serveur(("127.0.0.1", P), TR.H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    bin_ = os.path.join(D, "bin")
    os.makedirs(bin_, exist_ok=True)
    chemin = os.environ.get("PATH", "")
    try:
        os.environ["PATH"] = bin_
        if hasattr(TR, "_PRET"):
            TR._PRET["t"] = 0
        ko = requete(P, "GET", "/pret")[0]
        if hasattr(TR, "_PRET"):
            TR._PRET["t"] = 0           # reprise-20261227 : résultat gardé 30 s, oublié pour l'essai
        with open(os.path.join(bin_, "yt-dlp"), "w") as f:
            f.write("#!/bin/sh\necho 2026.12.01\n")
        os.chmod(os.path.join(bin_, "yt-dlp"), 0o755)
        ok = requete(P, "GET", "/pret")[0]
        return ko == 503 and ok == 200 and requete(P, "GET", "/health")[0] == 200, (ko, ok)
    finally:
        os.environ["PATH"] = chemin
        s.shutdown()


essai("trailers : /pret 503 sans yt-dlp, 200 avec ; /health inchangé", t_tr_pret)


def t_tr_pret_cache():
    """reprise-20261227 : /pret est public ; 20 appels en rafale ne lancent qu'un yt-dlp."""
    bin_ = os.path.join(D, "bin2")
    os.makedirs(bin_, exist_ok=True)
    compte = os.path.join(D, "appels")
    with open(os.path.join(bin_, "yt-dlp"), "w") as f:
        f.write("#!/bin/sh\necho x >> %s\necho 2026.12.01\n" % compte)
    os.chmod(os.path.join(bin_, "yt-dlp"), 0o755)
    chemin = os.environ.get("PATH", "")
    P = port_libre()
    s = TR.Serveur(("127.0.0.1", P), TR.H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        os.environ["PATH"] = bin_
        if hasattr(TR, "_PRET"):
            TR._PRET["t"] = 0
        codes = [requete(P, "GET", "/pret")[0] for _ in range(20)]
        n = len(open(compte).read().split()) if os.path.exists(compte) else 0
        return codes == [200] * 20 and n == 1, (set(codes), n)
    finally:
        os.environ["PATH"] = chemin
        s.shutdown()


essai("trailers : /pret en rafale (20 appels) -> un seul yt-dlp lancé", t_tr_pret_cache)


def t_tr_lim_fils():
    """Limiteur partagé entre fils : 40 jetons faux en parallèle depuis 40 adresses du tailnet, aucune erreur 500 ni connexion coupée."""
    P = port_libre()
    s = TR.Serveur(("127.0.0.1", P), TR.H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    res = []

    def un(i):
        try:
            res.append(requete(P, "GET", "/status?k=faux", {"X-Forwarded-For": "100.81.0.%d" % i})[0])
        except Exception as e:      # noqa
            res.append(type(e).__name__)
    try:
        fils = [threading.Thread(target=un, args=(i,)) for i in range(40)]
        [f.start() for f in fils]
        [f.join(10) for f in fils]
        return res.count(403) == 40, sorted(set(map(str, res)))
    finally:
        s.shutdown()


essai("trailers : limiteur sous charge (40 fils) : 40 refus propres (403)", t_tr_lim_fils)



# ============================================================ 3. redémarrage des services maison (audits-20261227, I7.7)
# Chaque service est lancé en PROCESSUS LOCAL devant de faux amonts (dossiers temporaires, ports de la boucle locale) : SIGTERM pendant une
# requête, fin (code, aucun temporaire laissé sous un nom final), relance et reprise de l'état persistant. Aucun vrai conteneur touché ;
# porte.py, mobile_flux.py, trailers/serveur.py et media-assistant-relais.py sont LUS, jamais modifiés. media-stream (débrideur) : hors périmètre.
# Trailers et relais n'ont pas de gestionnaire de SIGTERM (compose : init: true) : leur fin par le signal est acceptée et dite en information.
print("— redémarrage des services maison (SIGTERM pendant une requête, relance, état repris)")
import signal as _sig


def attendre_tcp(port, delai=10):
    fin = time.time() + delai
    while time.time() < fin:
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def attendre_fin(p, delai):
    try:
        return p.wait(delai)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(5)
        return "pendu"


def fin_par_signal(code):
    return code in (0, -_sig.SIGTERM)


# --- porte : transfert de fichier en cours pendant l'arrêt
R = D + "/redemarrage"
os.makedirs(R + "/racine")
FILM = R + "/racine/film.mkv"
CONTENU = os.urandom(8 * 1024 * 1024)
open(FILM, "wb").write(CONTENU)
CLE_R = "r" * 40


class PageFichier(BaseHTTPRequestHandler):
    """Fausse page : toute route /w/mobile/f/... répond « sers ce fichier » signé (comme media-demandes)."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        t = int(time.time())
        sig = hmac.new(CLE_R.encode(), "|".join(str(x) for x in ("fichier", FILM, "film.mkv", "video/x-matroska", 0, t)).encode(), hashlib.sha256).hexdigest()[:32]
        self.send_response(200)
        for k, v in (("X-Porte-Fichier", FILM), ("X-Porte-Nom", "film.mkv"), ("X-Porte-Type", "video/x-matroska"), ("X-Porte-T", str(t)),
                     ("X-Porte-Sig", sig), ("Content-Length", "0"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()


P_PF, P_PO = port_libre(), port_libre()
pf = ThreadingHTTPServer(("127.0.0.1", P_PF), PageFichier)
pf.daemon_threads = True
threading.Thread(target=pf.serve_forever, daemon=True).start()
env_po = dict(os.environ, PORTE_AMONT="http://127.0.0.1:%d" % P_PF, PORTE_PORT=str(P_PO), PORTE_PORT_TLS=str(port_libre()), PORTE_PORT_DISTANT="0",
              PORTE_SECRET=CLE_R, PORTE_RACINES=R + "/racine/", PORTE_ARRET_S="15", PORTE_ATTENTE_S="2", TLS_CRT=R + "/absent.crt", TLS_KEY=R + "/absent.key",
              PORTE_RESEAUX_LOCAUX="127.0.0.0/8")


def porte_lancer():
    p = subprocess.Popen([sys.executable, "-I", PORTE], env=env_po, stdout=open(R + "/porte.log", "a"), stderr=subprocess.STDOUT)
    attendre_tcp(P_PO)
    return p


def lire_fichier(s, apres=None, rythme=0.0):
    """Lit une réponse « fichier » de la porte ; apres(octets lus) est appelé une fois, au premier tiers."""
    s.settimeout(20)
    d, appele = b"", False
    while True:
        try:
            b = s.recv(65536)
        except OSError:
            break
        if not b:
            break
        d += b
        if apres and not appele and len(d) > 2 * 1024 * 1024:
            appele = True
            apres()
        if rythme:
            time.sleep(rythme)
    s.close()
    tete, _, corps = d.partition(b"\r\n\r\n")
    return tete, corps


def t_porte_arret():
    po = porte_lancer()
    s = socket.create_connection(("127.0.0.1", P_PO), 5)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    s.sendall(b"GET /w/mobile/f/a/b HTTP/1.1\r\nHost: 127.0.0.1:8480\r\nConnection: close\r\n\r\n")
    refus = {}

    def arreter():
        po.send_signal(_sig.SIGTERM)
        time.sleep(0.5)
        try:
            socket.create_connection(("127.0.0.1", P_PO), 1).close()
            refus["nouvelle"] = "acceptée"
        except OSError:
            refus["nouvelle"] = "refusée"
    tete, corps = lire_fichier(s, arreter, 0.002)
    code = attendre_fin(po, 20)
    return (code == 0 and corps == CONTENU and refus.get("nouvelle") == "refusée" and tete.startswith(b"HTTP/1."),
            (code, len(corps), refus, tete[:40]))


essai("porte : SIGTERM pendant un transfert -> le fichier part en entier, aucune nouvelle connexion, fin code 0", t_porte_arret)


def t_porte_relance():
    po = porte_lancer()
    try:
        st = requete(P_PO, "GET", "/__porte/sante")[0]
        s = socket.create_connection(("127.0.0.1", P_PO), 5)
        s.sendall(b"GET /w/mobile/f/a/b HTTP/1.1\r\nHost: 127.0.0.1:8480\r\nConnection: close\r\n\r\n")
        _, corps = lire_fichier(s)
        reste = sorted(os.listdir(R + "/racine"))
        return st == 200 and corps == CONTENU and reste == ["film.mkv"], (st, len(corps), reste)
    finally:
        po.terminate()
        attendre_fin(po, 20)


essai("porte : relancée sur le même port, sert à nouveau le fichier entier ; aucun reste à côté du fichier", t_porte_relance)
pf.shutdown()
pf.server_close()

# --- media-mobile-flux : flux en cours (faux ffmpeg) pendant l'arrêt, restes d'un arrêt brutal à la relance
MF = os.path.join(PILE, "scripts", "mobile", "mobile_flux.py")
JETON_MF = "m" * 40
P_MF = port_libre()
TRAV_MF = R + "/mobile-work"
os.makedirs(TRAV_MF)
LANCEUR_MF = r"""
import http.server, importlib.util, os, subprocess, sys, time
D, P, F, PID = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
sp = importlib.util.spec_from_file_location("mobile_flux", F)
m = importlib.util.module_from_spec(sp)
sys.modules["mobile_flux"] = m
sp.loader.exec_module(m)
m.TRAVAIL = D                                  # /work en dur dans le service : dossier temporaire ici
class S(http.server.ThreadingHTTPServer):     # port 8080 en dur : port libre de la boucle locale ici
    def __init__(self, adr, h):
        super().__init__(("127.0.0.1", P), h)
        if os.environ.get("FAUX_FLUX") == "1":  # après le ménage du démarrage : un flux « en cours » (faux ffmpeg = sleep)
            d = os.path.join(D, "f" * 32)
            os.makedirs(d)
            open(d + "/s0_1.m4s", "wb").write(b"x" * 100)
            pr = subprocess.Popen(["sleep", "120"])
            open(PID, "w").write(str(pr.pid))
            m.FLUX["courant"] = {"id": "f" * 32, "proc": pr, "dossier": d, "derniere": time.time(), "chemin": "x", "demande_seg": 0,
                                 "pause": False, "debut": time.time()}
m.ThreadingHTTPServer = S
m.main()
"""


def mf_lancer(faux):
    env = dict(os.environ, MOBILE_TOKEN=JETON_MF, MOBILE_SANS_REQUETE_S="3600", FAUX_FLUX="1" if faux else "0")
    p = subprocess.Popen([sys.executable, "-I", "-c", LANCEUR_MF, TRAV_MF, str(P_MF), MF, R + "/mf.pid"], env=env,
                         stdout=open(R + "/mobile.log", "a"), stderr=subprocess.STDOUT)
    attendre_tcp(P_MF)
    return p


def vivant(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def t_mf_arret():
    p = mf_lancer(True)
    pid = int(open(R + "/mf.pid").read())
    res = {}

    def demande():       # segment pas encore produit : la requête attend (40 s au plus) pendant que le flux tourne
        try:
            res["r"] = requete(P_MF, "GET", "/hls/%s/s0_9.m4s" % ("f" * 32), {"X-Mobile-Token": JETON_MF}, delai=30)[0]
        except Exception as e:      # noqa
            res["r"] = type(e).__name__
    f = threading.Thread(target=demande, daemon=True)
    f.start()
    time.sleep(0.8)
    p.send_signal(_sig.SIGTERM)
    code = attendre_fin(p, 20)
    f.join(5)
    time.sleep(0.2)
    return (code == 0 and not vivant(pid) and not os.path.exists(os.path.join(TRAV_MF, "f" * 32)),
            (code, "ffmpeg vivant" if vivant(pid) else "ffmpeg arrêté", sorted(os.listdir(TRAV_MF)), res.get("r")))


essai("mobile-flux : SIGTERM pendant une requête de segment -> ffmpeg arrêté, dossier du flux supprimé, fin code 0", t_mf_arret)


def t_mf_relance():
    os.makedirs(TRAV_MF + "/reste-arret-brutal")
    open(TRAV_MF + "/reste-arret-brutal/s0_3.m4s", "wb").write(b"y")
    p = mf_lancer(False)
    try:
        st = requete(P_MF, "GET", "/health")[0]
        st2, _, b = requete(P_MF, "GET", "/etat", {"X-Mobile-Token": JETON_MF})
        e = json.loads(b) if st2 == 200 else {}
        return st == 200 and e.get("actif") is False and os.listdir(TRAV_MF) == [], (st, st2, e, os.listdir(TRAV_MF))
    finally:
        p.send_signal(_sig.SIGTERM)
        attendre_fin(p, 20)


essai("mobile-flux : relancé, restes d'un arrêt brutal effacés, aucun flux fantôme (/etat inactif)", t_mf_relance)

# --- media-trailers : téléchargement en cours pendant l'arrêt, état (map.json) repris à la relance
TRF = os.path.join(PILE, "config", "trailers", "app", "serveur.py")
TRR = R + "/trailers"
for x in ("cache", "data", "bin"):
    os.makedirs(TRR + "/" + x)
YT = "BBBBBBBBBBB"
open(TRR + "/mp4", "wb").write(MP4)
open(TRR + "/bin/yt-dlp", "w").write("""#!%s -I
import os, sys, time
D = %r
a = sys.argv[1:]
if "--version" in a:
    print("2026.12.01"); sys.exit(0)
sortie = a[a.index("-o") + 1].replace("%%(ext)s", "mp4")
contenu = open(D + "/mp4", "rb").read()
lent = open(D + "/mode").read().strip() == "lent"
with open(sortie, "wb") as f:
    f.write(contenu[:len(contenu) // 3] if lent else contenu)
if lent:
    open(D + "/yt.pid", "w").write(str(os.getpid()))
    time.sleep(120)
sys.exit(0)
""" % (sys.executable, TRR))
os.chmod(TRR + "/bin/yt-dlp", 0o755)
CARTE = {"movie.123": {"yt": "AAAAAAAAAAA", "t": time.time()}}
open(TRR + "/data/map.json", "w").write(json.dumps(CARTE))
P_TR = port_libre()
env_tr = dict(os.environ, PORT=str(P_TR), CACHE_DIR=TRR + "/cache", DATA_DIR=TRR + "/data", TRAILERS_TOKEN="t" * 32, TRAILERS_SIGNKEY="g" * 32,
              NTFY_URL="http://127.0.0.1:9", NTFY_TOKEN="", RADARR_URL="http://127.0.0.1:9", SONARR_URL="http://127.0.0.1:9",
              PATH=TRR + "/bin:" + os.environ.get("PATH", "/usr/bin:/bin"))


def tr_lancer(mode):
    open(TRR + "/mode", "w").write(mode)
    p = subprocess.Popen([sys.executable, "-I", TRF], env=env_tr, stdout=open(TRR + "/trailers.log", "a"), stderr=subprocess.STDOUT)
    attendre_tcp(P_TR)
    return p


def json_valide(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return "illisible"


def t_tr_arret():
    p = tr_lancer("lent")
    threading.Thread(target=lambda: essai_silencieux(lambda: requete(P_TR, "GET", "/trailer?k=%s&yt=%s&lang=fr" % ("t" * 32, YT), delai=30)),
                     daemon=True).start()
    fin = time.time() + 10
    while time.time() < fin and not any(n.startswith(".dl-") for n in os.listdir(TRR + "/cache")):
        time.sleep(0.1)
    partiel = [n for n in os.listdir(TRR + "/cache") if n.startswith(".dl-")]
    p.send_signal(_sig.SIGTERM)
    code = attendre_fin(p, 10)
    try:                         # faux yt-dlp « lent » orphelin (le vrai mourrait avec le conteneur) : arrêté ici, pas 120 s plus tard
        os.kill(int(open(TRR + "/yt.pid").read()), _sig.SIGKILL)
    except (OSError, ValueError):
        pass
    carte = json_valide(TRR + "/data/map.json")
    tmp = [n for n in os.listdir(TRR + "/data") if n.endswith(".tmp")]
    print("  info  trailers : fin par SIGTERM, code %s (aucun gestionnaire de signal ; compose : init: true)" % code, flush=True)
    return (bool(partiel) and fin_par_signal(code) and not os.path.exists(TRR + "/cache/%s.mp4" % YT) and isinstance(carte, dict)
            and "movie.123" in carte and not tmp, (partiel, code, sorted(os.listdir(TRR + "/cache")), tmp))


def essai_silencieux(f):
    try:
        f()
    except Exception:      # noqa : la connexion est coupée par l'arrêt, c'est attendu
        pass


essai("trailers : SIGTERM pendant un téléchargement -> aucun <id>.mp4 partiel sous son nom final, map.json lisible et gardé", t_tr_arret)


def t_tr_relance():
    reste = [n for n in os.listdir(TRR + "/cache") if n.startswith(".dl-")]
    for n in reste:              # reste de l'arrêt vieilli de 20 min : purger() le retire au prochain /trailer
        os.utime(os.path.join(TRR, "cache", n), (time.time() - 1200, time.time() - 1200))
    p = tr_lancer("rapide")
    try:
        st, h, _ = requete(P_TR, "GET", "/trailer?k=%s&yt=%s&lang=fr" % ("t" * 32, YT), delai=20)
        entier = open(TRR + "/cache/%s.mp4" % YT, "rb").read() == MP4 if os.path.exists(TRR + "/cache/%s.mp4" % YT) else False
        carte = json_valide(TRR + "/data/map.json")
        st2 = requete(P_TR, "GET", "/status?k=" + "t" * 32)[0]
        restes = [n for n in os.listdir(TRR + "/cache") if n.startswith(".dl-")]
        return (st == 302 and entier and isinstance(carte, dict) and "movie.123" in carte and st2 == 200 and not restes,
                (st, entier, st2, restes, reste))
    finally:
        p.send_signal(_sig.SIGTERM)
        attendre_fin(p, 10)


essai("trailers : relancé, même vidéo servie entière (302), état repris, reste de l'arrêt purgé", t_tr_relance)

# --- relais de l'assistant : socket Unix laissé par l'arrêt, compteurs.json repris
RLF = os.path.join(PILE, "scripts", "media-assistant-relais.py")
RLD = R + "/relais"
os.makedirs(RLD + "/mes")
SOCK_RL = RLD + "/run/relais.sock"
if len(SOCK_RL.encode()) > 100:      # audits-20261227 (contre-vérification) : chemin AF_UNIX limité à 108 octets ; avec un TMPDIR long, socket
    SOCK_RL = tempfile.mkdtemp(prefix="rl-", dir="/tmp") + "/run/relais.sock"     # dans un dossier court de /tmp (retiré à la fin)
_t = time.localtime()
MINUIT = str(int(time.mktime((_t.tm_year, _t.tm_mon, _t.tm_mday, 0, 0, 0, 0, 0, -1))))
open(RLD + "/mes/compteurs.json", "w").write(json.dumps({"jours": {MINUIT: {"appels": 5, "ok": 5, "refus": {}, "delais": 0, "echecs": 0, "froids": 0,
                                                                          "chauffes": 0, "durees": [], "charges": []}}}))
env_rl = dict(os.environ, ASSISTANT_SOCK=SOCK_RL, ASSISTANT_OLLAMA="http://127.0.0.1:9", ASSISTANT_COMFY="127.0.0.1:9", ASSISTANT_MESURES=RLD + "/mes",
              ASSISTANT_GPU_SYSFS=RLD + "/gpu-absent")


def unix_requete(brut, delai=10):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(delai)
    s.connect(SOCK_RL)
    s.sendall(brut)
    d = b""
    while True:
        b = s.recv(65536)
        if not b:
            break
        d += b
    s.close()
    m = re.match(rb"HTTP/1\.[01] (\d{3})", d)
    return int(m.group(1)) if m else None


CHAT = json.dumps({"messages": [{"role": "user", "content": "un film"}], "schema": {"type": "object"}}).encode()
CHAT_BRUT = b"POST /chat HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(CHAT) + CHAT


def rl_lancer():
    p = subprocess.Popen([sys.executable, "-I", RLF], env=env_rl, stdout=open(RLD + "/relais.log", "a"), stderr=subprocess.STDOUT)
    fin = time.time() + 10
    while time.time() < fin:
        try:
            unix_requete(b"GET /etat HTTP/1.0\r\n\r\n", 2)
            break
        except OSError:
            time.sleep(0.1)
    return p


def appels():
    d = json_valide(RLD + "/mes/compteurs.json")
    return d.get("jours", {}).get(MINUIT, {}).get("appels") if isinstance(d, dict) else d


def t_rl_arret():
    p = rl_lancer()
    st = unix_requete(CHAT_BRUT)               # modèle injoignable : refus compté (6 appels)
    s = socket.socket(socket.AF_UNIX)          # requête en cours : corps annoncé, jamais fini
    s.connect(SOCK_RL)
    s.sendall(b"POST /chat HTTP/1.0\r\nContent-Length: 500\r\n\r\n{")
    time.sleep(0.3)
    p.send_signal(_sig.SIGTERM)
    code = attendre_fin(p, 10)
    s.close()
    tmp = [n for n in os.listdir(RLD + "/mes") if n.endswith(".tmp")]
    print("  info  relais : fin par SIGTERM, code %s (aucun gestionnaire de signal) ; socket laissé : %s" % (code, os.path.exists(SOCK_RL)), flush=True)
    return st == 503 and fin_par_signal(code) and appels() == 6 and not tmp, (st, code, appels(), tmp)


essai("relais : SIGTERM pendant une requête -> compteurs.json entier (6 appels), aucun .tmp", t_rl_arret)


def t_rl_relance():
    p = rl_lancer()
    try:
        st = unix_requete(b"GET /etat HTTP/1.0\r\n\r\n")
        st2 = unix_requete(CHAT_BRUT)
        mode = oct(os.stat(SOCK_RL).st_mode & 0o777)
        return st == 200 and st2 == 503 and appels() == 7 and mode == "0o660", (st, st2, appels(), mode)
    finally:
        p.send_signal(_sig.SIGTERM)
        attendre_fin(p, 10)


essai("relais : relancé malgré le socket laissé (recréé, droits 660), compteur repris (7 appels)", t_rl_relance)
__import__("shutil").rmtree(D, ignore_errors=True)        # audits-20261227 (remarques) : tout le dossier de l'essai (R, 8 Mio de faux film, y est), plus seulement R
__import__("shutil").rmtree(os.path.dirname(os.path.dirname(SOCK_RL)), ignore_errors=True)   # audits-20261227 : dossier du socket (court ou sous R)

print("=> %d vérifications, %d échec(s)" % (OK[0], len(KO)))
sys.exit(1 if KO else 0)
