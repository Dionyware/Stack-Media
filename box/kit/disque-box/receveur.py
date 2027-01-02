#!/usr/bin/python3
"""receveur.py : côté box de « Copier sur la box ». Posé dans /storage/.config/disque-box/ ; appelé par la station, une commande à la fois, avec python3 -I.
Contrat : plan/copie-source-box-20261229/INTERFACE.md § 1 et 2, FORMAT-DEMANDES.md § 4, 5, 6, 9 (version 1). Fiche : plan/am6b/COPIE-BOX.md.

  inventaire                                                       relevé version 1 des disques (lecture seule)
  preparer --uuid U --id ID --taille N --plus-gros M [--simuler]   contrôles, essai d'écriture, .station/arrivee ; rend « reprise »
  recevoir --uuid U --id ID --offset O --taille N [--annexe K]     flux de l'entrée standard -> .station/arrivee/<ID>.part (ou l'annexe K)
  somme    --uuid U --id ID                                        relit le .part entier : {taille, sha256}
  ranger   --uuid U --id ID --nom NOM --taille N --sha256 H --fiche JSON [--annexe JSON]... [--sans-nomedia] [--simuler]
  nettoyer --uuid U --id ID                                        retire ce qu'une copie abandonnée a laissé

Chaque verbe rend UNE ligne JSON. Code 0 : « ok » vrai ; 1 : « ok » faux, avec « code » et « raison » (français, affichable) ; 2 : mauvais usage.

Le disque est désigné par l'UUID de son volume, jamais par son nom. Tout s'ouvre à partir d'un descripteur de la racine du volume, dossier par
dossier, sans suivre de lien : si le disque est débranché, une écriture échoue ; elle ne peut pas tomber dans le point de montage vide.
Kodi n'est qu'interrogé (« une lecture est-elle en cours ? »). Rien n'est jamais écrasé. L'identification des disques vient du kit usb-bibliotheque."""
import argparse, contextlib, errno, fcntl, hashlib, importlib.util, json, os, re, select, signal, stat, sys, time, unicodedata
import xml.etree.ElementTree as ET

RACINE = os.environ.get('DISQUE_BOX_RACINE', '')         # essais hors box seulement
KIT = RACINE + '/storage/.config/usb-bibliotheque'
RUN = RACINE + '/run/disque-box'                         # en-cours : lu par « Éjecter » et usb-bibliotheque ; verrou : tenu tant qu'un verbe travaille
MARGE = 20 * 10 ** 9                                     # toujours libres sur le disque
FAT_MAX = 4294967295
POINT = 512 << 20                                        # un point de reprise (fsync) tous les 512 Mio
BLOC = 1 << 20
SILENCE = 120                                            # flux muet : tenu pour coupé
INVENTAIRE_MAX = 2 * 10 ** 6                             # la station refuse au-delà
INVENTAIRE_VISE = 1500000                                # visé ici : la station ajoute encore les titres
ENTREES_MAX, PROFONDEUR, RELEVE_S = 20000, 4, 20         # bornes du relevé d'un disque ; dépassées : « fichiers_complets » faux
CONTENU_MAX = 64 << 10
ETATS = ('en_cours', 'verifie', 'retrait_en_cours', 'retire')
RX_UUID = re.compile(r'(?:uuid:)?([0-9A-Za-z-]{4,64})')
RX_ID = re.compile(r'\d{8}-\d{6}-[0-9a-f]{6,8}')         # id de la demande (6) ou du manifeste (8)
RX_SHA = re.compile(r'[0-9a-f]{64}')
INTERDITS = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
RESERVES = {'CON', 'PRN', 'AUX', 'NUL'} | {'%s%d' % (p, i) for p in ('COM', 'LPT') for i in range(1, 10)}
DOSSIER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FICHIER = os.O_NOFOLLOW | os.O_CLOEXEC
U = E = None                                             # usb-bibliotheque.py et etiquette.py du kit posé (outils())


class Refus(Exception):
    """Rien n'a été changé (sauf mention contraire dans la raison)."""
    etat = 'refus'

    def __init__(self, code, raison, **plus):
        super().__init__(raison)
        self.code, self.plus = code, plus


class Panne(Refus):
    """Anomalie pendant le travail. La source est sur la station ; le .part reste pour la reprise."""
    etat = 'erreur'


class Arret(Exception):
    """Signal reçu (liaison coupée, extinction)."""


# ------------------------------------------------------------------ outils
def outils():
    """Charge le kit usb-bibliotheque posé sur la box : montages, identité des volumes, disques.json. Exige la version qui protège les noms."""
    global U, E
    if U:
        return
    try:
        s = importlib.util.spec_from_file_location('usb_bibliotheque', KIT + '/usb-bibliotheque.py')
        u = importlib.util.module_from_spec(s)
        s.loader.exec_module(u)
        p = getattr(u, 'PROTECTION_NOMS', 0)
        if type(p) is not int or p < 1:
            raise Refus('kit-ancien', 'le service des disques de la box est trop ancien : poser d\'abord les noms de disques (DISQUES-NOMS.md)')
        e = u.etiquettes()
    except (OSError, SyntaxError, ImportError, AttributeError) as x:
        raise Refus('kit-absent', 'le service des disques de la box est absent ou illisible (%s)' % type(x).__name__)
    if RACINE:
        u.MEDIA = e.MEDIA = RACINE + '/var/media'
        u.DEV = e.DEV = RACINE + '/dev/'
        u.MOUNTINFO = e.MOUNTINFO = RACINE + '/mountinfo'
        u.PAR_UUID = e.PAR_UUID = RACINE + '/by-uuid'
        e.SYS = RACINE + '/sys'
        u.PROFIL = RACINE + '/storage/.kodi/userdata/profiles/home'
        u.ETAT, u.DISQUES, u.RENOMMAGE = KIT + '/etat.json', KIT + '/disques.json', KIT + '/renommage-en-cours.json'
        u.RPC = ('127.0.0.1', int(os.environ.get('DISQUE_BOX_PORT', '1')))
    U, E = u, e


def cle(t):
    """Clé de comparaison d'un nom ou d'un chemin, sans casse ni forme Unicode. Identique à cle_nom() de scripts/copie-source.py."""
    return unicodedata.normalize('NFC', unicodedata.normalize('NFKD', t).casefold())


def id_copie(disque, chemin):
    """Identité d'une copie au registre. Identique à id_copie() de scripts/copie-source.py."""
    return hashlib.sha256(('%s\0%s' % (disque.lower(), cle(chemin))).encode()).hexdigest()[:16]


def go(n):
    return ('%.2f Go' % (n / 1e9)).replace('.', ',')


def entier(x):
    return isinstance(x, int) and not isinstance(x, bool) and x >= 0


def kodi_lit():
    """Lecture en cours (pause comprise) ? Kodi arrêté : non. Réponse illisible ou trop lente : oui, dans le doute."""
    try:
        r = U.Rpc()
    except ConnectionRefusedError:
        return False
    except OSError:
        return True
    try:
        return r.appel('Player.GetActivePlayers', delai=5) != []
    except Exception:
        return True
    finally:
        r.fermer()


