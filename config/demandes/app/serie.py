# -*- coding: utf-8 -*-
"""serie : fiche d'une série, qualité par saison (pwa-suite-20261224, lot A ; maquette plan/maquettes-versions-20261225/fiche-serie.html).

Lecture seule, aucune requête vers un indexeur, la box ou la TV :
  - /data/qualite/series-releve.json (écrit par la station : une ligne par épisode, agrégat par saison, repères) ;
  - la liste des séries de Sonarr déjà en mémoire (dispo.titres_arr) pour passer du TMDb à la série du relevé ;
  - le journal de visionnage de la station (retro.evenements) pour l'épisode suivant quand la box ne le dit pas (pause, autre profil).
Routes : GET /w/serie/saisons?tmdb=N -> {ok, titre, saisons[], total{saisons, presents, diffuses}, suivant, releve} ;
  GET /w/serie/episodes?tmdb=N&saison=S -> {ok, tmdb, saison, episodes{"<e>": {ft[[terme, valeur, précision]], langues_connues}}, releve} (présents seulement).
  GET /w/serie/fr?tmdb=N&saison=S -> {ok, tmdb, saison, eps{"<e>": {t, d, i, r?, vu, p}}} (finitions du 26/12, lot 7 côté page) : titre français
      (repli : titre d'origine), durée en minutes, image locale de l'épisode, résumé SEULEMENT pour un épisode vu par ce profil (pas de
      divulgâchage), vu, avancement en % ; lecture de fonctions/fiches/serie-<tmdb>.json et de la donnée commune « vus » (vues.de).
Repères (un seul, en mots) : « Absente », « Incomplète », « En cours », « Mélangée », « En dessous du reste ». Saison 0 (spéciaux) ignorée.
Lot L2-fiche-serie (27/12) : un épisode que tu ne suis pas (« absent_non_suivi » du relevé) n'est plus un manque : bande « N », compté dans
« non_suivis », jamais dans « Incomplète » ni dans « Chercher les épisodes manquants »."""
import json, os, re, sys, threading, time

RELEVE = os.environ.get("SERIES_RELEVE", "/data/qualite/series-releve.json")
# vague 3, lot 3 (26/12) : format d'image d'origine des animés et dessins animés (règle de jmorin du 25/12 : « la vraie image 4:3 »).
# Lecture seule de ce que la station mesure (image-origine-etat.json : premier épisode de chaque saison) et source (animes-format-origine.json).
IMAGE_ETAT = os.environ.get("IMAGE_ORIGINE_ETAT", "/data/qualite/image-origine-etat.json")
FORMATS_ORIGINE = os.environ.get("ANIMES_FORMAT_ORIGINE", "/data/qualite/animes-format-origine.json")
_MEMO_IO = {}
CTX = {}
_MEMO = {"m": None, "d": None}
_VERROU = threading.Lock()

LANGUES = {"fre": "français", "fra": "français", "eng": "anglais", "jpn": "japonais", "spa": "espagnol", "ita": "italien", "ger": "allemand",
           "deu": "allemand", "kor": "coréen", "rus": "russe", "hin": "hindi", "dan": "danois", "swe": "suédois", "nor": "norvégien",
           "por": "portugais", "chi": "chinois", "zho": "chinois", "tam": "tamoul", "tel": "télougou", "nld": "néerlandais", "dut": "néerlandais"}
RANG = {"4K": 4, "1080p": 3, "720p": 2, "SD": 1}
SOURCES = {"WEB": "streaming (WEB)", "TV": "télévision", "DVD": "DVD", "Blu-ray": "Blu-ray recompressé", "Remux": "copie intégrale du disque (Remux)"}


def init(ctx):
    CTX.update(ctx or {})


