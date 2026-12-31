/* gestes.js (pwa-suite-20261224, lot Goûts) : feuille « Pas pour moi » (appui long sur une affiche, menu de la fiche), écran « Tes goûts » (#gouts).
   Rien n'est supprimé de la médiathèque ; chaque geste s'annule. Pas pour le profil Enfants.
   Vague 3, lot 16 : démarrage d'un profil adulte (moins de 5 notes) : une ligne de l'accueil « Note dix titres que tu connais » ouvre une
   grille d'affiches (un toucher : J'aime, deux : J'adore, trois : retiré ; « Je n'aime pas » à part). Les notes passent par la route habituelle
   (noterTitre de notes.js, /w/noter) ; « Passer » ou « C'est fait » ne la remontrent plus sur cet appareil pour ce profil. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>typeof profil!=="undefined"&&profil==="enfants";
const L_=x=>Array.isArray(x)?x.filter(y=>y&&typeof y==="object"):[],T=x=>typeof x==="string"?x:"";
const main=$("main");if(!main)return;
const st=document.createElement("style");st.textContent=`
.ge-g{margin:20px 0 4px;font-size:14px;font-weight:600;color:var(--t2)}
.ge-e{display:flex;align-items:center;gap:12px;min-height:60px;padding:8px 0;border-bottom:1px solid var(--s2)}
.ge-e>span:not(.ge-v){flex:1;min-width:0}.ge-e b{display:block;font-size:16px;font-weight:600;line-height:1.3}.ge-e small{display:block;margin-top:2px;font-size:14px;line-height:1.4;color:var(--t2)}
.ge-v{flex:none;width:40px;height:60px;border-radius:6px;overflow:hidden;background:var(--s2);display:grid;place-items:center;color:var(--t2)}.ge-v img{width:100%;height:100%;object-fit:cover}.ge-v .ic{width:20px;height:20px}.ge-v.r{height:40px}
.ge-b{flex:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:44px;min-height:44px;padding:0 12px;border:0;border-radius:999px;background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.ge-b .ic{width:20px;height:20px}.ge-b[aria-pressed="true"]{background:var(--t1);color:var(--s0)}.ge-b:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
#ge-feuille .d-feuille-c{padding:0 16px 16px}
.ge-n{margin:0 0 8px;font-size:14px;line-height:1.45;color:var(--t2)}
.af-ap-non{min-height:44px;border:0;border-radius:12px;background:var(--s2);color:var(--t1);font:inherit;font-size:16px;font-weight:600;cursor:pointer}
body.enfants #menu-plus [data-mv="gouts"]{display:none!important}
#ge-dep{display:flex;align-items:center;gap:8px;margin:16px 0 0;padding:0 16px}
#ge-dep .ge-dep-o{flex:1;min-width:0;display:flex;align-items:center;gap:12px;min-height:64px;padding:8px 16px;border:0;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font:inherit;font-weight:600;text-align:left;cursor:pointer}
#ge-dep .ge-dep-o .ic{width:22px;height:22px;flex:none;color:var(--t2)}#ge-dep .ge-dep-o span{flex:1;min-width:0}
#ge-dep .ge-dep-o small{display:block;margin-top:2px;font-size:14px;font-weight:400;color:var(--t2)}
#ge-dep .ge-dep-p{flex:none;min-height:44px;min-width:44px;padding:0 12px;border:0;border-radius:999px;background:none;color:var(--t2);font:inherit;font-size:14px;cursor:pointer}
body.enfants #ge-dep{display:none!important}
#ge-dep-f .d-feuille-c{padding:0 16px 16px}
.ge-dep-g{list-style:none;margin:8px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:14px 10px}
.ge-dep-g li{min-width:0;display:flex;flex-direction:column;gap:4px}
.ge-dep-a{position:relative;display:block;width:100%;aspect-ratio:2/3;padding:0;border:0;border-radius:8px;overflow:hidden;background:var(--s2);cursor:pointer}
.ge-dep-a img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.ge-dep-a .sansimg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:6px;font-size:12px;color:var(--t2);text-align:center}
.ge-dep-a b{position:absolute;left:6px;top:6px;max-width:calc(100% - 12px);padding:3px 8px;border-radius:999px;background:rgba(0,0,0,.72);color:#F2EEE6;font-size:12px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ge-dep-a b:empty{display:none}
.ge-dep-a[data-niv="aime"],.ge-dep-a[data-niv="adore"]{outline:2px solid var(--t1);outline-offset:2px}
.ge-dep-n{font-size:14px;font-weight:600;line-height:1.25;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.ge-dep-x{min-height:44px;padding:0 6px;border:0;border-radius:10px;background:none;color:var(--t2);font:inherit;font-size:12px;text-align:left;cursor:pointer}
.ge-dep-x[aria-pressed="true"]{color:var(--t1);font-weight:600}
.ge-dep-fin{display:flex;align-items:center;gap:12px;position:sticky;bottom:0;margin:12px -16px -16px;padding:12px 16px calc(12px + env(safe-area-inset-bottom));background:var(--s1)}
.ge-dep-fin span{flex:1;min-width:0;font-size:14px;color:var(--t2)}
.ge-dep-fin button{min-height:48px;padding:0 20px;border:0;border-radius:12px;background:var(--laiton);color:var(--sur-laiton,#15100A);font:inherit;font-size:16px;font-weight:600;cursor:pointer}
`;document.head.appendChild(st);
const lire=async ch=>{try{const r=await fetch(ch,{credentials:"same-origin"});const d=r.ok?await r.json():null;return d&&d.ok===true?d:null}catch(e){return null}};
async function poster(ch,c){let d=null;try{const r=await fetch(ch,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(c)});d=await r.json()}catch(e){}
  if(!d||!d.ok){if(typeof msg==="function")msg((d&&d.message)||"Pas enregistré pour l'instant. Réessaie dans un moment.","err");return null}return d}
const cleDe=o=>(o.type==="tv"?"serie-":"film-")+(+o.tmdb);
function retirer(o,non){   /* l'affiche quitte tout de suite les rayons de suggestions (jamais « Reprendre », « Nouveau » ni la Médiathèque) */
  document.querySelectorAll(`.ac-rayons .ac-c[data-k],#s-pourtoi [data-k],#vue-pour-toi [data-k]`).forEach(b=>{const x=typeof CARTES!=="undefined"&&CARTES.get(b.dataset.k);
    if(x&&x.type===o.type&&+x.tmdb===+o.tmdb){const c=b.closest("li,.tuile");if(c)c.hidden=non}})}
