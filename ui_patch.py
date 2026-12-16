#!/usr/bin/env python3
"""Mobile UI + PWA polish for the Self-IDE index.html (idempotent)."""
from pathlib import Path

P = Path(__file__).with_name("index.html")
s = P.read_text(encoding="utf-8")
orig = s

# ---------------------------------------------------------------- head meta
if 'name="description"' not in s:
    s = s.replace(
        '<meta name="theme-color" content="#0b1120">',
        '<meta name="theme-color" content="#0b1120">'
        '<meta name="description" content="Мобильная веб-IDE с AI-агентом, файлами, запуском, preview и терминалом">'
        '<meta name="color-scheme" content="dark">'
        '<link rel="apple-touch-icon" sizes="192x192" href="/icon.png">',
        1,
    )

# ---------------------------------------------------------------- header
old_header = (
    '<header><div style="display:flex;align-items:center;gap:6px"><span id="dot"></span>'
    '<button id="pbtn" onclick="openProjs()" style="font-weight:700;padding:4px 8px">📁 main ▾</button></div>'
    '<span id="conn" class="pill" title="Состояние сервера">🟢 Онлайн</span>'
    '<span id="stat" class="pill">CPU -- · RAM --</span>'
    '<div style="display:flex;gap:4px"><button id="instbtn" onclick="installPWA()" title="Установить приложение">📲</button>'
    '<button onclick="openSec()">🔒</button><button onclick="openSet()">⚙</button></div></header>'
)
new_header = (
    '<header>'
    '<div class="hd-l"><span id="dot" class="dot"></span>'
    '<button id="pbtn" type="button" onclick="openProjs()" title="Выбрать проект">📁 main ▾</button></div>'
    '<div class="hd-status"><span id="conn" class="pill online" title="Состояние сервера">Онлайн</span>'
    '<span id="stat" class="pill">CPU -- · RAM --</span></div>'
    '<div class="hd-r" id="hdTools">'
    '<button id="instbtn" type="button" onclick="installPWA()" title="Установить приложение">📲</button>'
    '<button type="button" onclick="openSec()" title="Secrets">🔒</button>'
    '<button type="button" onclick="openSet()" title="Настройки">⚙</button>'
    '</div></header>'
)
if old_header in s:
    s = s.replace(old_header, new_header, 1)
elif '<div class="hd-l">' not in s:
    raise SystemExit("header not found")

# ---------------------------------------------------------------- ping()
old_ping = (
    'async function ping(){try{const d=await fetch(cfg.url+"/health").then(r=>r.json());'
    '$("dot").style.background="#22c55e";const c=d.cpu??d.cpu_percent??0,m=d.ram??d.memory_percent??0;'
    '$("stat").textContent="CPU "+c+"% · RAM "+m+"%";'
    'const cn=$("conn");if(cn){cn.textContent="🟢 Онлайн";cn.style.color="#86efac";cn.style.borderColor="#166534"}}'
    'catch{$("dot").style.background="#ef4444";const cn=$("conn");'
    'if(cn){cn.textContent="🔴 Офлайн";cn.style.color="#fca5a5";cn.style.borderColor="#7f1d1d"}}}'
)
new_ping = (
    'async function ping(){const t0=performance.now();try{'
    'const r=await fetch(cfg.url+"/health",{cache:"no-store"});if(!r.ok)throw new Error("HTTP "+r.status);'
    'const d=await r.json();const ms=Math.max(1,Math.round(performance.now()-t0));'
    'const dot=$("dot"),cn=$("conn"),st=$("stat");'
    'if(dot){dot.className="dot online";dot.style.background="#22c55e"}'
    'const c=d.cpu??d.cpu_percent??0,m=d.ram??d.memory_percent??0,k=d.disk??d.disk_percent;'
    'if(st)st.textContent="CPU "+c+"% · RAM "+m+"%"+(k!=null?" · DSK "+k+"%":"");'
    'if(cn){cn.className="pill online";cn.textContent="Онлайн · "+ms+" мс";cn.title="Сервер доступен · "+cfg.url}'
    'window.__srvOnline=true}catch(e){const dot=$("dot"),cn=$("conn"),st=$("stat");const on=navigator.onLine;'
    'if(dot){dot.className="dot "+(on?"warn":"offline");dot.style.background=on?"#f59e0b":"#ef4444"}'
    'if(cn){cn.className="pill "+(on?"warn":"offline");cn.textContent=on?"Сервер недоступен":"Офлайн";'
    'cn.title=on?"Нет ответа от сервера":"Нет сети"}'
    'if(st)st.textContent="CPU -- · RAM --";window.__srvOnline=false}}'
)
if old_ping in s:
    s = s.replace(old_ping, new_ping, 1)
