#!/usr/bin/env python3
"""Essai HORS LIGNE de scripts/qualite/pistes-defaut-corriger.py (pistes-defaut-corriger-20261228) : correction des drapeaux default /
forced dans l'en-tête des .mkv. Jamais la vraie bibliothèque : petits .mkv FABRIQUÉS dans un dossier temporaire (mkvmerge depuis un son
WAV d'une seconde écrit par Python et de petits .srt : ni ffmpeg, ni docker), faux Radarr / Sonarr HTTP sur la boucle locale (GET
seulement, toute autre méthode est notée), cache de pistes-defaut.py écrit dans un dossier temporaire, fausse réponse de la box, faux
mkvpropedit pour les pannes. Le vrai /usr/bin/mkvpropedit et le vrai /usr/bin/mkvmerge travaillent sur ces copies d'essai.

1. plan (fonctions pures) : cas le plus fréquent, VFF avant VFQ, audiodescription et commentaire écartés, malentendants et canadien en
   dernier, français gravé, pas de français complet, --exiger-st-fr, --marquer-forces, sonde mkvmerge = sonde ffprobe
2. simulation : bilan par catégorie, non-mkv listé, liens et liens durs refusés, dossier lié vers la bibliothèque résolu, rien d'écrit
3. application : --limite obligatoire, un seul fichier, seuls les drapeaux prévus changent (mkvmerge -J indépendant), journal, cache
4. gardes : box qui lit (arrêt), réponse anormale, fichier ouvert par un processus
5. français gravé : sous-titres jamais touchés ; non-mkv, lien, lien dur jamais touchés
6. pannes : mkvpropedit qui change autre chose -> retour immédiat réussi ; changement non réparable -> arrêt dit haut et fort
7. --retour JOURNAL : drapeaux d'avant remis, refus si le fichier a changé depuis
8. le code : une seule commande d'écriture, une seule unité systemd (le lot de nuit borné)
usage : python3 -I pistes-defaut-corriger-test.py"""
import http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, wave

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(ICI, ".."))
SCRIPT = os.path.join(SCRIPTS, "qualite", "pistes-defaut-corriger.py")
T = os.path.realpath(tempfile.mkdtemp(prefix="pistes-defaut-corriger-essai-"))
BIB, TF, TS = T + "/bib", T + "/trident-films", T + "/trident-series"
DON, JDIR, GRAVES = T + "/donnees", T + "/journaux", T + "/graves"
for v in [k for k in os.environ if k.startswith("PISTES_DEFAUT_")]:
    os.environ.pop(v)
RACINES = {"/data/library/": BIB + "/", "/data/trident/films/": TF + "/", "/data/trident/series/": TS + "/"}
os.environ.update(PISTES_DEFAUT_DONNEES=DON, PISTES_DEFAUT_CORRIGER_DIR=JDIR, PISTES_DEFAUT_CORRIGER_GRAVES=GRAVES,
                  PISTES_DEFAUT_CORRIGER_ESSAI="1", PISTES_DEFAUT_RACINES=json.dumps(RACINES), PISTES_DEFAUT_CLE="cle-factice",
                  PISTES_DEFAUT_ENTENDUES=T + "/ecoute-absente.json")
sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("pdc", SCRIPT); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:1500] if detail != "" and not cond else ""), flush=True)


# ------------------------------------------------------------------------------------------------ fabrique
for d in (BIB + "/movies", TF, TS, DON, GRAVES, T + "/src", T + "/debrid", T + "/outils"):
    os.makedirs(d)
WAV = T + "/src/son.wav"
with wave.open(WAV, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000)
SRT = T + "/src/st.srt"
open(SRT, "w").write("1\n00:00:00,100 --> 00:00:00,900\nBonjour.\n")
VIDE = "1\n00:00:00,010 --> 00:00:00,020\n\u00a0\n".encode()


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


def sans_drapeaux(j):
    j = json.loads(json.dumps(j))
    for t in j["tracks"]:
        t["properties"].pop("default_track"); t["properties"].pop("forced_track")
    return j


