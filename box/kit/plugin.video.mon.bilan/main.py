# -*- coding: utf-8 -*-
"""plugin.video.mon.bilan : « En cours » et « Vu en entier » du profil qui regarde (bilan-box-20261228).
plugin://plugin.video.mon.bilan/                          les deux étagères
plugin://plugin.video.mon.bilan/?action=encours|entiers   une étagère ; ?action=serie&tmdb=  épisodes vus en entier d'une série
Tout vient de la station (donnees.py). La bibliothèque de Kodi ne sert qu'à l'image et au fichier. Aucun service, rien pendant une lecture."""
import json
import sys
import time
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

import donnees as D

BASE = "plugin://plugin.video.mon.bilan/"
H = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
MAX = 100


def rpc(m, **p):
    r = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p})))
    return r.get("result") or {}


def lien(**kw):
    return BASE + "?" + urllib.parse.urlencode({k: v for k, v in kw.items() if v is not None})


def pluriel(n, un, des):
    return "%d %s" % (n, des if n > 1 else un)


def jour(t):
    j = time.localtime(t or 0)
    return "le %s %s" % ("1er" if j.tm_mday == 1 else j.tm_mday, MOIS[j.tm_mon - 1]) + (" %d" % j.tm_year if j.tm_year != time.localtime().tm_year else "")


def reste(mn):
    return "reste %d min" % mn if mn < 60 else "reste %d h %02d" % divmod(mn, 60)


# ---------------------------------------------------------------- bibliothèque (image et fichier)
class Biblio:
    """Fiches de la bibliothèque par numéro TMDb ; chaque liste n'est lue qu'une fois, et seulement si elle sert."""
    def __init__(self):
        self.ids, self.eps = {}, {}

    def _ids(self, genre):
        if genre not in self.ids:
            m, liste, cle = ("GetMovies", "movies", "movieid") if genre == "movie" else ("GetTVShows", "tvshows", "tvshowid")
            t = {}
            for x in rpc("VideoLibrary." + m, properties=["uniqueid", "lastplayed"]).get(liste) or []:
                n = str((x.get("uniqueid") or {}).get("tmdb") or "")
                if n.isdigit():
                    t.setdefault(int(n), []).append((x.get("lastplayed") or "", x[cle]))
            self.ids[genre] = {k: max(v)[1] for k, v in t.items()}      # deux fiches du même film : la dernière lue
        return self.ids[genre]

    def film(self, tmdb):
        i = self._ids("movie").get(tmdb)
        return i and rpc("VideoLibrary.GetMovieDetails", movieid=i, properties=["title", "year", "plot", "art", "runtime", "file", "resume", "lastplayed"]).get("moviedetails")

    def serie(self, tmdb):
        i = self._ids("tv").get(tmdb)
        return i and rpc("VideoLibrary.GetTVShowDetails", tvshowid=i, properties=["title", "year", "plot", "art"]).get("tvshowdetails")

    def episode(self, tmdb, s, e):
        i = self._ids("tv").get(tmdb)
        if not i:
            return None
        if (i, s) not in self.eps:
            L = rpc("VideoLibrary.GetEpisodes", tvshowid=i, season=s, properties=["title", "showtitle", "season", "episode", "plot", "art", "runtime", "file", "resume", "lastplayed"])
            self.eps[(i, s)] = {x["episode"]: x for x in L.get("episodes") or []}
        return self.eps[(i, s)].get(e)

    def fiche(self, genre, tmdb, s, e):
        return self.film(tmdb) if genre == "movie" else self.episode(tmdb, s, e)


