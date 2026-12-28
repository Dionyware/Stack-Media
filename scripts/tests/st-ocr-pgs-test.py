#!/usr/bin/env python3
"""Essai HORS LIGNE de scripts/st-ocr-pgs.py (pgs-ocr-20261227).
Jamais la vraie bibliothèque, ni Sonarr, ni la box : faux PGS fabriqué ici (texte rendu avec DejaVu, droit et italique, points de
suspension), MKV d'essai fait par mkvmerge (sous-titres seuls), faux Sonarr HTTP sur la boucle locale, faux kodi-rpc, dossier de données
temporaire. L'OCR utilise le Tesseract du système et le modèle outils/pgs-ocr/tessdata-best (partie sautée, et signalée, s'ils manquent).

1. lecteur PGS : nombre d'images, horodatages, effacements ; encodeur RLE de l'essai relu à l'identique
2. italiques (pente) et points recomptés sur l'image ; corrections françaises (l/I, |, œ, À/É/Ç, ’, « », insécables)
3. contrôle de qualité : réplique vide, caractères suspects, écart répliques/images, mots inconnus
4. bout à bout : --simuler n'écrit rien ; --appliquer écrit SRT + index + rapport SOUS les données, rien à côté de la vidéo, vidéo
   intacte ; 2e passage : rien à refaire ; vidéo modifiée -> refaite ; lecture sur la box -> arrêt code 3 ; box muette -> arrêt sauf
   --box-muette-ok ; données dans la bibliothèque -> refus ; --retour supprime le dossier produit
usage : python3 -I st-ocr-pgs-test.py"""
import hashlib, http.server, importlib.util, json, os, re, shutil, struct, subprocess, sys, tempfile, threading

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.abspath(os.path.join(ICI, "..", "st-ocr-pgs.py"))
OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:600] if detail and not cond else ""), flush=True)


sp = importlib.util.spec_from_file_location("stocr", SCRIPT); M = importlib.util.module_from_spec(sp); sp.loader.exec_module(M)
import numpy as np
from PIL import Image, ImageDraw, ImageFont

T = tempfile.mkdtemp(prefix="st-ocr-essai-")
POLICE = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
POLICE_I = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"


# ------------------------------------------------------------ fabrication d'un faux PGS
def rle(ind):
    out = bytearray()
    for row in ind:
        x = 0; w = len(row)
        while x < w:
            c = int(row[x]); n = 1
            while x + n < w and row[x + n] == c and n < 16383:
                n += 1
            if c == 0:
                out += bytes([0, n]) if n < 64 else bytes([0, 0x40 | (n >> 8), n & 0xFF])
            elif n <= 2:
                out += bytes([c]) * n
            else:
                out += bytes([0, 0x80 | n, c]) if n < 64 else bytes([0, 0xC0 | (n >> 8), n & 0xFF, c])
            x += n
        out += b"\x00\x00"
    return bytes(out)


def seg(pts, typ, data):
    return b"PG" + struct.pack(">II", int(pts * 90000), 0) + bytes([typ]) + struct.pack(">H", len(data)) + data


def image_texte(lignes, italique=False):
    """Indices de palette : 0 transparent, 1 blanc (texte), 2 noir (contour)."""
    f = ImageFont.truetype(POLICE_I if italique else POLICE, 44)
    w = max(int(f.getlength(l)) for l in lignes) + 30; h = 58 * len(lignes) + 16
    im = Image.new("L", (w, h), 0); d = ImageDraw.Draw(im)
    for k, l in enumerate(lignes):
        d.text((12, 6 + 58 * k), l, font=f, fill=255, stroke_width=2, stroke_fill=128)
    a = np.array(im)
    return np.where(a > 190, 1, np.where(a > 60, 2, 0)).astype(np.uint8)


