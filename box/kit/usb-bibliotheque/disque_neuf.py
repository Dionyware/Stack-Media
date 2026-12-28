# disque_neuf : analyse d'un disque USB INCONNU pour usb-bibliotheque.py (idée 8 de lumiere-20261227, code écrit pour la maison).
# Chargé seulement quand un disque jamais vu est branché : un disque connu ne passe jamais ici.
# LECTURE SEULE : uniquement des listages de dossiers, dans un temps limité (BUDGET_S) ; aucun fichier ouvert.
#
# analyser(chemin, noms_connus) -> liste de candidats ; decider(...) -> 'avant' | 'sources' | 'question' | 'rien'.
import os, re, time, unicodedata

BUDGET_S = 45            # temps total d'analyse d'un disque ; au-delà, ce qui n'est pas lu en entier est « douteux »
PROFONDEUR = 8
BEAUCOUP = 12            # au-delà, les dossiers sûrs du même type sont réunis en une seule ligne (disque « un dossier par film »)
LIGNES_MAX = 30

EXT_VIDEO = {'.mkv', '.mp4', '.avi', '.m4v', '.mov', '.ts', '.m2ts', '.wmv', '.mpg', '.mpeg', '.iso', '.webm', '.flv'}
SYSTEME = re.compile(r'^(\..*|\$.*|system volume information|found\.\d+|lost\+found|@eadir|recycler)$', re.I)
BONUS = re.compile(r'^(extras?|featurettes?|bonus|behind.the.scenes|deleted.scenes|samples?|trailers?|bandes?.annonces?)$', re.I)
BANDE_ANNONCE = re.compile(r'(^|[-_. ])(trailer|sample)$', re.I)
EPISODE = re.compile(r'(?i)(\bs\d{1,3}[ ._-]?e\d{1,3}|(?<![\d.])\b\d{1,2}x\d{2,3}\b|[ ._-]e\d{2,4}(?=[ ._-]|$)|\bsaison[ ._-]?\d|\bseason[ ._-]?\d)')
SAISON = re.compile(r'(?i)\b(saison|season|s)[ ._-]?\d{1,2}(\b|e\d)')
CAMERA = re.compile(r'(?i)^(vid|img|mvi|mov|dsc[nf]?|gopr|gx\d\d|gh\d\d|pxl|whatsapp video|dji|c\d{4}$|p\d{7}$|(19|20)\d{6}[ _-]\d{4,6})([ _-]?\d|[ _-]|$)')
ANNEE = re.compile(r'(?<!\d)(19|20)\d\d(?!\d)')
BRUIT = re.compile(r'(?i)\[[^\]]*\]|\{[^}]*\}|(?<!\d)\d{3,4}[pi]\b|\b\d{3,4}x\d{3,4}\b|\b[xh][ .]?26[45]\b|\b(8|10|12)[ -]?bits?\b|\b(dd|ddp|aac|dts|eac3|ac3|truehd|hdma)?[ .]?[257]\.[01]\b')
NOMBRE = re.compile(r'(?<!\d)(\d{1,4})(?!\d)')

# Mots de tête des dossiers personnels (après « mes », « vieilles »…) et mots qui suffisent où qu'ils soient dans le nom.
VIDES = {'mes', 'mon', 'ma', 'my', 'les', 'le', 'la', 'l', 'des', 'de', 'du', 'd', 'nos', 'notre', 'old', 'vieux', 'vieilles', 'vieille', 'ancien',
         'anciens', 'ancienne', 'anciennes', 'nouveau', 'nouveaux', 'nouvelles', 'z', 'a', 'dossier', 'dossiers'}
TETE_PERSO = {'photo', 'photos', 'image', 'images', 'picture', 'pictures', 'pics', 'document', 'documents', 'docs', 'papiers', 'factures', 'administratif',
              'vacances', 'famille', 'souvenirs', 'souvenir', 'mariage', 'anniversaire', 'anniversaires', 'camera', 'gopro', 'camescope', 'telephone', 'iphone',
              'android', 'whatsapp', 'musique', 'musiques', 'music', 'jeux', 'games', 'logiciels', 'logiciel', 'software', 'cours', 'travail', 'boulot', 'bureau',
              'desktop', 'downloads', 'telechargements', 'prive', 'private', 'archive', 'itunes', 'users', 'utilisateurs'}
