#!/usr/bin/env python3
"""films-rattachement.py (films-rattachement-20261230) : fichiers de film rattachés peut-être au MAUVAIS film dans Radarr. Pendant pour
les films de scripts/episodes-rattachement.py (Sonarr). LECTURE SEULE : GET /movie et /history (paginé) sur 127.0.0.1, rien d'autre.
AUCUNE correction : ni renommage, ni déplacement, ni rattachement, ni commande, ni recherche, aucune requête aux indexeurs. Le fichier
vidéo n'est jamais lu : la durée est celle que Radarr a déjà relevée (movieFile.mediaInfo.runTime).

Pour chaque film qui a un fichier, le NOM D'ORIGINE du fichier est lu, du plus parlant au moins parlant : nom de la publication
importée (historique « downloadFolderImported » : sourceTitle, puis dossier et nom de droppedPath), originalFilePath du fichier, sceneName.
Les noms faits par Radarr lui-même (« Titre (2015) {tmdb-…} … », renommages) ne disent rien de plus que le film rattaché : écartés.
Le titre, l'année, le numéro de suite et la marque d'édition lus dans ce nom sont comparés au film rattaché (titre, titre original, titres
alternatifs de TMDB ; année, et années de sortie en salle, numérique, physique). Constats, toujours « à vérifier », confiance en mots :
  - autre-film       : le titre du nom est celui d'un AUTRE film de la bibliothèque (et pas du film rattaché) ;
  - titre-different  : le titre du nom ne ressemble à aucun titre du film rattaché ni d'un autre film (titre étranger absent de TMDB,
                       ou autre film absent de la bibliothèque) ; confiance relevée si la durée ne colle pas non plus ;
  - annee-differente : même titre, année écartée d'au moins 2 ans de toutes les dates du film : remake ou autre film du même nom ;
                       « forte » si un autre film de la bibliothèque porte ce titre et cette année ;
  - suite-confondue  : même titre, mais le numéro de suite du nom (« 2 », « III », « Chapitre 4 ») n'est dans aucun titre du film,
                       ou le film rattaché est numéroté et le nom non ; « forte » si l'autre épisode de la saga est dans la bibliothèque ;
  - duree-longue / duree-courte : la durée du fichier s'écarte fort du runtime TMDB (plus de max(15 min, 15 %) au-dessus ; moins de
                       75 % et 15 min en dessous) : autre film ou autre montage possible. Une marque d'édition longue (movieFile.edition,
                       {edition-X} du nom, « Extended », « Director's Cut », « IMAX », « Unrated », « Version longue »… dans le nom
                       d'origine) explique un fichier jusqu'à 1,6 fois le runtime : compté « édition normale », non signalé ;
  - meme-fichier     : le même chemin, le même nom d'origine ou la même taille exacte (empreinte de taille) rattaché à deux films.
Un runtime inconnu (0) ne dit rien. Un titre générique ou illisible n'est jamais comparé. Un seul constat de titre par fichier.
Faux positifs ÉCARTÉS (comptés dans « ecartes », jamais signalés), chacun tiré du relevé réel du 30/12 et gardé par un essai :
  - titre-etranger    : titre sans rapport mais année et durée d'accord (titre anglais absent des titres de TMDB, faute de frappe) ;
  - annee-du-nom      : même titre, autre année, mais durée d'accord à 8 % près (année fausse dans le nom) ;
  - duree-exacte      : titre et année sans rapport, mais durée à 3 % près du film rattaché (nom faux, fichier juste) ;
  - duree-du-rattache : le nom désigne un autre film de la bibliothèque, mais la durée est celle du film rattaché et pas de l'autre ;
  - suite-sans-saga   : « Titre 1 », « Titre 4 - Sous-titre » : numéro de rang d'une collection, aucun autre film de la saga ;
  - runtime-douteux   : fichier plus court que TMDB, mais titre d'accord et au moins 70 min (runtime de TMDB faux) ;
  - taille-seule      : même taille à l'octet (copies « 700 Mo » d'un CD) mais durées différentes : pas le même fichier ;
  et « édition normale » : version longue marquée jusqu'à × 1,6, ou sans marque jusqu'à × 1,35 si titre et année s'accordent.
Un mot seul en commun ne désigne jamais un AUTRE film (« Dans les murs » n'est pas « Les Poings contre les murs ») ; un autre film ne
colle que si son numéro de suite s'accorde avec celui du nom.
Modes : --simuler (défaut : n'écrit rien) | --appliquer (écrit le rapport, toujours sans rien envoyer à Radarr). --json : dernière ligne
= résumé JSON. Rapport : /var/lib/media-controle/films-rattachement.json et .md (FILMS_SORTIE pour les essais).
Code de retour : 0 contrôle fait (avec ou sans constat) ; 1 Radarr injoignable ; 2 usage.
Essais : scripts/tests/films-rattachement-test.py (faux Radarr, titres inventés)."""
import json, os, re, sys, time, unicodedata, urllib.request

