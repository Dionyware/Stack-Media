#!/usr/bin/env python3
"""relais-nettoyage-20261229 : le relais media-lingarr-relais nettoie la réponse du modèle avant de la rendre à Lingarr.

HORS LIGNE : faux Ollama (petit serveur HTTP sur 127.0.0.1, port libre) et relais chargé DANS l'essai, à l'écoute sur 127.0.0.1 (port
libre), sondes du GPU remplacées, journal dans un dossier temporaire. Rien ne part vers le vrai relais (11435), le vrai Ollama ni le GPU.
Les répliques viennent de cas réels du cache de Lingarr (29/12) ; les noms propres et les titres sont inventés.
Vérifie :
  A. les deux défauts réels : résidu de raisonnement « …soulageme</think>{ » devant la bonne traduction ; texte entre accolades
     (« {j'épargne} la vie » que pysubs2 effacerait à l'enregistrement par Bazarr) ;
  B. règle du raisonnement : bloc complet retiré, balise orpheline + structure JSON = tout ce qui précède est coupé, doute = balise seule
     retirée, crochets des bruitages (« [RIRES] ») jamais touchés ;
  C. balises de style ASS gardées quand la source en avait, retirées quand le modèle les invente ;
  D. réponse saine rendue à l'octet près, lot de 40 répliques (positions et nombre conservés), JSON coupé laissé tel quel ;
  E. flux toujours refusé (400, rien n'est demandé au modèle), route native /api/chat, mode texte simple (sans schéma) ;
  F. nettoyage désactivé par LINGARR_RELAIS_NETTOYAGE=0, erreur du nettoyage = réponse d'origine, journal = compteurs sans texte.
Lancer : python3 -I scripts/tests/lingarr-relais-nettoyage-test.py   (code 0 = tout vert)
         LINGARR_RELAIS_FICHIER=<autre media-lingarr-relais.py> pour essayer une autre version du relais (ex. celle en service)."""
import http.server, importlib.util, json, os, shutil, sys, tempfile, threading, urllib.error, urllib.request

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FICHIER = os.environ.get("LINGARR_RELAIS_FICHIER") or os.path.join(ICI, "media-lingarr-relais.py")
TMP = tempfile.mkdtemp(prefix="relais-nettoyage-")
ok = ko = 0


def verif(nom, c, detail=""):
    global ok, ko
    ok, ko = (ok + 1, ko) if c else (ok, ko + 1)
    print(("ok    " if c else "ÉCHEC ") + nom + ("" if c else "   %s" % (str(detail)[:500],)), flush=True)


# ------------------------------------------------------------------------------------------------------------------ faux Ollama
FAUX = {"contenu": "", "appels": 0, "corps": None}


