# -*- coding: utf-8 -*-
"""plugin.video.bandes.annonces : résout une bande-annonce TMDb via le service media-trailers de la station et la lit.
Appel : plugin://plugin.video.bandes.annonces/?tmdb=<id>&type=movie|tv[&yt=<idYouTube>][&lang=fr]   (ou &pid=movie.<id> / tv.<id> : forme de TMDb Helper)
       plugin://plugin.video.bandes.annonces/?yt=<idYouTube>   (sans tmdb : CETTE vidéo exactement ; liste « Autres vidéos », 1.0.7)
Config : special://masterprofile/addon_data/plugin.video.bandes.annonces/config.json (profil maître ou profil courant)  {"url": "http://10.0.0.10:8485", "token": "..."}  (600, jamais journalisé)."""
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

ADDON = xbmcaddon.Addon()
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else -1
NOM = "Bandes-annonces"


class PasDeRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def log(m):
    xbmc.log("[plugin.video.bandes.annonces] " + m, xbmc.LOGINFO)


def config():
    # profil « home » de la box : special://profile pointe vers userdata/profiles/home ; le fichier est posé dans userdata/addon_data (profil maître)
    for base in ("special://profile", "special://masterprofile"):
        p = xbmcvfs.translatePath(base + "/addon_data/plugin.video.bandes.annonces/config.json")
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    raise OSError("config.json introuvable")


def echec(msg):
    log("échec : " + msg)
    xbmcgui.Dialog().notification(NOM, msg, xbmcgui.NOTIFICATION_WARNING, 5000)
    if HANDLE >= 0:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


def video_servie(location):
    """Identifiant YouTube de l'adresse /v/<id>.mp4 renvoyée par la station (ou "")."""
    m = re.search(r"/v/([A-Za-z0-9_-]{11})\.mp4", location or "")
    return m.group(1) if m else ""


def en_cache(opener, url, exact=""):
    """HEAD /trailer : vrai si la station a déjà la vidéo (302). 204, erreur ou délai : faux (le GET qui suit tranchera).
    exact : identifiant attendu (vidéo « autre ») ; un 302 vers une autre vidéo compte comme « pas en cache »."""
    try:
        opener.open(urllib.request.Request(url, method="HEAD"), timeout=5)
        return False
    except urllib.error.HTTPError as e:
        return e.code in (301, 302, 303, 307) and (not exact or video_servie(e.headers.get("Location")) == exact)
    except Exception:  # noqa
        return False


def main():
    q = {k: v[0] for k, v in urllib.parse.parse_qs(sys.argv[2][1:] if len(sys.argv) > 2 else "").items()}
    pid = q.get("pid", "")                      # « movie.603 » ou « tv.1399 » (TMDb Helper)
    if "." in pid:
        q.setdefault("type", pid.split(".")[0]); q.setdefault("tmdb", pid.split(".", 1)[1])
    params = {k: q[k] for k in ("tmdb", "type", "yt", "lang") if q.get(k)}
    if not params.get("tmdb") and not params.get("yt"):
        return echec("Aucune bande-annonce demandée")
    try:
        c = config()
        base, token = c["url"].rstrip("/"), c["token"]
    except (OSError, ValueError, KeyError):
        return echec("Add-on non configuré (config.json)")
    url = "%s/trailer?%s" % (base, urllib.parse.urlencode(dict(params, k=token)))
    opener = urllib.request.build_opener(PasDeRedirection)
    # ba-hors-biblio-20261227 (1.0.6) : HEAD /trailer ne lance rien côté station (302 si déjà en cache, 204 sinon). Si rien n'est prêt,
    # message immédiat : le premier appui attend le téléchargement (quelques secondes), au lieu d'un écran muet.
    # ba-autres-videos-20261227 (1.0.7) : sans tmdb (liste « Autres vidéos »), la station doit servir CETTE vidéo. Un service ancien
    # (avant la fusion de la branche) peut renvoyer une autre vidéo mémorisée : refus avec un message, jamais une mauvaise vidéo.
    exact = params.get("yt", "") if not params.get("tmdb") else ""
    if not en_cache(opener, url, exact):
        xbmcgui.Dialog().notification(NOM, "Préparation de la bande-annonce, quelques secondes…", xbmcgui.NOTIFICATION_INFO, 8000)
    flux = None
    for essai in range(2):
        try:
            opener.open(url, timeout=120)
            return echec("Réponse inattendue du service")
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307) and e.headers.get("Location"):
                if exact and video_servie(e.headers["Location"]) != exact:
                    log("service ancien : %s demandée, %s renvoyée" % (exact, video_servie(e.headers["Location"]) or "?"))
                    return echec("Vidéo indisponible : service de la station à mettre à jour")
                flux = urllib.parse.urljoin(base + "/", e.headers["Location"])
                break
            if e.code == 503 and essai == 0:          # service occupé (deux téléchargements en cours) : un seul nouvel essai
                try:
                    attente = min(20, max(2, int(e.headers.get("Retry-After") or 10)))
                except ValueError:
                    attente = 10
                log("service occupé, nouvel essai dans %d s" % attente)
                if xbmc.Monitor().waitForAbort(attente):
                    return None
                continue
            if e.code == 404:
                return echec("Pas de bande-annonce trouvée")
            if e.code == 403:
                return echec("Jeton refusé par le service")
            if e.code == 502:
                return echec("YouTube refuse pour l'instant, réessayer plus tard")
            return echec("Bande-annonce indisponible (service : %d)" % e.code)
        except Exception as e:  # réseau, délai
            return echec("Service injoignable (%s)" % type(e).__name__)
    if not flux:
        return echec("Service occupé, réessayer")
    log("lecture : tmdb=%s type=%s yt=%s" % (params.get("tmdb", ""), params.get("type", ""), params.get("yt", "")))
    li = xbmcgui.ListItem(path=flux)
    li.setProperty("IsPlayable", "true")
    li.setMimeType("video/mp4"); li.setContentLookup(False)
    if HANDLE >= 0:
        xbmcplugin.setResolvedUrl(HANDLE, True, li)
    else:
        xbmc.Player().play(flux, li)


main()
