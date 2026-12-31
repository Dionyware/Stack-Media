/* regarder_feuille.js (28/12/2026, session session-page) : la feuille « Versions et qualité » de la fiche d'un film, sortie de regarder.js pour
   alléger le premier paquet (cible : 165 000 octets compressés). Chargée au second paquet, juste après l'affichage. Code inchangé ; les
   fonctions et l'état partagés de regarder.js (lecture des versions, cache) arrivent par window.regarderInterne. Avec elle, la carte
   détaillée d'un film « À choisir » (carteChoix), que la feuille montre aussi, et les écouteurs de leurs boutons (data-choix, data-choix-fiche),
   qui n'existent qu'une fois ce fichier là ; la rangée « À choisir » de l'accueil reste dans regarder.js.
   La ligne « Versions et qualité » sous le bouton principal reste dans regarder.js, à l'ouverture de la fiche ; touchée avant l'arrivée de ce
   fichier, elle ouvre la feuille dès qu'il est là (bouchon window.regarderVersions, bouchons.js). */
(function(){
const RI=window.regarderInterne;if(!RI)return;
const {$,esc,IC,enf,CACHE,go,lire,etatGarde,vise,choix}=RI;
let ENCOURS=null;
/* ---------- la feuille ---------- */
/* lot V (ECARTS A6, A7) : dates courtes en lettres (« 25 déc. ») ; phrases avec majuscule et point */
const dateC=s=>{const m=/^(\d{4})-(\d\d)-(\d\d)/.exec(String(s||""));if(!m)return String(s||"");const d=new Date(+m[1],+m[2]-1,+m[3]);
  return d.toLocaleDateString("fr-FR",{day:"numeric",month:"short",year:d.getFullYear()!==new Date().getFullYear()?"numeric":undefined})};
const phr=t=>{t=String(t||"").trim();if(!t)return t;t=t[0].toUpperCase()+t.slice(1);return /[.!?…]$/.test(t)?t:t+"."};
const dbl=x=>{const D=window.DOUBLAGE||{},F=window.FIABILITE||{};if(x.vostfr&&!x.vf)return F.sans_vf||"";return (x.vf_type&&D[x.vf_type])||""};   /* lot I, n° 3 */
/* lot II (accord de jmorin) : pastille d'équipe, jamais à la place de la ligne Image ; rien pour « inconnu » */
const eqp=x=>{const q=x.equipe,F=window.FIABILITE||{};if(!q||!F["equipe_"+q.k])return "";
  const n=q.n?" · "+esc(String(F.equipe_sur||"").replace("{n}",q.n)):"";
  return `<p class="rg-eq${q.k==="a_verifier"?" rg-eq-amb":""}"><span class="rg-pst">${esc(F["equipe_"+q.k])}</span><small>${n.slice(3)}${q.explication?(n?" · ":"")+esc(q.explication):""}</small></p>`};
/* lot II (maquette « Versions et qualité ») : statut en mots ; « Conseillée » seul mot en laiton */
const statut=x=>x.possedee?"":x.edition&&!x.mieux?"Autre montage":"Possible";
/* B1 : une autre version n'est connue que par une ligne de texte (« 1080p · streaming · VF + VO ») : la fiche à cinq lignes prend les champs
   s'ils existent, sinon ce que la ligne dit ; ce qui manque est dit « Pas relevé » (jamais un tiret). */
const NR="Pas relevé";
function cinq(x){
  const T=String(x.texte||"").split(" · ").map(t=>t.trim()).filter(Boolean),pr=re=>{const i=T.findIndex(t=>re.test(t));return i<0?"":T.splice(i,1)[0]};
  const txt=v=>typeof v==="string"?v:"";
  const im=txt(x.image)||[pr(/\b(4K|2160p|1080p|720p|576p|480p|SD)\b/i),pr(/Dolby Vision|HDR/i)].filter(Boolean).join(" · ");
  const so=txt(x.son_seul)||txt(x.son)||pr(/Atmos|DTS|TrueHD|Dolby|\b[257]\.1\b|stéréo|AAC|AC-?3/i);
  const la=txt(x.langues)||pr(/\bVF|\bVO|fran[çc]ais|anglais|multi/i);
  const mo=txt(x.edition)||pr(/IMAX|version |montage|^Durée/i);
  const po=txt(x.taille_txt)||pr(/\d\s?(Go|Mo)\b/);
  return {image:im,son:so,langues:la,montage:mo,poids:po,reste:T.join(" · ")};
}
const fiche5=f=>`<dl><dt>Image</dt><dd>${esc(f.image||NR)}</dd><dt>Son</dt><dd>${esc(f.son||NR)}</dd><dt>Langues</dt><dd>${esc(f.langues||NR)}</dd><dt>Montage</dt><dd>${esc(f.montage||NR)}</dd><dt>Poids</dt><dd>${esc(f.poids||NR)}</dd></dl>`;
/* B2 : famille d'une autre version, d'après ce que sa ligne dit de son origine */
const FAM=[["disque","Copie intégrale du disque",/remux|copie int[ée]grale/i],["recompresse","Disque recompressé",/blu-?ray|bdrip|disque|dvd/i],["streaming","Streaming",/web|streaming/i],["autre","Autres",/./]];
const famille=x=>{const t=String(x.texte||"")+" "+String(x.source||"");return (FAM.find(f=>f[2].test(t))||FAM[3])[0]};
const conclusion=L=>L.some(x=>x.mieux)?"Mieux que la tienne.":L.every(x=>x.edition)?"Un autre montage, pas une meilleure image.":"Pas mieux que la tienne.";
let NA=0;
function carte(x,opt){
  opt=opt||{};
  if(!x.possedee){   /* B3 : ligne repliée (aria-expanded), une seule ouverte à la fois ; B7 : pastilles seulement quand la donnée existe */
    const titre=x.edition?x.edition+" (existe ailleurs)":"Meilleure version existante",f=cinq(x),id="rg-a"+(++NA);
    const psts=[opt.releve?`<span class="rg-pst">Relevée le ${esc(dateC(opt.releve).replace(/\.$/,""))}</span>`:"",x.source_sure===true?`<span class="rg-pst">Source sûre</span>`:""].filter(Boolean).join("");
    return `<div class="rg-v rg-autre"${opt.id?` id="${opt.id}"`:""}><button type="button" class="rg-rep" aria-expanded="false" aria-controls="${id}"><span><b>${esc(titre)}</b><small>${esc([statut(x),f.image].filter(Boolean).join(" · "))}</small></span>${IC("chevron-down")}</button>
      <div class="rg-rep-c" id="${id}" hidden>${fiche5(f)}${psts?`<p class="rg-psts">${psts}</p>`:""}${eqp(x)}<p class="rg-pied12">${esc([f.reste,x.etat].filter(Boolean).join(" · "))}</p>${x.ecart?`<p class="rg-ecart">${esc(x.ecart)}</p>`:""}</div></div>`}
  const titre=x.defaut?"Ta version":"Autre version chez toi";
  const sceau=x.edition?`<span class="rg-pst">${esc(x.edition.replace(/ \(.*$/,"").replace(/ · .*$/,""))}</span>`:"";
  /* lot II (n° 2) : fiche technique, toujours le même ordre ; B6 : poids, durée et emplacement dans le pied de 12 px, action dans le pied */
  const lignes=`<dl><dt>Image</dt><dd>${esc(x.image)||"Inconnue"}</dd>
      <dt>Son</dt><dd>${esc(x.son_seul||x.son)||"Inconnu"}</dd>
      <dt>Langues</dt><dd>${esc(x.langues||"Non indiquées")}${dbl(x)?`<small class="rg-dbl">${esc(dbl(x))}</small>`:""}</dd>
      <dt>Sous-titres</dt><dd>${esc(x.sous_titres||"Non indiqués")}</dd>
      ${x.chaine?`<dt>Chez toi</dt><dd>${esc(x.chaine)}</dd>`:""}
      <dt>Montage</dt><dd>${esc(x.edition||"Version cinéma")}</dd></dl>${eqp(x)}
      ${x.codec||x.chaine_detail?`<details class="rg-detail"><summary>Tout le détail ${IC("chevron-down")}</summary><dl>${x.codec?`<dt>Codec</dt><dd>${esc(x.codec)}</dd>`:""}${x.debit_txt?`<dt>Débit</dt><dd>${esc(x.debit_txt)}</dd>`:""}${x.chaine_detail?`<dt>Chaîne d'image</dt><dd>${esc(x.chaine_detail)}</dd>`:""}</dl></details>`:""}`;
  const pied=[x.taille_txt,x.duree_txt,x.etat].filter(Boolean).join(" · ");
  return `<div class="rg-v${x.defaut?" rg-def":""}"><p class="rg-sur">${esc(titre)}</p>${sceau?`<h4>${sceau}</h4>`:""}${lignes}${pied?`<p class="rg-pied12">${esc(pied)}</p>`:""}${x.ecart?`<p class="rg-ecart">${esc(x.ecart)}</p>`:""}${x.defaut&&opt.pied?opt.pied:""}</div>`;
}
async function ouvrir(o){
  if(!window.designFeuille)return;
  const dl=window.designFeuille("rg-feuille","Versions et qualité");const c=dl.querySelector(".d-feuille-c");
  c.innerHTML=`<p class="rg-pied">${IC("loader-circle")} Lecture des versions…</p>`;
  if(!dl.open)dl.showModal();
  ENCOURS=o;
  const [v,g]=await Promise.all([lire(o.tmdb,true),etatGarde(o.tmdb)]);
  if(ENCOURS!==o)return;
  rendre(c,o,v,g);
}
function rendre(c,o,v,g){
  if(!v||!v.versions||!v.versions.length){
    c.innerHTML=`<p class="rg-pied">Les versions ne sont pas lisibles pour l'instant. « Regarder » fonctionne comme d'habitude.</p>`+actions(o,null,g,null);brancher(c,o,null,g,null);return}
  const def=v.versions.find(x=>x.defaut)||v.versions[0];
  let h="";
  const L=v.lien;
  if(L&&(L.etat==="a-renouveler"||L.etat==="introuvable")){
    const p=L.proposition||{};
    h+=`<div class="rg-alerte" role="status"><b>${L.etat==="introuvable"?"Le lien de streaming est perdu":"Le lien de streaming est à renouveler"}</b>${esc(L.message||"La station s'en occupe toute seule.")}${p.texte?"<br>"+esc(p.texte)+(p.possible===false?" (place insuffisante pour l'instant)":""):""}</div>`;
  }
  /* lot II (maquette, choix 1) : verdict en tête, « Ta version » d'abord, puis la version conseillée (carte à choisir), puis les autres */
  const ch=v.choix,pos=v.versions.filter(x=>x.possedee),ail=v.versions.filter(x=>!x.possedee);
  /* lot V (ECARTS A3) : une version déjà gardée à côté n'est pas redite « existe ailleurs » */
  const gm=(v.gardees||[]).map(g=>String((g.edition||"")+" "+(g.libelle||"")).toLowerCase());
  const ailF=ail.filter(x=>!(x.edition&&gm.some(g=>g.includes(x.edition.replace(/ \(.*$/,"").replace(/ · .*$/,"").toLowerCase()))));
  const sans=t=>{const r=String(t||"").replace(/^Tu gagnes\s*:?\s*/i,"");return r?r[0].toUpperCase()+r.slice(1):""};
  const V_=v.gardees&&v.gardees.length?["Deux versions gardées.","Les deux sont sur le disque : choisis celle à lire."]
    :ch?["Une meilleure version existe.",sans(ch.gagne)||"La station la conseille ; rien n'est pris sans ton accord."]
    :def.possedee&&def.allegee?["Version allégée.","Une meilleure est recherchée : la maison veut toujours l'original."]
    :def.possedee&&def.meilleure?["Tu as la meilleure version.","Aucune version relevée ne fait mieux que la tienne."]
    :ailF.some(x=>x.mieux)?["Une meilleure version existe ailleurs.","Elle n'est pas encore proposée au choix ; rien n'est pris sans ton accord."]:null;
  const voir=ch||ailF.some(x=>x.mieux);   /* lot V (ECARTS A4) : icône (jamais la couleur seule) et saut vers la version */
  h=(V_?`<div class="rg-verdict" aria-live="polite"><p class="rg-vt">${IC(V_[0].startsWith("Tu as")||V_[0].startsWith("Deux")?"circle-check":V_[0].startsWith("Version allégée")?"triangle-alert":"circle-arrow-up")}<span>${esc(V_[0])}</span></p><p>${esc(V_[1])}</p>${voir?`<button type="button" class="rg-voir" data-rg-voir>${ch?"Voir la version conseillée":"Voir cette version"} ${IC("chevron-down")}</button>`:""}</div>`:"")
    +`<div class="rg-grille"><div class="rg-g">`+h;
  const G=Array.isArray(v.gardees)?v.gardees.filter(x=>x&&typeof x==="object"):[];
  const nePlus=g&&g.etat==="sur_le_disque"&&g.peut_revenir?`<button type="button" class="rg-ne-plus" data-rg="ne-plus">${IC("trash-2")}<span>Ne plus garder sur le disque<small>La copie part dans la corbeille (14 jours), le film reste en streaming</small></span></button>`:"";
  const principale=pos.map(x=>carte(x,{pied:garderHTML(def,g,L)+nePlus})).join("")+actions(o,def,g,L,pos.some(x=>x.defaut));
  if(G.length){   /* B5 : deux versions gardées = onglets en tête, la même fiche dessous, « Lire cette version » en bouton */
    const nomG=x=>String(x.edition||x.libelle||"gardée à côté").replace(/ \(.*$/,"");
    h+=`<div class="rg-tabs" role="tablist" aria-label="Versions gardées"><button type="button" role="tab" id="rg-t0" aria-controls="rg-p0" aria-selected="true">Version principale</button>${G.map((x,i)=>`<button type="button" role="tab" id="rg-t${i+1}" aria-controls="rg-p${i+1}" aria-selected="false" tabindex="-1">Autre version : ${esc(nomG(x))}</button>`).join("")}</div>
      <div role="tabpanel" id="rg-p0" aria-labelledby="rg-t0">${principale}</div>`
      +G.map((x,i)=>`<div role="tabpanel" id="rg-p${i+1}" aria-labelledby="rg-t${i+1}" hidden><div class="rg-v rg-gardee"><p class="rg-sur">Autre version chez toi</p><dl>
      <dt>Image</dt><dd>${esc(x.image||"Inconnue")}</dd><dt>Son</dt><dd>${esc(x.son||"Inconnu")}</dd><dt>Langues</dt><dd>${esc(x.langues||"Non indiquées")}</dd><dt>Sous-titres</dt><dd>${esc(x.sous_titres||"Non indiqués")}</dd><dt>Montage</dt><dd>${esc(x.edition||x.libelle||"Version cinéma")}</dd></dl>
      <p class="rg-pied12">${esc([x.taille_txt,x.duree_txt,"Sur le disque"].filter(Boolean).join(" · "))}</p>
      <p class="rg-etat">Gardée à côté de ta meilleure version${x.depuis?`, depuis le ${esc(dateC(x.depuis).replace(/\.$/,""))}`:""}.</p>
      <button type="button" class="rg-lire" data-rg-gardee="${esc(x.id)}">${IC("play")}Lire cette version</button></div></div>`).join("");
  }else h+=principale;
  h+=`</div><div class="rg-d">`;
  if(ch)h+=`<div id="rg-conseillee"><p class="rg-sur rg-sur-l">Conseillée</p>${carteChoix(ch,true)}</div>`;
  {const rl=v.existante&&v.existante.releve,un=(x,i)=>carte(x,{releve:rl,id:i?"":"rg-ail0"});
   if(ailF.length>1){   /* B2 : familles avec leur conclusion, dès qu'il y a plus d'une autre version */
     let i=0;for(const [k,nom] of FAM){const L=ailF.filter(x=>famille(x)===k);if(!L.length)continue;
       h+=`<div class="rg-fam"><h4>${esc(nom)}</h4><p>${esc(conclusion(L))}</p></div>`+L.map(x=>un(x,i++)).join("")}
   }else h+=ailF.map(un).join("")}
  if(v.existante&&v.existante.connue===false&&!ailF.length&&!ch&&!(v.gardees||[]).length)h+=`<p class="rg-pied">Le relevé des versions qui existent ailleurs n'est pas encore disponible pour ce film.</p>`;
  else if(v.existante&&v.existante.releve)h+=`<p class="rg-pied">Versions existantes relevées le ${esc(dateC(v.existante.releve).replace(/\.$/,""))}.${ch?" Rien n'est téléchargé sans ton accord.":" Rien à décider pour l'instant."}</p>`;
  else if(!ch)h+=`<p class="rg-pied">Rien à décider pour l'instant.</p>`;   /* B8 : toujours dit */
  if(v.retour&&v.retour.deux)h+=`<p class="rg-etat rg-deux">${IC("circle-check")} ${esc(phr(v.retour.message||"Ton ancienne version est gardée à côté : les deux sont là."))}</p>`;   /* lot E : pas de « Revenir » */
  if(v.retour&&v.retour.possible){const R=v.retour;   /* lot D : film remplacé depuis moins de 30 jours */
    h+=`<div class="rg-v rg-retour"><h4>${IC("rotate-ccw")} Ta version d'avant</h4><p class="rg-etat">${esc(R.texte||"")}${R.actuelle?` Ta version actuelle : ${esc(R.actuelle)}.`:""}</p>${R.gagne?`<p class="rg-gagne">${esc(R.gagne)}</p>`:""}<p class="rg-perd${R.perte&&R.perte.elements&&R.perte.elements.length?" rg-perd-oui":""}">${IC("triangle-alert")}<span>${esc((R.perte&&R.perte.ligne)||"")}</span></p>
      <div class="rg-acts"><button type="button" data-choix="revenir" data-cle="${esc(R.cle)}" data-ticket="${esc(R.ticket)}" data-perd="${esc([R.gagne,(R.perte&&R.perte.ligne)||""].filter(Boolean).join("\n"))}"${R.demande?" disabled":""}>${IC("rotate-ccw")}<span>Revenir à ma version d'avant<small>${R.demande?"Demandé : la station s'en occupe.":esc(R.jusque||"possible 30 jours après le changement")}</small></span></button></div></div>`}
  h+=`</div></div>`;
  if(!pos.some(x=>x.defaut))h+=nePlus;
  c.innerHTML=h;brancher(c,o,def,g,L);
  /* B3 : une seule ligne ouverte à la fois */
  const reps=[...c.querySelectorAll(".rg-rep")],ouvrirRep=(b,oui)=>{b.setAttribute("aria-expanded",String(oui));const z=c.querySelector("#"+b.getAttribute("aria-controls"));if(z)z.hidden=!oui};
  reps.forEach(b=>b.addEventListener("click",()=>{const oui=b.getAttribute("aria-expanded")!=="true";reps.forEach(x=>ouvrirRep(x,false));ouvrirRep(b,oui)}));
  /* B5 : onglets (toucher, flèches gauche et droite) */
  const tabs=[...c.querySelectorAll('.rg-tabs [role="tab"]')],choisirTab=t=>{tabs.forEach(x=>{const oui=x===t;x.setAttribute("aria-selected",String(oui));x.tabIndex=oui?0:-1;const z=c.querySelector("#"+x.getAttribute("aria-controls"));if(z)z.hidden=!oui})};
  tabs.forEach((t,i)=>{t.addEventListener("click",()=>choisirTab(t));t.addEventListener("keydown",e=>{if(e.key!=="ArrowRight"&&e.key!=="ArrowLeft")return;e.preventDefault();const n=tabs[(i+(e.key==="ArrowRight"?1:tabs.length-1))%tabs.length];choisirTab(n);n.focus()})});
  const vo=c.querySelector("[data-rg-voir]");if(vo)vo.onclick=()=>{const z=c.querySelector("#rg-conseillee")||c.querySelector("#rg-ail0");const zb=z&&z.querySelector(".rg-rep");if(zb&&zb.getAttribute("aria-expanded")!=="true")zb.click();if(z)z.scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"})};
  c.querySelectorAll("[data-rg-gardee]").forEach(b=>b.addEventListener("click",()=>{const x=(v.gardees||[]).find(y=>y.id===b.dataset.rgGardee);
    if(x&&window.versionGardee){c.closest("dialog").close();window.versionGardee({type:"movie",tmdb:+o.tmdb,titre:o.titre||o.title||""},x)}}));   /* lot E */
}
function garderHTML(def,g,L){   /* B6 : dans le pied de « Ta version » */
  if(g&&g.dans_mediatheque&&g.eligible&&(g.etat==="aucun"||g.etat==="refuse"||g.etat==="echec_definitif")){
    const pris=(def&&def.taille_txt)||g.taille_txt||"";
    const libre=L&&L.proposition&&L.proposition.reste_apres_go!=null?"il restera "+go(L.proposition.reste_apres_go):(g.place_txt?"place libre "+g.place_txt:"");
    return g.place_suffisante===false
      ?`<p class="rg-pied">Garder sur le disque : place insuffisante pour ce film aujourd'hui${g.place_txt?" ("+esc(g.place_txt)+" libres)":""}.</p>`
      :`<div class="rg-acts"><button type="button" data-rg="garder">${IC("hard-drive")}<span>Garder sur le disque<small>${esc([pris?"prend "+pris:"",libre].filter(Boolean).join(" · ")||"copie à l'identique, vérifiée")}</small></span></button></div>`;
  }
  if(g&&g.etat&&g.etat!=="aucun"&&g.libelle)return `<p class="rg-pied">${IC("hard-drive")} ${esc(g.libelle)}</p>`;
  return "";
}
function actions(o,def,g,L,sansGarder){
  const el=$("#f-options");
  const tv=el&&el.querySelector(".tv-bt.tv-lire"),tel=el&&el.querySelector('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]');
  const telDl=el&&el.querySelector('#tel-film [data-t="vlc"],#tel-film [data-t="dl-orig"],#tel-film [data-t="infuse"]');
  let h=`<div class="rg-acts">`;
  if(tv||tel)h+=`<button type="button" class="rg-prim" data-rg="regarder">${IC(tv?"tv":"play")}<span>Regarder<small>${tv?"Sur la TV, en meilleure qualité":"Sur cet appareil, fichier original"}</small></span></button>`;
  if(!sansGarder)h+=garderHTML(def,g,L).replace(/<div class="rg-acts">|<\/div>/g,"");
  if(telDl&&def&&def.taille_go){
    const min=Math.max(1,Math.round(def.taille_go*1000/25/60));   // hypothèse : environ 25 Mo/s sur le Wi-Fi de la maison
    h+=`<button type="button" data-rg="telecharger">${IC("download")}<span>Télécharger sur cet appareil<small>Fichier original, ${esc(def.taille_txt)} · environ ${min<60?min+" min":Math.floor(min/60)+" h"+(min%60?" "+String(min%60).padStart(2,"0"):"")} à la maison · s'ouvre dans ton lecteur vidéo</small></span></button>`;
  }
  return h+`</div>`;
}
function brancher(c,o,def,g,L){
  c.querySelectorAll("[data-rg]").forEach(b=>b.addEventListener("click",async()=>{
    const a=b.dataset.rg,dl=c.closest("dialog");
    /* lot Versions (26/12) : ces deux boutons parlent de la version principale : elle devient la version lue si une autre était retenue */
    if((a==="regarder"||a==="telecharger")&&window.versionsIci)await window.versionsIci.principale(o);
    if(a==="regarder"){dl.close();if(!vise(".tv-bt.tv-lire")&&!vise('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]'))(window.journalAppui&&window.journalAppui("regarder_feuille.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"));return}   /* 29/12 : plus d'appui muet */
    if(a==="telecharger"){dl.close();if(!vise('#tel-film [data-t="vlc"],#tel-film [data-t="dl-orig"],#tel-film [data-t="infuse"]'))(window.journalAppui&&window.journalAppui("regarder_feuille.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"));return}
    if(a==="ne-plus"){dl.close();if(!vise('[data-g="retour"]'))(window.journalAppui&&window.journalAppui("regarder_feuille.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"));return}
    if(a==="garder"){
      const pris=(def&&def.taille_txt)||g.taille_txt||"";
      const reste=L&&L.proposition&&L.proposition.reste_apres_go!=null?go(L.proposition.reste_apres_go):"";
      const t=[pris?"Place prise : "+pris+".":"",reste?"Il restera "+reste+" sur le disque.":(g.place_txt?"Place libre aujourd'hui : "+g.place_txt+".":""),
        "Copie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé."].filter(Boolean).join("\n");
      dl.close();
      if(!await window.confirmerFeuille("Garder sur le disque",t,"Garder"))return;
      try{const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
          body:JSON.stringify({type:"movie",tmdb:+o.tmdb,action:"garder",profil:typeof profil==="string"?profil:"parent",origine:"8480"})});
        const d=await r.json().catch(()=>({}));if(typeof msg==="function")msg(d.message||(d.ok?"Copie demandée : elle se fera à un moment calme.":"La copie n'a pas pu être demandée pour l'instant."));
      }catch(e){if(typeof msg==="function")msg("La station ne répond pas : réessaie dans un moment.")}
      delete CACHE[String(o.tmdb)];
    }
  }));
}
window.regarderVersions=ouvrir;
window.regarderCarteChoix=carteChoix;   /* « À choisir » de l'accueil (regarder.js) : détail d'un film en feuille */
function carteChoix(x,dansFeuille){
  const sans=(t,d)=>{const r=String(t||"").replace(new RegExp("^"+d+"\\s*:?\\s*","i"),"");return r?r[0].toUpperCase()+r.slice(1):r};
  const ligne=v=>esc([v.texte||[v.image,v.son].filter(Boolean).join(" · "),v.edition,v.taille_go?go(v.taille_go):"",v.debit_mbits?String(Math.round(v.debit_mbits)).replace(".",",")+" Mb/s":""].filter(Boolean).join(" · "));
  const cote=(t,v)=>`<dt>${t}</dt><dd>${ligne(v)}</dd>`;
  const gp=(g,p)=>`${g?`<dt>Tu gagnes</dt><dd>${esc(sans(g,"Tu gagnes"))}</dd>`:""}`;   /* lot D : la perte a sa propre ligne, toujours affichée */
  const pl=v=>{const P=v&&v.perte;const t=P&&P.ligne||"Ce que tu perdrais n'est pas indiqué par la station : ne prends pas à l'aveugle.";
    const st=v&&v.a_confirmer?`<p class="rg-perd rg-perd-oui rg-a-conf">${IC("triangle-alert")}<span>À confirmer : ${esc(v.confirmer||t)}</span></p>`:"";
    const rv=v&&v.a_revoir?`<p class="rg-etat rg-a-revoir">${esc(v.a_revoir)}</p>`:"";
    return `${rv}<p class="rg-perd${P&&P.elements&&P.elements.length?" rg-perd-oui":""}">${IC("triangle-alert")}<span>${esc(t)}</span></p>${st}`};
  const dp=v=>` data-perd="${esc([(v&&v.perte&&v.perte.ligne)||"Ce que tu perdrais n'est pas indiqué par la station.",v&&v.confirmer&&!(v.perte&&v.perte.ligne||"").includes(v.confirmer)?v.confirmer:""].filter(Boolean).join("\n"))}"`;
  /* lot E (station 2d23f96) : « Garder les deux », conseillé quand la perte est une édition ou la VF ; la place prise est dite avant de confirmer */
  const cons=v=>!!(v&&v.garder_les_deux&&((v.pertes||[]).some(k=>/^(imax|longue|cinema|edition|vf)$/.test(k))||/édition|française|\bVF\b/.test((v.perte&&v.perte.ligne)||"")));
  const deux=v=>{const G=v&&v.garder_les_deux;if(!G||!G.possible)return "";const c_=cons(v);
    return `<button type="button"${c_?' class="rg-prim"':""} data-choix="garder_les_deux" data-cle="${esc(v.cle)}" data-perd="${esc([G.explication,G.place].filter(Boolean).join("\n"))}">${IC("hard-drive")}<span>${c_?"Conseillé : ":""}${esc(G.libelle||"Garder les deux")}<small>${esc(G.place||"")}</small></span></button>`};
  const garder=`<button type="button" data-choix="garder" data-cle="${esc(x.cle)}">${IC("check")}<span>Garder la mienne<small>On ne te le redemandera pas pour cette version</small></span></button>`;
  if(x.autre){   /* pwa-suite-20261224 : face à face, le remux par défaut, l'autre édition à côté avec son débit ; trois actions */
    const F=x.face_a_face||{};
    return `<div class="rg-v">${dansFeuille?"":`<h4>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</h4>`}<dl>${cote("Ta version",x.possede)}</dl>
      <div class="rg-ff"><div class="rg-ff-c rg-def"><b>${IC("star")} Par défaut : ${esc(x.candidate.edition||"remux du disque")}</b><p>${esc(F.defaut||ligne(x.candidate))}</p><dl>${cote("Version",x.candidate)}${gp(x.gagne,x.perd)}</dl>${pl(x)}</div>
        <div class="rg-ff-c"><b>À côté : ${esc(x.autre.edition||"autre édition")}</b><p>${esc(F.autre||ligne(x.autre))}</p><dl>${cote("Version",x.autre)}${gp(x.autre.gagne,x.autre.perd)}</dl>${pl(x.autre)}</div></div>
      ${x.autre.raison||x.raison?`<p class="rg-etat">${esc(x.autre.raison||x.raison)}</p>`:""}
      <div class="rg-acts" style="margin:12px 0 0">${cons(x)?deux(x):""}<button type="button"${cons(x)?"":' class="rg-prim"'} data-choix="prendre" data-cle="${esc(x.cle)}"${dp(x)}>${IC("circle-arrow-up")}<span>Prendre le ${esc(x.candidate.edition||"remux")}<small>${esc(ligne(x.candidate))} · la tienne va dans la corbeille (14 jours)</small></span></button>
      <button type="button" data-choix="prendre" data-cle="${esc(x.autre.cle)}"${dp(x.autre)}>${IC("circle-arrow-up")}<span>Prendre la version ${esc(x.autre.edition||"autre")}<small>${esc(ligne(x.autre))}</small></span></button>
      ${cons(x)?"":deux(x)}${deux(x.autre)}${garder}</div></div>`}
  return `<div class="rg-v">${dansFeuille?"":`<h4>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</h4>`}<dl>${cote("Ta version",x.possede)}${cote("L'autre",x.candidate)}
      ${gp(x.gagne,x.perd)}</dl>${pl(x)}${x.raison?`<p class="rg-etat">${esc(x.raison)}</p>`:""}
      <div class="rg-acts" style="margin:12px 0 0">${cons(x)?deux(x):""}<button type="button"${cons(x)?"":' class="rg-prim"'} data-choix="prendre" data-cle="${esc(x.cle)}"${dp(x)}>${IC("circle-arrow-up")}<span>Prendre l'autre version<small>La tienne va dans la corbeille (14 jours)</small></span></button>
      ${cons(x)?"":deux(x)}${garder}</div></div>`;
}
document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-choix-fiche]");if(!b)return;const dl=b.closest("dialog");if(dl)dl.close();
  if(typeof ouvrirFiche==="function")ouvrirFiche({type:"movie",tmdb:+b.dataset.choixFiche,titre:"",_m:"choisir"});
});
document.addEventListener("click",async ev=>{
  const b=ev.target.closest("[data-choix]");if(!b)return;
  if(b.dataset.choix==="prendre"&&!await window.confirmerFeuille("Prendre quand même ?",(b.dataset.perd||"Ce que tu perdrais n'est pas indiqué par la station.")+"\nElle sera prise aux heures creuses ; ta version actuelle ira dans la corbeille (14 jours), récupérable.","Prendre"))return;   /* lot II (choix 3) : « Tu perds » une seule fois */   /* lot D : la perte d'abord */
  if(b.dataset.choix==="garder_les_deux"&&!await window.confirmerFeuille("Garder les deux",(b.dataset.perd||"")+"\nLa station prend la nouvelle version aux heures creuses et garde la tienne à côté : rien ne part à la corbeille.","Garder les deux"))return;   /* lot E */
  if(b.dataset.choix==="revenir"&&!await window.confirmerFeuille("Revenir à ma version d'avant",(b.dataset.perd||"")+"\nLa station remet ton ancienne version (de la corbeille) et range l'actuelle dans la corbeille (14 jours).","Revenir"))return;
  b.disabled=true;
  let d;try{const r=await fetch("/w/a-choisir/decision",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({cle:b.dataset.cle,decision:b.dataset.choix,ticket:b.dataset.ticket||undefined,confirme_perte:b.dataset.choix==="prendre"?true:undefined})});d=await r.json().catch(()=>({}))}
  catch(e){d={ok:false,message:"La station ne répond pas : réessaie dans un moment."}}
  if(typeof msg==="function")msg(d.message||(d.ok?"C'est noté.":"Choix non enregistré."));
  b.disabled=false;if(d.ok){const vt=b.closest("#rg-feuille")&&document.querySelector("#rg-feuille .rg-vt");if(vt){vt.textContent="C'est noté.";const z=document.getElementById("rg-conseillee");if(z)z.remove()}
    const dl=b.closest("dialog#rg-choix");if(dl)dl.close();choix();if(b.dataset.choix==="revenir"){b.disabled=true;b.querySelector("small").textContent="Demandé : la station s'en occupe."}}
});
})();
