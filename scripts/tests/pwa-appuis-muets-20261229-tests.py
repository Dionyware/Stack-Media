#!/usr/bin/env python3
"""29/12/2026 : un appui sur un bouton visible et actif qui ne peut pas aboutir le DIT à l'écran (plus d'appui « sans effet »).
Pour chaque sortie muette corrigée, le fragment de code réel est repris du fichier de la page et exécuté par node dans la condition d'échec
(contexte de fiche absent, commande du second paquet pas chargée, station muette, refus, copie refusée…) : un message doit sortir, ou le
bouton doit se réarmer. Quelques cas vérifient aussi la sobriété : pas de message quand tout va bien.
Essai HORS LIGNE, sans navigateur : aucune requête, aucun fichier écrit. Titres inventés.
Usage : python3 -I pwa-appuis-muets-20261229-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
NODE = shutil.which("node")
OK = KO = 0
SRC = {}


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def lire(n):
    if n not in SRC:
        with open(os.path.join(APP, n), encoding="utf-8") as f:
            SRC[n] = f.read()
    return SRC[n]


def motif(n, rx, g=0):
    """fragment du fichier n trouvé par l'expression rx (groupe g) ; None s'il est introuvable"""
    m = re.search(rx, lire(n))
    return m.group(g) if m else None


def entre(n, debut, fin, avec_fin=True):
    """fragment du fichier n de « debut » jusqu'à « fin »"""
    s = lire(n)
    a = s.find(debut)
    b = s.find(fin, a + len(debut)) if a >= 0 else -1
    return s[a:b + (len(fin) if avec_fin else 0)] if 0 <= a < b else None


# Commun à tous les cas : M reçoit les messages ; « tic » laisse passer les promesses ; minuteurs capturés (TO) pour les cas d'attente.
PRELUDE = r"""
const M=[];const msg=(t,c)=>{M.push([String(t),c||""])};const say=msg;
const tic=async(n=6)=>{for(let i=0;i<n;i++)await new Promise(r=>setImmediate(r))};
const dit=rx=>M.some(m=>rx.test(m[0]));
const cible=sel=>({closest:s=>s===sel?{}:null});
"""

CAS = []   # (nom, fragment(s), code JS : reçoit les fragments par F[i], rend un booléen ou un objet de booléens)


def cas(nom, frags, js):
    CAS.append((nom, frags if isinstance(frags, list) else [frags], js))


FICHE_MAJ = r"/La fiche se met à jour/"
PAS_CHARGE = r"/n'a pas pu se charger/"

# ---------- attente réseau entre l'appui et un affichage
# 29/12 : l'enveloppe de fetch (« Envoi en cours… ») est retirée de cette pose ; son cas l'est aussi.
cas("« Lesquels as-tu déjà vus ? » : lecture lente -> « Chargement… »",
    entre("dejavu.js", "async function ouvrir(id){\n", "\n  S=d.saga", False), r"""
const TO=[];const setTimeout=f=>{TO.push(f);return 1},clearTimeout=()=>{};const lire=()=>new Promise(()=>{});
eval(F[0]+"}");ouvrir("saga-inventee");await tic();TO.forEach(f=>f());return dit(/Chargement/)""")
cas("« Lire sur la TV » avant l'arrivée du second paquet : attente longue dite",
    motif("bouchons.js", r"tvB=function\(\)\{[^\n]*?\}\)\};|tvB=function\(\)\{[^\n]*?\};"), r"""
const TO=[];const setTimeout=f=>{TO.push(f);return 1},clearTimeout=()=>{};let tvB;const pret=false,B={attendre:()=>new Promise(()=>{})},tvInterne=()=>{};
eval(F[0]);tvB({});TO.forEach(f=>f());return dit(/Chargement/)""")

