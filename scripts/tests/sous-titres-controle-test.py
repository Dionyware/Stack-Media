#!/usr/bin/env python3
"""Essais hors ligne de scripts/sous-titres-controle.py (st-controle-20261228) : dossier temporaire, fausses vidéos vides, sous-titres
écrits ici, infos des vidéos données par --infos. Aucune médiathèque ni aucun service touché.
Sortie : « => N vérifications, M échec(s) » ; code 0 si tout est vert, 1 sinon."""
import hashlib, importlib.util, json, os, random, shutil, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(ICI, '..', 'sous-titres-controle.py'))
spec = importlib.util.spec_from_file_location('controle', SCRIPT)
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
TMP = tempfile.mkdtemp(prefix='st-controle-test-')
N = E = 0


def ok(cond, quoi):
    global N, E
    N += 1
    if not cond:
        E += 1
        print('ÉCHEC : ' + quoi)


NOMS = ['Marcel', 'Berthe', 'Lucienne', 'Gustave', 'Odette', 'Firmin', 'Hortense', 'Anselme', 'Barnabé', 'Célestin', 'Dorothée', 'Edmond']
FR = ['Je ne sais pas si {n} est là, mais nous sommes très inquiets pour elle.', "C'est à toi que {n} a donné la clé, n'est-ce pas ?",
      'Il faut que nous allions voir {n} avec ton père été comme hiver.']
EN = ['I do not know if {n} is there, but we are very worried for her.', 'It was you that {n} gave the key to, was it not?',
      'We have to go and see {n} with your father in the summer.']
random.seed(1)
INST, x = [], 20.0
while x < 2300:
    INST.append(x)
    x += random.uniform(3, 11)


