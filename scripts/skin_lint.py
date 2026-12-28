"""skin_lint.py : cœur du contrôle statique d'un skin Kodi. LECTURE SEULE. Rien ici n'est propre à un skin : les particularités
(fichiers générés, modèles…) viennent d'un Profil ; celui d'Arctic Fuse 3 est dans af3-lint.py, qui est la commande à lancer.

Types de défaut : xml, include, variable, expression, constante, police, couleur, texture, fichier, texte, condition.
  condition = l'expression serait refusée par Kodi (« Misplaced [ », « Unmatched ] », « Missing operand »…), même règle que le lecteur
  de Kodi 21 (InfoExpression::Parse).

Méthode (règles de Kodi 21.3, GUIIncludes.cpp) :
  1. passe directe : chaque fichier chargé, paramètres inconnus ; un nom qui contient $PARAM, $INFO… est laissé à la passe 2 ;
  2. passe dépliée : chaque fenêtre est dépliée comme Kodi le fait (paramètres, valeurs par défaut, <nested/>, paramètre non transmis),
     une branche dont la condition vaut toujours « false » est ignorée ; toute autre est suivie ;
  3. les valeurs des variables employées comme image ou couleur sont contrôlées comme telles.
Ce qui dépend de l'exécution ($INFO, chemins d'autres add-ons, special:// hors du skin) n'est jamais signalé.
Bibliothèque standard seulement (Python 3.11 et plus) ; le skin est lu, jamais exécuté.
"""
import argparse, glob, json, os, re, struct, sys
from xml.parsers import expat

# Numéros des textes de Kodi 21.3 (resource.language.en_gb), en plages, et noms de couleurs de system/colors.xml.
TEXTES_KODI = '''0-9 11-17 21-32 41-47 51-62 71-92 98-160 162-222 224-225 227-294 296-407 409-415 417-470 474-482 485-489 491-507 510-515 517-519 521-578 580-597
600-605 607-608 610-614 620-626 629-670 672 674-693 700-703 705-706 708 711-713 715-717 719-752 754-757 759-768 770 772-774 790-799 802-852 997-1002
1006-1019 1021-1027 1029-1044 1046 1048-1053 1180-1186 1200-1204 1207-1208 1210-1223 1226-1235 1259-1260 1268-1275 1300-1302 1374-1450 2050 2080-2081
2101-2104 2203-2204 10000-10022 10024-10025 10028-10032 10034-10058 10060 10099-10101 10103-10104 10106-10107 10109-10111 10114-10116 10120
10122-10132 10134-10137 10139-10140 10142 10145-10147 10150-10153 10157 10159 10210-10214 10500 10502-10511 10516-10517 10522-10524 10550 10600-10611
10700-10711 10800-10801 10820-10831 12000-12003 12005-12007 12009-12016 12021-12022 12308-12322 12325-12335 12337-12348 12353 12356-12358 12360 12362
12367 12373 12376-12379 12381-12386 12389-12398 12600 12900-12901 12906 12999-13018 13020-13023 13026-13036 13050 13100-13101 13106-13120 13123
13130-13132 13140-13141 13144-13145 13159-13162 13170-13174 13200-13201 13204-13214 13249-13253 13270-13271 13274-13281 13283-13284 13286-13287 13292
13294-13308 13310-13322 13324-13326 13328-13336 13340-13362 13375-13391 13393-13423 13425-13457 13460-13469 13505-13525 13550-13557 13600-13603
13610-13613 13620-13621 14000-14001 14003-14007 14009-14028 14030-14032 14034-14039 14041 14043-14060 14062-14071 14074-14081 14083-14084 14086-14128
14200-14212 14215-14227 14230-14237 14240-14250 14252 14255-14256 14260-14261 14270-14271 14275-14277 14301-14304 15011-15016 15019 15050-15052
15066-15067 15100-15112 15200 15207-15208 15213-15225 15300-15303 15310-15316 16000 16002-16004 16008-16039 16041 16100-16107 16200-16206 16296-16330
16334-16336 16400 17500 17997-17999 19000-19220 19222-19354 19499-19508 19516-19520 19532-19535 19548-19559 19564-19569 19580-19586 19596-19607
19612-19615 19628-19635 19644-19651 19660-19664 19676-19687 19690-19696 20000-20004 20006-20009 20011-20021 20023-20026 20035-20055 20057-20072
20074-20101 20103-20104 20106-20118 20120-20126 20129-20183 20185-20199 20220-20226 20228 20240-20255 20259-20260 20262 20300-20302 20304-20305
20307-20309 20311 20314 20316-20340 20342-20474 21330-21347 21358-21397 21399-21485 21602 21800-21808 21820-21845 21857-21900 22000-22017 22019-22022
22024 22030-22033 22076-22083 23049-23055 23100-23101 23104 24000-24127 24130-24171 24180-24185 24991-25014 29801-29805 29900-29922 29926-29971
29977-29985 29987-29995 33001-33038 33040 33049-33063 33065-33073 33077-33080 33082-33084 33100-33104 33200 34000-34010 34100-34113 34120-34130
34201-34202 34220-34222 34224 34300-34303 34400-34408 35000-35012 35014-35022 35047-35055 35058-35064 35071-35079 35088-35100 35102-35114 35150-35173
35200-35201 35203-35236 35249-35270 35505-35509 36000-36013 36015-36021 36023-36053 36096-36132 36134-36439 36442-36445 36460-36461 36500-36511
36520-36521 36523-36528 36531-36541 36544-36558 36560-36603 36605-36636 36638-36642 36899-36921 37000-37002 37014-37016 37021-37023 37025-37057
37101-37116 37120-37123 38011-38018 38022-38026 38031-38046 38060-38083 38100-38112 38190 38207-38209 38300-38313 38317-38325 38330-38339 38350-38354
39004-39031 39100-39125 39127-39138 39140-39201 40000-40032 40034-40038 40200-40221 40400-40404 40406-40417 40431-40436'''
COULEURS_KODI = '''aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse chocolate coral
cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange
darkorchid darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey
dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo
ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink
lightsalmon lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine
mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose
moccasin navajowhite navy none oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip
peachpuff peru pink plum powderblue purple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue
slategray slategrey snow springgreen steelblue tan teal thistle tomato transparent turquoise violet wheat white whitesmoke yellow yellowgreen'''
# Textes ajoutés après Kodi 21.3 (branche master du 27/12/2026) : vides sur la box, donc signalés « pour information », jamais comptés.
TEXTES_KODI_SUIVANT = '''295 471-472 627 853-866 1020 1045 1451 12023 13019 13202 13363-13364 13392 13424 13458-13459 13470-13487 13558-13559 14085 14187-14188 14280-14282
19355-19358 20475-20479 21348-21350 21398 21486-21490 24186-24191 25016-25023 34114-34118 34131-34134 35013 35202 35237-35243 35272-35312 35320-35328
35331-35350 35352-35358 35364-35382 35400-35403 35510-35511 35700-35703 35710-35719 36054-36059 36440-36441 36446-36448 36462 36637 36643-36646
36922-36925 37117 37128-37133 38113 39126 39202-39221 39900-39903 39910-39911 40033 40039-40058 40222-40232 40500-40508 40700-40708 40801-40827
40829-40837 40839-40856 40859-40862 40864-40869 40871'''
POLICES_KODI = {'arial.ttf', 'teletext.ttf'}

