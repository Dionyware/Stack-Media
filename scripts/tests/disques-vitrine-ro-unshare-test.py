#!/usr/bin/env python3
"""Essais RÉELS de la lecture seule de la vitrine (disques-evenements-20261230), sous unshare : espace de montage isolé, tmpfs,
jamais les vrais montages de la machine. Root nécessaire ; sinon l'essai le dit et rend 0 sans rien vérifier.

Le script se relance lui-même dans « unshare --mount --propagation private ». Dedans :
  - un tmpfs de base, un tmpfs « disque » (Films/, Séries/), une vitrine liée sur elle-même et rendue « rshared » (comme l'installeur),
    un dossier de relais rendu « rshared » lui aussi (comme /run sous systemd) ;
  - une copie esclave qui imite un conteneur monté en rslave : « unshare --mount --propagation slave sleep » (sous-espace) ;
  - les VRAIES fonctions de disques-evenements.py : monter(), lier(), mode_vu(), utilisateurs(), avec les vraies commandes mount,
    umount, findmnt et fuser.
Cas : point intermédiaire = ro des deux côtés (écriture refusée, lecture possible) ; témoin : « remount ro » direct laisse la copie
esclave en rw ; changement de mode dans les deux sens (umount puis nouvelle liaison) ; umount refusé par un fichier ouvert dans la
copie esclave (ancien mode gardé) ; échecs simulés au milieu (jamais de rw) ; fuser : personne, erreur, un utilisateur.
usage : python3 -I disques-vitrine-ro-unshare-test.py"""
import importlib.util, os, shutil, subprocess, sys, tempfile, time

ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True

if "--dedans" not in sys.argv:
    if os.geteuid() != 0 or not shutil.which("unshare"):
        print("disques-vitrine-ro-unshare : root et unshare nécessaires ; essai sauté (0 vérification)")
        sys.exit(0)
    # l'unité de nuit (RestrictNamespaces=net) refuse « unshare --mount » : même essai rejoué dans une unité transitoire, comme
    # trident-propagation-test.py : /tmp privé, sans réseau, bornée à 50 s ; ses tmpfs disparaissent avec elle
    if "--transitoire" not in sys.argv and shutil.which("systemd-run") and \
            subprocess.run(["unshare", "--mount", "true"], capture_output=True).returncode != 0:
        print("(unshare refusé ici : essai rejoué dans une unité transitoire)", flush=True)
        sys.exit(subprocess.run(["systemd-run", "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec",
                                 "--unit=essai-vitrine-ro-%d" % os.getpid(), "-p", "PrivateTmp=yes", "-p", "PrivateNetwork=yes",
                                 "-p", "ProtectHome=yes", "-p", "NoNewPrivileges=yes", "-p", "RuntimeMaxSec=50", "-E", "LANG=C.UTF-8",
                                 sys.executable, "-I", os.path.abspath(__file__), "--transitoire"]).returncode)
    base = tempfile.mkdtemp(prefix="vitrine-ro-unshare-")
    try:
        r = subprocess.run(["unshare", "--mount", "--propagation", "private", sys.executable, "-I", os.path.abspath(__file__), "--dedans", base])
    finally:
        try:
            os.rmdir(base)                  # le tmpfs est parti avec l'espace de montage : il ne reste que le dossier vide
        except OSError as e:
            print("dossier %s laissé (%s)" % (base, e))
    sys.exit(r.returncode)

B = sys.argv[sys.argv.index("--dedans") + 1]


def sh(*a, ok=True):
    r = subprocess.run(list(a), capture_output=True, text=True)
    if ok and r.returncode != 0:
        raise SystemExit("préparation impossible : %s : %s" % (" ".join(a), r.stderr.strip()))
    return r


sh("mount", "-t", "tmpfs", "base-essai", B)
DISQUE, V, RELAIS, ETAT = B + "/disque", B + "/vitrine", B + "/relais", B + "/etat"
for d in (DISQUE, V, RELAIS, ETAT):
    os.makedirs(d)
sh("mount", "-t", "tmpfs", "disque-essai", DISQUE)
for d in ("Films/Le Phare Oublie (2031)", "Séries/Les Iles Lointaines (2036)"):
    os.makedirs(DISQUE + "/" + d)
