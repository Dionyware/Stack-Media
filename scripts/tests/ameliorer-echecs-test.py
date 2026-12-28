#!/usr/bin/env python3
"""vague1-20261226 (lot ameliorer-echecs) : échecs des tickets « Chercher une meilleure qualité » (scripts/qualite/ameliorer.py). Hors ligne :
faux Radarr / Sonarr en mémoire, dossiers temporaires, aucun secret lu, aucune requête (lancer sous « unshare -n », python3 -I).

  1. classement des erreurs : délai, connexion refusée, 5xx, 429 -> passagère ; 404 / 400 / erreur de logique -> définitive ;
  2. cycle : une erreur passagère ne termine plus un ticket de plus d'une heure : nouvel essai espacé (5, 10, 20... min, plafond 1 h),
     noté dans l'historique du ticket ; au 6e échec consécutif : échec « Abandon après 6 essais » (notifié une fois) ; 404 : échec tout de suite ;
     un passage réussi remet le compteur à zéro ; un nouvel essai repasse par traiter_film (budget des indexeurs vérifié, rien de contourné) ;
  3. mesure impossible / version meilleure pas encore en cache : plus jamais « Déjà la meilleure version disponible » : « Rien de mieux prêt
     tout de suite : nouvel essai le … » (repris par relance_due au bout de 7 jours) ;
  4. --simuler n'écrit rien : ni tentative, ni mesure, ni « à choisir » ;
  5. --anime relâche le verrou partagé ameliorer.lock pendant ses attentes (un ticket manuel peut passer), le reprend ensuite."""
import fcntl, importlib.util, json, os, socket, sqlite3, sys, tempfile, time, types, urllib.error

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('AMELIORER_PY') or os.path.normpath(os.path.join(ICI, '..', 'qualite', 'ameliorer.py'))
D = tempfile.mkdtemp(prefix='ameliorer-echecs-')
os.environ['QUALITE_DONNEES'] = D
sys.path.insert(0, os.path.dirname(SRC))
spec = importlib.util.spec_from_file_location('ameliorer_essai', SRC)
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
Q = A.Q
Q.DONNEES = D; Q.DB = D + '/etat.db'
A.TICKETS = D + '/tickets'; A.JOURNAL = D + '/ameliorer.log'; A.VERROU = D + '/ameliorer.lock'; A.ETAT_ANIME = D + '/anime-etat.json'
A.DERNIERE_RECHERCHE = D + '/derniere-recherche'
if hasattr(A, 'VERROU_ANIME'): A.VERROU_ANIME = D + '/ameliorer-anime.lock'
A.UID, A.GID = os.getuid(), os.getgid()
NOTIFS = []
A.notifier = lambda titre, msg, *a, **k: NOTIFS.append(msg)
Q.ntfy = lambda *a, **k: None
A.pause_recherche = lambda: None
A.CM.film_protege = lambda i: False

ok = ko = 0
def v(nom, c, info=''):
    global ok, ko
    if c: ok += 1
    else: ko += 1; print('ÉCHEC', nom, str(info)[:300])

def essai(nom, f):
    """Une vérification qui lève (fonction absente avant le correctif) compte comme un échec, sans arrêter la série."""
    try: f()
    except Exception as e: v(nom, False, '%s : %s' % (type(e).__name__, e))

def http(code):
    return urllib.error.HTTPError('http://127.0.0.1:7878/api/v3/movie/1', code, 'x', {}, None)

# ----------------------------------------------------------------------------- 1. classement
def t_classement():
    cl = A.classer_erreur
    for ex in (http(500), http(502), http(503), http(429), urllib.error.URLError(ConnectionRefusedError(111, 'refused')),
               TimeoutError('timed out'), socket.timeout('timed out'), ConnectionResetError(), json.JSONDecodeError('x', '', 0),
               OSError(5, 'Input/output error'), sqlite3.OperationalError('database is locked')):
        v('passagère : %s' % type(ex).__name__ + (' %s' % ex.code if hasattr(ex, 'code') else ''), cl(ex) == 'passagere', cl(ex))
    for ex in (http(404), http(400), http(401), KeyError('movieFile'), RuntimeError('profil introuvable : x')):
        v('définitive : %s' % type(ex).__name__ + (' %s' % ex.code if hasattr(ex, 'code') else ''), cl(ex) == 'definitive', cl(ex))
essai('classement des erreurs', t_classement)

# ----------------------------------------------------------------------------- 2. cycle : nouvel essai borné
class FauxArr:
    def __init__(self, nom): self.nom = nom; self.appels = []
    def __call__(self, m, p, corps=None, **k):
        self.appels.append((m, p))
        if p.startswith('/health'): return []
        raise AssertionError('appel inattendu %s %s' % (m, p))
