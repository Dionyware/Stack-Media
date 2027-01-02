#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Repris de Moonlight (Skolven), commit 95dacb0 (version 4.4.0), fichier d'origine plugin.video.moonlight/resources/lib/lum/atmos.py.
# Mention d'origine conservée (CREDITS.txt de Moonlight) : « Lecture des positions Atmos : format étudié dans truehdd et oamd, par
# Rainbaby (Apache 2.0). Code réécrit pour Moonlight. »
# Repris TELS QUELS : SYNC, MUTE, BEDS, FIELDS, Bits, payloads, program, objects, element.
# Adapté pour Stack-Media (dv-atmos-station-20261231, 31/12/2026) : Reader compte les unités depuis le début de la piste (et non par
# morceau lu) et peut sauter l'analyse d'une unité dont le relevé est déjà pris (filtre) ; Releves (relevés à pas fixe, sur un octet)
# et principal() (lecture d'une piste TrueHD COPIÉE sur l'entrée standard, dans le conteneur de sonde sans réseau) sont nouveaux.
"""atmos_oamd.py : positions des objets Dolby Atmos d'une piste TrueHD, lues dans ses métadonnées d'objets (OAMD). Aucun son n'est décodé.

La piste arrive sur l'entrée standard telle que la donne « ffmpeg -map 0:N -c copy -f truehd - » (copie, sans réencodage). Une unité
TrueHD dure 40 échantillons, soit 1/1200 s à 48 ou 96 kHz : l'heure d'une position est son numéro d'unité / 1200 (--flux UNITES_PAR_S).

Sortie (sortie standard) : une ligne JSON d'en-tête, puis une ligne en base64 des relevés (format : voir Releves.paquet).
  python3 -I atmos_oamd.py --flux 1200 [--par-s 10] [--objets 16] < piste.thd
Code 0 ; une piste sans aucune position rend « "positions": 0 » (TrueHD sans Atmos)."""
import base64
import json
import math
import sys

SYNC = b'\xf8\x72\x6f\xba'
MUTE = -128                                      # gain d'un objet silencieux
BEDS = ((0, 1), (2,), (3,), (4, 5), (6, 7), (8, 9), (10, 11), (12, 13), (14, 15), (16,))
FIELDS = (4, 8, 10, 14, 15, 30, 0, 0)


class Bits:
    """Lecture bit à bit."""

    def __init__(self, b):
        self.v, self.n, self.at = int.from_bytes(b, 'big'), len(b) * 8, 0

    def get(self, n=1):
        self.at += n
        if self.at > self.n:
            raise ValueError('fin')
        return self.v >> (self.n - self.at) & ((1 << n) - 1)

    def signed(self, n):
        x = self.get(n)
        return x - (1 << n) if x >> (n - 1) else x

    def more(self, n, most):
        """Nombre rallongé par groupes de n bits."""
        v = 0
        for k in range(most):
            v += self.get(n)
            if not self.get():
                break
            v = (v + 1) << n
        return v


def payloads(b):
    """Métadonnées d'objets contenues dans une trame « evolution »."""
    r, out = Bits(b), []
    if r.get(2) == 3:
        r.more(2, 16)
    if r.get(3) == 7:
        r.more(3, 10)
    while True:
        k = r.get(5)
        if not k:
            return out
        late = r.more(11, 2) if r.get() else None
        for n, most in ((11, 2), (2, 16)):
            if r.get():
                r.more(n, most)
        if r.get():
            r.get(8)
        if not r.get():
            lined = r.get() if late is None else 0
            if lined:
                r.get(2)
            if late is not None or lined:
                r.get(7)
        size = r.more(8, 4)
        data = r.get(size * 8).to_bytes(size, 'big') if size else b''
        if k == 11:
            out.append((late or 0, data))


def program(r, count):
    """(nombre de canaux fixes, étiquettes de ces canaux)."""
    if r.get():
        return (1, [3]) if r.get() else (0, [])
    what, beds, fields = r.get(4), [], 0
    if what & 1:
        r.get()
        for _ in range(r.get(3) + 2 if r.get() else 1):
            if r.get():
                beds.append(3)
            elif r.get():
                m = r.get(10)
                beds += [c for i, g in enumerate(BEDS) if m >> i & 1 for c in g]
            else:
                m = r.get(17)
                beds += [c for c in range(17) if m >> c & 1]
    if what & 2:
        fields = FIELDS[r.get(3)]
    if what & 4 and r.get(5) == 31:
        r.get(7)
    if what & 8:
        r.get((r.get(4) + 1) * 8)
    return len(beds) + fields, beds


