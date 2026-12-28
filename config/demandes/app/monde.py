"""pwa-suite-20261224 : dates de sortie MONDIALES et « Vient de sortir » (fichiers préparés par la station sous /data/sorties/).

monde.json      : par film, première date mondiale (salle, numérique, physique, télé) avec le pays, dates US et françaises,
                  et « peut_exister » (date à partir de laquelle une bonne version peut exister).
nouveautes.json : ce qui est réellement paru (qualité annoncée, en français ou non, prenable ou non, pourquoi ça le concerne).

Fonctions : film(tmdb), peut_exister(tmdb) -> date | None, phrase(tmdb) -> « Sorti le 12/12 aux États-Unis · en France le 08/01 »,
nouveautes() -> liste (sans aucun nom d'indexeur, ni nom de sortie, ni groupe : qualité en mots, « reperes »). Fichier absent ou illisible : rien (None, "" ou []).
"""
import datetime, json, os, re, sys

DOSSIER = os.environ.get("SORTIES_DONNEES", "/data/sorties")
_C = {}

# préposition devant le nom du pays (« aux États-Unis », « au Japon », « en France ») ; défaut : « en »
AUX = {"US", "NL", "PH", "AE"}
AU = {"JP", "CA", "GB", "BR", "MX", "PT", "DK", "LU", "MA", "CL", "PE", "VN", "KR", "TW", "QA", "NZ"}


def _lire(nom):
    p = os.path.join(DOSSIER, nom)
    try:
        m = os.stat(p).st_mtime
    except OSError:
        _C.pop(nom, None)
        return None
    c = _C.get(nom)
    if c and c[0] == m:
        return c[1]
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = None
    _C[nom] = (m, d)
    return d


