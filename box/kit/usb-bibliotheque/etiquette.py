# etiquette.py : nom (étiquette) d'un disque USB de la box. Utilisé par usb-bibliotheque.py (disque neuf, disque revenu sous un autre nom) et par
# renommer_box.py (disque déjà dans la bibliothèque). Bibliothèque standard seule ; aucun appel à Kodi ici.
# CoreELEC monte lui-même chaque volume sous /var/media/<étiquette> (règle udev, unité udevil-mount@, udevil) : on change l'étiquette, il fait le reste.
# Règles : jamais de démontage forcé (-f) ni paresseux (-l) ; écriture seulement volume démonté et libre ; UUID relu avant et après ; aucun fichier touché.
#
# UUID et outils (pages de manuel) : ntfslabel ne change le numéro de série qu'avec --new-serial ; fatlabel et exfatlabel seulement avec -i ; e2label jamais.
import os, re, shutil, subprocess, time, unicodedata, uuid as _uuid

MEDIA = '/var/media'
DEV = '/dev/'
MOUNTINFO, PAR_UUID, PROC, SYS, UDEV = '/proc/self/mountinfo', '/dev/disk/by-uuid', '/proc', '/sys', '/run/udev/data'
MARQUE = '.udevil-mount-point'          # posé par udevil dans les dossiers qu'il crée
OUTILS = {'ntfs': 'ntfslabel', 'exfat': 'exfatlabel', 'vfat': 'fatlabel', 'ext': 'e2label'}
ESSAIS, PAUSE, LIBERATION, MONTAGE = 3, 1.0, 20, 10
CONVENTION = re.compile(r'^BOX-(\d{2,3})$')
# noms donnés par Windows, macOS, Android ou le fabricant : ils ne disent pas de quel disque il s'agit
COURANTS = {'nouveau nom', 'new volume', 'new name', 'nouveau volume', 'sans nom', 'sans titre', 'no name', 'untitled', 'volume', 'usb', 'usb drive', 'usb disk', 'usb key', 'usbdrive',
            'cle usb', 'disque usb', 'disque', 'disque dur', 'disque local', 'local disk', 'disque amovible', 'removable disk', 'disk', 'drive', 'data', 'donnees', 'external',
            'elements', 'wd', 'wd elements', 'my passport', 'my book', 'easystore', 'expansion', 'expansion drive', 'seagate', 'seagate expansion', 'seagate expansion dr',
            'seagate backup plus', 'one touch', 'backup plus', 'toshiba', 'toshiba ext', 'canvio', 'lacie', 'samsung', 'samsung usb', 'portable ssd', 'sandisk', 'kingston',
            'transcend', 'intenso', 'lexar', 'verbatim', 'maxtor', 'crucial', 'crucial x6', 'corsair', 'philips', 'emtec', 'pny'}


class Refus(Exception):
    """Rien n'a été fait : le disque est resté comme il était."""


class Panne(Exception):
    """Une étape a échoué, volume démonté."""


class PasFini(Panne):
    """L'outil n'a pas rendu la main : ne plus rien écrire, ne pas remonter."""


# ------------------------------------------------------------------ noms
def norme(nom):
    s = unicodedata.normalize('NFKD', nom).encode('ascii', 'ignore').decode().lower()
    return ' '.join(re.findall(r'[a-z0-9]+', s))


def generique(nom, vid=''):
    """Vrai si ce nom de montage ne désigne aucun disque en particulier (nom par défaut, ou pas d'étiquette : udevil prend alors « sdb1-… »)."""
    if re.match(r'^(sd[a-z]{1,2}|mmcblk\d+p|nvme\d+n\d+p)\d*(-.*)?$', nom) or (vid and vid.lower() in nom.lower()):
        return True
    n = norme(nom)
    return not n and nom.isascii() or n in COURANTS or re.sub(r' ?\d+$', '', n) in COURANTS        # « Nouveau nom-2 » : le second du même nom


def numero(nom):
    m = CONVENTION.match(nom or '')
    return int(m.group(1)) if m else 0


def noms_vus(registre, etat=(), presents=()):
    """Tous les noms que la box connaît."""
    v = registre.get('volumes', {}).values()
    return {x for w in v for x in (w.get('label'), w.get('nom')) if x} | set(registre.get('a_adopter', [])) | set(etat) | set(presents)


def prochain(registre, etat=(), presents=()):
    """Prochain BOX-NN. `numeros` garde tous les numéros donnés un jour : un disque oublié ne rend pas le sien.
    Un disque déjà dans la bibliothèque sans nom BOX garde sa place : tant qu'il n'est pas renommé, le premier disque neuf reçoit BOX-02."""
    pris = {numero(n) for n in noms_vus(registre, etat, presents)} | set(registre.get('numeros', []))
    sans = {w['label'] for w in registre.get('volumes', {}).values() if w.get('statut') in ('connu', 'choix') and not numero(w.get('label'))} | {n for n in registre.get('a_adopter', []) if not numero(n)}
    return 'BOX-%02d' % (max(max(pris | {0}), len({n for n in sans if not n.startswith('.')})) + 1)


