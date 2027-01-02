#!/usr/bin/env python3
"""Essais du côté box de « Copier sur la box » (copie-box-receveur-20261230) : receveur.py, « Supprimer après lecture », pose. Aucun accès à la box ni à un vrai
disque : dossiers temporaires, faux montages (en-têtes de volume fabriqués), titres et UUID inventés, vrai kit usb-bibliotheque pour reconnaître les disques.
usage : python3 -I copie-box-receveur-test.py [-v] [Classe[.essai]] | --mutations : retire les protections une par une ; chaque fois un essai doit échouer."""
import contextlib, ctypes, errno, hashlib, importlib.util, json, os, re, shutil, signal, socket, struct, subprocess, sys, tempfile, threading, time, types, unicodedata, unittest
from unittest import mock
sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
DEPOT = os.environ.get('COPIE_BOX_RACINE') or os.path.abspath(ICI + '/../..')
AM6B = DEPOT + '/plan/am6b/kit'
RECEVEUR, USB, ADDON = AM6B + '/disque-box/receveur.py', AM6B + '/usb-bibliotheque', AM6B + '/plugin.video.mes.disques'
UA, UB = 'FA05E0000000A111', 'FA05E0000000B222'
ID, ID2 = '20260101-120000-a1b2c3', '20260101-130000-0f1e2d3c'
NOM = 'Films/Le Phare - Une Histoire - (2001)/Le Phare - Une Histoire - (2001).mkv'
D, V = NOM.split('/')[1:]
B = V[:-4]
FILM = bytes(range(256)) * 40 + b'fin'
GO = 10 ** 9
VRAI_CDLL = ctypes.CDLL


def sha(o): return hashlib.sha256(o).hexdigest()
def lire(p):
    with open(p, 'rb') as f: return f.read()
