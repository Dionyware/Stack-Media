/* essais.js (rien-au-repos-20261229) : règle maison « rien au repos » côté page, constats 7, 8, 9 et 22 de la revue du 29/12/2026.
   Fausse page et horloge simulée (fausse-page.js) : aucune page réelle, aucun réseau. usage : node essais.js DOSSIER_APP */
"use strict";
const path=require("path");
const {creer}=require("./fausse-page.js");
const APP=path.resolve(process.argv[2]||path.join(__dirname,"..","..","..","config","demandes","app"));
let OK=0,KO=0;
function verifier(nom,cond,detail){console.log((cond?"  ok  ":"  ÉCHEC  ")+nom+(!cond&&detail!==undefined?" : "+String(typeof detail==="string"?detail:JSON.stringify(detail)).slice(0,300):""));if(cond)OK++;else KO++}
const MIN=60000;
const LECTURE=(pos,pause)=>({joignable:true,volume:{muet:false,niveau:40},lecture:{titre:"La Lanterne du Brouillard",titre_court:"La Lanterne du Brouillard",sous_titre:"2001",pause:!!pause,position:pos,duree:7200,
  affiche:"/w/img/a.jpg",qualite:["4K","Atmos"],audio_actuel:0,st_actuel:null,audio_pistes:[{index:0,libelle:"Français"},{index:1,libelle:"Japonais"}],st_pistes:[{index:0,libelle:"Français"}],intro:false,serie:false}});
const LG={etat:"allumee",appairee:true,sur_la_box:true,age:1};
const sansErreur=(P,nom)=>verifier(nom+" : aucune erreur de script",P.erreurs.length===0,P.erreurs[0]);

async function telecommande(){
  console.log("constat 7 : télécommande (remote.js) et TV LG (tvlg.js)");
  let pos=100,pause=false;
  const P=creer({reponses:{"/w/tv/riche":()=>LECTURE(pause?pos:(pos+=4),pause),"/w/tv/lg":()=>LG},tous:{"#rc-lec .rc-temps span":2}});
  P.charger(APP,"remote.js");P.charger(APP,"tvlg.js");
  P.G.ouvrirRC();await P.avancer(MIN);
  let r=P.repere();await P.avancer(MIN);let d=P.depuis(r);
  const riche=d.requetes.filter(x=>x.chemin==="/w/tv/riche").length,lg=d.requetes.filter(x=>x.chemin==="/w/tv/lg").length;
  verifier("télécommande ouverte, page visible, lecture en cours : l'état est toujours suivi (≈ toutes les 3,5 s)",riche>=14&&riche<=20,riche);
  verifier("TV LG : état suivi toutes les 15 s, télécommande ouverte et page visible",lg>=3&&lg<=5,lg);
  const lec=d.ecritures.filter(x=>x.el==="#rc-lec"&&x.quoi==="innerHTML").length;
  verifier("pendant la lecture, #rc-lec n'est plus réécrit en entier à chaque relecture (0 innerHTML en 1 min)",lec===0,lec);
  const temps=d.ecritures.filter(x=>/rc-temps/.test(x.el)&&x.quoi==="textContent").length,barre=d.ecritures.filter(x=>/rc-barre/.test(x.el)).length;
  verifier("la position et la barre avancent toujours à l'écran",temps>=14&&barre>=14,{temps,barre});
  /* en pause : rien ne change, donc rien ne s'écrit */
  pause=true;await P.avancer(MIN);r=P.repere();await P.avancer(MIN);d=P.depuis(r);
  const ecr=d.ecritures.filter(x=>!/fin |rc-temps/.test(x.el));
  verifier("lecture en pause, même réponse : aucune écriture hors l'heure de fin",ecr.length===0,ecr.slice(0,4));
  /* titre vide (profil Enfants : le serveur ne donne pas le titre de ce qui passe) : jamais de libellé vide ni « undefined » */
  {const sans=()=>{const x=LECTURE(pos,true);x.lecture.titre="";x.lecture.titre_court="";return x};P.reponses["/w/tv/riche"]=sans;await P.avancer(10000);
   const h=P.id("rc-lec").innerHTML;verifier("lecture en cours au titre vide : la télécommande dit « Lecture en cours »",/<div class="t">Lecture en cours<\/div>/.test(h),h.slice(0,200));
   P.reponses["/w/tv/riche"]=()=>LECTURE(pause?pos:(pos+=4),pause);await P.avancer(10000)}
  /* page masquée */
  pause=false;await P.masquer(true);r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("page masquée 10 min, télécommande ouverte : aucune requête",d.requetes.length===0,d.requetes.length+" requêtes, ex. "+(d.requetes[0]||{}).u);
  verifier("page masquée 10 min : aucune écriture dans la page",d.ecritures.length===0,d.ecritures.slice(0,3));
  verifier("page masquée 10 min : aucun réveil de minuteur",d.reveils===0,d.reveils);
  r=P.repere();await P.masquer(false);await P.avancer(500);d=P.depuis(r);
  verifier("retour au premier plan : la télécommande et la TV sont relues tout de suite",d.requetes.some(x=>x.chemin==="/w/tv/riche")&&d.requetes.some(x=>x.chemin==="/w/tv/lg"),d.requetes.map(x=>x.u));
  r=P.repere();await P.avancer(MIN);d=P.depuis(r);
  verifier("puis le suivi reprend son rythme",d.requetes.filter(x=>x.chemin==="/w/tv/riche").length>=14,d.requetes.length);
  P.id("rc").close();r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("télécommande fermée : plus aucune requête",d.requetes.length===0,d.requetes.length);
  sansErreur(P,"télécommande");
}

