/* memesaga.js (pwa-suite-20261224, lot Recherche) : « Dans la même saga » sur toute fiche de film, possédé ou non (GET /w/meme-saga, lecture seule).
   Le rayon arrive après le reste de la fiche ; sans saga il n'y a ni rayon ni message. Un toucher ouvre la fiche du film ; rien n'est demandé d'ici.
   Saga complète (26/12/2026, demande de jmorin) : tous les films dans l'ordre (sortie, ou histoire quand la station la connaît), l'état de chacun en
   mots (Vu, Chez toi, En route vers chez toi, Pas encore sorti, Pas chez toi), « 3 sur 7 chez toi · 2 vus » et « Prochain à voir ».
   Le bloc n'est réécrit que si son contenu change (signature) : au repos, aucune écriture. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const T=x=>typeof x==="string"?x:"";
const st=document.createElement("style");st.textContent=`
#ms-bloc{margin:24px 0 8px;min-width:0}
#ms-bloc h3{margin:0;font-size:16px;font-weight:600;line-height:1.3;color:var(--t1)}
#ms-bloc>p{margin:2px 0 12px;font-size:14px;line-height:1.4;color:var(--t2)}
.ms-l{display:flex;gap:12px;margin:0 -16px;padding:4px 16px 8px;overflow-x:auto;list-style:none;scrollbar-width:none;scroll-padding:0 16px;scroll-snap-type:x proximity}.ms-l::-webkit-scrollbar{display:none}
.ms-l li{flex:none;width:112px;scroll-snap-align:start}
.ms-c{display:block;width:100%;min-height:44px;padding:0;border:0;background:none;color:var(--t1);font:inherit;text-align:left;cursor:pointer;border-radius:8px}
.ms-c:focus-visible{outline:2px solid var(--laiton);outline-offset:3px}
.ms-i{display:grid;place-items:center;aspect-ratio:2/3;border-radius:8px;overflow:hidden;background:var(--s2);color:var(--t2);font-size:12px;line-height:1.4;text-align:center;padding:8px}
.ms-i:has(img){padding:0}
.ms-i img{width:100%;height:100%;object-fit:cover}
.ms-c[aria-current] .ms-i{outline:2px solid var(--laiton);outline-offset:2px}
.ms-c b{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;margin-top:8px;font-size:14px;font-weight:600;line-height:1.3}
.ms-c small{display:block;margin-top:2px;font-size:12px;line-height:1.4;color:var(--t2)}
.ms-c[data-mot="chez"] small,.ms-c[data-mot="vu"] small,.ms-c[data-mot="route"] small{color:var(--t1)}
.ms-c[data-mot="absent"] img,.ms-c[data-mot="avenir"] img{opacity:.55}
.ms-pr{display:flex;flex-wrap:wrap;align-items:center;gap:0 6px;margin:-6px 0 8px;font-size:14px;line-height:1.4;color:var(--t2)}
.ms-pr button{min-height:44px;padding:0;border:0;background:none;color:var(--t1);font:inherit;font-weight:600;text-align:left;cursor:pointer;text-decoration:underline;text-underline-offset:3px}
.ms-pr button:focus-visible,.ms-o .puce:focus-visible{outline:2px solid var(--laiton);outline-offset:3px}
.ms-o{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
`;document.head.appendChild(st);
const MEMO=new Map();let CLE="";
async function charger(){
  const O=window.optFiche&&window.optFiche(),f=$("#fiche"),o=O&&O.o;
  if(!f||!f.open||!o||o.type!=="movie"||!+o.tmdb||O.d&&O.d.refuse)return;
  const tm=+o.tmdb,enf=typeof profil!=="undefined"&&profil==="enfants",k=(enf?"e":"a")+tm,cle=window.ficheN+":"+k;
  if(CLE===cle&&$("#ms-bloc"))return;
  if(CLE===cle&&MEMO.has(k)===false)return;
  CLE=cle;let d=MEMO.get(k);
  if(!d||Date.now()-d.t>120000){
    try{const r=await fetch(`/w/meme-saga?tmdb=${tm}${enf?"&profil=enfants":""}`,{credentials:"same-origin"});const x=r.ok?await r.json():null;d={t:Date.now(),x}}catch(e){d={t:0,x:null}}
    MEMO.set(k,d);if(MEMO.size>40)MEMO.delete(MEMO.keys().next().value)}
  if(CLE!==cle||!f.open)return;
  const L=d.x&&Array.isArray(d.x.films)?d.x.films.filter(x=>x&&+x.tmdb):[],z=$("#f-corps .fiche-txt");
  if(L.length<2||!z)return;
  rendre(d.x,L,z);
}
/* ordre choisi pour cette fiche (sortie par défaut) ; le bloc est écrit seulement si sa signature change */
let ORDRE="sortie",DERNIER=null;
function rendre(x,L,z){
  DERNIER={x,L};
  const hist=ORDRE==="histoire"&&Array.isArray(x.histoire)&&x.histoire.length>1?x.histoire.map(Number):null;
  const M=new Map(L.map(f=>[+f.tmdb,f])),O=hist?hist.filter(i=>M.has(i)).map(i=>M.get(i)).concat(L.filter(f=>!hist.includes(+f.tmdb))):L;
  const p=x.prochain&&typeof x.prochain==="object"?x.prochain[hist?"histoire":"sortie"]:null,mot=f=>T(f.mot)||T(f.etat_txt);
  const sig=JSON.stringify([ORDRE,x]);
  const a=$("#ms-bloc");if(a&&a.dataset.sig===sig&&a.isConnected)return;
  const pr=p&&+p.tmdb?(L.some(f=>f.ici&&+f.tmdb===+p.tmdb)?`<p class="ms-pr">Prochain à voir : ce film</p>`:`<p class="ms-pr">Prochain à voir :<button type="button" data-a="fiche" data-k="${E(garder({type:"movie",tmdb:+p.tmdb,titre:T(p.titre),_m:"saga"}))}">${F(T(p.titre))}</button></p>`):"";
  const ob=Array.isArray(x.histoire)&&x.histoire.length>1?`<div class="ms-o" role="group" aria-label="Ordre"><button type="button" class="puce" data-ms-ordre="sortie" aria-pressed="${!hist}">Ordre de sortie</button><button type="button" class="puce" data-ms-ordre="histoire" aria-pressed="${!!hist}">Ordre de l'histoire</button></div>`:"";
  const h=`<h3 id="ms-t">Dans la même saga</h3><p>${F(T(x.nom)||"Saga")} · ${T(x.resume)?F(x.resume):L.length+" films"}</p>${pr}${ob}<ul class="ms-l">${O.map(f=>{const c=garder({type:"movie",tmdb:+f.tmdb,titre:T(f.titre),annee:f.annee,poster:T(f.poster),_m:"saga"});
    return `<li><button type="button" class="ms-c" data-mot="${E(T(f.mot_cle))}" ${f.ici?'aria-current="true"':`data-a="fiche" data-k="${E(c)}"`}><span class="ms-i">${urlOk(T(f.poster))?`<img src="${E(f.poster)}" alt="" loading="lazy">`:F(T(f.titre))}</span><b>${F(T(f.titre))}</b><small>${f.annee&&f.mot_cle!=="avenir"&&f.etat!=="avenir"?+f.annee+" · ":""}${f.ici?"Ce film · ":""}${F(mot(f))}</small></button></li>`}).join("")}</ul>`;
  let b=a;
  if(!b){b=document.createElement("section");b.id="ms-bloc";b.setAttribute("aria-labelledby","ms-t")}
  b.innerHTML=h;b.dataset.sig=sig;
  if(!a){const g=$(".gerer",z);if(g)g.before(b);else z.append(b)}
  const ici=$('[aria-current]',b),l=$(".ms-l",b);if(ici&&l)l.scrollLeft=Math.max(0,ici.parentElement.offsetLeft-l.offsetLeft-60);
}
document.addEventListener("click",e=>{const o=e.target.closest("[data-ms-ordre]");if(!o||!DERNIER)return;ORDRE=o.dataset.msOrdre;const z=$("#f-corps .fiche-txt");if(z)rendre(DERNIER.x,DERNIER.L,z)});
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();charger().catch(()=>{})}}
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{CLE="";ORDRE="sortie";DERNIER=null})}
})();
