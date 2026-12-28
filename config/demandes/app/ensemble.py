# -*- coding: utf-8 -*-
"""ensemble : « À voir ensemble », liste commune des deux adultes du foyer (pwa-suite-20261224 ; stdlib seule). Contrat : plan/fonctions-20261225/FONCTIONS-DONNEES.md.
  GET  /w/ensemble -> {ok, moi{id, nom}, autre{id, nom}, groupe, recues[], envoyees[], ensemble[], reponses[]} ; chaque titre :
                      {type, tmdb, titre, annee, poster, ligne, chez_toi, par (qui propose), quand, vu_par}
  POST /w/ensemble {action: proposer|oui|non|retirer|remettre, type, tmdb} -> {ok, message, vue (la même forme que GET)}
Seule écriture : une décision par fichier sous /data/ensemble/decisions/, dans le format de la station {action ajouter|retirer, genre, tmdb, profil, quand}.
Les deux avis se lisent dans ces décisions, sans champ de plus : « ajouter » de l'un = proposition ; « ajouter » de l'autre = oui ; « retirer » de l'autre
avant son oui = pas ce soir ; « retirer » ensuite, ou par celui qui propose = retiré. L'état se calcule ici, donc le geste se voit tout de suite ;
la station (ensemble.json) apporte titres, affiches et « Ce soir ». Lecture tolérante ; rien n'est effacé, aucune notification n'est envoyée."""
import datetime, json, os, random, re, secrets, sys, threading, time

import accueil, filtre_enfants, images_loc
from accueil import d_, l_, n_, t_

DOSSIER = os.path.join(os.path.dirname(os.environ.get("DEMANDES_ETAT", "/data/etat.db")), "ensemble", "decisions")
MAX_TITRES, MAX_FICHIERS, MAX_OCTETS = 100, 5000, 4096       # titres ouverts (proposés ou acceptés) ; décisions gardées ; taille d'une décision
REFUS_S, REMETTRE_S = 86400, 600                             # « pas ce soir » vaut un jour ; un titre retiré peut être remis pendant dix minutes
VERROU, _MEMO, _DERNIER = threading.RLock(), {"cle": None, "v": []}, {"ms": 0}
PAS_COMPRIS = {"ok": False, "message": "Cette demande n'a pas été comprise."}


