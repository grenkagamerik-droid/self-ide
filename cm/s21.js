(function(){
  const _$=id=>document.getElementById(id);
  const st=document.createElement("style");
  st.textContent="#s21live{background:#0b1324;border:1px solid #2563eb;border-radius:12px;padding:10px;margin:6px 0;font-size:12px;color:#e2e8f0}.s21top{display:flex;align-items:center;gap:8px;font-weight:600;color:#93c5fd}.s21sp{width:13px;height:13px;border:2px solid #3b82f6;border-top-color:transparent;border-radius:50%;animation:s21r .8s linear infinite;flex-shrink:0}@keyframes s21r{to{transform:rotate(360deg)}}.s21tm{margin-left:auto;color:#60a5fa;font-family:monospace;font-size:11px}.s21stp{background:#7f1d1d;color:#fecaca;border:0;border-radius:6px;padding:3px 8px;font-size:11px;cursor:pointer}.s21log{margin-top:7px;padding-top:6px;border-top:1px solid #1e293b;display:flex;flex-direction:column;gap:3px;font-size:11px;color:#94a3b8;font-family:monospace;max-height:190px;overflow-y:auto}.s21log div.cur{color:#f8fafc;font-weight:600}.s21det{margin-top:8px;background:#080d18;border:1px solid #1e293b;border-radius:8px;padding:6px 8px;font-size:11px}.s21det summary{cursor:pointer;color:#60a5fa;font-weight:600}.s21det ul{margin:5px 0 0;padding-left:4px;list-style:none;color:#cbd5e1;font-family:monospace;line-height:1.45}.s21pre{position:relative;background:#050811;border:1px solid #1e293b;border-radius:8px;padding:24px 8px 8px;margin:6px 0;overflow-x:auto;font-family:monospace;font-size:11px;color:#e2e8f0;white-space:pre}.s21cp{position:absolute;top:4px;right:4px;background:#1e293b;color:#cbd5e1;border:1px solid #334155;border-radius:5px;padding:2px 6px;font-size:10px;cursor:pointer}.s21fchip{display:inline-block;background:#1e293b;color:#93c5fd;border:1px solid #334155;border-radius:6px;padding:2px 7px;margin:4px 4px 0 0;font-size:11px;cursor:pointer}#s21quick{display:flex;overflow-x:auto;gap:5px;padding:4px 8px;background:#0b1220;border-top:1px solid #1e293b}#s21quick button{background:#1e293b;color:#cbd5e1;border:1px solid #334155;border-radius:14px;padding:3px 9px;font-size:11px;white-space:nowrap;cursor:pointer}";
  document.head.appendChild(st);

  window._s21cp=b=>{
    navigator.clipboard?.writeText(b.nextSibling.textContent);
    b.textContent="✅";
    setTimeout(()=>{b.textContent="📋";},1500);
  };

  (function(){const x=document.createElement("style");x.textContent=".s21df{margin-top:6px;background:#050811;border:1px solid #1e293b;border-radius:8px;padding:6px;font-family:ui-monospace,monospace;font-size:11px;line-height:1.4;max-height:240px;overflow:auto;white-space:pre;tab-size:2}.s21da{color:#4ade80;background:rgba(34,197,94,.12)}.s21dd{color:#f87171;background:rgba(239,68,68,.12)}.s21dh{color:#60a5fa;font-weight:600;margin-top:4px}.s21st-a{color:#4ade80;margin-left:4px}.s21st-d{color:#f87171;margin-left:4px}";document.head.appendChild(x);})();
function _fmtDiff(tx){return String(tx||"").split("\n").map(l=>{const e=_esc(l);if(l.startsWith("===")||l.startsWith("@@"))return"<div class=s21dh>"+e+"</div>";if(l.startsWith("+")&&!l.startsWith("+++"))return"<div class=s21da>"+e+"</div>";if(l.startsWith("-")&&!l.startsWith("---"))return"<div class=s21dd>"+e+"</div>";return"<div>"+e+"</div>";}).join("");}
function _esc(s){return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");}
  function _fmtMsg(t){
    return String(t||"").split(/```/).map((pt,i)=>{
      if(i%2===1){
        const nl=pt.indexOf("\n"),code=nl>=0?pt.slice(nl+1):pt;
        return"<div class=s21pre><button type=button class=s21cp onclick=_s21cp(this)>📋</button><code>"+_esc(code)+"</code></div>";
      }
      return _esc(pt).replace(/`([^`]+)`/g,"<code style=background:#1e293b;padding:1px 4px;border-radius:4px>$1</code>").replace(/\n/g,"<br>");
    }).join("");
  }

  function _jobKey(){
    const p=(_$("pbtn")?.textContent||"main").replace(/[^a-zA-Z0-9_-]/g,"")||"main";
    return "mr_active_job_"+p;
  }
  function _saveJob(id){
    try{if(id)localStorage.setItem(_jobKey(),id);else localStorage.removeItem(_jobKey());}catch{}
  }
  function _loadJob(){
    try{return localStorage.getItem(_jobKey())||"";}catch{return "";}
  }

  window.renderChat=function(){
    if(typeof msgs==="undefined")return;
    try{localStorage.mr_msgs=JSON.stringify(msgs.slice(-40));}catch{}
    const c=_$("chat");if(!c)return;
    const lv=_$("s21live");
    c.innerHTML="";
    msgs.forEach(m=>{
      const d=document.createElement("div");
      d.className="m "+m.r;
      d.innerHTML=_fmtMsg(m.t);
      if(m.steps&&m.steps.length){
        const dt=document.createElement("details");
        dt.className="s21det";
        dt.open=false;
        dt.innerHTML="<summary>📋 Действия разработки ("+(m.elapsed||0)+"с · "+m.steps.length+")</summary><ul>"+m.steps.map(x=>"<li>+"+x.t+"с · "+_esc(x.msg)+"</li>").join("")+"</ul>";
        d.appendChild(dt);
      }
      if(m.diff){const df=document.createElement("details");df.className="s21det";const st=m.ds?(" <span class=s21st-a>+"+(m.ds.add||0)+"</span><span class=s21st-d>-"+(m.ds.del||0)+"</span>"):"";df.innerHTML="<summary>🔍 Изменения (diff)"+st+"</summary><div class=s21df>"+_fmtDiff(m.diff)+"</div>";d.appendChild(df);}
if(m.f&&m.f.length){
        const fw=document.createElement("div");
        m.f.forEach(fn=>{
          const b=document.createElement("span");
          b.className="s21fchip";
          b.textContent="📄 "+fn;
          b.onclick=()=>{
            window.curFile=fn;
            if(typeof go==="function")go("files");
            if(typeof renderFiles==="function")renderFiles();
          };
          fw.appendChild(b);
        });
        d.appendChild(fw);
      }
      if(m.cp){
        const b=document.createElement("button");
        b.style.cssText="margin-top:6px;font-size:11px;padding:3px 7px";
        b.textContent="↩ Откат";
        b.onclick=()=>{if(typeof rollback==="function")rollback(m.cp);};
        d.appendChild(b);
      }
      c.appendChild(d);
    });
    if(lv)c.appendChild(lv);
    c.scrollTop=c.scrollHeight;
  };

  let _s21Tm=null,_s21Ab=false,_s21LastSig="",_s21Polling="";
  function _s21Stop(){
    clearInterval(_s21Tm);_s21Tm=null;_s21LastSig="";_s21Polling="";
    _saveJob("");
    _$("s21live")?.remove();
    const sb=_$("sbtn");if(sb){sb.disabled=false;sb.textContent="➤";}
  }

  function _s21Draw(step,steps){
    const cur=_$("s21cur"),lg=_$("s21lg"),c=_$("chat");
    const sig=String(step||"")+"|"+(Array.isArray(steps)?steps.length:0);
    if(sig===_s21LastSig)return;
    _s21LastSig=sig;
    const nearBottom=!c||(c.scrollHeight-c.scrollTop-c.clientHeight<90);
    if(step&&cur)cur.textContent=step;
    if(lg&&Array.isArray(steps)){
      lg.innerHTML=steps.map((x,i)=>"<div class="+(i===steps.length-1?"cur":"")+">+"+x.t+"с · "+_esc(x.msg)+"</div>").join("");
      lg.scrollTop=lg.scrollHeight;
    }
    if(c&&nearBottom)c.scrollTop=c.scrollHeight;
  }

  function _mountBox(t0,onCancel){
    _$("s21live")?.remove();
    const c=_$("chat"),box=document.createElement("div");
    box.id="s21live";
    box.innerHTML="<div class=s21top><span class=s21sp></span><span id=s21cur>🚀 Запуск...</span><span class=s21tm id=s21sec>0.0с</span><button type=button class=s21stp id=s21brk>⏹ Стоп</button></div><div class=s21log id=s21lg></div>";
    c?.appendChild(box);
    if(c)c.scrollTop=c.scrollHeight;
    clearInterval(_s21Tm);
    _s21Tm=setInterval(()=>{
      const el=_$("s21sec");
      if(el)el.textContent=((Date.now()-t0)/1000).toFixed(1)+"с";
    },250);
    _$("s21brk").onclick=onCancel;
  }

  async function _pollJob(jid,t0){
    if(!jid||_s21Polling===jid)return;
    _s21Polling=jid;
    _saveJob(jid);
    _s21Ab=false;
    const sb=_$("sbtn");if(sb){sb.disabled=true;sb.textContent="⏳";}
    _mountBox(t0,()=>{
      _s21Ab=true;
      api("/api/agent/cancel?id="+jid,{method:"POST"}).catch(()=>{});
      _s21Stop();
    });

    let fails=0;
    try{
      while(!_s21Ab){
        await new Promise(r=>setTimeout(r,600));
        if(_s21Ab)break;
        try{
          const j=await api("/api/agent/job?id="+jid);
          fails=0;
          _s21Draw(j.step,j.steps);
          if(j.status==="done"){
            const d=j.result||{};
            let rep=d.reply||"Готово";
            if(d.cmd_output)rep+="\n\n$ "+d.cmd_output;
            msgs.push({r:"a",t:rep,f:d.changed_files,cp:d.checkpoint,diff:(d.diff||"").slice(0,8000),ds:d.diff_stat||null,steps:d.steps||j.steps||[],elapsed:d.elapsed||j.elapsed||0});
            _s21Stop();renderChat();
            if(typeof loadFiles==="function")loadFiles();
            if(typeof reloadPrev==="function")reloadPrev();
            return;
          }
          if(j.status==="error"||j.status==="cancelled"){
            if(j.error==="Задача не найдена"){_s21Stop();return;}
            msgs.push({r:"a",t:j.status==="cancelled"?"⏹ Остановлено.":"Ошибка: "+(j.error||"Сбой"),steps:j.steps||[]});
            _s21Stop();renderChat();
            return;
          }
        }catch(pe){
          fails++;
          _s21Draw("🔄 Переподключение ("+fails+")...",null);
          if(fails>60)throw pe;
        }
      }
    }catch(e){
      _s21Stop();
      msgs.push({r:"a",t:"Ошибка: "+e.message});
      renderChat();
    }
  }

  window.sendAgent=async function(){
    const i=_$("prompt"),t=(i?.value||"").trim();
    if(!t)return;
    i.value="";
    msgs.push({r:"u",t});
    renderChat();
    const sb=_$("sbtn");if(sb){sb.disabled=true;sb.textContent="⏳";}
    const t0=Date.now();
    _mountBox(t0,()=>{_s21Ab=true;_s21Stop();});
    try{
      const st=await api("/api/agent/start",{
        method:"POST",
        body:JSON.stringify({
          prompt:t,
          mode:localStorage.getItem("mr_agent_mode")||"code",
          target:localStorage.getItem("mr_agent_target")||"project",
          model:localStorage.getItem("mr_agent_model")||"auto"
        })
      });
      await _pollJob(st.job_id,t0);
    }catch(e){
      _s21Stop();
      msgs.push({r:"a",t:"Ошибка: "+e.message});
      renderChat();
    }
  };

  function _resumeActiveJob(){
    const jid=_loadJob();
    if(jid&&!_s21Polling){
      const ts=parseInt(jid.slice(1),10)||Date.now();
      _pollJob(jid,ts);
    }
  }

  function _initQuick(){
    const pr=_$("prompt");
    if(pr&&!_$("s21quick")){
      const bar=document.createElement("div");
      bar.id="s21quick";
      [
        ["✨ Улучшить UI","Улучши дизайн под телефон"],
        ["🐛 Баги","Проверь проект на ошибки и исправь"],
        ["📝 Объяснить","Кратко объясни архитектуру проекта"],
        ["⚡ Оптимизировать","Оптимизируй код проекта"]
      ].forEach(([lbl,txt])=>{
        const b=document.createElement("button");
        b.type="button";b.textContent=lbl;
        b.onclick=()=>{pr.value=txt;pr.focus();};
        bar.appendChild(b);
      });
      pr.parentNode.parentNode.insertBefore(bar,pr.parentNode);
    }
    renderChat();
    _resumeActiveJob();
  }

  document.addEventListener("visibilitychange",()=>{if(!document.hidden)_resumeActiveJob();});
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",_initQuick);
  else _initQuick();
})();
