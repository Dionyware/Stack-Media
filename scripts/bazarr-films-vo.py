#!/usr/bin/env python3
"""bazarr-films-vo.py (coherence-20261225, constat 4 ; accord de jmorin du 25/12) : sous-titres français EXTERNES (.fr.srt à côté du fichier)
pour les films en version originale qui n'en ont pas, cherchés par Bazarr, étalés.

Pourquoi : sur le téléphone, VLC et Infuse ouvrent le fichier original par un lien et prennent la piste de sous-titres « par défaut »
(souvent l'anglais) ; un .srt français externe peut leur être passé avec le lien (paramètre `sub`). Les pistes intégrées ne servent pas.

Films retenus : origine non française (Radarr), piste audio de la langue d'origine présente (Radarr), AUCUN sous-titre français externe
non forcé (Bazarr, champ `path`). Ordre : bientôt regardé (intelligence/anticiper/priorite.json), puis Ma liste (tous profils), puis le
reste (ajouts récents d'abord).
Recherche : Bazarr seul (PATCH /api/movies/subtitles, fr, non forcé, non malentendant), ses fournisseurs habituels, sa synchronisation
habituelle (use_subsync) ; AUCUN sous-titre généré ici, aucun fichier vidéo touché, rien d'écrasé (seuls les films SANS .srt français
externe sont cherchés ; Bazarr écrit <nom>.fr.srt à côté).
Rythme : PAR_PASSAGE recherches par passage, PAUSE s d'écart, deux passages par jour (minuterie media-bazarr-films-vo) : quelques dizaines
par jour, sous les limites des fournisseurs. Un film sans résultat est relancé après RELANCE_J jours, ESSAIS_MAX fois au plus.
Bilan : une ligne « Sous-titres français ajoutés : N » par passage qui en a trouvé (classe B, au bilan).
audits-20261227 : un film resté sans résultat après ESSAIS_MAX recherches n'est plus seulement écarté : il est inscrit dans
<DOSSIER>/introuvables.json (titre, chemin vu de Radarr, essais), à reprendre par sous-titres-ia (génération locale d'un .ia.fr.srt à côté)
ou à la main ; --etat l'affiche. Jamais d'orientation vers un remplacement du fichier vidéo. Chaque passage note aussi son rendement
(trouvés / cherchés) et le nombre d'introuvables dans l'état.
audits-20261227 (reprise après contre-vérification) : aucun autre script ne lit introuvables.json (ni sous-titres-ia, outil manuel non
généralisé, ni le Bilan du matin) : la liste est montrée par --etat et sert à lancer sous-titres-ia à la main, rien de plus.
lectures-debrid-2-20261228 : film lié à AllDebrid -> la tâche Bazarr est suivie jusqu'à sa FIN (40 min au plus) avant toute autre recherche
sur un lien ; journal exact « trouvé », « rien » ou « délai dépassé » (délai : aucun essai compté, liens suivants remis au passage suivant).
usage : python3 -I bazarr-films-vo.py --etat | --simuler [--n N] | --appliquer [--n N] | --retour
        (--simuler : sortie standard seulement, rien dans vo.log ni dans l'état)
        --retour : arrête la minuterie (les .srt déjà posés restent : ce sont des fichiers à côté, sans effet sur la vidéo)."""
import json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
try:                                                             # ia-autour-20261225 : la décision est DITE (journal de nuit), jamais devinée
    sys.path.append('/srv/media-stack/scripts/intelligence'); import journal_ecrire as JE
except Exception:                                                # le journal ne doit jamais empêcher la tâche de tourner
    class JE:
        decision = staticmethod(lambda *a, **k: False)

