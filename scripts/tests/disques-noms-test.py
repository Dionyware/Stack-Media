#!/usr/bin/env python3
"""Essais du nom des disques USB de la box (disques-noms-20261230). Aucun accès à la box ni à un périphérique de la station.
Les étiquettes sont écrites par les VRAIS outils (ntfslabel, exfatlabel, fatlabel, e2label) dans des fichiers image d'un dossier temporaire ;
montage, udev et systemd sont simulés (disques-noms/faux-systeme.py). Base vidéo : schéma réel de Kodi 21, titres inventés.
usage : python3 -I disques-noms-test.py [-v] [Classe[.essai]] | --mutations : retire les garde-fous un par un ; chaque fois un essai doit échouer."""
import ast, contextlib, importlib.util, io, json, os, re, shutil, sqlite3, subprocess, sys, tarfile, tempfile, threading, time, unittest
from xml.sax.saxutils import escape
sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
DEPOT = os.environ.get('NOMS_RACINE') or os.path.abspath(ICI + '/../..')
KIT = DEPOT + '/plan/am6b/kit/usb-bibliotheque'
os.environ['DN_KIT'] = KIT
VRAI_PATH = os.environ['PATH'] = os.environ.get('PATH', '') + ':/usr/sbin:/sbin'
AVANT = '55d9782'          # version en place sur la box depuis le 28/12 (relevé de 13:28) : témoin des défauts


def charger(nom, chemin):
    sp = importlib.util.spec_from_file_location(nom, chemin); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    return m


DN = charger('dn_essai', ICI + '/disque-neuf-test.py')
FORMATS = {'ntfs': (['mkfs.ntfs', '-F', '-f', '-q', '-L'], 'ntfslabel'), 'exfat': (['mkfs.exfat', '-L'], 'exfatlabel'),
           'vfat': (['mkfs.vfat', '-n'], 'fatlabel'), 'ext': (['mkfs.ext4', '-q', '-F', '-L'], 'e2label')}
VRAIS = {f[1]: shutil.which(f[1], path=VRAI_PATH) for f in FORMATS.values()}


def reel(*a, **k):
    """Commande de la station, jamais les fausses."""
    return subprocess.run(a, capture_output=True, text=True, env=dict(os.environ, PATH=VRAI_PATH), **k)


def temporaire(chemin):
    return os.path.realpath(chemin).startswith((os.path.realpath(tempfile.gettempdir()) + '/', '/dev/shm/'))


class Monde:
    """Une fausse box : disques USB (vraies images), montage simulé."""
    def __init__(self, r, media='/var/media', mountinfo='/mountinfo', uuid='/by-uuid', suffixe='-%d'):
        assert temporaire(r)
        self.r, self.media, self.dev, self.uuid, self.mountinfo, self.n = r, r + media, r + '/dev/', r + uuid, r + mountinfo, 0
        for d in (self.media, self.dev, self.uuid, r + '/bin', r + '/pannes', r + '/proc', r + '/hors', r + '/udev', r + '/sys/class/block'):
            os.makedirs(d, exist_ok=True)
        self.ecrire('chemins.json', {'media': self.media, 'mountinfo': self.mountinfo, 'dev': self.dev, 'suffixe': suffixe}); self.ecrire('monde.json', {})
        self.ecrire('services.json', {'kodi': True, 'usb-bibliotheque': True})
        faux = open(ICI + '/disques-noms/faux-systeme.py', encoding='utf-8').read().replace('"@R@"', repr(r)).replace('{"@V@": ""}', repr(VRAIS))
        for n in ['init', 'udevil', 'umount', 'udevadm', 'systemctl', 'sync'] + [k for k, v in VRAIS.items() if v]:
            with open(r + '/bin/' + n, 'w', encoding='utf-8') as f:
                f.write(faux)
            os.chmod(r + '/bin/' + n, 0o755)
        self.bloc('mmcblk0p1', 'mmc0/block/mmcblk0'); self.bloc('mmcblk0p2', 'mmc0/block/mmcblk0')
        self.appel('init')

    def ecrire(self, f, d):
        with open(self.r + '/' + f, 'w') as h:
            json.dump(d, h)

    def bloc(self, part, disque):
        p = '%s/sys/devices/%s/%s' % (self.r, disque, part); os.makedirs(p); open(p + '/partition', 'w').close(); os.symlink(p, self.r + '/sys/class/block/' + part)

    def appel(self, *a): return reel(self.r + '/bin/' + a[0], *a[1:]).returncode
    def etat(self): return json.load(open(self.r + '/monde.json'))
    def panne(self, *p): [open(self.r + '/pannes/' + x, 'w').close() for x in p]
    def reparer(self): [os.remove(self.r + '/pannes/' + x) for x in os.listdir(self.r + '/pannes')]
    def cmds(self): return open(self.r + '/cmds').read().splitlines()
    def etiquette(self, d): return reel('blkid', '-p', '-o', 'value', '-s', 'LABEL', d).stdout.rstrip('\n')

    def options(self, d, o):
        m = self.etat(); m[d]['options'] = o; self.ecrire('monde.json', m); self.appel('init')

    def creer(self, etiquette, fs='ntfs', fichiers=(), usb=True, uuid=True):
        """Nouvelle image formatée, contenu à part ; -> (fichier image, UUID)."""
        n = 'sd%s1' % 'bcdefgh'[self.n]; self.n += 1; d = self.dev + n
        with open(d, 'wb') as f:
            f.truncate(8 << 20)
        assert os.path.isfile(d) and not os.path.islink(d) and temporaire(d) and d.startswith(self.r + '/dev/')      # jamais un vrai périphérique
        r = reel(*FORMATS[fs][0], etiquette, d); assert r.returncode == 0, r.stderr
        if fs == 'ntfs':                               # mkfs.ntfs donne la même série à deux volumes créés dans la même seconde
            r = reel(VRAIS['ntfslabel'], '--new-serial=' + os.urandom(8).hex().upper(), d); assert r.returncode == 0, r.stderr
        u = reel('blkid', '-p', '-o', 'value', '-s', 'UUID', d).stdout.strip()
        self.bloc(n, 'platform/%s/block/%s' % ('usb1/1-1' if usb else 'ata1', n[:-1]))
        h = self.r + '/hors/' + n; os.makedirs(h)
        for f in fichiers:
            os.makedirs(os.path.dirname(h + '/' + f), exist_ok=True)
            with open(h + '/' + f, 'w') as g:
                g.write('contenu de ' + f)
        if uuid:
            os.symlink(d, self.uuid + '/' + u)
        m = self.etat(); m[d] = {'point': '', 'hors': h, 'udev': etiquette, 'id': 0}; self.ecrire('monde.json', m)
        return d, u

    def brancher(self, d):
        self.appel('udevadm', 'trigger'); assert self.appel('udevil', '--mount', d) == 0
        return self.etat()[d]['point']

    def debrancher(self, d): assert self.appel('udevil', '--umount', d) == 0
    def contenu(self, d): e = self.etat()[d]; return arbre(e['point'] or e['hors'])

    def regler(self, E):
        E.MEDIA, E.DEV, E.MOUNTINFO, E.PAR_UUID, E.PROC, E.SYS, E.UDEV = self.media, self.dev, self.mountinfo, self.uuid, self.r + '/proc', self.r + '/sys', self.r + '/udev'
        E.PAUSE, E.LIBERATION, E.MONTAGE = .02, .3, .3
        return E


def arbre(d): return sorted((os.path.relpath(r + '/' + f, d), open(r + '/' + f).read(), os.stat(r + '/' + f).st_ino) for r, _, fs in os.walk(d) for f in fs)
def dispo(fs): return all(shutil.which(x, path=VRAI_PATH) for x in (FORMATS[fs][0][0], FORMATS[fs][1], 'blkid'))


class Base(unittest.TestCase):
    def setUp(self):
        if not dispo('ntfs'):
            self.skipTest('mkfs.ntfs, ntfslabel ou blkid absent')
        self.t = tempfile.mkdtemp(prefix='disques-noms-'); self.addCleanup(shutil.rmtree, self.t, True); self.addCleanup(os.environ.__setitem__, 'PATH', VRAI_PATH)

    def monde(self, **k):
        """Une box neuve dans son propre dossier (plusieurs par essai possibles)."""
        m = self.m = Monde(tempfile.mkdtemp(dir=self.t), **k); os.environ['PATH'] = m.r + '/bin:' + VRAI_PATH
        self.E = m.regler(charger('etiquette_essai', KIT + '/etiquette.py'))
        return m


class Outils(Base):
    """Vrais outils sur de vraies images : nom, UUID et contenu."""
    def test_quatre_formats(self):
        m = self.monde(); E = self.E
        for fs in FORMATS:
            if not dispo(fs):
                print('  %s : outils absents, non éprouvé' % fs, file=sys.stderr); continue
            vieux = 'NOUVEAU NOM' if fs == 'vfat' else 'Nouveau nom'
            d, u = m.creer(vieux, fs); av = open(d, 'rb').read()
            self.assertEqual((E.identite(d), E.lire(fs, d)), ((fs, u), vieux), fs)
            for n in ('BOX-01', '', 'BOX-99', vieux):
                E.ecrire(fs, d, n); self.assertEqual((E.lire(fs, d), m.etiquette(d), E.identite(d)), (n, n, (fs, u)), fs)
            E.ecrire(fs, d, 'BOX-01'); ap = open(d, 'rb').read()
            self.assertLessEqual(sum(av[i:i + 512] != ap[i:i + 512] for i in range(0, len(av), 512)), 12, fs)

    def test_volume_sans_nom(self):
        m = self.monde(); d, _ = m.creer('X', 'vfat'); r = reel('mkfs.vfat', d); self.assertEqual(r.returncode, 0); self.assertEqual(self.E.lire('vfat', d), '')

    def test_contenu_ntfs_et_ext(self):
        """Un fichier écrit dans le vrai volume est relu identique après le changement de nom (sans montage : ntfscp / ntfscat, debugfs)."""
        m = self.monde(); src, vus = self.t + '/f', []; octets = os.urandom(300000); open(src, 'wb').write(octets)
        for fs, ecrire, relire in (('ntfs', ['ntfscp', '-q', '@', src, 'film.mkv'], ['ntfscat', '@', 'film.mkv']),
                                   ('ext', ['debugfs', '-w', '-R', 'write %s film.mkv' % src, '@'], ['debugfs', '-R', 'cat film.mkv', '@'])):
            if not (dispo(fs) and shutil.which(ecrire[0]) and shutil.which(relire[0])):
                continue
            d, _ = m.creer('Nouveau nom', fs); go = lambda c: subprocess.run([d if x == '@' else x for x in c], capture_output=True)
            self.assertEqual(go(ecrire).returncode, 0); self.assertEqual(go(relire).stdout, octets)
            self.E.ecrire(fs, d, 'BOX-01'); self.assertEqual((go(relire).stdout, m.etiquette(d)), (octets, 'BOX-01')); vus.append(fs)
        self.assertTrue(vus)

    def test_noms(self):
        self.monde(); E = self.E
        for n in ('Nouveau nom', 'New Volume', 'NOUVEAU NOM', 'Nouveau nom-2', 'Untitled', 'NO NAME', 'sdb1-usb-Marque_1234', 'sdc', ' ', 'USB', 'Elements', 'Seagate Expansion Dr', 'Clé USB'):
            self.assertTrue(E.generique(n), n)
        for n in ('BOX-01', 'Films', 'Été 1', 'Vacances 2024', 'Séries B', 'sdbizarre', '日本'):
            self.assertFalse(E.generique(n), n)
        self.assertTrue(E.generique('V-06AB', '06ab'))
        for n in ('BOX-01', 'BOX-99', 'BOX-100'):
            self.assertTrue(all(E.nom_valable(f, n) for f in FORMATS) and E.CONVENTION.match(n))
        self.assertEqual([f for f in FORMATS if E.nom_valable(f, 'Un nom assez long')], ['ntfs'])
        for n in ('', 'a/b', '..', ' x', 'x ', 'a\nb', 'x' * 21):
            self.assertFalse(any(E.nom_valable(f, n) for f in FORMATS), n)

    def test_numeros(self):
        self.monde(); E = self.E
        def vol(v=(), a=(), **k): return dict({'volumes': {str(i): x for i, x in enumerate(v)}, 'a_adopter': list(a)}, **k)
        self.assertEqual(E.prochain(vol()), 'BOX-01')
        self.assertEqual(E.prochain(vol([{'label': 'Nouveau nom', 'statut': 'connu'}])), 'BOX-02')          # BOX-01 reste au disque déjà en place
        self.assertEqual(E.prochain(vol(a=['Nouveau nom'])), 'BOX-02')
        self.assertEqual(E.prochain(vol([{'label': 'BOX-01', 'nom': 'BOX-01', 'statut': 'connu'}])), 'BOX-02')
        self.assertEqual(E.prochain(vol(numeros=[1, 7])), 'BOX-08')                                          # disques oubliés : numéros jamais rendus
        self.assertEqual(E.prochain(vol(), {'BOX-04': {}}, {'BOX-05': ''}), 'BOX-06')

    def test_etiquette_udev(self):
        m = self.monde(); d, _ = m.creer('X'); f = m.r + '/udev/b0:0'
        open(f, 'w').write('E:ID_FS_UUID=1\nE:ID_FS_LABEL_ENC=\\xc3\\x89t\\xc3\\xa9\\x201\n'); self.assertEqual(self.E.etiquette_udev(d), 'Été 1')
        open(f, 'w').write('E:ID_FS_UUID=1\n'); self.assertEqual(self.E.etiquette_udev(d), ''); os.remove(f); self.assertIsNone(self.E.etiquette_udev(d))


