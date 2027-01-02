# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), commit 95dacb0 (version 4.4.0), fichier d'origine
# plugin.video.moonlight/resources/lib/lum/stats.py (classe Recorder : écriture de playing.json toutes les 60 s pendant la lecture,
# lecture au démarrage, restore()), et lum/kodi.py (store : fichier temporaire puis rename), adapté pour Stack-Media (lot B, 30/12/2026) :
# module isolé, UNE seule fonction qui écrit dans Kodi (ecrire_kodi, réutilisable par mes.disques), aucune heure murale dans les décisions
# (la box n'a pas d'horloge sauvegardée), film déjà vu, fiche absente et autre profil gérés, fichier abîmé ignoré.
"""Position rendue après une coupure de courant (service.reperes.saut 1.5.0).

Kodi n'enregistre le point de reprise qu'à l'arrêt de la lecture : une coupure de courant ou un plantage pendant un film le perd.
- Pendant une lecture d'un film ou d'un épisode de la médiathèque, la position est écrite toutes les 60 s dans
  special://profile/addon_data/service.reperes.saut/coupure.json (un fichier par profil Kodi), seulement si elle a changé (une pause
  n'écrit rien) ; écriture atomique (fichier temporaire, puis rename). À l'arrêt normal, le fichier est effacé : Kodi a sa reprise.
  Au repos : rien (aucun fil, aucune écriture).
- Au démarrage du service : coupure.json est déplacé dans coupure-attente.json (effacé seulement une fois la position rendue, ou abandonnée
  pour de bon) ; si la position est lisible, appartient à ce profil, et qu'elle est au-delà de 120 s et avant 90 %,
  la position (moins 10 s) est rendue à Kodi, SEULEMENT si Kodi en sait moins (point de reprise plus tôt) et si le titre n'est pas déjà vu.
  Jamais pendant une lecture ni pendant une analyse de la médiathèque ; disque pas encore prêt ou fiche absente : nouvel essai toutes les
  30 s pendant 30 min (horloge monotone : une heure de la box qui recule au démarrage ne change rien), puis au démarrage suivant ; abandon
  après 3 démarrages. Une notification dit ce qui a été rendu.
- Seule ecrire_kodi() écrit dans Kodi (Files.SetFileDetails) ; tout le reste lit."""
import json
import math
import os
import threading
import time

FICHIER = "special://profile/addon_data/service.reperes.saut/coupure.json"
ECRITURE_S = 60.0            # pendant une lecture : une écriture par minute au plus
MIN_S = 120                  # en dessous : rien à rendre (Moonlight : 120 s)
PART_MAX = 0.90              # au-delà : film presque fini, Kodi le marque vu lui-même
RECUL_S = 10                 # on reprend un peu avant
PLUS_LOIN_S = 5              # Kodi en sait plus (ou autant) : rien n'est écrit
DUREE_MIN_S = 300            # clip, bande-annonce : jamais suivis
ESSAIS_S = 1800              # disque pas prêt, lecture ou analyse en cours : on réessaie pendant 30 min
ESSAI_PAS_S = 30.0
ATTENTE = "coupure-attente.json"   # positions pas encore rendues (même dossier que coupure.json)
ATTENTE_DEMARRAGES = 3       # fiche absente ou disque jamais prêt : abandon au 4e démarrage
GENRES = ("movie", "episode")


