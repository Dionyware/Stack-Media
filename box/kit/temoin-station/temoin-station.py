#!/usr/bin/env python3
"""temoin-station.py : la box surveille la station (28/12/2026, choix de jmorin : « ok la box comme témoin »). Tout reste dans la maison.
Toutes les 5 min : GET /health de la page, puis port Samba si elle ne répond pas. Trois échecs de suite = panne, annoncée UNE fois à l'écran :
  - station muette (ni page, ni Samba) : « La station ne répond plus depuis 15 min »
  - Samba répond mais pas la page      : « La page ne répond plus depuis 15 min (la station est allumée) »
Au retour : « La station répond de nouveau », seulement si la panne avait été annoncée.
Pas de faux signal : réseau de la box coupé (box qui ne joint plus sa passerelle) = contrôle non compté.
Jamais pendant une lecture (pause comprise) ni TV éteinte : l'annonce attend, puis dit la durée réelle. Station revenue entre-temps : rien.
Maintenance : fichier PAUSE (heure de fin, secondes Unix), posé par scripts/temoin-station-box.sh --pause MINUTES : aucun contrôle jusque-là.
N'écrit rien sur la carte de la box, sauf une ligne de journal par panne et par retour. N'envoie rien à la station que ce GET.
usage : temoin-station.py          service
        temoin-station.py --etat   un contrôle, affiché ; aucune notification"""
import base64, json, os, socket, subprocess, sys, time, urllib.request
import xml.etree.ElementTree as ET

STATION = os.environ.get("TS_STATION", "10.0.0.10")
PAGE, SAMBA = int(os.environ.get("TS_PAGE", "8480")), int(os.environ.get("TS_SAMBA", "445"))
PAS, ATTENTE, ECHECS = 300, 30, 3
PAUSE = os.environ.get("TS_PAUSE", "/storage/.config/temoin-station.pause")
JOURNAL = os.environ.get("TS_JOURNAL", "/storage/.kodi/temp/temoin-station.log")
HPD = "/sys/class/amhdmitx/amhdmitx0/hpd_state"
GUI = "/storage/.kodi/userdata/guisettings.xml"
TITRE = "Station"


