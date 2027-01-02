#!/usr/bin/env python3
"""Essais hors ligne du registre des disques (registre-disques-20261229) : scripts/disques.py et scripts/disques-inventaire.py.

Faux lsblk, faux findmnt, faux fstab / crypttab, faux /dev/disk/by-id (liens vers des périphériques qui n'existent pas), faux compose.yaml,
UUID, numéros de série et titres INVENTÉS, racine temporaire (MEDIA_STACK_RACINE) : aucun vrai disque lu, rien monté, aucun réseau,
rien écrit hors du dossier temporaire. Couvre : disque renommé qui reste le même, deux disques de même nom, disque absent, nouveau disque,
branche mergerfs ajoutée, inventaire de la box invalide ou vieux, copies_connues (et la garde « jamais la seule copie »).
usage : python3 -I scripts/tests/registre-disques-test.py    (code 0 = vert)
"""
import copy, importlib.util, json, os, shutil, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(ICI, ".."))
T = tempfile.mkdtemp(prefix="registre-disques-test-")
RACINE = os.path.join(T, "pile")
os.makedirs(os.path.join(RACINE, "config"))
os.environ["MEDIA_STACK_RACINE"] = RACINE
os.environ["MEDIA_DISQUES_BOX"] = os.path.join(T, "box-absente.json")
os.environ["MEDIA_DISQUES_COPIES"] = os.path.join(T, "copies-absentes.json")
os.environ.pop("DISQUES_ROLES_MONTAGE", None)
sys.path.insert(0, SCRIPTS)
spec = importlib.util.spec_from_file_location("disques", os.path.join(SCRIPTS, "disques.py"))
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
INVENTAIRE = os.path.join(SCRIPTS, "disques-inventaire.py")

N, ECHECS = [0], []


def verifier(nom, ok):
    N[0] += 1
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        ECHECS.append(nom)


# ------------------------------------------------------------------------------------------------ faux matériel (tout inventé)
U_BIB, U_POOL, U_NEUF, U_HOMO, U_BR2, U_LUKS = ("aaaa0000bbbb1111", "11111111-2222-4333-8444-555555555555", "cccc2222dddd3333",
                                                 "eeee4444ffff5555", "66666666-7777-4888-8999-000000000001", "77777777-8888-4999-8aaa-000000000002")
S_BIB, S_POOL, S_NEUF, S_HOMO, S_BR2, S_LUKS = "FAUXSERIE01", "FAUXSERIE02", "FAUXSERIE03", "FAUXSERIE04", "FAUXSERIE05", "FAUXSERIE06"
GO = 10 ** 9


def disque(nom, serie, tran, enfants, modele="DISQUE ESSAI"):
    return {"name": nom, "path": "/dev/" + nom, "type": "disk", "fstype": None, "label": None, "uuid": None, "partuuid": None,
            "serial": serie, "wwn": None, "model": modele, "size": 4000 * GO, "mountpoints": [None], "tran": tran, "pkname": None,
            "rm": False, "hotplug": tran == "usb", "children": enfants}


def part(nom, fs, label, uuid, taille, montage=None, partuuid=None, enfants=None):
    p = {"name": nom, "path": "/dev/" + nom, "type": "part", "fstype": fs, "label": label, "uuid": uuid, "partuuid": partuuid,
         "serial": None, "wwn": None, "model": None, "size": taille, "mountpoints": [montage], "tran": None, "rm": False,
         "hotplug": False}
    if enfants:
        p["children"] = enfants
    return p


def systeme():
    return disque("nvme9n1", "FAUXSYS", "nvme", [part("nvme9n1p1", "ext4", None, "00000000-0000-4000-8000-00000000000a", 900 * GO, "/"),
                                                 part("nvme9n1p2", "vfat", None, "ABCD-0001", 1 * GO, "/boot/efi")])


def biblio(dev="sdx", label="Biblio-Essai", monte=True):
    return disque(dev, S_BIB, "usb", [part(dev + "1", "vfat", "EFI", "ABCD-0002", 200 * 10 ** 6),
                                      part(dev + "2", "ntfs", label, U_BIB.upper(), 20000 * GO, "/srv/media/trident" if monte else None,
                                           partuuid="0000aaaa-02")])


def pool_wd(dev="sdy"):
    return disque(dev, S_POOL, "sata", [part(dev + "1", "ext4", "pool-essai", U_POOL, 6000 * GO, "/media/essai/hdd-essai")])


def luks():
    return disque("sdw", S_LUKS, "sata", [part("sdw1", "crypto_LUKS", "coffre-essai", U_LUKS, 960 * GO)])


def findmnt(cibles):
    return {"filesystems": [{"target": "/", "source": "/dev/nvme9n1p1", "fstype": "ext4", "options": "rw", "size": 900 * GO,
                             "avail": 500 * GO, "children": [dict(target=t, source=s, fstype=f, options="rw", size=4000 * GO, avail=a)
                                                             for t, s, f, a in cibles]}]}


