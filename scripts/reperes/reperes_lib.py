#!/usr/bin/env python3
# Contient du code repris de Moonlight (Skolven), sous GPL-2.0-or-later : voir les en-têtes SPDX des sections 4
# (scène cachée, lot A du 30/12/2026) et 5 (TheIntroDB, lot G du 30/12/2026). Le reste du fichier est de Stack-Media.
"""reperes_lib.py : calcul des repères « intro », « récap » et « générique de fin » (reperes-20261219, demande de jmorin).

Tout est calculé sur la station, CPU seulement (numpy sur l'hôte, ffmpeg dans un conteneur jetable sans réseau ; jamais le GPU).
Sources, par ordre de confiance :
  1. chapitres du fichier (ffprobe) nommés intro/opening/générique/recap/previously/credits/ending/outro ;
  2. empreinte audio maison (type Haitsma-Kalker, 32 bits par trame de 0,1 s, 8 kHz mono) : dans une même saison, le générique revient
     à l'identique ; alignement de chaque épisode avec ses voisins (diagonales du produit des empreintes, taux d'erreur binaire lissé) ;
     consensus entre plusieurs voisins ; bornes affinées sur les silences (énergie RMS de la même lecture : aucune lecture de plus) ;
  3. générique de fin à l'image (films et épisodes) : 15 dernières minutes échantillonnées sur les images clés en 160x90 gris
     (fond majoritairement noir + texte clair = carton de générique), puis affinage à la seconde autour de la bascule ;
     « scène post-générique probable » si des images normales reviennent après le défilement ;
  4. scène cachée (films) : heures des répliques lues dans l'index des sous-titres (mkv_index.py), paquets de répliques après le générique,
     décision avec confiance (decision_scene) ; heures publiées seulement au-dessus de SCENE_SEUIL (0,80) ;
  5. TheIntroDB (secours, éteint par défaut : REPERES_TIDB=1) : confiance 0,65, seulement pour un type qu'aucune autre source n'a donné.
Les empreintes sont gardées en base : une saison n'est relue qu'une fois, un nouvel épisode ne lit que ses propres minutes."""
import json, os, re, subprocess, time
import numpy as np

PILE = "/srv/media-stack"
IMAGE = "media-dovi:1"
SONDE_DIR = PILE + "/scripts/reperes"
PUID, PGID = "985", "966"
SR, HOP, WIN = 8000, 400, 2048          # 8 kHz ; empreinte gardée toutes les 0,05 s ; fenêtre 0,256 s
FPS_EMP = SR / HOP                      # 20 trames/s gardées
FPS = FPS_EMP / 2                       # alignement à 10 trames/s, sur les deux phases de l'autre épisode
# hôte -> conteneur (mêmes chemins que les Arr ; les liens AllDebrid pointent vers /mnt/debrid/alldebrid)
MONTAGES = (("/srv/media/trident/Séries", "/data/trident/series"), ("/srv/media/trident/Films", "/data/trident/films"),
            ("/srv/media/library", "/data/library"), ("/srv/media/debrid", "/mnt/debrid"))
CPUS = os.environ.get("REPERES_CPUS", "1.5")


class LectureErreur(Exception):
    pass


def vers_conteneur(chemin):
    for h, c in MONTAGES:
        if chemin.startswith(h + "/"):
            return c + chemin[len(h):]
    if any(chemin.startswith(c + "/") for _, c in MONTAGES):
        return chemin
    raise LectureErreur("chemin hors bibliothèque (refusé) : %s" % chemin)


def vers_hote(chemin):
    for h, c in MONTAGES:
        if chemin.startswith(c + "/"):
            return h + chemin[len(c):]
    return chemin


DEBRID_RACINES = ("/mnt/debrid", "/srv/media/debrid")   # vu des conteneurs / de la station
DEBRID_SAUTS = 16                                        # liens suivis au plus (borne contre les boucles)


def _sous_debrid(p):
    return any(p == r or p.startswith(r + "/") for r in DEBRID_RACINES)


