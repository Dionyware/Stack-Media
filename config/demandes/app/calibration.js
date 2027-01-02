/* calibration.js : écran de mesure de la barre de son (calibration-son-20261231). Ouvert par calibration.html, autonome (aucun script de page.html).
   Principes : micro ouvert SEULEMENT sur un geste (bouton), fermé dès la fin de la mesure (pistes arrêtées, contexte audio fermé) ; aucune minuterie
   au repos ; un seul appel réseau à l'ouverture (GET /w/calibration/etat, pour savoir si le bouton « Lancer la voie » peut servir) ; profil Enfants : rien.
   Partie PURE (calculs) en tête : exécutée par node dans scripts/tests/calibration-son-test.py sur des signaux fabriqués en mémoire. */
(function (racine) {
"use strict";

// ------------------------------------------------------------------ partie pure
const CRAN_MIN = -6, CRAN_MAX = 6;
const CAISSON_ATTENDU_DB = 10;     // LFE à -20 dBFS + gain de +10 dB de la voie LFE à la restitution : le caisson doit sortir 10 dB au-dessus (indicatif)
const MESURE_S = 3, AMORCE_S = 0.3, MARGE_BRUIT_DB = 10;
const VOIES = [   // ordre de la séance ; « groupe » = réglage du menu Samsung qui agit sur la voie
  {id: "FC", nom: "Centre", groupe: "centre"},
  {id: "FL", nom: "Avant gauche", groupe: "avant"},
  {id: "FR", nom: "Avant droite", groupe: "avant"},
  {id: "SL", nom: "Côté gauche", groupe: "cotes"},
  {id: "SR", nom: "Côté droit", groupe: "cotes"},
  {id: "BL", nom: "Arrière gauche", groupe: "arriere"},
  {id: "BR", nom: "Arrière droite", groupe: "arriere"},
  {id: "LFE", nom: "Caisson", groupe: "caisson"}];
const REGLAGES = {centre: "Centre", cotes: "Côtés", arriere: "Arrière", caisson: "Caisson", haut_avant: "Haut avant", haut_arriere: "Haut arrière"};

function puissance(x) { let s = 0; for (let i = 0; i < x.length; i++) s += x[i] * x[i]; return x.length ? s / x.length : 0; }
function db(p) { return p > 0 ? 10 * Math.log10(p) : -Infinity; }
function rmsDb(x) { return db(puissance(x)); }
/* moyenne de blocs (fenêtres de l'analyseur) en puissance ; bruit de fond (dB) retiré en puissance s'il est connu */
function mesureBlocs(blocs, bruitDb) {
  let s = 0, n = 0;
  for (const b of blocs) { s += puissance(b) * b.length; n += b.length; }
  let p = n ? s / n : 0;
  const brut = db(p);
  if (bruitDb != null && isFinite(bruitDb)) p = Math.max(0, p - Math.pow(10, bruitDb / 10));
  return {db: db(p), brut: brut, marge: bruitDb != null && isFinite(bruitDb) ? brut - bruitDb : null};
}
function moyenneDb(liste) {
  const v = liste.filter(x => x != null && isFinite(x));
  if (!v.length) return null;
  return 10 * Math.log10(v.reduce((s, x) => s + Math.pow(10, x / 10), 0) / v.length);
}
function signe(n) { return n > 0 ? "+" + n : n < 0 ? "−" + (-n) : "0"; }
/* écart (dB, voie - cible) -> crans à appliquer, nouveau réglage dans [-6, +6], texte « Arrière : baisse de 1 cran (de 0 à −1) » */
function consigne(reglage, ecartDb, actuel, dbParCran) {
  actuel = Math.max(CRAN_MIN, Math.min(CRAN_MAX, Math.round(actuel || 0)));
  const pas = dbParCran > 0 ? dbParCran : 1;
  let crans = Math.round(-ecartDb / pas);
  if (Object.is(crans, -0)) crans = 0;
  const voulu = actuel + crans, nouveau = Math.max(CRAN_MIN, Math.min(CRAN_MAX, voulu)), butee = nouveau !== voulu;
  const reel = nouveau - actuel, nom = REGLAGES[reglage] || reglage;
  let texte;
  if (reel === 0 && !butee) texte = nom + " : ne touche à rien (" + signe(actuel) + ")";
  else if (reel === 0) texte = nom + " : déjà en butée (" + signe(actuel) + "), impossible d'aller plus loin";
  else texte = nom + " : " + (reel < 0 ? "baisse" : "monte") + " de " + Math.abs(reel) + " cran" + (Math.abs(reel) > 1 ? "s" : "") +
               " (de " + signe(actuel) + " à " + signe(nouveau) + ")" + (butee ? ", butée atteinte" : "");
  return {reglage: reglage, crans: reel, nouveau: nouveau, butee: butee, ecart: Math.round(ecartDb * 10) / 10, texte: texte};
}
/* mesures {FC: dB, FL: dB, …} (dB relatifs du micro), actuels {centre: 0, …}, pas en dB -> consignes par réglage Samsung.
   Référence : la voie centre. Les voies avant G/D n'ont pas de réglage : si elles s'écartent du centre, c'est le Centre qui bouge (puis on remesure
   le centre, nouvelle référence). Côtés et Arrière : moyenne G/D (un seul réglage pour les deux) ; écart G/D signalé au-delà de 2 dB. */
function consignes(m, actuels, dbParCran) {
  actuels = actuels || {};
  const out = [], avis = [];
  const ref = m.FC;
  if (ref == null || !isFinite(ref)) return {consignes: out, avis: ["Mesure d'abord le centre : c'est la référence."]};
  const avant = moyenneDb([m.FL, m.FR]);
  if (avant != null) out.push(consigne("centre", ref - avant, actuels.centre, dbParCran));
  for (const [g, a, b] of [["cotes", "SL", "SR"], ["arriere", "BL", "BR"]]) {
    const moy = moyenneDb([m[a], m[b]]);
    if (moy == null) continue;
    out.push(consigne(g, moy - ref, actuels[g], dbParCran));
    if (m[a] != null && m[b] != null && Math.abs(m[a] - m[b]) > 2)
      avis.push(REGLAGES[g] + " : " + Math.round(Math.abs(m[a] - m[b]) * 10) / 10 + " dB d'écart entre gauche et droite (pas de réglage séparé : vérifie la place des enceintes et la tienne).");
  }
  if (m.FL != null && m.FR != null && Math.abs(m.FL - m.FR) > 2) avis.push("Avant : écart gauche/droite de " + Math.round(Math.abs(m.FL - m.FR) * 10) / 10 + " dB (es-tu bien au milieu ?).");
  if (m.LFE != null && isFinite(m.LFE)) {
    const c = consigne("caisson", m.LFE - ref - CAISSON_ATTENDU_DB, actuels.caisson, dbParCran);
    c.indicatif = true; c.texte += " — indicatif : le micro du téléphone est peu fiable dans le grave, confirme à l'oreille";
    out.push(c);
  }
  return {consignes: out, avis: avis};
}
/* fronts montants d'une série [[t_ms, v], …] : seuil à mi-chemin entre les 2e et 98e centiles (flash ou bip brefs : ~8 % du temps), période réfractaire (ms) */
function fronts(serie, refractaire) {
  if (serie.length < 4) return [];
  const v = serie.map(p => p[1]).slice().sort((a, b) => a - b);
  const bas = v[Math.floor(v.length * 0.02)], haut = v[Math.floor(v.length * 0.98)];
  if (!(haut > bas)) return [];
  const seuil = (bas + haut) / 2, out = [];
  let dernier = -Infinity;
  for (let i = 1; i < serie.length; i++) {
    const [t0, a] = serie[i - 1], [t1, b] = serie[i];
    if (a < seuil && b >= seuil && t1 - dernier >= refractaire) {
      const t = t0 + (t1 - t0) * (seuil - a) / (b - a);   // interpolation entre deux relevés
      out.push(t); dernier = t;
    }
  }
  return out;
}
/* phase moyenne (ms, moyenne circulaire) d'événements périodiques */
function phase(temps, periode) {
  if (!temps.length) return null;
  let s = 0, c = 0;
  for (const t of temps) { const a = 2 * Math.PI * (t % periode) / periode; s += Math.sin(a); c += Math.cos(a); }
  let ph = Math.atan2(s / temps.length, c / temps.length) * periode / (2 * Math.PI);
  return ph < 0 ? ph + periode : ph;
}
/* décalage son - image (ms) : positif = le son arrive APRÈS l'image ; ramené dans [-période/2, période/2[ */
function decalage(tImages, tSons, periode) {
  periode = periode || 1000;
  const a = phase(tImages, periode), b = phase(tSons, periode);
  if (a == null || b == null) return null;
  let d = b - a;
  while (d >= periode / 2) d -= periode;
  while (d < -periode / 2) d += periode;
  return Math.round(d);
}

/* volume de la séance : le bruit rose à -20 dBFS est fort ; on baisse la barre de BAISSE_VOLUME avant la première voie (plancher VOLUME_MIN),
   et on rend à la fin le volume noté au départ. Volume Samsung : 0 à 100. -> null si la saisie n'est pas un volume. */
const BAISSE_VOLUME = 10, VOLUME_MIN = 5;
function volumeSeance(avant) {
  const s = String(avant == null ? "" : avant).trim();
  if (!/^\d{1,3}$/.test(s)) return null;
  const v = parseInt(s, 10);
  if (v > 100) return null;
  const cible = Math.min(v, Math.max(VOLUME_MIN, v - BAISSE_VOLUME));
  return {avant: v, cible: cible,
    texte: cible < v ? "Baisse le volume de la barre à " + cible + " (au lieu de " + v + "), puis touche Continuer."
                     : "Volume déjà bas (" + v + ") : laisse-le à " + v + ", puis touche Continuer.",
    fin: "Remonte le volume de la barre à " + v + ", ton niveau d'avant."};
}

const PUR = {BAISSE_VOLUME, VOLUME_MIN, volumeSeance, CRAN_MIN, CRAN_MAX, CAISSON_ATTENDU_DB, VOIES, REGLAGES, puissance, db, rmsDb, mesureBlocs, moyenneDb, consigne, consignes, fronts, phase, decalage};
if (typeof module !== "undefined" && module.exports) { module.exports = PUR; return; }
racine.Calib = PUR;

// ------------------------------------------------------------------ écran (navigateur seulement)
const $ = s => document.querySelector(s);
const stock = {get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }};
const enfants = (new URLSearchParams(location.search).get("profil") || stock.get("profil")) === "enfants";
const etat = {bruit: null, mesures: {}, route: false, signaux: false, occupe: false, volume: null, volumeOk: false};
const CONTRAINTES = {echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1};

function esc(s) { return String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]); }
function dire(t, sorte) { const m = $("#c-msg"); m.textContent = t; m.className = "msg " + (sorte || ""); }

