# -*- coding: utf-8 -*-
"""calibration : écran de mesure de la barre de son (calibration-son-20261231), module de media-demandes (stdlib seule). PAS ENCORE BRANCHÉ :
serveur.py appartient à la session de la page ; les 3 lignes à y ajouter sont décrites dans le rapport de la branche
amelioration/calibration-son-20261231. Tant qu'il n'est pas branché, l'écran garde son bouton « Lancer la voie » désactivé (« bientôt »).

Routes (identifiants web ; POST : mêmes contrôles anti-CSRF que /w/tv) :
  GET  /calibration.html, /calibration.js   écran de mesure (jamais pour le profil Enfants)
  GET  /w/calibration/etat                  {ok, route: true, signaux: bool, voies: [...]} : l'écran n'active le bouton que si tout est prêt
  POST /w/calibration/jouer {voie}          Player.Open du signal de test de la voie sur la box (JSON-RPC)

Gardes de jouer() (toutes, dans cet ordre ; le moindre doute = refus, rien n'est envoyé) :
  1. profil Enfants (page ou box) : jamais ;
  2. de 02:30 (compris) à 04:45 (exclu), heure locale : jamais (chaîne de nuit) ;
  3. voie dans la liste fermée ; fichier présent et conforme au manifeste (signaux fabriqués par scripts/calibration/fabriquer-signaux.py) ;
  4. KODI-VERROU : libre ET vérifiable (dossier visible) ; sinon refus ;
  5. box : pas en pause d'absence, joignable, aucune lecture en cours (pause comprise), profil de la box différent d'Enfants ;
  6. au plus une demande toutes les 3 s.
Le chemin envoyé à la box ne vient JAMAIS du client : smb://<station>/media/calibration-son/<nom de la liste fermée>.

Hors du conteneur (le jour J, sur la station, sans attendre le branchement) :
  python3 -I config/demandes/app/calibration.py --simuler FC | --appliquer FC
  -> mêmes gardes ; KODI-VERROU (/srv/media-stack/KODI-VERROU) est PRIS le temps de l'ordre puis rendu ; JSON-RPC par outils/box/kodi-rpc.py."""
import contextlib, json, os, sys, threading, time

E = os.environ
APP = os.path.dirname(os.path.abspath(__file__))
DOSSIER = E.get("CALIBRATION_DIR", "/data/library/calibration-son")            # vu par la page (montage en lecture seule)
SMB = E.get("CALIBRATION_SMB", "smb://10.0.0.10/media/calibration-son")       # vu par la box
# KODI-VERROU n'est pas visible dans media-demandes aujourd'hui : chemin à monter (voir le rapport). Dossier absent = garde invérifiable = refus.
VERROU = E.get("CALIBRATION_KODI_VERROU", "/pile-verrou/KODI-VERROU")
NUIT = (2 * 60 + 30, 4 * 60 + 45)            # [02:30, 04:45[
VOIES = {"FL": "voie-FL.mkv", "FR": "voie-FR.mkv", "FC": "voie-FC.mkv", "LFE": "voie-LFE.mkv", "BL": "voie-BL.mkv", "BR": "voie-BR.mkv",
         "SL": "voie-SL.mkv", "SR": "voie-SR.mkv", "TOUT": "toutes-voies.mkv", "SYNCHRO": "synchro.mkv"}
ECART_MIN = 3.0
_V = threading.Lock()
_DER = {"t": 0.0}


class Refus(Exception):
    pass


def mod(nom):
    return sys.modules.get(nom)


# ---------------------------------------------------------------- gardes (pures autant que possible : essayées avec un faux Kodi)
def de_nuit(maintenant=None):
    t = time.localtime(maintenant if maintenant is not None else time.time())
    m = t.tm_hour * 60 + t.tm_min
    return NUIT[0] <= m < NUIT[1]