open(DISQUE + "/Films/Le Phare Oublie (2031)/film.mkv", "w").write("image\n")
open(DISQUE + "/Séries/Les Iles Lointaines (2036)/ep.mkv", "w").write("image\n")
sh("mount", "--bind", V, V); sh("mount", "--make-rshared", V)
# le relais imite /run de l'hôte, « shared » sous systemd : la technique doit tenir aussi dans ce cas
sh("mount", "--bind", RELAIS, RELAIS); sh("mount", "--make-rshared", RELAIS)
FV, SV = V + "/films/essai", V + "/series/essai"
os.makedirs(FV); os.makedirs(SV)

os.environ.update(MEDIA_STACK_RACINE=PILE, MEDIA_DISQUES=ETAT + "/disques.json", DISQUES_ETAT=ETAT, MEDIA_VITRINE=V, EVT_RELAIS=RELAIS)
spec = importlib.util.spec_from_file_location("evt", PILE + "/scripts/disques-evenements.py")
E = importlib.util.module_from_spec(spec); spec.loader.exec_module(E)
vrai_monter = E.monter

# la « copie esclave » d'un conteneur rslave : un sous-espace créé APRÈS la vitrine partagée
cont = subprocess.Popen(["unshare", "--mount", "--propagation", "slave", "sleep", "600"])
time.sleep(0.3)
CPID = cont.pid
for _ in range(50):                         # le pid de « sleep » (unshare l'exécute à sa place : même pid)
    if os.readlink("/proc/%d/ns/mnt" % CPID) != os.readlink("/proc/self/ns/mnt"):
        break
    time.sleep(0.1)

OK = KO = 0


def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:500] if detail and not cond else ""), flush=True)


def dans_conteneur(script):
    return subprocess.run(["nsenter", "-t", str(CPID), "-m", "sh", "-c", script], capture_output=True, text=True)


def ecrit_hote(point):
    try:
        with open(point + "/essai-ecriture", "w") as h:
            h.write("x")
        os.unlink(point + "/essai-ecriture")
        return True
    except OSError:
        return False


def ecrit_conteneur(point):
    return dans_conteneur("echo x > '%s/essai-ecriture' && rm -f '%s/essai-ecriture'" % (point, point)).returncode == 0


def atteint_disque(point):
    """Une écriture du conteneur dans le point arrive-t-elle sur le DISQUE ? (Point vide : elle irait dans le dossier sous-jacent, que
    l'installeur rend immuable sur la vraie machine ; ici un tmpfs de base, sans chattr.)"""
    dans_conteneur("echo x > '%s/essai-disque'" % point)
    arrive = os.path.exists(DISQUE + "/Films/essai-disque")
    for f in (DISQUE + "/Films/essai-disque", point + "/essai-disque"):
        try:
            os.unlink(f)
        except OSError:
            pass
    return arrive


def lit_conteneur(point):
    r = dans_conteneur("ls '%s'" % point)
    return r.returncode == 0 and r.stdout.strip() != ""


def mode_hote(point):
    m = (E.montages_actuels() or {}).get(point)
    return None if not m else ("ro" if "ro" in m["vfs"] else "rw")


def mode_cont(point, dossier):
    return E.mode_vu(CPID, point, "disque-essai", dossier)[0]


def relais_montes():
    return [t for t in (E.montages_actuels() or {}) if t and t.startswith(RELAIS + "/")]


def vider(point):
    while E.montages_actuels().get(point):
        if vrai_monter(["umount", point])[0] != 0:
            break