async function micro(video) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error("Micro indisponible : la page doit être ouverte en https.");
  return navigator.mediaDevices.getUserMedia(video ? {audio: CONTRAINTES, video: {facingMode: "environment", width: 160, height: 120}} : {audio: CONTRAINTES});
}
function fermer(flux, ctx) {
  try { flux && flux.getTracks().forEach(t => t.stop()); } catch (e) {}
  try { ctx && ctx.close(); } catch (e) {}
}
/* chaîne micro -> filtres de bande -> analyseur ; relève des blocs pendant `duree` s après l'amorce. Ferme tout à la fin, même en erreur. */
async function relever(bande, duree) {
  let flux = null, ctx = null;
  try {
    flux = await micro(false);
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state === "suspended") await ctx.resume();
    let n = ctx.createMediaStreamSource(flux);
    for (const [type, f] of bande) {
      for (let i = 0; i < 2; i++) { const b = ctx.createBiquadFilter(); b.type = type; b.frequency.value = f; b.Q.value = 0.7071; n.connect(b); n = b; }
    }
    const an = ctx.createAnalyser(); an.fftSize = 2048; n.connect(an);
    const blocs = [], fen = an.fftSize / ctx.sampleRate * 1000;
    await new Promise(r => setTimeout(r, AMORCE_S * 1000));
    const fin = performance.now() + duree * 1000;
    await new Promise(r => {
      let der = 0;
      const pas = () => {
        const t = performance.now();
        if (t - der >= fen * 0.95) { const x = new Float32Array(an.fftSize); an.getFloatTimeDomainData(x); blocs.push(x); der = t; }
        if (t < fin) setTimeout(pas, 10); else r();
      };
      pas();
    });
    return blocs;
  } finally { fermer(flux, ctx); }
}
const BANDE_VOIES = [["highpass", 500], ["lowpass", 2000]], BANDE_CAISSON = [["highpass", 25], ["lowpass", 100]];

