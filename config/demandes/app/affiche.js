/* affiche.js (pwa-suite-20261224) : affichage plus « cinéma », sans rien retirer :
   - « À la une » vivante : la bande-annonce LOCALE du titre (fichier posé à côté du film, /w/recap/ba/<tmdb>.mp4) démarre, muette, ~2 s après
     l'affichage, derrière le titre ; jamais avec « réduire les animations », ni sur données mobiles détectées, ni onglet caché ; arrêt hors écran ;
   - logo du titre (clearlogo.png déjà présent dans la bibliothèque) à la place du texte, dans « À la une » et en tête de fiche ;
   Index des médias locaux : GET /w/medias/index (recap.py), une fois par ouverture. Aucune ressource externe. */
(()=>{"use strict";
const $=s=>document.querySelector(s);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const DOUX=matchMedia("(prefers-reduced-motion: reduce)");
const maison=()=>location.port==="8480";   /* jamais via 8484 / Tailscale (navigator.connection absent de Safari) */
const sobre=()=>{const c=navigator.connection||{};return DOUX.matches||!maison()||c.saveData===true||c.type==="cellular"||/(^|-)2g$/.test(c.effectiveType||"")};
let IDX=null;
const enfantsP=()=>document.body.classList.contains("enfants")||(typeof profil!=="undefined"&&profil==="enfants");
let IDXV=null;   /* ba-grand 27/12 : l'index une fois lu, lisible sans attente (le plein écran doit partir dans le geste même) */
const index=()=>IDX||(IDX=fetch("/w/medias/index"+(enfantsP()?"?profil=enfants":""),{credentials:"same-origin"}).then(r=>r.ok?r.json():{ba:[],logos:[]}).then(d=>(IDXV={ba:new Set(d.ba||[]),logos:new Set(d.logos||[]),noms:d.noms||{}})).catch(()=>({ba:new Set(),logos:new Set(),noms:{}})));   /* ba-grand : profil Enfants dit aussi dans l'adresse (filtre commun) */
/* revue design 24/12 : le logo est presque toujours au titre original ; on ne l'affiche que s'il dit la même chose que le titre de la page */
const plat=x=>(x||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/&/g,"and").replace(/[^a-z0-9]+/g,"");
const memeNom=(I,cle,titre)=>{const n=I.noms[cle];return !!n&&plat(n)===plat(titre)};
const css=document.createElement("style");css.textContent=`
#d-une .af-video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity 1.2s ease;pointer-events:none}
#d-une .af-video.af-on{opacity:1}
#d-une .d-une-img::after{z-index:1}
.af-logo{display:block;max-width:min(78%,420px);max-height:96px;width:auto;height:auto;object-fit:contain;object-position:left bottom;margin:4px 0 8px;filter:drop-shadow(0 2px 10px rgba(0,0,0,.6))}
html[data-theme="clair"] .af-logo{filter:drop-shadow(0 0 1px rgba(0,0,0,.95)) drop-shadow(0 1px 3px rgba(0,0,0,.8)) drop-shadow(0 2px 12px rgba(0,0,0,.6))}
/* revue design 24/12, bloquants 1 à 4 : contrastes dans les deux thèmes */
html #d-une .d-une-img::after{height:55%!important;background:linear-gradient(to bottom,rgba(0,0,0,0),rgba(0,0,0,.85))!important}
html #d-une .d-une-sur{color:#F2EEE6!important;font-size:12px;font-weight:600}
html #d-une h2{color:#F2EEE6!important}
html #d-une .d-une-m{color:rgba(242,238,230,.82)!important}
html #f-corps .fiche-haut .lire,html .fiche-haut .lire{color:#F2EEE6!important;background:rgba(0,0,0,.55)!important}
html #f-corps .fiche-haut .lire .ic{color:#F2EEE6!important}
html .bd.indispo{background:rgba(0,0,0,.6)!important;color:#F2EEE6!important}
html .pf-bts .pf-ok-bt{background:#D4A54A!important;color:#15100A!important}
html .pf-bts .pf-suppr{color:#FF8A80!important}
html[data-theme="clair"] .pf-bts .pf-suppr{color:#B3261E!important}
.f-echec{min-height:60vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:72px 24px 32px;text-align:center}
.f-echec .ic{width:40px;height:40px;color:var(--t2)}
.f-echec p{max-width:34ch;font-size:16px;line-height:1.45;margin:0;color:var(--t1)}
.f-echec-bts{display:flex;gap:12px;flex-wrap:wrap;justify-content:center}
.f-echec-bts button{min-height:44px;padding:0 20px;border-radius:12px;font-weight:600;font-size:16px}
.f-echec-bts .prim{background:#D4A54A;color:#15100A}
/* revue design 24/12 : en-tête collant opaque (12) ; plus de violet hors palette (16, 17) */
html body header{background:var(--s0)!important}
html{--violet:var(--t2)!important;--b-violet:var(--s3)!important}
#d-une .d-une-attente{background:var(--s1);animation:sq 1.4s ease infinite}
#d-une .d-une-img img{animation:af-fondu .45s ease both}
@keyframes af-fondu{from{opacity:0}to{opacity:1}}
.d-une-pts{display:flex;gap:0;margin:4px 0 0 -14px}
.d-une-pt{width:44px;height:44px;min-width:44px;padding:0;border:0;background:transparent;display:grid;place-items:center;cursor:pointer}
.d-une-pt::after{content:"";width:8px;height:8px;border-radius:50%;background:rgba(242,238,230,.45);transition:transform .2s ease,background .2s ease}
.d-une-pt.on::after{background:#F2EEE6;transform:scale(1.25)}
@media (prefers-reduced-motion: reduce){#d-une .d-une-img img{animation:none}}
/* revue design (14) : rangées à titres nus : pas de compteur ni de (i) dans le titre, pas de légende A/H, légende = titre seul, un seul repère */
#vue-accueil section>h2>.n,#vue-accueil section>h2>.d-aide,#vue-accueil .legende-pv{display:none!important}
#vue-accueil .tuile .txt>.m,#vue-accueil .tuile .pv,#vue-accueil .tuile .t>.m{display:none!important}
#vue-accueil .tuile .haut-g .bd:nth-child(n+2){display:none!important}
/* (15) barre du haut sur PC : 5 entrées (Accueil, Pour toi, Ma liste, Calendrier, Plus) ; le reste dans « Plus », sans doublon */
@media(min-width:900px){
 nav.vues a[data-v="gardes"],nav.vues a[data-v="bilan"],nav.vues a[data-v="collections"],nav.vues a[data-v="chercher"]{display:none!important}
 /* remise-en-etat-20261226 : « Pour toi » reste dans Plus : l'onglet du haut n'existe plus depuis la barre à cinq entrées (rail de gauche, 25/12) */
 body.enfants nav.vues .onglet-plus{display:flex!important}
}
/* (19) Enfants : « Plus » (apparence, changer de profil) au lieu de « Chercher » qui doublait la loupe ; pas de « Sagas à compléter » */
body.enfants nav.vues .onglet-plus{display:flex!important}
body.enfants nav.vues a[data-v="chercher"]{display:none!important}
body.enfants #s-sagas,body.enfants #vue-accueil .bd.lang{display:none!important}
/* (21) PC : rangées pleine largeur, recherche centrée à 640 px, « Qui regarde ? » plus grand */
@media(min-width:1200px){
 #vue-pour-toi .grille,#vue-pour-toi .d-grille{grid-template-columns:repeat(auto-fill,minmax(180px,1fr))!important}
 .d-cherche #q,.d-cherche .d-rech,body.d-cherche header input[type="search"]{max-width:640px;margin-inline:auto}
 #qui-regarde .pf-av{width:clamp(88px,11vw,160px)!important;height:clamp(88px,11vw,160px)!important;font-size:clamp(36px,4.4vw,64px)!important}
 #qui-regarde .pf-nom{font-size:20px!important}
 #qui-regarde .pf-grille{max-width:none!important}
}
#qui-regarde:focus{outline:none}
.af-top{display:flex;gap:4px;overflow-x:auto;scroll-snap-type:x proximity;padding:4px 0 8px;scrollbar-width:none}
.af-top::-webkit-scrollbar{display:none}
.af-t{flex:none;display:flex;align-items:flex-end;background:none;border:0;padding:0;cursor:pointer;scroll-snap-align:start;color:inherit}
.af-n{font-size:96px;font-weight:600;line-height:.8;letter-spacing:-.06em;color:transparent;-webkit-text-stroke:2px var(--t2,#B3ADA2);margin-right:-14px;position:relative;z-index:0}
.af-t img{position:relative;z-index:1;width:104px;aspect-ratio:2/3;object-fit:cover;border-radius:6px;background:var(--s1)}
@media(min-width:900px){.af-n{font-size:140px;margin-right:-20px}.af-t img{width:150px}}
/* revue design (6, 8) : fiche dans l'ordre titre, une ligne, bouton doré, actions, résumé ; l'inventaire (version, « Dans ta médiathèque »,
   « Gardé ») passe sous le reste. Téléphone et tablette ; le PC garde ses deux colonnes. */
@media(max-width:899px){
 #f-corps{display:flex;flex-direction:column}
 #f-corps>*{order:20}
 #f-corps>.fiche-haut{order:0}
 #f-corps>.fiche-in:not(.f-provisoire),#f-corps>.fiche-in:not(.f-provisoire)>div{display:contents!important}
 #f-corps>.fiche-in:not(.f-provisoire)>div>*{margin-left:16px!important;margin-right:16px!important}
 #f-corps #f-titre{order:1;margin-top:4px}
 #f-corps #vu-ligne{width:auto!important;max-width:calc(100% - 32px)}
 #f-corps .fiche-in .tagline+.meta,#f-corps .fiche-in #f-titre+.meta{order:2}
 #f-corps>#d-principal{order:3}
 #f-corps>.fiche-act{order:4}
 #f-corps #vu-ligne{order:5}
 #f-corps .fiche-in .tagline{order:6;margin-top:8px}
 #f-corps>.fiche-txt{order:7;display:flex;flex-direction:column}
 #f-corps>.fiche-txt>.f-resume{order:-3}
 #f-corps>.fiche-txt>.d-plus-txt{order:-2}
 #f-corps .fiche-in .meta+.meta,#f-corps #nt-statut{order:30}
 #f-corps .fiche-in .d-version,#f-corps .fiche-in .badges:has(.bd.bib){display:none!important}
}
/* (10) tablette : une seule colonne de 720 px centrée */
@media(min-width:700px) and (max-width:899px){
 #f-corps>:not(.fiche-haut),#f-corps>.fiche-in>div>*{width:min(720px,calc(100% - 32px));align-self:center;box-sizing:border-box}
 #f-corps>.fiche-in:not(.f-provisoire)>div>*{margin-left:0!important;margin-right:0!important}
}
/* (7) fiche « à venir » : pas de vu / note ni « Sur ce téléphone » pour un titre pas encore sorti ; la pastille de date est en double */
#f-corps:has(.fiche-in .bd.bientot) #vu-ligne,#f-corps:has(.fiche-in .bd.bientot) #tel-film,#f-corps:has(.fiche-in .bd.bientot) #nt-bloc,
#f-corps .fiche-in .badges .bd.bientot{display:none!important}
#f-corps .f-provisoire h3{font-size:28px;font-weight:600;margin:-8px 0 4px}
#f-corps .f-charge{color:var(--t2)}
.tuile img,.af-t img{-webkit-touch-callout:none;-webkit-user-select:none;user-select:none}
#af-apercu{position:fixed;inset:0;z-index:2147481000;display:grid;place-items:center;padding:24px;background:rgba(0,0,0,.6);animation:af-fondu .15s ease both}
.af-ap-c{width:min(420px,100%);border-radius:20px;overflow:hidden;background:var(--s1,#111);color:var(--t1,#F2EEE6);box-shadow:0 20px 60px rgba(0,0,0,.6);animation:af-monte .2s ease both}
.af-ap-c img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;background:var(--s2)}
.af-ap-t{padding:16px;display:flex;flex-direction:column;gap:6px}
.af-ap-t b{font-size:20px;font-weight:600}
.af-ap-t span{font-size:14px;color:var(--t2)}
.af-ap-t p{font-size:14px;line-height:1.45;margin:4px 0 8px;color:var(--t1)}
.af-ap-bt{min-height:44px;border-radius:12px;border:0;background:#D4A54A;color:#15100A;font-weight:600;font-size:16px}
@keyframes af-monte{from{opacity:0;transform:scale(.96)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion: reduce){#af-apercu,.af-ap-c{animation:none}}
/* revue design (16) : Bilan sans cartes vides, sans cadres, casse normale, sans dégradé violet */
#s-retro .wr-c:has(.wr-vide){display:none!important}
#s-retro .wr-c{border:0!important;background:transparent!important;padding:8px 0!important}
#s-retro h3,#s-retro h4,#s-retro .wr-t{text-transform:none!important;letter-spacing:0!important}
#s-retro .wr-hero{background:var(--s1)!important;color:var(--t1)!important;box-shadow:none!important}
/* (17) Calendrier : pas de repère de langue sur chaque ligne */
#l-cal .evt .bd.lang{display:none!important}
.af-logo-f{max-height:72px;max-width:min(80%,360px);margin:0 0 6px}
.af-cache{position:absolute!important;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media(min-width:900px){.af-logo{max-height:120px}}
@media (prefers-reduced-motion: reduce){#d-une .af-video{display:none}}`;
document.head.appendChild(css);

/* ---------- « À la une » ---------- */
let minut=null,vu=null;
async function une(){
  const u=$("#d-une");if(!u||u.hidden)return;const k=(u.querySelector("[data-k]")||{}).dataset;const cle=k&&k.k&&k.k.split("|")[0];const box0=u.querySelector(".d-une-img");if(!cle||!box0||box0.dataset.af===cle)return;box0.dataset.af=cle;u.dataset.af=cle;   /* une image refaite (nouveau rendu) = nouveau passage */
  const [g,t]=cle.split(":");const I=await index();
  if(u.dataset.af===cle)baUne(u,g,+t,I);   /* ba-grand 27/12 : bouton « Bande-annonce » (fichier local seulement) */
  const h2=u.querySelector("h2");
  if(h2&&I.logos.has(cle)&&memeNom(I,cle,h2.textContent)&&!h2.querySelector(".af-logo")){const im=new Image();im.className="af-logo";im.alt="";im.decoding="async";im.src=`/w/medias/logo/${g}/${+t}.png`;
    im.onload=()=>{const txt=h2.textContent;h2.innerHTML="";const s=document.createElement("span");s.className="af-cache";s.textContent=txt;h2.append(im,s)}}
  clearTimeout(minut);liberer();
  if(g!=="movie"||!I.ba.has(+t)||sobre()||joue.has(cle))return;
  /* revue fluidité 24/12 : une seule fois par titre et par ouverture, 30 s au plus, puis retour à l'image ; pause dès qu'une fiche ou le récap
     la recouvre ou que la page est cachée ; décodeur libéré (pause + src vidé) ; seulement sur l'adresse de la maison (8480) */
  minut=setTimeout(()=>{
    if(document.hidden||sobre()||couvert()||u.dataset.af!==cle)return;const box=u.querySelector(".d-une-img");if(!box)return;
    joue.add(cle);
    const v=document.createElement("video");v.className="af-video";v.muted=true;v.defaultMuted=true;v.playsInline=true;v.setAttribute("playsinline","");v.loop=false;v.preload="none";
    v.setAttribute("aria-hidden","true");v.src=`/w/recap/ba/${+t}.mp4`;
    v.addEventListener("playing",()=>v.classList.add("af-on"),{once:true});v.addEventListener("error",()=>visible(liberer),{once:true});v.addEventListener("ended",()=>visible(fin),{once:true});
    box.appendChild(v);v.play().catch(()=>visible(liberer));
    reste=30000;armerStop();
    if(vu)vu.disconnect();vu=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting&&!document.hidden&&!couvert())v.play().catch(()=>{});else v.pause()}),{threshold:.25});vu.observe(v);
  },2000);
}
/* rien au repos (29/12) : page masquée, la lecture est déjà en pause (surveiller) ; les 30 s ne s'écoulent plus et rien n'est retiré de la page
   avant le retour : le compte reprend où il en était, et ce qui devait être fait (fondu, retrait) l'est à ce moment-là. */
