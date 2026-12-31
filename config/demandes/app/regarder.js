/* pwa-suite-20261224 : « Regarder » et « Versions et qualité » (film chez toi). L'iPhone est l'écran de référence.
   Sous le bouton principal de la fiche (laiton, inchangé : il fait déjà le mieux possible, TV sinon cet appareil), UNE ligne
   « Versions et qualité » qui résume la version lue (« 4K · Dolby Vision · son Atmos · 62 Go ») et ouvre une feuille du bas :
   - une carte par version réelle (celle qui est lue d'abord, avec le sceau « Meilleure version » si rien de mieux n'existe) ;
     Image, Son, édition, taille, état en quelques mots ; les versions relevées ailleurs (IMAX, meilleure existante) avec l'écart dit honnêtement ;
   - trois actions : Regarder, Garder sur le disque (place prise et place libre dites avant de confirmer), Télécharger sur cet appareil
     (fichier original, taille et durée estimée) ; « Ne plus garder » à part, avec confirmation et la corbeille.
   - lien de streaming périmé : le message de la veille et sa proposition (« Garder sur le disque … ») ; jamais d'erreur ni de bouton mort.
   Données : GET /w/regarder/versions (regarder.py, lecture seule). Les actions réutilisent les boutons existants (tv.js, mobile.js, garder.js)
   ou la route /w/garder-local (même traitement que /api/garder-local de la box). Profil Enfants : rien (fiche réduite). */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return typeof enfants==="function"?enfants():(document.body.dataset.profil==="enfants")}catch(e){return false}};
const CACHE={};

