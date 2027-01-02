#!/usr/bin/python3
"""renommer_box.py : partie BOX de scripts/disque-box-renommer.py (disque déjà dans la bibliothèque : « Nouveau nom » -> BOX-01). Ne pas lancer à la main.
usage : python3 -I renommer_box.py simuler|appliquer|retour|copie|verifier   (paramètres JSON sur l'entrée standard ; dernière ligne écrite : le bilan JSON)
Déposé avec etiquette.py dans le dossier de sauvegarde de l'opération ; il y laisse aussi les copies, journal.json et sortie.log.
Ordre : contrôles, Kodi et usb-bibliotheque arrêtés, copies, intégrité, RÉPÉTITION sur une copie de la base, étiquette, rangement éventuel, base
(une transaction, contrôlée avant de la valider), fichiers, redémarrage. Tout échec défait ce qui a été fait. Jamais VideoLibrary.Clean ; aucune ligne supprimée,
sauf le lien d'une série vers un dossier qui n'existe plus. Une liaison SSH coupée n'arrête pas l'opération."""
import ast, hashlib, json, os, re, shutil, signal, socket, sqlite3, subprocess, sys, time, urllib.parse
from xml.sax.saxutils import escape
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.dont_write_bytecode = True
import etiquette as E

RACINE = os.environ.get('DBR_RACINE', '')              # essais hors box seulement
UD = RACINE + '/storage/.kodi/userdata'
PROFIL = UD + '/profiles/home'
CFG = RACINE + '/storage/.config/usb-bibliotheque'
RPC = ('127.0.0.1', int(os.environ.get('DBR_PORT', '9090')))
ARRET_KODI = 45
if RACINE:
    E.MEDIA, E.DEV, E.MOUNTINFO, E.PAR_UUID = RACINE + '/var/media', RACINE + '/dev/', RACINE + '/mountinfo', RACINE + '/by-uuid'
    E.PROC, E.SYS, E.UDEV, E.PAUSE, E.LIBERATION, E.MONTAGE = RACINE + '/proc', RACINE + '/sys', RACINE + '/udev', .05, .5, .5
MEDIA = E.MEDIA
SYSTEME = re.compile(r'^(\$recycle\.bin|system volume information|found\.\d+|lost\+found|\.trash.*|recycler)$', re.I)
RESERVES = {'films', 'film', 'movies', 'movie', 'cinema', 'series', 'serie', 'tv', 'tvshows', 'tv shows', 'tv series', 'shows'}      # usb-bibliotheque en ferait des sources


class Arret(Exception):
    """Message pour l'humain ; ce qui a été fait est défait."""


def dire(m):
    l = time.strftime('%H:%M:%S ') + m
    try:
        print(l, flush=True)
    except OSError:
        pass
    try:
        with open(ICI + '/sortie.log', 'a', encoding='utf-8') as f:
            f.write(l + '\n')
    except OSError:
        pass


