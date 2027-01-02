#!/usr/bin/env python3
"""Essais de « Recevoir les copies de la station sur ce disque ? » dans usb-bibliotheque (disques-box-ensemble-20261231) : question, disque vide, racine jamais
enregistrée, analyse différée pendant une copie, choix changé ou effacé, disque du propriétaire laissé tel quel. Banc de disque-neuf-test.py : démon réel, vraie
question.py, faux Kodi, dossiers temporaires, titres et UUID inventés. Rien n'est envoyé à la box.
usage : python3 -I copies-question-test.py [-v] [Classe[.essai]] | --mutations : retire les protections une par une ; chaque fois un essai doit échouer."""
import contextlib, fcntl, importlib.util, io, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time, types, unittest
from unittest import mock
sys.dont_write_bytecode = True
ICI = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location('dn_essai', ICI + '/disque-neuf-test.py'); DN = importlib.util.module_from_spec(sp); sp.loader.exec_module(DN)
KIT, SANS_COPIES = DN.KIT, '2b81ba4'       # version des noms, sans la question des copies
RANGE = ['Films/Le Phare Inventé (2001)/a.mkv', 'Films/La Dune Inventée (2003)/b.mkv']
VRAC = ['Le Phare Inventé (2001).mkv', 'La Dune Inventée (2003).mkv', 'Le Quai Inventé (1999).mkv']
SYS = ['System Volume Information/IndexerVolumeGuid', '$RECYCLE.BIN/']
OUI, NON = {'type': 1}, {'type': 0}
QUESTION = 'recevoir les copies de la station sur ce disque ?'


class Base(unittest.TestCase):
    def banc(self, rep=None, libre=0, **k):
        b = DN.Banc(**k); b.copies_libre = libre; self.addCleanup(b.fin); b.decalage = 0
        module = b.module
        def prepare():
            m = module(); m.time.time = lambda: time.time() + b.decalage
            return m
        b.module = prepare
        if rep: b.scenario(reponses=rep)
        return b
    def posees(self, b): return [f for f in b.fenetres() if QUESTION in f[1]]
    def inscrire(self, b, **v): json.dump({'version': 1, 'a_adopter': [], 'volumes': v}, open(b.cfg + '/disques.json', 'w'))
    def rebrancher(self, b, l, u, n=20):
        c = b.journal().count('disque branché'); b.retirer(l); b.attendre('disque retiré', b.journal().count('disque retiré') + 1); b.disque(l, u); b.attendre('disque branché', c + 1); b.tourner(n)
    def tenir(self, b, uuid, marqueur=True):
        """Le receveur travaille : verrou tenu, marqueur posé. -> fonction qui rend le verrou."""
        os.makedirs(b.t + '/run', exist_ok=True); f = open(b.t + '/run/verrou', 'w'); fcntl.flock(f, fcntl.LOCK_EX)
        if marqueur: json.dump({'verbe': 'recevoir', 'disque': 'uuid:' + uuid}, open(b.t + '/run/en-cours', 'w'))
        self.addCleanup(f.close); return f.close


