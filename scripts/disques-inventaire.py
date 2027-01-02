#!/usr/bin/env python3
"""disques-inventaire.py : relevé des disques et proposition du REGISTRE UNIQUE config/disques.json (registre-disques-20261229).

Relève, sans rien monter, démonter ni formater : lsblk -J, findmnt -J, /dev/disk/by-id, /etc/fstab (et /etc/crypttab) pour les branches
mergerfs, compose.yaml pour les chemins vus par les conteneurs, config/seuils-espace.json pour les seuils, les fichiers de quarantaine de
disques-veille (lecture seule). Puis propose le registre et dit l'écart avec l'existant. Le disque est reconnu par son identifiant
STABLE (uuid:, repli partuuid:, puis numéro de série + partition), jamais par son nom ni par /dev/sdX : un disque renommé reste le même,
deux disques de même nom restent deux disques, un disque qui n'est plus là devient « absent » (jamais retiré, jamais pris pour vide).

Usage :
  disques-inventaire.py [--simuler]          (défaut) relève, propose, montre l'écart ; n'écrit RIEN
  disques-inventaire.py --appliquer          écrit seulement config/disques.json (fichier hors git : il porte les identifiants réels)
  options : --box [FICHIER]                  lit aussi l'inventaire écrit par la box (défaut /var/lib/media-disques-box/inventaire.json)
            --json                           (simulation) affiche le registre proposé, identifiants masqués
            essais : --lsblk F --findmnt F --by-id DOSSIER --fstab F --crypttab F --compose F --env F --quarantaines DOSSIER
                     --registre F (registre existant lu ; défaut config/disques.json) --maintenant UNIX
Codes : 0 fait, 1 relevé impossible ou registre proposé invalide (rien écrit), 2 usage, 3 inventaire de la box refusé (rien écrit).

Inventaire de la box (format version 1, fixé par la box, pris TEL QUEL ; voir disques.valider_box) : id null = lecture seule pour nos
outils, absent du registre ; disque absent = jamais un disque vide ; fichiers_complets false = aucune absence déduite ; seul le statut
« connu » peut recevoir une copie (disques.peut_recevoir) ; version inconnue ou champ manquant = refus de tout le fichier ; relevé de plus
de 24 h (ou lecture en cours) = affiché seulement, rien n'en entre dans le registre. Un niveau titres[] est accepté sans être exigé.
Le nom BOX-NN (nom_attribue) n'est pas un chemin : CoreELEC monte sous /var/media/<étiquette>. Le renommage est fait par la box, jamais
ici : un écart « nom attendu ≠ nom vu » est seulement signalé.
"""
import argparse, datetime, glob, json, os, re, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import disques as D   # noqa: E402

