#!/usr/bin/env python3
"""V3-02 (19/12/2026) : rattrapage nocturne de la bibliothèque Kodi (SPEC-PRODUIT § 3.8, B3-08).

Compare les fichiers importés par Radarr et Sonarr pendant les dernières HEURES (24 par défaut, date d'ajout du fichier Arr)
avec les fiches Kodi (VideoLibrary.GetMovies / GetEpisodes, champ `file`, LECTURE SEULE) et liste ceux qui manquent dans Kodi.
C'est le filet de sécurité qui permettra de passer `videolibrary.updateonstartup` à faux (V3-02) après 7 jours de V1-08 sans défaut.

usage : python3 -I kodi-rattrapage.py --verifier [--heures N]   observation : rapport + journal, rien n'est mis en file ; sans
                                                                 --heures : TOUTE la bibliothèque (tele-complete-20261227), notification
                                                                 seulement si la liste des absents a changé depuis le passage précédent
        python3 -I kodi-rattrapage.py --rattraper [--heures N]  ajoute les absents DUS à la file V1-08 (config/demandes/data/biblio-file.jsonl,
                                                                 sous DEMANDES-VERROU) ; kodi-biblio-file.py les scanne ensuite (dossier seul).
        python3 -I kodi-rattrapage.py --auto                    passage de la minuterie (toutes les heures, kodi-rattrapage-20261228) :
                                                                 relevé COMPLET une fois par jour (premier passage après 06:00) avec remise en
                                                                 file des absents dus ; entre deux, passage LÉGER : seuls les absents dont le
                                                                 délai est échu sont relus dans Kodi (filtre path, leur dossier seul) et remis
                                                                 en file ; aucun absent dû : rien n'est lu, ni sur la box ni dans les Arr.
Les imports de moins de 15 min sont ignorés (file V1-08 en cours). Journal : sauvegardes/kodi-rattrapage/AAAAMMJJ.json
Code 0 : rien ne manque (ou rattrapage déposé, ou rien de dû) ; 3 : absents restants (observation : une notification ntfy si la liste a changé) ;
1 : erreur.
tele-complete-20261227 : les 117 épisodes des Mystérieuses Cités d'Or, absents depuis le 26/12, n'étaient signalés qu'une nuit (fenêtre de 24 h) :
toute la bibliothèque Kodi étant déjà lue, la comparaison porte sur tous les fichiers d'Arr, quel que soit leur âge (champ « anciens » du journal).

kodi-rattrapage-20261228 (fiabilisation) :
  (a) un absent n'est plus abandonné après deux analyses : tant que son fichier est sur la station (vu comme media-samba le voit : /srv-media =
      /srv/media/library, /srv-trident = /srv/media/trident, liens /mnt/debrid suivis vers /srv/media/debrid), il est remis en file avec un délai
      croissant (DELAIS : tout de suite, puis 1 h, 6 h, 24 h, puis tous les jours). État : sauvegardes/kodi-rattrapage/absents.json (date à
      laquelle il a été vu absent pour la première fois, nombre d'essais, dernier essai) ; un absent revenu dans Kodi en sort. Un fichier
      introuvable sur la station n'est pas remis en file (une analyse n'y changerait rien) : il est signalé « introuvable ». Chaque titre est
      dit « absent depuis N jours » ; au-delà de SIGNALER_JOURS (3), le contrôle de la nuit le signale, sans sonnerie (controle-nuit.py).
  (b) rapport regroupé par dossier de série ou de film, titre propre (titre Arr et année, plus le nom de fichier) : « 1 série entière absente
      (117 épisodes) » au lieu de 117 lignes ; champs « groupes » et « resume » du journal (lus par controle-nuit.py).
Aucune écriture sur la box, aucun scan direct, aucun Clean. Secrets lus dans secrets/*.env, jamais affichés.
audits-20261227 : la lecture de la bibliothèque Kodi n'est faite que box libre (lib_commun.kodi_libre : aucune lecture, pause comprise, et
télécommande au repos depuis 2 min) ; sinon le passage est sauté (code 0, message), repris au suivant.
Box injoignable (éteinte, en veille, pause d'absence) : code 1 (échec visible du service), comme avant (reprise après contre-vérification).
Retour arrière : git revert du commit kodi-rattrapage-20261228 ; absents.json peut être supprimé sans risque (il est reconstruit).
"""
import datetime, glob, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc
import verrous; verrous.sigterm()   # REVUE-CODE I-5 : SIGTERM -> finally exécuté, verrou rendu
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qualite'))
import qualite_lib as Q

