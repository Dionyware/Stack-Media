#!/usr/bin/env python3
"""bazarr-synchro-lot.py : relance, par petits lots etales, la synchronisation Bazarr (« Synchroniser ») des sous-titres FR signales
« desynchro » par le controle d'integrite (config/integrite/etat.json). 22/12/2026, decision de jmorin (« go pour tout »).

Pour chaque sous-titre : copie du .srt d'origine dans sauvegardes/20261222-lots-audit/srt/ (retour arriere), mesure de l'instant du
dernier sous-titre avant / apres, appel PATCH /api/subtitles?action=sync (ffsubsync, reglages Bazarr : decalage max 60 s, cadence,
gss). Un sous-titre n'est tente qu'une fois (resultat « corrige » / « inchange » / « echec » dans config/integrite/synchro-lot.json).
Pas de recherche indexeur, pas de telechargement : lecture locale de l'audio et ecriture du .srt a cote du film.
vague-20261227 (home-cinema-st, point 4) : « 82/82 inchange » venait de deux defauts, mesures en lecture seule le 27/12 sur les 102
tentatives : (1) le PATCH rend la main AVANT que Bazarr (ffsubsync en file) reecrive le .srt : les 99 .srt encore presents ont ete
reecrits 2 a 72 s APRES la mesure « apres » ; relus le 27/12 : 30 ne sont plus signales, 32 reecrits mais encore signales, 37
identiques octet pour octet a la copie ; (2) depuis le 24/12 le controle ecrit la duree en 1:55:00, que l'ancienne expression ne lisait
plus (duree None pour 67 tentatives) : « corrige » etait impossible. Desormais : attente de la reecriture (fichier stable), duree lue
dans les deux formats, etats corrige / insuffisant (reecrit, encore apres la fin) / inchange (identique) / echec, empreinte et nombre de
tentatives notes ; une relance seulement si le .srt a change depuis (autre sous-titre pose), au plus MAX_TENTATIVES ; les signalements
« s'arrete a N % » ne sont plus envoyes (un recalage ne comble pas un manque). --remesurer reclasse les tentatives deja faites en relisant
les .srt (aucun appel). Le controle d'integrite dit « deja tente » au lieu de « un recalage est tente la nuit ».
usage : python3 -I bazarr-synchro-lot.py --etat | --simuler [--n N] | --appliquer [--n N] | --remesurer [--simuler] | --retour
  --appliquer : N sous-titres (defaut 15) puis arret ; minuterie media-bazarr-synchro-lot.timer (une fois par nuit).
  --remesurer : relit les .srt deja tentes et corrige leur etat (lecture locale seulement, aucun appel a Bazarr / Radarr / Sonarr).
  --retour    : remet tous les .srt sauvegardes a leur place (et efface l'etat)."""
import glob, hashlib, importlib.util, json, os, re, shutil, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib_commun as lc

PILE = "/srv/media-stack"
ETAT_INTEG = PILE + "/config/integrite/etat.json"
ETAT = PILE + "/config/integrite/synchro-lot.json"
SAUV = PILE + "/sauvegardes/20261222-lots-audit/srt"
BAZARR = "http://127.0.0.1:6767"
PAUSE = 30   # s entre deux synchronisations
# vague-20261227 : attente de la reecriture par Bazarr (observe : 2 a 72 s apres la reponse du PATCH)
ATTENTE_MAX = 180     # s au plus apres la reponse
ATTENTE_PAS = 2       # s entre deux regards sur le fichier
STABLE_S = 15         # s sans changement (taille, date) apres la reecriture avant de mesurer
MAX_TENTATIVES = 2    # par sous-titre ; la 2e seulement si le .srt a change depuis la 1re (autre sous-titre pose)
SEUIL_FIN_ST = 30     # s, meme seuil que integrite-biblio.py
A_RELANCER = ("inchange", "insuffisant", "echec")

def env(nom):
    v = lc.env(nom, fichiers=("apps.env",))   # lib_commun (audit 22/12, migration progressive)
    if not v:
        sys.exit("cle absente")
    return v