DOSSIER = os.environ.get("BAZARR_VO_ETAT", "/var/lib/media-bazarr-vo")
ETAT = DOSSIER + "/etat.json"
JOURNAL = DOSSIER + "/vo.log"
INTROUVABLES = DOSSIER + "/introuvables.json"     # audits-20261227 : titres sans sous-titre français après ESSAIS_MAX recherches
BAZARR, RADARR = "http://127.0.0.1:6767", "http://127.0.0.1:7878/api/v3"
DATA = "/srv/media-stack/config/demandes/data"
PRIORITE = DATA + "/intelligence/anticiper/priorite.json"
MA_LISTE = DATA + "/ma-liste.json"
PAR_PASSAGE, PAUSE, ATTENTE = 15, 60, 90
RELANCE_J, ESSAIS_MAX = 14, 3
# lectures-debrid-20261228 : un .srt trouvé est synchronisé par Bazarr (use_subsync, ffsubsync), qui lit le film ENTIER. Sur un lien AllDebrid,
# tout le fichier passe par le cache rclone (500 Go, toujours plein) et en chasse autant : le 28/12, 116 Go en 25 min pour 3 films,
# le 27/12 190 Go pour 3 autres. Au plus LIENS_PAR_PASSAGE films liés à AllDebrid cherchés par passage ;
# les suivants restent dans la file à leur rang (aucun essai compté) et passent aux passages suivants.
# films-vo-sans-debrid-20261231 : 31/12 à 10:55, un film (lien AllDebrid, sorti du cache) : sous-titre noté 73,33 < seuil films 80,
# donc synchronisé par Bazarr, d'où 18,8 Go lus en 3 min. Désormais AUCUN film lié à AllDebrid n'est cherché par défaut :
# 0 = aucun lien (défaut) ; N > 0 = au plus N par passage ; -1 = sans limite (comportement d'avant le 28/12). (Avant : 0 voulait dire sans limite.)
# debrid-sans-bride-20261231 : le volume lu chez le débrideur n'est pas une limite (31/12) : par défaut -1, sans limite (un lien à la fois, suivi
# jusqu'à la fin, comme avant). 0 = aucun lien ; N > 0 = au plus N par passage.
LIENS_PAR_PASSAGE = int(os.environ.get("BAZARR_VO_LIENS_PAR_PASSAGE", "-1"))
# lectures-debrid-2-20261228 : sur un lien AllDebrid, la recherche puis la synchronisation durent 10 à 35 min. ATTENTE (90 s) ne vaut plus
# que pour les fichiers locaux ; pour un lien, la tâche Bazarr (/api/system/jobs, « Searching/Searched FR for <titre> ») est suivie jusqu'à
# sa FIN, ATTENTE_LIEN au plus, avant toute autre recherche. Délai dépassé : aucun autre lien n'est cherché dans ce passage.
ATTENTE_LIEN = int(os.environ.get("BAZARR_VO_ATTENTE_LIEN_S", "2400"))   # 40 min
SONDE_S, DECOUVERTE_S = 20, 180        # intervalle de lecture de la file ; délai pour voir apparaître la tâche
BUDGET_S = 105 * 60                    # aucun lien commencé s'il ne peut pas finir avant 105 min de passage (TimeoutStartSec=2h)
RACINES_HOTE = (("/data/library/", "/srv/media/library/"), ("/data/trident/films/", "/srv/media/trident/Films/"))
PREFIXES_DEBRID = ("/mnt/debrid/", "/srv/media/debrid/")
LANGUES = {"english": "eng", "japanese": "jpn", "spanish": "spa", "german": "ger", "italian": "ita", "korean": "kor", "chinese": "chi",
           "mandarin": "chi", "cantonese": "chi", "portuguese": "por", "russian": "rus", "swedish": "swe", "danish": "dan", "norwegian": "nor",
           "dutch": "dut", "hindi": "hin", "turkish": "tur", "polish": "pol", "thai": "tha", "hebrew": "heb", "arabic": "ara", "finnish": "fin",
           "icelandic": "ice", "greek": "gre", "persian": "per", "indonesian": "ind", "czech": "cze", "hungarian": "hun", "romanian": "rum"}


def cle(nom):
    v = lc.env(nom, fichiers=("apps.env",))
    if not v:
        sys.exit("clé absente : " + nom)
    return v


def http(base, k, chemin, entete, methode="GET", delai=300):
    r = urllib.request.Request(base + chemin, method=methode, headers={entete: k})
    with urllib.request.urlopen(r, timeout=delai) as f:
        b = f.read()
    return json.loads(b) if b.strip() else None


# st-suite-20261228 : --simuler n'écrit JAMAIS dans le journal de production (vo.log) : ses lignes vont sur la sortie standard seulement
# (les blocs « [simulation] » du 28/12 à 13:19 s'y mêlaient aux vrais passages). Le journal ne contient plus que ce qui a été fait.
SIMULATION = [False]


def log(m):
    lc.journal(m, None if SIMULATION[0] else JOURNAL)


def charger():
    try:
        return json.load(open(ETAT))
    except (OSError, ValueError):
        return {"films": {}, "passages": []}


