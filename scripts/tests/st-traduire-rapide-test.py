#!/usr/bin/env python3
"""st-rapide-20261229 : le contrôle du matin ne juge plus un sous-titre qui n'est plus la traduction, ni un écart d'une milliseconde.

HORS LIGNE : faux Bazarr (objet en mémoire), disque, journal et état dans un dossier temporaire, ntfy remplacé. Aucune traduction
réelle, rien n'est lu ni écrit dans la bibliothèque. Titres inventés.
Vérifie :
  A. traduction REMPLACÉE entre la nuit et le matin (Bazarr a posé à sa place un sous-titre français d'un fournisseur : le fichier ne
     porte plus la réplique de marque et n'a pas le même nombre de répliques que l'anglais) : gardée, jamais supprimée, ni « bonne » ni
     « ratée », aucun nouvel essai demandé, dite dans la notification ; la simulation dit la même chose sans rien écrire ;
  B. horodatages : un écart d'arrondi (1 ms sur toutes les répliques, piste .ass relue par ffmpeg) n'est pas un défaut ; un vrai
     décalage (0,5 s) le reste ;
  C. témoins inchangés : une traduction marquée dont le nombre de répliques diffère est toujours ratée et supprimée par Bazarr ; une
     traduction marquée fidèle est toujours bonne ;
  D. la marque ne décide pas seule (l'historique de Bazarr, lu seulement, dit d'où vient le contenu) : sans marque mais dernier contenu
     « traduit » = notre traduction, contrôlée, supprimée si ratée ; sans marque et historique illisible = gardée dans le doute et dite
     « à vérifier » ; le contrôle de langue passe sur tout fichier gardé et un fichier resté en anglais est signalé, jamais retiré.
Lancer : python3 -I scripts/tests/st-traduire-rapide-test.py   (code 0 = tout vert)"""
import contextlib, importlib.util, io, json, os, shutil, sys, tempfile, time

for _v in ("NOTIFS_POLITIQUE", "NTFY_ESSAI", "NTFY_SIMULER"):
    os.environ.pop(_v, None)
TMP = tempfile.mkdtemp(prefix="st-rapide-")
os.environ["ST_TRADUIRE_ETAT"] = TMP + "/etat"
os.environ["ST_TRADUIRE_CALAGE"] = TMP + "/calage-absent.json"
ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
sp = importlib.util.spec_from_file_location("st", os.path.join(ICI, "st-traduire-nuit.py"))
st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
ok = ko = 0


def verif(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("ok    " if c else "ÉCHEC ") + nom + ("" if c else "   %s" % (str(detail)[:500],)), flush=True)


def muet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as s, contextlib.redirect_stderr(io.StringIO()):
        r = f(*a, **k)
    return r, s.getvalue()


DISQUE = TMP + "/trident/Séries/Série Fictive/Season 01"
os.makedirs(DISQUE)
st.HOTE_VERS_CONTENEUR = ((TMP + "/trident/Séries", "/data/trident/series"),)
NTFY, SUPPRIMES = [], []
st.lc.ntfy = lambda titre, msg, **k: NTFY.append((titre, msg)) or True
LANGUE = []
st.signaler_langue = lambda f: LANGUE.append(f["cle"]) or (False, [])
HISTORIQUE = {}     # nom du fichier .fr.srt -> événements de l'historique du faux Bazarr (le plus récent d'abord) ; absent = historique en panne
FR = {"name": "French", "code2": "fr", "code3": "fra", "forced": False, "hi": False}


def evenement(action, chemin, langue=None, fournisseur=None):
    return {"action": action, "language": langue or FR, "provider": fournisseur, "subtitles_path": "/data/trident/series" + chemin[len(TMP + "/trident/Séries"):]}


st.cle_bazarr = lambda: "cle-d-essai"


class FauxBazarr:
    def get(self, chemin, params=None):
        if chemin.endswith("/history"):
            if COURANT[0] not in HISTORIQUE:
                raise OSError("historique en panne")
            return {"data": HISTORIQUE[COURANT[0]], "total": 3000}
        return {"data": [{"sonarrSeriesId": 1}]}

    def delete(self, chemin, champs):
        hote = TMP + "/trident/Séries" + champs["path"][len("/data/trident/series"):]
        SUPPRIMES.append(os.path.basename(hote))
        os.unlink(hote)
        return 204