class Question(Base):
    def test_oui(self):
        b = self.banc(OUI); b.disque('BOX-01', 'U1', RANGE); b.demarrer(); b.attendre('copies de la station autorisées'); b.tourner()
        v = b.volumes()['U1']; self.assertEqual((v['copies'], v['statut'], v['label']), (True, 'connu', 'BOX-01')); f, = b.fenetres()
        self.assertEqual((f[1], f[2][0], f[3]), ('« BOX-01 » : ' + QUESTION, 'Non', 0)); self.assertIn(('GUI.ShowNotification', 'Disque « BOX-01 »'), b.kodi.appels)
        self.rebrancher(b, 'BOX-01', 'U1'); self.assertEqual((b.envois(), b.volumes()['U1']['copies'], b.chemins()), (1, True, {'BOX-01/Films/': ('movies', 1)}))

    def test_non_est_definitif(self):
        b = self.banc(NON); b.disque('BOX-01', 'U1', RANGE); b.demarrer(); b.attendre('pas de copies de la station'); v = b.volumes()['U1']; self.assertEqual((v['copies'], v['statut']), (False, 'connu'))
        b.decalage = 9 * 86400; self.rebrancher(b, 'BOX-01', 'U1', 40); self.assertEqual((b.envois(), b.volumes()['U1']['copies']), (1, False))

    def test_sans_reponse_vaut_non(self):
        """Fermée seule ou touche Retour : pas d'autorisation, une relance au plus, un jour après."""
        for rep in ('auto', 'retour'):
            b = self.banc({'type': rep}, delai=1.5); b.disque('BOX-01', 'U1', RANGE); b.demarrer(); b.attendre('aucune copie n\'est autorisée'); v = b.volumes()['U1']
            self.assertNotIn('copies', v); self.assertEqual((v['statut'], v['copies_questions']), ('connu', 1))
            self.rebrancher(b, 'BOX-01', 'U1', 40); self.assertEqual(b.envois(), 1)
            for n in (2, 2):
                b.decalage += 2 * 86400; self.rebrancher(b, 'BOX-01', 'U1', 40); b.attendre('aucune copie n\'est autorisée', 2); self.assertEqual(b.envois(), n)
            self.assertNotIn('copies', b.volumes()['U1'])

    def test_oui_preselectionne_rendu_a_la_fermeture(self):
        """Même si Kodi rendait « Oui » à la fermeture automatique, ce n'est pas une réponse."""
        b = self.banc({'type': 'auto'}, delai=1.5); p = b.cfg + '/question.py'; s = open(p).read(); self.assertEqual(s.count('preselect=0'), 1); open(p, 'w').write(s.replace('preselect=0', 'preselect=1'))
        b.disque('BOX-01', 'U1', RANGE); b.demarrer(); b.attendre('aucune copie n\'est autorisée'); self.assertNotIn('copies', b.volumes()['U1'])

    def test_jamais_enfants_ni_pendant_une_lecture(self):
        for cle, v in (('lecture', True), ('profil', 'Enfants'), ('enfant', '1'), ('profil', 'Master user')):
            b = self.banc(OUI); b.disque('BOX-01', 'U1', RANGE); setattr(b.kodi, cle, v); b.demarrer(); b.attendre('disque branché'); b.tourner(60)
            self.assertEqual((b.envois(), 'copies' in b.volumes()['U1']), (0, False), cle)
            setattr(b.kodi, cle, {'lecture': False, 'profil': 'home', 'enfant': ''}[cle]); b.decalage = 60; b.attendre('copies de la station autorisées')

    def test_fermee_si_lecture_ou_enfants(self):
        for cle in ({'lecture': True}, {'profil': 'Enfants'}, {'enfant': '1'}):
            b = self.banc({'type': 'attendre'}); b.disque('BOX-01', 'U1', RANGE); b.demarrer(); fin = time.time() + 10
            while not b.fenetres() and time.time() < fin: time.sleep(.02)
            b.scenario(reponses={'type': 'attendre'}, **cle); b.attendre('aucune copie n\'est autorisée'); v = b.volumes()['U1']; self.assertEqual(('copies' in v, v['copies_demande_le']), (False, 0), cle)
            self.assertEqual(b.lire('scenario.json.fermer'), 'Dialog.Close(selectdialog,true)')

    def test_apres_l_analyse_du_disque(self):
        b = self.banc(OUI); b.disque('BOX-01', 'U1', RANGE); b.kodi.vrais.add('Library.IsScanningVideo'); b.demarrer(); b.attendre('différé : scan en cours'); b.tourner(40); self.assertEqual(b.envois(), 0)
        b.kodi.vrais.discard('Library.IsScanningVideo'); b.decalage = 60; b.attendre('copies de la station autorisées'); self.assertEqual(len(b.scans()), 1)

    def test_une_analyse_en_attente_ne_bloque_pas_les_autres_questions(self):
        b = self.banc({'type': 0}); b.disque('BOX-01', 'U1', RANGE); rendre = self.tenir(b, 'U1'); b.demarrer(); b.attendre('différé : copie'); b.disque('X', 'X1', DN.VRAC); b.attendre('réponse pour X'); self.assertNotIn('copies', b.volumes()['U1']); rendre()

    def test_apres_la_question_du_contenu(self):
        b = self.banc({'type': 1}); b.disque('X', 'X1', RANGE + DN.VRAC); b.demarrer(); b.scenario(reponses={'liste': 'defaut', 'type': 1}); b.attendre('copies de la station autorisées')
        v = b.volumes()['X1']; self.assertEqual((v['statut'], v['copies'], [s['rel'] for s in v['sources']], len(self.posees(b))), ('choix', True, ['Vrac'], 1))

    def test_contenu_sans_reponse_ou_refuse_pas_de_seconde_question(self):
        for rep, fin in (({'type': 'retour'}, 'sans réponse'), ({'type': 2}, 'réponse pour')):
            b = self.banc(rep); b.disque('X', 'X1', RANGE + DN.VRAC); b.demarrer(); b.attendre(fin); b.tourner(40); self.assertEqual((len(b.fenetres()), self.posees(b)), (1, []))

    def test_pas_de_place_lecture_seule_ou_autre_dossier_de_films(self):
        b = self.banc(OUI, libre=1 << 62); b.disque('BOX-01', 'U1', RANGE); b.demarrer(); b.attendre('scan terminé'); b.tourner(40); self.assertEqual(b.envois(), 0)
        b = self.banc(OUI); b.disque('BOX-01', 'U1', ['Movies/a (2001)/a.mkv']); b.demarrer(); b.attendre('scan terminé'); b.tourner(40); self.assertEqual(b.envois(), 0); self.assertIn('Films', b.m.regler_copies('U1', True, b.m.etat_lire()))
        b = self.banc(OUI); b.disque('BOX-01', 'U1', RANGE); m = b.module(); self.inscrire(b, U1={'label': 'BOX-01', 'statut': 'connu'}); self.assertTrue(m.question_copies('BOX-01', b.media + '/BOX-01', {}))
        vrai = os.statvfs(b.media)
        with mock.patch.object(os, 'statvfs', lambda p: types.SimpleNamespace(f_bavail=vrai.f_bavail, f_frsize=vrai.f_frsize, f_flag=vrai.f_flag | os.ST_RDONLY)):
            self.assertIsNone(m.question_copies('BOX-01', b.media + '/BOX-01', {})); self.assertIn('lecture seule', m.regler_copies('U1', True, {}))

    def test_sans_identifiant(self):
        b = self.banc(OUI); b.disque('S', None, RANGE); b.demarrer(); b.attendre('scan terminé'); b.tourner(40); self.assertEqual(b.envois(), 0)

    def test_retire_avant_la_reponse(self):
        b = self.banc({'type': 'attendre'}); b.disque('BOX-01', 'U1', RANGE); b.demarrer(); fin = time.time() + 10
        while not b.fenetres() and time.time() < fin: time.sleep(.02)
        b.retirer('BOX-01'); b.attendre('(debranche)'); self.assertNotIn('copies', b.volumes()['U1'])