PILE = os.environ.get("FILMS_PILE", "/srv/media-stack")
RADARR = os.environ.get("FILMS_RADARR_URL", "http://127.0.0.1:7878").rstrip("/")
SECRETS = os.environ.get("FILMS_SECRETS", PILE + "/secrets")
SORTIE = os.environ.get("FILMS_SORTIE", "/var/lib/media-controle")
PLAFOND = 500
PAGE = 1000

SEUIL_TITRE = 0.6            # ressemblance minimale pour dire « même titre »
SEUIL_AUTRE = 0.85           # un autre film de la bibliothèque doit coller au moins à ce point
ECART_ANNEE = 2              # années d'écart (avec toutes les dates du film) pour un constat
DUREE_LONGUE = (15, 0.15)    # au-dessus : plus de max(15 min, 15 %)
DUREE_COURTE = (15, 0.75)    # en dessous : moins de 75 % du runtime ET plus de 15 min d'écart
EDITION_MAX = 1.6            # une édition longue explique jusqu'à 1,6 × le runtime
EDITION_PROBABLE = 1.35      # sans marque, titre et année d'accord : version longue probable jusqu'à 1,35 × le runtime
DUREE_ACCORD = 0.08          # durée « d'accord » : moins de 8 % d'écart avec le runtime
DUREE_FILM = 70              # un fichier d'au moins 70 min est un long métrage (runtime TMDB plus court qu'annoncé : douteux)
RUNTIME_MIN = 20             # runtime TMDB plus court (court métrage) : durées non comparées en proportion seule

_VIDES = set("the a an of to and or in on at for by with is le la les l un une des de du d et ou en au aux a sur pour dans par avec "
             "der die das el los las il lo gli".split())
_GENERIQUES = set("film movie video sample extrait trailer bande annonce bonus tri divers nouveau dossier disney pixar collection "
                  "integrale saga films".split())
_TECH = re.compile(r"(?<![a-z0-9])(?:2160p|1080p|1080i|720p|576p|480p|4k|4klight|uhd|hdr|hdr10|dv|web|webdl|web-dl|webrip|hdtv|bluray|blu-ray|"
                   r"bdrip|brrip|dvdrip|dvd|dvdscr|hdrip|remux|x264|x265|h264|h265|hevc|avc|xvid|divx|multi|multi2|french|truefrench|"
                   r"vff|vfq|vfi|vf2|vf|vof|vo|vostfr|subfrench|amzn|dsnp|nf|hmax|atvp|proper|repack|internal|aac|ac3|eac3|dts|ddp|"
                   r"dd5|truehd|atmos|10bit|8bit|hybrid|mhd|light|custom|fansub|eng|english|vfstfr)(?![a-z0-9])", re.I)
_EDITION_LONGUE = re.compile(r"(?<![a-z])(?:extended|director'?s?[ ._-]?cut|directors|imax|unrated|uncut|uncensored|ultimate|final[ ._-]?cut|"
                             r"version[ ._-]?longue|longue|integrale|int[ée]grale|redux|rogue[ ._-]?cut|special[ ._-]?edition|"
                             r"[ée]dition[ ._-]?sp[ée]ciale|open[ ._-]?matte|black[ ._-]?and[ ._-]?chrome|despecialized)(?![a-z])", re.I)
_EDITION = re.compile(r"\{edition-([^}]*)\}", re.I)
_ANNEE = re.compile(r"(?<![0-9])(19[0-9]{2}|20[0-9]{2})(?![0-9])")
_ROMAINS = {"ii": 2, "iii": 3, "iv": 4, "vi": 6, "vii": 7, "viii": 8, "ix": 9}
_EXT = re.compile(r"\.(mkv|mp4|avi|m4v|mov|wmv|ts|m2ts|mpg|mpeg|iso|webm|flv|divx|ogm)$", re.I)


# ---------------------------------------------------------------- lecture d'un nom
def annee_max():
    return time.localtime().tm_year + 1


def lire_nom(nom):
    """Nom de fichier ou de publication (sans dossier) -> (titre, année ou None, édition longue lue ou ""). Titre "" si rien de lisible."""
    base = _EXT.sub("", (nom or "").strip())
    base = re.sub(r"^\s*(?:\[[^\]]*\]\s*)+", "", base)                     # « [Groupe] Titre »
    base = re.sub(r"[._]", " ", base)
    base = re.sub(r"^\s*\d{1,3}\s*-\s+", "", base)                           # « 05 - Titre » (rang dans une liste)
    edition = _EDITION_LONGUE.search(base)
    annee, titre = None, None
    for m in reversed(list(_ANNEE.finditer(base))):                          # dernière année précédée d'au moins un mot
        a = int(m.group(1))
        avant = base[:m.start()]
        if 1900 <= a <= annee_max() and re.search(r"[A-Za-zÀ-ÿ0-9]", avant):
            annee, titre = a, avant
            break
    if titre is None:
        titre = base
    coupe = [len(titre)] + [x.start() for x in (re.search(r"[\[{]", titre), _TECH.search(titre), _EDITION_LONGUE.search(titre)) if x]
    titre = titre[:min(coupe)]
    titre = re.sub(r"\((?:france|fr|us|uk|vf|vo|vost|vostfr)\)", " ", titre, flags=re.I)
    titre = re.sub(r"[()\s\-–:,]+$", "", titre).strip(" -–:(")
    return titre.strip(), annee, (edition.group(0) if edition else "")


