# -*- coding: utf-8 -*-
"""plugin.video.mes.disques (28/12/2026)
plugin://plugin.video.mes.disques/                       la liste des disques
RunPlugin(plugin://plugin.video.mes.disques/?action=ejecter)   « Éjecter un disque » (menu Alimentation) ; &nom= : ce disque, avec confirmation
?action=brancher&dbtype=&dbid=                           bouton Lecture d'un titre dont le disque est débranché (patch-disque-absent.py)
?action=seul[&id=uuid:…]                                 films présents sur ce seul disque (seul.py) ; lu à l'ouverture, jamais au repos
?action=copies&id=UUID                                   autoriser, ou ne plus autoriser, les copies de la station sur ce disque
?action=sante                                            santé des disques (sante.py) : « inconnue » tant qu'aucune mesure réelle n'existe"""
import os
import sys
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

import commun as C
import registre as R
import sante as SANTE
import seul as SEUL
import systeme as S

BASE = "plugin://plugin.video.mes.disques/"
H = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].lstrip("-").isdigit() else -1
TITRE = "Éjecter un disque"
MESSAGES = {
    "ok": "« {0} » est éjecté : tu peux le débrancher.",
    "absent": "« {0} » n'est plus branché, ou ne peut pas être éjecté.",
    "lecture": "Une lecture est en cours, même en pause. Arrête-la, puis recommence.",
    "analyse": "La bibliothèque est en cours d'analyse. Recommence quand elle est finie.",
    "copie": "La station copie un film sur un disque de la box. Recommence quand la copie est finie, ou annule-la depuis la page.",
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


# ---------------------------------------------------------------- recevoir les copies de la station
def copies(uuid):
    """Le choix fait à la première question, changé ici. Rien n'est effacé du disque ; « Annuler » est choisi d'avance."""
    dlg, t = xbmcgui.Dialog(), "Copies de la station"
    nom = next((n for n, u in S.presents().items() if u and u.casefold() == uuid.casefold()), "") or next((n for n, us in R.connus().items() if uuid in us), "")
    raison = C.garde()
    if not nom or raison:
        return dlg.ok(t, MESSAGES[raison or "absent"].format(nom or "Ce disque"))
    oui = not R.copies(uuid)
    texte = "Laisser la station copier des films sur « %s » ?" % nom if oui else "Ne plus laisser la station copier des films sur « %s » ? Ceux déjà copiés restent." % nom
    if not dlg.yesno(t, texte, nolabel="Annuler", yeslabel="Autoriser" if oui else "Ne plus autoriser", defaultbutton=xbmcgui.DLG_YESNO_NO_BTN):
        return None
    raison = C.garde() or ("profil" if C.enfant() else "")      # l'écran a pu rester ouvert longtemps
    if raison:
        return dlg.ok(t, "Rien n'est changé : une lecture, une analyse ou une copie est en cours." if raison != "profil" else "Rien n'est changé.")
    raison = R.regler_copies(uuid, oui)
    C.journal("copies de la station sur « %s » : %s" % (nom, raison or ("autorisées" if oui else "non autorisées")))
    dlg.ok(t, "Rien n'est changé pour « %s » : %s." % (nom, raison) if raison else "« %s » peut recevoir les copies de la station." % nom if oui else "« %s » ne recevra plus de copies de la station." % nom)
    if xbmc.getInfoLabel("Container.PluginName") == "plugin.video.mes.disques":
        xbmc.executebuiltin("Container.Refresh")
    return None


def menu_copies(uuid):
    return [("Ne plus recevoir les copies de la station" if R.copies(uuid) else "Recevoir les copies de la station", "RunPlugin(%s)" % lien(action="copies", id=uuid))] if uuid else []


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
        us = [p.get(n) for n in noms if p.get(n)]
        recoit = "reçoit les copies" if any(R.copies(x) for x in us) else ""
        ligne(d.nom, " · ".join(x for x in ("Branché", libre(d.dossiers), contenu(noms), recoit) if x), u,
              menu=[("Éjecter", "RunPlugin(%s)" % u)] + (menu_copies(us[0]) if len(us) == 1 else []) + ECRANS)
    for nom in sorted(n for n in p if n in connus and n not in pris):     # connu mais pas éjectable (dossier, disque interne) : montré sans action
        ligne(nom, " · ".join(x for x in ("Branché", libre([S.MEDIA + "/" + nom]), contenu([nom])) if x), lien(action="rien"))
    loin = R.debranches(p)
    for nom in loin:
        ligne(nom, "Débranché · " + contenu([nom]), lien(action="rien"))
    if not (pris or loin or set(p) & set(connus)):
        ligne("Aucun disque connu", "Branche un disque USB : il apparaîtra ici.", lien(action="rien"))
    return None


# ---------------------------------------------------------------- films présents sur ce seul disque
ECRANS = [("Films seulement sur ce disque", "Container.Update(%s)" % lien(action="seul")), ("Santé des disques", "Container.Update(%s)" % lien(action="sante"))]
VERDICTS = {SEUL.SEUL: "Seulement sur ce disque", SEUL.VERIFIER: "À vérifier", SEUL.AILLEURS: "Aussi ailleurs"}


def adresse_station():
    """Adresse de la station réglée dans « Mes demandes » (même profil). Jamais journalisée, aucun jeton envoyé."""
    try:
        return xbmcaddon.Addon("plugin.video.mes.demandes").getSetting("service_url") or ""
    except Exception:
        return ""


def fiches_kodi():
    """{chemin: {tmdb, tvdb, saison, episode, titre, annee}} des vidéos de /var/media connues de Kodi. Exception si Kodi ne répond pas."""
    f = {"field": "path", "operator": "startswith", "value": S.MEDIA + "/"}
    out = {}
    for m in C.rpc("VideoLibrary.GetMovies", filter=f, properties=["file", "uniqueid", "title", "year"]).get("movies") or []:
        u = m.get("uniqueid") or {}
        out[m.get("file") or ""] = {"tmdb": int(u["tmdb"]) if str(u.get("tmdb", "")).isdigit() else None, "titre": m.get("title") or "", "annee": m.get("year") or None}
    series = {}
    for t in C.rpc("VideoLibrary.GetTVShows", properties=["uniqueid"]).get("tvshows") or []:
        u = t.get("uniqueid") or {}
        series[t.get("tvshowid")] = {k: int(u[k]) for k in ("tmdb", "tvdb") if str(u.get(k, "")).isdigit()}
    for e in C.rpc("VideoLibrary.GetEpisodes", filter=f, properties=["file", "season", "episode", "tvshowid", "showtitle"]).get("episodes") or []:
        out[e.get("file") or ""] = dict(series.get(e.get("tvshowid")) or {}, saison=e.get("season"), episode=e.get("episode"),
                                        titre="%s S%02dE%02d" % (e.get("showtitle") or "", e.get("season") or 0, e.get("episode") or 0))
    out.pop("", None)
    return out


def seul(p):
    if C.enfant():
        return ligne("Non disponible dans ce profil", "", lien(action="rien"))
    if C.garde() == "lecture":
        return ligne("L'écran s'ouvre une fois la lecture arrêtée", "", lien(action="rien"))
    base = adresse_station()
    inv, absence = SEUL.lire_station(base, SEUL.ROUTE_INVENTAIRE)
    garder = SEUL.lire_station(base, SEUL.ROUTE_GARDER, SEUL.TAILLE_GARDER)[0] if inv is not None else None
    try:
        kodi = fiches_kodi()
    except Exception as e:
        C.journal("bibliothèque illisible : %r" % (e,), xbmc.LOGWARNING)
        kodi = {}
    locaux = {"uuid:" + u for us in R.connus().values() for u in us}
    r = SEUL.calculer(inv, garder, kodi, locaux, absence=absence or SEUL.MUETTE)
    rien = lien(action="rien")
    if r["etat"] != "ok":                                   # station muette ou relevé refusé : rien n'est dit « seul », tout est à vérifier
        ligne("À vérifier : " + r["raisons"][0], "Aucun film n'est dit seul sans la réponse de la station.", rien)
        par = {}
        for chemin, v in kodi.items():
            par.setdefault(chemin[len(S.MEDIA) + 1:].split("/")[0], []).append(v.get("titre") or os.path.basename(chemin))
        for nom in sorted(par):
            ligne(nom, "%s à vérifier" % pluriel(len(par[nom]), "titre", "titres"), rien)
            for t in sorted(par[nom], key=str.casefold):
                ligne("    " + t, "À vérifier : " + r["raisons"][0], rien)
        return None
    for d in r["disques"]:
        if p.get("id") and SEUL.txt(p["id"]) != SEUL.txt(d["id"] or ""):
            continue
        n = sum(t["verdict"] == SEUL.SEUL for t in d["titres"])
        v = sum(t["verdict"] == SEUL.VERIFIER for t in d["titres"])
        etat = "Branché" if d["present"] else "Débranché, vu le %s" % SEUL.date_txt(d["vu_le"])
        ligne(d["nom"], " · ".join(x for x in (etat, "%d seulement ici" % n, "%d à vérifier" % v if v else "") if x), rien)
        for t in d["titres"]:
            detail = VERDICTS[t["verdict"]] + (" : " + t["raison"] if t["raison"] else "") + (" : " + ", ".join(t["ou"]) if t["ou"] and t["verdict"] == SEUL.AILLEURS else "")
            ligne("    " + t["nom"], detail, rien)
    return None


# ---------------------------------------------------------------- santé des disques
def sante():
    if C.enfant():
        return ligne("Non disponible dans ce profil", "", lien(action="rien"))
    p, connus = S.presents(), R.connus()
    la = {u.casefold() for u in p.values() if u}
    mesures = SANTE.lire()
    rien = lien(action="rien")
    noms = sorted(set(connus) | {n for n in p if n in connus})
    for nom in noms:
        us = sorted(connus.get(nom) or ())
        present = nom in p or any(u.casefold() in la for u in us)
        a = next((SANTE.afficher("uuid:" + u, present, mesures) for u in us if ("uuid:" + u).casefold() in mesures), None) or SANTE.afficher("", present, mesures)
        ligne(nom, " · ".join(x for x in ("Branché" if present else "Débranché", a["texte"], a["detail"]) if x), rien)
    if not noms:
        ligne("Aucun disque connu", "Branche un disque USB : il apparaîtra ici.", rien)
    return None


def main():
    p = dict(urllib.parse.parse_qsl((sys.argv[2] if len(sys.argv) > 2 else "").lstrip("?")))
    a = p.get("action", "")
    try:
        if a == "ejecter":
            if not C.enfant():
                ejecter(p.get("nom", ""))
        elif a == "copies":
            if not C.enfant():
                copies(p.get("id", ""))
        elif a == "brancher":
            brancher(p)
        elif a in ("seul", "sante") and H >= 0:
            try:
                seul(p) if a == "seul" else sante()
            finally:
                xbmcplugin.setContent(H, "files")
                xbmcplugin.endOfDirectory(H, cacheToDisc=False)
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
        elif a == "copies":
            xbmcgui.Dialog().ok("Copies de la station", "Réglage non fait (détail dans le journal).")


main()
