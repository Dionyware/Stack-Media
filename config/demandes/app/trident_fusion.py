# -*- coding: utf-8 -*-
"""trident-bouton-20261229 : bouton « Fusionner » d'un titre du Trident arrivé mais bloqué au rangement (profil Parent seulement, jamais Enfants).

PRINCIPE (contrat : plan/trident-fusion-20261228/FORMAT-DEMANDES.md, unité media-trident-fusion-demandes de la station) : la page DÉPOSE une
demande, un fichier JSON par appui dans /data/trident-fusion/demandes/<id>.json, et LIT l'état écrit par la station dans
/data/trident-fusion/etats/<id>.json. Elle n'exécute rien, ne lance aucun outil, ne parle ni à Radarr ni à Sonarr pour fusionner :
la station relance elle-même la simulation et refuse ce qui ne va pas.

- Dossier demandes/ absent (unité pas installée) : aucun bouton, aucun état, et la route refuse sans rien écrire.
- La demande ne porte que des identifiants : download_id de la ligne fusions[] de propositions.json (lecture seule, trident.py) et la
  cible tirée de CETTE ligne (radarr_id pour un film, sonarr_id pour tout le téléchargement d'une série) ; le client n'envoie que download_id.
- Un seul envoi : une demande en attente, en cours ou faite pour la même cible n'est jamais redéposée (réponse « déjà demandée »).
- Écriture atomique comme garder_disque.ecrire() : .<id>.json.tmp caché (O_EXCL, 0660), puis os.replace vers <id>.json.

Route : POST /w/trident/fusion {download_id} (page web : identifiants web hors réseau de la maison, Origin sur liste blanche, X-Requested-With)."""
import json, os, re, secrets, sys, threading, time

import trident

DOSSIER = os.environ.get("DEMANDES_TRIDENT_FUSION", "/data/trident-fusion")
ROUTE = "/w/trident/fusion"
RX_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{5,63}$")      # mêmes formes que l'exécuteur de la station
RX_DL = re.compile(r"^[A-Za-z0-9]{8,64}$")
MAX_OCTETS = 4096          # taille maximale d'une demande et d'un état lu
MAX_EN_ATTENTE = 10        # fichiers pas encore pris par la station : au-delà, refus (garde-fou conseillé par le contrat)
MAX_ETATS = 2000           # états lus au plus (la station retire ceux de plus de 90 jours)
MEMOIRE_S = 3
MSG_ENFANTS = "Réservé au profil Parent."
ACTIFS = ("en_attente", "en_cours", "fait")      # une demande dans l'un de ces états n'est jamais redéposée
_LOCK = threading.Lock()
_M = {"t": 0.0, "c": None, "v": None}
CTX = {}


def init(ctx):
    CTX.update(ctx)


def log(m):
    f = CTX.get("log")
    if f:
        f("trident-fusion : " + m)


def demandes_dir():
    return os.path.join(DOSSIER, "demandes")


def etats_dir():
    return os.path.join(DOSSIER, "etats")


def actif():
    """Vrai si l'unité de la station est installée (dossier des demandes présent, vrai dossier)."""
    d = demandes_dir()
    return os.path.isdir(d) and not os.path.islink(d)


def _entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v < 10 ** 9 else None


def _t(x, n=300):
    return re.sub(r"\s+", " ", x).strip()[:n] if isinstance(x, str) else ""


def cible(ligne):
    """Ligne de fusions[] -> (champ, valeur) de la demande, ou None si elle ne se prête pas à un appui."""
    if not isinstance(ligne, dict) or ligne.get("verdict") != "fusion possible":
        return None
    dl = ligne.get("download_id")
    if not isinstance(dl, str) or not RX_DL.match(dl):
        return None
    if ligne.get("app") == "sonarr" or isinstance(ligne.get("episodes"), list):
        sid = _entier(ligne.get("sonarr_id"))
        eps = [e for e in ligne.get("episodes") or [] if isinstance(e, dict)]
        att = ligne.get("en_attente")
        att = len([e for e in eps if e.get("verdict") == "en attente"]) if not isinstance(att, int) or isinstance(att, bool) else att
        pos = ligne.get("possibles")
        pos = len([e for e in eps if e.get("verdict") == "fusion possible"]) if not isinstance(pos, int) or isinstance(pos, bool) else pos
        return ("sonarr_id", sid) if sid and att == 0 and pos > 0 else None      # vérification encore en cours : pas de bouton
    rid = _entier(ligne.get("radarr_id"))
    return ("radarr_id", rid) if rid and ligne.get("app") in (None, "radarr") else None


