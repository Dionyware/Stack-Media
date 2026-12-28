/* 26/12/2026 (demande de jmorin) : arrivée en cours sur la fiche, en direct. Données : GET /w/progression (progression.py, lecture seule de la file
   déjà gardée par la station ; aucune action, aucun nom de fichier ni de logiciel).
   - Film : un bloc « En route vers chez toi · 42 % », sa barre laiton et le temps restant ; puis « Prêt : il est chez toi » et la fiche se remet à jour.
   - Série : une ligne par saison qui arrive (« Saison 2 · 3 épisodes en route · 42 % », « 5 épisodes sur 10 arrivés ») ; toucher la ligne ouvre la saison ;
     dans la liste des épisodes (options.js), l'étape en mots et une petite barre sur chaque épisode en route ; « Arrivé » quand il est là.
   - Sondage léger : une lecture à l'ouverture de la fiche, puis toutes les 6 s tant qu'un élément est en route (20 à 30 s s'il attend ou s'il est
     bloqué), une minute de plus après une arrivée (le temps que la station le range) ; ARRÊT quand rien n'est en cours, fiche fermée, page cachée ou
     hors ligne (reprise au retour). Une seule requête à la fois, abandonnée après 15 s.
   - Leçon du 25/12 : rien n'est écrit dans la page si le contenu ne change pas (comparaison avant chaque écriture) ; aucun observateur.
   - Juste après « Demander » (26/12, suite) : options.js et design.js appellent window.progressionDemande(o, saisons) après un envoi réussi ;
     la fiche passe tout de suite, sans recharger, à « Demandé › Recherche d'une version… », puis à la barre dès que la file a le titre
     (lecture toutes les 6 s la première minute, 15 s jusqu'à 5 min, 30 s jusqu'à 15 min, puis arrêt). Aucune action nouvelle.
   Appelé par options.js après chaque rendu du bloc (window.progressionApres). Chargé avec les scripts « plus tard » ; tant qu'il ne l'est pas,
   options.js garde son ancien suivi. Profil Enfants : mêmes données filtrées que le reste (filtre commun). */
