# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
# Idée reprise de Moonlight (Skolven), version 4.3.0, commit d578bd8, fichier d'origine plugin.video.moonlight/resources/lib/lum/health.py,
# fonction lonely() : « les films de ce disque qui n'existent nulle part ailleurs sont les premiers à copier ». Réécrit pour Stack-Media
# (disques-seul-sante-20261230) sur l'inventaire version 1 de la box (plan/copie-source-box-20261229/FORMAT-DEMANDES.md, § 4).
"""Films présents sur ce seul disque. Python pur, sans module de Kodi (essais hors box). Lecture seule, à l'ouverture de l'écran.

Sources :
- l'inventaire version 1 (FORMAT-DEMANDES.md § 4), tel que la station le sert : disques[] avec fichiers[] et titres[] (tmdb, sur_station) ;
- facultatif, la sortie de scripts/garder-propositions.py (propositions.json version 1, station) : son calcul d'exemplaires est
  REPRIS tel qu'il le publie, jamais refait ici. Un film de a_garder / non_retenus a pour fichier courant un lien AllDebrid vivant :
  la station n'en a donc AUCUN exemplaire. Un film de a_rendre est une vraie copie de la station (registre de rapatrier.py) ;
- la bibliothèque de Kodi (identifiants tmdb / tvdb des fichiers des disques USB), lue par main.py.

Règles :
- « seul » SEULEMENT si la station a répondu (inventaire lisible, version 1, de moins de 24 h et pas du futur), si TOUS les disques
  connus sont présents et relevés en entier (fichiers_complets, périmètre qui couvre Films/ ou Séries/), si chaque vidéo des autres
  disques est identifiée, et si la station a répondu pour CE titre ; sinon « à vérifier », raison dite ;
- un lien AllDebrid n'est jamais un exemplaire ; un .strm non plus (seules les vraies vidéos des disques comptent) ;
- un disque absent n'est jamais vide : ses fichiers listés restent des exemplaires, avec sa dernière date connue (vu_le) ;
  on n'en déduit aucune absence, et rien n'est jamais dit « supprimé » ;
- les doubles se comparent par tmdb ou tvdb (+ saison, épisode), jamais par le nom ;
- version inconnue, champ manquant, type inattendu, id en double : refus du fichier entier."""
import json
import time
import unicodedata
import urllib.error
import urllib.request

VERSION = 1
FRAIS_S, FUTUR_S = 24 * 3600, 3600
VIDEOS = (".mkv", ".mp4", ".m4v", ".avi", ".ts", ".m2ts", ".mts", ".iso", ".wmv", ".mov", ".mpg", ".mpeg", ".webm", ".vob")
STATUTS = ("connu", "nouveau", "refuse", "question")
ROUTE_INVENTAIRE = "/w/disque-box/inventaire"          # route PROPOSÉE à la session de la page : n'existe pas au 30/12 (404 = station muette)
ROUTE_GARDER = "/w/garder/propositions"                # idem
TAILLE_INVENTAIRE = 2000000                            # contrat 9b5c38b (P5) : plus de 2 Mo = refus du fichier entier, jamais lu en partie
TAILLE_GARDER = 8 * 1024 * 1024
TROP_GROS = "relevé de la box trop gros (plus de 2 Mo) : fichier entier refusé, rien n'en est déduit (aucun disque n'est tenu pour vide)"
MUETTE = "la station n'a pas répondu"
DELAI = 6

SEUL, AILLEURS, VERIFIER = "seul", "ailleurs", "a-verifier"


class Refus(Exception):
    """Inventaire refusé en entier (FORMAT § 4, règle 2)."""


def txt(s):
    """Comparaison sans casse ni forme Unicode (FORMAT § 4, règle 5)."""
    return unicodedata.normalize("NFC", s).casefold()


def entier(x):
    return isinstance(x, int) and not isinstance(x, bool)


def video(chemin):
    return chemin.lower().endswith(VIDEOS)


# ---------------------------------------------------------------- validation
def _champ(d, k, types, nul=False):
    if k not in d:
        raise Refus("champ manquant : %s" % k)
    v = d[k]
    if v is None and nul:
        return v
    if types is int:
        if not entier(v):
            raise Refus("type inattendu : %s" % k)
    elif not isinstance(v, types) or (types is not bool and isinstance(v, bool)):
        raise Refus("type inattendu : %s" % k)
    return v


def _chemin(c):
    if not isinstance(c, str) or not c or c.startswith("/") or "\\" in c or ".." in c.split("/"):
        raise Refus("chemin refusé")
    return c