MULTI = (("son", "fre", 1, 0, "VFF"), ("son", "eng", 0, 0, "VO"), ("st", "fre", 1, 1, "FR Forced"), ("st", "fre", 0, 0, "FR Full"))
F = {}
F["a"] = mkv(BIB + "/movies/A (2001)/A (2001) [MULTi].mkv", *MULTI)
F["b"] = BIB + "/movies/B (2002)/B (2002).mp4"; os.makedirs(os.path.dirname(F["b"])); open(F["b"], "wb").write(b"pas un mkv" * 50)
F["c"] = mkv(TF + "/C (2003)/C (2003) [VOSTFR].mkv", *MULTI)                      # gravé : .fr.srt vidé exprès à côté
open(TF + "/C (2003)/C (2003) [VOSTFR].fr.srt", "wb").write(VIDE)
F["d"] = mkv(TF + "/D (2004)/D (2004).mkv", *MULTI)                               # gravé : dans le journal de vider.py
json.dump([{"fichier": TF + "/D (2004)/D (2004).fr.srt", "copie": "x", "avant": "y"}], open(GRAVES + "/journal.json", "w"))
open(GRAVES + "/LISTE.txt", "w").write("== CERTAINS (1)\n%s\n== A CONFIRMER (0)\n" % (TF + "/D (2004)/D (2004).fr.srt"))
vrai_e = mkv(T + "/debrid/E.mkv", *MULTI)                                         # « sur AllDebrid » : lien symbolique
os.makedirs(BIB + "/movies/E (2005)"); F["e"] = BIB + "/movies/E (2005)/E (2005).mkv"; os.symlink(vrai_e, F["e"])
F["f"] = mkv(BIB + "/movies/F (2006)/F (2006).mkv", ("son", "eng", 1, 0, ""), ("son", "fre", 0, 0, ""), ("st", "fre", 1, 0, "Full"))   # conforme
F["g"] = mkv(BIB + "/movies/G (2007)/G (2007).mkv", ("son", "eng", 1, 0, ""), ("son", "fre", 0, 0, "VFQ"), ("son", "fre", 0, 0, "VFF"),
             ("st", "eng", 0, 0, ""))                                             # film français : VF, la VFF avant la VFQ
F["h"] = mkv(TF + "/H (2008)/H (2008).mkv", ("son", "fre", 1, 0, ""), ("son", "jpn", 0, 0, ""), ("st", "fre", 0, 0, "Complet"))   # animé
F["i"] = mkv(TF + "/I (2009)/I (2009).mkv", ("son", "fre", 1, 0, ""), ("son", "eng", 0, 0, "Audio Description"), ("son", "eng", 0, 0, "Commentary"),
             ("son", "eng", 0, 0, "Main"), ("st", "fre", 0, 0, "French (Canadian)"), ("st", "fre", 0, 0, "French SDH"), ("st", "fre", 0, 0, "French"),
             ("st", "eng", 1, 0, "English"))
F["l"] = mkv(BIB + "/movies/L (2010)/L (2010).mkv", *MULTI); os.link(F["l"], T + "/src/L-lien-dur.mkv")         # liens durs multiples
F["m"] = mkv(BIB + "/movies/M (2011)/M (2011).mkv", ("son", "fre", 1, 0, ""), ("son", "eng", 0, 0, ""), ("st", "fre", 1, 1, "Forced"))  # pas de FR complet
# saison du Trident déplacée sur le pool : dossier lié vers le chemin DES CONTENEURS ; et une saison liée vers AllDebrid
F["s1"] = mkv(BIB + "/trident-series/S/Season 01/S - S01E01.mkv", *MULTI)
os.makedirs(TS + "/S"); os.symlink("/data/library/trident-series/S/Season 01", TS + "/S/Season 01")
mkv(T + "/debrid/S2/S - S02E01.mkv", *MULTI); os.symlink("/mnt/debrid/essai-absent/S2", TS + "/S/Season 02")   # readlink seulement, jamais suivi

CONT = {v: k for k, v in RACINES.items()}


def cont(h):
    for hote, c in CONT.items():
        if h.startswith(hote):
            return c + h[len(hote):]


def film(cle, titre, orig="English", genres=("Action",)):
    return {"title": titre, "year": 2000, "hasFile": True, "originalLanguage": {"name": orig}, "genres": list(genres),
            "movieFile": {"path": cont(F[cle]), "size": 1000 + ord(cle[0]), "dateAdded": "2026-12-01T00:00:00Z"}}


FILMS = [film("a", "Film A"), film("b", "Film B"), film("c", "Film C"), film("d", "Film D"), film("e", "Film E"), film("f", "Film F"),
         film("g", "Film G", "French"), film("h", "Film H", "Japanese", ("Animation",)), film("i", "Film I"), film("l", "Film L"), film("m", "Film M")]
EPISODES = [{"path": "/data/trident/series/S/Season 01/S - S01E01.mkv", "size": 2001, "dateAdded": "2026-12-01T00:00:00Z"},
            {"path": "/data/trident/series/S/Season 02/S - S02E01.mkv", "size": 2002, "dateAdded": "2026-12-01T00:00:00Z"}]
ECRITURES = []


class Arr(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.startswith("/radarr/movie"):
            d = FILMS
        elif self.path.startswith("/sonarr/series"):
            d = [{"id": 1, "title": "Série S", "seriesType": "standard", "genres": ["Drama"], "originalLanguage": {"name": "English"},
                  "statistics": {"episodeFileCount": 2}}]
        elif self.path.startswith("/sonarr/episodefile"):
            d = EPISODES
        else:
            d = None
        b = json.dumps(d).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def _autre(self):
        ECRITURES.append((self.command, self.path)); self.send_response(405); self.end_headers()
    do_POST = do_PUT = do_DELETE = do_PATCH = _autre


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Arr); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_address[1]
ENV = dict(os.environ, PISTES_DEFAUT_RADARR_URL=URL + "/radarr", PISTES_DEFAUT_SONARR_URL=URL + "/sonarr")


