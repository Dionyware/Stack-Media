#!/usr/bin/env python3
"""kodi_verrou.py : prise et remise de KODI-VERROU par les écrivains Python qui ne faisaient que le TESTER (reprise-20261227, lot kodi-verrous,
MATRICE-20261226 P3 « Lock is only tested, never taken » : kodi-nettoyage-cible, trailarr-kodi, kodi-fonds-demarrage ; et notes-synchro).

Conventions de scripts/verrous.py (lu, pas modifié) et de trident_lib.verrou_prendre :
  - création EXCLUSIVE (O_CREAT | O_EXCL) : deux écrivains ne peuvent jamais croire tenir le verrou en même temps ;
  - texte « <porteur> <date ISO> pid <pid> (<motif>) » : verrous.examiner() y lit le pid, un verrou d'un processus VIVANT n'est jamais périmé ;
  - remise seulement si le verrou est encore le nôtre (même texte) : on ne retire jamais le verrou d'un autre ;
  - SIGTERM (systemctl stop, TimeoutStartSec) -> SystemExit par verrous.sigterm() : le bloc finally rend le verrou.
Aucune requête vers la box ici. KODI_VERROU_CHEMIN : autre chemin du verrou (essais seulement ; jamais en production)."""
import contextlib, os, time

PILE = "/srv/media-stack"


def chemin():
    return os.environ.get("KODI_VERROU_CHEMIN") or PILE + "/KODI-VERROU"


def porteur(ch=None):
    """Première ligne du verrou (120 car.), ou "" s'il est absent."""
    try:
        with open(ch or chemin(), encoding="utf-8", errors="replace") as f:
            return f.readline().strip()[:120]
    except OSError:
        return ""


def prendre(qui, motif="", ch=None):
    """Pose KODI-VERROU si personne ne le tient. -> texte écrit (à passer à rendre()) ou None si déjà pris.
    Toute autre erreur (dossier en lecture seule pour l'unité systemd, dossier absent) remonte en OSError : à l'appelant de décider."""
    texte = "%s %s pid %d%s" % (qui, time.strftime("%Y-%m-%dT%H:%M:%S%z"), os.getpid(), " (%s)" % motif if motif else "")
    try:
        fd = os.open(ch or chemin(), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return None
    try:
        os.write(fd, (texte + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return texte


def rendre(texte, ch=None):
    """Retire le verrou seulement s'il porte encore `texte`. -> True si retiré."""
    if not texte:
        return False
    c = ch or chemin()
    if porteur(c) != texte[:120]:
        return False
    try:
        os.unlink(c)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def tenu(qui, motif="", ch=None):
    """with tenu("mon-script", "écriture") as t: if not t: report ; sinon le verrou est à nous jusqu'à la fin du bloc."""
    t = prendre(qui, motif, ch)
    try:
        yield t
    finally:
        rendre(t, ch)
