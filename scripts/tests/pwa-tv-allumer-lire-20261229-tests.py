#!/usr/bin/env python3
"""29/12/2026 : « Allumer la TV et lire » (tvlg.js) allumait la TV mais la lecture ne partait jamais : la fermeture de la feuille répondait
« non » pendant que l'allumage attendait encore la TV. Le déroulé voulu : appui -> allumage -> attente que la TV réponde -> lecture -> écran.
Les fragments réels de tvlg.js (allumer, avantLecture, écouteur de capture, enveloppe de lireTV) et de tv.js (lireTV) sont exécutés par node
avec une feuille, un réseau et une horloge simulés : TV déjà allumée, allumage puis lecture, TV qui ne s'allume pas, appui répété,
feuille fermée pendant l'attente (abandon dit), box occupée par une lecture, « Lire quand même », « Annuler ».
Essai HORS LIGNE, sans navigateur : aucune requête, aucun fichier écrit, aucune TV, aucune box. Titres inventés.
Usage : python3 -I pwa-tv-allumer-lire-20261229-tests.py [DOSSIER_APP]"""
import json, os, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
NODE = shutil.which("node")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:400]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


def entre(n, debut, fin, avec_fin=True):
    with open(os.path.join(APP, n), encoding="utf-8") as f:
        s = f.read()
    a = s.find(debut)
    b = s.find(fin, a + len(debut)) if a >= 0 else -1
    return s[a:b + (len(fin) if avec_fin else 0)] if 0 <= a < b else None


FRAGS = {
    "allumer": entre("tvlg.js", "const vib=", "\nB.addEventListener(", False),
    "lecture": entre("tvlg.js", "/* « Lire sur la TV »", "\n})();", False),
    "tv": entre("tv.js", "async function lireTV(o,s,e,b){", "\n}\n"),
}

