#!/usr/bin/env python3
"""garder-les-deux-rescan-20261229 : essai hors ligne de la relecture Radarr demandée après « garder les deux » (dossiers temporaires, faux
Radarr, titres inventés, aucune requête, aucun identifiant).

Constat du 29/12/2026 : {"name": "RescanMovie", "movieIds": [163]} a fait relire à Radarr ses 1095 films (8,6 s). La commande RescanMovie de
Radarr ne connaît QUE « movieId » (un entier, un seul film) ; un champ inconnu est ignoré, movieId reste vide, et « vide » veut dire « tous les
films ». (RefreshMovie et MoviesSearch, eux, prennent bien « movieIds », une liste.) Le faux Radarr d'ici se comporte de la même façon.

Vérifie : une commande RescanMovie par film gardé, avec « movieId » ; jamais « movieIds » ; seuls les films gardés sont relus ; un film gardé
deux fois n'est relu qu'une fois ; la simulation et un passage sans rien à garder n'envoient aucune commande ; la relecture d'arrivee-disques a la
même forme ; aucun script en service n'envoie RescanMovie avec « movieIds » ; la marque « par défaut » du registre arrive dans le fichier de la page."""
import importlib.util, json, os, re, sys, tempfile
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
T = tempfile.mkdtemp()
for d in ('corbeille', 'movies', 'trident', 'cfg/config/qualite/a-choisir', 'tickets', 'sauv'):
    os.makedirs(os.path.join(T, d), exist_ok=True)
os.environ.update(GLD_RACINE=T + '/cfg', GLD_REGISTRE=T + '/cfg/reg.json', GLD_PAGE=T + '/cfg/page.json', GLD_JOURNAL=T + '/cfg/j.log',
                  GLD_TICKETS=T + '/tickets', GLD_CORBEILLE=T + '/corbeille', GLD_FILMS=T + '/movies', GLD_SAUV=T + '/sauv',
                  GLD_PRISES=T + '/prises.json')
s = importlib.util.spec_from_file_location('gld', PILE + '/scripts/qualite/garder-les-deux.py'); G = importlib.util.module_from_spec(s); s.loader.exec_module(G)
G.HOTE = (('/data/trident/films', T + '/trident'), ('/data/library', T))
G.seuil_go = lambda: 0.0
G.Q.ntfy = lambda *a, **k: None
ok = ko = 0


