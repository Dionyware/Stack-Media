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


# ------------------------------------------------------------ fabrication d'un faux VobSub (DVD : .idx + .sub)
def rle_dvd_ligne(row):
    nibs = []; x = 0; w = len(row)
    while x < w:
        c = int(row[x]); n = 1
        while x + n < w and row[x + n] == c and n < 255:
            n += 1
        if x + n == w and n > 3:
            v = c; k = 4                                   # longueur 0 : jusqu'au bout de la ligne
        else:
            v = (n << 2) | c; k = 1 if n < 4 else 2 if n < 16 else 3 if n < 64 else 4
        nibs += [(v >> (4 * (k - 1 - j))) & 15 for j in range(k)]
        x += n
    if len(nibs) % 2:
        nibs.append(0)
    return bytes((nibs[k] << 4) | nibs[k + 1] for k in range(0, len(nibs), 2))


def spu(ind, x, y, duree):
    h, w = ind.shape
    haut = b"".join(rle_dvd_ligne(ind[k]) for k in range(0, h, 2)); bas = b"".join(rle_dvd_ligne(ind[k]) for k in range(1, h, 2))
    o_haut = 4; o_bas = 4 + len(haut); ctl = o_bas + len(bas)
    x2, y2 = x + w - 1, y + h - 1
    c1 = struct.pack(">HH", 0, 0) + bytes([0x03, 0x32, 0x10, 0x04, 0xFF, 0xF0, 0x05,
         x >> 4, ((x & 15) << 4) | (x2 >> 8), x2 & 0xFF, y >> 4, ((y & 15) << 4) | (y2 >> 8), y2 & 0xFF, 0x06]) + struct.pack(">HH", o_haut, o_bas) + bytes([0x01, 0xFF])
    o2 = ctl + len(c1)
    c1 = c1[:2] + struct.pack(">H", o2) + c1[4:]
    c2 = struct.pack(">HH", int(duree * 90000 / 1024), o2) + bytes([0x02, 0xFF])
    corps = haut + bas + c1 + c2
    return struct.pack(">HH", 4 + len(corps), ctl) + corps


def pes(payload, pts):
    out = bytearray(); premier = True
    while payload or premier:
        part = payload[:2000]; payload = payload[2000:]
        if premier:
            p = int(pts * 90000); ts = bytes([0x21 | ((p >> 29) & 0x0E), (p >> 22) & 0xFF, 0x01 | ((p >> 14) & 0xFE), (p >> 7) & 0xFF, 0x01 | ((p << 1) & 0xFE)])
            ent = bytes([0x81, 0x80, 5]) + ts
        else:
            ent = bytes([0x81, 0x00, 0])
        corps = ent + b"\x20" + part
        out += b"\x00\x00\x01\xba\x44\x00\x04\x00\x04\x01\x01\x89\xc3\xf8" + b"\x00\x00\x01\xbd" + struct.pack(">H", len(corps)) + corps
        premier = False
    return bytes(out)


