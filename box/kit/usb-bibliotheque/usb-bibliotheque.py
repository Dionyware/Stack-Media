#!/usr/bin/python3
# usb-bibliotheque : ajoute AUTOMATIQUEMENT à la bibliothèque Kodi tout disque USB monté sous /var/media/<LABEL>
# (CoreELEC 21.3 / Kodi 21, profil « home »), en complément de la bibliothèque de la station (Radarr/Sonarr).
#
# Principe (service systemd « usb-bibliotheque », sondage toutes les 5 s, aucune dépendance hors bibliothèque standard) :
#   1. un dossier non vide apparaît sous /var/media  ->  disque « branché » (stable sur deux sondages) ;
#   2. détection de la disposition : sous-dossiers Films/Movies et/ou Séries/Series/TV  ->  sources
#      « USB <LABEL> – Films » et « USB <LABEL> – Séries » ; sinon UNE source racine : Séries si la majorité des
#      vidéos ressemble à des épisodes (SxxEyy, 1x02, E123…), Films sinon ;
#   3. enregistrement idempotent : lignes de la table `path` de la base vidéo (type de contenu + scrapers TMDb fr copiés
#      des sources de la station, donc actifs tout de suite, sans redémarrer Kodi) et entrées de sources.xml
#      (visibles dans Vidéos > Fichiers au prochain démarrage de Kodi) ; dossiers système (RECYCLE.BIN…) exclus ;
#   4. VideoLibrary.Scan CIBLÉ sur ces seuls dossiers (JSON-RPC TCP 127.0.0.1:9090, sans mot de passe), différé tant qu'une
#      lecture est en cours ou qu'un autre scan tourne ;
#   5. à la déconnexion : RIEN n'est supprimé (ni Clean, ni source, ni ligne de base) ; au rebranchement, nouveau scan
#      ciblé (Kodi saute les dossiers inchangés).
# Les dossiers Extras/bonus sont ignorés par la regexp d'advancedsettings.xml (gérée à part, non touchée ici).
#
# Disque NEUF (lumiere-20261227) : un disque est reconnu par l'identifiant de son volume (UUID), noté dans disques.json. Un disque connu
# suit exactement les étapes ci-dessus. Un disque inconnu est d'abord analysé (disque_neuf.py, listages seulement) : contenu évident ->
# comme ci-dessus ; type douteux, dossiers personnels ou vidéos hors de Films / Séries -> UNE question à l'écran (question.py, dans Kodi),
# seulement sur l'accueil du profil home, sans lecture. Sans réponse : rien n'est ajouté, une seule relance au plus (QUESTIONS_MAX).
#
# NOM du disque (disques-noms-20261230) : les chemins de la bibliothèque portent le nom du disque, il doit donc être stable et unique.
#   - disque inconnu au nom générique (« Nouveau nom », sans nom…) ou au nom d'un autre disque connu : AVANT toute indexation, une question
#     propose le prochain BOX-NN (jamais automatique, un numéro donné ne resservira pas). Refus ou sans réponse : étapes ci-dessus, sans renommer,
#     sauf si le nom est celui d'un autre disque connu : ses chemins seraient ceux de l'autre, rien n'est donc ajouté ;
#   - disque connu revenu sous un autre nom, ou monté à côté d'un autre du même nom : rien n'est analysé (sinon tout serait en double, sans les
#     « vu »), une question propose de lui remettre son nom. Le travail est fait par etiquette.py : aucun fichier du disque n'est touché.
#
# COPIES de la station (disques-box-ensemble-20261231) : le receveur (disque-box/receveur.py) n'écrit que sur un volume noté « connu » ET `copies: true`.
#   - question « Recevoir les copies de la station sur ce disque ? », une fois le nom et le contenu réglés ; « Non » est choisi d'avance, sans réponse = non.
#     Jamais posée si la racine du disque est une source de Kodi (il doit d'abord être rangé : son entrée ne change pas), si un dossier de films porte un
#     autre nom que « Films », ou s'il n'y a pas la place. Le choix se change dans « Mes disques » (commande `copies`) ;
#   - un disque autorisé n'est jamais enregistré par sa racine : seulement Films, Séries et les dossiers choisis ;
#   - pendant une copie sur un disque, son analyse attend, puis reprend.
#
# Usage : usb-bibliotheque.py [demon] | simuler | etat | rescan LABEL | oublier LABEL | redemander LABEL | remettre LABEL | copies UUID oui|non
#   copies : autorise (ou n'autorise plus) les copies de la station sur ce volume ; rien n'est effacé du disque ;
#   remettre : rend son nom à un disque connu monté sous un autre (LABEL : nom de montage actuel) ;
#   simuler : montre ce qui serait fait pour chaque disque présent, n'écrit RIEN ;
#   redemander : efface le choix gardé pour ce disque, AUTORISATION DE COPIE COMPRISE ; les questions reviendront au prochain branchement (la bibliothèque n'est pas touchée) ;
#   oublier : retire d'un disque ses entrées sources.xml + lignes `path` (NE supprime ni films ni fichiers) ; retour arrière de l'enregistrement. Efface aussi le choix gardé et
#             l'autorisation de copie.
# Variables d'environnement (tests sur la station seulement) : USB_MEDIA, USB_PROFILE, USB_ETAT, USB_JOURNAL, USB_SANS_KODI=1.
import contextlib, fcntl, json, os, re, shutil, socket, sqlite3, sys, time, unicodedata, glob
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

MEDIA = os.environ.get('USB_MEDIA', '/var/media')
PROFIL = os.environ.get('USB_PROFILE', '/storage/.kodi/userdata/profiles/home')
ETAT = os.environ.get('USB_ETAT', '/storage/.config/usb-bibliotheque/etat.json')
JOURNAL = os.environ.get('USB_JOURNAL', '/storage/.claude-usb-biblio.log')
SANS_KODI = os.environ.get('USB_SANS_KODI') == '1'
RPC = ('127.0.0.1', 9090)
SONDAGE = 5
NOM_ATTENTE = 1800           # question du nom : au-delà, sans que l'écran s'y soit prêté, le disque est indexé sous son nom actuel (jamais compté pendant un film)
DISQUES = os.path.join(os.path.dirname(ETAT), 'disques.json')      # choix par volume
ICI = os.path.dirname(os.path.abspath(__file__))
PROTECTION_NOMS = 1          # lu par renommer_box.py : cette version n'analyse jamais un disque connu sous un autre nom, ni un disque au renommage interrompu. À garder tant que c'est vrai
COPIES_BOX = 1               # lu par receveur.py : cette version n'enregistre jamais la racine d'un disque autorisé et n'analyse pas un disque pendant une copie. À garder tant que c'est vrai
RENOMMAGE = os.path.join(os.path.dirname(ETAT), 'renommage-en-cours.json')      # posé par renommer_box.py avant l'étiquette, retiré à la fin : présent = coupure au milieu
MOUNTINFO, PAR_UUID, DEV = '/proc/self/mountinfo', '/dev/disk/by-uuid', '/dev/'
KODI_SEND = '/usr/bin/kodi-send'
RUN_COPIES = '/run/disque-box'      # verrou et marqueur du receveur
COPIES_LIBRE = 25 * 10 ** 9  # moins de place : aucune question (le receveur garde toujours 20 Go libres)
QUESTIONS_MAX = 2            # la question n'est jamais affichée plus de deux fois pour un même disque…
RELANCE_S = 86400            # … et la seconde fois au plus tôt un jour après, à un nouveau branchement
QUESTION_SONDAGE = 10        # question en attente : écran relu toutes les 10 s
QUESTION_ACCUSE = 25         # la fenêtre doit s'être ouverte dans ce délai (service d'événements coupé, Kodi occupé…)
QUESTION_FIN = 720           # au-delà, réponse considérée comme perdue
REF_FILMS = 'smb://10.0.0.10/media/movies/'    # lignes `path` dont on copie le scraper (TMDb fr + fanart.tv)
REF_SERIES = 'smb://10.0.0.10/media/tv/'
NOMS_FILMS = {'films', 'film', 'movies', 'movie', 'cinema'}
NOMS_SERIES = {'series', 'serie', 'tv', 'tvshows', 'tv shows', 'tv series', 'shows'}
DOSSIERS_SYSTEME = re.compile(r'^(\$recycle\.bin|system volume information|found\.\d+|lost\+found|\.trash-\d+|\.trashes|'
                              r'\.spotlight-v100|\.fseventsd|@eaDir|recycler|\.android_secure)$', re.I)