async function geste(c,o,avant){
  const d=await poster("/w/gouts/geste",c);if(!d)return false;
  if(avant)avant();   /* parcours-20261227 : la feuille se ferme AVANT le message, sinon « Annuler » est posé dans la feuille et disparaît avec elle */
  if(o&&c.sorte==="titre")retirer(o,c.geste==="pas_pour_moi");
  if(c.geste==="annuler"||!window.annulable){if(typeof msg==="function")msg(d.message,"ok")}
  else window.annulable(d.message,async()=>{const r=await poster("/w/gouts/geste",Object.assign({},c,{geste:"annuler"}));if(r){if(o)retirer(o,false);msg(r.message,"ok");if(document.body.dataset.vue==="gouts")charger()}});
  return true}

/* ---------- feuille d'un titre ---------- */
let DEM=0;
async function ouvrir(o){
  if(enf()||!o||!+o.tmdb||typeof window.designFeuille!=="function")return;
  const n=++DEM,f=window.designFeuille("ge-feuille","Affiner tes goûts"),c=$(".d-feuille-c",f);
  const S=[{sorte:"titre",cle:cleDe(o),nom:T(o.titre)||"Ce titre",etat:""}];
  const rendre=()=>{const l=(x,i)=>`<div class="ge-e"><span><b>${F(x.nom)}</b><small>${x.sorte==="titre"?"Ce titre":x.sorte==="genre"?"Genre":"Personne"}</small></span>
      <button type="button" class="ge-b" data-ge="${i}" data-g="plus_comme_ca" aria-pressed="${x.etat==="voulu"}" aria-label="${E("Plus comme ça : "+x.nom)}">${I("thumbs-up")}</button>
      <button type="button" class="ge-b" data-ge="${i}" data-g="pas_pour_moi" aria-pressed="${x.etat==="ecarte"}" aria-label="${E("Pas pour moi : "+x.nom)}">${I("thumbs-down")}${i?"":"Pas pour moi"}</button></div>`;
    c.innerHTML=`<p class="ge-n">Un titre écarté ne t'est plus proposé. Un genre ou une personne passent après le reste. Rien n'est supprimé.</p>${S.map(l).join("")}`};
  c.onclick=async e=>{const b=e.target.closest("[data-ge]");if(!b)return;const x=S[+b.dataset.ge],deja=b.getAttribute("aria-pressed")==="true";
    const corps=x.sorte==="titre"?{sorte:"titre",cle:x.cle,nom:x.nom}:{sorte:x.sorte,valeur:x.nom};corps.geste=deja?"annuler":b.dataset.g;
    b.disabled=true;const ok=await geste(corps,o,corps.sorte==="titre"&&corps.geste==="pas_pour_moi"?()=>f.close():null);b.disabled=false;if(!ok)return;
    x.etat=deja?"":b.dataset.g==="pas_pour_moi"?"ecarte":"voulu";if(!(x.sorte==="titre"&&x.etat==="ecarte"))rendre()};
  rendre();if(!f.open)f.showModal();
  const d=await lire(`/w/gouts/sujets?type=${o.type==="tv"?"tv":"movie"}&tmdb=${+o.tmdb}`);
  if(!d||n!==DEM||!f.open)return;
  S[0].etat=d.titre?T(d.titre.etat):"";
  L_(d.genres).forEach(g=>S.push({sorte:"genre",nom:T(g.valeur),etat:T(g.etat)}));L_(d.personnes).forEach(g=>S.push({sorte:"personne",nom:T(g.valeur),etat:T(g.etat)}));rendre()}
