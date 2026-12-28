"""pwa-suite-20261224 : remontée des erreurs JavaScript de la page vers le journal de la station (accord du coordinateur, 24/12).

POST /w/journal-erreur  {message, source, ligne, colonne, pile, page, appareil}
- stocké LOCALEMENT seulement : une ligne dans /data/erreurs-page.jsonl (tourne à 1 Mo, une génération gardée) + une ligne dans le journal
  du conteneur (« erreur page : … ») ; rien n'est envoyé à l'extérieur ;
- aucune donnée personnelle : ni adresse IP, ni profil, ni cookie ; l'appareil est résumé par la page (« iPhone · iOS 18.2 · Safari · page installée ») ;
- débit limité : 30 erreurs par 10 minutes pour toute la station, les doublons (même message et même endroit) comptés au lieu d'être réécrits.
"""
import json, os, re, threading, time

FICHIER = os.environ.get("ERREURS_PAGE", "/data/erreurs-page.jsonl")
MAX_OCTETS = 1_000_000
FENETRE, PLAFOND = 600, 30
_V = threading.Lock()
_ENV = []
_VUS = {}
LOG = [print]


def propre(x, n):
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(x or ""))[:n]
    s = re.sub(r"https?://[^/\s]+", "", s)                       # pas d'hôte (adresse de la maison ou de Tailscale) dans le journal
    s = re.sub(r"([?&](?:jeton|token|t|k|cle|key)=)[^&\s]+", r"\1…", s, flags=re.I)
    return s


