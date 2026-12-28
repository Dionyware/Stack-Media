# -*- coding: utf-8 -*-
"""Réécritures de TMDb Helper qui renvoient les vidéos YouTube vers plugin.video.bandes.annonces (source unique, ba-autres-videos-20261227).

Utilisé par :
  - service.py de l'add-on (sur la box, toutes les 10 minutes : remet ce qui manque après une mise à jour de TMDb Helper) ;
  - la station, sur une copie locale des fichiers de TMDb Helper (scripts/ba-autres-videos-box.sh), en ligne de commande :
      python3 -I reecritures.py controler|appliquer|retour-autres RACINE
    RACINE = dossier plugin.video.themoviedb.helper (ou copie contenant les mêmes chemins relatifs).
    controler     : lecture seule ; une ligne par réécriture : « pose », « absent » ou « version inconnue » (motif d'origine introuvable).
    appliquer     : pose ce qui manque en remplaçant le MOTIF (jamais le fichier entier) ; motif introuvable = refus propre (code 3), rien écrit
                    pour ce fichier. Idempotent.
    retour-autres : retire seulement la réécriture « autres vidéos » (remplacement inverse, à l'octet près). Les deux réécritures de la
                    bande-annonce principale (14/12) ne sont retirées que par scripts/trailers-box.sh --retour.
Aucune dépendance à Kodi (bibliothèque standard seulement)."""
import glob
import os
import sys

MARQUE = "# bandes-annonces: "
YT = "plugin://plugin.video.youtube/play/?video_id="
LIB = "resources/tmdbhelper/lib/items/database/"
COPIE = ".avant-bandes-annonces"

# (nom, fichier relatif à RACINE, motif d'origine, texte de remplacement)
# Les deux premières sont celles du 14/12 (bande-annonce principale), texte inchangé à l'octet près.
REECRITURES = [
    ("principale-fiches", LIB + "itemmeta_factories/concrete_classes/baseroutes.py",
     "    trailer = (('video', None), 'path', 'trailer')\n",
     "    trailer = (('video', None), lambda i: i['path'] and (('plugin://plugin.video.bandes.annonces/?pid=%s&yt=%s&lang=%s' % "
     "(i['parent_id'], i['key'], i['iso_language'] or '')) if i['key'] and i['path'].startswith('" + YT + "') else i['path']), "
     "'trailer')  " + MARQUE + "via le service de la station (plugin.video.bandes.annonces)\n"),
    ("principale-memorisees", LIB + "details/storedmetadata.py",
     "        return json.loads(row[0])\n",
     "        data = json.loads(row[0])  " + MARQUE + "fiche mémorisée : lien YouTube -> add-on bandes-annonces\n"
     "        t = (data.get('infolabels') or {}).get('trailer') or ''\n"
     "        if t.startswith('" + YT + "'):\n"
     "            k = {'movie': 'movie', 'tvshow': 'tv'}.get(data['infolabels'].get('mediatype'))\n"
     "            tm = (data.get('unique_ids') or {}).get('tmdb')\n"
     "            data['infolabels']['trailer'] = 'plugin://plugin.video.bandes.annonces/?yt=' + t[len('" + YT + "'):] + (('&type=%s&tmdb=%s' % (k, tm)) if k and tm else '')\n"
     "        return data\n"),
    # ba-autres-videos-20261227 : liste « Autres vidéos » (route info=videos, fenêtres 1122/1123 et catégorie « Vidéos » de la fiche d'AF3).
    # Identifiant YouTube seul (pas de tmdb) : le service de la station lit CETTE vidéo, sans rechercher de VF à la place.
    ("autres-videos", LIB + "baseview_factories/concrete_classes/videos.py",
     "        item['path'] = i['path']\n",
     "        item['path'] = ('plugin://plugin.video.bandes.annonces/?yt=%s' % i['key']) if i['key'] and (i['path'] or '').startswith('"
     + YT + "') else i['path']  " + MARQUE + "autres vidéos via le service de la station\n"),
]


# Variantes déjà posées par des versions antérieures du service (reconnues comme « pose », jamais réécrites).
VARIANTES = {
    "principale-fiches": [REECRITURES[0][3].replace("startswith('" + YT + "')", "startswith('plugin://plugin.video.youtube/play/')")],
}


def _lire(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def etat_un(racine, rel, originale, nouvelle):
    p = os.path.join(racine, rel)
    if not os.path.exists(p):
        return "version inconnue"
    t = _lire(p)
    if nouvelle in t or any(v in t for v in VARIANTES.get(_nom(rel), [])):
        return "pose"
    return "absent" if t.count(originale) == 1 else "version inconnue"


def _nom(rel):
    return next(n for n, r, _o, _n in REECRITURES if r == rel)


def controler(racine):
    return [(nom, etat_un(racine, rel, o, n)) for nom, rel, o, n in REECRITURES]


def _ecrire(p, t):
    n = p + ".tmp-bandes-annonces"
    with open(n, "w", encoding="utf-8") as f:
        f.write(t)
    os.replace(n, p)
    # les .pyc de CoreELEC sont en mode « unchecked-hash » : Python ne les revalide pas, il faut les retirer (recréés au prochain import)
    for pyc in glob.glob(os.path.join(os.path.dirname(p), "__pycache__", os.path.basename(p)[:-3] + ".*.pyc")):
        os.remove(pyc)


def appliquer(racine, log=print):
    """Pose ce qui manque. Retourne (liste des réécritures posées maintenant, liste des refus)."""
    poses, refus = [], []
    for nom, rel, originale, nouvelle in REECRITURES:
        p = os.path.join(racine, rel)
        e = etat_un(racine, rel, originale, nouvelle)
        if e == "pose":
            continue
        if e != "absent":
            refus.append(nom)
            log("%s : motif introuvable dans %s (version de TMDb Helper inconnue), rien modifié" % (nom, os.path.basename(rel)))
            continue
        t = _lire(p)
        if not os.path.exists(p + COPIE):
            with open(p + COPIE, "w", encoding="utf-8") as f:
                f.write(t)
        _ecrire(p, t.replace(originale, nouvelle, 1))
        poses.append(nom)
        log("%s : posée dans %s" % (nom, os.path.basename(rel)))
    return poses, refus


def retour_autres(racine, log=print):
    for nom, rel, originale, nouvelle in REECRITURES:
        if nom != "autres-videos":
            continue
        p = os.path.join(racine, rel)
        if os.path.exists(p) and nouvelle in _lire(p):
            _ecrire(p, _lire(p).replace(nouvelle, originale, 1))
            log("%s : retirée de %s" % (nom, os.path.basename(rel)))
        if os.path.exists(p + COPIE) and _lire(p + COPIE) == _lire(p):
            os.remove(p + COPIE)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("controler", "appliquer", "retour-autres"):
        sys.stderr.write("mode attendu : controler|appliquer|retour-autres RACINE\n")
        sys.exit(2)
    mode, racine = sys.argv[1], sys.argv[2]
    code = 0
    if mode == "appliquer":
        code = 3 if appliquer(racine)[1] else 0
    elif mode == "retour-autres":
        retour_autres(racine)
    for nom, e in controler(racine):
        print("%s : %s" % (nom, e))
    sys.exit(code)
