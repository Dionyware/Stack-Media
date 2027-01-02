#!/usr/bin/env python3
"""Pose des filtres rapides et du tri par date de sortie de la section Films, profil home de la box AM6B+ (28/12/2026).
  --simuler [--avec-fel]     LECTURE SEULE : fichiers qui changeraient, et nombre de films que Kodi trouve pour chaque liste
  --appliquer [--avec-fel]   copie datée (box et station), dépôt, menu régénéré, un seul ReloadSkin
  --verifier [--avec-fel]    code 0 si tout est en place et si aucune liste n'est vide
  --retour TS                remet l'état d'avant la pose TS ; un menu modifié depuis par un autre outil garde ces autres changements
Écrit : playlists/video/Filtres/*.xsp, playlists/video/kit-films-par-date.xsp et DEUX entrées du sous-menu Films
(skinvariables-shortcut-1101submenu.json : « Tous les films » trié par date, « Filtres rapides » juste après).
Rien dans une base de Kodi, rien dans le skin, rien dans le profil Enfants. FEL et MEL : seulement avec --avec-fel.
Atmos et DTS:X ont une version R10 et une version T5a : relancer --appliquer après un changement de système.
Gardes : CoreELEC, profil home ouvert, aucune lecture (pause comprise), écran au repos, KODI-VERROU."""
import hashlib, importlib.util, json, os, subprocess, sys, time, urllib.parse
import xml.etree.ElementTree as ET
ICI = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.join(os.path.dirname(ICI), "plan", "am6b", "kit", "filtres-films")
PILE = "/srv/media-stack"; RSSH = PILE + "/outils/box/kodi-rssh.sh"; ST = PILE + "/sauvegardes/filtres-films/%s"
P = "/storage/.kodi/userdata/profiles/home"; PL = "playlists/video"
MENU = "addon_data/script.skinvariables/nodes/skin.arctic.fuse.3/skinvariables-shortcut-1101submenu.json"
GENERES = "/storage/.kodi/addons/skin.arctic.fuse.3/1080i/script-skinvariables-generator-includes--kodiprofile-*.xml"
KODI = "/usr/lib/kodi/kodi.bin"
TOUS = "kit-films-par-date.xsp"; SP = "special://profile/playlists/video/"
ANCIEN, NOUVEAU = "library://video/movies/titles.xml/", SP + TOUS
GUID_TOUS, GUID = "guid-0c4bb243", "guid-filtres-rapides"
ENTREE = {"label": "Filtres rapides", "path": SP + "Filtres/", "target": "videos", "guid": GUID}


def rssh(cmd, entree=None):
    r = subprocess.run([RSSH, cmd], input=entree if entree is not None else b"", capture_output=True, timeout=120)
    if r.returncode:
        raise SystemExit("box : échec (%d) %s" % (r.returncode, r.stderr.decode("utf-8", "replace").strip()[-200:]))
    return r.stdout


def rpc(m, p=None):
    sys.path.insert(0, PILE + "/scripts")
    import lib_commun as lc
    return lc.kodi_rpc(m, p, timeout=60)


def au_repos():
    return subprocess.run([sys.executable, "-I", PILE + "/scripts/kodi-ecran-repos.py"]).returncode == 0


def recharger_skin():
    """Celui de kodi-vague-20261222.py : refuse si une lecture ou une fenêtre est ouverte."""
    sp = importlib.util.spec_from_file_location("vague", PILE + "/scripts/kodi-vague-20261222.py")
    v = importlib.util.module_from_spec(sp); sp.loader.exec_module(v)
    return v.recharger_skin()


def verrou():
    sys.path.insert(0, ICI)
    import kodi_verrou
    return kodi_verrou.tenu("filtres-films-box", "listes et sous-menu Films")


def somme(b):
    return hashlib.sha256(b).hexdigest()


def cible(f):
    return "%s/%s" % (PL, f if f == TOUS else "Filtres/" + f)


def systeme():
    """r10 si Kodi connaît le champ « audioprofile » (ajout d'avdvplus), sinon t5a (noms de codecs complets)."""
    if b'\nID="coreelec"' not in rssh("cat /etc/os-release"):
        raise SystemExit("la cible n'est pas la box CoreELEC : arrêt")
    return "r10" if rssh("if grep -aq audioprofile %s; then echo r10; else echo t5a; fi" % KODI).strip() == b"r10" else "t5a"


def kit(variante, fel):
    """-> {chemin relatif au profil: contenu}"""
    return {cible(f): open(os.path.join(KIT, d, f), "rb").read()
            for d in ["commun", variante] + (["attente-t5a"] if fel else []) for f in sorted(os.listdir(os.path.join(KIT, d))) if f.endswith(".xsp")}