FSTAB_1 = """# faux fstab d'essai
UUID=00000000-0000-4000-8000-00000000000a / ext4 defaults 0 1
UUID=%s /media/essai/hdd-essai ext4 defaults,nofail 0 2
/media/essai/hdd-essai /srv/media/library fuse.mergerfs defaults,nofail,fsname=pool-essai 0 0
UUID=%s /srv/media/trident ntfs3 nofail 0 0
/dev/mapper/coffre /mnt/prive-sauvegarde ext4 noauto,nofail 0 0
""" % (U_POOL, U_BIB.upper())
CRYPTTAB = "coffre UUID=%s /essai/cle luks,noauto\n" % U_LUKS
COMPOSE = """services:
  lecteur:
    volumes:
      - ./config/lecteur:/config
      - ${LIBRARY_ROOT}:/data/library
      - { type: bind, source: "/srv/media/trident/Films", target: /data/trident/films, read_only: true }
  cache:
    volumes:
      - type: bind
        source: /media/essai/hdd-essai/.cache-essai
        target: /cache
      - ${INCONNUE}/x:/y
"""
ENV = "LIBRARY_ROOT=/srv/media/library\nMOT_DE_PASSE=ne-pas-lire\n"
SEUILS = {"_lisezmoi": "essai", "trident": {"arret_go": 111, "alerte_go": 222, "_note": "x"}, "pool": {"marge_go": 33, "arret_essentiel_go": 44}}
open(os.path.join(RACINE, "config", "seuils-espace.json"), "w").write(json.dumps(SEUILS))
open(os.path.join(RACINE, "compose.yaml"), "w").write(COMPOSE)
open(os.path.join(RACINE, ".env"), "w").write(ENV)
MAINTENANT = 1798000000   # 2026-12-23 (inventé)


def lancer(nom, blockdevices, cibles, fstab=FSTAB_1, by_id=None, quarantaines=(), box=None, appliquer=True, extra=()):
    d = os.path.join(T, "releve-" + nom)
    os.makedirs(os.path.join(d, "by-id"))
    os.makedirs(os.path.join(d, "q"))
    json.dump({"blockdevices": blockdevices}, open(os.path.join(d, "lsblk.json"), "w"))
    json.dump(findmnt(cibles), open(os.path.join(d, "findmnt.json"), "w"))
    open(os.path.join(d, "fstab"), "w").write(fstab)
    open(os.path.join(d, "crypttab"), "w").write(CRYPTTAB)
    for n, cible in (by_id or {}).items():
        os.symlink("../../" + cible, os.path.join(d, "by-id", n))
    for q in quarantaines:
        open(os.path.join(d, "q", "quarantaine-" + q), "w").close()
    cmd = [sys.executable, "-I", INVENTAIRE, "--appliquer" if appliquer else "--simuler", "--lsblk", d + "/lsblk.json",
           "--findmnt", d + "/findmnt.json", "--fstab", d + "/fstab", "--crypttab", d + "/crypttab", "--by-id", d + "/by-id",
           "--quarantaines", d + "/q", "--maintenant", str(MAINTENANT)] + list(extra)
    if box:
        cmd += ["--box", box]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=dict(os.environ))
    return r.returncode, r.stdout + r.stderr


def registre():
    return json.load(open(os.path.join(RACINE, "config", "disques.json"), encoding="utf-8"))


CIBLES_1 = [("/media/essai/hdd-essai", "/dev/sdy1", "ext4", 2000 * GO), ("/srv/media/library", "pool-essai", "fuse.mergerfs", 2000 * GO),
            ("/srv/media/trident", "/dev/sdx2", "ntfs3", 3000 * GO)]
BY_ID = {"usb-FAUX_%s-0:0-part2" % S_BIB: "sdx2", "ata-FAUX_%s-part1" % S_POOL: "sdy1"}

# ------------------------------------------------------------------------------------------------ 1. premier relevé
code, out = lancer("base", [systeme(), biblio(), pool_wd(), luks()], CIBLES_1, by_id=BY_ID, appliquer=False)
verifier("simulation : code 0, rien écrit (%d)" % code, code == 0 and not os.path.exists(os.path.join(RACINE, "config", "disques.json"))
         and "SIMULATION" in out)
verifier("simulation : aucun numéro de série affiché", not any(s in out for s in (S_BIB, S_POOL, S_LUKS)))
code, out = lancer("base2", [systeme(), biblio(), pool_wd(), luks()], CIBLES_1, by_id=BY_ID)
r = registre()
verifier("appliquer : registre écrit et valide (%d) %s" % (code, out[-300:] if code else ""), code == 0 and D.valider(r) == [])
ids = {d["id"] for d in r["disques"]}
verifier("disque système, EFI et partitions de service écartés ; 3 volumes", ids == {"uuid:" + U_BIB, "uuid:" + U_POOL, "uuid:" + U_LUKS})
b = D.par_alias(r, "trident")[1]
verifier("bibliothèque : clé uuid (minuscules), rôle, alias, seuils de seuils-espace.json, arborescence",
         b and b["id"] == "uuid:" + U_BIB and b["role"] == "bibliotheque-perso" and b["seuils"] == {"arret_go": 111, "alerte_go": 222}
         and b["arborescence"] == ["Films", "Séries"] and b["arrivee"] == "2026-12-23" and b["etat"] == "present")
verifier("identifiants relevés : série, partition, by-id", b["identifiants"]["serie"] == S_BIB and b["identifiants"]["partition"] == 2
         and b["identifiants"]["by_id"] == ["usb-FAUX_%s-0:0-part2" % S_BIB])
