#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# La fabrication des unités TrueHD et des métadonnées d'objets (pack, obj, oamd, evo, unit) est reprise de Moonlight (Skolven),
# commit 95dacb0 (version 4.4.0), tools/test_stage.py, réécrite en fonctions lisibles pour Stack-Media (dv-atmos-station-20261231).
"""Essais hors ligne de scripts/qualite/lumiere-atmos.py et atmos_oamd.py (chantier dv-atmos-station-20261231). Aucun vrai film, aucun
service réel : titres inventés, RPU factices (dovi_tool generate), unités TrueHD fabriquées, faux Radarr, fausses gardes, fausse horloge,
sorties dans un dossier temporaire. Un essai de bout en bout lance le vrai conteneur de sonde (réseau coupé) sur un petit MKV fabriqué
ici (2 s, 128 x 128, RPU injecté, TrueHD sans Atmos) ; il est sauté si docker, l'image de sonde ou mkvmerge manquent."""
import base64, datetime, importlib.util, io, json, os, shutil, subprocess, sys, tempfile

TMP = tempfile.mkdtemp(prefix='lumiere-atmos-test-')
os.environ['LUMIERE_ATMOS_SORTIE'] = TMP + '/sortie'
os.environ['LUMIERE_ATMOS_SAUVE'] = TMP + '/sauve'
os.environ['DVCM_INVENTAIRE'] = TMP + '/dv-cm.json'
os.environ['DVCM_SAUVE'] = TMP + '/sauve-dvcm'
os.environ['LUMIERE_ATMOS_VERROU_KODI'] = TMP + '/KODI-VERROU'
ICI = os.path.dirname(os.path.abspath(__file__))
QUALITE = os.path.join(ICI, '..', 'qualite')
sys.path.insert(0, QUALITE)
spec = importlib.util.spec_from_file_location('lumiere_atmos', os.path.join(QUALITE, 'lumiere-atmos.py'))
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)
# lumiere-atmos-retour-essai-20270102 : tout l'essai reste hors du vrai système, même si un refus horaire venait à manquer.
M.ETC_SYSTEMD = tempfile.mkdtemp(prefix='lumiere-atmos-etc-')
M.SYSTEMCTL = lambda *a: None
import atmos_oamd as A    # noqa: E402
# Aucune mesure de la station : sans ceci, une vraie lecture (media-samba…) arrêtait la sonde d'essai et l'essai devenait rouge selon l'heure.
M.DV.lecture_en_cours = lambda *a, **k: None
DOVI = M.Q.DOVI_TOOL
echecs = []


def ok(cond, nom):
    print(('ok    ' if cond else 'ECHEC ') + nom)
    if not cond:
        echecs.append(nom)


def heure(h, m=0, jour=31):
    return datetime.datetime(2026, 12, jour, h, m)