# ---------- contexte de fiche absent, fiche redessinée
cas("« Ta note » (J'aime, J'adore…) pendant que la fiche se met à jour",
    entre("notes.js", 'document.addEventListener("click",async e=>{\n  const bn=e.target.closest("button[data-n]");', "\n});"), r"""
let H=null,FICHE=null;const document={addEventListener:(t,f)=>{H=f}};eval(F[0]);
await H({target:{closest:s=>s==="button[data-n]"?{dataset:{n:"aime"},closest:()=>({})}:null}});return dit(""" + FICHE_MAJ + r""")""")
cas("suggestion « Garder sur le disque » et « Le remettre » pendant que la fiche se met à jour",
    entre("notes.js", 'document.addEventListener("click",async e=>{\n  const bn=e.target.closest("button[data-n]");', "\n});"), r"""
let H=null,FICHE=null;const document={addEventListener:(t,f)=>{H=f}};eval(F[0]);const R={};
const appui=a=>H({target:{closest:s=>s==="button[data-nt]"?{dataset:{nt:a}}:null}});
await appui("garder");R.garder=dit(""" + FICHE_MAJ + r""");M.length=0;await appui("remettre");R.remettre=dit(""" + FICHE_MAJ + r""");return R""")
cas("suggestion « Garder sur le disque » refusée : le bouton se réarme",
    entre("notes.js", 'document.addEventListener("click",async e=>{\n  const bn=e.target.closest("button[data-n]");', "\n});"), r"""
let H=null,FICHE={o:{type:"movie",tmdb:11,titre:"Le Phare aux Corbeaux"},d:{}};const document={addEventListener:(t,f)=>{H=f}},window={};
const confirmerPage=async()=>true,post=async()=>({ok:false,message:"Refus : disque plein."});eval(F[0]);
const t={dataset:{nt:"garder"},disabled:false};await H({target:{closest:s=>s==="button[data-nt]"?t:null}});return {dit:dit(/Refus/),rearme:t.disabled===false}""")
cas("boutons dorés de la fiche (Lire sur la TV, Regarder, Demander…) quand le bouton visé a disparu",
    motif("design.js", r"const vise=q=>\(\)=>\{[^\n]*?\};"), r"""
const $=()=>null;eval(F[0]+";vise('.tv-lire')()");return dit(""" + FICHE_MAJ + r""")""")
for a in ("regarder", "telecharger", "ne-plus"):
    cas("« Versions et qualité » : « %s » quand le bouton visé de la fiche n'est pas là" % a,
        motif("regarder_feuille.js", r'if\(a==="%s"\)\{[^\n]*?return\}' % a), r"""
const dl={close(){}},vise=()=>false,a="%s";eval("(()=>{"+F[0]+"\n})()");return dit(""" % a + FICHE_MAJ + r""")""")
cas("« Versions et qualité » : pas de message quand le bouton visé répond",
    motif("regarder_feuille.js", r'if\(a==="ne-plus"\)\{[^\n]*?return\}'), r"""
const dl={close(){}},vise=()=>true,a="ne-plus";eval("(()=>{"+F[0]+"\n})()");return M.length===0""")