document.head.insertAdjacentHTML("beforeend",`<style id="rg-style">
.rg-chaine{display:block;margin-top:4px;font-size:14px;line-height:1.4;color:var(--t2)}
.rg-ff{display:grid;gap:10px;margin:10px 0}@media(min-width:700px){.rg-ff{grid-template-columns:1fr 1fr}}
.rg-ff-c{padding:12px;border-radius:12px;border:1px solid var(--s3);background:var(--s1)}.rg-ff-c.rg-def{border-color:var(--laiton-fond,#D4A54A)}
.rg-ff-c b{display:flex;align-items:center;gap:6px;font-size:16px}.rg-ff-c p{margin:6px 0;font-size:14px;color:var(--t2)}
.rg-cl{display:flex;align-items:center;gap:12px;width:100%;min-height:64px;padding:10px 14px;margin:0 0 8px;border-radius:12px;border:1px solid var(--s3);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
.rg-cl span{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}.rg-cl b{font-size:16px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rg-cl small{font-size:14px;color:var(--t2)}.rg-cl>svg{color:var(--t3);flex:none}
#s-choisir{max-width:560px}
#s-vient{max-width:560px}#s-vient .vs-sous{display:flex;align-items:center;gap:4px;margin:-4px 0 8px;font-size:14px;color:var(--t2)}#s-vient .vs-c{min-height:56px;padding:8px 14px;margin:0 0 6px;border-color:transparent}
#s-vient .vs-c b{display:block;white-space:normal}#s-vient .vs-c .vs-an{display:inline;font-size:14px;font-weight:400;color:var(--t2)}
#s-vient .vs-c small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#s-vient .vs-c .vs-et{color:var(--t1)}
.rg-entree{display:flex;align-items:center;gap:12px;width:100%;min-height:52px;margin:8px 0 0;padding:10px 14px;border-radius:12px;border:1px solid var(--s3);background:transparent;color:var(--t1);text-align:left;font:inherit;cursor:pointer}
.rg-entree>svg{flex:none;color:var(--laiton)}
.rg-entree .rg-t{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.rg-entree b{font-weight:600;font-size:16px}
.rg-entree small{color:var(--t2);font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rg-entree .rg-fl{color:var(--t2)}
.rg-alerte{margin:0 0 12px;padding:12px 14px;border-radius:12px;background:color-mix(in srgb,var(--laiton) 12%,transparent);color:var(--t1);font-size:16px;line-height:1.45}
.rg-alerte b{display:block;margin-bottom:4px}
.rg-v{margin:0 0 12px;padding:14px;border-radius:12px;background:var(--s1);border:1px solid var(--s3)}
.rg-v.rg-def{border-color:transparent}
.rg-v h4{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:0 0 8px;font-size:16px;font-weight:600}
.rg-sceau{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-size:12px;font-weight:600}
.rg-sceau svg{width:14px;height:14px}
.rg-v dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0;font-size:14px;line-height:1.4}
.rg-v dt{color:var(--t2)}.rg-v dd{margin:0}
.rg-v .rg-etat{margin:8px 0 0;font-size:14px;color:var(--t2);overflow-wrap:anywhere}
.rg-v .rg-ecart{margin:6px 0 0;font-size:14px;color:var(--t1)}
.rg-v dd small.rg-dbl{display:block;font-size:12px;color:var(--t2);margin-top:2px}
.rg-detail{margin:12px 0 0;border-top:1px solid var(--s3);padding-top:4px}.rg-detail summary{min-height:44px;display:flex;align-items:center;font-size:14px;font-weight:600;cursor:pointer}
.rg-nom{font:12px/1.5 ui-monospace,Menlo,monospace;color:var(--t3);overflow-wrap:anywhere;margin:4px 0 0}
.rg-perd{display:flex;gap:8px;align-items:flex-start;margin:8px 0 0;font-size:14px;line-height:1.4;color:var(--t2)}
.rg-perd>svg{flex:none;width:18px;height:18px;margin-top:1px;color:var(--t3)}
.rg-perd.rg-perd-oui{color:var(--t1);font-weight:600}.rg-perd.rg-perd-oui>svg{color:var(--warn,#E0A03C)}
.rg-gagne{margin:8px 0 0;font-size:14px;color:var(--t1)}
.rg-acts{display:flex;flex-direction:column;gap:8px;margin:4px 0 12px}
.rg-verdict{margin:0 0 16px}#rg-feuille .rg-vt{margin:0 0 4px;font-size:20px;font-weight:600;color:var(--t1)}.rg-verdict p{margin:0;color:var(--t2)}
.rg-voir{display:inline-flex;align-items:center;gap:6px;min-height:44px;margin-top:8px;padding:0 16px;border-radius:12px;border:1px solid var(--s3);background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.rg-voir svg{width:16px;height:16px}
.rg-sur{margin:0 0 4px;font-size:12px;font-weight:600;letter-spacing:.02em;color:var(--t2)}.rg-def .rg-sur,.rg-sur-l{color:var(--laiton-txt,var(--laiton,#D4A54A))}
.rg-pst{display:inline-flex;align-items:center;min-height:24px;padding:2px 8px;border-radius:999px;background:var(--s2);color:var(--t1);font-size:12px;font-weight:600}
.rg-v .rg-pst{background:var(--s3)}
.rg-eq{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0 0}.rg-eq small{color:var(--t2);font-size:12px}
.rg-eq-amb .rg-pst{color:var(--ambre,#E8C06A)}
#rg-conseillee{scroll-margin-top:8px}
@media(min-width:900px){#rg-feuille{width:960px;max-width:960px}#rg-feuille .rg-grille{display:grid;grid-template-columns:340px 1fr;gap:24px;align-items:start}
  #rg-feuille .rg-g{position:sticky;top:0}}
.rg-acts button,.rg-ne-plus{display:flex;align-items:center;gap:12px;width:100%;min-height:48px;padding:10px 14px;border-radius:12px;font:inherit;font-size:16px;text-align:left;cursor:pointer}
.rg-acts button{border:1px solid var(--s3);background:var(--s1);color:var(--t1)}
.rg-acts button:disabled,.rg-acts button.rg-prim:disabled{background:var(--s2)!important;border-color:var(--s3)!important;color:var(--t3)!important;opacity:1}   /* revue n° 20 : bouton désactivé lisible (avant : texte noir sur #26262A, 1,39:1) */
.rg-acts button.rg-prim{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.rg-acts button span,.rg-ne-plus span{flex:1;display:flex;flex-direction:column;gap:2px}
.rg-acts small{font-size:14px;opacity:.8;font-weight:400}
.rg-ne-plus{margin-top:16px;border:0;background:transparent;color:var(--bad)}
.rg-pied{margin:12px 0 0;font-size:14px;color:var(--t2);line-height:1.4}
/* lot V (ECARTS C1 à C6, D1, D2) : laiton réservé à l'action principale ; surfaces sans contour ; surtitre en capitales ; poignée de 44 px */
#rg-feuille .rg-v,#rg-feuille .rg-ff-c,#rg-choix .rg-v,#rg-choix .rg-ff-c,#rg-choix .rg-cl{border:0!important;background:var(--s2)}
#rg-choix .d-feuille-t .fermer{background:transparent!important}
#rg-choix .rg-sur{text-transform:uppercase;letter-spacing:.06em;font-size:12px}
/* lot « erreurs et mots » (restes du lot V) : B1 fiche à cinq lignes, B2 familles, B3 lignes repliées, B5 onglets, B6 pied de « Ta version », B7 pastilles */
.rg-fam{margin:16px 0 8px}.rg-fam h4{margin:0;font-size:16px;font-weight:600;color:var(--t1)}.rg-fam p{margin:2px 0 0;font-size:14px;color:var(--t2)}
.rg-autre{padding:0!important;overflow:hidden}
.rg-rep{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:10px 14px;border:0;background:transparent;color:var(--t1);font:inherit;text-align:left;cursor:pointer}
.rg-rep>span:first-child{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}.rg-rep b{font-size:16px;font-weight:600}.rg-rep small{font-size:14px;color:var(--t2)}
.rg-rep>.ic{flex:none;width:20px;height:20px;color:var(--t2);transition:transform .2s}.rg-rep[aria-expanded="true"]>.ic{transform:rotate(180deg)}
.rg-rep-c{padding:0 14px 14px}.rg-rep-c[hidden]{display:none}
.rg-pied12{margin:10px 0 0;font-size:12px;line-height:1.4;color:var(--t2);overflow-wrap:anywhere}
.rg-v .rg-acts{margin:12px 0 0}.rg-v .rg-acts button{background:var(--s3);border-color:transparent}.rg-v .rg-ne-plus{margin-top:8px;padding-left:0;padding-right:0}
.rg-tabs{display:flex;gap:4px;margin:0 0 12px;overflow-x:auto;scrollbar-width:none}.rg-tabs::-webkit-scrollbar{display:none}
.rg-tabs button{flex:none;min-height:44px;padding:0 14px;border:0;border-bottom:2px solid transparent;background:transparent;color:var(--t2);font:inherit;font-size:14px;font-weight:600;cursor:pointer;white-space:nowrap}
.rg-tabs button[aria-selected="true"]{color:var(--t1);border-bottom-color:var(--t1)}
.rg-lire{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:44px;margin:12px 0 0;padding:0 16px;border-radius:12px;border:0;background:var(--s3);color:var(--t1);font:inherit;font-size:16px;font-weight:600;cursor:pointer}
.rg-psts{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0}
@media(prefers-reduced-motion:reduce){.rg-rep>.ic{transition:none}}
#rg-feuille .d-feuille-t h3:focus{outline:none!important;box-shadow:none!important}
#rg-feuille .rg-sur{text-transform:uppercase;letter-spacing:.06em;font-size:12px}
#rg-feuille .d-feuille-t .fermer{background:transparent!important}
#rg-feuille .rg-detail summary{gap:6px}#rg-feuille .rg-detail summary .ic{transition:transform .2s}#rg-feuille .rg-detail[open] summary .ic{transform:rotate(180deg)}
#rg-feuille .rg-detail summary::-webkit-details-marker{display:none}#rg-feuille .rg-detail summary{list-style:none}
#rg-feuille .rg-vt{display:flex;align-items:flex-start;gap:8px}#rg-feuille .rg-vt .ic{flex:none;width:22px;height:22px;margin-top:2px}
@media(prefers-reduced-motion:reduce){#rg-feuille .rg-detail summary .ic{transition:none}}
.rg-mont{margin:2px 0 0}body.enfants .rg-mont{display:none}   /* moonlight-page (W4) : libellés d'édition lus dans le nom du fichier */
</style>`);

