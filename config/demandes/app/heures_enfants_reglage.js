/* heures_enfants_reglage.js (vague 3, lot 8, intégration du 27/12/2026) : feuille « Heures des enfants » du profil adulte, sortie de
   heures_enfants.js pour garder le premier paquet sous 170 Ko compressés (candidat n° 1 du RAPPORT de vague3-poids). Chargée au second paquet.
   La garde du profil Enfants (bandeau, boutons pour lire, lireTV) et la ligne de la feuille du profil restent dans heures_enfants.js, à l'ouverture.
   Même code qu'avant : l'état (V) est lu et posé par window.heuresEnfantsInterne. Décision ferme de jmorin : JAMAIS de code ni de mot de passe. */
(function(){
"use strict";
const H=window.heuresEnfantsInterne;if(!H)return;
const {lire,bon,hTxt,$,E,F,I,enf,dire,URL_}=H;
const st=document.createElement("style");st.id="he-style-reglage";st.textContent=`
#he-feuille .he-etat{margin:0 4px 8px;font-size:16px;line-height:1.45;color:var(--t1)}
#he-feuille .d-seg{margin:4px 0 12px}
#he-feuille .he-plage{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 8px}#he-feuille .he-plage[hidden]{display:none}
#he-feuille .he-plage label{display:flex;align-items:center;gap:8px;font-size:16px;color:var(--t1)}
#he-feuille select{font:inherit;font-size:16px;min-height:44px;min-width:104px;padding:0 10px;border-radius:10px;border:0;background:var(--s2);color:var(--t1)}
#he-feuille .he-bt{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:48px;margin:4px 0 8px;border:0;border-radius:12px;font:inherit;font-size:16px;font-weight:600;cursor:pointer;background:var(--s2);color:var(--t1)}
#he-feuille .he-bt.prim{background:var(--laiton-fond)!important;color:var(--sur-laiton)!important}#he-feuille .he-bt .ic{width:20px;height:20px}
#he-feuille .he-p{margin:0 4px 8px;font-size:16px;line-height:1.45;color:var(--t1)}
#he-feuille .he-aide{display:flex;align-items:center;gap:4px;margin:12px 4px 0;font-size:14px;color:var(--t2)}
#he-feuille select:focus-visible,#he-feuille .he-bt:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
`;document.head.appendChild(st);
const OPT=(de,a,v)=>{let h="";for(let m=de;m<=a;m+=30){const x=String(m/60|0).padStart(2,"0")+":"+String(m%60).padStart(2,"0");h+=`<option value="${x}"${x===v?" selected":""}>${hTxt(x)}</option>`}return h};
const AIDE="C'est un rappel, pas un verrou. Sur le profil Enfants, la page affiche « C'est fini pour aujourd'hui » à la place des boutons pour lire, et elle ne lance pas de film ni d'épisode en dehors des heures choisies. Rien n'est coupé : un épisode déjà commencé va jusqu'au bout, et la télécommande de la télé reste utilisable. Aucun code ni mot de passe : on change d'avis ici, d'un toucher.";
function rendreFeuille(){
  const f=$("#he-feuille"),c=f&&$(".d-feuille-c",f);if(!c)return;
  let h;
  if(!H.V)h=`<p class="he-p">Pas lisible pour l'instant. Réessaie dans un moment.</p>`;
  else{
    const p=H.V.plage,e=H.V.encore,maint=H.V.permis?(e.dernier?"Encore un épisode, puis c'est fini pour aujourd'hui.":"Maintenant, la télé est permise sur le profil Enfants."):`${H.V.titre} sur le profil Enfants. ${H.V.message}`;
    h=`<p class="he-etat" role="status">${F(maint)}</p>
    <h3 class="d-groupe-t" id="he-t1">Heures de télé</h3>
    <div class="d-seg" role="radiogroup" aria-labelledby="he-t1"><button type="button" role="radio" data-he-actif="0" aria-checked="${!p.actif}">À toute heure</button><button type="button" role="radio" data-he-actif="1" aria-checked="${p.actif}">Seulement…</button></div>
    <div class="he-plage"${p.actif?"":" hidden"}><label>De <select data-he="debut" aria-label="Début des heures de télé">${OPT(360,720,p.debut)}</select></label><label>à <select data-he="fin" aria-label="Fin des heures de télé">${OPT(900,1410,p.fin)}</select></label></div>
    <h3 class="d-groupe-t">Aujourd'hui</h3>
    ${!e.actif?`<button type="button" class="he-bt prim" data-he-encore>${I("moon")}Encore un épisode, puis c'est fini</button>`
      :e.fini?`<p class="he-p">${F("C'est fini pour aujourd'hui sur le profil Enfants.")}</p><button type="button" class="he-bt" data-he-rendre>Lui rendre la télé aujourd'hui</button>`
      :`<p class="he-p">${F("Encore un épisode : le prochain lancé est le dernier.")}</p><button type="button" class="he-bt" data-he-rendre>Annuler</button>`}
    <p class="he-aide">Un rappel, pas un verrou<button type="button" class="d-aide" data-he-aide aria-expanded="false" aria-controls="he-aide-b" aria-label="Un rappel, pas un verrou : explication">${I("info")}</button></p><p class="d-bulle" id="he-aide-b" hidden>${F(AIDE)}</p>`}
  if(c.dataset.h===h)return;
  const ouverte=!!$("#he-aide-b:not([hidden])",c),act=c.contains(document.activeElement)?document.activeElement.dataset:null;
  c.dataset.h=h;c.innerHTML=h;
  if(ouverte){const b=$("#he-aide-b",c);if(b){b.hidden=false;$("[data-he-aide]",c).setAttribute("aria-expanded","true")}}
  if(act){const k=Object.keys(act)[0],x=k&&c.querySelector(`[data-${k.replace(/[A-Z]/g,m=>"-"+m.toLowerCase())}]`);if(x)x.focus({preventScroll:true})}
}
async function poster(corps){
  try{const r=await fetch(URL_,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});
    const d=await r.json().catch(()=>null);if(d&&d.vue&&bon(d.vue))H.poser(d.vue)
    if(!d||!d.ok){dire((d&&d.message)||"Pas enregistré pour l'instant. Réessaie dans un moment.","err");rendreFeuille();return}
    dire(d.message);rendreFeuille()}catch(e){dire("Pas enregistré pour l'instant. Réessaie dans un moment.","err");rendreFeuille()}
}
window.heuresEnfantsOuvrir=function(){
  if(!window.designFeuille||enf())return;
  const f=window.designFeuille("he-feuille","Heures des enfants"),c=$(".d-feuille-c",f);
  if(!c._he){c._he=1;
    c.addEventListener("click",e=>{
      const a=e.target.closest("[data-he-aide]");if(a){const b=$("#he-aide-b",c);b.hidden=!b.hidden;a.setAttribute("aria-expanded",String(!b.hidden));return}
      const r=e.target.closest("[data-he-actif]");if(r&&H.V){const on=r.dataset.heActif==="1";if(on!==H.V.plage.actif)poster({action:"plage",actif:on,debut:H.V.plage.debut,fin:H.V.plage.fin});return}
      if(e.target.closest("[data-he-encore]")){poster({action:"encore"});return}
      if(e.target.closest("[data-he-rendre]"))poster({action:"rendre"})});
    c.addEventListener("change",e=>{const s=e.target.closest("select[data-he]");if(!s||!H.V)return;
      const d=s.dataset.he==="debut"?s.value:H.V.plage.debut,fi=s.dataset.he==="fin"?s.value:H.V.plage.fin;poster({action:"plage",actif:true,debut:d,fin:fi})})}
  rendreFeuille();if(!f.open)f.showModal();lire().then(rendreFeuille);
};

window.heuresEnfantsRendre=rendreFeuille;
})();