# ------------------------------------------------------------------ fabrication (reprise de Moonlight, tools/test_stage.py)
def pack(*champs):
    s = ''.join(format(v, '0%db' % n) for v, n in champs)
    s += '0' * (-len(s) % 8)
    return int(s, 2).to_bytes(len(s) // 8, 'big')


def obj(x=None, y=0, z=0, gain=0, haut=1, fixe=False):
    if x is None:
        return [(1, 1), (0, 1)]                                       # objet muet
    f = [(0, 1), (gain, 2), (1, 1)]
    return f + ([] if fixe else [(x, 6), (y, 6), (haut, 1), (z, 4), (0, 1), (0, 3), (1, 1), (1, 2), (31, 5), (0, 1), (0, 1)]) + [(0, 1)]


def oamd(objs, lfe=True):
    lignes = ([obj(0, fixe=True)] if lfe else []) + objs
    f = [(0, 2), (len(lignes) - 1, 5), (1, 1), (int(lfe), 1), (0, 1), (1, 4), (1, 4), (15, 4), (0, 1), (0, 1), (0, 2), (0, 3), (0, 6), (0, 2), (1, 1)]
    return pack(*(f + [b for l in lignes for b in l]))


def evo(p, k=11):
    return pack((0, 2), (0, 3), (k, 5), (0, 4), (1, 1), (len(p), 8), (0, 1), *[(b, 8) for b in p], (0, 5), (0, 2), (0, 2))


def unite(p=None, sync=False):
    e = evo(p) if p else b''
    e += b'' if len(e) % 2 else b'\0'
    place = len(e) + 3
    extra = bytes([0xC0 | place // 2 >> 8, place // 2 & 255, len(e) >> 8, len(e) & 255]) + e + b'\0' if p else b''
    tete = A.SYNC + b'\0' * 4 + b'\xb7\x52\x10\0' + b'\0' * 4 + b'\x20' + b'\0' * 11 if sync else b''
    corps = tete + b'\x20\x04\x20\x08' + b's' * 16 + extra
    n = (len(corps) + 4) // 2
    return bytes([0xF0 | n >> 8, n & 255, 0, 0]) + corps


def piste(secondes, positions):
    """Piste TrueHD fabriquée : 1 200 unités par seconde, une position OAMD dans chaque unité ; positions(unité) -> liste d'objets."""
    return b''.join(unite(oamd(positions(u)), sync=(u % 128 == 0)) for u in range(int(secondes * 1200)))


# ------------------------------------------------------------------ 1. heures : de nuit seulement, jamais de 02:30 à 04:45
ok(M.refus_horaire(heure(2, 30)) and 'chaîne de nuit' in M.refus_horaire(heure(2, 30)), '02:30 refusé (compris)')
ok(M.refus_horaire(heure(2, 29)) is None, '02:29 accepté (nuit)')
ok(M.refus_horaire(heure(4, 44)) is not None and M.refus_horaire(heure(4, 45)) is None, '04:44 refusé, 04:45 accepté (exclu)')
ok(M.refus_horaire(heure(4, 44), jour=True) is not None, 'plage interdite même avec --jour')
ok(M.refus_horaire(heure(23, 0)) is None and M.refus_horaire(heure(6, 59)) is None, '23:00 et 06:59 : nuit')
ok(M.refus_horaire(heure(7, 0)) is not None and M.refus_horaire(heure(12, 0)) is not None, '07:00 et midi refusés sans --jour')
ok(M.refus_horaire(heure(12, 0), jour=True) is None, 'midi accepté avec --jour (une mesure)')
ok(M.limite_effective(heure(23, 40), '00:20') == datetime.datetime(2027, 1, 1, 0, 20),
   '--jusqua 00:20 lancé à 23:40 : arrêt le lendemain à 00:20')
ok(M.limite_effective(heure(1, 0)) == heure(2, 30), 'sans --jusqua à 01:00 : arrêt à 02:30')
ok(M.limite_effective(heure(1, 0), '03:30') == heure(2, 30), '--jusqua 03:30 ne franchit pas 02:30')
ok(M.limite_effective(heure(5, 0)) == heure(7, 0) and M.limite_effective(heure(5, 0), '06:00') == heure(6, 0), 'après 04:45 : fin de nuit 07:00 ou --jusqua')
ok(M.limite_effective(heure(12, 0), jour=True) == datetime.datetime(2027, 1, 1, 2, 30), '--jour : seule la plage interdite borne')

# ------------------------------------------------------------------ 2. lumière : PQ et courbe sur un RPU factice réel
ok(abs(M.pq_nits(4095) - 10000) < 1 and M.pq_nits(0) == 0, 'PQ : 0 -> 0 nit, 4095 -> 10 000 nits')
ok(95 < M.pq_nits(2081) < 105 and 950 < M.pq_nits(3079) < 1050, 'PQ : 2081 ≈ 100 nits, 3079 ≈ 1 000 nits')
gen = {'cm_version': 'V40', 'profile': '8.1', 'length': 96,
       'level6': {'max_display_mastering_luminance': 1000, 'min_display_mastering_luminance': 1, 'max_content_light_level': 1000,
                  'max_frame_average_light_level': 400},
       'shots': [{'start': 0, 'duration': 48, 'metadata_blocks': [{'Level1': {'min_pq': 0, 'max_pq': 2081, 'avg_pq': 1229}}]},
                 {'start': 48, 'duration': 36, 'metadata_blocks': [{'Level1': {'min_pq': 0, 'max_pq': 3079, 'avg_pq': 2081}}]},
                 {'start': 84, 'duration': 12, 'metadata_blocks': [{'Level1': {'min_pq': 0, 'max_pq': 3696, 'avg_pq': 2081}}]}]}
json.dump(gen, open(TMP + '/gen.json', 'w'))
subprocess.run([DOVI, 'generate', '-j', TMP + '/gen.json', '-o', TMP + '/rpu.bin'], check=True, capture_output=True)
subprocess.run([DOVI, 'export', '-i', TMP + '/rpu.bin', '-l', 'level1=' + TMP + '/l1.csv'], check=True, capture_output=True)
CSV = open(TMP + '/l1.csv').read()
L = M.courbe(CSV, 24.0)
ok(L and L['images'] == 96 and len(L['pointe']) == 4 and len(L['moyenne']) == 4, 'courbe : 96 images à 24 i/s = 4 points (un par seconde)')
ok(L and 95 < L['pointe'][0] < 105 and 950 < L['pointe'][2] < 1050, 'pointe par seconde lue dans L1 (100 puis 1 000 nits)')
ok(L and L['pointe'][3] > 3000 and L['pointe_max'] == L['pointe'][3], 'pointe de la seconde = la plus haute de ses images (plan de 0,5 s à 4 000 nits)')
ok(L and 90 < L['moyenne'][2] < 110, 'moyenne de la seconde (L1 avg)')
ok(M.courbe('frame,min_pq,max_pq,avg_pq\n', 24.0) is None, 'CSV sans image : pas de courbe')

# ------------------------------------------------------------------ 3. Atmos : objets lus dans des unités fabriquées, sans son décodé
P1 = oamd([obj(0, 0), obj(62, 31, 15), obj(31, 62, 15, haut=0), obj()])
o, lits = A.objects(P1)
ok(o == [(0., 0., 0., 0, 1.), (1., .5, 1., 0, 1.), (.5, 1., -1., 0, 1.), None] and lits == [3], 'objets : positions, objet muet, canal des graves à part')
def bouge(u):
    k = (u // 600) % 4                      # change toutes les 0,5 s
    return [obj(k * 20, 31, 15), obj(62 - k * 20, 0, 7), obj()]
DATA = piste(2, bouge)
out = io.StringIO()
A.principal(['--flux', '1200'], io.BytesIO(DATA), out)
tete, b64 = out.getvalue().splitlines()
tete = json.loads(tete); octets = base64.b64decode(b64)
ok(tete['unites'] == 2400 and tete['objets'] == 3 and tete['releves'] == 20 and tete['positions'] == 20,
   '2 s de piste : 2 400 unités, 3 objets, 20 relevés (10 par seconde), une position analysée par relevé')
ok(len(octets) == 20 * 3 * 3, 'relevés : 3 octets par objet')
ok(octets[0:3] == bytes((0, 125, 250)) and octets[6:9] == bytes((255, 255, 255)), 'x, y, z sur un octet (0 à 250) ; muet = 255')
ok(octets[5 * 9:5 * 9 + 3] == bytes((round(20 / 62 * 250), 125, 250)), 'relevé de 0,5 s : la nouvelle position')
morceaux = io.BytesIO(DATA)
class Lent:
    def read(self, n):
        return morceaux.read(777)
out2 = io.StringIO()
A.principal(['--flux', '1200'], Lent(), out2)
ok(out2.getvalue() == out.getvalue(), 'piste lue par morceaux quelconques : même résultat')
out3 = io.StringIO()
A.principal(['--flux', '1200'], io.BytesIO(b'\0' * 5000 + os.urandom(3000)), out3)
ok(json.loads(out3.getvalue().splitlines()[0])['positions'] == 0, 'octets quelconques : aucune position, aucune erreur')
appels = []
vrai = A.objects
A.objects = lambda b: appels.append(1) or vrai(b)
A.principal(['--flux', '1200'], io.BytesIO(DATA), io.StringIO())
A.objects = vrai
ok(len(appels) == 20, 'filtre : 20 analyses pour 2 400 unités (le reste est seulement découpé)')
R = A.Releves(1200, 10, 16)
R.ajouter(0, [(1.0, 0.0, -0.5, 0, 0)]); R.finir(1200)
ok(R.paquet()[:3] == bytes((250, 0, 0)) and len(R.paquet()) == 30, 'z sous le sol ramené à 0 ; position tenue jusqu’au relevé suivant')

# ------------------------------------------------------------------ 4. analyse d'une sortie de sonde reconstituée
def entete(audio=True):
    s = [{'index': 0, 'codec_type': 'video', 'codec_name': 'hevc', 'avg_frame_rate': '24/1', 'start_time': '0.000000'}]
    if audio:
        s.append({'index': 1, 'codec_type': 'audio', 'codec_name': 'truehd', 'sample_rate': '48000', 'start_time': '0.000000'})
    return json.dumps({'streams': s, 'format': {'duration': '2.000', 'start_time': '0.000000'}})
def sortie(rc=0, audio=True, csv=CSV, atm=None):
    s = '=====ENTETE\n' + entete(audio) + '\n=====PISTES video=1 truehd=' + ('1' if audio else '-') + ' unites_s=1200\n'
    s += f'=====FFMPEG {rc} \n=====LECTURE 3\n=====L1 rc=0\nSummary:\n Frames: 96\n=====CSV\n' + csv
    if audio:
        s += '=====ATMOS rc=0 \n' + (atm if atm is not None else out.getvalue())
    return s + '=====FIN\n'
r = M.analyser(sortie())
ok(r['erreur'] is None and r['lumiere'] and r['atmos'] and r['atmos']['objets'] == 3 and r['lecture_s'] == 3, 'sonde complète : lumière et sons')
ok(len(r['atmos']['octets']) == 180 and r['atmos']['piste'] == 1, 'octets des relevés et numéro de piste')
r2 = M.analyser(sortie(rc=1))
ok(r2['erreur'] and r2['lumiere'] is None and r2['atmos'] is None, 'ffmpeg en échec : rien gardé (le film sera retenté)')
r3 = M.analyser(sortie(audio=False))
ok(r3['atmos'] is None and r3['atmos_raison'] == 'pas de piste TrueHD' and r3['lumiere'], 'sans TrueHD : lumière seule')
r4 = M.analyser(sortie(atm=out3.getvalue()))
ok(r4['atmos'] is None and r4['atmos_raison'] == 'TrueHD sans objets Atmos', 'TrueHD sans objets : raison dite')
ok(M.analyser('')['erreur'] and M.analyser('ERREUR lecture\nx')['erreur'], 'sortie vide ou illisible : erreur')

# ------------------------------------------------------------------ 5. écriture : tranches, index, remplacement d'un fichier
RAC = TMP + '/ecrit'
idx = {'films': {}}
c1 = {'cle': 'radarr:11:1000', 'chemin': '/data/trident/films/Film Inventé (2031)/Film Inventé.mkv', 'titre': 'Film Inventé', 'annee': 2031,
      'radarr_id': 7, 'tmdb_id': 999001, 'fichier_id': 11, 'taille': 1000, 'provenance': 'Trident', 'dv': True, 'atmos': True}
long = io.StringIO()
A.principal(['--flux', '1200'], io.BytesIO(piste(65, bouge)), long)
rl = M.analyser(sortie(atm=long.getvalue()))
e = M.enregistrer(idx, c1, rl, RAC); M.ecrire_index(idx, RAC)
ok(e['lumiere']['fichier'] == 'lumiere/r7-f11.json' and os.path.exists(RAC + '/lumiere/r7-f11.json'), 'courbe écrite : lumiere/<id>.json')
ai = json.load(open(RAC + '/atmos/r7-f11/index.json'))
tailles = [os.path.getsize(RAC + '/atmos/r7-f11/%04d.bin' % k) for k in range(ai['tranches'])]
ok(ai['tranches'] == 3 and tailles == [300 * 9, 300 * 9, 50 * 9], '65 s : 3 tranches de 30 s (300 relevés x 3 objets x 3 octets), la dernière partielle')
ok(json.load(open(RAC + '/index.json'))['films']['radarr:11:1000']['chemin_hote'].startswith('/srv/media/trident/Films/'),
   'index : chemin de la station (celui de reperes.VERS_STATION)')
ok(not [x for x in os.listdir(RAC + '/atmos') if x.startswith('.')], 'aucun dossier temporaire laissé')
ok(oct(os.stat(RAC + '/atmos/r7-f11/0000.bin').st_mode)[-3:] == '644', 'sorties lisibles par la page (644)')
c2 = dict(c1, cle='radarr:12:2000', fichier_id=12, taille=2000)
M.enregistrer(idx, c2, rl, RAC)
ok(list(idx['films']) == ['radarr:12:2000'] and not os.path.exists(RAC + '/atmos/r7-f11') and not os.path.exists(RAC + '/lumiere/r7-f11.json'),
   'fichier remplacé (même film) : anciennes sorties retirées')

# ------------------------------------------------------------------ 6. choix : locaux seulement, déjà calculé pas refait, AllDebrid borné
def film(i, titre, prov, dv=True, at=True, taille=50e9):
    return {'cle': f'radarr:{i}:{int(taille)}', 'chemin': f'/data/library/films/{titre}.mkv', 'titre': titre, 'annee': 2030, 'radarr_id': i,
            'tmdb_id': i, 'fichier_id': i, 'taille': taille, 'provenance': prov, 'dv': dv, 'atmos': at, 'nom_origine': ''}
CANDS = [film(1, 'Zèbre Lunaire', 'Trident'), film(2, 'Abeille Polaire', 'débrideur'), film(3, 'Castor Austral', 'pool', at=False),
         film(4, 'Dauphin Nocturne', 'Trident', dv=False), film(5, 'Écureuil Boréal', 'Trident')]
ch = M.a_faire(CANDS, {'films': {}}, 10)
ok([c['radarr_id'] for c in ch] == [5, 1, 3, 4], 'locaux seulement ; les deux, puis Dolby Vision, puis Atmos')
ok(2 in [c['radarr_id'] for c in M.a_faire(CANDS, {'films': {}}, 10, avec_debrideur=True)], '--avec-debrideur : AllDebrid admis (en dernier)')
fait = {'films': {'radarr:5:50000000000': {'date': '2026-12-30 01:00:00'}, 'radarr:1:50000000000': {'date': '2026-12-01 01:00:00', 'erreur': 'x'},
                  'radarr:3:50000000000': {'date': '2026-12-30 01:00:00', 'erreur': 'x'}}}
ok([c['radarr_id'] for c in M.a_faire(CANDS, fait, 10, maintenant=heure(1))] == [1, 4], 'déjà calculé : pas refait ; échec retenté après 7 jours seulement')
ok(len(M.a_faire(CANDS, {'films': {}}, 2)) == 2, '--n borne le lot')
ENORME = [film(6, 'Fourmi Géante', 'débrideur', taille=900e9)]
ok([c['radarr_id'] for c in M.a_faire(ENORME, {'films': {}}, 10)] == [] and [c['radarr_id'] for c in M.a_faire(ENORME, {'films': {}}, 10, True)] == [6],
   'AllDebrid : exclu par défaut, admis avec --avec-debrideur')
ok(not any(hasattr(M, x) for x in ('SEUIL_DEBRID_O', 'refus_debrid', 'lectures_debrid_24h')) and '150 Go' not in open(M.__file__).read(),
   'aucun seuil AllDebrid (critère levé le 31/12)')
ok(M.atmos_annonce({}, {'image': {'audio': [{'format': 'Dolby TrueHD with Dolby Atmos', 'objets': True}]}}), 'Atmos lu dans la fiche image')
ok(M.atmos_annonce({'mediaInfo': {'audioCodec': 'TrueHD Atmos'}}) and not M.atmos_annonce({'mediaInfo': {'audioCodec': 'EAC3'}}), 'Atmos lu dans Radarr')
radarr = [{'id': 7, 'title': 'Film Inventé', 'year': 2031, 'tmdbId': 1, 'hasFile': True,
           'movieFile': {'id': 11, 'size': 10, 'path': '/data/trident/films/X/x.mkv', 'sceneName': 'X.2031.2160p.UHD.BluRay.REMUX.DV.HDR.TrueHD.Atmos.7.1',
                         'mediaInfo': {'videoDynamicRangeType': 'DV HDR10'}}},
          {'id': 8, 'title': 'Sans Rien', 'hasFile': True, 'movieFile': {'id': 12, 'size': 10, 'path': '/data/trident/films/Y/y.mkv', 'mediaInfo': {}}},
          {'id': 9, 'title': 'Pas De Fichier', 'hasFile': False}]
cs = M.candidats(radarr, {})
ok(len(cs) == 1 and cs[0]['dv'] and cs[0]['atmos'] and cs[0]['cle'] == 'radarr:11:10', 'candidats : films DV ou Atmos avec fichier (faux Radarr)')

# ------------------------------------------------------------------ 7. sonde : lecture seule, copie sans réencodage, nice et ionice
cmd = M.commande_sonde('/data/trident/films/X/x.mkv', True, True, 'nom-essai')
vols = [cmd[i + 1] for i, x in enumerate(cmd) if x == '-v']
ok(all(v.split(':')[2].startswith('ro') for v in vols), 'tous les montages en lecture seule (médias, dovi_tool, atmos_oamd.py)')
ok('--read-only' in cmd and cmd[cmd.index('--network') + 1] == 'none' and 'ALL' in cmd, 'conteneur sans réseau, racine en lecture seule, sans droits')
ok(cmd[cmd.index('--entrypoint') + 1] == 'nice' and cmd[cmd.index('--entrypoint') + 3:cmd.index('--entrypoint') + 8] == ['-n', '19', 'ionice', '-c', '3'],
   'nice 19 et ionice idle pour tout le conteneur')
ffm = [l for l in M.SCRIPT.splitlines() if l.strip().startswith('O="$O')]
ok(len(ffm) == 2 and all(' copy ' in l for l in ffm), 'ffmpeg : vidéo et TrueHD COPIÉES (-c copy), aucun encodeur')
ok(not any(x in M.SCRIPT for x in ('libx', '-c:a ', '-crf', '-b:v', '-b:a', 'truehd -strict')), 'aucun réencodage dans la sonde')
class FauxPopen:
    def __init__(self, *a, **k):
        self.tue = False
    def wait(self, timeout=None):
        if self.tue:
            return -9
        raise subprocess.TimeoutExpired('docker', timeout)
    def kill(self):
        self.tue = True
class Horloge2:
    def __init__(self):
        self.t = 0.0
    def __call__(self):
        self.t += 5
        return self.t
tue = []
ok(M.sonder(c1, 30, lancer=FauxPopen, tuer=lambda c, **k: tue.append(c), veille=None, pas=0.01, horloge=Horloge2()) is None
   and [x[:2] for x in tue][:2] == [['docker', 'kill'], ['docker', 'rm']] and tue[0][2].startswith('lumiere-atmos-'),
   'délai dépassé : conteneur NOMMÉ tué puis retiré (kill, rm -f), titre repris plus tard')
tue.clear(); appels_v = []
def veille2():
    appels_v.append(1)
    return 'lecture en cours (media-samba : 3.0 Mo/s)' if len(appels_v) >= 3 else None
try:
    M.sonder(c1, 3600, lancer=FauxPopen, tuer=lambda c, **k: tue.append(c), veille=veille2, pas=0.01)
    leve = False
except M.LectureDemarree:
    leve = True
ok(leve and len(appels_v) == 3 and [x[:2] for x in tue][:2] == [['docker', 'kill'], ['docker', 'rm']],
   'garde relue pendant la sonde : lecture qui démarre -> conteneur tué et retiré')
cmd2 = M.commande_sonde('/data/x.mkv', True, True, 'lumiere-atmos-essai')
ok('--init' in cmd2 and cmd2[cmd2.index('--label') + 1] == 'media.lumiere-atmos=1' and cmd2[cmd2.index('--name') + 1] == 'lumiere-atmos-essai',
   'conteneur : --init (tini relaie les signaux), étiquette et nom')
ok(M.VEILLE_PAS_S == 10, 'garde relue toutes les 10 s (+ 4 s de mesure)')
open(TMP + '/KODI-VERROU', 'w').write('essai')
ok(M.verrou_kodi() and M.veille_lecture().startswith('KODI-VERROU'), 'KODI-VERROU vu par la garde')
os.remove(TMP + '/KODI-VERROU')
unite = open(os.path.join(ICI, '..', 'media-lumiere-atmos.service')).read()
post = [l for l in unite.splitlines() if l.startswith('ExecStopPost=')]
ok(len(post) == 1 and 'label=media.lumiere-atmos=1' in post[0] and 'name=^lumiere-atmos-' in post[0] and 'docker rm -f' in post[0]
   and 'SuccessExitStatus=75 130 143' in unite, 'unité préparée : ExecStopPost de secours limité à l’étiquette ET au préfixe')

# ------------------------------------------------------------------ 8. principal : gardes, heures, déjà calculé, rien sur le média
MEDIA = TMP + '/media'
os.makedirs(MEDIA)
open(MEDIA + '/Zèbre Lunaire.mkv', 'wb').write(b'faux film' * 100)
avant = open(MEDIA + '/Zèbre Lunaire.mkv', 'rb').read()
class Horloge:
    def __init__(self, t, pas=0):
        self.t, self.pas = t, pas
    def __call__(self):
        x = self.t
        self.t += datetime.timedelta(minutes=self.pas)
        return x
lus = []
def fausse_sonde(c, delai):
    lus.append(c['radarr_id'])
    return sortie(atm=out.getvalue())
def lancer(args, t, gardes=lambda: None, sonde=fausse_sonde, cands=None):
    lus.clear()
    return M.principal(args, maintenant=t, sonde=sonde, cands_de=lambda: CANDS if cands is None else cands, gardes=gardes, dormir=lambda s: None)
ok(lancer(['--appliquer'], Horloge(heure(2, 30))) == 0 and lus == [], '02:30 : refus, code 0, rien lu')
ok(lancer(['--retour', '--appliquer'], Horloge(heure(3, 0))) == 0 and lus == [], 'retour lui aussi refusé de 02:30 à 04:45')
ok(lancer(['--appliquer'], Horloge(heure(14, 0))) == 0 and lus == [], 'de jour : refus, rien lu')
ok(lancer(['--appliquer', '--jour'], Horloge(heure(14, 0))) == 2, '--jour sans --fichier : usage')
ok(lancer([], Horloge(heure(1, 0))) == 2, 'sans mode : usage (aucune action)')
ok(lancer(['--simuler'], Horloge(heure(14, 0))) == 0 and lus == [], '--simuler (plan) : aucune lecture de média')
ok(lancer(['--simuler', '--lire'], Horloge(heure(1, 0))) == 0 and lus == [5, 1, 3, 4] and not os.path.exists(TMP + '/sortie/index.json'),
   '--simuler --lire : lit, n’écrit rien')
ok(lancer(['--appliquer'], Horloge(heure(1, 0))) == 0 and lus == [5, 1, 3, 4], '--appliquer de nuit : les 4 films locaux')
I = json.load(open(TMP + '/sortie/index.json'))
ok(len(I['films']) == 4 and I['dernier_passage']['faits'] == 4 and 'lisez_moi' in I, 'index écrit (4 films, dernier passage)')
ok(lancer(['--appliquer'], Horloge(heure(1, 30))) == 0 and lus == [], 'deuxième nuit : rien n’est refait')
ok(open(MEDIA + '/Zèbre Lunaire.mkv', 'rb').read() == avant, 'fichier de média inchangé')
os.rename(TMP + '/sortie', TMP + '/sortie-1')
open(TMP + '/KODI-VERROU', 'w').write('essai')
ok(lancer(['--appliquer'], Horloge(heure(1, 0))) == 0 and lus == [], 'KODI-VERROU avant un film : passage arrêté, rien lu')
os.remove(TMP + '/KODI-VERROU')
def demarre(c, d):
    lus.append(c['radarr_id'])
    raise M.LectureDemarree('lecture en cours (media-samba : 3.0 Mo/s)')
ok(lancer(['--appliquer'], Horloge(heure(1, 0)), sonde=demarre) == 0 and lus == [5] and not json.load(open(TMP + '/sortie/index.json'))['films'],
   'lecture qui démarre pendant un film : rien écrit, film laissé à faire, passe arrêtée')
shutil.rmtree(TMP + '/sortie', ignore_errors=True)
# KODI-VERROU (tâche courte) pendant un film : film arrêté, rien gardé, attente puis reprise avec le suivant
VK = TMP + '/KODI-VERROU'
attentes = []
def verrou_pendant(c, d):
    lus.append(c['radarr_id'])
    if c['radarr_id'] == 5:
        open(VK, 'w').write('scan')
        raise M.LectureDemarree(M.verrou_kodi())
    return sortie(atm=out.getvalue())
def dormir_libere(sec):
    if os.path.exists(VK):
        attentes.append(sec)
        if len(attentes) == 3:
            os.remove(VK)
lus.clear()
rc = M.principal(['--appliquer'], maintenant=Horloge(heure(1, 0)), sonde=verrou_pendant, cands_de=lambda: CANDS, gardes=lambda: None, dormir=dormir_libere)
F = json.load(open(TMP + '/sortie/index.json'))['films']
ok(rc == 0 and lus == [5, 1, 3, 4] and attentes == [10, 10, 10] and 'radarr:5:50000000000' not in F and len(F) == 3,
   'KODI-VERROU pendant un film : rien gardé de ce film, verrou relu toutes les 10 s, reprise avec le film suivant')
ok([c['radarr_id'] for c in M.a_faire(CANDS, {'films': F}, 10)] == [5], 'KODI-VERROU : le film interrompu reste à faire')
shutil.rmtree(TMP + '/sortie', ignore_errors=True); attentes.clear()
lus.clear()
rc = M.principal(['--appliquer'], maintenant=Horloge(heure(1, 0)), sonde=verrou_pendant, cands_de=lambda: CANDS, gardes=lambda: None,
                 dormir=lambda sec: attentes.append(sec) if os.path.exists(VK) else None)
ok(rc == 0 and lus == [5] and attentes == [10] * 12 and not json.load(open(TMP + '/sortie/index.json'))['films'],
   'KODI-VERROU qui reste pris : 2 min d’attente au plus (12 x 10 s), puis passe arrêtée')
shutil.rmtree(TMP + '/sortie', ignore_errors=True); attentes.clear()
os.path.exists(VK) and os.remove(VK)
lus.clear()
rc = M.principal(['--appliquer', '--jusqua', '01:30'], maintenant=Horloge(heure(1, 0), pas=10), sonde=verrou_pendant, cands_de=lambda: CANDS,
                 gardes=lambda: None, dormir=lambda sec: attentes.append(sec) if os.path.exists(VK) else None)
ok(rc == 0 and lus == [5] and len(attentes) < 12, 'KODI-VERROU : l’attente s’arrête à l’heure limite (--jusqua)')
os.remove(VK)
shutil.rmtree(TMP + '/sortie', ignore_errors=True); attentes.clear()
def lecture_pendant(c, d):
    lus.append(c['radarr_id'])
    raise M.LectureDemarree('lecture en cours (media-samba : 3.0 Mo/s)')
lus.clear()
rc = M.principal(['--appliquer'], maintenant=Horloge(heure(1, 0)), sonde=lecture_pendant, cands_de=lambda: CANDS, gardes=lambda: None,
                 dormir=lambda sec: attentes.append(sec))
ok(rc == 0 and lus == [5] and attentes == [], 'vraie lecture de film pendant un calcul : passe arrêtée sans attendre')
open(VK, 'w').write('scan'); vrai_lec = M.DV.lecture_en_cours
M.DV.lecture_en_cours = lambda: 'lecture en cours (media-samba : 3.0 Mo/s)'
ok(M.veille_lecture().startswith('lecture en cours'), 'lecture et verrou ensemble : la lecture l’emporte (passe arrêtée)')
M.DV.lecture_en_cours = vrai_lec; os.remove(VK)
shutil.rmtree(TMP + '/sortie', ignore_errors=True); attentes.clear()
lus.clear(); open(VK, 'w').write('scan')
def dormir_avant(sec):
    attentes.append(sec)
    if len(attentes) == 2 and os.path.exists(VK):
        os.remove(VK)
rc = M.principal(['--appliquer', '--n', '1'], maintenant=Horloge(heure(1, 0)), sonde=fausse_sonde, cands_de=lambda: CANDS, gardes=lambda: None, dormir=dormir_avant)
ok(rc == 0 and lus == [5] and attentes[:2] == [10, 10], 'KODI-VERROU avant un film, libéré en 20 s : le film est lu')
shutil.rmtree(TMP + '/sortie', ignore_errors=True)
ok(lancer(['--appliquer'], Horloge(heure(1, 0)), gardes=lambda: 'lecture en cours (media-samba : 4.0 Mo/s)') == 0 and lus == [],
   'lecture en cours (deux fois) : passage arrêté, rien lu')
g = iter(['transfert ou lecture de fond en cours (media-integrite)', None] + [None] * 10)
ok(lancer(['--appliquer', '--n', '1'], Horloge(heure(1, 0)), gardes=lambda: next(g)) == 0 and lus == [5], 'transfert en cours : attente bornée puis lecture')
shutil.rmtree(TMP + '/sortie', ignore_errors=True)
PETITS = [dict(c, taille=20e9, cle=c['cle'] + 'p') for c in CANDS]
ok(lancer(['--appliquer'], Horloge(heure(2, 0), pas=20), cands=PETITS) == 0 and lus == [5], 'heure qui avance : un film à 02:20, rien ne commence à 02:30 ni après')
shutil.rmtree(TMP + '/sortie', ignore_errors=True)
ok(lancer(['--appliquer', '--jusqua', '01:05'], Horloge(heure(1, 0))) == 0 and lus == [], '--jusqua : film trop long pour le temps restant, remis')
shutil.rmtree(TMP + '/sortie', ignore_errors=True)
ok(lancer(['--appliquer'], Horloge(heure(1, 0)), sonde=lambda c, d: lus.append(c['radarr_id'])) == 0 and lus == [5]
   and not os.path.exists(TMP + '/sortie/lumiere'), 'arrêté par l’heure limite pendant un film : rien écrit pour lui, passage fini')
ok(lancer(['--simuler', '--lire', '--fichier', 'radarr:5', '--jour', '--sortie', TMP + '/mesure'], Horloge(heure(14, 0))) == 0 and lus == [5]
   and os.path.exists(TMP + '/mesure/index.json'), '--jour --fichier : une mesure de jour, écrite dans --sortie seulement')
ok(lancer(['--simuler', '--lire', '--fichier', 'radarr:2', '--jour'], Horloge(heure(14, 0))) == 0 and lus == [], '--fichier AllDebrid : exclu par défaut')

# ------------------------------------------------------------------ 8 bis. contrat des routes de la page : aucun chemin du navigateur
import lumiere_atmos_contrat as K    # noqa: E402
M.ecrire_index(idx, RAC)                 # index du fichier remplacé (r7-f12)
cl, d = K.lumiere(RAC, {'id': 'r7-f12'})
ok(cl == 200 and d['pointe_max'] == L['pointe_max'] and d['atmos'] is True and d['titre'] == 'Film Inventé', 'lumière par id : 200, courbe et titre')
ok(K.lumiere(RAC, {'type': 'film', 'tmdb': '999001'})[0] == 200, 'lumière par type + tmdb : 200')
ca, d = K.atmos(RAC, {'id': 'r7-f12', 't': '0'})
ok(ca == 200 and d['tranche'] == 0 and len(base64.b64decode(d['b64'])) == 300 * 9 and d['objets'] == 3, 'sons par id, t=0 : tranche 0')
ok(K.atmos(RAC, {'id': ['r7-f12'], 't': ['2']})[0] == 200, 'requête façon parse_qs (listes) acceptée, t = durée du film')
for nom, req, code in [
        ('chemin donné', {'chemin': '/srv/media/trident/Films/Film Inventé.mkv'}, 400),
        ('chemin donné avec un id', {'id': 'r7-f12', 'chemin': '/etc/passwd'}, 400),
        ('identifiant inconnu', {'id': 'r7-f99'}, 404),
        ('tmdb inconnu', {'type': 'film', 'tmdb': '424242'}, 404),
        ('../ dans l’identifiant', {'id': '../../etc/passwd'}, 400),
        ('../ caché après un id', {'id': 'r7-f12/../../x'}, 400),
        ('identifiant mal formé', {'id': 'r7-f12.json'}, 400),
        ('type inconnu', {'type': 'serie', 'tmdb': '999001'}, 400),
        ('tmdb non entier', {'type': 'film', 'tmdb': '99../1'}, 400),
        ('id et tmdb ensemble', {'id': 'r7-f12', 'type': 'film', 'tmdb': '999001'}, 400),
        ('identifiant manquant', {}, 400),
        ('paramètre répété', {'id': ['r7-f12', 'r7-f11']}, 400)]:
    ok(K.lumiere(RAC, req)[0] == code and 'erreur' in K.lumiere(RAC, req)[1], f'lumière, refus {code} : {nom}')
for nom, t in [('t négatif', '-1'), ('t trop grand', '3'), ('t non entier', '1.5'), ('t texte', 'abc'), ('t absent', None),
               ('t vide', ''), ('t avec espace', ' 1'), ('t en notation 1e3', '1e3')]:
    req = {'id': 'r7-f12'} if t is None else {'id': 'r7-f12', 't': t}
    r = K.atmos(RAC, req)
    ok(r[0] == 400 and 'erreur' in r[1], f'sons, refus 400 : {nom}')
ok(K.atmos(RAC, {'id': '../r7-f12', 't': '0'})[0] == 400 and K.atmos(RAC, {'id': 'r1-f1', 't': '0'})[0] == 404, 'sons : ../ et identifiant inconnu refusés')
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '0', 'fichier': '0000.bin'})[0] == 400, 'sons : nom de fichier donné refusé')
ok(K.lumiere(TMP + '/rien', {'id': 'r7-f12'})[0] == 404, 'index absent : 404 propre')
AI = RAC + '/atmos/r7-f12/index.json'
ai0 = open(AI).read()
def sons_avec(**champs):
    a = json.loads(ai0)
    for k, v in champs.items():
        if v is ...:
            a.pop(k, None)
        else:
            a[k] = v
    open(AI, 'w').write(json.dumps(a))
    try:
        return K.atmos(RAC, {'id': 'r7-f12', 't': '1'})
    except Exception as x:                   # une exception ici serait une 500 côté page
        return 500, {'exception': repr(x)}
for nom, champs in [('tranche_s à 0', {'tranche_s': 0}), ('tranche_s absent', {'tranche_s': ...}), ('tranche_s texte', {'tranche_s': '30'}),
                    ('tranche_s négatif', {'tranche_s': -30}), ('tranches à 0', {'tranches': 0}), ('tranches absent', {'tranches': ...}),
                    ('tranches non entier', {'tranches': 2.5}), ('par_s absent', {'par_s': ...}), ('objets texte', {'objets': '3'}),
                    ('objets vrai/faux', {'objets': True}), ('duree_s absent', {'duree_s': ...})]:
    r = sons_avec(**champs)
    ok(r == (404, {'erreur': 'sons illisibles'}), f'index des sons invalide ({nom}) : 404 « sons illisibles », pas de 500')
open(AI, 'w').write('[1, 2')
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '1'}) == (404, {'erreur': 'sons illisibles'}), 'index des sons pas du JSON : 404')
r = sons_avec(debut_s=50)
ok(r[0] == 200 and r[1]['tranche'] == 0, 'début après t : k borné à 0 (jamais « -001.bin »)')
r = sons_avec(tranches=1, duree_s=500)
ok(r[0] == 200 and r[1]['tranche'] == 0, 'k borné à tranches - 1')
open(AI, 'w').write(ai0)
B0 = RAC + '/atmos/r7-f12/0000.bin'
b0 = open(B0, 'rb').read()
open(B0, 'wb').write(b'\0' * (K.MAX_TRANCHE_O + 1))
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '0'}) == (404, {'erreur': 'sons illisibles'}), 'tranche .bin de plus de 2 Mo : 404 « sons illisibles »')
open(B0, 'wb').write(b'\0' * K.MAX_TRANCHE_O)
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '0'})[0] == 200, 'tranche de 2 Mo tout juste : lue')
open(B0, 'wb').write(b0)
ok(K.MAX_TRANCHE_O == 2 * 1024 * 1024 and K.MAX_COURBE_O == 8 * 1024 * 1024, 'bornes nommées : 2 Mo par tranche, 8 Mo par courbe')
LJ = RAC + '/lumiere/r7-f12.json'
lj0 = open(LJ).read()
open(LJ, 'w').write(lj0[:-1] + ',"bourre":"' + 'x' * K.MAX_COURBE_O + '"}')
ok(K.lumiere(RAC, {'id': 'r7-f12'}) == (404, {'erreur': 'courbe illisible'}), 'courbe json de plus de 8 Mo : 404 « courbe illisible »')
for nom, champ in [('pas_s à 0', {'pas_s': 0}), ('pointe absente', {'pointe': None}), ('pointe et moyenne de tailles différentes', {'moyenne': [1]}),
                   ('valeur texte', {'pointe': ['x'] * len(json.loads(lj0)['pointe'])})]:
    d = json.loads(lj0); d.update(champ); open(LJ, 'w').write(json.dumps(d))
    try:
        r = K.lumiere(RAC, {'id': 'r7-f12'})
    except Exception as x:
        r = (500, repr(x))
    ok(r == (404, {'erreur': 'courbe illisible'}), f'courbe invalide ({nom}) : 404 « courbe illisible »')