def http(base, cle, chemin, methode="GET", entete="X-API-KEY", delai=900):
    r = urllib.request.Request(base + chemin, method=methode, headers={entete: cle})
    with urllib.request.urlopen(r, timeout=delai) as f:
        b = f.read()
    return json.loads(b) if b.strip() else None

def hote(p):   # chemins-conteneur-hote-20261229 : chemin_lisible = lisible aussi sans le lien /data/library de la station (série du Trident déplacée)
    return lc.chemin_lisible(p.replace("/data/trident/films", "/srv/media/trident/Films").replace("/data/trident/series", "/srv/media/trident/Séries").replace("/data/library", "/srv/media/library"))

def fin_srt():
    sp = importlib.util.spec_from_file_location("integ", PILE + "/scripts/integrite-biblio.py")
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m.fin_srt

def duree_de(texte):
    """vague-20261227 : duree de la video (s) lue dans le texte du controle : 1:55:00 / 41:32 (depuis le 24/12), 1 h 55 / 52 min (avant)."""
    m = re.search(r"pour une vid.o de (\d+):(\d\d):(\d\d)\b", texte or "")
    if m: return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    m = re.search(r"pour une vid.o de (\d+):(\d\d)\b", texte or "")
    if m: return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r"pour une vid.o de (\d+) h (\d+)", texte or "")
    if m: return int(m.group(1)) * 3600 + int(m.group(2)) * 60
    m = re.search(r"pour une vid.o de (\d+) min", texte or "")
    return int(m.group(1)) * 60 if m else None

def empreinte(chemin):
    try:
        with open(chemin, "rb") as f: return hashlib.sha256(f.read()).hexdigest()
    except OSError: return None

def signature(chemin):
    try: st = os.stat(chemin); return (st.st_mtime_ns, st.st_size)
    except OSError: return None

def attendre_reecriture(chemin, sig_avant):
    """vague-20261227 : Bazarr repond au PATCH avant d'ecrire. Attend que le fichier change (date ou taille) puis reste stable
    STABLE_S secondes, au plus ATTENTE_MAX. -> secondes attendues (le fichier peut n'avoir jamais change)."""
    t0 = time.time(); vu, depuis = sig_avant, None
    while time.time() - t0 < ATTENTE_MAX:
        time.sleep(ATTENTE_PAS)
        s = signature(chemin)
        if s != vu: vu, depuis = s, time.time()
        elif depuis is not None and s != sig_avant and time.time() - depuis >= STABLE_S: break
    return round(time.time() - t0, 1)

def classer(res, avant_h, apres_h, apres, duree):
    """-> etat : echec (appel refuse), inchange (fichier identique), corrige (finit avant la fin de la video + seuil), insuffisant
    (reecrit mais finit encore apres), recale-non-mesure (reecrit, duree de la video inconnue)."""
    if res != "ok": return "echec"
    if apres_h is None or apres_h == avant_h: return "inchange"
    if apres is None or not duree: return "recale-non-mesure"
    return "corrige" if apres <= duree + SEUIL_FIN_ST else "insuffisant"

def liste():
    d = json.load(open(ETAT_INTEG))["res"]
    out = []
    for cle, v in d.items():
        for p in v.get("pb", []):
            # vague-20261227 : seulement « dernier sous-titre a ... pour une video de ... » ; « s'arrete a N % » (sous-titre d'un seul CD,
            # d'une autre version) n'est pas un decalage : un recalage ne comble pas la partie manquante.
            if p["cat"] == "desynchro" and "dernier sous-titre" in p.get("texte", ""):
                nom = p.get("fichier_st") or p["texte"].split(" : ")[0]
                out.append({"cle": cle, "type": v["type"], "chemin": v["chemin"], "fin_nom": nom, "titre": v["titre"], "texte": p["texte"]})
                break
    return out