st.Bazarr = FauxBazarr
COURANT = [None]    # fichier dont le bilan demande l'origine (tous les faits de l'essai portent le même id)
_origine = st.origine_bazarr


def origine_suivie(bz, f):
    COURANT[0] = os.path.basename(f["fichier"])
    return _origine(bz, f)


st.origine_bazarr = origine_suivie
ANGLAIS = ["Where are you going tonight?", "I don't know what you want from me.", "We have to get out of here right now.",
           "That's not what I was thinking about.", "Thank you for coming here with me.", "Let's go, they are waiting for us."]
FRANCAIS = ["Où vas-tu ce soir ?", "Je ne sais pas ce que tu veux de moi.", "Il faut sortir d'ici tout de suite.",
            "Ce n'est pas à ça que je pensais.", "Merci d'être venu ici avec moi.", "Allons-y, ils nous attendent."]


def h(ms):
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def srt(lignes, marque=False, decalage=0, pas=4000):
    blocs = ["1\n00:00:00,000 --> 00:00:03,000\n# Subtitles translated with Lingarr # "] if marque else []
    for i, t in enumerate(lignes):
        blocs.append("%d\n%s --> %s\n%s" % (len(blocs) + 1, h(5000 + i * pas + decalage), h(7500 + i * pas + decalage), t))
    return "\n\n".join(blocs) + "\n"


def poser(nom, source, traduction):
    base = "%s/Série Fictive - %s" % (DISQUE, nom)
    with open(base + ".en.srt", "w", encoding="utf-8") as f:
        f.write(source)
    with open(base + ".fr.srt", "w", encoding="utf-8") as f:
        f.write(traduction)
    return {"cle": "e" + nom, "titre": "Série Fictive " + nom, "fichier": base + ".fr.srt", "quand": int(time.time()) - 3600, "type": "episode",
            "id": 1, "duree_s": 60, "video": "/data/trident/series/Série Fictive/Season 01/Série Fictive - %s.mkv" % nom,
            "source": "externe", "source_hote": base + ".en.srt"}


def etat_avec(faits):
    os.makedirs(os.path.dirname(st.ETAT), exist_ok=True)
    e = {"tentatives": {f["cle"]: {"essais": 1, "resultat": "traduit"} for f in faits}, "faits": faits}
    st.sauver(e)


def fait(cle):
    return next(f for f in st.charger()["faits"] if f["cle"] == cle)


# ------------------------------------------------------------------------------------------------ A. traduction remplacée par un autre sous-titre
# Le fournisseur découpe autrement : 8 répliques françaises pour 6 anglaises, et pas de réplique de marque.
AUTRE = srt(FRANCAIS + ["Tu viens ?", "J'arrive."], pas=3100)
f_a = poser("1x01", srt(ANGLAIS), AUTRE)
# historique tel que Bazarr l'écrit : mise à niveau depuis un fournisseur (3) et synchronisation (5) APRÈS la traduction (6)
HISTORIQUE[os.path.basename(f_a["fichier"])] = [evenement(5, f_a["fichier"]), evenement(3, f_a["fichier"], fournisseur="fournisseur-fictif"),
                                                evenement(6, f_a["fichier"])]
