#!/usr/bin/env python3
"""auto-reparation.py (auto-reparation-20261226, lot M de l'audit du 26/12) : relance BORNÉE des conteneurs « unhealthy » d'une liste
blanche explicite (config/garde/auto-reparation.json), entre deux contrôles de nuit. Opt-in : mode « simulation » tant que jmorin n'écrit pas
« actif ».

  --simuler    lit l'état (docker inspect), dit ce qui serait fait ; n'écrit rien, ne relance rien, n'envoie rien
  --appliquer  passage réel (minuteur media-garde-reparation.timer, toutes les 3 min) ; relance seulement si config « mode » = « actif »
               (sinon : relances SIMULÉES, écrites au journal et dans actions.jsonl, limites comptées comme en vrai)
  --retour     met de côté l'état et le journal des actions (copie datée .retour-AAAAMMJJ-HHMMSS) ; rien d'autre
  Options (essais) : --config F, --etat DOSSIER, --pile DOSSIER, --hls DOSSIER, --vision F, --verrou-restauration F, --maintenant EPOCH,
                     --pause-ntfy S

Règles (décisions de jmorin et de l'audit, codées ici ; la configuration ne peut que les DURCIR) :
  - seuls les conteneurs de « conteneurs_autorises » sont relancés (défaut : trailers, porte, mobile-flux, homepage, ntfy) ;
    JAMAIS les *arr (radarr, sonarr, prowlarr, bazarr…), samba, decypharr, byparr ni stream, même inscrits dans la liste (alerte seulement :
    media-garde-canal) ;
  - « unhealthy » vu à N passages de suite (3 par défaut, 2 au minimum) ET depuis 10 min au moins ;
  - au plus 1 relance par conteneur et par heure, 3 par jour ; limite atteinte -> une notification, plus de relance ;
  - jamais pendant KODI-VERROU ni pendant une lecture (box, « Regarder ici » sur le téléphone) pour les conteneurs qui servent la lecture
    (mobile-flux, porte : la porte envoie les octets des lectures VLC / Infuse et des segments « Regarder ici ») ;
  - jamais media-porte pendant DEMANDES-VERROU (pose de la page en cours, correctif 28/12) ;
  - jamais pendant l'essai de restauration du mercredi (il contrôle que les conteneurs réels n'ont pas bougé) ;
  - chaque relance (ou simulation de relance), report ou refus est écrit au journal (<4>/<5>) et dans actions.jsonl ; chaque relance réelle
    est notifiée (pour media-ntfy : notification réessayée le temps que ntfy redémarre).
  - montage AllDebrid (FUSE de decypharr) : hors de ce lot (décision du coordinateur du 27/12), rien ici.

autonomie-locale-20261228, trois ajouts (mêmes gardes, mêmes plafonds, même journal ; relevé dans suites.json, lu par bilan-sante.py) :
  - « reprise_pile » : media-stack.service en échec (5 essais en un quart d'heure au démarrage, puis systemd abandonne : adresse DHCP ou pool
    arrivés trop tard), ou jamais lancé depuis plus de 15 min alors qu'il est activé (dépendance de montage en échec) : relancé quand
    media-attendre-prerequis.sh --simuler dit docker, l'adresse et le pool présents à 2 passages de suite. Arrêté exprès (systemctl stop) :
    jamais touché ;
  - « code_perime » : service encore lancé avec un code plus ancien que celui du dépôt (une pose écrit les fichiers, le redémarrage restait
    un geste de session). Signalé toujours ; redémarrage seulement pour REDEMARRABLES, 6 h après la dernière écriture, fichiers commités et
    sans erreur de syntaxe, aucune lecture ni verrou, une fois par jour au plus ;
  - unités éphémères (systemd-run) media-* / st-* : copiées dans ephemeres/ tant qu'elles existent ; perdues à un redémarrage = signalées 14 jours.
  Les deux premiers valent « simulation » par défaut, réglables à « actif » séparément dans la configuration.
Aucune requête réseau (ni indexeur, ni débrideur, ni box) : docker local, fichiers locaux, notification par lib_commun.py (ntfy local)."""
import argparse, datetime, fcntl, hashlib, json, os, re, shutil, subprocess, sys, time

