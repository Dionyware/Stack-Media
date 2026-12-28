# -*- coding: utf-8 -*-
# Repris de Moonlight (Skolven), version 4.1.1, fichier d'origine plugin.video.moonlight/resources/lib/lum/disks.py, GPL-2.0-or-later, adapté pour Stack-Media
"""Disques USB montés et éjection. Python pur, sans module de Kodi (essais hors box).
Règles : jamais de démontage forcé (-f) ni paresseux (-l) ; seuls les disques USB montés sous /var/media sont proposés ; un disque qui porte aussi
le démarrage (/flash) ou le stockage (/storage) ne l'est jamais ; démarrage non identifié = rien n'est proposé."""
import errno
import os
import re
import subprocess
import time

MEDIA = "/var/media"
MOUNTINFO, PROC, SYS, UUID = "/proc/self/mountinfo", "/proc", "/sys", "/dev/disk/by-uuid"
MARQUE = ".udevil-mount-point"          # posé par udevil dans les dossiers qu'il crée
ESSAIS, PAUSE = 3, 1.0                  # le service usb-bibliotheque ouvre le dossier une fraction de seconde toutes les 5 s
LIBERATION = 20                         # ntfs-3g finit d'écrire après le démontage


class Illisible(Exception):
    """L'état des montages n'a pas pu être lu : ne rien conclure."""


def oct_(p):
    return p.encode("utf-8", "surrogateescape")


# Lecture des montages : principe de source() et parts() de Moonlight 4.1.1 (lum/disks.py), réécrit sur mountinfo et sysfs
def montages():
    """[(maj:min, dossier, source)], dans l'ordre du noyau."""
    def clair(b):
        return re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m.group(1), 8)]), b).decode("utf-8", "surrogateescape")
    try:
        with open(MOUNTINFO, "rb") as f:
            lignes = f.read().splitlines()
        out = []
        for l in lignes:
            c = l.split(b" ")
            out.append((c[2].decode(), clair(c[4]), clair(c[c.index(b"-", 6) + 2])))
        return out
    except (OSError, ValueError, IndexError) as e:
        raise Illisible(str(e))


def disque_de(majmin, source):
    """Dossier sysfs du disque entier qui porte ce montage, '' si ce n'est pas un périphérique."""
    for p in ("%s/dev/block/%s" % (SYS, majmin), "%s/class/block/%s" % (SYS, os.path.basename(source)) if source.startswith("/dev/") else ""):
        if p and os.path.isdir(p):
            p = os.path.realpath(p)
            return os.path.dirname(p) if os.path.exists(p + "/partition") else p
    return ""


class Disque:
    def __init__(self, sysfs):
        self.sys, self.dev, self.parts = sysfs, "/dev/" + os.path.basename(sysfs), []      # parts : [(source, dossier)]

    @property
    def dossiers(self):
        return [d for _, d in self.parts]

    @property
    def nom(self):
        return " + ".join(sorted(os.path.basename(d) for d in self.dossiers))


def sous_media(dossier):
    return os.path.dirname(dossier) == MEDIA


def ejectables():
    """Disques USB qu'on peut proposer d'éjecter."""
    par, fixes = {}, {}
    for mm, dossier, source in montages():
        s = disque_de(mm, source)
        if dossier in ("/", "/flash", "/storage"):
            fixes[dossier] = s
        if s:
            par.setdefault(s, Disque(s)).parts.append((source, dossier))
    if not (fixes.get("/flash") and fixes.get("/storage")):       # démarrage non identifié : dans le doute, rien
        return []
    return sorted((d for s, d in par.items() if s not in fixes.values() and re.search(r"/usb\d+/", s) and all(sous_media(x) for x in d.dossiers)), key=lambda d: d.nom)


def trouver(nom):
    return next((d for d in ejectables() if d.nom == nom), None)


def occupants(dossiers):
    """Noms des programmes qui ont un fichier ouvert (ou leur dossier courant) sur ces montages."""
    cibles, out = [oct_(d) for d in dossiers], set()
    for pid in os.listdir(PROC):
        if not pid.isdigit():
            continue
        base = oct_("%s/%s" % (PROC, pid))
        liens = [base + b"/cwd", base + b"/root"]
        try:
            liens += [base + b"/fd/" + x for x in os.listdir(base + b"/fd")]
        except OSError:
            pass
        for l in liens:
            try:
                c = os.readlink(l)
            except OSError:
                continue
            if any(c == d or c.startswith(d + b"/") for d in cibles):
                try:
                    with open(base + b"/comm", "rb") as f:
                        out.add(f.read().decode("utf-8", "replace").strip())
                except OSError:
                    out.add("?")
                break
    return sorted(out)


