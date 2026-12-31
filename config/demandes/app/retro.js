/* retro.js : « Ta rétrospective » (façon Wrapped) et « Santé des fichiers » dans l'onglet Bilan (19/12/2026, chantier collections-20261219).
   Chargé après page.html ; s'accroche à chargerBilan (fonction globale). Données : GET /w/retro, /w/integrite (retro.py), lecture seule.
   Partage : image PNG dessinée dans le navigateur (canvas), envoyée par le menu de partage du téléphone ou téléchargée. */
"use strict";
(function(){
  const bilan=document.getElementById("vue-bilan");if(!bilan)return;
  const css=`
  .wr-hero{border-radius:18px;padding:18px;color:#fff;background:linear-gradient(135deg,#5b2bd1 0%,#c2185b 55%,#ff8f00 100%);box-shadow:var(--ombre);margin:6px 0 12px}
  .wr-hero .p{font-size:14px;opacity:.9;text-transform:uppercase;letter-spacing:.08em}
  .wr-hero .h{font-size:40px;font-weight:800;line-height:1.05;margin:6px 0;font-variant-numeric:tabular-nums}
  .wr-hero .l{font-size:16px;opacity:.95}
  .wr-hero .h .q{font-size:20px;font-weight:700;letter-spacing:0;white-space:nowrap}   /* lot 14 : la période dans le chiffre, sur la même ligne */
  .wr-cartes{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
  .wr-c{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px;min-width:0}
  .wr-c h4{margin:0 0 8px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim)}
  .wr-c ol{margin:0;padding-left:1.3em}.wr-c li{margin:3px 0}.wr-c li small{color:var(--dim)}
  .wr-aff{display:flex;gap:8px;overflow-x:auto;scrollbar-width:none}.wr-aff figure{margin:0;flex:none;width:74px;text-align:center;font-size:12px;color:var(--dim)}
  .wr-aff img,.wr-aff .vide-a{width:74px;height:111px;object-fit:cover;border-radius:8px;display:block;background:var(--card2)}
  .wr-aff .vide-a.m-teinte{background:hsl(var(--h) 22% 13%);color:#F2EEE6;display:flex;align-items:flex-end;padding:6px;box-sizing:border-box}
  .wr-aff .vide-a.m-teinte b{font-size:12px;font-weight:600;line-height:1.2;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
  html[data-theme="clair"] .wr-aff .vide-a.m-teinte{background:hsl(var(--h) 24% 82%);color:#15100A}
  .wr-aff figcaption{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:3px}
  .wr-gros{font-size:28px;font-weight:800}
  .wr-hero .m{margin-top:10px;padding-top:10px;border-top:1px solid var(--s3,var(--line));font-size:14px;color:var(--t2,var(--dim))}
  .wr-suite{margin-top:12px}.wr-cartes[hidden],.wr-reste[hidden]{display:none}   /* 29/12 (session-page) : cartes repliées */
  .wr-plus{display:inline-flex;align-items:center;min-height:44px;margin:12px 0 0}.wr-reste{font-size:14px;color:var(--t2,var(--dim));margin:6px 0 0}
  .wr-src{font-size:14px;color:var(--dim);margin:10px 0 0}.wr-src b{color:var(--txt)}
  .wr-barre{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:4px 0 8px}
  .wr-barre select{font:inherit;min-height:40px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);padding:4px 10px}
  .sf-prog{height:8px;border-radius:6px;background:var(--s3,var(--line));overflow:hidden;margin:6px 0}.sf-prog b{display:block;height:100%;background:var(--t2,var(--dim))}
  .wr-qui{margin:0;padding:3px;flex:none}.wr-qui button{min-height:40px;padding:0 14px}.wr-perso{color:var(--t2,var(--dim));font-size:14px;margin:6px 0 12px}
  /* sante-fichiers-20261226 : phrase en tête, puces filtrantes, lignes groupées par titre, sans cadre ni couleur de gravité */
  .sf-tete{display:flex;align-items:center;gap:4px;margin:4px 0 2px;font-size:16px;font-weight:600;color:var(--t1,var(--txt))}
  .sf-tete .d-aide{margin:-6px 0 -6px 2px}
  #sf-aide h4{margin:10px 0 4px;font-size:14px;color:var(--t1,var(--txt))}#sf-aide h4:first-child{margin-top:0}#sf-aide p{margin:0 0 4px}
  .sf-puces{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}.sf-puces .puce b{font-weight:700;margin-left:6px;font-variant-numeric:tabular-nums}
  .sf-rien{font-size:14px;color:var(--t2,var(--dim));margin:8px 0}
  .sf-l{list-style:none;margin:0;padding:0}
  .sf-p{background:var(--s1,var(--card));border:0;border-radius:var(--r,12px);padding:10px 12px;margin:8px 0;display:flex;gap:10px;align-items:flex-start}
  .sf-p .c{flex:1;min-width:0}.sf-p .t{font-weight:700;overflow-wrap:anywhere}.sf-p .t small{font-weight:400;color:var(--t2,var(--dim));font-size:14px}
  .sf-p .s{color:var(--t2,var(--dim));font-size:14px;overflow-wrap:anywhere;margin-top:2px}.sf-p .pr{font-size:14px;margin-top:4px;color:var(--t1,var(--txt))}
  .sf-p details>summary{cursor:pointer;color:var(--t2,var(--dim));font-size:14px;min-height:44px;display:flex;align-items:center}
  .sf-p details ul{margin:0 0 4px;padding-left:1.1em;font-size:14px;color:var(--t2,var(--dim))}.sf-p details li{margin:4px 0;overflow-wrap:anywhere}.sf-p details li b{color:var(--t1,var(--txt));font-weight:600}
  .sf-techt-t{font-size:12px;color:var(--t2,var(--dim));margin:8px 0 2px;font-weight:600}.sf-p .pr{margin:0 0 6px}
  .sf-techt{font-size:12px;color:var(--t2,var(--dim));overflow-wrap:anywhere;margin:0 0 4px;font-family:ui-monospace,Menlo,monospace}
  .sf-p>button{flex:none;min-height:44px}
  /* 03 : « Laisser comme ça » discret (l'action principale reste « Fiche ») ; dépliage et bouton sur la même ligne */
  .sf-bas{display:flex;flex-wrap:wrap;align-items:flex-start;gap:0 18px}.sf-bas details[open]{flex-basis:100%}
  .sf-p button.sf-laisser{background:none!important;border:0!important;color:var(--t2,var(--dim));min-height:44px;padding:0 2px;font-size:14px;font-weight:500;text-decoration:underline;text-underline-offset:3px}
  .sf-p button.sf-laisser:hover{color:var(--t1,var(--txt))}
  .sf-laisses h4{margin:10px 0 2px;font-size:14px;color:var(--t1,var(--txt))}
  .sf-plus{margin:6px 0}
  .sf-pli>summary{cursor:pointer;color:var(--t2,var(--dim));font-size:14px;min-height:44px;display:flex;align-items:center}
  .sf-nv{color:var(--t1,var(--txt));font-size:12px;font-weight:700;margin-left:8px;text-transform:uppercase;letter-spacing:.04em}
  /* idée C (26/12) : « Ton mois », en tête du Bilan du profil courant ; image d'abord, sans cadre ; rien si les données manquent */
  #s-mois[hidden]{display:none}#s-mois h2{margin-bottom:8px}
  .tm-aff{display:flex;gap:12px;margin:0 0 12px}
  .tm-aff button{flex:none;width:96px;height:144px;padding:0;border:0;border-radius:var(--r-s,8px);overflow:hidden;background:var(--s2,var(--card2));cursor:pointer}
  .tm-aff img{width:100%;height:100%;object-fit:cover;display:block}.tm-aff button:focus-visible{outline:2px solid var(--laiton,#D4A54A);outline-offset:2px}
  .tm-gros{margin:0 0 4px;font-size:16px;color:var(--t2,var(--dim))}.tm-gros b{font-size:28px;font-weight:800;color:var(--t1,var(--txt));font-variant-numeric:tabular-nums;margin-right:6px}
  .tm-l{margin:4px 0 0;font-size:16px;line-height:1.45;color:var(--t1,var(--txt))}.tm-l span{color:var(--t2,var(--dim))}
  /* moonlight-page-20261228 (idées W1 à W3 du skin Moonlight, réécrites) : étagères « Vu en entier » / « En cours », barres mois et années, part des genres */
  #s-vus[hidden]{display:none}#s-vus .d-seg{margin:4px 0 10px;max-width:420px}
  .mv-et{display:flex;gap:12px;overflow-x:auto;scrollbar-width:none;padding:2px 0 6px}
  .mv-et button{flex:none;width:104px;padding:0;border:0;background:none;color:inherit;text-align:left;font:inherit;cursor:pointer}
  .mv-et .mv-a{position:relative;width:104px;height:156px;border-radius:var(--r-s,8px);overflow:hidden;background:var(--s2,var(--card2))}
  .mv-et img{width:100%;height:100%;object-fit:cover;display:block}
  .mv-et .mv-a .vide-a{width:100%;height:100%;display:flex;align-items:flex-end;padding:6px;box-sizing:border-box;background:hsl(var(--h) 22% 13%);color:#F2EEE6;font-size:12px;font-weight:600}
  html[data-theme="clair"] .mv-et .mv-a .vide-a{background:hsl(var(--h) 24% 82%);color:#15100A}
  .mv-et .mv-p{position:absolute;left:0;right:0;bottom:0;height:5px;background:rgba(0,0,0,.45)}.mv-et .mv-p b{display:block;height:100%;background:var(--laiton,#D4A54A)}
  .mv-et .mv-t{display:block;margin-top:4px;font-size:14px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .mv-et .mv-s{display:block;font-size:12px;color:var(--t2,var(--dim));white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .mv-et button:focus-visible .mv-a{outline:2px solid var(--laiton,#D4A54A);outline-offset:2px}
  .mv-pied{font-size:14px;color:var(--t2,var(--dim));margin:2px 0 0}
  .wr-c .barres{height:96px}.wr-c .barres button{flex:1;min-width:0;padding:0;border:0;border-radius:4px 4px 0 0;background:var(--info);min-height:2px;cursor:pointer}
  .wr-c .barres button.auj{background:var(--accent)}.wr-c .barres i{flex:1;min-width:0}.wr-c .barres button:disabled{cursor:default;opacity:.55}
  .wr-c .mv-gi{font-size:14px;color:var(--t2,var(--dim));margin:6px 0 0}`;
  const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

  const s1=document.createElement("section");s1.id="s-retro";
  s1.innerHTML=`<h2>Ta rétrospective</h2><div class="wr-barre"><div class="d-seg wr-qui" role="radiogroup" aria-label="Bilan de"><button type="button" role="radio" data-wr-vue="profil" aria-checked="true">Moi</button><button type="button" role="radio" data-wr-vue="foyer" aria-checked="false">Foyer</button></div><select id="wr-per" aria-label="Période"></select><button type="button" id="wr-part" class="puce">Partager en image</button><button type="button" id="wr-lb" class="puce" hidden>Exporter pour Letterboxd</button></div><div id="wr-corps"><p class="vide">Chargement…</p></div>`;
  bilan.insertBefore(s1,bilan.firstElementChild);
  const s3=document.createElement("section");s3.id="s-vus";s3.hidden=true;   /* moonlight-page (W1) : après la rétrospective, avant « Ton visionnage » */
  s3.innerHTML=`<h2>Vu en entier, en cours</h2><div class="d-seg" role="radiogroup" aria-label="Étagère"><button type="button" role="radio" data-mv="entiers" aria-checked="true">Vu en entier</button><button type="button" role="radio" data-mv="en_cours" aria-checked="false">En cours</button></div><div id="mv-corps"></div><p class="mv-pied" id="mv-pied"></p>`;
  bilan.insertBefore(s3,s1.nextSibling);
  const s0=document.createElement("section");s0.id="s-mois";s0.hidden=true;s0.innerHTML=`<h2>Ton mois</h2><div id="tm-corps"></div>`;
  bilan.insertBefore(s0,s1);
  const s2=document.createElement("section");s2.id="s-sante-f";
  /* lot A 26/12 (constat 10) : « Santé des fichiers » repliée, résumé « N fichiers à traiter » ; 3 signalements montrés, puis « Voir les … » */
  s2.innerHTML=`<details class="d-repli bi-repli" id="sf-repli"><summary><h2>Santé des fichiers<span class="n" id="c-sf"></span></h2><span class="d-res" id="sf-res"></span></summary><div id="sf-corps" class="d-corps"><p class="vide">Chargement…</p></div></details>`;
  bilan.insertBefore(s2,document.getElementById("b-sante"));

  let W=null,SF=null,PER="",SFE={a:"tout",i:"tout",na:5,ni:5,nl:10},SF_G=new Map(),VUE_W=(()=>{try{return localStorage.getItem("bilan-vue")==="foyer"?"foyer":"profil"}catch(e){return "profil"}})();
  /* pwa-suite-20261224 : Bilan du profil actif (« Moi ») ou du foyer (tous les profils additionnés) */
  const majQui=()=>{const P=window.profilActif&&window.profilActif();const m=s1.querySelector('[data-wr-vue="profil"]');if(m)m.textContent=W&&W.vue==="profil"&&W.qui_nom||(P?P.nom:"Moi");
    s1.querySelectorAll("[data-wr-vue]").forEach(b=>b.setAttribute("aria-checked",String(b.dataset.wrVue===VUE_W)))};
  s1.querySelector(".wr-qui").addEventListener("click",e=>{const b=e.target.closest("[data-wr-vue]");if(!b||b.dataset.wrVue===VUE_W)return;VUE_W=b.dataset.wrVue;
    try{localStorage.setItem("bilan-vue",VUE_W)}catch(x){}majQui();$("#wr-corps").innerHTML=`<p class="vide">Chargement…</p>`;chargerW()});
  majQui();
  const pct=v=>v==null?"—":v+" %";
  const teinteT=t=>{let h=0;for(const c of String(t||""))h=(h*31+c.charCodeAt(0))%360;return h};   /* revue design n° 10 : cadre teinté d'après le titre */
  function affiches(l,cle){return l.length?`<div class="wr-aff">${l.map(x=>`<figure>${urlOk(x.poster)?`<img src="${esc(x.poster)}" alt="" loading="lazy">`:`<span class="vide-a m-teinte" style="--h:${teinteT(x.titre)}"><b>${esc(x.titre)}</b></span>`}<figcaption title="${esc(x.titre)}">${esc(x.titre)}</figcaption><figcaption>${esc(cle(x))}</figcaption></figure>`).join("")}</div>`:`<p class="detail wr-vide">Rien sur la période.</p>`}
  function liste(l,f){return l.length?`<ol>${l.map(x=>`<li>${esc(x.nom)} <small>${esc(f(x))}</small></li>`).join("")}</ol>`:`<p class="detail wr-vide">Rien sur la période.</p>`}
  /* « regardé à la télé » et « marqué vu » (geste ou note, sans séance) : deux comptes, jamais mélangés */
  const pl=(n,m)=>n+" "+m+(n>1?"s":""),compte=o=>[o&&+o.films?pl(+o.films,"film"):"",o&&+o.episodes?pl(+o.episodes,"épisode"):""].filter(Boolean).join(" et ");
  const vueTele=()=>W.tele||{films:W.n_films,episodes:W.n_episodes},marques=()=>W.marques||{};
  const filmsTele=()=>(W.films||[]).filter(x=>x.tele!==0||x.heures>=.2),seriesTele=()=>(W.series||[]).filter(x=>x.tele!==0||x.heures>=.2);
  const sousFilm=x=>x.fois>1?x.fois+" fois":x.duree||"vu à la télé",sousSerie=x=>{const n=x.tele==null?x.episodes:x.tele;return n?n+" ép.":x.duree||""};
  /* vague 3, lot 14 : la période dite DANS le chiffre (« 28 h 55 cette année », « 24 h 39 en décembre ») ; fonction pure, essayée par node */
  function quandTxt(type,cle,libelle,an){
    const c=String(cle||""),l=String(libelle||"").trim();
    if(type==="mois"||/^\d{4}-\d{2}$/.test(c)){if(!l)return "";const a=+c.slice(0,4);return "en "+(a===an?l.replace(/\s*\d{4}$/,""):l)}
    if(/^\d{4}$/.test(c))return +c===an?"cette année":"en "+c;
    return "";
  }
  const quand=()=>quandTxt(W.type,W.periode,W.libelle,new Date().getFullYear());
  /* moonlight-page (W2) [pur] : 12 barres de hauteur proportionnelle ; mois à venir (heures null) : ni barre ni libellé ; un appui choisit la période */
  function barresHTML(L,type,cour){
    L=(Array.isArray(L)?L:[]).filter(x=>x&&typeof x==="object");if(!L.some(x=>+x.heures>0))return "";
    const mx=Math.max(...L.map(x=>+x.heures||0)),hh=v=>String(v).replace(".",",")+" h";
    const nom=x=>type==="mois"?String(x.nom||""):String(x.annee||x.cle||"");
    const court=x=>type==="mois"?nom(x).slice(0,1).toUpperCase():String(x.annee||"").slice(2);
    const b=L.map(x=>x.heures==null?`<i></i>`:`<button type="button" data-wr-p="${esc(x.cle)}" class="${String(x.cle)===String(cour)?"auj":""}" style="height:${Math.max(2,Math.round(100*(+x.heures||0)/mx))}%" ${+x.heures>0?"":"disabled"} aria-label="${esc(nom(x))} : ${esc(hh(+x.heures||0))}" title="${esc(nom(x))} : ${esc(hh(+x.heures||0))}"></button>`).join("");
    const l=L.map(x=>`<span>${x.heures==null?"":esc(court(x))}</span>`).join("");
    return `<div class="barres" role="group" aria-label="${type==="mois"?"Heures par mois":"Heures par année"}">${b}</div><div class="barres-l" aria-hidden="true">${l}</div>`;
  }
  /* moonlight-page (W3) [pur] : part des genres en 4 lignes ; « n titres sans genre connu » (non comptés dans les parts) */
  function genresHTML(G,inconnus){
    G=(Array.isArray(G)?G:[]).filter(g=>g&&g.nom).slice(0,4);const n=+inconnus||0;if(!G.length&&!n)return "";
    return (G.length?`<div class="jauges">${G.map(g=>`<div class="jauge"><span>${esc(g.nom)}</span><i><b style="width:${Math.max(0,Math.min(100,+g.pct||0))}%"></b></i><em>${+g.pct||0} %</em></div>`).join("")}</div>`:"")
      +(n?`<p class="mv-gi">${n>1?n+" titres sans genre connu":"1 titre sans genre connu"}${G.length?", hors de ces parts":""}.</p>`:"");
  }
  /* moonlight-page (W1) [pur] : une étagère (« entiers » ou « en_cours ») de GET /w/retro/vus ; règle du « vu en entier » : bilan_box (station) */
  const MOIS_C=["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."];
  function vusHTML(V,et,maintenant){
    const L=(V&&Array.isArray(V[et])?V[et]:[]).filter(x=>x&&x.titre&&(x.genre==="movie"||x.genre==="tv")&&+x.tmdb>0);
    if(!L.length)return `<p class="vide">${et==="entiers"?"Aucun titre vu en entier pour l'instant.":"Rien en cours."}</p>`;
    const jour=t=>{if(!+t)return "";const d=new Date(t*1000),a=new Date(maintenant||Date.now()).getFullYear();return "vu le "+d.getDate()+" "+MOIS_C[d.getMonth()]+(d.getFullYear()!==a?" "+d.getFullYear():"")};
    const sous=x=>et==="en_cours"?[x.genre==="tv"&&x.s!=null&&x.e!=null?"S"+x.s+" · É"+x.e:"",x.pct?x.pct+" %":"",x.reste_min?(x.reste_min<60?"reste "+x.reste_min+" min":"reste "+Math.floor(x.reste_min/60)+" h "+String(x.reste_min%60).padStart(2,"0")):""].filter(Boolean).join(" · ")
      :x.genre==="tv"?(+x.episodes>1?x.episodes+" épisodes":"1 épisode")+(x.dernier&&+x.dernier.quand?" · "+jour(x.dernier.quand):""):(+x.fois>1?x.fois+" fois · ":"")+jour(x.quand);
    return `<div class="mv-et">${L.map(x=>{const p=et==="en_cours"&&+x.pct>0?Math.min(100,+x.pct):0,s=sous(x);
      return `<button type="button" data-a="fiche" data-k="${esc(typeof garder==="function"?garder({type:x.genre,tmdb:+x.tmdb,titre:x.titre,poster:x.affiche,_m:"bilan-vus"}):"")}" aria-label="Fiche de ${esc(x.titre)}${s?", "+esc(s):""}"><span class="mv-a">${urlOk(x.affiche)?`<img src="${esc(x.affiche)}" alt="" loading="lazy" decoding="async">`:`<span class="vide-a" style="--h:${teinteT(x.titre)}">${esc(x.titre)}</span>`}${p?`<span class="mv-p" aria-hidden="true"><b style="width:${p}%"></b></span>`:""}</span><span class="mv-t">${esc(x.titre)}</span>${s?`<span class="mv-s">${esc(s)}</span>`:""}</button>`}).join("")}</div>`;
  }
  let VUS=null,ET=(()=>{try{return localStorage.getItem("bilan-etagere")==="en_cours"?"en_cours":"entiers"}catch(e){return "entiers"}})();
  function rendreVus(){
    if(!VUS||VUS.absent||VUS.ok!==true||profil==="enfants"){s3.hidden=true;return}
    const T=VUS.totaux||{},nE=(+T.films||0)+(+T.series||0),nC=+T.en_cours||0;
    s3.querySelectorAll("[data-mv]").forEach(b=>{b.setAttribute("aria-checked",String(b.dataset.mv===ET));b.textContent=(b.dataset.mv==="entiers"?"Vu en entier":"En cours")+((b.dataset.mv==="entiers"?nE:nC)?" ("+(b.dataset.mv==="entiers"?nE:nC)+")":"")});
    const h=vusHTML(VUS,ET),c=$("#mv-corps");if(c._mvH!==h){c._mvH=h;c.innerHTML=h}
    const d=+VUS.depuis?new Date(VUS.depuis*1000):null;
    $("#mv-pied").textContent=ET==="entiers"?"Vu en entier : fin atteinte et au moins 70 % du titre vraiment regardé ; sauter à la fin ne compte pas."+(d?" Mesuré depuis le "+d.getDate()+" "+MOIS_C[d.getMonth()]+" "+d.getFullYear()+".":""):"La même liste que « Reprendre » sur l'accueil. Toucher un titre ouvre sa fiche.";
    s3.hidden=false;
  }
  s3.querySelector(".d-seg").addEventListener("click",e=>{const b=e.target.closest("[data-mv]");if(!b||b.dataset.mv===ET)return;ET=b.dataset.mv;try{localStorage.setItem("bilan-etagere",ET)}catch(x){}rendreVus()});
  async function chargerVus(){try{VUS=await j("/w/retro/vus?profil="+profil)}catch(e){VUS=null}rendreVus()}
  document.addEventListener("click",e=>{const b=e.target.closest("[data-wr-p]");if(!b||b.disabled||!s1.contains(b))return;PER=b.dataset.wrP;chargerW()});   /* W2 : un appui sur une barre */
  document.addEventListener("click",e=>{const a=e.target.closest("[data-wr-aide]");if(!a)return;const b=document.getElementById("wr-src-b");if(b){b.hidden=!b.hidden;a.setAttribute("aria-expanded",String(!b.hidden))}});   /* lot 14 : (i) du pied */
  /* 29/12 (session-page) : cartes de la rétrospective au-delà de la sixième, repliées */
  const W_VIS=6;let W_TOUT=false;
  const carteW=([t,h])=>`<div class="wr-c"><h4>${t}</h4>${h}</div>`;
  const plusW=n=>W_TOUT?"Montrer moins de cartes":`Voir les ${n} autres cartes`;
  document.addEventListener("click",e=>{const b=e.target.closest("[data-wr-plus]");if(!b||!s1.contains(b))return;W_TOUT=!W_TOUT;const s=document.getElementById("wr-suite"),r=b.nextElementSibling;
    if(s)s.hidden=!W_TOUT;if(r&&r.classList.contains("wr-reste"))r.hidden=W_TOUT;b.setAttribute("aria-expanded",String(W_TOUT));b.textContent=plusW(s?s.children.length:0);if(!W_TOUT)b.scrollIntoView({block:"nearest"})});
  function hero(){
    const t=compte(vueTele()),m=compte(marques()),mes=+W.heures>0,g=W.genres&&W.genres[0]?" · surtout "+W.genres[0].nom:"",j=t?" · "+pl(+W.jours_actifs||1,"jour"):"";
    const gros=mes?W.duree:t||(m?"Rien à la télé":"Rien pour l'instant"),sous=mes?"devant la télé"+(t?" · "+t:"")+j+g:t?"à la télé"+j+", temps pas mesuré":"";
    return `<div class="h">${esc(gros)}${mes&&quand()?` <span class="q">${esc(quand())}</span>`:""}</div>${sous?`<div class="l">${esc(sous)}</div>`:""}${m?`<div class="m">${esc(m.replace(/^./,x=>x.toUpperCase()))} marqués vus à la main ou notés : comptés à part, sans temps.</div>`:""}`}
  function rendreW(){
    const C=$("#wr-corps");
    if(!W||W.absent){s1.hidden=true;return}s1.hidden=false;majQui();
    {const b=$("#wr-lb");if(b)b.hidden=W.vue!=="profil"||profil==="enfants"||!W.affilee}   /* vague4 : export du profil courant seulement, jamais Enfants ; serveur d'avant (sans « affilee ») : pas de bouton */
    const sel=$("#wr-per");sel.innerHTML=(W.periodes||[]).map(p=>`<option value="${esc(p.cle)}" ${p.cle===W.periode?"selected":""}>${esc(p.libelle)}${+p.heures?` · ${String(p.heures).replace(".",",")} h`:""}</option>`).join("")||`<option>${esc(W.libelle)}</option>`;
    const P=W.parts||{},so=W.soiree;
    const mes=W.heures_mesurees,rec=W.heures_reconstituees;
    /* vague 3, lot 14 : une carte n'est rendue que si elle a quelque chose à dire (plus de « Rien sur la période ») */
    const L=(l,f)=>l&&l.length?f(l):"";
    /* vague4 (idée n° 6, réécrite) : jours d'affilée, sur tout l'historique du profil (ou du foyer) */
    const A_=W.affilee&&typeof W.affilee==="object"?W.affilee:null;
    const cartes=[
      ["Jours d'affilée",A_&&(+A_.actuelle||+A_.record>1)?`<div class="wr-gros">${+A_.actuelle} jour${+A_.actuelle>1?"s":""}</div><div>${esc(A_.phrase||"")}</div>${A_.record_txt?`<div class="detail">${esc(A_.record_txt)}</div>`:""}`:""],
      ["Films regardés à la télé",L(filmsTele(),l=>affiches(l,sousFilm))],
      ["Séries regardées à la télé",L(seriesTele(),l=>affiches(l,sousSerie))],
      ["Marqués vus, sans temps compté",L(marques().titres,l=>affiches(l,x=>x.type==="tv"?x.marques+" ép.":"Film"))],
      ["Réalisateurs les plus vus",L(W.realisateurs,l=>liste(l,x=>String(x.heures).replace(".",",")+" h"))],
      ["Acteurs les plus vus",L(W.acteurs,l=>liste(l,x=>String(x.heures).replace(".",",")+" h"))],
      [W.type==="annee"?"Mois par mois":"Mois par mois · "+String(W.periode||"").slice(0,4),barresHTML(W.par_mois,"mois",W.periode)],   /* moonlight-page (W2) */
      ["Année par année",(W.par_annee||[]).length>1?barresHTML(W.par_annee,"annee",W.periode):""],
      ["Genres dominants",genresHTML(W.genres,W.genres_inconnus)],   /* moonlight-page (W3) : part des genres en 4 lignes, et les titres sans genre connu */
      ["Image et son (part du temps)",[P.k4,P.dv,P.atmos].every(v=>v==null)?"":`<div class="jauges">${[["4K",P.k4],["Dolby Vision",P.dv],["Atmos",P.atmos]].map(([n,v])=>`<div class="jauge"><span>${n}</span><i><b style="width:${+v||0}%"></b></i><em>${pct(v)}</em></div>`).join("")}</div>`],
      ["Plus longue soirée",so?`<div class="wr-gros">${esc(so.duree)}</div><div>${esc(so.date_txt)}${so.horaire?" · "+esc(so.horaire):""}</div><div class="detail">${esc((so.titres||[]).join(" · "))}</div><div class="detail">${so.mesure?"Mesurée (journal de la station)":"Reconstituée : additionne les titres vus ce jour-là (heure inconnue)"}</div>`:""],
      ["Sagas",L(W.sagas,l=>`<ol>${l.map(s=>`<li>${esc(s.nom)} <small>${s.titres.length} film${s.titres.length>1?"s":""} : ${esc(s.titres.join(", "))}</small></li>`).join("")}</ol>`)],
      ["Séries terminées",L(W.series_terminees,l=>`<ol>${l.map(s=>`<li>${esc(s.titre)} <small>${s.episodes} ép. · ${esc(s.statut)}</small></li>`).join("")}</ol>`)],
      ["Séries abandonnées",L(W.series_abandonnees,l=>`<ol>${l.map(s=>`<li>${esc(s.titre)} <small>${s.vus}/${s.total} · dernière fois le ${esc(s.der)}</small></li>`).join("")}</ol>`)]
    ].filter(c=>c[1]);
    /* 29/12 (session-page) : six cartes montrées, les autres derrière « Voir les N autres cartes » (leurs titres restent écrits dessous) ; le Bilan dépassait 4 500 px sur iPhone (4 829 à 5 425 px mesurés).
       Une seule carte de plus n'est jamais cachée. Le choix tient tant que la page reste ouverte (changement de période ou de « Moi / Foyer » compris). */
    const nv=cartes.length>W_VIS+1?W_VIS:cartes.length;
    const src=`${rec?`Mesuré : ${String(mes).replace(".",",")} h. D'après la télé : ${String(rec).replace(".",",")} h. `:""}${W.mesure_depuis?"Temps mesuré depuis le "+esc(W.mesure_depuis)+".":"Aucune séance mesurée pour l'instant."} ${esc(W.methode||"")} Une série compte comme abandonnée après 60 jours sans lecture.`;
    C.innerHTML=`<div class="wr-hero"><div class="p">${esc(W.type==="mois"?W.libelle:W.libelle.replace("l'année","Année"))}</div>${hero()}</div>
      ${W.perso?`<p class="wr-perso">${esc(W.vue==="foyer"?"Le foyer":W.qui_nom||"")} : ${W.perso.notes.adore} « J'adore » · ${W.perso.notes.aime} « J'aime » · ${W.perso.notes.naime} « Je n'aime pas » · ${W.perso.demandes} demande${W.perso.demandes>1?"s":""} ${esc(quand()||"sur la période")}</p>`:""}
      ${cartes.length?`<div class="wr-cartes">${cartes.slice(0,nv).map(carteW).join("")}</div>${nv<cartes.length?`<div class="wr-cartes wr-suite" id="wr-suite"${W_TOUT?"":" hidden"}>${cartes.slice(nv).map(carteW).join("")}</div><button type="button" class="puce wr-plus" data-wr-plus aria-expanded="${W_TOUT}" aria-controls="wr-suite">${plusW(cartes.length-nv)}</button><p class="wr-reste"${W_TOUT?" hidden":""}>${cartes.slice(nv).map(c=>esc(c[0])).join(" · ")}</p>`:""}`:""}
      <p class="wr-src">Comment le temps est compté<button type="button" class="d-aide" data-wr-aide aria-expanded="false" aria-controls="wr-src-b" aria-label="Comment le temps est compté">${typeof ic==="function"?ic("info"):""}</button></p><p class="d-bulle" id="wr-src-b" hidden>${src}</p>`;
  }
  /* sante-fichiers-20261226 : « Santé des fichiers » en mots de tous les jours, quel que soit le relevé de la nuit.
     Les mots viennent de la route (retro.sf_mots) ; net() est le dernier filet si un ancien serveur ou un relevé abîmé passe un nom brut.
     Seule action : la fiche du titre (aucune recherche ni prise de version, aucune suppression). Un bloc n'est réécrit que si son contenu change. */
  const NET=[[/⬆\uFE0F?\s*/g,""],[/\{(?:tmdb|imdb|tvdb)-[^}]*\}/gi,""],[/\[[^\]]*\]/g,""],[/[^\s«»:;,()]*\.(?:mkv|mp4|avi|m4v|m2ts|ts|wmv|srt|ass|ssa|sub|idx|sup|nfo)\b/gi,"le fichier"],
    [/\b(?:x26[45]|h\.?26[45]|hevc|avc|xvid|divx|remux|web-?dl|webrip|bluray|bdrip|hdtv|sdtv|truehd|atmos|dts(?:-hd)?|ac3|e-?ac-?3|aac|flac|mp3|10bit|8bit)\b/gi,""],
    [/\bchez alldebrid\b/gi,"en ligne"],[/\balldebrid\b/gi,"le service de lecture en ligne"],[/\btmdb annonce\b/gi,"la durée annoncée est de"],[/\btmdb\b/gi,"la fiche du film"],
    [/\bbazarr\b/gi,"la recherche de sous-titres"],[/\b(?:radarr|sonarr)\b/gi,"la station"],[/\bkodi\b/gi,"la télé"],[/\bVOSTFR\b/g,"langue d'origine sous-titrée en français"],
    [/\bmulti\b/gi,"français et langue d'origine"],[/\bST FR\b/g,"sous-titres français"],[/\bFR\b/g,"français"],[/\bVF\b/g,"français"],[/\bVO\b/g,"langue d'origine"],
    [/\s+([,.)])/g,"$1"],[/\(\s*\)/g,""],[/\s{2,}/g," "]];
  const net=t=>{t=String(t??"");for(const [m,r] of NET)t=t.replace(m,r);return t.replace(/^[\s\-·;,]+|[\s\-·;,]+$/g,"")};
  const poserSF=(el,h)=>{if(el&&el._sfH!==h){el._sfH=h;el.innerHTML=h}};
  const plS=(n,m)=>n+" "+m+(n>1?"s":"");
  const CAT_MOTS={"lien-casse":["Lien de lecture en ligne cassé","Lien cassé"],illisible:["Fichier illisible","Illisible"],tronque:["Fichier coupé avant la fin","Coupé"],
    duree:["Durée différente de celle annoncée","Durée"],audio:["Langue du son à revoir","Langue du son"],"sous-titres":["Sous-titres français manquants","Sous-titres manquants"],
    desynchro:["Sous-titres peut-être décalés","Sous-titres décalés"],doublon:["Fichier en double","En double"]};   /* ancien serveur sans « sf » */
  function catsSF(){
    if(SF.sf&&Array.isArray(SF.sf.cats))return SF.sf.cats;
    return (SF.compteurs||[]).filter(c=>c&&typeof c==="object").map(c=>{const m=CAT_MOTS[c.cat]||[net(c.txt)||"Autre signalement",net(c.txt)||"Autre"];return {cat:c.cat,txt:m[0],puce:m[1],n:+c.n||0,n_info:+c.n_info||0}});
  }
  function groupesSF(l,pre){   /* une ligne par film ; une ligne par série et par sorte de signalement (« Dragon Ball Super : 4 épisodes ») */
    const m=new Map();
    for(const x of l){
      const serie=x.serie!=null?x.serie:(x.type==="episode"?net(String(x.titre||"").replace(/ S\d+E\d+$/,"")):"");
      const k=(x.cat||"")+"|"+(serie?"s:"+(x.tmdb||serie):"m:"+(x.cle||x.titre_aff||x.titre));
      let g=m.get(k);if(!g){g={id:pre+m.size,cat:x.cat,serie,titre:serie||x.titre_aff||net(x.titre)||"Titre inconnu",type:x.type,tmdb:x.tmdb,l:[],nouveau:false};m.set(k,g)}
      g.l.push(x);g.nouveau=g.nouveau||!!x.nouveau;
    }
    return [...m.values()];
  }
  const phraseSF=x=>x.phrase||(t=>t?t[0].toUpperCase()+t.slice(1):"")(net(String(x.texte||"").replace(/^[^:]*[\[{.][^:]*\s:\s/,"").replace(/\s*\(pistes : [^)]*\)/g,"")));
  const conseilSF=x=>x.conseil!=null?x.conseil:"";
  const epSF=x=>x.ep!=null?x.ep:((/ S(\d+)E(\d+)$/.exec(x.titre||"")||[]).slice(1).map(Number).reduce((a,v,i)=>a+(i?" · É":"S")+v,""));
  function ligneSF(g,q){
    SF_G.set(g.id,g);
    const x=g.l[0],n=g.l.length,c=catsSF().find(c=>c.cat===g.cat),cat=c?c.txt:"Autre signalement";
    const k=g.tmdb?garder({type:g.type==="movie"?"movie":"tv",tmdb:+g.tmdb,titre:g.titre,_m:"sante"}):"";
    const ph0=phraseSF(x),memes=g.l.every(y=>phraseSF(y)===ph0),co=conseilSF(x);
    const t=g.serie?(n>1?`${esc(g.titre)} <small>${n} épisodes</small>`:`${esc(g.titre)} <small>${esc(epSF(x))}${x.ep_titre?" · "+esc(x.ep_titre):""}</small>`):esc(g.titre);
    const min=t=>t&&/^[A-ZÀ-Ý][a-zà-ÿ' ]/.test(t)?t[0].toLowerCase()+t.slice(1):t;   /* après « : », minuscule (pas pour un sigle) */
    const eps=g.serie&&n>1?`<ul>${g.l.map(y=>`<li><b>${esc(epSF(y))}</b>${y.ep_titre?" · "+esc(y.ep_titre):""}${memes?"":" : "+esc(min(phraseSF(y)))}</li>`).join("")}</ul>`:"";
    const tech=g.l.some(y=>(y.tech&&y.tech.length)||y.fichier);
    /* lot ramassé : titre, sorte et phrase visibles ; conseil, épisodes et détail technique dans un seul dépliage (technique écrit à l'ouverture) */
    const det=co||eps||tech?`<details class="sf-det" data-g="${esc(g.id)}"><summary>${eps?`Les ${n} épisodes et le détail`:"Détail"}</summary>${co?`<p class="pr">${esc(co)}</p>`:""}${eps}</details>`:"";
    const lai=q==="a"&&profil!=="enfants"&&g.l.some(y=>y.cle&&y.cat)?`<button type="button" class="sf-laisser" data-sf-laisser="${esc(g.id)}" aria-label="Vu, laisser comme ça : ${esc(g.titre)}">${n>1?`Laisser les ${n} comme ça`:"Laisser comme ça"}</button>`:"";
    const dit=q==="i"&&g.l.every(y=>y.laisse)?" · laissé comme ça":"";
    return `<li class="sf-p"><div class="c"><div class="t">${t}${g.nouveau?`<span class="sf-nv">nouveau</span>`:""}</div><div class="s">${esc(cat)}${memes?" : "+esc(min(ph0)):""}${dit}</div>${det||lai?`<div class="sf-bas">${det}${lai}</div>`:""}</div>${k?`<button type="button" data-a="fiche" data-k="${k}" aria-label="Fiche de ${esc(g.titre)}">Fiche</button>`:""}</li>`;
  }
  function listeSF(q){   /* q = "a" (à traiter) ou "i" (pour information) */
    const pb=(Array.isArray(SF.problemes)?SF.problemes:[]).filter(x=>x&&typeof x==="object"&&((x.niveau||"a-traiter")==="a-traiter")===(q==="a"));
    const cats=catsSF().filter(c=>(q==="a"?c.n:c.n_info)>0),f=cats.some(c=>c.cat===SFE[q])?SFE[q]:"tout";
    const puces=cats.length>1?`<div class="sf-puces" role="group" aria-label="Filtrer par sorte de signalement"><button type="button" class="puce" data-sf-q="${q}" data-sf-cat="tout" aria-pressed="${f==="tout"}">Tout<b>${cats.reduce((a,c)=>a+(q==="a"?c.n:c.n_info),0)}</b></button>${cats.map(c=>`<button type="button" class="puce" data-sf-q="${q}" data-sf-cat="${esc(c.cat)}" aria-pressed="${f===c.cat}">${esc(c.puce||c.txt)}<b>${q==="a"?c.n:c.n_info}</b></button>`).join("")}</div>`:"";
    const gs=groupesSF(f==="tout"?pb:pb.filter(x=>x.cat===f),q+"-"+f+"-"),nv=q==="a"?SFE.na:SFE.ni,vis=gs.slice(0,nv),reste=gs.length-vis.length;
    return (q==="i"?laissesSF():"")+puces+(vis.length?`<ul class="sf-l">${vis.map(g=>ligneSF(g,q)).join("")}</ul>`:`<p class="sf-rien">Rien dans la liste pour l'instant.</p>`)
      +(reste>0?`<button type="button" class="puce sf-plus" data-sf-plus="${q}">Afficher la suite (encore ${reste})</button>`:"");
  }
  /* 03 : « Vu, laisser comme ça » : la ligne passe tout de suite en « pour information » ; « Annuler » quelques secondes ; revue et « Remettre » dans le repli */
  function laissesSF(){
    const L=(SF.sf&&Array.isArray(SF.sf.laisses))?SF.sf.laisses:[];if(!L.length)return "";
    const vis=L.slice(0,SFE.nl);
    return `<div class="sf-laisses"><h4>Laissés comme ça (${L.length})</h4><ul class="sf-l">${vis.map((x,i)=>`<li class="sf-p"><div class="c"><div class="t">${esc(net(x.titre))}</div><div class="s">${esc(x.cat_txt||"")}${x.quand_txt?" · "+esc(x.quand_txt):""}</div></div>${profil!=="enfants"?`<button type="button" class="sf-laisser" data-sf-remettre="${i}" aria-label="Remettre à traiter : ${esc(net(x.titre))}">Remettre</button>`:""}</li>`).join("")}</ul>${L.length>vis.length?`<button type="button" class="puce sf-plus" data-sf-plus="l">Afficher la suite (encore ${L.length-vis.length})</button>`:""}</div>`;
  }
  async function postLaisser(items,oui){
    try{const r=await fetch("/w/integrite/laisser",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({items,laisser:oui})});
      const d=await r.json().catch(()=>({}));return Object.assign({ok:r.ok},d)}catch(e){return {ok:false,message:"La station ne répond pas. Réessaie dans un moment."}}
  }
  function bougerSF(p,versInfo){
    const S=SF.sf,s=versInfo?1:-1;
    const c=S&&Array.isArray(S.cats)?S.cats.find(c=>c.cat===p.cat):(SF.compteurs||[]).find(c=>c&&c.cat===p.cat);
    if(c){c.n=Math.max(0,(+c.n||0)-s);c.n_info=Math.max(0,(+c.n_info||0)+s)}
    for(const o of [S,SF])if(o){if(Number.isFinite(o.n_a_traiter))o.n_a_traiter=Math.max(0,o.n_a_traiter-s);if(Number.isFinite(o.n_information))o.n_information=Math.max(0,o.n_information+s)}
    if(versInfo){p.niveau_avant="a-traiter";p.gravite_avant=p.gravite;p.niveau="info";p.laisse=true}else{p.niveau="a-traiter";if(p.gravite_avant)p.gravite=p.gravite_avant;delete p.laisse}
  }
  function localSF(items,oui,titre){
    const ks=new Set(items.map(i=>i.cle+"|"+i.cat));
    for(const p of SF.problemes||[])if(p&&typeof p==="object"&&ks.has(p.cle+"|"+p.cat)&&(oui?(p.niveau||"a-traiter")==="a-traiter":p.laisse))bougerSF(p,oui);
    if(!SF.sf)SF.sf={};const L=Array.isArray(SF.sf.laisses)?SF.sf.laisses:(SF.sf.laisses=[]);
    if(oui){const c=catsSF();for(const i of items)if(!L.some(x=>x.cle===i.cle&&x.cat===i.cat))L.unshift({cle:i.cle,cat:i.cat,cat_txt:(c.find(x=>x.cat===i.cat)||{}).txt||"",titre:i.titre||titre||"",quand_txt:"aujourd'hui"})}
    else SF.sf.laisses=L.filter(x=>!ks.has(x.cle+"|"+x.cat));
    rendreSF();if(SFE.io&&$("#sf-i"))poserSF($("#sf-i"),listeSF("i"));
  }
  async function changerSF(items,oui,titre){
    const d=await postLaisser(items.map(i=>({cle:i.cle,cat:i.cat})),oui);
    if(!d.ok){msg(d.message||"Pas enregistré pour l'instant.","err");return}
    localSF(items,oui,titre);
    const dire=(oui?"Laissé comme ça : ":"Remis à traiter : ")+titre;
    const annuler=async()=>{const r=await postLaisser(items.map(i=>({cle:i.cle,cat:i.cat})),!oui);if(r.ok)localSF(items,!oui,titre);else msg(r.message||"Pas annulé.","err")};
    if(typeof window.annulable==="function")window.annulable(dire,annuler,7000);else msg(dire);
  }
  function aideSF(){
    const S=SF.sf||{},p=SF.progression||{},nT=Number.isFinite(SF.n_a_traiter)?SF.n_a_traiter:S.n_a_traiter,nS=Number.isFinite(SF.n_signalements)?SF.n_signalements:null;
    const tot=nS!=null&&Number.isFinite(nT)?`<p>${nS} signalements en tout : ${nT} à traiter, ${Math.max(0,nS-nT)} pour information.</p>`:"";
    const bloc=(t,l)=>l&&l.length?`<h4>${t}</h4>${l.map(x=>`<p>${esc(net(x))}</p>`).join("")}`:"";
    return bloc("Comment se fait le contrôle",S.comment||["Chaque nuit, la station relit un lot de fichiers et vérifie la langue du son et les sous-titres.",p.total?`${+p.controles} fichiers contrôlés sur ${+p.total}.`:""].filter(Boolean))
      +tot+bloc("Tes règles",S.regles||[])+bloc("Garde-fous",S.garde||["Rien n'est supprimé tout seul."]);
  }
  function rendreSF(){
    const C=$("#sf-corps");
    if(!SF||SF.absent){s2.hidden=true;return}s2.hidden=false;
    if(!SF.pret&&!SF.progression){poserSF(C,`<p class="vide">${esc(net(SF.message||"Pas encore de contrôle."))}</p>`);return}
    const S=SF.sf||{},p=SF.progression||{},pb=(Array.isArray(SF.problemes)?SF.problemes:[]).filter(x=>x&&typeof x==="object");
    const nT=Number.isFinite(S.n_a_traiter)?S.n_a_traiter:Number.isFinite(SF.n_a_traiter)?SF.n_a_traiter:pb.filter(x=>(x.niveau||"a-traiter")==="a-traiter").length;
    const nI=Number.isFinite(S.n_information)?S.n_information:Number.isFinite(SF.n_information)?SF.n_information:pb.filter(x=>x.niveau==="info").length;
    const res=nT?plS(nT,"fichier")+" à traiter":(p.controles?"Rien à traiter":"");if($("#sf-res").textContent!==res)$("#sf-res").textContent=res;
    const cs=Array.isArray(S.cats)&&S.cats.every(c=>c.surtout)?S.cats:null,top=cs?cs.filter(c=>c.n).sort((a,b)=>b.n-a.n):[];   /* 03 : recalculée après « Laisser » */
    const tete=cs?(nT?plS(nT,"fichier")+" à traiter"+(top[0]&&top[0].n*2>=nT?", surtout "+top[0].surtout:top.length?" : "+top.slice(0,2).map(c=>c.surtout).join(", "):"")+".":p.controles?"Rien à traiter.":"Premier contrôle la nuit prochaine.")
      :S.tete||(nT?plS(nT,"fichier")+" à traiter.":p.controles?"Aucun problème trouvé dans les fichiers contrôlés.":"Premier contrôle la nuit prochaine.");
    const rz=cs&&(nT||nI)?cs.filter(c=>!c.n).map(c=>c.rien):null;
    const rien=rz?(rz.length?"Rien à traiter pour "+(rz.length>1?rz.slice(0,-1).join(", ")+" et "+rz[rz.length-1]:rz[0])+".":""):S.rien;
    const nL=(Array.isArray(S.laisses)?S.laisses.length:0);
    const nIm=Number.isFinite(S.info_montres)?S.info_montres:pb.filter(x=>x.niveau==="info").length;
    SF_G.clear();
    poserSF(C,`<div class="sf-tete"><span>${esc(net(tete))}</span><button type="button" class="d-aide" aria-expanded="false" aria-controls="sf-aide" aria-label="Explication : comment se fait le contrôle">${ic("info")}</button></div>
      <div class="d-bulle" id="sf-aide" hidden>${aideSF()}</div>
      ${+p.pct<100&&+p.total?`<div class="sf-prog" role="progressbar" aria-valuenow="${+p.pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Progression du contrôle : ${+p.pct} %"><b style="width:${+p.pct}%"></b></div>`:""}
      ${nT?`<div id="sf-a"></div>`:""}
      ${rien?`<p class="sf-rien">${esc(net(rien))}</p>`:""}
      ${nI||nL?`<details class="sf-pli" id="sf-info"><summary>Pour information : ${plS(nI,"signalement")} sans gêne pour regarder${nL?`, dont ${nL} laissé${nL>1?"s":""} comme ça`:""}</summary><p class="sf-rien">Écarts admis par tes règles, ou vérifiés sans conséquence.${nIm<nI?` Liste limitée aux ${nIm} premiers.`:""}</p><div id="sf-i"></div></details>`:""}`);
    if(nT)poserSF($("#sf-a"),listeSF("a"));
    const di=$("#sf-info");if(di&&di.open!==!!SFE.io)di.open=!!SFE.io;
    if((nI||nL)&&SFE.io)poserSF($("#sf-i"),listeSF("i"));
  }
  s2.addEventListener("click",e=>{
    const a=e.target.closest(".d-aide");if(a&&s2.contains(a)){const b=$("#"+a.getAttribute("aria-controls"));if(b){b.hidden=!b.hidden;a.setAttribute("aria-expanded",String(!b.hidden))}return}
    const pc=e.target.closest("[data-sf-cat]");if(pc){const q=pc.dataset.sfQ;SFE[q]=pc.dataset.sfCat;SFE["n"+q]=5;poserSF($("#sf-"+q),listeSF(q));return}
    const pl=e.target.closest("[data-sf-plus]");if(pl){const q=pl.dataset.sfPlus;SFE["n"+q]+=10;const z=q==="l"?"i":q;poserSF($("#sf-"+z),listeSF(z));return}
    const la=e.target.closest("[data-sf-laisser]");if(la&&profil!=="enfants"){const g=SF_G.get(la.dataset.sfLaisser);if(!g)return;la.disabled=true;
      const it=[...new Map(g.l.filter(y=>y.cle&&y.cat).map(y=>[y.cle+"|"+y.cat,{cle:y.cle,cat:y.cat,titre:g.serie&&epSF(y)?g.titre+" · "+epSF(y):g.titre}])).values()];
      changerSF(it,true,g.titre+(g.l.length>1?" ("+g.l.length+" épisodes)":"")).finally(()=>{la.disabled=false});return}
    const rm=e.target.closest("[data-sf-remettre]");if(rm&&profil!=="enfants"){const x=((SF.sf||{}).laisses||[])[+rm.dataset.sfRemettre];if(!x)return;rm.disabled=true;
      changerSF([{cle:x.cle,cat:x.cat,titre:x.titre}],false,net(x.titre)).finally(()=>{rm.disabled=false})}
  });
  s2.addEventListener("toggle",e=>{   /* repliés : l'information et le détail technique ne sont écrits qu'à l'ouverture */
    const d=e.target;
    if(d.id==="sf-info"){SFE.io=d.open;if(d.open)poserSF($("#sf-i"),listeSF("i"));return}
    if(d.classList&&d.classList.contains("sf-det")&&d.open&&!d.querySelector(".sf-techt")){
      const g=SF_G.get(d.dataset.g);if(!g)return;
      const l=[...new Set(g.l.flatMap(y=>y.tech&&y.tech.length?y.tech:y.fichier?["Fichier : "+String(y.fichier).replace(/\s*\{(?:tmdb|imdb|tvdb)-[^}]*\}/g,"").replace(/\]\s*-\s*[\w.-]+(\.\w{2,4})$/,"]$1")]:[]))];
      if(l.length)d.insertAdjacentHTML("beforeend",`<p class="sf-techt-t">Détail technique</p>`+l.map(t=>`<p class="sf-techt">${esc(t)}</p>`).join(""));
    }
  },true);
  async function chargerW(){
    try{W=await j("/w/retro?profil="+profil+(PER?"&periode="+encodeURIComponent(PER):"")+(VUE_W==="foyer"?"&vue=foyer":""))}catch(e){$("#wr-corps").innerHTML=`<p class="vide">Rétrospective indisponible pour l'instant.</p>`;return}
    rendreW();
  }
  /* idée C (26/12) : « Ton mois » (GET /w/retro/mois, lecture seule) ; la section reste cachée sans données */
  const etList=l=>l.length>1?l.slice(0,-1).join(", ")+" et "+l[l.length-1]:l[0]||"";
  function rendreMois(M){
    const ok=M&&M.ok===true&&M.vide===false&&typeof M.mois==="string"&&(M.duree||(M.marquants||[]).length||(M.series_terminees||[]).length)&&profil!=="enfants",c=$("#tm-corps");
    if(!ok){if(!s0.hidden)s0.hidden=true;return}
    const A=(Array.isArray(M.marquants)?M.marquants:[]).filter(x=>x&&urlOk(x.poster)),T_=Array.isArray(M.series_terminees)?M.series_terminees:[],G=Array.isArray(M.genres)?M.genres:[];
    const n=+M.n_series_terminees||T_.length;
    const h=`${A.length?`<div class="tm-aff">${A.map(x=>`<button type="button" data-a="fiche" data-k="${esc(garder({type:x.type,tmdb:+x.tmdb,titre:x.titre,poster:x.poster,_m:"mois"}))}" aria-label="Fiche de ${esc(x.titre)}"><img src="${esc(x.poster)}" alt="" width="96" height="144" loading="lazy" decoding="async"></button>`).join("")}</div>`:""}
      ${M.duree?`<p class="tm-gros"><b>${esc(M.duree)}</b>devant la télé en ${esc(M.mois)}</p>`:""}
      ${n?`<p class="tm-l">${n>1?n+" séries terminées":"1 série terminée"}<span> : ${esc(etList(T_.slice(0,3)))}${n>3?"…":""}</span></p>`:""}
      ${G.length?`<p class="tm-l">Surtout<span> : ${esc(etList(G.map(g=>String(g).toLowerCase())))}</span></p>`:""}`;
    const t="Ton mois de "+M.mois,h2=s0.querySelector("h2");if(h2.textContent!==t)h2.textContent=t;
    if(c._tmH!==h){c._tmH=h;c.innerHTML=h}
    if(s0.hidden)s0.hidden=false;
  }
  async function chargerMois(){let M=null;try{M=await j("/w/retro/mois?profil="+profil)}catch(e){}rendreMois(M)}
  async function chargerSF(){
    try{SF=await j("/w/integrite?profil="+profil)}catch(e){$("#sf-corps").innerHTML=`<p class="vide">Rapport indisponible pour l'instant.</p>`;return}
    rendreSF();
  }
  $("#wr-per").addEventListener("change",e=>{PER=e.target.value;chargerW()});

  /* partage en image (canvas 1080 x 1350, couleurs fixes, aucune donnée envoyée ailleurs que par le partage choisi) */
  function lignes(ctx,txt,x,y,larg,h){const mots=String(txt).split(" ");let l="";for(const m of mots){const t=l?l+" "+m:m;if(ctx.measureText(t).width>larg&&l){ctx.fillText(l,x,y);y+=h;l=m}else l=t}if(l){ctx.fillText(l,x,y);y+=h}return y}
  /* vague4 (idée n° 6, réécrite) : export Letterboxd (CSV du profil courant : films vus et notes), envoyé par le menu de partage ou téléchargé */
  $("#wr-lb").addEventListener("click",async e=>{
    const b=e.currentTarget;if(profil==="enfants"||b.disabled)return;b.disabled=true;
    try{
      const r=await fetch("/w/retro/letterboxd?profil="+encodeURIComponent(profil),{credentials:"same-origin"});
      if(!r.ok)throw new Error("http "+r.status);
      const t=await r.text(),n=Math.max(0,t.trim().split("\n").length-1);
      if(!n){msg("Aucun film vu ou noté à exporter pour l'instant.");return}
      const qui=String(W&&W.qui||"profil").replace(/[^a-z0-9-]/gi,""),d=new Date(),nom=`letterboxd-${qui}-${d.getFullYear()}${String(d.getMonth()+1).padStart(2,"0")}${String(d.getDate()).padStart(2,"0")}.csv`;
      const blob=new Blob([t],{type:"text/csv"}),f=new File([blob],nom,{type:"text/csv"});
      try{if(navigator.canShare&&navigator.canShare({files:[f]})){await navigator.share({files:[f],title:"Export Letterboxd"});return}}catch(err){if(err&&err.name==="AbortError")return}
      const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=nom;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},2000);
      msg(`${n} film${n>1?"s":""} dans ${nom} : à importer sur letterboxd.com (Réglages, Import).`);
    }catch(err){msg("Export indisponible pour l'instant.","err")}
    finally{b.disabled=false}
  });
  $("#wr-part").addEventListener("click",async()=>{
    if(!W){msg("La rétrospective n'est pas encore chargée : réessaie dans un instant.","err");return}   /* 29/12 : plus d'appui muet */
    if(W.absent)return;
    const c=document.createElement("canvas");c.width=1080;c.height=1350;const x=c.getContext("2d");
    const g=x.createLinearGradient(0,0,1080,1350);g.addColorStop(0,"#5b2bd1");g.addColorStop(.55,"#c2185b");g.addColorStop(1,"#ff8f00");x.fillStyle=g;x.fillRect(0,0,1080,1350);
    x.fillStyle="#fff";x.font="600 44px system-ui,sans-serif";x.fillText(("Ma rétrospective · "+(W.type==="mois"?W.libelle:W.libelle.replace("l'année","année"))).toUpperCase(),70,120);
    x.font="800 190px system-ui,sans-serif";const vt=compte(vueTele()),mq=compte(marques());x.fillText(+W.heures>0?W.duree:vt?"À la télé":"Vus",62,330);
    x.font="500 46px system-ui,sans-serif";let y=lignes(x,[vt?vt+" à la télé, "+pl(+W.jours_actifs||1,"jour"):"",mq?mq+" marqués vus":""].filter(Boolean).join(" · ")||"Rien pour l'instant",70,410,940,58);
    const bloc=(titre,items)=>{if(!items.length)return;y+=40;x.font="700 38px system-ui,sans-serif";x.globalAlpha=.85;x.fillText(titre.toUpperCase(),70,y);x.globalAlpha=1;y+=58;x.font="600 46px system-ui,sans-serif";items.slice(0,3).forEach((t,i)=>{y=lignes(x,(i+1)+". "+t,70,y,940,56)})};
    bloc("Films",filmsTele().map(f=>f.titre));bloc("Séries",seriesTele().map(s=>s.titre+" ("+sousSerie(s)+")"));
    bloc("Genres",(W.genres||[]).map(g=>g.nom+" "+g.pct+" %"));
    if(W.soiree&&y<1180){y+=40;x.font="700 38px system-ui,sans-serif";x.globalAlpha=.85;x.fillText("PLUS LONGUE SOIRÉE",70,y);x.globalAlpha=1;y+=58;x.font="600 46px system-ui,sans-serif";y=lignes(x,W.soiree.duree+" · "+W.soiree.date_txt,70,y,940,56)}
    x.font="500 30px system-ui,sans-serif";x.globalAlpha=.8;x.fillText("Mes demandes · médiathèque de la maison",70,1300);x.globalAlpha=1;
    const blob=await new Promise(r=>c.toBlob(r,"image/png"));if(!blob){msg("Image impossible sur ce navigateur.");return}
    const f=new File([blob],"retrospective-"+W.periode+".png",{type:"image/png"});
    try{if(navigator.canShare&&navigator.canShare({files:[f]})){await navigator.share({files:[f],title:"Ma rétrospective"});return}}catch(err){if(err&&err.name==="AbortError")return}
    const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=f.name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},2000);msg("Image enregistrée : "+f.name);
  });

  /* accroche : chargerBilan est appelée par la page à l'ouverture de l'onglet Bilan */
  const origine=window.chargerBilan;
  window.chargerBilan=async function(){const r=origine.apply(this,arguments);if(profil!=="enfants"){chargerMois();chargerW();chargerVus();chargerSF()}else s3.hidden=true;return r};
  if(typeof vueCour!=="undefined"&&vueCour==="bilan"&&profil!=="enfants"){chargerMois();chargerW();chargerVus();chargerSF()}
})();