let stop=null,reste=0,stopA=0,du=null;const joue=new Set();
const visible=f=>{if(document.hidden)du=f;else f()};
function armerStop(){clearTimeout(stop);stopA=Date.now();stop=setTimeout(()=>{reste=0;visible(fin)},reste)}
const couvert=()=>!!document.querySelector("dialog[open], #recap:not([hidden])");
function liberer(){clearTimeout(stop);stop=null;reste=0;du=null;if(vu){vu.disconnect();vu=null}document.querySelectorAll("#d-une .af-video").forEach(v=>{try{v.pause();v.removeAttribute("src");v.load()}catch(e){}v.remove()})}
function fin(){const v=$("#d-une .af-video");if(!v)return liberer();v.classList.remove("af-on");setTimeout(()=>visible(liberer),1300)}   /* fondu vers l'image */
function surveiller(){
  if(document.hidden){if(stop&&reste>0){clearTimeout(stop);stop=null;reste=Math.max(0,reste-(Date.now()-stopA))}}
  else{const f=du;du=null;if(f)return f();if(reste>0&&!stop&&$("#d-une .af-video"))armerStop()}
  const v=$("#d-une .af-video");if(!v)return;if(document.hidden||couvert())v.pause();else v.play().catch(()=>{})}
document.addEventListener("visibilitychange",surveiller);
DOUX.addEventListener("change",()=>{if(DOUX.matches)liberer()});