EXT_VIDEO = {'.mkv', '.mp4', '.avi', '.m4v', '.mov', '.ts', '.m2ts', '.wmv', '.mpg', '.mpeg', '.iso', '.webm', '.flv'}
RE_EPISODE = re.compile(r'(?i)(\bs\d{1,3}[ ._-]?e\d{1,3}|\b\d{1,2}x\d{2,3}\b|[ ._-]e\d{2,4}[ ._-]|[ ._-]e\d{2,4}$|\bsaison[ ._-]?\d|\bseason[ ._-]?\d)')
RE_BONUS = re.compile(r'(?i)[-._ /\\](extras?|featurettes?|bonus|behind.the.scenes|deleted.scenes|samples?)[/\\]')


def log(msg):
    ligne = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    print(ligne, flush=True)
    try:
        if os.path.exists(JOURNAL) and os.path.getsize(JOURNAL) > 200_000:
            os.replace(JOURNAL, JOURNAL + '.1')
        with open(JOURNAL, 'a', encoding='utf-8') as f:
            f.write(ligne + '\n')
    except OSError:
        pass


def norm(nom):
    s = unicodedata.normalize('NFKD', nom).encode('ascii', 'ignore').decode().lower().strip()
    return re.sub(r'\s+', ' ', s)


# ------------------------------------------------------------------ détection
def disques_presents():
    """Dossiers non vides de /var/media (un point de montage démonté est retiré ou vide)."""
    res = {}
    try:
        for e in os.scandir(MEDIA):
            if e.is_dir(follow_symlinks=False) or e.is_symlink():
                try:
                    if any(True for _ in os.scandir(e.path)):
                        res[e.name] = e.path
                except OSError:
                    pass
    except OSError:
        pass
    return res


def compter_videos(racine, limite=4000, profondeur=3):
    """(vidéos, épisodes) jusqu'à 3 niveaux, hors dossiers système et bonus."""
    n = ep = vus = 0
    base = racine.rstrip('/').count('/')
    for dp, dns, fns in os.walk(racine):
        dns[:] = [d for d in dns if not DOSSIERS_SYSTEME.match(d) and not d.startswith('.')]
        if dp.count('/') - base >= profondeur:
            dns[:] = []
        for fn in fns:
            vus += 1
            if os.path.splitext(fn)[1].lower() in EXT_VIDEO and not RE_BONUS.search('/' + os.path.relpath(os.path.join(dp, fn), racine)):
                n += 1
                if RE_EPISODE.search(fn) or RE_EPISODE.search(os.path.basename(dp) + '/'):
                    ep += 1
        if vus > limite:
            break
    return n, ep


def plan_disque(label, chemin, racine=True):
    """Liste de sources à enregistrer : [{'nom','chemin','contenu'}] + dossiers système à exclure. racine=False : Films / Séries nommés seulement."""
    sous = {}
    try:
        for e in os.scandir(chemin):
            if e.is_dir():
                sous.setdefault(norm(e.name), e.name)
    except OSError:
        pass
    sources, note = [], ''
    films = next((sous[k] for k in sous if k in NOMS_FILMS), None)
    series = next((sous[k] for k in sous if k in NOMS_SERIES), None)
    if films:
        sources.append({'nom': f'USB {label} – Films', 'chemin': f'{chemin}/{films}/', 'contenu': 'movies'})
    if series:
        sources.append({'nom': f'USB {label} – Séries', 'chemin': f'{chemin}/{series}/', 'contenu': 'tvshows'})
    if not sources and racine:
        n, ep = compter_videos(chemin)
        serie = n > 0 and ep * 100 >= 60 * n
        note = f'racine : {n} vidéos dont {ep} épisodes -> {"Séries" if serie else "Films"}'
        sources.append({'nom': f'USB {label} – ' + ('Séries' if serie else 'Films'), 'chemin': chemin + '/',
                        'contenu': 'tvshows' if serie else 'movies'})
    exclus = sorted(d for d in sous.values() if DOSSIERS_SYSTEME.match(d))
    return sources, exclus, note


# ------------------------------------------------------------------ base vidéo et sources.xml
def chemin_base():
    c = sorted(glob.glob(os.path.join(PROFIL, 'Database', 'MyVideos*.db')),
               key=lambda p: int(re.findall(r'(\d+)\.db$', p)[0]) if re.findall(r'(\d+)\.db$', p) else 0)
    return c[-1] if c else None


def connexion():
    p = chemin_base()
    if not p:
        raise RuntimeError('base vidéo introuvable')
    con = sqlite3.connect(p, timeout=30)
    con.execute('pragma busy_timeout=30000')
    return con


def reference(con, contenu):
    ref = REF_FILMS if contenu == 'movies' else REF_SERIES
    cols = 'strContent,strScraper,scanRecursive,useFolderNames,strSettings,noUpdate,allAudio'
    r = con.execute(f'select {cols} from path where strPath=?', (ref,)).fetchone()
    if not r or not r[1]:
        r = con.execute(f'select {cols} from path where strContent=? and strScraper<>"" order by idPath limit 1', (contenu,)).fetchone()
    return dict(zip(cols.split(','), r)) if r and r[1] else None


def enregistrer_base(con, sources, exclus, chemin_disque, ecrire=True):
    actions = []
    colonnes = {r[1] for r in con.execute('pragma table_info(path)')}
    for s in sources:
        ref = reference(con, s['contenu'])
        if not ref:
            actions.append(f'ERREUR : scraper de référence introuvable pour {s["contenu"]} (aucune source de la station)')
            continue
        row = con.execute('select idPath,strContent,strScraper from path where strPath=?', (s['chemin'],)).fetchone()
        if row is None:
            actions.append(f'path + {s["chemin"]} ({s["contenu"]})')
            if ecrire:
                val = dict(ref, strPath=s['chemin'], exclude=0)
                if 'noms' in s:                 # disque neuf : série unique, ou un dossier par film
                    val['useFolderNames'] = s['noms']
                if 'dateAdded' in colonnes:
                    val['dateAdded'] = time.strftime('%Y-%m-%d %H:%M:%S')
                con.execute(f'insert into path ({",".join(val)}) values ({",".join("?" * len(val))})', list(val.values()))
        elif not row[1] or not row[2]:          # ligne existante sans contenu (ex. disque retiré à la main) : on la remplit
            actions.append(f'path ~ {s["chemin"]} (contenu rétabli : {s["contenu"]})')
            if ecrire:
                con.execute('update path set strContent=?,strScraper=?,scanRecursive=?,useFolderNames=?,strSettings=?,noUpdate=?,allAudio=?,exclude=0 where idPath=?',
                            (ref['strContent'], ref['strScraper'], ref['scanRecursive'], s.get('noms', ref['useFolderNames']), ref['strSettings'], ref['noUpdate'], ref['allAudio'], row[0]))
        elif row[1] != s['contenu']:
            actions.append(f'path = {s["chemin"]} : contenu « {row[1]} » choisi à la main, conservé')
    if any(s['chemin'] == chemin_disque + '/' for s in sources):    # source racine : exclure les dossiers système
        for d in exclus:
            p = f'{chemin_disque}/{d}/'
            if con.execute('select 1 from path where strPath=?', (p,)).fetchone() is None:
                actions.append(f'path exclu {p}')
                if ecrire:
                    val = {'strPath': p, 'strContent': '', 'strScraper': '', 'scanRecursive': 0, 'useFolderNames': 0, 'strSettings': '', 'noUpdate': 0, 'exclude': 1}
                    if 'dateAdded' in colonnes:
                        val['dateAdded'] = time.strftime('%Y-%m-%d %H:%M:%S')
                    con.execute(f'insert into path ({",".join(val)}) values ({",".join("?" * len(val))})', list(val.values()))
    if ecrire:
        con.commit()
    return actions