function go(x){return x?String(Math.round(x*10)/10).replace(".",",")+" Go":""}
function lire(tmdb,force){
  const k=String(tmdb);
  if(!force&&CACHE[k]&&Date.now()-CACHE[k].t<60000)return Promise.resolve(CACHE[k].v);
  return fetch("/w/regarder/versions?type=movie&tmdb="+encodeURIComponent(tmdb),{credentials:"same-origin"})
    .then(r=>r.ok?r.json():null).catch(()=>null).then(v=>{if(v&&v.ok)CACHE[k]={t:Date.now(),v};return v&&v.ok?v:null});
}
function etatGarde(tmdb){
  return fetch(`/w/garder-local/etat?type=movie&tmdb=${encodeURIComponent(tmdb)}`,{credentials:"same-origin"}).then(r=>r.ok?r.json():null).catch(()=>null);
}
const vise=q=>{const b=document.querySelector("#f-options "+q);if(b&&!b.disabled){b.click();return true}return false};

/* ---------- la ligne sous le bouton principal ---------- */
async function entree(){
  const O=window.optFiche&&window.optFiche();if(!O||!O.o||O.o.type!=="movie"||!O.d||enf())return;
  const T=O.d.telecharger||{};if(!T.present)return;
  const z=$("#d-principal");if(!z)return;
  let b=z.querySelector(".rg-entree");
  if(!b){b=document.createElement("button");b.type="button";b.className="rg-entree";
    b.innerHTML=`${IC("film")}<span class="rg-t"><b>Versions et qualité</b><small></small></span><span class="rg-fl">${IC("chevron-right")}</span>`;
    b.addEventListener("click",()=>ouvrir(O.o));z.appendChild(b)}
  b.dataset.tmdb=O.o.tmdb;
  const v=await lire(O.o.tmdb);
  const s=b.querySelector("small");
  const t=v&&v.resume?v.resume:"Ce qui est chez toi et ce qui existe ailleurs";
  if(s.textContent!==t)s.textContent=t;
  b.setAttribute("aria-label","Versions et qualité : "+t);
  /* lien de streaming périmé : dit sous le bouton, avec l'action complète (pas seulement dans la feuille) */
  let al=z.querySelector(".rg-lien");const L=v&&v.lien;
  const mort=L&&(L.etat==="a-renouveler"||L.etat==="introuvable");
  if(!mort){if(al)al.remove();return}
  if(!al){al=document.createElement("div");al.className="rg-alerte rg-lien";al.setAttribute("role","status");z.appendChild(al)}
  const p=L.proposition||{};
  al.innerHTML=`<b>${L.etat==="introuvable"?"Le lien de streaming est perdu":"Le lien de streaming est à renouveler"}</b>${esc(L.message||"La station s'en occupe toute seule.")}`
    +(p.possible?`<div class="rg-acts" style="margin:10px 0 0"><button type="button" data-rg-garder-lien>${IC("hard-drive")}<span>Garder sur le disque<small>${esc(p.texte||"")}${p.besoin_go!=null?" · prend "+go(p.besoin_go):""}${p.reste_apres_go!=null?" · il restera "+go(p.reste_apres_go):""}</small></span></button></div>`
      :(p.texte?`<br>${esc(p.texte)} (place insuffisante pour l'instant)`:""));
  const bg=al.querySelector("[data-rg-garder-lien]");
  if(bg)bg.onclick=async()=>{
    const t=[p.besoin_go!=null?"Place prise : "+go(p.besoin_go)+(p.disque?" sur le disque "+p.disque:"")+".":"",p.reste_apres_go!=null?"Il restera "+go(p.reste_apres_go)+".":"",
      "Copie à l'identique, vérifiée ; le film ne dépendra plus du lien de streaming."].filter(Boolean).join("\n");
    if(!await window.confirmerFeuille("Garder sur le disque",t,"Garder"))return;
    bg.disabled=true;
    try{const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
        body:JSON.stringify({type:"movie",tmdb:+O.o.tmdb,action:"garder",profil:typeof profil==="string"?profil:"parent",origine:"8480"})});
      const d=await r.json().catch(()=>({}));if(typeof msg==="function")msg(d.message||(d.ok?"Copie demandée : elle se fera à un moment calme.":"La copie n'a pas pu être demandée pour l'instant."));
    }catch(e){if(typeof msg==="function")msg("La station ne répond pas : réessaie dans un moment.")}
    bg.disabled=false;delete CACHE[String(O.o.tmdb)];
  };
}