def noter(c, maintenant=None):
    t = maintenant or time.time()
    e = {"quand": int(t), "message": propre(c.get("message"), 300), "source": propre(c.get("source"), 200),
         "ligne": int(c["ligne"]) if str(c.get("ligne", "")).isdigit() else None,
         "colonne": int(c["colonne"]) if str(c.get("colonne", "")).isdigit() else None,
         "pile": propre(c.get("pile"), 800), "page": propre(c.get("page"), 120), "appareil": propre(c.get("appareil"), 80)}
    if not e["message"]:
        return False, "vide"
    cle = (e["message"], e["source"], e["ligne"])
    with _V:
        while _ENV and t - _ENV[0] > FENETRE:
            _ENV.pop(0)
        if cle in _VUS and t - _VUS[cle][0] < FENETRE:
            _VUS[cle][1] += 1
            return True, "doublon"
        if len(_ENV) >= PLAFOND:
            return False, "plafond"
        _ENV.append(t)
        _VUS[cle] = [t, 1]
        for k in [k for k, v in _VUS.items() if t - v[0] > FENETRE]:
            del _VUS[k]
        try:
            if os.path.exists(FICHIER) and os.path.getsize(FICHIER) > MAX_OCTETS:
                os.replace(FICHIER, FICHIER + ".1")
            with open(FICHIER, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        except OSError:
            pass
    LOG[0]("erreur page : %s (%s:%s) · %s · %s" % (e["message"][:160], e["source"][-60:], e["ligne"], e["page"], e["appareil"]))
    return True, "noté"


# ---------------------------------------------------------------- vague 3, lot 6 (26/12) : mesures légères de la page sur le téléphone
# POST /w/journal-mesure : nombres bornés et mots d'une liste fermée, rien d'autre (aucun texte libre, ni adresse, ni profil, ni cookie).
# Une ligne par mesure dans /data/mesures-page.jsonl, 30 jours gardés ; GET /w/mesures?appareil=iPhone : médiane et pire valeur, maison et dehors.
MESURES = os.environ.get("MESURES_PAGE", "/data/mesures-page.jsonl")
GARDE_S, M_FENETRE, M_PLAFOND, M_MAX_OCTETS = 30 * 86400, 600, 120, 2_000_000
APPAREILS = ("iPhone", "iPad", "Android", "Windows", "Mac", "Linux", "autre")
LIEUX = ("maison", "dehors")
_M = threading.Lock()
_M_ENV = []
_M_PURGE = [0.0]


def _borne(x, maxi, decimales=0):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or x < 0 or x > maxi:
        return None
    return int(round(x)) if not decimales else round(float(x), decimales)


def mesure_propre(c):
    """-> dict borné, ou None si le corps ne ressemble pas à une mesure (type, appareil et lieu tirés de listes fermées)."""
    if not isinstance(c, dict) or c.get("type") not in ("ouverture", "retour") or c.get("appareil") not in APPAREILS or c.get("lieu") not in LIEUX:
        return None
    if any(isinstance(v, str) and len(v) > 12 for v in c.values()):
        return None                                                    # aucun texte libre
    e = {"type": c["type"], "appareil": c["appareil"], "lieu": c["lieu"], "installe": c.get("installe") is True}
    for k in ("ouverture_ms", "affiche_ms", "fcp_ms", "lcp_ms", "retour_ms"):
        e[k] = _borne(c.get(k), 120_000)
    e["cls"] = _borne(c.get("cls"), 10, 3)
    e["requetes"] = _borne(c.get("requetes"), 5000)
    e["stock_mo"] = _borne(c.get("stock_mo"), 1_000_000, 1)
    e["quota_mo"] = _borne(c.get("quota_mo"), 10_000_000, 1)
    e["local_ko"] = _borne(c.get("local_ko"), 100_000)
    if isinstance(c.get("persiste"), bool):            # vague 3 reste (28/12) : copies protégées de la purge de Safari ? (seulement si le navigateur le dit)
        e["persiste"] = c["persiste"]
    if e["ouverture_ms"] is None and e["retour_ms"] is None:
        return None
    return e


def _lire_mesures():
    try:
        with open(MESURES, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip().startswith("{")]
    except (OSError, ValueError):
        return []


def noter_mesure(c, maintenant=None):
    t = maintenant or time.time()
    e = mesure_propre(c)
    if e is None:
        return False, "refusé"
    e = dict({"quand": int(t)}, **e)
    with _M:
        while _M_ENV and t - _M_ENV[0] > M_FENETRE:
            _M_ENV.pop(0)
        if len(_M_ENV) >= M_PLAFOND:
            return False, "plafond"
        _M_ENV.append(t)
        try:
            trop = os.path.exists(MESURES) and os.path.getsize(MESURES) > M_MAX_OCTETS
            if trop or t - _M_PURGE[0] > 86400:                      # une fois par jour : on ne garde que 30 jours
                _M_PURGE[0] = t
                garde = [x for x in _lire_mesures() if isinstance(x, dict) and t - (x.get("quand") or 0) <= GARDE_S][-20000:]
                if trop:
                    garde = garde[len(garde) // 2:]
                tmp = MESURES + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in garde)
                os.replace(tmp, MESURES)
            with open(MESURES, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        except OSError:
            return False, "écriture"
    return True, "noté"


def _s(ms):
    return ("%.1f s" % (ms / 1000.0)).replace(".", ",")


def _mediane(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def resume(appareil, maintenant=None):
    """Médiane et pire valeur du temps d'ouverture (première affiche, sinon page prête) sur 30 jours, à la maison et dehors."""
    t = maintenant or time.time()
    app = appareil if appareil in APPAREILS else "autre"
    L = [x for x in _lire_mesures() if isinstance(x, dict) and x.get("appareil") == app and t - (x.get("quand") or 0) <= GARDE_S]
    nom = {"iPhone": "ce téléphone", "Android": "ce téléphone", "iPad": "cette tablette"}.get(app, "cet appareil")
    par = {}
    for x in L:
        if x.get("type") == "ouverture":
            v = x.get("affiche_ms") or x.get("ouverture_ms")
            if v:
                par.setdefault(x.get("lieu"), []).append(v)
    if not par:
        return {"ok": True, "n": 0, "texte": "", "detail": ""}
    morceaux = ["%s %s" % (_s(_mediane(par[l])), "à la maison" if l == "maison" else "dehors") for l in LIEUX if l in par]
    pires = ["%s %s" % (_s(max(par[l])), "à la maison" if l == "maison" else "dehors") for l in LIEUX if l in par]
    n = sum(len(v) for v in par.values())
    st = next((x for x in reversed(L) if x.get("stock_mo") is not None), None)
    detail = "Au pire : %s · %d ouverture%s en 30 jours" % (", ".join(pires), n, "s" if n > 1 else "")
    if st and st.get("quota_mo"):
        detail += (" · place utilisée : %s Mo" % ("%.1f" % st["stock_mo"]).replace(".", ","))
    return {"ok": True, "n": n, "texte": "Ouverture sur %s : %s" % (nom, ", ".join(morceaux)), "detail": detail, "etat": etat_appareil(L)}


def _taille(mo):
    return ("%.1f Go" % (mo / 1024.0) if mo >= 1024 else "%.0f Mo" % mo if mo >= 10 else "%.1f Mo" % mo).replace(".", ",")


def etat_appareil(L):
    """vague 3 reste, lot 6 (28/12) : seconde ligne de « Ce téléphone », d'après la dernière mesure : mode installé ou non, place utilisée sur
    la place permise, copies protégées ou non, et temps médian du retour dans l'application. Mots fixes, aucun texte venu du téléphone."""
    ouv = [x for x in L if x.get("type") == "ouverture"]
    der = ouv[-1] if ouv else None
    morceaux = []
    if der is not None:
        morceaux.append("ouverte depuis l'écran d'accueil" if der.get("installe") else "ouverte dans le navigateur, pas depuis l'écran d'accueil")
    st = next((x for x in reversed(L) if x.get("stock_mo") is not None and x.get("quota_mo")), None)
    if st:
        morceaux.append("place : %s sur %s permis" % (_taille(st["stock_mo"]), _taille(st["quota_mo"])))
    pe = next((x.get("persiste") for x in reversed(L) if isinstance(x.get("persiste"), bool)), None)
    if pe is True:
        morceaux.append("copies protégées")
    elif pe is False:
        morceaux.append("copies effaçables après 7 jours sans ouverture")
    rt = [x["retour_ms"] for x in L if x.get("type") == "retour" and x.get("retour_ms")]
    if rt:
        morceaux.append("retour dans l'application : %s" % _s(_mediane(rt)))
    t = " · ".join(morceaux)
    return t[:1].upper() + t[1:]


def route_mesure(h, meth, chemin):
    if chemin == "/w/mesures":
        if meth != "GET":
            return False
        if not h.exiger_web():
            return True
        if h.profil_impose() == "enfants":
            h.envoyer(200, {"ok": False})
            return True
        import urllib.parse as up
        q = dict(up.parse_qsl(up.urlsplit(h.path).query))
        h.envoyer(200, resume(q.get("appareil", "")))
        return True
    if chemin != "/w/journal-mesure":
        return False
    if meth != "POST":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if not h.exiger_web():
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
        h.envoyer(403, {"ok": False})
        return True
    if h.profil_impose() == "enfants":                 # profil Enfants : aucune mesure gardée
        h.envoyer(200, {"ok": False})
        return True
    c = h.corps_json(brut=True, maxi=2048) or {}
    ok, _ = noter_mesure(c if isinstance(c, dict) else {})
    h.envoyer(200, {"ok": ok})
    return True


def route(h, meth, chemin):
    if chemin in ("/w/journal-mesure", "/w/mesures"):     # vague 3, lot 6
        return route_mesure(h, meth, chemin)
    if chemin != "/w/journal-erreur":
        return False
    if meth != "POST":
        h.envoyer(405, {"erreur": "méthode"})
        return True
    if not h.exiger_web():
        return True
    if not (h.headers.get("X-Requested-With") == "demandes" and "json" in h.headers.get("Content-Type", "") and h.origine_ok()):
        h.envoyer(403, {"ok": False})
        return True
    c = h.corps_json() or {}
    ok, _ = noter(c if isinstance(c, dict) else {})
    h.envoyer(200, {"ok": ok})
    return True
