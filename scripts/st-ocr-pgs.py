#!/usr/bin/env python3
"""Sous-titres français TEXTE (SRT, UTF-8) tirés par OCR LOCAL des pistes PGS (image) des épisodes, pour le TÉLÉPHONE seulement
(pgs-ocr-20261227, demande de jmorin).

Pourquoi : certains épisodes (L'Attaque des Titans : 62 sur 89) n'ont leurs sous-titres français qu'en image (PGS, intégrés au MKV).
La box Kodi les affiche ; la page web du téléphone ne sait pas. Ce script en tire un .srt texte, RANGÉ HORS de la bibliothèque.

Chaîne, 100 % locale (rien n'est envoyé dehors ; l'OCR tourne dans un espace réseau vide, « unshare -n ») :
  1. Sonarr (lecture : /series, /episode, /episodefile) -> fichiers vidéo ; mkvmerge -J (en-têtes seulement) -> pistes ;
     épisode concerné = piste française en PGS et AUCUNE piste française texte ; on prend la piste française COMPLÈTE (non forcée,
     nom sans « forced/forcés »), la plus fournie s'il y en a plusieurs ;
  2. mkvextract de CETTE piste seulement (vidéo ouverte en lecture, rien n'est copié de l'image) vers un dossier de travail des données ;
  3. lecture du .sup (lecteur PGS de ce script), fusion des rafraîchissements identiques, rendu en gris, pente du texte mesurée ligne
     par ligne (italique si cisaillement >= 0,15) ; les lignes en italique sont REDRESSÉES avant l'OCR (Tesseract lit mieux le droit) ;
  4. Tesseract 5 (paquet système) avec le modèle « tessdata_best » fra (outils/pgs-ocr/tessdata-best, empreinte vérifiée), un seul
     processus, un seul fil (OMP_THREAD_LIMIT=1), nice 19 / ionice idle ;
  5. corrections françaises : points de suspension RECOMPTÉS sur l'image, « | » -> « ! », l/I, 0/O, majuscules accentuées (À, É, Ç…),
     œ, apostrophes ’, guillemets « », espaces insécables avant ? ! : ; ; italiques remis en <i>…</i> ; horodatages du PGS conservés ;
  6. contrôle de qualité (répliques/images, répliques vides, mots inconnus du dictionnaire français /usr/share/dict/french, caractères
     suspects) -> score et statut « ok » ou « a-revoir » ; rapport par épisode.

RANGEMENT (règle absolue) : JAMAIS de .srt dans la bibliothèque ni à côté d'une vidéo (Kodi prendrait un .srt de même nom, et la box
changerait de choix). Tout va sous DONNEES (défaut /srv/media-stack/donnees/st-ocr) :
  <serieId>/<episodeId>.fr.srt          sous-titre texte (UTF-8, fins de ligne LF)
  rapports/<serieId>/<episodeId>.json   contrôle de qualité détaillé
  index.json                            index documenté (champ « format »)
  cache-pistes.json                     pistes lues par mkvmerge -J, par empreinte (évite de relire les en-têtes)
Le script REFUSE d'écrire si DONNEES est sous /srv/media, /mnt, /data ou sous un dossier monté dans Sonarr.

usage : st-ocr-pgs.py --simuler  [--serie ID ...] [--episode ID ...]   liste (à faire / à jour / périmé / orphelin), n'écrit rien
        st-ocr-pgs.py --appliquer [--serie ID ...] [--episode ID ...] [--limite N] [--charge-max X] [--box-muette-ok] [--debrid]
                         traite, UN épisode à la fois, ceux qui manquent, dont la vidéo a changé (empreinte taille + date)
                         ou faits par une version antérieure de la chaîne (VERSION)
        st-ocr-pgs.py --retour       supprime DONNEES (le dossier produit) ; rien d'autre n'a été écrit ailleurs
Garde-fous de --appliquer : avant CHAQUE épisode, la box est interrogée en LECTURE (JSON-RPC Player.GetActivePlayers par
outils/box/kodi-rpc.py) : lecture en cours -> arrêt (code 3) ; box muette -> arrêt aussi, sauf --box-muette-ok (pause d'absence
BOX-ABSENTE = personne ne regarde -> on continue). Charge de la station (moyenne 1 min) au-dessus de --charge-max (défaut 16) -> attente
jusqu'à 15 min, puis arrêt (code 4). Fichiers sur AllDebrid (/srv/media/debrid) sautés sauf --debrid (lecture réseau entière).
Verrou : DONNEES/.verrou (un seul passage à la fois). Codes : 0 fini, 2 usage ou passage en cours, 3 box, 4 station chargée, 5 erreurs.
Variables d'essai : ST_OCR_DONNEES, ST_OCR_SONARR_URL, ST_OCR_SONARR_CLE, ST_OCR_KODI_RPC, ST_OCR_TESSDATA, ST_OCR_SANS_UNSHARE=1,
ST_OCR_CORRESPONDANCES (JSON {chemin Sonarr: chemin hôte}), ST_OCR_DICO.
Retour arrière : st-ocr-pgs.py --retour (ou rm -r /srv/media-stack/donnees/st-ocr) ; la bibliothèque, la box et Sonarr ne sont pas touchés.
"""
import datetime, fcntl, hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, time, urllib.request

VERSION = "1.3 (pgs-ocr-20261227)"
CHAINE_OCR = "1.2 (pgs-ocr-20261227)"      # version de la chaîne d'OCR : si elle change, les SRT déjà produits sont refaits
PILE = "/srv/media-stack"
DONNEES = os.environ.get("ST_OCR_DONNEES", PILE + "/donnees/st-ocr")
TESSDATA = os.environ.get("ST_OCR_TESSDATA", PILE + "/outils/pgs-ocr/tessdata-best")
TESSDATA_SHA256 = "907743d98915c91a3906dfbf6e48b97598346698fe53aaa797e1a064ffcac913"   # tessdata_best/fra.traineddata (27/12/2026)
KODI_RPC = os.environ.get("ST_OCR_KODI_RPC", PILE + "/outils/box/kodi-rpc.py")
SONARR_URL = os.environ.get("ST_OCR_SONARR_URL", "http://127.0.0.1:8989/api/v3")
RADARR_URL = os.environ.get("ST_OCR_RADARR_URL", "http://127.0.0.1:7878/api/v3")
FENETRE_NUIT = ((1, 0), (7, 0))           # 01:00-07:00 : le traitement de nuit ne démarre pas un fichier en dehors
PLAFOND_NUIT = 10                         # fichiers au plus par nuit (--nuit)
TRAITES = ("pgs",)                        # types d'image que la chaîne sait lire (le reste est compté à l'inventaire)
DELAI_MKVMERGE = 30                       # s : un en-tête MKV qui prend plus de temps est noté « illisible » (fichier à index absent)
DICO = os.environ.get("ST_OCR_DICO", "/usr/share/dict/french")
SERIES_DEFAUT = [23]                     # L'Attaque des Titans
INTERDITS = ("/srv/media", "/mnt", "/data")
SEUIL_ITALIQUE = 0.15
SEUILS = {"ecart_pct": 3.0, "inconnus_pct": 4.0, "suspects": 3, "vides": 0}
FORMAT_INDEX = (
    "Index des sous-titres OCR (st-ocr-pgs.py, version 2). entrees : clé = « episode:<episodeId Sonarr> » ou « movie:<movieId Radarr> », suivie de « :forcee » pour la piste FORCÉE (pancartes, dialogues étrangers) ; une même vidéo peut avoir une entrée complète et une forcée. Pour une entrée : forcee = vrai si SRT forcé ; srt = chemin RELATIF à ce "
    "dossier ; video = fichier hôte ; video_sonarr = chemin vu par Sonarr ; empreinte = taille (octets) + mtime_ns de la vidéo au moment "
    "de l'OCR : si la vidéo actuelle ne correspond plus, le SRT est PÉRIMÉ (ne pas le servir) ; piste = piste PGS source (id mkvmerge, "
    "nom, forcée, type pgs/vobsub) ; qualite.statut = ok | a-revoir ; outil = moteur et modèle. Ne jamais copier ces .srt à côté d'une vidéo.")