def enregistrer_sources_xml(sources, ecrire=True):
    f = os.path.join(PROFIL, 'sources.xml')
    try:
        txt = open(f, encoding='utf-8').read()
    except OSError:
        txt = None
    actions, nouveau = [], ''
    for s in sources:
        if txt is not None and f'>{escape(s["chemin"])}</path>' in txt:
            continue
        actions.append(f'sources.xml + {s["nom"]}')
        nouveau += (f'        <source>\n            <name>{escape(s["nom"])}</name>\n'
                    f'            <path pathversion="1">{escape(s["chemin"])}</path>\n'
                    f'            <allowsharing>true</allowsharing>\n        </source>\n')
    if nouveau and ecrire:
        if txt is None:
            txt = '<?xml version="1.0" encoding="utf-8"?>\n<sources>\n    <video>\n        <default pathversion="1" />\n    </video>\n</sources>\n'
        if '</video>' not in txt:
            actions.append('sources.xml : balise </video> absente, non modifié')
            return actions
        sauv = os.path.join(os.path.dirname(ETAT), 'sauvegardes')
        os.makedirs(sauv, exist_ok=True)
        shutil.copy2(f, os.path.join(sauv, 'sources.xml.' + time.strftime('%Y%m%d-%H%M%S'))) if os.path.exists(f) else None
        for old in sorted(glob.glob(os.path.join(sauv, 'sources.xml.*')))[:-10]:
            os.remove(old)
        txt = txt.replace('    </video>', nouveau + '    </video>', 1)
        tmp = f + '.usb-new'
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.write(txt)
        os.chmod(tmp, 0o644)
        os.replace(tmp, f)
    return actions


# ------------------------------------------------------------------ JSON-RPC (TCP 9090, local, sans authentification)
class Rpc:
    def __init__(self):
        self.s = socket.create_connection(RPC, timeout=10)
        self.buf, self.n = b'', 0

    def appel(self, methode, params=None, delai=30):
        self.n += 1
        req = {'jsonrpc': '2.0', 'id': self.n, 'method': methode}
        if params:
            req['params'] = params
        self.s.sendall(json.dumps(req).encode())
        fin = time.time() + delai
        dec = json.JSONDecoder()
        while time.time() < fin:
            txt = self.buf.decode('utf-8', 'ignore')
            while txt.strip():
                try:
                    obj, idx = dec.raw_decode(txt.lstrip())
                except ValueError:
                    break
                txt = txt.lstrip()[idx:]
                self.buf = txt.encode()
                if obj.get('id') == self.n:
                    if 'error' in obj:
                        raise RuntimeError(f'{methode} : {obj["error"].get("message")}')
                    return obj.get('result')
            self.s.settimeout(max(0.5, fin - time.time()))
            try:
                d = self.s.recv(65536)
            except socket.timeout:
                break
            if not d:
                raise ConnectionError('JSON-RPC fermé')
            self.buf += d
        raise TimeoutError(f'{methode} : pas de réponse')

    def fermer(self):
        try:
            self.s.close()
        except OSError:
            pass


def kodi_pret():
    """(rpc, raison) : rpc si Kodi répond, ne joue rien et ne scanne pas ; sinon None et la raison."""
    if SANS_KODI:
        return None, 'USB_SANS_KODI'
    try:
        r = Rpc()
        r.appel('JSONRPC.Ping', delai=5)
    except Exception as e:
        return None, f'Kodi injoignable ({e})'
    try:
        if r.appel('Player.GetActivePlayers'):
            r.fermer()
            return None, 'lecture en cours'
        if r.appel('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}).get('Library.IsScanningVideo'):
            r.fermer()
            return None, 'scan en cours'
    except Exception as e:
        r.fermer()
        return None, f'Kodi : {e}'
    return r, ''


def marque(label):
    """Le montage de ce disque, reconnaissable : change quand il est retiré, même remis aussitôt."""
    chemin = f'{MEDIA}/{label}'
    try:
        s = os.stat(chemin)
        with open(MOUNTINFO, encoding='utf-8', errors='surrogateescape') as f:
            m = [l.split()[0] for l in f if re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), l.split()[4]) == chemin]
        return m, s.st_dev, s.st_ino, bool(os.listdir(chemin))
    except OSError:
        return None


def scanner(r, dossiers, present=lambda: True, copie=lambda: ''):
    for d in dossiers:
        if not present():
            raise RuntimeError('disque retiré, analyse à reprendre au rebranchement')
        if r.appel('Player.GetActivePlayers'):     # fiabilite-20261228 : film lancé pendant le dossier d'avant ; finir_scan est relancé après la lecture
            raise RuntimeError('lecture démarrée, dossiers restants après le film')
        if copie():
            raise RuntimeError('copie de la station démarrée, dossiers restants après elle')
        log(f'  scan ciblé : {d}')
        r.appel('VideoLibrary.Scan', {'directory': d, 'showdialogs': False})
        time.sleep(3)
        fin = time.time() + 3600
        while time.time() < fin:
            if not present():
                raise RuntimeError('disque retiré, analyse à reprendre au rebranchement')
            if not r.appel('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']}).get('Library.IsScanningVideo'):
                break
            time.sleep(3)


def compte(con, chemin):
    n_f = con.execute('select count(*) from movie m join files f on f.idFile=m.idFile join path p on p.idPath=f.idPath where substr(p.strPath,1,length(?))=?', (chemin, chemin)).fetchone()[0]
    n_e = con.execute('select count(*) from episode e join files f on f.idFile=e.idFile join path p on p.idPath=f.idPath where substr(p.strPath,1,length(?))=?', (chemin, chemin)).fetchone()[0]
    return n_f, n_e


# ------------------------------------------------------------------ état
def etat_lire():
    try:
        return json.load(open(ETAT, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def etat_ecrire(e):
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    tmp = ETAT + '.new'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def enregistrer(label, chemin, ecrire=True, plan=None):
    """Enregistrement idempotent d'un disque ; renvoie (sources, actions)."""
    sources, exclus, note = plan or plan_disque(label, chemin)
    actions = [note] if note else []
    if ecrire:
        con = connexion()
        try:
            actions += enregistrer_base(con, sources, exclus, chemin)
        finally:
            con.close()
        actions += enregistrer_sources_xml(sources)
    else:
        try:
            con = connexion()
            actions += enregistrer_base(con, sources, exclus, chemin, ecrire=False)
            con.close()
        except Exception as e:
            actions.append(f'base non lue ({e})')
        actions += enregistrer_sources_xml(sources, ecrire=False)
    return sources, actions


def traiter(label, chemin, etat, plan=None):
    sources, actions = enregistrer(label, chemin, plan=plan)
    for a in actions:
        log(f'  {a}')
    e = etat.setdefault(label, {})
    e['sources'] = [s['chemin'] for s in sources]
    e['contenus'] = [s['contenu'] for s in sources]
    e['vu'] = time.strftime('%Y-%m-%d %H:%M:%S')
    e.pop('choix', None)
    if plan:
        e['choix'] = True          # disque réglé par une question : disques.json fait foi
    etat_ecrire(etat)
    return sources


# ------------------------------------------------------------------ disque neuf : volume, choix gardés, question
def id_volume(chemin):
    """(identifiant, périphérique) du volume monté exactement sur `chemin` ; (None, None) si ce n'est pas un point de montage."""
    dev = None
    try:
        with open(MOUNTINFO, encoding='utf-8', errors='surrogateescape') as f:
            for l in f:
                c = l.split()
                if re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), c[4]) == chemin:
                    dev = c[c.index('-') + 2]          # le dernier montage au même endroit l'emporte
    except (OSError, ValueError, IndexError):
        pass
    if not dev or not dev.startswith(DEV):
        return None, None
    try:
        for nom in os.listdir(PAR_UUID):
            if os.path.realpath(os.path.join(PAR_UUID, nom)) == os.path.realpath(dev):
                return nom, dev
    except OSError:
        pass
    return None, dev