class Proprietaire(Base):
    """Le disque déjà utilisé, lu depuis sa racine : aucune question, aucune ligne de son entrée changée, tant qu'il n'est pas rangé."""
    ENTREE = {'label': 'Disque Ancien', 'statut': 'connu', 'vu': '2026-01-01 00:00:00', 'champ_inconnu': {'a': [1, 2]}}

    def en_place(self, b, ou, **plus):
        self.inscrire(b, P1=dict(self.ENTREE, **plus)); r = b.media + '/Disque Ancien/'
        if ou == 'etat': json.dump({'Disque Ancien': {'sources': [r], 'contenus': ['movies']}}, open(b.cfg + '/etat.json', 'w'))
        if ou == 'sources': open(b.profil + '/sources.xml', 'w').write(f'<sources><video><source><name>USB</name><path>{r}</path></source></video></sources>')
        if ou == 'illisible': open(b.profil + '/sources.xml', 'w').write('<sources>')
        if ou == 'base':
            c = sqlite3.connect(b.profil + '/Database/MyVideos131.db'); c.execute("insert into path (strPath,strContent,strScraper) values (?,'movies','x')", (r,)); c.commit(); c.close()

    def test_jamais_questionne_ni_modifie(self):
        for plus in ({}, {'copies': False}):
            b = self.banc(OUI); self.en_place(b, 'etat', **plus); b.disque('Disque Ancien', 'P1', VRAC); b.demarrer(); b.attendre('scan terminé'); b.tourner(40); self.rebrancher(b, 'Disque Ancien', 'P1', 40)
            self.assertEqual((b.envois(), b.volumes(), list(b.chemins())), (0, {'P1': dict(self.ENTREE, **plus)}, ['Disque Ancien/']))
            self.assertIn('rangé', b.m.regler_copies('P1', True, b.m.etat_lire())); self.assertEqual(b.m.regler_copies('P1', False, b.m.etat_lire()), ''); self.assertEqual(b.volumes(), {'P1': dict(self.ENTREE, **plus)})

    def test_racine_vue_a_chaque_endroit(self):
        """Films nommés présents, mais la racine est encore citée quelque part : pas rangé jusqu'au bout."""
        for ou, attendu in (('etat', None), ('sources', None), ('base', None), ('illisible', None), ('', True)):
            b = self.banc(); self.en_place(b, ou); b.disque('Disque Ancien', 'P1', RANGE); m = b.module(); q = m.question_copies('Disque Ancien', b.media + '/Disque Ancien', m.etat_lire())
            self.assertEqual(bool(q), bool(attendu), ou); self.assertEqual(m.regler_copies('P1', True, m.etat_lire()) == '', bool(attendu), ou)
        b = self.banc(); self.en_place(b, '', sources=[{'rel': '', 'contenu': 'movies', 'noms': 0}]); b.disque('Disque Ancien', 'P1', RANGE); m = b.module(); self.assertIn('rangé', m.regler_copies('P1', True, {}))

    def test_a_adopter(self):
        b = self.banc(OUI); json.dump({'Disque Ancien': {'sources': [b.media + '/Disque Ancien/']}}, open(b.cfg + '/etat.json', 'w')); b.disque('Disque Ancien', 'P1', VRAC); b.demarrer(); b.attendre('scan terminé'); b.tourner(40)
        self.assertEqual((b.envois(), b.volumes()['P1']['statut'], 'copies' in b.volumes()['P1']), (0, 'connu', False))

    def test_une_fois_range_la_question_vient(self):
        b = self.banc(OUI); self.en_place(b, ''); json.dump({'Disque Ancien': {'sources': [b.media + '/Disque Ancien/Films/']}}, open(b.cfg + '/etat.json', 'w')); b.disque('Disque Ancien', 'P1', RANGE); b.demarrer(); b.attendre('copies de la station autorisées')
        v = b.volumes()['P1']; self.assertEqual({k: v[k] for k in self.ENTREE if k != 'vu'}, {k: w for k, w in self.ENTREE.items() if k != 'vu'}); self.assertIs(v['copies'], True)


