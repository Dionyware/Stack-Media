#!/usr/bin/env python3
"""rattachement-corriger.py (rattachement-corriger-20261230) : corrige, LOT PAR LOT et sur décision écrite, des fichiers d'épisode rattachés
au mauvais épisode dans Sonarr (constats de scripts/episodes-rattachement.py et des relevés de plan/audit-arr-20261229/).

Entrée : un fichier de plan JSON par lot (plan/rattachement-corriger-<date>/PLAN-<lot>.json) :
  {"v": 1, "lot": "<nom>", "serie": {"id": <id Sonarr>, "titre": "<titre>"}, "a_verifier_ecran": false, "de_cote": [<id fichier>, ...],
   "fichiers": [{"id": <id du fichier>, "vises": ["S02E04"], "raison": "...",
                 "constat": {"chemin": "<chemin Sonarr>", "taille": <octets>, "episodes": ["S01E02"]}}, ...]}
  « constat » : l'état relevé quand le plan a été écrit ; tout écart avec Sonarr au moment d'agir ARRÊTE (fichier changé entre-temps).
  « de_cote » (facultatif) : fichiers à mettre de côté de préférence quand un cycle l'exige.
  Fichier INCONNU de Sonarr (vidéo du dossier de la série sans fiche) : ligne {"inconnu": true, "cle": "<court>", "vises": [...],
  "constat": {"chemin": "<chemin Sonarr>", "taille": <octets>}} ; ses épisodes visés doivent être VIDES (sinon refus, sans exception) ;
  qualité et langues lues par GET /manualimport (lecture seule).
  « a_verifier_ecran » sur une ligne : le fichier n'est pris que si la case « vu à l'écran `<lot>/<id ou cle>` » est cochée (sinon
  il est laissé de côté, le reste du lot suit si l'ordre reste sûr) ; sur le plan : case « vu à l'écran `<lot>` » exigée pour tout le lot.

ORDRE SÛR (calculé, jamais écrit à la main) :
  1. d'abord les fichiers dont les épisodes visés sont VIDES (ou déjà tenus par le fichier lui-même : double épisode E22 -> E22 + E23) ;
  2. quand plus rien n'est possible, c'est un CYCLE (toutes les cibles occupées par des fichiers du plan) : un fichier du cycle est MIS DE
     CÔTÉ hors du dossier de la série, sur le MÊME disque (os.rename : déplacement à l'identique, jamais de copie qui double la place), dans
     <dossier racine de la série>/_attente-rattachement/<lot>/ (fichier .nomedia : Kodi n'y entre pas), puis Sonarr réanalyse la série
     (RescanSeries) : son épisode devient vide ; les imports du cycle suivent, et le fichier mis de côté est importé en dernier (mode « move ») ;
  3. un double épisode : UN fichier importé sur ses deux épisodes (un seul appel, deux episodeIds).
  Une cible occupée par un fichier HORS du plan : refus (l'import le ferait supprimer par Sonarr).
  Après chaque import : renommage CIBLÉ du seul fichier importé si Sonarr le propose (GET /rename, puis RenameFiles avec CE fichier) ;
  jamais « Tout renommer ».

Modes :
  --simuler [--plan F ...]       (défaut) GET seulement : contrôle chaque plan contre Sonarr, affiche l'ordre, chaque appel exact à l'API
                                 (manualimport avec ses episodeIds) et l'effet sur Kodi (le chemin change, état « vu » perdu). N'écrit rien.
  --appliquer --lot <nom>        exige la case du lot COCHÉE dans CHOIX.md (à côté des plans ; toutes décochées au départ), et pour un plan
                                 « a_verifier_ecran » la case « vu à l'écran » ; UN lot par appel ; revérifie chaque fichier juste avant
                                 de le toucher (taille, chemin, épisodes actuels) ; au moindre écart : arrêt. Journal du lot écrit AVANT
                                 chaque action ; relancé après un report, il reprend à l'étape suivante.
  --retour <lot>                 refait l'inverse, d'après le journal du lot, en sens inverse et avec les mêmes contrôles.
  --plans <dossier>              dossier des plans et de CHOIX.md (défaut : RATTACHEMENT_PLANS, sinon plan/rattachement-corriger-20261230).

Garde-fous (--appliquer et --retour) :
  - jamais pendant une lecture sur la box (Player.GetActivePlayers, vérifié avant le lot et avant CHAQUE étape : report, code 75) ;
  - KODI-VERROU : tenu par un autre -> report (75) ; sinon pris pour la durée du lot (kodi_verrou) et rendu à la fin ;
  - jamais entre 02:30 et 04:45 (refus, code 3) ;
  - jamais une recherche : seules les commandes ManualImport, RescanSeries et RenameFiles (avec UN fichier) peuvent partir ;
  - jamais un épisode d'une autre série (fichiers et episodeIds contrôlés contre la série du plan) ;
  - arrêt dès que Sonarr répond autre chose que prévu (code HTTP, commande échouée, épisodes ou taille après coup, nombre de fichiers).
Après chaque lot (et après un arrêt si une étape a été faite) : demande de scan Kodi ciblé au format version 1 de la box,
<RATTACHEMENT_SCANS>/<id>.json (défaut /var/lib/media-disques/scans-kodi), un dossier par série, 50 au plus par demande ; chemins smb://
pris dans la configuration de scripts/kodi-biblio-file.py (ARR_KODI, KODI_LOCAL). Les anciennes fiches Kodi ne sont PAS retirées ici :
la liste en est donnée, à retirer une à une par la session de la box.
VOISINS d'une vidéo (fichiers du même dossier nommés « nom de la vidéo + . » ou « + - », hors vidéos : « Episode 1 » n'emporte pas
« Episode 10 ») : listés en simulation, notés au journal avec leur somme sha256 AVANT chaque étape. Après l'import et le renommage :
  - chaque sous-titre doit porter le nouveau nom de SA vidéo avec le même suffixe (.fr.srt, .forced.fr.srt…) et la même somme ; si
    Sonarr ne l'a pas fait, le script le renomme lui-même, JAMAIS par-dessus un fichier existant (collision : arrêt) ;
  - .nfo, -thumb.jpg et autres voisins (ils portent l'ancien numéro d'épisode) : déplacés, jamais supprimés, vers
    <dossier racine de la série>/_rattachement-anciens-voisins/<lot>/etape-<n>/ (noté au journal, .nomedia) ; Kodi les régénère ;
    un .nfo resté à côté de la nouvelle vidéo et qui annonce d'autres épisodes y part aussi ;
  - mise de côté (cycle) : les sous-titres suivent la vidéo dans _attente-rattachement, les autres voisins vont aux anciens voisins ;
    après l'import du fichier mis de côté, s'il reste quoi que ce soit dans _attente-rattachement (hors un autre fichier encore mis de
    côté et ses sous-titres) : arrêt en erreur.
  --retour remet aussi les voisins : sous-titres contrôlés par leur somme, anciens .nfo et -thumb.jpg remis à côté de la vidéo (jamais
  par-dessus un fichier). À la fin d'un retour complet, les deux journaux du lot sont archivés avec la date (<RATTACHEMENT_ETAT>/archives) :
  une nouvelle application repart de zéro, un second retour est refusé (rien à défaire).
Corbeille de Sonarr : lue par GET /config/mediamanagement et affichée (un import sur un épisode déjà pourvu y envoie l'ancien fichier ;
l'ordre sûr l'évite).

Variables (essais) : RATTACHEMENT_SONARR_URL, RATTACHEMENT_SECRETS, RATTACHEMENT_ETAT (journaux, défaut /var/lib/media-rattachement),
RATTACHEMENT_SCANS, RATTACHEMENT_CHEMINS (JSON [[arr, smb, hôte], ...]), RATTACHEMENT_DISQUE (JSON {"disque", "montage"}),
KODI_VERROU_CHEMIN. Code : 0 fait ou simulé sans écart ; 1 écart ou arrêt ; 2 usage ; 3 refus (case non cochée, heure) ; 75 reporté.
Essais : scripts/tests/rattachement-corriger-test.py (faux Sonarr, fausse lecture, titres inventés)."""
import argparse, datetime, hashlib, importlib.util, json, os, re, secrets as _alea, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import lib_commun as lc
import kodi_verrou

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
SONARR = os.environ.get("RATTACHEMENT_SONARR_URL", "http://127.0.0.1:8989").rstrip("/")
SECRETS = os.environ.get("RATTACHEMENT_SECRETS", PILE + "/secrets")
ETAT = os.environ.get("RATTACHEMENT_ETAT", "/var/lib/media-rattachement")
SCANS = os.environ.get("RATTACHEMENT_SCANS", "/var/lib/media-disques/scans-kodi")
PLANS = os.environ.get("RATTACHEMENT_PLANS", PILE + "/plan/rattachement-corriger-20261230")
ATTENTE = "_attente-rattachement"
ANCIENS = "_rattachement-anciens-voisins"
NUIT = ((2, 30), (4, 45))
COMMANDES = ("ManualImport", "RescanSeries", "RenameFiles")
DELAI_COMMANDE = 300
SCAN_MAX = 50
VIDEOS = (".mkv", ".mp4", ".avi", ".m4v", ".ts", ".wmv", ".mov", ".mpg", ".mpeg", ".webm", ".flv", ".strm")
SOUS_TITRES = (".srt", ".ass", ".ssa", ".sub", ".idx", ".sup")
ECRITURE = [False]          # n'est mis à True que par --appliquer / --retour, après les garde-fous
APPELS = []                 # appels d'écriture faits (ou affichés) : journal du passage
VOISINS_VUS = []            # simulation : (lot, fichier, vidéo, voisin)