async function occupe(bouton, f) {
  if (etat.occupe) return;
  etat.occupe = true; document.body.classList.add("mesure");
  const t = bouton.textContent; bouton.textContent = "Écoute… 3 s";
  try { await f(); } catch (e) { dire(e && e.name === "NotAllowedError" ? "Micro refusé : autorise-le dans Réglages › Safari › Micro, puis recommence." : (e.message || "Mesure impossible."), "mal"); }
  finally { bouton.textContent = t; etat.occupe = false; document.body.classList.remove("mesure"); }
}

async function mesurerBruit(b) {
  await occupe(b, async () => {
    const r = mesureBlocs(await relever(BANDE_VOIES, MESURE_S));
    etat.bruit = r.db; $("#c-bruit").textContent = "Bruit de fond : " + r.db.toFixed(1) + " dB (relatif)";
    dire("Bruit de fond noté. Micro fermé.", "ok");
  });
}
function volumeConfirme() {
  if (etat.volumeOk) return true;
  dire("D'abord le volume : note-le, baisse la barre comme demandé, puis touche Continuer.", "mal");
  const s = document.getElementById("c-volume"); if (s && s.scrollIntoView) s.scrollIntoView({block: "center"});
  return false;
}
function majVolume() {
  const v = volumeSeance($("#c-vol-avant").value);
  etat.volume = v;
  $("#c-vol-consigne").textContent = v ? v.texte : "Indique le volume affiché par la barre (0 à 100) : il sera noté pour le remettre à la fin.";
  $("#c-bt-vol-ok").disabled = !v || etat.volumeOk;
  $("#c-vol-fin").textContent = v ? v.fin : "Volume d'avant pas encore noté.";
  $("#c-bt-vol-fin").disabled = !v || !etat.volumeOk;
  if (v) stock.set("calib-volume-avant", String(v.avant));
}
function confirmerVolume() {
  if (!etat.volume) return;
  etat.volumeOk = true;
  $("#c-vol-avant").disabled = true; $("#c-bt-vol-ok").disabled = true; $("#c-bt-vol-ok").textContent = "Volume baissé à " + etat.volume.cible;
  $("#c-bt-vol-fin").disabled = false;
  majLancer();
  dire("Volume noté (" + etat.volume.avant + ") et baissé à " + etat.volume.cible + ". N'y touche plus jusqu'à la fin.", "ok");
}
function finVolume() {
  if (!etat.volume) return;
  dire("Volume remis à " + etat.volume.avant + ". Séance terminée.", "ok");
  stock.set("calib-volume-avant", "");
  etat.volumeOk = false; $("#c-vol-avant").disabled = false; $("#c-bt-vol-ok").textContent = "J'ai baissé, Continuer"; majVolume(); majLancer();
}
async function mesurerVoie(id, b) {
  if (!volumeConfirme()) return;
  const v = VOIES.find(x => x.id === id);
  await occupe(b, async () => {
    const r = mesureBlocs(await relever(id === "LFE" ? BANDE_CAISSON : BANDE_VOIES, MESURE_S), id === "LFE" ? null : etat.bruit);
    etat.mesures[id] = r.db;
    const ref = etat.mesures.FC;
    let t = r.db.toFixed(1) + " dB";
    if (id !== "FC" && ref != null) t += " · " + (r.db - ref >= 0 ? "+" : "") + (r.db - ref).toFixed(1) + " dB / centre";
    if (r.marge != null && r.marge < MARGE_BRUIT_DB) t += " · trop près du bruit de fond, monte le volume ou fais le silence";
    $("#r-" + id).textContent = t;
    dire(v.nom + " mesuré. Micro fermé.", "ok");
    afficherConsignes();
  });
}
function actuels() {
  const a = {};
  document.querySelectorAll("select[data-reglage]").forEach(s => { a[s.dataset.reglage] = parseInt(s.value, 10) || 0; });
  return a;
}
function afficherConsignes() {
  const pas = parseFloat($("#c-pas").value) || 1;
  const r = consignes(etat.mesures, actuels(), pas);
  $("#c-consignes").innerHTML = r.consignes.map(c => '<li class="' + (c.crans ? "agir" : "rien") + (c.indicatif ? " indicatif" : "") + '">' + esc(c.texte) +
    ' <small>(' + (c.ecart >= 0 ? "+" : "") + c.ecart + " dB)</small></li>").join("") +
    '<li class="rien">Haut avant et Haut arrière : non mesurables ici (pas de voie haute en LPCM 7.1) : laisse SpaceFit ou juge à l\'oreille avec une démo Atmos.</li>';
  $("#c-avis").innerHTML = r.avis.map(a => "<li>" + esc(a) + "</li>").join("");
}
async function lancer(id, b) {
  if (!etat.route || !etat.signaux || !volumeConfirme()) return;
  b.disabled = true;
  try {
    const r = await fetch("/w/calibration/jouer", {method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json", "X-Requested-With": "demandes"},
      body: JSON.stringify({voie: id})});
    const j = await r.json().catch(() => ({}));
    dire(j.message || (r.ok ? "Lancé." : "Refusé."), j.ok ? "ok" : "mal");
  } catch (e) { dire("La page ne répond pas.", "mal"); }
  finally { setTimeout(() => { b.disabled = false; }, 3000); }
}

