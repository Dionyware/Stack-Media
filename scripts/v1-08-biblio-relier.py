#!/usr/bin/env python3
"""V1-08 (18/12/2026) : branche Radarr/Sonarr sur la bibliothèque Kodi PAR ÉVÉNEMENT (file de media-demandes, scripts/kodi-biblio-file.py).

  --simuler   : montre les changements
  --appliquer : Webhook « demandes » : + mise à niveau (onUpgrade) + renommage (onRename) (+ import par épisode onDownload pour Sonarr) ;
                connexion « Kodi AM6B+ » : import, mise à niveau, renommage et suppression de fichier (y c. pour mise à niveau) DÉSACTIVÉS (plus de scan global de Radarr/Sonarr, ni pendant
                une lecture). La connexion est conservée (désactivée) pour le retour. État d'avant : sauvegardes/mise-en-oeuvre-20261218/V1-08-relier.json
  --retour    : remet les deux connexions telles qu'avant (depuis ce fichier) = connexion Kodi native rétablie
Idempotent ; aucun secret affiché (les clés API sont lues dans secrets/apps.env).
"""
import json, os, sys, urllib.error, urllib.request

P = "/srv/media-stack/secrets/"
ETAT = "/srv/media-stack/sauvegardes/mise-en-oeuvre-20261218/V1-08-relier.json"


def env(f):
    d = {}
    for l in open(P + f):
        l = l.strip()
        if l and not l.startswith("#") and "=" in l:
            k, v = l.split("=", 1)
            d[k] = v
    return d


A = env("apps.env")
# Réparation 18/12 (contre-vérification V1) : les déclencheurs « suppression de fichier » (dont « pour mise à niveau ») relançaient
# aussi le scan Kodi de l'Arr (updateLibrary + alwaysUpdate, même pendant une lecture) : ils sont coupés à leur tour.
KODI_OFF_COMMUN = ["onDownload", "onUpgrade", "onRename"]
APPS = {"Radarr": dict(port=7878, cle=A["RADARR_API_KEY"], wh_on=["onUpgrade", "onRename"],
                       kodi_off=KODI_OFF_COMMUN + ["onMovieFileDelete", "onMovieFileDeleteForUpgrade"]),
        "Sonarr": dict(port=8989, cle=A["SONARR_API_KEY"], wh_on=["onDownload", "onUpgrade", "onRename"],
                       kodi_off=KODI_OFF_COMMUN + ["onEpisodeFileDelete", "onEpisodeFileDeleteForUpgrade"])}


def appel(a, m, c, corps=None):
    r = urllib.request.Request("http://127.0.0.1:%d/api/v3/%s" % (a["port"], c), method=m, data=None if corps is None else json.dumps(corps).encode(),
                               headers={"X-Api-Key": a["cle"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            t = f.read()
            return json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        print("ERREUR HTTP %s %s %s" % (e.code, m, c), file=sys.stderr)
        sys.exit(1)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer", "--retour"):
        print(__doc__)
        return 2
    mode = sys.argv[1]
    if mode == "--retour":
        if not os.path.exists(ETAT):
            print("état d'avant absent (%s) : rien à faire" % ETAT)
            return 1
        avant = json.load(open(ETAT))
        for nom, a in APPS.items():
            par = {n["name"]: n for n in appel(a, "GET", "notification")}
            for cn, drapeaux in avant.get(nom, {}).items():
                if cn in par:
                    n = par[cn]
                    n.update(drapeaux)
                    appel(a, "PUT", "notification/%d" % n["id"], n)
                    print("%s : « %s » rétabli %s" % (nom, cn, drapeaux))
        return 0
    avant = json.load(open(ETAT)) if os.path.exists(ETAT) else {}
    for nom, a in APPS.items():
        par = {n["name"]: n for n in appel(a, "GET", "notification")}
        if "demandes" not in par or "Kodi AM6B+" not in par:
            print("%s : connexion « demandes » ou « Kodi AM6B+ » absente : arrêt" % nom)
            return 1
        wh, ko = par["demandes"], par["Kodi AM6B+"]
        KODI_OFF = a["kodi_off"]
        if nom not in avant:   # état d'avant enregistré une seule fois (premier --appliquer)
            avant[nom] = {"demandes": {k: wh[k] for k in a["wh_on"]}, "Kodi AM6B+": {k: ko[k] for k in KODI_OFF}}
        for k in KODI_OFF:   # déclencheur ajouté après coup : son état d'avant est enregistré à la première coupure
            avant[nom].setdefault("Kodi AM6B+", {}).setdefault(k, ko[k])
        print("%s : Webhook « demandes » %s -> True ; « Kodi AM6B+ » %s -> False" % (
            nom, {k: wh[k] for k in a["wh_on"]}, {k: ko[k] for k in KODI_OFF}))
        if mode == "--simuler":
            continue
        os.makedirs(os.path.dirname(ETAT), exist_ok=True)
        json.dump(avant, open(ETAT, "w"), indent=1)
        for k in a["wh_on"]:
            wh[k] = True
        appel(a, "PUT", "notification/%d" % wh["id"], wh)
        for k in KODI_OFF:
            ko[k] = False
        appel(a, "PUT", "notification/%d" % ko["id"], ko)
        print("  enregistré")
    return 0


sys.exit(main())