class Arret(Exception):
    """Écart ou réponse inattendue : on s'arrête là, rien d'autre n'est tenté."""


class Report(Exception):
    """Lecture en cours ou verrou tenu : rien n'est fait maintenant, à relancer plus tard."""


# ------------------------------------------------------------------------------------------------------------------- Sonarr
def cle():
    try:
        for l in open(SECRETS + "/apps.env", encoding="utf-8"):
            if l.startswith("SONARR_API_KEY="):
                return l.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def _requete(methode, chemin, corps=None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(SONARR + "/api/v3" + chemin, data=donnees, method=methode,
                                 headers={"X-Api-Key": cle(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            if r.status not in (200, 201, 202):
                raise Arret("Sonarr %s %s : code %d" % (methode, chemin, r.status))
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise Arret("Sonarr %s %s : code %d" % (methode, chemin, e.code))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Arret("Sonarr %s %s : %s" % (methode, chemin, type(e).__name__))


def get(chemin, attendu=None):
    r = _requete("GET", chemin)
    if attendu is not None and not isinstance(r, attendu):
        raise Arret("Sonarr GET %s : réponse inattendue (%s)" % (chemin, type(r).__name__))
    return r


def commande(corps):
    """POST /command d'une commande AUTORISÉE, puis attente de sa fin. Refus net de toute autre commande (recherche, Tout renommer...)."""
    nom = corps.get("name")
    if nom not in COMMANDES:
        raise Arret("commande refusée : %r (seules %s)" % (nom, ", ".join(COMMANDES)))
    if nom == "RenameFiles" and len(corps.get("files") or []) != 1:
        raise Arret("RenameFiles refusé : un seul fichier à la fois (jamais « Tout renommer »)")
    if not ECRITURE[0]:
        raise Arret("écriture vers Sonarr demandée hors --appliquer / --retour")
    APPELS.append(corps)
    r = _requete("POST", "/command", corps)
    if not isinstance(r, dict) or not r.get("id"):
        raise Arret("Sonarr : commande %s sans identifiant" % nom)
    fin = time.time() + DELAI_COMMANDE
    while True:
        e = get("/command/%d" % r["id"], dict)
        st = (e.get("status") or "").lower()
        if st == "completed":
            if (e.get("result") or "successful").lower() != "successful":
                raise Arret("Sonarr : commande %s terminée « %s »" % (nom, e.get("result")))
            return e
        if st in ("failed", "aborted", "cancelled", "orphaned"):
            raise Arret("Sonarr : commande %s « %s » (%s)" % (nom, st, e.get("message") or ""))
        if time.time() > fin:
            raise Arret("Sonarr : commande %s pas finie après %d s" % (nom, DELAI_COMMANDE))
        time.sleep(1)


def lab(s, e):
    return "S%02dE%02d" % (s, e)


def lire_lab(t):
    m = re.match(r"^S(\d{1,3})E(\d{1,4})$", t or "")
    if not m:
        raise Arret("épisode mal écrit : %r (forme S02E04)" % t)
    return int(m.group(1)), int(m.group(2))


class Etat:
    """Photographie de la série dans Sonarr (GET) : épisodes, fichiers, occupation."""

    def __init__(self, sid):
        self.sid = sid
        self.serie = get("/series/%d" % sid, dict)
        if self.serie.get("id") != sid:
            raise Arret("Sonarr : série %d introuvable" % sid)
        self.episodes = get("/episode?seriesId=%d" % sid, list)
        self.fichiers = {f["id"]: f for f in get("/episodefile?seriesId=%d" % sid, list) if f.get("seriesId") == sid}
        self.par_lab = {lab(e["seasonNumber"], e["episodeNumber"]): e for e in self.episodes if e.get("seriesId", sid) == sid}
        self.par_id = {e["id"]: e for e in self.par_lab.values()}

    def episodes_de(self, fid):
        return sorted(l for l, e in self.par_lab.items() if fid and e.get("episodeFileId") == fid)

    def occupant(self, l):
        return self.par_lab[l].get("episodeFileId") or 0


# --------------------------------------------------------------------------------------------------------------- chemins
def chemins():
    """[(arr, smb, hôte)] : configuration de scripts/kodi-biblio-file.py (ARR_KODI arr -> smb, KODI_LOCAL smb -> hôte), sans rien inventer."""
    if os.environ.get("RATTACHEMENT_CHEMINS"):
        return [tuple(x) for x in json.loads(os.environ["RATTACHEMENT_CHEMINS"])]
    sp = importlib.util.spec_from_file_location("kodi_biblio_file", os.path.join(ICI, "kodi-biblio-file.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    out = []
    for arr, smb in m.ARR_KODI:
        loc = [(k, h) for k, h in m.KODI_LOCAL if smb.startswith(k)]
        if loc:
            k, h = max(loc, key=lambda x: len(x[0]))
            out.append((arr, smb, h + smb[len(k):]))
    return out


def vers_hote(arr):
    for a, _s, h in sorted(chemins(), key=lambda x: -len(x[0])):
        if arr.startswith(a):
            return h + arr[len(a):]
    raise Arret("chemin hors de la configuration connue : %s" % arr)


def vers_smb(arr):
    for a, s, _h in sorted(chemins(), key=lambda x: -len(x[0])):
        if arr.startswith(a):
            return s + arr[len(a):]
    return None


def chemin_attente(serie_path, lot, nom):
    return "%s/%s/%s/%s" % (os.path.dirname(serie_path.rstrip("/")), ATTENTE, lot, nom)


def chemin_anciens(serie_path, lot, n):
    """Dossier (Sonarr) où partent les anciens .nfo / -thumb.jpg d'une étape : hors du dossier de la série, même disque."""
    return "%s/%s/%s/etape-%d" % (os.path.dirname(serie_path.rstrip("/")), ANCIENS, lot, n)


def disque_de(hote):
    """{"disque": "uuid:…", "montage": "/srv/media/…"} du dossier (findmnt, lecture seule)."""
    if os.environ.get("RATTACHEMENT_DISQUE"):
        return json.loads(os.environ["RATTACHEMENT_DISQUE"])
    try:
        l = subprocess.run(["findmnt", "-n", "-o", "TARGET,SOURCE,UUID", "-T", hote], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        l = []
    montage = l[0] if l else ""
    uuid = l[2] if len(l) > 2 else ""
    if not uuid and len(l) > 1:          # pool mergerfs : UUID du disque du pool, d'après l'état des disques de la station
        try:
            src = json.load(open("/var/lib/media-disques/etat.json")).get("pool", {}).get("source", "")
            uuid = subprocess.run(["blkid", "-s", "UUID", "-o", "value", src], capture_output=True, text=True, timeout=10).stdout.strip() if src else ""
        except (OSError, ValueError, subprocess.SubprocessError):
            uuid = ""
    return {"disque": "uuid:" + uuid if uuid else "inconnu", "montage": montage}


# ---------------------------------------------------------------------------------------------------------------- gardes
def lecture_en_cours():
    """(lecture, détail). lib_commun.lecture_en_cours s'il existe ; sinon Player.GetActivePlayers (lecture seule), comme
    st-traduire-nuit.py : pause d'absence ou box injoignable = pas de lecture."""
    f = getattr(lc, "lecture_en_cours", None)
    if callable(f):
        r = f()
        return r if isinstance(r, tuple) else (bool(r), "")
    if lc.box_absente():
        return False, "box en pause d'absence"
    try:
        r = lc.rpc("Player.GetActivePlayers", timeout=8)
    except Exception as e:
        return False, "box injoignable (%s)" % type(e).__name__
    return bool(r), ("lecture en cours" if r else "aucune lecture")


def maintenant():
    return datetime.datetime.now()


def de_nuit(t=None):
    t = t or maintenant()
    m = t.hour * 60 + t.minute
    return NUIT[0][0] * 60 + NUIT[0][1] <= m < NUIT[1][0] * 60 + NUIT[1][1]


def garde_etape():
    if de_nuit():
        raise Arret("02:30 - 04:45 : aucune correction (tâches de nuit)")
    l, d = lecture_en_cours()
    if l:
        raise Report("lecture en cours sur la box (%s)" % d)


# ---------------------------------------------------------------------------------------------------------------- plans
def charger_plan(f):
    p = json.load(open(f, encoding="utf-8"))
    if p.get("v") != 1 or not p.get("lot") or not isinstance((p.get("serie") or {}).get("id"), int) or not p.get("fichiers"):
        raise Arret("%s : plan mal formé (v, lot, serie.id, fichiers)" % f)
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,60}$", p["lot"]):
        raise Arret("%s : nom de lot mal formé" % f)
    vus = set()
    for x in p["fichiers"]:
        if x.get("inconnu"):
            if not re.match(r"^[A-Za-z0-9._-]{1,40}$", x.get("cle") or "") or "id" in x:
                raise Arret("%s : ligne « inconnu » mal formée (cle, sans id)" % f)
        elif not isinstance(x.get("id"), int):
            raise Arret("%s : ligne sans id" % f)
        if not x.get("vises") or not isinstance(x.get("constat"), dict) or not isinstance(x["constat"].get("taille"), int):
            raise Arret("%s : ligne mal formée (vises, constat)" % f)
        if cle_ligne(x) in vus:
            raise Arret("%s : fichier %s deux fois" % (f, cle_ligne(x)))
        vus.add(cle_ligne(x))
        for l in x["vises"] + x["constat"].get("episodes", []):
            lire_lab(l)
    return p


def cle_ligne(x):
    return x.get("cle") or str(x.get("id"))


def filtrer(p, ecran):
    """Lignes « a_verifier_ecran » dont la case « vu à l'écran » n'est pas cochée : laissées de côté. -> (plan filtré, écartées)."""
    gardes, ecartes = [], []
    for x in p["fichiers"]:
        (ecartes if x.get("a_verifier_ecran") and not ecran.get("%s/%s" % (p["lot"], cle_ligne(x))) else gardes).append(x)
    q = dict(p)
    q["fichiers"] = gardes
    return q, ecartes


def candidats_import(e, dossiers):
    """GET /manualimport (lecture seule : Sonarr lit le dossier, n'importe rien) -> {chemin: candidat}."""
    out = {}
    for d in sorted(dossiers):
        for c in get("/manualimport?folder=%s&seriesId=%d&filterExistingFiles=true" % (urllib.parse.quote(d), e.sid), list):
            out[c.get("path")] = c
    return out


def lire_choix(f):
    """CHOIX.md -> ({lot: coché}, {lot: vu à l'écran coché})."""
    lots, ecran = {}, {}
    try:
        for l in open(f, encoding="utf-8"):
            m = re.match(r"^\s*-\s*\[([ xX])\]\s*lot\s+`([^`]+)`", l)
            if m:
                lots[m.group(2)] = m.group(1) in "xX"
            m = re.match(r"^\s*-\s*\[([ xX])\]\s*vu à l'écran\s+`([^`]+)`", l)
            if m:
                ecran[m.group(2)] = m.group(1) in "xX"
    except OSError:
        pass
    return lots, ecran


def valider(p, e):
    """-> (erreurs, avertissements). Plan contre l'état réel de Sonarr (GET déjà faits dans e)."""
    err, av = [], []
    titre = (p["serie"].get("titre") or "")
    if titre and titre != e.serie.get("title"):
        err.append("série %d : Sonarr dit « %s », le plan « %s »" % (e.sid, e.serie.get("title"), titre))
    vises_tous = {}
    plan_ids = {x["id"] for x in p["fichiers"] if not x.get("inconnu")}
    connus = {f.get("path") for f in e.fichiers.values()}
    for x in p["fichiers"]:
        if x.get("inconnu"):
            c = x["constat"]
            if c.get("chemin") in connus:
                err.append("fichier %s : Sonarr le connaît désormais (plus « inconnu »)" % x["cle"])
            if not (c.get("chemin") or "").startswith(e.serie["path"].rstrip("/") + "/"):
                err.append("fichier %s : hors du dossier de la série" % x["cle"])
            for l in x["vises"]:
                if l not in e.par_lab:
                    err.append("fichier %s : épisode %s inconnu de la série %d" % (x["cle"], l, e.sid))
                    continue
                if l in vises_tous:
                    err.append("épisode %s visé deux fois" % l)
                vises_tous[l] = x["cle"]
                if e.occupant(l):
                    err.append("fichier %s (inconnu de Sonarr) : %s est déjà pourvu (fichier %d) : refus, la cible d'un import de fichier "
                               "inconnu doit être vide" % (x["cle"], l, e.occupant(l)))
            try:
                h = vers_hote(c.get("chemin") or "")
                if not os.path.isfile(h) or os.path.getsize(h) != c.get("taille"):
                    err.append("fichier %s : absent du disque ou taille changée (%s)" % (x["cle"], h))
            except Arret as a:
                err.append("fichier %s : %s" % (x["cle"], a))
            continue
        fid, c = x["id"], x["constat"]
        f = e.fichiers.get(fid)
        if not f:
            err.append("fichier %d : absent de la série %d dans Sonarr (autre série ou supprimé)" % (fid, e.sid))
            continue
        if f.get("path") != c.get("chemin"):
            err.append("fichier %d : chemin changé (%s)" % (fid, f.get("path")))
        if f.get("size") != c.get("taille"):
            err.append("fichier %d : taille changée (%s au lieu de %s)" % (fid, f.get("size"), c.get("taille")))
        if e.episodes_de(fid) != sorted(c.get("episodes") or []):
            err.append("fichier %d : épisodes actuels %s au lieu de %s" % (fid, e.episodes_de(fid), sorted(c.get("episodes") or [])))
        for l in x["vises"]:
            if l not in e.par_lab:
                err.append("fichier %d : épisode %s inconnu de la série %d" % (fid, l, e.sid))
                continue
            if l in vises_tous:
                err.append("épisode %s visé deux fois (fichiers %d et %d)" % (l, vises_tous[l], fid))
            vises_tous[l] = fid
            occ = e.occupant(l)
            if occ and occ != fid and occ not in plan_ids:
                err.append("fichier %d : %s est occupé par le fichier %d, hors du plan (l'import le ferait supprimer)" % (fid, l, occ))
        try:
            h = vers_hote(f.get("path") or "")
            if not os.path.lexists(h):
                err.append("fichier %d : absent du disque (%s)" % (fid, h))
            elif not os.path.islink(h) and os.path.getsize(h) != f.get("size"):
                err.append("fichier %d : taille sur le disque différente de Sonarr" % fid)
        except Arret as a:
            err.append("fichier %d : %s" % (fid, a))
    liberes = set()
    for x in p["fichiers"]:
        liberes.update(set(x["constat"].get("episodes") or []) - set(vises_tous))
    for l in sorted(liberes):
        ep = e.par_lab.get(l)
        if ep and ep.get("monitored"):
            av.append("%s deviendra vide et il est SURVEILLÉ : la synchro RSS de Sonarr pourrait le télécharger (à dé-surveiller à la main si ce "
                      "n'est pas voulu ; ce script ne le fait pas)" % l)
    return err, av


def calculer_ordre(p, e):
    """-> liste d'étapes (dict). Lève Arret si l'ordre est impossible."""
    etapes = []
    for x in p["fichiers"]:              # fichiers inconnus de Sonarr : cible vide exigée, importés d'abord, sans dépendance
        if x.get("inconnu"):
            # cible déjà pourvue : valider() le refuse ; faire_importer() le revérifie juste avant l'appel
            etapes.append({"type": "importer", "fichier": None, "cle": x["cle"], "depuis": "inconnu", "chemin": x["constat"]["chemin"],
                           "taille": x["constat"]["taille"], "avant": [], "origine": [], "vises": sorted(x["vises"]),
                           "episodeIds": [e.par_lab[l]["id"] for l in sorted(x["vises"])], "raison": x.get("raison", "")})
    connus = [x for x in p["fichiers"] if not x.get("inconnu")]
    vises = {x["id"]: sorted(x["vises"]) for x in connus}
    occ = {l: ep.get("episodeFileId") or 0 for l, ep in e.par_lab.items()}
    for x in etapes:
        for l in x["vises"]:
            occ[l] = -1                      # tenu par un fichier inconnu importé avant
    tient = {x["id"]: set(x["constat"]["episodes"]) for x in connus}
    info = {x["id"]: x for x in connus}
    attente = {}             # fichier mis de côté -> chemin d'attente (Sonarr)
    restants = [x["id"] for x in connus if sorted(tient[x["id"]]) != vises[x["id"]]]
    pref = [i for i in (p.get("de_cote") or []) if i in vises]
    while restants:
        pret = [f for f in restants if all(occ.get(l) in (0, f) for l in vises[f])]
        if pret:
            f = pret[0]
            c = info[f]["constat"]
            etapes.append({"type": "importer", "fichier": f, "depuis": "attente" if f in attente else "place",
                           "chemin": attente.get(f, c["chemin"]), "taille": c["taille"],
                           "avant": [] if f in attente else sorted(tient[f]), "origine": sorted(c["episodes"]), "vises": vises[f],
                           "episodeIds": [e.par_lab[l]["id"] for l in vises[f]], "raison": info[f].get("raison", "")})
            for l in tient[f]:
                if occ.get(l) == f:
                    occ[l] = 0
            for l in vises[f]:
                occ[l] = f
            tient[f] = set(vises[f])
            restants.remove(f)
            continue
        bloques = set(restants)
        occupants = {occ[l] for f in restants for l in vises[f]} - {0}
        if not occupants <= bloques | set(attente) or -1 in occupants:
            raise Arret("ordre impossible : une cible est tenue par un fichier hors du plan")
        cand = [i for i in pref if i in bloques and i not in attente and i in occupants] or \
               [occ[l] for f in restants for l in vises[f] if occ[l] in bloques and occ[l] not in attente]
        if not cand:
            raise Arret("ordre impossible : cycle sans fichier à mettre de côté")
        s = cand[0]
        c = info[s]["constat"]
        dest = chemin_attente(e.serie["path"], p["lot"], os.path.basename(c["chemin"]))
        etapes.append({"type": "mettre-de-cote", "fichier": s, "chemin": c["chemin"], "taille": c["taille"], "avant": sorted(tient[s]),
                       "vers": dest})
        for l in tient[s]:
            occ[l] = 0
        tient[s] = set()
        attente[s] = dest
    for i, x in enumerate(etapes, 1):
        x["n"] = i
        x["lot"] = p["lot"]
    return etapes


# --------------------------------------------------------------------------------------------------------------- appels
def appel_import(sid, x, f):
    """Corps exact de la commande ManualImport d'une étape « importer » (f : fichier Sonarr ou photo du journal)."""
    return {"name": "ManualImport", "importMode": "move",
            "files": [{"path": x["chemin"], "folderName": os.path.basename(os.path.dirname(x["chemin"])), "seriesId": sid,
                       "episodeIds": x["episodeIds"], "quality": (f or {}).get("quality"), "languages": (f or {}).get("languages") or [],
                       "releaseGroup": (f or {}).get("releaseGroup") or "", "indexerFlags": 0,
                       "releaseType": "multiEpisode" if len(x["episodeIds"]) > 1 else "singleEpisode"}]}


def somme(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def genre_voisin(nom):
    n = nom.lower()
    if n.endswith(SOUS_TITRES):
        return "sous-titre"
    if n.endswith(".nfo"):
        return "nfo"
    if n.endswith((".jpg", ".jpeg", ".png", ".tbn", ".webp")):
        return "image"
    return "autre"


def est_voisin(base, v):
    return v.startswith(base + ".") or v.startswith(base + "-")


def voisins(hote_video, sommes=True):
    """Voisins de la vidéo : fichiers ordinaires du même dossier nommés « base + . » ou « base + - » (jamais « Episode 10 » pour
    « Episode 1 »), hors vidéos, et hors voisins d'une AUTRE vidéo du dossier au nom plus long (« Episode 1.5.fr.srt » va à
    « Episode 1.5 »). -> [{"nom", "suffixe", "genre", "taille", "sha256"}]."""
    d, n = os.path.split(hote_video)
    base = os.path.splitext(n)[0]
    try:
        noms = sorted(os.listdir(d))
    except OSError:
        return []
    autres = [os.path.splitext(v)[0] for v in noms if v != n and v.lower().endswith(VIDEOS)]
    out = []
    for v in noms:
        p = os.path.join(d, v)
        if v == n or not est_voisin(base, v) or v.lower().endswith(VIDEOS) or os.path.islink(p) or not os.path.isfile(p):
            continue
        if any(len(b) > len(base) and est_voisin(b, v) for b in autres):
            continue
        x = {"nom": v, "suffixe": v[len(base):], "genre": genre_voisin(v), "taille": os.path.getsize(p)}
        if sommes:
            x["sha256"] = somme(p)
        out.append(x)
    return out


def compagnons(hote_video):
    """(sous-titres qui suivent la vidéo, autres voisins : .nfo, -thumb.jpg…) : noms de fichiers."""
    v = voisins(hote_video, sommes=False)
    return [x["nom"] for x in v if x["genre"] == "sous-titre"], [x["nom"] for x in v if x["genre"] != "sous-titre"]


def nom_cible(video, suffixe):
    d, n = os.path.split(video)
    return os.path.join(d, os.path.splitext(n)[0] + suffixe)


def deplacer_sans_ecraser(src, dst):
    """os.rename, jamais par-dessus un fichier existant (collision : arrêt), jamais de copie (autre disque : OSError -> arrêt)."""
    if os.path.lexists(dst):
        raise Arret("collision : %s existe déjà (rien écrasé)" % dst)
    os.rename(src, dst)


def essai_deplacement(depuis, vers):
    """Avant tout appel à Sonarr : un fichier témoin (vide, à nous) passe par os.rename de depuis vers vers puis revient. Pool mergerfs
    ou autre disque (EXDEV) : arrêt AVANT d'avoir rien demandé, plutôt qu'au milieu d'une étape."""
    preparer_dossier(vers)
    t = os.path.join(depuis, ".rattachement-essai-%s" % _alea.token_hex(4))
    u = os.path.join(vers, os.path.basename(t))
    open(t, "w").close()
    try:
        os.rename(t, u)
        os.rename(u, t)
    except OSError as e:
        for c in (t, u):
            if os.path.lexists(c):
                os.unlink(c)
        vider_dossier(vers, profondeur=3)
        raise Arret("déplacement impossible de %s vers %s sans copie (%s) : rien n'a été demandé à Sonarr" % (depuis, vers, e.strerror))
    for c in (t, u):
        if os.path.lexists(c):
            os.unlink(c)


def preparer_dossier(d):
    os.makedirs(d, exist_ok=True)
    nm = os.path.join(d, ".nomedia")
    if not os.path.exists(nm):
        open(nm, "w").close()


def lire_nfo(chemin):
    """Épisodes annoncés par un .nfo d'épisode (<season>, <episode>) -> {"S01E02", ...} (vide si illisible)."""
    try:
        t = open(chemin, encoding="utf-8", errors="replace").read()
    except OSError:
        return set()
    out = set()
    for bloc in re.findall(r"<episodedetails\b.*?</episodedetails>", t, re.S | re.I) or [t]:
        sa, ep = re.search(r"<season>\s*(\d+)\s*</season>", bloc), re.search(r"<episode>\s*(\d+)\s*</episode>", bloc)
        if sa and ep:
            out.add(lab(int(sa.group(1)), int(ep.group(1))))
    return out


def ranger_ancien(src, dossier, v, x):
    """Ancien voisin (.nfo, -thumb.jpg, autre) -> dossier des anciens voisins de l'étape (noté au journal), jamais supprimé."""
    preparer_dossier(dossier)
    dst = os.path.join(dossier, os.path.basename(src))
    deplacer_sans_ecraser(src, dst)
    v["range"] = dst
    print("       ancien voisin mis de côté (Kodi le régénère) : %s -> %s" % (os.path.basename(src), dst))


def suivre_voisins(x, avant_dir, video, anciens):
    """Après l'import et le renommage : video = chemin hôte final. Chaque sous-titre relevé (x["voisins"]) doit porter le nouveau nom de
    SA vidéo avec le même suffixe et la même somme (sinon renommé ici, jamais par-dessus : collision -> arrêt) ; .nfo, images et autres :
    déplacés vers anciens (hôte). Ce que Sonarr a pu faire de lui-même (renommer ou non les voisins) est retrouvé par la somme."""
    dossiers = sorted({avant_dir, os.path.dirname(video)})
    pris = {video}

    def trouver(v):
        for c in (os.path.join(avant_dir, v["nom"]), nom_cible(video, v["suffixe"])):
            if c not in pris and os.path.isfile(c) and not os.path.islink(c) and os.path.getsize(c) == v["taille"] and somme(c) == v["sha256"]:
                return c
        for d in dossiers:
            try:
                noms = sorted(os.listdir(d))
            except OSError:
                continue
            for n in noms:
                c = os.path.join(d, n)
                if c not in pris and os.path.isfile(c) and not os.path.islink(c) and os.path.getsize(c) == v["taille"] and somme(c) == v["sha256"]:
                    return c
        return None

    vs = x.get("voisins") or []
    for v in [v for v in vs if v["genre"] == "sous-titre"] + [v for v in vs if v["genre"] != "sous-titre"]:
        c = trouver(v)
        if v["genre"] == "sous-titre":
            if c is None:
                raise Arret("sous-titre %s introuvable après l'étape %d (somme %s…)" % (v["nom"], x["n"], v["sha256"][:12]))
            pris.add(c)
            cible = nom_cible(video, v["suffixe"])
            if c != cible:
                deplacer_sans_ecraser(c, cible)
                print("       sous-titre renommé ici (Sonarr ne l'avait pas fait) : %s -> %s" % (os.path.basename(c), os.path.basename(cible)))
            v["apres"] = cible
        else:
            if c is None:
                v["apres"] = None
                print("       ATTENTION : ancien voisin %s introuvable après l'étape (retiré par Sonarr ?) : il ne pourra pas être remis"
                      % v["nom"])
                continue
            pris.add(c)
            ranger_ancien(c, anciens, v, x)
    nf = nom_cible(video, ".nfo")                 # .nfo à côté de la nouvelle vidéo qui annonce d'autres épisodes : ancien numéro
    if os.path.isfile(nf) and nf not in pris:
        eps = lire_nfo(nf)
        if eps and eps != set(x["vises"]):
            v = {"nom": os.path.basename(nf), "suffixe": ".nfo", "genre": "nfo", "taille": os.path.getsize(nf), "sha256": somme(nf), "extra": True}
            ranger_ancien(nf, anciens, v, x)
            x.setdefault("voisins", []).append(v)


def verifier_sommes(x, video):
    """Retour : chaque sous-titre d'origine (suffixe, somme du journal) est à côté de la vidéo, sous son nom, avec sa somme."""
    for o in x.get("sommes_origine") or []:
        c = nom_cible(video, o["suffixe"])
        if not os.path.isfile(c) or somme(c) != o["sha256"]:
            raise Arret("retour : sous-titre %s absent ou différent du journal (somme)" % os.path.basename(c))


def remettre_voisins(x, video):
    """Retour : anciens .nfo / -thumb.jpg du journal remis à côté de la vidéo (nom de la vidéo + suffixe), somme contrôlée, jamais
    par-dessus un fichier : en cas de place prise, laissé dans le dossier des anciens voisins et dit."""
    for r in x.get("remettre") or []:
        src = r.get("range")
        if not src or not os.path.isfile(src) or somme(src) != r["sha256"]:
            print("       ATTENTION : ancien voisin %s absent ou changé dans %s : non remis" % (r["nom"], os.path.dirname(src or "")))
            continue
        cible = nom_cible(video, r["suffixe"])
        if os.path.lexists(cible):
            print("       ATTENTION : %s existe déjà : ancien voisin laissé dans %s (rien écrasé)" % (os.path.basename(cible), src))
            continue
        os.rename(src, cible)
        r["remis"] = cible
        print("       ancien voisin remis : %s" % os.path.basename(cible))
        vider_dossier(os.path.dirname(src), profondeur=3)


def vider_dossier(d, profondeur=1):
    """Retire d (et ses parents, jusqu'à profondeur) s'ils ne contiennent plus que .nomedia."""
    for _ in range(profondeur):
        try:
            if set(os.listdir(d)) <= {".nomedia"}:
                if os.path.exists(os.path.join(d, ".nomedia")):
                    os.unlink(os.path.join(d, ".nomedia"))
                os.rmdir(d)
            else:
                return
        except OSError:
            return
        d = os.path.dirname(d)


def inconnus_sur_disque(e):
    """Vidéos du dossier de la série que Sonarr ne connaît pas : une réanalyse (RescanSeries) les importerait d'elle-même."""
    racine = vers_hote(e.serie["path"])
    connus = set()
    for f in e.fichiers.values():
        try:
            connus.add(vers_hote(f["path"]))
        except Arret:
            pass
    out = []
    for d, _ds, fs in os.walk(racine):
        for n in fs:
            p = os.path.join(d, n)
            if n.lower().endswith(VIDEOS) and p not in connus and "-trailer" not in n.lower() and "/extras/" not in p.lower():
                out.append(p)
    return out


# ------------------------------------------------------------------------------------------------------------- affichage
def afficher_etape(sid, x, e, cand=None):
    if x["type"] == "mettre-de-cote":
        h, v = vers_hote(x["chemin"]), vers_hote(x["vers"])
        su, la = compagnons(h)
        print("  %d. METTRE DE CÔTÉ le fichier %d (%s) : déplacement à l'identique, même disque (os.rename, aucune copie)" % (x["n"], x["fichier"], ", ".join(x["avant"])))
        print("       de   %s" % h)
        print("       vers %s" % v)
        if su:
            print("       voisins, sous-titres qui le suivent dans le dossier d'attente : %s" % ", ".join(su))
        if la:
            print("       voisins déplacés (jamais supprimés) vers %s : %s" % (vers_hote(chemin_anciens(e.serie["path"] if e else "/", x.get("lot", "lot"), x["n"])), ", ".join(la)))
        if not su and not la:
            print("       voisins : aucun")
        VOISINS_VUS.extend((x.get("lot", ""), x["fichier"], os.path.basename(h), v) for v in su + la)
        print("       puis POST /api/v3/command %s" % json.dumps({"name": "RescanSeries", "seriesId": sid}, ensure_ascii=False))
        print("       attendu : %s sans fichier ; Kodi : %s disparaît jusqu'à la fin du cycle" % (", ".join(x["avant"]), vers_smb(x["chemin"])))
    else:
        f = (e.fichiers.get(x["fichier"]) if x["fichier"] else (cand or {}).get(x["chemin"])) if e else None
        d = ", ".join(x.get("avant") or []) or ("(inconnu de Sonarr : %s)" % os.path.basename(x["chemin"]) if x["depuis"] == "inconnu"
                                                else "(mis de côté, était %s)" % ", ".join(x.get("origine") or []))
        print("  %d. IMPORTER le fichier %s %s -> %s%s%s" % (x["n"], x["fichier"] or x.get("cle"), d, " + ".join(x["vises"]),
                                                          "  [double épisode : un fichier, deux épisodes]" if len(x["vises"]) > 1 else "",
                                                          "  [IMAGE À VÉRIFIER D'ABORD : case « vu à l'écran »]" if x.get("a_verifier_ecran") else ""))
        if x["depuis"] == "inconnu" and not f:
            print("       ÉCART : Sonarr ne propose pas ce fichier à l'import (GET /manualimport)")
        if x.get("raison"):
            print("       raison : %s" % x["raison"])
        print("       POST /api/v3/command %s" % json.dumps(appel_import(sid, x, f), ensure_ascii=False))
        if x["depuis"] == "attente":
            print("       voisins : les sous-titres mis de côté avec lui (voir l'étape de mise de côté) suivent son nouveau nom")
        else:
            try:
                h = vers_hote(x["chemin"])
                su, la = compagnons(h)
            except Arret:
                su, la = [], []
            if su:
                print("       voisins, sous-titres qui doivent porter le nouveau nom avec le même suffixe : %s" % ", ".join(su))
            if la:
                print("       voisins déplacés (jamais supprimés) vers %s : %s"
                      % (vers_hote(chemin_anciens(e.serie["path"] if e else "/", x.get("lot", "lot"), x["n"])), ", ".join(la)))
            if not su and not la:
                print("       voisins : aucun")
            VOISINS_VUS.extend((x.get("lot", ""), x["fichier"] or x.get("cle"), os.path.basename(x["chemin"]), v) for v in su + la)
        print("       puis renommage ciblé si Sonarr le propose : GET /api/v3/rename?seriesId=%d, POST /api/v3/command "
              "{\"name\": \"RenameFiles\", \"seriesId\": %d, \"files\": [<ce fichier après import>]}" % (sid, sid))
        print("       Kodi : le chemin change. Ancien : %s ; nouveau : choisi par Sonarr au renommage (%s). État « vu » perdu."
              % (vers_smb(x["chemin"]), " + ".join(x["vises"])))


def demande_scan(series):
    """series : [(chemin Sonarr de la série)] -> liste de demandes v1 (dict), 50 dossiers au plus par demande."""
    dossiers = []
    for sp in series:
        h, s = vers_hote(sp).rstrip("/") + "/", (vers_smb(sp) or "").rstrip("/") + "/"
        if s == "/":
            raise Arret("pas de chemin smb:// connu pour %s" % sp)
        dossiers.append((disque_de(h), {"genre": "tv", "kodi": s, "local": h}))
    out = []
    for d in sorted({json.dumps(x[0], sort_keys=True) for x in dossiers}):
        lot = [x[1] for x in dossiers if json.dumps(x[0], sort_keys=True) == d]
        for i in range(0, len(lot), SCAN_MAX):
            ident = time.strftime("%Y%m%d-%H%M%S-") + _alea.token_hex(3)
            dd = json.loads(d)
            out.append({"v": 1, "id": ident, "motif": "ajout", "disque": dd["disque"], "montage": dd["montage"], "cree": int(time.time()),
                        "dossiers": lot[i:i + SCAN_MAX]})
    return out


def ecrire_scans(demandes):
    os.makedirs(SCANS, exist_ok=True)
    noms = []
    for d in demandes:
        f = os.path.join(SCANS, d["id"] + ".json")
        t = f + ".tmp"
        ecrire_sur(f, json.dumps(d, ensure_ascii=False))
        noms.append(f)
    return noms


# --------------------------------------------------------------------------------------------------------------- simuler
def simuler(fichiers):
    pire = 0
    del VOISINS_VUS[:]
    mm = get("/config/mediamanagement", dict)
    corb = mm.get("recycleBin") or ""
    print("Corbeille de Sonarr (GET /config/mediamanagement) : %s" % (
        "%s, vidée après %s jours" % (corb, mm.get("recycleBinCleanupDays")) if corb else
        "AUCUNE : un fichier remplacé par un import serait SUPPRIMÉ pour de bon"))
    print("  Un import sur un épisode déjà pourvu y envoie l'ancien fichier ; l'ordre ci-dessous ne vise jamais un épisode pourvu.")
    for f in fichiers:
        p = charger_plan(f)
        e = Etat(p["serie"]["id"])
        print("\n=== Lot %s : %s (série %d), %d fichiers%s" % (p["lot"], e.serie.get("title"), e.sid, len(p["fichiers"]),
                                                            " — À VÉRIFIER À L'ÉCRAN D'ABORD" if p.get("a_verifier_ecran") else ""))
        err, av = valider(p, e)
        try:
            etapes = calculer_ordre(p, e)
        except Arret as a:
            err.append(str(a))
            etapes = []
        ecr = {cle_ligne(x) for x in p["fichiers"] if x.get("a_verifier_ecran")}
        for x in etapes:
            x["a_verifier_ecran"] = (x.get("cle") or str(x.get("fichier"))) in ecr
        if ecr:
            print("Image à vérifier avant de cocher « vu à l'écran `%s/<fichier>` » : %s (non cochée : laissé de côté à l'application)"
                  % (p["lot"], ", ".join(sorted(ecr))))
        cand = {}
        inc_dossiers = {os.path.dirname(x["chemin"]) for x in etapes if x.get("depuis") == "inconnu"}
        if inc_dossiers:
            try:
                cand = candidats_import(e, inc_dossiers)
            except Arret as a:
                err.append(str(a))
            for x in etapes:
                if x.get("depuis") == "inconnu" and x["chemin"] not in cand:
                    err.append("fichier %s : Sonarr ne le propose pas à l'import (GET /manualimport)" % x["cle"])
        if any(x["type"] == "mettre-de-cote" for x in etapes):
            inc = inconnus_sur_disque(e)
            if inc:
                err.append("%d vidéo(s) du dossier inconnues de Sonarr : la réanalyse les importerait (%s)" % (len(inc), ", ".join(inc[:5])))
            if corb:
                try:
                    if os.stat(vers_hote(corb)).st_dev != os.stat(vers_hote(e.serie["path"])).st_dev:
                        print("Corbeille sur un AUTRE disque que la série : une suppression par Sonarr y serait une copie (lente).")
                except (OSError, Arret):
                    pass
        for m in err:
            print("ÉCART : %s" % m)
        for m in av:
            print("Attention : %s" % m)
        print("Contrôle du plan contre Sonarr : %s" % ("ok" if not err else "%d écart(s) : --appliquer refuserait" % len(err)))
        toucheS = sorted({l for x in etapes if x["type"] == "importer" for l in x["vises"]})
        print("État « vu » : PERDU dans Kodi pour %s (le chemin du fichier change ; la fiche est refaite)." % ", ".join(toucheS))
        print("Ordre sûr (%d étapes) :" % len(etapes))
        for x in etapes:
            afficher_etape(e.sid, x, e, cand)
        print("Après le lot : demande de scan Kodi ciblé (non écrite en simulation) :")
        try:
            for d in demande_scan([e.serie["path"]]):
                print("  %s/%s.json : %s" % (SCANS, d["id"], json.dumps(d, ensure_ascii=False)))
        except Arret as a:
            print("ÉCART : %s" % a)
            err.append(str(a))
        print("Anciennes fiches Kodi : à retirer une à une par la session de la box (ce script ne touche pas Kodi) :")
        for c in anciennes_fiches(etapes, False):
            print("  - %s" % c)
        vus = [v for v in VOISINS_VUS if v[0] == p["lot"]]
        print("Voisins trouvés pour le lot %s : %d" % (p["lot"], len(vus)))
        l, d = lecture_en_cours()
        print("Gardes maintenant : %s ; %s ; KODI-VERROU %s" % ("lecture en cours" if l else d, "heure interdite (02:30-04:45)" if de_nuit() else "heure permise",
                                                              ("tenu : " + kodi_verrou.porteur()) if kodi_verrou.porteur() else "libre"))
        pire = max(pire, 1 if err else 0)
    return pire


# ------------------------------------------------------------------------------------------------------------- appliquer
def journal_chemin(lot, retour=False):
    return os.path.join(ETAT, "%s%s.journal.json" % (lot, ".retour" if retour else ""))


def fsync_dossier(d):
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ecrire_sur(f, texte):
    """Écrit d'un coup : fichier temporaire, fsync, rename, puis fsync du dossier."""
    t = f + ".tmp"
    with open(t, "w", encoding="utf-8") as o:
        o.write(texte)
        o.flush()
        os.fsync(o.fileno())
    os.replace(t, f)
    fsync_dossier(os.path.dirname(f) or ".")


def sauver(f, j):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    ecrire_sur(f, json.dumps(j, ensure_ascii=False, indent=1))


def photo(f):
    return {"id": f["id"], "chemin": f.get("path"), "taille": f.get("size"), "quality": f.get("quality"), "languages": f.get("languages"),
            "releaseGroup": f.get("releaseGroup")}


def faire_mettre_de_cote(sid, x, j):
    e = Etat(sid)
    f = e.fichiers.get(x["fichier"])
    if not f or f.get("path") != x["chemin"] or f.get("size") != x["taille"] or e.episodes_de(x["fichier"]) != sorted(x["avant"]):
        raise Arret("fichier %d changé juste avant de le mettre de côté" % x["fichier"])
    h, v = vers_hote(x["chemin"]), vers_hote(x["vers"])
    if os.path.lexists(v):
        raise Arret("dossier d'attente : %s existe déjà" % v)
    os.makedirs(os.path.dirname(v), exist_ok=True)
    nm = os.path.join(os.path.dirname(v), ".nomedia")
    if "/%s/" % ATTENTE in v and not os.path.exists(nm):
        open(nm, "w").close()
    if os.lstat(os.path.dirname(v)).st_dev != os.lstat(os.path.dirname(h)).st_dev:
        raise Arret("dossier d'attente sur un autre disque que le fichier : refus (ce serait une copie)")
    x["photo"] = photo(f)
    x["voisins"] = voisins(h)                              # noté au journal, avec les sommes, AVANT de toucher
    x["dossier_anciens"] = vers_hote(chemin_anciens(j["_j"]["serie_path"], j["_j"]["lot_dossier"], x["n"]))
    for vv in x["voisins"]:
        if vv["genre"] == "sous-titre" and os.path.lexists(nom_cible(v, vv["suffixe"])):
            raise Arret("collision : %s existe déjà (rien déplacé)" % nom_cible(v, vv["suffixe"]))
    x["sous_titres"] = [vv["nom"] for vv in x["voisins"] if vv["genre"] == "sous-titre"]
    if any(vv["genre"] != "sous-titre" for vv in x["voisins"]):
        essai_deplacement(os.path.dirname(h), x["dossier_anciens"])
    x["etat"] = "en-cours"
    sauver(j["_f"], j["_j"])
    os.rename(h, v)                                       # jamais de copie : EXDEV -> OSError -> arrêt
    for vv in x["voisins"]:
        src = os.path.join(os.path.dirname(h), vv["nom"])
        if vv["genre"] == "sous-titre":                   # suit la vidéo, nom de la vidéo de destination + même suffixe
            deplacer_sans_ecraser(src, nom_cible(v, vv["suffixe"]))
            vv["apres"] = nom_cible(v, vv["suffixe"])
        else:
            ranger_ancien(src, x["dossier_anciens"], vv, x)
    if os.path.getsize(v) != x["taille"] and not os.path.islink(v):
        raise Arret("taille changée après le déplacement : %s" % v)
    avant = len(e.fichiers)
    commande({"name": "RescanSeries", "seriesId": sid})
    e2 = Etat(sid)
    if x["fichier"] in e2.fichiers or any(e2.occupant(l) for l in x["avant"]):
        raise Arret("après réanalyse, %s n'est pas vide" % ", ".join(x["avant"]))
    if len(e2.fichiers) != avant - 1:
        raise Arret("après réanalyse : %d fichiers au lieu de %d" % (len(e2.fichiers), avant - 1))
    verifier_sommes(x, v)
    remettre_voisins(x, v)
    x["apres"] = {"id": None, "chemin": x["vers"], "taille": x["taille"], "episodes": []}


def reste_attente(x, j):
    """Après l'import d'un fichier mis de côté : tout ce qui reste dans _attente-rattachement, hors .nomedia et hors un AUTRE fichier
    encore mis de côté (et ses sous-titres), d'après le journal."""
    racine = os.path.dirname(os.path.dirname(vers_hote(x["chemin"])))
    if os.path.basename(racine) != ATTENTE:
        return []
    permis = set()
    etapes = j["_j"]["etapes"]
    for m in etapes:
        if m.get("type") == "mettre-de-cote" and m.get("etat") == "fait" and m["vers"] != x["chemin"] and \
                not any(i.get("type") == "importer" and i.get("depuis") == "attente" and i["chemin"] == m["vers"] and i.get("etat") == "fait"
                        for i in etapes):
            hv = vers_hote(m["vers"])
            permis.add(hv)
            permis.update(nom_cible(hv, vv["suffixe"]) for vv in m.get("voisins") or [] if vv["genre"] == "sous-titre")
    out = []
    for d, _ds, fs in os.walk(racine):
        for n in fs:
            c = os.path.join(d, n)
            if n != ".nomedia" and c not in permis:
                out.append(c)
    return sorted(out)


def vider_attente(d):
    """Dossier d'attente du lot : retiré (avec son .nomedia) seulement s'il ne contient plus rien d'autre, puis _attente-rattachement
    s'il est vide."""
    vider_dossier(d, profondeur=2)


def renommer_cible(sid, fid):
    """Renommage du SEUL fichier fid si Sonarr le propose. -> chemin final (Sonarr)."""
    props = [r for r in get("/rename?seriesId=%d" % sid, list) if r.get("episodeFileId") == fid]
    f = get("/episodefile/%d" % fid, dict)
    if not props:
        return f.get("path")
    serie = get("/series/%d" % sid, dict)["path"].rstrip("/")
    nouveau = props[0].get("newPath") or ""
    nouveau = nouveau if nouveau.startswith("/") else serie + "/" + nouveau
    if os.path.lexists(vers_hote(nouveau)):
        raise Arret("renommage : %s existe déjà" % nouveau)
    commande({"name": "RenameFiles", "seriesId": sid, "files": [fid]})
    f2 = get("/episodefile/%d" % fid, dict)
    if f2.get("path") != nouveau or f2.get("size") != f.get("size"):
        raise Arret("renommage du fichier %d : résultat inattendu (%s)" % (fid, f2.get("path")))
    return nouveau


def faire_importer(sid, x, j):
    e = Etat(sid)
    if any(l not in e.par_lab for l in x["vises"]) or sorted(x["episodeIds"]) != sorted(e.par_lab[l]["id"] for l in x["vises"]) or \
            any(e.par_id[i].get("seriesId", sid) != sid for i in x["episodeIds"]):
        raise Arret("episodeIds de l'appel : identifiant changé ou épisode d'une autre série : refus")
    if x["depuis"] == "place":
        f = e.fichiers.get(x["fichier"])
        if not f or f.get("path") != x["chemin"] or f.get("size") != x["taille"] or e.episodes_de(x["fichier"]) != sorted(x["avant"]):
            raise Arret("fichier %d changé entre la simulation et l'application (taille, chemin ou épisode)" % x["fichier"])
        source = f
    elif x["depuis"] == "inconnu":
        h = vers_hote(x["chemin"])
        if not os.path.isfile(h) or os.path.getsize(h) != x["taille"]:
            raise Arret("fichier %s absent ou changé entre la simulation et l'application : %s" % (x.get("cle"), h))
        if any(f.get("path") == x["chemin"] for f in e.fichiers.values()):
            raise Arret("fichier %s : Sonarr le connaît désormais : refus" % x.get("cle"))
        source = candidats_import(e, [os.path.dirname(x["chemin"])]).get(x["chemin"])
        if not source or not source.get("quality"):
            raise Arret("fichier %s : Sonarr ne le propose pas à l'import (GET /manualimport)" % x.get("cle"))
    else:
        h = vers_hote(x["chemin"])
        if not os.path.lexists(h) or (not os.path.islink(h) and os.path.getsize(h) != x["taille"]):
            raise Arret("fichier mis de côté absent ou changé : %s" % h)
        source = x.get("photo") or {}
    for l in x["vises"]:
        occ = e.occupant(l)
        if occ and not (x["depuis"] == "place" and occ == x["fichier"]):   # inconnu ou mis de côté : cible VIDE, sans exception
            raise Arret("%s est occupé par le fichier %d : l'import le ferait supprimer, arrêt" % (l, occ))
    avant_n = len(e.fichiers)
    corps = appel_import(sid, x, source)
    x["appel"] = corps
    h0 = vers_hote(x["chemin"])
    x["voisins"] = voisins(h0)                            # noté au journal, avec les sommes, AVANT l'appel
    x["dossier_anciens"] = vers_hote(chemin_anciens(j["_j"]["serie_path"], j["_j"]["lot_dossier"], x["n"]))
    if any(v["genre"] != "sous-titre" for v in x["voisins"]):
        essai_deplacement(os.path.dirname(h0), x["dossier_anciens"])
    x["etat"] = "en-cours"
    sauver(j["_f"], j["_j"])
    commande(corps)
    e2 = Etat(sid)
    ids = {e2.occupant(l) for l in x["vises"]}
    if len(ids) != 1 or 0 in ids:
        raise Arret("après import : %s ne tiennent pas un seul et même fichier" % " + ".join(x["vises"]))
    nid = ids.pop()
    if e2.fichiers.get(nid, {}).get("size") != x["taille"]:
        raise Arret("après import : taille du fichier %d inattendue" % nid)
    if e2.episodes_de(nid) != sorted(x["vises"]):
        raise Arret("après import : le fichier %d tient %s" % (nid, e2.episodes_de(nid)))
    for l in x.get("avant") or []:
        if l not in x["vises"] and e2.occupant(l):
            raise Arret("après import : %s tient encore un fichier" % l)
    plus = 0 if x["depuis"] == "place" else 1
    if len(e2.fichiers) != avant_n + plus:
        raise Arret("après import : %d fichiers dans la série au lieu de %d (un fichier aurait été supprimé)" % (len(e2.fichiers), avant_n + plus))
    chemin = renommer_cible(sid, nid)
    x["apres"] = {"id": nid, "chemin": chemin, "taille": x["taille"], "episodes": sorted(x["vises"]),
                  "photo": photo(get("/episodefile/%d" % nid, dict))}
    final = vers_hote(chemin)
    suivre_voisins(x, os.path.dirname(h0), final, x["dossier_anciens"])
    sauver(j["_f"], j["_j"])
    verifier_sommes(x, final)
    remettre_voisins(x, final)
    if x["depuis"] == "attente":
        reste = reste_attente(x, j)
        if reste:
            sauver(j["_f"], j["_j"])
            raise Arret("après le cycle, il reste %d fichier(s) dans %s : %s (à examiner à la main)"
                        % (len(reste), ATTENTE, ", ".join(reste)))
        vider_attente(os.path.dirname(h0))


def inverse(x):
    """Étape inverse d'une étape faite (d'après le journal) ; emporte les sommes des sous-titres d'origine et les anciens voisins à
    remettre."""
    a = x["apres"]
    vs = x.get("voisins") or []
    sommes = [{"suffixe": v["suffixe"], "sha256": v["sha256"]} for v in vs if v["genre"] == "sous-titre"]
    remettre = [dict(v) for v in vs if v["genre"] != "sous-titre" and v.get("range") and not v.get("extra")]
    if x["type"] == "mettre-de-cote":
        y = {"type": "importer", "fichier": None, "depuis": "attente", "chemin": x["vers"], "taille": x["taille"], "avant": [],
             "origine": x["avant"], "vises": x["avant"], "episodeIds": x["episodeIds_avant"], "photo": x["photo"],
             "raison": "retour de l'étape %d" % x["n"]}
    elif x["depuis"] in ("attente", "inconnu"):       # inconnu : remis à sa place d'origine, Sonarr l'oublie à la réanalyse
        y = {"type": "mettre-de-cote", "fichier": a["id"], "chemin": a["chemin"], "taille": a["taille"], "avant": a["episodes"],
             "vers": x["chemin"], "depuis_retour": x["depuis"]}
    else:
        y = {"type": "importer", "fichier": a["id"], "depuis": "place", "chemin": a["chemin"], "taille": a["taille"], "avant": a["episodes"],
             "origine": a["episodes"], "vises": x["avant"], "episodeIds": x["episodeIds_avant"], "raison": "retour de l'étape %d" % x["n"]}
    y["sommes_origine"] = sommes
    y["remettre"] = remettre
    y["depuis_inconnu"] = x.get("depuis") == "inconnu"
    return y


def anciennes_fiches(etapes, seulement_faites):
    """Chemins smb:// dont la fiche Kodi est à retirer : imports en place, mises de côté, et fichiers « inconnu » importés."""
    out = []
    for x in etapes:
        if seulement_faites and x.get("etat") != "fait":
            continue
        if x.get("type") == "mettre-de-cote" or x.get("type") == "importer" and x.get("depuis") == "place":
            out.append("%s" % vers_smb(x["chemin"]))
        elif x.get("type") == "importer" and x.get("depuis") == "inconnu":
            out.append("%s (fichier « inconnu » : si Kodi l'a déjà sous un autre numéro)" % vers_smb(x["chemin"]))
    return out


def derouler(sid, serie_path, lot, etapes, jf, titre, retour=False):
    j = {"lot": lot, "serie": sid, "serie_path": serie_path, "titre": titre, "etapes": etapes, "debut": time.strftime("%Y-%m-%d %H:%M:%S"),
         "lot_dossier": lot + ("-retour" if retour else "")}
    if os.path.exists(jf):
        j = json.load(open(jf, encoding="utf-8"))
        etapes = j["etapes"]
        if any(x.get("etat") == "en-cours" for x in etapes):
            raise Arret("le journal %s a une étape « en-cours » (arrêt au milieu) : à examiner à la main" % jf)
        if all(x.get("etat") == "fait" for x in etapes):
            print("Lot déjà fait d'après %s : rien à faire." % jf)
            return 0
        print("Reprise du lot d'après %s." % jf)
    j.setdefault("lot_dossier", lot + ("-retour" if retour else ""))
    ctx = {"_f": jf, "_j": j}
    faites = 0
    try:
        e = Etat(sid)
        for x in etapes:                    # identifiants des épisodes de départ, pour le retour
            x.setdefault("episodeIds_avant", [e.par_lab[l]["id"] for l in (x.get("avant") or x.get("origine") or []) if l in e.par_lab])
        sauver(jf, j)
        for x in etapes:
            if x.get("etat") == "fait":
                continue
            garde_etape()
            print("Étape %d : %s du fichier %s" % (x["n"], x["type"], x.get("fichier")))
            (faire_mettre_de_cote if x["type"] == "mettre-de-cote" else faire_importer)(sid, x, ctx)
            x["etat"] = "fait"
            x["quand"] = time.strftime("%Y-%m-%d %H:%M:%S")
            sauver(jf, j)
            faites += 1
            print("  fait : %s" % (x["apres"]["chemin"]))
    finally:
        if faites:
            try:
                noms = ecrire_scans(demande_scan([serie_path]))
                print("Demande de scan Kodi écrite : %s" % ", ".join(noms))
            except (Arret, OSError) as a:
                print("Demande de scan Kodi NON écrite : %s" % a)
            print("Anciennes fiches Kodi à retirer une à une par la session de la box (ce script ne le fait pas) :")
            for c in anciennes_fiches(etapes, True):
                print("  - %s" % c)
            rangs = sorted({v["range"] for x in etapes for v in x.get("voisins") or [] if v.get("range") and os.path.exists(v["range"])})
            if rangs:
                print("Anciens voisins mis de côté (jamais supprimés ; retour : --retour %s) :" % lot)
                for c in rangs:
                    print("  - %s" % c)
            if any(x.get("etat") == "fait" and x["type"] == "mettre-de-cote" for x in etapes) and \
                    not all(x.get("etat") == "fait" for x in etapes):
                print("ATTENTION : un fichier est encore dans le dossier d'attente : relancer la même commande pour finir le cycle.")
    return 0


def archiver(lot):
    """Retour fini : les deux journaux du lot partent, datés, dans <ETAT>/archives (une nouvelle application repart de zéro, un
    second retour n'a plus rien à défaire)."""
    jr = journal_chemin(lot, True)
    try:
        etapes = json.load(open(jr, encoding="utf-8"))["etapes"]
    except (OSError, ValueError, KeyError):
        return
    if not all(x.get("etat") == "fait" for x in etapes):
        return
    a = os.path.join(ETAT, "archives")
    os.makedirs(a, exist_ok=True)
    date = time.strftime("%Y%m%d-%H%M%S")
    for f in (journal_chemin(lot), jr):
        if os.path.exists(f):
            n = os.path.basename(f)[:-len(".json")]
            dst = os.path.join(a, "%s.%s.json" % (n, date))
            k = 1
            while os.path.lexists(dst):
                k += 1
                dst = os.path.join(a, "%s.%s-%d.json" % (n, date, k))
            os.rename(f, dst)
            print("Journal archivé : %s" % dst)
    fsync_dossier(a)
    fsync_dossier(ETAT)


def appliquer(lot, dossier, retour=False):
    if de_nuit():
        print("Refus : 02:30 - 04:45, heure des tâches de nuit.")
        return 3
    if retour:
        jf0 = journal_chemin(lot)
        if not os.path.exists(jf0):
            print("Refus : aucun journal pour le lot %s (%s) : rien à défaire (un retour fini archive ses journaux dans %s)."
                  % (lot, jf0, os.path.join(ETAT, "archives")))
            return 3
        j0 = json.load(open(jf0, encoding="utf-8"))
        if any(x.get("etat") == "en-cours" for x in j0["etapes"]):
            print("Arrêt : le journal du lot a une étape « en-cours » : à examiner à la main.")
            return 1
        faites = [x for x in j0["etapes"] if x.get("etat") == "fait"]
        etapes = [inverse(x) for x in reversed(faites)]
        for i, x in enumerate(etapes, 1):
            x["n"] = i
        sid, sp, titre = j0["serie"], j0["serie_path"], j0.get("titre", "")
    else:
        f = os.path.join(dossier, "PLAN-%s.json" % lot)
        if not os.path.exists(f):
            print("Refus : plan %s introuvable." % f)
            return 2
        p = charger_plan(f)
        lots, ecran = lire_choix(os.path.join(dossier, "CHOIX.md"))
        p, ecartes = filtrer(p, ecran)
        for x in ecartes:
            print("Laissé de côté (image non vérifiée, case « vu à l'écran `%s/%s` » non cochée) : %s" % (p["lot"], cle_ligne(x), x.get("raison", "")))
        if not p["fichiers"]:
            print("Refus : aucun fichier du lot n'est retenu.")
            return 3
        if not lots.get(lot):
            print("Refus : la case du lot « %s » n'est pas cochée dans %s/CHOIX.md." % (lot, dossier))
            return 3
        if p.get("a_verifier_ecran") and not ecran.get(lot):
            print("Refus : lot « à vérifier à l'écran d'abord » : la case « vu à l'écran » n'est pas cochée.")
            return 3
        e = Etat(p["serie"]["id"])
        if not os.path.exists(journal_chemin(lot)):
            err, av = valider(p, e)
            etapes = calculer_ordre(p, e) if not err else []
            if any(x["type"] == "mettre-de-cote" for x in etapes):
                inc = inconnus_sur_disque(e)
                if inc:
                    err.append("vidéos inconnues de Sonarr dans le dossier de la série (la réanalyse les importerait)")
            if err:
                for m in err:
                    print("ÉCART : %s" % m)
                print("Arrêt : rien n'a été fait.")
                return 1
            for m in av:
                print("Attention : %s" % m)
        else:
            etapes = None
        sid, sp, titre = e.sid, e.serie["path"], e.serie.get("title")
    l, d = lecture_en_cours()
    if l:
        print("Reporté : lecture en cours sur la box (%s). Rien n'a été fait." % d)
        return 75
    t = kodi_verrou.prendre("rattachement-corriger", lot)
    if not t:
        print("Reporté : KODI-VERROU tenu (%s). Rien n'a été fait." % kodi_verrou.porteur())
        return 75
    ECRITURE[0] = True
    try:
        print("Lot %s (%s) : l'état « vu » de ces épisodes est PERDU dans Kodi (le chemin du fichier change)." % (lot, titre))
        jf = journal_chemin(lot, retour)
        if etapes is None:
            etapes = []                     # reprise : derouler lit le journal
        code = derouler(sid, sp, lot, etapes, jf, titre, retour)
        if retour and code == 0:
            archiver(lot)
        return code
    except Report as r:
        print("Reporté : %s. Relancer la même commande plus tard." % r)
        return 75
    except (Arret, OSError) as a:
        print("ARRÊT : %s" % a)
        return 1
    finally:
        ECRITURE[0] = False
        kodi_verrou.rendre(t)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Corrige des rattachements fichier -> épisode dans Sonarr, lot par lot (voir l'en-tête).")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--simuler", action="store_true")
    g.add_argument("--appliquer", action="store_true")
    g.add_argument("--retour", metavar="LOT")
    ap.add_argument("--lot")
    ap.add_argument("--plan", action="append", default=[])
    ap.add_argument("--plans", default=PLANS)
    a = ap.parse_args(argv)
    try:
        if a.appliquer:
            if not a.lot:
                print("--appliquer exige --lot <nom>")
                return 2
            return appliquer(a.lot, a.plans)
        if a.retour:
            return appliquer(a.retour, a.plans, retour=True)
        fichiers = a.plan or sorted(os.path.join(a.plans, n) for n in os.listdir(a.plans) if re.match(r"^PLAN-.*\.json$", n))
        if a.lot:
            fichiers = [f for f in fichiers if os.path.basename(f) == "PLAN-%s.json" % a.lot]
        if not fichiers:
            print("Aucun plan.")
            return 2
        return simuler(fichiers)
    except Arret as x:
        print("ARRÊT : %s" % x)
        return 1


if __name__ == "__main__":
    sys.exit(main())
