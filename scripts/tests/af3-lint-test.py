#!/usr/bin/env python3
"""Essais de af3-lint.py et de son branchement dans af3-patchs.sh. Sans réseau, sans box, sans secret (faux ssh dans un PATH d'essai).
1. Mini-skin fabriqué ici : aucune fausse alerte sur les tournures d'AF3 ; puis UN défaut injecté à la fois, chacun doit être trouvé, seul.
2. Mêmes injections sur une vraie copie d'AF3 si elle existe (variable AF3_COPIE, sinon sauvegardes/af3-copie/skin.arctic.fuse.3).
3. af3-patchs.sh --lint / --appliquer : défaut bloquant = refus avant toute écriture ; pas de copie locale = rien ne change.
usage : python3 -I af3-lint-test.py"""
import json, os, re, shutil, struct, subprocess, sys, tempfile

PILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LINT = PILE + '/scripts/af3-lint.py'
T = tempfile.mkdtemp(prefix='af3-lint-essai-')
OK = KO = 0


def verif(nom, cond, detail=''):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(('  ok  ' if cond else '  ECHEC ') + nom + (' : ' + str(detail)[:700] if not cond else ''), flush=True)


def ecrire(ch, t, mode=0o644):
    os.makedirs(os.path.dirname(ch), exist_ok=True)
    with open(ch, 'wb' if isinstance(t, bytes) else 'w') as f: f.write(t)
    os.chmod(ch, mode)


def lint(d, ref=None):
    p = subprocess.run([sys.executable, '-I', LINT, d, '--json'] + (['--reference', ref] if ref else []), capture_output=True, text=True)
    return p.returncode, (json.loads(p.stdout) if p.returncode < 2 else p.stderr)


def xbt(noms):
    return b'XBTF2' + struct.pack('<I', len(noms)) + b''.join(n.encode().ljust(256, b'\0') + struct.pack('<II', 0, 1) + bytes(40) for n in noms)