def mots(titre):
    """Titre -> mots utiles : sans accents ni ponctuation ni articles ; chiffres romains II à IX en chiffres ; nombres gardés."""
    t = unicodedata.normalize("NFKD", titre or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"(?<![a-z])(qu|[ldjmnstc])['’`]", " ", t)
    t = re.sub(r"['’`]", "", t).replace("&", " and ")
    l = []
    for w in re.sub(r"[^a-z0-9]+", " ", t).split():
        w = str(_ROMAINS[w]) if w in _ROMAINS else w
        if w not in _VIDES and (len(w) > 1 or w.isdigit()):           # « Witch.s » : le « s » isolé ne compte pas
            l.append(w)
    return l


def signifiant(l):
    return any((len(w) >= 3 or w.isdigit()) and w not in _GENERIQUES for w in l)


def numeros(l):
    """Numéros de suite d'une liste de mots : petits nombres (1 à 20), hors années."""
    return {int(w) for w in l if w.isdigit() and 1 <= int(w) <= 20}


def _proches(a, b):
    if a == b or (len(a) >= 3 and (a + "s" == b or b + "s" == a)):     # pluriel : « Hot Shot » / « Hot Shots »
        return True
    if a.isdigit() or b.isdigit() or min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 2:
        return False
    if a.startswith(b) or b.startswith(a):
        return True
    if abs(len(a) - len(b)) == 1:
        c, g = (a, b) if len(a) < len(b) else (b, a)
        return any(g[:i] + g[i + 1:] == c for i in range(len(g)))
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def ressemblance(a, b, strict=False):
    """Deux listes de mots -> 0 à 1 : le meilleur du Dice (mots proches comptés), de l'inclusion du plus court (tous ses mots dans
    l'autre : « Woody Allen - Manhattan » / « Manhattan », « Arthur 3 » / « Arthur 3 : La guerre des deux mondes » ; un titre d'un seul
    mot doit en avoir au moins 4 lettres) et des mots soudés (« Realsteel » / « Real Steel »)."""
    a = [w for w in a if not (w.isdigit() and 1 <= int(w) <= 20)]          # le numéro de suite se juge à part
    b = [w for w in b if not (w.isdigit() and 1 <= int(w) <= 20)]
    if not a or not b:
        return 0.0
    if "".join(a) == "".join(b):
        return 1.0
    reste, n = list(b), 0
    for w in a:
        for i, v in enumerate(reste):
            if _proches(w, v):
                n += 1
                del reste[i]
                break
    dice = 2.0 * n / (len(a) + len(b))
    court = min(len(a), len(b))
    seul = (a if len(a) <= len(b) else b)[0] if court == 1 else ""
    inclus = n / court if court >= 2 or (not strict and len(seul) >= 4 and seul not in _GENERIQUES) else 0.0
    return max(dice, inclus * 0.95)


# ---------------------------------------------------------------- noms d'origine
def _fait_par_radarr(nom):
    return bool(re.search(r"\{(?:tmdb|imdb)-", nom or ""))


def _parties(chemin):
    return [x for x in re.split(r"[\\/]", chemin or "") if x]


def imports_du_fichier(mf, imports):
    """Imports (historique) du fichier : par son identifiant, à défaut par le chemin importé, en remontant les renommages de Radarr
    (un fichier réimporté ou renommé change parfois d'identifiant)."""
    l = list(imports["id"].get(str(mf.get("id")), []))
    p, vus = mf.get("path") or "", set()
    while p and p not in vus:
        vus.add(p)
        l += [h for h in imports["chemin"].get(p, []) if h not in l]
        p = imports["renommage"].get(p)
    return l


def noms_origine(film, imports):
    """-> [(nom, provenance)] du plus parlant au moins parlant ; noms faits par Radarr écartés."""
    mf = film.get("movieFile") or {}
    l = []
    for h in imports_du_fichier(mf, imports):
        if h.get("sourceTitle"):
            l.append((h["sourceTitle"], "publication importée"))
        p = _parties((h.get("data") or {}).get("droppedPath"))
        if p:
            l.append((p[-1], "nom importé"))
            if len(p) >= 2:
                l.append((p[-2], "dossier importé"))
    p = _parties(mf.get("originalFilePath"))
    if p:
        l.append((p[-1], "nom d'origine"))
        if len(p) >= 2:
            l.append((p[-2], "dossier d'origine"))
    if mf.get("sceneName"):
        l.append((mf["sceneName"], "nom de publication"))
    vus, out = set(), []
    for n, prov in l:
        if n and n not in vus and not _fait_par_radarr(n) and not re.fullmatch(r"[\d\s\-_.]+", n):
            vus.add(n)
            out.append((n, prov))
    return out