def h(s):
    ms = int(round(s * 1000))
    return '%02d:%02d:%02d,%03d' % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def srt(phrases, k=1.0, d=0.0, n=None, plus=(), graine=''):
    out = []
    for i, t in enumerate(INST[:n]):
        nom = NOMS[(i * 7 + i // 12) % 12] if i % 4 == 0 else 'lui' if phrases is FR else 'him'
        out.append((t * k + d, phrases[i % 3].format(n=nom) + graine + ' %s' % ('a' * (i % 5))))
    out += [(t, s) for t, s in plus]
    return ''.join('%d\n%s --> %s\n%s\n\n' % (i + 1, h(t), h(t + 2), s) for i, (t, s) in enumerate(sorted(out)))


INFOS = {}


def poser(nom, subs, duree=2400, video=True, **info):
    d = os.path.join(TMP, 'biblio', nom)
    os.makedirs(d, exist_ok=True)
    if video:
        v = os.path.join(d, nom + '.mkv')
        open(v, 'w').close()
        INFOS[v] = {'duree': duree, 'audio': ['eng'], 'st_fre': False, 'annee': 2000, 'cle': ['film', 1], **info}
    for suf, txt in subs.items():
        with open(os.path.join(d, nom + suf), 'wb') as f:
            f.write(txt if isinstance(txt, bytes) else txt.encode('utf-8'))


fr, en = srt(FR), srt(EN)
poser('sain', {'.fr.srt': fr, '.en.srt': en})
poser('hindi', {'.2.hi.srt': srt(EN, graine=' q')})
poser('nu', {'.srt': srt(EN, graine=' r')})
poser('contraire', {'.fr.srt': srt(EN, graine=' s')})
poser('arabe', {'.fr.srt': srt(['ÈÇÔÏ ãíÎæÇí Ȑã ÇÒ {n}'] * 3, graine=' ÈÏæÞ')})
poser('accents', {'.fr.srt': srt(FR, graine=' t').encode('utf-8').decode('cp1252', 'replace')})
poser('sans-accent', {'.fr.srt': srt(['Je ne sais pas si elle est dans la maison avec nous, mais il faut y aller pour lui.'] * 3)})
poser('cp1252', {'.fr.srt': srt(FR, graine=' u').encode('cp1252')})
poser('vide', {'.fr.srt': ''})
poser('ass', {'.fr.srt': '[Script Info]\nScriptType: v4.00+\n\n[Events]\n' + ''.join(
    'Dialogue: 0,%s,%s,D,,0,0,0,,%s\n' % (h(t)[1:-1].replace(',', '.'), h(t + 2)[1:-1].replace(',', '.'), FR[i % 3].format(n='Paul') + ' v')
    for i, t in enumerate(INST))})
poser('tronque', {'.fr.srt': srt(FR, n=len(INST) // 2, graine=' w'), '.en.srt': srt(EN, graine=' w')})
poser('trop-long', {'.fr.srt': srt(FR, graine=' x')}, duree=2000)
poser('pub-apres-fin', {'.fr.srt': srt(FR, graine=' y', plus=[(2500, 'Synchro par Octavia\nwww.addic7ed.com')])})
poser('decale', {'.fr.srt': srt(FR, d=15, graine=' z'), '.en.srt': srt(EN, graine=' z')})
poser('cadence', {'.fr.srt': srt(FR, k=0.959, graine=' aa'), '.en.srt': srt(EN, graine=' aa')})
poser('petit-ecart', {'.fr.srt': srt(FR, d=1.2, graine=' ab'), '.en.srt': srt(EN, graine=' ab')})
poser('Serie S01E01', {'.fr.srt': srt(FR, graine=' ac')})
poser('Serie S01E02', {'.fr.srt': srt(FR, graine=' ac')})
poser('orphelin', {'.fr.srt': fr}, video=False)
poser('reclame', {'.en.srt': srt(EN, graine=' ad', plus=[(5, 'Advertise your product or brand here')])})
poser('dialogue', {'.en.srt': srt(EN, graine=' ae', plus=[(900, 'Just go to my page, Dannytalks.com.'), (950, 'Be honest. To the death. TV is out.')])})
poser('balises', {'.en.srt': srt(EN, graine=' af', plus=[(900, "I'm trying to make sure</I there is some")])})
poser('balises-ok', {'.en.srt': srt(EN, graine=' ag', plus=[(900, '{\\an8}<I> Hello </ I> <font color="#fff">you</font>')])})
poser('double', {'.fr.sdh.srt': srt(FR, graine=' ah'), '.1.fr.sdh.srt': srt(FR, graine=' ah')})
poser('incomplet', {'.fr.srt': srt(FR, n=30, graine=' ai'), '.en.srt': srt(EN, graine=' ai')})
poser('force', {'.fr.forced.srt': srt(FR, graine=' aj'), '.fr.srt': srt(FR, graine=' aj')})
poser('vf-seule', {'.2.hi.srt': srt(EN, graine=' ak')}, audio=['fre'])
poser('recent', {'.2.hi.srt': srt(EN, graine=' al')}, annee=2999)


def etat():
    o = {}
    for d, _, fs in os.walk(os.path.join(TMP, 'biblio')):
        for f in fs:
            p = os.path.join(d, f)
            o[p] = (hashlib.sha1(open(p, 'rb').read()).hexdigest(), os.stat(p).st_mtime_ns)
    return o


try:
    with open(os.path.join(TMP, 'infos.json'), 'w') as f:
        json.dump(INFOS, f)
    avant = etat()
    base = [sys.executable, '-I', '-B', SCRIPT, '--hors-ligne', '--racine', os.path.join(TMP, 'biblio'), '--infos', os.path.join(TMP, 'infos.json')]
    r = subprocess.run(base + ['--json', '-'], capture_output=True, text=True)
    ok(r.returncode == 0, 'relevé JSON : ' + r.stderr[-400:])
    rel = json.loads(r.stdout)
    vu = {}
    for q in rel['defauts']:
        vu.setdefault(os.path.basename(os.path.dirname(q['fichier'])), {}).setdefault(q['defaut'], q)
    a = lambda t, *d: ok(set(vu.get(t, {})) == set(d), '%s : attendu %s, vu %s' % (t, sorted(d), {k: z['detail'] for k, z in vu.get(t, {}).items()}))
    a('sain'); a('cp1252'); a('ass'); a('petit-ecart'); a('balises-ok')
    a('hindi', 'hindi'); a('nu', 'sans-langue'); a('contraire', 'langue-contraire'); a('arabe', 'langue-contraire')
    a('accents', 'accents'); a('sans-accent', 'accents'); a('vide', 'vide'); a('tronque', 'tronque'); a('trop-long', 'trop-long')
    a('pub-apres-fin', 'lien-site'); a('decale', 'desaccord'); a('cadence', 'desaccord'); a('orphelin', 'orphelin')
    a('Serie S01E01', 'autre-episode'); a('Serie S01E02', 'autre-episode'); a('reclame', 'publicite'); a('dialogue', 'lien-site')
    a('balises', 'balises'); a('double', 'doublon'); a('incomplet', 'incomplet'); a('force', 'force-complet')
    ok(vu['dialogue']['lien-site']['niveau'] == 'a-verifier', 'site cité dans le dialogue : à vérifier')
    ok(vu['decale']['desaccord']['verdict'] == 'decale' and '15 s' in vu['decale']['desaccord']['detail'], 'décalage de 15 s mesuré')
    ok(vu['cadence']['desaccord']['verdict'] == 'derive', 'cadence reconnue')
    ok('.1.fr.' in vu['double']['doublon']['fichier'], 'le double est le fichier numéroté')
    ok(vu['vf-seule']['hindi']['effet'] == 'secondaire', 'son français seul : secondaire')
    ok(vu['hindi']['hindi']['effet'] == 'visible' and vu['hindi']['hindi']['priorite'] == 3, 'VO sans français : visible, priorité 3')
    ok(vu['recent']['hindi']['priorite'] == 2, 'titre récent : priorité 2')
    r = subprocess.run(base + ['--defaut', 'hindi'], capture_output=True, text=True)
    ok(r.returncode == 0 and 'hindi' in r.stdout and 'doublon' not in r.stdout and "aucun fichier n'est modifié" in r.stdout, 'sortie en texte, filtre --defaut')
    for mauvais in (['--appliquer'], ['--defaut', 'inconnu'], ['--json']):
        ok(subprocess.run(base + mauvais, capture_output=True).returncode == 2, 'refusé : %s' % mauvais)
    ok(etat() == avant, 'aucun fichier modifié')
    ok(C.reste_affiche('<i>a</i>\n{\\an8}b') is None and C.reste_affiche('a &amp; b') == '&amp;', 'reste affiché')
    ok(C.hote('/data/trident/films/X/a.mkv') == '/srv/media/trident/Films/X/a.mkv', 'chemin des conteneurs')
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print('=> %d vérifications, %d échec(s)' % (N, E))
sys.exit(1 if E else 0)