def objects(b):
    """[(x, y, z, gain, taille)] des sons en mouvement : x de gauche à droite, y de l'écran au fond, z du sol au plafond. None pour ceux qui se taisent."""
    r = Bits(b)
    if r.get(2):
        raise ValueError('version')
    count = r.get(5)
    count += r.get(7) + 1 if count == 31 else 1
    fixed, beds = program(r, count)
    other = r.get()
    parts = r.get(4)
    parts += r.get(5) if parts == 15 else 0
    for _ in range(parts):
        kind, size = r.get(4), (r.more(4, 4) + 1) * 8
        end = r.at + size
        if other:
            r.get(4)
        r.get()
        if kind == 1:
            return element(r, count, fixed), beds
        r.at = end
    return [], beds


def element(r, count, fixed):
    k = r.get(2)
    if k == 1:
        r.get(2)
    elif k == 2:
        r.get(5)
    blocks = r.get(3) + 1
    for _ in range(blocks):
        r.get(6)
        if r.get(2) == 3:
            r.get(4) if r.get() else r.get(11)
    if not r.get():
        r.get(5)
    out, before = [], [0] * blocks
    for i in range(count):
        gain, spot, wide, last = MUTE, (.5, .5, 0.), 0., None
        for n in range(blocks):
            off = r.get()
            how = 0 if off else 1 if not n else r.get(2)
            if how == 0:
                gain = MUTE
            elif how in (1, 3):
                if n == 0:
                    gain = MUTE
                what = 3 if how == 1 else r.get(2)
                if what & 1:
                    g = r.get(2)
                    if g == 2:
                        g = r.get(6)
                        gain = 15 - g if g <= 14 else 14 - g
                    else:
                        gain = 0 if g == 0 else MUTE if g == 1 else before[n] if i else 0
                if what & 2 and not r.get():
                    r.get(5)
            before[n] = gain
            how = 0 if off or i < fixed else 1 if not n else r.get(2)
            if how == 0:
                spot, wide = (.5, .5, 0.), 0.
            elif how in (1, 3):
                what = 15 if how == 1 else r.get(4)
                if what & 1:
                    if n and r.get():
                        spot = spot[0] + r.signed(3) / 62, spot[1] + r.signed(3) / 62, spot[2] + r.signed(3) / 15
                    else:
                        x, y = r.get(6) / 62, r.get(6) / 62
                        spot = x, y, (1 if r.get() else -1) * r.get(4) / 15
                    spot = min(1, max(0, spot[0])), min(1, max(0, spot[1])), min(1, max(-1, spot[2]))
                    if r.get() and not r.get():
                        r.get(4)
                if what & 2:
                    r.get(4)
                if what & 4:
                    s = r.get(2)
                    wide = r.get(5) / 31 if s == 1 else max(r.get(5), r.get(5), r.get(5)) / 31 if s == 2 else 0.
                if what & 8 and r.get():
                    r.get(5)
                r.get()
            if r.get():
                r.get((r.get(4) + 1) * 8)
            last = None if off or gain == MUTE else (round(spot[0], 3), round(spot[1], 3), round(spot[2], 3), gain, round(wide, 2))
        if i >= fixed:
            out.append(last)
    return out


class Reader:
    """Découpe une piste TrueHD en unités, et rend les positions trouvées. Une seule instance par piste lue.
    Stack-Media : self.unites compte les unités depuis le début de la piste ; filtre(unite) faux = unité non analysée (relevé déjà pris) ;
    rendre(unite, objets, canaux fixes), s'il est donné, reçoit chaque position aussitôt lue (le filtre en tient compte dans le même morceau)."""

    def __init__(self, filtre=None, rendre=None):
        self.subs = self.flags = 0
        self.rest = b''
        self.unites = 0
        self.filtre, self.rendre = filtre, rendre

    def feed(self, data):
        """[(numéro d'unité depuis le début de la piste, objets, canaux fixes)]. Une unité dure 1/1200 s."""
        b, out, i = self.rest + data, [], 0
        if not self.subs:
            i = b.find(SYNC) - 4
            if i < 0:
                self.rest = b[-8:]
                return out
        while i + 32 <= len(b):
            size = (b[i] << 8 & 0xf00 | b[i + 1]) * 2
            if size < 8:
                i = max(i + 4, b.find(SYNC, i + 8) - 4)
                continue
            if i + size > len(b):
                break
            at = i + 4
            if b[at:at + 4] == SYNC:
                self.flags, self.subs = b[i + 14] << 8 | b[i + 15], b[i + 20] >> 4
                at += 28 + (2 + (b[i + 30] >> 4) * 2 if b[i + 29] & 1 else 0)
            n = self.unites
            if self.flags & 0x1000 and (self.filtre is None or self.filtre(n)):
                stop = 0
                for _ in range(self.subs):
                    stop = (b[at] << 8 & 0xf00 | b[at + 1]) * 2
                    at += 4 if b[at] & 0x80 else 2
                at += stop
                if at + 6 < i + size:
                    room, size2 = (b[at] << 8 & 0xf00 | b[at + 1]) * 2, b[at + 2] << 8 & 0xf00 | b[at + 3]
                    if size2 and size2 + 3 <= room and at + 4 + size2 <= i + size:
                        try:
                            lus = [(n,) + objects(p) for _, p in payloads(b[at + 4:at + 4 + size2])]
                        except (ValueError, IndexError):
                            lus = []
                        if self.rendre:
                            for x in lus:
                                self.rendre(*x)
                        else:
                            out += lus
            i += size
            self.unites += 1
        self.rest = b[i:]
        return out


