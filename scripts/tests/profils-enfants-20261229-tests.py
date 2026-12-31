#!/usr/bin/env python3
"""correctif/profils-enfants-20261229 : séparation des profils et protection du profil Enfants CÔTÉ SERVEUR (revue de code du 29/12, constats 1, 2, 3,
11, 12, 14, 18, 19). Essai HORS LIGNE : dossier temporaire, profils simulés (titulaire, second adulte, « enfants », second enfant), fausses règles,
aucune requête vers les services, aucun fichier de la station lu ni écrit.
Usage : python3 -I profils-enfants-20261229-tests.py [DOSSIER_APP]"""
import datetime, json, os, shutil, sys, tempfile, threading, time, types

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
D = tempfile.mkdtemp(prefix="profils-enfants-")
os.makedirs(D + "/fonctions/fiches")
os.environ.update(DEMANDES_ETAT=D + "/etat.db", FONCTIONS_DOSSIER=D + "/fonctions", REPERES_DATA=D, PISTES_AUDIO=D + "/pistes-audio.json",
                  NOTIF_CHOIX_ETAT=D + "/choix.json", GOUTS_ETAT=D + "/gouts.db", GOUTS_REGLAGES=D + "/gouts-reglages.json", DISPO_ETAT=D + "/dispo.db")
sys.path.insert(0, APP)
sys.dont_write_bytecode = True
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail != "" and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


class H:
    """Fausse requête : profil imposé (cookie ou identifiant Enfants) au choix, réponses gardées."""
    def __init__(self, path="/w/x", impose=None, corps=None, entetes=None):
        self.path, self.impose, self.corps, self.rep = path, impose, corps, []
        self.headers = dict({"Content-Type": "application/json", "X-Requested-With": "demandes"}, **(entetes or {}))
        self.client_address = ("127.0.0.1", 0)

    def profil_impose(self):
        return self.impose

    def exiger_web(self):
        return True

    def origine_ok(self):
        return True

    def corps_json(self, *a, **k):
        return self.corps

    def envoyer(self, code, corps, *a):
        self.rep.append((code, corps))

    def page(self, code, titre, texte, bouton=""):
        self.rep.append((code, titre))


def en(pid):
    """Pose le profil de données de la requête simulée (ce que fait foyer.debut_requete d'après X-Profil)."""
    foyer.COURANT.qui = pid


