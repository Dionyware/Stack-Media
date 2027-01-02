#!/usr/bin/env python3
"""Essais hors Kodi de la question « disque neuf » (plan/am6b/kit/usb-bibliotheque, lumiere-20261227).
Vrais dossiers temporaires, vraie base SQLite (table path de Kodi 21), faux serveur JSON-RPC, vraie exécution de question.py avec des
modules xbmc simulés, démon réel dans un fil. Rien n'est envoyé à la box. usage : disque-neuf-test.py [-v] [nom]"""
import importlib.util, io, json, os, shutil, socket, sqlite3, subprocess, sys, tempfile, threading, time, types, unittest, contextlib
KIT = os.environ.get('DN_KIT') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'plan', 'am6b', 'kit', 'usb-bibliotheque')
KIT = os.path.abspath(KIT)
BASE_GIT = '39144f2'      # dernière version avant la question : témoin « un disque connu se comporte comme avant »
sys.dont_write_bytecode = True

XBMC = '''import json, os, time
S = os.environ["FAUX"]
def sc():
    return json.load(open(S))
class Player:
    def isPlaying(self): return bool(sc().get("lecture"))
def getInfoLabel(l): return sc().get("profil", "home") if l == "System.ProfileName" else ""
def executebuiltin(b): open(S + ".fermer", "w").write(b)
'''
XBMCGUI = '''import json, os, time
from xbmc import S, sc
class Window:
    def __init__(self, i): pass
    def getProperty(self, k): return sc().get("enfant" if k == "QuiRegarde.Enfant" else "propriete", "")
    def setProperty(self, k, v): pass
    def clearProperty(self, k): pass
def jouer(genre, titre, options, autoclose, pre):
    s = sc()
    with open(S + ".vu", "a") as f: f.write(json.dumps([genre, titre, options, pre]) + "\\n")
    rep = s["reponses"].get(genre) if genre == "liste" else s["reponses"].get(titre, s["reponses"].get("type"))
    if rep == "auto":                       # fermeture automatique : Kodi peut rendre la présélection
        time.sleep(autoclose / 1000); return pre if genre == "liste" else max(pre, 0)
    if rep == "attendre":                   # reste ouverte jusqu'à Dialog.Close
        fin = time.time() + 8
        while time.time() < fin and not os.path.exists(S + ".fermer"): time.sleep(.05)
        return pre if genre == "liste" else 0
    if rep == "retour": return None if genre == "liste" else -1
    if rep == "defaut": return pre
    return rep
class Dialog:
    def multiselect(self, h, o, autoclose=0, preselect=None, useDetails=False): return jouer("liste", h, o, autoclose, preselect)
    def select(self, h, o, autoclose=0, preselect=-1, useDetails=False): return jouer("type", h, o, autoclose, preselect)
'''


def temoin():
    """usb-bibliotheque.py d'avant, depuis git ; DN_TEMOIN : fichier déjà extrait (essais en conteneur, sans git)."""
    if os.environ.get('DN_TEMOIN'):
        return types.SimpleNamespace(returncode=0, stdout=open(os.environ['DN_TEMOIN'], encoding='utf-8').read())
    return subprocess.run(['git', '-C', KIT, 'show', BASE_GIT + ':./usb-bibliotheque.py'], capture_output=True, text=True)


class FauxKodi(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.s = socket.create_server(('127.0.0.1', 0)); self.port = self.s.getsockname()[1]
        self.lecture, self.profil, self.appels, self.vrais, self.enfant = False, 'home', [], {'Window.IsActive(home)', 'System.IdleTime(3)'}, ''

    def run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self.servir, args=(c,), daemon=True).start()

    def servir(self, c):
        while True:
            try:
                d = c.recv(65536)
            except OSError:
                return
            if not d:
                return
            q = json.loads(d); m, p = q['method'], q.get('params', {})
            if m == 'Player.GetActivePlayers': r = [{'playerid': 1}] if self.lecture else []
            elif m == 'Profiles.GetCurrentProfile': r = {'label': self.profil}
            elif m == 'XBMC.GetInfoBooleans': r = {b: b in self.vrais for b in p['booleans']}
            elif m == 'XBMC.GetInfoLabels': r = {l: self.enfant for l in p['labels']}
            else:
                r = 'OK'; self.appels.append((m, p.get('directory') or p.get('title') or ''))
            c.sendall(json.dumps({'jsonrpc': '2.0', 'id': q['id'], 'result': r}).encode())


class Arret(BaseException):
    pass


