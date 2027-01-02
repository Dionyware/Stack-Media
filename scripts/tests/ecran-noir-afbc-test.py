#!/usr/bin/env python3
"""ecran-noir-afbc-test.py : gardes « écran noir » sous avdvplus R10 et p3i T5a, sur données factices (aucun accès à la box, faux ssh).
kodi-capture-fb.sh est exécuté en entier dans une pile jetable : R10 noir/image/TV éteinte, p3i avec et sans session AFBC, session ouverte pendant la lecture, sonde muette."""
import os, shutil, subprocess, sys, tempfile
ICI = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SSH = r'''#!/usr/bin/env python3
import os, sys
c = sys.argv[-1]; D = os.environ['FAUX']; lit = lambda n: open(D + '/' + n).read()
open(D + '/appels', 'a').write(c.replace('\n', ' ; ') + '\n')
if '-O' in sys.argv: sys.exit(0)
if c == 'hostname': print('CoreELEC')
elif '/dev/fb0' in c: sys.stdout.buffer.write(open(D + '/fb', 'rb').read())
elif 'virtual_size' in c: print(lit('geo'))
elif 'os-release' in c: print(lit('osr') + lit('sonde1'))
elif 'SONDE_AFBC' in c: print(lit('sonde2'))
else: sys.exit('commande inattendue : ' + c)
'''
R10 = 'NAME="CoreELEC"\nID="coreelec"\nVERSION="21.3-Omega_avdvplus_R10_20260905215525"\n'
P3I = 'NAME="CoreELEC"\nID="coreelec"\nVERSION="21.3-Omega_p3i_T5a_20261226"\n'
OK = 'SONDE_AFBC=ok\n'; NOYAU = 'AFBC_NOYAU=1\n' + OK; SESSION = 'AFBC_NOYAU=1\nAFBC_SESSION=1\n' + OK
echecs = 0


def capture(osr, s1, s2, pixel, hpd='1', geo=(64, 64)):
    d = tempfile.mkdtemp(prefix='afbc-')
    try:
        for r in ('scripts', 'secrets', 'bin', 'config', 'dest'): os.mkdir(d + '/' + r)
        t = open(ICI + '/scripts/kodi-capture-fb.sh').read(); assert t.count('PILE=/srv/media-stack\n') == 1
        t = t.replace('PILE=/srv/media-stack\n', 'PILE=%s\n' % d).replace('/run/lock/kodi-fb0.lock', d + '/verrou')
        open(d + '/scripts/c.sh', 'w').write(t); shutil.copy(ICI + '/scripts/kodi-fb-outils.py', d + '/scripts/')
        open(d + '/secrets/media.env', 'w').write('COREELEC_HOST=192.0.2.1\nCOREELEC_PASSWORD=factice\n')
        open(d + '/bin/ssh', 'w').write(SSH); open(d + '/bin/sshpass', 'w').write('#!/bin/sh\nshift 2\nexec "$@"\n')
        for b in ('ssh', 'sshpass'): os.chmod(d + '/bin/' + b, 0o755)
        l, h = geo
        for n, v in (('osr', osr), ('sonde1', s1), ('sonde2', s2), ('geo', '%d,%d 32 %d 0,0 %s' % (l, h, l * 4, hpd))): open(d + '/' + n, 'w').write(v)
        open(d + '/fb', 'wb').write(bytes(pixel) * (l * h))
        r = subprocess.run(['bash', d + '/scripts/c.sh', '--capturer', 'x'], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, PATH=d + '/bin:' + os.environ['PATH'], FAUX=d, KODI_CAPTURE_DEST=d + '/dest'))
        return r.returncode, r.stdout + r.stderr, open(d + '/appels').read()
    finally:
        shutil.rmtree(d)


def verif(nom, cond, detail=''):
    global echecs
    print(('ok   ' if cond else 'ECHEC'), nom, '' if cond else detail); echecs += not cond


NOIR, ROUGE = (0, 0, 0, 255), (0, 0, 255, 255)
c, o, a = capture(R10, OK, '', NOIR);          verif('R10 noir : code 4', c == 4, o)
verif('R10 : aucun appel SSH de plus (hostname, os-release, géométrie, fb0)', len([x for x in a.splitlines() if x != 'root@192.0.2.1']) == 4, a)
c, o, a = capture(R10, OK, '', ROUGE);         verif('R10 image : code 0', c == 0 and 'noyau AFBC' not in o, o)
c, o, a = capture(R10, OK, '', NOIR, hpd='0'); verif('R10 TV éteinte : hpd_state=0 signalé', 'hpd_state=0' in o and c == 4, o)
c, o, a = capture(P3I, SESSION, SESSION, NOIR); verif('T5a session AFBC, fb0 noir : code 5', c == 5 and 'non fiable' in o, o)
verif('T5a session AFBC : /dev/fb0 jamais lu', '/dev/fb0' not in a, a)
c, o, a = capture(P3I, SESSION, SESSION, ROUGE); verif('T5a session AFBC, fb0 périmé non noir : code 5', c == 5, o)
c, o, a = capture(P3I, NOYAU, NOYAU, NOIR);    verif('T5a sans session (linéaire) noir : code 4', c == 4, o)
c, o, a = capture(P3I, NOYAU, SESSION, NOIR);  verif('T5a session ouverte pendant la lecture : code 5', c == 5, o)
c, o, a = capture(P3I, NOYAU, '', NOIR);       verif('T5a seconde sonde muette : code 5', c == 5, o)
c, o, a = capture(P3I, '', '', NOIR);          verif('première sonde incomplète : code 5', c == 5, o)
c, o, a = capture(P3I, NOYAU, NOYAU, ROUGE, geo=(3840, 4320)); verif('T5a linéaire 3840x2160 double tampon : code 0', c == 0 and '3840x2160' in o, o)
for f in ('scripts/kodi-ecran-noir.py', 'plan/am6b/kit/hdmi-garde/hdmi-garde.py'):
    r = subprocess.run([sys.executable, '-I', ICI + '/' + f, '--essai'], capture_output=True, text=True, timeout=120)
    verif('%s --essai (%d contrôles listés)' % (f, r.stdout.count('ok   ')), r.returncode == 0, r.stdout[-800:] + r.stderr[-800:])
print('ÉCHECS : %d' % echecs); sys.exit(1 if echecs else 0)