def ecrire(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(o if isinstance(o, bytes) else o.encode())


FICHE = json.dumps({'tmdb': 900001, 'ids': {'tmdb_id': 900001}, 'titre': 'The Invented Lighthouse', 'titre_fr': 'Le Phare : Une Histoire ?', 'titre_origine': 'The Invented Lighthouse', 'manifeste': ID2})
NFO = 'https://www.themoviedb.org/movie/900001\n'
AFFICHE = b'\xff\xd8affiche inventee'
def annexe(n, nom, o, contenu=False): return json.dumps({'n': n, 'nom_propose': 'Films/%s/%s' % (D, nom), 'taille': len(o), 'sha256': sha(o), **({'contenu': o.decode()} if contenu else {})})
ANNEXES = [annexe(1, B + '.nfo', NFO.encode(), True), annexe(2, 'poster.jpg', AFFICHE), annexe(3, B + '.fr.srt', b'')]


class Coupure(BaseException):
    """Courant coupé : rien de ce qui suit ne s'exécute."""


class Monde:
    """Une fausse box avec ses disques."""
    def __init__(self):
        self.t = os.path.realpath(tempfile.mkdtemp(prefix='copie-box-'))
        self.media, self.kit, self.disques, self.libre = self.t + '/var/media', self.t + '/storage/.config/usb-bibliotheque', {}, 200 * GO
        for d in (self.media, self.kit, self.t + '/dev', self.t + '/hors', self.t + '/by-uuid', self.t + '/sys/class/block', self.t + '/run', self.t + '/storage/.kodi/userdata/profiles/home'):
            os.makedirs(d)
        for f in ('usb-bibliotheque.py', 'etiquette.py', 'disque_neuf.py', 'question.py'):
            shutil.copy(USB + '/' + f, self.kit)
        self.fixes = [('/flash', 'mmcblk0p1'), ('/storage', 'mmcblk0p2')]
        for _, p in self.fixes: self.bloc(p, 'mmc0')
        self.D, self.etat = {}, {}
        self.noter()

    def bloc(self, part, ou):
        p = '%s/sys/devices/%s/%s/%s' % (self.t, ou, re.sub(r'p?\d+$', '', part), part)
        os.makedirs(p); open(p + '/partition', 'w').close(); os.symlink(p, self.t + '/sys/class/block/' + part)

    def noter(self):
        ecrire(self.kit + '/disques.json', json.dumps({'version': 1, 'a_adopter': [], 'volumes': self.D})); ecrire(self.kit + '/etat.json', json.dumps(self.etat))

    def disque(self, nom, uuid, part='sdb1', fs='ntfs', copies=True, statut='connu', usb=True, ro=False, brancher=True):
        b = bytearray(4096)
        if fs == 'ntfs': b[3:11] = b'NTFS    '; b[0x48:0x50] = int(uuid, 16).to_bytes(8, 'little')
        if fs == 'vfat': b[0x52:0x5a] = b'FAT32   '; b[0x43:0x47] = bytes.fromhex(uuid.replace('-', ''))[::-1]
        ecrire(self.t + '/dev/' + part, bytes(b)); self.bloc(part, 'usb1/1-1' if usb else 'ata1')
        self.disques[nom] = {'part': part, 'ro': ro, 'la': False}; os.makedirs(self.t + '/hors/' + nom)
        if statut: self.D[uuid] = {'label': nom, 'statut': statut, 'vu': '2026-01-01 12:00:00', **({'copies': copies} if copies is not None else {})}
        self.etat[nom] = {'sources': []}
        self.noter()
        if brancher: self.brancher(nom)
        return self.media + '/' + nom

    def montages(self):
        L = [(p, self.t + '/dev/' + x, 'rw') for p, x in self.fixes] + [(self.media + '/' + n, self.t + '/dev/' + d['part'], 'ro' if d['ro'] else 'rw') for n, d in self.disques.items() if d['la']]
        ecrire(self.t + '/mountinfo', ''.join('%d 1 8:%d / %s %s,relatime - fuseblk %s %s\n' % (30 + i, i, p.replace(' ', '\\040'), o, x, o) for i, (p, x, o) in enumerate(L)))

    def brancher(self, nom):
        p = self.media + '/' + nom
        if os.path.isdir(p): os.rmdir(p)
        os.rename(self.t + '/hors/' + nom, p); self.disques[nom]['la'] = True; self.montages()

    def arracher(self, nom):
        """Débranché sans éjecter : le dossier de montage reste, vide."""
        os.rename(self.media + '/' + nom, self.t + '/hors/' + nom); os.makedirs(self.media + '/' + nom); self.disques[nom]['la'] = False; self.montages()

    def module(self):
        """receveur.py chargé à neuf, comme un nouvel appel."""
        with mock.patch.dict(os.environ, {'DISQUE_BOX_RACINE': self.t}):
            s = importlib.util.spec_from_file_location('receveur_essai', RECEVEUR); R = importlib.util.module_from_spec(s); s.loader.exec_module(R)
            R.outils()
        R.POINT, R.SILENCE = 4096, 5
        R.Volume.libre = lambda v: self.libre
        return R

    def arbre(self, racine=None):
        racine = racine or self.media
        return {os.path.relpath(os.path.join(d, f), racine): lire(os.path.join(d, f)) for d, _, F in os.walk(racine) for f in F}


class Base(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.m = Monde(); self.addCleanup(shutil.rmtree, self.m.t, True); self.p = self.m.disque('BOX-07', UA); self.R = self.m.module()

    def go(self, *a, R=None): return (R or self.R).executer([str(x) for x in a])
    def bien(self, *a, **k):
        c, r = self.go(*a, **k); self.assertEqual((c, r['ok']), (0, True), r); return r
    def refus(self, code, *a, **k):
        c, r = self.go(*a, **k); self.assertEqual((c, r['ok'], r['code']), (2 if code == 'usage' else 1, False, code), r); self.assertTrue(r['raison']); return r

    def flux(self, o, ferme=True):
        """Remplace l'entrée standard par ces octets."""
        r, w = os.pipe()
        def pousser():
            try: os.write(w, o) if len(o) < 60000 else [os.write(w, o[i:i + 60000]) for i in range(0, len(o), 60000)]
            except OSError: pass
            if ferme: os.close(w)
        threading.Thread(target=pousser, daemon=True).start()
        self.addCleanup(os.close, r)
        return r

    def recevoir(self, o, offset=0, taille=None, id_=ID, annexe=0, R=None, ferme=True):
        R = R or self.R
        f = self.flux(o, ferme); vrai = R.recevoir
        with mock.patch.object(R, 'recevoir', lambda *a: vrai(*a, flux=f)):
            return R.executer(['recevoir', '--uuid', UA, '--id', id_, '--offset', str(offset), '--taille', str(len(o) if taille is None else taille)] + (['--annexe', str(annexe)] if annexe else []))

    def preparer(self, taille=len(FILM) + 100, gros=len(FILM), id_=ID, uuid=UA, **k): return ('preparer', '--uuid', uuid, '--id', id_, '--taille', taille, '--plus-gros', gros)
    def cmd_ranger(self, nom=NOM, o=FILM, id_=ID, annexes=ANNEXES, plus=(), fiche=FICHE):
        return ['ranger', '--uuid', UA, '--id', id_, '--nom', nom, '--taille', len(o), '--sha256', sha(o), '--fiche', fiche] + [y for x in annexes for y in ('--annexe', x)] + list(plus)

    def recu(self, o=FILM, id_=ID, annexes=True, R=None):
        """Jusqu'à la relecture comprise."""
        self.bien(*self.preparer(id_=id_), R=R)
        self.assertEqual(self.recevoir(o, id_=id_, R=R)[0], 0)
        if annexes:
            self.assertEqual(self.recevoir(AFFICHE, id_=id_, annexe=2, R=R)[0], 0); self.assertEqual(self.recevoir(b'', id_=id_, annexe=3, R=R)[0], 0)
        r = self.bien('somme', '--uuid', UA, '--id', id_, R=R); self.assertEqual((r['taille'], r['sha256']), (len(o), sha(o)))

    def rangee(self, **k): self.recu(); return self.bien(*self.cmd_ranger(**k))
    def miroir(self): return json.loads(lire(self.p + '/.station/registre.json'))
    def hors_station(self): return {k: v for k, v in self.m.arbre(self.p).items() if not k.startswith('.station')}


class Chaine(Base):
    def test_copie_complete(self):
        r = self.bien(*self.preparer()); self.assertEqual((r['disque'], r['nom'], r['systeme'], r['reprise'], r['restes']), ('uuid:' + UA, 'BOX-07', 'ntfs', 0, []))
        self.assertEqual(self.m.arbre(self.p), {'.station/arrivee/.nomedia': b''}, 'l\'essai d\'écriture ne laisse rien')
        r = self.rangee(); self.assertEqual((r['chemin'], r['taille'], r['sha256'], r['deja']), (NOM, len(FILM), sha(FILM), False))
        self.assertEqual(self.hors_station(), {NOM: FILM, 'Films/%s/%s.nfo' % (D, B): NFO.encode(), 'Films/%s/poster.jpg' % D: AFFICHE, 'Films/%s/%s.fr.srt' % (D, B): b'', 'Films/%s/.nomedia' % D: b''})
        self.assertEqual(sorted(os.listdir(self.p + '/.station/arrivee')), ['.nomedia'], 'plus rien de provisoire')
        self.assertFalse(os.path.exists(self.m.t + '/run/disque-box/en-cours'), 'marqueur retiré')

    def test_miroir_comme_la_station(self):
        r = self.rangee(); d = self.miroir(); (k, e), = d['copies'].items()
        # valeur calculée par id_copie() de scripts/copie-source.py (branche de la station) pour ce disque et ce chemin
        self.assertEqual(k, hashlib.sha256(('uuid:%s\0%s' % (UA, unicodedata.normalize('NFC', unicodedata.normalize('NFKD', NOM).casefold()))).lower().encode()).hexdigest()[:16])
        self.assertEqual((d['version'], k, e['id'], e['disque'], e['chemin'], e['taille'], e['sha256'], e['tmdb'], e['titre_fr'], e['etat'], e['retrait']),
                         (1, r['id_copie'], k, 'uuid:' + UA, NOM, len(FILM), sha(FILM), 900001, 'Le Phare : Une Histoire ?', 'verifie', {'station': None, 'box': None}))
        self.assertIsInstance(e['source'], dict); self.assertNotIn('chemin', e['source'], 'aucun chemin de la station')

    def test_reponse_perdue(self):
        self.rangee(); a = self.m.arbre(); r = self.bien(*self.cmd_ranger(), R=self.m.module()); self.assertTrue(r['deja']); self.assertEqual(self.m.arbre(), a)

    def test_ranger_exige_la_relecture(self):
        self.bien(*self.preparer()); self.recevoir(FILM); self.refus('pas-relu', *self.cmd_ranger(annexes=[]))
        self.bien('somme', '--uuid', UA, '--id', ID); time.sleep(0.02)
        self.recevoir(FILM[-3:], offset=len(FILM) - 3, taille=len(FILM)); self.refus('pas-relu', *self.cmd_ranger(annexes=[])); self.assertEqual(self.hors_station(), {})

    def test_fichier_change_apres_la_relecture(self):
        self.recu(annexes=False); time.sleep(0.02)
        with open(self.p + '/.station/arrivee/%s.part' % ID, 'r+b') as f: f.write(b'X')
        self.refus('pas-relu', *self.cmd_ranger(annexes=[])); self.assertEqual(self.hors_station(), {})

    def test_relecture_oubliee(self): self.recu(annexes=False); self.recevoir(FILM[-3:], offset=len(FILM) - 3, taille=len(FILM)); self.assertFalse(os.path.exists(self.p + '/.station/arrivee/%s.somme' % ID))

    def test_empreinte_fausse(self):
        faux = FILM[:-1] + b'X'; self.recu(faux)
        r = self.refus('empreinte', *self.cmd_ranger()); self.assertEqual(r['etat'], 'erreur'); self.assertEqual(self.hors_station(), {}); self.assertFalse(os.path.exists(self.p + '/.station/registre.json'))
        self.bien('nettoyer', '--uuid', UA, '--id', ID); self.assertEqual(self.m.arbre(self.p), {'.station/arrivee/.nomedia': b''})

    def test_taille_fausse(self):
        self.recu(FILM[:-5]); self.refus('empreinte', *self.cmd_ranger())

    def test_annexe_fausse_ou_absente(self):
        self.recu(annexes=False); self.refus('annexe', *self.cmd_ranger()); self.recevoir(b'autre chose', annexe=2); self.recevoir(b'', annexe=3); self.refus('annexe', *self.cmd_ranger()); self.assertEqual(self.hors_station(), {})
        self.refus('annexe', *self.cmd_ranger(annexes=[ANNEXES[0].replace('900001', '900002')]))

    def test_simulations_sans_ecrire(self):
        a = self.m.arbre(); r = self.bien(*self.preparer(), '--simuler'); self.assertTrue(r['simulation']); self.assertEqual(self.m.arbre(), a); self.assertFalse(os.path.exists(self.p + '/.station'))
        self.recu(); a = self.m.arbre(); self.assertTrue(self.bien(*self.cmd_ranger(plus=['--simuler']))['simulation']); self.assertEqual(self.m.arbre(), a)

    def test_nettoyer(self):
        self.recu(); self.recu(id_=ID2, annexes=False); self.assertEqual(self.bien(*self.preparer())['restes'], [ID2])
        r = self.bien('nettoyer', '--uuid', UA, '--id', ID); self.assertIn(ID + '.part', r['retires']); self.assertEqual([f for f in os.listdir(self.p + '/.station/arrivee') if f.startswith(ID + '.')], [])
        self.assertTrue(os.path.exists(self.p + '/.station/arrivee/%s.part' % ID2), 'l\'autre copie reste'); self.assertEqual(self.bien('nettoyer', '--uuid', UA, '--id', ID)['retires'], [])

    def test_sans_nomedia(self): self.recu(); self.bien(*self.cmd_ranger(plus=['--sans-nomedia'])); self.assertNotIn('Films/%s/.nomedia' % D, self.hors_station())

    def test_miroir_abime(self):
        self.recu()
        for o in ('{abîmé', '{"version": 2, "copies": {}}', '{"version": 1, "copies": {"x": {}}}'):
            ecrire(self.p + '/.station/registre.json', o); self.refus('miroir-illisible', *self.cmd_ranger()); self.assertEqual(self.hors_station(), {}); self.assertEqual(lire(self.p + '/.station/registre.json'), o.encode())

    def test_vraie_relecture_du_disque(self):
        self.bien(*self.preparer()); self.recevoir(FILM); vu = []; vrai = os.posix_fadvise
        with mock.patch.object(os, 'posix_fadvise', lambda fd, a, b, c: (vu.append(c), vrai(fd, a, b, c))): self.bien('somme', '--uuid', UA, '--id', ID)
        self.assertEqual(vu, [os.POSIX_FADV_DONTNEED])


class Disque(Base):
    def test_uuid_jamais_le_nom(self):
        self.refus('disque-absent', *self.preparer(uuid=UB)); self.refus('disque-absent', *self.preparer(uuid='BOX-07'))
        self.m.arracher('BOX-07'); os.rmdir(self.p); os.rename(self.m.t + '/hors/BOX-07', self.m.t + '/hors/vrai'); q = self.m.disque('BOX-07', UB, 'sdc1')      # un autre disque sous le même nom
        self.refus('disque-absent', *self.preparer()); self.assertEqual(self.m.arbre(q), {})

    def test_uuid_deux_ecritures(self): self.bien(*self.preparer(uuid='uuid:' + UA)); self.bien(*self.preparer(uuid=UA.lower()))

    def test_statuts(self):
        for s in ('refus', 'sans-reponse', 'nomme', None):
            self.m.D[UA]['statut'] = s; self.m.noter(); self.refus('statut', *self.preparer())
        self.m.D.clear(); self.m.noter(); self.refus('statut', *self.preparer()); self.assertEqual(self.m.arbre(self.p), {})

    def test_copies_autorisees(self):
        for c in (False, None, 'oui', 1):
            self.m.D[UA]['copies'] = c; self.m.noter(); r = self.refus('copies', *self.preparer())
        self.assertEqual(r['raison'], 'copies non autorisées sur ce disque : il faut d\'abord un oui (question sur la box)'); self.m.D[UA].pop('copies'); self.m.noter(); self.refus('copies', *self.preparer())

    def test_autorisation_retiree_en_route(self):
        self.recu(); self.m.D[UA]['copies'] = False; self.m.noter(); self.refus('copies', *self.cmd_ranger()); self.assertEqual(self.recevoir(FILM)[1]['code'], 'copies'); self.bien('nettoyer', '--uuid', UA, '--id', ID)

    def test_source_racine(self):
        self.m.etat['BOX-07']['sources'] = [self.p + '/']; self.m.noter(); self.refus('source-racine', *self.preparer()); self.m.etat['BOX-07']['sources'] = [self.p + '/Films/']; self.m.noter(); self.bien(*self.preparer())
        x = self.m.t + '/storage/.kodi/userdata/profiles/home/sources.xml'; ecrire(x, '<sources><video><source><path pathversion="1">%s/</path></source></video></sources>' % self.p); self.refus('source-racine', *self.preparer())
        ecrire(x, '<sources'); self.refus('source-racine', *self.preparer()); os.remove(x); self.bien(*self.preparer())
        self.m.D[UA]['sources'] = [{'rel': '', 'contenu': 'tvshows'}]; self.m.noter(); self.refus('source-racine', *self.preparer()); self.m.D[UA].pop('sources'); self.m.noter()
        ecrire(self.m.kit + '/etat.json', '{'); self.refus('source-racine', *self.preparer())

    def test_source_racine_sous_l_ancien_nom(self):
        self.m.D[UA]['label'] = 'Ancien'; self.m.etat['Ancien'] = {'sources': [self.m.media + '/Ancien/']}; self.m.noter(); self.refus('source-racine', *self.preparer())

    def test_autre_dossier_de_films(self): os.makedirs(self.p + '/Movies'); self.refus('source-racine', *self.preparer())
    def test_registre_des_disques_illisible(self): ecrire(self.m.kit + '/disques.json', '{'); self.refus('disques-illisibles', *self.preparer())

    def test_lecture_seule(self): self.m.disques['BOX-07']['ro'] = True; self.m.montages(); r = self.refus('lecture-seule', *self.preparer()); self.assertEqual(r['raison'], 'disque en lecture seule')

    def test_fat32(self):
        self.m.disque('CLE', 'AB12-CD34', 'sdc1', 'vfat'); self.bien(*self.preparer(5 * GO, 4294967295, uuid='AB12-CD34')); r = self.refus('fat32', *self.preparer(5 * GO, 4294967296, uuid='AB12-CD34'))
        self.assertEqual(r['raison'], 'disque en FAT32 : un fichier de plus de 4 Go ne peut pas y être écrit'); self.bien(*self.preparer(5 * GO, 4294967296))
        self.refus('fat32', 'recevoir', '--uuid', 'AB12-CD34', '--id', ID, '--offset', 0, '--taille', 4294967296)

    def test_vingt_go(self):
        self.m.libre = 21 * GO; self.bien(*self.preparer(GO, GO)); r = self.refus('place', *self.preparer(GO + 1, GO))
        self.assertEqual(r['raison'], 'place insuffisante sur le disque BOX-07 : 1,00 Go à copier, 21,00 Go libres, 20,00 Go doivent rester libres')

    def test_vingt_go_relus(self):
        self.bien(*self.preparer()); self.m.libre = 20 * GO + 10; self.assertEqual(self.recevoir(FILM)[1]['code'], 'place'); self.assertNotIn('.station/arrivee/%s.part' % ID, self.m.arbre(self.p))
        self.m.libre = 200 * GO; self.recu(); self.m.libre = 20 * GO - 1; self.refus('place', *self.cmd_ranger()); self.assertEqual(self.hors_station(), {})

    def test_place_prise_pendant_le_flux(self):
        self.bien(*self.preparer()); self.R.BLOC = 1024; L = [200 * GO, 20 * GO]; self.R.Volume.libre = lambda v: L.pop(0) if len(L) > 1 else L[0]
        c, r = self.recevoir(FILM); self.assertEqual((r['code'], r['etat'], r['reprise'] >= 4096, r['reprise'] < len(FILM)), ('place', 'erreur', True, True), r)

    def test_place_deja_prise_par_le_part(self):
        self.bien(*self.preparer()); self.recevoir(FILM[:5000], taille=len(FILM)); self.m.libre = 20 * GO + len(FILM) - 5000; r = self.bien(*self.preparer(len(FILM), len(FILM))); self.assertEqual(r['reprise'], 5000)

    def test_jamais_storage_ni_un_disque_interne(self):
        self.m.disque('INTERNE', 'FA05E0000000C333', 'sdd1', usb=False); self.refus('disque-absent', *self.preparer(uuid='FA05E0000000C333'))
        self.m.fixes = [('/flash', 'mmcblk0p1'), ('/storage', 'sdb2')]; self.m.bloc('sdb2', 'usb1/1-1'); self.m.montages()          # la box démarre sur ce même disque USB
        self.refus('disque-absent', *self.preparer()); self.assertEqual(self.m.arbre(self.p), {})

    def test_demarrage_non_identifie(self): self.m.fixes = [('/flash', 'mmcblk0p1')]; self.m.montages(); self.refus('demarrage', *self.preparer())

    def test_point_de_montage_qui_est_un_lien(self):
        s = self.m.t + '/storage/piege'; os.makedirs(s); self.m.arracher('BOX-07'); os.rmdir(self.p); os.symlink(s, self.p); self.m.disques['BOX-07']['la'] = True; self.m.montages()
        self.refus('disque-absent', *self.preparer()); self.assertEqual(os.listdir(s), [])

    def test_monte_deux_fois(self):
        with open(self.m.t + '/mountinfo', 'a') as f: f.write('90 1 8:9 / /storage/ailleurs rw - fuseblk %s/dev/sdb1 rw\n' % self.m.t)
        self.refus('disque-absent', *self.preparer())

    def test_deux_disques_du_meme_uuid(self): self.m.disque('CLONE', UA, 'sdc1'); self.refus('disque-double', *self.preparer())

    def test_renommage_interrompu(self): ecrire(self.m.kit + '/renommage-en-cours.json', json.dumps({'uuid': UA, 'ancien': 'x', 'neuf': 'BOX-07', 'dossier': 'd'})); self.refus('renommage', *self.preparer())

    def test_kit_trop_ancien_ou_absent(self):
        f = self.m.kit + '/usb-bibliotheque.py'; s = lire(f).decode()
        for t, code in ((s.replace('PROTECTION_NOMS = 1', 'PROTECTION_NOMS = 0'), 'kit-ancien'), ('PROTECTION_NOMS = True\n', 'kit-ancien'), ('x = (', 'kit-absent')):
            ecrire(f, t); self.R.U = None
            with mock.patch.dict(os.environ, {'DISQUE_BOX_RACINE': self.m.t}): self.refus(code, *self.preparer())

    def test_service_qui_ignore_les_copies(self):
        """Retour à une version sans COPIES_BOX : `copies: true` est resté, mais plus rien n'est écrit ; l'inventaire marche encore."""
        f = self.m.kit + '/usb-bibliotheque.py'; s = lire(f).decode(); ecrire(f, s.replace('COPIES_BOX = 1', 'COPIES_BOX_ = 1')); self.R.U = None
        with mock.patch.dict(os.environ, {'DISQUE_BOX_RACINE': self.m.t}): self.refus('kit-ancien', *self.preparer()); self.assertEqual(self.go('inventaire')[1]['disques'][0]['statut'], 'connu')
        self.assertEqual(self.m.arbre(self.p), {})

    def test_lecture_en_cours(self):
        self.recu(); self.R.kodi_lit = lambda: True
        for c in (self.preparer(), ('somme', '--uuid', UA, '--id', ID), self.cmd_ranger()): self.refus('lecture', *c)
        self.assertEqual(self.recevoir(FILM)[1]['code'], 'lecture'); self.assertEqual(self.hors_station(), {})

    def test_reponses_de_kodi(self):
        for rep, attendu in (([], False), ([{'playerid': 1}], True), (None, True)):
            s = socket.create_server(('127.0.0.1', 0)); self.R.U.RPC = s.getsockname()
            def servir(s=s, rep=rep):
                c = s.accept()[0]; q = json.loads(c.recv(4096)); c.sendall(json.dumps({'id': q['id'], 'result': rep} if rep is not None else {'id': q['id'], 'error': {}}).encode()); c.close()
            t = threading.Thread(target=servir); t.start(); self.assertIs(self.R.kodi_lit(), attendu); t.join(); s.close()
        self.assertIs(self.R.kodi_lit(), False, 'Kodi arrêté : rien ne se lit')


class Recevoir(Base):
    def setUp(self): super().setUp(); self.bien(*self.preparer()); self.a = self.p + '/.station/arrivee/' + ID

    def test_reprise_a_l_octet(self):
        for i in (1, 4095, 4096, 4097, 9999):
            c, r = self.recevoir(FILM[:i], taille=len(FILM)); self.assertEqual((c, r['taille'], r['complet'], r['motif']), (0, i, False, 'flux-ferme')); self.assertEqual(self.bien(*self.preparer(), R=self.m.module())['reprise'], i)
            c, r = self.recevoir(FILM[i:], i, len(FILM), R=self.m.module()); self.assertEqual((c, r['complet'], lire(self.a + '.part')), (0, True, FILM))

    def test_reprise_plus_tot_que_le_point(self): self.recevoir(b'Z' * 9000, taille=len(FILM)); c, r = self.recevoir(FILM[100:], 100, len(FILM)); self.assertEqual(lire(self.a + '.part'), b'Z' * 100 + FILM[100:])
    def test_reduction_du_point(self):
        """Repris plus tôt, puis coupé avant toute écriture : l'ancien point, plus loin, ne vaut plus."""
        self.recevoir(FILM[:5000], taille=len(FILM)); R = self.m.module()
        with mock.patch.object(R, 'lire_flux', side_effect=Coupure), self.assertRaises(Coupure): self.recevoir(FILM[100:], 100, len(FILM), R=R)
        self.assertEqual(lire(self.a + '.part.point'), b'100')

    def test_reprise_trop_loin(self): self.recevoir(FILM[:5000], taille=len(FILM)); c, r = self.recevoir(FILM[6000:], 6000, len(FILM)); self.assertEqual((r['code'], r['reprise']), ('reprise', 5000)); self.assertEqual(lire(self.a + '.part'), FILM[:5000])
    def test_coupe_a_la_reprise(self): self.recevoir(FILM, taille=len(FILM)); self.recevoir(FILM[100:200], 100, len(FILM)); self.assertEqual(lire(self.a + '.part'), FILM[:200])
    def test_reprise_sans_debut(self): self.assertEqual(self.recevoir(FILM[9:], 9, len(FILM))[1]['code'], 'reprise')

    def test_queue_non_sure_apres_une_coupure(self):
        self.recevoir(FILM[:5000], taille=len(FILM))
        with open(self.a + '.part', 'ab') as f: f.write(b'\0' * 4000)                 # taille agrandie, contenu jamais écrit : ce que laisse une coupure de courant
        self.assertEqual(self.bien(*self.preparer())['reprise'], 5000); self.recevoir(FILM[5000:], 5000, len(FILM)); self.assertEqual(lire(self.a + '.part'), FILM)

    def test_courant_coupe_en_plein_flux(self):
        """Coupure à chaque écriture ou fsync : le point de reprise ne dépasse jamais ce qui est bon."""
        for n in range(1, 60):
            R = self.m.module()
            try:
                with couper(R, n): r = self.recevoir(FILM, R=R)
                self.assertGreater(n, 8); break
            except Coupure: pass
            x = self.bien(*self.preparer(), R=self.m.module())['reprise']; self.assertEqual(lire(self.a + '.part')[:x] if x else b'', FILM[:x]); c, r = self.recevoir(FILM[x:], x, len(FILM), R=self.m.module()); self.assertEqual((c, lire(self.a + '.part')), (0, FILM))
            self.bien('nettoyer', '--uuid', UA, '--id', ID)
        else: self.fail('jamais fini')

    def test_flux_trop_long(self): c, r = self.recevoir(FILM + b'x', taille=len(FILM)); self.assertEqual((r['code'], lire(self.a + '.part')), ('flux-trop-long', FILM))
    def test_flux_muet(self): self.R.SILENCE = 0.2; c, r = self.recevoir(FILM[:5000], taille=len(FILM), ferme=False); self.assertEqual((c, r['motif'], r['taille'], r['complet']), (0, 'silence', 5000, False))

    def test_pause_pendant_une_lecture(self):
        self.R.BLOC = 1024; L = [False, False]; self.R.kodi_lit = lambda: L.pop(0) if L else True; c, r = self.recevoir(FILM); self.assertEqual((c, r['motif'], r['complet'], r['taille']), (0, 'lecture', False, 8192)); self.assertEqual(lire(self.a + '.part'), FILM[:8192])

    def test_disque_plein(self):
        self.R.BLOC = 1024; vrai, n = os.write, [0]
        def plein(fd, o):
            if len(o) == 1024: n[0] += 1
            if n[0] > 6: raise OSError(errno.ENOSPC, 'x')
            return vrai(fd, o)
        with mock.patch.object(os, 'write', plein): c, r = self.recevoir(FILM)
        self.assertEqual((c, r['code'], r['etat'], r['reprise']), (1, 'disque-plein', 'erreur', 4096), r); self.assertEqual(self.bien(*self.preparer())['reprise'], 4096); self.assertEqual(lire(self.a + '.part')[:4096], FILM[:4096])

    def test_disque_retire_en_route(self):
        for quand in (1, 3, 6, 9):
            R = self.m.module(); R.BLOC = 1024; vrai, n = R.lire_flux, [0]
            def arrache(*a):
                n[0] += 1
                if n[0] == quand: self.m.arracher('BOX-07')
                return vrai(*a)
            R.lire_flux = arrache; c, r = self.recevoir(FILM, R=R); self.assertEqual((c, r['code'], r['raison']), (1, 'disque-retire', 'le disque « BOX-07 » a été débranché'), r); self.assertEqual(os.listdir(self.p), [], 'rien dans le point de montage vide')
            self.assertEqual(self.go(*self.preparer())[1]['code'], 'disque-absent'); self.m.brancher('BOX-07'); x = self.bien(*self.preparer())['reprise']; self.assertEqual(x, r['reprise']); self.recevoir(FILM[x:], x, len(FILM)); self.assertEqual(lire(self.a + '.part'), FILM)

    def test_autre_disque_au_meme_endroit(self):
        R = self.m.module(); vrai = R.lire_flux
        def echange(*a):
            b = bytearray(lire(self.m.t + '/dev/sdb1')); b[0x48] ^= 1; ecrire(self.m.t + '/dev/sdb1', bytes(b)); return vrai(*a)
        R.lire_flux = echange; self.assertEqual(self.recevoir(FILM, R=R)[1]['code'], 'disque-retire')

    def test_erreur_du_disque(self):
        with mock.patch.object(self.R, 'lire_flux', side_effect=OSError(errno.EIO, 'Input/output error')): self.assertEqual(self.recevoir(FILM)[1]['code'], 'erreur-disque')

    def test_part_est_un_lien(self):
        c = self.m.t + '/storage/precieux'; ecrire(c, 'garde'); os.symlink(c, self.a + '.part'); self.assertFalse(self.recevoir(FILM)[1]['ok']); self.assertEqual(lire(c), b'garde')

    def test_provisoire_qui_est_un_lien(self):
        c = self.m.t + '/storage/precieux'; ecrire(c, 'garde'); os.symlink(c, self.a + '.part.point.new'); self.assertFalse(self.recevoir(FILM)[1]['ok']); self.assertEqual(lire(c), b'garde')

    def test_part_est_un_dossier(self): os.makedirs(self.a + '.part'); self.assertEqual(self.recevoir(FILM)[1]['code'], 'chemin')
    def test_sans_preparer(self): shutil.rmtree(self.p + '/.station'); self.assertEqual(self.recevoir(FILM)[1]['code'], 'pas-prepare'); self.assertEqual(self.m.arbre(self.p), {})


def couper(R, n, avant=None, exc=Coupure):
    """À la n-ième opération qui change le disque : le courant tombe (ou avant() est appelé, une fois)."""
    compte = [0]
    def tour(f):
        def g(*a, **k):
            compte[0] += 1
            if compte[0] == n:
                if avant is None: raise exc
                avant()
            return f(*a, **k)
        return g
    P = [mock.patch.object(os, x, tour(getattr(os, x))) for x in ('mkdir', 'replace', 'rename', 'unlink', 'rmdir', 'ftruncate', 'fsync')] + [mock.patch.object(R, 'renommer_sans_ecraser', tour(R.renommer_sans_ecraser))]
    class C:
        fait = property(lambda s: compte[0] >= n)
        def __enter__(s): [p.start() for p in P]; return s
        def __exit__(s, *a): [p.stop() for p in P]
    return C()


class Coupures(Base):
    def attendu(self):
        m = Monde(); self.addCleanup(shutil.rmtree, m.t, True); g, self.m, self.p = (self.m, self.p), m, m.disque('BOX-07', UA); self.R = m.module(); self.rangee(); a = self.hors_station(); self.m, self.p = g; self.R = self.m.module(); return a

    def suite(self, avant):
        """Coupure à chaque opération de « ranger », puis reprise ; ou abandon par « nettoyer »."""
        bon, n = self.attendu(), 0
        for abandon in (False, True):
            for n in range(1, 200):
                self.recu(); R = self.m.module(); fini = False
                try:
                    with couper(R, n, avant and (lambda: avant())) as c: r = R.executer([str(x) for x in self.cmd_ranger()]); fini = not c.fait
                except Coupure: r = None
                if r and not r[1]['ok']: self.assertIn(r[1]['code'], ('disque-retire', 'disque-absent'), (n, r)); self.assertEqual(os.listdir(self.p), [], 'rien dans le point de montage vide')
                if not self.m.disques['BOX-07']['la']: self.m.brancher('BOX-07')
                h = self.hors_station()
                if NOM in h: self.assertEqual(h, bon, 'vidéo visible : complète, et tout le reste déjà là (coupure %d)' % n)
                R = self.m.module()
                if abandon and not fini:
                    c, r = self.go('nettoyer', '--uuid', UA, '--id', ID, R=R)
                    if r['ok'] and NOM not in h: self.assertEqual((self.hors_station(), [f for f in os.listdir(self.p + '/.station/arrivee') if f != '.nomedia'], os.path.isdir(self.p + '/Films/' + D)), ({}, [], False), n)
                    elif not r['ok']: self.assertEqual(r['code'], 'deja-range')
                if not abandon or NOM in h:
                    self.assertEqual(self.go(*self.cmd_ranger(), R=R)[0], 0, n); self.assertEqual(self.hors_station(), bon, n); self.assertEqual([e['etat'] for e in self.miroir()['copies'].values()], ['verifie']); self.assertEqual(os.listdir(self.p + '/.station/arrivee'), ['.nomedia'], n)
                for x in ('Films', '.station'): shutil.rmtree(self.p + '/' + x, True)
                if fini: break
            else: self.fail('jamais fini')
            self.assertGreater(n, 25)

    def test_courant_coupe_a_chaque_etape_de_ranger(self): self.suite(None)
    def test_disque_retire_a_chaque_etape_de_ranger(self): self.suite(lambda: self.m.arracher('BOX-07'))

    def test_disque_plein_pendant_ranger(self):
        self.recu(); vrai = self.R.ecrire_petit
        with mock.patch.object(self.R, 'ecrire_petit', lambda a, n, o: vrai(a, n, o) if not n.endswith('.a1.part') else (_ for _ in ()).throw(OSError(errno.ENOSPC, 'x'))): self.refus('disque-plein', *self.cmd_ranger())
        self.assertNotIn(NOM, self.hors_station()); self.bien(*self.cmd_ranger(), R=self.m.module()); self.assertIn(NOM, self.hors_station())


class Collisions(Base):
    def setUp(self): super().setUp(); self.recu()
    def pris(self, **k):
        a = self.hors_station(); r = self.refus('nom-pris', *self.cmd_ranger(**k)); self.assertIn('jamais d\'écrasement', r['raison']); self.assertEqual(self.hors_station(), a); self.assertTrue(os.path.exists(self.p + '/.station/arrivee/%s.part' % ID))

    def test_meme_dossier(self): ecrire('%s/Films/%s/a.txt' % (self.p, D), 'à lui'); self.pris()
    def test_casse(self): ecrire('%s/films/%s/%s' % (self.p, D.upper(), V.upper()), 'à lui'); self.pris()

    def test_forme_unicode(self):
        n = 'Films/Épopée (2002)/Épopée (2002).mkv'; ecrire(self.p + '/' + unicodedata.normalize('NFD', n), 'à lui'); self.pris(nom=n, annexes=[]); self.pris(nom='Films/ÉPOPÉE (2002)/x.mkv', annexes=[])

    def test_fichier_a_la_place_du_dossier(self): ecrire('%s/Films/%s' % (self.p, D), 'x'); self.refus('chemin', *self.cmd_ranger())
    def test_dossier_vide(self): os.makedirs('%s/Films/%s' % (self.p, D)); self.bien(*self.cmd_ranger())

    def test_films_deja_la_autrement_ecrit(self):
        ecrire(self.p + '/FILMS/Autre (1999)/Autre (1999).mkv', 'à lui'); self.bien(*self.cmd_ranger()); self.assertEqual(sorted(os.listdir(self.p)), ['.station', 'FILMS']); self.assertEqual(lire(self.p + '/FILMS/Autre (1999)/Autre (1999).mkv'), b'\xc3\xa0 lui')

    def test_seconde_edition(self):
        self.bien(*self.cmd_ranger()); self.recu(FILM + b'2', id_=ID2); e = 'Films/%s/%s {edition-IMAX}' % (D, B); A = [annexe(1, B + ' {edition-IMAX}.nfo', NFO.encode(), True), ANNEXES[1]]
        self.bien(*self.cmd_ranger(e + '.mkv', FILM + b'2', ID2, A)); h = self.hors_station(); self.assertEqual((h[NOM], h[e + '.mkv'], len(self.miroir()['copies'])), (FILM, FILM + b'2', 2))

    def test_seconde_edition_autre_affiche(self):
        self.bien(*self.cmd_ranger()); self.recu(id_=ID2); ecrire('%s/Films/%s/poster.jpg' % (self.p, D), 'changée'); a = self.hors_station()
        self.refus('nom-pris', *self.cmd_ranger('Films/%s/%s {edition-IMAX}.mkv' % (D, B), id_=ID2, annexes=[ANNEXES[1]])); self.assertEqual(self.hors_station(), a)

    def test_autre_titre_dans_un_dossier_de_l_outil(self):
        self.bien(*self.cmd_ranger()); self.recu(id_=ID2); self.refus('nom-pris', *self.cmd_ranger('Films/%s/autre.mkv' % D, id_=ID2, annexes=[], fiche=FICHE.replace('900001', '900002')))

    def test_apparu_au_dernier_moment(self):
        """Un fichier du même nom arrive entre le contrôle et le renommage : le noyau, ou la relecture juste avant, refuse."""
        for noyau in (False,) if sans_renameat2() else (True, False):      # musl (essais en conteneur) n'a pas renameat2 ; la glibc de la box, si
            R = self.m.module(); vrai = R.renommer_sans_ecraser
            def tard(sp, s, dp, d):
                if d == V: ecrire('%s/%s' % (self.p, NOM), 'à lui')
                return vrai(sp, s, dp, d)
            v2 = R.Volume.verifier
            def tard2(v):
                if os.path.exists('%s/Films/%s/%s.fr.srt' % (self.p, D, B)): ecrire('%s/%s' % (self.p, NOM), 'à lui')
                return v2(v)
            with mock.patch.object(R, 'renommer_sans_ecraser', tard) if noyau else mock.patch.object(R.Volume, 'verifier', tard2), mock.patch('ctypes.CDLL', *([] if noyau else [mock.Mock(side_effect=OSError)]), **({'wraps': VRAI_CDLL} if noyau else {})): c, r = self.go(*self.cmd_ranger(), R=R)
            self.assertEqual((c, r['code'], lire(self.p + '/' + NOM)), (1, 'nom-pris', 'à lui'.encode()), r); shutil.rmtree(self.p + '/Films'); shutil.rmtree(self.p + '/.station'); self.recu()

    def test_sans_renameat2(self):
        with mock.patch('ctypes.CDLL', side_effect=OSError): self.bien(*self.cmd_ranger()); self.assertEqual(self.hors_station()[NOM], FILM)

    def test_deja_a_un_autre_nom(self):
        R = self.m.module(); arret = [0]
        with couper(R, 12):
            with self.assertRaises(Coupure): self.go(*self.cmd_ranger(), R=R)
        self.refus('autre-rangement', *self.cmd_ranger('Films/Autre (2001)/Autre (2001).mkv', annexes=[]))


def sans_renameat2():
    return not hasattr(ctypes.CDLL(None), 'renameat2')


class Malveillant(Base):
    def test_noms(self):
        self.recu(annexes=False); a = self.m.arbre()
        for n in ('../x/y.mkv', 'Films/../x.mkv', 'Films/../../y.mkv', 'Films/x/..', '/Films/x/y.mkv', '/storage/x/y.mkv', 'Films//y.mkv', 'Films/./y.mkv', 'Films/x/y/z.mkv', 'Films/y.mkv', 'Perso/x/y.mkv', '.station/arrivee/y.mkv', 'films/x/y.mkv', 'Films/x\\y/z.mkv',
                  'Films/x/a:b.mkv', 'Films/x/a?.mkv', 'Films/x/a\n.mkv', 'Films/x./y.mkv', 'Films/x /y.mkv', 'Films/x/CON.mkv', 'Films/aux/y.mkv', 'Films/x/%s.mkv' % ('é' * 130), 'Films/x/\udcff.mkv', unicodedata.normalize('NFD', 'Films/É/y.mkv'), ''):
            self.refus('chemin', *self.cmd_ranger(n, annexes=[]))
        self.refus('serie', *self.cmd_ranger('Séries/x/Saison 01/y.mkv', annexes=[])); self.assertEqual(self.m.arbre(), a)

    def test_annexes(self):
        self.recu()
        for d in ({'nom_propose': 'Films/Autre/x.jpg'}, {'nom_propose': '../x.jpg'}, {'nom_propose': 'Films/%s/autre.nfo' % D}, {'nom_propose': NOM}, {'nom_propose': 'Films/%s/%s' % (D, V.upper())}, {'nom_propose': 'Films/%s/.nomedia' % D}, {'n': 0}, {'n': '../1'}, {'n': 100}, {'taille': -1}, {'sha256': 'x'}, {'nom_propose': None}):
            c, r = self.go(*self.cmd_ranger(annexes=[json.dumps({**json.loads(ANNEXES[1]), **d})])); self.assertIn(r['code'], ('chemin', 'annexe'), d)
        self.refus('annexe', *self.cmd_ranger(annexes=[ANNEXES[1], ANNEXES[1]])); self.refus('usage', *self.cmd_ranger(annexes=['[]'])); self.refus('usage', *self.cmd_ranger(fiche='{"titre_fr": "x"}')); self.assertEqual(self.hors_station(), {})

    def test_arguments(self):
        for a in ((), ('effacer',), ('retirer', '--uuid', UA, '--id', ID), ('somme', '--uuid', UA), ('somme', '--uuid', '../x', '--id', ID), ('somme', '--uuid', UA, '--id', '../../x'), ('somme', '--uuid', UA, '--id', ID + '/x'), ('somme', '--uuid', UA, '--id', ID, '--force'),
                  ('recevoir', '--uuid', UA, '--id', ID, '--offset', '-1', '--taille', '5'), ('recevoir', '--uuid', UA, '--id', ID, '--offset', '0', '--taille', '5', '--annexe', '0'), ('recevoir', '--uuid', UA, '--id', ID, '--offset', '1e3', '--taille', '5')):
            self.refus('usage', *a)
        self.assertEqual(self.m.arbre(self.p), {})

    def test_liens_sur_le_disque(self):
        hors = self.m.t + '/storage/hors'; os.makedirs(hors)
        os.symlink(hors, self.p + '/.station'); self.refus('chemin', *self.preparer()); os.unlink(self.p + '/.station')
        self.recu(); os.symlink(hors, self.p + '/Films'); self.refus('chemin', *self.cmd_ranger()); os.unlink(self.p + '/Films')
        os.makedirs(self.p + '/Films'); os.symlink(hors, self.p + '/Films/' + D); self.refus('chemin', *self.cmd_ranger()); os.unlink(self.p + '/Films/' + D)
        ecrire('%s/Films/%s/x' % (self.p, D), ''); os.unlink('%s/Films/%s/x' % (self.p, D)); os.symlink(hors + '/cible', '%s/Films/%s/%s' % (self.p, D, V)); c, r = self.go(*self.cmd_ranger()); self.assertFalse(r['ok']); self.assertEqual(os.listdir(hors), [])

    def test_autre_volume_dans_le_disque(self):
        self.bien(*self.preparer()); vrai = os.fstat; faux = os.stat(self.p + '/.station').st_ino
        with mock.patch.object(os, 'fstat', lambda fd: types.SimpleNamespace(st_dev=-1, st_ino=1) if vrai(fd).st_ino == faux else vrai(fd)): self.refus('chemin', *self.preparer())


LANCEUR = """import importlib.util, os, sys
s = importlib.util.spec_from_file_location('r', %r); R = importlib.util.module_from_spec(s); s.loader.exec_module(R)
R.POINT, R.SILENCE, R.BLOC = 65536, 20, 16384
R.Volume.libre = lambda v: 200 * 10 ** 9
sys.argv[0] = 'receveur.py'; sys.exit(R.main())
"""


class Commande(Base):
    """Le vrai programme, lancé comme par la station : python3 -I, arguments en liste, flux sur l'entrée standard."""
    def lancer(self, *a, **k):
        ecrire(self.m.t + '/lanceur.py', LANCEUR % RECEVEUR)
        return subprocess.Popen([sys.executable, '-I', self.m.t + '/lanceur.py', *map(str, a)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={'DISQUE_BOX_RACINE': self.m.t, 'PATH': '/usr/bin:/bin'}, **k)

    def une_ligne(self, p, entree=b''):
        o, e = p.communicate(entree, 60); self.assertEqual(e, b'', e.decode()); self.assertEqual((o.count(b'\n'), o[-1:]), (1, b'\n'), o); return p.returncode, json.loads(o)

    def test_tout(self):
        gros = os.urandom(300000)
        self.assertEqual(self.une_ligne(self.lancer(*self.preparer(400000, 300000)))[0], 0)
        self.assertEqual(self.une_ligne(self.lancer('recevoir', '--uuid', UA, '--id', ID, '--offset', 0, '--taille', len(gros)), gros[:100000])[1]['taille'], 100000)
        self.assertTrue(self.une_ligne(self.lancer('recevoir', '--uuid', UA, '--id', ID, '--offset', 100000, '--taille', len(gros)), gros[100000:])[1]['complet'])
        self.assertEqual(self.une_ligne(self.lancer('somme', '--uuid', UA, '--id', ID))[1]['sha256'], sha(gros)); self.assertEqual(self.une_ligne(self.lancer(*self.cmd_ranger(o=gros, annexes=ANNEXES[:1])))[0], 0); self.assertEqual(self.hors_station()[NOM], gros)
        c, r = self.une_ligne(self.lancer('inventaire')); self.assertEqual((c, r['version'], r['disques'][0]['fichiers'][0]['chemin']), (0, 1, NOM))
        self.assertEqual([self.une_ligne(self.lancer(*a))[0] for a in ((), ('somme', '--uuid', UA, '--id', ID2))], [2, 1])

    def en_route(self):
        """Un « recevoir » qui attend la suite du flux, au moins un point posé."""
        self.une_ligne(self.lancer(*self.preparer(400000, 300000))); p = self.lancer('recevoir', '--uuid', UA, '--id', ID, '--offset', 0, '--taille', 300000); p.stdin.write(b'a' * 150000); p.stdin.flush(); f = self.p + '/.station/arrivee/%s.part' % ID
        fin = time.time() + 20
        while time.time() < fin and not (os.path.exists(f + '.point') and int(lire(f + '.point') or 0) >= 65536 and os.path.getsize(f) >= 147456): time.sleep(0.02)
        self.assertLess(time.time(), fin); return p, f

    def test_marqueur(self):
        p, f = self.en_route(); e = self.R.en_cours(); self.assertEqual((e['verbe'], e['disque'], e['id'], e['pid']), ('recevoir', 'uuid:' + UA, ID, p.pid)); self.assertEqual(self.une_ligne(self.lancer('nettoyer', '--uuid', UA, '--id', ID))[1]['code'], 'occupe'); self.assertTrue(os.path.exists(f))
        self.une_ligne(p, b'b' * 150000); self.assertIsNone(self.R.en_cours()); self.assertFalse(os.path.exists(self.m.t + '/run/disque-box/en-cours'))

    def test_liaison_coupee(self):
        for s in (signal.SIGTERM, signal.SIGHUP):
            p, f = self.en_route(); p.send_signal(s); o, _ = p.communicate(timeout=30); r = json.loads(o); self.assertEqual((p.returncode, r['code'], r['reprise'] >= 147456), (1, 'interrompu', True), r); self.assertEqual(int(lire(f + '.point')), r['reprise']); self.assertIsNone(self.R.en_cours()); self.une_ligne(self.lancer('nettoyer', '--uuid', UA, '--id', ID))

    def test_tue_net(self):
        p, f = self.en_route(); p.kill(); p.communicate(); self.assertTrue(os.path.exists(self.m.t + '/run/disque-box/en-cours')); self.assertIsNone(self.R.en_cours(), 'marqueur orphelin : ne bloque ni l\'éjection ni la suite')
        x = self.une_ligne(self.lancer(*self.preparer(400000, 300000)))[1]['reprise']; self.assertGreaterEqual(x, 65536); self.assertEqual(lire(f)[:x], b'a' * min(x, 150000))


class Inventaire(Base):
    CHAMPS = {'id': (str, type(None)), 'nom': (str, type(None)), 'montage': (str, type(None)), 'present': bool, 'systeme': str, 'ecriture': bool, 'taille': (int, type(None)), 'libre': (int, type(None)), 'statut': str, 'copies': bool, 'source_racine': bool, 'vu_le': (int, type(None)), 'perimetre': list, 'fichiers_complets': bool, 'fichiers': list}

    def releve(self, R=None):
        c, r = self.go('inventaire', R=R); self.assertEqual(c, 0, r); self.assertEqual(set(r), {'version', 'releve', 'box', 'lecture_en_cours', 'disques'}); self.assertIs(type(r['releve']), int)
        for d in r['disques']:
            self.assertEqual(set(d), set(self.CHAMPS)); self.assertIn(d['statut'], ('connu', 'nouveau', 'refuse', 'question')); [self.assertIsInstance(d[k], t, k) for k, t in self.CHAMPS.items()]
            for f in d['fichiers']: self.assertEqual(set(f), {'chemin', 'taille', 'modifie'}); self.assertFalse(f['chemin'].startswith('/') or '..' in f['chemin'].split('/'))
        ids = [d['id'] for d in r['disques'] if d['id']]; self.assertEqual(len(ids), len(set(ids))); return r

    def test_contenu(self):
        for f in (NOM, 'Films/x/notes.txt', 'Séries/Une Série (2003)/Saison 01/Une Série S01E01.mkv', 'Vacances/perso.mkv', '$RECYCLE.BIN/x.mkv', '.station/arrivee/x.mkv', 'racine.mkv'): ecrire(self.p + '/' + f, 'x')
        a = self.m.arbre(); d, = self.releve()['disques']; self.assertEqual(sorted(f['chemin'] for f in d['fichiers']), [NOM, 'Séries/Une Série (2003)/Saison 01/Une Série S01E01.mkv'], 'rien des autres dossiers')
        self.assertEqual((d['id'], d['nom'], d['present'], d['statut'], d['copies'], d['source_racine'], d['perimetre'], d['fichiers_complets'], d['systeme'], d['ecriture']), ('uuid:' + UA, 'BOX-07', True, 'connu', True, False, ['Films', 'Séries'], True, 'ntfs', True)); self.assertEqual(self.m.arbre(), a)

    def test_dossier_personnel_jamais_ouvert(self):
        ecrire(self.p + '/Vacances/perso.mkv', 'x'); ecrire(self.p + '/' + NOM, 'x'); ouverts, vrai = [], os.open
        with mock.patch.object(os, 'open', lambda p, *a, **k: (ouverts.append(str(p)), vrai(p, *a, **k))[1]): self.releve()
        self.assertIn('Films', ouverts); self.assertNotIn('Vacances', ouverts)

    def test_disque_absent_jamais_vide(self):
        self.m.arracher('BOX-07'); d, = self.releve()['disques']; self.assertEqual((d['present'], d['fichiers'], d['fichiers_complets'], d['perimetre'], d['libre'], d['montage']), (False, [], False, [], None, None)); self.assertEqual(d['vu_le'], int(time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))))

    def test_source_racine(self):
        self.m.etat['BOX-07']['sources'] = [self.p + '/']; self.m.D[UA]['exclus'] = ['Vacances']; self.m.D[UA]['copies'] = False; self.m.noter(); ecrire(self.p + '/Une Série (2003)/a S01E01.mkv', 'x'); ecrire(self.p + '/Vacances/perso.mkv', 'x'); d, = self.releve()['disques']
        self.assertEqual((d['source_racine'], d['copies'], d['perimetre'], [f['chemin'] for f in d['fichiers']], d['fichiers_complets']), (True, False, ['.'], ['Une Série (2003)/a S01E01.mkv'], False))

    def test_retire_pendant_le_releve(self):
        ecrire(self.p + '/' + NOM, 'x'); R = self.m.module(); vrai = os.scandir
        def arrache(*a):
            if self.m.disques['BOX-07']['la']: self.m.arracher('BOX-07')
            return vrai(*a)
        with mock.patch.object(os, 'scandir', arrache): d, = self.releve(R)['disques']
        self.assertEqual((d['present'], d['fichiers'], d['fichiers_complets']), (False, [], False))

    def test_dossier_illisible(self):
        ecrire(self.p + '/' + NOM, 'x')
        with mock.patch.object(os, 'scandir', side_effect=OSError(errno.EIO, 'x')): self.assertFalse(self.releve()['disques'][0]['fichiers_complets'])

    def test_deux_volumes_du_meme_uuid(self): self.m.disque('CLONE', UA, 'sdc1'); self.assertEqual([(d['id'], d['copies'], d['fichiers_complets']) for d in self.releve()['disques']], [(None, False, False)] * 2)

    def test_disque_nouveau(self): self.m.disque('CLE', 'AB12-CD34', 'sdc1', 'vfat', statut=None); d = self.releve()['disques'][1]; self.assertEqual((d['id'], d['statut'], d['copies'], d['systeme']), ('uuid:AB12-CD34', 'nouveau', False, 'vfat'))

    def test_trop_gros_reduit(self):
        for i in range(300): ecrire('%s/Séries/S/%s %03d.mkv' % (self.p, 'x' * 100, i), 'x')
        ecrire(self.p + '/' + NOM, 'x'); self.R.INVENTAIRE_VISE, self.R.INVENTAIRE_MAX = 15000, 20000; r = self.releve(); d = r['disques'][0]; self.assertLessEqual(len(self.R.en_ligne(r)), 15000); self.assertFalse(d['fichiers_complets']); self.assertEqual(d['fichiers'][0]['chemin'], NOM)

    def test_trop_gros_refuse(self):
        ecrire(self.p + '/' + NOM, 'x'); self.R.INVENTAIRE_VISE = self.R.INVENTAIRE_MAX = 300; r = self.refus('inventaire-trop-gros', 'inventaire'); self.assertEqual(r['raison'], 'relevé de la box trop gros (plus de 2 Mo) : fichier entier refusé, rien n\'en est déduit (aucun disque n\'est tenu pour vide)'); self.assertNotIn('disques', r)

    def test_borne_du_releve(self): [ecrire('%s/Films/a%d/a.mkv' % (self.p, i), 'x') for i in range(5)]; self.R.ENTREES_MAX = 4; self.assertFalse(self.releve()['disques'][0]['fichiers_complets'])
    def test_registre_illisible(self): ecrire(self.m.kit + '/disques.json', '{'); self.refus('disques-illisibles', 'inventaire')

    def test_pas_de_marqueur(self): self.releve(); self.assertFalse(os.path.exists(self.m.t + '/run/disque-box'))


K = types.SimpleNamespace(profil='home', enfant='', joueurs=[], cond=set(), questions=[], reponse=False, attente=0, ok=[], journal=[], position=0, total=0, joue=False, fichier='')


class Joueur:
    def isPlaying(self): return K.joue
    def getTime(self): return K.position
    def getTotalTime(self): return K.total
    def getPlayingFile(self): return K.fichier


def yesno(titre, texte, **k):
    K.questions.append((texte, k)); time.sleep(K.attente); K.apres() if getattr(K, 'apres', None) else None; return K.reponse


def faux_kodi():
    sys.modules['xbmc'] = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, log=lambda t, n=1: K.journal.append(t), Player=Joueur, getCondVisibility=lambda c: c in K.cond, getInfoLabel=lambda l: K.profil, executeJSONRPC=lambda s: json.dumps({'result': K.joueurs}))
    sys.modules['xbmcgui'] = types.SimpleNamespace(DLG_YESNO_NO_BTN=10, Window=lambda i: types.SimpleNamespace(getProperty=lambda k: K.enfant), Dialog=lambda: types.SimpleNamespace(yesno=yesno, ok=lambda t, m: K.ok.append(m)))
    sys.path.insert(0, ADDON)