w = D.par_identifiant(r, U_POOL)
pool = D.pool_de(r, "/srv/media/library")
verifier("branche du pool : rôle pool, pool nommé, seuils sur le pool", w["role"] == "pool" and w["pool"] == "/srv/media/library"
         and pool["branches"] == [w["id"]] and pool["alias"] == "pool" and pool["seuils"] == {"marge_go": 33, "arret_essentiel_go": 44}
         and D.seuils(r, w) == {"marge_go": 33, "arret_essentiel_go": 44})
lk = D.par_identifiant(r, U_LUKS)
verifier("conteneur LUKS fermé : rôle sauvegarde par crypttab, montage attendu, non monté",
         lk["role"] == "sauvegarde" and lk["montage"] == "/mnt/prive-sauvegarde" and lk["monte"] is False and lk["chiffre"])
verifier("conteneurs : chemins de compose (variable de .env), cache sur la branche, variable inconnue ignorée",
         {"conteneur": "/data/trident/films", "station": "/srv/media/trident/Films", "services": ["lecteur"]} in b["conteneurs"]
         and [c["conteneur"] for c in w["conteneurs"]] == ["/cache"]
         and [c["conteneur"] for c in pool["conteneurs"]] == ["/data/library"])
verifier("aucune valeur non-chemin de .env reprise", "ne-pas-lire" not in json.dumps(r))
t = D.par_chemin(r, "/data/trident/films/Un Film (2031)/a.mkv")
verifier("par_chemin : chemin de conteneur -> disque et chemin station", t and t["disque"]["id"] == b["id"] and t["vu"] == "conteneur"
         and t["station"] == "/srv/media/trident/Films/Un Film (2031)/a.mkv" and t["relatif"] == "Films/Un Film (2031)/a.mkv")
t = D.par_chemin(r, "/media/essai/hdd-essai/movies/x.mkv")
verifier("par_chemin : sous une branche -> disque ET pool", t["disque"]["id"] == w["id"] and t["pool"]["montage"] == "/srv/media/library")
t = D.par_chemin(r, "/srv/media/library/movies/x.mkv")
verifier("par_chemin : sous le pool -> pool seul", t["disque"] is None and t["pool"]["montage"] == "/srv/media/library")
verifier("par_chemin : filtre par service", D.par_chemin(r, "/data/trident/films/x", service="cache") is None)
verifier("par_identifiant : by-id, /dev/disk/by-uuid, UUID nu majuscules ; jamais le nom",
         D.par_identifiant(r, "/dev/disk/by-id/usb-MODELE_NUMERO-DE-SERIE%s-0:0-part2" % S_BIB)["id"] == b["id"]
         and D.par_identifiant(r, "/dev/disk/by-uuid/" + U_BIB.upper())["id"] == b["id"]
         and D.par_identifiant(r, U_BIB.upper())["id"] == b["id"] and D.par_identifiant(r, "Biblio-Essai") is None)
code, out = lancer("idem", [systeme(), biblio(), pool_wd(), luks()], CIBLES_1, by_id=BY_ID, appliquer=False)
verifier("relevé identique : aucun écart", code == 0 and "Écart avec l'existant : aucun" in out)

# ------------------------------------------------------------------------------------------------ 2. disque renommé (et branché ailleurs)
code, out = lancer("renomme", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks()],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)])
r2 = registre()
b2 = D.par_alias(r2, "trident")[1]
verifier("renommé + autre /dev : même entrée, même date d'arrivée, nom mis à jour, signalé",
         code == 0 and len(r2["disques"]) == 3 and b2["id"] == b["id"] and b2["nom"] == "Biblio-Nouveau-Nom"
         and b2["arrivee"] == b["arrivee"] and "RENOMMÉ" in out and "(même disque)" in out)
verifier("renommé : par_nom ne trouve plus l'ancien nom, l'identifiant trouve toujours", D.par_nom(r2, "Biblio-Essai") == []
         and D.par_identifiant(r2, U_BIB)["nom"] == "Biblio-Nouveau-Nom")

# ------------------------------------------------------------------------------------------------ 3. deux disques de même nom
homo = disque("sdv", S_HOMO, "usb", [part("sdv1", "ntfs", "Biblio-Nouveau-Nom", U_HOMO.upper(), 2000 * GO)])
code, out = lancer("homonymes", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)])
r3 = registre()
memes = D.par_nom(r3, "Biblio-Nouveau-Nom")
verifier("même nom : deux entrées distinctes (code %d)" % code, code == 0 and len(memes) == 2 and len({d["id"] for d in memes}) == 2)
verifier("même nom : le nouveau est « à classer », sans alias, signalé HOMONYMES",
         D.par_identifiant(r3, U_HOMO)["role"] == "a-classer" and "alias" not in D.par_identifiant(r3, U_HOMO) and "HOMONYMES" in out)
verifier("même nom : scan refusé pour les deux, aucune copie reçue",
         all(not D.scan_autorise(r3, d)[0] for d in memes) and not D.peut_recevoir(r3, D.par_alias(r3, "trident")[1])[0])

# ------------------------------------------------------------------------------------------------ 4. disque absent
code, out = lancer("absent", [systeme(), pool_wd(), luks(), homo], [CIBLES_1[0], CIBLES_1[1]])
r4 = registre()
a = D.par_identifiant(r4, U_BIB)
verifier("absent : gardé, état absent, montage attendu gardé, libre inconnu (code %d)" % code,
         code == 0 and a and a["etat"] == "absent" and a["montage"] == "/srv/media/trident" and a["libre_octets"] is None and a["monte"] is False
         and "ABSENT" in out and len(r4["disques"]) == 4)