PILE = "/srv/media-stack"
ETAT_DIR = "/var/lib/media-garde"
# reprise-20261227 : byparr et stream ajoutés (alerte seulement, décision du coordinateur) ; prowlarr nommé pour la lisibilité (\w*arr le couvre)
INTERDITS = re.compile(r"^media-(\w*arr|prowlarr|samba|decypharr|byparr|stream)$")
MIN_PASSAGES, MIN_DUREE_S = 2, 600                               # planchers codés
MAX_HEURE, MAX_JOUR = 1, 3                                       # plafonds codés
# reprise-20261227 : liste par défaut du lot (trailers, porte, mobile-flux, homepage, ntfy) ; stream et byparr retirés (interdits)
DEFAUT = {"mode": "simulation", "reprise_pile": "simulation", "code_perime": "simulation",
          "conteneurs_autorises": ["media-trailers", "media-porte", "media-mobile-flux", "media-homepage", "media-ntfy"],
          "conteneurs_lecture": ["media-mobile-flux", "media-porte"],
          "passages_malade": 3, "duree_malade_min": 10, "relances_par_heure": 1, "relances_par_jour": 3}
NTFY = "media-ntfy"
TROU_S = 900                                                     # reprise-20261227 : écart entre deux passages au-delà duquel on recompte
LECTURE_FRAICHE_S = 3 * 3600                                     # état de visionnage plus vieux : on ne sait plus (comme integrite-biblio.py)
HLS_ACTIF_S = 600                                                # dossier HLS de « Regarder ici » écrit depuis moins de 10 min = lecture


# autonomie-locale-20261228
PILE_UNITE = "media-stack.service"
PILE_DEMARRAGE_S = 900                                           # au-delà : jamais lancée depuis le démarrage = oubliée
CODE_REPOS_S = 6 * 3600                                          # fichiers inchangés depuis 6 h : la session qui pose a eu le temps
CODE = {"media-mobile-flux": "scripts/mobile", "media-trailers": "config/trailers/app", "media-porte": "config/porte/app",   # *.py seulement :
        "media-stream": "config/stream/app", "media-demandes": "config/demandes/app",                                          # le reste est relu
        "media-disques-veille.service": "scripts/disques-veille.py", "media-bilan-sante-page.service": "scripts/bilan-sante.py"}
COPIES = {"media-assistant.service": ("/usr/local/lib/media-assistant/media-assistant-relais.py", "scripts/media-assistant-relais.py"),
          "media-lingarr-relais.service": ("/usr/local/lib/media-lingarr-relais/media-lingarr-relais.py", "scripts/media-lingarr-relais.py")}
REDEMARRABLES = {"media-mobile-flux", "media-trailers", "media-bilan-sante-page.service"}
EPHEMERES = re.compile(r"^(media|st)-[\w.@-]+\.(timer|path)$")
EPHEMERES_VOULUES = {"media-tv-lg-programme.timer"}               # extinction de la télé demandée par la page : ne vaut que pour la soirée
EPHEMERE_GARDE_S = 14 * 86400


# ----------------------------------------------------------------------------------------------------------------- réglages
def charger_config(chemin):
    """Réglages fusionnés aux défauts, bornés : on ne peut que durcir les limites codées. Fichier absent ou illisible = défauts (simulation)."""
    c = json.loads(json.dumps(DEFAUT))
    try:
        lu = json.load(open(chemin, encoding="utf-8"))
    except (OSError, ValueError) as e:
        lu, c["_erreur"] = {}, "%s illisible (%s) : réglages par défaut, mode simulation" % (chemin, type(e).__name__)
    if not isinstance(lu, dict):
        lu, c["_erreur"] = {}, "%s : objet JSON attendu : réglages par défaut, mode simulation" % chemin
    for k, v in lu.items():
        if not k.startswith("_") and k in DEFAUT:
            c[k] = v
    for k in ("mode", "reprise_pile", "code_perime"):
        if c.get(k) != "actif":
            c[k] = "simulation"
    ent = lambda v, d: int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else d
    c["passages_malade"] = max(MIN_PASSAGES, ent(c.get("passages_malade"), 3))
    c["duree_malade_s"] = max(MIN_DUREE_S, ent(c.get("duree_malade_min"), 10) * 60)
    c["relances_par_heure"] = max(0, min(MAX_HEURE, ent(c.get("relances_par_heure"), MAX_HEURE)))
    c["relances_par_jour"] = max(0, min(MAX_JOUR, ent(c.get("relances_par_jour"), MAX_JOUR)))
    c["conteneurs_autorises"] = [x for x in c.get("conteneurs_autorises") or [] if isinstance(x, str) and not INTERDITS.match(x)]
    # les conteneurs de lecture codés restent protégés même si la configuration les oublie
    c["conteneurs_lecture"] = sorted(set(DEFAUT["conteneurs_lecture"]) | {x for x in c.get("conteneurs_lecture") or [] if isinstance(x, str)})
    return c


# ----------------------------------------------------------------------------------------------------------------- lectures
def lancer(args, delai):
    """-> (code, sortie octets). 124 = délai dépassé (convention de timeout(1)), 127 = commande absente."""
    try:
        r = subprocess.run(args, capture_output=True, timeout=delai + 5)
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return 124, b""
    except OSError:
        return 127, b""


