#!/usr/bin/env python3
"""Ménage hebdomadaire du disque système de la station (menage-systeme-20261228, 28/12/2026).

Reprend, en automatique et en LISTE BLANCHE STRICTE, le ménage fait à la main le 28/12 au matin (15 Go libérés).

usage : menage-systeme.py --simuler              liste ce qui serait fait et le gain estimé ; n'écrit et n'efface RIEN
        menage-systeme.py --appliquer            fait le ménage ; journal ligne à ligne ; résumé /var/lib/media-menage/derniers.json
        menage-systeme.py --retour [--simuler]   recrée les worktrees retirés au dernier passage (branche recréée sur le commit noté
                                                 avant le retrait) ; --passage ID pour un passage plus ancien (voir retraits.jsonl)

Ce que le script touche, et rien d'autre :
  (a) les worktrees directs de /srv/media-stack/.claude/worktrees dont la branche est fusionnée dans main (git merge-base --is-ancestor),
      propres (git status --porcelain vide, et aucun fichier ignoré hors __pycache__/*.pyc : il serait perdu sans retour), sans aucun
      fichier ni dossier modifié depuis 48 h, non verrouillés, et qu'aucun processus n'utilise (cwd, racine, exécutable, fichier ouvert
      ou projeté en mémoire, lus dans /proc). Retrait par « git worktree remove » puis « git branch -d » (jamais --force ni -D) ;
      branche, commit et chemin sont notés AVANT le retrait (retraits.jsonl) ;
  (b) les fichiers de plus de 7 jours du cache pip de root (~/.cache/pip), le cache apt (« apt-get clean », si apt/dpkg ne tourne pas),
      et, dans ~/.cache/ms-playwright, les anciennes versions de navigateur seulement : jamais la dernière de chaque navigateur, jamais
      une version encore demandée par une installation de Playwright présente (liens .links -> browsers.json), jamais une version dont un
      fichier a moins de 7 jours ou est ouvert ;
  (c) le vacuum du journal persistant à 7 jours (journalctl --directory=/var/log/journal --vacuum-time=7d), si ce journal existe ;
  (d) « docker builder prune --filter until=168h -f » (cache de construction seulement), sortie lue et journalisée.

Interdits absolus (vérifiés sur le chemin réel avant chaque effacement) : /var/lib/autre-service/sauvegardes, images et volumes Docker
(/var/lib/docker, /var/lib/containerd), le dossier personnel de root hors de son cache (tout sauf ~/.cache : dossiers de travail des outils
et des agents compris), /home/parent, tout dossier Téléchargements, /srv/media* (sauf (a), par git), /mnt, /opt/autre-service, /etc.

Irréversible (dit aussi par --retour) : les caches (pip, apt, navigateurs Playwright : ils se retéléchargent), les archives du journal
de plus de 7 jours, le cache de construction Docker (il se reconstruit au prochain build).

Codes de retour : 0 bon (même avec des éléments refusés par une garde), 1 au moins une commande a échoué, 2 usage ou passage déjà en cours.
Variables d'essai (absentes en service) : MENAGE_DEPOT, MENAGE_WORKTREES, MENAGE_PROC, MENAGE_ETAT, MENAGE_HOME, MENAGE_JOURNAL,
MENAGE_APT_CACHE, MENAGE_REF."""
import datetime, fcntl, json, os, re, shutil, subprocess, sys, time

DEPOT = os.environ.get("MENAGE_DEPOT", "/srv/media-stack")
WORKTREES = os.environ.get("MENAGE_WORKTREES", os.path.join(DEPOT, ".claude", "worktrees"))
REF = os.environ.get("MENAGE_REF", "main")
PROC = os.environ.get("MENAGE_PROC", "/proc")
ETAT = os.environ.get("MENAGE_ETAT", "/var/lib/media-menage")
HOME = os.environ.get("MENAGE_HOME", "/root")
JOURNAL = os.environ.get("MENAGE_JOURNAL", "/var/log/journal")
APT_CACHE = os.environ.get("MENAGE_APT_CACHE", "/var/cache/apt")
PIP = os.path.join(HOME, ".cache", "pip")
PLAYWRIGHT = os.path.join(HOME, ".cache", "ms-playwright")

