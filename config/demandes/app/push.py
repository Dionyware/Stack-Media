# -*- coding: utf-8 -*-
"""push : notifications de l'application sur le téléphone, côté page (push-20261225 ; stdlib seule, chargé par serveur.py).
La page ne chiffre et n'envoie RIEN : elle range l'abonnement donné par le navigateur (un fichier par profil et par appareil), les
préférences du profil et les demandes d'essai ; l'envoi est fait par la station (scripts/push/). Contrat : plan/ia-autour-20261225/push/CONTRAT.md.

Routes (toutes derrière exiger_web ; écritures : JSON, X-Requested-With: demandes, origine sur liste blanche) :
  GET  /w/push/etat?appareil=<id>   -> {ok, disponible, cle, abonne, appareils, non_lus, preferences}
  POST /w/push/abonner              {abonnement: <PushSubscription.toJSON()>} -> {ok, appareil}
  POST /w/push/desabonner           {appareil}
  POST /w/push/essai                {appareil?} : « M'envoyer un essai » pour le profil en cours (une fois par minute et par profil ;
                                    cet appareil s'il est abonné, sinon les appareils abonnés du profil ; simulé sous X-Essai-Navigateur)
  POST /w/push/preferences          {types, sonner, calme, resume} : fusionné dans les préférences du profil
Profil Enfants : jamais d'abonnement, jamais de clé rendue. Abonnement accepté seulement depuis l'adresse HTTPS et vers le service de
notifications d'Apple. Toutes les dates sont des nombres (epoch)."""
import hashlib, json, os, re, sys, threading, time, urllib.parse

E = os.environ
RACINE = os.path.dirname(E.get("DEMANDES_ETAT", "/data/etat.db"))
DOSSIER = os.path.join(RACINE, "push")
NOTIFS = os.path.join(RACINE, "intelligence", "notifications")
HOTE_OK = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.push\.apple\.com$")
ID_OK = re.compile(r"^[0-9a-f]{16}$")
PROFIL_OK = re.compile(r"^[a-z][a-z0-9-]{1,23}$")
B64_OK = re.compile(r"^[A-Za-z0-9_-]{16,200}=*$")
HEURE_OK = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TYPES = ("sortie", "episode", "arrivee", "montee", "probleme", "info", "date", "annonce", "nuit", "ensemble", "pas_pret")   # « ensemble » : Choisir ensemble (finitions 26/12) ; « pas_pret » : vague 3, lot 15
PREFS_DEFAUT = {"types": {"sortie": True, "episode": True, "arrivee": True, "montee": True, "probleme": True, "info": False, "date": True, "annonce": True, "nuit": True,
                          "ensemble": True, "pas_pret": True},
                "calme": {"debut": "23:00", "fin": "07:30"},
                "sonner": {"sortie": True, "episode": True, "arrivee": False, "montee": False, "probleme": True, "info": False, "date": False, "annonce": False, "nuit": False,
                           "ensemble": True, "pas_pret": False},
                "resume": {"actif": True, "heure": "07:30"}}
MAX_APPAREILS = 6
# revue-code 29/12 (constat 14) : le serveur traite chaque requête dans son fil ; lecture, fusion et écriture d'un même fichier se font sous ce verrou
VERROU = threading.RLock()


def _lire(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, type(defaut)) else defaut
    except (OSError, ValueError, RecursionError):
        return defaut


