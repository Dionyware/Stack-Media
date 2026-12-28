# -*- coding: utf-8 -*-
"""retro : rétrospective façon « Wrapped » et « Santé des fichiers » de l'onglet Bilan (19/12/2026, chantier collections-20261219).
Module de media-demandes (stdlib seule), chargé par serveur.py. LECTURE SEULE : aucune requête vers la box, aucune écriture.

Sources (toutes déjà sur la station) :
  - MESURÉ : journal de visionnage data/visionnage/journal-AAAA.jsonl (scripts/journal-visionnage.py, une lecture JSON-RPC par minute au
    plus, depuis le 19/12/2026) : chaque séance avec son heure, le temps réellement vu, les reprises et revisionnages ;
  - RECONSTITUÉ : relevé Kodi de nuit data/biblio-releve.json (biblio.py) : seulement la DERNIÈRE lecture de chaque titre (date sans
    heure ; une reprise ou un revisionnage ne compte qu'une fois ; durée = durée du titre) ; utilisé pour ce qui précède le journal et
    pour ce que le journal n'a pas vu (box injoignable) ;
  - Radarr/Sonarr (cache de dispo.titres_arr) : genres, sagas, statut des séries, qualité ; distribution : data/collections/credits.json.
Profil Enfants : rien (comme le reste de l'onglet Bilan) ; les séances jouées dans un profil Kodi « enfant… » ne comptent pas pour Parent.

Routes (identifiants web) : GET /w/retro?profil=&periode=AAAA|AAAA-MM ; GET /w/integrite?profil= (rapport du contrôle d'intégrité de nuit,
data/integrite/rapport.json, écrit par scripts/integrite-biblio.py) ; GET /retro.js.
vague4-20261227 (idée n° 6, réécrite) : « affilee » dans /w/retro (jours d'affilée avec au moins un film ou un épisode, tout l'historique du
profil, ou du foyer) et GET /w/retro/letterboxd (CSV au format d'import de Letterboxd : Title, Year, tmdbID, WatchedDate, Rating10) pour le
profil courant, à partir de la donnée commune « vu » (vues.de) et des notes ; profil Enfants refusé. LECTURE SEULE, rien n'est envoyé ailleurs.
moonlight-page-20261228 (idées W1 à W3 tirées du skin Moonlight, réécrites, aucun code repris) : « par_mois » et « par_annee » dans /w/retro
(barres de l'année de la période, mois à venir masqués), « genres_inconnus » (titres de la période sans genre connu), et GET /w/retro/vus :
étagères « Vu en entier » et « En cours » du profil, calculées par bilan_box.calculer (même règle que « Mon bilan » de la télé, /api/bilan-box)."""
import csv, datetime, io, json, os, re, sys, threading, time, urllib.parse
try:   # pwa-suite-20261224 : délai de la corbeille (14 jours), lu à un seul endroit (corbeille.py)
    import corbeille
except ImportError:   # module chargé par son chemin (essais) : corbeille.py est à côté
    import importlib.util as _iu, os as _os
    _sp = _iu.spec_from_file_location("corbeille", _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "corbeille.py"))
    corbeille = _iu.module_from_spec(_sp)
    _sp.loader.exec_module(corbeille)

E = os.environ
CTX = {}
DATA = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
RELEVE = os.path.join(DATA, "biblio-releve.json")
VISIONNAGE = os.path.join(DATA, "visionnage")
CREDITS = os.path.join(DATA, "collections", "credits.json")
INTEGRITE = os.path.join(DATA, "integrite", "rapport.json")
LAISSES = os.path.join(DATA, "integrite", "laisses.json")   # sante-fichiers-20261226 (03) : « Vu, laisser comme ça », lu aussi par scripts/integrite-biblio.py
LAISSES_MAX, LAISSES_LOT = 2000, 200
SIGNALES = os.path.join(DATA, "integrite", "signalements.json")   # idees-vague2-a (26/12) : « Signaler un problème » depuis une fiche
SIGNALES_MAX, SIGNALES_JOURS = 300, 60
_VL = threading.Lock()
APP = os.path.dirname(os.path.abspath(__file__))
MOIS = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MEMO, _V = {}, threading.Lock()


def init(ctx):
    CTX.update(ctx)


def _lire(p, defaut):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError):
        return defaut


# pwa-suite-20261224 : séances d'essai (« ZZ Essai enchaînement (test Claude) », fichiers d'essai de la box sous /var/media) hors du Bilan :
# elles étaient masquées à l'affichage mais comptées dans les totaux (heures, plus longue soirée, séries les plus regardées).
ESSAI = re.compile(r"^\s*ZZ\b|\(test\b|\[essai\]", re.I)


def essai(x):
    return any(ESSAI.search(str(x.get(k) or "")) for k in ("serie", "titre"))


def journal():
    out = []
    try:
        noms = sorted(n for n in os.listdir(VISIONNAGE) if n.startswith("journal-") and n.endswith(".jsonl"))
    except OSError:
        return out
    for n in noms:
        try:
            with open(os.path.join(VISIONNAGE, n), encoding="utf-8") as f:
                for l in f:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    if isinstance(x, dict) and x.get("debut") and "enfant" not in str(x.get("profil") or "").lower() and not essai(x):
                        out.append(x)
        except OSError:
            pass
    return out