(function(){
"use strict";
const AT=(f,ms)=>window.minuteur?window.minuteur.poser(f,ms):setTimeout(f,ms),CT=h=>window.minuteur?window.minuteur.oter(h):clearTimeout(h);   /* vague 3, lot 8 : relectures sur le minuteur commun (minuteur.js, un tour toutes les 6 s) */
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=(n,t)=>`<svg class="ic" width="${t||16}" height="${t||16}" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const BARRE={route:1,import:1};
document.head.insertAdjacentHTML("beforeend",`<style id="pg-style">
#pg-bloc{display:grid;gap:8px;margin:12px 0 4px}
@media(max-width:899px){#pg-bloc{order:-4}}   /* téléphone : au-dessus du résumé (affiche.js range la fiche par « order ») ; PC : en tête de la colonne de gauche */
#pg-bloc>h3{margin:0;font-size:20px;font-weight:600}
#pg-bloc .pg-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
#pg-bloc>ul{list-style:none;margin:0;padding:0;display:grid;gap:8px}
#pg-bloc .pg-l,#pg-bloc .pg-s{display:grid;gap:6px;padding:12px 16px;background:var(--s1);border-radius:12px;color:var(--t1)}
#pg-bloc .pg-s{width:100%;min-height:56px;border:0;text-align:left;font:inherit;cursor:pointer;transition:background-color .2s cubic-bezier(.4,0,.2,1)}
#pg-bloc .pg-s:active{background-color:var(--s3);transition-duration:0s}
#pg-bloc .pg-l1{display:flex;align-items:baseline;gap:8px;margin:0;font-size:16px;font-weight:600}
#pg-bloc .pg-mot{flex:1;min-width:0;display:inline-flex;align-items:center;gap:6px;overflow-wrap:anywhere}
#pg-bloc .pg-mot .ic{flex:none;color:var(--laiton)}
#pg-bloc .pg-pc{flex:none;font-variant-numeric:tabular-nums;color:var(--laiton)}
#pg-bloc .pg-barre{display:block;height:6px;border-radius:3px;background:var(--s3);overflow:hidden}
#pg-bloc .pg-barre>i,.ep .tt .pg-ep .pg-b>i{display:block;height:100%;border-radius:inherit;background:var(--laiton);transition:width .6s cubic-bezier(.4,0,.2,1)}
#pg-bloc .pg-l2{margin:0;font-size:14px;font-weight:400;color:var(--t2);font-variant-numeric:tabular-nums}
.ep .tt .pg-ep{display:flex;align-items:center;gap:8px;margin-top:2px;font-size:12px;color:var(--t1)}
.ep .tt .pg-ep .pg-m{font-weight:600;color:var(--t1);font-size:12px}
.ep .tt .pg-ep .pg-b{flex:0 0 64px;height:4px;border-radius:2px;background:var(--s3);overflow:hidden}
.ep .tt .pg-ep .pg-b[hidden]{display:none}
.ep.pg-a .tt>span:not(.pg-ep){display:none}
@media(prefers-reduced-motion:reduce){#pg-bloc .pg-barre>i,.ep .tt .pg-ep .pg-b>i,#pg-bloc .pg-s{transition:none}}
</style>`);

let S=neuf("");
function neuf(cle){return {cle,o:null,d:null,r:null,t:null,ctl:null,vus:new Set(),arrives:new Set(),sPretes:new Set(),fPret:false,fRafr:false,grace:0,err:0,rf:null,suspendu:false,annonce:"",dem:null}}
const DEM_MAX=15*60000,DEM_TROUVE=5*60000;   /* suivi d'une demande toute fraîche : 15 min au plus ; « pas encore trouvé » après 5 min sans rien dans la file */
const demVif=()=>!!(S.dem&&Date.now()-S.dem.t<DEM_MAX);
const ouverte=()=>{const f=$("#fiche");return !!(f&&f.open)};
const cleDe=o=>o&&o.tmdb?window.ficheN+":"+o.type+":"+(+o.tmdb):"";
function arreter(){CT(S.t);S.t=null;clearTimeout(S.rf);S.rf=null;if(S.ctl){try{S.ctl.abort()}catch(e){}S.ctl=null}}
function planifier(ms){CT(S.t);S.t=ms>=5000?AT(lire,ms):setTimeout(lire,ms)}
/* la seule lecture du fichier (GET, profil courant) ; null en cas d'échec */
async function lireJSON(u,ctl){try{const x=await fetch(`${u}&profil=${encodeURIComponent(typeof profil!=="undefined"?profil:"parent")}`,
  {credentials:"same-origin",cache:"no-store",signal:ctl.signal});return await x.json()}catch(e){return null}}

/* options.js, après chaque rendu de #f-options : repeindre depuis la dernière lecture (sans requête), puis lire si rien n'est prévu */
window.progressionApres=function(el,o,d){
  if(!o||!o.tmdb||!d||d.refuse||(o.type!=="movie"&&o.type!=="tv"))return;
  const k=cleDe(o);
  if(k!==S.cle){arreter();const b=$("#pg-bloc");if(b)b.remove();S=neuf(k)}
  S.o=o;S.d=d;
  peindre();
  /* une lecture à chaque rendu du bloc (ouverture, saison touchée, après une demande), sauf si une lecture est déjà prévue ou en cours */
  if(!S.t&&!S.ctl)planifier(0);
};
/* options.js / design.js, après un envoi « Demander » réussi : état suivi tout de suite, puis lectures rapprochées (aucune action ici) */
window.progressionDemande=function(o,saisons){
  if(!o||!o.tmdb||(o.type!=="movie"&&o.type!=="tv"))return;
  const k=cleDe(o);
  if(k!==S.cle){arreter();const b=$("#pg-bloc");if(b)b.remove();S=neuf(k)}
  S.o=S.o||o;
  const L=(Array.isArray(saisons)?saisons:[saisons]).map(x=>+x).filter(x=>Number.isInteger(x)&&x>=0);
  S.dem={t:Date.now(),s:new Set(o.type==="tv"?L:[])};
  peindre();
  CT(S.t);S.t=null;if(!S.ctl)planifier(3000);
};
window.progressionFiche=()=>S.r&&S.o&&S.cle===cleDe(S.o)?{o:S.o,r:S.r}:null;

async function lire(){
  S.t=null;
  const k=S.cle,o=S.o;
  if(!o||!ouverte())return;
  const O=window.optFiche&&window.optFiche();if(!O||cleDe(O.o)!==k)return;
  if(document.hidden||navigator.onLine===false){S.suspendu=true;return}
  const ctl=new AbortController(),minu=setTimeout(()=>ctl.abort(),15000);S.ctl=ctl;
  const r=await lireJSON(`/w/progression?type=${o.type}&tmdb=${+o.tmdb}`,ctl);
  clearTimeout(minu);if(S.ctl===ctl)S.ctl=null;
  if(S.cle!==k)return;
  if(!r||r.ok!==true){
    if(r&&r.refuse)return;
    S.err++;
    if(S.err<=4&&(S.vus.size||S.grace>Date.now()||demVif()))planifier(15000*S.err);   /* panne passagère pendant un suivi : on réessaie, de plus en plus loin */
    return;
  }
  S.err=0;recevoir(r);
}

function recevoir(r){
  const maint=Date.now(),actifs=new Set();
  if(r.film)actifs.add("f");
  (r.saisons||[]).forEach(s=>actifs.add("s"+s.n));
  (r.episodes||[]).forEach(e=>actifs.add("e"+e.eid));
  let parti=false;
  for(const x of S.vus)if(!actifs.has(x)){parti=true;if(x==="f")S.fPret=true;else if(x[0]==="s")S.sPretes.add(+x.slice(1));else S.arrives.add(+x.slice(1))}
  S.vus=actifs;
  actifs.forEach(x=>{if(x==="f")S.fPret=false;else if(x[0]==="s")S.sPretes.delete(+x.slice(1));else S.arrives.delete(+x.slice(1))});
  if(parti)S.grace=maint+60000;
  else if(S.fPret&&!r.present&&S.grace&&S.grace<=maint)S.fPret=false;   /* sorti de la file sans arriver (abandon) : le bloc s'efface */
  if(S.dem){
    if(S.o.type==="movie"&&(r.film||r.present)){if(r.present&&!r.film&&!S.fPret){S.fPret=true;S.grace=maint+60000}S.dem=null}   /* arrivé si vite qu'il n'a jamais été vu dans la file */
    else if(S.o.type==="tv"){const st=new Map((r.stats||[]).map(x=>[x.n,x]));
      for(const n of [...S.dem.s])if(actifs.has("s"+n)||(st.get(n)&&st.get(n).total&&st.get(n).arrives>=st.get(n).total))S.dem.s.delete(n);
      if(!S.dem.s.size)S.dem=null}
    if(S.dem&&!demVif())S.dem=null;
  }
  S.r=r;
  peindre();
  /* arrivée confirmée : la fiche se remet à jour d'elle-même (sans nouvelle vérification de disponibilité) */
  if(S.o.type==="movie"&&S.fPret&&r.present&&!S.fRafr){S.fRafr=true;rafraichir(1500);annoncer(S.o.titre?`« ${S.o.titre} » est arrivé : il est prêt.`:"Le film est arrivé : il est prêt.")}
  if(S.o.type==="tv"&&parti){rafraichir(50000);const n=[...S.sPretes].filter(x=>!actifs.has("s"+x));if(n.length)annoncer((S.o.titre?`« ${S.o.titre} » : `:"")+(n.length>1?"de nouvelles saisons sont arrivées.":`la saison ${n[0]} est arrivée.`))}
  if(r.actif){S.lent=0;planifier(Math.max(5,+r.dans_s||6)*1000)}
  else if(S.grace>maint)planifier(8000);
  else if(demVif()){const a=maint-S.dem.t;planifier(a<60000?6000:a<DEM_TROUVE?15000:30000)}   /* demande toute fraîche : on guette son départ */
  else if(S.o.type==="movie"&&!r.present&&S.d&&(S.d.telecharger||{}).en_cours&&(S.lent=(S.lent||0)+1)<=20)planifier(30000);   /* film demandé, pas encore parti : un coup d'œil toutes les 30 s, 10 min au plus */
}
function annoncer(m){if(S.annonce===m)return;S.annonce=m;if(typeof msg==="function")try{msg(m)}catch(e){}}
function rafraichir(ms){
  if(S.rf)return;const k=S.cle;
  S.rf=setTimeout(()=>{S.rf=null;if(S.cle!==k||!ouverte()||!window.blocOptions)return;
    window.blocOptions(S.o,S.o.type==="tv"&&S.d?S.d.saison:undefined,true)},ms);
}

/* ---------- rendu ---------- */
function barre(p,lib){return `<span class="pg-barre" role="progressbar" aria-label="${esc(lib)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${p}"><i style="width:${p}%"></i></span>`}
function htmlFilm(r){
  const f=r.film;let e,txt,p=0,sous="";
  if(f){e=f.etape;txt=f.texte;p=+f.pct||0;sous=f.sous||""}
  else if(S.fPret){if(r.present){e="pret";txt="Prêt : il est chez toi"}else{e="import";txt="Arrivé, rangement en cours";p=100}}
  else if(!r.present&&(demVif()||enRecherche())){const v=demVif()&&Date.now()-S.dem.t>=DEM_TROUVE;e="demande";
    txt=v?"Demandé › Pas encore trouvé":"Demandé › Recherche d'une version…";sous=v?"La station réessaie toute seule.":"La barre apparaîtra dès qu'il sera en route."}
  else return "";
  const b=BARRE[e],ic=e==="pret"?IC("circle-check",18):e==="bloque"?IC("triangle-alert",18):e==="attente"||e==="demande"?IC("hourglass",18):"";
  return `<h3 class="pg-sr" id="pg-t">Arrivée du film</h3><div class="pg-l"><p class="pg-l1"><span class="pg-mot">${ic}${esc(txt)}</span>${b?`<span class="pg-pc">${p} %</span>`:""}</p>
    ${b?barre(p,txt):""}${sous?`<p class="pg-l2">${esc(sous)}</p>`:""}</div>`;
}
/* film demandé plus tôt, toujours en recherche (fiche rouverte) : même ligne que juste après « Demander » */
function enRecherche(){const T=S.d&&S.d.telecharger;return !!(T&&T.en_cours&&/^En recherche/.test(T.message||""))}
function htmlSerie(r){
  const L=(r.saisons||[]).map(s=>({n:s.n,e:s.etape,p:+s.pct||0,txt:s.texte,sous:s.sous||""}));
  if(demVif()){const v=Date.now()-S.dem.t>=DEM_TROUVE;[...S.dem.s].forEach(n=>{if(!L.some(x=>x.n===n))L.push({n,e:"demande",p:0,
    txt:`Saison ${n} · ${v?"Demandé › Pas encore trouvé":"Demandé › Recherche des épisodes…"}`,sous:v?"La station réessaie toute seule.":"La barre apparaîtra dès qu'un épisode sera en route."})})}
  const st=new Map((r.stats||[]).map(x=>[x.n,x]));
  [...S.sPretes].sort((a,b)=>a-b).forEach(n=>{if(L.some(x=>x.n===n))return;const x=st.get(n);
    L.push({n,e:"pret",p:100,txt:`Saison ${n} · Prête`,sous:!x||!x.total?"":x.arrives>=x.total?`${x.arrives} épisode${x.arrives>1?"s":""} sur ${x.total} arrivé${x.arrives>1?"s":""}`:"La station finit de ranger les derniers épisodes."})});
  if(!L.length)return "";
  L.sort((a,b)=>a.n-b.n);
  return `<h3 id="pg-t">${L.some(x=>x.e==="demande")&&L.every(x=>x.e==="demande"||x.e==="pret")?"Ta demande":L.some(x=>x.e!=="pret")?"Arrive en ce moment":"Arrivé"}</h3><ul>${L.map(s=>{const b=BARRE[s.e];
    const ic=s.e==="pret"?IC("circle-check",18):s.e==="bloque"?IC("triangle-alert",18):s.e==="attente"||s.e==="demande"?IC("hourglass",18):"";
    return `<li><button type="button" class="pg-s" data-pg-s="${s.n}"><span class="pg-l1"><span class="pg-mot">${ic}${esc(s.txt)}</span>${b?`<span class="pg-pc">${s.p} %</span>`:""}</span>${b?barre(s.p,s.txt):""}${s.sous?`<span class="pg-l2">${esc(s.sous)}</span>`:""}<span class="pg-sr">Voir les épisodes de la saison ${s.n}</span></button></li>`}).join("")}</ul>`;
}
function peindre(){
  const r=S.r,O=window.optFiche&&window.optFiche();
  if(!S.o||!O||cleDe(O.o)!==S.cle||!ouverte())return;
  const zone=$("#f-corps .fiche-txt");if(!zone)return;
  const html=r||demVif()||enRecherche()?(S.o.type==="movie"?htmlFilm(r||{}):htmlSerie(r||{})):"";
  let b=$("#pg-bloc");
  if(!html){if(b)b.remove()}
  else{
    if(!b){b=document.createElement("section");b.id="pg-bloc";b.setAttribute("aria-labelledby","pg-t")}
    if(zone.firstElementChild!==b)zone.prepend(b);
    if(b.dataset.h!==html){b.dataset.h=html;b.innerHTML=html}
  }
  if(S.o.type==="tv")peindreEpisodes(r);
}
/* épisodes de la saison affichée : l'identifiant de la file est relié au numéro par la liste de la saison déjà chargée (options.js) */
function peindreEpisodes(r){
  const d=S.d,box=$("#f-options .bloc.eps");if(!d||!box)return;
  const parEid=new Map(((r&&r.episodes)||[]).map(e=>[e.eid,e]));
  for(const ep of d.episodes||[]){
    const row=box.querySelector(`.ep[data-ep="${+ep.e}"]`);if(!row)continue;
    const tt=row.querySelector(".tt");if(!tt)continue;
    const q=ep.eid!=null?parEid.get(+ep.eid):null,arrive=!q&&ep.eid!=null&&S.arrives.has(+ep.eid),aFichier=!!tt.querySelector(".ok");
    let z=tt.querySelector(".pg-ep");
    if(!q&&!(arrive&&!aFichier)){if(z)z.remove();if(row.classList.contains("pg-a"))row.classList.remove("pg-a");continue}
    const e=q?q.etape:"pret",mot=q?q.texte:"Arrivé",p=q?Math.max(0,Math.min(100,+q.pct||0)):100;
    if(!z){z=document.createElement("span");z.className="pg-ep";z.innerHTML=`<span class="pg-m">${esc(mot)}</span><span class="pg-b" aria-hidden="true"><i style="width:${p}%"></i></span>`;tt.appendChild(z)}
    const m=z.firstChild;if(m.textContent!==mot)m.textContent=mot;
    const bb=z.lastChild,voir=!!BARRE[e];if(bb.hidden===voir)bb.hidden=!voir;
    const w=p+"%",i=bb.firstChild;if(voir&&i.style.width!==w)i.style.width=w;
    const cache=!aFichier;if(row.classList.contains("pg-a")!==cache)row.classList.toggle("pg-a",cache);
  }
}

/* ---------- toucher une saison : ouvrir ses épisodes ---------- */
document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-pg-s]");if(!b||!S.o||!window.blocOptions)return;
  const n=+b.dataset.pgS;
  const fin=()=>{const z=$("#f-options .bloc.eps")||$("#f-options");if(z)z.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"})};
  if(S.d&&+S.d.saison===n){fin();return}
  Promise.resolve(window.blocOptions(S.o,n,true)).then(()=>setTimeout(fin,60)).catch(()=>{});
});

/* ---------- arrêt et reprise ---------- */
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&S.suspendu&&ouverte()&&S.o){S.suspendu=false;planifier(300)}});
addEventListener("online",()=>{if(S.suspendu&&ouverte()&&S.o){S.suspendu=false;planifier(300)}});
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{arreter();const b=$("#pg-bloc");if(b)b.remove();S=neuf("")})}
/* ---------- vue « Demandes » et rappel de l'accueil : UN appel groupé pour tous les titres en route (26/12, suite) ----------
   demandes.js dit quoi suivre (window.dmASuivre : titres en route de la liste déjà chargée, seulement si la vue ou le rappel est affiché) et
   peint (window.dmVif) ; ici, seulement la lecture : GET /w/progression?ids=movie:N,tv:N (≤ 30), toutes les 6 s tant qu'au moins un titre est
   en route (20 à 30 s s'il attend ou est bloqué), ARRÊT sinon ; page cachée ou hors ligne : rien (reprise au retour). Jamais un appel par titre. */
const G={t:null,ctl:null,err:0,last:0,vide:"",susp:false,data:{},s:"{}"};
window.progressionTitres=()=>G.data;
function gIds(){try{const x=window.dmASuivre?window.dmASuivre():[];return Array.isArray(x)?x.filter(k=>/^(movie|tv):[1-9]\d{0,8}$/.test(k)).slice(0,30):[]}catch(e){return []}}
function gPlanifier(ms){CT(G.t);G.t=ms>=5000?AT(gLire,ms):setTimeout(gLire,ms)}
async function gLire(){
  G.t=null;
  const ids=gIds();if(!ids.length)return;                     /* plus rien d'affiché ou plus rien en route : arrêt */
  if(document.hidden||navigator.onLine===false){G.susp=true;return}
  const ctl=new AbortController(),minu=setTimeout(()=>ctl.abort(),15000);G.ctl=ctl;
  const r=await lireJSON(`/w/progression?ids=${ids.join(",")}`,ctl);
  clearTimeout(minu);if(G.ctl===ctl)G.ctl=null;G.last=Date.now();
  if(!r||r.ok!==true||!r.titres||typeof r.titres!=="object"){if(r&&r.refuse)return;G.err++;if(G.err<=4)gPlanifier(15000*G.err);return}
  G.err=0;
  const s=JSON.stringify(r.titres);
  if(s!==G.s){G.s=s;G.data=r.titres;if(window.dmVif)try{window.dmVif()}catch(e){}}   /* rien n'est repeint si rien n'a bougé */
  if(Object.keys(r.titres).length){G.vide="";gPlanifier(Math.max(5,+r.dans_s||6)*1000)}
  else G.vide=ids.join(",");                                   /* rien dans la file pour ces titres : arrêt jusqu'à ce que la liste change */
}
/* appelé par demandes.js à chaque nouvelle liste et à chaque changement de vue */
window.progressionSuivre=function(){
  if(G.t||G.ctl)return;
  const ids=gIds();if(!ids.length)return;
  if(G.vide===ids.join(",")&&Date.now()-G.last<60000)return;  /* mêmes titres, rien en route il y a moins d'une minute */
  gPlanifier(Math.max(0,5000-(Date.now()-G.last)));
};
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&G.susp){G.susp=false;window.progressionSuivre()}});
addEventListener("online",()=>{if(G.susp){G.susp=false;window.progressionSuivre()}});
window.progressionSuivre();

/* chargé après l'ouverture de la page (paquet_suite.js, 5 Ko compressés de moins au premier chargement) : une fiche déjà ouverte est reprise tout de suite */
{const O=window.optFiche&&window.optFiche();if(O&&O.o&&O.d&&ouverte())window.progressionApres(null,O.o,O.d)}
})();
