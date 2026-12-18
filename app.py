"""SignQueue: accessible public-service queue kiosk for Deaf signers.

  python3 app.py demo    # scripted end-to-end flow (mock transcripts)
  python3 app.py serve   # http://localhost:8766

Real mode: set SIGNSPEAK_API_KEY on the server. The browser records a
short webcam clip and posts it to /api/recognize; the server calls
Sign-Speak IRIS 5 (/v1/sign/translations, model iris.5.glance) and returns the
English transcript for the signer to confirm/edit before a ticket is
issued. The API key never reaches the browser.
Without a key the UI runs in clearly-labelled mock mode (typed text),
so judges can still try the full ticket flow for free.
"""
import base64
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from signqueue import MockTranscriber, Queue, SignSpeakTranscriber

QUEUE = Queue()
MOCK = MockTranscriber()
REAL = SignSpeakTranscriber()

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SignQueue</title><style>
body{background:#000;color:#fff;font-family:system-ui,sans-serif;margin:2rem;font-size:1.35rem;line-height:1.45}
h1{font-size:3rem;margin:.2rem 0}.sub{color:#ffd400;font-weight:700}
video{width:min(720px,95vw);background:#111;border:3px solid #ffd400;border-radius:12px}
input,button,textarea{font-size:1.3rem;padding:.65rem;border-radius:8px}
button{background:#ffd400;color:#000;font-weight:800;border:0;cursor:pointer;margin:.3rem .3rem .3rem 0}
button[disabled]{opacity:.45;cursor:wait}
.ticket{border:5px solid #ffd400;padding:1.2rem;margin-top:1.2rem;white-space:pre-line;font-size:1.7rem}
.mode{display:inline-block;padding:.25rem .7rem;border:2px solid #ffd400;border-radius:999px}
small{color:#ddd}.board{border:2px solid #555;padding:1rem;margin-top:1.5rem;white-space:pre-line}
:focus-visible{outline:4px solid #4ade80;outline-offset:3px}
</style></head><body>
<h1>SignQueue</h1>
<p class="sub">Sign what you need. Get the right counter — no interpreter, no shouting across the desk.</p>
<p><span class="mode" id="mode">checking mode…</span></p>
<video id="cam" autoplay muted playsinline aria-label="Camera preview"></video><br>
<button id="startCam">1. Turn on camera</button>
<button id="record" disabled>2. Record signing (max 15s)</button>
<button id="stop" disabled>Stop</button>
<p id="status" role="status" aria-live="polite"></p>
<label for="transcript"><strong>3. We understood (check / fix it):</strong></label><br>
<textarea id="transcript" rows="2" cols="60" placeholder="Your signed request appears here"></textarea><br>
<button id="ticket">4. Get my ticket</button>
<div id="out" aria-live="polite"></div>
<div class="board"><strong>Queue board (officer view)</strong>
<div id="board">—</div>
<button id="callNext">Call next</button></div>
<details><summary>No camera / demo mode</summary>
<p><small>Type a simulated transcript instead. In mock mode this stands in for IRIS 5 and is labelled as mock on the ticket.</small></p>
<input id="mockText" size="55" value="I need to renew my driver license today">
<button id="mockBtn">Use typed text</button></details>
<script>
const $=id=>document.getElementById(id);let stream,chunks,rec,timer,lastMode='mock';
fetch('/api/status').then(r=>r.json()).then(d=>{
  $('mode').textContent=d.real_api?('LIVE: Sign-Speak IRIS 5 ('+d.model+')'):'MOCK MODE: typed text stands in for IRIS 5';
});
async function board(){const d=await(await fetch('/api/queue')).json();
  $('board').textContent=d.length?d.join('\\n'):'Nobody waiting.';}
board();
$('startCam').onclick=async()=>{try{stream=await navigator.mediaDevices.getUserMedia({video:true,audio:false});
  $('cam').srcObject=stream;$('record').disabled=false;$('status').textContent='Camera on. Frame your upper body, sign at normal speed.';
 }catch(e){$('status').textContent='Camera blocked: '+e.message+' — use demo mode below.';}};
$('record').onclick=()=>{chunks=[];rec=new MediaRecorder(stream);
  rec.ondataavailable=e=>chunks.push(e.data);
  rec.onstop=async()=>{clearTimeout(timer);$('stop').disabled=true;$('record').disabled=false;
    $('status').textContent='Sending clip to IRIS 5…';
    const blob=new Blob(chunks,{type:rec.mimeType||'video/webm'});
    const buf=await blob.arrayBuffer();let bin='';const bytes=new Uint8Array(buf);
    for(let i=0;i<bytes.length;i+=32768)bin+=String.fromCharCode.apply(null,bytes.subarray(i,i+32768));
    const r=await fetch('/api/recognize',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({video_base64:btoa(bin)})});const d=await r.json();
    if(d.error){$('status').textContent='Recognition failed: '+d.error;}
    else{$('transcript').value=d.text;lastMode=d.mode;
      $('status').textContent='IRIS 5 heard you'+(d.confidence!=null?' (confidence '+Math.round(d.confidence*100)+'%)':'')+'. Check the text, then get your ticket.';}};
  rec.start();$('record').disabled=true;$('stop').disabled=false;
  $('status').textContent='Recording… sign one request.';
  timer=setTimeout(()=>{if(rec.state==='recording')rec.stop();},15000);};
$('stop').onclick=()=>{if(rec&&rec.state==='recording')rec.stop();};
$('mockBtn').onclick=()=>{$('transcript').value=$('mockText').value;lastMode='mock';
  $('status').textContent='Typed demo text loaded (mock).';};
$('ticket').onclick=async()=>{const r=await fetch('/api/ticket',{method:'POST',
  body:new URLSearchParams({text:$('transcript').value,mode:lastMode})});
  const d=await r.json();
  $('out').innerHTML='<div class="ticket">'+(d.user_display||d.error)+
    (d.mode?('\\n\\n['+d.mode+']'):'')+'</div>';board();};
$('callNext').onclick=async()=>{const d=await(await fetch('/api/call-next',{method:'POST'})).json();
  $('status').textContent=d.called?('Now calling '+d.called):'Queue is empty.';board();};
</script></body></html>"""


def _json(handler, payload, code=200):
    body = json.dumps(payload).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json")
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/api/queue":
            _json(self, [t.officer_summary() for t in QUEUE.waiting()])
        elif self.path == "/api/status":
            _json(self, {"real_api": REAL.configured, "model": REAL.model,
                         "mode": REAL.mode if REAL.configured else "mock"})
        else:
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        try:
            if self.path == "/api/recognize":
                if not REAL.configured:
                    return _json(self, {"error": "SIGNSPEAK_API_KEY not set on "
                                        "server (mock mode); use typed demo text"}, 503)
                data = json.loads(raw.decode())
                video = base64.b64decode(data["video_base64"])
                if len(video) > 25_000_000:
                    return _json(self, {"error": "clip too large (max 25MB)"}, 413)
                return _json(self, REAL.transcribe_bytes(video))
            if self.path == "/api/call-next":
                t = QUEUE.call_next()
                return _json(self, {"called": t.number if t else None})
            form = parse_qs(raw.decode())
            text = (form.get("text") or [""])[0]
            mode = (form.get("mode") or ["mock"])[0]
            if mode not in ("mock", REAL.mode):
                mode = "mock"
            result = MOCK.transcribe(text)  # validates non-empty
            ticket = QUEUE.issue(result["text"], mode=mode)
            _json(self, {"number": ticket.number,
                         "category": ticket.intent.category,
                         "priority": ticket.intent.priority, "mode": mode,
                         "user_display": ticket.user_display(),
                         "officer_summary": ticket.officer_summary()})
        except (ValueError, KeyError) as e:
            _json(self, {"error": str(e)}, 400)
        except RuntimeError as e:
            _json(self, {"error": str(e)}, 502)


def demo():
    samples = [
        "I need to renew my driver license",
        "I want to pay this bill",
        "Urgent, my birth certificate document is lost today",
        "Hello, where is the toilet",
    ]
    for s in samples:
        t = QUEUE.issue(MOCK.transcribe(s)["text"])
        print(t.officer_summary())
    print("\n--- user screen (last ticket) ---")
    print(QUEUE.tickets[-1].user_display())
    print("\n--- call order ---")
    while (t := QUEUE.call_next()):
        print("CALL", t.number, t.intent.priority)
    print("\nmode: mock (set SIGNSPEAK_API_KEY for live IRIS 5)")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        port = int(os.environ.get("PORT", "8766"))
        print(f"SignQueue at http://localhost:{port} "
              f"({'LIVE IRIS 5 ' + REAL.model if REAL.configured else 'MOCK mode'})")
        HTTPServer(("0.0.0.0", port), Handler).serve_forever()
    else:
        demo()