async function salon(){
  console.log("constat 7 : mode Salon (salon.js)");
  let pos=100;
  const P=creer({reponses:{"/w/tv/riche":()=>LECTURE(pos+=4),"/w/tv/lg":()=>LG},nuls:["#rc-salon"]});
  P.charger(APP,"salon.js");
  P.G.ouvrirSalon();await P.avancer(MIN);
  let r=P.repere();await P.avancer(MIN);let d=P.depuis(r);
  verifier("Salon ouvert, page visible : l'état est toujours suivi",d.requetes.filter(x=>x.chemin==="/w/tv/riche").length>=14&&d.requetes.filter(x=>x.chemin==="/w/tv/lg").length>=3,d.requetes.length);
  await P.masquer(true);r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("page masquée 10 min, Salon ouvert : aucune requête",d.requetes.length===0,d.requetes.length+" requêtes, ex. "+(d.requetes[0]||{}).u);
  verifier("page masquée 10 min : aucune écriture, aucun réveil",d.ecritures.length===0&&d.reveils===0,{e:d.ecritures.length,v:d.reveils});
  r=P.repere();await P.masquer(false);await P.avancer(500);d=P.depuis(r);
  verifier("retour au premier plan : relu tout de suite",d.requetes.some(x=>x.chemin==="/w/tv/riche")&&d.requetes.some(x=>x.chemin==="/w/tv/lg"),d.requetes.map(x=>x.u));
  sansErreur(P,"Salon");
}

