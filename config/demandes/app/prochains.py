# -*- coding: utf-8 -*-
"""prochains : prochains épisodes d'une série suivie, avec leur jour de diffusion et leur état en mots (vague 4, 27/12/2026, demande de jmorin).

LECTURE SEULE, aucune action (ni recherche, ni demande, ni version), aucune nouvelle lecture de Sonarr :
  - /data/fonctions/calendrier.json : le calendrier de Sonarr déjà relu par la station (4 fois par jour), lu par sorties_cal._lire
    (gardé en mémoire tant que le fichier ne change pas) ;
  - /data/fonctions/fiches/serie-<tmdb>.json : titres d'épisode en français (titre_fr), même lecture gardée ;
  - la liste d'épisodes que la fiche vient de lire (options, mémoire « eps:<id> ») SI elle est encore en mémoire : elle précise l'heure exacte,
    « chez toi » et le numéro d'épisode de la file ; rien n'est relu pour elle ;
  - la file d'attente déjà gardée 5 s (progression._file, même clé que dispo.file_arr), consultée seulement si un épisode sorti n'est pas chez toi.
États (en mots) : « Chez toi », « Pas encore sorti (diffusion le ven. 3 janv. à 2 h) », « Sorti, en route vers chez toi », « Sorti, en attente ».
Dates en français, heure de Paris. Profil Enfants : le filtre commun (filtre_enfants) s'applique à la route et au rayon.
Route : GET /w/serie/prochains?type=tv&tmdb=N (servie par serie.route)
  -> {ok, type, tmdb, suivie, episodes[{s, e, titre, code chez_toi|a_venir|en_route|en_attente, etat, quand}], genere}
Rayon de l'accueil : rayon(pid, enfant) -> {id, titre, raison, items[]} ou None (calendrier seul, aucune file, aucune mémoire de fiche)."""
import datetime, re, sys, time

JOURS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
RECENT_J = 7          # un épisode chez toi reste dans la liste 7 jours après sa diffusion
PASSE_J = 30          # un épisode sorti pas encore chez toi : 30 jours au plus (fenêtre du calendrier de la station)
MEMO_FICHE_S = 900    # liste d'épisodes de la fiche (options) : utilisée si lue il y a moins de 15 min
RAYON_MAX = 12
_ZONE = None


def zone():
    global _ZONE
    if _ZONE is None:
        try:
            from zoneinfo import ZoneInfo
            _ZONE = ZoneInfo("Europe/Paris")
        except Exception:
            _ZONE = False
    return _ZONE or None


def maintenant_paris(t=None):
    t = time.time() if t is None else t
    z = zone()
    return datetime.datetime.fromtimestamp(t, z) if z else datetime.datetime.fromtimestamp(t)


# ---------------------------------------------------------------- lecture tolérante [pur]
def _d(x):
    return x if isinstance(x, dict) else {}


def _l(x):
    return x if isinstance(x, list) else []


def _t(x):
    return x.strip() if isinstance(x, str) else ""


def _n(x):
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _jour(x):
    x = _t(x)[:10]
    try:
        return datetime.date.fromisoformat(x) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x) else None
    except ValueError:
        return None


def _heure(x):
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", _t(x))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _titre_ok(x):
    x = _t(x)
    return x if x and x.upper() not in ("TBA", "TBD") and not re.fullmatch(r"(Episode|Épisode)\s*#?\d+(\.\d+)?", x, re.I) else ""


# ---------------------------------------------------------------- dates en mots [pur]
def jour_txt(j, auj):
    """date -> « ven. 3 janv. » (« ven. 1er janv. ») ; année ajoutée si l'écart dépasse 300 jours."""
    an = " %d" % j.year if abs((j - auj).days) > 300 else ""
    return "%s %s %s%s" % (JOURS[j.weekday()], "1er" if j.day == 1 else j.day, MOIS[j.month - 1], an)


def heure_txt(h):
    return "%d h" % h[0] if not h[1] else "%d h %02d" % h


