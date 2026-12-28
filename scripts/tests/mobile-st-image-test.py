#!/usr/bin/env python3
"""Essais HORS LIGNE (home-cinema-st-20261226, lot L, point 3) : « Regarder ici » (media-mobile-flux) ne doit plus perdre EN SILENCE les
sous-titres français quand ils n'existent qu'en image (PGS des Blu-ray, VobSub des DVD) : le téléphone ne sait afficher que du texte (WebVTT).
Pas d'OCR ni d'incrustation (CPU limité à 4 cœurs, vidéo copiée) : un message honnête, exposé dans la réponse de l'API.
Fausses sondes ffprobe (dictionnaires), dossier temporaire ; aucun ffmpeg, aucun conteneur, aucun réseau.
Lancer : python3 -I scripts/tests/mobile-st-image-test.py   (code 0 = tout vert)"""
import os, sys, tempfile, types

ICI = os.path.dirname(os.path.abspath(__file__))
PILE = os.path.abspath(os.path.join(ICI, "..", ".."))
T = tempfile.mkdtemp(prefix="mobile-st-image-")
os.environ["MOBILE_TOKEN"] = "t" * 40
sys.path.insert(0, os.path.join(PILE, "scripts", "mobile"))
import mobile_lib as ml   # noqa: E402

ok = ko = 0


def verifier(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("  ok  " if c else "  KO  ") + nom + ("" if c else "   %s" % (detail,)), flush=True)


def a(lang, codec="eac3", ch=6, i=1):
    return {"index": i, "codec_type": "audio", "codec_name": codec, "channels": ch, "tags": {"language": lang}}


def s(lang, codec, i, titre="", force=False):
    return {"index": i, "codec_type": "subtitle", "codec_name": codec, "tags": {"language": lang, "title": titre},
            "disposition": {"forced": int(force)}}


V = {"index": 0, "codec_type": "video", "codec_name": "hevc", "pix_fmt": "yuv420p10le"}
MSG = "sous-titres français seulement en image : pas affichables sur le téléphone"

print("== choix des pistes")
p = ml.choisir_pistes([V, a("eng"), s("fre", "hdmv_pgs_subtitle", 2), s("eng", "subrip", 3)], "English")
verifier("VO anglaise, FR seulement en PGS : repli EN signalé", p["sous_titre"] and p["sous_titre"]["index"] == 3 and p.get("st_fr_image") is True, p)
verifier("message clair dans la réponse et dans l'explication", MSG in (p.get("message_sous_titres") or "").lower() and MSG in p["explication"], p)

p = ml.choisir_pistes([V, a("eng"), s("fre", "hdmv_pgs_subtitle", 2)], "English")
verifier("FR seulement en PGS, aucun texte : pas de sous-titres, mais signalé", p["sous_titre"] is None and p.get("st_fr_image") is True
         and MSG in (p.get("message_sous_titres") or "").lower(), p)

p = ml.choisir_pistes([V, a("eng"), s("fre", "dvd_subtitle", 2), s("eng", "subrip", 3)], "English")
verifier("VobSub (DVD) traité comme une image", p.get("st_fr_image") is True, p)

p = ml.choisir_pistes([V, a("eng"), s("fre", "hdmv_pgs_subtitle", 2), s("fre", "subrip", 3)], "English")
verifier("FR en texte présent : choisi, rien à signaler", p["sous_titre"]["index"] == 3 and not p.get("st_fr_image") and not p.get("message_sous_titres"), p)

d = os.path.join(T, "Film (2020)")
os.makedirs(d)
open(os.path.join(d, "Film (2020).fr.srt"), "w").write("1\n00:00:01,000 --> 00:00:02,000\nBonjour\n")
p = ml.choisir_pistes([V, a("eng"), s("fre", "hdmv_pgs_subtitle", 2)], "English", d, "Film (2020).mkv")
verifier("FR en PGS + .fr.srt de Bazarr à côté : le .srt est servi, rien à signaler", p["sous_titre_externe"] and not p.get("st_fr_image"), p)

p = ml.choisir_pistes([V, a("fre"), s("fre", "hdmv_pgs_subtitle", 2)], "French")
verifier("film français écouté en français : pas de sous-titres voulus, rien à signaler", p["sous_titre"] is None and not p.get("st_fr_image"), p)

p = ml.choisir_pistes([V, a("eng"), s("fre", "hdmv_pgs_subtitle", 2, "Forced", True), s("eng", "subrip", 3)], "English")
verifier("PGS français FORCÉS seulement (pas des sous-titres complets) : pas signalés", not p.get("st_fr_image"), p)

p = ml.choisir_pistes([V, a("eng"), s("eng", "subrip", 3)], "English")
verifier("aucun sous-titre français du tout : rien à signaler (pas de fausse promesse)", not p.get("st_fr_image") and "message_sous_titres" in p, p)

print("== réponse de media-mobile-flux (/sonde, /demarrer)")
import mobile_flux as mf   # noqa: E402
flux = [V, a("eng"), s("fre", "hdmv_pgs_subtitle", 2), s("eng", "subrip", 3)]
an = {"video": V, "pistes": ml.choisir_pistes(flux, "English"), "lisible": True, "raison": "", "note": "", "duree": 5400.0, "debit": 2e7, "hdr": True, "dv": None}
r = mf.resume(an)
verifier("resume() : drapeau st_fr_image et message", r.get("st_fr_image") is True and MSG in (r.get("message_sous_titres") or "").lower(), r)
an["pistes"] = ml.choisir_pistes([V, a("eng"), s("fre", "subrip", 3)], "English")
r = mf.resume(an)
verifier("resume() : cas normal sans drapeau", r.get("st_fr_image") is False and r.get("message_sous_titres") == "", r)

print("== API de la page (media-demandes, mobile.py)")
sys.modules.setdefault("serveur", types.ModuleType("serveur"))
sys.modules.setdefault("options", types.ModuleType("options"))
sys.path.insert(0, os.path.join(PILE, "config", "demandes", "app"))
import mobile   # noqa: E402
ici = mobile.vue_ici({"lisible": True, "choix": "VO (English) + sous-titres EN", "st_fr_image": True, "message_sous_titres": MSG.capitalize() + "."})
verifier("« ici » transmet le drapeau et le message à la page", ici.get("st_fr_image") is True and MSG in ici.get("message_sous_titres", "").lower(), ici)
verifier("« ici » : champs d'avant inchangés", ici["etat"] == "ok" and ici["choix"].startswith("VO") and "sous_titres" in ici and "video" in ici, ici)
verifier("« ici » en attente de sonde : inchangé", mobile.vue_ici(None) == {"etat": "verification"})
verifier("ancienne sonde sans le champ (cache 6 h) : pas de drapeau", mobile.vue_ici({"lisible": True}).get("st_fr_image") is False)

print("mobile-st-image : %d vérifications, %d échec(s)" % (ok + ko, ko))
sys.exit(1 if ko else 0)