class Vide(Base):
    def test_accepte_devient_connu_jamais_la_racine(self):
        b = self.banc(OUI); b.disque('BOX-01', 'V1', SYS); b.demarrer(); b.attendre('copies de la station autorisées'); v = b.volumes()['V1']; self.assertEqual((v['statut'], v['copies']), ('connu', True))
        self.rebrancher(b, 'BOX-01', 'V1', 40); self.assertEqual((b.chemins(), b.scans(), b.envois(), os.path.exists(b.cfg + '/etat.json')), ({}, [], 1, False))
        # premier film copié : seul « Films » est enregistré, même avec une vidéo posée à la racine
        b.retirer('BOX-01'); b.attendre('disque retiré', 2); h = b.t + '/hors/V1'; os.makedirs(h + '/Films/Le Phare Inventé (2001)'); [open(h + p, 'w').close() for p in ('/Films/Le Phare Inventé (2001)/a.mkv', '/vacances.mkv')]
        b.disque('BOX-01', 'V1'); b.attendre('scan terminé'); self.assertEqual([k for k, x in b.chemins().items() if x != 'exclu'], ['BOX-01/Films/']); self.assertEqual(json.load(open(b.cfg + '/etat.json'))['BOX-01']['sources'], [b.media + '/BOX-01/Films/'])

    def test_autorise_puis_videos_en_vrac(self):
        """Sans « Films », des vidéos posées à la racine ne la font pas enregistrer : le receveur refuserait ensuite ce disque."""
        for statut in ('connu', 'choix'):
            b = self.banc(); self.inscrire(b, V1={'label': 'BOX-01', 'statut': statut, 'copies': True}); b.disque('BOX-01', 'V1', VRAC); b.demarrer(); b.attendre('disque branché'); b.tourner(40); self.assertEqual((b.chemins(), b.scans()), ({}, []), statut)

    def test_non_ou_sans_reponse_rien_n_est_note_connu(self):
        for rep, fin in ((NON, 'pas de copies'), ({'type': 'retour'}, 'aucune copie')):
            b = self.banc(rep); b.disque('BOX-01', 'V1', SYS); b.demarrer(); b.attendre(fin); self.assertEqual(b.volumes()['V1']['statut'], 'sans-reponse'); self.rebrancher(b, 'BOX-01', 'V1', 40); self.assertEqual((b.envois(), b.chemins()), (1, {}))

    def test_non_puis_videos_question_du_contenu_intacte(self):
        b = self.banc(NON); b.disque('BOX-01', 'V1', SYS); b.demarrer(); b.attendre('pas de copies'); b.retirer('BOX-01'); b.attendre('disque retiré'); os.makedirs(b.t + '/hors/V1/Vrac'); [open(b.t + '/hors/V1/' + p, 'w').close() for p in DN.VRAC]
        b.disque('BOX-01', 'V1'); b.attendre('réponse pour BOX-01', 2); self.assertEqual(b.volumes()['V1']['statut'], 'choix'); self.assertIs(b.volumes()['V1']['copies'], False)

    def test_cle_de_documents_jamais_questionnee(self):
        b = self.banc(OUI); b.disque('BOX-01', 'V1', SYS + ['notes/a.txt']); b.demarrer(); b.attendre('aucune vidéo'); b.tourner(40); self.assertEqual((b.envois(), b.volumes()), (0, {}))
        self.assertEqual(b.m.regler_copies('V1', True, {}), ''); self.assertEqual((b.volumes()['V1']['statut'], b.volumes()['V1']['copies']), ('connu', True))      # demandé depuis « Mes disques » : permis

    def test_nom_generique_regle_d_abord(self):
        b = self.banc(OUI); b.noms = True; b.disque('Nouveau nom', 'V1', SYS); b.demarrer(); b.attendre('copies de la station autorisées'); self.assertEqual([QUESTION in f[1] for f in b.fenetres()], [False, True]); self.assertIn('lui donner un nom', b.fenetres()[0][1])
        b = self.banc({'type': 'retour'}); b.noms = True; b.disque('Nouveau nom', 'V1', SYS); b.demarrer(); b.attendre('garde son nom'); b.tourner(40); self.assertEqual(b.envois(), 1)      # personne : pas de seconde fenêtre

    def test_nom_d_un_autre_disque(self):
        b = self.banc(OUI); self.inscrire(b, Z1={'label': 'BOX-01', 'statut': 'connu'}); b.disque('BOX-01', 'V1', SYS); b.demarrer(); b.attendre('disque branché'); b.tourner(40)
        self.assertEqual(self.posees(b), []); self.assertIn('nom', b.m.regler_copies('V1', True, {})); self.assertNotIn('copies', b.volumes().get('V1', {}))


