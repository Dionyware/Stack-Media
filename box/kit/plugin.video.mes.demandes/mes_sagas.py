# -*- coding: utf-8 -*-
"""Écran « Sagas » (1.7.5, sagas-20261228 ; station : GET /api/sagas-box, plan/lumiere-20261227/SAGAS.md).
action=sagas                 toutes les sagas, les commencées en tête : chez toi, vus, manquants, à venir, prochain à regarder
action=saga&id=I             tous les films d'une saga, dans l'ordre : présents (lisibles), vus, manquants, à venir avec leur date
action=saga_film&id=I&tmdb=  film absent : ce qu'on en sait ; « Demander » ouvre la demande habituelle (script.demande.media), jamais pour un enfant
Tout tient dans une réponse de la station, gardée par profil : ouvrir une saga ne redemande rien pendant une minute, et l'écran marche station éteinte.
Jamais de réponse (route absente, premier usage) : l'ancienne liste de Collections. Pendant une lecture, pause comprise : une ligne, rien d'autre.

Les blocs marqués « Moonlight » sont repris de Moonlight (Skolven), version 4.1.1, fichier d'origine plugin.video.moonlight/resources/lib/lum/sagas.py,
GPL-2.0-or-later, adapté pour Stack-Media."""
import json
import os
import re
import time
import unicodedata
import urllib.parse

import xbmc
import xbmcgui
import xbmcplugin

from demandes_api import Erreur, appeler
import demandes_etat as E
import mes_collections as C
import vitrine

DUREE = 60          # s : après un film vu, l'écran suit vite ; la réponse de la station prend quelques millisecondes
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
BLEU, GRIS, ORANGE, VERT = "FF4D96FF", "FFAAAAAA", "FFFF9F45", "FF6BCB77"
ID = re.compile(r"(?:saga|univers)-[a-z0-9-]{1,60}")


# ---------------------------------------------------------------- données
def profil_local():
    """-> (identifiant ou "", enfant) : profil Kodi « Enfants » d'abord, puis ce que « Qui regarde ? » affiche (s'il est posé)."""
    f = xbmcgui.Window(10000)
    pid = f.getProperty("QuiRegarde.Id")
    if C.profil() == "enfants" or f.getProperty("QuiRegarde.Enfant") == "1":
        return "enfants", True
    return (pid if re.fullmatch(r"[a-z][a-z0-9-]{1,23}", pid) else ""), False


def propre(d, enfant):
    """Réponse contrôlée, ou None. Pour un enfant, la station doit dire « enfant » et chaque film doit porter la marque : sinon il est retiré."""
    if not isinstance(d, dict) or d.get("ok") is not True or not isinstance(d.get("sagas"), list) or (enfant and d.get("enfant") is not True):
        return None
    out = []
    for s in d["sagas"]:
        if not isinstance(s, dict) or not ID.fullmatch(str(s.get("id"))) or not s.get("nom"):
            continue
        films = [f for f in s.get("films") or [] if isinstance(f, dict) and isinstance(f.get("tmdb"), int) and f.get("titre")
                 and (d.get("enfant") is not True or f.get("enfants") is True)]
        if len(films) >= 2:
            out.append(dict(s, films=films))
    return dict(d, sagas=out)


def _lire(f, enfant):
    try:
        with open(f, encoding="utf-8") as h:
            return propre(json.load(h), enfant)
    except (OSError, ValueError):
        return None


def _age(f):
    try:
        return time.time() - os.path.getmtime(f)
    except OSError:
        return 1e9


