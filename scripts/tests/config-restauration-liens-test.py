#!/usr/bin/env python3
"""config-restauration-liens-test.py : essai HERMÉTIQUE de la règle « lien hors arbre » de config-restauration-test.py (29/12/2026).

Constat d'origine : « systemctl enable » d'une unité qui porte WantedBy=<autre unité media-*> crée
/etc/systemd/system/<autre>.wants/<unité> -> /etc/systemd/system/<unité> (cible ABSOLUE, comme tous les liens d'activation). La sauvegarde
prend /etc/systemd/system/media-* : le dossier .wants entre dans l'archive, et l'ancienne règle (toute cible absolue = échec) rendait le test de
restauration rouge alors que l'archive était saine (le lien ET l'unité y sont, une restauration les remet tous les deux).

Vérifié ici, sans aucune vraie archive, sans clé, sans réseau, tout dans un dossier temporaire supprimé à la fin :
  - juger_lien : lien d'activation admis (wants / requires / upholds, service / timer / path, unité à modèle) ; refusés : cible absolue ailleurs
    que /etc/systemd/system, cible dans un sous-dossier, cible avec « .. », lien absolu posé hors d'un dossier d'activation, lien relatif qui
    sort de l'archive ; lien relatif interne toujours admis ; liens physiques comme avant ;
  - activations_sans_cible : un lien d'activation dont l'unité n'est PAS un fichier ordinaire de l'archive reste un échec (lien mort après restauration) ;
  - de bout en bout (--simuler --archive sur de petites archives en clair fabriquées ici) : l'archive « saine » ne donne plus « lien hors arbre »,
    les archives piégées le donnent toujours, l'unité manquante donne « lien d'activation sans sa cible ». Ces petites archives s'arrêtent sur
    « archive trop petite » AVANT toute extraction : rien n'est écrit dans /dev/shm ni dans /var/tmp, aucun état n'est écrit (--simuler).
Usage : python3 -I config-restauration-liens-test.py"""
import hashlib, importlib.util, io, os, shutil, subprocess, sys, tarfile, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(ICI), "config-restauration-test.py")
D = tempfile.mkdtemp(prefix="config-restauration-liens-essai-")
os.chmod(D, 0o700)
OK, KO = [0], []
SYS = "etc/systemd/system/"


def verifier(nom, cond, detail=""):
    OK[0] += 1
    print(("  ok    " if cond else "  ÉCHEC ") + nom + ("" if cond or not detail else " : " + str(detail)[-500:]), flush=True)
    if not cond:
        KO.append(nom)


def charger():
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("config_restauration_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fabriquer(nom, fichiers, liens, physiques=()):
    """Petite archive en clair media-config-*.tar.zst + son .sha256. fichiers : {chemin: octets} ; liens : {chemin: cible symbolique}."""
    brut = io.BytesIO()
    with tarfile.open(fileobj=brut, mode="w") as tf:
        for chemin, contenu in fichiers.items():
            ti = tarfile.TarInfo(chemin); ti.size = len(contenu); ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(contenu))
        for chemin, cible in liens.items():
            ti = tarfile.TarInfo(chemin); ti.type = tarfile.SYMTYPE; ti.linkname = cible; ti.mode = 0o777
            tf.addfile(ti)
        for chemin, cible in physiques:
            ti = tarfile.TarInfo(chemin); ti.type = tarfile.LNKTYPE; ti.linkname = cible
            tf.addfile(ti)
    arch = os.path.join(D, nom)
    r = subprocess.run(["zstd", "-q", "-o", arch], input=brut.getvalue(), capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("zstd : " + r.stderr.decode(errors="replace")[:200])
    with open(arch, "rb") as f:
        somme = hashlib.sha256(f.read()).hexdigest()
    with open(arch + ".sha256", "w") as f:
        f.write("%s  %s\n" % (somme, nom))
    return arch


def lancer(arch):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": D, "PYTHONDONTWRITEBYTECODE": "1",
           "MEDIA_CFG_ETAT": D + "/etat", "MEDIA_SAUV_DEST": D + "/absent-1", "MEDIA_SAUV_DEST2": D + "/absent-2", "MEDIA_SAUV_CLE": D + "/absente.cle"}
    r = subprocess.run([sys.executable, "-I", SCRIPT, "--simuler", "--archive", arch], capture_output=True, text=True, env=env, timeout=60, cwd=D)
    return r.returncode, r.stdout + r.stderr


def temporaires():
    return sorted(os.path.join(b, x) for b in ("/dev/shm", "/var/tmp") if os.path.isdir(b) for x in os.listdir(b) if x.startswith("config-restau."))