PARTOUT_PERSO = {'archives', 'sauvegarde', 'sauvegardes', 'backup', 'backups', 'perso', 'persos', 'personnel', 'personnels', 'personnelle', 'personnelles', 'dcim'}


class DisqueParti(Exception):
    pass


def norm(nom):
    s = unicodedata.normalize('NFKD', nom).encode('ascii', 'ignore').decode().lower()
    return ' '.join(re.findall(r'[a-z0-9]+', s))


def lisible(nom):
    try:
        nom.encode('utf-8')
        return True
    except UnicodeEncodeError:         # nom illisible (octets hors UTF-8) : Kodi ne saurait pas l'ouvrir par ce chemin
        return False


def nom_perso(nom):
    mots = norm(nom).split()
    if any(m in PARTOUT_PERSO for m in mots):
        return True
    utiles = [m for m in mots if m not in VIDES and not m.isdigit()]
    return bool(utiles) and utiles[0] in TETE_PERSO


def signature(chemin):
    """Identité du montage : change ou disparaît quand le disque est retiré (même si le dossier vide reste)."""
    try:
        s = os.stat(chemin)
        return s.st_dev, s.st_ino
    except OSError:
        return None


class Releve:
    """Compte des vidéos d'un dossier (ou des fichiers de la racine), sans rien garder d'autre que ce qui sert au verdict."""
    def __init__(self, rel):
        self.rel, self.n, self.ep, self.camera = rel, 0, 0, 0
        self.incomplet = False
        self.seul = self.groupe = 0      # votes : le dossier EST une série / le dossier CONTIENT des séries
        self.par_dossier = True          # jamais deux vidéos dans un même dossier : le nom du dossier peut servir de titre au film
        self.films_groupes = False       # idem, en comptant aussi une vidéo posée directement à la source ; un dossier contient plusieurs films : ne pas prendre le nom du dossier comme titre
        self.titre_present = False       # une vidéo porte le nom du dossier (« Photo Obsession (2002)/Photo Obsession.mkv »)
        self._num = {}                   # (début du nom, dossier si début vide) -> {numéro: nb de fichiers}
        self._titre = norm(ANNEE.split(rel)[0]) if rel else ''

    def video(self, nom, parent, parties):
        base = os.path.splitext(nom)[0]
        self.n += 1
        if CAMERA.match(base):
            self.camera += 1
        if self._titre and norm(base).startswith(self._titre):
            self.titre_present = True
        ep = bool(EPISODE.search(base) or EPISODE.search(os.path.basename(parent)))
        if ep:
            self.ep += 1
        else:
            self._numeros(base, parent)
        if ep or not self._titre or NOMBRE.search(base):
            if not parties or SAISON.search(parties[0]) or EPISODE.search(parties[0]):
                self.seul += 1
            else:
                self.groupe += 1

    def _numeros(self, base, parent):
        propre = BRUIT.sub(' ', base)
        for m in list(NOMBRE.finditer(propre))[:3]:
            v = int(m.group(1))
            if 1900 <= v <= 2099 or ANNEE.search(propre, m.end()):     # une année, ou un numéro suivi de l'année : film (« Rocky 2 (1979) »)
                continue
            debut = norm(propre[:m.start()])
            d = self._num.setdefault((debut, '' if debut else parent), {})
            d[v] = d.get(v, 0) + 1

    def numerotes(self):
        """(nb de vidéos numérotées à la suite sans S/E, plus grand numéro) : animé en numérotation absolue ou saga de films."""
        n = haut = 0
        for d in self._num.values():
            if len(d) >= 3 and max(d) - min(d) + 1 <= 2 * len(d):
                n += sum(d.values())
                haut = max(haut, max(d))
        return min(n, self.n - self.ep), haut

    def candidat(self):
        num, haut = self.numerotes()
        part = (self.ep + num) / self.n if self.n else 0
        serie = part > .5
        sur = self.n > 0 and not self.incomplet and (part <= .1 or self.ep >= .8 * self.n)
        probable = '' if sur else 'tvshows' if self.n and (self.ep > .5 * self.n or (serie and haut > 12)) else 'movies' if part <= .3 and self.n and not self.incomplet else ''
        perso = bool(self.rel) and not self.titre_present and (nom_perso(self.rel) or (self.n > 0 and self.camera > .5 * self.n))
        if not self.rel and self.n and self.camera > .5 * self.n:
            perso = True
        contenu = 'tvshows' if serie else 'movies'
        return {'rel': self.rel, 'n': self.n, 'contenu': contenu, 'sur': sur, 'probable': probable, 'perso': perso, 'incomplet': self.incomplet,
                'une_serie': int(bool(self.rel) and self.seul >= self.groupe), 'noms_dossiers': int(not self.films_groupes), 'par_dossier': self.par_dossier}