# ---------- commande du second paquet absente
cas("version gardée à côté (« Regarder », autre version) avant l'arrivée du second paquet",
    motif("design.js", r"vg=v=>\(\)=>\{[^\n]*?\};"), r"""
const window={},o={};let vg;eval(F[0]);vg({id:"v2"})();return dit(""" + PAS_CHARGE + r""")""")
cas("cloche « Notifications » quand le second paquet a échoué",
    motif("bouchons.js", r'b\.addEventListener\("click",\(\)=>\{if\(!pret\)[^\n]*?\}\);(?=\s)'), r"""
let H=null;const b={addEventListener:(t,f)=>{H=f}},pret=true,window={},B={},muet=()=>msg("Cette commande n'a pas pu se charger : recharge la page puis réessaie.","err");
eval(F[0]);H();return dit(""" + PAS_CHARGE + r""")""")
cas("carte « À choisir » quand le second paquet a échoué",
    entre("regarder.js", 'const b=ev.target.closest("[data-choix-ouvrir]");', "\n  const x=CH[", False), r"""
const window={designFeuille:()=>({})},ev={target:{closest:()=>({dataset:{}})}};eval("(()=>{"+F[0]+"\n})()");return dit(""" + PAS_CHARGE + r""")""")
cas("« Pas pour moi » de l'aperçu avant l'arrivée du second paquet",
    motif("affiche.js", r'd\.addEventListener\("click",ev=>\{[\s\S]{0,700}?setTimeout\(apFermer,0\)\}\);'), r"""
let H=null;const d={addEventListener:(t,f)=>{H=f}},window={},apFermer=()=>{};const setTimeout=()=>{};eval(F[0]);
H({target:{closest:s=>s===".af-ap-non"?{}:null}});const R={dit:dit(/Pas pour moi/)};M.length=0;H({target:{closest:s=>null}});R.sobre=M.length===0;return R""")