Q.Arr = FauxArr
A.Prowlarr = lambda: None
DB = sqlite3.connect(':memory:'); DB.row_factory = sqlite3.Row
DB.execute('CREATE TABLE tentatives(film_id INTEGER, release TEXT, date TEXT, resultat TEXT)')
A.init_db = lambda: DB
os.makedirs(A.TICKETS, exist_ok=True)

def poser(t):
    with open('%s/%s-%s.json' % (A.TICKETS, t['genre'], t['id']), 'w') as h: json.dump(t, h)
def lire(t):
    return json.load(open('%s/%s-%s.json' % (A.TICKETS, t['genre'], t['id'])))

COMPORTEMENT = {}
APPELS = []
def faux_suivre(radarr, db, t):
    APPELS.append(t['id']); x = COMPORTEMENT[t['id']]
    if isinstance(x, BaseException): raise x
    return x
A.suivre_film = faux_suivre

def t_cycle():
    deux_h = int(time.time()) - 2 * 3600
    t = {'genre': 'movie', 'id': 11, 'saison': None, 'etat': 'envoye', 'message': 'Envoyé : 1080p -> 2160p', 'debut': deux_h, 'maj': deux_h, 'faits': [], 'titre': 'Film A'}
    poser(t); COMPORTEMENT[11] = http(500); NOTIFS.clear()
    A.cycle(); d = lire(t)
    v('500 sur un ticket de 2 h : pas d\'échec, ticket gardé « envoye »', d['etat'] == 'envoye', d)
    v('500 : message du ticket inchangé', d['message'] == 'Envoyé : 1080p -> 2160p', d.get('message'))
    v('500 : essai noté (compteur 1, historique daté)', d.get('erreurs_suite') == 1 and len(d.get('erreurs') or []) == 1
      and d['erreurs'][0].get('classe') == 'passagere' and 'HTTPError 500' in d['erreurs'][0].get('erreur', '') and d['erreurs'][0].get('date'), d)
    v('500 : nouvel essai prévu dans 5 min', abs(d.get('reessai_erreur', 0) - (time.time() + 300)) < 30, d.get('reessai_erreur'))
    v('500 : aucune notification', not NOTIFS, NOTIFS)
    v('ticket encore lisible par la page (champs ajoutés seulement)', Q.valider_ticket(d) == [], Q.valider_ticket(d))
    APPELS.clear(); A.cycle()
    v('avant l\'heure du nouvel essai : ticket non retraité', 11 not in APPELS, APPELS)
    delais = [d['reessai_erreur'] - d['maj']]
    for i in range(2, 7):
        d = lire(t); d['reessai_erreur'] = 0; poser(d)
        A.cycle(); d = lire(t)
        if i < 6: delais.append(d['reessai_erreur'] - d['maj'])
    v('espacement exponentiel borné : 5, 10, 20, 40, 60 min', [round(x / 60) for x in delais] == [5, 10, 20, 40, 60], delais)
    v('6e échec : échec final « Abandon après 6 essais »', d['etat'] == 'echec' and d['message'].startswith('Abandon après 6 essais'), d.get('message'))
    v('6e échec : raison visible (abandon après 6 essais), 6 lignes d\'historique', d.get('raison_echec') == 'abandon après 6 essais' and len(d['erreurs']) == 6, d)
    v('6e échec : notifié une seule fois', len(NOTIFS) == 1 and 'Abandon après 6 essais' in NOTIFS[0], NOTIFS)
    v('journal : abandon écrit', 'Abandon après 6 essais' in open(A.JOURNAL).read())

    t2 = dict(t, id=12, titre='Film B'); poser(t2); COMPORTEMENT[12] = http(404); NOTIFS.clear()
    A.cycle(); d = lire(t2)
    v('404 (film supprimé de Radarr) : échec définitif tout de suite', d['etat'] == 'echec' and 'définitive' in d['message'] and d.get('erreurs_suite') == 1, d)

    t3 = dict(t, id=13, titre='Film C', debut=int(time.time())); poser(t3); COMPORTEMENT[13] = urllib.error.URLError(ConnectionRefusedError(111, 'refused'))
    A.cycle(); d = lire(t3)
    v('connexion refusée (ticket récent) : nouvel essai noté', d['etat'] == 'envoye' and d.get('erreurs_suite') == 1, d)
    d['reessai_erreur'] = 0; poser(d); COMPORTEMENT[13] = ('envoye', d['message'])
    A.cycle(); d = lire(t3)
    v('passage réussi : compteur remis à zéro, historique gardé', d.get('erreurs_suite') == 0 and 'reessai_erreur' not in d and len(d.get('erreurs') or []) == 1, d)

    # un nouvel essai repasse par traiter_film : le budget des indexeurs est vérifié comme d'habitude (rien n'est contourné)
    class Radarr(FauxArr):
        def __call__(self, m, p, corps=None, **k):
            self.appels.append((m, p))
            if p == '/movie/21': return {'id': 21, 'title': 'Film D', 'path': '/data/library/movies/D', 'tmdbId': 5}
            if p.startswith('/release'): raise AssertionError('recherche hors budget')
            raise AssertionError(p)
    vrai_etat, vrai_budget = Q.etat_film, Q.budget_requetes
    Q.etat_film = lambda db, f: {'qualite': 'Bluray-1080p', 'res': 1080, 'dv': 'aucun', 'hdr': 'SDR', 'fichier_id': 3}
    Q.budget_requetes = lambda cout, fond=True: (False, 'budget pris')
    radarr = Radarr('radarr'); Q.Arr = lambda nom: radarr if nom == 'radarr' else FauxArr(nom)
    t4 = {'genre': 'movie', 'id': 21, 'saison': None, 'etat': 'demande', 'message': 'x', 'debut': deux_h, 'maj': deux_h, 'faits': [],
          'erreurs_suite': 2, 'reessai_erreur': 0, 'erreurs': [{'date': 'x', 'essai': 2, 'classe': 'passagere', 'erreur': 'HTTPError 503'}]}
    poser(t4); A.cycle(); d = lire(t4)
    v('nouvel essai : budget des indexeurs respecté (quota, aucune recherche)', d['etat'] == 'quota' and not any(p.startswith('/release') for _, p in radarr.appels), (d, radarr.appels))
    Q.etat_film, Q.budget_requetes, Q.Arr = vrai_etat, vrai_budget, FauxArr