/* synchro (informatif) : micro + caméra arrière 12 s, luminance moyenne de l'image et énergie autour de 1 kHz, fronts montants, phase sur 1 s */
async function mesurerSynchro(b) {
  await occupe(b, async () => {
    let flux = null, ctx = null;
    try {
      try { flux = await micro(true); }
      catch (e) { throw new Error("Caméra indisponible pour la page (elle est bloquée par la politique de la page, ou refusée) : mesure de synchro impossible ici. Juge à l'œil avec « synchro » : le bip doit tomber pile sur le flash."); }
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      if (ctx.state === "suspended") await ctx.resume();
      const src = ctx.createMediaStreamSource(new MediaStream(flux.getAudioTracks()));
      const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 1000; bp.Q.value = 4; src.connect(bp);
      const an = ctx.createAnalyser(); an.fftSize = 512; bp.connect(an);
      const vid = document.createElement("video"); vid.muted = true; vid.playsInline = true; vid.srcObject = new MediaStream(flux.getVideoTracks()); await vid.play();
      const cv = document.createElement("canvas"); cv.width = 16; cv.height = 12; const g = cv.getContext("2d", {willReadFrequently: true});
      const lum = [], son = [], x = new Float32Array(an.fftSize), fin = performance.now() + 12000;
      await new Promise(r => {
        const pas = () => {
          const t = performance.now();
          an.getFloatTimeDomainData(x); son.push([t, rmsDb(x)]);
          g.drawImage(vid, 0, 0, 16, 12); const d = g.getImageData(0, 0, 16, 12).data; let s = 0; for (let i = 0; i < d.length; i += 4) s += d[i] + d[i + 1] + d[i + 2]; lum.push([t, s]);
          if (t < fin) requestAnimationFrame(pas); else r();
        };
        requestAnimationFrame(pas);
      });
      const d = decalage(fronts(lum, 500), fronts(son, 500), 1000);
      $("#c-synchro").textContent = d == null ? "Pas assez de flashs ou de bips repérés : vise l'écran, monte un peu le volume, recommence."
        : "Décalage mesuré : son " + (d >= 0 ? "en retard" : "en avance") + " de " + Math.abs(d) + " ms (informatif : ±40 ms de précision au mieux, la caméra du téléphone a son propre retard).";
      dire("Mesure de synchro finie. Micro et caméra fermés.", "ok");
    } finally { fermer(flux, ctx); }
  });
}