def pas_de_lecture():
    if kodi_lit():
        raise Refus('lecture', 'la box lit une vidéo')


def composante_ok(c):
    try:
        return bool(c) and c not in ('.', '..') and not INTERDITS.search(c) and c[0] != ' ' and c[-1] not in ' .' and len(c.encode()) <= 255 \
            and c.split('.')[0].strip().upper() not in RESERVES
    except UnicodeEncodeError:
        return False


def decouper(nom):
    """« Films/<dossier>/<fichier> » -> les trois composantes ; Refus sinon."""
    p = nom.split('/') if isinstance(nom, str) else []
    if p and p[0] == 'Séries':
        raise Refus('serie', 'seul le film est ouvert au premier lot (D3) : les épisodes et saisons viendront ensuite')
    if len(p) != 3 or p[0] != 'Films' or not all(composante_ok(c) for c in p) or unicodedata.normalize('NFC', nom) != nom:
        raise Refus('chemin', 'nom refusé : attendu « Films/Titre (Année)/fichier », sans caractère interdit')
    return p


# ------------------------------------------------------------------ disques connus
def disques():
    """Volumes de disques.json (choix par UUID, écrits par usb-bibliotheque), lus et jamais écrits."""
    vu = False
    for p in (U.DISQUES, U.DISQUES + '.bak'):
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            if isinstance(d['volumes'], dict) and all(isinstance(v, dict) for v in d['volumes'].values()):
                return d['volumes']
            vu = True
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            vu = True
    if vu:
        raise Refus('disques-illisibles', 'la liste des disques connus de la box est illisible')
    return {}


def fiche_disque(D, uuid):
    return next((v for k, v in D.items() if uuid and k.lower() == uuid.lower()), {})


def statut(f):
    return {'connu': 'connu', 'choix': 'connu', 'refus': 'refuse', 'sans-reponse': 'question'}.get(f.get('statut'), 'nouveau')


def sources_kodi(nom, f):
    """Dossiers de ce disque enregistrés dans Kodi, relatifs au volume ('' : la racine) ; None si l'on ne peut pas le savoir."""
    noms = {n for n in (nom, f.get('label'), f.get('nom')) if n}
    chemins, rel = [], {s.get('rel', '') for s in f.get('sources', []) if isinstance(s, dict)}
    try:
        with open(U.ETAT, encoding='utf-8') as h:
            etat = json.load(h)
        chemins += [c for n in noms for c in etat.get(n, {}).get('sources', [])]
        for x in (U.PROFIL + '/sources.xml', os.path.dirname(os.path.dirname(U.PROFIL)) + '/sources.xml'):
            if os.path.exists(x):
                chemins += [p.text or '' for p in ET.parse(x).iter('path')]
        for c in chemins:
            for n in noms:
                b = '%s/%s' % (E.MEDIA, n)
                if c.rstrip('/') == b or c.startswith(b + '/'):
                    rel.add(c[len(b):].strip('/'))
    except (OSError, ValueError, AttributeError, TypeError, ET.ParseError):
        return None
    return rel


def montes():
    """Volumes USB montés sous /var/media : [(dossier, périphérique, lecture seule, système, UUID)] ; système et UUID vides si illisibles."""
    try:
        M = E.montages()
    except (OSError, ValueError, IndexError):
        raise Refus('montages', 'les montages de la box sont illisibles')
    fixes = [E.disque_de(m[1]) for m in M if m[0] in ('/flash', '/storage')]
    if len(fixes) < 2 or not all(fixes):                 # démarrage non identifié : dans le doute, aucun disque
        raise Refus('demarrage', 'le disque de démarrage de la box n\'est pas identifié : par prudence, aucun disque n\'est utilisé')
    out = []
    for p, dev, ro in M:
        d = E.disque_de(dev)
        if os.path.dirname(p) != E.MEDIA or os.path.realpath(p) != os.path.realpath(E.MEDIA) + '/' + os.path.basename(p) \
                or not re.fullmatch(re.escape(E.DEV) + r'sd[a-z]+\d*', dev) or not d or d in fixes or not re.search(r'/usb\d+/', d) \
                or [m[0] for m in M if m[1] == dev] != [p] or [m[1] for m in M if m[0] == p] != [dev]:
            continue
        try:
            fs, vid = E.identite(dev)
        except OSError:
            fs, vid = '', ''
        out.append((p, dev, ro, {'ext': 'ext4'}.get(fs, fs), vid))
    return out