elif 'async function ping(){const t0=performance.now()' not in s:
    raise SystemExit("ping() not found")

# ---------------------------------------------------------------- mobile CSS
css = r'''
<style id="mobile-polish">
:root{--bg:#0b1120;--panel:#0f172a;--panel2:#121d32;--line:#24324a;--line2:#34425b;--txt:#e2e8f0;--muted:#94a3b8;--blue:#3b82f6;--blue2:#60a5fa;--ok:#22c55e;--warn:#f59e0b;--bad:#ef4444;--safe-b:env(safe-area-inset-bottom)}
html,body{height:100dvh;height:100svh}
body{background:radial-gradient(120% 85% at 50% 0%,#172742 0%,#0b1120 48%,#070c16 100%)}
header{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:calc(8px + env(safe-area-inset-top)) 10px 8px;background:rgba(10,17,32,.88);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);border-bottom:1px solid rgba(59,130,246,.16);box-shadow:0 8px 24px rgba(0,0,0,.28)}
.hd-l{display:flex;align-items:center;gap:8px;flex:1 1 140px;min-width:0}
.dot{width:9px;height:9px;border-radius:50%;background:#64748b;display:inline-block;flex-shrink:0;transition:background .2s,box-shadow .2s}
.dot.online{background:var(--ok);box-shadow:0 0 0 4px rgba(34,197,94,.16);animation:pwaPulse 2.4s infinite}
.dot.warn{background:var(--warn);box-shadow:0 0 0 4px rgba(245,158,11,.16)}
.dot.offline{background:var(--bad);box-shadow:0 0 0 4px rgba(239,68,68,.16)}
@keyframes pwaPulse{0%,100%{box-shadow:0 0 0 4px rgba(34,197,94,.16)}50%{box-shadow:0 0 0 7px rgba(34,197,94,.05)}}
#pbtn{font-weight:700;padding:7px 11px;border-radius:12px;background:linear-gradient(160deg,#1e293b,#172033);border-color:#334155;overflow:hidden;text-overflow:ellipsis;max-width:44vw}
.hd-status{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
.hd-r{display:flex;align-items:center;gap:5px;flex-wrap:wrap;justify-content:flex-end;margin-left:auto}
.hd-r button{width:auto;min-width:38px;padding:7px 8px;border-radius:11px;font-size:15px;line-height:1}
.pill{font-size:11px;color:#cbd5e1;background:rgba(30,41,59,.9);border:1px solid #2b3a52;padding:5px 9px;border-radius:999px;white-space:nowrap;letter-spacing:.01em;display:inline-flex;align-items:center;gap:6px;max-width:100%;overflow:hidden;text-overflow:ellipsis}
#conn.online{color:#86efac;border-color:#166534;background:rgba(20,83,45,.3)}
#conn.warn{color:#fcd34d;border-color:#92400e;background:rgba(120,53,15,.3)}
#conn.offline{color:#fca5a5;border-color:#7f1d1d;background:rgba(127,29,29,.3)}
#conn::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor;box-shadow:0 0 8px currentColor;flex-shrink:0}
#stat{font-variant-numeric:tabular-nums;color:#a5b4cf}
#instbtn.on{background:linear-gradient(135deg,#0f766e,#0d9488);border-color:#2dd4bf}
main{padding:8px 8px 0;gap:8px}
.tab{background:linear-gradient(180deg,rgba(18,29,50,.94),rgba(10,17,32,.9));border:1px solid rgba(59,130,246,.14);border-radius:20px;box-shadow:0 16px 38px rgba(0,0,0,.34),inset 0 1px 0 rgba(255,255,255,.04);overflow:hidden}
.tab.act{animation:tabIn .18s ease-out}
@keyframes tabIn{from{opacity:.65;transform:translateY(4px)}to{opacity:1;transform:none}}
.bar{padding:9px 10px;background:rgba(9,15,28,.72);border-bottom:1px solid rgba(59,130,246,.12);gap:7px}
.bar span{letter-spacing:.01em}
.fbar{padding:9px 10px;background:rgba(9,15,28,.9);border-top:1px solid rgba(59,130,246,.12);box-shadow:0 -10px 24px rgba(0,0,0,.22);position:relative;z-index:3}
#prompt{min-height:46px;max-height:132px;line-height:1.45;padding:12px 13px;border-radius:14px;background:#0b1324;border-color:#334155}
#sbtn{min-width:50px;border-radius:14px;font-size:18px}
#chat{gap:12px;padding:14px 12px 18px}
#chat:empty::before{content:"🤖 Опишите задачу — агент изучит проект, объяснит шаги и предложит изменения.";display:block;margin:6px 2px;padding:14px 15px;border-radius:16px;background:rgba(30,41,59,.55);border:1px dashed rgba(96,165,250,.35);color:#a5b4cf;font-size:13px;line-height:1.5}
.m{padding:12px 14px;border-radius:18px;box-shadow:0 10px 24px rgba(0,0,0,.22)}
.m.u{border-bottom-right-radius:6px;background:linear-gradient(135deg,#1d4ed8,#2563eb);border-color:rgba(96,165,250,.55)}
.m.a{border-bottom-left-radius:6px;background:linear-gradient(160deg,#1b2740,#131e35);border-color:#2f3f5c}
#flist{gap:7px;padding:9px 10px;background:rgba(9,15,28,.62)}
.fp{border-radius:12px;padding:7px 12px;background:#16213a;border-color:#2f3f5c}
.fp.act{background:linear-gradient(135deg,#2563eb,#3b82f6);border-color:var(--blue2)}
#ed,.CodeMirror{background:#080f1d!important}
#rout,#tout{margin:10px;border-radius:14px;border-color:#1e293b;background:#050a14}
#pframe{margin:10px;border-radius:14px}
nav{display:grid;grid-template-columns:repeat(5,1fr);gap:4px;padding:6px 5px calc(6px + env(safe-area-inset-bottom));background:rgba(10,17,32,.96);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);border-top:1px solid rgba(59,130,246,.18);box-shadow:0 -12px 30px rgba(0,0,0,.36);z-index:30}
nav button{position:relative;border:0;border-radius:14px;background:transparent;padding:7px 2px 8px;min-height:56px;color:#94a3b8;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;font-size:11px;line-height:1.1;transition:background .15s,color .15s,transform .1s}
nav button span{font-size:20px;line-height:1;filter:saturate(.85)}
nav button.act{color:#fff;background:linear-gradient(160deg,#1d4ed8,#2563eb);box-shadow:0 8px 18px rgba(37,99,235,.4)}
nav button.act span{filter:none;transform:translateY(-1px)}
nav button.act::after{content:"";position:absolute;bottom:5px;width:16px;height:3px;border-radius:99px;background:#bfdbfe;opacity:.9}
nav button:active{transform:scale(.97)}
#modal .box,#pmodal .box,#smodal .box{border-radius:20px;padding:18px;background:linear-gradient(160deg,#13203a,#0c1526);border-color:#334155}
#pwaBanner{position:fixed;left:10px;right:10px;bottom:calc(82px + var(--safe-b));z-index:66;display:none;align-items:center;gap:10px;padding:11px 12px;border-radius:16px;background:linear-gradient(160deg,#0f2a3a,#0b1c2e);border:1px solid rgba(45,212,191,.45);box-shadow:0 18px 40px rgba(0,0,0,.5);backdrop-filter:blur(14px)}
#pwaBanner.on{display:flex;animation:tabIn .2s ease-out}
#pwaBanner .pwa-ico{font-size:24px;flex-shrink:0}
#pwaBanner .pwa-txt{flex:1;min-width:0;line-height:1.3}
#pwaBanner .pwa-txt b{display:block;font-size:13px;color:#f8fafc}
#pwaBanner .pwa-txt small{display:block;font-size:11px;color:#a5b4cf;margin-top:1px}
#pwaBanner button{padding:8px 11px;border-radius:10px;font-size:12px;flex-shrink:0}
#pwaBanner .pwa-x{background:transparent;border:0;color:#94a3b8;font-size:16px;padding:6px}
#toast{position:fixed;left:50%;bottom:calc(96px + var(--safe-b));transform:translateX(-50%) translateY(16px);z-index:90;max-width:86vw;padding:10px 14px;border-radius:12px;background:rgba(15,23,42,.97);border:1px solid #334155;color:#e2e8f0;font-size:13px;box-shadow:0 18px 40px rgba(0,0,0,.5);opacity:0;pointer-events:none;transition:opacity .2s,transform .2s;text-align:center}
#toast.on{opacity:1;transform:translateX(-50%) translateY(0)}
@media(max-width:470px){#stat{display:none}.hd-l{flex-basis:120px}#pbtn{max-width:48vw}.pill{font-size:10px;padding:4px 8px}.hd-r button{min-width:34px;padding:6px 7px;font-size:14px}nav button{font-size:10px}}
@media(max-width:350px){#conn{max-width:130px}.hd-r{gap:3px}}
@media(display-mode:standalone){#pwaBanner,#pwaInstallBtn{display:none!important}}
</style>
'''
if 'id="mobile-polish"' not in s:
    s = s.replace('</head>', css + '</head>', 1)

