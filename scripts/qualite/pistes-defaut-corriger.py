#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pistes-defaut-corriger.py (pistes-defaut-corriger-20261228) : CORRIGE les drapeaux « default » (et, sur demande, « forced ») des pistes
son et sous-titres des .mkv que pistes-defaut.py a trouvés contraires aux préférences de la maison. À la main, ou chaque nuit par lot borné
(--nuit, pistes-nuit-20261229 : scripts/media-pistes-defaut-lot.service, seule unité qui le lance).

Seule écriture possible dans une vidéo : « /usr/bin/mkvpropedit <fichier> --edit track:=<uid> --set flag-default=0|1 [--set flag-forced=1] ».
C'est une modification en place de l'en-tête Matroska (élément Tracks) : ni réencodage, ni remux, ni copie de la vidéo. Rien n'est demandé
en écriture à Radarr, Sonarr, Bazarr ou Kodi (GET et Player.GetActivePlayers seulement) ; aucune recherche, aucune prise de version.

Règles (celles de pistes-audio.py, jugées par pistes-defaut.py dont ce script reprend les fonctions regle / pistes / juger) :
  prises de vues réelles : VO d'origine par défaut + sous-titres français par défaut ; films français : VF ;
  animés : japonais + sous-titres français ; dessins animés occidentaux : anglais + sous-titres français.
Ce qui est corrigé, dans un fichier qui CONTREDIT la préférence (avec --sans-drapeau : aussi ceux où il manque seulement un drapeau) :
  SON          la première piste dans la langue voulue (ni commentaire, ni audiodescription ; français de France avant le canadien)
               reçoit default=1, les autres pistes son default=0 ;
  SOUS-TITRES  (seulement quand la règle veut des sous-titres français et que la VO est dans le fichier) le premier français COMPLET
               (de préférence ni « malentendants » ni canadien) reçoit default=1, les autres sous-titres default=0 ;
               avec --marquer-forces : le français « forcé » d'après son seul titre, qui perd default, reçoit en plus forced=1.
Ce qui n'est JAMAIS fait :
  - toucher un conteneur autre que .mkv (mp4, avi…) : listé « non corrigeable sans remux » et laissé ;
  - mettre par défaut un sous-titre français quand le français est GRAVÉ dans l'image (liste de vider.py : journal.json et « à confirmer »
    de LISTE.txt sous GRAVES, ou .fr.srt vidé exprès à côté de la vidéo) : les sous-titres de ces fichiers sont laissés tels quels ;
    un .fr.srt externe n'a pas de drapeau : il n'est jamais lu, écrit ni renommé ;
  - changer l'ordre, la langue, le nom ou le contenu d'une piste ; choisir à la place de l'étiquette (langue « und » : non jugé, laissé).

Modes :
  --simuler (défaut)            d'après le cache de pistes-defaut.py (aucune vidéo lue) : bilan par catégorie de correction, puis la liste,
                                fichier par fichier, de ce qui changerait. Avec --fichier : lecture réelle de l'en-tête (mkvmerge -J) et
                                commande exacte. N'écrit rien.
  --appliquer --limite N        corrige au plus N fichiers (les N premiers de la simulation, même ordre). --limite est OBLIGATOIRE,
  --appliquer --fichier CHEMIN  ou un fichier désigné (chemin de la station ou des conteneurs ; répétable).
  --retour JOURNAL              remet les drapeaux d'avant, d'après le journal d'un passage (mêmes gardes, mêmes vérifications).
Options : --sans-drapeau, --marquer-forces, --exiger-st-fr (ne pas passer le son en VO quand aucun sous-titre français complet n'existe,
ni intégré, ni .fr.srt, ni gravé), --films | --series, --resume (bilan sans la liste).
  --appliquer --nuit --limite N passage de nuit (pistes-nuit-20261229), jamais avec --fichier. Dans l'ordre : la box lit -> rien n'est lu
                                ni écrit, code 3 ; le cache est rafraîchi (pistes-defaut.py --simuler, sans --debrid : AllDebrid jamais lu,
                                400 lectures et 10 min au plus ; en échec : dit, et le passage continue sur le cache existant, chaque
                                fichier étant de toute façon relu avant écriture) ; puis au plus N fichiers CORRIGÉS : un fichier refusé
                                par une garde ne prend pas la place d'un autre (N refus au plus, puis le passage s'arrête). Un refus de
                                garde n'est pas un échec (code 0, compté au résumé) ; la box qui se met à lire en route : code 3.
Résumé : chaque --appliquer écrit en fin de passage DONNEES/corriger-resume.json (DONNEES de pistes-defaut.py : /var/lib/media-pistes-defaut) :
« ligne » (une phrase pour le bilan du matin : corrigés, refus, restants) et les mêmes nombres en champs. Avec --fichier, les restants
ne sont pas comptés. Rien d'autre n'y est écrit ; fichier supprimable sans dommage.

Avant CHAQUE écriture : .mkv ; chemin sous les racines de la bibliothèque (pool, Films et Séries du Trident : jamais ses dossiers privés) ;
fichier ordinaire, ni lien symbolique (donc jamais un lien AllDebrid), ni dossier lié dans le chemin, ni liens durs multiples ; système de
fichiers local (mergerfs du pool accepté ; rclone/fuse, cifs, nfs refusés) ; garde « disques-veille.py --garde trident » ; la box ne lit
RIEN (Player.GetActivePlayers, comme rapatrier.py : box éteinte ou en pause d'absence = pas de lecture ; réponse anormale = refus) ;
aucun processus n'a le fichier ouvert (/proc/*/fd : voit smbd, donc Kodi par Samba, le téléphone, un traitement ; chemin du pool ET de la
branche mergerfs) ; taille et date relevées ; en-tête relu (mkvmerge -J) et plan recalculé sur le fichier réel (le cache peut être en retard).
Après : mkvmerge -J relu ; SEULS default_track / forced_track des pistes prévues ont changé, avec les valeurs prévues ; conteneur (durée
comprise), nombre, ordre, type, codec, uid, langue, nom de toutes les pistes, chapitres, pièces jointes et étiquettes identiques ; taille
inchangée à 1 Mio près. Sinon RETOUR IMMÉDIAT : les drapeaux d'avant sont remis sur toutes les pistes et revérifiés ; le passage s'arrête.
La date de modification du fichier change (mkvpropedit) : elle est relevée avant et après, pas maquillée.
Après une correction réussie, l'entrée du fichier est retirée du cache de pistes-defaut.py (il sera relu au passage suivant).