def _num(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10 ** 9 else 0


def couple():
    """Les deux premiers adultes du registre (même règle que la station), ou [] s'il n'y en a pas deux."""
    f = sys.modules.get("foyer")
    L = [{"id": p["id"], "nom": t_(p.get("nom")) or p["id"]} for p in (f.liste() if f else []) if not f.enfant(p["id"])]
    return L[:2] if len(L) >= 2 else []


# ---------------------------------------------------------------- décisions
def decisions():
    """Décisions lisibles, dans l'ordre (quand, nom du fichier), comme la station. Fichier abîmé, trop gros ou d'une autre forme : ignoré."""
    with VERROU:
        try:
            noms = sorted(n for n in os.listdir(DOSSIER) if n.endswith(".json"))
            cle = (os.stat(DOSSIER).st_mtime_ns, len(noms))
        except OSError:
            return []
        if _MEMO["cle"] == cle:
            return _MEMO["v"]
        out = []
        for n in noms:
            ch = os.path.join(DOSSIER, n)
            try:
                if os.stat(ch).st_size > MAX_OCTETS:
                    continue
                with open(ch, encoding="utf-8") as f:
                    x = d_(json.load(f))
            except (OSError, ValueError, RecursionError):
                continue
            t = x.get("tmdb")
            t = int(t) if isinstance(t, str) and re.fullmatch(r"[1-9]\d{0,8}", t) else _num(t)
            if x.get("action") in ("ajouter", "retirer") and x.get("genre") in ("movie", "tv") and t and n_(x.get("quand")) is not None and t_(x.get("profil")):
                out.append({"action": x["action"], "k": (x["genre"], t), "profil": x["profil"], "quand": x["quand"]})
        out.sort(key=lambda x: x["quand"])
        _MEMO.update(cle=cle, v=out)
        return out


def etats(ids, L, maintenant):
    """[pur] {(genre, tmdb): {etat propose|accepte|refuse|retire, par (qui propose), quand, qui (dernier geste)}} ; ids : les deux adultes."""
    E = {}
    for x in L:
        p, q, k = x["profil"], x["quand"], x["k"]
        if p not in ids:
            continue
        e = E.get(k)
        if x["action"] == "ajouter":
            if e and e["etat"] == "propose" and p != e["par"]:
                E[k] = dict(e, etat="accepte", quand=q, qui=p)
            elif e and e["etat"] == "refuse" and p == e["qui"] and q - e["quand"] <= REFUS_S:      # oui finalement
                E[k] = dict(e, etat="accepte", quand=q, qui=p)
            elif e and e["etat"] == "retire" and p == e["qui"] and q - e["quand"] <= REMETTRE_S:   # « Annuler » après un retrait
                E[k] = dict(e, etat="accepte", quand=q, qui=p)
            elif not e or e["etat"] in ("refuse", "retire"):
                E[k] = {"etat": "propose", "par": p, "quand": q, "qui": p}
        elif e:
            if e["etat"] == "propose" and p != e["par"]:
                E[k] = dict(e, etat="refuse", quand=q, qui=p)
            elif e["etat"] == "accepte":
                E[k] = dict(e, etat="retire", quand=q, qui=p)
            elif e["etat"] == "propose":
                del E[k]
    return {k: e for k, e in E.items() if e["etat"] in ("propose", "accepte") or maintenant - e["quand"] <= (REFUS_S if e["etat"] == "refuse" else REMETTRE_S)}


def _etats():
    return etats([p["id"] for p in couple()], decisions(), time.time())


# ---------------------------------------------------------------- titres
def _infos():
    """-> fonction (genre, tmdb) -> champs d'affichage : station, puis index de la médiathèque, puis fiche déjà lue par la page. Aucune requête."""
    cl = lambda x: (accueil.genre_de(x), accueil.tmdb_de(x))
    S = {cl(x): x for x in map(d_, l_(accueil.lire("ensemble.json").get("titres")))}
    I = {cl(x): x for x in accueil.index_titres()}
    D = sys.modules.get("dispo")

    def f(g, t):
        m = {}
        if (g, t) not in I:
            try:
                m = d_(D.lire("meta", "%s:%d" % (g, t), 0)) if D else {}
            except Exception:
                m = {}
        src = [d_(I.get((g, t))), d_(S.get((g, t))), m]
        v = lambda c, ok: next((x[c] for x in src if ok(x.get(c))), None)
        return {"titre": v("titre", t_) or "Titre sans nom", "annee": v("annee", _num), "duree": n_(v("duree_min", n_)) or 0,
                "poster": images_loc.affiche(g, t) or next((a for a in [accueil.affiche_de(x) for x in src] + [t_(m.get("poster"))] if a.startswith("https://")), "")}
    return f


def _vues(ids):
    """-> fonction (genre, tmdb) -> [identifiants de ceux qui l'ont vu] ; une série compte dès un épisode, comme la station."""
    M, V = sys.modules.get("vues"), {}
    for p in ids:
        try:
            V[p] = d_(M.de(p)) if M else {}
        except Exception:
            V[p] = {}

    def f(g, t):
        def vu(v):
            if g == "movie":
                return t in d_(v.get("films"))
            return bool(d_(d_(d_(v.get("series")).get(t)).get("vus_ep")))
        return [p for p in ids if vu(V[p])]
    return f


def _ici():
    C = sys.modules.get("ce_soir")
    try:
        return C.chez_soi()
    except Exception:
        return lambda g, t: False


def duree(m):
    m = int(m or 0)
    return "" if m <= 0 else "%d min" % m if m < 60 else "%d h %02d" % (m // 60, m % 60) if m % 60 else "%d h" % (m // 60)


def vue(pid):
    C = couple()
    if pid not in [p["id"] for p in C]:
        return {"ok": False, "message": "Pas de liste commune pour ce profil."}
    noms = {p["id"]: p["nom"] for p in C}
    moi, autre = sorted(C, key=lambda p: p["id"] != pid)
    out = {"ok": True, "moi": moi, "autre": autre, "groupe": "+".join(p["id"] for p in C), "recues": [], "envoyees": [], "ensemble": [], "reponses": []}
    E = sorted(((k, e) for k, e in _etats().items() if e["etat"] != "retire"), key=lambda y: -y[1]["quand"])
    if not E:
        return out
    infos, vus, ici = _infos(), _vues(list(noms)), _ici()
    for (g, t), e in E:
        i, la = infos(g, t), bool(ici(g, t))
        q = [noms[p] for p in vus(g, t)]
        x = {"type": g, "tmdb": t, "titre": i["titre"], "annee": i["annee"], "poster": i["poster"], "chez_toi": la, "par": noms[e["par"]], "quand": int(e["quand"]), "vu_par": q,
             "ligne": " · ".join(y for y in ("Série" if g == "tv" else "Film", str(i["annee"] or ""), duree(i["duree"]) if g == "movie" else "", "" if la else "pas encore chez vous") if y)}
        if e["etat"] == "refuse":
            out["reponses"].append(dict(x, de_moi=e["qui"] == pid))
        else:
            out["ensemble" if e["etat"] == "accepte" else "envoyees" if e["par"] == pid else "recues"].append(x)
    return out


# ---------------------------------------------------------------- « Ce soir » à deux
def devant(pids, creneaux, titres, non, ici):
    """Groupe des deux adultes : les titres acceptés par les deux passent devant ; une proposition sans réponse passe en dernier et le dit.
    titres : {créneau: [cartes de ce_soir, avec _source]} -> même forme. Tout autre groupe ressort tel quel."""
    ids = [p["id"] for p in couple()]
    if not ids or set(pids) != set(ids):
        return titres
    E, noms = _etats(), {p["id"]: p["nom"] for p in couple()}
    att = {k: e for k, e in E.items() if e["etat"] == "propose"}
    acc = [k for k, e in sorted(E.items(), key=lambda y: -y[1]["quand"]) if e["etat"] == "accepte" and k not in non and ici(*k)]
    infos, vus = (_infos(), _vues(ids)) if acc else (None, None)
    acc = [(k, infos(*k)) for k in acc if not vus(*k)]
    out, bas = {}, 0
    for c in creneaux:
        L, haut = titres.get(c["id"], []), n_(c.get("max")) or 0
        la = {(x["type"], x["tmdb"]): x for x in L}
        tete = []
        for k, i in acc:
            x = la.get(k)
            d = i["duree"]
            if not x and not (0 < d <= haut and (k[0] == "tv" and haut <= 90 or k[0] == "movie" and d > bas)):
                continue
            x = dict(x) if x else {"type": k[0], "tmdb": k[1], "titre": i["titre"], "annee": i["annee"], "poster": i["poster"], "ligne": duree(d), "episode": ""}
            tete.append(dict(x, raison="Vous êtes d'accord pour le voir ensemble."))
        pris = {(x["type"], x["tmdb"]) for x in tete}
        reste, fin = [], []
        for x in L:
            k = (x["type"], x["tmdb"])
            if k in att:
                fin.append(dict(x, raison="Proposé par %s, en attente d'une réponse." % noms[att[k]["par"]]))
            elif k not in pris and x.get("_source") != "ensemble":           # retiré ou refusé depuis le calcul de la station
                reste.append(x)
        out[c["id"]] = tete[:10] + reste + fin
        bas = haut
    return out


# ---------------------------------------------------------------- gestes
def _ecrire(pid, action, genre, tmdb):
    os.makedirs(DOSSIER, exist_ok=True)
    if len(os.listdir(DOSSIER)) >= MAX_FICHIERS:
        raise OSError("trop de décisions")
    ms = _DERNIER["ms"] = max(int(time.time() * 1000), _DERNIER["ms"] + 1)      # deux gestes au même instant gardent leur ordre
    ch = os.path.join(DOSSIER, "%d-%s-%s" % (ms, re.sub(r"[^a-z0-9-]", "", pid), secrets.token_hex(3)))
    try:
        with open(ch + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"action": action, "genre": genre, "tmdb": tmdb, "profil": pid, "quand": ms // 1000}, f, ensure_ascii=False)
        os.replace(ch + ".tmp", ch + ".json")
    except OSError:
        try:
            os.remove(ch + ".tmp")
        except OSError:
            pass
        raise
    _MEMO["cle"] = None


def noter(pid, c, simuler=False):
    """-> (code, réponse). N'écrit que si le geste change quelque chose : un double toucher ne laisse qu'une décision."""
    C, a, g, t = couple(), c.get("action"), c.get("type"), _num(c.get("tmdb"))
    if a not in ("proposer", "oui", "non", "retirer", "remettre") or g not in ("movie", "tv") or not t:
        return 400, dict(PAS_COMPRIS)
    if pid not in [p["id"] for p in C]:
        return 403, {"ok": False, "message": "Pas de liste commune pour ce profil."}
    autre = next(p["nom"] for p in C if p["id"] != pid)
    with VERROU:
        E = _etats()
        e = E.get((g, t)) or {}
        s, mien = e.get("etat"), e.get("par") == pid
        accord = "C'est oui : le titre est dans « À voir ensemble »."
        ecrit, m = None, ""
        if a == "proposer":
            if s == "accepte":
                m = "Ce titre est déjà dans « À voir ensemble »."
            elif s == "propose" and mien:
                m = "Déjà proposé à %s." % autre
            else:
                oui = s == "propose" or s in ("refuse", "retire") and e["qui"] == pid
                ecrit, m = "ajouter", accord if oui else "Proposé à %s." % autre
        elif a == "oui":
            if s == "accepte":
                m = accord
            elif s == "propose" and not mien or s == "refuse" and e["qui"] == pid:
                ecrit, m = "ajouter", accord
        elif a == "non":
            if s == "refuse" and e["qui"] == pid:
                m = "C'est noté : pas ce soir."
            elif s == "propose" and not mien:
                ecrit, m = "retirer", "C'est noté : pas ce soir."
        elif a == "retirer":
            if s == "accepte" or s == "propose" and mien:
                ecrit, m = "retirer", "Retiré de « À voir ensemble »." if s == "accepte" else "Proposition retirée."
            elif s != "propose":
                m = "Ce titre n'est plus dans la liste."
        elif s == "accepte":
            m = "Remis dans « À voir ensemble »."
        elif s == "retire" and e["qui"] == pid:
            ecrit, m = "ajouter", "Remis dans « À voir ensemble »."
        if not m:
            return 409, {"ok": False, "message": "Cette proposition n'est plus là.", "vue": vue(pid)}
        if ecrit == "ajouter" and s not in ("propose",) and sum(x["etat"] in ("propose", "accepte") for x in E.values()) >= MAX_TITRES:
            return 409, {"ok": False, "message": "La liste est pleine. Retire d'abord un titre.", "vue": vue(pid)}
        if ecrit and not simuler:
            _ecrire(pid, ecrit, g, t)
        return 200, dict({"ok": True, "message": m, "vue": vue(pid)}, **({"simule": True} if simuler else {}))


# ---------------------------------------------------------------- « Choisir ensemble » (idée C, 26/12/2026)
# L'un tire 5 idées (chez vous, que ni l'un ni l'autre n'a vues, d'après les goûts des deux et l'heure), chacun vote sur son téléphone
# (J'aime / Bof / Non) ; quand les deux ont voté, la page annonce le gagnant. Un seul tirage à la fois, valable 2 h ; un fichier,
# /data/ensemble/soiree.json, écrit en entier (VERROU). Rien n'est lancé d'ici : « Lire sur la TV » reste l'action habituelle de la page.
# Finitions du 26/12 : à chaque tirage, l'autre adulte est prévenu UNE fois par la notification de son profil (push.prevenir_soiree, type
# « ensemble » réglable dans Réglages › Notifications ; envoi par la station) ; simulé sous X-Essai-Navigateur et avec NTFY_ESSAI=1.
SOIREE = os.path.join(os.path.dirname(DOSSIER), "soiree.json")
SOIREE_S, N_IDEES, COUCHER = 7200, 5, 23 * 60 + 30            # validité d'un tirage ; idées par tirage ; heure de fin de soirée retenue (23 h 30)
VOTES = {"oui": 2, "bof": 1, "non": None}
_SE = re.compile(r"S(\d+)\s*·\s*É(\d+)")


def minutes_dispo(maintenant):
    """[pur] Minutes avant la fin de la soirée (23 h 30) ; avant 17 h : pas de limite (400) ; tard le soir : un épisode (45)."""
    m = time.localtime(maintenant)
    hm = m.tm_hour * 60 + m.tm_min
    if hm < 5 * 60:                                 # après minuit : fin de soirée, un épisode (revue 27/12)
        return 45
    if 5 * 60 <= hm < 17 * 60:
        return 400
    reste = (COUCHER - hm) if hm < COUCHER else 0
    return max(45, reste - 10)


def _duree_ligne(x):
    m = re.search(r"(?:(\d+) h(?: (\d\d))?|(\d+) min)", t_(x.get("ligne")))
    if not m:
        return 0
    return int(m.group(3)) if m.group(3) else int(m.group(1)) * 60 + int(m.group(2) or 0)


def candidats(ids, maintenant, exclus=()):
    """-> [{type, tmdb, titre, annee, poster, ligne, raison, s, e, duree, score}] : titres chez vous, vus par aucun des deux (série : commencée par les
    deux ou par aucun), ni écartés ni notés « Je n'aime pas » par l'un des deux, d'une durée qui tient avant la fin de la soirée."""
    C = sys.modules.get("ce_soir")
    G, N = sys.modules.get("gestes"), sys.modules.get("notes")
    groupe = "+".join(ids)
    ici, vus, infos = _ici(), _vues(ids), _infos()
    non = set(exclus)
    for p in ids:
        try:
            non |= set(G.titres_ecartes(p)) if G else set()
        except Exception:
            pass
        try:
            non |= {(c.split(":")[0], int(c.split(":")[1])) for c in (N.rejetes(p) if N else ())}
        except Exception:
            pass
    dispo, P = minutes_dispo(maintenant), {}

    def ajouter(k, x, pts, raison=""):
        if k in non:
            return
        y = P.get(k)
        if y:
            y["score"] += pts
            return
        P[k] = dict(x, score=pts, raison=raison)
    acc = {k for k, e in _etats().items() if e["etat"] == "accepte"}
    for k in acc:                                                   # « À voir ensemble » : vous êtes déjà d'accord
        i = infos(*k)
        ajouter(k, {"type": k[0], "tmdb": k[1], "titre": i["titre"], "annee": i["annee"], "poster": i["poster"], "ligne": duree(i["duree"]) if k[0] == "movie" else "",
                    "episode": "", "duree": i["duree"] if k[0] == "movie" else 0}, 50, "Vous êtes d'accord pour le voir ensemble.")
    try:
        cs = C.ce_soir(ids[0], False) if C else {}
    except Exception:
        cs = {}
    g = next((x for x in l_(d_(cs).get("groupes")) if d_(x).get("id") == groupe), {})
    rang = 0
    for c in l_(d_(cs).get("creneaux")):
        for x in l_(d_(g.get("titres")).get(d_(c).get("id"))):
            k = (x.get("type"), x.get("tmdb"))
            rang += 1
            if k in P:
                continue
            ajouter(k, dict(x, duree=_duree_ligne(x) if k[0] == "tv" else (infos(*k)["duree"] or _duree_ligne(x))), max(5, 30 - rang))
    pt = accueil.lire("pour-toi.json")
    vus_pt = {}
    for p in ids:
        for r in l_(d_(d_(d_(pt.get("profils")).get(p))).get("rayons")):
            if d_(r).get("a_venir") is True:
                continue
            for c in l_(d_(r).get("titres")):
                x = accueil.carte(c)
                if x and c.get("a_venir") is not True:
                    vus_pt.setdefault((x["type"], x["tmdb"]), [x, n_(d_(c).get("duree_min")) or 0, set()])[2].add(p)
    for k, (x, du, qui) in vus_pt.items():
        deux = len(qui) == len(ids)
        if k in P:
            P[k]["score"] += 15 if deux else 5
        elif deux or len(P) < 3 * N_IDEES:
            ajouter(k, dict(x, ligne=duree(du), episode="", duree=du or infos(*k)["duree"]), 30 if deux else 8, "Dans vos suggestions à tous les deux." if deux else "")
    out = []
    for k, x in P.items():
        if not ici(*k):
            continue
        q = vus(*k)
        if k[0] == "movie" and q or k[0] == "tv" and 0 < len(q) < len(ids):
            continue                                                # déjà vu par l'un des deux (série : commencée par un seul)
        d = n_(x.get("duree")) or 0
        if d and d > dispo or k[0] == "movie" and not d and dispo < 90:
            continue
        m = _SE.search(t_(x.get("episode")))
        s, e = (int(m.group(1)), int(m.group(2))) if m else ((1, 1) if k[0] == "tv" and not q else (None, None))
        if k[0] == "tv" and s is None:
            continue                                                # série commencée à deux sans épisode proposé : rien à lancer d'un toucher
        r = t_(x.get("raison")) if re.match(r"Vous |Dans vos ", t_(x.get("raison"))) else ""
        r = r or ("La suite de votre série : S%d É%d." % (s, e) if k[0] == "tv" and q else "Nouvelle série pour vous deux." if k[0] == "tv" else "Aucun de vous deux ne l'a vu.")
        i = infos(*k)
        out.append({"type": k[0], "tmdb": k[1], "titre": t_(x.get("titre")) or i["titre"], "annee": x.get("annee") or i["annee"], "poster": t_(x.get("poster")) or i["poster"],
                    "ligne": " · ".join(y for y in ("S%d · É%d" % (s, e) if k[0] == "tv" else "Film", duree(d)) if y), "raison": r, "s": s, "e": e, "duree": d, "score": x["score"]})
    out.sort(key=lambda y: -y["score"])
    return out


def tirer(L, n=N_IDEES, hasard=None):
    """[pur] n idées tirées parmi les mieux placées (le haut de la liste a plus de chances), dans l'ordre de leur place."""
    hasard = hasard or random.SystemRandom()
    haut, pris = L[:max(n * 3, 12)], []
    while haut and len(pris) < n:
        poids = [max(1, x["score"]) + 5 for x in haut]
        i = hasard.choices(range(len(haut)), weights=poids)[0]
        pris.append(haut.pop(i))
    return sorted(pris, key=lambda y: -y["score"])


def _soiree_lire():
    try:
        with open(SOIREE, encoding="utf-8") as f:
            d = d_(json.load(f))
    except (OSError, ValueError, RecursionError):
        return None
    if not (t_(d.get("id")) and n_(d.get("cree")) and isinstance(d.get("idees"), list) and isinstance(d.get("votes"), dict)):
        return None
    return d


def _soiree_ecrire(d):
    os.makedirs(os.path.dirname(SOIREE), exist_ok=True)
    tmp = SOIREE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, SOIREE)


def resultat(idees, votes, ids):
    """[pur] -> (complet, gagnant index ou None). Un « Non » écarte l'idée ; puis le plus de points (J'aime 2, Bof 1) ; égalité : l'ordre du tirage."""
    cles = ["%s:%d" % (x["type"], x["tmdb"]) for x in idees]
    complet = all(all(d_(votes.get(p)).get(k) in VOTES for k in cles) for p in ids)
    if not complet:
        return False, None
    pts = []
    for i, k in enumerate(cles):
        v = [VOTES[d_(votes.get(p))[k]] for p in ids]
        if None not in v:
            pts.append((-sum(v), i))
    return True, (min(pts)[1] if pts else None)


def soiree_vue(pid, d=None, maintenant=None):
    t = time.time() if maintenant is None else maintenant
    C = couple()
    if pid not in [p["id"] for p in C]:
        return {"ok": False, "message": "Réservé aux deux adultes du foyer."}
    d = _soiree_lire() if d is None else d
    moi, autre = sorted(C, key=lambda p: p["id"] != pid)
    out = {"ok": True, "moi": moi, "autre": autre, "soiree": None}
    if not d or t - d["cree"] > SOIREE_S or d.get("fin"):
        return out
    ids = [p["id"] for p in C]
    V = {p: d_(d["votes"].get(p)) for p in ids}
    complet, g = resultat(d["idees"], d["votes"], ids)
    cle = lambda x: "%s:%d" % (x["type"], x["tmdb"])
    idees = [dict({k: x.get(k) for k in ("type", "tmdb", "titre", "annee", "poster", "ligne", "raison", "s", "e")}, mon_vote=V[pid].get(cle(x)) or "",
                  **({"son_vote": V[autre["id"]].get(cle(x)) or ""} if complet else {})) for x in d["idees"]]
    n = lambda p: sum(1 for x in d["idees"] if V[p].get(cle(x)) in VOTES)
    out["soiree"] = {"id": d["id"], "par": next((p["nom"] for p in C if p["id"] == d.get("par")), ""), "par_moi": d.get("par") == pid, "cree": int(d["cree"]),
                     "reste_min": max(0, int((d["cree"] + SOIREE_S - t) // 60)), "idees": idees, "moi_n": n(pid), "autre_n": n(autre["id"]), "total": len(idees),
                     "complet": complet, "gagnant": idees[g] if g is not None else None}
    return out


def soiree_noter(pid, c, simuler=False, maintenant=None):
    """-> (code, réponse). Actions : tirer (nouveau tirage), voter {id, type, tmdb, vote oui|bof|non}, arreter."""
    t = time.time() if maintenant is None else maintenant
    C, a = couple(), c.get("action")
    if a not in ("tirer", "voter", "arreter"):
        return 400, dict(PAS_COMPRIS)
    ids = [p["id"] for p in C]
    if pid not in ids:
        return 403, {"ok": False, "message": "Réservé aux deux adultes du foyer."}
    with VERROU:
        d = _soiree_lire()
        actif = d if d and t - d["cree"] <= SOIREE_S and not d.get("fin") else None
        if a == "tirer":
            deja = [(x["type"], x["tmdb"]) for x in (actif["idees"] if actif and c.get("autres") is True else [])]
            L = tirer(candidats(ids, t, deja))
            if len(L) < 2 and deja:                                   # pas assez d'autres idées : on retire parmi toutes
                L = tirer(candidats(ids, t))
            if len(L) < 2:
                return 200, dict(soiree_vue(pid, actif, t), ok=False, message="Pas assez d'idées pour ce soir chez vous. Réessaie un autre soir ou regarde « À voir ensemble ».")
            d = {"id": secrets.token_hex(6), "par": pid, "cree": int(t), "idees": [{k: x[k] for k in ("type", "tmdb", "titre", "annee", "poster", "ligne", "raison", "s", "e")} for x in L],
                 "votes": {}}
            m = "%d idées tirées. %s peut voter sur son téléphone." % (len(L), next(p["nom"] for p in C if p["id"] != pid))
        elif a == "arreter":
            if not actif:
                return 200, dict(soiree_vue(pid, None, t), message="Il n'y a pas de choix en cours.")
            d = dict(actif, fin=int(t))
            m = "Choix arrêté."
        else:
            if not actif or c.get("id") != actif["id"]:
                return 409, dict(soiree_vue(pid, actif, t), ok=False, message="Ce choix n'est plus en cours : la page se met à jour.")
            k, v = "%s:%d" % (c.get("type"), _num(c.get("tmdb"))), c.get("vote")
            if v not in VOTES or k not in ["%s:%d" % (x["type"], x["tmdb"]) for x in actif["idees"]]:
                return 400, dict(PAS_COMPRIS)
            if resultat(actif["idees"], actif["votes"], ids)[0]:
                return 200, dict(soiree_vue(pid, actif, t), message="Les deux ont voté : le choix est fait.")
            d = dict(actif, votes=dict(actif["votes"], **{pid: dict(d_(actif["votes"].get(pid)), **{k: v})}))
            m = ""
        if not simuler:
            _soiree_ecrire(d)
        if a == "tirer":            # finitions du 26/12 : l'autre adulte est prévenu, une seule fois par tirage (notification de son profil)
            pv = _prevenir(pid, C, d, t, simuler)
        r = dict(soiree_vue(pid, d, t), **({"simule": True} if simuler else {}))
        if a == "tirer" and pv:
            r["prevenu"] = pv
        s = r.get("soiree")
        if a == "voter" and s:
            m = ("C'est choisi : « %s »." % s["gagnant"]["titre"]) if s["complet"] and s["gagnant"] else \
                "Aucune idée ne plaît aux deux. Tirez-en d'autres." if s["complet"] else \
                "C'est noté." if s["moi_n"] < s["total"] else "C'est noté. On attend %s." % r["autre"]["nom"]
        r["message"] = m
        return 200, r


def _prevenir(pid, C, d, t, simuler):
    """Demande de notification pour l'autre adulte (push.prevenir_soiree) ; jamais d'erreur remontée : le tirage reste fait."""
    P = sys.modules.get("push")
    autre = next((p for p in C if p["id"] != pid), None)
    if not P or not autre or not hasattr(P, "prevenir_soiree"):
        return ""
    try:
        return P.prevenir_soiree(autre["id"], d["id"], next((p["nom"] for p in C if p["id"] == pid), ""), len(d["idees"]), t, simuler)
    except OSError:
        return ""


def route_soiree(h, meth):
    if filtre_enfants.actif(h):
        h.envoyer(200 if meth == "GET" else 403, {"ok": False, "message": "Réservé aux profils adultes."})
        return True
    f = sys.modules.get("foyer")
    pid = t_(f.qui() if f else "") or "parent"
    try:
        code, r = (200, soiree_vue(pid)) if meth == "GET" else soiree_noter(pid, d_(h.corps_json()), h.headers.get("X-Essai-Navigateur") == "1")
    except OSError:
        code, r = 200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."}
    h.envoyer(code, r)
    return True


def route(h, meth, chemin):
    if chemin not in ("/w/ensemble", "/w/ensemble/soiree") or meth not in ("GET", "POST"):
        return False
    if not h.exiger_web():
        return True
    if meth == "POST" and not (h.headers.get("X-Requested-With") == "demandes" and "json" in (h.headers.get("Content-Type") or "") and h.origine_ok()):
        h.envoyer(403, dict(PAS_COMPRIS))
        return True
    if chemin == "/w/ensemble/soiree":
        return route_soiree(h, meth)
    if filtre_enfants.actif(h):
        h.envoyer(200 if meth == "GET" else 403, {"ok": False, "message": "Réservé aux profils adultes."})
        return True
    f = sys.modules.get("foyer")
    pid = t_(f.qui() if f else "") or "parent"
    try:
        code, r = (200, vue(pid)) if meth == "GET" else noter(pid, d_(h.corps_json()), h.headers.get("X-Essai-Navigateur") == "1")
    except OSError:
        code, r = 200, {"ok": False, "message": "Pas enregistré pour l'instant. Réessaie dans un moment."}
    h.envoyer(code, r)
    return True