class Renommer(Base):
    """etiquette.renommer : chaque refus ne touche à rien, chaque panne laisse le disque sous son ancien nom ou dit quoi faire."""
    F = ('Une Série (2001)/S01E01.mkv', 'b/c.txt')

    def pret(self, nom='Nouveau nom', **k):
        m = self.monde(); d, u = m.creer(nom, fichiers=self.F, **k); p = m.brancher(d); open(m.r + '/cmds', 'w').close()
        return m, d, u, p

    def test_reussi(self):
        for fs in FORMATS:
            if not dispo(fs):
                continue
            m, d, u, p = self.pret('NOUVEAU NOM', fs=fs); av = m.contenu(d)
            self.assertEqual(self.E.renommer(p, u, 'BOX-02')[:2], ('ok', m.media + '/BOX-02'), fs)
            self.assertEqual((m.etiquette(d), self.E.identite(d), m.contenu(d), os.listdir(m.media)), ('BOX-02', (fs, u), av, ['BOX-02']))
            c = m.cmds(); self.assertNotRegex('\n'.join(c), r' -[fl] |--force|--lazy|--new|-i ')
            self.assertLess(c.index('udevil --umount /dev/sdb1'), c.index(FORMATS[fs][1] + ' /dev/sdb1 BOX-02'))
            self.assertTrue([x for x in c if x.startswith('systemctl restart udevil-mount@-')])

    def refuse(self, motif, m, d, u, p, neuf='BOX-02', garde=lambda: ''):
        av = m.contenu(d), open(d, 'rb').read(); r = self.E.renommer(p, u, neuf, garde)
        self.assertEqual(r[0], 'refus', r); self.assertRegex(r[2], motif); self.assertEqual((m.contenu(d), open(d, 'rb').read()), av)
        self.assertFalse([c for c in m.cmds() if c.startswith('ntfslabel')]); self.assertEqual(m.etat()[d]['point'], p)

    def test_refus(self):
        m, d, u, p = self.pret(); demontages = lambda: [c for c in m.cmds() if 'umount' in c]
        self.refuse('sans identifiant', m, d, '', p); self.refuse('pas celui attendu', m, d, 'AAAA', p); self.refuse('nom impossible', m, d, u, p, 'x' * 30)
        self.refuse('lecture en cours', m, d, u, p, garde=lambda: 'lecture en cours'); self.assertFalse(demontages())
        os.makedirs(m.media + '/BOX-02/x'); self.refuse('occupe déjà', m, d, u, p); shutil.rmtree(m.media + '/BOX-02')
        q = m.r + '/proc/42'; os.makedirs(q + '/fd'); os.symlink(p + '/b/c.txt', q + '/fd/3'); open(q + '/comm', 'w').write('kodi.bin\n')
        self.refuse('utilisé par Kodi', m, d, u, p); shutil.rmtree(q)
        m.panne('sync'); self.refuse("pas fini d'écrire", m, d, u, p); m.reparer()
        m.options(d, 'ro'); self.refuse('lecture seule', m, d, u, p); m.options(d, 'rw')
        for o in ('ntfslabel', 'udevadm'):
            os.rename(m.r + '/bin/' + o, m.r + '/x'); os.environ['PATH'] = m.r + '/bin:/nulle-part'; self.refuse('outil absent : ' + o, m, d, u, p)
            os.rename(m.r + '/x', m.r + '/bin/' + o); os.environ['PATH'] = m.r + '/bin:' + VRAI_PATH
        with open(m.mountinfo, 'a') as f:
            f.write('60 21 8:9 / /ailleurs rw - fuseblk %s rw\n' % d)
        self.refuse('plusieurs endroits', m, d, u, p); m.appel('init'); b = open(d, 'rb').read()
        with open(d, 'r+b') as f:
            f.seek(3); f.write(b'XFSBidon')
        self.refuse('non géré', m, d, u, p); open(d, 'wb').write(b); self.assertFalse(demontages())
        m.panne('umount'); self.refuse('encore utilisé', m, d, u, p); m.reparer(); self.assertIn('umount /var/media/Nouveau nom', m.cmds()); self.assertNotRegex('\n'.join(m.cmds()), r'umount (.* )?-[fl]\b'); self.assertEqual(self.E.renommer(p, u, 'BOX-02')[0], 'ok')

    def test_jamais_le_disque_de_la_box(self):
        m, d, u, p = self.pret(usb=False); self.refuse('pas reconnu comme un disque USB', m, d, u, p)
        m, d, u, p = self.pret(); mi = open(m.mountinfo).read(); m.bloc('sdb2', 'platform/usb1/1-1/block/sdb')
        open(m.mountinfo, 'w').write(mi.replace(m.dev + 'mmcblk0p1', m.dev + 'sdb2')); self.refuse('celui de la box', m, d, u, p)           # box démarrée sur une autre partition du même disque
        open(m.mountinfo, 'w').write(''.join(l for l in mi.splitlines(True) if '/flash' not in l)); self.refuse('celui de la box', m, d, u, p)      # démarrage inconnu

    def panne(self, quoi, etat, motif):
        m, d, u, p = self.pret(); av = m.contenu(d); m.panne(*quoi); r = self.E.renommer(p, u, 'BOX-02')
        self.assertEqual(r[0], etat, (quoi, r)); self.assertRegex(r[2], motif); self.assertEqual(m.contenu(d), av)
        if etat == 'ancien':
            self.assertEqual((m.etiquette(d), r[1], self.E.identite(d)[1], os.listdir(m.media)), ('Nouveau nom', p, u, ['Nouveau nom']), quoi)
        if etat == 'a-la-main':
            self.assertRegex(r[2], 'rebranche')
        return m, d, r

    def test_pannes(self):
        self.panne(['ecrire'], 'ancien', 'a refusé'); self.panne(['muet'], 'ancien', "relu n'est pas"); self.panne(['mount-1'], 'ok', 'BOX-02')      # l'unité échoue, udevil direct réussit
        self.panne(['perime'], 'ancien', 'monté sous « Nouveau nom »')                                                                            # udev garde l'ancien nom : tout revient
        m, d, r = self.panne(['mount'], 'a-la-main', 'plus monté'); self.assertEqual((r[1], m.etiquette(d)), ('', 'Nouveau nom'))
        m, d, r = self.panne(['serie'], 'a-la-main', 'identifiant du disque a changé'); self.assertEqual(r[1], m.media + '/BOX-02')

    def test_outil_qui_ne_finit_pas(self):
        m, d, u, p = self.pret(); m.panne('lent'); v = self.E.commande; self.E.commande = lambda *a, delai=60: v(*a, delai=.8 if a[0] == 'ntfslabel' else delai)
        r = self.E.renommer(p, u, 'BOX-02'); self.assertEqual(r[0], 'a-la-main'); self.assertIn('Ne débranche pas', r[2]); self.assertEqual(m.cmds()[-1], 'ntfslabel /dev/sdb1 BOX-02')      # ni remontage ni autre écriture par-dessus
        time.sleep(2)

    def test_disque_change_ou_tenu(self):
        m, d, u, p = self.pret(); vrai = self.E.libre
        def libre(dev):
            r = vrai(dev)
            with open(d, 'r+b') as f:
                f.seek(0x48); f.write(b'\1' * 8)
            return r
        self.E.libre = libre; r = self.E.renommer(p, u, 'BOX-02'); self.assertEqual((r[0], m.etiquette(d)), ('ancien', 'Nouveau nom')); self.assertIn('plus le même disque', r[2])
        m, d, u, p = self.pret(); self.E.libre = lambda dev: False; r = self.E.renommer(p, u, 'BOX-02'); self.assertEqual((r[0], m.etiquette(d)), ('ancien', 'Nouveau nom'))

    def test_reste_de_montage_vide(self):
        m, d, u, p = self.pret(); x = m.media + '/BOX-02'; os.makedirs(x); open(x + '/' + self.E.MARQUE, 'w').close()
        self.E.verifier(p, u, 'BOX-02'); self.assertTrue(os.path.exists(x + '/' + self.E.MARQUE))                                              # le contrôle n'écrit rien
        self.assertEqual(self.E.renommer(p, u, 'BOX-02')[:2], ('ok', x))


SURS = ['Une Série (2001)/Une Série S01E0%d.mkv' % i for i in range(1, 6)]
FILMS = ['%s (2003)/%s.mkv' % (t, t) for t in ('Aube', 'Brume', 'Crête')]
OUI, NON, RETOUR = {'type': 0, 'liste': 'defaut'}, {'type': 1, 'liste': []}, {'type': 'retour', 'liste': 'retour'}


class BancNom(DN.Banc):
    """Le banc de disque-neuf-test (démon réel, vraie question.py, faux Kodi) avec de vraies images et le montage de Monde."""
    def __init__(self, suffixe='-%d', **k):
        super().__init__(**k); self.monde = Monde(self.t, '/media', '/mountinfo', '/uuid', suffixe); self.images = {}; self.reglages = {}
        os.environ['PATH'] = self.t + '/bin:' + VRAI_PATH
    def monter(self): pass
    def module(self):
        sys.modules.pop('etiquette', None); m = super().module(); m.QUESTION_ACCUSE = 4
        if hasattr(m, 'etiquettes'):
            m.DEV = self.monde.dev; self.E = self.monde.regler(m.etiquettes())
        for k, v in self.reglages.items():
            setattr(m, k, v)
        return m
    def neuf(self, cle, etiquette, fichiers, **k): self.images[cle] = self.monde.creer(etiquette, fichiers=fichiers, **k); return self.images[cle][1]
    def brancher(self, cle): return os.path.basename(self.monde.brancher(self.images[cle][0]))
    def debrancher(self, cle):
        n = self.journal().count('disque retiré : '); self.monde.debrancher(self.images[cle][0])
        self.attendre('disque retiré : ', n + 1)
    def nom(self, cle): return self.monde.etiquette(self.images[cle][0])
    def graver(self, cle, nom): r = reel(VRAIS['ntfslabel'], self.images[cle][0], nom); assert r.returncode == 0, r.stderr
    def registre(self): return json.load(open(self.cfg + '/disques.json'))
    def inscrire(self, **vol): json.dump({'version': 1, 'a_adopter': [], 'volumes': vol}, open(self.cfg + '/disques.json', 'w'))
    def etats(self): return json.load(open(self.cfg + '/etat.json'))
    def notes(self): return [t for m, t in self.kodi.appels if m == 'GUI.ShowNotification']
    def ecrits(self): return [c for c in self.monde.cmds() if c.startswith('ntfslabel') and len(c.split()) > 2]
    def un_jour_plus_tard(self, u):
        d = self.registre(); d['volumes'][u].update(nom_demande_le=0, demande_le=0); [json.dump(d, open(self.cfg + '/disques.json' + s, 'w')) for s in ('', '.bak')]
    def fin(self): super().fin(); sys.modules.pop('etiquette', None)