class Volume:
    """Un disque, retrouvé par l'UUID, tenu par un descripteur de sa racine."""
    def __init__(self, uuid):
        L = [m for m in montes() if m[4] and m[4].lower() == uuid.lower()]
        if not L:
            raise Refus('disque-absent', 'disque absent')
        if len(L) > 1:
            raise Refus('disque-double', 'deux disques branchés portent le même identifiant : en débrancher un')
        self.point, self.dev, self.ro, self.fs, self.uuid = L[0]
        self.nom, self.fds = os.path.basename(self.point), []
        self.racine = self.garder(os.open(self.point, DOSSIER))
        s = os.fstat(self.racine)
        self.marque = s.st_dev, s.st_ino
        try:
            self.verifier()
        except Refus:
            self.fermer()
            raise

    def garder(self, fd):
        self.fds.append(fd)
        return fd

    def fermer(self):
        while self.fds:
            try:
                os.close(self.fds.pop())
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.fermer()

    # -------------------------------------------------------------- identité
    def verifier(self):
        """Le disque est-il toujours monté ici, en écriture, et est-ce bien le même ? À appeler avant chaque écriture importante."""
        try:
            m = [x for x in E.montages() if x[0] == self.point]
            s, f = os.stat(self.point), os.fstat(self.racine)
            bon = len(m) == 1 and m[0][1] == self.dev and (s.st_dev, s.st_ino) == (f.st_dev, f.st_ino) == self.marque and E.identite(self.dev)[1] == self.uuid
        except (OSError, ValueError, IndexError):
            bon = False
        if not bon:
            raise Panne('disque-retire', 'le disque « %s » a été débranché' % self.nom)
        if m[0][2] and not self.ro:
            raise Panne('lecture-seule', 'le disque « %s » est passé en lecture seule' % self.nom)

    def ecrivable(self):
        if self.ro:
            raise Refus('lecture-seule', 'disque en lecture seule')
        if U.renommage_interrompu(self.uuid, self.nom):
            raise Refus('renommage', 'le changement de nom de ce disque a été interrompu : le reprendre d\'abord')

    def autorise(self):
        """Toutes les conditions pour RECEVOIR une copie (FORMAT-DEMANDES.md § 4, règle 4)."""
        self.ecrivable()
        p = getattr(U, 'COPIES_BOX', 0)
        if type(p) is not int or p < 1:                  # une version d'avant enregistrerait la racine du disque et l'analyserait pendant la copie
            raise Refus('kit-ancien', 'le service des disques de la box ne sait pas encore recevoir des copies : poser d\'abord sa nouvelle version')
        f = fiche_disque(disques(), self.uuid)
        s = statut(f)
        if s != 'connu':
            raise Refus('statut', 'disque « %s » : il faut d\'abord un oui (question sur la box)' % s)
        if f.get('copies') is not True:
            raise Refus('copies', 'copies non autorisées sur ce disque : il faut d\'abord un oui (question sur la box)')
        r = sources_kodi(self.nom, f)
        if r is None or '' in r or self.autres_dossiers():
            raise Refus('source-racine', 'ce disque doit d\'abord être rangé')

    def autres_dossiers(self):
        """« Movies », « Cinéma »… à la racine : usb-bibliotheque n'enregistre qu'UN dossier de films, « Films » ferait sortir l'autre."""
        return [n for n in os.listdir(self.racine) if U.norm(n) in U.NOMS_FILMS and cle(n) != cle('Films')]

    # -------------------------------------------------------------- place
    def libre(self):
        s = os.fstatvfs(self.racine)
        return s.f_bavail * s.f_frsize

    def place(self, besoin, rendu=0):
        """Refus s'il ne restait pas 20 Go libres après avoir écrit `besoin` octets ; `rendu` : octets libérés avant."""
        l = self.libre() + rendu
        if l - besoin < MARGE:
            raise Refus('place', 'place insuffisante sur le disque %s : %s à copier, %s libres, %s doivent rester libres' % (self.nom, go(besoin), go(l), go(MARGE)))

    def fat(self, taille):
        if self.fs == 'vfat' and taille > FAT_MAX:
            raise Refus('fat32', 'disque en FAT32 : un fichier de plus de 4 Go ne peut pas y être écrit')

    # -------------------------------------------------------------- dossiers et fichiers
    def trouver(self, parent, nom):
        """Nom réel de l'entrée de ce dossier qui se lit comme `nom`, '' si aucune."""
        L = [n for n in os.listdir(parent) if cle(n) == cle(nom)]
        if len(L) > 1:
            raise Refus('nom-double', 'le disque porte deux fois le nom « %s », à la casse près' % nom)
        return L[0] if L else ''

    def ouvrir(self, parent, nom, creer=False):
        """Descripteur du sous-dossier ; None s'il n'existe pas et que creer est faux. Jamais à travers un lien ni vers un autre volume."""
        reel = self.trouver(parent, nom)
        if not reel:
            if not creer:
                return None
            self.verifier()
            os.mkdir(nom, 0o755, dir_fd=parent)
            synchroniser(parent)
            reel = nom
        try:
            fd = self.garder(os.open(reel, DOSSIER, dir_fd=parent))
        except OSError as e:
            if e.errno in (errno.ELOOP, errno.ENOTDIR):
                raise Refus('chemin', '« %s » est un lien ou un fichier, pas un dossier' % reel)
            raise
        if os.fstat(fd).st_dev != self.marque[0]:
            raise Refus('chemin', '« %s » est sur un autre volume' % reel)
        return fd

    def station(self, creer=False):
        return self.ouvrir(self.racine, '.station', creer)

    def arrivee(self, creer=False):
        s = self.station(creer)
        a = None if s is None else self.ouvrir(s, 'arrivee', creer)
        if creer and taille_de(a, '.nomedia') is None:
            ecrire_petit(a, '.nomedia', b'')
        return a

    # -------------------------------------------------------------- miroir du registre
    def miroir(self):
        s = self.station()
        o = lire_petit(s, 'registre.json', 32 << 20) if s is not None else None
        if o is None:
            return {'version': 1, 'copies': {}}
        try:
            d = json.loads(o)
            bon = d['version'] == 1 and all(isinstance(e['disque'], str) and isinstance(e['chemin'], str) and entier(e['taille']) and e['etat'] in ETATS
                                            and k == id_copie(e['disque'], e['chemin']) for k, e in d['copies'].items())
        except (ValueError, KeyError, TypeError, AttributeError):
            bon = False
        if not bon:
            raise Refus('miroir-illisible', 'le registre des copies du disque « %s » est illisible : rien n\'y est écrit' % self.nom)
        return d

    def ecrire_miroir(self, d):
        self.verifier()
        ecrire_petit(self.station(True), 'registre.json', json.dumps(d, ensure_ascii=False, indent=1).encode())


def synchroniser(fd):
    """fsync d'un dossier ; EINVAL : ce système de fichiers ne le propose pas."""
    try:
        os.fsync(fd)
    except OSError as e:
        if e.errno != errno.EINVAL:
            raise


def taille_de(parent, nom):
    """Taille d'un vrai fichier ; None s'il n'existe pas ; Refus si c'est autre chose."""
    try:
        s = os.stat(nom, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(s.st_mode):
        raise Refus('chemin', '« %s » n\'est pas un fichier ordinaire' % nom)
    return s.st_size


def ecrire_tout(fd, o):
    o = memoryview(o)
    while o:
        o = o[os.write(fd, o):]


def ecrire_petit(parent, nom, octets):
    """Fichier de service (jamais une vidéo) : écrit à côté, fsync, renommé, dossier fsync."""
    fd = os.open(nom + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC | FICHIER, 0o644, dir_fd=parent)
    try:
        ecrire_tout(fd, octets)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(nom + '.new', nom, src_dir_fd=parent, dst_dir_fd=parent)
    synchroniser(parent)


def lire_petit(parent, nom, maxi=1 << 20):
    if taille_de(parent, nom) is None:
        return None
    fd = os.open(nom, os.O_RDONLY | FICHIER, dir_fd=parent)
    with os.fdopen(fd, 'rb') as f:
        return f.read(maxi)


def lire_json(parent, nom):
    o = lire_petit(parent, nom)
    if o is None:
        return None
    try:
        d = json.loads(o)
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def effacer(parent, nom):
    try:
        os.unlink(nom, dir_fd=parent)
        return True
    except FileNotFoundError:
        return False


def empreinte(parent, nom, pas=lambda: None):
    """(taille, sha256) relus sur le disque, pas dans la mémoire de la box ; pas() est appelé tous les 512 Mio."""
    fd = os.open(nom, os.O_RDONLY | FICHIER, dir_fd=parent)
    try:
        os.fsync(fd)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        h, n, suivant = hashlib.sha256(), 0, POINT
        while True:
            o = os.read(fd, 4 << 20)
            if not o:
                return n, h.hexdigest()
            h.update(o)
            n += len(o)
            if n >= suivant:
                pas()
                suivant += POINT
    finally:
        os.close(fd)


def renommer_sans_ecraser(sp, s, dp, d):
    """renameat2(RENAME_NOREPLACE) : le noyau refuse si le nom existe. Non géré par ce système de fichiers (ntfs-3g) : os.rename, le nom ayant
    été cherché juste avant, sous le verrou."""
    try:
        import ctypes
        f = ctypes.CDLL(None, use_errno=True).renameat2
    except (ImportError, OSError, AttributeError):
        f = None
    if f:
        if f(sp, os.fsencode(s), dp, os.fsencode(d), 1) == 0:
            return
        n = ctypes.get_errno()
        if n not in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP):
            raise OSError(n, os.strerror(n), d)
    os.rename(s, d, src_dir_fd=sp, dst_dir_fd=dp)