class FauxOllama(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _rendre(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._rendre({"models": []})                       # /api/ps : rien en mémoire

    def do_POST(self):
        FAUX["appels"] += 1
        FAUX["corps"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        base = {"model": "essai", "done": True, "done_reason": "stop", "load_duration": 0, "prompt_eval_count": 10, "eval_count": 20}
        if self.path == "/api/generate":
            return self._rendre(dict(base, response=FAUX["contenu"]))
        return self._rendre(dict(base, message={"role": "assistant", "content": FAUX["contenu"]}))


faux = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxOllama)
threading.Thread(target=faux.serve_forever, daemon=True).start()


def charger(nom, nettoyage=None):
    """Charge le relais sous un nom de module, avec son propre dossier de journal, et le met à l'écoute sur un port libre."""
    os.environ.update({"LINGARR_RELAIS_OLLAMA": "http://127.0.0.1:%d" % faux.server_address[1], "LINGARR_RELAIS_CLIENT": "127.0.0.1",
                       "LINGARR_RELAIS_ECOUTE": "127.0.0.1:0", "LINGARR_RELAIS_COMFY": "127.0.0.1:1",
                       "LINGARR_RELAIS_MESURES": os.path.join(TMP, nom)})
    os.environ.pop("LINGARR_RELAIS_NETTOYAGE", None)
    if nettoyage is not None:
        os.environ["LINGARR_RELAIS_NETTOYAGE"] = nettoyage
    os.makedirs(os.path.join(TMP, nom))
    sp = importlib.util.spec_from_file_location(nom, FICHIER)
    R = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(R)
    R.lire_sys = lambda n: {"mem_info_vram_total": 24 * 2**30, "mem_info_vram_used": 0, "gpu_busy_percent": 0}.get(n)   # carte libre, fausse
    srv = R.Serveur(("127.0.0.1", 0), R.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return R, "http://127.0.0.1:%d" % srv.server_address[1]


SCHEMA = {"type": "json_schema", "json_schema": {"name": "batch_translation_response", "strict": True, "schema": {
    "type": "object", "properties": {"translations": {"type": "array", "items": {"type": "object", "properties": {
        "position": {"type": "integer", "description": "Position number of the subtitle item"}, "line": {"type": "string"}},
        "required": ["position", "line"], "additionalProperties": False}}}, "required": ["translations"], "additionalProperties": False}}}


def poster(base, chemin, corps):
    req = urllib.request.Request(base + chemin, json.dumps(corps).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def lot(base, sources, reponse, schema=True):
    """Demande par lot comme Lingarr 1.5.0 (fournisseur localai, sortie structurée) ; « reponse » = ce que rend le faux modèle.
    -> contenu rendu par le relais (texte)."""
    FAUX["contenu"] = reponse if isinstance(reponse, str) else json.dumps(reponse, ensure_ascii=False)
    corps = {"model": "peu-importe", "messages": [
        {"role": "system", "content": "Translate these subtitles from English to French."},
        {"role": "user", "content": json.dumps([{"position": p, "line": s} for p, s in sources], ensure_ascii=False)}],
        "stream": False}
    if schema:
        corps["response_format"] = SCHEMA
    code, d = poster(base, "/v1/chat/completions", corps)
    return d["choices"][0]["message"]["content"] if code == 200 else "HTTP %s" % code


def lignes(contenu):
    try:
        return [(x["position"], x["line"]) for x in json.loads(contenu)["translations"]]
    except (ValueError, KeyError, TypeError) as e:
        return "illisible (%s) : %r" % (type(e).__name__, contenu[:200])


def une(base, source, cible):
    r = lignes(lot(base, [(7, source)], {"translations": [{"position": 7, "line": cible}]}))
    return r[0][1] if isinstance(r, list) and len(r) == 1 and r[0][0] == 7 else r


def journal(nom):
    try:
        return open(os.path.join(TMP, nom, "relais.log"), encoding="utf-8").read()
    except OSError:
        return ""


try:
    R, B = charger("relais_essai")

    # ---------------------------------------------------------------------------------------------- A. les deux défauts réels
    r = une(B, "I must say, it's a relief\nto see you again.",
            "Je dois dire que c'est un soulageme</think>{Je dois dire, quel soulagement\nde vous revoir.")
    verif("A1 résidu de raisonnement « …soulageme</think>{ » : seule la bonne traduction reste", r == "Je dois dire, quel soulagement\nde vous revoir.", r)
    r = une(B, "If you become my wife,\nI'll spare Corvin's life.", "Si vous devenez ma femme,\n{j'épargne} la vie à Corvin.")
    verif("A2 « {j'épargne} la vie » : le texte reste, les accolades partent", r == "Si vous devenez ma femme,\nj'épargne la vie à Corvin.", r)

    # ---------------------------------------------------------------------------------------------- B. règle du raisonnement
    r = une(B, "Good evening.", "<think>The user wants a translation of 'Good evening'.</think>Bonsoir.")
    verif("B1 bloc <think>…</think> complet retiré", r == "Bonsoir.", r)
    r = une(B, "Good evening.", "<think>\nHmm, soir ou soirée ?\n</think>\n\nBonsoir.")
    verif("B2 bloc sur plusieurs lignes retiré, sans ligne vide laissée", r == "Bonsoir.", r)
    r = une(B, "Goodbye. See you.", "Au revoir.</think> À bientôt.")
    verif("B3 doute (balise orpheline sans structure JSON) : la balise seule part, rien n'est coupé", r == "Au revoir. À bientôt.", r)
    r = une(B, "Goodbye.", "Au revoir.</think>")
    verif("B4 balise orpheline en fin de réplique : la réplique reste", r == "Au revoir.", r)
    r = une(B, "[LAUGHTER]", "[RIR</think>[RIRES]")
    verif("B5 bruitage entre crochets après la balise : les crochets restent", r in ("[RIR [RIRES]", "[RIRES]"), r)
    r = une(B, "Come in.", "Entr</think>{\"translations\": [{\"position\": 7, \"line\": \"Entrez.\"}]}")
    verif("B6 reprise complète du JSON logée dans la chaîne : seule la réplique reste", r == "Entrez.", r)
    r = une(B, "Come in.", "Entr</think>[{ Entrez.")
    verif("B7 crochet et accolade de structure après la balise retirés", r == "Entrez.", r)
    c = lot(B, [(1, "Come in.")], "<think>Short line.</think>\n" + json.dumps({"translations": [{"position": 1, "line": "Entrez."}]}))
    verif("B8 raisonnement DEVANT le JSON : le JSON seul est rendu, lisible", lignes(c) == [(1, "Entrez.")], c)
    c = lot(B, [(1, "Come in.")], "Entr</think>" + json.dumps({"translations": [{"position": 1, "line": "Entrez."}]}))
    verif("B9 reste coupé + </think> devant le JSON : le JSON seul est rendu", lignes(c) == [(1, "Entrez.")], c)
    r = une(B, "I think so.", "Je <think> le crois.")
    verif("B10 balise ouvrante orpheline : la balise seule part", r == "Je le crois.", r)

    # ---------------------------------------------------------------------------------------------- C. balises de style ASS
    src = "{\\an8}Hello {\\i1}there{\\i0}"
    saine = json.dumps({"translations": [{"position": 3, "line": "{\\an8}Bonjour {\\i1}vous{\\i0}"}]}, ensure_ascii=False)
    c = lot(B, [(3, src)], saine)
    verif("C1 balises ASS de la source gardées intactes (réponse rendue à l'octet près)", c == saine, c)
    r = lignes(lot(B, [(3, src)], {"translations": [{"position": 3, "line": "{\\an8}{Bonjour} {\\i1}vous{\\i0} {\\b0}"}]}))
    verif("C2 source avec ASS : accolades de texte retirées, {\\an8} {\\i1} {\\i0} {\\b0} intactes",
          r == [(3, "{\\an8}Bonjour {\\i1}vous{\\i0} {\\b0}")], r)
    r = une(B, "Hello there", "{\\i1}Bonjour{\\i0} vous")
    verif("C3 source SANS balise : balise ASS inventée par le modèle retirée en entier (pas de « \\i1 » dans le texte)", r == "Bonjour vous", r)
    r = une(B, "Hello there", "{\\an8}")
    verif("C4 une réplique n'est jamais vidée par le nettoyage (rendue telle quelle)", r == "{\\an8}", r)

    # ---------------------------------------------------------------------------------------------- D. réponse saine, lots
    sain = ('{ "translations" : [ {"position": 0, "line": "[RIRES]"},\n {"position":1,"line":"<i>Tu viens ?</i>\\nJ\\u0027arrive."},'
            '{"position":2,"line":"- Non.\\n- Si !"}, {"position":3,"line":"« Trésor de la flamme » (1979) ♪"} ] }')
    c = lot(B, [(0, "[LAUGHTER]"), (1, "<i>Coming?</i>\nOn my way."), (2, "- No.\n- Yes!"), (3, "\"Treasure of the Flame\" (1979) ♪")], sain)
    verif("D1 réponse saine rendue à l'octet près (espaces, échappements, crochets, <i>, retours à la ligne)", c == sain, c)
    srcs = [(i, "Line number %d." % i) for i in range(40)]
    rep = [{"position": i, "line": "Réplique numéro %d." % i} for i in range(40)]
    rep[12]["line"] = "{Réplique} numéro 12."
    rep[31]["line"] = "Répliq</think>{Réplique numéro 31."
    r = lignes(lot(B, srcs, {"translations": rep}))
    verif("D2 lot de 40 : 40 répliques rendues, mêmes positions, dans l'ordre", isinstance(r, list) and [p for p, _ in r] == list(range(40)), r)
    verif("D3 lot de 40 : les deux répliques fautives corrigées, les 38 autres identiques",
          isinstance(r, list) and [l for _, l in r] == ["Réplique numéro %d." % i for i in range(40)], r)
    coupe = '{"translations":[{"position":0,"line":"{Bonjour} à'
    c = lot(B, [(0, "Hello to")], coupe)
    verif("D4 JSON coupé (réponse trop longue) : rendu tel quel, rien n'est « réparé » à l'aveugle", c == coupe, c)
    tableau = json.dumps([{"position": 4, "line": "{Oui}, capitaine."}], ensure_ascii=False)
    c = lot(B, [(4, "Yes, captain.")], tableau, schema=False)
    verif("D5 tableau JSON demandé par la consigne (sans schéma) : nettoyé, toujours un tableau",
          json.loads(c) == [{"position": 4, "line": "Oui, capitaine."}], c)
    vide = json.dumps({"translations": [{"position": 0, "line": ""}]})
    verif("D6 réplique vide laissée vide", lot(B, [(0, "...")], vide) == vide)

    # ---------------------------------------------------------------------------------------------- E. flux, autres routes
    n = FAUX["appels"]
    code, d = poster(B, "/v1/chat/completions", {"messages": [{"role": "user", "content": "Hello"}], "stream": True})
    verif("E1 flux : toujours refusé (400) et rien n'est demandé au modèle", code == 400 and FAUX["appels"] == n, (code, d))
    FAUX["contenu"] = json.dumps({"translations": [{"position": 0, "line": "Bonj</think>{Bonjour."}]})
    code, d = poster(B, "/api/chat", {"messages": [{"role": "user", "content": json.dumps([{"position": 0, "line": "Hello."}])}],
                                      "stream": False, "format": "json"})
    r = lignes((d.get("message") or {}).get("content", "")) if code == 200 else code
    verif("E2 route native /api/chat : même nettoyage", r == [(0, "Bonjour.")], r)
    verif("E3 le relais impose toujours think=false et transmet le format", FAUX["corps"].get("think") is False and FAUX["corps"].get("format") == "json", FAUX["corps"])
    FAUX["contenu"] = "Bonj</think>{Bonjour, {capitaine}."
    code, d = poster(B, "/v1/chat/completions", {"messages": [{"role": "system", "content": "Translate."}, {"role": "user", "content": "Hello, captain."}]})
    r = d["choices"][0]["message"]["content"] if code == 200 else code
    verif("E4 traduction ligne à ligne (texte simple, sans schéma) : même nettoyage", r == "Bonjour, capitaine.", r)
    FAUX["contenu"] = "Bonjour, capitaine."
    code, d = poster(B, "/v1/chat/completions", {"messages": [{"role": "user", "content": "Hello, captain."}]})
    verif("E5 texte simple sain inchangé", code == 200 and d["choices"][0]["message"]["content"] == "Bonjour, capitaine.", d)
    FAUX["contenu"] = "Bonj</think>{Bonjour."
    code, d = poster(B, "/api/generate", {"prompt": "Hello.", "stream": False})
    verif("E6 route native /api/generate : même nettoyage", code == 200 and d.get("response") == "Bonjour.", d)

    # ---------------------------------------------------------------------------------------------- F. coupure, panne, journal
    j = journal("relais_essai")
    verif("F1 journal : un compteur par demande, détail des corrections", "nettoyage" in j and "raisonnement" in j and "accolades" in j, j[-600:])
    verif("F2 journal : jamais le texte des répliques", not any(m in j for m in ("Corvin", "soulage", "épargne", "Réplique", "Bonjour", "</think>")), j[-600:])
    verif("F3 journal : demande saine = compteur à zéro", any(l.rstrip().endswith("nettoyage 0") for l in j.splitlines()), j[-600:])

    brut = json.dumps({"translations": [{"position": 7, "line": "Si vous devenez ma femme,\n{j'épargne} la vie à Corvin."}]}, ensure_ascii=False)
    if hasattr(R, "nettoyer_chaine"):
        garde = R.nettoyer_chaine

        def casse(*a, **k):
            raise RuntimeError("panne fabriquée")
        R.nettoyer_chaine = casse
        c = lot(B, [(7, "If you become my wife,\nI'll spare Corvin's life.")], brut)
        R.nettoyer_chaine = garde
        verif("F4 erreur du nettoyage : la réponse d'origine est rendue, à l'octet près", c == brut, c)
        verif("F5 erreur du nettoyage : dite au journal, sans le texte", "nettoyage en erreur" in journal("relais_essai") and "panne fabriquée" not in journal("relais_essai"))
    else:
        verif("F4 erreur du nettoyage : la réponse d'origine est rendue, à l'octet près", False, "pas de fonction nettoyer_chaine dans ce relais")
        verif("F5 erreur du nettoyage : dite au journal, sans le texte", False, "pas de fonction nettoyer_chaine dans ce relais")

    R0, B0 = charger("relais_coupe", nettoyage="0")
    c = lot(B0, [(7, "If you become my wife,\nI'll spare Corvin's life.")], brut)
    verif("F6 LINGARR_RELAIS_NETTOYAGE=0 : réponse rendue telle quelle", c == brut, c)
    sale = json.dumps({"translations": [{"position": 7, "line": "Bonj</think>{Bonjour."}]})
    verif("F7 LINGARR_RELAIS_NETTOYAGE=0 : résidu de raisonnement laissé aussi", lot(B0, [(7, "Hello.")], sale) == sale)
    verif("F8 LINGARR_RELAIS_NETTOYAGE=0 : dit au journal", "nettoyage coupé" in journal("relais_coupe"), journal("relais_coupe")[-300:])
    verif("F9 réglage par défaut : nettoyage actif", getattr(R, "NETTOYAGE", None) is True and getattr(R0, "NETTOYAGE", None) is False)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d vérifications, %d vertes, %d rouges" % (ok + ko, ok, ko))
sys.exit(1 if ko else 0)
