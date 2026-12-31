#!/usr/bin/env python3
"""29/12/2026 : le message de résultat (#msg) au-dessus de la fiche et des feuilles.
Une fenêtre ouverte par showModal() est dans la couche supérieure du navigateur : un #msg resté sous <body> (z-index 50) passe DERRIÈRE,
et un refus ou un échec lancé depuis la fiche ne se voyait pas (« rien ne se passe »). Le message va donc DANS la fenêtre modale ouverte
en dernier, le temps de l'affichage, puis revient sous <body> (même voie que le toast « Annuler » de vus.js).
Essai HORS LIGNE, sans navigateur : le bloc msg() de page.html est exécuté par node sur un DOM minimal simulé. Aucune requête.
Usage : python3 -I pwa-msg-couche-20261229-tests.py [DOSSIER_APP]"""
import json, os, re, shutil, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "config", "demandes", "app"))
NODE = shutil.which("node")
OK = KO = 0


def verifier(nom, cond, detail=""):
    global OK, KO
    print(("  ok  " if cond else "  ÉCHEC  ") + nom + ((" : " + str(detail)[:300]) if detail and not cond else ""))
    OK, KO = OK + bool(cond), KO + (not cond)


with open(os.path.join(APP, "page.html"), encoding="utf-8") as f:
    ph = f.read()

print("1. lecture de page.html")
verifier("#msg reste un élément de la page, annoncé (role=status, aria-live=polite)", '<div id="msg" role="status" aria-live="polite"></div>' in ph)
verifier("style de base inchangé (fixe, marge de sécurité de l'iPhone, caché au repos)",
         re.search(r"#msg\{position:fixed;left:50%;bottom:calc\(var\(--nav-h\) \+ 14px \+ env\(safe-area-inset-bottom\)\);[^}]*display:none;z-index:50\}", ph))
verifier("styles Classique et Verre toujours portés par #msg seul (valables dans une fenêtre)", "#msg.err{border-left-color:var(--bad)}" in ph and "#msg.m-sort{opacity:0" in ph)
verifier("pas de popover (inerte hors de la fenêtre modale, et trop récent pour les vieux iPhone)", "showPopover" not in ph and 'popover=' not in ph)
deb = ph.find("\nfunction msg(t,type){")
fin = ph.find("\nfunction dur(s){")
bloc = ph[deb:fin] if 0 <= deb < fin else ""
# le bloc commence aux déclarations qui précèdent msg() si elles existent (commentaire du 29/12)
d0 = ph.find("\n/* 29/12 (message au-dessus des fenêtres)")
if 0 <= d0 < deb:
    bloc = ph[d0:fin]
verifier("bloc msg() trouvé dans page.html", bool(bloc), "function msg(t,type) … function dur(s)")