MINI = {
    'addon.xml': '<addon id="skin.arctic.fuse.3" version="9.9"><extension point="xbmc.gui.skin"><res aspect="16:9" default="true" folder="1080i"/></extension></addon>',
    '1080i/Includes.xml': '''<includes>
 <include file="Includes_A.xml"/><include file="Includes_4x3.xml" condition="String.IsEqual(Skin.AspectRatio,4:3)"/>
 <include file="script-skinvariables-generator-includes-.xml"/><include file="script-skinviewtypes-includes.xml"/></includes>''',
    '1080i/Includes_4x3.xml': '<includes><constant name="large">1440</constant></includes>',
    '1080i/script-skinviewtypes-includes.xml': '<includes><expression name="Exp_Attente">true</expression></includes>',
    '1080i/Includes_A.xml': '''<includes>
 <constant name="large">1920</constant>
 <default type="button"><font>font_main</font><texturefocus colordiffuse="main_fg_100">common/white.png</texturefocus></default>
 <expression name="Exp_A">String.IsEmpty(ListItem.Title) | $EXP[Exp_B]</expression><expression name="Exp_B">Skin.HasSetting(b)</expression>
 <variable name="Couleur_100"><value condition="$EXP[Exp_A]">main_fg_100</value><value>ff00ff00</value></variable>
 <variable name="Image"><value condition="!$EXP[Exp_B]">common/white.png</value><value>$INFO[ListItem.Icon]</value></variable>
 <include name="Police"><param name="gras">Gras.ttf</param><definition><font><name>font_main</name><filename>$PARAM[gras]</filename></font></definition></include>
 <include name="Rouge"><definition><textcolor>red</textcolor></definition></include>
 <include name="Interieur"><param name="taille" default="large"/><param name="visible">true</param><definition>
   <control type="group"><width>$PARAM[taille]</width><visible>$PARAM[visible]</visible><nested/></control></definition></include>
 <include name="Boite"><param name="quoi">Rouge</param><param name="etat">false</param><param name="jamais">false</param><param name="mod"/><param name="couleur">Couleur</param><definition>
   <include content="Interieur"><param name="taille">$PARAM[taille]</param><param name="visible">String.IsEqual(ListItem.Label,$PARAM[id]) + $PARAM[mod][$PARAM[etat] | true]</param>
     <control type="label"><textcolor>$VAR[$PARAM[couleur]_100]</textcolor><include>$PARAM[quoi]</include></control></include>
   <include condition="$PARAM[jamais] + [true | Player.HasVideo]">$PARAM[quoi]_Rien</include>
   <include condition="$EXP[Exp_View_500]">Genere_Menu</include></definition></include></includes>''',
    '1080i/Font.xml': '<fonts><fontset id="Default"><include>Police</include></fontset><fontset id="U"><include content="Police"><param name="gras">resource://resource.font.x/G.ttf</param></include></fontset></fonts>',
    '1080i/Home.xml': '''<window><controls>
 <include content="Boite"><param name="id">50</param></include><include content="Boite"><param name="mod">!</param><param name="etat">Player.HasVideo</param></include>
 <control type="image"><texture background="true" diffuse="common/white.png">$VAR[Image]</texture><texture>Common/White.png</texture><width>50%</width><left>-20</left></control>
 <control type="image"><texture>$INFO[ListItem.Label,special://skin/extras/Mont (,).jpg]</texture><texture>noop</texture><texture>resource://resource.images.studios/x.png</texture>
  <visible>Skin.String(fond,special://skin/extras/disparu.jpg)</visible><animation effect="fadediffuse" start="ffffffff" end="main_fg_100" condition="true">Conditional</animation></control>
 <control type="label"><label>$LOCALIZE[31001] $LOCALIZE[222] $NUMBER[5] [COLOR=main_fg_100]x[/COLOR]</label><visible>[!String.IsEqual(ListItem.Title,$LOCALIZE[31001]) + ![$EXP[Exp_A]]]</visible></control>
</controls></window>''',
    'colors/defaults.xml': '<colors><color name="main_fg_100">ffffffff</color></colors>',
    'language/resource.language.en_gb/strings.po': 'msgctxt "#31001"\nmsgid "Home"\nmsgstr ""\n',
    'language/resource.language.fr_fr/strings.po': 'msgctxt "#31001"\nmsgid "Home"\nmsgstr "Accueil"\n',
    'fonts/Gras.ttf': 'x', 'extras/Mont (1).jpg': 'x', 'media/Textures.xbt': xbt(['common/white.png']),
    'shortcuts/skinviewtypes.json': '{"prefix": "Exp_View", "viewtypes": {"500": "31001"}}',
    'shortcuts/generator/menu.xmltemplate': '<x><include name="Genere_{nom}"><label>$LOCALIZE[31001]</label></include><include name="{nom}"/></x>',
}
G = '<control type="group">%s</control>'
# (nom, contenu injecté dans <controls> de Home.xml, type attendu, texte attendu)
INJECTIONS = [
    ('include absent', '<include>Zz_Absent</include>', 'include', 'Zz_Absent'),
    ('include absent, forme content', '<include content="Zz_Absent"><param name="id">1</param></include>', 'include', 'Zz_Absent'),
    ('variable absente', G % '<label>a $VAR[Zz_Var,b,c]</label>', 'variable', 'Zz_Var'),
    ('variable absente dans une action', G % '<onclick>SetProperty(x,$ESCVAR[Zz_Var])</onclick>', 'variable', 'Zz_Var'),
    ('expression absente', G % '<visible>true + $EXP[Zz_Exp]</visible>', 'expression', 'Zz_Exp'),
    ('constante absente', G % '<width>zz_largeur</width>', 'constante', 'zz_largeur'),
    ('constante absente dans une animation', G % '<animation effect="slide" end="0,zz_haut" condition="true">Conditional</animation>', 'constante', 'zz_haut'),
    ('police absente', G % '<font>zz_font</font>', 'police', 'zz_font'),
    ('couleur absente', G % '<textcolor>zz_couleur</textcolor>', 'couleur', 'zz_couleur'),
    ('couleur absente (colordiffuse)', G % '<texture colordiffuse="zz_couleur">common/white.png</texture>', 'couleur', 'zz_couleur'),
    ('couleur absente dans un texte', G % '<label>[COLOR=zz_couleur]x[/COLOR]</label>', 'couleur', 'zz_couleur'),
    ('texture absente', G % '<texture>common/zz.png</texture>', 'texture', 'common/zz.png'),
    ('masque absent', G % '<texture diffuse="common/zz.png">common/white.png</texture>', 'texture', 'common/zz.png'),
    ('fichier du skin absent', G % '<texture>special://skin/extras/zz.png</texture>', 'fichier', 'special://skin/extras/zz.png'),
    ('texte absent', G % '<label>$LOCALIZE[31999]</label>', 'texte', '$LOCALIZE[31999]'),
    ('Misplaced [', G % '<visible>Player.HasVideo [Player.Paused]</visible>', 'condition', 'Player.HasVideo [Player.Paused]'),
    ('Misplaced !', G % '<visible>Player.HasVideo !Player.Paused</visible>', 'condition', 'Player.HasVideo !Player.Paused'),
    ('opérateur en trop', G % '<visible>[Player.HasVideo + ] | true</visible>', 'condition', '[Player.HasVideo + ] | true'),
    ('crochet non fermé', G % '<visible>[Player.HasVideo + true</visible>', 'condition', '[Player.HasVideo + true'),
    ('crochet en trop', G % '<animation effect="fade" condition="Player.HasVideo]">Conditional</animation>', 'condition', 'Player.HasVideo]'),
    ('$INFO non fermé', G % '<label>$INFO[ListItem.Title</label>', 'condition', '$INFO[ListItem.Title'),
    ('condition d\'include', '<include condition="[true">Zz_Absent</include>', 'condition', '[true'),
]


