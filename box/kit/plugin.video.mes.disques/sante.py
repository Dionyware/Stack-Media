# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), version 4.3.0, commit d578bd8, fichier d'origine plugin.video.moonlight/resources/lib/lum/health.py :
# judge() et ses seuils (HOT, CABLE, COUNTS), presque tels quels. Le reste est écrit pour Stack-Media (disques-seul-sante-20261230).
"""Santé des disques. Python pur, sans module de Kodi (essais hors box). Lecture seule, à l'ouverture de l'écran, jamais au repos.

Il n'y a PAS de smartctl sur la box et rien n'est installé : tant qu'aucune mesure réelle n'existe, chaque disque est « inconnu ».
Jamais « sain » par défaut. Si une mesure arrive un jour, elle est lue dans FICHIER (absent aujourd'hui) :
  {"version": 1, "disques": {"uuid:…": {"sante": …, "sante_mesure_le": secondes, "sante_raisons": [...], "v": {mesures SMART}}}}
- "sante", "sante_mesure_le", "sante_raisons" : champs accordés avec le registre des disques (chantier des disques, scripts/disques.py),
  "inconnu" par défaut ;
- "v" (facultatif) : mesures brutes, même forme que la sortie de smart.py de Moonlight ({"under": [...], "verdict": "ok"|"failing", ...}) ;
  quand elles sont là, elles sont jugées ici par judge() et l'emportent sur "sante".
Règles d'affichage (la valeur stockée n'est jamais changée) :
- « sain » seulement avec une mesure datée ET, pour une mesure brute, le verdict « ok » du disque et aucun compteur anormal ;
- mesure de plus de 7 jours, datée du futur, ou disque absent : « inconnu » (jamais la dernière valeur d'un disque débranché) ;
- sante_raisons : seuls les mots en minuscules ASCII de RAISONS sont gardés ; un mot inconnu est ignoré, jamais affiché tel quel."""
import json
import time

FICHIER = "/storage/.config/mes-disques/sante.json"
VERSION = 1
VIEUX_S, FUTUR_S = 7 * 86400, 3600

# --- repris de Moonlight (lum/health.py, d578bd8) ---------------------------------------------------------------------------------
HOT = 58                                         # °C
CABLE = 20                                       # nouvelles erreurs de liaison entre deux bilans
COUNTS = ('realloc', 'pending', 'dead', 'lost', 'path', 'spin')     # ce qui doit rester à zéro


def judge(v, old=None):
    """(état, raisons) d'après les mesures. old : bilan précédent, pour ce qui ne compte que s'il augmente."""
    if not v or 'under' not in v:
        return '', []
    why = [k for k in COUNTS if v.get(k)]
    if v.get('verdict') == 'failing' or v['under']:
        return 'bad', ['failing'] + why
    if v.get('cable', 0) - ((old or {}).get('v') or v).get('cable', 0) >= CABLE:
        why.append('cable')
    if max(v.get('temp') or 0, v.get('air') or 0) >= HOT:
        why.append('hot')
    return ('watch' if why else 'good'), why
# --- fin de la reprise -----------------------------------------------------------------------------------------------------------

INCONNU, SAIN, SURVEILLER, DANGER = "inconnu", "sain", "a-surveiller", "en-danger"
ETATS = (INCONNU, SAIN, SURVEILLER, DANGER)
DE_MOONLIGHT = {"good": SAIN, "watch": SURVEILLER, "bad": DANGER}
RAISONS = {"realloc": "secteurs remplacés", "pending": "secteurs en attente", "dead": "secteurs illisibles", "lost": "erreurs de lecture",
           "path": "erreurs de transfert", "spin": "démarrages ratés", "cable": "erreurs de liaison (câble ou boîtier)", "hot": "trop chaud",
           "failing": "le disque annonce une panne"}
MOTS = {INCONNU: "inconnue", SAIN: "bonne", SURVEILLER: "à surveiller", DANGER: "en danger : copier ses films ailleurs"}


def entier(x):
    return isinstance(x, int) and not isinstance(x, bool)


def lire(chemin=None):
    """{id normalisé: entrée}. Fichier absent, illisible ou en version inconnue : {} (donc « inconnu » partout)."""
    try:
        with open(chemin or FICHIER, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict) or d.get("version") != VERSION or isinstance(d.get("version"), bool) or not isinstance(d.get("disques"), dict):
        return {}
    return {k.casefold(): v for k, v in d["disques"].items() if isinstance(k, str) and isinstance(v, dict)}


def raisons(liste):
    """Mots de la liste fermée seulement, en minuscules ASCII ; tout autre mot est ignoré."""
    if not isinstance(liste, list):
        return []
    return list(dict.fromkeys(x for x in liste if isinstance(x, str) and x.isascii() and x.islower() and x in RAISONS))


def stockee(e):
    """(état, date, raisons) tels que la mesure les dit, sans règle d'affichage. Sans mesure datée : inconnu."""
    quand = e.get("sante_mesure_le") if entier(e.get("sante_mesure_le")) and e["sante_mesure_le"] > 0 else None
    v = e.get("v")
    if isinstance(v, dict):
        etat, why = judge(v)
        etat = DE_MOONLIGHT.get(etat, INCONNU)
        if etat == SAIN and v.get("verdict") != "ok":          # aucun compteur anormal mais pas de verdict du disque : pas de preuve
            etat = INCONNU
        return (etat if quand else INCONNU), quand, raisons(why)
    etat = e.get("sante") if e.get("sante") in ETATS else INCONNU
    return (etat if quand else INCONNU), quand, raisons(e.get("sante_raisons"))


def afficher(id_, present, mesures, maintenant=None):
    """-> {"sante", "texte", "detail", "raisons"} pour l'écran. Ne change rien de stocké."""
    t0 = time.time() if maintenant is None else maintenant
    e = mesures.get((id_ or "").casefold()) if id_ else None
    if not e:
        return {"sante": INCONNU, "texte": "Santé : inconnue", "detail": "aucune mesure (pas d'outil SMART sur la box)", "raisons": []}
    etat, quand, why = stockee(e)
    jour = time.strftime("%d/%m/%Y", time.localtime(quand)) if quand else ""
    if not present:
        return {"sante": INCONNU, "texte": "Santé : inconnue", "detail": "débranché : mesure à refaire quand il sera là", "raisons": []}
    if not quand:
        return {"sante": INCONNU, "texte": "Santé : inconnue", "detail": "aucune mesure datée", "raisons": []}
    if quand > t0 + FUTUR_S:
        return {"sante": INCONNU, "texte": "Santé : inconnue", "detail": "mesure datée du futur", "raisons": []}
    if quand < t0 - VIEUX_S:
        return {"sante": INCONNU, "texte": "Santé : inconnue", "detail": "dernière mesure le %s, de plus de 7 jours" % jour, "raisons": []}
    detail = "mesurée le %s" % jour
    if why:
        detail += " : " + ", ".join(RAISONS[x] for x in why)
    return {"sante": etat, "texte": "Santé : " + MOTS[etat], "detail": detail, "raisons": why}
