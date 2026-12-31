#!/usr/bin/env python3
"""Revue de code du 29/12 (côté serveur de la page « Mes demandes ») : défauts 16, 17, 24 et titre de la télécommande (serveur.py, telecommande.py).
  16 : POST /api/ma-liste : un profil Enfants (corps, X-Profil enfant, cookie, TV sur un profil enfant) n'écrit que dans SA liste, et seulement
       des titres permis (portail.ok_enfants) ; la liste de Parent n'est jamais touchée ;
  17 : l'identifiant Basic « enfants » est reconnu AVANT foyer.debut_requete : un X-Profil adulte n'est jamais retenu avec lui (GET, POST, HEAD) ;
       la reconnaissance ne compte pas d'échec au limiteur et n'ouvre aucun accès ;
  24 : le 401 de exiger_web porte Cache-Control: no-store ;
  télécommande (GET /w/tv/riche) : pour Enfants, titre en lecture vidé (« Lecture en cours ») sauf titre connu et permis.
Essai HORS RÉSEAU : espace réseau privé (unshare -n), serveur.py importé dans ce processus avec des dossiers temporaires et de faux services
(adresses fermées) ; les requêtes passent par le vrai gestionnaire H sans socket. Titres inventés, rien d'écrit hors du dossier temporaire.
Usage : PYTHONPATH=$PWD/scripts python3 -I scripts/tests/pwa-enfants-seuls-20261229-tests.py [DOSSIER_APP]"""
import base64, copy, http.client, io, json, os, socket, subprocess, sys, tempfile, time

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))


def isole():
    try:
        return [n for _, n in socket.if_nameindex() if n != "lo"] == []
    except OSError:
        return False


if not isole():
    if os.environ.get("PWA_ENFANTS_SEULS_ISOLE"):
        sys.exit("espace réseau privé introuvable : arrêt (aucun essai lancé)")
    cmd = ["unshare", "--net", "--", "/bin/sh", "-c", 'ip link set lo up && exec "$@"', "sh", sys.executable, "-I", os.path.abspath(__file__), APP]
    os.execvpe("unshare", cmd, dict(os.environ, PWA_ENFANTS_SEULS_ISOLE="1"))

subprocess.run(["ip", "link", "set", "lo", "up"], capture_output=True)
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""), flush=True)
    OK, KO = OK + bool(cond), KO + (not cond)


D = tempfile.mkdtemp(prefix="pwa-enfants-seuls-")
DATA = os.path.join(D, "data")
for s in ("", "mobile", "rapatriement", "library/movies", "library/tv", "seance", "arte"):
    os.makedirs(os.path.join(DATA, s), exist_ok=True)
ferme = "http://127.0.0.1:9"
SECRET, JETON = "s" * 40, "j" * 40
WEB, ENF = ("essai", "essai-mdp"), ("petit", "petit-mdp-123")
BOX = "10.0.0.20"
os.environ.update({
    "DEMANDES_SECRET": SECRET, "DEMANDES_API_TOKEN": JETON, "DEMANDES_WEBHOOK_USER": "webhook", "DEMANDES_WEBHOOK_PASSWORD": "w" * 20,
    "MEDIA_WEB_USER": WEB[0], "MEDIA_WEB_PASSWORD": WEB[1], "DEMANDES_WEB_ENFANTS_USER": ENF[0], "DEMANDES_WEB_ENFANTS_PASSWORD": ENF[1],
    "DEMANDES_ETAT": os.path.join(DATA, "etat.db"), "FOYER_BOX_IP": BOX, "NOTIF_CHOIX_ETAT": os.path.join(DATA, "choix.json"),
    "DISPO_ETAT": os.path.join(DATA, "dispo.db"), "DISPO_SOURCES_ACCUEIL": os.path.join(DATA, "sources-accueil.json"),
    "GOUTS_ETAT": os.path.join(DATA, "gouts.db"), "GOUTS_REGLAGES": os.path.join(DATA, "gouts-reglages.json"),
    "GARDER_DIR": os.path.join(DATA, "rapatriement"), "REPERES_DATA": DATA, "NOTES_DB": os.path.join(DATA, "notes.db"),
    "MOBILE_DATA": os.path.join(DATA, "mobile"), "SEANCE_DIR": os.path.join(DATA, "seance"), "BIBLIOTHEQUE": os.path.join(DATA, "library"),
    "ARTE_DONNEES": os.path.join(DATA, "arte"),
    "RADARR_URL": ferme, "RADARR_API_KEY": "x", "SONARR_URL": ferme, "SONARR_API_KEY": "x", "OMBI_URL": ferme, "PROWLARR_URL": ferme,
    "PROWLARR_API_KEY": "x", "STREAM_URL": ferme, "STREAM_API_TOKEN": "x", "TRAILERS_URL": ferme, "TRAILERS_TOKEN": "x",
    "MOBILE_FLUX_URL": ferme, "MOBILE_TOKEN": "x", "NTFY_URL": ferme, "ALLDEBRID_URL": ferme, "ALLDEBRID_API_KEY": "x",
    "KODI_HOTES": "127.0.0.2", "KODI_PORT": "9", "ASSISTANT_SOCK": os.path.join(D, "absent.sock"), "ASSISTANT_CA_CRT": os.path.join(D, "absent.crt"),
    "TLS_CRT": os.path.join(D, "absent.crt"), "TLS_KEY": os.path.join(D, "absent.key"),
    "BIBLIO_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99", "DISPO_RECH_FOND": "0"})
