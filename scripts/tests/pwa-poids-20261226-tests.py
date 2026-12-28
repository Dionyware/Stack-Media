#!/usr/bin/env python3
"""vague 3, lot 8 (26/12/2026, demande de jmorin) : poids à l'ouverture et minuteur commun. Garde-fous HORS LIGNE (aucun réseau).
1. premier paquet (assemblé comme serveur._versions : commentaires retirés) : 170 000 octets compressés au plus ;
2. scripts passés dans le second paquet (télécommande, TV LG, Salon, Collections, Notifications, Goûts, Déjà vu, À voir ensemble, Sorties,
   intelligence) ; la fiche et l'accueil gardent les leurs ; ordre de regarder.js, versions.js, versions_ici.js, serie.js inchangé ;
   bouchons.js après tv.js et avant heures_enfants.js ; suite_avant.js en tête du second paquet, suite_apres.js en dernier ;
3. sans_commentaires.nettoyer : pour CHAQUE script de la page, mêmes jetons (et mêmes retours à la ligne entre jetons) avant / après,
   d'après l'analyseur acorn de node (si présent), plus aucun commentaire ; rendu tel quel au moindre doute ;
4. minuteur.js (node, horloge simulée) : un seul minuteur, tours sur une grille de 6 s, rien quand rien n'est inscrit, arrêt page cachée ;
   progression.js, garder.js et mobile.js relisent par lui (plus aucun setTimeout de relecture).
Usage : python3 -I pwa-poids-20261226-tests.py [DOSSIER_APP]"""
import gzip, os, re, shutil, subprocess, sys, tempfile, importlib.util

APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "demandes", "app"))
OK = KO = 0
SEUIL = 170000


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ("" if cond else " : " + str(detail)[:300]))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n, mode="r"):
    with open(os.path.join(APP, n), mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


sp = importlib.util.spec_from_file_location("sans_commentaires", os.path.join(APP, "sans_commentaires.py"))
SC = importlib.util.module_from_spec(sp)
sp.loader.exec_module(SC)

# ---------- 1. et 2. assemblage
p, s = lire("page.html"), lire("serveur.py")
ms = [m for m in re.finditer(r'<script src="/([a-z_]+\.js)\?v=[^"]*"></script>', p) if m.group(1) != "profils.js"]
normaux = [m.group(1) for m in ms]
plus_tard = re.findall(r'<script data-plus-tard src="/([a-z_]+\.js)\?v=', p)
paquet = b"\n;\n".join(SC.nettoyer(lire(n, "rb")) for n in normaux)
suite = b"\n;\n".join(SC.nettoyer(lire(n, "rb")) for n in plus_tard)
gz, gzs = len(gzip.compress(paquet, 6)), len(gzip.compress(suite, 6))
brut = len(gzip.compress(b"\n;\n".join(lire(n, "rb") for n in normaux), 6))
print("  (premier paquet : %d octets compressés, %d sans nettoyage ; second : %d)" % (gz, brut, gzs))
verifier("premier paquet ≤ %d octets compressés (%d)" % (SEUIL, gz), gz <= SEUIL)
DIFFERES = ("remote.js", "tvlg.js", "salon.js", "collec.js", "notifs.js", "gestes.js", "dejavu.js", "ensemble.js", "sorties.js", "intel.js")
verifier("passés dans le second paquet : " + ", ".join(DIFFERES), all(x in plus_tard and x not in normaux for x in DIFFERES))
GARDES = ("minuteur.js", "options.js", "mobile.js", "garder.js", "tv.js", "bouchons.js", "notes.js", "vus.js", "versions.js", "memesaga.js", "affiche.js", "design.js",
          "regarder.js", "serie.js", "versions_ici.js", "vitrine.js", "navigation.js", "demandes.js", "accueil.js", "ce_soir.js", "heures_enfants.js")
verifier("fiche et accueil gardent leurs scripts au premier paquet (garde Enfants comprise)", all(x in normaux for x in GARDES), [x for x in GARDES if x not in normaux])
o = [x for x in normaux if x in ("versions.js", "design.js", "regarder.js", "serie.js", "versions_ici.js")]
verifier("ordre inchangé : versions, design, regarder, serie, versions_ici", o == ["versions.js", "design.js", "regarder.js", "serie.js", "versions_ici.js"], o)
verifier("bouchons.js juste après tv.js, avant heures_enfants.js ; minuteur.js juste après (avant toute relecture : appelé au moment voulu)",
         normaux.index("minuteur.js") == normaux.index("bouchons.js") + 1 and normaux.index("bouchons.js") == normaux.index("tv.js") + 1 and normaux.index("bouchons.js") < normaux.index("heures_enfants.js"))
verifier("second paquet : suite_avant.js en tête, suite_apres.js en dernier, chacun une fois",
         plus_tard[0] == "suite_avant.js" and plus_tard[-1] == "suite_apres.js" and plus_tard.count("suite_avant.js") == 1 and plus_tard.count("suite_apres.js") == 1)
verifier("aucun script à la fois normal et différé", not set(plus_tard) & set(normaux))
entre = p[ms[0].start():ms[-1].end()]
verifier("le premier paquet reste d'un seul tenant", not re.sub(r'<script src="/[a-z_]+\.js\?v=[^"]*"></script>|<!--.*?-->|\s+', "", entre, flags=re.S))
verifier("serveur : nettoyage des deux paquets (DEMANDES_PAQUET_NU=0 pour le couper), chargeur window.suiteTot une seule fois, échec signalé",
         "import sans_commentaires" in s and 'E.get("DEMANDES_PAQUET_NU", "1")' in s and s.count("nu(open(os.path.join(APP, m.group(1)), \"rb\").read())") == 2
         and "window.suiteTot=go" in s and "if(f)return;f=1;" in s and "window.suiteEchec" in s)
verifier("serveur : les quatre nouveaux scripts servis seuls (mode DEMANDES_PAQUET=0)",
         all(x in s for x in ('"minuteur.js", "bouchons.js", "suite_avant.js", "suite_apres.js"',)) and 'STATIQUES["/" + _n] = (_n, "text/javascript")' in s)
b = lire("bouchons.js")
verifier("bouchons : ouvrirRC, collecAller, collecOuvrir, goutsOuvrir ; lireTV sous la garde Enfants ; fiche déjà ouverte reprise ; cloche ; « Tout voir » de Bientôt",
         all(x in b for x in ('["ouvrirRC","collecAller","collecOuvrir","goutsOuvrir"]', "tvInterne=window.lireTV;window.lireTV=tvDehors", "if(f&&f.open)try{f1()}",
                               'b.id="nc-cloche"', '[data-plus="bientot"]', "window.suiteTot()", "window.suiteEchec=liberer")))
verifier("notifs.js reprend la cloche posée par bouchons.js (pas de seconde cloche)", 'let b=$("#nc-cloche");if(!b){' in lire("notifs.js"))

# ---------- 3. nettoyage des commentaires
verifier("rendu tel quel au moindre doute (chaîne, gabarit, commentaire, expression non fermés)",
         all(SC.nettoyer(x) is x for x in (b"a='x\n", b"a=`x${1}", b"/* x", b"a=/x\n/", b"\xff\xfe")))
verifier("exemples : commentaires retirés, chaînes / gabarits / expressions intacts",
         SC.nettoyer(b"a=1; // x\nb='//y'/* z */;c=`/*${d/2}*/`;e=/\\/*[/]/g.test(f)") == b"a=1;\nb='//y' ;c=`/*${d/2}*/`;e=/\\/*[/]/g.test(f)"
         and SC.nettoyer(b"return/*x*/a") == b"return a" and SC.nettoyer(b"a\n  /*\n*/\n    b") == b"a\n\n\nb")
ACORN = "/usr/share/nodejs/acorn"
node = shutil.which("node")
if node and os.path.isdir(ACORN):
    js = r"""const acorn=require(%r),fs=require("fs");
function jt(s,com){const L=[];let fin=0;const t=acorn.tokenizer(s,{ecmaVersion:"latest",allowHashBang:true,onComment:com});
 for(const k of t){const nl=/[\n\r\u2028\u2029]/.test(s.slice(fin,k.start))?"NL ":"";L.push(nl+k.type.label+"\u0001"+(k.value===undefined?"":k.type.label==="regexp"?k.value.pattern+"/"+k.value.flags:k.type.label==="template"?String(k.value).replace(/\/\*[^`$]*?\*\//g,""):String(k.value)));fin=k.end}return L}
let ko=[];for(const [a,b] of JSON.parse(fs.readFileSync(0,"utf8"))){const A=fs.readFileSync(a,"utf8"),Bs=fs.readFileSync(b,"utf8");let c=0;
 try{const x=jt(A),y=jt(Bs,()=>c++);if(x.length!==y.length||x.some((v,i)=>v!==y[i])||c)ko.push(a)}catch(e){ko.push(a+" "+e.message)}}
console.log(JSON.stringify(ko))""" % ACORN
    with tempfile.TemporaryDirectory() as d:
        paires = []
        for n in sorted(set(normaux + plus_tard + ["profils.js"])):
            q = os.path.join(d, n)
            open(q, "wb").write(SC.nettoyer(lire(n, "rb")))
            paires.append([os.path.join(APP, n), q])
        open(os.path.join(d, "v.js"), "w").write(js)
        import json
        r = subprocess.run([node, os.path.join(d, "v.js")], input=json.dumps(paires), capture_output=True, text=True, timeout=120)
        ko = json.loads(r.stdout or "[\"sortie vide\"]")
        verifier("acorn : mêmes jetons et mêmes retours à la ligne, plus aucun commentaire ; gabarits identiques aux commentaires CSS près (%d scripts)" % len(paires), not ko, ko)
        r1 = subprocess.run([node, "--check", "-"], input=paquet.decode(), capture_output=True, text=True, timeout=60)
        r2 = subprocess.run([node, "--check", "-"], input=suite.decode(), capture_output=True, text=True, timeout=60)
        verifier("node --check : premier et second paquets assemblés", r1.returncode == 0 and r2.returncode == 0, (r1.stderr + r2.stderr)[-300:])
else:
    print("  (node ou acorn absent : comparaison des jetons non faite)")

# ---------- 4. minuteur commun
if node:
    mn = lire("minuteur.js")
    essai = r"""let T=0;const Q=new Map();let id=0;const vis={hidden:false};const L={};
global.Date={now:()=>T};global.setTimeout=(f,ms)=>{const i=++id;Q.set(i,{f,t:T+ms});return i};global.clearTimeout=i=>Q.delete(i);
global.document={get hidden(){return vis.hidden},addEventListener:(t,f)=>{L[t]=f}};global.window=global;
function avancer(ms){const fin=T+ms;for(;;){let p=null;Q.forEach((v,k)=>{if(v.t<=fin&&(!p||v.t<p[1].t))p=[k,v]});if(!p)break;Q.delete(p[0]);T=p[1].t;p[1].f()}T=fin}
%s
const R={};const M=window.minuteur;
R.vide=Q.size===0&&M.etat().actif===false;
const vus=[];M.poser(()=>vus.push(["a",T]),5000);M.poser(()=>vus.push(["b",T]),4000);M.poser(()=>vus.push(["c",T]),6000);
R.un=Q.size===1;avancer(6000);R.tour6=JSON.stringify(vus)==='[["a",6000],["b",6000],["c",6000]]';R.arret=Q.size===0&&!M.etat().actif;
const v2=[];const h=M.poser(()=>v2.push(T),20000);avancer(30000);R.vingt=JSON.stringify(v2)==='[30000]';
// relecture en chaîne : 300 ms après le tour, on se réinscrit à 6 s -> le tour suivant de la grille (12 s après le départ, pas 18)
const v3=[];let n=0;const go=()=>{v3.push(T);if(++n<4)setTimeout(()=>M.poser(go,6000),300)};T=100000;M.poser(go,6000);avancer(30000);
R.chaine=JSON.stringify(v3)==='[106000,112000,118000,124000]';R.fin=Q.size===0;
// page cachée : aucun tour ; au retour, le tour reprend
const v4=[];M.poser(()=>v4.push(T),6000);vis.hidden=true;L.visibilitychange();avancer(20000);R.cache=v4.length===0&&Q.size===0;
vis.hidden=false;L.visibilitychange();avancer(400);R.retour=v4.length===1;
// retrait
const x=M.poser(()=>v4.push(-1),6000);M.oter(x);R.oter=Q.size===0;avancer(7000);R.oter2=!v4.includes(-1);
console.log(JSON.stringify(R))""" % mn
    r = subprocess.run([node, "-e", essai], capture_output=True, text=True, timeout=30)
    try:
        import json
        R = json.loads(r.stdout)
    except Exception:
        R = {"sortie": r.stdout + r.stderr}
    verifier("minuteur : rien d'inscrit, aucun minuteur", R.get("vide"), R)
    verifier("minuteur : trois blocs (4, 5, 6 s) -> un seul minuteur, un seul tour à 6 s, puis arrêt", R.get("un") and R.get("tour6") and R.get("arret"), R)
    verifier("minuteur : 20 s -> le tour de la grille qui suit (24 s après, sur la même grille de 6 s)", R.get("vingt"), R)
    verifier("minuteur : relecture en chaîne toutes les 6 s exactement (pas de dérive)", R.get("chaine") and R.get("fin"), R)
    verifier("minuteur : page cachée -> aucun tour ; retour -> reprise en 300 ms", R.get("cache") and R.get("retour"), R)
    verifier("minuteur : un bloc retiré n'est plus appelé", R.get("oter") and R.get("oter2"), R)
pg, ga, mo = lire("progression.js"), lire("garder.js"), lire("mobile.js")
verifier("progression.js : relectures ≥ 5 s par le minuteur (fiche et Demandes/accueil)",
         "S.t=ms>=5000?AT(lire,ms):setTimeout(lire,ms)" in pg and "G.t=ms>=5000?AT(gLire,ms):setTimeout(gLire,ms)" in pg and "clearTimeout(S.t)" not in pg and "clearTimeout(G.t)" not in pg)
verifier("garder.js : fiche et Gardés relus par le minuteur", ("timer=AT(rafraichir,bouge?5000:20000)" in ga or "timer=DELAI>=5000?AT(rafraichir,DELAI):setTimeout(rafraichir,DELAI)" in ga)   # intégration 27/12 : correctif-garder-suivi (5 et 20 s au minuteur, suivi de 2-3 s hors minuteur)
         and "GT=AT(lireGardes,bouge?5000:20000)" in ga
         and not re.search(r"clearTimeout\((timer|GT)\)", ga))
verifier("mobile.js : « Sur ce téléphone » et envois relus par le minuteur", "poll=AT(" in mo and "s.t=AT(()=>lireEnvoi(el)" in mo and not re.search(r"clearTimeout\((poll|s\.t)\)", mo))
print("poids (lot 8) : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
