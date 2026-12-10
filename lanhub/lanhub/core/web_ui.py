"""The browser page served to clients. Self-contained: no external requests."""
from __future__ import annotations

DEFAULT_THEME = {
    "bg": "#0e0f11", "elev": "#16181b", "hover": "#1d2024", "sunk": "#0a0b0c",
    "border": "#262a2f", "text": "#e6e8ea", "text2": "#9aa1a9", "text3": "#6a717a",
    "accent": "#7aa2f7", "danger": "#e5645f",
}


def css_vars(theme: dict | None) -> str:
    merged = {**DEFAULT_THEME, **(theme or {})}
    safe = {k: v for k, v in merged.items()
            if k in DEFAULT_THEME and isinstance(v, str) and v.startswith("#") and len(v) <= 9
            and all(c in "#0123456789abcdefABCDEF" for c in v)}
    return ";".join(f"--{k}:{v}" for k, v in safe.items())


INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<title>{{TITLE}}</title>
<style nonce="{{NONCE}}">
:root{ {{VARS}}; --r:10px; --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace }
*{box-sizing:border-box}
[hidden]{display:none!important}
html,body{margin:0;min-height:100%}
body{background:var(--bg);color:var(--text);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
button,input{font:inherit;color:inherit}
.wrap{max-width:880px;margin:0 auto;padding:28px 20px 96px}
header{display:flex;align-items:center;gap:10px;margin-bottom:22px}
h1{font-size:17px;font-weight:600;margin:0;letter-spacing:.2px}
.dot{width:8px;height:8px;border-radius:50%;background:var(--accent)}
.dot.mid{margin:0 auto}
.meta{margin-left:auto;color:var(--text3);font:12px var(--mono)}
.linkbtn{background:none;border:0;color:var(--text3);cursor:pointer;font-size:12px;padding:4px 6px;border-radius:6px}
.linkbtn:hover{background:var(--hover);color:var(--text)}
.drop{display:block;width:100%;border:1px dashed var(--border);border-radius:var(--r);padding:34px 20px;text-align:center;color:var(--text2);cursor:pointer;background:transparent;transition:background .15s,border-color .15s,color .15s}
.drop:hover,.drop.over{background:var(--hover);border-color:var(--accent);color:var(--text)}
.drop b{display:block;font-weight:600;color:var(--text);margin-bottom:4px}
.drop small{color:var(--text3)}
.queue{list-style:none;margin:12px 0 0;padding:0;display:grid;gap:8px}
.q{background:var(--elev);border:1px solid var(--border);border-radius:var(--r);padding:10px 12px}
.q .top{display:flex;gap:10px;align-items:center}
.q .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.q .st{color:var(--text3);font:12px var(--mono);white-space:nowrap}
.q .st.err{color:var(--danger)}
.bar{height:3px;background:var(--sunk);border-radius:2px;margin-top:8px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--accent)}
.tools{display:flex;align-items:center;gap:10px;margin:28px 0 10px}
.tools h2{margin:0;font-size:12px;font-weight:600;letter-spacing:.8px;text-transform:uppercase;color:var(--text3)}
.search{margin-left:auto;background:var(--elev);border:1px solid var(--border);border-radius:8px;padding:7px 10px;width:220px;outline:none}
.search:focus{border-color:var(--accent)}
.list{background:var(--elev);border:1px solid var(--border);border-radius:var(--r);overflow:hidden}
.head,.row{display:grid;grid-template-columns:minmax(0,1fr) 90px 150px 112px;gap:12px;align-items:center;padding:0 14px}
.head{height:34px;color:var(--text3);font-size:12px;border-bottom:1px solid var(--border)}
.head button{background:none;border:0;padding:0;text-align:left;cursor:pointer;color:inherit}
.head button:hover{color:var(--text)}
.head .r,.row .r{text-align:right}
.row{height:46px;border-bottom:1px solid var(--border)}
.row:last-child{border-bottom:0}
.row:hover{background:var(--hover)}
.row .nm{display:flex;align-items:center;gap:10px;min-width:0}
.row .nm span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .sz,.row .dt{color:var(--text2);font-size:13px}
.row .dt{white-space:nowrap}
.acts{display:flex;justify-content:flex-end;gap:2px}
.ib{width:30px;height:30px;display:grid;place-items:center;border:0;background:none;border-radius:7px;color:var(--text2);cursor:pointer;text-decoration:none}
.ib:hover{background:var(--sunk);color:var(--text)}
.ib.del:hover{color:var(--danger)}
.ib svg,.ico svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.ico{color:var(--text3);display:grid;place-items:center}
.empty{padding:44px 20px;text-align:center;color:var(--text3)}
.foot{margin-top:14px;color:var(--text3);font:12px var(--mono);display:flex;gap:16px;flex-wrap:wrap}
.overlay{position:fixed;inset:0;display:grid;place-items:center;background:rgba(10,11,12,.72);pointer-events:none;opacity:0;transition:opacity .12s}
.overlay.on{opacity:1}
.overlay div{border:1px dashed var(--accent);border-radius:14px;padding:44px 64px;color:var(--text);font-weight:600}
.toast{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);background:var(--elev);border:1px solid var(--border);padding:9px 16px;border-radius:9px;opacity:0;pointer-events:none;transition:opacity .15s}
.toast.on{opacity:1}
.toast.err{border-color:var(--danger)}
.login{min-height:100vh;display:grid;place-items:center;padding:20px}
.login form{width:100%;max-width:320px;display:grid;gap:12px;text-align:center}
.login input{background:var(--elev);border:1px solid var(--border);border-radius:9px;padding:11px 12px;text-align:center;letter-spacing:4px;font-size:18px;outline:none}
.login input:focus{border-color:var(--accent)}
.login input::placeholder{letter-spacing:0;font-size:14px}
.btn{background:var(--accent);color:var(--bg);border:0;border-radius:9px;padding:10px 14px;font-weight:600;cursor:pointer}
.btn:disabled{opacity:.5;cursor:default}
.login .msg{min-height:18px;color:var(--danger);font-size:13px}
@media (max-width:640px){
 .head,.row{grid-template-columns:minmax(0,1fr) 64px auto;gap:8px;padding:0 10px}
 .head span:last-child{width:62px}
 .head .c-date,.row .dt{display:none}
 .search{width:140px}
}
</style>
</head>
<body>
<div id="login" class="login" hidden>
 <form id="loginForm" autocomplete="off">
  <div class="dot mid"></div>
  <h1>{{TITLE}}</h1>
  <input id="pin" type="password" inputmode="numeric" placeholder="PIN" autocomplete="off" aria-label="PIN">
  <div class="msg" id="loginMsg"></div>
  <button class="btn" id="loginBtn" type="submit">Unlock</button>
 </form>