RACINE = D.RACINE
LSBLK = ["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,FSTYPE,LABEL,UUID,PARTUUID,SERIAL,WWN,MODEL,SIZE,MOUNTPOINTS,TRAN,PKNAME,RM,HOTPLUG"]
FINDMNT = ["findmnt", "-J", "-b", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS,SIZE,AVAIL"]
FINDMNT_SANS_TAILLE = ["findmnt", "-J", "-o", "TARGET,SOURCE,FSTYPE,OPTIONS"]   # repli : un montage mort ne doit pas bloquer le relevé
QUARANTAINES = os.environ.get("DISQUES_ETAT", "/var/lib/media-disques")       # quarantaine-<alias> de disques-veille.py (lu seulement)
SYSTEMES_IGNORES = {None, "", "swap", "vfat", "BitLocker", "squashfs", "iso9660", "linux_raid_member", "LVM2_member"}
TAILLE_MIN = 8 * 10 ** 9            # en dessous : partition de service (récupération, EFI…), pas un disque de données
MONTAGES_SYSTEME = {"/", "/boot", "/boot/efi", "[SWAP]"}
# Premier classement d'un volume NOUVEAU au registre, d'après son point de montage (station) : ensuite le registre fait foi (identité).
# DISQUES_ROLES_MONTAGE (JSON {"point": ["rôle", "alias"|null]}) remplace cette table.
ROLES_PAR_MONTAGE = {"/srv/media/trident": ["bibliotheque-perso", "trident"], "/mnt/prive-sauvegarde": ["sauvegarde", None]}
ALIAS_POOLS = {"/srv/media/library": "pool"}
SEUILS_PAR_ALIAS = {"trident": "trident", "pool": "pool"}   # alias du registre -> section de config/seuils-espace.json


# ------------------------------------------------------------------------------------------------ relevé
def _json_commande(cmd, repli=None):
    for c in [cmd] + ([repli] if repli else []):
        try:
            r = subprocess.run(c, capture_output=True, text=True, timeout=20)
            if r.returncode == 0:
                return json.loads(r.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            continue
    raise RuntimeError("%s impossible" % cmd[0])


def lire_by_id(dossier="/dev/disk/by-id"):
    """-> {nom du périphérique (sdd2, nvme0n1p1…): [noms by-id]} (liens lus, rien n'est ouvert)."""
    out = {}
    try:
        noms = sorted(os.listdir(dossier))
    except OSError:
        return out
    for n in noms:
        try:
            cible = os.path.basename(os.readlink(os.path.join(dossier, n)))
        except OSError:
            continue
        out.setdefault(cible, []).append(n)
    return out


def lire_tableau(fichier):
    """fstab / crypttab -> liste de colonnes (commentaires et lignes vides ignorés ; « \\040 » = espace)."""
    out = []
    try:
        with open(fichier, encoding="utf-8") as h:
            for l in h:
                l = l.split("#", 1)[0].strip()
                if l:
                    out.append([c.replace("\\040", " ") for c in l.split()])
    except OSError:
        pass
    return out


def _montages(n):
    m = n.get("mountpoints")
    if m is None:
        m = [n.get("mountpoint")]
    return [x for x in m if x]


def _numero_partition(nom, parent):
    if nom == parent:
        return 0
    m = re.search(r"(\d+)$", nom[len(parent):] if parent and nom.startswith(parent) else nom)
    return int(m.group(1)) if m else 0


def volumes_lsblk(lsblk, by_id, findmnt):
    """lsblk -J -> volumes de données (une partition ou un disque entier qui porte un système de fichiers, ou un conteneur LUKS).
    Écartés : boucles, zram, disque du système (il porte /, /boot ou la mémoire d'échange), partitions sans système de fichiers de
    données ou de moins de 8 Go."""
    monts = {}   # source -> [(cible, fstype, taille, libre)]
    def parcourir(fs):
        for f in fs:
            monts.setdefault(f.get("source"), []).append(f)
            parcourir(f.get("children") or [])
    parcourir((findmnt or {}).get("filesystems") or [])
    vols = []
    for disque in (lsblk or {}).get("blockdevices") or []:
        if disque.get("type") != "disk" or str(disque.get("name", "")).startswith(("zram", "loop")):
            continue
        tous = []
        def descendre(n, profondeur=0):
            tous.append(n)
            for c in n.get("children") or []:
                descendre(c, profondeur + 1)
        descendre(disque)
        if any(set(_montages(n)) & MONTAGES_SYSTEME for n in tous):
            continue
        candidats = [n for n in [disque] + (disque.get("children") or []) if n.get("type") in ("disk", "part")]
        for n in candidats:
            if n is disque and disque.get("children"):
                continue
            fs = n.get("fstype")
            if fs in SYSTEMES_IGNORES or int(n.get("size") or 0) < TAILLE_MIN:
                continue
            enfants = n.get("children") or []
            montage_de = n if _montages(n) else next((c for c in enfants if _montages(c)), None)
            points = _montages(montage_de) if montage_de else []
            point = sorted(points, key=len)[0] if points else None
            src = (montage_de or n).get("path") or "/dev/" + (montage_de or n).get("name", "")
            infos = next((f for f in monts.get(src, []) if f.get("target") == point), {}) if point else {}
            nom = n.get("name")
            ids = {"uuid": (n.get("uuid") or "").lower() or None, "partuuid": (n.get("partuuid") or "").lower() or None,
                   "serie": disque.get("serial") or None, "wwn": (disque.get("wwn") or "").lower() or None,
                   "partition": _numero_partition(nom, disque.get("name")), "by_id": sorted(by_id.get(nom, [])),
                   "modele": (disque.get("model") or "").strip() or None}
            vols.append({"dev": nom, "systeme": (infos.get("fstype") or (montage_de or {}).get("fstype") or fs), "fstype_lsblk": fs,
                         "nom": n.get("label"), "identifiants": ids, "taille_octets": int(n.get("size") or 0),
                         "transport": disque.get("tran"), "montage": point, "libre_octets": _entier(infos.get("avail")),
                         "chiffre": fs == "crypto_LUKS", "ouvert": fs == "crypto_LUKS" and bool(enfants)})
    return vols


def _entier(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def id_stable(v):
    ids = v["identifiants"]
    if ids.get("uuid"):
        return "uuid:" + ids["uuid"]
    if ids.get("partuuid"):
        return "partuuid:" + ids["partuuid"]
    if ids.get("serie"):
        return "serie:%s:%s" % (ids["serie"], ids.get("partition") or 0)
    if ids.get("by_id"):
        return "by-id:" + ids["by_id"][0]
    return None


def resoudre_spec(spec, crypttab):
    """Première colonne de fstab -> clés d'identité (uuid:, partuuid:, by-id:) ; /dev/mapper/<nom> -> l'UUID du conteneur LUKS de crypttab."""
    m = re.match(r"^/dev/mapper/(.+)$", spec)
    if m:
        for c in crypttab:
            if c and c[0] == m.group(1) and len(c) > 1:
                return resoudre_spec(c[1], [])
        return []
    for p, k in (("UUID=", "uuid:"), ("PARTUUID=", "partuuid:"), ("/dev/disk/by-uuid/", "uuid:"), ("/dev/disk/by-partuuid/", "partuuid:")):
        if spec.startswith(p):
            return [k + spec[len(p):].strip('"').lower()]
    if spec.startswith("/dev/disk/by-id/"):
        return ["by-id:" + spec[len("/dev/disk/by-id/"):]]
    return []


def pools_fstab(fstab, findmnt):
    """-> {point du pool: [branches]} : lignes fuse.mergerfs de fstab (branches « /a:/b », motifs développés), plus les montages
    mergerfs vus par findmnt (branches inconnues ici : celles du registre sont gardées)."""
    pools = {}
    for c in fstab:
        if len(c) >= 3 and c[2] == "fuse.mergerfs":
            br = []
            for b in c[0].split(":"):
                b = b.split("=", 1)[0].rstrip("/") or "/"
                br.extend(sorted(glob.glob(b)) if re.search(r"[*?\[]", b) else [b])
            pools[c[1].rstrip("/") or "/"] = br
    def parcourir(fs):
        for f in fs:
            if f.get("fstype") == "fuse.mergerfs":
                pools.setdefault(f["target"].rstrip("/") or "/", None)
            parcourir(f.get("children") or [])
    parcourir((findmnt or {}).get("filesystems") or [])
    return pools


def libre_montage(findmnt, point):
    def parcourir(fs):
        for f in fs:
            if f.get("target") == point:
                return f
            r = parcourir(f.get("children") or [])
            if r:
                return r
    f = parcourir((findmnt or {}).get("filesystems") or []) or {}
    return _entier(f.get("avail")), bool(f)


def lire_seuils(fichier=None):
    try:
        with open(fichier or os.path.join(RACINE, "config", "seuils-espace.json"), encoding="utf-8") as h:
            brut = json.load(h)
    except (OSError, ValueError):
        return {}
    return {k: {c: v for c, v in s.items() if not c.startswith("_") and isinstance(v, (int, float)) and not isinstance(v, bool)}
            for k, s in brut.items() if isinstance(s, dict) and not k.startswith("_")}


# ------------------------------------------------------------------------------------------------ proposition
def _trouver(existant, v, lieu=None):
    """Entrée du registre existant qui EST ce volume (mêmes clés d'identité fortes : uuid, partuuid, série+partition, by-id)."""
    cles = {c for c in D.cles_identite({"id": id_stable(v), "identifiants": v["identifiants"]}) if not c.startswith(("wwn:",))}
    for d in existant.get("disques", []):
        if lieu and d.get("lieu") != lieu:
            continue
        if cles & {c for c in D.cles_identite(d) if not c.startswith("wwn:")}:
            return d
    return None


def proposer(existant, vols, fstab, crypttab, findmnt, montages, seuils, quarantaines, inv_box=None, maintenant=None):
    """Registre proposé et liste des écarts (textes, identifiants masqués). Fonction pure : rien n'est lu ni écrit ici."""
    maintenant = time.time() if maintenant is None else maintenant
    jour = datetime.date.fromtimestamp(maintenant).isoformat()
    roles_montage = dict(ROLES_PAR_MONTAGE)
    if os.environ.get("DISQUES_ROLES_MONTAGE"):
        try:
            roles_montage = json.loads(os.environ["DISQUES_ROLES_MONTAGE"])
        except ValueError:
            pass
    ecarts, notes = [], []
    anciens = {d["id"]: d for d in existant.get("disques", [])}
    # disques vus ailleurs que sur la station (box) : repris tels quels ; seul l'inventaire de la box les met à jour
    nouveaux = [dict(d) for d in existant.get("disques", []) if d.get("lieu") != "station"]
    vus = {d["id"] for d in nouveaux}
    pools_vus = pools_fstab(fstab, findmnt)
    pools_anciens = {p["montage"]: p for p in existant.get("pools", [])}
    # point de montage attendu d'après fstab (pour un volume présent mais non monté, ou absent)
    attendu = {}
    for c in fstab:
        if len(c) >= 3 and c[2] not in ("fuse.mergerfs", "swap"):
            for k in resoudre_spec(c[0], crypttab):
                attendu.setdefault(k, c[1].rstrip("/") or "/")
    branche_de = {}
    for point, br in pools_vus.items():
        for b in br or (pools_anciens.get(point, {}).get("branches_montages") or []):
            branche_de[b] = point

    def pool_pour(montage):
        if not montage:
            return None
        meilleur = None
        for b, point in branche_de.items():
            if D._sous(b, montage) or D._sous(montage, b):
                meilleur = point
        return meilleur

    for v in vols:
        ident = id_stable(v)
        if ident is None:
            notes.append("volume %s sans identifiant stable : ignoré" % v["dev"])
            continue
        ancien = _trouver(existant, v)
        if ancien is not None and ancien.get("lieu") != "station":
            ecarts.append("DÉPLACÉ %s : vu sur la station, était sur la box" % D.masquer(ancien["id"]))
            nouveaux = [x for x in nouveaux if x["id"] != ancien["id"]]
            vus.discard(ancien["id"])
            ancien = dict(ancien)
            ancien.pop("box", None)
        if ancien is not None and ancien["id"] in vus:
            notes.append("volume %s : même identité qu'un autre volume relevé, ignoré" % D.masquer(ident))
            continue
        cles = D.cles_identite({"id": ident, "identifiants": v["identifiants"]})
        montage = v["montage"] or next((attendu[k] for k in cles if k in attendu), None) or (ancien or {}).get("montage")
        d = dict(ancien) if ancien else {"id": ident, "arrivee": jour}
        d["id"] = ancien["id"] if ancien else ident
        vus.add(d["id"])
        d.update({"lieu": "station", "nom": v["nom"], "montage": montage, "monte": bool(v["montage"]), "vu_le": jour,
                  "identifiants": {k: x for k, x in v["identifiants"].items() if x not in (None, [], "")},
                  "systeme": v["systeme"], "taille_octets": v["taille_octets"], "libre_octets": v["libre_octets"],
                  "transport": v["transport"]})
        if v["chiffre"]:
            d["chiffre"] = True
        point_pool = pool_pour(montage)
        role = (ancien or {}).get("role")
        if point_pool and role in (None, "a-classer", "pool"):
            if role != "pool" and ancien:
                ecarts.append("%s : devient une branche du pool %s" % (D.masquer(d["id"]), point_pool))
            d["role"], d["pool"] = "pool", point_pool
        elif role is None:
            r = roles_montage.get(montage) if montage else None
            d["role"] = r[0] if r else "a-classer"
            if r and r[1]:
                pris = [x for x in existant.get("disques", []) + nouveaux if x.get("alias") == r[1] and x.get("id") != d["id"]]
                if pris:
                    ecarts.append("%s : monté où l'était « %s » (%s), mais ce n'est PAS le même disque : alias non donné, à décider"
                                  % (D.masquer(d["id"]), r[1], D.masquer(pris[0]["id"])))
                else:
                    d["alias"] = r[1]
        elif role == "pool" and not point_pool:
            ecarts.append("%s : rôle pool, mais n'est plus une branche d'aucun pool (rôle gardé, à revoir)" % D.masquer(d["id"]))
        if d.get("role") != "pool":
            d.pop("pool", None)
        d.setdefault("arborescence", list(D.ARBORESCENCE.get(d["role"], [])))
        if d.get("alias") in SEUILS_PAR_ALIAS and d.get("role") != "pool":
            d["seuils"] = dict(seuils.get(SEUILS_PAR_ALIAS[d["alias"]], {}))
        else:
            d.setdefault("seuils", {})
        autres = [x["montage"] for x in vols if x["montage"] and x["montage"] != v["montage"]] + list(pools_vus)
        d["conteneurs"] = [{"conteneur": c["conteneur"], "station": c["station"], "services": c["services"]}
                           for c in D.conteneurs_pour(v["montage"] or montage, montages, autres)]
        etat = "present"
        alias_q = d.get("alias") or (ALIAS_POOLS.get(d.get("pool")) if d.get("role") == "pool" else None)
        if (ancien or {}).get("etat") == "quarantaine":
            etat = "quarantaine"
        elif alias_q and alias_q in quarantaines:
            etat = "quarantaine"
            ecarts.append("%s : en quarantaine (disques-veille, quarantaine-%s)" % (D.masquer(d["id"]), alias_q))
        d["etat"] = etat
        if ancien is None:
            ecarts.append("NOUVEAU %s « %s » (%s, %s Go) : rôle %s%s" % (D.masquer(d["id"]), v["nom"] or "sans nom", v["systeme"],
                          v["taille_octets"] // 10 ** 9, d["role"], ", monté sur " + v["montage"] if v["montage"] else ", non monté"))
        else:
            if ancien.get("nom") != v["nom"]:
                ecarts.append("RENOMMÉ %s : « %s » -> « %s » (même disque)" % (D.masquer(d["id"]), ancien.get("nom"), v["nom"]))
            if ancien.get("etat") == "absent":
                ecarts.append("REVENU %s « %s »" % (D.masquer(d["id"]), v["nom"]))
            if ancien.get("montage") != montage:
                ecarts.append("MONTAGE %s : %s -> %s" % (D.masquer(d["id"]), ancien.get("montage"), montage))
        if v["montage"] is None and not v["chiffre"]:
            notes.append("%s « %s » présent mais non monté" % (D.masquer(d["id"]), v["nom"]))
        nouveaux.append(d)

    # disques de la station qui n'ont pas été vus : absents (jamais retirés, jamais « vides »)
    for ident, a in anciens.items():
        if ident in vus or a.get("lieu") != "station":
            continue
        d = dict(a)
        if a.get("etat") == "present":
            ecarts.append("ABSENT %s « %s » (dernier relevé : %s)" % (D.masquer(ident), a.get("nom"), a.get("vu_le")))
            d["etat"] = "absent"
        d["monte"], d["libre_octets"] = False, None
        nouveaux.append(d)
        vus.add(ident)

    # pools
    pools = []
    for point in sorted(set(pools_vus) | set(pools_anciens)):
        ancien = pools_anciens.get(point, {})
        p = dict(ancien) if ancien else {"montage": point}
        p["montage"] = point
        if ALIAS_POOLS.get(point) and not ancien:
            p["alias"] = ALIAS_POOLS[point]
        br_ids = [d["id"] for d in nouveaux if d.get("role") == "pool" and d.get("pool") == point]
        avant = set(ancien.get("branches") or [])
        for x in sorted(set(br_ids) - avant):
            if ancien:
                ecarts.append("BRANCHE AJOUTÉE au pool %s : %s" % (point, D.masquer(x)))
        for x in sorted(avant - set(br_ids)):
            ecarts.append("BRANCHE RETIRÉE du pool %s : %s" % (point, D.masquer(x)))
        p["branches"] = br_ids
        if pools_vus.get(point):
            p["branches_montages"] = list(pools_vus[point])
        if not ancien:
            ecarts.append("NOUVEAU POOL %s (%d branche(s))" % (point, len(br_ids)))
        libre, monte = libre_montage(findmnt, point)
        p["monte"], p["libre_octets"] = monte, libre
        p["seuils"] = dict(seuils.get(SEUILS_PAR_ALIAS.get(p.get("alias")), {})) if p.get("alias") in SEUILS_PAR_ALIAS else p.get("seuils", {})
        p.setdefault("arborescence", list(D.ARBORESCENCE_POOL))
        autres = [d["montage"] for d in nouveaux if d.get("montage")]
        p["conteneurs"] = [{"conteneur": c["conteneur"], "station": c["station"], "services": c["services"]}
                           for c in D.conteneurs_pour(point, montages, [a for a in autres if a != point])]
        pools.append(p)

    registre = {"version": D.VERSION, "genere_le": jour, "disques": nouveaux, "pools": pools,
                "noms_retires": list(existant.get("noms_retires") or [])}
    if inv_box is not None:
        _fusion_box(registre, existant, inv_box, maintenant, jour, ecarts, notes)
    registre["disques"].sort(key=lambda d: (d.get("lieu", ""), d.get("role", ""), d.get("montage") or "~", d["id"]))
    for d in registre["disques"]:
        e = D.ecart_nom(d)
        if e:
            ecarts.append("NOM %s : %s (renommage à faire par la box, sur proposition ; rien n'est scanné d'ici là)"
                          % (D.masquer(d["id"]), e))
    for d in registre["disques"]:
        ok, raison = D.scan_autorise(registre, d)
        if not ok and "deux disques" in raison:
            ecarts.append("HOMONYMES %s : %s (identifiants distincts : deux disques)" % (D.masquer(d["id"]), raison))
    return registre, ecarts, notes


def _fusion_box(registre, existant, inv, maintenant, jour, ecarts, notes):
    if D.box_perime(inv, maintenant) or inv["lecture_en_cours"]:
        notes.append("inventaire de la box %s : affiché seulement, rien n'entre au registre"
                     % ("de plus de 24 h" if D.box_perime(inv, maintenant) else "en cours de lecture"))
        for b in inv["disques"]:
            notes.append("  box : %s « %s » %s" % (D.masquer(b["id"]) if b["id"] else "(sans identifiant)", b["nom"],
                                                    "présent" if b["present"] else "absent"))
        return
    for b in inv["disques"]:
        if b["id"] is None:
            notes.append("box : « %s » sans identifiant : lecture seule pour nos outils, hors registre" % b["nom"])
            continue
        ancien = D.par_identifiant(registre, b["id"])
        if ancien is not None and ancien.get("lieu") == "station" and ancien.get("etat") == "present":
            ecarts.append("CONFLIT %s : vu à la fois sur la station et sur la box ; entrée de la station gardée" % D.masquer(b["id"]))
            continue
        k = b["id"].split(":", 1)
        nouveau = ancien is None
        d = dict(ancien) if ancien else {"id": k[0] + ":" + k[1].lower(), "arrivee": jour, "role": "box",
                                         "arborescence": list(D.ARBORESCENCE["box"]), "seuils": {}, "conteneurs": []}
        if ancien is not None and ancien.get("lieu") != "box":
            ecarts.append("DÉPLACÉ %s : de la station vers la box" % D.masquer(d["id"]))
        d.update({"lieu": "box", "nom": b["nom"], "montage": b["montage"] if b["present"] else None, "systeme": b["systeme"],
                  "taille_octets": b["taille"], "libre_octets": b["libre"] if b["present"] else None,
                  "identifiants": {k[0]: k[1].lower()},
                  "box": {"statut": b["statut"], "ecriture": b["ecriture"], "libre_octets": b["libre"] if b["present"] else None,
                          "releve": inv["releve"], "vu_le": b["vu_le"], "fichiers_complets": b["fichiers_complets"],
                          "nb_fichiers": len(b["fichiers"])}})
        d.pop("pool", None)
        if b["present"]:
            d["vu_le"] = jour
            if d.get("etat") != "quarantaine":
                if (ancien or {}).get("etat") == "absent":
                    ecarts.append("REVENU (box) %s « %s »" % (D.masquer(d["id"]), b["nom"]))
                d["etat"] = "present"
        elif d.get("etat") != "quarantaine":
            if (ancien or {}).get("etat") == "present":
                ecarts.append("ABSENT (box) %s « %s » : jamais pris pour un disque vide" % (D.masquer(d["id"]), b["nom"]))
            d["etat"] = "absent"
        if not d.get("nom_attribue") and b["statut"] == "connu":
            pris = {x.get("nom_attribue") for x in registre["disques"]} | set(registre.get("noms_retires") or [])
            if b["nom"] and re.match(r"^BOX-\d{2,9}$", b["nom"]) and b["nom"] not in pris:
                d["nom_attribue"] = b["nom"]
            else:
                d["nom_attribue"] = D.prochain_nom(registre)
            ecarts.append("NOM ATTRIBUÉ %s : %s" % (D.masquer(d["id"]), d["nom_attribue"]))
        if nouveau:
            ecarts.append("NOUVEAU (box) %s « %s » : statut %s" % (D.masquer(d["id"]), b["nom"], b["statut"]))
        elif ancien.get("nom") != b["nom"] and b["present"]:
            ecarts.append("RENOMMÉ (box) %s : « %s » -> « %s » (même disque)" % (D.masquer(d["id"]), ancien.get("nom"), b["nom"]))
        if ancien is not None:
            registre["disques"] = [x for x in registre["disques"] if x is not ancien and x.get("id") != ancien.get("id")]
        registre["disques"].append(d)


# ------------------------------------------------------------------------------------------------ affichage
def _go(o):
    return "-" if o is None else "%d Go" % (o // 10 ** 9)


def afficher(registre, ecarts, notes, existant):
    print("Registre proposé : %d disque(s), %d pool(s) ; existant : %d disque(s)" % (len(registre["disques"]), len(registre["pools"]),
                                                                                    len(existant.get("disques", []))))
    for d in registre["disques"]:
        print("  %-20s %-7s %-18s %-11s %-18s %-26s libre %-8s%s%s" % (
            D.masquer(d["id"]), d["lieu"], d["role"], d["etat"], ("« %s »" % d["nom"]) if d.get("nom") else "(sans nom)",
            d.get("montage") or "-", _go(d.get("libre_octets")), "  alias " + d["alias"] if d.get("alias") else "",
            "  nom attribué " + d["nom_attribue"] if d.get("nom_attribue") else ""))
    for p in registre["pools"]:
        print("  pool %-15s branches %s ; libre %s ; seuils %s ; %d chemin(s) de conteneur" % (
            p["montage"], ", ".join(D.masquer(x) for x in p["branches"]) or "aucune", _go(p.get("libre_octets")),
            json.dumps(p.get("seuils") or {}, sort_keys=True), len(p.get("conteneurs") or [])))
    print("Écart avec l'existant : %s" % ("aucun" if not ecarts else "%d" % len(ecarts)))
    for e in ecarts:
        print("  - " + e)
    for n in notes:
        print("  note : " + n)


def masque_registre(r):
    """Copie montrable : identifiants réduits à leurs quatre derniers caractères, noms by-id et numéros de série retirés."""
    r = json.loads(json.dumps(r))
    for d in r["disques"]:
        d["id"] = D.masquer(d["id"])
        ids = d.get("identifiants") or {}
        for k in list(ids):
            if k in ("serie", "wwn", "by_id"):
                ids[k] = "(masqué)"
            elif k in ("uuid", "partuuid"):
                ids[k] = "…" + str(ids[k])[-4:]
    for p in r["pools"]:
        p["branches"] = [D.masquer(x) for x in p["branches"]]
    return r


# ------------------------------------------------------------------------------------------------ principal
def main(argv):
    a = argparse.ArgumentParser(add_help=False)
    g = a.add_mutually_exclusive_group()
    g.add_argument("--simuler", action="store_true")
    g.add_argument("--appliquer", action="store_true")
    a.add_argument("--box", nargs="?", const=D.BOX_INVENTAIRE)
    a.add_argument("--json", action="store_true")
    for o in ("--lsblk", "--findmnt", "--by-id", "--fstab", "--crypttab", "--compose", "--env", "--quarantaines", "--registre",
              "--seuils", "--maintenant"):
        a.add_argument(o)
    try:
        o = a.parse_args(argv)
    except SystemExit:
        print("usage : disques-inventaire.py [--simuler | --appliquer] [--box [FICHIER]] [--json]", file=sys.stderr)
        return 2
    maintenant = float(o.maintenant) if o.maintenant else time.time()
    cible = D.FICHIER   # MEDIA_DISQUES s'il est donné (même registre que disques.py et disques-evenements.py), sinon config/disques.json
    try:
        lsblk = json.load(open(o.lsblk, encoding="utf-8")) if o.lsblk else _json_commande(LSBLK)
        findmnt = json.load(open(o.findmnt, encoding="utf-8")) if o.findmnt else _json_commande(FINDMNT, FINDMNT_SANS_TAILLE)
    except (OSError, ValueError, RuntimeError) as e:
        print("relevé impossible : %s ; rien n'est écrit" % e, file=sys.stderr)
        return 1
    inv_box = None
    if o.box:
        try:
            inv_box = D.lire_box(o.box)
        except D.Refus as e:
            print("REFUS : %s ; rien n'est écrit" % e, file=sys.stderr)
            return 3
    existant_f = o.registre or cible
    try:
        existant = D.lire(existant_f, strict=True)
    except D.Refus as e:
        print("registre existant refusé (%s) : corrigez-le ou retirez-le ; rien n'est écrit" % e, file=sys.stderr)
        return 1
    by_id = lire_by_id(o.by_id or "/dev/disk/by-id")
    fstab = lire_tableau(o.fstab or "/etc/fstab")
    crypttab = lire_tableau(o.crypttab or "/etc/crypttab")
    compose = o.compose or os.path.join(RACINE, "compose.yaml")
    envs = [o.env] if o.env else [os.path.join(RACINE, ".env")] + ([] if os.path.exists(os.path.join(RACINE, ".env"))
                                                                       else ["/srv/media-stack/.env"])
    montages = D.montages_compose(compose, envs)
    seuils = lire_seuils(o.seuils)
    qdir = o.quarantaines or QUARANTAINES
    quarantaines = {os.path.basename(f)[len("quarantaine-"):] for f in glob.glob(os.path.join(qdir, "quarantaine-*"))}
    vols = volumes_lsblk(lsblk, by_id, findmnt)
    registre, ecarts, notes = proposer(existant, vols, fstab, crypttab, findmnt, montages, seuils, quarantaines, inv_box, maintenant)
    erreurs = D.valider(registre)
    afficher(registre, ecarts, notes, existant)
    if erreurs:
        print("registre proposé INVALIDE (rien n'est écrit) :", file=sys.stderr)
        for e in erreurs:
            print("  " + e, file=sys.stderr)
        return 1
    if not o.appliquer:
        if o.json:
            print(json.dumps(masque_registre(registre), ensure_ascii=False, indent=1, sort_keys=True))
        print("SIMULATION : rien n'est écrit (--appliquer écrit seulement %s)" % os.path.relpath(cible, RACINE))
        return 0
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".disques-", suffix=".json", dir=os.path.dirname(cible))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(registre, h, ensure_ascii=False, indent=1, sort_keys=True)
            h.write("\n")
        os.chmod(tmp, 0o640)
        os.replace(tmp, cible)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print("écrit : %s (%d disque(s), %d pool(s))" % (os.path.relpath(cible, RACINE), len(registre["disques"]), len(registre["pools"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
