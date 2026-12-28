# -*- coding: utf-8 -*-
"""sagas_box : l'écran « Sagas » de la télé (sagas-20261228). Module de media-demandes PROPOSÉ, pas encore branché : voir plan/lumiere-20261227/SAGAS.md.
Lecture seule, aucune requête vers la box ni vers l'extérieur, aucun nouveau fichier de données.

GET /api/sagas-box[?profil=enfants]   profil : X-Profil, sinon profil actif de la TV (règle de foyer.py). Accès : jeton des add-ons, ou réseau de la maison.
Pourquoi une route : /api/collections ne connaît que les films présents ; /w/collection?id= donne une saga complète, mais sans date de sortie, et il
faudrait un appel par saga pour savoir lesquelles sont commencées. Ici : toutes les sagas en une réponse, que la box garde.
Sources : fonctions/sagas.json et sagas/<id>.json (scripts/fonctions/sagas.py, chaque heure), et l'état du moment de saga_etat.py (vus, fichier, en route).
Profil Enfants : règle de saga_etat (marque « enfants » et liste d'exclusion), et tout film que Collections refuse est refusé ici aussi."""
import re, sys, time, urllib.parse

import saga_etat as S

d_, l_, t_, n_ = S.d_, S.l_, S.t_, S.n_


def _jour(x):
    """Date ISO plausible, ou "" (la base de films écrit parfois 0001-01-01 pour un film sans date)."""
    x = t_(x)[:10]
    return x if re.fullmatch(r"(?:18|19|20)\d\d-\d\d-\d\d", x) else ""


def composer(F, vus, chez, route, enfants=False, refuse=lambda i, titre: False, auj=None):
    """[pur] Une saga de la station -> {id, nom, histoire, dernier, films[...]} ou None (moins de deux films, ou aucun chez toi).
    vus : {tmdb: date du visionnage}. films : ordre de l'histoire s'il existe, sinon ordre de sortie, les films annoncés sans date en dernier.
    Champs d'un film : tmdb, titre, annee, affiche, date, phrase ; la, vu, route, avenir, enfants seulement s'ils sont vrais."""
    auj, V, films = auj or time.strftime("%Y-%m-%d"), d_(F.get("volets")), {}
    for i in l_(F.get("ordre_sortie")):
        v = d_(V.get(str(i)))
        i, titre = S._int(i), t_(v.get("titre"))
        if not i or not titre or i in films or (enfants and (v.get("enfants") is not True or refuse(i, titre))):
            continue
        a, date = n_(v.get("annee")) or 0, _jour(v.get("date")) or _jour(v.get("sortie"))
        f = {"tmdb": i, "titre": titre, "annee": int(a) if 1870 < a < 2200 else None, "affiche": t_(v.get("affiche")), "date": date}
        la = v.get("possede") is True or i in chez
        avenir = not la and (date > auj if date else v.get("a_venir") is True)
        if not la:
            f["phrase"] = t_(v.get("phrase"))
        for k, oui in (("la", la), ("vu", i in vus), ("route", not la and i in route), ("avenir", avenir), ("enfants", v.get("enfants") is True)):
            if oui:
                f[k] = True
        films[i] = f
    if len(films) < 2 or not any(f.get("la") for f in films.values()):
        return None
    sortie = sorted(films, key=lambda i: bool(films[i].get("avenir") and not films[i]["date"]))       # tri stable
    hist = [i for i in dict.fromkeys(S._int(x) for x in l_(F.get("ordre_histoire"))) if i in films]
    ordre = hist + [i for i in sortie if i not in hist] if len(hist) >= 2 else sortie
    return {"id": t_(F.get("id")), "nom": t_(F.get("nom")), "histoire": ordre != sortie, "dernier": int(max((n_(vus.get(i)) or 0 for i in films if i in vus), default=0)),
            "films": [films[i] for i in ordre]}


def _refus():
    """(tmdb, titre) -> refusé au profil Enfants. Sans les modules qui savent, tout est refusé."""
    P, C = sys.modules.get("portail"), sys.modules.get("collec")
    if not P or not C:
        return lambda i, titre: True
    F = d_(d_(C.donnees()).get("films"))

    def refuse(i, titre):
        f = F.get(str(i))
        return bool(P.exclu("movie", i, titre)) or (isinstance(f, dict) and not C.ok_enfants(i, f))
    return refuse


def calculer(pid):
    A, F = S.accueil, sys.modules["foyer"]
    enfant, p = bool(F.enfant(pid)), F.trouver(pid) or {}
    index = A.lire("sagas.json")
    R = S._radarr()
    chez, route, V = {t for t, v in R.items() if v[1]}, S._en_route(R), sys.modules.get("vues")
    try:
        v = V.de(pid) if V else None
    except Exception:
        v = None
    vus = {t: n_(d_(x).get("quand")) or 0 for t, x in v["films"].items()} if v else None
    refuse, out = _refus() if enfant else None, []
    for x in l_(index.get("sagas")):
        f = S.fichier(t_(d_(x).get("id")))
        s = composer(f, vus if vus is not None else dict.fromkeys(S._vus(pid, f), 0), chez, route, enfant, refuse) if f else None
        if s:
            out.append(s)
    return {"ok": bool(index.get("sagas")), "v": 1, "profil": pid, "nom": p.get("nom") or pid, "enfant": enfant, "maj": n_(index.get("maj")) or 0, "sagas": out}


def route(h, meth, chemin):
    if chemin != "/api/sagas-box" or meth != "GET":
        return False
    if not h.autorise_api() and not h.exiger_web():      # exiger_web répond lui-même 401
        return True
    F = sys.modules["foyer"]
    pid = F.qui() or F.tv_vue_cache()["profil"]
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
    if (q.get("profil") == "enfants" or h.profil_impose() == "enfants") and not F.enfant(pid):
        pid = "enfants"
    h.envoyer(200, calculer(pid))
    return True
