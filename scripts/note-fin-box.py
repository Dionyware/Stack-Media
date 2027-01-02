#!/usr/bin/env python3
"""Pose de la question « Ton avis ? » à la fin d'un film sur la box AM6B+ : service.reperes.saut 1.4.0 (28/12/2026).
  --simuler      LECTURE SEULE : état de la box et liste des fichiers qui changeraient
  --appliquer    copie datée (box et station), dépôt fichier par fichier, relecture par somme, rechargement de l'add-on
  --retour TS    remet les fichiers de la copie TS et retire ceux qui étaient nouveaux
  --verifier     code 0 si la box a exactement les fichiers du kit
Fichiers : tout service.reperes.saut, et rien d'autre. Aucun fichier du skin, aucun ReloadSkin, aucun redémarrage de Kodi. Un fichier de la box
qui n'est ni l'ancien connu ni le nouveau = modifié ailleurs : arrêt sans rien écrire.
Gardes : CoreELEC, aucune lecture, personne à la télécommande depuis 2 min, KODI-VERROU (prise atomique).
Même mécanique que seance-fin-box.py."""
import hashlib, json, os, subprocess, sys, time
ICI = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.join(os.path.dirname(ICI), "plan", "am6b", "kit")
PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"; RSSH = PILE + "/outils/box/kodi-rssh.sh"
AD = "/storage/.kodi/addons"; BOX = "/storage/backup-claude-%s-notefin"; ST = PILE + "/sauvegardes/note-fin/%s"
SA = "service.reperes.saut"
# sommes d'avant : 1.3.0, identique dans le dépôt (8624398) et sur la box (copie des add-ons du 27/12/2026)
ANCIENS = {
    "service.reperes.saut/addon.xml": ("b48995586159053d31776867fc81bffce1997fc723321bb98a21a2cef062cfea",),
    "service.reperes.saut/icon.png": ("162c9dc122026a2014d1e7a318e8ab84bedaeb9da6965a8d197c7ab769f38792",),
    "service.reperes.saut/main.py": ("bb53857b42b9fbf5d3f5cd513d9e0c36a6fa4c954c6f9b9499439885b4b8613f",),
    "service.reperes.saut/resources/language/resource.language.en_gb/strings.po": ("c0483e97a610857097593ea5ff7e18fdd552cd72a69a9f8f83f1a45afa90eb9a",),
    "service.reperes.saut/resources/language/resource.language.fr_fr/strings.po": ("a3269769892d2e25fa3c57c5dcadea791b4f0f8f422fcbb2626117a294c322db",),
    "service.reperes.saut/resources/lib/saut.py": ("f7f75543df6ff6f546ffdfb020d5d21bf2d5759674ee484f32843d5250c7134c",),
    "service.reperes.saut/resources/lib/suite.py": ("43b93ecdc77184071bac98d7e5469a97297e56008676a5df19967e2cf51b2858",),
    "service.reperes.saut/resources/settings.xml": ("17b6584a3021cc4fab71d3ddd172daab227f57252b3ed9d6a7bbb65fb9eb58b3",),
    "service.reperes.saut/resources/skins/default/1080i/saut-bouton.xml": ("387247234cc5fc07bae643b74cbdb0d07d2bebe89b0f1093a11cd6a82a8d65fb",),
    "service.reperes.saut/service.py": ("9900d2207cdbdfe84b8761490b7538921bb82feabbed2e2759a58dedc1b45e62",),
}


def rssh(cmd, entree=None):
    r = subprocess.run([RSSH, cmd], input=entree if entree is not None else b"", capture_output=True, timeout=120)
    if r.returncode:
        raise SystemExit("box : échec (%d) %s" % (r.returncode, r.stderr.decode("utf-8", "replace").strip()[-200:]))
    return r.stdout


def rpc(m, p=None):
    sys.path.insert(0, PILE + "/scripts")
    import lib_commun as lc
    return lc.kodi_rpc(m, p, timeout=15)


def somme(b):
    return hashlib.sha256(b).hexdigest()


def kit():
    """-> {chemin relatif à addons/: contenu}"""
    out = {}
    for d, ds, fs in os.walk(os.path.join(KIT, SA)):
        ds[:] = [x for x in ds if x != "__pycache__"]
        for f in fs:
            if not f.endswith(".pyc"):
                p = os.path.join(d, f); out[os.path.relpath(p, KIT)] = open(p, "rb").read()
    return out


def comparer(K):
    """-> (à écrire, dont nouveaux, modifiés ailleurs)"""
    if b'\nID="coreelec"' not in rssh("cat /etc/os-release"):
        raise SystemExit("la cible n'est pas la box CoreELEC : arrêt")
    r = rssh("cd %s && for f in %s; do if [ -f $f ]; then sha256sum $f; else echo absent $f; fi; done" % (AD, " ".join(sorted(K)))).decode()
    box = {l.split()[1]: l.split()[0] for l in r.splitlines() if l.strip()}
    if set(box) != set(K):
        raise SystemExit("relevé incomplet de la box : arrêt")
    a = [f for f in sorted(K) if box[f] != somme(K[f])]
    return a, [f for f in a if box[f] == "absent"], [f for f in a if box[f] != "absent" and box[f] not in ANCIENS.get(f, ())]


