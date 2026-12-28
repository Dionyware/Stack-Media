/* vague 3, lots 5 et 6 (26/12) : fiches hors ligne, grosses copies hors du stockage local ; mesures légères du téléphone.
   Lot 5
   - Les copies des lectures (Médiathèque, Collections, Sorties, Ma liste… et les fiches) vont dans le cache « donnees-v1 » de la page
     (bien plus large que le stockage local, environ 5 Mo sous Safari), clé = adresse + profil de l'appareil. Seules « vue » et « vitrine »,
     lues avant tout au démarrage, restent dans le stockage local. Les anciennes copies « c:<profil>:/w/… » y sont déplacées une fois, puis retirées.
   - Fiches : les 30 dernières ouvertes, plus celles de Ma liste et de « Pour le voyage », par profil. Hors ligne, la fiche s'ouvre depuis la
     copie avec la ligne « Vu hors connexion, état du … » ; les boutons qui demandent la station sont coupés, et rien n'est envoyé.
   - navigator.storage.persist() demandé une fois, en application installée (Safari ne purge plus après 7 jours sans visite).
   - Profil Enfants : la clé porte le profil ; une copie d'un autre profil n'est jamais lue.
   Sans cache de page (adresse non sécurisée) : comportement d'avant (stockage local, pas de fiche gardée).
   Lot 6
   - Une mesure à l'ouverture et au retour au premier plan : temps, première affiche, nombre de requêtes, place utilisée, installée ou non,
     maison ou dehors. Rien qui identifie : ni profil, ni adresse, ni titre. Au plus une par minute, en keepalive. Profil Enfants : rien.
     Réglages › La station : « Ouverture sur ce téléphone : 0,6 s à la maison, 2,1 s dehors », et le réglage pour couper. */
"use strict";
(function(){
const LS={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v);return true}catch(e){return false}},del(k){try{localStorage.removeItem(k)}catch(e){}}};
const NOM="donnees-v1",MAXF=30,SYNC=/^\/w\/(vue|vitrine)\?/,FICHE=/^\/w\/fiche\?/;
const qui=()=>LS.get("qui")||"parent";
const enf=()=>document.body.classList.contains("enfants")||(typeof profil==="string"&&profil==="enfants");
const ok=()=>{try{return typeof caches!=="undefined"&&!!caches.open}catch(e){return false}};
const cle=(u,q)=>location.origin+"/__copie/"+encodeURIComponent(q||qui())+u;
const ouvrir=()=>caches.open(NOM);
const param=(u,k)=>{try{return new URL(u,location.origin).searchParams.get(k)||""}catch(e){return ""}};

/* ---------- index des fiches gardées (petit : adresse, date, titre) ---------- */
const cleIdx=q=>"hl:fiches:"+(q||qui());
function idx(q){try{const l=JSON.parse(LS.get(cleIdx(q))||"[]");return Array.isArray(l)?l:[]}catch(e){return []}}
async function epingles(){
  const s=new Set(),t=new Set();
  try{const c=await lire("/w/ma-liste?profil="+(enf()?"enfants":"parent"));for(const x of ((c&&c.d&&c.d.items)||[]))s.add((x.type||"")+":"+(+x.tmdb||0))}catch(e){}
  try{for(const x of JSON.parse(LS.get("voyage:"+qui())||"[]"))if(x&&x.t)t.add(String(x.t).toLowerCase())}catch(e){}
  return {s,t};
}
async function elaguer(q){
  const l=idx(q);if(l.length<=MAXF)return;
  const {s,t}=await epingles();let n=0;const garde=[],retire=[];
  for(const x of l){const ep=s.has(x.type+":"+x.tmdb)||(x.titre&&t.has(String(x.titre).toLowerCase()));if(ep||n<MAXF){garde.push(x);if(!ep)n++}else retire.push(x)}
  LS.set(cleIdx(q),JSON.stringify(garde));
  if(retire.length){const c=await ouvrir();for(const x of retire)await c.delete(cle(x.u,q))}
}
function noterFiche(u,d){
  const q=qui(),l=idx(q).filter(x=>x.u!==u);
  l.unshift({u,t:Date.now(),type:param(u,"type"),tmdb:+param(u,"tmdb")||0,titre:String((d&&d.titre)||"").slice(0,120)});
  LS.set(cleIdx(q),JSON.stringify(l));
  elaguer(q).catch(()=>{});
}