def est_debrid(chemin_hote):
    """reperes-nouveaux-20261231 : vrai si le fichier est sur AllDebrid, en suivant TOUTE la chaîne de liens (le fichier et ses dossiers),
    cibles relatives et chemins de conteneur (/data/..., traduits par MONTAGES) compris, DEBRID_SAUTS liens au plus (boucle : faux).
    Aucun stat sous /mnt/debrid ni /srv/media/debrid : dès qu'un chemin y mène, la réponse est vraie, sans interroger le montage.
    Avant : seul le premier lien était lu, et « /debrid/ » cherché dans sa cible (un lien vers un lien AllDebrid n'était pas vu)."""
    p, vus = chemin_hote, set()
    for _ in range(DEBRID_SAUTS + 1):
        if _sous_debrid(p):
            return True
        p = vers_hote(p)
        if _sous_debrid(p):
            return True
        if p in vus:
            return False                                  # boucle de liens
        vus.add(p)
        morceaux = p.split("/")
        suivant = None
        for i in range(2, len(morceaux) + 1):
            q = "/".join(morceaux[:i])
            if _sous_debrid(q):
                return True
            try:
                if not os.path.islink(q):
                    continue
                t = os.readlink(q)
            except OSError:
                return False
            t = t if os.path.isabs(t) else os.path.normpath(os.path.join(os.path.dirname(q), t))
            suivant = t + ("/" + "/".join(morceaux[i:]) if morceaux[i:] else "")
            break
        if suivant is None:
            return False                                  # plus aucun lien : fichier local
        p = suivant
    return False                                          # trop de liens : tenu pour local (borne)


def _docker(args, delai):
    # audits-20261227 (AUDIT-PERF §6) : --log-driver none : sortie lue par le tube, plus recopiée par dockerd sur le NVMe
    cmd = ["docker", "run", "--rm", "-i", "--network", "none", "--log-driver", "none", "--user", "%s:%s" % (PUID, PGID), "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--read-only", "--tmpfs", "/tmp:size=16m", "--memory", "512m", "--cpus", CPUS,
           "--cpu-shares", "2", "--blkio-weight", "10", "--pids-limit", "64", "--label", "media.reperes=1",
           "-v", SONDE_DIR + "/sonde.py:/sonde.py:ro", "-v", SONDE_DIR + "/mkv_index.py:/mkv_index.py:ro"]
    for h, c in MONTAGES:
        if h == "/srv/media/trident/Séries" or h == "/srv/media/trident/Films":
            cmd += ["-v", "%s:%s:ro" % (h, c)]           # seulement Films et Séries du Trident : jamais les dossiers privés
        else:
            cmd += ["-v", "%s:%s:ro,rslave" % (h, c)]
    cmd += ["--entrypoint", "python3", IMAGE, "-I", "/sonde.py"] + args
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=delai)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "ps", "-q", "--filter", "label=media.reperes=1"], capture_output=True)
        raise LectureErreur("délai dépassé (%d s)" % delai)
    lignes = r.stderr.decode("utf-8", "replace").strip().splitlines()
    try:
        meta = json.loads(lignes[-1])
    except (IndexError, ValueError):
        raise LectureErreur("sonde : %s" % (lignes[-1][:200] if lignes else "sans réponse (code %d)" % r.returncode))
    return r.stdout, meta


def info(chemin_hote):
    out, meta = _docker(["info", vers_conteneur(chemin_hote)], 180)
    try:
        d = json.loads(out.decode("utf-8", "replace") or "{}")
    except ValueError:
        d = {}
    if not d.get("format"):
        raise LectureErreur("ffprobe illisible : %s" % meta.get("erreur", "")[:150])
    fmt = d["format"]
    flux = d.get("streams") or []
    return {"duree": float(fmt.get("duration") or 0), "debit": int(fmt.get("bit_rate") or 0), "taille": int(fmt.get("size") or 0),
            "chapitres": [{"debut": float(c.get("start_time") or 0), "fin": float(c.get("end_time") or 0),
                           "titre": (c.get("tags") or {}).get("title", "")} for c in d.get("chapters") or []],
            "audio": sum(1 for s in flux if s.get("codec_type") == "audio"), "video": sum(1 for s in flux if s.get("codec_type") == "video")}


