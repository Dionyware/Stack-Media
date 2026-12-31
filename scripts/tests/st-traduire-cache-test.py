#!/usr/bin/env python3
"""st-cache-20261229 : une traduction rejetée par le contrôle du matin est OUBLIÉE par Lingarr, et une réplique amputée d'un passage entre
accolades est SIGNALÉE par le bilan (décision du propriétaire, 29/12 : jamais un motif de suppression ni de nouvel essai).

HORS LIGNE : faux Lingarr (petit serveur HTTP sur 127.0.0.1, port libre, mêmes routes que le vrai : GET /requests paginé, GET /<id>,
POST /remove), fausse base de Lingarr (SQLite temporaire, mêmes tables), faux Bazarr (objet en mémoire), disque, journal et état dans
un dossier temporaire, ntfy remplacé. Aucune traduction réelle, rien n'est lu ni écrit dans la bibliothèque. Titres inventés.
Vérifie :
  A. rejet (--bilan --appliquer) : Bazarr supprime le fichier ET Lingarr reçoit « remove » pour la demande terminée de CE fichier, elle
     seule : la demande d'un autre épisode, une demande en cours et une demande échouée du même fichier restent ; la demande est trouvée
     même en deuxième page ; le corps envoyé porte l'identifiant sans les lignes ; la clé part en en-tête et n'est jamais écrite au journal ;
  B. simulation : RIEN n'est envoyé à Lingarr (aucune requête, pas même une lecture), état inchangé ;
  C. pannes : Lingarr fermé, Lingarr en erreur 500, « remove » sans effet, faux Bazarr sans client Lingarr : c'est noté, le bilan va au
     bout, le fichier est supprimé par Bazarr et le nouvel essai est demandé ;
  D. traduction bonne : rien n'est demandé à Lingarr ;
  E. accolades : « {j'épargne} la vie à … » au cache et « la vie à … » au fichier = réplique amputée, SIGNALÉE (journal et notification
     du matin : titre, numéro de la réplique, texte perdu) ; la traduction reste bonne, le fichier est gardé, aucun nouvel essai, Lingarr
     n'oublie rien ; une vraie balise de style ({\\an8}) n'en est pas une ; un texte gardé sans ses accolades non plus ; sans base de
     Lingarr, rien à signaler.
Lancer : python3 -I scripts/tests/st-traduire-cache-test.py   (code 0 = tout vert)"""
import contextlib, http.server, importlib.util, io, json, os, shutil, socket, sqlite3, sys, tempfile, threading, time

for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
TMP = tempfile.mkdtemp(prefix="st-cache-")
CLE = "cle-lingarr-d-essai-0123456789"
REQUETES, RETIREES = [], []          # (méthode, chemin, clé reçue) ; corps reçus par POST /remove
DEMANDES = {}                        # id -> demande du faux Lingarr
MODE = ["normal"]                    # normal | erreur500 | remove-sans-effet


class FauxLingarr(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def rendre(self, code, d=None):
        b = json.dumps(d).encode() if d is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def entree(self):
        REQUETES.append((self.command, self.path, self.headers.get("X-Api-Key")))
        if self.headers.get("X-Api-Key") != CLE:
            self.rendre(401, {"message": "Authentication required"})
            return False
        if MODE[0] == "erreur500":
            self.rendre(500, {"title": "panne"})
            return False
        return True

    def do_GET(self):
        if not self.entree():
            return
        chemin, _, q = self.path.partition("?")
        base = "/api/translationrequest"
        if chemin == base + "/requests":
            page = int(dict(x.split("=") for x in q.split("&") if "=" in x).get("pageNumber", 1))
            tous = [dict((k, v) for k, v in d.items() if k != "lines") for _, d in sorted(DEMANDES.items(), reverse=True)]
            return self.rendre(200, {"items": tous[(page - 1) * 2:page * 2], "totalCount": len(tous), "pageNumber": page, "pageSize": 2})
        n = chemin[len(base) + 1:]
        if chemin.startswith(base + "/") and n.isdigit() and int(n) in DEMANDES:
            return self.rendre(200, dict(DEMANDES[int(n)], progress=100, events=[{"id": 1, "status": "Completed"}]))
        self.rendre(404, {"title": "Not Found", "status": 404})

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self.entree():
            return
        if self.path != "/api/translationrequest/remove":
            return self.rendre(404, {"title": "Not Found"})
        RETIREES.append(corps)
        if MODE[0] != "remove-sans-effet":
            DEMANDES.pop(corps.get("id"), None)
        self.rendre(200, {"id": corps.get("id")})


SERVEUR = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxLingarr)
threading.Thread(target=SERVEUR.serve_forever, daemon=True).start()
with socket.socket() as _s:          # un port où personne n'écoute, pour la panne
    _s.bind(("127.0.0.1", 0))
    PORT_FERME = _s.getsockname()[1]