def injecter(source, nom, xml):
    """Copie légère (liens) du skin où Home.xml reçoit le contenu à la fin de <controls>."""
    d = '%s/%s' % (T, re.sub(r'\W+', '_', nom)); os.makedirs(d + '/1080i')
    for x in os.listdir(source):
        if x != '1080i': os.symlink(os.path.realpath(source + '/' + x), d + '/' + x)
    for x in os.listdir(source + '/1080i'):
        if x.endswith('.xml'): shutil.copy(source + '/1080i/' + x, d + '/1080i/' + x)
    h = open(d + '/1080i/Home.xml', encoding='utf-8').read(); i = h.rindex('</controls>')
    open(d + '/1080i/Home.xml', 'w', encoding='utf-8').write(h[:i] + xml + h[i:])
    return d


def serie(source, titre):
    print(titre)
    rc, r = lint(source, source); verif('le skin contre lui-même : rien de nouveau, code 0', rc == 0 and not r['nouveaux'], r)
    for n, (nom, xml, genre, quoi) in enumerate(INJECTIONS):
        rc, r = lint(injecter(source, '%s %d %s' % (titre[:1], n, nom), xml), source)
        trouve = [(d['type'], d['quoi']) for d in r['nouveaux']]
        verif('%s : trouvé, seul, code 1' % nom, rc == 1 and trouve == [(genre, quoi)] + ([('include', 'Zz_Absent')] if nom.startswith('condition d') else []), (rc, trouve))
    d = injecter(source, titre[:1] + ' xml', '<control>')
    rc, r = lint(d, source); verif('XML mal formé : trouvé, seul, code 1', rc == 1 and [(x['type'], x['fichier']) for x in r['nouveaux']] == [('xml', '1080i/Home.xml')], r['nouveaux'])
    d = injecter(source, titre[:1] + ' deux', INJECTIONS[2][1]); e = injecter(source, titre[:1] + ' trois', INJECTIONS[2][1] + '\n' + INJECTIONS[2][1])
    rc, r = lint(e, d); verif('même défaut une fois de plus que la référence : signalé', rc == 1 and len(r['nouveaux']) == 1, r['nouveaux'])
    rc, r = lint(source, d); verif('défaut de la seule référence : disparu, code 0', rc == 0 and len(r['disparus']) == 1, r['disparus'])