# Repris de Moonlight 4.1.1, lum/disks.py, command() ; adapté : une commande trop longue n'est ni tuée ni attendue
def commande(*args, delai=40):
    """Vrai si la commande a réussi dans le délai."""
    try:
        return subprocess.Popen([oct_(a) for a in args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(delai) == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def unites(sources):
    """Unités systemd qui tiennent ces partitions : relevées sur la box ; à défaut, le nom que CoreELEC leur donne."""
    try:
        r = subprocess.run(["systemctl", "list-units", "--all", "--plain", "--no-legend", "--no-pager", "udevil-mount@*"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=15).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        r = ""
    vues = {}
    for l in r.splitlines():
        m = re.match(r"\s*(\S+?@(\S+)\.service)\b", l)
        if m:
            vues[re.sub(r"\\x([0-9a-f]{2})", lambda x: chr(int(x.group(1), 16)), m.group(2).replace("-", "/"))] = m.group(1)
    # nom de repli : échappement repris de release() (Moonlight 4.1.1, lum/disks.py)
    return [vues.get(s) or "udevil-mount@%s.service" % s.replace("-", "\\x2d").replace("/", "-") for s in sources]


def monte(source, dossier):
    return any(d == dossier or s == source for _, d, s in montages())


def nettoyer(dossier):
    """Retire le dossier vide laissé par un démontage sans udevil. Il ne doit rester que la marque d'udevil : sinon, on n'y touche pas."""
    try:
        if sous_media(dossier) and not any(d == dossier for _, d, _ in montages()) and set(os.listdir(oct_(dossier))) <= {oct_(MARQUE)}:
            if os.path.exists(oct_(dossier + "/" + MARQUE)):
                os.unlink(oct_(dossier + "/" + MARQUE))
            os.rmdir(oct_(dossier))
    except OSError:
        pass


def demonter(source, dossier, garde):
    """Vrai si la partition n'est plus montée. udevil (l'outil de CoreELEC) d'abord, umount ensuite ; aucun des deux n'est forcé."""
    for n in range(ESSAIS):
        if n:
            time.sleep(PAUSE)
        if garde():
            return False
        for c in (("udevil", "--umount", source), ("umount", dossier)):
            commande(*c)
            if not monte(source, dossier):
                nettoyer(dossier)
                return True
    return False


def libere(dev):
    """Attend que plus rien ne tienne le disque, puis vide son cache. Une ouverture exclusive échoue tant qu'une partition est montée quelque part."""
    fin = time.monotonic() + LIBERATION
    while True:
        try:
            f = os.open(dev, os.O_RDONLY | os.O_EXCL | os.O_CLOEXEC)
            try:
                os.fsync(f)
            finally:
                os.close(f)
            return True
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.ENXIO, errno.ENODEV):       # déjà débranché, après le démontage
                return True
            if time.monotonic() >= fin:
                return False
        time.sleep(0.5)


# Déroulé de release() (Moonlight 4.1.1, lum/disks.py), réécrit : contrôles répétés, démontage avant l'arrêt de l'unité (l'arrêt masque les échecs),
# veille « -y » au lieu de « -Y », port USB laissé en service
def ejecter(nom, garde):
    """-> (état, détail). garde() rend '' si l'on peut continuer, sinon la raison ('lecture', 'analyse').
    États : ok, absent, lecture, analyse, occupe, partiel, retenu, ecriture."""
    d = trouver(nom)                                # relu maintenant : la liste affichée peut être ancienne
    if not d:
        return "absent", ""
    r = garde()
    if r:
        return r, ""
    q = occupants(d.dossiers)
    if q:
        return "occupe", ", ".join(q)
    if not commande("sync", delai=120):
        return "ecriture", ""
    faits = 0
    for source, dossier in sorted(d.parts, key=lambda x: x[1], reverse=True):
        if not demonter(source, dossier, garde):
            return "partiel" if faits else (garde() or "occupe"), ", ".join(occupants([dossier]))
        faits += 1
    for u in unites([s for s, _ in d.parts]):
        commande("systemctl", "stop", u)
    if not libere(d.dev):
        return "retenu", ""
    commande("hdparm", "-y", d.dev)                 # sans effet sur une clé : le disque est déjà libre
    return "ok", ""


def uuid_de(source):
    try:
        for n in os.listdir(UUID):
            if os.path.realpath(UUID + "/" + n) == os.path.realpath(source):
                return n
    except OSError:
        pass
    return ""


def presents():
    """{nom: uuid ou ''} : montages de /var/media, et dossiers non vides qui n'en sont pas (même règle que usb-bibliotheque)."""
    out = {os.path.basename(d): uuid_de(s) for _, d, s in montages() if sous_media(d)}
    try:
        for n in os.listdir(oct_(MEDIA)):
            nom = n.decode("utf-8", "surrogateescape")
            try:
                if nom not in out and set(os.listdir(oct_(MEDIA) + b"/" + n)) - {oct_(MARQUE)}:
                    out[nom] = ""
            except OSError:
                pass
    except FileNotFoundError:
        pass
    except OSError as e:
        raise Illisible(str(e))
    return out


# Repris de Moonlight 4.1.1, lum/mydisks.py, room() et size()
def place(dossier):
    """(octets libres, total), ou None."""
    try:
        s = os.statvfs(oct_(dossier))
        return s.f_bavail * s.f_frsize, s.f_blocks * s.f_frsize
    except OSError:
        return None


def taille(n):
    """« 1,8 To », « 320 Go »."""
    return ("%.1f To" % (n / 1e12) if n >= 1e12 else "%d Go" % round(n / 1e9)).replace(".", ",")