def libre():
    if rpc("Player.GetActivePlayers") != []:
        raise SystemExit("lecture en cours (ou lecteur illisible) : rien fait")
    if not rpc("XBMC.GetInfoBooleans", {"booleans": ["System.IdleTime(120)"]})["System.IdleTime(120)"]:
        raise SystemExit("quelqu'un utilise la télécommande : rien fait, réessayer dans 2 minutes")


def recharger():
    rssh('kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 5')
    rpc("Addons.SetAddonEnabled", {"addonid": SA, "enabled": False}); time.sleep(1)
    rpc("Addons.SetAddonEnabled", {"addonid": SA, "enabled": True}); time.sleep(1)
    d = rpc("Addons.GetAddonDetails", {"addonid": SA, "properties": ["version", "enabled"]})["addon"]
    print("%s %s %s" % (SA, d["version"], "activé" if d["enabled"] else "DÉSACTIVÉ : à réactiver"))
    if not d["enabled"]:
        raise SystemExit("add-on resté désactivé : %s" % SA)


class Verrou:
    def __enter__(self):
        try:
            fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit("KODI-VERROU tenu par une autre tâche : rien fait")
        os.write(fd, ("note-fin-box %d %s\n" % (os.getpid(), time.strftime("%F %T"))).encode()); os.close(fd)

    def __exit__(self, *a):
        os.remove(VERROU)


def poser(f, data):
    c = "%s/%s" % (AD, f)
    rssh("mkdir -p %s && cat > %s.claude-new && chmod 644 %s.claude-new && mv -f %s.claude-new %s" % (os.path.dirname(c), c, c, c, c), data)
    if rssh("sha256sum " + c).split()[0].decode() != somme(data):
        raise RuntimeError("relecture différente : " + f)


def restaurer(ts):
    b, s = BOX % ts, ST % ts
    j = json.load(open(s + "/journal.json", encoding="utf-8"))
    t = open(s + "/avant.tar", "rb").read()
    rssh("tar -C %s -xf -" % AD, t)
    if j["nouveaux"]:
        rssh("cd %s && rm -f %s" % (AD, " ".join(j["nouveaux"])))
    rssh("rm -rf %s/%s/__pycache__ %s/%s/resources/lib/__pycache__" % (AD, SA, AD, SA))
    r = dict(reversed(l.split()) for l in rssh("cd %s && sha256sum %s" % (AD, " ".join(sorted(j["avant"])))).decode().splitlines())
    if r != j["avant"]:
        raise SystemExit("retour incomplet : comparer avec %s et %s" % (s, b))


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour", "--verifier") or len(a) != (2 if mode == "--retour" else 1):
        print(__doc__); return 2
    if mode == "--retour":
        ts = a[1]
        if not (ts.replace("-", "").isdigit() and os.path.isfile(ST % ts + "/journal.json")):
            raise SystemExit("copie introuvable : " + ST % ts)
        libre()
        with Verrou():
            restaurer(ts); recharger()
        print("retour fait"); return 0
    K = kit(); ecrire, nouveaux, ailleurs = comparer(K)
    for f in ecrire:
        print("%-9s %s" % ("nouveau" if f in nouveaux else "AILLEURS" if f in ailleurs else "modifié", f))
    print("%d fichier(s) à écrire, %d déjà conforme(s)" % (len(ecrire), len(K) - len(ecrire)))
    if mode == "--verifier":
        return 1 if ecrire else 0
    if ailleurs:
        print("AILLEURS = la box a une version inconnue de ce script : à comparer avant toute pose"); return 1
    if mode == "--simuler" or not ecrire:
        print("simulation : rien n'est écrit" if ecrire else "déjà posé"); return 0
    libre()
    with Verrou():
        ts = time.strftime("%Y%m%d-%H%M%S"); s = ST % ts; b = BOX % ts
        os.makedirs(s, mode=0o700)
        anciens = [f for f in ecrire if f not in nouveaux]
        t = rssh("mkdir -p %s && cd %s && tar cf %s/avant.tar %s && cat %s/avant.tar" % (b, AD, b, " ".join(anciens), b))
        avant = dict(reversed(l.split()) for l in rssh("cd %s && sha256sum %s" % (AD, " ".join(anciens))).decode().splitlines())
        open(s + "/avant.tar", "wb").write(t)
        json.dump({"ts": ts, "nouveaux": nouveaux, "avant": avant}, open(s + "/journal.json", "w"), indent=1)
        print("copie : %s (box), %s (station)" % (b, s))
        try:
            for f in sorted(ecrire, key=lambda f: f.endswith("addon.xml")):      # addon.xml en dernier
                poser(f, K[f])
            rssh("rm -rf %s/%s/__pycache__ %s/%s/resources/lib/__pycache__" % (AD, SA, AD, SA))
            recharger()
        except BaseException as e:
            print("ÉCHEC (%s) : remise en place" % e); restaurer(ts); recharger(); return 1
    print("posé. Retour : %s --retour %s" % (os.path.abspath(__file__), ts)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