/* ---------- revue design (idée 2) : « Les plus regardés à la maison », grands chiffres, titres nus ---------- */
let topFait=false;
async function topMaison(){
  if(topFait||document.body.classList.contains("enfants"))return;const ap=$("#s-recents");if(!ap||typeof window.garder!=="function")return;topFait=true;
  let d;try{const r=await fetch("/w/top-maison",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){d=null}
  const L=(d&&d.items||[]).filter(x=>x.poster);if(L.length<3)return;
  const s=document.createElement("section");s.id="s-top";s.className="af-top-s";
  s.innerHTML=`<h2>Les plus regardés à la maison</h2><div class="rangee af-top">${L.map((x,i)=>{const k=window.garder(Object.assign({},x,{_m:"top"}));
    return `<button type="button" class="af-t" data-a="fiche" data-k="${esc(k)}" aria-label="${i+1}. ${esc(x.titre)}"><span class="af-n" aria-hidden="true">${i+1}</span><img src="${esc(x.poster)}" alt="" loading="lazy" decoding="async"></button>`}).join("")}</div>`;
  ap.after(s);
}

/* ---------- revue design (idée 4) : aperçu à l'appui long sur une affiche (450 ms) : grande image, titre, année, résumé, « Voir la fiche » ;
   depuis les données de la tuile (aucune requête), rien d'autre ne bouge ; lâcher sans toucher l'aperçu le referme. Pas de vidéo. */
let apT=null,apX=0,apY=0,apK=null,apOuvert=false,apArme=true,apPos=null;
const apNoter=el=>{const m=new Map();for(let x=el;x&&x!==document.body;x=x.parentElement)m.set(x,[x.scrollLeft,x.scrollTop]);m.set(document,[scrollX,scrollY]);return m};
const apBouge=t=>{if(!apPos)return true;const d=t===document||t===document.documentElement,p=apPos.get(d?document:t);if(!p)return false;const v=d?[scrollX,scrollY]:[t.scrollLeft,t.scrollTop];return Math.abs(v[0]-p[0])>10||Math.abs(v[1]-p[1])>10};
/* 29/12 : comme apercu.js : ouvert au doigt, l'aperçu n'est armé qu'au toucher suivant ; le clic du lever (detail > 0) est avalé en capture (sinon il ouvrait la fiche ou « Pas pour moi ») */
window.addEventListener("pointerdown",()=>{if(apOuvert&&!apArme)apArme=true},true);
window.addEventListener("click",e=>{if(apOuvert&&!apArme&&e.detail>0){e.preventDefault();e.stopImmediatePropagation()}},true);
const apFermer=()=>{const a=$("#af-apercu");if(a)a.remove();apOuvert=false};
document.addEventListener("pointerdown",e=>{
  if(window.apercuLong)return;   /* 28/12 : apercu.js (second paquet) remplace cet aperçu */
  const b=e.target.closest('.tuile [data-a="fiche"][data-k],.af-t[data-k],.ac-c[data-a="fiche"][data-k]');if(!b||e.button>0)return;
  apX=e.clientX;apY=e.clientY;apK=b.dataset.k;clearTimeout(apT);apPos=apNoter(b);
  apT=setTimeout(()=>{const o=typeof CARTES!=="undefined"&&CARTES.get?CARTES.get(apK):null;if(!o)return;apOuvert=true;apArme=false;
    const d=document.createElement("div");d.id="af-apercu";d.setAttribute("role","dialog");d.setAttribute("aria-label","Aperçu de "+(o.titre||""));
    const img=urlOk(o.fanart)||urlOk(o.poster);
    d.innerHTML=`<div class="af-ap-c">${img?`<img src="${esc(img)}" alt="">`:""}<div class="af-ap-t"><b>${esc(o.titre||"")}</b><span>${o.type==="tv"?"Série":"Film"}${o.annee?" · "+(+o.annee):""}</span>${o.resume||o.overview?`<p>${esc(String(o.resume||o.overview).slice(0,220))}</p>`:""}<button type="button" class="af-ap-bt" data-a="fiche" data-k="${esc(apK)}">Voir la fiche</button>${typeof profil!=="undefined"&&profil==="enfants"||window.sansTmdb&&window.sansTmdb(o)?"":`<button type="button" class="af-ap-non" data-ge-ouvrir="${esc(apK)}">Pas pour moi</button>`}</div></div>`;
    d.addEventListener("click",ev=>{if(ev.target.closest(".af-ap-non")&&(typeof window.goutsOuvrir!=="function"||window.goutsOuvrir._bouchon))msg("« Pas pour moi » se charge encore : touche encore une fois dans un instant.","err");   /* 29/12 : gestes.js (second paquet) pas encore là */
      if(!ev.target.closest(".af-ap-bt"))apFermer();else setTimeout(apFermer,0)});
    document.body.appendChild(d);if(navigator.vibrate)try{navigator.vibrate(8)}catch(x){}
  },450);
},{passive:true});
const apAnnuler=e=>{if(apT&&e&&e.type==="pointermove"&&Math.hypot(e.clientX-apX,e.clientY-apY)<10)return;clearTimeout(apT);apT=null};
document.addEventListener("pointermove",apAnnuler,{passive:true});
document.addEventListener("pointerup",()=>{clearTimeout(apT);apT=null},{passive:true});
document.addEventListener("pointercancel",apAnnuler,{passive:true});
document.addEventListener("scroll",e=>{if(!apT||!apBouge(e.target))return;clearTimeout(apT);apT=null},{passive:true,capture:true});   /* 29/12 : seulement un vrai déplacement (> 10 px), comme apercu.js */
document.addEventListener("click",e=>{if(apOuvert&&!e.target.closest("#af-apercu")){e.stopPropagation();e.preventDefault()}},true);   /* le toucher qui a ouvert l'aperçu n'ouvre pas la fiche */
document.addEventListener("contextmenu",e=>{if(e.target.closest(".tuile,.af-t,.ac-c"))e.preventDefault()});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&apOuvert)apFermer()});