def deplacer(v, sp, s, dp, d):
    v.verifier()
    pris = v.trouver(dp, d)
    if pris:
        raise nom_pris(pris)
    try:
        renommer_sans_ecraser(sp, s, dp, d)
    except FileExistsError:
        raise nom_pris(d)
    synchroniser(dp)
    synchroniser(sp)


def nom_pris(n):
    return Refus('nom-pris', 'nom déjà pris sur le disque (%s) : jamais d\'écrasement' % n)


# ------------------------------------------------------------------ marqueur
@contextlib.contextmanager
def marqueur(verbe, uuid, id_):
    """Une seule opération à la fois. /run/disque-box/en-cours dit laquelle ; il ne vaut que tant que « verrou » est tenu (voir en_cours())."""
    os.makedirs(RUN, exist_ok=True)
    f = os.open(RUN + '/verrou', os.O_RDWR | os.O_CREAT | FICHIER, 0o644)
    try:
        for n in range(20):
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.1)
        else:
            raise Refus('occupe', 'une autre opération est en cours sur un disque de la box')
        try:
            with open(RUN + '/en-cours.new', 'w', encoding='utf-8') as h:
                json.dump({'verbe': verbe, 'disque': 'uuid:' + uuid, 'id': id_, 'pid': os.getpid(), 'depuis': int(time.time())}, h)
            os.replace(RUN + '/en-cours.new', RUN + '/en-cours')
            yield
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(RUN + '/en-cours')
    finally:
        os.close(f)


def en_cours():
    """Contenu du marqueur si un verbe travaille en ce moment, sinon None. Un marqueur laissé par un arrêt brutal (verrou libre) ne compte pas."""
    if not os.path.exists(RUN + '/en-cours'):
        return None
    try:
        f = os.open(RUN + '/verrou', os.O_RDONLY | FICHIER)
    except FileNotFoundError:
        return None
    try:
        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return None
    except BlockingIOError:
        try:
            with open(RUN + '/en-cours', encoding='utf-8') as h:
                return json.load(h)
        except (OSError, ValueError):
            return {}
    finally:
        os.close(f)


# ------------------------------------------------------------------ inventaire
def relever(v, f):
    """-> (périmètre, fichiers, complet). Vidéos seulement, dans Films, Séries et les dossiers déjà enregistrés dans Kodi ; rien d'autre n'est ouvert."""
    fin, vus, bilan, fichiers = time.monotonic() + RELEVE_S, 0, True, []
    src = sources_kodi(v.nom, f)
    if src is None:
        src, bilan = set(), False
    exclus = {cle(x) for x in f.get('exclus', []) if isinstance(x, str)}

    def lister(fd, prefixe, reste):
        nonlocal vus, bilan
        with os.scandir(fd) as it:
            entrees = list(it)
        for e in entrees:
            vus += 1
            if vus > ENTREES_MAX or time.monotonic() > fin:
                bilan = False
                return
            ch = prefixe + e.name
            if e.name.startswith('.') or U.DOSSIERS_SYSTEME.match(e.name) or e.is_symlink():
                continue
            try:
                e.name.encode()
            except UnicodeEncodeError:
                bilan = False
                continue
            if cle(ch) in exclus:                        # dossier écarté par le propriétaire : pas ouvert, donc pas relevé
                bilan = False
            elif e.is_dir(follow_symlinks=False):
                if not reste:
                    bilan = False
                    continue
                d = v.ouvrir(fd, e.name)
                if d is not None:
                    lister(d, ch + '/', reste - 1)
                    v.fds.remove(d)
                    os.close(d)
            elif os.path.splitext(e.name)[1].lower() in U.EXT_VIDEO:
                s = e.stat(follow_symlinks=False)
                fichiers.append({'chemin': ch, 'taille': s.st_size, 'modifie': int(s.st_mtime)})

    if '' in src:
        perimetre = ['.']
        dossiers = [(v.racine, '')]
    else:
        perimetre, dossiers = [], []
        for r in ['Films', 'Séries'] + sorted(src):
            if any(cle(r) == cle(p) or cle(r).startswith(cle(p) + '/') for p in perimetre):
                continue
            fd, reel = v.racine, []
            for c in r.split('/'):
                n = v.trouver(fd, c)
                fd = v.ouvrir(fd, n) if n else None
                reel.append(n or c)
                if fd is None:
                    break
            perimetre.append('/'.join(reel) if fd is not None else r)
            if fd is not None:
                dossiers.append((fd, perimetre[-1] + '/'))
    for fd, prefixe in dossiers:
        try:
            lister(fd, prefixe, PROFONDEUR)
        except (OSError, Refus):
            bilan = False
    v.verifier()
    return perimetre, fichiers, bilan


def epoque(t):
    try:
        return int(time.mktime(time.strptime(t, '%Y-%m-%d %H:%M:%S')))
    except (ValueError, TypeError, OverflowError):
        return None


def inventaire():
    D, L, vus, la = disques(), [], set(), montes()
    maintenant = int(time.time())
    for p, dev, ro, fs, vid in la:
        f, unique = fiche_disque(D, vid), bool(vid) and sum(m[4].lower() == vid.lower() for m in la) == 1
        d = {'id': 'uuid:' + vid if unique else None, 'nom': os.path.basename(p), 'montage': p, 'present': True, 'systeme': fs or 'inconnu', 'ecriture': not ro,
             'taille': None, 'libre': None, 'statut': statut(f), 'copies': unique and f.get('copies') is True, 'source_racine': True, 'vu_le': maintenant,
             'perimetre': [], 'fichiers_complets': False, 'fichiers': []}
        if vid:
            vus.add(vid.lower())
        if unique:
            try:
                with Volume(vid) as v:
                    s = os.fstatvfs(v.racine)
                    d['taille'], d['libre'] = s.f_blocks * s.f_frsize, s.f_bavail * s.f_frsize
                    r = sources_kodi(v.nom, f)
                    d['source_racine'] = r is None or '' in r or bool(v.autres_dossiers())
                    d['perimetre'], d['fichiers'], d['fichiers_complets'] = relever(v, f)
            except Panne:                                # retiré pendant le relevé
                d.update(present=False, ecriture=False, taille=None, libre=None, vu_le=maintenant, perimetre=[], fichiers=[], fichiers_complets=False)
            except (OSError, Refus):
                d.update(ecriture=False, perimetre=[], fichiers=[], fichiers_complets=False)
        L.append(d)
    for vid, f in D.items():
        if vid.lower() not in vus and RX_UUID.fullmatch(vid):
            r = sources_kodi(None, f)
            L.append({'id': 'uuid:' + vid, 'nom': f.get('label'), 'montage': None, 'present': False, 'systeme': 'inconnu', 'ecriture': False, 'taille': None, 'libre': None,
                      'statut': statut(f), 'copies': f.get('copies') is True, 'source_racine': r is None or '' in r, 'vu_le': epoque(f.get('vu')),
                      'perimetre': [], 'fichiers_complets': False, 'fichiers': []})
    out = {'version': 1, 'releve': maintenant, 'box': os.uname().nodename, 'lecture_en_cours': kodi_lit(), 'disques': L}
    alleger(out)
    if len(en_ligne(out)) > INVENTAIRE_MAX:
        raise Refus('inventaire-trop-gros', 'relevé de la box trop gros (plus de 2 Mo) : fichier entier refusé, rien n\'en est déduit (aucun disque n\'est tenu pour vide)')
    return out