class Demon(Base):
    """Le service entier. À la fin de chaque essai : aucun appel à Kodi hors d'une liste fermée (jamais Clean ni Remove)."""
    PERMIS = {'JSONRPC.Ping', 'VideoLibrary.Scan', 'GUI.ShowNotification'}

    def banc(self, rep=None, **k):
        b = BancNom(**k); self.addCleanup(b.fin); self.addCleanup(lambda: self.assertLessEqual({m for m, _ in b.kodi.appels}, self.PERMIS))
        if rep:
            b.scenario(reponses=rep)
        return b

    def test_generique_renomme_avant_indexation(self):
        b = self.banc(OUI); b.inscrire(V0={'label': 'Ancien', 'statut': 'connu'}); u = b.neuf('A', 'Nouveau nom', SURS + ['Photos/a.txt']); b.brancher('A'); av = b.monde.contenu(b.images['A'][0])
        b.demarrer(); b.attendre('scan terminé'); self.assertEqual((b.nom('A'), sorted(b.chemins()), b.scans()), ('BOX-02', ['BOX-02/'], ['BOX-02/'])); self.assertEqual(b.monde.contenu(b.images['A'][0]), av)
        self.assertEqual([f[1:] for f in b.fenetres()], [['Disque « Nouveau nom » : lui donner un nom ?', ["Renommer « BOX-02 » (rien d'autre ne change)", 'Garder « Nouveau nom »'], -1]])
        r = b.registre(); v = r['volumes'][u]; self.assertEqual((v['label'], v['nom'], v['statut'], r['numeros']), ('BOX-02', 'BOX-02', 'connu', [2]))
        self.assertNotIn('Nouveau nom', open(b.profil + '/sources.xml').read()); self.assertIn('Nom du disque', b.notes())
        b.debrancher('A'); b.brancher('A'); b.attendre('scan terminé', 2); self.assertEqual((b.envois(), list(b.chemins())), (1, ['BOX-02/']))      # rebranché : plus rien à demander
        b.neuf('B', 'New Volume', SURS); b.brancher('B'); b.attendre('scan terminé', 3); self.assertEqual(b.nom('B'), 'BOX-03')

    def test_renomme_puis_question_du_contenu(self):
        b = self.banc(OUI); b.neuf('A', 'USB', DN.VRAC); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); self.assertEqual((b.chemins(), b.envois()), ({'BOX-01/Vrac/': ('movies', 0)}, 2))

    def test_refus_comme_avant_sans_renommer(self):
        b = self.banc(NON); u = b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé')
        self.assertEqual((b.nom('A'), list(b.chemins()), b.envois(), b.registre()['volumes'][u]['statut']), ('Nouveau nom', ['Nouveau nom/'], 1, 'connu'))
        b.debrancher('A'); b.un_jour_plus_tard(u); b.brancher('A'); b.attendre('scan terminé', 2); self.assertEqual((b.envois(), b.ecrits()), (1, []))

    def test_sans_reponse_puis_limite(self):
        b = self.banc(RETOUR); u = b.neuf('A', 'Nouveau nom', DN.VRAC); b.brancher('A'); b.demarrer(); b.attendre('garde son nom'); b.tourner(40)
        self.assertEqual((b.envois(), b.chemins(), b.nom('A')), (1, {}, 'Nouveau nom'))                       # pas de seconde fenêtre à quelqu'un qui n'est pas là
        b.debrancher('A'); b.brancher('A'); b.attendre('sans réponse', 2); b.tourner(30); noms = lambda: len([f for f in b.fenetres() if 'lui donner un nom' in f[1]]); self.assertEqual(noms(), 1)      # le jour même : pas de relance du nom
        for i in range(5):
            b.debrancher('A'); b.un_jour_plus_tard(u); b.brancher('A'); b.attendre('disque branché', i + 3); b.tourner(120)
        self.assertEqual((noms(), b.envois(), b.chemins()), (2, 4, {}))                                      # deux fois le nom, deux fois le contenu, puis plus rien

    def test_sans_reponse_contenu_evident_indexe(self):
        b = self.banc(RETOUR); b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); self.assertEqual((list(b.chemins()), b.nom('A')), (['Nouveau nom/'], 'Nouveau nom'))

    def test_jamais_enfants_et_attente_bornee(self):
        for cle, v in (('profil', 'Enfants'), ('enfant', '1')):
            b = self.banc(OUI); b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); setattr(b.kodi, cle, v); b.demarrer(); b.attendre('disque branché'); b.tourner(60); self.assertEqual((b.envois(), b.chemins()), (0, {}))
            b.arreter(); b.reglages['NOM_ATTENTE'] = .2; b.demarrer(); b.attendre('scan terminé'); self.assertEqual((b.envois(), b.nom('A'), list(b.chemins())), (0, 'Nouveau nom', ['Nouveau nom/']))      # l'écran ne s'y prête jamais : comme avant

    def test_pendant_un_film_l_attente_ne_compte_pas(self):
        b = self.banc(OUI); b.reglages['NOM_ATTENTE'] = .05; b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); b.kodi.lecture = True; b.demarrer(); b.attendre('disque branché'); b.tourner(80)
        self.assertEqual((b.envois(), b.chemins()), (0, {})); b.m.NOM_ATTENTE = 60; b.tourner(20); b.kodi.lecture = False; b.attendre('scan terminé'); self.assertEqual(b.nom('A'), 'BOX-01')

    def test_lecture_entre_reponse_et_renommage(self):
        b = self.banc(OUI); b.reglages['garde_kodi'] = lambda: 'lecture en cours'; b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); b.demarrer(); b.attendre('(refus)'); b.tourner(30)
        self.assertEqual((b.nom('A'), b.chemins(), b.registre().get('numeros')), ('Nouveau nom', {}, None)); b.arreter(); b.reglages.clear(); b.debrancher_net('A'); b.demarrer(); b.brancher('A'); b.attendre('scan terminé')
        self.assertEqual((b.nom('A'), b.envois()), ('BOX-01', 2))                                             # la question revient au branchement suivant

    def test_panne_rien_indexe_puis_reprise(self):
        b = self.banc(OUI); b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); b.monde.panne('ecrire'); b.demarrer(); b.attendre('(ancien)'); b.tourner(30); self.assertEqual((b.nom('A'), b.chemins(), b.registre()['numeros']), ('Nouveau nom', {}, [1]))
        b.debrancher('A'); b.brancher('A'); b.attendre('scan terminé'); self.assertEqual(b.nom('A'), 'BOX-02')

    def test_pas_de_question_inutile(self):
        b = self.banc(OUI); b.neuf('A', 'Nouveau nom', ['notes/a.txt']); b.brancher('A'); b.demarrer(); b.attendre('aucune vidéo'); b.tourner(30); self.assertEqual(b.envois(), 0); b.debrancher('A')
        b.neuf('B', 'Films maison', SURS); b.brancher('B'); b.attendre('scan terminé'); self.assertEqual((b.envois(), b.nom('B')), (0, 'Films maison'))
        b.neuf('C', 'Nouveau nom', SURS); b.monde.options(b.images['C'][0], 'ro'); b.brancher('C'); b.attendre('non proposé : le disque est en lecture seule'); b.attendre('scan terminé', 2); self.assertEqual(b.envois(), 0)

    def test_disque_actuel_jamais_questionne(self):
        """« Nouveau nom » déjà indexé : le service ne lui demande rien (c'est disque-box-renommer.py qui le fera)."""
        b = self.banc(OUI); json.dump({'Nouveau nom': {'sources': []}}, open(b.cfg + '/etat.json', 'w')); b.neuf('A', 'Nouveau nom', DN.VRAC); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); b.brancher('A'); b.attendre('scan terminé', 2)
        self.assertEqual((b.envois(), b.nom('A')), (0, 'Nouveau nom'))

    def test_nommer_en_simulation_n_ecrit_rien(self):
        b = self.banc(); b.neuf('A', 'Nouveau nom', SURS); b.brancher('A'); m = b.module(); av = sorted(os.listdir(b.cfg)); bl, q = m.nommer('Nouveau nom', b.media + '/Nouveau nom', {}, {}, ecrire=False)
        self.assertEqual((bl, q['neuf'], sorted(f for f in os.listdir(b.cfg) if f != '__pycache__')), (False, 'BOX-01', av)); self.assertFalse([c for c in b.monde.cmds() if 'umount' in c])

    # ---- brancher, retirer, ajouter un disque ne casse rien (demande du 30/12)
    def changer_de_nom(self, b, neuf='PC du salon'):
        """Disque connu et indexé sous « Films maison », puis étiquette changée ailleurs."""
        u = b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); b.graver('A', neuf); av = b.chemins(), b.etats(), open(b.profil + '/sources.xml').read()
        b.brancher('A'); return u, av

    def test_1_connu_sous_un_autre_nom(self):
        b = self.banc(NON); u, av = self.changer_de_nom(b); b.attendre('garde son nom'); b.tourner(40)
        self.assertEqual((b.chemins(), b.etats(), open(b.profil + '/sources.xml').read()), av); self.assertEqual((len(b.scans()), b.registre()['volumes'][u]['label'], b.nom('A')), (1, 'Films maison', 'PC du salon'))
        self.assertIn('disque connu sous le nom « Films maison », monté sous « PC du salon » : rien n\'est analysé', b.journal()); self.assertIn('remettre "PC du salon"', b.journal())
        self.assertEqual(b.fenetres()[-1][1:3], ["Ce disque s'appelait « Films maison ». Lui remettre ce nom ?", ['Remettre « Films maison »', 'Pas maintenant']])
        b.debrancher('A'); b.brancher('A'); b.attendre('rien n\'est analysé', 2); b.tourner(30); self.assertEqual((b.envois(), b.notes().count('Disque « PC du salon »')), (1, 1)); self.assertEqual((b.chemins(), b.etats()), av[:2])      # le même jour : dit à l'écran, sans fenêtre
        self.assertEqual(b.m.commande_remettre('PC du salon'), ''); b.attendre('scan terminé', 2); self.assertEqual((b.nom('A'), b.chemins(), len(b.registre()['volumes'])), ('Films maison', av[0], 1)); self.assertNotEqual(b.m.commande_remettre('Films maison'), '')

    def test_1_oui_a_l_ecran(self):
        b = self.banc(OUI); u, av = self.changer_de_nom(b); b.attendre('scan terminé', 2); self.assertEqual((b.nom('A'), b.chemins(), b.registre()['volumes'][u]['label'], len(b.scans())), ('Films maison', av[0], 'Films maison', 2)); self.assertNotIn('numeros', b.registre())

    def test_1_film_ou_enfants_rien_non_plus(self):
        b = self.banc(OUI); b.reglages['NOM_ATTENTE'] = .05; u = b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); b.graver('A', 'Autre'); av = b.chemins()
        b.kodi.profil = 'Enfants'; b.brancher('A'); b.attendre('rien n\'est analysé'); b.tourner(80); self.assertEqual((b.chemins(), b.envois()), (av, 0)); b.kodi.profil = 'home'; b.attendre('scan terminé', 2); self.assertEqual((b.envois(), b.nom('A')), (1, 'Films maison'))                                                    # l'attente bornée ne vaut pas ici

    def test_2_deux_disques_de_meme_nom(self):
        for suffixe in ('-%d', '_%d', ' (%d)', '%d'):
            b = self.banc(NON, suffixe=suffixe); ua = b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); av, ea = b.chemins(), b.etats()['Films maison']
            ub = b.neuf('B', 'Films maison', FILMS); n = b.brancher('B'); self.assertEqual(n, 'Films maison' + suffixe % 2); b.attendre('scan terminé', 2)
            self.assertEqual(b.fenetres()[-1][1], "Un autre disque s'appelle déjà « Films maison ». Renommer celui-ci ?"); self.assertEqual(b.chemins(), dict(av, **{n + '/': ('movies', 1)}))      # ses sources à lui, son type à lui
            self.assertEqual((b.etats()['Films maison']['sources'], b.etats()['Films maison']['contenus']), (ea['sources'], ea['contenus'])); self.assertEqual({k: v['label'] for k, v in b.registre()['volumes'].items()}, {ua: 'Films maison', ub: n})
            b.debrancher('A'); b.debrancher('B'); ch, et = b.chemins(), b.etats(); self.assertEqual(b.brancher('B'), 'Films maison'); b.attendre('disque connu sous le nom « %s »' % n); b.tourner(40)         # B revient seul : il prend le dossier de A, rien n'est mélangé
            self.assertEqual((b.chemins(), b.etats(), b.registre()['volumes'][ua]['label']), (ch, et, 'Films maison'))

    def test_2_second_renomme(self):
        b = self.banc(OUI); ua = b.neuf('A', 'BOX-01', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); self.assertEqual((b.envois(), b.registre()['numeros']), (0, [1])); b.neuf('B', 'BOX-01', FILMS); b.brancher('B'); b.attendre('scan terminé', 2)
        self.assertEqual((b.nom('A'), b.nom('B'), b.chemins()), ('BOX-01', 'BOX-02', {'BOX-01/': ('tvshows', 0), 'BOX-02/': ('movies', 1)}))

    def test_2_l_intrus_arrive_le_premier(self):
        b = self.banc(RETOUR); b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); av = b.chemins(), b.etats(); b.neuf('B', 'Films maison', FILMS); b.brancher('B'); b.attendre('garde son nom')
        open(b.t + '/udev/b0:0', 'w').write('E:ID_FS_LABEL_ENC=Films\\x20maison\n'); b.brancher('A'); b.attendre('un autre disque occupe « Films maison »'); b.tourner(40); self.assertEqual((b.chemins(), b.etats()), av); self.assertIn('Disque « Films maison »', b.notes())

    def test_3_inconnu_au_nom_d_un_connu_absent(self):
        for rep, nom in ((NON, 'Films maison'), (RETOUR, 'Films maison'), (OUI, 'BOX-02')):
            b = self.banc(rep); ua = b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); av, ea, va = b.chemins(), b.etats(), b.registre()['volumes'][ua]
            ub = b.neuf('B', 'Films maison', FILMS); b.brancher('B'); b.attendre('scan terminé' if rep is OUI else 'garde son nom', 2 if rep is OUI else 1); b.tourner(40); self.assertEqual((b.nom('B'), b.registre()['volumes'][ua]), (nom, va))
            self.assertEqual(b.chemins(), dict(av, **({'BOX-02/': ('movies', 1)} if rep is OUI else {}))); self.assertEqual({k: v for k, v in b.etats().items() if k != 'BOX-02'}, ea); self.assertNotEqual(b.registre()['volumes'][ub]['statut'], 'connu' if rep is not OUI else '')
            b.debrancher('B'); b.brancher('A'); b.attendre('scan terminé', 3 if rep is OUI else 2); self.assertEqual({k: v for k, v in b.chemins().items() if 'BOX' not in k}, av)                         # le vrai revient : reconnu, comme avant

    def test_4_retire_pendant_l_analyse(self):
        """Une analyse de Kodi qui dure ; le disque part, puis revient : aucune fiche retirée, l'analyse de ce seul disque reprend."""
        for vite in (False, True):
            b = self.banc(); b.neuf('Z', 'Autre disque', FILMS); b.neuf('A', 'Films maison', SURS); b.brancher('Z'); b.demarrer(); b.attendre('scan terminé'); b.kodi.vrais.add('Library.IsScanningVideo'); b.m.kodi_pret_vrai = b.m.kodi_pret
            def pret():                                # l'analyse simulée commence après le contrôle, comme dans Kodi
                b.kodi.vrais.discard('Library.IsScanningVideo'); r = b.m.kodi_pret_vrai(); b.kodi.vrais.add('Library.IsScanningVideo'); return r
            b.m.kodi_pret = pret; b.brancher('A'); b.attendre_scan('Films maison/')
            c = sqlite3.connect(b.profil + '/Database/MyVideos131.db'); c.execute("insert into files values (1,(select idPath from path where strPath like '%Films maison/'),'x.mkv',2,'hier')"); c.execute('insert into episode values (1,1)'); c.commit(); av = list(c.iterdump())
            b.monde.debrancher(b.images['A'][0])
            if vite:
                b.brancher('A')                        # remis avant que le service ne s'en aperçoive
            else:
                b.attendre('disque retiré, analyse à reprendre'); b.attendre('disque retiré : Films maison')
            self.assertEqual(list(c.iterdump()), av); n = len(b.scans()); b.m.kodi_pret = b.m.kodi_pret_vrai; b.kodi.vrais.discard('Library.IsScanningVideo') if not vite else b.attendre('disque retiré, analyse à reprendre'); b.kodi.vrais.discard('Library.IsScanningVideo')
            if not vite:
                b.brancher('A')
            t = time.time; b.m.time.time = lambda: t() + 40; b.attendre('scan terminé', 2); self.assertEqual(b.scans()[n:], ['Films maison/']); self.assertEqual(list(c.iterdump()), av); c.close()

    def test_3_echange_pendant_une_analyse(self):
        """Pendant l'analyse, le disque est remplacé par un autre du même nom avant que le service ne le voie : l'autre n'est jamais pris pour lui."""
        b = self.banc(RETOUR); ua = b.neuf('A', 'Films maison', SURS); ub = b.neuf('B', 'Films maison', FILMS); b.brancher('A'); b.demarrer(); pret = b.m.kodi_pret
        def pret_long(): r = pret(); b.kodi.vrais.add('Library.IsScanningVideo'); return r
        b.m.kodi_pret = pret_long; b.attendre_scan('Films maison/'); av = b.chemins(); b.monde.debrancher(b.images['A'][0]); b.brancher('B'); b.attendre('un autre disque a pris sa place'); b.m.kodi_pret = pret; b.kodi.vrais.clear(); t = time.time; b.m.time.time = lambda: t() + 40
        b.attendre('est le nom d\'un autre disque connu'); b.tourner(60); self.assertEqual((b.scans(), b.chemins(), b.registre()['volumes'][ua]['label']), (['Films maison/'], av, 'Films maison'))

    def test_5_sans_uuid_comme_avant(self):
        b = self.banc(OUI); b.neuf('A', 'Nouveau nom', SURS, uuid=False); b.neuf('B', 'Boîte', DN.VRAC, uuid=False); b.brancher('A'); b.brancher('B'); b.demarrer(); b.attendre('scan terminé'); b.attendre('volume sans identifiant : pas de question possible'); b.debrancher('A'); b.brancher('A'); b.attendre('scan terminé', 2)
        self.assertEqual((b.envois(), b.chemins(), b.registre()['volumes'], b.ecrits()), (0, {'Nouveau nom/': ('tvshows', 0)}, {}, [])); self.assertNotIn('non proposé', b.journal())

    def test_aucun_chemin_n_appelle_clean_ni_remove(self):
        """Lu dans l'arbre du code : chaque appel à Kodi a un nom écrit en clair, d'une liste fermée ; une seule commande (RunScript de question.py) ; rien n'est effacé dans la base hors de « oublier », qui n'est pas le démon."""
        appels, sql, envois = set(), {}, []
        for f in ('usb-bibliotheque.py', 'disque_neuf.py', 'etiquette.py', 'question.py', 'renommer_box.py'):
            a = ast.parse(open(KIT + '/' + f, encoding='utf-8').read())
            for fn in [x for x in ast.walk(a) if isinstance(x, ast.FunctionDef)] + [a]:
                for x in ast.walk(fn):
                    if isinstance(x, ast.Call) and getattr(x.func, 'attr', getattr(x.func, 'id', '')) in ('appel', 'rpc', 'executeJSONRPC'):
                        self.assertIsInstance(x.args[0], ast.Constant, '%s:%d' % (f, x.lineno)); appels.add(x.args[0].value)
                    if isinstance(x, ast.Constant) and isinstance(x.value, str):
                        if re.search(r'\bdelete\s+from\b|\bdrop\s+table\b', x.value, re.I) and fn is not a: sql.setdefault(f, set()).add(fn.name)
                        if '--action=' in x.value or 'executebuiltin' in x.value: envois.append(x.value)
        self.assertEqual(appels, {'JSONRPC.Ping', 'Player.GetActivePlayers', 'Profiles.GetCurrentProfile', 'XBMC.GetInfoBooleans', 'XBMC.GetInfoLabels', 'VideoLibrary.Scan', 'GUI.ShowNotification'}); self.assertEqual(sql, {'usb-bibliotheque.py': {'commande_oublier'}, 'renommer_box.py': {'ranger_base'}})
        self.assertEqual(set(envois), {'--action=RunScript(', '--action=change'}); d = open(KIT + '/usb-bibliotheque.py').read(); corps = d[d.index('def demon('):d.index('def commande_remettre(')]; self.assertNotIn('oublier', corps)


