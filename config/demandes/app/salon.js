/* salon.js (idees-vague2-b, 26/12/2026) : mode « Salon », la télécommande en grand pour une tablette posée au salon (lisible à 2 m).
   Ouvert par l'adresse /#salon (raccourci de l'icône, app « Raccourcis ») ou par le bouton plein écran de la télécommande.
   Ce qui passe (affiche, titre, barre de lecture, heure de fin), pavé, lecture/pause, -30 s / +30 s, volume, langue et sous-titres, Allumer/Éteindre la TV.
   AUCUNE commande nouvelle : seulement celles qui existent déjà (POST /w/tv/rc : haut, bas, gauche, droite, ok, retour, bascule, reculer, avancer,
   volume_plus, volume_moins, muet, audio, soustitres ; POST /w/tv/lg : allumer, eteindre) ; lectures GET /w/tv/riche et /w/tv/lg.
   Rien ne part sans un geste. Écran gardé allumé pendant une lecture quand l'appareil le permet (verrou d'écran du navigateur).
   Sortie : bouton « Fermer », retour du téléphone, Échap, ou glisser vers le bas depuis le haut de l'écran.
   Un élément n'est réécrit que si son contenu change (au repos : aucune écriture). */
"use strict";
(function(){
const $=s=>document.querySelector(s);
const E=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const S=p=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
/* icônes Lucide, licence ISC (https://lucide.dev) */
const IC={haut:'<path d="m18 15-6-6-6 6"/>',bas:'<path d="m6 9 6 6 6-6"/>',gauche:'<path d="m15 18-6-6 6-6"/>',droite:'<path d="m9 18 6-6-6-6"/>',
  retour:'<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',play:'<polygon points="6 3 20 12 6 21 6 3"/>',pause:'<rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/>',
  x:'<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',power:'<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>',info:'<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  vm:'<path d="M11 4.7a.7.7 0 0 0-1.2-.5L6.4 7.6A1.4 1.4 0 0 1 5.4 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.4a1.4 1.4 0 0 1 1 .4l3.4 3.4a.7.7 0 0 0 1.2-.5z"/><path d="M16 9a5 5 0 0 1 0 6"/>',
  vp:'<path d="M11 4.7a.7.7 0 0 0-1.2-.5L6.4 7.6A1.4 1.4 0 0 1 5.4 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.4a1.4 1.4 0 0 1 1 .4l3.4 3.4a.7.7 0 0 0 1.2-.5z"/><path d="M16 9a5 5 0 0 1 0 6"/><path d="M19.4 18.4a9 9 0 0 0 0-12.7"/>',
  muet:'<path d="M11 4.7a.7.7 0 0 0-1.2-.5L6.4 7.6A1.4 1.4 0 0 1 5.4 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.4a1.4 1.4 0 0 1 1 .4l3.4 3.4a.7.7 0 0 0 1.2-.5z"/><line x1="22" x2="16" y1="9" y2="15"/><line x1="16" x2="22" y1="9" y2="15"/>',
  langue:'<path d="m5 8 6 6"/><path d="m4 14 6-6 2-3"/><path d="M2 5h12"/><path d="M7 2h1"/><path d="m22 22-5-10-5 10"/><path d="M14 18h6"/>',
  st:'<rect width="18" height="14" x="3" y="5" rx="2"/><path d="M7 15h4M15 15h2M7 11h2M13 11h4"/>',
  grand:'<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>'};
const I=n=>S(IC[n]);
const hm=s=>{s=Math.max(0,s|0);const h=s/3600|0,m=(s%3600)/60|0,x=s%60;return(h?h+":"+String(m).padStart(2,"0"):m)+":"+String(x).padStart(2,"0")};
const vib=n=>{try{navigator.vibrate&&navigator.vibrate(n)}catch(e){}};
const ok=u=>typeof urlOk==="function"?urlOk(u):(/^(https:\/\/|\/w\/img\/)/.test(u||"")?u:"");
const P=()=>typeof profil==="string"?profil:"parent";
const dire=(t,e)=>{if(typeof msg==="function")msg(t,e||"")};

document.head.insertAdjacentHTML("beforeend",`<style id="salon-style">
#salon{position:fixed;inset:0;width:100vw;max-width:none;height:100dvh;max-height:none;margin:0;padding:0;border:0;border-radius:0;background:var(--s0);color:var(--t1);overflow:hidden}
#salon::backdrop{background:var(--s0)}
#salon .sl-fond{position:absolute;inset:-40px;background:var(--sl-img,none) center/cover no-repeat;filter:blur(40px) saturate(1.1);opacity:.28;pointer-events:none}
html[data-theme="clair"] #salon .sl-fond{opacity:.18}
#salon .sl-in{position:relative;display:grid;grid-template-rows:auto auto 1fr;gap:20px;height:100%;box-sizing:border-box;overflow-y:auto;
  padding:max(16px,env(safe-area-inset-top)) max(20px,env(safe-area-inset-right)) max(20px,env(safe-area-inset-bottom)) max(20px,env(safe-area-inset-left));touch-action:manipulation}
#salon button{border:0;font:inherit;color:var(--t1);background:var(--s2);cursor:pointer;touch-action:manipulation;user-select:none;-webkit-user-select:none;-webkit-tap-highlight-color:transparent}
#salon:focus{outline:none}#salon button:focus-visible{outline:3px solid var(--laiton);outline-offset:3px}
#salon button:active:not(:disabled){transform:scale(.96)}
#salon button:disabled{opacity:.45}
#salon svg{width:32px;height:32px;flex:none}
.sl-haut{display:flex;align-items:center;gap:12px;min-height:56px}
.sl-tv{flex:1;min-width:0;white-space:nowrap;display:flex;align-items:center;gap:10px;font-size:20px;color:var(--t2)}
.sl-tv i{width:12px;height:12px;border-radius:50%;background:var(--t3);flex:none}.sl-tv.on i{background:var(--ok)}
.sl-haut button{min-height:56px;min-width:56px;border-radius:999px;display:inline-flex;align-items:center;justify-content:center;gap:10px;padding:0 20px;font-size:20px;font-weight:600}
#salon .sl-haut .sl-rond{padding:0;width:56px;background:transparent}
.sl-lec{display:grid;grid-template-columns:auto 1fr;gap:24px;align-items:center;min-width:0}
.sl-aff{width:clamp(110px,22vw,260px);aspect-ratio:2/3;border-radius:12px;overflow:hidden;background:var(--s2);box-shadow:0 12px 40px rgba(0,0,0,.45)}
.sl-aff:empty{display:none}.sl-aff img{width:100%;height:100%;object-fit:cover;display:block}
.sl-txt{min-width:0}
.sl-t{margin:0;font-size:clamp(28px,4.2vw,56px);font-weight:700;line-height:1.08;letter-spacing:-.01em;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
.sl-s{margin:8px 0 0;font-size:clamp(18px,2.2vw,28px);color:var(--t2);line-height:1.25}
.sl-barre{height:10px;border-radius:5px;background:var(--s3);margin:20px 0 10px;overflow:hidden}.sl-barre i{display:block;height:100%;width:100%;background:var(--laiton);transform-origin:0 50%;transform:scaleX(0);transition:transform .6s linear}
.sl-temps{display:flex;justify-content:space-between;gap:12px;font-size:clamp(18px,2.2vw,28px);font-variant-numeric:tabular-nums;color:var(--t2)}
.sl-temps b{color:var(--t1);font-weight:600}
.sl-rien{font-size:clamp(24px,3.4vw,40px);font-weight:600;margin:0}.sl-rien+p{font-size:20px;color:var(--t2);margin:8px 0 0}
.sl-cmd{display:grid;grid-template-columns:auto 1fr;gap:24px 40px;align-items:center;align-content:center}
.sl-pad{display:grid;grid-template-columns:repeat(3,var(--k));grid-template-rows:repeat(3,var(--k));gap:10px;--k:clamp(72px,10vw,112px);justify-content:center}
.sl-pad button{border-radius:24px;display:grid;place-items:center}
.sl-pad [data-k="haut"]{grid-area:1/2}.sl-pad [data-k="gauche"]{grid-area:2/1}#salon .sl-pad [data-k="ok"]{grid-area:2/2;border-radius:50%;font-size:28px;font-weight:700;background:var(--s3)}
.sl-pad [data-k="droite"]{grid-area:2/3}.sl-pad [data-k="bas"]{grid-area:3/2}#salon .sl-pad [data-k="retour"]{grid-area:3/1;background:transparent;font-size:16px;display:flex;flex-direction:column;gap:2px}
.sl-pad svg{width:40px;height:40px}.sl-pad [data-k="retour"] svg{width:30px;height:30px}
.sl-droite{display:grid;gap:16px;min-width:0}
.sl-tr,.sl-vol,.sl-pi{display:grid;grid-template-columns:1fr 1.4fr 1fr;gap:12px}
.sl-pi[hidden]{display:none}
.sl-pi{grid-template-columns:1fr 1fr}
.sl-tr button,.sl-vol button,.sl-pi button{min-height:88px;border-radius:20px;display:flex;align-items:center;justify-content:center;gap:10px;font-size:20px;font-weight:600;padding:0 12px;min-width:0}
#salon .sl-tr [data-k="bascule"]{background:var(--accent);color:var(--accent-txt)}
.sl-tr [data-k="bascule"] svg{width:44px;height:44px;fill:currentColor}
.sl-pi button{flex-direction:column;gap:2px;font-size:16px;font-weight:400;color:var(--t2);min-height:80px}
.sl-pi button b{font-size:20px;font-weight:600;color:var(--t1);max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sl-vol [aria-pressed="true"]{box-shadow:inset 0 0 0 3px var(--laiton)}
.sl-aide{font-size:16px;line-height:1.45;color:var(--t2)}
.sl-choix{display:grid;gap:8px}.sl-choix button{min-height:64px;border:0;border-radius:14px;background:var(--s2);color:var(--t1);font:inherit;font-size:20px;text-align:left;padding:0 20px;display:flex;align-items:center;gap:14px}
.sl-choix button::before{content:"";width:18px;height:18px;border-radius:50%;box-shadow:inset 0 0 0 2px var(--t3);flex:none}
.sl-choix button[aria-checked="true"]::before{box-shadow:inset 0 0 0 6px var(--laiton)}
@media (orientation:portrait),(max-width:899px){
  .sl-cmd{grid-template-columns:1fr;justify-items:stretch}.sl-pad{justify-self:center}
}
@media (max-width:599px){.sl-lec{gap:16px}.sl-tr button,.sl-vol button{min-height:72px;font-size:20px}.sl-haut .sl-libre{display:none}#salon .sl-in{gap:14px}.sl-barre{margin:12px 0 6px}}
@media (min-width:900px) and (orientation:landscape){
  #salon .sl-in{grid-template-columns:minmax(0,1fr) auto;grid-template-rows:auto 1fr;column-gap:56px}
  .sl-haut{grid-column:1/-1}.sl-lec{grid-template-columns:1fr;align-content:center;justify-items:start}.sl-aff{width:clamp(160px,17vw,240px)}
  .sl-cmd{grid-template-columns:1fr;align-content:center}.sl-droite{width:min(480px,40vw)}
}
@media (prefers-reduced-motion:reduce){.sl-barre i{transition:none}#salon button:active:not(:disabled){transform:none}}
</style>`);

document.body.insertAdjacentHTML("beforeend",`<dialog id="salon" aria-label="Télécommande du salon"><div class="sl-fond" aria-hidden="true"></div><div class="sl-in">
 <div class="sl-haut" id="sl-haut"><span class="sl-tv" id="sl-tv" role="status"><i></i><span id="sl-tv-l">TV…</span></span>
  <button type="button" id="sl-tv-b" disabled>${I("power")}<span class="sl-libre">…</span></button>
  <button type="button" class="sl-rond" id="sl-i" aria-label="Comment ça marche" aria-haspopup="dialog">${I("info")}</button>
  <button type="button" class="sl-rond" id="sl-x" aria-label="Fermer le mode salon">${I("x")}</button></div>
 <section class="sl-lec" id="sl-lec" aria-live="polite"><div class="sl-aff" id="sl-aff"></div><div class="sl-txt" id="sl-txt"><p class="sl-rien">Connexion à la box…</p></div></section>
 <section class="sl-cmd" aria-label="Commandes">
  <div class="sl-pad" role="group" aria-label="Déplacement">
   <button type="button" data-k="haut" aria-label="Haut">${I("haut")}</button><button type="button" data-k="gauche" aria-label="Gauche">${I("gauche")}</button>
   <button type="button" data-k="ok" aria-label="OK">OK</button><button type="button" data-k="droite" aria-label="Droite">${I("droite")}</button>
   <button type="button" data-k="bas" aria-label="Bas">${I("bas")}</button><button type="button" data-k="retour" aria-label="Retour">${I("retour")}Retour</button></div>
  <div class="sl-droite">
   <div class="sl-tr" role="group" aria-label="Lecture"><button type="button" data-k="reculer" data-n="30" aria-label="Reculer de 30 secondes">−30 s</button>
    <button type="button" data-k="bascule" id="sl-pp" aria-label="Lecture ou pause">${I("pause")}</button>
    <button type="button" data-k="avancer" data-n="30" aria-label="Avancer de 30 secondes">+30 s</button></div>
   <div class="sl-vol" role="group" aria-label="Volume"><button type="button" data-k="volume_moins" aria-label="Moins fort">${I("vm")}</button>
    <button type="button" data-k="muet" id="sl-muet" aria-pressed="false">${I("muet")}<span>Muet</span></button>
    <button type="button" data-k="volume_plus" aria-label="Plus fort">${I("vp")}</button></div>
   <div class="sl-pi" id="sl-pi" hidden><button type="button" id="sl-pa" aria-haspopup="dialog"><span>Langue</span><b>—</b></button><button type="button" id="sl-ps" aria-haspopup="dialog"><span>Sous-titres</span><b>—</b></button></div>
  </div></section>
</div></dialog>`);

const D=$("#salon"),TXT=$("#sl-txt"),AFF=$("#sl-aff"),BTV=$("#sl-tv-b");
let T=null,TL=null,R=null,LG=null,WL=null,occupe=false;
/* n'écrit que si la valeur change */
const mis=new WeakMap();
function poser(el,cle,v,f){let m=mis.get(el);if(!m){m={};mis.set(el,m)}if(m[cle]===v)return false;m[cle]=v;f(v);return true}
const texte=(el,v)=>poser(el,"t",v,x=>{el.textContent=x});
const html=(el,v)=>poser(el,"h",v,x=>{el.innerHTML=x});
const attr=(el,a,v)=>poser(el,"a:"+a,v,x=>{if(x==null)el.removeAttribute(a);else el.setAttribute(a,x)});
const dis=(el,v)=>{if(el.disabled!==!!v)el.disabled=!!v};

async function post(u,corps){
  try{const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil:P()},corps))});
    if(r.status===401){location.reload();return {ok:false}}return await r.json()}
  catch(e){return {ok:false,message:"Service injoignable : réessaie dans un instant."}}
}
/* une touche à la fois, jamais plus de 4 en attente (comme la télécommande) */
let file=Promise.resolve(),attente=0;
function touche(c,extra){
  if(attente>=4)return file;attente++;vib(12);
  file=file.then(async()=>{const d=await post("/w/tv/rc",Object.assign({cmd:c},extra||{}));if(d&&!d.ok&&d.message)dire(d.message,"err");return d})
    .finally(()=>{attente--;clearTimeout(T);T=setTimeout(maj,350)});
  return file;
}

