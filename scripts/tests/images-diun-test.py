#!/usr/bin/env python3
"""Essais HORS LIGNE du lot « compose-images-docs » (audits-20261227) : liste Diun dédoublonnée par image (services réunis dans metadata),
bases FROM des images locales suivies, images locales jamais listées ; base de media-trailers épinglée par empreinte (la même que dans
compose.yaml) ; healthcheck de Diun ; en-tête de compose.yaml juste sur Tailscale.
Aucun docker, aucun réseau, rien d'écrit hors d'un dossier temporaire."""
import importlib.util, json, os, pathlib, re, sys, tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = pathlib.Path(os.path.normpath(os.path.join(ICI, "..", "..")))
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("ok    " if cond else "ÉCHEC ") + nom + ("" if cond or not detail else "  [%s]" % str(detail)[:600]))
    OK, KO = OK + bool(cond), KO + (not cond)


spec = importlib.util.spec_from_file_location("diun_preparer", str(PILE / "scripts" / "diun-preparer.py"))
dp = importlib.util.module_from_spec(spec)
sys.argv = [sys.argv[0]]          # importé : aucune branche --simuler / --appliquer
spec.loader.exec_module(dp)

# 1. dédoublonnage par image, services réunis, images locales écartées
paires = [("python:3.13.11-alpine3.23", "demandes"), ("python:3.13.11-alpine3.23", "porte"), ("python:3.13.11-alpine3.23", "stream"),
          ("media-trailers:actuel", "trailers"), ("media-dovi:1", "mobile-flux"), ("crazymax/diun:4.34.0", "diun"),
          ("python:3.13.11-alpine3.23", "base de media-trailers:actuel et media-dovi:1"), ("sanstag", "x")]
y = dp.yml(paires)
noms = re.findall(r"^- name: (\S+)$", y, re.M)
verifier("diun : une seule entrée par image (python listée une fois)", noms == ["crazymax/diun:4.34.0", "python:3.13.11-alpine3.23"], noms)
verifier("diun : images locales (media-trailers, media-dovi) et sans étiquette jamais listées", "media-" not in "".join(noms) and "sanstag" not in y, y)
m = re.search(r"name: python:3\.13\.11-alpine3\.23\n(?:.*\n)*?    service: (\".*\")", y)
verifier("diun : services réunis dans metadata (chaîne entre guillemets)",
         m and json.loads(m.group(1)) == "demandes, porte, stream, base de media-trailers:actuel et media-dovi:1", m and m.group(1))
verifier("diun : motif d'étiquette inchangé", "    - '^\\d+\\.\\d+\\.\\d+-alpine\\d+\\.\\d+$'" in y, y)

# 2. bases FROM des Dockerfiles locaux (empreinte et « AS étape » retirées, base locale écartée)
with tempfile.TemporaryDirectory() as t:
    r = pathlib.Path(t)
    (r / "config/trailers/build").mkdir(parents=True)
    (r / "config/trailers/build/Dockerfile").write_text("# x\nFROM --platform=linux/amd64 python:3.13.11-alpine3.23@sha256:" + "a" * 64 +
                                                        " AS base\nFROM media-dovi:1\nRUN true\n", encoding="utf-8")
    b = dp.bases_from(r)
    verifier("diun : base FROM relevée sans empreinte ni étape, base locale écartée",
             b == [("python:3.13.11-alpine3.23", dp.DOCKERFILES_LOCAUX["config/trailers/build/Dockerfile"])], b)
    verifier("diun : Dockerfile absent -> aucune base (pas d'erreur)", dp.bases_from(r / "absent") == [])
b = dp.bases_from(PILE)
verifier("diun : la vraie base de media-trailers est suivie", [i for i, _ in b] == ["python:3.13.11-alpine3.23"], b)

# 3. empreinte de la base de media-trailers = celle de compose.yaml
compose = (PILE / "compose.yaml").read_text(encoding="utf-8")
dockerfile = (PILE / "config/trailers/build/Dockerfile").read_text(encoding="utf-8")
f = re.search(r"^FROM\s+(\S+)", dockerfile, re.M)
emp_compose = set(re.findall(r"image: python:3\.13\.11-alpine3\.23@(sha256:[0-9a-f]{64})", compose))
verifier("trailers : FROM épinglé par empreinte, identique à compose.yaml",
         f and "@sha256:" in f.group(1) and len(emp_compose) == 1 and f.group(1).endswith(next(iter(emp_compose))), (f and f.group(1), emp_compose))

# 4. compose.yaml : Diun a un healthcheck ; media-dovi:1 documentée ; en-tête Tailscale juste
bloc = compose[compose.index("\n  diun:\n"):]
bloc = bloc[:bloc.index("\nsecrets:")] if "\nsecrets:" in bloc else bloc
verifier("diun : healthcheck présent (processus, liste lisible)", "healthcheck:" in bloc and "pidof diun" in bloc and "/etc/diun/images.yml" in bloc, bloc[-600:])
i = compose.index("    image: media-dovi:1")
verifier("mobile-flux : origine et empreinte de media-dovi:1 notées", "media-trailers:actuel" in compose[i - 700:i] and "sha256:794632b7" in compose[i - 700:i])
entete = compose[:compose.index("\nname: media")]
verifier("compose : l'en-tête ne dit plus « pas d'exposition Tailscale » et parle de tailscale serve",
         "pas d'exposition Tailscale" not in entete and "tailscale serve" in entete, entete)

print("%d vérifications, %d en échec" % (OK + KO, KO))
sys.exit(1 if KO else 0)