try:
    mini = T + '/mini'
    for f, t in MINI.items(): ecrire(mini + '/' + f, t)
    print('0. fausses alertes et usage')
    rc, r = lint(mini); verif('mini-skin (tournures d\'AF3) : 0 défaut, code 0', rc == 0 and r['total'] == 0, r if rc == 2 else r['nouveaux'])
    rc, r = lint(T); verif('dossier qui n\'est pas un skin : code 2', rc == 2 and 'ERREUR' in r, (rc, r))

    def variante(nom, fichier, avant, apres):
        d = injecter(mini, nom, ''); f = d + '/' + fichier
        if os.path.islink(d + '/' + fichier.split('/')[0]):
            c = d + '/' + fichier.split('/')[0]; v = os.path.realpath(c); os.remove(c); shutil.copytree(v, c)
        t = open(f, encoding='utf-8').read(); assert avant in t, (nom, avant)
        open(f, 'w', encoding='utf-8').write(t.replace(avant, apres, 1)); rc, r = lint(d)
        return [(x['type'], x['quoi']) for x in r['nouveaux']]
    v = variante('fond couleur', '1080i/Includes_A.xml', '>ff00ff00<', '>zz_vert<')
    verif('couleur absente au fond de $VAR[$PARAM[couleur]_100]', v == [('couleur', 'zz_vert')], v)
    v = variante('fond image', '1080i/Includes_A.xml', '>common/white.png</value>', '>common/zz.png</value>')
    verif('image absente dans une variable employée comme texture', v == [('texture', 'common/zz.png')], v)
    v = variante('parametre include', '1080i/Home.xml', '<param name="id">50</param>', '<param name="quoi">Zz</param>')
    verif('include absent passé en paramètre à travers <nested/>', v == [('include', 'Zz')], v)
    v = variante('parametre variable', '1080i/Home.xml', '<param name="id">50</param>', '<param name="couleur">Zz</param>')
    verif('nom de variable formé avec un paramètre', v == [('variable', 'Zz_100')], v)
    v = variante('parametre condition', '1080i/Home.xml', '>Player.HasVideo</param>', '>Player.HasVideo + </param>')
    verif('condition cassée par la valeur d\'un paramètre', v and {x[0] for x in v} == {'condition'}, v)
    v = variante('police fichier', '1080i/Includes_A.xml', '>Gras.ttf<', '>Zz.ttf<')
    verif('fichier de police absent', v == [('police', 'fonts/Zz.ttf')], v)
    v = variante('fichier include', '1080i/Includes.xml', 'Includes_4x3.xml', 'Includes_Zz.xml')
    verif('fichier d\'includes absent', v == [('include', 'fichier Includes_Zz.xml')], v)
    v = variante('expression', '1080i/Includes_A.xml', '>Skin.HasSetting(b)<', '>[Skin.HasSetting(b)<')
    verif('crochet non fermé dans une expression', ('condition', '[Skin.HasSetting(b)') in v, v)
    v = variante('vue', 'shortcuts/skinviewtypes.json', '500', '501')
    verif('vue absente de skinviewtypes.json', v == [('expression', 'Exp_View_500')], v)
    v = variante('po', 'language/resource.language.fr_fr/strings.po', 'Accueil', 'Accueil]')
    verif('crochet d\'une traduction française dans une condition', v and v[0][0] == 'condition', v)
    v = variante('modele', 'shortcuts/generator/menu.xmltemplate', '31001', '31998')
    verif('texte absent appelé par un modèle de Skin Variables', v == [('texte', '$LOCALIZE[31998]')], v)

    serie(mini, '1. mini-skin, un défaut à la fois')
    vraie = os.environ.get('AF3_COPIE') or PILE + '/sauvegardes/af3-copie/skin.arctic.fuse.3'
    if os.path.isfile(vraie + '/addon.xml'): serie(vraie, '2. vraie copie d\'AF3, un défaut à la fois')
    else: print('2. SAUTÉ : pas de copie d\'AF3 (%s)' % vraie)

    print('3. branchement dans af3-patchs.sh')
    P, B, LOG = T + '/pile', T + '/bin', T + '/ssh.log'
    os.makedirs(P + '/plan/am6b')
    shutil.copytree(PILE + '/plan/am6b/kit', P + '/plan/am6b/kit', symlinks=True)
    os.makedirs(P + '/scripts'); [shutil.copy(PILE + '/scripts/' + f, P + '/scripts/') for f in ('garde-kodi.sh', 'af3-lint.py', 'skin_lint.py')]
    ecrire(P + '/scripts/af3-patchs.sh', open(PILE + '/scripts/af3-patchs.sh', encoding='utf-8').read().replace('/srv/media-stack', P), 0o755)
    # faux ssh : CoreELEC, addon.xml du mini-skin ; tout le reste est noté et rend une sortie vide
    ecrire(B + '/ssh', '#!/bin/bash\nc="${@: -1}"; echo "$c" >> %s\ncase $c in hostname) echo CoreELEC ;; *"/addon.xml") [[ $c == cat* ]] && cat %s/addon.xml ;; esac\nexit 0\n' % (LOG, mini), 0o755)
    for x in ('curl', 'scp'): ecrire(B + '/' + x, '#!/bin/bash\necho "%s $*" >> %s\necho \'{"result":[]}\'\n' % (x, LOG), 0o755)

    def patchs(mode, copie, **env):
        if os.path.exists(LOG): os.remove(LOG)
        p = subprocess.run(['bash', P + '/scripts/af3-patchs.sh', mode], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           env={'PATH': B + ':' + os.environ['PATH'], 'HOME': T, 'AF3_COPIE': copie, 'LANG': 'C.UTF-8', **env})
        return p.returncode, p.stdout + p.stderr, open(LOG).read() if os.path.exists(LOG) else ''
    empreinte = lambda: {os.path.join(a, f): open(os.path.join(a, f), 'rb').read() for a, _, l in os.walk(mini) for f in l}
    avant = empreinte()
    rc, s, log = patchs('--lint', T + '/nexiste'); verif('--lint sans copie locale : code 0, dit, aucune connexion', rc == 0 and 'pas de copie locale' in s and not log, (rc, s, log))
    rc, s, log = patchs('--lint', mini); verif('--lint, patchs sains : code 0, sans secret ni connexion', rc == 0 and '0 bloquant' in s and not log, (rc, s, log))
    ecrire(P + '/plan/am6b/kit/casse.py', 'import sys\nm, f = sys.argv[1:]\nt = open(f).read()\nif m == "verifier": print("absent")\nelse: open(f, "w").write(t.replace("</controls>", "<include>Zz_Casse</include></controls>"))\n')
    with open(P + '/plan/am6b/kit/af3-patchs/design-tv-poses.txt', 'a') as f: f.write('casse|plan/am6b/kit/casse.py|Home.xml\n')
    rc, s, log = patchs('--lint', mini); verif('--lint, un patch du kit cassé : code 1, défaut nommé', rc == 1 and 'BLOQUANT' in s and 'Zz_Casse' in s and not log, (rc, s, log))
    verif('la copie locale n\'est jamais modifiée', empreinte() == avant)
    ecrire(P + '/secrets/media.env', 'COREELEC_HOST=127.0.0.9\nCOREELEC_PASSWORD=Faux\n', 0o600); ecrire(P + '/secrets/apps.env', 'KODI_WEB_USER=e\nKODI_WEB_PASSWORD=Faux\n', 0o600)
    rc, s, log = patchs('--appliquer', mini)
    verif('--appliquer, patch cassé : refus avant le verrou, la sauvegarde et toute écriture',
          rc == 1 and 'rien n\'est posé' in s and not os.path.exists(P + '/KODI-VERROU') and not re.search(r'sqlite3|mkdir|cat >|curl|scp|mv ', log), (rc, s[-300:], log))
    for nom, copie, env in (('sans copie locale', T + '/nexiste', {}), ('AF3_LINT=0', mini, {'AF3_LINT': '0'})):
        rc, s, log = patchs('--appliquer', copie, **env)
        verif('--appliquer %s : la pose suit son cours, aucun contrôle' % nom, 'contrôle statique' not in s and 'curl' in log and 'rien n\'est posé' not in s, (rc, s[-300:]))
    ecrire(T + '/autre/addon.xml', MINI['addon.xml'].replace('9.9', '9.8')); os.makedirs(T + '/autre/1080i')
    rc, s, log = patchs('--appliquer', T + '/autre'); verif('--appliquer, copie d\'une autre version que la box : contrôle sauté, dit', 'lint sauté : copie locale 9.8, box 9.9' in s, (rc, s[-300:]))
finally:
    shutil.rmtree(T, ignore_errors=True)
print('== %d vérification(s) réussie(s), %d échec(s)' % (OK, KO))
sys.exit(bool(KO))
