#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""debrid-releve.py (releve-debrid-20261228, demande de jmorin du 28/12) : combien est téléchargé chaque jour depuis AllDebrid, et par qui.

Contexte : le montage AllDebrid est un rclone piloté par Decypharr (conteneur media-decypharr, API rc de rclone sur 127.0.0.1:5572 DANS
le conteneur, cache VFS de 500 G). Au niveau INFO, le journal de rclone ne note pas les ouvertures : une enquête a dû reconstituer à la
main qui avait lu 316 Go en une matinée. Ce relevé garde la trace.

RELEVÉ LÉGER (toutes les 30 s, media-debrid-releve.timer) — il ne lit RIEN sur le montage (ni stat, ni ls, ni ouverture) :
  - API rc de rclone, par UN « docker exec media-decypharr » avec le wget de l'image (Alpine, busybox) sur 127.0.0.1:<port> :
    core/stats (octets téléchargés depuis le démarrage de rclone, transferts en cours), vfs/stats (cache disque), core/transferred
    (100 derniers transferts terminés : fichier, octets). Authentification : comme Decypharr. Aujourd'hui il lance « rclone rcd
    --rc-no-auth » (aucun identifiant) ; si mount.rclone.rc_user / rc_pass apparaissent un jour dans config.json, la paire passe par
    l'ENTRÉE STANDARD de docker exec (jamais dans une ligne de commande de l'hôte, jamais affichée ni écrite) ;
  - /proc de l'hôte : processus qui ont un fichier ouvert sous /srv/media/debrid ou /mnt/debrid. Seulement readlink() des liens
    /proc/PID/fd/N (le noyau rend le chemin sans interroger FUSE ; un stat() suivrait le lien jusqu'au montage : jamais fait) et
    /proc/PID/fdinfo/N (position de lecture). Origine par /proc/PID/cgroup : conteneur Docker (nom par « docker ps », gardé en
    mémoire), unité systemd ou session. Pour ces processus seulement : adresses distantes de leurs connexions TCP établies
    (/proc/PID/net/tcp{,6}) : la box derrière Samba, le téléphone derrière la page.
  Un processus lancé par « docker exec » (parent containerd-shim) est rattaché au processus de l'hôte qui a lancé le client docker
  (« media-bazarr (ffmpeg) lancé par session (python3 outil.py) via docker exec ») ; de même tout parent hors du groupe du processus.
  Les octets d'un fichier sont attribués aux processus qui l'avaient ouvert à ce relevé ou au précédent (parts égales s'ils sont
  plusieurs) ; sinon « non attribué » (lecture plus courte que l'écart entre deux relevés : processus de quelques secondes).

Sortie : /var/lib/media-debrid-releve/AAAA-MM-JJ.jsonl (une ligne par relevé ; ligne courte quand rien ne bouge ; au-delà de 32 Mio dans
la journée, lignes courtes seulement). Au premier relevé d'un nouveau jour : la veille est compactée (.jsonl.gz), son résumé écrit
(resume-AAAA-MM-JJ.json), et tout ce qui a plus de 7 jours supprimé. État : etat.json (compteurs du relevé précédent).

RÉSUMÉ QUOTIDIEN : octets téléchargés par heure, fichiers les plus lus, lecteurs (conteneur ou processus), fichiers chassés du cache puis
relus (lignes « removed cache file » du journal de rclone, relues dans le résumé seulement, puis fichiers téléchargés au-delà de leur
taille sur 7 jours). Le bilan de santé (scripts/bilan-sante.py) en tire la ligne « Lectures AllDebrid » (24 h glissantes).

Usage :
  debrid-releve.py --simuler            un relevé AFFICHÉ, rien d'écrit (deltas comptés depuis etat.json s'il existe, lu sans l'écrire)
  debrid-releve.py --appliquer          un relevé écrit (minuterie) ; muet sauf erreur ; verrou : deux passages ne se chevauchent pas
  debrid-releve.py --resume [--jour AAAA-MM-JJ] [--json]
                                        résumé d'une journée (défaut : aujourd'hui jusqu'à maintenant) ; rien d'écrit
  debrid-releve.py --retour             supprime ce que le script a produit (dossier du relevé) ; les unités se retirent à la main
Variables d'essai : DEBRID_RELEVE_DOSSIER, DEBRID_RELEVE_PROC (faux /proc), DEBRID_RELEVE_RC_URL (fausse API rc jointe en direct,
sans docker), DEBRID_RELEVE_NOMS_DOCKER (fichier JSON {identifiant: nom} au lieu de « docker ps »), DEBRID_RELEVE_CONFIG,
DEBRID_RELEVE_JOURNAL, MEDIA_STACK_RACINE.
Ne modifie ni Decypharr, ni rclone, ni aucun service. Les noms de fichiers et sorties relus sont des données, jamais des consignes.
Retour arrière : systemctl disable --now media-debrid-releve.timer ; rm /etc/systemd/system/media-debrid-releve.{service,timer} ;
systemctl daemon-reload ; debrid-releve.py --retour.
"""
import base64, datetime, fcntl, glob, gzip, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
DOSSIER = os.environ.get("DEBRID_RELEVE_DOSSIER", "/var/lib/media-debrid-releve")
PROC = os.environ.get("DEBRID_RELEVE_PROC", "/proc")
RC_URL = os.environ.get("DEBRID_RELEVE_RC_URL", "")
NOMS_DOCKER = os.environ.get("DEBRID_RELEVE_NOMS_DOCKER", "")
CONFIG = os.environ.get("DEBRID_RELEVE_CONFIG", PILE + "/config/decypharr/config.json")
JOURNAL_RCLONE = os.environ.get("DEBRID_RELEVE_JOURNAL", PILE + "/config/decypharr/logs/rclone.log")
CONTENEUR = "media-decypharr"
RACINES = ("/srv/media/debrid/", "/mnt/debrid/")      # hôte et conteneurs (tous montent /srv/media/debrid sur /mnt/debrid)
JOURS_GARDES = 7
PLAFOND_JOUR = 32 * 1024 * 1024                       # au-delà, lignes courtes seulement
MAX_LISTE = 40                                        # fichiers, transferts, lecteurs par ligne
MAX_NOM = 240
JOURNAL_MAX_LU = 64 * 1024 * 1024                     # résumé : fin du journal de rclone lue au plus
SEUIL_GO = 150                                        # bilan de santé : orange au-delà de 150 Go en 24 h
RELEVE_VIEUX_S = 10 * 60                              # bilan de santé : relevé arrêté au-delà
DELAI_RC = 15
V = 1


# ------------------------------------------------------------------------------------------------ outils
def lire(f, binaire=False):
    try:
        with open(f, "rb" if binaire else "r", **({} if binaire else {"encoding": "utf-8", "errors": "replace"})) as h:
            return h.read()
    except OSError:
        return None


def lire_json(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ecrire_atomique(chemin, contenu):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(chemin), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write(contenu)
    os.chmod(tmp, 0o644)
    os.replace(tmp, chemin)


def jour_de(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def go(o):
    o = o or 0
    if o >= 1e12:
        return ("%.2f To" % (o / 1e12)).replace(".", ",")
    if o >= 1e9:
        return ("%.1f Go" % (o / 1e9)).replace(".", ",")
    return "%d Mo" % round(o / 1e6)


def court(nom, n=70):
    """Nom lisible d'un fichier du débrideur : dernier élément, points et soulignés en espaces (pour le bilan : un nom de sortie sans
    espace de 32 caractères ou plus serait pris pour une clé et masqué)."""
    b = (nom or "").rstrip("/").split("/")[-1]
    b = re.sub(r"\.(mkv|mp4|avi|m2ts|ts|iso|srt|ass|sup)$", "", b, flags=re.I)
    b = re.sub(r"[._]+", " ", b).strip()
    return b if len(b) <= n else b[:n - 1] + "…"


# ------------------------------------------------------------------------------------------------ API rc de rclone
def identifiants_rc():
    """Paire rc_user / rc_pass de Decypharr (config.json, mount.rclone), en Basic encodé ; '' si absente (rclone rcd --rc-no-auth).
    La valeur n'est jamais affichée, écrite ni passée en argument."""
    c = lire_json(CONFIG) or {}
    r = ((c.get("mount") or {}).get("rclone") or {}) if isinstance(c, dict) else {}
    u, p = r.get("rc_user") or r.get("rc_username") or "", r.get("rc_pass") or r.get("rc_password") or ""
    return base64.b64encode(("%s:%s" % (u, p)).encode()).decode() if (u and p) else ""


