#!/usr/bin/env python3
"""Essai HORS LIGNE de la mémoire des échecs de scripts/st-ocr-pgs.py (st-suite-20261228).
Jamais la vraie bibliothèque, ni Sonarr, ni la box : faux PGS (un pavé blanc), MKV d'essai faits par mkvmerge, faux Sonarr HTTP sur la
boucle locale, faux kodi-rpc, faux mkvextract (échoue sur l'épisode 1, passe la main au vrai pour les autres), dossier de données
temporaire, horloge fournie (ST_OCR_MAINTENANT).

1. fonctions : reculs 1, 3, 7 jours puis abandon au 4e échec ; vidéo remplacée ou autre piste -> la mémoire ne vaut plus
2. bout à bout : l'échec n'est PAS repris au passage suivant (mkvextract non rappelé) et ne prend pas la place d'un autre fichier
   (--limite inchangée) ; repris après le recul ; abandon signalé à chaque passage, code 0 ; --simuler n'écrit rien ;
   vidéo modifiée ou --oublier-echecs -> retenté ; réussite -> oublié
3. le rapport de couverture (st-couverture.py) dit « OCR abandonné »
usage : python3 -I st-ocr-echecs-test.py"""
import http.server, importlib.util, json, os, shutil, struct, subprocess, sys, tempfile, threading

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.abspath(os.path.join(ICI, "..", "st-ocr-pgs.py"))
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:900] if detail and not cond else ""), flush=True)


T = tempfile.mkdtemp(prefix="st-ocr-echecs-essai-")
os.environ["ST_OCR_DONNEES"] = T + "/fonctions/st-ocr"
sp = importlib.util.spec_from_file_location("stocr", SCRIPT); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
JOUR = 86400
T0 = 1798450000.0          # 28/12/2026 vers 10 h : l'horloge de l'essai

print("1. fonctions : reculs croissants, abandon, mémoire liée à la vidéo et à la piste")
V = T + "/video.mkv"; open(V, "wb").write(b"x" * 100)
ent = {"cle": "episode:1", "type": "episode", "id": 1, "mode": "complet", "video": V, "piste": {"id": 3}, "serie": "Essai", "saison": 1, "episode": 1,
       "titre": "Un", "serieId": 7}
mem = {}
verif("reculs réglés : 1, 3, 7 jours ; abandon au 4e échec", M.RECULS_ECHEC == (1, 3, 7) and M.ABANDON_ECHECS == 4, (M.RECULS_ECHEC, M.ABANDON_ECHECS))
verif("fichier sans échec : pas retenu", M.retenue(ent, mem, T0) is None)
x = M.noter_echec(ent, mem, "mkvextract : code 2", T0)
verif("1er échec : recul d'un jour", x["echecs"] == 1 and x["recul_jours"] == 1 and x["prochain_s"] == T0 + JOUR and not x["abandonne"], x)
verif("retenu 23 h après, libre 25 h après", M.retenue(ent, mem, T0 + 23 * 3600) == "recul" and M.retenue(ent, mem, T0 + 25 * 3600) is None)
x = M.noter_echec(ent, mem, "mkvextract : code 2", T0 + 25 * 3600)
verif("2e échec : recul de 3 jours", x["echecs"] == 2 and x["recul_jours"] == 3 and M.retenue(ent, mem, T0 + 25 * 3600 + 2.9 * JOUR) == "recul"
      and M.retenue(ent, mem, T0 + 25 * 3600 + 3.1 * JOUR) is None, x)
