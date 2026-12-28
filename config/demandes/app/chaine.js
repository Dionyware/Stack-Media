/* chaine.js (chaine-page-20261228) : « La chaîne, en ce moment » dans le Bilan, juste avant « Santé de la médiathèque » (sante.js).
   Le chemin d'une demande en cinq étapes (Recherche, En route, Rangement, Médiathèque, Sur la box), chacune avec son état en mots et une phrase :
   ce qui avance, ce qui attend, ce qui bloque et pourquoi. Repliée avec un résumé (« Tout roule », « 1 souci ») ; ouverte d'elle-même s'il y a un souci.
   Données : GET /w/chaine (chaine.py), lecture seule, lue quand le Bilan est chargé (aucun rappel périodique). Aucune action, sauf « Voir dans Demandes »
   (simple changement de vue). Profil Enfants : ni section, ni requête. Un bloc n'est réécrit que si son contenu change. Chargé après sante.js. */
"use strict";
(function(){
const bilan=document.getElementById("vue-bilan");if(!bilan)return;
const $=s=>document.querySelector(s),T=x=>typeof x==="string"?x:"",L=x=>Array.isArray(x)?x:[];
const E=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const I=n=>`<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>(typeof profil!=="undefined"&&profil==="enfants")||document.body.classList.contains("enfants");
document.head.insertAdjacentHTML("beforeend",`<style id="ch-style">
body.enfants #s-chaine{display:none!important}
#s-chaine .ch-l{list-style:none;margin:0;padding:4px 0;background:var(--s1);border-radius:var(--r)}
html[data-theme="clair"] #s-chaine .ch-l{box-shadow:0 1px 2px rgba(60,45,20,.08),0 0 0 1px rgba(60,45,20,.06)}
#s-chaine .ch-e{position:relative;display:grid;grid-template-columns:24px minmax(0,1fr);gap:0 12px;padding:12px 16px}
#s-chaine .ch-e:not(:last-child)::after{content:"";position:absolute;left:27px;top:40px;bottom:-8px;width:2px;border-radius:1px;background:var(--s3)}
#s-chaine .ch-i{display:flex;align-items:center;justify-content:center;width:24px;height:24px;color:var(--t2)}
#s-chaine .ch-i .ic{width:20px;height:20px}
#s-chaine .ch-e.bon .ch-i{color:var(--ok)}#s-chaine .ch-e.a_voir .ch-i{color:var(--warn)}#s-chaine .ch-e.souci .ch-i{color:var(--bad)}
html[data-theme="clair"] #s-chaine .ch-e.bon .ch-i{color:#145C33}html[data-theme="clair"] #s-chaine .ch-e.a_voir .ch-i{color:#6B4500}
#s-chaine .ch-t{display:flex;align-items:baseline;justify-content:space-between;gap:8px;min-height:24px}
#s-chaine .ch-t h3{margin:0;font-size:16px;font-weight:600;color:var(--t1)}
#s-chaine .ch-m{flex:none;font-size:14px;font-weight:600;color:var(--t2)}
#s-chaine .ch-e.souci .ch-m{color:var(--bad)}#s-chaine .ch-e.a_voir .ch-m{color:var(--warn)}
html[data-theme="clair"] #s-chaine .ch-e.a_voir .ch-m{color:#6B4500}
#s-chaine .ch-p{grid-column:2;margin:4px 0 0;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums;overflow-wrap:break-word}
#s-chaine .ch-v{grid-column:2;justify-self:start;display:inline-flex;align-items:center;gap:6px;min-height:44px;margin:4px 0 -8px;padding:0!important;background:transparent!important;border:0!important;color:var(--laiton);font-size:14px;font-weight:600}
#s-chaine .ch-v .ic{width:18px;height:18px}
html[data-theme="clair"] #s-chaine .ch-v{color:#7A5A12}
#s-chaine .ch-maj{margin:8px 0 0;font-size:14px;color:var(--t2)}
</style>`);
const S=document.createElement("section");S.id="s-chaine";S.setAttribute("aria-labelledby","ch-h");
S.innerHTML=`<details class="d-repli bi-repli" id="ch-repli"><summary><h2 id="ch-h">La chaîne</h2><span class="d-res" id="ch-res"></span></summary><div id="ch-corps" class="d-corps"><p class="vide">Chargement…</p></div></details>`;
{const ap=document.getElementById("s-sante-m")||document.getElementById("s-sante-f")||document.getElementById("b-sante");if(ap&&ap.parentNode===bilan)bilan.insertBefore(S,ap);else bilan.appendChild(S)}
const ETATS={bon:["circle-check","Tout roule"],a_voir:["info","À voir"],souci:["triangle-alert","Un souci"],inconnu:["circle-help","Non relevé"]};
let D=null,HTML="",RES="",OUVERT=false;
/* [pur] réponse de /w/chaine -> {res, html} */
function dessiner(d){
  if(!d||d.ok!==true||!L(d.etapes).length)return {res:"",html:`<p class="vide">${E(T(d&&d.message)||"Suivi indisponible pour l'instant.")}</p>`};
  const li=L(d.etapes).filter(x=>x&&typeof x==="object"&&T(x.titre)&&T(x.phrase)).map(x=>{
    const e=ETATS[x.etat]?x.etat:"inconnu",[ic,mot]=ETATS[e];
    const voir=e==="souci"&&(x.id==="route"||x.id==="rangement")?`<button type="button" class="ch-v" data-ch-voir>Voir dans Demandes ${I("chevron-right")}</button>`:"";
    return `<li class="ch-e ${e}"><span class="ch-i">${I(ic)}</span><div class="ch-t"><h3>${E(x.titre)}</h3><span class="ch-m">${mot}</span></div><p class="ch-p">${E(x.phrase)}</p>${voir}</li>`}).join("");
  const h=+d.maj>0?new Date(d.maj*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}):"";
  return {res:T(d.resume),html:`<ol class="ch-l" aria-label="Étapes de la chaîne, de la demande à la box">${li}</ol>${h?`<p class="ch-maj">Vu à ${E(h)}.</p>`:""}`};
}
window.chaineDessiner=dessiner;
function rendre(){
  const r=dessiner(D),c=$("#ch-corps"),s=$("#ch-res");if(!c||!s)return;
  if(r.html!==HTML){HTML=r.html;c.innerHTML=r.html}
  if(r.res!==RES){RES=r.res;s.textContent=r.res}
  /* un souci : la section s'ouvre d'elle-même, une seule fois (elle ne se rouvre pas si on l'a refermée) */
  if(!OUVERT&&D&&L(D.etapes).some(x=>x&&x.etat==="souci")){OUVERT=true;const rp=$("#ch-repli");if(rp)rp.open=true}
}
let seq=0;
async function charger(){
  if(enf())return;const n=++seq;let d=null;
  try{d=await j("/w/chaine?profil="+encodeURIComponent(profil))}catch(e){d=null}
  if(n!==seq)return;
  if(d||!D)D=d;   /* coupure : le dernier état lu reste affiché */
  rendre();
}
S.addEventListener("click",ev=>{
  if(!ev.target.closest("[data-ch-voir]"))return;
  history.replaceState(null,"","#demandes");window.montrerVue("demandes");scrollTo({top:0});
});
const origine=window.chargerBilan;
window.chargerBilan=function(){charger();return origine?origine.apply(this,arguments):undefined};
if(typeof vueCour!=="undefined"&&vueCour==="bilan")charger();
})();