verifier("absent : ne reçoit rien ; plus d'homonyme présent", not D.peut_recevoir(r4, a)[0] and D.scan_autorise(r4, D.par_identifiant(r4, U_HOMO))[0])
copies, inc = D.copies_connues("tmdb:990001", registre=r4, inventaires_box=[], index=[], details=True)
verifier("absent : rendu « incertain » par copies_connues, jamais vide", copies == [] and any(i["disque"] == a["id"] for i in inc))
code, out = lancer("revenu", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)])
verifier("absent puis revenu : présent, même entrée", code == 0 and D.par_identifiant(registre(), U_BIB)["etat"] == "present" and "REVENU" in out)

# ------------------------------------------------------------------------------------------------ 5. nouveau disque (et quarantaine)
neuf = disque("sdu", S_NEUF, "usb", [part("sdu1", "exfat", "Cle-Essai", U_NEUF.upper(), 1000 * GO)])
code, out = lancer("neuf", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo, neuf],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)], quarantaines=("trident",))
r5 = registre()
n5 = D.par_identifiant(r5, U_NEUF)
verifier("nouveau : « à classer », arrivée datée, non monté, signalé (code %d)" % code, code == 0 and n5["role"] == "a-classer"
         and n5["arrivee"] == "2026-12-23" and n5["monte"] is False and "NOUVEAU" in out)
verifier("nouveau : ne reçoit rien tant qu'il n'est pas classé", D.peut_recevoir(r5, n5) == (False, "disque pas encore classé"))
verifier("quarantaine de disques-veille reprise (alias trident)", D.par_alias(r5, "trident")[1]["etat"] == "quarantaine")
code, out = lancer("quarantaine-gardee", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo, neuf],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)])
verifier("quarantaine jamais levée par l'inventaire", D.par_alias(registre(), "trident")[1]["etat"] == "quarantaine")
r = registre()
for d in r["disques"]:
    if d["etat"] == "quarantaine":
        d["etat"] = "present"
json.dump(r, open(os.path.join(RACINE, "config", "disques.json"), "w"))   # « levée par le propriétaire » simulée à la main pour la suite

# ------------------------------------------------------------------------------------------------ 6. branche mergerfs ajoutée
br2 = disque("sdt", S_BR2, "sata", [part("sdt1", "ext4", "pool-essai-2", U_BR2, 8000 * GO, "/media/essai/hdd-essai-2")])
FSTAB_2 = FSTAB_1.replace("/media/essai/hdd-essai /srv/media/library", "/media/essai/hdd-essai:/media/essai/hdd-essai-2 /srv/media/library")
code, out = lancer("branche", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo, neuf, br2],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO),
                    ("/media/essai/hdd-essai-2", "/dev/sdt1", "ext4", 8000 * GO)], fstab=FSTAB_2)
r6 = registre()
p6 = D.pool_de(r6, "/srv/media/library")
n6 = D.par_identifiant(r6, U_BR2)
verifier("branche ajoutée : rôle pool d'emblée, pool à deux branches, signalée (code %d)" % code,
         code == 0 and n6["role"] == "pool" and n6["pool"] == "/srv/media/library" and set(p6["branches"]) == {"uuid:" + U_POOL, "uuid:" + U_BR2}
         and "BRANCHE AJOUTÉE" in out and D.valider(r6) == [])
verifier("branche ajoutée : seuils pris sur le pool", D.seuils(r6, n6) == {"marge_go": 33, "arret_essentiel_go": 44})
code, out = lancer("branche-absente", [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo, neuf],
                   [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)], fstab=FSTAB_2)
r6b = registre()
verifier("branche absente : reste une branche du pool, état absent", D.par_identifiant(r6b, U_BR2)["etat"] == "absent"
         and "uuid:" + U_BR2 in D.pool_de(r6b, "/srv/media/library")["branches"])

# ------------------------------------------------------------------------------------------------ 7. inventaire de la box
U_B1, U_B2, U_B3 = "b0b0b0b0-0000-4000-8000-000000000001", "b0b0b0b0-0000-4000-8000-000000000002", "b0b0b0b0-0000-4000-8000-000000000003"