def ecrire_cache():
    """Le cache tel que pistes-defaut.py l'aurait écrit (mêmes tailles et dates que le faux Radarr/Sonarr)."""
    c = {}
    for f in FILMS:
        mf = f["movieFile"]; h = M.vers_hote(mf["path"])
        if os.path.islink(h):
            continue                                                             # lien AllDebrid : non lu par pistes-defaut.py
        sonde = M.vers_sonde(J(h)) if h.endswith(".mkv") else {"streams": [
            {"index": 1, "codec_type": "audio", "disposition": {"default": 1}, "tags": {"language": "fre"}},
            {"index": 2, "codec_type": "audio", "disposition": {"default": 0}, "tags": {"language": "eng"}}]}
        for s in sonde["streams"]:
            s.pop("uid", None); s.pop("ietf", None)                              # ffprobe ne les donne pas
        c[mf["path"]] = {"taille": mf["size"], "date": mf["dateAdded"], "lu": 1, "sonde": sonde}
    for e, reel in zip(EPISODES, (F["s1"], T + "/debrid/S2/S - S02E01.mkv")):
        sonde = M.vers_sonde(J(reel))
        for s in sonde["streams"]:
            s.pop("uid", None); s.pop("ietf", None)
        c[e["path"]] = {"taille": e["size"], "date": e["dateAdded"], "lu": 1, "sonde": sonde}
    M.PD.ecrire_cache(c)


def lancer(*a, env=None):
    r = subprocess.run([sys.executable, "-I", "-B", SCRIPT] + list(a), capture_output=True, text=True, env=env or ENV, timeout=300)
    return r.returncode, r.stdout + r.stderr


def etat():
    """Empreinte de tous les fichiers d'essai (taille, date, contenu) : pour prouver qu'un passage n'a rien écrit."""
    out = {}
    for r, _d, fs in os.walk(T):
        if r.startswith((DON, JDIR, T + "/outils")):
            continue
        for f in fs:
            p = os.path.join(r, f)
            if not os.path.islink(p):
                s = os.stat(p); out[p] = (s.st_size, s.st_mtime_ns, open(p, "rb").read())
    return out


def journaux():
    """Journaux des passages, du plus ancien au plus récent."""
    if not os.path.isdir(JDIR):
        return []
    return sorted((os.path.join(JDIR, f) for f in os.listdir(JDIR) if f.startswith("journal-")), key=lambda p: os.stat(p).st_ctime_ns)


def lire(j):
    return [json.loads(l) for l in open(j, encoding="utf-8")]


# ------------------------------------------------------------------------------------------------ 1. plan
print("1. plan (fonctions pures)")


def son(langue, defaut=False, titre="", comment=False):
    return {"codec_type": "audio", "codec_name": "ac3", "disposition": {"default": int(defaut), "comment": int(comment)}, "tags": {"language": langue, "title": titre}}


def st(langue, defaut=False, force=False, titre="", sdh=False):
    return {"codec_type": "subtitle", "codec_name": "subrip", "disposition": {"default": int(defaut), "forced": int(force), "hearing_impaired": int(sdh)},
            "tags": {"language": langue, "title": titre}}


def P(voulue, st_fr, *ps, **k):
    streams = [dict(s, index=i) for i, s in enumerate(ps)]
    pl = M.planifier(voulue, st_fr, M.pistes({"streams": streams}), **k)
    return pl, {c["index"]: (c.get("default"), c.get("forced")) for c in pl["changements"]}


pl, ch = P("eng", True, son("fre", True), son("eng"), st("fre", True, True), st("fre"))
verif("cas le plus fréquent : VF -> VO et français forcé -> français complet", ch == {0: ([True, False], None), 1: ([False, True], None),
      2: ([True, False], None), 3: ([False, True], None)} and pl["categorie"] == "son : VF -> VO (anglais) + ST : français forcé -> français complet", (pl, ch))
pl, ch = P("eng", True, son("eng", True), son("fre"), st("fre", True))
verif("fichier conforme : aucun changement", ch == {} and pl["niveau"] == "conforme" and not pl["laisses"], pl)
pl, ch = P("fre", False, son("eng", True), son("fre", titre="VFQ"), son("fre", titre="VFF"), st("eng", True))
verif("film français : VF, la VFF avant la VFQ, sous-titres non touchés", ch == {0: ([True, False], None), 2: ([False, True], None)}
      and pl["categorie"] == "son : anglais -> VF", (pl, ch))
pl, ch = P("eng", True, son("fre", True), son("eng", titre="Audio Description"), son("eng", titre="Director's commentary"), son("eng", titre="Main"), st("fre", True))
verif("audiodescription et commentaire jamais mis par défaut", ch == {0: ([True, False], None), 3: ([False, True], None)}, ch)
pl, ch = P("eng", True, son("fre", True), son("eng", titre="Audio Description"), st("fre", True))
verif("seule VO = audiodescription : son laissé, dit", ch == {} and any("audiodescription" in x for x in pl["laisses"]), pl)
pl, ch = P("eng", True, son("eng", True), st("eng", True), st("fre", titre="French (Canadian)"), st("fre", sdh=True), st("fre", titre="French SDH"), st("fre", titre="Français"))
verif("sous-titres : ni malentendants ni canadien si un autre français complet existe", ch == {1: ([True, False], None), 5: ([False, True], None)}
      and pl["categorie"] == "ST : anglais -> français complet", (pl, ch))