class Banc:
    """Une fausse box : /var/media, profil, base, service. disque(label, uuid, fichiers) monte ; retirer(label) démonte."""
    noms = False
    copies_libre = 1 << 62      # question des copies : jamais ici (copies-question-test.py s'en charge)
    def __init__(self, source=None, delai=None):
        self.t = tempfile.mkdtemp(prefix='disque-neuf-'); t = self.t
        self.media, self.cfg, self.profil = t + '/media', t + '/cfg', t + '/profiles/home'
        for d in (self.media, self.cfg, self.profil + '/Database', t + '/uuid', t + '/faux', t + '/hors'):
            os.makedirs(d)
        for f in ('usb-bibliotheque.py', 'disque_neuf.py', 'question.py', 'etiquette.py'):
            shutil.copy(KIT + '/' + f, self.cfg)
        if source:
            open(self.cfg + '/usb-bibliotheque.py', 'w').write(source)
        if delai:
            p = self.cfg + '/question.py'; s = open(p).read(); assert 'DELAI_S = 180' in s
            open(p, 'w').write(s.replace('DELAI_S = 180', f'DELAI_S = {delai}').replace('if delai < 5:', 'if delai < 1:'))
        open(t + '/faux/xbmc.py', 'w').write(XBMC); open(t + '/faux/xbmcgui.py', 'w').write(XBMCGUI)
        self.sc = t + '/scenario.json'; self.scenario()
        open(t + '/kodi-send', 'w').write(f'#!/bin/sh\necho "$1" >> {t}/envois\n[ -f {t}/muet ] && exit 0\na=${{1#*,}}; a=${{a%)}}\n'
                                          f'FAUX={self.sc} PYTHONPATH={t}/faux exec {sys.executable} -B {self.cfg}/question.py "$a" 2>>{t}/erreurs &\n')
        os.chmod(t + '/kodi-send', 0o755)
        c = sqlite3.connect(self.profil + '/Database/MyVideos131.db')
        c.executescript('''CREATE TABLE path ( idPath integer primary key, strPath text, strContent text, strScraper text, strHash text, scanRecursive integer, useFolderNames bool, strSettings text, noUpdate bool, exclude bool, allAudio bool, dateAdded text, idParentPath integer);
          CREATE TABLE files (idFile integer primary key, idPath integer, strFilename text, playCount integer, lastPlayed text); CREATE TABLE movie (idMovie integer primary key, idFile integer);
          CREATE TABLE episode (idEpisode integer primary key, idFile integer); CREATE TABLE tvshowlinkpath (idShow integer, idPath integer);
          insert into path (strPath,strContent,strScraper,scanRecursive,useFolderNames,strSettings,noUpdate,exclude) values ('smb://10.0.0.10/media/movies/','movies','metadata.themoviedb.org.python',2147483647,1,'F',0,0),
          ('smb://10.0.0.10/media/tv/','tvshows','metadata.tvshows.themoviedb.org.python',0,0,'S',0,0);''')
        c.commit(); c.close()
        self.kodi = FauxKodi(); self.kodi.start(); self.montages = {}; self.fil = None; self.monter()

    def scenario(self, **k):
        s = dict({'reponses': {}}, **k)
        open(self.sc + '.n', 'w').write(json.dumps(s)); os.replace(self.sc + '.n', self.sc)

    def monter(self):
        for e in os.listdir(self.t + '/uuid'):
            os.remove(self.t + '/uuid/' + e)
        with open(self.t + '/mountinfo.n', 'w') as f:
            f.write('22 1 0:21 / / rw - tmpfs tmpfs rw\n')
            for i, (l, u) in enumerate(self.montages.items()):
                dev = ('/dev/null', '/dev/zero', '/dev/full', '/dev/tty')[i]
                if u:
                    os.symlink(dev, self.t + '/uuid/' + u)
                    f.write(f'{40 + i} 22 8:{i} / {(self.media + "/" + l).replace(" ", chr(92) + "040")} rw - fuseblk {dev} rw\n')
        os.replace(self.t + '/mountinfo.n', self.t + '/mountinfo')

    def disque(self, label, uuid, fichiers=(), depuis=None):
        """Prépare le contenu à part puis le fait apparaître d'un coup, comme un montage."""
        h = self.t + '/hors/' + (uuid or label)
        if not os.path.isdir(h):
            os.makedirs(h)
            for f in fichiers:
                p = h + '/' + f
                if f.endswith('/'):
                    os.makedirs(p, exist_ok=True)
                else:
                    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w').close()
        self.montages[label] = uuid; self.monter(); os.rename(h, self.media + '/' + label)

    def retirer(self, label):
        u = self.montages.pop(label); os.rename(self.media + '/' + label, self.t + '/hors/' + (u or label)); self.monter()

    def module(self):
        env = {'USB_MEDIA': self.media, 'USB_PROFILE': self.profil, 'USB_ETAT': self.cfg + '/etat.json', 'USB_JOURNAL': self.t + '/journal'}
        os.environ.update(env); sys.modules.pop('disque_neuf', None); sys.path[:] = [p for p in sys.path if 'disque-neuf-' not in p]
        sp = importlib.util.spec_from_file_location('usbb', self.cfg + '/usb-bibliotheque.py'); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
        m.RPC = ('127.0.0.1', self.kodi.port); m.MOUNTINFO, m.PAR_UUID, m.KODI_SEND = self.t + '/mountinfo', self.t + '/uuid', self.t + '/kodi-send'
        m.SONDAGE, m.QUESTION_SONDAGE, m.QUESTION_ACCUSE = .03, .05, 3; m.RUN_COPIES, m.COPIES_LIBRE = self.t + '/run', self.copies_libre
        if self.noms: sys.modules.pop('etiquette', None); m.etiquettes().verifier = lambda *a: None      # les questions de nom peuvent se poser ; vrai contrôle et vrai renommage : disques-noms-test.py
        self.stop = False; self.tours = 0
        def dormir(x):
            self.tours += 1
            if self.stop: raise Arret
            time.sleep(min(x, .03))
        m.time = types.SimpleNamespace(**{k: getattr(time, k) for k in ('time', 'monotonic', 'strftime')}, sleep=dormir)
        m.print = lambda *a, **k: None
        self.m = m
        return m

    def demarrer(self):
        self.module()
        def go():
            try: self.m.demon()
            except Arret: pass
        self.fil = threading.Thread(target=go, daemon=True); self.fil.start()

    def arreter(self):
        if self.fil:
            self.stop = True; self.fil.join(10); assert not self.fil.is_alive(); self.fil = None

    def tourner(self, n=25):
        d = self.tours
        fin = time.time() + 20
        while self.tours < d + n and time.time() < fin: time.sleep(.01)

    def attendre(self, texte, n=1, s=15):
        fin = time.time() + s
        while time.time() < fin:
            if self.journal().count(texte) >= n: return self.tourner(4)
            time.sleep(.02)
        raise AssertionError(f'« {texte} » x{n} absent du journal :\n{self.journal()}\n{self.lire("erreurs")}')

    def lire(self, f):
        try: return open(self.t + '/' + f, encoding='utf-8').read()
        except OSError: return ''
    def journal(self): return self.lire('journal')
    def fenetres(self): return [json.loads(l) for l in self.lire('scenario.json.vu').splitlines()]
    def envois(self): return len(self.lire('envois').splitlines())
    def volumes(self): return json.load(open(self.cfg + '/disques.json'))['volumes']
    def chemins(self):
        c = sqlite3.connect(self.profil + '/Database/MyVideos131.db')
        r = {p[len(self.media) + 1:]: (g, n) if not x else 'exclu' for p, g, n, x in c.execute('select strPath,strContent,useFolderNames,exclude from path') if p.startswith(self.media)}
        c.close(); return r
    def scans(self): return [d[len(self.media) + 1:] for m, d in self.kodi.appels if m == 'VideoLibrary.Scan']
    def fin(self):
        self.arreter(); self.kodi.s.close(); shutil.rmtree(self.t, ignore_errors=True)