x = M.noter_echec(ent, mem, "mkvextract : code 2", T0 + 5 * JOUR)
verif("3e échec : recul de 7 jours", x["echecs"] == 3 and x["recul_jours"] == 7 and M.retenue(ent, mem, T0 + 11.9 * JOUR) == "recul", x)
x = M.noter_echec(ent, mem, "mkvextract : code 2", T0 + 13 * JOUR)
verif("4e échec : abandonné, pour de bon", x["echecs"] == 4 and x["abandonne"] and "prochain_s" not in x and M.retenue(ent, mem, T0 + 400 * JOUR) == "abandonne", x)
verif("premier échec gardé, dernier mis à jour", x["premier"] < x["dernier"] and x["premier"].startswith("2026-12-2"), x)
verif("autre piste retenue : la mémoire ne vaut plus", M.retenue(dict(ent, piste={"id": 4}), mem, T0 + 14 * JOUR) is None)
open(V, "wb").write(b"y" * 200)
verif("vidéo remplacée (empreinte) : la mémoire ne vaut plus", M.retenue(ent, mem, T0 + 14 * JOUR) is None)
x = M.noter_echec(ent, mem, "encore", T0 + 14 * JOUR)
verif("vidéo remplacée puis nouvel échec : on repart du 1er", x["echecs"] == 1 and not x["abandonne"], x)
os.remove(V)
x = M.noter_echec(ent, mem, "vidéo disparue", T0 + 16 * JOUR)
verif("vidéo disparue : échec noté sans planter", x["empreinte"] is None and x["echecs"] >= 1, x)
os.makedirs(M.DONNEES, exist_ok=True); M.sauver_echecs(mem)
verif("echecs.json relu à l'identique, format documenté", M.lire_echecs() == json.loads(json.dumps(mem))
      and "abandon" in json.load(open(M.DONNEES + "/echecs.json"))["format"])
open(M.DONNEES + "/echecs.json", "w").write("{pas du json")
verif("echecs.json illisible : mémoire vide, pas de plantage", M.lire_echecs() == {})

print("2. bout à bout (faux Sonarr, fausse box, faux mkvextract)")
modele = os.path.join(M.TESSDATA, "fra.traineddata")
VRAI = shutil.which("mkvextract")
if not (shutil.which("tesseract") and shutil.which("mkvmerge") and VRAI and os.path.isfile(modele)):
    verif("outils présents (tesseract, mkvmerge, mkvextract, modèle %s)" % modele, False, "manquants : partie 2 non jouée")