</div>

<div id="app" class="wrap" hidden>
 <header>
  <span class="dot"></span><h1>{{TITLE}}</h1>
  <span class="meta" id="meta"></span>
  <button class="linkbtn" id="logout" hidden>Lock</button>
 </header>

 <button class="drop" id="drop" type="button">
  <b>Drop files here or click to choose</b>
  <small id="dropHint"></small>
 </button>
 <input id="picker" type="file" multiple hidden>
 <ul class="queue" id="queue"></ul>

 <div class="tools">
  <h2>Files</h2>
  <input class="search" id="search" type="search" placeholder="Search" aria-label="Search files">
 </div>
 <div class="list">
  <div class="head">
   <button data-sort="name">Name</button>
   <button data-sort="size" class="r">Size</button>
   <button data-sort="mtime" class="c-date">Modified</button>
   <span></span>
  </div>
  <div id="rows"></div>
  <div class="empty" id="empty" hidden></div>
 </div>
 <div class="foot" id="foot"></div>
</div>

<div class="overlay" id="overlay"><div>Drop to upload</div></div>
<div class="toast" id="toast" role="status"></div>

<script nonce="{{NONCE}}">
"use strict";
const $ = s => document.querySelector(s);
const ICONS = {
  file:'<svg viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/></svg>',
  down:'<svg viewBox="0 0 24 24"><path d="M12 4v11"/><path d="m7 11 5 5 5-5"/><path d="M5 20h14"/></svg>',
  link:'<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  trash:'<svg viewBox="0 0 24 24"><path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="m6 7 1 13h10l1-13"/></svg>'
};
let state = null, files = [], sortKey = "mtime", sortDir = -1, query = "";

const fmtSize = n => {
  if (n < 1024) return n + " B";
  const u = ["KB","MB","GB","TB"]; let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
  return n.toFixed(n >= 100 ? 0 : 1) + " " + u[i];
};
const fmtDate = t => new Date(t * 1000).toLocaleString([], {dateStyle:"medium", timeStyle:"short"});
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const svg = (name) => { const s = el("span", "ico"); s.innerHTML = ICONS[name]; return s; };
const fileUrl = name => "/files/" + encodeURIComponent(name);