def inv_box(releve=MAINTENANT - 600, **mod):
    inv = {"version": 1, "releve": releve, "box": "am6b", "lecture_en_cours": False, "disques": [
        {"id": "uuid:" + U_B1, "nom": "BOX-01", "montage": "/var/media/BOX-01", "present": True, "systeme": "ntfs", "ecriture": True,
         "taille": 2000 * GO, "libre": 500 * GO, "statut": "connu", "vu_le": releve,
         "fichiers": [{"chemin": "Films/Titre Inventé (2031) {tmdb-990001}/Titre Inventé (2031) {tmdb-990001}.mkv", "taille": 7 * GO, "modifie": 0},
                      {"chemin": "Films/Sans Identifiant (2030)/Sans Identifiant (2030).mkv", "taille": 1, "modifie": 0}],
         "fichiers_complets": True, "titres": [{"tmdb": 990002, "chemin": "Films/Autre/Autre.mkv"}, "illisible", {"x": 1}]},
        {"id": "uuid:" + U_B2, "nom": "Disque Ami", "montage": "/var/media/Disque Ami", "present": True, "systeme": "exfat",
         "ecriture": True, "taille": 1000 * GO, "libre": 900 * GO, "statut": "nouveau", "vu_le": releve,
         "fichiers": [], "fichiers_complets": False},
        {"id": "uuid:" + U_B3, "nom": "BOX-02", "montage": None, "present": False, "systeme": "ntfs", "ecriture": False,
         "taille": 3000 * GO, "libre": None, "statut": "connu", "vu_le": releve - 86400 * 3, "fichiers": [], "fichiers_complets": False},
        {"id": None, "nom": "SANS-ID", "montage": "/var/media/SANS-ID", "present": True, "systeme": "vfat", "ecriture": True,
         "taille": 64 * GO, "libre": 1 * GO, "statut": "connu", "vu_le": releve,
         "fichiers": [{"chemin": "Films/Titre Inventé (2031) {tmdb-990001}/copie.mkv", "taille": 7 * GO, "modifie": 0}],
         "fichiers_complets": True}]}
    for k, v in mod.items():
        inv[k] = v
    return inv


def ecrire_box(nom, inv):
    f = os.path.join(T, "box-" + nom + ".json")
    json.dump(inv, open(f, "w"))
    return f


STATION = [systeme(), biblio(dev="sdz", label="Biblio-Nouveau-Nom"), pool_wd(), luks(), homo, neuf]
CIB = [CIBLES_1[0], CIBLES_1[1], ("/srv/media/trident", "/dev/sdz2", "ntfs3", 3000 * GO)]
avant_box = open(os.path.join(RACINE, "config", "disques.json")).read()
for nom, inv, attendu in (
        ("version", inv_box(version=2), "version inconnue"),
        ("champ", {k: v for k, v in inv_box().items() if k != "lecture_en_cours"}, "champ manquant"),
        ("champ-disque", inv_box(disques=[{k: v for k, v in inv_box()["disques"][0].items() if k != "fichiers_complets"}]), "champ manquant"),
        ("id", inv_box(disques=[dict(inv_box()["disques"][0], id="BOX-01")]), "« id »"),
        ("statut", inv_box(disques=[dict(inv_box()["disques"][0], statut="peut-etre")]), "statut"),
        ("chemin", inv_box(disques=[dict(inv_box()["disques"][0], fichiers=[{"chemin": "/etc/passwd", "taille": 1, "modifie": 0}])]), "fichiers"),
        ("present-sans-montage", inv_box(disques=[dict(inv_box()["disques"][0], montage=None)]), "sans point de montage")):
    code, out = lancer("box-" + nom, STATION, CIB, box=ecrire_box(nom, inv))
    verifier("box invalide (%s) : refus, code 3, rien écrit" % nom, code == 3 and "REFUS" in out and attendu in out
             and open(os.path.join(RACINE, "config", "disques.json")).read() == avant_box)
f = os.path.join(T, "box-illisible.json")
open(f, "w").write("{pas du json")
code, out = lancer("box-illisible", STATION, CIB, box=f)
verifier("box illisible : refus", code == 3)

code, out = lancer("box-vieux", STATION, CIB, box=ecrire_box("vieux", inv_box(releve=MAINTENANT - 25 * 3600)))
verifier("box vieille de plus de 24 h : affichée seulement, rien au registre (code %d)" % code,
         code == 0 and "affiché seulement" in out and not any(d["lieu"] == "box" for d in registre()["disques"]))
code, out = lancer("box-en-cours", STATION, CIB, box=ecrire_box("en-cours", inv_box(lecture_en_cours=True)))
verifier("box en cours de lecture : affichée seulement", code == 0 and not any(d["lieu"] == "box" for d in registre()["disques"]))

code, out = lancer("box", STATION, CIB, box=ecrire_box("ok", inv_box()))
r7 = registre()
bx = [d for d in r7["disques"] if d["lieu"] == "box"]
verifier("box fraîche : 3 disques au registre, celui sans id écarté (code %d) %s" % (code, out[-200:] if code else ""),
         code == 0 and len(bx) == 3 and "sans identifiant" in out and D.valider(r7) == [])
b1, b2, b3 = (D.par_identifiant(r7, u) for u in (U_B1, U_B2, U_B3))
verifier("box : noms attribués BOX-01 / BOX-02 repris (statut connu), aucun au statut « nouveau »",
         b1["nom_attribue"] == "BOX-01" and b3["nom_attribue"] == "BOX-02" and "nom_attribue" not in b2)
verifier("box : seul « connu » en écriture reçoit une copie", D.peut_recevoir(r7, b1, MAINTENANT)[0]
         and D.peut_recevoir(r7, b2, MAINTENANT) == (False, "statut « nouveau » sur la box")
         and not D.peut_recevoir(r7, b1, MAINTENANT + 25 * 3600)[0])
verifier("box : disque absent = état absent, montage et libre nuls, jamais vide",
         b3["etat"] == "absent" and b3["montage"] is None and b3["libre_octets"] is None
         and D.box_a_fichier(inv_box()["disques"][2], "Films/x.mkv") is None)