def json_ecrire(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.new', 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(p + '.new', p)


def disques_lire(etat, ecrire=True):
    """Registre des volumes. Absent (première fois) ou illisible : les disques déjà enregistrés par nom sont « à adopter », donc jamais questionnés."""
    for p in (DISQUES, DISQUES + '.bak'):
        try:
            d = json.load(open(p, encoding='utf-8'))
            if isinstance(d['volumes'], dict) and isinstance(d['a_adopter'], list):
                return d
        except (OSError, ValueError, KeyError, TypeError):
            pass
    noms = {l for l, e in etat.items() if not e.get('choix')}
    con = connexion()                                  # échec -> exception -> nouvel essai dans 60 s, jamais de question à tort
    try:
        for (p,) in con.execute("select strPath from path where strContent<>'' and substr(strPath,1,length(?))=?", (MEDIA + '/', MEDIA + '/')):
            noms.add(p[len(MEDIA) + 1:].split('/')[0])
    finally:
        con.close()
    d = {'version': 1, 'a_adopter': sorted(noms - {l for l, e in etat.items() if e.get('choix')}), 'volumes': {}}
    if ecrire:
        json_ecrire(DISQUES, d)
    return d


_registre = [0, None]


@contextlib.contextmanager
def registre():
    """Relire puis écrire disques.json sans se croiser avec l'autre programme (service, ou commande lancée par « Mes disques »). Réentrant."""
    if not _registre[0]:
        _registre[1] = os.open(os.path.dirname(DISQUES), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)      # le dossier lui-même : aucun fichier de plus
        fcntl.flock(_registre[1], fcntl.LOCK_EX)
    _registre[0] += 1
    try:
        yield
    finally:
        _registre[0] -= 1
        if not _registre[0]:
            os.close(_registre[1])


def exclusif(f):
    """Pour une fonction courte qui relit puis écrit disques.json."""
    def g(*a, **k):
        with registre():
            return f(*a, **k)
    return g


def disques_ecrire(d):
    json_ecrire(DISQUES, d)
    json_ecrire(DISQUES + '.bak', d)           # même contenu : un fichier abîmé ne fait perdre aucun choix


def noter(d, vid, label, **champs):
    v = d['volumes'].setdefault(vid, {})
    v.update(champs, label=label, vu=time.strftime('%Y-%m-%d %H:%M:%S'))
    disques_ecrire(d)
    return v


def plan_choix(label, chemin, v):
    """Plan d'un disque réglé par une question : Films / Séries nommés (comme toujours) + dossiers choisis encore présents."""
    sources, systeme, _ = plan_disque(label, chemin, racine=False)
    for s in v.get('sources', []):
        p = f'{chemin}/{s["rel"]}/' if s['rel'] else chemin + '/'
        if any(x['chemin'] == p for x in sources) or not os.path.isdir(p):
            continue
        genre = 'Séries' if s['contenu'] == 'tvshows' else 'Films'
        nom = f'USB {label} – {s["rel"]} ({genre})' if s['rel'] else f'USB {label} – {genre}'
        sources.append({'nom': nom, 'chemin': p, 'contenu': s['contenu'], 'noms': s['noms']})
    return sources, systeme + [x for x in v.get('exclus', []) if os.path.isdir(f'{chemin}/{x}')], ''


class Attendre(Exception):
    """Identifiant du volume pas encore connu : réessayer au sondage suivant."""


def orienter(label, chemin, etat, essais=9, ecrire=True):
    """Que faire d'un disque branché ? -> (plan ou None, question ou None).
    plan None : étapes d'avant, inchangées ; plan [] : rien à enregistrer ; question : à poser dès que l'écran s'y prête."""
    vid, dev = id_volume(chemin)
    if dev and not vid and essais < 4:
        raise Attendre
    with registre() if ecrire else contextlib.nullcontext():
        d = disques_lire(etat, ecrire)
        v = d['volumes'].get(vid) if vid else None
        if v is None and (label in d['a_adopter'] if vid else label in etat):
            if vid and ecrire:                         # disque enregistré avant cette version : reconnu par son nom, une seule fois
                d['a_adopter'].remove(label)
                noter(d, vid, label, statut='connu')
            return None, None
    if v and v['statut'] == 'connu':
        return (plan_choix(label, chemin, v) if v.get('copies') is True else None), None      # il reçoit des copies : jamais sa racine, même vide
    if v and (v['statut'] in ('choix', 'refus') or v.get('questions', 0) >= QUESTIONS_MAX or abs(time.time() - v.get('demande_le', 0)) < RELANCE_S):
        return plan_choix(label, chemin, v), None

    sys.path.insert(0, ICI) if ICI not in sys.path else None
    import disque_neuf as dn
    t = time.monotonic()
    nommes = plan_disque(label, chemin, racine=False)
    cands = dn.analyser(chemin, {os.path.basename(s['chemin'].rstrip('/')) for s in nommes[0]})
    avant = '' if nommes[0] or not cands else plan_disque(label, chemin)[0][0]['contenu']
    quoi, liste = dn.decider(cands, bool(nommes[0]), avant)
    log(f'  disque inconnu, analysé en {time.monotonic() - t:.1f} s : {sum(c["n"] for c in cands)} vidéos hors Films / Séries -> ' +
        {'avant': 'contenu évident', 'sources': 'contenu évident, une source par dossier', 'question': 'question', 'rien': 'aucune vidéo, rien à ajouter'}[quoi]) if ecrire else None
    if quoi == 'rien':
        return ([], [], ''), None
    def garder(**champs):                              # relu : l'analyse a pu durer, un choix a pu être noté entre-temps
        if vid and ecrire:
            with registre():
                noter(disques_lire(etat), vid, label, **champs)
    if quoi == 'avant':
        garder(statut='connu')
        return None, None
    if quoi == 'sources':
        v = {'statut': 'choix', 'sources': liste, 'exclus': []}
        garder(**v)
        return plan_choix(label, chemin, v), None
    if not vid:
        log('  volume sans identifiant : pas de question possible (le choix ne pourrait pas être gardé), dossiers douteux non ajoutés') if ecrire else None
        return nommes, None
    liste, lignes = dn.lignes(liste)
    return nommes, {'vid': vid, 'label': label, 'chemin': chemin, 'cands': liste, 'lignes': lignes, 'echecs': 0, 'apres': 0}


def etiquettes():
    sys.path.insert(0, ICI) if ICI not in sys.path else None
    import etiquette
    return etiquette


def note_nom(d, vid, label, **champs):
    """Suivi de la question du nom ; ne touche ni au statut ni au nom d'un volume déjà noté."""
    v = d['volumes'].setdefault(vid, {'label': label, 'statut': 'sans-reponse'})
    v.update(champs)
    disques_ecrire(d)


def renommage_interrompu(vid, label):
    """Dossier de l'opération coupée au milieu qui concerne ce volume, sinon ''. Illisible : tous les volumes sont concernés."""
    try:
        with open(RENOMMAGE, encoding='utf-8') as f:
            r = json.load(f)
        if vid == r['uuid'] or not vid and label in (r['ancien'], r['neuf']):
            return r['dossier']
        return ''
    except FileNotFoundError:
        return ''
    except (OSError, ValueError, KeyError, TypeError):
        return '(dossier illisible)'


def nommer(label, chemin, etat, presents=(), essais=9, ecrire=True):
    """Le nom de ce disque convient-il ? -> (bloqué, question ou None). Bloqué : ne rien analyser ni enregistrer tant qu'il porte ce nom."""
    vid, dev = id_volume(chemin)
    if dev and not vid and essais < 4:
        raise Attendre
    coupe = renommage_interrompu(vid, label)
    if coupe:                                          # base et réglages peuvent citer l'un ou l'autre nom : ni analyse, ni question
        if ecrire:
            log(f'  renommage interrompu ({coupe}) : rien n\'est analysé ; sur la station : disque-box-renommer.py --retour')
            notifier(f'Disque « {label} »', 'Son renommage a été interrompu. Rien n\'est ajouté tant qu\'il n\'est pas repris depuis la station.')
        return True, None
    if not vid:
        return False, None
    d, E = disques_lire(etat, ecrire), etiquettes()
    v = d['volumes'].get(vid) or {}
    dire = log if ecrire else (lambda m: None)
    connu = v.get('statut') in ('connu', 'choix') or bool(v.get('nom'))
    voulu = v.get('nom') or v.get('label')
    ecrit = E.etiquette_udev(dev)
    prise = False
    if connu:
        if label == voulu:
            return False, None
        dire(f'  disque connu sous le nom « {voulu} », monté sous « {label} » : rien n\'est analysé')
        if ecrit == voulu:                             # son nom est bon, mais la place est prise par un autre volume du même nom
            dire(f'  un autre disque occupe « {voulu} » : renommer cet autre disque, puis débrancher et rebrancher celui-ci')
            notifier(f'Disque « {voulu} »', 'Un autre disque branché porte le même nom. Celui-ci n\'est pas analysé.') if ecrire else None
            return True, None
        dire(f'  pour lui remettre son nom : python3 {os.path.abspath(__file__)} remettre "{label}"')
        neuf, titre, oui, non = voulu, f'Ce disque s\'appelait « {voulu} ». Lui remettre ce nom ?', f'Remettre « {voulu} »', 'Pas maintenant'
    else:
        if not v and label in d['a_adopter']:          # enregistré avant le suivi par UUID : il garde son nom
            return False, None
        autres = {n for k, w in d['volumes'].items() if k != vid and (w.get('statut') in ('connu', 'choix') or w.get('nom')) for n in (w.get('label'), w.get('nom')) if n}
        nu = ecrit if ecrit is not None else max((n for n in autres if n in presents and label.startswith(n)), key=len, default=label)      # second volume du même nom : monté avec un suffixe, quel qu'il soit
        prise = label in autres                        # mêmes chemins que l'autre disque : l'enregistrer mélangerait les deux
        double = prise or nu in autres
        if v.get('nom_refus') or not (double or E.generique(label, vid)):
            if ecrire and E.numero(label) and E.numero(label) not in d.get('numeros', []):       # BOX-NN écrit ailleurs : son numéro est pris
                with registre():
                    d = disques_lire(etat)
                    E.retenir(d, label)
                    disques_ecrire(d)
            return False, None
        neuf = E.prochain(d, etat, presents)
        titre = (f'Un autre disque s\'appelle déjà « {label if prise else nu} ». Renommer celui-ci ?' if double else f'Disque « {label} » : lui donner un nom ?')
        oui, non = f'Renommer « {neuf} » (rien d\'autre ne change)', 'Pas maintenant (rien ne sera ajouté)' if prise else f'Garder « {label} »'
    bloque = connu or prise
    if not connu:                                      # rien à indexer sur ce disque : son nom ne regarde pas la bibliothèque
        plan, contenu = orienter(label, chemin, etat, essais, ecrire=False)
        if plan is not None and not plan[0] and not contenu and not copies_possibles(label, chemin, vid, v, etat):
            return False, None                         # un disque vide qui pourrait recevoir des copies, lui, est nommé d'abord
    if prise:
        dire(f'  « {label} » est le nom d\'un autre disque connu : ce disque est nouveau, rien n\'est ajouté tant qu\'il porte ce nom')
    def sans_question():
        if bloque and ecrire:
            notifier(f'Disque « {label} »', f'Il s\'appelait « {voulu} ». Rien n\'est ajouté ; outil : usb-bibliotheque.py remettre' if connu else 'C\'est le nom d\'un autre disque. Rien n\'est ajouté : donne-lui un autre nom.')
        return bloque, None
    if SANS_KODI or v.get('nom_questions', 0) >= QUESTIONS_MAX or abs(time.time() - v.get('nom_demande_le', 0)) < RELANCE_S:
        return sans_question()
    try:
        E.verifier(chemin, vid, neuf)
    except (E.Refus, OSError, ValueError, IndexError) as e:
        dire(f'  nom « {neuf} » non proposé : {e}')
        return sans_question()
    return bloque, {'genre': 'nom', 'vid': vid, 'label': label, 'chemin': chemin, 'neuf': neuf, 'connu': connu, 'bloque': bloque, 'titre': titre, 'lignes': [oui, non],
                   'echecs': 0, 'apres': 0, 'limite': time.monotonic() + NOM_ATTENTE}


def notifier(titre, texte):
    if SANS_KODI:
        return
    try:
        r = Rpc()
        try:
            r.appel('GUI.ShowNotification', {'title': titre, 'message': texte, 'displaytime': 15000}, delai=5)
        finally:
            r.fermer()
    except Exception:
        pass


def garde_kodi():
    """'' si Kodi répond, ne lit rien et n'analyse rien."""
    r, raison = kodi_pret()
    if r:
        r.fermer()
    return raison


def renommer_disque(q, etat):
    """Après un oui à l'écran. -> 'ok' (le disque réapparaît sous son nouveau nom), sinon l'état rendu par etiquette.renommer."""
    E = etiquettes()
    res, _, phrase = E.renommer(q['chemin'], q['vid'], q['neuf'], lambda: garde_kodi() or copie_en_cours(q['vid']))
    log(f'nom de {q["label"]} ({res}) : {phrase}')
    noter_renommage(q, etat, res, E)
    notifier('Nom du disque', phrase if res in ('ok', 'a-la-main') else phrase + ' Rebranche-le pour réessayer.')
    return res


@exclusif
def noter_renommage(q, etat, res, E):
    d = disques_lire(etat)
    if res == 'ok':
        v = d['volumes'].setdefault(q['vid'], {'statut': 'nomme'})
        if not q['connu']:
            v.update(label=q['neuf'], nom=q['neuf'], statut='nomme')
        for k in ('nom_questions', 'nom_demande_le'):
            v.pop(k, None)
    elif q['vid'] in d['volumes']:
        d['volumes'][q['vid']]['nom_demande_le'] = 0   # oui, mais pas fait : la question revient au prochain branchement (dans la même limite)
    if res != 'refus':
        E.retenir(d, q['neuf'])                        # écrit, ou peut-être écrit : ce numéro ne resservira pas
    disques_ecrire(d)


# ------------------------------------------------------------------ copies de la station
def copie_en_cours(vid):
    """'' si le receveur n'écrit pas sur ce volume. Seul le verrou compte : un marqueur laissé par un arrêt brutal ne retient rien.
    Marqueur illisible pendant que le verrou est tenu, ou volume non identifié : il est tenu pour occupé."""
    try:
        f = os.open(RUN_COPIES + '/verrou', os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except FileNotFoundError:
        return ''
    except OSError as e:
        return f'copie de la station : état illisible ({e})'
    try:
        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return ''
    except OSError:
        try:
            with open(RUN_COPIES + '/en-cours', encoding='utf-8') as h:
                autre = str(json.load(h)['disque']).partition(':')[2]
        except (OSError, ValueError, KeyError, TypeError):
            autre = ''
        return '' if vid and autre and autre.lower() != vid.lower() else 'copie de la station en cours sur ce disque'
    finally:
        os.close(f)


def racine_source(label, v, etat):
    """La racine de ce disque est-elle une source de Kodi ? Mêmes endroits que le receveur, et la base. Illisible : oui, dans le doute."""
    noms = {n for n in (label, v.get('label'), v.get('nom')) if n}
    if any(s.get('rel') == '' for s in v.get('sources', [])):
        return True
    racines = {f'{MEDIA}/{n}' for n in noms}
    try:
        L = [c for n in noms for c in etat.get(n, {}).get('sources', [])]
        for x in (PROFIL + '/sources.xml', os.path.dirname(os.path.dirname(PROFIL)) + '/sources.xml'):
            if os.path.exists(x):
                L += [p.text or '' for p in ET.parse(x).iter('path')]
        con = connexion()
        try:
            L += [p for (p,) in con.execute("select strPath from path where strContent<>''")]
        finally:
            con.close()
    except Exception:
        return True
    return any(c.rstrip('/') in racines for c in L)


def copies_refusees(label, chemin, v, etat):
    """'' si ce disque peut être autorisé à recevoir des copies, sinon la raison, affichable."""
    if racine_source(label, v, etat):
        return 'il doit d\'abord être rangé (ses vidéos sont lues depuis sa racine)'
    try:
        if any(norm(e.name) in NOMS_FILMS and norm(e.name) != 'films' for e in os.scandir(chemin) if e.is_dir()):
            return 'son dossier de films doit d\'abord s\'appeler « Films »'
        s = os.statvfs(chemin)
    except OSError:
        return 'il ne répond pas'
    return 'il est en lecture seule' if s.f_flag & os.ST_RDONLY else ''


def disque_vide(chemin):
    """Rien d'autre que des dossiers du système ou cachés : le disque peut être proposé. Une clé de documents, elle, n'est jamais questionnée."""
    try:
        return all(n.startswith('.') or DOSSIERS_SYSTEME.match(n) for n in os.listdir(chemin))
    except OSError:
        return False


def copies_possibles(label, chemin, vid, v, etat):
    """Faut-il poser la question des copies ? Une réponse, oui ou non, est définitive ; sans réponse, une relance au plus, un jour après."""
    if SANS_KODI or not vid or type(v.get('copies')) is bool or v.get('copies_questions', 0) >= QUESTIONS_MAX or abs(time.time() - v.get('copies_demande_le', 0)) < RELANCE_S:
        return False
    if v.get('statut') not in ('connu', 'choix') and not disque_vide(chemin):
        return False
    try:
        s = os.statvfs(chemin)
    except OSError:
        return False
    return s.f_bavail * s.f_frsize >= COPIES_LIBRE and not copies_refusees(label, chemin, v, etat)


def question_copies(label, chemin, etat):
    vid, _ = id_volume(chemin)
    if not copies_possibles(label, chemin, vid, disques_lire(etat)['volumes'].get(vid) or {}, etat):
        return None
    return {'genre': 'copies', 'vid': vid, 'label': label, 'chemin': chemin, 'titre': f'« {label} » : recevoir les copies de la station sur ce disque ?',
            'lignes': ['Non', 'Oui, la station pourra y copier des films'], 'echecs': 0, 'apres': 0}


@exclusif
def noter_copies(vid, label, etat, **champs):
    """Suivi de la question des copies ; ne touche à rien d'autre dans l'entrée."""
    d = disques_lire(etat)
    d['volumes'].setdefault(vid, {'label': label, 'statut': 'sans-reponse'}).update(champs)
    disques_ecrire(d)


def regler_copies(vid, oui, etat):
    """Écrit le choix, par UUID. -> '' si c'est fait, sinon la raison (rien n'est écrit)."""
    vid = next((n for n in (os.listdir(PAR_UUID) if os.path.isdir(PAR_UUID) else []) if n.lower() == vid.lower()), vid)
    if not oui:
        with registre():
            d = disques_lire(etat)
            k = next((k for k in d['volumes'] if k.lower() == vid.lower()), None)
            v = d['volumes'].get(k)
            if v is None or v.get('copies') is not True:
                return ''                              # pas autorisé : rien à changer, l'entrée reste telle quelle
            v['copies'] = False
            if v['statut'] == 'connu':                 # encore vide, « connu » ferait enregistrer sa racine au prochain branchement ; « choix » garde Films, Séries et les dossiers retenus
                v['statut'] = 'choix'
            disques_ecrire(d)
        return ''
    ici = [n for n in (os.listdir(MEDIA) if os.path.isdir(MEDIA) else []) if id_volume(f'{MEDIA}/{n}')[0] == vid]
    if len(ici) != 1:
        return 'ce disque n\'est pas branché'
    label, chemin = ici[0], f'{MEDIA}/{ici[0]}'
    if nommer(label, chemin, etat, disques_presents(), ecrire=False)[0]:
        return 'il porte le nom d\'un autre disque, ou n\'a plus le sien : le régler d\'abord'
    with registre():
        d = disques_lire(etat)
        v = d['volumes'].get(vid) or {}
        raison = copies_refusees(label, chemin, v, etat)
        if raison:
            return raison
        regle = {'connu': 'connu', 'choix': 'choix', 'refus': 'choix'}.get(v.get('statut')) or ('choix' if v.get('questions', 0) >= QUESTIONS_MAX else '')      # refus, ou jamais de réponse : « rien à ajouter », écrit comme un choix vide
        if not regle:
            if label in d['a_adopter'] and not v:
                return 'il n\'est pas encore reconnu : le débrancher, puis le rebrancher'
            plan, question = orienter(label, chemin, etat, ecrire=False) if not disque_vide(chemin) else (([], [], ''), None)
            if question or plan is None or plan[0]:
                return 'la question de son contenu attend encore une réponse : le débrancher, puis le rebrancher'
        v = d['volumes'].setdefault(vid, {})
        v.update(label=label, statut=regle or 'connu', copies=True)
        v.setdefault('vu', time.strftime('%Y-%m-%d %H:%M:%S'))
        disques_ecrire(d)
    return ''


def ecran_pret():
    """Vrai si la question peut s'afficher : accueil du profil home (jamais Enfants), rien en lecture, aucun dialogue, quelqu'un est là."""
    if SANS_KODI:
        return False
    try:
        r = Rpc()
    except OSError:
        return False
    try:
        if r.appel('Player.GetActivePlayers', delai=5) or r.appel('Profiles.GetCurrentProfile', delai=5).get('label') != os.path.basename(PROFIL):
            return False
        oui = ['Window.IsActive(home)', 'System.IdleTime(3)']      # 3 s sans touche : la fenêtre n'avale pas un OK en cours
        non = ['System.HasActiveModalDialog', 'System.ScreenSaverActive', 'System.IdleTime(300)', 'Library.IsScanningVideo']
        b = r.appel('XBMC.GetInfoBooleans', {'booleans': oui + non}, delai=5)
        enfant = 'Window(Home).Property(QuiRegarde.Enfant)'        # profil du foyer choisi dans « Qui regarde ? »
        return all(b.get(x) for x in oui) and not any(b.get(x) for x in non) and not r.appel('XBMC.GetInfoLabels', {'labels': [enfant]}, delai=5).get(enfant)
    except Exception:
        return False
    finally:
        r.fermer()


def lire_reponse(nom, jeton):
    try:
        o = json.load(open(os.path.join(ICI, 'question', nom), encoding='utf-8'))
        return o if o.get('jeton') == jeton else None
    except (OSError, ValueError, AttributeError):
        return None


def poser(q):
    """Ouvre la fenêtre dans Kodi (service d'événements local, comme hdmi-garde)."""
    import subprocess
    dossier = os.path.join(ICI, 'question')
    os.makedirs(dossier, exist_ok=True)
    for n in ('accuse.json', 'reponse.json'):
        if os.path.exists(os.path.join(dossier, n)):
            os.remove(os.path.join(dossier, n))
    q['jeton'] = os.urandom(8).hex()
    json_ecrire(os.path.join(dossier, 'demande.json'), {'genre': q.get('genre', ''), 'titre': q.get('titre', ''), 'jeton': q['jeton'], 'label': q['label'], 'chemin': q['chemin'], 'profil': os.path.basename(PROFIL), 'lignes': q['lignes']})
    q['depuis'], q['vue'] = time.monotonic(), False
    subprocess.run([KODI_SEND, f'--action=RunScript({ICI}/question.py,{q["jeton"]})'], timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@exclusif
def suivre_question(q, etat, present):
    """Un pas (sans attente) pour une question. -> None : à revoir plus tard ; 'fini' : close ; 'choix' : réponse gardée, disque à enregistrer."""
    copies = q.get('genre') == 'copies'
    if 'jeton' not in q:
        if time.monotonic() < q['apres'] or not present:
            return None if present else 'fini'
        q['apres'] = time.monotonic() + QUESTION_SONDAGE
        if q.get('genre') == 'nom' and not q['bloque'] and time.monotonic() > q['limite']:
            if not garde_kodi():
                log(f'nom de {q["label"]} : l\'écran ne s\'est pas prêté à la question, le disque garde son nom')
                return 'fini'
            q['limite'] = time.monotonic() + NOM_ATTENTE     # film, analyse ou Kodi arrêté : rien ne serait indexé de toute façon
        if ecran_pret():
            log(f'question posée à l\'écran pour {q["label"]} ' + (f'(nom {q["neuf"]})' if q.get('genre') == 'nom' else '(copies de la station)' if copies else f'({len(q["lignes"])} ligne(s))'))
            poser(q)
        return None
    if not q['vue'] and lire_reponse('accuse.json', q['jeton']):
        q['vue'] = True                               # comptée dès l'affichage : une coupure de courant ne la fait pas revenir en boucle
        d = disques_lire(etat)
        v = d['volumes'].get(q['vid'], {})
        if copies:
            noter_copies(q['vid'], q['label'], etat, copies_questions=v.get('copies_questions', 0) + 1, copies_demande_le=int(time.time()))
        elif q.get('genre') == 'nom':
            note_nom(d, q['vid'], q['label'], nom_questions=v.get('nom_questions', 0) + 1, nom_demande_le=int(time.time()))
        else:
            noter(d, q['vid'], q['label'], statut='sans-reponse', questions=v.get('questions', 0) + 1, demande_le=int(time.time()))
    rep, age = lire_reponse('reponse.json', q['jeton']), time.monotonic() - q['depuis']
    if rep is None and age < (QUESTION_FIN if q['vue'] else QUESTION_ACCUSE):
        return None
    if rep is None and q['vue'] or rep and rep.get('vue') and rep['statut'] not in ('ok', 'refus'):
        log(f'question pour {q["label"]} sans réponse ({rep["statut"] if rep else "délai dépassé"}) : ' + ('le disque garde son nom' if q.get('genre') == 'nom' else 'aucune copie n\'est autorisée' if copies else 'rien n\'est ajouté'))
        q['muette'] = True
        if copies:
            if rep and rep['statut'] != 'sans-reponse':
                noter_copies(q['vid'], q['label'], etat, copies_demande_le=0)
        elif rep and rep['statut'] != 'sans-reponse' and q.get('genre') == 'nom':
            note_nom(disques_lire(etat), q['vid'], q['label'], nom_demande_le=0)
        elif rep and rep['statut'] != 'sans-reponse':    # fenêtre interrompue (lecture, disque retiré) : revient au prochain branchement, sans attendre un jour
            noter(disques_lire(etat), q['vid'], q['label'], demande_le=0)
        return 'fini'
    if rep is None or not rep.get('vue'):              # jamais affichée : nouvel essai plus tard, trois au plus par branchement
        q['echecs'] += 1
        q.pop('jeton')
        q['apres'] = time.monotonic() + 600
        pourquoi = rep['statut'] if rep else 'Kodi ne l\'a pas ouverte'
        log(f'fenêtre non affichée pour {q["label"]} ({pourquoi})' + (' : abandon jusqu\'au prochain branchement' if q['echecs'] >= 3 else ''))
        return 'fini' if q['echecs'] >= 3 else None
    if q.get('genre') == 'nom':
        if rep['statut'] == 'ok':
            return 'renommer'
        log(f'réponse pour {q["label"]} : le disque garde son nom')
        if not q['bloque']:
            note_nom(disques_lire(etat), q['vid'], q['label'], nom_refus=True)
        return 'fini'
    if copies:
        if rep['statut'] == 'refus':
            noter_copies(q['vid'], q['label'], etat, copies=False)
            log(f'réponse pour {q["label"]} : pas de copies de la station')
            return 'fini'
        raison = regler_copies(q['vid'], True, etat)
        log(f'réponse pour {q["label"]} : copies de la station ' + (f'non autorisées, {raison}' if raison else 'autorisées'))
        notifier(f'Disque « {q["label"]} »', f'Copies non autorisées : {raison}.' if raison else 'Il peut recevoir les copies de la station. Pour changer d\'avis : Mes disques.')
        return 'fini'
    import disque_neuf as dn
    choix = {int(i): g for i, g in rep['choix'].items() if 0 <= int(i) < len(q['cands']) and g in ('movies', 'tvshows')}
    sources, exclus = dn.sources_choisies(q['cands'], choix)
    noter(disques_lire(etat), q['vid'], q['label'], statut='choix' if sources else 'refus', sources=sources, exclus=exclus)
    log(f'réponse pour {q["label"]} : {len(sources)} source(s) retenue(s) sur {len(q["cands"])} proposée(s)')
    return 'choix'


def finir_scan(label, sources, etat):
    vid = id_volume(f'{MEDIA}/{label}')[0]
    if copie_en_cours(vid):                            # traitée comme une lecture en cours : l'analyse reste à faire, nouvel essai dans 30 s
        return 'copie de la station en cours sur ce disque'
    r, raison = kodi_pret()
    if not r:
        return raison
    try:
        con = connexion()
        avant = [compte(con, s['chemin']) for s in sources]
        con.close()
        ici = marque(label)
        scanner(r, [s['chemin'] for s in sources], lambda: ici is not None and marque(label) == ici, lambda: copie_en_cours(vid))
        con = connexion()
        apres = [compte(con, s['chemin']) for s in sources]
        con.close()
        nf = sum(a[0] for a in apres) - sum(a[0] for a in avant)
        ne = sum(a[1] for a in apres) - sum(a[1] for a in avant)
        log(f'  scan terminé : +{nf} films, +{ne} épisodes (total {sum(a[0] for a in apres)} films, {sum(a[1] for a in apres)} épisodes)')
        etat[label]['dernier_scan'] = time.strftime('%Y-%m-%d %H:%M:%S')
        etat_ecrire(etat)
        try:
            r.appel('GUI.ShowNotification', {'title': f'Disque USB {label}', 'message': f'{sum(a[0] for a in apres)} films, {sum(a[1] for a in apres)} épisodes', 'displaytime': 6000})
        except Exception:
            pass
        return ''
    except Exception as e:
        return f'scan : {e}'
    finally:
        r.fermer()


def demon():
    log('usb-bibliotheque démarré')
    etat = etat_lire()
    precedent, stable, a_scanner, reessai, questions, vids = set(), {}, {}, {}, {}, {}

    def indexer(label, chemin, demander=True):
        plan, question = orienter(label, chemin, etat, stable[label])
        if plan is None or plan[0]:
            a_scanner[label] = traiter(label, chemin, etat, plan)
        if question and demander:                      # personne n'a répondu à la question du nom : pas de seconde fenêtre dans la foulée
            questions[label] = question
        elif demander and not question:
            proposer_copies(label, chemin)

    def proposer_copies(label, chemin):
        q = question_copies(label, chemin, etat)
        if q:
            questions[label] = q

    def echange(label, chemin):
        """Un autre volume a pris ce nom sans que le retrait ait été vu (longue analyse en cours)."""
        vid = id_volume(chemin)[0]
        return bool(vid and vids.get(label) and vid != vids[label])

    while True:
        try:
            now = disques_presents()
            for label in [l for l in precedent if l in now and echange(l, now[l])]:
                log(f'{label} : un autre disque a pris sa place')
                for t in (stable, a_scanner, reessai, questions, vids):
                    t.pop(label, None)
                precedent.discard(label)
            for label in list(precedent - set(now)):
                log(f'disque retiré : {label} (rien n\'est supprimé de la bibliothèque)')
            for label, chemin in now.items():
                if label in precedent:
                    continue
                stable[label] = stable.get(label, 0) + 1
                if stable[label] < 2 or time.time() < reessai.get(label, 0):
                    continue
                log(f'disque branché : {label}')
                try:
                    bloque, question = nommer(label, chemin, etat, now, stable[label])
                    if question:
                        questions[label] = question
                    elif not bloque:
                        indexer(label, chemin)
                    precedent.add(label)
                    vids[label] = id_volume(chemin)[0]
                except Attendre:
                    log('  identifiant du volume pas encore connu')
                except Exception as e:
                    log(f'  échec enregistrement {label} : {e} (nouvel essai dans 60 s)')
                    reessai[label] = time.time() + 60
            for label in list(stable):
                if label not in now:
                    stable.pop(label)
                    precedent.discard(label)
                    a_scanner.pop(label, None)
                    reessai.pop(label, None)           # rebranché : repris aussitôt
                    vids.pop(label, None)
            for label in list(questions):
                q = questions[label]
                if q.get('genre') == 'copies' and 'jeton' not in q and label in a_scanner and label in now:
                    continue                          # après l'analyse, jamais par-dessus ; les autres questions n'attendent pas
                suite = suivre_question(q, etat, label in now)
                if suite:
                    questions.pop(label)
                if q.get('genre') == 'nom' and suite and label in now and id_volume(now[label])[0] == q['vid']:
                    if suite == 'renommer':
                        renommer_disque(q, etat)       # réussi : le disque réapparaît, sous son nom, au sondage suivant ; sinon : rien d'indexé jusqu'au prochain branchement
                    elif not q['bloque']:
                        try:
                            indexer(label, now[label], not q.get('muette'))
                        except Exception as e:         # disque retiré, base occupée : reprise complète dans 60 s
                            log(f'  échec enregistrement {label} : {e} (nouvel essai dans 60 s)')
                            precedent.discard(label)
                            reessai[label] = time.time() + 60
                if suite == 'choix' and label in now and id_volume(now[label])[0] == q['vid']:
                    plan = plan_choix(label, now[label], disques_lire(etat)['volumes'][q['vid']])
                    if plan[0]:
                        a_scanner[label] = traiter(label, now[label], etat, plan)
                        reessai.pop(label, None)
                    if disques_lire(etat)['volumes'][q['vid']]['statut'] == 'choix':
                        proposer_copies(label, now[label])
                break                                 # une question à la fois
            for label in list(a_scanner):
                if time.time() < reessai.get(label, 0) or echange(label, f'{MEDIA}/{label}'):
                    continue
                raison = finir_scan(label, a_scanner[label], etat)
                if raison:
                    if raison not in ('USB_SANS_KODI',):
                        log(f'  scan de {label} différé : {raison}')
                    reessai[label] = time.time() + 30
                else:
                    a_scanner.pop(label)
        except Exception as e:
            log(f'erreur boucle : {e}')
        time.sleep(SONDAGE)


def commande_remettre(label):
    """Remet son nom à un disque connu monté sous un autre (même travail que le oui à l'écran). -> message d'erreur, '' si fait."""
    chemin, etat = f'{MEDIA}/{label}', etat_lire()
    vid, _ = id_volume(chemin)
    v = disques_lire(etat)['volumes'].get(vid or '', {})
    voulu = v.get('nom') or v.get('label')
    if renommage_interrompu(vid, label):
        return 'renommage interrompu : le reprendre depuis la station (disque-box-renommer.py --retour)'
    if v.get('statut') not in ('connu', 'choix', 'nomme') or voulu == label:
        return 'ce disque n\'est pas connu sous un autre nom'
    r = renommer_disque({'label': label, 'chemin': chemin, 'vid': vid, 'neuf': voulu, 'connu': True}, etat)
    return '' if r == 'ok' else f'non fait ({r}), raison ci-dessus'


COPIES_EFFACEES = 'L\'autorisation de recevoir les copies de la station est effacée aussi. Les films déjà copiés restent ; la question reviendra au prochain branchement.'


@exclusif
def commande_redemander(label, etat):
    d = disques_lire(etat)
    vids = [k for k, v in d['volumes'].items() if v.get('label') == label]
    copies = [k for k in vids if d['volumes'].pop(k).get('copies') is True]
    d['a_adopter'] = [l for l in d['a_adopter'] if l != label]
    disques_ecrire(d)
    if copies:
        print(COPIES_EFFACEES)
        notifier(f'Disque « {label} »', COPIES_EFFACEES)
    return len(vids)


def commande_oublier(label):
    chemin = f'{MEDIA}/{label}'
    etat = etat_lire()
    chemins = list(etat.get(label, {}).get('sources', [])) or [chemin + '/', chemin + '/Films/', chemin + '/Séries/']
    con = connexion()
    n = con.execute('delete from path where substr(strPath,1,length(?))=? and idPath not in (select idPath from files) and idPath not in (select idPath from tvshowlinkpath)', (chemin + '/', chemin + '/')).rowcount
    con.commit()
    con.close()
    f = os.path.join(PROFIL, 'sources.xml')
    txt = open(f, encoding='utf-8').read()
    avant = txt
    txt = re.sub(r'[ \t]*<source>\s*<name>USB ' + re.escape(escape(label)) + r' – [^<]*</name>.*?</source>\n', '', txt, flags=re.S)
    if txt != avant:
        shutil.copy2(f, os.path.join(os.path.dirname(ETAT), 'sauvegardes', 'sources.xml.avant-oublier-' + time.strftime('%Y%m%d-%H%M%S')))
        open(f + '.usb-new', 'w', encoding='utf-8').write(txt)
        os.replace(f + '.usb-new', f)
    commande_redemander(label, etat)
    etat.pop(label, None)
    etat_ecrire(etat)
    log(f'oublié : {label} ({n} lignes path sans fichier retirées, sources.xml {"modifié" if txt != avant else "inchangé"}) ; films et épisodes déjà dans la bibliothèque non touchés')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'demon'
    if cmd == 'demon':
        demon()
    elif cmd == 'simuler':
        for lab, ch in disques_presents().items():
            print(f'== {lab} ({ch})')
            plan = None
            try:
                bloque, question = nommer(lab, ch, etat_lire(), disques_presents(), ecrire=False)
                if question:
                    print('   question du nom :', question['titre'], question['lignes'])
                if bloque:
                    print('   rien n\'est analysé tant que ce disque connu porte un autre nom')
                    continue
                plan, question = orienter(lab, ch, etat_lire(), ecrire=False)
                if not question:
                    q = question_copies(lab, ch, etat_lire())
                    print('   question des copies :', q['titre']) if q else None
                for l in question['lignes'] if question else []:
                    print('   question :', '[x]' if l['coche'] else '[ ]', l['libelle'])
            except Exception as e:
                print(f'   analyse impossible ({type(e).__name__} : {e})')
            _, acts = enregistrer(lab, ch, ecrire=False, plan=plan)
            for a in acts:
                print('  ', a)
            print('   sources :', [(s['nom'], s['chemin'], s['contenu']) for s in (plan or plan_disque(lab, ch))[0]])
    elif cmd == 'etat':
        print(json.dumps(etat_lire(), ensure_ascii=False, indent=1))
        print('présents :', list(disques_presents()))
    elif cmd == 'rescan' and len(sys.argv) == 3:
        et = etat_lire()
        ch = f'{MEDIA}/{sys.argv[2]}'
        if nommer(sys.argv[2], ch, et, ecrire=False)[0]:
            sys.exit('disque connu sous un autre nom : rien n\'est analysé (le débrancher et le rebrancher pour voir la question à l\'écran)')
        plan, question = orienter(sys.argv[2], ch, et)
        if question:
            print('question en attente : dossiers douteux non ajoutés (débrancher et rebrancher le disque pour la voir à l\'écran)')
        if plan is not None and not plan[0]:
            sys.exit('rien à analyser sur ce disque')
        src = traiter(sys.argv[2], ch, et, plan)
        print(finir_scan(sys.argv[2], src, et) or 'scan terminé')
    elif cmd == 'redemander' and len(sys.argv) == 3:
        print(f'{commande_redemander(sys.argv[2], etat_lire())} disque(s) à redemander au prochain branchement')
    elif cmd == 'remettre' and len(sys.argv) == 3:
        sys.exit(commande_remettre(sys.argv[2]) or 0)
    elif cmd == 'copies' and len(sys.argv) == 4 and sys.argv[3] in ('oui', 'non'):
        raison = regler_copies(sys.argv[2], sys.argv[3] == 'oui', etat_lire())
        if not raison:
            log(f'copies de la station {"autorisées" if sys.argv[3] == "oui" else "non autorisées"} (volume {sys.argv[2]}, par commande)')
        print(json.dumps({'fait': not raison, 'raison': raison}))
    elif cmd == 'oublier' and len(sys.argv) == 3:
        commande_oublier(sys.argv[2])
    else:
        sys.exit('usage : usb-bibliotheque.py [demon|simuler|etat|rescan LABEL|oublier LABEL|redemander LABEL|remettre LABEL|copies UUID oui|non]')
