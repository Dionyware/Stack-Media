#!/usr/bin/env python3
"""Vague 3, lot 16 (26/12/2026) : démarrage d'un second profil adulte (« Note dix titres que tu connais »).
Essai HORS LIGNE : liste « depart » de pour_toi.py (fonction pure), route GET /w/gouts/depart (gestes.py, faux gestionnaire, dossier
temporaire), règles de gestes.js (fonction pure exécutée par node, une seule action en couleur, aucune écriture hors de la route de note).
Aucune requête, aucune demande. Usage : python3 -I pwa-depart-20261226-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
FONC = os.path.join(os.path.dirname(os.path.dirname(APP)), "..", "scripts", "fonctions")
FONC = os.path.abspath(FONC if os.path.isdir(FONC) else os.path.join(ICI, "..", "fonctions"))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n, d=APP):
    try:
        with open(os.path.join(d, n), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


D = tempfile.mkdtemp(prefix="pwa-depart-")
F, GO = D + "/fonctions", D + "/intelligence/gouts"
for x in (F, GO):
    os.makedirs(x)
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=F, CATALOGUE_CRITERES=D + "/catalogue.json")
sys.dont_write_bytecode = True
try:
    # ---------------------------------------------------------------- 1. pour_toi.depart (station)
    print("1. liste « depart » (scripts/fonctions/pour_toi.py)")
    sys.path.insert(0, FONC)
    fc = types.ModuleType("fonctions_commun")
    fc.affiche = lambda x: x
    sys.modules.setdefault("fonctions_commun", fc)
    try:
        import pour_toi
        dep = getattr(pour_toi, "depart", None)
    except Exception as e:
        dep = None
        print("    (pour_toi illisible : %s)" % e)
    verifier("fonction depart présente", callable(dep))
    if callable(dep):
        cat = [{"cle": "film-%d" % i, "genre": "movie", "tmdb": i, "titre": "Film %d" % i, "annee": 2000 + i % 20, "affiche": "",
                "duree_min": 100, "genres": [["Drame", "Action", "Comédie", "Animation", "Science-Fiction", "Horreur", "Thriller", "Aventure"][i % 8]],
                "votes": 10000 - i * 10, "note": 7.0} for i in range(1, 60)]
        cat.append({"cle": "film-999", "genre": "movie", "tmdb": 999, "titre": "Sans vote", "affiche": "", "duree_min": None, "genres": ["Drame"], "votes": 0, "note": 9.9})
        cat.append({"cle": "serie-5", "genre": "tv", "tmdb": 5, "titre": "Série connue", "affiche": "", "duree_min": None, "genres": ["Policier"], "votes": 99999, "note": 8.0})
        l = dep(cat)
        g = {}
        for x in l:
            k = x["raison"].split(",")[0].rstrip(".")
            g[k] = g.get(k, 0) + 1
        verifier("au plus 20 titres", 0 < len(l) <= 20, len(l))
        verifier("variés : au plus 3 par genre principal", max(g.values()) <= 3, g)
        verifier("les plus connus d'abord (votes)", l[0]["cle"] == "serie-5", l[0])
        verifier("jamais un titre sans vote", all(x["cle"] != "film-999" for x in l))
        verifier("forme de carte : cle, genre, tmdb, titre, raison", all({"cle", "genre", "tmdb", "titre", "raison"} <= set(x) for x in l), l[0])
        verifier("ordre stable (deux calculs identiques)", dep(list(reversed(cat))) == l)
        verifier("catalogue vide : liste vide", dep([]) == [])
        src = lire("pour_toi.py", FONC)
        verifier("écrite dans pour-toi.json (champ depart) et décrite dans « forme »", '"depart": depart(cat)' in src and "depart[{cle" in src)

    # ---------------------------------------------------------------- 2. route /w/gouts/depart (page)
    print("2. route GET /w/gouts/depart (gestes.py)")
    sys.path.insert(0, APP)

    class Foyer(types.ModuleType):
        pid = "camille"

        def qui(self):
            return self.pid

        def enfant(self, p):
            return p == "enfants"

    class Notes(types.ModuleType):
        N = {}
        casse = False

        def toutes(self, p):
            if self.casse:
                raise OSError("base absente")
            return dict(self.N.get(p, {}))

    FO, NO = Foyer("foyer"), Notes("notes")
    sys.modules.update(foyer=FO, notes=NO)
    import gestes

    class H:
        def __init__(self, chemin, impose=None, web=True):
            self.path, self.impose, self.web, self.rep = chemin, impose, web, None
            self.headers = {"Content-Type": "application/json", "X-Requested-With": "demandes"}

        def exiger_web(self):
            if not self.web:
                self.rep = (401, {})
            return self.web

        def profil_impose(self):
            return self.impose

        def origine_ok(self):
            return True

        def corps_json(self, brut=False):
            return {}

        def envoyer(self, code, d, *a, **k):
            self.rep = (code, d)

    def appel(ch="/w/gouts/depart", meth="GET", **k):
        h = H(ch, **k)
        return h.rep if gestes.route(h, meth, ch.split("?")[0]) else None

    def ecrire(ch, d):
        with open(ch, "w", encoding="utf-8") as h:
            h.write(d if isinstance(d, str) else json.dumps(d))

    try:
        r = appel()
        verifier("sans pour-toi.json : 200, rien proposé", r and r[0] == 200 and r[1]["montrer"] is False and r[1]["titres"] == [], r)
        for m in ("", "[]", '{"depart": 4}', '{"depart": [1, null, {"genre": "x"}, {"genre": "movie", "tmdb": "7"}, {"genre": "movie", "tmdb": true, "titre": "b"}]}'):
            ecrire(F + "/pour-toi.json", m)
            r = appel()
            verifier("pour-toi.json abîmé (%s) : 200, rien proposé" % m[:24], r and r[0] == 200 and r[1]["titres"] == [] and not r[1]["montrer"], r)
        L = [{"cle": "film-%d" % i, "genre": "movie", "tmdb": i, "titre": "Film %d" % i, "annee": 2001, "affiche": "/w/img/film-%d.webp" % i} for i in range(1, 13)]
        L.append({"cle": "serie-50", "genre": "tv", "tmdb": 50, "titre": "Série", "annee": None, "affiche": "javascript:alert(1)"})
        ecrire(F + "/pour-toi.json", {"depart": L})
        r = appel()
        verifier("profil avec 0 note : proposé", r[0] == 200 and r[1]["montrer"] is True and r[1]["notes"] == 0 and len(r[1]["titres"]) == 13, r)
        t = r[1]["titres"]
        verifier("forme : type, tmdb, titre, annee, poster", all(set(x) == {"type", "tmdb", "titre", "annee", "poster"} for x in t), t[0])
        verifier("affiche douteuse remplacée (pas de javascript:)", not any("javascript" in x["poster"] for x in t), t[-1])
        NO.N = {"camille": {("movie", 1): {"etoiles": 5}, ("movie", 2): {"etoiles": 1}}}
        r = appel()
        verifier("titres déjà notés retirés", [x["tmdb"] for x in r[1]["titres"]][:2] == [3, 4] and r[1]["notes"] == 2 and r[1]["montrer"], r[1]["titres"][:2])
        ecrire(GO + "/camille.json", {"titres": {"ecartes": [{"cle": "film-3"}], "voulus": []}})
        r = appel()
        verifier("titres écartés (« Pas pour moi ») retirés", 3 not in [x["tmdb"] for x in r[1]["titres"]], r[1]["titres"][:2])
        NO.N = {"camille": {("movie", 100 + i): {"etoiles": 4} for i in range(5)}}
        r = appel()
        verifier("5 notes ou plus : plus proposé", r[1]["montrer"] is False and r[1]["notes"] == 5, r[1])
        NO.N = {"camille": {("movie", i): {"etoiles": 4} for i in range(1, 9)}}
        r = appel()
        verifier("moins de 6 titres restants : rien proposé", r[1]["montrer"] is False, r[1])
        NO.N, NO.casse = {}, True
        r = appel()
        verifier("notes illisibles : rien proposé, pas d'erreur", r and r[0] == 200 and r[1]["montrer"] is False, r)
        NO.casse = False
        r = appel(impose="enfants")
        verifier("profil Enfants (cookie) : jamais proposé", r == (200, {"ok": True, "montrer": False, "notes": 0, "titres": []}), r)
        FO.pid = "enfants"
        r = appel()
        verifier("profil Enfants (X-Profil) : jamais proposé", r[1]["montrer"] is False and r[1]["titres"] == [], r)
        FO.pid = "camille"
        verifier("sans connexion web : refusé", appel(web=False) == (401, {}))
        verifier("POST sur la route : pas pris en charge", appel(meth="POST") is None)
        verifier("autres routes inchangées : /w/gouts répond toujours", appel("/w/gouts")[0] == 200)
        gp = lire("gestes.py")
        verifier("lecture seule : depart() n'écrit rien", "def depart(" in gp and not re.search(r"def depart\(.*?(ecrire|open\(|noter\()", gp.split("# ---------------------------------------------------------------- routes")[0].split("def depart(")[-1], re.S))

    except (TypeError, KeyError, IndexError) as e:
        verifier("route /w/gouts/depart utilisable", False, repr(e))

    # ---------------------------------------------------------------- 3. gestes.js
    print("3. page (gestes.js)")
    js = lire("gestes.js")
    m = re.search(r"^function nivSuivant\(n\)\{.*?\}$", js, re.M)
    verifier("fonction pure nivSuivant présente", bool(m))
    if m and shutil.which("node"):
        o = subprocess.run(["node", "-e", m.group(0) + ';console.log(JSON.stringify(["","aime","adore","x"].map(nivSuivant)))'], capture_output=True, text=True, timeout=20)
        verifier("un toucher J'aime, deux J'adore, trois retire", o.stdout.strip() == '["aime","adore","","aime"]', o.stdout + o.stderr)
    bloc = js.split("vague 3, lot 16 : démarrage")[-1] if "vague 3, lot 16 : démarrage" in js else ""
    verifier("ligne d'accueil « Note dix titres que tu connais » et « Passer »", "Note dix titres que tu connais" in bloc and "data-ge-dep-passer" in bloc)
    verifier("une seule action en couleur (laiton) dans la feuille", js.count("background:var(--laiton)") == 1 and ".ge-dep-fin button{" in js)
    verifier("notes par la route habituelle (noterTitre), aucun autre envoi", "window.noterTitre(" in bloc and "post(" not in bloc.replace("window.noterTitre(", "") and "fetch(" not in bloc)
    verifier("« Passer » et « C'est fait » mémorisés par profil sur l'appareil", '"gouts-depart:"+quiDep()' in bloc and 'retirerDep("passe")' in bloc and 'retirerDep("fait")' in bloc)
    verifier("jamais pour le profil Enfants", "body.enfants #ge-dep{display:none!important}" in js and bloc.count("enf()") >= 3)
    verifier("affiches : adresses locales ou https seulement", "(https:\\/\\/|\\/w\\/img\\/)" in bloc)
    verifier("cibles de toucher ≥ 44 px", all(("min-height:%dpx" % v) in js for v in (44, 48, 64)))
    verifier("pas de mot technique ni de version", not re.search(r"\b(4K|HDR|1080p|Go|Radarr|Sonarr|TMDb|[Vv]ersions?)\b", bloc))
    nj = lire("notes.js")
    verifier("noterTitre de notes.js (déjà exposé, route /w/noter existante)", "window.noterTitre=noter" in nj and '"/w/noter"' in nj)
    verifier("rien sur le choix ni la prise de versions", all("versions" not in lire(n).split("lot 16")[-1] for n in ("gestes.js",)))
    pe = lire("pwa_essai_commun.py", os.path.join(APP, "..", "..", "..", "scripts"))
    verifier("garde-fous des essais : la lecture /w/gouts/depart est admise", (not pe) or '"/w/gouts/depart"' in pe)
finally:
    shutil.rmtree(D, ignore_errors=True)
print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