def _jour(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def film(tmdb):
    d = _lire("monde.json")
    if not isinstance(d, dict):
        return None
    try:
        t = int(tmdb)
    except (TypeError, ValueError):
        return None
    idx = _C.get("monde-idx")
    if not idx or idx[0] is not d:
        idx = (d, {int(f["tmdb"]): f for f in d.get("films") or [] if isinstance(f, dict) and str(f.get("tmdb", "")).isdigit()})
        _C["monde-idx"] = idx
    return idx[1].get(t)


JOURS_SALLE = 45   # même délai qu'avant (dispo.JOURS_CINEMA_AVANT_RECHERCHE), mais compté depuis la première salle MONDIALE


def peut_exister(tmdb):
    """Date à partir de laquelle une bonne version peut exister : « peut_exister » de la station ; à défaut la première sortie numérique ou
    physique mondiale ; à défaut la première salle mondiale + 45 jours. None sans données pour ce film."""
    f = film(tmdb)
    if not f:
        return None
    j = _jour((f.get("peut_exister") or {}).get("date"))
    if j:
        return j
    v = [x for x in (_jour((f.get(k) or {}).get("date")) for k in ("numerique", "physique")) if x]
    if v:
        return min(v)
    c = _jour((f.get("salle") or {}).get("date"))
    return c + datetime.timedelta(days=JOURS_SALLE) if c else None


def premiere(f):
    """Première sortie (salle, numérique ou physique) dans le monde : (date, code pays, nom du pays) ou None."""
    l = []
    for k in ("salle", "numerique", "physique"):
        x = f.get(k) or {}
        j = _jour(x.get("date"))
        if j:
            l.append((j, x.get("pays") or "", x.get("pays_nom") or ""))
    return min(l) if l else None


def lieu(code, nom):
    if code == "FR" or nom == "France":
        return "en France"
    if not nom:
        return ""
    return ("aux " if code in AUX else "au " if code in AU else "en ") + nom


def _court(j):
    return j.strftime("%d/%m") + ("" if j.year == datetime.date.today().year else "/%d" % j.year)


def phrase(tmdb, auj=None):
    """« Sorti le 12/12 aux États-Unis · en France le 08/01 » ; une seule date si la première sortie est française ; "" sans données."""
    f = film(tmdb)
    if not f:
        return ""
    p = premiere(f)
    if not p:
        return ""
    a = auj or datetime.date.today()
    j, code, nom = p
    t = ("Sorti le %s" if j <= a else "Sort le %s") % _court(j)
    ou = lieu(code, nom)
    if ou:
        t += " " + ou
    if ou != "en France":
        fr = [x for x in (_jour((f.get("fr") or {}).get(k)) for k in ("salle", "numerique", "physique")) if x]
        if fr and min(fr) == j:
            t += " · le même jour en France"
        elif fr:
            t += " · en France le %s" % _court(min(fr))
        else:
            t += " · en France : date inconnue"
    return t


# pwa-suite-20261224 (lot C) : jamais un nom de fichier (« Titre.2021.MULTi.2160p.WEB… ») dans une réponse destinée à l'écran
NOM_FICHIER = re.compile(r"^[^\s]+(?:\.[^\s]+){3,}$")
JETON_FICHIER = re.compile(r"(?:^|[.\-_])(?:(?:19|20)\d\d|\d{3,4}p|x26[45]|h\.?26[45]|web|web-?dl|bluray|remux|hdr\w*|multi|vff|eac3|dts|truehd)(?:[.\-_]|$)", re.I)
# vient-de-sortir (26/12, demande jmorin) : le nom brut arrive aussi avec des ESPACES (« Elysium 2013 REPACK UHD BluRay 2160p DDP 7 1 DV HDR
# x265-BHDStudio ») : ni nom de sortie, ni groupe, ni jargon dans la réponse ; la qualité est redite en mots de la page (au plus trois repères).
JETON_BRUT = re.compile(r"(?<![a-z0-9])(?:\d{3,4}p|x\.?26[45]|h\.?\s?26[45]|hevc|avc|web-?dl|web-?rip|webrip|blu-?ray|bdrip|brrip|hdtv|uhd|repack|proper|"
                        r"ddp\d*|dd\+?\d?|eac3|ac3|aac\d?|truehd|dts(?:-?hd|-?x|:x)?|hdr10\+?|hdr10p|dovi|multi|vff|vfq|vostfr|truefrench|imax\.|remux)(?![a-z0-9])", re.I)
GROUPE = re.compile(r"(?:\s|^)\S*(?:\d{3,4}p|x26[45]|26[45]|web-?dl|blu-?ray|hdr\S*|dv|atmos|ddp?\S*|\d)\s*-\s?[A-Za-z0-9]{2,}\s*$", re.I)


def nom_de_fichier(v):
    v = str(v or "").strip()
    return bool(NOM_FICHIER.match(v) and JETON_FICHIER.search(v))


def brut(v, titre=False):
    """True si le texte ressemble à un nom de sortie (jetons techniques, groupe après un tiret) : à ne jamais montrer.
    titre=True : le groupe après un tiret n'est pas cherché seul (« Toy Story 4 - Fin » reste un titre)."""
    v = str(v or "").strip()
    if not v:
        return False
    n = len(set(m.group(0).lower() for m in JETON_BRUT.finditer(v)))
    if nom_de_fichier(v) or n >= 2:
        return True
    return bool(GROUPE.search(v)) and (n >= 1 or not titre)


# mots de la page (mêmes mots que « Tu gagnes », Versions et qualité et le lexique) ; un jeton inconnu n'est jamais recopié
GAIN_MOT = {"dolby_vision": "Dolby Vision", "4k": "4K", "remux": "remux du disque", "son_sans_perte": "son sans perte", "imax": "IMAX",
            "francais": "en français", "version_longue": "version longue"}


def _mots_qualite(q, paru=""):
    """« 4K · WEB · Dolby Vision · TrueHD Atmos (annoncé dans le nom) » -> {res, image, remux, imax, son} en mots (le reste est oublié).
    Sans qualité lisible, lu dans le nom brut (côté serveur seulement)."""
    t = str(q or "")
    t = re.sub(r"\s*\(annonc[ée]+[^)]*\)", "", t)
    m = {}
    src = t if t.strip() else str(paru or "")
    n = " " + src + " "
    if re.search(r"(?<![a-z0-9])(?:4k|2160p|uhd)(?![a-z0-9])", n, re.I):
        m["res"] = "4K"
    elif re.search(r"(?<![a-z0-9])1080[pi](?![a-z0-9])", n, re.I):
        m["res"] = "1080p"
    elif re.search(r"(?<![a-z0-9])720p(?![a-z0-9])", n, re.I):
        m["res"] = "720p"
    if re.search(r"dolby\s?vision|(?<![a-z0-9])(?:dv|dovi)(?![a-z0-9])", n, re.I):
        m["image"] = "Dolby Vision"
    elif re.search(r"(?<![a-z0-9])hdr", n, re.I):
        m["image"] = "HDR"
    if re.search(r"(?<![a-z0-9])remux(?![a-z0-9])|remux du disque|copie intégrale du disque", n, re.I):
        m["remux"] = "remux du disque"
    if re.search(r"(?<![a-z0-9])imax(?![a-z0-9])", n, re.I):
        m["imax"] = "IMAX"
    if re.search(r"son sans perte|truehd|dts[-\s.]?hd|dts[-:.\s]?x(?![a-z0-9])|(?<![a-z0-9])flac|(?<![a-z0-9])lpcm|(?<![a-z0-9])pcm", n, re.I):
        m["son"] = "son sans perte"
    elif re.search(r"son compressé|ddp|dd\+|(?<![a-z0-9])dd\d|eac3|(?<![a-z0-9])ac3|(?<![a-z0-9])aac|(?<![a-z0-9])dts(?![a-z0-9])|(?<![a-z0-9])opus", n, re.I):
        m["son"] = "son compressé"
    return m


def reperes(e, gain=()):
    """Au plus trois repères en mots (« 4K · remux du disque · en français ») ; ce que dit déjà « Tu gagnes » n'est pas répété ;
    le poids s'ajoute seulement quand il compte (40 Go et plus)."""
    m = _mots_qualite(e.get("qualite"), e.get("paru"))
    deja = {GAIN_MOT[g] for g in gain if g in GAIN_MOT}
    q = [m.get(k) for k in ("res", "image", "remux", "imax") if m.get(k)]
    if m.get("son") and not m.get("remux"):
        q.append(m["son"])
    q = [x for x in q if x not in deja]
    fr = e.get("francais")
    lg = "en français" if fr is True and "en français" not in deja else "pas en français" if fr is False else ""
    q = (q[:2] + [lg]) if lg else q[:3]
    try:
        g = float(e.get("taille_go") or 0)
    except (TypeError, ValueError):
        g = 0
    if g >= 40:
        q.append(("%.1f" % g).replace(".0", "").replace(".", ",") + " Go")
    return q


def _prenable(v):
    v = str(v or "").strip().lower()
    return "oui" if v.startswith("oui") else "non" if v.startswith("non") else "inconnu" if v else None


def _propre(t):
    """Phrase de la station pour l'écran : parenthèses techniques retirées (« Meilleure que ta version (Bluray-2160p) ») ; nom brut : rien."""
    t = re.sub(r"\s*\([^)]*\)", "", str(t or "")).strip()
    return "" if not t or brut(t) else t


def nouveautes():
    d = _lire("nouveautes.json")
    if not isinstance(d, dict):
        return []
    r = []
    CR, CG = d.get("codes_raisons") or {}, d.get("codes_gain") or {}
    if not isinstance(CR, dict):
        CR = {}
    if not isinstance(CG, dict):
        CG = {}
    for e in d.get("elements") or []:
        if not isinstance(e, dict) or not e.get("titre") or not isinstance(e.get("titre"), (str, int)):
            continue
        vl = sys.modules.get("versions_lib")
        if vl and vl.est_allegee(e.get("paru")):   # lot F (A1) : une version allégée n'est jamais proposée
            continue
        # audit E7 / étude series-nouveautes : codes de la station quand ils existent ; jamais un film possédé sans gain,
        # jamais « Arrivé chez toi » pour une version qui n'est pas celle arrivée
        etat, gain = e.get("etat"), [g for g in (e.get("gain") or []) if isinstance(g, str)]
        if etat == "depasse" or (e.get("possede") and not gain and etat != "arrive"):
            continue
        rs = [x for x in (e.get("raisons") or ([e["raison"]] if e.get("raison") else [])) if isinstance(x, str)]
        if etat != "arrive":
            rs = [x for x in rs if x != "arrive"]
        if (e.get("raisons") or e.get("raison")) and not rs:
            continue
        titre = str(e.get("titre")).strip()
        if brut(titre, titre=True):   # le titre vient de la fiche ; un nom de sortie à sa place : la ligne n'est pas montrée
            continue
        # vient-de-sortir (26/12) : liste FERMÉE de ce que la page affiche ; ni « paru » (nom brut), ni « cle » (tirée du nom brut),
        # ni « qualite » (jargon : WEB, TrueHD…), ni « action » ; « prenable » réduit à oui / non / inconnu
        x = {k: e.get(k) for k in ("genre", "tmdb", "tvdb", "annee", "saison", "saison_complete", "quand", "taille_go", "palier", "francais",
                                    "paru_le", "tres_demande")}
        x["titre"] = titre
        pa = e.get("paru")   # un nom de sortie n'est jamais renvoyé (il reste dans le fichier de la station) ; un texte propre (« 12/12 ») reste
        x["paru"] = pa if isinstance(pa, str) and pa.strip() and not brut(pa) and not JETON_BRUT.search(pa) else None
        x["id"] = e.get("cle_titre") if isinstance(e.get("cle_titre"), str) and not brut(e.get("cle_titre")) else \
            ("%s-%s" % ("film" if e.get("genre") == "movie" else "serie", e.get("tmdb") or e.get("tvdb") or ""))
        ep = e.get("episodes")
        x["episodes"] = len(ep) if isinstance(ep, list) else ep if isinstance(ep, int) and not isinstance(ep, bool) else None
        x["prenable"] = _prenable(e.get("prenable"))
        x["reperes"] = reperes(e, gain)
        x["annonce"] = bool(re.search(r"annonc", str(e.get("qualite") or ""))) or not e.get("qualite")
        if rs:
            x["raisons"] = rs
            x["pourquoi"] = [_propre(CR.get(c, "")) for c in rs if _propre(CR.get(c, ""))]
        else:
            x["pourquoi"] = [_propre(p) for p in (e.get("pourquoi") or []) if isinstance(p, str) and _propre(p)]
        if gain:
            g = [_propre(CG.get(c, GAIN_MOT.get(c, ""))) for c in gain]
            g = [y for y in g if y]
            if g:
                x["gain_txt"] = "Tu gagnes : " + ", ".join(g)
        r.append(x)
    return r


ORDRE = {"attendu": 0, "ma-liste": 1, "saga": 2, "suivi": 2}
ORDRE_CODES = {"arrive": 0, "attendu": 1, "ma_liste": 1, "serie_suivie": 2, "saga": 2, "mieux": 3, "premiere_vf": 3, "gouts": 4}   # cinq rubriques


def vue_nouveautes():
    """« Vient de sortir » : d'abord ce qu'il attend (attendu, Ma liste, saga, série suivie), puis le reste (goûts) ; plus récent d'abord."""
    l = nouveautes()
    l.sort(key=lambda e: str(e.get("quand") or ""), reverse=True)
    l.sort(key=lambda e: min([ORDRE_CODES.get(str(p), 5) for p in e["raisons"]] or [5]) if e.get("raisons")
           else min([ORDRE.get(str(p), 5) for p in (e.get("pourquoi") or [])] or [5]))
    return {"ok": True, "elements": l}


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")      # pwa-verif-20261226 : cookie, identifiant, en-tête X-Profil ou ?profil=
    return fe.actif(h) if fe else h.profil_impose() == "enfants"


def route(h, meth, chemin):
    if chemin != "/w/vient-de-sortir":
        return False
    if not h.exiger_web():
        return True
    if meth != "GET":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if _enfants(h):
        h.envoyer(200, {"ok": True, "elements": []})
        return True
    h.envoyer(200, vue_nouveautes())
    return True