def valider(inv):
    """Inventaire version 1 validé, ou Refus. Rien n'est corrigé : tout ou rien."""
    if not isinstance(inv, dict):
        raise Refus("pas un objet")
    if inv.get("version") != VERSION or isinstance(inv.get("version"), bool):
        raise Refus("version inconnue")
    _champ(inv, "releve", int)
    _champ(inv, "box", str)
    _champ(inv, "lecture_en_cours", bool)
    vus = set()
    for d in _champ(inv, "disques", list):
        if not isinstance(d, dict):
            raise Refus("disque illisible")
        i = _champ(d, "id", str, nul=True)
        if i is not None:
            if not i.startswith(("uuid:", "partuuid:")):
                raise Refus("id inattendu")
            if txt(i) in vus:
                raise Refus("id en double")
            vus.add(txt(i))
        for k in ("nom", "montage"):
            _champ(d, k, str, nul=True)
        for k in ("present", "ecriture", "fichiers_complets", "source_racine"):
            _champ(d, k, bool)
        if _champ(d, "statut", str) not in STATUTS:
            raise Refus("statut inconnu")
        if "copies" in d and not isinstance(d["copies"], bool):
            raise Refus("type inattendu : copies")
        _champ(d, "systeme", str)
        for k in ("taille", "libre", "vu_le"):
            _champ(d, k, int, nul=True)
        p = _champ(d, "perimetre", list)
        if not all(isinstance(x, str) and x for x in p):
            raise Refus("périmètre illisible")
        for f in _champ(d, "fichiers", list):
            if not isinstance(f, dict):
                raise Refus("fichier illisible")
            _chemin(f.get("chemin"))
            _champ(f, "taille", int)
            _champ(f, "modifie", int)
        for t in d.get("titres", []) if isinstance(d.get("titres", []), list) else [None]:
            if not isinstance(t, dict) or not isinstance(t.get("fichiers", []), list):
                raise Refus("titre illisible")
            for c in t.get("fichiers", []):
                _chemin(c)
            for k in ("tmdb", "tvdb", "saison", "episode", "annee"):
                if t.get(k) is not None and not entier(t[k]):
                    raise Refus("type inattendu : %s" % k)
            if "sur_station" in t and not isinstance(t["sur_station"], bool):
                raise Refus("type inattendu : sur_station")
    return inv


def valider_garder(g, maintenant):
    """Sortie de garder-propositions.py version 1, ou None (ignorée : la station n'a alors rien dit par ce canal).
    « maj » (secondes) absent, de plus de 24 h ou daté du futur : ignorée."""
    if not isinstance(g, dict) or g.get("version") != 1 or isinstance(g.get("version"), bool):
        return None
    if not entier(g.get("maj")) or not maintenant - FRAIS_S <= g["maj"] <= maintenant + FUTUR_S:
        return None
    if not all(isinstance(g.get(k, []), list) for k in ("a_garder", "non_retenus", "a_rendre")):
        return None
    return g


# ---------------------------------------------------------------- identités (tmdb / tvdb, jamais le nom)
def cles_titre(t):
    """Clés d'identité d'une entrée titres[] ou d'une fiche de Kodi normalisée {tmdb, tvdb, saison, episode}."""
    s, e = t.get("saison"), t.get("episode")
    out = set()
    if entier(s) and entier(e):
        for k in ("tvdb", "tmdb"):
            if entier(t.get(k)) and t[k] > 0:
                out.add(("ep", k, t[k], s, e))
    elif entier(t.get("tmdb")) and t["tmdb"] > 0:
        out.add(("film", t["tmdb"]))
    return frozenset(out)


def _montage(d):
    m = d.get("montage")
    return txt(m.rstrip("/")) if isinstance(m, str) and m.startswith("/") else ""


def identites(inv, kodi):
    """{(index du disque, chemin normalisé): (clés, nom affiché)}. kodi : {chemin absolu: {tmdb, tvdb, saison, episode, titre, annee}}."""
    k_abs = {txt(c): v for c, v in (kodi or {}).items() if isinstance(c, str)}
    out = {}
    for n, d in enumerate(inv["disques"]):
        par_titre = {}
        for t in d.get("titres", []):
            for c in t.get("fichiers", []):
                par_titre[txt(c)] = t
        m = _montage(d)
        for f in d["fichiers"]:
            c = txt(f["chemin"])
            t = par_titre.get(c)
            cles, nom, an = frozenset(), "", None
            if t:
                cles = cles_titre(t)
                nom = t.get("titre_fr") or t.get("titre_origine") or ""
                an = t.get("annee")
            kv = k_abs.get(m + "/" + c) if m else None
            if kv:
                cles = cles | cles_titre(kv)
                nom = nom or kv.get("titre") or ""
                an = (t or {}).get("annee") or kv.get("annee")
            if not nom:
                nom, an = f["chemin"].rsplit("/", 1)[-1].rsplit(".", 1)[0], None
            out[(n, c)] = (cles, "%s (%s)" % (nom, an) if entier(an) else nom)
    return out