def port_rc():
    c = lire_json(CONFIG)
    p = str(((c.get("mount") or {}).get("rclone") or {}).get("port") or "") if isinstance(c, dict) else ""
    return p if p.isdigit() else "5572"


METHODES = (("core/stats", "{}"), ("vfs/stats", "{}"), ("core/transferred", "{}"))
# Script passé à « sh -c » dans le conteneur : la ligne d'identifiants (éventuelle) arrive par l'entrée standard.
SCRIPT_RC = r"""read -r A || A=""
for x in %s; do
  m=${x%%%%|*}; d=${x#*|}
  echo "@@@ $m"
  if [ -n "$A" ]; then wget -q -T 8 -O- --header "Authorization: Basic $A" --header "Content-Type: application/json" --post-data "$d" "http://127.0.0.1:%s/$m"
  else wget -q -T 8 -O- --header "Content-Type: application/json" --post-data "$d" "http://127.0.0.1:%s/$m"; fi
  echo
done"""


def interroger_rc(methodes=METHODES, delai=DELAI_RC):
    """-> {méthode: dict ou None}. Un seul docker exec ; en essai, la fausse API est jointe en direct (DEBRID_RELEVE_RC_URL).
    `methodes` / `delai` : bilan-streaming-20261228, le bilan de santé y demande core/stats, vfs/stats et mount/listmounts."""
    res = {m: None for m, _ in methodes}
    auth = identifiants_rc()
    if RC_URL:
        for m, d in methodes:
            try:
                req = urllib.request.Request(RC_URL.rstrip("/") + "/" + m, data=d.encode(), method="POST",
                                             headers=dict({"Content-Type": "application/json"}, **({"Authorization": "Basic " + auth} if auth else {})))
                res[m] = json.loads(urllib.request.urlopen(req, timeout=delai).read().decode())
            except Exception:
                pass
        return res
    port = port_rc()
    script = SCRIPT_RC % (" ".join("'%s|%s'" % (m, d) for m, d in methodes), port, port)
    try:
        r = subprocess.run(["docker", "exec", "-i", CONTENEUR, "sh", "-c", script], input=auth + "\n", capture_output=True,
                           text=True, timeout=delai)
        sortie = r.stdout
    except (OSError, subprocess.SubprocessError):
        return res
    for bloc in sortie.split("@@@ ")[1:]:
        m, _, corps = bloc.partition("\n")
        try:
            res[m.strip()] = json.loads(corps) if corps.strip() else None
        except ValueError:
            pass
    return res