def est_video(e, nom):
    base, ext = os.path.splitext(nom)
    ext = ext.lower()
    if ext not in EXT_VIDEO or nom.startswith('.') or BANDE_ANNONCE.search(base):
        return False
    if ext == '.ts':                   # .ts = vidéo TV, ou code TypeScript : la taille tranche
        try:
            return e.stat(follow_symlinks=False).st_size > 5_000_000
        except OSError:
            return False
    return True


def parcourir(racine, releve, fin):
    pile = [(racine, ())]
    while pile:
        chemin, parties = pile.pop()
        sous, videos, disque = [], [], False
        try:
            with os.scandir(chemin) as it:
                for i, e in enumerate(it):
                    if i % 256 == 0 and time.monotonic() > fin:
                        releve.incomplet = True
                        break
                    if e.is_dir(follow_symlinks=False):
                        if e.name.upper() in ('BDMV', 'VIDEO_TS'):
                            disque = True
                        elif not SYSTEME.match(e.name) and not BONUS.match(e.name):
                            sous.append(e.name)
                    elif est_video(e, e.name):
                        videos.append(e.name)
        except OSError:
            releve.incomplet = True
            continue
        if disque:                     # Blu-ray ou DVD copié : une seule vidéo, on ne descend pas
            releve.video(os.path.basename(chemin), os.path.dirname(chemin), parties[:-1])
            continue
        if len(videos) > 1:
            releve.par_dossier = False
        if len(videos) > 1 or (videos and not parties):
            releve.films_groupes = True
        for v in videos:
            releve.video(v, chemin, parties)
        if len(parties) < PROFONDEUR:
            pile += [(chemin + '/' + s, parties + (s,)) for s in sous]
        elif sous:
            releve.incomplet = True
        if time.monotonic() > fin:
            releve.incomplet = releve.incomplet or bool(pile)
            return


def analyser(chemin, deja=(), budget=None):
    """Candidats du disque : un par dossier de premier niveau contenant des vidéos, plus '' pour les vidéos posées à la racine.
    `deja` : noms de dossiers déjà reconnus (Films, Séries), non relus. DisqueParti si le disque est retiré pendant l'analyse."""
    avant, fin = signature(chemin), time.monotonic() + (BUDGET_S if budget is None else budget)
    if avant is None:
        raise DisqueParti(chemin)
    racine, dossiers = Releve(''), []
    try:
        with os.scandir(chemin) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    if e.name not in deja and not SYSTEME.match(e.name) and not BONUS.match(e.name) and lisible(e.name):
                        dossiers.append(e.name)
                elif est_video(e, e.name):
                    racine.films_groupes, racine.par_dossier = True, False
                    racine.video(e.name, chemin, ())
    except OSError:
        raise DisqueParti(chemin)
    # dossiers personnels en dernier : si le temps manque, c'est sur eux
    dossiers.sort(key=lambda d: (nom_perso(d), norm(d)))
    res = [racine.candidat()] if racine.n else []
    for d in dossiers:
        r = Releve(d)
        if time.monotonic() > fin:
            r.incomplet = True
        else:
            parcourir(chemin + '/' + d, r, fin)
        if signature(chemin) != avant:
            raise DisqueParti(chemin)
        if r.n or r.incomplet:
            res.append(r.candidat())
    if signature(chemin) != avant or not (os.path.isdir(chemin) and (res or dossiers or os.listdir(chemin))):
        raise DisqueParti(chemin)
    return res


