# Kit chaine-kodi-20261228 : à poser sur la box, RIEN n'est installé

Préparé le 28/12/2026 par le lot « chaîne Kodi » (branche `amelioration/chaine-kodi-20261228`). Aucune écriture n'a été faite sur la box.
À poser seulement après le passage à T5a (ou après son abandon), box libre, sous KODI-VERROU, par la procédure habituelle des greffons maison.

## 1. `plugin.video.mes.suggestions` 1.3.4 : un cache par spectateur

**Défaut (lu dans le code, pas reproduit sur la box)** : le greffon range son cache local sous l'empreinte de l'adresse demandée
(`lib._fichier_cache`). L'adresse de la rangée « Pour toi » est la même pour tous les adultes (`profil=parent`, `lib.profil()` ne connaît
que « parent » et « enfants ») ; c'est la station qui choisit le vrai profil d'après « Qui regarde ? » (`foyer.debut_requete` : une requête
de la box sans `X-Profil` prend le profil actif de la télé). Le cache frais (15 min, `CACHE_FRAIS`) est servi sans appel réseau : après un
changement de « Qui regarde ? », la rangée « Pour toi » montre donc les suggestions de la personne précédente, jusqu'à 15 min, puis encore
une fois (cache ancien servi d'abord, rafraîchi après l'affichage). Même chose pour « Ma liste » et « Sorties de Ma liste ».

**Correction** : `mes-suggestions-1.3.4.patch` (deux fichiers : `lib.py`, `addon.xml`). Le nom du fichier de cache tient compte de
`Window(Home).QuiRegarde.Id` (posé par `service.qui.regarde`). Sans spectateur connu, le nom reste celui d'avant : le cache déjà présent
sur la box reste valable. La requête envoyée à la station ne change pas.

Essai hors ligne : `python3 -I scripts/tests/chaine-kodi-20261228-test.py` (partie 5 : le patch s'applique au kit, deux spectateurs
ont deux caches, sans spectateur le nom d'avant est gardé).

Pose (quand le propriétaire le décide) :

    cd /srv/media-stack/plan/am6b/kit
    patch -p1 --dry-run < chaine-kodi-20261228/mes-suggestions-1.3.4.patch     # doit dire « patching file » deux fois, sans rejet
    patch -p1 < chaine-kodi-20261228/mes-suggestions-1.3.4.patch
    # puis la pose habituelle du greffon (sauvegarde du dossier de la box, copie, relecture des greffons), box libre, KODI-VERROU pris

Retour : `patch -p1 -R < chaine-kodi-20261228/mes-suggestions-1.3.4.patch`, puis reposer la 1.3.3 ; le cache du greffon peut être vidé
sans risque (`addon_data/plugin.video.mes.suggestions/cache/`), il se reconstruit.

Contrôle après pose : changer « Qui regarde ? » d'un adulte à l'autre, revenir à l'accueil : la rangée « Pour toi » change tout de suite.

## 2. Rien d'autre sur la box

Le reste du lot tourne sur la station : `kodi-coherence.py` (lecture seule de la box), `kodi-art-reparer.py` et
`kodi-nettoyage-cible.py` (écritures par JSON-RPC déjà existantes, gardées par KODI-VERROU et l'absence de lecture). L'unité
`media-kodi-coherence` (réparation des adresses d'illustrations chaque nuit, puis rapport) est préparée dans `scripts/`, pas installée :
son premier pas écrit dans la bibliothèque de la box (42 adresses à réparer au relevé du 28/12), accord du propriétaire attendu.
