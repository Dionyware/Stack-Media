/* affiche_suite.js (28/12/2026, session session-page) : la carte « Ma chaîne home cinéma » / « Ta chaîne d'image » des Réglages, sortie de
   affiche.js pour alléger le premier paquet. Chargée au second paquet. Code inchangé (lecture /w/home-cinema par window.afficheInterne,
   une seule lecture par ouverture comme avant). Les lignes « Image » et « Son » de la fiche restent dans affiche.js, à l'ouverture.
   Réglages déjà ouverts à l'arrivée de ce fichier : la carte y est ajoutée tout de suite (dernière ligne). */
(function(){
  const AI=window.afficheInterne;if(!AI)return;
  const {hc,e_}=AI;
  async function carte(f){
    if(document.body.classList.contains("enfants"))return;
    const c=f.querySelector(".d-feuille-c")||f;if(c.querySelector(".hc-carte"))return;
    const d=await hc();if(!d||!d.ok||c.querySelector(".hc-carte"))return;
    const ch=d.chaine||{},court=t=>String(t||"").split(/[,(]/)[0].trim();
    const dec=(d.formats||[]).filter(x=>x.decode).map(x=>x.nom.replace(/\s*\(.*\)/,"")),av=(d.formats||[]).filter(x=>!x.decode).map(x=>x.phrase);
    const ds=d.dts||{};
    const html=`<h3 class="d-groupe">Ma chaîne home cinéma</h3><div class="hc-carte">
      <p>TV : ${e_(court(ch.tv))}<br>Lecteur : ${e_(court(ch.lecteur))}<br>Barre de son : ${e_(court(ch.barre))}</p>
      <p>La barre décode : ${e_(dec.join(", "))}.</p>${av.length?`<p class="hc-n">${av.map(e_).join("<br>")}</p>`:""}
      ${ds.sans_perte?`<p>${+ds.sans_perte} films sont en DTS sans perte (son de qualité studio)${ds.series&&ds.series.length?", et "+ds.series.length+" série"+(ds.series.length>1?"s":""):""}.</p>`:""}
      <p class="hc-n">Relevé chaque matin${d.maj?", profil de la chaîne du "+e_(String(d.maj).split("-").reverse().join("/")):""}. « À vérifier » : pas encore vu sur l'afficheur de la barre pendant une lecture.</p></div>`;
    /* pwa-suite-20261224 : « Ta chaîne d'image » : build de la box et sa lignée, mode, réglages Dolby Vision relevés (datés), « à vérifier à l'écran » */
    const R=d.dvreg;
    const html2=R?`<h3 class="d-groupe">Ta chaîne d'image</h3><div class="hc-carte">
      <p>Box : ${e_(R.build||"?")}${R.lignee?` <span class="hc-n">(lignée ${e_(R.lignee)})</span>`:""}</p>
      ${R.phrase?`<p>${e_(R.phrase)}</p>`:""}
      <ul>${(R.reglages||[]).map(r=>`<li>${e_(r.libelle)} : ${e_(r.valeur)}${r.ecart?` <b style="color:var(--bad)">· ${e_(r.ecart)}</b>`:""}</li>`).join("")}</ul>
      <p class="hc-n">${R.conforme===true?"Conforme au relevé de référence.":R.conforme===false?"Écart avec le relevé de référence : voir « À ton retour ».":""} Réglages ${e_(R.mention||("relevés le "+(R.releve_du||"?")))} : à vérifier à l'écran tant que l'essai n'est pas fait (« À ton retour »).</p>
      ${(R.conseils||[]).length?`<p class="hc-n">${R.conseils.map(x=>e_(typeof x==="string"?x:(x.texte||""))).join("<br>")}</p>`:""}</div>`:"";
    const aide=[...c.querySelectorAll("h3.d-groupe")].find(h=>/Aide/.test(h.textContent));
    if(aide)aide.insertAdjacentHTML("beforebegin",html+html2);else c.insertAdjacentHTML("beforeend",html+html2);
  }
  new MutationObserver(()=>{const f=document.querySelector("dialog.d-reglages[open]");if(f)carte(f)}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});
  {const f=document.querySelector("dialog.d-reglages[open]");if(f)carte(f)}
})();