Journal JSONL : JDIR/journal-AAAAMMJJ-HHMMSS-<pid>.jsonl (un par passage), par fichier : étape « avant » (taille, date, drapeaux de TOUTES les
pistes, commande) puis « apres » (ok, écarts, taille, date, drapeaux) et, le cas échéant, « retour-immediat ». C'est l'entrée de --retour.
Codes : 0 tout bon, 1 au moins un refus ou un échec, 2 usage ou passage déjà en cours. Avec --nuit : 0 lot fait (refus de garde compris),
1 échec de vérification, retour immédiat incomplet ou sonde de la box anormale, 3 passage sauté ou arrêté parce que la box lit.
Variables d'essai : celles de pistes-defaut.py (PISTES_DEFAUT_*), PISTES_DEFAUT_CORRIGER_DIR (journaux), PISTES_DEFAUT_CORRIGER_GRAVES
(dossier de vider.py), PISTES_DEFAUT_CORRIGER_ESSAI=1 (pas de garde disque ni de vraie box), PISTES_DEFAUT_CORRIGER_KODI (fichier JSON :
réponse de Player.GetActivePlayers), PISTES_DEFAUT_CORRIGER_MKVPROPEDIT (commande JSON à la place de /usr/bin/mkvpropedit).
"""
import datetime, fcntl, importlib, importlib.util, json, os, re, shlex, stat, subprocess, sys, time

sys.dont_write_bytecode = True                     # aucun __pycache__ laissé dans scripts/
ICI = os.path.dirname(os.path.abspath(__file__))
_sp = importlib.util.spec_from_file_location("pistes_defaut", os.path.join(ICI, "pistes-defaut.py"))
PD = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(PD)        # règles, jugement, liste Radarr/Sonarr (GET), cache
LE = PD.LE
for _k, _v in {"rus": "russe", "swe": "suédois", "dut": "néerlandais", "fin": "finnois", "est": "estonien", "por": "portugais", "dan": "danois",
               "nor": "norvégien", "pol": "polonais", "tur": "turc", "ara": "arabe", "hin": "hindi"}.items():
    PD.NOMS.setdefault(_k, _v)                     # noms pour l'affichage seulement (en mémoire)

E = os.environ.get
PILE = E("MEDIA_STACK_RACINE", "/srv/media-stack")
JDIR = E("PISTES_DEFAUT_CORRIGER_DIR", "/var/lib/autre-service/sauvegardes/pistes-defaut-corriger")
GRAVES = E("PISTES_DEFAUT_CORRIGER_GRAVES", "/var/lib/autre-service/sauvegardes/st-graves-20261228")
ESSAI = E("PISTES_DEFAUT_CORRIGER_ESSAI") == "1"
MKVPROPEDIT = json.loads(E("PISTES_DEFAUT_CORRIGER_MKVPROPEDIT") or "null") or ["/usr/bin/mkvpropedit"]
MKVMERGE = "/usr/bin/mkvmerge"
FS_REFUSES = ("fuse", "cifs", "smb", "nfs", "9p", "sshfs", "rclone", "davfs", "overlay")
FS_ACCEPTES = ("fuse.mergerfs",)                 # le pool : des disques locaux réunis
ECART_TAILLE_MAX = 1024 * 1024
RAFRAICHIR_LIMITE, RAFRAICHIR_MIN = 400, 10      # --nuit : nouvelles lectures et minutes au plus pour rafraîchir le cache avant le lot
RESUME = "corriger-resume.json"                  # sous PD.DONNEES : résumé du dernier --appliquer (lu par le bilan du matin)
VIDE = "1\n00:00:00,010 --> 00:00:00,020\n\u00a0\n".encode()          # le sous-titre vide de vider.py (français gravé dans l'image)
RE_AD = re.compile(r"(?i)audio.?desc|descripti|malvoyant|visual")
RE_SDH = re.compile(r"(?i)\bsdh\b|malentendant|hearing|\bcc\b|sourds")
RE_CANADA = re.compile(r"(?i)canad|qu[ée]b|\bvfq\b|\bfr[-_]ca\b")
RE_ST_FR = re.compile(r"(?i)\.(fr|fre|fra|french)(\.[a-z0-9]+)*\.(srt|ass|ssa|sub|sup|vtt)$")
RE_SRT_GRAVE = re.compile(r"(?i)\.(fr|fre|fra)(\.[a-z0-9]+)*\.srt$")


class Refus(Exception):
    pass


class Arret(Exception):
    """Le passage entier doit s'arrêter (la box lit, retour immédiat incomplet)."""


class BoxLit(Arret):
    """La box lit : ni panne ni échec, le passage s'arrête et reprendra (code 3 avec --nuit)."""


def maintenant():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------ plan (pur)
def pistes(sonde, entendues=None):
    """PD.pistes() + ce qu'il faut pour choisir : son[i]["ad"] (audiodescription), st[i]["sdh"], st[i]["force_drapeau"], et l'uid quand
    la sonde vient de mkvmerge."""
    p = PD.pistes(sonde, entendues)
    son = [s for s in (sonde or {}).get("streams") or [] if s.get("codec_type") == "audio"]
    st = [s for s in (sonde or {}).get("streams") or [] if s.get("codec_type") == "subtitle"]
    for x, s in zip(p["son"], son):
        d, titre = s.get("disposition") or {}, (s.get("tags") or {}).get("title") or ""
        x.update(type="son", ad=bool(d.get("visual_impaired")) or bool(RE_AD.search(titre)), force_drapeau=bool(d.get("forced")),
                 uid=s.get("uid"), titre=titre, canada=bool(RE_CANADA.search(titre + " " + (s.get("ietf") or ""))))
    for x, s in zip(p["st"], st):
        d, titre = s.get("disposition") or {}, (s.get("tags") or {}).get("title") or ""
        x.update(type="st", sdh=bool(d.get("hearing_impaired")) or bool(RE_SDH.search(titre)), force_drapeau=bool(d.get("forced")),
                 uid=s.get("uid"), titre=titre, canada=bool(RE_CANADA.search(titre + " " + (s.get("ietf") or ""))))
    return p