/* ---------- ce qui passe ---------- */
function rendre(d){
  R=d;const L=d&&d.joignable?d.lecture:null;
  if(!d||!d.joignable){
    html(TXT,`<p class="sl-rien">${E((d&&d.message)||"La box ne répond pas.")}</p><p><button type="button" data-sl-re style="min-height:56px;padding:0 24px;border-radius:999px">Réessayer</button></p>`);
    html(AFF,"");poser(D,"img","",()=>D.style.removeProperty("--sl-img"));
  }else if(!L){
    html(TXT,`<p class="sl-rien">Rien en lecture sur la TV</p><p>Lance un titre depuis sa fiche, ou navigue avec le pavé.</p>`);
    html(AFF,"");poser(D,"img","",()=>D.style.removeProperty("--sl-img"));
  }else{
    const img=ok(L.affiche);
    html(AFF,img?`<img src="${E(img)}" alt="" decoding="async">`:"");
    poser(D,"img",img,x=>{if(x)D.style.setProperty("--sl-img",`url("${x.replace(/["\\]/g,"")}")`);else D.style.removeProperty("--sl-img")});
    html(TXT,`<h2 class="sl-t" id="sl-t"></h2><p class="sl-s" id="sl-s"></p><div class="sl-barre" role="progressbar" aria-label="Avancement" aria-valuemin="0" aria-valuemax="100"><i id="sl-b"></i></div><div class="sl-temps"><b id="sl-pos"></b><span id="sl-fin"></span></div>`);
    const pc=L.duree?Math.min(100,Math.max(0,L.position*100/L.duree)):0,reste=L.duree?Math.max(0,L.duree-L.position):0;
    const fin=L.duree&&!L.pause?new Date(Date.now()+reste*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}):"";
    texte($("#sl-t"),String(L.titre_court||L.titre||"Lecture en cours"));
    texte($("#sl-s"),[L.sous_titre||"",L.pause?"en pause":""].filter(Boolean).join(" · "));
    poser($("#sl-b"),"w",pc.toFixed(1),x=>{$("#sl-b").style.transform=`scaleX(${x/100})`});attr(TXT.querySelector(".sl-barre"),"aria-valuenow",String(Math.round(pc)));
    texte($("#sl-pos"),hm(L.position));
    texte($("#sl-fin"),L.duree?("reste "+hm(reste)+(fin?" · fin à "+fin:"")):"");
  }
  html($("#sl-pp"),L&&L.pause?I("play"):I("pause"));
  attr($("#sl-pp"),"aria-label",L&&L.pause?"Reprendre la lecture":"Mettre en pause");
  const v=d&&d.volume,mu=!!(v&&v.muet);
  attr($("#sl-muet"),"aria-pressed",String(mu));texte($("#sl-muet span"),mu?"Son coupé":"Muet");
  /* langue et sous-titres : seulement s'il y a un choix */
  const a=L&&L.audio_pistes||[],t=L&&L.st_pistes||[],nom=(l,i)=>{const p=l.find(x=>x.index===i);return p?p.libelle:""};
  const pi=$("#sl-pi");poser(pi,"vis",a.length>1||t.length>0,x=>{pi.hidden=!x});
  texte($("#sl-pa b"),a.length>1?(nom(a,L.audio_actuel)||"—"):"—");attr($("#sl-pa"),"aria-label","Langue : "+(nom(a,L&&L.audio_actuel)||"—"));
  texte($("#sl-ps b"),t.length?(L.st_actuel==null?"Désactivés":nom(t,L.st_actuel)||"—"):"—");attr($("#sl-ps"),"aria-label","Sous-titres : "+(t.length?(L.st_actuel==null?"désactivés":nom(t,L.st_actuel)):"—"));
  dis($("#sl-pa"),a.length<2);dis($("#sl-ps"),!t.length);
  ecran(!!L);
}
async function maj(){
  /* rien au repos (29/12) : page masquée, aucune lecture et aucun réarmement ; visibilitychange (plus bas) relance au retour */
  clearTimeout(T);if(!D.open||document.hidden)return;
  let d;try{d=await j("/w/tv/riche")}catch(e){d={joignable:false,message:"Service injoignable"}}
  if(!D.open||document.hidden)return;rendre(d);
  clearTimeout(T);T=setTimeout(maj,d&&d.lecture?3500:8000);
}