pl, ch = P("eng", True, son("eng", True), st("eng", True), st("fre", sdh=True))
verif("seul français complet = malentendants : pris quand même", ch == {1: ([True, False], None), 2: ([False, True], None)}, ch)
pl, ch = P("eng", True, son("fre", True), son("eng"), st("fre", True, True), st("fre"), grave=True)
verif("français gravé : son corrigé, AUCUN sous-titre touché", ch == {0: ([True, False], None), 1: ([False, True], None)}
      and any("gravé" in x for x in pl["laisses"]) and not pl["sans_st_fr"], (pl, ch))
pl, ch = P("eng", True, son("eng", True), st("fre", False), grave=True)
verif("français gravé : jamais de sous-titre français mis par défaut (cas « sans drapeau »)", ch == {}, (pl, ch))
pl, ch = P("eng", True, son("fre", True), son("eng"), st("fre", True, True))
verif("pas de français complet intégré : sous-titres non touchés, son corrigé et signalé « sans ST FR »", set(ch) == {0, 1} and pl["sans_st_fr"], (pl, ch))
pl, ch = P("eng", True, son("eng", True), st("eng", True), st("fre", False, True))
verif("sous-titre anglais par défaut sans français complet : laissé, dit", ch == {} and any("pas de français complet" in x for x in pl["laisses"]), (pl, ch))
pl, ch = P("eng", True, son("fre", True), son("eng"), st("fre", True, True), exiger_st_fr=True)
verif("--exiger-st-fr : le son reste en VF quand aucun sous-titre français complet n'existe", ch == {} and len(pl["laisses"]) == 1, (pl, ch))
pl, ch = P("eng", True, son("fre", True), son("eng"), st("fre", True, True), externe_fr=True, exiger_st_fr=True)
verif("un .fr.srt à côté compte comme sous-titre français", set(ch) == {0, 1} and not pl["sans_st_fr"], (pl, ch))
pl, ch = P("eng", True, son("eng", True), st("fre", True, False, "FR Forced"), st("fre"))
verif("sans --marquer-forces : le drapeau forced n'est jamais touché", ch == {1: ([True, False], None), 2: ([False, True], None)}, ch)
pl, ch = P("eng", True, son("eng", True), st("fre", True, False, "FR Forced"), st("fre"), marquer_forces=True)
verif("--marquer-forces : le français forcé d'après son titre reçoit forced=1", ch == {1: ([True, False], [False, True]), 2: ([False, True], None)}, ch)
pl, ch = P("jpn", True, son("fre", True), son("jpn"), st("fre"))
verif("animé : japonais et sous-titres français (aucun défaut -> français complet)", ch == {0: ([True, False], None), 1: ([False, True], None),
      2: ([False, True], None)} and pl["categorie"] == "son : VF -> VO (japonais) + ST : aucun défaut -> français complet", (pl, ch))
pl, ch = P("eng", True, son("und", True), son("eng"), st("und", True), st("fre"))
verif("langue non étiquetée : non jugé, rien n'est changé", ch == {}, (pl, ch))
pl, ch = P("eng", True, son("fre", True), son("eng", True), st("fre"))
verif("plusieurs défauts : un seul reste", ch == {0: ([True, False], None), 2: ([False, True], None)}, ch)
sa = M.vers_sonde(J(F["a"]))
verif("sonde mkvmerge -> même forme que le cache (index, langue, drapeaux, titre) et uid en plus",
      [(s["index"], s["codec_type"], s["tags"]["language"], s["disposition"]["default"], s["disposition"]["forced"], s["tags"]["title"]) for s in sa["streams"]]
      == [(0, "audio", "fre", 1, 0, "VFF"), (1, "audio", "eng", 0, 0, "VO"), (2, "subtitle", "fre", 1, 1, "FR Forced"), (3, "subtitle", "fre", 0, 0, "FR Full")]
      and all(isinstance(s["uid"], int) for s in sa["streams"]), sa)
ja = J(F["a"])
verif("comparer : identique -> aucun écart ; drapeau imprévu, langue ou durée changés -> écart", M.comparer(ja, ja, []) == []
      and M.comparer(ja, json.loads(json.dumps(ja).replace('"default_track": true', '"default_track": false', 1)), []) != []
      and M.comparer(ja, json.loads(json.dumps(ja).replace('"language": "eng"', '"language": "ger"')), []) != []
      and M.comparer(ja, dict(ja, container=dict(ja["container"], properties=dict(ja["container"]["properties"], duration=1))), []) != [])

