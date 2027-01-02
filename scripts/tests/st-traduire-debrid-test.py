#!/usr/bin/env python3
"""st-traduire-debrid-20261230 : st-traduire-nuit.py ne prend JAMAIS une piste intégrée d'un fichier AllDebrid (Bazarr lirait le
fichier entier par le réseau : ~40 Go pour un Remux 2160p, nuit du 30/12 à 01:31), ni pour traduire ni pour le contrôle du bilan.
Hors ligne : liens fabriqués dans un dossier temporaire, ffprobe / ffmpeg remplacés par des faux qui notent chaque appel."""
import importlib.util, os, shutil, sys, tempfile

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="st-debrid-")
for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER", "ST_TRADUIRE_JUSQUA"):
    os.environ.pop(_v, None)
os.environ["ST_TRADUIRE_ETAT"] = TMP + "/etat"
os.environ["ST_TRADUIRE_EXCLURE_DEBRID"] = "1"   # debrid-sans-bride-20261231 : l'exclusion n'est plus active que sur demande
os.environ["ST_TRADUIRE_CALAGE"] = TMP + "/calage-absent.json"
os.makedirs(os.environ["ST_TRADUIRE_ETAT"])
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)

ECHECS = []
def verif(nom, ok, detail=""):
    print(("ok    " if ok else "ÉCHEC ") + nom + ("" if ok else "  " + repr(detail)))
    if not ok:
        ECHECS.append(nom)

# --- fichiers fabriqués : vidéo locale, lien vers /mnt/debrid (cible absente, comme sur la station), lien en deux sauts
lib = os.path.join(TMP, "library", "Film (2020)")
os.makedirs(lib)
local = os.path.join(lib, "Film (2020) local.mkv")
open(local, "wb").close()
lien = os.path.join(lib, "Film (2020) debrid.mkv")
os.symlink("/mnt/debrid/alldebrid/__all__/Film.2020.2160p/Film.2020.mkv", lien)
relais = os.path.join(lib, "Film (2020) relais.mkv")
os.symlink(lien, relais)
lien_srv = os.path.join(lib, "Film (2020) srv.mkv")
os.symlink("/srv/media/debrid/alldebrid/__all__/x.mkv", lien_srv)

verif("sur_debrid : vidéo locale -> non", st.sur_debrid(local) is False)
verif("sur_debrid : lien vers /mnt/debrid (cible absente sur la station) -> oui", st.sur_debrid(lien) is True)
verif("sur_debrid : lien vers un lien vers /mnt/debrid -> oui", st.sur_debrid(relais) is True)
verif("sur_debrid : lien vers /srv/media/debrid -> oui", st.sur_debrid(lien_srv) is True)
verif("sur_debrid : chemin du conteneur /mnt/debrid/… -> oui", st.sur_debrid("/mnt/debrid/alldebrid/x.mkv") is True)
verif("sur_debrid : nom proche (/mnt/debrid-autre) -> non", st.sur_debrid("/mnt/debrid-autre/x.mkv") is False)

# --- source_anglaise : piste intégrée texte
APPELS = []
st.codecs_integres = lambda c: (APPELS.append(c), {2: "subrip"})[1]
subs = [{"code2": "en", "forced": False, "embedded_track_id": 2, "id": 77, "path": None}]
r = st.source_anglaise(subs, local)
verif("source_anglaise : piste intégrée d'une vidéo locale -> prise", r is not None and r[0] == {"subtitles_id": "77"}, r)
APPELS.clear()
verif("source_anglaise : piste intégrée d'un fichier AllDebrid -> refusée", st.source_anglaise(subs, lien) is None)
verif("source_anglaise : AllDebrid -> pas même un ffprobe", APPELS == [], APPELS)
verif("source_anglaise : AllDebrid par deux liens -> refusée", st.source_anglaise(subs, relais) is None)

# un .srt externe anglais reste permis à côté d'un fichier AllDebrid (aucune lecture de la vidéo)
srt = os.path.join(lib, "Film (2020) debrid.en.srt")
with open(srt, "w", encoding="utf-8") as f:
    f.write("1\n00:00:01,000 --> 00:00:02,000\nHello.\n\n")
st.externe_convient = lambda *a, **k: True
r = st.source_anglaise([{"code2": "en", "forced": False, "path": srt}], lien)
verif("source_anglaise : .srt externe d'un fichier AllDebrid -> pris", r is not None and r[0] == {"path": srt}, r)

# --- lire_source (contrôle du bilan) : jamais de ffmpeg sur un fichier AllDebrid
LANCES = []
class Faux:
    returncode, stdout = 0, "1\n00:00:01,000 --> 00:00:02,000\nHello.\n\n"
st.subprocess.run = lambda cmd, **k: (LANCES.append(cmd), Faux())[1]
verif("lire_source : piste intégrée locale -> relue par ffmpeg",
      st.lire_source({"source": "intégré piste 2 (subrip)", "video": local}) is not None and len(LANCES) == 1, LANCES)
LANCES.clear()
verif("lire_source : piste intégrée AllDebrid -> rien (non comparée)",
      st.lire_source({"source": "intégré piste 2 (subrip)", "video": lien}) is None)
verif("lire_source : AllDebrid -> aucun ffmpeg lancé", LANCES == [], LANCES)

# debrid-sans-bride-20261231 : par défaut (sans ST_TRADUIRE_EXCLURE_DEBRID=1) l'exclusion est inactive : AllDebrid traité comme le local
_v = os.environ.pop("ST_TRADUIRE_EXCLURE_DEBRID")
sp2 = importlib.util.spec_from_file_location("st2", os.path.join(ICI, "st-traduire-nuit.py"))
st2 = importlib.util.module_from_spec(sp2); sp2.loader.exec_module(st2)
os.environ["ST_TRADUIRE_EXCLURE_DEBRID"] = _v
verif("par défaut : exclusion AllDebrid inactive (31/12, volume indifférent)", st2.EXCLURE_DEBRID is False and st.EXCLURE_DEBRID is True,
      (st2.EXCLURE_DEBRID, st.EXCLURE_DEBRID))
st.EXCLURE_DEBRID = False; LANCES.clear()
verif("exclusion inactive : piste intégrée AllDebrid relue comme une locale",
      st.lire_source({"source": "intégré piste 2 (subrip)", "video": lien}) is not None and len(LANCES) == 1, LANCES)
st.EXCLURE_DEBRID = True

shutil.rmtree(TMP, ignore_errors=True)
print("st-traduire-debrid : %d échec(s)" % len(ECHECS) if ECHECS else "st-traduire-debrid : tout est vert")
sys.exit(1 if ECHECS else 0)