def audio(chemin_hote, debut, duree, debit_max):
    out, meta = _docker(["audio", vers_conteneur(chemin_hote), "%.3f" % debut, "%.3f" % duree, "%d" % debit_max], 900)
    if meta.get("code") != 0 and len(out) < SR * 2 * 10:
        raise LectureErreur("audio illisible : %s" % meta.get("erreur", "")[:150])
    return np.frombuffer(out[:len(out) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0, int(meta.get("octets") or 0)


def images(chemin_hote, instants, precis=False, w=160, h=90):
    if not instants:
        return np.zeros((0, h, w), np.uint8), [], 0
    out, meta = _docker(["images", vers_conteneur(chemin_hote), str(w), str(h), "1" if precis else "0",
                         ",".join("%.2f" % t for t in instants)], 60 + 25 * len(instants))
    n = len(out) // (w * h)
    arr = np.frombuffer(out[:n * w * h], dtype=np.uint8).reshape(n, h, w)
    return arr, meta.get("ok") or [0] * n, int(meta.get("octets") or 0)


# ---------------------------------------------------------------- 1. chapitres
MOTS = {"intro": re.compile(r"\b(intro|opening|op|ouverture|g[ée]n[ée]rique( de d[ée]but| d'ouverture)?|theme|title ?seq|main title|open)\b", re.I),
        "recap": re.compile(r"\b(recap|r[ée]cap(itulatif)?|previously|pr[ée]c[ée]demment|resume|r[ée]sum[ée])\b", re.I),
        "generique_fin": re.compile(r"\b(credits?|ending|ed|end ?credits|outro|g[ée]n[ée]rique( de fin)?|fin|end)\b", re.I),
        "apercu": re.compile(r"\b(preview|next ?episode|aper[çc]u|prochain|avant[- ]premi[eè]re|teaser)\b", re.I)}
GENERIQUE_SEUL = re.compile(r"^\s*g[ée]n[ée]rique\s*$", re.I)


def reperes_chapitres(chap, duree):
    """-> {type: {debut, fin, confiance, source, detail}} d'après les titres de chapitres (« Chapter 01 » ignorés)."""
    out = {}
    if not chap or len(chap) < 2:
        return out
    for i, c in enumerate(chap):
        t = (c["titre"] or "").strip()
        if not t or re.fullmatch(r"(chap(ter|itre)?\s*)?\d+|\d\d:\d\d(:\d\d)?(\.\d+)?", t, re.I):
            continue
        l = c["fin"] - c["debut"]
        if l < 3:
            continue
        typ = None
        if MOTS["recap"].search(t):
            typ = "recap"
        elif MOTS["apercu"].search(t):
            typ = "apercu"
        elif GENERIQUE_SEUL.match(t):
            typ = "intro" if c["debut"] < duree * 0.4 else "generique_fin"
        elif MOTS["generique_fin"].search(t) and c["debut"] > duree * 0.5:
            typ = "generique_fin"
        elif MOTS["intro"].search(t) and c["debut"] < duree * 0.4:
            typ = "intro"
        if typ and typ not in out and l < (600 if typ != "generique_fin" else 1500):
            out[typ] = {"debut": round(c["debut"], 2), "fin": round(c["fin"], 2), "confiance": 0.95, "source": "chapitres",
                        "detail": {"titre": t[:60]}}
    if "generique_fin" in out:
        out["generique_fin"]["post_generique"] = out["generique_fin"]["fin"] < duree - 15 and "apercu" not in out
    return out


# ---------------------------------------------------------------- 2. empreinte audio
_BANDES = None


def _bandes():
    global _BANDES
    if _BANDES is None:
        f = np.fft.rfftfreq(WIN, 1.0 / SR)
        bords = np.geomspace(300, 3000, 34)
        _BANDES = [(int(np.searchsorted(f, bords[i])), max(int(np.searchsorted(f, bords[i + 1])), int(np.searchsorted(f, bords[i])) + 1))
                   for i in range(33)]
    return _BANDES


def empreinte(pcm):
    """-> (empreinte uint32 [n], énergie dB [n] (uint8, 0..100), valide bool [n]) ; une trame toutes les 0,05 s."""
    n = max(0, (len(pcm) - WIN) // HOP + 1)
    if n < 20:
        return np.zeros(0, np.uint32), np.zeros(0, np.uint8), np.zeros(0, bool)
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    trames = pcm[idx] * np.hanning(WIN).astype(np.float32)
    spec = np.abs(np.fft.rfft(trames, axis=1)) ** 2
    E = np.stack([spec[:, a:b].sum(axis=1) for a, b in _bandes()], axis=1) + 1e-10
    E = np.log(E)
    d = E[:, :-1] - E[:, 1:]                       # 32 différences entre bandes voisines
    bits = np.zeros((n, 32), bool)
    bits[1:] = (d[1:] - d[:-1]) > 0                # puis différence dans le temps
    fp = (bits.astype(np.uint64) << np.arange(32, dtype=np.uint64)).sum(axis=1).astype(np.uint32)
    rms = np.sqrt((pcm[idx] ** 2).mean(axis=1)) + 1e-9
    db = np.clip(20 * np.log10(rms) + 100, 0, 100).astype(np.uint8)
    valide = db > 30                               # silence numérique ou quasi : jamais compté comme concordance
    valide[0] = False
    return fp, db, valide


def _plus_longue(bonne, minimum):
    """Plus longue suite de True (tolère des trous de 1 s) -> (début, fin) en indices, ou None."""
    meilleur, deb, trou, cur = None, None, 0, None
    for i, b in enumerate(np.append(bonne, False)):
        if b:
            if deb is None:
                deb = i
            cur, trou = i, 0
        elif deb is not None:
            trou += 1
            if trou > 10 or i == len(bonne):
                if cur - deb + 1 >= minimum and (meilleur is None or cur - deb > meilleur[1] - meilleur[0]):
                    meilleur = (deb, cur + 1)
                deb, trou = None, 0
    return meilleur


def _aligner(fa, va, fb, vb, min_s, seuil):
    na, nb = len(fa), len(fb)
    mini = int(min_s * FPS)
    if na < mini or nb < mini:
        return None
    k = np.ones(15, np.float32) / 15                # lissage 1,5 s
    courbes = []
    for dec in range(-(na - mini), nb - mini):    # b = a + dec
        a0, b0 = max(0, -dec), max(0, dec)
        L = min(na - a0, nb - b0)
        if L < mini:
            continue
        x = np.bitwise_count(fa[a0:a0 + L] ^ fb[b0:b0 + L]).astype(np.float32) / 32.0
        ok = va[a0:a0 + L] & vb[b0:b0 + L]
        x[~ok] = 0.5
        if L >= 15:
            x = np.convolve(x, k, mode="same")
        nbon = int((x < seuil).sum())
        if nbon >= mini:
            courbes.append((nbon, dec, a0, b0, L, x))
    courbes.sort(key=lambda c: -c[0])
    meilleur = None
    for nbon, dec, a0, b0, L, x in courbes[:12]:   # seules les diagonales les plus prometteuses sont examinées en détail
        seg = _plus_longue(x < seuil, mini)
        if seg and (meilleur is None or seg[1] - seg[0] > meilleur[3] - meilleur[2]):
            ber = float(np.bitwise_count(fa[a0 + seg[0]:a0 + seg[1]] ^ fb[b0 + seg[0]:b0 + seg[1]]).mean() / 32.0)
            meilleur = (dec, a0, seg[0], seg[1], ber)
    return meilleur


def aligner(A, B, min_s=8.0, seuil=0.30):
    """Segment commun le plus long entre deux empreintes (fp, db, valide) à 20 trames/s.
    A est pris à 10 trames/s, B sur ses deux phases (décalage de 0,05 s) : la meilleure phase gagne.
    -> dict {a0, a1, b0, b1 (secondes relatives au début de chaque fenêtre), ber, duree} ou None."""
    fa, va = A[0][::2], A[2][::2]
    res = None
    for ph in (0, 1):
        m = _aligner(fa, va, B[0][ph::2], B[2][ph::2], min_s, seuil)
        if m and (res is None or (m[3] - m[2], -m[4]) > (res[0][3] - res[0][2], -res[0][4])):
            res = (m, ph)
    if not res:
        return None
    (dec, a0, s0, s1, ber), ph = res
    return {"a0": (a0 + s0) / FPS, "a1": (a0 + s1) / FPS, "b0": (a0 + s0 + dec) / FPS + ph / FPS_EMP, "b1": (a0 + s1 + dec) / FPS + ph / FPS_EMP,
            "ber": round(ber, 3), "duree": (s1 - s0) / FPS}


def affiner_silence(db, debut, fin, zone_debut=0.0):
    """Bornes calées sur un silence proche : début reculé (<= 2 s) et fin avancée (<= 2,5 s) jusqu'au creux d'énergie le plus net."""
    def creux(t0, t1):
        i0, i1 = int(max(0, (t0 - zone_debut) * FPS_EMP)), int(min(len(db), (t1 - zone_debut) * FPS_EMP))
        if i1 - i0 < 3:
            return None
        seg = db[i0:i1].astype(float)
        j = int(np.argmin(seg))
        return (zone_debut + (i0 + j) / FPS_EMP) if seg[j] < 45 or seg[j] < np.median(db) - 25 else None
    d = creux(debut - 2.0, debut + 0.3)
    f = creux(fin - 0.3, fin + 2.5)
    return (d if d is not None else debut), (f if f is not None else fin)


def consensus(candidats, tol=2.5):
    """candidats : liste de (debut, fin, ber) pour UN épisode (un par voisin).
    -> (debut, fin, nb_accords, ber_moyen) du groupe le plus soutenu, ou None."""
    if not candidats:
        return None
    best = None
    for c in candidats:
        grp = [x for x in candidats if abs(x[0] - c[0]) <= tol and abs(x[1] - c[1]) <= tol * 2]
        if best is None or len(grp) > len(best) or (len(grp) == len(best) and sum(x[1] - x[0] for x in grp) > sum(x[1] - x[0] for x in best)):
            best = grp
    deb = float(np.median([x[0] for x in best]))
    fin = float(np.median([x[1] for x in best]))
    return deb, fin, len(best), float(np.mean([x[2] for x in best]))


def confiance_audio(nb_accords, nb_voisins, ber, duree, typ):
    c = 0.45 + 0.17 * min(nb_accords, 3)
    if nb_voisins >= 2 and nb_accords == 1:
        c -= 0.15                                      # un seul voisin sur plusieurs : douteux
    c -= max(0.0, ber - 0.18) * 1.5
    if typ == "intro" and not (10 <= duree <= 150):
        c -= 0.25
    if typ == "generique_fin" and duree < 12:
        c -= 0.2
    return round(max(0.0, min(0.97, c)), 2)


# ---------------------------------------------------------------- 3. générique de fin à l'image
def classer_image(im):
    """-> 'carton' (fond sombre + texte plus clair), 'noir', ou 'scene'. Seuils relatifs : les remux HDR non tonemappés ont un texte à 100-140/255 seulement."""
    im = im.astype(np.int16)
    if (im < 30).mean() < 0.75:          # texte dense (générique en colonnes) accepté tant que 75 % des pixels restent sombres
        return "scene"
    if np.percentile(im, 99.5) < 30:
        return "noir"
    if (im > 45).mean() >= 0.0015:
        return "carton"
    return "noir"


def generique_image(chemin_hote, duree, fenetre=900.0, pas=6.0):
    """Début du générique de fin d'après l'image. -> (dict ou None, octets lus, détail)."""
    if duree < 300:
        return None, 0, {"raison": "trop court"}
    t0 = max(duree * 0.6, duree - fenetre)
    instants = list(np.arange(t0, duree - 1.0, pas))
    ims, ok, octets = images(chemin_hote, instants)
    classes = [classer_image(im) if o else "?" for im, o in zip(ims, ok)]
    n = len(classes)
    sombre = [c in ("carton", "noir", "?") for c in classes]
    # début du générique = première image sombre à partir de laquelle au moins 70 % des images restantes sont sombres (cartons et noirs ;
    # tolère une scène post-générique ou à mi-générique), sur au moins 90 s et avec au moins 4 cartons de texte
    meilleur = None
    for i in range(n - 2):
        if not (sombre[i] and sombre[i + 1]):
            continue
        reste = sombre[i:]
        if (n - i) * pas >= 90 and sum(reste) / len(reste) >= 0.7 and sum(1 for c in classes[i:] if c == "carton") >= 4:
            meilleur = i
            break
    # variante sans texte lisible (générique très fin) : longue suite sombre seule, 150 s au moins, jusqu'à la fin
    if meilleur is None:
        for i in range(n - 2):
            if sombre[i] and sombre[i + 1] and (n - i) * pas >= 150 and sum(sombre[i:]) / (n - i) >= 0.85:
                meilleur = i
                break
    detail = {"classes": "".join({"carton": "C", "noir": "N", "scene": "s", "?": "?"}[c] for c in classes), "t0": round(t0, 1), "pas": pas}
    if meilleur is None:
        return None, octets, detail
    i = meilleur
    cart = sum(1 for c in classes[i:] if c == "carton")
    t_deb = instants[i]
    # affinage : une image par seconde sur les pas précédant la première image sombre
    fins = [t_deb - pas + k for k in range(1, int(pas))]
    ims2, ok2, oct2 = images(chemin_hote, fins, precis=True)
    octets += oct2
    for t, im, o in zip(fins, ims2, ok2):
        if o and classer_image(im) in ("carton", "noir"):
            t_deb = t
            break
    # scène à mi-générique ou post-générique : au moins 2 images « scène » consécutives plus d'une minute après le début du défilement
    # (3 images « scène » de suite, soit 18 s au moins, et pas dans les 20 dernières secondes : logo du studio exclu)
    post_i = next((q for q in range(i + 10, n - 2) if classes[q] == classes[q + 1] == classes[q + 2] == "scene"
                   and instants[q] < duree - 20), None)
    dernier_sombre = max(q for q in range(i, n) if sombre[q])
    t_fin_gen = min(duree, instants[dernier_sombre] + pas)
    if t_fin_gen > duree - 2 * pas:
        t_fin_gen = duree
    longueur = t_fin_gen - t_deb
    conf = 0.55 + min(0.3, cart / 40.0)
    if cart < 8:
        conf -= 0.1
    if longueur < 60:
        conf -= 0.2
    detail.update({"cartons": cart, "fin_defilement": round(t_fin_gen, 1)})
    return {"debut": round(t_deb, 1), "fin": round(t_fin_gen, 1), "confiance": round(max(0, min(0.9, conf)), 2),
            "source": "image", "post_generique": post_i is not None,
            "post_debut": round(instants[post_i], 1) if post_i is not None else None}, octets, detail


# ---------------------------------------------------------------- 4. scène cachée (lot A, 30/12/2026)
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), commit 95dacb0 (version 4.4.0), fichier d'origine
# plugin.video.moonlight/resources/lib/lum/scenes.py (constantes, best, groups, sane, guess, logique de plan), adapté pour Stack-Media :
# calcul sur la station, de nuit, d'après l'index des sous-titres (mkv_index.py) ; décision avec une confiance et un seuil, et deux
# témoins possibles (mots-clés TMDb, ou images « scène » après le défilement relevées par generique_image) au lieu du seul TMDb.
SCENE_ENOUGH = 150                      # répliques : en dessous, c'est une piste partielle
SCENE_TAIL = 25                         # dernières secondes : signature du traducteur
SCENE_NEAR, SCENE_APART = 45, 60        # secondes : même échange, puis scène différente
SCENE_LEAD = 12                         # on arrive un peu avant la première réplique
SCENE_SEUIL = 0.80                      # bouton « Aller à la scène » seulement au-dessus (exigence de la session box, 30/12)
SCENE_MOTS = {"aftercreditsstinger", "duringcreditsstinger"}


def cues(chemin_hote):
    """Heures des répliques de chaque piste de sous-titres (index Matroska seulement). -> (pistes, octets lus)."""
    out, meta = _docker(["cues", vers_conteneur(chemin_hote)], 120)
    try:
        pistes = json.loads(out.decode("utf-8", "replace") or "[]")
    except ValueError:
        pistes = []
    if meta.get("code") not in (0, None):
        raise LectureErreur("index illisible : %s" % str(meta.get("erreur", ""))[:150])
    return (pistes if isinstance(pistes, list) else []), int(meta.get("octets") or 0)


def _court(code):
    c = (code or "").lower()[:3]
    return {"fre": "fr", "fra": "fr", "fr": "fr", "eng": "en", "en": "en"}.get(c, c[:2] if len(c) == 2 else "")


def best(rows):
    """Piste qui dit le mieux quand on parle : complète, sans les chansons décrites pour les malentendants, en français de préférence."""
    rows = [r for r in rows or [] if isinstance(r, dict) and not r.get("forced") and len(r.get("at") or []) >= SCENE_ENOUGH]
    return min(rows, key=lambda r: (bool(r.get("deaf")), {"fr": 0, "en": 1}.get(_court(r.get("lang")), 2)), default=None)


def groups(at, start, total):
    """(vrai début du générique, [(première réplique, dernière, nombre)]). La fin du dialogue déborde souvent sur l'heure annoncée."""
    rest, end = [t for t in at if start < t < total - SCENE_TAIL], start
    while rest and rest[0] - end <= SCENE_NEAR:
        end = rest.pop(0)
    out = []
    for t in rest:
        if out and t - out[-1][1] <= SCENE_APART:
            out[-1][1] = t
            out[-1][2] += 1
        else:
            out.append([t, t, 1])
    return end, [tuple(g) for g in out if g[2] > 1]


def sane(found, total):
    """Trop de paroles après le « générique » : l'heure annoncée ne vaut pas pour cette version du film."""
    return sum(n for _, _, n in found) <= 160 and all(b - a <= 420 for a, b, _ in found)


def guess(at, total):
    """Début probable du générique quand personne ne l'a noté : le premier long silence des quinze dernières minutes."""
    late = [t for t in at if t < total - SCENE_TAIL]
    for a, b in zip(late, late[1:] + [total]):
        if a > max(total * .8, total - 900) and b - a >= 100:
            return a + 40                        # une dernière scène muette n'est pas coupée
    return 0


def decision_scene(at, deaf, generique, total, tmdb_dit=None):
    """Ce qu'on sait d'une scène après le générique d'un FILM.
    at : heures des répliques de la meilleure piste (best) ; deaf : piste pour malentendants ; generique : repère generique_fin (dict ou None,
    déjà calculé : chapitres ou image) ; tmdb_dit : True / False / None (mots-clés TMDb, None = question pas posée).
    -> {"scene": "oui" | "non" | "", "scenes": [{"debut", "fin"}], "confiance": 0..1, "sure": bool}
    « scenes » n'est rempli que si la confiance atteint SCENE_SEUIL (bouton) ; sinon la mention seule (scene = oui / non), ou rien."""
    g = generique if isinstance(generique, dict) else {}
    try:
        said = float(g.get("debut") or 0)
    except (TypeError, ValueError):
        said = 0.0
    if not (total * .6 < said < total - 20):
        said = 0.0
    at = sorted(float(t) for t in at or [] if isinstance(t, (int, float)) and not isinstance(t, bool))
    start, found = groups(at, said, total) if said else (0, [])
    if said and not sane(found, total):
        said = 0.0                               # heure d'une autre version du film : on la devine
    if not said:
        start = guess(at, total)
        found = groups(at, start, total)[1] if start else []
    out = {"scene": "", "scenes": [], "confiance": 0.0, "sure": bool(said and at)}
    if not start:
        return out
    image_dit = bool(g.get("post_generique")) if "post_generique" in g else None
    if found and sane(found, total):
        c = 0.55 if out["sure"] else 0.45          # paroles après un générique sûr (chapitres ou image), ou deviné
        if tmdb_dit:
            c += 0.35                            # TMDb le dit
        elif image_dit:
            c += 0.25                            # les images reviennent après le défilement : deuxième témoin indépendant
        if tmdb_dit is False:
            c -= 0.25
        if deaf:
            c -= 0.1                             # piste pour malentendants : une chanson décrite ressemble à une réplique
        out["confiance"] = round(max(0.0, min(0.95, c)), 2)
        if out["confiance"] >= 0.6 or tmdb_dit:
            out["scene"] = "oui"
        if out["confiance"] >= SCENE_SEUIL:
            prev, sc = start + 4, []
            for a, b, _ in found:
                sc.append({"debut": round(max(prev, a - SCENE_LEAD), 1), "fin": round(b, 1)})
                prev = b + 8
            out["scenes"] = sc
    elif tmdb_dit:
        out.update(scene="oui", confiance=0.7)   # scène muette : annoncée, sans heure
    elif tmdb_dit is False and at and said and not deaf and not image_dit:
        out.update(scene="non", confiance=0.8)
    return out


def mots_scene(mots):
    """Mots-clés TMDb (liste de {"name"}) -> True si une scène est signalée, False sinon, None si la réponse est illisible."""
    if not isinstance(mots, list):
        return None
    return bool(SCENE_MOTS & {str((k or {}).get("name") or "").replace(" ", "").lower() for k in mots if isinstance(k, dict)})


# ---------------------------------------------------------------- 5. TheIntroDB, source de secours (lot G, 30/12/2026)
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), commit 95dacb0 (version 4.4.0), fichier d'origine
# plugin.video.moonlight/resources/lib/lum/introdb.py (URL, KEEP, tidy, forme de la demande dans segments), adapté pour Stack-Media :
# sur la station, de nuit, éteint par défaut (REPERES_TIDB=1 exigé à chaque demande), confiance plus basse que l'empreinte, et seulement
# pour un type que ni les chapitres, ni l'empreinte, ni l'image n'ont donné de façon fiable. Aucune contribution n'est jamais envoyée.
TIDB_URL = "https://api.theintrodb.org/v2/media"
TIDB_GARDE_S = 10 * 86400               # cache : une demande par titre (film ou épisode) tous les 10 jours au plus
TIDB_DELAI_S = 8
TIDB_CONFIANCE = 0.65                   # au-dessus du seuil de publication (0,60), en dessous d'une empreinte sûre (0,79 à 0,97) et des chapitres (0,95)
TIDB_AGENT = "media-stack-reperes"      # en-tête User-Agent générique : ni nom, ni adresse, ni version de la pile


class TidbRefus(Exception):
    """Demande refusée avant tout envoi (interrupteur éteint ou identifiant invalide)."""


def tidb_actif(env=None):
    """Interrupteur : vrai seulement si REPERES_TIDB vaut exactement « 1 ». Absente, vide, « 0 » ou autre : éteint."""
    return (os.environ if env is None else env).get("REPERES_TIDB") == "1"


def tidb_tidy(d):
    """{'intro': [(début, fin)], 'recap': […], 'credits': [(début, None ou fin)]} en secondes."""
    out = {}
    for k in ("intro", "recap", "credits"):
        rows = []
        for x in d.get(k) or [] if isinstance(d, dict) else []:
            if not isinstance(x, dict):
                continue
            s, e = x.get("start_ms"), x.get("end_ms")
            if not isinstance(s, (int, float, type(None))) or isinstance(s, bool):
                continue
            s, e = (s or 0) / 1000, e / 1000 if isinstance(e, (int, float)) and not isinstance(e, bool) else None
            if k == "credits" and s or k != "credits" and e and e - s >= 5:
                rows.append((s, e))
        out[k] = rows
    return out


def tidb_demande(tmdb, saison=None, episode=None):
    """Paramètres EXACTS envoyés : {tmdb_id} pour un film, {tmdb_id, season, episode} pour un épisode. None si rien ne doit partir
    (identifiant absent, épisode spécial ou sans numéro)."""
    if not isinstance(tmdb, int) or isinstance(tmdb, bool) or tmdb <= 0:
        return None
    if saison is None and episode is None:
        return {"tmdb_id": tmdb}
    if not isinstance(saison, int) or not isinstance(episode, int) or saison <= 0 or episode <= 0:
        return None
    return {"tmdb_id": tmdb, "season": saison, "episode": episode}


def tidb_lire(params, url=None, ouvrir=None, env=None):
    """UNE demande GET à TheIntroDB. -> dict (réponse), {} (404 : personne ne l'a noté), None (réseau, réponse illisible).
    Lève TidbRefus SANS RIEN ENVOYER si l'interrupteur REPERES_TIDB n'est pas exactement « 1 » ou si params n'a pas la forme permise.
    Ce qui part : l'URL avec tmdb_id (+ season et episode), les en-têtes User-Agent générique et Accept ; l'adresse IP de la station.
    Ni clé, ni compte, ni nom de fichier, ni profil ; aucune contribution (aucun POST)."""
    if not tidb_actif(env):
        raise TidbRefus("REPERES_TIDB absente ou différente de 1 : aucune demande à TheIntroDB")
    if not isinstance(params, dict) or set(params) not in ({"tmdb_id"}, {"tmdb_id", "season", "episode"}) or \
            not all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in params.values()):
        raise TidbRefus("paramètres non permis")
    import urllib.error, urllib.parse, urllib.request
    req = urllib.request.Request((url or TIDB_URL) + "?" + urllib.parse.urlencode(params), method="GET",
                                 headers={"User-Agent": TIDB_AGENT, "Accept": "application/json"})
    try:
        with (ouvrir or urllib.request.urlopen)(req, timeout=TIDB_DELAI_S) as r:
            d = json.loads(r.read(1 << 20).decode("utf-8", "replace") or "{}")
            return d if isinstance(d, dict) else None
    except urllib.error.HTTPError as e:
        return {} if e.code == 404 else None
    except (OSError, ValueError):
        return None