def jour(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def h_txt(minutes):
    h, m = divmod(int(round(minutes)), 60)
    return ("%d h %02d" % (h, m)) if h else "%d min" % m


def date_txt(d):
    return "%s %d %s %d" % (JOURS[d.weekday()], d.day, MOIS[d.month], d.year)


# ---------------------------------------------------------------- événements (mesurés + reconstitués), sans doublon
def evenements():
    dispo = CTX["dispo"]
    rad = {t.get("tmdbId"): t for t in dispo.titres_arr("movie")}
    son = {t.get("tmdbId"): t for t in dispo.titres_arr("tv")}
    r = _lire(RELEVE, {})
    series_k = {s.get("id"): s for s in r.get("series") or []}
    J = journal()
    f_ = sys.modules.get("foyer")       # pwa-suite-20261224 : chaque séance de la TV va au profil actif de la TV à son début (avant tout choix : Parent)
    if f_:
        try:
            J = f_.attribuer_journal(J)
        except Exception as e:
            CTX["log"]("retro (profils) : %s" % type(e).__name__)
    f_ = sys.modules.get("foyer")
    vues = _communs(f_)
    if vues:                                   # contrat « vus » : le journal ne donne plus que les séances (temps), les comptes viennent de la donnée commune
        J = [x for x in J if x.get("origine") != "marquage" and x.get("reconstitue") is not True and x.get("type") in ("movie", "episode")]
    debut_mesure = min((x["debut"] for x in J if x.get("reconstitue") is not True), default=None)
    ev, deja = [], set()
    for x in J:
        t = datetime.datetime.fromtimestamp(x["debut"])
        d = t.date()
        q = x.get("q") or {}
        rec = x.get("reconstitue") is True       # lot Cohérence (1.1) : ligne écrite au réveil de la box d'après « vu » : elle dit QUOI, jamais COMBIEN de temps
        e = {"src": "reconstitue" if rec else "mesure", "date": d, "debut": x["debut"], "fin": x.get("fin") or x["debut"], "min": 0 if rec else (x.get("vu_s") or 0) / 60,
             "type": "movie" if x.get("type") == "movie" else "episode" if x.get("type") == "episode" else "autre", "termine": bool(x.get("termine")),
             "k4": str(q.get("res") or "").lower() in ("4k", "2160", "2160p"), "dv": "dolby" in str(q.get("hdr") or ""), "atmos": None}
        e["qui"] = x.get("qui") or "parent"
        if e["type"] == "movie":
            e["tmdb"] = x.get("tmdb")
            e["titre"] = (rad.get(x.get("tmdb")) or {}).get("title") or x.get("titre")
            mi = (((rad.get(x.get("tmdb")) or {}).get("movieFile") or {}).get("mediaInfo") or {})
            e["atmos"] = any("Atmos" in (a.get("codec") or "") for a in mi.get("audioStreams") or []) if mi else None
            deja.add(("movie", x.get("tmdb"), d.isoformat()))
        elif e["type"] == "episode":
            e["serie_tmdb"] = x.get("tmdb_serie") or (x.get("tmdb") if x.get("tmdb") in son else None)      # les séances du lecteur rangent parfois la série dans « tmdb »
            e["serie"] = x.get("serie") or (son.get(x.get("tmdb_serie")) or {}).get("title")      # titre Kodi (français)
            e["se"] = (x.get("s"), x.get("e"))
            deja.add(("ep", e["serie"], x.get("s"), x.get("e"), d.isoformat()))
        else:
            e["titre"] = x.get("titre")
        e["compte"] = not vues
        ev.append(e)
    if vues:
        ids = {k: x for V in vues.values() for k, x in V["series"].items() if isinstance(k, int)}
        noms = {str(x.get("titre") or "").lower(): k for k, x in ids.items()}
        for e, x in zip(ev, J):                # la série d'une séance : « tmdb_serie », sinon « tmdb » (anciennes lignes), sinon son nom
            if e["type"] == "episode" and not e.get("serie_tmdb"):
                e["serie_tmdb"] = x.get("tmdb") if x.get("tmdb") in ids else noms.get(str(e.get("serie") or "").lower())
        return ev + _evenements_vus(vues, rad, son), debut_mesure, rad, son, r
    for f in r.get("films") or []:
        d = jour(f.get("der"))
        if not d or not f.get("vu"):
            continue
        tm = int(f["tmdb"]) if str(f.get("tmdb") or "").isdigit() else None
        if ("movie", tm, d.isoformat()) in deja:
            continue
        deja.add(("movie", tm, d.isoformat()))        # lot Cohérence (1.5) : deux fichiers du même titre dans le relevé = une seule fois
        q = f.get("q") or {}
        ev.append({"src": "reconstitue", "qui": f_.proprietaire_defaut("movie", tm) if f_ else "parent", "date": d, "debut": None, "min": f.get("min") or 0, "type": "movie", "tmdb": tm,
                   "titre": (rad.get(tm) or {}).get("title") or f.get("titre"), "termine": True, "k4": q.get("k4"), "dv": q.get("dv"), "atmos": q.get("atmos")})
    for x in r.get("episodes") or []:
        d = jour(x.get("der"))
        if not d or not x.get("vu"):
            continue
        s = series_k.get(x.get("s")) or {}
        tm = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
        nom = s.get("titre") or (son.get(tm) or {}).get("title")      # titre Kodi (français)
        if ("ep", nom, x.get("se"), x.get("ep"), d.isoformat()) in deja:
            continue
        deja.add(("ep", nom, x.get("se"), x.get("ep"), d.isoformat()))
        q = x.get("q") or {}
        ev.append({"src": "reconstitue", "qui": f_.proprietaire_defaut("tv", tm) if f_ else "parent", "date": d, "debut": None, "min": x.get("min") or 0, "type": "episode", "serie_tmdb": tm, "serie": nom,
                   "se": (x.get("se"), x.get("ep")), "termine": True, "k4": q.get("k4"), "dv": q.get("dv"), "atmos": q.get("atmos")})
    return ev, debut_mesure, rad, son, r


def _communs(f_):
    """{profil: donnée commune « vu »} (vues.de) ; {} : fichiers de la station absents, ancien calcul."""
    V = sys.modules.get("vues")
    if not V:
        return {}
    try:
        ids = [p["id"] for p in f_.liste()] if f_ and hasattr(f_, "liste") else ["parent"]
        out = {p: V.de(p) for p in dict.fromkeys(["parent"] + ids) if p != "enfants"}
        return {k: v for k, v in out.items() if v} if out.get("parent") else {}
    except Exception as e:
        print("retro (vus) : %s" % type(e).__name__, flush=True)
        return {}


def _evenements_vus(vues, rad, son):
    """Un événement par titre vu : il compte pour un, sans durée (les minutes viennent des séances mesurées). « marque » : geste ou note, pas une séance."""
    out = []
    for qui, V in vues.items():
        def ev(x, **k):
            t = x.get("quand")
            if t:
                out.append(dict({"src": "vu", "compte": True, "marque": x.get("origine") in ("marque", "note"), "qui": qui, "date": datetime.date.fromtimestamp(t), "debut": None, "min": 0,
                                 "termine": True, "k4": None, "dv": None, "atmos": None}, **k))
        for t, f in V["films"].items():
            ev(f, type="movie", tmdb=t, titre=f.get("titre") or (rad.get(t) or {}).get("title"))
        for t, s in V["series"].items():
            for k, e in s["vus_ep"].items():
                ev(e, type="episode", serie_tmdb=t if isinstance(t, int) else None, serie=s.get("titre") or (son.get(t) or {}).get("title"), se=k)
    return out


def periodes(ev):
    m, a = {}, {}
    for e in ev:
        k = e["date"].strftime("%Y-%m")
        m[k] = m.get(k, 0) + e["min"]
        a[str(e["date"].year)] = a.get(str(e["date"].year), 0) + e["min"]
    lib = lambda k: ("%s %s" % (MOIS[int(k[5:7])], k[:4])) if len(k) == 7 else "Année " + k
    return [{"cle": k, "libelle": lib(k), "heures": round(v / 60, 1)} for k, v in sorted(m.items(), reverse=True)] + \
           [{"cle": k, "libelle": lib(k), "heures": round(v / 60, 1)} for k, v in sorted(a.items(), reverse=True)]


def par_mois(ev, annee, aujourdhui):
    """[pur] moonlight-page (W2) : heures des 12 mois de « annee » ; None pour un mois à venir (barre masquée). ev : événements d'un profil."""
    m = [0.0] * 12
    for e in ev:
        if e["date"].year == annee:
            m[e["date"].month - 1] += e["min"]
    fin = 12 if annee < aujourdhui.year else 0 if annee > aujourdhui.year else aujourdhui.month
    return [{"mois": i + 1, "cle": "%d-%02d" % (annee, i + 1), "nom": MOIS[i + 1], "heures": round(v / 60, 1) if i < fin else None} for i, v in enumerate(m)]


def par_annee(ev, aujourdhui, n=12):
    """[pur] moonlight-page (W2) : heures par année, de la première année mesurée à l'année en cours (n dernières au plus)."""
    a = {}
    for e in ev:
        a[e["date"].year] = a.get(e["date"].year, 0) + e["min"]
    if not a:
        return []
    ans = list(range(max(min(a), aujourdhui.year - n + 1), aujourdhui.year + 1))
    return [{"annee": y, "cle": str(y), "heures": round(a.get(y, 0) / 60, 1)} for y in ans]


def vus_page(d, n=60):
    """[pur] moonlight-page (W1) : réponse de bilan_box.calculer -> étagères de la page. Aucune règle ici : le « vu en entier » et la liste
    « en cours » viennent tels quels de bilan_box (une seule règle pour la télé et la page). Progression : pct de la carte, sinon pos / durée."""
    def prog(x):
        p = x.get("pct")
        if isinstance(p, (int, float)) and not isinstance(p, bool) and 0 < p <= 100:
            return int(round(p))
        pos, du = x.get("pos"), x.get("duree")
        if isinstance(pos, (int, float)) and isinstance(du, (int, float)) and du > 0 and pos > 0:
            return max(1, min(99, int(round(100 * pos / du))))
        return None
    ent = []
    for x in (d.get("entiers") or [])[:n]:
        y = {k: x.get(k) for k in ("genre", "tmdb", "titre", "annee", "affiche", "quand")}
        if x.get("genre") == "movie":
            y["fois"] = int(x.get("fois") or 1)
        else:
            ep = x.get("episodes") or []
            y["episodes"] = len(ep)
            y["dernier"] = max(ep, key=lambda e: e.get("quand") or 0) if ep else None
        ent.append(y)
    enc = [{k: x.get(k) for k in ("genre", "tmdb", "titre", "annee", "affiche", "s", "e", "reste_min")} for x in (d.get("en_cours") or [])[:n]]
    for y, x in zip(enc, d.get("en_cours") or []):
        y["pct"] = prog(x)
    t = d.get("totaux") or {}
    return {"ok": True, "profil": d.get("profil"), "nom": d.get("nom"), "depuis": d.get("depuis"), "entiers": ent, "en_cours": enc,
            "totaux": {"films": int(t.get("films") or 0), "series": int(t.get("series") or 0), "episodes": int(t.get("episodes") or 0), "en_cours": len(d.get("en_cours") or [])}}


def bilan_vus(profil):
    """GET /w/retro/vus : rien pour le profil Enfants (comme tout l'onglet Bilan) ; sinon bilan_box.calculer du profil de données."""
    f_, B = sys.modules.get("foyer"), sys.modules.get("bilan_box")
    qui = (f_.donnees(profil) if f_ else None) or "parent"
    if profil == "enfants" or (f_ and f_.enfant(qui)):
        return {"absent": True}
    if not B:
        return {"ok": False, "indisponible": True}
    return vus_page(B.calculer(qui))


def poster(t):
    try:
        return sys.modules["portail"]._affiche_arr(t) if t else ""
    except Exception:
        return ""


def separer(ev):
    """-> (tele, marque), deux tests sur un événement COMPTÉ. Regardé à la télé : séance terminée suivie par la station, ou lecture relevée par la
    télé. Marqué vu : geste ou note, sans séance. Les deux ne sont jamais mélangés à l'écran (Bilan, « Ton visionnage »)."""
    cle = lambda e: (e.get("qui") or "parent", e["type"], e.get("tmdb") or e.get("titre")) if e["type"] == "movie" else (e.get("qui") or "parent", e["type"], e.get("serie_tmdb") or e.get("serie"), tuple(e.get("se") or ()))
    S = {cle(e) for e in ev if e["type"] != "autre" and not e.get("marque") and (e.get("compte", True) or e.get("termine"))}
    return (lambda e: bool(e.get("compte", True)) and cle(e) in S), (lambda e: bool(e.get("compte", True)) and cle(e) not in S)


def calcul(cle, qui=None):
    """qui : profil de données (Bilan du profil) ; None : vue « Foyer » (tout le monde). Le relevé Kodi (reconstitué) est à Parent."""
    ev, debut_mesure, rad, son, r = evenements()
    P = [e for e in ev if e["date"].strftime("%Y-%m" if len(cle) == 7 else "%Y") == cle and (qui is None or e.get("qui", "parent") == qui)]
    total = sum(e["min"] for e in P)
    mes = sum(e["min"] for e in P if e["src"] == "mesure")
    films, series, real, act, genres, sag = {}, {}, {}, {}, {}, {}
    real_f, act_f = {}, {}     # moonlight-suivis-20261228 : nom -> titres distincts (un réalisateur ou un acteur « le plus vu » demande au moins 2 films sur l'année ; règle repris de Moonlight 4.0.0 (Skolven), plugin.video.moonlight/resources/lib/lum/retro.py, star())
    sans_genre = set()      # moonlight-page (W3) : titres de la période dont aucun genre n'est connu
    cr = _lire(CREDITS, {})
    tele, marque = separer(ev)
    for e in P:
        if e["type"] == "movie" and e.get("tmdb"):
            f = films.setdefault(e["tmdb"], {"type": "movie", "tmdb": e["tmdb"], "titre": e.get("titre"), "fois": 0, "min": 0, "mf": 0, "tele": 0, "marques": 0})
            f["fois"] += 1 if e.get("compte", True) and (e["termine"] or e["src"] == "reconstitue") else 0
            f["tele"] += tele(e)
            f["marques"] += marque(e)
            f["mf"] += 1 if (e["termine"] and e["src"] == "mesure") else 0      # pwa-suite-20261224 : lectures complètes MESURÉES (film revu)
            f["min"] += e["min"]
            t = rad.get(e["tmdb"]) or {}
            c = cr.get(str(e["tmdb"])) or {}
            for n in c.get("r") or []:
                real[n] = real.get(n, 0) + e["min"]
                real_f.setdefault(n, set()).add(e["tmdb"])
            for n in (c.get("a") or [])[:4]:
                act[n] = act.get(n, 0) + e["min"]
                act_f.setdefault(n, set()).add(e["tmdb"])
            for g in t.get("genres") or []:
                genres[g] = genres.get(g, 0) + e["min"]
            if not t.get("genres") and e.get("compte", True):
                sans_genre.add(("movie", e["tmdb"]))
            col = t.get("collection") or {}
            if col.get("title"):
                s = sag.setdefault(col["title"], {"nom": re.sub(r"\s*(Collection|Saga)$", "", col["title"]).strip(), "titres": []})
                if t.get("title") not in s["titres"]:
                    s["titres"].append(t.get("title"))
        elif e["type"] == "episode" and e.get("serie"):
            s = series.setdefault(e.get("serie_tmdb") or e["serie"], {"type": "tv", "titre": e["serie"], "tmdb": e.get("serie_tmdb"), "episodes": 0, "min": 0, "tele": 0, "marques": 0})
            s["episodes"] += 1 if e.get("compte", True) else 0
            s["tele"] += tele(e)
            s["marques"] += marque(e)
            s["min"] += e["min"]
            for g in (son.get(e.get("serie_tmdb")) or {}).get("genres") or []:
                genres[g] = genres.get(g, 0) + e["min"]
            if not (son.get(e.get("serie_tmdb")) or {}).get("genres") and e.get("compte", True):
                sans_genre.add(("tv", e.get("serie_tmdb") or e["serie"]))
    g_ = sys.modules.get("gouts")
    gfr = {}
    for g, m in genres.items():
        for n in (g_.genres_canon([g]) if g_ and hasattr(g_, "genres_canon") else [g]):
            gfr[n] = gfr.get(n, 0) + m
    tg = sum(gfr.values()) or 1
    # parts image/son : sur les minutes dont la qualité est connue
    def part(k):
        conn = [e for e in P if e.get(k) is not None]
        m = sum(e["min"] for e in conn)
        return round(100 * sum(e["min"] for e in conn if e.get(k)) / m) if m else None
    # plus longue soirée (de 06:00 à 06:00) : séances mesurées à l'heure près ; reconstitué : par date
    # moonlight-suivis-20261228 (repris de Moonlight 4.0.0 (Skolven), plugin.video.moonlight/resources/lib/lum/retro.py, LONG_DAY l. 17 et l. 119-128) : au-delà de 16 h par jour, ce ne sont pas des heures devant l'écran
    # mais des titres cochés « vus » d'un coup ou une date de relevé qui empile tout ; ce jour-là ne peut pas être « la plus longue soirée » (le total, lui, est inchangé)
    SOIREE_MAX_MIN = 16 * 60
    soirs = {}
    for e in P:
        if not e["min"]:
            continue
        if e["src"] == "mesure":
            k = (datetime.datetime.fromtimestamp(e["debut"]) - datetime.timedelta(hours=6)).date()
        else:
            k = e["date"]
        s = soirs.setdefault(k, {"min": 0, "titres": [], "mesure": True, "debut": None, "fin": None})
        s["min"] += e["min"]
        s["mesure"] = s["mesure"] and e["src"] == "mesure"   # pwa-suite-20261224 (cohérence, constat 9) : « mesurée » seulement si tout l'est
        nom = e.get("titre") if e["type"] != "episode" else "%s (S%d · É%d)" % (e.get("serie"), e["se"][0] or 0, e["se"][1] or 0)   # audits-20261227 (constat 16) : une seule écriture à l'écran
        if nom and nom not in s["titres"]:
            s["titres"].append(nom)
        if e.get("debut"):
            s["debut"] = min(s["debut"] or e["debut"], e["debut"])
            s["fin"] = max(s["fin"] or 0, e.get("fin") or e["debut"])
    soirs = {k: v for k, v in soirs.items() if v["min"] <= SOIREE_MAX_MIN}
    soiree = None
    if soirs and max(v["min"] for v in soirs.values()) >= 60:      # moonlight-suivis-20261228 : pas de bloc sous une heure (seuil de 1 h, repris de Moonlight 4.0.0 (Skolven), plugin.video.moonlight/resources/lib/lum/retro.py, l. 90)
        k, s = max(soirs.items(), key=lambda kv: kv[1]["min"])
        soiree = {"date": k.isoformat(), "date_txt": date_txt(k), "duree": h_txt(s["min"]), "min": round(s["min"]), "titres": s["titres"][:8],
                  "mesure": s["mesure"], "horaire": ("de %s à %s" % (time.strftime("%H:%M", time.localtime(s["debut"])), time.strftime("%H:%M", time.localtime(s["fin"]))))
                  if s["debut"] and s["mesure"] else ""}   # horaire seulement si toute la soirée est mesurée
    # séries terminées / abandonnées (relevé Kodi : épisodes vus / total, dernière lecture)
    aujourd = datetime.date.today()
    fin_p = lambda d: d and d.strftime("%Y-%m" if len(cle) == 7 else "%Y") == cle
    term, aband = [], []
    f_ = sys.modules.get("foyer")
    for s in r.get("series") or []:
        if qui is not None:   # pwa-suite-20261224 : relevé Kodi à Parent, sauf titre attribué à un autre profil par une règle
            tm_ = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
            if (f_.proprietaire_defaut("tv", tm_) if f_ else "parent") != qui:
                continue
        d = jour(s.get("der"))
        if not fin_p(d):
            continue
        tm = int(s["tmdb"]) if str(s.get("tmdb") or "").isdigit() else None
        t = son.get(tm) or {}
        nom = s.get("titre") or t.get("title")
        if s.get("total") and s.get("vus", 0) >= s["total"]:
            term.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "episodes": s["total"], "statut": "série terminée" if t.get("status") == "ended" else "à jour"})
        elif 0 < s.get("vus", 0) < (s.get("total") or 0) and (aujourd - d).days >= 60:
            aband.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "vus": s["vus"], "total": s["total"], "der": d.strftime("%d/%m/%Y")})
    V_ = _communs(f_).get(qui or "parent")
    if V_:                                     # même donnée que la fiche : « 29 sur 89 », et la suite dite telle quelle
        term, aband = [], []
        for tm, s in V_["series"].items():
            d = datetime.date.fromtimestamp(s["quand"]) if s.get("quand") else None
            t, p = son.get(tm) or {}, s.get("prochain") or {}
            if not fin_p(d):
                continue
            nom = s.get("titre") or t.get("title")
            if s.get("finie"):
                term.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "episodes": s.get("vus_presents") or len(s["vus_ep"]),
                             "statut": "suite pas encore chez toi" if p.get("etat") == "pas_chez_toi" else "série terminée" if t.get("status") == "ended" else "à jour"})
            elif (aujourd - d).days >= 60:
                aband.append({"type": "tv", "titre": nom, "tmdb": tm, "poster": poster(t), "vus": s.get("vus_presents") or 0, "total": s.get("presents") or 0, "der": d.strftime("%d/%m/%Y")})
    # contre-examen-20261228 : la règle des 2 films filtre AVANT de garder les n premiers (sinon un réalisateur de 2 films classé 6e disparaissait
    # derrière 5 réalisateurs d'un seul film, retirés ensuite : bloc vide ou incomplet)
    top = lambda dct, n, vu=None: [{"nom": k, "heures": round(v / 60, 1)} for k, v in sorted(dct.items(), key=lambda kv: -kv[1])
                                   if v > 0 and (vu is None or len(vu.get(k) or ()) >= 2)][:n]
    if len(cle) != 4:       # sur un mois, un seul film suffit ; sur l'année, il en faut deux pour parler d'un « plus vu »
        real_f = act_f = None
    # un essai de moins de 10 minutes sans épisode ni film terminé n'est pas « regardé » (« 0 épisode ») ; son temps reste dans le total
    vrai = lambda x: x["tele"] or x["marques"] or x["min"] >= 10
    ftop = sorted((f for f in films.values() if vrai(f)), key=lambda f: (-(f["tele"] or f["min"] >= 10), -f["fois"], -f["min"]))
    stop = sorted((s for s in series.values() if vrai(s)), key=lambda s: (-s["min"], -s["tele"], -s["episodes"]))
    for x, L in [(f, rad) for f in ftop] + [(s, son) for s in stop]:
        x["poster"] = poster(L.get(x["tmdb"]))
        x["duree"] = h_txt(x["min"]) if x["min"] >= 1 else ""
        x["heures"] = round(x.pop("min") / 60, 1)
    a_part = [dict(x) for x in ftop + stop if x["marques"]][:12]
    ftop, stop = ftop[:8], stop[:8]
    jours_actifs = len({e["date"] for e in P if not e.get("marque")})
    nb = lambda t, f: sum(1 for e in P if e["type"] == t and f(e))
    lib = ("%s %s" % (MOIS[int(cle[5:7])], cle[:4])) if len(cle) == 7 else "l'année " + cle
    return {"periode": cle, "libelle": lib, "type": "mois" if len(cle) == 7 else "annee", "heures": round(total / 60, 1), "duree": h_txt(total),
            "heures_mesurees": round(mes / 60, 1), "heures_reconstituees": round((total - mes) / 60, 1),
            "n_films": sum(1 for e in P if e["type"] == "movie" and e.get("compte", True)), "n_episodes": sum(1 for e in P if e["type"] == "episode" and e.get("compte", True)), "jours_actifs": jours_actifs,
            "tele": {"films": nb("movie", tele), "episodes": nb("episode", tele)}, "marques": {"films": nb("movie", marque), "episodes": nb("episode", marque), "titres": a_part},
            "films": ftop, "series": stop, "realisateurs": top(real, 5, real_f), "acteurs": top(act, 6, act_f),
            "genres": [{"nom": g, "pct": round(100 * m / tg)} for g, m in sorted(gfr.items(), key=lambda kv: -kv[1])[:6] if m > 0],
            "genres_inconnus": len(sans_genre),
            "parts": {"k4": part("k4"), "dv": part("dv"), "atmos": part("atmos")},
            "sagas": sorted(sag.values(), key=lambda s: -len(s["titres"]))[:6], "series_terminees": term[:10], "series_abandonnees": aband[:10],
            # sans « type » : le récap montre cette affiche en grand, l'image locale de 342 points y serait floue
            "revus": [{"tmdb": f["tmdb"], "titre": f["titre"], "fois": f["mf"], "poster": poster(rad.get(f["tmdb"]))}
                      for f in sorted(films.values(), key=lambda f: -f["mf"]) if f["mf"] >= 2][:3],
            "soiree": soiree, "mesure_depuis": time.strftime("%d/%m/%Y à %H:%M", time.localtime(debut_mesure)) if debut_mesure else None,
            "releve": r.get("maj")}