window.goutsOuvrir=ouvrir;
document.addEventListener("click",e=>{const b=e.target.closest("[data-ge-ouvrir]");if(!b)return;
  const o=typeof CARTES!=="undefined"&&CARTES.get(b.dataset.geOuvrir);if(o)setTimeout(()=>ouvrir(o),30)});

/* ---------- écran « Tes goûts » ---------- */
const v=document.createElement("div");v.className="vue";v.id="vue-gouts";v.hidden=true;main.appendChild(v);
const orig=window.montrerVue;
window.montrerVue=function(x){
  if(x!=="gouts")return orig.apply(this,arguments);
  if(enf())return orig.call(this,"accueil");
  vueCour="gouts";document.body.dataset.vue="gouts";document.querySelectorAll(".vue").forEach(el=>el.hidden=el!==v);scrollTo({top:0});charger()};
let G=[];
async function charger(){
  if(!v.childElementCount)v.innerHTML=`<p class="ge-n" aria-live="polite">Chargement…</p>`;
  const d=await lire("/w/gouts");
  if(!d){v.innerHTML=`<div class="nc-vide">${I("heart")}<b>Pas lisible pour l'instant</b><button type="button" class="ge-b" data-ge-re>Réessayer</button></div>`;return}
  G=L_(d.ecartes).concat(L_(d.voulus));
  const l=(x,i)=>`<li class="ge-e"><span class="ge-v${x.sorte==="titre"?"":" r"}">${/^(https:\/\/|\/w\/img\/)/.test(T(x.affiche))?`<img src="${E(x.affiche)}" alt="" width="40" height="60" loading="lazy">`:I(x.sorte==="personne"?"user-round":x.sorte==="titre"?"film":"layers")}</span><span><b>${F(T(x.nom))}</b><small>${F(T(x.phrase))}</small></span><button type="button" class="ge-b" data-ge-an="${i}" aria-label="${E("Annuler : "+T(x.nom))}">Annuler</button></li>`;
  const n=L_(d.ecartes).length,bl=(t,L,o)=>L.length?`<h2 class="ge-g">${t}</h2><ul class="nc-l">${L.map((x,i)=>l(x,i+o)).join("")}</ul>`:"";
  v.innerHTML=`<p class="ge-n">Ce que tu as écarté ou demandé en plus, pour ce profil.</p>`+(G.length?bl("Pas pour toi",L_(d.ecartes),0)+bl("Plus comme ça",L_(d.voulus),n)
    :`<div class="nc-vide">${I("heart")}<b>Rien d'écarté</b><span>Garde le doigt sur une affiche, puis touche « Pas pour moi ». Le titre ne te sera plus proposé.</span></div>`)}