def journal(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ lecteur PGS (.sup)
def _ycbcr(y, cr, cb):
    c = lambda v: max(0, min(255, int(round(v))))
    return (c(y + 1.402 * (cr - 128)), c(y - 0.344136 * (cb - 128) - 0.714136 * (cr - 128)), c(y + 1.772 * (cb - 128)))


def decoder_rle(data, w, h):
    out = bytearray(w * h); i = x = y = 0; n = len(data)
    while i < n and y < h:
        b = data[i]; i += 1
        if b:
            if x < w:
                out[y * w + x] = b
            x += 1; continue
        if i >= n:
            break
        b2 = data[i]; i += 1
        if b2 == 0:
            x = 0; y += 1; continue
        L = b2 & 0x3F
        if b2 & 0x40:
            L = (L << 8) | data[i]; i += 1
        c = 0
        if b2 & 0x80:
            c = data[i]; i += 1
        if c and x < w:
            e = min(x + L, w); out[y * w + x:y * w + e] = bytes([c]) * (e - x)
        x += L
    return bytes(out)


def lire_sup(chemin):
    """Ensembles d'affichage : [{'debut': s, 'objets': [(x, y, w, h, indices)], 'palette': {i: ((r,g,b), a)}}] ; objets vide = effacement."""
    d = open(chemin, "rb").read(); p = 0; sets = []; cur = None; pal = {}; objs = {}
    while p + 13 <= len(d):
        if d[p:p + 2] != b"PG":
            raise ValueError("PGS invalide à l'octet %d" % p)
        pts = struct.unpack(">I", d[p + 2:p + 6])[0]; t = d[p + 10]; sz = struct.unpack(">H", d[p + 11:p + 13])[0]
        s = d[p + 13:p + 13 + sz]; p += 13 + sz
        if t == 0x16:                                  # PCS
            state, pid, no = s[7], s[9], s[10]; comp = []; q = 11
            for _ in range(no):
                oid, _wid, fl, x, y = struct.unpack(">HBBHH", s[q:q + 8]); q += 8
                if fl & 0x40:
                    q += 8
                comp.append((oid, x, y))
            if state & 0xC0:
                objs = {}
            cur = {"debut": pts / 90000.0, "comp": comp, "pid": pid}
        elif t == 0x14:                                # PDS
            tab = pal.setdefault(s[0], {})
            for q in range(2, len(s) - 4, 5):
                i, Y, Cr, Cb, A = s[q:q + 5]; tab[i] = (_ycbcr(Y, Cr, Cb), A)
        elif t == 0x15:                                # ODS
            oid = struct.unpack(">H", s[0:2])[0]; fl = s[3]
            if fl & 0x80:
                w, h = struct.unpack(">HH", s[7:11]); objs[oid] = {"w": w, "h": h, "data": bytearray(s[11:])}
            elif oid in objs:
                objs[oid]["data"] += s[4:]
        elif t == 0x80 and cur is not None:            # END
            cur["objets"] = [(x, y, objs[o]["w"], objs[o]["h"], decoder_rle(bytes(objs[o]["data"]), objs[o]["w"], objs[o]["h"]))
                             for o, x, y in cur["comp"] if o in objs]
            cur["palette"] = dict(pal.get(cur["pid"], {}))
            del cur["comp"], cur["pid"]
            sets.append(cur); cur = None
    return sets


def images_sup(sets, fin_defaut=3.0):
    """Images à lire (une par affichage non vide), fin = affichage suivant ; rafraîchissements identiques fusionnés."""
    imgs = []; fusions = 0
    for k, s in enumerate(sets):
        if not s["objets"]:
            continue
        fin = sets[k + 1]["debut"] if k + 1 < len(sets) else s["debut"] + fin_defaut
        cle = hashlib.sha1(repr(s["objets"]).encode() + repr(sorted(s["palette"].items())).encode()).hexdigest()
        if imgs and imgs[-1]["cle"] == cle and abs(imgs[-1]["fin"] - s["debut"]) < 0.05:
            imgs[-1]["fin"] = fin; fusions += 1; continue
        imgs.append({"debut": s["debut"], "fin": fin, "objets": s["objets"], "palette": s["palette"], "cle": cle})
    return imgs, fusions


# ------------------------------------------------------------------ rendu, lignes, italiques, points
def rendu(img):
    """(gris, alpha) de l'image composée, recadrée sur les objets."""
    import numpy as np
    lum = np.zeros(256); alp = np.zeros(256)
    for i, ((r, g, b), a) in img["palette"].items():
        lum[i] = 0.299 * r + 0.587 * g + 0.114 * b; alp[i] = a
    o = img["objets"]
    X0 = min(t[0] for t in o); Y0 = min(t[1] for t in o)
    X1 = max(t[0] + t[2] for t in o); Y1 = max(t[1] + t[3] for t in o)
    L = np.zeros((Y1 - Y0, X1 - X0)); A = np.zeros_like(L)
    for x, y, w, h, px in o:
        a = np.frombuffer(px, dtype=np.uint8).reshape(h, w)
        L[y - Y0:y - Y0 + h, x - X0:x - X0 + w] = lum[a]; A[y - Y0:y - Y0 + h, x - X0:x - X0 + w] = alp[a]
    return L, A


def bandes(m):
    """Lignes de texte : bandes de rangées non vides ; les bandes fines (accents, points isolés) rejoignent leur voisine."""
    r = m.sum(1) > 0; out = []; y = 0; h = len(r)
    while y < h:
        if r[y]:
            y0 = y
            while y < h and r[y]:
                y += 1
            out.append((y0, y))
        else:
            y += 1
    if not out:
        return []
    haut = max(b - a for a, b in out)
    grosses = [list(b) for b in out if b[1] - b[0] >= 0.4 * haut]
    for b in out:
        if b[1] - b[0] >= 0.4 * haut:
            continue
        c = min(grosses, key=lambda g: min(abs(b[0] - g[1]), abs(g[0] - b[1])))
        c[0] = min(c[0], b[0]); c[1] = max(c[1], b[1])
    return [tuple(g) for g in sorted(grosses)]


def pente(m):
    """Cisaillement qui aligne le mieux les traits verticaux : ~0 droit, ~0,2 italique."""
    import numpy as np
    ys, xs = np.nonzero(m)
    if len(xs) < 30:
        return 0.0
    h = m.shape[0]; best = (0.0, -1)
    for s in np.arange(-0.1, 0.41, 0.025):
        xx = np.round(xs + (ys - h / 2) * s).astype(int); xx -= xx.min()
        sc = float((np.bincount(xx).astype(float) ** 2).sum())
        if sc > best[1]:
            best = (float(s), sc)
    return round(best[0], 3)


def redresser(a, s):
    """Annule le cisaillement s (italique) : la rangée y glisse de (y * s) vers la droite, le bas reste en place."""
    import numpy as np
    h, w = a.shape; ext = int(np.ceil(h * s)) + 2; out = np.zeros((h, w + ext), a.dtype)
    for y in range(h):
        d = int(round(y * s)); out[y, d:d + w] = a[y]
    return out


def runs_points(m):
    """Suites de POINTS sur la ligne (masque redressé) : [n, ...] de gauche à droite (1 = point final, 3 = points de suspension).
    Un point = colonne(s) isolée(s), petite, posée sur la ligne de base, sans rien au-dessus (ce n'est ni « ! », ni « ? », ni « : »)."""
    import numpy as np
    cols = m.sum(0) > 0; segs = []; x = 0; w = len(cols)
    while x < w:
        if cols[x]:
            x0 = x
            while x < w and cols[x]:
                x += 1
            rows = np.nonzero(m[:, x0:x].sum(1))[0]
            segs.append((x0, x, int(rows.min()), int(rows.max())))
        else:
            x += 1
    if not segs:
        return []
    H = max(s[3] - s[2] + 1 for s in segs)
    grands = [s for s in segs if s[3] - s[2] + 1 >= 0.45 * H]
    base = float(np.median([s[3] for s in grands])) if grands else segs[-1][3]
    ep = [s for s in segs if s[3] - s[2] + 1 <= 0.26 * H and (s[1] - s[0]) <= 0.3 * H and abs(s[3] - base) <= 0.08 * H + 1]
    if not ep:
        return []
    larg = float(np.median([s[1] - s[0] for s in ep])) or 1
    runs = []; prec = None
    for s in segs:
        if s in ep:
            if prec is not None and runs and s[0] - prec[1] <= 2.6 * larg + 2:
                runs[-1] += 1
            else:
                runs.append(1)
            prec = s
        else:
            prec = None
    return runs


def analyser(img):
    """Pour une image : gris (lignes en italique redressées) prêt pour l'OCR, italiques et suites de points par ligne."""
    import numpy as np
    L, A = rendu(img)
    g = np.where(A > 0, L, 0)
    m = (A > 128) & (L > 160)
    lignes = []; morceaux = []; plus = 0
    for y0, y1 in bandes(m):
        mb = m[y0:y1]; gb = g[y0:y1]
        s = pente(mb); ital = s >= SEUIL_ITALIQUE
        if ital:
            mb = redresser(mb, s); gb = redresser(gb, s)
        lignes.append({"italique": ital, "pente": s, "points": runs_points(mb)})
        morceaux.append((y0, gb))
        plus = max(plus, gb.shape[1] - g.shape[1])
    if morceaux:
        out = np.zeros((g.shape[0], g.shape[1] + plus))
        for y0, gb in morceaux:
            zone = out[y0:y0 + gb.shape[0], :gb.shape[1]]
            out[y0:y0 + gb.shape[0], :gb.shape[1]] = np.maximum(zone, gb)
    else:
        out = g
    return out.astype(np.uint8), lignes


# ------------------------------------------------------------------ OCR (Tesseract, local)
def isolement():
    if os.environ.get("ST_OCR_SANS_UNSHARE") == "1":
        return []
    try:
        if subprocess.run(["unshare", "-n", "true"], capture_output=True, timeout=10).returncode == 0:
            return ["unshare", "-n"]
    except (OSError, subprocess.SubprocessError):
        pass
    raise RuntimeError("unshare -n indisponible : l'OCR doit tourner sans réseau (ST_OCR_SANS_UNSHARE=1 pour les essais seulement)")


def verifier_modele():
    f = os.path.join(TESSDATA, "fra.traineddata")
    if not os.path.isfile(f):
        raise SystemExit("modèle absent : %s (à prendre dans le dépôt tesseract-ocr/tessdata_best, fichier fra.traineddata)" % f)
    h = hashlib.sha256(open(f, "rb").read()).hexdigest()
    if "ST_OCR_TESSDATA" not in os.environ and h != TESSDATA_SHA256:
        raise SystemExit("empreinte inattendue du modèle %s" % f)
    return h


def ocr_images(grises, travail):
    """Une seule exécution de tesseract pour toutes les images (liste), pages séparées par \\f."""
    import numpy as np
    from PIL import Image
    liste = os.path.join(travail, "images.txt")
    with open(liste, "w") as f:
        for k, g in enumerate(grises):
            p = os.path.join(travail, "i%05d.png" % k)
            Image.fromarray(np.pad(255 - g, 12, constant_values=255)).save(p)
            f.write(p + "\n")
    env = dict(os.environ, OMP_THREAD_LIMIT="1", TESSDATA_PREFIX=TESSDATA)
    cmd = isolement() + ["nice", "-n", "19", "ionice", "-c3", "tesseract", liste, "stdout", "-l", "fra", "--psm", "6", "--oem", "1",
                         "--tessdata-dir", TESSDATA]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=3600)
    if r.returncode != 0:
        raise RuntimeError("tesseract : " + r.stderr[-400:])
    pages = r.stdout.split("\f")
    if len(pages) > len(grises) and all(not x.strip() for x in pages[len(grises):]):
        pages = pages[:len(grises)]
    if len(pages) != len(grises):
        raise RuntimeError("tesseract : %d pages pour %d images" % (len(pages), len(grises)))
    return [p.strip("\n") for p in pages]


