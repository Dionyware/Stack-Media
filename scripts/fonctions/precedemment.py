#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""precedemment.py (precedemment-20261227, idée n°2 de l'étude « Lumière » : « Précédemment dans… » et synopsis sans divulgâcher).

Pour chaque série EN COURS d'un profil adulte (au moins un épisode vu, pas finie), un script de nuit écrit, avec le modèle LOCAL qwen4
(Ollama de la station, rien ne sort de la machine) :
  - un rappel de 3 à 5 phrases de ce qui s'est passé JUSQU'AU DERNIER ÉPISODE VU, calculé à partir des seuls résumés des épisodes VUS
    (le modèle ne reçoit jamais le résumé d'un épisode non vu : pas de divulgâchage possible par construction) ;
  - un synopsis sans divulgâcher des deux épisodes suivants (la situation de départ seulement ; interdit : retournements, morts, fin).
Résumés : resume_fr du relevé episodes_fr.py s'il existe, sinon le résumé de Sonarr (lecture seule, 127.0.0.1:8989).

Sortie : data/fonctions/precedemment.json (champs AJOUTÉS : rien d'existant n'est modifié) ; fiches/serie-<tmdb>.json reprend le bloc
« precedemment » (fiches.py, lecture seule). Cache : /var/lib/media-precedemment/cache.json : un texte n'est régénéré que si ses
entrées ont changé (résumés, dernier épisode vu, version des consignes). Profils Enfants : aucun texte (profils adultes seulement).

Appel au modèle : le relais de Lingarr (172.31.90.1:11435) ne reçoit les requêtes d'écriture que du conteneur Lingarr ; ce script parle
donc à Ollama (127.0.0.1:11434), avec les mêmes réglages que le relais (qwen4:35b-a3b, think=false, num_ctx 8192, keep_alive 60 s) et
les mêmes gardes : avant CHAQUE appel, GET /etat du relais (modèle de la station en mémoire, ComfyUI, GPU ou mémoire vidéo occupés =
on s'arrête, sans insister). Aucune règle réseau ni réglage d'Ollama n'est touché. Plafond de temps (PLAFOND_S) et d'appels (APPELS_MAX).
Passage à 03:00 (media-precedemment.timer), après la traduction des sous-titres (01:30).

usage : python3 -I precedemment.py --simuler            liste ce qui serait (re)généré ; n'écrit rien, n'appelle pas le modèle
        python3 -I precedemment.py --appliquer [--serie TMDB ...] [--plafond S] [--appels N]
        python3 -I precedemment.py --purger [--appliquer]  retire les textes déjà posés qui échouent à la validation (régénérés ensuite)
        python3 -I precedemment.py --retour [--appliquer]  retire la minuterie (à la main) et, avec --appliquer, le fichier de sortie et le cache"""
import hashlib, json, os, re, sys, time, unicodedata, urllib.request

sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import fonctions_commun as F  # noqa: E402

DOSSIER = os.environ.get("PRECEDEMMENT_ETAT", "/var/lib/media-precedemment")
CACHE, JOURNAL = DOSSIER + "/cache.json", DOSSIER + "/journal.log"
SORTIE = os.path.join(F.SORTIE, "precedemment.json")
OLLAMA = os.environ.get("PRECEDEMMENT_OLLAMA", "http://127.0.0.1:11434")
RELAIS = os.environ.get("PRECEDEMMENT_RELAIS", "http://172.31.90.1:11435")
SONARR = os.environ.get("PRECEDEMMENT_SONARR", "http://127.0.0.1:8989/api/v3/")
MODELE = "qwen4:35b-a3b"
VERSION = 1                       # à changer quand les consignes changent : tout est régénéré
PLAFOND_S, APPELS_MAX = 25 * 60, 20
RESUMES_MAX, RESUME_CAR = 12, 600     # derniers épisodes vus gardés pour le rappel, longueur d'un résumé transmis
SYNOPSIS_N = 2
ESSAIS = 3                        # une génération + au plus 2 nouvelles tentatives si le texte est refusé par texte_valide
DELAI_APPEL = 300
ATTENTE_S = 30
NOTRE_CHARGE = "notre modèle est utilisé par la station"   # raison du relais quand c'est nous (voir garde())

SYSTEME = ("Tu écris en français, pour un téléspectateur, dans un style simple et vivant. Tu t'appuies UNIQUEMENT sur les textes fournis. "
           "Tu n'inventes rien : si un détail n'est pas dans les textes, tu ne le mentionnes pas. Pas de titre, pas de liste, pas de Markdown, "
           "pas de préambule : seulement le texte demandé.")


def consigne_rappel(titre, jusqua, resumes):
    lignes = "\n".join("- %s : %s" % (lab, txt) for lab, txt in resumes)
    return ("Série : « %s ». Voici les résumés des épisodes que le spectateur a DÉJÀ VUS, jusqu'à %s inclus :\n%s\n\n"
            "Écris un rappel « Précédemment dans %s » de 3 à 5 phrases : ce qui s'est passé, les personnages et les enjeux en cours, là où "
            "l'histoire en est à la fin de %s. Ne cite pas de numéros d'épisode. N'ajoute rien qui ne figure pas dans ces résumés." %
            (titre, jusqua, lignes, titre, jusqua))


def consigne_synopsis(titre, label, titre_ep, resume):
    return ("Série : « %s », épisode %s%s. Résumé officiel (peut en dire trop) :\n%s\n\n"
            "Écris un synopsis de 1 à 2 phrases, SANS DIVULGÂCHER : donne seulement la situation de départ et ce qui est en jeu, comme une "
            "accroche. Interdit : révéler un retournement, une mort, un secret, une révélation ou la fin. Si le résumé ne permet pas de rester "
            "prudent, reste vague plutôt que de révéler." % (titre, label, (" « %s »" % titre_ep) if titre_ep else "", resume))


# ------------------------------------------------------------------------------------------------------------------ outils
def log(m):
    import lib_commun as lc
    lc.journal(m, JOURNAL)


def lire_cache():
    d = F.lire_json(CACHE, {}) or {}
    return {"rappels": d.get("rappels") or {}, "synopsis": d.get("synopsis") or {}}


def sauver_cache(c):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = CACHE + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CACHE)


def empreinte(*parts):
    return hashlib.sha256(("\x1f".join(str(p) for p in (VERSION,) + parts)).encode()).hexdigest()[:20]


def lab(s, e):
    return "S%02dE%02d" % (s, e)


def propre(t):
    return re.sub(r"\s+", " ", (t or "").strip())


def coupe(t, n):
    t = propre(t)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


MOTS_FR = {"le", "la", "les", "un", "une", "des", "et", "de", "du", "est", "il", "elle", "qui", "que", "dans", "à", "en", "se", "son", "sa", "ses", "au"}


MOTS_EN = {"the", "and", "of", "to", "is", "was", "his", "her", "with", "they", "their", "he", "she", "that", "this", "for", "from", "has", "have",
           "after", "when", "who", "while", "into", "about"}
PONCTUATION_OK = set(" \u00a0\u202f\u2009.,;:!?'\"()[]-\u2010\u2011/%&+=€°…«»’‘“”–—·ᵉʳ")   # ᵉ ʳ : « XIXᵉ », « 1ʳᵉ »
META = re.compile(r"en tant qu[e'’]\s*(?:que )?(?:mod[eè]le|ia\b|intelligence|assistant)|(?:^|[.!?:]\s)(?:voici|bien s[uû]r|certainement|d['’]accord)\b|"
                  r"je ne peux pas|je suis (?:un|une) (?:mod[eè]le|ia|assistant)|<\/?[a-z][^>]*>|\*\*|__|`|^\s*#|\[[^\]]*\]\([^)]*\)|^\s*[-*•]\s|\n\s*[-*•]\s|"
                  r"pr[eé]c[eé]demment dans\s*:|\bsynopsis\s*:|\br[eé]sum[eé]\s*:", re.I)


def caracteres_ok(t):
    """Seulement lettres latines (accentuées comprises), chiffres, espaces et la ponctuation française usuelle : ni CJK, ni cyrillique, ni emoji."""
    for c in t:
        if c in PONCTUATION_OK or c.isdigit() and c.isascii():
            continue
        if c.isalpha() and unicodedata.name(c, "").startswith("LATIN"):
            continue
        return False
    return True


def texte_valide(t, mini, maxi):
    """Refuse (None) un texte vide, trop court ou trop long, avec un caractère hors écriture latine (CJK, cyrillique, emoji...), qui n'est pas du
    français, qui parle en méta (« En tant que modèle », « Voici », balises, Markdown) ou qui nomme un épisode (SxxExx) : il n'est pas posé.
    audit-automatismes-20261228 : refuse aussi un mot anglais laissé dans le texte ou plusieurs mots inconnus du dictionnaire (mots_douteux)."""
    t = propre(t).strip("«»\"' ")
    if not mini <= len(t) <= maxi or not caracteres_ok(t) or META.search(t) or re.search(r"\bS\d{1,2}\s?E\d{1,3}\b", t, re.I):
        return None
    mots = re.findall(r"[a-zàâçéèêëîïôûùüÿœæ]+", t.lower())
    fr, en = sum(1 for m in mots if m in MOTS_FR), sum(1 for m in mots if m in MOTS_EN)
    if len(mots) < 8 or fr * 8 < len(mots) or en >= fr:      # manifestement pas du français (anglais du résumé Sonarr recopié, autre langue)
        return None
    anglais, inconnus = mots_douteux(t)
    if anglais or len(inconnus) >= INCONNUS_MAX:
        return None
    return t


# audit-automatismes-20261228 : les résumés de Sonarr sont en anglais ; le modèle en laissait des mots dans un texte par ailleurs français
# (« à l'intérieur du facility », « sa prochaine move », « une mutinie » : 2 textes sur 10 le 28/12). Dictionnaires locaux du paquet
# wfrench et wamerican (/usr/share/dict) ; seuls les mots qui commencent par une minuscule sont lus (noms propres et débuts de phrase exclus).
# Dictionnaire français absent : contrôle sauté (rien n'est refusé à cause de lui).
DICO_FR = os.environ.get("PRECEDEMMENT_DICO_FR", "/usr/share/dict/french")
DICO_EN = os.environ.get("PRECEDEMMENT_DICO_EN", "/usr/share/dict/american-english")
INCONNUS_MAX = 3                  # trois mots (distincts) absents du dictionnaire français : texte refusé ; deux sont tolérés (vocabulaire rare)
ANGLICISMES_ADMIS = {"flashback", "flashbacks", "deal", "deals", "team", "serial", "killer", "killers", "hacker", "hackers", "sniper", "snipers",
                     "gangster", "gangsters", "gang", "gangs", "cliffhanger", "spoiler", "show", "shows", "casting", "briefing", "boss", "coach",
                     "manager", "geek", "geeks", "selfie", "smartphone", "email", "mail", "drone", "drones", "bunker", "cowboy", "cowboys", "ranch",
                     "saloon", "sheriff", "rock", "punk", "jazz", "rap", "blues", "western", "pub", "club", "clubs", "match", "matchs", "sprint",
                     "fan", "fans", "star", "stars", "hit", "tag", "tags", "bug", "bugs", "web", "blog", "hall", "jet", "jets", "van", "box",
                     "streaming", "etc", "podcast", "fantasy", "westerns", "tech", "techno", "burn-out", "big-bang", "cow-boys", "thriller"}
ELISION = re.compile(r"^(?:l|d|j|m|n|s|t|c|qu|jusqu|lorsqu|puisqu|quoiqu)'")
_DICOS = None


def _normal(m):
    return m.lower().replace("’", "'").replace("œ", "oe").replace("æ", "ae")


def dicos():
    global _DICOS
    if _DICOS is None:
        def lire(f):
            try:
                with open(f, encoding="utf-8", errors="replace") as h:
                    return {_normal(l.strip()) for l in h if l.strip()}
            except OSError:
                return set()
        _DICOS = (lire(DICO_FR), lire(DICO_EN))
    return _DICOS


def mots_douteux(t):
    """(anglais, inconnus) : mots en minuscule du texte absents du dictionnaire français ; « anglais » = présents dans le dictionnaire
    anglais (hors anglicismes admis). Mot composé accepté si chaque partie de plus de deux lettres est connue ; titres cités entre guillemets ignorés. Sans dictionnaire : ([], [])."""
    fr, en = dicos()
    if not fr:
        return [], []
    anglais, inconnus = [], []
    t = re.sub(r"«[^»]*»|“[^”]*”", " ", t)          # titres cités (« Beyond the Spider-Verse ») : pas lus
    for brut in re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", t):
        m = ELISION.sub("", _normal(brut))
        reste = ELISION.sub("", brut.replace("’", "'"))
        if len(m) < 3 or not reste[:1].islower() or m in fr or m in ANGLICISMES_ADMIS:
            continue
        if "-" in m and all(p in fr or p in ANGLICISMES_ADMIS for p in re.split(r"['-]", m) if len(p) > 2):
            continue                                   # mot composé dont chaque partie est connue (« dit-il », « a-t-il »)
        if m in en:
            anglais.append(m)
        if m not in inconnus:
            inconnus.append(m)
    return anglais, inconnus


BORNES = {"rappel": (120, 1400), "synopsis": (40, 500)}


def nuit_en_cours():
    import lib_commun as lc   # attente-unite-en-cours-20261229 : is-active ne voyait pas un oneshot en cours
    return lc.unite_en_cours("media-precedemment.service", attente_comprise=True)


def purger(appliquer):
    """Retire du cache, de precedemment.json et des fiches série chaque texte DÉJÀ posé qui échoue à texte_valide (posé avant la garde) :
    il sera régénéré au prochain passage. Sans appliquer : liste seulement. Refusé si le passage de nuit tourne. -> liste des (type, clé)."""
    if appliquer and nuit_en_cours():
        raise SystemExit("media-precedemment.service tourne : purge refusée, réessayer après son passage")
    cache = lire_cache()
    mauvais = [(typ, cle) for typ, nom in (("rappel", "rappels"), ("synopsis", "synopsis")) for cle, v in sorted(cache[nom].items())
               if not texte_valide((v or {}).get("texte"), *BORNES[typ])]
    for typ, cle in mauvais:
        print(("purgé : " if appliquer else "à purger : ") + "%s %s" % (typ, cle))
    if not appliquer or not mauvais:
        return mauvais
    for typ, cle in mauvais:
        del cache["rappels" if typ == "rappel" else "synopsis"][cle]
    sauver_cache(cache)
    sortie = F.lire_json(SORTIE, None)
    touchees = set()
    for typ, cle in mauvais:
        tmdb, quoi = cle.split("|", 1)
        touchees.add(tmdb)
        s = ((sortie or {}).get("series") or {}).get(tmdb)
        if isinstance(s, dict):
            (s.get("profils" if typ == "rappel" else "synopsis") or {}).pop(quoi, None)
            if not s.get("profils") and not s.get("synopsis"):
                del sortie["series"][tmdb]
    if isinstance(sortie, dict):
        F.ecrire_json(SORTIE, sortie)
    for tmdb in touchees:                     # fiche série : le bloc est recopié tel quel de precedemment.json (fiches.py)
        chemin = os.path.join(F.SORTIE, "fiches", "serie-%s.json" % tmdb)
        fiche = F.lire_json(chemin, None)
        if isinstance(fiche, dict) and "precedemment" in fiche:
            s = ((sortie or {}).get("series") or {}).get(tmdb)
            if isinstance(s, dict):
                fiche["precedemment"] = {"profils": s.get("profils") or {}, "synopsis": s.get("synopsis") or {}}
            else:
                del fiche["precedemment"]
            F.ecrire_json(chemin, fiche)
    log("purge : %d texte(s) invalide(s) retiré(s) du cache et des sorties : %s" % (len(mauvais), ", ".join("%s %s" % m for m in mauvais)))
    return mauvais


# ------------------------------------------------------------------------------------------------------------------ données (lecture seule)
def series_en_cours(profils_adultes=None):
    """[(profil, tmdb, titre, dernier (s, e), {(s, e) vus})] pour chaque série commencée et pas finie d'un profil adulte (vus/<profil>.json)."""
    out = []
    for p in F.profils():
        if p.get("enfant") or (profils_adultes and p["id"] not in profils_adultes):
            continue
        v = F.lire_json(os.path.join(F.SORTIE, "vus", p["id"] + ".json"), {}) or {}
        for s in v.get("series") or []:
            if s.get("finie") or not s.get("tmdb") or not s.get("vus"):
                continue
            dv = s.get("dernier_vu") or {}
            if dv.get("s") is None or dv.get("e") is None:
                continue
            vus = {(int(x["s"]), int(x["e"])) for x in s.get("episodes") or [] if x.get("s") is not None and x.get("e") is not None}
            if int(dv["s"]) > 0 and vus:
                out.append((p["id"], int(s["tmdb"]), s.get("titre") or "", (int(dv["s"]), int(dv["e"])), vus))
    return out


def id_sonarr(tmdb):
    r = F.lire_json(F.RELEVE, {}) or {}
    for s in ((r.get("sonarr") or {}).get("series") or []):
        if s.get("tmdb") == tmdb:
            return s.get("id")
    return None


# audit-6-7-20261228 (point 7) : séries dont Sonarr n'a pas donné les épisodes pendant ce passage (muet, erreur HTTP, réponse qui n'est
# pas une liste). Non vide = panne : main() ne génère rien et garde precedemment.json tel quel (avant : réécrit sans ces séries).
PANNES_SONARR = []


def episodes_sonarr(sid):
    """{(s, e): {titre, resume, date}} d'après Sonarr (GET /episode?seriesId=, lecture seule). {} si Sonarr ne répond pas (noté dans
    PANNES_SONARR ; après une première panne, les séries suivantes ne sont plus demandées : pas 30 s d'attente par série)."""
    import lib_commun as lc
    if PANNES_SONARR:
        PANNES_SONARR.append((sid, "non demandée après une panne"))
        return {}
    try:
        r = urllib.request.Request(SONARR + "episode?seriesId=%d" % sid, headers={"X-Api-Key": lc.env("SONARR_API_KEY", fichiers=("apps.env",)),
                                                                                    "Accept": "application/json"})
        with urllib.request.urlopen(r, timeout=30) as f:
            L = json.load(f)
        if not isinstance(L, list):
            raise ValueError("réponse inattendue (%s)" % type(L).__name__)
    except Exception as e:
        log("Sonarr : série %s illisible (%s)" % (sid, type(e).__name__))
        PANNES_SONARR.append((sid, type(e).__name__))
        return {}
    return {(int(x["seasonNumber"]), int(x["episodeNumber"])): {"titre": x.get("title"), "resume": x.get("overview"), "date": x.get("airDate")}
            for x in L if isinstance(x, dict) and x.get("seasonNumber") is not None and x.get("episodeNumber") is not None}


def resumes_serie(tmdb, sonarr_eps, fr):
    """{(s, e): {titre, resume, fr}} : resume_fr (relevé de nuit) d'abord, sinon le résumé de Sonarr (à traduire par le modèle)."""
    out = {}
    for k, x in sonarr_eps.items():
        out[k] = {"titre": x.get("titre"), "resume": propre(x.get("resume")), "date": x.get("date"), "fr": False}
    for k, x in (fr or {}).items():
        if isinstance(x, dict) and isinstance(x.get("resume_fr"), str) and x["resume_fr"].strip():
            o = out.setdefault(k, {"titre": None, "date": None})
            o["resume"], o["fr"] = propre(x["resume_fr"]), True
            o["titre"] = o.get("titre") or x.get("titre_fr")
    return out


# ------------------------------------------------------------------------------------------------------------------ modèle local
def etat_relais():
    try:
        with urllib.request.urlopen(RELAIS + "/etat", timeout=15) as r:
            return json.load(r)
    except Exception as e:
        return {"pret": False, "raison": "relais injoignable (%s)" % type(e).__name__}


class Garde:
    """Station libre ? Le relais dit « notre modèle est utilisé par la station » dans les 80 s qui suivent un appel de ce script : c'est nous."""
    def __init__(self):
        self.dernier = 0.0

    def libre(self):
        for essai in range(4):
            d = etat_relais()
            if d.get("pret"):
                return True, ""
            if d.get("raison") != NOTRE_CHARGE:
                break
            if time.time() - self.dernier < 80:
                return True, ""
            if essai < 3:        # modèle encore en mémoire après un appel qui n'est pas de ce passage (60 s de keep_alive) : on lui laisse le temps de partir
                time.sleep(ATTENTE_S)
        return False, d.get("raison") or "station occupée"


def appeler_modele(consigne, garde, delai=DELAI_APPEL):
    corps = {"model": MODELE, "stream": False, "think": False, "keep_alive": "60s",
             "options": {"num_ctx": 8192, "num_predict": 600, "temperature": 0.3},
             "messages": [{"role": "system", "content": SYSTEME}, {"role": "user", "content": consigne}]}
    r = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(corps).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=delai) as f:
        d = json.load(f)
    garde.dernier = time.time()
    return ((d.get("message") or {}).get("content") or "").strip()


# ------------------------------------------------------------------------------------------------------------------ travail
def plan(profils_adultes=None, series=None):
    """Liste des tâches de la nuit (sans modèle) : [{type rappel|synopsis, cle, h, ...}] et la structure de sortie déjà connue."""
    fr_tous = {}
    try:
        import fiches
        fr_tous = fiches.episodes_fr()
    except Exception:
        pass
    taches, cles, cache_eps = [], {}, {}
    del PANNES_SONARR[:]
    for pid, tmdb, titre, dernier, vus in series_en_cours(profils_adultes):
        if series and tmdb not in series:
            continue
        if tmdb not in cache_eps:
            sid = id_sonarr(tmdb)
            cache_eps[tmdb] = resumes_serie(tmdb, episodes_sonarr(sid) if sid else {}, fr_tous.get(tmdb))
        R = cache_eps[tmdb]
        deja = sorted(k for k in vus if k <= dernier and (R.get(k) or {}).get("resume"))[-RESUMES_MAX:]
        if deja:
            h = empreinte("rappel", pid, tmdb, dernier, *[(k, R[k]["resume"][:RESUME_CAR]) for k in deja])
            taches.append({"type": "rappel", "cle": "%d|%s" % (tmdb, pid), "h": h, "tmdb": tmdb, "profil": pid, "titre": titre, "dernier": dernier,
                           "resumes": [(lab(*k), coupe(R[k]["resume"], RESUME_CAR)) for k in deja]})
        suiv = sorted(k for k in R if k > dernier and k[0] > 0 and R[k].get("resume") and R[k].get("date") and R[k]["date"] <= F.aujourdhui().isoformat())
        for k in suiv[:SYNOPSIS_N]:
            h = empreinte("synopsis", tmdb, k, R[k]["resume"][:RESUME_CAR])
            taches.append({"type": "synopsis", "cle": "%d|%s" % (tmdb, lab(*k)), "h": h, "tmdb": tmdb, "titre": titre, "ep": k, "titre_ep": R[k].get("titre"),
                           "resume": coupe(R[k]["resume"], RESUME_CAR)})
        cles[(tmdb, pid)] = (titre, dernier)
    return taches, cles


def a_faire(taches, cache):
    return [t for t in taches if (cache["rappels" if t["type"] == "rappel" else "synopsis"].get(t["cle"]) or {}).get("h") != t["h"]]


def construire(taches, cache):
    """Structure de sortie à partir du cache (seuls les textes à jour pour les entrées d'aujourd'hui)."""
    series = {}
    for t in taches:
        c = cache["rappels" if t["type"] == "rappel" else "synopsis"].get(t["cle"])
        if not c or c.get("h") != t["h"] or not c.get("texte"):
            continue
        s = series.setdefault(str(t["tmdb"]), {"titre": t["titre"], "profils": {}, "synopsis": {}})
        if t["type"] == "rappel":
            s["profils"][t["profil"]] = {"jusqu_a": lab(*t["dernier"]), "rappel": c["texte"], "maj": c["t"]}
        else:
            s["synopsis"][lab(*t["ep"])] = c["texte"]
    return {"genere": F.date_courte(F.aujourdhui()), "maj": int(F.maintenant()), "modele": "local (%s)" % MODELE, "version": VERSION,
            "forme": "series{tmdb: {titre, profils{profil adulte: {jusqu_a SxxEyy (dernier épisode vu), rappel (3 à 5 phrases : seulement ce qui précède et "
                     "comprend cet épisode), maj (epoch)}}, synopsis{SxxEyy: 1 à 2 phrases sans divulgâcher, pour les %d épisodes suivants le dernier "
                     "vu}}} ; un texte n'est posé que s'il est à jour (résumés, dernier épisode vu) ; absent = rien à montrer" % SYNOPSIS_N,
            "series": series}


def generer(taches, cache, plafond, appels_max, garde=None, maintenant=time.time):
    """Régénère ce qui a changé. -> (faits, refus, arret) ; arret = raison de l'arrêt anticipé ou None. Le cache est sauvé après chaque texte."""
    garde = garde or Garde()
    debut, faits, refus = maintenant(), 0, 0
    for t in a_faire(taches, cache):
        if faits + refus >= appels_max:
            return faits, refus, "plafond d'appels (%d) atteint" % appels_max
        if maintenant() - debut > plafond:
            return faits, refus, "plafond de temps (%d s) atteint" % plafond
        libre, raison = garde.libre()
        if not libre:
            return faits, refus, "station occupée : %s" % raison
        if t["type"] == "rappel":
            consigne, (mini, maxi) = consigne_rappel(t["titre"], lab(*t["dernier"]), t["resumes"]), BORNES["rappel"]
        else:
            consigne, (mini, maxi) = consigne_synopsis(t["titre"], lab(*t["ep"]), t["titre_ep"], t["resume"]), BORNES["synopsis"]
        ok, injoignable = None, False
        for essai in range(1, ESSAIS + 1):
            if essai > 1:
                libre, raison = garde.libre()
                if not libre:
                    return faits, refus, "station occupée : %s" % raison
            texte = appeler_ok(consigne, garde)
            if texte is None:
                injoignable = True
                break
            ok = texte_valide(texte, mini, maxi)
            if ok:
                break
            log("texte refusé (%s %s), essai %d/%d : caractères, langue (mot anglais ou inconnus compris), longueur ou méta incorrects" % (t["type"], t["cle"], essai, ESSAIS))
        if injoignable:
            return faits, refus, "modèle injoignable ou trop lent"
        if not ok:
            refus += 1
            log("texte abandonné après %d essais (%s %s) : rien n'est posé" % (ESSAIS, t["type"], t["cle"]))
            continue
        cache["rappels" if t["type"] == "rappel" else "synopsis"][t["cle"]] = {"h": t["h"], "texte": ok, "t": int(time.time())}
        sauver_cache(cache)
        faits += 1
        log("posé : %s %s (%d s depuis le début)" % (t["type"], t["cle"], maintenant() - debut))
    return faits, refus, None


def appeler_ok(consigne, garde):
    try:
        return appeler_modele(consigne, garde)
    except Exception as e:
        log("appel au modèle en échec (%s)" % type(e).__name__)
        return None


def main(argv):
    appliquer = "--appliquer" in argv
    if "--retour" in argv:
        print("Retour : systemctl disable --now media-precedemment.timer ; rm /etc/systemd/system/media-precedemment.{service,timer} ; systemctl daemon-reload")
        for f in (SORTIE, CACHE):
            print(("supprimé : " if appliquer and os.path.exists(f) else "à supprimer : ") + f)
            if appliquer and os.path.exists(f):
                os.remove(f)
        return 0
    if "--purger" in argv:
        purger(appliquer)
        return 0
    val = lambda o, d: int(argv[argv.index(o) + 1]) if o in argv and argv.index(o) + 1 < len(argv) else d
    series = {int(argv[i + 1]) for i, a in enumerate(argv[:-1]) if a == "--serie"} or None
    taches, _ = plan(series=series)
    cache = lire_cache()
    reste = a_faire(taches, cache)
    print("%d texte(s) suivis, %d à (re)générer : %s" % (len(taches), len(reste), ", ".join("%s %s" % (t["type"], t["cle"]) for t in reste) or "rien"))
    if PANNES_SONARR:                       # audit-6-7-20261228 (point 7) : Sonarr muet ou en erreur
        panne = ("Sonarr muet ou en erreur (%d série(s) illisible(s), première : %s %s) : rien n'est généré, %s gardé tel quel, cache intact"
                 % (len(PANNES_SONARR), PANNES_SONARR[0][0], PANNES_SONARR[0][1], SORTIE))
        if not appliquer:
            print("simulation : " + panne)
            return 0
        log(panne)
        raise SystemExit(panne)             # code 1, comme le refus de --purger : l'unité passe en échec (OnFailure= le signale)
    if not appliquer:
        return 0
    faits, refus, arret = generer(taches, cache, val("--plafond", PLAFOND_S), val("--appels", APPELS_MAX))
    out = construire(taches, cache)
    if not series or not os.path.exists(SORTIE):
        F.ecrire_json(SORTIE, out)
    else:                                   # passage limité à quelques séries : on fusionne avec le fichier existant
        ancien = F.lire_json(SORTIE, {}) or {}
        out["series"] = dict((ancien.get("series") or {}), **out["series"])
        F.ecrire_json(SORTIE, out)
    log("terminé : %d posé(s), %d refusé(s)%s ; %d série(s) dans %s" % (faits, refus, (" ; arrêt : " + arret) if arret else "", len(out["series"]), SORTIE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