PILE = '/srv/media-stack'
FILE = PILE + '/config/demandes/data/biblio-file.jsonl'
DVERROU = PILE + '/DEMANDES-VERROU'
JOURNAL = PILE + '/sauvegardes/kodi-rattrapage'
FAITS = PILE + '/sauvegardes/kodi-biblio-file/biblio-file.jsonl.fait-*'   # files traitées par kodi-biblio-file.py
ARR_LOCAL = [('/data/library/tv/', '/srv/media/library/tv/'), ('/data/trident/series/', '/srv/media/trident/Séries/')]
# kodi-rattrapage-20261228 : où media-samba lit le fichier (montages du conteneur : /srv-media = /srv/media/library, /srv-trident/films et
# /srv-trident/series = /srv/media/trident/Films et Séries, /mnt/debrid = /srv/media/debrid) : la vue de l'hôte est celle du partage.
ARR_DISQUE = [('/data/library/', '/srv/media/library/'), ('/data/trident/films/', '/srv/media/trident/Films/'),
              ('/data/trident/series/', '/srv/media/trident/Séries/')]
DEBRID = ('/mnt/debrid/', '/srv/media/debrid/')
STATION = '10.0.0.10'
ARR_KODI = [('/data/library/movies/', f'smb://{STATION}/media/movies/'), ('/data/library/tv/', f'smb://{STATION}/media/tv/'),
            ('/data/trident/films/', f'smb://{STATION}/trident/films/'), ('/data/trident/series/', f'smb://{STATION}/trident/series/')]
DELAIS = (0, 3600, 6 * 3600, 24 * 3600)   # attente avant l'essai n° 1, 2, 3, puis chacun des suivants (tous les jours)
TOLERANCE = 900                           # minuterie à l'heure pile + aléa de 5 min : un délai échu à 15 min près compte
SIGNALER_JOURS = 3                        # au-delà, controle-nuit.py le dit (sans sonnerie)
HEURE_COMPLET = 6                         # --auto : relevé complet au premier passage après 06:00
MAINTENANT = time.time                    # remplacé par les essais


def rpc(methode, params=None, delai=180):
    return lc.kodi_rpc(methode, params, timeout=delai)      # lib_commun (22/12/2026) : principale puis repli CPL 10.0.0.21, liste noire, erreurs claires


def vers_kodi(p):
    for a, k in ARR_KODI:
        if p.startswith(a): return k + p[len(a):]
    return None


