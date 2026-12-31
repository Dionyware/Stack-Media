#!/usr/bin/env python3
"""st-qualite-20261228 : signalement des mots inexistants ou restés en anglais. Hors ligne, aucun service. Exemples courts."""
import importlib.util, os, sys, tempfile
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
import st_controle_langue as C   # noqa: E402
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
ko = 0


def verif(nom, ok):
    global ko
    ko += not ok
    print(("ok    " if ok else "ÉCHEC ") + nom)


if C.dicos() is None:
    print("dictionnaire absent sur cette machine : essai sauté"); sys.exit(0)
F = lambda d, s=None: C.distincts(C.fautes([d], [s] if s else None))
verif("mot inexistant", F("Peut-il vraiment affrontier les autres ?") == ["affrontier"])
verif("va-y", F("Va-y si tu as le temps.") == ["va-y"])
verif("anglais resté", F("C'est à drown ou à swim.", "It's sink or swim.") == ["drown", "swim"])
verif("français correct : rien", F("Qu'est-ce qu'il y a ? Aujourd'hui, dis-le-moi, s'il te plaît.\nA-t-il l'air d'être là ?") == [])
verif("bégaiement, interjections", F("B-Bonjour… Euh, ouais, nooon ! Hmm.") == [])
verif("noms propres", F("Je vais voir Kakashi.\nKakashi est là.", "I'll see Kakashi.") == [])
verif("terme repris de la source", F("C'est un jutsu interdit.", "It's a forbidden jutsu.") == [])
verif("balises et chansons ignorées", F("<i>Bonjour</i> {\\an8}") == [] and F("♪ I love you ♪") == [])
verif("seuil : peu de mots, pas signalé", C.a_relire(["affrontier"] + ["Bonjour."] * 9)[0] is False)
verif("seuil : signalé", C.a_relire(["affrontier", "villageurs", "drown", "commer"] + ["Bonjour."] * 100)[0] is True)
verif("seuil : même nombre dans un long film, pas signalé", C.a_relire(["affrontier", "villageurs", "drown", "commer"] + ["Bonjour."] * 900)[0] is False)
st.SIMULATION[0] = True
with tempfile.NamedTemporaryFile("w", suffix=".fr.srt", encoding="utf-8") as h:
    h.write("".join("%d\n00:00:%02d,000 --> 00:00:%02d,500\n%s\n\n" % (i, i, i, t) for i, t in enumerate(["affrontier", "villageurs", "drown", "commer", "Oui."], 1)))
    h.flush()
    avant = open(h.name, encoding="utf-8").read()
    verif("bilan : signale, ne touche pas au fichier", st.signaler_langue({"fichier": h.name})[0] is True and open(h.name, encoding="utf-8").read() == avant)
verif("fichier absent : pas d'erreur", st.signaler_langue({"fichier": "/nexiste/pas"}) == (False, []))
# bilan complet, tout simulé : la traduction reste « réussie » et la notification ajoute une ligne
import contextlib, io, time   # noqa: E402
with tempfile.NamedTemporaryFile("w", suffix=".fr.srt", encoding="utf-8") as h:
    # st-rapide-20261229 : réplique de marque, comme toute traduction notée dans l'état (sans elle, le bilan interroge Bazarr)
    h.write("0\n00:00:00,000 --> 00:00:00,500\n# Subtitles translated with Lingarr #\n\n")
    h.write("".join("%d\n00:00:%02d,000 --> 00:00:%02d,500\n%s\n\n" % (i, i, i, t) for i, t in enumerate(["affrontier", "villageurs", "drown", "commer", "Oui."], 1)))
    h.flush()
    f = {"cle": "e1", "titre": "Série 1x1", "fichier": h.name, "quand": time.time(), "type": "episode", "id": 1}
    st.charger = lambda: {"tentatives": {}, "faits": [f]}
    st.verifier_fait = lambda x: ([], True)
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        st.bilan(False)
    t = b.getvalue()
    verif("bilan : toujours réussie, 0 retirée", "1 réussi, 0 retiré" in t and f["controle"] == "ok" and os.path.exists(h.name))
    verif("bilan : ligne « à relire » avec les mots", "à relire" in t and "Série 1x1 (drown, affrontier" in t)
C._DICOS[:] = [None]
verif("dictionnaire absent : rien, pas d'erreur", C.a_relire(["affrontier"] * 9) == (False, None))
print("Résultat : %d en échec" % ko)
sys.exit(1 if ko else 0)