etat_avec([f_a])
avant = open(TMP + "/etat/etat.json", encoding="utf-8").read()
_, sortie = muet(st.bilan, False)
verif("A1 simulation : la traduction remplacée n'est pas annoncée comme retirée", "Retirée" not in sortie and "emplacée" in sortie, sortie)
verif("A2 simulation : état inchangé, rien supprimé", open(TMP + "/etat/etat.json", encoding="utf-8").read() == avant and os.path.exists(f_a["fichier"]))
muet(st.bilan, True)
verif("A3 le sous-titre du fournisseur est gardé (Bazarr n'a rien supprimé)", os.path.exists(f_a["fichier"]) and not SUPPRIMES, SUPPRIMES)
verif("A4 son contenu est intact", os.path.exists(f_a["fichier"]) and open(f_a["fichier"], encoding="utf-8").read() == AUTRE)
verif("A5 ni bonne ni ratée : contrôle « remplace »", fait("e1x01").get("controle") == "remplace", fait("e1x01"))
verif("A6 aucun nouvel essai demandé", not st.charger()["tentatives"]["e1x01"].get("relancer"), st.charger()["tentatives"])
verif("A7 le rythme ne compte aucune ratée", "ratée" not in st.rythme(st.charger(), time.time())[1], st.rythme(st.charger(), time.time()))
verif("A8 la notification le dit, sans « Retirée »", len(NTFY) == 1 and "emplacée" in NTFY[0][1] and "Retirée" not in NTFY[0][1]
      and "0 retiré" in NTFY[0][0], NTFY)
journal = open(TMP + "/etat/journal.log", encoding="utf-8").read()
verif("A9 le journal dit pourquoi", "plus la marque" in journal and "RATÉE" not in journal, journal)
del NTFY[:]
muet(st.bilan, True)
verif("A10 le bilan suivant ne la reprend pas", not NTFY and os.path.exists(f_a["fichier"]), NTFY)

# ------------------------------------------------------------------------------------------------ B. tolérance des horodatages
src = st.lire_srt(srt(ANGLAIS))
verif("B1 écart de 1 ms sur toutes les répliques : aucun défaut", st.controle_qualite(src, st.lire_srt(srt(FRANCAIS, marque=True, decalage=-1))) == [],
      st.controle_qualite(src, st.lire_srt(srt(FRANCAIS, marque=True, decalage=-1))))
d = st.controle_qualite(src, st.lire_srt(srt(FRANCAIS, marque=True, decalage=500)))
verif("B2 décalage de 0,5 s : toujours un défaut", any("horodatages" in x for x in d), d)
f_b = poser("1x02", srt(ANGLAIS), srt(FRANCAIS, marque=True, decalage=-1))
etat_avec([f_b])
del NTFY[:], SUPPRIMES[:]
muet(st.bilan, True)
verif("B3 bilan : la traduction décalée de 1 ms est bonne et gardée", fait("e1x02").get("controle") == "ok" and os.path.exists(f_b["fichier"]) and not SUPPRIMES,
      fait("e1x02"))

# ------------------------------------------------------------------------------------------------ C. témoins : ce qui était jugé l'est toujours
f_c1 = poser("1x03", srt(ANGLAIS), srt(FRANCAIS[:4], marque=True))          # marquée, 4 répliques au lieu de 6 : ratée
f_c2 = poser("1x04", srt(ANGLAIS), srt(FRANCAIS, marque=True))              # marquée, fidèle : bonne
etat_avec([f_c1, f_c2])
del NTFY[:], SUPPRIMES[:]
muet(st.bilan, True)
verif("C1 traduction marquée au mauvais nombre de répliques : ratée, supprimée par Bazarr, nouvel essai",
      fait("e1x03").get("controle") == "rate" and SUPPRIMES == [os.path.basename(f_c1["fichier"])] and st.charger()["tentatives"]["e1x03"].get("relancer") is True,
      (fait("e1x03"), SUPPRIMES))
verif("C2 traduction marquée fidèle : bonne", fait("e1x04").get("controle") == "ok" and os.path.exists(f_c2["fichier"]), fait("e1x04"))
verif("C3 notification : 2 traduits, 1 réussi, 1 retiré", NTFY and "2 traduits, 1 réussi, 1 retiré" in NTFY[0][0], NTFY)