/* ---------- TV : allumer / éteindre (commandes existantes de /w/tv/lg) ---------- */
const allumee=e=>e&&(e.etat==="allumee"||e.etat==="ecran_coupe"),eteinte=e=>e&&(e.etat==="injoignable"||e.etat==="veille");
function rendreTV(e){
  if(e)LG=e;e=LG;if(occupe)return;
  const on=allumee(e),off=eteinte(e);
  poser($("#sl-tv"),"on",!!on,x=>$("#sl-tv").classList.toggle("on",x));
  texte($("#sl-tv-l"),on?(e.etat==="ecran_coupe"?"TV allumée, écran coupé":"TV allumée"):off?"TV éteinte":"TV : état inconnu");
  const a=on?"eteindre":"allumer";poser(BTV,"a",a,x=>{BTV.dataset.a=x});
  texte(BTV.lastChild,on?"Éteindre la TV":"Allumer la TV");attr(BTV,"aria-label",on?"Éteindre la TV":"Allumer la TV");
  dis(BTV,!e||(!on&&!off));
}
async function lireTV(frais){try{return await j("/w/tv/lg"+(frais?"?frais=1":""))}catch(e){return null}}
async function majTV(frais){clearTimeout(TL);if(!D.open||document.hidden)return;const e=await lireTV(frais);if(!D.open||document.hidden)return;rendreTV(e);clearTimeout(TL);TL=setTimeout(()=>majTV(true),15000)}
BTV.addEventListener("click",async()=>{
  const a=BTV.dataset.a;if(!a||occupe)return;
  occupe=true;dis(BTV,true);texte(BTV.lastChild,a==="allumer"?"Allumage…":"Extinction…");
  let d=await post("/w/tv/lg",{cmd:a});
  if(a==="eteindre"&&d.confirmer){
    const oui=typeof confirmerPage==="function"?await confirmerPage(d.message||"Éteindre la TV pendant la lecture ?"):false;
    d=oui?await post("/w/tv/lg",{cmd:"eteindre",forcer:true}):{ok:false,annule:true};
  }
  if(!d.annule)dire(d.message||(d.ok?(a==="allumer"?"La TV s'allume.":"La TV s'éteint."):"Refusé."),d.ok?"":"err");
  if(d.ok)vib([10,30,10]);
  /* état relu toutes les 2,5 s pendant 50 s au plus (la TV met du temps à répondre) */
  const fin=Date.now()+50000;let e=null;
  if(d.ok)while(D.open&&Date.now()<fin){await new Promise(r=>setTimeout(r,2500));e=await lireTV(true);if(a==="allumer"?allumee(e):eteinte(e))break}
  occupe=false;rendreTV(e||LG);
});