try:
    import foyer
    foyer.initialiser()
    foyer._CACHE["t"] = 0
    B = foyer.modifier({"action": "creer", "nom": "Adulte deux", "couleur": "prune", "enfant": False})[1]["profil"]["id"]
    foyer._CACHE["t"] = 0
    E2 = foyer.modifier({"action": "creer", "nom": "Petit deux", "couleur": "sauge", "enfant": True})[1]["profil"]["id"]
    foyer._CACHE["t"] = 0
    import portail, mediatheque, filtre_enfants

    # ------------------------------------------------------------ constat 1 : /w/mediatheque, exclusion manuelle et règle de la fiche
    print("1. Médiathèque du profil Enfants : liste d'exclusion manuelle et règle de la fiche")
    T = [{"cle": "film-1", "titre": "Bon film", "enfants": True}, {"cle": "film-550", "titre": "Exclu à la main", "enfants": True},
         {"cle": "film-3", "titre": "Refusé par sa fiche", "enfants": True}, {"cle": "serie-4", "titre": "Bonne série", "enfants": True},
         {"cle": "film-900", "titre": "Film adulte", "enfants": False}, {"cle": "film-77", "titre": "Le motif interdit", "enfants": True}]
    with open(D + "/fonctions/fiches/index.json", "w", encoding="utf-8") as f:
        json.dump({"titres": T}, f)
    with open(portail.EXCLUSIONS, "w", encoding="utf-8") as f:
        json.dump({"movie": [550], "motifs": ["motif interdit"]}, f)
    portail.ok_enfants = lambda g, t, *n: t != 3
    ids = lambda r: sorted(x["id"] for x in r["titres"])
    r = mediatheque.liste(True, "enfants")
    verifier("un titre de la liste d'exclusion manuelle (numéro) n'est plus dans la médiathèque des enfants", 550 not in ids(r), ids(r))
    verifier("un titre exclu par un morceau de titre non plus", 77 not in ids(r), ids(r))
    verifier("un titre marqué « enfants » que sa fiche refuse non plus", 3 not in ids(r), ids(r))
    verifier("les titres permis restent, le titre adulte reste absent", ids(r) == [1, 4], ids(r))
    verifier("les compteurs suivent la liste rendue", r["n"] == {"films": 1, "series": 1, "animes": 0}, r["n"])
    r = mediatheque.liste(False, "parent")
    verifier("profil adulte : médiathèque entière, inchangée", ids(r) == [1, 3, 4, 77, 550, 900], ids(r))
    h = H("/w/mediatheque", "enfants")
    mediatheque.route(h, "GET", "/w/mediatheque")
    verifier("route /w/mediatheque sous profil imposé : même liste filtrée", h.rep and h.rep[0][0] == 200 and ids(h.rep[0][1]) == [1, 4], h.rep)
    en(E2)
    h = H("/w/mediatheque")
    mediatheque.route(h, "GET", "/w/mediatheque")
    verifier("route /w/mediatheque pour un profil enfant du foyer (X-Profil) : même liste filtrée", ids(h.rep[0][1]) == [1, 4], h.rep)
    en(None)
    portail.ok_enfants = lambda g, t, *n: 1 / 0
    filtre_enfants._ENF.clear()
    verifier("règle en panne : dans le doute, rien n'est proposé aux enfants", ids(mediatheque.liste(True, "enfants")) == [], ids(mediatheque.liste(True, "enfants")))
    verifier("règle en panne : la médiathèque d'un adulte ne change pas", ids(mediatheque.liste(False, "parent")) == [1, 3, 4, 77, 550, 900])
    portail.ok_enfants = lambda g, t, *n: t != 3
    filtre_enfants._ENF.clear()

    # ------------------------------------------------------------ constat 2 : /w/vitrine, « Pour toi » du titulaire servi au second adulte
    print("2. Vitrine : un cache par profil de données")
    CALCULS = []

    def fausse_vitrine(p):
        CALCULS.append((p, foyer.qui()))
        return {"pour": foyer.qui() or p, "bientot": []}
    portail._vitrine = fausse_vitrine
    portail.CTX.update(log=lambda m: None, Erreur=OSError, dispo=types.SimpleNamespace(Erreur=OSError, lire=lambda *a: {"titre": "Titre"}, titres_arr=lambda g: []),
                       arr=lambda *a, **k: [])
    portail._MEMO["vitrine:parent"] = (time.time(), {"pour": "parent", "bientot": []})      # ce que pose le fil de fond toutes les 5 min
    portail._MEMO["vitrine:enfants"] = (time.time(), {"pour": "enfants", "bientot": []})
    en(B)
    verifier("second adulte : sa vitrine, pas celle du titulaire gardée par le fil de fond", portail.vitrine("parent")["pour"] == B, portail.vitrine("parent"))
    n = len(CALCULS)
    portail.vitrine("parent")
    verifier("second adulte : sa vitrine est gardée en mémoire (pas de recalcul à chaque appel)", len(CALCULS) == n)
    en(None)
    verifier("titulaire (sans X-Profil) : toujours la vitrine précalculée, sans recalcul", portail.vitrine("parent")["pour"] == "parent" and len(CALCULS) == n)
    en("parent")
    verifier("titulaire (X-Profil: parent) : idem", portail.vitrine("parent")["pour"] == "parent" and len(CALCULS) == n)
    en(None)
    verifier("profil « enfants » : toujours la vitrine Enfants précalculée", portail.vitrine("enfants")["pour"] == "enfants" and len(CALCULS) == n)
    en(E2)
    verifier("second enfant : sa vitrine à lui", portail.vitrine("enfants")["pour"] == E2, portail.vitrine("enfants"))
    en(None)

    # ------------------------------------------------------------ constat 3 : calendrier, « Ma liste » du bon profil
    print("3. Calendrier : la « Ma liste » du profil de données")
    demain = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
    sys.modules["sorties"] = types.SimpleNamespace(jalons=lambda g, t, c=False, p="parent": {"jalons": [{"date": demain, "quoi": "Sortie", "cle": "numerique"}], "bonne": {}})
    with open(portail.MA_LISTE, "w", encoding="utf-8") as f:
        json.dump({"parent": [{"type": "movie", "tmdb": 11}], B: [{"type": "movie", "tmdb": 22}], "enfants": [{"type": "movie", "tmdb": 33}], E2: [{"type": "movie", "tmdb": 44}]}, f)
    cal = lambda p: sorted(x["tmdb"] for j in portail._calendrier(p)["jours"] for x in j["items"] if x.get("liste"))
    en(B)
    verifier("second adulte : sa liste dans son calendrier, pas celle du titulaire", cal("parent") == [22], cal("parent"))
    en(None)
    verifier("titulaire : sa liste, inchangée", cal("parent") == [11], cal("parent"))
    verifier("profil « enfants » : sa liste, inchangée", cal("enfants") == [33], cal("enfants"))
    en(E2)
    verifier("second enfant : sa liste à lui", cal("enfants") == [44], cal("enfants"))
    en(None)
    del sys.modules["sorties"]

    # ------------------------------------------------------------ constat 18 : caches « Ma liste », « Reprendre », calendrier communs aux profils enfants
    print("18. Caches par profil : deux enfants ne partagent pas « Ma liste »")
    portail._MEMO.clear()
    vu = {}
    for pid in (None, E2, B, "parent", "enfants"):
        en(pid)
        filt = "parent" if pid in (None, B, "parent") else "enfants"
        for nom in ("ma-liste", "reprendre", "calendrier", "sagas"):
            vu[(nom, pid)] = portail.memo("%s:%s" % (nom, filt), 600, lambda: (nom, foyer.qui()))
    en(None)
    verifier("second enfant : son propre cache (Ma liste, Reprendre, calendrier, sagas), pas celui d'« enfants »",
             all(vu[(nom, E2)] == (nom, E2) and vu[(nom, "enfants")] == (nom, "enfants") for nom in ("ma-liste", "reprendre", "calendrier", "sagas")), vu)
    verifier("second adulte : son propre cache, comme avant", all(vu[(nom, B)] == (nom, B) for nom in ("ma-liste", "reprendre", "calendrier", "sagas")), vu)
    verifier("titulaire avec ou sans X-Profil : un seul cache, clé inchangée", vu[("ma-liste", "parent")] == ("ma-liste", None) and "ma-liste:parent" in portail._MEMO
             and "ma-liste:enfants" in portail._MEMO and not any(k.endswith(("@parent", "@enfants")) for k in portail._MEMO), sorted(portail._MEMO))
    en(E2)
    portail.liste_modifier("enfants", "movie", 55, True)
    en(None)
    verifier("une modification de « Ma liste » vide toujours toutes les variantes par profil", not any(k.startswith(("ma-liste:", "calendrier:")) for k in portail._MEMO), sorted(portail._MEMO))
    d = json.load(open(portail.MA_LISTE, encoding="utf-8"))
    verifier("la liste écrite est celle du second enfant", [x["tmdb"] for x in d[E2]] == [55, 44] and [x["tmdb"] for x in d["enfants"]] == [33], d)

    # ------------------------------------------------------------ constat 11 : POST /w/tv/profil depuis le profil Enfants
    print("11. Profil actif de la TV : le profil Enfants ne remet pas la box sur un adulte")
    foyer.tv_choisir("enfants", "essai")

    def tvp(chemin, cible, impose=None, qui=None):
        en(qui)
        h = H(chemin, impose, {"profil": cible})
        foyer.route(h, "POST", chemin)
        en(None)
        foyer._TVC["v"] = None
        return h.rep[0][0], foyer.tv_etat().get("profil")
    c, p = tvp("/w/tv/profil", "parent", "enfants")
    verifier("profil imposé Enfants -> adulte : refusé (403), la TV reste sur Enfants", c == 403 and p == "enfants", (c, p))
    c, p = tvp("/w/tv/profil", B, None, E2)
    verifier("profil enfant du foyer (X-Profil) -> adulte : refusé, la TV reste sur Enfants", c == 403 and p == "enfants", (c, p))
    c, p = tvp("/api/tv/profil", "parent", "enfants")
    verifier("même refus par /api/tv/profil sous profil imposé", c == 403 and p == "enfants", (c, p))
    c, p = tvp("/w/tv/profil", E2, "enfants")
    verifier("profil imposé Enfants -> un autre profil enfant : accepté", c == 200 and p == E2, (c, p))
    c, p = tvp("/w/tv/profil", "inconnu", "enfants")
    verifier("profil imposé Enfants -> profil inconnu : 404 comme avant", c == 404 and p == E2, (c, p))
    c, p = tvp("/w/tv/profil", "parent")
    verifier("adulte -> adulte : accepté, inchangé", c == 200 and p == "parent", (c, p))
    c, p = tvp("/w/tv/profil", "enfants", None, B)
    verifier("adulte -> Enfants : accepté, inchangé", c == 200 and p == "enfants", (c, p))
    c, p = tvp("/api/tv/profil", B)
    verifier("la box (sans profil imposé) -> adulte : accepté, inchangé", c == 200 and p == B, (c, p))

    # ------------------------------------------------------------ constat 12 : /w/tv/etat, titre en lecture sur la TV
    print("12. État de la TV : le titre en cours n'est pas rendu au profil Enfants")
    import tv
    ETAT = {"joignable": True, "profil_kodi": "Master user", "lecture": {"type": "video", "titre": "Film adulte en cours", "position": 12, "duree": 6000, "pause": False,
                                                                          "audio": [{"index": 0, "nom": "fre"}], "audio_actuel": 0, "soustitres": [], "st_actuel": None}}
    tv.etat = lambda: ETAT

    def tve(impose=None, qui=None, path="/w/tv/etat"):
        en(qui)
        h = H(path, impose)
        tv.route(h, "GET", "/w/tv/etat")
        en(None)
        return h.rep[0][1]
    r = tve("enfants")
    verifier("profil imposé Enfants : titre vidé", "Film adulte" not in json.dumps(r, ensure_ascii=False) and r["lecture"]["titre"] == "", r)
    verifier("le reste de l'état est gardé (lecture en cours, position, pause)", r["joignable"] and r["lecture"]["position"] == 12 and r["lecture"]["pause"] is False, r)
    r = tve(None, E2)
    verifier("profil enfant du foyer (X-Profil) : titre vidé", r["lecture"]["titre"] == "", r)
    r = tve(None, None, "/w/tv/etat?profil=enfants")
    verifier("?profil=enfants : titre vidé", r["lecture"]["titre"] == "", r)
    r = tve()
    verifier("adulte, après un enfant : titre entier (l'état gardé en mémoire n'est pas abîmé)", r["lecture"]["titre"] == "Film adulte en cours" and r is ETAT, r)
    r = tve(None, B)
    verifier("second adulte : titre entier", r["lecture"]["titre"] == "Film adulte en cours", r)
    ETAT2, tv.etat = {"joignable": True, "lecture": None}, lambda: ETAT2
    verifier("profil Enfants, rien en lecture : réponse inchangée", tve("enfants") == {"joignable": True, "lecture": None})

    # ------------------------------------------------------------ constat 14 : push, écritures simultanées
    print("14. Préférences des notifications : écritures simultanées")
    import push
    ERR, TOURS, CLES = [], 150, ("sortie", "episode", "date", "annonce")
    chemin_p = os.path.join(push.NOTIFS, "preferences", "parent.json")

    def regle(k):
        for i in range(TOURS):
            try:
                push.regler("parent", {"types": {k: False}, "sonner": {k: False}})
                with open(chemin_p, encoding="utf-8") as f:
                    json.load(f)
            except Exception as e:
                ERR.append(type(e).__name__)
    fils = [threading.Thread(target=regle, args=(k,)) for k in CLES]
    [f.start() for f in fils]
    [f.join() for f in fils]
    verifier("4 fils × %d réglages : aucune erreur, fichier toujours lisible" % TOURS, not ERR, {e: ERR.count(e) for e in set(ERR)})
    p = push.preferences("parent")
    verifier("aucun réglage perdu : les 4 types coupés par 4 appareils le sont tous", all(p["types"][k] is False for k in CLES), p["types"])
    verifier("aucun fichier temporaire laissé", os.listdir(os.path.dirname(chemin_p)) == ["parent.json"], os.listdir(os.path.dirname(chemin_p)))
    verifier("droits du fichier de préférences inchangés (644 au plus)", (os.stat(chemin_p).st_mode & 0o777) | 0o644 == 0o644, oct(os.stat(chemin_p).st_mode))
    ABO = lambda i: {"endpoint": "https://web.push.apple.com/abonnement-%d" % i, "keys": {"p256dh": "A" * 40, "auth": "B" * 22}}
    ERR.clear()

    def abonne(i):
        for _ in range(40):
            try:
                c, r = push.abonner("parent", False, ABO(i), "https://station.exemple.ts.net:8484")
                if c not in (200, 409):
                    ERR.append(c)
            except Exception as e:
                ERR.append(type(e).__name__)
    fils = [threading.Thread(target=abonne, args=(i,)) for i in range(push.MAX_APPAREILS + 4)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    verifier("abonnements simultanés : aucune erreur, jamais plus de %d appareils" % push.MAX_APPAREILS, not ERR and len(push._appareils("parent")) == push.MAX_APPAREILS,
             (ERR[:5], len(push._appareils("parent"))))
    a0 = push._appareils("parent")[0]
    verifier("fichier d'abonnement en droits 600", os.stat(os.path.join(push._dossier("parent"), a0 + ".json")).st_mode & 0o077 == 0)
    res = []

    def essaie():
        try:
            res.append(push.essai("parent", False, "", maintenant=2000000000)[0])
        except Exception as e:
            res.append(type(e).__name__)
    fils = [threading.Thread(target=essaie) for _ in range(8)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    verifier("8 essais demandés au même instant : un seul accepté, les autres attendent", sorted(res, key=str) == [200] + [429] * 7, res)
    verifier("profil Enfants : toujours aucun abonnement", push.abonner("enfants", True, ABO(1), "https://x.ts.net:8484")[0] == 403)

    # ------------------------------------------------------------ constat 19 : Content-Length négatif
    print("19. Formulaires des liens : Content-Length négatif")

    class Flux:
        lus = []

        def read(self, n=-1):
            Flux.lus.append(n)
            if n is None or n < 0:
                raise AssertionError("lecture sans fin")
            return b"confirmer=1&i=0&a=prevenir"[:n]
    import gouts

    def form(n):
        h = H("/a/x", None, None, {"Content-Length": n})
        h.rfile = Flux()
        del Flux.lus[:]
        try:
            return gouts._form(h)
        except ValueError:
            return "refus"
        except AssertionError:
            return "bloque"
    verifier("gouts._form : longueur négative refusée sans lire le flux", form("-1") == "refus" and not Flux.lus, (form("-1"), Flux.lus))
    verifier("gouts._form : longueur normale lue, inchangée", form("26") == {"confirmer": "1", "i": "0", "a": "prevenir"} and Flux.lus == [26], Flux.lus)
    verifier("gouts._form : trop long toujours refusé, vide toujours admis", form("4097") == "refus" and form("0") == {} and form("") == {})
    LANCE = []
    tv.lire_jeton = lambda j: {"g": "movie", "m": 1, "t": "Titre", "n": "abc"}
    tv.lire = lambda *a: LANCE.append(a) or {"ok": True, "message": "Lancé."}
    tv.CTX.update(consommer=lambda *a: True, liberer=lambda *a: None, log=lambda m: None)

    def jeton(n):
        h = H("/a/tv/x", None, None, {"Content-Length": n})
        h.rfile = Flux()
        del Flux.lus[:], LANCE[:]
        try:
            tv.page_jeton(h, "x", True)
        except AssertionError:
            return "bloque", None
        return (h.rep[0][0] if h.rep else None), list(LANCE)
    c, l = jeton("-1")
    verifier("tv.page_jeton : longueur négative refusée (400) sans lire le flux, rien de lancé", c == 400 and not l and not Flux.lus, (c, l, Flux.lus))
    c, l = jeton("11")
    verifier("tv.page_jeton : formulaire normal, lecture lancée avec la confirmation, inchangé", c == 200 and len(l) == 1 and l[0][5] is True and Flux.lus == [11], (c, l, Flux.lus))
    c, l = jeton("0")
    verifier("tv.page_jeton : sans corps, lecture lancée sans confirmation, inchangé", c == 200 and len(l) == 1 and l[0][5] is False and not Flux.lus, (c, l, Flux.lus))
finally:
    shutil.rmtree(D, ignore_errors=True)
print("\n%d vérifications, %d échec(s)" % (OK + KO, KO))
sys.exit(1 if KO else 0)
