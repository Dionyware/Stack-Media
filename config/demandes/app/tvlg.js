/* Page « Mes demandes » : alimentation de la TV LG (pwa-tvlg-20261222 ; module serveur tvlg.py, exécution par scripts/tv-lg.py sur la station).
   - en haut de la télécommande : état (allumée / éteinte / non appairée), UN bouton (Éteindre ou Allumer), « … » : extinction programmée
     et filet de sécurité (« Éteindre la TV toute seule après 30 min sans rien regarder », profil Parent) ;
   - « Éteindre » pendant une lecture : confirmation en feuille (action qui interrompt) ;
   - « Lire sur la TV » quand la TV est éteinte : propose d'abord de l'allumer (sans toucher à tv.js : écouteur en phase de capture).
   Rien ne part vers la TV sans un geste. Réutilise $, esc, msg, j, profil, ic, designFeuille. Aucun émoji ; icônes Lucide (power, timer). */
"use strict";
(function(){
const D=document.getElementById("rc");if(!D)return;
/* icônes Lucide absentes du sprite de la page : power, timer */
(function(){const sp=document.querySelector("svg symbol#i-tv");if(!sp)return;const ns="http://www.w3.org/2000/svg",svg=sp.parentNode;
  [["power",'<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>'],["timer",'<line x1="10" x2="14" y1="2" y2="2"/><line x1="12" x2="15" y1="14" y2="11"/><circle cx="12" cy="14" r="8"/>']]
  .forEach(([n,p])=>{if(document.getElementById("i-"+n))return;const s=document.createElementNS(ns,"symbol");s.id="i-"+n;s.setAttribute("viewBox","0 0 24 24");s.innerHTML=p;svg.appendChild(s)})})();
const css=`
.tvlg{display:grid;grid-template-columns:1fr auto 48px;gap:8px;align-items:center;background:var(--s1,#0E0E10);border:1px solid var(--line);border-radius:16px;padding:8px 8px 8px 14px}
.tvlg .e{min-width:0}.tvlg .l{display:flex;align-items:center;gap:8px;font-weight:600}
.tvlg .l i{width:8px;height:8px;border-radius:50%;background:var(--t3,#96918A);flex:none}.tvlg.on .l i{background:var(--ok)}
.tvlg .s{color:var(--dim);font-size:12px;line-height:1.25;margin-top:2px}
.tvlg button{min-height:44px;display:inline-flex;align-items:center;gap:6px;padding:0 14px;border-radius:12px}
.tvlg button .ic,.tvlg-f .ic{width:18px;height:18px}
.tvlg .plus{padding:0;justify-content:center}
.tvlg button[aria-busy="true"] .ic{animation:tvlg-r 1s linear infinite}@keyframes tvlg-r{to{transform:rotate(360deg)}}
.tvlg-f .grp{display:grid;gap:8px;margin:4px 0 14px}.tvlg-f .grp button{justify-content:flex-start;text-align:left;width:100%}
.tvlg-f h4{margin:8px 0 6px;font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--dim)}
.tvlg-f label.bascule{display:flex;gap:12px;align-items:center;justify-content:space-between;background:var(--s2,#1A1A1D);border-radius:12px;padding:12px 14px;min-height:48px}
.tvlg-f input[type=checkbox]{width:44px;height:26px;accent-color:#D4A54A;flex:none}
.tvlg-f p{color:var(--dim);font-size:14px;margin:6px 2px}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);
const haut=D.querySelector(".rc-haut");
haut.insertAdjacentHTML("afterend",`<div class="tvlg" id="tvlg" role="group" aria-label="Alimentation de la TV"><div class="e"><div class="l" role="status" aria-live="polite"><i></i><span id="tvlg-l">TV…</span></div><div class="s" id="tvlg-s"></div></div>
 <button type="button" id="tvlg-b" disabled>${ic("power")}<span>…</span></button><button type="button" class="plus" id="tvlg-plus" aria-label="Extinction programmée et réglages de la TV">${ic("timer")}</button></div>`);
const Z=document.getElementById("tvlg"),B=document.getElementById("tvlg-b");
let E=null,T=null,occupe=false;
const NONAPP="La TV n'est pas encore appairée : TV allumée, lancer « tv-lg.py appairer » sur la station et accepter la demande à l'écran avec la télécommande de la TV.";
async function post(corps){
  try{const r=await fetch("/w/tv/lg",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil},corps))});
    if(r.status===401){location.reload();return {ok:false}}return await r.json()}
  catch(e){return {ok:false,message:"Service injoignable : réessaie dans un instant."}}
}
async function lire(frais){try{return await j("/w/tv/lg"+(frais?"?frais=1":""))}catch(e){return null}}
const allumee=e=>e&&(e.etat==="allumee"||e.etat==="ecran_coupe");
const eteinte=e=>e&&(e.etat==="injoignable"||e.etat==="veille");
function hhmm(t){return new Date(t*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})}
function rendre(e){
  E=e||E;e=E;if(occupe)return;
  let l="TV : état inconnu",s="",b="Allumer",dis=false;
  if(!e||e.etat==="inconnu"){s="La station n'a pas encore donné l'état.";}
  else if(allumee(e)&&e.appairee===false){l="TV allumée, non appairée";s="Pour l'éteindre d'ici : appairage à faire une fois (voir le guide).";b="Éteindre"}
  else if(allumee(e)){l=e.etat==="ecran_coupe"?"TV allumée, écran coupé":"TV allumée";b="Éteindre";if(e.sur_la_box===false)s="Sur une autre entrée que la box."}
  else if(eteinte(e)){l="TV éteinte";s=e.eteinte_volontairement?"Éteinte depuis cette page ou la station.":"Ou hors réseau."}
  const p=e&&e.programme;
  if(p&&allumee(e))s=p.type==="dans"?`Extinction prévue à ${hhmm(p.echeance)}.`:"Extinction prévue à la fin de la lecture.";
  /* n'écrire que ce qui change (relu toutes les 15 s tant que la télécommande est ouverte) */
  const pose=(el,v)=>{if(el.textContent!==v)el.textContent=v},a=b==="Éteindre"?"eteindre":"allumer";
  if(Z.classList.contains("on")!==!!allumee(e))Z.classList.toggle("on",!!allumee(e));
  pose(document.getElementById("tvlg-l"),l);pose(document.getElementById("tvlg-s"),s);
  pose(B.lastChild,b+" la TV");if(B.dataset.a!==a)B.dataset.a=a;if(B.disabled!==dis)B.disabled=dis;
  if(B.getAttribute("aria-label")!==b+" la TV")B.setAttribute("aria-label",b+" la TV");
}
/* rien au repos (29/12) : page masquée, aucune lecture et aucun réarmement ; reprise au retour */
async function maj(frais){clearTimeout(T);if(!D.open||document.hidden)return;const e=await lire(frais);if(!D.open||document.hidden)return;rendre(e);clearTimeout(T);T=setTimeout(()=>maj(true),15000)}
document.addEventListener("visibilitychange",()=>{if(document.hidden)clearTimeout(T);else if(D.open)maj(true)});
/* feuille de confirmation / choix (design.js) ; repli : confirm() */
function feuille(titre,html,lier){
  if(!window.designFeuille){return null}
  const f=window.designFeuille("tvlg-feuille",titre),c=f.querySelector(".d-feuille-c");c.className="d-feuille-c tvlg-f";c.innerHTML=html;lier&&lier(c,f);
  if(!f.open)f.showModal();return f;
}
function confirmer(titre,texte,oui){
  return new Promise(res=>{
    const f=feuille(titre,`<p>${esc(texte)}</p><div class="grp"><button type="button" data-r="0">Annuler</button><button type="button" class="danger" data-r="1">${ic("power")} ${esc(oui)}</button></div>`,
      (c,f)=>c.onclick=ev=>{const b=ev.target.closest("[data-r]");if(b){f.close();res(b.dataset.r==="1")}});
    if(!f)res(confirm(texte));else f.addEventListener("close",()=>res(false),{once:true});
  });
}
async function eteindre(){
  if(E&&E.appairee===false){msg(NONAPP,"err");return}
  occupe=true;B.disabled=true;B.setAttribute("aria-busy","true");
  let d=await post({cmd:"eteindre"});
  if(d.confirmer){occupe=false;B.removeAttribute("aria-busy");B.disabled=false;
    if(!await confirmer("Éteindre la TV ?",d.message,"Éteindre quand même"))return;
    occupe=true;B.disabled=true;B.setAttribute("aria-busy","true");d=await post({cmd:"eteindre",forcer:true})}
  occupe=false;B.removeAttribute("aria-busy");B.disabled=false;
  msg(d.non_appairee?NONAPP:(d.message||(d.ok?"La TV s'éteint.":"Pas éteinte.")),d.ok?"":"err");
  if(d.ok)vib([10,30,10]);
  rendre(d.etat?d:null);setTimeout(()=>maj(true),4000);
}
const vib=n=>{try{navigator.vibrate&&navigator.vibrate(n)}catch(e){}};
let enAllumage=null;   /* 29/12 : un seul allumage à la fois ; un second appui (feuille, télécommande) se raccroche à l'attente en cours */
function allumer(silencieux){return enAllumage||(enAllumage=allumer1(silencieux).finally(()=>{enAllumage=null}))}
async function allumer1(silencieux){
  occupe=true;B.disabled=true;B.setAttribute("aria-busy","true");B.lastChild.textContent="Allumage…";
  const d=await post({cmd:"allumer"});
  if(!d.ok){occupe=false;B.removeAttribute("aria-busy");B.disabled=false;msg(d.message||"Pas allumée.","err");rendre();return false}
  if(!silencieux)msg(d.message);
  const fin=Date.now()+50000;let e=null;
  while(Date.now()<fin){await new Promise(r=>setTimeout(r,2500));e=await lire(true);if(allumee(e))break}
  occupe=false;B.removeAttribute("aria-busy");B.disabled=false;rendre(e);
  if(allumee(e)){vib([10,30,10]);msg("TV allumée.");return true}
  msg("La TV ne répond pas : rallume-la avec sa télécommande (le réveil par le réseau est peut-être coupé dans ses réglages).","err");return false;
}
B.addEventListener("click",()=>{if(B.dataset.a==="eteindre")eteindre();else allumer()});
/* « … » : extinction programmée, filet de sécurité */
document.getElementById("tvlg-plus").addEventListener("click",()=>{
  const e=E||{},p=e.programme,kids=profil==="enfants",min=e.veille_minutes||30;
  const prog=p?`<p>${p.type==="dans"?"Extinction prévue à "+hhmm(p.echeance)+".":"Extinction prévue à la fin de la lecture."}</p><div class="grp"><button type="button" data-p="annuler">Annuler l'extinction programmée</button></div>`
    :`<div class="grp"><button type="button" data-p="30">${ic("timer")} Éteindre dans 30 min</button><button type="button" data-p="60">${ic("timer")} Éteindre dans 1 h</button><button type="button" data-p="fin">${ic("timer")} Éteindre à la fin de la lecture</button></div><p>À l'heure dite, la lecture est mise en pause, puis la TV s'éteint.</p>`;
  const reg=kids?"":`<h4>Réglage</h4><label class="bascule"><span>Éteindre la TV toute seule après ${min} min sans rien regarder</span><input type="checkbox" id="tvlg-auto" ${e.veille_auto!==false?"checked":""}></label>
    <p>Seulement si la TV est sur la box, sans lecture ni pause, et que personne n'a touché la box depuis ${min} min. Jamais sur une autre entrée (antenne, console).</p>`;
  feuille("TV du salon",`<h4>Extinction programmée</h4>${prog}${reg}`,(c,f)=>{
    c.onclick=async ev=>{const b=ev.target.closest("[data-p]");if(!b)return;b.disabled=true;
      const v=b.dataset.p,d=await post(v==="annuler"?{cmd:"annuler-programme"}:v==="fin"?{cmd:"programmer",fin_lecture:true}:{cmd:"programmer",minutes:+v});
      f.close();msg(d.message||(d.ok?"C'est fait.":"Refusé"),d.ok?"":"err");maj(true)};
    const a=c.querySelector("#tvlg-auto");
    if(a)a.onchange=async()=>{const d=await post({cmd:"reglage",veille_auto:a.checked,veille_minutes:min});msg(d.message||"Réglage gardé.",d.ok?"":"err");if(E)E.veille_auto=a.checked};
  });
});
/* télécommande : état rafraîchi à l'ouverture, toutes les 15 s tant qu'elle est ouverte */
const ouvrir0=window.ouvrirRC;
if(ouvrir0){window.ouvrirRC=function(){ouvrir0.apply(this,arguments);rendre(null);lire(false).then(e=>{rendre(e);maj(true)})};
  const p=document.getElementById("tv-pastille");if(p)p.onclick=window.ouvrirRC}