def v(n, c, info=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', n, info)


FILMS, MES, COMMANDES, RELUS = {}, {}, [], []


def film(tk, arr, tmdb, dossier, ancien, nouveau, edition):
    cd = os.path.join(T, 'corbeille', dossier); os.makedirs(cd, exist_ok=True)
    open(os.path.join(cd, ancien), 'w').write('vidéo ' * 200)
    open(os.path.join(cd, ancien[:-4] + '.nfo'), 'w').write('nfo')
    md = os.path.join(T, 'trident', dossier); os.makedirs(md, exist_ok=True)
    os.symlink('/mnt/debrid/nouveau-%s.mkv' % arr, os.path.join(md, nouveau))
    json.dump({'id': tk, 'action': 'prendre', 'genre': 'movie', 'etat': 'fini', 'tmdb': tmdb, 'arr_id': arr, 'titre': dossier.split(' (')[0],
               'actuelles': [{'nom': ancien}]}, open(os.path.join(T, 'tickets', tk + '.json'), 'w'))
    MES[tk] = {'ancien': {'edition': edition, 'langues': ['eng', 'fre'], 'vo': 'eng'}, 'nouveau': {'edition': 'cinema', 'langues': ['eng', 'fre'], 'vo': 'eng'}}
    FILMS[arr] = {'id': arr, 'title': dossier, 'path': '/data/trident/films/' + dossier, 'monitored': False, 'qualityProfileId': 10, 'hasFile': True,
                  'movieFile': {'id': arr * 10, 'path': '/data/trident/films/%s/%s' % (dossier, nouveau), 'relativePath': nouveau, 'size': 1}}


def radarr(meth, chemin, corps=None, **k):
    """Faux Radarr. /command RescanMovie : comme le vrai, seul « movieId » (entier) désigne un film ; sans lui, TOUS les films sont relus."""
    if chemin == '/command':
        assert meth == 'POST'
        COMMANDES.append(json.loads(json.dumps(corps)))
        if corps.get('name') == 'RescanMovie':
            RELUS.extend([corps['movieId']] if isinstance(corps.get('movieId'), int) else sorted(FILMS))
        return {'id': len(COMMANDES), 'name': corps.get('name'), 'status': 'queued'}
    assert meth == 'GET'
    if chemin == '/movie':
        return list(FILMS.values())
    return json.loads(json.dumps(FILMS[int(chemin.split('/')[-1])]))


film('20260101-100001-essai01', 11, 900001, 'Le Phare des Glycines (2031) {tmdb-900001}', 'Phare {edition-IMAX} [WEBDL-2160p].mkv', 'Phare [Remux-2160p].mkv', 'imax')
film('20260101-100002-essai02', 12, 900002, 'Nuit de Laiton (2032) {tmdb-900002}', 'Laiton {edition-Extended} [Bluray-2160p].mkv', 'Laiton [Remux-2160p].mkv', 'longue')
for i in range(13, 21):                                   # huit autres films de la bibliothèque, jamais concernés
    FILMS[i] = {'id': i, 'title': 'Film inventé %d' % i, 'path': '/data/trident/films/Film inventé %d (2030) {tmdb-%d}' % (i, 900000 + i)}
json.dump(MES, open(T + '/cfg/config/qualite/a-choisir/retours-mesures.json', 'w'))
json.dump({}, open(T + '/prises.json', 'w'))

G.SIMULER = True
G.garder({'films': {11, 12}}, radarr)
v('simulation : aucune commande envoyée à Radarr', COMMANDES == [], COMMANDES)

G.SIMULER = False
G.garder({'films': {11, 12}}, radarr)
reg = json.load(open(T + '/cfg/reg.json'))
v('les deux films sont gardés', sorted(reg) == ['900001-imax', '900002-longue'], sorted(reg))
v('une commande RescanMovie par film, avec « movieId » (un entier)', sorted(COMMANDES, key=lambda c: c.get('movieId') or 0) ==
  [{'name': 'RescanMovie', 'movieId': 11}, {'name': 'RescanMovie', 'movieId': 12}], COMMANDES)
v('jamais « movieIds » dans une commande RescanMovie', not any('movieIds' in c for c in COMMANDES), COMMANDES)
v('seuls les deux films gardés sont relus, pas les %d de la bibliothèque' % len(FILMS), sorted(RELUS) == [11, 12], '%d relus : %s' % (len(RELUS), RELUS))

del COMMANDES[:], RELUS[:]
G.garder({'films': {11, 12}}, radarr)                      # déjà gardés : rien à faire
v('rien à garder : aucune commande (surtout pas une relecture de tout)', COMMANDES == [] and RELUS == [], COMMANDES)

v('films_a_relire : un film gardé deux fois n\'est relu qu\'une fois, ordre gardé, identifiants vides écartés',
  hasattr(G, 'films_a_relire') and G.films_a_relire([{'radarr_id': 12}, {'radarr_id': 11}, {'radarr_id': 12}, {'radarr_id': None}, {}]) == [12, 11])

# --- marque « par défaut » (décision du propriétaire du 29/12 : version longue par défaut) : du registre vers le fichier de la page
reg['900002-longue']['defaut'] = True
G.ecrire(G.REGISTRE, reg)
G.publier_page(reg)
pg = json.load(open(T + '/cfg/page.json'))['films']
v('page : la version longue marquée par défaut porte « defaut »', pg['900002'][0].get('defaut') is True, pg['900002'])
v('page : une version sans marque n\'a pas de champ « defaut »', 'defaut' not in pg['900001'][0], pg['900001'])

# --- arrivee-disques : même commande, même forme (lecture du code : le passage complet est essayé par arrivee-disques-test.py)
src = open(PILE + '/scripts/arrivee-disques.py', encoding='utf-8').read()
m = re.search(r'\{"name": "RescanMovie", ([^}]*)\}', src)
v('arrivee-disques : RescanMovie avec « movieId »', bool(m) and re.match(r'"movieId": op\["arr_id"\]$', m.group(1)) is not None, m.group(0) if m else None)

# --- garde : aucun script en service n'envoie RescanMovie avec « movieIds » (les archives et les essais ne sont pas des scripts en service)
fautifs = []
for racine, dossiers, fichiers in os.walk(PILE + '/scripts'):
    dossiers[:] = [d for d in dossiers if d not in ('archives', 'tests', '__pycache__')]
    for f in fichiers:
        if f.endswith(('.py', '.sh')):
            try:
                lignes = open(os.path.join(racine, f), encoding='utf-8', errors='replace').read().split('\n')
            except OSError:
                continue
            fautifs += ['%s:%d' % (os.path.relpath(os.path.join(racine, f), PILE), i + 1) for i, l in enumerate(lignes)
                        if re.search(r'''['"]RescanMovie['"]''', l) and re.search(r'''['"]movieIds['"]''', l)]
v('aucun script en service : RescanMovie avec « movieIds »', fautifs == [], fautifs)

print('garder-les-deux-rescan : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
