/* fausse-page.js (rien-au-repos-20261229) : fausse page et horloge simulée pour essayer, hors navigateur et hors réseau, les scripts de la page
   qui relisent l'état tout seuls (télécommande, Salon, TV LG, pastille TV, quota, Mes disques, heures Enfants, Choisir ensemble, bande-annonce).
   - horloge : setTimeout / setInterval / Date pilotés à la main (avancer(ms)) ; chaque réveil est compté ;
   - page : éléments factices créés à la demande ; toute ÉCRITURE (innerHTML, textContent, attribut, classe, style, ajout, retrait) est notée
     avec l'heure simulée et l'état « masquée » du moment ;
   - réseau : fetch et j() factices, chaque requête est notée (adresse, heure, page masquée ou non) ; les réponses viennent du scénario.
   Rien ne sort de ce processus. */
"use strict";
const vm=require("vm"),fs=require("fs"),path=require("path");

function creer(opt){
  opt=opt||{};
  const P={t:1767000000000,minuteurs:new Map(),seq:1,reveils:0,requetes:[],ecritures:[],masquee:false,reponses:opt.reponses||{},nuls:new Set(opt.nuls||[]),tous:opt.tous||{},
    ecoutes:{document:{},window:{}},ids:new Map(),ouverts:new Set()};
  const vraiTimeout=setTimeout,vraiImmediate=setImmediate;
  /* ---------- horloge ---------- */
  const poserT=(f,ms,rep)=>{const id=P.seq++;P.minuteurs.set(id,{f,du:P.t+Math.max(0,+ms||0),rep:rep?Math.max(1,+ms||0):0});return id};
  const oterT=id=>{P.minuteurs.delete(id)};
  class FDate extends Date{constructor(...a){if(a.length)super(...a);else super(P.t)}static now(){return P.t}}
  const souffler=async()=>{for(let i=0;i<12;i++)await new Promise(r=>vraiImmediate(r))};
  P.avancer=async function(ms){
    const fin=P.t+ms;
    for(;;){
      let m=null,mid=0;P.minuteurs.forEach((x,id)=>{if(x.du<=fin&&(!m||x.du<m.du||(x.du===m.du&&id<mid))){m=x;mid=id}});
      if(!m)break;
      P.t=Math.max(P.t,m.du);
      if(m.rep)m.du=P.t+m.rep;else P.minuteurs.delete(mid);
      P.reveils++;
      try{m.f()}catch(e){P.erreurs.push(String(e&&e.stack||e))}
      await souffler();
    }
    P.t=fin;await souffler();
  };
  P.erreurs=[];P.crees=[];P.observateurs=[];
  /* ---------- éléments ---------- */
  const noter=(el,quoi)=>{P.ecritures.push({t:P.t,masquee:P.masquee,el:el._nom,quoi})};
  function classes(el){
    const S=new Set();
    return {contains:c=>S.has(c),
      add(...c){c.forEach(x=>{if(!S.has(x)){S.add(x);noter(el,"class+"+x)}})},
      remove(...c){c.forEach(x=>{if(S.has(x)){S.delete(x);noter(el,"class-"+x)}})},
      toggle(c,v){const veut=v===undefined?!S.has(c):!!v;if(veut!==S.has(c)){if(veut)S.add(c);else S.delete(c);noter(el,"class~"+c)}return veut},
      _S:S};
  }
  const INTERNE=new Set(["_nom","_enf","_att","_ec","_html","_pose","onclick","onchange","onload","onerror","onresult","onend","tabIndex","_ed","_h","_armeeBouton","_lu","_bouchon"]);
  function element(nom){
    const base={_nom:nom,_enf:new Map(),_att:new Map(),_ec:{},_html:undefined,open:false,hidden:false,disabled:false,isConnected:true,value:"",textContent:"",className:"",id:"",
      scrollTop:0,scrollLeft:0,paused:true};
    base.classList=classes(base);
    base.dataset=new Proxy({}, {set(o,k,v){o[k]=String(v);noter(base,"data-"+String(k));return true},deleteProperty(o,k){if(k in o){delete o[k];noter(base,"data-"+String(k))}return true}});
    const sty={};
    base.style=new Proxy(sty,{get(o,k){if(k==="setProperty")return (a,b)=>{o[a]=b;noter(base,"style:"+a)};if(k==="getPropertyValue")return a=>o[a]||"";if(k==="removeProperty")return a=>{if(a in o){delete o[a];noter(base,"style:"+a)}};return o[k]===undefined?"":o[k]},
      set(o,k,v){o[k]=String(v);noter(base,"style:"+String(k));return true}});
    const enfant=cle=>{if(!base._enf.has(cle))base._enf.set(cle,element(nom+" "+cle));return base._enf.get(cle)};
    const M={
      addEventListener(t,f){(base._ec[t]=base._ec[t]||[]).push(f)},removeEventListener(){},
      dispatchEvent(e){(base._ec[e.type]||[]).slice().forEach(f=>f(e));return true},
      getAttribute:a=>base._att.has(a)?base._att.get(a):null,hasAttribute:a=>base._att.has(a),
      setAttribute(a,v){base._att.set(a,String(v));noter(base,"attr:"+a)},removeAttribute(a){if(base._att.has(a)){base._att.delete(a);noter(base,"attr-"+a)}},
      querySelector(s){const k=nom+" "+s;if(P.nuls.has(s)||P.nuls.has(k))return null;return enfant(s)},
      querySelectorAll(s){const k=nom+" "+s;const n=P.tous[k]||P.tous[s]||0;return Array.from({length:n},(_,i)=>enfant(s+"["+i+"]"))},
      closest:()=>null,matches:()=>false,contains:()=>false,
      insertAdjacentHTML(_o,h){noter(base,"html+")},
      appendChild(c){noter(base,"enfant+");if(c&&c._nom!==undefined)c._pere=px;return c},append(){noter(base,"enfant+")},prepend(){noter(base,"enfant+")},
      insertBefore(c){noter(base,"enfant+");return c},after(){noter(base,"apres+")},before(){noter(base,"avant+")},
      remove(){noter(base,"retrait");base.isConnected=false;P.ids.forEach((v,k)=>{if(v===px){P.ids.delete(k);P.nuls.add("#"+k)}})},
      showModal(){base.open=true;P.ouverts.add(px)},
      close(){if(!base.open)return;base.open=false;P.ouverts.delete(px);(base._ec.close||[]).slice().forEach(f=>f({type:"close"}))},
      focus(){},blur(){},click(){(base._ec.click||[]).slice().forEach(f=>f({type:"click",target:px,preventDefault(){},stopPropagation(){}}))},
      scrollIntoView(){},setPointerCapture(){},getBoundingClientRect:()=>({left:0,top:0,width:100,height:100}),
      play(){base.paused=false;return Promise.resolve()},pause(){base.paused=true},load(){},
    };
    const px=new Proxy(base,{
      get(o,k){
        if(k in M)return M[k];
        if(k==="firstChild"||k==="firstElementChild"){if(o._html==="")return null;return enfant(":premier")}
        if(k==="lastChild"||k==="lastElementChild"){if(o._html==="")return null;return enfant(":dernier")}
        if(k==="previousElementSibling"||k==="nextElementSibling"||k==="parentElement"||k==="parentNode")return o[k]||null;
        if(k==="innerHTML")return o._html===undefined?"":o._html;
        if(k==="childNodes")return [enfant(":premier")];
        return o[k];
      },
      set(o,k,v){
        if(typeof k==="symbol"||INTERNE.has(k)||k.startsWith("_")){o[k]=v;return true}
        if(k==="innerHTML"){o._html=String(v);noter(o,"innerHTML");return true}
        if(k==="id"){o.id=v;P.ids.set(v,px);P.nuls.delete("#"+v);return true}
        if(k==="open"){o.open=!!v;if(v)P.ouverts.add(px);else P.ouverts.delete(px);return true}
        if(k==="src"||k==="muted"||k==="defaultMuted"||k==="playsInline"||k==="loop"||k==="preload"||k==="type"||k==="lang"||k==="interimResults"||k==="continuous"||k==="alt"||k==="decoding"||k==="href"||k==="title"||k==="value"){o[k]=v;return true}
        o[k]=v;noter(o,String(k));return true;
      }
    });
    return px;
  }
  const parId=id=>{if(P.nuls.has("#"+id))return null;if(!P.ids.has(id)){const e=element("#"+id);e.id=id;P.ids.set(id,e)}return P.ids.get(id)};
  const body=element("body"),head=element("head"),racine=element("html");
  const autres=new Map();
  function chercher(s){
    if(P.nuls.has(s))return null;
    let m=/^#([\w-]+)\[open\]$/.exec(s);if(m){if(P.nuls.has("#"+m[1])||!P.ids.has(m[1]))return null;const e=P.ids.get(m[1]);return e.open?e:null}
    m=/^#([\w-]+)$/.exec(s);if(m)return parId(m[1]);
    if(/\[open\]|:not\(|dialog/.test(s))return null;
    m=/^#([\w-]+) (.+)$/.exec(s);if(m){const e=parId(m[1]);return e?e.querySelector(m[2]):null}
    if(s==="main"||s==="body")return s==="body"?body:parId("__main");
    if(!autres.has(s))autres.set(s,element(s));return autres.get(s);
  }
  const ecouteur=nom=>({
    addEventListener(t,f){(P.ecoutes[nom][t]=P.ecoutes[nom][t]||[]).push(f)},removeEventListener(){},
    dispatchEvent(e){(P.ecoutes[nom][e.type]||[]).slice().forEach(f=>{try{f(e)}catch(x){P.erreurs.push(String(x&&x.stack||x))}});return true}});
  const document=Object.assign(ecouteur("document"),{
    body,head,documentElement:racine,readyState:"complete",activeElement:null,currentScript:null,
    getElementById:parId,querySelector:chercher,
    querySelectorAll(s){const n=P.tous[s]||0;return Array.from({length:n},(_,i)=>chercher(s+"["+i+"]"))},
    createElement(t){const e=element("<"+t+">");P.crees.push(e);return e}});
  Object.defineProperty(document,"hidden",{get:()=>P.masquee});Object.defineProperty(document,"visibilityState",{get:()=>P.masquee?"hidden":"visible"});
  const stock=new Map(Object.entries(opt.stock||{}));
  const localStorage={getItem:k=>stock.has(k)?stock.get(k):null,setItem(k,v){stock.set(k,String(v))},removeItem(k){stock.delete(k)}};
  /* ---------- réseau ---------- */
  const repondre=(u,o)=>{
    const chemin=String(u).split("?")[0],methode=(o&&o.method)||"GET";
    P.requetes.push({t:P.t,u:String(u),chemin,methode,masquee:P.masquee});
    let r=P.reponses[chemin];if(typeof r==="function")r=r(u,o,P);
    return r;
  };
  const fetch=async(u,o)=>{const r=repondre(u,o);if(r===undefined||r===null||r instanceof Error)throw (r instanceof Error?r:new TypeError("Failed to fetch"));
    return {ok:true,status:200,json:async()=>JSON.parse(JSON.stringify(r))}};
  const j=async(u)=>{const r=repondre(u);if(r===undefined||r===null||r instanceof Error)throw new TypeError("Failed to fetch");return JSON.parse(JSON.stringify(r))};
  /* ---------- contexte ---------- */
  const win=ecouteur("window");
  const G={console,document,localStorage,fetch,j,Promise,JSON,Math,Object,Array,String,Number,Boolean,RegExp,Error,TypeError,Set,Map,WeakMap,WeakSet,Symbol,Proxy,Reflect,isNaN,parseInt,parseFloat,
    Date:FDate,setTimeout:(f,ms)=>poserT(f,ms,false),clearTimeout:oterT,setInterval:(f,ms)=>poserT(f,ms,true),clearInterval:oterT,
    addEventListener:win.addEventListener,removeEventListener(){},dispatchEvent:win.dispatchEvent,
    navigator:{vibrate(){},connection:{}},location:{hash:"",port:"8480",reload(){}},history:{replaceState(){},state:null},
    matchMedia:()=>({matches:false,addEventListener(){}}),innerHeight:800,innerWidth:400,scrollX:0,scrollY:0,scrollTo(){},isSecureContext:true,
    MutationObserver:class{constructor(f){this.f=f}observe(){P.observateurs.push(this.f)}disconnect(){}},IntersectionObserver:class{observe(){}disconnect(){}},Event:class{constructor(t){this.type=t}},
    Image:class{set src(v){}},
    /* fonctions communes de la page (page.html) */
    $:s=>chercher(s),esc:s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]),
    msg(){},ic:n=>`<svg data-ic="${n}"></svg>`,hm:s=>{s=Math.max(0,Math.round(+s||0));return Math.floor(s/3600)+":"+String(Math.floor(s%3600/60)).padStart(2,"0")},
    urlOk:u=>typeof u==="string"&&/^(https:\/\/|\/w\/)/.test(u)?u:"",vib(){},KIDS:()=>opt.profil==="enfants",confirmerPage:async()=>true,
    profil:opt.profil||"parent",vueCour:opt.vue||"accueil",REP:{items:[]},LISTE:{items:[]},CARTES:new Map()};
  if(opt.profil==="enfants")body.classList._S.add("enfants");
  G.window=G;G.globalThis=G;G.self=G;
  Object.assign(G,opt.globaux||{});
  const ctx=vm.createContext(G);
  P.G=G;P.document=document;P.id=parId;P.chercher=chercher;P.body=body;
  P.charger=function(app,nom){vm.runInContext(fs.readFileSync(path.join(app,nom),"utf8"),ctx,{filename:nom})};
  P.evaluer=code=>vm.runInContext(code,ctx);
  P.emettre=function(cible,type,ev){const e=Object.assign({type,target:body,preventDefault(){},stopPropagation(){},stopImmediatePropagation(){}},ev||{});(cible==="window"?win:document).dispatchEvent(e)};
  P.masquer=async function(oui){P.masquee=!!oui;P.emettre("document","visibilitychange");await souffler()};
  P.souffler=souffler;
  /* compteurs entre deux instants */
  P.repere=()=>({r:P.requetes.length,e:P.ecritures.length,v:P.reveils});
  P.depuis=(rep,filtre)=>({requetes:P.requetes.slice(rep.r).filter(x=>!filtre||filtre.test(x.chemin)),ecritures:P.ecritures.slice(rep.e),reveils:P.reveils-rep.v});
  return P;
}
module.exports={creer};