/* ---------- langue et sous-titres : feuille de choix ---------- */
function choisir(type){
  const L=R&&R.lecture;if(!L||!window.designFeuille)return;
  const au=type==="audio",l=au?(L.audio_pistes||[]):(L.st_pistes||[]),cur=au?L.audio_actuel:L.st_actuel;
  const f=window.designFeuille("sl-feuille",au?"Langue":"Sous-titres"),c=f.querySelector(".d-feuille-c");
  c.innerHTML=`<div class="sl-choix" role="radiogroup" aria-label="${au?"Langue":"Sous-titres"}">${au?"":`<button type="button" role="radio" aria-checked="${cur==null}" data-i="off">Désactivés</button>`}${l.map(p=>`<button type="button" role="radio" aria-checked="${p.index===cur}" data-i="${E(p.index)}">${E(p.libelle)}</button>`).join("")}</div>`;
  c.onclick=async ev=>{const b=ev.target.closest("[data-i]");if(!b)return;f.close();vib(10);
    const d=await post("/w/tv/rc",{cmd:au?"audio":"soustitres",index:b.dataset.i});if(!d.ok)dire(d.message||"Refusé","err");clearTimeout(T);T=setTimeout(maj,400)};
  if(!f.open)f.showModal();
}
$("#sl-pa").addEventListener("click",()=>choisir("audio"));
$("#sl-ps").addEventListener("click",()=>choisir("st"));
$("#sl-i").addEventListener("click",()=>{
  if(!window.designFeuille)return;const f=window.designFeuille("sl-aide","Mode salon"),c=f.querySelector(".d-feuille-c");
  const garde="wakeLock" in navigator;
  c.innerHTML=`<div class="sl-aide"><p>La télécommande en grand, pour une tablette posée au salon. Les touches font la même chose que celles de la télécommande habituelle.</p>
   <p>Pour sortir : le bouton en haut à droite, le geste de retour, ou glisser vers le bas depuis le haut de l'écran.</p>
   <p>${garde?"Pendant une lecture, l'écran de la tablette reste allumé tant que ce mode est ouvert.":"Sur cet appareil, l'écran peut s'éteindre tout seul pendant la lecture : la page n'a pas le droit de le garder allumé ici (appareil pas à jour, ou adresse de la page non sécurisée)."}</p>
   <p>Pour l'avoir d'un toucher : ouvre l'adresse de la page suivie de <b>/#salon</b> et ajoute-la à l'écran d'accueil.</p></div>`;
  if(!f.open)f.showModal();
});

