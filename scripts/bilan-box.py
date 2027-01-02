#!/usr/bin/env python3
"""Pose de l'add-on « Mon bilan » (plugin.video.mon.bilan) sur la box AM6B+ (28/12/2026), sur le modèle de seance-fin-box.py.
  --simuler      LECTURE SEULE : état de la box, fichiers qui changeraient, et la station répond-elle à /api/bilan-box ?
  --appliquer    copie datée (box et station), dépôt fichier par fichier, relecture par somme, activation de l'add-on
  --retour TS    remet l'état d'avant ; si l'add-on n'existait pas : coupé, dossier et données gardées retirés
  --verifier     code 0 si la box a exactement les fichiers du kit
Un seul add-on, autonome : aucun fichier du skin, aucun autre add-on, aucun ReloadSkin, aucun redémarrage de Kodi.
Un fichier de la box qui n'est ni l'ancien connu ni le nouveau = modifié ailleurs : arrêt sans rien écrire.
Gardes : route de la station en service, CoreELEC, aucune lecture, personne à la télécommande depuis 2 min, KODI-VERROU (prise atomique)."""
import hashlib, json, os, subprocess, sys, time, urllib.error, urllib.request
ICI = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.join(os.path.dirname(ICI), "plan", "am6b", "kit")
PILE = "/srv/media-stack"; VERROU = PILE + "/KODI-VERROU"; RSSH = PILE + "/outils/box/kodi-rssh.sh"
AD = "/storage/.kodi/addons"; UD = "/storage/.kodi/userdata"; BOX = "/storage/backup-claude-%s-bilanbox"; ST = PILE + "/sauvegardes/bilan-box/%s"
MB = "plugin.video.mon.bilan"; ROUTE = "http://127.0.0.1:8480/api/bilan-box"
ANCIENS = {}          # {chemin: (sommes des versions déjà posées)} : à remplir à la version suivante


def rssh(cmd, entree=None):
    r = subprocess.run([RSSH, cmd], input=entree if entree is not None else b"", capture_output=True, timeout=120)
    if r.returncode:
        raise SystemExit("box : échec (%d) %s" % (r.returncode, r.stderr.decode("utf-8", "replace").strip()[-200:]))
    return r.stdout


def rpc(m, p=None):
    sys.path.insert(0, PILE + "/scripts")
    import lib_commun as lc
    return lc.kodi_rpc(m, p, timeout=15)


def route_prete():
    """-> "" si la station sert le bilan, sinon la raison."""
    try:
        with urllib.request.urlopen(ROUTE, timeout=10) as r:
            d = json.load(r)
        return "" if isinstance(d, dict) and d.get("ok") is True and "en_cours" in d and "entiers" in d else "réponse inattendue"
    except urllib.error.HTTPError as e:
        return "route absente" if e.code == 404 else "erreur HTTP %d" % e.code
    except (OSError, ValueError) as e:
        return "page injoignable (%s)" % type(e).__name__


def somme(b):
    return hashlib.sha256(b).hexdigest()


def kit():
    """-> {chemin relatif à addons/: contenu}"""
    out = {}
    for d, ds, fs in os.walk(os.path.join(KIT, MB)):
        ds[:] = [x for x in ds if x != "__pycache__"]
        for f in fs:
            if not f.endswith(".pyc"):
                p = os.path.join(d, f); out[os.path.relpath(p, KIT)] = open(p, "rb").read()
    return out


def sommes(fichiers):
    r = rssh("cd %s && for f in %s; do if [ -f $f ]; then sha256sum $f; else echo absent $f; fi; done" % (AD, " ".join(sorted(fichiers)))).decode()
    b = {l.split()[1]: l.split()[0] for l in r.splitlines() if l.strip()}
    if set(b) != set(fichiers):
        raise SystemExit("relevé incomplet de la box : arrêt")
    return b


def comparer(K):
    """-> (à écrire, dont nouveaux, modifiés ailleurs)"""
    if b'\nID="coreelec"' not in rssh("cat /etc/os-release"):
        raise SystemExit("la cible n'est pas la box CoreELEC : arrêt")
    box = sommes(K)
    a = [f for f in sorted(K) if box[f] != somme(K[f])]
    return a, [f for f in a if box[f] == "absent"], [f for f in a if box[f] != "absent" and box[f] not in ANCIENS.get(f, ())]


def libre():
    if rpc("Player.GetActivePlayers") != []:
        raise SystemExit("lecture en cours (ou lecteur illisible) : rien fait")
    if not rpc("XBMC.GetInfoBooleans", {"booleans": ["System.IdleTime(120)"]})["System.IdleTime(120)"]:
        raise SystemExit("quelqu'un utilise la télécommande : rien fait, réessayer dans 2 minutes")


def connaitre():
    rssh('kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 5')


