#!/usr/bin/env python3
"""Essais du témoin de la station (box). Aucun accès à la box ni à la vraie station : faux serveurs locaux, faux Kodi, horloge simulée."""
import http.server, importlib.util, os, socket, tempfile, threading
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sp = importlib.util.spec_from_file_location("t", R + "/plan/am6b/kit/temoin-station/temoin-station.py"); T = importlib.util.module_from_spec(sp); sp.loader.exec_module(T)
n = 0
def ok(c, m):
    global n
    assert c, m
    n += 1
D = tempfile.mkdtemp(prefix="temoin-"); T.JOURNAL, T.PAUSE = D + "/j", D + "/p"


class Banc:
    """Déroule des contrôles toutes les 5 min, avec un faux écran."""
    def __init__(self): self.s, self.p, self.t, self.vus, self.libre, self.appels = T.Suivi(), 0, 0, [], True, 0
    def pas(self, r, minutes=5, mur=1000.0):
        def c(): self.appels += 1; return r
        T.controler, T.ecran_libre = c, lambda: self.libre
        T.afficher = lambda x, p: self.vus.append((x, p)) or True
        self.p = T.tour(self.s, self.p, self.t, mur); self.t += minutes * 60
        return self


b = Banc()
for r in ("ok", "muette", "muette"): b.pas(r)
ok(b.vus == [], "deux échecs : rien")
b.pas("muette"); ok(b.vus == [("La station ne répond plus depuis 15 min", True)], "troisième échec : %s" % b.vus)
for _ in range(20): b.pas("muette")
ok(len(b.vus) == 1, "une seule annonce par panne")
b.pas("ok"); ok(b.vus[1:] == [("La station répond de nouveau", False)], "retour"); b.pas("ok"); ok(len(b.vus) == 2, "un seul retour")
for _ in range(3): b.pas("muette")
ok(len(b.vus) == 3, "nouvelle panne, nouvelle annonce")
b = Banc()
for r in ("muette", "muette", "ok", "muette", "muette", "ok"): b.pas(r)
ok(b.vus == [], "échecs non consécutifs : rien, et pas de retour")
b = Banc()
for _ in range(10): b.pas("inconnu")
ok(b.vus == [], "réseau de la box coupé : rien")
for r in ("muette", "inconnu", "muette", "muette"): b.pas(r)
ok(len(b.vus) == 1, "un contrôle non compté n'efface pas les échecs")
b = Banc()
for _ in range(3): b.pas("page")
ok(b.vus[0][0].startswith("La page ne répond plus depuis 15 min"), "page seule")
b = Banc(); b.libre = False                                   # lecture en cours, ou TV éteinte
for _ in range(12): b.pas("muette")
ok(b.vus == [], "rien pendant une lecture"); b.libre = True; b.pas("muette"); ok(b.vus == [("La station ne répond plus depuis 60 min", True)], "après la lecture, durée réelle : %s" % b.vus)
b = Banc(); b.libre = False
for r in ("muette",) * 5 + ("ok",): b.pas(r)
b.libre = True; b.pas("ok"); ok(b.vus == [], "panne finie avant d'être vue : rien")
b = Banc()
for _ in range(3): b.pas("muette")
b.libre = False; b.pas("ok"); b.pas("muette"); b.libre = True; b.pas("muette"); ok(len(b.vus) == 1, "retombée avant l'annonce du retour")
b = Banc()
for _ in range(40): b.pas("muette", minutes=.5)
ok(b.appels == 4, "annonce relue toutes les 30 s, contrôle toutes les 5 min : %d" % b.appels)
b = Banc(); T_aff = []                                         # Kodi refuse la notification : elle n'est pas perdue
for _ in range(3): b.pas("muette")
s = T.Suivi(); s.noter("muette", 0); s.noter("muette", 300); s.noter("muette", 600); T.afficher = lambda x, p: False; T.tour(s, 9999, 700, 1000.0); ok(s.attente == "panne", "affichage raté : on réessaie")
# maintenance
open(T.PAUSE, "w").write("5000"); b = Banc()
for _ in range(6): b.pas("muette", mur=1000.0)
ok(b.vus == [] and b.appels == 0, "maintenance : aucun contrôle")
for _ in range(2): b.pas("muette", mur=6000.0)
ok(b.vus == [], "après la maintenance, on repart de zéro"); b.pas("muette", mur=6000.0); ok(len(b.vus) == 1, "puis le témoin reprend")
for x, m in (("999999999", "trop loin"), ("abc", "illisible"), ("", "vide"), ("nan", "nan")):
    open(T.PAUSE, "w").write(x); ok(not T.en_pause(1000.0), "pause aberrante : " + m)
ok(open(T.JOURNAL).read().count("panne") >= 3, "journal")
# vrais contrôles réseau sur des serveurs locaux
sp.loader.exec_module(T); T.STATION = "127.0.0.1"


class H(http.server.BaseHTTPRequestHandler):
    code = 200
    def do_GET(self): ok(self.path == "/health", "route"); self.send_response(H.code); self.end_headers()
    def log_message(self, *a): pass


w = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=w.serve_forever, daemon=True).start()
m = socket.create_server(("127.0.0.1", 0)); T.PAGE, T.SAMBA = w.server_port, m.getsockname()[1]
ok(T.controler() == "ok", "tout répond"); H.code = 503; ok(T.controler() == "page", "page en erreur, Samba là")
m.close(); T.reseau_ok = lambda: True; ok(T.controler() == "muette", "rien ne répond"); T.reseau_ok = lambda: False; ok(T.controler() == "inconnu", "réseau de la box")
w.shutdown(); T.GUI = D + "/absent"; ok(T.rpc("JSONRPC.Ping") is None and T.ecran_libre() is False, "Kodi muet : écran non libre")
print("temoin-station : %d contrôles, tout passe" % n)
