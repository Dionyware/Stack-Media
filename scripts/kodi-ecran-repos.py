#!/usr/bin/env python3 -I
"""Code 0 si la box est AU REPOS : AUCUNE lecture en cours (Player.GetActivePlayers vide), écran au repos (économiseur actif ou 10 min sans appui)
ET aucune fenêtre modale ni fenêtre de script ouverte ; 1 sinon, 2 si la box ne répond pas (ou réponse illisible : dans le doute, pas au repos).
Garde avant tout `buildtemplate` SkinVariables ou `ReloadSkin` (analyse UI/UX n° 18 : jmorin ne doit pas voir « Skin Variables 50 % »).
Revue-pm I-3 : pendant un film regardé sans toucher la télécommande, `System.IdleTime(600)` devient vrai (le minuteur d'inactivité n'est remis à zéro que par un appui,
pas par la lecture) : la lecture est donc contrôlée À PART, d'abord. Lecture seule.

--fenetre : lecture et fenêtres seulement, sans exiger l'écran au repos. Pour un ReloadSkin qui SUIT un buildtemplate (kodi-send vient de réveiller
l'écran, « au repos » serait faux pendant 5 à 10 min) ou quand la TV est éteinte.

fiabilite-20261228 : recharger le skin détruit les fenêtres ouvertes ; un script qui en tient une peut alors faire planter Kodi. Noms contrôlés dans
la source de Kodi 21.3, du R10 et du p3i T5a : System.HasActiveModalDialog et System.HasVisibleModalDialog existent ; System.HasModalDialog N'EXISTE PLUS
(une condition inconnue vaut toujours faux). Les fenêtres Python ont les numéros 13000 à 13099 et ne sont pas toutes modales : contrôlées une à une.
Économiseur : le noir et l'atténuation de Kodi n'ouvrent aucune fenêtre modale (mesuré sur la box le 28/12). Un économiseur en Python
(screensaver.arctic.mirage) EST une fenêtre modale de script : quand il est actif, UNE fenêtre de script est admise (la sienne) et les boîtes de Kodi
sont cherchées par leur numéro, sinon la garde refuserait toujours. Limite : une fenêtre propre au skin cachée derrière cet économiseur n'est pas vue.
La raison d'un refus est écrite sur la sortie d'erreur. KODI_RPC_HOTE (« hôte:port ») ne sert qu'aux essais contre un faux Kodi."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc      # kodi_rpc : KODI_RPC_HOTE (faux Kodi) géré par la bibliothèque ; repli CPL si la box ne répond pas

MODALES = ("System.HasActiveModalDialog", "System.HasVisibleModalDialog")      # la seconde compte aussi une boîte en train de se fermer
SCRIPTS = tuple("Window.IsActive(%d)" % i for i in range(13000, 13100))        # WINDOW_PYTHON_START à WINDOW_PYTHON_END
# boîtes MODALES de Kodi (WindowIDs.h) ; les non modales (volume, notification, barre d'avance, progression en fond, curseur) n'y sont pas
BOITES = tuple("Window.IsActive(%d)" % i for i in
               [i for i in range(10100, 10161) if i not in (10104, 10107, 10115, 10145, 10151)] + list(range(10600, 10614))
               + list(range(12000, 12005)) + [12008, 12015, 12016, 12017, 12300, 12301, 12302])


def rpc(methode, params=None):
    return lc.kodi_rpc(methode, params, timeout=8)


def vrais(noms):
    """Conditions vraies parmi `noms`. Une condition absente de la réponse, ou qui n'est pas un booléen, est une erreur : jamais « faux »."""
    d = rpc("XBMC.GetInfoBooleans", {"booleans": list(noms)})
    if any(not isinstance(d[n], bool) for n in noms):
        raise ValueError("réponse illisible")
    return [n for n in noms if d[n]]


def economiseur_script():
    """Vrai si l'économiseur choisi est une extension (et non le noir ou l'atténuation de Kodi)."""
    m = rpc("Settings.GetSettingValue", {"setting": "screensaver.mode"})["value"]
    return bool(m) and not m.startswith("screensaver.xbmc.builtin.")


def fenetre_ouverte(economiseur):
    """Raison du refus (texte), ou "" si rien n'est ouvert."""
    vus = vrais(MODALES + SCRIPTS)
    scripts = [v for v in vus if v in SCRIPTS]
    if not vus:
        return ""
    if not (economiseur and economiseur_script()):
        return "fenêtre de script ouverte" if scripts else "boîte de dialogue ouverte"
    if len(scripts) != 1:                # 0 : la boîte vue n'est pas l'économiseur ; 2 ou plus : un autre script derrière lui
        return "autre fenêtre ouverte sous l'économiseur"
    return "boîte de dialogue ouverte sous l'économiseur" if vrais(BOITES) else ""


def controle(repos=True):
    """-> (code, raison)."""
    joueurs = rpc("Player.GetActivePlayers")
    if not isinstance(joueurs, list):
        return 2, "liste des lecteurs illisible"
    if joueurs:
        return 1, "lecture en cours"     # jamais « au repos », quel que soit le minuteur d'inactivité
    d = vrais(("System.ScreenSaverActive", "System.IdleTime(600)"))
    if repos and not d:
        return 1, "écran utilisé il y a moins de 10 min"
    r = fenetre_ouverte("System.ScreenSaverActive" in d)
    return (1, r) if r else (0, "")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--fenetre"]):
        print("usage : kodi-ecran-repos.py [--fenetre]", file=sys.stderr); sys.exit(2)
    try:
        code, raison = controle(repos=not sys.argv[1:])
    except Exception as e:
        code, raison = 2, "Kodi ne répond pas ou réponse illisible (%s)" % type(e).__name__
    if raison:
        print("écran pas prêt pour un rechargement : " + raison, file=sys.stderr)
    sys.exit(code)