def planifier(voulue, st_fr, p, grave=False, externe_fr=False, exiger_st_fr=False, marquer_forces=False):
    """-> {"niveau": niveau du fichier (PD.niveau), "changements": [{index, uid, type, langue, titre, default: [avant, après] | absent,
    forced: [avant, après] | absent}], "categorie": libellé de la correction, "laisses": [raisons], "sans_st_fr": son passé en VO sans
    aucun sous-titre français}. p : pistes(). grave : français gravé dans l'image ; externe_fr : un vrai .fr.srt est à côté."""
    constats = PD.juger(voulue, st_fr, p)
    ch, cat, laisses, sans_st = {}, [], [], False

    def changer(x, cle, apres):
        avant = bool(x["defaut"] if cle == "default" else x["force_drapeau"])
        if avant != apres:
            ch.setdefault(x["index"], {"index": x["index"], "uid": x.get("uid"), "type": x["type"], "langue": x["langue"],
                                       "titre": x.get("titre") or ""})[cle] = [avant, apres]

    fautes = lambda quoi: next((c for c in constats if c["quoi"] == quoi and c["niveau"] in ("contredit", "sans-drapeau")), None)
    son, st = p["son"], p["st"]
    complets = [x for x in st if x["langue"] == "fre" and not x["force"]]
    c = fautes("son")
    if c:
        voulues = [x for x in son if not x["commentaire"] and x["langue"] == voulue]
        cible = min((x for x in voulues if not x["ad"]), key=lambda x: (x["canada"], x["n"]), default=None)   # VFF avant VFQ
        actuelle = next((x for x in son if x["defaut"]), son[0])
        manque_st = bool(st_fr) and not complets and not externe_fr and not grave
        if cible is None:
            laisses.append("son : la seule piste en %s est une audiodescription" % PD.nom_langue(voulue))
        elif manque_st and exiger_st_fr:
            laisses.append("son : VO non mise par défaut, aucun sous-titre français complet (--exiger-st-fr)")
        else:
            sans_st = manque_st
            for x in son:
                changer(x, "default", x is cible)
            if c["niveau"] == "sans-drapeau":
                cat.append("son : aucun défaut -> %s" % PD.nom_langue(voulue))
            elif actuelle["commentaire"]:
                cat.append("son : commentaire -> %s" % PD.nom_langue(voulue))
            else:
                cat.append("son : %s -> %s" % ("VF" if actuelle["langue"] == "fre" else PD.nom_langue(actuelle["langue"]),
                                               "VF" if voulue == "fre" else "VO (%s)" % PD.nom_langue(voulue)))
    c = fautes("st")
    if c:
        actuel = next((x for x in st if x["defaut"]), None)
        if grave:
            laisses.append("sous-titres : français gravé dans l'image, laissés tels quels")
        elif not complets:
            laisses.append("sous-titres : pas de français complet intégré%s" % (" (un .fr.srt est à côté)" if externe_fr else ""))
        else:
            cible = min(complets, key=lambda x: (x["sdh"], x["canada"], x["index"]))      # ni malentendants, ni canadien si possible
            for x in st:
                changer(x, "default", x is cible)
                if marquer_forces and x["defaut"] and x["langue"] == "fre" and x["force"] and x is not cible:
                    changer(x, "forced", True)
            if c["niveau"] == "sans-drapeau" or actuel is None:
                cat.append("ST : aucun défaut -> français complet")
            elif actuel["langue"] == "fre" and actuel["force"]:
                cat.append("ST : français forcé -> français complet")
            else:
                cat.append("ST : %s -> français complet" % PD.nom_langue(actuel["langue"]))
    return {"niveau": PD.niveau(constats), "changements": [ch[k] for k in sorted(ch)], "categorie": " + ".join(cat), "laisses": laisses,
            "sans_st_fr": sans_st and bool(ch)}


def dire(ch):
    """Un changement en clair : « son 2 eng : défaut non -> oui »."""
    on = lambda b: "oui" if b else "non"
    t = ["%s %d %s%s :" % (ch["type"], ch["index"], ch["langue"], (" « %s »" % ch["titre"][:40]) if ch.get("titre") else "")]
    if "default" in ch:
        t.append("défaut %s -> %s" % (on(ch["default"][0]), on(ch["default"][1])))
    if "forced" in ch:
        t.append("forcé %s -> %s" % (on(ch["forced"][0]), on(ch["forced"][1])))
    return " ".join(t)


# ------------------------------------------------------------------------------------------------ français gravé, sous-titres à côté
def charger_graves():
    """Vidéos (chemin de la station, sans extension) dont le français est gravé dans l'image : journal.json de vider.py (non remis) et
    les cas « à confirmer » de LISTE.txt (dans le doute, on ne met pas de sous-titre français par défaut)."""
    g = set()
    srt = []
    try:
        srt += [x["fichier"] for x in json.load(open(os.path.join(GRAVES, "journal.json"), encoding="utf-8")) if not x.get("remis")]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        srt += [l.strip() for l in open(os.path.join(GRAVES, "LISTE.txt"), encoding="utf-8") if l.startswith("/")]
    except OSError:
        pass
    for s in srt:
        m = RE_SRT_GRAVE.search(s)
        if m:
            g.add(s[:m.start()])
    return g


_DOSSIERS = {}


def a_cote(hote):
    """-> (français gravé d'après un .fr.srt vidé exprès à côté, vrai sous-titre français externe à côté). Lit la liste du dossier et,
    pour un .srt de la taille du sous-titre vide, ses 35 octets ; jamais la vidéo."""
    d, base = os.path.dirname(hote), os.path.splitext(os.path.basename(hote))[0]
    if d not in _DOSSIERS:
        try:
            _DOSSIERS[d] = [(e.name, e.stat(follow_symlinks=False).st_size) for e in os.scandir(d) if not e.is_dir(follow_symlinks=False)]
        except OSError:
            _DOSSIERS[d] = []
    vide = vrai = False
    for nom, taille in _DOSSIERS[d]:
        if nom.startswith(base + ".") and RE_ST_FR.search(nom):
            if taille == len(VIDE):
                try:
                    if open(os.path.join(d, nom), "rb").read(64) == VIDE:
                        vide = True; continue
                except OSError:
                    pass
            vrai = vrai or taille > 0
    return vide, vrai


def contexte(hote, graves):
    vide, vrai = a_cote(hote)
    return (os.path.splitext(hote)[0] in graves) or vide, vrai


# ------------------------------------------------------------------------------------------------ gardes
def vers_hote(chemin):
    """Chemin des conteneurs (Radarr/Sonarr) -> chemin de la station ; None hors des racines de la bibliothèque."""
    for c, h in PD.RACINES.items():
        if chemin.startswith(c):
            return h + chemin[len(c):]
    return None


def resoudre(hote):
    """Chemin de la station sans dossier lié : un dossier qui est un lien vers un autre dossier DE LA BIBLIOTHÈQUE (saisons du Trident
    déplacées sur le pool : lien vers /data/library/trident-series/…) est remplacé par sa cible ; tout autre lien (AllDebrid…) : Refus.
    readlink seulement : aucun lien n'est suivi."""
    for _ in range(4):
        morceau, parties = "/", hote.strip("/").split("/")
        for i, m in enumerate(parties[:-1]):
            morceau = os.path.join(morceau, m)
            if os.path.islink(morceau):
                cible = os.path.normpath(os.path.join(os.path.dirname(morceau), os.readlink(morceau)))
                if cible.startswith(PD.DEBRID):
                    raise Refus("dossier lié vers AllDebrid : refusé")
                local = next((h + (cible + "/")[len(c):] for c, h in PD.RACINES.items() if (cible + "/").startswith(c)), None) or \
                    (cible + "/" if any((cible + "/").startswith(h) for h in PD.RACINES.values()) else None)
                if not local:
                    raise Refus("un dossier du chemin est un lien vers l'extérieur de la bibliothèque : refusé")
                hote = os.path.join(local, *parties[i + 1:])
                break
        else:
            return hote
    raise Refus("trop de dossiers liés dans le chemin : refusé")


def type_fs(chemin):
    """Type du système de fichiers du point de montage le plus long qui contient le chemin (/proc/self/mountinfo)."""
    meilleur, fstype = "", "?"
    with open("/proc/self/mountinfo") as f:
        for l in f:
            g, d = l.split(" - ", 1)
            mp = g.split()[4].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
            if (chemin == mp or chemin.startswith(mp.rstrip("/") + "/")) and len(mp) >= len(meilleur):
                meilleur, fstype = mp, d.split()[0]
    return fstype