JOUR = 86400
AGE_WORKTREE_S = 48 * 3600
AGE_CACHE_S = 7 * JOUR
INTERDITS = ("/var/lib/autre-service/sauvegardes", "/var/lib/docker", "/var/lib/containerd", "/home/parent",
             "/mnt", "/opt/autre-service", "/etc")
INTERDITS_MOTIF = re.compile(r"^/srv/media|/(Téléchargements|Downloads)(/|$)")
APT_PROCESSUS = {"apt", "apt-get", "aptitude", "dpkg", "unattended-upgr", "unattended-upgrade"}
IGNORES_PERMIS = re.compile(r"(^|/)__pycache__(/|$)|\.pyc$")

MAINTENANT = time.time()
ERREURS = []


# ------------------------------------------------------------------------------------------------ outils
def taille_fr(o):
    o = float(o or 0)
    for unite, f in (("To", 1e12), ("Go", 1e9), ("Mo", 1e6), ("ko", 1e3)):
        if o >= f:
            return ("%.1f %s" % (o / f, unite)).replace(".", ",")
    return "%d o" % o


def dire(texte):
    print(texte, flush=True)


def lancer(cmd, cwd=None, delai=600):
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "%s : %s" % (type(e).__name__, e)


def git(*a, delai=120):
    return lancer(["git", "-C", DEPOT] + list(a), delai=delai)


def interdit(chemin):
    """Vrai si le chemin RÉEL tombe dans une zone interdite (le chemin lui-même, un parent ou un enfant d'une zone interdite)."""
    reel = os.path.realpath(chemin)
    for z in INTERDITS + ("/srv/media",):   # /srv/media* : aussi tout parent de /srv/media (ex. /srv)
        if reel == z or reel.startswith(z + "/") or z.startswith(reel.rstrip("/") + "/") or reel == "/":
            return True
    # dossier personnel de root : seul son cache (~/.cache : pip, navigateurs Playwright) peut être touché ; tout le reste (dossiers de travail
    # des outils et des agents, réglages…) est interdit, sans nommer ces dossiers un par un
    h = os.path.realpath(HOME)
    if reel == h or (reel.startswith(h + "/") and reel != h + "/.cache" and not reel.startswith(h + "/.cache/")):
        return True
    return bool(INTERDITS_MOTIF.search(reel))


def sous(chemin, racine):
    c, r = os.path.realpath(chemin), os.path.realpath(racine)
    return c == r or c.startswith(r.rstrip("/") + "/")


def occupation(chemin):
    """Octets réellement occupés (blocs), sans suivre les liens, chaque inode compté une fois."""
    total, vus = 0, set()
    try:
        st = os.lstat(chemin)
    except OSError:
        return 0
    if not os.path.isdir(chemin) or os.path.islink(chemin):
        return st.st_blocks * 512
    for base, dossiers, fichiers in os.walk(chemin, followlinks=False):
        for n in dossiers + fichiers:
            try:
                s = os.lstat(os.path.join(base, n))
            except OSError:
                continue
            if (s.st_dev, s.st_ino) not in vus:
                vus.add((s.st_dev, s.st_ino))
                total += s.st_blocks * 512
    return total + st.st_blocks * 512


def plus_recent(chemin):
    """Instant de la dernière modification (mtime) d'un fichier ou dossier de l'arbre, sans suivre les liens."""
    try:
        st = os.lstat(chemin)
    except OSError:
        return MAINTENANT
    m = st.st_mtime
    for base, dossiers, fichiers in os.walk(chemin, followlinks=False):
        for n in dossiers + fichiers:
            try:
                s = os.lstat(os.path.join(base, n))
                m = max(m, s.st_mtime)
            except OSError:
                pass
    return m


def chemins_utilises():
    """Chemins tenus par un processus : cwd, racine (si autre que /), exécutable, fichiers ouverts, fichiers projetés en mémoire."""
    pris = {}
    try:
        pids = [p for p in os.listdir(PROC) if p.isdigit()]
    except OSError:
        return None
    for pid in pids:
        d = os.path.join(PROC, pid)
        liens = [os.path.join(d, x) for x in ("cwd", "root", "exe")]
        try:
            liens += [os.path.join(d, "fd", f) for f in os.listdir(os.path.join(d, "fd"))]
        except OSError:
            pass
        for l in liens:
            try:
                cible = os.readlink(l)
            except OSError:
                continue
            cible = cible[:-len(" (deleted)")] if cible.endswith(" (deleted)") else cible
            if cible.startswith("/") and not (l.endswith("/root") and cible == "/"):
                pris.setdefault(cible, pid)
        try:
            with open(os.path.join(d, "maps"), encoding="utf-8", errors="replace") as f:
                for ligne in f:
                    p = ligne.split(None, 5)
                    if len(p) == 6 and p[5].startswith("/"):
                        pris.setdefault(p[5].strip().replace(" (deleted)", ""), pid)
        except OSError:
            pass
    return pris