def proposition(dl, prop=None):
    """download_id envoyé par la page -> (ligne, champ, valeur) d'une fusion possible de propositions.json, ou None."""
    if not isinstance(dl, str) or not RX_DL.match(dl):
        return None
    p = prop if prop is not None else trident.lire()
    for x in (p or {}).get("fusions") or []:
        if isinstance(x, dict) and isinstance(x.get("download_id"), str) and x["download_id"].lower() == dl.lower():
            c = cible(x)
            if c:
                return x, c[0], c[1]
    return None


def _lire(f):
    try:
        if os.path.islink(f) or os.path.getsize(f) > MAX_OCTETS:
            return None
        with open(f, encoding="utf-8") as h:
            d = json.load(h)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _liste(rep):
    try:
        return sorted(n for n in os.listdir(rep) if n.endswith(".json") and not n.startswith(".") and RX_ID.match(n[:-5]))[-MAX_ETATS:]
    except OSError:
        return []


def lire_etats(maintenant=None):
    """-> liste d'entrées {id, etat, etape, raison, reste, download_id, radarr_id, sonarr_id} : états de la station, puis demandes déposées
    pas encore prises (affichées « en_attente »). Jamais d'exception."""
    now = time.time() if maintenant is None else maintenant
    if _M["c"] == DOSSIER and 0 <= now - _M["t"] < MEMOIRE_S:
        return _M["v"]
    v = []
    if actif():
        vus = set()
        for n in _liste(etats_dir()):
            d = _lire(os.path.join(etats_dir(), n))
            if d and d.get("id") == n[:-5] and d.get("etat") in ("en_attente", "en_cours", "fait", "refus", "erreur"):
                v.append(d)
                vus.add(d["id"])
        for n in _liste(demandes_dir()):
            d = _lire(os.path.join(demandes_dir(), n))
            if d and d.get("id") == n[:-5] and d["id"] not in vus:
                v.append(dict(d, etat="en_attente", raison="", depose=True))
    _M.update(t=now, c=DOSSIER, v=v)
    return v


def oublier():
    _M.update(t=0.0, c=None, v=None)


def etat_pour(dl, champ, val, maintenant=None):
    """Dernière demande (état ou dépôt) qui vise ce téléchargement et cette cible, ou None."""
    L = [x for x in lire_etats(maintenant) if isinstance(x.get("download_id"), str) and x["download_id"].lower() == dl.lower()
         and x.get(champ) == val and x.get("action", "fusion") == "fusion"]
    return max(L, key=lambda x: (str(x.get("demande_le") or ""), str(x.get("id")))) if L else None


def _libelle(e):
    et = e.get("etat")
    if et == "en_cours":
        return "Fusion en cours" if e.get("etape") == "fusion" else "Vérification avec ta copie en cours"
    return {"en_attente": "Fusion demandée : en attente de la station", "fait": "Fusionné avec ta copie du Trident",
            "refus": "Fusion refusée", "erreur": "Échec de la fusion"}.get(et, "")


def info(ligne, maintenant=None):
    """Ligne de fusions[] -> {dl, bouton, etat, libelle, raison} (champ « fusion » de « trident »), ou None (unité absente, ligne inutilisable)."""
    if not actif() or not isinstance(ligne, dict):
        return None
    c = cible(ligne)
    dl = ligne.get("download_id")
    if not isinstance(dl, str) or not RX_DL.match(dl):
        return None
    e = None
    if c:
        e = etat_pour(dl, c[0], c[1], maintenant)
    else:
        for ch in ("radarr_id", "sonarr_id"):
            if _entier(ligne.get(ch)):
                e = etat_pour(dl, ch, ligne[ch], maintenant)
                break
    if not c and not e:
        return None
    r = {"dl": dl, "bouton": bool(c) and (e is None or e.get("etat") == "erreur"), "etat": None, "libelle": "", "raison": ""}
    if e:
        raison = trident.tutoyer(_t(e.get("raison")))     # raison écrite par l'unité de la station : tutoyée à l'affichage
        if e.get("etat") == "fait":
            reste = [trident.tutoyer(_t(x, 160)) for x in e.get("reste") or [] if isinstance(x, str) and x.strip()][:3]
            raison = " ".join(x for x in [raison] + ["À faire à la main : " + " ; ".join(reste) + "."] if x) if reste else raison
            raison = raison or "Ton ancienne copie est mise de côté sur le Trident, jamais supprimée."
        elif e.get("etat") == "erreur":
            raison = (raison.rstrip(". ") + ". " if raison else "") + "Tu peux réessayer."
        r.update(etat=e.get("etat"), libelle=_libelle(e), raison=raison.strip())
    return r