def alleger(out):
    """Relevé trop gros : la plus longue liste est coupée de moitié, les films d'abord gardés, et dite incomplète. Une liste n'est jamais vidée."""
    while len(en_ligne(out)) > INVENTAIRE_VISE:
        d = max(out['disques'], key=lambda d: len(d['fichiers']), default={'fichiers': []})
        if len(d['fichiers']) < 2:
            return
        d['fichiers'].sort(key=lambda f: (not cle(f['chemin']).startswith('films/'), f['chemin']))
        d['fichiers'], d['fichiers_complets'] = d['fichiers'][:len(d['fichiers']) // 2], False


# ------------------------------------------------------------------ preparer, recevoir, somme
def nom_part(id_, annexe=0):
    return '%s.a%d.part' % (id_, annexe) if annexe else id_ + '.part'


def point_lu(a, part):
    """Octets sûrs de ce .part : au dernier point fsyncé, jamais plus que sa taille."""
    o, t = lire_petit(a, part + '.point', 32), taille_de(a, part)
    return min(int(o), t) if o and o.isdigit() and t is not None else 0


def preparer(v, id_, taille, plus_gros, simuler=False):
    pas_de_lecture()
    v.autorise()
    if not 0 < plus_gros <= taille:
        raise Refus('usage', 'tailles incohérentes')
    v.fat(plus_gros)
    a = v.arrivee()
    parts = [n for n in os.listdir(a) if n.endswith('.part')] if a is not None else []
    v.place(taille, sum(taille_de(a, n) or 0 for n in parts if n.startswith(id_ + '.')))
    if not simuler:
        a = v.arrivee(True)
        essai, o = id_ + '.essai', os.urandom(4096)
        v.verifier()
        try:
            ecrire_petit(a, essai, o)
            if empreinte(a, essai)[1] != hashlib.sha256(o).hexdigest():
                raise Panne('essai', 'essai d\'écriture raté : le disque ne rend pas ce qu\'on lui écrit')
        finally:
            effacer(a, essai + '.new')
            effacer(a, essai)
            synchroniser(a)
    return {'disque': 'uuid:' + v.uuid, 'nom': v.nom, 'systeme': v.fs, 'libre': v.libre(), 'reprise': point_lu(a, nom_part(id_)) if a is not None else 0,
            'restes': sorted({n.split('.')[0] for n in parts} - {id_}), **({'simulation': True} if simuler else {})}


def lire_flux(flux, maxi):
    """(octets, motif) ; motif 'flux-ferme' ou 'silence' quand il n'y a plus rien à attendre."""
    o = bytearray()
    while len(o) < maxi:
        if not select.select([flux], [], [], SILENCE)[0]:
            return o, 'silence'
        b = os.read(flux, maxi - len(o))
        if not b:
            return o, 'flux-ferme'
        o += b
    return o, ''


def recevoir(v, id_, offset, taille, annexe=0, flux=0):
    pas_de_lecture()
    v.autorise()
    v.fat(taille)
    a, part = v.arrivee(), nom_part(id_, annexe)
    if a is None:
        raise Refus('pas-prepare', 'disque non préparé pour cette copie')
    if offset > taille:
        raise Refus('usage', 'reprise au-delà de la taille du fichier')
    avant, sur = taille_de(a, part), point_lu(a, part)
    if offset > sur:
        raise Refus('reprise', 'reprise impossible à cet octet : %d octets sûrs sur le disque' % sur, reprise=sur)
    v.place(taille - offset, (avant or 0) - offset)
    v.verifier()
    if not annexe:
        effacer(a, id_ + '.somme')                       # le fichier change : la relecture d'avant ne vaut plus rien
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | FICHIER, 0o644, dir_fd=a)
    pos = dernier = offset

    def poser_point():
        nonlocal dernier
        v.verifier()
        os.fsync(fd)
        ecrire_petit(a, part + '.point', b'%d' % pos)
        dernier = pos

    try:
        ecrire_petit(a, part + '.point', b'%d' % offset)     # d'abord le point, puis la coupe : le point ne dépasse jamais ce qui est sûr
        os.ftruncate(fd, offset)
        os.lseek(fd, offset, os.SEEK_SET)
        motif, erreur = '', None
        try:
            while pos < taille and not motif:
                o, motif = lire_flux(flux, min(BLOC, taille - pos))
                while o:
                    n = os.write(fd, o)
                    del o[:n]
                    pos += n
                if pos - dernier >= POINT:
                    poser_point()
                    v.place(taille - pos)
                    if pos < taille and kodi_lit():
                        motif = 'lecture'
            if pos == taille and not motif and select.select([flux], [], [], 2)[0] and os.read(flux, 1):
                erreur = Panne('flux-trop-long', 'le flux dépasse la taille annoncée')
        except (OSError, Refus, Arret) as e:
            erreur = e
        try:
            poser_point()                                # coupure, pause ou panne : tout ce qui est écrit devient un point de reprise
        except (OSError, Refus) as e:
            erreur = e if isinstance(e, Refus) or erreur is None else erreur
    finally:
        os.close(fd)
    if erreur:
        erreur.reprise = dernier
        if isinstance(erreur, Refus):
            erreur.etat = 'erreur'                       # des octets ont pu être écrits : ce n'est plus un simple refus
        raise erreur
    return {'taille': pos, 'complet': pos == taille, 'motif': motif if pos < taille else ''}


def somme(v, id_):
    pas_de_lecture()
    v.ecrivable()
    a = v.arrivee()
    part = nom_part(id_)
    if a is None or taille_de(a, part) is None:
        raise Refus('pas-recu', 'aucun fichier reçu sous cet identifiant')

    def pas():
        v.verifier()
        pas_de_lecture()
    n, h = empreinte(a, part, pas)
    v.verifier()
    ecrire_petit(a, id_ + '.somme', json.dumps({'taille': n, 'sha256': h, 'mtime_ns': os.stat(part, dir_fd=a).st_mtime_ns}).encode())
    return {'taille': n, 'sha256': h}


# ------------------------------------------------------------------ ranger
def json_dict(t, quoi):
    try:
        d = json.loads(t)
        t.encode()
        if isinstance(d, dict):
            return d
    except (ValueError, UnicodeEncodeError):
        pass
    raise Refus('usage', '%s : objet JSON attendu' % quoi)