def utilise_par(chemin, pris):
    """PID d'un processus qui tient un chemin sous `chemin` (None si personne ; « ? » si /proc est illisible : prudence)."""
    if pris is None:
        return "?"
    r = os.path.realpath(chemin).rstrip("/")
    for c, pid in pris.items():
        if c == r or c.startswith(r + "/"):
            return pid
    return None


def comms():
    """Noms des processus (comm) ; le démon d'attente d'unattended-upgrades (unattended-upgrade-shutdown, toujours présent,
    même comm tronqué « unattended-upgr ») n'est pas compté : il ne tient pas le cache apt."""
    noms = set()
    try:
        for pid in os.listdir(PROC):
            if pid.isdigit():
                try:
                    with open(os.path.join(PROC, pid, "comm"), encoding="utf-8", errors="replace") as f:
                        nom = f.read().strip()
                    if nom == "unattended-upgr":
                        with open(os.path.join(PROC, pid, "cmdline"), "rb") as f:
                            if b"unattended-upgrade-shutdown" in f.read():
                                continue
                    noms.add(nom)
                except OSError:
                    pass
    except OSError:
        return None
    return noms


# ------------------------------------------------------------------------------------------------ (a) worktrees
def worktrees():
    code, sortie = git("worktree", "list", "--porcelain")
    if code:
        raise RuntimeError("git worktree list : " + sortie.strip()[:200])
    liste, cur = [], {}
    for l in sortie.splitlines() + [""]:
        if not l.strip():
            if cur:
                liste.append(cur)
            cur = {}
            continue
        cle, _, val = l.partition(" ")
        cur[cle] = val if val else True
    return liste