def controle_fichier(p):
    """Refus si le fichier n'est pas un .mkv ordinaire et local de la bibliothèque. lstat seulement : rien n'est lu, aucun lien n'est suivi."""
    if not p or not os.path.isabs(p) or os.path.normpath(p) != p:
        raise Refus("chemin hors de la bibliothèque, non absolu ou non normalisé")
    if not any(p.startswith(h) for h in PD.RACINES.values()) or p.startswith(PD.DEBRID):
        raise Refus("hors des dossiers de la bibliothèque (pool, Films et Séries du Trident)")
    if not p.lower().endswith(".mkv"):
        raise Refus("pas un .mkv : non corrigeable sans remux")
    morceau = "/"
    for m in p.strip("/").split("/")[:-1]:                 # aucun dossier du chemin n'est un lien (lstat, sans suivre)
        morceau = os.path.join(morceau, m)
        if os.path.islink(morceau):
            raise Refus("un dossier du chemin est un lien : refusé")
    try:
        st = os.lstat(p)
    except OSError:
        raise Refus("fichier absent")
    if stat.S_ISLNK(st.st_mode):
        raise Refus("lien symbolique (fichier sur AllDebrid ou lien) : refusé")
    if not stat.S_ISREG(st.st_mode):
        raise Refus("pas un fichier ordinaire")
    if st.st_nlink != 1:
        raise Refus("fichier à liens durs multiples (%d) : refusé" % st.st_nlink)
    fs = type_fs(p)
    if fs not in FS_ACCEPTES and any(fs.startswith(x) for x in FS_REFUSES):
        raise Refus("système de fichiers %s (non local) : refusé" % fs)
    return st


def _identites(p):
    """(périphérique, inode) du fichier, vu du pool et vu de sa branche mergerfs (un lecteur peut l'avoir ouvert par l'un ou l'autre)."""
    ids = set()
    chemins = [p]
    try:
        chemins.append(os.getxattr(p, "user.mergerfs.fullpath").decode("utf-8", "surrogateescape"))
    except (OSError, AttributeError):
        pass
    for c in chemins:
        try:
            s = os.stat(c)
            ids.add((s.st_dev, s.st_ino))
        except OSError:
            pass
    return ids


def ouvert_par(p):
    """Processus qui ont le fichier ouvert : balayage de /proc/*/fd (voit smbd du conteneur Samba, donc Kodi, et tout traitement).
    Le démon mergerfs lui-même n'est pas compté : il ne tient la branche ouverte que pour le compte d'un lecteur, qui, lui, est vu."""
    ids = _identites(p)
    qui = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            fds = os.listdir("/proc/%s/fd" % pid)
        except OSError:
            continue
        for fd in fds:
            try:
                s = os.stat("/proc/%s/fd/%s" % (pid, fd))
            except OSError:
                continue
            if (s.st_dev, s.st_ino) in ids:
                try:
                    nom = open("/proc/%s/comm" % pid).read().strip()
                except OSError:
                    nom = "?"
                qui.append("%s(%s)" % (nom, pid))
                break
    return qui


def kodi_lit():
    """Lecteurs actifs de la box (Player.GetActivePlayers, lecture seule). [] : rien ne joue, box éteinte ou en pause d'absence
    (comme rapatrier.py). Réponse anormale : Refus."""
    faux = E("PISTES_DEFAUT_CORRIGER_KODI")
    if faux:
        r = json.load(open(faux, encoding="utf-8"))
    elif ESSAI or os.path.exists(os.path.join(PILE, "config", "BOX-ABSENTE")):
        return []
    else:
        sys.path.insert(0, os.path.join(PILE, "outils", "box"))
        sys.dont_write_bytecode = True
        try:
            k = importlib.import_module("kodi-rpc")
            r = k.rpc("Player.GetActivePlayers", None, 8).get("result")
        except OSError:
            return []                       # box éteinte ou injoignable : rien ne joue ; le fichier ouvert par Samba reste contrôlé
        except Exception as e:
            raise Refus("sonde de la box anormale (%s) : par prudence, rien n'est écrit" % type(e).__name__)
    if not isinstance(r, list):
        raise Refus("réponse anormale de la box : par prudence, rien n'est écrit")
    return r


_GARDE_DISQUE = {}


def garde_disque(p):
    if ESSAI or not p.startswith("/srv/media/trident/"):
        return
    if "trident" not in _GARDE_DISQUE:
        r = subprocess.run([sys.executable, "-I", os.path.join(PILE, "scripts", "disques-veille.py"), "--garde", "trident"],
                           capture_output=True, text=True, timeout=120)
        _GARDE_DISQUE["trident"] = "" if r.returncode == 0 else (r.stdout + r.stderr).strip()[:300] or "code %d" % r.returncode
    if _GARDE_DISQUE["trident"]:
        raise Refus("garde du disque Trident refusée : %s" % _GARDE_DISQUE["trident"])


# ------------------------------------------------------------------------------------------------ lecture de l'en-tête
def sonde_mkv(p):
    """mkvmerge -J (identification : en-tête seulement, rien n'est écrit)."""
    r = subprocess.run([MKVMERGE, "-J", p], capture_output=True, text=True, timeout=600)
    if r.returncode not in (0, 1):
        raise Refus("mkvmerge -J en échec (%d)" % r.returncode)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise Refus("sortie de mkvmerge -J illisible")
    if not (j.get("container") or {}).get("recognized") or (j.get("container") or {}).get("type") != "Matroska":
        raise Refus("conteneur non Matroska : non corrigeable sans remux")
    uids = [(t.get("properties") or {}).get("uid") for t in j.get("tracks") or []]
    if None in uids or len(set(uids)) != len(uids):
        raise Refus("pistes sans uid ou uid en double : refusé")
    return j


def vers_sonde(j):
    """Sortie de mkvmerge -J -> la forme lue par PD.pistes() (celle de ffprobe dans le cache) ; index = numéro mkvmerge de la piste."""
    out = []
    for t in j.get("tracks") or []:
        ty = {"audio": "audio", "subtitles": "subtitle"}.get(t.get("type"))
        if not ty:
            continue
        pr = t.get("properties") or {}
        out.append({"index": t.get("id"), "codec_type": ty, "codec_name": t.get("codec"), "uid": pr.get("uid"),
                    "disposition": {"default": int(bool(pr.get("default_track"))), "forced": int(bool(pr.get("forced_track"))),
                                    "comment": int(bool(pr.get("flag_commentary"))), "hearing_impaired": int(bool(pr.get("flag_hearing_impaired"))),
                                    "visual_impaired": int(bool(pr.get("flag_visual_impaired")))},
                    "tags": {"language": pr.get("language"), "title": pr.get("track_name")}, "ietf": pr.get("language_ietf")})
    return {"streams": out}


def drapeaux(j):
    """Drapeaux de toutes les pistes (journal « avant » / « après »)."""
    return [{"id": t.get("id"), "uid": t["properties"].get("uid"), "type": t.get("type"), "codec": t.get("codec"),
             "langue": t["properties"].get("language"), "nom": t["properties"].get("track_name"),
             "default": bool(t["properties"].get("default_track")), "forced": bool(t["properties"].get("forced_track"))}
            for t in j.get("tracks") or []]