# ------------------------------------------------------------------------------------------------ 2. simulation
print("2. simulation (cache, rien d'écrit)")
ecrire_cache()
avant = etat()
cache_avant = open(DON + "/cache.json").read()
c, o = lancer()
verif("simulation par défaut : code 0", c == 0, o)
verif("bilan : 8 fichiers à corriger", "À CORRIGER (.mkv, drapeaux de l'en-tête seulement) : 8 fichier(s)" in o, o)
verif("catégories comptées", "    2  son : VF -> VO (anglais) + ST : français forcé -> français complet" in o and "    3  son : VF -> VO (anglais)\n" in o and "son : anglais -> VF" in o
      and "son : VF -> VO (japonais) + ST : aucun défaut -> français complet" in o and "son : VF -> VO (anglais) + ST : anglais -> français complet" in o, o)
verif("non-mkv : listé « non corrigeable sans remux », compté, laissé", "NON CORRIGEABLES SANS REMUX (autre conteneur que .mkv, laissés) : 1 fichier(s) — mp4 : 1" in o
      and "Film B (2000) (.mp4)" in o and "B (2002).mp4\n" not in o.split("CE QUI CHANGERAIT")[1], o)
verif("français gravé : compté, sous-titres laissés", "dont 2 au français gravé dans l'image : son corrigé, sous-titres laissés" in o
      and "sous-titres : français gravé dans l'image, laissés tels quels" in o, o)
verif("son en VO sans sous-titre français : compté à part", "dont 1 où le son passe en VO SANS aucun sous-titre français complet" in o, o)
verif("liens durs multiples : refusé", "fichier à liens durs multiples (2) : refusé" in o and "Film L" not in o.split("CE QUI CHANGERAIT")[1], o)
verif("lien AllDebrid : jamais candidat (pas dans le cache)", "Film E" not in o and "pas dans le cache (liens AllDebrid, nouveaux : pistes-defaut.py d'abord) : 1" in o, o)
verif("saison liée vers la bibliothèque : chemin réel du pool", (BIB + "/trident-series/S/Season 01/S - S01E01.mkv") in o, o)
verif("saison liée vers AllDebrid : refusée", "dossier lié vers AllDebrid : refusé" in o and "S02E01" not in o.split("CE QUI CHANGERAIT")[1], o)
verif("liste fichier par fichier, piste par piste", "Film A (2000)  [son : VF -> VO (anglais) + ST : français forcé -> français complet]" in o
      and "son 0 fre « VFF » : défaut oui -> non ; son 1 eng « VO » : défaut non -> oui ; st 2 fre « FR Forced » : défaut oui -> non ; st 3 fre « FR Full » : défaut non -> oui" in o, o)
verif("fichier conforme absent de la liste", "Film F" not in o, o)
verif("la simulation n'écrit rien (vidéos, sous-titres, cache, journal)", etat() == avant and open(DON + "/cache.json").read() == cache_avant
      and not os.path.exists(JDIR), "écriture")
c, o = lancer("--simuler", "--limite", "2", "--films")
verif("--limite en simulation : les 2 premiers, les mêmes que --appliquer prendrait", c == 0 and o.split("CE QUI CHANGERAIT")[1].count("\n    son ") == 2
      and "Film A" in o.split("CE QUI CHANGERAIT")[1] and "Série S" not in o, o)
c, o = lancer("--simuler", "--fichier", F["i"])
verif("--simuler --fichier : en-tête réel et commande exacte par uid", c == 0 and "commande : /usr/bin/mkvpropedit" in o and "--edit track:=" in o
      and "--set flag-default=1" in o and "flag-forced" not in o and "son 3 eng « Main » : défaut non -> oui" in o
      and "st 6 fre « French » : défaut non -> oui" in o and "st 7 eng « English » : défaut oui -> non" in o, o)
c, o = lancer("--simuler", "--exiger-st-fr", "--resume")
verif("--exiger-st-fr : un fichier de moins, dit ; --resume : pas de liste", c == 0 and ": 7 fichier(s)" in o and "CE QUI CHANGERAIT" not in o
      and "son : VO non mise par défaut, aucun sous-titre français complet" in o, o)
verif("toujours rien d'écrit", etat() == avant and not os.path.exists(JDIR))
c, o = lancer("--simuler", "--appliquer")
verif("deux modes : usage, code 2", c == 2, o)
c, o = lancer("--inconnu")
verif("option inconnue : usage, code 2", c == 2, o)

# ------------------------------------------------------------------------------------------------ 3. application
print("3. application")
c, o = lancer("--appliquer")
verif("--appliquer sans --limite : refus, code 2, rien d'écrit", c == 2 and "exige --limite" in o and etat() == avant and not journaux(), o)
c, o = lancer("--appliquer", "--limite", "0")
verif("--limite 0 : usage, rien d'écrit", c == 2 and etat() == avant, o)
ja = J(F["a"]); taille_a = os.path.getsize(F["a"])
c, o = lancer("--appliquer", "--limite", "1")
verif("--appliquer --limite 1 : code 0, un corrigé", c == 0 and "bilan --appliquer : 1 corrigé(s), 0 refus" in o and "FAIT : vérifié par mkvmerge -J" in o, o)
apres = etat()
verif("un seul fichier a changé : le premier (Film A)", [p for p in avant if avant[p] != apres[p]] == [F["a"]], [p for p in avant if avant[p] != apres[p]])
ja2 = J(F["a"])
verif("drapeaux après : VO et français complet par défaut", flags(F["a"]) == [("aud", "fre", False, False), ("aud", "eng", True, False),
      ("sub", "fre", False, True), ("sub", "fre", True, False)], flags(F["a"]))