def quand_txt(j, h, auj, avec_le=True):
    """-> « aujourd'hui à 21 h », « demain à 3 h », « hier », « le ven. 3 janv. à 2 h » (sans « le » : avec_le=False)."""
    if j is None:
        return ""
    ecart = (j - auj).days
    base = "aujourd'hui" if ecart == 0 else "demain" if ecart == 1 else "hier" if ecart == -1 else ("le " if avec_le else "") + jour_txt(j, auj)
    return base + (" à " + heure_txt(h) if h else "")


# ---------------------------------------------------------------- calcul [pur]
def _du_calendrier(t):
    """Titre de calendrier.json -> {(s, e): épisode} (lecture tolérante : tout ce qui n'a pas la bonne forme est sauté)."""
    out = {}
    for sn, S in _d(t.get("saisons")).items():
        for x in _l(_d(S).get("episodes")):
            x = _d(x)
            s, e = _n(x.get("s")), _n(x.get("e"))
            if s is None and re.fullmatch(r"\d{1,4}", str(sn)):
                s = int(sn)
            if not s or s <= 0 or e is None or e < 0:
                continue
            jp, j = _jour(x.get("date_paris")), _jour(x.get("date"))
            h = _heure(x.get("heure_paris"))
            out[(s, e)] = {"s": s, "e": e, "titre": _titre_ok(x.get("titre")), "jour": jp or j,
                           "heure": h if jp else None,        # sans le jour à Paris, l'heure de Paris irait avec le mauvais jour : on la tait
                           "exact": bool(jp), "chez_toi": x.get("chez_toi") is True, "eid": None, "suivi": True}
    return out


def _de_sonarr(eps, base, maint):
    """Liste d'épisodes de la fiche (Sonarr, déjà lue) -> précise base (heure exacte, chez toi, numéro d'épisode) et ajoute les épisodes
    à venir ou sortis récemment que le calendrier n'a pas (au-delà de sa fenêtre, ou sans date)."""
    z = zone()
    for x in _l(eps):
        x = _d(x)
        s, e = _n(x.get("seasonNumber")), _n(x.get("episodeNumber"))
        if not s or s <= 0 or e is None:
            continue
        d = None
        try:
            d = datetime.datetime.fromisoformat(_t(x.get("airDateUtc")).replace("Z", "+00:00")) if _t(x.get("airDateUtc")) else None
            d = d.astimezone(z) if d and d.tzinfo and z else None
        except ValueError:
            d = None
        y = base.get((s, e))
        if y is None:
            futur = d is None or d > maint
            if not futur and (maint - d).days > PASSE_J:
                continue
            y = base[(s, e)] = {"s": s, "e": e, "titre": "", "jour": None, "heure": None, "exact": False, "chez_toi": False, "eid": None,
                                "suivi": True, "hors_cal": True, "sans_date": d is None}
        if d is not None:
            y.update(jour=d.date(), heure=(d.hour, d.minute), exact=True)
        y["chez_toi"] = y["chez_toi"] or x.get("hasFile") is True
        y["suivi"] = x.get("monitored") is not False
        y["titre"] = y["titre"] or _titre_ok(x.get("title"))
        if _n(x.get("id")):
            y["eid"] = x["id"]


def sorti(y, maint):
    """Vrai si l'épisode est déjà diffusé (heure de Paris) ; jour sans heure exacte : sorti à partir du lendemain."""
    j = y.get("jour")
    if j is None:
        return False
    if y.get("exact") and y.get("heure"):
        return maint >= datetime.datetime(j.year, j.month, j.day, *y["heure"], tzinfo=maint.tzinfo)
    return j < maint.date()