# ----------------------------------------------------------------------------------------- Stack-Media : relevés à pas fixe
MUET = 255                                       # octet d'un objet qui se tait (ou pas encore placé)
ECHELLE = 250                                    # x, y, z de 0 à 1 -> 0 à 250


class Releves:
    """Positions ramenées à par_s relevés par seconde. Une position OAMD vaut jusqu'à la suivante : un relevé sans nouvelle position
    reprend la précédente. Chaque relevé = `objets` x 3 octets (x, y, z de 0 à 250 ; 255, 255, 255 = muet). Seule la PREMIÈRE position
    de chaque relevé est analysée (filtre du Reader) : le reste de la piste est seulement découpé, jamais décodé."""

    def __init__(self, unites_s=1200.0, par_s=10, objets=16):
        self.unites_s, self.par_s, self.most = float(unites_s), int(par_s), int(objets)
        self.b = bytearray()                     # relevés déjà fermés, `most` objets chacun
        self.courant = bytes([MUET]) * (3 * self.most)
        self.k = 0                               # numéro du relevé en cours
        self.pris = -1                           # dernier relevé qui a reçu une position
        self.vus = 0                             # objets dynamiques les plus nombreux vus dans une position
        self.positions = 0

    def releve(self, unite):
        return int(unite * self.par_s / self.unites_s)

    def filtre(self, unite):
        return self.releve(unite) != self.pris

    def _jusqua(self, k):
        while self.k < k:
            self.b += self.courant
            self.k += 1

    def ajouter(self, unite, objs, fixes=None):
        k = self.releve(unite)
        if k == self.pris:
            return
        self._jusqua(k)
        o = bytearray([MUET]) * (3 * self.most)
        for j, p in enumerate((objs or [])[:self.most]):
            if p:
                z = min(1.0, max(0.0, p[2]))     # sous le sol (z < 0) : ramené au sol
                o[3 * j:3 * j + 3] = bytes((round(p[0] * ECHELLE), round(p[1] * ECHELLE), round(z * ECHELLE)))
        self.vus = max(self.vus, min(self.most, len(objs or [])))
        self.courant, self.pris = bytes(o), k
        self.positions += 1

    def finir(self, unites):
        """Ferme les relevés jusqu'à la fin de la piste (unites = unités lues)."""
        self._jusqua(max(self.k, math.ceil(unites * self.par_s / self.unites_s)))

    def paquet(self):
        """Octets des relevés, ramenés aux `vus` premiers objets : relevé k, objet j -> octets [(k * vus + j) * 3 .. + 3[ = x, y, z."""
        n, w = self.vus, 3 * self.most
        if not n:
            return b''
        return b''.join(bytes(self.b[k * w:k * w + 3 * n]) for k in range(len(self.b) // w))


def principal(a, entree=None, sortie=None):
    def opt(nom, defaut):
        return a[a.index(nom) + 1] if nom in a and a.index(nom) + 1 < len(a) else defaut
    entree = entree or sys.stdin.buffer
    sortie = sortie or sys.stdout
    rel = Releves(float(opt('--flux', '1200')), int(opt('--par-s', '10')), int(opt('--objets', '16')))
    lec = Reader(rel.filtre, rel.ajouter)
    octets = 0
    while True:
        bloc = entree.read(1 << 20)
        if not bloc:
            break
        octets += len(bloc)
        lec.feed(bloc)
    rel.finir(lec.unites)
    p = rel.paquet()
    sortie.write(json.dumps({'octets_lus': octets, 'unites': lec.unites, 'unites_s': rel.unites_s, 'par_s': rel.par_s, 'objets': rel.vus,
                             'positions': rel.positions, 'releves': (len(p) // (3 * rel.vus)) if rel.vus else 0}) + '\n')
    sortie.write(base64.b64encode(p).decode() + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(principal(sys.argv[1:]))