def sauver(e):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = ETAT + ".tmp"
    json.dump(e, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def introuvables(elements, essais_max=None, resolus=()):
    """audits-20261227 : éléments de l'état (films ou épisodes) restés sans sous-titre français après essais_max recherches, sauf ceux
    qui en ont un depuis (resolus : clés en texte). Pure (testée hors ligne). -> liste triée par date du dernier essai."""
    m = ESSAIS_MAX if essais_max is None else essais_max
    out = []
    for k, v in (elements or {}).items():
        v = v if isinstance(v, dict) else {}
        try:
            essais = int(v.get("essais") or 0)
        except (TypeError, ValueError):
            continue
        if v.get("res") != "trouve" and essais >= m and str(k) not in resolus:
            out.append(dict(v, cle=str(k)))
    out.sort(key=lambda x: (x.get("date") or "", x["cle"]))
    return out


def ecrire_introuvables(chemin, quoi, liste, essais_max=None):
    """audits-20261227 : liste « sous-titres introuvables » (écriture atomique), lue par --etat et à reprendre par sous-titres-ia ou à la main."""
    os.makedirs(os.path.dirname(chemin), mode=0o700, exist_ok=True)
    doc = {"date": time.strftime("%F %T"), "quoi": quoi, "essais_max": ESSAIS_MAX if essais_max is None else essais_max, "n": len(liste),
           "a_faire": "aucun sous-titre français trouvé par Bazarr après ces recherches : générer un .ia.fr.srt à côté (scripts/sous-titres-ia, "
                      "--simuler d'abord) ou poser un .srt à la main ; le fichier vidéo n'est jamais remplacé",
           "elements": liste}
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def lire_introuvables(chemin):
    try:
        d = json.load(open(chemin, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def fr_externe(m):
    """Sous-titre français NON forcé posé à côté du fichier (Bazarr : `path` renseigné). Les pistes intégrées ne comptent pas."""
    return any(s.get("code2") == "fr" and not s.get("forced") and s.get("path") for s in m.get("subtitles") or [])


def code_origine(film):
    n = ((film.get("originalLanguage") or {}).get("name") or "").strip().lower()
    return "fre" if n == "french" else LANGUES.get(n, n[:3] if n else "")


ALTERNES = {"ger": ("ger", "deu"), "chi": ("chi", "zho"), "dut": ("dut", "nld"), "per": ("per", "fas"), "cze": ("cze", "ces"),
            "gre": ("gre", "ell"), "rum": ("rum", "ron"), "ice": ("ice", "isl")}


def vo_presente(film):
    """La piste de la langue d'origine est (ou peut être) dans le fichier, d'après Radarr (mediaInfo.audioLanguages : « eng/fre », « und »).
    Langue « und » (non étiquetée) : retenue (VO probable, un .srt français ne gêne pas) ; seules des langues connues SANS la VO
    (ex. « fre » seul : VF seule) écartent le film."""
    o = code_origine(film)
    langues = [x.strip().lower() for x in ((((film.get("movieFile") or {}).get("mediaInfo") or {}).get("audioLanguages")) or "").split("/") if x.strip()]
    if not o or not langues:
        return False
    if any(x in ALTERNES.get(o, (o,)) or x == ((film.get("originalLanguage") or {}).get("name") or "").lower() for x in langues):
        return True
    return any(x in ("und", "unk", "unknown") for x in langues)


def rangs_priorite(priorite, ma_liste):
    """{tmdb: (palier, rang)} : 0 = bientôt regardé, 1 = Ma liste ; absent = le reste."""
    out = {}
    for n, t in enumerate((priorite or {}).get("titres") or []):
        c = str((t or {}).get("cle") or "")
        if c.startswith("film-") and c[5:].isdigit():
            out.setdefault(int(c[5:]), (0, n))
    n = 0
    for profil in sorted((ma_liste or {}).keys()):
        for x in (ma_liste or {}).get(profil) or []:
            if x.get("type") == "movie" and x.get("tmdb"):
                out.setdefault(int(x["tmdb"]), (1, n)); n += 1
    return out


def lien_debrid(chemin):
    """lectures-debrid-20261228 : vrai si le fichier (chemin vu de Radarr) est un lien symbolique vers le montage AllDebrid. Lit le lien seulement
    (os.readlink) : jamais d'accès au montage rclone. Chemin absent, inconnu ou fichier ordinaire : faux."""
    if not chemin:
        return False
    for a, b in RACINES_HOTE:
        if chemin.startswith(a):
            chemin = b + chemin[len(a):]
            break
    try:
        return os.readlink(chemin).startswith(PREFIXES_DEBRID)
    except OSError:
        return False


def choisir(cand, n, liens_max=None, est_lien=lien_debrid):
    """lectures-debrid-20261228 : les n premiers candidats dans l'ordre, dont au plus liens_max liés à AllDebrid (les suivants restent dans
    la file, sans essai compté). Renvoie (lot, nombre de liens remis au passage suivant). Pure si est_lien l'est."""
    liens_max = LIENS_PAR_PASSAGE if liens_max is None else liens_max
    lot, liens, differes = [], 0, 0
    for x in cand:
        if len(lot) >= n:
            break
        x["lien"] = bool(est_lien(x.get("chemin")))
        if x["lien"] and liens_max >= 0 and liens >= liens_max:   # 0 : aucun lien ; -1 : sans limite
            differes += 1
            continue
        liens += x["lien"]
        lot.append(x)
    return lot, differes


def vf_entendue(film, entendues):
    """chaine-langues-20261228 : vrai si TOUTES les pistes du fichier ont été ENTENDUES en français (ecoute-langues.py, confiance haute,
    fichier inchangé). Radarr dit « eng » ou « und » pour des fichiers en VF seule (Bambi 1942, Super Mario Bros. 1993) : 57 des 519 films
    de la file du 28/12, cherchés pour rien (aucun sous-titre n'est voulu pour une VF, et Bazarr le calerait sur une parole française).
    Même règle que st-traduire-nuit.py (deja_vf) et que bazarr-series-vo.py. Pas écouté ou doute : faux, rien ne change."""
    if not entendues:
        return False
    mf = film.get("movieFile") or {}
    try:
        import langues_entendues as LE
        return LE.langues_fichier(entendues, mf.get("path"), mf.get("size")) == {"fre"}
    except Exception:
        return False


def candidats(films_radarr, films_bazarr, etat, rangs, maintenant=None, entendues=None):
    """Liste ordonnée des films à chercher et compteurs. Pure (testée hors ligne)."""
    maintenant = maintenant or time.time()
    bz = {m.get("radarrId"): m for m in films_bazarr}
    out, cpt = [], {"vo": 0, "avec_srt": 0, "sans_srt": 0, "attente": 0, "abandon": 0, "vf_seule": 0}
    for f in films_radarr:
        if not f.get("hasFile") or code_origine(f) in ("fre", "") or not vo_presente(f):
            continue
        if vf_entendue(f, entendues):
            cpt["vf_seule"] += 1; continue
        m = bz.get(f["id"])
        if m is None:
            continue
        cpt["vo"] += 1
        if fr_externe(m):
            cpt["avec_srt"] += 1; continue
        cpt["sans_srt"] += 1
        d = (etat.get("films") or {}).get(str(f["id"])) or {}
        if d.get("essais", 0) >= ESSAIS_MAX:
            cpt["abandon"] += 1; continue
        if d.get("t") and maintenant - d["t"] < RELANCE_J * 86400:
            cpt["attente"] += 1; continue
        palier, rang = rangs.get(int(f.get("tmdbId") or 0), (2, 0))
        out.append({"id": f["id"], "tmdb": f.get("tmdbId"), "titre": "%s (%s)" % (f.get("title"), f.get("year")), "palier": palier, "rang": rang,
                    "titre_bz": m.get("title"),
                    "ajoute": f.get("added") or "", "essais": d.get("essais", 0), "chemin": (f.get("movieFile") or {}).get("path")})
    out.sort(key=lambda x: (x["palier"], x["rang"], x["essais"], [-ord(c) for c in x["ajoute"]]))
    return out, cpt


def liste_travaux(j):
    """Réponse de /api/system/jobs -> liste de tâches (dict). Pure."""
    j = j.get("data", j) if isinstance(j, dict) else j
    return [x for x in (j or []) if isinstance(x, dict)]


def dernier_travail(jobs):
    """Plus grand job_id de la file (0 si vide). Pure."""
    return max((int(x.get("job_id") or 0) for x in jobs), default=0)


def est_recherche(nom, titre=None):
    """lectures-debrid-2-20261228 : tâche de recherche Bazarr 1.6 (« Searching FR for Zoe » en cours, « Searched FR for Zoe » finie) ;
    avec titre : celle de ce film (titre Bazarr exact). Pure."""
    m = re.match(r"Search(?:ing|ed) \S+ for (.+)$", nom or "")
    return bool(m) and (titre is None or m.group(1).strip() == (titre or "").strip())


def attendre_fin(lire_jobs, avant, titre, limite=None, sonde=None, decouverte=None, horloge=time.time, dormir=time.sleep):
    """lectures-debrid-2-20261228 : attend la FIN de la tâche Bazarr lancée après `avant` (plus grand job_id d'avant la demande).
    La tâche est reconnue par son nom (titre Bazarr), puis suivie par son numéro. Tant qu'elle n'est pas reconnue, toute AUTRE recherche
    nouvelle encore en cours fait attendre aussi (nom inattendu : on ne lance rien par-dessus). Pure si lire_jobs, horloge et dormir le sont.
    -> (issue, détail, durée s) ; issue : « finie », « échec », « introuvable » (aucune tâche vue ni en cours) ou « délai »."""
    limite = ATTENTE_LIEN if limite is None else limite
    sonde = SONDE_S if sonde is None else sonde
    decouverte = DECOUVERTE_S if decouverte is None else decouverte
    t0, mien = horloge(), None
    while True:
        dormir(sonde)
        ecoule = horloge() - t0
        try:
            jobs = liste_travaux(lire_jobs())
        except Exception:
            jobs = None                                # file illisible un instant : on attend encore (jamais de relance à l'aveugle)
        if jobs is not None:
            if mien is None:
                mien = max((int(j["job_id"]) for j in jobs if int(j.get("job_id") or 0) > avant and est_recherche(j.get("job_name"), titre)),
                           default=None)
            if mien is not None:
                j = next((x for x in jobs if int(x.get("job_id") or 0) == mien), None)
                if j is None:
                    return "finie", "tâche sortie de la file de Bazarr", ecoule
                if j.get("status") == "completed":
                    return "finie", "", ecoule
                if j.get("status") == "failed":
                    return "échec", j.get("progress_message") or "", ecoule
            elif ecoule > decouverte and not any(int(x.get("job_id") or 0) > avant and est_recherche(x.get("job_name"))
                                                 and x.get("status") not in ("completed", "failed") for x in jobs):
                return "introuvable", "aucune tâche de recherche vue dans la file de Bazarr", ecoule
        if ecoule > limite:
            return "délai", "tâche encore en cours après %d min" % (limite // 60), ecoule


def passage(simuler, n, maintenant=None):
    SIMULATION[0] = bool(simuler)
    kb, kr = cle("BAZARR_API_KEY"), cle("RADARR_API_KEY")
    etat = charger()
    try:
        priorite = json.load(open(PRIORITE))
    except (OSError, ValueError):
        priorite = {}
    try:
        ma_liste = json.load(open(MA_LISTE))
    except (OSError, ValueError):
        ma_liste = {}
    films_r = http(RADARR, kr, "/movie", "X-Api-Key", delai=300)
    films_b = http(BAZARR, kb, "/api/movies?start=0&length=-1", "X-API-KEY", delai=300)["data"]
    try:                                              # chaine-langues-20261228 : langues entendues (lecture seule) ; absentes : comme avant
        import langues_entendues as LE
        entendues = LE.charger()
    except Exception:
        entendues = {}
    cand, cpt = candidats(films_r, films_b, etat, rangs_priorite(priorite, ma_liste), maintenant, entendues)
    paliers = [sum(1 for x in cand if x["palier"] == p) for p in (0, 1, 2)]
    log("films en VO : %d ; avec .srt français : %d ; sans : %d (à chercher maintenant %d : bientôt %d, Ma liste %d, reste %d ; en attente de "
        "relance %d ; abandonnés %d) ; VF seule entendue (hors file) : %d%s" % (cpt["vo"], cpt["avec_srt"], cpt["sans_srt"], len(cand), paliers[0],
                                          paliers[1], paliers[2], cpt["attente"], cpt["abandon"], cpt["vf_seule"], "  [simulation]" if simuler else ""))
    lot, differes = choisir(cand, n)
    if differes:
        log(("  %d film(s) liés à AllDebrid laissés de côté (aucun par défaut : la synchronisation de Bazarr lirait le film entier sur AllDebrid)"
             % differes) if LIENS_PAR_PASSAGE == 0 else
            ("  %d film(s) liés à AllDebrid remis au passage suivant (au plus %d par passage : la synchronisation lit le film entier)"
             % (differes, LIENS_PAR_PASSAGE)))
    if simuler:
        for x in lot:
            log("  chercherait %s [%s]%s" % (x["titre"], ("bientôt", "Ma liste", "reste")[x["palier"]], " [lien AllDebrid]" if x.get("lien") else ""))
        return cpt, cand
    trouves, delais, remis = [], 0, 0
    t_passage, liens_bloques = time.time(), False
    for i, x in enumerate(lot):
        debut = time.time()
        avant = None
        if x.get("lien"):                             # lectures-debrid-2-20261228 : un lien AllDebrid à la fois, suivi jusqu'à la fin
            pourquoi = None
            if liens_bloques:
                pourquoi = "une recherche précédente sur un lien AllDebrid n'est pas finie"
            # relecture-20261228 : le budget compte aussi le PATCH (600 s au plus) et les films restants du lot
            elif time.time() - t_passage + ATTENTE_LIEN + 600 + (len(lot) - i - 1) * (ATTENTE + PAUSE) > BUDGET_S:
                pourquoi = "plus le temps de l'attendre dans ce passage"
            else:
                try:
                    avant = dernier_travail(liste_travaux(http(BAZARR, kb, "/api/system/jobs", "X-API-KEY", delai=60)))
                except Exception as ex:
                    pourquoi = "file des tâches de Bazarr illisible (%s)" % type(ex).__name__
            if pourquoi:
                remis += 1
                log("  %s [%s] [lien AllDebrid] : remis au passage suivant (%s)" % (x["titre"], ("bientôt", "Ma liste", "reste")[x["palier"]], pourquoi))
                continue
        q = urllib.parse.urlencode({"radarrid": x["id"], "language": "fr", "forced": "False", "hi": "False"})
        res = "ok"
        try:
            http(BAZARR, kb, "/api/movies/subtitles?" + q, "X-API-KEY", "PATCH", delai=600)
        except urllib.error.HTTPError as ex:
            res = "HTTP %d" % ex.code
        except Exception as ex:
            res = type(ex).__name__
        ok, t0, issue = False, time.time(), None
        if x.get("lien"):                             # lectures-debrid-2-20261228 : fin RÉELLE de la tâche (recherche + synchronisation), puis le résultat
            issue, detail, duree = attendre_fin(lambda: http(BAZARR, kb, "/api/system/jobs", "X-API-KEY", delai=60), avant, x.get("titre_bz"))
            try:
                ok = fr_externe(http(BAZARR, kb, "/api/movies?radarrid%5B%5D=" + str(x["id"]), "X-API-KEY")["data"][0])
            except Exception:
                ok = False
            if issue == "délai":
                delais += 1; liens_bloques = True
        else:
            while True:                               # la recherche Bazarr se termine en tâche de fond : on attend le .fr.srt
                try:
                    m = http(BAZARR, kb, "/api/movies?radarrid%5B%5D=" + str(x["id"]), "X-API-KEY")["data"][0]
                    ok = fr_externe(m)
                except Exception:
                    ok = False
                if ok or time.time() - t0 > ATTENTE:
                    break
                time.sleep(10)
        d = etat["films"].get(str(x["id"])) or {}
        delai_sans = issue == "délai" and not ok      # résultat inconnu : aucun essai compté (relance après RELANCE_J jours)
        etat["films"][str(x["id"])] = {"t": time.time(), "date": time.strftime("%F %T"),
                                      "res": "trouve" if ok else ("delai" if delai_sans else "rien"),
                                      "essais": d.get("essais", 0) + (0 if ok or delai_sans else 1), "titre": x["titre"], "chemin": x.get("chemin")}
        sauver(etat)
        if ok:
            trouves.append(x["titre"])
            JE.decision("sous-titres", "sous_titres_trouves", "langue", "il manquait des sous-titres français",
                        ("film-%s" % x["tmdb"]) if x.get("tmdb") else "film-r%s" % x["id"], titre=x["titre"], langue="fre")
        if x.get("lien"):
            quoi = ("trouvé" if ok else "délai dépassé" if issue == "délai" else "rien")
            comment = {"finie": "tâche Bazarr finie en %d min", "échec": "tâche Bazarr en échec après %d min",
                       "introuvable": "aucune tâche Bazarr reconnue, %d min d'attente",
                       "délai": "tâche Bazarr encore en cours après %d min"}[issue] % round(duree / 60)
            log("  %s [%s] [lien AllDebrid] : %s (%s%s)%s%s" % (
                x["titre"], ("bientôt", "Ma liste", "reste")[x["palier"]], quoi, comment,
                (" : " + detail) if detail and issue in ("échec", "finie") else "",
                "" if res == "ok" else " [" + res + "]", " ; liens suivants remis au passage suivant" if issue == "délai" else ""))
        else:
            log("  %s [%s] : %s%s" % (x["titre"], ("bientôt", "Ma liste", "reste")[x["palier"]], "TROUVÉ" if ok else "rien pour l'instant",
                                       "" if res == "ok" or ok else " [" + res + "]"))
        if i < len(lot) - 1:
            time.sleep(max(0, PAUSE - (time.time() - debut)))
    # audits-20261227 : titres sans résultat après ESSAIS_MAX recherches -> liste « introuvables » (sous-titres-ia ou à la main)
    chemins = {str(f.get("id")): (f.get("movieFile") or {}).get("path") for f in films_r}
    perdus = introuvables(etat["films"], resolus={str(m.get("radarrId")) for m in films_b if fr_externe(m)})
    for x in perdus:
        x["chemin"] = x.get("chemin") or chemins.get(x["cle"])
    ecrire_introuvables(INTROUVABLES, "films", perdus)
    cherches = len(lot) - remis
    etat["passages"] = (etat.get("passages") or [])[-60:] + [{"date": time.strftime("%F %T"), "cherches": cherches,
                                                              "trouves": len(trouves), "restants": max(0, len(cand) - cherches),
                                                              "rendement": round(len(trouves) / cherches, 2) if cherches else None,
                                                              "introuvables": len(perdus), "delais": delais, "remis": remis}]
    sauver(etat)
    log("passage : %d cherchés, %d trouvés, %d restants ; introuvables après %d recherches : %d (%s)%s"
        % (cherches, len(trouves), max(0, len(cand) - cherches), ESSAIS_MAX, len(perdus), INTROUVABLES,
           " ; liens AllDebrid : %d délai(s) dépassé(s), %d remis" % (delais, remis) if delais or remis else ""))
    if trouves:
        lc.ntfy("Sous-titres français ajoutés : %d" % len(trouves), ", ".join(trouves[:8]) + (" …" if len(trouves) > 8 else ""), categorie="soustitres")
    return cpt, cand


def bilan():
    e = charger()
    t = sum(1 for v in e["films"].values() if v.get("res") == "trouve")
    print("films cherchés : %d ; .srt français trouvés : %d ; derniers passages :" % (len(e["films"]), t))
    for p in (e.get("passages") or [])[-6:]:
        print("  %s : %d cherchés, %d trouvés, %d restants" % (p["date"], p["cherches"], p["trouves"], p["restants"])
              + (" (rendement %d %%)" % round(100 * p["rendement"]) if p.get("rendement") is not None else ""))
    montrer_introuvables(INTROUVABLES)


def montrer_introuvables(chemin):
    """audits-20261227 : rappel au bilan (--etat) des titres sans sous-titre français après ESSAIS_MAX recherches."""
    d = lire_introuvables(chemin)
    el = d.get("elements") or []
    print("sous-titres introuvables après %s recherches : %d (%s)" % (d.get("essais_max", ESSAIS_MAX), len(el), chemin))
    for x in el[:10]:
        print("  %s%s" % (x.get("titre") or x.get("serie") or x.get("cle"), (" " + x["code"]) if x.get("code") else ""))
    if el:
        print("  que faire : %s" % d.get("a_faire", ""))


def retour():
    subprocess.run(["systemctl", "disable", "--now", "media-bazarr-films-vo.timer"])
    print("minuterie arrêtée ; les .srt déjà posés restent (fichiers à côté, la vidéo n'est jamais touchée)")


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        os.nice(10)
    except OSError:
        pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else PAR_PASSAGE
    if "--etat" in a:
        bilan()
    elif "--simuler" in a:
        passage(True, n)
    elif "--appliquer" in a:
        passage(False, n)
    elif "--retour" in a:
        retour()
    else:
        print("modes : --etat | --simuler [--n N] | --appliquer [--n N] | --retour")
        sys.exit(2)