def lecture(film, imports):
    """-> dict : nom retenu, provenance, titre, mots, année, édition lue dans les noms."""
    noms = noms_origine(film, imports)
    edition = ""
    for n, _ in noms:
        e = lire_nom(n)[2]
        if e:
            edition = e
            break
    retenu = None
    for n, prov in noms:
        t, a, _ = lire_nom(n)
        m = mots(t)
        if not signifiant(m):
            continue
        if retenu is None:
            retenu = {"nom": n, "provenance": prov, "titre": t, "mots": m, "annee": a}
            if a is not None:
                break
        elif retenu["annee"] is None and a is not None and ressemblance(m, retenu["mots"]) >= SEUIL_TITRE:
            retenu["annee"] = a                                            # année prise au dossier de la même publication
            break
    return retenu, edition, noms


# ---------------------------------------------------------------- film rattaché
def titres_du_film(film):
    t = [film.get("title"), film.get("originalTitle"), film.get("sortTitle")]
    t += [a.get("title") for a in film.get("alternateTitles") or []]
    out = []
    for x in t:
        m = mots(x)
        if m and m not in out:
            out.append(m)
    return out


def annees_du_film(film):
    a = {film.get("year")} if film.get("year") else set()
    for k in ("inCinemas", "digitalRelease", "physicalRelease", "secondaryYear"):
        v = film.get(k)
        if isinstance(v, int) and v > 1800:
            a.add(v)
        elif isinstance(v, str) and re.match(r"\d{4}", v):
            a.add(int(v[:4]))
    return a


def duree_minutes(texte):
    try:
        p = [int(x) for x in str(texte or "").strip().split(":")]
    except ValueError:
        return None
    if not p or len(p) > 3:
        return None
    s = sum(v * 60 ** i for i, v in enumerate(reversed(p)))
    return s / 60.0 if s > 0 else None


def edition_du_fichier(film, edition_nom):
    """-> marque d'édition longue (texte) ou "" : movieFile.edition, {edition-X} du nom actuel, ou mot lu dans le nom d'origine."""
    mf = film.get("movieFile") or {}
    for e in (mf.get("edition") or "", " ".join(_EDITION.findall(mf.get("relativePath") or "")), edition_nom or ""):
        if e and _EDITION_LONGUE.search(e):
            return e
    return ""


def _film(f):
    return "%s (%s)" % (f.get("title") or "?", f.get("year") or "?")


# ---------------------------------------------------------------- index de la bibliothèque
class Index:
    """Mots -> films, pour chercher vite un autre film de la bibliothèque qui colle au titre lu."""

    def __init__(self, films):
        self.titres, self.par_mot = {}, {}
        for f in films:
            ts = titres_du_film(f)
            self.titres[f.get("id")] = (f, ts)
            for m in ts:
                for w in set(m):
                    if len(w) >= 3 and w not in _GENERIQUES:
                        self.par_mot.setdefault(w, set()).add(f.get("id"))

    def chercher(self, m, sauf):
        """-> [(note, film, mots du titre)] des autres films, meilleurs d'abord."""
        ids = set()
        for w in set(m):
            ids |= self.par_mot.get(w, set())
        ids.discard(sauf)
        out = []
        for i in ids:
            f, ts = self.titres[i]
            note, meilleur = max((ressemblance(m, t, strict=True), t) for t in ts)   # un mot seul en commun ne désigne pas un autre film
            out.append((note, f, meilleur))
        return sorted(out, key=lambda x: (-x[0], x[1].get("id") or 0))


def meilleur_titre(m, titres):
    if not titres:
        return 0.0, []
    return max(((ressemblance(m, t), t) for t in titres), key=lambda x: x[0])