def calcul(t, fr=None, sonarr=None, file_=None, maintenant=None):
    """[pur] t : titre de calendrier.json (ou {}) ; fr : {(s, e): titre français} ; sonarr : liste d'épisodes déjà lue (ou None) ;
    file_ : lignes de la file d'attente de CETTE série (ou None) ; maintenant : datetime de Paris (avec fuseau).
    -> liste ordonnée d'épisodes {s, e, titre, code, etat, quand}."""
    maint = maintenant or maintenant_paris()
    auj = maint.date()
    base = _du_calendrier(_d(t))
    if sonarr is not None:
        _de_sonarr(sonarr, base, maint)
    # file d'attente : numéro d'épisode (eid) d'abord ; sans lui, par saison quand la file couvre tous les épisodes sortis manquants
    route, attente, par_saison = set(), set(), {}
    for q in _l(file_):
        q = _d(q)
        et = _etape(q)
        if _n(q.get("episodeId")):
            (route if et in ("route", "import") else attente).add(q["episodeId"])
        if et in ("route", "import") and _n(q.get("seasonNumber")) is not None:
            par_saison.setdefault(q["seasonNumber"], set()).add(q.get("episodeId") or id(q))
    out = []
    for k in sorted(base):
        y = base[k]
        if not y["suivi"] and not y["chez_toi"]:
            continue                       # épisode non suivi : jamais « en attente » (rien ne l'attend)
        est_sorti = sorti(y, maint)
        if est_sorti and y["jour"] and (auj - y["jour"]).days > (RECENT_J if y["chez_toi"] else PASSE_J):
            continue
        quand = quand_txt(y["jour"], y["heure"], auj)
        if y["chez_toi"]:
            if not est_sorti and y["jour"] and y["jour"] > auj:
                pass                        # arrivé avant sa date (diffusion en avance ailleurs) : chez toi quand même
            code, etat = "chez_toi", "Chez toi"
        elif not est_sorti:
            code = "a_venir"
            etat = "Pas encore sorti (%s)" % ("diffusion " + quand_txt(y["jour"], y["heure"], auj) if y["jour"] else "date pas encore annoncée")
        else:
            code, etat = "en_attente", "Sorti, en attente"
            if y["eid"] in route:
                code, etat = "en_route", "Sorti, en route vers chez toi"
        out.append({"s": y["s"], "e": y["e"], "titre": _t(_d(fr).get((y["s"], y["e"]))) or y["titre"], "code": code, "etat": etat,
                    "quand": ("Diffusé " if est_sorti else "Diffusion ") + quand if quand else "", "_jour": y["jour"], "_eid": y["eid"]})
    # repli sans numéro d'épisode : une saison dont la file couvre au moins autant d'épisodes qu'il en manque
    for s, ids in par_saison.items():
        manq = [x for x in out if x["s"] == s and x["code"] == "en_attente" and x["_eid"] is None]
        if manq and len(ids) >= len([x for x in out if x["s"] == s and x["code"] in ("en_attente", "en_route")]):
            for x in manq:
                x.update(code="en_route", etat="Sorti, en route vers chez toi")
    for x in out:
        x.pop("_eid", None)
    return out


def _etape(q):
    P = sys.modules.get("progression")
    if P:
        try:
            return P.etape(q)
        except Exception:
            pass
    st, ts = _t(q.get("status")).lower(), _t(q.get("trackedDownloadState"))
    if st in ("delay", "queued", "paused"):
        return "attente"
    if st in ("failed", "warning") or ts in ("failed", "failedPending", "importBlocked", "ignored"):
        return "bloque"
    return "import" if ts in ("importPending", "importing", "imported") or st == "completed" else "route"


def titres_fr(fiche):
    """fiches/serie-<tmdb>.json -> {(s, e): titre_fr}."""
    out = {}
    for S in _l(_d(fiche).get("saisons")):
        S = _d(S)
        for x in _l(S.get("episodes")):
            x = _d(x)
            if _n(S.get("s")) and _n(x.get("e")) is not None and _titre_ok(x.get("titre_fr")):
                out[(S["s"], x["e"])] = _titre_ok(x["titre_fr"])
    return out


# ---------------------------------------------------------------- lectures (fichiers de la station, mémoires existantes)
def _lire(nom):
    sc = sys.modules.get("sorties_cal")
    if not sc:
        import sorties_cal as sc
    try:
        return _d(sc._lire(nom))
    except Exception:
        return {}


def titre_cal(tmdb):
    return _d(_d(_lire("calendrier.json").get("titres")).get("serie-%d" % tmdb))


def _sonarr_titre(tmdb):
    P, d = sys.modules.get("progression"), (sys.modules.get("dispo"))
    try:
        return P._index(d, "tv").get(tmdb) if P and d else None
    except Exception:
        return None


