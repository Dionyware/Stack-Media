#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Essais HORS LIGNE de la calibration de la barre de son (calibration-son-20261231). Aucune box, aucun micro, aucun son, aucun réseau, aucun docker.
  A. calibration.js (partie pure, sous node) : RMS sur signaux fabriqués en mémoire, retrait du bruit de fond, consignes au cran, butées,
     moyenne G/D, caisson indicatif, fronts et décalage image / son ;
  B. config/demandes/app/calibration.py : gardes de jouer() avec un FAUX Kodi (profil Enfants page et box, nuit 02:30-04:45, liste fermée,
     signaux absents, KODI-VERROU tenu ou invérifiable, pause d'absence, lecture en cours, box muette), chemin envoyé, routes avec un faux
     gestionnaire, mode station --simuler (racine temporaire) ;
  C. scripts/calibration/fabriquer-signaux.py --simuler sur un dossier temporaire : rien d'écrit, commandes conformes (sources lavfi, entrées
     seulement dans /o, un canal par voie), lecture d'astats et contrôle des niveaux.
Lancer : python3 -I scripts/tests/calibration-son-test.py (code 0 = tout vert)."""
import contextlib, glob, importlib.util, io, json, os, subprocess, sys, tempfile, time, types

PILE = os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack")
APP = PILE + "/config/demandes/app"
FAB = PILE + "/scripts/calibration/fabriquer-signaux.py"
NODE = (glob.glob(PILE + "/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node")
        or glob.glob("/srv/media-stack/outils/venv-playwright/lib/python3*/site-packages/playwright/driver/node") or ["node"])[0]
KO = []
N = [0]


def verifier(nom, cond, detail=""):
    N[0] += 1
    print(("ok   " if cond else "KO   ") + nom + ("" if cond else "  -> %s" % (detail,)))
    if not cond:
        KO.append(nom)


# ================================================================== A. calibration.js sous node
JS = r"""
const C = require(process.argv[2]);
const out = {};
function bruit(n, amp, graine){ let s = graine >>> 0; const x = new Float32Array(n);
  for (let i = 0; i < n; i++){ s = (1103515245 * s + 12345) >>> 0; x[i] = amp * ((s / 4294967296) * 2 - 1); } return x; }
