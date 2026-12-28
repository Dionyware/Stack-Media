# -*- coding: utf-8 -*-
"""ce_soir : « Ce soir » de l'accueil et « Du même réalisateur » des fiches (pwa-suite-20261224, lot Ce soir). LECTURE SEULE, stdlib seule.
  GET /w/ce-soir -> {ok, enfants, maj, defaut (groupe proposé d'abord)|null, creneaux[{id, libelle}],
                     groupes[{id, libelle, confiance, titres{creneau: [carte + {raison, ligne, episode}]}}]}
  GET /w/meme-realisateur?type=movie|tv&tmdb= -> {ok, titre, qui, items[carte]} ; items vide : pas de rayon.
  GET /w/ce-soir/resume -> {ok, texte, reprendre{type, tmdb, titre, ligne, lien}|null, idees[3 × {type, tmdb, titre, raison, lien}], lien, maj}
      (idees-vague2-b, 26/12) : quelques centaines d'octets pour l'app « Raccourcis » d'iOS (notification, widget d'une app tierce) ;
      même calcul que l'accueil (Reprendre) et « Ce soir » (groupe proposé d'abord, 2 h) ; profil Enfants : mêmes règles, filtre commun en sortie.
Sources, écrites par la station et lues de façon TOLÉRANTE (absentes, vides ou abîmées : réponse vide, jamais une erreur) :
/data/fonctions/ce-soir.json et /data/fonctions/fiches/<film|serie>-<tmdb>.json.
Seulement des titres chez soi au moment où la page lit (un titre supprimé depuis le calcul disparaît), jamais un titre écarté par un des
spectateurs ni vu depuis le calcul. Groupe « Avec les enfants » : chaque titre passe la règle commune de filtre_enfants ; profil Enfants : ce groupe seul."""
import re, sys, urllib.parse

import accueil, ensemble, filtre_enfants, images_loc

d_, l_, t_, n_ = accueil.d_, accueil.l_, accueil.t_, accueil.n_


def chez_soi():
    """-> fonction (genre, tmdb) -> bool. Index de la médiathèque, corrigé par la liste vivante (un fichier là, maintenant) quand elle répond."""
    index = {c for c in (t_(x.get("cle")) for x in accueil.index_titres()) if c}
    vifs, D = {}, sys.modules.get("dispo")
    for g in ("movie", "tv"):
        try:
            L = [d_(x) for x in l_(D.titres_arr(g))] if D else []
        except Exception:
            L = []
        vifs[g] = {x.get("tmdbId") for x in L if (x.get("hasFile") if g == "movie" else (n_(d_(x.get("statistics")).get("episodeFileCount")) or 0) > 0)} if L else None
    return lambda g, t: t in vifs[g] if vifs[g] is not None else ("film-%d" if g == "movie" else "serie-%d") % t in index


def _ecartes(pids, depuis):
    """Titres écartés par un des spectateurs (« Pas pour moi ») et films vus depuis le calcul."""
    g, v, out = sys.modules.get("gestes"), sys.modules.get("vues"), set()
    for p in pids:
        try:
            out |= set(g.titres_ecartes(p)) if g else set()
        except Exception:
            pass
        try:
            out |= {("movie", t) for t, x in d_(d_(v.de(p)).get("films")).items() if (n_(d_(x).get("quand")) or 0) > depuis} if v else set()
        except Exception:
            pass
    return out


def _raison(x):
    """« La suite est prête : S1 É10. (47 min) » : la durée est déjà sur la ligne ; majuscule au milieu de la phrase corrigée."""
    r = re.sub(r"\s*\(\d+ (?:h \d\d|h|min)\)\s*$", "", t_(x))
    return re.sub(r" ; ([A-ZÉÀ])(?=[a-zé]+ que )", lambda m: " ; " + m.group(1).lower(), r)