try:
    # ---------------------------------------------------------------------------------------------- 1. point intermédiaire
    print("1. liaison en lecture seule par un point intermédiaire (lier)")
    ok, texte = E.lier(DISQUE + "/Films", FV, True)
    verif("lier(ro) réussit, point intermédiaire retiré ensuite", ok and not relais_montes(), (texte, relais_montes()))
    verif("hôte : ro ; copie esclave (conteneur) : ro (mountinfo réel)", mode_hote(FV) == "ro" and mode_cont(FV, "Films") == "ro",
          (mode_hote(FV), mode_cont(FV, "Films")))
    verif("écriture refusée des deux côtés", not ecrit_hote(FV) and not ecrit_conteneur(FV))
    verif("lecture possible des deux côtés", os.listdir(FV) == ["Le Phare Oublie (2031)"] and lit_conteneur(FV))
    verif("le disque lui-même reste inscriptible hors vitrine (seule la liaison est en ro)", ecrit_hote(DISQUE + "/Films"))

    # ---------------------------------------------------------------------------------------------- 2. témoin : remontage direct
    print("2. témoin : « mount --bind » puis « remount,bind,ro » sur le point de vitrine")
    sh("mount", "--bind", DISQUE + "/Séries", SV); sh("mount", "-o", "remount,bind,ro", SV)
    verif("témoin : l'hôte voit ro, mais la copie esclave reste rw et ÉCRIT : c'est ce qu'il ne faut pas faire",
          mode_hote(SV) == "ro" and mode_cont(SV, "Séries") == "rw" and not ecrit_hote(SV) and ecrit_conteneur(SV),
          (mode_hote(SV), mode_cont(SV, "Séries")))
    vider(SV)
    sh("mount", "--bind", "-o", "ro", DISQUE + "/Séries", SV)
    verif("témoin : « mount --bind -o ro » d'un coup : hôte ro, copie esclave rw (même défaut, non retenu)",
          mode_hote(SV) == "ro" and mode_cont(SV, "Séries") == "rw" and ecrit_conteneur(SV), (mode_hote(SV), mode_cont(SV, "Séries")))
    vider(SV)

    # ---------------------------------------------------------------------------------------------- 3. changements de mode
    print("3. changement de mode : umount simple puis nouvelle liaison, jamais de remontage")
    code = vrai_monter(["umount", FV])[0]
    ok, texte = E.lier(DISQUE + "/Films", FV, False)
    verif("ro -> rw : hôte et copie esclave en rw, le conteneur peut écrire", code == 0 and ok and mode_hote(FV) == "rw"
          and mode_cont(FV, "Films") == "rw" and ecrit_conteneur(FV), (code, texte, mode_cont(FV, "Films")))
    code = vrai_monter(["umount", FV])[0]
    ok, texte = E.lier(DISQUE + "/Films", FV, True)
    verif("rw -> ro : hôte et copie esclave en ro, écriture refusée des deux côtés", code == 0 and ok and mode_hote(FV) == "ro"
          and mode_cont(FV, "Films") == "ro" and not ecrit_conteneur(FV) and not ecrit_hote(FV), (code, texte, mode_cont(FV, "Films")))
    verif("une seule liaison sur le point après les changements (pas d'empilement)",
          sum(1 for l in open("/proc/self/mountinfo") if l.split()[4] == FV) == 1)

    # ---------------------------------------------------------------------------------------------- 4. umount refusé
    print("4. umount refusé par un fichier ouvert dans le conteneur")
    vider(FV); E.lier(DISQUE + "/Films", FV, False)
    tenant = subprocess.Popen(["nsenter", "-t", str(CPID), "-m", "sh", "-c",
                               "exec 3< '%s/Le Phare Oublie (2031)/film.mkv'; exec sleep 600" % FV])
    time.sleep(0.5)
    code, _, err = vrai_monter(["umount", FV])
    verif("umount simple refusé (cible active), jamais -l ni -f : l'ancien mode (rw) reste des deux côtés",
          code != 0 and mode_hote(FV) == "rw" and mode_cont(FV, "Films") == "rw", (code, err))
    verif("dans ce cas la quarantaine n'est PAS étanche : le conteneur écrit encore (d'où « quarantaine incomplète »)", ecrit_conteneur(FV))
    tenant.kill(); tenant.wait(); time.sleep(0.3)
    code = vrai_monter(["umount", FV])[0]
    ok, _ = E.lier(DISQUE + "/Films", FV, True)
    verif("fichier fermé : umount accepté au passage suivant, liaison refaite en ro des deux côtés",
          code == 0 and ok and mode_hote(FV) == "ro" and mode_cont(FV, "Films") == "ro")
    # ancien mode ro gardé si l'umount d'un changement ro -> rw est refusé
    tenant = subprocess.Popen(["nsenter", "-t", str(CPID), "-m", "sh", "-c",
                               "exec 3< '%s/Le Phare Oublie (2031)/film.mkv'; exec sleep 600" % FV])
    time.sleep(0.5)
    code = vrai_monter(["umount", FV])[0]
    verif("ro -> rw avec umount refusé : la lecture seule reste des deux côtés", code != 0 and mode_hote(FV) == "ro"
          and mode_cont(FV, "Films") == "ro" and not ecrit_conteneur(FV))
    tenant.kill(); tenant.wait(); time.sleep(0.3)

    # ---------------------------------------------------------------------------------------------- 5. échecs au milieu
    print("5. échec simulé au milieu de lier(ro) : jamais de liaison rw")
    for nom, motif in (("bind source -> relais", lambda a: a[:2] == ["mount", "--bind"] and a[-1].startswith(RELAIS + "/")),
                       ("remount ro du relais", lambda a: "remount,bind,ro" in a),
                       ("bind relais -> vitrine", lambda a: a[:2] == ["mount", "--bind"] and a[-2].startswith(RELAIS + "/"))):
        vider(FV)
        E.monter = lambda a, motif=motif: (32, "", "panne simulée") if motif(a) else vrai_monter(a)
        ok, texte = E.lier(DISQUE + "/Films", FV, True)
        E.monter = vrai_monter
        verif("échec (%s) : refus dit, point de vitrine VIDE des deux côtés, relais retiré" % nom,
              not ok and texte and mode_hote(FV) is None and mode_cont(FV, "Films") is None and not relais_montes()
              and not atteint_disque(FV), (texte, mode_hote(FV), mode_cont(FV, "Films"), relais_montes()))
    vider(FV); E.lier(DISQUE + "/Films", FV, True)
    E.monter = lambda a: (32, "", "panne simulée") if a[0] == "umount" and a[-1] == FV else vrai_monter(a)
    code = E.monter(["umount", FV])[0]
    E.monter = vrai_monter
    verif("échec de l'umount d'un changement de mode : l'ancienne liaison ro reste (aucune liaison rw posée)",
          code != 0 and mode_hote(FV) == "ro" and mode_cont(FV, "Films") == "ro")
    # relais laissé monté par un passage interrompu : nettoyé avant la nouvelle pose
    vider(FV)
    r = E.relais_de(FV); os.makedirs(r, exist_ok=True); sh("mount", "--bind", DISQUE + "/Films", r)
    ok, texte = E.lier(DISQUE + "/Films", FV, True)
    verif("relais resté monté (passage interrompu) : retiré puis pose normale en ro", ok and not relais_montes()
          and mode_cont(FV, "Films") == "ro", (texte, relais_montes()))
    try:
        vrai_monter(["mount", "--bind", DISQUE, B + "/etat"]); hors = False
    except ValueError:
        hors = True
    verif("monter() refuse toujours une cible hors vitrine et hors relais", hors)

    # ---------------------------------------------------------------------------------------------- 6. fuser
    print("6. utilisateurs() avec le vrai fuser")
    verif("chemin absent : fuser rend 1 AVEC un message : erreur (None)", E.utilisateurs(B + "/nexiste-pas") is None)
    vider(FV); vider(SV)
    os.makedirs(B + "/libre"); sh("mount", "-t", "tmpfs", "libre-essai", B + "/libre")
    verif("système de fichiers que personne n'utilise : code 1 sans message : personne ([])", E.utilisateurs(B + "/libre") == [])
    open(B + "/libre/f", "w").write("x")
    t2 = subprocess.Popen(["sh", "-c", "exec 3< '%s/libre/f'; exec sleep 600" % B])
    time.sleep(0.3)
    u = E.utilisateurs(B + "/libre")
    verif("un processus tient un fichier : il est nommé", u is not None and any(p == t2.pid for p, _ in u), u)
    t2.kill(); t2.wait()
finally:
    E.monter = vrai_monter
    cont.kill(); cont.wait()

print("disques-vitrine-ro-unshare : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