def charger():
    """-> (réponse ou None, âge en secondes si la station n'a pas répondu, sinon 0)."""
    pid, enfant = profil_local()
    f, muette = C._cache("sagas-" + (pid or "tv")), C._cache("station-muette")
    if 0 <= _age(f) < DUREE:
        d = _lire(f, enfant)
        if d:
            return d, 0
    if not 0 <= _age(muette) < C.MUETTE:
        try:
            d = propre(appeler("GET", "/api/sagas-box" + ("?profil=enfants" if enfant else ""), delai=C.DELAI + 1), enfant)
            if d:
                if enfant or not pid or d.get("profil") == pid:      # la station fait foi ; une réponse pour un autre profil n'est pas gardée sous ce nom
                    C._ecrire(f, d)
                return d, 0
            xbmc.log("[plugin.video.mes.demandes] sagas : réponse inutilisable (route absente ?)", xbmc.LOGWARNING)
        except Erreur as e:
            xbmc.log("[plugin.video.mes.demandes] sagas : %s (cache)" % e, xbmc.LOGWARNING)
            C._ecrire(muette, {"t": time.time()})
    return _lire(f, enfant), _age(f)


# ---------------------------------------------------------------- calculs [purs]
def situer(sagas, bib):
    """Un film que Kodi connaît est là, même si la station ne le suit pas (disque branché sur la box)."""
    for s in sagas:
        for f in s["films"]:
            f["kodi"] = str(f["tmdb"]) in bib
            if f["kodi"]:
                f["la"] = True
                f.pop("avenir", None)
    return sagas


def pluriel(n, un, des):
    return "%d %s" % (n, des if n > 1 else un)


def jour(iso):
    a, m, j = iso.split("-")
    return "%s %s %s" % ("1er" if int(j) == 1 else int(j), MOIS[int(m) - 1], a)


# Moonlight (Skolven) 4.1.1, lum/sagas.py, upcoming() et underway(), GPL-2.0-or-later, adaptés : champs de la station.
def suivant(films):
    """Prochain film à regarder parmi ceux qui sont là : le premier non vu, dans l'ordre affiché (même règle que la page)."""
    return next((f for f in films if f.get("la") and not f.get("vu")), None)


def commencee(s):
    return any(f.get("vu") for f in s["films"])


# Moonlight (Skolven) 4.1.1, lum/sagas.py, row(), GPL-2.0-or-later, adapté : quatre rangs au lieu de deux, tri par nom sans l'article.
def ranger(sagas):
    """Commencées avec une suite chez toi (la plus récente d'abord), commencées dont la suite manque, pas commencées, puis tout vu."""
    def cle(s):
        nom = "".join(c for c in unicodedata.normalize("NFKD", s["nom"].lower()) if not unicodedata.combining(c))      # « L'Âge » se range à A
        vu, finie = commencee(s), not any(not f.get("vu") and not f.get("avenir") for f in s["films"])
        rang = 3 if vu and finie else 0 if vu and suivant(s["films"]) else 1 if vu else 2
        return rang, -(s.get("dernier") or 0) if rang < 2 else 0, re.sub(r"^(?:the |les? |la |l['’])", "", nom)
    return sorted(sagas, key=cle)


# Moonlight (Skolven) 4.1.1, lum/sagas.py, place(), GPL-2.0-or-later, adapté : états et mots de la station.
def etat(f):
    """« Vu », « Chez toi », « En route », « Manquant », ou la date d'un film à venir."""
    if f.get("vu"):
        return "Vu"
    if f.get("la"):
        return "Chez toi"
    if f.get("route"):
        return "En route"
    if f.get("avenir"):
        return jour(f["date"]) if f.get("date") else "Annoncé, sans date"
    return "Manquant"


def place(f):
    a = "" if f.get("avenir") else str(f.get("annee") or "")
    return " · ".join(x for x in (a, etat(f), "pas chez toi" if f.get("vu") and not f.get("la") else "") if x)