sys.dont_write_bytecode = True
sys.path.insert(0, APP)
import serveur, foyer, portail, telecommande, tv   # noqa: E402

# titres INVENTÉS : 101 et 102 permis aux enfants, 901 refusé
PERMIS = {101, 102}
serveur.portail.ok_enfants = lambda g, t, *n: int(t) in PERMIS
tv.titre_ok_enfants = lambda g, t, titre="": int(t) in PERMIS


class Faux(serveur.H):
    """Le vrai gestionnaire, sans socket : requête lue depuis un tampon, réponse écrite dans un tampon."""

    def __init__(self, meth, chemin, entetes=None, corps=None, ip="127.0.0.1"):
        b = b"" if corps is None else (corps if isinstance(corps, bytes) else json.dumps(corps).encode())
        e = dict({"Host": "127.0.0.1:8080"}, **(entetes or {}))
        if corps is not None:
            e.setdefault("Content-Type", "application/json")
            e["Content-Length"] = str(len(b))
        brut = "".join("%s: %s\r\n" % kv for kv in e.items()) + "\r\n"
        self.headers = http.client.parse_headers(io.BytesIO(brut.encode("latin-1")))
        self.command, self.path, self.request_version = meth, chemin, "HTTP/1.1"
        self.requestline = "%s %s HTTP/1.1" % (meth, chemin)
        self.client_address = (ip, 50000)
        self.rfile, self.wfile = io.BytesIO(b), io.BytesIO()
        self.close_connection = True

    def lancer(self):
        getattr(self, "do_" + self.command)()
        brut = self.wfile.getvalue()
        tete, _, corps = brut.partition(b"\r\n\r\n")
        lignes = tete.decode("latin-1").split("\r\n")
        st = int(lignes[0].split()[1])
        ent = http.client.parse_headers(io.BytesIO(("\r\n".join(lignes[1:]) + "\r\n\r\n").encode("latin-1")))
        return st, ent, corps


def req(meth, chemin, entetes=None, corps=None, ip="127.0.0.1"):
    return Faux(meth, chemin, entetes, corps, ip).lancer()


def basic(u, p):
    return "Basic " + base64.b64encode(("%s:%s" % (u, p)).encode()).decode()