# Banc : une « page » neuve par cas. Horloge simulée (les 50 s d'attente passent en un instant), feuille simulée dont l'évènement
# « close » part APRÈS le code en cours, comme dans un navigateur. R : ce que le cas a observé.
BANC = r"""
async function banc(F,o){
  const M=[],msg=(t,c)=>{M.push([String(t),c||""])};
  const POSTS=[],LG=[];                       /* envois vers /w/tv (lecture) et /w/tv/lg (alimentation) */
  let maintenant=1e6;const files=[];
  const Date={now:()=>maintenant};
  const setTimeout=(fn,ms)=>{files.push({t:maintenant+(ms||0),fn});return files.length},clearTimeout=()=>{};
  const tic=async(n=8)=>{for(let i=0;i<n;i++)await new Promise(r=>setImmediate(r))};
  const avancer=async ms=>{const fin=maintenant+ms;await tic();
    for(;;){files.sort((a,b)=>a.t-b.t);if(!files.length||files[0].t>fin)break;const x=files.shift();maintenant=x.t;x.fn();await tic()}
    maintenant=fin;await tic()};
  /* TV simulée : état rendu par GET /w/tv/lg ; s'allume « delai » ms après la demande (jamais si delai<0) */
  const TV={etat:o.etat||"veille",allumeA:null};
  const etatTV=()=>{if(TV.allumeA!=null&&maintenant>=TV.allumeA)TV.etat="allumee";return {etat:TV.etat,appairee:true,age:1}};
  const lire=async()=>o.etatInconnu?null:etatTV();
  const post=async c=>{LG.push(c.cmd);if(o.refusAllumage)return {ok:false,message:"La station ne répond pas."};
    if(c.cmd==="allumer"&&o.delai>=0&&TV.allumeA==null)TV.allumeA=maintenant+o.delai;return {ok:true,attente:true,message:"La TV s'allume."}};
  let E=null,occupe=false;const rendre=e=>{E=e||E};
  const B={disabled:false,dataset:{},lastChild:{textContent:""},setAttribute(){},removeAttribute(){}};
  const navigator={},ic=()=>"",esc=s=>s,profil="adulte";
  const allumee=e=>e&&(e.etat==="allumee"||e.etat==="ecran_coupe"),eteinte=e=>e&&(e.etat==="injoignable"||e.etat==="veille");
  /* feuille simulée (une seule boîte réutilisée, comme designFeuille) */
  const FE={open:false,ecoutes:[],html:"",c:{onclick:null},ouvertures:0};
  const f={get open(){return FE.open},showModal(){FE.open=true;FE.ouvertures++},
    close(){if(!FE.open)return;FE.open=false;setImmediate(()=>{const l=FE.ecoutes;FE.ecoutes=[];l.forEach(fn=>fn({type:"close"}))})},
    addEventListener(t,fn){if(t==="close")FE.ecoutes.push(fn)}};
  Object.defineProperty(FE.c,"innerHTML",{set(h){FE.html=h},get(){return FE.html}});
  FE.c.querySelector=()=>null;
  const feuille=(titre,html,lier)=>{if(o.sansFeuille)return null;FE.c.innerHTML=html;lier&&lier(FE.c,f);if(!f.open)f.showModal();return f};
  const toucher=r=>FE.c.onclick({target:{closest:s=>FE.html.includes('data-r="'+r+'"')?{dataset:{r}}:null}});
  /* lecture : le vrai lireTV de tv.js, réseau simulé */
  const confirmerPage=async()=>o.confirmeBox!==false;let RC=0;const ouvrirTV=()=>{RC++};
  const tvPost=async c=>{POSTS.push(Object.assign({},c));if(o.boxOccupee&&!c.confirmer)return {ok:false,confirmer:true,message:"Une lecture est en cours sur la TV. La remplacer ?"};return {ok:true,message:"Lecture lancée sur la TV."}};
  const window={};let CAPTURE=null;const document={addEventListener:(t,fn,cap)=>{if(t==="click"&&cap)CAPTURE=fn},hidden:false};
  eval(F.tv+"\nwindow.lireTV=lireTV;");
  eval(F.allumer+"\n"+F.lecture+"\nwindow.__av=avantLecture;window.__al=allumer;");
  const film={type:"movie",tmdb:900001,titre:"Le Phare des brumes",annee:"2031"};
  /* bouton « Lire sur la TV » de la fiche : son clic appelle window.lireTV, l'écouteur de capture de tvlg.js passe avant */
  const bouton={disabled:false,isConnected:true,closest:s=>/tv-lire/.test(s)?bouton:null,click(){return clic()}};
  const clic=()=>{let arrete=false;const ev={target:bouton,stopPropagation(){arrete=true},preventDefault(){}};
    const p=CAPTURE(ev);if(!arrete)window.lireTV(film,null,null,bouton);return p};
  const dit=rx=>M.some(m=>rx.test(m[0])),err=rx=>M.some(m=>rx.test(m[0])&&m[1]==="err");
  return {M,POSTS,LG,TV,FE,f,toucher,clic,tic,avancer,dit,err,bouton,window,film,rc:()=>RC,html:()=>FE.html};
}
"""

CAS = []


def cas(nom, js):
    CAS.append((nom, js))


