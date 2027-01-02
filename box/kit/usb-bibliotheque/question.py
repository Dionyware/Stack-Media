# question.py : fenêtre « disque neuf » de usb-bibliotheque, lancée dans Kodi par RunScript(<ce fichier>,<jeton>).
# Fenêtres standard de Kodi (xbmcgui.Dialog, fenêtre « selectdialog ») : aucun lien avec un habillage. N'écrit que question/accuse.json et
# question/reponse.json à côté de lui ; ne touche ni au disque, ni à la base, ni aux réglages.
# Trois questions : que faut-il ajouter (disque neuf) ; le nom du disque (`genre` « nom » : etiquette.py fait le travail, pas ce fichier) ;
# recevoir ou non les copies de la station (`genre` « copies » : « Non » en premier et choisi d'avance).
# Se ferme seule : lecture démarrée, profil changé, disque retiré, ou sans réponse après DELAI_S. Dans tous ces cas, rien n'est ajouté.
import json, os, sys, threading, time
import xbmc, xbmcgui

DELAI_S = 180            # par fenêtre
TOTAL_S = 600            # pour toutes les fenêtres
ACTIF = 'question.disque.active'


def ecrire(dossier, nom, obj):
    tmp = os.path.join(dossier, nom + '.new')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f)
    os.replace(tmp, os.path.join(dossier, nom))


class Garde(threading.Thread):
    """Ferme la fenêtre dès qu'elle n'a plus lieu d'être ; `raison` dit pourquoi."""
    def __init__(self, dem):
        super().__init__(daemon=True)
        self.dem, self.raison, self.fini = dem, '', threading.Event()

    def verifier(self):
        if xbmc.Player().isPlaying():
            return 'lecture'
        if xbmc.getInfoLabel('System.ProfileName') != self.dem['profil']:
            return 'profil'
        if self.dem.get('genre') == 'copies' and xbmcgui.Window(10000).getProperty('QuiRegarde.Enfant'):
            return 'profil'
        if not os.path.isdir(self.dem['chemin']) or not os.listdir(self.dem['chemin']):
            return 'debranche'
        return ''

    def run(self):
        while not self.fini.wait(0.5):
            try:
                self.raison = self.raison or self.verifier()
            except Exception:
                self.raison = self.raison or 'debranche'
            if self.raison:
                xbmc.executebuiltin('Dialog.Close(selectdialog,true)')


def demander(dem, garde):
    """-> (statut, {ligne: type}). statut : ok | refus | sans-reponse | lecture | profil | debranche."""
    dlg, fin = xbmcgui.Dialog(), time.monotonic() + TOTAL_S
    lignes = dem['lignes']

    def montrer(ouvrir):
        """Ouvre une fenêtre ; None si elle a été fermée sans choix. Une fermeture automatique ne vaut jamais réponse."""
        if garde.raison:
            return None
        delai = min(DELAI_S, fin - time.monotonic())
        if delai < 5:
            return None
        debut = time.monotonic()
        r = ouvrir(int(delai * 1000))
        return None if garde.raison or time.monotonic() - debut >= delai - 0.5 else r

    if dem.get('genre') == 'nom':     # deux lignes : renommer, ou laisser ; ni présélection, ni réponse par défaut
        n = montrer(lambda ms: dlg.select(dem['titre'], lignes, autoclose=ms))
        return (garde.raison or 'sans-reponse' if n is None or n < 0 else 'ok' if n == 0 else 'refus'), {}
    if dem.get('genre') == 'copies':  # ligne 0 : non ; ligne 1 : oui. Fermée seule, même si Kodi rend la présélection : sans réponse, donc non
        n = montrer(lambda ms: dlg.select(dem['titre'], lignes, autoclose=ms, preselect=0))
        return (garde.raison or 'sans-reponse' if n is None or n < 0 else 'ok' if n == 1 else 'refus'), {}
    if len(lignes) == 1 and lignes[0]['coche'] and not lignes[0]['sur']:
        pris = [0]                    # un seul dossier, douteux : la seule question utile est son type
    else:
        pris = montrer(lambda ms: dlg.multiselect('Disque « %s » : que faut-il ajouter ?' % dem['label'], [l['libelle'] for l in lignes], autoclose=ms,
                                                  preselect=[i for i, l in enumerate(lignes) if l['coche']]))
        if pris is None:
            return garde.raison or 'sans-reponse', {}
    choix = {}
    for i in pris:
        l = lignes[i]
        if l['sur']:
            choix[i] = l['contenu']
            continue
        noms = ['Des films', 'Des séries', 'Ne pas ajouter']
        if l['probable']:
            noms[l['probable'] == 'tvshows'] += ' (probable)'
        # pas de présélection : Kodi pourrait la rendre comme une réponse à la fermeture automatique
        n = montrer(lambda ms: dlg.select('« %s » contient quoi ?' % l['nom'], noms, autoclose=ms))
        if n is None or n < 0:
            return garde.raison or 'sans-reponse', {}
        if n < 2:
            choix[i] = ('movies', 'tvshows')[n]
    return ('ok' if choix else 'refus'), choix


def main(argv):
    dossier = os.path.join(os.path.dirname(os.path.abspath(argv[0])), 'question')
    try:
        with open(os.path.join(dossier, 'demande.json'), encoding='utf-8') as f:
            dem = json.load(f)
    except (OSError, ValueError):
        return
    if len(argv) < 2 or dem.get('jeton') != argv[1]:
        return
    accueil = xbmcgui.Window(10000)
    try:
        ouverte = 0 <= time.time() - float(accueil.getProperty(ACTIF) or 0) < TOTAL_S + 60    # au-delà : reste d'un script tué
    except ValueError:
        ouverte = False
    if ouverte:
        return
    accueil.setProperty(ACTIF, str(time.time()))
    garde = Garde(dem)
    try:
        raison = garde.verifier()     # l'état a pu changer depuis la demande
        if raison:
            ecrire(dossier, 'reponse.json', {'jeton': dem['jeton'], 'statut': raison, 'vue': False, 'choix': {}})
            return
        ecrire(dossier, 'accuse.json', {'jeton': dem['jeton']})
        garde.start()
        statut, choix = demander(dem, garde)
        ecrire(dossier, 'reponse.json', {'jeton': dem['jeton'], 'statut': statut, 'vue': True, 'choix': choix})
    finally:
        garde.fini.set()
        accueil.clearProperty(ACTIF)


if __name__ == '__main__':
    main(sys.argv)