/* ---------- logo en tête de fiche ---------- */
async function fiche(){
  const t=$("#fiche[open] #f-titre");if(!t||t.dataset.af)return;t.dataset.af="1";
  const O=window.optFiche&&window.optFiche(),o=O&&O.o;const g=o&&o.type,id=o&&o.tmdb;
  const k=g&&id?`${g}:${+id}`:null;if(!k)return;const I=await index();if(!I.logos.has(k)||!memeNom(I,k,t.textContent))return;
  const im=new Image();im.className="af-logo af-logo-f";im.alt="";im.decoding="async";im.src=`/w/medias/logo/${g}/${+id}.png`;
  im.onload=()=>{if(!t.isConnected||t.querySelector(".af-logo"))return;const txt=t.textContent;t.innerHTML="";const s=document.createElement("span");s.className="af-cache";s.textContent=txt;t.append(im,s)};
}

/* ---------- ba-grand (27/12, demande de jmorin : « la bande-annonce lancée en grand, pas seulement au-dessus de la page ») ----------
   Bande-annonce LOCALE (/w/recap/ba/<tmdb>.mp4 : le fichier tel quel, aucune autre version) : un appui sur « Bande-annonce » (fiche,
   « À la une », feuille d'une demande, tuiles) la lance AVEC le son, en plein écran natif, dans le geste même : iPhone webkitEnterFullscreen,
   ailleurs requestFullscreen ; vidéo sans « playsinline » (l'iPhone passe de lui-même en plein écran si l'appel est refusé). À la sortie
   du plein écran (ou Fermer, Échap, fin), tout est rendu : la fiche n'a pas été touchée. Plein écran refusé : la vidéo reste en grand dans
   la page (image entière, object-fit contain). Titre sans fichier local, ou index pas encore lu : chemin d'avant, inchangé.
   « Ouvrir dans VLC » (téléphones) : vlcUrl et absVlc de mobile.js, la même adresse que pour les films. L'aperçu muet d'« À la une » ne change pas. */