/* ---------- la feuille « Versions et qualité » : dans regarder_feuille.js, au second paquet (28/12, premier paquet sous 165 Ko compressés) ;
   même code, il reprend ces fonctions par window.regarderInterne. Touchée avant son arrivée : la feuille s'ouvre dès qu'elle est là (bouchons.js). */
window.regarderInterne={$,esc,IC,enf,CACHE,go,lire,etatGarde,vise,choix};
function ouvrir(o){return window.regarderVersions(o)}
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{entree()}catch(e){}}}
/* « À choisir » (audit d'expert) : sur l'accueil, une carte par film dont le remplacement attend ton avis ; deux boutons, rien d'autre. */
async function choix(){
  const acc=document.getElementById("vue-accueil");if(!acc)return;
  let s=document.getElementById("s-choisir");
  if(enf()){if(s)s.remove();return}
  let d=null;try{const r=await fetch("/w/a-choisir",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  const F=d&&d.ok?(d.films||[]).filter(x=>!x.decide):[];
  if(!F.length){if(s)s.remove();return}
  if(!s){s=document.createElement("section");s.id="s-choisir";const ap=document.getElementById("s-encours");if(ap&&acc.contains(ap))ap.after(s);else acc.prepend(s)}
  const sans=(t,d)=>{const r=String(t||"").replace(new RegExp("^"+d+"\\s*:?\\s*","i"),"");return r?r[0].toUpperCase()+r.slice(1):r};
  const cote=(t,x)=>`<dt>${t}</dt><dd>${esc([x.texte||[x.image,x.son].filter(Boolean).join(" · "),x.edition,x.taille_go?go(x.taille_go):""].filter(Boolean).join(" · "))}</dd>`;
  /* pwa-suite-20261224 (vitrine, revue n° 5) : sur l'accueil, une ligne compacte par film ; le détail et la décision dans une feuille */
  CH=F;
  s.innerHTML=`<h2>À choisir<span class="n"> ${F.length}</span></h2>`
    +F.map((x,i)=>`${i===2?`<details class="rg-plus"><summary style="min-height:44px;display:flex;align-items:center;color:var(--laiton-txt,var(--laiton));cursor:pointer">Voir les ${F.length-2} autres</summary>`:""}<button type="button" class="rg-cl" data-choix-ouvrir="${i}"><span><b>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</b><small>${x.autre?"Remux ou "+esc(x.autre.edition||"autre édition")+" : à toi de trancher":"Une autre version existe : à toi de trancher"}</small></span>${IC("chevron-right")}</button>`).join("")+(F.length>2?"</details>":"");
}
let CH=[];
/* carte d'un film « À choisir » : dans regarder_feuille.js (28/12), avec la feuille ; touchée avant son arrivée, le geste est rejoué (bouchons.js). */
function carteChoix(x,dansFeuille){return window.regarderCarteChoix(x,dansFeuille)}

document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-choix-ouvrir]");if(!b||!window.designFeuille)return;
  if(typeof window.regarderCarteChoix!=="function"){(window.journalAppui&&window.journalAppui("regarder.js : commande absente"),msg("Cette commande n'a pas pu se charger : recharge la page puis réessaie.","err"));return}   /* 29/12 : plus d'appui muet */
  const x=CH[+b.dataset.choixOuvrir];if(!x)return;
  const dl=window.designFeuille("rg-choix","À choisir");const c=dl.querySelector(".d-feuille-c");
  c.innerHTML=carteChoix(x)+(x.tmdb?`<button type="button" class="rg-cl" data-choix-fiche="${+x.tmdb}"><span><b>Voir la fiche du film</b><small>Toutes les versions, « Regarder »</small></span>${IC("chevron-right")}</button>`:"");
  if(!dl.open)dl.showModal();
});
/* boutons des feuilles « À choisir » et « Versions et qualité » (data-choix, data-choix-fiche) : dans regarder_feuille.js (28/12), qui pose ces boutons. */
setTimeout(choix,1500);