open(LJ, 'w').write(lj0)
ok(K.lumiere(RAC, {'id': 'r7-f12'})[0] == 200 and K.atmos(RAC, {'id': 'r7-f12', 't': '0'})[0] == 200, 'fichiers remis : 200 de nouveau')
# (a) liens symboliques : refusés, même vers un fichier ordinaire ; les fichiers témoins hors du dossier restent intacts
DEH = TMP + '/dehors-contrat'
os.makedirs(DEH + '/r7-f12')
open(DEH + '/temoin.json', 'w').write(lj0); open(DEH + '/r7-f12/index.json', 'w').write(ai0); open(DEH + '/r7-f12/0000.bin', 'wb').write(b0)
temoins = {f: open(DEH + '/' + f, 'rb').read() for f in ('temoin.json', 'r7-f12/index.json', 'r7-f12/0000.bin')}
os.rename(LJ, LJ + '.vrai'); os.symlink(DEH + '/temoin.json', LJ)
ok(K.lumiere(RAC, {'id': 'r7-f12'}) == (404, {'erreur': 'courbe illisible'}), 'courbe : lien vers un fichier hors du dossier refusé (O_NOFOLLOW)')
os.remove(LJ); os.rename(LJ + '.vrai', LJ)
os.rename(B0, B0 + '.vrai'); os.symlink(DEH + '/r7-f12/0000.bin', B0)
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '0'}) == (404, {'erreur': 'sons illisibles'}), 'tranche : lien vers un fichier hors du dossier refusé')
os.remove(B0); os.rename(B0 + '.vrai', B0)
DA = RAC + '/atmos/r7-f12'
os.rename(DA, DA + '.vrai'); os.symlink(DEH + '/r7-f12', DA)
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '0'}) == (404, {'erreur': 'sons illisibles'}), 'dossier atmos/<id> en lien vers l’extérieur : refusé')
os.remove(DA); os.rename(DA + '.vrai', DA)
os.mkfifo(DEH + '/tube')
ok(K.lire_borne(DEH + '/tube', 100) is None, 'tube nommé : refusé sans attendre')
ok(all(open(DEH + '/' + f, 'rb').read() == v for f, v in temoins.items()), 'fichiers témoins hors du dossier intacts')
ok(K.lumiere(RAC, {'id': 'r7-f12'})[0] == 200 and K.atmos(RAC, {'id': 'r7-f12', 't': '0'})[0] == 200, 'liens retirés : 200 de nouveau')
# (b) index.json général : 16 Mo au plus, sinon traité comme absent (404 propre)
IX = RAC + '/index.json'
ix0 = open(IX).read()
d = json.loads(ix0); d['bourre'] = 'x' * K.MAX_INDEX_O; open(IX, 'w').write(json.dumps(d))
ok(os.path.getsize(IX) > K.MAX_INDEX_O and K.lire_index(RAC) == {} and K.lumiere(RAC, {'id': 'r7-f12'}) == (404, {'erreur': 'pas encore calculé pour ce film'})
   and K.atmos(RAC, {'id': 'r7-f12', 't': '0'})[0] == 404, 'index.json de 16 Mo + : refusé, 404 propre comme un index absent')