def _nombre(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


# ---------------------------------------------------------------- la seule écriture dans Kodi
def ecrire_kodi(rpc, fichier, position=None, total=None, vu=None, occupe=lambda: False):
    """SEULE fonction de l'add-on qui écrit une reprise ou un état « vu » dans Kodi (Files.SetFileDetails), pour un fichier vidéo.
    rpc(méthode, paramètres) -> résultat ; occupe() -> True si une lecture est en cours (alors rien n'est écrit).
    position / total : point de reprise en secondes (total requis) ; vu : nombre de lectures (0 = pas vu). -> True si Kodi a répondu OK.
    Réutilisable par plugin.video.mes.disques (vu et reprise depuis une copie locale) : aucune autre écriture de reprise ailleurs."""
    if not isinstance(fichier, str) or not fichier or occupe():
        return False
    p = {"file": fichier, "media": "video"}
    pos, tot = _nombre(position), _nombre(total)
    if position is not None:
        if pos is None or tot is None or not (0 <= pos < tot):
            return False
        p["resume"] = {"position": int(pos), "total": int(tot)}
    if vu is not None:
        if not isinstance(vu, int) or isinstance(vu, bool) or vu < 0:
            return False
        p["playcount"] = vu
    if len(p) == 2:
        return False
    try:
        return rpc("Files.SetFileDetails", p) == "OK"
    except Exception:
        return False


# ---------------------------------------------------------------- fichier de position (addon_data du profil)
def lire(chemin):
    """-> dict validé {fichier, pos, total, genre, profil, id, titre} ou None (absent, abîmé, valeurs fausses)."""
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return _valider(d)


def _valider(d):
    if not isinstance(d, dict):
        return None
    pos, tot = _nombre(d.get("pos")), _nombre(d.get("total"))
    if not isinstance(d.get("fichier"), str) or not d["fichier"] or pos is None or tot is None or not (0 <= pos <= tot):
        return None
    if d.get("genre") not in GENRES or not isinstance(d.get("profil"), str):
        return None
    return {"fichier": d["fichier"], "pos": pos, "total": tot, "genre": d["genre"], "profil": d["profil"],
            "id": d.get("id") if isinstance(d.get("id"), int) and not isinstance(d.get("id"), bool) else None,
            "titre": d.get("titre") if isinstance(d.get("titre"), str) else ""}


def fsync_dossier(dossier):
    """Le rename n'est sûr qu'une fois le dossier lui-même écrit sur le disque."""
    try:
        fd = os.open(dossier, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def lire_attente(chemin, profil):
    """-> (positions d'autres profils, gardées telles quelles ; positions valides de ce profil). Fichier abîmé : ([], [])."""
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return [], []
    autres, miens = [], []
    for x in d.get("positions") or [] if isinstance(d, dict) and isinstance(d.get("positions"), list) else []:
        if not isinstance(x, dict):
            continue
        v = _valider(x)
        if v is None:
            continue
        n = x.get("demarrages")
        v["demarrages"] = n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else 0
        (miens if v["profil"] == profil else autres).append(v)
    return autres, miens


def ecrire_fichier(chemin, d):
    """Écriture atomique et durable : fichier temporaire du même dossier, flush et fsync, rename, puis fsync du dossier.
    Une vraie coupure laisse l'ancien fichier ou le nouveau, jamais un fichier vide. Jamais d'exception."""
    tmp = "%s.%d.tmp" % (chemin, os.getpid())
    dossier = os.path.dirname(chemin)
    try:
        os.makedirs(dossier, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, chemin)
        fsync_dossier(dossier)
        return True
    except (OSError, TypeError, ValueError):
        effacer(tmp)
        return False


def effacer(chemin):
    try:
        os.remove(chemin)
    except OSError:
        pass


# ---------------------------------------------------------------- pendant une lecture
class Releve:
    """Un relevé par lecture. noter() est appelé par le fil de la lecture toutes les ECRITURE_S ; fin() à l'arrêt normal, depuis le
    rappel de Kodi (autre fil). Un verrou les sépare : un noter() déjà parti ne peut pas recréer le fichier après fin()."""
    def __init__(self, chemin, profil):
        self.chemin, self.profil = chemin, profil
        self.e = None
        self.derniere = None
        self.verrou = threading.Lock()

    def debut(self, fichier, item, total):
        """-> True si cette lecture est suivie : film ou épisode de la médiathèque, 5 min au moins, ni TV ni séance."""
        with self.verrou:
            return self._debut(fichier, item, total)

    def _debut(self, fichier, item, total):
        item = item if isinstance(item, dict) else {}
        tot = _nombre(total)
        if (not isinstance(fichier, str) or not fichier or fichier.startswith(("pvr://", "/storage/seance-clips/"))
                or item.get("type") not in GENRES or tot is None or tot < DUREE_MIN_S):
            self.e = None
            return False
        self.e = {"fichier": fichier, "genre": item["type"], "profil": self.profil, "total": int(tot),
                  "id": item.get("id") if isinstance(item.get("id"), int) else None, "titre": str(item.get("title") or item.get("label") or "")[:80]}
        self.derniere = None
        return True

    def noter(self, pos, total=None, quand=None):
        """Écrit la position si elle a bougé d'au moins 1 s (une pause n'écrit rien). -> True si écrit."""
        p = _nombre(pos)
        with self.verrou:
            if self.e is None or p is None or p < 0:
                return False
            if _nombre(total):
                self.e["total"] = max(self.e["total"], int(total))
            if self.derniere is not None and abs(p - self.derniere) < 1:
                return False
            self.derniere = p
            return ecrire_fichier(self.chemin, dict(self.e, pos=int(p), quand=int(quand if quand is not None else time.time())))

    def fin(self):
        """Arrêt normal, fin, erreur : Kodi garde lui-même la reprise ; le fichier est effacé (après un noter() en cours)."""
        with self.verrou:
            if self.e is not None:
                effacer(self.chemin)
            self.e = None

    def suivre(self, joueur, vivant, attendre):
        """Fil d'une lecture : dort ECRITURE_S entre deux relevés ; s'arrête dès que la lecture change (vivant() faux)."""
        while vivant():
            try:
                if not joueur.isPlayingVideo():
                    return
                self.noter(joueur.getTime(), joueur.getTotalTime())
            except RuntimeError:                     # plus de lecture : le rappel de fin arrive
                return
            attendre(ECRITURE_S)


# ---------------------------------------------------------------- au démarrage
class Reprise:
    """Positions laissées par des lectures interrompues (coupure de courant, plantage), à rendre à Kodi une seule fois chacune.
    Au démarrage, coupure.json est DÉPLACÉ dans coupure-attente.json (même dossier, écriture durable), qui n'est effacé que lorsque la
    position est rendue, que Kodi en sait plus, que le titre est vu, ou après ATTENTE_DEMARRAGES démarrages sans succès (abandon noté).
    Une lecture d'un autre titre réécrit coupure.json sans toucher aux positions en attente ; deux coupures rapprochées gardent les deux."""
    def __init__(self, chemin, profil, monotone=time.monotonic, journal=lambda t: None):
        self.chemin, self.profil, self.monotone, self.journal = chemin, profil, monotone, journal
        self.attente = os.path.join(os.path.dirname(chemin), ATTENTE)
        self.jusqua, self.prochain = monotone() + ESSAIS_S, 0.0
        autres, liste = lire_attente(self.attente, profil)
        d = lire(chemin)
        if d is None:
            if os.path.exists(chemin):
                effacer(chemin)                      # abîmé : ignoré et retiré
        elif d["profil"] == profil:
            if MIN_S < d["pos"] < PART_MAX * d["total"]:
                liste = [x for x in liste if x["fichier"] != d["fichier"]] + [dict(d, demarrages=0)]
        # fichier d'un autre profil : on n'y touche pas
        garde = []
        for x in liste:
            x["demarrages"] = x.get("demarrages", 0) + 1
            if x["demarrages"] > ATTENTE_DEMARRAGES:
                self.journal("coupure : abandon après %d démarrages (%s)" % (ATTENTE_DEMARRAGES, x["genre"]))
            else:
                garde.append(x)
        self.liste, self.autres = garde, autres
        if self._ranger() and d is not None and d["profil"] == profil:
            effacer(chemin)                          # déplacé (ou inutile) : effacé seulement après l'écriture durable de l'attente

    def _ranger(self):
        """Écrit l'attente (durable), ou l'efface si elle est vide. -> True si c'est fait."""
        tout = self.autres + self.liste
        if not tout:
            effacer(self.attente)
            return True
        return ecrire_fichier(self.attente, {"positions": tout})

    def en_attente(self):
        return bool(self.liste)

    def oublier(self, fichier=None):
        """Une lecture du même fichier est partie : Kodi gérera lui-même sa reprise."""
        reste = [x for x in self.liste if fichier is not None and x["fichier"] != fichier]
        if len(reste) != len(self.liste):
            self.liste = reste
            self._ranger()

    def _retirer(self, e):
        self.liste = [x for x in self.liste if x is not e]
        self._ranger()

    def tenter(self, rpc, condition, existe, notifier=lambda t: None):
        """Un essai pour chaque position en attente. -> 'rendue' (au moins une), 'attendre' (nouvel essai plus tard) ou 'rien'.
        rpc(méthode, paramètres) ; condition(nom) -> bool (conditions Kodi) ; existe(chemin local) -> bool ; notifier(texte).
        Après 30 min sans succès, plus aucun essai jusqu'au prochain démarrage (la position reste en attente sur le disque)."""
        if not self.liste:
            return "rien"
        t = self.monotone()
        if t > self.jusqua:
            self.liste = []                          # en mémoire seulement : le fichier d'attente est gardé
            return "rien"
        if t < self.prochain:
            return "attendre"
        self.prochain = t + ESSAI_PAS_S
        occupe = lambda: condition("Player.HasMedia")
        if occupe() or condition("Library.IsScanningVideo"):
            return "attendre"
        rendue = False
        for e in list(self.liste):
            r = self._un(e, rpc, existe, occupe, notifier)
            if r != "attendre":
                self._retirer(e)
            rendue = rendue or r == "rendue"
        return "rendue" if rendue else ("attendre" if self.liste else "rien")

    def _un(self, e, rpc, existe, occupe, notifier):
        if "://" not in e["fichier"] and not existe(e["fichier"]):
            return "attendre"                        # disque pas encore prêt
        try:
            d = (rpc("Files.GetFileDetails", {"file": e["fichier"], "media": "video", "properties": ["resume", "playcount"]}) or {}).get("filedetails")
        except Exception:
            d = None
        if not isinstance(d, dict):
            return "attendre"                        # fiche absente (supprimée) ou Kodi pas prêt : rien n'est écrit
        vu = d.get("playcount")
        if isinstance(vu, int) and vu > 0:
            return "rien"                            # déjà vu : on n'y touche pas
        deja = _nombre((d.get("resume") or {}).get("position") if isinstance(d.get("resume"), dict) else None) or 0
        if deja >= e["pos"] - PLUS_LOIN_S:
            return "rien"                            # Kodi en sait plus (ou autant)
        if not ecrire_kodi(rpc, e["fichier"], max(0, e["pos"] - RECUL_S), e["total"], occupe=occupe):
            return "attendre"
        h, mn = divmod(int(e["pos"]) // 60, 60)
        notifier("Lecture interrompue : reprise à %s%s" % ("%d h %02d" % (h, mn) if h else "%d min" % mn, (" · " + e["titre"]) if e["titre"] else ""))
        return "rendue"