/* pwa-suite-20261224 : « Vient de sortir » (/w/vient-de-sortir, fichier nouveautes.json préparé par la station) : ce qui est réellement paru,
   d'abord ce que tu attends, puis ce qui te ressemble. Aucun nom de site à l'écran : « paru », « en français », « prenable ». Rien sans fichier.
   vient-de-sortir (26/12, demande jmorin) : cartes compactes (titre, UNE ligne d'état, UNE ligne de repères en mots fournie par la station),
   jamais de nom de sortie ni de groupe ; toute la carte ouvre la fiche (même geste qu'avant) ; « annoncé » et « rien n'est pris sans ton choix »
   dits une seule fois derrière le (i) du rayon ; le rayon n'est réécrit que si son contenu change. */
const RAISON={attendu:"Tu l'attends","ma-liste":"Dans Ma liste",saga:"Suite d'une saga que tu as",suivi:"Série que tu suis",gouts:"Te ressemble"};
let VS=[],VS_SIG="";
const VS_BRUT=/(?:^|[\s.])(?:\d{3,4}p|x26[45]|h\s?26[45]|web-?dl|webrip|blu-?ray|repack|ddp\d*|truehd)(?:[\s.]|$)|\S-[A-Za-z0-9]{2,}$/i;   /* filet : une ancienne réponse ne montre rien de brut */
const vsEtat=x=>{const r=x.gain_txt||(x.pourquoi||[]).map(r=>RAISON[r]||r).filter(Boolean).slice(0,2).join(" · ");
  return [r,x.tres_demande?(r?"très demandé":"Très demandé"):""].filter(Boolean).join(" · ")};