function rangees() {
  const opts = Array.from({length: 13}, (_, i) => i - 6).map(n => '<option value="' + n + '"' + (n === 0 ? " selected" : "") + ">" + signe(n) + "</option>").join("");
  $("#c-voies").innerHTML = VOIES.map(v => '<div class="voie card"><div class="v-tete"><b>' + esc(v.nom) + '</b> <small>' + v.id + (v.id === "FC" ? " · référence" : "") + "</small></div>" +
    '<div class="v-bt"><button class="glass" data-lancer="' + v.id + '" disabled>Lancer la voie · bientôt</button><button class="prim" data-mesurer="' + v.id + '">Mesurer 3 s</button></div>' +
    '<div class="v-res" id="r-' + v.id + '" aria-live="polite">—</div></div>').join("");
  $("#c-actuels").innerHTML = ["centre", "cotes", "arriere", "caisson"].map(g => '<label>' + REGLAGES[g] + ' <select data-reglage="' + g + '">' + opts + "</select></label>").join("");
}
function brancher() {
  document.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.mesurer) mesurerVoie(b.dataset.mesurer, b);
    else if (b.dataset.lancer) lancer(b.dataset.lancer, b);
    else if (b.id === "c-bt-bruit") mesurerBruit(b);
    else if (b.id === "c-bt-synchro") { if (volumeConfirme()) mesurerSynchro(b); }
    else if (b.id === "c-bt-vol-ok") confirmerVolume();
    else if (b.id === "c-bt-vol-fin") finVolume();
    else if (b.id === "c-bt-effacer") { etat.mesures = {}; document.querySelectorAll(".v-res").forEach(r => { r.textContent = "—"; }); afficherConsignes(); dire("Mesures effacées."); }
  });
  document.addEventListener("change", e => { if (e.target.matches("select")) afficherConsignes(); });
  $("#c-vol-avant").addEventListener("input", majVolume);
}
async function routePrete() {   // un seul appel à l'ouverture ; 404 (module pas encore branché) = « bientôt »
  try {
    const r = await fetch("/w/calibration/etat", {credentials: "same-origin"});
    if (!r.ok) return;
    const j = await r.json();
    etat.route = !!(j.ok && j.route); etat.signaux = !!j.signaux;
  } catch (e) { return; }
  majLancer();
}
function majLancer() {   // « Lancer » : route prête, signaux présents ET volume baissé confirmé
  document.querySelectorAll("[data-lancer]").forEach(b => {
    const pret = etat.route && etat.signaux;
    b.disabled = !(pret && etat.volumeOk);
    b.textContent = !etat.route ? "Lancer la voie · bientôt" : !etat.signaux ? "Lancer · signaux à fabriquer" : etat.volumeOk ? "Lancer la voie" : "Lancer · baisse d'abord le volume";
  });
}
function demarrer() {
  if (enfants) { document.body.classList.add("enfants"); $("main").innerHTML = '<p class="card">Cet écran n\'est pas pour le profil Enfants.</p>'; return; }
  rangees(); brancher(); afficherConsignes();
  const note = stock.get("calib-volume-avant");   // volume d'avant gardé sur l'appareil : une page rechargée en cours de séance ne le perd pas
  if (note) $("#c-vol-avant").value = note;
  majVolume(); routePrete();
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer); else demarrer();
})(typeof window !== "undefined" ? window : globalThis);