class ApresLecture(Base):
    def setUp(self):
        super().setUp(); self.rangee(); K.__dict__.update(profil='home', enfant='', joueurs=[], cond=set(), questions=[], reponse=True, attente=0, ok=[], journal=[], joue=False, apres=None)
        for m in ('apres_lecture', 'question_effacer', 'commun'): sys.modules.pop(m, None)
        faux_kodi(); import apres_lecture as A, question_effacer as Q; self.A, self.Q = A, Q
        A._module[0], A.EN_COURS, A.NUIT = self.R, self.m.t + '/run/disque-box/en-cours', ('99:98', '99:99'); self.f = self.p + '/' + NOM; self.dit = []

    def station(self, *reponses):
        """Fausse station ; sans argument : oui à tout."""
        L = list(reponses)
        def dire(q, d, c): self.dit.append((q, d, c)); r = L.pop(0) if L else 'oui'; return r() if callable(r) else r
        self.A.demander_station = dire

    def garde(self): self.assertEqual((K.questions, lire(self.f)), ([], FILM))

    def test_par_defaut_jamais_de_question(self): self.assertEqual(self.A.demander_station('source-existe', 'uuid:' + UA, NOM), 'non'); self.Q.demander(self.f); self.garde()

    def test_station_qui_ne_dit_pas_oui(self):
        def panne(): raise OSError
        for r in ('non', '', None, 'OUI', 'oui\n', True, panne): self.station(r); self.assertFalse(self.Q.demander(self.f)); self.garde()

    def test_supprimer(self):
        self.station(); self.assertTrue(self.Q.demander(self.f)); (texte, k), = K.questions; self.assertEqual(texte, 'Supprimer « Le Phare : Une Histoire ? » du disque « BOX-07 » ? La copie de la station reste.')
        self.assertEqual((k['nolabel'], k['yeslabel'], k['autoclose'], k['defaultbutton']), ('Garder', 'Supprimer', 30000, 10)); self.assertEqual([d[0] for d in self.dit], ['source-existe', 'accord-retrait', 'confirmer-retrait']); self.assertEqual(self.dit[0][1:], ('uuid:' + UA, NOM))
        self.assertEqual(self.hors_station(), {}); self.assertFalse(os.path.exists(self.p + '/Films/' + D)); e, = self.miroir()['copies'].values(); self.assertEqual(e['etat'], 'retire'); self.assertTrue(e['retrait']['station'] and e['retrait']['box']); self.assertIn('est effacé', K.ok[0])

    def test_garder(self):
        self.station(); K.reponse = False; self.assertFalse(self.Q.demander(self.f)); self.assertEqual((len(K.questions), lire(self.f)), (1, FILM)); self.assertEqual([d[0] for d in self.dit], ['source-existe'])

    def test_fermeture_seule(self): self.station(); self.Q.DELAI, K.attente = 0.6, 0.2; self.assertFalse(self.Q.demander(self.f)); self.assertEqual(lire(self.f), FILM)

    def test_accord_refuse(self): self.station('oui', 'non'); self.Q.demander(self.f); self.assertEqual(lire(self.f), FILM); self.assertIn('pas donné son accord', K.ok[0]); self.assertEqual([e['etat'] for e in self.miroir()['copies'].values()], ['verifie'])

    def test_enfant(self):
        self.station()
        for k in ({'profil': 'Enfants'}, {'enfant': '1'}): K.__dict__.update(k); self.Q.demander(self.f); self.garde(); K.__dict__.update(profil='home', enfant='')
        self.assertEqual(self.dit, []); K.apres = lambda: K.__dict__.update(enfant='1'); self.Q.demander(self.f); self.assertEqual(lire(self.f), FILM)

    def test_video_personnelle(self):
        self.station(); p = self.p + '/Films/Perso (2001)/Perso (2001).mkv'; ecrire(p, FILM); q = self.p + '/Films/%s/ajout.mkv' % D; ecrire(q, FILM)
        for f in (p, q, self.p + '/a.mkv', self.p + '/../BOX-07/' + NOM, 'smb://station/x.mkv', '/storage/x.mkv', '', self.m.media + '/BOX-07/Films/\udcff/x.mkv'): self.assertFalse(self.Q.demander(f))
        self.assertEqual((K.questions, self.dit), ([], [])); self.assertEqual(lire(p), FILM)

    def test_fichier_qui_n_est_plus_la_copie(self):
        self.station(); ecrire(self.f, FILM + b'x'); self.Q.demander(self.f); self.assertEqual(K.questions, []); ecrire(self.f, FILM)
        d = self.miroir(); e, = d['copies'].values(); e['etat'] = 'retrait_en_cours'; ecrire(self.p + '/.station/registre.json', json.dumps(d)); self.Q.demander(self.f); self.garde()

    def test_autre_disque(self):
        self.station(); q = self.m.disque('BOX-08', UB, 'sdc1'); os.rmdir(q); shutil.copytree(self.p, q); self.Q.demander(q + '/' + NOM); self.garde()       # miroir recopié avec le contenu : l'UUID n'est pas le bon

    def test_nuit(self): self.station(); self.A.NUIT = ('00:00', '24:00'); self.Q.demander(self.f); self.garde()
    def test_plage_de_nuit(self): self.A.NUIT = ('02:30', '04:45'); self.assertEqual([bool(self.A.candidate(self.f, True, False, h)[0]) for h in ('02:29', '02:30', '04:44', '04:45')], [True, False, False, True])

    def test_change_pendant_la_question(self): self.station(); K.apres = lambda: ecrire(self.f, FILM + b'x'); self.Q.demander(self.f); self.assertTrue(os.path.exists(self.f)); self.assertIn('Rien n\'est effacé', K.ok[0])
    def test_autre_copie_pendant_la_question(self):
        """Même nom, même taille, autre contenu : ce n'est plus la copie dont on a parlé."""
        def autre(): d = self.miroir(); next(iter(d['copies'].values()))['sha256'] = '0' * 64; ecrire(self.p + '/.station/registre.json', json.dumps(d))
        self.station(); K.apres = autre; self.Q.demander(self.f); self.assertEqual(lire(self.f), FILM); self.assertIn('a changé', K.ok[0])

    def test_lecture_relancee(self): self.station(); K.apres = lambda: K.joueurs.append({'playerid': 1}); self.Q.demander(self.f); self.assertEqual(lire(self.f), FILM)
    def test_sans_receveur(self): self.station(); self.A._module[0] = None; self.A.RECEVEUR = self.m.t + '/absent.py'; self.Q.demander(self.f); self.garde()

    def test_fin_reelle(self):
        self.station(); K.reponse = False
        for vu, fin, attendu in ((100, 'onPlayBackEnded', 1), (50, 'onPlayBackEnded', 0), (95, 'onPlayBackStopped', 0), (95, 'onPlayBackError', 0)):
            K.questions.clear(); s = self.Q.Suivi(); K.__dict__.update(joue=True, fichier=self.f, position=vu, total=100); s.onAVStarted(); s.pas(); K.joue = False; getattr(s, fin)(); s.pas(); s.pas(); self.assertEqual(len(K.questions), attendu, (vu, fin))
        s = self.Q.Suivi(); K.questions.clear(); K.joue = True; K.position = 99; s.onAVStarted(); s.pas(); s.onPlayBackEnded(); K.fichier = 'smb://x'; s.onAVStarted(); K.joue = False; s.pas(); self.assertEqual(K.questions, [], 'une autre vidéo a démarré')

    def test_autre_edition_garde_l_affiche(self):
        self.recu(FILM + b'2', id_=ID2); e = 'Films/%s/%s {edition-IMAX}.mkv' % (D, B); self.bien(*self.cmd_ranger(e, FILM + b'2', ID2, [ANNEXES[1]])); self.station(); self.Q.demander(self.f); self.assertEqual(set(self.hors_station()), {e, 'Films/%s/poster.jpg' % D, 'Films/%s/.nomedia' % D})

    def test_ajout_du_proprietaire_garde(self): self.station(); n = 'Films/%s/%s.nfo' % (D, B); ecrire(self.p + '/' + n, 'réécrit'); ecrire(self.p + '/Films/%s/notes.txt' % D, 'à lui'); self.Q.demander(self.f); self.assertEqual(set(self.hors_station()), {n, 'Films/%s/notes.txt' % D, 'Films/%s/.nomedia' % D})

    def test_annexe_retouchee_meme_taille(self): self.station(); n = 'Films/%s/%s.nfo' % (D, B); ecrire(self.p + '/' + n, 'X' * len(NFO)); self.Q.demander(self.f); self.assertIn(n, self.hors_station())

    def test_coupure_pendant_l_effacement(self):
        depart = self.m.t + '/depart'; shutil.copytree(self.p, depart); i = self.m.media
        for retire in (False, True):
            for n in range(1, 60):
                R = self.m.module(); c = R.copie_lue(self.f); self.assertTrue(c)
                try:
                    with couper(R, n, (lambda: self.m.arracher('BOX-07')) if retire else None) as x: R.effacer_copie(c); fini = not x.fait
                except (Coupure, R.Refus): fini = False
                if not self.m.disques['BOX-07']['la']: self.assertEqual(os.listdir(self.p), []); self.m.brancher('BOX-07')
                e, = self.miroir()['copies'].values(); la = os.path.exists(self.f)
                self.assertTrue(la or e['etat'] != 'verifie', 'effacé alors que le miroir ne disait rien (%d)' % n); self.assertFalse(la and e['etat'] == 'retire', n)
                shutil.rmtree(self.p); shutil.copytree(depart, self.p)
                if fini: break
            else: self.fail('jamais fini')
            self.assertGreater(n, 8)

    # ---- miroir remis d'accord après une coupure en plein effacement
    def tel_quel(self): return lire(self.p + '/.station/registre.json')
    def en_retrait(self, **k):
        d = self.miroir(); e, = d['copies'].values(); e.update(etat='retrait_en_cours', retrait={'station': '2026-01-02T03:04:05Z', 'box': None}, **k); ecrire(self.p + '/.station/registre.json', json.dumps(d)); return e

    def test_accord_apres_coupure_a_chaque_etape(self):
        """Effacement coupé à chaque opération, puis remise d'accord, elle-même coupée à chaque opération : le miroir finit toujours par dire ce qui est sur le disque."""
        depart = self.m.t + '/depart'; shutil.copytree(self.p, depart); vus = set()
        for n in range(1, 60):
            R = self.m.module(); c = R.copie_lue(self.f); x = couper(R, n)
            with contextlib.suppress(Coupure), x: R.effacer_copie(c)
            coupe = self.m.t + '/coupe'; shutil.copytree(self.p, coupe)
            for k in range(1, 60):
                R = self.m.module(); y = couper(R, k)
                with contextlib.suppress(Coupure), y: R.accorder_tous()
                R = self.m.module(); R.accorder_tous(); e, = self.miroir()['copies'].values(); la = os.path.exists(self.f)
                self.assertEqual(e['etat'], 'verifie' if la else 'retire', (n, k)); vus.add((e['etat'], x.fait))
                if la: self.assertEqual((e['retrait'], lire(self.f)), ({'station': None, 'box': None}, FILM)); self.assertTrue(R.copie_lue(self.f))
                else: self.assertEqual((self.hors_station(), os.path.exists(self.p + '/Films/' + D)), ({}, False), (n, k)); self.assertTrue(e['retrait']['station'] and e['retrait']['box'])
                shutil.rmtree(self.p); shutil.copytree(coupe, self.p)
                if not y.fait: break
            else: self.fail('jamais fini')
            shutil.rmtree(coupe); shutil.rmtree(self.p); shutil.copytree(depart, self.p)
            if not x.fait: break
        else: self.fail('jamais fini')
        self.assertLessEqual({('verifie', True), ('retire', True)}, vus)

    def test_accord_disque_absent_ou_retire_en_route(self):
        self.en_retrait(); os.unlink(self.f); av = self.m.arbre(self.p); self.m.arracher('BOX-07'); self.assertEqual(self.R.accorder_tous(), {}); self.m.brancher('BOX-07'); self.assertEqual(self.m.arbre(self.p), av)
        R = self.m.module(); vrai = R.Volume.trouver       # retiré juste avant de chercher le fichier : « absent » ne veut rien dire
        def part(v, d, n):
            if n == V and self.m.disques['BOX-07']['la']: self.m.arracher('BOX-07'); return ''
            return vrai(v, d, n)
        with mock.patch.object(R.Volume, 'trouver', part): self.assertEqual(R.accorder_tous(), {})
        self.m.brancher('BOX-07'); self.assertEqual(self.m.arbre(self.p), av); self.assertEqual(list(self.R.accorder_tous().values()), ['retire'])

    def test_accord_dans_le_doute_rien(self):
        self.en_retrait(); av = self.tel_quel(); ecrire(self.f, FILM + b'x'); self.assertEqual((self.R.accorder_tous(), self.tel_quel()), ({}, av)); ecrire(self.f, FILM)      # autre taille
        os.rename(self.p + '/Films', self.p + '/ailleurs'); os.symlink(self.p + '/ailleurs', self.p + '/Films'); self.assertEqual((self.R.accorder_tous(), self.tel_quel()), ({}, av)); os.unlink(self.p + '/Films'); os.rename(self.p + '/ailleurs', self.p + '/Films')
        ecrire(self.p + '/films/x', 'y'); self.assertEqual((self.R.accorder_tous(), self.tel_quel()), ({}, av)); shutil.rmtree(self.p + '/films')      # deux « Films » à la casse près
        self.m.disques['BOX-07']['ro'] = True; self.m.montages(); self.assertEqual((self.R.accorder_tous(), self.tel_quel()), ({}, av)); self.m.disques['BOX-07']['ro'] = False; self.m.montages()
        d = json.loads(av); e, = d['copies'].values(); autre = dict(e, disque='uuid:' + UB); autre['id'] = self.R.id_copie(autre['disque'], autre['chemin']); o = json.dumps({'version': 1, 'copies': {autre['id']: autre}}).encode(); ecrire(self.p + '/.station/registre.json', o)
        self.assertEqual((self.R.accorder_tous(), self.tel_quel()), ({}, o)); ecrire(self.p + '/.station/registre.json', b'{'); self.assertEqual((self.R.accorder_tous(), self.tel_quel()), ({}, b'{'))

    def test_accord_ne_touche_pas_au_reste(self):
        """Vidéo absente, mais « verifie » au miroir (effacée à la main) : ce n'est pas un retrait. Et un disque sans retrait à finir n'est jamais écrit."""
        os.unlink(self.f); av = self.m.arbre(self.p)
        with couper(self.R, 1), self.R.Volume(UA) as v: self.assertEqual((self.R.accorder_tous(), self.R.accorder(v)), ({}, {}))
        self.assertEqual(self.m.arbre(self.p), av)

    def test_accord_garde_ce_que_le_proprietaire_a_ajoute(self):
        self.en_retrait(); os.unlink(self.f); ecrire(self.p + '/Films/%s/notes.txt' % D, 'à lui'); self.R.accorder_tous(); self.assertIn('Films/%s/notes.txt' % D, self.hors_station()); self.assertEqual([e['etat'] for e in self.miroir()['copies'].values()], ['retire'])

    def test_accord_au_debut_des_verbes(self):
        for cmd in (self.preparer(id_=ID2), ('nettoyer', '--uuid', UA, '--id', ID2)):
            self.en_retrait(); self.bien(*cmd); self.assertEqual([e['etat'] for e in self.miroir()['copies'].values()], ['verifie'], cmd[0])
        self.en_retrait(); av = self.tel_quel(); self.bien(*self.preparer(id_=ID2), '--simuler'); self.go('inventaire'); self.assertEqual(self.tel_quel(), av)      # ne lisent que
        self.recu(FILM + b'2', id_=ID2); os.unlink(self.f); self.en_retrait(); self.bien(*self.cmd_ranger(o=FILM + b'2', id_=ID2)); self.assertEqual([(e['etat'], e['taille']) for e in self.miroir()['copies'].values()], [('verifie', len(FILM) + 1)])      # même nom, après un retrait coupé
        ecrire(self.p + '/.station/registre.json', b'{'); self.bien('nettoyer', '--uuid', UA, '--id', ID)      # registre illisible : « nettoyer » marche comme avant

    def test_accord_attend_la_fin_d_une_lecture_ou_d_une_copie(self):
        self.en_retrait(); av = self.tel_quel()
        with mock.patch.object(self.R, 'kodi_lit', lambda: True): self.assertFalse(self.A.accorder())
        with self.R.marqueur('recevoir', UB, ID2): self.assertFalse(self.A.accorder())
        self.assertEqual(self.tel_quel(), av); self.assertTrue(self.A.accorder()); self.assertEqual([e['etat'] for e in self.miroir()['copies'].values()], ['verifie'])
        self.A._module[0] = None; self.A.RECEVEUR = '/absent'; self.assertTrue(self.A.accorder())

    def test_ejection_refusee_pendant_une_copie(self):
        import commun as C
        self.assertEqual(C.garde(), '')
        with self.R.marqueur('recevoir', UA, ID): self.assertEqual(C.garde(), 'copie'); self.assertFalse(self.Q.demander(self.f))
        self.assertEqual(C.garde(), ''); ecrire(self.A.EN_COURS, '{}'); self.assertEqual(C.garde(), '', 'marqueur orphelin'); self.A._module[0] = None; self.A.RECEVEUR = '/absent'; self.assertEqual(C.garde(), 'copie', 'dans le doute'); self.assertIn('"copie":', lire(ADDON + '/main.py').decode())