def lire_annexes(textes, parts):
    """[{n, nom, taille, sha256, contenu (octets ou None)}] à partir de {n, nom_propose, taille, sha256[, contenu]} ; Refus au premier défaut."""
    out, base = [], os.path.splitext(parts[2])[0]
    for t in textes:
        d = json_dict(t, 'annexe')
        q = decouper(d.get('nom_propose'))
        c = d.get('contenu')
        c = c.encode() if isinstance(c, str) else None
        if q[:2] != parts[:2] or not entier(d.get('taille')) or not RX_SHA.fullmatch(str(d.get('sha256'))) or not entier(d.get('n')) or not 0 < d['n'] < 100:
            raise Refus('annexe', 'annexe refusée : dossier, numéro, taille ou empreinte')
        if q[2].lower().endswith('.nfo') and q[2] != base + '.nfo':
            raise Refus('annexe', 'le .nfo doit porter exactement le nom de la vidéo')
        if c is not None and (len(c) > CONTENU_MAX or (len(c), hashlib.sha256(c).hexdigest()) != (d['taille'], d['sha256'])):
            raise Refus('annexe', 'annexe refusée : son contenu ne correspond pas à son empreinte')
        out.append({'n': d['n'], 'nom': q[2], 'taille': d['taille'], 'sha256': d['sha256'], 'contenu': c})
    if len({cle(x['nom']) for x in out} | {cle(parts[2]), '.nomedia'}) != len(out) + 2 or len({x['n'] for x in out}) != len(out):
        raise Refus('annexe', 'deux fichiers de la copie portent le même nom ou le même numéro')
    return out


def lire_fiche(t):
    d = json_dict(t, 'fiche')
    if not (entier(d.get('tmdb')) and d['tmdb'] and isinstance(d.get('titre_fr'), str) and d['titre_fr'].strip()):
        raise Refus('usage', 'fiche : « tmdb » et « titre_fr » attendus')
    return {'tmdb': d['tmdb'], 'ids': d['ids'] if isinstance(d.get('ids'), dict) else {}, **{k: d[k] if isinstance(d.get(k), str) else None for k in ('titre', 'titre_fr', 'titre_origine', 'manifeste')}}


def ranger(v, id_, nom, taille, sha, fiche, annexes, nomedia=True, simuler=False):
    p = decouper(nom)
    fiche, A = lire_fiche(fiche), lire_annexes(annexes, p)
    pas_de_lecture()
    v.autorise()
    M, a = v.miroir(), v.arrivee()
    k, part, journal = id_copie('uuid:' + v.uuid, nom), nom_part(id_), id_ + '.rangement'
    if a is None:
        raise Refus('pas-prepare', 'disque non préparé pour cette copie')
    J = lire_json(a, journal)
    if J is not None and (J.get('nom'), J.get('taille'), J.get('sha256')) != (nom, taille, sha):
        raise Refus('autre-rangement', 'cette copie a commencé à être rangée sous un autre nom')
    films = v.ouvrir(v.racine, p[0])
    dossier = v.ouvrir(films, p[1]) if films is not None else None
    en_place = v.trouver(dossier, p[2]) if dossier is not None else ''

    def terminer(deja):
        M['copies'][k] = {'id': k, 'disque': 'uuid:' + v.uuid, 'chemin': nom, 'taille': taille, 'sha256': sha, **fiche, 'source': {'taille': taille},
                          'annexes': [{'nom': x['nom'], 'taille': x['taille'], 'sha256': x['sha256']} for x in A], 'date': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                          'etat': 'verifie', 'retrait': {'station': None, 'box': None}}
        v.ecrire_miroir(M)
        balayer(a, id_)
        return {'id_copie': k, 'chemin': nom, 'taille': taille, 'sha256': sha, 'deja': deja, 'libre': v.libre()}

    if taille_de(a, part) is None:                       # renommage déjà fait : la réponse d'avant s'est perdue, ou la box s'est arrêtée juste après
        e = M['copies'].get(k) or {}
        if en_place and taille_de(dossier, en_place) == taille and (J is not None or (e.get('etat'), e.get('sha256')) == ('verifie', sha)):
            return terminer(True) if J is not None and not simuler else {'id_copie': k, 'chemin': nom, 'taille': taille, 'sha256': sha, 'deja': True, 'libre': v.libre()}
        raise Refus('pas-recu', 'aucun fichier reçu sous cet identifiant')

    S = lire_json(a, id_ + '.somme')
    s = os.stat(part, dir_fd=a, follow_symlinks=False)
    if not S or (S.get('taille'), S.get('mtime_ns')) != (s.st_size, s.st_mtime_ns):
        raise Refus('pas-relu', 'le fichier reçu n\'a pas été relu depuis sa dernière écriture (verbe somme)')
    if (S['taille'], S.get('sha256')) != (taille, sha):
        raise Panne('empreinte', 'la copie relue sur le disque est différente de la source')

    # collision, cherchée sur le disque : dossier d'un autre titre, ou fichier déjà là
    if dossier is not None and os.listdir(dossier) and not (J or {}).get('dossier_cree') \
            and not any(e['etat'] != 'retire' and e.get('tmdb') == fiche['tmdb'] and cle(e['chemin']).rpartition('/')[0] == cle(p[0] + '/' + p[1]) for e in M['copies'].values()):
        raise nom_pris(p[0] + '/' + p[1])
    if en_place:
        raise nom_pris(en_place)
    a_poser = []
    for x in A:
        la = v.trouver(dossier, x['nom']) if dossier is not None else ''
        if la:
            if taille_de(dossier, la) != x['taille'] or empreinte(dossier, la)[1] != x['sha256']:
                raise nom_pris(la)
            continue                                     # même contenu : seconde édition du film, ou reprise
        if x['contenu'] is None and (taille_de(a, nom_part(id_, x['n'])) is None or empreinte(a, nom_part(id_, x['n'])) != (x['taille'], x['sha256'])):
            raise Refus('annexe', 'annexe %d (%s) pas reçue, ou différente de la source' % (x['n'], x['nom']))
        a_poser.append(x)
    v.fat(max([taille] + [x['taille'] for x in A]))
    v.place(sum(x['taille'] for x in a_poser if x['contenu'] is not None))
    if simuler:
        return {'id_copie': k, 'chemin': nom, 'taille': taille, 'sha256': sha, 'deja': False, 'libre': v.libre(), 'simulation': True}

    v.verifier()
    J = J or {'nom': nom, 'taille': taille, 'sha256': sha, 'dossier_cree': dossier is None, 'nomedia': nomedia and dossier is None,
              'annexes': [{'nom': x['nom'], 'taille': x['taille'], 'sha256': x['sha256']} for x in a_poser]}
    ecrire_petit(a, journal, json.dumps(J, ensure_ascii=False).encode())
    films = films if films is not None else v.ouvrir(v.racine, p[0], True)
    dossier = dossier if dossier is not None else v.ouvrir(films, p[1], True)
    if J.get('nomedia') and taille_de(dossier, '.nomedia') is None:
        ecrire_petit(dossier, '.nomedia', b'')           # avant tout le reste : Kodi garde la seule fiche de la station
    for x in a_poser:
        if x['contenu'] is not None:
            ecrire_petit(a, nom_part(id_, x['n']), x['contenu'])
        deplacer(v, a, nom_part(id_, x['n']), dossier, x['nom'])
    v.place(0)
    deplacer(v, a, part, dossier, p[2])                  # la vidéo en dernier
    return terminer(False)