def json_ecrire(p, obj):
    with open(p + '.new', 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(p + '.new', p)


# ------------------------------------------------------------------ chemins : tels quels, ou codés dans une adresse de Kodi (image://video@%2fvar…, udf://, bluray://udf%3a…)
def coder(s, niveau):
    """Comme CURL::Encode de Kodi (minuscules ; lettres, chiffres et -_.!() gardés)."""
    for _ in range(niveau):
        s = ''.join(chr(o) if chr(o).isalnum() and o < 128 or chr(o) in '-_.!()' else '%%%02x' % o for o in s.encode())
    return s


def motif(s, niveau):
    """Motif de la forme codée : casse des chiffres hexadécimaux libre, caractère ASCII codé ou non accepté."""
    if niveau == 0:
        return re.escape(s)
    out = ''
    for o in s.encode():
        pc = '%' + '25' * (niveau - 1)
        hexa = pc + ''.join('[%s%s]' % (h, h.upper()) if h.isalpha() else h for h in '%02x' % o)
        out += '(?:%s|%s)' % (re.escape(chr(o)), hexa) if 32 < o < 127 and chr(o) not in '/%' else hexa
    return out


def remplaceur(avant, apres):
    """f(texte) : remplace le chemin `avant` (sans / final) là où il est entier : « /var/media/Nouveau nom 2 » n'est pas « /var/media/Nouveau nom »."""
    M = [(re.compile((r'(?<![\w.\-])' if n == 0 else '') + motif(avant, n) + r'(?=$|[/?|"<]| , |%(?:25)*2[fF])'), coder(apres, n)) for n in range(3)]
    def f(t):
        for m, b in M:
            t = m.sub(lambda _: b, t)
        return t
    return f


def cite(nom):
    """Filtre SQL large (sans casse ASCII) pour ne passer au remplaceur que les textes possibles."""
    return [x.lower() for x in dict.fromkeys(coder('/' + nom, n) for n in range(3))]


def colonnes(con):
    """Toutes les colonnes de toutes les tables : la liste vient du schéma, pas d'une liste écrite ici."""
    q = lambda s: '"' + s.replace('"', '""') + '"'
    for (t,) in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name").fetchall():
        for c in con.execute('pragma table_info(%s)' % q(t)).fetchall():
            yield t, c[1], q(t), q(c[1])


def citations(con, nom):
    """{table.colonne: nombre} des textes qui portent le chemin de ce disque."""
    vu, cle = remplaceur(MEDIA + '/' + nom, '!'), cite(nom)
    con.create_function('porte', 1, lambda x: int(vu(x) != x), deterministic=True)
    out = {}
    for t, c, qt, qc in colonnes(con):
        n = con.execute('select count(*) from %s where typeof(%s)=\'text\' and (%s) and porte(%s)' % (qt, qc, ' or '.join('instr(lower(%s),?)' % qc for _ in cle), qc), cle).fetchone()[0]
        if n:
            out[t + '.' + c] = n
    return out


def remplacer(con, fonctions, nom, sauf=()):
    cle, out = cite(nom), {}
    def tout(x):
        for f in fonctions:
            x = f(x)
        return x
    con.create_function('neuf', 1, tout, deterministic=True)
    for t, c, qt, qc in colonnes(con):
        if t in sauf:
            continue
        n = con.execute('update %s set %s=neuf(%s) where typeof(%s)=\'text\' and (%s) and neuf(%s)<>%s' % (qt, qc, qc, qc, ' or '.join('instr(lower(%s),?)' % qc for _ in cle), qc, qc), cle).rowcount
        if n:
            out[t + '.' + c] = n
    return out


# ------------------------------------------------------------------ rangement interne : [[avant, après], …] relatifs au disque, fichiers seulement
def verifier_moves(moves, point, con, nom, retour=False):
    if not isinstance(moves, list) or not all(isinstance(m, (list, tuple)) and len(m) == 2 and all(isinstance(x, str) for x in m) for m in moves):
        raise Arret('liste de rangement illisible : attendu [["avant", "après"], …]')
    ecarts = []
    for a, b in moves:
        for x in (a, b):
            p = x.split('/')
            if x.startswith('/') or any(c in ('', '.', '..') for c in p) or any(SYSTEME.match(c) for c in p) or any(len(c) > 255 for c in p):
                ecarts.append('chemin refusé : ' + x)
        if not retour and any(re.search(r'[\\:*?"<>|\x00-\x1f]', c) or c != c.rstrip('. ') or c != c.lstrip() for c in b.split('/')):
            ecarts.append('caractère interdit sous Windows : ' + b)
        if not retour and '/' not in b:
            ecarts.append('cible à la racine du disque : ' + b)
        if not retour and E.norme(b.split('/')[0]) in RESERVES:
            ecarts.append('« %s » changerait les sources du disque (pas géré par cet outil) : %s' % (b.split('/')[0], b))
        if os.path.splitext(a)[1].lower() != os.path.splitext(b)[1].lower():
            ecarts.append('extension changée : ' + b)
        if retour and not os.path.lexists(point + '/' + a) and os.path.isfile(point + '/' + b):      # retour repris après une coupure : déjà remis à sa place
            continue
        if not os.path.isfile(point + '/' + a) or os.path.islink(point + '/' + a):
            ecarts.append('fichier absent : ' + a)
        if os.path.lexists(point + '/' + b):
            ecarts.append('cible déjà là : ' + b)
        d, f = os.path.split(MEDIA + '/' + nom + '/' + b)
        if con.execute('select 1 from files join path using(idPath) where strPath=? and strFilename=?', (d + '/', f)).fetchone():
            ecarts.append('cible déjà dans la bibliothèque : ' + b)
    A, B = [a.lower() for a, _ in moves], [b.lower() for _, b in moves]
    if len(set(A)) < len(A) or len(set(B)) < len(B) or set(A) & set(B):
        ecarts.append('un même fichier est cité deux fois (casse ignorée), ou une cible est aussi un départ')
    if ecarts:
        raise Arret('rangement refusé : ' + ' ; '.join(ecarts[:12]) + (' ; et %d autre(s)' % (len(ecarts) - 12) if len(ecarts) > 12 else ''))
    cites, seuls = {a for a, _ in moves}, []
    for a, _ in moves:                                 # sous-titres et images de même nom : signalés, jamais déplacés d'office
        d, base = os.path.split(point + '/' + a)
        t = os.path.splitext(base)[0]
        seuls += [os.path.relpath(d + '/' + x, point) for x in (os.listdir(d) if os.path.isdir(d) else ()) if x != base and x.startswith(t + '.') or x.startswith(t + '-')]
    return sorted({x for x in seuls if x not in cites})


def id_path(con, dossier):
    """idPath de `dossier` (avec / final) ; ligne créée, avec ses parents jusqu'au disque, si elle manque."""
    r = con.execute('select idPath from path where strPath=? order by idPath limit 1', (dossier,)).fetchone()
    if r:
        return r[0]
    parent = dossier.rstrip('/').rsplit('/', 1)[0] + '/'
    haut = id_path(con, parent) if parent.startswith(MEDIA + '/') and parent != MEDIA + '/' else None
    return con.execute('insert into path (strPath, dateAdded, idParentPath) values (?,?,?)', (dossier, time.strftime('%Y-%m-%d %H:%M:%S'), haut)).lastrowid


def liens(con, nom):
    R = MEDIA + '/' + nom + '/'
    return [[s, p[len(R):]] for s, p in con.execute('select idShow, strPath from tvshowlinkpath join path using(idPath) where substr(strPath,1,length(?))=? order by 1,2', (R, R))]


def ranger_base(con, moves, nom, point, voulus=None):
    """Suit dans la base des fichiers déjà déplacés ; `nom` : nom du disque dans la base à cet instant."""
    R, n = MEDIA + '/' + nom + '/', 0
    fonctions, series = [], {}
    for a, b in moves:
        (da, fa), (db, fb) = os.path.split(R + a), os.path.split(R + b)
        da, db = da + '/', db + '/'
        fonctions.append(remplaceur(R + a, R + b))
        ids = [x[0] for x in con.execute('select idFile from files join path using(idPath) where strPath=? and strFilename=?', (da, fa))]
        if not ids:
            continue
        ip = id_path(con, db)
        for i in ids:
            n += 1
            con.execute('update files set idPath=?, strFilename=? where idFile=?', (ip, fb, i))
            for t, chemin, parent in (('episode', 'c18', 'c19'), ('movie', 'c22', 'c23'), ('musicvideo', 'c13', 'c14')):
                for (rid, c) in con.execute('select rowid, %s from %s where idFile=?' % (chemin, t), (i,)).fetchall():
                    if c == da + fa:
                        con.execute('update %s set %s=?, %s=? where rowid=?' % (t, chemin, parent), (db + fb, str(ip), rid))
                    elif c == da:                      # film rangé dans son dossier : la fiche pointe le dossier
                        con.execute('update %s set %s=?, %s=? where rowid=?' % (t, chemin, parent), (db, str(id_path(con, os.path.dirname(db[:-1]) + '/')), rid))
            for (s,) in con.execute('select distinct idShow from episode where idFile=? and idShow>0', (i,)).fetchall():
                src = [x[0] for x in con.execute("select strPath from path where strContent='tvshows' and substr(?,1,length(strPath))=strPath order by length(strPath) desc", (db,))]
                base = next((x for x in src if x != db), R)       # la série est le premier dossier sous sa source
                series.setdefault(s, set())
                if db != base:
                    series[s].add(base + db[len(base):].split('/')[0] + '/')
        con.execute("update path set strHash='' where strPath in (?,?)", (da, db))
    remplacer(con, fonctions, nom, sauf=('path', 'files'))       # vignettes et autres adresses qui citent le fichier
    for s, r in voulus or []:                          # retour : les liens notés avant le rangement
        if s in series:
            series[s].add(R + r)
    for s, dossiers in series.items():
        for d in dossiers:
            con.execute('insert or ignore into tvshowlinkpath values (?,?)', (s, id_path(con, d)))
            con.execute("update path set strHash='' where strPath=?", (d,))
        for ip, p in con.execute('select l.idPath, p.strPath from tvshowlinkpath l join path p using(idPath) where l.idShow=? and substr(p.strPath,1,length(?))=?', (s, R, R)).fetchall():
            reste = con.execute('select 1 from episode e join files using(idFile) join path p using(idPath) where e.idShow=? and substr(p.strPath,1,length(?))=? limit 1', (s, p, p)).fetchone()
            if dossiers and not reste and p not in dossiers and not os.path.isdir(point + '/' + p[len(R):]):
                con.execute('delete from tvshowlinkpath where idShow=? and idPath=?', (s, ip))
    return n


# ------------------------------------------------------------------ relevés
def releve(con, nom):
    """Compte de ce que Kodi sait de ce disque, et détail par fichier (vu, date, reprise)."""
    R = MEDIA + '/' + nom + '/'
    un = lambda q: con.execute(q, (R, R)).fetchone()[0]
    ou = ' where substr(strPath,1,length(?))=?'
    c = {'episodes': un('select count(*) from episode_view' + ou), 'episodes_vus': un('select count(*) from episode_view' + ou + ' and playCount>0'),
         'episodes_repris': un('select count(*) from episode_view' + ou + ' and resumeTimeInSeconds>0'), 'films': un('select count(*) from movie_view' + ou),
         'films_vus': un('select count(*) from movie_view' + ou + ' and playCount>0'), 'films_repris': un('select count(*) from movie_view' + ou + ' and resumeTimeInSeconds>0'),
         'series': un('select count(distinct idShow) from tvshowlinkpath join path using(idPath)' + ou), 'fichiers': un('select count(*) from files join path using(idPath)' + ou),
         'lignes_episode': un('select count(*) from episode join files using(idFile) join path using(idPath)' + ou), 'vignettes': 0}
    con.create_function('vignette', 1, lambda u: int(bool(re.search(motif(R[:-1], 1) + '%2[fF]', u))), deterministic=True)
    c['vignettes'] = con.execute("select count(*) from art where typeof(url)='text' and instr(url,'%') and vignette(url)").fetchone()[0]
    d = {p[len(R):] + f: [a, b, s, t] for p, f, a, b, s, t in con.execute('select strPath, strFilename, playCount, lastPlayed, max(timeInSeconds), max(totalTimeInSeconds) from files join path using(idPath) '
         'left join bookmark on bookmark.idFile=files.idFile and bookmark.type=1' + ou + ' group by files.idFile', (R, R))}
    return c, d


def somme(a, b):
    return {k: a[k] + b[k] for k in a}


def integre(con):
    r = con.execute('pragma integrity_check').fetchall()
    if r != [('ok',)]:
        raise Arret('base vidéo abîmée : ' + str(r[0][0])[:200])


def base():
    p = [x for x in os.listdir(PROFIL + '/Database') if re.fullmatch(r'MyVideos\d+\.db', x)]
    if p != ['MyVideos131.db']:
        raise Arret('base vidéo inattendue (%s) : cet outil ne connaît que MyVideos131.db (Kodi 21)' % ', '.join(sorted(p)))
    return PROFIL + '/Database/' + p[0]


def travail_base(p, ancien, neuf, moves, point, voulus=None):
    """Toute la modification de la base, dans UNE transaction ; validée seulement si l'intégrité, les comptes et le détail par fichier sont bons."""
    con = sqlite3.connect(p, timeout=30, isolation_level=None)
    try:
        con.execute('pragma foreign_keys=off')
        con.execute('begin immediate')
        try:
            integre(con)
            (a1, d1), (a2, d2) = releve(con, ancien), releve(con, neuf)
            touche = remplacer(con, [remplaceur(MEDIA + '/' + ancien, MEDIA + '/' + neuf)], ancien)
            suivis = ranger_base(con, moves, neuf, point, voulus) if moves else 0
            integre(con)
            apres, d = releve(con, neuf)
            dep = {a: b for a, b in moves}
            attendu = {dep.get(k, k): v for k, v in list(d1.items()) + list(d2.items())}
            avant = somme(a1, a2)
            if citations(con, ancien):
                raise Arret('il reste des chemins « %s » dans la base' % ancien)
            if {k: v for k, v in apres.items() if k != 'series'} != {k: v for k, v in avant.items() if k != 'series'} or (not moves and apres != avant) or d != attendu:
                raise Arret('comptes différents après modification : avant %s, après %s' % (avant, apres))
            con.execute('commit')
        except BaseException:
            if con.in_transaction:
                con.execute('rollback')
            raise
        return {'colonnes': touche, 'fichiers_suivis': suivis, 'avant': avant, 'apres': apres}
    finally:
        con.close()


# ------------------------------------------------------------------ fichiers de réglages
def textes(ancien, neuf, vid, retour):
    """{fichier: nouveau contenu (octets)} pour ceux qui changent."""
    out, a, b = {}, MEDIA + '/' + ancien, MEDIA + '/' + neuf
    brut, xml = remplaceur(a, b), remplaceur(escape(a), escape(b))
    for f in (PROFIL + '/sources.xml', UD + '/sources.xml', PROFIL + '/favourites.xml', UD + '/favourites.xml'):
        if os.path.isfile(f):
            t = open(f, encoding='utf-8', newline='').read()
            n = xml(brut(t))
            if f.endswith('sources.xml'):
                n = n.replace('<name>USB %s –' % escape(ancien), '<name>USB %s –' % escape(neuf))
            if n != t:
                out[f] = n.encode()
    def tout(x):
        return brut(x) if isinstance(x, str) else [tout(y) for y in x] if isinstance(x, list) else {k: tout(v) for k, v in x.items()} if isinstance(x, dict) else x
    for f in (CFG + '/disques.json', CFG + '/disques.json.bak'):
        if os.path.isfile(f):
            t = open(f, 'rb').read()
            d = tout(json.loads(t))
            v = d['volumes'].get(vid)
            if v is None:
                v = d['volumes'][vid] = {'statut': 'connu', 'label': ancien}
                d['a_adopter'] = [x for x in d['a_adopter'] if x != ancien]
            v['label'] = neuf
            v.pop('nom', None)
            for k in ('nom_questions', 'nom_demande_le', 'nom_refus'):
                v.pop(k, None)
            if E.numero(neuf):
                v['nom'] = neuf
                E.retenir(d, neuf)
            if retour and E.numero(ancien):            # opération annulée : le numéro n'a pas servi
                d['numeros'] = [x for x in d.get('numeros', []) if x != E.numero(ancien)]
            n = json.dumps(d, indent=1).encode()
            if json.loads(t) != d:
                out[f] = n
    f = CFG + '/etat.json'
    if os.path.isfile(f):
        t = json.load(open(f, encoding='utf-8'))
        n = {(neuf if k == ancien else k): tout(v) for k, v in t.items() if not (k == neuf and ancien in t)}
        if n != t:
            out[f] = json.dumps(n, ensure_ascii=False, indent=1).encode()
    return out


def deposer(f, contenu):
    s = os.stat(f)
    with open(f + '.nom-new', 'wb') as h:
        h.write(contenu)
        h.flush()
        os.fsync(h.fileno())
    os.chmod(f + '.nom-new', s.st_mode & 0o7777)
    os.chown(f + '.nom-new', s.st_uid, s.st_gid)
    os.replace(f + '.nom-new', f)


def ailleurs(nom, faits):
    """Autres fichiers de réglages qui citent encore l'ancien chemin : dits, jamais modifiés."""
    cle, out = [x.encode() for x in cite(nom)], []
    for r, ds, fs in os.walk(RACINE + '/storage'):
        rel = r[len(RACINE):]
        ds[:] = [d for d in ds if not (d in ('Thumbnails', '__pycache__', 'packages', 'backup', 'sauvegardes') or d.startswith('backup-claude') or rel == '/storage' and d not in ('.kodi', '.config') or rel == '/storage/.kodi' and d != 'userdata')]
        for x in fs:
            p = r + '/' + x
            try:
                if p not in faits and not os.path.islink(p) and os.path.getsize(p) < 200 << 20:
                    b = open(p, 'rb').read().lower()
                    if any(b'media' + c in b for c in cle):
                        out.append(p[len(RACINE):])
            except OSError:
                pass
    return sorted(out)


# ------------------------------------------------------------------ Kodi et services
def rpc(m, p=None):
    s = socket.create_connection(RPC, timeout=10)
    try:
        s.sendall(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': m, 'params': p or {}}).encode())
        b = b''
        while True:
            d = s.recv(65536)
            if not d:
                raise OSError('réponse coupée')
            b += d
            try:
                o = json.loads(b)
            except ValueError:
                continue
            if o.get('id') == 1:
                return o['result']
            b = b''
    finally:
        s.close()


def kodi_libre():
    """Kodi doit répondre, ne rien lire et ne rien analyser : muet = occupé."""
    try:
        if rpc('Player.GetActivePlayers') != []:
            raise Arret('lecture en cours (pause comprise) : rien fait')
        if rpc('XBMC.GetInfoBooleans', {'booleans': ['Library.IsScanningVideo']})['Library.IsScanningVideo']:
            raise Arret('analyse de la bibliothèque en cours : rien fait')
    except (OSError, ValueError, KeyError) as e:
        raise Arret('Kodi ne répond pas (%s) : rien fait' % type(e).__name__)


def systemctl(*a, delai=90):
    return E.commande('systemctl', *a, delai=delai)[0]


def kodi_vivant():
    for pid in os.listdir(E.PROC):
        if pid.isdigit():
            try:
                if open('%s/%s/comm' % (E.PROC, pid)).read().strip() == 'kodi.bin':
                    return True
            except OSError:
                pass
    return False


def arreter():
    systemctl('stop', 'usb-bibliotheque')
    if systemctl('is-active', '--quiet', 'usb-bibliotheque') == 0:
        raise Arret('usb-bibliotheque ne s\'arrête pas')
    systemctl('stop', 'kodi')
    fin = time.monotonic() + ARRET_KODI
    while kodi_vivant():
        if time.monotonic() > fin:
            raise Arret('Kodi ne s\'arrête pas')
        time.sleep(.5)


def redemarrer():
    bon = systemctl('start', 'kodi') == 0
    bon = systemctl('start', 'usb-bibliotheque') == 0 and bon
    dire('Kodi et usb-bibliotheque relancés' if bon else 'ATTENTION : relance incomplète ; sur la box : systemctl start kodi usb-bibliotheque')
    return bon


# ------------------------------------------------------------------ coupure de courant : ce que fera le service au redémarrage
def protection():
    """'' si le service installé n'analyse jamais un disque connu sous un autre nom ; sinon la raison. La constante est lue dans le code, pas dans un commentaire."""
    try:
        with open(CFG + '/usb-bibliotheque.py', encoding='utf-8') as f:
            v = [n.value.value for n in ast.parse(f.read()).body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and [getattr(t, 'id', '') for t in n.targets] == ['PROTECTION_NOMS']]
    except (OSError, ValueError, SyntaxError) as e:
        return 'service usb-bibliotheque illisible (%s)' % type(e).__name__
    if not v or type(v[-1]) is not int or v[-1] < 1:
        return 'le service usb-bibliotheque installé ne protège pas un disque renommé : poser d\'abord le kit (poser-disque-neuf.sh --appliquer)'
    manque = [f for f in ('etiquette.py', 'disque_neuf.py', 'question.py') if not os.path.isfile(CFG + '/' + f)]
    return 'kit usb-bibliotheque incomplet : ' + ', '.join(manque) if manque else ''


def marque():
    return CFG + '/renommage-en-cours.json'


def marquer(contenu):
    """Marque lue par le service : tant qu'elle est là, il ne touche pas à ce disque. None : la retire."""
    if contenu is not None:
        json_ecrire(marque(), contenu)
    elif os.path.exists(marque()):
        os.remove(marque())
    d = os.open(CFG, os.O_RDONLY)
    try:
        os.fsync(d)
    finally:
        os.close(d)


def marque_lue():
    try:
        with open(marque(), encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {'dossier': '(illisible)'}


# ------------------------------------------------------------------ opération
def ou_est(vid):
    """Dossier où est monté ce volume."""
    for p, dev, _ in E.montages():
        if os.path.dirname(p) == MEDIA and dev.startswith(E.DEV):
            try:
                if E.identite(dev)[1] == vid:
                    return p
            except OSError:
                pass
    raise Arret('le disque n\'est pas branché')


def trouver(ancien, vid):
    """UUID du disque à renommer : celui du registre, sinon celui du volume monté sous ce nom."""
    if vid:
        return vid
    for p, dev, _ in E.montages():
        if p == MEDIA + '/' + ancien:
            return E.identite(dev)[1]
    raise Arret('aucun disque monté sous « %s »' % ancien)


def controles(P, moves, ouvre='ro'):
    """Tout ce qui peut être su sans rien arrêter ni écrire. -> (point, uuid, bilan)"""
    ancien, neuf = P['ancien'], P['neuf']
    if not P.get('retour'):
        if marque_lue():
            raise Arret('une opération a été interrompue : la défaire d\'abord par --retour (%s)' % marque_lue().get('dossier'))
        if protection():
            raise Arret(protection())
    if ancien == neuf or not P.get('retour') and not E.CONVENTION.match(neuf):
        raise Arret('nom refusé : ' + neuf)
    vid = trouver(ancien, P.get('uuid'))
    point = ou_est(vid)
    if point not in (MEDIA + '/' + ancien, MEDIA + '/' + neuf):
        raise Arret('le disque est monté sous un nom inattendu : ' + point)
    if point != MEDIA + '/' + ancien and not P.get('retour'):
        raise Arret('le disque porte déjà le nom « %s » : passer par --verifier' % neuf)
    if point == MEDIA + '/' + ancien:
        try:
            dev, fs = E.verifier(point, vid, neuf)
        except E.Refus as e:
            raise Arret('disque : %s' % e)
    else:
        dev, fs = '', ''
    if os.path.isfile(CFG + '/disques.json'):
        d = json.load(open(CFG + '/disques.json', encoding='utf-8'))
        autre = [k for k, v in d['volumes'].items() if k != vid and neuf in (v.get('label'), v.get('nom'))]
        if autre or not P.get('retour') and E.numero(neuf) in d.get('numeros', []):
            raise Arret('« %s » a déjà été donné à un autre disque' % neuf)
        if not P.get('retour') and (d['volumes'].get(vid) or {}).get('statut') not in ('connu', 'choix'):      # sans UUID noté, le service prendrait ce disque pour un neuf après une coupure
            raise Arret('identifiant du disque pas encore noté par usb-bibliotheque : ' + ('relancer le service, disque branché, puis recommencer' if ancien in d['a_adopter'] else 'c\'est à lui de proposer le nom, au branchement'))
    elif not P.get('retour'):
        raise Arret('registre disques.json absent')
    coupee = P.get('retour') and os.path.exists(base() + '-journal')      # transaction coupée que Kodi n'a pas encore annulée : SQLite doit pouvoir écrire pour le faire
    con = sqlite3.connect('file:%s?mode=%s' % (urllib.parse.quote(base()), 'rw' if coupee else 'ro'), uri=True, timeout=30)
    try:
        integre(con)
        deja = citations(con, neuf)
        if deja and not P.get('retour'):
            raise Arret('la base contient déjà des chemins « %s » : %s' % (neuf, deja))
        ici = point.rsplit('/', 1)[1]
        seuls = verifier_moves(moves, point, con, ancien if citations(con, ancien) else ici, P.get('retour')) if moves else []
        comptes = somme(releve(con, ancien)[0], releve(con, neuf)[0])
        b = {'liens': liens(con, ancien), 'point': point, 'peripherique': dev, 'systeme': fs, 'occupe_par': E.occupants(point), 'comptes': comptes, 'colonnes': citations(con, ancien), 'compagnons_non_cites': seuls}
    finally:
        con.close()
    T = textes(ancien, neuf, vid, P.get('retour'))
    b['fichiers'] = sorted(f[len(RACINE):] for f in T)
    b['autres_fichiers_non_modifies'] = ailleurs(ancien, set(T) | {base()})
    if os.statvfs(RACINE + '/storage').f_bavail * os.statvfs(RACINE + '/storage').f_frsize < 4 * os.path.getsize(base()) + (50 << 20 if not RACINE else 0):
        raise Arret('pas assez de place sur /storage pour les copies')
    return point, vid, b


def deplacer(point, moves, J, reprise=False):
    """Renommages sur le même volume, notés avant d'être faits ; ne remplace jamais un fichier."""
    for a, b in moves:
        x, y = point + '/' + a, point + '/' + b
        if reprise and not os.path.lexists(x) and os.path.lexists(y):
            continue
        os.makedirs(os.path.dirname(y), exist_ok=True)
        if os.path.lexists(y):
            raise Arret('cible apparue entre-temps : ' + b)
        J['deplaces'].append([a, b])
        noter(J)
        os.rename(x, y)
    for a, _ in moves:                                 # dossiers de départ devenus vides
        d = os.path.dirname(a)
        while d:
            try:
                os.rmdir(point + '/' + d)
            except OSError:
                break
            d = os.path.dirname(d)


def replacer(point, faits):
    """Défait les renommages notés (le dernier peut ne pas avoir eu lieu)."""
    inverse = [[b, a] for a, b in reversed(faits) if os.path.lexists(point + '/' + b) and not os.path.lexists(point + '/' + a)]
    deplacer(point, inverse, {'deplaces': [], 'muet': True})
    return inverse


def noter(J, **k):
    J.update(k)
    if not J.get('muet'):
        json_ecrire(ICI + '/journal.json', J)


def etiqueter(point, vid, nom):
    """-> dossier de montage après renommage ; Arret si le disque n'a pas pris ce nom."""
    if point == MEDIA + '/' + nom:
        return point
    etat, p, phrase = E.renommer(point, vid, nom)
    dire('étiquette : %s, %s' % (etat, phrase))
    if etat != 'ok':
        e = Arret(phrase)
        e.perdu = etat == 'a-la-main'
        raise e
    return p


def copier(J):
    """Copies avant toute écriture : base (par l'API de SQLite), fichiers de réglages."""
    os.makedirs(ICI + '/avant', exist_ok=True)
    src, dst = sqlite3.connect(base(), timeout=30), sqlite3.connect(ICI + '/avant/MyVideos131.db')
    with dst:
        src.backup(dst)
    integre(dst)
    src.close(), dst.close()
    L = {'MyVideos131.db': base()}
    for f in (PROFIL + '/sources.xml', UD + '/sources.xml', PROFIL + '/favourites.xml', UD + '/favourites.xml', CFG + '/disques.json', CFG + '/disques.json.bak', CFG + '/etat.json'):
        if os.path.isfile(f):
            n = f[len(RACINE) + 1:].replace('/', '%')
            shutil.copy2(f, ICI + '/avant/' + n)
            L[n] = f
    J['copies'] = {n: {'fichier': f[len(RACINE):], 'sha256': hashlib.sha256(open(ICI + '/avant/' + n, 'rb').read()).hexdigest()} for n, f in L.items()}
    noter(J, etape='copies')
    os.sync()


def remettre_copies(J, seulement=None):
    for n, c in J['copies'].items():                   # toutes contrôlées avant d'en remettre une
        if hashlib.sha256(open(ICI + '/avant/' + n, 'rb').read()).hexdigest() != c['sha256']:
            raise Arret('copie abîmée : ' + n)
    marquer(J.get('marque') or {'uuid': J['uuid'], 'ancien': J['ancien'], 'neuf': J['neuf'], 'dossier': ICI[len(RACINE):]})
    for n, c in J['copies'].items():
        f, src = RACINE + c['fichier'], ICI + '/avant/' + n
        if seulement is not None and f not in seulement:
            continue
        b = open(src, 'rb').read()
        if n == 'MyVideos131.db':
            for x in ('-journal', '-wal', '-shm'):
                if os.path.exists(f + x):
                    os.remove(f + x)
        deposer(f, b)


def operation(P):
    """Renommage, ou son inverse (P['retour'])."""
    ancien, neuf, moves = P['ancien'], P['neuf'], P.get('moves') or []
    kodi_libre()
    point, vid, b = controles(P, moves)
    J = {'version': 1, 'ancien': ancien, 'neuf': neuf, 'uuid': vid, 'moves': moves, 'deplaces': [], 'etape': 'debut', 'avant': b['comptes'], 'liens': b['liens'], 'fini': False}
    J['marque'] = marque_lue()                         # retour d'une opération coupée : la marque reste la sienne
    noter(J)
    depart, erreur, bilan, poses = point, None, None, {}
    try:
        arreter()
        noter(J, etape='arrete')
        copier(J)
        dire('copies faites dans ' + ICI[len(RACINE):] + '/avant')
        rep = ICI + '/repetition.db'
        shutil.copyfile(ICI + '/avant/MyVideos131.db', rep)
        try:
            travail_base(rep, ancien, neuf, moves, point, P.get('liens'))
        finally:
            os.path.exists(rep) and os.remove(rep)
        poses = textes(ancien, neuf, vid, P.get('retour'))
        dire('répétition sur une copie de la base : bonne')
        noter(J, etape='etiquette')
        marquer(J['marque'] or {'uuid': vid, 'ancien': ancien, 'neuf': neuf, 'dossier': P.get('dossier_copie') or ICI[len(RACINE):]})
        point = etiqueter(point, vid, neuf)
        if moves:
            noter(J, etape='rangement')
            deplacer(point, moves, J, P.get('retour'))
            dire('%d fichier(s) rangé(s)' % len(moves))
        noter(J, etape='base')
        bilan = travail_base(base(), ancien, neuf, moves, point, P.get('liens'))
        noter(J, etape='fichiers')
        for f, c in poses.items():
            deposer(f, c)
        reste = textes(ancien, neuf, vid, P.get('retour'))
        if reste:
            raise Arret('fichiers non conformes après écriture : ' + ', '.join(reste))
        marquer(None)
        noter(J, etape='fait', apres=bilan['apres'])
    except BaseException as e:
        erreur = str(e) or type(e).__name__
        dire('ÉCHEC : ' + erreur)
        try:
            defaire(J, depart, point, vid, poses, getattr(e, 'perdu', False))
        except BaseException as e2:
            erreur += ' ; remise en place INCOMPLÈTE (%s) : ne pas rebrancher ni relancer, voir %s' % (e2, ICI[len(RACINE):])
    relance = redemarrer()
    noter(J, fini=True, erreur=erreur)
    return {'ok': not erreur, 'erreur': erreur, 'relance': relance, 'avant': b['comptes'], 'apres': bilan and bilan['apres'], 'colonnes': bilan and bilan['colonnes'], 'fichiers': sorted(f[len(RACINE):] for f in poses),
            'deplaces': len(J['deplaces']) if not erreur else 0, 'sauvegarde': ICI[len(RACINE):], 'autres_fichiers_non_modifies': b['autres_fichiers_non_modifies']}


def defaire(J, depart, point, vid, poses, perdu):
    if J['etape'] in ('base', 'fichiers'):             # base : la transaction est déjà annulée, ou validée ; dans les deux cas la copie fait foi (Kodi est resté arrêté)
        remettre_copies(J, set(poses) | {base()})
        dire('base et fichiers remis')
    if J['etape'] in ('etiquette', 'rangement', 'base', 'fichiers') and not perdu:
        point = ou_est(vid)
        if J['deplaces']:
            replacer(point, J['deplaces'])
            dire('rangement défait')
        etiqueter(point, vid, depart.rsplit('/', 1)[1])
    marquer(J['marque'])
    noter(J, etape='defait')


def dossier_copie(P):
    d = P['dossier_copie']
    return d if d.startswith(RACINE) else RACINE + d


def copie_exacte(P):
    """Retour de secours : base et fichiers tels qu'à la copie (ce qui a été vu depuis est perdu), puis rangement et étiquette d'avant."""
    kodi_libre()
    J = json.load(open(dossier_copie(P) + '/journal.json', encoding='utf-8'))
    global ICI
    ici, ICI = ICI, dossier_copie(P)
    try:
        point = ou_est(J['uuid'])
        arreter()
        try:
            remettre_copies(J)
            con = sqlite3.connect(base())
            integre(con)
            con.close()
            if J['deplaces']:
                replacer(point, J['deplaces'])
            etiqueter(point, J['uuid'], J['ancien'])
            marquer(None)
            noter(J, etape='defait')
        finally:
            relance = redemarrer()
    finally:
        ICI = ici
    return {'ok': True, 'relance': relance}


def inverse(P):
    """Paramètres du retour d'une opération : même travail à l'envers sur la base ACTUELLE, donc sans perdre ce qui a été vu depuis."""
    J = json.load(open(dossier_copie(P) + '/journal.json', encoding='utf-8'))
    if J['etape'] in ('debut', 'arrete', 'copies', 'defait'):
        raise Arret('cette opération n\'a rien changé, ou est déjà défaite (étape « %s »)' % J['etape'])
    point = ou_est(J['uuid'])
    faits = [[b, a] for a, b in reversed(J['deplaces']) if os.path.lexists(point + '/' + b) or os.path.lexists(point + '/' + a)]
    return {'dossier_copie': P['dossier_copie'], 'ancien': J['neuf'], 'neuf': J['ancien'], 'uuid': J['uuid'], 'moves': faits, 'liens': J.get('liens'), 'retour': True}


def verifier(P):
    ancien, neuf = P['ancien'], P['neuf']
    ecarts = [protection()] if protection() else []
    if marque_lue():
        ecarts.append('opération interrompue : --retour (%s)' % marque_lue().get('dossier'))
    con = sqlite3.connect('file:%s?mode=ro' % urllib.parse.quote(base()), uri=True, timeout=30)
    try:
        integre(con)
        if citations(con, ancien):
            ecarts.append('la base cite encore « %s » : %s' % (ancien, citations(con, ancien)))
        comptes = releve(con, neuf)[0]
    finally:
        con.close()
    d = json.load(open(CFG + '/disques.json', encoding='utf-8'))
    vid = next((k for k, v in d['volumes'].items() if v.get('label') == neuf), '')
    if not vid:
        ecarts.append('registre : aucun disque « %s »' % neuf)
    else:
        try:
            p = ou_est(vid)
            if p != MEDIA + '/' + neuf:
                ecarts.append('monté sous ' + p)
        except Arret as e:
            ecarts.append(str(e))
        if textes(ancien, neuf, vid, False):
            ecarts.append('fichiers qui citent encore l\'ancien nom : ' + ', '.join(textes(ancien, neuf, vid, False)))
    for s in ('kodi', 'usb-bibliotheque'):
        if systemctl('is-active', '--quiet', s) != 0:
            ecarts.append('service arrêté : ' + s)
    return {'ok': not ecarts, 'ecarts': ecarts, 'comptes': comptes}


def main(mode):
    P = json.load(sys.stdin)
    try:
        if mode == 'simuler':
            return dict(controles(P, P.get('moves') or [])[2], ok=True)
        if mode == 'verifier':
            return verifier(P)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, lambda *a: sys.exit('arrêt demandé'))
        if mode == 'copie':
            return copie_exacte(P)
        if mode == 'retour' and protection():
            dire('ATTENTION : ' + protection() + '. Le retour continue ; en cas de coupure pendant ce retour, le relancer avant de rebrancher le disque.')
        return operation(inverse(P) if mode == 'retour' else P)
    except (Arret, OSError, sqlite3.Error, ValueError, KeyError) as e:
        return {'ok': False, 'erreur': '%s' % e if isinstance(e, Arret) else '%s : %s' % (type(e).__name__, e)}


if __name__ == '__main__':
    if sys.argv[1:] not in (['simuler'], ['appliquer'], ['retour'], ['copie'], ['verifier']):
        sys.exit(__doc__)
    r = main(sys.argv[1])
    if sys.argv[1] in ('appliquer', 'retour', 'copie'):
        json_ecrire(ICI + '/bilan.json', r)
    try:
        print('BILAN ' + json.dumps(r, ensure_ascii=False), flush=True)
    except OSError:
        pass
    sys.exit(0 if r['ok'] else 1)