def comparer(avant, apres, changements):
    """Écarts entre deux mkvmerge -J autres que les drapeaux prévus (liste vide = seuls les drapeaux prévus ont changé, aux valeurs
    prévues). changements : [{uid, default: [a, b], forced: [a, b]}]."""
    ecarts = []
    if avant.get("container") != apres.get("container"):
        ecarts.append("propriétés du conteneur modifiées (durée, type…)")
    ta, tb = avant.get("tracks") or [], apres.get("tracks") or []
    if len(ta) != len(tb):
        return ecarts + ["nombre de pistes %d -> %d" % (len(ta), len(tb))]
    prevus = {c["uid"]: c for c in changements}
    for a, b in zip(ta, tb):
        pa, pb = dict(a.get("properties") or {}), dict(b.get("properties") or {})
        c = prevus.get(pa.get("uid")) or {}
        for cle, prop in (("default", "default_track"), ("forced", "forced_track")):
            attendu = c[cle][1] if cle in c else bool(pa.get(prop))
            if bool(pb.get(prop)) != attendu:
                ecarts.append("piste %s : %s vaut %s, attendu %s" % (a.get("id"), prop, bool(pb.get(prop)), attendu))
            pa.pop(prop, None); pb.pop(prop, None)
        if {k: v for k, v in a.items() if k != "properties"} != {k: v for k, v in b.items() if k != "properties"} or pa != pb:
            diff = sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))
            ecarts.append("piste %s modifiée (%s)" % (a.get("id"), ", ".join(diff) or "type, codec ou numéro"))
    for k in ("attachments", "chapters", "global_tags", "track_tags"):
        if avant.get(k) != apres.get(k):
            ecarts.append("%s modifiés" % k)
    return ecarts


def commande(p, changements):
    cmd = MKVPROPEDIT + [p]
    for c in changements:
        cmd += ["--edit", "track:=%d" % c["uid"]]
        if "default" in c:
            cmd += ["--set", "flag-default=%d" % c["default"][1]]
        if "forced" in c:
            cmd += ["--set", "flag-forced=%d" % c["forced"][1]]
    return cmd