def retenir(registre, nom):
    """Note le numéro comme donné, pour toujours."""
    if numero(nom):
        registre['numeros'] = sorted(set(registre.get('numeros', [])) | {numero(nom)})


# ------------------------------------------------------------------ lecture
def clair(s):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), s)


def montages():
    """[(dossier, périphérique, lecture seule)]"""
    out = []
    with open(MOUNTINFO, encoding='utf-8', errors='surrogateescape') as f:
        for l in f:
            c = l.split()
            i = c.index('-')
            out.append((clair(c[4]), clair(c[i + 2]), 'ro' in c[5].split(',') or 'ro' in c[i + 3].split(',')))
    return out


def points(dev):
    return [m[0] for m in montages() if m[1] == dev]


def identite(dev):
    """(système de fichiers, identifiant) lus dans l'en-tête du volume, écrits comme dans /dev/disk/by-uuid ; ('', '') si non géré."""
    with open(dev, 'rb') as f:
        b = f.read(4096)
    def court(i):
        return '%02X%02X-%02X%02X' % (b[i + 3], b[i + 2], b[i + 1], b[i])
    if b[3:11] == b'NTFS    ':
        return 'ntfs', '%016X' % int.from_bytes(b[0x48:0x50], 'little')
    if b[3:11] == b'EXFAT   ':
        return 'exfat', court(0x64)
    if b[0x52:0x5a] == b'FAT32   ':
        return 'vfat', court(0x43)
    if b[0x36:0x3e] in (b'FAT12   ', b'FAT16   '):
        return 'vfat', court(0x27)
    if b[0x438:0x43a] == b'\x53\xef':
        return 'ext', str(_uuid.UUID(bytes=b[0x468:0x478]))
    return '', ''


def etiquette_udev(dev):
    """Étiquette notée par udev, sans ouvrir le volume ; None si inconnue. Sert à voir deux volumes de même nom (udevil monte le second sous « <nom>-2 »)."""
    try:
        n = os.stat(dev).st_rdev
        with open('%s/b%d:%d' % (UDEV, os.major(n), os.minor(n)), encoding='utf-8', errors='surrogateescape') as f:
            t = f.read()
    except OSError:
        return None
    m = re.search(r'^E:ID_FS_LABEL_ENC=(.*)$', t, re.M)
    if not m:
        return '' if 'E:ID_FS_UUID' in t else None
    return re.sub(rb'\\x([0-9a-f]{2})', lambda x: bytes([int(x.group(1), 16)]), m.group(1).encode('utf-8', 'surrogateescape')).decode('utf-8', 'replace')


def commande(*args, delai=60):
    """(code, sortie). Code None : pas fini dans le délai (la commande n'est pas tuée : couper une écriture serait pire) ; 127 : absente."""
    try:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=dict(os.environ, LC_ALL='C.UTF-8'))
    except OSError:
        return 127, ''
    try:
        s = p.communicate(timeout=delai)[0]
        return p.returncode, s.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        return None, ''


def lire(fs, dev):
    """Étiquette lue par l'outil du système de fichiers."""
    r, s = commande(OUTILS[fs], dev)
    if r is None:
        raise PasFini('%s ne répond pas' % OUTILS[fs])
    if r:
        raise Panne('étiquette illisible (%s, code %d)' % (OUTILS[fs], r))
    lignes = [l for l in s.splitlines() if l.strip()]
    if fs == 'exfat' and 'exfatprogs' in s:      # « exfatprogs version … », puis « label: NOM » (ligne absente si le volume n'a pas de nom)
        lignes = [l.split(':', 1)[1].strip() for l in lignes if l.lower().startswith('label:')]
    return lignes[-1].rstrip() if lignes else ''


def ecrire(fs, dev, nom):
    args = [OUTILS[fs], '-r', dev] if fs == 'vfat' and not nom else [OUTILS[fs], dev, nom]
    r, _ = commande(*args)
    if r is None:
        raise PasFini('%s n\'a pas fini d\'écrire' % OUTILS[fs])
    if r:
        raise Panne('%s a refusé (code %d)' % (OUTILS[fs], r))


def disque_de(dev):
    p = '%s/class/block/%s' % (SYS, os.path.basename(dev))
    if not (dev.startswith(DEV) and os.path.isdir(p)):
        return ''
    p = os.path.realpath(p)
    return os.path.dirname(p) if os.path.exists(p + '/partition') else p