class Pose(unittest.TestCase):
    """poser-receveur.sh sur une fausse box locale."""
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='pose-receveur-'); self.addCleanup(shutil.rmtree, self.t, True); self.d = self.t + '/storage/.config'; os.makedirs(self.d + '/usb-bibliotheque'); shutil.copy(USB + '/usb-bibliotheque.py', self.d + '/usb-bibliotheque'); shutil.copy(USB + '/etiquette.py', self.d + '/usb-bibliotheque'); self.f = self.d + '/disque-box/receveur.py'
    def go(self, mode):
        r = subprocess.run(['bash', AM6B + '/disque-box/poser-receveur.sh', mode], capture_output=True, text=True, env=dict(os.environ, DBR_BANC=self.t, DBR_PILE=self.t)); return r.returncode, r.stdout + r.stderr
    def test_pose_et_retour(self):
        c, s = self.go('--simuler'); self.assertEqual((c, os.path.exists(self.d + '/disque-box')), (0, False), s); self.assertEqual(self.go('--verifier')[0], 1); c, s = self.go('--appliquer'); self.assertEqual((c, lire(self.f)), (0, lire(RECEVEUR)), s); self.assertEqual(self.go('--verifier')[0], 0)
        ecrire(self.f, 'ancienne version\n'); self.assertEqual(self.go('--appliquer')[0], 0); c, s = self.go('--retour'); self.assertEqual((c, lire(self.f)), (0, b'ancienne version\n'), s); self.assertEqual(self.go('--retour')[0], 0); self.assertFalse(os.path.exists(self.f)); self.assertFalse(os.path.exists(self.t + '/KODI-VERROU'))
    def test_kit_exige(self):
        for t in ('x = 1\n', 'PROTECTION_NOMS = 1\n'): ecrire(self.d + '/usb-bibliotheque/usb-bibliotheque.py', t); c, s = self.go('--appliquer'); self.assertEqual((c, os.path.exists(self.f)), (1, False), s); self.assertIn('trop ancien', s)
    def test_copie_en_cours(self):
        self.go('--appliquer'); ecrire(self.f, 'autre version\n'); r = self.t + '/run/disque-box'; ecrire(r + '/en-cours', '{}')
        import fcntl
        with open(r + '/verrou', 'w') as f: fcntl.flock(f, fcntl.LOCK_EX); self.assertEqual([self.go(m)[0] for m in ('--appliquer', '--retour')], [1, 1])
        self.assertTrue(os.path.exists(self.f)); self.assertEqual(self.go('--appliquer')[0], 0)