def activer():
    """Kodi range un add-on déposé à la main comme désactivé : il faut l'activer."""
    connaitre()
    rpc("Addons.SetAddonEnabled", {"addonid": MB, "enabled": False}); time.sleep(1)
    rpc("Addons.SetAddonEnabled", {"addonid": MB, "enabled": True}); time.sleep(1)
    d = rpc("Addons.GetAddonDetails", {"addonid": MB, "properties": ["version", "enabled"]})["addon"]
    print("%s %s %s" % (MB, d["version"], "activé" if d["enabled"] else "DÉSACTIVÉ"))
    if not d["enabled"]:
        raise RuntimeError("add-on resté désactivé")


class Verrou:
    def __enter__(self):
        try:
            fd = os.open(VERROU, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit("KODI-VERROU tenu par une autre tâche : rien fait")
        os.write(fd, ("bilan-box %d %s\n" % (os.getpid(), time.strftime("%F %T"))).encode()); os.close(fd)

    def __exit__(self, *a):
        os.remove(VERROU)


def poser(f, data):
    c = "%s/%s" % (AD, f)
    rssh("mkdir -p %s && cat > %s.claude-new && chmod 644 %s.claude-new && mv -f %s.claude-new %s" % (os.path.dirname(c), c, c, c, c), data)
    if rssh("sha256sum " + c).split()[0].decode() != somme(data):
        raise RuntimeError("relecture différente : " + f)


def restaurer(ts):
    s = ST % ts
    j = json.load(open(s + "/journal.json", encoding="utf-8"))
    if j["existait"]:                                         # une version existait : elle revient, les fichiers ajoutés partent
        if j["avant"]:
            rssh("tar -C %s -xf -" % AD, open(s + "/avant.tar", "rb").read())
        if j["nouveaux"]:
            rssh("cd %s && rm -f %s" % (AD, " ".join(j["nouveaux"])))
        rssh("rm -rf %s/%s/__pycache__" % (AD, MB))
        if j["avant"] and sommes(j["avant"]) != j["avant"]:
            raise SystemExit("retour incomplet : comparer avec %s et %s" % (s, BOX % ts))
        activer()
        return
    try:                                                      # il n'existait pas : plus rien ne doit rester
        rpc("Addons.SetAddonEnabled", {"addonid": MB, "enabled": False}); time.sleep(1)
    except Exception as e:                                    # jamais vu par Kodi (pose coupée avant) : rien à désactiver
        print("désactivation : %s" % type(e).__name__)
    rssh("rm -rf %s/%s %s/addon_data/%s %s/profiles/*/addon_data/%s" % (AD, MB, UD, MB, UD, MB))
    connaitre()
    if rssh("ls -d %s/%s 2>/dev/null; true" % (AD, MB)).strip():
        raise SystemExit("retour incomplet : %s/%s est encore là" % (AD, MB))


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
            restaurer(ts)
        print("retour fait"); return 0
    K = kit(); ecrire, nouveaux, ailleurs = comparer(K)
    for f in ecrire:
        print("%-9s %s" % ("nouveau" if f in nouveaux else "AILLEURS" if f in ailleurs else "modifié", f))
    print("%d fichier(s) à écrire, %d déjà conforme(s)" % (len(ecrire), len(K) - len(ecrire)))
    if mode == "--verifier":
        return 1 if ecrire else 0
    if ailleurs:
        print("AILLEURS = la box a une version inconnue de ce script : à comparer avant toute pose"); return 1
    manque = route_prete()
    print("station : /api/bilan-box " + (manque or "répond"))
    if mode == "--simuler" or not ecrire:
        print("simulation : rien n'est écrit" if ecrire else "déjà posé"); return 0
    if manque:
        raise SystemExit("sans cette route l'add-on n'aurait rien à montrer : mettre d'abord la page « Mes demandes » à jour. Rien fait")
    libre()
    with Verrou():
        ts = time.strftime("%Y%m%d-%H%M%S"); s = ST % ts; b = BOX % ts
        os.makedirs(s, mode=0o700)
        anciens = [f for f in ecrire if f not in nouveaux]
        avant = sommes(anciens) if anciens else {}
        if anciens:
            open(s + "/avant.tar", "wb").write(rssh("mkdir -p %s && cd %s && tar cf %s/avant.tar %s && cat %s/avant.tar" % (b, AD, b, " ".join(anciens), b)))
        json.dump({"ts": ts, "existait": len(nouveaux) < len(K), "nouveaux": nouveaux, "avant": avant}, open(s + "/journal.json", "w"), indent=1)
        print("copie : %s" % s)
        try:
            for f in sorted(ecrire, key=lambda f: f.endswith("addon.xml")):      # addon.xml en dernier
                poser(f, K[f])
            rssh("rm -rf %s/%s/__pycache__" % (AD, MB))
            activer()
        except BaseException as e:
            print("ÉCHEC (%s) : remise en place" % e); restaurer(ts); return 1
    print("posé. Retour : %s --retour %s" % (os.path.abspath(__file__), ts)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