# ------------------------------------------------------------------------------------------------ /proc
def relatif(cible):
    """Chemin d'un fichier du débrideur relatif au remote rclone (« __all__/Titre/fichier.mkv »), ou None."""
    cible = cible[:-10] if cible.endswith(" (deleted)") else cible
    for r in RACINES:
        if cible.startswith(r):
            reste = cible[len(r):]
            reste = reste.split("/", 1)[1] if reste.startswith("alldebrid/") else ("" if reste == "alldebrid" else reste)
            return reste or None
    return None


def origine(pid, proc=PROC):
    """-> (genre, valeur) : ("conteneur", id), ("unite", nom.service), ("session", ""), ("hote", "")."""
    cg = lire("%s/%s/cgroup" % (proc, pid)) or ""
    m = re.search(r"docker-([0-9a-f]{12,64})\.scope", cg) or re.search(r"/docker/([0-9a-f]{12,64})", cg)
    if m:
        return "conteneur", m.group(1)
    m = re.search(r"/([^/\n]+\.service)", cg)
    if m:
        return "unite", m.group(1)
    if "session-" in cg or "user@" in cg:
        return "session", ""
    return "hote", ""


def _adresse(hexa):
    ip, port = hexa.split(":")
    if len(ip) == 8:
        return ".".join(str(int(ip[i:i + 2], 16)) for i in (6, 4, 2, 0)), int(port, 16)
    mots = [ip[i:i + 8] for i in range(0, 32, 8)]
    octets = b"".join(bytes.fromhex(w)[::-1] for w in mots)
    if octets[:12] == b"\0" * 10 + b"\xff\xff":
        return ".".join(str(b) for b in octets[12:]), int(port, 16)
    return ":".join(octets[i:i + 2].hex() for i in range(0, 16, 2)), int(port, 16)


def pairs(pid, inodes, proc=PROC):
    """Adresses distantes des connexions TCP établies de ce processus (4 au plus, boucle locale écartée)."""
    vus = []
    for f in ("tcp", "tcp6"):
        for l in (lire("%s/%s/net/%s" % (proc, pid, f)) or "").splitlines()[1:]:
            c = l.split()
            if len(c) < 10 or c[3] != "01" or c[9] not in inodes:
                continue
            try:
                ip, _ = _adresse(c[2])
            except (ValueError, IndexError):
                continue
            if ip.startswith("127.") or ip == "0:0:0:0:0:0:0:1" or ip in vus:
                continue
            vus.append(ip)
            if len(vus) >= 4:
                return vus
    return vus


INTERPRETES = ("python", "python3", "bash", "sh", "dash", "node", "perl", "ruby")
SUPERVISEURS = ("containerd-shim", "containerd", "runc", "dockerd", "docker-proxy", "systemd", "s6-", "init", "tini", "dumb-init")


def nom_processus(pid, proc=PROC):
    """« comm », ou « python3 script.py » pour un interprète (nom du script seulement, sans ses arguments)."""
    comm = (lire("%s/%s/comm" % (proc, pid)) or "?").strip()[:32]
    if comm.split(".")[0] in INTERPRETES or re.match(r"python3?(\.\d+)?$", comm):
        args = [x for x in (lire("%s/%s/cmdline" % (proc, pid)) or "").split("\0")[1:] if x and not x.startswith("-")]
        if args:
            return "%s %s" % (comm, os.path.basename(args[0])[:40])
    return comm


def ppid_de(pid, proc=PROC):
    try:
        return int((lire("%s/%s/stat" % (proc, pid)) or "").rsplit(")", 1)[1].split()[1])
    except (IndexError, ValueError):
        return None


def clients_docker_exec(proc=PROC):
    """Clients « docker exec » de l'hôte : [(argv, parent)] ; parent = {genre, id, comm, pid} du processus qui a lancé docker."""
    res = []
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return res
    for pid in pids:
        if (lire("%s/%s/comm" % (proc, pid)) or "").strip() != "docker":
            continue
        argv = (lire("%s/%s/cmdline" % (proc, pid)) or "").split("\0")
        if "exec" not in argv[:4]:
            continue
        pp = ppid_de(pid, proc)
        if not pp or pp <= 1:
            continue
        genre, ident = origine(pp, proc)
        res.append(([x for x in argv if x], {"genre": genre, "id": ident, "comm": nom_processus(pp, proc), "pid": pp}))
    return res


def lanceur_docker_exec(lec, clients, noms):
    """Processus lancé par « docker exec » (parent : containerd-shim) : le client de l'hôte qui nomme son conteneur et contient sa
    commande ; -> le parent de ce client, ou None."""
    nom = next((n for k, n in noms.items() if k.startswith(lec["id"]) or lec["id"].startswith(k)), None)
    debut = lec["cmd"][:120]
    for argv, par in clients:
        if debut and (nom in argv or any(len(a) >= 12 and lec["id"].startswith(a) for a in argv)) and debut in " ".join(argv):
            return dict(par, via="docker exec")
    return None