/* ---------- écrire et lire une copie ---------- */
async function lire(u,q){
  if(!ok())return null;
  try{const r=await (await ouvrir()).match(cle(u,q));if(!r)return null;const c=await r.json();return c&&c.d?c:null}catch(e){return null}
}
function garder(u,d){
  if(SYNC.test(u)||!ok()){                         /* démarrage instantané, ou pas de cache de page : comme avant */
    if(FICHE.test(u))return;
    if(typeof garderCopie==="function"&&typeof cleCopie==="function")garderCopie(cleCopie(u),JSON.stringify({t:Date.now(),d}));
    return;
  }
  const q=qui(),corps=JSON.stringify({t:Date.now(),d});
  const poser=()=>ouvrir().then(c=>c.put(cle(u,q),new Response(corps,{headers:{"Content-Type":"application/json"}})));
  poser().catch(async()=>{                         /* plein : on retire les fiches les plus anciennes, puis un nouvel essai */
    try{const l=idx(q),c=await ouvrir();for(const x of l.splice(Math.max(5,l.length-10)))await c.delete(cle(x.u,q));LS.set(cleIdx(q),JSON.stringify(l));await poser()}catch(e){}
  });
  LS.del("c:"+q+":"+u);                            /* l'ancienne copie du stockage local n'est plus utile */
  if(FICHE.test(u))noterFiche(u,d);
}
window.horsGarder=garder;
window.horsCopie=u=>{
  if(enf()&&param(u,"profil")!=="enfants")return Promise.resolve(null);   /* profil Enfants : jamais la copie d'un autre profil */
  return lire(u);
};

/* ---------- migration : anciennes copies « c:<profil>:/w/… » du stockage local -> cache de la page ---------- */
async function migrer(){
  if(!ok())return;
  const ks=[];
  try{for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i),m=/^c:([^:]+):(\/w\/[a-z-]+\?.*)$/.exec(k||"");if(m&&!SYNC.test(m[2]))ks.push([k,m[1],m[2]])}}catch(e){return}
  if(!ks.length)return;
  const c=await ouvrir();
  for(const [k,q,u] of ks){
    try{const v=LS.get(k);if(v&&/^\{"t":\d+/.test(v)&&!(await c.match(cle(u,q))))await c.put(cle(u,q),new Response(v,{headers:{"Content-Type":"application/json"}}))}catch(e){continue}
    LS.del(k);
  }
}

/* ---------- fiche vue hors connexion ---------- */
const ECRIT=new Set(["demander","prevenir","liste_auto","liste_ajouter","liste_retirer","ignorer","annuler","supprimer","ameliorer","pause_arreter","menage_selection","menage_supprimer"]);
const quand=t=>{const d=new Date(t);return d.toLocaleDateString("fr-FR",{day:"2-digit",month:"2-digit"})+" à "+d.toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})};
let STYLE=false;
function style(){if(STYLE)return;STYLE=true;const s=document.createElement("style");s.textContent=
`#fiche[data-hors] .hl-date{color:var(--t2,#B8B0A2)}
#fiche[data-hors] .hl-coupe,#fiche[data-hors] [data-en]{opacity:.5;cursor:not-allowed}
#fiche[data-hors] .hl-note{font-size:14px;color:var(--t2,#B8B0A2);margin:8px 0 0;flex-basis:100%}`;document.head.appendChild(s)}
window.ficheHors=t=>{
  const dlg=document.getElementById("fiche");if(!dlg)return;
  dlg.toggleAttribute("data-hors",!!t);if(!t)return;
  style();
  const m=dlg.querySelector("#f-corps .fiche-in .meta");
  if(m&&!dlg.querySelector(".hl-date"))m.insertAdjacentHTML("beforebegin",`<p class="meta hl-date" role="status">Vu hors connexion, état du ${quand(t)}</p>`);
  let n=0;
  dlg.querySelectorAll("#f-corps [data-a]").forEach(b=>{if(ECRIT.has(b.dataset.a)&&!b.disabled){b.disabled=true;b.classList.add("hl-coupe");b.title="Sans connexion";n++}});
  const a=dlg.querySelector("#f-corps .fiche-act");
  if(n&&a&&!a.querySelector(".hl-note"))a.insertAdjacentHTML("beforeend",`<p class="hl-note">Sans connexion : demander et Ma liste reviendront avec elle.</p>`);
};
const horsFiche=()=>!!document.querySelector("#fiche[data-hors][open]");
/* filet : fiche hors connexion ouverte = aucune écriture ne part vers la station (les boutons ajoutés par d'autres blocs compris) */
document.addEventListener("click",e=>{
  if(!horsFiche())return;const b=e.target.closest&&e.target.closest("#fiche [data-a]");
  const en=!b&&e.target.closest&&e.target.closest("#fiche [data-en]");   /* « Proposer à … » (à voir ensemble) */
  if((b&&ECRIT.has(b.dataset.a))||en){e.preventDefault();e.stopImmediatePropagation();if(window.msg)window.msg("Sans connexion : rien n'a été envoyé.","err")}
},true);
const f0=window.fetch.bind(window);
window.fetch=(u,o)=>{
  try{const m=String((o&&o.method)||(typeof u!=="string"&&u&&u.method)||"GET").toUpperCase(),url=typeof u==="string"?u:(u&&u.url)||"";
    const ch=url.startsWith(location.origin)?url.slice(location.origin.length):url;
    if(m!=="GET"&&ch.startsWith("/")&&!/^\/w\/journal-/.test(ch)&&horsFiche())return Promise.reject(new TypeError("sans connexion"))}catch(e){}
  return f0(u,o)};