def ecrire_vobsub(base, repliques):
    sub = bytearray(); ts = []
    for debut, fin, lignes, ital in repliques:
        ind = image_texte(lignes, ital)[:, :]
        # DVD : 720 x 576, lettres deux fois plus petites que le PGS d'essai
        im = Image.fromarray(ind * 80).resize((ind.shape[1] // 2, ind.shape[0] // 2), Image.NEAREST)
        ind = (np.array(im) // 80).astype(np.uint8)
        ts.append((debut, len(sub))); sub += pes(spu(ind, 40, 400, fin - debut), debut)
    hms = lambda t: "%02d:%02d:%02d:%03d" % (int(t) // 3600, int(t) // 60 % 60, int(t) % 60, round(t * 1000) % 1000)
    pal = ["000000", "f0f0f0", "202020"] + ["808080"] * 13
    idx = "# VobSub index file, v7\nsize: 720x576\norg: 0, 0\nscale: 100%, 100%\nalpha: 100%\nsmooth: OFF\nfadein/out: 0, 0\n" \
          "align: OFF at LEFT TOP\ntime offset: 0\nforced subs: OFF\npalette: " + ", ".join(pal) + "\ncustom colors: OFF, tridx: 0000, colors: 000000, 000000, 000000, 000000\n" \
          "langidx: 0\n\nid: fr, index: 0\n" + "".join("timestamp: %s, filepos: %09x\n" % (hms(t), p) for t, p in ts)
    open(base + ".idx", "w").write(idx); open(base + ".sub", "wb").write(bytes(sub))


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
# sous-titres « HDR » (remux 2160p, blanc à ~150) : lignes, italiques et points vus quand même (chaîne 1.3)
sombres = [dict(i, palette={k: (tuple(int(c * 0.6) for c in rgb), a_) for k, (rgb, a_) in i["palette"].items()}) for i in imgs]
an_s = [M.analyser(i)[1] for i in sombres]
verif("HDR sombre : mêmes lignes, italiques et points que le blanc", [[(l["italique"], l["points"]) for l in a_] for a_ in an_s]
      == [[(l["italique"], l["points"]) for l in a_] for a_ in an], an_s)
d3 = dict(imgs[0], objets=[(0, 0, 37, 10, bytes(np.pad(np.kron(np.array([[1, 0, 1, 0, 1]]), np.ones((6, 6), dtype=np.uint8)), ((2, 2), (2, 5)))
          .astype(np.uint8).tobytes()))])
verif("« ... » seuls reconnus (images sans lettres des sous-titres pour sourds)", M.analyser(d3)[1][0].get("points_seuls") == 3, M.analyser(d3)[1])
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
q_ = M.qualite([{"debut": 1, "fin": 2, "texte": "*-Vous avez deux messages."}], 1, 0)
verif("« * » en tête (convention des sous-titres pour sourds) : pas suspect", q_["suspects"] == 0, q_)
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
p, r = M.choisir_piste([piste(2, "VobSub")]); verif("VobSub reconnu comme image et pris en charge", p and M.type_image(p) == "vobsub" and "vobsub" in M.TRAITES, r)
p, r = M.choisir_piste([piste(2, "VobSub", n=0), piste(3, "HDMV PGS", n=0)]); verif("PGS et VobSub : les deux lisibles, le plus fourni (égalité : premier)", p is not None, r)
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

print("6. VobSub (DVD .idx/.sub, ocr-vobsub-20261228)")
VS = T + "/vs"; os.makedirs(VS)
ecrire_vobsub(VS + "/essai", REPLIQUES)
taille, pal, temps = M.lire_idx(VS + "/essai.idx")
verif(".idx : taille, palette, 6 horodatages", taille == (720, 576) and pal[1] == (240, 240, 240) and len(temps) == 6 and temps[0] == (1.0, 0), (taille, pal[:3], temps[:2]))
vs_sets, vs_err = M.lire_vobsub(VS + "/essai.idx", VS + "/essai.sub")
vs_imgs, _f = M.images_sup(vs_sets)
verif("VobSub : 6 images, aucun paquet illisible, horodatages (à 1/88 s près)", vs_err == 0 and len(vs_imgs) == 6
      and all(abs(i["debut"] - r[0]) < 0.02 and abs(i["fin"] - r[1]) < 0.02 for i, r in zip(vs_imgs, REPLIQUES)),
      [(i["debut"], i["fin"]) for i in vs_imgs])
ind = (np.arange(37 * 9) % 3).reshape(9, 37).astype(np.uint8); ind[4, :] = 0; ind[5, 30:] = 2
s1 = M.decoder_spu(spu(ind, 10, 20, 2.0))
verif("RLE DVD relu à l'identique (champs entrelacés, fin de ligne)", s1 and (s1["x"], s1["y"], s1["w"], s1["h"]) == (10, 20, 37, 9) and s1["indices"] == ind.tobytes()
      and abs(s1["fin_s"] - 2.0) < 0.02, s1 and (s1["w"], s1["h"]))
verif("palette et transparence DVD", s1["couleurs"][:3] == (0, 1, 2) and s1["alphas"] == (0, 15, 15, 15), (s1["couleurs"], s1["alphas"]))
verif("paquet tronqué : compté illisible, sans planter", (lambda d: M.lire_vobsub(VS + "/essai.idx", VS + "/tronque.sub")[1])(
      open(VS + "/tronque.sub", "wb").write(open(VS + "/essai.sub", "rb").read()[:300])) >= 5)
verif("VobSub agrandi x 2 pour Tesseract (PGS inchangé)", all(i["echelle"] == 2 for i in vs_imgs) and all(i["echelle"] == 1 for i in imgs))

print("7. post-traitement 1.0 (notes, typographie, I/l/|, répliques vides)")
POSTCAS = {
    "# Monts et merveilles #": "♪ Monts et merveilles ♪",
    "♫ Histoire éternelle ♬": "♪ Histoire éternelle ♪",
    "* Il suffit d'y croire *": "♪ Il suffit d’y croire ♪",
    "# Il suffit d'y croire": "♪ Il suffit d’y croire",
    "|] suffit de croire à l'amour": "Il suffit de croire à l’amour",
    "lci, Lumière.": "Ici, Lumière.",
    "Pouf! Pouf!": "Pouf\u00a0! Pouf\u00a0!",
    "Attention: elle arrive": "Attention\u00a0: elle arrive",
    "Rendez-vous à 12:30 ici": "Rendez-vous à 12:30 ici",
    "Quoi?!": "Quoi\u00a0?!",
    "C'est l' heure, qu' il vienne": "C’est l’heure, qu’il vienne",
    "<<Bonjour>>": "«\u00a0Bonjour\u00a0»",
    "Bonjour , Belle": "Bonjour, Belle",
    "# #": "",
    "- *": "",
    "J'arrive !": "J’arrive\u00a0!",
    "*-Vous-avez-deux-messages.": "*-Vous-avez-deux-messages.",
    "Nous voyez \\": "Nous voyez\u00a0!",
    "- Ketebece \\": "- Ketebece\u00a0!",
    "3x4=9.": "3 x 4 = 9.",
    "Je gobais quatre douzaines d'œufs": "Je gobais quatre douzaines d’œufs",
    "Laissez-le sortir ! I! est blessé.": "Laissez-le sortir\u00a0! Il est blessé.",
    "Papa!": "Papa\u00a0!",
    "* Histoire éternelle": "* Histoire éternelle",
    "3 x 4 = 12": "3 x 4 = 12",
}
for a_, b_ in POSTCAS.items():
    r = M.post_ligne(M.corriger_ligne(a_))
    verif("post %r" % a_, r == b_, repr(r))
for a_, b_ in CAS.items():
    r = M.post_ligne(M.corriger_ligne(a_))
    verif("post garde %r" % a_, r == b_, repr(r))
B = {"version": 1, "chaine": M.CHAINE_OCR, "ensembles": 10, "fusions": 0, "images": [
    {"debut": 1.0, "fin": 2.0, "lignes": [{"italique": False, "points": []}], "brut": "Bonjour.", "encre": 1},
    {"debut": 2.1, "fin": 3.0, "lignes": [{"italique": False, "points": []}], "brut": "Bonjour.", "encre": 1},
    {"debut": 4.0, "fin": 5.0, "lignes": [{"italique": True, "points": []}], "brut": "# #", "encre": 1},
    {"debut": 6.0, "fin": 7.0, "lignes": [{"italique": False, "points": []}], "brut": "", "encre": 1},
    {"debut": 8.0, "fin": 9.0, "lignes": [{"italique": False, "points": []}], "brut": "Au revoir!", "encre": 1},
    {"debut": 9.2, "fin": 10.0, "lignes": [{"italique": False, "points": []}], "brut": "Au revoir!", "encre": 1}]}
reps, q = M.assembler(B)
verif("répliques : identiques rapprochées fusionnées, notes seules retirées", [r["texte"] for r in reps] == ["Bonjour.", "Au revoir\u00a0!"]
      and reps[0]["fin"] == 3.0 and reps[1]["fin"] == 10.0 and q["fusions_identiques"] == 2 and q["images_texte_retire"] == 1, (reps, q))
verif("écart = images à encre que Tesseract n'a pas lues (1 pour 2 répliques)", q["images_perdues"] == 1 and q["ecart_pct"] == 33.33, q)
verif("aucune réplique vide, version du post-traitement notée", q["vides"] == 0 and q["post"] == M.POST, q)

print("8. priorité de la file (séries en cours, films récents, le reste)")
PR = T + "/priorite.json"; BZ = T + "/bazarr-etat.json"
json.dump({"titres": [{"cle": "serie-1429", "titre": "L'Attaque des Titans", "pourquoi_bientot": "série en cours (parent, dernier vu S02E04)"},
                      {"cle": "serie-31910", "titre": "Naruto", "pourquoi_bientot": "dans Ma liste (parent)"},
                      {"cle": "film-57158", "titre": "Le Hobbit", "pourquoi_bientot": "goûts"}]}, open(PR, "w"))
json.dump({"ancres": {"362696": [4, 8, "The Witcher"]}}, open(BZ, "w"))
M.PRIORITE_PAGE = PR; M.ETAT_BAZARR_PRIO = BZ
prio = M.priorites()
verif("priorités lues (page : série en cours + ancre ; bazarr : ancre tvdb ; bientôt : films)", prio["series_tmdb"] == {1429: (2, 4)}
      and prio["series_tvdb"] == {362696: (4, 8)} and 57158 in prio["bientot_tmdb"] and 31910 not in prio["series_tmdb"], prio)
import time as _t
maint = _t.time(); iso = lambda j: _dt.datetime.fromtimestamp(maint - j * 86400, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def E(cle, typ, i, **k):
    d = {"cle": cle, "type": typ, "id": i, "mode": "forcee" if cle.endswith(":forcee") else "complet", "serieId": None, "saison": None, "episode": None}
    d.update(k); return d
F = [("a-faire", E("movie:1", "movie", 1, ajout=iso(1), annee=1990, tmdbId=1)),
     ("a-faire", E("movie:2", "movie", 2, ajout=iso(5), annee=2026, tmdbId=2)),
     ("a-faire", E("movie:3", "movie", 3, ajout=iso(2), annee=2024, tmdbId=3)),
     ("a-faire", E("movie:4", "movie", 4, ajout=iso(20), annee=2013, tmdbId=57158)),
     ("a-faire", E("episode:10", "episode", 10, serieId=23, tmdbId=1429, tvdbId=267440, saison=2, episode=3, ajout=iso(900))),
     ("a-faire", E("episode:11", "episode", 11, serieId=23, tmdbId=1429, tvdbId=267440, saison=2, episode=6, ajout=iso(900))),
     ("a-faire", E("episode:12", "episode", 12, serieId=23, tmdbId=1429, tvdbId=267440, saison=2, episode=5, ajout=iso(900))),
     ("a-faire", E("episode:20", "episode", 20, serieId=40, tmdbId=71912, tvdbId=362696, saison=4, episode=9, ajout=iso(3))),
     ("a-faire", E("episode:30", "episode", 30, serieId=50, tmdbId=31910, tvdbId=1, saison=1, episode=1, ajout=iso(1))),
     ("a-ameliorer", E("episode:13", "episode", 13, serieId=23, tmdbId=1429, tvdbId=267440, saison=2, episode=7, ajout=iso(900))),
     ("a-faire", E("movie:2:forcee", "movie", 2, ajout=iso(5), annee=2026, tmdbId=2)),
     ("a-ameliorer", E("movie:26", "movie", 26, ajout=iso(20), annee=2002, tmdbId=2899, statut_actuel="a-revoir"))]
ordre = [e["cle"] for s_, e in sorted(F, key=lambda se: M.cle_priorite(se[1], se[0], prio, "recent", maint))]
verif("ordre : séries en cours (après le dernier vu d'abord), films récents, le reste (« bientôt », Naruto puis le Hobbit, d'abord), à améliorer en dernier (« a-revoir » d'abord)",
      ordre == ["episode:12", "episode:11", "episode:10", "episode:20", "movie:2", "movie:3", "movie:2:forcee", "episode:30", "movie:4", "movie:1", "movie:26", "episode:13"], ordre)
M.PRIORITE_PAGE = T + "/absent.json"; M.ETAT_BAZARR_PRIO = T + "/absent2.json"
verif("sources de priorité absentes : file quand même (films récents puis le reste)", M.priorites() == {"series_tmdb": {}, "series_tvdb": {}, "bientot_tmdb": {}})

print("9. bout à bout VobSub (film, faux Radarr) et post-traitement refait sans relire la vidéo")
if not (shutil.which("tesseract") and shutil.which("mkvmerge") and shutil.which("mkvextract") and os.path.isfile(modele)):
    verif("outils présents", False, "partie 9 non jouée")
else:
    FB = T + "/bibf/Films/Film Essai (2001)"; os.makedirs(FB)
    MKVF = FB + "/Film Essai (2001).mkv"
    ecrire_vobsub(VS + "/f", REPLIQUES)
    r = subprocess.run(["mkvmerge", "-q", "-o", MKVF, "--language", "0:fre", "--track-name", "0:法文", VS + "/f.idx"], capture_output=True, text=True)
    verif("MKV d'essai VobSub fabriqué", r.returncode == 0 and os.path.exists(MKVF), r.stdout + r.stderr)
    os.chmod(MKVF, 0o444); hf = hashlib.sha256(open(MKVF, "rb").read()).hexdigest(); bibf_av = fichiers(T + "/bibf")

    class Radarr(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.path.startswith("/api/v3/movie"):
                d = [{"id": 91, "title": "Film Essai", "year": 2001, "tmdbId": 4242, "hasFile": True, "added": "2026-12-20T10:00:00Z",
                      "movieFile": {"id": 910, "path": "/movies/Films/Film Essai (2001)/Film Essai (2001).mkv", "dateAdded": "2026-12-20T10:00:00Z"}}]
                b_ = json.dumps(d).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b_)
            else:
                self.send_response(404); self.end_headers()
    srv2 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Radarr); threading.Thread(target=srv2.serve_forever, daemon=True).start()
    DON2 = T + "/donnees2/st-ocr"
    ENV2 = dict(ENV, ST_OCR_DONNEES=DON2, ST_OCR_RADARR_URL="http://127.0.0.1:%d/api/v3" % srv2.server_address[1],
                ST_OCR_CORRESPONDANCES=json.dumps({"/movies": T + "/bibf"}), ST_OCR_PRIORITE=PR, ST_OCR_BAZARR_PRIO=BZ)
    open(KODI_ETAT, "w").write("libre")
    c, o = lancer("--simuler", "--film", "91", env=ENV2)
    verif("--simuler : film VobSub à faire, file affichée (groupe 2 : 2001 n'est pas récent)", c == 0 and "a-faire 1" in o and "g2" in o and not os.path.exists(DON2), o)
    c, o = lancer("--appliquer", "--film", "91", env=ENV2)
    s = open(DON2 + "/films/91.fr.srt", encoding="utf-8").read() if os.path.exists(DON2 + "/films/91.fr.srt") else ""
    blocs = [b_ for b_ in s.strip().split("\n\n") if b_]
    verif("VobSub --appliquer : 6 répliques, italiques, accents", c == 0 and len(blocs) == 6 and "<i>alors...</i>" in s and "château\u00a0?" in s, o + s)
    ix = json.load(open(DON2 + "/index.json", encoding="utf-8")) if os.path.exists(DON2 + "/index.json") else {"entrees": {}}
    e = ix["entrees"].get("movie:91", {})
    verif("index : piste vobsub, S_VOBSUB, post et lecture brute notés", e.get("piste", {}).get("type") == "vobsub" and e["piste"].get("codec") == "S_VOBSUB"
          and e.get("outil", {}).get("post") == M.POST and os.path.exists(DON2 + "/" + e["outil"].get("brut", "-")), e)
    verif("VobSub : RIEN dans la bibliothèque, vidéo intacte", fichiers(T + "/bibf") == bibf_av and hashlib.sha256(open(MKVF, "rb").read()).hexdigest() == hf)
    # post-traitement plus récent : refait depuis la lecture brute, sans mkvextract (vidéo rendue illisible pour le prouver)
    e["outil"]["post"] = "0.9 (ancien)"; ix["entrees"]["movie:91"] = e
    json.dump(ix, open(DON2 + "/index.json", "w", encoding="utf-8"), ensure_ascii=False)
    c, o = lancer("--simuler", "--film", "91", env=ENV2)
    verif("post-traitement ancien + lecture brute : « a-repasser »", "a-repasser 1" in o, o)
    os.makedirs(T + "/sans-mkvextract", exist_ok=True); TEMOIN = T + "/mkvextract-appele"
    open(T + "/sans-mkvextract/mkvextract", "w").write("#!/bin/sh\ntouch %s\nexit 99\n" % TEMOIN); os.chmod(T + "/sans-mkvextract/mkvextract", 0o755)
    c, o = lancer("--appliquer", "--film", "91", env=dict(ENV2, PATH=T + "/sans-mkvextract:" + os.environ.get("PATH", "")))
    ix = json.load(open(DON2 + "/index.json", encoding="utf-8"))
    verif("repassé sans relire la vidéo (mkvextract jamais appelé) : post à jour", c == 0 and "repassé" in o and not os.path.exists(TEMOIN)
          and ix["entrees"]["movie:91"]["outil"]["post"] == M.POST, o)
    # SRT d'avant (sans lecture brute) : « a-ameliorer », en fin de file
    x = ix["entrees"]["movie:91"]; x["outil"]["post"] = "0.9"; x["outil"].pop("brut")
    json.dump(ix, open(DON2 + "/index.json", "w", encoding="utf-8"), ensure_ascii=False)
    c, o = lancer("--simuler", "--film", "91", env=ENV2)
    verif("SRT d'avant sans lecture brute : « a-ameliorer », groupe 3", "a-ameliorer 1" in o and "g3" in o, o)
    # st-ocr-mkv-abime-20270101 : mkvextract refuse la vidéo (MKV abîmé, code 2) -> piste relue par mkvmerge dans le dossier de travail
    os.makedirs(T + "/mkv-abime", exist_ok=True); VRAI = shutil.which("mkvextract")
    open(T + "/mkv-abime/mkvextract", "w").write('#!/bin/sh\ncase "$1" in *.mks) exec %s "$@";; esac\necho "données corrompues" >&2\nexit 2\n' % VRAI)
    os.chmod(T + "/mkv-abime/mkvextract", 0o755)
    DON3 = T + "/donnees3/st-ocr"
    c, o = lancer("--appliquer", "--film", "91", env=dict(ENV2, ST_OCR_DONNEES=DON3, PATH=T + "/mkv-abime:" + os.environ.get("PATH", "")))
    s3 = open(DON3 + "/films/91.fr.srt", encoding="utf-8").read() if os.path.exists(DON3 + "/films/91.fr.srt") else ""
    verif("MKV abîmé : mkvextract refuse la vidéo, piste relue par mkvmerge, 6 répliques, code 0",
          c == 0 and "structure abîmée" in o and len([b_ for b_ in s3.strip().split("\n\n") if b_]) == 6, o + s3)
    verif("MKV abîmé : vidéo intacte, rien dans la bibliothèque", fichiers(T + "/bibf") == bibf_av and hashlib.sha256(open(MKVF, "rb").read()).hexdigest() == hf)
    open(T + "/mkv-abime/mkvextract", "w").write("#!/bin/sh\nexit 2\n")
    DON4 = T + "/donnees4/st-ocr"
    c, o = lancer("--appliquer", "--film", "91", env=dict(ENV2, ST_OCR_DONNEES=DON4, PATH=T + "/mkv-abime:" + os.environ.get("PATH", "")))
    verif("mkvextract en échec même sur la copie : erreur notée comme avant (code 5, « mkvextract : code 2 »)", c == 5 and "mkvextract : code 2" in o, o)
    srv2.shutdown()

shutil.rmtree(T, ignore_errors=True)
print("%d ok, %d échecs" % (OK, KO))
sys.exit(1 if KO else 0)