/* ---------- touches : toucher, maintenir pour répéter (flèches) ---------- */
const PAD=new Set(["haut","bas","gauche","droite"]);
let rep=null;
D.addEventListener("pointerdown",e=>{
  const b=e.target.closest("[data-k]");if(!b||!PAD.has(b.dataset.k))return;
  clearTimeout(rep&&rep.t);clearInterval(rep&&rep.i);
  rep={k:b.dataset.k,n:0};rep.t=setTimeout(()=>{rep.i=setInterval(()=>{rep.n++;touche(rep.k)},200)},450);
});
const finRep=()=>{if(rep){clearTimeout(rep.t);clearInterval(rep.i)}};
D.addEventListener("pointerup",finRep);D.addEventListener("pointercancel",()=>{finRep();rep=null});
D.addEventListener("click",e=>{
  if(e.target.closest("#sl-x")){D.close();return}
  if(e.target.closest("[data-sl-re]")){maj();return}
  const b=e.target.closest("[data-k]");if(!b)return;
  if(PAD.has(b.dataset.k)&&rep&&rep.k===b.dataset.k&&rep.n>0){rep=null;return}   /* déjà répété pendant l'appui */
  rep=null;const ex={};if(b.dataset.n)ex.secondes=+b.dataset.n;touche(b.dataset.k,ex);
});
D.addEventListener("keydown",e=>{
  if(e.target.closest("input,textarea,select")||document.querySelector("dialog[open]:not(#salon)"))return;
  const k={ArrowUp:"haut",ArrowDown:"bas",ArrowLeft:"gauche",ArrowRight:"droite",Enter:"ok",Backspace:"retour"," ":"bascule"}[e.key];
  if(!k||((e.key==="Enter"||e.key===" ")&&e.target.closest("button")))return;e.preventDefault();touche(k);
});