# ------------------------------------------------------------------ protections retirées une par une : (fichier, texte, remplacement, essais qui doivent le voir)
R_, A_, Q_, C_ = 'disque-box/receveur.py', 'plugin.video.mes.disques/apres_lecture.py', 'plugin.video.mes.disques/question_effacer.py', 'plugin.video.mes.disques/commun.py'
MUTATIONS = [
    (R_, "        if type(p) is not int or p < 1:                  #", "        if False:  #", 'Disque.test_service_qui_ignore_les_copies'),
    (R_, "            if t is None:\n", "            if t is None and d is not None:\n", 'ApresLecture.test_accord_apres_coupure_a_chaque_etape'), (R_, "            elif t == e['taille']:\n", "            elif t:\n", 'ApresLecture.test_accord_dans_le_doute_rien'), (R_, "            v.verifier()                                 # « absent »", "            pass  # « absent »", 'ApresLecture.test_accord_disque_absent_ou_retire_en_route'),
    (R_, "if e['etat'] != 'retrait_en_cours' or e['disque']", "if e['disque']", 'ApresLecture.test_accord_ne_touche_pas_au_reste'), (R_, "e['etat'] != 'retrait_en_cours' or e['disque'].lower() != 'uuid:' + v.uuid.lower()", "e['etat'] != 'retrait_en_cours'", 'ApresLecture.test_accord_dans_le_doute_rien'),
    (R_, "            pas_de_lecture()\n            with marqueur('accorder'", "            with marqueur('accorder'", 'ApresLecture.test_accord_attend_la_fin_d_une_lecture_ou_d_une_copie'), (R_, "    if refus:\n        raise refus\n", "", 'ApresLecture.test_accord_attend_la_fin_d_une_lecture_ou_d_une_copie'),
    (R_, " and not getattr(a, 'simuler', False)", "", 'ApresLecture.test_accord_au_debut_des_verbes'), (R_, "if verbe in ('preparer', 'ranger', 'nettoyer') and", "if False and", 'ApresLecture.test_accord_au_debut_des_verbes'), (R_, "                e['etat'], e['retrait'] = 'verifie', {'station': None, 'box': None}\n", "                e['etat'] = 'verifie'\n", 'ApresLecture.test_accord_apres_coupure_a_chaque_etape'),
    (R_, "                except Refus:                            # registre illisible", "                except KeyError:  # registre illisible", 'ApresLecture.test_accord_au_debut_des_verbes'),
    (R_, "m[4].lower() == uuid.lower()", "True", 'Disque.test_uuid_jamais_le_nom'), (R_, "        if len(L) > 1:\n            raise Refus('disque-double'", "        if False:\n            raise Refus('disque-double'", 'Disque.test_deux_disques_du_meme_uuid'),
    (R_, "if type(p) is not int or p < 1:\n            raise Refus('kit-ancien', 'le service des disques de la box est trop", "if False:\n            raise Refus('kit-ancien', 'le service des disques de la box est trop", 'Disque.test_kit_trop_ancien_ou_absent'), (R_, "        if s != 'connu':", "        if False:", 'Disque.test_statuts'), (R_, "        if f.get('copies') is not True:", "        if not f.get('copies'):", 'Disque.test_copies_autorisees'),
    (R_, "        if r is None or '' in r or self.autres_dossiers():", "        if '' in (r or ()) or self.autres_dossiers():", 'Disque.test_source_racine'), (R_, "        if r is None or '' in r or self.autres_dossiers():", "        if r is None or self.autres_dossiers():", 'Disque.test_source_racine'),
    (R_, " or self.autres_dossiers():", ":", 'Disque.test_autre_dossier_de_films'), (R_, "(nom, f.get('label'), f.get('nom'))", "(nom,)", 'Disque.test_source_racine_sous_l_ancien_nom'), (R_, "        if self.ro:\n            raise", "        if False:\n            raise", 'Disque.test_lecture_seule'),
    (R_, "        if U.renommage_interrompu(self.uuid, self.nom):", "        if False:", 'Disque.test_renommage_interrompu'), (R_, "self.fs == 'vfat' and taille > FAT_MAX", "False", 'Disque.test_fat32'), (R_, "MARGE = 20 * 10 ** 9", "MARGE = 0", 'Disque.test_vingt_go Disque.test_vingt_go_relus'),
    (R_, "    v.place(taille - offset, (avant or 0) - offset)\n", "", 'Disque.test_vingt_go_relus'), (R_, "                    v.place(taille - pos)\n", "", 'Disque.test_place_prise_pendant_le_flux'), (R_, "    v.place(sum(x['taille'] for x in a_poser if x['contenu'] is not None))\n", "", 'Disque.test_vingt_go_relus'),
    (R_, " or d in fixes", "", 'Disque.test_jamais_storage_ni_un_disque_interne'), (R_, " or not re.search(r'/usb\\d+/', d)", "", 'Disque.test_jamais_storage_ni_un_disque_interne'), (R_, "len(fixes) < 2 or not all(fixes)", "False", 'Disque.test_demarrage_non_identifie'),
    (R_, " or os.path.realpath(p) != os.path.realpath(E.MEDIA) + '/' + os.path.basename(p)", "", 'Disque.test_point_de_montage_qui_est_un_lien'), (R_, "[m[0] for m in M if m[1] == dev] != [p] or ", "", 'Disque.test_monte_deux_fois'),
    (R_, "        if not bon:\n            raise Panne('disque-retire'", "        if False:\n            raise Panne('disque-retire'", 'Recevoir.test_disque_retire_en_route Coupures.test_disque_retire_a_chaque_etape_de_ranger'), (R_, " and E.identite(self.dev)[1] == self.uuid", "", 'Recevoir.test_autre_disque_au_meme_endroit'),
    (R_, "        v.verifier()\n        os.fsync(fd)\n", "        os.fsync(fd)\n", 'Recevoir.test_disque_retire_en_route'), (R_, "os.O_DIRECTORY | os.O_NOFOLLOW", "os.O_DIRECTORY", 'Malveillant.test_liens_sur_le_disque'), (R_, "FICHIER = os.O_NOFOLLOW | os.O_CLOEXEC", "FICHIER = os.O_CLOEXEC", 'Recevoir.test_provisoire_qui_est_un_lien'), (R_, "    if not stat.S_ISREG(s.st_mode):", "    if False:", 'Recevoir.test_part_est_un_dossier'),
    (R_, "        if os.fstat(fd).st_dev != self.marque[0]:", "        if False:", 'Malveillant.test_autre_volume_dans_le_disque'), (R_, " and c[-1] not in ' .'", "", 'Malveillant.test_noms'), (R_, "len(p) != 3 or p[0] != 'Films' or ", "", 'Malveillant.test_noms'), (R_, "if q[:2] != parts[:2] or ", "if ", 'Malveillant.test_annexes'),
    (R_, " and q[2] != base + '.nfo'", " and False", 'Malveillant.test_annexes'), (R_, "r'\\d{8}-\\d{6}-[0-9a-f]{6,8}'", "r'.*'", 'Malveillant.test_arguments'),
    (R_, "    if offset > sur:", "    if False:", 'Recevoir.test_reprise_trop_loin Recevoir.test_reprise_sans_debut'), (R_, "    return min(int(o), t) if o and o.isdigit() and t is not None else 0", "    return t or 0", 'Recevoir.test_queue_non_sure_apres_une_coupure'), (R_, "        os.ftruncate(fd, offset)\n", "", 'Recevoir.test_coupe_a_la_reprise'),
    (R_, "        ecrire_petit(a, part + '.point', b'%d' % offset)", "        pass", 'Recevoir.test_reduction_du_point'), (R_, "os.read(flux, 1):", "False:", 'Recevoir.test_flux_trop_long'), (R_, "                        motif = 'lecture'\n", "                        pass\n", 'Recevoir.test_pause_pendant_une_lecture'),
    (R_, "        effacer(a, id_ + '.somme')  ", "        pass  ", 'Chaine.test_relecture_oubliee'), (R_, "(S.get('taille'), S.get('mtime_ns')) != (s.st_size, s.st_mtime_ns)", "False", 'Chaine.test_fichier_change_apres_la_relecture'), (R_, "    if (S['taille'], S.get('sha256')) != (taille, sha):", "    if S['taille'] != taille:", 'Chaine.test_empreinte_fausse'),
    (R_, "        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)\n", "", 'Chaine.test_vraie_relecture_du_disque'), (R_, "empreinte(a, nom_part(id_, x['n'])) != (x['taille'], x['sha256'])", "False", 'Chaine.test_annexe_fausse_ou_absente'),
    (R_, "if cle(n) == cle(nom)]", "if n == nom]", 'Collisions.test_casse Collisions.test_forme_unicode'), (R_, "    if dossier is not None and os.listdir(dossier) and not", "    if False and not", 'Collisions.test_meme_dossier'), (R_, "e.get('tmdb') == fiche['tmdb'] and ", "", 'Collisions.test_autre_titre_dans_un_dossier_de_l_outil'),
    (R_, "    if pris:\n        raise nom_pris(pris)\n", "", 'Collisions.test_apparu_au_dernier_moment'), (R_, "            if taille_de(dossier, la) != x['taille'] or empreinte(dossier, la)[1] != x['sha256']:", "            if False:", 'Collisions.test_seconde_edition_autre_affiche'), (R_, "os.fsencode(d), 1) == 0", "os.fsencode(d), 0) == 0", 'Collisions.test_apparu_au_dernier_moment'),
    (R_, "    if J is not None and (J.get('nom')", "    if False and (J.get('nom')", 'Collisions.test_deja_a_un_autre_nom'), (R_, "    ecrire_petit(a, journal, ", "    (a, journal, ", 'Coupures.test_courant_coupe_a_chaque_etape_de_ranger'), (R_, "            raise Refus('deja-range'", "            Refus('deja-range'", 'Coupures.test_courant_coupe_a_chaque_etape_de_ranger'),
    (R_, "                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n", "                pass\n", 'Commande.test_marqueur'), (R_, "        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)\n        return None\n", "        raise BlockingIOError\n", 'Commande.test_tue_net'), (R_, "signal.signal(s, arreter)", "pass", 'Commande.test_liaison_coupee'),
    (R_, "    if kodi_lit():\n        raise", "    if False:\n        raise", 'Disque.test_lecture_en_cours'), (R_, "    if vu:\n        raise", "    if False:\n        raise", 'Inventaire.test_registre_illisible'), (R_, "        if not bon:\n            raise Refus('miroir-illisible'", "        if False:\n            raise Refus('miroir-illisible'", 'Chaine.test_miroir_abime'),
    (R_, "    if len(en_ligne(out)) > INVENTAIRE_MAX:", "    if False:", 'Inventaire.test_trop_gros_refuse'), (R_, "'][:len(d['fichiers']) // 2], False", "'][:len(d['fichiers']) // 2], True", 'Inventaire.test_trop_gros_reduit'), (R_, "            if cle(ch) in exclus:", "            if False:", 'Inventaire.test_source_racine'), (R_, "'uuid:' + vid if unique else None", "'uuid:' + vid", 'Inventaire.test_deux_volumes_du_meme_uuid'),
    (R_, "            except Panne:                                # retiré", "            except ZeroDivisionError:                                # retiré", 'Inventaire.test_retire_pendant_le_releve'), (R_, "        except (OSError, Refus):\n            bilan = False\n", "        except (OSError, Refus):\n            pass\n", 'Inventaire.test_dossier_illisible'), (R_, "                bilan = False\n                return\n", "                return\n", 'Inventaire.test_borne_du_releve'),
    (R_, "e['etat'] != 'verifie' or e['disque']", "e['disque']", 'ApresLecture.test_fichier_qui_n_est_plus_la_copie'), (R_, "if n and taille_de(d, n) == e['taille'] else None", "if n else None", 'ApresLecture.test_fichier_qui_n_est_plus_la_copie'), (R_, "        e['etat'], e['retrait'] = 'retrait_en_cours', {'station': date, 'box': None}\n        v.ecrire_miroir(M)\n", "        e['retrait'] = {'station': date, 'box': None}\n", 'ApresLecture.test_coupure_pendant_l_effacement'),
    (R_, " if cle(x['nom']) not in partages]", "]", 'ApresLecture.test_autre_edition_garde_l_affiche'), (R_, " and empreinte(d, x['nom'])[1] == x.get('sha256') and", " and", 'ApresLecture.test_annexe_retouchee_meme_taille'),
    (A_, '    return "non"\n', '    return "oui"\n', 'ApresLecture.test_par_defaut_jamais_de_question'), (A_, ' == "oui"', '', 'ApresLecture.test_station_qui_ne_dit_pas_oui'), (A_, "    if enfant is not False:", "    if False:", 'ApresLecture.test_enfant'), (A_, "    if NUIT[0] <=", "    if False and NUIT[0] <=", 'ApresLecture.test_nuit'), (A_, '    if not _oui("accord-retrait", c):', "    if False:", 'ApresLecture.test_accord_refuse'),
    (A_, '    if c and not _oui("source-existe", c):', "    if False:", 'ApresLecture.test_station_qui_ne_dit_pas_oui'), (A_, "    if not c or any(c.get(k) != copie.get(k) for k in (\"id\", \"disque\", \"chemin\", \"taille\", \"sha256\")):", "    if not c:", 'ApresLecture.test_autre_copie_pendant_la_question'), (Q_, "oui is not True or time.monotonic() - debut >= DELAI - 0.5", "oui is not True", 'ApresLecture.test_fermeture_seule'), (Q_, "defaultbutton=xbmcgui.DLG_YESNO_NO_BTN", "defaultbutton=11", 'ApresLecture.test_supprimer'),
    (Q_, " if self.vu >= FIN else", " if True else", 'ApresLecture.test_fin_reelle'), (Q_, "        self.vu, self.fini = 0.0, \"\"  ", "        self.vu = 0.0  ", 'ApresLecture.test_fin_reelle'), (Q_, "    if C.garde():\n        xbmcgui", "    if False:\n        xbmcgui", 'ApresLecture.test_lecture_relancee'), (C_, "\"copie\" if A.copie_en_cours() else \"\"", "\"\"", 'ApresLecture.test_ejection_refusee_pendant_une_copie'),
]


