/* apercu.js (28/12/2026, demande de jmorin : « retour haptique, vibration, fenêtre au-dessus quand tu restes appuyé sur une fiche ou un élément »)
   Appui long (450 ms) sur une affiche (rangées, accueil, Top, Médiathèque, résultats de recherche) : léger enfoncement, vibration, puis un APERÇU
   flottant au-dessus de la page floutée (un <dialog> modal : couche supérieure, focus piégé, Échap natif), comme le menu contextuel d'iOS.
   - contenu : affiche, titre, année, durée, état (chez toi / disponible / demandé / vu), progression ; lu dans la carte de la page (CARTES), puis
     complété par /w/fiche, /w/vus/etat et /w/garder-local/etat (lectures seules, une fois, à l'ouverture) ;
   - actions : celles de la page, jamais réécrites. Ouvrir la fiche, Ma liste, Demander, Me prévenir, Bande-annonce, Partager passent par le gestionnaire
     de clic de la page (data-a + data-k, page.html) ; Lire sur la TV = lireTV (tv.js, garde Enfants comprise) ; Marquer vu / non vu = vusMarquer (vus.js) ;
     Noter = noterTitre (notes.js) ; Proposer = ensembleGeste (ensemble.js) ; Garder = /w/garder-local (comme notes.js) ; Pas pour moi = gestes.js ;
   - profil Enfants : Ouvrir la fiche, Lire sur la TV, Bande-annonce seulement (comme la fiche réduite) ;
   - fermeture : toucher dehors, glisser vers le bas, Échap ; le focus revient à la tuile ;
   - haptique : navigator.vibrate n'existe pas dans Safari iOS ; sur iOS 18 et plus, un <input type="checkbox" switch> caché, basculé par son <label> dans le geste,
     fait vibrer le Taptic Engine. Réglage « Retour haptique : oui / non » dans Réglages (local, oui par défaut). Seulement à l'ouverture et à la validation ;
   - iOS : menu natif coupé (-webkit-touch-callout:none, user-select:none) sur les affiches seulement ; animations en transform / opacity ; prefers-reduced-motion ;
   - affiche.js garde l'ancien aperçu tant que ce fichier n'est pas arrivé (second paquet) : window.apercuLong le remplace ensuite.
   Rien n'est écrit dans la page au repos : tout se passe pendant le geste. Retour arrière : retirer la ligne <script data-plus-tard src="/apercu.js"> de page.html. */
