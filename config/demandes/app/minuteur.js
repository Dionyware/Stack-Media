/* minuteur.js (vague 3, lot 8, 26/12/2026, demande de jmorin) : UN seul minuteur pour les barres de progression qui se relisent
   (fiche et Demandes/accueil : progression.js ; « Garder sur le disque » et Gardés : garder.js ; « Sur ce téléphone » : mobile.js).
   - Chaque bloc s'y inscrit : window.minuteur.poser(fonction, délai) rend une poignée, window.minuteur.oter(poignée) la retire ;
     window.minuteur.oter accepte aussi un numéro de setTimeout (il l'arrête), pour garder une seule écriture dans les modules.
   - Un seul tour toutes les 6 s, calé sur la même grille : à chaque tour, les blocs dont l'heure est venue (à 1,5 s près) relisent, chacun
     une fois. Aucune lecture en plus : un bloc qui demandait 4 ou 5 s attend le tour suivant ; 20 s devient le tour qui suit 20 s.
   - Rien d'inscrit : aucun minuteur. Page cachée : arrêt ; au retour, ce qui est dû passe 300 ms après (comme avant), puis la grille de 6 s repart de là.
   - Aucune écriture dans la page ici. */
(function(){
"use strict";
if(window.minuteur)return;
const P=6000,TOL=1500,E=new Set();
let t=null,prochain=0,grille=0;
function tour(){
  t=null;prochain=0;
  if(document.hidden)return;
  const maint=Date.now();grille=maint;
  const dus=[...E].filter(x=>x.du<=maint+TOL);
  dus.forEach(x=>E.delete(x));
  dus.forEach(x=>{try{x.f()}catch(e){}});
  armer();
}
function armer(){
  if(!E.size||document.hidden){if(t){clearTimeout(t);t=null;prochain=0}return}
  const maint=Date.now();let min=Infinity;E.forEach(x=>{if(x.du<min)min=x.du});
  if(!grille||maint-grille>P*2)grille=maint;                       /* grille posée par le premier inscrit après un arrêt */
  let k=Math.max(1,Math.ceil((min-TOL-grille)/P)),q=grille+k*P;
  while(q<maint)q+=P;
  if(t&&prochain===q)return;
  if(t)clearTimeout(t);
  prochain=q;t=setTimeout(tour,Math.max(0,q-maint));
}
window.minuteur={
  poser(f,ms){const x={f,du:Date.now()+(+ms||0)};E.add(x);armer();return x},
  oter(h){if(h&&typeof h==="object"){if(E.delete(h))armer()}else if(h)clearTimeout(h)},
  etat:()=>({inscrits:E.size,actif:!!t,dans:t?Math.max(0,prochain-Date.now()):null})
};
document.addEventListener("visibilitychange",()=>{if(document.hidden){if(t){clearTimeout(t);t=null;prochain=0}}else{grille=Date.now()-P+300;armer()}});   /* retour : ce qui est dû passe 300 ms après, puis la grille repart de là */
})();