# ------------------------------------------------------------------ corrections françaises
_DICO = None
MOT = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ0-9|]+")


def dico():
    global _DICO
    if _DICO is None:
        try:
            _DICO = set(w.strip().lower() for w in open(DICO, encoding="utf-8", errors="ignore"))
        except OSError:
            _DICO = set()
    return _DICO


def connu(w):
    D = dico(); l = w.lower()
    return l in D or l.replace("œ", "oe") in D or l.replace("æ", "ae") in D


COLLES = {"et", "il", "ils", "de", "le", "la", "les", "je", "tu", "on", "en", "un", "une", "ne", "se", "ce", "mais", "ou", "si", "a", "à"}
ACCENT_INITIAL = {"A": "À", "E": "ÉÈÊ", "C": "Ç", "O": "Ô", "I": "Î", "U": "Û"}


def corriger_mot(w):
    if not w or connu(w) or not re.search(r"[A-Za-zÀ-ÿ]", w):
        return w
    cands = []
    if "|" in w:
        cands += [w.replace("|", "l"), w.replace("|", "I")]
    if "I" in w[1:]:
        cands.append(w[0] + w[1:].replace("I", "l"))              # aIors -> alors, IIs -> Ils
    if len(w) > 1 and w[0] == "I" and w[1].islower():
        cands.append("l" + w[1:])                                 # Ia -> la
    if re.search(r"[äëïöü][âêîôûàéè]|[âêîôûàéè][äëïöü]", w):
        cands.append(re.sub(r"[äëïöü](?=[âêîôûàéè])|(?<=[âêîôûàéè])[äëïöü]", "", w))   # « Läâchez » -> « Lâchez »
    if re.search(r"\d", w) and re.search(r"[A-Za-z]", w):
        cands.append(w.replace("0", "o").replace("1", "l").replace("5", "s"))
        cands.append(w.replace("0", "O").replace("1", "I"))
    if w[0] in ACCENT_INITIAL:
        cands += [a + w[1:] for a in ACCENT_INITIAL[w[0]]]
    for c in cands:
        if c != w and connu(c):
            return c
    # deux mots collés par l'OCR : « Etalors » -> « Et alors », « ily » -> « il y » (petit mot courant + mot connu)
    for k in range(1, min(5, len(w))):
        a, b = w[:k], w[k:]
        # seulement en tête de mot capitalisé (« Etalors ») ou « ily » : en minuscules, l'argot inconnu du dictionnaire (« enfoirés »)
        # serait coupé à tort
        if a.lower() in COLLES and b.islower() and ((a[0].isupper() and len(b) >= 3 and connu(b)) or (a.lower() == "il" and b == "y")):
            return a + " " + b
    return w


