/* bouchons.js (vague 3, lot 8, 26/12/2026 : poids à l'ouverture sous 170 Ko compressés) : ce qui ne sert pas à l'ouverture
   (télécommande, TV LG, Salon, Collections, Notifications, Goûts, Déjà vu, À voir ensemble, Sorties, intelligence) arrive avec le second
   paquet (paquet_suite.js, après l'affichage). Ici, de quoi attendre ce chargement sans perdre un toucher :
   - « bouchons » : window.ouvrirRC, collecAller, collecOuvrir, goutsOuvrir existent dès l'ouverture ; touchés trop tôt, ils demandent le
     second paquet tout de suite (window.suiteTot, posé par le serveur) puis font l'action une fois qu'il est là ;
   - window.lireTV : la vérification « TV éteinte, l'allumer d'abord ? » (tvlg.js) reste SOUS la garde du profil Enfants (heures_enfants.js),
     comme avant : suite_avant.js / suite_apres.js remettent l'enveloppe de tvlg.js à sa place d'origine ;
   - window.ficheReplisApres : une fiche déjà ouverte à l'arrivée du second paquet reçoit tout de suite ce qu'il ajoute (À voir ensemble) ;
   - la cloche de l'en-tête est posée ici (même bouton, même place), notifs.js la reprend ; « Tout voir » de « Bientôt » attend Sorties.
   Rien n'est écrit dans la page après l'ouverture ; aucune lecture réseau ici. Retour arrière : voir plan/agents-session-page-20261226/vague3-poids/RAPPORT.md. */
(function(){
"use strict";
if(window.bouchons)return;
let pret=false;const attente=[];
const B=window.bouchons={pret:false,
  attendre(){return pret?Promise.resolve():new Promise(r=>{attente.push(r);if(typeof window.suiteTot==="function")try{window.suiteTot()}catch(e){}})},
  avant,apres};
function liberer(){if(pret)return;pret=B.pret=true;attente.splice(0).forEach(r=>{try{r()}catch(e){}})}
window.suiteEchec=liberer;                                        /* second paquet introuvable : les bouchons font de leur mieux sans lui */
/* 29/12 : plus d'appui muet : commande absente (second paquet en échec) ou attente longue -> un message le dit */
const muet=()=>{window.journalAppui&&window.journalAppui("bouchons.js : commande absente");typeof msg==="function"&&msg("Cette commande n'a pas pu se charger : recharge la page puis réessaie.","err")};
const de=(nom,orig)=>{const b=function(){const a=arguments,t=this;
    const go=()=>{const f=window[nom]!==b?window[nom]:orig;if(typeof f==="function")return f.apply(t,a);muet();return undefined};
    if(pret)return go();
    const lent=setTimeout(()=>{typeof msg==="function"&&msg("Chargement…")},1200);
    return B.attendre().then(r=>{clearTimeout(lent);return go()},e=>{clearTimeout(lent);muet()})};
  b._bouchon=1;return b};
["ouvrirRC","collecAller","collecOuvrir","goutsOuvrir"].forEach(n=>{if(typeof window[n]!=="function")window[n]=de(n,null)});
if(typeof window.heuresEnfantsOuvrir!=="function")window.heuresEnfantsOuvrir=de("heuresEnfantsOuvrir",null);   /* intégration 27/12 : feuille « Heures des enfants » au second paquet (heures_enfants_reglage.js) */
["regarderVersions","ouvrirAide","designTouches","designReglages"].forEach(n=>{if(typeof window[n]!=="function")window[n]=de(n,null)});   /* 28/12 (session-moonlight) : feuille « Réglages » (design_suite.js) au second paquet */   /* 28/12 : feuille « Versions et qualité » (regarder_feuille.js), aide (tv_aide.js, design_suite.js), raccourcis clavier (design_suite.js) au second paquet */

/* lireTV : tv.js -> [bouchon] -> heures_enfants.js (garde Enfants, dessus) ; tvlg.js s'insère SOUS la garde à l'arrivée du second paquet */
const tv0=window.lireTV;let tvInterne=tv0,tvB=null;
if(typeof tv0==="function"){
  tvB=function(){const a=arguments,t=this;if(pret)return tvInterne.apply(t,a);const lent=setTimeout(()=>{typeof msg==="function"&&msg("Chargement…")},1200);return B.attendre().then(()=>{clearTimeout(lent);return tvInterne.apply(t,a)})};   /* 29/12 : attente longue dite, comme de() */
  window.lireTV=tvB;
}
/* ficheReplisApres : ce que le second paquet ajoute s'enchaîne APRÈS l'existant (même ordre qu'avant) */
let fr0=null,frN=null,tvDehors=null,tvSous=null;
function avant(){
  if(pret)return;
  /* un module du second paquet en erreur (suite_apres.js jamais atteint) : les bouchons sont libérés quand même, à la fin du paquet */
  {const cs=document.currentScript;if(cs&&/\/paquet_suite\.js/.test(cs.src||""))setTimeout(apres,0);else addEventListener("load",()=>setTimeout(apres,0))}
  fr0=window.ficheReplisApres;frN=function(){};window.ficheReplisApres=frN;
  if(tvB){tvDehors=window.lireTV;tvSous=function(){return tv0.apply(this,arguments)};window.lireTV=tvSous}
}
function apres(){
  if(pret)return;
  if(frN){const f1=window.ficheReplisApres;
    if(f1!==frN){window.ficheReplisApres=function(){if(fr0)fr0.apply(this,arguments);return f1.apply(this,arguments)};
      const f=document.getElementById("fiche");if(f&&f.open)try{f1()}catch(e){}}
    else window.ficheReplisApres=fr0}
  if(tvB&&tvDehors){tvInterne=window.lireTV;window.lireTV=tvDehors}
  liberer();
}
/* cloche de l'en-tête (notifs.js la reprend) : pas pour le profil Enfants */
function cloche(){
  const act=document.getElementById("d-actions");
  if(!act||document.getElementById("nc-cloche")||(typeof profil!=="undefined"&&profil==="enfants")||document.body.classList.contains("enfants"))return;
  const b=document.createElement("button");b.type="button";b.id="nc-cloche";b.title="Notifications";
  b.innerHTML='<svg class="ic" aria-hidden="true"><use href="#i-bell"/></svg>';act.insertBefore(b,act.firstChild);
  b.addEventListener("click",()=>{if(!pret)B.attendre().then(()=>{if(window.ncOuvrir)window.ncOuvrir("notifications");else muet()});else if(!window.ncOuvrir)muet()});   /* 29/12 : second paquet en échec -> la cloche le dit */
}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",cloche);else cloche();
/* « Tout voir » de « Bientôt » : mène à Sorties (sorties.js) ; touché trop tôt, le geste est rejoué à l'arrivée */
document.addEventListener("click",e=>{if(pret)return;const b=e.target.closest('[data-plus="bientot"]');if(!b)return;
  e.preventDefault();e.stopImmediatePropagation();B.attendre().then(()=>{if(b.isConnected)b.click()})},true);
/* 28/12 : « À choisir » de l'accueil : la carte détaillée d'un film est au second paquet (regarder_feuille.js) ; touchée trop tôt, rejouée à l'arrivée */
document.addEventListener("click",e=>{if(pret)return;const b=e.target.closest("[data-choix-ouvrir]");if(!b)return;
  e.preventDefault();e.stopImmediatePropagation();B.attendre().then(()=>{if(b.isConnected)b.click()})},true);
})();