CONST_NOEUDS = set('posx posy left centerleft right centerright top centertop bottom centerbottom width height offsetx offsety textoffsetx '
                   'textoffsety textwidth spinposx spinposy spinwidth spinheight radioposx radioposy radiowidth radioheight sliderwidth '
                   'sliderheight itemgap bordersize timeperimage fadetime pauseatend depth movement focusposition'.split())
CONST_ATTRS = set('x y width height center max min w h time acceleration delay start end border repeat'.split())
CONST_ATTRS_TAGS = CONST_NOEUDS | {'animation', 'effect', 'itemlayout', 'focusedlayout', 'hitrect', 'camera', 'origin', 'texture', 'bordertexture'}
COND_NOEUDS = {'visible', 'enable', 'usealttexture', 'selected'}
TEXTURES = set('texture texturefocus texturenofocus alttexturefocus alttexturenofocus textureup texturedown textureupfocus texturedownfocus '
               'textureupdisabled texturedowndisabled textureradioonfocus textureradioonnofocus textureradiofocus textureradioon '
               'textureradioofffocus textureradiooffnofocus textureradionofocus textureradiooff textureradioondisabled '
               'textureradiooffdisabled texturesliderbackground texturesliderbar texturesliderbarfocus texturesliderbardisabled '
               'textureslidernib textureslidernibfocus textureslidernibdisabled texturecolormask texturecolordisabledmask texturebg '
               'lefttexture midtexture righttexture overlaytexture bordertexture progresstexture icon thumb'.split())
COULEURS = set('hitrectcolor colordiffuse colorbox textcolor focusedcolor disabledcolor shadowcolor selectedcolor invalidcolor headlinecolor '
               'titlecolor controllerdiffuse'.split())
NOMBRE = re.compile(r'\s*(auto|[-+]?(\d+\.?\d*|\.\d+)(%|r|f)?)?\s*', re.I)
P = '\x01'          # valeur inconnue (paramètre non résolu)
VRAIFAUX = {'true', 'false'}
DYN = re.compile(r'[$\x01{]')


class Profil:
    """Particularités d'un skin. Par défaut : aucune."""
    neutres = set()         # noms d'image employés exprès pour « aucune image »
    genere = None           # motif (re) des fichiers écrits sur la box par un add-on : leur absence n'est pas un défaut


    def prefixe(self, absents):
        """Préfixe des includes que définiraient les fichiers générés absents (admis sans autre contrôle), ou None."""

    def modeles(self, dossier):
        """Fichiers (xml, json…) d'où un add-on tire ces fichiers : on y lit les noms qu'ils définiront et on contrôle leurs appels."""
        return []

    def noms_generes(self, dossier):
        """Autres noms définis à l'exécution : liste de (genre, nom), genre = include, variable, expression ou constant."""
        return []


def plages(s):
    r = set()
    for p in s.split():
        a, _, b = p.partition('-'); r |= set(range(int(a), int(b or a) + 1))
    return r


class N:
    """Élément XML ; texte = texte placé AVANT tout enfant ou commentaire (seul lu par Kodi), None s'il n'y en a pas."""
    __slots__ = ('tag', 'at', 'texte', 'enf', 'ligne', 'suite', 'com')

    def __init__(self, tag, at, ligne):
        self.tag, self.at, self.texte, self.enf, self.ligne, self.suite, self.com = tag, at, None, [], ligne, False, False