def log(t):
    try:
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(time.strftime("%F %T ") + t + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- contrôles
def page_ok():
    try:
        with urllib.request.urlopen("http://%s:%d/health" % (STATION, PAGE), timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def samba_ok():
    try:
        socket.create_connection((STATION, SAMBA), timeout=5).close()
        return True
    except OSError:
        return False


def reseau_ok():
    """La box joint-elle sa passerelle ? Pas de route par défaut ou pas de réponse = réseau de la box en cause, pas la station."""
    try:
        r = subprocess.run(["ip", "route", "show", "default"], capture_output=True, text=True, timeout=5).stdout.split()
        return subprocess.run(["ping", "-c", "2", "-W", "3", r[r.index("via") + 1]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15).returncode == 0
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return False


def controler():
    """-> 'ok', 'page' (station allumée, page muette), 'muette', ou 'inconnu' (réseau de la box)."""
    if page_ok():
        return "ok"
    if samba_ok():
        return "page"
    return "muette" if reseau_ok() else "inconnu"


def en_pause(t):
    try:
        with open(PAUSE, encoding="ascii") as f:
            fin = float(f.read().strip())
    except (OSError, ValueError):
        return False
    return t < fin < t + 86400                     # plus de 24 h = fichier aberrant : ignoré, on ne perd jamais le témoin par erreur


# ---------------------------------------------------------------- décision [pure]
class Suivi:
    def __init__(self):
        self.echecs, self.debut, self.quoi, self.annonce, self.attente = 0, None, "", "", ""

    def noter(self, r, t):
        """r : résultat de controler() ; t : horloge monotone. Met à jour l'annonce en attente ('', 'panne' ou 'retour')."""
        if r == "inconnu":
            return
        if r == "ok":
            self.attente = "retour" if self.annonce else ""
            self.echecs, self.debut, self.quoi = 0, None, ""
            return
        if self.attente == "retour":               # retombée avant que le retour ait été vu : la panne déjà annoncée continue
            self.attente = ""
        self.echecs += 1
        self.debut = t if self.debut is None else self.debut
        self.quoi = r
        if self.echecs >= ECHECS and not self.annonce:
            self.attente = "panne"

    def texte(self, t):
        if self.attente == "retour":
            return "La station répond de nouveau"
        m = max(ECHECS * PAS // 60, int((t - (self.debut if self.debut is not None else t)) // 60))
        d = "%d min" % m if m < 120 else "%d h" % (m // 60)
        return "La page ne répond plus depuis %s (la station est allumée)" % d if self.quoi == "page" else "La station ne répond plus depuis %s" % d

    def montree(self):
        self.annonce, self.attente = (self.quoi if self.attente == "panne" else ""), ""

    def raz(self):
        """Maintenance : on repart de zéro, sans annoncer un retour."""
        self.__init__()


# ---------------------------------------------------------------- Kodi
def rpc(methode, params=None):
    """« result » de Kodi, ou None (muet, erreur). Identifiants lus dans les réglages de Kodi, jamais affichés."""
    try:
        r = ET.parse(GUI).getroot()

        def v(i):
            e = r.find(".//setting[@id='%s']" % i)
            return (e.text or "") if e is not None else ""
        h = {"Content-Type": "application/json"}
        if v("services.webserverauthentication") != "false":
            h["Authorization"] = "Basic " + base64.b64encode(("%s:%s" % (v("services.webserverusername") or "kodi", v("services.webserverpassword"))).encode()).decode()
        b = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
        q = urllib.request.Request("http://127.0.0.1:%s/jsonrpc" % (v("services.webserverport") or "8080"), b, h)
        with urllib.request.urlopen(q, timeout=6) as f:
            return json.load(f)["result"]
    except Exception:
        return None


def ecran_libre():
    """TV allumée, Kodi répond et rien ne joue."""
    try:
        with open(HPD) as f:
            if f.read().strip() != "1":
                return False
    except OSError:
        return False
    return rpc("Player.GetActivePlayers") == []


def afficher(texte, panne):
    return rpc("GUI.ShowNotification", {"title": TITRE, "message": texte, "image": "warning" if panne else "info", "displaytime": 15000}) == "OK"


# ---------------------------------------------------------------- service
def tour(s, prochain, t, mur, dormir=PAS):
    """Un passage. -> heure (monotone) du prochain contrôle."""
    if en_pause(mur):
        s.raz()
        return t + dormir
    if t >= prochain:
        avant = s.echecs
        s.noter(controler(), t)
        if s.echecs == ECHECS and avant < ECHECS:
            log("panne : %s" % s.quoi)
        if avant >= ECHECS and s.echecs == 0:
            log("retour")
        prochain = t + dormir
    if s.attente and ecran_libre():
        panne = s.attente == "panne"
        if afficher(s.texte(t), panne):
            s.montree()
    return prochain


def main():
    if sys.argv[1:] == ["--etat"]:
        print("contrôle : %s ; pause : %s ; écran libre : %s" % (controler(), "oui" if en_pause(time.time()) else "non", "oui" if ecran_libre() else "non"))
        return 0
    if sys.argv[1:]:
        print(__doc__)
        return 2
    s, prochain = Suivi(), time.monotonic() + 60       # au démarrage, laisser le réseau s'établir
    while True:
        try:
            prochain = tour(s, prochain, time.monotonic(), time.time())
        except Exception as e:
            log("erreur : %s" % type(e).__name__)
        time.sleep(ATTENTE if s.attente else max(5, min(PAS, prochain - time.monotonic())))


if __name__ == "__main__":
    sys.exit(main())
