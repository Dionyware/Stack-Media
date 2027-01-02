#!/usr/bin/env python3
"""Essais des filtres rapides de la section Films, sans box ni Kodi. Code 0 = tout passe.
  python3 -I scripts/tests/filtres-films-test.py                  listes (traduites en SQL comme Kodi 21.3) et pose sur une fausse box
  python3 -I scripts/tests/filtres-films-test.py --base FICHIER   en plus : nombre de films de chaque liste dans une COPIE de MyVideos131.db (lecture seule)
Traduction relue dans SmartPlayList.cpp, DatabaseQuery.cpp et SortUtils.cpp (21.3-Omega). Champs de R10 et de T5a : table lue dans leurs kodi.bin."""
import contextlib, glob, importlib.util, io, json, os, re, sqlite3, subprocess, sys, tempfile
import xml.etree.ElementTree as ET
R = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); sys.dont_write_bytecode = True
sp = importlib.util.spec_from_file_location("pose", R + "/scripts/filtres-films-box.py"); B = importlib.util.module_from_spec(sp); sp.loader.exec_module(B)
B.time.sleep = lambda s: None
HEURE = [20990000000000]
def heure(*_): HEURE[0] += 1; return "%d-%06d" % divmod(HEURE[0], 1000000)      # une copie par pose, même dans la même seconde
B.time.strftime = heure
KIT = R + "/plan/am6b/kit/filtres-films/"
OFFICIELS = {"hdrtype": "strHdrType", "audiocodec": "strAudioCodec", "videoresolution": "", "time": "", "playcount": ""}
CHAMPS = {"officiel": OFFICIELS, "t5a": dict(OFFICIELS, dvprofile="strDvProfile", hdrtypealt="strHdrTypeAlt"),
          "r10": dict(OFFICIELS, dvprofile="strDvProfile", hdrtypealt="strHdrTypeAlt", audioprofile="strAudioProfile")}
n = 0


def ok(c, m):
    global n
    n += 1
    if not c: sys.exit("ÉCHEC : " + m)


def sql(chemin, systeme):
    """Clause WHERE de Kodi. Champ inconnu : Kodi écrit « () », requête fausse, liste vide."""
    r = ET.parse(chemin).getroot(); ok(r.tag == "smartplaylist" and r.get("type") == "movies" and r.findtext("match") == "all", "forme de " + chemin)
    clauses = []
    for x in r.findall("rule"):
        c, o, vals = x.get("field"), x.get("operator"), [v.text for v in x.findall("value")]; ou = []
        for v in vals:
            if c not in CHAMPS[systeme]: ou.append("()"); continue
            if c == "time":
                h, m, s = map(int, v.split(":")); ou.append("(CAST(movie_view.c11 as INTEGER) %s %d)" % ({"lessthan": "<", "greaterthan": ">"}[o], h * 3600 + m * 60 + s))
            elif c == "playcount":
                ok((o, v) == ("is", "0"), "règle playcount"); ou.append("(movie_view.playCount IS NULL OR movie_view.playCount = 0)")
            elif c == "videoresolution":
                ok((o, v) == ("greaterthan", "1080"), "règle videoresolution"); ou.append("(movie_view.idFile IN (SELECT DISTINCT idFile FROM streamdetails WHERE iVideoWidth > 1920))")
            else:
                ok(o == "is" and "," not in v, "règle " + c)
                ou.append("(EXISTS (SELECT 1 FROM streamdetails WHERE streamdetails.idFile = movie_view.idFile AND %s IN ('%s')))" % (CHAMPS[systeme][c], v))
        clauses.append("(" + " OR ".join(ou) + ")")
    return " AND ".join(clauses) or "1"


def films(db, chemin, systeme):
    try: return [i for i, in db.execute("SELECT idMovie FROM movie_view WHERE " + sql(chemin, systeme))]
    except sqlite3.OperationalError: return []


def fichiers(v, fel=True): return [KIT + d + "/" + os.path.basename(f) for d in ["commun", v] + (["attente-t5a"] if fel else []) for f in sorted(glob.glob(KIT + d + "/*.xsp"))]
def nom(f): return os.path.basename(f)[:-4]