def ep(d, titre, n, s=1): return [f'{d}/{titre}.S{s:02}E{i:02}.1080p.mkv' for i in range(1, n + 1)]
def absolu(d, titre, a, b): return [f'{d}/[Groupe] {titre} - {i:03} [1080p].mkv' for i in range(a, b + 1)]
FILMS_CHIFFRES = ['300 (2006)', '1917 (2019)', '2001 A Space Odyssey (1968)', '12 Hommes en colère', '21 Grammes', '8 Mile', "Ocean's 11 (2001)", "Ocean's 12 (2004)",
                  "Ocean's 13 (2007)", 'Apollo 13', 'Blade Runner 2049', 'Se7en', 'S1m0ne', 'WALL-E 2008', 'Rocky 2 (1979)', 'Rocky 3 (1982)', 'Rocky 4 (1985)', 'Été 85',
                  'District 9', '1x1 Le film 1920x1080', 'Fahrenheit 451', 'Ali.2001.1080p.x264.DTS.5.1', '10 Cloverfield Lane', 'Les 400 Coups']
VRAC = ['Vrac/Heat (1995).mkv', 'Vrac/Alien (1979).mkv'] + ep('Vrac', 'Suits', 2)


class Analyse(unittest.TestCase):
    """Verdicts de disque_neuf.py sur de vrais dossiers."""
    def setUp(self):
        self.b = Banc(); self.b.module(); sys.path.insert(0, self.b.cfg)
        import disque_neuf
        self.dn = disque_neuf; self.addCleanup(self.b.fin)

    def un(self, fichiers):
        n = 'D%d' % len(self.b.montages); self.b.disque(n, 'u' + n, fichiers)
        return {c['rel']: c for c in self.dn.analyser(self.b.media + '/' + n)}

    def test_films_avec_chiffres(self):
        for f in (lambda t: f'Ciné/{t}.mkv', lambda t: f'Ciné/{t}/{t}.mkv'):
            c = self.un([f(t) for t in FILMS_CHIFFRES])['Ciné']
            self.assertEqual((c['n'], c['contenu'], c['sur'], c['perso']), (len(FILMS_CHIFFRES), 'movies', True, False))

    def test_absolu_est_douteux_et_probable(self):
        for d in ('One Piece', 'op - 1086-1155'):
            c = self.un(absolu(d, 'One Piece', 1086, 1110))[d]
            self.assertEqual((c['contenu'], c['sur'], c['probable'], c['une_serie']), ('tvshows', False, 'tvshows', 1))
        c = self.un([f'Naruto/{i:03}.mkv' for i in range(1, 30)])['Naruto']
        self.assertEqual((c['sur'], c['probable']), (False, 'tvshows'))

    def test_saga_sans_annee_douteuse(self):
        c = self.un([f'HP/Harry Potter {i}.mkv' for i in range(1, 8)])['HP']
        self.assertFalse(c['sur']); self.assertEqual(c['probable'], '')

    def test_series_sures_et_forme(self):
        r = self.un(ep('Dark/Saison 1', 'Dark', 6) + ep('Mes séries/Suits/Season 01', 'Suits', 6) + ep('Lost', 'Lost', 6) + [f'Friends/1x{i:02}.avi' for i in range(1, 9)])
        self.assertEqual({k: (c['contenu'], c['sur'], c['une_serie']) for k, c in r.items()},
                         {'Dark': ('tvshows', True, 1), 'Mes séries': ('tvshows', True, 0), 'Lost': ('tvshows', True, 1), 'Friends': ('tvshows', True, 1)})

    def test_personnels(self):
        oui = ['Archives', 'Mes photos', 'DCIM', 'Sauvegarde PC 2019', 'Vacances Corse 2019', 'PERSO', 'Mes documents', 'Vidéos personnelles', 'Téléchargements', '2019 Photos', 'Archives films']
        non = ['Films famille', 'Cinéma', 'Animés', 'Personne', 'Photographe (Le)', 'Documentaires', 'Le Bureau des légendes', 'Camerounais']
        self.assertEqual([x for x in oui if not self.dn.nom_perso(x)], [])
        self.assertEqual([x for x in non if self.dn.nom_perso(x)], ['Le Bureau des légendes'])      # rattrapé par le contenu, ci-dessous
        r = self.un(ep('Le Bureau des légendes', 'Le.Bureau.des.legendes', 3) + ["Jeux d'enfants (2003)/Jeux.d.enfants.2003.mkv", 'Mariage/film.mkv'] + [f'Soirée/VID_2023010{i}_120000.mp4' for i in range(1, 6)])
        self.assertEqual({k: c['perso'] for k, c in r.items()}, {'Le Bureau des légendes': False, "Jeux d'enfants (2003)": False, 'Mariage': True, 'Soirée': True})

    def test_vides_accents_systeme_bluray(self):
        r = self.un(['Vide/', 'Photos/a.jpg', 'Été à la mer/Été (2016).mkv', 'Alien/BDMV/STREAM/00001.m2ts', 'Alien/BDMV/STREAM/00002.m2ts', '$RECYCLE.BIN/x.mkv', 'System Volume Information/y.mkv',
                     'Code/index.ts', 'Bonus/z.mkv', 'Heat/Heat.mkv', 'Heat/Heat-trailer.mkv', 'Heat/._Heat.mkv', 'E\u0301te\u0301/A.mkv'])
        self.assertEqual({k: c['n'] for k, c in r.items()}, {'Été à la mer': 1, 'Alien': 1, 'Heat': 1, 'E\u0301te\u0301': 1})

    def test_nom_illisible_ignore(self):
        self.b.disque('O', 'uO', ['Films x/A.mkv']); os.makedirs(os.fsencode(self.b.media + '/O/') + b'caf\xe9'); open(os.fsencode(self.b.media + '/O/') + b'caf\xe9/a.mkv', 'w').close()
        self.assertEqual([c['rel'] for c in self.dn.analyser(self.b.media + '/O')], ['Films x'])

    def test_temps_depasse_est_douteux(self):
        self.b.disque('T', 'uT', ep('S', 'Lost', 20))
        c = self.dn.analyser(self.b.media + '/T', budget=-1)
        self.assertTrue(c and c[0]['incomplet'] and not c[0]['sur'])

    def test_retire_pendant_analyse(self):
        self.b.disque('R', 'uR', ep('S', 'Lost', 5) + ep('T', 'Suits', 5)); vrai = self.dn.parcourir
        for remplace in (False, True):
            def couper(*a):
                vrai(*a)
                if 'R' in self.b.montages:
                    self.b.retirer('R')
                    if remplace: os.makedirs(self.b.media + '/R')       # point de montage resté, vide
            self.dn.parcourir = couper
            with self.assertRaises(self.dn.DisqueParti): self.dn.analyser(self.b.media + '/R')
            self.dn.parcourir = vrai
            if remplace: os.rmdir(self.b.media + '/R')
            self.b.disque('R', 'uR')

    def test_un_dossier_par_film_reuni(self):
        self.b.disque('G', 'uG', [f'Titre {chr(65 + i % 26)}{chr(65 + i // 26)} (20{i % 20:02})/film.mkv' for i in range(300)] + absolu('Naruto', 'Naruto', 1, 40) + ['Archives/x.mkv'])
        q, l = self.dn.decider(self.dn.analyser(self.b.media + '/G'), False, 'movies'); c, li = self.dn.lignes(l)
        self.assertEqual((q, [(x['rel'], x['n'], x['sur']) for x in c]), ('question', [('', 300, True), ('Naruto', 40, False), ('Archives', 1, True)]))
        s, ex = self.dn.sources_choisies(c, {0: 'movies', 1: 'tvshows'})
        self.assertEqual(([(x['rel'], x['contenu'], x['noms']) for x in s], ex), ([('', 'movies', 1), ('Naruto', 'tvshows', 1)], ['Archives']))


