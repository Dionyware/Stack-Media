"""trident-textes-20261229 : « film ou série rangé sur le Trident, arrivé mais bloqué au rangement » : les textes de la page.
LECTURE SEULE de propositions.json (écrit par scripts/qualite/import-noms-debrid.py --signaler, toutes les 30 min) : fusions[] et refus[].
Aucun bouton, aucune route, aucune écriture, aucune fusion lancée d'ici : « Rien n'est fait sans toi » reste vrai.
La page tutoie : les textes d'ici sont écrits au tutoiement ; les raisons reprises telles quelles du fichier (écrit par une autre unité) passent
par tutoyer(), table de remplacements LIMITÉE (formules courantes seulement, voir TUTOIEMENT) : une tournure absente de la table reste telle quelle.
Fichier absent, illisible, trop vieux (> 6 h) ou sans rapport avec le titre : texte() rend None et la page dit « Rangement bloqué … » comme avant.
Rapprochement : download_id (file de Radarr / Sonarr), sinon radarr_id / sonarr_id."""
import json, os, re, time

CHEMIN = os.environ.get("DEMANDES_PROPOSITIONS", "/var/lib/media-import-noms/propositions.json")
MEMOIRE_S = 5              # petite mémoire : une lecture du fichier au plus toutes les 5 s
VIEUX_S = 6 * 3600         # fichier plus vieux que ça : ignoré (la minuterie passe toutes les 30 min)
ATTENTE_MAX_S = 90 * 60    # titre du Trident absent du fichier depuis plus de 90 min : on n'affirme plus rien
TAILLE_MAX = 4 * 1024 * 1024
PREFIXE = re.compile(r"^\s*titre rangé sur le Trident\s*:\s*jamais d'import\s*;\s*", re.I)
_M = {"t": 0.0, "c": None, "v": None}
# vouvoiement -> tutoiement, à l'affichage (propositions.json n'est jamais modifié). Ordre : les tournures longues d'abord.
TUTOIEMENT = (
    (r"rien n'est fait sans vous", "rien n'est fait sans toi"),
    (r"vous pouvez", "tu peux"), (r"vous devez", "tu dois"), (r"vous avez", "tu as"),
    (r"votre ancienne copie", "ton ancienne copie"), (r"votre ancien fichier", "ton ancien fichier"),
    (r"votre copie", "ta copie"), (r"votre VF", "ta VF"), (r"votre VO", "ta VO"), (r"votre version", "ta version"),
    (r"votre fichier", "ton fichier"), (r"votre Trident", "ton Trident"), (r"votre médiathèque", "ta médiathèque"),
    (r"votre box", "ta box"), (r"vos fichiers", "tes fichiers"), (r"vos copies", "tes copies"), (r"vos épisodes", "tes épisodes"),
    (r"sans vous", "sans toi"), (r"pour vous", "pour toi"), (r"chez vous", "chez toi"), (r"avec vous", "avec toi"),
    (r"réessayez", "réessaie"), (r"vérifiez", "vérifie"), (r"relancez", "relance"), (r"patientez", "patiente"),
)
_RX_TU = [(re.compile(r"\b" + a + r"\b", re.I), b) for a, b in TUTOIEMENT]


def tutoyer(x):
    """Texte venu d'une autre unité -> mêmes mots au tutoiement pour les formules de TUTOIEMENT (majuscule initiale gardée). Jamais d'exception."""
    if not isinstance(x, str) or not x:
        return x if isinstance(x, str) else ""
    for rx, b in _RX_TU:
        x = rx.sub(lambda m, b=b: b[:1].upper() + b[1:] if m.group(0)[:1].isupper() else b, x)
    return x


def recalage(ms):
    """Décalage mesuré (ms) -> « recalée de 1,2 s » ; « » si absent, illisible ou nul une fois arrondi.
    Moins de 10 s : au dixième (« 0,4 s », « 2 s ») ; au-delà : à la seconde (« 12 s »)."""
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or ms != ms or abs(ms) >= 1e9:
        return ""
    s = abs(ms) / 1000.0
    v = round(s, 1)
    if v < 10:
        if v == 0:
            return ""
        t = ("%.1f" % v).replace(".", ",")
        t = t[:-2] if t.endswith(",0") else t
    else:
        t = "%d" % round(s)
    return "recalée de %s s" % t