function sinus(n, amp, f){ const x = new Float32Array(n); for (let i = 0; i < n; i++) x[i] = amp * Math.sin(2 * Math.PI * f * i / 48000); return x; }
function blocs(x, t){ const b = []; for (let i = 0; i + t <= x.length; i += t) b.push(x.subarray(i, i + t)); return b; }
out.sinus = C.rmsDb(sinus(48000, 1, 1000));
out.sinus_m20 = C.rmsDb(sinus(48000, Math.pow(10, -20/20) * Math.SQRT2, 1000));
out.silence = C.rmsDb(new Float32Array(100));
// bruit uniforme d'amplitude a : puissance a²/3 ; mesure par blocs de 2048 sur 3 s
const a = 0.1, x = bruit(144000, a, 7);
out.bruit_blocs = C.mesureBlocs(blocs(x, 2048)).db;
out.bruit_theorique = 10 * Math.log10(a * a / 3);
// retrait du bruit de fond : signal -30 dB + fond -40 dB -> mesuré brut ≈ -29,59, net ≈ -30
const s = sinus(144000, Math.pow(10, -30/20) * Math.SQRT2, 700), f = bruit(144000, Math.sqrt(3) * Math.pow(10, -40/20), 3);
const m = new Float32Array(144000); for (let i = 0; i < m.length; i++) m[i] = s[i] + f[i];
const bf = C.mesureBlocs(blocs(f, 2048)).db, r = C.mesureBlocs(blocs(m, 2048), bf);
out.fond = bf; out.net = r.db; out.brut = r.brut; out.marge = r.marge;
out.moy = C.moyenneDb([-10, -10]); out.moy2 = C.moyenneDb([0, -100]); out.moy_vide = C.moyenneDb([null, undefined]);
out.c1 = C.consigne("arriere", 1.2, 0, 1);
out.c2 = C.consigne("cotes", -2.4, 0, 1);
out.c3 = C.consigne("centre", 0.3, 2, 1);
out.c4 = C.consigne("arriere", 4.0, -4, 1);
out.c5 = C.consigne("caisson", -3.0, 5, 1);
out.c6 = C.consigne("arriere", 3.0, 0, 1.5);
out.c7 = C.consigne("centre", -2, 6, 1);
// mesures fabriquées : chaque voie = même bruit, gain connu (dB) ; mesure par blocs comme l'écran
const gains = {FC: 0, FL: -2, FR: -2, SL: 1, SR: 1.4, BL: -3, BR: 0.5, LFE: 12};
const mes = {};
for (const [k, g] of Object.entries(gains)) { const y = bruit(144000, 0.2 * Math.pow(10, g / 20), 11); mes[k] = C.mesureBlocs(blocs(y, 2048)).db; }
out.cs = C.consignes(mes, {centre: 0, cotes: 0, arriere: 0, caisson: 0}, 1);
out.sans_ref = C.consignes({FL: -3}, {}, 1);
// fronts et décalage : flash à k s + 100 ms, bip à k s + 140 ms, relevés toutes les 16,7 ms
const lum = [], son = [];
for (let t = 0; t < 12000; t += 1000 / 60) {
  lum.push([t, ((t - 100) % 1000 + 1000) % 1000 < 83 ? 255 : 10]);
  son.push([t, ((t - 140) % 1000 + 1000) % 1000 < 83 ? -20 : -70]);
}
out.fl = C.fronts(lum, 500).length; out.fs = C.fronts(son, 500).length;
out.dec = C.decalage(C.fronts(lum, 500), C.fronts(son, 500), 1000);
out.dec_avance = C.decalage([100, 1100, 2100], [960, 1960, 2960], 1000);
out.dec_tour = C.decalage([990, 1990], [1010, 2010], 1000);
out.dec_vide = C.decalage([], [1], 1000);
out.fronts_plats = C.fronts([[0, 1], [1, 1], [2, 1], [3, 1]], 500).length;
out.v25 = C.volumeSeance("25"); out.v12 = C.volumeSeance(12); out.v8 = C.volumeSeance("8"); out.v3 = C.volumeSeance("3");
out.v0 = C.volumeSeance("0"); out.v100 = C.volumeSeance("100");
out.v_mauvais = ["", " ", "abc", "-5", "101", "2.5", null, undefined].map(x => C.volumeSeance(x));
console.log(JSON.stringify(out));
"""


def essais_js():
    with tempfile.TemporaryDirectory(prefix="calib-js-") as d:
        p = os.path.join(d, "essai.js")
        open(p, "w").write(JS)
        r = subprocess.run([NODE, p, os.path.join(APP, "calibration.js")], capture_output=True, text=True, timeout=60)
    verifier("calibration.js : la partie pure tourne sous node", r.returncode == 0, r.stderr[-400:])
    if r.returncode:
        return
    o = json.loads(r.stdout)
    verifier("RMS d'un sinus plein échelle = -3,01 dB", abs(o["sinus"] + 3.0103) < 0.01, o["sinus"])
    verifier("RMS d'un sinus réglé à -20 dB RMS = -20,0", abs(o["sinus_m20"] + 20) < 0.01, o["sinus_m20"])
    verifier("silence numérique = -inf (null en JSON)", o["silence"] is None, o["silence"])
    verifier("bruit mesuré par blocs ≈ théorie (±0,2 dB)", abs(o["bruit_blocs"] - o["bruit_theorique"]) < 0.2, (o["bruit_blocs"], o["bruit_theorique"]))
    verifier("fond de -40 dB mesuré", abs(o["fond"] + 40) < 0.3, o["fond"])
    verifier("signal -30 dB + fond -40 : brut ≈ -29,6", abs(o["brut"] + 29.59) < 0.3, o["brut"])
    verifier("signal -30 dB + fond -40 : net ≈ -30 (fond retiré en puissance)", abs(o["net"] + 30) < 0.3, o["net"])
    verifier("marge sur le fond ≈ 10,4 dB", abs(o["marge"] - 10.4) < 0.4, o["marge"])
    verifier("moyenne de deux -10 dB = -10", abs(o["moy"] + 10) < 1e-9, o["moy"])
    verifier("moyenne en puissance (0 et -100) = -3,01", abs(o["moy2"] + 3.0103) < 0.01, o["moy2"])
    verifier("moyenne sans valeur = null", o["moy_vide"] is None)
    verifier("consigne : « Arrière : baisse de 1 cran (de 0 à −1) »", o["c1"]["texte"] == "Arrière : baisse de 1 cran (de 0 à −1)", o["c1"]["texte"])
    verifier("consigne : « Côtés : monte de 2 crans (de 0 à +2) »", o["c2"]["texte"] == "Côtés : monte de 2 crans (de 0 à +2)", o["c2"]["texte"])
    verifier("consigne : écart sous le demi-cran = ne touche à rien", o["c3"]["crans"] == 0 and o["c3"]["texte"].startswith("Centre : ne touche à rien (+2)"), o["c3"])
    verifier("consigne : butée basse -6 respectée", o["c4"]["nouveau"] == -6 and o["c4"]["butee"] and o["c4"]["crans"] == -2, o["c4"])
    verifier("consigne : butée haute +6 respectée", o["c5"]["nouveau"] == 6 and o["c5"]["butee"], o["c5"])
    verifier("consigne : cran de 1,5 dB -> 3 dB = 2 crans", o["c6"]["crans"] == -2, o["c6"])
    verifier("consigne : déjà en butée, rien de possible", o["c7"]["crans"] == 0 and "butée" in o["c7"]["texte"], o["c7"])
    cs = {c["reglage"]: c for c in o["cs"]["consignes"]}
    verifier("consignes : Centre (2 dB au-dessus de l'avant G/D) -> baisse de 2", cs.get("centre", {}).get("crans") == -2, cs.get("centre"))
    verifier("consignes : Côtés (+1 et +1,4 dB) -> baisse de 1", cs.get("cotes", {}).get("crans") == -1, cs.get("cotes"))
    verifier("consignes : Arrière (-3 et +0,5 : moyenne en puissance -0,9) -> monte de 1", cs.get("arriere", {}).get("crans") == 1, cs.get("arriere"))
    verifier("consignes : écart G/D de l'arrière signalé", any("Arrière" in a and "gauche et droite" in a for a in o["cs"]["avis"]), o["cs"]["avis"])
    verifier("consignes : Caisson +12 contre +10 attendus -> baisse de 2, indicatif", cs.get("caisson", {}).get("crans") == -2 and cs["caisson"].get("indicatif"), cs.get("caisson"))
    verifier("consignes : sans centre, aucune consigne et un avis", not o["sans_ref"]["consignes"] and o["sans_ref"]["avis"], o["sans_ref"])
    verifier("synchro : 12 flashs et 12 bips repérés", o["fl"] == 12 and o["fs"] == 12, (o["fl"], o["fs"]))
    verifier("synchro : son 40 ms après l'image (±10 ms)", abs(o["dec"] - 40) <= 10, o["dec"])
    verifier("synchro : son en avance de 140 ms", o["dec_avance"] == -140, o["dec_avance"])
    verifier("synchro : passage de la seconde (990 / 1010) = +20 ms", o["dec_tour"] == 20, o["dec_tour"])
    verifier("synchro : sans flash, pas de résultat", o["dec_vide"] is None)
    verifier("fronts : série plate = aucun front", o["fronts_plats"] == 0)
    v = o["v25"]
    verifier("volume 25 : consigne « baisse à 15 » puis Continuer", v and v["cible"] == 15 and v["texte"] == "Baisse le volume de la barre à 15 (au lieu de 25), puis touche Continuer.", v)
    verifier("volume 25 : fin « remonte à 25, ton niveau d'avant »", v and v["fin"] == "Remonte le volume de la barre à 25, ton niveau d'avant.", v)
    verifier("volume 12 : baisse à 5 (plancher)", o["v12"]["cible"] == 5, o["v12"])
    verifier("volume 8 : baisse à 5 (plancher)", o["v8"]["cible"] == 5, o["v8"])
    verifier("volume 3 : déjà bas, jamais remonté par la consigne", o["v3"]["cible"] == 3 and "déjà bas" in o["v3"]["texte"], o["v3"])
    verifier("volume 0 : reste à 0", o["v0"]["cible"] == 0, o["v0"])
    verifier("volume 100 : baisse à 90, retour à 100", o["v100"]["cible"] == 90 and "à 100," in o["v100"]["fin"], o["v100"])
    verifier("volume : saisies invalides refusées (vide, texte, négatif, >100, décimal)", all(x is None for x in o["v_mauvais"]), o["v_mauvais"])


def essais_js_statique():
    src = open(os.path.join(APP, "calibration.js"), encoding="utf-8").read()
    html = open(os.path.join(APP, "calibration.html"), encoding="utf-8").read()
    for k in ("echoCancellation: false", "noiseSuppression: false", "autoGainControl: false"):
        verifier("calibration.js : contrainte %s" % k, k in src)
    verifier("calibration.js : pistes arrêtées et contexte fermé après chaque mesure", "getTracks().forEach(t => t.stop())" in src and "ctx.close()" in src)
    verifier("calibration.js : getUserMedia seulement depuis un geste (dans les fonctions de mesure)",
             src.count("getUserMedia(") == 1 and "function micro(" in src)
    verifier("calibration.js : aucune minuterie au repos (pas de setInterval)", "setInterval" not in src)
    verifier("calibration.js : profil Enfants = écran vide", "enfants" in src and "pas pour le profil Enfants" in src)
    verifier("calibration.js : bouton « Lancer la voie » désactivé par défaut, texte « bientôt »", "disabled>Lancer la voie · bientôt" in src)
    verifier("calibration.html : thème clair et sombre, Verre, réduction des animations et de la transparence",
             all(k in html for k in ('html[data-theme="clair"]', 'html[data-style="verre"]', "prefers-reduced-motion", "prefers-reduced-transparency")))
    verifier("calibration.html : laiton #D4A54A sur noir", "--accent:#D4A54A" in html and "--bg:#000" in html)
    verifier("calibration.html : largeur iPhone (max 430 px, viewport)", "max-width:430px" in html and "width=device-width" in html)
    verifier("volume : mesure d'une voie bloquée tant que le volume n'est pas confirmé",
             "async function mesurerVoie(id, b) {\n  if (!volumeConfirme()) return;" in src)
    verifier("volume : « Lancer la voie » bloqué tant que le volume n'est pas confirmé",
             "!etat.signaux || !volumeConfirme()) return;" in src and "b.disabled = !(pret && etat.volumeOk);" in src)
    verifier("volume : synchro bloquée aussi", "if (volumeConfirme()) mesurerSynchro(b);" in src)
    verifier("volume : volume d'avant noté sur l'appareil et rendu à la fin", 'stock.set("calib-volume-avant"' in src and "function finVolume()" in src)
    verifier("calibration.html : étape volume avant les voies, rappel en fin de séance",
             0 < html.index('id="c-volume"') < html.index('id="c-voies"') < html.index('id="c-fin"') and "Continuer" in html and 'id="c-bt-vol-fin"' in html)
    verifier("calibration.html : script séparé calibration.js", '<script src="calibration.js"></script>' in html)


# ================================================================== B. calibration.py avec un faux Kodi
def charger_module():
    sp = importlib.util.spec_from_file_location("calibration", os.path.join(APP, "calibration.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


class FauxKodi:
    def __init__(self, joueurs=(), profil="Parent", muet=False, refuse_open=False):
        self.joueurs, self.profil, self.muet, self.refuse_open, self.appels = (None if joueurs is None else list(joueurs)), profil, muet, refuse_open, []

    def __call__(self, m, p, d):
        self.appels.append((m, p))
        if self.muet:
            raise OSError("box muette")
        if m == "Player.GetActivePlayers":
            return self.joueurs
        if m == "Profiles.GetCurrentProfile":
            return {"label": self.profil}
        if m == "Player.Open":
            if self.refuse_open:
                raise ValueError("refus")
            return "OK"
        raise AssertionError("méthode inattendue %s" % m)


def faux_signaux(d):
    man = {"fichiers": {}}
    import calibration as C
    for nom in C.VOIES.values():
        open(os.path.join(d, nom), "wb").write(b"x" * 10)
        man["fichiers"][nom] = {"octets": 10}
    json.dump(man, open(os.path.join(d, "manifeste.json"), "w"))


def heure(h, m):
    t = time.localtime()
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))


def essais_module():
    C = charger_module()
    sys.modules["calibration"] = C
    with tempfile.TemporaryDirectory(prefix="calib-py-") as d:
        sig, vdir = os.path.join(d, "sig"), os.path.join(d, "verrou")
        os.makedirs(sig); os.makedirs(vdir)
        V = os.path.join(vdir, "KODI-VERROU")
        jour = heure(15, 0)

        def j(voie="FC", profil="parent", kodi=None, **kw):
            C._DER["t"] = 0.0
            kw.setdefault("maintenant", jour); kw.setdefault("dossier", sig); kw.setdefault("verrou", V)
            return jouer(voie, profil, kodi if kodi is not None else FauxKodi(), **kw)
        jouer = C.jouer
        k = FauxKodi()
        r = j(kodi=k)
        verifier("signaux absents : refus, rien envoyé", not r["ok"] and "pas encore fabriqués" in r["message"] and not k.appels, r)
        faux_signaux(sig)
        k = FauxKodi(); r = j(kodi=k)
        verifier("tout est libre : Player.Open envoyé", r["ok"], r)
        verifier("Player.Open : chemin de la liste fermée, jamais du client",
                 k.appels[-1] == ("Player.Open", {"item": {"file": "smb://10.0.0.10/media/calibration-son/voie-FC.mkv"}}), k.appels)
        verifier("ordre des appels : lecture en cours, profil, puis ouverture",
                 [a[0] for a in k.appels] == ["Player.GetActivePlayers", "Profiles.GetCurrentProfile", "Player.Open"], k.appels)
        k = FauxKodi(); r = j("lfe", kodi=k)
        verifier("voie en minuscules acceptée (lfe -> voie-LFE.mkv)", r["ok"] and k.appels[-1][1]["item"]["file"].endswith("/voie-LFE.mkv"), r)
        k = FauxKodi(); r = j("synchro", kodi=k)
        verifier("signal de synchro jouable", r["ok"] and k.appels[-1][1]["item"]["file"].endswith("/synchro.mkv"), r)
        for mauvais in ("../../movies/x.mkv", "smb://ailleurs/f.mkv", "", None, "TOP"):
            k = FauxKodi(); r = j(mauvais, kodi=k)
            verifier("voie hors liste refusée (%r), rien envoyé" % (mauvais,), not r["ok"] and not k.appels, r)
        k = FauxKodi(); r = j(profil="enfants", kodi=k)
        verifier("profil Enfants (page) : refus, rien envoyé", not r["ok"] and "Enfants" in r["message"] and not k.appels, r)
        for p in ("Enfants", "enfant", ""):
            k = FauxKodi(profil=p); r = j(kodi=k)
            verifier("profil de la box %r : refus, pas de Player.Open" % p, not r["ok"] and all(a[0] != "Player.Open" for a in k.appels), r)
        for (h, m, refus) in ((2, 29, False), (2, 30, True), (3, 30, True), (4, 44, True), (4, 45, False)):
            k = FauxKodi(); r = j(kodi=k, maintenant=heure(h, m))
            verifier("%02d:%02d : %s" % (h, m, "refus (chaîne de nuit)" if refus else "permis"), (not r["ok"] and not k.appels) if refus else r["ok"], r)
        open(V, "w").write("autre-tache 2026-12-31T15:00:00 pid 1\n")
        k = FauxKodi(); r = j(kodi=k)
        verifier("KODI-VERROU tenu : refus, rien envoyé", not r["ok"] and "verrou" in r["message"] and not k.appels, r)
        os.remove(V)
        k = FauxKodi(); r = j(kodi=k, verrou=os.path.join(d, "absent", "KODI-VERROU"))
        verifier("KODI-VERROU invérifiable (dossier absent) : refus", not r["ok"] and "pas lisible" in r["message"] and not k.appels, r)
        k = FauxKodi(); r = j(kodi=k, absente=lambda: True)
        verifier("box en pause d'absence : refus, rien envoyé", not r["ok"] and not k.appels, r)
        k = FauxKodi(joueurs=[{"playerid": 1, "type": "video"}]); r = j(kodi=k)
        verifier("lecture en cours (pause comprise) : refus, pas de Player.Open", not r["ok"] and "lecture" in r["message"] and all(a[0] != "Player.Open" for a in k.appels), r)
        k = FauxKodi(joueurs=None); r = j(kodi=k)
        verifier("réponse vide de la box sur les lecteurs : refus (doute)", not r["ok"], r)
        k = FauxKodi(muet=True); r = j(kodi=k)
        verifier("box muette : refus", not r["ok"] and "ne répond pas" in r["message"], r)
        k = FauxKodi(refuse_open=True); r = j(kodi=k)
        verifier("box qui refuse l'ouverture : message clair", not r["ok"] and "refusé" in r["message"], r)
        os.remove(os.path.join(sig, "voie-SL.mkv"))
        k = FauxKodi(); r = j("SL", kodi=k)
        verifier("fichier retiré depuis le manifeste : refus", not r["ok"] and not k.appels, r)
        open(os.path.join(sig, "voie-SL.mkv"), "wb").write(b"x" * 9)
        k = FauxKodi(); r = j("SL", kodi=k)
        verifier("fichier de taille différente du manifeste : refus", not r["ok"] and not k.appels, r)
        open(os.path.join(sig, "voie-SL.mkv"), "wb").write(b"x" * 10)
        C._DER["t"] = 0.0
        k = FauxKodi()
        r1 = C.jouer("FC", "parent", k, maintenant=jour, dossier=sig, verrou=V)
        r2 = C.jouer("FR", "parent", k, maintenant=jour, dossier=sig, verrou=V)
        verifier("deux appuis rapprochés : le second est refusé", r1["ok"] and not r2["ok"] and "Un instant" in r2["message"], (r1, r2))
        verifier("état : signaux complets vus", C.etat(sig)["signaux"] is True and C.etat(sig)["route"] is True)
        verifier("état : dossier vide = signaux absents", C.etat(os.path.join(d, "rien"))["signaux"] is False)

        @contextlib.contextmanager
        def autour_pris():
            raise C.Refus("KODI-VERROU tenu (x) : rien fait")
            yield
        C._DER["t"] = 0.0
        k = FauxKodi(); r = C.jouer("FC", "parent", k, maintenant=jour, dossier=sig, verrou=V, autour=autour_pris)
        verifier("station : verrou pris par un autre au dernier moment -> refus, rien envoyé", not r["ok"] and not k.appels, r)

        # ---------------- routes avec un faux gestionnaire
        C.DOSSIER = sig
        C.VERROU = V
        tv = types.ModuleType("tv")
        tv.K = FauxKodi()
        tv.rpc = lambda m, p=None, delai=4: tv.K(m, p, delai)
        tv.absente = lambda: False
        tv.csrf_ok = lambda h: h.headers.get("X-Requested-With") == "demandes"
        sys.modules["tv"] = tv
        fe = types.ModuleType("filtre_enfants"); fe.actif = lambda h: h.enfant
        sys.modules["filtre_enfants"] = fe

        class H:
            def __init__(self, corps=None, en_tetes=None, enfant=False, web=True):
                self.corps, self.headers, self.enfant, self.web, self.rep = corps, en_tetes or {}, enfant, web, None
                self.path = "/"

            def exiger_web(self):
                if not self.web:
                    self.rep = (401, None, None)
                return self.web

            def envoyer(self, code, corps, type_="application/json"):
                self.rep = (code, corps, type_)

            def corps_json(self):
                return self.corps

            def profil_impose(self):
                return "enfants" if self.enfant else None
        h = H(); ok = C.route(h, "GET", "/calibration.html")
        verifier("route : /calibration.html servi en text/html", ok and h.rep[0] == 200 and h.rep[2] == "text/html" and b"Calibrer" in h.rep[1], h.rep and h.rep[:1])
        h = H(); C.route(h, "GET", "/calibration.js")
        verifier("route : /calibration.js servi en text/javascript", h.rep[0] == 200 and h.rep[2] == "text/javascript")
        h = H(enfant=True); C.route(h, "GET", "/calibration.html")
        verifier("route : profil Enfants -> 403 sur l'écran", h.rep[0] == 403)
        h = H(web=False); C.route(h, "GET", "/calibration.html")
        verifier("route : sans identifiants -> 401", h.rep[0] == 401)
        h = H(); verifier("route : autre chemin non traité", C.route(h, "GET", "/w/autre") is False and h.rep is None)
        h = H(); C.route(h, "GET", "/w/calibration/etat")
        verifier("route : état servi (route et signaux)", h.rep[0] == 200 and h.rep[1]["route"] and h.rep[1]["signaux"], h.rep)
        h = H(enfant=True); C.route(h, "GET", "/w/calibration/etat")
        verifier("route : état refusé au profil Enfants", h.rep[1]["ok"] is False)
        tv.K = FauxKodi(); C._DER["t"] = 0.0
        h = H(corps={"voie": "FC"}); C.route(h, "POST", "/w/calibration/jouer")
        verifier("route : POST sans en-tête anti-CSRF -> 403, rien envoyé", h.rep[0] == 403 and not tv.K.appels, h.rep)
        h = H(corps={"voie": "FC"}, en_tetes={"X-Requested-With": "demandes"}); C.route(h, "POST", "/w/calibration/jouer")
        lt = time.localtime(); nuit = C.NUIT[0] <= lt.tm_hour * 60 + lt.tm_min < C.NUIT[1]
        verifier("route : POST valide -> jouer (Player.Open, ou refus de nuit si l'essai tourne entre 02:30 et 04:45)",
                 h.rep[0] == 200 and (h.rep[1]["ok"] or nuit), h.rep)
        tv.K = FauxKodi(); C._DER["t"] = 0.0
        h = H(corps={"voie": "FC", "profil": "enfants"}, en_tetes={"X-Requested-With": "demandes"}); C.route(h, "POST", "/w/calibration/jouer")
        verifier("route : POST avec profil enfants dans le corps -> refus", h.rep[1]["ok"] is False and not tv.K.appels, h.rep)
        tv.K = FauxKodi(); C._DER["t"] = 0.0
        h = H(corps={"voie": "FC"}, en_tetes={"X-Requested-With": "demandes"}, enfant=True); C.route(h, "POST", "/w/calibration/jouer")
        verifier("route : POST d'un navigateur Enfants -> refus", h.rep[1]["ok"] is False and not tv.K.appels, h.rep)
        h = H(); C.route(h, "GET", "/w/calibration/jouer")
        verifier("route : GET sur jouer -> 405", h.rep[0] == 405)

        # ---------------- mode station --simuler (racine temporaire : aucun vrai verrou, aucun vrai dossier, rien envoyé)
        racine = os.path.join(d, "pile"); os.makedirs(os.path.join(racine, "config"))
        env = dict(os.environ, MEDIA_STACK_RACINE=racine, CALIBRATION_DIR=sig)
        r = subprocess.run([sys.executable, "-I", os.path.join(APP, "calibration.py"), "--simuler", "FC"], capture_output=True, text=True, env=env, timeout=30)
        verifier("station --simuler : code 0 (hors nuit) et rien envoyé",
                 (r.returncode == 0 and "SIMULATION" in r.stdout and "Player.Open" in r.stdout) or (nuit and r.returncode == 1), r.stdout + r.stderr)
        open(os.path.join(racine, "KODI-VERROU"), "w").write("autre 2026 pid 1\n")
        r = subprocess.run([sys.executable, "-I", os.path.join(APP, "calibration.py"), "--simuler", "FC"], capture_output=True, text=True, env=env, timeout=30)
        verifier("station --simuler : KODI-VERROU tenu -> code 1", r.returncode == 1 and "verrou" in r.stdout, r.stdout + r.stderr)


# ================================================================== C. fabricant de signaux, simulation
def essais_fabricant():
    with tempfile.TemporaryDirectory(prefix="calib-fab-") as d:
        sortie = os.path.join(d, "calibration-son")
        env = dict(os.environ, CALIBRATION_SORTIE=sortie, CALIBRATION_DOCKER=os.path.join(d, "pas-de-docker"))
        avant = sorted(os.listdir(d))
        r = subprocess.run([sys.executable, "-I", FAB, "--simuler"], capture_output=True, text=True, env=env, timeout=60)
        verifier("fabricant --simuler : code 0", r.returncode == 0, r.stderr[-400:])
        verifier("fabricant --simuler : rien d'écrit", sorted(os.listdir(d)) == avant and not os.path.exists(sortie), os.listdir(d))
        verifier("fabricant --simuler : docker jamais lancé (contrôle marqué !!)", "[!!] docker joignable" in r.stdout or "[!!] image docker" in r.stdout, r.stdout[:600])
        for n in ["voie-%s.mkv" % c for c in ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")] + ["toutes-voies.mkv", "synchro.mkv"]:
            verifier("fabricant --simuler : annonce %s" % n, n in r.stdout)
        r = subprocess.run([sys.executable, "-I", FAB, "--retour"], capture_output=True, text=True, env=env, timeout=60)
        verifier("fabricant --retour sans manifeste : rien à retirer", r.returncode == 0 and "rien à retirer" in r.stdout, r.stdout)

    os.environ["CALIBRATION_DOCKER"] = "/nonexistent/docker"
    sp = importlib.util.spec_from_file_location("fab", FAB)
    F = importlib.util.module_from_spec(sp); sp.loader.exec_module(F)
    p = F.plan()
    verifier("plan : 8 voies x 4 étapes + tour + synchro", len(p) == 34, len(p))
    entrees = [e for _, c in p for e in F.entrees_fichier(c)]
    verifier("plan : aucune entrée hors du dossier de travail /o (aucun média lu)", entrees and all(e.startswith("/o/") for e in entrees), entrees)
    verifier("plan : les entrées /o sont nos bruits et nos voies", all(os.path.basename(e).startswith(("bruit-", "voie-")) for e in entrees))
    for c in F.CANAUX:
        cmd = F.cmd_voie(c, -3.5)
        af = cmd[cmd.index("-af") + 1]
        verifier("voie %s : un seul canal alimenté (pan=7.1|%s=c0)" % (c, c), "pan=7.1|%s=c0," % c in af and af.count("=c0") == 1, af)
        b = F.cmd_bruit(c)
        lo, hi = (30, 80) if c == "LFE" else (500, 2000)
        f = b[b.index("-af") + 1]
        verifier("voie %s : bande %d-%d Hz" % (c, lo, hi), "highpass=f=%d" % lo in f and "lowpass=f=%d" % hi in f and "color=pink" in b[b.index("-i") + 1], f)
        verifier("voie %s : FLAC 7.1 24 bits en MKV, %d s" % (c, F.DUREE_VOIE), "flac" in cmd and "channel_layouts=7.1" in af and cmd[-1].endswith(".mkv")
                 and cmd[cmd.index("-t") + 1] == str(F.DUREE_VOIE))
    verifier("disposition 7.1 = FL FR FC LFE BL BR SL SR", F.CANAUX == ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"))
    s = F.cmd_synchro()
    verifier("synchro : flash sur 2 images par seconde et bip 1 kHz de 2/24 s", "lt(mod(n,24),2)" in s[s.index("-i") + 1] and "1000*t" in " ".join(s) and "0.083333" in " ".join(s))
    t = F.cmd_tour()
    verifier("tour : 8 voies de 5 s mises bout à bout", t.count("-t") == 8 and "concat=n=8:v=1:a=1" in " ".join(t))
    verifier("niveau cible -20 dBFS RMS", F.NIVEAU_RMS_DB == -20.0)
    g = F.lire_astats("[Parsed_astats_0 @ 0x1] Overall\n[Parsed_astats_0 @ 0x1] Peak level dB: -8.2\n[Parsed_astats_0 @ 0x1] RMS level dB: -30.36\n")
    verifier("astats global lu", g == {"global": (-30.36, -8.2)}, g)
    txt = "".join("[Parsed_astats_0] Channel: %d\n[Parsed_astats_0] Peak level dB: %s\n[Parsed_astats_0] RMS level dB: %s\n"
                  % (i + 1, "-8.1" if i == 2 else "-inf", "-20.05" if i == 2 else "-inf") for i in range(8))
    m = F.lire_astats(txt)
    verifier("astats par canal lu (8 canaux, -inf = silence)", len(m["canaux"]) == 8 and m["canaux"][2] == (-20.05, -8.1) and m["canaux"][0][0] == float("-inf"), m)
    verifier("contrôle : voie FC conforme", F.controle_voie("FC", m) == [], F.controle_voie("FC", m))
    verifier("contrôle : mauvais canal détecté", F.controle_voie("FL", m) != [])
    m2 = {"canaux": [(-inf, -inf) if i != 2 else (-21.0, -8.0) for i in range(8)]} if (inf := float("inf")) else None
    verifier("contrôle : niveau hors tolérance détecté", any("niveau" in e for e in F.controle_voie("FC", m2)))
    m3 = {"canaux": [(-90.0, -80.0) if i == 0 else (-inf, -inf) if i != 2 else (-20.0, -0.5) for i in range(8)]}
    e3 = F.controle_voie("FC", m3)
    verifier("contrôle : crête trop haute et canal non muet détectés", any("crête" in e for e in e3) and any("pas muet" in e for e in e3), e3)


def main():
    essais_js()
    essais_js_statique()
    essais_module()
    essais_fabricant()
    print("\n%d vérifications, %d en échec" % (N[0], len(KO)))
    return 1 if KO else 0


if __name__ == "__main__":
    sys.exit(main())
