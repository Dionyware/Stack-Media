# -*- coding: utf-8 -*-
"""Données de « Mon bilan » : la station (GET /api/bilan-box), sinon la dernière réponse gardée pour ce profil. Aucun calcul de « vu » ici.
Aucun jeton : comme « Qui regarde ? », seule l'adresse (service_url) est lue dans les réglages de « Mes demandes »."""
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ROUTE = "/api/bilan-box"
DOSSIER = "special://profile/addon_data/plugin.video.mon.bilan/"
CFG_HOME = "special://masterprofile/profiles/home/addon_data/plugin.video.mes.demandes/settings.xml"
DELAI, DELAI_LECTURE, MUETTE_S = 4, 2, 60
ID = re.compile(r"[a-z][a-z0-9-]{1,23}")


def log(m, niveau=xbmc.LOGINFO):
    xbmc.log("[plugin.video.mon.bilan] " + m, niveau)


def accueil():
    return xbmcgui.Window(10000)


# ---------------------------------------------------------------- profil et adresse
def profil_local():
    """-> (identifiant ou "", enfant). Profil Kodi « Enfants » d'abord, puis ce que « Qui regarde ? » affiche (s'il est posé)."""
    nom = (xbmc.getInfoLabel("System.ProfileName") or "").lower()
    if "enfant" in nom or "kids" in nom:
        return "enfants", True
    f = accueil()
    pid = f.getProperty("QuiRegarde.Id")
    return (pid, f.getProperty("QuiRegarde.Enfant") == "1") if ID.fullmatch(pid) else ("", False)


def adresse():
    v = ""
    try:
        v = xbmcaddon.Addon("plugin.video.mes.demandes").getSetting("service_url")
    except Exception:
        pass
    if not v:                                                 # profil Kodi « Enfants » : réglages du profil home, en lecture seule
        try:
            for x in ET.parse(xbmcvfs.translatePath(CFG_HOME)).getroot().iter("setting"):
                if x.get("id") == "service_url":
                    v = x.get("value") or x.text or ""
        except Exception:
            pass
    v = (v or "").strip().rstrip("/")
    return v if re.match(r"https?://[^/\s]+", v) else ""


# ---------------------------------------------------------------- contrôle de la réponse
def propre(d, pid, enfant):
    """Réponse contrôlée, ou None. Pour un enfant : la station doit dire « enfant », et chaque titre doit porter enfants = true."""
    if not isinstance(d, dict) or d.get("ok") is not True or not ID.fullmatch(str(d.get("profil") or "")):
        return None
    if (pid and d["profil"] != pid) or (enfant and d.get("enfant") is not True):
        return None
    e = d.get("enfant") is True

    def titres(cle):
        return [x for x in d.get(cle) or [] if isinstance(x, dict) and x.get("genre") in ("movie", "tv") and isinstance(x.get("tmdb"), int)
                and (not e or x.get("enfants") is True)]
    return dict(d, enfant=e, en_cours=titres("en_cours"), entiers=titres("entiers"))


# ---------------------------------------------------------------- cache (un fichier par profil)
def _fichier(nom):
    return os.path.join(xbmcvfs.translatePath(DOSSIER), nom + ".json")


def _lire(nom):
    try:
        with open(_fichier(nom), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _garder(nom, d):
    try:
        f = _fichier(nom)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f + ".tmp", "w", encoding="utf-8") as h:
            json.dump(d, h, ensure_ascii=False)
        os.replace(f + ".tmp", f)
    except OSError as e:
        log("cache non écrit : %s" % type(e).__name__, xbmc.LOGWARNING)


def du_cache(pid, enfant):
    """Dernière réponse gardée. Profil inconnu ici : le dernier que la station a donné."""
    if not pid:
        der = _lire("dernier")
        pid = str((der if isinstance(der, dict) else {}).get("profil") or "")
    return propre(_lire("profil-" + pid), pid, enfant) if ID.fullmatch(pid) else None


# ---------------------------------------------------------------- station
def demander(pid, delai):
    """-> réponse brute ; lève OSError ou ValueError."""
    base = adresse()
    if not base:
        raise OSError("adresse de la station absente")
    req = urllib.request.Request(base + ROUTE, headers={"Accept": "application/json", "User-Agent": "kodi-mon-bilan/1.0"})
    if pid:
        req.add_header("X-Profil", pid)
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read(4 << 20).decode("utf-8"))


def muette():
    try:
        return 0 <= time.time() - float(accueil().getProperty("MonBilan.Muette") or 0) < MUETTE_S
    except ValueError:
        return False


def charger(delai=DELAI):
    """-> (données ou None, fraîches, raison). Station muette : pas de nouvel essai avant une minute, pour ne pas attendre à chaque écran.
    La station dit qui regarde ; la box n'impose son avis que pour un enfant (ce qu'elle affiche peut avoir une minute de retard)."""
    pid, enfant = profil_local()
    raison = "Station éteinte ou injoignable"
    if not muette():
        try:
            force = pid if enfant else ""
            d = propre(demander(force, delai), force, enfant)
            if d:
                accueil().clearProperty("MonBilan.Muette")
                _garder("profil-" + d["profil"], d)
                _garder("dernier", {"profil": d["profil"]})
                return d, True, ""
            raison = "Réponse de la station inutilisable pour ce profil"
        except urllib.error.HTTPError as e:                   # elle répond : pas muette
            raison = "La station ne propose pas encore le bilan" if e.code == 404 else "La station a répondu par une erreur (%d)" % e.code
        except (OSError, ValueError, http.client.HTTPException) as e:
            accueil().setProperty("MonBilan.Muette", str(time.time()))
            log("station : %s" % type(e).__name__, xbmc.LOGWARNING)
    return du_cache(pid, enfant), False, raison


# ---------------------------------------------------------------- où reprendre
def heure_kodi(s):
    """« 2026-12-27 21:40:00 » -> epoch (sans strptime : il échoue au second passage dans Kodi)."""
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d):(\d\d)", s or "")
    return time.mktime(tuple(int(x) for x in m.groups()) + (0, 0, -1)) if m else 0


def position(pos, t, fraiche, kodi_pos, kodi_t, maintenant):
    """Seconde de reprise. La station décide : elle connaît le profil, Kodi n'a qu'un point par titre. Celui de Kodi sert s'il dit la même chose
    (plus précis), ou si la station ne peut pas encore savoir : lecture arrêtée il y a moins de 3 min, ou données gardées plus vieilles."""
    if not pos:
        return kodi_pos
    if kodi_pos and abs(kodi_pos - pos) <= 120:
        return kodi_pos
    if kodi_t > (t or 0) + 180 and (not fraiche or maintenant - kodi_t < 180):
        return kodi_pos
    return pos