verif("mkvmerge -J indépendant : hors drapeaux, tout est identique (conteneur, durée, pistes, codecs, uid, langues, noms)",
      sans_drapeaux(ja) == sans_drapeaux(ja2) and ja != ja2)
verif("taille inchangée à 1 Mio près", abs(os.path.getsize(F["a"]) - taille_a) <= 1024 * 1024)
jx = journaux()
L = lire(jx[0]) if jx else []
verif("journal JSONL : avant puis après", len(jx) == 1 and [e["etape"] for e in L] == ["avant", "apres"], L)
e0, e1 = (L + [{}, {}])[:2]
verif("journal « avant » : taille, date, drapeaux de toutes les pistes, commande", e0.get("taille_avant") == taille_a and abs(e0.get("mtime_avant", 0) - avant[F["a"]][1] / 1e9) < 0.001
      and [(d["type"], d["default"], d["forced"]) for d in e0.get("pistes_avant", [])] == [("audio", True, False), ("audio", False, False),
      ("subtitles", True, True), ("subtitles", False, False)] and e0.get("commande", [""])[0] == "/usr/bin/mkvpropedit" and e0.get("fichier") == F["a"]
      and e0.get("chemin_arr") == cont(F["a"]), e0)
verif("journal « après » : ok, aucun écart, taille et date relevées", e1.get("ok") is True and e1.get("ecarts") == [] and "taille_apres" in e1 and "mtime_apres" in e1
      and [d["default"] for d in e1.get("pistes_apres", [])] == [False, True, False, True], e1)
verif("le retour est dit", "--retour " in o and jx and jx[0] in o, o)
verif("cache de pistes-defaut.py : l'entrée du fichier corrigé est retirée, les autres gardées",
      cont(F["a"]) not in M.PD.lire_cache() and cont(F["h"]) in M.PD.lire_cache())
ecrire_cache()
c, o = lancer("--simuler", "--resume")
verif("fichier corrigé : n'est plus proposé", c == 0 and ": 7 fichier(s)" in o and "Film A" not in o, o)
c, o = lancer("--appliquer", "--fichier", F["a"])
verif("deuxième passage sur le même fichier : rien à corriger, rien d'écrit", c == 0 and "rien à corriger" in o and etat() == apres, o)
c, o = lancer("--appliquer", "--fichier", cont(F["g"]), "--fichier", F["i"])
verif("--fichier (chemin des conteneurs ou de la station, répétable) : 2 corrigés", c == 0 and "2 corrigé(s)" in o, o)
verif("film français : VFF par défaut, pas la VFQ ; sous-titres intacts", flags(F["g"]) == [("aud", "eng", False, False), ("aud", "fre", False, False),
      ("aud", "fre", True, False), ("sub", "eng", False, False)], flags(F["g"]))
verif("audiodescription, commentaire, canadien, malentendants écartés", [x[2] for x in flags(F["i"])] == [False, False, False, True, False, False, True, False], flags(F["i"]))
c, o = lancer("--appliquer", "--fichier", T + "/src/son.wav")
verif("fichier inconnu de Radarr et de Sonarr : refusé", c == 1 and "inconnu" in o, o)

# ------------------------------------------------------------------------------------------------ 4. gardes
print("4. gardes d'avant écriture")
ecrire_cache()
avant = etat(); nj = len(journaux())
KODI = T + "/outils/kodi.json"
open(KODI, "w").write('[{"playerid": 1, "type": "video"}]')
c, o = lancer("--appliquer", "--limite", "5", env=dict(ENV, PISTES_DEFAUT_CORRIGER_KODI=KODI))
verif("la box lit : ARRÊT du passage, rien d'écrit, pas de journal", c == 1 and "ARRÊT : la box lit quelque chose" in o and o.count("ARRÊT") == 1
      and etat() == avant and len(journaux()) == nj, o)
open(KODI, "w").write('{"error": "x"}')
c, o = lancer("--appliquer", "--fichier", F["h"], env=dict(ENV, PISTES_DEFAUT_CORRIGER_KODI=KODI))
verif("réponse anormale de la box : refus, rien d'écrit", c == 1 and "réponse anormale de la box" in o and etat() == avant, o)
open(KODI, "w").write("[]")
with open(F["h"], "rb") as tenu:
    c, o = lancer("--appliquer", "--fichier", F["h"], env=dict(ENV, PISTES_DEFAUT_CORRIGER_KODI=KODI))
verif("fichier ouvert par un autre processus : refus, rien d'écrit", c == 1 and "fichier ouvert par" in o and etat() == avant and len(journaux()) == nj, o)
c, o = lancer("--appliquer", "--fichier", F["h"], env=dict(ENV, PISTES_DEFAUT_CORRIGER_KODI=KODI))
verif("box au repos, fichier fermé : corrigé (animé : japonais + sous-titre français)", c == 0 and flags(F["h"]) == [("aud", "fre", False, False),
      ("aud", "jpn", True, False), ("sub", "fre", True, False)], o + str(flags(F["h"])))