def corriger_ligne(t):
    t = t.replace("\u2014", "-").replace("\u2013", "-")
    if re.match(r"^\s*-\s*\S", t):
        t = re.sub(r"^\s*-\s*", "- ", t)
    t = re.sub(r"[ \t]+", " ", t).strip()
    # « | » isolé : un « ! » mal lu (le français met une espace avant « ! »)
    t = re.sub(r"(^|(?<=[\s\-]))\|[|lI](?= [a-zà-ÿ])", "Il", t)        # « || se passe » -> « Il se passe »
    t = re.sub(r"^(- )?\|(?= [a-zà-ÿ])", lambda m: (m.group(1) or "") + "Il", t)   # « | a raison » en tête -> « Il a raison »
    t = re.sub(r"(^|(?<=[\s\-]))\[[Il]s\b", "Ils", t)                    # « [Is se sauvent » -> « Ils se sauvent »
    t = re.sub(r"(^|(?<=[\s\-]))\[[Il]?(?= [a-zà-ÿ])", "Il", t)           # « [ a » -> « Il a »
    t = re.sub(r"(^|(?<=[\s\-]))\[(?=(?:nous|vous|me|te|se|le|la|les|lui|leur|y|en|ne|faut|est|était|sera|a|avait|va|fait)\b)", "Il ", t)   # « [nous faut » -> « Il nous faut »
    t = re.sub(r"(^|(?<=[\s\-]))\|(?=[a-zà-ÿ])", "l", t)                 # « |a » -> « la »
    t = re.sub(r"(?<=\s)\|(?=\s*[!?]*\s*$|\s|[!?])", "!", t)
    # apostrophes et guillemets
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ])['‘’´`]?[\"“”]['‘’´`]?(?=[A-Za-zÀ-ÿ])", "’", t)   # d'"Ymir (guillemet parasite collé)
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ])['‘´`](?=[A-Za-zÀ-ÿ])", "’", t)
    t = t.replace("“", '"').replace("”", '"').replace("„", '"')
    t = re.sub(r'(^|[\s(\[])"\s*', lambda m: m.group(1) + "«\u00a0", t)
    t = re.sub(r'\s*"', "\u00a0»", t)
    t = re.sub(r"«[ \u00a0]*", "«\u00a0", t); t = re.sub(r"[ \u00a0]*»", "\u00a0»", t)
    # œ
    t = t.replace("oeu", "œu").replace("Oeu", "Œu")
    t = re.sub(r"\b([oO])eil", lambda m: ("Œ" if m.group(1) == "O" else "œ") + "il", t)
    # À en tête de phrase : « A demain » -> « À demain » (le verbe avoir en tête de phrase, sans trait d'union, est rarissime)
    t = re.sub(r"(^|[.!?»]\s|^- )A (?=[a-zà-ÿ])", lambda m: m.group(1) + "À ", t)
    t = re.sub(r"\bCa\b", "Ça", t)
    # mots inconnus du dictionnaire : l/I, |, 0/O, majuscules accentuées
    t = MOT.sub(lambda m: corriger_mot(m.group(0)), t)
    # espaces insécables avant ? ! : ; quand il y avait une espace (on n'en ajoute pas)
    t = re.sub(r" ([?!:;])", "\u00a0\\1", t)
    t = t.replace("…", "...")
    t = re.sub(r"\.{4,}", "...", t)
    return t


def recaler_points(texte, points):
    """Remplace chaque suite de points du texte par le nombre de points compté sur l'image (même ligne, même ordre)."""
    runs = list(re.finditer(r"\.+|…", texte))
    if not points:
        return texte, 0
    if len(runs) != len(points):
        # repli : point(s) en fin de ligne sur l'image, rien en fin de ligne dans le texte
        if re.search(r"[A-Za-zÀ-ÿ0-9]$", texte) and len(runs) == len(points) - 1:
            return texte + ("..." if points[-1] >= 2 else "."), 1
        return texte, 0
    out = []; prec = 0; n = 0
    for r, p in zip(runs, points):
        neuf = "..." if p >= 2 else "."
        out.append(texte[prec:r.start()]); out.append(neuf); prec = r.end()
        n += neuf != r.group(0).replace("…", "...")
    out.append(texte[prec:])
    return "".join(out), n


def mettre_en_forme(brut, lignes):
    """Texte final d'une réplique (corrections, points recomptés, italiques) et compteurs."""
    tl = [x for x in brut.split("\n") if x.strip()]
    alignees = len(tl) == len(lignes)
    stats = {"points": 0, "italiques": 0, "lignes_alignees": alignees}
    out = []
    for i, t in enumerate(tl):
        info = lignes[i] if alignees else None
        if info:
            t, n = recaler_points(t, info["points"]); stats["points"] += n
        out.append([corriger_ligne(t), bool(info and info["italique"])])
    if out and not alignees and lignes and all(l["italique"] for l in lignes):
        for o in out:
            o[1] = True
    out = [o for o in out if o[0]]
    stats["italiques"] = sum(o[1] for o in out)
    if out and all(o[1] for o in out):
        return "<i>" + "\n".join(o[0] for o in out) + "</i>", stats
    return "\n".join(("<i>%s</i>" % o[0]) if o[1] else o[0] for o in out), stats


# ------------------------------------------------------------------ SRT et qualité
def horo(s):
    ms = int(round(s * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); se, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, se, ms)


def srt(repliques):
    return "".join("%d\n%s --> %s\n%s\n\n" % (k + 1, horo(r["debut"]), horo(r["fin"]), r["texte"]) for k, r in enumerate(repliques))


ELISIONS = {"jusqu", "lorsqu", "puisqu", "quoiqu", "presqu", "aujourd", "qu", "quelqu"}
SUSPECTS = re.compile(r"[|_~{}\[\]@#$^*\\=<>]|[A-Za-zÀ-ÿ]\d|\d[A-Za-zÀ-ÿ]{3,}")


