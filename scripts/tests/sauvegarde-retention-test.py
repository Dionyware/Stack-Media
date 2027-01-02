#!/usr/bin/env python3
"""sauvegarde-retention-20270102 : essai hors ligne du tri de rétention de scripts/sauvegarde-github.sh (aucune requête, données inventées).

Constat des 31/12/2026 et 01/01/2027 : GitHub donne à toutes les Releases le même created_at (date du commit visé par l'étiquette) ; trié sur
lui, la Release publiée à l'instant pouvait être la première supprimée. Vérifie, avec le filtre jq lu dans le script : la Release du jour est
gardée, les plus anciennes partent, un brouillon et une étiquette hors « sauv- » ne sont jamais touchés."""
import json, os, re, subprocess, sys
PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
src = open(os.path.join(PILE, "scripts", "sauvegarde-github.sh"), encoding="utf-8").read()
m = re.search(r"jq -r --argjson g \"\$GARDER\" '([^']+)'", src)
ok = ko = 0


def v(nom, cond, info=""):
    global ok, ko
    if cond:
        ok += 1; print("ok   ", nom)
    else:
        ko += 1; print("ÉCHEC", nom, info)


v("filtre jq de rétention trouvé dans le script", m is not None)
if m:
    meme = "2026-01-01T00:00:00Z"
    rel = [{"id": i, "tag_name": "sauv-202601%02d-050000" % i, "draft": False, "created_at": meme,
            "published_at": "2026-01-%02dT04:00:00Z" % i} for i in range(1, 9)]          # 8 Releases, la n° 8 vient d'être publiée
    import random
    random.Random(4).shuffle(rel)                                                            # ordre de l'API quelconque
    rel += [{"id": 90, "tag_name": "sauv-brouillon", "draft": True, "created_at": meme, "published_at": None},
            {"id": 91, "tag_name": "v1.0.0", "draft": False, "created_at": meme, "published_at": "2025-01-01T00:00:00Z"}]

    def vieilles(garder, donnees):
        r = subprocess.run(["jq", "-r", "--argjson", "g", str(garder), m.group(1)], input=json.dumps(donnees), capture_output=True, text=True)
        return [l.split("\t")[1] for l in r.stdout.split("\n") if l], r.returncode
    out, code = vieilles(7, rel)
    v("jq répond (code 0)", code == 0, code)
    v("garder 7 sur 8 : seule la plus ancienne part", out == ["sauv-20260101-050000"], out)
    v("la Release du jour n'est jamais supprimée", "sauv-20260108-050000" not in out, out)
    v("brouillon et étiquette hors « sauv- » jamais visés", not any(t in out for t in ("sauv-brouillon", "v1.0.0")), out)
    out, _ = vieilles(3, rel)
    v("garder 3 : les 5 plus anciennes partent, dans l'ordre", sorted(out) == ["sauv-202601%02d-050000" % i for i in range(1, 6)], out)
    sans = [dict(x, published_at=None) for x in rel if not x["draft"] and x["tag_name"].startswith("sauv-")]
    out, _ = vieilles(7, sans)
    v("sans published_at : départage par le nom (daté), la plus récente reste", out == ["sauv-20260101-050000"], out)
print("sauvegarde-retention : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