v.addEventListener("click",async e=>{
  if(e.target.closest("[data-ge-re]"))return charger().then(()=>{if(v.querySelector("[data-ge-re]"))msg("Toujours pas lisible : réessaie dans un moment.","err")});   /* 29/12 : plus d'appui muet */
  const b=e.target.closest("[data-ge-an]");if(!b)return;const x=G[+b.dataset.geAn];if(!x)return;b.disabled=true;
  const o=x.sorte==="titre"?{type:x.type,tmdb:x.tmdb}:null;
  if(await geste(x.sorte==="titre"?{sorte:"titre",cle:x.cle,nom:x.nom,geste:"annuler"}:{sorte:x.sorte,valeur:x.valeur,geste:"annuler"},o))charger();else b.disabled=false});
const aller=()=>{if(location.hash!=="#gouts")history.pushState(null,"","#gouts");window.montrerVue("gouts",true)};
function entree(){const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="gouts"]'))return;const g=mp.querySelector(".d-liste");if(!g)return;
  const a=document.createElement("a");a.href="#gouts";a.dataset.mv="gouts";a.innerHTML=`${I("thumbs-up")}<span>Tes goûts<small>Ce que tu as écarté ou demandé en plus</small></span>`;
  a.addEventListener("click",ev=>{ev.preventDefault();aller()});const ap=g.querySelector('[data-mv="nuit"]')||g.lastElementChild;if(ap)ap.after(a);else g.append(a)}
setTimeout(entree,300);addEventListener("load",()=>setTimeout(entree,350));

if(location.hash==="#gouts")window.montrerVue("gouts",true);

/* ---------- vague 3, lot 16 : démarrage d'un profil adulte ---------- */
const LIB={aime:"J'aime",adore:"J'adore",aime_pas:"Je n'aime pas"};
const quiDep=()=>{try{return window.QUI||"parent"}catch(e){return "parent"}};
const cleDep=()=>"gouts-depart:"+quiDep();
const stDep={get(){try{return localStorage.getItem(cleDep())||""}catch(e){return "x"}},set(v){try{localStorage.setItem(cleDep(),v)}catch(e){}}};
/* niveau suivant d'un toucher sur l'affiche : fonction pure (essai : scripts/tests/pwa-depart-20261226-tests.py) */
function nivSuivant(n){return n==="aime"?"adore":n==="adore"?"":"aime"}
let DEP=null,NOTES_DEP={};
function ligneDep(){
  if(enf()||!DEP||!DEP.montrer||stDep.get())return;
  const vA=$("#vue-accueil");if(!vA||$("#ge-dep"))return;
  const s=document.createElement("section");s.id="ge-dep";s.setAttribute("aria-label","Faire connaissance");
  s.innerHTML=`<button type="button" class="ge-dep-o" data-ge-dep>${I("star")}<span>Note dix titres que tu connais<small>Deux minutes, pour que « Pour toi » te ressemble.</small></span>${I("chevron-right")}</button><button type="button" class="ge-dep-p" data-ge-dep-passer>Passer</button>`;
  const ref=$("#ac-rayons");if(ref&&ref.parentNode===vA)vA.insertBefore(s,ref);else vA.prepend(s)}
function retirerDep(v){stDep.set(v);const s=$("#ge-dep");if(s)s.remove()}
async function chargerDep(){
  if(enf()||stDep.get())return;
  const d=await lire("/w/gouts/depart");if(!d||!Array.isArray(d.titres))return;
  DEP={montrer:d.montrer===true,titres:L_(d.titres).filter(x=>(x.type==="movie"||x.type==="tv")&&+x.tmdb>0&&T(x.titre))};
  ligneDep()}
