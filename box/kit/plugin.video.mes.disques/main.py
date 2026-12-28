# -*- coding: utf-8 -*-
"""plugin.video.mes.disques (28/12/2026)
plugin://plugin.video.mes.disques/                       la liste des disques
RunPlugin(plugin://plugin.video.mes.disques/?action=ejecter)   « Éjecter un disque » (menu Alimentation) ; &nom= : ce disque, avec confirmation
?action=brancher&dbtype=&dbid=                           bouton Lecture d'un titre dont le disque est débranché (patch-disque-absent.py)"""
import os
import sys
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

import commun as C
import registre as R
import systeme as S

BASE = "plugin://plugin.video.mes.disques/"
H = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
TITRE = "Éjecter un disque"
MESSAGES = {
    "ok": "« {0} » est éjecté : tu peux le débrancher.",
    "absent": "« {0} » n'est plus branché, ou ne peut pas être éjecté.",
    "lecture": "Une lecture est en cours, même en pause. Arrête-la, puis recommence.",
    "analyse": "La bibliothèque est en cours d'analyse. Recommence quand elle est finie.",
    "occupe": "« {0} » est encore utilisé{1}. Ne le débranche pas ; recommence dans un instant.",
    "partiel": "« {0} » n'est éjecté qu'en partie, il est encore utilisé{1}. Ne le débranche pas ; recommence dans un instant.",
    "retenu": "« {0} » finit d'écrire. Ne le débranche pas : attends une minute, ou éteins la box avant.",
    "ecriture": "« {0} » écrit encore. Ne le débranche pas ; recommence dans une minute.",
}


def lien(**kw):
    return BASE + ("?" + urllib.parse.urlencode(kw) if kw else "")


def pluriel(n, un, des):
    return "%d %s" % (n, des if n > 1 else un)


def libre(dossiers):
    t = [x for x in (S.place(d) for d in dossiers) if x and x[1]]
    return "%s libres sur %s" % (S.taille(sum(x[0] for x in t)), S.taille(sum(x[1] for x in t))) if t else ""


def contenu(noms):
    """« 120 films · 340 épisodes », compté par Kodi sans lire les fiches."""
    out = []
    for m, un, des in (("GetMovies", "film", "films"), ("GetEpisodes", "épisode", "épisodes")):
        try:
            n = sum(C.rpc("VideoLibrary." + m, filter={"field": "path", "operator": "startswith", "value": "%s/%s/" % (S.MEDIA, x)}, limits={"start": 0, "end": 1})["limits"]["total"] for x in noms)
        except Exception as e:
            C.journal("comptage : %r" % (e,), xbmc.LOGWARNING)
            return "contenu non compté"
        if n:
            out.append(pluriel(n, un, des))
    return " · ".join(out) or "rien dans la bibliothèque"


