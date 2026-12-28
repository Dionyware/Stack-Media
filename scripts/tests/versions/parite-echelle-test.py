#!/usr/bin/env python3
"""vague1-20261226 (lot qualite-moteur) : PARITÉ des échelles de la page (config/demandes/app/versions_lib.py, tier / rang_audio) et de la
station (scripts/qualite/qualite_lib.py, tier_fichier / rang_audio). La page ne peut pas importer qualite_lib (le conteneur ne voit que
config/demandes/app) : elle en garde une copie, que cet essai compare sur une grille complète. Pur, hors ligne, aucun fichier écrit.
usage : python3 -I parite-echelle-test.py [-v]     code de retour 0 si tout est vert."""
import itertools, sys

PILE = "/srv/media-stack"
sys.path.insert(0, PILE + "/config/demandes/app")
sys.path.insert(0, PILE + "/scripts/qualite")
import versions_lib as V   # noqa: E402
import qualite_lib as Q    # noqa: E402

Q.SECOURS_SANS_DTS_FORCE = False      # secours « barre sans DTS » endormi (valeur par défaut de la station)
VERBEUX = "-v" in sys.argv
OK, KO = [0], []


def verif(cond, libelle):
    if cond:
        OK[0] += 1
        if VERBEUX:
            print("  ok  " + libelle)
    else:
        KO.append(libelle)
        print("  KO  " + libelle)


# 1. la copie de tier_fichier est identique sur toute la grille (hauteur, nom de qualité, profil DV, HDR)
HAUTEURS = (0, 480, 576, 720, 1080, 1600, 2160)
QUALITES = ("", "Unknown", "DVD", "SDTV", "HDTV-720p", "HDTV-1080p", "HDTV-2160p", "WEBDL-720p", "WEBRip-720p", "Bluray-720p",
            "WEBDL-1080p", "WEBRip-1080p", "Bluray-1080p", "Remux-1080p", "WEBDL-2160p", "WEBRip-2160p", "Bluray-2160p", "Remux-2160p")
DVS = ("aucun", "", None, "7-FEL", "7-MEL", "7-?", "8", "5", "?", "autre:4", "dv?")
HDRS = ("SDR", "HDR10", "HLG", "?")
TF = getattr(V, "tier_fichier", None)
verif(TF is not None, "versions_lib porte la copie de tier_fichier")
TF = TF or (lambda *x: None)
ecarts = [(h, q, d, r, TF(h, q, d, r), Q.tier_fichier(h, q, d, r))
          for h, q, d, r in itertools.product(HAUTEURS, QUALITES, DVS, HDRS) if TF(h, q, d, r) != Q.tier_fichier(h, q, d, r)]
verif(not ecarts, "tier_fichier page = station sur %d cas%s" % (len(HAUTEURS) * len(QUALITES) * len(DVS) * len(HDRS), "" if not ecarts else " : %r" % ecarts[:5]))

# 2. tier(analyse) = tier_fichier de la station pour la même version (source, résolution, DV effectif, HDR)
NOMS_Q = {"remux": "Remux", "bluray": "Bluray", "web": "WEBDL", "webrip": "WEBRip", "hdtv": "HDTV"}
for src, res, dv, hdr10 in itertools.product(NOMS_Q, (720, 1080, 2160), ("aucun", "7-FEL", "7-MEL", "7-?", "8", "5"), (False, True)):
    a = {"res": res, "source": src, "dv_eff": dv, "hdr10": hdr10, "hlg": False}
    att = Q.tier_fichier(res, "%s-%dp" % (NOMS_Q[src], res), dv, "HDR10" if hdr10 else "SDR")
    verif(V.tier(a) == att, "tier %s %dp DV %s HDR %s = %s (station)%s" % (src, res, dv, hdr10, att, "" if V.tier(a) == att else " : page %s" % V.tier(a)))
# 3. cas de l'audit (écarts constatés avant la correction), sur de vrais noms de release
for nom, att in (("Film.2020.2160p.UHD.BluRay.REMUX.DV.P5.HDR.TrueHD.Atmos.7.1-X", 72.0),
                 ("Fury.2014.UHD.BluRay.2160p.TrueHD.Atmos.7.1.DV.HEVC.REMUX-FraMeSToR", 92.0),
                 ("Film.2020.2160p.BluRay.DV.P8.HDR10.DTS-HD.MA.5.1.x265-X", 61.0),
                 ("Film.2020.2160p.BluRay.HDR10.DTS-HD.MA.5.1.x265-X", 49.0),
                 ("Film.2020.2160p.WEB-DL.DV.DDP5.1.Atmos.H.265-X", 56.5),
                 ("Film.2020.2160p.UHD.BluRay.REMUX.DV.FEL.HDR10.TrueHD.Atmos.7.1.HEVC-X", 100.0),
                 ("Film.2020.1080p.BluRay.REMUX.AVC.DTS-HD.MA.5.1-X", 40.0)):
    verif(V.analyser(nom)["tier"] == att, "analyse « %s » : rang %s%s" % (nom[:50], att, "" if V.analyser(nom)["tier"] == att else " : %s" % V.analyser(nom)["tier"]))
verif(V.tier({"res": 2160, "source": "remux", "dv_eff": "5", "hdr10": True}) > V.tier({"res": 2160, "source": "remux", "dv_eff": "aucun", "hdr10": True}),
      "remux P5 devant remux HDR10 (comme la station)")
verif(V.tier({"res": 1080, "source": "light"}) == 29.5 and V.tier({"res": 1080, "source": "light"}) < V.tier({"res": 1080, "source": "bluray"}),
      "version allégée : un demi-palier sous l'encode Blu-ray (comme un fichier allégé possédé)")

# 4. son : chaque libellé de la page a le rang de la station (sauf « DTS-HD » sans MA : la page y range aussi le HRA, avec perte)
for lib in ("TrueHD Atmos", "DTS:X", "TrueHD", "DTS-HD MA", "PCM", "FLAC", "DD+ Atmos", "DD+", "Dolby Digital", "DTS", "AAC", "Opus", "Vorbis", ""):
    verif(V.rang_audio(lib) == Q.rang_audio([lib]), "rang du son « %s » : page %s = station %s" % (lib, V.rang_audio(lib), Q.rang_audio([lib])))
verif(V.rang_audio("DTS-HD") == 1 and V.audio_txt("Film.DTS-HD.HRA.7.1") == "DTS-HD", "« DTS-HD » (HRA possible) : pas compté sans perte (écart voulu)")
verif(V.rang_audio(V.audio_txt("Film.2020.1080p.BluRay.LPCM.2.0-X")) == 3 and V.rang_audio(V.audio_txt("Film.2020.1080p.BluRay.FLAC.2.0-X")) == 3,
      "PCM / FLAC lus dans le nom : sans perte (3)")

print("parite-echelle : %d vérifications, %d échec(s)" % (OK[0] + len(KO), len(KO)))
sys.exit(1 if KO else 0)