def _debrancher_net(self, cle): self.monde.debrancher(self.images[cle][0])
def _attendre_scan(self, d, s=10):
    fin = time.time() + s
    while d not in self.scans():
        assert time.time() < fin, self.journal(); time.sleep(.02)
BancNom.debrancher_net, BancNom.attendre_scan = _debrancher_net, _attendre_scan


class AncienCode(Base):
    """Les défauts 1 à 3 existent bien dans la version en place depuis le 28/12 (mêmes situations que Demon)."""
    def banc(self, rep=None, **k):
        r = subprocess.run(['git', '-C', ICI, 'show', AVANT + ':plan/am6b/kit/usb-bibliotheque/usb-bibliotheque.py'], capture_output=True, text=True)
        if r.returncode:
            self.skipTest('version témoin absente de ce dépôt')
        b = BancNom(source=r.stdout.replace("startswith('/dev/')", "startswith('/')"), **k); self.addCleanup(b.fin); b.scenario(reponses=rep or NON); return b

    def test_1_doublon(self):
        b = self.banc(); b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); b.graver('A', 'PC du salon'); b.brancher('A'); b.attendre('scan terminé', 2)
        self.assertEqual(sorted(b.chemins()), ['Films maison/', 'PC du salon/']); self.assertEqual(b.scans(), ['Films maison/', 'PC du salon/'])

    def test_2_second_revenu_seul_melange(self):
        b = self.banc(); b.neuf('A', 'Films maison', SURS); b.neuf('B', 'Films maison', FILMS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.brancher('B'); b.attendre('scan terminé', 2)
        self.assertEqual(b.chemins()['Films maison-2/'], ('movies', 1)); b.debrancher('A'); b.debrancher('B'); b.brancher('B'); b.attendre('scan terminé', 3)      # branché en second, il était bien suivi à part ; revenu seul, il entre chez A
        self.assertEqual(b.scans()[-1], 'Films maison/'); self.assertEqual(b.chemins()['Films maison/'], ('tvshows', 0))                                            # des films analysés avec les réglages de séries de l'autre

    def test_3_inconnu_melange_au_connu(self):
        b = self.banc(); ua = b.neuf('A', 'Films maison', SURS); b.brancher('A'); b.demarrer(); b.attendre('scan terminé'); b.debrancher('A'); ub = b.neuf('B', 'Films maison', FILMS); b.brancher('B'); b.attendre('scan terminé', 2)
        self.assertEqual((b.scans(), b.chemins()), (['Films maison/'] * 2, {'Films maison/': ('tvshows', 0)})); self.assertEqual(b.etats()['Films maison']['contenus'], ['movies'])      # son état remplace celui de A


# ------------------------------------------------------------------ disque déjà dans la bibliothèque
SCHEMA = open(ICI + '/disques-noms/schema-MyVideos131.sql', encoding='utf-8').read()
ANCIEN = 'Nouveau nom'
S1, S2, F1 = 'Première Série (2001)', "L'Autre & Cie", 'Un Film (1999)'


def coder(s): return ''.join(c if c.isalnum() and c.isascii() or c in '-_.!()' else ''.join('%%%02x' % o for o in c.encode()) for c in s)


class FauxBox(Base):
    """/storage complet, base au schéma de Kodi 21, disque « Nouveau nom » : 2 séries, 8 épisodes dont 3 vus et 1 repris, 1 film dans son dossier ; un voisin « Nouveau nom 2 »."""
    FICHIERS = ['%s/Season 01/Première Série S01E0%d.mkv' % (S1, i) for i in range(1, 6)] + ["%s/L'Autre S02E0%d.mkv" % (S2, i) for i in range(1, 4)] + [F1 + '/Un Film.mkv', S2 + "/L'Autre S02E01.fr.srt"]

    def box(self):
        m = self.monde(); self.d, self.u = m.creer(ANCIEN, fichiers=self.FICHIERS); m.brancher(self.d); self.V = m.media + '/' + ANCIEN; self.N = m.media + '/BOX-01'
        self.ud, self.cfg = m.r + '/storage/.kodi/userdata', m.r + '/storage/.config/usb-bibliotheque'; self.home = self.ud + '/profiles/home'
        for d in (self.home + '/Database', self.cfg, m.r + '/etc', self.ud + '/addon_data/x'):
            os.makedirs(d)
        open(m.r + '/etc/os-release', 'w').write('NAME="Eclipse"\nID="coreelec"\n'); m.appel('systemctl', 'start', 'kodi')
        self.db = self.home + '/Database/MyVideos131.db'; c = sqlite3.connect(self.db); c.executescript(SCHEMA); c.execute('insert into version values (131,1)'); self.peupler(c); c.commit(); c.close(); os.chmod(self.db, 0o640)
        x = ''.join('        <source>\n            <name>%s</name>\n            <path pathversion="1">%s/</path>\n        </source>\n' % (escape(n), escape(p)) for n, p in (('USB %s – Séries' % ANCIEN, self.V), ('Voisin', self.V + ' 2')))
        for f in (self.home, self.ud):
            open(f + '/sources.xml', 'w').write('<sources>\n    <video>\n%s    </video>\n</sources>\n' % x)
        open(self.home + '/favourites.xml', 'w').write('<favourites><favourite name="S">ActivateWindow(Videos,&quot;%s/&quot;,return)</favourite></favourites>' % self.V)
        for s in ('', '.bak'):
            json.dump({'version': 1, 'a_adopter': [], 'volumes': {self.u: {'statut': 'connu', 'label': ANCIEN, 'vu': 'x'}}}, open(self.cfg + '/disques.json' + s, 'w'))
        for f in ('usb-bibliotheque.py', 'etiquette.py', 'disque_neuf.py', 'question.py'):
            shutil.copy(KIT + '/' + f, self.cfg)
        json.dump({ANCIEN: {'sources': [self.V + '/'], 'contenus': ['tvshows'], 'vu': 'x'}}, open(self.cfg + '/etat.json', 'w'))
        open(self.ud + '/addon_data/x/a.json', 'w').write(self.V + '/x')
        self.kodi = DN.FauxKodi(); self.kodi.start(); self.addCleanup(self.kodi.s.close); self.no = 0; open(m.r + '/cmds', 'w').close()
        return m

    def peupler(self, c):
        V, n = self.V, {}
        def path(p, contenu=None, haut=None):
            if p not in n:
                n[p] = c.execute('insert into path (strPath,strContent,strScraper,strHash,idParentPath) values (?,?,?,?,?)', (p, contenu, 'metadata.x' if contenu else None, 'H', haut)).lastrowid
            return n[p]
        def episode(i, f, ch, idp, serie, saison): c.execute('insert into episode (idEpisode,idFile,c00,c12,c13,c18,c19,idShow,idSeason) values (?,?,?,?,?,?,?,?,?)', (i, f, 'Titre inventé %d' % i, 1, i, ch, str(idp), serie, saison))
        r = path(V + '/', 'tvshows'); path('smb://10.0.0.10/media/tv/', 'tvshows'); w = path(V + ' 2/', 'tvshows'); path('udf://%s/BDMV/' % coder(V + '/x.iso'))
        for s, t in ((1, S1), (2, S2)):
            c.execute('insert into tvshow (idShow,c00,c01) values (?,?,?)', (s, t, 'Il cherche son Nouveau nom dans /un livre')); c.execute('insert into tvshowlinkpath values (?,?)', (s, path('%s/%s/' % (V, t), None, r))); c.execute('insert into seasons (idSeason,idShow,season) values (?,?,1)', (s, s))
        for i, f in enumerate((x for x in self.FICHIERS if x.endswith('.mkv')), 1):
            d, b = os.path.split(f); p = path(V + '/' + d + '/', None, n.get(V + '/' + os.path.dirname(d) + '/', r)); vu = i in (1, 2, 6)
            c.execute('insert into files values (?,?,?,?,?,?)', (i, p, b, 1 if vu else None, '2026-12-0%d' % i if vu else None, 'x')); c.execute("insert into art (media_id,media_type,type,url) values (?,'episode','thumb',?)", (i, 'image://video@%s/' % coder(V + '/' + f)))
            if i < 9:
                episode(i, i, V + '/' + f, p, 1 + (i > 5), 1 + (i > 5))
            else:
                c.execute('insert into movie (idMovie,idFile,c00,c22,c23) values (1,?,?,?,?)', (i, 'Un Film', V + '/' + d + '/', str(r)))
                c.execute("insert into videoversiontype values (40400,'Standard',0,0)"); c.execute("insert into videoversion values (?,1,'movie',0,40400)", (i,))
        c.execute('insert into bookmark (idFile,timeInSeconds,totalTimeInSeconds,type) values (3,600,1800,1)'); episode(99, 1, V + '/' + self.FICHIERS[0], n[V + '/%s/Season 01/' % S1], -1, None)
        c.execute("insert into files values (50,?,'v.mkv',4,'hier','x')", (w,)); episode(50, 50, V + ' 2/v.mkv', w, 1, 1)
        for u in ('image://video@%s/' % coder(V + ' 2/v.mkv'), 'bluray://udf%%3a%%2f%%2f%s/' % coder(coder(V + '/x.iso'))):
            c.execute("insert into art (media_id,media_type,type,url) values (50,'episode','x',?)", (u,))

    def deposer(self, L=()):
        self.no += 1; d = self.dernier = self.m.r + '/storage/backup-claude-2026-%d' % self.no; os.makedirs(d); shutil.copy(KIT + '/etiquette.py', d); s = open(KIT + '/renommer_box.py').read()
        for a, b in L:
            self.assertEqual(s.count(a), 1, a); s = s.replace(a, b)
        open(d + '/renommer_box.py', 'w').write(s); return d

    def demon(self, source=None, rep=None):
        """La box redémarre : le service (version du kit, ou `source`) tourne sur ce /storage et ce disque. -> son journal."""
        b = BancNom(source=source); self.addCleanup(b.fin); b.kodi.s.close(); b.kodi = self.kodi; b.media, b.profil, b.cfg_banc = self.m.media, self.home, b.cfg
        if rep: b.scenario(reponses=rep)
        b.monde = self.m
        def module():
            m = DN.Banc.module(b); m.ETAT, m.DISQUES, m.MOUNTINFO, m.PAR_UUID, m.QUESTION_ACCUSE = self.cfg + '/etat.json', self.cfg + '/disques.json', self.m.mountinfo, self.m.uuid, 4
            if hasattr(m, 'etiquettes'): m.DEV, m.RENOMMAGE = self.m.dev, self.cfg + '/renommage-en-cours.json'; sys.modules.pop('etiquette', None); self.m.regler(m.etiquettes())
            return m
        b.module = module; os.environ['PATH'] = self.m.r + '/bin:' + VRAI_PATH; b.demarrer(); b.attendre('disque branché'); b.tourner(60); b.arreter(); return b
    def commande(self, d, mode): return [sys.executable, '-I', d + '/renommer_box.py', mode], dict(os.environ, DBR_RACINE=self.m.r, DBR_PORT=str(self.kodi.port))

    def lancer(self, mode, modifie=(), **P):
        """renommer_box.py dans son dossier d'opération, comme l'outil de la station le dépose."""
        c, e = self.commande(self.deposer(modifie), mode); r = subprocess.run(c, input=json.dumps(dict({'ancien': ANCIEN, 'neuf': 'BOX-01', 'moves': []}, **P)), capture_output=True, text=True, env=e, timeout=120); self.sortie = r.stdout + r.stderr
        return json.loads(r.stdout.split('BILAN ')[-1]) if 'BILAN ' in r.stdout else None

    def sql(self, q, *a):
        c = sqlite3.connect(self.db)
        try:
            r = c.execute(q, a).fetchall(); c.commit(); return r
        finally:
            c.close()
    def dump(self): c = sqlite3.connect(self.db); r = list(c.iterdump()); c.close(); return r
    def fichiers(self): return {f: json.load(open(f)) if 'json' in f else open(f).read() for f in (self.home + '/sources.xml', self.ud + '/sources.xml', self.home + '/favourites.xml', self.cfg + '/disques.json', self.cfg + '/disques.json.bak', self.cfg + '/etat.json')}
    def photo(self): return self.dump(), self.fichiers(), self.m.etiquette(self.d), self.m.contenu(self.d), os.listdir(self.m.media)
    def services(self): return json.load(open(self.m.r + '/services.json'))
    def intact(self, av, r, motif):
        self.assertFalse(r['ok'], r); self.assertRegex(r['erreur'], motif); [self.assertEqual(a, b) for a, b in zip(av, self.photo())]
        self.assertEqual(self.services(), {'kodi': True, 'usb-bibliotheque': True}); self.assertNotIn('INCOMPLÈTE', r['erreur'])


COMPTES = {'episodes': 8, 'episodes_vus': 3, 'episodes_repris': 1, 'films': 1, 'films_vus': 0, 'films_repris': 0, 'series': 2, 'fichiers': 9, 'lignes_episode': 9, 'vignettes': 9}
COUPE = "; raise Arret('coupé')\n"


class Existant(FauxBox):
    def test_simuler_n_ecrit_rien(self):
        self.box(); av = self.photo(); s = open(self.db, 'rb').read(); r = self.lancer('simuler'); self.assertTrue(r['ok'], r); self.assertEqual((self.photo(), open(self.db, 'rb').read()), (av, s))
        self.assertEqual((r['comptes'], r['colonnes']), (COMPTES, {'art.url': 10, 'episode.c18': 9, 'movie.c22': 1, 'path.strPath': 6})); self.assertEqual(r['autres_fichiers_non_modifies'], ['/storage/.kodi/userdata/addon_data/x/a.json'])
        self.assertFalse([c for c in self.m.cmds() if c.startswith('systemctl') or 'umount' in c]); self.assertEqual(len(r['fichiers']), 6)

    def test_appliquer_verifier_retour(self):
        self.box(); os.chmod(self.home + '/sources.xml', 0o600); av = self.photo(); r = self.lancer('appliquer'); self.assertTrue(r['ok'], r); op = self.dernier; V, N = self.V + '/', self.N + '/'; self.assertEqual((r['avant'], r['apres']), (COMPTES, COMPTES))
        self.assertEqual((self.m.etiquette(self.d), arbre(self.N), self.services()), ('BOX-01', av[3], {'kodi': True, 'usb-bibliotheque': True}))
        self.assertEqual(self.dump(), [l.replace(V, N).replace(coder(V), coder(N)).replace(coder(coder(V)), coder(coder(N))) for l in av[0]])      # rien d'autre n'a bougé, voisin « Nouveau nom 2 » compris
        f = self.fichiers(); d = f[self.cfg + '/disques.json']; v = d['volumes'][self.u]; self.assertEqual((v['label'], v['nom'], v['statut'], d['numeros']), ('BOX-01', 'BOX-01', 'connu', [1])); self.assertEqual(f[self.cfg + '/etat.json'], {'BOX-01': {'sources': [N], 'contenus': ['tvshows'], 'vu': 'x'}})
        x = f[self.home + '/sources.xml']; self.assertIn('USB BOX-01 – Séries', x); self.assertIn('>%s 2/<' % self.V, x); self.assertEqual(x, f[self.ud + '/sources.xml']); self.assertIn(N + '&quot;', f[self.home + '/favourites.xml']); self.assertEqual([os.stat(x).st_mode & 0o777 for x in (self.db, self.home + '/sources.xml')], [0o640, 0o600])
        c = self.m.cmds(); self.assertLess(c.index('systemctl stop usb-bibliotheque'), c.index('systemctl stop kodi')); self.assertLess(c.index('systemctl stop kodi'), c.index('ntfslabel /dev/sdb1 BOX-01')); self.assertEqual(self.kodi.appels, [])
        self.assertTrue(self.lancer('verifier')['ok']); self.assertFalse(self.lancer('appliquer')['ok'])          # deux fois : refusé
        self.sql("update files set playCount=1, lastPlayed='2026-12-31' where idFile=4")                          # vu depuis : gardé au retour
        r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); self.assertEqual(r['apres'], dict(COMPTES, episodes_vus=4)); self.sql('update files set playCount=null, lastPlayed=null where idFile=4'); ap = self.photo()
        self.assertEqual((ap[0], self.sans_numeros(ap[1]), ap[2:]), (av[0], av[1], av[2:])); r = self.lancer('appliquer'); self.assertTrue(r['ok'], r)                   # et l'on peut recommencer

    def sans_numeros(self, f): [x.pop('numeros', None) for x in f.values() if isinstance(x, dict)]; return f

    def test_copie_exacte(self):
        self.box(); av = self.photo(); self.assertTrue(self.lancer('appliquer')['ok']); op = self.dernier
        with open(self.db, 'r+b') as f:
            f.write(b'abime' * 400)
        r = self.lancer('copie', dossier_copie=op); self.assertTrue(r['ok'], r); self.assertEqual(self.photo(), av)

    def test_refus_avant_tout(self):
        self.box(); av = self.photo(); k = self.kodi; k.lecture = True; self.intact(av, self.lancer('appliquer'), 'lecture en cours'); k.lecture = False
        k.vrais = {'Library.IsScanningVideo'}; self.intact(av, self.lancer('appliquer'), 'analyse'); k.vrais = set(); p, k.port = k.port, 9; self.intact(av, self.lancer('appliquer'), 'ne répond pas'); k.port = p
        self.intact(av, self.lancer('appliquer', neuf='Films'), 'nom refusé'); self.intact(av, self.lancer('appliquer', ancien='Absent'), 'aucun disque monté'); self.assertFalse([c for c in self.m.cmds() if ' stop ' in c])
        d = json.load(open(self.cfg + '/disques.json')); d['numeros'] = [1]; json.dump(d, open(self.cfg + '/disques.json', 'w')); av = self.photo(); self.intact(av, self.lancer('appliquer'), 'déjà été donné')
        self.sql('insert into path (strPath) values (?)', self.m.media + '/BOX-02/x/'); av = self.photo(); self.intact(av, self.lancer('appliquer', neuf='BOX-02'), 'contient déjà')

    def test_base_abimee_refusee(self):
        self.box(); p = self.sql("select rootpage from sqlite_master where name='ix_path'")[0][0]; b = bytearray(open(self.db, 'rb').read()); b[(p - 1) * 4096 + 8:(p - 1) * 4096 + 40] = b'\xff' * 32; open(self.db, 'wb').write(b)
        r = self.lancer('appliquer'); self.assertFalse(r['ok']); self.assertRegex(r['erreur'], 'abîmée|malformed'); self.assertEqual((self.m.etiquette(self.d), open(self.db, 'rb').read()), (ANCIEN, bytes(b)))
        self.box(); c = sqlite3.connect(self.db); c.executescript('drop index ix_path2; create index ix_path2 on path (idParentPath) where idPath>3;'); c.execute('pragma writable_schema=on'); c.execute("update sqlite_master set sql=replace(sql,' where idPath>3','') where name='ix_path2'"); c.commit(); c.close()      # index incomplet : toutes les lectures marchent, seule l'intégrité le dit
        r = self.lancer('appliquer'); self.assertFalse(r['ok']); self.assertIn('base vidéo abîmée', r['erreur']); self.assertEqual(self.m.etiquette(self.d), ANCIEN)

    def test_pannes(self):
        for p, motif in (('ecrire', 'a refusé'), ('perime', 'monté sous'), ('umount', 'encore utilisé'), ('kodi-tetu', "ne s'arrête pas"), ('stop-usb-bibliotheque', "ne s'arrête pas")):
            with self.subTest(p):
                self.box(); av = self.photo(); self.m.panne(p); self.intact(av, self.lancer('appliquer', [('ARRET_KODI = 45', 'ARRET_KODI = 1')]), motif)

    def test_echec_a_chaque_etape_tout_revient(self):
        """Échec provoqué autour de chaque étape : étiquette, base, fichiers et services comme avant."""
        E = "        noter(J, etape='%s')\n"
        for a, b in ((E % 'base', E[:-1] % 'base' + COUPE), ("            con.execute('commit')\n", "            con.execute('commit')\n            if 'repetition' not in p: raise Arret('coupé')\n"), (E % 'fichiers', E[:-1] % 'fichiers' + COUPE), ("            deposer(f, c)\n        reste", "            deposer(f, c)" + COUPE + "        reste"),
                     ("        noter(J, etape='fait', ", "        raise Arret('coupé')\n        noter(J, etape='fait', "), ("            travail_base(rep, ", "            raise Arret('coupé')\n            travail_base(rep, ")):
            with self.subTest(b):
                self.box(); av = self.photo(); self.intact(av, self.lancer('appliquer', [(a, b)]), 'coupé')

    def test_pannes_sans_marque(self):
        """Échec défait par l'outil lui-même : le service n'est pas laissé bloqué."""
        self.box(); self.m.panne('ecrire'); self.assertFalse(self.lancer('appliquer')['ok']); self.assertFalse(os.path.exists(self.cfg + '/renommage-en-cours.json')); self.assertTrue(self.lancer('appliquer')['ok'])

    def test_coupure_d_un_retour_seul(self):
        """Opération réussie, puis courant coupé pendant son --retour : la marque nomme l'opération d'origine, et le même --retour finit le travail."""
        for p in Coupure.P:
            self.box(); av = self.photo(); self.assertTrue(self.lancer('appliquer', moves=self.LISTE)['ok']); op = self.dernier; self.assertIsNone(self.lancer('retour', [Coupure.P[p]], dossier_copie=op)); Coupure.rallumer(self)
            m = json.load(open(self.cfg + '/renommage-en-cours.json')); self.assertEqual(m['dossier'], op); r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); self.assertEqual((self.photo()[2:], r['apres']), (av[2:], COMPTES))

    def test_controle_des_comptes(self):
        """Une modification qui perdrait un « vu » est refusée par la répétition, avant de toucher au disque."""
        self.box(); av = self.photo(); a = "            touche = remplacer("; self.intact(av, self.lancer('appliquer', [(a, "            con.execute('update files set playCount=null where idFile=2')\n" + a)]), 'comptes différents'); self.assertFalse([c for c in self.m.cmds() if 'BOX-01' in c])

    def test_coupure_apres_l_etiquette(self):
        """Script tué net entre l'étiquette et la base (coupure de courant) : --retour remet tout."""
        self.box(); av = self.photo(); E = "        noter(J, etape='base')"; self.assertIsNone(self.lancer('appliquer', [(E + '\n', E + '; os._exit(9)\n')])); self.assertEqual((self.m.etiquette(self.d), self.dump()), ('BOX-01', av[0])); op = self.dernier
        [self.m.appel('systemctl', 'start', s) for s in ('kodi', 'usb-bibliotheque')]; r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); ap = self.photo(); self.assertEqual((ap[0], self.sans_numeros(ap[1])) + ap[2:], av)

    def test_liaison_coupee(self):
        """Sortie fermée et SIGHUP (liaison SSH tombée) : l'opération va au bout et laisse son bilan."""
        self.box(); d = self.deposer(); c, e = self.commande(d, 'appliquer'); p = subprocess.Popen(c, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=e); p.stdout.close(); p.stdin.write(json.dumps({'ancien': ANCIEN, 'neuf': 'BOX-01'}).encode()); p.stdin.close()
        fin = time.time() + 20
        while not os.path.exists(d + '/journal.json') and time.time() < fin:
            time.sleep(.01)
        p.send_signal(1); p.wait(60); self.assertTrue(json.load(open(d + '/bilan.json'))['ok']); self.assertEqual(self.services(), {'kodi': True, 'usb-bibliotheque': True}); self.assertTrue(self.lancer('verifier')['ok'])

    # rangement interne
    LISTE = [["%s/L'Autre S02E0%d.mkv" % (S2, i), "L'Autre (2010)/Season 02/L'Autre S02E0%d.mkv" % i] for i in (1, 2, 3)] + [[S2 + "/L'Autre S02E01.fr.srt", "L'Autre (2010)/Season 02/L'Autre S02E01.fr.srt"], [F1 + '/Un Film.mkv', 'Un Film (1999) VF/Un Film VF.mkv']]

    def test_rangement(self):
        self.box(); av = self.photo(); r = self.lancer('appliquer', moves=self.LISTE); self.assertTrue(r['ok'], r); op = self.dernier; N = self.N + '/'; dep = dict(self.LISTE); S = N + "L'Autre (2010)/Season 02/"
        self.assertEqual({a: (c, i) for a, c, i in arbre(self.N)}, {dep.get(a, a): (c, i) for a, c, i in av[3]}); self.assertFalse(os.path.exists(N + S2)); self.assertEqual(r['apres'], COMPTES)
        self.assertEqual(self.sql('select c18, c19=(select idPath from path where strPath=?), playCount, strPath from episode_view where idEpisode=6', S), [(S + "L'Autre S02E01.mkv", 1, 1, S)]); self.assertEqual(self.sql('select c22, (select strPath from path where idPath=c23) from movie'), [(N + 'Un Film (1999) VF/', N)])
        self.assertEqual(self.sql('select strPath from tvshowlinkpath join path using(idPath) where idShow=2'), [(N + "L'Autre (2010)/",)]); self.assertEqual(self.sql('select count(*) from art where url=?', 'image://video@%s/' % coder(S + "L'Autre S02E01.mkv")), [(1,)])
        self.assertEqual(self.sql('select a.strPath from path b join path a on a.idPath=b.idParentPath where b.strPath=?', S), [(N + "L'Autre (2010)/",)]); r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); ap = self.photo(); self.assertEqual(ap[2:], av[2:])
        hors = lambda D: sorted(l for l in D if not l.startswith('INSERT INTO "path"')); self.assertEqual(hors(ap[0]), hors(av[0]))

    def test_rangement_echec_defait(self):
        E, R, si = "        noter(J, etape='base')", '        os.rename(x, y)\n', "        if len(J['deplaces']) == 3 and not J.get('muet'): raise Arret('coupé')\n"
        for a, b in ((E + '\n', E + COUPE), (R, R + si), (R, si + R)):
            with self.subTest(b):
                self.box(); av = self.photo(); self.intact(av, self.lancer('appliquer', [(a, b)], moves=self.LISTE), 'coupé')

    def test_rangement_refuse(self):
        self.box(); av = self.photo(); A = self.LISTE[0][0]; F = F1 + '/Un Film.mkv'
        for L, motif in (([[A, 'x.mkv']], 'racine du disque'), ([[A, '../x/y.mkv']], 'chemin refusé'), ([['/etc/passwd', 'a/b']], 'chemin refusé'), ([[A, 'a/b?.mkv']], 'interdit sous Windows'), ([[A, 'a/b.mkv'], [A, 'c/d.mkv']], 'deux fois'), ([[A, 'a/b.mp4']], 'extension'),
                         ([['absent/x.mkv', 'a/b.mkv']], 'fichier absent'), ([[A, F]], 'déjà là'), ([[A, 'a/b.mkv'], [F, 'A/B.mkv']], 'deux fois'), ([[A, 'Séries/a/b.mkv']], 'changerait les sources'), ([[A, 'found.000/b.mkv']], 'chemin refusé'), (['x'], 'illisible'), ([[S2, 'Dossier/x']], 'fichier absent'), ([[A, 'a. /b.mkv']], 'interdit')):
            self.intact(av, self.lancer('appliquer', moves=L), motif)
        self.assertEqual(self.lancer('simuler', moves=self.LISTE[:1])['compagnons_non_cites'], [S2 + "/L'Autre S02E01.fr.srt"])

    def test_vu_echange_refuse(self):
        """Un « vu » passé d'un fichier à l'autre : les totaux sont justes, le détail par fichier le voit."""
        self.box(); av = self.photo(); a = "            touche = remplacer("; self.intact(av, self.lancer('appliquer', [(a, "            con.execute('update files set playCount=null, lastPlayed=null where idFile=2'); con.execute(\"update files set playCount=1, lastPlayed='2026-12-02' where idFile=3\")\n" + a)]), 'comptes différents')

    def test_reste_refuse(self):
        self.box(); av = self.photo(); a = "            apres, d = releve(con, neuf)\n"; self.intact(av, self.lancer('appliquer', [(a, a + "            con.execute('update episode set c18=? where idEpisode=99', (MEDIA + '/' + ancien + '/x.mkv',))\n")]), 'il reste des chemins')

    def test_transaction_annulee(self):
        """Échec au milieu de la vraie base : la transaction est annulée avant même la remise des copies."""
        self.box(); av = self.photo(); a = "            apres, d = releve(con, neuf)\n"; self.lancer('appliquer', [(a, a + "            if 'repetition' not in p: raise Arret('coupé')\n"), ("        remettre_copies(J, set(poses) | {base()})\n", "        pass\n")]); self.assertEqual(self.dump(), av[0])

    def test_copie_abimee_refusee(self):
        self.box(); self.assertTrue(self.lancer('appliquer')['ok']); op, av = self.dernier, self.dump()
        with open(op + '/avant/MyVideos131.db', 'r+b') as f:
            f.seek(9000); f.write(b'xx')
        r = self.lancer('copie', dossier_copie=op); self.assertFalse(r['ok']); self.assertIn('copie abîmée', r['erreur']); self.assertEqual((self.dump(), self.services()), (av, {'kodi': True, 'usb-bibliotheque': True}))

    def test_retour_d_une_operation_defaite(self):
        self.box(); av = self.photo(); self.m.panne('ecrire'); self.assertFalse(self.lancer('appliquer')['ok']); self.intact(av, self.lancer('retour', dossier_copie=self.dernier), "n'a rien changé")

    def test_rangement_cible_apparue(self):
        """Un fichier arrivé à la place de la cible entre le contrôle et le rangement n'est jamais écrasé."""
        self.box(); av = self.photo(); a = "        if os.path.lexists(y):\n"; b = "        if not J.get('muet') and not os.path.lexists(y): open(y, 'w').write('précieux')\n"; r = self.lancer('appliquer', [("        os.makedirs(os.path.dirname(y), exist_ok=True)\n", "        os.makedirs(os.path.dirname(y), exist_ok=True)\n" + b)], moves=self.LISTE[:1])
        self.assertIn('cible apparue', r['erreur']); self.assertEqual(open(self.V + '/' + self.LISTE[0][1]).read(), 'précieux'); self.assertEqual([x for x in self.m.contenu(self.d) if x in av[3]], av[3])

    def test_chemins_codes(self):
        sys.modules.pop('etiquette', None); self.addCleanup(sys.modules.pop, 'etiquette', None); f = charger('rb', KIT + '/renommer_box.py').remplaceur('/var/media/Nouveau nom', '/var/media/BOX-01')
        for a, b in (('/var/media/Nouveau nom/a.mkv', '/var/media/BOX-01/a.mkv'), ('/var/media/Nouveau nom', '/var/media/BOX-01'), ('/var/media/Nouveau nom 2/a', None), ('/var/media/Nouveau nom.old/a', None), ('smb://h/var/media/Nouveau nom/a', None), ('/VAR/media/Nouveau nom/a', None),
                     ('image://video@%2fvar%2fmedia%2fNouveau%20nom%2fa/', 'image://video@%2fvar%2fmedia%2fBOX-01%2fa/'), ('image://video@%2Fvar%2Fmedia%2FNouveau%20nom%2Fa/', 'image://video@%2fvar%2fmedia%2fBOX-01%2Fa/'), ('image://%2fvar%2fmedia%2fNouveau%20nom%202%2fa/', None),
                     ('bluray://udf%3a%2f%2f%252fvar%252fmedia%252fNouveau%2520nom%252fx.iso%2f/', 'bluray://udf%3a%2f%2f%252fvar%252fmedia%252fBOX-01%252fx.iso%2f/'), ('stack:///var/media/Nouveau nom/1.avi , /var/media/Nouveau nom/2.avi', 'stack:///var/media/BOX-01/1.avi , /var/media/BOX-01/2.avi')):
            self.assertEqual(f(a), a if b is None else b)