class PendantUneCopie(Base):
    def test_analyse_differee_puis_reprise(self):
        b = self.banc(); self.inscrire(b, U1={'label': 'BOX-01', 'statut': 'connu', 'copies': True}); b.disque('BOX-01', 'U1', RANGE); rendre = self.tenir(b, 'U1'); b.demarrer(); b.attendre('différé : copie de la station en cours')
        for i in range(2, 4): b.decalage += 60; b.attendre('différé : copie de la station en cours', i)
        self.assertEqual(b.scans(), []); rendre(); b.decalage += 60; b.attendre('scan terminé'); self.assertEqual(b.scans(), ['BOX-01/Films/'])

    def test_marqueur_perime_ne_retient_rien(self):
        b = self.banc(); b.disque('BOX-01', 'U1', RANGE); self.tenir(b, 'U1')(); self.assertTrue(os.path.exists(b.t + '/run/en-cours')); b.demarrer(); b.attendre('scan terminé'); self.assertNotIn('différé', b.journal())

    def test_copie_sur_un_autre_disque(self):
        b = self.banc(); b.disque('BOX-01', 'U1', RANGE); self.tenir(b, 'U2'); b.demarrer(); b.attendre('scan terminé'); m = b.m; self.assertEqual((m.copie_en_cours('U1'), bool(m.copie_en_cours('u2')), bool(m.copie_en_cours(None))), ('', True, True))

    def test_marqueur_illisible_verrou_tenu(self):
        b = self.banc(); m = b.module(); self.tenir(b, '', marqueur=False); self.assertTrue(m.copie_en_cours('U1'))
        for t in ('{', '[]', '{"disque": 3}', '{}'): open(b.t + '/run/en-cours', 'w').write(t); self.assertTrue(m.copie_en_cours('U1'), t)

    def test_copie_demarree_entre_deux_dossiers(self):
        b = self.banc(); b.disque('BOX-01', 'U1', RANGE + ['Séries/Inventée/Saison 1/x.S01E01.mkv']); b.demarrer(); fin = time.time() + 15
        while not b.scans() and time.time() < fin: time.sleep(.001)
        rendre = self.tenir(b, 'U1'); b.attendre('différé : scan : copie de la station démarrée'); self.assertEqual(len(b.scans()), 1); rendre(); b.decalage = 60; b.attendre('scan terminé'); self.assertIn('BOX-01/Séries/', b.scans())

    def test_renommage_refuse(self):
        b = self.banc(); m = b.module(); vu = []; self.tenir(b, 'U1'); m.garde_kodi = lambda: ''
        faux = types.SimpleNamespace(renommer=lambda c, v, n, garde: (vu.append(garde()), ('refus', '', 'x'))[1], retenir=lambda d, n: None); m.etiquettes = lambda: faux
        m.renommer_disque({'chemin': b.media, 'vid': 'U1', 'neuf': 'BOX-09', 'label': 'x', 'connu': True}, {}); self.assertIn('copie', vu[0])