const vsQuoi=x=>x.genre==="tv"||x.saison?`Saison ${esc(x.saison||"")}${x.saison_complete?" complète":x.episodes?" · "+esc(Array.isArray(x.episodes)?x.episodes.length:x.episodes)+" épisode"+((Array.isArray(x.episodes)?x.episodes.length:+x.episodes)>1?"s":""):""}`:(x.annee?esc(x.annee):"");
const vsReperes=x=>(Array.isArray(x.reperes)?x.reperes:[]).filter(v=>typeof v==="string"&&v&&!VS_BRUT.test(v)).slice(0,4).join(" · ");
async function vient(){
  const acc=document.getElementById("vue-accueil");if(!acc)return;
  let s=document.getElementById("s-vient");
  if(enf()){if(s)s.remove();VS_SIG="";return}
  let d=null;try{const r=await fetch("/w/vient-de-sortir",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  if(!d||!d.ok){if(s)return;VS=[];return}   /* station muette : on garde ce qui est affiché */
  const l=d.elements||[];
  if(!l.length){if(s)s.remove();VS=[];VS_SIG="";return}
  const carte=(x,i)=>{const quoi=vsQuoi(x),et=vsEtat(x),q=vsReperes(x),ouvrable=x.tmdb&&x.genre!=="tv";
    const corps=`<span><b>${esc(x.titre)}${quoi?` <small class="vs-an">${quoi}</small>`:""}</b>${et?`<small class="vs-et">${esc(et)}</small>`:""}${q?`<small>${esc(q)}</small>`:""}</span>`;
    return ouvrable?`<button type="button" class="rg-cl vs-c" data-vient="${i}" aria-label="${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""} : ouvrir la fiche">${corps}${IC("chevron-right")}</button>`
      :`<div class="rg-cl vs-c">${corps}</div>`};
  const html=`<h2>Vient de sortir<span class="n">${l.length}</span></h2><p class="vs-sous">Rien n'est pris sans ton choix.</p>`
    +l.map((x,i)=>(i===3?`<details class="rg-plus"><summary style="min-height:44px;display:flex;align-items:center;color:var(--laiton);cursor:pointer">Voir les ${l.length-3} autres</summary>`:"")+carte(x,i)).join("")+(l.length>3?"</details>":"");
  VS=l;
  if(s&&html===VS_SIG)return;   /* leçon du 25/12 : rien n'est réécrit si le contenu n'a pas changé */
  if(!s){s=document.createElement("section");s.id="s-vient";const ap=[document.getElementById("s-choisir"),document.getElementById("s-encours")].find(x=>x&&acc.contains(x));if(ap)ap.after(s);else acc.prepend(s)}
  const ouvert=!!s.querySelector("details.rg-plus[open]");
  s.innerHTML=html;VS_SIG=html;
  /* l'accueil masque le (i) des titres de rangée (revue design 14) : celui du rayon suit la ligne sous le titre */
  const ps=s.querySelector(".vs-sous"),A=ps&&typeof window.designAide==="function"&&window.designAide(ps,"Réellement paru ces 7 derniers jours, d'abord ce que tu attends. Touche une sortie pour ouvrir sa fiche et choisir. La qualité indiquée est celle annoncée d'après la description de la sortie ; elle est vérifiée à l'arrivée.","À propos de « Vient de sortir »");
  if(A){ps.appendChild(A.bouton);ps.after(A.bulle)}
  if(ouvert){const dt=s.querySelector("details.rg-plus");if(dt)dt.open=true}
}
window.__vdsRelance=vient;
document.addEventListener("click",ev=>{const b=ev.target.closest("[data-vient]");if(!b)return;const x=VS[+b.dataset.vient];
  if(x&&typeof ouvrirFiche==="function")ouvrirFiche({type:"movie",tmdb:+x.tmdb,titre:x.titre,annee:x.annee,_m:"vient"})});
setTimeout(vient,1700);

/* ---------- lot 1 : lien de streaming périmé d'une SAISON, avec « Garder la saison sur le disque » (clé saison:… de la veille des liens) ---------- */
const cg=window.carteGarder;
if(typeof cg==="function")window.carteGarder=function(el,o,d){
  cg.apply(this,arguments);
  try{if(!o||o.type!=="tv"||!d||d.saison==null||d.refuse||enf())return;alerteSaison(el,o,d.saison)}catch(e){}
};
async function alerteSaison(el,o,saison){
  const v=await fetch(`/w/regarder/versions?type=tv&tmdb=${encodeURIComponent(o.tmdb)}&saison=${encodeURIComponent(saison)}`,{credentials:"same-origin"})
    .then(r=>r.ok?r.json():null).catch(()=>null);
  const z=el&&el.querySelector(".saisons");if(!z)return;
  let al=el.querySelector(".rg-lien-saison");
  const L=v&&v.ok&&v.lien;const mort=L&&(L.etat==="a-renouveler"||L.etat==="introuvable");
  if(!mort){if(al)al.remove();return}
  if(!al){al=document.createElement("div");al.className="rg-alerte rg-lien-saison";al.setAttribute("role","status");z.insertAdjacentElement("afterend",al)}
  const p=L.proposition||{};
  const n=v.episodes_morts?` (${v.episodes_morts} épisode${v.episodes_morts>1?"s":""} sur ${v.episodes})`:"";
  al.innerHTML=`<b>${L.etat==="introuvable"?"Le lien de streaming de la saison "+saison+" est perdu":"Le lien de streaming de la saison "+saison+" est à renouveler"}${esc(n)}</b>${esc(L.message||"La station s'en occupe toute seule.")}`
    +(p.possible!==false?`<div class="rg-acts" style="margin:10px 0 0"><button type="button" data-rg-garder-saison>${IC("hard-drive")}<span>Garder la saison ${saison} sur le disque<small>${esc(p.texte||"La station vérifie la place avant de copier")}${p.besoin_go!=null?" · prend "+go(p.besoin_go):""}${p.reste_apres_go!=null?" · il restera "+go(p.reste_apres_go):""}</small></span></button></div>`
      :(p.texte?`<br>${esc(p.texte)} (place insuffisante pour l'instant)`:""));
  const bg=al.querySelector("[data-rg-garder-saison]");
  if(bg)bg.onclick=async()=>{
    const t=[p.besoin_go!=null?"Place prise : "+go(p.besoin_go)+(p.disque?" sur le disque "+p.disque:"")+".":"",p.reste_apres_go!=null?"Il restera "+go(p.reste_apres_go)+".":"",
      "Copie à l'identique, vérifiée ; la saison ne dépendra plus du lien de streaming."].filter(Boolean).join("\n");
    if(!await window.confirmerFeuille("Garder la saison "+saison+" sur le disque",t,"Garder"))return;
    bg.disabled=true;
    try{const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
        body:JSON.stringify({type:"tv",tmdb:+o.tmdb,saison:+saison,action:"garder",profil:typeof profil==="string"?profil:"parent",origine:"8480"})});
      const d=await r.json().catch(()=>({}));if(typeof msg==="function")msg(d.message||(d.ok?"Copie demandée : elle se fera à un moment calme.":"La copie n'a pas pu être demandée pour l'instant."));
    }catch(e){if(typeof msg==="function")msg("La station ne répond pas : réessaie dans un moment.")}
    bg.disabled=false;
  };
}