"use strict";
(function(){
if(window.apercuLong)return;
const CLE="apercu-haptique",DELAI=450,BOUGE=10;
const TUILE=".tuile,.af-t,.ac-c,.md-t";
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icn=n=>`<svg class="ic" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return profil==="enfants"}catch(x){return false}};
const sans=o=>!!(window.sansTmdb&&window.sansTmdb(o));
const reduit=()=>matchMedia("(prefers-reduced-motion: reduce)").matches;
const urlBonne=u=>typeof u==="string"&&/^(\/|https?:\/\/)/.test(u);

/* ---------- haptique ---------- */
const hOui=()=>{try{return localStorage.getItem(CLE)!=="0"}catch(x){return true}};
const hPoser=oui=>{try{localStorage.setItem(CLE,oui?"1":"0")}catch(x){}};
let hl=null;
function hPreparer(){   /* pendant le geste : l'élément caché est créé une fois, jamais au repos */
  if(hl||navigator.vibrate||!hOui())return;
  const l=document.createElement("label");l.className="al-h";l.setAttribute("aria-hidden","true");
  const i=document.createElement("input");i.type="checkbox";i.setAttribute("switch","");i.tabIndex=-1;l.appendChild(i);
  document.body.appendChild(l);hl=l;
}
function haptique(force){
  if(!force&&!hOui())return false;
  try{
    if(navigator.vibrate){navigator.vibrate(10);return true}
    hPreparer();if(!hl)return false;
    const ds=document.querySelectorAll("dialog[open]"),h=ds[ds.length-1]||document.body;   /* sous une fenêtre modale, le reste est inerte : le label suit */
    if(hl.parentNode!==h)h.appendChild(hl);
    hl.click();return true;
  }catch(x){return false}
}

/* ---------- styles ---------- */
const st=document.createElement("style");
st.textContent=`
:is(.tuile .vis,.tuile .txt,.af-t,.ac-c,.md-t){-webkit-touch-callout:none;-webkit-user-select:none;user-select:none}
.al-presse{transform:scale(.965)!important;transition:transform .16s ease-out!important}
.al-h{position:fixed;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none;overflow:hidden}
dialog.al{border:0;padding:0;margin:0;max-width:none;max-height:none;width:100%;height:100%;background:transparent;color:var(--t1,#F2EEE6);overflow:hidden}
dialog.al::backdrop{background:rgba(0,0,0,.5);-webkit-backdrop-filter:blur(18px) saturate(1.3);backdrop-filter:blur(18px) saturate(1.3);animation:al-fond .2s ease both}
html[data-theme="clair"] dialog.al::backdrop{background:rgba(236,236,240,.55)}
.al-w{position:absolute;inset:0;overflow-y:auto;overscroll-behavior:contain;display:flex;justify-content:center;
  padding:calc(env(safe-area-inset-top,0px) + 16px) calc(env(safe-area-inset-right,0px) + 16px) calc(env(safe-area-inset-bottom,0px) + 16px) calc(env(safe-area-inset-left,0px) + 16px)}
.al-g{margin:auto;width:min(100%,408px);display:flex;flex-direction:column;gap:12px;will-change:transform}
.al-c{display:flex;flex-direction:column;border-radius:20px;overflow:hidden;background:var(--s1,#0E0E10);box-shadow:0 20px 60px rgba(0,0,0,.5);animation:al-ouvre .24s cubic-bezier(.2,.9,.3,1.08) both}
.al-poignee{display:flex;justify-content:center;align-items:center;min-height:44px;margin:-44px 0 0;position:relative;z-index:1;touch-action:none}
.al-poignee::before{content:"";width:40px;height:5px;border-radius:3px;background:rgba(255,255,255,.55)}
.al-ph{aspect-ratio:16/9;background:var(--s2,#1A1A1D);overflow:hidden}
.al-ph img{display:block;width:100%;height:100%;object-fit:cover}
.al-i{padding:16px;display:flex;flex-direction:column;gap:6px}
.al-i h2{margin:0;font-size:20px;font-weight:600;line-height:1.25;color:var(--t1)}
.al-m1{margin:0;font-size:14px;color:var(--t2,#B3ADA2)}
.al-ch{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 0;padding:0;list-style:none}
.al-ch li{font-size:12px;font-weight:600;padding:4px 10px;border-radius:999px;background:var(--s2,#1A1A1D);color:var(--t1);border:1px solid var(--s3,#26262A)}
.al-ch li.ok{background:var(--laiton,#D4A54A);color:var(--sur-laiton,#15100A);border-color:transparent}
.al-pr{height:4px;border-radius:2px;background:var(--s3,#26262A);overflow:hidden;margin-top:6px}
.al-pr i{display:block;height:100%;width:100%;background:var(--laiton,#D4A54A);transform-origin:left center;transform:scaleX(var(--p,0))}
.al-pt{margin:0;font-size:12px;color:var(--t2)}
.al-mn{display:flex;flex-direction:column;border-radius:16px;overflow:hidden;background:var(--s1,#0E0E10);box-shadow:0 12px 40px rgba(0,0,0,.4);animation:al-menu .26s cubic-bezier(.2,.9,.3,1) .04s both}
.al-mn button{display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;min-height:48px;padding:10px 16px;border:0;border-top:1px solid var(--s3,#26262A);border-radius:0;background:transparent;color:var(--t1);font-size:16px;text-align:left;cursor:pointer}
.al-mn button:first-child{border-top:0}
.al-mn button:active,.al-mn button:focus-visible{background:var(--s2,#1A1A1D)}
.al-mn button:focus-visible{outline:2px solid var(--laiton,#D4A54A);outline-offset:-2px}
.al-mn button svg{width:20px;height:20px;flex:none;color:var(--t2)}
.al-mn button[data-al="liste"][aria-pressed="true"] svg,.al-mn .pri svg{color:var(--laiton,#D4A54A)}
.al-mn button[disabled]{opacity:.5}
.al-mn .al-rang{display:flex;flex-direction:row;padding:0}
.al-mn .al-rang button{flex-direction:column;justify-content:center;border-top:0;border-left:1px solid var(--s3);font-size:14px;min-height:64px;text-align:center}
.al-mn .al-rang button:first-child{border-left:0}
@keyframes al-fond{from{opacity:0}to{opacity:1}}
@keyframes al-ouvre{from{opacity:0;transform:scale(.9)}to{opacity:1;transform:scale(1)}}
@keyframes al-menu{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:translateY(0)}}
@media (orientation:landscape) and (max-height:560px){
  .al-w{align-items:center}
  .al-g{width:min(100%,720px);flex-direction:row;align-items:stretch}
  .al-c,.al-mn{flex:1 1 0;min-width:0}
  .al-mn{overflow-y:auto}
  .al-poignee{display:none}
  .al-ph{aspect-ratio:21/9}
}
@media (prefers-reduced-motion:reduce){dialog.al::backdrop,.al-c,.al-mn{animation:none}.al-presse{transition:none!important}}
`;
document.head.appendChild(st);

/* ---------- l'aperçu ---------- */
let D=null,ETAT=null,DECLENCHEUR=null,OUVERT_A=0,VUE="actions",SANS_FOCUS=false,ARME=true;
/* 29/12 : aperçu ouvert au doigt = NON ARMÉ : le lever du doigt qui l'a ouvert produit un clic qui tomberait sur le bouton apparu dessous
   (Lire sur la TV, Marquer vu, Pas pour moi…). Il s'arme au premier nouveau toucher ; d'ici là, tout clic du toucher (detail > 0) est avalé
   en CAPTURE sur window, avant tout gestionnaire (page.html, gestes.js) ; clavier et VoiceOver (detail 0) passent. */
window.addEventListener("pointerdown",()=>{if(D&&D.open&&!ARME)ARME=true},true);
window.addEventListener("click",e=>{if(D&&D.open&&!ARME&&e.detail>0){e.preventDefault();e.stopImmediatePropagation()}},true);
const ouvert=()=>!!(D&&D.open);
function dureeTxt(m){m=+m;if(!m)return"";return m<60?m+" min":Math.floor(m/60)+" h "+String(m%60).padStart(2,"0")}
function chezToi(o,E){return ["bib","disponible","partiel"].includes(o.code)||!!(E.vus&&E.vus.connu)}
function chips(o,E){
  const L=[],f=E.fiche||{},code=f.code||o.code;
  if(["bib","disponible","partiel"].includes(code)||(E.vus&&E.vus.connu))L.push(["Chez toi",1]);
  else if(code==="dispo"||code==="verif")L.push(["Disponible",0]);
  else if(code==="encours"||o.badge)L.push([o.badge||"Demandé",0]);
  else if(code==="bientot")L.push(["Bientôt",0]);
  else if(code==="cinema")L.push(["Au cinéma",0]);
  const v=E.vus;
  if(v&&v.film&&v.film.etat==="vu")L.push(["Vu",1]);
  else if(v&&v.film&&v.film.etat==="encours")L.push(["En cours "+(+v.film.pct||0)+" %",0]);
  else if(v&&v.serie&&v.serie.total&&v.serie.vus>=v.serie.total)L.push(["Vue",1]);
  return L;
}
function progression(o,E){   /* [fraction 0..1, texte] ou null */
  const v=E.vus;
  if(v&&v.film&&v.film.etat==="encours")return [Math.max(.02,Math.min(1,(+v.film.pct||0)/100)),"Reste "+(+v.film.reste_min||0)+" min"];
  if(v&&v.serie&&v.serie.total)return [v.serie.vus/v.serie.total,v.serie.vus+" épisode"+(v.serie.vus>1?"s":"")+" vu"+(v.serie.vus>1?"s":"")+" sur "+v.serie.total];
  if(+o.pct>0)return [Math.min(1,o.pct/100),(+o.pct)+" %"];
  return null;
}
function carte(o,E){
  const f=E.fiche||{},img=[o.fanart,f.fanart,o.poster,f.poster].find(urlBonne);
  const duree=dureeTxt(o.duree||f.duree);
  const meta=[o.type==="tv"?"Série":"Film",o.annee||f.annee||"",duree&&(o.type==="tv"?duree+" / épisode":duree)].filter(Boolean).join(" · ");
  const pr=progression(o,E),ch=chips(o,E);
  return `<div class="al-ph">${img?`<img src="${e_(img)}" alt="">`:""}</div><div class="al-i"><h2 id="al-t">${e_(o.titre||"")}</h2><p class="al-m1">${e_(meta)}</p>`+
    (ch.length?`<ul class="al-ch" aria-label="État">${ch.map(c=>`<li${c[1]?' class="ok"':""}>${e_(c[0])}</li>`).join("")}</ul>`:"")+
    (pr?`<div class="al-pr" aria-hidden="true"><i style="--p:${pr[0].toFixed(3)}"></i></div><p class="al-pt">${e_(pr[1])}</p>`:"")+`</div>`;
}
function actions(o,E){   /* [id, icône, libellé, attributs, classe] */
  const A=[],f=E.fiche||{},k=DECLENCHEUR&&DECLENCHEUR.k,code=f.code||o.code,v=E.vus,enfants=enf(),pt=sans(o);
  const bouton=(id,i,l,at,c)=>A.push([id,i,l,at||"",c||""]);
  bouton("fiche","info","Ouvrir la fiche",`data-a="fiche" data-k="${e_(k)}"`,"pri");
  const dans=window.enListe&&window.enListe(o)||f.dans_liste||o.dans_liste;
  if(chezToi(o,E)){
    if(o.type==="movie")bouton("lire","monitor-play",v&&v.film&&v.film.etat==="encours"?"Reprendre sur la TV":"Lire sur la TV");
    else if(v&&v.serie&&v.serie.prochain){const p=v.serie.prochain;bouton("lire","monitor-play",(p.entame?"Reprendre":"Lire")+" S"+p.s+"E"+p.e+" sur la TV")}
  }
  if(enfants)return finir(A,o,k);
  if(!pt)bouton("liste",dans?"check":"bookmark",dans?"Dans ma liste":"Ma liste",`data-a="${dans?"liste_retirer":"liste_ajouter"}" data-k="${e_(k)}" aria-pressed="${!!dans}"`);
  if(v&&v.connu&&!pt&&window.vusMarquer){
    if(o.type==="movie")bouton("vu","circle-check",v.film&&v.film.etat==="vu"?"Marquer non vu":"Marquer vu");
    else bouton("vu-tv","circle-check","Vu : choisir…");
  }
  if(!pt&&window.noterTitre)bouton("noter","star","Noter");
  if(!pt)bouton("ba","clapperboard","Bande-annonce",`data-a="ba" data-k="${e_(k)}"`);
  if(window.ensembleGeste&&window.ensembleNom&&window.ensembleNom()&&!pt)bouton("ensemble","users","Proposer à "+window.ensembleNom());
  if(E.garder&&E.garder.eligible===true&&o.type==="movie")bouton("garder","hard-drive","Garder sur le disque");
  if(code==="dispo"||code==="verif")bouton("demander","download","Demander",`data-a="demander" data-k="${e_(k)}"`);
  else if(["bientot","cinema","indispo"].includes(code))bouton("prevenir","hourglass","Me prévenir",`data-a="prevenir" data-k="${e_(k)}"`);
  bouton("partager","share","Partager",`data-a="partager" data-k="${e_(k)}"`);
  if(!pt&&typeof window.goutsOuvrir==="function")bouton("pas","circle-x","Pas pour moi",`data-ge-ouvrir="${e_(k)}"`);
  return finir(A,o,k);
}
function finir(A,o,k){
  if(enf()){const ok=["fiche","lire","ba"];if(!A.some(a=>a[0]==="ba")&&o.tmdb&&!sans(o))A.splice(A.length,0,["ba","clapperboard","Bande-annonce",`data-a="ba" data-k="${e_(k)}"`,""]);return A.filter(a=>ok.includes(a[0]))}
  return A;
}
function menu(o,E){
  if(VUE==="notes"){
    const N=[["aime_pas","thumbs-down","Je n'aime pas"],["aime","thumbs-up","J'aime"],["adore","heart","J'adore"]];
    return `<div class="al-rang" role="group" aria-label="Ta note">${N.map(n=>`<button type="button" data-al="note" data-n="${n[0]}">${icn(n[1])}<span>${e_(n[2])}</span></button>`).join("")}</div>`+
      `<button type="button" data-al="retour">${e_("Retour")}${icn("chevron-left")}</button>`;
  }
  return actions(o,E).map(a=>`<button type="button" data-al="${a[0]}" ${a[3]}${a[4]?` class="${a[4]}"`:""}><span>${e_(a[2])}</span>${icn(a[1])}</button>`).join("");
}
function rendre(){
  if(!ouvert())return;
  const o=ETAT.o,c=D.querySelector(".al-c"),m=D.querySelector(".al-mn");
  const foc=document.activeElement&&D.contains(document.activeElement)?document.activeElement.dataset.al:"";
  const h1=carte(o,ETAT),h2=menu(o,ETAT);
  if(c.dataset.h!==h1){c.dataset.h=h1;const p=c.querySelector(".al-poignee");c.innerHTML=h1;if(p)c.prepend(p)}
  if(m.dataset.h!==h2){m.dataset.h=h2;m.innerHTML=h2;
    if(foc){const b=m.querySelector(`[data-al="${foc}"]`);if(b)b.focus({preventScroll:true})}}
}
async function lire(url){try{const r=await fetch(url,{credentials:"same-origin",cache:"no-store"});return r.ok?await r.json():null}catch(x){return null}}
function chargerEtat(o,E){
  const q=`type=${encodeURIComponent(o.type)}&tmdb=${encodeURIComponent(o.tmdb)}&profil=${encodeURIComponent(typeof profil==="string"?profil:"parent")}`;
  if(!o.tmdb||sans(o))return;
  const tour=(cle,p)=>p.then(d=>{if(d&&d.ok!==false&&ETAT===E){E[cle]=d;rendre()}});
  tour("fiche",lire("/w/fiche?"+q));
  tour("vus",lire("/w/vus/etat?"+q));
  if(!enf()&&o.type==="movie"&&["bib","disponible","partiel"].includes(o.code))tour("garder",lire(`/w/garder-local/etat?type=movie&tmdb=${encodeURIComponent(o.tmdb)}`));
}
function fermer(sansFocus){SANS_FOCUS=!!sansFocus;if(D&&D.open)D.close()}
function ouvrir(o,decl){
  if(ouvert())return false;
  const E=ETAT={o,fiche:null,vus:null,garder:null};VUE="actions";SANS_FOCUS=false;
  const d=D=document.createElement("dialog");d.className="al";d.id="al-ap";d.setAttribute("role","dialog");d.setAttribute("aria-modal","true");d.setAttribute("aria-labelledby","al-t");
  d.innerHTML=`<div class="al-w"><div class="al-g"><div class="al-c"><div class="al-poignee" aria-hidden="true"></div></div><div class="al-mn" role="group" aria-label="Actions"></div></div></div>`;
  DECLENCHEUR=decl;document.body.appendChild(d);rendre0(o,E);
  try{d.showModal()}catch(x){d.remove();D=null;return false}
  OUVERT_A=Date.now();ARME=true;haptique();   /* armé par défaut (clavier, autre chemin) ; l'appui long le désarme juste après */
  d.addEventListener("close",()=>{const t=DECLENCHEUR&&DECLENCHEUR.el,f=DECLENCHEUR&&DECLENCHEUR.bouton;d.remove();if(D===d)D=null;ETAT=null;
    if(t){t.classList.remove("al-presse");if(!SANS_FOCUS&&f&&f.isConnected)try{f.focus({preventScroll:true})}catch(x){}}DECLENCHEUR=null},{once:true});
  chargerEtat(o,E);return true;
}
function rendre0(o,E){const c=D.querySelector(".al-c"),m=D.querySelector(".al-mn");const p=c.querySelector(".al-poignee");const h1=carte(o,E),h2=menu(o,E);c.dataset.h=h1;c.innerHTML=h1;c.prepend(p);m.dataset.h=h2;m.innerHTML=h2}

/* ---------- actions ---------- */
function ouvrirApresFiche(){   /* comme le clic droit (design.js) : la fiche s'ouvre, puis le menu « vu / notes » de vus.js */
  let n=0;const att=setInterval(()=>{n++;
    if(n>40||!document.querySelector("#fiche[open]")){clearInterval(att);return}
    if(window.vusMenuTitre&&document.querySelector("#fiche[open] #vu-ligne")){clearInterval(att);window.vusMenuTitre()}},150);
}
async function agir(id,o,E){
  const base={type:o.type,tmdb:+o.tmdb,titre:o.titre||"",annee:o.annee||""},v=E.vus||{};
  if(id==="lire"){
    if(o.type==="movie")return window.lireTV(base);
    const p=v.serie&&v.serie.prochain;return window.lireTV(base,p?+p.s:1,p?+p.e:1);
  }
  if(id==="vu"){const vu=v.film&&v.film.etat==="vu";return window.vusMarquer(base,"film",vu?"nonvu":"vu",null,null,vu?"Marqué non vu":"Marqué vu")}
  if(id==="vu-tv"){if(window.ouvrirFiche)window.ouvrirFiche(o);ouvrirApresFiche();return}
  if(id==="ensemble")return window.ensembleGeste("proposer",{type:o.type,tmdb:+o.tmdb});
  if(id==="garder"){
    const cf=window.confirmerFeuille?await window.confirmerFeuille("Garder sur le disque","Garder « "+(o.titre||"")+" » sur le disque ? Copie à l'identique, rien n'est supprimé.","Garder"):true;
    if(!cf)return;
    const vi=window.vusInterne;if(!vi||!vi.post)return;
    const r=await vi.post("/w/garder-local",{type:"movie",tmdb:+o.tmdb,action:"garder",profil:"parent",origine:"8480"});
    if(typeof msg==="function")msg(r.message||r.erreur||"Demandé.",r.ok===false?"err":"ok");
  }
}
const SANS_RETOUR=["fiche","lire","vu-tv","ba","demander","pas"];   /* ouvrent une autre fenêtre : le focus ne revient pas à la tuile */
document.addEventListener("click",e=>{
  if(!ouvert()||!D.contains(e.target))return;
  const o=ETAT.o,E=ETAT;
  if(e.target===D||e.target.classList.contains("al-w")||e.target.classList.contains("al-g")){if(Date.now()-OUVERT_A>350)fermer();return}
  const b=e.target.closest("button[data-al]");if(!b)return;
  const id=b.dataset.al;
  if(id==="noter"){VUE="notes";rendre();const x=D.querySelector('[data-al="note"]');if(x)x.focus();return}
  if(id==="retour"){VUE="actions";rendre();const x=D.querySelector('[data-al="noter"]');if(x)x.focus();return}
  haptique();
  if(id==="note"){const n=b.dataset.n;fermer();Promise.resolve(window.noterTitre(o,n)).catch(()=>{});return}
  const page=b.hasAttribute("data-a")||b.hasAttribute("data-ge-ouvrir");   /* traité par le gestionnaire de clic de la page (ou gestes.js) */
  setTimeout(()=>{fermer(SANS_RETOUR.includes(id));if(!page)Promise.resolve(agir(id,o,E)).catch(()=>{})},0);
},false);
document.addEventListener("keydown",e=>{
  if(!ouvert()||(e.key!=="ArrowDown"&&e.key!=="ArrowUp"))return;
  const L=[...D.querySelectorAll(".al-mn button:not([disabled])")];if(!L.length)return;
  let i=L.indexOf(document.activeElement);i=e.key==="ArrowDown"?(i+1)%L.length:(i<=0?L.length-1:i-1);L[i].focus();e.preventDefault();
});

/* ---------- glisser vers le bas pour fermer ---------- */
{let y0=null,dy=0,t0=0,pid=null,g=null;
  document.addEventListener("pointerdown",e=>{
    if(!ouvert()||!e.target.closest(".al-c,.al-poignee"))return;
    g=D.querySelector(".al-g");y0=e.clientY;dy=0;t0=e.timeStamp;pid=e.pointerId;g.style.transition="none";
  },{passive:true});
  document.addEventListener("pointermove",e=>{
    if(y0===null||e.pointerId!==pid||!g)return;
    dy=Math.max(0,e.clientY-y0);g.style.transform=`translateY(${dy}px)`;g.style.opacity=String(Math.max(.3,1-dy/400));
  },{passive:true});
  const fin=e=>{
    if(y0===null||!g)return;const gg=g,vite=dy/Math.max(1,e.timeStamp-t0)>.6;y0=null;g=null;
    if(dy>90||(dy>30&&vite)){fermer();return}
    gg.style.transition=reduit()?"none":"transform .2s ease-out,opacity .2s ease-out";gg.style.transform="";gg.style.opacity="";
  };
  document.addEventListener("pointerup",fin,{passive:true});document.addEventListener("pointercancel",fin,{passive:true});
}

/* ---------- l'appui long ---------- */
{let T=null,TP=null,x0=0,y0=0,cible=null,avale=false,POS=null;
  /* 29/12 : positions de défilement notées au toucher (page et conteneurs de la tuile) : un « scroll » n'annule l'appui que s'il a vraiment
     déplacé quelque chose de plus de BOUGE (l'enfoncement .al-presse refait l'aimantation des rangées : 2 « scroll » sans mouvement) */
  const noter=el=>{const m=new Map();for(let x=el;x&&x!==document.body;x=x.parentElement)m.set(x,[x.scrollLeft,x.scrollTop]);m.set(document,[scrollX,scrollY]);return m};
  const bouge=t=>{if(!POS)return true;const p=POS.get(t===document.documentElement?document:t);if(!p)return false;
    const a=t===document||t===document.documentElement?[scrollX,scrollY]:[t.scrollLeft,t.scrollTop];return Math.abs(a[0]-p[0])>BOUGE||Math.abs(a[1]-p[1])>BOUGE};
  const nettoyer=()=>{clearTimeout(T);clearTimeout(TP);T=TP=null;if(cible&&!ouvert())cible.el.classList.remove("al-presse")};
  const trouver=e=>{
    const t=e.target.closest&&e.target.closest(TUILE);if(!t||t.closest("#l-reprendre,#al-ap"))return null;
    const bt=t.matches("[data-k]")?t:t.querySelector('[data-a="fiche"][data-k]');if(!bt)return null;
    return {el:t,bouton:bt,k:bt.dataset.k};
  };
  document.addEventListener("pointerdown",e=>{
    avale=false;if(ouvert()||(e.pointerType==="mouse"&&e.button>0))return;
    const c=trouver(e);if(!c)return;
    nettoyer();cible=c;x0=e.clientX;y0=e.clientY;POS=noter(c.el);
    if(e.pointerType!=="mouse")hPreparer();
    TP=setTimeout(()=>{c.el.classList.add("al-presse")},110);
    T=setTimeout(()=>{T=null;const o=typeof CARTES!=="undefined"&&CARTES.get?CARTES.get(c.k):null;
      if(!o){nettoyer();return}
      avale=true;setTimeout(()=>{avale=false},900);
      if(!ouvrir(o,{el:c.el,bouton:c.bouton,k:c.k}))nettoyer();else ARME=false},DELAI);
  },{passive:true});
  document.addEventListener("pointermove",e=>{if(T&&Math.hypot(e.clientX-x0,e.clientY-y0)>BOUGE)nettoyer()},{passive:true});
  ["pointerup","pointercancel"].forEach(t=>document.addEventListener(t,()=>{if(T)nettoyer()},{passive:true}));
  document.addEventListener("scroll",e=>{if(T&&bouge(e.target))nettoyer()},{passive:true,capture:true});
  document.addEventListener("click",e=>{if(avale&&!(D&&D.contains(e.target))){avale=false;e.preventDefault();e.stopPropagation()}},true);   /* le toucher qui a ouvert l'aperçu n'ouvre pas la fiche */
  document.addEventListener("contextmenu",e=>{if(trouver(e))e.preventDefault()});
}

/* ---------- Réglages : « Retour haptique » ---------- */
function reglages(f){
  const c=f.querySelector(".d-feuille-c")||f;if(c.querySelector(".al-reg"))return;
  const m=document.createElement("div");m.className="al-reg";
  const ap=c.querySelector(".d-seg[aria-label='Apparence']"),g=ap&&ap.previousElementSibling&&ap.previousElementSibling.matches("h3")?ap.previousElementSibling:null;
  const oui=hOui();
  m.innerHTML=`<h3 class="d-groupe">Retour haptique</h3><div class="d-seg" role="radiogroup" aria-label="Retour haptique">${[[1,"Oui","check"],[0,"Non","x"]].map(([v,l,i])=>`<button type="button" role="radio" data-al-h="${v}" aria-checked="${!!v===oui}">${icn(i)}${l}</button>`).join("")}</div>`+
    `<p class="d-note">Une vibration légère à l'ouverture de l'aperçu (appui long sur une affiche) et à chaque action choisie. Sur iPhone, iOS 18 ou plus.</p>`;
  if(g)c.insertBefore(m,g);else c.prepend(m);
  m.addEventListener("click",ev=>{const b=ev.target.closest("[data-al-h]");if(!b)return;const v=b.dataset.alH==="1";hPoser(v);
    m.querySelectorAll("[data-al-h]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));if(v)haptique(true)});
}
new MutationObserver(()=>{const f=document.querySelector("dialog#d-reglages[open]");if(f)reglages(f)}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});

window.apercuLong={ouvrir,fermer,haptique,reglage:{lire:hOui,poser:hPoser}};
})();
