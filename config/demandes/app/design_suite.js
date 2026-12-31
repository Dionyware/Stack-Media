/* design_suite.js (28/12/2026, session session-page) : deux morceaux de design.js qui ne servent qu'au toucher, sortis pour alléger le premier
   paquet (cible : 165 000 octets compressés) ; chargé au second paquet, après tv_aide.js et avant lexique.js (même ordre d'enveloppe de
   window.ouvrirAide qu'avant : tv.js, design.js, lexique.js). Code inchangé, dans l'ordre de design.js : « Comment faire… » (contenu de
   l'aide), feuille « Raccourcis clavier ». Fonctions partagées de design.js par window.designInterne. */
(()=>{
"use strict";
const DI=window.designInterne;if(!DI)return;
const {$,ico,feuille}=DI;
const CF=[
 {i:"plus",q:"Demander un film ou une série",p:["Touche la loupe en haut et tape le titre (les fautes sont tolérées).","Ouvre la fiche, puis « Demander ». Pas encore sorti : « Me prévenir », il sera demandé tout seul à sa sortie.","Le suivi est dans Plus › Demandes (et en haut de l'Accueil tant qu'une demande est en route) ; une notification arrive quand c'est prêt."],b:"Rechercher",f:()=>designRecherche.ouvrir()},
 {i:"tv",q:"Reprendre ma série sur la TV",p:["Accueil › Reprendre : touche l'affiche, puis « Lire sur la TV ».","Ou ouvre la fiche de la série : chaque épisode a son bouton TV."],b:"Ouvrir la télécommande",f:()=>{const b=document.getElementById("tv-pastille");if(b)b.click()}},
 {i:"download",q:"Télécharger un épisode pour le train",p:["Ouvre la fiche de la série, choisis la saison.","Sur la ligne de l'épisode, touche l'icône du téléphone (Sur ce téléphone).","« Télécharger dans VLC » (fichier MKV) ou « Télécharger » (MP4) : le fichier original, en pleine qualité, se lit ensuite sans connexion."]}   /* pwa-qualite-20261223 : original d'abord */,
 {i:"folder-down",q:"Télécharger une saison entière",p:["Fiche de la série › choisis la saison.","« Plus d'options » (sous la fiche) › « Saison sur ce téléphone » : chaque épisode en pleine qualité (fichier original), un toucher par épisode."]},
 {i:"star",q:"Noter, corriger ou retirer une note",p:["Sur la fiche : touche la ligne « Pas encore noté / Ta note » sous le titre.","Toutes tes notes : Plus › Mes notes (ou tape « notes » dans la recherche)."],b:"Ouvrir Mes notes",f:()=>{if(window.ouvrirMesNotes)window.ouvrirMesNotes();else location.hash="#mes-notes"}},
 {i:"list-checks",q:"Marquer une saison comme vue",p:["Fiche de la série › choisis la saison.","Ligne « Saison N : x/y vus » › « … » › « Saison N : tout marquer vu ».","Un épisode seul : « … » sur sa ligne, ou le rond devant son numéro."]},
 {i:"bookmark",q:"Retrouver ce que j'ai gardé pour plus tard",p:["Onglet Ma liste (barre du bas).","Sur une fiche : « Ma liste » ajoute ou retire le titre."],b:"Ouvrir Ma liste",f:()=>{const a=document.querySelector('nav.vues a[data-v="ma-liste"]');if(a)a.click()}},
 {i:"hourglass",q:"Savoir pourquoi une demande n'arrive pas",p:["Plus › Demandes : touche la ligne de la demande.","La feuille dit l'étape, la raison (« À venir », « Pas encore trouvé »…) et ce que la station fait seule.","« Relancer la recherche » essaie de nouveau tout de suite."]},
 {i:"captions",q:"Changer la langue ou les sous-titres pendant la lecture",p:["Touche TV en haut de l'écran, à côté de la loupe.","Rubriques « Langue » et « Sous-titres » : touche le choix voulu."],b:"Ouvrir la télécommande",f:()=>{const b=document.getElementById("tv-pastille");if(b)b.click()}},
 {i:"user-round",q:"Passer en profil Enfants (et revenir)",p:["Touche le rond du profil en haut à droite.","Choisis Enfants ; revenir à Parent se fait de la même façon, sans code."],b:"Changer de profil",f:()=>{const b=document.getElementById("d-avatar");if(b)b.click()}},
 {i:"hard-drive",q:"Garder un titre sur le disque ou le protéger du ménage",p:["Fiche du titre › « Plus d'options » › « Garder sur le disque » copie le fichier sur la station (un épisode : « … » sur sa ligne).","Titre arrivé ces 30 derniers jours : fiche › « Gérer ce titre » (en bas) › « Protéger du ménage » : il ne sera jamais proposé à la suppression. Un titre vu : Plus › Bilan › « Vu, à supprimer ? » › « Protéger ».","Tout ce qui est gardé ou supprimé récemment : Plus › Gardés."],b:"Ouvrir Gardés",f:()=>{const a=document.querySelector('#menu-plus [data-mv="gardes"]');if(a)a.click()}},
 {i:"layers",q:"Choisir une autre version d'un film ou d'un épisode",p:["Film de ta médiathèque : fiche › « Version et pistes » › « Choisir la version ». Film pas encore chez toi : « Plus d'options » › « Choisir la version ».","Série : sous la liste des épisodes, « Choisir la version de la saison N ».","Un épisode : « … » sur sa ligne › « Détails de l'épisode » › « Choisir la version de cet épisode ».","Touche une version : la regarder sur la TV ou sur ce téléphone, la prendre pour ta médiathèque, ou « Garder mon choix » (profils adultes)."]},
 /* idees-vague2-b (26/12) : « Ce soir » d'un toucher depuis l'écran d'accueil, et le mode salon */
 {i:"moon",q:"Mettre « Ce soir » sur l'écran d'accueil de l'iPhone",p:["Dans Safari, ouvre l'adresse de la page suivie de /#ce-soir (ou /#reprendre, /#telecommande, /#salon) : le bouton ci-dessous la copie.","Touche Partager, puis « Sur l'écran d'accueil », et nomme l'icône « Ce soir ».","Autre façon : app Raccourcis › nouveau raccourci › « Ouvrir des URL » avec cette adresse, puis « Ajouter à l'écran d'accueil ».","Un vrai widget n'est pas possible pour une page web. Sur Android et sur ordinateur, un appui long (ou clic droit) sur l'icône de la Médiathèque propose aussi « Ce soir » et « Reprendre »."],b:"Copier l'adresse de « Ce soir »",f:()=>{const u=location.origin+"/#ce-soir";const dit=()=>msg("Adresse : "+u);try{navigator.clipboard.writeText(u).then(()=>msg("Adresse copiée : "+u),dit)}catch(e){dit()}}},
 {i:"tv",q:"La télécommande en grand sur la tablette du salon",p:["Touche TV en haut, puis le carré plein écran à côté de la croix.","Sur la tablette, ajoute l'adresse suivie de /#salon à l'écran d'accueil (comme pour « Ce soir »).","Pendant une lecture, l'écran reste allumé si la tablette le permet. Pour sortir : la croix, le geste de retour, ou glisser vers le bas depuis le haut."],b:"Ouvrir le mode salon",f:()=>{if(window.ouvrirSalon)window.ouvrirSalon()}},
];
function aideCommentFaire(){
  const AC=document.getElementById("aide-corps");if(!AC)return;
  AC.innerHTML=`<div class="d-liste d-cf">${CF.map((x,i)=>`<details><summary>${ico(x.i)}<span>${esc(x.q)}</span></summary><ol>${x.p.map(p=>`<li>${esc(p)}</li>`).join("")}</ol>${x.b?`<div class="d-cf-bt"><button type="button" data-cf="${i}">${esc(x.b)}</button></div>`:""}</details>`).join("")}</div>
  <p class="sous">Profil Enfants : dessins animés et films familiaux seulement ; rien ne se supprime depuis ce profil. Taper un mot comme « notes » ou « télécharger » dans la recherche mène aussi à la bonne fonction.</p>`;
}
{const aideB=document.querySelector('#aide [data-ao="pas"]');if(aideB)aideB.textContent="Comment faire…";
 const bA=document.getElementById("b-aide");if(bA)bA.setAttribute("aria-label","Aide : comment faire… et quoi de neuf");   /* remise-en-etat-20261226 : « Premiers pas » retiré le 23/12 */
 const prev=window.ouvrirAide;if(typeof prev==="function")window.ouvrirAide=function(o){prev.apply(this,arguments);if(o!=="neuf")aideCommentFaire()};
 const A=document.getElementById("aide");
 if(A)A.addEventListener("click",e=>{const b=e.target.closest("[data-cf]");if(b){const x=CF[+b.dataset.cf];A.close();setTimeout(()=>x&&x.f(),50);return}
   const o=e.target.closest('[data-ao="pas"]');if(o)setTimeout(aideCommentFaire,0)},true);}
function ouvrirTouches(){
  const f=feuille("d-touches","Raccourcis clavier");const c=f.querySelector(".d-feuille-c")||f;
  c.innerHTML=`<div class="d-touches"><kbd>/</kbd><span>Chercher un titre ou une fonction</span><kbd>Ctrl K</kbd><span>Chercher (Cmd K sur Mac)</span>
    <kbd>Échap</kbd><span>Fermer la fiche, la fenêtre ou la recherche</span><kbd>← →</kbd><span>Passer d'une affiche à l'autre dans une rangée</span>
    <kbd>Entrée</kbd><span>Ouvrir l'affiche sélectionnée</span><kbd>Clic droit</kbd><span>Menu du titre (vu, note, Ma liste…)</span><kbd>?</kbd><span>Cette aide</span></div>`;
  if(!f.open)f.showModal();
}
window.designTouches=ouvrirTouches;
})();