# 1. chaque fichier : pas de sagas regroupées (sauf « Tous les films », qui garde ses dossiers de sagas), du plus récent au plus ancien, pas de limite
for f in glob.glob(KIT + "*/*.xsp"):
    r = ET.parse(f).getroot(); o = r.find("order")
    ok((o.text, o.get("direction"), r.findtext("group"), r.find("limit")) == ("year", "descending", None if nom(f) == "kit-films-par-date" else "none", None) and r.findtext("name"), "tri de " + f)
ok({nom(f) for f in glob.glob(KIT + "r10/*")} == {nom(f) for f in glob.glob(KIT + "t5a/*")}, "mêmes listes en R10 et T5a")

# 2. listes sur une petite base : (durée en s, lectures, largeur, hdr, profil DV, codec R10, profil audio R10, codec T5a)
F = {1: (7199, None, 3840, "dolbyvision", "7.6 FEL", "truehd", "Dolby Atmos", "truehd_atmos"), 2: (7200, 1, 1920, "", "", "eac3", "Dolby Atmos", "eac3_ddp_atmos"),
     3: (5999, 0, 3836, "hdr10", "", "dtshd_ma", "DTS:X", "dtshd_ma_x"), 4: (6000, 2, 1916, "", "", "dtshd_ma", "DTS:X IMAX", "dtshd_ma_x_imax"),
     5: (0, None, 1280, "", "", "truehd", "", "truehd"), 6: (10800, 0, 3840, "dolbyvision", "7.6 MEL", "dtshd_ma", "", "dtshd_ma")}
def base(systeme):
    db = sqlite3.connect(":memory:"); db.execute("CREATE TABLE movie_view (idMovie, idFile, c11 text, playCount integer)")
    db.execute("CREATE TABLE streamdetails (idFile, iVideoWidth, strHdrType, strHdrTypeAlt, strDvProfile, strAudioCodec, strAudioProfile)")
    for i, (d, p, l, h, dv, c1, a, c2) in F.items():
        db.execute("INSERT INTO movie_view VALUES (?,?,?,?)", (i, i + 100, str(d), p)); db.execute("INSERT INTO streamdetails VALUES (?,?,?,'',?,NULL,NULL)", (i + 100, l, h, dv))
        db.execute("INSERT INTO streamdetails VALUES (?,NULL,NULL,NULL,NULL,?,?)", (i + 100, c1 if systeme == "r10" else c2, a if systeme == "r10" else ""))
    return db
ATTENDU = {"kit-films-par-date": [1, 2, 3, 4, 5, 6], "dolby-vision": [1, 6], "4k": [1, 3, 6], "dolby-atmos": [1, 2], "dts-x": [3, 4], "non-vus": [1, 3, 5, 6],
           "moins-de-2h": [1, 3, 4], "moins-de-1h40": [3], "dolby-vision-fel": [1], "dolby-vision-mel": [6]}
for v in ("r10", "t5a"):
    db = base(v); vu = {nom(f): films(db, f, v) for f in fichiers(v)}
    ok(vu == ATTENDU, "%s : %s" % (v, {k: (vu.get(k), ATTENDU[k]) for k in ATTENDU if vu.get(k) != ATTENDU[k]}))
ok(films(base("t5a"), KIT + "r10/dolby-atmos.xsp", "t5a") == [], "la version R10 est vide en T5a : d'où les deux variantes")
ok(films(base("r10"), KIT + "t5a/dolby-atmos.xsp", "r10") == [], "la version T5a est vide en R10")
for f in fichiers("t5a", False): sql(f, "officiel"); ok(all(x.get("field") in OFFICIELS for x in ET.parse(f).getroot().findall("rule")), "champ hors Kodi 21.3 : " + f)