async function pastilleEtQuota(){
  console.log("constat 8 : pastille TV et quota (tv.js)");
  let message="Quota atteint : reprise dans 40 min";
  const P=creer({reponses:{"/w/tv/etat":()=>({joignable:true,lecture:null}),"/w/quota":()=>({message}),"/w/nouveautes":()=>({entrees:[]})},stock:{"aide-vue":"1"},nuls:["#quota-bandeau","#box-retour","#aide-bandeau"],
    globaux:{optFiche:()=>null}});
  /* le bandeau du quota : créé par insertAdjacentHTML dans la vraie page ; ici il « existe » dès la première insertion */
  P.charger(APP,"tv.js");
  await P.avancer(3000);
  P.nuls.delete("#quota-bandeau");
  let r=P.repere();await P.avancer(30*MIN);let d=P.depuis(r);
  verifier("page visible, 30 min sans geste : aucune requête /w/tv/etat",d.requetes.filter(x=>x.chemin==="/w/tv/etat").length===0,d.requetes.filter(x=>x.chemin==="/w/tv/etat").length);
  verifier("page visible, 30 min sans geste : aucune requête /w/quota",d.requetes.filter(x=>x.chemin==="/w/quota").length===0,d.requetes.filter(x=>x.chemin==="/w/quota").length);
  verifier("page visible, 30 min sans geste : aucune écriture",d.ecritures.length===0,d.ecritures.slice(0,3));
  r=P.repere();P.emettre("window","pointerdown");await P.avancer(200);d=P.depuis(r);
  verifier("au premier geste, la pastille et le quota sont relus (une fois chacun)",d.requetes.filter(x=>x.chemin==="/w/tv/etat").length===1&&d.requetes.filter(x=>x.chemin==="/w/quota").length===1,d.requetes.map(x=>x.u));
  const b1=P.ecritures.filter(x=>x.el==="#quota-bandeau"&&x.quoi==="innerHTML").length;
  verifier("le bandeau du quota est écrit",b1===1,b1);
  r=P.repere();for(let i=0;i<5;i++){P.emettre("window","pointerdown");await P.avancer(2000)}d=P.depuis(r);
  verifier("gestes rapprochés : pas de nouvelle requête (60 s et 5 min)",d.requetes.length===0,d.requetes.length);
  await P.avancer(6*MIN);r=P.repere();P.emettre("window","keydown");await P.avancer(200);d=P.depuis(r);
  verifier("même message de quota : le bandeau n'est pas réécrit",d.requetes.some(x=>x.chemin==="/w/quota")&&d.ecritures.filter(x=>x.el==="#quota-bandeau").length===0,d.ecritures.slice(0,3));
  message="Quota atteint : reprise dans 20 min";await P.avancer(6*MIN);r=P.repere();P.emettre("window","pointerdown");await P.avancer(200);d=P.depuis(r);
  verifier("message changé : le bandeau est réécrit une fois",d.ecritures.filter(x=>x.el==="#quota-bandeau"&&x.quoi==="innerHTML").length===1,d.ecritures.slice(0,3));
  await P.avancer(10*MIN);r=P.repere();P.emettre("document","retour-app");await P.avancer(200);d=P.depuis(r);
  verifier("retour dans l'application : relus",d.requetes.some(x=>x.chemin==="/w/tv/etat")&&d.requetes.some(x=>x.chemin==="/w/quota"),d.requetes.map(x=>x.u));
  await P.masquer(true);r=P.repere();P.emettre("window","pointerdown");await P.avancer(60*MIN);d=P.depuis(r);
  verifier("page masquée 1 h : aucune requête, aucune écriture, aucun réveil",d.requetes.length===0&&d.ecritures.length===0&&d.reveils===0,{r:d.requetes.length,e:d.ecritures.length,v:d.reveils});
  /* ancien panneau « Télé du salon » (repli sans télécommande) : suivi seulement ouvert et visible */
  await P.masquer(false);P.G.ouvrirRC=undefined;P.id("tv-pastille").onclick();await P.avancer(MIN);
  r=P.repere();await P.avancer(MIN);d=P.depuis(r);
  verifier("panneau TV ouvert et visible : suivi toutes les 10 s",d.requetes.filter(x=>x.chemin==="/w/tv/etat").length>=5,d.requetes.length);
  await P.masquer(true);r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("panneau TV ouvert, page masquée 10 min : aucune requête",d.requetes.length===0,d.requetes.length);
  r=P.repere();await P.masquer(false);await P.avancer(500);d=P.depuis(r);
  verifier("panneau TV : relu au retour",d.requetes.some(x=>x.chemin==="/w/tv/etat"),d.requetes.map(x=>x.u));
  /* profil Enfants : le serveur vide le titre de ce qui passe sur la TV (correctif/profils-enfants-20261229) : jamais de libellé vide */
  P.reponses["/w/tv/etat"]=()=>({joignable:true,lecture:{titre:"",position:60,duree:600,pause:false,audio:[],soustitres:[],audio_actuel:0,st_actuel:null}});
  await P.avancer(11000);
  const corps=P.id("tv-corps").innerHTML;
  verifier("lecture en cours au titre vide : le panneau TV dit « Lecture en cours »",/<p class="tv-titre">Lecture en cours<\/p>/.test(corps),corps.slice(0,120));
  sansErreur(P,"tv.js");
}