def perso(qui, c):
    """pwa-suite-20261224 : ce qui est propre au profil dans le Bilan : ses notes et ses demandes (période c)."""
    out = {"notes": {"adore": 0, "aime": 0, "naime": 0}, "demandes": 0}
    N, f_ = sys.modules.get("notes"), sys.modules.get("foyer")
    ids = [p["id"] for p in f_.liste()] if (f_ and qui is None) else [qui or "parent"]
    for pid in ids:
        try:
            for n in (N.toutes(pid) if N else {}).values():
                e = int(n.get("etoiles") or 0)
                k = "adore" if e >= 5 else "aime" if e >= 4 else "naime" if 0 < e <= 2 else None
                if k:
                    out["notes"][k] += 1
        except Exception:
            pass
    if f_:
        try:
            with open(f_.chemin("demandes-par.jsonl"), encoding="utf-8") as fh:
                for l in fh:
                    try:
                        x = json.loads(l)
                    except ValueError:
                        continue
                    if (qui is None or x.get("profil") == qui) and time.strftime("%Y-%m" if len(c) == 7 else "%Y", time.localtime(x.get("t") or 0)) == c:
                        out["demandes"] += 1
        except OSError:
            pass
    return out


def retro(profil, cle=None, qui="?"):
    if profil == "enfants":
        return {"absent": True}
    f_ = sys.modules.get("foyer")
    if qui == "?":
        qui = f_.donnees(profil) if f_ else None
    def f():
        ev = evenements()[0]
        evq = [e for e in ev if qui is None or e.get("qui", "parent") == qui]
        pers = periodes(evq)
        c = cle if cle and re.fullmatch(r"\d{4}(-\d{2})?", cle) else datetime.date.today().strftime("%Y-%m")
        d = calcul(c, qui)
        d["periodes"] = pers
        auj = datetime.date.today()      # moonlight-page (W2) : barres de l'année de la période et des années
        d["par_mois"], d["par_annee"] = par_mois(evq, int(c[:4]), auj), par_annee(evq, auj)
        d["vue"] = "foyer" if qui is None else "profil"
        d["qui"] = qui
        d["qui_nom"] = ((f_.trouver(qui) or {}).get("nom") if (f_ and qui) else None) or ("Foyer" if qui is None else qui)
        d["perso"] = perso(qui, c)
        d["affilee"] = affilee(qui, ev)
        d["methode"] = "Le temps est celui vraiment passé devant la télé. Un titre marqué « vu » ou noté compte comme vu, sans temps."
        if d["heures_reconstituees"]:
            d["methode"] += " Avant ce suivi, la durée du titre est comptée une fois, à sa dernière lecture."
        return d
    k = "retro:%s:%s" % (cle or "", qui or "*foyer")
    with _V:
        c = _MEMO.get(k)
        if c and time.time() - c[0] < 120:
            return c[1]
    v = f()
    with _V:
        _MEMO[k] = (time.time(), v)
        if len(_MEMO) > 50:
            _MEMO.clear()
    return v