class Choix(Base):
    """Le choix changé depuis « Mes disques » (regler_copies, commande `copies`), ou effacé."""
    def test_par_statut(self):
        for avant, contenu, attendu in (({'statut': 'connu'}, RANGE, 'connu'), ({'statut': 'choix', 'sources': [{'rel': 'Vrac', 'contenu': 'movies', 'noms': 0}], 'exclus': ['Photos']}, RANGE + DN.VRAC, 'choix'), ({'statut': 'refus', 'sources': [], 'exclus': []}, RANGE + DN.VRAC, 'choix'),
                                        ({'statut': 'sans-reponse', 'questions': 2, 'demande_le': 0}, RANGE + DN.VRAC, 'choix'), ({'statut': 'sans-reponse', 'questions': 1, 'demande_le': 0}, RANGE + DN.VRAC, None), (None, RANGE + DN.VRAC, None), (None, SYS, 'connu')):
            b = self.banc(); avant and self.inscrire(b, u1=dict(avant, label='BOX-01', inconnu=7)); b.disque('BOX-01', 'u1', contenu); m = b.module(); r = m.regler_copies('U1', True, {}); d = m.disques_lire({})['volumes'].get('u1')
            if attendu is None: self.assertIn('contenu', r); self.assertNotIn('copies', d or {}); continue
            self.assertEqual((r, d['statut'], d['copies']), ('', attendu, True)); self.assertEqual({k: d[k] for k in avant or {} if k != 'statut'}, {k: x for k, x in (avant or {}).items() if k != 'statut'}); self.assertEqual(d.get('inconnu'), 7 if avant else None)
            plan, q = m.orienter('BOX-01', b.media + '/BOX-01', {}); self.assertIsNone(q); self.assertNotIn(b.media + '/BOX-01/', [s['chemin'] for s in plan[0]])

    def test_retirer(self):
        """Retirer l'autorisation d'un disque encore vide ne fait pas enregistrer sa racine ; les autres champs restent."""
        b = self.banc(); self.inscrire(b, V1={'label': 'BOX-01', 'statut': 'connu', 'copies': True, 'inconnu': 7, 'nom': 'BOX-01'}, W1={'label': 'Z', 'statut': 'connu'}); b.disque('BOX-01', 'V1', SYS); m = b.module()
        self.assertEqual(m.regler_copies('v1', False, {}), ''); self.assertEqual(b.volumes(), {'V1': {'label': 'BOX-01', 'statut': 'choix', 'copies': False, 'inconnu': 7, 'nom': 'BOX-01'}, 'W1': {'label': 'Z', 'statut': 'connu'}})
        b.demarrer(); b.attendre('disque branché'); b.tourner(40); self.assertEqual((b.chemins(), b.envois()), ({}, 0)); self.assertEqual(m.regler_copies('V1', True, {}), ''); self.assertIs(b.volumes()['V1']['copies'], True)

    def test_retirer_disque_debranche(self):
        b = self.banc(); self.inscrire(b, V1={'label': 'BOX-01', 'statut': 'connu', 'copies': True}); m = b.module(); self.assertIn('branché', m.regler_copies('V1', True, {})); self.assertEqual(m.regler_copies('V1', False, {}), ''); self.assertIs(b.volumes()['V1']['copies'], False)

    def test_redemander_et_oublier_le_disent(self):
        for f in ('redemander', 'oublier'):
            for copies in (True, False):
                b = self.banc(NON); self.inscrire(b, U1={'label': 'BOX-01', 'statut': 'connu', 'copies': copies}, U2={'label': 'Autre', 'statut': 'connu', 'copies': True}); os.makedirs(b.cfg + '/sauvegardes'); open(b.profil + '/sources.xml', 'w').write('<sources><video></video></sources>')
                b.disque('BOX-01', 'U1', RANGE); m = b.module(); m.print = print; o = io.StringIO()
                with contextlib.redirect_stdout(o): m.commande_redemander('BOX-01', {}) if f == 'redemander' else m.commande_oublier('BOX-01')
                self.assertEqual(list(b.volumes()), ['U2']); self.assertEqual(('copies de la station est effacée' in o.getvalue(), ('GUI.ShowNotification', 'Disque « BOX-01 »') in b.kodi.appels), (copies, copies))
                b.demarrer(); b.attendre('pas de copies de la station')      # la question revient

    def test_commande(self):
        b = self.banc(); env = dict(os.environ, USB_MEDIA=b.media, USB_PROFILE=b.profil, USB_ETAT=b.cfg + '/etat.json', USB_JOURNAL=b.t + '/journal', USB_SANS_KODI='1'); self.inscrire(b, V1={'label': 'BOX-01', 'statut': 'connu', 'copies': True})
        def go(*a): return subprocess.run([sys.executable, '-I', '-B', b.cfg + '/usb-bibliotheque.py', 'copies', *a], env=env, capture_output=True, text=True)
        self.assertIn('usage', go('V1').stderr); self.assertIn('usage', go('V1', 'peut-etre').stderr); self.assertIs(b.volumes()['V1']['copies'], True)
        self.assertEqual(json.loads(go('V1', 'oui').stdout.splitlines()[-1]), {'fait': False, 'raison': "ce disque n'est pas branché"}); r = go('V1', 'non'); self.assertEqual((r.returncode, json.loads(r.stdout.splitlines()[-1])), (0, {'fait': True, 'raison': ''})); self.assertIs(b.volumes()['V1']['copies'], False)

    def test_choix_note_pendant_une_analyse_garde(self):
        """« Mes disques » écrit pendant que le service analyse un autre disque : rien n'est perdu."""
        b = self.banc(); self.inscrire(b, V1={'label': 'Loin', 'statut': 'connu', 'copies': True}); b.disque('BOX-01', 'U1', RANGE); m = b.module(); sys.path.insert(0, b.cfg); import disque_neuf as dn; vrai = dn.analyser
        def lent(*a): m.regler_copies('V1', False, {}); return vrai(*a)
        with mock.patch.object(dn, 'analyser', lent): m.orienter('BOX-01', b.media + '/BOX-01', {})
        self.assertIs(b.volumes()['V1']['copies'], False); self.assertEqual(b.volumes()['U1']['statut'], 'connu')

    def test_ecritures_croisees(self):
        b = self.banc(); self.inscrire(b, V1={'label': 'BOX-01', 'statut': 'connu', 'copies': True}); m = b.module(); f = os.open(b.cfg, os.O_RDONLY); fcntl.flock(f, fcntl.LOCK_EX); t = threading.Thread(target=m.regler_copies, args=('V1', False, {}), daemon=True); t.start(); t.join(.3)
        self.assertTrue(t.is_alive()); self.assertIs(b.volumes()['V1']['copies'], True); os.close(f); t.join(5); self.assertIs(b.volumes()['V1']['copies'], False)


class Retour(Base):
    def test_ancienne_version_lit_et_garde_tout(self):
        r = subprocess.run(['git', '-C', ICI, 'show', SANS_COPIES + ':plan/am6b/kit/usb-bibliotheque/usb-bibliotheque.py'], capture_output=True, text=True)
        if r.returncode: self.skipTest('version sans les copies absente de ce dépôt')
        b = self.banc(source=r.stdout); v = {'U1': {'label': 'BOX-01', 'statut': 'connu', 'copies': True, 'copies_questions': 1, 'copies_demande_le': 5}, 'V1': {'label': 'Loin', 'statut': 'choix', 'sources': [], 'exclus': [], 'copies': False}}
        self.inscrire(b, **v); b.disque('BOX-01', 'U1', RANGE); b.disque('X', 'X1', RANGE); b.demarrer(); b.attendre('scan terminé', 2); w = b.volumes(); self.assertEqual({k: w[k] for k in v}, v); self.assertEqual((w['X1']['statut'], b.envois()), ('connu', 0)); self.assertFalse(hasattr(b.m, 'COPIES_BOX'))

    def test_marques_lues_par_les_autres_outils(self):
        s = open(KIT + '/usb-bibliotheque.py', encoding='utf-8').read(); self.assertEqual((len(re.findall(r'^PROTECTION_NOMS = 1\b', s, re.M)), len(re.findall(r'^COPIES_BOX = 1\b', s, re.M))), (1, 1))