# ------------------------------------------------------------------------------------------------ D. la marque ne décide pas seule
f_d1 = poser("1x05", srt(ANGLAIS), srt(FRANCAIS[:4]))                         # SANS marque, 4 répliques au lieu de 6, dernier contenu = traduction
f_d2 = poser("1x06", srt(ANGLAIS), srt(FRANCAIS))                             # SANS marque, fidèle, dernier contenu = traduction
f_d3 = poser("1x07", srt(ANGLAIS), srt(FRANCAIS[:4]))                         # SANS marque, historique en panne : doute
f_d4 = poser("1x08", srt(ANGLAIS), srt(ANGLAIS + ANGLAIS, pas=3100))          # SANS marque, fournisseur, mais le fichier est en anglais
f_d5 = poser("1x09", srt(ANGLAIS), srt(FRANCAIS[:4]))                         # SANS marque ; le seul fournisseur de l'historique concerne les « forcés »
FORCE = dict(FR, forced=True)
HISTORIQUE[os.path.basename(f_d1["fichier"])] = [evenement(5, f_d1["fichier"]), evenement(6, f_d1["fichier"]), evenement(1, f_d1["fichier"], fournisseur="ancien")]
HISTORIQUE[os.path.basename(f_d2["fichier"])] = [evenement(6, f_d2["fichier"])]
HISTORIQUE[os.path.basename(f_d4["fichier"])] = [evenement(1, f_d4["fichier"], fournisseur="fournisseur-fictif"), evenement(6, f_d4["fichier"])]
HISTORIQUE[os.path.basename(f_d5["fichier"])] = [evenement(1, f_d5["fichier"], langue=FORCE, fournisseur="fournisseur-fictif"),
                                                 evenement(1, f_d5["fichier"][:-7] + ".fr.hi.srt", fournisseur="fournisseur-fictif"), evenement(6, f_d5["fichier"])]
etat_avec([f_d1, f_d2, f_d3, f_d4, f_d5])
del NTFY[:], SUPPRIMES[:], LANGUE[:]
_, sortie = muet(st.bilan, False)
verif("D0 simulation : même verdict, rien supprimé, état inchangé", not SUPPRIMES and "Retirée : Série Fictive 1x05" in sortie and "à vérifier" in sortie
      and all(f.get("controle") is None for f in st.charger()["faits"]), sortie)
del LANGUE[:]
muet(st.bilan, True)
verif("D1 sans marque, Bazarr dit « traduit », mauvais nombre de répliques : ratée, supprimée, nouvel essai (plus gardée pour toujours)",
      fait("e1x05").get("controle") == "rate" and os.path.basename(f_d1["fichier"]) in SUPPRIMES and st.charger()["tentatives"]["e1x05"].get("relancer") is True,
      (fait("e1x05"), SUPPRIMES))
verif("D2 sans marque, Bazarr dit « traduit », fidèle : bonne", fait("e1x06").get("controle") == "ok" and os.path.exists(f_d2["fichier"]), fait("e1x06"))
verif("D3 sans marque, historique illisible : gardée dans le doute, jamais supprimée",
      fait("e1x07").get("controle") == "remplace" and fait("e1x07").get("origine") == "inconnue" and os.path.exists(f_d3["fichier"])
      and not st.charger()["tentatives"]["e1x07"].get("relancer"), fait("e1x07"))
verif("D4 la notification dit « à vérifier » pour le doute", NTFY and "origine non confirmée" in NTFY[0][1] and "Série Fictive 1x07" in NTFY[0][1], NTFY)
verif("D5 fichier d'un fournisseur resté en anglais : gardé, signalé « pas en français »",
      fait("e1x08").get("controle") == "remplace" and fait("e1x08").get("origine") == "fournisseur" and os.path.exists(f_d4["fichier"])
      and NTFY and "pas en français" in NTFY[0][1] and "Série Fictive 1x08 (12 répliques en anglais)" in NTFY[0][1], (fait("e1x08"), NTFY))
verif("D6 le contrôle de langue passe sur les fichiers gardés sans marque", {"e1x07", "e1x08"} <= set(LANGUE), LANGUE)
verif("D7 événements « forcé » ou d'un autre fichier ignorés : c'est toujours notre traduction, ratée, supprimée",
      fait("e1x09").get("controle") == "rate" and os.path.basename(f_d5["fichier"]) in SUPPRIMES, (fait("e1x09"), SUPPRIMES))
verif("D8 seules les deux ratées sont supprimées", sorted(SUPPRIMES) == sorted(os.path.basename(x["fichier"]) for x in (f_d1, f_d5)), SUPPRIMES)

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d vérification(s) verte(s), %d rouge(s)" % (ok, ko))
sys.exit(1 if ko else 0)