# ---------------------------------------------------------------- vague4-20261227 : jours d'affilée et export Letterboxd
def jour_regarde(e):
    """Un événement fait-il d'un jour un jour « regardé » ? Film ou épisode : séance mesurée finie ou d'au moins 10 min, lecture relevée
    par la télé, ou titre vu suivi par la station. Un geste « vu » ou une note (souvent bien après la séance) ne date rien."""
    if e.get("type") not in ("movie", "episode") or e.get("marque"):
        return False
    if e.get("src") == "mesure":
        return bool(e.get("termine")) or (e.get("min") or 0) >= 10
    return True


def series_jours(jours, aujourdhui=None):
    """jours : dates (datetime.date) -> {actuelle, record, record_fin, total}. La série en cours compte jusqu'à hier : elle ne tombe à 0
    que si ni aujourd'hui ni hier n'ont de visionnage."""
    J = sorted(set(jours))
    a = aujourdhui or datetime.date.today()
    rec, fin, n, prec = 0, None, 0, None
    for d in J:
        n = n + 1 if prec and (d - prec).days == 1 else 1
        if n >= rec:
            rec, fin = n, d
        prec = d
    act = n if J and (a - J[-1]).days <= 1 else 0
    return {"actuelle": act, "record": rec, "record_fin": fin.isoformat() if fin else None, "total": len(J)}


def affilee(qui, ev=None):
    ev = evenements()[0] if ev is None else ev
    d = series_jours(e["date"] for e in ev if (qui is None or e.get("qui", "parent") == qui) and jour_regarde(e))
    pl = lambda n: "%d jour%s" % (n, "s" if n > 1 else "")
    if d["actuelle"] >= 2:
        d["phrase"] = "%s d'affilée en ce moment" % pl(d["actuelle"])
    elif d["actuelle"] == 1:
        d["phrase"] = "Regardé aujourd'hui ou hier : la série commence"
    else:
        d["phrase"] = "Pas de visionnage hier ni aujourd'hui"
    if d["record"] >= 2:
        f = datetime.date.fromisoformat(d["record_fin"])
        d["record_txt"] = "Record : %s d'affilée, jusqu'au %s" % (pl(d["record"]), date_txt(f))
    return d


LB_DATES = ("tele", "journal")        # origines qui datent vraiment la séance (geste « vu », note, lot : date du geste, pas du film)


def letterboxd_lignes(V, notes, rad=None):
    """V : vues.de(pid) ; notes : notes.toutes(pid) ; rad : {tmdb: titre Radarr}. -> lignes [Title, Year, tmdbID, WatchedDate, Rating10],
    une par film vu ou noté, les plus récents d'abord. WatchedDate vide quand la date n'est pas celle du visionnage (Letterboxd marque
    alors le film vu sans l'inscrire au journal)."""
    rad = rad or {}
    out = {}
    for t, f in ((V or {}).get("films") or {}).items():
        if not isinstance(t, int) or t <= 0 or not isinstance(f, dict):
            continue
        r = rad.get(t) or {}
        q = f.get("quand") if isinstance(f.get("quand"), (int, float)) else 0
        out[t] = {"titre": f.get("titre") or r.get("title") or "", "annee": f.get("annee") or r.get("year") or "", "quand": q,
                  "date": datetime.date.fromtimestamp(q).isoformat() if q and f.get("origine") in LB_DATES else "", "note": ""}
    for (g, t), n in (notes or {}).items():
        if g != "movie" or not isinstance(t, int) or t <= 0:
            continue
        e = int(n.get("etoiles") or 0) if isinstance(n, dict) else 0
        if not 1 <= e <= 5:
            continue
        r = rad.get(t) or {}
        x = out.setdefault(t, {"titre": n.get("titre") or r.get("title") or "", "annee": n.get("annee") or r.get("year") or "",
                               "quand": n.get("quand") or 0, "date": "", "note": ""})
        x["note"] = str(2 * e)
    L = sorted(out.items(), key=lambda kv: -(kv[1]["quand"] if isinstance(kv[1]["quand"], (int, float)) else 0))
    return [[x["titre"], str(x["annee"]) if str(x["annee"]).isdigit() else "", str(t), x["date"], x["note"]] for t, x in L]


def letterboxd_csv(lignes):
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\r\n")
    w.writerow(["Title", "Year", "tmdbID", "WatchedDate", "Rating10"])
    w.writerows(lignes)
    return b.getvalue()


def route_letterboxd(h, profil):
    f_ = sys.modules.get("foyer")
    qui = (f_.donnees(profil) if f_ else None) or "parent"
    try:
        enfant = profil == "enfants" or _enfants(h) or bool(f_ and f_.enfant(qui))
    except Exception:
        enfant = True
    if enfant:
        h.envoyer(403, {"ok": False, "message": "Réservé aux profils adultes."})
        return True
    V_, N = sys.modules.get("vues"), sys.modules.get("notes")
    try:
        V = V_.de(qui) if V_ else None
        notes = N.toutes(qui) if N else {}
        rad = {t.get("tmdbId"): t for t in CTX["dispo"].titres_arr("movie")} if CTX.get("dispo") else {}
    except Exception as e:
        CTX["log"]("retro (letterboxd) : %s" % type(e).__name__)
        h.envoyer(502, {"ok": False, "message": "Export indisponible pour l'instant."})
        return True
    h.envoyer(200, letterboxd_csv(letterboxd_lignes(V, notes, rad)).encode("utf-8"), "text/csv; charset=utf-8")
    return True


# ---------------------------------------------------------------- « Ton mois » (idée C, 26/12/2026)
def marquants(d, notes_mois, n=3):
    """[pur] Les n titres les plus marquants du mois, avec une affiche : notes « J'adore » / « J'aime », séries terminées, films revus,
    temps passé. Un titre noté « Je n'aime pas » n'est pas mis en avant. d : calcul(mois, qui) ; notes_mois : {(genre, tmdb): étoiles}."""
    P = {}

    def pt(genre, x, v):
        t = x.get("tmdb")
        if not isinstance(t, int) or isinstance(t, bool) or not t:
            return
        k = (genre, t)
        y = P.setdefault(k, {"type": genre, "tmdb": t, "titre": x.get("titre") or "", "poster": "", "score": 0.0})
        y["score"] += v
        if not y["poster"] and isinstance(x.get("poster"), str) and re.match(r"(https://|/w/img/)", x["poster"]):
            y["poster"] = x["poster"]
    for f in d.get("films") or []:
        pt("movie", f, min(float(f.get("heures") or 0), 4) + (1 if f.get("tele") else 0) + (3 if (f.get("fois") or 0) >= 2 else 0))
    for x in d.get("series") or []:
        pt("tv", x, min(float(x.get("heures") or 0), 5) + min((x.get("tele") or x.get("episodes") or 0) / 4.0, 2))
    for x in d.get("series_terminees") or []:
        pt("tv", x, 4)
    for x in d.get("revus") or []:
        pt("movie", x, 2)
    for k, y in P.items():
        e = notes_mois.get(k) or 0
        y["score"] += 6 if e >= 5 else 3 if e == 4 else 0
        if 0 < e <= 2:
            y["score"] = -1
    L = sorted((y for y in P.values() if y["poster"] and y["score"] > 0 and not ESSAI.search(y["titre"] or "")), key=lambda y: -y["score"])
    return [{"type": y["type"], "tmdb": y["tmdb"], "titre": y["titre"], "poster": y["poster"]} for y in L[:n]]


