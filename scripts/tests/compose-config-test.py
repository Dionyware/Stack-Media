#!/usr/bin/env python3
"""compose-config-test.py (audits-20261227, I7.5) : vérification HORS RÉSEAU de la composition Docker (compose.yaml), sans démarrer de conteneur.

Copie compose.yaml dans un dossier temporaire avec des fichiers env FACTICES (secrets/*.env vides, .env de valeurs inventées), puis
`docker compose config` (lecture du fichier seule : aucun appel au démon, aucun conteneur créé, aucun secret réel lu). Contrôle :
  - le fichier se lit (config -q) et se rend en JSON ;
  - chaque service a mem_limit et restart ;
  - chaque service a un healthcheck ; ceux qui n'en ont pas sont dans ECARTS_SANTE (écart connu, dit en information) : un NOUVEAU service sans
    healthcheck est rouge ;
  - aucun port publié hors de LAN_IP et 127.0.0.1 (jamais 0.0.0.0 : pas d'exposition Tailscale/VPN) ;
  - images épinglées par empreinte (@sha256:) : écarts dits en information, JAMAIS rouges tant que les épinglages ne sont pas faits ; les images
    construites sur la station (media-*) ne s'épinglent pas.
Usage : python3 -I compose-config-test.py [compose.yaml]. Code 0 : vert ; 1 : au moins un échec."""
import json, os, re, shutil, subprocess, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
COMPOSE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "compose.yaml"))
LAN_IP = "192.0.2.38"          # adresse de documentation (RFC 5737) : jamais la vraie
# Services sans healthcheck dans compose.yaml au 27/12/2026 (écart connu ; image qui en fournit peut-être un, non vérifiable sans le démon)
ECARTS_SANTE = {"decypharr", "diun", "homepage", "recyclarr", "samba", "trailarr"}
OK, KO, INFO = [0], [], []


def verifier(nom, cond, detail=""):
    OK[0] += 1
    print(("  ok    " if cond else "  ÉCHEC ") + nom + ("" if cond or not detail else " : " + str(detail)[:400]), flush=True)
    if not cond:
        KO.append(nom)


def info(m):
    INFO.append(m)
    print("  info  " + m, flush=True)


T = tempfile.mkdtemp(prefix="compose-config-essai-")
try:
    texte = open(COMPOSE, encoding="utf-8").read()
    shutil.copy(COMPOSE, os.path.join(T, "compose.yaml"))
    os.makedirs(os.path.join(T, "secrets"))
    fichiers = sorted(set(re.findall(r"\./(secrets/[A-Za-z0-9_.-]+)", texte)))
    for f in fichiers:
        open(os.path.join(T, f), "w").close()           # vides : aucune valeur réelle
    with open(os.path.join(T, ".env"), "w") as f:
        f.write("PUID=1000\nPGID=1000\nTZ=Europe/Paris\nLAN_IP=%s\nLIBRARY_ROOT=%s/bibli\nDEBRID_MOUNT=%s/debrid\n" % (LAN_IP, T, T))
    verifier("fichiers secrets/ cités par compose.yaml : %d, tous remplacés par des fichiers vides" % len(fichiers), len(fichiers) > 0, fichiers)
    docker = shutil.which("docker")
    verifier("docker présent (compose config ne joint pas le démon)", bool(docker))
    if not docker:
        raise SystemExit
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": T, "DOCKER_CONFIG": os.path.join(T, ".docker"), "LANG": "C.UTF-8"}
    base = [docker, "compose", "--project-directory", T, "-f", os.path.join(T, "compose.yaml")]
    r = subprocess.run(base + ["config", "-q"], capture_output=True, text=True, env=env, cwd=T, timeout=120)
    verifier("docker compose config -q : fichier valide", r.returncode == 0, (r.stderr or r.stdout)[-400:])
    r = subprocess.run(base + ["config", "--format", "json"], capture_output=True, text=True, env=env, cwd=T, timeout=120)
    try:
        cfg = json.loads(r.stdout)
    except ValueError:
        cfg = {}
    services = cfg.get("services") or {}
    verifier("rendu JSON lisible, services présents", r.returncode == 0 and len(services) > 0, (r.stderr or "")[-300:])
    sans_mem = sorted(n for n, s in services.items() if not (s.get("mem_limit") or ((s.get("deploy") or {}).get("resources") or {}).get("limits", {}).get("memory")))
    verifier("chaque service a une limite de mémoire (mem_limit)", not sans_mem, sans_mem)
    sans_restart = sorted(n for n, s in services.items() if not s.get("restart"))
    verifier("chaque service a une règle restart", not sans_restart, sans_restart)
    sans_sante = {n for n, s in services.items() if not s.get("healthcheck") or (s.get("healthcheck") or {}).get("disable")}
    nouveaux = sorted(sans_sante - ECARTS_SANTE)
    verifier("aucun NOUVEAU service sans healthcheck (hors écarts connus)", not nouveaux, nouveaux)
    if sans_sante & ECARTS_SANTE:
        info("services sans healthcheck (écart connu) : " + ", ".join(sorted(sans_sante & ECARTS_SANTE)))
    resolus = sorted(ECARTS_SANTE - sans_sante - (ECARTS_SANTE - set(services)))
    if resolus:
        info("écarts résolus (healthcheck ajouté) : %s : les retirer de ECARTS_SANTE" % ", ".join(resolus))
    hc = sum(1 for s in services.values() if s.get("healthcheck") and not s["healthcheck"].get("disable"))
    info("%d services, %d avec healthcheck" % (len(services), hc))
    exposes = sorted("%s:%s" % (n, p.get("published")) for n, s in services.items() for p in s.get("ports") or []
                     if (p.get("host_ip") or "0.0.0.0") not in (LAN_IP, "127.0.0.1"))
    verifier("aucun port publié hors de LAN_IP et 127.0.0.1 (jamais 0.0.0.0)", not exposes, exposes)
    non_epingles = sorted("%s (%s)" % (n, s.get("image")) for n, s in services.items()
                          if s.get("image") and "@sha256:" not in s["image"] and not s["image"].startswith("media-"))
    if non_epingles:
        info("images non épinglées par empreinte (écart, pas rouge) : " + ", ".join(non_epingles))
    locales = sorted(n for n, s in services.items() if (s.get("image") or "").startswith("media-"))
    if locales:
        info("images construites sur la station (non épinglables) : " + ", ".join(locales))
except SystemExit:
    pass
except Exception as e:      # noqa
    verifier("essai de la composition", False, "%s: %s" % (type(e).__name__, e))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("=> %d vérifications, %d échec(s) ; %d information(s)" % (OK[0], len(KO), len(INFO)))
sys.exit(1 if KO else 0)