os.environ["ST_TRADUIRE_ETAT"] = TMP + "/etat"
os.environ["ST_TRADUIRE_CALAGE"] = TMP + "/calage-absent.json"
os.environ["ST_TRADUIRE_LINGARR"] = "http://127.0.0.1:%d" % SERVEUR.server_address[1]
os.environ["ST_TRADUIRE_LINGARR_BASE"] = TMP + "/lingarr/local.db"
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
ok = ko = 0


def verif(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("ok    " if c else "ÉCHEC ") + nom + ("" if c else "   %s" % (str(detail)[:500],)), flush=True)


def muet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as s, contextlib.redirect_stderr(io.StringIO()):
        r = f(*a, **k)
    return r, s.getvalue()


DISQUE = TMP + "/trident/Séries/Série Fictive/Season 01"
os.makedirs(DISQUE)
st.HOTE_VERS_CONTENEUR = ((TMP + "/trident/Séries", "/data/trident/series"),)
NTFY, SUPPRIMES = [], []
st.lc.ntfy = lambda titre, msg, **k: NTFY.append((titre, msg)) or True
st.signaler_langue = lambda f: (False, [])
st.cle_bazarr = lambda: "cle-bazarr-d-essai"
st.jeton_lingarr = lambda: CLE
AVEC_LINGARR = [True]


class FauxBazarr:
    def __init__(self):
        if AVEC_LINGARR[0]:
            self.lingarr = st.Lingarr(CLE) if hasattr(st, "Lingarr") else None

    def get(self, chemin, params=None):
        return {"data": [{"sonarrSeriesId": 1}]}

    def delete(self, chemin, champs):
        hote = TMP + "/trident/Séries" + champs["path"][len("/data/trident/series"):]
        SUPPRIMES.append(os.path.basename(hote))
        os.unlink(hote)
        return 204


st.Bazarr = FauxBazarr
ANGLAIS = ["Where are you going tonight?", "I don't know what you want from me.", "We have to get out of here right now.",
           "That's not what I was thinking about.", "If you become my wife,\nI'll spare the life of your friend.", "Let's go, they are waiting for us."]
FRANCAIS = ["Où vas-tu ce soir ?", "Je ne sais pas ce que tu veux de moi.", "Il faut sortir d'ici tout de suite.",
            "Ce n'est pas à ça que je pensais.", "Si vous devenez ma femme,\nj'épargne la vie de votre ami.", "Allons-y, ils nous attendent."]


def h(ms):
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def srt(lignes, marque=False):
    blocs = ["1\n00:00:00,000 --> 00:00:03,000\n# Subtitles translated with Lingarr # "] if marque else []
    for i, t in enumerate(lignes):
        blocs.append("%d\n%s --> %s\n%s" % (len(blocs) + 1, h(5000 + i * 4000), h(7500 + i * 4000), t))
    return "\n\n".join(blocs) + "\n"