essai('cycle : erreurs passagères', t_cycle)

# ----------------------------------------------------------------------------- 3 et 4. traiter_film : phrases honnêtes, simulation sans écriture
ETAT = {'qualite': 'Remux-1080p', 'res': 1080, 'dv': 'aucun', 'hdr': 'SDR', 'fichier_id': 3, 'chemin': '/data/x.mkv', 'tier': 20, 'langues': {'fre', 'eng'}}
def cand(h):
    return {'rel': {'infoHash': h, 'title': 'Film.2160p.Remux-G', 'quality': {'quality': {'name': 'Remux-2160p', 'resolution': 2160}},
                    'indexer': 'C411 (Prowlarr)', 'size': 50e9}, 'tier': 40, 'dv': 'aucun'}
class RadarrFilm(FauxArr):
    def __call__(self, m, p, corps=None, **k):
        self.appels.append((m, p))
        if p == '/movie/31': return {'id': 31, 'title': 'Film E', 'path': '/data/library/movies/E', 'tmdbId': 7, 'originalLanguage': {'name': 'English'}}
        if p.startswith('/release'): return [{'x': 1}]
        if p == '/health': return []
        raise AssertionError('écriture interdite : %s %s' % (m, p))
MESURES, A_CHOISIR = [], []
fmap = types.ModuleType('mesure_avant_prise')
fmap.REPONSE = (True, None, '')
def fconfirmer(film, c, etat):
    MESURES.append(c['rel']['infoHash']); g, c2, m = fmap.REPONSE; return g, (c2 or c), m
fmap.confirmer = fconfirmer
sys.modules['mesure_avant_prise'] = fmap
Q.etat_film = lambda db, f: dict(ETAT)
Q.budget_requetes = lambda cout, fond=True: (True, 0)
Q.meilleur_que = lambda c, e: c['tier'] > e['tier']
Q.verdict_remplacement = lambda c, e: ('remplace', '')
Q.noter_a_choisir = lambda *a: A_CHOISIR.append(a)
Q.DERNIERS_A_CHOISIR = []

def traiter(cache, simuler=False, reponse=(True, None, ''), h='aa' * 20, ach=False):
    Q.candidats = lambda film, etat, rel: [cand(h)]
    Q.en_cache_alldebrid = lambda x: cache
    if ach: Q.verdict_remplacement = lambda c, e: ('a-choisir', 'son perdu')
    else: Q.verdict_remplacement = lambda c, e: ('remplace', '')
    fmap.REPONSE = reponse; MESURES.clear(); A_CHOISIR.clear(); DB.execute('DELETE FROM tentatives'); DB.commit()
    t = {'genre': 'movie', 'id': 31, 'debut': int(time.time()), 'faits': []}
    return A.traiter_film(RadarrFilm('radarr'), FauxArr('sonarr'), DB, t, simuler)