# ---------------------------------------------------------------- analyse
def analyser(films, historique):
    """films : /movie de Radarr ; historique : enregistrements de /history. -> résumé (dict). Rien n'est écrit nulle part."""
    imports = {"id": {}, "chemin": {}, "renommage": {}}
    for h in sorted(historique or [], key=lambda x: x.get("date") or ""):
        d = h.get("data") or {}
        if h.get("eventType") == "downloadFolderImported":
            if d.get("fileId"):
                imports["id"].setdefault(str(d["fileId"]), []).append(h)
            if d.get("importedPath"):
                imports["chemin"].setdefault(d["importedPath"], []).append(h)
        elif h.get("eventType") == "movieFileRenamed" and d.get("path") and d.get("sourcePath"):
            imports["renommage"].setdefault(d["path"], d["sourcePath"])
    avec = [f for f in films if f.get("hasFile") and f.get("movieFile")]
    index = Index(films)
    comptes = {"films": len(films), "avec-fichier": len(avec), "nom-lisible": 0, "sans-nom-origine": 0, "titre-confirme": 0,
               "annee-confirmee": 0, "duree-comparee": 0, "duree-ok": 0, "edition-normale": 0}
    constats, editions, ecartes = [], [], []

    def constat(genre, film, conf, detail, lu=None, propose=None, **extra):
        mf = film.get("movieFile") or {}
        if propose is not None and genre != "meme-fichier":
            # la durée départage : d'accord avec le film rattaché et pas avec le film proposé -> le nom se trompe, pas Radarr
            d = duree_minutes((mf.get("mediaInfo") or {}).get("runTime"))
            r1, r2 = film.get("runtime") or 0, propose.get("runtime") or 0
            if d and r1 >= RUNTIME_MIN and r2 >= RUNTIME_MIN:
                a1, a2 = abs(d - r1) <= DUREE_ACCORD * r1, abs(d - r2) <= DUREE_ACCORD * r2
                if a1 and not a2:
                    ecarte("duree-du-rattache", film, lu, "%s ; mais la durée (%d min) est celle du film rattaché (%d min), pas celle de %s (%d min)"
                           % (genre, round(d), r1, _film(propose), r2))
                    return None
                if a2 and not a1:
                    conf = "forte"
                    detail = detail.replace(" ; à vérifier", " ; la durée (%d min) est celle de %s ; à vérifier" % (round(d), _film(propose)))
        c = {"genre": genre, "film": film.get("title") or "?", "annee": film.get("year"), "film_id": film.get("id"),
             "fichier": mf.get("relativePath") or "", "nom_origine": (lu or {}).get("nom", ""), "provenance": (lu or {}).get("provenance", ""),
             "confiance": conf, "detail": detail}
        if propose:
            c["propose"] = {"film_id": propose.get("id"), "film": propose.get("title"), "annee": propose.get("year"),
                            "a_un_fichier": bool(propose.get("hasFile"))}
        c.update(extra)
        constats.append(c)
        return c

    def ecarte(regle, film, lu, raison):
        ecartes.append({"regle": regle, "film": film.get("title") or "?", "annee": film.get("year"), "film_id": film.get("id"),
                        "nom_origine": (lu or {}).get("nom", ""), "raison": raison})

    for f in sorted(avec, key=lambda x: x.get("id") or 0):
        mf = f["movieFile"]
        lu, edition_nom, noms = lecture(f, imports)
        titres = titres_du_film(f)
        annees = annees_du_film(f)
        # ---- durée : « ok » (moins de 8 % d'écart), « longue », « courte », « proche » (entre les deux) ou None (inconnue)
        duree, runtime = duree_minutes((mf.get("mediaInfo") or {}).get("runTime")), f.get("runtime") or 0
        verdict_duree, texte_duree = None, ""
        edition = edition_du_fichier(f, edition_nom)
        if duree and runtime:
            comptes["duree-comparee"] += 1
            ecart = duree - runtime
            texte_duree = "%d min pour %d min annoncées (× %.2f)" % (round(duree), runtime, duree / runtime)
            if ecart > max(DUREE_LONGUE[0], DUREE_LONGUE[1] * runtime):
                verdict_duree = "longue"
            elif ecart < -DUREE_COURTE[0] and duree < DUREE_COURTE[1] * runtime:
                verdict_duree = "courte"
            else:
                verdict_duree = "ok" if abs(ecart) <= DUREE_ACCORD * runtime else "proche"
                comptes["duree-ok"] += 1
        duree_ok = verdict_duree == "ok" and runtime >= RUNTIME_MIN
        hors = verdict_duree in ("longue", "courte")
        # ---- titre, année, suite
        titre_ok = annee_ok = None
        if lu is None:
            comptes["sans-nom-origine"] += 1
        else:
            comptes["nom-lisible"] += 1
            note, proche = meilleur_titre(lu["mots"], titres)
            n_nom = numeros(lu["mots"])
            # un autre film ne « colle » que si son numéro de suite s'accorde avec celui du nom (« La Reine 3 » n'est pas « La Reine »)
            autres = [a for a in index.chercher(lu["mots"], f.get("id")) if numeros(a[2]) == n_nom or (n_nom and n_nom <= numeros(a[2]))]
            autre = autres[0] if autres else (0.0, None, [])
            titre_ok = note >= SEUIL_TITRE
            if lu["annee"] is not None and annees:
                annee_ok = min(abs(lu["annee"] - a) for a in annees) < ECART_ANNEE
            if titre_ok:
                comptes["titre-confirme"] += 1
                proches = [t for t in titres if ressemblance(lu["mots"], t) >= SEUIL_TITRE]
                if n_nom and not any(n_nom & numeros(t) for t in titres):
                    saga = [a for a in autres if a[0] >= SEUIL_TITRE and n_nom & numeros(a[2])]
                    if saga:
                        constat("suite-confondue", f, "forte", "nom « %s » (numéro %s) : %s de la bibliothèque porte ce numéro, pas %s ; "
                                "à vérifier" % (lu["titre"], "/".join(map(str, sorted(n_nom))), _film(saga[0][1]), _film(f)), lu, saga[0][1])
                    else:
                        ecarte("suite-sans-saga", f, lu, "numéro du nom absent des titres du film, aucun autre film de la saga dans la bibliothèque")
                elif not n_nom and proches and all(numeros(t) for t in proches):
                    nu = [a for a in autres if a[0] >= SEUIL_AUTRE and not numeros(a[2])
                          and (lu["annee"] is None or lu["annee"] in annees_du_film(a[1]))]
                    if nu:
                        constat("suite-confondue", f, "forte" if lu["annee"] is not None else "moyenne",
                                "nom « %s » sans numéro, rattaché à %s ; %s de la bibliothèque colle sans numéro ; à vérifier"
                                % (lu["titre"], _film(f), _film(nu[0][1])), lu, nu[0][1])
                suite = any(c["film_id"] == f.get("id") and c["genre"] == "suite-confondue" for c in constats)
                if annee_ok is False and not suite:                    # un seul constat par fichier : la suite dit déjà l'autre année
                    meme = [a for a in autres if a[0] >= SEUIL_AUTRE and lu["annee"] in annees_du_film(a[1])]
                    if meme:
                        constat("annee-differente", f, "forte", "nom « %s » (%d) : c'est %s, de la bibliothèque, pas %s (remake ou suite "
                                "du même nom) ; à vérifier" % (lu["titre"], lu["annee"], _film(meme[0][1]), _film(f)), lu, meme[0][1])
                    elif duree_ok:
                        ecarte("annee-du-nom", f, lu, "année du nom (%d) écartée des dates du film, mais durée d'accord (%s)" % (lu["annee"], texte_duree))
                    else:
                        constat("annee-differente", f, "moyenne" if hors else "faible",
                                "nom « %s » (%d), rattaché à %s (dates %s) : remake ou autre film du même nom possible%s ; à vérifier" % (
                                    lu["titre"], lu["annee"], _film(f), "/".join(map(str, sorted(annees))),
                                    ", durée aussi différente : " + texte_duree if hors else ""), lu)
                elif annee_ok:
                    comptes["annee-confirmee"] += 1
            elif autre[1] is not None and autre[0] >= SEUIL_AUTRE and (lu["annee"] is None or lu["annee"] in annees_du_film(autre[1])):
                constat("autre-film", f, "forte" if (lu["annee"] is not None or hors) and not duree_ok else "moyenne",
                        "nom « %s »%s : titre de %s, de la bibliothèque, pas de %s%s ; à vérifier" % (
                            lu["titre"], " (%d)" % lu["annee"] if lu["annee"] else "", _film(autre[1]), _film(f),
                            " ; durée aussi différente : " + texte_duree if hors else ""), lu, autre[1], note=round(note, 2))
            elif annee_ok is not False and (duree_ok or (annee_ok and verdict_duree in ("courte", "proche") and duree >= DUREE_FILM)):
                # titre étranger absent de TMDB (« Ruby Red » / « Rouge rubis ») ou mal écrit (« Grimbsy ») : l'année et la durée parlent
                ecarte("titre-etranger", f, lu, "titre sans rapport, mais %s" % ("année et durée d'accord" if annee_ok and duree_ok else
                                                                                  "durée d'accord" if duree_ok else "année d'accord et durée d'un long métrage"))
            elif annee_ok is False and verdict_duree == "ok" and abs(duree - runtime) <= 0.03 * runtime and runtime >= RUNTIME_MIN:
                # le nom d'un film pour un fichier qui dure exactement comme un autre : le nom est faux, pas le rattachement
                ecarte("duree-exacte", f, lu, "titre et année sans rapport, mais durée au plus près du film rattaché (%s)" % texte_duree)
            else:
                conf = "forte" if annee_ok is False and hors else "moyenne" if annee_ok is False or hors else "faible"
                constat("titre-different", f, conf, "nom « %s »%s sans rapport avec les %d titres connus de %s%s%s ; à vérifier" % (
                    lu["titre"], " (%d)" % lu["annee"] if lu["annee"] else "", len(titres), _film(f),
                    " (année d'accord)" if annee_ok else " (autre année)" if annee_ok is False else "",
                    " ; durée aussi différente : " + texte_duree if hors else ""), lu, note=round(note, 2))
        # ---- durée seule (le titre colle ou ne se lit pas)
        couvert = any(e["film_id"] == f.get("id") and e["regle"] == "titre-etranger" for e in ecartes)
        if hors and not couvert and not any(c["film_id"] == f.get("id") and "durée aussi" in c["detail"] for c in constats):
            r = duree / runtime
            if verdict_duree == "longue" and edition and duree <= EDITION_MAX * runtime:
                comptes["edition-normale"] += 1
                editions.append({"film": f.get("title"), "annee": f.get("year"), "film_id": f.get("id"), "edition": edition,
                                 "duree": round(duree), "runtime": runtime, "marque": True})
            elif verdict_duree == "longue" and titre_ok and annee_ok and r <= EDITION_PROBABLE:
                # « Le Seigneur des anneaux » en version longue sans marque dans le nom : titre et année d'accord, allongement modéré
                comptes["edition-normale"] += 1
                editions.append({"film": f.get("title"), "annee": f.get("year"), "film_id": f.get("id"), "edition": "version longue probable (sans marque)",
                                 "duree": round(duree), "runtime": runtime, "marque": False})
            elif verdict_duree == "courte" and titre_ok and annee_ok is not False and duree >= DUREE_FILM:
                # titre d'accord et fichier de long métrage : le runtime de TMDB est plus probablement faux (« 240 min » pour un spectacle)
                ecarte("runtime-douteux", f, lu, "fichier plus court que le runtime de TMDB, mais titre d'accord et durée d'un long métrage (%s)" % texte_duree)
            elif verdict_duree == "longue":
                conf = "moyenne" if r >= 1.8 or titre_ok is False or lu is None else "faible"
                constat("duree-longue", f, conf, "fichier plus long : %s ; autre film, autre montage ou plusieurs films possible%s%s ; à vérifier" % (
                    texte_duree, " (édition « %s », mais au-delà de × %.1f)" % (edition, EDITION_MAX) if edition else " (aucune marque d'édition)",
                    "" if lu else " ; aucun nom d'origine lisible"), lu, duree=round(duree, 1), runtime=runtime)
            else:
                conf = "moyenne" if r < 0.5 or lu is None else "faible"
                constat("duree-courte", f, conf, "fichier plus court : %s ; extrait, partie d'un film, autre montage ou autre film possible ; "
                        "à vérifier" % texte_duree, lu, duree=round(duree, 1), runtime=runtime)
    # ---- même fichier, même nom d'origine, même empreinte (taille exacte ET durée à la minute) pour deux films. Une taille seule ne
    # suffit pas : les copies « 700 Mo » d'un CD ont souvent la même taille à l'octet près (écarté, compté « taille-seule »).
    groupes = {}
    for f in avec:
        mf = f["movieFile"]
        d = duree_minutes((mf.get("mediaInfo") or {}).get("runTime"))
        if mf.get("path"):
            groupes.setdefault(("chemin", mf["path"]), []).append(f)
        if mf.get("originalFilePath") and not _fait_par_radarr(mf["originalFilePath"]):
            groupes.setdefault(("nom d'origine", mf["originalFilePath"]), []).append(f)
        if isinstance(mf.get("size"), int) and mf["size"] > 50 * 1024 * 1024:
            groupes.setdefault(("taille", mf["size"]), []).append((f, d))
    deja = set()
    for (genre, valeur), fl in sorted(groupes.items(), key=lambda x: str(x[0])):
        if genre == "taille":
            durees = [d for _, d in fl]
            fl = [x for x, _ in fl]
            if len(fl) >= 2 and not (all(durees) and max(durees) - min(durees) <= 1):
                ecarte("taille-seule", fl[0], None, "même taille exacte (%d octets) que %s, mais durées différentes : pas le même fichier"
                       % (valeur, ", ".join(_film(y) for y in fl[1:])))
                continue
        ids = tuple(sorted({x.get("id") for x in fl}))
        if len(ids) < 2 or ids in deja:
            continue
        deja.add(ids)
        conf = {"chemin": "forte", "nom d'origine": "moyenne", "taille": "forte"}[genre]
        for x in fl:
            constat("meme-fichier", x, conf, "même %s que %s ; un seul des films est le bon ; à vérifier" % (
                genre if genre != "taille" else "empreinte (taille exacte %d octets et même durée)" % valeur,
                ", ".join(_film(y) for y in fl if y is not x)), None, next(y for y in fl if y is not x))
    cc = {}
    for c in constats:
        cc[c["genre"]] = cc.get(c["genre"], 0) + 1
    return {"quand": int(time.time()), "quand_fr": time.strftime("%d/%m/%Y %H:%M"), "comptes": comptes, "par_genre": cc,
            "total": len(constats), "films_signales": len({c["film_id"] for c in constats}), "constats": constats[:PLAFOND],
            "editions_normales": editions, "ecartes": ecartes[:PLAFOND]}