else:
    def seg(pts, typ, data):
        return b"PG" + struct.pack(">II", int(pts * 90000), 0) + bytes([typ]) + struct.pack(">H", len(data)) + data

    def ecrire_sup(chemin, n=3, w=120, h=40):
        """n images : un pavé blanc (aucun texte : l'essai porte sur la file, pas sur la lecture)."""
        out = bytearray(); data = b"".join(bytes([0, 0x80 | 60, 1]) * (w // 60) + b"\x00\x00" for _ in range(h))
        pds = bytes([0, 0]) + bytes([1, 235, 128, 128, 255])
        for k in range(n):
            debut, fin = 1.0 + 3 * k, 3.0 + 3 * k; x, y = 100, 800
            pcs = struct.pack(">HHBHBBBB", 1920, 1080, 0x10, 2 * k, 0x80, 0, 0, 1) + struct.pack(">HBBHH", 0, 0, 0, x, y)
            wds = bytes([1]) + struct.pack(">BHHHH", 0, x, y, w, h)
            ods = struct.pack(">HBB", 0, 0, 0xC0) + (len(data) + 4).to_bytes(3, "big") + struct.pack(">HH", w, h) + data
            out += seg(debut, 0x16, pcs) + seg(debut, 0x17, wds) + seg(debut, 0x14, pds) + seg(debut, 0x15, ods) + seg(debut, 0x80, b"")
            pcs0 = struct.pack(">HHBHBBBB", 1920, 1080, 0x10, 2 * k + 1, 0, 0, 0, 0)
            out += seg(fin, 0x16, pcs0) + seg(fin, 0x17, wds) + seg(fin, 0x80, b"")
        open(chemin, "wb").write(bytes(out))

    SUP = T + "/essai.sup"; ecrire_sup(SUP)
    BIB = T + "/bib/Serie Essai/Season 01"; os.makedirs(BIB)
    MKV = [BIB + "/Serie Essai - S01E0%d.mkv" % k for k in (1, 2)]
    for m in MKV:
        r = subprocess.run(["mkvmerge", "-q", "-o", m, "--language", "0:fre", "--track-name", "0:Français", SUP], capture_output=True, text=True)
    verif("MKV d'essai fabriqués", all(os.path.exists(m) for m in MKV), r.stdout + r.stderr)

    class Sonarr(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            p = self.path
            if p.startswith("/api/v3/series/7"):
                d = {"id": 7, "title": "Serie Essai"}
            elif p.startswith("/api/v3/episode?"):
                d = [{"id": 700 + k, "episodeFileId": 70 + k, "hasFile": True, "seasonNumber": 1, "episodeNumber": k, "title": "Ép %d" % k} for k in (1, 2)]
            elif p.startswith("/api/v3/episodefile?"):
                d = [{"id": 70 + k, "path": "/tv/Serie Essai/Season 01/Serie Essai - S01E0%d.mkv" % k} for k in (1, 2)]
            else:
                self.send_response(404); self.end_headers(); return
            b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sonarr); threading.Thread(target=srv.serve_forever, daemon=True).start()
    KODI = T + "/kodi-rpc.py"
    open(KODI, "w").write("import json\nprint(json.dumps({'id':1,'jsonrpc':'2.0','result':[]}))\n")
    FAUX = T + "/faux-bin"; os.makedirs(FAUX); APPELS = T + "/mkvextract-appels"; PANNE = T + "/panne"
    open(FAUX + "/mkvextract", "w").write(
        "#!/bin/sh\n# faux mkvextract de l'essai : trace l'appel ; tant que le fichier « panne » existe, l'épisode 1 est illisible\n# (st-ocr-mkv-abime-20270101 : sa copie par mkvmerge aussi)\n"
        "echo \"$1\" >> %s\nif [ -e %s ]; then case \"$1\" in *S01E01*|*/ep701-*/piste.mks) echo 'Error: lecture impossible' >&2; exit 2;; esac; fi\nexec %s \"$@\"\n"
        % (APPELS, PANNE, VRAI))
    os.chmod(FAUX + "/mkvextract", 0o755); open(PANNE, "w").close()
    DON = T + "/donnees/st-ocr"
    ENV = dict(os.environ, ST_OCR_DONNEES=DON, ST_OCR_SONARR_URL="http://127.0.0.1:%d/api/v3" % srv.server_address[1],
               ST_OCR_SONARR_CLE="cle-factice", ST_OCR_KODI_RPC=KODI, ST_OCR_SANS_UNSHARE="1", PATH=FAUX + ":" + os.environ.get("PATH", ""),
               ST_OCR_CORRESPONDANCES=json.dumps({"/tv": T + "/bib"}), ST_OCR_PRIORITE=T + "/absent.json", ST_OCR_BAZARR_PRIO=T + "/absent2.json")

    def lancer(t, *a):
        r = subprocess.run([sys.executable, "-I", SCRIPT] + list(a) + ["--serie", "7"], capture_output=True, text=True,
                           env=dict(ENV, ST_OCR_MAINTENANT=str(T0 + t)), timeout=600)
        return r.returncode, r.stdout + r.stderr

    def appels(ep=1):
        return sum(("S01E0%d" % ep) in l for l in open(APPELS).read().split("\n")) if os.path.exists(APPELS) else 0

    def memoire():
        return (json.load(open(DON + "/echecs.json")).get("entrees") or {}) if os.path.exists(DON + "/echecs.json") else {}

    c, o = lancer(0, "--appliquer", "--limite", "1")
    m = memoire().get("episode:701", {})
    verif("1er passage (--limite 1) : l'épisode 1 échoue, code 5, 1 échec noté, recul d'un jour",
          c == 5 and "ERREUR" in o and "échec n° 1" in o and m.get("echecs") == 1 and m.get("recul_jours") == 1 and appels() == 1, o)
    verif("aucun SRT pour l'épisode en échec", not os.path.exists(DON + "/7/701.fr.srt"))
    c, o = lancer(3600, "--appliquer", "--limite", "1")
    verif("2e passage, une heure après : l'épisode 1 N'EST PAS repris (mkvextract non rappelé), dit « en recul »",
          appels() == 1 and "en recul après échec (1" in o and "episode:701" in o, o)
    verif("2e passage : la place (--limite 1) va à l'épisode 2, code 0", c == 0 and os.path.exists(DON + "/7/702.fr.srt") and appels(2) == 1
          and "1 traités, 0 erreurs ; 1 en recul, 0 abandonné(s)" in o, o)
    for k in range(3):                         # trois passages de jour de plus : toujours rien
        c, o = lancer(2 * 3600 * (k + 1), "--appliquer", "--limite", "10")
    verif("cinq passages le même jour : une seule tentative, code 0", appels() == 1 and c == 0 and memoire()["episode:701"]["echecs"] == 1, o)
    av = os.stat(DON + "/echecs.json").st_mtime_ns
    c, o = lancer(3 * 3600, "--simuler")
    verif("--simuler : dit le recul, hors de la file, n'écrit rien", c == 0 and "en recul après échec" in o and "ordre de la file (0 " in o
          and os.stat(DON + "/echecs.json").st_mtime_ns == av, o)
    c, o = lancer(25 * 3600, "--appliquer")
    verif("25 h après : repris, 2e échec, recul de 3 jours", c == 5 and appels() == 2 and memoire()["episode:701"]["recul_jours"] == 3 and "échec n° 2" in o, o)
    c, o = lancer(25 * 3600 + 2 * JOUR, "--appliquer")
    verif("2 jours après le 2e échec : pas repris", c == 0 and appels() == 2, o)
    c, o = lancer(25 * 3600 + 3.1 * JOUR, "--appliquer")
    verif("3 jours après : repris, 3e échec, recul de 7 jours", c == 5 and appels() == 3 and memoire()["episode:701"]["recul_jours"] == 7, o)
    c, o = lancer(25 * 3600 + 9 * JOUR, "--appliquer")
    verif("6 jours après le 3e échec : pas repris", c == 0 and appels() == 3, o)
    c, o = lancer(25 * 3600 + 10.2 * JOUR, "--appliquer")
    m = memoire()["episode:701"]
    verif("7 jours après : 4e échec -> ABANDONNÉ, dit au journal", c == 5 and appels() == 4 and m["abandonne"] and m["echecs"] == 4 and "ABANDONNÉ" in o, o)
    c, o = lancer(200 * JOUR, "--appliquer")
    verif("200 jours après : jamais repris, abandon RAPPELÉ au passage, code 0", c == 0 and appels() == 4 and "ABANDONNÉS après 4 échecs (1" in o
          and "episode:701" in o and "lecture impossible" not in o and "mkvextract : code 2" in o, o)
    c, o = lancer(200 * JOUR, "--simuler")
    verif("--simuler : abandon rappelé aussi", c == 0 and "ABANDONNÉS après 4 échecs (1" in o, o)
    st = os.stat(MKV[0]); os.utime(MKV[0], ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    c, o = lancer(201 * JOUR, "--appliquer")
    verif("vidéo remplacée : retentée, on repart du 1er échec", c == 5 and appels() == 5 and memoire()["episode:701"]["echecs"] == 1, o)
    c, o = lancer(201 * JOUR + 60, "--appliquer", "--oublier-echecs")
    verif("--oublier-echecs : retenté tout de suite", c == 5 and appels() == 6 and "1 entrée(s) oubliée(s)" in o and memoire()["episode:701"]["echecs"] == 1, o)
    os.remove(PANNE)
    c, o = lancer(203 * JOUR, "--appliquer")
    verif("panne levée, recul écoulé : réussi, la mémoire oublie le fichier", c == 0 and os.path.exists(DON + "/7/701.fr.srt") and "episode:701" not in memoire(), o)
    verif("rien écrit dans la bibliothèque", sorted(os.listdir(BIB)) == sorted(os.path.basename(m_) for m_ in MKV), os.listdir(BIB))
    srv.shutdown()

print("3. rapport de couverture et unités")
src = open(os.path.join(ICI, "..", "st-couverture.py"), encoding="utf-8").read()
verif("st-couverture.py lit echecs.json et dit « OCR abandonné »", "/echecs.json" in src and "OCR abandonné après %s échecs" in src)
for u, attendu in (("media-st-ocr-jour.service", "--limite 10"), ("media-st-ocr.service", "--plafond-nuit 4")):
    verif("%s : plafond par passage inchangé (%s)" % (u, attendu), attendu in open(os.path.join(ICI, "..", u), encoding="utf-8").read())

shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
