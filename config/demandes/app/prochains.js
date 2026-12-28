/* vague 4 (27/12/2026, demande de jmorin) : « Prochains épisodes » sur la fiche d'une série suivie.
   Une ligne par épisode : saison et numéro, titre en français quand il est connu, et l'état en mots : « Chez toi »,
   « Pas encore sorti (diffusion le ven. 3 janv. à 2 h) », « Sorti, en route vers chez toi », « Sorti, en attente ».
   Six lignes d'abord, « Voir les N suivants » pour le reste (rien n'est relu). Aucune action : ni recherche, ni demande, ni version.
   Données : GET /w/serie/prochains?type=tv&tmdb=N (prochains.py : calendrier de la station, lecture seule), une lecture par fiche
   (gardée 2 min). Place : juste avant « Saisons » (ou avant « Plus d'options ») ; écrit dans la page seulement si le contenu change. */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=(n,t)=>`<svg class="ic" width="${t||16}" height="${t||16}" aria-hidden="true" focusable="false"><use href="#i-${n}"/></svg>`;
const MEMO={},VOIR=6;let CLE="",TOUT=false;
document.head.insertAdjacentHTML("beforeend",`<style id="pe-style">
#pe-bloc{margin:20px 16px 0}
#pe-bloc>h3{font-size:20px;font-weight:600;margin:0 0 8px}
#pe-bloc>ul{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.pe-l{display:grid;gap:2px;padding:12px 16px;background:var(--s1);border-radius:12px;font-variant-numeric:tabular-nums}
.pe-se{margin:0;font-size:12px;color:var(--t2)}
.pe-t{margin:0;font-size:16px;font-weight:600;overflow-wrap:anywhere}
.pe-e{display:flex;align-items:flex-start;gap:6px;margin:2px 0 0;font-size:14px;color:var(--t2)}
.pe-e .ic{flex:none;margin-top:2px}
.pe-e.ok{color:var(--ok)}.pe-e.route{color:var(--t1)}
html[data-theme="clair"] .pe-e.ok{color:#145C33}
.pe-q{margin:0;font-size:12px;color:var(--t2)}
.pe-plus{width:100%;min-height:48px;margin-top:8px;border-radius:12px;border:0;background:var(--s2);color:var(--t1);font:inherit;font-size:16px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px}
@media(min-width:900px){#pe-bloc{margin-left:32px;margin-right:32px}}
</style>`);
const ICONE={chez_toi:"check",en_route:"download",en_attente:"hourglass",a_venir:"calendar-days"};
const CL={chez_toi:"ok",en_route:"route"};
function ligne(x,plusieurs){
  const se=`Saison ${+x.s} · épisode ${+x.e}`;
  return `<li class="pe-l">${x.titre?`<p class="pe-se">${se}</p><p class="pe-t">${esc(x.titre)}</p>`:`<p class="pe-t">${se}</p>`}
    <p class="pe-e ${CL[x.code]||""}">${IC(ICONE[x.code]||"info",16)}<span>${esc(x.etat)}</span></p>${x.code!=="a_venir"&&x.quand?`<p class="pe-q">${esc(x.quand)}</p>`:""}</li>`;
}
function rendre(d){
  const el=$("#f-options");if(!el||!el.isConnected)return;
  const E=(d.episodes||[]).filter(x=>x&&x.etat);
  let b=$("#pe-bloc");
  if(!E.length){if(b)b.remove();return}
  if(!b){b=document.createElement("section");b.id="pe-bloc";b.setAttribute("aria-labelledby","pe-bloc-t")}
  /* intégration 2b (27/12) : « Précédemment dans » (precedemment.js) se tient lui aussi juste avant « Saisons » ; s'il y est, on se place devant lui
     (ordre : Prochains épisodes, Précédemment dans, Saisons), sans jamais se disputer la place (aucun déplacement en boucle) */
  const se=$("#se-bloc")&&$("#se-bloc").isConnected?$("#se-bloc"):null,pr=$("#pr-bloc");
  const ancre=se?(pr&&pr.isConnected&&pr.nextElementSibling===se?pr:se):el;
  if(ancre.previousElementSibling!==b)ancre.before(b);
  const vus=TOUT?E:E.slice(0,VOIR),reste=E.length-vus.length;
  const html=`<h3 id="pe-bloc-t">Prochains épisodes</h3><ul>${vus.map(x=>ligne(x)).join("")}</ul>${reste>0?`<button type="button" class="pe-plus" data-pe-tout aria-expanded="false">Voir ${reste>1?`les ${reste} suivants`:"le suivant"}</button>`:""}`;
  if(b.dataset.h!==html){b.dataset.h=html;b.innerHTML=html}
}
async function charger(){
  const O=window.optFiche&&window.optFiche();
  if(!O||!O.o||O.o.type!=="tv"||!O.d||O.d.refuse||!$("#fiche")||!$("#fiche").open){const a=$("#pe-bloc");if(a&&!O)a.remove();return}
  const tm=+O.o.tmdb,cle=window.ficheN+":"+tm;
  if(CLE!==cle){CLE=cle;TOUT=false;const a=$("#pe-bloc");if(a)a.remove()}
  let r=MEMO[tm];
  if(!r||Date.now()-r.t>120000){
    if(r&&r.p)return;
    const p=fetch("/w/serie/prochains?type=tv&tmdb="+tm,{credentials:"same-origin"}).then(x=>x.json()).catch(()=>({ok:false}));
    MEMO[tm]={t:Date.now(),p};
    const d=await p;MEMO[tm]={t:Date.now(),d};r=MEMO[tm];
    if(CLE!==cle)return;
  }
  if(!r.d)return;
  if(!r.d.ok||!r.d.suivie){const a=$("#pe-bloc");if(a)a.remove();return}
  charger.d=r.d;rendre(r.d);
}
document.addEventListener("click",e=>{
  const t=e.target.closest("[data-pe-tout]");if(!t||!charger.d)return;
  TOUT=true;rendre(charger.d);
});
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{charger().catch(()=>{})}catch(e){}}}
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{CLE="";charger.d=null;const x=$("#pe-bloc");if(x)x.remove()})}
window.prochainsEpisodes=()=>charger.d||null;
})();