def _eps_en_memoire(sid):
    """Liste d'épisodes que la fiche vient de lire (options.episodes_sonarr), SANS la relire : None si absente ou trop ancienne."""
    o = sys.modules.get("options")
    try:
        c = o._MEMO.get("eps:%d" % sid) if o else None
        if c and time.time() - c[0] < MEMO_FICHE_S and isinstance(c[1], tuple):
            return c[1][0]
    except Exception:
        pass
    return None


def vue(tmdb, maintenant=None):
    t = titre_cal(tmdb)
    st = _sonarr_titre(tmdb)
    suivie = bool(_d(t.get("actions")).get("deja_demande") is True or (st and st.get("monitored")))
    if not suivie:
        return {"ok": True, "type": "tv", "tmdb": tmdb, "suivie": False, "episodes": []}
    sonarr = _eps_en_memoire(st["id"]) if st and _n(st.get("id")) else None
    fr = titres_fr(_lire("fiches/serie-%d.json" % tmdb))
    L = calcul(t, fr, sonarr, None, maintenant)
    if st and any(x["code"] == "en_attente" for x in L):     # un épisode sorti manque : la file déjà gardée dit s'il est en route
        P, d = sys.modules.get("progression"), sys.modules.get("dispo")
        try:
            f = P._file(d, "tv") if P and d else None
        except Exception:
            f = None
        if isinstance(f, list):
            L = calcul(t, fr, sonarr, [q for q in f if isinstance(q, dict) and q.get("seriesId") == st.get("id")], maintenant)
    for x in L:
        x.pop("_jour", None)
    return {"ok": True, "type": "tv", "tmdb": tmdb, "suivie": True, "episodes": L, "genere": _t(_lire("calendrier.json").get("genere"))}


# ---------------------------------------------------------------- rayon de l'accueil
def rayon(pid, enfant, maintenant=None, cal=None):
    """« Prochains épisodes » : le prochain épisode pas encore sorti de chaque série du profil (calendrier seul), le plus proche d'abord."""
    cal = _d(cal if cal is not None else _lire("calendrier.json"))
    maint = maintenant or maintenant_paris()
    auj = maint.date()
    fe = sys.modules.get("filtre_enfants")
    import accueil
    L = []
    for cle, t in _d(cal.get("titres")).items():
        t = _d(t)
        m = re.fullmatch(r"serie-(\d{1,9})", str(cle))
        if not m or t.get("genre") != "tv" or not _t(t.get("titre")) or not _d(t.get("raisons")).get(pid) \
                or _d(t.get("actions")).get("deja_demande") is not True:      # séries suivies seulement
            continue
        tm = int(m.group(1))
        if enfant and (t.get("enfants") is not True or not fe or fe.refuse("tv", tm, t.get("titre"))):
            continue
        prochain = next((x for x in calcul(t, None, None, None, maint) if x["code"] == "a_venir" and x["_jour"]), None)
        if not prochain:
            continue
        c = accueil.carte(dict(t, tmdb=tm, genre="tv"))
        if not c:
            continue
        c["ligne"] = "S%d É%d · %s" % (prochain["s"], prochain["e"], quand_txt(prochain["_jour"], None, auj, avec_le=False))
        c["a_venir"] = True
        L.append((prochain["_jour"], prochain["s"], prochain["e"], c["titre"].lower(), c))
    L.sort(key=lambda x: x[:4])
    if not L:
        return None
    return {"id": "prochains-episodes", "titre": "Prochains épisodes", "raison": "Tes séries : le prochain épisode et son jour de diffusion.",
            "a_venir": True, "items": [x[4] for x in L[:RAYON_MAX]]}


def route(h):
    """Appelée par serie.route pour GET /w/serie/prochains (identifiants déjà vérifiés)."""
    import urllib.parse as u
    q = dict(u.parse_qsl(u.urlsplit(h.path).query))
    if not re.fullmatch(r"[1-9]\d{0,8}", str(q.get("tmdb", ""))):
        h.envoyer(400, {"ok": False, "message": "tmdb=<identifiant>"})
        return
    try:
        h.envoyer(200, vue(int(q["tmdb"])))
    except Exception as e:
        h.envoyer(200, {"ok": False, "message": "Prochains épisodes illisibles pour l'instant (%s)." % type(e).__name__})
