#!/usr/bin/python3
"""hdmi-garde.py : garde « écran noir à l'allumage de la TV » côté box (CoreELEC AM6B+). Posé par scripts/box-hdmi-garde.sh (22/12/2026).
Attente légère : lit hpd_state toutes les 2 s (un petit fichier sysfs, coût nul).
Front montant 0 -> 1 de hpd_state, puis 20 s de CALME (aucun nouveau changement ; TV qui se rétracte = abandon), puis :
  - Kodi ne répond pas OU une lecture est en cours (pause comprise) : AUCUNE action (journal) ;
  - sinon échantillon de fb0 (32 lignes réparties sur la page visible, canaux RGB ; verrou /tmp/fb0.lock, voir fb_noir) : s'il est noir -> /usr/bin/hdmi-phy-cycle, nouvel échantillon 8 s plus tard ;
    encore noir, toujours aucune lecture et aucune fenêtre ouverte (fiabilite-20261228) -> kodi-send ReloadSkin, dernier échantillon 8 s plus tard.
p3i T5/T5a (26/12/2026) : si Kodi présente l'interface par tampons AFBC (descripteur « osd-afbc-scanout »), fb0 ne montre plus l'écran : AUCUNE action.
  /usr/bin/hdmi-phy-cycle absent (hors avdvplus) : mêmes écritures dans le sysfs phy. Sous avdvplus R10, rien ne change.
Jamais : redémarrage de Kodi, CEC, écriture hors journal, lecture lancée. Au plus une intervention par 5 min.
Journal court : /storage/.kodi/temp/hdmi-garde.log (tronqué à ~64 Ko). Neutralisation : touch /storage/.config/hdmi-garde.off
Limite connue (audits-20261227, MATRICE n°101) : la garde NE VOIT PAS le KODI-VERROU de la station (fichier /srv/media-stack/KODI-VERROU,
  sur la station et non sur la box) : seule une lecture en cours (ou Kodi muet) la retient. Pendant une opération de la station qui arrête
  ou recharge Kodi (kodi-trident, installer-box, af3-patchs, demandes-kodi…), un rallumage de la TV peut donc déclencher le cycle PHY ou le
  ReloadSkin ; si l'opération est longue, poser l'interrupteur ci-dessus (hdmi-garde.off) pendant l'opération et le retirer après.
Identifiants JSON-RPC lus à la volée dans guisettings.xml de Kodi (rien de recopié). Variables d'essai : HG_* ; --essai : tests autonomes."""
import base64, fcntl, json, os, subprocess, sys, time, urllib.request
import xml.etree.ElementTree as ET

HPD = os.environ.get('HG_HPD', '/sys/class/amhdmitx/amhdmitx0/hpd_state')
FB = os.environ.get('HG_FB', '/sys/class/graphics/fb0')
FBDEV = os.environ.get('HG_FBDEV', '/dev/fb0')
LOCK = os.environ.get('HG_LOCK', '/tmp/fb0.lock')     # même verrou que la station (flock -n /tmp/fb0.lock) : un seul lecteur de fb0 à la fois (incident du 22/12)
LIGNES = int(os.environ.get('HG_LIGNES', '32'))       # nombre de lignes échantillonnées (et non 16 Mo)
OCCUPE = 'occupe'
NON_FIABLE = 'non-fiable'
PROC = os.environ.get('HG_PROC', '/proc')
AFBC = os.environ.get('HG_AFBC', '/sys/module/fb/parameters/afbc_scanout_queued_flips')   # présent = noyau capable d'AFBC (p3i T5 et suivants)
PHYSYS = os.environ.get('HG_PHYSYS', '/sys/class/amhdmitx/amhdmitx0/phy')
LOG = os.environ.get('HG_LOG', '/storage/.kodi/temp/hdmi-garde.log')
OFF = os.environ.get('HG_OFF', '/storage/.config/hdmi-garde.off')
GUI = '/storage/.kodi/userdata/guisettings.xml'
PAS = float(os.environ.get('HG_PAS', '2'))
CALME = float(os.environ.get('HG_CALME', '20'))
APRES = float(os.environ.get('HG_APRES', '8'))
COOL = float(os.environ.get('HG_COOL', '300'))
PHY = os.environ.get('HG_PHYCYCLE', '/usr/bin/hdmi-phy-cycle')
KSEND = os.environ.get('HG_KODISEND', '/usr/bin/kodi-send')


