#!/usr/bin/env python3
"""Pose de « Mes disques » et de « Éjecter un disque » sur la box AM6B+ (28/12/2026). S'appuie sur scripts/bilan-box.py (mêmes gardes, même copie, même retour).
  --simuler      LECTURE SEULE : fichiers et menu qui changeraient
  --appliquer [--sans-menu]   add-on plugin.video.mes.disques, puis entrée « Éjecter un disque » du menu Alimentation (profil home SEULEMENT)
  --menu         ne pose que l'entrée du menu (add-on déjà en place)
  --retour TS    retire l'entrée du menu, puis remet l'add-on d'avant (ou l'enlève)
  --verifier     code 0 si la box a exactement les fichiers du kit et l'entrée du menu ; dit aussi si elle est, à tort, dans le profil enfants
Le menu est reconstruit (SkinVariables, puis ReloadSkin) seulement si l'écran est au repos ; sinon la commande à lancer plus tard est affichée.
Le correctif du skin (disque débranché) est à part : scripts/af3-patchs.sh. Aucun disque n'est touché par ce script."""
import importlib.util, json, os, subprocess, sys, time
ICI = os.path.dirname(os.path.abspath(__file__)); sys.dont_write_bytecode = True
_s = importlib.util.spec_from_file_location("bilan_box", ICI + "/bilan-box.py"); B = importlib.util.module_from_spec(_s); _s.loader.exec_module(B)
B.MB, B.ANCIENS = "plugin.video.mes.disques", {}
B.BOX, B.ST = "/storage/backup-claude-%s-mesdisques", B.PILE + "/sauvegardes/mes-disques/%s"
NOEUD = "%s/profiles/%s/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-powermenu.json"
GENERES = "/storage/.kodi/addons/skin.arctic.fuse.3/1080i/script-skinvariables-generator-includes--kodiprofile-*.xml"
ENTREE = json.load(open(B.KIT + "/menu-actions/menu-alimentation-ejecter.json", encoding="utf-8"))


class Verrou(B.Verrou):
    def __enter__(self):
        super().__enter__()
        with open(B.VERROU, "w") as f:
            f.write("mes-disques-box pid %d %s\n" % (os.getpid(), time.strftime("%F %T")))


def lire_menu(profil):
    """-> (octets, liste) ; (b"", None) si ce profil n'a pas de menu."""
    o = B.rssh("cat %s 2>/dev/null || true" % (NOEUD % (B.UD, profil)))
    if not o.strip():
        return b"", None
    m = json.loads(o)
    if not isinstance(m, list) or not all(isinstance(x, dict) for x in m):
        raise SystemExit("menu Alimentation (%s) d'une forme inattendue : arrêt" % profil)
    return o, m


def dedans(m):
    return any(x.get("path") == ENTREE["path"] for x in m or [])


def avec(m):
    """Avant « Redémarrer l'interface », sinon à la fin : jamais en tête, où l'on tombe en ouvrant le menu."""
    i = next((k for k, x in enumerate(m) if k and ("redemarrer" in x.get("path", "") or x.get("path") == "Quit()")), len(m))
    return m[:i] + [ENTREE] + m[i:]


def ecrire_menu(o):
    f = NOEUD % (B.UD, "home")
    B.rssh("cat > %s.claude-new && mv -f %s.claude-new %s" % (f, f, f), o)
    if B.rssh("cat " + f) != o:
        raise RuntimeError("menu relu différent")


def visible():
    """L'entrée est-elle dans le menu GÉNÉRÉ, celui que le skin affiche ? (le nœud seul ne se voit pas à l'écran)"""
    return int(B.rssh("cat %s 2>/dev/null | grep -c 'mes.disques/?action=ejecter' || true" % GENERES).strip() or 0) > 0


def au_repos():
    a = ["--fenetre"] if B.rssh("cat /sys/class/amhdmitx/amhdmitx0/hpd_state").strip() == b"0" else []     # télé éteinte : personne ne regarde
    return subprocess.run([sys.executable, "-I", ICI + "/kodi-ecran-repos.py"] + a, stdout=subprocess.DEVNULL).returncode == 0


def reconstruire():
    if not au_repos():
        print("écran pas au repos : menu écrit mais pas encore visible. Plus tard : %s --menu" % os.path.abspath(__file__)); return
    # kodi-send, pas Addons.ExecuteAddon : ce dernier n'a rien reconstruit (28/12 et 29/12) ; on attend que le fichier change vraiment
    date = lambda: B.rssh("stat -c %%Y %s 2>/dev/null | sort -n | tail -1" % GENERES).strip()
    avant = date(); B.rssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1')
    for _ in range(36):
        time.sleep(5)
        if date() != avant:
            break
    else:
        print("menu NON reconstruit en 3 min : relancer --menu plus tard"); return
    time.sleep(5)
    if B.rpc("Player.GetActivePlayers") == []:
        B.rssh('kodi-send --action="ReloadSkin()" >/dev/null 2>&1'); print("menu reconstruit, skin rechargé")
    else:
        print("lecture démarrée : skin non rechargé, relancer --menu plus tard")


