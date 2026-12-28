# -*- coding: utf-8 -*-
"""Entrée « Séance » du menu contextuel de Kodi (film de la bibliothèque) : marche avec tous les skins. Même appel que le menu d'actions maison."""
import sys

import xbmc

mid = sys.listitem.getVideoInfoTag().getDbId()
if mid > 0:
    xbmc.executebuiltin("RunPlugin(plugin://service.seance.cinema/?action=seance&movieid=%d)" % mid)