def date_arr(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


def analyses():
    """-> {chemin Arr: [dates des analyses]} d'après les files traitées et archivées (nom : …fait-AAAAMMJJ-HHMMSS)."""
    d = {}
    for f in glob.glob(FAITS):
        try:
            t = time.mktime(time.strptime(f.rsplit('.fait-', 1)[1], '%Y%m%d-%H%M%S'))
            lignes = open(f, encoding='utf-8').read().splitlines()
        except (OSError, ValueError):
            continue
        vus = set()
        for l in lignes:
            try: vus.update(json.loads(l).get('nouveaux') or [])
            except (ValueError, AttributeError): pass
        for p in vus: d.setdefault(p, []).append(t)
    return d


def sans_nfo(p):
    """Vrai si ce fichier de série n'a pas de NFO d'épisode à côté de lui."""
    for a, l in ARR_LOCAL:
        if p.startswith(a): return not os.path.lexists(lc.chemin_lisible(os.path.splitext(l + p[len(a):])[0] + '.nfo'))   # chemins-conteneur-hote-20261229
    return False


def sur_disque(p):
    """kodi-rattrapage-20261228 : le fichier est-il lisible par le partage Samba ? Lien vers /mnt/debrid suivi sur l'hôte (/srv/media/debrid).
    -> True / False ; None : chemin hors des racines connues (traité comme présent)."""
    for a, l in ARR_DISQUE:
        if p.startswith(a):
            loc = l + p[len(a):]
            break
    else:
        return None
    try:
        loc = lc.chemin_lisible(loc)      # chemins-conteneur-hote-20261229 : série du Trident déplacée sur le pool, vue aussi sans le lien /data/library de la station
        if os.path.islink(loc):
            c = os.readlink(loc)
            if c.startswith(DEBRID[0]): c = DEBRID[1] + c[len(DEBRID[0]):]
            elif not os.path.isabs(c): c = os.path.join(os.path.dirname(loc), c)
            return os.path.exists(c)
        return os.path.exists(loc)
    except OSError:
        return False


def lignes_journal(n=14):
    """-> lignes (dict) des n derniers fichiers du journal, de la plus récente à la plus ancienne."""
    out = []
    for f in sorted(glob.glob(JOURNAL + '/[0-9]*.json'), reverse=True)[:n]:
        try:
            brutes = open(f, encoding='utf-8').read().splitlines()
        except OSError:
            continue
        for l in reversed(brutes):
            try: out.append(json.loads(l))
            except ValueError: pass
    return out


def quand(r):
    try: return time.mktime(time.strptime(r['date'], '%Y-%m-%d %H:%M:%S'))
    except (KeyError, TypeError, ValueError): return None


def absents_precedents():
    """tele-complete-20261227 : -> chemins absents au dernier relevé COMPLET (champ « complet ») du journal, ou None s'il n'y en a pas."""
    for r in lignes_journal():
        if r.get('complet'): return {m['chemin'] for m in r['manquants']}
    return None


def vus_absents_avant():
    """kodi-rattrapage-20261228 : -> {chemin: date du premier relevé (14 derniers jours du journal) qui l'a vu absent}."""
    d = {}
    for r in lignes_journal():
        t = quand(r)
        for m in r.get('manquants') or []:
            if t and isinstance(m, dict) and m.get('chemin'): d[m['chemin']] = min(t, d.get(m['chemin'], t))
    return d


def besoin_complet(t):
    """--auto : vrai s'il est au moins HEURE_COMPLET h et qu'aucun relevé complet n'a eu lieu depuis aujourd'hui HEURE_COMPLET h."""
    jour = datetime.datetime.fromtimestamp(t)
    repere = jour.replace(hour=HEURE_COMPLET, minute=0, second=0, microsecond=0).timestamp()
    if t < repere: return False
    der = next((quand(r) for r in lignes_journal(3) if r.get('complet')), None)
    return der is None or der < repere


def lire_etat():
    try:
        e = json.load(open(JOURNAL + '/absents.json', encoding='utf-8'))
        return e if isinstance(e, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_etat(e):
    os.makedirs(JOURNAL, exist_ok=True)
    tmp = JOURNAL + '/absents.json.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(e, f, ensure_ascii=False, indent=0)
    os.replace(tmp, JOURNAL + '/absents.json')


def du(entree, t):
    """Un nouvel essai est-il dû ? Délai croissant : tout de suite, puis 1 h, 6 h, 24 h, puis tous les jours (TOLERANCE près)."""
    n = int(entree.get('essais') or 0)
    return n == 0 or t - float(entree.get('dernier') or 0) >= DELAIS[min(n, len(DELAIS) - 1)] - TOLERANCE


def jours(t, premier):
    return max(0, int((t - premier) // 86400))


def regrouper(manquants, totaux, t):
    """(b) -> un groupe par dossier de série ou de film : titre propre, absents / fichiers connus d'Arr, entier, absent depuis N jours."""
    g = {}
    for m in manquants:
        cle = (m['genre'], m['dossier'])
        x = g.setdefault(cle, {'genre': m['genre'], 'dossier': m['dossier'], 'titre': m['nom'], 'tmdb': m.get('tmdb'), 'absents': 0,
                               'total': totaux.get(cle, 0), 'introuvables': 0, 'premier': m['premier']})
        x['absents'] += 1
        x['introuvables'] += m['sur_disque'] is False
        x['premier'] = min(x['premier'], m['premier'])
    out = []
    for x in g.values():
        x['total'] = max(x['total'], x['absents'])
        x['entier'] = x['absents'] >= x['total']
        x['jours'] = jours(t, x['premier'])
        out.append(x)
    return sorted(out, key=lambda x: (-x['jours'], -x['absents'], x['titre']))


def pl(n, mot, pluriel=None):
    return f"{n} {mot if n == 1 else (pluriel or mot + 's')}"


def phrase(x):
    """Une ligne lisible par groupe, ex. « The Mysterious Cities of Gold (1982) : série entière (117 épisodes), absente depuis 2 jours »."""
    if x['genre'] == 'movie':
        s, fem = f"film {x['titre']}", ''
    elif x['entier']:
        s, fem = f"{x['titre']} : série entière ({pl(x['absents'], 'épisode')})", 'e'
    else:
        s, fem = f"{x['titre']} : {pl(x['absents'], 'épisode')} sur {x['total']}", ''
    if x['jours'] >= 1:
        s += f", absent{fem} depuis {pl(x['jours'], 'jour')}"
    if x['introuvables']:
        s += f", {pl(x['introuvables'], 'fichier introuvable', 'fichiers introuvables')} sur la station"
    return s


def resume(groupes):
    """« 1 série entière absente (117 épisodes) ; 2 séries incomplètes (5 épisodes) ; 1 film absent »."""
    ent = [x for x in groupes if x['genre'] == 'tv' and x['entier']]
    inc = [x for x in groupes if x['genre'] == 'tv' and not x['entier']]
    fil = [x for x in groupes if x['genre'] == 'movie']
    p = []
    if ent: p.append(f"{pl(len(ent), 'série entière absente', 'séries entières absentes')} ({pl(sum(x['absents'] for x in ent), 'épisode')})")
    if inc: p.append(f"{pl(len(inc), 'série incomplète', 'séries incomplètes')} ({pl(sum(x['absents'] for x in inc), 'épisode absent', 'épisodes absents')})")
    if fil: p.append(pl(len(fil), 'film absent', 'films absents'))
    return ' ; '.join(p) or 'aucun absent'


def nom_propre(titre, annee):
    titre = (titre or '?').strip()
    return titre if not annee or re.search(r'\(\d{4}\)\s*$', titre) else f"{titre} ({annee})"


def code_episode(chemin):
    m = re.search(r'\bS(\d{1,3})E(\d{1,4})', chemin.rsplit('/', 1)[-1], re.I)
    return f"S{int(m[1]):02d}E{int(m[2]):02d}" if m else chemin.rsplit('/', 1)[-1][:60]


def mettre_en_file(liste, t, etat):
    """Dépose les lignes de rattrapage sous DEMANDES-VERROU ; compte l'essai dans l'état. -> nombre déposé, ou None si le verrou est pris."""
    if not liste: return 0
    verrous.surveiller(DVERROU)   # REVUE-CODE I-5 / M-26 : verrou périmé retiré (alerte), verrou tenu > 60 min signalé
    try:
        fd = os.open(DVERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return None
    try:
        os.write(fd, f'kodi-rattrapage pid {os.getpid()} {time.strftime("%F %T")}\n'.encode()); os.close(fd)
        with open(FILE, 'a', encoding='utf-8') as f:
            for m in liste:
                f.write(json.dumps({'t': int(t), 'genre': m['genre'], 'ev': 'Rattrapage', 'tmdb': m['tmdb'], 'dossier': m['dossier'],
                                    'nouveaux': [m['chemin']], 'anciens': [], 'upgrade': False}, ensure_ascii=False) + '\n')
    finally:
        if open(DVERROU).read().startswith('kodi-rattrapage'): os.remove(DVERROU)
    for m in liste:
        e = etat[m['chemin']]
        e['essais'] = int(e.get('essais') or 0) + 1
        e['dernier'] = int(t)
    return len(liste)


def journaliser(t, rapport):
    os.makedirs(JOURNAL, exist_ok=True)
    with open(f"{JOURNAL}/{time.strftime('%Y%m%d', time.localtime(t))}.json", 'a', encoding='utf-8') as j:
        j.write(json.dumps(rapport, ensure_ascii=False) + '\n')


def passage_leger(t, etat, dus):
    """--auto entre deux relevés complets : relit dans Kodi le seul dossier de chaque absent dû (filtre path), remet en file ceux qui
    manquent toujours et dont le fichier est sur la station. Aucune lecture d'Arr."""
    par_dossier = {}
    for c in dus:
        par_dossier.setdefault((etat[c]['genre'], etat[c]['dossier']), []).append(c)
    repares, remettre, introuvables = [], [], []
    for (genre, dossier), chemins in par_dossier.items():
        dk = vers_kodi(dossier.rstrip('/') + '/')
        if dk is None: continue
        filtre = {'filter': {'field': 'path', 'operator': 'startswith', 'value': dk}, 'properties': ['file']}
        if genre == 'movie':
            vus = {m['file'] for m in (rpc('VideoLibrary.GetMovies', filtre, 120) or {}).get('movies', [])}
        else:
            vus = {e['file'] for e in (rpc('VideoLibrary.GetEpisodes', filtre, 180) or {}).get('episodes', [])}
        for c in chemins:
            if vers_kodi(c) in vus:
                repares.append(c)
            elif sur_disque(c) is False:
                introuvables.append(c)
            else:
                remettre.append(dict(etat[c], chemin=c))
    for c in repares: etat.pop(c, None)
    for c in introuvables:              # pas d'analyse inutile, mais le délai croissant s'applique aussi à la relecture
        etat[c]['essais'] = int(etat[c].get('essais') or 0) + 1; etat[c]['dernier'] = int(t)
    n = mettre_en_file(remettre, t, etat)
    ecrire_etat(etat)
    journaliser(t, {'date': time.strftime('%F %T', time.localtime(t)), 'leger': True, 'complet': False, 'dus': len(dus), 'repares': len(repares),
                    'remis': n or 0, 'introuvables': len(introuvables), 'mode': '--auto'})
    print(f"passage léger : {len(dus)} absent(s) dû(s) relu(s) dans Kodi ; {len(repares)} revenu(s), "
          + (f"{n} remis en file" if n is not None else f"DEMANDES-VERROU pris : {len(remettre)} remise(s) reportée(s)")
          + (f", {len(introuvables)} introuvable(s) sur la station" if introuvables else ''))
    return 3 if etat else 0


def main(a):
    if not a or a[0] not in ('--verifier', '--rattraper', '--auto'):
        print(__doc__); return 2
    mode, t = a[0], MAINTENANT()
    heures = float(a[a.index('--heures') + 1]) if '--heures' in a else 24.0 if mode == '--rattraper' else None   # None : toute la bibliothèque
    etat = lire_etat()
    leger = mode == '--auto' and not besoin_complet(t)
    dus = [c for c, e in etat.items() if isinstance(e, dict) and e.get('genre') in ('movie', 'tv') and e.get('dossier') and du(e, t)] if leger else []
    if leger and not dus:
        print(f"aucun absent à relancer maintenant ({len(etat)} suivi(s)) : box et Arr non lus"); return 3 if etat else 0
    # audits-20261227 (reprise après contre-vérification) : box injoignable (éteinte, en veille, pause d'absence) = ÉCHEC visible (code 1,
    # comme avant le lot) ; seule une box OCCUPÉE fait sauter le passage en silence (code 0). kodi_libre rend False dans les deux cas.
    try:
        lecture = rpc('Player.GetActivePlayers', None, 15)
    except Exception as ex:
        print(f'box Kodi injoignable ({type(ex).__name__} : {ex}) : rattrapage impossible, repris au passage suivant', file=sys.stderr)
        return 1
    if lecture or not lc.kodi_libre():   # audits-20261227 : jamais de lecture de toute la bibliothèque pendant un film
        print('box occupée (lecture en cours, télécommande utilisée depuis moins de 2 min) : rattrapage sauté, repris au passage suivant')
        return 0
    if leger:
        return passage_leger(t, etat, dus)
    debut = 0 if heures is None else t - heures * 3600; fin = t - 900
    imports, totaux = [], {}   # imports : (genre, chemin Arr, dossier Arr, tmdb, nom propre, titre, date d'ajout) ; totaux : fichiers par dossier
    for f in Q.Arr('radarr')('GET', '/movie'):
        mf = f.get('movieFile') if f.get('hasFile') else None
        if not mf: continue
        totaux[('movie', f['path'])] = 1
        if debut <= date_arr(mf['dateAdded']) <= fin:
            nom = nom_propre(f['title'], f.get('year'))
            imports.append(('movie', mf['path'], f['path'], f.get('tmdbId'), nom, nom, date_arr(mf['dateAdded'])))
    sonarr = Q.Arr('sonarr')
    for s in sonarr('GET', '/series'):
        st = s.get('statistics') or {}
        if not st.get('episodeFileCount'): continue
        nom = nom_propre(s['title'], s.get('year'))
        for ef in sonarr('GET', f"/episodefile?seriesId={s['id']}"):
            totaux[('tv', s['path'])] = totaux.get(('tv', s['path']), 0) + 1
            if debut <= date_arr(ef['dateAdded']) <= fin:   # (b) titre propre : nom de la série + SxxEyy (le nom du fichier reprend déjà la série)
                imports.append(('tv', ef['path'], s['path'], s.get('tmdbId'), nom, f"{nom} {code_episode(ef.get('relativePath') or ef['path'])}", date_arr(ef['dateAdded'])))
    films = {m['file'] for m in rpc('VideoLibrary.GetMovies', {'properties': ['file']}).get('movies', [])}
    episodes = set()
    if any(i[0] == 'tv' for i in imports):
        episodes = {e['file'] for e in rpc('VideoLibrary.GetEpisodes', {'properties': ['file']}, 300).get('episodes', [])}
    manquants, faites, avant_vus = [], analyses(), None
    for genre, p, dossier, tmdb, nom, titre, ajout in imports:
        k = vers_kodi(p)
        if k is None: continue
        if k not in (films if genre == 'movie' else episodes):
            e = etat.get(p)
            if e is None:
                avant_vus = vus_absents_avant() if avant_vus is None else avant_vus
                e = etat[p] = {'premier': int(min(avant_vus.get(p, t), t)), 'essais': 0, 'dernier': 0}
            e.update(genre=genre, dossier=dossier, tmdb=tmdb, titre=titre)
            manquants.append({'genre': genre, 'chemin': p, 'dossier': dossier, 'tmdb': tmdb, 'titre': titre, 'nom': nom, 'ancien': ajout < t - 86400,
                              'analyses': sum(x >= ajout for x in faites.get(p, [])), 'sans_nfo': genre == 'tv' and sans_nfo(p),
                              'sur_disque': sur_disque(p), 'premier': e['premier'], 'essais': e.get('essais', 0), 'jours': jours(t, e['premier'])})
    vus = {m['chemin'] for m in manquants}
    for c in [c for c in etat if c not in vus]:
        g = (etat[c] or {}).get('genre') if isinstance(etat[c], dict) else None
        k = vers_kodi(c) or ''
        # relevé complet : un suivi qui n'est plus absent est revenu dans Kodi (ou a quitté Arr) ; fenêtre : seulement s'il est revenu dans Kodi
        if heures is None or (g == 'movie' and k in films) or (g == 'tv' and k in episodes):
            etat.pop(c)
    groupes = regrouper(manquants, totaux, t)
    deja = [m for m in manquants if m['analyses']]
    introuvables = [m for m in manquants if m['sur_disque'] is False]
    remettre = [m for m in manquants if m['sur_disque'] is not False and du(etat[m['chemin']], t)] if mode != '--verifier' else []
    n = mettre_en_file(remettre, t, etat)
    for m in manquants: m['essais'] = etat[m['chemin']].get('essais', 0)
    ecrire_etat(etat)
    anciens = sum(m['ancien'] for m in manquants)
    avant = absents_precedents() if heures is None else None
    rapport = {'date': time.strftime('%F %T', time.localtime(t)), 'heures': heures or 0, 'complet': heures is None, 'imports': len(imports),
               'manquants': manquants, 'deja': len(deja), 'anciens': anciens, 'mode': mode, 'resume': resume(groupes),
               'groupes': [{k: x[k] for k in ('genre', 'dossier', 'titre', 'absents', 'total', 'entier', 'premier', 'jours', 'introuvables')} for x in groupes],
               'remis': n or 0, 'introuvables': len(introuvables)}
    journaliser(t, rapport)
    portee = 'fichiers Arr en tout' if heures is None else f'imports Arr en {heures:g} h'
    print(f"{len(imports)} {portee} (hors 15 dernières min) ; {len(manquants)} absents de Kodi" + (f', dont {anciens} depuis plus de 24 h' if anciens else ''))
    if manquants: print(f"  {resume(groupes)}")
    for x in groupes[:20]: print(f"  manque : {phrase(x)}")
    if len(groupes) > 20:
        print(f"  liste plafonnée à 20 titres sur {len(groupes)} ; liste complète : {JOURNAL}/{time.strftime('%Y%m%d', time.localtime(t))}.json")
    if deja:
        print(f"{len(deja)} absent(s) DÉJÀ analysé(s) depuis l'import, dont {sum(m['sans_nfo'] for m in deja)} épisode(s) sans NFO "
              f"(numérotation sans doute inconnue de TMDb) : remis en file avec un délai croissant tant que le fichier est sur la station")
    if introuvables:
        print(f"{len(introuvables)} fichier(s) introuvable(s) sur la station : pas remis en file (une analyse n'y changerait rien)")
    if not manquants: return 0
    if mode != '--rattraper' and heures is None and not (avant is not None and avant == {m['chemin'] for m in manquants}):
        try: Q.ntfy('Kodi : rattrapage', f"{resume(groupes)} dans Kodi alors que les fichiers sont dans Radarr/Sonarr"
                    + (f", dont {len(deja)} déjà analysé(s) sans résultat" if deja else '') + '\n' + '\n'.join('• ' + phrase(x) for x in groupes[:8]), 3)
        except Exception: pass
    elif mode == '--verifier' and heures is None:
        print('mêmes absents qu\'au relevé précédent : pas de nouvelle notification')
    elif mode == '--verifier':
        try: Q.ntfy('Kodi : rattrapage', f"{resume(groupes)} dans Kodi (observation V3-02)" + (f", dont {len(deja)} déjà analysé(s) sans résultat" if deja else ''), 3)
        except Exception: pass
    if mode == '--verifier': return 3
    if n is None:
        print(f'DEMANDES-VERROU pris : {len(remettre)} remise(s) reportée(s)'); return 3
    print(f'{n} ajout(s) à la file V1-08' if n else 'rien remis en file maintenant : prochain essai selon le délai croissant (1 h, 6 h, 24 h, puis tous les jours)')
    return 0 if n == len(manquants) and not deja else 3


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        if str(e).startswith('Kodi injoignable'):   # registre-20261219 : box éteinte ou Wi-Fi coupé = report sans alerte d'échec (le contrôle de la nuit le signale)
            print(f'{e} : rattrapage reporté au passage suivant'); sys.exit(0)
        print(f'ERREUR : {e}'); sys.exit(1)