open(IX, 'w').write(ix0)
os.rename(IX, IX + '.vrai'); os.symlink(IX + '.vrai', IX)
ok(K.lire_index(RAC) == {}, 'index.json en lien symbolique : refusé')
os.remove(IX); os.rename(IX + '.vrai', IX)
ok(K.MAX_INDEX_O == 16 * 1024 * 1024 and K.lumiere(RAC, {'id': 'r7-f12'})[0] == 200, 'borne de l’index : 16 Mo ; index remis : 200')
# (c) index.json général mal formé : jamais d'exception, entrées invalides ignorées
def sur(f):
    try:
        return f()
    except Exception as x:
        return 500, {'exception': repr(x)}
open(IX, 'w').write(json.dumps([json.loads(ix0)]))
ok(sur(lambda: K.lumiere(RAC, {'id': 'r7-f12'})) == (404, {'erreur': 'pas encore calculé pour ce film'}), 'racine de l’index en liste : 404 propre')
d = json.loads(ix0); d['films'] = list(d['films'].values()); open(IX, 'w').write(json.dumps(d))
ok(sur(lambda: K.atmos(RAC, {'id': 'r7-f12', 't': '0'})) == (404, {'erreur': 'pas encore calculé pour ce film'}), '« films » en liste : 404 propre')
d = json.loads(ix0)
vrai = d['films']['radarr:12:2000']
d['films'] = {'radarr:1:1': 'pas un objet', 'radarr:2:2': ['r2-f2'], 'radarr:3:3': {'id': 5}, 'radarr:12:2000': vrai,
              'radarr:4:4': {'id': 'r4-f4', 'tmdb_id': '999001', 'lumiere': {'fichier': 'x'}}, 'radarr:5:5': {'id': 'r5-f5', 'lumiere': 'oui'},
              'radarr:6:6': None, 'radarr:7:7': {'id': 'r6-f6\n', 'tmdb_id': 999001}}