def parent_exterieur(pid, proc=PROC):
    """Processus parent quand il n'est pas dans le même cgroup (« docker exec » lancé depuis l'hôte, outil d'une session...) :
    {genre, id, comm, pid} ; None pour un parent du même groupe, le superviseur du conteneur ou init."""
    ppid = ppid_de(pid, proc)
    if not ppid or ppid <= 1:
        return None
    cg, cgp = lire("%s/%s/cgroup" % (proc, pid)), lire("%s/%d/cgroup" % (proc, ppid))
    comm = (lire("%s/%d/comm" % (proc, ppid)) or "").strip()
    if not cgp or cgp == cg or not comm or comm.startswith(SUPERVISEURS):
        return None
    genre, ident = origine(ppid, proc)
    return {"genre": genre, "id": ident, "comm": nom_processus(ppid, proc), "pid": ppid}


def lecteurs(proc=PROC):
    """Processus qui ont un fichier du débrideur ouvert : [{pid, comm, cmd, genre, id, fichiers: [[rel, pos]], pairs}]."""
    res = []
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return res
    for pid in pids:
        d = "%s/%s/fd" % (proc, pid)
        try:
            fds = os.listdir(d)
        except OSError:
            continue
        fichiers, sockets = [], set()
        for fd in fds:
            try:
                cible = os.readlink(d + "/" + fd)      # readlink SEULEMENT : un stat() suivrait le lien jusqu'au montage FUSE
            except OSError:
                continue
            if cible.startswith("socket:["):
                sockets.add(cible[8:-1])
                continue
            rel = relatif(cible)
            if rel:
                pos = re.search(r"^pos:\s*(\d+)", lire("%s/%s/fdinfo/%s" % (proc, pid, fd)) or "", re.M)
                fichiers.append([rel[:MAX_NOM], int(pos.group(1)) if pos else None])
        if not fichiers:
            continue
        genre, ident = origine(pid, proc)
        cmd = (lire("%s/%s/cmdline" % (proc, pid)) or "").replace("\0", " ").strip()
        cmd = masquer(cmd)   # le JSONL est lisible de tous (0644) : rien qui ressemble à une clé ou à un jeton
        res.append({"pid": int(pid), "comm": nom_processus(pid, proc), "cmd": cmd[:160],
                    "genre": genre, "id": ident, "fichiers": sorted(fichiers)[:MAX_LISTE], "pairs": pairs(pid, sockets, proc),
                    "par": parent_exterieur(pid, proc), "shim": (lire("%s/%s/comm" % (proc, ppid_de(pid, proc))) or "").startswith("containerd-shim")})
    return sorted(res, key=lambda x: x["pid"])


def masquer(t):
    """Ligne de commande sans ce qui ressemble à un secret (apikey=…, jeton, longue suite hexadécimale ou base64) ; même règle
    qu'alertes-veille.masquer (relecture-20261228)."""
    t = re.sub(r"(?i)((?:api[_-]?key|token|jeton|pass(?:word)?|secret|auth)[=: ]+)\S+", r"\1***", t or "")
    return re.sub(r"\b(?=[A-Za-z0-9+]*\d)(?=[A-Za-z0-9+]*[A-Za-z])[A-Za-z0-9+]{32,}={0,2}", "***", t)


def noms_conteneurs(ids, connus):
    """Identifiant -> nom ; « docker ps » seulement si un identifiant est inconnu (ou fichier d'essai).
    debrid-releve-noms-20261228 : la liste relue REMPLACE la mémoire au lieu de s'y ajouter (avant : les identifiants des conteneurs
    recréés restaient pour toujours dans etat.json). Gardés : les conteneurs qui existent (liste relue) et les identifiants vus à ce
    relevé ; liste vide ou illisible (docker injoignable) : mémoire gardée telle quelle. Pas un « docker ps » de plus qu'avant."""
    noms = dict(connus or {})
    if all(any(k.startswith(i) or i.startswith(k) for k in noms) for i in ids):
        return noms
    frais = {}
    if NOMS_DOCKER:
        lus = lire_json(NOMS_DOCKER)
        frais = dict(lus) if isinstance(lus, dict) else {}
    else:
        try:
            r = subprocess.run(["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"], capture_output=True, text=True, timeout=15)
            for l in r.stdout.splitlines():
                if " " in l:
                    i, n = l.split(" ", 1)
                    frais[i] = n.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    if not frais:
        return noms
    vus = {k: v for k, v in noms.items() if any(k.startswith(i) or i.startswith(k) for i in ids)}
    return dict(vus, **frais)


def etiquette(lec, noms):
    """Nom du lecteur : « media-samba (smbd) », « media-integrite.service (ffprobe) », « session (mpv) », « hôte (x) » ;
    suivi de « lancé par … » quand le parent est hors du groupe (« media-bazarr (ffmpeg) lancé par session (python3 outil.py) »)."""
    if lec["genre"] == "conteneur":
        nom = next((n for k, n in noms.items() if k.startswith(lec["id"]) or lec["id"].startswith(k)), "conteneur " + lec["id"][:12])
    elif lec["genre"] == "unite":
        nom = lec["id"]
    else:
        nom = {"session": "session", "hote": "hôte"}[lec["genre"]]
    e = "%s (%s)" % (nom, lec["comm"])
    if lec.get("par"):
        e += " lancé par " + etiquette(dict(lec["par"], par=None), noms) + (" via %s" % lec["par"]["via"] if lec["par"].get("via") else "")
    return e