GENRES = ("meme-fichier", "autre-film", "suite-confondue", "annee-differente", "titre-different", "duree-longue", "duree-courte")
LIBELLES = {"meme-fichier": "même fichier pour deux films", "autre-film": "titre d'un autre film de la bibliothèque",
            "suite-confondue": "suite confondue (numéro)", "annee-differente": "même titre, autre année (remake ou suite)",
            "titre-different": "titre sans rapport", "duree-longue": "fichier bien plus long que le film",
            "duree-courte": "fichier bien plus court que le film"}


# ---------------------------------------------------------------- Radarr (GET seulement)
def cle():
    for nom, var in (("apps.env", "RADARR_API_KEY="), ("radarr.env", "RADARR__AUTH__APIKEY=")):
        try:
            for l in open(os.path.join(SECRETS, nom), encoding="utf-8"):
                if l.startswith(var) and l.split("=", 1)[1].strip():
                    return l.split("=", 1)[1].strip()
        except OSError:
            pass
    return ""


def get(chemin, k):
    req = urllib.request.Request(RADARR + "/api/v3" + chemin, headers={"X-Api-Key": k})   # GET : aucune donnée envoyée
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def lire_tout(lire):
    films = lire("/movie")
    hist, page = [], 1
    while True:
        d = lire("/history?page=%d&pageSize=%d&sortKey=date&sortDirection=ascending" % (page, PAGE))
        recs = d.get("records") or []
        hist += [{"eventType": r.get("eventType"), "date": r.get("date"), "movieId": r.get("movieId"), "sourceTitle": r.get("sourceTitle"),
                  "data": {k: (r.get("data") or {}).get(k) for k in ("fileId", "droppedPath", "importedPath", "path", "sourcePath")}} for r in recs]   # rien d'autre gardé
        if not recs or page * PAGE >= (d.get("totalRecords") or 0) or page > 200:
            break
        page += 1
    return films, hist