def log(*a):
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 65536:
            t = open(LOG, 'rb').read()[-16384:]
            t = t[t.find(b'\n') + 1:]
            open(LOG, 'wb').write(t)
        open(LOG, 'a').write(time.strftime('%F %T ') + ' '.join(str(x) for x in a) + '\n')
    except Exception:
        pass


def hpd():
    try:
        return open(HPD).read().strip()
    except Exception:
        return '?'


def rpc(methode, params=None):
    """« result » de Kodi, ou None (muet, erreur)."""
    try:
        r = ET.parse(GUI).getroot()
        def v(i):
            e = r.find(".//setting[@id='%s']" % i)
            return (e.text or '') if e is not None else ''
        port = v('services.webserverport') or '8080'
        user, pw = v('services.webserverusername') or 'kodi', v('services.webserverpassword')
        b = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
        h = {"Content-Type": "application/json"}
        if v('services.webserverauthentication') != 'false':
            h["Authorization"] = "Basic " + base64.b64encode((user + ':' + pw).encode()).decode()
        return json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%s/jsonrpc" % port, b, h), timeout=6))["result"]
    except Exception:
        return None


def lecture_en_cours():
    """True / False ; None si Kodi ne répond pas (dans le doute : pas d'action)."""
    r = rpc("Player.GetActivePlayers")
    return bool(r) if isinstance(r, list) else None


def fenetre_ouverte():
    """True si une boîte modale ou une fenêtre de script (Python, 13000 à 13099) est ouverte, False sinon, None si Kodi ne répond pas.
    fiabilite-20261228 : recharger le skin pendant qu'un script tient une fenêtre peut faire planter Kodi. Même règle que scripts/kodi-ecran-repos.py,
    sans son exception pour un économiseur en Python : sous cet économiseur, l'écran n'est pas en panne, il n'y a rien à recharger."""
    noms = ["System.HasActiveModalDialog", "System.HasVisibleModalDialog"] + ["Window.IsActive(%d)" % i for i in range(13000, 13100)]
    r = rpc("XBMC.GetInfoBooleans", {"booleans": noms})
    if not isinstance(r, dict) or any(not isinstance(r.get(n), bool) for n in noms):
        return None
    return any(r[n] for n in noms)


def session_afbc():
    """True si Kodi tient une session AFBC : fb0 garde alors une vieille image linéaire. Kodi illisible : True sur un noyau AFBC, False sinon (R10)."""
    try:
        for p in os.listdir(PROC):
            if not p.isdigit():
                continue
            try:
                if open('%s/%s/comm' % (PROC, p)).read().strip() != 'kodi.bin':
                    continue
            except OSError:
                continue            # processus terminé entre-temps
            for f in os.listdir('%s/%s/fd' % (PROC, p)):
                try:
                    if 'osd-afbc-scanout' in os.readlink('%s/%s/fd/%s' % (PROC, p, f)):
                        return True
                except OSError:
                    pass            # descripteur fermé entre-temps
        return False
    except OSError:
        return os.path.exists(AFBC)


def cycle_phy():
    if os.path.exists(PHY):
        subprocess.run([PHY], timeout=30); return
    try:
        try:
            open(PHYSYS, 'r+').write('0\n'); time.sleep(1)
        finally:
            open(PHYSYS, 'r+').write('1\n')
        time.sleep(4)
    except OSError as e:
        log('cycle PHY impossible :', e)


def fb_noir():
    """NON_FIABLE si l'interface passe par AFBC (contrôlé avant ET après la lecture), sinon le résultat de fb_noir_lineaire."""
    if session_afbc():
        return NON_FIABLE
    n = fb_noir_lineaire()
    return NON_FIABLE if session_afbc() else n


def fb_noir_lineaire():
    """True si l'échantillon de la page visible de fb0 est entièrement noir (RGB), False sinon, None si illisible, OCCUPE si un autre lecteur tient
    le verrou (cycle sauté, jamais d'attente). Échantillon : LIGNES lignes réparties de haut en bas de la page visible (une lecture de stride octets
    chacune, quelques dizaines de Ko au lieu de 16 Mo : la course du pilote osd est proportionnelle au nombre de vmap)."""
    lk = None
    try:
        lk = open(LOCK, 'a')
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return OCCUPE
        larg, haut = [int(x) for x in open(FB + '/virtual_size').read().strip().split(',')]
        stride = int(open(FB + '/stride').read().strip())
        try:
            yoff = int(open(FB + '/pan').read().strip().split(',')[1])
        except Exception:
            yoff = 0
        page = haut // 2 if haut >= 2160 else haut   # double tampon vertical : 2160 = 2 x 1080
        n = max(1, min(LIGNES, page))
        lignes = sorted(set(int(i * (page - 1) / max(1, n - 1)) for i in range(n)))
        d = b''
        with open(FBDEV, 'rb') as f:
            for y in lignes:
                f.seek((yoff + y) * stride)
                d += f.read(stride)
        if len(d) < stride:
            return None
        # BGRA : on ignore l'alpha ; échantillon d'un octet sur 4 par canal
        return not (d[0::4].strip(b'\0') or d[1::4].strip(b'\0') or d[2::4].strip(b'\0'))
    except Exception:
        return None
    finally:
        if lk is not None:
            lk.close()      # libère le verrou


