"""bettertui-web — the same idea as the TUI, in a browser.

A tiny, dependency-light web dashboard for bettercap. It serves a single-page
UI and proxies a short list of calls through to bettercap's REST API, holding
the api.rest credentials server-side so the browser never sees them and you
don't fight CORS.

    bettertui-web -u admin -p s3cret           # bettercap on localhost:8081
    # then open http://127.0.0.1:8088

Routes it exposes to the browser:
    GET    /                 -> the dashboard page
    GET    /api/state        -> {session, events} snapshot
    GET    /api/recipes      -> the recipe catalog as JSON
    POST   /api/run {cmd}    -> run one bettercap command
    DELETE /api/events       -> clear the event buffer

It binds to 127.0.0.1 by default. Anyone who can reach this server can drive
bettercap, so only expose it on a trusted interface.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from .recipes import CATALOG


def _recipes_json() -> list[dict]:
    out = []
    for r in CATALOG:
        d = asdict(r)
        d["intrusive"] = r.intrusive
        out.append(d)
    return out


class _Proxy:
    """Synchronous bettercap REST client used by the request handlers."""

    def __init__(self, base: str, user: str, password: str, timeout: float = 5.0):
        self.base = base
        self._client = httpx.Client(base_url=base, auth=(user, password), timeout=timeout)

    def state(self) -> dict:
        session = self._client.get("/api/session")
        events = self._client.get("/api/events")
        return {
            "session": session.json() if session.status_code < 400 else {},
            "events": events.json() if events.status_code < 400 else [],
            "ok": session.status_code < 400,
            "status": session.status_code,
        }

    def run(self, cmd: str) -> tuple[int, str]:
        resp = self._client.post("/api/session", json={"cmd": cmd})
        return resp.status_code, resp.text

    def clear_events(self) -> None:
        try:
            self._client.delete("/api/events")
        except httpx.HTTPError:
            pass

    def close(self) -> None:
        self._client.close()


def _make_handler(proxy: _Proxy):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet by default
            pass

        # -- helpers --
        def _json(self, obj, status=200):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _html(self, html: str):
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        # -- routing --
        def do_GET(self):
            if self.path == "/" or self.path.startswith("/?"):
                self._html(PAGE)
            elif self.path == "/api/recipes":
                self._json(_recipes_json())
            elif self.path == "/api/state":
                try:
                    self._json(proxy.state())
                except httpx.HTTPError as e:
                    self._json({"ok": False, "error": str(e)}, status=502)
            else:
                self.send_response(404)
                self.end_headers()

        def do_DELETE(self):
            if self.path == "/api/events":
                proxy.clear_events()
                self._json({"ok": True})
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            if self.path != "/api/run":
                self.send_response(404)
                self.end_headers()
                return
            n = int(self.headers.get("Content-Length", 0))
            try:
                cmd = json.loads(self.rfile.read(n) or b"{}").get("cmd", "")
            except ValueError:
                self._json({"ok": False, "error": "bad JSON"}, status=400)
                return
            if not cmd:
                self._json({"ok": False, "error": "empty command"}, status=400)
                return
            try:
                status, text = proxy.run(cmd)
            except httpx.HTTPError as e:
                self._json({"ok": False, "error": str(e)}, status=502)
                return
            self._json({"ok": status < 400, "status": status, "text": text[:500]})

    return Handler


# --- the single-page dashboard -------------------------------------------
PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>bettertui</title>
<style>
  :root {
    --bg:#0e1116; --panel:#161b22; --line:#273040; --fg:#d7dde6; --muted:#8b97a7;
    --accent:#58a6ff; --good:#3fb950; --warn:#d29922; --err:#f85149; --cyan:#39c5cf;
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--fg);
         font:14px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
  header { display:flex; align-items:center; gap:12px; padding:10px 16px;
           background:var(--panel); border-bottom:1px solid var(--line); }
  header h1 { font-size:16px; margin:0; letter-spacing:.5px; }
  header .sub { color:var(--muted); font-size:12px; }
  header .dot { width:8px; height:8px; border-radius:50%; background:var(--err); }
  header .dot.ok { background:var(--good); }
  main { display:grid; grid-template-columns:2fr 1fr; gap:12px; padding:12px 16px; }
  @media (max-width:800px){ main{ grid-template-columns:1fr; } }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:8px; overflow:hidden; }
  .card h2 { font-size:12px; text-transform:uppercase; letter-spacing:.8px; color:var(--muted);
             margin:0; padding:8px 12px; border-bottom:1px solid var(--line); }
  table { width:100%; border-collapse:collapse; }
  th,td { text-align:left; padding:6px 12px; border-bottom:1px solid var(--line); font-size:13px; }
  th { color:var(--muted); font-weight:600; }
  tbody tr { cursor:pointer; }
  tbody tr:hover { background:#1d2430; }
  tbody tr.sel { background:#223052; }
  .pill { font-size:11px; padding:1px 6px; border-radius:10px; }
  .on { color:var(--good); } .off { color:var(--muted); }
  .muted { color:var(--muted); }
  #log { height:260px; overflow:auto; padding:8px 12px; font-size:12.5px; }
  #log div { white-space:pre-wrap; }
  .t-error{color:var(--err);} .t-warn{color:var(--warn);} .t-good{color:var(--good);} .t-info{color:var(--cyan);}
  .ts { color:var(--muted); }
  .bar { display:flex; gap:8px; padding:10px 16px; border-top:1px solid var(--line); background:var(--panel); }
  input[type=text] { flex:1; background:var(--bg); color:var(--fg); border:1px solid var(--line);
                     border-radius:6px; padding:8px 10px; font:inherit; }
  button { background:#21262d; color:var(--fg); border:1px solid var(--line); border-radius:6px;
           padding:7px 12px; font:inherit; cursor:pointer; }
  button:hover { border-color:var(--accent); }
  button.intrusive { border-color:#5a2b2b; } button.intrusive:hover { border-color:var(--err); }
  .recipes { display:flex; flex-wrap:wrap; gap:8px; padding:12px; }
  .recipes button small { color:var(--muted); display:block; font-size:10px; }
  #detail { padding:12px; }
  #detail .row { margin:3px 0; } #detail .k { color:var(--muted); }
  #detail .acts { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
  .notice { color:var(--warn); font-size:11px; padding:0 16px 8px; }
</style>
</head>
<body>
<header>
  <span class="dot" id="dot"></span>
  <h1>bettertui <span class="muted">web</span></h1>
  <span class="sub" id="sub">connecting…</span>
</header>
<div class="notice">Only run intrusive actions against networks you own or are authorised to test.</div>
<main>
  <div>
    <div class="card">
      <h2>Hosts <span class="muted">— click to inspect</span></h2>
      <table><thead><tr><th>IP</th><th>MAC</th><th>Name</th><th>Vendor</th><th>Ports</th></tr></thead>
      <tbody id="hosts"></tbody></table>
    </div>
    <div class="card" style="margin-top:12px;">
      <h2>Event log <button id="clear" style="float:right;padding:2px 8px;font-size:11px;">clear</button></h2>
      <div id="log"></div>
    </div>
  </div>
  <div>
    <div class="card"><h2>Modules</h2>
      <table><tbody id="modules"></tbody></table>
    </div>
    <div class="card" style="margin-top:12px;"><h2>Selected host</h2>
      <div id="detail"><span class="muted">No host selected.</span></div>
    </div>
    <div class="card" style="margin-top:12px;"><h2>Recipes</h2>
      <div class="recipes" id="recipes"></div>
    </div>
  </div>
</main>
<div class="bar">
  <input type="text" id="cmd" placeholder="bettercap command (e.g. net.show) — Enter to run" autocomplete="off">
  <button id="send">Run</button>
</div>
<script>
const $ = s => document.querySelector(s);
let selectedIp = null, recipes = [], hostsById = {}, seen = new Set();

function esc(s){ return (s||"").replace(/[&<>]/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }

function portsOf(h){
  const meta = (h.meta && h.meta.values) ? h.meta.values : (h.meta||{});
  return Object.keys(meta).filter(k => k.includes('/') && /^\d+$/.test(k.split('/').pop()))
    .sort((a,b)=> (parseInt(a.split('/').pop())-parseInt(b.split('/').pop())));
}
function ipOf(h){ return h.ipv4 || h.ip || ""; }
function nameOf(h){ return h.hostname || h.name || ""; }

function severity(tag){
  tag=(tag||"").toLowerCase();
  if(/error|fail/.test(tag)) return "error";
  if(/warning|deauth|arp\.spoof|dns\.spoof|lost/.test(tag)) return "warn";
  if(/endpoint\.new|wifi\.client\.new|wifi\.ap\.new|handshake/.test(tag)) return "good";
  return "info";
}
function msgOf(e){
  if(e.message) return e.message;
  const d=e.data;
  if(d && typeof d==="object") return d.message||d.Message||"";
  if(typeof d==="string") return d;
  return "";
}

async function run(cmd){
  const r = await fetch("/api/run",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({cmd})});
  const j = await r.json();
  logLine(j.ok ? ("› "+cmd) : ("✗ "+cmd+" — "+(j.error||("HTTP "+j.status))),
          j.ok ? "info":"error", true);
  refresh();
}
function logLine(text, sev, local){
  const log=$("#log"); const div=document.createElement("div");
  const ts = new Date().toTimeString().slice(0,8);
  div.innerHTML = '<span class="ts">'+ts+'</span> <span class="t-'+sev+'">'+esc(text)+'</span>';
  log.appendChild(div); log.scrollTop = log.scrollHeight;
  while(log.childElementCount>400) log.removeChild(log.firstChild);
}

function renderHosts(hosts){
  const tb=$("#hosts"); tb.innerHTML=""; hostsById={};
  hosts.map(h=>({h, ip:ipOf(h)})).sort((a,b)=>a.ip.localeCompare(b.ip,undefined,{numeric:true}))
    .forEach(({h,ip})=>{
      hostsById[ip]=h;
      const ports=portsOf(h);
      const tr=document.createElement("tr"); if(ip===selectedIp) tr.className="sel";
      tr.innerHTML=`<td>${esc(ip)}</td><td class="muted">${esc(h.mac||"")}</td>`+
        `<td>${esc(nameOf(h))||'<span class=muted>—</span>'}</td>`+
        `<td>${esc(h.vendor||"")||'<span class=muted>—</span>'}</td>`+
        `<td>${ports.length?('<span class=on>'+ports.length+'</span>'):'<span class=muted>—</span>'}</td>`;
      tr.onclick=()=>{ selectedIp=ip; renderHosts(hosts); renderDetail(); };
      tb.appendChild(tr);
    });
}
function renderModules(mods){
  const tb=$("#modules"); tb.innerHTML="";
  (mods||[]).slice().sort((a,b)=> (a.running===b.running? a.name.localeCompare(b.name):(a.running?-1:1)))
    .forEach(m=>{
      const tr=document.createElement("tr");
      tr.innerHTML=`<td>${esc(m.name)}</td><td class="${m.running?'on':'off'}">${m.running?'● on':'○ off'}</td>`;
      tb.appendChild(tr);
    });
}
function renderDetail(){
  const d=$("#detail");
  if(!selectedIp || !hostsById[selectedIp]){ d.innerHTML='<span class="muted">No host selected.</span>'; return; }
  const h=hostsById[selectedIp], ports=portsOf(h);
  d.innerHTML =
    `<div class="row"><span class="k">IP:</span> ${esc(ipOf(h))}</div>`+
    `<div class="row"><span class="k">MAC:</span> ${esc(h.mac||"—")}</div>`+
    `<div class="row"><span class="k">Name:</span> ${esc(nameOf(h))||"—"}</div>`+
    `<div class="row"><span class="k">Vendor:</span> ${esc(h.vendor||"—")}</div>`+
    `<div class="row"><span class="k">Ports:</span> ${ports.length?esc(ports.join(", ")):'<span class=muted>none known — run a port scan</span>'}</div>`+
    `<div class="acts">
       <button onclick="run('syn.scan ${esc(selectedIp)} 1 10000')">Port scan</button>
       <button class="intrusive" onclick="run('set arp.spoof.fullduplex true');run('set arp.spoof.targets ${esc(selectedIp)}');run('arp.spoof on')">ARP spoof</button>
       <button class="intrusive" onclick="run('set arp.spoof.targets ${esc(selectedIp)}');run('arp.spoof on');run('net.sniff on')">MITM + sniff</button>
       <button onclick="run('arp.spoof off');run('arp.ban off')">Stop spoof</button>
     </div>`;
}

function renderRecipes(){
  const box=$("#recipes"); box.innerHTML="";
  recipes.forEach(r=>{
    const b=document.createElement("button");
    if(r.intrusive) b.className="intrusive";
    b.innerHTML=`${esc(r.name)}<small>${esc(r.category)} · ${r.intrusive?'intrusive':'safe'}</small>`;
    b.title=r.description;
    b.onclick=()=>fireRecipe(r);
    box.appendChild(b);
  });
}
function fireRecipe(r){
  if(r.needs_host && !selectedIp){ logLine("Select a host first for: "+r.name,"warn",true); return; }
  const vals={};
  if(r.needs_host) vals.ip=selectedIp;
  for(const p of (r.params||[])){
    const v=prompt(p.label, p.from_host==="ip"&&selectedIp?selectedIp:p.default);
    if(v===null) return;            // cancelled
    vals[p.key]=v.trim();
  }
  if(r.intrusive && !confirm("Run intrusive recipe: "+r.name+"?")) return;
  for(const step of r.steps){
    run(step.replace(/\{(\w+)\}/g,(m,k)=> vals[k]!==undefined?vals[k]:m));
  }
}

async function refresh(){
  let j;
  try { j = await (await fetch("/api/state")).json(); }
  catch(e){ $("#dot").className="dot"; $("#sub").textContent="unreachable"; return; }
  const ok = j.ok!==false;
  $("#dot").className = "dot"+(ok?" ok":"");
  const s = j.session||{};
  if(ok){
    $("#sub").textContent = `iface ${(s.interface||{}).ipv4||'?'} · gw ${(s.gateway||{}).ipv4||'?'} · bettercap ${s.version||'?'}`;
    renderHosts(((s.lan||{}).hosts)||[]);
    renderModules(s.modules||[]);
    renderDetail();
    (j.events||[]).forEach(e=>{
      const sig=(e.time||"")+"|"+(e.tag||"")+"|"+msgOf(e);
      if(seen.has(sig)) return; seen.add(sig);
      logLine((e.tag||"")+" "+msgOf(e), severity(e.tag), false);
    });
    if(seen.size>800) seen=new Set([...seen].slice(-400));
  } else {
    $("#sub").textContent = "bettercap error (HTTP "+(j.status||"?")+") — check api.rest creds";
  }
}

$("#send").onclick=()=>{ const v=$("#cmd").value.trim(); if(v){ run(v); $("#cmd").value=""; } };
$("#cmd").addEventListener("keydown",e=>{ if(e.key==="Enter") $("#send").click(); });
$("#clear").onclick=async()=>{ await fetch("/api/events",{method:"DELETE"}); $("#log").innerHTML=""; seen=new Set(); };

(async()=>{
  try { recipes = await (await fetch("/api/recipes")).json(); renderRecipes(); } catch(e){}
  refresh(); setInterval(refresh, 2000);
})();
</script>
</body>
</html>
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bettertui-web", description="Browser dashboard for bettercap.")
    p.add_argument("--host", default="127.0.0.1", help="bettercap REST host")
    p.add_argument("--port", type=int, default=8081, help="bettercap REST port")
    p.add_argument("-u", "--user", default="user", help="api.rest username")
    p.add_argument("-p", "--password", default="pass", help="api.rest password")
    p.add_argument("--https", action="store_true", help="bettercap uses https")
    p.add_argument("--bind", default="127.0.0.1", help="address to serve the dashboard on")
    p.add_argument("--web-port", type=int, default=8088, help="port to serve the dashboard on")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    base = f"{'https' if args.https else 'http'}://{args.host}:{args.port}"
    proxy = _Proxy(base, args.user, args.password)
    server = ThreadingHTTPServer((args.bind, args.web_port), _make_handler(proxy))
    url = f"http://{args.bind}:{args.web_port}"
    print(f"bettertui-web → proxying bettercap at {base}")
    print(f"open {url}  (Ctrl-C to stop)")
    if args.bind not in ("127.0.0.1", "localhost", "::1"):
        print("!! serving on a non-local address — anyone who can reach it can drive bettercap.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down.")
    finally:
        server.shutdown()
        proxy.close()


if __name__ == "__main__":
    main()