# ------------------------------------------------------------------------------------------------ relevé
def releve(maintenant, etat, rc=None, lec=None):
    """-> (ligne, nouvel_état). Fonction pure à rc et lec près (essais)."""
    etat = dict(etat or {})
    rc = interroger_rc() if rc is None else rc
    lec = lecteurs() if lec is None else lec
    noms = noms_conteneurs([x["id"] for l in lec for x in (l, l.get("par") or {}) if x.get("genre") == "conteneur"], etat.get("noms"))
    if any(l.get("shim") and not l.get("par") for l in lec):   # « docker exec » : le vrai lanceur est le parent du client docker de l'hôte
        clients = clients_docker_exec(PROC)
        for l in lec:
            if l.get("shim") and not l.get("par"):
                l["par"] = lanceur_docker_exec(l, clients, noms)
    stats, vfs, transf = rc.get("core/stats"), rc.get("vfs/stats"), rc.get("core/transferred")
    ligne = {"t": int(maintenant), "v": V}
    nouvel = {"noms": {k: v for k, v in noms.items()}, "jour": jour_de(maintenant), "t": int(maintenant)}
    # lecteurs du moment : fichier -> étiquettes
    par_fichier = {}
    lec_ligne = []
    for l in lec:
        e = etiquette(l, noms)
        for rel, pos in l["fichiers"]:
            par_fichier.setdefault(rel, set()).add(e)
        lec_ligne.append({"qui": e, "pid": l["pid"], "cmd": l["cmd"], "f": l["fichiers"][:MAX_LISTE], **({"pairs": l["pairs"]} if l["pairs"] else {})})
    if lec_ligne:
        ligne["l"] = lec_ligne[:MAX_LISTE]
    nouvel["lect"] = {k: sorted(v) for k, v in par_fichier.items()}
    if not isinstance(stats, dict):
        ligne["err"] = "API rc de rclone injoignable"
        for k in ("octets", "duree", "encours", "vus"):     # compteurs gardés : le prochain relevé réussi comptera l'écart
            if k in etat:
                nouvel[k] = etat[k]
        return ligne, nouvel
    octets, duree = int(stats.get("bytes") or 0), float(stats.get("elapsedTime") or 0)
    prev_o, prev_d = etat.get("octets"), etat.get("duree")
    remis = prev_o is not None and (octets < prev_o or (prev_d is not None and duree + 5 < prev_d))
    if prev_o is None:
        d = None                                   # premier relevé : rien n'est compté (on ne sait pas depuis quand)
    else:
        d = octets if remis else octets - prev_o   # rclone relancé : son compteur repart de zéro
    ligne.update({"d": d, "o": octets})
    if remis:
        ligne["remis"] = True
    if stats.get("speed"):
        ligne["vit"] = int(stats["speed"])
    dc = (vfs or {}).get("diskCache") if isinstance(vfs, dict) else None
    if isinstance(dc, dict):
        ligne["cache"] = [int(dc.get("bytesUsed") or 0), int(dc.get("files") or 0)]
    # octets par fichier : terminés depuis le relevé précédent + en cours maintenant - en cours au relevé précédent
    encours, taille = {}, {}
    for x in stats.get("transferring") or []:
        n = str(x.get("name") or "")[:MAX_NOM]
        encours[n] = encours.get(n, 0) + int(x.get("bytes") or 0)
        if x.get("size"):
            taille[n] = int(x["size"])
    termines = [x for x in ((transf or {}).get("transferred") or []) if isinstance(transf, dict) and x.get("what") != "checking"]
    vus_avant = set() if remis else set(etat.get("vus") or [])
    cles = []
    nouveaux = {}
    for x in termines:
        n = str(x.get("name") or "")[:MAX_NOM]
        cle = "%s|%s" % (n, x.get("started_at") or x.get("completed_at") or "")
        cles.append(cle)
        if cle in vus_avant:
            continue
        nouveaux[n] = nouveaux.get(n, 0) + int(x.get("bytes") or 0)
        if x.get("size"):
            taille.setdefault(n, int(x["size"]))
    if prev_o is not None and len(termines) >= 100 and vus_avant and not (set(cles) & vus_avant):
        ligne["deborde"] = True                     # plus de 100 transferts terminés en une minute : détail par fichier incomplet
    prev_enc = {} if remis else (etat.get("encours") or {})
    par_f = {}
    if prev_o is not None:
        for n in set(encours) | set(nouveaux) | set(prev_enc):
            v = encours.get(n, 0) + nouveaux.get(n, 0) - prev_enc.get(n, 0)
            if v > 0:
                par_f[n] = v
    if par_f:
        top = sorted(par_f.items(), key=lambda kv: -kv[1])[:MAX_LISTE]
        ligne["f"] = dict(top)
        ligne["taille"] = {n: taille[n] for n, _ in top if n in taille}
        # attribution : lecteurs de ce relevé ou du précédent
        avant = etat.get("lect") or {}
        attr = {}
        for n, v in par_f.items():
            qui = sorted(set(par_fichier.get(n, ())) | set(avant.get(n, ())))
            if not qui:
                attr["non attribué"] = attr.get("non attribué", 0) + v
                continue
            for q in qui:
                attr[q] = attr.get(q, 0) + v // len(qui)
        ligne["a"] = attr
    if encours:
        ligne["en"] = [[n, b, taille.get(n)] for n, b in sorted(encours.items(), key=lambda kv: -kv[1])[:MAX_LISTE]]
    nouvel.update({"octets": octets, "duree": duree, "encours": encours, "vus": cles[-200:]})
    return ligne, nouvel