def conteneurs():
    """-> {nom: {"statut", "sante", "depuis"}} des conteneurs du projet compose « media » ; None si docker ne répond pas."""
    rc, out = lancer(["docker", "ps", "-a", "--filter", "label=com.docker.compose.project=media", "--format", "{{.Names}}"], 30)
    if rc != 0:
        return None
    noms = sorted({n.strip() for n in out.decode(errors="replace").split() if n.strip()})
    return inspecter(noms) if noms else {}


def inspecter(noms):
    fmt = "{{.Name}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}aucun{{end}}"
    rc, out = lancer(["docker", "inspect", "--format", fmt] + list(noms), 30)
    if rc != 0 and not out:
        return None
    r = {}
    for l in out.decode(errors="replace").splitlines():
        p = l.strip().split("|")
        if len(p) == 3:
            r[p[0].lstrip("/")] = {"statut": p[1], "sante": p[2]}
    return r


def lecture_en_cours(pile, vision, hls, maintenant):
    """-> (True, raison) si KODI-VERROU est posé, si la box lit (état du journal de visionnage, frais) ou si « Regarder ici » écrit un flux.
    Aucune requête vers la box : lecture de fichiers locaux seulement. État illisible (fichier présent mais abîmé) = prudence : lecture."""
    if os.path.exists(os.path.join(pile, "KODI-VERROU")):
        return True, "KODI-VERROU posé"
    if os.path.exists(vision):
        try:
            e = (json.load(open(vision, encoding="utf-8")) or {}).get("lecture") or {}
            if e.get("en_cours") and maintenant - (e.get("maj") or 0) <= LECTURE_FRAICHE_S:
                return True, "lecture en cours sur la box" + (" (en pause)" if e.get("pause") else "")
        except (OSError, ValueError, AttributeError, TypeError):   # revue 27/12 : « maj » non numérique = illisible, pas un plantage
            return True, "état de visionnage illisible (prudence)"
    try:
        for d in os.scandir(hls):
            if d.is_dir(follow_symlinks=False) and maintenant - d.stat(follow_symlinks=False).st_mtime <= HLS_ACTIF_S:
                return True, "« Regarder ici » en cours sur le téléphone"
    except OSError:
        pass
    return False, ""


def restauration_en_cours(verrou):
    """Le verrou flock de restauration-essai-complet.sh est-il tenu ? (ouvert en lecture seule : rien n'est créé)"""
    try:
        fd = os.open(verrou, os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def systemd(unite, *proprietes):
    """-> {propriété: valeur} ; {} si systemd ne répond pas."""
    rc, out = lancer(["systemctl", "show", "--timestamp=unix", unite] + ["-p" + p for p in proprietes], 20)
    return dict(l.split("=", 1) for l in out.decode(errors="replace").splitlines() if "=" in l) if rc == 0 else {}


def epoch(v):
    m = re.match(r"@(\d+)", v or "")
    return int(m.group(1)) if m else 0


def demarre(nom):
    """Heure de lancement du service (epoch), 0 s'il ne tourne pas ou si elle est inconnue."""
    if nom.endswith(".service"):
        d = systemd(nom, "ActiveState", "ExecMainStartTimestamp")
        return epoch(d.get("ExecMainStartTimestamp")) if d.get("ActiveState") == "active" else 0
    rc, out = lancer(["docker", "inspect", "--format", "{{.State.Running}} {{.State.StartedAt}}", nom], 20)
    p = out.decode(errors="replace").split()
    if rc != 0 or len(p) != 2 or p[0] != "true":
        return 0
    try:
        return datetime.datetime.fromisoformat(p[1][:19] + "+00:00").timestamp()
    except ValueError:
        return 0


def fichiers_code(chemin):
    if os.path.isfile(chemin):
        return [chemin]
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(chemin) if "__pycache__" not in d for f in fs if f.endswith(".py"))


def empreinte(fichiers):
    h = hashlib.sha256()
    for f in fichiers:
        with open(f, "rb") as x:
            h.update(f.encode() + b"\0" + hashlib.sha256(x.read()).digest())
    return h.hexdigest()