verifier("box : liste incomplète -> aucune absence déduite", D.box_a_fichier(inv_box()["disques"][1], "Films/x.mkv") is None
         and D.box_a_fichier(inv_box()["disques"][0], "Films/absent.mkv") is False)
verifier("box : prochain nom = BOX-03 (jamais réattribué)", D.prochain_nom(r7) == "BOX-03")
# renommage côté box : même disque, nom attendu gardé, écart signalé, scan refusé ; nouveau disque connu -> BOX-03
inv_r = inv_box()
inv_r["disques"][0] = dict(inv_r["disques"][0], nom="FILMS", montage="/var/media/FILMS")
inv_r["disques"][1] = dict(inv_r["disques"][1], statut="connu")
code, out = lancer("box-renomme", STATION, CIB, box=ecrire_box("renomme", inv_r))
r8 = registre()
b1r = D.par_identifiant(r8, U_B1)
verifier("box renommée : même entrée, nom attendu gardé, écart « nom attendu ≠ nom vu », scan refusé (code %d)" % code,
         code == 0 and b1r["nom_attribue"] == "BOX-01" and b1r["nom"] == "FILMS" and b1r["montage"] == "/var/media/FILMS"
         and D.ecart_nom(b1r) == "nom attendu « BOX-01 », nom vu « FILMS »" and not D.scan_autorise(r8, b1r)[0] and "NOM " in out)
verifier("box : disque passé « connu » reçoit BOX-03, jamais un nom déjà donné",
         D.par_identifiant(r8, U_B2)["nom_attribue"] == "BOX-03")
r9 = copy.deepcopy(r8)
r9["disques"] = [d for d in r9["disques"] if d["id"] != "uuid:" + U_B3]
r9["noms_retires"] = ["BOX-02"]
verifier("nom retiré : jamais réattribué ; le reprendre est une erreur de validation", D.prochain_nom(r9) == "BOX-04"
         and any("retiré" in e for e in D.valider(dict(r9, noms_retires=["BOX-01"]))))
mauvais = copy.deepcopy(r8)
D.par_identifiant(mauvais, U_B2)["nom_attribue"] = "BOX-01"
verifier("validation : nom attribué en double refusé", any("déjà donné" in e for e in D.valider(mauvais)))
verifier("validation : nom attribué de plus de 11 caractères refusé",
         any("nom_attribue" in e for e in D.valider(json.loads(json.dumps(r8).replace('"BOX-03"', '"BOX-0000000003"')))))
verifier("titres[] : accepté sans être exigé (entrées illisibles ignorées)", D.valider_box(inv_box()) is not None
         and D._titres_box(inv_box()["disques"][0]) == [("tmdb:990002", ["Films/Autre/Autre.mkv"])])

# ------------------------------------------------------------------------------------------------ 8. copies_connues
verifier("titres_du_chemin : film, épisode, tmdb ignoré sous une série",
         D.titres_du_chemin("Films/A (2031) {tmdb-990001}/A.mkv") == {"tmdb:990001"}
         and D.titres_du_chemin("Séries/S (2030) {tvdb-880001}/Saison 2/S - S02E05.mkv") == {"tvdb:880001:S02E05"}
         and D.titres_du_chemin("tv/S {tmdb-5}/S01E01.mkv") == set() and D.titres_du_chemin("Films/Sans/Sans.mkv") == set())
verifier("normaliser_titre", D.normaliser_titre("TVDB:880001:s2e5") == "tvdb:880001:S02E05" and D.normaliser_titre(("tmdb", 7)) == "tmdb:7"
         and D.normaliser_titre("tmdb:7:S01E01") is None and D.normaliser_titre("Titre") is None)
# vrais dossiers temporaires pour les disques de la station
m_bib, m_br = os.path.join(T, "m", "biblio"), os.path.join(T, "m", "branche")
f1 = os.path.join(m_bib, "Films", "Titre Inventé (2031) {tmdb-990001}")
os.makedirs(f1)
open(os.path.join(f1, "Titre Inventé (2031) {tmdb-990001}.mkv"), "wb").write(b"x" * 1000)
open(os.path.join(f1, "Titre Inventé (2031) {tmdb-990001}.fr.srt"), "w").write("1")
s1 = os.path.join(m_bib, "Séries", "Série Inventée (2030) {tvdb-880001}", "Saison 2")
os.makedirs(s1)
open(os.path.join(s1, "Série Inventée - S02E05.mkv"), "wb").write(b"y" * 10)
open(os.path.join(s1, "Série Inventée - S02E06.mkv"), "wb").write(b"")         # vide : pas une copie
f2 = os.path.join(m_br, "movies", "Titre Inventé (2031) {tmdb-990001}")
os.makedirs(f2)
os.symlink("/essai/debrideur/Titre.mkv", os.path.join(f2, "Titre Inventé (2031) {tmdb-990001}.mkv"))   # lien : pas une copie
os.makedirs(os.path.join(m_br, "tv"))
rc = copy.deepcopy(r8)
bib = D.par_alias(rc, "trident")[1]
bib["montage"] = m_bib
D.par_identifiant(rc, U_POOL)["montage"] = m_br
for d in rc["disques"]:
    if d["lieu"] == "station" and d["id"] not in (bib["id"], "uuid:" + U_POOL):
        d["etat"] = "absent"