async function disques(){
  console.log("constat 8 : Mes disques (mes_disques.js)");
  let encours=[];
  const P=creer({reponses:{"/w/mes-disques":()=>({ok:true,pret:true,maj:1767000000,dossier:"arrivee-disques",comparer:[],a_preciser:[],en_cours:encours,refuses:[],ranges:[],copies:{}})},
    nuls:["#vue-disques","#i-disc-3","#menu-plus"],globaux:{montrerVue(){}}});
  P.charger(APP,"mes_disques.js");
  P.G.montrerVue("disques");P.crees.find(e=>e.id==="vue-disques").hidden=false;await P.avancer(2000);
  let r=P.repere();await P.avancer(30*MIN);let d=P.depuis(r);
  verifier("écran Mes disques visible, rien en cours, 30 min sans geste : aucune requête",d.requetes.length===0,d.requetes.length);
  verifier("… et aucun réveil de minuteur",d.reveils===0,d.reveils);
  r=P.repere();P.emettre("window","pointerdown");await P.avancer(200);d=P.depuis(r);
  verifier("au premier geste (lecture de plus de 60 s) : relu une fois",d.requetes.length===1,d.requetes.length);
  r=P.repere();P.emettre("window","pointerdown");await P.avancer(200);d=P.depuis(r);
  verifier("geste suivant tout de suite après : pas de requête",d.requetes.length===0,d.requetes.length);
  /* un fichier réellement en cours : le suivi de la minute tourne, page visible seulement */
  encours=[{id:"a",titre:"Les Sables de Verre",nom:"Les Sables de Verre (2031).mkv",phrase:"En cours de rangement.",actif:true}];
  await P.avancer(2*MIN);P.emettre("window","pointerdown");await P.avancer(200);
  r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("un fichier « En cours » : relu chaque minute, page visible",d.requetes.length>=9&&d.requetes.length<=11,d.requetes.length);
  await P.masquer(true);r=P.repere();await P.avancer(30*MIN);d=P.depuis(r);
  verifier("un fichier « En cours », page masquée 30 min : aucune requête, aucun réveil",d.requetes.length===0&&d.reveils===0,{r:d.requetes.length,v:d.reveils});
  r=P.repere();await P.masquer(false);await P.avancer(500);d=P.depuis(r);
  verifier("retour au premier plan avec un suivi en cours : relu tout de suite",d.requetes.length===1,d.requetes.length);
  encours=[];await P.avancer(2*MIN);r=P.repere();await P.avancer(30*MIN);d=P.depuis(r);
  verifier("suivi terminé : le minuteur s'arrête de lui-même",d.requetes.length===0&&d.reveils===0,{r:d.requetes.length,v:d.reveils});
  sansErreur(P,"Mes disques");
}