# Moonlight (Skolven) 4.1.1, lum/sagas.py, tally(), GPL-2.0-or-later, adapté : sans cloud, avec les films à venir et leur date.
def compte(films):
    """« 5 sur 8 chez toi · 3 vus · 2 manquants · 1 à venir (18 déc. 2026) »."""
    sortis = [f for f in films if not f.get("avenir")]
    la, vus, avenir = sum(1 for f in sortis if f.get("la")), sum(1 for f in films if f.get("vu")), [f for f in films if f.get("avenir")]
    manque, route = sum(1 for f in sortis if not f.get("la") and not f.get("route")), sum(1 for f in sortis if f.get("route"))
    out = ["%d sur %d chez toi" % (la, len(sortis)), pluriel(vus, "vu", "vus") if vus else "aucun vu"]
    if route:
        out.append("%d en route" % route)
    if manque:
        out.append(pluriel(manque, "manquant", "manquants"))
    if avenir:
        dates = sorted(f["date"] for f in avenir if f.get("date"))
        out.append("%d à venir%s" % (len(avenir), " (%s)" % jour(dates[0]) if dates else ""))
    return " · ".join(out)


def prochain(s):
    """Phrase du prochain film."""
    f = suivant(s["films"])
    if f:
        return "%s : %s" % ("Prochain à regarder" if commencee(s) else "Pour commencer", f["titre"])
    if any(not f.get("vu") and not f.get("avenir") for f in s["films"]):
        return "Tu as vu tout ce qui est chez toi."
    return "Tu as vu tous les films sortis."


# ---------------------------------------------------------------- écrans
def ligne(handle, texte, plot=""):
    li = xbmcgui.ListItem(texte, offscreen=True)
    li.setProperty("IsPlayable", "false")
    tag = li.getVideoInfoTag()
    tag.setMediaType("video")
    tag.setPlot(plot or texte)
    xbmcplugin.addDirectoryItem(handle, C.lien(action="rien", x="1"), li, False)


def bandeau(li, texte, couleur, pct=None):
    """Libellé sur l'affiche : le bandeau que le skin a déjà pour les demandes (kit/skin-demandes)."""
    li.setProperty("DemandeLabel", texte)
    li.setProperty("DemandeCouleur", couleur)
    if pct is not None:
        li.setProperty("DemandeBarre", E.barre(pct))


def occupe(handle):
    if not xbmc.Player().isPlaying():
        return False
    if handle >= 0:
        ligne(handle, "Les sagas s'ouvrent une fois la lecture arrêtée")
        xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    return True


def ancienne(handle, age):
    if age:
        t = time.localtime(time.time() - age)
        ligne(handle, "Station injoignable : liste du %s à %d h %02d" % (jour(time.strftime("%Y-%m-%d", t)), t.tm_hour, t.tm_min))


