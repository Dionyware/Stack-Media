#!/usr/bin/env python3
"""import-noms-debrid.py (chaine-import-20261228) : import d'un fichier DÉJÀ téléchargé que Radarr / Sonarr n'arrive pas à lire par son nom.

Le cas : Radarr prend « Titre.Du.Film.2015.MULTI.VFF.1080p.WEB.AAC.2.0.x264-Equipe », le débrideur rend le fichier
sous le nom « Titre Du Film - Film.mkv ». Radarr sait pour quel film c'est (même identifiant de téléchargement), mais ne lit ni qualité ni
langues dans ce nom : l'élément reste dans la file, « importPending », avertissement « Unable to parse file », sans jamais échouer ni alerter.

Ce que fait l'outil, pour chaque élément de la file dans cet état depuis au moins ATTENTE_MIN minutes :
  1. retrouve l'événement « grabbed » du MÊME identifiant de téléchargement (historique de l'application) : c'est la version que la chaîne
     automatique a elle-même prise ; sa qualité, ses langues et son équipe sont celles de l'import ;
  2. lit ce que l'application propose pour ce téléchargement (GET /manualimport) : le fichier déjà là, et ses seuls motifs de refus ;
  3. PROPOSE l'import de ce fichier vers le film ou la série de la demande (commande ManualImport, mode « auto » : un lien, rien à télécharger).

Ce qu'il ne fait jamais : aucune recherche, aucun choix ni prise d'une autre version, aucun retrait de la file, aucune liste noire.
Refus (dits en clair, rien n'est importé) :
  - titre rangé sur le Trident (/data/trident/…) ;
  - pas d'événement « grabbed » pour cet identifiant, ou qualité inconnue dans cet événement ;
  - un autre motif de refus que le nom illisible sur le fichier (pas meilleur, extrait, épisodes inattendus…) : la décision de
    l'application n'est pas contournée ;
  - film : pas exactement un fichier vidéo ; série : fichier dont les épisodes ne sont pas établis (ni par l'application, ni par
    « un seul épisode pris, un seul fichier ») ;
  - déjà tenté une fois pour cet identifiant (un seul essai : au-delà, c'est à faire à la main).

usage : python3 -I import-noms-debrid.py [--simuler | --signaler | --appliquer | --etat]
  --simuler (défaut) : lit (GET seulement), affiche les propositions et les refus. N'écrit rien, n'envoie rien.
  --signaler         : comme --simuler, et note l'état, écrit propositions.json et envoie UNE notification par élément nouveau
                       (« Import bloqué : … »). Toujours aucune écriture dans Radarr / Sonarr. C'est le mode de la minuterie.
  --appliquer        : envoie la commande ManualImport des propositions (MAX_PAR_PASSE au plus), note l'essai, notifie.
  --etat             : affiche l'état noté.
État : /var/lib/media-import-noms (IMPORT_NOMS_ETAT pour les essais). Journal : journal.log au même endroit.
Retour arrière d'un import : le fichier remplacé est dans la corbeille de l'application (durée : qualite_lib.corbeille_jours()) ;
retour de l'outil : systemctl disable --now media-import-noms-debrid.timer.
Code 0 : rien à dire ou fait ; 1 : une application n'a pas répondu ou une commande a été refusée ; 2 : usage.
Essais : python3 -I scripts/tests/import-noms-debrid-test.py (hors ligne, faux Radarr et faux Sonarr).
"""
import json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import chaine_lib as cl   # noqa: E402
import lib_commun as lc   # noqa: E402

DOSSIER = os.environ.get("IMPORT_NOMS_ETAT", "/var/lib/media-import-noms")
ETAT, JOURNAL, PROPOSITIONS = DOSSIER + "/etat.json", DOSSIER + "/journal.log", DOSSIER + "/propositions.json"
ATTENTE_MIN = 30          # l'application réessaie seule chaque minute : on ne regarde qu'un élément resté bloqué
MAX_PAR_PASSE = 3
MENAGE_J = 30
RX_ILLISIBLE = re.compile(r"unable to parse file", re.I)
RX_EXTRAIT = re.compile(r"sample|trailer", re.I)
ECRIRE = [False]


def log(m):
    lc.journal(m, JOURNAL if ECRIRE[0] else None)


def charger():
    try:
        with open(ETAT, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"elements": {}}


def sauver(chemin, d):
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def concerne(r):
    """Élément de la file bloqué pour la SEULE raison du nom illisible."""
    ms = cl.messages(r)
    return ((r.get("trackedDownloadState") or "").lower() in ("importpending", "importblocked")
            and (r.get("trackedDownloadStatus") or "").lower() == "warning" and bool(ms) and all(RX_ILLISIBLE.search(m) for m in ms))