# ------------------------------------------------------------------------------------------------ écriture (la seule)
def journaliser(jpath, entree):
    os.makedirs(os.path.dirname(jpath), mode=0o700, exist_ok=True)
    with open(jpath, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict({"horodatage": maintenant()}, **entree), ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def gardes(p):
    """Toutes les gardes d'avant écriture ; -> lstat. Arret si la box lit (inutile d'essayer les fichiers suivants)."""
    st = controle_fichier(p)
    garde_disque(p)
    actifs = kodi_lit()
    if actifs:
        raise BoxLit("la box lit quelque chose (%s) : rien n'est écrit pendant une lecture, réessayer plus tard" % json.dumps(actifs)[:120])
    return st


def ecrire_drapeaux(p, st, j, changements, base, jpath):
    """Journal « avant », mkvpropedit, relecture, comparaison ; retour immédiat si autre chose que le prévu a changé. -> True si réussi."""
    qui = ouvert_par(p)
    if qui:
        raise Refus("fichier ouvert par %s : réessayer plus tard" % ", ".join(qui))
    cmd = commande(p, changements)
    base = dict(base, fichier=p, taille_avant=st.st_size, mtime_avant=st.st_mtime, changements=changements)
    journaliser(jpath, dict(base, etape="avant", pistes_avant=drapeaux(j), commande=cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    st2, j2 = os.stat(p), sonde_mkv(p)
    ecarts = comparer(j, j2, changements)
    if abs(st2.st_size - st.st_size) > ECART_TAILLE_MAX:
        ecarts.append("taille %d -> %d" % (st.st_size, st2.st_size))
    if r.returncode != 0:
        ecarts.append("mkvpropedit code %d : %s" % (r.returncode, (r.stdout + r.stderr).strip()[-200:]))
    ok = not ecarts
    journaliser(jpath, dict(base, etape="apres", ok=ok, code_mkvpropedit=r.returncode, ecarts=ecarts, taille_apres=st2.st_size,
                            mtime_apres=st2.st_mtime, pistes_apres=drapeaux(j2)))
    if ok:
        return True
    print("  ÉCHEC de la vérification : %s" % " ; ".join(ecarts))
    # retour immédiat : les drapeaux d'avant sur toutes les pistes qui en ont changé
    av = {d["uid"]: d for d in drapeaux(j)}
    remise = []
    for d in drapeaux(j2):
        a = av.get(d["uid"])
        if a and (a["default"], a["forced"]) != (d["default"], d["forced"]):
            c = {"uid": d["uid"]}
            if a["default"] != d["default"]:
                c["default"] = [d["default"], a["default"]]
            if a["forced"] != d["forced"]:
                c["forced"] = [d["forced"], a["forced"]]
            remise.append(c)
    code = None
    if remise:
        code = subprocess.run(commande(p, remise), capture_output=True, text=True, timeout=900).returncode
    j3 = sonde_mkv(p)
    reste = comparer(j, j3, [])
    journaliser(jpath, dict(base, etape="retour-immediat", ok=not reste, code_mkvpropedit=code, ecarts=reste, pistes_apres=drapeaux(j3),
                            taille_apres=os.stat(p).st_size))
    if reste:
        raise Arret("RETOUR IMMÉDIAT INCOMPLET sur %s : %s. Le passage s'arrête ; état d'avant dans %s" % (p, " ; ".join(reste), jpath))
    print("  retour immédiat fait : les drapeaux d'avant sont remis et revérifiés (mkvmerge -J identique à l'avant)")
    return False


def oublier_cache(chemin_arr):
    """Retire le fichier du cache de pistes-defaut.py (ses drapeaux ont changé, sa taille non : il serait cru inchangé)."""
    try:
        os.makedirs(PD.DONNEES, mode=0o700, exist_ok=True)
        with open(os.path.join(PD.DONNEES, ".verrou"), "w") as v:
            fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
            cache = PD.lire_cache()
            if cache.pop(chemin_arr, None) is not None:
                PD.ecrire_cache(cache)
    except OSError:
        print("  note : cache de pistes-defaut.py occupé, entrée non retirée (le rapport montrera encore l'ancien état de ce fichier)")


# ------------------------------------------------------------------------------------------------ candidats
def candidats(o):
    """Fichiers de Radarr/Sonarr jugés d'après le cache -> (à corriger [...], bilan {...}). Aucune vidéo n'est lue ; lstat et liste des
    dossiers seulement. Chaque candidat : entrée de PD.lister() + hote, plan."""
    liste = sorted(PD.lister(o["films"], o["series"]), key=lambda e: e["chemin"])
    cache = PD.lire_cache()
    try:
        entendues = LE.charger(E("PISTES_DEFAUT_ENTENDUES") or None)
    except Exception:
        entendues = {}
    graves = charger_graves()
    niveaux = ("contredit", "sans-drapeau") if o["sans_drapeau"] else ("contredit",)
    b = {"fichiers": len(liste), "hors_perimetre": 0, "pas_en_cache": 0, "illisibles": 0, "juges": 0, "non_mkv": {}, "non_mkv_ex": [],
         "refuses": {}, "refuses_ex": [], "laisses": {}, "laisses_ex": [], "sans_drapeau_non_retenus": 0, "designes_inconnus": []}
    voulus = o["fichiers"]
    a_corriger, trouves = [], set()
    for e in liste:
        hote = None if PD.hors_perimetre(e["chemin"]) else vers_hote(e["chemin"])
        noms, lien = {e["chemin"], hote}, None
        if hote:
            try:
                hote = resoudre(hote)
                noms.add(hote)
            except Refus as r:
                lien = r
        if voulus is not None:                      # désigné par son chemin des conteneurs, de la station, ou son chemin réel sur le pool
            if not noms & set(voulus):
                continue
            trouves |= noms
        if not hote:
            b["hors_perimetre"] += 1; continue
        if lien:
            b["refuses"][str(lien)] = b["refuses"].get(str(lien), 0) + 1
            if len(b["refuses_ex"]) < 10:
                b["refuses_ex"].append("%s — %s" % (e["titre"], lien))
            continue
        ext = os.path.splitext(hote)[1].lower().lstrip(".")
        if voulus is not None:                      # fichier désigné : en-tête réel (mkvmerge -J), sans passer par le cache
            if not e["voulue"]:
                b["designes_inconnus"].append(e["chemin"] + " (langue d'origine inconnue)"); continue
            b["juges"] += 1
            try:
                if ext != "mkv":
                    raise Refus("pas un .mkv : non corrigeable sans remux")
                _st, _j, pl = plan_reel(dict(e, hote=hote), o, graves)
            except Refus as r:
                b["refuses"][str(r)] = b["refuses"].get(str(r), 0) + 1
                b["refuses_ex"].append("%s — %s" % (e["titre"], r))
                continue
            for r in pl["laisses"]:
                b["laisses"][r] = b["laisses"].get(r, 0) + 1
                b["laisses_ex"].append("%s — %s" % (e["titre"], r))
            if pl["changements"] and (pl["niveau"] in niveaux):
                a_corriger.append(dict(e, hote=hote, plan=pl, grave=contexte(hote, graves)[0]))
            elif pl["changements"]:
                b["sans_drapeau_non_retenus"] += 1
            continue
        x = PD.en_cache(cache, e, time.time())
        if x is None:
            b["pas_en_cache"] += 1; continue
        if x.get("erreur") or not e["voulue"]:
            b["illisibles"] += bool(x.get("erreur")); continue
        b["juges"] += 1
        p = pistes(x["sonde"], LE.pistes_hautes(entendues, e["chemin"], e["taille"]))
        pl = planifier(e["voulue"], e["st_fr"], p)
        if pl["niveau"] not in ("contredit", "sans-drapeau"):
            continue
        if pl["niveau"] not in niveaux:
            b["sans_drapeau_non_retenus"] += 1; continue
        if ext != "mkv":
            b["non_mkv"][ext] = b["non_mkv"].get(ext, 0) + 1
            if len(b["non_mkv_ex"]) < 10:
                b["non_mkv_ex"].append(e["titre"] + " (." + ext + ")")
            continue
        grave, externe = contexte(hote, graves)
        pl = planifier(e["voulue"], e["st_fr"], p, grave, externe, o["exiger_st_fr"], o["marquer_forces"])
        for r in pl["laisses"]:
            cle = r.split(" (")[0]
            b["laisses"][cle] = b["laisses"].get(cle, 0) + 1
            if len(b["laisses_ex"]) < 10:
                b["laisses_ex"].append("%s — %s" % (e["titre"], r))
        if not pl["changements"]:
            continue
        try:
            controle_fichier(hote)
        except Refus as r:
            b["refuses"][str(r)] = b["refuses"].get(str(r), 0) + 1
            if len(b["refuses_ex"]) < 10:
                b["refuses_ex"].append("%s — %s" % (e["titre"], r))
            continue
        a_corriger.append(dict(e, hote=hote, plan=pl, grave=grave))
    b["designes_inconnus"] += [f for f in voulus or [] if f not in trouves]
    return a_corriger, b


def bilan(a, b, o):
    L = ["Pistes par défaut : corrections possibles d'après %s (%s)" % (
        "l'en-tête réel des fichiers désignés" if o["fichiers"] else "le cache de pistes-defaut.py", maintenant()),
         "Fichiers de Radarr et Sonarr : %d ; jugés d'après le cache : %d ; pas dans le cache (liens AllDebrid, nouveaux : pistes-defaut.py "
         "d'abord) : %d ; illisibles : %d ; hors périmètre : %d" % (b["fichiers"], b["juges"], b["pas_en_cache"], b["illisibles"], b["hors_perimetre"]),
         "", "À CORRIGER (.mkv, drapeaux de l'en-tête seulement) : %d fichier(s)" % len(a)]
    par = {}
    for c in a:
        par[c["plan"]["categorie"]] = par.get(c["plan"]["categorie"], 0) + 1
    for k, n in sorted(par.items(), key=lambda x: (-x[1], x[0])):
        L.append("  %5d  %s" % (n, k))
    par = {}
    for c in a:
        par[PD.CATEGORIES.get(c["categorie"], c["categorie"])] = par.get(PD.CATEGORIES.get(c["categorie"], c["categorie"]), 0) + 1
    L.append("  par règle : " + " ; ".join("%s : %d" % x for x in sorted(par.items(), key=lambda x: -x[1])))
    n = sum(c["plan"]["sans_st_fr"] for c in a)
    if n:
        L.append("  dont %d où le son passe en VO SANS aucun sous-titre français complet (ni intégré, ni .fr.srt, ni gravé) ; --exiger-st-fr les laisse" % n)
    n = sum(c["grave"] for c in a)
    if n:
        L.append("  dont %d au français gravé dans l'image : son corrigé, sous-titres laissés" % n)
    L += ["", "NON CORRIGEABLES SANS REMUX (autre conteneur que .mkv, laissés) : %d fichier(s)%s" % (
        sum(b["non_mkv"].values()), (" — " + ", ".join("%s : %d" % x for x in sorted(b["non_mkv"].items(), key=lambda x: -x[1]))) if b["non_mkv"] else "")]
    L += ["  " + x for x in b["non_mkv_ex"][:5]]
    if b["laisses"]:
        L += ["", "LAISSÉS dans des .mkv (pas une affaire de drapeau, ou interdit) :"]
        L += ["  %5d  %s" % (n, k) for k, n in sorted(b["laisses"].items(), key=lambda x: -x[1])]
        L += ["         ex. " + x for x in b["laisses_ex"][:5]]
    if b["refuses"]:
        L += ["", "REFUSÉS par les gardes de fichier :"]
        L += ["  %5d  %s" % (n, k) for k, n in sorted(b["refuses"].items(), key=lambda x: -x[1])]
        L += ["         ex. " + x for x in b["refuses_ex"][:5]]
    if not o["sans_drapeau"] and b["sans_drapeau_non_retenus"]:
        L += ["", "Fichiers où il manque seulement un drapeau (non retenus ; --sans-drapeau pour les ajouter) : %d" % b["sans_drapeau_non_retenus"]]
    for f in b["designes_inconnus"]:
        L += ["", "INCONNU de Radarr et de Sonarr (aucune règle : laissé) : %s" % f]
    return "\n".join(L) + "\n"


def ligne(c):
    return "%s  [%s]\n    %s\n    %s" % (c["titre"], c["plan"]["categorie"], c["hote"], " ; ".join(dire(x) for x in c["plan"]["changements"]))


# ------------------------------------------------------------------------------------------------ modes
def plan_reel(c, o, graves):
    """Gardes de fichier, lecture réelle de l'en-tête, plan recalculé. -> (lstat, mkvmerge -J, plan)."""
    st = controle_fichier(c["hote"])
    j = sonde_mkv(c["hote"])
    try:
        entendues = LE.charger(E("PISTES_DEFAUT_ENTENDUES") or None)
    except Exception:
        entendues = {}
    p = pistes(vers_sonde(j), LE.pistes_hautes(entendues, c["chemin"], c["taille"]))
    grave, externe = contexte(c["hote"], graves)
    pl = planifier(c["voulue"], c["st_fr"], p, grave, externe, o["exiger_st_fr"], o["marquer_forces"])
    if any(x.get("uid") is None for x in pl["changements"]):
        raise Refus("piste sans uid")
    return st, j, pl


def rafraichir_cache():
    """--nuit : pistes-defaut.py --simuler (seule écriture : son cache ; jamais --debrid, donc aucun fichier d'AllDebrid lu). -> "" ou la
    raison de l'échec (le passage continue alors sur le cache existant : chaque fichier est relu avant écriture)."""
    cmd = [sys.executable, "-I", os.path.join(ICI, "pistes-defaut.py"), "--simuler", "--limite", str(RAFRAICHIR_LIMITE),
           "--duree-max", str(RAFRAICHIR_MIN)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=(RAFRAICHIR_MIN + 10) * 60)
    except subprocess.TimeoutExpired:
        return "délai dépassé"
    if r.returncode != 0:
        return "code %d : %s" % (r.returncode, ((r.stderr or r.stdout).strip().splitlines() or [""])[-1][:200])
    for l in r.stdout.splitlines()[:3]:
        print("  cache : " + l)
    return ""


def resumer(d):
    """Résumé d'une ligne du passage (bilan du matin) : imprimé, et écrit dans DONNEES/corriger-resume.json. d : corriges, deja_bons, refus,
    echecs, restants (None : non comptés), limite, nuit, saute ("" ou raison), cache ("" ou raison de l'échec du rafraîchissement),
    journal, code. Ne fait jamais échouer le passage."""
    chemin = os.path.join(PD.DONNEES, RESUME)
    restants, note = d.get("restants"), ""
    if restants is None and d.get("nuit"):              # passage sauté avant le compte : le dernier compte connu
        try:
            restants, note = json.load(open(chemin, encoding="utf-8")).get("restants"), " au dernier compte"
        except (OSError, ValueError, AttributeError):
            pass
    t = "Pistes par défaut (%s, %s) : " % ("lot de nuit" if d.get("nuit") else "passage à la main", datetime.datetime.now().strftime("%d/%m %H:%M"))
    if d.get("saute") and not d["corriges"]:
        t += "passage sauté, %s" % d["saute"]
    elif not (d["corriges"] or d["refus"] or d["echecs"]):
        t += "rien à corriger"
    else:
        t += "%d corrigé(s), %d refus" % (d["corriges"], d["refus"])
        if d["echecs"]:
            t += ", %d ÉCHEC(S) de vérification" % d["echecs"]
        if d.get("saute"):
            t += " ; arrêté : %s" % d["saute"]
    if restants is not None:
        t += ", %d restant(s)%s" % (restants, note)
    if d.get("cache"):
        t += " ; cache non rafraîchi (%s)" % d["cache"]
    print("résumé : " + t)
    try:
        PD.ecrire(chemin, json.dumps(dict(d, horodatage=maintenant(), ligne=t, restants=restants), ensure_ascii=False, indent=1) + "\n")
    except OSError as e:
        print("  note : résumé non écrit (%s)" % type(e).__name__)


def appliquer(a, o, total=None, cache=""):
    """a : fichiers à prendre (déjà bornés par --limite ; avec --nuit : tous les candidats, la limite compte les fichiers CORRIGÉS).
    total : nombre de candidats avant la limite (None : fichiers désignés, restants non comptés)."""
    jpath = os.path.join(JDIR, "journal-%s-%d.jsonl" % (datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), os.getpid()))   # un par passage
    graves = charger_graves()
    nuit = o.get("nuit")
    faits = refus = echecs = deja = essayes = 0
    arret = saute = ""
    try:
        for c in a:
            if nuit and (faits >= o["limite"] or refus >= o["limite"]):
                break
            essayes += 1
            try:
                st = gardes(c["hote"])
                _st, j, pl = plan_reel(c, o, graves)
                if not pl["changements"]:
                    print("DÉJÀ BON %s : rien à changer dans le fichier réel (cache en retard)%s" % (
                        c["titre"], (" ; " + " ; ".join(pl["laisses"])) if pl["laisses"] else ""))
                    oublier_cache(c["chemin"])
                    deja += 1
                    continue
                print("ÉCRITURE %s  [%s]\n    %s" % (c["titre"], pl["categorie"], " ; ".join(dire(x) for x in pl["changements"])))
                if ecrire_drapeaux(c["hote"], st, j, pl["changements"], {"action": "appliquer", "titre": c["titre"], "chemin_arr": c["chemin"],
                                                                         "categorie": pl["categorie"]}, jpath):
                    faits += 1
                    oublier_cache(c["chemin"])
                    print("  FAIT : vérifié par mkvmerge -J (seuls les drapeaux prévus ont changé)")
                else:
                    echecs += 1
                    print("  le passage s'arrête au premier échec")
                    break
            except Refus as r:
                refus += 1
                print("REFUSÉ   %s : %s" % (c["titre"], r))
    except BoxLit as r:
        saute = "la box lit"
        print("ARRÊT : %s" % r)
    except Arret as r:
        arret = str(r)
        echecs += 1
        print("ARRÊT : %s" % r)
    print("bilan --appliquer : %d corrigé(s), %d refus ou échec(s), sur %d fichier(s) pris" % (
        faits, refus + echecs + bool(saute), essayes if nuit else len(a)))
    if os.path.exists(jpath):
        print("journal : %s\nretour  : python3 -I %s --retour %s" % (jpath, os.path.abspath(__file__), shlex.quote(jpath)))
    if nuit:
        code = 1 if echecs else 3 if saute else 0
    else:
        code = 1 if refus or echecs or saute else 0
    resumer({"nuit": bool(nuit), "limite": o["limite"], "corriges": faits, "deja_bons": deja, "refus": refus, "echecs": echecs,
             "restants": None if total is None else max(0, total - faits - deja), "saute": saute, "arret": arret, "cache": cache,
             "journal": jpath if os.path.exists(jpath) else None, "code": code})
    return code


def retour(jpath):
    try:
        lignes = [json.loads(l) for l in open(jpath, encoding="utf-8") if l.strip()]
    except (OSError, ValueError) as e:
        print("journal illisible : %s (%s)" % (jpath, type(e).__name__), file=sys.stderr)
        return 2
    dernier = {}
    for e in lignes:
        if e.get("etape") == "apres" and e.get("ok") and e.get("fichier"):
            dernier[e["fichier"]] = e
    a_remettre = [e for e in dernier.values() if e.get("action") == "appliquer"]
    if not a_remettre:
        print("rien à remettre (aucune correction réussie et non déjà remise dans ce journal)")
        return 0
    faits = echecs = 0
    try:
        for e in a_remettre:
            p = e["fichier"]
            try:
                st = gardes(p)
                j = sonde_mkv(p)
                act = {d["uid"]: d for d in drapeaux(j)}
                inverse = []
                for c in e["changements"]:
                    d = act.get(c["uid"])
                    if d is None:
                        raise Refus("piste d'uid %s absente : le fichier a été remplacé depuis, laissé" % c["uid"])
                    n = {"uid": c["uid"]}
                    for cle in ("default", "forced"):
                        if cle in c:
                            if d[cle] != c[cle][1]:
                                raise Refus("drapeaux changés depuis la correction (piste %s) : laissé" % d["id"])
                            n[cle] = [c[cle][1], c[cle][0]]
                    inverse.append(n)
                print("REMISE   %s" % (e.get("titre") or p))
                if ecrire_drapeaux(p, st, j, inverse, {"action": "retour", "titre": e.get("titre"), "chemin_arr": e.get("chemin_arr")}, jpath):
                    faits += 1
                    if e.get("chemin_arr"):
                        oublier_cache(e["chemin_arr"])
                    print("  FAIT : drapeaux d'avant remis, vérifié par mkvmerge -J")
                else:
                    echecs += 1
                    break
            except Refus as r:
                echecs += 1
                print("REFUSÉ   %s : %s" % (e.get("titre") or p, r))
    except Arret as r:
        echecs += 1
        print("ARRÊT : %s" % r)
    print("bilan --retour : %d remis, %d refus ou échec(s), sur %d" % (faits, echecs, len(a_remettre)))
    return 0 if not echecs else 1


def principal(a):
    drapeaux_simples = {"--simuler", "--appliquer", "--sans-drapeau", "--marquer-forces", "--exiger-st-fr", "--films", "--series", "--resume",
                        "--nuit"}
    avec_valeur = {"--limite", "--fichier", "--retour"}
    o = {"limite": None, "fichiers": None, "retour": None, "films": True, "series": True}
    vus, i, faux = set(), 0, False
    while i < len(a):
        x = a[i]
        if x in drapeaux_simples:
            vus.add(x)
        elif x in avec_valeur and i + 1 < len(a):
            vus.add(x); i += 1
            if x == "--limite":
                try:
                    o["limite"] = int(a[i])
                except ValueError:
                    faux = True
            elif x == "--fichier":
                o["fichiers"] = (o["fichiers"] or []) + [os.path.normpath(a[i])]
            else:
                o["retour"] = a[i]
        else:
            faux = True
        i += 1
    modes = vus & {"--simuler", "--appliquer", "--retour"}
    o.update(sans_drapeau="--sans-drapeau" in vus, marquer_forces="--marquer-forces" in vus, exiger_st_fr="--exiger-st-fr" in vus,
             nuit="--nuit" in vus)
    if "--films" in vus:
        o["series"] = False
    if "--series" in vus:
        o["films"] = False
    if faux or len(modes) > 1 or ("--films" in vus and "--series" in vus) or (o["limite"] is not None and o["limite"] < 1) \
            or ("--retour" in vus and len(vus) > 1) \
            or (o["nuit"] and ("--appliquer" not in vus or o["limite"] is None or o["fichiers"])):
        print(__doc__.split("Modes :")[1].split("Avant CHAQUE")[0], file=sys.stderr)
        return 2
    mode = (modes or {"--simuler"}).pop()
    if mode == "--appliquer" and o["limite"] is None and not o["fichiers"]:
        print("REFUS : --appliquer exige --limite N (ou --fichier CHEMIN) ; rien n'est fait", file=sys.stderr)
        return 2
    verrou = None
    if mode != "--simuler":
        os.makedirs(JDIR, mode=0o700, exist_ok=True)
        verrou = open(os.path.join(JDIR, ".verrou"), "w")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("un autre passage est en cours : abandon", file=sys.stderr)
            return 2
    if mode == "--retour":
        return retour(o["retour"])
    vide = {"nuit": o["nuit"], "limite": o["limite"], "corriges": 0, "deja_bons": 0, "refus": 0, "echecs": 0, "restants": None, "saute": "",
            "arret": "", "cache": "", "journal": None, "code": 0}
    cache = ""
    if o["nuit"]:                                    # la box d'abord : pendant une lecture, ni lecture des disques ni écriture
        try:
            actifs = kodi_lit()
        except Refus as r:
            print("ARRÊT : %s" % r)
            resumer(dict(vide, saute=str(r), code=1))
            return 1
        if actifs:
            print("ARRÊT : la box lit quelque chose (%s) : passage de nuit sauté, rien n'est lu ni écrit" % json.dumps(actifs)[:120])
            resumer(dict(vide, saute="la box lit", code=3))
            return 3
        cache = rafraichir_cache()
        if cache:
            print("note : cache non rafraîchi (%s) ; le passage continue sur le cache existant" % cache)
    cands, b = candidats(o)
    if o["limite"] and not o["nuit"]:
        pris = cands[:o["limite"]]
    else:
        pris = cands
    if mode == "--appliquer":
        if b["designes_inconnus"]:
            print("REFUS : fichier(s) inconnu(s) de Radarr et de Sonarr : %s" % " ; ".join(b["designes_inconnus"]), file=sys.stderr)
            return 1
        if not pris:
            sys.stdout.write(bilan(cands, b, o))
            print("rien à corriger")
            resumer(dict(vide, restants=None if o["fichiers"] else 0, cache=cache))
            return 0
        return appliquer(pris, o, None if o["fichiers"] else len(cands), cache)
    sys.stdout.write(bilan(cands, b, o))
    if "--resume" not in vus:
        print("\nCE QUI CHANGERAIT, fichier par fichier%s :" % (" (les %d premiers : --limite)" % len(pris) if o["limite"] else ""))
        for c in pris:
            print(ligne(c))
            if o["fichiers"]:                       # fichier désigné : plan tiré de l'en-tête réel, commande exacte
                print("    commande : " + " ".join(shlex.quote(x) for x in commande(c["hote"], c["plan"]["changements"])))
    print("\n[simulation] rien n'a été écrit ; %s" % (
        "seul l'en-tête des fichiers désignés a été lu (mkvmerge -J)" if o["fichiers"] else "aucune vidéo n'a été lue"))
    return 0


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
