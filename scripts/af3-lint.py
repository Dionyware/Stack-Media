#!/usr/bin/env python3
"""af3-lint.py : contrôle statique d'une copie d'Arctic Fuse 3, AVANT de poser un correctif (idée 12, 27/12/2026). LECTURE SEULE.

usage : af3-lint.py DOSSIER_DU_SKIN [--reference DOSSIER] [--json]

  DOSSIER_DU_SKIN   dossier de skin.arctic.fuse.3 (celui qui contient addon.xml et 1080i/)
  --reference       autre copie du skin (même version, d'origine) : seuls les défauts absents de la référence comptent
  --json            résultat en JSON : total, nouveaux, connus, disparus, infos, notes

Code de sortie : 0 = rien à signaler (ou rien de NOUVEAU avec --reference) ; 1 = défaut(s) ; 2 = usage ou dossier illisible.

Ici : les seules particularités d'AF3 (Skin Variables). Règles, types de défaut et méthode : skin_lint.py.
"""
import glob, json, os, re, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))     # python3 -I retire le dossier du script
import skin_lint


class ArcticFuse3(skin_lint.Profil):
    neutres = {'noop'}
    # écrits sur la box par script.skinvariables : absents d'une copie neuve de GitHub
    genere = re.compile(r'script-skin(variables|viewtypes|shortcuts)', re.I)

    def prefixe(self, absents):
        # menus et rangées de l'accueil ; script-skinvariables-skinusers.xml, lui, ne fait que renvoyer vers eux
        return 'skinvariables-' if any('generator-includes' in a for a in absents) else None

    def modeles(self, dossier):
        return sorted(p for e in ('xml', 'xmltemplate', 'json') for p in glob.glob(glob.escape(dossier) + '/shortcuts/**/*.' + e, recursive=True))

    def noms_generes(self, dossier):
        """Vues : AF3 livre une ébauche de script-skinviewtypes-includes.xml, remplacée au premier démarrage d'après skinviewtypes.json.
        Constantes calculées (largeurs du menu, depuis AF3 3.8) : clé « consts » de skinvariables-generator.json."""
        def lire(nom):
            try:
                v = json.load(open(os.path.join(dossier, 'shortcuts', nom), encoding='utf-8'))
                return v if isinstance(v, dict) else {}
            except (OSError, ValueError):
                return {}
        v = lire('skinviewtypes.json')
        return ([('expression', '%s_%s%s' % (v.get('prefix'), n, s)) for n in v.get('viewtypes') or () for s in ('', '_Include')]
                + [('constant', n) for n in lire('skinvariables-generator.json').get('consts') or ()])


if __name__ == '__main__':
    sys.exit(skin_lint.main(ArcticFuse3(), 'AF3'))
