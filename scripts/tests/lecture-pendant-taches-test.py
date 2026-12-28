#!/usr/bin/env python3
"""Un film lancé PENDANT une tâche qui écrit dans Kodi l'arrête au prochain pas (fiabilite-20261228) : trailarr-kodi.py, kodi-nettoyage-cible.py et
le service usb-bibliotheque de la box. Faux Kodi en mémoire, faux secrets ; rien n'est envoyé. usage : python3 -I lecture-pendant-taches-test.py"""
import os, shutil, sys, tempfile, types
ICI = os.path.dirname(os.path.abspath(__file__)); PILE = os.path.abspath(ICI + "/../..")
sys.dont_write_bytecode = True
T = tempfile.mkdtemp(prefix="lecture-taches-"); os.makedirs(T + "/secrets"); os.environ["MEDIA_STACK_RACINE"] = T
open(T + "/secrets/media.env", "w").write("COREELEC_HOST=127.0.0.1\n"); open(T + "/secrets/apps.env", "w").write("KODI_WEB_USER=essai\nKODI_WEB_PASSWORD=essai\n")
sys.path.insert(0, PILE + "/scripts")
OK = KO = 0
def verif(nom, cond, detail=""):
    global OK, KO
    OK += bool(cond); KO += not cond
    print(("  ok  " if cond else "  ECHEC ") + nom + (" : " + str(detail)[:300] if detail and not cond else ""))


def charger(rel, *args):
    m = types.ModuleType("m_" + os.path.basename(rel)[:4]); m.__file__ = PILE + "/" + rel
    sys.argv = [rel, *args]
    exec(compile(open(m.__file__, encoding="utf-8").read().replace("/srv/media-stack", T), rel, "exec"), m.__dict__)
    return m


class Kodi:
    """Rend `reponses` ; un film démarre dès que `apres` écritures sont passées (None : jamais)."""
    def __init__(self, apres, **reponses): self.apres, self.reponses, self.ecrits = apres, reponses, []
    def __call__(self, methode, params=None, *a, **k):
        if methode == "Player.GetActivePlayers":
            return [{"playerid": 1}] if self.apres is not None and len(self.ecrits) >= self.apres else []
        nom = methode.split(".")[1]
        if nom.startswith(("Remove", "Set")) or nom == "Scan": self.ecrits.append(nom); return "OK"
        if nom == "GetInfoBooleans": return {b: False for b in params["booleans"]}
        return self.reponses.get(nom, {})


m = charger("scripts/trailarr-kodi.py", "--appliquer"); films = [({"title": "F%d" % i, "movieid": i}, "u") for i in range(4)]
m.rpc = k = Kodi(None); verif("trailarr-kodi : sans film, les 4 fiches sont écrites", m.ecrire(films) == 4, k.ecrits)
m.rpc = k = Kodi(2); verif("trailarr-kodi : film lancé après 2 fiches, arrêt là", m.ecrire(films) == 2 and len(k.ecrits) == 2, k.ecrits)

m = charger("scripts/kodi-nettoyage-cible.py", "--appliquer")
m.perimetre = lambda c: (m.PERIMETRES[0][2], "/x"); m.racine_saine = lambda n: True; m.existe = lambda p: False; m.remplace = lambda *a: True; m.log = lambda x: None
liste = {"GetMovies": {"movies": [{"movieid": i, "file": "f", "label": "F"} for i in range(3)]}}
m.rpc = k = Kodi(None, **liste); m.nettoyer(True, None); verif("nettoyage : sans film, 3 fiches retirées", k.ecrits == ["RemoveMovie"] * 3, k.ecrits)
m.rpc = k = Kodi(1, **liste); m.nettoyer(True, None); verif("nettoyage : film lancé après 1 retrait, arrêt là", k.ecrits == ["RemoveMovie"], k.ecrits)

m = charger("plan/am6b/kit/usb-bibliotheque/usb-bibliotheque.py"); m.log = lambda x: None; m.time = types.SimpleNamespace(time=lambda: 0, sleep=lambda s: None)
k = Kodi(None); m.scanner(types.SimpleNamespace(appel=k), ["/a/", "/b/"]); verif("disque USB : sans film, les 2 dossiers sont analysés", len(k.ecrits) == 2)
k = Kodi(1)
try: m.scanner(types.SimpleNamespace(appel=k), ["/a/", "/b/"]); leve = False
except RuntimeError: leve = True
verif("disque USB : film lancé pendant le premier dossier, le second attend (finir_scan rend une raison, le démon réessaie)", leve and len(k.ecrits) == 1, k.ecrits)
shutil.rmtree(T); print("%d vérifications, %d échec(s)" % (OK + KO, KO)); sys.exit(1 if KO else 0)