# ---------------------------------------------------------------- éléments
def element(titre, ligne, url, dossier=False, lisible=False, sorte="video", k=None, affiche="", annee=None, pct=0, menu=()):
    k = k or {}
    li = xbmcgui.ListItem(titre, ligne, offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType(sorte)
    cle = {"movie": "movieid", "episode": "episodeid", "tvshow": "tvshowid"}.get(sorte)
    if k.get(cle):                                            # fiche de la bibliothèque : « Informations » et menus maison
        tag.setDbId(int(k[cle]))
    tag.setTitle(titre)
    tag.setTagLine(ligne)
    tag.setPlot("[B]%s[/B]\n\n%s" % (ligne, k["plot"]) if k.get("plot") else ligne)
    if annee or k.get("year"):
        tag.setYear(int(annee or k["year"]))
    if k.get("runtime"):
        tag.setDuration(int(k["runtime"]))
    if sorte == "episode" and k.get("showtitle"):
        tag.setTvShowTitle(k["showtitle"])
        tag.setSeason(int(k["season"]))
        tag.setEpisode(int(k["episode"]))
    art = {c: v for c, v in (k.get("art") or {}).items() if v and "Default" not in v}
    if affiche:
        art.setdefault("poster", D.adresse() + affiche if affiche.startswith("/") else affiche)
    if sorte == "episode":
        for c in ("poster", "fanart", "clearlogo"):
            if art.get("tvshow." + c):
                art[c] = art["tvshow." + c]
        art.setdefault("landscape", art.get("thumb") or art.get("fanart", ""))
    art.setdefault("thumb", art.get("poster") or xbmcaddon.Addon().getAddonInfo("icon"))
    li.setArt(art)
    li.setProperty("IsPlayable", "true" if lisible else "false")
    if pct:
        li.setProperty("PercentPlayed", str(int(pct)))
    if menu:
        li.addContextMenuItems(list(menu))
    xbmcplugin.addDirectoryItem(H, url, li, dossier)


def info(texte, detail=""):
    element(texte, detail or texte, lien(action="rien"))


def titre_lisible(b, x, ligne, debut, nom=None):
    """Film ou épisode : lisible s'il est dans la bibliothèque de Kodi, sinon seulement montré."""
    ep = x["genre"] == "tv"
    try:
        k = b.fiche(x["genre"], x["tmdb"], x.get("s"), x.get("e"))
    except Exception as e:                                    # une fiche illisible n'emporte pas l'étagère
        D.log("fiche illisible : %r" % (e,), xbmc.LOGWARNING)
        k = None
    if nom is None:
        nom = ((k or {}).get("showtitle") if ep else (k or {}).get("title")) or x.get("titre") or "?"
        nom += " · S%d · É%d" % (x["s"], x["e"]) if ep else ""
    c = dict(action="jouer", genre=x["genre"], tmdb=x["tmdb"], s=x.get("s"), e=x.get("e"))
    url = lien(debut=1, **c) if debut else lien(pos=x.get("pos"), t=x.get("t"), **c)
    menu = [] if debut or not k else [("Lire depuis le début", "PlayMedia(%s)" % lien(debut=1, **c))]
    element(nom, ligne if k else ligne + " · plus dans la bibliothèque", url if k else lien(action="rien"), lisible=bool(k), k=k, affiche=x.get("affiche") or "",
            sorte="episode" if ep else "movie", annee=x.get("annee"), pct=0 if debut else x.get("pct") or 0, menu=menu)


# ---------------------------------------------------------------- écrans
def racine(d):
    n, m = len(d["en_cours"]), len(d["entiers"])
    T = d.get("totaux") or {}
    element("En cours", pluriel(n, "titre à reprendre", "titres à reprendre") if n else "Rien en cours", lien(action="encours"), dossier=True)
    detail = [pluriel(T[c], un, des) for c, un, des in (("films", "film", "films"), ("episodes", "épisode", "épisodes")) if T.get(c)] if not d["enfant"] else []
    ligne = " et ".join(detail) or (pluriel(m, "titre", "titres") if m else "Rien pour l'instant")
    if d.get("depuis"):
        ligne += " · mesuré depuis " + jour(d["depuis"])
    element("Vu en entier", ligne, lien(action="entiers"), dossier=True)


def en_cours(d):
    b = Biblio()
    for x in d["en_cours"][:MAX]:
        titre_lisible(b, x, reste(int(x["reste_min"])) if x.get("reste_min") else "Commencé", False)
    if not d["en_cours"]:
        info("Rien en cours")


def entiers(d):
    b = Biblio()
    for x in d["entiers"][:MAX]:
        if x["genre"] == "movie":
            titre_lisible(b, x, "Vu en entier %s%s" % (jour(x.get("quand")), " · %d fois" % x["fois"] if x.get("fois", 1) > 1 else ""), True)
        else:
            k = b.serie(x["tmdb"]) or {}
            n = len(x.get("episodes") or [])
            element(k.get("title") or x.get("titre") or "?", "%s en entier · dernier %s" % (pluriel(n, "épisode vu", "épisodes vus"), jour(x.get("quand"))),
                    lien(action="serie", tmdb=x["tmdb"]), dossier=True, k=k, affiche=x.get("affiche") or "", sorte="tvshow", annee=x.get("annee"))
    if not d["entiers"]:
        info("Rien vu en entier pour l'instant", "Compte ici ce qui a vraiment été regardé jusqu'au bout, pas ce qui est seulement marqué vu.")


def serie(d, tmdb):
    b = Biblio()
    x = next((x for x in d["entiers"] if x["genre"] == "tv" and x["tmdb"] == tmdb), None)
    for e in (x or {}).get("episodes") or []:
        k = b.episode(tmdb, e["s"], e["e"]) or {}
        titre_lisible(b, dict(x, s=e["s"], e=e["e"]), "Vu en entier %s%s" % (jour(e.get("quand")), " · %d fois" % e["fois"] if e.get("fois", 1) > 1 else ""), True,
                      "S%d · É%d" % (e["s"], e["e"]) + (" · " + k["title"] if k.get("title") else ""))
    if not x:
        info("Rien pour cette série")


def afficher(p):
    a = p.get("action", "")
    if xbmc.Player().isPlaying():                             # pause comprise : ni réseau ni lecture de la bibliothèque pendant un film
        info("Le bilan s'ouvre une fois la lecture arrêtée")
        return "files"
    d, frais, raison = D.charger()
    if d is None:
        info(raison, "Aucune donnée gardée sur la box pour ce profil.")
        return "files"
    if not frais:
        t = time.localtime(d.get("maj") or 0)
        info("%s : données du %d %s, %d h %02d" % (raison, t.tm_mday, MOIS[t.tm_mon - 1], t.tm_hour, t.tm_min))
    if a == "serie":
        serie(d, int(p.get("tmdb") or 0))
        return "episodes"
    if a in ("encours", "entiers"):
        (en_cours if a == "encours" else entiers)(d)
        return "videos"
    xbmcplugin.setPluginCategory(H, "Bilan de %s" % d.get("nom") if d.get("nom") else "Mon bilan")
    racine(d)
    return "files"


def jouer(p):
    genre, tmdb, s, e = p.get("genre"), int(p["tmdb"]), int(p.get("s") or 0), int(p.get("e") or 0)
    k = Biblio().fiche(genre, tmdb, s, e) or {}
    if not k.get("file"):
        xbmcgui.Dialog().notification("Mon bilan", "Ce titre n'est plus dans la bibliothèque", xbmcgui.NOTIFICATION_WARNING, 5000)
        xbmcplugin.setResolvedUrl(H, False, xbmcgui.ListItem())
        return
    li = xbmcgui.ListItem(k.get("title", ""), path=k["file"], offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType("movie" if genre == "movie" else "episode")
    tag.setDbId(int(k["movieid"] if genre == "movie" else k["episodeid"]))
    if not p.get("debut"):
        pos, t = float(p.get("pos") or 0), float(p.get("t") or 0)
        d, frais, _ = D.charger(D.DELAI_LECTURE)              # la liste affichée peut dater d'avant la dernière lecture
        if frais:
            x = next((x for x in d["en_cours"] if (x["genre"], x["tmdb"]) == (genre, tmdb) and (genre == "movie" or (x.get("s"), x.get("e")) == (s, e))), {})
            pos, t = float(x.get("pos") or 0), float(x.get("t") or 0)
        pos = D.position(pos, t, frais, float((k.get("resume") or {}).get("position") or 0), D.heure_kodi(k.get("lastplayed")), time.time())
        if pos > 0:
            li.setProperty("StartOffset", str(pos))
    xbmcplugin.setResolvedUrl(H, True, li)


def main():
    p = dict(urllib.parse.parse_qsl((sys.argv[2] if len(sys.argv) > 2 else "").lstrip("?")))
    if p.get("action") == "rien" or H < 0:
        return
    if p.get("action") == "jouer":
        try:
            jouer(p)
        except Exception as e:
            D.log("lecture : %r" % (e,), xbmc.LOGERROR)
            xbmcplugin.setResolvedUrl(H, False, xbmcgui.ListItem())
        return
    contenu = "files"
    try:
        contenu = afficher(p)
    except Exception as e:                                    # ne jamais laisser une erreur Python à l'écran
        D.log("erreur : %r" % (e,), xbmc.LOGERROR)
        info("Bilan indisponible", "Détail dans le journal de Kodi.")
    xbmcplugin.setContent(H, contenu)
    xbmcplugin.endOfDirectory(H, cacheToDisc=False)


main()