/* ---------- stockage persistant, une fois, en application installée ---------- */
const installe=()=>!!((window.matchMedia&&matchMedia("(display-mode: standalone)").matches)||navigator.standalone);
function persister(){
  if(!installe()||LS.get("hl:persiste")||!(navigator.storage&&navigator.storage.persist))return;
  navigator.storage.persist().then(r=>LS.set("hl:persiste",r?"1":"0")).catch(()=>{});
}
const auRepos=f=>setTimeout(()=>{(window.requestIdleCallback||(g=>g()))(()=>f())},3000);
auRepos(()=>{migrer().catch(()=>{});persister()});
window.horsMigrer=migrer;   /* pour les essais */

/* ================================================================ lot 6 : mesures légères ================================================================ */
try{performance.setResourceTimingBufferSize&&performance.setResourceTimingBufferSize(1000)}catch(e){}
const appareil=()=>{const u=navigator.userAgent||"";return /iPhone/.test(u)?"iPhone":/iPad/.test(u)||(/Macintosh/.test(u)&&navigator.maxTouchPoints>1)?"iPad":/Android/.test(u)?"Android":/Windows/.test(u)?"Windows":/Mac OS X/.test(u)?"Mac":/Linux/.test(u)?"Linux":"autre"};
const lieu=()=>{const h=location.hostname;return /\.ts\.net$/.test(h)||/^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(h)?"dehors":"maison"};
const coupe=()=>LS.get("mesures")==="non";
const ms=x=>typeof x==="number"&&x>0&&x<120000?Math.round(x):undefined;
const IMG=/\/w\/img\/|image\.tmdb\.org|artworks\.thetvdb\.com/;
let LCP,CLS=0,CLSv=false;
try{const T=(window.PerformanceObserver&&PerformanceObserver.supportedEntryTypes)||[];   /* seulement si le navigateur les fournit */
  if(T.includes("largest-contentful-paint"))new PerformanceObserver(l=>{const e=l.getEntries();if(e.length)LCP=e[e.length-1].startTime}).observe({type:"largest-contentful-paint",buffered:true});
  if(T.includes("layout-shift")){CLSv=true;new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)CLS+=e.value}).observe({type:"layout-shift",buffered:true})}
}catch(e){}
async function envoyer(c){
  if(coupe()||enf()||navigator.onLine===false)return false;
  if(navigator.webdriver&&LS.get("hl:mesure:essai")!=="1")return false;   /* navigateur piloté (essais, garde de nuit) : ses temps ne sont pas ceux du téléphone */
  const t=Date.now(),der=+(LS.get("hl:mesure:t")||0);if(t-der<60000)return false;   /* au plus une par minute */
  LS.set("hl:mesure:t",String(t));
  try{if(navigator.storage&&navigator.storage.estimate){const e=await navigator.storage.estimate();c.stock_mo=Math.round((e.usage||0)/1e5)/10;c.quota_mo=Math.round((e.quota||0)/1e5)/10}}catch(e){}
  try{let n=0;for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);n+=k.length+(localStorage.getItem(k)||"").length}c.local_ko=Math.round(n*2/1024)}catch(e){}
  try{if(navigator.storage&&navigator.storage.persisted)c.persiste=!!(await navigator.storage.persisted())}catch(e){}   /* vague 3 reste (28/12) : seulement si le navigateur le dit */
  Object.assign(c,{appareil:appareil(),lieu:lieu(),installe:installe()});
  try{fetch("/w/journal-mesure",{method:"POST",credentials:"same-origin",keepalive:true,headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(c)}).catch(()=>{})}catch(e){}
  return true;
}
window.horsMesure=envoyer;   /* pour les essais */
function mesureOuverture(){
  const nav=(performance.getEntriesByType&&performance.getEntriesByType("navigation")[0])||null,tm=performance.timing||{};
  const r=(performance.getEntriesByType&&performance.getEntriesByType("resource"))||[];
  const im=r.filter(e=>IMG.test(e.name)&&e.responseEnd>0).map(e=>e.responseEnd);
  const fcp=(performance.getEntriesByName&&performance.getEntriesByName("first-contentful-paint")[0])||null;
  const c={type:"ouverture",ouverture_ms:ms(nav?nav.domContentLoadedEventEnd:(tm.domContentLoadedEventEnd-tm.navigationStart)),
    affiche_ms:im.length?ms(Math.min.apply(null,im)):undefined,fcp_ms:fcp?ms(fcp.startTime):undefined,lcp_ms:ms(LCP),requetes:r.length+1};
  if(CLSv)c.cls=Math.round(CLS*1000)/1000;
  envoyer(c);
}
if(document.readyState==="complete")setTimeout(mesureOuverture,5000);else addEventListener("load",()=>setTimeout(mesureOuverture,5000));
document.addEventListener("retour-app",()=>{
  const t0=performance.now();
  setTimeout(()=>{const r=((performance.getEntriesByType&&performance.getEntriesByType("resource"))||[]).filter(e=>e.startTime>=t0);
    const v=r.find(e=>/\/w\/vue\?/.test(e.name));envoyer({type:"retour",retour_ms:v?ms(v.responseEnd-t0):undefined,requetes:r.length})},4000);
});

