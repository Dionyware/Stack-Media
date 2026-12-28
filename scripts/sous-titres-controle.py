#!/usr/bin/env python3
"""sous-titres-controle.py (st-controle-20261228) : RELEVÉ des sous-titres externes mauvais ou mal nommés, donc invisibles ou gênants
sur la télé (Kodi 21) et le téléphone. LECTURE SEULE : ne renomme, ne modifie et ne supprime aucun fichier ; aucune correction.

Racines : Films et Séries du Trident, movies, tv et trident-series du pool ; un fichier vu par deux chemins n'est compté qu'une fois
(chemin réel). Un sous-titre dont le chemin réel est chez le débrideur n'est jamais ouvert ; aucune vidéo n'est ouverte.
Durée des vidéos : Sonarr / Radarr (mediaInfo.runTime, requêtes GET), sinon le .nfo voisin (durationinseconds), sinon inconnue.

Défauts (clé : sens ; niveau « sur » ou « a-verifier ») :
  hindi            « .hi » sans autre langue ou après la langue : Kodi annonce « hindi »
  sans-langue      aucune langue dans le nom
  langue-contraire langue du nom contraire à celle du texte (« illisible » : autre alphabet mal converti)
  accents          français dont les accents sont abîmés (« Ã© », « � », « ? » au milieu des mots, accents tous absents)
  vide             aucune réplique (ou presque : moins de 5) alors que la vidéo dure plus de 10 min
  tronque          s'arrête bien avant la fin : confirmé par un autre sous-titre de la même vidéo (sur), ou dernière réplique avant 60 %
                   de la vidéo (à vérifier)
  trop-long        dernière réplique (hors publicité de fin) plus de 30 s après la fin de la vidéo : cadence, autre version, autre épisode
  autre-episode    même texte qu'un sous-titre d'une AUTRE vidéo (sur)
  desaccord        les répliques ne tombent pas aux mêmes moments que celles d'un autre sous-titre de la même vidéo : décalage constant,
                   progressif (l'écart au début et à la fin est donné, mesuré sur les noms propres communs), ou noms propres différents
                   (autre programme). On ne sait pas toujours lequel est mauvais : « a-verifier » pour les deux, sauf défaut de durée
  orphelin         au nom d'une vidéo absente du dossier : Kodi ne le voit pas
  publicite        réclame (« Advertise your product », « VIP member », casino...)
  lien-site        adresse de site dans une réplique (signature d'équipe le plus souvent ; un site cité dans le dialogue est « a-verifier »)
  balises          texte technique qui RESTE affiché une fois les balises ôtées comme le fait Kodi 21 (DVDSubtitleTagSami.cpp : tout <...>
                   est ôté, ligne par ligne) : entité HTML, balise jamais fermée sur sa ligne, code de position hors accolades
  doublon          même vidéo, même langue, texte identique à 95 % ou plus et mêmes instants : entrée en double dans la liste
  incomplet        sous-titre non marqué « forced » qui a moins du quart des répliques de son voisin : sans doute « forcé »
  force-complet    marqué « forced » mais aussi fourni qu'un sous-titre complet

Effet (d'après les pistes connues de Sonarr / Radarr et les langues entendues) : « visible », « secondaire » (son en français seulement, ou
sous-titre étranger alors qu'il y a du français) ou « inconnu » (langue du son inconnue). Priorité : 1 bientôt regardé (priorite.json,
Ma liste, visionnage de l'année), 2 sorti cette année ou l'an dernier, 3 le reste. Le relevé en texte montre d'abord « visible », puis la priorité.
Limite : les sous-titres INCRUSTÉS dans l'image ne sont pas vus (fréquents : [VOSTFR], Dr House S04 à S06) ; un sous-titre externe y est de trop.
Un .srt qui contient de l'ASS n'est pas un défaut : Kodi et ffmpeg reconnaissent le format au contenu.

Usage : sous-titres-controle.py [--simuler] [--racine DOSSIER]... [--defaut CLÉ]... [--exemples N] [--json SORTIE] [--hors-ligne]
                                [--infos FICHIER]
  --simuler    seul mode existant, et mode par défaut
  --hors-ligne n'interroge pas Sonarr / Radarr (durées des .nfo seulement, effet « inconnu »)
  --infos      JSON {chemin de la vidéo sur la station: {duree, audio, st_fre, annee, cle}} : remplace Sonarr / Radarr (essais)
  --json       liste nominative complète : à garder HORS du dépôt (« - » : JSON sur la sortie standard, sans le relevé en texte)
Sortie : 0 relevé fait ; 2 mauvais usage. Lancer avec « nice -n 15 ionice -c3 »."""
import bisect, collections, datetime, hashlib, importlib.util, json, os, re, statistics, sys, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
_sp = importlib.util.spec_from_file_location('st_ranger', os.path.join(ICI, 'sous-titres-ranger.py'))
R = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(R)          # conventions de nom communes : decouper(), code_de(), VIDEOS, TEXTES