def ecrire_sup(chemin, repliques):
    out = bytearray(); n = 0
    pds = bytes([0, 0]) + bytes([1, 235, 128, 128, 255]) + bytes([2, 16, 128, 128, 255])
    for debut, fin, lignes, ital in repliques:
        ind = image_texte(lignes, ital); h, w = ind.shape; data = rle(ind)
        x, y = 100, 900 - h
        pcs = struct.pack(">HHBHBBBB", 1920, 1080, 0x10, n, 0x80, 0, 0, 1) + struct.pack(">HBBHH", 0, 0, 0, x, y)
        wds = bytes([1]) + struct.pack(">BHHHH", 0, x, y, w, h)
        ods = struct.pack(">HBB", 0, 0, 0xC0) + (len(data) + 4).to_bytes(3, "big") + struct.pack(">HH", w, h) + data
        out += seg(debut, 0x16, pcs) + seg(debut, 0x17, wds) + seg(debut, 0x14, pds) + seg(debut, 0x15, ods) + seg(debut, 0x80, b"")
        n += 1
        pcs0 = struct.pack(">HHBHBBBB", 1920, 1080, 0x10, n, 0x00, 0, 0, 0)
        out += seg(fin, 0x16, pcs0) + seg(fin, 0x17, wds) + seg(fin, 0x80, b"")
        n += 1
    open(chemin, "wb").write(bytes(out))


REPLIQUES = [
    (1.0, 3.5, ["Tout le monde dit que tout a changé."], True),
    (4.0, 6.0, ["Je le croyais, moi aussi..."], False),
    (6.5, 9.0, ["Mais il est vraiment", "ce qu'il montre aujourd'hui."], False),
    (9.5, 11.0, ["alors..."], True),
    (12.0, 14.0, ["- Là-bas, c'est...", "- Oui."], False),
    (15.0, 17.5, ["Où est la porte du château ?"], False),
]
SUP = T + "/essai.sup"
ecrire_sup(SUP, REPLIQUES)

print("1. lecteur PGS")
sets = M.lire_sup(SUP)
imgs, fus = M.images_sup(sets)
verif("12 ensembles, 6 images, 0 fusion", (len(sets), len(imgs), fus) == (12, 6, 0), (len(sets), len(imgs), fus))
verif("horodatages début/fin", [(round(i["debut"], 2), round(i["fin"], 2)) for i in imgs] == [(r[0], r[1]) for r in REPLIQUES],
      [(i["debut"], i["fin"]) for i in imgs])
ind = image_texte(["Essai"]); h, w = ind.shape
verif("RLE relu à l'identique", M.decoder_rle(rle(ind), w, h) == ind.tobytes())
# rafraîchissement identique (même image réaffichée sans effacement) : fusionné
sets2 = [dict(sets[0]), dict(sets[0], debut=sets[1]["debut"]), sets[1]]
sets2[0]["debut"] = 1.0
i2, f2 = M.images_sup([sets2[0], dict(sets2[0], debut=3.5), dict(sets[1], debut=5.0)])
verif("rafraîchissement identique fusionné", len(i2) == 1 and f2 == 1 and abs(i2[0]["fin"] - 5.0) < 1e-6, (len(i2), f2))

print("2. italiques, points, corrections")
an = [M.analyser(i)[1] for i in imgs]
verif("italique détecté (répliques 1 et 4)", [all(l["italique"] for l in a) for a in an] == [True, False, False, True, False, False],
      [[l["pente"] for l in a] for a in an])
verif("points recomptés sur l'image", [[l["points"] for l in a] for a in an] == [[[1]], [[3]], [[], [1]], [[3]], [[3], [1]], [[]]],
      [[l["points"] for l in a] for a in an])