def lire(chemin=None, maintenant=None):
    """-> {fusions: [...], refus: [...]} ou None (absent, illisible, trop gros, trop vieux). Jamais d'exception."""
    now = time.time() if maintenant is None else maintenant
    c = chemin or CHEMIN
    if _M["c"] == c and 0 <= now - _M["t"] < MEMOIRE_S:
        return _M["v"]
    v = None
    try:
        if os.path.getsize(c) <= TAILLE_MAX:
            with open(c, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                v = {"fusions": [x for x in d.get("fusions") or [] if isinstance(x, dict)] if isinstance(d.get("fusions"), list) else [],
                     "refus": [x for x in d.get("refus") or [] if isinstance(x, dict)] if isinstance(d.get("refus"), list) else []}
                if not _frais(d.get("genere"), now):
                    v = None
    except (OSError, ValueError, TypeError):
        v = None
    _M.update(t=now, c=c, v=v)
    return v


def _frais(genere, now):
    """Date « 2026-12-28T23:38:00Z » : fraîche si de moins de 6 h ; absente ou illisible : fraîche (le contenu décide)."""
    if not isinstance(genere, str):
        return True
    try:
        import calendar
        return now - calendar.timegm(time.strptime(genere[:19], "%Y-%m-%dT%H:%M:%S")) <= VIEUX_S
    except ValueError:
        return True


def _s(n):
    return "s" if n > 1 else ""


def _entier(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and x >= 0 else None


def _t(x, n=200):
    return re.sub(r"\s+", " ", x).strip()[:n] if isinstance(x, str) else ""


def _id(x):
    return str(x).strip().lower() if isinstance(x, (str, int)) and not isinstance(x, bool) and str(x).strip() else ""


def _lignes(prop, genre, tid, ids_dl):
    """Lignes de fusions[] et refus[] qui concernent ce titre : par download_id d'abord, sinon par identifiant du titre."""
    app, champ = ("radarr", "radarr_id") if genre == "movie" else ("sonarr", "sonarr_id")
    dl = {_id(x) for x in ids_dl or [] if _id(x)}
    r = {}
    for rub in ("fusions", "refus"):
        L = [x for x in prop.get(rub) or [] if x.get("app") in (None, app)]
        r[rub] = [x for x in L if _id(x.get("download_id")) in dl and dl] or \
                 [x for x in L if isinstance(tid, int) and not isinstance(tid, bool) and x.get(champ) == tid]
    return r


def _serie(x):
    """Ligne de fusions[] d'une série -> (court, detail) selon possibles / refusés / en attente."""
    eps = [e for e in x.get("episodes") or [] if isinstance(e, dict)]
    n = _entier(x.get("total"))
    n = n if n else len(eps)
    ref, att, pos = _entier(x.get("refuses")), _entier(x.get("en_attente")), _entier(x.get("possibles"))
    ref = len([e for e in eps if e.get("verdict") == "fusion refusée"]) if ref is None else ref
    att = len([e for e in eps if e.get("verdict") == "en attente"]) if att is None else att
    pos = len([e for e in eps if e.get("verdict") == "fusion possible"]) if pos is None else pos
    if att > 0:
        return "Arrivé. Vérification en cours avec ta copie du Trident (%d/%d)" % (max(0, n - att), n), ""
    if ref == 0:
        return ("Arrivé. Fusion possible avec ta copie du Trident (%d épisode%s)" % (n, _s(n)),
                "Image, VO et sous-titres des nouveaux fichiers ; ta VF est gardée. Rien n'est fait sans toi.")
    morceaux = ["%s : %s" % (_t(e.get("nom"), 60) or "épisode", tutoyer(_t(PREFIXE.sub("", e.get("raison") or ""), 160)) or "refusé")
                for e in eps if e.get("verdict") == "fusion refusée"]
    plus = len(morceaux) - 4
    d = " ; ".join(morceaux[:4]) + (" ; et %d autre%s." % (plus, _s(plus)) if plus > 0 else ".") if morceaux else ""
    return ("Arrivé. Fusion possible pour %d épisode%s sur %d" % (pos, _s(pos), n),
            (d + " " if d else "") + "Les épisodes refusés gardent ta copie ; le fichier arrivé reste en attente.")


def _film(x):
    r = recalage(x.get("decalage_ms"))
    return ("Arrivé. Fusion possible avec ta copie du Trident",
            "Image, VO et sous-titres du nouveau fichier ; ta VF est gardée%s. Rien n'est fait sans toi." % (" (%s)" % r if r else ""))


def texte(genre, tid, ids_dl, sur_trident=False, depuis_s=None, prop=None, chemin=None, maintenant=None):
    """-> {court, detail} ou None (la page garde alors « Rangement bloqué … »).
    genre « movie » | « tv » ; tid : identifiant Radarr / Sonarr ; ids_dl : download_id des lignes bloquées de la file ;
    sur_trident : le titre est rangé sur le Trident (chemin) ; depuis_s : durée du blocage, si connue."""
    try:
        p = prop if prop is not None else lire(chemin, maintenant)
        if not p:
            return None
        L = _lignes(p, genre, tid, ids_dl)
        if L["fusions"]:
            x = L["fusions"][0]
            court, detail = _serie(x) if genre == "tv" or isinstance(x.get("episodes"), list) else _film(x)
            return {"court": court, "detail": detail}
        for x in L["refus"]:
            raison = _t(x.get("raison"), 400)
            if not PREFIXE.match(raison):
                continue                      # refus d'un titre hors Trident : texte inchangé
            reste = PREFIXE.sub("", raison)
            if re.search(r"reportée|au passage suivant", reste, re.I):
                return {"court": "Arrivé. Vérification en cours avec ta copie du Trident", "detail": ""}
            if re.search(r"fusion refusée", reste, re.I):
                return {"court": "Arrivé, mais pas fusionnable avec ta copie", "detail": tutoyer(reste)}
            return None                       # raison inconnue de ce lot (par exemple « déjà fusionnés ») : rien d'inventé
        if sur_trident and not L["refus"] and (depuis_s is None or depuis_s <= ATTENTE_MAX_S):
            return {"court": "Arrivé. Vérification en cours avec ta copie du Trident", "detail": ""}
    except Exception:
        return None
    return None