/* ---------- Réglages › La station : une ligne « Ouverture sur ce téléphone », et le réglage ---------- */
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
async function reglages(f){
  if(enf())return;
  const c=f.querySelector(".d-feuille-c")||f;if(c.querySelector(".hl-mes"))return;
  const m=document.createElement("div");m.className="hl-mes";
  let d=null;try{const r=await fetch("/w/mesures?appareil="+appareil(),{credentials:"same-origin",cache:"no-store"});if(r.ok)d=await r.json()}catch(e){}
  for(let i=0;i<12&&!c.querySelector(".in-station .d-liste")&&f.open;i++)await new Promise(r=>setTimeout(r,250));   /* la rubrique « La station » arrive à part */
  if(c.querySelector(".hl-mes")||!f.open)return;
  /* vague 3 reste (28/12) : seconde ligne (installée, place, copies protégées, retour) ; sans mesure encore, on le dit au lieu de ne rien montrer */
  const non=coupe(),ligne=d&&d.ok&&d.texte?`<div class="d-ligne hl-mes-l">${ic_("smartphone")}<span class="d-lib">${e_(d.texte)}${d.detail?`<small>${e_(d.detail)}</small>`:""}${d.etat?`<small class="hl-mes-etat">${e_(d.etat)}</small>`:""}</span></div>`
    :d&&d.ok&&!d.n&&!non?`<div class="d-ligne hl-mes-l">${ic_("smartphone")}<span class="d-lib">Pas encore de mesure sur cet appareil<small>La prochaine ouverture de l'application la fera.</small></span></div>`:"";
  m.innerHTML=`<div class="d-seg" role="radiogroup" aria-label="Mesurer l'ouverture sur cet appareil">${[["oui","Mesurer l'ouverture"],["non","Ne pas mesurer"]].map(([v,l])=>`<button type="button" role="radio" data-hl-mes="${v}" aria-checked="${(non?"non":"oui")===v}">${l}</button>`).join("")}</div>`;
  m.addEventListener("click",ev=>{const b=ev.target.closest("[data-hl-mes]");if(!b)return;ev.stopPropagation();
    if(b.dataset.hlMes==="non")LS.set("mesures","non");else LS.del("mesures");
    m.querySelectorAll("[data-hl-mes]").forEach(x=>x.setAttribute("aria-checked",String(x===b)))});
  const st=c.querySelector(".in-station"),dl=st&&st.querySelector(".d-liste");
  if(dl){if(ligne)dl.insertAdjacentHTML("beforeend",ligne);st.appendChild(m)}
  else{m.insertAdjacentHTML("afterbegin",`<h3 class="d-groupe">Ce téléphone</h3>${ligne?`<div class="d-liste">${ligne}</div>`:""}`);c.appendChild(m)}
}
new MutationObserver(()=>{const f=document.querySelector("dialog.d-reglages[open]");if(f)reglages(f)}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});
})();