cas("TV déjà allumée : la lecture part tout de suite, sans feuille ni allumage", r"""
const P=await banc(F,{etat:"allumee"});P.clic();await P.avancer(3000);
return {lecture:P.POSTS.length===1&&P.POSTS[0].action==="lire",sans_feuille:P.FE.ouvertures===0,sans_allumage:P.LG.length===0,dit:P.dit(/Lecture lancée/),ecran:P.rc()===1}""")
cas("TV éteinte, « Allumer la TV et lire » : allumage, attente, puis la lecture part et c'est dit", r"""
const P=await banc(F,{delai:9000});P.clic();await P.tic();
const R={feuille:P.FE.ouvertures===1&&/Allumer la TV et lire/.test(P.html()),rien_avant:P.POSTS.length===0&&P.LG.length===0};
P.toucher("allumer");await P.tic();
R.allumage_demande=P.LG.join()==="allumer";R.dit_allume=P.dit(/La TV s'allume/);R.pas_encore=P.POSTS.length===0;
await P.avancer(5000);R.attend=P.POSTS.length===0;
await P.avancer(12000);
R.lecture=P.POSTS.length===1&&P.POSTS[0].action==="lire"&&P.POSTS[0].tmdb===900001;R.dit_lecture=P.dit(/Lecture lancée/);
R.feuille_fermee=P.FE.open===false;R.plus_d_excuse=!P.dit(/touche encore/);R.ecran=P.rc()===1;R.un_seul_allumage=P.LG.length===1;return R""")
cas("même déroulé par un appel direct de lireTV (assistant, versions, une)", r"""
const P=await banc(F,{delai:4000});const p=P.window.lireTV(P.film,null,null,null);await P.tic();P.toucher("allumer");await P.avancer(10000);await p;
return {lecture:P.POSTS.length===1,dit:P.dit(/Lecture lancée/)}""")
cas("TV qui ne s'allume pas : délai dépassé, « La TV ne répond pas », aucune lecture", r"""
const P=await banc(F,{delai:-1});P.clic();await P.tic();P.toucher("allumer");await P.avancer(49000);
const R={attend_encore:P.FE.open===true&&P.POSTS.length===0};await P.avancer(6000);
R.dit=P.err(/La TV ne répond pas/);R.sans_lecture=P.POSTS.length===0;R.feuille_fermee=P.FE.open===false;R.pas_de_succes=!P.dit(/Lecture lancée|TV allumée/);return R""")
cas("allumage refusé par la station : dit, aucune lecture, feuille fermée", r"""
const P=await banc(F,{refusAllumage:true});P.clic();await P.tic();P.toucher("allumer");await P.avancer(3000);
return {dit:P.err(/station ne répond pas/),sans_lecture:P.POSTS.length===0,feuille_fermee:P.FE.open===false}""")
cas("appui répété sur « Allumer la TV et lire » : un seul allumage, une seule lecture", r"""
const P=await banc(F,{delai:6000});P.clic();await P.tic();P.toucher("allumer");P.toucher("allumer");await P.tic();P.toucher("allumer");await P.avancer(12000);
return {un_allumage:P.LG.length===1,une_lecture:P.POSTS.length===1}""")
cas("appui répété sur « Lire sur la TV » avant la feuille : une seule lecture", r"""
const P=await banc(F,{delai:6000});P.clic();P.clic();await P.tic();P.toucher("allumer");await P.avancer(12000);
return {un_allumage:P.LG.length===1,une_lecture:P.POSTS.length===1,dit:P.dit(/Lecture lancée/)}""")
cas("bouton Allumer de la télécommande déjà en attente : la feuille s'y raccroche, un seul allumage", r"""
const P=await banc(F,{delai:8000});P.window.__al();await P.avancer(1000);P.clic();await P.tic();P.toucher("allumer");await P.avancer(12000);
return {un_allumage:P.LG.length===1,une_lecture:P.POSTS.length===1}""")
cas("feuille fermée pendant l'attente : abandon voulu, dit, aucune lecture même quand la TV finit par s'allumer", r"""
const P=await banc(F,{delai:9000});P.clic();await P.tic();P.toucher("allumer");await P.avancer(3000);
const R={attente_visible:P.FE.open===true&&/La TV s'allume/.test(P.html())&&/data-r="non"/.test(P.html())};
P.f.close();await P.tic();R.dit=P.dit(/Lecture annulée/);await P.avancer(15000);
R.sans_lecture=P.POSTS.length===0;R.tv_allumee_dite=P.dit(/TV allumée/);R.pas_de_faux_succes=!P.dit(/Lecture lancée/);return R""")
cas("« Annuler » pendant l'attente : même abandon, dit", r"""
const P=await banc(F,{delai:9000});P.clic();await P.tic();P.toucher("allumer");await P.avancer(3000);P.toucher("non");await P.avancer(15000);
return {dit:P.dit(/Lecture annulée/),sans_lecture:P.POSTS.length===0,feuille_fermee:P.FE.open===false}""")
cas("après un abandon, nouvel appui pendant que la TV s'allume encore : la lecture part, un seul allumage", r"""
const P=await banc(F,{delai:20000});P.clic();await P.tic();P.toucher("allumer");await P.avancer(3000);P.f.close();await P.avancer(2000);
P.clic();await P.tic();P.toucher("allumer");await P.avancer(25000);
return {un_allumage:P.LG.length===1,une_lecture:P.POSTS.length===1,dit:P.dit(/Lecture lancée/)}""")
cas("box occupée par une lecture : après l'allumage, la confirmation de tv.js est posée puis la lecture part", r"""
const P=await banc(F,{delai:5000,boxOccupee:true});P.clic();await P.tic();P.toucher("allumer");await P.avancer(12000);
return {deux_envois:P.POSTS.length===2&&!P.POSTS[0].confirmer&&P.POSTS[1].confirmer===1,dit:P.dit(/Lecture lancée/),bouton_rearme:P.bouton.disabled===false}""")
cas("box occupée, remplacement refusé : rien n'est lancé, bouton réarmé", r"""
const P=await banc(F,{delai:5000,boxOccupee:true,confirmeBox:false});P.clic();await P.tic();P.toucher("allumer");await P.avancer(12000);
return {un_envoi:P.POSTS.length===1,pas_de_succes:!P.dit(/Lecture lancée/),bouton_rearme:P.bouton.disabled===false}""")
cas("« Lire quand même » : lecture sans allumage", r"""
const P=await banc(F,{});P.clic();await P.tic();P.toucher("lire");await P.avancer(3000);
return {lecture:P.POSTS.length===1,sans_allumage:P.LG.length===0,feuille_fermee:P.FE.open===false}""")
cas("« Annuler » ou feuille fermée avant de choisir : rien ne part, pas de message d'abandon", r"""
const P=await banc(F,{});P.clic();await P.tic();P.toucher("non");await P.avancer(3000);
const Q=await banc(F,{});Q.clic();await Q.tic();Q.f.close();await Q.avancer(3000);
return {annuler:P.POSTS.length===0&&P.LG.length===0&&P.M.length===0,fermee:Q.POSTS.length===0&&Q.LG.length===0&&Q.M.length===0}""")
cas("bouton de la fiche disparu pendant l'attente : on dit de retoucher (pas d'appui perdu en silence)", r"""
const P=await banc(F,{delai:5000});P.clic();await P.tic();P.toucher("allumer");await P.avancer(2000);P.bouton.isConnected=false;await P.avancer(10000);
return {dit:P.dit(/touche encore « Lire sur la TV »/),sans_lecture:P.POSTS.length===0}""")
cas("état de la TV inconnu ou feuilles absentes : la lecture part comme avant", r"""
const P=await banc(F,{etatInconnu:true});P.clic();await P.avancer(3000);
const Q=await banc(F,{sansFeuille:true});Q.clic();await Q.avancer(3000);
return {inconnu:P.POSTS.length===1&&P.FE.ouvertures===0,sans_feuille:Q.POSTS.length===1&&Q.LG.length===0}""")