def source(c, contenu=None):
    """Source à retenir pour un candidat ; `noms` = colonne useFolderNames de Kodi (série unique, ou un dossier par film)."""
    contenu = contenu or c['contenu']
    return {'rel': c['rel'], 'contenu': contenu, 'noms': c['une_serie'] if contenu == 'tvshows' else c['noms_dossiers']}


def reunir(cands):
    """Disque « un dossier par titre » : les dossiers sûrs du type majoritaire deviennent une seule ligne (rel ''), les autres restent à part."""
    libres = [c for c in cands if not c['perso']]
    if len(libres) <= BEAUCOUP:
        return cands
    surs = [c for c in libres if c['sur']]
    films = sum(1 for c in surs if c['contenu'] == 'movies')
    genre = 'movies' if films * 2 >= len(surs) else 'tvshows'
    pris = [c for c in libres if c['rel'] == '' or (c['sur'] and c['contenu'] == genre)]
    reste = [c for c in cands if c not in pris]
    if len(reste) > LIGNES_MAX:        # tout est mêlé : une seule question pour les dossiers non personnels
        pris, reste = libres, [c for c in cands if c['perso']][:LIGNES_MAX]
    racine_sure = all(c['sur'] and c['contenu'] == genre for c in pris)
    tout = {'rel': '', 'n': sum(c['n'] for c in pris), 'contenu': genre, 'sur': racine_sure, 'probable': '' if racine_sure else genre, 'perso': False,
            'incomplet': any(c['incomplet'] for c in pris), 'une_serie': 0, 'noms_dossiers': int(all(c['par_dossier'] for c in pris)),
            'dossiers': sum(1 for c in pris if c['rel'])}
    return [tout] + reste


def decider(cands, nommes, contenu_avant):
    """-> (décision, candidats ou sources).
    'avant'    : tout est sûr et l'ancienne règle donne le même résultat (rien de plus à faire, le disque devient « connu ») ;
    'sources'  : tout est sûr, mais il faut une source par dossier (films ET séries sans dossiers nommés, séries rangées un niveau plus bas) ;
    'question' : un type est douteux, un dossier personnel contient des vidéos, ou des vidéos sont à côté de Films / Séries ;
    'rien'     : aucune vidéo."""
    libres = [c for c in cands if not c['perso']]
    if nommes:
        return ('question', reunir(cands)) if libres else ('avant', [])
    if not cands:
        return 'rien', []
    if len(libres) < len(cands) or not all(c['sur'] for c in libres):
        return 'question', reunir(cands)
    types = {c['contenu'] for c in libres}
    range_bas = any(c['rel'] and c['contenu'] == 'tvshows' and not c['une_serie'] for c in libres)
    if types == {contenu_avant} and not range_bas:
        return 'avant', []
    if any(c['rel'] == '' for c in libres) or len(libres) > BEAUCOUP:
        return 'question', reunir(cands)
    return 'sources', [source(c) for c in libres]


def libelle(c):
    qui = c['rel'] or (f'Le reste du disque, {c["dossiers"]} dossiers' if c.get('dossiers') else 'Vidéos posées à la racine du disque')
    compte = f'{c["n"]} vidéo{"s" if c["n"] > 1 else ""}' + (' au moins' if c['incomplet'] else '')
    genre = ('séries' if c['contenu'] == 'tvshows' else 'films') if c['sur'] else 'films ou séries ?'
    return f'{qui}  ({compte}, {genre})'


def lignes(cands):
    """Lignes de la fenêtre : personnels à la fin et décochés."""
    cands = sorted(cands, key=lambda c: c['perso'])[:2 * LIGNES_MAX]
    return cands, [{'libelle': libelle(c), 'nom': c['rel'] or ('Le reste du disque' if c.get('dossiers') else 'Vidéos à la racine'), 'coche': not c['perso'],
                    'sur': c['sur'], 'contenu': c['contenu'], 'probable': c['probable']} for c in cands]


def sources_choisies(cands, choix):
    """choix : {numéro de ligne: 'movies'|'tvshows'} -> (sources, dossiers à exclure si la racine est retenue)."""
    prises = [source(cands[i], g) for i, g in sorted(choix.items())]
    ecartes = [c['rel'] for i, c in enumerate(cands) if c['rel'] and i not in choix]
    return prises, (ecartes if any(s['rel'] == '' for s in prises) else [])