def completer(tr, genre, tid, ids_dl, prop=None, maintenant=None):
    """Ajoute « fusion » au {court, detail} de trident.texte() quand le titre a une ligne dans fusions[] et que l'unité est installée."""
    try:
        if not tr or not actif():
            return tr
        p = prop if prop is not None else trident.lire()
        if not p:
            return tr
        L = trident._lignes(p, genre, tid, ids_dl)["fusions"]
        f = info(L[0], maintenant) if L else None
        if f:
            tr = dict(tr, fusion=f)
    except Exception:
        pass
    return tr


def _ecrire(doc):
    """Écriture atomique (contrat § 3) : .<id>.json.tmp caché, O_EXCL, 0660, puis os.replace."""
    corps = json.dumps(doc, ensure_ascii=False, separators=(", ", ": ")).encode("utf-8")
    if len(corps) > MAX_OCTETS:
        raise OSError("demande trop grosse")
    rep = demandes_dir()
    tmp = os.path.join(rep, ".%s.json.tmp" % doc["id"])
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
    try:
        os.fchmod(fd, 0o660)
        with os.fdopen(fd, "wb") as f:
            f.write(corps)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, os.path.join(rep, doc["id"] + ".json"))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def deposer(dl, maintenant=None):
    """-> (code HTTP, corps). Un seul fichier écrit au plus."""
    if not actif():
        return 200, {"ok": False, "absent": True, "message": "La fusion depuis la page n'est pas encore installée sur la station."}
    if not isinstance(dl, str) or not RX_DL.match(dl):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    p = proposition(dl)
    if not p:
        return 200, {"ok": False, "refuse": True, "message": "Cette fusion n'est plus proposée : la station revérifie toutes les 30 minutes."}
    ligne, champ, val = p
    with _LOCK:
        oublier()
        e = etat_pour(ligne["download_id"], champ, val, maintenant)
        if e and e.get("etat") in ACTIFS:
            return 200, {"ok": True, "deja": True, "fusion": info(ligne, maintenant),
                         "message": "Déjà fusionné." if e.get("etat") == "fait" else "Fusion déjà demandée : la station s'en occupe."}
        try:
            n = len([x for x in os.listdir(demandes_dir()) if not x.startswith(".")])
        except OSError:
            return 502, {"ok": False, "message": "Service indisponible pour l'instant."}
        if n >= MAX_EN_ATTENTE:
            return 200, {"ok": False, "refuse": True, "message": "Trop de demandes en attente de la station : réessaie dans quelques minutes."}
        now = time.time() if maintenant is None else maintenant
        doc = {"id": "%s-%s" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), secrets.token_hex(3)),
               "download_id": ligne["download_id"], champ: val,
               "demande_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "origine": "page"}
        try:
            _ecrire(doc)
        except OSError as x:
            log("écriture de la demande impossible : %s" % type(x).__name__)
            return 502, {"ok": False, "message": "Service indisponible pour l'instant."}
        oublier()
    log("demande %s déposée (%s %s)" % (doc["id"], champ, val))
    return 200, {"ok": True, "id": doc["id"], "fusion": info(ligne, maintenant),
                 "message": "Fusion demandée : la station vérifie puis fusionne, cela prend plusieurs minutes."}


def enfants(h, c=None):
    """Vrai pour tout profil autre que Parent : cookie ou identifiant Enfants, profil déclaré enfant, ou autre profil du foyer."""
    if h.profil_impose() == "enfants" or (isinstance(c, dict) and c.get("profil") not in (None, "parent")):
        return True
    f = sys.modules.get("foyer")
    try:
        q = f.qui() if f else None
    except Exception:
        q = None
    return q not in (None, "parent")


def route(h, meth, chemin):
    """-> True si la requête a été traitée (appelé par serveur.do_POST / do_GET)."""
    if chemin != ROUTE:
        return False
    if not h.exiger_web():
        return True
    if meth != "POST":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if h.headers.get("X-Requested-With") != "demandes" or "json" not in h.headers.get("Content-Type", "") or not h.origine_ok():   # C-1
        h.envoyer(403, {"ok": False, "message": "requête refusée"})
        return True
    try:
        c = h.corps_json(maxi=MAX_OCTETS)
    except ValueError:
        c = None
    if not isinstance(c, dict):
        h.envoyer(400, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    if enfants(h, c):
        h.envoyer(200, {"ok": False, "refuse": True, "enfants": True, "message": MSG_ENFANTS})
        return True
    code, corps = deposer(c.get("download_id"))
    h.envoyer(code, corps)
    return True