print("1. fragments repris de tvlg.js et de tv.js")
manquants = [k for k, v in FRAGS.items() if v is None]
verifier("les %d fragments sont trouvés" % len(FRAGS), not manquants, manquants)
verifier("node présent", bool(NODE))

print("2. déroulé (node, fragments réels, feuille, réseau et horloge simulés)")
if NODE and not manquants:
    corps = ["try{RES[%d]=await (async()=>{%s\n})()}catch(e){RES[%d]={erreur:String(e&&e.stack||e).slice(0,300)}}" % (i, js, i)
             for i, (nom, js) in enumerate(CAS)]
    prog = ("process.on('unhandledRejection',()=>{});const F=" + json.dumps(FRAGS, ensure_ascii=False) + ";const RES={};" + BANC
            + "(async()=>{\n" + "\n".join(corps) + "\nprocess.stdout.write(JSON.stringify(RES));process.exit(0)})();")
    r = subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=50)
    try:
        res = json.loads(r.stdout)
    except ValueError:
        res = {}
        verifier("node rend un résultat lisible", False, (r.stderr or r.stdout)[-400:])
    for i, (nom, js) in enumerate(CAS):
        v = res.get(str(i))
        rate = [k for k, x in v.items() if x is not True] if isinstance(v, dict) else [v]
        verifier(nom, isinstance(v, dict) and bool(v) and not rate, "erreur : " + v["erreur"] if isinstance(v, dict) and "erreur" in v else rate)

print("3. garde-fous de lecture")
src = FRAGS["lecture"] or ""
verifier("les routes ne changent pas : tvlg.js n'appelle que /w/tv/lg", open(os.path.join(APP, "tvlg.js"), encoding="utf-8").read().count('"/w/tv') == 2)
verifier("la feuille ne répond plus « non » à la place d'un allumage en cours (issue décidée avant la fermeture)", "fait" in src and "touche encore" in src)
print("tv-allumer-lire : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
