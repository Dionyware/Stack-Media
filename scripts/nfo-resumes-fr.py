#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nfo-resumes-fr.py (kodi-resumes-fr-20261228) : résumés d'épisode en français, dans les .nfo puis dans Kodi.

Pourquoi : jusqu'au 19/12 Sonarr écrivait une fiche .nfo par épisode, avec le résumé ANGLAIS de TheTVDB (ou « <plot /> » quand TheTVDB n'en a
pas). Kodi lit le .nfo avant son scraper TMDb (réglé en français) : ces épisodes gardent donc le résumé anglais, ou aucun. Les épisodes
sans .nfo, eux, sont déjà en français. Les titres ont été repris par nfo-episodes-fr.py ; cet outil fait la même chose pour <plot>, par la
même voie (mêmes dossiers, mêmes gardes, même écriture, même journal « avant / après » : fonctions de nfo-episodes-fr.py, pas une copie).

Règles :
  - seule la balise <plot> change, et seulement si elle est VIDE ou reconnue ANGLAISE (mots courants, ou texte égal à celui de Sonarr) ;
    un résumé français, ou d'une langue non reconnue, n'est jamais touché ;
  - le texte vient de TMDb en fr-FR, et seulement si c'est un vrai résumé français (non vide, reconnu français, différent du texte actuel).
    Sinon rien n'est écrit : jamais de traduction automatique, jamais de repli anglais ;
  - l'épisode TMDb est celui de Sonarr au sens de fonctions/episodes_fr.py (apparier : même numéro si la date concorde, sinon par la date) ;
    les séries à la numérotation douteuse de nfo-episodes-fr.py sont laissées ; une fiche de plusieurs épisodes, un lien : laissés ;
  - TMDb : clé personnelle secrets/tmdb.env (TMDB_API_KEY, v3 ou jeton v4), jamais affichée, même emplacement que fonctions/episodes_fr.py.
    Un appel par série (jusqu'à 20 saisons par appel), pause de 0,3 s, au plus NFO_RESUMES_APPELS appels (300) par passage, cache local de
    7 jours (échec : réessayé après 20 h). SANS CLÉ : aucun appel, les fiches à reprendre sont seulement comptées ;
  - Kodi : après l'écriture du .nfo, le résumé de la fiche est porté par VideoLibrary.SetEpisodeDetails (plot seul, épisode par épisode :
    ni scan, ni Clean, ni actualisation de série, identifiants et « vu » intacts), sous KODI-VERROU, box libre seulement (aucune lecture,
    télécommande au repos), arrêt dès qu'une lecture commence. Une fiche Kodi n'est changée que si elle porte encore le texte d'avant ;
    un autre texte est laissé. Box absente, occupée ou verrou pris : la file (kodi-file.json) attend le passage suivant.

usage : nfo-resumes-fr.py [--simuler] [--detail] [--sans-box]  dit ce qui changerait ; n'écrit ni .nfo ni Kodi (seul le cache TMDb est tenu)
        nfo-resumes-fr.py --appliquer [--sans-box]              écrit les .nfo (journal resumes-<date>.jsonl), puis porte dans Kodi
        nfo-resumes-fr.py --retour JOURNAL.jsonl [--sans-box]   remet le contenu d'avant (un .nfo modifié depuis est laissé), puis Kodi