def ce_soir(pid, enfants):
    b = accueil.lire("ce-soir.json")
    props, maj = d_(b.get("propositions")), n_(b.get("maj")) or 0
    creneaux = [{"id": t_(c.get("id")), "libelle": t_(c.get("libelle"))} for c in map(d_, l_(b.get("creneaux"))) if t_(c.get("id")) and t_(c.get("libelle"))]
    bornes = {t_(c.get("id")): c.get("max_min") for c in map(d_, l_(b.get("creneaux")))}
    out = {"ok": True, "enfants": enfants, "maj": maj, "defaut": None, "creneaux": creneaux, "groupes": []}
    ici = chez_soi()
    for g in map(d_, l_(b.get("groupes"))):
        gid, petits = t_(g.get("id")), g.get("enfants") is True
        p = d_(props.get(gid))
        if not gid or not p or (enfants and not petits):
            continue
        pids = [x for x in map(t_, l_(g.get("profils"))) if x]
        non, titres = _ecartes(["enfants"] if enfants else pids, maj), {}
        for c in creneaux:
            L, vus = [], set()
            for y in map(d_, l_(d_(p.get("creneaux")).get(c["id"]))):
                x, ra = accueil.carte(y), _raison(y.get("raison"))
                k = (x["type"], x["tmdb"]) if x else None
                if not x or not ra or k in vus or k in non or not ici(*k) or ((petits or enfants) and filtre_enfants.refuse(*k, x["titre"], attendre=enfants)):
                    continue
                vus.add(k)
                s, e = accueil.se(y.get("episode"))
                ep = "S%d · É%d" % (s, e) if s is not None else ""
                if t_(y.get("source")) == "ensemble":
                    x["_source"] = "ensemble"
                x.update(raison=ra, ligne=" · ".join(z for z in (ep, t_(y.get("ligne"))) if z), episode=ep)
                L.append(x)
            titres[c["id"]] = L
        if not petits:                                           # lot À voir ensemble : à deux, les titres acceptés par les deux passent devant
            try:
                titres = ensemble.devant(pids, [dict(c, max=bornes.get(c["id"])) for c in creneaux], titres, non, ici)
            except Exception as e:
                print("ce_soir (ensemble) : %s" % type(e).__name__, flush=True)
        for x in (x for L in titres.values() for x in L):
            x.pop("_source", None)
        if any(titres.values()):
            nom = re.sub(r"\s+seule?$", "", t_(g.get("libelle"))) or gid
            out["groupes"].append({"id": gid, "libelle": nom, "confiance": t_(p.get("confiance")), "titres": titres})
            if out["defaut"] is None or pids == [pid]:
                out["defaut"] = gid
    return out


def _saga(tmdb):
    """Films déjà montrés par « Dans la même saga » sur la fiche (même calcul que ce rayon)."""
    M = sys.modules.get("memesaga")
    try:
        return {d_(x).get("tmdb") for x in l_(M.saga(tmdb, "parent", False).get("films"))} if M else set()
    except Exception:
        return set()


def meme_realisateur(genre, tmdb):
    f = accueil.lire("fiches/%s-%d.json" % ("film" if genre == "movie" else "serie", tmdb))
    m = d_(f.get("meme_realisateur"))
    L = [(x, t_(d_(y).get("personne"))) for y in l_(m.get("titres")) for x in [accueil.carte(y)] if x]
    vide = {"ok": True, "type": genre, "titre": "", "qui": "", "items": []}
    if not L:
        return vide
    deja = {("movie", d_(v).get("tmdb")) for v in l_(d_(f.get("saga")).get("volets"))} | {(genre, tmdb)}
    if genre == "movie":
        deja |= {("movie", t) for t in _saga(tmdb)}
    ici, items, qui = chez_soi(), [], []
    for x, p in L:
        k = (x["type"], x["tmdb"])
        if k in deja or not ici(*k):
            continue
        deja.add(k)
        x["poster"] = images_loc.affiche(*k) or x["poster"]
        items.append(x)
        if p and p not in qui:
            qui.append(p)
    if not items:
        return vide
    return dict(vide, titre="Des mêmes réalisateurs" if t_(m.get("phrase")).startswith("Des") else "Du même réalisateur", qui=" et ".join(qui[:2]), items=items[:20])


def _court(t, n):
    t = re.sub(r"\s+", " ", t_(t)).strip()
    return t if len(t) <= n else t[:n - 1].rstrip(" ,;:.") + "…"


