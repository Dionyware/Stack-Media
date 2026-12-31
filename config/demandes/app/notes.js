/* notes.js : notes personnelles, statut « gardé / en streaming / supprimé » et page « Gardés / supprimés récemment » (22/12/2026, chantier notes-20261222 ;
   module serveur notes.py). Chargé après options.js, tv.js, garder.js et assistant.js ; réutilise $, esc, j, msg, ic, profil, garder, CARTES, ouvrirFiche.
   - Fiche : pastille de statut + trois boutons « Je n'aime pas / J'aime / J'adore » (appui sur le niveau actif = retirer la note).
   - Accueil : rangée « À noter » (titres vus récemment, pas encore notés).
   - Page « Gardés » : supprimés récemment, gardés récemment, dernières notes ; en grille d'affiches à un seul repère (vague 3, lot 14) :
     un toucher ouvre la fiche, où se trouve « Le remettre » (en gris : l'action dorée reste celle de la fiche).
   Aucune suppression ici : « Le remettre » passe par le « Demander » habituel ; « Garder sur le disque » reste une suggestion confirmée. */
"use strict";
(function(){
const SPRITE=`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-thumbs-up" viewBox="0 0 24 24"><path d="M7 10v12"/><path d="M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"/></symbol>
<symbol id="i-thumbs-down" viewBox="0 0 24 24"><path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/></symbol>
<symbol id="i-heart" viewBox="0 0 24 24"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></symbol>
<symbol id="i-cloud" viewBox="0 0 24 24"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></symbol>
<symbol id="i-archive-x" viewBox="0 0 24 24"><rect width="20" height="5" x="2" y="3" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="m9.5 12.5 5 5"/><path d="m14.5 12.5-5 5"/></symbol>
</svg>`;
document.body.insertAdjacentHTML("afterbegin",SPRITE);
const css=`
.nt-bloc{margin:10px 0 2px;display:flex;flex-direction:column;gap:8px}
.nt-stat{display:inline-flex;align-items:center;gap:6px;align-self:flex-start;padding:4px 11px;border-radius:999px;font-size:14px;font-weight:600;border:1px solid transparent}
.nt-stat svg{width:15px;height:15px}
.nt-stat.garde,.nt-stat.partiel{background:var(--b-ok);color:var(--ok);border-color:#6fcf9744}
.nt-stat.streaming{background:var(--b-info);color:var(--info);border-color:#D4A54A55}
.nt-stat.supprime{background:var(--b-orange);color:#ffc999;border-color:#e8903d55}
.nt-stat.demande{background:var(--b-gris);color:var(--dim)}
.nt-det{font-size:12px;color:var(--dim);margin:-2px 0 0;line-height:1.35}
.nt-rang{display:flex;gap:6px;flex-wrap:wrap}
.nt-rang button,.nt-tuile .nt-rang button{display:inline-flex;align-items:center;gap:6px;min-height:44px;padding:7px 12px;border-radius:999px;font-size:14px;background:transparent;border:1px solid var(--line);color:var(--txt)}
.nt-rang button svg{width:18px;height:18px}
.nt-bloc .nt-rang{flex-wrap:nowrap;gap:6px}
.nt-bloc .nt-rang button{flex:1 1 0;min-width:0;flex-direction:column;gap:3px;padding:7px 4px;border-radius:14px;font-size:12px;line-height:1.15;text-align:center;justify-content:center}
.nt-tuile .nt-l{display:none}
.nt-rang button[aria-pressed="true"]{background:var(--accent);color:var(--accent-txt);border-color:var(--accent);font-weight:700}
.nt-rang button[aria-pressed="true"][data-n="aime_pas"]{background:var(--b-orange);color:var(--orange);border-color:var(--orange)}
.nt-sugg{background:var(--card2);border:1px solid var(--accent);border-radius:12px;padding:10px 12px;font-size:14px;display:flex;flex-direction:column;gap:8px}
.nt-sugg .bt{display:flex;gap:8px;flex-wrap:wrap}
.nt-sugg{scroll-margin-bottom:calc(var(--nav-h,60px) + 96px + env(safe-area-inset-bottom))}@media(min-width:900px){.nt-sugg{scroll-margin-bottom:110px}}   /* correctif-plus-tard (27/12) : jamais sous le message « Annuler » du bas */
.nt-sugg button,.nt-bloc>button{min-height:44px;border-radius:10px}
.nt-bloc.bloc{gap:8px;margin:10px 0}.nt-bloc.bloc h4{margin:0}
@media(min-width:601px){.nt-bloc.bloc .nt-rang button{flex-direction:row;gap:8px;font-size:14px;padding:8px 6px}}
#l-anoter.rangee{grid-auto-columns:160px}
@media(max-width:699px){#l-anoter.rangee{grid-auto-columns:160px!important}}   /* vague3-audit : à 30vw (design.js) les trois boutons de note faisaient 30 px de large */
.nt-tuile{display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;min-width:0}
.nt-tuile .vis{position:relative;aspect-ratio:2/3;background:var(--bg2);border:0;padding:0;margin:0;cursor:pointer;display:block;width:100%;border-radius:0}
.nt-tuile .vis img{width:100%;height:100%;object-fit:cover;display:block}
.nt-tuile .sansimg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:10px;color:var(--dim);font-size:14px;text-align:center}
.nt-tuile .txt{padding:8px 10px 4px}
.nt-tuile .t{font-size:14px;margin:0;font-weight:600;line-height:1.25}
.nt-tuile .m{font-size:12px;color:var(--dim)}
.nt-tuile .nt-rang{padding:2px 8px 10px;gap:4px;flex-wrap:nowrap;justify-content:space-between}
.nt-tuile .nt-rang button{padding:0;min-height:44px;min-width:0;flex:1;justify-content:center;border-radius:12px}
.nt-tuile .nt-rang button svg{width:20px;height:20px}
.nt-liste{display:flex;flex-direction:column;gap:10px}
.nt-ligne{display:grid;grid-template-columns:64px 1fr;gap:12px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px;align-items:start}
.nt-ligne .aff{width:64px;aspect-ratio:2/3;border-radius:8px;object-fit:cover;background:var(--bg2);display:block;border:0;padding:0}
.nt-ligne .aff .sansimg{display:grid;place-items:center;height:100%;font-size:12px;color:var(--dim);padding:3px;text-align:center}
.nt-ligne h3{margin:0;font-size:16px;line-height:1.25}
.nt-ligne h3 span{color:var(--dim);font-weight:400}
.nt-ligne .q{font-size:14px;color:var(--dim);margin:3px 0 6px}
.nt-ligne .bt{display:flex;gap:6px;flex-wrap:wrap}
.nt-ligne .bt button{min-height:44px;padding:6px 12px;font-size:14px}
.nt-regle{font-size:14px;color:var(--dim);border-left:3px solid var(--accent);padding:4px 10px;margin:4px 0 14px}
/* vague 3, lot 14 : Gardés en grille d'affiches (revue design n° 16 et 18), un seul repère neutre par affiche, explications derrière (i) */
.g-grille{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:16px 10px;margin:8px 0 0;padding:0;list-style:none}
.g-grille>li{margin:0;padding:0;min-width:0}
@media(min-width:900px){.g-grille{grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:20px 14px}}
.g-t{display:block;width:100%;padding:0;margin:0;border:0;background:none;color:inherit;text-align:left;font:inherit;cursor:pointer;min-height:44px}
.g-t .g-a{position:relative;display:block;aspect-ratio:2/3;border-radius:8px;overflow:hidden;background:var(--s2,var(--card2))}
.g-t .g-a img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.g-t .g-a .sansimg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:8px;color:var(--t2,var(--dim));font-size:12px;text-align:center}
.g-t .g-r{position:absolute;left:6px;top:6px;max-width:calc(100% - 12px);padding:3px 8px;border-radius:999px;background:rgba(0,0,0,.72);color:#F2EEE6;font-size:12px;font-weight:600;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.g-t .g-n{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;margin-top:6px;font-size:14px;font-weight:600;line-height:1.25;color:var(--t1,var(--txt))}
.g-t .g-s{display:block;margin-top:2px;font-size:12px;color:var(--t2,var(--dim));white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#vue-gardes .g-sec>h2{display:flex;align-items:center;gap:4px}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

const NIV=[{k:"aime_pas",i:"thumbs-down",l:"Je n'aime pas",c:"Pas aimé"},{k:"aime",i:"thumbs-up",l:"J'aime",c:"Aimé"},{k:"adore",i:"heart",l:"J'adore",c:"Adoré"}];
const ICST={garde:"hard-drive",partiel:"hard-drive",streaming:"cloud",supprime:"archive-x",demande:"hourglass"};
const post=async(url,corps)=>{
  try{
    const r=await fetch(url,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});
    return await r.json();
  }catch(e){return {ok:false,message:"Échec : la station ne répond pas."}}
};
const nivActif=n=>n?(n.etoiles<=2?"aime_pas":n.etoiles>=5?"adore":n.etoiles===4?"aime":"moyen"):"";
const rangee=(actif,k)=>`<div class="nt-rang" role="group" aria-label="Ta note">${NIV.map(x=>`<button type="button" data-n="${x.k}" data-nk="${k||""}" aria-pressed="${actif===x.k}" title="${x.l}" aria-label="${x.l}">${ic(x.i)}<span class="nt-l">${x.l}</span></button>`).join("")}</div>`;
const pastille=s=>s&&s.texte&&s.code!=="absent"?`<span class="nt-stat ${esc(s.code)}">${ic(ICST[s.code]||"info")} ${esc(s.texte)}</span>`:"";

/* ---------- fiche ---------- */
let FICHE=null;
async function rendreFiche(o){
  FICHE=null;
  const zone=document.querySelector("#f-corps .fiche-in > div");if(!zone||!o||!o.tmdb||(o.type!=="movie"&&o.type!=="tv"))return;
  const fn=window.ficheN;   // pwa-bugs-20261222 : la note d'une fiche précédente (réponse en retard) ne s'affiche plus dans la nouvelle
  let d;try{d=await j(`/w/note?type=${o.type}&tmdb=${o.tmdb}&profil=${profil}`)}catch(e){return}
  if(!$("#fiche").open||fn!==window.ficheN||!zone.isConnected)return;
  FICHE={o,d};
  const s=d.statut||{};
  /* lot 6 (22/12) : le statut (et « Le remettre ») reste sous le titre ; la notation passe sous les actions Regarder / Télécharger
     pour que l'action principale soit visible sans défiler */
  ["nt-statut","nt-bloc"].forEach(id=>{const x=document.getElementById(id);if(x)x.remove()});
  const st=document.createElement("div");st.className="nt-bloc nt-statut";st.id="nt-statut";
  st.innerHTML=`${pastille(s)}${s.detail&&s.code!=="absent"?`<p class="nt-det">${esc(s.detail)}</p>`:""}`
    +(s.remettre&&profil!=="enfants"?`<button type="button" data-nt="remettre">${ic("rotate-ccw")} Le remettre</button>`:"");   /* lot 14 : en gris, l'action dorée reste celle de la fiche */
  if(st.innerHTML)zone.appendChild(st);
  const b=document.createElement("div");b.className="nt-bloc bloc";b.id="nt-bloc";
  b.innerHTML=`<h4>Ta note</h4>${rangee(nivActif(d.note))}`;
  placerNote(b);
  if(d.note&&d.note.etoiles>=5&&s.garder_possible)suggestion(b,s);
}
function placerNote(b){
  const txt=document.querySelector("#f-corps .fiche-txt");if(!txt)return;
  const ref=txt.querySelector(":scope > .f-resume")||document.getElementById("f-options");   // après le résumé, sinon après les actions
  if(ref&&ref.parentNode===txt)ref.after(b);else txt.insertBefore(b,txt.firstChild);
}
/* correctif-plus-tard (27/12) : « Plus tard » est retenu 30 jours par titre (avant : la suggestion revenait à chaque rendu de la fiche) ;
   un nouveau « J'adore » touché exprès la repropose. Clé locale nt-plus-tard:type:tmdb (aucune donnée envoyée). */
const PTK=o=>o&&o.tmdb?"nt-plus-tard:"+o.type+":"+(+o.tmdb):"";
const PT_JOURS=30;
function plusTard(o){try{const t=+localStorage.getItem(PTK(o));return t>0&&Date.now()-t<PT_JOURS*864e5}catch(e){return false}}
function plusTardPoser(o,oui){const k=PTK(o);if(!k)return;try{if(oui)localStorage.setItem(k,String(Date.now()));else localStorage.removeItem(k)}catch(e){}}
function suggestion(b,s,montrer){
  if(b.querySelector(".nt-sugg")||profil==="enfants"||(FICHE&&plusTard(FICHE.o)))return;
  const c=document.createElement("div");c.className="nt-sugg";
  c.innerHTML=`<div>${ic("heart","l")} Tu as adoré : veux-tu le garder sur le disque ? C'est une suggestion, rien n'est copié sans ton accord.</div><div class="bt"><button type="button" class="prim" data-nt="garder">${ic("hard-drive")} Garder sur le disque</button><button type="button" data-nt="non">Plus tard</button></div>`;
  b.appendChild(c);
  if(montrer)c.scrollIntoView({block:"nearest",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"});   /* après un toucher : visible au-dessus du message du bas */
}
async function noter(o,niveau,btn,apres){
  const avantVu=FICHE&&FICHE.o===o?nivActif(FICHE.d.note)||"aucune":"aucune";   // pwa-vus-20261222 : note d'avant, pour « Annuler » (vus.js)
  if(btn)btn.disabled=true;
  const d=await post("/w/noter",{type:o.type,tmdb:+o.tmdb,niveau,titre:o.titre||"",annee:o.annee||null,profil});
  if(btn)btn.disabled=false;
  msg(d.message||"Fait.",d.ok===false?"err":"ok");
  if(d.ok&&apres)apres(d);
  if(d.ok&&window.apresNote)window.apresNote(o,niveau,avantVu,d);   // pwa-vus-20261222 : « Annuler » quelques secondes
  return d;
}
/* pwa-suite-20261224 (lot 5) : réglage « Mes favoris sur le disque » (facon.js) : « J'adore » sur un film le garde sur le disque, sans nouvelle question */
async function garderFavori(o){
  const r=await post("/w/garder-local",{type:"movie",tmdb:+o.tmdb,action:"garder",profil:"parent",origine:"8480"});
  msg(r.ok===false?(r.message||r.erreur||"Pas gardé sur le disque pour l'instant."):"Adoré : gardé sur le disque (ta façon de regarder).",r.ok===false?"err":"ok");
  if(r.ok&&window.garderSuivre)window.garderSuivre(o);   /* correctif-garder-suivi : sans effet si la fiche de ce film n'est pas ouverte */
}
document.addEventListener("click",async e=>{
  const bn=e.target.closest("button[data-n]");
  if(bn&&!FICHE&&bn.closest("#nt-bloc")){(window.journalAppui&&window.journalAppui("notes.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"));return}   /* 29/12 : plus d'appui muet */
  if(bn&&FICHE&&bn.closest("#nt-bloc")){
    const o=FICHE.o,cur=nivActif(FICHE.d.note),niv=bn.dataset.n===cur?"aucune":bn.dataset.n;
    const d=await noter(o,niv,bn,r=>{
      FICHE.d.note=r.note&&r.note.etoiles?r.note:null;FICHE.d.statut=r.statut||FICHE.d.statut;
      const b=document.getElementById("nt-bloc");b.querySelectorAll("button[data-n]").forEach(x=>x.setAttribute("aria-pressed",String(x.dataset.n===nivActif(FICHE.d.note))));
      const sg=b.querySelector(".nt-sugg");if(sg)sg.remove();
      if(r.proposer_garder){if(o.type==='movie'&&window.faconFavoris&&window.faconFavoris())garderFavori(o);else{plusTardPoser(o,false);suggestion(b,FICHE.d.statut,true)}}   // lot 5 : « Mes favoris sur le disque »
      chargerANoter();
    });
    return;
  }
  const t=e.target.closest("button[data-nt]");if(!t)return;
  const a=t.dataset.nt;
  if(a==="non"){
    const s=t.closest(".nt-sugg");if(s)s.remove();
    const o=FICHE&&FICHE.o;if(!o)return;
    plusTardPoser(o,true);
    const txt="D'accord : plus proposé pour ce titre pendant un mois.";
    if(window.annulable)window.annulable(txt,()=>{plusTardPoser(o,false);const b=document.getElementById("nt-bloc");if(b&&FICHE&&FICHE.o===o)suggestion(b,FICHE.d.statut,true)});else msg(txt,"ok");   /* dans la fiche (#msg reste derrière la fenêtre) */
    return}
  if(a==="garder"){
    const o=FICHE&&FICHE.o;if(!o){(window.journalAppui&&window.journalAppui("notes.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"));return}   /* 29/12 : plus d'appui muet */
    if(o.type==="tv"){const c=document.getElementById("o-garder");if(c){c.scrollIntoView({behavior:"smooth",block:"center"});c.style.outline="2px solid var(--accent)";setTimeout(()=>c.style.outline="",2500)}else msg("Ouvre la carte « Garder sur le disque » de la saison dans la fiche.");return}
    if(!await confirmerPage(`Garder « ${o.titre||"ce film"} » sur le disque ?\nCopie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé.`))return;
    t.disabled=true;
    const d=await post("/w/garder-local",{type:"movie",tmdb:+o.tmdb,action:"garder",profil:"parent",origine:"8480"});
    msg(d.message||d.erreur||(d.ok?"Demandé.":"Refusé."),d.ok===false?"err":"ok");if(!d.ok)t.disabled=false;   /* 29/12 : refus ou échec -> le bouton se réarme */
    if(d.ok&&window.garderSuivre)window.garderSuivre(o);   /* correctif-garder-suivi (27/12) : la fiche ouverte suit la copie (barre, %, temps restant) */
    return;
  }
  if(a==="remettre"){
    if(!t.dataset.m&&!FICHE){(window.journalAppui&&window.journalAppui("notes.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"));return}   /* 29/12 : plus d'appui muet */
    const o=t.dataset.m?{type:t.dataset.t,tmdb:t.dataset.m,titre:t.dataset.titre}:(FICHE&&FICHE.o);if(!o)return;   /* lot 14 : un bouton qui porte son titre ne prend jamais la dernière fiche ouverte */
    await remettre(o,t);
  }
});
async function remettre(o,btn){
  if(!await confirmerPage(`Remettre « ${o.titre||"ce titre"} » dans la médiathèque ?\nLe titre est redemandé (règles de langue de la maison) ; la corbeille n'est pas restaurée.`))return;
  if(btn)btn.disabled=true;
  const d=await post("/w/action",{action:"demander",type:o.type,tmdb:+o.tmdb,profil});
  msg(d.message||"Fait.",d.ok===false?"err":"ok");
  if(btn)btn.disabled=false;
  if(d.ok){const f=document.getElementById("nt-bloc");if(f&&FICHE)rendreFiche(FICHE.o);if($("#vue-gardes")&&!$("#vue-gardes").hidden)setTimeout(chargerGardes,1500)}
}
const prev=window.apresFiche;
window.apresFiche=o=>{if(prev)prev(o);rendreFiche(o)};

/* ---------- rangée « À noter » (accueil) ---------- */
let ANOTER=[];
function creerRangee(){
  if(document.getElementById("s-anoter"))return;
  const ref=document.getElementById("s-pourtoi");if(!ref)return;
  const s=document.createElement("section");s.id="s-anoter";s.className="masque";
  s.innerHTML=`<h2>À noter<span class="n" id="c-anoter"></span></h2><p class="sous">Vus récemment : un geste pour améliorer « Pour toi ». La note est aussi envoyée à la télé.</p><div class="rangee" id="l-anoter"></div>`;
  ref.parentNode.insertBefore(s,ref);
}
function tuileNote(o){
  const k=garder(Object.assign({},o,{_m:"anoter"}));
  const img=urlOk(o.poster)?`<img src="${esc(o.poster)}" alt="" loading="lazy" decoding="async">`:`<span class="sansimg">${esc(o.titre)}</span>`;
  return `<article class="nt-tuile"><button type="button" class="vis" data-a="fiche" data-k="${k}" aria-label="${esc(o.titre)} : ouvrir la fiche">${img}</button>
    <div class="txt"><h3 class="t">${esc(o.titre)}${o.annee?` <span class="m">(${+o.annee})</span>`:""}</h3><div class="m">${o.type==="tv"?"Série":"Film"} · vu le ${esc(o.vu_le||"")}</div></div>
    ${rangee("",k)}</article>`;
}
async function chargerANoter(){
  creerRangee();
  let d;try{d=await j(`/w/a-noter?profil=${profil}`)}catch(e){return}
  ANOTER=d.items||[];
  const s=document.getElementById("s-anoter");if(!s)return;
  s.classList.toggle("masque",!ANOTER.length);
  document.getElementById("c-anoter").textContent=ANOTER.length?" "+ANOTER.length:"";
  document.getElementById("l-anoter").innerHTML=ANOTER.map(tuileNote).join("");
}
document.addEventListener("click",async e=>{
  const b=e.target.closest(".nt-tuile button[data-n]");if(!b)return;
  const o=CARTES.get(b.dataset.nk);if(!o)return;
  const d=await noter(o,b.dataset.n,b,()=>{});
  if(d.ok){
    const t=b.closest(".nt-tuile");t.style.transition="opacity .25s";t.style.opacity=".35";
    setTimeout(()=>{ANOTER=ANOTER.filter(x=>!(x.type===o.type&&+x.tmdb===+o.tmdb));t.remove();const n=ANOTER.length;document.getElementById("c-anoter").textContent=n?" "+n:"";if(!n)document.getElementById("s-anoter").classList.add("masque")},350);
    if(d.proposer_garder&&profil!=="enfants"&&o.type==="movie"&&window.faconFavoris&&window.faconFavoris())garderFavori(o);   // lot 5
    else if(d.proposer_garder&&profil!=="enfants"&&await confirmerPage(`Tu as adoré « ${o.titre} ».\nLe garder sur le disque ? (copie à l'identique, rien n'est supprimé)`)){
      const r=await post("/w/garder-local",{type:o.type,tmdb:+o.tmdb,action:"garder",profil:"parent",origine:"8480"});
      msg(r.message||r.erreur||"Demandé.",r.ok===false?"err":"ok");
    }
  }
});

/* ---------- page « Gardés / supprimés récemment » (vague 3, lot 14 : grille d'affiches) ---------- */
/* repère unique d'une affiche : fonction pure (essai : scripts/tests/pwa-gardes-bilan-20261226-tests.py) */
function repereGarde(o,mode){
  if(mode==="supprime")return "Supprimé";   /* la date ouvre la ligne sous le titre (« le 24/12 · … ») : le repère tient sur une affiche de 104 px */
  if(mode==="garde")return o.en_cours?"En cours de copie":"Sur le disque";
  return o.libelle||"";
}
function tuile(o,mode){
  const k=garder(Object.assign({},o,{_m:"gardes"})),r=repereGarde(o,mode);
  const img=urlOk(o.poster)?`<img src="${esc(o.poster)}" alt="" loading="lazy" decoding="async">`:`<span class="sansimg">${esc(o.titre)}</span>`;
  const sous=mode==="note"?"le "+(o.jour||""):mode==="supprime"?["le "+(o.jour||""),o.raison].filter(Boolean).join(" · "):(o.raison||"");
  return `<li><button type="button" class="g-t" data-a="fiche" data-k="${k}" aria-label="${esc(o.titre)}${o.annee?" ("+(+o.annee)+")":""} : ${esc(r)}${sous?". "+esc(sous):""}. Ouvrir la fiche"><span class="g-a">${img}${r?`<span class="g-r">${esc(r)}</span>`:""}</span><span class="g-n">${esc(o.titre)}</span>${sous?`<span class="g-s">${esc(sous)}</span>`:""}</button></li>`;
}
const aideG=(id,lib,txt)=>`<button type="button" class="d-aide" data-g-aide="${id}" aria-expanded="false" aria-controls="${id}" aria-label="${esc(lib)}">${ic("info")}</button>`;
async function chargerGardes(){
  const v=document.getElementById("vue-gardes");if(!v)return;
  if(!v.dataset.pret){v.innerHTML=`<section><h2>Gardés / supprimés récemment<span id="g-regle-i"></span></h2><p class="d-bulle" id="g-regle" hidden></p><div id="g-corps"><p class="vide">Chargement…</p></div></section>`;v.dataset.pret="1"}
  let d;try{d=await j(`/w/gardes-supprimes?profil=${profil}`)}catch(e){document.getElementById("g-corps").innerHTML=`<p class="vide">Indisponible pour l'instant.</p>`;return}
  const rg=document.getElementById("g-regle"),ri=document.getElementById("g-regle-i");
  if(rg&&rg.textContent!==(d.regle||""))rg.textContent=d.regle||"";
  if(ri)ri.innerHTML=d.regle?aideG("g-regle","À propos des suppressions"):"";
  const bloc=(id,t,sous,items,mode)=>items.length?`<section class="g-sec"><h2>${t}<span class="n"> ${items.length}</span>${aideG("g-b-"+id,"À propos de « "+t+" »")}</h2><p class="d-bulle" id="g-b-${id}" hidden>${sous}</p><ul class="g-grille" role="list">${items.map(x=>tuile(x,mode)).join("")}</ul></section>`:"";
  const h=bloc("sup","Supprimés récemment","Retirés à la main depuis la télé, la page ou le téléphone. Les fichiers restent 14 jours en corbeille. Pour remettre un titre : ouvre sa fiche, « Le remettre » redemande le titre.",d.supprimes||[],"supprime")
   +bloc("gar","Gardés sur le disque","Copiés à l'identique sur le disque de la station, ou protégés du ménage. Le disque de la maison n'est jamais vidé automatiquement. Pour garder un titre : ouvre sa fiche, « Garder sur le disque ».",d.gardes||[],"garde")
   +bloc("not","Tes dernières notes","Elles nourrissent « Pour toi » et l'assistant ; « Je n'aime pas » retire le titre des suggestions (jamais supprimé).",d.notes||[],"note");
  document.getElementById("g-corps").innerHTML=h||`<p class="vide">Rien de gardé, de supprimé ni de noté ces derniers temps. Pour garder un titre : ouvre sa fiche, « Garder sur le disque ».</p>`;
}
document.addEventListener("click",e=>{const a=e.target.closest("#vue-gardes [data-g-aide]");if(!a)return;const b=document.getElementById(a.dataset.gAide);if(!b)return;
  b.hidden=!b.hidden;a.setAttribute("aria-expanded",String(!b.hidden))});
window.chargerGardes=chargerGardes;
window.noterTitre=noter;
window.chargerANoter=chargerANoter;window.rendreNoteFiche=rendreFiche;   // pwa-vus-20261222 : rafraîchis par vus.js après « Annuler » / « Mes notes »

creerRangee();chargerANoter();
document.addEventListener("retour-app",()=>chargerANoter());   /* lot A 26/12 : retour au premier plan limité (page.html) */
document.querySelectorAll(".profils button").forEach(b=>b.addEventListener("click",()=>setTimeout(()=>{chargerANoter();const v=document.getElementById("vue-gardes");if(v)delete v.dataset.pret},400)));
if(typeof vueCour!=="undefined"&&vueCour==="gardes")chargerGardes();
})();
