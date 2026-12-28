#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Disque débranché signalé dans Arctic Fuse 3 (moonlight/disques, 28/12/2026).
Un titre de la bibliothèque rangé sous /var/media/<disque>/ dont le disque n'est pas là :
1. Includes_Layouts.xml : pastille « Débranché » en haut à droite des affiches et des vignettes, à la place et à la taille de la pastille de disponibilité ;
2. Includes_Labels.xml  : le bouton de la fiche dit « Brancher <nom> » au lieu de « Lire » ;
3. Includes_Actions.xml : ce bouton ouvre un message clair (plugin.video.mes.disques) au lieu d'une erreur de fichier. Placé APRÈS le secours (PC éteint :
   le titre peut encore venir d'ailleurs) et AVANT la séance (pas de bande-annonce pour un film qu'on ne peut pas lire).
Les propriétés Window(Home).Property(MesDisques.*) sont tenues par le service de l'add-on. Add-on absent ou arrêté : propriétés vides, le skin d'origine.
Schéma de comparaison au chemin repris de Moonlight (Skolven) 4.1.1, skin.moonlight/xml/Variables.xml (LumAwayNameVar), réécrit : on teste les disques
PRÉSENTS, donc aucun plafond d'absents ; seuls les noms affichés sont limités à six.
Marqueurs DISQUE-ABSENT ; idempotent ; retour à l'octet près ; ancre douteuse = arrêt sans rien écrire (code 2).
usage : patch-disque-absent.py appliquer|retour|verifier Includes_Layouts.xml Includes_Actions.xml Includes_Labels.xml (copies locales)"""
import sys, xml.dom.minidom

P = 'Window(Home).Property(MesDisques.%s)'
F = 'ListItem.FileNameAndPath'
DEB, FIN = '<!-- DISQUE-ABSENT:debut -->', '<!-- DISQUE-ABSENT:fin -->'
COND = ('String.StartsWith(%s,/var/media/) + String.IsEqual(%s,1) + !String.IsEqual(Window(Home).Property(secours.actif),1)' % (F, P % 'Suivi')
        + ''.join(' + !String.StartsWith(%s,%s)' % (F, P % 'Present%d' % i) for i in range(1, 7)))
NOMS = ''.join('        <value condition="String.StartsWith(%s,%s)">$INFO[%s]</value>\n' % (F, P % 'Absent%d' % i, P % 'Nom%d' % i) for i in range(1, 7))
DEFS = ('    ' + DEB + '\n    <expression name="Exp_DisqueAbsent">[' + COND + ']</expression>\n'
        '    <variable name="Label_DisqueAbsent">\n' + NOMS + '        <value>le disque</value>\n    </variable>\n'
        '''    <include name="Object_DisqueAbsentBadge">
        <definition>
            <control type="group">
                <right>8</right>
                <top>8</top>
                <width>124</width>
                <height>24</height>
                <visible>$EXP[Exp_DisqueAbsent]</visible>
                <control type="image">
                    <texture colordiffuse="E6101012" border="20">common/menu.png</texture>
                </control>
                <control type="label">
                    <left>6</left>
                    <right>6</right>
                    <font>font_hint_bold</font>
                    <textcolor>FFFFFFFF</textcolor>
                    <align>center</align>
                    <aligny>center</aligny>
                    <scroll>false</scroll>
                    <label>Débranché</label>
                </control>
            </control>
        </definition>
    </include>
''' '    ' + FIN + '\n')
A_DEFS = '    <include name="Object_DispoBadge">\n'                      # la première définition suit : une seule attendue
A_APPEL = '<include content="Object_DispoBadge" /><!-- DISPO-BADGE-APPEL:fin -->\n'
APPEL = '                    ' + DEB + '<include content="Object_DisqueAbsentBadge" />' + FIN + '\n'
A_ACTION = '    <variable name="Action_DialogInfo_PlayMedia">\n'
SECOURS = '        <!-- SECOURS:fin -->\n'
ACTION = ('        ' + DEB + '\n        <value condition="$EXP[Exp_DisqueAbsent]">RunPlugin(plugin://plugin.video.mes.disques/?action=brancher&amp;dbtype=$INFO[ListItem.DBType]'
          '&amp;dbid=$INFO[ListItem.DBID])</value>\n        ' + FIN + '\n')
A_LABEL = '    <variable name="Label_DialogInfo_PlayButton">\n'
LABEL = '        ' + DEB + '\n        <value condition="$EXP[Exp_DisqueAbsent]">Brancher $VAR[Label_DisqueAbsent]</value>\n        ' + FIN + '\n'


class Ancre(Exception):
    pass


def une(t, a, n=1):
    if t.count(a) != n: raise Ancre('ancre « %s » trouvée %d fois (%d attendue)' % (a.strip()[:70], t.count(a), n))


def retour(l, a, b):
    l, a, b = l.replace(DEFS, '').replace(APPEL, ''), a.replace(ACTION, ''), b.replace(LABEL, '')
    if any('DISQUE-ABSENT' in x for x in (l, a, b)): raise Ancre('bloc DISQUE-ABSENT modifié à la main : retour impossible proprement')
    return l, a, b


def appliquer(l, a, b):
    l, a, b = retour(l, a, b)
    une(l, A_DEFS); une(l, A_APPEL, 2); une(a, A_ACTION); une(b, A_LABEL)
    l = l.replace(A_DEFS, DEFS + A_DEFS).replace(A_APPEL, A_APPEL + APPEL)
    k = a.index(A_ACTION) + len(A_ACTION)
    f = a.find(SECOURS, k, a.index('</variable>', k))
    k = f + len(SECOURS) if f >= 0 else k
    return l, a[:k] + ACTION + a[k:], b.replace(A_LABEL, A_LABEL + LABEL)


def etat(l, a, b):
    if not any('DISQUE-ABSENT' in x for x in (l, a, b)): return 'absent'
    try: return 'present' if appliquer(l, a, b) == (l, a, b) else 'absent (incomplet ou déplacé)'
    except Ancre as e: return 'absent (%s)' % e


def main(argv):
    if len(argv) != 5 or argv[1] not in ('appliquer', 'retour', 'verifier'):
        sys.exit('usage : %s appliquer|retour|verifier Includes_Layouts.xml Includes_Actions.xml Includes_Labels.xml' % argv[0])
    av = tuple(open(f, encoding='utf-8', newline='').read() for f in argv[2:])
    if argv[1] == 'verifier': print(etat(*av)); return 0
    try:
        ap = appliquer(*av) if argv[1] == 'appliquer' else retour(*av)
        for t in ap: xml.dom.minidom.parseString(t.encode('utf-8'))
    except Exception as e:
        print('ARRET :', e, "-> rien n'a été écrit", file=sys.stderr); return 2
    for f, x, y in zip(argv[2:], av, ap):
        if x != y: open(f, 'w', encoding='utf-8', newline='').write(y)
    print(argv[1], 'OK' + ('' if ap != av else ' (rien à changer)')); return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