# ----------------------------------------------------------------------------------------------------------------- passage
class Passage:
    def __init__(self, o, cfg, etat):
        self.o, self.cfg, self.etat, self.simuler = o, cfg, etat, o.simuler
        self.maintenant = o.maintenant or time.time()
        self.actions, self.lignes = [], []
        try:
            self.boot = o.boot or self.maintenant - float(open("/proc/uptime").read().split()[0])
            self.boot_id = o.boot_id or open("/proc/sys/kernel/random/boot_id").read().strip()
        except (OSError, ValueError, IndexError):
            self.boot, self.boot_id = 0, "inconnu"

    def dire(self, niveau, texte):
        """niveau : 4 (avertissement), 5 (notice : gardé par le journal), 6 (info : écarté par 10-journal-sobre.conf)."""
        l = texte if self.simuler or niveau >= 6 else "<%d>%s" % (niveau, texte)
        self.lignes.append(l)
        print(l, flush=True)

    def noter(self, **a):
        a["quand"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.maintenant))
        a["mode"] = "essai-a-blanc" if self.simuler else self.cfg["mode"]
        self.actions.append(a)

    def notifier(self, titre, texte, priorite, categorie, essais=1):
        """reprise-20261227 : code de retour de lib_commun lu (avant : un envoi raté passait inaperçu) ; « essais » > 1 juste après la relance
        de media-ntfy (le canal redémarre : on réessaie toutes les --pause-ntfy s). Échec final : ligne <4> au journal, rien d'autre."""
        self.noter(action="notification", titre=titre, priorite=priorite)
        if self.simuler:
            self.dire(6, "[simulation] notification : %s" % titre)
            return True
        for k in range(max(1, essais)):
            if k:
                time.sleep(self.o.pause_ntfy)
            try:
                r = subprocess.run([sys.executable, "-I", os.path.join(self.o.pile, "scripts", "lib_commun.py"), "ntfy", titre, "--priorite",
                                    str(priorite), "--categorie", categorie], input=texte.encode(), capture_output=True, timeout=40)
                if r.returncode == 0:
                    return True
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.dire(4, "notification impossible : %s" % titre)
        return False

    def relancer(self, nom):
        """-> (ok, détail). docker restart, délai d'arrêt 30 s."""
        rc, out = lancer(["docker", "restart", "--time", "30", nom], 150)
        return rc == 0, "code %d" % rc

    def limites(self, e, cle):
        e[cle] = [t for t in e.get(cle, []) if self.maintenant - t < 86400]
        heure = sum(1 for t in e[cle] if self.maintenant - t < 3600)
        if heure >= self.cfg["relances_par_heure"] or len(e[cle]) >= self.cfg["relances_par_jour"]:
            return "limite atteinte (%d dans l'heure, %d sur 24 h ; au plus %d par heure et %d par jour)" % (
                heure, len(e[cle]), self.cfg["relances_par_heure"], self.cfg["relances_par_jour"])
        return ""

    def garde_lecture(self, nom):
        # correctif 28/12 : la porte (et la page, si on l'ajoute un jour) se redémarre seulement sous DEMANDES-VERROU, tenu par la session
        # de la page pendant ses poses : jamais de relance automatique pendant qu'il est posé (pose en cours, redémarrage déjà prévu).
        if nom in ("media-porte", "media-demandes") and os.path.exists(os.path.join(self.o.pile, "DEMANDES-VERROU")):
            return "DEMANDES-VERROU posé (pose de la page en cours)"
        if nom in self.cfg["conteneurs_lecture"]:
            lec, raison = lecture_en_cours(self.o.pile, self.o.vision, self.o.hls, self.maintenant)
            if lec:
                return raison
        if restauration_en_cours(self.o.verrou_restauration):
            return "essai de restauration en cours"
        return ""

    def tenter(self, nom, e, motif):
        """Relance (ou simulation) après les gardes communes ; True si une relance réelle a été faite."""
        cle = "relances" if self.cfg["mode"] == "actif" else "simulees"
        lim = self.limites(e, cle)
        if lim:
            self.dire(5, "%s : %s ; pas de relance (%s)" % (nom, motif, lim))
            if not e.get("note_limite"):
                e["note_limite"] = True
                self.noter(action="limite", conteneur=nom, detail=lim)
                if self.cfg["mode"] == "actif":
                    self.notifier("Problème : %s toujours en panne" % nom, "%s : %s. Relance automatique déjà faite, %s : plus de relance "
                                  "automatique, à regarder." % (nom, motif, lim), 4, "probleme")
            return False
        g = self.garde_lecture(nom)
        if g:
            self.dire(5, "%s : %s ; relance différée (%s)" % (nom, motif, g))
            if e.get("note_garde") != g:
                e["note_garde"] = g
                self.noter(action="differee", conteneur=nom, detail=g)
            return False
        n = len(e[cle]) + 1
        if self.simuler or self.cfg["mode"] != "actif":
            self.dire(5, "[simulation] relancerait %s (%s ; %de relance sur 24 h)" % (nom, motif, n))
            if not self.simuler:
                e[cle].append(self.maintenant)
            self.noter(action="relance-simulee", conteneur=nom, detail=motif)
            return False
        ok, det = self.relancer(nom)
        e[cle].append(self.maintenant)
        e["relance_incident"] = True
        self.noter(action="relance", conteneur=nom, detail=motif, resultat="ok" if ok else det)
        if ok:
            self.dire(4, "%s relancé automatiquement (%s ; %de relance sur 24 h)" % (nom, motif, n))
            self.notifier("Relance automatique : %s" % nom, "%s ne répondait plus (%s) : relancé automatiquement (%de relance sur 24 h, %d permises). "
                          "Pour arrêter ces relances : « mode » : « simulation » dans config/garde/auto-reparation.json." % (
                              nom, motif, n, self.cfg["relances_par_jour"]), 3, "probleme", essais=5 if nom == NTFY else 1)
        else:
            self.dire(4, "%s : relance impossible (%s)" % (nom, det))
            self.notifier("Problème : relance de %s impossible" % nom, "%s ne répond plus (%s) et la relance automatique a échoué (%s). "
                          "À regarder." % (nom, motif, det), 4, "probleme")
        return ok

    # --- 1. conteneurs « unhealthy »
    def conteneurs(self, infos):
        ec = self.etat.setdefault("conteneurs", {})
        for nom, i in sorted(infos.items()):
            e = ec.setdefault(nom, {})
            malade = i["statut"] == "running" and i["sante"] == "unhealthy"
            if not malade:
                if e.get("relance_incident") and i["statut"] == "running" and i["sante"] == "starting":
                    continue                       # relancé à un passage précédent : il démarre encore
                if e.get("premier") or e.get("relance_incident"):
                    self.dire(5, "%s : de nouveau %s" % (nom, i["sante"] if i["statut"] == "running" else i["statut"]))
                    if e.get("relance_incident") and i["sante"] in ("healthy", "aucun") and i["statut"] == "running":
                        self.notifier("Revenu : %s en service" % nom, "%s répond de nouveau après la relance automatique." % nom, 3, "repare")
                for k in ("premier", "passages", "dernier", "note_limite", "note_garde", "note_interdit", "relance_incident"):
                    e.pop(k, None)
                continue
            # reprise-20261227 : contrôles « de suite » au sens strict : plus de 15 min sans passage (minuteur arrêté, docker muet) = on recompte
            if self.maintenant - e.get("dernier", self.maintenant) > TROU_S:
                e.pop("premier", None)
                e["passages"] = 0
            e["dernier"] = self.maintenant
            e["passages"] = e.get("passages", 0) + 1
            e.setdefault("premier", self.maintenant)
            minutes = int((self.maintenant - e["premier"]) // 60)
            motif = "« unhealthy » depuis %d min, %d contrôles de suite" % (minutes, e["passages"])
            if INTERDITS.match(nom):
                self.dire(5, "%s : %s ; jamais relancé automatiquement (*arr, samba, decypharr, byparr, stream) : alerte seulement" % (nom, motif))
                if not e.get("note_interdit"):
                    e["note_interdit"] = True
                    self.noter(action="alerte-seulement", conteneur=nom, detail=motif)
                continue
            if nom not in self.cfg["conteneurs_autorises"]:
                self.dire(5, "%s : %s ; hors de la liste des relances automatiques : alerte seulement" % (nom, motif))
                continue
            if e["passages"] < self.cfg["passages_malade"] or self.maintenant - e["premier"] < self.cfg["duree_malade_s"]:
                self.dire(5, "%s : %s ; on attend (%d contrôles et %d min au moins)" % (
                    nom, motif, self.cfg["passages_malade"], self.cfg["duree_malade_s"] // 60))
                continue
            if not self.simuler:     # encore malade à l'instant ? (il a pu revenir entre deux lectures)
                r = inspecter([nom]) or {}
                if r.get(nom, {}).get("sante") not in (None, "unhealthy"):
                    self.dire(5, "%s : revenu de lui-même avant la relance" % nom)
                    continue
            if self.tenter(nom, e, motif):          # nouvel incident compté à partir de zéro s'il retombe malade
                e.pop("premier", None)
                e["passages"] = 0

    # --- 2. autonomie-locale-20261228 : la pile restée à terre après un démarrage raté
    def pile_arretee(self, infos):
        e = self.etat.setdefault("pile", {})
        d = systemd(PILE_UNITE, "ActiveState", "Result", "UnitFileState", "ActiveEnterTimestamp", "InactiveEnterTimestamp", "ExecMainStartTimestamp")
        if not d:
            return {"etat": "inconnu"}
        jamais = not any(epoch(d.get(k)) for k in ("ActiveEnterTimestamp", "InactiveEnterTimestamp", "ExecMainStartTimestamp"))
        oubliee = d.get("ActiveState") == "inactive" and jamais and d.get("UnitFileState") == "enabled" and self.maintenant - self.boot > PILE_DEMARRAGE_S
        if d.get("ActiveState") != "failed" and not oubliee:
            if e.get("relance_incident") and d.get("ActiveState") == "active":
                self.dire(5, "pile : démarrée")
                self.notifier("Revenu : la médiathèque a démarré", "La pile a été relancée automatiquement après un démarrage raté.", 3, "repare")
                self.etat["pile"] = {"relances": e.get("relances", [])}
            elif d.get("ActiveState") == "active":
                self.etat["pile"] = {"relances": e.get("relances", [])}
            return {"etat": d.get("ActiveState", "inconnu")}
        motif = "démarrage en échec (%s)" % d.get("Result") if not oubliee else "jamais lancée depuis le démarrage de la station"
        rc, out = lancer(["/bin/bash", os.path.join(self.o.pile, "scripts", "media-attendre-prerequis.sh"), "--simuler"], 60)
        t = out.decode(errors="replace")
        manque = re.findall(r"prérequis (\w+) : ABSENT", t)
        if rc != 0 or manque or t.count(": OK") < 3:
            e["prets"] = 0
            attente = "il manque : " + ", ".join(manque) if manque else "prérequis illisibles"
            self.dire(5, "pile : %s ; on attend (%s)" % (motif, attente))
            return {"etat": "echec", "motif": motif, "attente": attente}
        e["prets"] = e.get("prets", 0) + 1
        if e["prets"] < 2:
            self.dire(5, "pile : %s ; prérequis présents, relance au prochain passage" % motif)
            return {"etat": "echec", "motif": motif, "attente": "prochain passage"}
        # samba arrêté = personne ne lit depuis la station : un état de lecture ou un KODI-VERROU d'avant la coupure ne doit pas bloquer la reprise
        g = ""
        if (infos or {}).get("media-samba", {}).get("statut") == "running":
            g = lecture_en_cours(self.o.pile, self.o.vision, self.o.hls, self.maintenant)[1]
        g = g or self.verrou_page() or ("essai de restauration en cours" if restauration_en_cours(self.o.verrou_restauration) else "")
        actif = self.cfg["mode"] == self.cfg["reprise_pile"] == "actif"
        lim = self.limites(e, "relances" if actif else "simulees")
        if g or lim:
            self.dire(5, "pile : %s ; pas de relance (%s)" % (motif, g or lim))
            if lim and actif and not e.get("note_limite"):
                e["note_limite"] = True
                self.noter(action="limite", unite=PILE_UNITE, detail=lim)
                self.notifier("Problème : la médiathèque ne démarre pas", "Relance automatique déjà essayée, sans succès (%s). À regarder." % motif, 5, "probleme")
            return {"etat": "echec", "motif": motif, "attente": g or lim}
        if self.simuler or not actif:
            self.dire(5, "[simulation] relancerait la pile (%s)" % motif)
            if not self.simuler:
                e["simulees"].append(self.maintenant)
            self.noter(action="relance-simulee", unite=PILE_UNITE, detail=motif)
            return {"etat": "echec", "motif": motif, "attente": "relance automatique non activée"}
        lancer(["systemctl", "reset-failed", PILE_UNITE], 20)
        rc, _ = lancer(["systemctl", "start", "--no-block", PILE_UNITE], 30)
        e["relances"].append(self.maintenant)
        e["relance_incident"] = True
        self.noter(action="relance", unite=PILE_UNITE, detail=motif, resultat="ok" if rc == 0 else "code %d" % rc)
        self.dire(4, "pile relancée automatiquement (%s)" % motif)
        return {"etat": "relancee" if rc == 0 else "echec", "motif": motif, "attente": "relance demandée" if rc == 0 else "systemctl start : code %d" % rc}

    def verrou_page(self):
        """DEMANDES-VERROU posé depuis le démarrage de la station (un verrou plus vieux a perdu son propriétaire à l'arrêt)."""
        try:
            return "DEMANDES-VERROU posé" if os.path.getmtime(os.path.join(self.o.pile, "DEMANDES-VERROU")) >= self.boot else ""
        except OSError:
            return ""

    # --- 3. autonomie-locale-20261228 : services lancés avec un code plus ancien que celui du dépôt
    def code(self, infos):
        ec, res = self.etat.setdefault("code", {}), []
        for nom, rel in sorted(CODE.items()):
            e = ec.setdefault(nom, {})
            try:
                t0, fs = demarre(nom), fichiers_code(os.path.join(self.o.pile, rel))
                emp = empreinte(fs) if fs else ""
                recent = max((os.path.getmtime(f) for f in fs), default=0)
            except OSError:                                          # fichier remplacé pendant la lecture : au prochain passage
                continue
            if not t0 or not emp:
                continue
            if e.get("demarre") != t0:                               # nouveau lancement : le code chargé est celui du disque, sauf écriture depuis
                e.clear()
                e.update(demarre=t0, charge=emp if recent <= t0 else "")
            if e.get("vu") != emp:
                e.update(vu=emp, vu_depuis=max(recent, t0) if not e.get("vu") else self.maintenant)
            if e["charge"] == emp:
                for k in ("ecart", "note_garde"):
                    e.pop(k, None)
                continue
            e.setdefault("ecart", e["vu_depuis"])
            suite = self.code_suite(nom, rel, fs, e, infos)
            self.dire(6, "%s : code plus récent que le service (%s)" % (nom, suite))
            res.append({"nom": nom, "depuis": int(e["ecart"]), "suite": suite, "auto": nom in REDEMARRABLES})
        for nom, (pose, rel) in sorted(COPIES.items()):
            try:
                if os.path.exists(pose) and open(pose, "rb").read() != open(os.path.join(self.o.pile, rel), "rb").read():
                    res.append({"nom": nom, "depuis": int(os.path.getmtime(os.path.join(self.o.pile, rel))), "suite": "copie installée différente du dépôt : à reposer", "auto": False})
            except OSError:
                pass
        return res

    def code_suite(self, nom, rel, fs, e, infos):
        """Redémarre si tout le permet ; -> phrase courte pour le bilan."""
        for f in fs:
            try:
                compile(open(f, "rb").read(), f, "exec")
            except (SyntaxError, ValueError, OSError):
                return "erreur de syntaxe dans %s" % os.path.basename(f)
        if nom not in REDEMARRABLES:
            return "à redémarrer par la session qui l'a posé"
        if self.maintenant - e["vu_depuis"] < CODE_REPOS_S:
            return "redémarrage automatique %d h après la dernière écriture" % (CODE_REPOS_S // 3600)
        rc, out = lancer(["git", "--no-optional-locks", "-C", self.o.pile, "status", "--porcelain", "--", rel], 30)
        if rc != 0 or out.strip():
            return "fichiers non commités : travail en cours"
        if not nom.endswith(".service") and (infos or {}).get(nom, {}).get("sante") != "healthy":
            return "conteneur pas en bonne santé"
        g = self.verrou_page() or lecture_en_cours(self.o.pile, self.o.vision, self.o.hls, self.maintenant)[1] or (
            "essai de restauration en cours" if restauration_en_cours(self.o.verrou_restauration) else "")
        if g:
            return "redémarrage différé : " + g
        actif = self.cfg["mode"] == self.cfg["code_perime"] == "actif"
        cle = "code_relances" if actif else "code_simulees"
        rel_ = self.etat.setdefault(cle, {})
        if self.maintenant - rel_.get(nom, 0) < 86400:
            return "déjà redémarré il y a moins de 24 h" if actif else "redémarrage automatique non activé"
        if not self.simuler:
            rel_[nom] = self.maintenant
        if self.simuler or not actif:
            self.dire(5, "[simulation] redémarrerait %s (code plus récent)" % nom)
            self.noter(action="redemarrage-simule", service=nom)
            return "redémarrage automatique non activé"
        ok, det = self.relancer(nom) if not nom.endswith(".service") else (lancer(["systemctl", "restart", nom], 60)[0] == 0, "systemctl")
        self.noter(action="redemarrage-code", service=nom, resultat="ok" if ok else det)
        self.dire(4, "%s redémarré : code plus récent %s" % (nom, "pris en compte" if ok else "NON pris en compte (%s)" % det))
        if not ok:
            self.notifier("Problème : redémarrage de %s impossible" % nom, "Le code a été mis à jour, le redémarrage automatique a échoué (%s)." % det, 4, "probleme")
        return "redémarré à l'instant" if ok else "redémarrage en échec"

    # --- 4. autonomie-locale-20261228 : surveillances posées par systemd-run, effacées par un redémarrage de la station
    def ephemeres(self):
        ec, ici = self.etat.setdefault("ephemeres", {}), self.o.transitoires
        try:
            vues = {u for u in os.listdir(ici) if EPHEMERES.match(u) and u not in EPHEMERES_VOULUES}
        except OSError:
            vues = set()
        for u in vues:
            nouveau = u not in ec
            e = ec.setdefault(u, {"vue": int(self.maintenant)})
            if e.pop("perdue", None) or nouveau or e.get("boot") != self.boot_id:
                e["boot"] = self.boot_id
                if not self.simuler:                                 # copie : de quoi la reposer en unité permanente
                    d = os.path.join(self.o.etat, "ephemeres")
                    os.makedirs(d, mode=0o700, exist_ok=True)
                    for f in (u, u.rsplit(".", 1)[0] + ".service"):
                        try:
                            shutil.copyfile(os.path.join(ici, f), os.path.join(d, f))
                        except OSError:
                            pass
        for u in [u for u in ec if u not in vues]:
            if ec[u].get("boot") == self.boot_id:                    # finie ou arrêtée pendant que la station tournait : normal
                del ec[u]
            elif self.maintenant - ec[u].setdefault("perdue", int(self.maintenant)) > EPHEMERE_GARDE_S:
                del ec[u]
        return [{"nom": u, "vue": e["vue"], "perdue": e.get("perdue", 0)} for u, e in sorted(ec.items())]

    def suites(self, infos):
        """Relevé lu par bilan-sante.py. Une partie qui plante n'empêche ni les autres ni la garde des conteneurs."""
        s = {"maj": int(self.maintenant), "erreurs": []}
        for k, f in (("pile", lambda: self.pile_arretee(infos)), ("code", lambda: self.code(infos)), ("ephemeres", self.ephemeres)):
            try:
                s[k] = f()
            except Exception as x:
                s["erreurs"].append("%s : %s" % (k, type(x).__name__))
                self.dire(4, "%s : contrôle impossible (%s)" % (k, type(x).__name__))
        return s

    def tout(self):
        if self.cfg.get("_erreur"):
            self.dire(4, self.cfg["_erreur"])
        infos = conteneurs()
        if infos is None:
            self.dire(4, "docker ne répond pas : aucune relance possible à ce passage")
        else:
            self.conteneurs(infos)
        self.releve = self.suites(infos)


# ----------------------------------------------------------------------------------------------------------------- état
def lire_etat(d):
    try:
        return json.load(open(os.path.join(d, "reparation.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ecrire_suites(d, releve):
    f = os.path.join(d, "suites.json")
    with open(f + ".tmp", "w", encoding="utf-8") as x:
        json.dump(releve, x, ensure_ascii=False, indent=1)
    os.replace(f + ".tmp", f)


def ecrire(d, etat, actions):
    os.makedirs(d, mode=0o700, exist_ok=True)
    f = os.path.join(d, "reparation.json")
    t = f + ".tmp"
    with open(t, "w", encoding="utf-8") as x:
        json.dump(etat, x, ensure_ascii=False, indent=1)
    os.replace(t, f)
    if actions:
        j = os.path.join(d, "actions.jsonl")
        try:
            if os.path.getsize(j) > 1_000_000:          # garder le journal borné : la moitié la plus récente
                l = open(j, encoding="utf-8").readlines()
                open(j, "w", encoding="utf-8").writelines(l[len(l) // 2:])
        except OSError:
            pass
        with open(j, "a", encoding="utf-8") as x:
            for a in actions:
                x.write(json.dumps(a, ensure_ascii=False) + "\n")


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--simuler", action="store_true")
    g.add_argument("--appliquer", action="store_true")
    g.add_argument("--retour", action="store_true")
    p.add_argument("--pile", default=PILE)
    p.add_argument("--config")
    p.add_argument("--etat", default=ETAT_DIR)
    p.add_argument("--hls", default="/srv/media/mobile/hls")
    p.add_argument("--vision")
    p.add_argument("--verrou-restauration", default="/run/lock/media-restauration-essai.lock")
    p.add_argument("--maintenant", type=float)
    p.add_argument("--boot", type=float)
    p.add_argument("--boot-id")
    p.add_argument("--transitoires", default="/run/systemd/transient")
    p.add_argument("--pause-ntfy", type=float, default=15.0)
    o = p.parse_args(argv)
    o.config = o.config or os.path.join(o.pile, "config", "garde", "auto-reparation.json")
    o.vision = o.vision or os.path.join(o.pile, "config", "demandes", "data", "visionnage", "etat.json")
    if o.retour:
        ts = time.strftime("%Y%m%d-%H%M%S")
        for n in ("reparation.json", "actions.jsonl", "suites.json"):
            f = os.path.join(o.etat, n)
            if os.path.exists(f):
                os.replace(f, f + ".retour-" + ts)
                print("mis de côté : %s.retour-%s" % (f, ts))
        return 0
    cfg = charger_config(o.config)
    if not o.simuler:                                                # autonomie-locale-20261228 : un passage à la main ne croise pas la minuterie
        os.makedirs(o.etat, mode=0o700, exist_ok=True)
        verrou = open(os.path.join(o.etat, ".verrou"), "w")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("<5>un autre passage est en cours : rien fait", flush=True)
            return 0
    etat = lire_etat(o.etat)
    ps = Passage(o, cfg, etat)
    if o.simuler:
        print("[simulation] mode configuré : %s ; relances permises : %s ; protégés pendant une lecture : %s" % (
            cfg["mode"], ", ".join(cfg["conteneurs_autorises"]) or "aucune", ", ".join(cfg["conteneurs_lecture"])))
    ps.tout()
    if not o.simuler:
        ecrire(o.etat, etat, ps.actions)
        ecrire_suites(o.etat, ps.releve)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