inv_ok = inv_box()
inv_ok["disques"][0]["fichiers"][0]["taille"] = 1000      # même taille que la copie de la station
inv_ok = D.valider_box(inv_ok)
cps, inc = D.copies_connues("tmdb:990001", registre=rc, inventaires_box=[inv_ok], index=[], maintenant=MAINTENANT, details=True)
lieux = sorted((c["lieu"], c["disque"] or "", c["sure"]) for c in cps)
verifier("copies_connues : station (fichier réel) + box (id), lien du débrideur écarté, box sans id non sûre",
         lieux == sorted([("station", bib["id"], True), ("box", "uuid:" + U_B1, True), ("box", "", False)]))
verifier("copies_connues : taille et chemin relatif au volume", any(c["lieu"] == "station" and c["taille_octets"] == 1000
         and c["chemin"] == "Films/Titre Inventé (2031) {tmdb-990001}/Titre Inventé (2031) {tmdb-990001}.mkv" for c in cps))
raisons = " | ".join(i["raison"] for i in inc)
verifier("copies_connues : incertains = box absente, liste incomplète, fichier sans identifiant, disques absents",
         "jamais un disque vide" in raisons and "incomplète" in raisons and "sans identifiant tmdb/tvdb" in raisons and "absent" in raisons)
ep = D.copies_connues("tvdb:880001:S02E05", registre=rc, inventaires_box=[], index=[])
verifier("copies_connues : épisode trouvé, épisode vide écarté, série entière couvre ses épisodes",
         [c["titre"] for c in ep] == ["tvdb:880001:S02E05"]
         and [c["titre"] for c in D.copies_connues("tvdb:880001", registre=rc, inventaires_box=[], index=[])] == ["tvdb:880001:S02E05"])
verifier("copies_connues : titres[] de la box", [c["chemin"] for c in D.copies_connues("tmdb:990002", registre=rc, inventaires_box=[inv_ok],
                                                                                         index=[], maintenant=MAINTENANT)] == ["Films/Autre/Autre.mkv"])
try:
    D.copies_connues("Matrix", registre=rc)
    verifier("copies_connues : titre sans identifiant -> ValueError", False)
except ValueError:
    verifier("copies_connues : titre sans identifiant -> ValueError", True)
# garde « jamais la seule copie »
ok, raison = D.suppression_sure("tmdb:990001", bib["id"], rc, cps)
verifier("suppression_sure : une autre copie sûre sur la box (présente, relevé frais) -> oui (%s)" % raison, ok)
vieux = D.copies_connues("tmdb:990001", registre=rc, inventaires_box=[inv_ok], index=[], maintenant=MAINTENANT + 30 * 3600)
ok, raison = D.suppression_sure("tmdb:990001", bib["id"], rc, vieux)
verifier("suppression_sure : copie de la box d'un relevé de plus de 24 h -> non (%s)" % raison, not ok and "24 h" in raison)
seule = D.copies_connues("tmdb:990001", registre=rc, inventaires_box=[], index=[])
verifier("suppression_sure : seule copie connue (le lien du pool ne compte pas) -> non",
         D.suppression_sure("tmdb:990001", bib["id"], rc, seule) == (False, "seule copie connue"))
rabs = copy.deepcopy(rc)
D.par_identifiant(rabs, U_B1)["etat"] = "absent"
verifier("suppression_sure : autre copie sur un disque absent -> non",
         D.suppression_sure("tmdb:990001", bib["id"], rabs, cps) == (False, "autre copie sur un disque absent"))
autre_taille = [dict(c, taille_octets=c["taille_octets"] + 1) if c["lieu"] == "box" and c["taille_octets"] else c for c in cps]
verifier("suppression_sure : autre copie d'une autre taille -> non", not D.suppression_sure("tmdb:990001", bib["id"], rc, autre_taille)[0])
verifier("suppression_sure : titre sans identifiant -> non", not D.suppression_sure("Matrix", bib["id"], rc, cps)[0])
idx = [{"titre": "tmdb:990001", "disque": "uuid:" + U_B1, "chemin": "Films/x.mkv", "taille_octets": 1000, "vu_le": "2026-12-23"}]
via_index = D.copies_connues("tmdb:990001", registre=rc, inventaires_box=[], index=idx)
verifier("copies_connues : index disques-copies.json lu ; suffit à autoriser", any(c["source"] == "index" for c in via_index)
         and D.suppression_sure("tmdb:990001", bib["id"], rc, via_index)[0])
verifier("copies_connues : ligne de commande sans index ni box -> code 1 (aucune copie)",
         subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "disques.py"), "--copies", "tmdb:990009"], capture_output=True,
                        timeout=30, env=dict(os.environ)).returncode == 1)

# ------------------------------------------------------------------------------------------------ 9. validation, lecture
verifier("lire : fichier absent -> registre vide ; invalide -> vide (strict : Refus)",
         D.lire(os.path.join(T, "rien.json"))["disques"] == [] and D.lire(f)["disques"] == [])
try:
    D.lire(f, strict=True)
    verifier("lire strict : refus", False)
except D.Refus:
    verifier("lire strict : refus", True)