def balayer(a, id_):
    """Retire de .station/arrivee tout ce qui porte cet identifiant, le journal en dernier."""
    L = sorted((n for n in os.listdir(a) if re.fullmatch(re.escape(id_) + r'\.((a\d+\.)?part(\.point)?|somme|essai|rangement)(\.new)?', n)), key=lambda n: '.rangement' in n)
    for n in L:
        effacer(a, n)
    synchroniser(a)
    return L


def nettoyer(v, id_):
    v.ecrivable()
    a = v.arrivee()
    if a is None:
        return {'retires': []}
    J, defaits = lire_json(a, id_ + '.rangement'), []
    v.verifier()
    if J:
        p = decouper(J.get('nom'))
        films = v.ouvrir(v.racine, p[0])
        d = v.ouvrir(films, p[1]) if films is not None else None
        if d is not None:
            if taille_de(a, nom_part(id_)) is None and v.trouver(d, p[2]):
                raise Refus('deja-range', 'cette copie est déjà à sa place : relancer « ranger » pour l\'inscrire')
            defaits = retirer_annexes(d, J.get('annexes', []))
            if J.get('dossier_cree'):
                retirer_dossier(films, v.trouver(films, p[1]), d)
    return {'retires': defaits + balayer(a, id_)}


def retirer_annexes(d, annexes):
    """Retire les annexes posées par l'outil, seulement si elles sont restées telles quelles."""
    out = []
    for x in annexes:
        if composante_ok(x.get('nom')) and taille_de(d, x['nom']) == x.get('taille') and empreinte(d, x['nom'])[1] == x.get('sha256') and effacer(d, x['nom']):
            out.append(x['nom'])
    synchroniser(d)
    return out


def retirer_dossier(parent, nom, d):
    """Retire un dossier s'il n'y reste au plus que le .nomedia (.new : coupure pendant sa pose)."""
    if set(os.listdir(d)) <= {'.nomedia', '.nomedia.new'}:
        effacer(d, '.nomedia')
        effacer(d, '.nomedia.new')
        os.rmdir(nom, dir_fd=parent)
        synchroniser(parent)


# ------------------------------------------------------------------ après une lecture (appelé par plugin.video.mes.disques, aucun verbe)
def copie_lue(fichier):
    """Entrée du miroir si ce fichier est une copie de l'outil, intacte : même volume, même chemin, même taille. None sinon (vidéo personnelle, doute)."""
    try:
        outils()
        r = os.path.relpath(fichier, E.MEDIA).split('/')
        if not fichier.startswith(E.MEDIA + '/') or os.path.normpath(fichier) != fichier or len(r) != 4:
            return None
        vid = next((m[4] for m in montes() if m[0] == E.MEDIA + '/' + r[0]), '')
        if not vid:
            return None
        with Volume(vid) as v:
            e = v.miroir()['copies'].get(id_copie('uuid:' + vid, '/'.join(r[1:])))
            if not e or e['etat'] != 'verifie' or e['disque'].lower() != 'uuid:' + vid.lower() or v.ro:
                return None
            d = v.ouvrir(v.racine, r[1])
            d = v.ouvrir(d, r[2]) if d is not None else None
            n = v.trouver(d, r[3]) if d is not None else ''
            return dict(e, nom_disque=v.nom) if n and taille_de(d, n) == e['taille'] else None
    except (OSError, ValueError, Refus):
        return None


def effacer_copie(entree):
    """Efface UNE copie de l'outil et ses annexes. L'accord de la station est déjà obtenu (apres_lecture.py). -> liste des fichiers retirés ; Refus sinon.
    Le miroir passe à « retrait_en_cours » avant, à « retire » après : une coupure laisse une trace, jamais un « retire » supposé."""
    outils()
    vid = entree['disque'].partition(':')[2]
    with marqueur('effacer', vid, entree['id']), Volume(vid) as v:
        v.ecrivable()
        pas_de_lecture()
        accorder(v)
        M = v.miroir()
        e = M['copies'].get(entree['id'])
        if not e or e['etat'] != 'verifie' or (e['chemin'], e['taille'], e.get('sha256')) != (entree['chemin'], entree['taille'], entree.get('sha256')):
            raise Refus('registre', 'cette copie n\'est plus au registre du disque')
        p = decouper(e['chemin'])
        films = v.ouvrir(v.racine, p[0])
        d = v.ouvrir(films, p[1]) if films is not None else None
        n = v.trouver(d, p[2]) if d is not None else ''
        if not n or taille_de(d, n) != e['taille']:
            raise Refus('registre', 'le fichier n\'est plus celui qui avait été copié')
        date = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        e['etat'], e['retrait'] = 'retrait_en_cours', {'station': date, 'box': None}
        v.ecrire_miroir(M)
        v.verifier()
        effacer(d, n)
        synchroniser(d)
        return [n] + finir_retrait(v, M, e, films, d)


