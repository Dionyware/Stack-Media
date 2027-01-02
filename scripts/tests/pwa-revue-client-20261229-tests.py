#!/usr/bin/env python3
"""revue client 29/12/2026 (revue de code de la page, défauts n° 4, 5, 6, 10, 15 et 21). Essais HORS LIGNE, sans navigateur :
1. n° 4, serveur : /paquet.js?v=X et /paquet_suite.js?v=X rendent le paquet d'empreinte X (celui du moment ou l'un des derniers servis), 404 sinon ;
2. n° 4, 10 et 21, service worker (sw.js exécuté sous node, caches, fetch et événements bouchonnés) :
   - installation : page et scripts rangés ensemble, empreinte vérifiée ; un script faux fait échouer l'installation ;
   - script à empreinte : cache d'abord, jamais remplacé par un autre contenu ; contenu d'une autre empreinte servi mais pas rangé ;
   - navigation : la copie de « / » ne change qu'avec tous ses scripts ; anciennes versions retirées après ; 5xx rapide : la copie d'abord ;
   - affiches TMDb / TheTVDB : lues en CORS, seules les 200 rangées ; ancienne copie opaque servie puis revérifiée (retirée ou remplacée) ;
3. n° 5, page.html (chargerVitrine sous node, horloge simulée) : aucune lecture page cachée, reprise au retour sur le reste des 10 min ;
4. n° 6, design.js (boucle « À la une » sous node, horloge simulée) : arrêtée, aucun minuteur et aucune écriture ; reprise sur l'événement ;
5. n° 15, page.html : cssUrl() sur les deux fonds de fiche ; une adresse contenant ') ne sort plus de url().
Usage : PYTHONPATH=<pile>/scripts python3 -I pwa-revue-client-20261229-tests.py [DOSSIER_APP]"""
import hashlib, json, os, re, shutil, subprocess, sys, threading

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0
NODE = shutil.which("node")


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:400]))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        return f.read()