/* ---------- moonlight-page-20261228 (W4, idée du skin Moonlight réécrite) : « D'après le nom du fichier : IMAX · Non censuré » ----------
   Film possédé, profil adulte : les libellés d'édition que la phrase « édition · langue » ne dit pas encore (regarder.montages_nom, /w/fiche
   reperes.montages). Une ligne sous cette phrase (le bloc « Ton fichier » de fiche_claire.js vient se placer juste après elle). Affichage seul. */
function montagesTxt(o){
  const R=o&&o.type==="movie"&&o.code==="bib"&&o.reperes||{};
  const L=(Array.isArray(R.montages)?R.montages:[]).filter(x=>typeof x==="string"&&x&&x.length<40).slice(0,4);
  return L.length?"D'après le nom du fichier : "+L.join(" · "):"";
}
window.montagesTxt=montagesTxt;   /* essais (node) */
function poserMontages(o){
  const ex=document.getElementById("f-montages");
  const t=enf()?"":montagesTxt(o),ti=$("#fiche[open] #f-titre"),col=ti&&ti.parentNode;
  if(!t||!col){if(ex)ex.remove();return}
  if(ex&&ex.parentNode===col&&ex.dataset.k===o.type+":"+o.tmdb){if(ex.textContent!==t)ex.textContent=t;return}
  if(ex)ex.remove();
  const p=document.createElement("p");p.className="meta rg-mont";p.id="f-montages";p.dataset.k=o.type+":"+o.tmdb;p.textContent=t;
  const ap=col.querySelector(":scope>#f-edlang")||[...col.querySelectorAll(":scope>.meta")].pop();
  if(ap)ap.after(p);else col.appendChild(p);
}
{const prev=window.apresFiche;window.apresFiche=o=>{if(prev)prev(o);try{poserMontages(o)}catch(e){}}}

})();