class PoseCopies(DN.Pose):
    """poser-disque-neuf.sh par-dessus la version des noms, puis --retour-copies."""
    def setUp(self):
        w = subprocess.run(['git', '-C', ICI, 'show', DN.BASE_GIT + ':plan/am6b/kit/usb-bibliotheque/usb-bibliotheque.py'], capture_output=True)
        if w.returncode: self.skipTest('version témoin absente de ce dépôt')
        with tempfile.NamedTemporaryFile(delete=False) as f: f.write(w.stdout)
        self.addCleanup(os.remove, f.name); os.environ['DN_TEMOIN'] = f.name; self.addCleanup(os.environ.pop, 'DN_TEMOIN', None); super().setUp(); self.avant = {}
        for f in ('usb-bibliotheque.py', 'disque_neuf.py', 'question.py', 'etiquette.py'):
            r = subprocess.run(['git', '-C', ICI, 'show', SANS_COPIES + ':plan/am6b/kit/usb-bibliotheque/' + f], capture_output=True)
            if r.returncode: self.skipTest('version des noms absente de ce dépôt')
            self.avant[f] = r.stdout; open(self.d + '/' + f, 'wb').write(r.stdout)
        open(self.d + '/usb-bibliotheque.py.avant-disque-neuf', 'wb').write(self.vieux); self.registre = json.dumps({'version': 1, 'a_adopter': [], 'volumes': {'U1': {'label': 'BOX-01', 'statut': 'connu', 'copies': True}}}); open(self.d + '/disques.json', 'w').write(self.registre)
    def tel(self): return {f: open(self.d + '/' + f, 'rb').read() for f in self.avant}
    def test_pose_retour(self):
        c, s = self.go('--simuler'); self.assertIn('prêt', s); self.assertEqual(self.tel(), self.avant)
        for _ in 1, 2: c, s = self.go('--appliquer'); self.assertEqual(c, 0, s); self.assertEqual(self.en_place(), open(KIT + '/usb-bibliotheque.py', 'rb').read())
        self.assertEqual(self.go('--verifier')[0], 0); c, s = self.go('--retour-copies'); self.assertEqual((c, self.tel()), (0, self.avant), s); self.assertEqual(open(self.d + '/disques.json').read(), self.registre); self.assertNotIn('avant-copies', self.fichiers()); self.assertEqual(self.go('--retour-copies')[0], 1)
    def test_retour_refuse_pendant_un_renommage_coupe(self):
        self.assertEqual(self.go('--appliquer')[0], 0); av = self.tel(); open(self.d + '/renommage-en-cours.json', 'w').write('{}'); c, s = self.go('--retour-copies'); self.assertEqual((c, self.tel()), (1, av)); self.assertIn('interrompu', s)
    def test_retour_complet(self): self.go('--appliquer'); c, s = self.go('--retour'); self.assertEqual((c, self.en_place()), (0, self.vieux), s); self.assertNotIn('avant-copies', self.fichiers())
    def test_echec_revient_seul(self): self.ctl('active', 'erreur boucle : x'); c, s = self.go('--appliquer'); self.assertEqual((c, self.tel()), (1, self.avant), s)
    test_python_de_la_box_refuse = test_fichier_inconnu_refuse = None