def manifeste(dossier=None):
    try:
        with open(os.path.join(dossier or DOSSIER, "manifeste.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def signal_present(voie, dossier=None):
    """Le fichier de la voie existe et a la taille notée au manifeste (pas de sha256 ici : 30 s de vidéo à relire à chaque appui)."""
    d = dossier or DOSSIER
    man = manifeste(d)
    nom = VOIES.get(voie)
    if not man or not nom:
        return False
    info = (man.get("fichiers") or {}).get(nom) or {}
    try:
        return os.path.getsize(os.path.join(d, nom)) == info.get("octets")
    except OSError:
        return False


def verrou_libre(chemin=None):
    """True : dossier du verrou visible et pas de KODI-VERROU. False : verrou tenu. None : invérifiable."""
    c = chemin or VERROU
    if not os.path.isdir(os.path.dirname(c)):
        return None
    return not os.path.lexists(c)


def jouer(voie, profil, rpc, absente=lambda: False, maintenant=None, dossier=None, verrou=None, autour=None):
    """-> {ok, message}. rpc(methode, params, delai) : JSON-RPC de la box (tv.rpc dans le conteneur, kodi-rpc.py sur la station).
    autour() : gestionnaire de contexte autour des échanges avec la box (sur la station : prise de KODI-VERROU ; lève Refus s'il est pris)."""
    try:
        if profil == "enfants":
            raise Refus("Pas pour le profil Enfants.")
        if de_nuit(maintenant):
            raise Refus("La box travaille de 02:30 à 04:45 : réessaie après 04:45.")
        voie = str(voie or "").upper()
        if voie not in VOIES:
            raise Refus("Voie inconnue.")
        if not signal_present(voie, dossier):
            raise Refus("Les signaux de test ne sont pas encore fabriqués sur la station.")
        v = verrou_libre(verrou)
        if v is None:
            raise Refus("Le verrou de la box n'est pas lisible d'ici : rien n'est lancé.")
        if v is False:
            raise Refus("Une tâche travaille sur la box (verrou) : réessaie dans quelques minutes.")
        if absente():
            raise Refus("La box est en pause d'absence.")
        with _V:
            if time.time() - _DER["t"] < ECART_MIN:
                raise Refus("Un instant : la voie précédente vient d'être lancée.")
            _DER["t"] = time.time()
        with (autour or contextlib.nullcontext)():
            return _box(voie, rpc)
    except Refus as e:
        return {"ok": False, "voie": voie if isinstance(voie, str) else None, "message": str(e)}


def _box(voie, rpc):
    """Gardes qui interrogent la box, puis l'ordre de lecture (chemin de la liste fermée)."""
    try:
        joueurs = rpc("Player.GetActivePlayers", None, 3)
        prof = str((rpc("Profiles.GetCurrentProfile", None, 3) or {}).get("label") or "")
    except Exception:  # noqa: BLE001
        raise Refus("La box ne répond pas.")
    if joueurs is None or joueurs:
        raise Refus("Une lecture est en cours sur la box (pause comprise) : arrête-la d'abord.")
    if not prof or "enfant" in prof.lower():
        raise Refus("Le profil de la box est Enfants (ou inconnu) : rien n'est lancé.")
    try:
        rpc("Player.Open", {"item": {"file": "%s/%s" % (SMB.rstrip("/"), VOIES[voie])}}, 10)
    except Exception:  # noqa: BLE001
        raise Refus("La box a refusé la lecture du signal.")
    return {"ok": True, "voie": voie, "message": "Signal « %s » lancé sur la box." % voie}


def etat(dossier=None):
    man = manifeste(dossier)
    return {"ok": True, "route": True, "signaux": bool(man) and all(signal_present(v, dossier) for v in VOIES),
            "voies": sorted(VOIES), "fabrique_le": (man or {}).get("fabrique_le")}


# ---------------------------------------------------------------- routes (branchées par serveur.py)
def _enfants(h, corps=None):
    if (corps or {}).get("profil") == "enfants":
        return True
    fe = mod("filtre_enfants")
    try:
        return bool(fe.actif(h)) if fe else h.profil_impose() == "enfants"
    except Exception:  # noqa: BLE001
        return True


def route(h, meth, chemin):
    """-> True si traité."""
    if chemin in ("/calibration.html", "/calibration.js") and meth == "GET":
        if not h.exiger_web():
            return True
        if _enfants(h):
            h.envoyer(403, "<!DOCTYPE html><meta charset=utf-8><p>Pas pour le profil Enfants.</p>", "text/html")
            return True
        nom = chemin.lstrip("/")
        with open(os.path.join(APP, nom), "rb") as f:
            h.envoyer(200, f.read(), "text/html" if nom.endswith(".html") else "text/javascript")
        return True
    if chemin not in ("/w/calibration/etat", "/w/calibration/jouer"):
        return False
    if not h.exiger_web():
        return True
    tv = mod("tv")
    try:
        if chemin == "/w/calibration/etat" and meth == "GET":
            h.envoyer(200, {"ok": False, "message": "Pas pour le profil Enfants."} if _enfants(h) else etat())
            return True
        if chemin != "/w/calibration/jouer" or meth != "POST" or not (tv and tv.csrf_ok(h)):
            h.envoyer(403 if meth == "POST" else 405, {"ok": False, "message": "requête refusée"})
            return True
        c = h.corps_json() or {}
        profil = "enfants" if _enfants(h, c) else "parent"
        h.envoyer(200, jouer(c.get("voie"), profil, lambda m, p, d: tv.rpc(m, p, d), absente=tv.absente))
    except Exception as e:  # noqa: BLE001
        t = mod("telecommande")
        try:
            t.log("calibration %s : %s" % (chemin, type(e).__name__)) if t else None
        except Exception:  # noqa: BLE001
            pass
        h.envoyer(502, {"ok": False, "message": "service indisponible pour l'instant"})
    return True


# ---------------------------------------------------------------- sur la station (jour J, hors conteneur)
def _station(argv):
    if len(argv) != 3 or argv[1] not in ("--simuler", "--appliquer") or argv[2].upper() not in VOIES:
        print("usage : calibration.py --simuler|--appliquer <%s>" % "|".join(sorted(VOIES)), file=sys.stderr)
        return 2
    pile = E.get("MEDIA_STACK_RACINE", "/srv/media-stack")
    sys.path.insert(0, os.path.join(pile, "scripts"))
    dossier = E.get("CALIBRATION_DIR", "/srv/media/library/calibration-son")
    verrou = os.path.join(pile, "KODI-VERROU")
    absente = lambda: os.path.exists(os.path.join(pile, "config", "BOX-ABSENTE"))   # noqa: E731
    if argv[1] == "--simuler":
        envoi = []

        def faux(m, p, d):
            envoi.append(m)
            return [] if m == "Player.GetActivePlayers" else ({"label": "(simulation)"} if m.startswith("Profiles") else None)
        r = jouer(argv[2], "parent", faux, absente=absente, dossier=dossier, verrou=verrou)
        print("SIMULATION (rien envoyé à la box ; box supposée libre) : %s%s" % (r["message"], " ; ordres qui partiraient : %s" % ", ".join(envoi) if envoi else ""))
        return 0 if r["ok"] else 1
    import importlib.util
    import kodi_verrou
    sp = importlib.util.spec_from_file_location("kodi_rpc", os.path.join(pile, "outils", "box", "kodi-rpc.py"))
    kr = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(kr)

    def rpc(m, p, d):
        r = kr.rpc(m, p, d)
        if "error" in r:
            raise RuntimeError("erreur JSON-RPC")
        return r.get("result")
    @contextlib.contextmanager
    def autour():
        with kodi_verrou.tenu("calibration-son", "Player.Open signal de test", ch=verrou) as t:
            if not t:
                raise Refus("KODI-VERROU tenu (%s) : rien fait" % kodi_verrou.porteur(verrou))
            yield
    r = jouer(argv[2], "parent", rpc, absente=absente, dossier=dossier, verrou=verrou, autour=autour)
    print(r["message"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(_station(sys.argv))