def _epoch(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 1e11 else 0


def _ecrire(chemin, d, mode=0o600):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = "%s.tmp%d-%d" % (chemin, os.getpid(), threading.get_ident())      # constat 14 : un fichier temporaire par fil (avant : commun à tous les fils)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, chemin)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _dossier(profil):
    return os.path.join(DOSSIER, "abonnements", profil)


def _appareils(profil):
    try:
        return sorted(n[:-5] for n in os.listdir(_dossier(profil)) if n.endswith(".json") and ID_OK.match(n[:-5]))
    except OSError:
        return []


def preferences(profil):
    d = _lire(os.path.join(NOTIFS, "preferences", profil + ".json"), {})
    p = {}
    for bloc, defaut in PREFS_DEFAUT.items():
        lu = d.get(bloc) if isinstance(d.get(bloc), dict) else {}
        p[bloc] = {k: (lu[k] if type(lu.get(k)) is type(v) else v) for k, v in defaut.items()}
    n_ = sys.modules.get("notifs")        # vague 3, lot 13 (constat 4) : sans fichier, les réglages montrent les défauts du profil
    if not d and n_ and hasattr(n_, "par_defaut"):
        for k in n_.par_defaut(profil):
            p["types"][k] = p["sonner"][k] = False
    return p


def regler(profil, c, maintenant=None):
    with VERROU:      # constat 14
        return _regler(profil, c, maintenant)


def _regler(profil, c, maintenant=None):
    """Fusionne les réglages reçus dans les préférences du profil (champs inconnus ignorés, les autres champs du fichier gardés)."""
    chemin = os.path.join(NOTIFS, "preferences", profil + ".json")
    d = _lire(chemin, {})
    p = preferences(profil)
    for bloc in ("types", "sonner"):
        for k, v in (c.get(bloc) or {}).items() if isinstance(c.get(bloc), dict) else ():
            if k in TYPES and isinstance(v, bool):
                p[bloc][k] = v
    for bloc, cles in (("calme", ("debut", "fin")), ("resume", ("heure",))):
        for k in cles:
            v = (c.get(bloc) or {}).get(k) if isinstance(c.get(bloc), dict) else None
            if isinstance(v, str) and HEURE_OK.match(v):
                p[bloc][k] = v
    if isinstance(c.get("resume"), dict) and isinstance(c["resume"].get("actif"), bool):
        p["resume"]["actif"] = c["resume"]["actif"]
    for k in TYPES:                       # un type qui sonne est forcément affiché dans le centre
        if p["sonner"][k]:
            p["types"][k] = True
    d.update(p, profil=profil, quand=int(maintenant or time.time()))
    _ecrire(chemin, d, 0o644)
    return 200, {"ok": True, "preferences": p}


def _adresse():
    """Adresse sécurisée de l'application (celle qui convient à l'iPhone), d'après les noms admis par la page ; "" si inconnue."""
    for x in E.get("DEMANDES_HOTES_SUPP", "").split(","):
        x = x.strip().lower()
        if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net:8484", x):
            return "https://" + x
    return ""


def etat(profil, enfant, appareil):
    if enfant or not PROFIL_OK.match(profil or ""):
        return {"ok": True, "disponible": False, "raison": "enfant" if enfant else "profil"}
    cle = _lire(os.path.join(DOSSIER, "cle-publique.json"), {}).get("cle")
    liste = _appareils(profil)
    journal = _lire(os.path.join(NOTIFS, profil + ".json"), {})
    return {"ok": True, "disponible": bool(cle), "cle": cle or "", "abonne": bool(appareil) and appareil in liste, "appareils": len(liste),
            "adresse": _adresse(), "non_lus": journal.get("non_lus") if isinstance(journal.get("non_lus"), int) else 0, "preferences": preferences(profil)}


def abonner(profil, enfant, abo, origine, maintenant=None):
    with VERROU:      # constat 14
        return _abonner(profil, enfant, abo, origine, maintenant)


def _abonner(profil, enfant, abo, origine, maintenant=None):
    if enfant:
        return 403, {"ok": False, "message": "Pas de notifications sur le profil Enfants."}
    if not PROFIL_OK.match(profil or ""):
        return 400, {"ok": False, "message": "Profil inconnu."}
    if not str(origine or "").lower().startswith("https://"):
        return 400, {"ok": False, "message": "Ouvre l'application depuis son adresse sécurisée pour activer les notifications."}
    abo = abo if isinstance(abo, dict) else {}
    adresse, cles = str(abo.get("endpoint") or ""), abo.get("keys") if isinstance(abo.get("keys"), dict) else {}
    try:
        u = urllib.parse.urlsplit(adresse)
        bon = u.scheme == "https" and not u.username and u.port in (None, 443) and HOTE_OK.match((u.hostname or "").lower()) and len(adresse) < 2000
    except ValueError:
        bon = False
    if not bon or not B64_OK.match(str(cles.get("p256dh") or "")) or not B64_OK.match(str(cles.get("auth") or "")):
        return 400, {"ok": False, "message": "Cet appareil ne peut pas recevoir les notifications de l'application."}
    appareil = hashlib.sha256(adresse.encode()).hexdigest()[:16]
    liste = _appareils(profil)
    if appareil not in liste and len(liste) >= MAX_APPAREILS:
        return 409, {"ok": False, "message": "Trop d'appareils pour ce profil : désactive les notifications sur un ancien appareil."}
    chemin = os.path.join(_dossier(profil), appareil + ".json")
    ancien = _lire(chemin, {})
    t = int(maintenant or time.time())
    _ecrire(chemin, {"profil": profil, "endpoint": adresse, "cles": {"p256dh": cles["p256dh"], "auth": cles["auth"]},
                     "origine": origine.rstrip("/"), "cree": ancien.get("cree", t), "vu": t})
    return 200, {"ok": True, "appareil": appareil}


def desabonner(profil, appareil):
    if not PROFIL_OK.match(profil or "") or not ID_OK.match(str(appareil or "")):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    try:
        os.remove(os.path.join(_dossier(profil), appareil + ".json"))
    except OSError:
        pass
    return 200, {"ok": True}


def essai(profil, enfant, appareil, maintenant=None, simuler=False):
    with VERROU:      # constat 14
        return _essai(profil, enfant, appareil, maintenant, simuler)


def _essai(profil, enfant, appareil, maintenant=None, simuler=False):
    """« M'envoyer un essai » (idees-vague2-a, 26/12) : pour le profil en cours SEULEMENT, une fois par minute au plus (par profil).
    Vers cet appareil s'il est abonné, sinon vers les appareils abonnés du profil. simuler=True : tout est vérifié, rien n'est écrit."""
    if enfant or not PROFIL_OK.match(profil or ""):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    if appareil and not ID_OK.match(str(appareil)):
        return 400, {"ok": False, "message": "Cette demande n'a pas été comprise."}
    liste = _appareils(profil)
    cibles = [appareil] if appareil and appareil in liste else liste
    if not cibles:
        if simuler:      # essai de navigateur : aucun abonnement réel n'existe, on dit ce qui se passerait
            return 200, {"ok": True, "simule": True, "message": "Essai simulé : aucune notification envoyée."}
        return 404, {"ok": False, "message": "Active d'abord les notifications sur cet appareil."}
    t = int(maintenant or time.time())
    dernier = os.path.join(DOSSIER, "essais-derniers", "%s.json" % profil)   # hors du dossier « essais », que la station surveille
    reste = 60 - (t - _epoch(_lire(dernier, {}).get("quand")))
    if reste > 0:
        return 429, {"ok": False, "message": "Un essai vient d'être demandé : réessaie dans %d s." % reste, "attendre": reste}
    if simuler:
        return 200, {"ok": True, "simule": True, "message": "Essai simulé : aucune notification envoyée.", "appareils": len(cibles)}
    _ecrire(dernier, {"quand": t})
    for a in cibles:
        _ecrire(os.path.join(DOSSIER, "essais", "%s--%s.json" % (profil, a)), {"profil": profil, "appareil": a, "quand": t})
    return 200, {"ok": True, "message": "Essai demandé : la notification arrive dans la minute." if len(cibles) == 1 else
                 "Essai demandé : la notification arrive dans la minute sur tes %d appareils." % len(cibles), "appareils": len(cibles)}


def prevenir_soiree(profil, soiree_id, par_nom, nombre, maintenant=None, simuler=False):
    """« Choisir ensemble » (finitions du 26/12) : une demande de notification pour l'autre adulte, UNE par tirage (fichier nommé par le tirage,
    jamais réécrit). L'envoi est fait par la station (push_lib.soirees), selon les réglages du profil (type « ensemble »).
    simuler=True ou NTFY_ESSAI=1 : rien n'est écrit. -> "depose" | "deja" | "simule" | "" (refus)."""
    if not PROFIL_OK.match(profil or "") or not re.fullmatch(r"[0-9a-f]{6,32}", str(soiree_id or "")):
        return ""
    f = sys.modules.get("foyer")
    try:
        if f and f.enfant(profil):
            return ""
    except Exception:
        return ""
    if simuler or E.get("NTFY_ESSAI") == "1":
        return "simule"
    chemin = os.path.join(DOSSIER, "ensemble", "soiree-%s--%s.json" % (soiree_id, profil))
    if os.path.exists(chemin):
        return "deja"
    _ecrire(chemin, {"profil": profil, "id": "soiree-%s" % soiree_id, "titre": "Choisir ensemble",
                     "phrase": "%s a tiré %d idées pour ce soir. À toi de voter." % (str(par_nom or "")[:24] or "L'autre adulte", int(nombre or 0)),
                     "lien": "#choisir-ensemble", "quand": int(maintenant or time.time())}, 0o644)
    return "depose"


def route(h, meth, chemin):
    """/w/push/* -> True si traité."""
    if not chemin.startswith("/w/push/"):
        return False
    if not h.exiger_web():
        return True
    import foyer
    profil = foyer.qui() or "parent"
    enfant = h.profil_impose() == "enfants" or foyer.enfant(profil)
    if meth == "GET" and chemin == "/w/push/etat":
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
        appareil = q.get("appareil", "")
        h.envoyer(200, etat(profil, enfant, appareil if ID_OK.match(appareil) else ""))
        return True
    if meth != "POST" or chemin not in ("/w/push/abonner", "/w/push/desabonner", "/w/push/essai", "/w/push/preferences"):
        return False
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, {"ok": False, "message": "Cette demande n'a pas été comprise."})
        return True
    c = h.corps_json() or {}
    if enfant:
        h.envoyer(403, {"ok": False, "message": "Pas de notifications sur le profil Enfants."})
    elif chemin == "/w/push/essai":       # idees-vague2-a : simulé sous l'en-tête d'essai (vérifié, rien d'écrit, aucun envoi)
        h.envoyer(*essai(profil, enfant, c.get("appareil") or "", simuler=h.headers.get("X-Essai-Navigateur") == "1"))
    elif h.headers.get("X-Essai-Navigateur") == "1":      # essai de navigateur : aucun abonnement, aucun réglage, aucun envoi demandé
        h.envoyer(200, {"ok": False, "message": "Essai : rien n'est enregistré."})
    elif chemin == "/w/push/abonner":
        h.envoyer(*abonner(profil, enfant, c.get("abonnement"), h.headers.get("Origin") or ""))
    elif chemin == "/w/push/desabonner":
        h.envoyer(*desabonner(profil, c.get("appareil")))
    else:
        h.envoyer(*regler(profil, c))
    return True