# ---------------------------------------------------------------- PWA enhancement
enhance = r'''
<script id="pwa-enhance">
(function(){
  const byId=(id)=>document.getElementById(id);
  document.querySelectorAll("nav button").forEach(b=>{b.type="button";b.setAttribute("role","tab")});
  /* Settings: explicit install action (also works when the browser has no prompt). */
  const box=document.querySelector("#modal .box");
  if(box&&!byId("pwaInstallBtn")){
    const b=document.createElement("button");
    b.id="pwaInstallBtn";b.type="button";b.className="pri";
    b.style.cssText="background:linear-gradient(135deg,#0f766e,#0d9488);border-color:#2dd4bf";
    b.textContent="📲 Установить приложение";
    b.onclick=()=>{try{installPWA()}catch(e){alert("Откройте меню браузера → «Установить приложение» / «На экран Домой»")}};
    const save=[...box.querySelectorAll("button")].find(x=>x.textContent.includes("Сохранить"));
    if(save)box.insertBefore(b,save);else box.appendChild(b);
    const h=document.createElement("small");
    h.style.cssText="color:#94a3b8;line-height:1.4";
    h.textContent="PWA: отдельное окно без адресной строки, запуск с домашнего экрана.";
    if(save)box.insertBefore(h,save);else box.appendChild(h);
  }
  /* Install banner: uses the same installPWA() prompt from the PWA block. */
  let banner=byId("pwaBanner");
  if(!banner){
    banner=document.createElement("div");banner.id="pwaBanner";
    banner.innerHTML='<div class="pwa-ico">📲</div><div class="pwa-txt"><b>Установить My Replit</b><small>Отдельное окно и запуск с домашнего экрана</small></div><button type="button" class="pri" onclick="installPWA()">Установить</button><button type="button" class="pwa-x" aria-label="Скрыть" onclick="dismissPwa()">✕</button>';
    document.body.appendChild(banner);
  }
  window.showPwaBanner=function(){if(navigator.standalone)return;if(localStorage.getItem("mr_pwa_dismissed")==="1")return;banner.classList.add("on")};
  window.hidePwaBanner=function(){banner.classList.remove("on")};
  window.dismissPwa=function(){hidePwaBanner();try{localStorage.setItem("mr_pwa_dismissed","1")}catch(e){}};
  window.addEventListener("beforeinstallprompt",()=>{setTimeout(showPwaBanner,50)});
  window.addEventListener("appinstalled",()=>{hidePwaBanner();toast("✅ Приложение установлено");try{localStorage.removeItem("mr_pwa_dismissed")}catch(e){}});
  if(window.matchMedia&&window.matchMedia("(display-mode: standalone)").matches)hidePwaBanner();
  /* Online / offline status */
  window.addEventListener("online",()=>{toast("🟢 Соединение восстановлено");if(typeof ping==="function")ping()});
  window.addEventListener("offline",()=>{toast("🔴 Нет соединения");const cn=byId("conn");if(cn){cn.className="pill offline";cn.textContent="Офлайн"}const d=byId("dot");if(d){d.className="dot offline";d.style.background="#ef4444"}});
  /* Toast helper */
  let tt=null;
  window.toast=function(msg){let el=byId("toast");if(!el){el=document.createElement("div");el.id="toast";document.body.appendChild(el)}el.textContent=msg;el.classList.add("on");clearTimeout(tt);tt=setTimeout(()=>el.classList.remove("on"),2800)};
  /* Composer stays visible above the mobile keyboard. */
  function syncKeyboard(){const vv=window.visualViewport;if(!vv)return;const kb=Math.max(0,window.innerHeight-vv.height);document.documentElement.style.setProperty("--kb",kb+"px");document.body.classList.toggle("kb-open",kb>120)}
  if(window.visualViewport){window.visualViewport.addEventListener("resize",syncKeyboard);window.visualViewport.addEventListener("scroll",syncKeyboard);syncKeyboard()}
  ["prompt","tcmd","rcmd"].forEach((id)=>{const el=byId(id);if(!el)return;el.addEventListener("focus",()=>setTimeout(()=>{try{el.scrollIntoView({block:"nearest",behavior:"smooth"})}catch(e){}},260))});
})();
</script>
'''
if 'id="pwa-enhance"' not in s:
    s = s.replace('</body>', enhance + '</body>', 1)

if s == orig:
    print("UI patch: already up to date")
else:
    P.write_text(s, encoding="utf-8")
    print(f"UI patch applied: {len(orig)} -> {len(s)} bytes")