# ---------- station muette, réponse refusée
cas("« Demander la série » : aucune saison à demander, puis station muette (le bouton se réarme)",
    entre("design.js", "async function demanderSerie(o,d,b){", "\n}\n"), r"""
const window={},profil="adulte",confirmerFeuille=async()=>true,fetch=async()=>{throw new Error("x")},chargerVue=()=>{};eval(F[0]);
const b={disabled:false,querySelector:()=>({})},o={tmdb:7,titre:"Les Jardins de Brumaire"},R={};
await demanderSerie(o,{saisons:[{n:0,episodes:3,fichiers:0}]},b);R.aucune=dit(/Aucune saison/);
M.length=0;await demanderSerie(o,{saisons:[{n:1,episodes:8,fichiers:0}]},b);R.dit=dit(/injoignable/);R.rearme=b.disabled===false;return R""")
cas("onglet « Saison N » de la fiche quand la saison ne se charge pas",
    motif("options.js", r"if\(sb&&OPT\)\{[^\n]*?return\}"), r"""
const sb={isConnected:true,dataset:{saison:"2"}},OPT={o:{}},ev={preventDefault(){}},blocOptions=async()=>{},$=()=>({open:true});
eval("(()=>{"+F[0]+"\n})()");await tic();return dit(/saison n'a pas pu se charger/)""")
cas("onglet « Saison N » de la fiche : pas de message quand la saison s'affiche",
    motif("options.js", r"if\(sb&&OPT\)\{[^\n]*?return\}"), r"""
const sb={isConnected:false,dataset:{saison:"2"}},OPT={o:{}},ev={preventDefault(){}},blocOptions=async()=>{},$=()=>({open:true});
eval("(()=>{"+F[0]+"\n})()");await tic();return M.length===0""")
cas("« Saison N » de « Tes versions » quand la saison ne se charge pas (et silence pour la lecture de fond)",
    motif("versions_ici.js", r"if\(d&&d\.ok&&Array\.isArray\(d\.versions\)\)\{D=d;rendre\(\)\}[^\n]*"), r"""
let D=null;const rendre=()=>{},d=null;let force=true;eval(F[0]);const R={dit:dit(/saison n'a pas pu se charger/)};M.length=0;force=false;eval(F[0]);R.sobre=M.length===0;return R""")
cas("« Réessayer » du bandeau « Pas de connexion » : l'essai est dit, puis l'échec",
    motif("page.html", r'document\.addEventListener\("click",e=>\{if\(e\.target\.closest\("\[data-reessayer\]"\)\)\{[^\n]*?\}\}\);'), r"""
let H=null,HORS=true;const document={addEventListener:(t,f)=>{H=f}},chargerVue=async()=>{},chargerVitrine=()=>{},chargerListe=()=>{};eval(F[0]);
H({target:cible("[data-reessayer]")});await tic();return dit(/ne répond toujours pas/)""")
cas("« Réessayer » de Pour toi quand les suggestions se préparent encore",
    motif("design.js", r'if\(e\.target\.closest\("\[data-d-pt-reessayer\]"\)\)\{[^\n]*?return\}'), r"""
const PT={maj:0},chargerPT=async()=>{},e={target:cible("[data-d-pt-reessayer]")};eval("(()=>{"+F[0]+"\n})()");await tic();return dit(/Toujours en préparation/)""")
cas("« Réessayer » des Notifications quand la lecture échoue encore",
    motif("notifs.js", r'if\(e\.target\.closest\("#nc-re"\)\)return charger\(0\)[^\n]*?;(?=\s)'), r"""
const charger=async()=>{},document={getElementById:()=>({})},e={target:cible("#nc-re")};eval("(()=>{"+F[0]+"\n})()");await tic();return dit(/Toujours pas lisible/)""")
cas("« Afficher plus » des Notifications quand la suite ne se lit pas",
    motif("notifs.js", r"if\(!d\)\{if\(!G\.length\)\{[^\n]*?return\}"), r"""
const d=null,G=[1],dep=20,I=()=>"",$=()=>({});eval("(()=>{"+F[0]+"\n})()");return dit(/Pas lisible pour l'instant/)""")
cas("« Réessayer » de Tes goûts quand la lecture échoue encore",
    motif("gestes.js", r'if\(e\.target\.closest\("\[data-ge-re\]"\)\)return charger\(\)[^\n]*?;(?=\s)'), r"""
const charger=async()=>{},v={querySelector:()=>({})},e={target:cible("[data-ge-re]")};eval("(()=>{"+F[0]+"\n})()");await tic();return dit(/Toujours pas lisible/)""")
cas("« Réessayer » de Mes disques quand la station ne répond toujours pas",
    motif("mes_disques.js", r'if\("dqRe" in x\)return charger\(\)[^\n]*?;(?=\s)'), r"""
const charger=async()=>{},D={ok:false},x={dqRe:""};eval("(()=>{"+F[0]+"\n})()");await tic();return dit(/Toujours pas de réponse/)""")
cas("« Supprimer la sélection » : le refus n'est plus effacé par le bilan",
    motif("page.html", r'b\.disabled=true;let ok=0[^\n]*\n[^\n]*\n[^\n]*?(?=return chargerBilan)'), r"""
const b={},it=[{type:"movie",tmdb:5,titre:"La Nuit des Sémaphores"}],SEL=new Set(),actionB=async()=>({ok:false,message:"Refus : lecture en cours."});
await eval("(async()=>{"+F[0]+"})()");return /lecture en cours/.test(M[M.length-1][0])""")
cas("« Bande-annonce » quand la station ne répond pas : la cause est dite",
    motif("page.html", r"async function resoudreBA\(o\)\{[^\n]*"), r"""
const profil="adulte",j=async()=>{throw new Error("x")};eval(F[0]);const r=await resoudreBA({type:"movie",tmdb:3});return !r.ok&&/ne répond pas/.test(r.message||"")""")
cas("« Annuler » après « marquer vu jusqu'à… » quand rien n'est parti : plus de « Annulé. »",
    entre("vus.js", "async function marquerJusqua(o,s,e){", "\n  });\n"), r"""
let CB=null;const FI={d:{saisons:{"1":{}}}},aMarquerJusqua=()=>[1,2],parPaquets=async(l,f)=>Promise.all(l.map(f)),annulable=(t,f)=>{CB=f};
let REP={ok:true,id:9};const post=async()=>REP,lireEtat=async()=>({}),majLigne=()=>{},decorerEpisodes=()=>{},suivre=()=>{};
eval(F[0]+"}");await marquerJusqua({type:"tv",tmdb:4,titre:"Le Phare aux Corbeaux"},1,2);
REP={ok:false,message:"Échec : la station ne répond pas."};M.length=0;await CB();const R={echec:dit(/annulation n'a pas abouti/)&&!dit(/^Annulé/)};
REP={ok:true};M.length=0;await CB();R.succes=dit(/^Annulé/);return R""")
cas("« Annuler » après « Retirer de Reprendre » quand la remise échoue : plus de « Remis. »",
    entre("vus.js", "async function masquer(o,ou,retirer){", "\n}\n"), r"""
let CB=null,REP={ok:true,message:"Retiré."};const post=async()=>REP,chargerMasques=async()=>{},annulable=(t,f)=>{CB=f};eval(F[0]);
await masquer({type:"movie",tmdb:8},"reprendre",false);REP={ok:false,message:"Échec : la station ne répond pas."};M.length=0;await CB();return dit(/Échec/)&&!dit(/Remis/)""")
cas("« Remettre » (Mes notes) après un échec : le bouton se réarme",
    motif("vus.js", r"if\(rm\)\{[^\n]*?return\}"), r"""
const rm={dataset:{remettre:"movie:8",ou:"reprendre"},isConnected:true,disabled:false},masquer=async()=>{};await eval("(async()=>{"+F[0]+"})()");return rm.disabled===false""")
cas("« Copier le lien » d'une version quand la copie est refusée : plus de « Lien copié »",
    motif("versions.js", r"box\.onclick=ev=>\{[^\n]*\};"), r"""
const box={},navigator={clipboard:{writeText:()=>Promise.reject(new Error("x"))}};let INV=0;const prompt=()=>{INV++};eval(F[0]);
box.onclick({target:{closest:()=>({dataset:{vxCopier:"http://exemple.invalid/v"}})}});await tic();return !dit(/Lien copié/)&&INV===1""")
cas("« Allumer la TV et lire » : la lecture part une fois la TV allumée ; feuille fermée pendant l'attente -> abandon dit (détail : pwa-tv-allumer-lire-20261229-tests.py)",
    entre("tvlg.js", "async function avantLecture(){", "\n}\n"), r"""
let E=null,C=null,FERME=null,FINI=null;const lire=async()=>({}),eteinte=()=>true,ic=()=>"";
const feuille=(t,h,lier)=>{const c={},f={close(){setImmediate(FERME)},addEventListener:(t,fn)=>{FERME=fn}};lier(c,f);C=c;return f};
const allumer=()=>new Promise(r=>{FINI=r});eval(F[0]);
let p=avantLecture();await tic();C.onclick({target:{closest:()=>({dataset:{r:"allumer"}})}});await tic();FINI(true);const R={lecture:await p===true,dit:dit(/La TV s'allume/)};
M.length=0;p=avantLecture();await tic();C.onclick({target:{closest:()=>({dataset:{r:"allumer"}})}});await tic();FERME();R.abandon=await p===false;R.abandon_dit=dit(/Lecture annulée/);FINI(true);return R""")
cas("télécommande : affiche touchée pendant qu'une demande est en cours",
    motif("remote.js", r"async function envoyerIA\(texte,choix,params,confirmer\)\{\n\s*([^\n]*)", 1), r"""
let occupe=true,minuteurIA=0;eval("(()=>{"+F[0]+"\n})()");return dit(/déjà en cours/)""")
cas("télécommande : dictée refusée (et silence pour une fin normale)",
    motif("remote.js", r"rec\.onerror=rec\.onend=[^\n]*?\};"), r"""
let rec={};const mic={style:{}},Q={value:""},AIDE={};eval(F[0]);const f=rec.onerror;f({error:"not-allowed"});const R={dit:dit(/dictée/)};
M.length=0;rec={};eval(F[0]);rec.onend({});R.sobre=M.length===0;return R""")
cas("assistant : nouvelle demande pendant que la précédente répond encore",
    motif("assistant.js", r"async function envoyer\(t\)\{\n([^\n]*\n[^\n]*)", 1), r"""
let occupe=true,t="une comédie pour ce soir";const dlg={open:true,showModal(){}};eval("(()=>{"+F[0]+"\n})()");return dit(/répond encore/)""")
cas("assistant : le micro ne démarre pas",
    motif("assistant.js", r"try\{reco\.start\(\)\}catch\(e\)\{[^\n]*?\}(?=\s)"), r"""
let reco={start(){throw new Error("x")}};const btn={setAttribute(){}};eval(F[0]);return dit(/micro n'a pas pu démarrer/)""")
cas("« Partager en image » de la rétrospective avant son chargement",
    motif("retro.js", r'#wr-part"\)\.addEventListener\("click",async\(\)=>\{\n\s*([^\n]*)', 1), r"""
const W=null;eval("(()=>{"+F[0]+"\n})()");return dit(/pas encore chargée/)""")
cas("« Partager en image » du récap quand l'image ne se fabrique pas",
    motif("recap.js", r'const blob=await new Promise\(r=>c\.toBlob\(r,"image/png"\)\);[^\n]*'), r"""
const c={toBlob:r=>r(null)};await eval("(async()=>{"+F[0]+"\n})()");return dit(/Image impossible/)""")