/* 28/12/2026 (session-moonlight, poids du premier paquet) : quatre morceaux de design.js qui ne servent qu'après un geste, sortis pour regagner de la
   marge sous les 170 000 octets compressés du premier paquet. Code inchangé (mêmes lignes), fonctions de design.js par window.designInterne :
   - liste des fonctions trouvables par la loupe (FONCTIONS : posée EN TÊTE, les entrées ajoutées par design.js restent après, même ordre) ;
   - feuille « Réglages » (window.designReglages ; bouchon de bouchons.js jusqu'ici) ;
   - C2 : recherches récentes et filtres des résultats ;
   - C3 : suivi d'une demande comme un colis (suiviColis ; detailDemande l'attend s'il est touché avant). */
(()=>{
"use strict";
const DI=window.designInterne;if(!DI||!DI.FONCTIONS)return;
const {$,$$,ico,feuille,q,panneau,nrm,raccourcis,FONCTIONS,allerPT,enfants,allerVue,allerPlus,apresRech,fermerRecherche,libelleEtat,themeChoisi,styleChoisi,uneAuto,uneSuivante,uneArret}=DI;
/* j : absent du profil Enfants (cet écran n'existe pas chez lui) ; te : nom de l'onglet chez les enfants */
FONCTIONS.unshift(...[
  {m:"mediatheque bibliotheque films series animes chez toi catalogue",t:"Médiathèque",s:"Tout ce qui est chez toi",i:"library",f:allerVue("mediatheque"),j:1},
  {m:"calendrier sorties agenda episodes date bientot",t:"Sorties",te:"Bientôt",s:"Films et séries qui arrivent",i:"calendar-days",f:allerVue("calendrier")},
  {m:"ma liste envie plus tard favoris a voir",t:"Ma liste",s:"Titres gardés pour plus tard",i:"bookmark",f:allerVue("ma-liste"),j:1},
  {m:"demandes demande en route en cours telechargement attente",t:"Demandes",s:"Ce qui est en route",i:"inbox",f:allerPlus("demandes"),j:1},
  {m:"notifications alertes cloche arrivees problemes nouveau",t:"Notifications",s:"Arrivées, sorties, problèmes",i:"bell",f:allerPlus("notifications"),j:1},
  {m:"sante mediatheque liens place disque qualite langues",t:"Santé de la médiathèque",s:"Liens, place, qualité, langues",i:"list-checks",f:allerPlus("sante"),j:1},
  {m:"nuit cette resume matin",t:"Cette nuit",s:"Ce que la station a fait pendant que tu dormais",i:"moon",f:allerPlus("nuit"),j:1},
  {m:"gouts ecarte pas pour moi",t:"Tes goûts",s:"Ce que tu as écarté ou demandé en plus",i:"thumbs-up",f:allerPlus("gouts"),j:1},
  {m:"notes noter note aime adore etoiles mes notes corriger",t:"Mes notes",s:"Changer ou retirer une note",i:"star",f:()=>{fermerRecherche();if(window.ouvrirMesNotes)window.ouvrirMesNotes();else location.hash="#mes-notes"}}   /* pwa-qualite-20261223 : sans entrée d'historique */,
  {m:"telecommande tv tele pause volume langue audio sous titres lecture allumer eteindre",t:"Télécommande",s:"Pause, volume, langue, sous-titres",i:"tv",f:()=>{fermerRecherche();const b=$("#tv-pastille");if(b)b.click()}},
  /* L3-navigation (27/12) : écrans que la loupe ne trouvait pas (« ce soir » menait à l'assistant, « salon » à la télécommande) ; j:1 = absent chez les Enfants */
  {m:"salon tablette grand ecran plein",t:"Mode salon",s:"La télécommande en grand, pour une tablette",i:"tv",f:apresRech("ouvrirSalon")},
  {m:"ce soir soiree quoi regarder",t:"Que regarder ce soir\u00a0?",s:"Trois idées parmi tes titres",i:"moon",f:apresRech("ceSoirOuvrir","")},
  {m:"ensemble deux couple proposer voter",t:"À voir ensemble",s:"Les titres à regarder à deux",i:"users",f:apresRech("ensembleOuvrir"),j:1},
  {m:"voyage vacances partir emporter",t:"Pour le voyage",s:"Trois films à télécharger avant de partir",i:"smartphone",f:apresRech("voyageOuvrir"),j:1},
  {m:"disques disque dvd bluray blu ray copies ranger",t:"Mes disques",s:"Ranger les copies de tes disques",i:"disc-3",f:()=>{fermerRecherche();if(typeof window.disquesOuvrir==="function")window.disquesOuvrir();else msg("Pas encore prêt : réessaie dans un instant.")},j:1},
  {m:"collections sagas realisateurs vitrines",t:"Collections",s:"Sagas, réalisateurs, vitrines",i:"layout-grid",f:allerVue("collections")},
  {m:"telecharger telephone hors ligne train avion vlc infuse",t:"Télécharger sur ce téléphone",s:"Ouvre la fiche du titre puis « Télécharger »",i:"download",f:()=>{q.value="";q.focus();msg("Tape le titre à télécharger, puis touche « Télécharger » dans sa fiche.")},j:1},
  {m:"demander ajouter film serie nouveau",t:"Demander un titre",s:"Tape son nom ici, puis « Demander » dans la fiche",i:"plus",f:()=>{q.value="";q.focus()},j:1},
  {m:"gardes supprimes supprimer remettre disque",t:"Gardés",s:"Gardés sur le disque et supprimés récemment",i:"hard-drive",f:allerVue("gardes"),j:1},
  {m:"bilan visionnage menage place statistiques retrospective",t:"Bilan",s:"Ce que tu as vu, ménage, rétrospective",i:"chart-no-axes-column",f:allerVue("bilan"),j:1},
  {m:"enfants profil parent changer",t:"Changer de profil",s:"Qui regarde ?",i:"user-round",f:()=>{fermerRecherche();$("#d-avatar").click()}},
  {m:"seance bandes annonces cinema semaine",t:"Séance de la semaine",s:"Bandes-annonces des sorties",i:"clapperboard",f:()=>{fermerRecherche();location.href="/w/seance"}},
  {m:"aide comment faire nouveautes quoi de neuf",t:"Aide",s:"Comment faire… et quoi de neuf",i:"circle-help",f:()=>{fermerRecherche();if(window.ouvrirAide)window.ouvrirAide("pas")}},
  /* remise-en-etat-20261226 : mots que la loupe ne trouvait pas (« version », « garder », « protéger », « vu », « prévenir », « streaming ») : la marche à suivre */
  {m:"version versions choisir autre qualite 4k dolby vision prendre",t:"Choisir la version",s:"Fiche du film › Version et pistes (pas encore chez toi : Plus d'options)",i:"layers",f:()=>{q.value="";q.focus();msg("Tape le titre, puis dans sa fiche : « Plus d'options » › « Choisir la version ».")},j:1},
  {m:"garder disque copie proteger protege menage",t:"Garder sur le disque, protéger du ménage",s:"Plus d'options et Gérer ce titre dans la fiche ; la liste : Gardés",i:"hard-drive",f:allerVue("gardes"),j:1},
  {m:"vu non vu marquer vus deja vu",t:"Marquer vu ou non vu",s:"Fiche : la ligne sous le titre ; épisode : le rond devant son numéro",i:"circle-check",f:()=>{q.value="";q.focus();msg("Tape le titre, puis dans sa fiche touche la ligne « vu » sous le titre.")},j:1},
  {m:"prevenir surveiller sortie pas encore sorti alerte",t:"Me prévenir à la sortie",s:"Fiche d'un titre à venir › « Me prévenir »",i:"bell",f:allerVue("calendrier"),j:1},
  {m:"streaming regarder maintenant tout de suite",t:"Regarder en streaming",s:"Fiche › Plus d'options › Regarder en streaming ; épisode : « … »",i:"play",f:()=>{q.value="";q.focus();msg("Tape le titre, puis dans sa fiche : « Plus d'options » › « Regarder en streaming ».")},j:1},
  {m:"assistant envie idee conseil",t:"Demander à l'assistant",s:"« un thriller court en 4K »",i:"mic",f:()=>{const i=$("#as-barre input");if(i)i.focus()}},
]);
const THEMES=[{v:"auto",l:"Automatique",i:"sun-moon"},{v:"clair",l:"Clair",i:"sun"},{v:"sombre",l:"Sombre",i:"moon"}];
const STYLES=[["verre","Verre"],["classique","Classique"]];
function ouvrirReglages(){
  const f=feuille("d-reglages","Réglages");f.classList.add("d-reglages");
  const c=f.querySelector(".d-feuille-c")||f;
  const v=themeChoisi();
  c.innerHTML=`<h3 class="d-groupe">Apparence</h3>
    <div class="d-seg" role="radiogroup" aria-label="Apparence">${THEMES.map(x=>`<button type="button" role="radio" data-theme-v="${x.v}" aria-checked="${x.v===v}">${ico(x.i)}${x.l}</button>`).join("")}</div>
    <p class="d-note">Automatique suit le réglage clair ou sombre de l'appareil. Le choix est gardé sur cet appareil seulement.</p>
    ${document.body.classList.contains("enfants")?"":`<h3 class="d-groupe">Style</h3>
    <div class="d-seg" role="radiogroup" aria-label="Style">${STYLES.map(([x,l])=>`<button type="button" role="radio" data-style-v="${x}" aria-checked="${x===styleChoisi()}">${l}</button>`).join("")}</div>
    <p class="d-note">Verre : boutons en pilule, cartes en verre, barre du bas flottante. Classique : l'aspect d'avant. Gardé sur cet appareil seulement.</p>`}
    ${window.lisibleSeg?window.lisibleSeg():""}
    <h3 class="d-groupe">À la une</h3>
    <div class="d-seg" role="radiogroup" aria-label="Défilement de « À la une »">${[["1","Défile tout seul"],["0","Fixe"]].map(([x,l])=>`<button type="button" role="radio" data-une-auto="${x}" aria-checked="${(uneAuto()?"1":"0")===x}">${l}</button>`).join("")}</div>
    <p class="d-note">« Fixe » : les propositions ne changent qu'au doigt, avec les flèches ou les points.</p>
    <h3 class="d-groupe">Profil</h3>
    <div class="d-liste"><button type="button" class="d-ligne" data-d-reg="profil">${ico("user-round")}<span class="d-lib">Changer de profil<small>Qui regarde ?</small></span></button>${document.body.classList.contains("enfants")?"":`<button type="button" class="d-ligne d-chev" data-d-reg="profils">${ico("sliders-horizontal")}<span class="d-lib">Profils<small>Créer, renommer, couleur, profil enfant ; la TV</small></span></button>`}</div>
    <h3 class="d-groupe">Aide</h3>
    <div class="d-liste"><button type="button" class="d-ligne" data-d-reg="aide">${ico("circle-help")}<span class="d-lib">Comment faire…<small>Les tâches courantes pas à pas</small></span></button></div>`;
  c.onclick=e=>{if(window.lisibleClic&&window.lisibleClic(e,c))return;   /* vague 3, lot 11 : taille du texte (lisible.js) */
    const u=e.target.closest("[data-une-auto]");if(u){try{localStorage.setItem("une-auto",u.dataset.uneAuto)}catch(x){}c.querySelectorAll("[data-une-auto]").forEach(x=>x.setAttribute("aria-checked",String(x===u)));if(u.dataset.uneAuto==="1")uneSuivante();else uneArret();return}
    const sv=e.target.closest("[data-style-v]");if(sv){window.designStyle.choisir(sv.dataset.styleV);c.querySelectorAll("[data-style-v]").forEach(x=>x.setAttribute("aria-checked",String(x===sv)));return}   /* style-verre-session-moonlight */
    const b=e.target.closest("[data-theme-v]");if(b){window.designTheme.choisir(b.dataset.themeV);c.querySelectorAll("[data-theme-v]").forEach(x=>x.setAttribute("aria-checked",String(x===b)));return}
    const r=e.target.closest("[data-d-reg]");if(!r)return;f.close();
    setTimeout(()=>{if(r.dataset.dReg==="profil"){const a=$("#d-avatar");if(a)a.click()}else if(r.dataset.dReg==="profils"){if(window.profilsGerer)window.profilsGerer()}else{const a=$("#b-aide");if(a)a.click()}},60)};
  if(!f.open)f.showModal();
}
window.designReglages=ouvrirReglages;
FONCTIONS.push({m:"reglages réglages apparence theme thème mode clair sombre nuit jour automatique",t:"Réglages",s:"Apparence : clair, sombre ou automatique",i:"settings",f:()=>{fermerRecherche();setTimeout(ouvrirReglages,60)}});
FONCTIONS.push({m:"raccourcis clavier touches ordinateur pc mac",t:"Raccourcis clavier",s:"Sur ordinateur : /, Ctrl K, Échap, flèches",i:"keyboard",f:()=>{fermerRecherche();setTimeout(()=>window.designTouches(),60)}});
FONCTIONS.push({j:1,m:"pour toi suggestions recommandations idees gouts parce que aime interesse",t:"Pour toi",s:"Suggestions d'après tes goûts, et pourquoi",i:"heart-d",f:()=>{fermerRecherche();allerPT()}});
/* ---------- C2 : recherche : recherches récentes (sur cet appareil), filtres des résultats ---------- */
const cleRec=()=>"d-recherches:"+(window.QUI&&window.QUI!=="parent"?window.QUI:profil);   /* pwa-suite-20261224 : par profil du foyer (Parent garde sa clé d'avant) */
function recentes(){try{const l=JSON.parse(stock.get(cleRec())||"[]");return Array.isArray(l)?l.filter(x=>typeof x==="string").slice(0,8):[]}catch(e){return []}}
/* [pur] la plus récente en tête, sans doublon (accents et casse ignorés), 8 au plus */
function ajouterRecente(l,v){v=String(v||"").trim().slice(0,60);if(v.length<2)return l.slice(0,8);const n=nrm(v);return [v].concat(l.filter(x=>nrm(x)!==n)).slice(0,8)}
function noterRecherche(v){stock.set(cleRec(),JSON.stringify(ajouterRecente(recentes(),v)))}
const zRec=document.createElement("div");zRec.id="d-recentes";panneau.insertBefore(zRec,panneau.firstChild);
function rendreRecentes(){
  const l=recentes(),vide=!(q&&q.value.trim());
  zRec.hidden=!vide||!l.length;if(zRec.hidden){zRec.innerHTML="";return}
  zRec.innerHTML=`<div class="d-groupe-t"><span>Recherches récentes</span><button type="button" data-rec-effacer aria-label="Effacer les recherches récentes">Effacer</button></div>
    <div class="d-liste">${l.slice(0,6).map(x=>`<button type="button" class="d-ligne d-chev" data-rec="${esc(x)}">${ico("history")}<span class="d-lib">${esc(x)}</span></button>`).join("")}</div>`;
}
zRec.addEventListener("click",e=>{
  if(e.target.closest("[data-rec-effacer]")){stock.set(cleRec(),"[]");rendreRecentes();q.focus();return}
  const b=e.target.closest("[data-rec]");if(!b)return;q.value=b.dataset.rec;window._immediat=true;q.dispatchEvent(new Event("input"));window._immediat=false;noterRecherche(q.value);
});
if(q){q.addEventListener("input",rendreRecentes);q.addEventListener("keydown",e=>{if(e.key==="Enter")noterRecherche(q.value)})}
new MutationObserver(()=>{if(document.body.classList.contains("d-cherche"))rendreRecentes();else if(RF.type!=="all"||RF.chez||RF.epoque){RF.type="all";RF.chez=false;RF.epoque="";majRF()}}).observe(document.body,{attributes:true,attributeFilter:["class"]});
{const prev=window.ouvrirFiche;if(typeof prev==="function")window.ouvrirFiche=function(o){try{if(document.body.classList.contains("d-cherche")&&q&&q.value.trim().length>=2)noterRecherche(q.value)}catch(e){}return prev.apply(this,arguments)}}
const RF={type:"all",chez:false,epoque:""};
const sR=$("#s-recherche"),lR=$("#l-recherche");
const barreRF=document.createElement("div");barreRF.className="filtres d-rf";barreRF.setAttribute("role","group");barreRF.setAttribute("aria-label","Filtrer les résultats");
barreRF.innerHTML=`<button type="button" class="puce" data-rf="all" aria-pressed="true">Tout</button><button type="button" class="puce" data-rf="movie" aria-pressed="false">Films</button>
  <button type="button" class="puce" data-rf="tv" aria-pressed="false">Séries</button><button type="button" class="puce" data-rf-chez aria-pressed="false">Chez toi</button>
  <select data-rf-ep aria-label="Époque"><option value="">Toutes les années</option><option value="recent">Moins de 3 ans</option><option value="2010">2010 à aujourd'hui</option><option value="2000">Années 2000</option><option value="classique">Avant 2000</option></select>
  <p class="vide" data-rf-rien hidden></p>`;
if(sR&&lR){lR.before(barreRF)}
const rienRF=barreRF.querySelector("[data-rf-rien]");rienRF.remove();
/* [pur] une affiche passe-t-elle les filtres ? t = {type, code, annee} */
function passeRF(t,F,an){
  const a=+t.annee||0,ep=!F.epoque||(a&&(F.epoque==="recent"?a>=an-2:F.epoque==="2010"?a>=2010:F.epoque==="2000"?a>=2000&&a<2010:a<2000));
  return (F.type==="all"||t.type===F.type)&&(!F.chez||/^(bib|disponible|partiel)$/.test(t.code||""))&&!!ep}
function majRF(){
  barreRF.querySelectorAll("[data-rf]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.rf===RF.type)));
  barreRF.querySelector("[data-rf-chez]").setAttribute("aria-pressed",String(RF.chez));barreRF.querySelector("[data-rf-ep]").value=RF.epoque;
  if(!lR)return;const T=$$(":scope>.tuile",lR);let n=0;
  const an=new Date().getFullYear();
  T.forEach(t=>{const ok=passeRF(t.dataset,RF,an);t.classList.toggle("d-rf-non",!ok);if(ok)n++});
  const filtre=RF.type!=="all"||RF.chez||RF.epoque;
  barreRF.hidden=T.length<2&&!filtre;
  if(filtre&&T.length&&!n){rienRF.textContent="Aucun résultat avec ce filtre.";if(!rienRF.isConnected)lR.appendChild(rienRF)}else if(rienRF.isConnected)rienRF.remove();
  const c=$("#c-recherche");if(c&&T.length)c.textContent=" "+(filtre?n+" sur "+T.length:T.length);
}
barreRF.addEventListener("click",e=>{const b=e.target.closest("[data-rf]");if(b){RF.type=b.dataset.rf;majRF();return}if(e.target.closest("[data-rf-chez]")){RF.chez=!RF.chez;majRF()}});
barreRF.querySelector("[data-rf-ep]").addEventListener("change",e=>{RF.epoque=e.target.value;majRF()});
if(lR)new MutationObserver(ms=>{if(ms.some(m=>[...m.addedNodes].some(x=>x.nodeType===1&&x!==rienRF)))majRF()}).observe(lR,{childList:true});
majRF();
/* [pur] étapes d'une demande (objet de /w/vue) en suivi de colis ; pourquoi = explication déjà calculée par detailDemande */
function suiviColis(d,pourquoi){
  const code=d.code||"",E=libelleEtat(d),avenir=E.t==="À venir",souci=code==="echec"||code==="bloque";
  const tr=code==="bloque"&&d.trident,att=!!tr&&typeof tr.court==="string"&&!!tr.court&&!(tr.fusion&&tr.fusion.etat==="erreur"),mauvais=souci&&!att;   /* Trident : fusion possible = doré ; rouge pour les échecs seulement */
  const ici=(code==="disponible"||code==="partiel")?4:(code==="telechargement"||code==="import"||souci)?3:code==="attente"?2:1;
  const dl=code==="telechargement"?[(+d.progres||0)+" %",d.vitesse>0?(+d.vitesse).toFixed(1).replace(".",",")+" Mo/s":"",d.reste_s!=null?"reste "+dur(d.reste_s):""].filter(Boolean).join(" · "):"";
  const sortie=avenir?String(E.s||"").replace(/^Pas encore sorti\s*/,"").replace(/^\(|\)$/g,"").replace(/^le /,"sortie le "):"";
  const E5=[
    {t:"Demandé",s:d.demande_le?"le "+d.demande_le:""},
    {t:avenir?"En attente de la sortie":"Recherche d'une version",s:avenir?(sortie||"date pas encore connue"):code==="introuvable"?"Pas encore trouvée":code==="pause"?"En pause":ici===1?"La station cherche la meilleure version":""},
    {t:"Version choisie",s:code==="attente"?"Attente d'une version encore meilleure (30 min au plus)":d.repli&&ici>2?"Version de repli : une meilleure est recherchée":""},
    {t:"Récupération",s:code==="telechargement"?dl:code==="import"?"Vérification et rangement dans la médiathèque":code==="echec"?"Échec de la récupération":code==="bloque"?(d.trident&&typeof d.trident.court==="string"&&d.trident.court?d.trident.court:"Rangement bloqué"):""},
    {t:"Prêt à regarder",s:code==="partiel"?"En partie : des épisodes manquent encore":ici===4?"Sur la TV et sur ce téléphone":""}];
  const li=E5.map((x,i)=>{const cl=i<ici||(i===4&&ici===4)?"fait":i===ici?(mauvais?"en mauvais":att?"en attention":"en"):"avenir";
    return `<li class="${cl}"${i===ici?' aria-current="step"':""}><span class="d-c-t">${esc(x.t)}</span>${x.s?`<span class="d-c-s">${esc(x.s)}</span>`:""}</li>`}).join("");
  let ensuite=pourquoi||"";
  if(!ensuite){
    if(code==="recherche")ensuite="La recherche prend en général quelques minutes ; une notification arrive quand le titre est prêt.";
    else if(code==="telechargement")ensuite=d.reste_s!=null?"Prêt vers "+new Date(Date.now()+d.reste_s*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})+" (estimation) ; une notification arrive alors.":"Le téléchargement avance ; une notification arrive quand le titre est prêt.";
    else if(code==="import")ensuite="Encore quelques minutes : le fichier est vérifié puis rangé.";
    else if(code==="pause")ensuite="Rien n'est cherché tant que la demande est en pause.";
  }
  return `<ol class="d-colis" aria-label="Suivi de la demande">${li}</ol>${ensuite?`<div class="d-ensuite"><b>Et ensuite ?</b><p>${ensuite}</p></div>`:""}`;
}
DI.suiviColis=suiviColis;
FONCTIONS.pret=1;if(document.body.classList.contains("d-cherche"))raccourcis();
})();