def finir_retrait(v, M, e, films, d):
    """La vidéo n'est plus là : retire ses annexes et son dossier, puis inscrit « retire ». Peut être refait après une coupure. -> annexes retirées"""
    out = []
    if d is not None:
        partages = {cle(x['nom']) for o in M['copies'].values() if o is not e and o['etat'] != 'retire' and cle(o['chemin']).rpartition('/')[0] == cle(e['chemin']).rpartition('/')[0]
                    for x in o.get('annexes', [])}       # autre édition du même film : elle garde l'affiche commune
        out = retirer_annexes(d, [x for x in e.get('annexes', []) if cle(x['nom']) not in partages])
        retirer_dossier(films, v.trouver(films, decouper(e['chemin'])[1]), d)
    r = e.get('retrait') if isinstance(e.get('retrait'), dict) else {}
    e['etat'], e['retrait'] = 'retire', {'station': r.get('station'), 'box': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    v.ecrire_miroir(M)
    return out


def accorder(v):
    """Remet le miroir d'accord avec le disque après une coupure en plein effacement (FORMAT-DEMANDES.md § 9), verrou tenu. Pour chaque « retrait_en_cours » :
    vidéo absente -> fin du retrait, « retire » ; vidéo présente avec la taille inscrite -> « verifie » ; tout autre cas (autre taille, nom en double, lien,
    dossier illisible) -> inchangé. Disque absent : on n'arrive pas ici. -> {id: nouvel état}"""
    faits = {}
    if v.ro or v.station() is None:
        return faits
    M = v.miroir()
    for k, e in M['copies'].items():
        if e['etat'] != 'retrait_en_cours' or e['disque'].lower() != 'uuid:' + v.uuid.lower():
            continue
        try:
            p = decouper(e['chemin'])
            films = v.ouvrir(v.racine, p[0])
            d = v.ouvrir(films, p[1]) if films is not None else None
            n = v.trouver(d, p[2]) if d is not None else ''
            t = taille_de(d, n) if n else None
            v.verifier()                                 # « absent » ne vaut que si le disque est toujours là
            if t is None:
                finir_retrait(v, M, e, films, d)
            elif t == e['taille']:
                e['etat'], e['retrait'] = 'verifie', {'station': None, 'box': None}
                v.ecrire_miroir(M)
            else:
                continue
            faits[k] = e['etat']
        except Panne:
            raise
        except Refus:                                    # cette copie-là reste à trancher ; les autres ne l'attendent pas
            continue
    return faits


def accorder_tous():
    """Au démarrage et au branchement d'un disque (service de « Mes disques ») : ne lit que .station, sauf s'il y a un retrait à finir. -> {id: nouvel état}
    Une lecture ou une autre opération en cours : Refus, à refaire plus tard."""
    outils()
    faits, refus = {}, None
    for vid in sorted({m[4] for m in montes() if m[4] and not m[2]}):
        try:
            with Volume(vid) as v:
                if v.station() is None or not any(e['etat'] == 'retrait_en_cours' for e in v.miroir()['copies'].values()):
                    continue
            pas_de_lecture()
            with marqueur('accorder', vid, ''), Volume(vid) as v:
                v.ecrivable()
                faits.update(accorder(v))
        except Refus as e:                               # un disque qui ne va pas n'empêche pas les autres
            refus = refus or (e if e.code in ('lecture', 'occupe') else None)
    if refus:
        raise refus
    return faits


# ------------------------------------------------------------------ ligne de commande
class Analyseur(argparse.ArgumentParser):
    def error(self, message):
        raise Refus('usage', 'commande mal formée : ' + message)


def octets(t):
    if not re.fullmatch(r'\d{1,16}', t):
        raise argparse.ArgumentTypeError('nombre attendu')
    return int(t)


def forme(rx):
    def f(t):
        if not rx.fullmatch(t):
            raise argparse.ArgumentTypeError('forme inattendue')
        return t
    return f


def analyser(argv):
    a = Analyseur(prog='receveur.py', add_help=False, allow_abbrev=False)
    s = a.add_subparsers(dest='verbe', required=True, parser_class=Analyseur)
    for n in ('inventaire', 'preparer', 'recevoir', 'somme', 'ranger', 'nettoyer'):
        q = s.add_parser(n, add_help=False, allow_abbrev=False)
        if n != 'inventaire':
            q.add_argument('--uuid', required=True, type=forme(RX_UUID))
            q.add_argument('--id', required=True, type=forme(RX_ID))
        if n in ('preparer', 'recevoir', 'ranger'):
            q.add_argument('--taille', required=True, type=octets)
        if n in ('preparer', 'ranger'):
            q.add_argument('--simuler', action='store_true')
        if n == 'preparer':
            q.add_argument('--plus-gros', required=True, type=octets)
        if n == 'recevoir':
            q.add_argument('--offset', required=True, type=octets)
            q.add_argument('--annexe', type=int, choices=range(1, 100), default=0, metavar='1-99')
        if n == 'ranger':
            q.add_argument('--nom', required=True)
            q.add_argument('--sha256', required=True, type=forme(RX_SHA))
            q.add_argument('--fiche', required=True)
            q.add_argument('--annexe', action='append', default=[])
            q.add_argument('--sans-nomedia', action='store_true')
    return a.parse_args(argv)


def traduire(e, v):
    """Erreur du système -> Refus affichable. Un disque retiré est reconnu comme tel, quelle que soit l'erreur rendue."""
    reprise = getattr(e, 'reprise', None)
    if isinstance(e, OSError):
        try:
            if v:
                v.verifier()
            code, raison = {errno.ENOSPC: ('disque-plein', 'le disque est plein'), errno.EDQUOT: ('disque-plein', 'le disque est plein'), errno.EFBIG: ('fat32', 'fichier trop gros pour ce disque'),
                            errno.EROFS: ('lecture-seule', 'disque en lecture seule')}.get(e.errno, ('erreur-disque', 'erreur du disque : %s' % (e.strerror or type(e).__name__)))
            e = Panne(code, raison)
        except Refus as r:
            e = r
    elif isinstance(e, Arret):
        e = Panne('interrompu', 'opération interrompue sur la box')
    if reprise is not None:
        e.plus['reprise'] = reprise
    return e


def en_ligne(d):
    try:
        return json.dumps(d, ensure_ascii=False, separators=(',', ':')).encode() + b'\n'
    except UnicodeEncodeError:
        return json.dumps(d, separators=(',', ':')).encode() + b'\n'


def executer(argv):
    """-> (code, réponse)"""
    v = verbe = None
    try:
        a = analyser(argv)
        verbe = a.verbe
        outils()
        if verbe == 'inventaire':
            return 0, inventaire()
        uuid = RX_UUID.fullmatch(a.uuid).group(1)
        with marqueur(verbe, uuid, a.id):
            v = Volume(uuid)
            if verbe in ('preparer', 'ranger', 'nettoyer') and not getattr(a, 'simuler', False) and not kodi_lit():
                try:
                    v.ecrivable()
                    accorder(v)
                except Panne:
                    raise
                except Refus:                            # registre illisible, lecture seule… : le verbe dira lui-même ce qui l'empêche
                    pass
            r = {'preparer': lambda: preparer(v, a.id, a.taille, a.plus_gros, a.simuler), 'recevoir': lambda: recevoir(v, a.id, a.offset, a.taille, a.annexe),
                 'somme': lambda: somme(v, a.id), 'nettoyer': lambda: nettoyer(v, a.id),
                 'ranger': lambda: ranger(v, a.id, a.nom, a.taille, a.sha256, a.fiche, a.annexe, not a.sans_nomedia, a.simuler)}[verbe]()
            return 0, dict({'ok': True, 'verbe': verbe, 'id': a.id}, **r)
    except (Refus, OSError, Arret) as e:
        e = traduire(e, v)
        return 2 if e.code == 'usage' else 1, dict({'ok': False, 'verbe': verbe, 'etat': e.etat, 'code': e.code, 'raison': str(e)}, **e.plus)
    except Exception as e:                               # jamais une trace à la place de la ligne attendue
        return 1, {'ok': False, 'verbe': verbe, 'etat': 'erreur', 'code': 'interne', 'raison': 'erreur inattendue du receveur (%s)' % type(e).__name__}
    finally:
        if v:
            v.fermer()


def main():
    def arreter(*_):
        for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(s, signal.SIG_IGN)             # une fois suffit : la suite doit pouvoir finir d'écrire
        raise Arret
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, arreter)
    sys.dont_write_bytecode = True
    os.umask(0o022)
    with contextlib.suppress(OSError):
        os.nice(19)
    code, r = executer(sys.argv[1:])
    try:
        sys.stdout.buffer.write(en_ligne(r))
        sys.stdout.buffer.flush()
    except OSError:                                      # plus personne n'écoute : le travail, lui, est fait
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    return code


if __name__ == '__main__':
    sys.exit(main())
