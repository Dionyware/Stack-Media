#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trident-fusion-demandes.py (trident-fusion-demandes-20261229) : exécute les demandes de fusion déposées par la page « Mes demandes »
(bouton « Fusionner » d'un titre du Trident, accepté par le propriétaire). Même convention que « Garder sur le disque » (rapatrier.py) et que les
documentaires ARTE : la page ne fait que DÉPOSER un fichier JSON par appui dans un dossier ; une unité .path de la station lance ce
script, qui vide le dossier, traite les demandes UNE À LA FOIS et rend un fichier d'état par demande, que la page relit.

Dossiers (format exact : plan/trident-fusion-20261228/FORMAT-DEMANDES.md) :
  <page>/demandes/<id>.json   déposé par la page (/data/trident-fusion/demandes dans le conteneur) ; DONNÉES non fiables : la demande est
                              reconstruite champ par champ, rien n'en est repris tel quel ; le dossier est vidé à chaque passage ;
  <page>/etats/<id>.json      écrit ici, lu par la page : en_attente / en_cours / fait / refus / erreur, raison, lot, commande de retour ;
  <état>/demandes/a-traiter/  file interne (non surveillée) ; terminees/ ; rejets/ (fichiers illisibles ou mal formés, gardés pour l'enquête).
  <page> = /srv/media-stack/config/demandes/data/trident-fusion ; <état> = /var/lib/media-trident-fusion (celui de trident-fusion.py).

Pour une demande de fusion :
  1. entre 02:30 et 04:45, ou Trident non monté : REPORT (la demande reste « en_attente », reprise au passage suivant ; pas un échec) ;
  2. la SIMULATION est relancée (trident-fusion.py --simuler --json) : verdict autre que « possible » -> « refus » avec la raison de
     l'outil ; ce que l'outil trouve dans la file doit être le titre de la demande (radarr_id, sonarr_id ou épisode), sinon « refus » ;
  3. trident-fusion.py --appliquer --json, qui prend SON verrou (une seule fusion à la fois sur la machine, lancée d'ici ou à la main),
     respecte KODI-VERROU et le rapatriement, et refuse de démarrer si la box lit le titre : ces cas sont des REPORTS (code 4) ;
  4. état « fait » avec le lot et la commande de retour, ou « refus » / « erreur » avec la raison.
Une demande « retour » ({action: "retour", lot}) lance trident-fusion.py --retour <lot> --json, avec les mêmes reports.
Une demande reportée depuis plus de 24 h est refusée (« périmée ») : un appui d'hier ne lance pas une fusion aujourd'hui.

Ce que le script ne fait JAMAIS : lire les verdicts écrits par import-noms-debrid.py pour appliquer d'office (seules les demandes
déposées comptent ; sans demande, l'outil n'est pas appelé) ; parler lui-même à Radarr, à Sonarr ou à la box ; chercher ou prendre une
version ; passer un champ de la demande à un shell (arguments en liste, identifiants contrôlés par expression régulière).

usage : python3 -I trident-fusion-demandes.py --traiter [--simuler | --appliquer]
  --simuler (défaut) : dit ce qui attend (dossier de la page, file interne) et ce qui serait écarté ; n'écrit rien, n'appelle pas l'outil.
  --appliquer        : accepte les demandes neuves, puis les traite une à une (attend son tour si un autre passage tient le verrou).
Codes : 0 passage terminé (les refus, reports et erreurs d'une demande sont dans son fichier d'état) ; 1 erreur interne ; 2 usage ;
143 arrêt demandé (SIGTERM : la fusion en cours est arrêtée proprement par l'outil, la demande repasse « en_attente »).
Journal : <état>/demandes.log (celui de l'outil reste <état>/journal.log). Essais : python3 -I scripts/tests/trident-fusion-demandes-test.py.
Variables d'essai : TRIDENT_DEMANDES_PAGE, TRIDENT_FUSION_ETAT, TRIDENT_DEMANDES_OUTIL (commande JSON), TRIDENT_DEMANDES_MAINTENANT
(« HH:MM »), TRIDENT_DEMANDES_FENETRE (« 02:30-04:45 »), TRIDENT_DEMANDES_TRIDENT (point de montage ; « non » : pas de contrôle),
TRIDENT_DEMANDES_PROPRIETAIRE=non, TRIDENT_DEMANDES_ARRET_S."""
import datetime, fcntl, json, os, re, signal, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
E = os.environ.get
PAGE = E("TRIDENT_DEMANDES_PAGE", "/srv/media-stack/config/demandes/data/trident-fusion")
DEMANDES, ETATS = PAGE + "/demandes", PAGE + "/etats"
ETAT = E("TRIDENT_FUSION_ETAT", "/var/lib/media-trident-fusion")
INTERNE = ETAT + "/demandes"
A_TRAITER, TERMINEES, REJETS = INTERNE + "/a-traiter", INTERNE + "/terminees", INTERNE + "/rejets"
JOURNAL, VERROU, VERROU_FILE = ETAT + "/demandes.log", ETAT + "/.verrou-demandes", ETAT + "/.verrou-demandes-file"
OUTIL = json.loads(E("TRIDENT_DEMANDES_OUTIL") or "null") or ["/usr/bin/python3", "-I", os.path.join(ICI, "trident-fusion.py")]
TRIDENT = E("TRIDENT_DEMANDES_TRIDENT", "/srv/media/trident")
FENETRE = tuple((E("TRIDENT_DEMANDES_FENETRE") or "02:30-04:45").split("-"))      # pas de fusion ni de retour dans cette plage (début compris, fin exclue)
PERIMEE_S = 24 * 3600            # demande acceptée depuis plus longtemps et toujours pas faite : refusée
INTERRUPTIONS_MAX = 3            # arrêts en plein traitement (coupure, SIGTERM) avant l'abandon de la demande
DELAI_SIMULATION_S, DELAI_FUSION_S, DELAI_RETOUR_S = 3 * 3600, 12 * 3600, 3600
ARRET_S = float(E("TRIDENT_DEMANDES_ARRET_S", "150"))     # temps laissé à l'outil pour défaire proprement après SIGTERM
MAX_OCTETS, MAX_PAR_PASSAGE, MAX_EPISODES, VIEUX_CACHE_S, GARDER_J = 4096, 200, 60, 600, 90
RX_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{5,63}$")
RX_DL = re.compile(r"^[A-Za-z0-9]{8,64}$")
RX_LOT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
RX_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:?\d{2})?$")
CHAMPS = {"id", "action", "download_id", "radarr_id", "sonarr_id", "sonarr_episode_id", "sonarr_episode_ids", "lot", "demande_le", "origine"}
CIBLES = ("radarr_id", "sonarr_id", "sonarr_episode_id", "sonarr_episode_ids")
FINALS = ("fait", "refus", "erreur")
APPLIQUER = [False]
ENFANT = [None]


def log(m):
    ligne = time.strftime("%Y-%m-%d %H:%M:%S ") + m
    print(ligne, flush=True)
    if APPLIQUER[0]:
        os.makedirs(ETAT, mode=0o700, exist_ok=True)
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(ligne + "\n")


def iso(t=None):
    return datetime.datetime.fromtimestamp(time.time() if t is None else t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def heure():
    return E("TRIDENT_DEMANDES_MAINTENANT") or time.strftime("%H:%M")


def dans_fenetre(hm=None):
    """Pas de fusion entre le début (compris) et la fin (exclue) de la plage. Une plage qui passe minuit est comprise."""
    hm = hm or heure()
    debut, fin = FENETRE
    return (debut <= hm < fin) if debut <= fin else (hm >= debut or hm < fin)


def trident_monte():
    return TRIDENT == "non" or os.path.ismount(TRIDENT)


# ---------------------------------------------------------------------------------------------------- fichiers
def ecrire_json(chemin, d, mode=0o600, media=False):
    """Écriture atomique : fichier caché dans le même dossier, puis os.replace (la page ne lit jamais un état à moitié écrit)."""
    tmp = os.path.join(os.path.dirname(chemin), ".%s.tmp" % os.path.basename(chemin))
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.chmod(tmp, mode)
    if media:
        a_media(tmp)
    os.replace(tmp, chemin)


def a_media(chemin):
    if E("TRIDENT_DEMANDES_PROPRIETAIRE") == "non":
        return
    try:
        import grp, pwd
        os.chown(chemin, pwd.getpwnam("media").pw_uid, grp.getgrnam("media").gr_gid)
    except (KeyError, OSError):
        pass


def dossiers():
    os.makedirs(ETAT, mode=0o700, exist_ok=True)
    for d in (A_TRAITER, TERMINEES, REJETS):
        os.makedirs(d, mode=0o700, exist_ok=True)
    if not os.path.isdir(ETATS):
        os.makedirs(ETATS, mode=0o755, exist_ok=True)      # lu par le conteneur de la page (compte media), écrit ici seulement
        a_media(ETATS)


def lire_petit_json(f):
    if os.path.islink(f) or not os.path.isfile(f):
        raise ValueError("pas un fichier ordinaire")
    if os.path.getsize(f) > MAX_OCTETS:
        raise ValueError("trop gros")
    with open(f, encoding="utf-8") as h:
        return json.load(h)


class Verrou:
    def __init__(self, chemin, attendre=True):
        self.chemin, self.attendre = chemin, attendre

    def __enter__(self):
        self.f = open(self.chemin, "a")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | (0 if self.attendre else fcntl.LOCK_NB))
        except BaseException:
            self.f.close()
            raise
        return self

    def __exit__(self, *a):
        self.f.close()


# ---------------------------------------------------------------------------------------------------- validation (données non fiables)
def entier(v):
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v < 10 ** 9


def propre(d, souche):
    """Contenu d'un fichier déposé -> demande reconstruite champ par champ. ValueError(raison) si elle n'a pas exactement la forme prévue."""
    if not isinstance(d, dict):
        raise ValueError("objet JSON attendu")
    if not isinstance(d.get("id"), str) or not RX_ID.match(d["id"]):
        raise ValueError("« id » absent ou invalide")
    if d["id"] != souche:
        raise ValueError("le fichier doit s'appeler <id>.json")
    inconnus = sorted(set(d) - CHAMPS)
    if inconnus:
        raise ValueError("champ(s) inconnu(s) : %s" % ", ".join(str(k)[:30] for k in inconnus[:5]))
    action = d.get("action", "fusion")
    if action not in ("fusion", "retour"):
        raise ValueError("« action » : fusion ou retour")
    if d.get("origine") not in ("page", "commande"):
        raise ValueError("« origine » : page ou commande")
    if not isinstance(d.get("demande_le"), str) or not RX_DATE.match(d["demande_le"]):
        raise ValueError("« demande_le » : date ISO 8601 attendue (2026-12-29T15:04:05Z)")
    t = {"id": d["id"], "action": action, "origine": d["origine"], "demande_le": d["demande_le"]}
    donnees = [k for k in CIBLES if k in d]
    if action == "retour":
        if not isinstance(d.get("lot"), str) or not RX_LOT.match(d["lot"]):
            raise ValueError("« lot » absent ou invalide")
        if donnees or "download_id" in d:
            raise ValueError("une demande de retour ne porte que « lot »")
        t["lot"] = d["lot"]
        return t
    if "lot" in d:
        raise ValueError("« lot » ne va qu'avec action « retour »")
    if not isinstance(d.get("download_id"), str) or not RX_DL.match(d["download_id"]):
        raise ValueError("« download_id » absent ou invalide")
    t["download_id"] = d["download_id"].upper()
    if len(donnees) != 1:
        raise ValueError("il faut exactement un champ parmi %s" % ", ".join(CIBLES))
    k, v = donnees[0], d[donnees[0]]
    if k == "sonarr_episode_ids":
        if not isinstance(v, list) or not 1 <= len(v) <= MAX_EPISODES or not all(entier(x) for x in v) or len(set(v)) != len(v):
            raise ValueError("« sonarr_episode_ids » : liste de 1 à %d identifiants distincts" % MAX_EPISODES)
        t[k] = list(v)
    elif not entier(v):
        raise ValueError("« %s » : entier positif attendu" % k)
    elif k == "sonarr_episode_id":
        t["sonarr_episode_ids"] = [v]              # un épisode = une liste d'un épisode
    else:
        t[k] = v
    return t


def cible(t):
    """Ce que la demande vise, en une chaîne : sert au journal et à reconnaître un doublon."""
    if t["action"] == "retour":
        return "retour:%s" % t["lot"]
    if t.get("radarr_id"):
        return "film:%d:%s" % (t["radarr_id"], t["download_id"])
    if t.get("sonarr_id"):
        return "serie:%d:%s" % (t["sonarr_id"], t["download_id"])
    return "episodes:%s:%s" % ("+".join(map(str, sorted(t["sonarr_episode_ids"]))), t["download_id"])


# ---------------------------------------------------------------------------------------------------- état rendu à la page
def publier(t, etat, raison="", **plus):
    """<page>/etats/<id>.json : tout ce que la page affiche. Les champs déjà connus de la demande (lots faits, épisodes) sont gardés."""
    d = {"id": t["id"], "action": t["action"], "etat": etat, "raison": raison, "etape": plus.pop("etape", None),
         "lot": None, "retour": None, "lots": t.get("lots") or [], "episodes": t.get("episodes") or [], "reste": t.get("reste") or [],
         "nom": t.get("nom"), "demande_le": t.get("demande_le"), "accepte_le": iso(t["accepte"]) if t.get("accepte") else None,
         "maj_le": iso(), "reports": t.get("reports", 0)}
    for k in ("download_id", "radarr_id", "sonarr_id", "sonarr_episode_ids"):
        if t.get(k) is not None:
            d[k] = t[k]
    if t["action"] == "retour":
        d["lot"] = t["lot"]
    elif d["lots"]:
        d["lot"], d["retour"] = d["lots"][0]["lot"], d["lots"][0]["retour"]
    d.update(plus)
    ecrire_json(os.path.join(ETATS, t["id"] + ".json"), d, mode=0o644, media=True)


def chemin_ticket(t):
    return os.path.join(A_TRAITER, "%d-%s.json" % (t["accepte"], t["id"]))


def garder_ticket(t):
    ecrire_json(chemin_ticket(t), t)


def tickets():
    out = []
    for n in sorted(os.listdir(A_TRAITER)) if os.path.isdir(A_TRAITER) else []:
        if n.startswith(".") or not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(A_TRAITER, n), encoding="utf-8") as f:
                t = json.load(f)
            if not isinstance(t, dict) or chemin_ticket(t) != os.path.join(A_TRAITER, n):
                raise ValueError
            out.append(t)
        except (OSError, ValueError, KeyError, TypeError):
            if APPLIQUER[0]:
                ecarter(os.path.join(A_TRAITER, n), "ticket interne illisible")
    return sorted(out, key=lambda t: (t["accepte"], t["id"]))


def finir(t, etat, raison="", **plus):
    """État final : publié, ticket rangé dans terminees/."""
    t["en_cours"] = False
    publier(t, etat, raison, **plus)
    src = chemin_ticket(t)
    ecrire_json(os.path.join(TERMINEES, "%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), t["id"])), dict(t, etat=etat, raison=raison, fini=int(time.time())))
    if os.path.exists(src):
        os.unlink(src)
    log("demande %s (%s) : %s%s%s" % (t["id"], cible(t), {"fait": "FAIT", "refus": "REFUS", "erreur": "ERREUR"}[etat],
                                    " : " + raison if raison else "",
                                    " ; retour : %s" % " ; ".join(x["retour"] or x["lot"] for x in t["lots"]) if t.get("lots") else ""))


def reporter(t, raison):
    """Le moment est mauvais : la demande reste dans la file interne, « en_attente », et sera reprise au passage suivant."""
    t["en_cours"] = False
    t["reports"] = t.get("reports", 0) + 1
    garder_ticket(t)
    publier(t, "en_attente", "reportée : " + raison)
    log("demande %s (%s) : REPORT : %s" % (t["id"], cible(t), raison))


# ---------------------------------------------------------------------------------------------------- acceptation
def ecarter(f, raison):
    """Fichier illisible ou mal formé -> rejets/ (jamais laissé dans le dossier surveillé : l'unité .path tournerait en boucle)."""
    dst = os.path.join(REJETS, "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), os.path.basename(f).lstrip(".")[:120] or "sans-nom"))
    try:
        os.rename(f, dst)                      # un lien est déplacé tel quel (jamais suivi) ; autre disque : supprimé
    except OSError:
        try:
            os.unlink(f)
        except OSError as e:
            log("ATTENTION : impossible d'écarter %s (%s)" % (f, type(e).__name__))
            return
    log("demande écartée (%s) : %s" % (raison, os.path.basename(f)))


def accepter():
    """Vide le dossier de la page vers la file interne, sous un verrou COURT : à la sortie il ne reste que des fichiers cachés en cours
    d'écriture. Chaque fichier est accepté (a-traiter/, état « en_attente ») ou écarté (rejets/, état « refus » si son nom est un id)."""
    if not os.path.isdir(DEMANDES):
        return 0
    n = 0
    with Verrou(VERROU_FILE):
        for nom in sorted(os.listdir(DEMANDES))[:MAX_PAR_PASSAGE]:
            f = os.path.join(DEMANDES, nom)
            try:
                n += accepter_fichier(nom, f)
            except Exception as e:             # filet : aucune exception ne laisse un fichier dans le dossier surveillé
                if os.path.lexists(f):
                    ecarter(f, "erreur inattendue %s" % type(e).__name__)
    return n


def accepter_fichier(nom, f):
    if nom.startswith("."):
        if time.time() - os.lstat(f).st_mtime > VIEUX_CACHE_S:
            ecarter(f, "fichier caché oublié")
        return 0
    souche = nom[:-5] if nom.endswith(".json") else ""
    connu = os.path.exists(os.path.join(ETATS, souche + ".json")) if RX_ID.match(souche) else False
    try:
        if not souche:
            raise ValueError("pas un .json")
        t = propre(lire_petit_json(f), souche)
    except (OSError, ValueError, UnicodeError, RecursionError) as e:
        raison = "demande mal formée : %s" % (str(e)[:120] if isinstance(e, ValueError) and not isinstance(e, (json.JSONDecodeError, UnicodeError)) else "JSON illisible")
        ecarter(f, raison)
        if RX_ID.match(souche) and not connu:      # la page suit ce nom : elle a sa réponse ; un état existant n'est jamais écrasé
            publier({"id": souche, "action": "fusion"}, "refus", raison)
        return 0
    if connu:
        ecarter(f, "identifiant déjà utilisé")
        return 0
    t["accepte"] = int(time.time())
    double = next((x for x in tickets() if cible(x) == cible(t)), None)
    if double:
        os.unlink(f)
        publier(t, "refus", "déjà demandée : la demande %s vise le même titre et attend ou travaille déjà" % double["id"], doublon_de=double["id"])
        log("demande %s (%s) : doublon de %s, retirée" % (t["id"], cible(t), double["id"]))
        return 0
    garder_ticket(t)
    publier(t, "en_attente")
    os.unlink(f)
    log("demande %s acceptée : %s (%s)" % (t["id"], cible(t), t["origine"]))
    return 1


# ---------------------------------------------------------------------------------------------------- appel de l'outil
def arreter_enfant(p):
    if p.poll() is None:
        p.terminate()                          # SIGTERM : l'outil défait ce qu'il avait commencé (finally) et rend ses verrous
        try:
            p.wait(ARRET_S)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def outil(args, delai):
    """trident-fusion.py <args> --json -> (code, dernière ligne JSON de la sortie ou {}). Arguments en liste : jamais de shell."""
    p = subprocess.Popen(OUTIL + list(args) + ["--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    ENFANT[0] = p
    try:
        try:
            out, err = p.communicate(timeout=delai)
        except subprocess.TimeoutExpired:
            arreter_enfant(p)
            return 1, {"verdict": "erreur", "raison": "délai dépassé (%d min) : l'outil a été arrêté" % (delai // 60)}
    except BaseException:
        arreter_enfant(p)
        raise
    finally:
        ENFANT[0] = None
    lignes = [l for l in out.decode(errors="replace").splitlines() if l.strip()]
    try:
        j = json.loads(lignes[-1]) if lignes else {}
    except ValueError:
        j = {}
    if not isinstance(j, dict):
        j = {}
    if not j and p.returncode != 0:
        fin = err.decode(errors="replace").strip().splitlines()
        j = {"raison": "l'outil a fini avec le code %d sans verdict%s" % (p.returncode, " : " + fin[-1][:200] if fin else "")}
    return p.returncode, j


def controle(t, j, episode=None):
    """La simulation parle-t-elle bien du titre demandé ? -> raison du refus, ou None."""
    if t.get("radarr_id"):
        if j.get("app") == "sonarr" or j.get("radarr_id") != t["radarr_id"]:
            return "le téléchargement %s n'est pas celui du film %d dans la file de Radarr" % (t["download_id"], t["radarr_id"])
    elif j.get("app") != "sonarr":
        return "le téléchargement %s n'est pas dans la file de Sonarr" % t["download_id"]
    elif t.get("sonarr_id"):
        if j.get("sonarr_id") != t["sonarr_id"]:
            return "le téléchargement %s n'est pas celui de la série %d dans la file de Sonarr" % (t["download_id"], t["sonarr_id"])
    elif [e.get("episode_id") for e in j.get("episodes") or []] != [episode]:
        return "la simulation ne porte pas sur l'épisode %d demandé" % episode
    return None


def episodes_de(j):
    return [{"episode_id": e.get("episode_id"), "nom": e.get("nom"), "verdict": e.get("verdict"), "raison": e.get("raison") or "",
             "lot": e.get("lot")} for e in j.get("episodes") or [] if isinstance(e, dict)]


def une_fusion(t, args, episode=None):
    """Simulation puis fusion pour UNE commande de l'outil. -> (issue, raison, sortie JSON) ; issue : fait / refus / report / erreur."""
    if dans_fenetre():
        return "report", "pas de fusion entre %s et %s" % FENETRE, {}
    publier(t, "en_cours", etape="simulation")
    code, j = outil(["--simuler"] + args, DELAI_SIMULATION_S)
    v, raison = j.get("verdict"), j.get("raison") or ""
    if code == 4 or v == "report":
        return "report", raison or "l'outil demande d'attendre", j
    if code == 3 or v == "refus":
        return "refus", raison or "fusion refusée par la simulation", j
    # série : code 1 avec un verdict « possible » = un épisode en erreur technique, les autres fusionnables (l'outil ne fera que ceux-là)
    if v != "possible" or not (code == 0 or (code == 1 and j.get("episodes"))):
        return "erreur", raison or "simulation en échec (code %d)" % code, j
    ko = controle(t, j, episode)
    if ko:
        return "refus", ko, j
    t["nom"] = t.get("nom") or j.get("nom")
    if dans_fenetre():                         # la simulation d'une saison peut durer : l'heure est relue juste avant d'écrire
        return "report", "pas de fusion entre %s et %s" % FENETRE, j
    publier(t, "en_cours", etape="fusion")
    code, j = outil(["--appliquer"] + args, DELAI_FUSION_S)
    v, raison = j.get("verdict"), j.get("raison") or ""
    if j.get("lot") or v == "fait":            # la bascule est faite, même si l'outil laisse un « reste » à faire à la main (code 1)
        return "fait", raison, j
    if code == 4 or v == "report":
        return "report", raison or "l'outil demande d'attendre", j
    if code == 3 or v == "refus":
        return "refus", raison or "fusion refusée", j
    if code == 0 and v == "possible":          # série dont tous les épisodes étaient déjà fusionnés : rien à refaire
        return "fait", raison or "déjà fusionné", j
    return "erreur", raison or "fusion en échec (code %d)" % code, j


def noter_fait(t, j):
    if j.get("lot") and not any(x["lot"] == j["lot"] for x in t.setdefault("lots", [])):
        t["lots"].append({"lot": j["lot"], "retour": j.get("retour")})
    t["reste"] = (t.get("reste") or []) + [str(x)[:400] for x in j.get("reste") or []]


def fusion(t):
    dl = ["--download-id", t["download_id"]]
    if not t.get("sonarr_episode_ids"):        # un film, ou tout un téléchargement de série (un seul lot)
        issue, raison, j = une_fusion(t, dl)
        if j.get("episodes"):
            t["episodes"] = episodes_de(j)
        if issue == "report":
            return reporter(t, raison)
        if issue == "fait":
            noter_fait(t, j)
        plus = {k: j[k] for k in ("recalage_ms", "fichier_final", "retire_de_la_file") if j.get(k) is not None}
        return finir(t, issue, raison, **plus)
    # des épisodes nommés : l'un après l'autre, chacun avec sa simulation, son verdict et son lot ; un refus n'arrête pas les suivants
    faits = {e["episode_id"]: e for e in t.get("episodes") or [] if e.get("verdict") in ("fait", "refus", "erreur")}
    resultats, report = [], None
    for eid in t["sonarr_episode_ids"]:
        if eid in faits:                       # déjà jugé à un passage précédent (demande reportée entre-temps)
            resultats.append(faits[eid])
            continue
        if report:
            resultats.append({"episode_id": eid, "nom": None, "verdict": "en_attente", "raison": report, "lot": None})
            continue
        issue, raison, j = une_fusion(t, dl + ["--sonarr-episode-id", str(eid)], eid)
        e = next((x for x in episodes_de(j) if x["episode_id"] == eid), {"episode_id": eid, "nom": None, "lot": None})
        if issue == "report":
            report = raison
            e.update(verdict="en_attente", raison=raison)
        else:
            e.update(verdict=issue, raison=raison or e.get("raison") or "", lot=j.get("lot"))
            if issue == "fait":
                noter_fait(t, j)
        resultats.append(e)
        t["episodes"] = resultats + [x for x in (t.get("episodes") or []) if x["episode_id"] not in {y["episode_id"] for y in resultats}]
        garder_ticket(t)                       # un arrêt ici ne fait pas oublier les épisodes déjà fusionnés
    t["episodes"] = resultats
    if report:
        return reporter(t, report)
    v = [e["verdict"] for e in resultats]
    etat = "fait" if "fait" in v else "erreur" if "erreur" in v else "refus"
    autres = ["%s : %s" % (e.get("nom") or "épisode %d" % e["episode_id"], e["raison"]) for e in resultats if e["verdict"] != "fait" and e["raison"]]
    return finir(t, etat, " ; ".join(autres)[:900])


def retour(t):
    if dans_fenetre():
        return reporter(t, "pas de retour entre %s et %s" % FENETRE)
    publier(t, "en_cours", etape="retour")
    code, j = outil(["--retour", t["lot"]], DELAI_RETOUR_S)
    v, raison = j.get("verdict"), j.get("raison") or ""
    if code == 4 or v == "report":
        return reporter(t, raison or "l'outil demande d'attendre")
    if code == 0:
        return finir(t, "fait", raison)
    if code == 3 or v == "refus":
        return finir(t, "refus", raison or "retour refusé")
    return finir(t, "erreur", raison or "retour en échec (code %d) : voir le journal de l'outil" % code)


def traiter(t):
    if time.time() - t["accepte"] > PERIMEE_S:
        return finir(t, "refus", "demande périmée : reportée depuis plus de 24 h, à redemander depuis la page")
    if not trident_monte():
        return reporter(t, "le Trident n'est pas monté")
    if dans_fenetre():                         # avant tout : ni simulation ni état « en_cours » pendant la plage de nuit
        return reporter(t, "pas de %s entre %s et %s" % ((t["action"],) + FENETRE))
    t["en_cours"] = True
    garder_ticket(t)
    try:
        return retour(t) if t["action"] == "retour" else fusion(t)
    except SystemExit:                         # arrêt demandé : l'outil a été arrêté proprement (outil()), la demande reprendra
        t["en_cours"] = False
        t["interruptions"] = t.get("interruptions", 0) + 1
        garder_ticket(t)
        publier(t, "en_attente", "interrompue par l'arrêt du service : reprise au passage suivant")
        log("demande %s (%s) : interrompue par un arrêt, remise en attente" % (t["id"], cible(t)))
        raise


def reprendre_interrompues():
    """Sous le verrou de traitement : un ticket encore « en cours » vient d'un passage coupé net (panne, kill). Il est remis en attente,
    ou abandonné après INTERRUPTIONS_MAX coupures (l'outil, lui, ne laisse jamais une bascule à moitié faite)."""
    for t in tickets():
        if t.get("en_cours"):
            t["en_cours"] = False
            t["interruptions"] = t.get("interruptions", 0) + 1
            garder_ticket(t)
            log("demande %s (%s) : passage précédent coupé (%d fois)" % (t["id"], cible(t), t["interruptions"]))
        if t.get("interruptions", 0) >= INTERRUPTIONS_MAX:
            finir(t, "erreur", "traitement interrompu %d fois : abandonnée, à redemander depuis la page après examen du journal" % t["interruptions"])


def menage():
    """États, tickets terminés et rejets de plus de GARDER_J jours : retirés (ce sont les fichiers de ce script, rien d'autre)."""
    limite = time.time() - GARDER_J * 86400
    en_file = {t["id"] for t in tickets()}
    for d in (ETATS, TERMINEES, REJETS):
        for n in os.listdir(d) if os.path.isdir(d) else []:
            f = os.path.join(d, n)
            try:
                if os.path.isfile(f) and not os.path.islink(f) and os.lstat(f).st_mtime < limite and n[:-5] not in en_file:
                    os.unlink(f)
            except OSError:
                pass


def passage():
    dossiers()
    accepter()                                 # le dossier de la page est vidé AVANT toute attente du verrou de traitement
    erreurs, vus = 0, set()
    with Verrou(VERROU):                       # une demande à la fois : un second passage attend ici
        reprendre_interrompues()
        while True:
            accepter()                         # demandes arrivées pendant une fusion : traitées dans le même passage
            t = next((x for x in tickets() if x["id"] not in vus), None)
            if t is None:
                break
            vus.add(t["id"])
            try:
                traiter(t)
            except Exception as e:             # filet : une demande ne bloque jamais les suivantes
                erreurs += 1
                try:
                    finir(t, "erreur", "erreur interne (%s) : voir le journal" % type(e).__name__)
                except Exception:
                    log("ATTENTION : état de la demande %s non publié (%s)" % (t.get("id"), type(e).__name__))
        menage()
    return 1 if erreurs else 0


def simulation():
    """Lecture seule : ce qui attend, ce qui serait écarté. N'écrit rien, n'appelle pas l'outil."""
    noms = sorted(n for n in os.listdir(DEMANDES) if not n.startswith(".")) if os.path.isdir(DEMANDES) else []
    log("SIMULATION : %d fichier(s) dans %s, %d demande(s) dans la file interne%s" % (
        len(noms), DEMANDES, len(tickets()), " ; plage sans fusion en cours (%s-%s)" % FENETRE if dans_fenetre() else ""))
    for n in noms[:MAX_PAR_PASSAGE]:
        try:
            t = propre(lire_petit_json(os.path.join(DEMANDES, n)), n[:-5] if n.endswith(".json") else "")
            log("  %s : serait acceptée (%s)" % (n, cible(t)))
        except (OSError, ValueError, UnicodeError, RecursionError) as e:
            log("  %s : serait écartée (%s)" % (n, "JSON illisible" if isinstance(e, (json.JSONDecodeError, UnicodeError, OSError)) else str(e)[:120]))
    for t in tickets():
        log("  en file : %s (%s), acceptée le %s, %d report(s)" % (t["id"], cible(t), iso(t["accepte"]), t.get("reports", 0)))
    log("SIMULATION : rien n'est écrit, l'outil n'est pas appelé. Pour traiter : --traiter --appliquer")
    return 0


def principal(a):
    if "--traiter" not in a or set(a) - {"--traiter", "--simuler", "--appliquer"} or ("--simuler" in a and "--appliquer" in a):
        print(__doc__.split("usage :")[1].split("Codes :")[0], file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, lambda *x: sys.exit(143))
    if "--appliquer" not in a:
        return simulation()
    APPLIQUER[0] = True
    return passage()


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
