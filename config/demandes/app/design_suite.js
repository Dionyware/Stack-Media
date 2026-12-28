/* design_suite.js (28/12/2026, session 947530fc) : deux morceaux de design.js qui ne servent qu'au toucher, sortis pour alléger le premier
   paquet (cible : 165 000 octets compressés) ; chargé au second paquet, après tv_aide.js et avant lexique.js (même ordre d'enveloppe de
   window.ouvrirAide qu'avant : tv.js, design.js, lexique.js). Code inchangé, dans l'ordre de design.js : « Comment faire… » (contenu de
   l'aide), feuille « Raccourcis clavier ». Fonctions partagées de design.js par window.designInterne. */
(()=>{
"use strict";
const DI=window.designInterne;if(!DI)return;
const {$,ico,feuille}=DI;
const CF=[
 {i:"plus",q:"Demander un film ou une série",p:["Touche la loupe en haut et tape le titre (les fautes sont tolérées).","Ouvre la fiche, puis « Demander ». Pas encore sorti : « Me prévenir », il sera demandé tout seul à sa sortie.","Le suivi est dans Plus › Demandes (et en haut de l'Accueil tant qu'une demande est en route) ; une notification arrive quand c'est prêt."],b:"Rechercher",f:()=>designRecherche.ouvrir()},
 {i:"tv",q:"Reprendre ma série sur la TV",p:["Accueil › Reprendre : touche l'affiche, puis « Lire sur la TV ».","Ou ouvre la fiche de la série : chaque épisode a son bouton TV."],b:"Ouvrir la télécommande",f:()=>{const b=document.getElementById("tv-pastille");if(b)b.click()}},
 {i:"download",q:"Télécharger un épisode pour le train",p:["Ouvre la fiche de la série, choisis la saison.","Sur la ligne de l'épisode, touche l'icône du téléphone (Sur ce téléphone).","« Télécharger dans VLC » (fichier MKV) ou « Télécharger » (MP4) : le fichier original, en pleine qualité, se lit ensuite sans connexion."]}   /* pwa-qualite-20261223 : original d'abord */,
 {i:"folder-down",q:"Télécharger une saison entière",p:["Fiche de la série › choisis la saison.","« Plus d'options » (sous la fiche) › « Saison sur ce téléphone » : chaque épisode en pleine qualité (fichier original), un toucher par épisode."]},
 {i:"star",q:"Noter, corriger ou retirer une note",p:["Sur la fiche : touche la ligne « Pas encore noté / Ta note » sous le titre.","Toutes tes notes : Plus › Mes notes (ou tape « notes » dans la recherche)."],b:"Ouvrir Mes notes",f:()=>{if(window.ouvrirMesNotes)window.ouvrirMesNotes();else location.hash="#mes-notes"}},
 {i:"list-checks",q:"Marquer une saison comme vue",p:["Fiche de la série › choisis la saison.","Ligne « Saison N : x/y vus » › « … » › « Saison N : tout marquer vu ».","Un épisode seul : « … » sur sa ligne, ou le rond devant son numéro."]},
 {i:"bookmark",q:"Retrouver ce que j'ai gardé pour plus tard",p:["Onglet Ma liste (barre du bas).","Sur une fiche : « Ma liste » ajoute ou retire le titre."],b:"Ouvrir Ma liste",f:()=>{const a=document.querySelector('nav.vues a[data-v="ma-liste"]');if(a)a.click()}},
 {i:"hourglass",q:"Savoir pourquoi une demande n'arrive pas",p:["Plus › Demandes : touche la ligne de la demande.","La feuille dit l'étape, la raison (« À venir », « Pas encore trouvé »…) et ce que la station fait seule.","« Relancer la recherche » essaie de nouveau tout de suite."]},
 {i:"captions",q:"Changer la langue ou les sous-titres pendant la lecture",p:["Touche TV en haut de l'écran, à côté de la loupe.","Rubriques « Langue » et « Sous-titres » : touche le choix voulu."],b:"Ouvrir la télécommande",f:()=>{const b=document.getElementById("tv-pastille");if(b)b.click()}},
 {i:"user-round",q:"Passer en profil Enfants (et revenir)",p:["Touche le rond du profil en haut à droite.","Choisis Enfants ; revenir à Parent se fait de la même façon, sans code."],b:"Changer de profil",f:()=>{const b=document.getElementById("d-avatar");if(b)b.click()}},
 {i:"hard-drive",q:"Garder un titre sur le disque ou le protéger du ménage",p:["Fiche du titre › « Plus d'options » › « Garder sur le disque » copie le fichier sur la station (un épisode : « … » sur sa ligne).","Titre arrivé ces 30 derniers jours : fiche › « Gérer ce titre » (en bas) › « Protéger du ménage » : il ne sera jamais proposé à la suppression. Un titre vu : Plus › Bilan › « Vu, à supprimer ? » › « Protéger ».","Tout ce qui est gardé ou supprimé récemment : Plus › Gardés."],b:"Ouvrir Gardés",f:()=>{const a=document.querySelector('#menu-plus [data-mv="gardes"]');if(a)a.click()}},
 {i:"layers",q:"Choisir une autre version d'un film ou d'un épisode",p:["Film de ta médiathèque : fiche › « Version et pistes » › « Choisir la version ». Film pas encore chez toi : « Plus d'options » › « Choisir la version ».","Série : sous la liste des épisodes, « Choisir la version de la saison N ».","Un épisode : « … » sur sa ligne › « Détails de l'épisode » › « Choisir la version de cet épisode ».","Touche une version : la regarder sur la TV ou sur ce téléphone, la prendre pour ta médiathèque, ou « Garder mon choix » (profils adultes)."]},
 /* idees-vague2-b (26/12) : « Ce soir » d'un toucher depuis l'écran d'accueil, et le mode salon */
 {i:"moon",q:"Mettre « Ce soir » sur l'écran d'accueil de l'iPhone",p:["Dans Safari, ouvre l'adresse de la page suivie de /#ce-soir (ou /#reprendre, /#telecommande, /#salon) : le bouton ci-dessous la copie.","Touche Partager, puis « Sur l'écran d'accueil », et nomme l'icône « Ce soir ».","Autre façon : app Raccourcis › nouveau raccourci › « Ouvrir des URL » avec cette adresse, puis « Ajouter à l'écran d'accueil ».","Un vrai widget n'est pas possible pour une page web. Sur Android et sur ordinateur, un appui long (ou clic droit) sur l'icône de la Médiathèque propose aussi « Ce soir » et « Reprendre »."],b:"Copier l'adresse de « Ce soir »",f:()=>{const u=location.origin+"/#ce-soir";const dit=()=>msg("Adresse : "+u);try{navigator.clipboard.writeText(u).then(()=>msg("Adresse copiée : "+u),dit)}catch(e){dit()}}},
 {i:"tv",q:"La télécommande en grand sur la tablette du salon",p:["Touche TV en haut, puis le carré plein écran à côté de la croix.","Sur la tablette, ajoute l'adresse suivie de /#salon à l'écran d'accueil (comme pour « Ce soir »).","Pendant une lecture, l'écran reste allumé si la tablette le permet. Pour sortir : la croix, le geste de retour, ou glisser vers le bas depuis le haut."],b:"Ouvrir le mode salon",f:()=>{if(window.ouvrirSalon)window.ouvrirSalon()}},
];
function aideCommentFaire(){
  const AC=document.getElementById("aide-corps");if(!AC)return;
  AC.innerHTML=`<div class="d-liste d-cf">${CF.map((x,i)=>`<details><summary>${ico(x.i)}<span>${esc(x.q)}</span></summary><ol>${x.p.map(p=>`<li>${esc(p)}</li>`).join("")}</ol>${x.b?`<div class="d-cf-bt"><button type="button" data-cf="${i}">${esc(x.b)}</button></div>`:""}</details>`).join("")}</div>
  <p class="sous">Profil Enfants : dessins animés et films familiaux seulement ; rien ne se supprime depuis ce profil. Taper un mot comme « notes » ou « télécharger » dans la recherche mène aussi à la bonne fonction.</p>`;
}
{const aideB=document.querySelector('#aide [data-ao="pas"]');if(aideB)aideB.textContent="Comment faire…";
 const bA=document.getElementById("b-aide");if(bA)bA.setAttribute("aria-label","Aide : comment faire… et quoi de neuf");   /* remise-en-etat-20261226 : « Premiers pas » retiré le 23/12 */
 const prev=window.ouvrirAide;if(typeof prev==="function")window.ouvrirAide=function(o){prev.apply(this,arguments);if(o!=="neuf")aideCommentFaire()};
 const A=document.getElementById("aide");
 if(A)A.addEventListener("click",e=>{const b=e.target.closest("[data-cf]");if(b){const x=CF[+b.dataset.cf];A.close();setTimeout(()=>x&&x.f(),50);return}
   const o=e.target.closest('[data-ao="pas"]');if(o)setTimeout(aideCommentFaire,0)},true);}
function ouvrirTouches(){
  const f=feuille("d-touches","Raccourcis clavier");const c=f.querySelector(".d-feuille-c")||f;
  c.innerHTML=`<div class="d-touches"><kbd>/</kbd><span>Chercher un titre ou une fonction</span><kbd>Ctrl K</kbd><span>Chercher (Cmd K sur Mac)</span>
    <kbd>Échap</kbd><span>Fermer la fiche, la fenêtre ou la recherche</span><kbd>← →</kbd><span>Passer d'une affiche à l'autre dans une rangée</span>
    <kbd>Entrée</kbd><span>Ouvrir l'affiche sélectionnée</span><kbd>Clic droit</kbd><span>Menu du titre (vu, note, Ma liste…)</span><kbd>?</kbd><span>Cette aide</span></div>`;
  if(!f.open)f.showModal();
}
window.designTouches=ouvrirTouches;
})();