def mutations():
    from concurrent.futures import ThreadPoolExecutor
    def une(m):
        f, a, b, essais = m
        with tempfile.TemporaryDirectory(prefix='copie-mut-') as T:
            for d in ('disque-box', 'usb-bibliotheque', 'plugin.video.mes.disques'): shutil.copytree(AM6B + '/' + d, T + '/plan/am6b/kit/' + d, ignore=shutil.ignore_patterns('__pycache__'))
            g = T + '/plan/am6b/kit/' + f; s = lire(g).decode()
            if s.count(a) != 1: return 'TEXTE TROUVÉ %d FOIS' % s.count(a), m, ''
            ecrire(g, s.replace(a, b)); r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '-f'] + essais.split(), env=dict(os.environ, COPIE_BOX_RACINE=T), capture_output=True, text=True); v = re.search(r'^(?:FAIL|ERROR): (\S+)', r.stderr, re.M)
            return ('vue' if r.returncode and v and 'Loader' not in r.stderr else 'RATÉE'), m, v.group(1) if v else ''
    with ThreadPoolExecutor(6) as p: L = list(p.map(une, MUTATIONS))
    for i, (e, m, v) in enumerate(L, 1): print('%2d %-6s %s : %s  %s' % (i, e, os.path.basename(m[0]), ' '.join(m[1].split())[:90], v))
    n = sum(x[0] != 'vue' for x in L); print('%d mutations, %d ratée(s)' % (len(L), n)); return 1 if n else 0


if __name__ == '__main__':
    if '--mutations' in sys.argv: sys.exit(mutations())
    unittest.main(warnings='ignore')
