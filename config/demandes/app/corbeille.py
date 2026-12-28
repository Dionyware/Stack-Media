# -*- coding: utf-8 -*-
"""corbeille : délai de la corbeille de la médiathèque, lu à UN SEUL endroit (pwa-suite-20261224, 25/12/2026).
Corbeille des fichiers supprimés ou remplacés : 7 jours depuis le 26/12/2026 (accord de jmorin, correctifs B ; 14 jours du 25/12 au 26/12,
30 jours avant). Un fichier mis en corbeille avant ce jour est purgé 7 jours après sa mise en corbeille : toute date « tu peux revenir jusqu'au… » se calcule avec ce délai
et ne promet jamais plus. Ne concerne PAS la corbeille des doublons du disque Trident (autre réglage, 30 jours)."""
JOURS = 7


def phrase():
    """« 7 jours », pour les textes de la page."""
    return "%d jours" % JOURS