def ton_mois(profil, maintenant=None):
    """En tête du Bilan du profil courant : temps devant la télé, séries terminées, genres les plus vus et trois affiches marquantes du mois
    en cours. LECTURE SEULE, à partir du calcul du Bilan (état vu, notes, séances et reprises). Rien à dire : {ok, vide: True} (pas de carte vide)."""
    vide = {"ok": True, "vide": True}
    if profil == "enfants":
        return vide
    f_ = sys.modules.get("foyer")
    qui = (f_.donnees(profil) if f_ else None) or "parent"
    if f_ and f_.enfant(qui):
        return vide
    t = time.time() if maintenant is None else maintenant
    cle = time.strftime("%Y-%m", time.localtime(t))
    d = retro(profil, None if maintenant is None else cle, qui)      # même calcul (et même mémoire de 2 min) que le Bilan du mois en cours
    if not isinstance(d, dict) or d.get("absent"):
        return vide
    N, notes_mois = sys.modules.get("notes"), {}
    try:
        for k, x in (N.toutes(qui) if N else {}).items():
            q = x.get("quand")
            if isinstance(q, (int, float)) and time.strftime("%Y-%m", time.localtime(q)) == cle:
                notes_mois[k] = int(x.get("etoiles") or 0)
    except Exception:
        pass
    m = float(d.get("heures") or 0) * 60
    term = [x.get("titre") for x in d.get("series_terminees") or [] if x.get("titre") and not ESSAI.search(x["titre"])]
    genres = [g["nom"] for g in d.get("genres") or [] if g.get("nom") and (g.get("pct") or 0) >= 5][:3]
    aff = marquants(d, notes_mois)
    if not (m >= 1 or term or aff):
        return vide
    mois = MOIS[int(cle[5:7])]
    return {"ok": True, "vide": False, "periode": cle, "mois": mois, "qui": qui, "duree": (d.get("duree") or h_txt(m)) if m >= 1 else "",
            "series_terminees": term[:5], "n_series_terminees": len(term), "genres": genres if (m >= 1 or term) else [], "marquants": aff}


def integrite(profil):
    if profil == "enfants":
        return {"absent": True}
    d = _lire(INTEGRITE, {})
    if not d:
        return {"pret": False, "message": "Premier contrôle des fichiers la nuit prochaine (01:15, faible priorité)."}
    for p in d.get("problemes") or []:   # pwa-suite-20261224 : libellé court et clair pour les sous-titres générés
        if isinstance(p, dict) and (p.get("genere") or "reconnaissance de la parole" in str(p.get("texte") or "")):
            p["texte"] = "Sous-titres en français généré seulement (pas encore de vrai sous-titre français)"
            p["proposition"] = "Rien à faire : la recherche d'un vrai sous-titre français continue toute seule"
    if isinstance(d.get("garde_fous"), str):   # audit E8 : la station remplace la nuit certaines versions de langue : ne pas dire le contraire
        d["garde_fous"] = d["garde_fous"].replace("Rien n'est supprimé ni remplacé automatiquement.",
                                                  "Rien n'est supprimé. Une version dans la mauvaise langue peut être remplacée la nuit ; l'ancienne va dans la corbeille (" + corbeille.phrase() + ").")
    try:   # idees-vague2-a : signalements faits depuis une fiche, « à traiter » jusqu'à « Laisser comme ça »
        ajouter_signales(d)
    except Exception as e:
        CTX.get("log", print)("integrite : signalés %s" % type(e).__name__)
    try:   # sante-fichiers-20261226 (03) : « laissés comme ça » : passent en « pour information » tout de suite (sans attendre la nuit)
        laisses = appliquer_laisses(d)
    except Exception as e:
        laisses = []
        CTX.get("log", print)("integrite : laissés %s" % type(e).__name__)
    try:   # sante-fichiers-20261226 : des mots de tous les jours, quel que soit le relevé de la nuit (ancien ou nouveau)
        sf_mots(d)
        d["sf"]["laisses"] = laisses
    except Exception as e:
        CTX.get("log", print)("integrite : mots %s" % type(e).__name__)
    return d


# ---------------------------------------------------------------- sante-fichiers-20261226 : « Santé des fichiers » en mots
# Le relevé de nuit (scripts/integrite-biblio.py) garde ses champs (texte, proposition, fichier…) : d'autres scripts les lisent.
# La route ajoute des champs propres à l'écran : jamais de nom de fichier, de groupe, de {tmdb-…}, de nom de service ni de sigle.
# Aucune action n'est ajoutée : seule la fiche du titre est proposée (aucune recherche ni prise de version, aucune suppression).
SF_CAT = {   # catégorie -> (libellé, puce courte, « surtout … », « rien à signaler pour … »)
    "lien-casse": ("Lien de lecture en ligne cassé", "Lien cassé", "des liens de lecture cassés", "les liens de lecture"),
    "illisible": ("Fichier illisible", "Illisible", "des fichiers illisibles", "les fichiers illisibles"),
    "tronque": ("Fichier coupé avant la fin", "Coupé", "des fichiers coupés", "les fichiers coupés"),
    "duree": ("Durée différente de celle annoncée", "Durée", "des durées différentes de celles annoncées", "les durées"),
    "audio": ("Langue du son à revoir", "Langue du son", "des langues du son à revoir", "les langues du son"),
    "sous-titres": ("Sous-titres français manquants", "Sous-titres manquants", "des sous-titres français manquants", "les sous-titres manquants"),
    "desynchro": ("Sous-titres peut-être décalés", "Sous-titres décalés", "des sous-titres peut-être décalés", "les sous-titres décalés"),
    "doublon": ("Fichier en double", "En double", "des fichiers en double", "les doublons"),
    "signale": ("Signalé depuis une fiche", "Signalé", "des problèmes signalés depuis une fiche", "les signalements"),
}
SF_LANGUES = {"eng": "anglais", "fre": "français", "fra": "français", "jpn": "japonais", "ger": "allemand", "deu": "allemand",
              "chi": "chinois", "zho": "chinois", "rus": "russe", "spa": "espagnol", "ita": "italien", "kor": "coréen", "por": "portugais",
              "dut": "néerlandais", "nld": "néerlandais", "swe": "suédois", "dan": "danois", "nor": "norvégien", "fin": "finnois",
              "pol": "polonais", "hin": "hindi", "ara": "arabe", "tur": "turc", "heb": "hébreu", "tha": "thaï", "cze": "tchèque",
              "hun": "hongrois", "gre": "grec", "und": "sans langue indiquée", "zxx": "sans parole", "mul": "plusieurs langues"}
_SF_REMPL = [   # (motif, remplacement) : dernier filet sur tout texte montré
    (r"⬆\ufe0f?\s*", ""), (r"\{(?:tmdb|imdb|tvdb)-[^}]*\}", ""), (r"\[[^\]]*\]", ""),
    (r"[^\s«»:;,()]*\.(?:mkv|mp4|avi|m4v|m2ts|ts|wmv|srt|ass|ssa|sub|idx|sup|nfo)\b", "le fichier"),
    (r"(?i)\b(?:x26[45]|h\.?26[45]|hevc|avc|xvid|divx|remux|web-?dl|webrip|bluray|bdrip|hdtv|sdtv|truehd|atmos|dts(?:-hd)?|ac3|e-?ac-?3|aac|flac|mp3|10bit|8bit)\b", ""),
    (r"(?i)\bchez alldebrid\b", "en ligne"), (r"(?i)\balldebrid\b", "le service de lecture en ligne"),
    (r"(?i)\btmdb annonce\b", "la durée annoncée est de"), (r"(?i)\bfiche tmdb\b", "fiche du film"), (r"(?i)\btmdb\b", "la fiche du film"),
    (r"(?i)\bbazarr\b", "la recherche de sous-titres"), (r"(?i)\b(?:radarr|sonarr)(?:/(?:radarr|sonarr))?\b", "la station"),
    (r"(?i)\bkodi\b", "la télé"), (r"(?i)\bjellyfin\b", "la station"), (r"(?i)\bplex\b", "la station"), (r"(?i)\bffprobe\b", "la lecture du fichier"),
    (r"\bVOSTFR\b", "langue d'origine sous-titrée en français"), (r"(?i)\bmulti\b", "français et langue d'origine"),
    (r"\bST FR\b", "sous-titres français"), (r"\bsous-titres FR\b", "sous-titres français"), (r"\bFR\b", "français"),
    (r"\bVF\b", "français"), (r"\bVO\b", "langue d'origine"), (r"\bi/s\b", "images par seconde"),
    (r"\s+([,.)])", r"\1"), (r"\(\s*\)", ""), (r"\s{2,}", " "),
]


def sf_net(t):
    """Texte montré à l'écran : sans nom de fichier, groupe, {tmdb-…}, nom de service, sigle ni « ⬆ »."""
    t = str(t or "")
    for m, r in _SF_REMPL:
        t = re.sub(m, r, t)
    return t.strip(" -·;,")


def _sf_langues(txt):
    l = [SF_LANGUES.get(c.strip().lower(), "") for c in re.split(r"[,+/ ]+", txt or "") if c.strip()]
    l = [x for x in dict.fromkeys(l) if x]
    return ", ".join(l)