# ------------------------------------------------------------------------------------------------ 5. gravé, non-mkv, liens
print("5. français gravé, non-mkv, liens")
st_c, st_d = flags(F["c"])[2:], flags(F["d"])[2:]
c, o = lancer("--appliquer", "--fichier", F["c"], "--fichier", F["d"], "--sans-drapeau", "--marquer-forces")
verif("gravé (.fr.srt vidé à côté ; journal de vider.py) : son corrigé", c == 0 and "2 corrigé(s)" in o and [x[2] for x in flags(F["c"])[:2]] == [False, True]
      and [x[2] for x in flags(F["d"])[:2]] == [False, True], o)
verif("gravé : AUCUN drapeau de sous-titre touché, même avec --sans-drapeau et --marquer-forces", flags(F["c"])[2:] == st_c and flags(F["d"])[2:] == st_d,
      (flags(F["c"]), flags(F["d"])))
verif("le .fr.srt vidé exprès est intact", open(TF + "/C (2003)/C (2003) [VOSTFR].fr.srt", "rb").read() == VIDE)
avant = etat()
c, o = lancer("--appliquer", "--fichier", F["b"])
verif("non-mkv : refusé, intact", c == 0 and "pas un .mkv : non corrigeable sans remux" in o and etat() == avant, o)
c, o = lancer("--appliquer", "--fichier", F["e"])
verif("lien symbolique (AllDebrid) : refusé, cible intacte", "lien symbolique" in o and "corrigé(s)" not in o and etat() == avant
      and flags(vrai_e)[0][2] is True, o)
c, o = lancer("--appliquer", "--fichier", F["l"])
verif("liens durs multiples : refusé, intact", "liens durs multiples" in o and etat() == avant, o)
c, o = lancer("--appliquer", "--fichier", "/data/trident/series/S/Season 02/S - S02E01.mkv")
verif("saison liée vers AllDebrid : refusée, intacte", "dossier lié vers AllDebrid" in o and etat() == avant, o)
for mauvais, quoi in ((T + "/src/L-lien-dur.mkv", "hors bibliothèque"), (BIB + "/movies/../movies/A (2001)/A (2001) [MULTi].mkv", "« .. »")):
    try:
        M.controle_fichier(mauvais); r = False
    except M.Refus:
        r = True
    verif("contrôle de fichier : %s refusé" % quoi, r)

# ------------------------------------------------------------------------------------------------ 6. pannes
print("6. pannes : la vérification mkvmerge -J et le retour immédiat")
FAUX = T + "/outils/faux-mkvpropedit.py"
MARQUE = T + "/outils/marque"
open(FAUX, "w").write('''import os, subprocess, sys
a = sys.argv[1:]
m = %r
if os.path.exists(m):
    quoi = open(m).read().strip(); os.remove(m)
    a += ["--edit", "track:a1", "--set", "flag-forced=1"] if quoi == "drapeau" else ["--edit", "track:a1", "--set", "language=ger"]
sys.exit(subprocess.run(["/usr/bin/mkvpropedit"] + a).returncode)
''' % MARQUE)
ENVF = dict(ENV, PISTES_DEFAUT_CORRIGER_MKVPROPEDIT=json.dumps([sys.executable, FAUX]))
js1, jm = J(F["s1"]), J(F["m"])                      # ordre du passage : Film M (pool) puis Série S
open(MARQUE, "w").write("drapeau")
c, o = lancer("--appliquer", "--fichier", F["s1"], "--fichier", F["m"], env=ENVF)
verif("un drapeau imprévu a changé : échec dit, retour immédiat, code 1", c == 1 and "ÉCHEC de la vérification" in o and "retour immédiat fait" in o
      and "0 corrigé(s)" in o and "piste 0 : forced_track vaut True, attendu False" in o, o)
verif("après le retour immédiat : mkvmerge -J identique à l'avant", J(F["m"]) == jm)
verif("le passage s'arrête au premier échec (le fichier suivant n'est pas touché)", "le passage s'arrête" in o and "Série S" not in o and J(F["s1"]) == js1, o)
L = lire(journaux()[-1])
verif("journal : avant, après (ok faux, écarts), retour-immediat (ok)", [e["etape"] for e in L] == ["avant", "apres", "retour-immediat"] and L[1]["ok"] is False
      and L[1]["ecarts"] and L[2]["ok"] is True and L[0]["fichier"] == F["m"], L)
open(MARQUE, "w").write("langue")
c, o = lancer("--appliquer", "--fichier", F["s1"], "--fichier", F["m"], env=ENVF)
verif("autre chose qu'un drapeau a changé (langue) : RETOUR IMMÉDIAT INCOMPLET dit, arrêt, code 1", c == 1 and "RETOUR IMMÉDIAT INCOMPLET" in o
      and "piste 0 modifiée (language" in o and "Série S" not in o and J(F["s1"]) == js1, o)