print("2. comportement (node, DOM minimal simulé, titres inventés)")
JS = r"""
let T=0,ID=0;const Q=new Map();
globalThis.setTimeout=(f,d)=>{Q.set(++ID,{f,t:T+(d||0)});return ID};globalThis.clearTimeout=i=>{Q.delete(i)};
const avancer=d=>{const fin=T+d;for(;;){let k=null;for(const [i,x] of Q)if(x.t<=fin&&(k===null||x.t<Q.get(k).t))k=i;if(k===null)break;const x=Q.get(k);Q.delete(k);T=x.t;x.f()}T=fin};
class El{constructor(tag){this.tagName=tag;this.children=[];this.parentNode=null;this.style={};this.className="";this.textContent="";this._l={};this._at={};this.id="";
    const e=this;this.classList={add:c=>{if(!e.classList.contains(c))e.className=(e.className+" "+c).trim()},remove:c=>{e.className=e.className.split(/\s+/).filter(x=>x&&x!==c).join(" ")},contains:c=>e.className.split(/\s+/).includes(c)}}
  appendChild(c){if(c.parentNode)c.parentNode.children=c.parentNode.children.filter(x=>x!==c);c.parentNode=this;this.children.push(c);return c}
  remove(){if(this.parentNode){this.parentNode.children=this.parentNode.children.filter(x=>x!==this);this.parentNode=null}}
  contains(x){for(;x;x=x.parentNode)if(x===this)return true;return false}
  get isConnected(){return document.documentElement.contains(this)}
  addEventListener(t,f){(this._l[t]=this._l[t]||[]).push(f)}
  emettre(t){(this._l[t]||[]).forEach(f=>f({type:t,target:this}))}
  setAttribute(k,v){this._at[k]=String(v)}getAttribute(k){return k in this._at?this._at[k]:null}hasAttribute(k){return k in this._at}removeAttribute(k){delete this._at[k]}
  matches(s){return s==="dialog[open]"?this.tagName==="dialog"&&this.hasAttribute("open"):s==="dialog"?this.tagName==="dialog":false}
  set innerHTML(v){this.children.forEach(c=>c.parentNode=null);this.children=[]}
  click(){this.emettre("click")}}
const tous=(r,a=[])=>{r.children.forEach(c=>{a.push(c);tous(c,a)});return a};
class Dialogue extends El{constructor(){super("dialog")}
  showModal(){if(this.hasAttribute("open"))throw new Error("InvalidStateError");this.setAttribute("open","");COUCHE.push(this)}
  close(){if(!this.hasAttribute("open"))return;this.removeAttribute("open");COUCHE=COUCHE.filter(d=>d!==this);const d=this;setTimeout(()=>{d.emettre("close");if(d.isConnected)document.emettre("close")},0)}
  get open(){return this.hasAttribute("open")}}
let COUCHE=[];
const html=new El("html"),body=new El("body");html.appendChild(body);
const L={};
globalThis.HTMLDialogElement=Dialogue;
globalThis.document={documentElement:html,body,_l:{},
  querySelector:s=>s[0]==="#"?tous(html).find(e=>e.id===s.slice(1))||null:null,
  getElementById:i=>tous(html).find(e=>e.id===i)||null,
  querySelectorAll:s=>tous(html).filter(e=>e.matches(s)),
  createElement:t=>t==="dialog"?new Dialogue():new El(t),
  addEventListener(t,f){(this._l[t]=this._l[t]||[]).push(f)},emettre(t){(this._l[t]||[]).forEach(f=>f({type:t}))}};
globalThis.window=globalThis;
const $=s=>document.querySelector(s);
const fiche=new Dialogue();fiche.id="fiche";body.appendChild(fiche);
const m0=new El("div");m0.id="msg";m0.setAttribute("role","status");m0.setAttribute("aria-live","polite");body.appendChild(m0);
__BLOC__
/* visible = affiché, attaché, et pas derrière la couche supérieure : dans la fenêtre modale du dessus, ou sous body si aucune n'est ouverte */
const haut=()=>COUCHE[COUCHE.length-1]||null;
const visible=()=>{const m=m0;if(m.style.display!=="block"||!m.isConnected)return false;const h=haut();return h?h.contains(m):true};
const R={};
/* a. sans fenêtre : comme avant */
msg("Demande envoyée : « Le Phare aux Corbeaux ».");R.a_visible=visible()&&m0.parentNode===body;R.a_classe=m0.className==="";
avancer(5400);R.a_tient=visible();avancer(300);R.a_parti=m0.style.display==="none";
/* b. fiche ouverte : refus lancé depuis la fiche */
fiche.showModal();msg("Refus : « La Nuit des Sémaphores » est déjà gardé.");
R.b_visible=visible();R.b_err=m0.className==="err";R.b_texte=m0.textContent==="Refus : « La Nuit des Sémaphores » est déjà gardé.";
R.b_vivant=m0.getAttribute("aria-live")==="polite"&&m0.getAttribute("role")==="status"&&$("#msg")===m0;
avancer(8900);R.b_tient=visible();avancer(300);R.b_parti=m0.style.display==="none";R.b_rendu=m0.parentNode===body;
/* c. clic qui ferme, dans la fiche */
msg("Échec : service injoignable");R.c_visible=visible();m0.click();R.c_ferme=m0.style.display==="none";R.c_rendu=m0.parentNode===body;
/* d. feuille par-dessus la fiche : la feuille est créée AVANT la fiche dans le document (l'ordre du document ne suffit pas) */
const feuille=new Dialogue();feuille.id="d-conf";feuille.className="d-feuille";body.children.unshift(feuille);feuille.parentNode=body;
feuille.showModal();msg("Impossible : « Les Jardins de Brumaire » n'a qu'une version.");R.d_visible=visible()&&feuille.contains(m0);
/* e. la feuille se ferme pendant l'affichage : le message reste visible, dans la fiche */
feuille.close();avancer(1);R.e_visible=visible()&&fiche.contains(m0);
/* f. une feuille s'ouvre APRÈS le message : il passe dedans */
feuille.showModal();R.f_visible=visible()&&feuille.contains(m0);
/* g. tout se ferme (Échap : pas d'appel à close(), seulement l'événement) : le message reste lisible sur la page */
feuille.close();avancer(1);fiche.removeAttribute("open");COUCHE=[];fiche.emettre("close");document.emettre("close");R.g_visible=visible()&&m0.parentNode===body;
m0.click();
/* h. une feuille qui réécrit tout son contenu ne perd pas le message suivant */
feuille.showModal();msg("Fait.","ok");R.h_ok=visible()&&m0.className==="ok";feuille.innerHTML="";R.h_detache=!m0.isConnected;
msg("Fait : « Le Phare aux Corbeaux » est gardé.","ok");R.h_revenu=visible();feuille.close();avancer(1);R.h_fin=visible()&&m0.parentNode===body;
/* i. un seul #msg, jamais de copie */
R.i_unique=tous(html).filter(e=>e.id==="msg").length===1;
/* j. temporisation : un second message repousse la fin du premier */
m0.click();msg("Un.");avancer(5000);msg("Deux.");avancer(5000);R.j_tient=visible()&&m0.textContent==="Deux.";avancer(700);R.j_parti=m0.style.display==="none";
process.stdout.write(JSON.stringify(R));
"""
ATTENDUS = [("a_visible", "sans fenêtre : message sous body, visible"), ("a_classe", "sans fenêtre : pas de classe d'erreur pour un succès"),
            ("a_tient", "sans fenêtre : encore là à 5,4 s"), ("a_parti", "sans fenêtre : parti après 5,5 s"),
            ("b_visible", "fiche ouverte : le refus est AU-DESSUS de la fiche (dans la fenêtre modale)"), ("b_err", "fiche ouverte : classe « err » devinée du texte"),
            ("b_texte", "fiche ouverte : texte intact"), ("b_vivant", "fiche ouverte : même élément, role=status et aria-live gardés, $(\"#msg\") le retrouve"),
            ("b_tient", "erreur : encore là à 8,9 s"), ("b_parti", "erreur : partie après 9 s"), ("b_rendu", "une fois caché, le message est rendu à body"),
            ("c_visible", "échec dans la fiche : visible"), ("c_ferme", "le clic ferme le message"), ("c_rendu", "après le clic, rendu à body"),
            ("d_visible", "feuille par-dessus la fiche : dans la feuille du dessus (ordre d'ouverture, pas ordre du document)"),
            ("e_visible", "la feuille se ferme : le message reste visible dans la fiche"), ("f_visible", "une feuille s'ouvre après le message : il passe dedans"),
            ("g_visible", "tout fermé par Échap : le message reste lisible sur la page"),
            ("h_ok", "classe « ok » passée par l'appelant"), ("h_detache", "(montage) la feuille a bien vidé son contenu"),
            ("h_revenu", "après une feuille qui réécrit son contenu, le message suivant s'affiche quand même"), ("h_fin", "puis revient sous body à la fermeture"),
            ("i_unique", "un seul #msg dans la page"), ("j_tient", "temporisation repoussée par le message suivant"), ("j_parti", "puis fin normale")]
got = {}
if NODE and bloc:
    r = subprocess.run([NODE, "-e", JS.replace("__BLOC__", bloc)], capture_output=True, text=True, timeout=30)
    try:
        got = json.loads(r.stdout)
    except ValueError:
        verifier("le bloc msg() s'exécute sous node", False, r.stderr[-300:])
elif not NODE:
    verifier("node disponible", False)
for k, nom in ATTENDUS:
    verifier(nom, got.get(k) is True, got.get(k))

print("3. propreté")
verifier("aucun identifiant de session (8 hex) dans le bloc", not re.findall(r"(?<![#\w])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8}(?!\w)", bloc))
verifier("le message ne bloque pas les appuis ailleurs (aucun voile, aucun pointer-events ni inert posé par le bloc)", not re.search(r"\binert\b|pointer-events|::backdrop", bloc))
print("msg-couche : %d ok, %d échec(s)" % (OK, KO))
sys.exit(1 if KO else 0)