# ---------------------------------------------------------------- station : ce qu'elle dit de chaque titre
def station(inv, garder, maintenant):
    """-> (vraies copies dites par l'inventaire, copies proposées à rendre, liens seulement, titres pour lesquels la station a répondu),
    en ensembles de clés. garder : sortie de garder-propositions.py, reprise telle quelle (son calcul fait foi pour « lien AllDebrid » et
    « vraie copie ») ; a_rendre est une copie que la station PROPOSE de rendre : elle peut partir, et c'est dit."""
    reel, rendre, lien, repondu = set(), set(), set(), set()
    for d in inv["disques"]:
        for t in d.get("titres", []):
            if isinstance(t.get("sur_station"), bool):
                c = cles_titre(t)
                repondu |= c
                if t["sur_station"]:
                    reel |= c
    g = valider_garder(garder, maintenant)
    if g:
        for k, cible in (("a_garder", lien), ("non_retenus", lien), ("a_rendre", rendre)):
            for x in g.get(k, []):
                if isinstance(x, dict) and x.get("type") == "film" and entier(x.get("tmdb")) and x["tmdb"] > 0:
                    cible.add(("film", x["tmdb"]))
                    repondu.add(("film", x["tmdb"]))
    return reel - lien, rendre - lien, lien, repondu      # un lien AllDebrid n'est jamais un exemplaire : il l'emporte


# ---------------------------------------------------------------- calcul
def _couvre(d, genre):
    p = {txt(x.strip("/")) for x in d["perimetre"]}
    return "." in p or txt(genre) in p


def date_txt(s):
    return time.strftime("%d/%m/%Y", time.localtime(s)) if entier(s) and s > 0 else "date inconnue"


def jour_txt(s):
    return time.strftime("%d/%m", time.localtime(s))


def familles(cles):
    """Familles d'identifiants d'un épisode ({'tvdb', 'tmdb'}) ; vide pour un film."""
    return {k[1] for k in cles if k[0] == "ep"}


def nom_disque(d, n):
    return d.get("nom") or "disque %d" % (n + 1)