def t_phrases():
    etat, msg = traiter(False)
    v('meilleure version pas en cache : pas « Déjà la meilleure »', 'Déjà la meilleure' not in msg and msg.startswith('Rien de mieux prêt tout de suite : nouvel essai le'), msg)
    v('pas en cache : la version de départ et la raison sont dites', '1080p Remux' in msg and 'pas prête' in msg, msg)
    tk = {'etat': etat, 'message': msg, 'maj': int(time.time()) - 8 * 86400}
    v('pas en cache : relancé au bout de 7 jours (relance_due)', A.relance_due(tk), tk)
    etat, msg = traiter(True, reponse=(False, None, 'mesure impossible (indisponible chez le débrideur (URLError))'))
    v('mesure impossible : pas « Déjà la meilleure », nouvel essai daté', etat == 'aucune' and msg.startswith('Rien de mieux prêt tout de suite : nouvel essai le') and 'mesure' in msg, msg)
    v('mesure impossible : aucune tentative notée (version retentée)', DB.execute('SELECT COUNT(*) FROM tentatives').fetchone()[0] == 0)
    etat, msg = traiter(True, reponse=(False, None, 'cadence 25 i/s (film accéléré de 4 %)'))
    v('écartée sur mesure (hors simulation) : tentative notée comme avant', DB.execute('SELECT COUNT(*) FROM tentatives').fetchone()[0] == 1)
    Q.meilleur_que = lambda c, e: False
    etat, msg = traiter(True)
    v('rien de meilleur vu : « Déjà la meilleure version disponible » gardé', etat == 'aucune' and msg.startswith('Déjà la meilleure version disponible'), msg)
    Q.meilleur_que = lambda c, e: c['tier'] > e['tier']
essai('phrases sans prise (films)', t_phrases)

def t_simuler():
    etat, msg = traiter(True, simuler=True, reponse=(False, None, 'cadence 25 i/s (film accéléré de 4 %)'))
    v('--simuler : aucune mesure lancée chez le débrideur (ni journal de mesures)', MESURES == [], MESURES)
    v('--simuler : aucune tentative écrite', DB.execute('SELECT COUNT(*) FROM tentatives').fetchone()[0] == 0)
    v('--simuler : décision affichée', etat == 'simule' and msg.startswith('SIMULATION'), (etat, msg))
    Q.meilleur_que = lambda c, e: False
    etat, msg = traiter(True, simuler=True, ach=True)
    v('--simuler : aucune version « à choisir » notée', A_CHOISIR == [], A_CHOISIR)
    etat, msg = traiter(True, simuler=False, ach=True)
    v('hors simulation : « à choisir » toujours noté', len(A_CHOISIR) == 1, A_CHOISIR)
    Q.meilleur_que = lambda c, e: c['tier'] > e['tier']
essai('simulation sans écriture', t_simuler)

# ----------------------------------------------------------------------------- 5. --anime : verrou relâché pendant les attentes
def t_anime():
    serie = {'id': 77, 'title': 'Anime X', 'genres': ['Animation'], 'originalLanguage': {'name': 'Japanese'}, 'monitored': True,
             'qualityProfileId': 1, 'seriesType': 'anime', 'path': '/data/library/tv/X'}
    class Sonarr(FauxArr):
        def __call__(self, m, p, corps=None, **k):
            if p == '/qualityprofile': return [{'id': 1, 'name': 'Anime VO (MULTi/VOSTFR)'}]
            if p == '/series': return [dict(serie)]
            raise AssertionError(p)
    Q.Arr = lambda nom: Sonarr(nom)
    reponses = [('quota', 'Budget de recherches des indexeurs atteint : nouvel essai automatique.'), ('quota', 'idem'), ('aucune', 'rien')]
    A.traiter_serie = lambda *a, **k: reponses.pop(0)
    libre, tenu_apres = [], []
    def verrou_libre():
        h = open(A.VERROU, 'a')
        try:
            fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(h, fcntl.LOCK_UN); return True
        except BlockingIOError:
            return False
        finally:
            h.close()
    vrai_time = A.time
    A.time = types.SimpleNamespace(time=time.time, sleep=lambda s: libre.append(verrou_libre()))
    A.ATTENTE_BUDGET = 0
    argv = sys.argv; sys.argv = ['ameliorer.py', '--anime']
    try:
        A.main()
    finally:
        sys.argv = argv; A.time = vrai_time
    v('--anime : deux attentes, verrou libre pendant chacune', libre == [True, True], libre)
    v('--anime : passage mené au bout après les attentes', not reponses and json.load(open(A.ETAT_ANIME))['series']['77']['etat'] == 'aucune')
essai('anime : verrou pendant les attentes', t_anime)

print('ameliorer-echecs : %d vérifications, %d échec(s)' % (ok + ko, ko)); sys.exit(1 if ko else 0)