def occupants(point):
    """Programmes qui ont un fichier ouvert, ou leur dossier courant, sur ce montage."""
    out = set()
    for pid in os.listdir(PROC):
        if not pid.isdigit():
            continue
        base = '%s/%s' % (PROC, pid)
        liens = [base + '/cwd', base + '/root']
        try:
            liens += [base + '/fd/' + x for x in os.listdir(base + '/fd')]
        except OSError:
            pass
        for l in liens:
            try:
                c = os.readlink(l)
            except OSError:
                continue
            if c == point or c.startswith(point + '/'):
                try:
                    with open(base + '/comm', encoding='utf-8', errors='replace') as f:
                        out.add(f.read().strip().replace('kodi.bin', 'Kodi'))
                except OSError:
                    out.add('un programme')
                break
    return sorted(out)


# ------------------------------------------------------------------ contrôles
def nom_valable(fs, nom):
    """20 caractères au plus : udevil coupe le nom du dossier au-delà."""
    if not nom or nom != nom.strip() or len(nom) > 20 or nom in ('.', '..') or re.search(r'[\x00-\x1f/]', nom):
        return False
    if fs == 'vfat':
        return nom.isascii() and len(nom) <= 11 and not re.search(r'[*?.,;:\\|+=<>\[\]"]', nom)
    return len(nom.encode('utf-16-le')) <= 22 if fs == 'exfat' else len(nom.encode()) <= 16 if fs == 'ext' else True


def verifier(point, vid, neuf):
    """Tout ce qui peut être su sans démonter. -> (périphérique, système de fichiers) ; Refus sinon. N'écrit rien."""
    if os.path.dirname(point) != MEDIA:
        raise Refus('ce n\'est pas un disque monté par la box')
    if not vid:
        raise Refus('volume sans identifiant')
    M = montages()
    ici = [m for m in M if m[0] == point]
    if not ici:
        raise Refus('le disque n\'est plus branché')
    _, dev, ro = ici[-1]
    if not re.fullmatch(re.escape(DEV) + r'sd[a-z]+\d*', dev):
        raise Refus('ce n\'est pas un disque USB')
    fixes = [disque_de(m[1]) for m in M if m[0] in ('/flash', '/storage')]
    d = disque_de(dev)
    if len(fixes) < 2 or not all(fixes) or not d or d in fixes or not re.search(r'/usb\d+/', d):       # démarrage non identifié : dans le doute, non
        raise Refus('ce disque est celui de la box, ou n\'est pas reconnu comme un disque USB')
    if len(ici) > 1 or [m[0] for m in M if m[1] == dev] != [point]:
        raise Refus('le disque est monté à plusieurs endroits')
    if ro:
        raise Refus('le disque est en lecture seule')
    try:
        fs, lu = identite(dev)
    except OSError as e:
        raise Refus('disque illisible (%s)' % (e.strerror or e))
    if not fs:
        raise Refus('système de fichiers non géré')
    if lu != vid:
        raise Refus('l\'identifiant lu sur le disque n\'est pas celui attendu')
    if not nom_valable(fs, neuf):
        raise Refus('nom impossible sur ce système de fichiers')
    manque = [o for o in (OUTILS[fs], 'udevadm', 'systemctl', 'udevil') if not shutil.which(o)]
    if manque:
        raise Refus('outil absent : ' + ', '.join(manque))
    cible = MEDIA + '/' + neuf
    if cible != point and os.path.lexists(cible) and not vide(cible):
        raise Refus('un autre disque ou dossier occupe déjà le nom « %s »' % neuf)
    return dev, fs


# ------------------------------------------------------------------ montage
def vide(dossier):
    """Vrai pour un point de montage inutilisé : rien de monté, et au plus la marque d'udevil dedans."""
    try:
        return os.path.dirname(dossier) == MEDIA and not any(m[0] == dossier for m in montages()) and set(os.listdir(dossier)) <= {MARQUE}
    except OSError:
        return False


def nettoyer(dossier):
    """Retire le dossier vide laissé par un démontage. S'il contient autre chose que la marque d'udevil, on n'y touche pas."""
    try:
        if vide(dossier):
            if os.path.exists(dossier + '/' + MARQUE):
                os.unlink(dossier + '/' + MARQUE)
            os.rmdir(dossier)
    except OSError:
        pass


def demonter(dev, point):
    """Vrai si le volume n'est plus monté nulle part. udevil d'abord, umount ensuite ; aucun des deux n'est forcé."""
    for n in range(ESSAIS):
        if n:
            time.sleep(PAUSE)
        for c in (('udevil', '--umount', dev), ('umount', point)):
            commande(*c)
            if not points(dev):
                nettoyer(point)
                return True
    return False