def phrase(res):
    c = res["comptes"]
    if not res["total"]:
        return "%d films avec fichier, aucun constat (%d éditions longues normales)" % (c["avec-fichier"], c["edition-normale"])
    return "%d film(s) à vérifier sur %d avec fichier (%s) ; %d édition(s) longue(s) normale(s)" % (
        res["films_signales"], c["avec-fichier"], ", ".join("%s %d" % (g, res["par_genre"][g]) for g in GENRES if g in res["par_genre"]),
        c["edition-normale"])


def markdown(res):
    c = res["comptes"]
    l = ["# Films peut-être rattachés au mauvais film", "", "Relevé du %s. Lecture seule de Radarr : rien n'est corrigé ici." % res["quand_fr"], "",
         "- %d films, %d avec fichier ; nom d'origine lisible pour %d (titre confirmé %d, année confirmée %d) ; %d sans nom d'origine utile." % (
             c["films"], c["avec-fichier"], c["nom-lisible"], c["titre-confirme"], c["annee-confirmee"], c["sans-nom-origine"]),
         "- Durée comparée pour %d fichiers : %d d'accord, %d éditions longues normales." % (c["duree-comparee"], c["duree-ok"], c["edition-normale"]),
         "- **%d constat(s) sur %d film(s).**" % (res["total"], res["films_signales"]), ""]
    for g in GENRES:
        lot = [x for x in res["constats"] if x["genre"] == g]
        if not lot:
            continue
        l += ["## %s (%d)" % (LIBELLES[g].capitalize(), res["par_genre"][g]), "", "| Film | Confiance | Nom d'origine | Constat |", "|---|---|---|---|"]
        l += ["| %s (%s) | %s | `%s` | %s |" % (x["film"].replace("|", "/"), x["annee"], x["confiance"], x["nom_origine"].replace("|", "/").replace("`", "'"),
                                               x["detail"].replace("|", "/")) for x in lot]
        l.append("")
    return "\n".join(l) + "\n"