def tidb_reperes(d, duree, genre):
    """Réponse de TheIntroDB -> {type: {debut, fin, confiance, source: "tidb"}} plausibles pour ce fichier (durée connue)."""
    t = tidb_tidy(d)
    out = {}
    if not duree or duree < 120:
        return out
    for k, typ in (("intro", "intro"), ("recap", "recap"), ("credits", "generique_fin")):
        if genre == "film" and typ != "generique_fin":
            continue                                   # films : seul le générique de fin sert
        for s, e in t.get(k) or []:
            fin = duree if e is None or e <= 0 else e
            if typ == "generique_fin":
                ok = duree * 0.5 < s < duree - 10 and s < fin <= duree + 5
            else:
                ok = 0 <= s < fin <= duree * 0.5
            if ok:
                out[typ] = {"debut": round(s, 2), "fin": round(min(fin, duree), 2), "confiance": TIDB_CONFIANCE, "source": "tidb",
                            "detail": {"tidb": True}}
                if typ == "generique_fin":
                    out[typ]["post_generique"] = False
                break
    return out


def tidb_completer(res, secours, seuil):
    """Ajoute à res (repères des sources de la station) ceux de TheIntroDB, SEULEMENT pour un type absent ou resté sous le seuil :
    TheIntroDB ne passe jamais devant les chapitres, l'empreinte ou l'image quand elles sont fiables. -> types ajoutés."""
    ajout = []
    for typ, r in (secours or {}).items():
        x = res.get(typ)
        if x is None or (x.get("confiance") or 0) < seuil:
            res[typ] = r
            ajout.append(typ)
    return ajout
