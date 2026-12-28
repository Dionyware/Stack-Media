#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fond noir pur (#000000) d'Arctic Fuse 3 par les réglages du skin (lumiere-20261227, fond-noir). Aucun fichier du skin n'est modifié.
Agit sur le PROFIL KODI CHARGÉ (les réglages d'un skin sont propres à chaque profil).
  --simuler     lecture seule : état actuel et ce qui changerait
  --appliquer   Background.Image = Onyx (#000000), Background.DialogImage = Onyx, flou d'ambiance (TMDbHelper.EnableBlur) coupé, puis ReloadSkin().
                L'état d'avant est gardé dans sauvegardes/fond-noir/avant-<profil>.json.
  --retour      remet l'état d'avant, puis ReloadSkin() ; la copie est renommée (.rendu-<date>)
Le recadrage des logos (TMDbHelper.EnableCrop) n'est pas touché ; le menu du skin, lui, le coupe en même temps que le flou.
Gardes : box CoreELEC, scripts/kodi-ecran-repos.py (aucune lecture, écran au repos), KODI-VERROU, relecture après écriture (écart = état d'avant remis).
Codes : 0 fait ou rien à faire ; 1 échec ; 2 usage ; 75 pas maintenant."""
import json, os, re, subprocess, sys, time

PILE = '/srv/media-stack'
sys.path.insert(0, PILE + '/scripts')
import kodi_verrou
import lib_commun as lc

SAUV = PILE + '/sauvegardes/fond-noir'
ONYX = 'special://skin/extras/backgrounds/blur/onyx_blur.jpg'
VOULU = {'Background.Image': ONYX, 'Background.DialogImage': 'Onyx', 'TMDbHelper.EnableBlur': False}   # texte = Skin.String, booléen = Skin.HasSetting
SUR = re.compile(r'[A-Za-z0-9 _.:/-]*\Z')      # valeurs renvoyées à la box par le shell : rien d'autre


class Refus(Exception):
    pass


def lire():
    b = [k for k, v in VOULU.items() if isinstance(v, bool)]
    s = [k for k in VOULU if k not in b]
    rb = lc.kodi_rpc('XBMC.GetInfoBooleans', {'booleans': ['Skin.HasSetting(%s)' % k for k in b]})
    rs = lc.kodi_rpc('XBMC.GetInfoLabels', {'labels': ['Skin.String(%s)' % k for k in s]})
    e = {k: rb['Skin.HasSetting(%s)' % k] for k in b}
    e.update({k: rs['Skin.String(%s)' % k] for k in s})
    return {k: e[k] for k in VOULU}


def contexte():
    r = lc.kodi_rpc('XBMC.GetInfoLabels', {'labels': ['System.ProfileName', 'System.AddonVersion(skin.arctic.fuse.3)']})
    if lc.kodi_rpc('Settings.GetSettingValue', {'setting': 'lookandfeel.skin'})['value'] != 'skin.arctic.fuse.3':
        raise Refus("Arctic Fuse 3 n'est pas le skin chargé")
    return r['System.ProfileName'], r['System.AddonVersion(skin.arctic.fuse.3)']


def au_repos():
    return subprocess.run([sys.executable, '-I', PILE + '/scripts/kodi-ecran-repos.py'], capture_output=True, timeout=60).returncode == 0


def ssh(c):
    return subprocess.run([PILE + '/outils/box/kodi-rssh.sh', c], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)


def commande(k, v):
    if isinstance(v, bool): return 'Skin.SetBool(%s)' % k if v else 'Skin.Reset(%s)' % k
    if not SUR.match(v): raise Refus('valeur inattendue pour %s : rien envoyé' % k)
    return 'Skin.SetString(%s,%s)' % (k, v) if v else 'Skin.Reset(%s)' % k


def ecrire(cibles, actuel=None):
    """Envoie seulement ce qui diffère. -> True si l'état relu est celui voulu ; box muette en route = False."""
    try: return _ecrire(cibles, actuel or lire())
    except (OSError, lc.KodiErreur, subprocess.SubprocessError) as e:
        print('  ÉCHEC : la box ne répond plus (%s)' % type(e).__name__); return False


def _ecrire(cibles, actuel):
    cmds = [commande(k, v) for k, v in cibles.items() if actuel[k] != v]
    if cibles['Background.Image'] != actuel['Background.Image']:     # le skin fait pareil quand on change de fond (menus de réglages)
        cmds.append('RunScript(plugin.video.themoviedb.helper,blur_image=%s,prefix=SimpleBackground)' % (cibles['Background.Image'] or ONYX.replace('onyx', 'purple')))
    for c in cmds:
        r = ssh('kodi-send --action="%s"' % c)
        print('  envoyé :' if r.returncode == 0 else '  ÉCHEC :', c)
        if r.returncode: return False
    for _ in range(10):
        time.sleep(0.5)
        if lire() == cibles: return True
    return False


def changer(cibles, avant_ecriture, apres):
    if not au_repos(): raise Refus("lecture en cours, écran utilisé ou Kodi muet : réessayer quand personne ne regarde")
    if 'coreelec' not in ssh('grep -i coreelec /etc/os-release').stdout.lower(): raise Refus('la cible ne se présente pas comme CoreELEC')
    with kodi_verrou.tenu('fond-noir', 'réglages du skin') as t:
        if not t: raise Refus('KODI-VERROU déjà pris : ' + kodi_verrou.porteur())
        if not au_repos(): raise Refus('box utilisée entre-temps')
        actuel = lire()
        avant_ecriture(actuel)
        if ecrire(cibles, actuel):
            apres()
            if au_repos(): ssh('kodi-send --action="ReloadSkin()"'); print('  ReloadSkin() demandé')
            else: print('  box utilisée entre-temps : ReloadSkin() NON fait (effet complet au prochain chargement du skin)')
            return 0
        print("ÉCHEC : l'état relu n'est pas celui voulu, remise de l'état de départ")
        ok = ecrire(actuel)
        print('  état de départ remis' if ok else '  ATTENTION : état de départ NON confirmé : %s' % json.dumps(actuel, ensure_ascii=False))
        return 1


def main(argv):
    if len(argv) != 2 or argv[1] not in ('--simuler', '--appliquer', '--retour'):
        print('usage : reglages-fond-noir.py --simuler | --appliquer | --retour', file=sys.stderr); return 2
    profil, version = contexte()
    copie = '%s/avant-%s.json' % (SAUV, re.sub(r'[^A-Za-z0-9_-]', '_', profil) or 'inconnu')
    actuel = lire()
    print('profil « %s », Arctic Fuse 3 %s' % (profil, version))
    if argv[1] == '--retour':
        if not os.path.exists(copie): print('aucune copie pour ce profil (%s) : rien à remettre' % copie); return 0
        with open(copie, encoding='utf-8') as f: cibles = json.load(f)
        if set(cibles) != set(VOULU): raise Refus('copie illisible : ' + copie)
        for v in cibles.values(): isinstance(v, bool) or SUR.match(v) or sys.exit('copie douteuse : ' + copie)
        return changer(cibles, lambda e: None, lambda: os.rename(copie, copie + '.rendu-' + time.strftime('%Y%m%d-%H%M%S')))
    for k, v in VOULU.items(): print('  %-24s actuel=%-58r %s' % (k, actuel[k], 'bon' if actuel[k] == v else 'deviendrait %r' % v))
    if actuel == VOULU: print('fond noir déjà en place : rien à faire'); return 0
    if tuple(int(x) for x in re.findall(r'\d+', version)[:2]) >= (3, 8):
        print("  ATTENTION : à partir d'AF3 3.8, ce réglage demande aussi le correctif patch-fond-noir.py (scripts/af3-patchs.sh --verifier)")
    if argv[1] == '--simuler': return 0
    for k, v in actuel.items(): commande(k, v)        # tout ce qu'il faudrait remettre doit pouvoir l'être, sinon on ne commence pas

    def garder(e):
        os.makedirs(SAUV, exist_ok=True)
        if not os.path.exists(copie):                 # la première copie est la référence du retour
            with open(copie, 'w', encoding='utf-8') as f: json.dump(e, f, indent=1, ensure_ascii=False)
        print("  état d'avant :", copie)
    return changer(VOULU, garder, lambda: None)


if __name__ == '__main__':
    try: sys.exit(main(sys.argv))
    except Refus as e: print('REFUS :', e, file=sys.stderr); sys.exit(75)
    except (OSError, lc.KodiErreur, subprocess.SubprocessError) as e: print('REFUS : box injoignable ou réponse inattendue (%s)' % type(e).__name__, file=sys.stderr); sys.exit(75)
