#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fond noir pur, garde pour AF3 3.8 et suivants (lumiere-20261227, fond-noir).
AF3 3.7.5 : « Flou : désactivé » + fond « Onyx » donne déjà un fond #000000, il n'y a RIEN à corriger (le script le dit et ne change rien).
AF3 3.8.8 : quand le flou est coupé, le skin peint tout l'écran de la couleur du coin haut gauche de l'image du film (include Background_Colour,
appelé dans Background_Blur de Includes_Background.xml) : le fond n'est plus noir. Ce correctif garde cette couleur SAUF si le fond choisi est Onyx.
Sans effet tant que le flou est actif ou que le fond n'est pas Onyx : la condition d'origine est conservée telle quelle, entre crochets.
Ancre : la seule balise <include content="Background_Colour" ...> du fichier, quels que soient ses autres attributs et sa condition.
Marqueur FOND-NOIR ; idempotent ; « retour » rend le fichier à l'octet près ; ancre douteuse = arrêt sans rien écrire (code 2).
usage : patch-fond-noir.py appliquer|retour|verifier Includes_Background.xml (copie locale du fichier de la box)"""
import re, sys, xml.dom.minidom

ONYX = 'special://skin/extras/backgrounds/blur/onyx_blur.jpg'
AJOUT = '] + !Skin.String(Background.Image,%s)' % ONYX
MARQUE = '<!-- FOND-NOIR -->'
BALISE = re.compile(r'<include\b(?=[^>]*\scontent="Background_Colour")[^>]*>')
COND = re.compile(r'(\scondition=")([^"]*)(")')
POSE = re.compile(r'(\scondition=")\[([^"]*)' + re.escape(AJOUT) + r'(")')


class Ancre(Exception):
    pass


def etat(t):
    """« present », « absent » ou « sans-objet » (cette version du skin ne peint pas le fond avec la couleur de l'image)."""
    if MARQUE in t: return 'present'
    return 'absent' if 'Background_Colour' in t else 'sans-objet'


def appliquer(t):
    if etat(t) != 'absent': return t
    b = BALISE.findall(t)
    if len(b) != 1: raise Ancre('appel de Background_Colour trouvé %d fois (1 attendu)' % len(b))
    c = COND.findall(b[0])
    if len(c) != 1 or not c[0][1].strip(): raise Ancre('appel de Background_Colour sans condition')
    n = COND.sub(lambda m: m.group(1) + '[' + m.group(2) + AJOUT + m.group(3), b[0]) + MARQUE
    return t.replace(b[0], n)


def retour(t):
    if MARQUE not in t: return t
    r = BALISE.sub(lambda m: POSE.sub(r'\1\2\3', m.group(0)), t).replace(MARQUE, '')
    if AJOUT in r: raise Ancre('marqueur FOND-NOIR déplacé : retour impossible proprement')
    return r


def main(argv):
    if len(argv) != 3 or argv[1] not in ('appliquer', 'retour', 'verifier'):
        sys.exit('usage : %s appliquer|retour|verifier Includes_Background.xml' % argv[0])
    with open(argv[2], encoding='utf-8', newline='') as f: t = f.read()
    if argv[1] == 'verifier':   # « present » : conforme pour af3-patchs.sh, qu'il y ait eu quelque chose à corriger ou non
        e = etat(t)
        print({'sans-objet': "present (sans objet : cette version d'AF3 n'a pas Background_Colour)"}.get(e, e)); return 0
    try:
        n = appliquer(t) if argv[1] == 'appliquer' else retour(t)
        xml.dom.minidom.parseString(n.encode('utf-8'))
    except Exception as e:
        print('ARRET :', e, "-> rien n'a été écrit", file=sys.stderr); return 2
    if n != t:
        with open(argv[2], 'w', encoding='utf-8', newline='') as f: f.write(n)
    print(argv[1], 'OK' + ('' if n != t else ' (rien à changer)')); return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