RACINES = ['/srv/media/trident/Films', '/srv/media/trident/Séries', '/srv/media/library/movies', '/srv/media/library/tv',
           '/srv/media/library/trident-series']
INTERDITS = ('/mnt/debrid/', '/srv/media/debrid/')
CONTENEURS = (('/data/trident/films', '/srv/media/trident/Films'), ('/data/trident/series', '/srv/media/trident/Séries'),
              ('/data/library', '/srv/media/library'))
ORDRE = ['hindi', 'sans-langue', 'langue-contraire', 'accents', 'vide', 'tronque', 'trop-long', 'autre-episode', 'desaccord',
         'orphelin', 'publicite', 'lien-site', 'balises', 'doublon', 'incomplet', 'force-complet']
SEUIL_FIN = 30                     # s, même seuil que integrite-biblio.py
SEUIL_ECART = 3                    # s : au-dessous, le découpage des répliques suffit à expliquer l'écart (étalonné le 28/12)

MOTS = {
    'fr': set('le les des du un une et est que qui pas je tu il elle nous vous ils ce cette mais pour avec dans au aux ne suis sont avez ai '
              'été fait oui moi toi leur mon ton c\'est j\'ai n\'est qu\'il d\'accord où ça très'.split()),
    'en': set('the and is are you he she we they it this that not to of with for what have was were my your his her do does did yes me '
              'them there just don\'t i\'m it\'s you\'re can\'t'.split()),
    'es': set('el los las una y es que no yo tú él ella nosotros ellos pero para con por está estoy qué muy usted lo del sí eso esto '
              'como'.split()),
    'it': set('il gli della di e è che non io tu lui lei noi sono sei ma per con questo cosa mi ti ci bene perché anche ho hai'.split()),
    'pt': set('o os uma e é que não eu você ele ela nós mas para com por está estou muito isso isto do da em um sim'.split()),
    'de': set('der die das und ist nicht ich du er sie wir ihr es ein eine mit für auf was haben war mein dein ja nein aber'.split()),
    'nl': set('de het een en is niet ik je jij hij zij wij van met voor wat heb hebben was mijn jouw ja nee maar dat'.split())}
CODES = {'fr': 'fr', 'fre': 'fr', 'fra': 'fr', 'french': 'fr', 'en': 'en', 'eng': 'en', 'english': 'en', 'es': 'es', 'spa': 'es',
         'spanish': 'es', 'it': 'it', 'ita': 'it', 'italian': 'it', 'pt': 'pt', 'por': 'pt', 'de': 'de', 'ger': 'de', 'deu': 'de',
         'german': 'de', 'nl': 'nl', 'dut': 'nl', 'nld': 'nl'}
SITE_SUR = re.compile(r'(?:https?\s?:\s?/+|www\s?\.)\s?\w+|addic7ed|open\s?subtitles|subscene|podnapisi|sous-titres\.eu|seriestele|u-sub', re.I)
SITE = re.compile(r'\b[\w-]{2,}\.(?:com|org|net|tv|info)\b')
RECLAME = re.compile(r'vip member|advertise your product|remove all ads|support us and become|please rate this subtitle|help other users|'
                     r'\b1xbet\b|casino en ligne|online casino|yify movies|watch any video online', re.I)
MOJIBAKE = re.compile(r'Ã[\u0080-\u00bf\u0152-\u2122 ]|Â[\u00a0-\u00bf]|â€|\ufffd|Å“')
PERDU = re.compile(r'[a-zà-ÿ]\?[a-zà-ÿ]{2,}|\b\?[a-zà-ÿ]{2,}')
BALISE_KO = re.compile(r'&(?:amp|lt|gt|quot|nbsp|apos|#\d+);|\\an?\d|\\pos\(|</?\s*(?:i|b|u|font)\b|\b(?:font|i)>|^\{\d+\}\{\d+\}', re.I)
NOM_PROPRE = re.compile(r"(?<=[a-zà-ÿ,'’] )([A-Z][a-zà-ÿ]{3,}|\d{2,})\b|(?<=[dlDL]['’])([A-Z][a-zà-ÿ]{3,})")
TEMPS = re.compile(r'(\d+)\s*:\s*(\d+)\s*:\s*(\d+)(?:\s*[,.:]\s*(\d+))?\s*--\s?>\s*(\d+)\s*:\s*(\d+)\s*:\s*(\d+)(?:\s*[,.:]\s*(\d+))?')