def releve():
    """Relevé de la station, relu quand le fichier change ; absent ou illisible : None."""
    try:
        m = os.stat(RELEVE).st_mtime
    except OSError:
        return None
    with _VERROU:
        if _MEMO["m"] == m:
            return _MEMO["d"]
    try:
        with open(RELEVE, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or not isinstance(d.get("series"), dict):
            d = None
    except (OSError, ValueError):
        d = None
    with _VERROU:
        _MEMO.update(m=m, d=d)
    return d


# ---------------------------------------------------------------- textes [purs]
def image_txt(x):
    """« 480p TV » -> ('SD', 'télévision') ; « 2160p WEB Dolby Vision » -> ('4K · Dolby Vision', 'streaming (WEB)') ; None -> ('', '')."""
    s = str(x or "").strip()
    if not s:
        return "", ""
    m = re.match(r"(\d{3,4})p", s)
    h = int(m.group(1)) if m else 0   # 4K dès 1200 lignes : une image 4K large, sans ses bandes noires, fait 1608 à 1920 lignes (une 1080p n'en a jamais plus de 1088)
    res = "4K" if h >= 1200 else "1080p" if h >= 1000 else "720p" if h >= 700 else "SD" if h else ""
    if "Dolby Vision" in s:
        res += " · Dolby Vision"
    elif "HDR" in s:
        res += " · HDR"
    src = next((v for k, v in SOURCES.items() if re.search(r"\b%s\b" % re.escape(k), s)), "")
    return res.strip(" ·"), src


def palier(x):
    """Palier d'image en mots, pour comparer et regrouper (4K, 1080p, 720p, SD)."""
    return image_txt(x)[0].split(" · ")[0]


def son_txt(x):
    """« DD+ 5.1 » -> « Dolby Digital Plus 5.1 » ; « Autre 2 » -> « stéréo » ; « Sans perte 5.1 » -> « sans perte 5.1 »."""
    s = str(x or "").strip()
    if not s:
        return ""
    m = re.match(r"(.*?)\s*(\d(?:\.\d)?)$", s)
    nom, can = (m.group(1), m.group(2)) if m else (s, "")
    can_t = {"1": "mono", "2": "stéréo", "2.0": "stéréo"}.get(can, can)
    nom = {"DD+": "Dolby Digital Plus", "DD+ Atmos": "Dolby Digital Plus Atmos", "Autre": "", "Sans perte": "sans perte"}.get(nom, nom)
    return (nom + " " + can_t).strip() + (" · sans perte" if nom.startswith("TrueHD") else "")


def langues_txt(codes):
    """['eng', 'fre'] -> « français et VO (anglais) » ; ['fre'] -> « français seulement » ; [] -> « langue non étiquetée »."""
    c = [str(x) for x in (codes or []) if x]
    fr = any(x in ("fre", "fra") for x in c)
    vo = [LANGUES.get(x, x) for x in c if x not in ("fre", "fra")]
    vo = list(dict.fromkeys(vo))
    if fr and vo:
        return "français et VO (%s)" % ", ".join(vo[:2])
    if fr:
        return "français seulement"
    if vo:
        return "VO (%s), pas de français" % ", ".join(vo[:2])
    return "langue non étiquetée"


def plages(nums):
    """[1, 2, 3, 5, 7, 8] -> « 1 à 3, 5, 7 et 8 »."""
    n = sorted(set(int(x) for x in nums))
    morceaux, i = [], 0
    while i < len(n):
        j = i
        while j + 1 < len(n) and n[j + 1] == n[j] + 1:
            j += 1
        morceaux += [str(n[i])] if i == j else [str(n[i]), str(n[j])] if j == i + 1 else ["%d à %d" % (n[i], n[j])]
        i = j + 1
    if len(morceaux) > 1:
        return ", ".join(morceaux[:-1]) + " et " + morceaux[-1]
    return morceaux[0] if morceaux else ""


def go_txt(x):
    if x < 1:
        return "%d Mo" % max(1, round(x * 1000))
    return ("%.1f" % x).replace(".", ",").replace(",0", "") + " Go" if x < 1000 else ("%.2f" % (x / 1000)).replace(".", ",") + " To"


def ep_pluriel(n):
    return "%d épisode%s" % (n, "s" if n > 1 else "")


# ---------------------------------------------------------------- une saison [pure]
def saison(sa):
    """Agrégat du relevé -> carte de la page. Bande : H meilleure qualité de la saison, B en dessous, M pas chez toi (suivi), N pas suivi,
    A pas encore diffusé."""
    eps = sorted(sa.get("episodes") or [], key=lambda e: e.get("e") or 0)
    presents = [e for e in eps if e.get("etat") in ("au_niveau", "dessous")]
    meilleur = max((RANG.get(palier(e.get("image")), 0) for e in presents), default=0)
    bande = "".join("A" if e.get("etat") == "a_venir" else "N" if e.get("etat") == "absent_non_suivi" else "M" if str(e.get("etat", "")).startswith("absent") else
                    "B" if (e.get("etat") == "dessous" and not meilleur) or RANG.get(palier(e.get("image")), 0) < meilleur else "H" for e in eps)
    # L2 (27/12) : seuls les épisodes suivis et absents manquent ; ceux que tu ne suis pas sont comptés à part, sans repère ni recherche
    absents = [e["e"] for e in eps if str(e.get("etat", "")).startswith("absent") and e.get("etat") != "absent_non_suivi"]
    non_suivis = [e["e"] for e in eps if e.get("etat") == "absent_non_suivi"]
    a_venir = [e["e"] for e in eps if e.get("etat") == "a_venir"]
    diffuses = len(eps) - len(a_venir)
    n = int(sa.get("saison") or 0)
    out = {"n": n, "nb": len(eps), "diffuses": diffuses, "presents": len(presents), "manquants": len(absents), "a_venir": len(a_venir),
           "non_suivis": len(non_suivis), "bande": bande, "episodes_presents": [e["e"] for e in presents]}
    if not presents:
        out.update(repere="Absente" if diffuses else "À venir", absente=True,
                   l2="Pas dans ta médiathèque" if diffuses else "Pas encore diffusée",
                   demander=bool(diffuses))
        return out
    # qualité : palier par épisode présent
    par_palier = {}
    for e in presents:
        par_palier.setdefault(palier(e.get("image")) or "inconnue", []).append(e["e"])
    img, src = image_txt(sa.get("image"))
    son = son_txt(sa.get("son"))
    lg = langues_txt(sa.get("langues"))
    if len(par_palier) > 1:
        tri = sorted(par_palier.items(), key=lambda kv: -len(kv[1]))
        l2 = ", ".join("%s pour %d" % (p if p != "inconnue" else "qualité inconnue", len(v)) for p, v in tri) + (" · " + lg if lg else "")
        melange = ", ".join("épisode%s %s en %s" % ("s" if len(v) > 1 else "", plages(v), p if p != "inconnue" else "qualité inconnue")
                            for p, v in sorted(par_palier.items(), key=lambda kv: min(kv[1])))
        melange = melange[0].upper() + melange[1:] + "."
    else:
        l2 = " · ".join(x for x in (img or "qualité inconnue", son, lg) if x)
        melange = ""
    out["l2"] = l2
    # repère : un seul, par ordre de priorité
    rep, phrase = None, ""
    if absents:
        rep = "Incomplète"
        phrase = ("Manquent les épisodes %s." if len(absents) > 1 else "Manque l'épisode %s.") % plages(absents)
    elif a_venir:
        rep = "En cours"
        phrase = "Saison en cours de diffusion : %s pas encore diffusé%s." % (ep_pluriel(len(a_venir)), "s" if len(a_venir) > 1 else "")
    elif sa.get("repere") == "Mélangée" or melange:
        rep = "Mélangée"
        phrase = melange or "Qualité différente selon les épisodes."
    elif sa.get("repere") == "En dessous du reste":
        rep = "En dessous du reste"
        phrase = "Qualité en dessous des autres saisons de la série."
    if rep in ("Incomplète", "En cours") and melange:
        phrase += " " + melange
    out.update(repere=rep, phrase=phrase, chercher=len(absents) if absents else 0)
    out["rang_max"] = meilleur
    # fiche technique
    pire = image_txt(sa.get("image_pire"))[0] if sa.get("image_pire") and sa.get("image_pire") != sa.get("image") else ""
    taille = sum(float(e.get("taille_go") or 0) for e in presents)
    stfr = sa.get("st_fr")
    img_ft = img or "Qualité inconnue"
    if len(par_palier) > 1:
        img_ft = ", ".join("%s pour %d" % (p if p != "inconnue" else "inconnue", len(v)) for p, v in sorted(par_palier.items(), key=lambda kv: -RANG.get(kv[0], 0)))
        pire = ""
    ft = [["Image", img_ft, ("Le moins bon : %s · " % pire if pire else "") + (src[0].upper() + src[1:] if src else "")],
          ["Son", son[0].upper() + son[1:] if son else "Non relevé", "Piste principale" if son else ""],
          ["Langues", lg[0].upper() + lg[1:], ("Pas sur tous les épisodes : %s" % ", ".join(LANGUES.get(x, x) for x in sa["langues_partielles"]))
           if sa.get("langues_partielles") else ""]]
    if isinstance(stfr, int):
        ft.append(["Sous-titres", ("Français dans le fichier : %d sur %d" % (stfr, len(presents))) if stfr else "Pas de sous-titres français dans le fichier",
                   "Ceux posés à côté du fichier ne sont pas comptés"])
    if taille:
        ft.append(["Taille", go_txt(taille), "%s · %s par épisode" % (ep_pluriel(len(presents)), go_txt(taille / len(presents)))])
    out["ft"] = ft
    return out


def vue_releve(serie):
    """Série du relevé -> {saisons, total} (saison 0 ignorée)."""
    S = [saison(sa) for sa in sorted(serie.get("saisons") or [], key=lambda x: x.get("saison") or 0) if (sa.get("saison") or 0) > 0]
    haut = max((s.get("rang_max") or 0 for s in S), default=0)
    nom = {v: k for k, v in RANG.items()}
    for s in S:   # « En dessous du reste » : la meilleure qualité de la saison est sous la meilleure de la série (le relevé ne le dit pas toujours)
        if s.get("presents") and s.get("repere") is None and 0 < (s.get("rang_max") or 0) < haut:
            s.update(repere="En dessous du reste", phrase="Qualité en dessous des autres saisons : la meilleure est en %s." % nom[haut])
        elif s.get("repere") == "En dessous du reste" and haut:
            s["phrase"] = "Qualité en dessous des autres saisons : la meilleure est en %s." % nom[haut]
        tot = {"saisons": len(S), "chez_toi": sum(1 for s in S if s["presents"]), "presents": sum(s["presents"] for s in S),
           "diffuses": sum(s["diffuses"] for s in S), "non_suivis": sum(s.get("non_suivis") or 0 for s in S)}
    return {"saisons": S, "total": tot}


def suivant(S, vus):
    """[pur] S : saisons de vue_releve ; vus : liste de (s, e, termine) dans l'ordre du journal (le plus récent en dernier).
    -> {s, e, pret, entame} : l'épisode entamé, sinon celui d'après le dernier vu ; None si rien n'a été regardé."""
    if not vus:
        return None
    s, e, termine = vus[-1]
    if not termine:
        return {"s": s, "e": e, "entame": True, "pret": any(x["n"] == s and e in x["episodes_presents"] for x in S)}
    ordre = []
    for x in S:
        for i, c in enumerate(x["bande"]):
            ordre.append((x["n"], i + 1, c))
    apres = [t for t in ordre if (t[0], t[1]) > (s, e)]
    if not apres:
        return None
    t = apres[0]
    return {"s": t[0], "e": t[1], "entame": False, "pret": t[2] in "HB", "a_venir": t[2] == "A"}


# ---------------------------------------------------------------- format d'image d'origine (lot 3)
def _json_memo(chemin, index):
    """Fichier JSON relu quand il change, réduit par index(d) ; absent, abîmé ou de forme inattendue : {}."""
    try:
        m = os.stat(chemin).st_mtime
    except OSError:
        return {}
    with _VERROU:
        x = _MEMO_IO.get(chemin)
        if x and x[0] == m:
            return x[1]
    try:
        with open(chemin, encoding="utf-8") as f:
            d = index(json.load(f))
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        d = {}
    with _VERROU:
        _MEMO_IO[chemin] = (m, d)
    return d


def _index_mesures(d):
    """image-origine-etat.json -> {(sonarr_id, saison): {"e": épisode mesuré, "io": image_origine}}."""
    out = {}
    for f in d.get("fiches") or []:
        if isinstance(f, dict) and isinstance(f.get("image_origine"), dict) and all(isinstance(f.get(k), int) for k in ("sonarr_id", "saison", "episode")):
            out[(f["sonarr_id"], f["saison"])] = {"e": f["episode"], "io": f["image_origine"]}
    return out


def _index_formats(d):
    """animes-format-origine.json -> {sonarr_id: [plages valides]}."""
    out = {}
    for x in d.get("series") or []:
        if isinstance(x, dict) and isinstance(x.get("sonarr_id"), int):
            out[x["sonarr_id"]] = [p for p in x.get("plages") or [] if isinstance(p, dict) and isinstance(p.get("de"), int) and isinstance(p.get("a"), int)]
    return out


def mesures_origine():
    return _json_memo(IMAGE_ETAT, _index_mesures)


def formats_origine():
    return _json_memo(FORMATS_ORIGINE, _index_formats)


def bornes_absolues(saisons):
    """[pur] saisons du relevé -> {n: (premier, dernier)} en numéros absolus, en cumulant les épisodes des saisons 1, 2, 3…
    Une saison manquante dans la suite rend la numérotation incertaine : on s'arrête là."""
    out, k = {}, 0
    for i, sa in enumerate(sorted((x for x in saisons or [] if isinstance(x, dict) and (x.get("saison") or 0) > 0), key=lambda x: x["saison"])):
        nb = len(sa.get("episodes") or []) or int(sa.get("nb") or 0)
        if sa["saison"] != i + 1 or nb <= 0:
            break
        out[sa["saison"]] = (k + 1, k + nb)
        k += nb
    return out


FORMATS_CONNUS = ("4:3", "16:9")


def format_origine(mesure, plages, bornes=None, detail=False):
    """[pur] -> ligne de fiche technique ["Format", phrase, précision, source] ou None.
    mesure : {"e", "io"} de image-origine-etat.json (premier épisode de la saison) ; plages : celles de la série ; bornes : (premier, dernier) absolus.
    En mots, sans pastille ni bouton (aucune recherche proposée). Rien à dire pour une série toute en 16:9."""
    plages = plages or []
    a_43 = any(p.get("format") == "4:3" for p in plages) or bool(mesure and (mesure.get("io") or {}).get("origine") == "4:3")
    if not a_43:
        return None
    src = lambda p: str((p or {}).get("source") or "").strip()
    if bornes:
        d, f = bornes
        dans = sorted((p for p in plages if p["de"] <= f and p["a"] >= d and p.get("format") in FORMATS_CONNUS), key=lambda p: p["de"])
        if len({p["format"] for p in dans}) > 1:   # la saison change de format en cours de route
            p1 = dans[0]
            fin = min(p1["a"], f) - d + 1
            return ["Format", "À l'origine, %s puis %s" % (p1["format"], dans[-1]["format"]),
                    "Épisodes 1 à %d de la saison en %s, la suite en %s" % (fin, p1["format"], dans[-1]["format"]), src(p1)]
    io = (mesure or {}).get("io") or {}
    v, orig = io.get("verdict"), io.get("origine")
    if orig not in FORMATS_CONNUS:
        orig = None
        if bornes:
            dans = [p for p in plages if p["de"] <= bornes[1] and p["a"] >= bornes[0] and p.get("format") in FORMATS_CONNUS]
            orig = dans[0]["format"] if len({p["format"] for p in dans}) == 1 else None
    s = str(io.get("source") or "").strip()
    if v == "conforme" and orig:
        return ["Format", "Image au format d'origine (%s)" % orig, "", s]
    if v in ("recadree", "etiree", "bandes") and orig:
        quoi = {"recadree": "Image recadrée", "etiree": "Image étirée", "bandes": "Bandes noires ajoutées autour de l'image"}[v]
        return ["Format", "%s : l'original est en %s" % (quoi, orig), "", s]
    if not io and orig == "4:3" and not detail:   # saison pas encore mesurée : on dit seulement l'origine
        p = next((p for p in plages if bornes and p["de"] <= bornes[1] and p["a"] >= bornes[0]), None)
        return ["Format", "À l'origine en 4:3", "Pas encore mesuré sur tes fichiers", src(p)]
    if detail and v == "non etabli":
        return ["Format", "Format d'origine non établi", "", s]
    return None


def _avec_format(ft, ligne):
    """Insère la ligne « Format » juste après « Image »."""
    if not ligne:
        return ft
    i = next((k + 1 for k, r in enumerate(ft) if r and r[0] == "Image"), len(ft))
    return ft[:i] + [ligne] + ft[i:]


# ---------------------------------------------------------------- un épisode [pur]
def _maj(t):
    return t[:1].upper() + t[1:]


def fiche_episode(e):
    """Ligne du relevé -> {ft, langues_connues} pour le détail d'un épisode présent ; None sinon (absent, à venir, ligne illisible)."""
    if not isinstance(e, dict) or e.get("etat") not in ("au_niveau", "dessous"):
        return None
    codes = lambda k: [x for x in e[k] if isinstance(x, str) and x] if isinstance(e.get(k), list) else []
    img, src = image_txt(e.get("image"))
    ft = [["Image", img or "Qualité inconnue", " · ".join(x for x in (_maj(src), "En dessous du reste de la saison" if e["etat"] == "dessous" else "",
                                                                 "D'après le nom du fichier" if img and e.get("image_mesuree") is False else "") if x)]]
    son = son_txt(e.get("son"))
    if son:
        ft.append(["Son", _maj(son), ""])
    lg, ent = codes("langues"), codes("langues_entendues")
    vo = list(dict.fromkeys(LANGUES.get(x, x) for x in lg or ent if x not in ("fre", "fra")))
    ft.append(["Langues", _maj(langues_txt(lg or ent)), " · ".join(x for x in (
        "Aussi : " + ", ".join(vo[2:]) if len(vo) > 2 else "",
        "Vérifié à l'écoute : " + ", ".join(dict.fromkeys(LANGUES.get(x, x) for x in ent)) if ent else "") if x)])
    fr, ext = e.get("st_fr"), e.get("st_fr_externe")
    if isinstance(fr, bool) or ext is True:
        ft.append(["Sous-titres", "Français" if fr or ext else "Pas de sous-titres français", "Dans un fichier à part" if ext is True else "Dans le fichier" if fr else ""])
    t = e.get("taille_go")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0:
        ft.append(["Taille", go_txt(t), ""])
    return {"ft": ft, "langues_connues": bool(lg or ent)}


# ---------------------------------------------------------------- lecture
def _serie_du_releve(tmdb):
    L = sys.modules.get("series_tele")
    if L and L.est(tmdb):   # lot Télé (26/12) : série sans TMDb, relevé de la télé
        return L.pour_serie(tmdb)
    r = releve()
    if not r:
        return None, None
    d = CTX.get("dispo") or sys.modules.get("dispo")
    sonarr = None
    try:
        sonarr = next((x for x in d.titres_arr("tv") if x.get("tmdbId") == tmdb), None) if d else None
    except Exception:
        sonarr = None
    if not sonarr:
        return None, r
    s = r["series"].get(str(sonarr.get("id")))
    if not s:
        s = next((v for v in r["series"].values() if v.get("tvdb") and v.get("tvdb") == sonarr.get("tvdbId")), None)
    return s, r


def _vus(tmdb, profil):
    """Journal de la station : épisodes de cette série regardés par ce profil, du plus ancien au plus récent."""
    rt = sys.modules.get("retro")
    if not rt:
        return []
    try:
        ev = rt.evenements()[0]
    except Exception:
        return []
    l = [x for x in ev if x.get("type") == "episode" and x.get("serie_tmdb") == tmdb and (x.get("qui") or "parent") == profil
         and isinstance(x.get("se"), (tuple, list)) and all(isinstance(v, int) for v in x["se"])]
    l.sort(key=lambda x: (x.get("debut") or 0, x["se"]) if x.get("debut") else (time.mktime(x["date"].timetuple()), x["se"]))
    return [(x["se"][0], x["se"][1], bool(x.get("termine"))) for x in l if x["se"][0] > 0]


def ajouter_formats(s, cartes):
    """Lot 3 : ligne « Format » dans la fiche technique des saisons présentes d'une série d'animation connue (rien sinon)."""
    sid = s.get("id") if isinstance(s.get("id"), int) else None
    if sid is None:
        return
    M, F = mesures_origine(), formats_origine()
    if not F.get(sid) and not any(k[0] == sid for k in M):
        return
    B = bornes_absolues(s.get("saisons"))
    for c in cartes:
        if c.get("ft"):
            c["ft"] = _avec_format(c["ft"], format_origine(M.get((sid, c["n"])), F.get(sid), B.get(c["n"])))


def vue(tmdb, profil="parent"):
    s, r = _serie_du_releve(tmdb)
    if not s:
        return {"ok": False, "message": "Qualité par saison pas encore relevée pour cette série." if r else "Relevé par saison indisponible."}
    v = vue_releve(s)
    f_ = sys.modules.get("foyer")
    if not (f_ and f_.enfant(profil)):   # lot 3 : profil Enfants, la ligne « Format » reste dans le détail d'un épisode
        ajouter_formats(s, v["saisons"])
    V = sys.modules.get("vues")
    sv = V.suivant(tmdb, profil) if V else False      # lot Cohérence : l'épisode suivant de la donnée commune (contrat « vus »)
    if sv is False:
        sv = suivant(v["saisons"], _vus(tmdb, profil))
    if sv:
        sa = next((x for x in (s.get("saisons") or []) if x.get("saison") == sv["s"]), {})
        ep = next((x for x in sa.get("episodes") or [] if x.get("e") == sv["e"]), {})
        img = image_txt(ep.get("image"))[0]
        sv["qualite"] = " · ".join(x for x in (img, son_txt(ep.get("son")), langues_txt(ep.get("langues")) if ep.get("langues") else "") if x)
        sv["source"] = "journal"
    return {"ok": True, "tmdb": tmdb, "titre": s.get("titre"), "saisons": v["saisons"], "total": v["total"], "suivant": sv,
            "releve": str(r.get("genere") or "")[:16].replace("T", " ")}


def vue_episodes(tmdb, n):
    s, r = _serie_du_releve(tmdb)
    sa = next((x for x in (s or {}).get("saisons") or [] if isinstance(x, dict) and x.get("saison") == n), None)
    if not sa:
        return {"ok": False, "message": "Qualité par épisode pas encore relevée pour cette saison." if r else "Relevé par épisode indisponible."}
    f = {str(e["e"]): fiche_episode(e) for e in sa.get("episodes") or [] if isinstance(e, dict) and isinstance(e.get("e"), int)}
    m = mesures_origine().get((s.get("id"), n)) if isinstance(s.get("id"), int) else None
    if m and f.get(str(m["e"])):   # lot 3 : seul l'épisode mesuré par la station reçoit la ligne « Format »
        f[str(m["e"])]["ft"] = _avec_format(f[str(m["e"])]["ft"], format_origine(m, formats_origine().get(s["id"]), detail=True))
    return {"ok": True, "tmdb": tmdb, "saison": n, "episodes": {k: v for k, v in f.items() if v}, "releve": str(r.get("genere") or "")[:16].replace("T", " ")}


def _vus_saison(tmdb, n, pid, fiche_sa):
    """-> ({e vus}, {e: pct}) pour ce profil : donnée commune « vus » (vues.de) ; repli : la fiche de la station (saisons[].vus[profil])."""
    V = sys.modules.get("vues")
    try:
        D = V.de(pid) if V else None
    except Exception:
        D = None
    if D is None:
        L = (fiche_sa.get("vus") or {}).get(pid) if isinstance(fiche_sa.get("vus"), dict) else None
        return {e for e in L or [] if isinstance(e, int)}, {}
    se = (D.get("series") or {}).get(tmdb) or {}
    vus = {k[1] for k in (se.get("vus_ep") or {}) if isinstance(k, tuple) and k[0] == n}
    pct = {}
    for k, x in (D.get("entames") or {}).items():
        if isinstance(k, tuple) and len(k) == 4 and k[0] == "tv" and k[1] == tmdb and k[2] == n and isinstance(x, dict):
            v = x.get("pct")
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 100:
                pct[k[3]] = int(v)
    return vus, pct


def vue_fr(tmdb, n, pid="parent"):
    """Épisodes d'une saison en français pour la liste de la fiche (lecture seule ; rien d'écrit, aucun appel extérieur)."""
    import accueil, images_loc
    f = accueil.lire("fiches/serie-%d.json" % tmdb)
    sa = next((x for x in (f.get("saisons") or []) if isinstance(x, dict) and x.get("s") == n), None) if isinstance(f, dict) else None
    if not sa:
        return {"ok": False, "message": "Épisodes pas encore relevés pour cette saison."}
    vus, pct = _vus_saison(tmdb, n, pid, sa)
    out = {}
    for e in sa.get("episodes") or []:
        if not isinstance(e, dict) or not isinstance(e.get("e"), int) or isinstance(e.get("e"), bool):
            continue
        t = next((x.strip() for x in (e.get("titre_fr"), e.get("titre")) if isinstance(x, str) and x.strip() and x.strip().upper() != "TBA"), "")
        d = e.get("duree_min") if isinstance(e.get("duree_min"), int) and not isinstance(e.get("duree_min"), bool) and 0 < e["duree_min"] < 600 else 0
        i = images_loc.url(e.get("image")) if isinstance(e.get("image"), str) else ""
        if not (e.get("titre_fr") or d or i):
            continue                                       # rien de plus que la liste actuelle : la ligne reste comme avant
        x = {"t": t[:160], "d": d, "i": i, "vu": e["e"] in vus, "p": 100 if e["e"] in vus else pct.get(e["e"], 0)}
        r = e.get("resume_fr")
        if x["vu"] and isinstance(r, str) and r.strip():
            x["r"] = r.strip()[:300]                        # pas de résumé avant d'avoir vu l'épisode (aucun divulgâchage)
        out[str(e["e"])] = x
    if not out:
        return {"ok": False, "message": "Pas de titres français pour cette saison."}
    return {"ok": True, "tmdb": tmdb, "saison": n, "eps": out}


def route(h, meth, chemin):
    if chemin == "/w/serie/fr" and meth == "GET":           # finitions du 26/12 : épisodes en français
        if not h.exiger_web():
            return True
        import urllib.parse as u
        q = dict(u.parse_qsl(u.urlsplit(h.path).query))
        if not re.fullmatch(r"\d{1,9}", str(q.get("tmdb", ""))) or not re.fullmatch(r"\d{1,4}", str(q.get("saison", ""))):
            h.envoyer(400, {"ok": False, "message": "tmdb=<identifiant>&saison=<numéro>"})
            return True
        f_ = sys.modules.get("foyer")
        try:
            h.envoyer(200, vue_fr(int(q["tmdb"]), int(q["saison"]), (f_.qui() if f_ else None) or "parent"))
        except Exception as e:
            h.envoyer(200, {"ok": False, "message": "Épisodes illisibles pour l'instant (%s)." % type(e).__name__})
        return True
    if chemin not in ("/w/serie/saisons", "/w/serie/episodes", "/w/serie/prochains") or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    if chemin == "/w/serie/prochains":   # vague 4 (27/12) : prochains épisodes et leur état en mots (prochains.py, lecture seule)
        import prochains
        prochains.route(h)
        return True
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    if not str(q.get("tmdb", "")).isdigit():
        h.envoyer(400, {"ok": False, "message": "tmdb=<identifiant>"})
        return True
    if chemin == "/w/serie/episodes":
        if not re.fullmatch(r"\d{1,4}", str(q.get("saison", ""))):
            h.envoyer(400, {"ok": False, "message": "saison=<numéro>"})
            return True
        try:
            h.envoyer(200, vue_episodes(int(q["tmdb"]), int(q["saison"])))
        except Exception as e:
            h.envoyer(200, {"ok": False, "message": "Épisodes illisibles pour l'instant (%s)." % type(e).__name__})
        return True
    f_ = sys.modules.get("foyer")
    profil = (f_.qui() if f_ else None) or "parent"
    try:
        h.envoyer(200, vue(int(q["tmdb"]), profil))
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": "Saisons illisibles pour l'instant (%s)." % type(e).__name__})
    return True