function feuilleDep(){
  if(enf()||!DEP||typeof window.designFeuille!=="function")return;
  const f=window.designFeuille("ge-dep-f","Ce que tu connais"),c=$(".d-feuille-c",f);
  const nb=()=>Object.values(NOTES_DEP).filter(Boolean).length;
  const pied=()=>{const n=nb();return n?`${n} noté${n>1?"s":""}${n<10?` sur 10`:""}. « Pour toi » en tiendra compte à sa prochaine mise à jour.`:"Un toucher : J'aime. Deux : J'adore. Passe ceux que tu ne connais pas."};
  const carte=(x,i)=>{const n=NOTES_DEP[x.type+":"+x.tmdb]||"",u=T(x.poster);
    return `<li><button type="button" class="ge-dep-a" data-dep="${i}" data-niv="${n}" aria-label="${E(x.titre+(x.annee?" ("+x.annee+")":"")+" : "+(LIB[n]||"pas noté")+". Toucher pour "+(LIB[nivSuivant(n==="aime_pas"?"":n)]||"retirer la note"))}">${/^(https:\/\/|\/w\/img\/)/.test(u)?`<img src="${E(u)}" alt="" loading="lazy" decoding="async">`:`<span class="sansimg">${E(x.titre)}</span>`}<b>${E(LIB[n]||"")}</b></button>
      <span class="ge-dep-n">${F(x.titre)}</span><button type="button" class="ge-dep-x" data-dep-non="${i}" aria-pressed="${n==="aime_pas"}">Je n'aime pas</button></li>`};
  const rendre=()=>{c.innerHTML=`<p class="ge-n">Des titres très connus de ta médiathèque. Note ceux que tu as vus ; les notes vont dans « Mes notes », comme d'habitude.</p>
    <ul class="ge-dep-g">${DEP.titres.map(carte).join("")}</ul><div class="ge-dep-fin"><span id="ge-dep-pied" aria-live="polite">${E(pied())}</span><button type="button" data-dep-fin>C'est fait</button></div>`};
  const maj=(i)=>{const x=DEP.titres[i],li=c.querySelector(`[data-dep="${i}"]`);if(!x||!li)return;const r=li.closest("li"),nv=document.createElement("ul");nv.innerHTML=carte(x,i);r.replaceWith(nv.firstElementChild);
    const p=$("#ge-dep-pied",c);if(p)p.textContent=pied()};
  c.onclick=async e=>{
    if(e.target.closest("[data-dep-fin]")){f.close();retirerDep("fait");if(nb()&&typeof msg==="function")msg("Merci : « Pour toi » en tiendra compte à sa prochaine mise à jour.","ok");return}
    const a=e.target.closest("[data-dep]"),b=e.target.closest("[data-dep-non]");if(!a&&!b)return;
    const i=+(a||b).dataset[a?"dep":"depNon"],x=DEP.titres[i];if(!x||typeof window.noterTitre!=="function")return;
    const k=x.type+":"+x.tmdb,cur=NOTES_DEP[k]||"",niv=a?nivSuivant(cur==="aime_pas"?"":cur):(cur==="aime_pas"?"":"aime_pas");
    const d=await window.noterTitre({type:x.type,tmdb:+x.tmdb,titre:x.titre,annee:x.annee||null},niv||"aucune",a||b);
    if(d&&d.ok!==false){NOTES_DEP[k]=niv;maj(i)}};
  rendre();if(!f.open)f.showModal()}
document.addEventListener("click",e=>{
  if(e.target.closest("[data-ge-dep-passer]")){retirerDep("passe");if(typeof msg==="function")msg("D'accord. Tu pourras noter des titres depuis leur fiche.","ok");return}
  if(e.target.closest("[data-ge-dep]"))feuilleDep()});
window.goutsDepart=feuilleDep;
if(document.readyState==="complete")setTimeout(chargerDep,1200);else addEventListener("load",()=>setTimeout(chargerDep,1200));
})();