def cont(nom, ext=".fr.srt"):
    return "/data/trident/series/Série Fictive/Season 01/Série Fictive - %s%s" % (nom, ext)


def poser(nom, traduction, source=None):
    base = "%s/Série Fictive - %s" % (DISQUE, nom)
    with open(base + ".en.srt", "w", encoding="utf-8") as f:
        f.write(srt(ANGLAIS) if source is None else source)
    with open(base + ".fr.srt", "w", encoding="utf-8") as f:
        f.write(traduction)
    return {"cle": "e" + nom, "titre": "Série Fictive " + nom, "fichier": base + ".fr.srt", "quand": int(time.time()) - 3600, "type": "episode",
            "id": 1, "duree_s": 60, "video": cont(nom, ".mkv"), "source": "externe", "source_hote": base + ".en.srt"}


def demande(i, nom, statut="Completed", lignes=None):
    DEMANDES[i] = {"id": i, "mediaId": 0, "title": "Série Fictive - %s · Série Fictive - %s.en.srt" % (nom, nom), "sourceLanguage": "en",
                   "targetLanguage": "fr", "subtitleToTranslate": cont(nom, ".en.srt"), "translatedSubtitle": cont(nom), "mediaType": "Episode",
                   "status": statut, "lines": lignes or []}


def etat_avec(faits):
    os.makedirs(os.path.dirname(st.ETAT), exist_ok=True)
    e = {"tentatives": {f["cle"]: {"essais": 1, "resultat": "traduit"} for f in faits}, "faits": faits}
    with open(st.ETAT, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False)


def etat():
    with open(st.ETAT, encoding="utf-8") as f:
        return json.load(f)


def fait(cle):
    return next(x for x in etat()["faits"] if x["cle"] == cle)