def prise(arr, app, r):
    """Événements « grabbed » du même identifiant de téléchargement (du plus récent au plus ancien)."""
    dl = (r.get("downloadId") or "").upper()
    if app == "radarr":
        h = arr.get("/history/movie", movieId=r["movieId"]) or []
    else:
        h = arr.get("/history/series", seriesId=r["seriesId"]) or []
    evs = [x for x in h if x.get("eventType") == "grabbed" and (x.get("downloadId") or "").upper() == dl]
    return sorted(evs, key=lambda x: x.get("date") or "", reverse=True)


def qualite_connue(q):
    nom = (((q or {}).get("quality") or {}).get("name") or "").strip()
    return bool(nom) and nom.lower() != "unknown"


def proposer(arr, app, r):
    """-> (proposition | None, raison du refus | None). Lecture seule."""
    dl = (r.get("downloadId") or "").upper()
    ident = r.get("movieId") if app == "radarr" else r.get("seriesId")
    if not dl or not ident:
        return None, "téléchargement sans identifiant ou sans titre rattaché"
    if cl.sur_trident(cl.chemin_titre(app, r)):
        return None, "titre rangé sur le Trident : jamais d'import proposé"
    evs = prise(arr, app, r)
    if not evs:
        return None, "aucun événement « grabbed » pour cet identifiant de téléchargement"
    g = evs[0]
    if not qualite_connue(g.get("quality")):
        return None, "qualité inconnue dans l'événement « grabbed »"
    cle_id = "movieId" if app == "radarr" else "seriesId"
    items = arr("GET", "/manualimport?downloadId=%s&%s=%d&filterExistingFiles=false" % (dl, cle_id, ident), delai=200) or []
    vids = [x for x in items if (x.get("path") or "").lower().endswith(cl.VIDEO) and not RX_EXTRAIT.search(os.path.basename(x["path"]))]
    if not vids:
        return None, "aucun fichier vidéo dans le téléchargement"
    for x in vids:
        autres = [j.get("reason") or "" for j in x.get("rejections") or [] if not RX_ILLISIBLE.search(j.get("reason") or "")]
        if autres:
            return None, "autre motif de refus de l'application sur %s : %s" % (os.path.basename(x["path"]), autres[0][:120])
        t = (x.get("movie") if app == "radarr" else x.get("series")) or {}
        if t.get("id") not in (None, ident):
            return None, "l'application rattache %s à un autre titre" % os.path.basename(x["path"])
    commun = {"quality": g["quality"], "languages": g.get("languages") or [], "releaseGroup": (g.get("data") or {}).get("releaseGroup") or "",
              "downloadId": dl}
    files = []
    if app == "radarr":
        if len(vids) != 1:
            return None, "%d fichiers vidéo pour un film : à faire à la main" % len(vids)
        files.append(dict(commun, path=vids[0]["path"], movieId=ident, indexerFlags=vids[0].get("indexerFlags") or 0))
    else:
        pris = sorted({x.get("episodeId") for x in evs if x.get("episodeId")})
        for x in vids:
            ids = sorted(e["id"] for e in (x.get("episodes") or []) if e.get("id"))
            if not ids and len(vids) == 1 and len(pris) == 1:
                ids = pris
            if not ids or not set(ids) <= set(pris):
                return None, "épisodes de %s non établis : à faire à la main" % os.path.basename(x["path"])
            files.append(dict(commun, path=x["path"], seriesId=ident, episodeIds=ids, indexerFlags=x.get("indexerFlags") or 0,
                              releaseType=x.get("releaseType") or (g.get("data") or {}).get("releaseType") or "singleEpisode"))
    return {"app": app, "nom": cl.nom_element(app, r), "download_id": dl, "fichier_recu": r.get("title") or "",
            "version_prise": g.get("sourceTitle") or "", "qualite": g["quality"]["quality"]["name"],
            "langues": [l.get("name") for l in g.get("languages") or []], "prise_le": g.get("date"), "files": files}, None


def notifier(titre, msg):
    """Notification « à voir » ; pendant les heures calmes elle part sur le sujet de nuit, repris par le bilan du matin (comme qualite_lib.ntfy)."""
    sujet = None
    try:
        import nuit_calme
        sujet = nuit_calme.sujet(False)
    except Exception:
        pass
    return lc.ntfy(titre, msg, 3, ["inbox_tray"], categorie="avoir", topic=sujet)