# ---------------------------------------------------------------- lecture d'un sous-titre
def decoder(b):
    """octets -> (texte, encodage) ; les octets perdus restent visibles."""
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return b.decode('utf-16', 'replace'), 'utf-16'
    try:
        return b.decode('utf-8-sig'), 'utf-8'
    except UnicodeDecodeError:
        pass
    # presque tout en UTF-8 avec quelques octets abîmés : c'est de l'UTF-8 abîmé, pas du cp1252
    t = b.decode('utf-8', 'replace')
    if t.count('\ufffd') * 4 < sum(1 for c in t if ord(c) > 127 and c != '\ufffd'):
        return t, 'utf-8 abîmé'
    return b.decode('cp1252', 'replace'), 'cp1252'


def _s(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + (int(ms[:3].ljust(3, '0')) / 1000 if ms else 0)


def repliques(txt, ext='.srt'):
    """[(début, fin, texte brut)] dans l'ordre du fichier."""
    out = []
    if ext in ('.ass', '.ssa') or '[Events]' in txt[:20000]:
        for l in txt.splitlines():
            if l.startswith('Dialogue:'):
                c = l[9:].split(',', 9)
                if len(c) == 10:
                    a, z = ((x.strip() + '.0').split('.')[:2] for x in c[1:3])
                    try:
                        out.append((_s(*a[0].split(':'), a[1]), _s(*z[0].split(':'), z[1]), c[9].replace('\\N', '\n')))
                    except (ValueError, TypeError):
                        pass
        return out
    if ext == '.vtt':
        txt = re.sub(r'(?m)^(\d\d:\d\d\.\d+) --> (\d\d:\d\d\.\d+)', r'00:\1 --> 00:\2', txt)
    ms = list(TEMPS.finditer(txt))
    for i, m in enumerate(ms):
        g = m.groups()
        bloc = txt[m.end():ms[i + 1].start() if i + 1 < len(ms) else len(txt)]
        bloc = bloc.split('\n', 1)[1] if '\n' in bloc else ''
        if i + 1 < len(ms):
            bloc = re.sub(r'\n\s*\d+\s*\Z', '\n', '\n' + bloc)
        out.append((_s(*g[:4]), _s(*g[4:]), bloc.replace('\r', '').strip()))
    return out


def nu(t):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]*>|\{[^}]*\}|\\[Nnh]', ' ', t)).strip()


def langue(texte):
    """code de langue, ou None si trop peu de texte ou pas de langue nettement devant."""
    lettres = len(re.findall(r'[^\W\d_]', texte)) or 1
    if len(re.findall('[À-ÿ]', texte)) > 0.4 * lettres:
        return 'illisible'                 # arabe, persan, russe... lu en cp1252 puis enregistré : « ÈÏæÞÊíå »
    for code, motif in (('ja', '[\u3040-\u30ff]'), ('ko', '[\uac00-\ud7af]'), ('zh', '[\u4e00-\u9fff]'), ('ru', '[\u0400-\u04ff]'),
                        ('ar', '[\u0600-\u06ff]'), ('he', '[\u0590-\u05ff]'), ('el', '[\u0370-\u03ff]')):
        if len(re.findall(motif, texte)) > 0.3 * lettres:
            return code
    if len(re.findall('[^\\W\\d_\u0000-\u024f]', texte)) > 0.5 * lettres:
        return 'autre'                     # alphabet non latin non reconnu
    mots = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", texte.lower().replace('’', "'"))
    c = collections.Counter(mots)
    pts = sorted(((sum(c[m] for m in v), k) for k, v in MOTS.items()), reverse=True)
    if pts[0][0] < 40 or pts[0][0] < 1.4 * pts[1][0] or pts[0][0] < 0.12 * len(mots):
        return None
    return pts[0][1]


def est_pub(t):
    """'publicite' | 'lien-site' | 'lien-cite' (site peut-être cité par un personnage) | None pour le texte nu d'une réplique."""
    if RECLAME.search(t):
        return 'publicite'
    if SITE_SUR.search(t):
        return 'lien-site'
    return 'lien-cite' if SITE.search(t) else None


def reste_affiche(brut):
    """Texte technique encore à l'écran après le nettoyage de Kodi 21 (tout <...> ôté ligne par ligne ; {...} avalé par libass)."""
    for l in brut.split('\n'):
        m = BALISE_KO.search(re.sub(r'<[^>]*>|\{\\[^}]*\}', '', l))
        if m:
            return m.group(0)
    return None