def journal():
    try:
        with open(TMP + "/etat/journal.log", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def raz():
    del REQUETES[:], RETIREES[:], SUPPRIMES[:], NTFY[:]
    DEMANDES.clear()
    MODE[0] = "normal"
    AVEC_LINGARR[0] = True
    shutil.rmtree(TMP + "/etat", ignore_errors=True)


def lancer_bilan(appliquer):
    try:
        return muet(st.bilan, appliquer)
    except Exception as e:           # l'ancien script n'a pas ces fonctions : l'essai doit rester lisible
        return (None, "%s : %s" % (type(e).__name__, e))


# ------------------------------------------------------------------------------------------------ A. rejet : Lingarr oublie CETTE demande
raz()
f_a = poser("S01E01", srt(FRANCAIS[:4], marque=True))            # 4 répliques au lieu de 6 : ratée
demande(31, "S01E01")                                            # la demande terminée du titre rejeté (en 2e page du faux Lingarr)
demande(32, "S01E02")                                            # un autre épisode de la même série
demande(33, "S01E01", "InProgress")                              # même fichier, mais en cours : jamais touchée
demande(34, "S01E01", "Failed")                                  # même fichier, échouée : jamais resservie par Lingarr, laissée
demande(35, "S01E010")                                           # chemin qui commence pareil
etat_avec([f_a])
r, sortie = lancer_bilan(True)
j = journal()
verif("A1 rejet : fichier supprimé par Bazarr, nouvel essai demandé", r == 0 and SUPPRIMES == [os.path.basename(f_a["fichier"])]
      and etat()["tentatives"]["eS01E01"].get("relancer") is True, (r, SUPPRIMES, sortie[-300:]))
verif("A2 rejet : Lingarr reçoit « remove » pour la demande du titre, elle seule", [c.get("id") for c in RETIREES] == [31], RETIREES)
verif("A3 autre épisode, demande en cours, demande échouée et chemin voisin intacts", sorted(DEMANDES) == [32, 33, 34, 35], sorted(DEMANDES))
verif("A4 corps envoyé : la demande sans ses lignes", bool(RETIREES) and RETIREES[0].get("translatedSubtitle") == cont("S01E01")
      and "lines" not in RETIREES[0] and "events" not in RETIREES[0], RETIREES[:1])
verif("A5 clé envoyée en en-tête à chaque requête, jamais écrite au journal ni à l'écran", bool(REQUETES) and all(q[2] == CLE for q in REQUETES)
      and CLE not in j and CLE not in sortie, [q[:2] for q in REQUETES])
verif("A6 journal et état : oubli dit et noté", "traduction rejetée oubliée (demande n° 31)" in j and fait("eS01E01").get("lingarr_oublie") == [31]
      and fait("eS01E01").get("retire") is True, (j[-400:], fait("eS01E01")))

# ------------------------------------------------------------------------------------------------ B. simulation : rien n'est envoyé
raz()
f_b = poser("S01E03", srt(FRANCAIS[:4], marque=True))
demande(41, "S01E03")
etat_avec([f_b])
avant = open(st.ETAT, encoding="utf-8").read()
r, sortie = lancer_bilan(False)
verif("B1 simulation : la traduction est dite ratée", r == 0 and "RATÉE" in sortie, sortie[-300:])
verif("B2 simulation : aucune requête à Lingarr, demande intacte", REQUETES == [] and sorted(DEMANDES) == [41], REQUETES)
verif("B3 simulation : état inchangé, fichier gardé", open(st.ETAT, encoding="utf-8").read() == avant and os.path.exists(f_b["fichier"]) and not SUPPRIMES)

# ------------------------------------------------------------------------------------------------ C. pannes : noté, le bilan continue
raz()
f_c = poser("S01E04", srt(FRANCAIS[:4], marque=True))
demande(51, "S01E04")
etat_avec([f_c])
bon = st.LINGARR if hasattr(st, "LINGARR") else None
st.LINGARR = "http://127.0.0.1:%d" % PORT_FERME
r, sortie = lancer_bilan(True)
st.LINGARR = bon
j = journal()
verif("C1 Lingarr fermé : le bilan va au bout, fichier supprimé, nouvel essai demandé", r == 0 and SUPPRIMES == [os.path.basename(f_c["fichier"])]
      and etat()["tentatives"]["eS01E04"].get("relancer") is True and len(NTFY) == 1, (r, SUPPRIMES, sortie[-300:]))
verif("C2 Lingarr fermé : noté au journal, rien d'oublié", "Lingarr ne répond pas comme attendu" in j and fait("eS01E04").get("lingarr_oublie") == []
      and sorted(DEMANDES) == [51], j[-400:])

raz()
f_c2 = poser("S01E05", srt(FRANCAIS[:4], marque=True))
demande(52, "S01E05")
etat_avec([f_c2])
MODE[0] = "erreur500"
r, sortie = lancer_bilan(True)
verif("C3 Lingarr en erreur 500 : noté, bilan au bout, rien d'oublié", r == 0 and "Lingarr ne répond pas comme attendu (HTTP 500)" in journal()
      and not RETIREES and SUPPRIMES == [os.path.basename(f_c2["fichier"])], (r, journal()[-300:]))

raz()
f_c3 = poser("S01E06", srt(FRANCAIS[:4], marque=True))
demande(53, "S01E06")
etat_avec([f_c3])
MODE[0] = "remove-sans-effet"
r, sortie = lancer_bilan(True)
verif("C4 « remove » sans effet : dit « toujours là », pas compté comme oublié", r == 0 and "toujours là" in journal()
      and fait("eS01E06").get("lingarr_oublie") == [] and SUPPRIMES == [os.path.basename(f_c3["fichier"])], journal()[-300:])

raz()
f_c4 = poser("S01E07", srt(FRANCAIS[:4], marque=True))
demande(54, "S01E07")
etat_avec([f_c4])
AVEC_LINGARR[0] = False
r, sortie = lancer_bilan(True)
verif("C5 Bazarr sans client Lingarr (clé absente) : noté, aucune requête, bilan au bout", r == 0 and REQUETES == [] and "Lingarr : pas de clé" in journal()
      and SUPPRIMES == [os.path.basename(f_c4["fichier"])], (r, REQUETES, journal()[-300:]))

# ------------------------------------------------------------------------------------------------ D. traduction bonne : Lingarr n'est pas sollicité
raz()
f_d = poser("S01E08", srt(FRANCAIS, marque=True))
demande(61, "S01E08")
etat_avec([f_d])
r, sortie = lancer_bilan(True)
verif("D1 traduction bonne : gardée, rien demandé à Lingarr", r == 0 and fait("eS01E08").get("controle") == "ok" and REQUETES == [] and not SUPPRIMES
      and sorted(DEMANDES) == [61], (r, REQUETES, sortie[-300:]))

# ------------------------------------------------------------------------------------------------ E. passage entre accolades perdu
perdus = getattr(st, "passages_perdus", lambda c, d: None)
verif("E0 passage perdu rendu avec son texte : (rang, texte perdu)", perdus([(1, "Si vous devenez ma femme,\n{j'épargne} la vie de votre ami.")],
      st.lire_srt(srt(["Bonjour.", "Si vous devenez ma femme,\n la vie de votre ami."], marque=True))) == [(1, "j'épargne")])
dst = st.lire_srt(srt(["Bonjour.", "Si vous devenez ma femme,\n la vie de votre ami.", "En haut.", "Je garde la vie de votre ami."], marque=True))
verif("E1 « {j'épargne} la vie… » au cache, « la vie… » au fichier : réplique amputée", [x[0] for x in perdus([(1, "Si vous devenez ma femme,\n{j'épargne} la vie de votre ami.")], dst)] == [1],
      perdus([(1, "Si vous devenez ma femme,\n{j'épargne} la vie de votre ami.")], dst))
verif("E2 vraie balise de style ({\\an8}, {\\i1}) : pas un passage perdu", perdus([(2, "{\\an8}En haut."), (0, "{\\i1}Bonjour.{\\i0}")], dst) == [],
      perdus([(2, "{\\an8}En haut."), (0, "{\\i1}Bonjour.{\\i0}")], dst))
verif("E3 texte gardé sans ses accolades : pas un défaut", perdus([(3, "{Je garde} la vie de votre ami.")], dst) == [], perdus([(3, "{Je garde} la vie de votre ami.")], dst))
verif("E4 position hors du fichier, accolades vides : ignorées", perdus([(99, "{texte} ailleurs"), (0, "{} Bonjour."), (0, "{…} Bonjour.")], dst) == [])


def base_lingarr(lignes_par_demande):
    os.makedirs(TMP + "/lingarr", exist_ok=True)
    if os.path.exists(st.LINGARR_BASE):
        os.unlink(st.LINGARR_BASE)
    c = sqlite3.connect(st.LINGARR_BASE)
    c.execute('create table translation_requests (id integer primary key, translated_subtitle text, target_language text, status integer)')
    c.execute('create table translation_request_lines (id integer primary key autoincrement, translation_request_id integer, position integer, source text, target text)')
    for i, (chemin, statut, lignes) in lignes_par_demande.items():
        c.execute("insert into translation_requests values (?, ?, 'fr', ?)", (i, chemin, statut))
        c.executemany("insert into translation_request_lines (translation_request_id, position, source, target) values (?, ?, ?, ?)",
                      [(i, p, ANGLAIS[p], t) for p, t in enumerate(lignes)])
    c.commit()
    c.close()


raz()
AMPUTE = list(FRANCAIS)
AMPUTE[4] = "Si vous devenez ma femme,\n la vie de votre ami."        # ce que Bazarr a écrit
AU_CACHE = list(FRANCAIS)
AU_CACHE[4] = "Si vous devenez ma femme,\n{j'épargne} la vie de votre ami."   # ce que Lingarr avait rendu
f_e = poser("S01E09", srt(AMPUTE, marque=True))
f_e2 = poser("S01E10", srt(FRANCAIS, marque=True))               # témoin : même cache sans accolades, bonne
if hasattr(st, "LINGARR_BASE"):
    base_lingarr({71: (cont("S01E09"), 2, AU_CACHE), 72: (cont("S01E10"), 2, FRANCAIS), 73: (cont("S01E10"), 3, AU_CACHE)})
demande(71, "S01E09")
demande(72, "S01E10")
etat_avec([f_e, f_e2])
empreinte = open(st.LINGARR_BASE, "rb").read() if hasattr(st, "LINGARR_BASE") else b""
r, sortie = lancer_bilan(True)
verif("E5 bilan : la réplique amputée ne fait PAS rejeter la traduction (bonne, gardée, aucun nouvel essai)", r == 0 and fait("eS01E09").get("controle") == "ok"
      and os.path.exists(f_e["fichier"]) and not SUPPRIMES and not etat()["tentatives"]["eS01E09"].get("relancer") and "RATÉE" not in journal(),
      (r, fait("eS01E09"), SUPPRIMES, sortie[-400:]))
verif("E6 bilan : Lingarr n'oublie rien (pas un rejet), le témoin est bon", RETIREES == [] and sorted(DEMANDES) == [71, 72] and fait("eS01E10").get("controle") == "ok",
      (RETIREES, sorted(DEMANDES)))
verif("E6b journal : titre, numéro de la réplique tel que lu dans le fichier (marque = 1) et texte perdu", "réplique 6 amputée" in journal() and "j'épargne" in journal()
      and "Série Fictive S01E09" in journal(), journal()[-500:])
verif("E6c notification du matin : signalement avec titre, numéro et texte perdu, 2 réussis, 0 retiré", len(NTFY) == 1 and "2 réussis, 0 retiré" in NTFY[0][0]
      and "amputée" in NTFY[0][1] and "Série Fictive S01E09 (réplique 6 : « j'épargne »)" in NTFY[0][1] and "S01E10 (" not in NTFY[0][1], NTFY)
verif("E6d état : nombre de répliques amputées noté, 0 pour le témoin", fait("eS01E09").get("amputees") == 1 and fait("eS01E10").get("amputees") == 0,
      (fait("eS01E09"), fait("eS01E10")))
raz()
f_e4 = poser("S01E12", srt(AMPUTE[:4], marque=True))             # vrai rejet (4 répliques au lieu de 6) : l'oubli dans Lingarr reste tel quel
demande(74, "S01E12")
etat_avec([f_e4])
r, sortie = lancer_bilan(True)
verif("E6e vrai rejet : toujours supprimé par Bazarr et oublié par Lingarr", r == 0 and SUPPRIMES == [os.path.basename(f_e4["fichier"])]
      and [c.get("id") for c in RETIREES] == [74], (SUPPRIMES, RETIREES))
verif("E7 base de Lingarr lue seulement (octets inchangés)", bool(empreinte) and open(st.LINGARR_BASE, "rb").read() == empreinte)

raz()
if hasattr(st, "LINGARR_BASE") and os.path.exists(st.LINGARR_BASE):
    os.unlink(st.LINGARR_BASE)
f_e3 = poser("S01E11", srt(AMPUTE, marque=True))
etat_avec([f_e3])
r, sortie = lancer_bilan(False)
verif("E8 sans base de Lingarr : pas de comparaison, rien à signaler, traduction bonne", r == 0 and "S01E11 : bonne" in sortie and "amputée" not in sortie, sortie[-300:])
verif("E9 le script a bien le client Lingarr et la lecture du cache", all(hasattr(st, n) for n in ("Lingarr", "oublier_dans_lingarr", "cache_lingarr", "passages_perdus")))

SERVEUR.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérification(s) : %d ok, %d en échec" % (ok + ko, ok, ko))
sys.exit(1 if ko else 0)