def node(js, nom):
    r = subprocess.run([NODE, "-e", js], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print("  (%s : sortie illisible) %s %s" % (nom, r.stdout[-300:], r.stderr[-600:]))
        return {}


def emp(b):
    return hashlib.sha1(b).hexdigest()[:10]


s, sw, pg, dj = lire("serveur.py"), lire("sw.js"), lire("page.html"), lire("design.js")

# ---------------------------------------------------------------- 1. serveur
print("1. n° 4 : serveur, paquet de l'empreinte demandée")
i = s.index("_PAQ_ANC, _PAQ_ANC_L = {}, threading.Lock()")
bloc = s[i:s.index("\n\n\n", s.index("def paquet_selon(", i))]
COUR = {"p": b"paquet A " * 50, "s": b"suite A " * 50}
G = {"threading": threading, "empreinte": emp, "paquet_scripts": lambda: COUR["p"], "paquet_suite": lambda: COUR["s"]}
exec(bloc, G)
ps = G["paquet_selon"]
pA, sA = COUR["p"], COUR["s"]
verifier("sans ?v= : le paquet du moment", ps("/paquet.js", "") is pA and ps("/paquet_suite.js", "") is sA)
verifier("?v= du moment : le paquet du moment", ps("/paquet.js", emp(pA)) is pA and ps("/paquet_suite.js", emp(sA)) is sA)
verifier("?v= inconnue : None (404)", ps("/paquet.js", "0123456789") is None)
COUR.update(p=b"paquet B " * 50, s=b"suite B " * 50)
verifier("après une mise en service : l'ancienne empreinte rend l'ancien paquet (page ouverte avant)", ps("/paquet_suite.js", emp(sA)) is sA and ps("/paquet.js", emp(pA)) is pA)
verifier("après une mise en service : la nouvelle empreinte rend le nouveau", ps("/paquet.js", emp(COUR["p"])) is COUR["p"])
verifier("jamais le paquet d'une version sous l'empreinte d'une autre", ps("/paquet.js", emp(sA)) is sA and ps("/paquet_suite.js", emp(pA)) is pA)
for k in range(8):
    COUR["p"] = b"paquet %d " % k * 40
    ps("/paquet.js", emp(COUR["p"]))
verifier("mémoire bornée (6 paquets au plus) : le plus ancien part", len(G["_PAQ_ANC"]) <= 6 and ps("/paquet.js", emp(pA)) is None, len(G["_PAQ_ANC"]))
verifier("route : 200 avec le paquet trouvé, 404 sinon, pour les deux paquets",
         'if chemin == "/paquet.js" or chemin == "/paquet_suite.js":' in s and "pq = paquet_selon(chemin," in s
         and 'self.envoyer(200, pq, ct) if pq is not None else self.envoyer(404, {"erreur": "inconnu"})' in s
         and 'return self.envoyer(200, paquet_scripts(), ct)' not in s)

# ---------------------------------------------------------------- 2. service worker
print("2. n° 4, 10 et 21 : service worker (node)")
SA, SB, PROF = "/* paquet A */ var a = 1;\n" * 20, "/* paquet B */ var b = 2;\n" * 20, "var profils = 1;\n"
VA, VB, VP = emp(SA.encode()), emp(SB.encode()), emp(PROF.encode())


def page(v, vs):
    return '<!doctype html><script src="/profils.js?v=%s"></script><script src="/paquet.js?v=%s"></script><script>s.src="/paquet_suite.js?v=%s";</script>' % (VP, v, vs)


if NODE:
    corps_sw = sw[:sw.index("// push-20261225")]
    banc = r"""
const ORIG = "https://app.exemple";
const location = { origin: ORIG };
const abs = u => new URL(typeof u === "string" ? u : u.url, ORIG).href;
const MAGASIN = new Map();
class Cache { constructor() { this.m = new Map(); }
  async match(r) { const x = this.m.get(abs(r)); return x ? x.clone() : undefined; }
  async put(r, rep) { if (rep.type !== "opaque" && rep.bodyUsed) throw new Error("corps lu"); this.m.set(abs(r), rep.type === "opaque" ? rep : rep.clone()); }
  async delete(r) { return this.m.delete(abs(r)); }
  async keys() { return [...this.m.keys()].map(url => ({ url })); }
  async addAll(us) { for (const u of us) { const rep = await fetch(u); if (!rep.ok) throw new Error("addAll " + u); await this.put(u, rep); } } }
const caches = { open: async n => { if (!MAGASIN.has(n)) MAGASIN.set(n, new Cache()); return MAGASIN.get(n); },
  keys: async () => [...MAGASIN.keys()], delete: async n => MAGASIN.delete(n),
  match: async r => { for (const c of MAGASIN.values()) { const x = await c.match(r); if (x) return x; } } };
let ROUTES = {}, APPELS = [];
const opaque = () => ({ type: "opaque", ok: false, status: 0, clone() { return this; } });
async function fetch(r, o) { const u = abs(r), mode = (o && o.mode) || (typeof r === "object" && r.mode) || "cors"; APPELS.push([u, mode]);
  const h = ROUTES[u]; if (!h) throw new TypeError("réseau"); return h(mode); }
const G = {};
const self = { addEventListener: (n, f) => { G[n] = f; }, skipWaiting: async () => {}, clients: { claim: async () => {} }, registration: {} };
%s
const repo = (t, st, ty) => () => new Response(t, { status: st || 200, headers: { "content-type": ty || "text/javascript" } });
async function evenement(url, mode) { const att = []; let rep = null; const e = { request: { url: abs(url), method: "GET", mode: mode || "no-cors" },
  respondWith: p => { rep = p; }, waitUntil: p => { att.push(p); } };
  G.fetch(e); const r = rep ? await rep : null; for (let i = 0; i < att.length; i++) await att[i]; await new Promise(x => setTimeout(x, 5)); for (let i = 0; i < att.length; i++) await att[i]; return r; }
const texte = async r => r ? await r.clone().text() : null;
const D = %s;
(async () => {
  const R = {}; const C = await caches.open(CACHE);
  // installation : page A, ses scripts
  ROUTES = { [ORIG + "/"]: repo(D.pageA, 200, "text/html"), [ORIG + "/manifest.webmanifest"]: repo("{}"), [ORIG + "/icon-192.png"]: repo("png"),
    [ORIG + "/profils.js?v=" + D.VP]: repo(D.PROF), [ORIG + "/paquet.js?v=" + D.VA]: repo(D.SA), [ORIG + "/paquet_suite.js?v=" + D.VA]: repo(D.SA) };
  let att = []; G.install({ waitUntil: p => att.push(p) }); await Promise.all(att);
  R.inst = (await texte(await C.match("/paquet.js?v=" + D.VA))) === D.SA && (await texte(await C.match("/"))) === D.pageA && !!(await C.match("/paquet_suite.js?v=" + D.VA));
  // installation avec un script dont le contenu n'a pas l'empreinte annoncée : échec, rien de mêlé
  MAGASIN.delete(CACHE); ROUTES[ORIG + "/paquet.js?v=" + D.VA] = repo(D.SB);
  let echec = false; att = []; G.install({ waitUntil: p => att.push(p) }); try { await Promise.all(att); } catch (x) { echec = true; }
  const C2 = await caches.open(CACHE);
  R.instFaux = echec && !(await C2.match("/")) && !(await C2.match("/paquet.js?v=" + D.VA));
  // on repart du cache de l'installation réussie
  MAGASIN.set(CACHE, C);
  // le serveur est passé à B mais rend B sous ?v=A : le cache garde A, sans même demander au réseau
  APPELS = []; ROUTES[ORIG + "/paquet.js?v=" + D.VA] = repo(D.SB);
  let r = await evenement("/paquet.js?v=" + D.VA, "no-cors");
  R.figee = (await texte(r)) === D.SA && (await texte(await C.match("/paquet.js?v=" + D.VA))) === D.SA && APPELS.length === 0;
  // absent du cache, contenu d'une autre empreinte : servi à la page, pas rangé
  await C.delete("/paquet.js?v=" + D.VA);
  r = await evenement("/paquet.js?v=" + D.VA, "no-cors");
  R.fauxPasRange = (await texte(r)) === D.SB && !(await C.match("/paquet.js?v=" + D.VA));
  // absent du cache, bon contenu : rangé
  ROUTES[ORIG + "/paquet.js?v=" + D.VA] = repo(D.SA);
  r = await evenement("/paquet.js?v=" + D.VA, "no-cors");
  R.bonRange = (await texte(await C.match("/paquet.js?v=" + D.VA))) === D.SA;
  // 404 (version inconnue du serveur) : pas rangé
  ROUTES[ORIG + "/paquet_suite.js?v=0123456789"] = repo('{"erreur":"inconnu"}', 404, "application/json");
  r = await evenement("/paquet_suite.js?v=0123456789", "no-cors");
  R.p404 = r.status === 404 && !(await C.match("/paquet_suite.js?v=0123456789"));
  // navigation : page B dont le second paquet rend un contenu faux : la copie de « / » reste A et ses scripts restent
  ROUTES[ORIG + "/"] = repo(D.pageB, 200, "text/html"); ROUTES[ORIG + "/paquet.js?v=" + D.VB] = repo(D.SB); ROUTES[ORIG + "/paquet_suite.js?v=" + D.VB] = repo(D.SA);
  r = await evenement("/", "navigate");
  R.navFaux = (await texte(r)) === D.pageB && (await texte(await C.match("/"))) === D.pageA && !!(await C.match("/paquet.js?v=" + D.VA)) && !!(await C.match("/paquet_suite.js?v=" + D.VA));
  // navigation : page B correcte : « / » = B, scripts B rangés, versions A retirées ensuite
  ROUTES[ORIG + "/paquet_suite.js?v=" + D.VB] = repo(D.SB);
  r = await evenement("/", "navigate");
  R.navBon = (await texte(await C.match("/"))) === D.pageB && (await texte(await C.match("/paquet_suite.js?v=" + D.VB))) === D.SB
    && !(await C.match("/paquet.js?v=" + D.VA)) && !(await C.match("/paquet_suite.js?v=" + D.VA)) && !!(await C.match("/profils.js?v=" + D.VP));
  // n° 10 : 502 rapide avec une copie : la copie ; sans copie : le 502
  ROUTES[ORIG + "/"] = repo("porte : serveur absent", 502, "text/plain");
  r = await evenement("/", "navigate");
  R.nav502 = r.status === 200 && (await texte(r)) === D.pageB && (await texte(await C.match("/"))) === D.pageB;
  ROUTES[ORIG + "/"] = repo("indisponible", 503, "text/plain"); await C.delete("/");
  r = await evenement("/", "navigate");
  R.nav503SansCopie = r.status === 503;
  // n° 21 : affiches tierces
  const T = await caches.open(IMG_T), U1 = "https://image.tmdb.org/t/p/w342/a.jpg", U2 = "https://artworks.thetvdb.com/banners/b.jpg", U3 = "https://image.tmdb.org/t/p/w342/c.jpg";
  ROUTES[U1] = m => m === "cors" ? new Response("x", { status: 404 }) : opaque();
  r = await evenement(U1, "no-cors");
  R.t404 = r.status === 404 && !(await T.match(U1));
  ROUTES[U2] = m => m === "cors" ? new Response("img", { status: 200, headers: { "content-type": "image/jpeg" } }) : opaque();
  r = await evenement(U2, "no-cors");
  R.t200 = r.status === 200 && !!(await T.match(U2)) && APPELS.some(([u, m]) => u === U2 && m === "cors");
  APPELS = []; r = await evenement(U2, "no-cors");
  R.tCache = r.status === 200 && APPELS.length === 0;
  await T.put(U1, opaque());                   // copie opaque d'avant, en réalité un 404
  r = await evenement(U1, "no-cors");
  R.tOpaqueRetire = r.type === "opaque" && !(await T.match(U1));
  await T.put(U3, opaque()); ROUTES[U3] = m => m === "cors" ? new Response("img3", { status: 200 }) : opaque();
  r = await evenement(U3, "no-cors");
  const h3 = await T.match(U3);
  R.tOpaqueRemplace = r.type === "opaque" && h3 && h3.type !== "opaque" && (await h3.text()) === "img3";
  const U4 = "https://image.tmdb.org/t/p/w342/d.jpg"; ROUTES[U4] = m => { if (m === "cors") throw new TypeError("CORS refusé"); return opaque(); };
  r = await evenement(U4, "no-cors");
  R.tSansCors = r.type === "opaque" && !(await T.match(U4));
  console.log(JSON.stringify(R));
})().catch(x => { console.log(JSON.stringify({ erreur: String(x && x.stack || x) })); });
""" % (corps_sw, json.dumps({"pageA": page(VA, VA), "pageB": page(VB, VB), "SA": SA, "SB": SB, "PROF": PROF, "VA": VA, "VB": VB, "VP": VP}))
    R = node(banc, "service worker")
    if R.get("erreur"):
        print("  " + R["erreur"][:800])
    for cle, nom in (("inst", "installation : page et scripts rangés ensemble"),
                     ("instFaux", "installation : un script d'une autre empreinte fait échouer l'installation (rien de mêlé)"),
                     ("figee", "n° 4 : script à empreinte servi du cache, jamais remplacé par le contenu neuf (aucune requête)"),
                     ("fauxPasRange", "n° 4 : contenu d'une autre empreinte servi mais pas rangé"),
                     ("bonRange", "n° 4 : bon contenu rangé"),
                     ("p404", "n° 4 : 404 du serveur (version inconnue) jamais rangé"),
                     ("navFaux", "n° 4 : navigation, script faux : la copie de « / » et ses scripts restent ceux d'avant"),
                     ("navBon", "n° 4 : navigation, page neuve : « / » et ses scripts ensemble, anciennes versions retirées après"),
                     ("nav502", "n° 10 : 502 rapide alors qu'une copie existe : la copie"),
                     ("nav503SansCopie", "n° 10 : 503 sans copie : le 503"),
                     ("t404", "n° 21 : affiche 404 : rendue, pas rangée"),
                     ("t200", "n° 21 : affiche 200 lue en CORS : rangée"),
                     ("tCache", "n° 21 : affiche rangée : cache d'abord, sans réseau"),
                     ("tOpaqueRetire", "n° 21 : ancienne copie opaque servie une fois, revérifiée, retirée (404)"),
                     ("tOpaqueRemplace", "n° 21 : ancienne copie opaque revérifiée, remplacée par la 200"),
                     ("tSansCors", "n° 21 : CORS refusé : la requête telle quelle, rien de rangé")):
        verifier(nom, R.get(cle) is True, R)
    q = subprocess.run([NODE, "--check", os.path.join(APP, "sw.js")], capture_output=True, text=True)
    verifier("sw.js : syntaxe (node --check)", q.returncode == 0, q.stderr)
else:
    print("  (node absent : service worker non vérifié)")
    KO += 1
verifier("sw.js : le serveur garde la main sur le nom du cache (une seule constante CACHE)", len(re.findall(r'^const CACHE = "demandes-v\d+"', sw, re.M)) == 1)
verifier("sw.js : plus aucune réponse opaque rangée", 'rep.type === "opaque"' not in sw)

# ---------------------------------------------------------------- 3. page.html, n° 5
print("3. n° 5 : vitrine, rien page cachée")
i, j = pg.index("let VIT_T=0;"), pg.index("async function chargerReprendre")
bloc5 = pg[i:j]
verifier("page.html : la vitrine se coupe aussi dans l'écoute commune (page cachée)", "clearTimeout(minuteur);clearTimeout(minVit);return}" in pg)
if NODE:
    js = r"""
let T = 0, ID = 0; const Q = new Map(); Date.now = () => T;
const setTimeout = (f, ms) => { const id = ++ID; Q.set(id, [T + Math.max(0, ms || 0), f]); return id; }, clearTimeout = id => Q.delete(id);
const L = {}; const document = { hidden: false, addEventListener: (n, f) => { (L[n] = L[n] || []).push(f); } };
const vis = h => { document.hidden = h; (L.visibilitychange || []).forEach(f => f()); };
let LECT = 0, DESS = 0, VIT = {}, VIT_TXT = "", minVit = null, profil = "parent";
const copie = () => null, sansMaj = d => JSON.stringify(d), rendreVitrine = () => { DESS++; }, remplir = () => {};
const j = async () => { LECT++; return { n: LECT } };
%s
const vide = () => new Promise(r => setImmediate(r));
async function avancer(ms) { const fin = T + ms; for (;;) { let p = null; for (const [id, [t, f]] of Q) if (t <= fin && (!p || t < p[1])) p = [id, t, f]; if (!p) break; Q.delete(p[0]); T = p[1]; p[2](); await vide(); await vide(); } T = fin; }
(async () => {
  const R = {};
  // l'écoute commune de page.html coupe aussi le minuteur de la vitrine (reproduite ici)
  document.addEventListener("visibilitychange", () => { if (document.hidden) { clearTimeout(minVit); } });
  await chargerVitrine(); await vide();
  R.visible = LECT === 1 && Q.size === 1;
  await avancer(600000); R.dixMin = LECT === 2;
  vis(true); const l0 = LECT, d0 = DESS;
  await avancer(3 * 3600 * 1000);
  R.cachee = LECT === l0 && DESS === d0 && Q.size === 0;
  vis(false); await avancer(0); await vide();
  R.retourLong = LECT === l0 + 1 && Q.size === 1;
  await avancer(120000); vis(true); await avancer(60000); vis(false);
  const l1 = LECT; await avancer(400000); R.retourCourtAttend = LECT === l1;
  await avancer(20000); R.retourCourtReprend = LECT === l1 + 1;
  // réponse arrivée alors que la page vient d'être cachée : pas de réarmement
  let lib; const jj = j; LECT = 0;
  const p = chargerVitrine(); vis(true); await p; await vide();
  R.reponseCachee = Q.size === 0;
  console.log(JSON.stringify(R));
})();
""" % bloc5
    R = node(js, "vitrine")
    for cle, nom in (("visible", "page visible : une lecture, un seul minuteur"), ("dixMin", "page visible : relue au bout de 10 min"),
                     ("cachee", "page cachée 3 h : aucune lecture, aucun dessin, aucun minuteur"),
                     ("retourLong", "retour après plus de 10 min : relue tout de suite, minuteur réarmé"),
                     ("retourCourtAttend", "retour bref : attend le reste des 10 min"), ("retourCourtReprend", "retour bref : relue au bout du reste"),
                     ("reponseCachee", "réponse arrivée page cachée : aucun réarmement")):
        verifier(nom, R.get(cle) is True, R)

# ---------------------------------------------------------------- 4. design.js, n° 6
print("4. n° 6 : « À la une », rien quand elle est arrêtée")
i, j = dj.index("function uneArretee(){"), dj.index("function uneListe(){")
bloc6 = dj[i:j]
verifier("design.js : « Fixe » passe par uneArreter", "uneArret:uneArreter" in dj)
if NODE:
    js = r"""
let T = 1e9, ID = 0; const Q = new Map(); Date.now = () => T;
const setTimeout = (f, ms) => { const id = ++ID; Q.set(id, [T + Math.max(0, ms || 0), f]); return id; }, clearTimeout = id => Q.delete(id);
let ECR = 0; const ds = new Proxy({}, { set(o, k, v) { ECR++; o[k] = v; return true; }, deleteProperty(o, k) { if (k in o) { ECR++; delete o[k]; } return true; } });
const LU = {}, LD = {}, LW = {};
const une = { dataset: ds, hidden: false, querySelector: () => null, contains: () => false, addEventListener: (n, f) => { (LU[n] = LU[n] || []).push(f); } };
let DIALOGUE = null, AUTO = "1", REDUIT = false;
const va = { hidden: false };
const document = { hidden: false, activeElement: null, body: { classList: { contains: () => false } }, querySelector: () => DIALOGUE,
  addEventListener: (n, f) => { (LD[n] = LD[n] || []).push(f); } };
const addEventListener = (n, f) => { (LW[n] = LW[n] || []).push(f); };
const matchMedia = () => ({ get matches() { return REDUIT; }, addEventListener() {} });
const localStorage = { getItem: () => AUTO };
const uneAuto = () => localStorage.getItem("une-auto") !== "0";
let unePause = 0, uneMin = null, uneI = 0, REND = 0;
const uneListe = () => [1, 2, 3];
function rendreUne() { REND++; uneSuivante(); }
%s
const vide = () => new Promise(r => setImmediate(r));
async function avancer(ms) { const fin = T + ms; for (;;) { let p = null; for (const [id, [t, f]] of Q) if (t <= fin && (!p || t < p[1])) p = [id, t, f]; if (!p) break; Q.delete(p[0]); T = p[1]; p[2](); } T = fin; }
const fire = (L, n) => (L[n] || []).forEach(f => f({}));
(async () => {
  const R = {};
  uneSuivante(); await avancer(27000); R.tourne = REND === 3 && Q.size === 1;
  // page cachée : rien
  document.hidden = true; fire(LD, "visibilitychange"); let r0 = REND, e0 = ECR; await avancer(3600000);
  R.cachee = REND === r0 && ECR === e0 && Q.size === 0;
  document.hidden = false; fire(LD, "visibilitychange"); await avancer(9000); R.retour = REND === r0 + 1;
  // « Fixe » : arrêtée, puis rendreVue (crochet) la rappelle : ni minuteur ni écriture répétée
  AUTO = "0"; uneSuivante(); e0 = ECR; r0 = REND;
  for (let k = 0; k < 5; k++) { rendreUne(); await avancer(60000); }
  R.fixe = Q.size === 0 && ECR === e0 && REND === r0 + 5 && ds.arret === "1";
  await avancer(3600000); R.fixeRepos = Q.size === 0 && ECR === e0;
  AUTO = "1"; uneSuivante(); r0 = REND; await avancer(9000); R.fixeLeve = REND === r0 + 1 && ds.arret === undefined;
  // fenêtre ouverte : arrêtée sans minuteur ; à la fermeture (événement close), elle repart
  DIALOGUE = {}; await avancer(9000); e0 = ECR; r0 = REND; await avancer(600000);
  R.dialogue = Q.size === 0 && REND === r0 && ECR === e0;
  DIALOGUE = null; fire(LD, "close"); await avancer(0); await avancer(9000); R.dialogueFerme = REND === r0 + 1;
  // geste : 20 s de pause, puis UNE reprise (un seul minuteur armé pendant la pause)
  unePause = T; uneSuivante(); R.pauseUnMinuteur = Q.size === 1; r0 = REND;
  await avancer(20100); await avancer(9000); R.pauseReprise = REND === r0 + 1;
  // animations réduites : arrêtée, rien ; réglage levé : reprise au premier geste
  REDUIT = true; await avancer(9000); e0 = ECR; r0 = REND; await avancer(600000); R.reduit = Q.size === 0 && REND === r0 && ECR === e0;
  REDUIT = false; fire(LD, "click"); await avancer(0); await avancer(9000); R.reduitLeve = REND === r0 + 1;
  console.log(JSON.stringify(R));
})();
""" % bloc6
    R = node(js, "à la une")
    for cle, nom in (("tourne", "page visible, défilement : un tour toutes les 9 s, un seul minuteur"),
                     ("cachee", "page cachée 1 h : aucun tour, aucune écriture, aucun minuteur"), ("retour", "retour au premier plan : reprend"),
                     ("fixe", "« Fixe » : rendreVue répété ne réarme rien et ne réécrit pas data-arret"), ("fixeRepos", "« Fixe » au repos 1 h : rien"),
                     ("fixeLeve", "« Défile tout seul » : reprend, data-arret retiré"),
                     ("dialogue", "fenêtre ouverte 10 min : aucun tour, aucune écriture, aucun minuteur"), ("dialogueFerme", "fenêtre fermée : reprend"),
                     ("pauseUnMinuteur", "après un geste : un seul minuteur pour la fin de la pause"), ("pauseReprise", "après un geste : reprend au bout de 20 s"),
                     ("reduit", "animations réduites : rien au repos"), ("reduitLeve", "animations réduites levées : reprend au premier geste")):
        verifier(nom, R.get(cle) is True, R)
    q = subprocess.run([NODE, "--check", os.path.join(APP, "design.js")], capture_output=True, text=True)
    verifier("design.js : syntaxe (node --check)", q.returncode == 0, q.stderr)

# ---------------------------------------------------------------- 5. page.html, n° 15
print("5. n° 15 : fond de fiche")
verifier("les deux fonds de fiche passent par cssUrl()", len(re.findall(r"background-image:(?:\$\{fondG\})?url\('\$\{cssUrl\(", pg)) == 2 and "url('${esc(" not in pg and '.replace(/\'/g,"%27")' not in pg
         and "background-image:url('${esc(" not in pg)
if NODE:
    m_esc = re.search(r"^const esc=.*$", pg, re.M).group(0)
    m_css = re.search(r"^const cssUrl=.*$", pg, re.M).group(0)
    js = m_esc + "\n" + m_css + r"""
const dec = s => s.replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const R = {};
const piege = "https://image.tmdb.org/t/p/w1280/a.jpg') , url('https://pistage.exemple/x.png";
const style = dec("background-image:url('" + cssUrl(piege) + "')");
R.piege = (style.match(/url\(/g) || []).length === 1 && !/['"()\\\s]/.test(style.slice(style.indexOf("url('") + 5, style.lastIndexOf("')")));
R.normale = cssUrl("https://image.tmdb.org/t/p/w1280/abc.jpg") === "https://image.tmdb.org/t/p/w1280/abc.jpg" && cssUrl("/w/img/f-12.webp") === "/w/img/f-12.webp";
R.html = !/[<>"']/.test(cssUrl("https://x/<b>\"'&"));
R.espace = cssUrl("https://x/a b\\c\u3000d") === "https://x/a%20b%5Cc%E3%80%80d";
console.log(JSON.stringify(R));
"""
    R = node(js, "cssUrl")
    for cle, nom in (("piege", "adresse contenant ') : reste dans un seul url()"), ("normale", "adresses ordinaires inchangées"),
                     ("html", "aucun caractère qui sorte de l'attribut"), ("espace", "blancs et barre oblique inverse encodés")):
        verifier(nom, R.get(cle) is True, R)

print("\n%d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
