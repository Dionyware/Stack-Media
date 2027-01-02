# -*- coding: utf-8 -*-
"""« Supprimer après lecture » : la décision, sans module de Kodi (INTERFACE.md § 4). La fenêtre est dans question_effacer.py, l'effacement dans
receveur.py (dossier disque-box de la box). Sans receveur posé, ou sans « oui » de la station : jamais de question, jamais d'effacement."""
import importlib.util
import os
import time

RECEVEUR = "/storage/.config/disque-box/receveur.py"
EN_COURS = "/run/disque-box/en-cours"
NUIT = ("02:30", "04:45")               # début compris, fin exclue : travaux de la station, aucun retrait
_module = [None]


def receveur():
    """Module receveur.py posé sur la box ; None s'il n'y est pas ou ne se charge pas."""
    if _module[0] is None and os.path.isfile(RECEVEUR):
        try:
            s = importlib.util.spec_from_file_location("disque_box_receveur", RECEVEUR)
            m = importlib.util.module_from_spec(s)
            s.loader.exec_module(m)
            _module[0] = m
        except Exception:
            return None
    return _module[0]


def copie_en_cours():
    """Une copie écrit-elle sur un disque ? Marqueur présent mais receveur illisible : oui, dans le doute."""
    if not os.path.exists(EN_COURS):
        return False
    r = receveur()
    try:
        return r is None or r.en_cours() is not None
    except Exception:
        return True


def accorder():
    """Finit ce qu'une coupure a interrompu en plein effacement (receveur.accorder_tous). -> Vrai si c'est fait ou sans objet, Faux s'il faut réessayer."""
    r = receveur()
    if r is None or not hasattr(r, "accorder_tous"):
        return True
    try:
        r.accorder_tous()
        return True
    except r.Refus as e:
        return e.code not in ("lecture", "occupe")
    except OSError:
        return True                              # disque retiré ou en panne : repris au prochain branchement


def demander_station(question, disque, chemin):
    """SEUL passage de la box vers la station. question : 'source-existe', 'accord-retrait' ou 'confirmer-retrait'.
    Le transport n'est pas décidé (FORMAT-DEMANDES.md § 10) : la réponse est « non », donc rien n'est proposé ni effacé.
    Le jour venu, seule cette fonction change ; elle doit rendre exactement « oui », et « non » pour toute absence, lenteur ou réponse illisible."""
    return "non"


def _oui(question, copie):
    try:
        return demander_station(question, copie["disque"], copie["chemin"]) == "oui"
    except Exception:
        return False


def candidate(fichier, terminee, enfant, heure=None):
    """-> (copie, '') si ce fichier est une copie de l'outil qu'on pourrait proposer d'effacer, sinon (None, raison). La station n'est pas encore consultée."""
    if enfant is not False:
        return None, "profil Enfants"
    if terminee is not True:
        return None, "lecture non terminée"
    if NUIT[0] <= (heure or time.strftime("%H:%M")) < NUIT[1]:
        return None, "plage de nuit"
    r = receveur()
    if r is None:
        return None, "receveur absent"
    if copie_en_cours():
        return None, "copie en cours sur un disque"
    c = r.copie_lue(fichier)
    return (c, "") if c else (None, "pas une copie de l'outil")


def proposer(fichier, terminee, enfant, heure=None):
    """-> (copie, '') s'il faut poser la question, sinon (None, raison)."""
    c, raison = candidate(fichier, terminee, enfant, heure)
    if c and not _oui("source-existe", c):
        return None, "la station n'a pas répondu oui"
    return c, raison


def supprimer(fichier, copie, enfant, heure=None):
    """Après un « Supprimer » à l'écran : tout est relu, la station donne son accord, le receveur efface, la station est prévenue. -> phrase pour l'écran."""
    c, raison = candidate(fichier, True, enfant, heure)
    if not c or any(c.get(k) != copie.get(k) for k in ("id", "disque", "chemin", "taille", "sha256")):
        return "Rien n'est effacé (%s)." % (raison or "le fichier a changé")
    if not _oui("accord-retrait", c):
        return "Rien n'est effacé : la station n'a pas donné son accord."
    r = receveur()
    try:
        r.effacer_copie(c)
    except (r.Refus, OSError) as e:
        return "Effacement non terminé : %s." % e
    _oui("confirmer-retrait", c)                 # sans réponse : le prochain relevé de la box tranchera
    return "« %s » est effacé du disque « %s »." % (titre(c), c["nom_disque"])


def titre(c):
    """Titre affichable : les crochets sont des balises pour Kodi."""
    return (c.get("titre_fr") or os.path.splitext(os.path.basename(c["chemin"]))[0]).replace("[", "(").replace("]", ")")