open(IX, 'w').write(json.dumps(d))
ok(sorted(K.lire_index(RAC)) == ['radarr:12:2000'], 'entrées qui ne sont pas des objets, ou mal typées : ignorées')
ok(sur(lambda: K.lumiere(RAC, {'id': 'r7-f12'}))[0] == 200 and sur(lambda: K.lumiere(RAC, {'type': 'film', 'tmdb': '999001'}))[0] == 200
   and sur(lambda: K.atmos(RAC, {'id': 'r7-f12', 't': '0'}))[0] == 200, 'au milieu d’entrées invalides, l’entrée valide reste servie')
ok(sur(lambda: K.lumiere(RAC, {'id': 'r4-f4'}))[0] == 404 and sur(lambda: K.lumiere(RAC, {'id': 'r5-f5'}))[0] == 404, 'entrées mal typées : 404, pas de 500')
open(IX, 'w').write(ix0)
# (d) motifs en fullmatch : « 12\n » refusé
ok(K.lumiere(RAC, {'id': 'r7-f12\n'})[0] == 400, 'id « r7-f12\\n » refusé')
ok(K.lumiere(RAC, {'type': 'film', 'tmdb': '999001\n'})[0] == 400, 'tmdb « 999001\\n » refusé')
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '1\n'})[0] == 400 and K.atmos(RAC, {'id': 'r7-f12', 't': '12\n'})[0] == 400, 't « 1\\n » et « 12\\n » refusés')
ok(K.atmos(RAC, {'id': 'r7-f12', 't': '١'})[0] == 400, 't en chiffres non ASCII refusé')

