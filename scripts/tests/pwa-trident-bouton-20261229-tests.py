#!/usr/bin/env python3
"""trident-bouton-20261229 : bouton « Fusionner » du Trident (config/demandes/app/trident_fusion.py, POST /w/trident/fusion, design.js, demandes.js).
Essai HORS RÉSEAU : le serveur tourne sur une COPIE de l'application, dans un espace réseau privé (unshare -n, boucle locale seule), avec un faux
propositions.json et un faux dossier d'échange /data/trident-fusion dans un dossier temporaire. Rien n'est écrit ailleurs ; aucun vrai titre.
Cas : dossier absent (pas de champ « fusion », route refusée, rien d'écrit) ; dossier présent (demande écrite au format de FORMAT-DEMANDES.md :
champs, id = nom du fichier, écriture atomique, droits 0660) ; un seul envoi (en attente, en cours, fait) ; nouvel essai après « erreur » ;
profil Enfants refusé (cookie, X-Profil, corps) ; id inconnu ou mal formé refusé ; série en vérification refusée ; garde-fou des 10 demandes ;
garde anti-CSRF ; filtre Enfants ; code de la page (confirmation de la page, jamais alert/confirm, désactivé pendant l'envoi, ?v=, CACHE).
Si l'exécuteur de la station est présent (scripts/qualite/trident-fusion-demandes.py, ou TRIDENT_EXECUTEUR=<chemin>), chaque demande écrite
est aussi relue par SA fonction de contrôle (propre()).
Usage : PYTHONPATH=$PWD/scripts python3 -I scripts/tests/pwa-trident-bouton-20261229-tests.py [DOSSIER_APP]"""
import hashlib, hmac, http.client, importlib.util, json, os, re, shutil, signal, socket, stat, subprocess, sys, tempfile, time

A = [a for a in sys.argv[1:] if not a.startswith("--")]
RACINE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP = os.path.abspath(A[0] if A else os.path.join(RACINE, "config", "demandes", "app"))


def isole():
    try:
        return [n for _, n in socket.if_nameindex() if n != "lo"] == []
    except OSError:
        return False


if not isole():
    if os.environ.get("PWA_TRIDENT_BOUTON_ISOLE"):
        sys.exit("espace réseau privé introuvable : arrêt (aucun essai lancé)")
    cmd = ["unshare", "--net", "--", "/bin/sh", "-c", 'ip link set lo up && exec "$@"', "sh", sys.executable, "-I", os.path.abspath(__file__), APP]
    os.execvpe("unshare", cmd, dict(os.environ, PWA_TRIDENT_BOUTON_ISOLE="1"))

subprocess.run(["ip", "link", "set", "lo", "up"], capture_output=True)
sys.path.insert(0, APP)
OK = KO = 0
SECRET = "s" * 40
PORT = 8080


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:500]) if detail != "" and not cond else ""), flush=True)
    OK, KO = OK + bool(cond), KO + (not cond)


def lire_app(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


RX_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{5,63}$")
RX_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:?\d{2})?$")
NOW = time.time()
GEN = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 600))
# titres INVENTÉS
FAUX = {"genere": GEN,
        "fusions": [
            {"app": "radarr", "nom": "Le Phare des Brumes (2031)", "download_id": "ABCD1234EF", "radarr_id": 7, "verdict": "fusion possible", "decalage_ms": 0.4, "commande": "x"},
            {"app": "radarr", "nom": "Ombres sur Valrance (2029)", "download_id": "FILM2222BB", "radarr_id": 8, "verdict": "fusion possible", "commande": "x"},
            {"app": "sonarr", "nom": "Les Veilleurs de Korr", "download_id": "SERIE111AA", "sonarr_id": 21, "verdict": "fusion possible", "possibles": 3, "refuses": 0,
             "en_attente": 0, "total": 3, "episodes": [{"episode_id": i, "nom": "Les Veilleurs de Korr S01E0%d" % i, "verdict": "fusion possible"} for i in (1, 2, 3)]},
            {"app": "sonarr", "nom": "Brume Haute", "download_id": "SERIE333CC", "sonarr_id": 23, "verdict": "fusion possible", "possibles": 1, "refuses": 0,
             "en_attente": 3, "total": 4, "episodes": [{"episode_id": 9, "nom": "Brume Haute S01E01", "verdict": "fusion possible"}]}],
        "refus": [{"app": "radarr", "nom": "Le Dernier Quai (2030)", "download_id": "REFUS999ZZ", "raison": "titre rangé sur le Trident : jamais d'import ; fusion refusée : durées différentes"}]}