def analyser(chemin):
    """Lit un sous-titre : dict des mesures, sans jugement."""
    b = open(chemin, 'rb').read(5_000_000)
    txt, enc = decoder(b)
    rep = repliques(txt, os.path.splitext(chemin)[1].lower())
    nus = [nu(r[2]) for r in rep]
    pubs = [(i, est_pub(t)) for i, t in enumerate(nus)]
    pubs = [(i, k) for i, k in pubs if k]
    hors = {i for i, _ in pubs}
    utiles = [i for i, t in enumerate(nus) if t and i not in hors]
    corps = ' '.join(nus[i] for i in utiles)
    acc = len(re.findall('[éèêàçùôîœÉÀÇ]', corps))
    return {'enc': enc, 'taille': len(b), 'n': len(utiles), 'corps': corps, 'langue': langue(corps), 'pubs': pubs, 'nus': nus,
            'fin': max((rep[i][1] for i in utiles), default=0), 'debut': min((rep[i][0] for i in utiles), default=0),
            'instants': sorted(rep[i][0] for i in utiles), 'rep': rep, 'accents': acc,
            'mojibake': len(MOJIBAKE.findall(corps)), 'perdus': len(PERDU.findall(corps)),
            'empreinte': hashlib.sha1(re.sub(r'\W+', '', corps.lower()).encode()).hexdigest() if len(utiles) >= 30 else None,
            'balises': [i for i in utiles if reste_affiche(rep[i][2])]}


# ---------------------------------------------------------------- comparaison des instants
def accord(a, b, tol=0.8):
    """part des instants de a qui ont un instant de b à moins de tol secondes."""
    if not a or not b:
        return 0
    n = 0
    for x in a:
        i = bisect.bisect_left(b, x)
        if (i < len(b) and b[i] - x <= tol) or (i and x - b[i - 1] <= tol):
            n += 1
    return n / len(a)