# ------------------------------------------------------------------ 9. retour arrière (dossier temporaire)
# lumiere-atmos-retour-essai-20270102 : jamais le vrai /etc/systemd/system ni le vrai systemctl (suite lancée en root).
VRAIES = {u: os.path.exists('/etc/systemd/system/' + u) for u in ('media-lumiere-atmos.timer', 'media-lumiere-atmos.service')}
APPELS = []
M.ETC_SYSTEMD = TMP + '/etc-systemd'
M.SYSTEMCTL = lambda *a: APPELS.append(a)
os.makedirs(M.ETC_SYSTEMD, exist_ok=True)
for u in ('media-lumiere-atmos.timer', 'media-lumiere-atmos.service'):
    open(M.ETC_SYSTEMD + '/' + u, 'w').write('# essai')
os.makedirs(TMP + '/sortie', exist_ok=True)
open(TMP + '/sortie/index.json', 'w').write('{}')
ok(M.retour(False) == 0 and os.path.exists(TMP + '/sortie'), 'retour sans --appliquer : rien fait')
ok(M.retour(True) == 0 and not os.path.exists(TMP + '/sortie') and [x for x in os.listdir(TMP + '/sauve') if x.startswith('lumiere-atmos.retour-')],
   'retour : sorties mises de côté dans la sauvegarde')