/* ---------- sortie : glisser vers le bas depuis le haut de l'écran ---------- */
{let y0=null,x0=0;
 D.addEventListener("touchstart",e=>{const t=e.touches[0];y0=e.touches.length===1&&t.clientY<Math.max(160,innerHeight*.22)&&!e.target.closest(".sl-pad,.sl-droite,#sl-tv-b")?t.clientY:null;x0=t.clientX},{passive:true});
 D.addEventListener("touchmove",e=>{if(y0==null)return;const t=e.touches[0],dy=t.clientY-y0;
   if(dy>140&&Math.abs(t.clientX-x0)<dy*.6){y0=null;D.close()}},{passive:true});
 D.addEventListener("touchend",()=>{y0=null},{passive:true});}

/* ---------- écran gardé allumé pendant une lecture (si le navigateur le permet) ---------- */
let veut=false;
async function ecran(on){
  veut=on&&D.open;
  if(!("wakeLock" in navigator))return;
  if(veut&&!WL&&document.visibilityState==="visible"){
    try{const w=await navigator.wakeLock.request("screen");if(!veut||!D.open){w.release().catch(()=>{});return}WL=w;poser(D,"ecran","1",()=>{D.dataset.ecran="garde"});
      w.addEventListener("release",()=>{if(WL===w){WL=null;poser(D,"ecran","",()=>{delete D.dataset.ecran})}})}catch(e){WL=null}
  }else if(!veut&&WL){const w=WL;WL=null;poser(D,"ecran","",()=>{delete D.dataset.ecran});try{await w.release()}catch(e){}}
}
document.addEventListener("visibilitychange",()=>{if(!D.open)return;if(document.visibilityState==="visible"){ecran(!!(R&&R.lecture));maj();majTV(true)}else{clearTimeout(T);clearTimeout(TL)}});