verif("… mais les drapeaux, eux, sont remis", flags(F["m"]) == [(t["type"][:3], "ger" if i == 0 else t["properties"]["language"], t["properties"]["default_track"],
      t["properties"]["forced_track"]) for i, t in enumerate(jm["tracks"])], flags(F["m"]))
L = lire(journaux()[-1])
verif("journal : retour-immediat noté incomplet, avec les écarts restants", L[-1]["etape"] == "retour-immediat" and L[-1]["ok"] is False and L[-1]["ecarts"], L[-1])
subprocess.run(["/usr/bin/mkvpropedit", "-q", F["m"], "--edit", "track:a1", "--set", "language=fre"], check=True)      # l'essai répare son propre dégât
verif("(copie d'essai remise en état pour la suite)", J(F["m"]) == jm)

# ------------------------------------------------------------------------------------------------ 7. retour
print("7. --retour JOURNAL")
c, o = lancer("--appliquer", "--fichier", F["s1"], "--fichier", F["m"])
verif("deux corrections dans un même journal", c == 0 and "2 corrigé(s)" in o and J(F["s1"]) != js1 and J(F["m"]) != jm, o)
jr = journaux()[-1]
subprocess.run(["/usr/bin/mkvpropedit", "-q", F["m"], "--edit", "track:a1", "--set", "flag-default=1"], check=True)    # changé « par ailleurs » depuis
jm_change = J(F["m"])
c, o = lancer("--retour", jr)
verif("--retour : le fichier inchangé depuis est remis, l'autre est refusé (drapeaux changés depuis), code 1", c == 1 and "1 remis, 1 refus" in o
      and "drapeaux changés depuis la correction" in o, o)
verif("--retour : mkvmerge -J strictement identique à l'avant", J(F["s1"]) == js1)
verif("--retour : le fichier changé par ailleurs n'est pas touché", J(F["m"]) == jm_change)
L = lire(jr)
verif("--retour journalisé dans le même journal", [e["action"] for e in L][-2:] == ["retour", "retour"] and L[-1]["ok"] is True, L[-2:])
subprocess.run(["/usr/bin/mkvpropedit", "-q", F["m"], "--edit", "track:a1", "--set", "flag-default=0"], check=True)
c, o = lancer("--retour", jr)
verif("second --retour : le fichier restant est remis ; mkvmerge -J identique à l'avant", c == 0 and "1 remis, 0 refus" in o and J(F["m"]) == jm, o)
c, o = lancer("--retour", jr)
verif("troisième --retour : rien à remettre", c == 0 and "rien à remettre" in o, o)
open(KODI, "w").write('[{"playerid": 1, "type": "video"}]')
c, o = lancer("--appliquer", "--fichier", F["m"]); jr2 = journaux()[-1]
c, o = lancer("--retour", jr2, env=dict(ENV, PISTES_DEFAUT_CORRIGER_KODI=KODI))
verif("--retour pendant une lecture sur la box : arrêt, rien d'écrit", c == 1 and "ARRÊT : la box lit" in o and J(F["m"]) != jm, o)
c, o = lancer("--retour", T + "/absent.jsonl")
verif("--retour d'un journal absent : code 2", c == 2, o)
c, o = lancer("--retour")
verif("--retour sans journal : usage", c == 2, o)

# ------------------------------------------------------------------------------------------------ 8. le code
print("8. le code")
src = open(SCRIPT, encoding="utf-8").read()
code = src.split('"""', 2)[2]
verif("une seule façon d'écrire dans une vidéo : commande() = mkvpropedit … --set flag-default / flag-forced", code.count("MKVPROPEDIT +") == 1
      and code.count('"--set"') == 2 and '"flag-default=%d"' in code and '"flag-forced=%d"' in code and "language=" not in code)
verif("ni réencodage, ni remux, ni copie, ni suppression, ni renommage", not any(x in code for x in ("ffmpeg", '"-o"', "--output", "shutil", "os.remove", "os.unlink",
      "os.rename", "os.replace", "copyfile", "os.utime", "mkvextract")), [x for x in ("ffmpeg", '"-o"', "shutil", "os.remove", "os.replace") if x in code])
verif("aucune écriture vers Radarr, Sonarr, Bazarr (GET seulement) ni vers la box (Player.GetActivePlayers seulement)", ECRITURES == []
      and "urllib" not in code and code.count(".rpc(") == 1 and 'rpc("Player.GetActivePlayers"' in code, ECRITURES)
verif("--limite obligatoire avec --appliquer", "exige --limite" in code)
# pistes-nuit-20261229 : l'outil a désormais UNE unité, le lot de nuit borné (essai : pistes-defaut-lot-test.py) ; aucune autre ne le lance
unites = sorted(f for f in os.listdir(SCRIPTS) if f.endswith(".service") and "pistes-defaut-corriger.py" in open(os.path.join(SCRIPTS, f), encoding="utf-8").read())
verif("une seule unité systemd lance l'outil : le lot de nuit borné (--nuit --limite)", unites == ["media-pistes-defaut-lot.service"], unites)
verif("fins de ligne LF", "\r" not in src)

if not os.environ.get("ESSAI_GARDER"): shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