def resume(pid, enfants, cs_pid=None):
    """Résumé de « Ce soir » pour l'app Raccourcis : la reprise la plus récente et trois idées. Lecture seule ; jamais d'erreur."""
    ok_e = (lambda g, t, ti: not filtre_enfants.refuse(g, t, ti)) if enfants else (lambda g, t, ti: True)
    lien = lambda x: "/#fiche/%s/%d" % (x["type"], x["tmdb"])
    rep = None
    for x in accueil.reprises(pid, enfants):
        x = d_(x)
        if x.get("type") in ("movie", "tv") and isinstance(x.get("tmdb"), int) and t_(x.get("titre")) and ok_e(x["type"], x["tmdb"], x["titre"]):
            rep = {"type": x["type"], "tmdb": x["tmdb"], "titre": _court(x["titre"], 60), "ligne": _court(x.get("ligne"), 40), "lien": lien(x)}
            break
    c = ce_soir(cs_pid or pid, enfants)
    g = next((y for y in c["groupes"] if y["id"] == c["defaut"]), c["groupes"][0] if c["groupes"] else None)
    idees = []
    if g:
        ids = [y["id"] for y in c["creneaux"]]
        for cr in (["deux_heures"] if "deux_heures" in ids else []) + ids:
            for x in l_(g["titres"].get(cr)):
                if len(idees) < 3 and (not rep or (x["type"], x["tmdb"]) != (rep["type"], rep["tmdb"])) and ok_e(x["type"], x["tmdb"], x["titre"]) \
                        and all((x["type"], x["tmdb"]) != (y["type"], y["tmdb"]) for y in idees):
                    idees.append({"type": x["type"], "tmdb": x["tmdb"], "titre": _court(x["titre"], 60), "raison": _court(x.get("raison"), 70), "lien": lien(x)})
            if len(idees) >= 3:
                break
    bouts = (["Reprendre : %s%s." % (rep["titre"], " (%s)" % rep["ligne"] if rep["ligne"] else "")] if rep else []) \
        + (["Ce soir : %s." % ", ".join(y["titre"] for y in idees)] if idees else [])
    return {"ok": True, "texte": " ".join(bouts) or "Rien de prêt pour ce soir.", "reprendre": rep, "idees": idees, "lien": "/#ce-soir", "maj": c.get("maj") or 0}


def route(h, meth, chemin):
    if chemin not in ("/w/ce-soir", "/w/meme-realisateur", "/w/ce-soir/resume") or meth != "GET":
        return False
    if not h.exiger_web():
        return True
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
    try:
        if chemin == "/w/ce-soir":
            F = sys.modules.get("foyer")
            enf = filtre_enfants.actif(h)
            v = ce_soir("enfants" if enf else t_(F.qui() if F else "") or "parent", enf)
        elif chemin == "/w/ce-soir/resume":                         # idees-vague2-b : même profil que /w/accueil (Reprendre) et /w/ce-soir
            F = sys.modules.get("foyer")
            enf, pid = filtre_enfants.actif(h), t_(F.qui() if F else "") or "parent"
            v = resume("enfants" if enf and pid == "parent" else pid, enf, "enfants" if enf else pid)
        else:
            t = q.get("tmdb", "")
            ok = re.fullmatch(r"[1-9]\d{0,8}", t) and q.get("type") in ("movie", "tv")
            v = meme_realisateur(q["type"], int(t)) if ok else {"ok": True, "titre": "", "qui": "", "items": []}
    except Exception as e:                                       # jamais d'erreur à l'écran : l'entrée dit que ce n'est pas prêt, le rayon manque
        print("ce_soir : %s" % type(e).__name__, flush=True)
        v = {"ok": True, "enfants": True, "maj": 0, "defaut": None, "creneaux": [], "groupes": []} if chemin == "/w/ce-soir" else \
            {"ok": True, "texte": "Pas lisible pour l'instant.", "reprendre": None, "idees": [], "lien": "/#ce-soir", "maj": 0} if chemin == "/w/ce-soir/resume" else \
            {"ok": True, "titre": "", "qui": "", "items": []}
    h.envoyer(200, v)
    return True