class Coupure(FauxBox):
    """Coupure de courant (SIGKILL) à chaque étape : au redémarrage le service n'ajoute rien, --retour ramène tout."""
    LISTE = Existant.LISTE
    K = "os.kill(os.getpid(), 9)\n"
    P = {'étiquette': ("        noter(J, etape='base')\n", "        " + K + "        noter(J, etape='base')\n"), 'base': ("        noter(J, etape='fichiers')\n", "        " + K + "        noter(J, etape='fichiers')\n"),
         'réglages à moitié': ("            deposer(f, c)\n        reste", "            deposer(f, c); f.endswith('disques.json') and " + K + "        reste"), 'fin': ("        marquer(None)\n        noter(J, etape='fait', ", "        " + K + "        noter(J, etape='fait', ")}

    def tuer(self, point, mode='appliquer', **k):
        c = self.lancer(mode, [self.P[point]], **k); self.assertIsNone(c, self.sortie); self.assertTrue(os.path.exists(self.dernier + '/journal.json')); self.assertFalse(os.path.exists(self.dernier + '/bilan.json')); return self.dernier

    def rallumer(self): self.m.debrancher(self.d); self.m.brancher(self.d); [self.m.appel('systemctl', 'start', s) for s in ('kodi', 'usb-bibliotheque')]

    def service_ne_touche_a_rien(self):
        n = len(self.kodi.appels)
        for rep in (OUI, NON):
            av = self.photo(); b = self.demon(rep=rep); self.assertIn('renommage interrompu', b.journal()); self.assertEqual((self.photo(), b.envois()), (av, 0))
            self.assertIn('renommage interrompu', b.m.commande_remettre(os.listdir(self.m.media)[0])); self.assertEqual(self.photo(), av)
        self.assertNotIn('VideoLibrary.Scan', [m for m, _ in self.kodi.appels[n:]])

    def revenu(self, av): ap = self.photo(); self.assertEqual((ap[0], Existant.sans_numeros(self, ap[1])) + ap[2:], av); self.assertFalse(os.path.exists(self.cfg + '/renommage-en-cours.json')); self.assertEqual(self.services(), {'kodi': True, 'usb-bibliotheque': True})

    def test_apres_l_etiquette(self): self.un_point('étiquette', ANCIEN)
    def test_apres_la_base_avant_les_reglages(self): self.un_point('base', 'BOX-01')
    def test_au_milieu_des_reglages(self): self.un_point('réglages à moitié', 'BOX-01')
    def test_juste_avant_la_fin(self): self.un_point('fin', 'BOX-01')

    def un_point(self, point, en_base):
        self.box(); av = self.photo(); op = self.tuer(point); self.assertEqual((self.m.etiquette(self.d), self.sql('select count(*) from files join path using(idPath) where substr(strPath,1,?)=?', len(self.m.media + '/' + en_base + '/'), self.m.media + '/' + en_base + '/')), ('BOX-01', [(9,)]))
        self.rallumer(); self.service_ne_touche_a_rien()
        for mode in ('simuler', 'appliquer'):
            r = self.lancer(mode, ancien='BOX-01', neuf='BOX-02'); self.assertIn('interrompue', r['erreur'])
        self.assertIn('interrompue', ' '.join(self.lancer('verifier')['ecarts'])); self.assertEqual(self.sql('select playCount from files where idFile=2'), [(1,)]); self.sql("update files set playCount=1, lastPlayed='2026-12-31' where idFile=4"); self.sql('insert into bookmark (idFile,timeInSeconds,totalTimeInSeconds,type) values (5,300,1800,1)')
        r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); self.assertEqual((r['apres']['episodes_vus'], r['apres']['episodes_repris']), (4, 2))      # vu et repris depuis la coupure : gardés
        self.sql('update files set playCount=null, lastPlayed=null where idFile=4'); self.sql('delete from bookmark where idFile=5'); self.revenu(av); r = self.lancer('appliquer'); self.assertTrue(r['ok'], r)

    def test_avec_rangement_et_coupure_pendant_le_retour(self):
        for p1 in self.P:
            for p2 in self.P:
                with self.subTest((p1, p2)):
                    self.box(); av = self.photo(); op = self.tuer(p1, moves=self.LISTE); self.rallumer(); self.tuer(p2, 'retour', dossier_copie=op); self.rallumer(); m = json.load(open(self.cfg + '/renommage-en-cours.json')); self.assertEqual(self.m.r + m['dossier'], op)      # une seule adresse à reprendre : la première
                    r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); ap = self.photo(); hors = lambda D: sorted(l for l in D if not l.startswith('INSERT INTO "path"')); self.assertEqual((hors(ap[0]), Existant.sans_numeros(self, ap[1])) + ap[2:], (hors(av[0]),) + av[1:]); self.assertEqual(r['apres'], COMPTES)

    def test_au_milieu_de_la_transaction(self):
        """Base à moitié écrite, journal de SQLite encore là, Kodi ne l'a pas rouverte."""
        self.box(); av = self.photo(); a = "        con.execute('begin immediate')\n"; c = "            con.execute('commit')\n"; b = open(self.db, 'rb').read()
        self.assertIsNone(self.lancer('appliquer', [(a, "        con.execute('pragma cache_size=1')\n" + a), (c, "            if 'repetition' not in p: " + self.K + c)])); op = self.dernier; self.assertTrue(os.path.getsize(self.db + '-journal') > 0); self.assertNotEqual(open(self.db, 'rb').read(), b)
        self.rallumer(); r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); self.revenu(av)

    def test_copie_exacte_apres_coupure(self):
        for p in self.P:
            self.box(); av = self.photo(); op = self.tuer(p, moves=self.LISTE); self.rallumer(); r = self.lancer('copie', dossier_copie=op); self.assertTrue(r['ok'], r); self.assertEqual(self.photo(), av); self.assertFalse(os.path.exists(self.cfg + '/renommage-en-cours.json'))

    def test_un_autre_disque_reste_analyse(self):
        self.box(); self.tuer('base'); self.rallumer(); self.m.debrancher(self.d); d, _ = self.m.creer('Films maison', fichiers=FILMS); self.m.brancher(d); b = self.demon(); self.assertNotIn('renommage interrompu', b.journal()); self.assertIn('scan ciblé', b.journal())
        open(self.cfg + '/renommage-en-cours.json', 'w').write('{'); self.assertIn('renommage interrompu', self.demon().journal())      # marque illisible : dans le doute, aucun disque

    def test_l_ancien_service_ferait_des_doublons(self):
        """Pourquoi la pose du kit est exigée avant : la version du 28/12, après la même coupure, enregistre le disque une deuxième fois."""
        r = subprocess.run(['git', '-C', ICI, 'show', AVANT + ':plan/am6b/kit/usb-bibliotheque/usb-bibliotheque.py'], capture_output=True, text=True)
        if r.returncode: self.skipTest('version témoin absente de ce dépôt')
        self.box(); self.tuer('étiquette'); self.rallumer(); self.demon(r.stdout.replace("startswith('/dev/')", "startswith('/')"), NON); self.assertEqual(self.sql('select count(*) from path where strPath in (?,?)', self.V + '/', self.N + '/'), [(2,)])

    def test_kit_exige(self):
        self.box(); f = self.cfg + '/usb-bibliotheque.py'; bon = open(f).read(); L = 'PROTECTION_NOMS = 1 '; self.assertEqual(bon.count(L), 1); op = None
        for s in (bon.replace(L, '# PROTECTION_NOMS = 1 '), bon.replace(L, 'PROTECTION_NOMS = 0 '), bon.replace(L, 'X = "PROTECTION_NOMS = 1" '), 'def (', None):
            os.remove(f) if s is None else open(f, 'w').write(s); av = self.photo()
            for mode in ('simuler', 'appliquer'):
                r = self.lancer(mode); self.assertFalse(r['ok']); self.assertRegex(r['erreur'], 'poser d\'abord le kit|illisible'); self.assertEqual(self.photo(), av); self.assertFalse([c for c in self.m.cmds() if ' stop ' in c])
        open(f, 'w').write(bon); os.remove(self.cfg + '/etiquette.py'); self.assertIn('incomplet', self.lancer('appliquer')['erreur']); shutil.copy(KIT + '/etiquette.py', self.cfg); av = self.photo(); self.assertTrue(self.lancer('appliquer')['ok']); op = self.dernier
        open(f, 'w').write(bon.replace(L, 'Y = 1 ')); self.assertFalse(self.lancer('verifier')['ok']); r = self.lancer('retour', dossier_copie=op); self.assertTrue(r['ok'], r); self.assertIn('ATTENTION', self.sortie); self.assertEqual(self.m.etiquette(self.d), ANCIEN)

    def test_identifiant_pas_encore_note(self):
        """Disque enregistré par son nom seul : après une coupure, le service ne pourrait pas le reconnaître."""
        self.box(); json.dump({'version': 1, 'a_adopter': [ANCIEN], 'volumes': {}}, open(self.cfg + '/disques.json', 'w')); av = self.photo(); self.intact(av, self.lancer('appliquer'), 'pas encore noté')
        b = self.demon(); self.assertIn('scan ciblé', b.journal()); r = self.lancer('appliquer'); self.assertTrue(r['ok'], r)