def lire_xml(chemin):
    racine, pile = [], []
    p = expat.ParserCreate()
    p.buffer_text = True

    def debut(tag, at):
        n = N(tag, at, p.CurrentLineNumber)
        if pile:
            pile[-1].enf.append(n); pile[-1].suite = True
        else:
            racine.append(n)
        pile.append(n)

    def texte(t):
        if pile and not pile[-1].suite and t.strip():
            pile[-1].texte = (pile[-1].texte or '') + t

    def commentaire(_):
        if pile:
            if pile[-1].texte is None and not pile[-1].suite:
                pile[-1].com = True
            pile[-1].suite = True

    p.StartElementHandler, p.CharacterDataHandler, p.CommentHandler = debut, texte, commentaire
    p.EndElementHandler = lambda t: pile.pop()
    with open(chemin, 'rb') as f:
        p.ParseFile(f)
    return racine[0]


def fin_crochet(s, i):
    prof = 1
    while i < len(s):
        if s[i] == '[': prof += 1
        elif s[i] == ']':
            prof -= 1
            if not prof: return i
        i += 1
    return -1


def remplacer(s, mot, f):
    """$MOT[valeur] -> f(valeur), comme ReplaceSpecialKeywordReferences ; une référence non fermée est laissée telle quelle."""
    pre, i, out = '$' + mot + '[', 0, []
    while (d := s.find(pre, i)) >= 0:
        e = fin_crochet(s, d + len(pre))
        if e < 0: break
        out += [s[i:d], f(s[d + len(pre):e])]
        i = e + 1
    return s if not i else ''.join(out) + s[i:]


def refs(s, mot):
    pre, i, r = '$' + mot + '[', 0, []
    while (d := s.find(pre, i)) >= 0:
        e = fin_crochet(s, d + len(pre))
        r.append(s[d + len(pre):e] if e >= 0 else None)
        i = d + len(pre)
    return r


def syntaxe(expr):
    """Message d'erreur de Kodi pour une condition (InfoExpression::Parse), ou None."""
    s = expr.strip()
    if not any(c in '|+[]!' for c in s): return None
    apres, prof, i = True, 0, 0
    while i < len(s):
        c = s[i]; i += 1
        if c in '[]!+|':
            if (not apres and c in '![') or (apres and c in ']+|'): return 'Misplaced ' + c
            if c == '[': prof += 1
            elif c == ']':
                if not prof: return 'Unmatched ]'
                prof -= 1
            if c in '+|': apres = True
            while i < len(s) and s[i].isspace(): i += 1
        else:
            apres = False
    return 'Unmatched [' if prof else 'Missing operand' if apres else None


def valeur(expr, feuille):
    """Valeur constante d'une condition bien formée : True, False ou None (inconnue). Priorités de Kodi : ! puis + puis |."""
    jetons = [j.strip() for j in re.findall(r'[\[\]!+|]|[^\[\]!+|]+', expr) if j.strip()]
    pos = 0

    def atome():
        nonlocal pos
        j = jetons[pos]; pos += 1
        if j == '!':
            v = atome(); return None if v is None else not v
        if j == '[':
            v = ou(); pos += 1; return v
        return feuille(j)

    def et():
        nonlocal pos
        v = [atome()]
        while pos < len(jetons) and jetons[pos] == '+': pos += 1; v.append(atome())
        return False if False in v else None if None in v else True

    def ou():
        nonlocal pos
        v = [et()]
        while pos < len(jetons) and jetons[pos] == '|': pos += 1; v.append(et())
        return True if True in v else None if None in v else False
    return ou()


def lire_xbt(chemin):
    noms = set()
    with open(chemin, 'rb') as f:
        if f.read(4) != b'XBTF' or f.read(1) != b'2': raise ValueError('en-tête XBTF inconnu')
        for _ in range(struct.unpack('<I', f.read(4))[0]):
            noms.add(f.read(256).split(b'\0')[0].decode('utf-8', 'replace').replace('\\', '/').lower())
            _, cadres = struct.unpack('<II', f.read(8))
            f.seek(cadres * 40, 1)
    return noms


def lire_po(chemin):
    r = {}
    try:
        t = open(chemin, encoding='utf-8', errors='replace').read()
    except OSError:
        return r
    for m in re.finditer(r'^msgctxt "#(\d+)"\s*\nmsgid ((?:"[^\n]*"\s*\n?)+)\s*msgstr ((?:"[^\n]*"\s*\n?)+)', t, re.M):
        a, b = (''.join(re.findall(r'"(.*)"', x)) for x in m.group(2, 3))
        if b or a: r[int(m[1])] = b or a
    return r