def traiter(etat):
    """Après front montant et calme. Retourne le texte de décision."""
    lec = lecture_en_cours()
    if lec is None:
        return 'Kodi ne répond pas : aucune action'
    if lec:
        return 'lecture en cours : aucune action'
    n = fb_noir()
    if n == OCCUPE:
        return 'fb0 en cours de lecture par un autre outil (verrou) : cycle sauté'
    if n == NON_FIABLE:
        return 'interface AFBC, fb0 non fiable : aucune action'
    if n is None:
        return 'fb0 illisible : aucune action'
    if not n:
        return 'écran non noir : rien à faire'
    if time.time() - etat.get('derniere', 0) < COOL:
        return 'noir mais dernière intervention < %d s : rien' % COOL
    etat['derniere'] = time.time()
    log('fb0 noir, aucune lecture : hdmi-phy-cycle')
    cycle_phy()
    time.sleep(APRES)
    if lecture_en_cours() is not False:
        return 'après cycle PHY : lecture ou Kodi muet, stop'
    n = fb_noir()
    if n == OCCUPE:
        return 'après cycle PHY : fb0 verrouillé, contrôle sauté'
    if n == NON_FIABLE:
        return 'après cycle PHY : fb0 non fiable (AFBC), stop'
    if n is False:
        return 'résolu par hdmi-phy-cycle'
    if fenetre_ouverte() is not False:
        return 'toujours noir, mais fenêtre ouverte (ou Kodi muet) : skin NON rechargé'
    log('toujours noir : ReloadSkin')
    subprocess.run([KSEND, '--action=ReloadSkin'], timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(APRES)
    n = fb_noir()
    if n == OCCUPE:
        return 'après ReloadSkin : fb0 verrouillé, contrôle sauté'
    if n == NON_FIABLE:
        return 'après ReloadSkin : fb0 non fiable (AFBC), stop'
    return 'résolu par ReloadSkin' if n is False else 'TOUJOURS NOIR après PHY + ReloadSkin (le chien de garde de la station prend le relais)'


def boucle():
    log('démarrage (hpd=%s)' % hpd())
    prec = hpd(); etat = {}
    while True:
        time.sleep(PAS)
        if os.path.exists(OFF):
            prec = hpd(); continue
        cur = hpd()
        if prec != '1' and cur == '1':
            log('front montant hpd_state, attente de calme %ds' % CALME)
            t0 = time.time(); stable = True
            while time.time() - t0 < CALME:
                time.sleep(PAS)
                if hpd() != '1':
                    stable = False; break
                # tout changement intermédiaire (plugout/plugin rapide) est invisible à 2 s : on revérifie à la fin
            if stable and hpd() == '1':
                log(traiter(etat))
            else:
                log('TV de nouveau absente pendant le calme : abandon')
            cur = hpd()
        prec = cur


def essai():
    import tempfile
    d = tempfile.mkdtemp()
    os.environ['HG_LOG'] = LOG_ = d + '/l.log'
    globals()['LOG'] = LOG_
    fbd = d + '/fb'; os.mkdir(fbd)
    open(fbd + '/virtual_size', 'w').write('4,4'); open(fbd + '/stride', 'w').write('16'); open(fbd + '/pan', 'w').write('0,0')
    globals()['FB'] = fbd; globals()['FBDEV'] = d + '/dev'; globals()['LOCK'] = d + '/fb0.lock'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 16)
    assert fb_noir() is True, 'noir avec alpha 255 doit rester noir'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 15 + bytes([0, 0, 9, 255]))
    assert fb_noir() is False, 'un pixel rouge = image'
    # échantillon réparti : un pixel non noir sur la dernière ligne est vu, et seules LIGNES lignes sont lues
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 12 + bytes([0, 0, 0, 255]) * 3 + bytes([7, 0, 0, 255]))
    assert fb_noir() is False, 'pixel bleu sur la dernière ligne'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 16)
    # verrou pris par un autre lecteur : cycle sauté, aucune attente, aucune lecture
    import fcntl as _f
    autre = open(globals()['LOCK'], 'a'); _f.flock(autre, _f.LOCK_EX | _f.LOCK_NB)
    t0 = time.time(); assert fb_noir() == OCCUPE and time.time() - t0 < 1, 'verrou occupé = saut'
    globals()['lecture_en_cours'] = lambda: False
    assert 'verrou' in traiter({}), 'traiter doit sauter le cycle'
    autre.close()
    assert fb_noir() is True, 'verrou libéré = lecture à nouveau possible'
    open(d + '/dev', 'wb').write(bytes([0, 0, 0, 255]) * 15 + bytes([0, 0, 9, 255]))
    globals()['lecture_en_cours'] = lambda: True
    assert 'lecture' in traiter({})
    globals()['lecture_en_cours'] = lambda: None
    assert 'ne répond pas' in traiter({})
    globals()['lecture_en_cours'] = lambda: False
    assert 'non noir' in traiter({})
    open(d + '/dev', 'wb').write(bytes(64))
    open(d + '/phy', 'w').write('#!/bin/sh\necho phy >> %s/actions\n' % d); os.chmod(d + '/phy', 0o755)
    open(d + '/ks', 'w').write('#!/bin/sh\necho "ks $@" >> %s/actions\n' % d); os.chmod(d + '/ks', 0o755)
    globals()['PHY'] = d + '/phy'; globals()['KSEND'] = d + '/ks'; globals()['APRES'] = 0
    # fenêtre ouverte ou Kodi muet : cycle PHY fait, mais jamais de ReloadSkin (vraie fenetre_ouverte, faux rpc)
    faux = {}
    globals()['rpc'] = lambda m, p=None: ({n: n in faux['vus'] for n in p['booleans']} if faux['vus'] is not None else None)
    for vus in (['System.HasActiveModalDialog'], ['Window.IsActive(13007)'], None):
        faux['vus'] = vus; r = traiter({})
        assert 'NON rechargé' in r and open(d + '/actions').read() == 'phy\n', (vus, r)
        os.remove(d + '/actions')
    faux['vus'] = []
    e = {}
    r = traiter(e)
    assert 'TOUJOURS NOIR' in r, r
    assert open(d + '/actions').read().split('\n')[:2] == ['phy', 'ks --action=ReloadSkin']
    assert 'dernière intervention' in traiter(e)
    # p3i : outil PHY absent -> mêmes écritures dans le sysfs ; session AFBC -> aucune action même si fb0 est noir
    globals()['PHY'] = d + '/absent'; globals()['PHYSYS'] = d + '/physys'; open(d + '/physys', 'w').write('?\n')
    vraie_pause, time.sleep = time.sleep, lambda s: None
    try:
        cycle_phy()
    finally:
        time.sleep = vraie_pause
    assert open(d + '/physys').read() == '1\n', 'le PHY doit finir à 1'
    globals()['PROC'] = d + '/proc'; globals()['AFBC'] = d + '/afbc'
    assert session_afbc() is False, 'R10 : /proc illisible = comportement inchangé'
    open(d + '/afbc', 'w').write('Y'); assert session_afbc() is True, 'noyau AFBC et /proc illisible = non fiable'
    os.makedirs(d + '/proc/42/fd'); open(d + '/proc/42/comm', 'w').write('kodi.bin\n')
    os.symlink('/dev/fb0', d + '/proc/42/fd/3'); assert fb_noir() is True, 'noyau AFBC sans session = fb0 linéaire, mesure valable'
    os.symlink('anon_inode:osd-afbc-scanout', d + '/proc/42/fd/4'); avant = open(d + '/actions').read()
    assert fb_noir() == NON_FIABLE and 'non fiable' in traiter({}) and open(d + '/actions').read() == avant, 'AFBC = aucune action'
    print('essai : OK (AFBC = aucune action, cycle PHY de secours, alpha ignoré, échantillon réparti, verrou fb0 occupé = cycle sauté, lecture/Kodi muet = aucune action, fenêtre ouverte = pas de ReloadSkin, escalade PHY puis ReloadSkin, délai de garde)')


if __name__ == '__main__':
    if '--essai' in sys.argv:
        essai()
    else:
        boucle()