const TEL=/iPhone|iPad|iPod|Android/.test(navigator.userAgent)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);
const baChemin=id=>`/w/recap/ba/${+id}.mp4`;
const baLocale=o=>!!(o&&o.type==="movie"&&+o.tmdb>0&&IDXV&&IDXV.ba.has(+o.tmdb));
const baVlc=id=>TEL&&typeof window.vlcUrl==="function"&&typeof window.absVlc==="function"?window.vlcUrl(window.absVlc(baChemin(id))):"";
const IC_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const css2=document.createElement("style");css2.textContent=`
#ba-grand{position:fixed;inset:0;width:100vw;height:100vh;height:100dvh;max-width:none;max-height:none;margin:0;padding:0;border:0;background:#000;color:#F2EEE6;overflow:hidden}
#ba-grand::backdrop{background:#000}
#ba-grand video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:#000}
#ba-grand .bg-bts{position:absolute;top:max(12px,env(safe-area-inset-top));right:max(12px,env(safe-area-inset-right));display:flex;gap:8px;z-index:1}
#ba-grand .bg-bt,#f-corps .fiche-haut .af-vlc{min-height:44px;min-width:44px;padding:0 16px;border-radius:999px;background:rgba(0,0,0,.6);color:#F2EEE6;border:0;display:inline-flex;align-items:center;justify-content:center;gap:8px;font-size:16px;font-weight:600;text-decoration:none}
#ba-grand .bg-x{padding:0}#ba-grand .bg-bt .ic{width:22px;height:22px;color:#F2EEE6}
#ba-grand .bg-err{position:absolute;left:16px;right:16px;top:50%;transform:translateY(-50%);text-align:center;margin:0;font-size:16px}
#f-corps .fiche-haut .af-vlc{position:absolute;left:16px;bottom:16px;z-index:1}`;
document.head.appendChild(css2);
let BG=null;
function grandFermer(){
  const g=BG;if(!g)return;BG=null;
  try{if(document.fullscreenElement&&document.exitFullscreen)document.exitFullscreen().catch(()=>{});else if(document.webkitFullscreenElement&&document.webkitExitFullscreen)document.webkitExitFullscreen()}catch(e){}
  const v=g.d.querySelector("video");if(v){try{if(v.webkitDisplayingFullscreen&&v.webkitExitFullscreen)v.webkitExitFullscreen()}catch(e){}try{v.pause();v.removeAttribute("src");v.load()}catch(e){}}
  try{if(g.d.open)g.d.close()}catch(e){}g.d.remove();
  if(g.b&&g.b.isConnected)try{g.b.focus({preventScroll:true})}catch(e){}
}
function pleinEcran(v){   /* appelé DANS le geste : aucun await avant */
  try{
    if(!document.fullscreenEnabled&&!document.webkitFullscreenEnabled&&typeof v.webkitEnterFullscreen==="function"){v.webkitEnterFullscreen();return "webkitEnterFullscreen"}   /* iPhone */
    if(v.requestFullscreen){v.requestFullscreen({navigationUI:"hide"}).then(()=>{try{const o=screen.orientation;if(o&&o.lock&&TEL)o.lock("landscape").catch(()=>{})}catch(e){}}).catch(()=>{});return "requestFullscreen"}
    if(v.webkitRequestFullscreen){v.webkitRequestFullscreen();return "webkitRequestFullscreen"}
    if(typeof v.webkitEnterFullscreen==="function"){v.webkitEnterFullscreen();return "webkitEnterFullscreen"}
  }catch(e){
    /* iPhone, métadonnées pas encore là : la lecture sans playsinline passe en plein écran ; un second essai dès qu'elles arrivent */
    v.addEventListener("loadedmetadata",()=>{try{if(BG&&!v.webkitDisplayingFullscreen&&v.webkitEnterFullscreen)v.webkitEnterFullscreen()}catch(x){}},{once:true});
  }
  return "";
}
function grand(o,b){
  grandFermer();
  const id=+o.tmdb,vlc=baVlc(id),d=document.createElement("dialog");
  d.id="ba-grand";d.setAttribute("aria-label","Bande-annonce de "+(o.titre||""));
  d.innerHTML=`<video controls preload="auto" src="${baChemin(id)}"></video><p class="bg-err" hidden>Bande-annonce illisible ici.</p><div class="bg-bts">${vlc?`<a class="bg-bt" href="${esc(vlc)}">${IC_("play")}Ouvrir dans VLC</a>`:""}<button type="button" class="bg-bt bg-x" aria-label="Fermer la bande-annonce">${IC_("x")}</button></div>`;
  const v=d.querySelector("video");v.muted=false;v.defaultMuted=false;v.volume=1;
  document.body.appendChild(d);BG={d,b,fs:false};
  try{d.showModal()}catch(e){d.setAttribute("open","")}
  const p=v.play();if(p&&p.catch)p.catch(()=>{});
  BG.mode=pleinEcran(v);
  v.addEventListener("webkitendfullscreen",grandFermer);   /* iPhone : « Terminé » du lecteur natif */
  v.addEventListener("ended",grandFermer);
  v.addEventListener("error",()=>{const m=d.querySelector(".bg-err");if(m)m.hidden=false;try{if(document.fullscreenElement)document.exitFullscreen().catch(()=>{})}catch(e){}});
  d.addEventListener("close",grandFermer);
  d.addEventListener("click",e=>{if(e.target.closest(".bg-x"))grandFermer()});
}
const finPlein=()=>{if(!BG)return;const f=document.fullscreenElement||document.webkitFullscreenElement;if(f){if(BG.d.contains(f))BG.fs=true}else if(BG.fs)grandFermer()};
document.addEventListener("fullscreenchange",finPlein);document.addEventListener("webkitfullscreenchange",finPlein);
document.addEventListener("click",e=>{
  if(apOuvert||!e.isTrusted)return;   /* clic simulé (lien profond #…/ba) : chemin d'avant */
  const b=e.target.closest&&e.target.closest('[data-a="ba"][data-k],[data-a="ba-ici"][data-k]');if(!b)return;
  const o=typeof CARTES!=="undefined"&&CARTES.get?CARTES.get(b.dataset.k):null;if(!baLocale(o))return;
  e.preventDefault();e.stopImmediatePropagation();
  grand(o,b);
},true);
function baUne(u,g,t,I){
  const z=u.querySelector(".d-une-bt");if(!z||g!=="movie"||!I.ba.has(t)||z.querySelector(".af-ba"))return;
  const k=(u.querySelector("[data-k]")||{}).dataset;if(!k||!k.k)return;
  const b=document.createElement("button");b.type="button";b.className="d-rond af-ba";b.dataset.a="ba";b.dataset.k=k.k;
  b.setAttribute("aria-label","Bande-annonce");b.title="Bande-annonce";b.innerHTML=IC_("play");
  z.insertBefore(b,z.querySelector(".d-rond"));
}
async function baFiche(){   /* « Ouvrir dans VLC » à côté de « Bande-annonce », en tête de fiche (téléphones, fichier local) */
  const h=$("#fiche[open] #f-haut");if(!TEL||!h||h.dataset.afba)return;const l=h.querySelector('.lire[data-a="ba-ici"][data-k]');if(!l)return;h.dataset.afba="1";
  await index();const o=typeof CARTES!=="undefined"&&CARTES.get?CARTES.get(l.dataset.k):null;
  if(!h.isConnected||!l.isConnected||!baLocale(o)||h.querySelector(".af-vlc"))return;const u=baVlc(+o.tmdb);if(!u)return;
  const a=document.createElement("a");a.className="af-vlc";a.href=u;a.innerHTML=IC_("play")+"Ouvrir dans VLC";h.appendChild(a);
}