def poser_menu(ts):
    o, m = lire_menu("home")
    if m is None:
        raise SystemExit("menu Alimentation du profil home introuvable : entrée non posée")
    if not dedans(m):
        s = B.ST % ts; os.makedirs(s, mode=0o700, exist_ok=True)
        n = json.dumps(avec(m), ensure_ascii=False, indent=4).encode()
        open(s + "/menu-avant.json", "wb").write(o); open(s + "/menu-apres.json", "wb").write(n)
        ecrire_menu(n)
        print("menu Alimentation : entrée ajoutée (copie %s/menu-avant.json)" % s)
    reconstruire()


def retirer_menu(ts):
    o, m = lire_menu("home"); s = B.ST % ts
    if not dedans(m):
        return
    if os.path.isfile(s + "/menu-apres.json") and open(s + "/menu-apres.json", "rb").read() == o:
        n = open(s + "/menu-avant.json", "rb").read()              # rien n'a bougé depuis : à l'octet près
    else:
        n = json.dumps([x for x in m if x.get("path") != ENTREE["path"]], ensure_ascii=False, indent=4).encode()
    ecrire_menu(n); print("menu Alimentation : entrée retirée"); reconstruire()


def main(a):
    mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--menu", "--retour", "--verifier") or len(a) > 2 or (len(a) == 2) != (mode == "--retour" or a[1:] == ["--sans-menu"]) or (a[1:] == ["--sans-menu"] and mode != "--appliquer"):
        print(__doc__); return 2
    if mode == "--retour":
        ts = a[1]
        if not (ts.replace("-", "").isdigit() and os.path.isfile(B.ST % ts + "/journal.json")):
            raise SystemExit("copie introuvable : " + B.ST % ts)
        B.libre()
        with Verrou():
            retirer_menu(ts); B.restaurer(ts)              # le menu d'abord : jamais une entrée sans son add-on
        print("retour fait"); return 0
    K = B.kit(); ecrire, nouveaux, ailleurs = B.comparer(K); _, m = lire_menu("home"); la = dedans(m)
    for f in ecrire:
        print("%-9s %s" % ("nouveau" if f in nouveaux else "AILLEURS" if f in ailleurs else "modifié", f))
    print("%d fichier(s) à écrire, %d déjà conforme(s) ; menu Alimentation : %s" % (len(ecrire), len(K) - len(ecrire), "entrée présente" if la else "entrée absente" if m is not None else "INTROUVABLE"))
    enfants = dedans(lire_menu("enfants")[1])
    if enfants:
        print("ÉCART : l'entrée est dans le menu du profil enfants")
    if mode == "--verifier":
        vu = visible()
        if la and not vu:
            print("ÉCART : entrée écrite mais absente du menu affiché (à reconstruire : --menu)")
        return 1 if ecrire or not la or enfants or not vu else 0
    if ailleurs:
        print("AILLEURS = la box a une version inconnue de ce script : à comparer avant toute pose"); return 1
    if mode == "--simuler":
        print("simulation : rien n'est écrit"); return 0
    if mode == "--menu" and ecrire:
        raise SystemExit("add-on absent ou différent : --appliquer d'abord")
    B.libre()
    ts = time.strftime("%Y%m%d-%H%M%S")
    with Verrou():
        if ecrire:
            s, b = B.ST % ts, B.BOX % ts
            os.makedirs(s, mode=0o700)
            anciens = [f for f in ecrire if f not in nouveaux]
            avant = B.sommes(anciens) if anciens else {}
            if anciens:
                open(s + "/avant.tar", "wb").write(B.rssh("mkdir -p %s && cd %s && tar cf %s/avant.tar %s && cat %s/avant.tar" % (b, B.AD, b, " ".join(anciens), b)))
            json.dump({"ts": ts, "existait": len(nouveaux) < len(K), "nouveaux": nouveaux, "avant": avant}, open(s + "/journal.json", "w"), indent=1)
            try:
                for f in sorted(ecrire, key=lambda f: f.endswith("addon.xml")):      # addon.xml en dernier
                    B.poser(f, K[f])
                B.rssh("rm -rf %s/%s/__pycache__" % (B.AD, B.MB))
                B.activer()
            except BaseException as e:
                print("ÉCHEC (%s) : remise en place" % e); B.restaurer(ts); return 1
            print("add-on posé. Retour : %s --retour %s" % (os.path.abspath(__file__), ts))
        if a[1:] != ["--sans-menu"]:
            poser_menu(ts)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