D.addEventListener("close",()=>clearTimeout(T));
/* « Lire sur la TV » : TV éteinte -> proposer de l'allumer d'abord */
async function avantLecture(){
  let e=E&&E.age!=null&&E.age<60&&(Date.now()-(E._lu||0))<60000?E:null;
  if(!e){e=await Promise.race([lire(true),new Promise(r=>setTimeout(()=>r(null),5000))]);if(e){e._lu=Date.now();E=e}}
  if(!eteinte(e))return true;
  /* 29/12 : « Allumer la TV et lire » allumait la TV mais la lecture ne partait jamais : la feuille était fermée dès l'appui et sa fermeture
     répondait « non » pendant que l'allumage attendait encore la TV. La feuille reste maintenant ouverte pendant l'attente (« La TV s'allume… »,
     Annuler) et l'issue est décidée AVANT de la fermer (« choix ») : TV allumée -> lecture ; TV muette -> dit par allumer(), pas de lecture ;
     feuille fermée pendant l'attente -> abandon voulu, dit (la TV, elle, finit de s'allumer). */
  return new Promise(res=>{let choix="";
    const f=feuille("La TV est éteinte",`<p>La lecture démarre sur la box, mais la TV est éteinte.</p><div class="grp"><button type="button" class="prim" data-r="allumer">${ic("power")} Allumer la TV et lire</button><button type="button" data-r="lire">Lire quand même</button><button type="button" data-r="non">Annuler</button></div>`,
      (c,f)=>c.onclick=async ev=>{const b=ev.target.closest("[data-r]");if(!b)return;const r=b.dataset.r;
        if(r!=="allumer"||choix){if(r==="allumer")return;if(!choix)choix=r;f.close();res(r==="lire");return}
        choix="attente";c.innerHTML=`<p role="status">La TV s'allume… La lecture part dès qu'elle répond.</p><div class="grp"><button type="button" data-r="non">Annuler</button></div>`;
        msg("La TV s'allume…");const ok=await allumer(true);if(choix!=="attente")return;
        choix="fait";f.close();res(ok)});
    if(!f)res(true);else f.addEventListener("close",()=>{if(choix==="attente"){choix="abandon";msg("Lecture annulée. La TV s'allume quand même.")}res(false)},{once:true});
  });
}
let passe=false;
document.addEventListener("click",async ev=>{
  const b=ev.target.closest&&ev.target.closest(".tv-lire,.tvb,#d-une-tv");
  if(!b||passe)return;
  ev.stopPropagation();ev.preventDefault();
  if(await avantLecture()){
    if(b.isConnected===false){msg("TV allumée : touche encore « Lire sur la TV ».");return}   /* la fiche a été redessinée pendant l'attente : le bouton touché n'existe plus */
    passe=true;try{b.click()}finally{passe=false}}
},true);
const lire0=window.lireTV;
if(lire0)window.lireTV=async function(o,s,e,b){if(!passe&&!await avantLecture())return;return lire0(o,s,e,b)};
})();