new MutationObserver(()=>{une();fiche();baFiche();surveiller()}).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:["hidden","open","data-vue"]});
document.addEventListener("DOMContentLoaded",()=>{une();setTimeout(topMaison,1200);setTimeout(index,1500)});   /* ba-grand : index lu tôt (une lecture par ouverture, comme avant) */
})();

/* ---------- pwa-suite-20261224 : home cinéma (données du chantier home-cinema-v1-20261224, lecture seule) ----------
   Fiche (titre de la médiathèque) : lignes « Image » et « Son » dans « Qualité et langue », en français simple.
   Réglages : carte « Ma chaîne home cinéma » (TV, lecteur, barre, formats décodés, titres en DTS sans perte). Rien si les données manquent. */
(function(){
  let HC=null;const hc=()=>HC||(HC=fetch("/w/home-cinema",{credentials:"same-origin"}).then(r=>r.ok?r.json():{ok:false}).catch(()=>({ok:false})));
  const nrm=t=>String(t||"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g," ").trim();
  const e_=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const st=document.createElement("style");st.textContent=`.hc-l{font-size:14px;color:var(--t1);margin:8px 0 0;line-height:1.45}.hc-l b{font-weight:600;color:var(--t2);margin-right:6px}.hc-ph{display:block;font-size:14px;color:var(--t2)}.hc-al{font-size:14px;color:#E0913A;margin:4px 0 0}html[data-theme="clair"] .hc-al{color:#9A5B12}
  .hc-carte{background:var(--s1);border-radius:var(--r);margin:4px 16px 12px;padding:12px 16px;font-size:14px;line-height:1.5}.hc-carte p{margin:0 0 6px}.hc-carte ul{margin:4px 0 0;padding-left:18px;color:var(--t2)}
  .hc-carte .hc-n{color:var(--t2);font-size:14px}`;document.head.appendChild(st);
  function image(b){
    const B=b.join(" ");
    if(/Dolby Vision/.test(B))return "Dolby Vision"+(/4K/.test(B)?" · 4K":"")+" : affiché en Dolby Vision par la TV";
    if(/HDR10\+/.test(B))return "HDR10+"+(/4K/.test(B)?" · 4K":"")+" : affiché en HDR10 sur la TV (elle ne lit pas le HDR10+, rien à faire)";
    if(/HDR/.test(B))return "HDR10"+(/4K/.test(B)?" · 4K":"")+" : affiché tel quel par la TV";
    if(/4K/.test(B))return "4K, image standard (SDR)";
    return "";
  }
  async function fiche(){
    const bloc=document.querySelector("#f-corps .bloc[data-hc-titre]");if(!bloc||bloc.querySelector(".hc-l"))return;
    const b=[...bloc.querySelectorAll(".badges .bd")].map(x=>(x.getAttribute("title")||x.textContent).trim());
    let im=image(b);const d=await hc();if(!bloc.isConnected||bloc.querySelector(".hc-l"))return;
    /* fiche image par fichier (dv-cm-20261224) : « court » tel quel, la phrase en infobulle, les signalements « à regarder » en petit */
    const fi=bloc.dataset.hcType==="movie"&&d&&d.images&&d.images[bloc.dataset.hcTmdb];let imT="",al=[];
    if(fi){im=fi.court+(/^HDR10\+/.test(fi.court)?" : affiché en HDR10 sur la TV":"");imT=fi.phrase||"";al=fi.alertes||[]}
    let son="";
    if(d&&d.ok&&bloc.dataset.hcType==="movie"){const c=(d.films||{})[nrm(bloc.dataset.hcTitre+" ("+bloc.dataset.hcAnnee+")")];if(c&&d.sons&&d.sons[c])son=d.sons[c]}
    if(!son&&/Atmos/.test(b.join(" ")))son="Dolby Atmos : transmis tel quel par la TV, décodé par la barre de son";
    const h=bloc.querySelector(":scope>h4");if(!h||(!im&&!son))return;
    h.insertAdjacentHTML("afterend",(im?`<p class="hc-l"${imT?` title="${e_(imT)}"`:""}><b>Image</b>${e_(im)}${imT?`<span class="hc-ph">${e_(imT)}</span>`:""}</p>`:"")+al.map(x=>`<p class="hc-al">${e_(x)}</p>`).join("")+(son?`<p class="hc-l"><b>Son</b>${e_(son)}</p>`:""));
  }
  const fc=document.querySelector("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(fiche.t);fiche.t=setTimeout(fiche,200)}).observe(fc,{childList:true,subtree:true});
  /* carte « Ma chaîne home cinéma » des Réglages : dans affiche_suite.js, au second paquet (28/12) ; même code, avec : */
  window.afficheInterne={hc,e_};
})();