def _sf_phrase(p):
    """Phrase du signalement, en mots. Reconnaît les textes connus du relevé ; sinon filet sf_net."""
    t = str(p.get("texte") or "")
    pistes = re.search(r"\(pistes : ([^)]*)\)", t)
    lp = _sf_langues(pistes.group(1)) if pistes else ""
    en = (" Langues présentes : %s." % lp) if lp else ""
    cat = p.get("cat")
    if cat == "signale":
        return sf_net(t) or "Problème signalé."
    if p.get("genere") or "reconnaissance de la parole" in t or t.startswith("Sous-titres en français généré"):
        return "Seulement des sous-titres français faits par la machine, pas encore de vrais sous-titres français."
    if cat == "audio":
        if t.startswith("VF absente d'un dessin animé"):
            return "Pas de son en français : les enfants ne peuvent pas le regarder." + en
        if t.startswith("ni japonais ni VF"):
            return "Ni japonais ni français." + en
        m = re.match(r"VO \((\w+)\) absente", t)
        if m:
            return "En français seulement, sans la langue d'origine (%s). C'est admis par tes règles." % (SF_LANGUES.get(m.group(1), "autre langue"))
        if t.startswith("japonais absent"):
            return "En français, sans le japonais. C'est admis" + (" : les enfants le regardent en français." if "Enfants" in t else " par tes règles.")
        if t.startswith("MULTi incomplet"):
            return "En français seulement : la langue d'origine manque."
    if cat == "sous-titres":
        if "Rien à chercher" in t or "décision déjà prise" in t:
            return "Pas de sous-titres français : ce titre est réglé pour ne pas en chercher (texte déjà dans l'image ou version en français). Décision déjà prise."
        if "anglais présents" in t:
            return "Pas de sous-titres français ; des sous-titres anglais sont là. C'est admis par tes règles."
        if "VF présente" in t:
            return "Pas de sous-titres français, mais le son en français est là. C'est admis par tes règles."
        if t.startswith("ni VF ni sous-titres"):
            return "Ni son en français, ni sous-titres français ou anglais." + en
        if "fichier lui-même" in t:
            return "Pas de sous-titres français, et la langue du son ne va pas non plus."
    if cat == "desynchro":
        m = re.search(r"dernier sous-titre à ([\d:]+) pour une vid.o de ([\d:]+)", t)
        if m:
            fin = " : les sous-titres défilent sans doute à une autre vitesse que l'image." if "cadence" in t else " : sous-titres décalés ou faits pour une autre version."
            return "Le dernier sous-titre arrive à %s pour une vidéo de %s%s" % (m.group(1), m.group(2), fin)
        m = re.search(r"s'arrête à (\d+) %", t)
        if m:
            return "Les sous-titres s'arrêtent à %s %% de la vidéo : incomplets ou faits pour une autre version." % m.group(1)
    if cat == "duree":
        m = re.search(r"fichier de (.+?), TMDb annonce (.+?) \(", t)
        if m:
            return "Le fichier dure %s ; la durée annoncée est de %s%s" % (m.group(1), m.group(2),
                   " : sans doute une version longue." if "version longue" in t else " : coupé, autre montage ou fichier incomplet.")
        m = re.search(r"épisode de (.+?) pour (.+?) attendues", t)
        if m:
            return "L'épisode dure %s pour %s attendues." % (m.group(1), m.group(2))
    if cat == "lien-casse":
        return "Le fichier n'est plus disponible en ligne." if "n'existe plus" in t else "Le lien vers le fichier est cassé."
    if cat == "illisible":
        if t.startswith("fichier inaccessible"):
            return "Le fichier est inaccessible."
        if t.startswith("conteneur illisible"):
            return "Le fichier ne s'ouvre pas."
        if t.startswith("aucune piste vidéo"):
            return "Il n'y a pas d'image dans le fichier."
        if t.startswith("durée nulle"):
            return "La durée du fichier est nulle ou inconnue."
        return "Une partie du fichier ne se lit pas."
    if cat == "tronque":
        if t.startswith("fichier minuscule"):
            return "Le fichier est bien trop petit pour sa durée."
        return "Les dernières secondes ne se lisent pas."
    if cat == "doublon":
        m = re.match(r"(\d+) (vidéos dans le dossier du film|fichiers pour le même épisode|fiches Kodi)", t)
        if m:
            return {"vidéos dans le dossier du film": "%s fichiers pour le même film.", "fichiers pour le même épisode": "%s fichiers pour le même épisode.",
                    "fiches Kodi": "%s fiches pour le même film sur la télé."}[m.group(2)] % m.group(1)
    # texte inconnu : la partie avant « : » est souvent un nom de fichier coupé
    if " : " in t and re.search(r"[\[{]|\.\w{2,4}\b", t.split(" : ")[0]):
        t = t.split(" : ", 1)[1]
    t = sf_net(t)
    return (t[:1].upper() + t[1:] + ("" if t.endswith((".", "!", "?")) else ".")) if t else "Détail à vérifier depuis la fiche."


def _sf_conseil(p):
    """Ce qu'on peut en penser, en mots. Jamais de recherche ni de prise de version proposée : au plus « voir la fiche »."""
    cat, niv, t = p.get("cat"), p.get("niveau") or "a-traiter", str(p.get("texte") or "")
    if p.get("verifie"):
        return "Vérifié à la main : sans conséquence pour regarder."
    if cat == "signale":
        return ("Rien n'est changé tout seul : à vérifier en regardant, depuis la fiche." if niv == "a-traiter"
                else "Laissé comme ça : rien n'est changé.")
    if p.get("genere") or "reconnaissance de la parole" in t:
        return "Rien à faire : la recherche de vrais sous-titres français continue toute seule."
    if niv != "a-traiter":
        if cat == "duree":
            return "Rien à faire si c'est la version longue voulue."
        if cat == "sous-titres" and ("Rien à chercher" in t or "décision déjà prise" in t):
            return "Rien à faire, sauf si ce réglage du titre est à revoir."
        if cat == "sous-titres":
            return "Ils seront ajoutés s'ils sont trouvés : la recherche est automatique."
        return "Rien d'urgent : on peut le regarder tel quel."
    if cat == "desynchro":
        if "s'arrête à" in t:
            return "Il faudra d'autres sous-titres : un recalage ne comble pas la partie manquante."
        return "À vérifier sur un passage. Un recalage est tenté la nuit ; s'il ne suffit pas, il faudra d'autres sous-titres."
    if cat == "audio":
        return "La langue voulue manque dans ce fichier. Rien n'est changé tout seul : à voir depuis la fiche."
    if cat == "sous-titres":
        return "La recherche de sous-titres français continue toute seule."
    if cat == "duree":
        return "À vérifier en regardant la fin du fichier."
    if cat == "doublon":
        return "Une seule version suffit ; rien n'est supprimé tout seul."
    if cat in ("lien-casse", "illisible", "tronque"):
        return "Ce fichier ne se lit pas correctement : à voir depuis la fiche."
    return "À voir depuis la fiche."


def _sf_nom_tech(nom):
    """Nom de fichier pour « Détail technique » : sans {tmdb-…} ni groupe de diffusion."""
    n = os.path.basename(str(nom or "")).strip()
    n = re.sub(r"\s*\{(?:tmdb|imdb|tvdb)-[^}]*\}", "", n)
    base, ext = n, ""
    m = re.search(r"((?:\.(?:fr|fre|fra|en|eng|hi|sdh|forced|cc|ia))*\.\w{2,4})$", n)
    if m:
        base, ext = n[:m.start()], m.group(1)
    base = re.sub(r"\]\s*-\s*[\w.-]+$", "]", base)            # « …][HEVC]-GROUPE » -> « …][HEVC] »
    if " " not in base:
        base = re.sub(r"-[A-Za-z0-9]+$", "", base)                 # nom de scène « Titre.2010.1080p.x264-GROUPE »
    return (base + ext).strip()


def _sf_titre(p):
    """-> (titre montré, série, « S3 · É15 » ou "", titre d'épisode ou "")."""
    t = sf_net(re.sub(r"\{[^}]*\}|\[[^\]]*\]", "", str(p.get("titre") or ""))).strip() or "Titre inconnu"
    m = re.search(r"\s+S(\d+)E(\d+)(?:-?E\d+)?$", t)
    if p.get("type") == "episode" or m:
        if m:
            serie, ep = t[:m.start()].strip(), "S%d · É%d" % (int(m.group(1)), int(m.group(2)))
        else:
            serie, ep = t, ""
        et = ""
        f = str(p.get("fichier") or "")
        mf = re.search(r"S\d+E\d+(?:-?E\d+)? - (?:\d{1,4} - )?(.+?)\s*\[", f)   # titre d'épisode seulement s'il suit le repère SxxEyy (nom complet)
        if mf:
            et = sf_net(mf.group(1))
            if len(et) < 2 or re.search(r"[{}\[\]]|\.\w{3}\b", et):
                et = ""
        return serie, serie, ep, et
    return t, "", "", ""


def sf_mots(d):
    """Ajoute au rapport les champs montrés par la page (« sf », et par signalement : titre_aff, serie, ep, ep_titre, phrase, conseil, tech)."""
    pb = [p for p in (d.get("problemes") or []) if isinstance(p, dict)]
    for p in pb:
        titre, serie, ep, et = _sf_titre(p)
        c = SF_CAT.get(p.get("cat"))
        p.update(titre_aff=titre, serie=serie, ep=ep, ep_titre=et, cat_mots=c[0] if c else "Autre signalement",
                 phrase=sf_net(_sf_phrase(p)), conseil=sf_net(_sf_conseil(p)))
        tech = []
        if p.get("fichier"):
            tech.append("Fichier : " + ("…" if len(str(p["fichier"])) >= 90 else "") + _sf_nom_tech(p["fichier"]))   # le relevé garde les 90 derniers caractères
        if p.get("fichier_st"):
            tech.append("Sous-titre : " + _sf_nom_tech(p["fichier_st"]))
        p["tech"] = [x for x in tech if not x.endswith(": ")]
    comp = {c.get("cat"): c for c in (d.get("compteurs") or []) if isinstance(c, dict)}
    cats, rien = [], []
    for k, (lib, puce, surtout, rn) in SF_CAT.items():
        c = comp.get(k) or {}
        n, ni = int(c.get("n") or 0), int(c.get("n_info") or 0)
        if not comp:   # ancien relevé sans compteurs : on compte la liste
            n = sum(1 for p in pb if p.get("cat") == k and (p.get("niveau") or "a-traiter") == "a-traiter")
            ni = sum(1 for p in pb if p.get("cat") == k and p.get("niveau") == "info")
        cats.append({"cat": k, "txt": lib, "puce": puce, "n": n, "n_info": ni, "surtout": surtout, "rien": rn})
        if not n:
            rien.append(rn)
    for p in pb:   # catégorie inconnue du relevé : comptée à part, jamais perdue
        if p.get("cat") not in SF_CAT and not any(c["cat"] == p.get("cat") for c in cats):
            cats.append({"cat": str(p.get("cat")), "txt": "Autre signalement", "puce": "Autre", "n": 0, "n_info": 0})
    for p in pb:
        if p.get("cat") not in SF_CAT:
            c = next(c for c in cats if c["cat"] == str(p.get("cat")))
            c["n" if (p.get("niveau") or "a-traiter") == "a-traiter" else "n_info"] += 1
    n_t = d.get("n_a_traiter") if isinstance(d.get("n_a_traiter"), int) else sum(c["n"] for c in cats)
    n_i = d.get("n_information") if isinstance(d.get("n_information"), int) else sum(c["n_info"] for c in cats)
    top = sorted([c for c in cats if c["n"]], key=lambda c: -c["n"])
    pl = lambda n, m: "%d %s%s" % (n, m, "s" if n > 1 else "")
    if n_t:
        tete = "%s à traiter" % pl(n_t, "fichier")
        if top and top[0]["n"] * 2 >= n_t and top[0]["cat"] in SF_CAT:
            tete += ", surtout %s" % SF_CAT[top[0]["cat"]][2]
        elif top and top[0]["cat"] in SF_CAT:
            tete += " : %s" % ", ".join(SF_CAT[c["cat"]][2] for c in top[:2] if c["cat"] in SF_CAT)
        tete += "."
    else:
        tete = "Rien à traiter."
    pr = d.get("progression") or {}
    dn = pr.get("derniere_nuit") or {}
    nb = lambda n: "{:,}".format(int(n or 0)).replace(",", "\u202f")
    ctrl = ("Tous les fichiers ont été contrôlés (%s)." % nb(pr.get("total")) if pr.get("total") and pr.get("controles", 0) >= pr.get("total")
            else "%s fichiers contrôlés sur %s (%s %%)." % (nb(pr.get("controles")), nb(pr.get("total")), int(pr.get("pct") or 0)) if pr.get("total") else "")
    if dn.get("debut_txt"):
        ctrl += " Dernière nuit : %s relus." % pl(int(dn.get("fichiers") or 0), "fichier")
    g = str(d.get("garde_fous") or "")
    h = re.search(r"(\d{2}:\d{2})-(\d{2}:\d{2})", g)
    garde = ["Rien n'est supprimé tout seul." if "Rien n'est supprimé" in g or not g else ""]
    if "remplacée la nuit" in g:
        mc = re.search(r"corbeille \(([^)]*)\)", g)
        garde.append("Une version dans la mauvaise langue peut être remplacée la nuit ; l'ancienne va dans la corbeille%s." % (" (" + sf_net(mc.group(1)) + ")" if mc else ""))
    garde.append("Le contrôle se fait la nuit%s, doucement, et s'arrête pendant qu'on regarde la télé." % (" de %s à %s" % h.groups() if h else ""))
    garde.append("Seuls les films et les séries sont contrôlés.")
    garde.append("Les sous-titres des nouveaux téléchargements sont recalés tout seuls ; ceux signalés décalés le sont aussi la nuit, par petits lots.")
    regles = [x.strip() for x in str(d.get("regles") or "").split("·") if x.strip()]
    regles = [sf_net(re.sub(r"^Prise de vues réelles", "Films et séries avec des acteurs", r).replace(" + ", " avec ")) for r in regles]
    shown_i = sum(1 for p in pb if p.get("niveau") == "info")
    d["sf"] = {"tete": tete, "cats": cats, "n_a_traiter": n_t, "n_information": n_i, "info_montres": shown_i,
               "rien": ("Rien à traiter pour %s." % (", ".join(rien[:-1]) + " et " + rien[-1] if len(rien) > 1 else rien[0])) if rien and (n_t or n_i) else "",
               "comment": ["Chaque nuit, la station relit un lot de fichiers : le début, le milieu et la fin.",
                           "Elle compare la durée à celle annoncée, et vérifie la langue du son et les sous-titres selon tes règles.",
                           "" if any("remplacée" in x for x in garde) else "Rien n'est corrigé tout seul.",
                           ctrl.strip()],
               "regles": [r[:1].upper() + r[1:] + "." for r in regles if r],
               "garde": [x for x in garde if x]}
    d["sf"]["comment"] = [x for x in d["sf"]["comment"] if x]
    return d