try:
    m = charger()
    print("— juger_lien : liens d'activation de systemd")
    J = m.juger_lien
    verifier("wants : service tiré par un service, cible absolue dans /etc/systemd/system",
             J(SYS + "media-atelier-tri.service.wants/media-atelier-controle.service", "/etc/systemd/system/media-atelier-controle.service")
             == ("activation", SYS + "media-atelier-controle.service"))
    verifier("wants : minuterie sous timers.target.wants", J(SYS + "timers.target.wants/media-atelier.timer", "/etc/systemd/system/media-atelier.timer")[0] == "activation")
    verifier("requires et upholds admis de la même façon",
             J(SYS + "media-atelier.service.requires/media-atelier-a.path", "/etc/systemd/system/media-atelier-a.path")[0] == "activation"
             and J(SYS + "media-atelier.service.upholds/media-atelier-b.service", "/etc/systemd/system/media-atelier-b.service")[0] == "activation")
    verifier("instance d'une unité à modèle : la cible attendue est le modèle",
             J(SYS + "multi-user.target.wants/media-atelier@salon.service", "/etc/systemd/system/media-atelier@.service") == ("activation", SYS + "media-atelier@.service"))
    print("— juger_lien : ce qui reste refusé")
    verifier("cible absolue hors de /etc/systemd/system (/usr/lib/systemd/system)",
             J(SYS + "media-atelier-tri.service.wants/media-atelier-x.service", "/usr/lib/systemd/system/media-atelier-x.service") == ("hors", None))
    verifier("cible absolue vers un script de la pile", J(SYS + "media-atelier-tri.service.wants/media-atelier-x.service", "/srv/media-stack/scripts/media-atelier-x.service")[0] == "hors")
    verifier("cible absolue dans un sous-dossier de /etc/systemd/system", J(SYS + "media-atelier-tri.service.wants/a.service", "/etc/systemd/system/sous/a.service")[0] == "hors")
    verifier("cible absolue avec « .. »", J(SYS + "media-atelier-tri.service.wants/a.service", "/etc/systemd/system/../shadow.service")[0] == "hors")
    verifier("cible absolue qui n'est pas une unité (/etc/shadow, /etc/systemd/system/secret.conf)",
             J(SYS + "media-atelier-tri.service.wants/a.service", "/etc/shadow")[0] == "hors"
             and J(SYS + "media-atelier-tri.service.wants/a.service", "/etc/systemd/system/secret.conf")[0] == "hors")
    verifier("lien absolu posé hors d'un dossier d'activation (unité = lien direct, config de la pile)",
             J(SYS + "media-atelier.service", "/etc/systemd/system/media-autre.service")[0] == "hors"
             and J("srv/media-stack/config/atelier/courant.service", "/etc/systemd/system/media-autre.service")[0] == "hors")
    verifier("lien d'activation plus profond que prévu", J(SYS + "a.service.wants/sous/b.service", "/etc/systemd/system/b.service")[0] == "hors")
    verifier("lien relatif qui sort de l'archive", J("srv/x", "../../etc/passwd")[0] == "hors" and J("x", "../y")[0] == "hors")
    verifier("lien relatif interne admis comme avant", J("srv/media-stack/config/atelier/courant", "versions/3") == ("dedans", None)
             and J(SYS + "a.service.wants/b.service", "../b.service") == ("dedans", None))
    verifier("lien physique : interne admis, absolu refusé", J("srv/b", "srv/a", False)[0] == "dedans" and J("srv/b", "/etc/passwd", False)[0] == "hors")
    print("— activations_sans_cible")
    acts = [(SYS + "a.service.wants/b.service", SYS + "b.service"), (SYS + "a.service.wants/c.service", SYS + "c.service")]
    verifier("unité présente : rien ; unité absente : signalée", m.activations_sans_cible(acts, {SYS + "b.service"}) == [acts[1]])
    verifier("aucun lien : liste vide", m.activations_sans_cible([], set()) == [])

    print("— de bout en bout (--simuler --archive, petites archives en clair fabriquées ici)")
    avant = temporaires()
    unite = b"[Unit]\nDescription=Atelier de tri (essai)\n[Service]\nType=oneshot\nExecStart=/bin/true\n[Install]\nWantedBy=media-atelier-tri.service\n"
    base = {SYS + "media-atelier-tri.service": unite, SYS + "media-atelier-controle.service": unite, "srv/media-stack/GUIDE.md": b"guide d'essai\n"}
    lien = SYS + "media-atelier-tri.service.wants/media-atelier-controle.service"
    rc, out = lancer(fabriquer("media-config-20260101-000001.tar.zst", base, {lien: "/etc/systemd/system/media-atelier-controle.service"}))
    verifier("archive saine avec lien d'activation : plus de « lien hors arbre »", "lien hors arbre" not in out and "sans sa cible" not in out, out)
    verifier("archive saine : le lien d'activation est compté", "liens d'activation systemd" in out and ": 1" in out, out)
    verifier("archive saine : seul échec = taille (arrêt avant extraction)", rc == 1 and "archive trop petite" in out and "(1 échec" in out and "extraction dans" not in out, out)
    sans = dict(base); del sans[SYS + "media-atelier-controle.service"]
    rc, out = lancer(fabriquer("media-config-20260101-000002.tar.zst", sans, {lien: "/etc/systemd/system/media-atelier-controle.service"}))
    verifier("unité visée absente de l'archive : « lien d'activation sans sa cible »", rc == 1 and "lien d'activation sans sa cible dans l'archive : " + lien in out, out)
    rc, out = lancer(fabriquer("media-config-20260101-000003.tar.zst", base, {lien: "/usr/lib/systemd/system/media-atelier-controle.service"}))
    verifier("cible absolue hors de /etc/systemd/system : « lien hors arbre » comme avant", rc == 1 and "lien hors arbre : " + lien in out, out)
    rc, out = lancer(fabriquer("media-config-20260101-000004.tar.zst", base, {"srv/media-stack/config/fuite": "/etc/shadow", "srv/media-stack/remonte": "../../../etc"}))
    verifier("liens piégés (absolu quelconque, remontée) : deux « lien hors arbre »", rc == 1 and out.count("lien hors arbre") == 2, out)
    verifier("aucun état écrit (--simuler)", not os.path.exists(D + "/etat"))
    verifier("rien laissé dans /dev/shm ni /var/tmp", temporaires() == avant, temporaires())
except Exception as e:      # noqa
    verifier("essai de la règle des liens", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("=> %d vérifications, %d échec(s)" % (OK[0], len(KO)))
sys.exit(1 if KO else 0)
