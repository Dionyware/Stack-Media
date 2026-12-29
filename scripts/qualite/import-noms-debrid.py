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
Titre rangé sur le Trident (/data/trident/…) : jamais d'import (un import remplacerait la copie du propriétaire par le nouveau fichier seul).
  trident-fusion-20261228 : pour un FILM, l'outil lance la SIMULATION de scripts/qualite/trident-fusion.py (lecture seule : pistes, durées,
  calage mesuré) et note dans propositions.json, sous « fusions », une « fusion possible » avec la commande exacte, ou sous « refus » le
  refus motivé. La fusion elle-même n'est JAMAIS lancée d'ici, même avec --appliquer : le propriétaire décide titre par titre. Une simulation par
  identifiant, refaite après FUSION_REFAIRE_H heures ; MAX_FUSIONS_PAR_PASSE par passage.
  trident-fusion-series-20261229 : pour une SÉRIE du Trident, même simulation, ÉPISODE PAR ÉPISODE (--download-id et --sonarr-episode-id) :
  un téléchargement = une ligne sous « fusions » dès qu'un épisode est fusionnable, avec « episodes » (verdict et raison de chacun,
  « en attente » tant que sa simulation n'est pas faite) ; aucun épisode fusionnable : une ligne sous « refus ». MAX_EPISODES_PAR_PASSE
  simulations d'épisode par passage, et plus aucune après BUDGET_EPISODES_S secondes de passage (l'unité est limitée à 15 min).