# ---------------------------------------------------------------- sante-fichiers-20261226 (03) : « Vu, laisser comme ça »
# Clé stable : « <clé du fichier>|<catégorie> » (m:<id fichier film>, e:<id fichier épisode>, h:<chemin>), comme config/integrite/exceptions.json ;
# le nom du fichier vu au moment du choix est gardé : si le fichier change (remplacé, autre id ou autre nom), le signalement retombe tout seul.
# Rien d'autre n'est touché : aucun fichier, aucune version, aucun réglage de la station.
def laisses_lire():
    d = _lire(LAISSES, {})
    l = d.get("laisses") if isinstance(d.get("laisses"), dict) else {}
    return {k: v for k, v in l.items() if isinstance(k, str) and "|" in k and isinstance(v, dict)}   # liste abîmée : entrées invalides ignorées


def _laisse_vaut(e, p):
    f = e.get("fichier")
    return not f or f == (p.get("fichier") or "")


def appliquer_laisses(d):
    """Signalements « à traiter » laissés -> « pour information » (compteurs suivis) ; laissés par la nuit puis remis -> « à traiter ».
    -> liste des laissés pour la page (titre en mots, catégorie, date)."""
    L = laisses_lire()
    comp = {c.get("cat"): c for c in d.get("compteurs") or [] if isinstance(c, dict)}

    def bouger(p, vers_info):
        c = comp.get(p.get("cat"))
        a, b = ("n", "n_info") if vers_info else ("n_info", "n")
        if c is not None:
            c[a] = max(0, int(c.get(a) or 0) - 1)
            c[b] = int(c.get(b) or 0) + 1
        s = 1 if vers_info else -1
        for k in ("n_a_traiter", "n_problemes"):
            if isinstance(d.get(k), int):
                d[k] = max(0, d[k] - s)
        if isinstance(d.get("n_information"), int):
            d["n_information"] = max(0, d["n_information"] + s)

    for p in d.get("problemes") or []:
        if not isinstance(p, dict):
            continue
        e = L.get("%s|%s" % (p.get("cle"), p.get("cat")))
        vaut = e is not None and _laisse_vaut(e, p)
        if vaut and (p.get("niveau") or "a-traiter") == "a-traiter":
            p.update(niveau_avant="a-traiter", gravite_avant=p.get("gravite"), niveau="info", gravite=3, laisse=e.get("quand") or True)
            bouger(p, True)
        elif not vaut and p.get("laisse") and p.get("niveau_avant") == "a-traiter":   # laissé la nuit, remis depuis
            p.update(niveau="a-traiter", gravite=p.get("gravite_avant") or SF_GRAV.get(p.get("cat"), 2))
            p.pop("laisse", None)
            bouger(p, False)
        elif vaut:
            p["laisse"] = p.get("laisse") or e.get("quand") or True
    out = []
    for k, v in sorted(L.items(), key=lambda kv: str(kv[1].get("quand") or ""), reverse=True):
        cle, _, cat = k.rpartition("|")
        q = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(v.get("quand") or ""))
        out.append({"cle": cle, "cat": cat, "cat_txt": (SF_CAT.get(cat) or ("Autre signalement",))[0], "titre": sf_net(v.get("titre")) or "Titre inconnu",
                    "quand_txt": ("le %s/%s" % (q.group(3), q.group(2))) if q else ""})
    return out


SF_GRAV = {"lien-casse": 1, "illisible": 1, "tronque": 1, "duree": 2, "audio": 2}


def _ecrire_laisses(L):
    os.makedirs(os.path.dirname(LAISSES), exist_ok=True)
    tmp = LAISSES + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "_lisez_moi": "Signalements de « Santé des fichiers » laissés comme ça depuis la page (clé du fichier|catégorie). "
                   "Lu par scripts/integrite-biblio.py ; tombe tout seul si le fichier change.", "laisses": L}, f, ensure_ascii=False, indent=0)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, LAISSES)


def laisser(items, oui, qui=""):
    """items : [{cle, cat}] (1 à LAISSES_LOT). -> (ok, message, n_changes)."""
    if not isinstance(items, list) or not 1 <= len(items) <= LAISSES_LOT:
        return False, "Demande non comprise.", 0
    cles = []
    for it in items:
        cle, cat = (it.get("cle"), it.get("cat")) if isinstance(it, dict) else (None, None)
        if not isinstance(cle, str) or not re.fullmatch(r"[a-z]:[^\x00-\x1f|]{1,400}", cle) or cat not in SF_CAT:
            return False, "Signalement inconnu.", 0
        cles.append((cle, cat))
    with _VL:
        L = laisses_lire()
        n = 0
        if oui:
            rap = _lire(INTEGRITE, {})
            idx = {(p.get("cle"), p.get("cat")): p for p in (rap.get("problemes") or []) + signales_problemes() if isinstance(p, dict)}
            quand = time.strftime("%Y-%m-%d %H:%M")
            for cle, cat in cles:
                p = idx.get((cle, cat))
                if p is None:
                    continue        # plus dans le relevé : rien à laisser
                k = cle + "|" + cat
                if k not in L and len(L) >= LAISSES_MAX:
                    return False, "Trop de signalements laissés : remets-en d'abord quelques-uns.", 0
                titre, serie, ep, et = _sf_titre(p)
                L[k] = {"cat": cat, "fichier": str(p.get("fichier") or "")[:300], "titre": (titre + (" · " + ep if ep else ""))[:200],
                        "quand": quand, "qui": str(qui or "")[:40]}
                n += 1
            if not n:
                return False, "Ce signalement n'est plus dans le relevé.", 0
        else:
            for cle, cat in cles:
                n += L.pop(cle + "|" + cat, None) is not None
            if not n:
                return True, "Déjà remis.", 0
        _ecrire_laisses(L)
    return True, ("Laissé comme ça." if oui else "Remis à traiter."), n


def _enfants(h):
    fe = sys.modules.get("filtre_enfants")
    try:
        return fe.actif(h) if fe else h.profil_impose() == "enfants"
    except Exception:
        return h.profil_impose() == "enfants"


def route_laisser(h):
    """POST /w/integrite/laisser {items: [{cle, cat}], laisser: true|false} : protégé comme les autres écritures de la page."""
    if not h.exiger_web():
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    c = h.corps_json(maxi=32768) or {}
    if _enfants(h) or c.get("profil") == "enfants":
        h.envoyer(403, {"ok": False, "message": "Réservé aux profils adultes."})
        return True
    items = c.get("items") if isinstance(c.get("items"), list) else [{"cle": c.get("cle"), "cat": c.get("cat")}]
    oui = c.get("laisser") is not False
    if h.headers.get("X-Essai-Navigateur") == "1":   # essai de navigateur : rien n'est écrit
        h.envoyer(200, {"ok": True, "simule": True, "message": "Essai : rien n'est enregistré."})
        return True
    f_ = sys.modules.get("foyer")
    try:
        qui = f_.qui() if f_ else ""
    except Exception:
        qui = ""
    try:
        ok, m, n = laisser(items, oui, qui or "")
    except OSError:
        ok, m, n = False, "Pas enregistré pour l'instant. Réessaie dans un moment.", 0
    h.envoyer(200 if ok else 400, {"ok": ok, "message": m, "n": n})
    return True