def connues(chemin):
    """Sommes des versions du kit (toutes variantes) pour ce fichier : R10 posé puis T5a installé n'est pas « modifié ailleurs »."""
    f = os.path.basename(chemin); return {somme(open(os.path.join(KIT, d, f), "rb").read()) for d in os.listdir(KIT) if os.path.isfile(os.path.join(KIT, d, f))}


def menu_pose(brut):
    m = json.loads(brut); t = [e for e in m if e.get("guid") == GUID_TOUS]
    if len(t) != 1 or t[0].get("path") not in (ANCIEN, NOUVEAU) or sum(e.get("guid") == GUID for e in m) > 1:
        raise SystemExit("sous-menu Films inattendu (« Tous les films » absente ou modifiée) : à comparer avant toute pose")
    if t[0]["path"] == NOUVEAU and ENTREE in m:
        return brut
    t[0]["path"] = NOUVEAU; m = [e for e in m if e.get("guid") != GUID]; m.insert(m.index(t[0]) + 1, dict(ENTREE))
    return json.dumps(m, ensure_ascii=False, indent=4).encode()


def menu_retire(brut):
    m = [e for e in json.loads(brut) if e.get("guid") != GUID]
    for e in m:
        if e.get("guid") == GUID_TOUS and e.get("path") == NOUVEAU:
            e["path"] = ANCIEN
    return json.dumps(m, ensure_ascii=False, indent=4).encode()


def adresse(xsp):
    """La liste sous la forme que Kodi fabrique lui-même : permet de l'essayer sans la poser."""
    r = ET.fromstring(xsp); d = {"type": r.get("type"), "group": {"type": "none", "mixed": False}}
    regles = [{"field": x.get("field"), "operator": x.get("operator"), "value": [v.text for v in x.findall("value")]} for x in r.findall("rule")]
    if regles:
        d["rules"] = {"and": regles}
    return "videodb://movies/titles/?xsp=" + urllib.parse.quote(json.dumps(d, ensure_ascii=False, separators=(",", ":")), safe="")


def compter(K):
    n = {}
    for f in sorted(K):
        try:
            d = rpc("Files.GetDirectory", {"directory": adresse(K[f]), "media": "video", "limits": {"start": 0, "end": 1}})
            n[f] = d["limits"]["total"]
        except Exception as e:                       # Kodi refuse la liste : comptée comme vide, donc signalée
            print("  %s : refusée par Kodi (%s)" % (f, type(e).__name__)); n[f] = 0
        print("  %5d films  %s" % (n[f], ET.fromstring(K[f]).findtext("name")))
    return n


def relever(chemins):
    r = rssh("cd %s && for f in %s; do if [ -f $f ]; then sha256sum $f; else echo absent $f; fi; done" % (P, " ".join(sorted(chemins)))).decode()
    b = {l.split()[1]: l.split()[0] for l in r.splitlines() if l.strip()}
    if set(b) != set(chemins):
        raise SystemExit("relevé incomplet de la box : arrêt")
    return b


def genere():
    """Le menu généré par SkinVariables contient-il déjà les deux entrées ?"""
    return rssh("grep -l %s $(grep -l %s %s) /dev/null 2>/dev/null; true" % (GUID, TOUS, GENERES)).strip() != b""


def libre():
    if rpc("Player.GetActivePlayers") != []:
        raise SystemExit("lecture en cours (ou lecteur illisible) : rien fait")
    if rpc("Profiles.GetCurrentProfile")["label"] != "home":
        raise SystemExit("le profil home n'est pas ouvert sur la box : rien fait")
    if not au_repos():
        raise SystemExit("écran pas au repos (10 min sans télécommande) : rien fait")


def poser(f, data):
    c = "%s/%s" % (P, f)
    rssh("mkdir -p %s && cat > %s.claude-new && chmod 644 %s.claude-new && mv -f %s.claude-new %s" % (os.path.dirname(c), c, c, c, c), data)
    if rssh("sha256sum " + c).split()[0].decode() != somme(data):
        raise RuntimeError("relecture différente : " + f)


def regenerer():
    """Sous-menu refait par SkinVariables, puis un seul ReloadSkin. -> True si c'est fait"""
    date = lambda: rssh("stat -c %%Y %s 2>/dev/null | sort -n | tail -1" % GENERES).strip()
    avant = date(); rssh('kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null 2>&1')
    for _ in range(36):
        time.sleep(5)
        if date() != avant:
            time.sleep(5); return bool(recharger_skin())
    print("menu NON régénéré en 3 min"); return False


