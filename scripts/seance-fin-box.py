#!/usr/bin/env python3
"""Pose du carton de séance (heure de fin, compte à rebours) et de l'entrée « Séance » sur la box AM6B+ (27/12/2026).
  --simuler      LECTURE SEULE : état de la box et liste des fichiers qui changeraient
  --appliquer    copie datée (box et station), dépôt fichier par fichier, relecture par somme, rechargement des deux add-ons
  --retour TS    remet les fichiers de la copie TS et retire ceux qui étaient nouveaux
  --verifier     code 0 si la box a exactement les fichiers du kit
Fichiers : tout service.seance.cinema (sauf INSTALLATION.md) et, de plugin.video.mes.demandes, seulement actions.py et addon.xml. Aucun fichier du skin,
aucun ReloadSkin, aucun redémarrage de Kodi. Un fichier de la box qui n'est ni l'ancien connu ni le nouveau = modifié ailleurs : arrêt sans rien écrire.
Gardes : CoreELEC, aucune lecture, personne à la télécommande depuis 2 min, KODI-VERROU (prise atomique)."""
import hashlib, json, os, subprocess, sys, time
ICI = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.join(os.path.dirname(ICI), "plan", "am6b", "kit")
PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"; RSSH = PILE + "/outils/box/kodi-rssh.sh"
AD = "/storage/.kodi/addons"; BOX = "/storage/backup-claude-%s-seancefin"; ST = PILE + "/sauvegardes/seance-fin/%s"
SE, DE = "service.seance.cinema", "plugin.video.mes.demandes"
# sommes d'avant (kit de main 39144f2 ; addon.xml de mes.demandes : 1.7.2 relevé sur la box le 26/12, 1.7.3 du dépôt)
ANCIENS = {
    "plugin.video.mes.demandes/actions.py": ("7fd3fce780ca834a6e9778edd98902792d07c5425ae8d1ffa3b4683f034d5619",),
    "plugin.video.mes.demandes/addon.xml": ("3112a00bf933ed12e5ecad4436af47088875dfbd460f3e0d03bfa90e4bf56879", "2e858ce09f93db8fcb678aa4814e9e11996f3ab73a0d57692a34eeae32af8162",),
    "service.seance.cinema/addon.xml": ("74da5a1af097c4ecc2ec9e749fa7452fac6dd5e742619fce6492806fa440b658",),
    "service.seance.cinema/icon.png": ("162c9dc122026a2014d1e7a318e8ab84bedaeb9da6965a8d197c7ab769f38792",),
    "service.seance.cinema/main.py": ("c8bc88a2b1442fe592811e36be6fdbcf9808950186ff2615bde74af7ecfb49c9",),
    "service.seance.cinema/resources/language/resource.language.en_gb/strings.po": ("7131ebbbaf0883f7611eae99c59d1396e92fa9b10aa1d40a4cd98084afe2d180",),
    "service.seance.cinema/resources/language/resource.language.fr_fr/strings.po": ("ac4148e21907a0dc747a040a24feb85570493f5f17131deb1bc53aa18e6ceebe",),
    "service.seance.cinema/resources/lib/seance_commun.py": ("1c7340a7b5409bd9b6287c2b26f0eb74ee9d69c88e9985d2cc71da2be47faba4",),
    "service.seance.cinema/resources/lib/seance_liste.py": ("112c60e415b436d082b65739e984f5c8915fc2081d88858c8e88c26a8bf2eb79",),
    "service.seance.cinema/resources/settings.xml": ("af77e713c23f848e8ad4d0017f25e9d00e64e3a3a48646d2e156cef9250f60c2",),
    "service.seance.cinema/resources/skins/default/1080i/seance-bouton.xml": ("5401ebfef24e4b9f0f70e99db5164f258a44a7cc0dcecd52016a57cc58be2e52",),
    "service.seance.cinema/service.py": ("65d1287fbc49abf4c7e00cba8eb92173889c3983a04dac26564dc0bd72208b3f",),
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
    for d, ds, fs in os.walk(os.path.join(KIT, SE)):
        ds[:] = [x for x in ds if x != "__pycache__"]
        for f in fs:
            if f != "INSTALLATION.md" and not f.endswith(".pyc"):
                p = os.path.join(d, f); out[os.path.relpath(p, KIT)] = open(p, "rb").read()
    for f in ("actions.py", "addon.xml"):
        out["%s/%s" % (DE, f)] = open(os.path.join(KIT, DE, f), "rb").read()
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
    for a in (SE, DE):
        rpc("Addons.SetAddonEnabled", {"addonid": a, "enabled": False}); time.sleep(1)
        rpc("Addons.SetAddonEnabled", {"addonid": a, "enabled": True}); time.sleep(1)
        d = rpc("Addons.GetAddonDetails", {"addonid": a, "properties": ["version", "enabled"]})["addon"]
        print("%s %s %s" % (a, d["version"], "activé" if d["enabled"] else "DÉSACTIVÉ : à réactiver"))
        if not d["enabled"]:
            raise SystemExit("add-on resté désactivé : %s" % a)


class Verrou:
    def __enter__(self):
        try:
            fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit("KODI-VERROU tenu par une autre tâche : rien fait")
        os.write(fd, ("seance-fin-box %d %s\n" % (os.getpid(), time.strftime("%F %T"))).encode()); os.close(fd)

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
        rssh("cd %s && rm -f %s && rmdir %s/resources/skins/default/media 2>/dev/null; true" % (AD, " ".join(j["nouveaux"]), SE))
    rssh("rm -rf %s/%s/__pycache__ %s/%s/resources/lib/__pycache__" % (AD, SE, AD, SE))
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
            rssh("rm -rf %s/%s/__pycache__ %s/%s/resources/lib/__pycache__" % (AD, SE, AD, SE))
            recharger()
        except BaseException as e:
            print("ÉCHEC (%s) : remise en place" % e); restaurer(ts); recharger(); return 1
    print("posé. Retour : %s --retour %s" % (os.path.abspath(__file__), ts)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