# ---------------------------------------------------------------- idees-vague2-a (26/12) : « Signaler un problème » depuis une fiche
# Un petit fichier data/integrite/signalements.json (le plus récent d'abord, 300 au plus, 60 jours) : lu par « Santé des fichiers » (à traiter,
# puis « Laisser comme ça » -> pour information) et par le bilan du matin (scripts/bilan-matin.py). AUCUNE action sur les fichiers.
SIGNAL_CHOIX = {"sous-titres": "Sous-titres décalés", "son": "Pas de son ou son bizarre", "langue": "Mauvaise langue",
                "image": "Image abîmée", "autre": "Autre problème"}
SIGNAL_ENFANTS = {"son": "Pas de son", "langue": "Pas en français"}     # profil Enfants : choix réduits, sans champ libre
_SG = threading.Lock()


def signales_lire(maintenant=None):
    d = _lire(SIGNALES, {})
    t = maintenant or time.time()
    L = d.get("signalements") if isinstance(d.get("signalements"), list) else []
    return [x for x in L if isinstance(x, dict) and isinstance(x.get("id"), str) and re.fullmatch(r"[0-9a-f]{12}", x["id"])
            and isinstance(x.get("quand"), (int, float)) and t - x["quand"] < SIGNALES_JOURS * 86400 and x.get("choix") in SIGNAL_CHOIX]


def _sg_titre(x):
    t = re.sub(r"[\x00-\x1f]", "", str(x.get("titre") or "")).strip()[:150] or "Titre inconnu"
    if x.get("type") == "episode" and isinstance(x.get("saison"), int) and isinstance(x.get("episode"), int):
        t += " S%02dE%02d" % (x["saison"], x["episode"])
    return t


def signales_problemes(maintenant=None):
    """Signalements au format du relevé de nuit (cat « signale », clé « s:<id> »)."""
    out = []
    t = maintenant or time.time()
    for x in signales_lire(maintenant):
        qui = "le profil Enfants" if x.get("enfant") else (str(x.get("qui") or "").strip()[:40].capitalize() or "quelqu'un")
        jour = time.strftime("%d/%m", time.localtime(x["quand"]))
        note = re.sub(r"\s+", " ", str(x.get("note") or "")).strip()[:140]
        lib = SIGNAL_ENFANTS.get(x["choix"]) if x.get("enfant") else None
        texte = "%s, signalé par %s le %s%s" % (lib or SIGNAL_CHOIX[x["choix"]], qui, jour, (" : « %s »" % note) if note else "")
        out.append({"cat": "signale", "niveau": "a-traiter", "gravite": 2, "cle": "s:" + x["id"], "titre": _sg_titre(x),
                    "type": "episode" if x.get("type") == "episode" else "movie", "tmdb": x.get("tmdb") if isinstance(x.get("tmdb"), int) else None,
                    "texte": texte, "fichier": "", "depuis": time.strftime("%Y-%m-%d %H:%M", time.localtime(x["quand"])),
                    "nouveau": t - x["quand"] < 2 * 86400, "signale": {"choix": x["choix"], "quand": x["quand"]}})
    return out


def ajouter_signales(d, maintenant=None):
    """Ajoute les signalements au rapport (liste, compteurs, totaux) avant « laissés comme ça »."""
    S = signales_problemes(maintenant)
    if not S:
        return 0
    d.setdefault("problemes", [])
    d["problemes"][:0] = S
    comp = d.get("compteurs") if isinstance(d.get("compteurs"), list) else None
    if comp is not None:
        c = next((c for c in comp if isinstance(c, dict) and c.get("cat") == "signale"), None)
        if c is None:
            c = {"cat": "signale", "txt": SF_CAT["signale"][0], "n": 0, "n_info": 0}
            comp.append(c)
        c["n"] = int(c.get("n") or 0) + len(S)
    for k in ("n_a_traiter", "n_problemes"):
        if isinstance(d.get(k), int):
            d[k] += len(S)
    return len(S)


def signaler(c, profil, enfant, qui="", maintenant=None, simuler=False):
    """c : {type: movie|tv|episode, tmdb, titre, saison?, episode?, choix, note?} -> (code, réponse). simuler : vérifié, rien d'écrit."""
    c = c if isinstance(c, dict) else {}
    typ, tmdb, choix = c.get("type"), c.get("tmdb"), c.get("choix")
    if typ == "tv" and isinstance(c.get("saison"), int) and isinstance(c.get("episode"), int):
        typ = "episode"
    if typ not in ("movie", "episode") or not isinstance(tmdb, int) or isinstance(tmdb, bool) or not 0 < tmdb < 10 ** 9:
        return 400, {"ok": False, "message": "Ce signalement n'a pas été compris."}
    if choix not in (SIGNAL_ENFANTS if enfant else SIGNAL_CHOIX):
        return 400, {"ok": False, "message": "Choisis ce qui ne va pas."}
    sa, ep = c.get("saison"), c.get("episode")
    if typ == "episode" and not (isinstance(sa, int) and isinstance(ep, int) and 0 <= sa < 1000 and 0 < ep < 10000):
        return 400, {"ok": False, "message": "Ce signalement n'a pas été compris."}
    note = "" if enfant else re.sub(r"[\x00-\x1f]+", " ", str(c.get("note") or "")).strip()[:140]
    titre = "" if enfant else re.sub(r"[\x00-\x1f]+", " ", str(c.get("titre") or "")).strip()[:150]   # revue 27/12 : pas de texte libre côté Enfants
    fe = sys.modules.get("filtre_enfants")
    if enfant and fe is not None and fe.refuse("movie" if typ == "movie" else "tv", tmdb):
        return 403, {"ok": False, "message": "Ce titre n'est pas dans le profil Enfants."}
    t = int(maintenant or time.time())
    x = {"type": typ, "tmdb": tmdb, "titre": titre, "choix": choix, "note": note, "quand": t, "profil": profil, "qui": str(qui or profil or "")[:40],
         "enfant": bool(enfant)}
    if typ == "episode":
        x.update(saison=sa, episode=ep)
    if simuler:
        return 200, {"ok": True, "simule": True, "message": "Essai : signalement vérifié, rien n'est enregistré."}
    with _SG:
        L = signales_lire(t)
        meme = [y for y in L if y.get("tmdb") == tmdb and y.get("type") == typ and y.get("saison") == x.get("saison")
                and y.get("episode") == x.get("episode") and y.get("choix") == choix and t - y["quand"] < 3600]
        if meme:
            return 200, {"ok": True, "message": "Déjà signalé : merci, c'est noté."}
        if sum(1 for y in L if y.get("profil") == profil and t - y["quand"] < 3600) >= 20:
            return 429, {"ok": False, "message": "Beaucoup de signalements d'un coup : réessaie plus tard."}
        x["id"] = os.urandom(6).hex()
        L = ([x] + L)[:SIGNALES_MAX]
        os.makedirs(os.path.dirname(SIGNALES), exist_ok=True)
        tmp = "%s.tmp%d" % (SIGNALES, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "_lisez_moi": "Problèmes signalés depuis une fiche (page). Lu par Santé des fichiers et le bilan du matin ; "
                       "rien n'est changé tout seul.", "signalements": L}, f, ensure_ascii=False, indent=0)
        os.replace(tmp, SIGNALES)
    return 200, {"ok": True, "message": "Merci, c'est signalé." if enfant else "Signalé : tu le retrouves dans Bilan › Santé des fichiers."}


def route_signaler(h):
    """POST /w/integrite/signaler : protégé comme les autres écritures ; profil Enfants admis (choix réduits) ; simulé sous l'en-tête d'essai."""
    if not h.exiger_web():
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    c = h.corps_json(maxi=4096) or {}
    f_ = sys.modules.get("foyer")
    try:
        qui = (f_.qui() if f_ else "") or ""
    except Exception:
        qui = ""
    try:
        enfant = _enfants(h) or (bool(f_.enfant(qui)) if f_ and qui and hasattr(f_, "enfant") else False)
    except Exception:
        enfant = _enfants(h)
    profil = "enfants" if enfant and not qui else (qui or "parent")
    try:
        code, rep = signaler(c, profil, enfant, qui, simuler=h.headers.get("X-Essai-Navigateur") == "1")
    except OSError:
        code, rep = 200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."}
    h.envoyer(code, rep)
    return True


def route(h, methode, chemin):
    if methode == "POST" and chemin == "/w/integrite/signaler":   # idees-vague2-a : « Signaler un problème » (seconde écriture, protégée pareil)
        return route_signaler(h)
    if methode == "POST":
        return route_laisser(h) if chemin == "/w/integrite/laisser" else False
    if methode != "GET":
        return False
    if chemin == "/retro.js":
        with open(os.path.join(APP, "retro.js"), "rb") as f:
            h.envoyer(200, f.read(), "text/javascript")
        return True
    if chemin not in ("/w/retro", "/w/integrite", "/w/retro/mois", "/w/retro/letterboxd", "/w/retro/vus"):
        return False
    if not h.exiger_web():
        return True
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}
    profil = "enfants" if q.get("profil") == "enfants" else "parent"
    pe = q.get("periode")
    if pe and not re.fullmatch(r"\d{4}(-(0[1-9]|1[0-2]))?", pe):      # revue-pm M-9 : « 2026-13 » levait IndexError (MOIS[13])
        h.envoyer(400, {"erreur": "période invalide (AAAA ou AAAA-MM, mois 01 à 12)"})
        return True
    if chemin == "/w/retro/letterboxd":    # vague4 : export du profil courant, adultes seulement
        return route_letterboxd(h, profil)
    if chemin == "/w/retro/vus":           # moonlight-page (W1) : « Vu en entier » / « En cours » du profil courant (bilan_box)
        try:
            h.envoyer(200, {"absent": True} if _enfants(h) else bilan_vus(profil))
        except Exception as e:
            CTX["log"]("retro (vus) : %s" % type(e).__name__)
            h.envoyer(200, {"ok": False, "indisponible": True})
        return True
    if chemin == "/w/retro/mois":      # idée C (26/12) : « Ton mois », en tête du Bilan du profil courant
        try:
            h.envoyer(200, ton_mois(profil))
        except Exception as e:
            CTX["log"]("retro (mois) : %s" % type(e).__name__)
            h.envoyer(200, {"ok": True, "vide": True})
        return True
    try:
        h.envoyer(200, retro(profil, q.get("periode"), None if q.get("vue") == "foyer" else "?") if chemin == "/w/retro" else integrite(profil))   # pwa-suite-20261224 : vue=foyer
    except Exception as e:
        CTX["log"]("retro : %s" % type(e).__name__)
        h.envoyer(502, {"erreur": "rétrospective indisponible pour l'instant"})
    return True