class Station(FauxBox):
    """scripts/disque-box-renommer.py de bout en bout, la box étant un dossier : dépôt, verrou, copies, bilan."""
    RSSH = '''#!/usr/bin/python3 -IS
import os, subprocess, sys
R = %r
c = sys.argv[1].replace("/storage/", R + "/storage/").replace("/tmp/disque-nom", R + "/tmp-box/disque-nom").replace("/etc/os-release", R + "/etc/os-release")
r = subprocess.run(["sh", "-c", c]).returncode
sys.exit(255 if os.path.exists(R + "/coupe") and " appliquer" in c else r)
'''
    def outil(self):
        self.box(); r = self.m.r; D = self.D = charger('dbr', DEPOT + '/scripts/disque-box-renommer.py'); open(r + '/rssh', 'w').write(self.RSSH % r); os.chmod(r + '/rssh', 0o755); os.makedirs(r + '/tmp-box')
        for k, v in (('DBR_RACINE', r), ('DBR_PORT', str(self.kodi.port))):
            os.environ[k] = v; self.addCleanup(os.environ.pop, k, None)
        D.RSSH, D.ST, D.B.VERROU, D.REPRISE, D.heure, self.vus = r + '/rssh', r + '/pile/%s', r + '/KODI-VERROU', 3, lambda: '12:00', []; D.B.libre = lambda: self.vus.append(1)

    def go(self, *a):
        o = io.StringIO()
        with contextlib.redirect_stdout(o):
            try: c = self.D.main(list(a))
            except SystemExit as e: c = e.code
        return c, o.getvalue()

    def test_bout_en_bout(self):
        self.outil(); av = self.photo(); c, s = self.go(); self.assertEqual((c, self.photo(), self.vus, os.listdir(self.m.r + '/tmp-box')), (0, av, [], []), s); self.assertIn('episodes 8, episodes vus 3', s); self.assertEqual(self.go('--verifier')[0], 1)
        c, s = self.go('--appliquer'); self.assertEqual((c, self.m.etiquette(self.d), self.vus, os.path.exists(self.m.r + '/KODI-VERROU')), (0, 'BOX-01', [1], False), s); ts = re.search(r'--retour (\d{8}-\d{6})', s).group(1); self.assertIn('avant/MyVideos131.db', tarfile.open(self.m.r + '/pile/%s/copies.tar' % ts).getnames())
        self.assertEqual(self.go('--verifier')[0], 0); time.sleep(1.1); c, s = self.go('--retour', ts); self.assertEqual((c, self.m.etiquette(self.d), self.dump()), (0, ANCIEN, av[0]), s)

    def test_gardes(self):
        self.outil(); av = self.photo(); v = self.m.r + '/KODI-VERROU'; open(v, 'w').write('autre'); self.assertIn('KODI-VERROU', str(self.go('--appliquer')[0])); self.assertEqual(open(v).read(), 'autre'); os.remove(v)
        def muet(): raise OSError('x')
        self.D.B.libre = muet; self.assertIn('occupé', str(self.go('--appliquer')[0])); open(self.m.r + '/etc/os-release', 'w').write('NAME="CoreELEC"\nID="autre"\nBUG_REPORT_URL="https://github.com/CoreELEC"\n'); self.assertIn('CoreELEC', str(self.go('--appliquer')[0])); self.assertEqual(self.photo(), av)

    def test_jamais_la_nuit(self):
        self.outil(); av = self.photo(); D = self.D
        for h in ('02:30', '03:59', '04:45'):
            D.heure = lambda: h
            for a in (('--appliquer',), ('--retour', '20261230-120000'), ('--retour', '20261230-120000', '--copie-exacte')):
                self.assertIn('refusés entre 02:30 et 04:45', str(self.go(*a)[0])); self.assertEqual(self.photo(), av)
            self.assertEqual(self.go()[0], 0)
        for h in ('02:29', '04:46'):
            D.heure = lambda: h; self.assertIsNone(D.creneau())
        self.assertFalse([c for c in self.m.cmds() if ' stop ' in c])

    def test_liaison_perdue_pendant_l_operation(self):
        self.outil(); open(self.m.r + '/coupe', 'w').close(); c, s = self.go('--appliquer'); self.assertEqual((c, self.m.etiquette(self.d)), (0, 'BOX-01'), s); self.assertIn('continue sur la box', s)


