#!/usr/bin/python3 -IS
"""Faux udevil / umount / udevadm / systemctl / sync, et passe-plat des vrais outils d'étiquette, pour disques-noms-test.py.
Le premier argument de l'interpréteur est remplacé par l'essai : R = dossier de la fausse box, V = {outil: vrai chemin}. Pannes : fichiers de R/pannes."""
import json, os, subprocess, sys, time
R, V = "@R@", {"@V@": ""}
P = json.load(open(R + '/chemins.json'))
nom, a = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(R + '/cmds', 'a') as f:
    f.write(' '.join([nom] + a).replace(R, '') + '\n')
M = json.load(open(R + '/monde.json'))


def panne(p, une=False):
    f = R + '/pannes/' + p
    if os.path.exists(f):
        if une:
            os.remove(f)
        return True
    return False


def garder():
    json.dump(M, open(R + '/monde.json.n', 'w')); os.replace(R + '/monde.json.n', R + '/monde.json')
    with open(P['mountinfo'] + '.n', 'w') as f:
        f.write('20 1 179:1 / /flash ro - vfat %smmcblk0p1 ro\n21 1 179:2 / /storage rw - ext4 %smmcblk0p2 rw\n' % (P['dev'], P['dev']))
        for i, (d, m) in enumerate(M.items()):
            if m['point']:
                f.write('%d 21 8:%d / %s rw - fuseblk %s %s\n' % (m['id'], i, m['point'].replace(' ', '\\040'), d, m.get('options', 'rw')))
    os.replace(P['mountinfo'] + '.n', P['mountinfo'])


def demonter(d):
    m = M[d]
    if panne('umount') or not m['point']:
        return 1
    os.rename(m['point'], m['hors']); m['point'] = ''; garder()
    return 0


def monter(d):
    m = M[d]
    if panne('mount') or panne('mount-1', True) or m['point'] or not os.path.exists(d):
        return 1
    n = b = m['udev'][:20] or os.path.basename(d) + '-usb-FAUX_0001'
    i = 2
    while os.path.exists(P['media'] + '/' + n):
        n = b + P['suffixe'] % i; i += 1
    m['id'] = max([40] + [x.get('id', 0) for x in M.values()]) + 1
    m['point'] = P['media'] + '/' + n; os.rename(m['hors'], m['point']); garder()
    return 0


def services(verbe, s):
    e = json.load(open(R + '/services.json'))
    if verbe == 'is-active':
        return 0 if e.get(s) else 3
    if panne(verbe + '-' + s):
        return 1
    e[s] = verbe == 'start'; json.dump(e, open(R + '/services.json', 'w'))
    if s == 'kodi':
        k = R + '/proc/500'
        if verbe == 'start':
            os.makedirs(k, exist_ok=True); open(k + '/comm', 'w').write('kodi.bin\n')
        elif not panne('kodi-tetu') and os.path.exists(k + '/comm'):
            os.remove(k + '/comm')
    return 0


def main():
    if nom == 'init':
        garder(); return 0
    if nom == 'udevil':
        return demonter(a[1]) if a[0] == '--umount' else monter(a[1])
    if nom == 'umount':
        return next((demonter(d) for d in M if M[d]['point'] == a[-1]), 1)
    if nom == 'udevadm':
        if a[0] == 'trigger' and not panne('perime'):
            for d in M:
                if os.path.exists(d):
                    M[d]['udev'] = subprocess.run(['blkid', '-p', '-o', 'value', '-s', 'LABEL', d], capture_output=True, text=True).stdout.rstrip('\n')
            garder()
        return 0
    if nom == 'sync':
        return 1 if panne('sync') else 0
    if nom == 'systemctl':
        s = [x for x in a[1:] if x != '--quiet'][0]
        if s.startswith('udevil-mount@'):              # redémarrer l'unité : démonte, puis monte ; les échecs sont ignorés (« - » dans l'unité)
            d = next(x for x in M if s == 'udevil-mount@%s.service' % x.replace('-', '\\x2d').replace('/', '-'))
            demonter(d); monter(d)
            return 0
        return services(a[0], s)
    ecrit = len(a) > 1
    if ecrit and panne('ecrire', True):
        return 1
    if ecrit and panne('muet', True):
        return 0
    if ecrit and panne('lent'):
        time.sleep(2)
    r = subprocess.run([V[nom]] + a).returncode
    if ecrit and nom == 'ntfslabel' and panne('serie', True):
        subprocess.run([V[nom], '--new-serial=00000000DEADBEEF', a[0]], capture_output=True)
    return r


sys.exit(main())