async function heures(){
  console.log("constats 8 et 9 : heures du profil Enfants (heures_enfants.js)");
  const t0=1767000000;
  const etat=(bascule,permis)=>({ok:true,permis,titre:permis?"":"C'est fini pour aujourd'hui",message:permis?"":"La télé revient demain.",bascule,plage:{actif:true,debut:"08:00",fin:"19:00"},encore:{actif:false,dernier:false,fini:false}});
  /* 8 : plus de lecture toutes les 5 min, page visible sans geste */
  {let P=creer({profil:"enfants",reponses:{"/w/enfants/heures":()=>etat(t0+5*3600,true)},nuls:["#he-bandeau","#vue-accueil #d-une"]});
   P.charger(APP,"heures_enfants.js");await P.avancer(5000);
   verifier("profil Enfants : l'état est lu à l'ouverture",P.requetes.length===1,P.requetes.length);
   let r=P.repere();await P.avancer(60*MIN);let d=P.depuis(r);
   verifier("page visible, 1 h sans geste, changement d'heure lointain : aucune requête",d.requetes.length===0,d.requetes.length);
   r=P.repere();P.emettre("window","pointerdown");await P.avancer(200);d=P.depuis(r);
   verifier("au premier geste (lecture de plus de 5 min) : relu une fois",d.requetes.length===1,d.requetes.length);
   r=P.repere();P.emettre("window","pointerdown");await P.avancer(200);d=P.depuis(r);
   verifier("geste suivant tout de suite après : pas de requête",d.requetes.length===0,d.requetes.length);
   sansErreur(P,"heures (repos)")}
  /* 9 : heure du changement passée et station injoignable */
  {let enLigne=true;
   let P=creer({profil:"enfants",reponses:{"/w/enfants/heures":()=>enLigne?etat(t0+600,true):null},nuls:["#he-bandeau","#vue-accueil #d-une"]});
   P.charger(APP,"heures_enfants.js");await P.avancer(5000);
   enLigne=false;
   let r=P.repere();await P.avancer(9*MIN);let d=P.depuis(r);
   verifier("avant l'heure du changement : aucune requête",d.requetes.length===0,d.requetes.length);
   r=P.repere();await P.avancer(2*MIN);d=P.depuis(r);
   verifier("à l'heure du changement, hors connexion : la page dit quand même « C'est fini pour aujourd'hui »",P.body.classList.contains("he-repos"),[...P.body.classList._S]);
   verifier("à l'heure du changement : une seule tentative de lecture dans la première minute (deux avant)",d.requetes.length===1,d.requetes.length);
   r=P.repere();await P.avancer(120*MIN);d=P.depuis(r);
   verifier("hors connexion 2 h après l'heure, page visible : les essais s'espacent (10 au plus, 120 avant)",d.requetes.length>=3&&d.requetes.length<=10,d.requetes.length);
   const ecarts=d.requetes.slice(1).map((x,i)=>x.t-d.requetes[i].t);
   verifier("… jamais plus d'un essai par minute, puis un par demi-heure au plus",ecarts.every(e=>e>=MIN-2000)&&ecarts[ecarts.length-1]>=29*MIN,ecarts.map(e=>Math.round(e/1000)));
   await P.masquer(true);r=P.repere();await P.avancer(120*MIN);d=P.depuis(r);
   verifier("hors connexion, page masquée 2 h : aucune requête, aucune écriture, aucun réveil",d.requetes.length===0&&d.ecritures.length===0&&d.reveils===0,{r:d.requetes.length,e:d.ecritures.length,v:d.reveils});
   enLigne=true;P.reponses["/w/enfants/heures"]=()=>etat(Math.floor(P.t/1000)+12*3600,false);
   r=P.repere();await P.masquer(false);await P.avancer(2000);d=P.depuis(r);
   verifier("retour au premier plan, station revenue : relu une fois, l'état suit le serveur",d.requetes.length===1&&P.body.classList.contains("he-repos"),d.requetes.length);
   r=P.repere();await P.avancer(60*MIN);d=P.depuis(r);
   verifier("puis plus rien jusqu'au prochain changement",d.requetes.length===0,d.requetes.length);
   sansErreur(P,"heures (hors connexion)")}
  /* 9 bis : hors des heures (bandeau affiché), l'heure du retour passe pendant que la station est injoignable : c'est là que main relisait chaque minute */
  {let enLigne=true;
   let P=creer({profil:"enfants",reponses:{"/w/enfants/heures":()=>enLigne?etat(t0+600,false):null},nuls:["#he-bandeau","#vue-accueil #d-une"]});
   P.charger(APP,"heures_enfants.js");await P.avancer(5000);enLigne=false;
   verifier("hors des heures : « C'est fini pour aujourd'hui » est affiché",P.body.classList.contains("he-repos"));
   await P.avancer(11*MIN);
   verifier("l'heure du retour passe, hors connexion : la télé est rendue sans attendre la station",!P.body.classList.contains("he-repos"));
   let r=P.repere();await P.avancer(120*MIN);let d=P.depuis(r);
   verifier("bandeau affiché, hors connexion 2 h, page visible : essais espacés (10 au plus ; un par minute avant)",d.requetes.length<=10,d.requetes.length);
   await P.masquer(true);r=P.repere();await P.avancer(120*MIN);d=P.depuis(r);
   verifier("bandeau affiché, hors connexion, page masquée 2 h : aucune requête, aucun réveil (un par minute avant)",d.requetes.length===0&&d.reveils===0,{r:d.requetes.length,v:d.reveils});
   sansErreur(P,"heures (bandeau, hors connexion)")}
  /* la bascule normale reste servie : à l'heure dite, la page relit et suit */
  {let n=0;
   let P=creer({profil:"enfants",reponses:{"/w/enfants/heures":()=>(n++,n===1?etat(t0+600,true):etat(t0+13*3600,false))},nuls:["#he-bandeau","#vue-accueil #d-une"]});
   P.charger(APP,"heures_enfants.js");await P.avancer(5000);
   let r=P.repere();await P.avancer(15*MIN);let d=P.depuis(r);
   verifier("heure du changement, station joignable : une lecture, « C'est fini » affiché",d.requetes.length===1&&P.body.classList.contains("he-repos"),d.requetes.length);
   sansErreur(P,"heures (bascule)")}
}

