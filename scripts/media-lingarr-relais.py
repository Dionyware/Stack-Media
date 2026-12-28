#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""media-lingarr-relais : relais étroit entre le conteneur Lingarr (traduction de sous-titres) et Ollama de la station (lingarr-20261227).

Modèle : media-assistant-relais.py (même logique de priorité au travail de la station), mais en TCP, parce que Lingarr ne sait parler
qu'à une URL HTTP « compatible OpenAI ». Ollama reste sur 127.0.0.1:11434, configuration NON modifiée (ni OLLAMA_HOST, ni Vulkan,
ni OLLAMA_NUM_PARALLEL, ni OLLAMA_CONTEXT_LENGTH).

Écoute : LINGARR_RELAIS_ECOUTE (défaut 172.31.90.1:11435, passerelle du réseau media-net, IP_FREEBIND : démarre même si le pont
br-media n'existe pas encore). Une seule règle nftables (table inet media_isolement, chaîne hote) laisse passer le seul conteneur
Lingarr (IP fixe LINGARR_RELAIS_CLIENT, 172.31.90.240) vers ce port ; le relais vérifie lui aussi l'adresse source.

Routes acceptées (et rien d'autre : pas de pull, delete, create, copy, show, embeddings…) :
  POST /v1/chat/completions   (Lingarr, fournisseur « localai ») -> /api/chat d'Ollama, réponse remise au format OpenAI
  POST /api/chat, /api/generate (forme native d'Ollama, non diffusion)
  GET  /v1/models, /api/tags  -> le seul modèle imposé
  GET  /etat                  -> {pret, raison, modele, charge} ; seule route ouverte aussi à l'hôte (127.0.0.1 / passerelle) :
                                 le déclencheur de nuit scripts/st-traduire-nuit.py s'en sert pour savoir si la station est occupée.
Il impose : le modèle (LINGARR_RELAIS_MODELE, qwen4:35b-a3b), think=false, num_ctx court (8192), num_predict plafonné,
keep_alive COURT (60 s : la mémoire est rendue juste après une traduction), une requête à la fois, un délai maximal, un corps borné.

Priorité au travail de la station (repris de media-assistant) : 503 poli si
  - un autre modèle est chargé dans Ollama (Open WebUI, agents, si-team, assistant de la page…), ou notre modèle chargé par
    quelqu'un d'autre (alias si-qwen4 de la station) ;
  - ComfyUI a une image en cours ou en attente (127.0.0.1:8189/queue) ;
  - la mémoire vidéo libre est insuffisante, ou le GPU est déjà fortement occupé ;
  - une requête est déjà en cours.
Lingarr ne relance pas un 503 de ce fournisseur : la traduction échoue proprement, Bazarr la note en échec, le déclencheur de
nuit s'arrête. Journal : durées et décisions seulement, jamais le texte des sous-titres (LINGARR_RELAIS_MESURES/relais.log, borné).
Lancement : unité systemd media-lingarr-relais.service (utilisateur media)."""
import json, os, socket, socketserver, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler

E = os.environ
ECOUTE = E.get("LINGARR_RELAIS_ECOUTE", "172.31.90.1:11435")
CLIENT = E.get("LINGARR_RELAIS_CLIENT", "172.31.90.240")
# /etat seulement. L'hôte qui appelle 172.31.90.1 est vu avec son adresse LAN (masquerade de la pile sur lo) : 10.0.0.10
HOTE = tuple(E.get("LINGARR_RELAIS_HOTE", "127.0.0.1 172.31.90.1 10.0.0.10").split())
OLLAMA = E.get("LINGARR_RELAIS_OLLAMA", "http://127.0.0.1:11434")
MODELE = E.get("LINGARR_RELAIS_MODELE", "qwen4:35b-a3b")
KEEP = E.get("LINGARR_RELAIS_KEEP_ALIVE", "60s")
NUM_CTX = int(E.get("LINGARR_RELAIS_NUM_CTX", "8192"))
PREDICT_MAX = int(E.get("LINGARR_RELAIS_PREDICT_MAX", "4096"))
DELAI = float(E.get("LINGARR_RELAIS_DELAI", "600"))
BESOIN_VRAM = int(E.get("LINGARR_RELAIS_BESOIN_VRAM_MIO", "12000"))   # qwen4 (36 Go) déborde sur la RAM : on veut la carte presque libre
GPU_OCCUPE_PCT = int(E.get("LINGARR_RELAIS_GPU_OCCUPE_PCT", "70"))
COMFY = E.get("LINGARR_RELAIS_COMFY", "127.0.0.1:8189")
CORPS_MAX = int(E.get("LINGARR_RELAIS_CORPS_MAX", str(512 * 1024)))
MESURES = E.get("LINGARR_RELAIS_MESURES", "/var/lib/media-lingarr-relais")
JOURNAL_MAX, JOURNAL_FICHIERS = 512 * 1024, 3
UN_SEUL = threading.Lock()
DERNIER = {"t": 0.0}
_MES = threading.Lock()


def log(m):
    ligne = time.strftime("%Y-%m-%d %H:%M:%S ") + m
    print(ligne, file=sys.stderr, flush=True)
    with _MES:
        try:
            f = os.path.join(MESURES, "relais.log")
            if os.path.exists(f) and os.path.getsize(f) > JOURNAL_MAX:
                for i in range(JOURNAL_FICHIERS - 1, 0, -1):
                    a = f + ("" if i == 1 else ".%d" % (i - 1))
                    if os.path.exists(a):
                        os.replace(a, "%s.%d" % (f, i))
            with open(f, "a", encoding="utf-8") as h:
                h.write(ligne + "\n")
        except OSError:
            pass


def keep_s():
    k = KEEP.strip().lower()
    try:
        return float(k[:-1]) * {"s": 1, "m": 60, "h": 3600}[k[-1]] if k[-1] in "smh" else float(k)
    except (ValueError, KeyError, IndexError):
        return 60.0


def trouver_gpu():
    """Carte AMD (0x1002) qui a le PLUS de VRAM (l'iGPU de 512 Mo est écarté), comme media-assistant."""
    meilleur, taille = None, 0
    try:
        cartes = sorted(os.listdir("/sys/class/drm"))
    except OSError:
        return None
    for c in cartes:
        if not c.startswith("card") or "-" in c:
            continue
        d = "/sys/class/drm/%s/device" % c
        try:
            with open(d + "/vendor") as f:
                if f.read().strip().lower() != "0x1002":
                    continue
            with open(d + "/mem_info_vram_total") as f:
                t = int(f.read().strip())
        except (OSError, ValueError):
            continue
        if t > taille:
            meilleur, taille = d, t
    return meilleur


def lire_sys(nom):
    g = trouver_gpu()
    if not g:
        return None
    try:
        with open(os.path.join(g, nom)) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def ollama_ps():
    with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=3) as r:
        return json.loads(r.read()).get("models") or []


def comfy_occupe():
    h, p = COMFY.rsplit(":", 1)
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect((h, int(p)))
    except OSError:
        return False
    finally:
        s.close()
    try:
        with urllib.request.urlopen("http://%s/queue" % COMFY, timeout=2) as r:
            q = json.loads(r.read())
        return bool(q.get("queue_running") or q.get("queue_pending"))
    except Exception:
        return True


def etat():
    """-> (pret, raison, notre_modele_charge). Même logique que media-assistant-relais.etat()."""
    try:
        ps = ollama_ps()
    except Exception:
        return False, "ollama injoignable", False
    nous = False
    for m in ps:
        if m.get("name") != MODELE and m.get("model") != MODELE:
            return False, "un modèle de la station est en mémoire", False
        if time.time() - DERNIER["t"] > keep_s() + 20:
            return False, "notre modèle est utilisé par la station", False
        nous = True
    if comfy_occupe():
        return False, "génération d'images en cours", nous
    if not nous:
        tot, used = lire_sys("mem_info_vram_total"), lire_sys("mem_info_vram_used")
        if not tot or used is None:
            return False, "mémoire vidéo illisible", False
        if (tot - used) // 2**20 < BESOIN_VRAM:
            return False, "mémoire vidéo occupée", False
        b = [lire_sys("gpu_busy_percent") for _ in range(3) if time.sleep(0.05) is None]
        b = [x for x in b if x is not None]
        if not b:
            return False, "occupation du GPU illisible", False
        if sum(b) / len(b) >= GPU_OCCUPE_PCT:
            return False, "GPU occupé", False
    return True, "", nous


def messages_valides(ms):
    if not isinstance(ms, list) or not 1 <= len(ms) <= 64:
        raise ValueError("messages")
    out = []
    for m in ms:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant"):
            raise ValueError("message")
        c = m.get("content")
        if isinstance(c, list):          # forme OpenAI en morceaux : texte seulement
            c = "".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
        if not isinstance(c, str):
            raise ValueError("contenu")
        out.append({"role": m["role"], "content": c})
    return out


def options(c):
    n = c.get("max_tokens") or c.get("max_completion_tokens") or (c.get("options") or {}).get("num_predict") or PREDICT_MAX
    try:
        n = max(16, min(int(n), PREDICT_MAX))
    except (TypeError, ValueError):
        n = PREDICT_MAX
    t = c.get("temperature", (c.get("options") or {}).get("temperature", 0.2))
    try:
        t = max(0.0, min(float(t), 1.0))
    except (TypeError, ValueError):
        t = 0.2
    return {"num_ctx": NUM_CTX, "num_predict": n, "temperature": t}


def schema_openai(c):
    rf = c.get("response_format")
    if isinstance(rf, dict):
        if rf.get("type") == "json_schema" and isinstance((rf.get("json_schema") or {}).get("schema"), dict):
            return rf["json_schema"]["schema"]
        if rf.get("type") == "json_object":
            return "json"
    return None


def ollama(chemin, corps):
    req = urllib.request.Request(OLLAMA + chemin, json.dumps(corps).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=DELAI) as r:
        d = json.loads(r.read())
    DERNIER["t"] = time.time()
    return d


class H(BaseHTTPRequestHandler):
    server_version = "media-lingarr-relais"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def envoyer(self, code, d):
        b = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        if code == 503:
            self.send_header("Retry-After", "600")
        try:
            self.end_headers()
            self.wfile.write(b)
        except OSError:
            self.close_connection = True

    def refus(self, raison):
        log("refus : %s" % raison)
        return self.envoyer(503, {"error": {"message": "station occupée : %s" % raison, "type": "station_occupee"}})

    def source(self):
        return self.client_address[0]

    def do_GET(self):
        src, chemin = self.source(), self.path.split("?")[0]
        if chemin == "/etat" and src in (CLIENT,) + HOTE:
            pret, raison, charge = etat()
            if UN_SEUL.locked():
                pret, raison = False, "une traduction est en cours"
            return self.envoyer(200, {"pret": pret, "raison": raison, "modele": MODELE, "charge": charge})
        if src != CLIENT:
            return self.envoyer(403, {"error": {"message": "refusé"}})
        if chemin == "/v1/models":
            return self.envoyer(200, {"object": "list", "data": [{"id": MODELE, "object": "model", "owned_by": "station"}]})
        if chemin == "/api/tags":
            return self.envoyer(200, {"models": [{"name": MODELE, "model": MODELE}]})
        return self.envoyer(404, {"error": {"message": "route inconnue"}})

    def do_POST(self):
        if self.source() != CLIENT:
            return self.envoyer(403, {"error": {"message": "refusé"}})
        chemin = self.path.split("?")[0]
        if chemin not in ("/v1/chat/completions", "/api/chat", "/api/generate"):
            return self.envoyer(404, {"error": {"message": "route inconnue"}})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > CORPS_MAX:
                raise ValueError("taille")
            c = json.loads(self.rfile.read(n))
            if not isinstance(c, dict):
                raise ValueError("corps")
            if c.get("stream"):
                raise ValueError("diffusion non prise en charge")
            if chemin == "/api/generate":
                if not isinstance(c.get("prompt"), str) or not c["prompt"].strip():
                    raise ValueError("prompt")
                corps = {"model": MODELE, "prompt": c["prompt"], "stream": False, "think": False, "keep_alive": KEEP, "options": options(c)}
                if isinstance(c.get("system"), str):
                    corps["system"] = c["system"]
            else:
                corps = {"model": MODELE, "messages": messages_valides(c.get("messages")), "stream": False, "think": False,
                         "keep_alive": KEEP, "options": options(c)}
            fmt = schema_openai(c) if chemin == "/v1/chat/completions" else c.get("format")
            if fmt == "json" or isinstance(fmt, dict):
                corps["format"] = fmt
        except (ValueError, TypeError) as e:
            log("requête invalide : %s" % e)
            return self.envoyer(400, {"error": {"message": "requête invalide"}})
        if not UN_SEUL.acquire(blocking=False):
            return self.refus("une traduction est déjà en cours")
        try:
            pret, raison, _ = etat()
            if not pret:
                return self.refus(raison)
            t = time.time()
            try:
                d = ollama("/api/generate" if chemin == "/api/generate" else "/api/chat", corps)
            except urllib.error.HTTPError as e:
                log("échec : Ollama HTTP %s" % e.code)
                return self.envoyer(502, {"error": {"message": "Ollama a refusé la requête (%s)" % e.code}})
            except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
                log("échec : %s" % type(e).__name__)
                return self.refus("délai dépassé ou modèle indisponible")
            duree = time.time() - t
            log("ok : %s %.1f s (chargement %.1f s, %d jetons lus, %d jetons écrits)" % (
                chemin, duree, (d.get("load_duration") or 0) / 1e9, d.get("prompt_eval_count") or 0, d.get("eval_count") or 0))
            if chemin != "/v1/chat/completions":
                return self.envoyer(200, d)
            texte = (d.get("message") or {}).get("content") or ""
            return self.envoyer(200, {
                "id": "chatcmpl-relais-%d" % int(t * 1000), "object": "chat.completion", "created": int(t), "model": MODELE,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": texte},
                             "finish_reason": "length" if d.get("done_reason") == "length" else "stop"}],
                "usage": {"prompt_tokens": d.get("prompt_eval_count") or 0, "completion_tokens": d.get("eval_count") or 0,
                          "total_tokens": (d.get("prompt_eval_count") or 0) + (d.get("eval_count") or 0)}})
        finally:
            UN_SEUL.release()


class Serveur(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_FREEBIND", 15), 1)
        except OSError:
            pass
        super().server_bind()


def main():
    h, p = ECOUTE.rsplit(":", 1)
    srv = Serveur((h, int(p)), H)
    log("prêt : %s -> %s, modèle %s, client %s, keep_alive %s, contexte %d" % (ECOUTE, OLLAMA, MODELE, CLIENT, KEEP, NUM_CTX))
    srv.serve_forever()


if __name__ == "__main__":
    main()