Refus (dits en clair, rien n'est importé) :
  - pas d'événement « grabbed » pour cet identifiant, ou qualité inconnue dans cet événement ;
  - un autre motif de refus que le nom illisible sur le fichier (pas meilleur, extrait, épisodes inattendus…) : la décision de
    l'application n'est pas contournée ;
  - film : pas exactement un fichier vidéo ; série : fichier dont les épisodes ne sont pas établis (ni par l'application, ni par
    « un seul épisode pris, un seul fichier ») ;
  - import déjà demandé une fois pour cet identifiant (un seul essai : au-delà, c'est à faire à la main).

contre-lecture-20261229 (I5) : la commande ManualImport est ASYNCHRONE : l'application répond « reçue », pas « importé ». L'outil disait
« importé » aussitôt et ne relisait jamais rien. Désormais :
  - --appliquer notifie « import demandé » et note le numéro de la commande renvoyé ;
  - au passage suivant (minuterie --signaler comprise, GET seulement), l'état de la commande est relu (GET /command/<numéro>) avec la
    file : élément sorti de la file = noté dans l'état, sans notification ; commande encore en cours = on attend (ESSAI_PATIENCE_MIN
    minutes au plus) ; élément toujours bloqué = UNE alerte « import demandé mais toujours bloqué », avec l'état de la commande ;
  - les titres des notifications restent « Import bloqué : … » : c'est la seule forme que la politique des notifications connaît pour
    un titre pas encore rangé (lib_commun, règle import-noms) ; « demandé » et « toujours bloqué » sont dits dans le texte ;
  - journal.log est borné (JOURNAL_MAX octets : seule la fin est gardée) ;
  - droits (droits-propositions-20261229) : la page lit propositions.json, et lui seul. L'unité tourne avec Group=media et un dossier
    d'état en 0750 root:media ; propositions.json est écrit en 0640 avec le groupe du dossier, etat.json, journal.log et verrou en 0600
    (masque 077 pendant tout passage qui écrit, mode posé AVANT le renommage, fichiers déjà là resserrés au début du passage) ;
  - un verrou (flock sur <état>/verrou) sépare la minuterie --signaler d'un --appliquer manuel : deux passages n'écrivent jamais l'état
    en même temps. Verrou tenu : --signaler saute son passage (code 0), --appliquer attend VERROU_ATTENTE_S secondes puis renonce (code 1).

usage : python3 -I import-noms-debrid.py [--simuler | --signaler | --appliquer | --etat]
  --simuler (défaut) : lit (GET seulement), affiche les propositions et les refus. N'écrit rien, n'envoie rien.
  --signaler         : comme --simuler, et note l'état, écrit propositions.json et envoie UNE notification par élément nouveau
                       (« Import bloqué : … »). Toujours aucune écriture dans Radarr / Sonarr. C'est le mode de la minuterie.
                       propositions.json : « propositions » (imports), « fusions » (films et épisodes du Trident, commande à lancer),
                       « refus ».
  --appliquer        : envoie la commande ManualImport des propositions (MAX_PAR_PASSE au plus), note l'essai et le numéro de la
                       commande, notifie « import demandé ». Le résultat est relu au passage suivant.
  --etat             : affiche l'état noté.
État : /var/lib/media-import-noms (IMPORT_NOMS_ETAT pour les essais). Journal : journal.log au même endroit.
Retour arrière d'un import : le fichier remplacé est dans la corbeille de l'application (durée : qualite_lib.corbeille_jours()) ;
retour de l'outil : systemctl disable --now media-import-noms-debrid.timer.
Code 0 : rien à dire ou fait ; 1 : une application n'a pas répondu, une commande a été refusée, ou --appliquer n'a pas eu le verrou ;
2 : usage.
Essais : python3 -I scripts/tests/import-noms-debrid-test.py (hors ligne, faux Radarr et faux Sonarr).
"""
import fcntl, json, os, re, stat, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import chaine_lib as cl   # noqa: E402
import lib_commun as lc   # noqa: E402

DOSSIER = os.environ.get("IMPORT_NOMS_ETAT", "/var/lib/media-import-noms")
ETAT, JOURNAL, PROPOSITIONS = DOSSIER + "/etat.json", DOSSIER + "/journal.log", DOSSIER + "/propositions.json"
VERROU = DOSSIER + "/verrou"                       # flock : un seul passage qui écrit l'état à la fois (minuterie --signaler / --appliquer manuel)
VERROU_ATTENTE_S = 60                              # --appliquer attend ce temps le passage en cours ; --signaler n'attend pas (il repasse)
MODE_PUBLIC = 0o640                                # propositions.json : lu par la page (groupe du dossier d'état) ; tout le reste en 0600
JOURNAL_MAX, JOURNAL_GARDE = 1 << 20, 1 << 19      # journal.log : au-delà de 1 Mio, seuls les 512 derniers Kio sont gardés
ESSAI_PATIENCE_MIN = 60   # commande d'import encore « en attente » ou « en cours » : on attend ce temps avant de la dire bloquée
EN_COURS = ("queued", "started")
ETATS_COMMANDE = {"queued": "en attente", "started": "en cours", "completed": "terminée", "failed": "en échec", "aborted": "interrompue",
                  "cancelled": "annulée", "orphaned": "abandonnée"}
ATTENTE_MIN = 30          # l'application réessaie seule chaque minute : on ne regarde qu'un élément resté bloqué
MAX_PAR_PASSE = 3
MENAGE_J = 30
MAX_FUSIONS_PAR_PASSE = 1 # simulations de fusion (lecture de deux fichiers, 10 s à quelques minutes) par passage
FUSION_REFAIRE_H = 24     # une simulation conclue (possible ou refus) n'est pas refaite avant ; un report ou une erreur l'est au passage suivant
FUSION_DELAI_S = 600
MAX_EPISODES_PAR_PASSE = 4   # simulations d'épisode (plus courtes que celle d'un film) par passage
BUDGET_EPISODES_S = 240      # plus de nouvelle simulation d'épisode après ce temps de passage : 240 + FUSION_DELAI_S < TimeoutStartSec (900)
OUTIL_FUSION = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trident-fusion.py")
OUTIL_FUSION_PROD = "/srv/media-stack/scripts/qualite/trident-fusion.py"     # chemin écrit dans les commandes proposées
RX_ILLISIBLE = re.compile(r"unable to parse file", re.I)
RX_EXTRAIT = re.compile(r"sample|trailer", re.I)
ECRIRE = [False]


def log(m):
    lc.journal(m, JOURNAL if ECRIRE[0] else None)


def ecrire_atomique(chemin, donnees, mode=0o600, groupe=None):
    """Écrit `donnees` (octets) dans chemin + « .tmp », pose le mode (et le groupe) sur ce fichier ENCORE temporaire, puis le renomme :
    le fichier final n'existe jamais avec des droits plus larges que `mode`. Un « .tmp » resté d'un passage interrompu est supprimé d'abord
    (jamais réemployé : ses droits et son contenu ne comptent pas)."""
    tmp = chemin + ".tmp"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        if groupe is not None and os.fstat(f.fileno()).st_gid != groupe:
            os.fchown(f.fileno(), -1, groupe)
        os.fchmod(f.fileno(), mode)
        f.write(donnees)
    os.replace(tmp, chemin)


def serrer():
    """Début d'un passage qui écrit : masque 077 (journal, verrou et tout fichier créé ensuite naissent en 0600), puis les fichiers déjà là
    sont remis à leurs droits : 0600 pour tous, sauf propositions.json (0640, groupe du dossier : c'est le seul que lit la page).
    Nécessaire après un changement de groupe du dossier : systemd donne alors le nouveau groupe à tout son contenu, sans toucher aux modes.
    Le dossier lui-même n'est pas touché (systemd le règle : StateDirectoryMode)."""
    os.umask(0o077)
    try:
        groupe = os.stat(DOSSIER).st_gid
        noms = os.listdir(DOSSIER)
    except OSError:
        return
    for nom in noms:
        chemin = os.path.join(DOSSIER, nom)
        try:
            st = os.lstat(chemin)
            if not stat.S_ISREG(st.st_mode):
                continue
            public = chemin == PROPOSITIONS
            if public and st.st_gid != groupe:
                os.chown(chemin, -1, groupe)
            voulu = MODE_PUBLIC if public else 0o600
            if stat.S_IMODE(st.st_mode) != voulu:
                os.chmod(chemin, voulu)
        except OSError:
            pass


def borner_journal():
    """journal.log au-delà de JOURNAL_MAX : seule la fin (JOURNAL_GARDE octets, à partir d'une ligne entière) est gardée."""
    try:
        if os.path.getsize(JOURNAL) <= JOURNAL_MAX:
            return False
        with open(JOURNAL, "rb") as f:
            f.seek(-min(JOURNAL_GARDE, JOURNAL_MAX), os.SEEK_END)
            fin = f.read().split(b"\n", 1)[-1]
        ecrire_atomique(JOURNAL, fin)
        return True
    except OSError:
        return False


def verrou_prendre(attente=0):
    """flock exclusif sur VERROU. -> fichier ouvert (à fermer pour rendre le verrou), ou None si un autre passage le tient encore après
    `attente` secondes. Le noyau rend le verrou à la mort du processus : jamais de verrou orphelin."""
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    serrer()
    f = open(VERROU, "a")
    fin = time.monotonic() + attente
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError:
            if time.monotonic() >= fin:
                f.close()
                return None
            time.sleep(min(0.5, max(0.05, attente / 20)))


def etat_commande(arr, ident):
    """État de la commande d'import `ident` (GET /command/<id>). -> (status, texte français). status : celui de l'application,
    « absente » (inconnue de l'application : purgée, ou jamais reçue), « illisible » (pas de réponse)."""
    if not ident:
        return "absente", "numéro de commande non reçu"
    try:
        c = arr("GET", "/command/%d" % int(ident)) or {}
    except Exception as e:
        if getattr(e, "code", None) == 404:
            return "absente", "commande %s inconnue de l'application" % ident
        return "illisible", "commande %s : état illisible (%s)" % (ident, type(e).__name__)
    st = str(c.get("status") or "").lower()
    texte = "commande %s : %s" % (ident, ETATS_COMMANDE.get(st, st or "état inconnu"))
    if st == "completed":
        res = str(c.get("result") or "").lower()
        texte += {"successful": " sans erreur", "unsuccessful": " sans succès"}.get(res, "")
    msg = " ".join(str(c.get("exception") or c.get("message") or "").split())
    if msg and st not in ("completed",) + EN_COURS:
        texte += " (%s)" % msg[:160]
    return st or "inconnu", texte


def charger():
    try:
        with open(ETAT, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"elements": {}}


def sauver(chemin, d, public=False):
    """public : lisible par le groupe du dossier d'état (0640) ; sinon 0600. Seul propositions.json est public."""
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)
    donnees = json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")
    if public:
        ecrire_atomique(chemin, donnees, MODE_PUBLIC, os.stat(DOSSIER).st_gid)
    else:
        ecrire_atomique(chemin, donnees)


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


def simuler_fusion(dl, episode=None):
    """Simulation de trident-fusion.py pour cet identifiant de téléchargement (processus séparé, lecture seule). -> dict (verdict, raison…).
    episode : identifiant Sonarr d'un épisode de ce téléchargement (un épisode par simulation)."""
    import subprocess
    try:
        r = subprocess.run([sys.executable, "-I", OUTIL_FUSION, "--simuler", "--download-id", dl, "--json"]
                           + (["--sonarr-episode-id", str(int(episode))] if episode else []), capture_output=True, timeout=FUSION_DELAI_S)
        d = json.loads((r.stdout.decode(errors="replace").strip().splitlines() or ["{}"])[-1])
        return d if isinstance(d, dict) and d.get("verdict") else {"verdict": "erreur", "raison": "simulation sans réponse (code %d)" % r.returncode}
    except subprocess.TimeoutExpired:
        return {"verdict": "erreur", "raison": "simulation trop longue (plus de %d s)" % FUSION_DELAI_S}
    except (OSError, ValueError) as e:
        return {"verdict": "erreur", "raison": "simulation impossible (%s)" % type(e).__name__}


def fusion_trident(app, r, fiche, maintenant, noter, compteur, simuler):
    """Titre du Trident -> (fusion possible | None, raison du refus | None). Lecture seule ; résultat gardé dans la fiche (--signaler)."""
    if app != "radarr":
        return None, "titre rangé sur le Trident : jamais d'import proposé (série : voir fusion_serie_trident)"
    dl = (r.get("downloadId") or "").upper()
    if not dl or not r.get("movieId"):
        return None, "titre rangé sur le Trident : téléchargement sans identifiant ou sans film rattaché"
    d = fiche.get("fusion")
    if not (d and d.get("verdict") in ("possible", "refus") and maintenant - cl.epoch(d.get("genere")) < FUSION_REFAIRE_H * 3600):
        if compteur[0] >= MAX_FUSIONS_PAR_PASSE:
            return None, "titre rangé sur le Trident : simulation de fusion au passage suivant (%d par passage)" % MAX_FUSIONS_PAR_PASSE
        compteur[0] += 1
        d = dict(simuler(dl) or {}, genere=cl.iso(maintenant))
        if noter:
            fiche["fusion"] = {k: d.get(k) for k in ("verdict", "raison", "genere", "decalage_ms", "mesures", "plan", "non_reprises",
                                                     "fichier_final", "commande", "version_prise", "ancien", "nouveau")}
    if d.get("verdict") == "possible" and d.get("commande"):
        return {"app": app, "nom": cl.nom_element(app, r), "download_id": dl, "radarr_id": r["movieId"], "fichier_recu": r.get("title") or "",
                "verdict": "fusion possible", "version_prise": d.get("version_prise") or "", "decalage_ms": d.get("decalage_ms"),
                "mesures": d.get("mesures") or [], "plan": d.get("plan") or [], "non_reprises": d.get("non_reprises") or [],
                "fichier_final": d.get("fichier_final") or "", "commande": d["commande"], "simule_le": d.get("genere")}, None
    mot = {"refus": "fusion refusée", "report": "simulation de fusion reportée"}.get(d.get("verdict"), "simulation de fusion en erreur")
    return None, "titre rangé sur le Trident : jamais d'import ; %s : %s" % (mot, (d.get("raison") or "sans raison donnée")[:400])


CHAMPS_EPISODE = ("episode_id", "nom", "verdict", "raison", "genere", "decalage_ms", "mesures", "plan", "non_reprises", "fichier_final",
                  "commande", "version_prise", "ancien", "nouveau")


def fusion_serie_trident(lignes, fiche, maintenant, noter, compteur, simuler, debut):
    """Série du Trident, un téléchargement (`lignes` : ses éléments de file, un par épisode) -> (fusion possible | None, raison | None).
    Une simulation par épisode, gardée dans la fiche ; lecture seule."""
    r = lignes[0]
    dl = (r.get("downloadId") or "").upper()
    eps = []
    for x in lignes:
        if x.get("episodeId") and x["episodeId"] not in [e[0] for e in eps]:
            eps.append((x["episodeId"], cl.nom_element("sonarr", x)))
    if not dl or not r.get("seriesId") or not eps:
        return None, "titre rangé sur le Trident : jamais d'import proposé ; téléchargement sans identifiant ou sans épisode rattaché"
    garde = fiche.get("fusion_episodes") or {}
    sortie, memoire = [], {}
    for eid, nom in eps:
        d = garde.get(str(eid))
        if not (d and d.get("verdict") in ("possible", "refus") and maintenant - cl.epoch(d.get("genere")) < FUSION_REFAIRE_H * 3600):
            if compteur[0] >= MAX_EPISODES_PAR_PASSE or time.time() - debut > BUDGET_EPISODES_S:
                sortie.append({"episode_id": eid, "nom": nom, "verdict": "en attente", "raison": "simulation de fusion au passage suivant"})
                continue
            compteur[0] += 1
            j = simuler(dl, eid) or {}
            d = next((e for e in j.get("episodes") or [] if e.get("episode_id") == eid), None)
            if not isinstance(d, dict) or not d.get("verdict"):      # refus ou erreur d'ensemble (file, série, état) : vaut pour cet épisode
                d = {"verdict": j.get("verdict") if j.get("verdict") in ("refus", "report") else "erreur", "raison": j.get("raison") or ""}
            d = dict({k: d.get(k) for k in CHAMPS_EPISODE}, episode_id=eid, nom=d.get("nom") or nom, genere=cl.iso(maintenant))
            memoire[str(eid)] = d
        elif noter:
            memoire[str(eid)] = d
        mot = {"possible": "fusion possible", "refus": "fusion refusée", "deja": "déjà fusionné", "report": "en attente"}.get(d.get("verdict"), "en erreur")
        sortie.append(dict({k: d.get(k) for k in CHAMPS_EPISODE if d.get(k) is not None}, verdict=mot))
    if noter:
        fiche["fusion_episodes"] = memoire
    n = {m: sum(1 for e in sortie if e["verdict"] == m) for m in ("fusion possible", "fusion refusée", "en attente", "en erreur", "déjà fusionné")}
    serie = (r.get("series") or {}).get("title") or cl.nom_element("sonarr", r)
    if n["fusion possible"]:
        return {"app": "sonarr", "nom": serie, "download_id": dl, "sonarr_id": r["seriesId"], "fichier_recu": r.get("title") or "",
                "verdict": "fusion possible", "episodes": sortie, "possibles": n["fusion possible"], "refuses": n["fusion refusée"],
                "en_attente": n["en attente"] + n["en erreur"], "total": len(sortie),
                "commande": "python3 -I %s --appliquer --download-id %s" % (OUTIL_FUSION_PROD, dl), "simule_le": cl.iso(maintenant)}, None
    if n["en attente"] or n["en erreur"]:
        return None, "titre rangé sur le Trident : jamais d'import ; simulation de fusion au passage suivant (%d épisode(s) sur %d examiné(s)%s)" % (
            len(sortie) - n["en attente"] - n["en erreur"], len(sortie), " ; simulation en erreur : %s" % next(
                (e.get("raison") or "?") for e in sortie if e["verdict"] == "en erreur")[:200] if n["en erreur"] else "")
    if n["déjà fusionné"] == len(sortie):
        return None, ("titre rangé sur le Trident : jamais d'import ; tous les épisodes sont déjà fusionnés : relancer la commande retire "
                      "l'élément de la file (python3 -I %s --appliquer --download-id %s)" % (OUTIL_FUSION_PROD, dl))
    return None, "titre rangé sur le Trident : jamais d'import ; fusion refusée pour %s : %s" % (
        "l'épisode" if len(sortie) == 1 else "les %d épisodes" % len(sortie),
        " ; ".join("%s : %s" % (e["nom"], e.get("raison") or "sans raison donnée") for e in sortie if e["verdict"] == "fusion refusée")[:600])


def notifier(titre, msg):
    """Notification « à voir » ; pendant les heures calmes elle part sur le sujet de nuit, repris par le bilan du matin (comme qualite_lib.ntfy)."""
    sujet = None
    try:
        import nuit_calme
        sujet = nuit_calme.sujet(False)
    except Exception:
        pass
    return lc.ntfy(titre, msg, 3, ["inbox_tray"], categorie="avoir", topic=sujet)


def passage(mode, maintenant=None, arrs=None, envoyer=None, fusion=None):
    """Un passage. --signaler et --appliquer écrivent l'état : ils se font sous le verrou (un seul à la fois)."""
    if mode not in ("--signaler", "--appliquer"):
        return _passage(mode, maintenant, arrs, envoyer, fusion)
    v = verrou_prendre(VERROU_ATTENTE_S if mode == "--appliquer" else 0)
    if v is None:
        if mode == "--appliquer":
            print("un autre passage est en cours (verrou %s tenu depuis plus de %d s) : rien n'est fait, relancer dans un instant" % (
                VERROU, VERROU_ATTENTE_S), file=sys.stderr)
            return 1, [], []
        print("un autre passage est en cours (verrou %s) : passage sauté, le suivant reprendra" % VERROU)
        return 0, [], []
    try:
        return _passage(mode, maintenant, arrs, envoyer, fusion)
    finally:
        v.close()


def _passage(mode, maintenant=None, arrs=None, envoyer=None, fusion=None):
    maintenant = maintenant or time.time()
    appliquer, noter = mode == "--appliquer", mode in ("--signaler", "--appliquer")
    ECRIRE[0] = noter
    if noter:
        borner_journal()
    envoyer = envoyer or notifier
    arrs = arrs or {a: cl.Arr(a, ecriture=appliquer) for a in cl.APPS}
    etat, code, propositions, refus, faits, fusions, n_fusions, n_episodes, debut = charger(), 0, [], [], 0, [], [0], [0], time.time()
    fusion = fusion or simuler_fusion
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
            if cl.sur_trident(cl.chemin_titre(app, r)):      # jamais d'import : simulation de fusion (film, épisodes), ou refus
                depuis = " depuis %s" % cl.duree_fr(age) if age is not None else ""
                if app == "sonarr":
                    lignes = [x for x in file_ if (x.get("downloadId") or "").upper() == dl]
                    f, raison = fusion_serie_trident(lignes, fiche, maintenant, noter, n_episodes, fusion, debut)
                    if f:
                        nom = f["nom"]
                        fusions.append(f)
                        log("sonarr : %s bloqué%s (« %s »), série du Trident : FUSION POSSIBLE pour %d épisode(s) sur %d (%d refusé(s), %d en "
                            "attente). Rien n'est fait sans décision : %s" % (nom, depuis, r.get("title") or "", f["possibles"], f["total"],
                                                                             f["refuses"], f["en_attente"], f["commande"]))
                        for e in f["episodes"]:
                            log("    %s : %s%s" % (e["nom"], e["verdict"], " (calage %+.0f ms)" % (e.get("decalage_ms") or 0)
                                                   if e["verdict"] == "fusion possible" else " : %s" % e["raison"] if e.get("raison") else ""))
                        if noter and not f["en_attente"] and fiche.get("signale_fusion") != "possible":
                            if envoyer("Import bloqué : %s" % nom, "Le fichier est arrivé (« %s ») pour une série rangée sur le Trident. Fusion "
                                       "possible avec votre copie pour %d épisode(s) sur %d, sans réencodage et sans perte de piste%s. Rien n'est "
                                       "fait sans vous : %s" % (r.get("title") or "", f["possibles"], f["total"],
                                                                " ; %d épisode(s) refusé(s), le fichier arrivé reste dans la file" % f["refuses"]
                                                                if f["refuses"] else "", f["commande"])):
                                fiche["signale_fusion"], fiche["signale"] = "possible", cl.iso(maintenant)
                        fiche.pop("raison", None)
                        continue
                    if len(lignes) > 1:
                        nom = "%s (%d épisodes)" % ((r.get("series") or {}).get("title") or nom, len({x.get("episodeId") for x in lignes}))
                else:
                    f, raison = fusion_trident(app, r, fiche, maintenant, noter, n_fusions, fusion)
                if f:
                    fusions.append(f)
                    log("%s : %s bloqué%s (« %s »), film du Trident : FUSION POSSIBLE avec la copie du Trident (calage %+.0f ms). Rien n'est fait "
                        "sans décision : %s" % (app, nom, depuis, r.get("title") or "", f.get("decalage_ms") or 0, f["commande"]))
                    for l in f["plan"]:
                        log("    " + l)
                    if noter and fiche.get("signale_fusion") != "possible":
                        if envoyer("Import bloqué : %s" % nom, "Le fichier est arrivé (« %s ») pour un film rangé sur le Trident. Fusion possible "
                                   "avec votre copie, sans réencodage et sans perte de piste (calage mesuré : %+.0f ms). Rien n'est fait sans vous : "
                                   "%s" % (r.get("title") or "", f.get("decalage_ms") or 0, f["commande"])):
                            fiche["signale_fusion"], fiche["signale"] = "possible", cl.iso(maintenant)
                    fiche.pop("raison", None)
                    continue
                refus.append({"app": app, "nom": nom, "download_id": dl, "fichier_recu": r.get("title") or "", "raison": raison})
                log("%s : %s bloqué%s (« %s ») : pas d'import proposé : %s" % (app, nom, depuis, r.get("title") or "", raison))
                definitif = "au passage suivant" not in raison and "reportée" not in raison and "en erreur" not in raison
                if noter and definitif and not fiche.get("signale"):
                    if envoyer("Import bloqué : %s" % nom, "Le fichier est arrivé (« %s ») mais il ne sera pas rangé tout seul : %s." % (
                            r.get("title") or "", raison)):
                        fiche["signale"] = cl.iso(maintenant)
                fiche["raison"] = raison
                continue
            try:
                p, raison = proposer(arr, app, r)
            except Exception as e:
                log("%s : %s : lecture impossible (%s)" % (app, nom, type(e).__name__))
                code = 1
                continue
            depuis = " depuis %s" % cl.duree_fr(age) if age is not None else ""
            if fiche.get("essai"):      # import déjà demandé : relire la commande ; l'élément est encore bloqué dans la file
                st, dit = etat_commande(arr, fiche.get("commande"))
                if st in EN_COURS and maintenant - cl.epoch(fiche["essai"]) < ESSAI_PATIENCE_MIN * 60:
                    raison = "import demandé le %s, %s : résultat au passage suivant" % (fiche["essai"], dit)
                    log("%s : %s : %s" % (app, nom, raison))
                    refus.append({"app": app, "nom": nom, "download_id": dl, "fichier_recu": r.get("title") or "", "raison": raison})
                    fiche["raison"] = raison
                    continue
                raison = "import déjà demandé le %s (%s) et toujours bloqué : à faire à la main" % (fiche["essai"], dit)
                refus.append({"app": app, "nom": nom, "download_id": dl, "fichier_recu": r.get("title") or "", "raison": raison})
                log("%s : %s bloqué%s (« %s ») : %s" % (app, nom, depuis, r.get("title") or "", raison))
                if noter and not fiche.get("alerte_essai"):       # UNE alerte, jamais répétée
                    if envoyer("Import bloqué : %s" % nom, "Import demandé mais toujours bloqué : « %s » n'a pas été rangé par l'import demandé "
                               "à %s le %s (%s). À faire à la main dans %s (file d'attente, import manuel)." % (
                                   r.get("title") or "", app.capitalize(), fiche["essai"], dit, app.capitalize())):
                        fiche["alerte_essai"] = cl.iso(maintenant)
                fiche["raison"], fiche["etat_commande"] = raison, st
                continue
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
            fiche["commande"] = c.get("id") if isinstance(c, dict) else None
            fiche.pop("alerte_essai", None)
            log("%s : %s : import demandé (commande %s, %d fichier(s)) ; résultat relu au passage suivant" % (
                app, nom, fiche["commande"], len(p["files"])))
            envoyer("Import bloqué : %s" % nom, "Import demandé à %s : « %s » comme %s (%s), tel que la version prise (commande %s). Rien "
                    "ne dit encore qu'il est rangé : le résultat est relu au passage suivant, avec une alerte s'il reste bloqué." % (
                        app.capitalize(), p["fichier_recu"], p["qualite"], "+".join(p["langues"]) or "langues inconnues",
                        fiche["commande"] if fiche["commande"] is not None else "sans numéro"))
        # imports demandés dont l'élément n'est plus dans la file : noté une fois, sans notification (la file seule ne dit pas « rangé »)
        presents = {(r.get("downloadId") or "").upper() for r in file_}
        for k, fiche in etat["elements"].items():
            if k.startswith(app + ":") and fiche.get("essai") and not fiche.get("sorti") and k[len(app) + 1:] not in presents:
                log("%s : %s : import demandé le %s, l'élément n'est plus dans la file" % (app, fiche.get("nom") or k, fiche["essai"]))
                if noter:
                    fiche["sorti"] = cl.iso(maintenant)
    if not propositions and not refus and not fusions:
        log("rien de bloqué par un nom illisible")
    if noter:
        etat["elements"] = {k: v for k, v in etat["elements"].items() if maintenant - cl.epoch(v.get("vu")) <= MENAGE_J * 86400}
        sauver(ETAT, etat)
        sauver(PROPOSITIONS, {"genere": cl.iso(maintenant), "propositions": propositions, "fusions": fusions, "refus": refus}, public=True)
    elif propositions:
        print("SIMULATION : rien n'est importé. Pour importer : %s --appliquer" % os.path.basename(__file__))
    passage.fusions = fusions          # dernier passage (essais) ; --appliquer ne lance jamais une fusion
    if fusions and not noter:
        print("FUSION possible pour %d titre(s) du Trident : rien n'est fait d'ici, voir la commande de chaque ligne." % len(fusions))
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
