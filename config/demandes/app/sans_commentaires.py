"""vague 3, lot 8 (poids à l'ouverture, 26/12/2026) : retire les commentaires d'un script avant de le mettre dans paquet.js / paquet_suite.js.
Les fichiers sur le disque ne changent pas (servis seuls, ils gardent leurs commentaires) ; seul l'assemblage en mémoire est plus léger
(environ 25 Ko compressés de moins au premier chargement).
- Lecture caractère par caractère : chaînes '…' "…", gabarits `…${…}…` (imbriqués), expressions régulières /…/ (classes […] comprises),
  commentaires // et /* */ ; rien n'est touché dans une chaîne ou une expression régulière ; dans un gabarit qui est une feuille de style
  (« sélecteur { propriété: valeur; } »), seuls ses commentaires CSS partent (/* … */ en début de ligne ou après { ; }, sans ` ni $).
- Hors chaîne et hors gabarit, les lignes vides et l'indentation partent aussi (un retour à la ligne est gardé là où il y en avait un :
  l'insertion automatique des « ; » ne change pas ; un commentaire sur une seule ligne devient une espace).
- Au moindre doute (chaîne, gabarit, commentaire ou expression non fermés), le fichier est rendu TEL QUEL.
Essai : scripts/tests/pwa-poids-20261226-tests.py (compare, pour chaque script de la page, les jetons avant / après avec l'analyseur de node).
Stdlib seule."""
import re

_ESP = re.compile(r"[ \t\r\n\f\v\u00a0\ufeff\u2028\u2029]+")
_MOT = re.compile(r"[A-Za-z0-9_$\u0080-\uffff]+")
# après ces mots, un « / » ouvre une expression régulière (sinon, après un nom ou un nombre, c'est une division)
# commentaire CSS dans un gabarit de style : « /* … */ » en début de ligne ou après une déclaration ({ ; } ou espace), sans ` ni $ dedans
_CSS_COM = re.compile(r"(?<=[\s;{}`])/\*[^`$]*?\*/")
_CSS = re.compile(r"[{;]\s*[a-z-]+\s*:[^;{}]*[;}]")


def _css(t):
    """morceau de gabarit (` … ` ou entre ${ }) : ses commentaires CSS partent s'il ressemble à une feuille de style (sélecteur { propriété: valeur; })."""
    if "/*" not in t or not _CSS.search(t):
        return t
    return _CSS_COM.sub("", t)


_MOTS_RE = {"return", "typeof", "instanceof", "in", "of", "new", "delete", "void", "throw", "case", "do", "else", "yield", "await"}


class _Doute(Exception):
    pass


def _chaine(s, i, q):
    """s[i] est le guillemet q ; rend l'indice juste après la chaîne."""
    n = len(s)
    i += 1
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == q:
            return i + 1
        if c == "\n":
            raise _Doute("chaîne non fermée")
        i += 1
    raise _Doute("chaîne non fermée")


def _gabarit(s, i):
    """i : juste après « ` » ou après le « } » d'un ${…} ; rend (indice après « ` » ou après « ${ », True si « ${ »)."""
    n = len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "`":
            return i + 1, False
        if c == "$" and i + 1 < n and s[i + 1] == "{":
            return i + 2, True
        i += 1
    raise _Doute("gabarit non fermé")


def _regex(s, i):
    """s[i] == "/" ouvrant une expression régulière ; rend l'indice après ses drapeaux."""
    n = len(s)
    i += 1
    classe = False
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "\n":
            raise _Doute("expression non fermée")
        if classe:
            if c == "]":
                classe = False
        elif c == "[":
            classe = True
        elif c == "/":
            i += 1
            while i < n and (s[i].isalnum() or s[i] in "_$"):
                i += 1
            return i
        i += 1
    raise _Doute("expression non fermée")


def _retirer(s):
    out = []
    n = len(s)
    i = 0
    prec = None          # dernier jeton significatif : ("p", ponctuation) ou ("m", mot)
    acc = 0              # profondeur des accolades
    pile = []            # profondeur des accolades à l'ouverture de chaque ${ … } d'un gabarit

    def rogner():
        if out and not out[-1].strip(" \t\r\n\f\v"):
            out[-1] = out[-1].rstrip(" \t")
    while i < n:
        c = s[i]
        m = _ESP.match(s, i)
        if m:
            w = m.group(0)
            # hors chaîne et hors gabarit, seul compte « un retour à la ligne ou non » (insertion automatique des « ; ») : un seul suffit,
            # sans l'indentation qui suit
            out.append("\n" if ("\n" in w or "\u2028" in w or "\u2029" in w) else w)
            i = m.end()
            continue
        d = s[i + 1] if i + 1 < n else ""
        if c == "/" and d == "/":
            j = s.find("\n", i)
            j = n if j < 0 else j
            rogner()
            i = j
            continue
        if c == "/" and d == "*":
            j = s.find("*/", i + 2)
            if j < 0:
                raise _Doute("commentaire non fermé")
            k = s.count("\n", i, j)
            if k:
                rogner()
            out.append("\n" if k else " ")
            i = j + 2
            continue
        if c in "'\"":
            j = _chaine(s, i, c)
            out.append(s[i:j])
            i = j
            prec = ("m", "chaine")
            continue
        if c == "`":
            j, expr = _gabarit(s, i + 1)
            out.append(_css(s[i:j]))
            i = j
            if expr:
                pile.append(acc)
                prec = ("p", "{")
            else:
                prec = ("m", "gabarit")
            continue
        if c == "}" and pile and acc == pile[-1]:
            pile.pop()
            j, expr = _gabarit(s, i + 1)
            out.append(_css(s[i:j]))
            i = j
            if expr:
                pile.append(acc)
                prec = ("p", "{")
            else:
                prec = ("m", "gabarit")
            continue
        if c == "/":
            regex = prec is None or (prec[0] == "p" and prec[1] not in ")]}") or (prec[0] == "m" and prec[1] in _MOTS_RE)
            if regex:
                j = _regex(s, i)
                out.append(s[i:j])
                i = j
                prec = ("m", "regex")
                continue
            out.append(c)
            i += 1
            prec = ("p", "/")
            continue
        m = _MOT.match(s, i)
        if m:
            out.append(m.group(0))
            i = m.end()
            prec = ("m", m.group(0))
            continue
        if c == "{":
            acc += 1
        elif c == "}":
            acc -= 1
        out.append(c)
        i += 1
        prec = ("p", c)
    if pile:
        raise _Doute("gabarit non fermé")
    return "".join(out)


def nettoyer(b):
    """octets d'un script -> mêmes octets sans commentaires ; en cas de doute (ou si ce n'est pas de l'UTF-8), l'original."""
    try:
        s = b.decode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        return b
    try:
        return _retirer(s).encode("utf-8")
    except (_Doute, IndexError):
        return b