async function ensemble(){
  console.log("constat 22 : « Choisir ensemble » (ensemble.js)");
  const soiree={ok:true,autre:{nom:"Camille"},soiree:{id:"s1",complet:false,par_moi:true,par:"Parent",moi_n:1,autre_n:0,total:5,idees:[{type:"movie",tmdb:1,titre:"A",ligne:"2001",mon_vote:"oui"}]}};
  const P=creer({reponses:{"/w/ensemble":()=>({ok:true,autre:{nom:"Camille"},ensemble:[],recues:[],envoyees:[],reponses:[]}),"/w/ensemble/soiree":()=>soiree},nuls:["#en-soiree","#en-ligne","#en-ligne-liste","#en-bloc"],
    globaux:{}});
  P.G.designFeuille=(id)=>P.id(id);
  P.charger(APP,"ensemble.js");await P.avancer(3000);
  P.G.ensembleChoisir();await P.avancer(MIN);
  let r=P.repere();await P.avancer(MIN);let d=P.depuis(r);
  const n=d.requetes.filter(x=>x.chemin==="/w/ensemble/soiree").length;
  verifier("feuille ouverte, on attend l'autre, page visible : le vote est relu toutes les 4 s",n>=13&&n<=16,n);
  await P.masquer(true);r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("page masquée 10 min, feuille ouverte : aucun réveil (150 avant)",d.reveils===0,d.reveils);
  verifier("page masquée 10 min : aucune requête, aucune écriture",d.requetes.length===0&&d.ecritures.length===0,{r:d.requetes.length,e:d.ecritures.length});
  r=P.repere();await P.masquer(false);await P.avancer(500);d=P.depuis(r);
  verifier("retour au premier plan : le vote est relu tout de suite",d.requetes.filter(x=>x.chemin==="/w/ensemble/soiree").length===1,d.requetes.map(x=>x.u));
  r=P.repere();await P.avancer(MIN);d=P.depuis(r);
  verifier("puis la relecture toutes les 4 s reprend",d.requetes.length>=13,d.requetes.length);
  P.id("en-deux").close();r=P.repere();await P.avancer(10*MIN);d=P.depuis(r);
  verifier("feuille fermée : plus rien",d.requetes.length===0&&d.reveils===0,{r:d.requetes.length,v:d.reveils});
  sansErreur(P,"ensemble");
}