def comparer(a, b):
    """Deux listes d'instants (même vidéo) -> (verdict, part d'accord, décalage s, cadence).
    verdict : 'ok' | 'decale' | 'cadence' | 'sans-rapport' | 'indecis'. a = la liste la plus courte des deux."""
    if len(a) > len(b):
        v, p, d, k = comparer(b, a)
        return v, p, -d if k == 1 else d, k
    if len(a) < 40:
        return 'indecis', 0, 0, 1
    base = accord(a, b)
    hasard = min(0.9, 1.6 * len(b) / max(1, max(b[-1], a[-1]) - min(b[0], a[0])))     # accord attendu par pur hasard
    if base >= max(0.6, hasard + 0.15):
        return 'ok', base, 0, 1
    meilleur = (base, 0, 1)
    ech = a[::max(1, len(a) // 150)]
    for k in (1, 25 / 23.976, 23.976 / 25, 25 / 24, 24 / 25):
        # décalages candidats : histogramme des écarts entre instants proches (120 s au plus)
        h = collections.Counter()
        for x in ech:
            i = bisect.bisect_left(b, x * k - 120)
            while i < len(b) and b[i] <= x * k + 120:
                h[round((b[i] - x * k) * 2)] += 1
                i += 1
        for d2, _ in h.most_common(4):
            p = accord([x * k + d2 / 2 for x in a], b)
            if p > meilleur[0] + 0.03:
                meilleur = (p, d2 / 2, k)
    p, d, k = meilleur
    if p >= max(0.6, hasard + 0.2):
        return ('cadence' if k != 1 else 'decale' if abs(d) >= 1 else 'ok'), p, d, k
    return ('sans-rapport' if p < hasard + 0.12 else 'indecis'), p, d, k


def noms_propres(a):
    """{nom ou nombre: [instants]} des mots à majuscule au milieu d'une phrase."""
    o = collections.defaultdict(list)
    for r, t in zip(a['rep'], a['nus']):
        for m in NOM_PROPRE.finditer(t):
            o[(m.group(1) or m.group(2)).lower()].append(r[0])
    return o


def ancrer(a, b):
    """Écarts b - a mesurés sur les noms propres communs -> (écart au début, à la fin, nb d'ancres, part de noms communs, petit nombre de noms)."""
    A, B = noms_propres(a), noms_propres(b)
    pts = sorted((x, y - x) for k in A if k in B and len(A[k]) == len(B[k]) <= 6 for x, y in zip(A[k], B[k]))
    petit = min(len(A), len(B))
    part = len(set(A) & set(B)) / petit if petit else 0
    if len(pts) < 6:
        return None, None, len(pts), part, petit
    n = max(2, len(pts) // 3)
    return statistics.median(d for _, d in pts[:n]), statistics.median(d for _, d in pts[-n:]), len(pts), part, petit


def juger(a, b):
    """Désaccord entre deux sous-titres de la même vidéo : (verdict, texte) ou None. Les instants proposent, les noms propres tranchent."""
    v, p, d, k = comparer(a['instants'], b['instants'])
    if v == 'ok':
        return None
    d1, d3, n, part, petit = ancrer(a, b)
    if d1 is not None:
        if max(abs(d1), abs(d3)) < SEUIL_ECART:
            return None
        if abs(d3 - d1) < SEUIL_ECART:
            return 'decale', 'écart constant de %.0f s (%d noms propres)' % (abs(d1 + d3) / 2, n)
        return 'derive', 'écart de %+.0f s au début, %+.0f s à la fin (%d noms propres)%s' % (d1, d3, n, ', cadence 25/23,976' if v == 'cadence' else '')
    if v == 'decale' and abs(d) >= SEUIL_ECART:
        return 'decale', 'écart constant de %.0f s (instants)' % abs(d)
    if v == 'cadence':
        return 'derive', 'cadence différente (rapport %.4f)' % k
    if v == 'sans-rapport' and petit >= 20 and part < 0.15:
        return 'autre-programme', 'ni les mêmes instants, ni les mêmes noms propres (%d %% communs)' % (100 * part)
    return None


def ressemblance(x, y):
    """part commune des répliques (texte normalisé) de deux analyses, rapportée à la plus longue."""
    f = lambda a: collections.Counter(re.sub(r'\W+', '', t.lower()) for t in a['nus'] if t)
    A, B = f(x), f(y)
    return sum((A & B).values()) / max(1, sum(A.values()), sum(B.values()))


# ---------------------------------------------------------------- durées
def secondes(t):
    try:
        v = 0.0
        for p in str(t).split(':'):
            v = v * 60 + float(p)
        return v
    except ValueError:
        return 0


def hote(p):
    for a, b in CONTENEURS:
        if p.startswith(a + '/'):
            return b + p[len(a):]
    return p


def infos_arr():
    """{chemin réel de la vidéo sur la station: {duree, audio, st_fre, cle, annee}} d'après Sonarr et Radarr (GET) et les langues entendues.
    Injoignables : ce qui a été lu, et un message."""
    sys.path.insert(0, ICI)
    import langues_entendues as le
    import lib_commun as lc
    out, entendu = {}, le.charger()

    def get(port, cle, chemin):
        r = urllib.request.Request('http://127.0.0.1:%d/api/v3%s' % (port, chemin), headers={'X-Api-Key': cle})
        with urllib.request.urlopen(r, timeout=120) as f:
            return json.load(f)

    def noter(f, genre, fiche):
        mi = f.get('mediaInfo') or {}
        if not f.get('path'):
            return
        audio = {le.code3(x) for x in (mi.get('audioLanguages') or '').split('/')} - le.NON_ETIQUETEE
        pistes = (le.entree(entendu, f['path'], f.get('size')) or {}).get('pistes') or []
        sures = {le.code3(p['langue']) for p in pistes if p.get('langue') and p.get('confiance') == 'haute'}
        if sures and all(p.get('confiance') == 'haute' for p in pistes):
            audio = sures
        annee = max(int(fiche.get('year') or 0), int(str(fiche.get('previousAiring') or '0')[:4]))
        out[os.path.realpath(hote(f['path']))] = {
            'duree': secondes(mi.get('runTime') or 0), 'audio': audio, 'cle': (genre, fiche.get('tmdbId')), 'annee': annee,
            'st_fre': 'fre' in {le.code3(x) for x in (mi.get('subtitles') or '').split('/')}}
    try:
        for m in get(7878, lc.env('RADARR_API_KEY', fichiers=('apps.env',)), '/movie'):
            noter(m.get('movieFile') or {}, 'film', m)
        cs = lc.env('SONARR_API_KEY', fichiers=('apps.env',))
        for s in get(8989, cs, '/series'):
            for f in get(8989, cs, '/episodefile?seriesId=%d' % s['id']):
                noter(f, 'serie', s)
    except (OSError, ValueError) as e:
        print('Sonarr / Radarr injoignable (%s) : relevé sans toutes les durées ni les langues' % type(e).__name__, file=sys.stderr)
    return out


def duree_nfo(video):
    try:
        t = open(os.path.splitext(video)[0] + '.nfo', encoding='utf-8', errors='replace').read(200000)
    except OSError:
        return 0
    m = re.search(r'<durationinseconds>\s*(\d+)', t)
    return int(m.group(1)) if m else 0


# ---------------------------------------------------------------- relevé
def hm(s):
    s = int(s)
    return '%d:%02d:%02d' % (s // 3600, s % 3600 // 60, s % 60)


def controler_dossier(d, fichiers, infos, vus, ajoute, par_empreinte, fiches):
    """Examine un dossier ; ajoute(defaut, niveau, fichier, detail, video)."""
    videos = {os.path.splitext(f)[0]: f for f in fichiers if f.lower().endswith(R.VIDEOS)}
    groupes = collections.defaultdict(list)
    lus = 0
    for f in sorted(fichiers):
        if not f.lower().endswith(R.TEXTES):
            continue
        p = os.path.join(d, f)
        reel = os.path.realpath(p)
        if reel in vus or reel.startswith(INTERDITS):
            continue
        vus.add(reel)
        try:
            a = analyser(p)
        except OSError as e:
            ajoute('vide', 'sur', p, 'illisible (%s)' % type(e).__name__, None)
            continue
        lus += 1
        base = max((v for v in videos if f.startswith(v + '.')), key=len, default=None)
        video = os.path.join(d, videos[base]) if base else None
        reste = f[len(base) + 1:] if base else re.sub(r'^.*?((?:[^. ]+\.){0,3}[^. ]+)$', r'\1', f)
        noms, ecrite, drap, ext = R.decouper(reste)
        code = CODES.get((ecrite or '').lower())
        a.update(chemin=p, nom=f, code=code, drap=drap, noms=noms)
        if not base:
            ajoute('orphelin', 'sur', p, 'aucune vidéo de ce nom dans le dossier (%d vidéo(s))' % len(videos), None)
            continue
        dur = (infos.get(os.path.realpath(video)) or {}).get('duree') or duree_nfo(video)
        a['duree'] = dur
        fiches[p] = (code, a['langue'], video, a['n'])
        # --- nom
        if 'hi' in drap:
            ajoute('hindi', 'sur', p, 'texte en %s, annoncé « hindi » par Kodi' % (a['langue'] or 'langue inconnue'), video)
        elif not ecrite:
            ajoute('sans-langue', 'sur', p, 'texte en %s' % (a['langue'] or 'langue inconnue'), video)
        if code and a['langue'] and a['langue'] != code:
            ajoute('langue-contraire', 'sur', p, 'nom « %s », texte en « %s »' % (ecrite, a['langue']), video)
        # --- contenu
        if a['n'] < 5:
            if not dur or dur > 600:
                ajoute('vide', 'sur', p, '%d réplique(s), %d octets' % (a['n'], a['taille']), video)
            continue
        if (a['langue'] or code) == 'fr':
            if a['mojibake'] >= 3 or a['enc'] == 'utf-8 abîmé':
                ajoute('accents', 'sur', p, '%d accents abîmés (%s)' % (a['mojibake'], a['enc']), video)
            elif a['n'] >= 60 and a['accents'] < 0.05 * a['n']:
                ajoute('accents', 'sur', p, 'presque aucun accent (%d pour %d répliques)%s' % (
                    a['accents'], a['n'], ', remplacés par « ? »' if a['perdus'] > 10 else ''), video)
            elif a['perdus'] > 10:
                ajoute('accents', 'a-verifier', p, '%d « ? » au milieu des mots' % a['perdus'], video)
            elif a['enc'] == 'cp1252' and a['accents']:
                a['cp1252'] = True
        if a['balises']:
            ajoute('balises', 'sur', p, '%d réplique(s) ; ex. « %s »' % (len(a['balises']), a['rep'][a['balises'][0]][2][:70].replace('\n', ' / ')), video)
        for genre, defaut, niveau in (('publicite', 'publicite', 'sur'), ('lien-site', 'lien-site', 'sur'), ('lien-cite', 'lien-site', 'a-verifier')):
            ii = [i for i, k in a['pubs'] if k == genre]
            if ii:
                ajoute(defaut, niveau, p, '%d réplique(s) ; %s « %s »' % (len(ii), hm(a['rep'][ii[0]][0]), a['nus'][ii[0]][:80]), video)
        # --- durée
        if dur > 300 and a['fin'] > dur + SEUIL_FIN:
            r = a['fin'] / dur
            apres = sum(1 for x in a['instants'] if x > dur)
            ajoute('trop-long', 'sur' if apres >= 3 else 'a-verifier', p, 'dernière réplique à %s pour une vidéo de %s, %d après la fin%s' % (
                hm(a['fin']), hm(dur), apres, ' (cadence 25/23,976 ?)' if 1.035 < r < 1.05 else ''), video)
            a['mauvais'] = True
        elif dur > 600 and a['fin'] < 0.6 * dur:
            a['court'] = True
        groupes[video].append(a)
        if a['empreinte'] and 'forced' not in drap:
            par_empreinte[a['empreinte']].append((p, video))
    for video, g in groupes.items():
        comparer_groupe(video, g, ajoute)
    return lus


def comparer_groupe(video, g, ajoute):
    """Défauts qui se voient en comparant les sous-titres d'une même vidéo."""
    fins = max(a['fin'] for a in g if not a.get('mauvais')) if any(not a.get('mauvais') for a in g) else 0
    maxi = max(a['n'] for a in g)
    for a in g:
        force = 'forced' in a['drap']
        if force:
            if len(g) > 1 and a['n'] > 0.7 * max(x['n'] for x in g if x is not a):
                ajoute('force-complet', 'sur', a['chemin'], '%d répliques, autant que le complet' % a['n'], video)
            elif len(g) == 1 and a['duree'] > 600 and a['n'] / (a['duree'] / 60) > 6:
                ajoute('force-complet', 'a-verifier', a['chemin'], '%d répliques' % a['n'], video)
            continue
        if maxi >= 80 and a['n'] < maxi / 4:
            ajoute('incomplet', 'sur', a['chemin'], '%d répliques, %d chez son voisin' % (a['n'], maxi), video)
            a['mauvais'] = True
            continue
        if len(g) == 1 and a['duree'] > 1200 and a['n'] < a['duree'] / 60:
            ajoute('incomplet', 'a-verifier', a['chemin'], '%d répliques pour une vidéo de %s' % (a['n'], hm(a['duree'])), video)
            continue
        if fins - a['fin'] > max(240, 0.1 * fins):
            ajoute('tronque', 'sur', a['chemin'], 'finit à %s, un autre sous-titre va jusqu\'à %s%s' % (
                hm(a['fin']), hm(fins), ', vidéo de ' + hm(a['duree']) if a['duree'] else ''), video)
            a['mauvais'] = True
        elif a.get('court'):
            ajoute('tronque', 'a-verifier', a['chemin'], 'finit à %s pour une vidéo de %s' % (hm(a['fin']), hm(a['duree'])), video)
    vus2 = set()
    for i, a in enumerate(g):
        for b in g[i + 1:]:
            la, lb = a['langue'] or a['code'], b['langue'] or b['code']
            if 'forced' in a['drap'] + b['drap']:
                continue
            if la == lb:
                r = ressemblance(a, b)
                if r >= 0.95 and accord(a['instants'], b['instants'], 0.3) > 0.9:
                    # le double est celui qui porte un n° ou un nom libre, sinon le malentendants
                    c = max((a, b), key=lambda x: (len(x['noms']), len(x['drap']), x['nom']))
                    o = b if c is a else a
                    if c['chemin'] not in vus2:
                        vus2.add(c['chemin'])
                        ajoute('doublon', 'sur', c['chemin'], '%d %% du texte de « %s »' % (100 * r, o['nom'][-30:]), video)
                    continue
            j = juger(a, b)
            if not j:
                continue
            for x, y in ((a, b), (b, a)):
                if y.get('mauvais') and not x.get('mauvais'):
                    continue               # le fautif est connu
                ajoute('desaccord', 'sur' if x.get('mauvais') else 'a-verifier', x['chemin'], 'par rapport à « %s » : %s' % (
                    y['nom'][-24:], j[1]), video, verdict=j[0])


# ---------------------------------------------------------------- effet et priorité
DEMANDES = '/srv/media-stack/config/demandes/data/'


def _json(chemin, defaut):
    try:
        with open(chemin, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def bientot():
    """{('serie'|'film', tmdb)} : titres en cours ou attendus (anticiper, Ma liste, visionnage de l'année)."""
    out = set()
    for x in _json(DEMANDES + 'intelligence/anticiper/priorite.json', {}).get('titres') or []:
        g, _, n = str(x.get('cle')).partition('-')
        if n.isdigit():
            out.add((g, int(n)))
    for l in _json(DEMANDES + 'ma-liste.json', {}).values():
        for x in l if isinstance(l, list) else []:
            if isinstance(x, dict) and x.get('tmdb'):
                out.add(('film' if x.get('type') == 'movie' else 'serie', x['tmdb']))
    try:
        for l in open(DEMANDES + 'visionnage/journal-%d.jsonl' % datetime.date.today().year, encoding='utf-8'):
            x = json.loads(l)
            if x.get('serie') and (x.get('tmdb_serie') or x.get('tmdb')):
                out.add(('serie', x.get('tmdb_serie') or x['tmdb']))
            elif x.get('type') == 'movie' and x.get('tmdb'):
                out.add(('film', x['tmdb']))
    except (OSError, ValueError):
        pass
    return out


def effet(code, lue, info, voisin_fr):
    """'visible' | 'secondaire' | 'inconnu' pour quelqu'un qui écoute la VO avec des sous-titres français."""
    audio = info.get('audio') or set()
    if audio == {'fre'}:
        return 'secondaire'                # rien à traduire : le sous-titre n'est pas affiché de lui-même
    if 'fr' not in (code, lue) and (voisin_fr or info.get('st_fre')):
        return 'secondaire'
    return 'visible' if audio else 'inconnu'


def releve(racines, infos, attendus=()):
    defauts, vus, emp, fiches, lus = [], set(), collections.defaultdict(list), {}, 0

    def ajoute(defaut, niveau, fichier, detail, video, **plus):
        defauts.append({'defaut': defaut, 'niveau': niveau, 'fichier': fichier, 'video': video, 'detail': detail, **plus})
    for r in racines:
        for d, ds, fs in os.walk(r):
            ds[:] = sorted(x for x in ds if not x.startswith(('.', '$')) and x != 'System Volume Information')
            lus += controler_dossier(d, fs, infos, vus, ajoute, emp, fiches)
    for l in emp.values():
        cles = {R.se_de(os.path.basename(v)) or os.path.dirname(v) for _, v in l}
        if len({os.path.realpath(v) for _, v in l}) > 1 and len(cles) > 1:
            for p, v in l:
                autre = next(w for _, w in l if w != v)
                ajoute('autre-episode', 'sur', p, 'même texte que le sous-titre de « %s »' % os.path.basename(autre)[:90], v)
    # effet et priorité
    ko = {x['fichier'] for x in defauts if x['niveau'] == 'sur' and x['defaut'] in (
        'langue-contraire', 'vide', 'tronque', 'trop-long', 'autre-episode', 'incomplet')}
    fr = {v for p, (c, l, v, n) in fiches.items() if (l or c) == 'fr' and p not in ko}
    an = datetime.date.today().year
    for x in defauts:
        code, lue, video, _ = fiches.get(x['fichier'], (None, None, None, 0))
        info = infos.get(os.path.realpath(video)) if video else None
        x['effet'] = effet(code, lue, info or {}, video in fr) if video else 'visible'
        x['priorite'] = 3 if not info else 1 if info.get('cle') in attendus else 2 if info.get('annee', 0) >= an - 1 else 3
    rang = {'visible': 0, 'inconnu': 1, 'secondaire': 2}
    defauts.sort(key=lambda x: (ORDRE.index(x['defaut']), rang[x['effet']], x['priorite'], x['niveau'] != 'sur', x['fichier']))
    return {'genere': datetime.datetime.now().isoformat(timespec='seconds'), 'racines': racines, 'lus': lus,
            'videos_connues': len(infos), 'defauts': defauts}


def principal(a):
    connues = {'--racine': 1, '--defaut': 1, '--exemples': 1, '--json': 1, '--infos': 1, '--simuler': 0, '--hors-ligne': 0}
    opt, i = collections.defaultdict(list), 0
    while i < len(a):
        if a[i] not in connues or i + connues[a[i]] >= len(a):
            print(__doc__ if a[i] in ('-h', '--help') else 'option inconnue ou incomplète : %s (ce programme ne corrige rien)' % a[i], file=sys.stderr)
            return 2
        opt[a[i]].append(a[i + 1] if connues[a[i]] else True)
        i += 1 + connues[a[i]]
    if set(opt['--defaut']) - set(ORDRE):
        print('défauts connus : ' + ', '.join(ORDRE), file=sys.stderr)
        return 2
    if opt['--infos']:
        infos = {os.path.realpath(k): {**v, 'audio': set(v.get('audio') or ()), 'cle': tuple(v.get('cle') or ())}
                 for k, v in json.load(open(opt['--infos'][0], encoding='utf-8')).items()}
    else:
        infos = {} if opt['--hors-ligne'] else infos_arr()
    rel = releve(opt['--racine'] or RACINES, infos, () if opt['--hors-ligne'] else bientot())
    if opt['--defaut']:
        rel['defauts'] = [x for x in rel['defauts'] if x['defaut'] in opt['--defaut']]
    rel['comptes'] = {k: dict(collections.Counter(z for x in rel['defauts'] if x['defaut'] == k for z in (x['niveau'], x['effet'])))
                      for k in ORDRE if any(x['defaut'] == k for x in rel['defauts'])}
    sortie = (opt['--json'] or [None])[0]
    if sortie == '-':
        json.dump(rel, sys.stdout, ensure_ascii=False, indent=1)
        return 0
    if sortie:
        with open(sortie, 'w', encoding='utf-8') as f:
            json.dump(rel, f, ensure_ascii=False, indent=1)
    n = int((opt['--exemples'] or ['3'])[0])
    print('%d sous-titres lus, %d vidéos connues de Sonarr / Radarr' % (rel['lus'], rel['videos_connues']))
    for k, c in rel['comptes'].items():
        print('\n%-17s %d sûr(s), %d à vérifier ; effet visible %d, inconnu %d, secondaire %d' % (
            k, c.get('sur', 0), c.get('a-verifier', 0), c.get('visible', 0), c.get('inconnu', 0), c.get('secondaire', 0)))
        for x in [x for x in rel['defauts'] if x['defaut'] == k][:n]:
            print('   [%s, priorité %d] %s\n      %s' % (x['effet'], x['priorite'], x['fichier'], x['detail']))
    print('\n(relevé seulement : aucun fichier n\'est modifié)')
    return 0


if __name__ == '__main__':
    sys.exit(principal(sys.argv[1:]))
