/* vague 4 (27/12/2026) : « Précédemment dans… » sur la fiche d'une série en cours. Un bloc REPLIÉ par défaut (« Précédemment dans… » et
   une ligne d'aperçu), juste avant « Saisons » : rappel de 3 à 5 phrases de ce qui s'est passé jusqu'au dernier épisode vu, puis « À suivre »
   avec l'accroche sans divulgâcher des deux épisodes suivants. Texte écrit la nuit par le modèle local (GET /w/precedemment, lecture seule) ;
   rien n'est montré s'il n'y en a pas, ni au profil Enfants. Une seule écriture dans la page par fiche ; au repos, aucune. */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const enf=()=>{try{return typeof enfants==="function"?enfants():document.body.classList.contains("enfants")}catch(e){return false}};
const MEMO={};
document.head.insertAdjacentHTML("beforeend",`<style id="pr-style">
#pr-bloc{margin:12px 16px 0;background:var(--s1);border-radius:12px}
#pr-bloc>summary{min-height:48px;padding:12px 16px;box-sizing:border-box;cursor:pointer;display:flex;align-items:center;gap:8px;font-size:16px;font-weight:600;list-style:none}
#pr-bloc>summary::-webkit-details-marker{display:none}
#pr-bloc>summary .pr-ap{flex:1;min-width:0;font-weight:400;font-size:14px;color:var(--t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#pr-bloc[open]>summary .pr-ap{display:none}
#pr-bloc .pr-c{padding:0 16px 16px;display:grid;gap:10px;font-size:16px;line-height:1.5;color:var(--t1)}
#pr-bloc .pr-c p{margin:0}
#pr-bloc .pr-c h4{margin:4px 0 0;font-size:14px;font-weight:600;color:var(--t2)}
#pr-bloc .pr-c .pr-ep{font-variant-numeric:tabular-nums;color:var(--t2)}
#pr-bloc .pr-n{font-size:14px;color:var(--t2)}
@media(min-width:900px){#pr-bloc{margin-left:32px;margin-right:32px}}
</style>`);

/* [pur] réponse de /w/precedemment -> {resume, html}, ou null (rien à montrer) */
function blocHTML(d){
  if(!d||d.ok!==true||d.present!==true||typeof d.rappel!=="string"||!d.rappel.trim())return null;
  const S=Array.isArray(d.suivants)?d.suivants.filter(x=>x&&typeof x.texte==="string"&&x.texte.trim()&&typeof x.ep==="string"):[];
  const lab=e=>{const m=/^S(\d+)E(\d+)$/.exec(e);return m?`Saison ${+m[1]} · épisode ${+m[2]}`:""};
  const html=`<p>${esc(d.rappel.trim())}</p>`+(S.length?`<h4>À suivre, sans divulgâcher</h4>`+S.map(x=>`<p><span class="pr-ep">${esc(lab(x.ep))}.</span> ${esc(x.texte.trim())}</p>`).join(""):"")
    +`<p class="pr-n">Résumé écrit par le modèle de la station, d'après les épisodes que tu as vus${typeof d.jusqu_a==="string"&&lab(d.jusqu_a)?" (jusqu'à "+esc(lab(d.jusqu_a).toLowerCase())+")":""}.</p>`;
  return {resume:d.rappel.trim().split(/(?<=[.!?])\s/)[0],html};
}
window.precedemmentHTML=blocHTML;   /* essais */

function lire(url){
  const r=MEMO[url];if(r&&Date.now()-r.t<120000)return r.p;
  const x={t:Date.now(),p:fetch(url,{credentials:"same-origin"}).then(y=>y.ok?y.json():null).catch(()=>null)};
  MEMO[url]=x;x.p.then(d=>{if(!d&&MEMO[url]===x)delete MEMO[url]});return x.p;
}
async function serie(){
  if(enf())return;
  const f=$("#fiche");if(!f||!f.open)return;
  const O=window.optFiche&&window.optFiche();if(!O||!O.o||O.o.type!=="tv"||!O.d||O.d.refuse)return;
  const tm=+O.o.tmdb;if(!(tm>0))return;
  const bloc=$("#se-bloc");if(!bloc)return;                       /* sous les saisons de serie.js : on attend qu'il soit là */
  const ex=$("#pr-bloc");if(ex&&ex.dataset.pr===String(tm)){if(ex.nextElementSibling!==bloc)bloc.before(ex);return}
  const d=await lire("/w/precedemment?tmdb="+tm);
  const O2=window.optFiche&&window.optFiche(),b2=$("#se-bloc");
  if(!O2||!O2.o||+O2.o.tmdb!==tm||!b2||enf())return;
  const x=blocHTML(d);if(!x)return;
  const e2=$("#pr-bloc");if(e2&&e2.dataset.pr===String(tm))return;if(e2)e2.remove();
  const s=document.createElement("details");s.id="pr-bloc";s.dataset.pr=String(tm);                 /* replié : pas d'attribut open */
  s.innerHTML=`<summary><span>Précédemment dans…</span><span class="pr-ap">${esc(x.resume)}</span><svg class="ic" width="18" height="18" aria-hidden="true" focusable="false"><use href="#i-chevron-down"/></svg></summary><div class="pr-c">${x.html}</div>`;
  b2.before(s);
}
const f=$("#fiche");
if(f){new MutationObserver(()=>{clearTimeout(serie.t);serie.t=setTimeout(()=>serie().catch(()=>{}),250)}).observe(f,{childList:true,subtree:true});
  f.addEventListener("close",()=>{const x=$("#pr-bloc");if(x)x.remove()})}
/* 28/12 (session-moonlight) : arrive avec le second paquet : une fiche déjà ouverte à son arrivée reçoit le bloc tout de suite (rien si aucune fiche) */
serie().catch(()=>{});
})();