let toastTimer = 0;
function toast(msg, err) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast on" + (err ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.className = "toast", 2600);
}

async function api(path, opt) {
  const r = await fetch(path, Object.assign({credentials: "same-origin", cache: "no-store"}, opt));
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Locked"); }
  let data = null; try { data = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error((data && data.error) || r.statusText || "Request failed");
  return data;
}

function showLogin() { $("#app").hidden = true; $("#login").hidden = false; $("#pin").focus(); }
function showApp() { $("#login").hidden = true; $("#app").hidden = false; }

async function boot() {
  try { state = await api("/api/state"); } catch (e) { return; }
  if (state.auth_required && !state.authed) { showLogin(); return; }
  showApp(); applyState(); await refresh();
}

function applyState() {
  $("#logout").hidden = !state.auth_required;
  $("#drop").hidden = !state.can_upload;
  const lim = state.max_upload ? "Up to " + fmtSize(state.max_upload) + " per file" : "No size limit";
  $("#dropHint").textContent = lim;
}

async function refresh() {
  try {
    const d = await api("/api/files");
    files = d.files; state.free = d.free; render();
  } catch (e) { if (e.message !== "Locked") toast(e.message, true); }
}

function render() {
  const q = query.trim().toLowerCase();
  let rows = files.filter(f => !q || f.name.toLowerCase().includes(q));
  rows.sort((a, b) => {
    const x = a[sortKey], y = b[sortKey];
    const c = typeof x === "string" ? x.localeCompare(y, undefined, {numeric: true}) : x - y;
    return c * sortDir;
  });
  const box = $("#rows"); box.replaceChildren();
  for (const f of rows) {
    const row = el("div", "row");
    const nm = el("div", "nm"); nm.append(svg("file"));
    const label = el("span", null, f.name); label.dir = "auto"; label.title = f.name; nm.append(label);
    row.append(nm, el("div", "sz r", fmtSize(f.size)), el("div", "dt", fmtDate(f.mtime)));
    const acts = el("div", "acts");
    const copy = el("button", "ib"); copy.title = "Copy link"; copy.innerHTML = ICONS.link;
    copy.onclick = () => copyText(location.origin + fileUrl(f.name));
    acts.append(copy);
    if (state.can_download) {
      const a = el("a", "ib"); a.title = "Download"; a.href = fileUrl(f.name); a.setAttribute("download", f.name); a.innerHTML = ICONS.down;
      acts.append(a);
    }
    if (state.can_delete) {
      const d = el("button", "ib del"); d.title = "Delete"; d.innerHTML = ICONS.trash;
      d.onclick = () => remove(f); acts.append(d);
    }
    row.append(acts); box.append(row);
  }
  const empty = $("#empty");
  empty.hidden = rows.length > 0;
  empty.textContent = files.length ? "No files match your search" : "No files yet";
  const total = files.reduce((s, f) => s + f.size, 0);
  const foot = $("#foot"); foot.replaceChildren();
  foot.append(el("span", null, files.length + (files.length === 1 ? " file" : " files")), el("span", null, fmtSize(total)));
  if (state.free != null) foot.append(el("span", null, fmtSize(state.free) + " free"));
  $("#meta").textContent = state.can_download ? "" : "Downloads are disabled";
}

function copyText(text) {
  const done = () => toast("Link copied");
  if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done)); }
  else fallbackCopy(text, done);
}
function fallbackCopy(text, done) {
  const ta = el("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
  document.body.append(ta); ta.select();
  try { document.execCommand("copy"); done(); } catch (e) { toast("Copy failed", true); }
  ta.remove();
}

async function remove(f) {
  if (!confirmDelete(f.name)) return;
  try { await api("/api/files/" + encodeURIComponent(f.name), {method: "DELETE"}); toast("Deleted"); refresh(); }
  catch (e) { toast(e.message, true); }
}
function confirmDelete(name) { return window.confirm("Delete " + name + "?"); }

/* ---------- uploads ---------- */
const pending = []; let running = 0;
function enqueue(list) {
  if (!state.can_upload) { toast("Uploads are disabled", true); return; }
  for (const file of list) {
    const li = el("li", "q"), top = el("div", "top");
    const nm = el("span", "nm", file.name); nm.dir = "auto";
    const st = el("span", "st", "Waiting");
    const cancel = el("button", "ib"); cancel.type = "button"; cancel.title = "Cancel";
    cancel.innerHTML = '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>';
    top.append(nm, st, cancel);
    const bar = el("div", "bar"), fill = el("i"); bar.append(fill);
    li.append(top, bar); $("#queue").append(li);
    const item = {file, li, st, fill, xhr: null};
    cancel.onclick = () => {
      if (item.xhr) item.xhr.abort();
      else { const i = pending.indexOf(item); if (i >= 0) pending.splice(i, 1); li.remove(); }
    };
    if (state.max_upload && file.size > state.max_upload) { fail(item, "Larger than " + fmtSize(state.max_upload)); continue; }
    pending.push(item);
  }
  pump();
}
function pump() { while (running < 2 && pending.length) send(pending.shift()); }
function fail(item, msg) {
  item.st.textContent = msg; item.st.classList.add("err");
  item.li.onclick = () => item.li.remove();
  setTimeout(() => item.li.remove(), 8000);
}
function send(item) {
  running++;
  const xhr = new XMLHttpRequest(); item.xhr = xhr;
  xhr.open("POST", "/api/upload?name=" + encodeURIComponent(item.file.name));
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  const t0 = performance.now();
  xhr.upload.onprogress = e => {
    if (!e.lengthComputable) return;
    item.fill.style.width = (e.loaded / e.total * 100).toFixed(1) + "%";
    const rate = e.loaded / Math.max(0.2, (performance.now() - t0) / 1000);
    item.st.textContent = fmtSize(e.loaded) + " / " + fmtSize(e.total) + "  " + fmtSize(rate) + "/s";
  };
  const finish = () => { running--; item.xhr = null; pump(); };
  xhr.onload = () => {
    if (xhr.status === 201) { item.fill.style.width = "100%"; item.st.textContent = "Done"; setTimeout(() => item.li.remove(), 1200); refresh(); }
    else if (xhr.status === 401) { showLogin(); item.li.remove(); }
    else { let m = "Failed"; try { m = JSON.parse(xhr.responseText).error || m; } catch (e) {} fail(item, m); }
    finish();
  };
  xhr.onerror = () => { fail(item, "Connection lost"); finish(); };
  xhr.onabort = () => { item.li.remove(); finish(); };
  xhr.send(item.file);
}

const drop = $("#drop"), picker = $("#picker"), overlay = $("#overlay");
drop.onclick = () => picker.click();
picker.onchange = () => { enqueue(Array.from(picker.files)); picker.value = ""; };
let dragDepth = 0;
const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
addEventListener("dragenter", e => { if (!hasFiles(e)) return; e.preventDefault(); dragDepth++; overlay.classList.add("on"); });
addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
addEventListener("dragleave", e => { if (!hasFiles(e)) return; if (--dragDepth <= 0) { dragDepth = 0; overlay.classList.remove("on"); } });
addEventListener("drop", e => {
  if (!hasFiles(e)) return;
  e.preventDefault(); dragDepth = 0; overlay.classList.remove("on");
  if (!state || $("#app").hidden) return;
  const out = []; let skipped = 0;
  for (const it of Array.from(e.dataTransfer.items || [])) {
    const entry = it.webkitGetAsEntry && it.webkitGetAsEntry();
    if (entry && entry.isDirectory) { skipped++; continue; }
    const f = it.getAsFile(); if (f) out.push(f);
  }
  if (skipped) toast("Folders are not supported, drop files instead", true);
  if (out.length) enqueue(out);
});

$("#search").oninput = e => { query = e.target.value; render(); };
document.addEventListener("keydown", e => { if (e.key === "/" && document.activeElement.tagName !== "INPUT" && !$("#app").hidden) { e.preventDefault(); $("#search").focus(); } });
for (const b of document.querySelectorAll("[data-sort]")) b.onclick = () => {
  const k = b.dataset.sort; if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === "name" ? 1 : -1; } render();
};
$("#logout").onclick = async () => { try { await api("/api/logout", {method: "POST"}); } catch (e) {} };

$("#loginForm").onsubmit = async e => {
  e.preventDefault();
  const btn = $("#loginBtn"), msg = $("#loginMsg"); btn.disabled = true; msg.textContent = "";
  try {
    await api("/api/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pin: $("#pin").value})});
    $("#pin").value = ""; await boot();
  } catch (err) { msg.textContent = err.message; $("#pin").select(); }
  btn.disabled = false;
};

setInterval(() => { if (!document.hidden && state && !$("#app").hidden) refresh(); }, 6000);
boot();
</script>
</body>
</html>
"""