def ecrire(res):
    os.makedirs(SORTIE, exist_ok=True)
    for nom, texte in (("films-rattachement.json", json.dumps(res, ensure_ascii=False, indent=1)), ("films-rattachement.md", markdown(res))):
        tmp = os.path.join(SORTIE, nom + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(texte)
        os.replace(tmp, os.path.join(SORTIE, nom))


def main():
    args = sys.argv[1:]
    en_json = "--json" in args
    tout = "--tout" in args
    args = [a for a in args if a not in ("--json", "--tout")]
    if len(args) > 1 or (args and args[0] not in ("--simuler", "--appliquer")):
        print("usage : films-rattachement.py [--simuler | --appliquer] [--tout] [--json]", file=sys.stderr)
        return 2
    mode = args[0] if args else "--simuler"
    k = cle()
    try:
        films, hist = lire_tout(lambda chemin: get(chemin, k))
        res = analyser(films, hist)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        print("Radarr injoignable ou réponse illisible (%s) : contrôle non fait" % type(e).__name__)
        if en_json:
            print(json.dumps({"erreur": type(e).__name__}))
        return 1
    for x in res["constats"][:None if tout else 80]:
        print("  %-16s %-7s %s (%s) — %s" % (x["genre"], x["confiance"], x["film"], x["annee"], x["detail"]))
    print(phrase(res))
    if mode == "--appliquer":
        ecrire(res)
        print("rapport : %s/films-rattachement.md" % SORTIE)
    else:
        print("(simulation : rien écrit)")
    if en_json:
        print(json.dumps({"total": res["total"], "films_signales": res["films_signales"], "par_genre": res["par_genre"],
                          "comptes": res["comptes"], "phrase": phrase(res)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
