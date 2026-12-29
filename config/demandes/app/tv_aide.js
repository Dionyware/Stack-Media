/* tv_aide.js (28/12/2026, session session-page) : l'aide de la page (onglets « Comment faire… » et « Quoi de neuf »), sortie de tv.js pour
   alléger le premier paquet. Chargée au second paquet, AVANT design_suite.js et lexique.js qui enveloppent window.ouvrirAide (même ordre
   qu'avant : tv.js, puis design.js, puis lexique.js). Code inchangé. La fenêtre #aide reste posée par tv.js à l'ouverture. */
"use strict";
(function(){
const TI=window.tvInterne;if(!TI)return;
const {stock}=TI;
/* ---------- aide : premiers pas et quoi de neuf ---------- */
const PAS=[
  ["Chercher","Touche la loupe et tape un titre (les fautes sont tolérées). Ouvre la fiche : tu vois tout de suite si c'est chez toi, en streaming ou à demander."],
  ["Demander ou regarder","Dans la fiche, le bouton doré fait l'essentiel : « Demander » ajoute le titre à la médiathèque, « Lire sur la TV » le lance sur la télé. « Télécharger » enregistre sur ce téléphone."],
  ["Lire sur la télé","« Lire sur la TV » lance le film ou l'épisode sur la télé du salon. Le bouton TV de la barre d'onglets sert de télécommande : pause, ±30 s, langue, sous-titres."],
  ["Me prévenir","Pas encore sorti ? « Me prévenir » : le titre est demandé tout seul à sa sortie et une notification arrive sur le téléphone."],
  ["Ma liste et Bilan","« + Ma liste » garde une idée sans rien demander. Plus › Bilan montre ce que tu regardes et propose (sans jamais rien faire seul) de libérer la place."]
];
const AC=document.getElementById("aide-corps"),A=document.getElementById("aide");
function aidePas(){AC.innerHTML=`<ol class="pas">${PAS.map(p=>`<li><div><b>${esc(p[0])}</b><span>${esc(p[1])}</span></div></li>`).join("")}</ol>
  <p class="detail">Profil Enfants : dessins animés et films familiaux seulement ; rien ne se supprime depuis ce profil.</p>`}
async function aideNeuf(){
  AC.innerHTML=`<p class="tv-etat">Chargement…</p>`;
  let d;try{d=await j("/w/nouveautes")}catch(e){d={entrees:[]}}
  const es=d.entrees||[];
  AC.innerHTML=es.length?es.map(x=>`<div class="nv"><time>${esc(x.date_fr||x.date||"")}</time><h4>${esc(x.titre||"")}</h4><p>${esc(x.texte||"")}</p>${x.ou?`<div class="ou">Où : ${esc(x.ou)}</div>`:""}</div>`).join(""):`<p class="tv-etat">Rien de neuf pour l'instant.</p>`;
  if(es[0])stock.set("nouveautes-vues",es[0].id||es[0].date||"");
  const bd=document.getElementById("aide-bandeau");if(bd)bd.remove();
}
function ouvrirAide(onglet){A.querySelectorAll("[data-ao]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.ao===onglet)));(onglet==="neuf"?aideNeuf:aidePas)();if(!A.open)A.showModal()}
window.ouvrirAide=ouvrirAide;
A.addEventListener("click",ev=>{if(ev.target===A||ev.target.closest("[data-fermer]")){A.close();return}const b=ev.target.closest("[data-ao]");if(b)window.ouvrirAide(b.dataset.ao)});   /* pwa-design-20261223b : une seule aide (« Comment faire… » de design.js) */
})();