ok(not os.listdir(M.ETC_SYSTEMD) and ('disable', '--now', 'media-lumiere-atmos.timer') in APPELS and ('daemon-reload',) in APPELS,
   'retour : unités retirées du dossier d’essai, systemctl simulé appelé')
ok(VRAIES == {u: os.path.exists('/etc/systemd/system/' + u) for u in VRAIES}, 'retour en essai : le vrai /etc/systemd/system est inchangé')

# ------------------------------------------------------------------ 9 bis. nettoyage des films retirés (seulement sous lumiere-atmos/)
NR = TMP + '/net'
os.makedirs(NR + '/lumiere'); os.makedirs(NR + '/atmos/r2-f2'); os.makedirs(TMP + '/dehors')
open(TMP + '/dehors/temoin', 'w').write('à garder')
open(TMP + '/existe.mkv', 'w').write('x')
for i in ('r1-f1', 'r2-f2', 'r3-f3'):
    open(NR + f'/lumiere/{i}.json', 'w').write('{}')
open(NR + '/atmos/r2-f2/0000.bin', 'wb').write(b'\0')
os.symlink(TMP + '/dehors', NR + '/atmos/r4-f4')
open(NR + '/lumiere/r4-f4.json', 'w').write('{}')
NI = {'films': {'radarr:1:1': {'id': 'r1-f1', 'titre': 'Gardé Inventé', 'chemin_hote': TMP + '/existe.mkv', 'provenance': 'Trident'},
                'radarr:2:2': {'id': 'r2-f2', 'titre': 'Parti Inventé', 'chemin_hote': TMP + '/parti.mkv', 'provenance': 'Trident'},
                'radarr:3:3': {'id': 'r3-f3', 'titre': 'Nuage Inventé', 'chemin_hote': TMP + '/nuage.mkv', 'provenance': 'débrideur'},
                'radarr:4:4': {'id': 'r4-f4', 'titre': 'Lien Inventé', 'chemin_hote': TMP + '/lien.mkv', 'provenance': 'pool'},
                'radarr:5:5': {'id': '../../dehors', 'titre': 'Piège Inventé', 'chemin_hote': TMP + '/piege.mkv', 'provenance': 'pool'},
                'radarr:6:6': {'id': 'r6-f6', 'titre': 'Gardé Deux', 'chemin_hote': TMP + '/existe.mkv', 'provenance': 'pool'},
                'radarr:7:7': {'id': 'r7-f7', 'titre': 'Gardé Trois', 'chemin_hote': TMP + '/existe.mkv', 'provenance': 'pool'}}}
M.ecrire_index(json.loads(json.dumps(NI)), NR)
ok(M.nettoyer(False, racine=NR, garde=lambda: None) == 0 and len(json.load(open(NR + '/index.json'))['films']) == 7
   and os.path.exists(NR + '/lumiere/r2-f2.json'), 'nettoyage par défaut : simulation, rien retiré')
ok(M.nettoyer(True, racine=NR, garde=lambda: 'garde des disques (trident) : non monté ou vide') == 0
   and len(json.load(open(NR + '/index.json'))['films']) == 7, 'disques pas sains : nettoyage refusé')
M.nettoyer(True, racine=NR, garde=lambda: None)
F2 = json.load(open(NR + '/index.json'))['films']
ok(sorted(F2) == ['radarr:1:1', 'radarr:3:3', 'radarr:6:6', 'radarr:7:7'], 'retirés : fichiers source absents ; gardés : présents et AllDebrid')
ok(not os.path.exists(NR + '/lumiere/r2-f2.json') and not os.path.exists(NR + '/atmos/r2-f2') and os.path.exists(NR + '/lumiere/r1-f1.json'),
   'sorties du film retiré effacées, les autres gardées')
ok(os.path.exists(TMP + '/dehors/temoin') and not os.path.exists(NR + '/lumiere/r4-f4.json'),
   'lien vers l’extérieur et identifiant « ../ » : rien effacé hors de lumiere-atmos/')
NI2 = {'films': {f'radarr:{k}:{k}': {'id': f'r{k}-f{k}', 'titre': 'X', 'chemin_hote': TMP + f'/absent{k}.mkv', 'provenance': 'pool'} for k in range(1, 5)}}
NI2['films']['radarr:9:9'] = {'id': 'r9-f9', 'titre': 'Y', 'chemin_hote': TMP + '/existe.mkv', 'provenance': 'pool'}
NR2 = TMP + '/net2'; M.ecrire_index(NI2, NR2)
M.nettoyer(True, racine=NR2, garde=lambda: None)
ok(len(json.load(open(NR2 + '/index.json'))['films']) == 5, 'plus de la moitié sans source (montage douteux) : refus')
M.nettoyer(True, True, racine=NR2, garde=lambda: None)
ok(len(json.load(open(NR2 + '/index.json'))['films']) == 1, '--forcer : retiré')

# ------------------------------------------------------------------ 9 ter. sauvegardes : lumiere-atmos/ hors de l'archive (donc hors GitHub)
SC = os.path.join(ICI, '..', 'sauvegarder-configs.sh')
SG = os.path.join(ICI, '..', 'sauvegarde-github.sh')
src, dst = TMP + '/conf-src', TMP + '/conf-dst'
for f in ('demandes/data/qualite/lumiere-atmos/index.json', 'demandes/data/qualite/lumiere-atmos/atmos/r1-f1/0000.bin',
          'demandes/data/qualite/fiche-image.json', 'demandes/data/ma-liste.json', 'radarr/radarr.db'):
    os.makedirs(os.path.dirname(os.path.join(src, f)), exist_ok=True)
    open(os.path.join(src, f), 'w').write('x')
rs = subprocess.run(['/bin/bash', '-c', 'set -euo pipefail; eval "$(sed -n "/^EXCL=(/,/^)/p" "$1")"; rsync -a "${EXCL[@]}" "$2/" "$3/"',
                     'x', SC, src, dst], capture_output=True, text=True)
ok(rs.returncode == 0 and not os.path.exists(dst + '/demandes/data/qualite/lumiere-atmos')
   and all(os.path.exists(dst + '/' + f) for f in ('demandes/data/qualite/fiche-image.json', 'demandes/data/ma-liste.json', 'radarr/radarr.db')),
   'sauvegarder-configs.sh : lumiere-atmos/ exclu (vraies exclusions EXCL, rsync), le reste de config/ copié')
g = open(SG).read()
ok("media-config-*.tar.zst.gpg" in g and '$PILE/config' not in g and 'rsync' not in g,
   'Releases GitHub de 04:55 : seule l’archive de sauvegarder-configs.sh part (config/ jamais lu directement)')