class Skin:
    def __init__(self, dossier, profil=None):
        self.profil = profil or Profil()
        self.d = os.path.abspath(dossier)
        self.r = self.resolution()
        self.x = os.path.join(self.d, self.r)
        if not os.path.isfile(os.path.join(self.d, 'addon.xml')) or not os.path.isdir(self.x):
            raise OSError('%s : addon.xml ou dossier %s/ absent, ce n\'est pas une copie du skin' % (dossier, self.r))
        self.defauts, self.notes, self.infos = {}, [], {}
        self.arbres, self.flous = {}, set()
        self.defs = {k: {} for k in ('include', 'variable', 'expression', 'constant', 'default')}
        self.motifs = {k: [] for k in ('include', 'variable', 'expression', 'constant')}
        self.genre, self.polices, self.vus = {}, {}, set()
        self.lire()

    # ---- lecture
    def resolution(self):
        """Dossier des fenêtres : <res default="true" folder="…"> d'addon.xml."""
        try:
            t = open(os.path.join(self.d, 'addon.xml'), encoding='utf-8', errors='replace').read()
        except OSError:
            t = ''
        res = re.findall(r'<res\s[^>]*>', t)
        for x in [x for x in res if 'default="true"' in x] + res:
            if m := re.search(r'folder="([^"/]+)"', x): return m[1]
        return '1080i'

    def signaler(self, genre, quoi, fichier, ligne, detail='', ou=None):
        d = (self.defauts if ou is None else ou).setdefault((genre, quoi, fichier), {'type': genre, 'quoi': quoi, 'fichier': fichier, 'ligne': ligne, 'detail': detail, 'lignes': []})
        if ligne not in d['lignes']: d['lignes'] = sorted(d['lignes'] + [ligne]); d['ligne'] = d['lignes'][0]

    def texte(self, num, quoi, f, l, via):
        if not self.po[0] or num in self.textes: return
        if num in self.futurs: self.signaler('texte', quoi, f, l, 'texte ajouté après Kodi 21 : vide sur Kodi 21', self.infos)
        else: self.signaler('texte', quoi, f, l, via)

    def lire(self):
        fichiers = [(f, 'xml') for f in ['addon.xml'] + [self.r + '/' + os.path.basename(p) for p in glob.glob(glob.escape(self.x) + '/*.xml')]
                    + ['colors/' + os.path.basename(p) for p in glob.glob(glob.escape(self.d) + '/colors/*.xml')]
                    + ['shortcuts/' + os.path.basename(p) for p in glob.glob(glob.escape(self.d) + '/shortcuts/*.xml')]]
        for f, _ in sorted(fichiers):
            try:
                self.arbres[f] = lire_xml(os.path.join(self.d, f))
            except expat.ExpatError as e:
                self.signaler('xml', 'XML mal formé : ' + expat.errors.messages.get(e.code, expat.ErrorString(e.code)), f, e.lineno, 'colonne %d' % e.offset)
                # les noms définis dans ce fichier ne sont pas déclarés absents ailleurs : un seul défaut, pas une cascade
                t = open(os.path.join(self.d, f), encoding='utf-8', errors='replace').read()
                self.flous |= set(re.findall(r'<(?:include|variable|expression|constant|color)\s[^>]*?name\s*=\s*["\']([^"\']+)', t))
                self.flous |= set(re.findall(r'<name>([^<]+)</name>', t))
        self.version = self.arbres['addon.xml'].at.get('version', '?') if 'addon.xml' in self.arbres else '?'
        # couleurs, textes, images
        self.couleurs = set(COULEURS_KODI.split())
        for f, r in self.arbres.items():
            if f.startswith('colors/'): self.couleurs |= {c.at.get('name') for c in r.enf if c.tag == 'color'}
        self.textes, self.futurs = plages(TEXTES_KODI), plages(TEXTES_KODI_SUIVANT)
        self.po = [lire_po(os.path.join(self.d, 'language', 'resource.language.' + l, 'strings.po')) for l in ('en_gb', 'fr_fr')]
        self.textes |= set(self.po[0])
        if not self.po[0]: self.notes.append('textes du skin non contrôlés : strings.po anglais absent ou illisible')
        self.images, self.dossiers = set(), set()
        self.images_ok = False
        for p in glob.glob(glob.escape(self.d) + '/media/*.xbt'):
            try:
                self.images |= lire_xbt(p); self.images_ok = True
            except (OSError, ValueError, struct.error) as e:
                self.notes.append('images non contrôlées : %s illisible (%s)' % (os.path.basename(p), e)); self.images_ok = False; break
        else:
            if not self.images_ok: self.notes.append('images de media/ non contrôlées : aucun Textures.xbt dans cette copie')
        for i in self.images:
            while '/' in i: i = i.rsplit('/', 1)[0]; self.dossiers.add(i)
        # définitions, dans l'ordre de Kodi : la première gagne ; celles d'un fichier conditionnel s'ajoutent
        self.charges, self.genere_absent = set(), []
        for f in (self.r + '/Includes.xml', self.r + '/includes.xml'):
            if f in self.arbres: self.charger(f, False); break
        for f, r in list(self.arbres.items()):       # fichiers d'includes chargés par une fenêtre
            if f.startswith(self.r + '/') and r.tag != 'includes':
                for n in self.parcours(r):
                    if n.tag == 'include' and n.at.get('file'): self.appeler_fichier(n, f, True)
        for genre, nom in self.profil.noms_generes(self.d): self.motifs[genre].append(re.compile(re.escape(nom) + r'\Z'))
        if self.genere_absent: self.lire_modeles()

    def genere(self, nom):
        return bool(self.profil.genere and self.profil.genere.search(nom))

    def parcours(self, n):
        pile = [n]
        while pile:
            m = pile.pop(); yield m; pile += m.enf

    def appeler_fichier(self, n, f, cond):
        nom = n.at['file']; c = self.r + '/' + nom
        if c in self.arbres: self.charger(c, cond)
        elif os.path.exists(os.path.join(self.x, nom)): pass          # mal formé : déjà signalé
        elif self.genere(nom): self.genere_absent.append(nom)
        else: self.signaler('include', 'fichier ' + nom, f, n.ligne, '<include file> vers un fichier absent')

    def charger(self, f, cond):
        if f in self.charges: return
        self.charges.add(f); r = self.arbres[f]
        if r.tag != 'includes':
            self.signaler('xml', 'racine <includes> attendue', f, r.ligne); return
        for n in r.enf:
            nom = n.at.get('name')
            if n.tag == 'include' and not nom:
                if n.at.get('file'): self.appeler_fichier(n, f, cond or 'condition' in n.at)
            elif n.tag == 'default':
                if n.at.get('type'): self.defs['default'].setdefault(n.at['type'], []).append((n, f, cond))
            elif n.tag in self.defs and nom and not n.enf and n.texte is None: self.flous.add(nom)      # définition vide : rien à afficher, pas une absence
            elif n.tag in self.defs and nom:
                if n.tag == 'include' and any(e.tag == 'param' for e in n.enf) and not any(e.tag == 'definition' for e in n.enf):
                    self.signaler('include', nom, f, n.ligne, '<param> sans <definition> : Kodi ignore cet include'); continue
                l = self.defs[n.tag].setdefault(nom, [])
                if cond or all(c for *_, c in l): l.append((n, f, cond))

    def lire_modeles(self):
        """Fichiers pas encore générés : leurs noms viennent des modèles ({x} = n'importe quoi)."""
        if pre := self.profil.prefixe(self.genere_absent): self.motifs['include'].append(re.compile(re.escape(pre)))
        self.notes.append('fichiers générés absents (%s) : noms admis d\'après les modèles du skin' % ', '.join(sorted(set(self.genere_absent))))
        for p in self.profil.modeles(self.d):
            t = open(p, encoding='utf-8', errors='replace').read()
            for tag, nom in re.findall(r'<(include|variable|expression|constant)\s[^>]*?\bname=\\?"([^"\\]+)', t):
                if len(re.sub(r'\{[^{}]*\}|\W|_', '', nom)) < 3: continue        # « {nom} » seul admettrait n'importe quoi
                self.motifs[tag].append(re.compile('.*'.join(re.escape(x) for x in re.split(r'\{[^{}]*\}', nom)) + r'\Z'))

    def connu(self, genre, nom):
        return nom in self.defs[genre] or nom in self.flous or any(m.match(nom) for m in self.motifs[genre])

    # ---- contrôles élémentaires
    def condition(self, brut, f, l, via=''):
        """Contrôle une condition ; renvoie sa valeur constante (True, False, None). Une condition refusée par Kodi vaut False."""
        def exp(nom):
            if not DYN.search(nom) and not self.connu('expression', nom): self.signaler('expression', nom, f, l, via)
            return '[$' + nom.replace('[', '(').replace(']', ')') + ']'
        s = remplacer(brut, 'EXP', exp)
        s = remplacer(s, 'PARAM', lambda v: P)          # reste d'un paramètre résolu plus loin (contenu <nested/>)
        if P in re.sub(r'\([^()]*\)', '', re.sub(r'\([^()]*\)', '', s)):      # le paramètre peut contenir « ! », « A + B »… : seul l'équilibre est jugé
            if P + '[' not in s.replace(' ', '') and s.count('[') != s.count(']'): self.signaler('condition', brut.strip().replace(P, '?')[:300], f, l, ('crochets non équilibrés ' + via).strip())
            return None
        s = remplacer(s, 'NUMBER', lambda v: v)
        base = remplacer(s, 'LOCALIZE', lambda v: '0')
        if not base.strip(): return False
        if e := syntaxe(base):
            self.signaler('condition', brut.strip().replace(P, '?')[:300], f, l, (e + ' ' + via).strip()); return False
        if base != s:
            for po, langue in zip(self.po, ('anglais', 'français')):
                if e := syntaxe(remplacer(s, 'LOCALIZE', lambda v: po.get(int(v), 'x') if v.isdigit() else 'x')):
                    self.signaler('condition', brut.strip()[:300], f, l, '%s à cause du texte %s d\'un $LOCALIZE' % (e, langue))
        return valeur(base, self.feuille)

    def feuille(self, j):
        if j[0] == '$': return self.valeur_exp(j[1:])
        return {'true': True, 'yes': True, 'false': False, 'no': False}.get(j.lower())

    def valeur_exp(self, nom, pile=()):
        l = self.defs['expression'].get(nom, [])
        if len(l) != 1 or nom in pile: return None
        s = remplacer(l[0][0].texte or '', 'EXP', lambda v: '[$' + v + ']')
        if '$LOCALIZE' in s or not s.strip() or syntaxe(s): return None
        return valeur(s, lambda j: self.valeur_exp(j[1:], pile + (nom,)) if j[0] == '$' else self.feuille(j))

    def references(self, s, f, l, via='', cond=False):
        if '$' in s:
            for mot, genre in (('VAR', 'variable'), ('ESCVAR', 'variable'), ('EXP', 'expression'), ('LOCALIZE', 'texte'), ('PARAM', ''), ('INFO', ''), ('ESCINFO', '')):
                for r in refs(s, mot):
                    if r is None:
                        self.signaler('condition', s.strip().replace(P, '?')[:300], f, l, 'crochet de $%s[ jamais fermé' % mot); continue
                    if not genre: continue
                    nom = r.split(',')[0] if genre == 'variable' else r
                    if DYN.search(nom): continue
                    if genre == 'texte':
                        if nom.strip().isdigit(): self.texte(int(nom), '$LOCALIZE[%s]' % nom, f, l, via)
                    elif not self.connu(genre, nom): self.signaler(genre, nom, f, l, via)
        if 'special://skin/' in s and not cond:          # dans une condition, un chemin est comparé, pas ouvert
            for m in re.finditer(r'special://skin/([^,"|?<>\]\[$\x01{&*]*)(.?)', s):
                self.fichier_skin(m[1], m[2], f, l, via)
        if '[COLOR' in s:
            for c in re.findall(r'\[COLOR[ =]([^\]\[$\x01]+)\]', s): self.couleur(c, f, l, via)

    def fichier_skin(self, ch, suite, f, l, via):
        if suite and suite in ',$\x01{*': return                     # chemin dynamique (y compris préfixe d'un $INFO)
        ch = ch.strip().rstrip('/')
        for essai in (ch, re.sub(r'\)+[^/)]*$', '', ch), ch.split(' ')[0]):
            if os.path.exists(os.path.join(self.d, essai)): return
        if not self.genere(ch): self.signaler('fichier', 'special://skin/' + (ch if '(' in ch else ch.rstrip('/)')), f, l, via)

    def couleur(self, s, f, l, via=''):
        s = s.strip().lstrip('= ')
        if m := re.fullmatch(r'\$(?:ESC)?VAR\[([^,\[\]$\x01]+)\]', s): self.employer(m[1], 'couleur'); return
        if not s or DYN.search(s) or s in self.couleurs or s in self.flous or re.fullmatch(r'(0x)?[0-9a-fA-F]{1,8}', s): return
        self.signaler('couleur', s, f, l, via)

    def image(self, s, f, l, via='', dossier=False):
        s = s.strip()
        if m := re.fullmatch(r'\$(?:ESC)?VAR\[([^,\[\]$\x01]+)\]', s): self.employer(m[1], 'image'); return
        if not s or s == '-' or s in self.profil.neutres or DYN.search(s) or '://' in s or s.startswith('/') or not self.images_ok: return
        n = s.replace('\\', '/').rstrip('/')
        if n.lower() in self.images or n.lower() in self.dossiers or os.path.exists(os.path.join(self.d, 'media', n)): return
        self.signaler('texture', s, f, l, via)

    def employer(self, var, genre):
        """La variable sert d'image ou de couleur : ses valeurs sont contrôlées comme telles."""
        if (var, genre) in self.vus: return
        self.vus.add((var, genre))
        for n, f, _ in self.defs['variable'].get(var, []):
            for v in n.enf:
                if v.tag == 'value' and v.texte:
                    (self.image if genre == 'image' else self.couleur)(v.texte, f, v.ligne, 'valeur de la variable ' + var)

    def constante(self, s, f, l, via=''):
        for v in s.split(','):
            if NOMBRE.fullmatch(v) or DYN.search(v) or v.strip().lower() in VRAIFAUX or self.connu('constant', v): continue
            self.signaler('constante', v.strip(), f, l, via)

    def element(self, n, at, texte, f, via):
        """Contrôles propres à un élément, attributs et texte déjà résolus."""
        t = n.tag
        if t not in ('param', 'include'):
            for a, v in at.items(): self.references(v, f, n.ligne, via, a == 'condition')
            if texte: self.references(texte, f, n.ligne, via, t in COND_NOEUDS or t == 'expression')
        if 'condition' in at and t != 'include': self.condition(at['condition'], f, n.ligne, via)
        if t in COND_NOEUDS:
            if texte and texte.strip(): self.condition(texte, f, n.ligne, via)
        if t in CONST_NOEUDS and texte is not None: self.constante(texte, f, n.ligne, via)
        elif t in CONST_ATTRS_TAGS:
            diffuse = (at.get('effect') or at.get('type') or '').lower() == 'fadediffuse'
            for a in sorted(CONST_ATTRS & at.keys()): (self.couleur if diffuse and a in ('start', 'end') else self.constante)(at[a], f, n.ligne, via)
        if t in TEXTURES:
            if texte: self.image(texte, f, n.ligne, via)
            for a in ('diffuse', 'fallback'):
                if at.get(a): self.image(at[a], f, n.ligne, via)
        elif t == 'imagepath' and texte: self.image(texte, f, n.ligne, via)
        if t in COULEURS and texte: self.couleur(texte, f, n.ligne, via)
        if at.get('colordiffuse'): self.couleur(at['colordiffuse'], f, n.ligne, via)
        if t in ('label', 'label2', 'altlabel', 'hinttext', 'property') and texte and re.fullmatch(r'\s*31\d\d\d\s*', texte):
            self.texte(int(texte), texte.strip(), f, n.ligne, via)
        if t == 'font' and texte: self.police_appelee(texte.strip(), f, n.ligne, via)

    def police_appelee(self, s, f, l, via):
        if s in ('', '-') or DYN.search(s) or not self.polices or s in self.flous: return
        manque = [j for j, noms in self.polices.items() if s.lower() not in noms]
        if manque: self.signaler('police', s, f, l, ('absente du jeu « %s » ' % ' », « '.join(manque) + via).strip())

    # ---- passe dépliée
    def voir(self, n, par, f, via):
        """Déplie un élément comme Kodi ; par = paramètres de l'include en cours (None : hors include, $PARAM laissé tel quel)."""
        res = (lambda s: s) if par is None else (lambda s: remplacer(s, 'PARAM', lambda p: par.get(p, '')) if '$PARAM[' in s else s)
        if n.tag == 'nested': return
        if n.tag == 'include': return self.voir_include(n, par, res, f, via)
        at = {a: res(v) for a, v in n.at.items()} if n.at else {}
        texte = None if n.texte is None else res(n.texte)
        self.element(n, at, texte, f, via)
        vis = [e for e in n.enf if e.tag == 'visible' and e.texte is not None]
        if len(vis) > 1:
            t = [res(e.texte).strip() for e in vis]
            if not all(t) and any(t):
                i = t.index(''); self.signaler('condition', vis[i].texte.strip()[:300], f, vis[i].ligne, ('Misplaced ] : <visible> vide à côté d\'un autre ' + via).strip())
        for e in n.enf: self.voir(e, par, f, via)

    def voir_include(self, n, par, res, f, via):
        if 'condition' in n.at and self.condition(res(n.at['condition']), f, n.ligne, via) is False: return
        nom = n.at.get('content')
        nom = (res(nom) if nom is not None else res(n.texte or '')).strip()
        defs = self.defs['include'].get(nom)
        if not defs:
            if nom and not n.at.get('file') and not DYN.search(nom) and not self.connu('include', nom): self.signaler('include', nom, f, n.ligne, via)
            return
        args = {}
        if 'content' in n.at:
            for p in n.enf:
                if p.tag != 'param' or not p.at.get('name'): continue
                brut = p.at['value'] if 'value' in p.at else p.texte
                if brut is None: v = ''
                else:
                    v = res(brut)
                    m = re.fullmatch(r'\$PARAM\[([^\[\]]*)\]', brut)
                    if par is not None and m and m[1] not in par: continue        # paramètre non transmis : la valeur par défaut s'applique
                args.setdefault(res(p.at['name']), v)
        for d, df, _ in defs:
            corps, defaut, noms, imbrique = self.preparer(d)
            tous = {k: args.get(k, defaut.get(k)) for k in noms}
            cle = (id(d), tuple(tous[k] for k in noms))
            if imbrique:
                for e in n.enf:
                    if e.tag != 'param': self.voir(e, par, f, via)
            if cle in self.vus: continue
            self.vus.add(cle)
            tous = {k: v for k, v in tous.items() if v is not None}
            for e in corps: self.voir(e, tous, df, 'include %s appelé par %s:%d' % (nom, f, n.ligne))

    def preparer(self, d, memo={}):
        r = memo.get(id(d))
        if r is None or r[0] is not d:
            corps = next((e.enf for e in d.enf if e.tag == 'definition'), d.enf)
            defaut = {}
            for p in d.enf:
                if p.tag == 'param' and p.at.get('name'): defaut.setdefault(p.at['name'], p.at.get('default', p.texte or ''))
            noms = set()
            for c in corps:
                for e in self.parcours(c):
                    for s in list(e.at.values()) + [e.texte or '']:
                        if '$PARAM[' in s: noms |= {x for x in refs(s, 'PARAM') if x}
            r = memo[id(d)] = (d, corps, defaut, sorted(noms), any(c.tag == 'nested' or any(x.tag == 'nested' for x in c.enf) for c in corps))
        return r[1:]

    # ---- polices
    def lire_polices(self):
        r = self.arbres.get(self.r + '/Font.xml')
        if r is None: return
        for fs in r.enf:
            if fs.tag != 'fontset': continue
            self._collecte(fs, None, self.r + '/Font.xml', self.polices.setdefault(fs.at.get('id', '?'), set()))

    def _collecte(self, n, par, f, noms):
        """Noms des polices d'un jeu, includes dépliés, et fichiers de police absents."""
        res = (lambda s: s) if par is None else (lambda s: remplacer(s, 'PARAM', lambda p: par.get(p, '')))
        if n.tag == 'include':
            nom = res(n.at.get('content', n.texte or '')).strip()
            if nom and not self.connu('include', nom): self.signaler('include', nom, f, n.ligne)
            for d, df, _ in self.defs['include'].get(nom, []):
                corps, defaut, _, _ = self.preparer(d)
                args = {}
                for p in n.enf:
                    if p.tag == 'param' and p.at.get('name'):
                        b = p.at.get('value', p.texte or ''); m = re.fullmatch(r'\$PARAM\[([^\[\]]*)\]', b)
                        if not (par is not None and m and m[1] not in par): args.setdefault(p.at['name'], res(b))
                for e in corps: self._collecte(e, {**defaut, **args}, df, noms)
            return
        if n.tag == 'font':
            ch = {e.tag: (res(e.texte or '').strip(), e.ligne) for e in n.enf}
            if 'name' in ch: noms.add(ch['name'][0].lower())
            fic, l = ch.get('filename', ('', n.ligne))
            if fic and '://' not in fic and not DYN.search(fic) and fic.lower() not in POLICES_KODI and not os.path.isfile(os.path.join(self.d, 'fonts', fic)):
                self.signaler('police', 'fonts/' + fic, f, l, 'fichier de police absent (police %s)' % ch.get('name', ('?',))[0])
            return
        for e in n.enf: self._collecte(e, par, f, noms)

    # ---- déroulé
    def controler(self):
        self.lire_polices()
        fenetres = [(f, r) for f, r in self.arbres.items() if f.startswith(self.r + '/') and r.tag != 'includes' and f != self.r + '/Font.xml']
        inconnu = lambda s: remplacer(s, 'PARAM', lambda p: P)
        # passe 1 : tout ce qui est chargé, paramètres inconnus
        for f, r in self.arbres.items():
            if not (f in self.charges or f.startswith(self.r + '/') and r.tag != 'includes') or f == self.r + '/Font.xml': continue
            for n in self.parcours(r):
                at, texte = {a: inconnu(v) for a, v in n.at.items()}, None if n.texte is None else inconnu(n.texte)
                self.element(n, at, texte, f, '')
                if n.tag in ('param', 'include', 'expression'):
                    for v in list(at.values()) + [texte or '']: self.references(v, f, n.ligne, '', n.tag == 'expression')
                if n.tag == 'expression' and texte: self.condition(texte, f, n.ligne, 'expression ' + n.at.get('name', '?'))
                if n.tag == 'include' and 'name' not in n.at and not n.at.get('file'):
                    nom = at.get('content', texte or '').strip()
                    if nom and not DYN.search(nom) and not self.connu('include', nom): self.signaler('include', nom, f, n.ligne)
                    if 'condition' in at: self.condition(at['condition'], f, n.ligne)
                if f == self.r + '/Timers.xml' and n.tag in ('start', 'stop') and texte: self.condition(texte, f, n.ligne)
        # passe 2 : fenêtres dépliées
        for f, r in fenetres: self.voir(r, None, f, '')
        for l in self.defs['default'].values():
            for n, f, _ in l:
                for e in n.enf: self.voir(e, None, f, '')
        # modèles et raccourcis du skin : noms littéraux seulement
        for p in self.profil.modeles(self.d):
            f = os.path.relpath(p, self.d); t = open(p, encoding='utf-8', errors='replace').read()
            if p.endswith('.json'):
                try: json.loads(t)
                except ValueError as e: self.signaler('xml', 'JSON mal formé : %s' % getattr(e, 'msg', e), f, getattr(e, 'lineno', 1))
            for i, ligne in enumerate(t.split('\n'), 1):
                self.references(inconnu(ligne.replace('\\"', '"').replace('&quot;', '"')), f, i)
                for nom in re.findall(r'<include\s[^>]*?\bcontent=\\?"([^"\\]+)', ligne):
                    if not DYN.search(nom) and not self.connu('include', nom): self.signaler('include', nom, f, i)
        return self


