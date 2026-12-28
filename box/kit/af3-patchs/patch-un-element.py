#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""« 1 élément » au lieu de « 1 éléments » (28/12/2026) : AF3 colle toujours le mot au pluriel (#31022) derrière le nombre. Pied des listes
(Includes_Labels.xml, Label_Scrollbar_NumItems), de la recherche (Includes_Search.xml) et des rangées (Includes_Hubs.xml, deux endroits). Marqueur UN-ELEMENT ; idempotent ; retour à l'octet près.
usage : patch-un-element.py appliquer|retour|verifier DOSSIER_1080i | Includes_Labels.xml Includes_Search.xml Includes_Hubs.xml"""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'design-tv', 'patchs'))
from tvlib import Ancre, Perso, lancer

M = '<!-- UN-ELEMENT -->'
VAR = re.compile(r'(    <variable name="Label_Scrollbar_NumItems">\n)(.*?)(    </variable>\n)', re.S)
LIGNE = re.compile(r'<value condition="(Control\.IsVisible\(\d+\))">\$INFO\[Container\((\d+)\)\.NumItems,, \$LOCALIZE\[31022\]\]</value>')
NEUVE = re.compile(r'        <value condition="[^"\n]*">1 élément</value>' + M + r'\n')
PIED = re.compile(r'( *)<include content="Furniture_Footer_Left_Label">\n( *)<param name="visible">([^<\n]*)</param>\n'
                  r' *<param name="label">\$INFO\[Container\(\$PARAM\[id\]\)\.NumItems,, \$LOCALIZE\[31022\]\]</param>\n *</include>\n')
AJOUT = re.compile(r' *<include content="Furniture_Footer_Left_Label">' + M + r'\n.*?</include>\n', re.S)
# La plupart des vues (50x) passent par la valeur par défaut : une condition de plus, juste avant elle.
REPLI = '        <value>$INFO[Container.NumItems,, $LOCALIZE[31022]]</value>\n'
REPLI_1 = '        <value condition="Integer.IsEqual(Container.NumItems,1)">1 élément</value>' + M + '\n'
PLUS = ' + !Integer.IsEqual(Container($PARAM[id]).NumItems,1)'


def labels(t):
    v = VAR.search(t)
    n = LIGNE.findall(v.group(2)) if v else []
    if not n: raise Ancre('Label_Scrollbar_NumItems : lignes attendues introuvables')
    un = ''.join('        <value condition="%s + Integer.IsEqual(Container(%s).NumItems,1)">1 élément</value>%s\n' % (c, i, M) for c, i in n)
    corps = un + v.group(2)
    if corps.count(REPLI) != 1: raise Ancre('Label_Scrollbar_NumItems : valeur par défaut introuvable')
    corps = corps.replace(REPLI, REPLI_1 + REPLI)
    return t[:v.start(2)] + corps + t[v.end(2):]


def recherche(t):
    def deux(m):
        return ('<value condition="%s + Integer.IsEqual(Container(%s).NumItems,1)">1 élément</value>%s\n        ' % (m.group(1), m.group(2), M)) + m.group(0)
    n, k = LIGNE.subn(deux, t)
    if k != 3: raise Ancre('recherche : %d ligne(s) (3 attendues)' % k)
    return n


def hubs(t):
    if len(PIED.findall(t)) != 2: raise Ancre('pied des rangées : %d endroit(s) (2 attendus)' % len(PIED.findall(t)))
    def deux(m):
        a, b, c = m.groups()
        un = ('%s<include content="Furniture_Footer_Left_Label">%s\n%s<param name="visible">[%s] + Integer.IsEqual(Container($PARAM[id]).NumItems,1)</param>\n'
              '%s<param name="label">1 élément</param>\n%s</include>\n' % (a, M, b, c, b, a))
        return m.group(0).replace('>%s</param>' % c, '>[%s]%s</param>' % (c, PLUS), 1) + un
    return PIED.sub(deux, t)


def hubs_retour(t):
    return re.sub(r'>\[([^<\n]*)\]' + re.escape(PLUS) + '</param>', r'>\1</param>', AJOUT.sub('', t))


FICHIERS = {'Includes_Labels.xml': [Perso('pied des listes', lambda t: labels(NEUVE.sub('', t)), lambda t: NEUVE.sub('', t), lambda t: REPLI_1 in t)],
            'Includes_Search.xml': [Perso('pied de la recherche', recherche, lambda t: NEUVE.sub('', t), lambda t: M in t)],
            'Includes_Hubs.xml': [Perso('pied des rangées', hubs, hubs_retour, lambda t: M in t)]}
if __name__ == '__main__':
    lancer(FICHIERS)