def restaurer(ts):
    s = ST % ts; j = json.load(open(s + "/journal.json", encoding="utf-8"))
    ici = relever(list(j["pose"]))
    for f, h in j["pose"].items():
        avant = os.path.join(s, "avant", f)
        if f == MENU:
            actuel = rssh("cat %s/%s" % (P, MENU))
            if ici[f] in (h, somme(open(avant, "rb").read())):
                poser(f, open(avant, "rb").read())
            else:                                   # un autre outil a touché le menu depuis : ne retirer que nos deux changements
                print("menu modifié depuis la pose : seules nos deux entrées sont défaites"); poser(f, menu_retire(actuel))
        elif os.path.isfile(avant):
            poser(f, open(avant, "rb").read())
        elif ici[f] not in ("absent", h):
            print("gardé, modifié depuis la pose : " + f)
        else:
            rssh("rm -f %s/%s" % (P, f))
    rssh("rmdir %s/%s/Filtres 2>/dev/null; true" % (P, PL))


def main(a):
    fel = "--avec-fel" in a; a = [x for x in a if x != "--avec-fel"]; mode = a[0] if a else ""
    if mode not in ("--simuler", "--appliquer", "--retour", "--verifier") or len(a) != (2 if mode == "--retour" else 1) or (fel and mode == "--retour"):
        print(__doc__); return 2
    if mode == "--retour":
        ts = a[1]
        if not (ts.replace("-", "").isdigit() and os.path.isfile(ST % ts + "/journal.json")):
            raise SystemExit("copie introuvable : " + ST % ts)
        libre()
        with verrou() as t:
            if not t:
                raise SystemExit("KODI-VERROU tenu par une autre tâche : rien fait")
            restaurer(ts); fait = regenerer()
        print("retour fait" if fait else "fichiers remis, mais menu pas encore rechargé : il le sera au prochain démarrage de Kodi"); return 0 if fait else 1
    v = systeme(); K = kit(v, fel); menu = rssh("cat %s/%s" % (P, MENU)); voulu = dict(K); voulu[MENU] = menu_pose(menu)
    box = relever(list(voulu)); ecrire = [f for f in sorted(voulu) if box[f] != somme(voulu[f])]
    ailleurs = [f for f in ecrire if f != MENU and box[f] != "absent" and box[f] not in connues(f)]
    print("système de la box : %s" % v)
    for f in ecrire:
        print("%-9s %s" % ("nouveau" if box[f] == "absent" else "AILLEURS" if f in ailleurs else "modifié", f))
    pret = genere(); print("%d fichier(s) à écrire, %d déjà conforme(s) ; menu %s" % (len(ecrire), len(voulu) - len(ecrire), "régénéré" if pret else "à régénérer"))
    if mode in ("--simuler", "--verifier"):
        n = compter(K); vides = [f for f in n if not n[f]]
        if vides:
            print("VIDE : " + ", ".join(vides))
        if mode == "--verifier":
            return 1 if ecrire or vides or not pret else 0
        print("simulation : rien n'est écrit"); return 1 if ailleurs or vides else 0
    if ailleurs:
        print("AILLEURS = fichier inconnu de ce kit : à comparer avant toute pose"); return 1
    if not ecrire and pret:
        print("déjà posé"); return 0
    libre()
    with verrou() as t:
        if not t:
            raise SystemExit("KODI-VERROU tenu par une autre tâche : rien fait")
        ts = time.strftime("%Y%m%d-%H%M%S"); s = ST % ts
        if ecrire:
            os.makedirs(s, mode=0o700)
            if rssh("cat %s/%s" % (P, MENU)) != menu:
                raise SystemExit("le menu vient de changer : rien fait, relancer")
            for f in ecrire:
                if box[f] != "absent":
                    os.makedirs(os.path.dirname(os.path.join(s, "avant", f)), exist_ok=True)
                    b = menu if f == MENU else rssh("cat %s/%s" % (P, f)); open(os.path.join(s, "avant", f), "wb").write(b)
                    rssh("mkdir -p $(dirname /storage/backup-claude-%s-filtres/%s) && cp -p %s/%s /storage/backup-claude-%s-filtres/%s" % (ts, f, P, f, ts, f))
            json.dump({"ts": ts, "systeme": v, "pose": {f: somme(voulu[f]) for f in ecrire}}, open(s + "/journal.json", "w"), indent=1)
            print("copie : %s" % s)
            try:
                for f in sorted(ecrire, key=lambda f: f == MENU):         # le menu en dernier : jamais d'entrée vers une liste absente
                    poser(f, voulu[f])
            except BaseException as e:
                print("ÉCHEC (%s) : remise en place" % e); restaurer(ts); return 1
        fait = regenerer()
    if ecrire:
        print("posé. Retour : %s --retour %s" % (os.path.abspath(__file__), ts))
    if not fait:
        print("menu pas encore à jour : relancer --appliquer, écran au repos"); return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