verif("recaler : 'alors.' + image 3 points -> 'alors...'", M.recaler_points("alors.", [3]) == ("alors...", 1))
verif("recaler : 'Bah....' + image 3 points", M.recaler_points("Bah....", [3])[0] == "Bah...")
verif("recaler : point oublié en fin de ligne", M.recaler_points("Tu es", [3]) == ("Tu es...", 1))
verif("recaler : nombre de suites différent -> inchangé", M.recaler_points("a. b. c.", [3]) == ("a. b. c.", 0))
CAS = {
    "Un voleur |": "Un voleur\u00a0!",
    "IIs ne savent pas": "Ils ne savent pas",
    "Ia porte est aIors 0uverte": "la porte est alors ouverte",
    "mon coeur et ma soeur": "mon cœur et ma sœur",
    "A demain. Etat de siège. Ca va ?": "À demain. État de siège. Ça va\u00a0?",
    "de \"l'Association\"": "de «\u00a0l’Association\u00a0»",
    "du peuple d'\"Ymir": "du peuple d’Ymir",
    "Enfin.... C'est fini": "Enfin... C’est fini",
    "— Oui.": "- Oui.",
    "Il a 12:30 de retard": "Il a 12:30 de retard",
    "- || se passe quoi ?": "- Il se passe quoi\u00a0?",
    "Etalors, ily a du monde": "Et alors, il y a du monde",
    "Bande d'enfoirés": "Bande d’enfoirés",
    "[Is se sauvent !": "Ils se sauvent\u00a0!",
    "- [nous faut partir.": "- Il nous faut partir.",
    "| a raison, Mikasa.": "Il a raison, Mikasa.",
    "Läâchez-le !": "Lâchez-le\u00a0!",
}
for a, b in CAS.items():
    r = M.corriger_ligne(a)
    verif("corriger %r" % a, r == b, repr(r))
t, st = M.mettre_en_forme("ligne un\nligne deux", [{"italique": True, "points": []}, {"italique": False, "points": []}])
verif("italique ligne par ligne", t == "<i>ligne un</i>\nligne deux", t)
t, st = M.mettre_en_forme("ligne un\nligne deux", [{"italique": True, "points": []}, {"italique": True, "points": []}])
verif("italique de toute la réplique", t == "<i>ligne un\nligne deux</i>", t)

print("3. contrôle de qualité")
bon = [{"debut": 1, "fin": 2, "texte": "Bonjour, je suis là."}, {"debut": 3, "fin": 4, "texte": "Nous partons demain matin."}]
q = M.qualite(bon, 2, 0)
verif("épisode propre : ok", q["statut"] == "ok" and q["inconnus"] == 0 and q["vides"] == 0, q)
q = M.qualite(bon + [{"debut": 5, "fin": 6, "texte": "<i></i>"}], 3, 0)
verif("réplique vide -> a-revoir", q["statut"] == "a-revoir" and q["vides"] == 1, q)
q = M.qualite([{"debut": 1, "fin": 2, "texte": "Xqzt wrrpl bflk |"}], 1, 0)
verif("charabia et | -> a-revoir", q["statut"] == "a-revoir" and q["inconnus"] == 3 and q["suspects"] == 1, q)
q = M.qualite(bon, 10, 0)
verif("écart répliques/images -> a-revoir", q["statut"] == "a-revoir" and q["ecart_pct"] == 80.0, q)
q = M.qualite([{"debut": 1, "fin": 2, "texte": "Eren arrive jusqu’au mur."}, {"debut": 3, "fin": 4, "texte": "Eren, viens."}], 2, 0)
verif("nom propre récurrent et élision acceptés", q["inconnus"] == 0, q)

print("4. bout à bout (faux Sonarr, fausse box, MKV d'essai)")
modele = os.path.join(M.TESSDATA, "fra.traineddata")
if not (shutil.which("tesseract") and shutil.which("mkvmerge") and shutil.which("mkvextract") and os.path.isfile(modele)):
    verif("outils présents (tesseract, mkvmerge, modèle %s)" % modele, False, "manquants : partie 4 non jouée")