# ---------------------------------------------------------------- éjecter
def ejecter(nom=""):
    dlg = xbmcgui.Dialog()
    raison = C.garde()
    if raison:
        return dlg.ok(TITRE, MESSAGES[raison])
    if nom:
        if not dlg.yesno(TITRE, "Éjecter « %s » ?" % nom, nolabel="Annuler", yeslabel="Éjecter", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
            return None
    else:
        L = S.ejectables()
        if not L:
            return dlg.ok(TITRE, "Aucun disque USB à éjecter.")
        n = dlg.select(TITRE, [" · ".join(x for x in (d.nom, libre(d.dossiers)) if x) for d in L])
        if n < 0:
            return None
        nom = L[n].nom
    f = xbmcgui.Window(10000)
    if f.getProperty("MesDisques.Ejection"):
        return dlg.ok(TITRE, "Une éjection est déjà en cours.")
    f.setProperty("MesDisques.Ejection", "1")
    attente = xbmcgui.DialogProgressBG()
    attente.create(TITRE, "« %s » : fin des écritures" % nom)
    try:
        etat, detail = S.ejecter(nom, C.garde)
    finally:
        attente.close()
        f.clearProperty("MesDisques.Ejection")
    C.journal("éjection : %s %s" % (etat, detail))
    par = " par " + detail.replace("kodi.bin", "Kodi").replace("python3", "l'ajout à la bibliothèque") if detail else ""
    dlg.ok(TITRE, MESSAGES[etat].format(nom, par))
    try:
        C.publier()
    except Exception as e:
        C.journal("skin non prévenu : %r" % (e,), xbmc.LOGWARNING)
    if xbmc.getInfoLabel("Container.PluginName") == "plugin.video.mes.disques":
        xbmc.executebuiltin("Container.Refresh")
    return None


# ---------------------------------------------------------------- titre dont le disque n'est pas là
def brancher(p):
    m = {"movie": ("GetMovieDetails", "movieid", "moviedetails"), "episode": ("GetEpisodeDetails", "episodeid", "episodedetails")}.get(p.get("dbtype"))
    nom = None
    if m and (p.get("dbid") or "").isdigit():
        try:
            nom = R.nom_du_fichier(C.rpc("VideoLibrary." + m[0], **{m[1]: int(p["dbid"]), "properties": ["file"]})[m[2]]["file"])
        except Exception as e:
            C.journal("fiche : %r" % (e,), xbmc.LOGWARNING)
    if nom == "":                                             # rebranché entre-temps
        C.publier()
        texte = "Le disque est rebranché : relance la lecture."
    else:
        texte = "Branche « %s », puis relance la lecture." % nom if nom else "Branche le disque de ce titre, puis relance la lecture."
    xbmcgui.Dialog().ok("Disque débranché", texte)


# ---------------------------------------------------------------- liste
def ligne(titre, detail, url, icone="", menu=()):
    li = xbmcgui.ListItem(titre, detail, offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setTitle(titre)
    tag.setTagLine(detail)
    tag.setPlot(detail)
    icone = icone or xbmcaddon.Addon().getAddonInfo("icon")
    li.setArt({"icon": icone, "thumb": icone, "poster": icone})
    li.setProperty("IsPlayable", "false")
    if menu:
        li.addContextMenuItems(list(menu))
    xbmcplugin.addDirectoryItem(H, url, li, False)


def liste():
    if C.enfant():
        return ligne("Non disponible dans ce profil", "", lien(action="rien"))
    if C.garde() == "lecture":
        return ligne("La liste s'ouvre une fois la lecture arrêtée", "", lien(action="rien"))
    p, connus, L = S.presents(), R.connus(), S.ejectables()
    pris = set()
    for d in L:
        noms = sorted(os.path.basename(x) for x in d.dossiers)
        pris.update(noms)
        u = lien(action="ejecter", nom=d.nom)
        ligne(d.nom, " · ".join(x for x in ("Branché", libre(d.dossiers), contenu(noms)) if x), u, menu=[("Éjecter", "RunPlugin(%s)" % u)])
    for nom in sorted(n for n in p if n in connus and n not in pris):     # connu mais pas éjectable (dossier, disque interne) : montré sans action
        ligne(nom, " · ".join(x for x in ("Branché", libre([S.MEDIA + "/" + nom]), contenu([nom])) if x), lien(action="rien"))
    loin = R.debranches(p)
    for nom in loin:
        ligne(nom, "Débranché · " + contenu([nom]), lien(action="rien"))
    if not (pris or loin or set(p) & set(connus)):
        ligne("Aucun disque connu", "Branche un disque USB : il apparaîtra ici.", lien(action="rien"))
    return None


def main():
    p = dict(urllib.parse.parse_qsl((sys.argv[2] if len(sys.argv) > 2 else "").lstrip("?")))
    a = p.get("action", "")
    try:
        if a == "ejecter":
            if not C.enfant():
                ejecter(p.get("nom", ""))
        elif a == "brancher":
            brancher(p)
        elif not a and H >= 0:
            try:
                liste()
            finally:
                xbmcplugin.setContent(H, "files")
                xbmcplugin.endOfDirectory(H, cacheToDisc=False)
    except Exception as e:                                    # jamais d'erreur Python à l'écran, jamais un silence pris pour un succès
        C.journal("erreur : %r" % (e,), xbmc.LOGERROR)
        if a == "ejecter":
            xbmcgui.Dialog().ok(TITRE, "Éjection non faite (détail dans le journal). Ne débranche pas le disque.")


main()
