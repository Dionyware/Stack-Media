#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), commit 95dacb0 (version 4.4.0), fichiers d'origine
# plugin.video.moonlight/resources/lib/lum/scenes.py (fonctions gently, read) et lum/tracks.py (number, parts, identifiants Matroska),
# adapté pour Stack-Media (lot A « scène cachée », 30/12/2026) : lecture par open() dans le conteneur jetable de la sonde au lieu de
# xbmcvfs sur la box, octets lus comptés, rien d'autre n'est lu que l'en-tête (256 Ko) et l'index (Cues, 12 Mo au plus).
"""mkv_index.py : heures des répliques de chaque piste de sous-titres d'un fichier Matroska, lues dans son INDEX (Cues) seulement.

Aucune image ni aucun son n'est lu : l'en-tête (256 Ko), puis le bloc Tracks s'il est loin, puis le bloc Cues (le plus souvent quelques
centaines de Ko). Lecture par morceaux de 128 Ko avec 20 ms de pause. Exécuté dans le conteneur jetable de sonde.py (réseau coupé,
lecture seule). Sortie : [{"lang", "name", "forced", "deaf", "at": [secondes]}]."""
import re
import time

SEGMENT, SEEK, SEEK_ID, SEEK_AT, TRACKS, TRACK, CLUSTER = 0x18538067, 0x4DBB, 0x53AB, 0x53AC, 0x1654AE6B, 0xAE, 0x1F43B675
CUES, INFO, SEEKHEAD = 0x1C53BB6B, 0x1549A966, 0x114D9B74
MOST = 12 << 20                                  # un index plus gros n'est pas normal
PIECE = 128 << 10
DEAF = re.compile(r"sdh|malentendant|sourd|\bcc\b|hearing", re.I)


def number(b, i, whole=False):
    """Nombre à longueur variable du format Matroska : (valeur, position suivante)."""
    n = next(k for k in range(8) if b[i] & (0x80 >> k))
    v = int.from_bytes(b[i:i + n + 1], "big")
    return (v if whole else v & ((1 << (7 * (n + 1))) - 1)), i + n + 1


def parts(b, i, end):
    """(identifiant, début, taille) de chaque élément."""
    while i < min(end, len(b)):
        k, i = number(b, i, True)
        s, i = number(b, i)
        yield k, i, s
        i += s


class Lecteur:
    """Fichier ouvert en lecture seule ; compte les octets lus."""
    def __init__(self, f, pause=0.02):
        self.f, self.lu, self.pause = f, 0, pause

    def gently(self, at, size):
        """Lecture par petits morceaux, pour ne jamais gêner une autre lecture du disque."""
        self.f.seek(at, 0)
        out = bytearray()
        while len(out) < size:
            b = self.f.read(min(PIECE, size - len(out)))
            if not b:
                break
            out += b
            self.lu += len(b)
            if self.pause:
                time.sleep(self.pause)
        return bytes(out)


def read(lect):
    """[{'lang', 'name', 'forced', 'deaf', 'at': [secondes]}] des sous-titres du fichier."""
    b = lect.gently(0, 256 << 10)
    if b[:4] != b"\x1a\x45\xdf\xa3":
        return []
    _, i = number(b, 0, True)
    s, i = number(b, i)
    k, i = number(b, i + s, True)
    _, base = number(b, i)
    if k != SEGMENT:
        return []
    where, scale, subs = {}, 1000000, {}

    def tracks_in(data, a, end):
        for k2, p2, s2 in parts(data, a, end):
            if k2 == TRACK:
                d = {k3: data[p3:p3 + s3] for k3, p3, s3 in parts(data, p2, p2 + s2)}
                if d.get(0x83) == b"\x11":
                    text = lambda x: d.get(x, b"").rstrip(b"\0").decode("utf-8", "replace")
                    subs[int.from_bytes(d[0xD7], "big")] = {"lang": text(0x22B59C) or "eng", "name": text(0x536E), "forced": d.get(0x55AA) == b"\x01",
                                                            "deaf": d.get(0x55AB) == b"\x01" or bool(DEAF.search(text(0x536E))), "at": []}

    for k, p, s in parts(b, base, len(b)):
        if k == CLUSTER:
            break
        if k == SEEKHEAD:
            for _, p2, s2 in parts(b, p, p + s):
                d = {k3: b[p3:p3 + s3] for k3, p3, s3 in parts(b, p2, p2 + s2)}
                where[int.from_bytes(d.get(SEEK_ID, b""), "big")] = base + int.from_bytes(d.get(SEEK_AT, b""), "big")
        elif k == INFO:
            d = {k2: b[p2:p2 + s2] for k2, p2, s2 in parts(b, p, p + s)}
            scale = int.from_bytes(d.get(0x2AD7B1, b""), "big") or scale
        elif k == TRACKS and p + s <= len(b):
            tracks_in(b, p, p + s)

    def block(want):
        at = where.get(want)
        if not at:
            return b""
        head = lect.gently(at, 16)
        k2, i2 = number(head, 0, True)
        size, i2 = number(head, i2)
        return lect.gently(at + i2, size) if k2 == want and size <= MOST else b""

    if not subs:
        data = block(TRACKS)
        tracks_in(data, 0, len(data))
    data = block(CUES) if subs else b""
    for k, p, s in parts(data, 0, len(data)):
        when = None
        for k2, p2, s2 in parts(data, p, p + s):
            if k2 == 0xB3:
                when = int.from_bytes(data[p2:p2 + s2], "big") * scale / 1e9
            elif k2 == 0xB7 and when is not None:
                n = next((int.from_bytes(data[p3:p3 + s3], "big") for k3, p3, s3 in parts(data, p2, p2 + s2) if k3 == 0xF7), 0)
                if n in subs:
                    subs[n]["at"].append(when)
    return [dict(x, at=sorted(x["at"])) for x in subs.values()]


def lire_fichier(chemin, pause=0.02):
    """-> (pistes, octets lus). Fichier qui n'est pas un Matroska, coupé ou abîmé : ([], octets lus), jamais d'exception."""
    if not chemin.lower().endswith((".mkv", ".mk3d")):
        return [], 0
    with open(chemin, "rb") as f:
        lect = Lecteur(f, pause)
        try:
            return read(lect), lect.lu
        except (ValueError, IndexError, KeyError, StopIteration, RuntimeError):
            return [], lect.lu