def liste(handle):
    if occupe(handle):
        return
    d, age = charger()
    if d is None:                                    # route absente ou jamais jointe : l'écran d'avant, filtré par la station
        return C.collections_du_groupe(handle, "sagas")
    xbmcplugin.setPluginCategory(handle, "Sagas")
    xbmcplugin.setContent(handle, "sets")
    ancienne(handle, age)
    items = []
    for s in ranger(situer(d["sagas"], C.films_par_tmdb())):
        films, texte = s["films"], compte(s["films"])
        nxt = suivant(films)
        a = (nxt if commencee(s) and nxt and nxt.get("affiche") else next((f for f in films if f.get("la") and f.get("affiche")), {})).get("affiche") or ""
        li = xbmcgui.ListItem(s["nom"], texte, offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setTitle(s["nom"])
        tag.setTagLine(texte)
        tag.setPlot("[B]%s[/B]\n%s%s" % (prochain(s), texte, "\nDans l'ordre de l'histoire." if s.get("histoire") else ""))
        li.setArt({"poster": a, "thumb": a, "icon": a or "DefaultSets.png"} if a else {"icon": "DefaultSets.png"})
        sortis = [f for f in films if not f.get("avenir")]
        vus = sum(1 for f in sortis if f.get("vu"))
        bandeau(li, "%s sur %d" % (pluriel(vus, "vu", "vus"), len(sortis)) if vus else pluriel(len(sortis), "film", "films"), VERT, 100 * vus // max(1, len(sortis)))
        items.append((C.lien(action="saga", id=s["id"]), li, True))
    if not items:
        ligne(handle, "Aucune saga pour ce profil")
    xbmcplugin.addDirectoryItems(handle, items, len(items))
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def absent(handle, sid, f):
    """Film montré, pas lisible : clic = ce qu'on en sait (saga_film)."""
    li = xbmcgui.ListItem(f["titre"], place(f), offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType("video")                        # pas un type « bibliothèque » : le skin n'ouvre pas de fiche vide
    tag.setTitle(f["titre"])
    tag.setTagLine(place(f))
    tag.setPlot("[B]%s[/B]\n%s" % (place(f), "Chez toi, pas encore dans Kodi." if f.get("la") else f.get("phrase") or ""))
    if f.get("annee"):
        tag.setYear(int(f["annee"]))
    if f.get("affiche"):
        li.setArt({"poster": f["affiche"], "thumb": f["affiche"]})
    li.setProperty("IsPlayable", "false")
    bandeau(li, "Pas encore dans Kodi" if f.get("la") else etat(f), VERT if f.get("la") or f.get("vu") else BLEU if f.get("avenir") or f.get("route") else ORANGE)
    xbmcplugin.addDirectoryItem(handle, C.lien(action="saga_film", id=sid, tmdb=f["tmdb"], x="1"), li, False)


def films(handle, sid):
    if occupe(handle):
        return
    d, age = charger()
    s = next((s for s in (d or {}).get("sagas") or [] if s["id"] == sid), None)
    if not s:
        ligne(handle, "Cette saga n'est plus dans la liste")
        return xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    bib = C.films_par_tmdb()
    situer([s], bib)
    xbmcplugin.setPluginCategory(handle, s["nom"])
    xbmcplugin.setContent(handle, "movies")
    ancienne(handle, age)
    fiches = C.fiches([bib[str(f["tmdb"])] for f in s["films"] if f["kodi"]])
    nxt = suivant(s["films"])
    for f in s["films"]:
        m = fiches.get(bib[str(f["tmdb"])][0]) if f["kodi"] else None
        if not m:
            absent(handle, s["id"], f)
            continue
        m["playcount"] = 1 if f.get("vu") else 0         # vu par le profil qui regarde, pas par toute la maison
        q = vitrine.ligne_qualite(m)
        try:
            vitrine.element_film(handle, m, " · ".join(x for x in (place(f), "prochain à regarder" if f is nxt else "", q) if x),
                                 (lambda li: bandeau(li, "Prochain à regarder", VERT)) if f is nxt else None)
        except Exception as e:
            xbmc.log("[plugin.video.mes.demandes] saga, élément ignoré : %r" % (e,), xbmc.LOGWARNING)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def film_absent(sid, tmdb):
    """OK sur un film absent. Rien n'est demandé d'ici : « Demander » ouvre la boîte de demande habituelle, qui pose ses propres questions."""
    if xbmc.Player().isPlaying():
        return
    d, _ = charger()
    f = next((f for s in (d or {}).get("sagas") or [] if s["id"] == sid for f in s["films"] if str(f["tmdb"]) == str(tmdb)), None)
    if not f:
        return
    texte = "Chez toi, pas encore dans Kodi." if f.get("la") else "En route vers chez toi." if f.get("route") else f.get("phrase") or place(f)
    if f.get("la") or f.get("route") or d.get("enfant") or profil_local()[1]:
        xbmcgui.Dialog().ok(f["titre"], texte)
    elif xbmcgui.Dialog().yesno(f["titre"], texte, nolabel="Fermer", yeslabel="Demander", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        xbmc.executebuiltin("RunScript(script.demande.media,type=movie,tmdb_id=%d,title=%s,year=%s)" % (f["tmdb"], urllib.parse.quote(f["titre"], safe=""), f.get("annee") or ""))