# 3. pose sur une fausse box (vrai shell, faux Kodi)
with tempfile.TemporaryDirectory(prefix="filtres-pose-") as T:
    P = T + "/home"; N = os.path.dirname(P + "/" + B.MENU); G = T + "/skin"; os.makedirs(N); os.makedirs(G); os.makedirs(P + "/playlists/video"); os.makedirs(T + "/st")
    SOURCE = json.load(open(R + "/installation/box/modeles/profils/principal/" + B.MENU, encoding="utf-8")); depart = json.dumps(SOURCE, ensure_ascii=False, indent=4).encode()
    open(P + "/" + B.MENU, "wb").write(depart); open(P + "/playlists/video/kit-films-action.xsp", "w").write("autre")
    gen = G + "/script-skinvariables-generator-includes--kodiprofile-aa.xml"; open(gen, "w").write("vieux")
    B.P, B.ST, B.GENERES, B.KODI = P, T + "/st/%s", G + "/script-skinvariables-generator-includes--kodiprofile-*.xml", T + "/kodi.bin"
    os.environ["KODI_VERROU_CHEMIN"] = T + "/VERROU"
    S = type("S", (), dict(joueurs=[], repos=True, profil="home", casse=None, os=True, compte=5, recharges=0, tick=1000, tot=False))
    def systeme(v): open(B.KODI, "w").write("audioprofile" if v == "r10" else "strAudioProfile")
    systeme("r10")
    def rssh(cmd, entree=None):
        if "os-release" in cmd: return b'NAME="CoreELEC"\nID="coreelec"\n' if S.os else b'NAME="Ubuntu"\nID=ubuntu\n'
        if cmd.startswith("kodi-send"):
            S.tick += 60; open(gen, "w").write(open(P + "/" + B.MENU).read()); os.utime(gen, (S.tick, S.tick)); return b""
        if S.casse and S.casse in cmd and "claude-new" in cmd: S.casse = None; S.tot = b"guid-filtres-rapides" in open(P + "/" + B.MENU, "rb").read(); raise SystemExit("coupure simulée")
        r = subprocess.run(["sh", "-c", cmd.replace("/storage/backup", T + "/backup")], input=entree or b"", capture_output=True); ok(r.returncode == 0, "commande : %s %s" % (cmd, r.stderr)); return r.stdout
    def rpc(m, p=None):
        if m == "Player.GetActivePlayers": return S.joueurs
        if m == "Profiles.GetCurrentProfile": return {"label": S.profil}
        ok(m == "Files.GetDirectory" and p["directory"].startswith("videodb://movies/titles/?xsp=%7B"), "seulement des lectures : " + m); return {"limits": {"total": S.compte}}
    def recharger(): S.recharges += 1; return True
    B.rssh, B.rpc, B.au_repos, B.recharger_skin = rssh, rpc, lambda: S.repos, recharger
    def etat(): return {os.path.relpath(os.path.join(d, f), P): open(os.path.join(d, f), "rb").read() for d, _, fs in os.walk(P) for f in fs}
    def go(*a):
        s = io.StringIO()
        with contextlib.redirect_stdout(s):
            try: c = B.main(list(a))
            except SystemExit as e: c = str(e)
        return c, s.getvalue()
    def copies(): return sorted(os.listdir(T + "/st"))
    avant = etat(); c, s = go("--simuler"); ok(c == 0 and "système de la box : r10" in s and s.count("nouveau") == 8 and etat() == avant and not copies(), "simulation : %s %s" % (c, s))
    S.compte = 0; ok(go("--simuler")[0] == 1, "liste vide signalée"); S.compte = 5
    ok(go("--verifier")[0] == 1, "vérifier : pas encore posé")
    for k, mauvais, bon, mot in (("joueurs", [{"playerid": 1}], [], "lecture"), ("joueurs", None, [], "lecture"), ("repos", False, True, "repos"), ("profil", "Enfants", "home", "home"), ("os", False, True, "CoreELEC")):
        setattr(S, k, mauvais); ok(mot in str(go("--appliquer")[0]) and etat() == avant, "refus : " + mot); setattr(S, k, bon)
    open(T + "/VERROU", "w").close(); ok("KODI-VERROU" in go("--appliquer")[0] and os.path.exists(T + "/VERROU") and etat() == avant, "verrou respecté"); os.remove(T + "/VERROU")
    for casse in ("dts-x.xsp", "1101submenu"):
        S.casse = casse; c, s = go("--appliquer"); ok(c == 1 and not S.tot and "remise en place" in s and etat() == avant and not os.path.exists(T + "/VERROU"), "coupure sur %s : %s" % (casse, s))
    subprocess.run("rm -r %s/st/*" % T, shell=True); S.recharges = 0
    c, s = go("--appliquer"); ap = etat(); m = json.loads(ap[B.MENU]); ts = copies()[0]
    ok(c == 0 and S.recharges == 1 and not os.path.exists(T + "/VERROU"), "pose : %s %s" % (c, s))
    ok([e["label"] for e in m] == [SOURCE[0]["label"], "Filtres rapides"] + [e["label"] for e in SOURCE[1:]] and m[0]["path"].endswith(B.TOUS) and [e for e in m[2:]] == SOURCE[1:], "menu : %s" % m)
    ok(len([f for f in ap if "/Filtres/" in f]) == 7 and not any("fel" in f or "mel" in f for f in ap) and ap["playlists/video/kit-films-action.xsp"] == b"autre", "7 filtres, sans FEL ni MEL, le reste intact")
    for e in m[:2]: ok(os.path.exists(P + e["path"].replace("special://profile", "")), "l'entrée mène à une liste posée")
    ok(go("--verifier")[0] == 0 and "déjà posé" in go("--appliquer")[1] and S.recharges == 1, "relancer ne refait rien")
    open(gen, "w").write("vieux"); ok(go("--verifier")[0] == 1 and go("--appliquer")[0] == 0 and S.recharges == 2 and len(copies()) == 1, "menu non régénéré : refait, sans réécrire")
    systeme("t5a"); ok(go("--verifier")[0] == 1, "changement de système vu")
    c, s = go("--appliquer"); ok(c == 0 and s.count("modifié ") == 2 and b"truehd_atmos" in etat()["playlists/video/Filtres/dolby-atmos.xsp"], "passage à T5a : deux listes changées : " + s)
    ok(go("--retour", copies()[-1])[0] == 0 and etat() == ap, "retour de la seconde pose"); systeme("r10")
    f = P + "/playlists/video/Filtres/4k.xsp"; open(f, "a").write("x"); e = etat(); ok(go("--appliquer")[0] == 1 and etat() == e, "fichier modifié ailleurs : rien écrit"); open(f, "wb").write(ap["playlists/video/Filtres/4k.xsp"])
    m.append({"label": "Autre outil", "path": "x", "target": "videos", "guid": "guid-x"}); open(P + "/" + B.MENU, "w").write(json.dumps(m, ensure_ascii=False, indent=4))
    S.joueurs = [{}]; e = etat(); ok("lecture" in go("--retour", ts)[0] and etat() == e, "retour refusé pendant une lecture"); S.joueurs = []
    ok(go("--retour", ts)[0] == 0, "retour après un autre outil"); r = etat(); ok(json.loads(r[B.MENU]) == SOURCE + [m[-1]] and {k for k in r} == set(avant), "retour : l'ajout de l'autre outil est gardé")
    open(P + "/" + B.MENU, "wb").write(depart); subprocess.run("rm -r %s/st/*" % T, shell=True)
    c, s = go("--appliquer", "--avec-fel"); ok(c == 0 and len([x for x in etat() if "/Filtres/" in x]) == 9, "avec FEL et MEL")
    ok(go("--retour", copies()[-1])[0] == 0 and etat() == avant and not os.path.exists(P + "/playlists/video/Filtres"), "retour à l'octet près, dossier retiré")
    x = json.loads(depart); x[0]["path"] = "ailleurs"; open(P + "/" + B.MENU, "w").write(json.dumps(x)); e = etat(); ok("inattendu" in str(go("--appliquer")[0]) and etat() == e, "menu inconnu : rien écrit")
    ok("introuvable" in go("--retour", "20000101-000000")[0] and go()[0] == 2 and go("--retour")[0] == 2, "arguments contrôlés")
print("filtres-films : %d contrôles, tout passe" % n)

if len(sys.argv) == 3 and sys.argv[1] == "--base":
    db = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[2], uri=True); col = [c[1] for c in db.execute("PRAGMA table_info(streamdetails)")]
    v = "r10" if "strAudioProfile" in col and db.execute("SELECT 1 FROM streamdetails WHERE strAudioProfile='Dolby Atmos' AND strAudioCodec NOT LIKE '%atmos' LIMIT 1").fetchone() else "t5a"
    print("base %s" % v)
    for f in fichiers(v): print("%5d  %s" % (len(films(db, f, v)), ET.parse(f).getroot().findtext("name")))