D = tempfile.mkdtemp(prefix="pwa-trident-bouton-")
COPIE = os.path.join(D, "app")
DATA = os.path.join(D, "data")
TF = os.path.join(DATA, "trident-fusion")
DEM, ETA = TF + "/demandes", TF + "/etats"
PROP = os.path.join(D, "propositions.json")
os.makedirs(DATA)
with open(PROP, "w", encoding="utf-8") as f:
    json.dump(FAUX, f, ensure_ascii=False)
os.environ.update(DEMANDES_PROPOSITIONS=PROP, DEMANDES_TRIDENT_FUSION=TF)

# exécuteur de la station (contrôle croisé du format), s'il est là
EXE = None
for c in (os.environ.get("TRIDENT_EXECUTEUR"), os.path.join(RACINE, "scripts", "qualite", "trident-fusion-demandes.py")):
    if c and os.path.isfile(c):
        try:
            sp = importlib.util.spec_from_file_location("trident_fusion_demandes_essai", c)
            EXE = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(EXE)
            break
        except Exception as e:
            print("  (exécuteur illisible : %r)" % (e,))
            EXE = None


def fichiers(rep):
    try:
        return sorted(os.listdir(rep))
    except OSError:
        return []


try:
    import trident, trident_fusion as TFm, filtre_enfants
    TFm.DOSSIER = TF

    print("Module : dossier d'échange absent (unité pas installée)")
    trident._M.update(t=0.0, c=None, v=None)
    TFm.oublier()
    tr = trident.texte("movie", 7, ["abcd1234ef"])
    verifier("texte du Trident inchangé", tr and tr["court"] == "Arrivé. Fusion possible avec ta copie du Trident", tr)
    verifier("pas de champ « fusion » sans dossier demandes/", "fusion" not in (TFm.completer(tr, "movie", 7, ["abcd1234ef"]) or {}))
    code, corps = TFm.deposer("ABCD1234EF")
    verifier("dépôt refusé sans dossier (absent), rien n'est créé", corps.get("ok") is False and corps.get("absent") and not os.path.exists(TF), corps)

    print("Module : dossier présent")
    os.makedirs(DEM)
    os.makedirs(ETA)
    TFm.oublier()
    f1 = TFm.completer(tr, "movie", 7, ["abcd1234ef"]).get("fusion")
    verifier("film : bouton proposé, aucun état", f1 and f1["bouton"] is True and f1["etat"] is None and f1["dl"] == "ABCD1234EF", f1)
    ts = trident.texte("tv", 21, ["serie111aa"])
    fs = TFm.completer(ts, "tv", 21, ["serie111aa"]).get("fusion")
    verifier("série entièrement vérifiée : bouton proposé", fs and fs["bouton"] is True, fs)
    ta = trident.texte("tv", 23, ["serie333cc"])
    verifier("série encore en vérification : pas de bouton", "fusion" not in TFm.completer(ta, "tv", 23, ["serie333cc"]), TFm.completer(ta, "tv", 23, ["serie333cc"]))
    tz = trident.texte("movie", 99, ["refus999zz"])
    verifier("refus de propositions.json : pas de bouton", tz and "fusion" not in TFm.completer(tz, "movie", 99, ["refus999zz"]), tz)
    verifier("cible : film -> radarr_id, série -> sonarr_id", TFm.cible(FAUX["fusions"][0]) == ("radarr_id", 7) and TFm.cible(FAUX["fusions"][2]) == ("sonarr_id", 21))
    n = filtre_enfants.nettoyer({"demandes": [{"titre": "Le Phare des Brumes", "trident": dict(tr, fusion=f1)}]})
    verifier("profil Enfants : « trident » (et donc « fusion ») retiré par le filtre commun", "trident" not in json.dumps(n) and "fusion" not in json.dumps(n), n)
    srcs = lire_app("serveur.py") + lire_app("progression.py")
    verifier("serveur.trident_texte et progression._trident complètent « fusion »", srcs.count("trident_fusion.completer(") >= 2)
    os.rmdir(DEM)
    os.rmdir(ETA)
    os.rmdir(TF)

    # ------------------------------------------------------------------ serveur sur une copie
    shutil.copytree(APP, COPIE, ignore=shutil.ignore_patterns("__pycache__"))
    ferme = "http://127.0.0.1:9"
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "TZ")}
    for s in ("mobile", "rapatriement", "library/movies", "library/tv", "seance"):
        os.makedirs(os.path.join(DATA, s), exist_ok=True)
    env.update({
        "DEMANDES_SECRET": SECRET, "DEMANDES_API_TOKEN": "j" * 40, "DEMANDES_WEBHOOK_USER": "webhook", "DEMANDES_WEBHOOK_PASSWORD": "w" * 20,
        "MEDIA_WEB_USER": "essai", "MEDIA_WEB_PASSWORD": "essai-mdp", "DEMANDES_ETAT": os.path.join(DATA, "etat.db"),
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
        "BIBLIO_FOND": "0", "SORTIES_FOND": "0", "DISPO_NUIT": "99:99", "DISPO_RECH_FOND": "0", "PYTHONDONTWRITEBYTECODE": "1",
        "DEMANDES_PROPOSITIONS": PROP, "DEMANDES_TRIDENT_FUSION": TF})
    journal = os.path.join(D, "serveur.log")
    jf = open(journal, "w")
    P = subprocess.Popen([sys.executable, "-I", os.path.join(COPIE, "serveur.py")], env=env, stdout=jf, stderr=subprocess.STDOUT, cwd=D)
    for _ in range(300):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            break
        except OSError:
            if P.poll() is not None:
                break
            time.sleep(0.1)
    else:
        pass
    if P.poll() is not None:
        raise SystemExit("le serveur à l'essai n'a pas démarré :\n" + open(journal).read()[-3000:])

    def post(corps, entetes=None, brut=None, meth="POST"):
        h = {"Host": "127.0.0.1:8080", "X-Requested-With": "demandes", "Content-Type": "application/json"}
        h.update(entetes or {})
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
        try:
            c.request(meth, "/w/trident/fusion", body=brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None), headers=h)
            r = c.getresponse()
            t = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(t)
            except ValueError:
                return r.status, {"brut": t}
        finally:
            c.close()

    def json_de(n):
        with open(os.path.join(DEM, n), encoding="utf-8") as f:
            return json.load(f)

    print("Serveur (copie) : dossier absent")
    st, r = post({"download_id": "ABCD1234EF"})
    verifier("POST refusé (absent), aucun dossier créé", st == 200 and r.get("ok") is False and r.get("absent") and not os.path.exists(TF), (st, r))

    print("Serveur (copie) : dossier présent")
    os.makedirs(DEM, mode=0o770)
    os.makedirs(ETA, mode=0o755)
    st, r = post({"download_id": "abcd1234ef"})
    L = fichiers(DEM)
    verifier("POST film : ok, une demande déposée", st == 200 and r.get("ok") is True and len(L) == 1 and L[0] == r.get("id", "") + ".json", (st, r, L))
    if L:
        d = json_de(L[0])
        verifier("format : exactement id, download_id, radarr_id, demande_le, origine", set(d) == {"id", "download_id", "radarr_id", "demande_le", "origine"}, d)
        verifier("format : id valide et égal au nom du fichier", RX_ID.match(d.get("id", "")) and d["id"] + ".json" == L[0], d)
        verifier("format : id AAAAMMJJ-HHMMSS-<6 hexa>", re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{6}", d.get("id", "")), d)
        verifier("format : download_id et radarr_id tirés de propositions.json", d.get("download_id") == "ABCD1234EF" and d.get("radarr_id") == 7, d)
        verifier("format : demande_le ISO 8601, origine « page »", RX_DATE.match(d.get("demande_le", "")) and d.get("origine") == "page", d)
        verifier("droits du fichier : 0660", stat.S_IMODE(os.stat(os.path.join(DEM, L[0])).st_mode) == 0o660, oct(os.stat(os.path.join(DEM, L[0])).st_mode))
        verifier("aucun fichier temporaire laissé", not [x for x in os.listdir(DEM) if x.startswith(".")], os.listdir(DEM))
        verifier("réponse : état « en attente » renvoyé, plus de bouton", (r.get("fusion") or {}).get("etat") == "en_attente" and (r.get("fusion") or {}).get("bouton") is False, r)
        if EXE:
            try:
                t = EXE.propre(d, L[0][:-5])
                verifier("exécuteur de la station : demande acceptée par propre()", t.get("radarr_id") == 7 and t.get("download_id") == "ABCD1234EF", t)
            except Exception as e:
                verifier("exécuteur de la station : demande acceptée par propre()", False, repr(e))
        else:
            print("  (exécuteur de la station absent : contrôle croisé sauté)")
    premier = (r or {}).get("id", "")

    print("Un seul envoi")
    st, r = post({"download_id": "ABCD1234EF"})
    verifier("second appui (fichier pas encore pris) : déjà demandée, rien d'écrit", r.get("ok") is True and r.get("deja") and len(fichiers(DEM)) == 1, (r, fichiers(DEM)))
    # la station prend la demande : fichier retiré, état en_cours
    d0 = json_de(premier + ".json")
    os.unlink(os.path.join(DEM, premier + ".json"))

    def etat(id_, et, **plus):
        e = dict({"id": id_, "action": "fusion", "etat": et, "raison": "", "etape": None, "lot": None, "retour": None, "lots": [], "episodes": [], "reste": [],
                  "nom": "Le Phare des Brumes (2031)", "demande_le": d0["demande_le"], "accepte_le": d0["demande_le"], "maj_le": d0["demande_le"], "reports": 0,
                  "download_id": "ABCD1234EF", "radarr_id": 7}, **plus)
        with open(os.path.join(ETA, id_ + ".json"), "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False)

    etat(premier, "en_cours", etape="fusion")
    time.sleep(3.2)
    st, r = post({"download_id": "ABCD1234EF"})
    verifier("en cours : déjà demandée, rien d'écrit, libellé « Fusion en cours »", r.get("deja") and not fichiers(DEM) and (r.get("fusion") or {}).get("libelle") == "Fusion en cours", (r, fichiers(DEM)))
    etat(premier, "fait", lot="le-phare-des-brumes-2031-fusion-20261229", reste=["Actualiser le film dans la médiathèque"])
    time.sleep(3.2)
    st, r = post({"download_id": "ABCD1234EF"})
    f_ = r.get("fusion") or {}
    verifier("fait : « Déjà fusionné », rien d'écrit", r.get("deja") and r.get("message") == "Déjà fusionné." and not fichiers(DEM), (r, fichiers(DEM)))
    verifier("fait : libellé et geste restant affichés, pas de commande", f_.get("libelle", "").startswith("Fusionné") and "Actualiser" in f_.get("raison", "") and "python" not in json.dumps(r), f_)
    etat(premier, "erreur", raison="mkvmerge a échoué")
    time.sleep(3.2)
    TFm.oublier()
    fe = TFm.info(FAUX["fusions"][0])
    verifier("erreur : « Échec de la fusion », bouton de nouveau proposé, « Tu peux réessayer. »", fe and fe["etat"] == "erreur" and fe["bouton"] is True and fe["raison"] == "mkvmerge a échoué. Tu peux réessayer.", fe)
    etat(premier, "erreur", raison="votre copie est verrouillée ; vérifiez la box")
    time.sleep(3.2)
    TFm.oublier()
    fe = TFm.info(FAUX["fusions"][0])
    verifier("erreur : raison écrite par la station au vouvoiement -> tutoyée à l'affichage", fe and fe["raison"] == "ta copie est verrouillée ; vérifie la box. Tu peux réessayer.", fe)
    etat(premier, "fait", lot="x", reste=["Actualisez votre médiathèque"])
    time.sleep(3.2)
    TFm.oublier()
    ff = TFm.info(FAUX["fusions"][0])
    verifier("fait : libellé « Fusionné avec ta copie du Trident »", ff and ff["libelle"] == "Fusionné avec ta copie du Trident", ff)
    verifier("fait : geste restant tutoyé quand la table le couvre (« votre médiathèque » -> « ta médiathèque » ; « Actualisez » reste : hors table)", ff and "ta médiathèque" in ff["raison"], ff)
    etat(premier, "fait", lot="x")
    time.sleep(3.2)
    TFm.oublier()
    ff = TFm.info(FAUX["fusions"][0])
    verifier("fait sans raison : « Ton ancienne copie est mise de côté… »", ff and ff["raison"].startswith("Ton ancienne copie est mise de côté"), ff)
    etat(premier, "en_cours", etape="simulation")
    time.sleep(3.2)
    TFm.oublier()
    verifier("en cours (vérification) : « Vérification avec ta copie en cours »", (TFm.info(FAUX["fusions"][0]) or {}).get("libelle") == "Vérification avec ta copie en cours")
    etat(premier, "erreur", raison="mkvmerge a échoué")
    time.sleep(3.2)
    TFm.oublier()
    st, r = post({"download_id": "ABCD1234EF"})
    verifier("erreur : nouvel appui accepté avec un NOUVEL id", r.get("ok") is True and r.get("id") and r.get("id") != premier and len(fichiers(DEM)) == 1, (r, fichiers(DEM)))
    for x in fichiers(DEM):
        os.unlink(os.path.join(DEM, x))
    for x in fichiers(ETA):
        os.unlink(os.path.join(ETA, x))

    print("Profil Enfants et autres profils")
    cookie = "dprofil=enfants." + hmac.new(SECRET.encode(), b"profil|enfants", hashlib.sha256).hexdigest()[:32]
    st, r = post({"download_id": "FILM2222BB"}, {"Cookie": cookie})
    verifier("cookie Enfants : refusé, rien d'écrit", r.get("ok") is False and r.get("enfants") and not fichiers(DEM), (r, fichiers(DEM)))
    st, r = post({"download_id": "FILM2222BB"}, {"X-Profil": "enfants"})
    verifier("X-Profil enfants : refusé, rien d'écrit", r.get("ok") is False and r.get("enfants") and not fichiers(DEM), (r, fichiers(DEM)))
    st, r = post({"download_id": "FILM2222BB", "profil": "enfants"})
    verifier("corps profil enfants : refusé, rien d'écrit", r.get("ok") is False and r.get("enfants") and not fichiers(DEM), (r, fichiers(DEM)))

    print("Identifiants refusés")
    st, r = post({"download_id": "INCONNU123"})
    verifier("download_id inconnu de propositions.json : refusé", r.get("ok") is False and r.get("refuse") and not fichiers(DEM), (r, fichiers(DEM)))
    st, r = post({"download_id": "REFUS999ZZ"})
    verifier("download_id d'un refus : refusé", r.get("ok") is False and not fichiers(DEM), (r, fichiers(DEM)))
    st, r = post({"download_id": "SERIE333CC"})
    verifier("série encore en vérification : refusé", r.get("ok") is False and not fichiers(DEM), (r, fichiers(DEM)))
    for mauvais in ("../../etc", "AB", "ABCD1234EF;rm", 12345678, None, ["ABCD1234EF"]):
        st, r = post({"download_id": mauvais})
        verifier("download_id mal formé %r : 400" % (mauvais,), st == 400 and r.get("ok") is False and not fichiers(DEM), (st, r))
    st, r = post(None, brut=b"{pas du json")
    verifier("corps illisible : 400", st == 400 and not fichiers(DEM), (st, r))
    st, r = post({"download_id": "ABCD1234EF"}, {"X-Requested-With": ""})
    verifier("sans X-Requested-With : 403", st == 403 and not fichiers(DEM), (st, r))
    st, r = post({"download_id": "ABCD1234EF"}, {"Origin": "http://exemple.invalid"})
    verifier("Origin étrangère : 403", st == 403 and not fichiers(DEM), (st, r))
    st, r = post(None, meth="GET")
    verifier("GET : pas de lecture par cette route", st in (404, 405) and not fichiers(DEM), (st, r))

    print("Série et garde-fou")
    st, r = post({"download_id": "serie111aa"})
    L = fichiers(DEM)
    d = json_de(L[0]) if len(L) == 1 else {}
    verifier("série : demande sur tout le téléchargement (sonarr_id seul)", r.get("ok") and set(d) == {"id", "download_id", "sonarr_id", "demande_le", "origine"} and d.get("sonarr_id") == 21, (r, d))
    if EXE and d:
        try:
            verifier("exécuteur de la station : demande de série acceptée", EXE.propre(d, d["id"]).get("sonarr_id") == 21)
        except Exception as e:
            verifier("exécuteur de la station : demande de série acceptée", False, repr(e))
    for i in range(9):
        with open(os.path.join(DEM, "20261229-000000-%06d.json" % i), "w") as f:
            f.write("{}")
    st, r = post({"download_id": "FILM2222BB"})
    verifier("10 demandes déjà en attente : refusé", r.get("ok") is False and len(fichiers(DEM)) == 10, (r, len(fichiers(DEM))))

    jf.flush()
    j = open(journal, encoding="utf-8", errors="replace").read()
    verifier("journal du serveur : aucune trace Python", "Traceback" not in j, j[-1500:])
    verifier("journal : la demande déposée est tracée", "trident-fusion : demande" in j, j[-800:])
    P.send_signal(signal.SIGTERM)
    try:
        P.wait(5)
    except subprocess.TimeoutExpired:
        P.kill()
    jf.close()
    verifier("aucune écriture hors du dossier temporaire (copie de l'application intacte hors __pycache__)",
             not [x for x in os.listdir(COPIE) if x not in os.listdir(APP) and x != "__pycache__"])

    print("Code de la page")
    js, jd, pg, sw, tfp = lire_app("design.js"), lire_app("demandes.js"), lire_app("page.html"), lire_app("sw.js"), lire_app("trident_fusion.py")
    bloc = js[js.find("function tfHtml"):js.find("msg(m,r&&r.ok", js.find("function tfHtml"))]
    verifier("design.js : bouton jamais pour Enfants ni pour un autre profil que Parent", "enfants()" in bloc and '(window.QUI||"parent")!=="parent"' in bloc)
    verifier("design.js : confirmation par la feuille de la page (confirmerPage), jamais alert/confirm/prompt", "confirmerPage(" in bloc and not re.search(r"(?<![\w.])(alert|confirm|prompt)\(|window\.(alert|confirm|prompt)", bloc))
    verifier("design.js : désactivé AVANT la confirmation et pendant l'envoi (un seul envoi)", bloc.find("b.disabled=true") < bloc.find("confirmerPage(") and "aria-busy" in bloc)
    verifier("design.js : textes échappés (esc) ; envoi avec X-Requested-With", "esc(f.libelle)" in bloc and "esc(f.raison)" in bloc and '"X-Requested-With":"demandes"' in bloc)
    verifier("design.js : la feuille de confirmation dit « Fusionner »", "|Fusionner)/.exec(t)" in js)
    verifier("ton : bouton, confirmation et textes de trident_fusion.py au tutoiement (aucun « vous / votre / vos »)",
             "Fusionner avec ta copie" in bloc and "avec ta copie du Trident ?" in bloc and "ta VF est gardée" in bloc
             and not re.search(r"\b(vous|votre|vos)\b", bloc, re.I)
             and not re.search(r'"[^"\n]*\b(vous|votre|vos|réessayez)\b[^"\n]*"', tfp, re.I))
    print("Hiérarchie et couleur de la feuille « … »")
    verifier("hiérarchie : « Fusionner » est le bouton principal (button.prim, plein doré)", 'class="prim" data-tf-b' in bloc)
    det = js[js.find("function detailDemande("):js.find("function tfHtml")]
    verifier("hiérarchie : « Bande-annonce » perd .ba (secondaire) seulement quand « Fusionner » est présent",
             "const tfB=!!tfHtml(d)&&!!d.trident.fusion.bouton;" in det and '${tfB?"":\' class="ba"\'} data-a="ba"' in det)
    verifier("hiérarchie : « Fusionner » placé avant les autres actions", det.find("${tfHtml(d)}") != -1 and det.find("${tfHtml(d)}") < det.find('<div class="actions">${act}'))
    verifier("autres feuilles inchangées : les autres boutons « Bande-annonce » gardent .ba",
             js.count('class="ba"') >= 1 and len(re.findall(r'class="ba" data-a="ba"', js)) == len(re.findall(r'class="ba" data-a="ba"', subprocess.run(["git", "-C", RACINE, "show", "3970d86:config/demandes/app/design.js"], capture_output=True, text=True).stdout)) - 1)
    verifier("couleur : libellé rouge seulement pour l'état « erreur » de la fusion", 'f.etat==="erreur"?" d-tf-err":""' in bloc and ".d-dem-feuille .d-tf-err{color:var(--bad)}" in js)
    verifier("couleur : pastille de la carte dorée pour une fusion possible (tf-att), rouge sinon",
             '.carte.d-dem.c-bloque.tf-att .d-pt{background:var(--laiton-fond)}' in js and '.carte.d-dem.c-echec .d-pt,.carte.d-dem.c-bloque .d-pt{background:var(--bad)}' in js
             and 'f&&typeof f==="object"&&f.etat==="erreur"?"err":"att"' in js)

    def lum(c):
        c = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    def cr(a, b):
        x, y = sorted((lum(a), lum(b)), reverse=True)
        return (x + 0.05) / (y + 0.05)

    def melange(fg, a, bg):
        f, b = [int(fg[i:i + 2], 16) for i in (1, 3, 5)], [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join("%02X" % round(f[i] * a + b[i] * (1 - a)) for i in range(3))

    def var(bloc_, n):
        m = re.search(r"--%s:#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{3})\b" % n, bloc_)
        return "#" + (m.group(1) if len(m.group(1)) == 6 else "".join(c * 2 for c in m.group(1))) if m else "#808080"
    sombre = js[js.find(":root,:root:root{"):][:600]
    clair = js[js.rfind("{", 0, js.find("--laiton:#7A5710")):js.find("--laiton:#7A5710") + 400]
    for nom, b_, verre in (("sombre", sombre, ("#141417", 0.86)), ("clair", clair, ("#FFFDF8", 0.9))):
        fonds = [var(b_, "s0"), var(b_, "s1"), var(b_, "s2"), melange(verre[0], verre[1], var(b_, "s0")), melange(verre[0], verre[1], var(b_, "s2"))]
        for t in ("laiton", "bad"):
            mini = min(cr(var(b_, t), f) for f in fonds)
            verifier("contraste %s, --%s sur s0/s1/s2 et fond de feuille Verre : %.2f ≥ 4,5:1" % (nom, t, mini), mini >= 4.5, (var(b_, t), fonds))
    verifier("contraste du bouton principal (--sur-laiton sur --laiton-fond, les deux thèmes) ≥ 4,5:1",
             min(cr(var(b_, "sur-laiton"), "#D4A54A") for b_ in (sombre, clair)) >= 4.5 and "--laiton-fond:#D4A54A" in js)
    verifier("demandes.js : l'état de la demande remplace le détail sur la carte", "tfEtat(d.trident)" in jd and "tfEtat(v.trident)" in jd)
    verifier("trident_fusion.py : aucun lancement d'outil ni réseau", not re.search(r"subprocess|urllib|socket|os\.system|popen", tfp, re.I))
    for n in ("design.js", "demandes.js"):
        verifier("node --check %s" % n, subprocess.run(["node", "--check", os.path.join(APP, n)], capture_output=True).returncode == 0)
    vv = lambda n: int((re.search(r'src="/%s\.js\?v=(\d+)"' % n, pg) or [0, 0])[1])
    verifier("page.html : design.js v43 et plus, demandes.js v5 et plus", vv("design") >= 43 and vv("demandes") >= 5)
    verifier("sw.js : CACHE au moins demandes-v99, avec sa ligne datée", int((re.search(r'const CACHE = "demandes-v(\d+)"', sw) or [0, 0])[1]) >= 99 and "// 29/12 (session-page) : cache demandes-v99" in sw)
    try:
        diff = subprocess.run(["git", "-C", RACINE, "diff", "3970d86", "--", "config/demandes/app"], capture_output=True, text=True).stdout
        ajouts = "\n".join(l for l in diff.split("\n") if l.startswith("+") and not l.startswith("+++"))
        ses = re.findall(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8}\b", ajouts)
        verifier("aucun identifiant de session (8 hexa) dans les lignes ajoutées à l'application", not ses, ses)
        verifier("aucun émoji dans les lignes ajoutées", not re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", ajouts))
    except OSError:
        pass
finally:
    shutil.rmtree(D, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