def qualite(repliques, n_images, fusions):
    textes = [re.sub(r"</?i>", "", r["texte"]) for r in repliques]
    tous = [m.group(0) for t in textes for m in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]+(?:[’'][A-Za-zÀ-ÖØ-öø-ÿŒœ]+)*", t)]
    noms = {}
    for w in tous:
        for p in re.split(r"[’']", w):
            if p[:1].isupper():
                noms[p] = noms.get(p, 0) + 1
    inc = []
    for w in tous:
        if connu(w.replace("’", "'")) or (w.isupper() and len(w) > 2):      # sigles, génériques en capitales
            continue
        parts = [p for p in re.split(r"[’']", w) if p]
        if all(connu(p) or len(p) == 1 or p.lower() in ELISIONS or (p[0].isupper() and noms.get(p, 0) >= 2) for p in parts):
            continue
        inc.append(w)
    vides = sum(1 for t in textes if not t.strip())
    susp = [t for t in textes if SUSPECTS.search(t)]
    ordre = sum(1 for a, b in zip(repliques, repliques[1:]) if b["debut"] < a["debut"] - 0.001) + sum(1 for r in repliques if r["fin"] <= r["debut"])
    ecart = 100.0 * abs(n_images - len(repliques)) / max(1, n_images)
    pct = 100.0 * len(inc) / max(1, len(tous))
    score = 100 - 5 * max(0.0, ecart - 1) - 6 * pct - 2 * len(susp) - 20 * vides - 10 * ordre
    statut = "ok" if (repliques and ecart <= SEUILS["ecart_pct"] and pct <= SEUILS["inconnus_pct"] and len(susp) <= SEUILS["suspects"]
                      and vides <= SEUILS["vides"] and not ordre) else "a-revoir"
    return {"score": round(max(0.0, score), 1), "statut": statut, "repliques": len(repliques), "images": n_images,
            "fusions": fusions, "ecart_pct": round(ecart, 2), "mots": len(tous), "inconnus": len(inc), "inconnus_pct": round(pct, 2),
            "inconnus_exemples": sorted(set(inc))[:40], "suspects": len(susp), "suspects_exemples": susp[:10], "vides": vides,
            "ordre": ordre, "seuils": SEUILS}


def ocr_sup(chemin_sup, travail):
    """Chaîne complète d'un .sup : (répliques, rapport qualité)."""
    sets = lire_sup(chemin_sup)
    imgs, fusions = images_sup(sets)
    analyses = [analyser(i) for i in imgs]
    textes = ocr_images([a[0] for a in analyses], travail) if imgs else []
    reps = []; st = {"points": 0, "italiques": 0, "non_alignees": 0, "sans_texte": 0}
    for img, (_g, lignes), brut in zip(imgs, analyses, textes):
        t, s = mettre_en_forme(brut, lignes)
        st["points"] += s["points"]; st["italiques"] += s["italiques"]; st["non_alignees"] += not s["lignes_alignees"]
        if not re.sub(r"</?i>", "", t).strip():
            st["sans_texte"] += 1; continue
        if reps and reps[-1]["texte"] == t and abs(reps[-1]["fin"] - img["debut"]) < 0.05:
            reps[-1]["fin"] = img["fin"]; fusions += 1; continue
        reps.append({"debut": img["debut"], "fin": img["fin"], "texte": t})
    # écart répliques / images : images sans texte lisible et répliques identiques fusionnées (détail dans le rapport)
    q = qualite(reps, len(imgs), fusions)
    q.update({"points_recomptes": st["points"], "lignes_italiques": st["italiques"], "images_lignes_non_alignees": st["non_alignees"],
              "images_sans_texte": st["sans_texte"], "ensembles_pgs": len(sets)})
    return reps, q


# ------------------------------------------------------------------ Sonarr, pistes, box, charge
def cle_sonarr():
    c = os.environ.get("ST_OCR_SONARR_CLE")
    if c:
        return c
    r = subprocess.run(["docker", "exec", "media-sonarr", "printenv", "SONARR__AUTH__APIKEY"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not r.stdout.strip():
        raise SystemExit("clé Sonarr illisible (docker exec media-sonarr)")
    return r.stdout.strip()


def cle_radarr():
    c = os.environ.get("ST_OCR_RADARR_CLE") or os.environ.get("ST_OCR_SONARR_CLE")
    if c:
        return c
    r = subprocess.run(["docker", "exec", "media-radarr", "printenv", "RADARR__AUTH__APIKEY"], capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not r.stdout.strip():
        raise SystemExit("clé Radarr illisible (docker exec media-radarr)")
    return r.stdout.strip()


def sonarr(chemin, cle, base=None):
    req = urllib.request.Request((base or SONARR_URL) + chemin, headers={"X-Api-Key": cle})
    return json.load(urllib.request.urlopen(req, timeout=120))


def correspondances(conteneur="media-sonarr"):
    if os.environ.get("ST_OCR_CORRESPONDANCES"):
        return sorted(json.loads(os.environ["ST_OCR_CORRESPONDANCES"]).items(), key=lambda x: -len(x[0]))
    r = subprocess.run(["docker", "inspect", conteneur, "--format", "{{json .Mounts}}"], capture_output=True, text=True, timeout=30)
    m = json.loads(r.stdout or "[]")
    return sorted(((x["Destination"].rstrip("/"), x["Source"].rstrip("/")) for x in m), key=lambda x: -len(x[0]))


def chemin_hote(p, corr):
    for a, b in corr:
        if p == a or p.startswith(a + "/"):
            return b + p[len(a):]
    return None


def empreinte(p):
    st = os.stat(p)
    return {"taille": st.st_size, "mtime_ns": st.st_mtime_ns,
            "mtime": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def est_fr(t):
    pr = t.get("properties", {})
    return pr.get("language") in ("fre", "fra", "fr") or (pr.get("language_ietf") or "").lower().startswith("fr")


def forcee(t):
    pr = t.get("properties", {})
    return bool(pr.get("forced_track")) or bool(re.search(r"forc|signs|panneaux", pr.get("track_name") or "", re.I))


def type_image(t):
    cid = t.get("properties", {}).get("codec_id") or ""
    if cid == "S_HDMV/PGS" or t.get("codec") == "HDMV PGS":
        return "pgs"
    if cid == "S_VOBSUB" or t.get("codec") == "VobSub":
        return "vobsub"
    return None


def choisir_piste(pistes, mode="complet"):
    """(piste choisie ou None, raison). mode « complet » : piste française image complète et AUCUNE piste française texte (non forcée) ;
    mode « forcee » : piste française FORCÉE en image et aucune piste forcée en texte."""
    subs = [t for t in pistes if t.get("type") == "subtitles" and est_fr(t)]
    cid = lambda t: t.get("properties", {}).get("codec_id") or ""
    texte = [t for t in subs if t.get("codec") in ("SubRip/SRT", "SubStationAlpha", "WebVTT", "Timed Text") or cid(t).startswith(("S_TEXT", "S_SSA", "S_ASS"))]
    images = [t for t in subs if type_image(t)]
    pref = lambda t: (type_image(t) in TRAITES, int(t.get("properties", {}).get("num_index_entries") or 0))
    if mode == "forcee":
        if [t for t in texte if forcee(t)]:
            return None, "piste forcée déjà en texte"
        f = [t for t in images if forcee(t)]
        if not f:
            return None, "pas de piste française forcée en image"
        f.sort(key=lambda t: pref(t), reverse=True)
        return f[0], "ok"
    if [t for t in texte if not forcee(t)]:
        return None, "français déjà en texte"
    if not images:
        return None, "pas de piste française en image"
    completes = [t for t in images if not forcee(t)]
    if not completes:
        return None, "seulement une piste française forcée"
    completes.sort(key=lambda t: pref(t), reverse=True)
    return completes[0], "ok"


_DIRS = {}
RE_LANGUE = re.compile(r"(?i)(?<![a-z])(fr|fre|fra|french|fran[cç]ais|vff|vfq|vfi|vf)(?![a-z])")


def externes_fr(video):
    """(complet, forcé) : un sous-titre TEXTE français posé à côté de la vidéo (lecture du dossier seulement)."""
    d = os.path.dirname(video); base = os.path.splitext(os.path.basename(video))[0]
    if d not in _DIRS:
        try:
            _DIRS[d] = os.listdir(d)
        except OSError:
            _DIRS[d] = []
    comp = forc = False
    for n in _DIRS[d]:
        if not n.startswith(base) or not n.lower().endswith((".srt", ".ass", ".ssa", ".vtt")):
            continue
        suite = n[len(base):]
        if RE_LANGUE.search(suite):
            if re.search(r"(?i)forc|forced", suite):
                forc = True
            else:
                comp = True
    return comp, forc


def pistes_video(p, cache):
    e = empreinte(p); cle = "%s|%d|%d" % (p, e["taille"], e["mtime_ns"])
    if cle in cache:
        if cache[cle] is None:
            raise RuntimeError("illisible (en-tête MKV trop lent ou invalide, déjà constaté)")
        return cache[cle]
    try:
        r = subprocess.run(["nice", "-n", "19", "ionice", "-c3", "mkvmerge", "-J", p], capture_output=True, text=True, timeout=DELAI_MKVMERGE)
        if r.returncode not in (0, 1):
            raise RuntimeError("mkvmerge -J : code %d" % r.returncode)
        j = json.loads(r.stdout)
    except (subprocess.TimeoutExpired, RuntimeError, ValueError) as x:
        cache[cle] = None
        raise RuntimeError("illisible (%s)" % type(x).__name__)
    t = [{"id": x["id"], "type": x["type"], "codec": x.get("codec"), "properties": {k: x.get("properties", {}).get(k) for k in
         ("language", "language_ietf", "track_name", "forced_track", "default_track", "codec_id", "num_index_entries")}} for x in j.get("tracks", [])]
    cache[cle] = t
    return t


def box_lit():
    """'libre' | 'absente' | 'lecture' | 'muette' : Player.GetActivePlayers en LECTURE seule, rien n'est écrit sur la box."""
    if os.path.exists(PILE + "/config/BOX-ABSENTE") and "ST_OCR_KODI_RPC" not in os.environ:
        return "absente"
    try:
        r = subprocess.run([sys.executable, "-I", KODI_RPC, "Player.GetActivePlayers"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "muette"
    if "absence" in (r.stderr or ""):
        return "absente"
    try:
        j = json.loads(r.stdout or "{}")
    except ValueError:
        return "muette"
    if not isinstance(j.get("result"), list):
        return "muette"
    return "lecture" if j["result"] else "libre"


def attendre_charge(maxi, attente_max=900, pas=30):
    t0 = time.time()
    while os.getloadavg()[0] > maxi:
        if time.time() - t0 > attente_max:
            return False
        journal("  station chargée (%.1f > %.1f) : j'attends" % (os.getloadavg()[0], maxi))
        time.sleep(pas)
    return True


# ------------------------------------------------------------------ index et rangement
def garde_rangement(corr):
    d = os.path.realpath(DONNEES)
    for x in INTERDITS + tuple(b for _, b in corr):
        r = os.path.realpath(x)
        if d == r or d.startswith(r.rstrip("/") + "/"):
            raise SystemExit("REFUS : %s est dans la bibliothèque (%s) ; les .srt n'y vont jamais" % (DONNEES, x))


def lire_json(p, defaut):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def ecrire_atomique(p, texte):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(texte)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def index_vide():
    return {"version": 2, "format": FORMAT_INDEX, "outil": "scripts/st-ocr-pgs.py " + VERSION, "mis_a_jour": None, "entrees": {}}


def lister(portee, corr_s, corr_r, cle_s, cle_r):
    """Fichiers de la bibliothèque connus de Sonarr (séries voulues, ou toutes) et de Radarr (si portee['films'])."""
    out = []
    if portee["tout"] or portee["series"]:
        ids = [x["id"] for x in sonarr("/series", cle_s)] if portee["tout"] else portee["series"]
        for sid in ids:
            s = sonarr("/series/%d" % sid, cle_s)
            eps = {e["episodeFileId"]: e for e in sonarr("/episode?seriesId=%d" % sid, cle_s) if e.get("hasFile")}
            for f in sorted(sonarr("/episodefile?seriesId=%d" % sid, cle_s), key=lambda f: f["path"]):
                e = eps.get(f["id"])
                if not e or (portee["episodes"] and e["id"] not in portee["episodes"]):
                    continue
                out.append({"type": "episode", "id": e["id"], "episodeId": e["id"], "serieId": sid, "serie": s.get("title"),
                            "saison": e["seasonNumber"], "episode": e["episodeNumber"], "titre": e.get("title"),
                            "video": chemin_hote(f["path"], corr_s), "video_sonarr": f["path"], "episodeFileId": f["id"]})
    if portee["tout"] or portee["films"]:
        for m in sonarr("/movie", cle_r, RADARR_URL):
            if not m.get("hasFile") or (portee["films"] and not portee["tout"] and m["id"] not in portee["films"]):
                continue
            mf = m["movieFile"]
            out.append({"type": "movie", "id": m["id"], "serieId": None, "serie": None, "saison": None, "episode": None,
                        "titre": m.get("title"), "annee": m.get("year"), "video": chemin_hote(mf["path"], corr_r),
                        "video_sonarr": mf["path"], "episodeFileId": mf["id"]})
    return out


def inventaire(base, modes, cache, debrid=False):
    """Une entrée par (fichier, mode) : + piste, raison, mode, cle. Les fichiers illisibles ou hors MKV sont notés avec leur raison."""
    out = []
    for b in base:
        h = b["video"]
        pr = None
        if not h or not os.path.lexists(h):
            raison = "fichier introuvable sur l'hôte"
        elif not os.path.exists(h):
            raison = "lien brisé (AllDebrid indisponible)"
        elif os.path.realpath(h).startswith("/srv/media/debrid/") and not debrid:
            raison = "sur AllDebrid (sauté sans --debrid)"
        elif not h.lower().endswith(".mkv"):
            raison = "pas un MKV (mp4/avi : non traité)"
        else:
            try:
                pr = pistes_video(h, cache); raison = None
            except Exception as x:
                raison = str(x)[:120]
        for mode in modes:
            ent = dict(b, mode=mode, cle="%s:%d%s" % (b["type"], b["id"], ":forcee" if mode == "forcee" else ""))
            if pr is None:
                ent.update(piste=None, raison=raison)
            else:
                p, r = choisir_piste(pr, mode)
                if p is not None:
                    ec, ef = externes_fr(h)
                    if (mode == "complet" and ec) or (mode == "forcee" and ef):
                        p, r = None, "sous-titre français texte déjà posé à côté de la vidéo"
                if p is not None and type_image(p) not in TRAITES:
                    r = "image %s : lecture pas encore prise en charge" % type_image(p)
                    ent.update(piste=None, raison=r, non_pris_en_charge=type_image(p)); out.append(ent); continue
                ent.update(piste=p, raison=r)
            out.append(ent)
    return out


def migrer_index(index):
    """Version 1 (clés = episodeId) -> version 2 (clés « episode:ID ») ; les SRT et rapports gardent leur chemin."""
    if "episodes" in index:
        for k, x in index.pop("episodes").items():
            x.update(type="episode", id=x["episodeId"], forcee=False, cle="episode:" + k)
            index.setdefault("entrees", {})["episode:" + k] = x
    index.setdefault("entrees", {}); index["version"] = 2
    return index


def chemins(ent):
    d = str(ent["serieId"]) if ent["type"] == "episode" else "films"
    n = "%d.fr%s" % (ent["id"], ".forcee" if ent["mode"] == "forcee" else "")
    return "%s/%s.srt" % (d, n), "rapports/%s/%d%s.json" % (d, ent["id"], ".forcee" if ent["mode"] == "forcee" else "")


def etiquette(e):
    if e["type"] == "episode":
        return "S%02dE%02d (ep %d)" % (e["saison"], e["episode"], e["id"])
    return "film %d « %s »" % (e["id"], (e.get("titre") or "")[:40])


def etat_de(ent, index):
    x = index["entrees"].get(ent["cle"])
    if not ent.get("piste"):
        return "orphelin" if x else "non-concerne"
    if not x:
        return "a-faire"
    e = empreinte(ent["video"])
    if (x["empreinte"]["taille"], x["empreinte"]["mtime_ns"]) != (e["taille"], e["mtime_ns"]) or x["piste"]["id"] != ent["piste"]["id"] \
            or x.get("video") != ent["video"] or not os.path.exists(os.path.join(DONNEES, x["srt"])) \
            or x.get("outil", {}).get("chaine") != "st-ocr-pgs.py " + CHAINE_OCR:      # chaîne améliorée : refaire
        return "perime"
    return "a-jour"


_TV = None


def tesseract_version():
    global _TV
    if _TV is None:
        try:
            _TV = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.split("\n")[0].strip()
        except OSError:
            _TV = "tesseract"
    return _TV


def traiter(ent, index, modele_sha, delai=None):
    os.makedirs(DONNEES + "/.travail", exist_ok=True)
    travail = tempfile.mkdtemp(dir=DONNEES + "/.travail", prefix="ep%d-" % ent["id"])
    try:
        sup = os.path.join(travail, "piste.sup")
        t0 = time.time()
        e_av = empreinte(ent["video"])
        r = subprocess.run(["nice", "-n", "19", "ionice", "-c3", "mkvextract", ent["video"], "tracks", "%d:%s" % (ent["piste"]["id"], sup)],
                           capture_output=True, text=True, timeout=delai or 3600)
        if r.returncode not in (0, 1) or not os.path.exists(sup):
            raise RuntimeError("mkvextract : code %d" % r.returncode)
        t1 = time.time()
        reps, q = ocr_sup(sup, travail)
        t2 = time.time()
        if empreinte(ent["video"]) != e_av:
            raise RuntimeError("la vidéo a changé pendant l'OCR")
        rel, rel_rap = chemins(ent)
        ecrire_atomique(os.path.join(DONNEES, rel), srt(reps))
        q.update({"duree_extraction_s": round(t1 - t0, 1), "duree_ocr_s": round(t2 - t1, 1), "taille_sup": os.path.getsize(sup)})
        ech = [r["texte"] for r in reps[::max(1, len(reps) // 12)]][:12]
        ecrire_atomique(os.path.join(DONNEES, rel_rap), json.dumps(dict(q, cle=ent["cle"], echantillon=ech), ensure_ascii=False, indent=1))
        pr = ent["piste"].get("properties", {})
        index["entrees"][ent["cle"]] = {
            "cle": ent["cle"], "type": ent["type"], "id": ent["id"], "episodeId": ent["id"] if ent["type"] == "episode" else None, "forcee": ent["mode"] == "forcee",
            "serieId": ent["serieId"], "serie": ent["serie"], "saison": ent["saison"], "episode": ent["episode"], "annee": ent.get("annee"),
            "titre": ent["titre"], "episodeFileId": ent["episodeFileId"], "video": ent["video"], "video_sonarr": ent["video_sonarr"],
            "empreinte": e_av, "piste": {"id": ent["piste"]["id"], "codec": "S_HDMV/PGS", "type": type_image(ent["piste"]), "langue": pr.get("language"), "nom": pr.get("track_name"),
                                         "forcee": bool(pr.get("forced_track")), "segments": pr.get("num_index_entries")},
            "srt": rel, "langue": "fr", "encodage": "UTF-8",
            "outil": {"chaine": "st-ocr-pgs.py " + CHAINE_OCR, "script": VERSION, "ocr": tesseract_version(), "modele": "tessdata_best fra",
                      "modele_sha256": modele_sha, "reseau": "aucun (unshare -n)" if isolement() else "non isolé (essai)"},
            "qualite": {k: q[k] for k in ("score", "statut", "repliques", "images", "ecart_pct", "inconnus_pct", "suspects", "vides",
                                          "points_recomptes", "lignes_italiques")},
            "rapport": rel_rap,
            "date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        return q
    finally:
        shutil.rmtree(travail, ignore_errors=True)


def sauver_index(index):
    index["mis_a_jour"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    index["format"] = FORMAT_INDEX
    ecrire_atomique(os.path.join(DONNEES, "index.json"), json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True))


def dans_fenetre(maintenant=None):
    t = maintenant or datetime.datetime.now()
    m = t.hour * 60 + t.minute
    return FENETRE_NUIT[0][0] * 60 + FENETRE_NUIT[0][1] <= m < FENETRE_NUIT[1][0] * 60 + FENETRE_NUIT[1][1]


def secondes_avant_fin():
    t = datetime.datetime.now()
    f = t.replace(hour=FENETRE_NUIT[1][0], minute=FENETRE_NUIT[1][1], second=0, microsecond=0)
    return max(0, int((f - t).total_seconds()))


def inventaire_chiffres(inv):
    """Comptes par type et par mode ; titres distincts (séries / films) concernés."""
    c = {}; titres = {}
    for e in inv:
        mode = e["mode"]
        if e.get("piste"):
            cat = "a-traiter-" + (type_image(e["piste"]) or "?")
        elif e.get("non_pris_en_charge"):
            cat = "image-%s-non-prise-en-charge" % e["non_pris_en_charge"]
        else:
            cat = e["raison"]
        c.setdefault(mode, {}).setdefault(e["type"], {}); d = c[mode][e["type"]]; d[cat] = d.get(cat, 0) + 1
        if e.get("piste") or e.get("non_pris_en_charge"):
            titres.setdefault((mode, e["type"], cat), set()).add(e["serieId"] if e["type"] == "episode" else e["id"])
    return c, {"%s|%s|%s" % k: len(v) for k, v in titres.items()}


def principal(argv):
    import argparse
    ap = argparse.ArgumentParser(description="OCR local des sous-titres PGS français -> SRT pour le téléphone (hors bibliothèque)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simuler", action="store_true"); g.add_argument("--appliquer", action="store_true"); g.add_argument("--retour", action="store_true")
    g.add_argument("--inventaire", action="store_true", help="lecture seule : compte ce qui est concerné dans toute la bibliothèque")
    ap.add_argument("--serie", type=int, action="append"); ap.add_argument("--episode", type=int, action="append")
    ap.add_argument("--film", type=int, action="append")
    ap.add_argument("--tout", action="store_true", help="toutes les séries (Sonarr) et tous les films (Radarr)")
    ap.add_argument("--modes", default="complet", help="complet, forcee ou complet,forcee")
    ap.add_argument("--nuit", action="store_true", help="seulement entre 01:00 et 07:00, plafond par nuit (nuit.json)")
    ap.add_argument("--plafond-nuit", type=int, default=PLAFOND_NUIT)
    ap.add_argument("--limite", type=int, default=0); ap.add_argument("--charge-max", type=float, default=16.0)
    ap.add_argument("--box-muette-ok", action="store_true"); ap.add_argument("--debrid", action="store_true")
    ap.add_argument("--ordre", choices=("recent", "ancien"), default="recent", help="recent : la saison la plus récente d'abord")
    a = ap.parse_args(argv)
    modes = [m for m in a.modes.split(",") if m in ("complet", "forcee")]
    if not modes:
        raise SystemExit("--modes : complet, forcee")

    if a.retour:
        d = os.path.realpath(DONNEES)
        if os.path.basename(d) != "st-ocr" or d.startswith("/srv/media/"):
            raise SystemExit("REFUS : %s ne ressemble pas au dossier produit" % d)
        if os.path.isdir(d):
            shutil.rmtree(d); journal("supprimé : %s" % d)
        else:
            journal("rien à supprimer : %s" % d)
        return 0

    if a.nuit and a.appliquer and not dans_fenetre():
        journal("hors de la fenêtre de nuit (01:00-07:00) : rien à faire"); return 0
    corr = correspondances()
    corr_r = correspondances("media-radarr")
    garde_rangement(corr + corr_r)
    if a.appliquer:
        os.makedirs(DONNEES, exist_ok=True)
        verrou = open(os.path.join(DONNEES, ".verrou"), "w")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            journal("un autre passage est en cours"); return 2
    nuit = lire_json(os.path.join(DONNEES, "nuit.json"), {})
    jour = datetime.date.today().isoformat()
    if nuit.get("date") != jour:
        nuit = {"date": jour, "faits": 0}
    if a.nuit and a.appliquer and nuit["faits"] >= a.plafond_nuit:
        journal("plafond de la nuit atteint (%d)" % nuit["faits"]); return 0
    portee = {"tout": a.tout or a.inventaire, "series": a.serie if not (a.tout or a.inventaire) else None, "episodes": set(a.episode or []),
              "films": a.film}
    if not (portee["tout"] or portee["series"] or portee["films"]):
        portee["series"] = SERIES_DEFAUT
    cle_s = cle_sonarr() if (portee["tout"] or portee["series"]) else None
    cle_r = cle_radarr() if (portee["tout"] or portee["films"]) else None
    cache = lire_json(os.path.join(DONNEES, "cache-pistes.json"), {})
    index = migrer_index(lire_json(os.path.join(DONNEES, "index.json"), index_vide()))
    base = lister(portee, corr, corr_r, cle_s, cle_r)
    inv = inventaire(base, modes, cache, a.debrid)
    if a.appliquer or a.inventaire:
        ecrire_atomique(os.path.join(DONNEES, "cache-pistes.json"), json.dumps(cache, ensure_ascii=False))
    if a.inventaire:
        c, titres = inventaire_chiffres(inv)
        res = {"date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "fichiers": len(base),
               "comptes": c, "titres_concernes": titres,
               "a_traiter": [{"cle": e["cle"], "titre": e.get("serie") or e.get("titre"), "saison": e["saison"], "episode": e["episode"]}
                             for e in inv if e.get("piste")]}
        ecrire_atomique(os.path.join(DONNEES, "inventaire.json"), json.dumps(res, ensure_ascii=False, indent=1))
        journal(json.dumps({k: res[k] for k in ("fichiers", "comptes", "titres_concernes")}, ensure_ascii=False, indent=1))
        return 0
    etats = [(etat_de(e, index), e) for e in inv]
    compte = {}
    for s_, _e in etats:
        compte[s_] = compte.get(s_, 0) + 1
    journal("fichiers : %d ; %s" % (len(inv), ", ".join("%s %d" % kv for kv in sorted(compte.items()))))
    for s_, e in etats:
        if s_ == "non-concerne" and not a.simuler:
            continue
        if s_ == "non-concerne" and len(inv) > 200:
            continue
        p = e.get("piste") or {}
        journal("  %-12s %-28s %s piste %-4s %s" % (s_, e["cle"], etiquette(e), p.get("id", "-"),
                                                  e["raison"] if s_ == "non-concerne" else (p.get("properties", {}).get("track_name") or "")))
    if a.simuler:
        return 0

    # orphelins : plus de piste image française concernée (fichier remplacé) -> le SRT n'a plus lieu d'être
    for s_, e in etats:
        if s_ == "orphelin":
            x = index["entrees"].pop(e["cle"])
            for rel in (x.get("srt"), x.get("rapport")):
                if rel and os.path.exists(os.path.join(DONNEES, rel)):
                    os.remove(os.path.join(DONNEES, rel))
            journal("  retiré (plus concerné) : %s" % e["cle"])
    sauver_index(index)
    modele = verifier_modele()
    a_faire = [e for s_, e in etats if s_ in ("a-faire", "perime")]
    sg = -1 if a.ordre == "recent" else 1
    a_faire.sort(key=lambda e: (e["mode"] == "forcee", e["type"], sg * (e["saison"] or 0), e["episode"] or 0, e["id"]))
    if a.limite:
        a_faire = a_faire[:a.limite]
    faits = erreurs = 0
    for e in a_faire:
        if a.nuit:
            if not dans_fenetre():
                journal("fin de la fenêtre de nuit : arrêt (%d faits)" % faits); break
            if nuit["faits"] >= a.plafond_nuit:
                journal("plafond de la nuit atteint (%d) : arrêt" % nuit["faits"]); break
        b = box_lit()
        if b == "lecture":
            journal("lecture en cours sur la box : arrêt (%d faits, %d restants)" % (faits, len(a_faire) - faits - erreurs)); return 3
        if b == "muette" and not a.box_muette_ok:
            journal("box muette (état de lecture inconnu) : arrêt ; --box-muette-ok pour passer outre"); return 3
        if not attendre_charge(a.charge_max):
            journal("station trop chargée depuis 15 min : arrêt (%d faits)" % faits); return 4
        journal("%s%s : extraction de la piste %d, OCR..." % (etiquette(e), " FORCÉ" if e["mode"] == "forcee" else "", e["piste"]["id"]))
        try:
            q = traiter(e, index, modele, (secondes_avant_fin() + 600) if a.nuit else None)
            sauver_index(index)
            faits += 1; nuit["faits"] += 1
            ecrire_atomique(os.path.join(DONNEES, "nuit.json"), json.dumps(nuit))
            journal("  %s score %.1f, %d répliques / %d images, inconnus %.2f %%, suspects %d, points recomptés %d, lignes en italique %d (%.0f s + %.0f s)"
                    % (q["statut"], q["score"], q["repliques"], q["images"], q["inconnus_pct"], q["suspects"], q["points_recomptes"],
                       q["lignes_italiques"], q["duree_extraction_s"], q["duree_ocr_s"]))
        except Exception as x:   # un fichier raté n'arrête pas les autres
            erreurs += 1
            journal("  ERREUR : %s" % str(x)[:300])
    journal("fini : %d traités, %d erreurs" % (faits, erreurs))
    return 5 if erreurs else 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