def passage(mode, maintenant=None, arrs=None, envoyer=None):
    maintenant = maintenant or time.time()
    appliquer, noter = mode == "--appliquer", mode in ("--signaler", "--appliquer")
    ECRIRE[0] = noter
    envoyer = envoyer or notifier
    arrs = arrs or {a: cl.Arr(a, ecriture=appliquer) for a in cl.APPS}
    etat, code, propositions, refus, faits = charger(), 0, [], [], 0
    for app in ("radarr", "sonarr"):
        arr = arrs[app]
        try:
            file_ = cl.file_complete(arr)
        except Exception as e:
            log("%s : file illisible (%s)" % (app, type(e).__name__))
            code = 1
            continue
        vus = set()
        for r in file_:
            dl = (r.get("downloadId") or "").upper()
            if not concerne(r) or dl in vus:
                continue
            vus.add(dl)
            nom = cl.nom_element(app, r)
            age = maintenant - cl.epoch(r.get("added")) if r.get("added") else None
            if age is not None and age < ATTENTE_MIN * 60:
                log("%s : %s bloqué depuis %s seulement : on laisse l'application réessayer" % (app, nom, cl.duree_fr(age)))
                continue
            k = app + ":" + dl
            fiche = etat["elements"].setdefault(k, {"nom": nom, "vu": cl.iso(maintenant)})
            fiche["vu"] = cl.iso(maintenant)          # dernier passage où il était encore bloqué (ménage à MENAGE_J jours)
            try:
                p, raison = proposer(arr, app, r)
            except Exception as e:
                log("%s : %s : lecture impossible (%s)" % (app, nom, type(e).__name__))
                code = 1
                continue
            if p and fiche.get("essai"):
                p, raison = None, "import déjà tenté le %s et toujours bloqué : à faire à la main" % fiche["essai"]
            depuis = " depuis %s" % cl.duree_fr(age) if age is not None else ""
            if p is None:
                refus.append({"app": app, "nom": nom, "download_id": dl, "fichier_recu": r.get("title") or "", "raison": raison})
                log("%s : %s bloqué%s (« %s ») : pas d'import proposé : %s" % (app, nom, depuis, r.get("title") or "", raison))
                if noter and not fiche.get("signale"):
                    if envoyer("Import bloqué : %s" % nom, "Le fichier est arrivé (« %s ») mais %s ne sait pas le lire par son nom, et l'outil ne "
                               "propose pas de l'importer : %s." % (r.get("title") or "", app.capitalize(), raison)):
                        fiche["signale"] = cl.iso(maintenant)
                fiche["raison"] = raison
                continue
            propositions.append(p)
            log("%s : %s bloqué%s : proposition d'import de « %s » comme %s, %s (version prise : %s)" % (
                app, nom, depuis, p["fichier_recu"], p["qualite"], "+".join(p["langues"]) or "langues inconnues", p["version_prise"]))
            if not appliquer:
                if noter and not fiche.get("signale"):
                    if envoyer("Import bloqué : %s" % nom, "Le fichier est arrivé (« %s ») mais %s ne sait pas le lire par son nom. Import possible "
                               "tel que la version prise (%s, %s) : scripts/qualite/import-noms-debrid.py --appliquer" % (
                                   p["fichier_recu"], app.capitalize(), p["qualite"], "+".join(p["langues"]) or "langues inconnues")):
                        fiche["signale"] = cl.iso(maintenant)
                continue
            if faits >= MAX_PAR_PASSE:
                log("%s : %s : plafond de %d imports par passage atteint, au passage suivant" % (app, nom, MAX_PAR_PASSE))
                continue
            try:
                c = arr("POST", "/command", {"name": "ManualImport", "importMode": "auto", "files": p["files"]})
            except Exception as e:
                log("%s : %s : commande d'import refusée (%s)" % (app, nom, type(e).__name__))
                code = 1
                continue
            faits += 1
            fiche["essai"] = cl.iso(maintenant)
            fiche["commande"] = (c or {}).get("id")
            log("%s : %s : import demandé (commande %s, %d fichier(s))" % (app, nom, fiche["commande"], len(p["files"])))
            envoyer("Import débloqué : %s" % nom, "« %s » est importé comme %s (%s), tel que la version prise par %s." % (
                p["fichier_recu"], p["qualite"], "+".join(p["langues"]) or "langues inconnues", app.capitalize()))
    if not propositions and not refus:
        log("rien de bloqué par un nom illisible")
    if noter:
        etat["elements"] = {k: v for k, v in etat["elements"].items() if maintenant - cl.epoch(v.get("vu")) <= MENAGE_J * 86400}
        sauver(ETAT, etat)
        sauver(PROPOSITIONS, {"genere": cl.iso(maintenant), "propositions": propositions, "refus": refus})
    elif propositions:
        print("SIMULATION : rien n'est importé. Pour importer : %s --appliquer" % os.path.basename(__file__))
    return code, propositions, refus


def main(a):
    mode = a[0] if a else "--simuler"
    if mode not in ("--simuler", "--signaler", "--appliquer", "--etat") or len(a) > 1:
        print(__doc__.split("usage :")[1].split("État :")[0], file=sys.stderr)
        return 2
    if mode == "--etat":
        print(json.dumps(charger(), ensure_ascii=False, indent=1))
        return 0
    return passage(mode)[0]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