def libre(dev):
    """Attend que plus rien ne tienne le volume (ntfs-3g finit d'écrire après le démontage), puis vide son cache."""
    fin = time.monotonic() + LIBERATION
    while True:
        try:
            f = os.open(dev, os.O_RDONLY | os.O_EXCL | os.O_CLOEXEC)
            try:
                os.fsync(f)
            finally:
                os.close(f)
            return True
        except FileNotFoundError:
            return False
        except OSError:
            if time.monotonic() >= fin:
                return False
        time.sleep(0.5)


def remonter(dev):
    """Fait relire l'étiquette par udev, puis remonte par l'unité de CoreELEC, sinon par udevil. -> dossier, '' si rien n'est monté."""
    commande('udevadm', 'trigger', '--action=change', '--name-match=' + dev)
    commande('udevadm', 'settle', '--timeout=15')
    unite = 'udevil-mount@%s.service' % dev.replace('-', '\\x2d').replace('/', '-')
    for c in (('systemctl', 'restart', unite), ('udevil', '--mount', dev)):
        commande(*c)
        fin = time.monotonic() + MONTAGE
        while time.monotonic() < fin:
            p = points(dev)
            if p:
                return p[-1]
            time.sleep(0.2)
    return ''


def renommer(point, vid, neuf, garde=lambda: ''):
    """-> (état, dossier où le disque est monté ('' si nulle part), phrase pour l'écran). États :
    'ok'         le disque est monté sous le nouveau nom, même identifiant ;
    'refus'      rien n'a été fait ;
    'ancien'     une étape a échoué, le disque est de nouveau sous l'ancien nom ;
    'a-la-main'  le disque n'est pas revenu comme prévu : la phrase dit quoi faire.
    garde() rend '' si l'on peut continuer, sinon la raison ; relue juste avant le démontage."""
    try:
        dev, fs = verifier(point, vid, neuf)
        qui = occupants(point)
        if qui:
            raise Refus('le disque est encore utilisé par ' + ', '.join(qui))
        if commande('sync', delai=120)[0] != 0:
            raise Refus('la box n\'a pas fini d\'écrire')
        r = garde()
        if r:
            raise Refus(r)
        if not demonter(dev, point):
            raise Refus('le disque est encore utilisé')
        nettoyer(MEDIA + '/' + neuf)                   # reste d'un ancien branchement : udevil prendrait « <nom>-2 »
    except (Refus, OSError, ValueError, IndexError) as e:
        return 'refus', point, 'Disque non renommé : %s.' % e

    vieux, raison = None, ''
    try:
        if not libre(dev):
            raise Panne('le disque n\'a pas fini d\'écrire, ou a été débranché')
        if identite(dev) != (fs, vid):
            raise Panne('ce n\'est plus le même disque')
        vieux = lire(fs, dev)
        ecrire(fs, dev, neuf)
        if lire(fs, dev) != neuf:
            raise Panne('le nom relu n\'est pas celui demandé')
        if identite(dev) != (fs, vid):
            raise Panne('l\'identifiant du disque a changé')
        p = remonter(dev)
        if p == MEDIA + '/' + neuf:
            return 'ok', p, 'Le disque s\'appelle maintenant « %s ».' % neuf
        raison = 'la box l\'a monté sous « %s »' % os.path.basename(p) if p else 'la box ne l\'a pas remonté'
        if p and not demonter(dev, p):
            return 'a-la-main', p, 'Le disque porte le nom « %s » mais %s. Éteins la box, débranche-le, rallume, puis rebranche-le.' % (neuf, raison)
    except PasFini as e:
        return 'a-la-main', '', 'Renommage interrompu : %s. Ne débranche pas le disque ; éteins la box, puis rallume-la.' % e
    except (Panne, OSError) as e:
        raison = str(e)

    # retour à l'ancien nom : seulement si c'est toujours le même disque
    try:
        if vieux is not None and identite(dev) == (fs, vid) and lire(fs, dev) != vieux:
            ecrire(fs, dev, vieux)
        p = remonter(dev)
    except PasFini as e:
        return 'a-la-main', '', 'Renommage interrompu : %s. Ne débranche pas le disque ; éteins la box, puis rallume-la.' % e
    except (Panne, OSError):
        p = remonter(dev)
    if p == point:
        return 'ancien', p, 'Disque non renommé (%s). Il est revenu sous « %s ».' % (raison, os.path.basename(point))
    ou = 'Il est monté sous « %s ».' % os.path.basename(p) if p else 'Il n\'est plus monté.'
    return 'a-la-main', p, 'Renommage non terminé (%s). %s Débranche le disque, puis rebranche-le.' % (raison, ou)