/* ---------- ouverture ---------- */
window.ouvrirSalon=function(){
  const rc=$("#rc");if(rc&&rc.open)rc.close();
  if(!D.open)D.showModal();
  rendreTV(null);lireTV(false).then(e=>{if(D.open){rendreTV(e);majTV(true)}});maj();
  setTimeout(()=>{if(D.open){D.tabIndex=-1;D.focus({preventScroll:true})}},0);   /* aucune touche mise en avant à l'ouverture */
};
D.addEventListener("close",()=>{clearTimeout(T);clearTimeout(TL);finRep();rep=null;ecran(false)});
/* bouton « plein écran » dans l'en-tête de la télécommande */
{const h=$("#rc .rc-haut"),f=h&&h.querySelector("[data-rc-fermer]");
 if(h&&!$("#rc-salon")){const b=document.createElement("button");b.type="button";b.id="rc-salon";b.className="fermer";b.setAttribute("aria-label","Mode salon : la télécommande en grand");b.title="Mode salon";
  b.innerHTML=I("grand");b.addEventListener("click",()=>window.ouvrirSalon());h.insertBefore(b,f||null)}}
/* adresse directe /#salon */
function hash(){if(location.hash==="#salon"){history.replaceState(null,"","#"+(typeof vueCour!=="undefined"&&vueCour?vueCour:"accueil"));window.ouvrirSalon()}}
addEventListener("hashchange",hash);hash();
})();
