(function(){
  const _$=id=>document.getElementById(id);
  const st=document.createElement("style");
  st.textContent="#termbox{flex:1;margin:8px 10px;padding:6px;border-radius:14px;background:#050a14;border:1px solid #1e293b;overflow:hidden;min-height:0;display:none}#termbox .xterm{height:100%}#termbox .xterm-viewport{overflow-y:auto!important}#tkeys{display:flex;gap:5px;padding:6px 10px;background:rgba(9,15,28,.85);border-top:1px solid rgba(59,130,246,.12);overflow-x:auto;flex-shrink:0;scrollbar-width:none}#tkeys::-webkit-scrollbar{display:none}#tkeys button{padding:6px 10px;font-family:ui-monospace,monospace;font-size:12px;border-radius:9px;flex-shrink:0}";
  document.head.appendChild(st);

  let term=null,fitAddon=null,termWs=null,reconnTimer=null,lastRows=0,lastCols=0;

  function _stripAnsi(s){
    return String(s).replace(/\x1b(?:\[[0-9;?]*[a-zA-Z]|\][^\x07]*\x07)/g,"");
  }

  function _sendResize(){
    if(!term||!fitAddon)return;
    try{fitAddon.fit();}catch{}
    const rows=term.rows||24,cols=term.cols||80;
    if(rows===lastRows&&cols===lastCols)return;
    lastRows=rows;lastCols=cols;
    if(termWs&&termWs.readyState===1){
      termWs.send(JSON.stringify({type:"resize",rows,cols}));
    }
  }

  function _initXterm(){
    if(term||!window.Terminal)return false;
    const pre=_$("tout");
    if(!pre)return false;
    let box=_$("termbox");
    if(!box){
      box=document.createElement("div");
      box.id="termbox";
      pre.parentNode.insertBefore(box,pre);
    }
    pre.style.display="none";
    box.style.display="block";

    term=new window.Terminal({
      cursorBlink:true,
      fontSize:13,
      lineHeight:1.2,
      scrollback:3000,
      fontFamily:'ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace',
      theme:{
        background:"#050a14",
        foreground:"#e2e8f0",
        cursor:"#60a5fa",
        selectionBackground:"rgba(59,130,246,0.35)",
        black:"#0f172a",red:"#f87171",green:"#4ade80",yellow:"#facc15",
        blue:"#60a5fa",magenta:"#c084fc",cyan:"#22d3ee",white:"#f1f5f9"
      }
    });

    if(window.FitAddon&&window.FitAddon.FitAddon){
      fitAddon=new window.FitAddon.FitAddon();
      term.loadAddon(fitAddon);
    }

    term.open(box);
    term.onData(data=>{
      if(termWs&&termWs.readyState===1)termWs.send(data);
    });

    if(window.ResizeObserver){
      new ResizeObserver(()=>_sendResize()).observe(box);
    }
    if(window.visualViewport){
      window.visualViewport.addEventListener("resize",()=>setTimeout(_sendResize,60));
    }

    // Заменяем нижнюю панель команд на удобные мобильные спецклавиши
    const tab=_$("t-term");
    if(tab&&!_$("tkeys")){
      const bars=tab.querySelectorAll(".bar");
      if(bars.length>1)bars[1].style.display="none";
      const clr=[...tab.querySelectorAll("button")].find(b=>b.textContent.includes("Очистить"));
      if(clr)clr.onclick=()=>{term.clear();pre.textContent="";};

      const kb=document.createElement("div");
      kb.id="tkeys";
      const keys=[
        ["Ctrl+C","\x03"],["Ctrl+D","\x04"],["Tab","\t"],["Esc","\x1b"],
        ["↑","\x1b[A"],["↓","\x1b[B"],["←","\x1b[D"],["→","\x1b[C"],
        ["/","/"],["-","-"],["|","|"],
        ["📋",async()=>{
          try{
            const tx=await navigator.clipboard.readText();
            if(tx)window.sendRaw(tx);
          }catch{alert("Разрешите доступ к буферу обмена в браузере");}
        }]
      ];
      keys.forEach(([lbl,val])=>{
        const b=document.createElement("button");
        b.type="button";
        b.textContent=lbl;
        b.onclick=()=>{
          if(typeof val==="function")val();
          else{window.sendRaw(val);term.focus();}
        };
        kb.appendChild(b);
      });
      const fbar=tab.querySelector(".fbar");
      if(fbar)tab.insertBefore(kb,fbar);
    }

    setTimeout(_sendResize,50);
    return true;
  }

  window.connTerm=function(force){
    clearTimeout(reconnTimer);
    const hasXterm=_initXterm();
    if(termWs&&(termWs.readyState===0||termWs.readyState===1)&&!force){
      if(hasXterm)setTimeout(_sendResize,40);
      return;
    }
    if(termWs){
      try{termWs.onclose=null;termWs.close();}catch{}
    }
    lastRows=0;lastCols=0;
    const u=cfg.url.replace(/^http/,"ws")+"/ws/terminal?token="+encodeURIComponent(cfg.tok);
    termWs=new WebSocket(u);

    termWs.onopen=()=>{
      const stEl=_$("tst");if(stEl)stEl.textContent="Терминал: онлайн";
      if(hasXterm)setTimeout(_sendResize,40);
    };

    termWs.onclose=()=>{
      const stEl=_$("tst");if(stEl)stEl.textContent="Терминал: отключён";
      if(_$("t-term")?.classList.contains("act")&&!document.hidden){
        reconnTimer=setTimeout(()=>window.connTerm(true),2500);
      }
    };

    termWs.onmessage=e=>{
      const raw=String(e.data);
      if(hasXterm&&term)term.write(raw);
      // Зеркалируем чистый текст в скрытый #tout для кнопки «🐞 В агент»
      const pre=_$("tout");
      if(pre){
        pre.textContent=(pre.textContent+_stripAnsi(raw)).slice(-16000);
        if(!hasXterm)pre.scrollTop=pre.scrollHeight;
      }
    };
  };

  window.sendRaw=function(s){
    if(termWs&&termWs.readyState===1)termWs.send(s);
  };

  window.runCmd=async function(c){
    if(termWs&&termWs.readyState===1){
      window.sendRaw(c+"\n");
      term?.focus();
      return;
    }
    const pre=_$("tout");
    if(term)term.writeln("\r\n$ "+c);
    if(pre)pre.textContent+="\n$ "+c+"\n";
    try{
      const d=await api("/api/exec",{method:"POST",body:JSON.stringify({cmd:c})});
      const out=(d.stdout||"")+(d.stderr||"");
      if(term)term.write(out.replace(/\n/g,"\r\n")+"\r\n");
      if(pre){pre.textContent+=out+"\n";pre.scrollTop=pre.scrollHeight;}
    }catch(e){
      if(term)term.writeln("ERR: "+e.message);
      if(pre)pre.textContent+="ERR: "+e.message+"\n";
    }
  };

  window.sendTerm=function(){
    const i=_$("tcmd");if(!i)return;
    const c=i.value;i.value="";
    window.runCmd(c);
  };

  document.addEventListener("visibilitychange",()=>{
    if(!document.hidden&&_$("t-term")?.classList.contains("act")){
      window.connTerm(false);
    }
  });
})();