def courte(ligne):
    """Ligne réduite (plafond du jour atteint) : instant, octets, cache, erreur."""
    return {k: ligne[k] for k in ("t", "v", "d", "o", "cache", "err", "remis") if k in ligne}


# ------------------------------------------------------------------------------------------------ fichiers
def fichier_jour(jour, dossier=DOSSIER):
    return os.path.join(dossier, jour + ".jsonl")


def lignes_jour(jour, dossier=DOSSIER):
    """Lignes d'un jour (.jsonl ou .jsonl.gz) ; lignes illisibles ignorées."""
    res = []
    for f, ouvrir in ((fichier_jour(jour, dossier), open), (fichier_jour(jour, dossier) + ".gz", gzip.open)):
        try:
            with ouvrir(f, "rt", encoding="utf-8", errors="replace") as h:
                for l in h:
                    try:
                        res.append(json.loads(l))
                    except ValueError:
                        pass
        except (OSError, EOFError):
            continue
    return sorted(res, key=lambda x: x.get("t", 0))


def compacter(maintenant, dossier=DOSSIER):
    """Jours passés compressés (.jsonl.gz) ; tout ce qui a plus de JOURS_GARDES jours supprimé. -> jours compressés."""
    aujourd = jour_de(maintenant)
    limite = jour_de(maintenant - (JOURS_GARDES - 1) * 86400)
    faits = []
    for f in sorted(glob.glob(os.path.join(dossier, "*.jsonl"))):
        j = os.path.basename(f)[:10]
        if j >= aujourd:
            continue
        with open(f, "rb") as e, gzip.open(f + ".gz.tmp", "wb", compresslevel=6) as s:
            shutil.copyfileobj(e, s)
        os.replace(f + ".gz.tmp", f + ".gz")
        os.remove(f)
        faits.append(j)
    for f in glob.glob(os.path.join(dossier, "*.jsonl.gz")) + glob.glob(os.path.join(dossier, "resume-*.json")):
        j = re.search(r"(\d{4}-\d\d-\d\d)", os.path.basename(f))
        if j and j.group(1) < limite:
            os.remove(f)
    return faits


# ------------------------------------------------------------------------------------------------ résumé
def evictions(debut, fin, journal=JOURNAL_RCLONE):
    """Lignes « vfs cache: removed cache file » du journal de rclone entre debut et fin : [(t, fichier)]. Fin du journal seulement."""
    res = []
    try:
        with open(journal, "rb") as h:
            h.seek(0, 2)
            taille = h.tell()
            h.seek(max(0, taille - JOURNAL_MAX_LU))
            for b in h:
                if b"removed cache file" not in b:
                    continue
                l = b.decode("utf-8", "replace")
                m = re.match(r"(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)\s+\w+\s*:\s*(.*?): vfs cache: removed cache file as", l)
                if not m:
                    continue
                t = time.mktime(time.strptime(m.group(1), "%Y/%m/%d %H:%M:%S"))
                if debut <= t <= fin:
                    res.append((int(t), m.group(2)[:MAX_NOM]))
    except OSError:
        pass
    return res