def examiner_worktree(w, pris):
    """(candidat ?, raison, détail) pour un worktree de `git worktree list --porcelain`."""
    chemin = w.get("worktree", "")
    if os.path.dirname(os.path.realpath(chemin)) != os.path.realpath(WORKTREES):
        return False, "hors du dossier des worktrees", {}
    if w.get("locked"):
        return False, "verrouillé (git worktree lock)", {}
    if w.get("prunable"):
        return False, "dossier absent (prunable) : rien à libérer", {}
    if w.get("bare") or w.get("detached") or not str(w.get("branch", "")).startswith("refs/heads/"):
        return False, "pas sur une branche", {}
    branche = w["branch"][len("refs/heads/"):]
    if not os.path.isdir(chemin):
        return False, "dossier absent", {}
    recent = plus_recent(chemin)
    if MAINTENANT - recent < AGE_WORKTREE_S:
        return False, "modifié il y a %d h (moins de 48 h)" % ((MAINTENANT - recent) // 3600), {}
    code, commit = git("rev-parse", "--verify", "-q", "refs/heads/" + branche)
    if code:
        return False, "branche introuvable", {}
    commit = commit.strip()
    code, _ = git("merge-base", "--is-ancestor", commit, REF)
    if code == 1:
        return False, "branche non fusionnée dans %s" % REF, {}
    if code:
        return False, "merge-base en échec (%d)" % code, {}
    code, st = lancer(["git", "-C", chemin, "status", "--porcelain", "--ignored"], delai=120)
    if code:
        return False, "git status en échec", {}
    sales = [l for l in st.splitlines() if l and not l.startswith("!! ")]
    if sales:
        return False, "pas propre (%d modification(s))" % len(sales), {}
    ignores = [l[3:] for l in st.splitlines() if l.startswith("!! ") and not IGNORES_PERMIS.search(l[3:].rstrip("/"))]
    if ignores:
        return False, "fichiers ignorés par git qui seraient perdus (%s)" % ", ".join(ignores[:3]), {}
    pid = utilise_par(chemin, pris)
    if pid:
        return False, "utilisé par le processus %s" % pid, {}
    return True, "fusionnée, propre, inchangée depuis %d j" % ((MAINTENANT - recent) // JOUR), {
        "chemin": chemin, "branche": branche, "commit": commit, "octets": occupation(chemin)}


def menage_worktrees(appliquer, passage, elements):
    pris = chemins_utilises()
    for w in worktrees():
        if os.path.dirname(os.path.realpath(w.get("worktree", ""))) != os.path.realpath(WORKTREES):
            continue
        nom = os.path.basename(w.get("worktree", ""))
        ok, raison, d = examiner_worktree(w, pris)
        if not ok:
            dire("garde    worktree %-40s %s" % (nom, raison))
            elements.append({"type": "worktree", "cible": nom, "action": "garde", "raison": raison, "octets": 0})
            continue
        e = {"type": "worktree", "cible": nom, "chemin": d["chemin"], "branche": d["branche"], "commit": d["commit"], "raison": raison}
        if not appliquer:
            dire("retirait worktree %-40s %s, branche %s @ %s : %s" % (nom, taille_fr(d["octets"]), d["branche"], d["commit"][:10], raison))
            elements.append(dict(e, action="simule", octets=d["octets"]))
            continue
        # dernière vérification juste avant le retrait : un processus a pu y entrer depuis le relevé
        pid = utilise_par(d["chemin"], chemins_utilises())
        if pid:
            dire("garde    worktree %-40s utilisé par le processus %s" % (nom, pid))
            elements.append(dict(e, action="garde", raison="utilisé par le processus %s" % pid, octets=0))
            continue
        noter_retrait(passage, d)
        code, sortie = git("worktree", "remove", d["chemin"])
        if code:
            dire("ÉCHEC    worktree %-40s git worktree remove : %s" % (nom, sortie.strip()[:200]))
            ERREURS.append("worktree %s : %s" % (nom, sortie.strip()[:200]))
            elements.append(dict(e, action="echec", octets=0, sortie=sortie.strip()[:400]))
            continue
        code, sortie_b = git("branch", "-d", d["branche"])
        if code:
            ERREURS.append("branche %s : %s" % (d["branche"], sortie_b.strip()[:200]))
        dire("retiré   worktree %-40s %s libérés, branche %s %s (commit %s)" % (
            nom, taille_fr(d["octets"]), d["branche"], "supprimée" if not code else "GARDÉE (git branch -d : %s)" % sortie_b.strip()[:120],
            d["commit"][:10]))
        elements.append(dict(e, action="retire", octets=d["octets"], branche_supprimee=not code))


def noter_retrait(passage, d):
    os.makedirs(ETAT, exist_ok=True)
    with open(os.path.join(ETAT, "retraits.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"passage": passage, "quand": int(time.time()), "chemin": d["chemin"], "branche": d["branche"],
                            "commit": d["commit"]}, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


# ------------------------------------------------------------------------------------------------ (b) caches
def effacer_vieux_fichiers(racine, appliquer, pris):
    """Fichiers de plus de 7 jours sous `racine`, puis dossiers devenus vides (jamais la racine). Rend (octets, nombre, refus)."""
    octets = nombre = 0
    if not os.path.isdir(racine) or os.path.islink(racine):
        return 0, 0, "absent"
    if interdit(racine):
        return 0, 0, "zone interdite (%s)" % os.path.realpath(racine)
    reel = os.path.realpath(racine).rstrip("/") + "/"
    pris = None if pris is None else {c: pid for c, pid in pris.items() if c.startswith(reel)}   # seuls comptent les chemins du cache
    for base, dossiers, fichiers in os.walk(racine, topdown=False, followlinks=False):
        for n in fichiers:
            p = os.path.join(base, n)
            try:
                s = os.lstat(p)
            except OSError:
                continue
            if MAINTENANT - s.st_mtime < AGE_CACHE_S or utilise_par(p, pris) or not sous(p, racine) or interdit(p):
                continue
            if appliquer:
                try:
                    os.unlink(p)
                except OSError as e:
                    ERREURS.append("%s : %s" % (p, e))
                    continue
            octets += s.st_blocks * 512
            nombre += 1
        if appliquer and base != racine:
            for n in dossiers:
                p = os.path.join(base, n)
                try:
                    if not os.path.islink(p) and not os.listdir(p):
                        os.rmdir(p)
                except OSError:
                    pass
    if appliquer:   # dossiers de premier niveau devenus vides
        for n in os.listdir(racine):
            p = os.path.join(racine, n)
            try:
                if os.path.isdir(p) and not os.path.islink(p) and not os.listdir(p):
                    os.rmdir(p)
            except OSError:
                pass
    return octets, nombre, None


def menage_pip(appliquer, elements):
    o, n, refus = effacer_vieux_fichiers(PIP, appliquer, chemins_utilises())
    if refus:
        dire("garde    cache pip %s : %s" % (PIP, refus))
        elements.append({"type": "pip", "cible": PIP, "action": "garde", "raison": refus, "octets": 0})
        return
    dire("%s cache pip %s : %d fichier(s) de plus de 7 jours, %s" % ("vidé    " if appliquer else "viderait", PIP, n, taille_fr(o)))
    elements.append({"type": "pip", "cible": PIP, "action": "vide" if appliquer else "simule", "fichiers": n, "octets": o})


def menage_apt(appliquer, elements):
    if not os.path.isdir(APT_CACHE):
        return
    if interdit(APT_CACHE):
        elements.append({"type": "apt", "cible": APT_CACHE, "action": "garde", "raison": "zone interdite", "octets": 0})
        return
    noms = comms()
    occupe = sorted((noms or set()) & APT_PROCESSUS) if noms is not None else ["/proc illisible"]
    if occupe:
        dire("garde    cache apt : apt ou dpkg en cours (%s)" % ", ".join(occupe))
        elements.append({"type": "apt", "cible": APT_CACHE, "action": "garde", "raison": "apt ou dpkg en cours", "octets": 0})
        return
    # ce que « apt-get clean » efface : archives/*.deb, archives/partial/*, *.bin
    avant = sum(occupation(os.path.join(APT_CACHE, "archives", f)) for f in _lister(os.path.join(APT_CACHE, "archives")) if f.endswith(".deb"))
    avant += sum(occupation(os.path.join(APT_CACHE, "archives", "partial", f)) for f in _lister(os.path.join(APT_CACHE, "archives", "partial")))
    avant += sum(occupation(os.path.join(APT_CACHE, f)) for f in _lister(APT_CACHE) if f.endswith(".bin"))
    if not appliquer:
        dire("viderait cache apt (apt-get clean) : %s" % taille_fr(avant))
        elements.append({"type": "apt", "cible": APT_CACHE, "action": "simule", "octets": avant})
        return
    total_avant = occupation(APT_CACHE)
    code, sortie = lancer(["apt-get", "clean"], delai=300)
    if code:
        dire("ÉCHEC    cache apt : apt-get clean : %s" % sortie.strip()[:200])
        ERREURS.append("apt-get clean : " + sortie.strip()[:200])
        elements.append({"type": "apt", "cible": APT_CACHE, "action": "echec", "octets": 0, "sortie": sortie.strip()[:400]})
        return
    libere = max(0, total_avant - occupation(APT_CACHE))
    dire("vidé     cache apt (apt-get clean) : %s libérés" % taille_fr(libere))
    elements.append({"type": "apt", "cible": APT_CACHE, "action": "vide", "octets": libere})


def _lister(d):
    try:
        return os.listdir(d)
    except OSError:
        return []


def playwright_demandes():
    """{dossier de navigateur} demandés par une installation de Playwright encore présente (.links -> browsers.json)."""
    voulus, inconnus = set(), 0
    liens = os.path.join(PLAYWRIGHT, ".links")
    for n in _lister(liens):
        try:
            with open(os.path.join(liens, n), encoding="utf-8") as f:
                paquet = f.read().strip()
            with open(os.path.join(paquet, "browsers.json"), encoding="utf-8") as f:
                for b in json.load(f).get("browsers", []):
                    voulus.add("%s-%s" % (str(b["name"]).replace("-", "_"), b["revision"]))
        except FileNotFoundError:
            continue   # installation disparue : elle ne retient plus rien (comme le ramasse-miettes de Playwright)
        except (OSError, ValueError, KeyError, TypeError):
            inconnus += 1
    return voulus, inconnus


def menage_playwright(appliquer, elements):
    if not os.path.isdir(PLAYWRIGHT) or os.path.islink(PLAYWRIGHT):
        return
    if interdit(PLAYWRIGHT):
        elements.append({"type": "playwright", "cible": PLAYWRIGHT, "action": "garde", "raison": "zone interdite", "octets": 0})
        return
    familles = {}
    for n in _lister(PLAYWRIGHT):
        m = re.match(r"^([a-z][a-z0-9_]*)-(\d+)$", n)
        if m and os.path.isdir(os.path.join(PLAYWRIGHT, n)) and not os.path.islink(os.path.join(PLAYWRIGHT, n)):
            familles.setdefault(m.group(1), []).append((int(m.group(2)), n))
    voulus, inconnus = playwright_demandes()
    pris = chemins_utilises()
    for fam, versions in sorted(familles.items()):
        versions.sort()
        derniere = versions[-1][1]
        for _, n in versions[:-1]:
            p = os.path.join(PLAYWRIGHT, n)
            raison = None
            if inconnus:
                raison = "un lien .links est illisible : prudence"
            elif n in voulus:
                raison = "encore demandée par une installation de Playwright (.links)"
            elif MAINTENANT - plus_recent(p) < AGE_CACHE_S:
                raison = "un fichier a moins de 7 jours"
            elif utilise_par(p, pris):
                raison = "utilisée par le processus %s" % utilise_par(p, pris)
            elif interdit(p) or not sous(p, PLAYWRIGHT):
                raison = "zone interdite"
            if raison:
                dire("garde    playwright %-28s %s (dernière : %s)" % (n, raison, derniere))
                elements.append({"type": "playwright", "cible": n, "action": "garde", "raison": raison, "octets": 0})
                continue
            o = occupation(p)
            if appliquer:
                try:
                    shutil.rmtree(p)
                except OSError as e:
                    ERREURS.append("%s : %s" % (p, e))
                    dire("ÉCHEC    playwright %-28s %s" % (n, e))
                    elements.append({"type": "playwright", "cible": n, "action": "echec", "octets": 0})
                    continue
            dire("%s playwright %-28s %s (dernière gardée : %s)" % ("effacé  " if appliquer else "effacerait", n, taille_fr(o), derniere))
            elements.append({"type": "playwright", "cible": n, "action": "efface" if appliquer else "simule", "octets": o})


# ------------------------------------------------------------------------------------------------ (c) journal persistant
def menage_journal(appliquer, elements):
    fichiers = []
    for base, _, noms in os.walk(JOURNAL) if os.path.isdir(JOURNAL) else ():
        fichiers += [os.path.join(base, n) for n in noms if n.endswith((".journal", ".journal~"))]
    if not fichiers:
        dire("garde    journal persistant : absent (%s)" % JOURNAL)
        elements.append({"type": "journal", "cible": JOURNAL, "action": "garde", "raison": "pas de journal persistant", "octets": 0})
        return
    if interdit(JOURNAL):
        elements.append({"type": "journal", "cible": JOURNAL, "action": "garde", "raison": "zone interdite", "octets": 0})
        return
    if not appliquer:
        # estimation : archives (nom avec « @ ») dont la dernière écriture a plus de 7 jours
        o = sum(occupation(f) for f in fichiers if "@" in os.path.basename(f) and MAINTENANT - os.lstat(f).st_mtime > AGE_CACHE_S)
        dire("viderait journal persistant %s (vacuum 7 jours) : environ %s" % (JOURNAL, taille_fr(o)))
        elements.append({"type": "journal", "cible": JOURNAL, "action": "simule", "octets": o})
        return
    avant = occupation(JOURNAL)
    code, sortie = lancer(["journalctl", "--directory=" + JOURNAL, "--vacuum-time=7d"], delai=600)
    if code:
        dire("ÉCHEC    journal persistant : %s" % sortie.strip()[:200])
        ERREURS.append("journalctl --vacuum-time : " + sortie.strip()[:200])
        elements.append({"type": "journal", "cible": JOURNAL, "action": "echec", "octets": 0, "sortie": sortie.strip()[:400]})
        return
    libere = max(0, avant - occupation(JOURNAL))
    dire("vidé     journal persistant %s (vacuum 7 jours) : %s libérés" % (JOURNAL, taille_fr(libere)))
    elements.append({"type": "journal", "cible": JOURNAL, "action": "vide", "octets": libere, "sortie": sortie.strip()[-300:]})


# ------------------------------------------------------------------------------------------------ (d) cache de construction Docker
UNITES = {"": 1, "b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "tib": 1024 ** 4}


def octets_docker(texte):
    m = re.match(r"^\s*([\d.]+)\s*([kKmMgGtT]?i?[bB]?)\s*$", texte or "")
    if not m:
        return None
    return int(float(m.group(1)) * UNITES.get(m.group(2).lower(), 1))


def menage_docker(appliquer, elements):
    if not shutil.which("docker"):
        dire("garde    cache de construction Docker : docker absent")
        elements.append({"type": "docker", "cible": "build cache", "action": "garde", "raison": "docker absent", "octets": 0})
        return
    if not appliquer:
        code, sortie = lancer(["docker", "system", "df", "--format", "{{json .}}"], delai=120)
        bc = {}
        for l in sortie.splitlines() if not code else ():
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if d.get("Type") == "Build Cache":
                bc = d
        recup = octets_docker(re.sub(r"\s*\(.*\)$", "", bc.get("Reclaimable", ""))) if bc else None
        taille = octets_docker(bc.get("Size", ""))
        dire("lancerait docker builder prune --filter until=168h -f : cache de construction %s, dont récupérable au plus %s%s" % (
            taille_fr(taille) if taille is not None else "?", taille_fr(recup) if recup is not None else "?",
            "" if recup else " (rien à gagner selon docker system df)"))
        elements.append({"type": "docker", "cible": "build cache", "action": "simule", "octets": recup or 0,
                         "taille_cache": bc.get("Size", "?")})
        return
    code, sortie = lancer(["docker", "builder", "prune", "--filter", "until=168h", "-f"], delai=1800)
    m = re.search(r"Total(?: reclaimed space)?:\s*(\S+)", sortie)
    libere = octets_docker(m.group(1)) if m else None
    if code:
        dire("ÉCHEC    cache de construction Docker : %s" % sortie.strip()[:200])
        ERREURS.append("docker builder prune : " + sortie.strip()[:200])
        elements.append({"type": "docker", "cible": "build cache", "action": "echec", "octets": 0, "sortie": sortie.strip()[-400:]})
        return
    if libere is None:
        dire("vidé     cache de construction Docker : sortie sans total lisible (%s)" % sortie.strip()[-160:])
    else:
        dire("vidé     cache de construction Docker (plus de 7 jours) : %s libérés" % taille_fr(libere))
    elements.append({"type": "docker", "cible": "build cache", "action": "vide", "octets": libere or 0, "sortie": sortie.strip()[-300:]})


# ------------------------------------------------------------------------------------------------ passage complet
def ecrire_atomique(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(tmp, chemin)


def libre_systeme():
    try:
        s = os.statvfs("/")
        return s.f_bavail * s.f_frsize
    except OSError:
        return None


def passage(appliquer):
    ident = datetime.datetime.fromtimestamp(MAINTENANT).strftime("%Y%m%d-%H%M%S")
    dire("Ménage système %s (%s) — liste blanche : worktrees fusionnés, caches pip / apt / Playwright, journal persistant, cache de construction Docker"
         % (ident, "APPLIQUER" if appliquer else "simulation : rien n'est effacé"))
    libre_avant = libre_systeme()
    elements = []
    for nom, f in (("worktrees", lambda: menage_worktrees(appliquer, ident, elements)), ("pip", lambda: menage_pip(appliquer, elements)),
                   ("apt", lambda: menage_apt(appliquer, elements)), ("playwright", lambda: menage_playwright(appliquer, elements)),
                   ("journal", lambda: menage_journal(appliquer, elements)), ("docker", lambda: menage_docker(appliquer, elements))):
        try:
            f()
        except Exception as e:   # une étape qui plante n'arrête pas les autres
            dire("ÉCHEC    étape %s : %s : %s" % (nom, type(e).__name__, e))
            ERREURS.append("étape %s : %s" % (nom, e))
    total = sum(e.get("octets", 0) for e in elements if e["action"] in ("retire", "vide", "efface", "simule"))
    par_type = {}
    for e in elements:
        if e["action"] in ("retire", "vide", "efface", "simule"):
            par_type[e["type"]] = par_type.get(e["type"], 0) + e.get("octets", 0)
    libre_apres = libre_systeme()
    dire("Total %s : %s (%s)" % ("libéré" if appliquer else "estimé", taille_fr(total),
                                 ", ".join("%s %s" % (k, taille_fr(v)) for k, v in sorted(par_type.items())) or "rien"))
    if libre_apres is not None:
        dire("Libre sur / : %s" % taille_fr(libre_apres))
    if ERREURS:
        dire("%d erreur(s) : %s" % (len(ERREURS), " ; ".join(ERREURS[:5])))
    if appliquer:
        resume = {"passage": ident, "quand": int(MAINTENANT), "fin": int(time.time()), "mode": "appliquer", "total_octets": total,
                  "par_type": par_type, "libre_avant": libre_avant, "libre_apres": libre_apres,
                  "retires": [e["cible"] for e in elements if e["type"] == "worktree" and e["action"] == "retire"],
                  "gardes": sum(1 for e in elements if e["action"] == "garde"), "erreurs": ERREURS, "elements": elements}
        ecrire_atomique(os.path.join(ETAT, "derniers.json"), json.dumps(resume, ensure_ascii=False, indent=1) + "\n")
    return 1 if ERREURS else 0


def retour(passage_voulu, simuler):
    f = os.path.join(ETAT, "retraits.jsonl")
    lignes = []
    try:
        with open(f, encoding="utf-8") as fh:
            for l in fh:
                try:
                    lignes.append(json.loads(l))
                except ValueError:
                    pass
    except FileNotFoundError:
        pass
    if not passage_voulu and lignes:
        passage_voulu = lignes[-1]["passage"]
    a_rendre = [l for l in lignes if l.get("passage") == passage_voulu]
    dire("Retour du ménage système, passage %s : %d worktree(s) à recréer%s" % (passage_voulu or "(aucun)", len(a_rendre),
                                                                              " (simulation)" if simuler else ""))
    codes = 0
    for l in a_rendre:
        chemin, branche, commit = l["chemin"], l["branche"], l["commit"]
        if os.path.dirname(os.path.realpath(chemin)) != os.path.realpath(WORKTREES):
            dire("refus    %s : hors du dossier des worktrees" % chemin)
            continue
        code, actuel = git("rev-parse", "--verify", "-q", "refs/heads/" + branche)
        actuel = actuel.strip() if not code else ""
        if actuel and actuel != commit:
            dire("refus    %s : la branche %s existe déjà sur un autre commit (%s), rien n'est changé" % (chemin, branche, actuel[:10]))
            continue
        if os.path.exists(chemin):
            dire("déjà là  %s" % chemin)
            continue
        if simuler:
            dire("recréerait %s : branche %s @ %s" % (chemin, branche, commit[:10]))
            continue
        if not actuel:
            c, s = git("branch", branche, commit)
            if c:
                dire("ÉCHEC    branche %s : %s" % (branche, s.strip()[:200]))
                codes = 1
                continue
        c, s = git("worktree", "add", chemin, branche)
        if c:
            dire("ÉCHEC    worktree %s : %s" % (chemin, s.strip()[:200]))
            codes = 1
            continue
        dire("recréé   %s : branche %s @ %s" % (chemin, branche, commit[:10]))
    dire("Irréversible : les caches pip et apt, les anciens navigateurs Playwright (se retéléchargent : pip install, apt, playwright install),"
         " les archives du journal de plus de 7 jours, le cache de construction Docker (se reconstruit au prochain build).")
    return codes


def main(argv):
    modes = {"--simuler", "--appliquer", "--retour"}
    vus = [a for a in argv if a in modes]
    passage_voulu = None
    if "--passage" in argv:
        i = argv.index("--passage")
        passage_voulu = argv[i + 1] if i + 1 < len(argv) else None
    inconnus = [a for a in argv if a not in modes and a != "--passage" and a != passage_voulu]
    if inconnus or not vus or ("--retour" not in vus and len(vus) != 1) or (passage_voulu is not None and "--retour" not in vus) \
            or ("--retour" in vus and "--appliquer" in vus):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    simuler = "--simuler" in vus
    if simuler and "--retour" not in vus:
        return passage(False)   # simulation : aucune écriture, pas de verrou
    os.makedirs(ETAT, exist_ok=True)
    verrou = open(os.path.join(ETAT, "verrou"), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("un passage du ménage est déjà en cours", file=sys.stderr)
        return 2
    if "--retour" in vus:
        return retour(passage_voulu, simuler)
    return passage(True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
