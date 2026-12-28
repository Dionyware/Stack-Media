/* vague 3, lot 11 (26/12) : « Taille du texte » (100 %, 115 %, 130 %), réglage gardé sur l'appareil (Réglages › Taille du texte).
   Dans une application posée sur l'écran d'accueil, le réglage « Taille du texte » de l'iPhone n'agit pas sur une page web : les tailles sont en px.
   Ici : à 115 % ou 130 %, une feuille de style ajoutée reprend chaque règle des feuilles de la page qui fixe une taille de texte courante
   (20 px au plus), même sélecteur, taille multipliée. Les affiches, la une, la barre du bas et la télécommande gardent leur taille.
   À 100 % (défaut) : rien n'est ajouté. La feuille n'est réécrite que si son contenu change (scripts chargés après l'ouverture). */
"use strict";
(function(){
const CLE="texte-echelle",VALS=[["1","100 %"],["1.15","115 %"],["1.3","130 %"]],MAXPX=20,ID="lisible-echelle";
const EXCLU=/#nav5|\.tuile|\.vis\b|\.une\b|d-une|affiche|\.af-|#rc\b|\.rc-|nav\.vues|\.vues\b|\.d-nav|#d-nav|\.pv\b|\.legende-pv|\.salon|tvlg|\.lumiere/;
/* vague 3 reste, lot 11 (28/12) : « Auto » suit le réglage « Taille du texte » de l'iPhone. WebKit iOS donne la police système
   -apple-system-body à la taille choisie dans les réglages, même dans une application posée sur l'écran d'accueil (17 px au réglage standard).
   Facteur = taille lue / 17, borné entre 1 et 1,3 (les tailles déjà vérifiées), arrondi à 0,05. Ailleurs (police inconnue) : le choix n'est pas montré. */
const AUTO_OK=(()=>{try{return !!(window.CSS&&CSS.supports&&CSS.supports("font","-apple-system-body"))}catch(e){return false}})();
const VALS_V=AUTO_OK?VALS.concat([["auto","Auto"]]):VALS;
const echelle=()=>{let v="1";try{v=localStorage.getItem(CLE)||"1"}catch(e){}return VALS_V.some(x=>x[0]===v)?v:"1"};
function systeme(){
  if(!AUTO_OK||!document.body)return 1;
  const t=document.createElement("span");t.setAttribute("aria-hidden","true");
  t.style.cssText="font:-apple-system-body;position:absolute;visibility:hidden;pointer-events:none;left:-999px;top:0";t.textContent="a";
  document.body.appendChild(t);const px=parseFloat(getComputedStyle(t).fontSize)||17;t.remove();
  return Math.min(1.3,Math.max(1,Math.round(px/17*20)/20));
}
/* contre-examen-20261228 : la mesure (un span posé puis retiré dans body, et un calcul de style forcé) n'est faite qu'au moment d'appliquer ;
   l'observateur de <head> (chaque <style> ajouté par un module) lit la valeur gardée, sans toucher au DOM. */
let SYS=null;
const facteur=frais=>{const v=echelle();if(v!=="auto")return +v;if(frais===true||SYS==null)SYS=systeme();return SYS};
/* sélecteur rendu un cran plus précis (:root devant) : la feuille ajoutée l'emporte sans avoir à être la dernière (design.js garde la sienne en dernier) */
function parts(sel){const o=[];let p=0,d=0;for(let i=0;i<sel.length;i++){const c=sel[i];if(c==="("||c==="[")d++;else if(c===")"||c==="]")d--;else if(c===","&&!d){o.push(sel.slice(p,i));p=i+1}}o.push(sel.slice(p));return o}
const plus=sel=>parts(sel).map(x=>{x=x.trim();return /^html\b/.test(x)?x.replace(/^html/,"html:root"):/^:root\b/.test(x)?":root"+x:":root "+x}).join(",");
function regles(liste,out,k){
  for(const r of liste||[]){
    if(r.type===1){
      const fs=(r.style.getPropertyValue("font-size")||"").trim(),m=/^(\d+(?:\.\d+)?)px$/.exec(fs);
      if(m&&+m[1]<=MAXPX&&!EXCLU.test(r.selectorText))out.push(`${plus(r.selectorText)}{font-size:${+(+m[1]*k).toFixed(1)}px${r.style.getPropertyPriority("font-size")?"!important":""}}`);
    }else if(r.type===4){const s=[];regles(r.cssRules,s,k);if(s.length)out.push(`@media ${r.media.mediaText}{${s.join("")}}`)}
    else if(r.type===12){const s=[];regles(r.cssRules,s,k);if(s.length)out.push(`@supports ${r.conditionText}{${s.join("")}}`)}
  }
}
let attente=0;
function appliquer(){
  attente=0;
  const k=facteur(true),el=document.getElementById(ID),de=document.documentElement;
  if(de.style.getPropertyValue("--echelle")!==String(k))de.style.setProperty("--echelle",String(k));   /* aucune écriture si rien ne change */
  if(k===1){if(el)el.remove();return}
  const out=[];
  for(const f of document.styleSheets){if(f.ownerNode&&f.ownerNode.id===ID)continue;let L;try{L=f.cssRules}catch(e){continue}regles(L,out,k)}
  const txt=out.join("\n");
  let s=el;if(!s){s=document.createElement("style");s.id=ID}
  if(s.textContent!==txt)s.textContent=txt;
  const d=document.getElementById("design-20261222");   // juste avant la feuille de design (qui reste la dernière) : aucun va-et-vient entre les deux
  if(d&&d.parentNode===document.head){if(s.nextElementSibling!==d)document.head.insertBefore(s,d)}else if(s.parentNode!==document.head)document.head.appendChild(s);
}
const plusTard=()=>{if(!attente)attente=setTimeout(appliquer,150)};
new MutationObserver(ms=>{if(facteur()===1)return;if(ms.some(m=>[...m.addedNodes].some(n=>n.nodeName==="STYLE"&&n.id!==ID||n.nodeName==="LINK")))plusTard()}).observe(document.head,{childList:true});
appliquer();
addEventListener("load",()=>setTimeout(()=>{if(facteur()!==1)appliquer()},3000));   // scripts chargés après l'ouverture
/* « Auto » : le réglage de l'iPhone a pu changer pendant que l'application était en arrière-plan ; la feuille n'est réécrite que si elle change */
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"&&echelle()==="auto")plusTard()});
window.lisibleSeg=()=>{const v=echelle();return `<h3 class="d-groupe">Taille du texte</h3>
    <div class="d-seg" role="radiogroup" aria-label="Taille du texte">${VALS_V.map(([x,l])=>`<button type="button" role="radio" data-echelle="${x}" aria-checked="${x===v}"${x==="auto"?' aria-label="Comme l\'iPhone"':""}>${l}</button>`).join("")}</div>
    <p class="d-note">Agrandit les textes de l'application sur cet appareil. Les affiches gardent leur taille.${AUTO_OK?" « Auto » suit la taille du texte choisie dans les réglages de l'iPhone, jusqu'à 130 %.":""}</p>`};
window.lisibleClic=(e,c)=>{const b=e.target.closest("[data-echelle]");if(!b)return false;
  try{localStorage.setItem(CLE,b.dataset.echelle)}catch(x){}
  c.querySelectorAll("[data-echelle]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));appliquer();return true};
window.lisibleAppliquer=appliquer;   // essais
window.lisibleFacteur=facteur;       // essais
})();
