#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""st-suspects.py (srt-suspects-20261228) : diagnostic, fichier par fichier, des sous-titres français externes que st-couverture.py
signale « dépasse la vidéo » ou « tronqué », et correction des SEULS cas sûrs.

Catégories (classer(), pure) :
  cadence        (a) fait pour une autre cadence d'image (25 contre 23,976 i/s : durées dans un rapport de 1,0427) ; CORRIGÉ
  decalage       (b) décalage constant sur tout le fichier ; CORRIGÉ
  autre-version  (c) autre montage (paliers = coupes, version longue, vidéo plus courte que le sous-titre) ; signalé seulement
  tronque        (d) s'arrête avant la moitié de la vidéo ; signalé seulement
  faux-positif   (e) bien calé sur la parole : seules quelques lignes finales (crédits) dépassent, ou la durée annoncée par
                     Radarr / Sonarr était fausse ; rien à faire
  indetermine    parole pas assez nette pour trancher (musique, doublage) ; à relire à la main
  non-mesurable  vidéo absente, lien ou débrideur, moins de 60 répliques, vidéo de moins de 10 min
Un cas n'est « sûr » que si la version corrigée, d'un seul tenant (aucun palier), est mesurée nette et bonne sur 10 extraits de la
parole, fin comprise (accepte() de st-calage.py), ET ne dépasse plus la vidéo. Sinon il est signalé, jamais corrigé.
Les cas (c) et (d) pourraient être rendus à Bazarr pour une nouvelle recherche de SOUS-TITRES (pas de vidéo) : non fait ici, exprès.