async function bandeAnnonce(){
  console.log("constat 22 : bande-annonce muette d'« À la une » (affiche.js)");
  const P=creer({reponses:{"/w/medias/index":()=>({ba:[603],logos:[],noms:{}}),"/w/top-maison":()=>({items:[]})},nuls:["#s-recents","#af-apercu","#d-une .af-video"],tous:{},
    globaux:{garder:()=>"k"}});
  const une=P.id("d-une"),carte=une.querySelector("[data-k]"),box=une.querySelector(".d-une-img");
  carte.dataset.k="movie:603|x";
  /* la vidéo posée dans la boîte devient « #d-une .af-video » */
  let video=null;
  const vraiCreer=P.document.createElement;
  P.document.createElement=t=>{const e=vraiCreer(t);if(t==="video")video=e;return e};
  const vraiChercher=P.document.querySelector;
  P.G.$=s=>P.document.querySelector(s);
  P.document.querySelector=s=>{if(s==="#d-une .af-video")return video&&video.isConnected&&video._pose?video:null;return vraiChercher(s)};
  P.document.querySelectorAll=s=>{if(s==="#d-une .af-video")return video&&video.isConnected&&video._pose?[video]:[];return []};
  P.charger(APP,"affiche.js");
  P.emettre("document","DOMContentLoaded");
  await P.avancer(200);
  return {P,une,box,get video(){return video}};
}
async function bandeAnnonceEssai(){
  const C=await bandeAnnonce(),P=C.P;
  await P.avancer(3000);
  const v=C.video;
  verifier("« À la une » : la bande-annonce muette démarre ≈ 2 s après l'affichage",!!v&&v.paused===false,v?"en pause":"pas de vidéo");
  if(!v){sansErreur(P,"affiche.js");return}
  v._pose=true;
  await P.avancer(7000);
  await P.masquer(true);
  verifier("page masquée : la lecture est mise en pause",v.paused===true);
  let r=P.repere();await P.avancer(5*MIN);let d=P.depuis(r);
  verifier("page masquée 5 min : rien n'est retiré ni réécrit dans la page (fondu et retrait avant)",d.ecritures.length===0,d.ecritures.slice(0,4));
  verifier("page masquée 5 min : aucun réveil de minuteur",d.reveils===0,d.reveils);
  verifier("la vidéo est toujours là au retour",v.isConnected===true);
  r=P.repere();await P.masquer(false);await P.avancer(1000);
  verifier("retour au premier plan : la lecture reprend",v.paused===false);
  await P.avancer(15000);
  verifier("les 30 s reprennent où elles en étaient : encore à l'écran 16 s après le retour (10 s vues avant)",v.isConnected===true);
  await P.avancer(8000);
  verifier("puis retour à l'image : la vidéo est retirée après ses 30 s visibles",v.isConnected===false);
  sansErreur(P,"affiche.js");
}

(async()=>{
  const seuls=process.argv.slice(3);
  const T={telecommande,salon,tv:pastilleEtQuota,disques,heures,ensemble,ba:bandeAnnonceEssai};
  for(const [n,f] of Object.entries(T)){if(seuls.length&&!seuls.includes(n))continue;try{await f()}catch(e){verifier(n+" : l'essai va au bout",false,String(e&&e.stack||e))}}
  console.log(`\n${OK+KO} vérifications, ${OK} réussies, ${KO} en échec`);
  process.exit(KO?1:0);
})();