def liste():
    try:
        with open(portail.MA_LISTE, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return {}


def ids(d, cle):
    return sorted(int(x["tmdb"]) for x in d.get(cle) or [])


DEHORS = "192.0.2.10"     # adresse hors de la maison (identifiants web exigés)
try:
    foyer.initialiser()
    c_, r_ = foyer.modifier({"action": "creer", "nom": "Adulte essai", "couleur": "prune", "enfant": False})
    B = r_["profil"]["id"]
    foyer._CACHE["t"] = 0
    verifier("profil adulte d'essai créé", foyer.connu(B) and not foyer.enfant(B), r_)
    COOKIE = {"Cookie": "dprofil=" + serveur.cookie_enfants()}

    # ------------------------------------------------------------------ 17
    print("17 : identifiant « enfants » reconnu avant le profil de données")
    for meth, chemin in (("GET", "/health"), ("POST", "/w/profil"), ("HEAD", "/rien")):
        foyer.COURANT.qui = None
        h = Faux(meth, chemin, {"Authorization": basic(*ENF), "X-Profil": B}, {} if meth == "POST" else None, ip=DEHORS)
        h.lancer()
        verifier("%s : identifiant enfants + X-Profil adulte -> adulte NON retenu" % meth, foyer.qui() != B and h.profil_impose() == "enfants", foyer.qui())
        foyer.COURANT.qui = None
        Faux(meth, chemin, {"Authorization": basic(*ENF), "X-Profil": "enfants"}, {} if meth == "POST" else None, ip=DEHORS).lancer()
        verifier("%s : identifiant enfants + X-Profil enfants -> enfants" % meth, foyer.qui() == "enfants", foyer.qui())
        foyer.COURANT.qui = None
        Faux(meth, chemin, {"Authorization": basic(*WEB), "X-Profil": B}, {} if meth == "POST" else None, ip=DEHORS).lancer()
        verifier("%s : identifiant adulte + X-Profil adulte -> adulte retenu (inchangé)" % meth, foyer.qui() == B, foyer.qui())
    st, e, c = req("GET", "/w/profil", {"Authorization": basic(*ENF), "X-Profil": B}, ip=DEHORS)
    verifier("GET /w/profil avec l'identifiant enfants : profil imposé « enfants »", st == 200 and json.loads(c).get("profil") == "enfants", (st, c[:200]))
    serveur._ECHECS_WEB.clear()
    for _ in range(15):
        Faux("GET", "/health", {"Authorization": basic(ENF[0], "mauvais-mdp")}, ip=DEHORS).identifiant_enfants()
    verifier("reconnaissance seule : aucun échec compté au limiteur", not serveur._ECHECS_WEB, serveur._ECHECS_WEB)
    h = Faux("GET", "/health", {"Authorization": basic(*ENF)}, ip=DEHORS)
    verifier("reconnaissance : identifiant enfants exact -> vrai", h.identifiant_enfants() is True)
    h = Faux("GET", "/health", {"Authorization": basic(*WEB)}, ip=DEHORS)
    verifier("reconnaissance : identifiant adulte -> faux", h.identifiant_enfants() is False and not h._enf_login)
    h = Faux("GET", "/health", {"Authorization": basic(*ENF)}, ip="127.0.0.1")
    verifier("reconnaissance : client de la maison -> faux (comme avant : pas d'identifiant lu)", h.identifiant_enfants() is False)
    st, e, c = req("GET", "/", {"Authorization": basic(ENF[0], "mauvais-mdp")}, ip=DEHORS)
    verifier("mauvais mot de passe enfants : page refusée (401)", st == 401, st)
    serveur._ECHECS_WEB.clear()

    # ------------------------------------------------------------------ 24
    print("24 : 401 de exiger_web")
    st, e, c = req("GET", "/", ip=DEHORS)
    verifier("401 sans identifiant : Cache-Control: no-store", st == 401 and e.get("Cache-Control") == "no-store", (st, dict(e)))
    verifier("401 : WWW-Authenticate et CSP toujours là", "Basic" in (e.get("WWW-Authenticate") or "") and "frame-ancestors" in (e.get("Content-Security-Policy") or ""), dict(e))

    # ------------------------------------------------------------------ 16
    print("16 : POST /api/ma-liste et profil Enfants")
    API = {"Authorization": "Bearer " + JETON}

    def ml(corps, entetes=None, ip="127.0.0.1"):
        foyer._TVC["v"] = None
        st, e, c = req("POST", "/api/ma-liste", dict(API, **(entetes or {})), corps, ip=ip)
        try:
            return st, json.loads(c)
        except ValueError:
            return st, {"brut": c[:200]}

    avant = liste()
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 901, "profil": "enfants"})
    verifier("corps profil=enfants, titre refusé : refusé, rien d'écrit", r.get("ok") is False and r.get("refuse") and liste() == avant, (st, r, liste()))
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 101, "profil": "enfants"})
    verifier("corps profil=enfants, titre permis : ajouté à la liste Enfants", r.get("ok") is True and 101 in ids(liste(), "enfants") and not ids(liste(), "parent"), (r, liste()))
    st, r = ml({"action": "retirer", "type": "movie", "tmdb": 101, "profil": "enfants"})
    verifier("corps profil=enfants : retrait permis", r.get("ok") is True and 101 not in ids(liste(), "enfants"), (r, liste()))
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 901, "profil": "parent"}, {"X-Profil": "enfants"})
    verifier("X-Profil enfants + corps parent, titre refusé : refusé, liste de Parent intacte", r.get("ok") is False and not ids(liste(), "parent"), (r, liste()))
    st, r = ml({"action": "ajouter", "type": "tv", "tmdb": 102, "profil": "parent"}, {"X-Profil": "enfants"})
    verifier("X-Profil enfants + corps parent, titre permis : rangé chez Enfants, jamais chez Parent", r.get("ok") is True and not ids(liste(), "parent")
             and 102 in ids(liste(), "enfants"), (r, liste()))
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 901, "profil": "parent"}, COOKIE)
    verifier("cookie Enfants + corps parent, titre refusé : refusé, liste de Parent intacte", r.get("ok") is False and not ids(liste(), "parent"), (r, liste()))
    foyer.tv_choisir("enfants", "box", t=int(time.time()))
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 901, "profil": "parent"}, ip=BOX)
    verifier("box, TV sur Enfants, corps parent (add-on Kodi), titre refusé : refusé, liste de Parent intacte", r.get("ok") is False and not ids(liste(), "parent"), (r, liste()))
    foyer.tv_choisir("parent", "box", t=int(time.time()))
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 901, "profil": "parent"}, ip=BOX)
    verifier("box, TV sur Parent : ajout adulte inchangé", r.get("ok") is True and 901 in ids(liste(), "parent"), (r, liste()))
    st, r = ml({"action": "ajouter", "type": "movie", "tmdb": 901, "profil": "inconnu"})
    verifier("profil inconnu : 400 (inchangé)", st == 400, (st, r))
    st = req("POST", "/api/ma-liste", {}, {"action": "ajouter", "type": "movie", "tmdb": 101, "profil": "enfants"})[0]
    verifier("sans jeton : 401 (inchangé)", st == 401, st)
    verifier("liste Enfants finale : seulement des titres permis", set(ids(liste(), "enfants")) <= PERMIS, liste())

    # ------------------------------------------------------------------ télécommande
    print("Télécommande : titre en lecture et profil Enfants (GET /w/tv/riche)")
    ETATS = {
        "inconnu": {"joignable": True, "lecture": {"type": "video", "titre": "Nuit Rouge sur Ostrava", "position": 60, "duree": 5400, "pause": False}},
        "refuse": {"joignable": True, "lecture": {"type": "video", "titre": "Nuit Rouge sur Ostrava", "titre_court": "Nuit Rouge sur Ostrava", "sous_titre": "2031",
                                                  "genre": "movie", "tmdb": 901, "affiche": "/w/img/movie-901.webp", "serie": False, "position": 60, "pause": True,
                                                  "audio_pistes": [{"index": 0, "nom": "fr"}], "volume": None}},
        "permis": {"joignable": True, "lecture": {"type": "video", "titre": "Le Petit Phare", "titre_court": "Le Petit Phare", "sous_titre": "2030",
                                                  "genre": "movie", "tmdb": 101, "affiche": "/w/img/movie-101.webp", "position": 10}},
        "rien": {"joignable": True, "lecture": None}}
    vrai_riche = telecommande.riche
    for cas, etat in ETATS.items():
        garde_ = copy.deepcopy(etat)
        telecommande.riche = lambda etat=etat: etat
        st, e, c = req("GET", "/w/tv/riche", COOKIE)
        d = json.loads(c) if st == 200 else {}
        L = d.get("lecture")
        if cas in ("inconnu", "refuse"):
            verifier("Enfants, titre %s : titre vidé, écran « Lecture en cours »" % cas, L and L.get("titre_court") == "Lecture en cours" and L.get("titre") == "Lecture en cours"
                     and "Ostrava" not in c.decode() and not L.get("affiche") and not L.get("tmdb") and not L.get("sous_titre"), (st, d))
            verifier("Enfants, titre %s : commandes gardées (position, pause)" % cas, L and L.get("position") == 60 and "pause" in L, L)
        elif cas == "permis":
            verifier("Enfants, titre connu et permis : titre montré", L and L.get("titre_court") == "Le Petit Phare", d)
        else:
            verifier("Enfants, rien en lecture : inchangé", st == 200 and L is None, d)
        verifier("cache de riche() jamais modifié (%s)" % cas, etat == garde_, etat)
        st, e, c = req("GET", "/w/tv/riche")
        d = json.loads(c) if st == 200 else {}
        if cas in ("inconnu", "refuse"):
            verifier("adulte, titre %s : titre complet (inchangé)" % cas, (d.get("lecture") or {}).get("titre") == "Nuit Rouge sur Ostrava", d)
    telecommande.riche = lambda: ETATS["refuse"]
    st, e, c = req("GET", "/w/tv/riche", {"X-Profil": "enfants"})
    verifier("X-Profil enfants : titre vidé aussi", "Ostrava" not in c.decode() and b"Lecture en cours" in c, c[:300])
    telecommande.riche = vrai_riche
    tsrc = open(os.path.join(APP, "remote.js"), encoding="utf-8").read() + open(os.path.join(APP, "salon.js"), encoding="utf-8").read()
    verifier("remote.js et salon.js affichent titre_court (donc « Lecture en cours »)", tsrc.count("L.titre_court||L.titre") >= 2)

except SystemExit:
    raise
except Exception as ex:
    import traceback
    traceback.print_exc()
    verifier("essai déroulé sans exception", False, repr(ex))

print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