def a_relancer(x, e):
    """vague-20261227 : deja tente -> relance seulement si le .srt a change depuis la derniere tentative (empreinte notee), au plus
    MAX_TENTATIVES. Les anciennes tentatives sans empreinte ne sont pas relancees (--remesurer les reclasse)."""
    if not e or e.get("etat") not in A_RELANCER or e.get("tentatives", 1) >= MAX_TENTATIVES or not e.get("empreinte_apres"):
        return False
    h = e.get("srt")
    return bool(h) and os.path.basename(h).endswith(x["fin_nom"]) and empreinte(h) not in (None, e["empreinte_apres"])

def charger():
    try: return json.load(open(ETAT))
    except (OSError, ValueError): return {}

def sauver(e):
    tmp = ETAT + ".tmp"; json.dump(e, open(tmp, "w"), ensure_ascii=False, indent=1); os.replace(tmp, ETAT)

def resoudre(x, kb, kr, ks, cache):
    """-> (type_bazarr, id_media, chemin_srt_bazarr) ou None."""
    if x["type"] == "movie":
        if "m" not in cache:
            cache["m"] = {m["movieFile"]["id"]: m["id"] for m in http("http://127.0.0.1:7878/api/v3", kr, "/movie", entete="X-Api-Key") if m.get("movieFile")}
        mid = cache["m"].get(int(x["cle"][2:]))
        if not mid: return None
        b = http(BAZARR, kb, f"/api/movies?radarrid%5B%5D={mid}")["data"]
        typ = "movie"
    else:
        eps = http("http://127.0.0.1:8989/api/v3", ks, f"/episode?episodeFileId={int(x['cle'][2:])}", entete="X-Api-Key")
        if not eps: return None
        mid = eps[0]["id"]
        b = http(BAZARR, kb, f"/api/episodes?episodeid%5B%5D={mid}")["data"]
        typ = "episode"
    if not b: return None
    for s in b[0].get("subtitles", []):
        if s.get("path") and s["path"].endswith(x["fin_nom"]) and s.get("code2") == "fr" and not s.get("forced"):
            return typ, mid, s["path"], bool(s.get("hi"))
    return None

def passage(simuler, n):
    kb, kr, ks = env("BAZARR_API_KEY"), env("RADARR_API_KEY"), env("SONARR_API_KEY")
    etat = charger(); fin = fin_srt(); cache = {}
    att = [x for x in liste() if x["cle"] not in etat or a_relancer(x, etat[x["cle"]])]
    print(f"{len(att)} sous-titres a traiter, {len(etat)} deja tentes")
    faits = 0
    for x in att:
        if faits >= n: break
        try: r = resoudre(x, kb, kr, ks, cache)
        except Exception as ex: r = None; print("  resolution impossible", x["cle"], type(ex).__name__)
        if not r:
            if not simuler and x["cle"] not in etat: etat[x["cle"]] = {"etat": "introuvable", "date": time.strftime("%F %T"), "titre": x["titre"]}; sauver(etat)
            print(f"  {x['cle']} {x['titre']} : sous-titre introuvable dans Bazarr (fichier change depuis le controle ?)"); continue
        typ, mid, srt, hi = r; h = hote(srt)
        avant = fin(h)
        print(f"  {x['cle']} {x['titre']} : {os.path.basename(srt)[-40:]} dernier ST a {avant and round(avant)} s" + ("  [simulation]" if simuler else ""))
        faits += 1
        if simuler: continue
        prec = etat.get(x["cle"]) or {}
        n_t = prec.get("tentatives", 1) + 1 if prec.get("etat") in A_RELANCER else 1
        os.makedirs(SAUV, exist_ok=True)
        # vague-20261227 : la copie de la 1re tentative (l'original) n'est jamais ecrasee ; --retour remet celle-la
        copie = f"{SAUV}/{x['cle'].replace(':', '')}-{os.path.basename(srt)}" + ("" if n_t == 1 else f".t{n_t}")
        shutil.copy2(h, copie)
        avant_h, sig = empreinte(h), signature(h)
        q = urllib.parse.urlencode({"action": "sync", "language": "fr", "path": srt, "type": typ, "id": mid, "forced": "False", "hi": str(hi)})
        try:
            http(BAZARR, kb, "/api/subtitles?" + q, "PATCH"); res = "ok"
        except urllib.error.HTTPError as ex: res = f"HTTP {ex.code}"
        except Exception as ex: res = type(ex).__name__
        attente = attendre_reecriture(h, sig) if res == "ok" else 0
        apres, apres_h = fin(h), empreinte(h)
        duree = duree_de(x["texte"])
        e = {"etat": classer(res, avant_h, apres_h, apres, duree), "res": res, "avant": avant and round(avant), "apres": apres and round(apres),
             "duree": duree, "srt": h, "copie": prec.get("copie") or copie, "date": time.strftime("%F %T"), "titre": x["titre"],
             "tentatives": n_t, "empreinte_avant": avant_h, "empreinte_apres": apres_h, "attente_s": attente}
        if n_t > 1: e["copie_tentative"] = copie; e["premiere"] = prec.get("date")
        etat[x["cle"]] = e
        sauver(etat); print("    ->", e["etat"], res, "apres", apres and round(apres), "s", f"(attente {attente} s, tentative {n_t})")
        time.sleep(PAUSE)