def comparer(s, ref):
    """Défauts de s absents de ref (ou plus nombreux dans le même fichier), défauts connus, défauts disparus."""
    neufs = []
    for k, d in s.defauts.items():
        avant = len(ref.defauts[k]['lignes']) if ref and k in ref.defauts else 0
        if len(d['lignes']) > avant:
            neufs.append({**d, 'detail': ('%s (%d occurrences, %d dans la référence)' % (d['detail'], len(d['lignes']), avant)).strip()} if avant else d)
    vus = {(d['type'], d['quoi'], d['fichier']) for d in neufs}
    return neufs, [d for k, d in s.defauts.items() if k not in vus], [d for k, d in ref.defauts.items() if k not in s.defauts] if ref else []


def main(profil=None, nom='Kodi', argv=None):
    a = argparse.ArgumentParser(description='Contrôle statique d\'une copie du skin %s (lecture seule). Code 0 : rien (de nouveau) ; 1 : défaut(s) ; 2 : erreur d\'usage.' % nom)
    a.add_argument('dossier', help='dossier du skin (contient addon.xml)')
    a.add_argument('--reference', metavar='DOSSIER', help='seuls les défauts absents de cette copie comptent')
    a.add_argument('--json', action='store_true')
    o = a.parse_args(argv)
    try:
        s = Skin(o.dossier, profil).controler(); ref = Skin(o.reference, profil).controler() if o.reference else None
    except OSError as e:
        print('ERREUR : %s' % e, file=sys.stderr); return 2
    tri = lambda l: sorted(l, key=lambda d: (d['type'], d['fichier'], d['ligne'], d['quoi']))
    neufs, connus, disparus = map(tri, comparer(s, ref))
    infos = tri(d for k, d in s.infos.items() if not ref or k not in ref.infos)
    if o.json:
        print(json.dumps({'skin': s.d, 'version': s.version, 'reference': ref and {'skin': ref.d, 'version': ref.version, 'total': len(ref.defauts)},
                          'total': len(s.defauts), 'nouveaux': neufs, 'connus': connus, 'disparus': disparus, 'infos': infos, 'notes': s.notes},
                         ensure_ascii=False, indent=1))
    else:
        for d in neufs:
            print('%-10s %s:%s  %s%s' % (d['type'], d['fichier'], ','.join(map(str, d['lignes'][:6])), d['quoi'], '  (%s)' % d['detail'] if d['detail'] else ''))
        for n in s.notes: print('note : ' + n)
        if infos: print('info : %d texte(s) appelé(s) ajouté(s) après Kodi 21, vides sur Kodi 21 (détail : --json)' % len(infos))
        if ref is None: print('%s %s : %d défaut(s)' % (nom, s.version, len(neufs)))
        else: print('%s %s contre référence %s : %d défaut(s) nouveau(x), %d déjà dans la référence, %d disparu(s)'
                    % (nom, s.version, ref.version, len(neufs), len(connus), len(disparus)))
    return 1 if neufs else 0


if __name__ == '__main__':
    sys.exit(main())