else:
    BIB = T + "/bib/Serie Essai/Season 01"; os.makedirs(BIB)
    MKV = BIB + "/Serie Essai - S01E01.mkv"
    r = subprocess.run(["mkvmerge", "-q", "-o", MKV, "--language", "0:fre", "--track-name", "0:Français", SUP], capture_output=True, text=True)
    MKV2 = BIB + "/Serie Essai - S01E02.mkv"
    open(T + "/v.srt", "w").write("1\n00:00:01,000 --> 00:00:02,000\nDéjà en texte\n")
    subprocess.run(["mkvmerge", "-q", "-o", MKV2, "--language", "0:fre", T + "/v.srt"], capture_output=True)
    os.chmod(MKV, 0o444)
    h_av = hashlib.sha256(open(MKV, "rb").read()).hexdigest()
    verif("MKV d'essai fabriqué", os.path.exists(MKV) and os.path.exists(MKV2), r.stderr)

    class Sonarr(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.headers.get("X-Api-Key") != "cle-factice":
                self.send_response(401); self.end_headers(); return
            p = self.path
            if p.startswith("/api/v3/series/7"):
                d = {"id": 7, "title": "Serie Essai"}
            elif p.startswith("/api/v3/episode?"):
                d = [{"id": 701, "episodeFileId": 71, "hasFile": True, "seasonNumber": 1, "episodeNumber": 1, "title": "Un"},
                     {"id": 702, "episodeFileId": 72, "hasFile": True, "seasonNumber": 1, "episodeNumber": 2, "title": "Deux"}]
            elif p.startswith("/api/v3/episodefile?"):
                d = [{"id": 71, "path": "/tv/Serie Essai/Season 01/Serie Essai - S01E01.mkv"},
                     {"id": 72, "path": "/tv/Serie Essai/Season 01/Serie Essai - S01E02.mkv"}]
            else:
                self.send_response(404); self.end_headers(); return
            b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sonarr); threading.Thread(target=srv.serve_forever, daemon=True).start()
    KODI = T + "/kodi-rpc.py"; KODI_ETAT = T + "/kodi-etat"; KODI_LOG = T + "/kodi.log"
    open(KODI, "w").write("import sys,json\nopen(%r,'a').write(' '.join(sys.argv[1:])+'\\n')\ne=open(%r).read().strip()\n"
                          "if e=='muette': sys.exit(1)\nprint(json.dumps({'id':1,'jsonrpc':'2.0','result':[{'playerid':1,'type':'video'}] if e=='lecture' else []}))\n"
                          % (KODI_LOG, KODI_ETAT))
    DON = T + "/donnees/st-ocr"
    ENV = dict(os.environ, ST_OCR_DONNEES=DON, ST_OCR_SONARR_URL="http://127.0.0.1:%d/api/v3" % srv.server_address[1],
               ST_OCR_SONARR_CLE="cle-factice", ST_OCR_KODI_RPC=KODI, ST_OCR_SANS_UNSHARE="1",
               ST_OCR_CORRESPONDANCES=json.dumps({"/tv": T + "/bib"}))

    def lancer(*a, env=None):
        r = subprocess.run([sys.executable, "-I", SCRIPT] + list(a), capture_output=True, text=True, env=env or ENV, timeout=600)
        return r.returncode, r.stdout + r.stderr

    def fichiers(d):
        return sorted(os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs)

    open(KODI_ETAT, "w").write("libre")
    bib_av = fichiers(T + "/bib")
    c, o = lancer("--simuler", "--serie", "7")
    verif("--simuler : 1 à faire, 1 non concerné (français déjà en texte), rien écrit",
          c == 0 and "a-faire 1" in o and "non-concerne 1" in o and "déjà en texte" in o and not os.path.exists(DON), o)
    open(KODI_ETAT, "w").write("lecture")
    c, o = lancer("--appliquer", "--serie", "7")
    verif("lecture sur la box : arrêt code 3, aucun SRT", c == 3 and not os.path.exists(DON + "/7/701.fr.srt"), o)
    verif("box interrogée par Player.GetActivePlayers seulement", set(open(KODI_LOG).read().split("\n")) <= {"Player.GetActivePlayers", ""})
    open(KODI_ETAT, "w").write("muette")
    c, o = lancer("--appliquer", "--serie", "7")
    verif("box muette : arrêt code 3", c == 3 and "muette" in o, o)
    c, o = lancer("--appliquer", "--serie", "7", "--box-muette-ok")
    verif("box muette + --box-muette-ok : traité", c == 0 and os.path.exists(DON + "/7/701.fr.srt"), o)
    os.remove(DON + "/7/701.fr.srt"); open(KODI_ETAT, "w").write("libre")
    c, o = lancer("--appliquer", "--serie", "7")
    verif("--appliquer : code 0", c == 0, o)
    s = open(DON + "/7/701.fr.srt", encoding="utf-8").read() if os.path.exists(DON + "/7/701.fr.srt") else ""
    blocs = [b for b in s.strip().split("\n\n") if b]
    verif("SRT : 6 répliques, horodatages conservés", len(blocs) == 6 and "00:00:01,000 --> 00:00:03,500" in s and "00:00:15,000 --> 00:00:17,500" in s, s)
    verif("SRT : italiques", "<i>Tout le monde dit que tout a changé.</i>" in s and "<i>alors...</i>" in s, s)
    verif("SRT : points de suspension et accents", "aussi..." in s and "c’est..." in s and "Où est la porte du château\u00a0?" in s, s)
    verif("SRT : UTF-8, LF, pas de BOM", s and "\r" not in s and not s.startswith("\ufeff"))
    ix = json.load(open(DON + "/index.json", encoding="utf-8"))
    e = ix["entrees"].get("episode:701", {})
    verif("index : champs documentés", ix.get("format") and all(k in e for k in ("episodeId", "saison", "episode", "video", "piste", "empreinte", "outil", "qualite", "date", "srt")), e)
    verif("index : piste source, empreinte, chemin relatif", e.get("piste", {}).get("id") == 0 and e.get("empreinte", {}).get("taille") == os.path.getsize(MKV)
          and e.get("srt") == "7/701.fr.srt" and e.get("qualite", {}).get("repliques") == 6, e)
    verif("index : 702 absent (français déjà en texte)", "episode:702" not in ix["entrees"])
    verif("rapport de qualité écrit", os.path.exists(DON + "/rapports/7/701.json"))
    verif("RIEN écrit dans la bibliothèque, vidéo intacte", fichiers(T + "/bib") == bib_av and hashlib.sha256(open(MKV, "rb").read()).hexdigest() == h_av,
          set(fichiers(T + "/bib")) ^ set(bib_av))
    verif("aucun .srt hors des données", not [f for f in fichiers(T) if f.endswith(".srt") and not f.startswith("donnees/") and f != "v.srt"])
    d1 = e.get("date")
    c, o = lancer("--appliquer", "--serie", "7")
    verif("2e passage : à jour, rien refait", c == 0 and "a-jour 1" in o and json.load(open(DON + "/index.json"))["entrees"]["episode:701"]["date"] == d1, o)
    st = os.stat(MKV); os.utime(MKV, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    c, o = lancer("--simuler", "--serie", "7")
    verif("vidéo modifiée : périmé", "perime 1" in o, o)
    c, o = lancer("--appliquer", "--serie", "7")
    ix2 = json.load(open(DON + "/index.json"))
    verif("vidéo modifiée : OCR refait, nouvelle empreinte", c == 0 and ix2["entrees"]["episode:701"]["empreinte"]["mtime_ns"] == os.stat(MKV).st_mtime_ns, o)
    c, o = lancer("--simuler", "--serie", "7", env=dict(ENV, ST_OCR_DONNEES=T + "/bib/st-ocr"))
    verif("données dans la bibliothèque : refus", c != 0 and "REFUS" in o, o)
    c, o = lancer("--appliquer", "--serie", "7", env=dict(ENV, ST_OCR_DONNEES="/srv/media/st-ocr"))
    verif("données sous /srv/media : refus", c != 0 and "REFUS" in o, o)
    c, o = lancer("--retour")
    verif("--retour : dossier produit supprimé, bibliothèque intacte", c == 0 and not os.path.exists(DON) and fichiers(T + "/bib") == bib_av, o)
    srv.shutdown()

print("5. pistes forcées, films, fenêtre de nuit (pgs-ocr-20261227, extension)")
def piste(i, codec, lang="fre", nom="", forcee=False, n=100):
    return {"id": i, "type": "subtitles", "codec": codec, "properties": {"language": lang, "track_name": nom, "forced_track": forcee,
            "codec_id": {"HDMV PGS": "S_HDMV/PGS", "VobSub": "S_VOBSUB", "SubRip/SRT": "S_TEXT/UTF8"}[codec], "num_index_entries": n}}
p, r = M.choisir_piste([piste(2, "HDMV PGS")]); verif("complet : PGS seul retenu", p and p["id"] == 2, r)
p, r = M.choisir_piste([piste(2, "HDMV PGS"), piste(3, "SubRip/SRT")]); verif("complet : texte français présent -> non concerné", p is None, r)
p, r = M.choisir_piste([piste(2, "HDMV PGS"), piste(3, "SubRip/SRT", forcee=True, nom="Forced")]); verif("complet : seule une piste TEXTE forcée n'écarte pas", p and p["id"] == 2, r)
p, r = M.choisir_piste([piste(2, "HDMV PGS", forcee=True)]); verif("complet : seulement forcée -> non concerné", p is None, r)
p, r = M.choisir_piste([piste(2, "HDMV PGS", n=900), piste(3, "HDMV PGS", nom="Forcés", n=40)], "forcee"); verif("forcée : la piste forcée (nom) est choisie", p and p["id"] == 3, r)
p, r = M.choisir_piste([piste(2, "HDMV PGS", forcee=True), piste(3, "SubRip/SRT", forcee=True)], "forcee"); verif("forcée : déjà en texte -> non concerné", p is None, r)
p, r = M.choisir_piste([piste(2, "HDMV PGS", lang="eng", forcee=True)], "forcee"); verif("forcée : langue autre -> non concerné", p is None, r)
p, r = M.choisir_piste([piste(2, "VobSub")]); verif("VobSub reconnu comme image (mais pas encore lu)", p and M.type_image(p) == "vobsub" and "vobsub" not in M.TRAITES, r)
d = tempfile.mkdtemp(prefix="st-ocr-ext-")
for n in ("Film (2020).mkv", "Film (2020).fr.srt", "Autre (2021).mkv", "Autre (2021).en.srt", "Autre (2021).fr.forced.srt"):
    open(os.path.join(d, n), "w").close()
verif("externe : .fr.srt vu", M.externes_fr(d + "/Film (2020).mkv") == (True, False))
verif("externe : .fr.forced.srt vu comme forcé, .en ignoré", M.externes_fr(d + "/Autre (2021).mkv") == (False, True))
shutil.rmtree(d, ignore_errors=True)
import datetime as _dt
verif("fenêtre : 03:00 dedans, 00:59 et 07:00 dehors", M.dans_fenetre(_dt.datetime(2026, 12, 28, 3, 0)) and not M.dans_fenetre(_dt.datetime(2026, 12, 28, 0, 59))
      and not M.dans_fenetre(_dt.datetime(2026, 12, 28, 7, 0)))
ent = {"type": "movie", "id": 5, "serieId": None, "mode": "forcee"}; e2 = dict(ent, type="episode", serieId=9, mode="complet")
verif("rangement : films/ et forcee ; séries inchangées", M.chemins(ent) == ("films/5.fr.forcee.srt", "rapports/films/5.forcee.json") and M.chemins(e2)[0] == "9/5.fr.srt", (M.chemins(ent), M.chemins(e2)))

shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