print("1. fragments repris des fichiers de la page")
manquants = [n for n, fr, _ in CAS if any(f is None for f in fr)]
verifier("les %d fragments sont trouvés dans les fichiers" % len(CAS), not manquants, manquants)
verifier("node présent", bool(NODE))

print("2. comportement (node, fragments réels, condition d'échec simulée)")
if NODE:
    corps = []
    for i, (nom, fr, js) in enumerate(CAS):
        if any(f is None for f in fr):
            corps.append("RES[%d]={introuvable:false};" % i)
            continue
        corps.append("try{RES[%d]=await (async F=>{%s\n%s\n})(%s)}catch(e){RES[%d]={erreur:String(e&&e.stack||e).slice(0,260)}}"
                     % (i, PRELUDE, js, json.dumps(fr, ensure_ascii=False), i))
    prog = "process.on('unhandledRejection',()=>{});globalThis.window=globalThis;const RES={};(async()=>{\n" + "\n".join(corps) + "\nprocess.stdout.write(JSON.stringify(RES))})();"
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=50)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        res = {}
        verifier("node rend un résultat lisible", False, (r.stderr or r.stdout)[-300:])
    for i, (nom, fr, js) in enumerate(CAS):
        v = res.get(str(i))
        if isinstance(v, dict):
            rate = [k for k, x in v.items() if x is not True]
            verifier(nom, not rate and bool(v), "erreur : " + v["erreur"] if "erreur" in v else rate)
        else:
            verifier(nom, v is True, v)

print("3. garde-fous de lecture")
ph = lire("page.html")
verifier("les trois modèles du matin et la borne de 2 s de Garder sont intacts (garder.js, versions_ici.js, bouchons.js)",
         re.search(r'if\(!CTX\)\{ev\.preventDefault\(\);[^\n]{0,160}msg\("La fiche se met à jour', lire("garder.js"))
         and re.search(r'if\(!D\)\{[^\n]{0,160}msg\("Les versions se rechargent', lire("versions_ici.js"))
         and re.search(r'const muet=\(\)=>\{[^\n]{0,160}msg\("Cette commande n\'a pas pu se charger', lire("bouchons.js"))
         and "Promise.race([j(url(C0)).catch(()=>({})),new Promise(r=>setTimeout(()=>r({}),2000))])" in lire("garder.js"))
# verifier("l'attente dite n'annule ni ne rejoue aucun envoi (pas d'abandon, un seul appel)", "envoiDit" in ph and ph.count("f0.apply(this,arguments)") == 1
#         and "abort" not in (entre("page.html", "\nlet APPUI_T=0;", "\nasync function j(u,opt){", False) or "abort"))
print("appuis-muets : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