class Service(unittest.TestCase):
    """Le démon entier, avec la vraie question.py."""
    def banc(self, **k):
        b = Banc(**k); self.addCleanup(b.fin); return b

    def test_disque_connu_identique_a_avant(self):
        r = temoin()
        if r.returncode: self.skipTest('version témoin absente de ce dépôt')
        arbres = [VRAC + ['Photos/a.mkv'], ep('Vrac', 'Lost', 5) + ['found.000/x'], ['Films/A.mkv', 'Séries/B/S01E01.mkv', 'Divers/x.mkv'], ['a.txt'], absolu('op', 'One Piece', 1, 9)]
        for a in arbres:
            vus = []
            for src in (r.stdout, None):
                b = self.banc(source=src)
                json.dump({'Nouveau nom': {'sources': ['x'], 'contenus': ['movies'], 'vu': 'x'}}, open(b.cfg + '/etat.json', 'w'))
                b.disque('Nouveau nom', 'AAAA', a); b.demarrer(); b.attendre('scan terminé'); b.retirer('Nouveau nom'); b.attendre('disque retiré'); b.disque('Nouveau nom', 'AAAA'); b.attendre('scan terminé', 2); b.arreter()
                e = json.load(open(b.cfg + '/etat.json')); [x.pop(k) for x in e.values() for k in ('vu', 'dernier_scan')]
                j = [l[20:].replace(b.t, '') for l in b.journal().splitlines()]
                vus.append(json.dumps([sorted(b.chemins().items()), open(b.profil + '/sources.xml').read(), e, b.kodi.appels, j, b.envois()]).replace(b.t, ''))
            self.assertEqual(vus[0], vus[1])

    def test_disque_neuf_evident_sans_question(self):
        b = self.banc(); b.disque('BB', 'B1', ['Films/A.mkv', 'Séries/B/B.S01E01.mkv', 'Photos/p.mp4']); b.disque('CC', 'C1', [f'{t} (2001)/{t}.mkv' for t in 'ABCD'])
        b.demarrer(); b.attendre('scan terminé', 2); b.tourner()
        self.assertEqual(b.chemins(), {'BB/Films/': ('movies', 1), 'BB/Séries/': ('tvshows', 0), 'CC/': ('movies', 1)})
        self.assertEqual((b.envois(), {k: v['statut'] for k, v in b.volumes().items()}), (0, {'B1': 'connu', 'C1': 'connu'}))

    def test_films_et_series_surs_a_part(self):
        b = self.banc(); b.disque('M', 'M1', [f'Mes films/{t} (2001).mkv' for t in 'ABCD'] + ep('Mes séries/Lost/Saison 1', 'Lost', 5)); b.demarrer(); b.attendre('scan terminé')
        self.assertEqual((b.chemins(), b.envois()), ({'M/Mes films/': ('movies', 0), 'M/Mes séries/': ('tvshows', 0)}, 0))

    def test_question_choix_garde_et_rebranchement(self):
        b = self.banc(); b.noms = True; b.scenario(reponses={'liste': 'defaut', 'type': 1})
        b.disque('Été 1', 'E1', VRAC + ['Archives/vieux.mkv', 'Photos/IMG_1.mov'] + [f'Mes films/{t} (2001).mkv' for t in 'ABCD'])
        avant = sorted((r, tuple(d), tuple(f), os.stat(r).st_mtime_ns) for r, d, f in os.walk(b.media + '/Été 1'))
        b.demarrer(); b.attendre('scan terminé')
        l, t = b.fenetres()
        self.assertEqual((l[1], l[3]), ('Disque « Été 1 » : que faut-il ajouter ?', [0, 1]))
        self.assertEqual([x.split('  ')[0] for x in l[2]], ['Mes films', 'Vrac', 'Archives', 'Photos'])
        self.assertEqual((t[1], t[3]), ('« Vrac » contient quoi ?', -1))
        att = {'Été 1/Mes films/': ('movies', 0), 'Été 1/Vrac/': ('tvshows', 1)}
        self.assertEqual((b.chemins(), sorted(b.scans())), (att, sorted(att)))
        self.assertEqual(avant, sorted((r, tuple(d), tuple(f), os.stat(r).st_mtime_ns) for r, d, f in os.walk(b.media + '/Été 1')))
        x = open(b.profil + '/sources.xml').read(); self.assertIn('USB Été 1 – Vrac (Séries)', x); self.assertNotIn('Archives', x)
        # même volume, autre nom de montage : rien n'est indexé en double (disques-noms-20261230 ; avant, ses vidéos revenaient une seconde fois, sans les « vu »)
        b.retirer('Été 1'); b.attendre('disque retiré'); b.disque('Autre', 'E1'); b.attendre('le disque garde son nom'); b.tourner()
        self.assertEqual((b.chemins(), b.envois(), len(b.scans())), (att, 2, 2)); self.assertIn('Lui remettre ce nom ?', b.fenetres()[-1][1])
        # revenu sous son nom : choix retrouvé, sans question
        b.retirer('Autre'); b.attendre('disque retiré', 2); b.disque('Été 1', 'E1'); b.attendre('scan terminé', 2); self.assertEqual((b.chemins(), b.envois()), (att, 2))
        b.retirer('Été 1'); b.attendre('disque retiré', 3)
        # autre volume, même nom : question
        b.disque('Été 1', 'E2', ['Trucs/Heat.mkv'] + ep('Trucs', 'Lost', 1)); b.attendre('question posée', 3)

    def test_deja_connu_par_nom_puis_autre_disque_de_meme_nom(self):
        b = self.banc(); b.noms = True; json.dump({'Nouveau nom': {'sources': []}}, open(b.cfg + '/etat.json', 'w')); b.scenario(reponses={'liste': 'retour', 'type': 'retour'})
        b.disque('Nouveau nom', 'N1', VRAC); b.demarrer(); b.attendre('scan terminé'); self.assertEqual(b.envois(), 0)
        b.retirer('Nouveau nom'); b.attendre('disque retiré'); b.disque('Nouveau nom', 'N2', VRAC); b.attendre('sans réponse')
        b.retirer('Nouveau nom'); b.attendre('disque retiré', 2); b.disque('Nouveau nom', 'N1'); b.attendre('scan terminé', 2); self.assertEqual(b.envois(), 1)

    def test_connu_par_la_base_seule(self):
        b = self.banc(); c = sqlite3.connect(b.profil + '/Database/MyVideos131.db')
        c.execute("insert into path (strPath,strContent,strScraper) values (?,'tvshows','x')", (b.media + '/Vieux/',)); c.commit(); c.close()
        b.disque('Vieux', 'V1', VRAC); b.demarrer(); b.attendre('scan terminé'); b.tourner(); self.assertEqual(b.envois(), 0)

    def test_sans_reponse(self):
        """Fermeture automatique (même si Kodi rend la présélection) ou touche Retour : rien d'ajouté, une relance au plus, un jour après."""
        for rep in ('auto', 'retour'):
            b = self.banc(delai=1.5); b.scenario(reponses={'liste': rep, 'type': rep}); b.disque('X', 'X1', VRAC + ['Photos/a.mkv']); b.demarrer(); b.attendre('sans réponse'); b.tourner(60)
            self.assertEqual((b.chemins(), b.scans(), b.envois(), os.path.exists(b.cfg + '/etat.json')), ({}, [], 1, False))
            b.retirer('X'); b.attendre('disque retiré'); b.disque('X', 'X1'); b.attendre('disque branché', 2); b.tourner(40); self.assertEqual(b.envois(), 1)      # le jour même : non
            for i in (2, 3):                                             # deux jours plus tard : une fois, puis plus jamais
                d = json.load(open(b.cfg + '/disques.json')); d['volumes']['X1']['demande_le'] = 0; json.dump(d, open(b.cfg + '/disques.json', 'w'))
                b.retirer('X'); b.attendre('disque retiré', i); b.disque('X', 'X1'); b.attendre('disque branché', i + 1); b.attendre('sans réponse', 2); b.tourner(40)
                self.assertEqual(b.envois(), 2)
            self.assertEqual(b.chemins(), {}); b.arreter(); b.demarrer(); b.tourner(60); self.assertEqual(b.envois(), 2)

    def test_type_sans_reponse_n_ajoute_rien(self):
        b = self.banc(); b.scenario(reponses={'liste': 'defaut', 'type': 'retour'}); b.disque('X', 'X1', VRAC + ['Photos/a.mkv'] + [f'Mes films/{t} (2001).mkv' for t in 'ABCD'])
        b.demarrer(); b.attendre('sans réponse'); b.tourner(); self.assertEqual((b.chemins(), len(b.fenetres())), ({}, 2))

    def test_refus(self):
        b = self.banc(); b.scenario(reponses={'liste': [], 'type': 2}); b.disque('X', 'X1', ['Films/A.mkv', 'Photos/a.mkv'] + VRAC); b.demarrer(); b.attendre('réponse pour'); b.attendre('scan terminé')
        self.assertEqual((b.chemins(), b.volumes()['X1']['statut']), ({'X/Films/': ('movies', 1)}, 'refus'))
        b.retirer('X'); b.attendre('disque retiré'); b.disque('X', 'X1'); b.attendre('scan terminé', 2); b.tourner(); self.assertEqual(b.envois(), 1)

    def test_jamais_pendant_un_film_ni_enfants(self):
        b = self.banc(); b.scenario(reponses={'type': 0}); b.disque('X', 'X1', VRAC); k = b.kodi; bons = set(k.vrais); b.kodi.lecture = True; b.demarrer(); b.attendre('-> question')
        def mettre(**v): [setattr(k, a, x) for a, x in v.items()]
        for etat in ({'lecture': True}, {'profil': 'Enfants'}, {'profil': 'Master user'}, {'enfant': '1'}, {'vrais': bons | {'System.HasActiveModalDialog'}}, {'vrais': bons | {'System.ScreenSaverActive'}},
                     {'vrais': bons | {'System.IdleTime(300)'}}, {'vrais': {'System.IdleTime(3)'}}, {'vrais': {'Window.IsActive(home)'}}):
            mettre(**dict({'lecture': False, 'profil': 'home', 'enfant': '', 'vrais': bons}, **etat)) if etat.get('lecture') else mettre(lecture=True)
            b.tourner(5); mettre(**dict({'profil': 'home', 'enfant': '', 'vrais': bons}, **etat)); mettre(lecture=bool(etat.get('lecture')))
            b.tourner(20); self.assertEqual(b.envois(), 0, etat)
        mettre(lecture=False, profil='home', enfant='', vrais=bons); b.attendre('scan terminé'); self.assertEqual(b.chemins(), {'X/Vrac/': ('movies', 0)})

    def test_film_lance_pendant_la_question(self):
        for cle in ({'lecture': True}, {'profil': 'Enfants'}):
            b = self.banc(); b.scenario(reponses={'type': 'attendre'}); b.disque('X', 'X1', VRAC); b.demarrer()
            fin = time.time() + 10
            while not b.fenetres() and time.time() < fin: time.sleep(.02)
            b.scenario(reponses={'type': 'attendre'}, **cle); b.attendre('sans réponse')
            self.assertEqual((b.lire('scenario.json.fermer'), b.chemins()), ('Dialog.Close(selectdialog,true)', {}))

    def test_retire_pendant_la_question(self):
        b = self.banc(); b.scenario(reponses={'type': 'attendre'}); b.disque('X', 'X1', VRAC); b.demarrer(); fin = time.time() + 10
        while not b.fenetres() and time.time() < fin: time.sleep(.02)
        b.retirer('X'); b.attendre('(debranche)'); self.assertEqual(b.chemins(), {})
        b.scenario(reponses={'type': 0}); os.remove(b.sc + '.fermer'); b.disque('X', 'X1'); b.attendre('scan terminé'); self.assertEqual(b.envois(), 2)

    def test_lecture_entre_demande_et_fenetre(self):
        b = self.banc(); b.scenario(lecture=True); b.disque('X', 'X1', VRAC); b.demarrer(); b.attendre('fenêtre non affichée'); self.assertEqual((b.fenetres(), b.volumes()), ([], {}))

    def test_fenetre_jamais_ouverte(self):
        b = self.banc(); open(b.t + '/muet', 'w').close(); b.disque('X', 'X1', VRAC); b.demarrer(); b.m.QUESTION_ACCUSE = .2; b.attendre('fenêtre non affichée'); b.tourner(60)
        self.assertEqual((b.envois(), b.volumes(), b.chemins()), (1, {}, {}))

    def test_debranche_ne_retire_rien(self):
        b = self.banc(); b.scenario(reponses={'type': 0}); b.disque('X', 'X1', VRAC); b.demarrer(); b.attendre('scan terminé'); f = b.profil + '/Database/MyVideos131.db'
        c = sqlite3.connect(f); i = c.execute('select idPath from path where strPath like ?', (b.media + '%',)).fetchone()[0]
        c.execute("insert into files values (1,?,'Heat.mkv',3,'2026-12-01')", (i,)); c.execute('insert into movie values (1,1)'); c.commit(); av = list(c.iterdump()); c.close()
        b.retirer('X'); b.attendre('disque retiré'); b.tourner(); c = sqlite3.connect(f); self.assertEqual(av, list(c.iterdump())); c.close()
        self.assertFalse([m for m, _ in b.kodi.appels if 'Clean' in m or 'Remove' in m])

    def test_vide_et_sans_identifiant(self):
        b = self.banc(); b.disque('V', 'V1', ['docs/a.pdf', 'Films vides/']); b.disque('S', None, VRAC); b.demarrer(); b.attendre('aucune vidéo'); b.attendre('sans identifiant'); b.tourner()
        self.assertEqual((b.chemins(), b.envois(), b.volumes()), ({}, 0, {}))

    def test_racine_retenue_exclut_les_personnels(self):
        b = self.banc(); b.scenario(reponses={'liste': [0], 'type': 0}); b.disque('X', 'X1', ['Heat (1995).mkv', 'Alien (1979).mkv', 'Photos/a.mkv', '$RECYCLE.BIN/b']); b.demarrer(); b.attendre('scan terminé')
        self.assertEqual(b.chemins(), {'X/': ('movies', 0), 'X/Photos/': 'exclu', 'X/$RECYCLE.BIN/': 'exclu'})

    def test_registre_abime(self):
        """disques.json illisible : la copie sert ; sans copie, les disques d'avant restent sans question et le choix d'un disque réglé n'est pas élargi."""
        b = self.banc(); json.dump({'Vieux': {'sources': []}}, open(b.cfg + '/etat.json', 'w')); b.scenario(reponses={'type': 0}); b.disque('Vieux', 'V1', VRAC); b.disque('X', 'X1', VRAC)
        b.demarrer(); b.attendre('scan terminé', 2); b.arreter(); n = b.envois(); self.assertEqual(n, 1); open(b.cfg + '/disques.json', 'w').write('{'); b.demarrer(); b.attendre('scan terminé', 4); self.assertEqual(b.envois(), 1)
        b.arreter(); [os.remove(b.cfg + '/disques.json' + s) for s in ('', '.bak')]; b.scenario(reponses={'type': 'retour'}); b.demarrer(); b.attendre('sans réponse'); self.assertEqual((b.envois(), 'X/' in b.chemins()), (2, False))

    def test_simuler_n_ecrit_rien_et_redemander(self):
        b = self.banc(); b.disque('X', 'X1', VRAC); m = b.module(); av = b.chemins(), sorted(os.listdir(b.cfg)); m.orienter('X', b.media + '/X', {}, ecrire=False)
        self.assertEqual(av, (b.chemins(), [f for f in sorted(os.listdir(b.cfg)) if f != '__pycache__']))
        b.scenario(reponses={'type': 2}); b.demarrer(); b.attendre('réponse pour'); self.assertEqual(b.m.commande_redemander('X', b.m.etat_lire()), 1)
        b.retirer('X'); b.attendre('disque retiré'); b.disque('X', 'X1'); b.attendre('question posée', 2)

    def test_dizaines_de_milliers_de_fichiers(self):
        b = self.banc(); b.disque('G', 'G1', VRAC); g = b.media + '/G/'
        for i in range(200):
            os.makedirs(f'{g}Photos/{i}')
            for j in range(200): os.close(os.open(f'{g}Photos/{i}/IMG_{j}.jpg', os.O_CREAT))
        m = b.module(); t = time.process_time(); plan, q = m.orienter('G', g[:-1], {}); d = time.process_time() - t
        self.assertEqual([c['rel'] for c in q['cands']], ['Vrac']); self.assertLess(d, 5); print(f'\n40 000 fichiers analysés : {d:.2f} s de processeur', file=sys.stderr)