U_, Q_ = 'usb-bibliotheque.py', 'question.py'
MUTATIONS = [      # (fichier, texte, remplacement, essais qui doivent le voir)
    (U_, "(plan_choix(label, chemin, v) if v.get('copies') is True else None), None", "None, None", 'Vide'),
    (U_, "type(v.get('copies')) is bool or ", "", 'Question'),
    (U_, "v.get('copies_questions', 0) >= QUESTIONS_MAX", "False", 'Question'),
    (U_, "abs(time.time() - v.get('copies_demande_le', 0)) < RELANCE_S", "False", 'Question'),
    (U_, "s.f_bavail * s.f_frsize >= COPIES_LIBRE and ", "", 'Question'),
    (U_, " and not copies_refusees(label, chemin, v, etat)", "", 'Proprietaire Question'),
    (U_, "    if v.get('statut') not in ('connu', 'choix') and not disque_vide(chemin):\n        return False\n", "", 'Vide Question'),
    (U_, "if any(s.get('rel') == '' for s in v.get('sources', [])):", "if False:", 'Proprietaire'),
    (U_, "        L = [c for n in noms for c in etat.get(n, {}).get('sources', [])]\n", "        L = []\n", 'Proprietaire'),
    (U_, "L += [p.text or '' for p in ET.parse(x).iter('path')]", "ET.parse(x)", 'Proprietaire'),
    (U_, "            L += [p for (p,) in con.execute(\"select strPath from path where strContent<>''\")]\n", "            pass\n", 'Proprietaire'),
    (U_, "    except Exception:\n        return True\n    return any(c.rstrip", "    except Exception:\n        return False\n    return any(c.rstrip", 'Proprietaire'),
    (U_, "        raison = copies_refusees(label, chemin, v, etat)\n        if raison:\n            return raison\n", "", 'Proprietaire'),
    (U_, "    return 'il est en lecture seule' if s.f_flag & os.ST_RDONLY else ''", "    return ''", 'Question'),
    (U_, "norm(e.name) != 'films'", "False", 'Question'),
    (U_, "        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)\n        return ''\n", "        raise OSError\n", 'PendantUneCopie'),
    (U_, "        except (OSError, ValueError, KeyError, TypeError):\n            autre = ''\n", "        except (OSError, ValueError, KeyError, TypeError):\n            autre = 'x'\n", 'PendantUneCopie'),
    (U_, "autre.lower() != vid.lower()", "False", 'PendantUneCopie'),
    (U_, "    if copie_en_cours(vid):  ", "    if False:  ", 'PendantUneCopie'),
    (U_, "        if copie():\n", "        if False:\n", 'PendantUneCopie'),
    (U_, "lambda: garde_kodi() or copie_en_cours(q['vid'])", "garde_kodi", 'PendantUneCopie'),
    (U_, "        elif demander and not question:\n", "        elif not question:\n", 'Vide'),
    (U_, "and 'jeton' not in q and label in a_scanner and label in now:\n                    continue", "and 'jeton' not in q and label in a_scanner and label in now:\n                    pass", 'Question'),
    (U_, "and 'jeton' not in q and label in a_scanner and label in now:\n                    continue", "and 'jeton' not in q and label in a_scanner and label in now:\n                    break", 'Question'),
    (U_, " and not copies_possibles(label, chemin, vid, v, etat):", ":", 'Vide'),
    (U_, "        if rep['statut'] == 'refus':\n            noter", "        if False:\n            noter", 'Question'),
    (U_, "            if rep and rep['statut'] != 'sans-reponse':\n                noter_copies", "            if False:\n                noter_copies", 'Question'),
    (U_, "        if copies:\n            noter_copies(", "        if False:\n            noter_copies(", 'Question'),
    (U_, "            if v is None or v.get('copies') is not True:\n", "            if v is None:\n", 'Proprietaire'),
    (U_, "                v['statut'] = 'choix'\n", "                pass\n", 'Choix'),
    (U_, "etat, disques_presents(), ecrire=False)[0]:\n        return 'il porte", "etat, disques_presents(), ecrire=False) == 0:\n        return 'il porte", 'Vide'),
    (U_, "            if question or plan is None or plan[0]:\n", "            if False:\n", 'Choix'),
    (U_, "statut=regle or 'connu', copies=True", "copies=True", 'Vide Choix'),
    (U_, "    if copies:\n        print(COPIES_EFFACEES)\n", "    if False:\n        print(COPIES_EFFACEES)\n", 'Choix'),
    (U_, "        notifier(f'Disque « {label} »', COPIES_EFFACEES)\n", "", 'Choix'),
    (U_, "                noter(disques_lire(etat), vid, label, **champs)", "                noter(d, vid, label, **champs)", 'Choix'),
    (U_, "        fcntl.flock(_registre[1], fcntl.LOCK_EX)\n", "", 'Choix'),
    (U_, "    if len(ici) != 1:\n        return 'ce disque n\\'est pas branché'\n", "    if not ici:\n        return ''\n", 'Choix'),
    (Q_, "preselect=0))", "preselect=1))", 'Question.test_oui'),
    (Q_, "'ok' if n == 1 else 'refus'), {}\n    if len", "'refus' if n == 1 else 'ok'), {}\n    if len", 'Question'),
    (Q_, "return None if garde.raison or time.monotonic() - debut >= delai - 0.5 else r", "return r", 'Question'),
    (Q_, "        if self.dem.get('genre') == 'copies' and xbmcgui", "        if False and xbmcgui", 'Question'),
]


def mutations():
    from concurrent.futures import ThreadPoolExecutor
    def une(m):
        f, a, b, essais = m
        with tempfile.TemporaryDirectory(prefix='copies-mut-') as T:
            shutil.copytree(KIT, T + '/kit', ignore=shutil.ignore_patterns('__pycache__')); g = T + '/kit/' + f; s = open(g, encoding='utf-8').read()
            if s.count(a) != 1: return 'TEXTE TROUVÉ %d FOIS' % s.count(a), m, ''
            open(g, 'w', encoding='utf-8').write(s.replace(a, b)); r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '-f'] + essais.split(), env=dict(os.environ, DN_KIT=T + '/kit'), capture_output=True, text=True)
            v = re.search(r'^(?:FAIL|ERROR): (\S+)', r.stderr, re.M); return ('vue' if r.returncode and v and 'Loader' not in r.stderr else 'RATÉE'), m, v and v.group(1)
    with ThreadPoolExecutor(6) as p: R = list(p.map(une, MUTATIONS))
    for i, r in enumerate(R, 1): print('%2d %-6s %s : %s  %s' % (i, r[0], r[1][0], ' '.join(r[1][1].split())[:90], r[2]))
    n = sum(r[0] != 'vue' for r in R); print('%d mutations, %d ratée(s)' % (len(R), n)); return 1 if n else 0


if __name__ == '__main__':
    if '--mutations' in sys.argv: sys.exit(mutations())
    unittest.main(warnings='ignore')