def bilan():
    e = charger(); tot = len(liste()); c = {}
    for v in e.values(): c[v["etat"]] = c.get(v["etat"], 0) + 1
    print(f"{tot} sous-titres signales ; tentes {len(e)} ; restants {tot - len(e)} ; resultats {c}")

def remesurer(simuler):
    """vague-20261227 : reclasse les tentatives deja faites en relisant les .srt (la mesure d'avant le 27/12 etait prise avant la reecriture
    par Bazarr). Lecture locale seulement : aucun appel a Bazarr, Radarr ou Sonarr. Duree : celle notee, sinon le texte du controle."""
    e = charger(); fin = fin_srt(); c = {}
    try: textes = {x["cle"]: x["texte"] for x in liste()}
    except (OSError, ValueError, KeyError): textes = {}
    for k, v in e.items():
        if v.get("etat") not in A_RELANCER + ("recale-non-mesure",) or not v.get("srt") or v.get("res") != "ok": continue
        h = v["srt"]
        if not os.path.exists(h): continue
        ref = empreinte(v["copie"]) if v.get("copie") and os.path.exists(v["copie"]) else v.get("empreinte_avant")
        if ref is None: continue
        apres, apres_h = fin(h), empreinte(h)
        duree = v.get("duree") or duree_de(textes.get(k, ""))
        nouv = classer("ok", ref, apres_h, apres, duree)
        c[(v["etat"], nouv)] = c.get((v["etat"], nouv), 0) + 1
        if simuler: continue
        v.update({"etat_avant": v["etat"], "etat": nouv, "apres": apres and round(apres), "duree": duree, "empreinte_apres": apres_h,
                  "remesure": time.strftime("%F %T")})
        v.setdefault("tentatives", 1)
    if not simuler: sauver(e)
    print("remesure" + (" [simulation]" if simuler else "") + " :", ", ".join(f"{a} -> {b} : {n}" for (a, b), n in sorted(c.items())) or "rien")

def retour():
    e = charger(); n = 0
    for k, v in e.items():
        if v.get("copie") and os.path.exists(v["copie"]):
            shutil.copy2(v["copie"], v["srt"]); n += 1
    os.replace(ETAT, ETAT + ".retour-" + time.strftime("%Y%m%d-%H%M%S")) if os.path.exists(ETAT) else None
    print(n, ".srt remis")

if __name__ == "__main__":
    a = sys.argv[1:]
    try: os.nice(15)
    except OSError: pass
    n = int(a[a.index("--n") + 1]) if "--n" in a else 15
    if "--etat" in a: bilan()
    elif "--remesurer" in a: remesurer("--simuler" in a)
    elif "--simuler" in a: passage(True, n)
    elif "--appliquer" in a: passage(False, n); bilan()
    elif "--retour" in a: retour()
    else: print(__doc__)