def calculer(inv, garder=None, kodi=None, locaux=(), maintenant=None, absence=MUETTE):
    """inv : inventaire déjà lu (dict), ou None si la station n'a rien donné ; absence dit pourquoi (MUETTE ou TROP_GROS).
    locaux : identifiants uuid:… connus de usb-bibliotheque.
    -> {"etat": "ok"|"muette"|"trop-gros"|"illisible", "raisons": [...], "disques": [{id, nom, present, vu_le, titres: [{nom, verdict, ou, raison}]}]}"""
    t0 = time.time() if maintenant is None else maintenant
    if inv is None:
        return {"etat": "trop-gros" if absence == TROP_GROS else "muette", "raisons": [absence], "disques": []}
    try:
        inv = valider(inv)
    except Refus as e:
        return {"etat": "illisible", "raisons": ["relevé illisible (%s)" % e], "disques": []}
    D = inv["disques"]
    ids = identites(inv, kodi)
    reel, rendre, lien, repondu = station(inv, garder, t0)
    frais = t0 - FRAIS_S <= inv["releve"] <= t0 + FUTUR_S
    globales = []
    if inv["releve"] < t0 - FRAIS_S:
        globales.append("relevé du %s, de plus de 24 h" % date_txt(inv["releve"]))
    elif inv["releve"] > t0 + FUTUR_S:
        globales.append("relevé daté du futur")
    connus = {txt(d["id"]) for d in D if d["id"]}
    manquants = sorted(u for u in {txt(x) for x in locaux} if u not in connus)
    if manquants:
        globales.append("%d disque(s) connu(s) de la box absent(s) du relevé" % len(manquants))
    for n, d in enumerate(D):
        if not d["present"]:
            globales.append("%s débranché (vu le %s)" % (nom_disque(d, n), date_txt(d["vu_le"])))
        elif not d["fichiers_complets"]:
            globales.append("%s relevé en partie" % nom_disque(d, n))
    # exemplaires connus sur les disques de la box : un fichier listé existe, même sur un disque débranché
    ou = {}
    non_identifies = {}
    episodes = {}                                        # disque -> familles d'identifiants de chacun de ses épisodes
    for (n, c), (cles, _) in ids.items():
        if not video(c):
            continue
        if familles(cles):
            episodes.setdefault(n, []).append(familles(cles))
        if not cles:
            non_identifies[n] = non_identifies.get(n, 0) + 1
        for k in cles:
            ou.setdefault(k, set()).add(n)
    out = []
    for n, d in enumerate(D):
        groupes = {}
        for f in d["fichiers"]:
            c = txt(f["chemin"])
            if not video(c):
                continue
            cles, nom = ids[(n, c)]
            groupes.setdefault(cles or ("?", c), (cles, nom, c.split("/", 1)[0]))
        titres = []
        for cles, nom, haut in groupes.values():
            ailleurs = sorted({m for k in cles for m in ou.get(k, ()) if m != n})
            surs, douteux = [], []                       # sûrs : disque branché et relevé frais, vraie copie de la station
            for m in ailleurs:
                x = D[m]
                if not x["present"]:
                    douteux.append("%s (débranché, vu le %s)" % (nom_disque(x, m), date_txt(x["vu_le"])))
                else:
                    (surs if frais else douteux).append(nom_disque(x, m))
            if cles & reel:
                (surs if frais else douteux).append("la station")
            if cles & rendre:                            # l'âge de propositions.json est déjà contrôlé ; la copie peut partir : c'est dit
                surs.append("la station (copie proposée à rendre)")
            if surs:
                titres.append({"nom": nom, "verdict": AILLEURS, "ou": surs + douteux, "raison": ""})
                continue
            if douteux:                                  # seule une copie incertaine : jamais rassurer sans réserve
                raison = ("le %s, il était aussi sur %s" % (jour_txt(inv["releve"]), ", ".join(douteux)) if not frais
                          else "aussi sur %s, à vérifier" % ", ".join(douteux))
                titres.append({"nom": nom, "verdict": VERIFIER, "ou": douteux, "raison": raison})
                continue
            raisons = list(globales)
            mes = familles(cles)
            for m, L in sorted(episodes.items()):
                if m != n and mes and any(not (f & mes) for f in L):
                    raisons.append("%s : épisode(s) identifié(s) autrement (%s ici), comparaison impossible" % (nom_disque(D[m], m), " / ".join(sorted(mes))))
            if not cles:
                raisons.append("titre non identifié (ni tmdb ni tvdb)")
            elif not cles & repondu:
                raisons.append("la station n'a rien dit de ce titre")
            genre = "Séries" if any(k[0] == "ep" for k in cles) else "Films"
            for m, x in enumerate(D):
                if not _couvre(x, genre):
                    raisons.append("%s : %s/ hors du relevé" % (nom_disque(x, m), genre))
                if m != n and non_identifies.get(m):
                    raisons.append("%s : %d vidéo(s) non identifiée(s)" % (nom_disque(x, m), non_identifies[m]))
            titres.append({"nom": nom, "verdict": VERIFIER if raisons else SEUL, "ou": [], "raison": " ; ".join(dict.fromkeys(raisons))})
        titres.sort(key=lambda x: ({SEUL: 0, VERIFIER: 1, AILLEURS: 2}[x["verdict"]], txt(x["nom"])))
        out.append({"id": d["id"], "nom": nom_disque(d, n), "present": d["present"], "vu_le": d["vu_le"], "titres": titres})
    return {"etat": "ok", "raisons": globales, "disques": out}


# ---------------------------------------------------------------- lecture à la station (à l'ouverture de l'écran, jamais au repos)
def lire_station(base, route, taille_max=TAILLE_INVENTAIRE, delai=DELAI):
    """-> (dict, "") ; (None, MUETTE) si la station ne répond pas, répond autre chose que 200, ou du JSON illisible ;
    (None, TROP_GROS) au-delà de taille_max (jamais lu en partie). Aucun jeton envoyé, GET seul."""
    if not isinstance(base, str) or not base.startswith(("http://", "https://")):
        return None, MUETTE
    req = urllib.request.Request(base.rstrip("/") + route, method="GET")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "kodi-mes-disques/1.1")
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            if r.status != 200:
                return None, MUETTE
            b = r.read(taille_max + 1)
            if len(b) > taille_max:
                return None, TROP_GROS
            d = json.loads(b.decode("utf-8"))
            return (d, "") if isinstance(d, dict) else (None, MUETTE)
    except (urllib.error.URLError, OSError, ValueError):
        return None, MUETTE