class PoseNoms(DN.Pose):
    """poser-disque-neuf.sh depuis la version en place depuis le 28/12, puis --retour-noms."""
    def setUp(self):
        w = subprocess.run(['git', '-C', ICI, 'show', DN.BASE_GIT + ':plan/am6b/kit/usb-bibliotheque/usb-bibliotheque.py'], capture_output=True)      # lue depuis ICI : la copie des mutations n'est pas un dépôt
        if w.returncode: self.skipTest('version témoin absente de ce dépôt')
        with tempfile.NamedTemporaryFile(delete=False) as f: f.write(w.stdout)
        self.addCleanup(os.remove, f.name); os.environ['DN_TEMOIN'] = f.name; self.addCleanup(os.environ.pop, 'DN_TEMOIN', None)
        super().setUp(); self.avant = {}
        for f in ('usb-bibliotheque.py', 'disque_neuf.py', 'question.py'):
            r = subprocess.run(['git', '-C', ICI, 'show', AVANT + ':plan/am6b/kit/usb-bibliotheque/' + f], capture_output=True)
            if r.returncode: self.skipTest('version du 28/12 absente de ce dépôt')
            self.avant[f] = r.stdout; open(self.d + '/' + f, 'wb').write(r.stdout)
        open(self.d + '/usb-bibliotheque.py.avant-disque-neuf', 'wb').write(self.vieux)
    def tel(self): return {f: open(self.d + '/' + f, 'rb').read() for f in self.avant}
    def test_pose_retour(self):
        c, s = self.go('--simuler'); self.assertIn('prêt', s)
        for _ in 1, 2: c, s = self.go('--appliquer'); self.assertEqual(c, 0, s); self.assertIn('etiquette.py', self.fichiers())
        self.assertEqual(self.go('--verifier')[0], 0); open(self.d + '/disques.json', 'w').write('{}'); c, s = self.go('--retour-noms'); self.assertEqual((c, self.tel()), (0, self.avant), s)
        self.assertEqual(self.fichiers(), ['disque_neuf.py', 'disques.json', 'etat.json', 'question.py', 'usb-bibliotheque.py', 'usb-bibliotheque.py.avant-disque-neuf']); self.assertEqual(self.go('--retour-noms')[0], 1)
    def test_retours_refuses_pendant_un_renommage_coupe(self):
        self.assertEqual(self.go('--appliquer')[0], 0); av = self.tel(); m = self.d + '/renommage-en-cours.json'; open(m, 'w').write('{}')
        for r in ('--retour-noms', '--retour'):
            c, s = self.go(r); self.assertEqual((c, self.tel()), (1, av)); self.assertIn('interrompu', s)
        os.remove(m); self.assertEqual(self.go('--retour-noms')[0], 0)
    def test_echec_revient_seul(self): self.ctl('active', 'erreur boucle : x'); c, s = self.go('--appliquer'); self.assertEqual((c, self.tel()), (1, self.avant), s)
    def test_python_de_la_box_refuse(self):
        open(self.t + '/bin/python3', 'w').write('#!/bin/sh\ncase "$*" in *etiquette.py.new*) exit 1;; esac\nexit 0\n'); os.chmod(self.t + '/bin/python3', 0o755); c, s = self.go('--appliquer'); self.assertEqual((c, self.tel(), [f for f in self.fichiers() if f.endswith('.new')]), (1, self.avant, []), s)
    test_fichier_inconnu_refuse = None