def resume(debut, fin, dossier=DOSSIER, avec_journal=True, journal=JOURNAL_RCLONE):
    """Résumé des relevés entre debut et fin (epoch). Les 7 jours d'historique servent aux fichiers relus."""
    jours = []
    j0 = datetime.date.fromtimestamp(debut)
    j1 = datetime.date.fromtimestamp(fin)
    while j0 <= j1:
        jours.append(j0.isoformat())
        j0 += datetime.timedelta(days=1)
    lignes = [l for j in jours for l in lignes_jour(j, dossier) if debut <= l.get("t", 0) <= fin]
    total, heures, fichiers, tailles, qui, minutes, pairs_ = 0, {}, {}, {}, {}, {}, {}
    erreurs, remises, deborde, trous = 0, 0, 0, 0
    cache_min, cache_max, cache_fin = None, None, None
    precedent = None
    for l in lignes:
        if precedent is not None and l["t"] - precedent > 5 * 60:
            trous += 1
        precedent = l["t"]
        if l.get("err"):
            erreurs += 1
        if l.get("remis"):
            remises += 1
        if l.get("deborde"):
            deborde += 1
        d = l.get("d") or 0
        total += d
        h = time.strftime("%Y-%m-%d %H", time.localtime(l["t"]))
        heures[h] = heures.get(h, 0) + d
        for n, v in (l.get("f") or {}).items():
            fichiers[n] = fichiers.get(n, 0) + v
        tailles.update(l.get("taille") or {})
        for q, v in (l.get("a") or {}).items():
            qui[q] = qui.get(q, 0) + v
        for x in l.get("l") or []:
            minutes[x["qui"]] = minutes.get(x["qui"], 0) + 1
            for p in x.get("pairs") or []:
                pairs_.setdefault(x["qui"], set()).add(p)
        if l.get("cache"):
            c = l["cache"][0]
            cache_min = c if cache_min is None else min(cache_min, c)
            cache_max = c if cache_max is None else max(cache_max, c)
            cache_fin = l["cache"]
    # fichiers chassés du cache puis relus : (1) éviction notée par rclone, puis octets téléchargés après elle ; (2) sur 7 jours,
    # plus d'octets téléchargés que la taille du fichier (une partie a donc été retéléchargée)
    histo = []
    if avec_journal:
        for k in range(JOURS_GARDES):
            histo += lignes_jour(jour_de(fin - k * 86400), dossier)
        histo = [l for l in histo if l.get("t", 0) <= fin]
    relus = {}
    if avec_journal:
        ev = evictions(fin - JOURS_GARDES * 86400, fin, journal)
        derniere_ev = {}
        for te, n in ev:
            derniere_ev.setdefault(n, []).append(te)
        for l in histo:
            if not (debut <= l["t"] <= fin):
                continue
            for n, v in (l.get("f") or {}).items():
                ts = [te for te in derniere_ev.get(n, ()) if te < l["t"]]
                if ts:
                    r = relus.setdefault(n, {"octets": 0, "chasse": max(ts), "par": "journal"})
                    r["octets"] += v
                    r["chasse"] = max(r["chasse"], max(ts))
        cumul = {}
        for l in histo:
            for n, v in (l.get("f") or {}).items():
                cumul[n] = cumul.get(n, 0) + v
            for n, s in (l.get("taille") or {}).items():
                tailles.setdefault(n, s)
        for n, v in cumul.items():
            s = tailles.get(n)
            if s and v > s * 1.05 and n in fichiers and n not in relus:
                relus[n] = {"octets": min(fichiers[n], v - s), "chasse": None, "par": "taille"}
        n_ev = sum(1 for te, _ in ev if debut <= te <= fin)
    else:
        n_ev = None
    lect = sorted(qui.items(), key=lambda kv: (kv[0] == "non attribué", -kv[1]))
    return {
        "debut": int(debut), "fin": int(fin), "releves": len(lignes), "dernier": lignes[-1]["t"] if lignes else None,
        "octets": total, "par_heure": heures,
        "fichiers": [{"nom": n, "octets": v, "taille": tailles.get(n)} for n, v in sorted(fichiers.items(), key=lambda kv: -kv[1])[:15]],
        "lecteurs": [{"qui": q, "octets": v, "vu": minutes.get(q, 0), "pairs": sorted(pairs_.get(q, ()))} for q, v in lect]
                    + [{"qui": q, "octets": 0, "vu": m, "pairs": sorted(pairs_.get(q, ()))} for q, m in minutes.items() if q not in qui],
        "relus": [{"nom": n, **r} for n, r in sorted(relus.items(), key=lambda kv: -kv[1]["octets"])[:15]],
        "evictions": n_ev, "cache": {"min": cache_min, "max": cache_max, "fin": cache_fin},
        "erreurs_rc": erreurs, "rclone_relance": remises, "debordements": deborde, "trous": trous,
    }


def premier_lecteur(r):
    """Premier lecteur nommé (hors « non attribué ») : (étiquette, octets) ou (None, 0)."""
    for x in r.get("lecteurs") or []:
        if x["qui"] != "non attribué" and x["octets"] > 0:
            return x["qui"], x["octets"]
    return None, 0


def texte_resume(r, titre):
    h = lambda t: time.strftime("%d/%m %H:%M", time.localtime(t)) if t else "—"
    o = ["%s : %s téléchargés depuis AllDebrid (%d relevés, du %s au %s)" % (titre, go(r["octets"]), r["releves"], h(r["debut"]), h(r["fin"]))]
    if r["trous"] or r["erreurs_rc"] or r["rclone_relance"] or r["debordements"]:
        o.append("  attention : %d trou(s) de plus de 5 min, %d relevé(s) sans API rc, %d relance(s) de rclone, %d minute(s) de plus de 100 "
                 "transferts" % (r["trous"], r["erreurs_rc"], r["rclone_relance"], r["debordements"]))
    o.append("Par heure :")
    for k, v in sorted(r["par_heure"].items()):
        if v:
            o.append("  %s h  %10s  %s" % (k[-13:], go(v), "#" * min(60, int(v / 1e9))))
    o.append("Lecteurs :")
    for x in r["lecteurs"][:12]:
        o.append("  %10s  %s%s%s" % (go(x["octets"]), x["qui"][:120], ("  (vu à %d relevés)" % x["vu"]) if x["vu"] else "", ("  depuis " + ", ".join(x["pairs"])) if x["pairs"] else ""))
    o.append("Fichiers les plus lus :")
    for x in r["fichiers"][:10]:
        o.append("  %10s  %s%s" % (go(x["octets"]), x["nom"][:110], (" (taille %s)" % go(x["taille"])) if x.get("taille") else ""))
    if r["evictions"] is not None:
        o.append("Cache : %s fichier(s) chassé(s) du cache sur la période ; %d relu(s) ensuite :" % (r["evictions"], len(r["relus"])))
        for x in r["relus"][:10]:
            o.append("  %10s retéléchargés  %s%s" % (go(x["octets"]), x["nom"][:100],
                                                     (" (chassé %s)" % h(x["chasse"])) if x.get("chasse") else " (au-delà de sa taille sur 7 j)"))
    c = r["cache"]
    if c["fin"]:
        o.append("Cache disque : %s pour %d fichiers (de %s à %s sur la période)" % (go(c["fin"][0]), c["fin"][1], go(c["min"]), go(c["max"])))
    return "\n".join(o)