class Pose(unittest.TestCase):
    """poser-disque-neuf.sh dans une fausse racine : pose, reprise, retour, refus d'un fichier inconnu."""
    def setUp(self):
        r = temoin()
        if r.returncode: self.skipTest('version témoin absente de ce dépôt')
        if not os.path.isdir('/dev/disk/by-uuid') or not os.listdir('/dev/disk/by-uuid'): self.skipTest('pas de /dev/disk/by-uuid ici')
        self.t = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, self.t); self.d = self.t + '/r/storage/.config/usb-bibliotheque'; os.makedirs(self.d); os.makedirs(self.t + '/bin')
        self.vieux = r.stdout.encode(); open(self.d + '/usb-bibliotheque.py', 'wb').write(self.vieux); open(self.d + '/etat.json', 'w').write('{}'); self.j = self.t + '/r/storage/.claude-usb-biblio.log'
        self.ctl('active', 'usb-bibliotheque démarré'); open(self.t + '/bin/kodi-send', 'w').write('#!/bin/sh\n'); os.chmod(self.t + '/bin/kodi-send', 0o755)

    def ctl(self, etat, ligne):
        open(self.t + '/bin/systemctl', 'w').write(f'#!/bin/sh\necho "$@" >> {self.t}/ctl\n[ "$1" = is-active ] && echo {etat}\n[ "$1" = restart ] && echo "2026-12-27 00:00:00 {ligne}" >> {self.j}\nexit 0\n'); os.chmod(self.t + '/bin/systemctl', 0o755)

    def go(self, mode):
        r = subprocess.run([KIT + '/poser-disque-neuf.sh', mode], capture_output=True, text=True, env=dict(os.environ, PATH=self.t + '/bin:' + os.environ['PATH'], DN_BANC=self.t + '/r', DN_PILE=self.t, DN_ATTENTE='0'))
        self.assertFalse(os.path.exists(self.t + '/KODI-VERROU')); return r.returncode, r.stdout + r.stderr
    def fichiers(self): return sorted(os.listdir(self.d))
    def en_place(self): return open(self.d + '/usb-bibliotheque.py', 'rb').read()

    def test_pose_retour(self):
        c, s = self.go('--verifier'); self.assertEqual(c, 1, s)
        c, s = self.go('--simuler'); self.assertIn('prêt', s); self.assertEqual((c, self.fichiers()), (0, ['etat.json', 'usb-bibliotheque.py']))
        for _ in 1, 2:
            c, s = self.go('--appliquer'); self.assertEqual(c, 0, s); self.assertEqual(self.en_place(), open(KIT + '/usb-bibliotheque.py', 'rb').read())
        c, s = self.go('--verifier'); self.assertEqual(c, 0, s); self.assertIn('pose saine', s)
        self.assertIn('question.py', self.fichiers()); open(self.d + '/disques.json', 'w').write('{}')
        c, s = self.go('--retour'); self.assertEqual((c, self.en_place()), (0, self.vieux), s); self.assertEqual(self.fichiers(), ['disques.json.retire', 'etat.json', 'usb-bibliotheque.py', 'usb-bibliotheque.py.avant-disque-neuf'])

    def test_echec_revient_seul(self):
        self.ctl('active', 'erreur boucle : x'); c, s = self.go('--appliquer'); self.assertEqual((c, self.en_place()), (1, self.vieux), s)
        self.ctl('failed', 'usb-bibliotheque démarré'); c, s = self.go('--appliquer'); self.assertEqual((c, self.en_place()), (1, self.vieux), s)

    def test_python_de_la_box_refuse(self):
        open(self.t + '/bin/python3', 'w').write('#!/bin/sh\ncase "$*" in *question.py.new*) exit 1;; -I*) exit 0;; esac\nexit 0\n'); os.chmod(self.t + '/bin/python3', 0o755)
        c, s = self.go('--appliquer'); self.assertEqual((c, self.en_place()), (1, self.vieux), s); self.assertIn('refusé', s); self.assertFalse(os.path.exists(self.t + '/ctl') and 'restart' in open(self.t + '/ctl').read())

    def test_fichier_inconnu_refuse(self):
        open(self.d + '/usb-bibliotheque.py', 'a').write('#'); c, s = self.go('--appliquer'); self.assertEqual(c, 1); self.assertNotIn('question.py', self.fichiers())


if __name__ == '__main__':
    unittest.main(warnings='ignore')