# ------------------------------------------------------------------ 10. de bout en bout : vrai conteneur de sonde, MKV fabriqué
def bout_en_bout():
    if not (shutil.which('docker') and shutil.which('mkvmerge')):
        return 'docker ou mkvmerge absent'
    try:
        if subprocess.run(['docker', 'image', 'inspect', M.DV.image_sonde()], capture_output=True, timeout=30).returncode:
            return 'image de sonde absente'
    except (OSError, subprocess.SubprocessError):
        return 'docker injoignable'
    d = tempfile.mkdtemp(prefix='lumiere-atmos-e2e-')
    os.chmod(d, 0o777)
    fab = ['docker', 'run', '--rm', '--network', 'none', '--user', f'{M.Q.PUID}:{M.Q.PGID}', '--cap-drop', 'ALL', '--read-only', '--tmpfs', '/tmp',
           '-v', f'{d}:/w', '--entrypoint', 'sh', M.DV.image_sonde(), '-c',
           'cd /w && ffmpeg -v error -f lavfi -i testsrc2=size=128x128:rate=24 -frames:v 48 -c:v libx265 -x265-params log-level=error '
           '-pix_fmt yuv420p10le -f hevc v.hevc && ffmpeg -v error -f lavfi -i sine=frequency=440:sample_rate=48000 -t 2 -ac 2 '
           '-c:a truehd -strict -2 -f truehd a.thd']
    if subprocess.run(fab, capture_output=True, timeout=300).returncode:
        return 'fabrication impossible'
    g2 = dict(gen, length=48, shots=[dict(gen['shots'][0], duration=24), dict(gen['shots'][1], start=24, duration=24)])
    json.dump(g2, open(d + '/g.json', 'w'))
    subprocess.run([DOVI, 'generate', '-j', d + '/g.json', '-o', d + '/r.bin'], check=True, capture_output=True)
    subprocess.run([DOVI, 'inject-rpu', '-i', d + '/v.hevc', '--rpu-in', d + '/r.bin', '-o', d + '/vdv.hevc'], check=True, capture_output=True)
    subprocess.run(['mkvmerge', '-q', '-o', d + '/Film Inventé.mkv', '--default-duration', '0:24fps', d + '/vdv.hevc', d + '/a.thd'], check=True, capture_output=True)
    os.chmod(d + '/Film Inventé.mkv', 0o644)
    av = open(d + '/Film Inventé.mkv', 'rb').read()
    c = dict(c1, chemin='/data/essai/Film Inventé.mkv')
    s = M.sonder(c, 120, montages=[(d, '/data/essai', 'ro')])
    r = M.analyser(s)
    ok(r['erreur'] is None and r['lumiere'] and len(r['lumiere']['pointe']) == 2, 'bout en bout : courbe lue dans le RPU du MKV (2 s, 2 points)')
    ok(r['lumiere'] and 95 < r['lumiere']['pointe'][0] < 105 and 950 < r['lumiere']['pointe'][1] < 1050, 'bout en bout : 100 puis 1 000 nits')
    ok(r['atmos'] is None and r['atmos_raison'] == 'TrueHD sans objets Atmos', 'bout en bout : piste TrueHD copiée et lue, sans objets')
    ok(open(d + '/Film Inventé.mkv', 'rb').read() == av, 'bout en bout : MKV inchangé')
    shutil.rmtree(d, ignore_errors=True)
    return None
raison = bout_en_bout()
if raison:
    print('saute ' + 'bout en bout : ' + raison)

# ------------------------------------------------------------------ 11. vrai conteneur : SIGTERM / SIGINT et lecture qui démarre
def conteneurs(motif):
    r = subprocess.run(['docker', 'ps', '-a', '--filter', 'label=media.lumiere-atmos=1', '--filter', 'name=^lumiere-atmos-',
                        '--format', '{{.Names}}'], capture_output=True, text=True, timeout=30)
    return [x for x in r.stdout.split() if motif in x]
def vrai_conteneur():
    if not shutil.which('docker'):
        return 'docker absent'
    try:
        if subprocess.run(['docker', 'image', 'inspect', M.DV.image_sonde()], capture_output=True, timeout=30).returncode:
            return 'image de sonde absente'
    except (OSError, subprocess.SubprocessError):
        return 'docker injoignable'
    import signal, time
    d = tempfile.mkdtemp(prefix='lumiere-atmos-sig-')
    os.chmod(d, 0o755)
    os.mkfifo(d + '/Film En Attente.mkv'); os.chmod(d + '/Film En Attente.mkv', 0o666)   # ffprobe y attend : sonde en cours, sans fin
    pilote = TMP + '/pilote.py'
    open(pilote, 'w').write(f"""
import datetime, importlib.util, sys
sys.path.insert(0, {QUALITE!r})
s = importlib.util.spec_from_file_location('la', {os.path.join(QUALITE, 'lumiere-atmos.py')!r}); M = importlib.util.module_from_spec(s); s.loader.exec_module(M)
c = dict(cle='radarr:31:5', chemin='/data/essai/Film En Attente.mkv', titre='Film En Attente', annee=2031, radarr_id=31, tmdb_id=31,
         fichier_id=31, taille=5, provenance='Trident', dv=True, atmos=True, nom_origine='')
sys.exit(M.principal(['--appliquer'], maintenant=lambda: datetime.datetime(2026, 12, 31, 1, 0), cands_de=lambda: [c], gardes=lambda: None,
                     dormir=lambda s: None, sonde=lambda c, x: M.sonder(c, x, montages=[({d!r}, '/data/essai', 'ro')], veille=None, pas=0.5)))
""")
    for sig, code in ((signal.SIGTERM, 143), (signal.SIGINT, 130)):
        sortie = TMP + f'/sortie-sig{int(sig)}'
        env = dict(os.environ, LUMIERE_ATMOS_SORTIE=sortie)
        pr = subprocess.Popen([sys.executable, '-I', pilote], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        motif = f'-{pr.pid}-31'
        vu = []
        for _ in range(120):
            vu = conteneurs(motif)
            if vu and subprocess.run(['docker', 'inspect', '-f', '{{.State.Running}}', vu[0]], capture_output=True, text=True).stdout.strip() == 'true':
                break
            time.sleep(0.25)
        time.sleep(1)
        pr.send_signal(sig)
        try:
            rc = pr.wait(timeout=90)
        except subprocess.TimeoutExpired:
            pr.kill(); rc = None
        nom = signal.Signals(sig).name
        ok(bool(vu), f'{nom} : le vrai conteneur tournait (sonde en cours, réseau coupé)')
        ok(rc == code, f'{nom} : code {code}')
        ok(conteneurs(motif) == [], f'{nom} : plus aucun conteneur de la passe (tué et retiré)')
        ok(d not in open('/proc/self/mountinfo').read(), f'{nom} : plus aucun montage du dossier du film')
        ok(not os.path.exists(sortie + '/lumiere') and not (json.load(open(sortie + '/index.json')).get('films') if os.path.exists(sortie + '/index.json') else None),
           f'{nom} : rien écrit pour ce film')
    # lecture qui démarre pendant la sonde, vrai conteneur, dans ce processus
    vus, essayes, nv = [], [], []
    def veille():
        nv.append(1)
        if len(nv) < 4:
            return None
        vus.extend(conteneurs(f'-{os.getpid()}-'))
        return 'lecture en cours (media-samba : 3.0 Mo/s)'
    films2 = [dict(cle=f'radarr:{k}:5', chemin='/data/essai/Film En Attente.mkv', titre=f'Film Attente {k}', annee=2031, radarr_id=k, tmdb_id=k,
                   fichier_id=k, taille=5, provenance='Trident', dv=True, atmos=True, nom_origine='') for k in (41, 42)]
    sortie = TMP + '/sortie-lecture'
    M.SORTIE = sortie
    def sonde(c, x):
        essayes.append(c['radarr_id'])
        return M.sonder(c, x, montages=[(d, '/data/essai', 'ro')], veille=veille, pas=0.5)
    rc = M.principal(['--appliquer'], maintenant=lambda: heure(1, 0), cands_de=lambda: films2, gardes=lambda: None, dormir=lambda s: None, sonde=sonde)
    ok(rc == 0 and vus and essayes == [41], 'lecture qui démarre (vrai conteneur en cours) : passe arrêtée, film suivant pas commencé')
    ok(conteneurs(f'-{os.getpid()}-') == [], 'lecture qui démarre : conteneur tué et retiré')
    ok(not json.load(open(sortie + '/index.json'))['films'] and not os.path.exists(sortie + '/lumiere'), 'lecture qui démarre : rien écrit')
    ok([c['radarr_id'] for c in M.a_faire(films2, M.lire_index(sortie), 10)] == [41, 42], 'lecture qui démarre : le film reste à faire')
    shutil.rmtree(d, ignore_errors=True)
    return None
raison = vrai_conteneur()
if raison:
    print('saute ' + 'vrai conteneur : ' + raison)

shutil.rmtree(TMP, ignore_errors=True)
print(f'\n{"ECHECS : " + str(len(echecs)) if echecs else "tout est vert"}')
sys.exit(1 if echecs else 0)
