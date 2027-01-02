/* heures_enfants.js (idée C, 26/12/2026) : heures permises et « encore un épisode puis c'est fini » du profil Enfants. Serveur : heures_enfants.py.
   Décision ferme de jmorin : JAMAIS de code ni de mot de passe. C'est un rappel visible, pas un verrou :
   1. profil Enfants : hors des heures, ou après le dernier épisode, la page affiche « C'est fini pour aujourd'hui » à la place des boutons
      pour lire (TV et téléphone) ; un toucher qui passerait quand même reçoit la même phrase ; la box n'est jamais commandée d'ici ;
   2. profil adulte : ligne « Heures des enfants » dans la feuille du profil (pastille en haut à droite) -> feuille de réglage.
   Lecture de l'état : au chargement, au retour dans l'application, à l'heure du prochain changement, et au premier geste quand la dernière
   lecture a plus de 5 min. Rien au repos (29/12) : aucun minuteur de fond, rien quand la page est masquée ; après un échec, les essais s'espacent.
   Un bloc n'est réécrit que si son contenu change (leçon du 25/12). */
(function(){
"use strict";
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const LS={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const enf=()=>typeof profil!=="undefined"&&profil==="enfants"||document.body.classList.contains("enfants");
const dire=(t,k)=>{if(t&&typeof msg==="function")msg(t,k||"ok")};
const URL_="/w/enfants/heures";
/* boutons qui lancent une lecture (TV ou téléphone) sur les écrans du profil Enfants */
const LECTURE=".tvb,.tv-bt,#d-une-tv,[data-tel-ep],.d-plus-ep,#tel-film,.opt.tel,[data-as=\"tv\"],[data-vi-tv],[data-vi-tel],[data-vgd],#se-suite,#d-principal>*";
const st=document.createElement("style");st.id="he-style";st.textContent=`
#he-bandeau{display:none;align-items:center;gap:12px;max-width:1180px;margin:0 0 12px;padding:16px;border-radius:var(--r,12px);background:var(--s1);color:var(--t1)}
body.enfants #he-bandeau.on{display:flex}
#he-bandeau .ic{flex:none;width:28px;height:28px;color:var(--t2)}#he-bandeau b{display:block;font-size:20px;font-weight:700;line-height:1.3}#he-bandeau span{display:block;margin-top:2px;font-size:16px;line-height:1.4;color:var(--t2)}
#he-bandeau.doux{padding:12px 16px}#he-bandeau.doux b{font-size:16px;font-weight:600}
main>#he-bandeau,body>#he-bandeau{margin:12px 16px 0}@media(min-width:1212px){body>#he-bandeau{margin:12px auto 0}}
body.enfants.he-repos :is(${LECTURE}){display:none!important}
body.enfants.he-repos #d-principal::before{content:var(--he-dit,"C'est fini pour aujourd'hui");display:block;white-space:pre-line;padding:16px;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font-size:16px;font-weight:600;line-height:1.45}
`;document.head.appendChild(st);

let V=null;try{V=JSON.parse(LS.get("he-etat")||"null")}catch(e){}
const bon=d=>d&&d.ok===true&&typeof d.permis==="boolean"&&d.plage&&d.encore?d:null;
V=bon(V);
let LU=0,MINUT=0,CHG=0,ECHECS=0;
/* heure du changement passée et pas de réponse neuve (hors connexion, serveur muet) : 1, 2, 4… minutes entre deux essais, 30 au plus */
const recul=()=>Math.min(1800000,60000*2**Math.min(ECHECS,5));
const passee=()=>!!(V&&V.bascule&&Date.now()/1000>=V.bascule);
async function lire(vieux=0){
  if(document.hidden||Date.now()-LU<vieux)return;LU=Date.now();
  let ok=false;
  try{const r=await fetch(URL_,{credentials:"same-origin",cache:"no-store"});if(r.ok){const d=bon(await r.json());if(d){ok=true;V=d;LS.set("he-etat",JSON.stringify(d))}}}catch(e){}   /* hors connexion : le dernier état connu reste */
  if(ok&&!passee())ECHECS=0;else if(passee())ECHECS++;
  if(ok)tout();else if(passee())minuterie();
}
/* état à l'instant : la dernière réponse, corrigée par l'heure du prochain changement (sans attendre le serveur) */
function maintenant(){
  if(!V)return {permis:true,titre:"",message:"",dernier:false};
  const passe=passee();
  if(passe&&!CHG&&!ECHECS&&!document.hidden){CHG=1;setTimeout(()=>{CHG=0;lire(30000)},800)}   /* une fois, à l'heure dite ; ensuite c'est la minuterie, espacée */
  if(!passe)return {permis:V.permis,titre:V.titre||"",message:V.message||"",dernier:!!(V.encore&&V.encore.dernier)};
  return V.permis?{permis:false,titre:"C'est fini pour aujourd'hui",message:"La télé revient demain.",dernier:false}:{permis:true,titre:"",message:"",dernier:false};   /* l'heure a tourné : la réponse suit */
}
const cssTxt=t=>'"'+String(t).replace(/["\\]/g,"\\$&").replace(/\n/g,"\\A ")+'"';

/* ---------- 1. profil Enfants ---------- */
function bandeau(){
  let b=document.getElementById("he-bandeau");
  const m=maintenant(),rien=!enf()||m.permis&&!m.dernier;
  const h=rien?"":m.permis?`${I("moon")}<div><b>${F(m.message)}</b></div>`:`${I("moon")}<div><b>${F(m.titre)}</b><span>${F(m.message)}</span></div>`;
  if(!b){if(!h){minuterie();return}b=document.createElement("div");b.id="he-bandeau";b.setAttribute("role","status")}
  /* place : sous « À la une » de l'accueil (l'image passe sous l'en-tête : au-dessus, le bandeau serait couvert) ; sinon au-dessus de la page */
  const une=$("#vue-accueil #d-une");
  if(une){if(b.previousElementSibling!==une)une.after(b)}else if(!b.isConnected){const mn=$("main");if(!mn)return;mn.before(b)}
  if(b.dataset.h!==h){b.dataset.h=h;b.innerHTML=h}
  const cl=h?(m.permis?"on doux":"on"):"";if(b.className!==cl)b.className=cl;
  const repos=enf()&&!m.permis;
  if(document.body.classList.contains("he-repos")!==repos)document.body.classList.toggle("he-repos",repos);
  const dit=repos?cssTxt(m.titre+"\n"+m.message):"";
  if(document.body.style.getPropertyValue("--he-dit")!==dit){if(dit)document.body.style.setProperty("--he-dit",dit);else document.body.style.removeProperty("--he-dit")}
  minuterie();
}
function minuterie(){
  clearTimeout(MINUT);if(!enf()||!V||!V.bascule||document.hidden)return;   /* page masquée : rien d'armé, visibilitychange reprend */
  const r=V.bascule*1000-Date.now(),ms=r>0?Math.min(6*3600e3,r+1500):recul();   /* déjà passée (hors connexion) : une minute, puis de plus en plus espacé */
  MINUT=setTimeout(()=>{if(document.hidden)return;if(passee()&&ECHECS){lire();return}bandeau();lire(30000)},ms);
}
document.addEventListener("visibilitychange",()=>{if(document.hidden){clearTimeout(MINUT);return}if(!enf())return;ECHECS=0;bandeau();lire(passee()?30000:300000)});
/* un toucher qui passerait quand même (bouton redessiné, menu) : la même phrase, rien n'est lancé */
document.addEventListener("click",e=>{
  if(!enf()||maintenant().permis)return;
  const b=e.target.closest(LECTURE.replace(",#d-principal>*",",#d-principal button")+",button[aria-label*=\"sur la TV\"],button[aria-label*=\"sur ce téléphone\"]");
  if(!b)return;e.preventDefault();e.stopImmediatePropagation();const m=maintenant();dire(m.titre+". "+m.message);
},true);
{const avant=window.lireTV;if(typeof avant==="function"&&!avant._he){
  const lireTV=async function(){
    if(enf()&&!maintenant().permis){const m=maintenant();dire(m.titre+". "+m.message);const b=arguments[3];if(b)b.disabled=false;return}
    const r=await avant.apply(this,arguments);if(enf())setTimeout(()=>lire(),1500);return r};   /* « encore un épisode » : celui-ci était le dernier */
  lireTV._he=1;window.lireTV=lireTV}}

/* ---------- 2. profil adulte : ligne et feuille de réglage ---------- */
const sousTxt=()=>{if(!V)return "Heures de télé, encore un épisode";const p=V.plage,e=V.encore;
  const a=p.actif?`De ${hTxt(p.debut)} à ${hTxt(p.fin)}`:"À toute heure";
  return a+(e.actif?(e.fini?" · fini pour aujourd'hui":" · encore un épisode"):"")};
const hTxt=hm=>{const m=/^(\d\d):(\d\d)$/.exec(hm||"");if(!m)return "";return (+m[1])+" h"+(m[2]!=="00"?" "+m[2]:"")};
function aUnEnfant(){try{const R=JSON.parse(LS.get("profils-reg")||"null");return !R||!Array.isArray(R.profils)||R.profils.some(p=>p&&p.enfant)}catch(e){return true}}
window.heuresEnfantsLigne=function(){
  if(enf()||!aUnEnfant())return "";
  setTimeout(async()=>{await lire(3000);const s=document.getElementById("pf-he-sous");if(s&&s.textContent!==sousTxt())s.textContent=sousTxt()},0);
  return `<button type="button" class="pf-ligne" data-pf-he>${I("moon")}<span class="pf-lib">Heures des enfants<small id="pf-he-sous">${E(sousTxt())}</small></span><span class="pf-chev">${I("chevron-right")}</span></button>`};
/* vague 3, lot 8 (intégration 27/12) : la feuille de réglage (rendreFeuille, poster, heuresEnfantsOuvrir) est dans heures_enfants_reglage.js,
   au second paquet ; la ligne ci-dessus reste ici (feuille du profil), et bouchons.js garde heuresEnfantsOuvrir en attente si on la touche trop tôt. */
window.heuresEnfantsInterne={get V(){return V},poser(d){V=d;LS.set("he-etat",JSON.stringify(d));LU=Date.now()},lire,bon,hTxt,$,E,F,I,enf,dire,URL_};

function tout(){bandeau();if($("#he-feuille[open]")&&window.heuresEnfantsRendre)window.heuresEnfantsRendre()}
document.addEventListener("retour-app",()=>lire(30000));
if(enf()){bandeau();setTimeout(()=>lire(),600);setTimeout(bandeau,3500)}   /* « À la une » arrive après le premier dessin : le bandeau passe dessous */
["pointerdown","keydown"].forEach(t=>addEventListener(t,()=>{if(enf()&&Date.now()-LU>300000)lire()},{capture:true,passive:true}));
})();