Mesure et écriture : celles de st-calage.py (énergie de la bande vocale, cadence, calage, remplacement, retour), chargé comme module
et jamais recopié. Une seule lecture de la piste audio par fichier, en priorité basse, dans le conteneur Bazarr (lecture seule).
Rien pendant une lecture sur la box. Seuls les horodatages changent, jamais le texte. Les .fr.srt vidés exprès (français gravé dans
l'image, 35 octets) ne sont ni mesurés, ni listés, ni touchés. Bazarr : GET seulement (chemin des fichiers signalés).

usage : python3 -I st-suspects.py [--simuler] [--n N] [--refaire] [--fichier X.srt]... [--rapport F.md]
            mesure et classe (mode par défaut) ; n'écrit que l'état des mesures, et le rapport demandé
        python3 -I st-suspects.py --appliquer --limite N [--n N] [--fichier X.srt]...
            corrige au plus N cas sûrs (cadence, décalage), après copie de l'original ; --limite est obligatoire
        python3 -I st-suspects.py --retour [MOTIF | --lot ID]     remet les originaux (tous, un titre, ou un passage) ; un fichier
            remis est noté « remis » dans l'état et n'est plus ni mesuré ni corrigé tant qu'il n'a pas changé, sauf --refaire
        python3 -I st-suspects.py --etat [--rapport F.md]         compteurs d'après l'état, sans rien mesurer
Liste de départ : /var/lib/media-st-couverture/couverture.json (st-couverture.py, 07:15 : à 06:40 c'est donc le rapport de la veille). État, journal et originaux :
/var/lib/media-st-suspects (ST_SUSPECTS_ETAT)."""
import importlib.util, os, subprocess, sys, time

import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)


def _charge(nom, fic):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(ICI, fic))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


DOSSIER = os.environ.get("ST_SUSPECTS_ETAT", "/var/lib/media-st-suspects")
ETAT = DOSSIER + "/etat.json"
sc = _charge("st_calage_suspects", "st-calage.py")       # exemplaire privé : son état, son journal et ses originaux sont ceux d'ici
sc.DOSSIER, sc.ETAT, sc.JOURNAL = DOSSIER, ETAT, DOSSIER + "/journal.json"
cv = _charge("st_couverture_suspects", "st-couverture.py")
st = cv.st

LARGE = float(sc.DERIVE_MAX)       # décalage constant cherché jusqu'à +/- 150 s (st-calage, sur les arrivées récentes : -15 à +22 s)
RESTE_MAX = 3                      # répliques tolérées après la fin de la vidéo (ligne de crédits du traducteur)
SURES = ("cadence", "decalage")
CATEGORIES = ("cadence", "decalage", "autre-version", "tronque", "faux-positif", "indetermine", "non-mesurable")
LIBELLES = {"cadence": "(a) cadence d'image erronée : corrigeable", "decalage": "(b) décalage constant : corrigeable",
            "autre-version": "(c) autre version ou autre montage : signalé", "tronque": "(d) tronqué : signalé",
            "faux-positif": "(e) faux positif : rien à faire", "indetermine": "indéterminé : à relire à la main",
            "non-mesurable": "non mesurable"}


# ------------------------------------------------------------------------------------------------ classement (pur)
def classer(f):
    """Faits mesurés -> (catégorie, détail). Seuls « cadence » et « decalage » sont corrigés."""
    if f.get("raison"):
        return "non-mesurable", f["raison"]
    d, fin, v, c = f["duree"], f["fin"], f.get("verdict"), f.get("correction") or {}
    if fin < d * cv.TRONQUE:
        return "tronque", "dernière réplique à %d min sur %d%s" % (fin // 60, d // 60, " ; la partie présente est bien calée" if v == "BON" else "")
    if fin <= d + cv.DEPASSE_S:
        return "faux-positif", "ne dépasse pas la vidéo (fin à %d s pour %d s mesurées) : la durée annoncée était fausse" % (fin, d)
    if v == "BON":
        if f.get("apres_fin", 0) <= RESTE_MAX:
            return "faux-positif", "bien calé sur la parole ; %d ligne(s) finale(s) après la fin, jusqu'à %d s" % (f.get("apres_fin", 0), fin - d)
        return "autre-version", "bien calé, mais %d répliques tombent après la fin : vidéo plus courte que le sous-titre" % f["apres_fin"]
    cadence = c.get("x", 1.) != 1.
    quoi = ("cadence x %.4f, puis %+.1f s" % (c["x"], c["decalage"])) if cadence else "décalage constant de %+.1f s" % c.get("decalage", 0)
    if c.get("accepte") and c.get("paliers") == 1:
        if c.get("reste", 0) > RESTE_MAX:
            return "autre-version", "%s vérifié sur la parole, mais %d répliques restent après la fin de la vidéo" % (quoi, c["reste"])
        if not cadence and abs(c["decalage"]) <= sc.MAUVAIS:
            return "faux-positif", "calé à %.1f s près sur la parole ; %d ligne(s) finale(s) après la fin, jusqu'à %d s" % (abs(c["decalage"]), c.get("reste", 0), c["fin"] - d)
        return ("cadence" if cadence else "decalage"), "%s ; vérifié sur la parole (%d extraits nets et bons sur %d), fin à %+d s de celle de la vidéo%s" % (
            quoi, c.get("extraits_bons", 0), c.get("extraits", 0), c["fin"] - d,
            (" ; %d réplique(s) d'avant le début de la vidéo (résumé absent) ramenées à zéro" % c["avant"]) if c.get("avant") else "")
    if c.get("accepte"):
        return "autre-version", "autre montage, recalable : %s%d paliers vérifiés sur la parole (%s) ; non appliqué" % (
            ("cadence x %.4f et " % c["x"]) if cadence else "", c["paliers"], c.get("texte", ""))
    if v == "DECALE" or f.get("cadence"):
        return "autre-version", "décalé de façon variable%s, aucun calage net" % (" (cadence x %.4f vue)" % f["cadence"][0] if f.get("cadence") else "")
    x = [x for x in sc.CADENCES if abs(x - 1) > .01 and -max(90, d * .03) <= fin * x - d <= cv.DEPASSE_S]
    return "indetermine", f.get("note") or "parole pas assez nette pour mesurer le calage%s" % (
        (" ; durées dans un rapport de %.4f, compatible avec une cadence x %.4f (non vérifié)" % (fin / d, x[0])) if x else "")


# ------------------------------------------------------------------------------------------------ mesure (fonctions de st-calage)
def bouts(mes):
    """En plus de accepte() : au moins un extrait net et bon dans le premier tiers ET dans le dernier tiers. Les extraits ne voient pas
    un écart de plus de 40 s : sans cela, un sous-titre juste au début puis décalé d'une minute (scène ajoutée) passerait pour calé."""
    bon = [net and abs(x) <= sc.BON for x, net in mes]
    k = max(1, len(bon) // 3)
    return any(bon[:k]) and any(bon[-k:])


def examiner(srt):
    """-> (faits, octets corrigés ou None), ou None pour un .srt vidé exprès. Les octets ne sont rendus que pour un cas sûr."""
    if os.path.getsize(srt) <= cv.VIDE_OCTETS:
        return None
    v = sc.video_de(srt)
    if not v or not sc.local(v) or not sc.local(srt):
        return {"raison": "vidéo absente, lien ou débrideur"}, None
    b, ts = sc.lire(srt)
    if len(ts) < sc.REPLIQUES_MIN:
        return {"raison": "%d répliques" % len(ts)}, None
    d = sc.duree(v)
    if d < 600:
        return {"raison": "durée inconnue ou courte"}, None
    f = {"repliques": len(ts), "duree": round(d, 1), "fin": round(max(z for _, z in ts), 1), "apres_fin": int(sum(a > d for a, _ in ts))}
    if f["fin"] <= d + cv.DEPASSE_S and f["fin"] >= d * cv.TRONQUE:
        return f, None                                   # la vraie durée ne confirme pas le défaut : aucune lecture de l'audio

    cale = [None]                                        # horodatages de la version retenue

    def bilan(n, o, accepte, texte, x=1., d0=0., ap=()):
        cale[0] = n
        f["correction"] = {"extraits_bons": sum(1 for m, net in ap if net and abs(m) <= sc.BON), "extraits": len(ap),
                           "accepte": bool(accepte), "paliers": 1 + int(sum(abs(o[i] - o[i - 1]) > .05 for i in range(1, len(o)))), "texte": texte,
                           "x": round(x, 4), "decalage": round(float(o[0] + d0), 1), "fin": round(float(max(z for _, z in n)), 1),
                           "reste": int(sum(a > d for a, _ in n)), "avant": int(sum(z <= 0 for _, z in n))}
        return f["correction"]["accepte"]

    if os.path.getsize(v) * 8 / d > sc.DEBIT_MAX:        # remux : sous-titres intégrés (st-calage.examiner_lourd), décalage constant seulement
        r = sc.examiner_lourd(v, d, b, ts)
        f["mesures"], f["verdict"] = r.get("mesures"), r["etat"] if r["etat"] != "ECARTE" else "INDECIS"
        if r["etat"] == "ECARTE":
            f["note"] = r.get("raison")
        elif r["etat"] == "DECALE":
            o = np.full(len(ts), float(np.median(r["mesures"])))
            bilan(sc.decaler(ts, o), o, r.get("accepte"), r.get("paliers", ""))
    else:
        e = sc.energie(v, 0, d)
        if len(e) < 6000:
            raise OSError("piste audio illisible")

        def extraits(n, points):
            return [sc.mesurer(e[int(d * x) * 10:(int(d * x) + sc.EXTRAIT) * 10], int(d * x), n) for x in points]
        f["mesures"] = extraits(ts, sorted(sc.POINTS + sc.POINTS_FIN))
        f["verdict"] = sc.verdict(f["mesures"])
        if f["verdict"] == "BON" and not bouts(f["mesures"]) and f["fin"] >= d * cv.TRONQUE:
            f["verdict"] = "INDECIS"                     # « bon » sans preuve au début ET à la fin : pas assez pour conclure
        if f["verdict"] == "BON" or f["fin"] < d * cv.TRONQUE:
            return f, None
        # Hypothèses (rapport de cadence, décalage de départ, bornes du décalage cherché). La cadence trouvée par st-calage d'abord ; sinon
        # aucune cadence, puis celles qui ramènent la fin du sous-titre dans la vidéo (la détection de st-calage ne voit pas une cadence
        # mêlée de coupes, ni une parole doublée). Une hypothèse n'est retenue que si la version calée passe accepte(), comme st-calage.
        cad = sc.cadence_probable(e, ts)
        if cad:
            f["cadence"] = [round(cad[0], 4), round(cad[1], 1)]
            hyp = [(cad[0], cad[1], (-6., 6.), (-6., 6.))]
        else:
            hyp = [(1., 0., (-LARGE, LARGE), ())] + [(x, 0., (-LARGE, LARGE), (-LARGE, LARGE)) for x in sc.CADENCES
                                                    if x != 1. and d * .8 <= f["fin"] * x <= d + cv.DEPASSE_S]
        # d'abord d'un seul tenant (changer de décalage est interdit), puis avec paliers : pour dire « autre montage », jamais pour corriger
        for cout in (1e12,) + tuple(sc.COUTS):
            for x, d0, large, etroit in hyp:
                base = [(a * x + d0, z * x + d0) for a, z in ts]
                o = sc.caler(base, e, *(large if cout > 1e9 else etroit), cout=cout)
                n = sc.decaler(base, o)
                ap = extraits(n, sc.POINTS_FIN)
                if bilan(n, o, sc.accepte(ap) and bouts(ap) and sc.paliers_confirmes(e, n, o), sc.paliers(base, o), x, d0, ap):
                    break
            else:
                continue
            break
        else:
            f["correction"] = {"accepte": False}
    if classer(f)[0] not in SURES:
        return f, None
    return f, sc.reecrire(b, cale[0])


# ------------------------------------------------------------------------------------------------ liste de départ
def suspects(rap=None, bz=None):
    """Chemins (hôte) des .fr.srt signalés par st-couverture. Bazarr en GET seulement ; vidés exprès et fichiers disparus écartés."""
    rap = rap if rap is not None else cv.lire_json(cv.DOSSIER + "/couverture.json", {}) or {}
    lignes = [l for l in rap.get("lignes") or [] if l.get("defauts")]
    if not lignes:
        return []
    bz = bz or st.Bazarr()
    fiches = {}
    for g, chemin, param, ident in (("m", "/api/movies", "radarrid[]", "radarrId"), ("e", "/api/episodes", "episodeid[]", "sonarrEpisodeId")):
        ids = sorted({int(l["cle"][1:]) for l in lignes if l["cle"][:1] == g})
        for i in range(0, len(ids), 40):
            for x in (bz.get(chemin, {param: ids[i:i + 40]}) or {}).get("data") or []:
                fiches["%s%d" % (g, x[ident])] = x
    out = []
    for l in lignes:
        noms = {n for n, _ in l["defauts"]}
        for s in (fiches.get(l["cle"]) or {}).get("subtitles") or []:
            p = st.vers_hote(s.get("path") or "")
            try:
                if os.path.basename(p) in noms and p.lower().endswith(".srt") and os.path.getsize(p) > cv.VIDE_OCTETS and p not in out:
                    out.append(p)
            except OSError:
                pass
    return out


# ------------------------------------------------------------------------------------------------ rendu
def compter(etat):
    return {c: sum(1 for x in etat.values() if x.get("categorie") == c) for c in CATEGORIES}


def markdown(etat):
    c = compter(etat)
    L = ["## Compteurs (%d fichiers mesurés)" % len(etat), "", "| catégorie | fichiers | déjà corrigés |", "|---|---|---|"]
    L += ["| %s | %d | %d |" % (LIBELLES[k], c[k], sum(1 for x in etat.values() if x.get("categorie") == k and x.get("remplace"))) for k in CATEGORIES]
    for k in CATEGORIES:
        if c[k]:
            L += ["", "## %s : %d" % (LIBELLES[k], c[k]), ""]
            L += ["- %s : %s%s  \n  `%s`" % (sc.titre_court(p), x.get("detail", ""), " (corrigé)" if x.get("remplace") else " (remis à la main, laissé)" if x.get("remis") else "", os.path.basename(p))
                  for p, x in sorted(etat.items(), key=lambda kv: sc.titre_court(kv[0])) if x.get("categorie") == k]
    return "\n".join(L) + "\n"


def resume(etat):
    c = compter(etat)
    return " ; ".join("%s %d" % (k, c[k]) for k in CATEGORIES)


# ------------------------------------------------------------------------------------------------ passage
def passage(appliquer, limite, n, fichiers, refaire=False):
    etat, faits, remplaces, lot = sc.charger(ETAT, {}), 0, [], time.strftime("%Y%m%d-%H%M%S")
    laisses = 0
    libre = st.lecture_en_cours
    for srt in fichiers or suspects():
        if faits >= n or appliquer and len(remplaces) >= limite:
            break
        try:
            s = os.stat(srt)
        except OSError:
            continue
        if s.st_size <= cv.VIDE_OCTETS:
            continue                                     # vidé exprès : ni mesuré, ni listé
        cle, ancien = [s.st_size, int(s.st_mtime)], etat.get(srt) or {}
        if sc.remis_a_la_main(ancien, cle) and not refaire:      # contre-lecture-st-20261229 : un --retour n'est plus défait la nuit suivante
            laisses += 1
            print("%-14s %s : remis à la main, laissé (--refaire pour le remesurer)" % ("remis", os.path.basename(srt)), flush=True)
            continue
        if ancien.get("cle") == cle and not refaire and not (appliquer and ancien.get("categorie") in SURES and not ancien.get("remplace")):
            continue
        occupe, detail = libre()
        if occupe:
            print("arrêt : %s" % detail)
            break
        faits += 1
        try:
            r = examiner(srt)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print("%s : mesure impossible (%s)" % (os.path.basename(srt), str(e) or type(e).__name__))
            continue
        if r is None:
            continue
        f, contenu = r
        cat, detail = classer(f)
        x = dict(f, categorie=cat, detail=detail, cle=cle, quand=time.strftime("%Y-%m-%d %H:%M:%S"))
        suite = ""
        if contenu and cat in SURES:
            suite = " | serait corrigé"
            if appliquer:
                if os.stat(srt).st_mtime != s.st_mtime:
                    suite = " | changé pendant la mesure : laissé"
                else:
                    sc.remplacer(srt, contenu, lot)
                    s2 = os.stat(srt)
                    x.update(cle=[s2.st_size, int(s2.st_mtime)], remplace=True)
                    remplaces.append(srt)
                    suite = " | corrigé, original gardé"
        print("%-14s %s : %s%s" % (cat, os.path.basename(srt), detail, suite), flush=True)
        etat[srt] = x
        sc.sauver(ETAT, etat)
    if remplaces:
        print("lot %s : %d corrigé(s) ; retour : st-suspects.py --retour --lot %s" % (lot, len(remplaces), lot))
        print("message du matin : %s" % ("envoyé" if sc.annoncer(remplaces) else "NON envoyé"))
    print("%d mesuré(s) ce passage%s ; au total : %s" % (faits, (" ; %d remis à la main, laissé(s)" % laisses) if laisses else "", resume(etat)))
    return etat


def main(a):
    modes = [x for x in a if x in ("--simuler", "--appliquer", "--retour", "--etat")]
    if len(modes) > 1:
        print(__doc__.split("usage :")[1], file=sys.stderr)
        return 2
    mode = modes[0] if modes else "--simuler"

    def val(o, d):
        return max(1, int(a[a.index(o) + 1])) if o in a else d
    if mode == "--retour":
        if "--lot" in a:
            return sc.retour("", a[a.index("--lot") + 1])
        reste = [x for x in a if x != "--retour"]
        return sc.retour(reste[0] if reste else "")
    try:
        limite = int(a[a.index("--limite") + 1]) if "--limite" in a else 0
    except (ValueError, IndexError):
        limite = 0
    if mode == "--appliquer" and limite < 1:
        print("--appliquer exige --limite N (nombre de corrections au plus, 1 ou plus) ; rien n'est fait", file=sys.stderr)
        return 2
    if mode == "--etat":
        etat = sc.charger(ETAT, {})
        print(resume(etat))
    else:
        etat = passage(mode == "--appliquer", limite, val("--n", 10 ** 6), [a[i + 1] for i, x in enumerate(a) if x == "--fichier"],
                       "--refaire" in a)
    if "--rapport" in a:
        with open(a[a.index("--rapport") + 1], "w", encoding="utf-8") as fh:
            fh.write(markdown(etat))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