# ------------------------------------------------------------------ garde-fous retirés un par un : (fichier, texte, remplacement, essais qui doivent le voir)
E_, U_, R_, O_, P_ = 'etiquette.py', 'usb-bibliotheque.py', 'renommer_box.py', '../../../../scripts/disque-box-renommer.py', 'poser-disque-neuf.sh'
MUTATIONS = [
    (E_, " or not re.search(r'/usb\\d+/', d)", "", 'Renommer'), (E_, "len(fixes) < 2 or not all(fixes) or ", "", 'Renommer'), (E_, " or d in fixes", "", 'Renommer'), (E_, "os.path.dirname(p) if os.path.exists(p + '/partition') else p", "p", 'Renommer'),
    (E_, "    if not vid:\n        raise Refus('volume sans identifiant')\n", "", 'Renommer'), (E_, "    if ro:\n        raise Refus('le disque est en lecture seule')\n", "", 'Renommer'), (E_, "    if lu != vid:\n        raise Refus(", "    if False:\n        raise Refus(", 'Renommer'),
    (E_, "    if not fs:\n        raise Refus('système de fichiers non géré')\n", "", 'Renommer'), (E_, "    if not nom_valable(fs, neuf):\n        raise", "    if False:\n        raise", 'Renommer'), (E_, "    if manque:\n        raise", "    if False:\n        raise", 'Renommer'),
    (E_, "    if cible != point and os.path.lexists(cible) and not vide(cible):\n", "    if False:\n", 'Renommer'), (E_, "len(ici) > 1 or [m[0] for m in M if m[1] == dev] != [point]", "False", 'Renommer'),
    (E_, "        if qui:\n            raise", "        if False:\n            raise", 'Renommer'), (E_, "        if commande('sync', delai=120)[0] != 0:\n            raise", "        if False:\n            raise", 'Renommer'), (E_, "        r = garde()\n        if r:\n            raise Refus(r)\n", "", 'Renommer'),
    (E_, "        if not demonter(dev, point):\n            raise Refus('le disque est encore utilisé')\n", "        demonter(dev, point)\n", 'Renommer'), (E_, "('umount', point)", "('umount', '-l', point)", 'Renommer'),
    (E_, "        if not libre(dev):\n            raise", "        if False:\n            raise", 'Renommer'), (E_, "        if identite(dev) != (fs, vid):\n            raise Panne('ce n", "        if False:\n            raise Panne('ce n", 'Renommer'),
    (E_, "        if lire(fs, dev) != neuf:\n            raise", "        if False:\n            raise", 'Renommer'), (E_, "        if identite(dev) != (fs, vid):\n            raise Panne('l\\'id", "        if False:\n            raise Panne('l\\'id", 'Renommer'),
    (E_, "        if p == MEDIA + '/' + neuf:\n            return 'ok'", "        if p:\n            return 'ok'", 'Renommer'), (E_, "            ecrire(fs, dev, vieux)\n", "            pass\n", 'Renommer'), (E_, "    commande('udevadm', 'trigger', '--action=change', '--name-match=' + dev)\n", "", 'Renommer'),
    (E_, "        raise PasFini('%s n\\'a pas fini d\\'écrire' % OUTILS[fs])", "        raise Panne('lent')", 'Renommer'), (E_, "for c in (('systemctl', 'restart', unite), ('udevil', '--mount', dev)):", "for c in (('systemctl', 'restart', unite),):", 'Renommer'),
    (E_, " and set(os.listdir(dossier)) <= {MARQUE}", "", 'Renommer'), (E_, "        nettoyer(MEDIA + '/' + neuf) ", "        pass ", 'Renommer'), (E_, "len(nom.encode('utf-16-le')) <= 22 if fs == 'exfat'", "True if fs == 'exfat'", 'Outils'),
    (E_, " | set(registre.get('numeros', []))\n    sans", "\n    sans", 'Outils'), (E_, "len({n for n in sans if not n.startswith('.')})", "0", 'Outils'),
    (U_, "    bloque = connu or prise\n", "    bloque = prise\n", 'Demon'), (U_, "    bloque = connu or prise\n", "    bloque = connu\n", 'Demon'), (U_, "        if ecrit == voulu:  ", "        if False:  ", 'Demon.test_2_l_intrus_arrive_le_premier'),
    (U_, "        prise = label in autres  ", "        prise = False  ", 'Demon'), (U_, "        if not v and label in d['a_adopter']:", "        if False:", 'Demon'), (U_, "        if plan is not None and not plan[0] and not contenu and not copies_possibles(label, chemin, vid, v, etat):\n            return False, None                         # un disque vide qui pourrait recevoir des copies, lui, est nommé d'abord\n", "", 'Demon.test_pas_de_question_inutile'),
    (U_, "SANS_KODI or v.get('nom_questions', 0) >= QUESTIONS_MAX or ", "SANS_KODI or ", 'Demon.test_sans_reponse_puis_limite'), (U_, " or abs(time.time() - v.get('nom_demande_le', 0)) < RELANCE_S:", ":", 'Demon.test_sans_reponse_puis_limite'),
    (U_, "    try:\n        E.verifier(chemin, vid, neuf)\n", "    try:\n        pass\n", 'Demon.test_pas_de_question_inutile'), (U_, "E.renommer(q['chemin'], q['vid'], q['neuf'], lambda: garde_kodi() or copie_en_cours(q['vid']))", "E.renommer(q['chemin'], q['vid'], q['neuf'])", 'Demon.test_lecture_entre_reponse_et_renommage'),
    (U_, "    if res != 'refus':\n        E.retenir", "    if res == 'ok':\n        E.retenir", 'Demon.test_panne_rien_indexe_puis_reprise'), (U_, "indexer(label, now[label], not q.get('muette'))", "indexer(label, now[label])", 'Demon.test_sans_reponse_puis_limite'),
    (U_, "                    elif not q['bloque']:", "                    else:", 'Demon'), (U_, "return bool(vid and vids.get(label) and vid != vids[label])", "return False", 'Demon.test_3_echange_pendant_une_analyse'),
    (U_, "lambda: ici is not None and marque(label) == ici", "lambda: True", 'Demon.test_4_retire_pendant_l_analyse'), (U_, "and not q['bloque'] and time.monotonic() > q['limite']", "and time.monotonic() > q['limite']", 'Demon.test_1_film_ou_enfants_rien_non_plus'),
    (U_, "            if not garde_kodi():\n                log(f'nom de", "            if True:\n                log(f'nom de", 'Demon.test_pendant_un_film_l_attente_ne_compte_pas'), (U_, "        if ecran_pret():\n", "        if True:\n", 'Demon.test_jamais_enfants_et_attente_bornee'),
    (U_, "'VideoLibrary.Scan', {'directory': d,", "'VideoLibrary.Clean', {'directory': d,", 'Demon.test_4_retire_pendant_l_analyse'), (U_, "    if not vid:\n        return False, None\n    d, E", "    if not vid:\n        vid = 'x'\n    d, E", 'Demon.test_5_sans_uuid_comme_avant'),
    (R_, "r'(?=$|[/?|\"<]| , |%(?:25)*2[fF])'", "''", 'Existant.test_chemins_codes Existant.test_appliquer_verifier_retour'), (R_, "        if rpc('Player.GetActivePlayers') != []:\n            raise", "        if False:\n            raise", 'Existant.test_refus_avant_tout'),
    (R_, "['Library.IsScanningVideo']:\n            raise", "['Library.IsScanningVideo'] and False:\n            raise", 'Existant.test_refus_avant_tout'), (R_, "        if deja and not P.get('retour'):", "        if False:", 'Existant.test_refus_avant_tout'), (R_, "        if autre or not P.get('retour') and E.numero(neuf) in d.get('numeros', []):", "        if autre:", 'Existant.test_refus_avant_tout'),
    (R_, "    if r != [('ok',)]:\n", "    if False:\n", 'Existant.test_base_abimee_refusee'), (R_, "or d != attendu:", "or False:", 'Existant.test_vu_echange_refuse'), (R_, "            if citations(con, ancien):\n                raise", "            if False:\n                raise", 'Existant.test_reste_refuse'),
    (R_, "                con.execute('rollback')\n", "                con.execute('commit')\n", 'Existant.test_transaction_annulee'), (R_, "            travail_base(rep, ancien, neuf, moves, point, P.get('liens'))\n", "            pass\n", 'Existant.test_controle_des_comptes'),
    (R_, "        if time.monotonic() > fin:\n            raise Arret('Kodi", "        if time.monotonic() > fin:\n            break\n            raise Arret('Kodi", 'Existant.test_pannes'), (R_, "    if systemctl('is-active', '--quiet', 'usb-bibliotheque') == 0:\n        raise", "    if False:\n        raise", 'Existant.test_pannes'),
    (R_, "            defaire(J, depart, point, vid, poses, getattr(e, 'perdu', False))\n", "            pass\n", 'Existant.test_echec_a_chaque_etape_tout_revient'), (R_, "        remettre_copies(J, set(poses) | {base()})\n", "        pass\n", 'Existant.test_echec_a_chaque_etape_tout_revient'),
    (R_, "            replacer(point, J['deplaces'])\n            dire('rangement défait')", "            dire('rangement défait')", 'Existant.test_rangement_echec_defait'), (R_, "    relance = redemarrer()\n    noter", "    relance = True\n    noter", 'Existant.test_appliquer_verifier_retour'),
    (R_, "        signal.signal(signal.SIGHUP, signal.SIG_IGN)\n", "", 'Existant.test_liaison_coupee'), (R_, "        if os.path.lexists(point + '/' + b):\n            ecarts", "        if False:\n            ecarts", 'Existant.test_rangement_refuse'), (R_, "E.norme(b.split('/')[0]) in RESERVES", "False", 'Existant.test_rangement_refuse'),
    (R_, "        if os.path.lexists(y):\n            raise", "        if False:\n            raise", 'Existant.test_rangement_cible_apparue'), (R_, "        if hashlib.sha256(open(ICI + '/avant/' + n, 'rb').read()).hexdigest() != c['sha256']:\n            raise", "        if False:\n            raise", 'Existant.test_copie_abimee_refusee'),
    (R_, "    if J['etape'] in ('debut', 'arrete', 'copies', 'defait'):\n        raise", "    if False:\n        raise", 'Existant.test_retour_d_une_operation_defaite'), (R_, "    os.chmod(f + '.nom-new', s.st_mode & 0o7777)\n", "", 'Existant.test_appliquer_verifier_retour'),
    (R_, "        if protection():\n            raise Arret(protection())\n", "", 'Coupure.test_kit_exige'), (R_, "or v[-1] < 1:", "or False:", 'Coupure.test_kit_exige'), (R_, "'rw' if coupee else 'ro'", "'ro'", 'Coupure.test_au_milieu_de_la_transaction'), (R_, "(os.listdir(d) if os.path.isdir(d) else ())", "os.listdir(d)", 'Coupure.test_avec_rangement_et_coupure_pendant_le_retour'), (R_, "    manque = [f for f in ('etiquette.py', 'disque_neuf.py', 'question.py') if", "    manque = [f for f in () if", 'Coupure.test_kit_exige'),
    (R_, "        if mode == 'retour' and protection():", "        if False:", 'Coupure.test_kit_exige'), (R_, "        if marque_lue():\n            raise", "        if False:\n            raise", 'Coupure.test_apres_la_base_avant_les_reglages'), (R_, "        if not P.get('retour') and (d['volumes']", "        if False and (d['volumes']", 'Coupure.test_identifiant_pas_encore_note'),
    (R_, "        marquer(J['marque'] or {'uuid': vid,", "        (J['marque'] or {'uuid': vid,", 'Coupure.test_apres_la_base_avant_les_reglages'), (R_, "        marquer(None)\n        noter(J, etape='fait', ", "        noter(J, etape='fait', ", 'Coupure.test_apres_la_base_avant_les_reglages'), (R_, "    marquer(J['marque'])\n", "", 'Existant.test_pannes_sans_marque'),
    (R_, "            marquer(None)\n            noter(J, etape='defait')", "            noter(J, etape='defait')", 'Coupure.test_copie_exacte_apres_coupure'), (R_, " or os.path.lexists(point + '/' + a)]\n    return {", "]\n    return {", 'Coupure.test_avec_rangement_et_coupure_pendant_le_retour'),
    (R_, "        if reprise and not os.path.lexists(x) and os.path.lexists(y):\n            continue\n", "", 'Coupure.test_avec_rangement_et_coupure_pendant_le_retour'), (R_, "'dossier': P.get('dossier_copie') or ICI", "'dossier': ICI", 'Existant.test_coupure_d_un_retour_seul'),
    (U_, "    if coupe:  ", "    if False:  ", 'Coupure.test_apres_la_base_avant_les_reglages'), (U_, "    if renommage_interrompu(vid, label):\n        return 'renom", "    if False:\n        return 'renom", 'Coupure.test_apres_la_base_avant_les_reglages'), (U_, "        return '(dossier illisible)'", "        return ''", 'Coupure.test_un_autre_disque_reste_analyse'),
    (P_, "--retour-noms)\n  sans_interruption\n", "--retour-noms)\n", 'PoseNoms.test_retours_refuses_pendant_un_renommage_coupe'), (P_, "--retour)\n  sans_interruption\n", "--retour)\n", 'PoseNoms.test_retours_refuses_pendant_un_renommage_coupe'),
    (O_, "    if a.appliquer or a.retour:\n        creneau()\n", "", 'Station.test_jamais_la_nuit'),
    (O_, "        try:\n            B.libre()\n", "        try:\n            pass\n", 'Station'), (O_, "        with Verrou():\n", "        if True:\n", 'Station'), (O_, "        if b'\\nID=\"coreelec\"' not in b\"\\n\" + rssh(\"cat /etc/os-release\")[1]:", "        if False:", 'Station'), (O_, "    if r.returncode == 255:\n        raise", "    if False:\n        raise", 'Station'),
]


def mutations():
    from concurrent.futures import ThreadPoolExecutor
    def une(m):
        f, a, b, essais = m
        with tempfile.TemporaryDirectory(prefix='noms-mut-') as T:
            shutil.copytree(KIT, T + '/plan/am6b/kit/usb-bibliotheque', ignore=shutil.ignore_patterns('__pycache__')); os.makedirs(T + '/scripts')
            for x in ('disque-box-renommer.py', 'bilan-box.py'):
                shutil.copy(DEPOT + '/scripts/' + x, T + '/scripts')
            g = os.path.normpath(T + '/plan/am6b/kit/usb-bibliotheque/' + f); s = open(g, encoding='utf-8').read()
            if s.count(a) != 1:
                return 'TEXTE TROUVÉ %d FOIS' % s.count(a), m
            open(g, 'w', encoding='utf-8').write(s.replace(a, b)); r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '-f'] + essais.split(), env=dict(os.environ, NOMS_RACINE=T, PATH=VRAI_PATH), capture_output=True, text=True)
            v = re.search(r'^(?:FAIL|ERROR): (\S+)', r.stderr, re.M)
            return ('vue' if r.returncode and v and 'Loader' not in r.stderr else 'RATÉE'), m, v and v.group(1)
    with ThreadPoolExecutor(6) as p:
        R = list(p.map(une, MUTATIONS))
    for i, r in enumerate(R, 1):
        print('%2d %-6s %s : %s  %s' % (i, r[0], os.path.basename(r[1][0]), ' '.join(r[1][1].split())[:80], r[2] if len(r) > 2 else ''))
    n = sum(r[0] != 'vue' for r in R); print('%d mutations, %d ratée(s)' % (len(R), n))
    return 1 if n else 0


if __name__ == '__main__':
    if '--mutations' in sys.argv:
        sys.exit(mutations())
    unittest.main(warnings='ignore')