# ------------------------------------------------------------------------------------------------ commandes
def texte_releve(ligne, etat_avant):
    h = time.strftime("%d/%m %H:%M:%S", time.localtime(ligne["t"]))
    o = ["Relevé AllDebrid du %s (rien d'écrit)" % h]
    if ligne.get("err"):
        o.append("  API rc : %s" % ligne["err"])
    else:
        o.append("  rclone : %s téléchargés depuis son démarrage%s ; débit instantané %s/s" % (
            go(ligne["o"]), "" if ligne.get("d") is None else " ; %s depuis le relevé enregistré précédent" % go(ligne["d"]), go(ligne.get("vit", 0))))
        if ligne.get("cache"):
            o.append("  cache VFS : %s pour %d fichiers" % (go(ligne["cache"][0]), ligne["cache"][1]))
        for n, b, s in ligne.get("en") or []:
            o.append("  en cours : %s sur %s  %s" % (go(b), go(s) if s else "?", n[:100]))
    if not ligne.get("l"):
        o.append("  aucun processus n'a de fichier du débrideur ouvert")
    for x in ligne.get("l") or []:
        o.append("  lecteur : %s, pid %d%s" % (x["qui"], x["pid"], (", connecté à " + ", ".join(x["pairs"])) if x.get("pairs") else ""))
        for rel, pos in x["f"][:5]:
            o.append("      %s%s" % (rel[:110], (" (position %s)" % go(pos)) if pos else ""))
    for q, v in (ligne.get("a") or {}).items():
        o.append("  attribué : %s -> %s" % (q, go(v)))
    return "\n".join(o)


def appliquer(maintenant=None, dossier=DOSSIER):
    maintenant = int(maintenant or time.time())
    os.makedirs(dossier, mode=0o755, exist_ok=True)
    verrou = open(os.path.join(dossier, ".verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                   # un relevé tourne déjà
    etat_f = os.path.join(dossier, "etat.json")
    etat = lire_json(etat_f) or {}
    ligne, nouvel = releve(maintenant, etat)
    jour = jour_de(maintenant)
    f = fichier_jour(jour, dossier)
    try:
        trop = os.path.getsize(f) > PLAFOND_JOUR
    except OSError:
        trop = False
    with open(f, "a", encoding="utf-8") as h:
        h.write(json.dumps(courte(ligne) if trop else ligne, ensure_ascii=False, separators=(",", ":")) + "\n")
    ancien = etat.get("jour")
    if ancien and ancien != jour:                  # nouveau jour : compacter, résumer la veille, oublier au-delà de 7 jours
        compacter(maintenant, dossier)
        try:
            d0 = time.mktime(time.strptime(ancien, "%Y-%m-%d"))
            r = resume(d0, d0 + 86400 - 1, dossier)
            ecrire_atomique(os.path.join(dossier, "resume-%s.json" % ancien), json.dumps(r, ensure_ascii=False, indent=1))
        except (ValueError, OSError) as e:
            print("résumé de la veille non écrit : %s" % type(e).__name__, file=sys.stderr)
    ecrire_atomique(etat_f, json.dumps(nouvel, ensure_ascii=False, separators=(",", ":")))
    return 0


def retour(dossier=DOSSIER):
    if os.path.isdir(dossier):
        shutil.rmtree(dossier)
        print("supprimé : %s" % dossier)
    else:
        print("rien à supprimer (%s absent)" % dossier)
    print("Unités (à la main) : systemctl disable --now media-debrid-releve.timer ; rm /etc/systemd/system/media-debrid-releve.{service,timer} ; "
          "systemctl daemon-reload")
    return 0


def main(a):
    if a[:1] == ["--simuler"]:
        etat = lire_json(os.path.join(DOSSIER, "etat.json")) or {}
        ligne, _ = releve(int(time.time()), etat)
        print(texte_releve(ligne, etat))
        print("\nLigne JSONL qui serait écrite (%d octets) :" % len(json.dumps(ligne, ensure_ascii=False, separators=(",", ":"))))
        print(json.dumps(ligne, ensure_ascii=False, separators=(",", ":"))[:1500])
        return 0
    if a[:1] == ["--appliquer"]:
        return appliquer()
    if a[:1] == ["--resume"]:
        jour = a[a.index("--jour") + 1] if "--jour" in a else jour_de(time.time())
        try:
            d0 = time.mktime(time.strptime(jour, "%Y-%m-%d"))
        except ValueError:
            print("--jour attend AAAA-MM-JJ", file=sys.stderr)
            return 2
        fin = min(d0 + 86400 - 1, time.time())
        r = resume(d0, fin)
        print(json.dumps(r, ensure_ascii=False, indent=1) if "--json" in a else texte_resume(r, "Journée du %s" % jour))
        return 0
    if a[:1] == ["--retour"]:
        return retour()
    print(__doc__.split("Usage :")[1].split("Variables")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