Sauvegardes : /srv/media-stack/sauvegardes/nfo-resumes-fr/ (resumes-*.jsonl : contenu d'avant des .nfo ; kodi-*.jsonl : texte d'avant de
chaque fiche Kodi ; kodi-file.json : fiches Kodi encore à porter). Code 0 : fait ou reporté ; 1 : échec d'écriture ; 2 : usage.
Variables d'essai : NFO_FR_RACINES, NFO_FR_SONARR (celles de nfo-episodes-fr.py), NFO_RESUMES_SAUVEGARDES, NFO_RESUMES_CACHE,
NFO_RESUMES_TMDB (adresse d'un faux TMDb), NFO_RESUMES_KODI_CHEMINS (« préfixe Kodi=dossier », « | » entre deux), NFO_RESUMES_PAUSE.

contre-lecture-20261229 (I7) : la file Kodi pouvait être VIDÉE sur un relevé partiel : une réponse sans résultat, ou moins de fiches que
le total annoncé, faisait passer chaque fiche de la file pour « absente de Kodi », donc réglée. Un relevé partiel, vide ou en erreur
(RelevePartiel) ne retire plus RIEN de la file et n'écrit rien ; une fiche n'est retirée que si le relevé est complet, et jamais tant
qu'une de ses écritures reste à faire. SIGTERM (systemctl stop, TimeoutStartSec) : verrous.sigterm(), comme les autres écrivains de
KODI-VERROU : le verrou est rendu, la file déjà notée est gardée."""
import collections, html, importlib.util, json, os, re, sqlite3, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from xml.sax.saxutils import escape

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc, kodi_verrou as kv, verrous  # noqa: E402


def _module(nom, rel):
    sp = importlib.util.spec_from_file_location(nom, os.path.join(ICI, rel))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


NT = _module("nfo_episodes_fr", "nfo-episodes-fr.py")            # dossiers, gardes, écriture atomique, journal avant / après
EF = _module("episodes_fr", "fonctions/episodes_fr.py")          # apparier : correspondance des numéros Sonarr / TMDb par la date
KC = _module("kodi_coherence", "kodi-coherence.py")              # chemins Kodi <-> station

E = os.environ
SAUVEGARDES = E.get("NFO_RESUMES_SAUVEGARDES", "/srv/media-stack/sauvegardes/nfo-resumes-fr")
CACHE = E.get("NFO_RESUMES_CACHE", "/var/lib/media-resumes-fr/tmdb-fr.json")
TMDB = E.get("NFO_RESUMES_TMDB", "https://api.themoviedb.org/3/")
MAX_APPELS = int(E.get("NFO_RESUMES_APPELS", "300"))
PAUSE = float(E.get("NFO_RESUMES_PAUSE", "0.3"))
TTL, TTL_ECHEC = 7 * 86400, 20 * 3600
FILE = os.path.join(SAUVEGARDES, "kodi-file.json")
if E.get("NFO_RESUMES_KODI_CHEMINS"):
    CHEMINS = [tuple(x.split("=", 1)) for x in E["NFO_RESUMES_KODI_CHEMINS"].split("|")]
else:
    CHEMINS = [(p[0], p[1]) for p in KC.PERIMETRES if p[3] == "serie"]
PLOT = re.compile(r"<plot\s*/>|<plot>(.*?)</plot>", re.S)
# Mots propres à une seule des deux langues (« a », « on », « or », « plus », « son », « but », « me » sont écartés : ils existent dans les deux)
MOTS_EN = re.compile(r"\b(the|and|of|with|you|your|my|is|are|to|for|from|what|who|when|his|her|their|it's|don't|in|at|by|as|that|this|he|she|"
                     r"they|has|have|was|were|not|be|will|into|after|while|him|them|its|been|out|up|about|must|can|an)\b", re.I)
MOTS_FR = re.compile(r"\b(le|la|les|des|du|un|une|et|est|au|aux|qui|que|dans|pour|sur|ses|sa|leur|leurs|il|elle|ils|elles|se|ne|pas|par|avec|"
                     r"en|ce|cette|mais|sont|alors|lui|mais|chez|vers|sans|sous|entre|tout|tous)\b|[éèêàçùôîâûœ]|\b(?:[ldjnsc]|qu)['’]", re.I)


def propre(t):
    """Texte d'un résumé, sur une ligne, sans balisage."""
    return " ".join(unicodedata.normalize("NFC", html.unescape(str(t or ""))).split())


def langue(t):
    """-> "vide", "en", "fr" ou "?" (indéterminé : jamais touché, jamais retenu). Compte de mots propres à chaque langue."""
    t = propre(t)
    if not t:
        return "vide"
    en, fr = len(MOTS_EN.findall(t)), len(MOTS_FR.findall(t))
    if en >= 2 and en >= 2 * fr:
        return "en"
    if (fr >= 2 and en == 0) or (fr >= 3 and fr > 2 * en):
        return "fr"
    return "?"


# ------------------------------------------------------------------------------------------------ Sonarr (lecture seule)
def sonarr():
    """-> ({tvdb de l'épisode: (série, tmdb, saison, épisode, résumé de Sonarr)}, {tmdb: [épisodes au format de l'API, pour apparier]})"""
    c = sqlite3.connect("file:%s?mode=ro" % NT.SONARR, uri=True, timeout=10)
    try:
        eps, series = {}, collections.defaultdict(list)
        for tvdb, titre, tmdb, s, e, resume, date in c.execute(
                "select e.TvdbId, s.Title, s.TmdbId, e.SeasonNumber, e.EpisodeNumber, e.Overview, e.AirDate from Episodes e "
                "join Series s on s.Id = e.SeriesId"):
            series[int(tmdb or 0)].append({"seasonNumber": s, "episodeNumber": e, "airDate": date or ""})
            if tvdb and tvdb > 0:
                eps[int(tvdb)] = (titre, int(tmdb or 0), s, e, resume or "")
        return eps, series
    finally:
        c.close()


# ------------------------------------------------------------------------------------------------ TMDb (fr-FR, cache, budget)
class Tmdb:
    def __init__(self):
        self.cle = lc.env("TMDB_API_KEY", fichiers=("tmdb.env",))
        self.appels = 0
        try:
            with open(CACHE, encoding="utf-8") as f:
                self.cache = json.load(f)
        except (OSError, ValueError):
            self.cache = {}
        self.cache.setdefault("series", {})
        self.change = False

    def _get(self, chemin, **params):
        """Un appel. Les erreurs ne portent jamais l'adresse (elle contient la clé)."""
        if self.appels >= MAX_APPELS:
            raise OSError("budget d'appels atteint")
        if self.appels:
            time.sleep(PAUSE)
        self.appels += 1
        entetes = {"Accept": "application/json", "User-Agent": "media-stack/nfo-resumes-fr"}
        if len(self.cle) > 40:                              # jeton v4 : en-tête ; clé v3 : paramètre
            entetes["Authorization"] = "Bearer " + self.cle
        else:
            params["api_key"] = self.cle
        r = urllib.request.Request(TMDB + chemin + "?" + urllib.parse.urlencode(params), headers=entetes)
        try:
            with urllib.request.urlopen(r, timeout=30) as f:
                return json.load(f)
        except urllib.error.HTTPError as ex:
            raise OSError("TMDb HTTP %d" % ex.code) from None
        except urllib.error.URLError as ex:
            raise OSError("TMDb injoignable (%s)" % type(ex.reason).__name__) from None
        except ValueError:
            raise OSError("réponse de TMDb illisible") from None

    def serie(self, tmdb, saisons):
        """{(s, e): {"date", "resume"}} de la série en fr-FR, ou None (pas de clé, budget, erreur). Cache de 7 jours."""
        c, maint = self.cache["series"].get(str(tmdb)), time.time()
        if c and maint - (c.get("essai") or 0) < (TTL_ECHEC if c.get("echec") else TTL) and (c.get("echec") or set(saisons) <= set(c.get("saisons") or [])):
            return None if c.get("echec") else {tuple(int(x) for x in k.split("-")): v for k, v in c["eps"].items()}
        if not self.cle:
            return None
        eps, lues, a_lire, connues = {}, set(), sorted(set(saisons)), None
        try:
            while a_lire:
                lot, a_lire = a_lire[:20], a_lire[20:]
                d = self._get("tv/%d" % tmdb, language="fr-FR", append_to_response=",".join("season/%d" % n for n in lot))
                if connues is None:                         # saisons que TMDb connaît et que Sonarr ne numérote pas pareil : lues aussi
                    connues = {int(x["season_number"]) for x in d.get("seasons") or [] if x.get("season_number") is not None}
                    a_lire = sorted((set(a_lire) | connues) - set(lot))
                for n in lot:
                    lues.add(n)
                    for x in (d.get("season/%d" % n) or {}).get("episodes") or []:
                        if x.get("episode_number") is not None:
                            eps["%d-%d" % (n, int(x["episode_number"]))] = {"date": (x.get("air_date") or "")[:10], "resume": propre(x.get("overview"))}
        except OSError as ex:
            self.cache["series"][str(tmdb)] = {"essai": int(maint), "echec": str(ex)[:80]}
            self.change = True
            return None
        self.cache["series"][str(tmdb)] = {"essai": int(maint), "saisons": sorted(lues | set(saisons)), "eps": eps}
        self.change = True
        return {tuple(int(x) for x in k.split("-")): v for k, v in eps.items()}

    def garder(self):
        if not self.change:
            return
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        tmp = CACHE + ".tmp-%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False)
        os.replace(tmp, CACHE)


# ------------------------------------------------------------------------------------------------ plan (station seule)
def examiner(texte, eps):
    """-> (état, série, clé) : état = "vide" ou "anglais" (fiche à reprendre), sinon la raison de la laisser. clé = (tmdb, saison, épisode)."""
    if texte.count("<episodedetails") != 1:
        return "pas une fiche d'un seul épisode", None, None
    m, p = NT.TVDB.search(texte), PLOT.findall(texte)
    if len(p) > 1 or not p and len(NT.TITRE.findall(texte)) != 1:
        return "plusieurs balises <plot>, ou ni <plot> ni <title> unique", None, None
    p = p or [""]                                           # fiche sans balise <plot> : résumé vide, la balise sera posée après le titre
    if not m:                                               # fiche écrite par la station pour une série hors Sonarr : aucun épisode sûr à demander
        return "sans identifiant TheTVDB d'épisode (série hors Sonarr) : " + ("résumé vide, laissé" if not propre(p[0]) else "laissé"), None, None
    e = eps.get(int(m.group(1)))
    if not e:
        return "épisode inconnu de Sonarr", None, None
    if e[1] in NT.DOUTEUSES or e[1] in NT.SAISONS_SURES and e[2] not in NT.SAISONS_SURES[e[1]]:
        return "série à la numérotation douteuse : laissée", e[0], None
    actuel = propre(p[0])
    l = langue(actuel)
    if l == "?" and e[4] and propre(e[4]) == actuel:
        l = "en"                                            # texte de Sonarr (TheTVDB, toujours en anglais) trop court pour les mots courants
    if l in ("fr", "?"):
        return "déjà en français" if l == "fr" else "langue non reconnue : laissé", e[0], None
    if not e[1]:
        return "série sans identifiant TMDb", e[0], None
    return "vide" if l == "vide" else "anglais", e[0], (e[1], e[2], e[3])


def poser(texte, resume):
    """Le texte de la fiche avec ce résumé : balise <plot> remplacée, ou posée sous le titre (même retrait, même fin de ligne) s'il n'y en a pas."""
    balise = "<plot>" + escape(resume) + "</plot>"
    if PLOT.search(texte):
        return PLOT.sub(lambda x: balise, texte)
    m = NT.TITRE.search(texte)
    debut = texte.rfind("\n", 0, m.start()) + 1
    retrait = re.match(r"[ \t]*", texte[debut:m.start()]).group(0)
    return texte[:m.end()] + ("\r\n" if "\r\n" in texte else "\n") + retrait + balise + texte[m.end():]


def plan(tmdb):
    """-> (fait [(chemin, avant, après, série, état)], raisons, par série {série: Counter})"""
    eps, series = sonarr()
    cand, raisons, par = [], collections.Counter(), collections.defaultdict(collections.Counter)
    for r in NT.RACINES:
        for d, _, noms in os.walk(r):
            for n in sorted(noms):
                p = os.path.join(d, n)
                if not n.endswith(".nfo") or n == "tvshow.nfo" or os.path.islink(p):
                    continue
                try:
                    with open(p, encoding="utf-8", newline="") as f:
                        avant = f.read(400000)
                except (OSError, UnicodeDecodeError):
                    raisons["illisible"] += 1
                    continue
                if len(avant) >= 400000:
                    raisons["trop gros"] += 1
                    continue
                etat, serie, cle = examiner(avant, eps)
                if cle:
                    cand.append((p, avant, serie, etat, cle))
                else:
                    raisons[etat] += 1
    fait, distants = [], {}
    for p, avant, serie, etat, (t, s, e) in sorted(cand, key=lambda x: (x[2], x[0])):
        if t not in distants:
            d = tmdb.serie(t, [x["seasonNumber"] for x in series[t]])
            distants[t] = None if d is None else EF.apparier(series[t], d)
        par[serie][etat] += 1
        if distants[t] is None:
            raison = "TMDb non lu (clé absente)" if not tmdb.cle else "TMDb non lu (budget ou erreur : au passage suivant)"
        else:
            v = distants[t].get((s, e))
            resume = (v or {}).get("resume") or ""
            if not v:
                raison = "épisode non retrouvé chez TMDb (numérotation différente)"
            elif not resume:
                raison = "TMDb sans résumé français"
            elif langue(resume) != "fr" or len(resume) < 20:
                raison = "résumé de TMDb pas reconnu comme français"
            else:
                apres = poser(avant, resume)
                fait.append((p, avant, apres, serie, etat))
                par[serie]["remplace"] += 1
                raison = "à remplacer (%s)" % etat
        if not raison.startswith("à remplacer"):
            par[serie]["reste"] += 1
        raisons[raison] += 1
    tmdb.garder()
    return fait, raisons, par


# ------------------------------------------------------------------------------------------------ Kodi (file, sous verrou)
def file_lire():
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def file_ecrire(q):
    os.makedirs(SAUVEGARDES, exist_ok=True)
    tmp = FILE + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(q, f, ensure_ascii=False, indent=0)
    os.replace(tmp, FILE)


def plot_de(texte):
    p = PLOT.findall(texte)
    return propre(p[0]) if len(p) == 1 else ""


def cle_kodi(chemin):
    """Chemin d'un .nfo de la station -> chemin Kodi de la vidéo, sans extension (NFC), ou None."""
    for k, loc in CHEMINS:
        if chemin.startswith(loc):
            return unicodedata.normalize("NFC", k + os.path.splitext(chemin[len(loc):])[0])
    return None


def box_libre():
    """-> None si la box peut être lue, sinon la raison du report. Aucune requête si la box est absente ou si le verrou est pris."""
    if lc.box_absente():
        return "box en pause d'absence"
    if os.path.exists(kv.chemin()):
        return "KODI-VERROU présent (%s)" % kv.porteur()
    try:
        lc.kodi_rpc("JSONRPC.Ping", timeout=8)
    except Exception as ex:
        return "Kodi injoignable (%s)" % type(ex).__name__
    if not lc.kodi_libre():
        return "box occupée (lecture en cours ou télécommande utilisée depuis moins de 2 min)"
    return None


class RelevePartiel(Exception):
    """Le relevé des épisodes de Kodi n'est pas complet : rien ne peut en être conclu (ni « absente », ni « à jour »)."""


def kodi_episodes():
    """{chemin Kodi sans extension: [fiches]} ; None si une lecture démarre pendant le relevé. RelevePartiel si une page n'a pas de
    résultat, si le total n'est pas annoncé, s'il est nul, ou si le nombre de fiches lues n'est pas le total annoncé."""
    out, d, n = collections.defaultdict(list), 0, 0
    while True:
        if lc.kodi_rpc("Player.GetActivePlayers", timeout=10):
            return None
        r = lc.kodi_rpc("VideoLibrary.GetEpisodes", {"properties": ["file", "plot"], "limits": {"start": d, "end": d + 1000}}, timeout=120)
        total = (r.get("limits") or {}).get("total") if isinstance(r, dict) and isinstance(r.get("limits") or {}, dict) else None
        if not isinstance(total, int) or isinstance(total, bool):
            raise RelevePartiel("réponse sans résultat à partir de la fiche %d" % d)
        if total <= 0:
            raise RelevePartiel("Kodi n'annonce aucun épisode")
        eps = r.get("episodes") or []
        if not isinstance(eps, list) or (not eps and n < total):
            raise RelevePartiel("page vide à partir de la fiche %d (%d lues sur %d annoncées)" % (d, n, total))
        for x in eps:
            out[unicodedata.normalize("NFC", os.path.splitext(x.get("file") or "")[0])].append(x)
        n += len(eps)
        d += 1000
        if d >= total:
            if n != total:
                raise RelevePartiel("%d fiches lues sur %d annoncées" % (n, total))
            return out


def kodi_passer(q, ecrire):
    """Porte la file q {chemin .nfo: {"de", "vers"}} dans Kodi. -> code. En simulation : compte seulement (lecture)."""
    if not q:
        print("Kodi : rien à porter")
        return 0
    raison = box_libre()
    if raison:
        print("Kodi : %s ; %d fiche(s) en attente du passage suivant" % (raison, len(q)))
        return 0
    try:
        biblio = kodi_episodes()
    except lc.KodiErreur as ex:
        print("Kodi : relevé impossible (%s) ; %d fiche(s) en attente" % (type(ex).__name__, len(q)))
        return 0
    except RelevePartiel as ex:          # rien n'est conclu d'un relevé incomplet : la file reste entière, rien n'est écrit
        print("Kodi : relevé partiel (%s) : rien n'est retiré de la file ; %d fiche(s) en attente du passage suivant" % (ex, len(q)))
        return 0
    if biblio is None:
        print("Kodi : une lecture a démarré pendant le relevé ; %d fiche(s) en attente" % len(q))
        return 0
    c, a_faire, regles = collections.Counter(), [], []
    for chemin, x in q.items():
        fiches = biblio.get(cle_kodi(chemin) or "") or []
        if not fiches:
            c["absente de Kodi (la fiche lira le .nfo à sa création)"] += 1
            regles.append(chemin)
        for f in fiches:
            actuel = propre(f.get("plot"))
            if actuel == x["vers"]:
                c["déjà à jour"] += 1
                regles.append(chemin)
            elif actuel == x["de"]:
                c["à porter"] += 1
                a_faire.append((chemin, f["episodeid"], f.get("plot") or "", x["vers"]))
            else:
                c["autre texte dans Kodi : laissé"] += 1
                regles.append(chemin)
    print("Kodi : " + " ; ".join("%d %s" % (n, k) for k, n in c.most_common()))
    if not ecrire:
        return 0
    code, n, portes = 0, 0, set()
    if a_faire:
        try:
            verrou = kv.prendre("nfo-resumes-fr", "résumés français des épisodes")
        except OSError as ex:
            print("Kodi : KODI-VERROU impossible à poser (%s) : reporté" % ex.strerror)
            verrou = None
        if not verrou:
            print("Kodi : verrou pris par un autre (%s) : reporté" % kv.porteur())
        else:
            journal = os.path.join(SAUVEGARDES, "kodi-%s-%d.jsonl" % (time.strftime("%Y%m%d-%H%M%S"), os.getpid()))
            try:
                with open(journal, "x", encoding="utf-8") as j:
                    for chemin, ident, avant, vers in a_faire:
                        if lc.kodi_rpc("Player.GetActivePlayers", timeout=15):         # avant CHAQUE écriture
                            print("Kodi : une lecture a démarré : arrêt, le reste au passage suivant")
                            break
                        j.write(json.dumps({"chemin": chemin, "episodeid": ident, "avant": avant, "apres": vers}, ensure_ascii=False) + "\n")
                        j.flush()
                        if lc.kodi_rpc("VideoLibrary.SetEpisodeDetails", {"episodeid": ident, "plot": vers}, timeout=30) != "OK":
                            print("Kodi : refus pour la fiche %d : arrêt" % ident, file=sys.stderr)
                            code = 1
                            break
                        n += 1
                        portes.add((chemin, ident))
                        time.sleep(min(PAUSE, 0.05))
            except lc.KodiErreur as ex:
                print("Kodi : arrêt (%s), le reste au passage suivant" % type(ex).__name__)
            finally:
                kv.rendre(verrou)
            print("Kodi : %d résumé(s) porté(s) sur %d ; texte d'avant : %s" % (n, len(a_faire), journal))
    restent = {chemin for chemin, ident, _, _ in a_faire if (chemin, ident) not in portes}      # une écriture reste à faire : la fiche attend
    for chemin in set(regles) | {chemin for chemin, _ in portes}:
        if chemin not in restent:
            q.pop(chemin, None)
    file_ecrire(q)
    if q:
        print("Kodi : %d fiche(s) restent en attente" % len(q))
    return code


# ------------------------------------------------------------------------------------------------ commandes
def retour(journal, box):
    q, n, laisses = file_lire(), 0, 0
    with open(journal, encoding="utf-8") as f:
        for l in f:
            if not l.strip():
                continue
            x = json.loads(l)
            try:
                with open(x["chemin"], encoding="utf-8", newline="") as g:
                    pareil = g.read() == x["apres"]
            except OSError:
                pareil = False
            if not pareil:
                laisses += 1
                continue
            NT.ecrire(x["chemin"], x["avant"])
            n += 1
            de, vers = plot_de(x["apres"]), plot_de(x["avant"])
            if (q.get(x["chemin"]) or {}).get("vers") == de:
                del q[x["chemin"]]                           # jamais porté dans Kodi : rien à y défaire
            else:
                q[x["chemin"]] = {"de": de, "vers": vers}
    file_ecrire(q)
    print("%d fiches remises, %d laissées (absentes ou modifiées depuis)" % (n, laisses))
    return kodi_passer(q, True) if box else 0


def main(a):
    connus = {"--simuler", "--appliquer", "--retour", "--detail", "--sans-box"}
    mode = [x for x in a if x in ("--simuler", "--appliquer", "--retour")]
    if len(mode) > 1 or any(x.startswith("--") and x not in connus for x in a):
        print(__doc__, file=sys.stderr)
        return 2
    mode, box = (mode or ["--simuler"])[0], "--sans-box" not in a
    if mode == "--retour":
        reste = [x for x in a if not x.startswith("--")]
        if len(reste) != 1:
            print(__doc__, file=sys.stderr)
            return 2
        return retour(reste[0], box)
    tmdb = Tmdb()
    fait, raisons, par = plan(tmdb)
    for k, n in raisons.most_common():
        print("%6d  %s" % (n, k))
    if not tmdb.cle:
        print("clé TMDb absente (secrets/tmdb.env, TMDB_API_KEY) : aucun appel à TMDb, aucun résumé ne peut être remplacé")
    print("%-42s %9s %9s %10s %9s" % ("série", "vides", "anglais", "remplacés", "restent"))
    for s, c in sorted(par.items(), key=lambda x: (-(x[1]["vide"] + x[1]["anglais"]), x[0])):
        print("%-42s %9d %9d %10d %9d" % (s[:42], c["vide"], c["anglais"], c["remplace"], c["reste"]))
    tv, ta = sum(c["vide"] for c in par.values()), sum(c["anglais"] for c in par.values())
    non_lus = sum(n for k, n in raisons.items() if k.startswith("TMDb non lu"))
    print("total : %d fiches à reprendre (%d vides, %d en anglais) dans %d séries ; %d remplaçables, %d sans résumé français disponible, "
          "%d non vérifiées (TMDb non lu) ; %d appel(s) TMDb" % (tv + ta, tv, ta, len(par), len(fait), tv + ta - len(fait) - non_lus, non_lus, tmdb.appels))
    if "--detail" in a:
        for p, av, ap, s, etat in fait:
            print("%s\n    [%s] %s\n    -> %s" % (os.path.basename(p), etat, plot_de(av)[:110], plot_de(ap)[:110]))
    q = file_lire()
    if mode == "--simuler":
        print("simulation : %d fiches .nfo changeraient, rien n'est écrit" % len(fait))
        if box:
            q.update({p: {"de": plot_de(av), "vers": plot_de(ap)} for p, av, ap, _, _ in fait})
            kodi_passer(q, False)
        return 0
    n = echecs = 0
    if fait:
        os.makedirs(SAUVEGARDES, exist_ok=True)
        journal = os.path.join(SAUVEGARDES, "resumes-%s-%d.jsonl" % (time.strftime("%Y%m%d-%H%M%S"), os.getpid()))
        try:
            with open(journal, "x", encoding="utf-8") as j:
                for p, av, ap, _, _ in fait:
                    j.write(json.dumps({"chemin": p, "avant": av, "apres": ap}, ensure_ascii=False) + "\n")     # journal d'abord : un arrêt net reste réversible
                    j.flush()
                    try:
                        NT.ecrire(p, ap)
                        n += 1
                        q[p] = {"de": plot_de(av), "vers": plot_de(ap)}
                    except OSError as ex:
                        echecs += 1
                        print("non écrit (%s) : %s" % (ex.strerror, p), file=sys.stderr)
        finally:
            file_ecrire(q)              # même arrêté en route (SIGTERM) : les fiches déjà écrites restent à porter dans Kodi
        print("%d fiches écrites, %d en échec ; retour : python3 -I %s --retour %s" % (n, echecs, os.path.abspath(__file__), journal))
    else:
        print("aucune fiche .nfo à écrire")
    code = kodi_passer(q, True) if box else 0
    return 1 if echecs else code


if __name__ == "__main__":
    verrous.sigterm()                   # SIGTERM -> SystemExit(143) : les blocs finally rendent KODI-VERROU et gardent la file
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as ex:
        print("ERREUR : %s : %s" % (type(ex).__name__, ex), file=sys.stderr)
        sys.exit(1)