mauvais = copy.deepcopy(r8)
mauvais["disques"][0]["id"] = "Trident"
verifier("validation : id sans préfixe refusé", any("préfixe" in e for e in D.valider(mauvais)))
mauvais = copy.deepcopy(r8)
mauvais["disques"].append(copy.deepcopy(mauvais["disques"][0]))
verifier("validation : identifiant en double refusé", any("double" in e for e in D.valider(mauvais)))
ex = os.path.join(SCRIPTS, "..", "config", "disques.exemple.json")
verifier("modèle config/disques.exemple.json présent et valide", os.path.exists(ex) and D.valider(json.load(open(ex, encoding="utf-8"))) == [])
code = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "disques.py"), "--valider", ex], capture_output=True, timeout=30).returncode
verifier("disques.py --valider sur le modèle : code 0", code == 0)
gi = open(os.path.join(SCRIPTS, "..", ".gitignore"), encoding="utf-8").read()
verifier(".gitignore : le vrai registre et l'index des copies restent hors git, le modèle y entre",
         "/config/disques.json" in gi and "/config/disques-copies.json" in gi and "!/config/disques.exemple.json" in gi)

# registre-sante-20261231 : champs santé (contrat du 30/12 avec l'add-on de la box)
rs = copy.deepcopy(r)
dz = next(x for x in rs["disques"] if x.get("etat") == "present" and x.get("role") == "bibliotheque-perso")
verifier("santé : registre sans champ santé toujours valide", D.valider(rs) == [])
verifier("santé : absente -> « inconnu »", D.sante_lue(dz, MAINTENANT) == ("inconnu", []))
dz.update({"sante": "a-surveiller", "sante_mesure_le": MAINTENANT - 3600, "sante_raisons": ["realloc", "hot"]})
verifier("santé : mesure récente valide et lue", D.valider(rs) == [] and D.sante_lue(dz, MAINTENANT) == ("a-surveiller", ["realloc", "hot"]))
verifier("santé : mesure de plus de 7 jours -> « inconnu »", D.sante_lue(dz, MAINTENANT + 8 * 86400)[0] == "inconnu")
verifier("santé : mesure dans le futur -> « inconnu »", D.sante_lue(dz, MAINTENANT - 7200)[0] == "inconnu")
verifier("santé : date NaN -> « inconnu »", D.sante_lue(dict(dz, sante_mesure_le=float("nan")), MAINTENANT)[0] == "inconnu")
verifier("santé : disque absent -> « inconnu »", D.sante_lue(dict(dz, etat="absent"), MAINTENANT)[0] == "inconnu")
for champ, val, mot in (("sante", "bon", "sante"), ("sante_raisons", ["chaud"], "sante_raisons"), ("sante_raisons", ["hot", "hot"], "sante_raisons"),
                        ("sante_mesure_le", "hier", "sante_mesure_le"), ("sante_mesure_le", True, "sante_mesure_le"),
                        ("sante_mesure_le", float("nan"), "sante_mesure_le"), ("sante_mesure_le", float("inf"), "sante_mesure_le")):
    m = copy.deepcopy(rs)
    next(x for x in m["disques"] if x["id"] == dz["id"])[champ] = val
    verifier("santé : %s=%r refusé" % (champ, val), any(mot in e for e in D.valider(m)))
m = copy.deepcopy(rs)
x = next(x for x in m["disques"] if x["id"] == dz["id"])
x.update({"sante": "sain", "sante_mesure_le": None, "sante_raisons": []})
verifier("santé : « sain » sans mesure refusé", any("sain" in e for e in D.valider(m)))
x.update({"sante": "en-danger", "sante_mesure_le": MAINTENANT - 60, "sante_raisons": ["failing"]})
ok, raison = D.peut_recevoir(m, x, MAINTENANT)
verifier("santé : aucune copie vers un disque en danger (%s)" % raison, not ok and "danger" in raison)
ok2, _ = D.peut_recevoir(m, dict(x, sante_mesure_le=MAINTENANT - 30 * 86400), MAINTENANT)
ok3, _ = D.peut_recevoir(m, dict(x, sante="inconnu", sante_mesure_le=None, sante_raisons=[]), MAINTENANT)
verifier("santé : mesure périmée ou inconnue ne bloque pas plus qu'avant", ok2 == ok3)

# inventaire-cible-20261231 : --appliquer écrit là où MEDIA_DISQUES le dit, jamais dans config/ dans ce cas
autre = os.path.join(T, "ailleurs", "registre.json")
os.makedirs(os.path.dirname(autre))
avant = os.path.getmtime(os.path.join(RACINE, "config", "disques.json"))
ancien = os.environ.get("MEDIA_DISQUES")
os.environ["MEDIA_DISQUES"] = autre
try:
    code, out = lancer("ailleurs", [systeme(), biblio(), pool_wd(), luks()], CIBLES_1, by_id=BY_ID)
finally:
    if ancien is None:
        os.environ.pop("MEDIA_DISQUES", None)
    else:
        os.environ["MEDIA_DISQUES"] = ancien
verifier("MEDIA_DISQUES : --appliquer écrit le registre à l'endroit demandé (%d)" % code,
         code == 0 and os.path.exists(autre) and D.valider(json.load(open(autre, encoding="utf-8"))) == [])
verifier("MEDIA_DISQUES : config/disques.json n'est pas réécrit",
         os.path.getmtime(os.path.join(RACINE, "config", "disques.json")) == avant)

shutil.rmtree(T, ignore_errors=True)
print("%d vérifications, %d échec(s)" % (N[0], len(ECHECS)))
sys.exit(1 if ECHECS else 0)
