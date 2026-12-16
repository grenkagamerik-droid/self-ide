globals().setdefault("_bgc", "")
globals().setdefault("_bgl", __import__("pathlib").Path("/tmp/mr_run.log"))
globals().setdefault("_bgp", None)
import zipfile, io, datetime, shutil
import zipfile, io, datetime, shutil
import pathlib
import asyncio
import fcntl
import json
import os
import pty
import signal
import struct
import subprocess
import termios
from pathlib import Path
from typing import Dict, Optional

import httpx
import psutil
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

load_dotenv("/opt/my-replit/.env")

APP_TOKEN = os.getenv("APP_TOKEN", "changeme")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
WORKSPACE_DIR = Path("/opt/my-replit/workspace").resolve()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv"}

app = FastAPI(title="My Mobile Replit Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def run_git(*args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=WORKSPACE_DIR,
        capture_output=True,
        text=True,
    )
    return (res.stdout or res.stderr).strip()


def init_workspace():
    starter = WORKSPACE_DIR / "index.html"
    if not any(p.name != ".git" for p in WORKSPACE_DIR.iterdir()):
        starter.write_text(
            "<!DOCTYPE html>\n<html lang='ru'>\n<head><meta charset='UTF-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1.0'>"
            "<title>Мой проект</title></head>\n"
            "<body style='font-family:sans-serif;padding:24px;background:#0f172a;color:#fff'>"
            "<h1>Привет с моего VPS!</h1><p>Попроси ИИ-агента изменить эту страницу.</p>"
            "</body>\n</html>\n",
            encoding="utf-8",
        )
    if not (WORKSPACE_DIR / ".git").exists():
        run_git("init")
        run_git("config", "user.name", "ReplitAgent")
        run_git("config", "user.email", "agent@local")
        run_git("add", "-A")
        run_git("commit", "-m", "Initial commit")


init_workspace()


def verify_auth(authorization: Optional[str] = Header(None)):
    if not authorization or authorization != f"Bearer {APP_TOKEN}":
        raise HTTPException(status_code=403, detail="Неверный токен доступа")


def safe_path(rel_path: str) -> Path:
    clean = rel_path.lstrip("/")
    target = (WORKSPACE_DIR / clean).resolve()
    try:
        target.relative_to(WORKSPACE_DIR)
    except ValueError:
        raise HTTPException(status_code=400, detail="Недопустимый путь файла")
    return target


def read_workspace_files() -> Dict[str, str]:
    files: Dict[str, str] = {}
    for path in sorted(WORKSPACE_DIR.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() not in {".png",".jpg",".jpeg",".gif",".webp",".ico",".woff",".woff2",".ttf",".mp3",".mp4",".zip",".db",".sqlite"} and path.stat().st_size <= 60_000:
            rel = str(path.relative_to(WORKSPACE_DIR))
            try:
                files[rel] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                pass
    return files


class FileSaveRequest(BaseModel):
    path: str
    content: str


class ExecRequest(BaseModel):
    cmd: str


class AgentRequest(BaseModel):
    prompt: str


class RollbackRequest(BaseModel):
    commit: str


@app.get("/")
async def ui(): return FileResponse("/opt/my-replit/index.html")

import re as _re
PROJECTS_DIR=Path("/opt/my-replit/projects");PROJECTS_DIR.mkdir(exist_ok=True)
class ProjReq(BaseModel):
 name:str
 template:str="web"
def _sw_proj(n:str):
 global WORKSPACE_DIR,_bgp
 d=(PROJECTS_DIR/n).resolve()
 if _bgp and _bgp.poll() is None:
  try:os.killpg(os.getpgid(_bgp.pid),signal.SIGTERM)
  except Exception:pass
  _bgp=None
 tmp=Path("/opt/my-replit/.ws_lnk");tmp.unlink(missing_ok=True);os.symlink(str(d),str(tmp));os.replace(str(tmp),"/opt/my-replit/workspace");WORKSPACE_DIR=d
@app.get("/api/projects")
async def list_projs(authorization:Optional[str]=Header(None)):
 verify_auth(authorization)
 ps=sorted([p.name for p in PROJECTS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")])
 return{"current":WORKSPACE_DIR.name,"projects":ps}
@app.post("/api/projects/switch")
async def sw_proj(req:ProjReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=req.name.strip()
 if not _re.fullmatch(r"[a-zA-Z0-9_-]{1,40}",n) or not (PROJECTS_DIR/n).is_dir():raise HTTPException(400,"Не найден")
 _sw_proj(n);return{"current":n,"files":read_workspace_files()}
@app.post("/api/projects/create")
async def cr_proj(req:ProjReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=req.name.strip()
 if not _re.fullmatch(r"[a-zA-Z0-9_-]{1,40}",n) or (PROJECTS_DIR/n).exists():raise HTTPException(400,"Bad name")
 d=PROJECTS_DIR/n;d.mkdir()
 tmpl={"python":("main.py",f"print({n!r})"),"bot":("bot.py",f"import os\nprint({n!r})")}
 fn,ct=tmpl.get(req.template,("index.html",f"<h1>{n}</h1>"))
 (d/fn).write_text(ct,"utf-8");_sw_proj(n)
 run_git("init");run_git("config","user.email","a@b");run_git("config","user.name","dev");run_git("add","-A");run_git("commit","-m","init")
 return{"current":n,"files":read_workspace_files()}
@app.post("/api/projects/delete")
async def del_proj(req:ProjReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=req.name.strip()
 ps=sorted([p.name for p in PROJECTS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")])
 if n not in ps or len(ps)<2:raise HTTPException(400,"Нельзя удалить")
 d=PROJECTS_DIR/n;bk=Path("/opt/my-replit/backups");bk.mkdir(exist_ok=True)
 with zipfile.ZipFile(bk/f"del_{n}_{datetime.datetime.now():%Y%m%d_%H%M%S}.zip","w") as z:
  for f in d.rglob("*"):
   if f.is_file() and ".git" not in f.parts:z.write(f,f.relative_to(d))
 if WORKSPACE_DIR.name==n:_sw_proj([x for x in ps if x!=n][0])
 shutil.rmtree(d);(PROJECTS_DIR/f".hist_{n}.json").unlink(missing_ok=True);(PROJECTS_DIR/f".sec_{n}.json").unlink(missing_ok=True);(PROJECTS_DIR/f".db_{n}.json").unlink(missing_ok=True)
 return{"current":WORKSPACE_DIR.name}

class SecReq(BaseModel):
 key:str
 value:str=""
def _sec_f():return PROJECTS_DIR/f".sec_{WORKSPACE_DIR.name}.json"
def _load_secrets()->Dict[str,str]:
 f=_sec_f()
 try:return json.loads(f.read_text("utf-8")) if f.exists() else {}
 except Exception:return {}
@app.get("/api/secrets")
async def get_sec(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);return{"secrets":_load_secrets()}
@app.post("/api/secrets")
async def set_sec(req:SecReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);k=req.key.strip()
 if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}",k):raise HTTPException(400,"Некорректное имя")
 d=_load_secrets();d[k]=req.value;_sec_f().write_text(json.dumps(d,ensure_ascii=False),"utf-8");return{"secrets":d}
@app.post("/api/secrets/delete")
async def del_sec(req:SecReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);d=_load_secrets();d.pop(req.key.strip(),None);_sec_f().write_text(json.dumps(d,ensure_ascii=False),"utf-8");return{"secrets":d}

@app.api_route("/proxy/{port}",methods=["GET","POST","PUT","DELETE","PATCH"])
@app.api_route("/proxy/{port}/{path:path}",methods=["GET","POST","PUT","DELETE","PATCH"])
async def proxy_port(port:int,req:Request,path:str=""):
 if port<1024 or port>65535 or port==8000:raise HTTPException(400,"Bad port")
 url=f"http://127.0.0.1:{port}/{path}"+(f"?{req.url.query}" if req.url.query else "")
 hdr={k:v for k,v in req.headers.items() if k.lower() not in("host","content-length","accept-encoding")}
 try:
  async with httpx.AsyncClient(follow_redirects=False,timeout=15.0) as cl:
   r=await cl.request(req.method,url,headers=hdr,content=await req.body())
 except Exception:
  return Response(f"<body style=background:#0b1120;color:#e2e8f0;font-family:sans-serif;padding:20px><h3>Порт {port} не отвечает</h3><p>Запустите сервер во вкладке Запуск</p></body>",status_code=502,media_type="text/html")
 rh={k:v for k,v in r.headers.items() if k.lower() not in("content-encoding","transfer-encoding","content-length","connection")}
 for k in list(rh):
  if k.lower()=="location" and rh[k].startswith("/"):rh[k]=f"/proxy/{port}{rh[k]}"
 return Response(content=r.content,status_code=r.status_code,headers=rh)
def _bg_ports():
 if not _bgp or _bgp.poll() is not None:return[]
 try:
  pr=psutil.Process(_bgp.pid);pids={pr.pid}|{c.pid for c in pr.children(recursive=True)}
  return sorted({c.laddr.port for c in psutil.net_connections("inet") if c.status=="LISTEN" and c.pid in pids and c.laddr.port!=8000})
 except Exception:return[]

@app.post("/api/run/start")
async def run_start(req:ExecRequest,authorization:Optional[str]=Header(None)):
 global _bgp,_bgc;verify_auth(authorization)
 if _bgp and _bgp.poll() is None:
  try:os.killpg(os.getpgid(_bgp.pid),signal.SIGTERM)
  except Exception:pass
 f=open(_bgl,"w",encoding="utf-8");_bgc=req.cmd.strip()
 _bgp=subprocess.Popen(_bgc,shell=True,cwd=WORKSPACE_DIR,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,env=_proc_env())
 return{"status":"started"}
@app.post("/api/run/stop")
async def run_stop(authorization:Optional[str]=Header(None)):
 global _bgp;verify_auth(authorization)
 if _bgp and _bgp.poll() is None:
  try:os.killpg(os.getpgid(_bgp.pid),signal.SIGTERM)
  except Exception:pass
 _bgp=None;return{"status":"stopped"}
@app.get("/api/run/status")
async def run_status(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);r=_bgp is not None and _bgp.poll() is None
 return{"running":r,"ports":_bg_ports(),"cmd":_bgc,"logs":_bgl.read_text("utf-8","replace")[-6000:] if _bgl.exists() else ""}

import base64 as _b64
class FPathReq(BaseModel):
 path:str
class FRenReq(BaseModel):
 old_path:str
 new_path:str
class FUpReq(BaseModel):
 path:str
 b64:str
def _list_assets():
 res=[]
 for p in sorted(WORKSPACE_DIR.rglob("*")):
  if any(x in SKIP_DIRS for x in p.parts):continue
  if p.is_file():res.append(str(p.relative_to(WORKSPACE_DIR)))
 return res
@app.post("/api/files/delete")
async def del_file(req:FPathReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);t=safe_path(req.path)
 if t.is_file():t.unlink()
 return{"status":"ok"}
@app.post("/api/files/rename")
async def ren_file(req:FRenReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);s=safe_path(req.old_path);d=safe_path(req.new_path)
 if not s.is_file():raise HTTPException(404,"Not found")
 d.parent.mkdir(parents=True,exist_ok=True);s.rename(d);return{"status":"ok"}
@app.post("/api/files/upload")
async def up_file(req:FUpReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);t=safe_path(req.path);t.parent.mkdir(parents=True,exist_ok=True)
 t.write_bytes(_b64.b64decode(req.b64));return{"status":"ok","path":req.path}

@app.get("/cm/{fp:path}")
async def cm_asset(fp:str):
 f=(Path("/opt/my-replit/cm")/fp).resolve()
 if not f.is_file() or not str(f).startswith("/opt/my-replit/cm/"):raise HTTPException(404)
 return FileResponse(f)

class PkgReq(BaseModel):
 name:str
 manager:str="pip"
class AutoAgentReq(BaseModel):
 prompt:str
 max_steps:int=3
@app.get("/api/packages")
async def list_pkgs(authorization:Optional[str]=Header(None)):
 verify_auth(authorization)
 rf=WORKSPACE_DIR/"requirements.txt"
 req=[l.strip() for l in rf.read_text("utf-8").splitlines() if l.strip() and not l.startswith("#")] if rf.exists() else []
 pb=shutil.which("pip3") or "/opt/my-replit/venv/bin/pip"
 try:
  r=subprocess.run([pb,"list","--format=json"],capture_output=True,text=True,timeout=15)
  pp=json.loads(r.stdout) if r.returncode==0 else []
 except Exception:pp=[]
 pj=WORKSPACE_DIR/"package.json"
 np=list(json.loads(pj.read_text("utf-8")).get("dependencies",{}).keys()) if pj.exists() else []
 return{"pip":pp[:80],"req":req,"npm":np,"has_npm":bool(shutil.which("npm"))}
@app.post("/api/packages/install")
async def inst_pkg(req:PkgReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=req.name.strip()
 if n!="__req__" and not _re.fullmatch(r"[A-Za-z0-9_.@/\-\[\]=<>~]+",n):raise HTTPException(400,"Bad name")
 if req.manager=="npm":
  if not shutil.which("npm"):return{"ok":False,"out":"Установите Node: apt install -y nodejs npm"}
  cmd=["npm","install"]+([] if n=="__req__" else [n])
 else:
  pb=shutil.which("pip3");base=[pb,"install","--break-system-packages"] if pb else ["/opt/my-replit/venv/bin/pip","install"]
  cmd=base+(["-r","requirements.txt"] if n=="__req__" else [n])
 r=subprocess.run(cmd,cwd=WORKSPACE_DIR,capture_output=True,text=True,timeout=120)
 if r.returncode==0 and req.manager=="pip" and n!="__req__":
  rf=WORKSPACE_DIR/"requirements.txt";ls=[x.strip() for x in rf.read_text("utf-8").splitlines() if x.strip()] if rf.exists() else []
  if n not in ls:ls.append(n);rf.write_text("\n".join(ls)+"\n","utf-8")
 return{"ok":r.returncode==0,"out":(r.stdout+"\n"+r.stderr).strip()[-2500:]}
@app.post("/api/packages/uninstall")
async def uninst_pkg(req:PkgReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=req.name.strip()
 if not _re.fullmatch(r"[A-Za-z0-9_.@/\-]+",n):raise HTTPException(400,"Bad name")
 pb=shutil.which("pip3")
 cmd=["npm","uninstall",n] if req.manager=="npm" else ([pb,"uninstall","-y","--break-system-packages",n] if pb else ["/opt/my-replit/venv/bin/pip","uninstall","-y",n])
 r=subprocess.run(cmd,cwd=WORKSPACE_DIR,capture_output=True,text=True,timeout=60)
 rf=WORKSPACE_DIR/"requirements.txt"
 if r.returncode==0 and req.manager=="pip" and rf.exists():
  ls=[x for x in rf.read_text("utf-8").splitlines() if x.strip().split("==")[0].lower()!=n.lower()]
  rf.write_text("\n".join(ls)+("\n" if ls else ""),"utf-8")
 return{"ok":r.returncode==0,"out":(r.stdout+"\n"+r.stderr).strip()[-1500:]}
@app.post("/api/agent/auto")
async def run_agent_auto(req:AutoAgentReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);st=max(1,min(req.max_steps,4));cp="";af=[];rp=[];lo="";pr=req.prompt
 for i in range(1,st+1):
  res=await run_agent(AgentRequest(prompt=pr),authorization)
  if not cp:cp=res.get("checkpoint","")
  cf=res.get("changed_files") or []
  for f in cf:
   if f not in af:af.append(f)
  out=(res.get("cmd_output") or "").strip();rp.append(f"Шаг {i}: {res.get('reply','')}");er=[]
  for f in cf:
   if f.endswith(".py") and (WORKSPACE_DIR/f).is_file():
    ck=subprocess.run(["python3","-m","py_compile",f],cwd=WORKSPACE_DIR,capture_output=True,text=True,timeout=10)
    if ck.returncode!=0:er.append((ck.stderr or ck.stdout).strip())
  if out and _re.search(r"(Traceback|SyntaxError|ModuleNotFoundError|ImportError|NameError|TypeError|Error:|FAILED)",out):er.append(out[-1200:])
  lo="\n".join(er) if er else out
  if not er or i==st:
   if not er and i>1:rp.append("✅ Автопроверка пройдена")
   break
  pr=f"Автопроверка на шаге {i} нашла ошибку:\n{lo[:1400]}\nИсправь код."
 return{"reply":"\n\n".join(rp),"changed_files":af,"checkpoint":cp,"cmd_output":lo}

from fastapi.responses import RedirectResponse
PUB_DIR=Path("/opt/my-replit/published");PUB_DIR.mkdir(exist_ok=True);PUB_CFG=PUB_DIR/".config.json"
class DbReq(BaseModel):
 key:str=""
 value:str=""
class DepReq(BaseModel):
 mode:str="static"
 port:int=0
def _db_f():return PROJECTS_DIR/f".db_{WORKSPACE_DIR.name}.json"
def _load_db():
 f=_db_f()
 try:return json.loads(f.read_text("utf-8")) if f.exists() else {}
 except Exception:return {}
def _proc_env():
 return{**os.environ,**_load_secrets(),"MY_REPLIT_DB_FILE":str(_db_f()),"PYTHONPATH":"/opt/my-replit/lib:"+os.environ.get("PYTHONPATH","")}
@app.get("/api/db")
async def api_db_get(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);return{"db":_load_db()}
@app.post("/api/db")
async def api_db_set(req:DbReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);k=req.key.strip()
 if not k:raise HTTPException(400,"Empty key")
 d=_load_db()
 try:v=json.loads(req.value)
 except Exception:v=req.value
 d[k]=v;_db_f().write_text(json.dumps(d,ensure_ascii=False,indent=2),"utf-8");return{"db":d}
@app.post("/api/db/delete")
async def api_db_del(req:DbReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);d={} if req.key=="__all__" else _load_db()
 if req.key!="__all__":d.pop(req.key.strip(),None)
 _db_f().write_text(json.dumps(d,ensure_ascii=False,indent=2),"utf-8");return{"db":d}
def _pub_cfg():
 try:return json.loads(PUB_CFG.read_text("utf-8")) if PUB_CFG.exists() else {}
 except Exception:return {}
@app.get("/api/deploy")
async def api_dep_get(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);c=_pub_cfg();n=WORKSPACE_DIR.name
 return{"project":n,"active":n in c,"info":c.get(n)}
@app.post("/api/deploy")
async def api_dep_set(req:DepReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=WORKSPACE_DIR.name;c=_pub_cfg()
 if req.mode=="static":
  dst=PUB_DIR/n
  if dst.exists():shutil.rmtree(dst)
  dst.mkdir(parents=True,exist_ok=True)
  for f in WORKSPACE_DIR.rglob("*"):
   if any(x in SKIP_DIRS for x in f.parts) or not f.is_file():continue
   t=dst/f.relative_to(WORKSPACE_DIR);t.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,t)
 elif req.port<1024 or req.port>65535 or req.port==8000:raise HTTPException(400,"Bad port")
 c[n]={"mode":req.mode,"port":req.port,"ts":datetime.datetime.now().strftime("%d.%m %H:%M")}
 PUB_CFG.write_text(json.dumps(c,ensure_ascii=False),"utf-8");return{"ok":True,"url":f"/live/{n}/","info":c[n]}
@app.post("/api/deploy/stop")
async def api_dep_stop(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);n=WORKSPACE_DIR.name;c=_pub_cfg();c.pop(n,None)
 PUB_CFG.write_text(json.dumps(c,ensure_ascii=False),"utf-8");shutil.rmtree(PUB_DIR/n,ignore_errors=True);return{"ok":True}
@app.api_route("/live/{proj}",methods=["GET","POST","PUT","DELETE","PATCH"])
@app.api_route("/live/{proj}/{fp:path}",methods=["GET","POST","PUT","DELETE","PATCH"])
async def live_app(proj:str,req:Request,fp:str=""):
 info=_pub_cfg().get(proj)
 if not info:return Response("<body style=background:#0b1120;color:#e2e8f0;font-family:sans-serif;padding:24px><h3>Проект не опубликован</h3></body>",404,media_type="text/html")
 if req.url.path==f"/live/{proj}":return RedirectResponse(f"/live/{proj}/",307)
 if info.get("mode")=="port":
  pt=int(info["port"]);u=f"http://127.0.0.1:{pt}/{fp}"+(f"?{req.url.query}" if req.url.query else "")
  hd={k:v for k,v in req.headers.items() if k.lower() not in("host","content-length","accept-encoding")}
  try:
   async with httpx.AsyncClient(follow_redirects=False,timeout=15.0) as cl:r=await cl.request(req.method,u,headers=hd,content=await req.body())
  except Exception:return Response("<h3>Сервер проекта не запущен</h3>",502,media_type="text/html")
  rh={k:v for k,v in r.headers.items() if k.lower() not in("content-encoding","transfer-encoding","content-length","connection")}
  for k in list(rh):
   if k.lower()=="location" and rh[k].startswith("/"):rh[k]=f"/live/{proj}{rh[k]}"
  return Response(r.content,r.status_code,rh)
 base=(PUB_DIR/proj).resolve();tg=(base/(fp or "index.html")).resolve()
 if not str(tg).startswith(str(base)) or not tg.is_file():raise HTTPException(404)
 return FileResponse(tg)

@app.get("/icon512.png")
async def pwa_ico512():
 _f=Path("/opt/my-replit/cm/icon512.png")
 return FileResponse(_f if _f.is_file() else "/opt/my-replit/cm/icon.png",media_type="image/png")
@app.get("/manifest.json")
async def pwa_man():
 _mf=Path("/opt/my-replit/manifest.json")
 if _mf.is_file():
  return FileResponse(_mf,media_type="application/manifest+json",headers={"Cache-Control":"no-store"})
 return Response(json.dumps({"name":"My Replit — мобильная IDE","short_name":"My Replit","id":"/","scope":"/","start_url":"/","display":"standalone","orientation":"portrait","background_color":"#0b1120","theme_color":"#0b1120","lang":"ru","icons":[{"src":"/icon.png","sizes":"192x192","type":"image/png","purpose":"any"},{"src":"/icon512.png","sizes":"512x512","type":"image/png","purpose":"any"}]}),media_type="application/manifest+json",headers={"Cache-Control":"no-store"})
@app.get("/icon.png")
async def pwa_ico():return FileResponse("/opt/my-replit/cm/icon.png",media_type="image/png")
@app.get("/sw.js")
async def pwa_sw():
 _sf=Path("/opt/my-replit/sw.js")
 _js=_sf.read_text("utf-8") if _sf.is_file() else "self.addEventListener('fetch',()=>{});"
 return Response(_js,media_type="application/javascript",headers={"Cache-Control":"no-store","Service-Worker-Allowed":"/"})

_bg_procs={}
_AO_CFG=PROJECTS_DIR/".always_on.json"
class BgReq(BaseModel):
 cmd:str=""
 project:str=""
 always_on:bool=False
def _ao_load():
 try:return json.loads(_AO_CFG.read_text("utf-8")) if _AO_CFG.exists() else {}
 except Exception:return {}
def _ao_save(d):
 _AO_CFG.write_text(json.dumps(d,ensure_ascii=False,indent=2),"utf-8")
def _env_for(proj:str):
 sf=PROJECTS_DIR/f".sec_{proj}.json"
 try:sec=json.loads(sf.read_text("utf-8")) if sf.exists() else {}
 except Exception:sec={}
 return{**os.environ,**sec,"MY_REPLIT_DB_FILE":str(PROJECTS_DIR/f".db_{proj}.json"),"PYTHONPATH":"/opt/my-replit/lib:"+os.environ.get("PYTHONPATH","")}
def _ports_for(p):
 if not p or p.poll() is not None:return[]
 try:
  pr=psutil.Process(p.pid);pids={pr.pid}|{c.pid for c in pr.children(recursive=True)}
  return sorted({c.laddr.port for c in psutil.net_connections("inet") if c.status=="LISTEN" and c.pid in pids and c.laddr.port!=8000})
 except Exception:return[]
def _bg_launch(proj:str,cmd:str):
 old=_bg_procs.get(proj)
 if old and old["p"].poll() is None:
  try:os.killpg(os.getpgid(old["p"].pid),signal.SIGTERM)
  except Exception:pass
 pdir=PROJECTS_DIR/proj
 if not pdir.is_dir():raise HTTPException(404,"Project not found")
 lf=Path(f"/tmp/mr_bg_{proj}.log");f=open(lf,"w",encoding="utf-8")
 pr=subprocess.Popen(cmd,shell=True,cwd=pdir,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,env=_env_for(proj))
 _bg_procs[proj]={"p":pr,"cmd":cmd,"log":lf}
@app.on_event("startup")
async def _ao_boot():
 for pr,cmd in _ao_load().items():
  if (PROJECTS_DIR/pr).is_dir() and cmd:
   try:_bg_launch(pr,cmd)
   except Exception:pass
@app.post("/api/bg/start")
async def bg_start(req:BgReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);proj=req.project.strip() or WORKSPACE_DIR.name;cmd=req.cmd.strip()
 if not cmd:raise HTTPException(400,"Empty cmd")
 _bg_launch(proj,cmd);ao=_ao_load()
 if req.always_on:ao[proj]=cmd
 else:ao.pop(proj,None)
 _ao_save(ao);return{"status":"started","project":proj,"always_on":proj in ao}
@app.post("/api/bg/stop")
async def bg_stop(req:Optional[BgReq]=None,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);proj=(req.project.strip() if req else "") or WORKSPACE_DIR.name
 old=_bg_procs.get(proj)
 if old and old["p"].poll() is None:
  try:os.killpg(os.getpgid(old["p"].pid),signal.SIGTERM)
  except Exception:pass
 _bg_procs.pop(proj,None);ao=_ao_load()
 if proj in ao:ao.pop(proj,None);_ao_save(ao)
 return{"status":"stopped","project":proj}
@app.get("/api/bg/status")
async def bg_status(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);proj=WORKSPACE_DIR.name;ao=_ao_load()
 cur=_bg_procs.get(proj);lf=Path(f"/tmp/mr_bg_{proj}.log")
 run=bool(cur and cur["p"].poll() is None)
 all_r=[{"project":k,"cmd":v["cmd"],"ports":_ports_for(v["p"]),"always_on":k in ao} for k,v in list(_bg_procs.items()) if v["p"].poll() is None]
 return{"project":proj,"running":run,"cmd":cur["cmd"] if cur else ao.get(proj,""),"ports":_ports_for(cur["p"]) if run else [],"always_on":proj in ao,"logs":lf.read_text("utf-8","replace")[-6000:] if lf.exists() else "","all":all_r}
class FunReq(BaseModel):
 enable:bool=True
def _ts_domain():
 try:
  r=subprocess.run(["tailscale","status","--json"],capture_output=True,text=True,timeout=5)
  return(json.loads(r.stdout).get("Self",{}).get("DNSName","") or "").rstrip(".")
 except Exception:return""
@app.get("/api/funnel")
async def funnel_status(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);on=False;raw=""
 try:
  r=subprocess.run(["tailscale","funnel","status"],capture_output=True,text=True,timeout=5)
  raw=(r.stdout+"\n"+r.stderr).strip();on="/live" in raw and "funnel on" in raw.lower()
 except Exception as e:raw=str(e)
 return{"enabled":on,"domain":_ts_domain(),"raw":raw[:600]}
@app.post("/api/funnel")
async def funnel_toggle(req:FunReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization)
 cmd=["tailscale","funnel","--bg","--set-path=/live","http://127.0.0.1:8000/live"] if req.enable else ["tailscale","funnel","--set-path=/live","off"]
 try:
  r=subprocess.run(cmd,capture_output=True,text=True,timeout=8)
  out=(r.stdout+"\n"+r.stderr).strip();ok=r.returncode==0
 except subprocess.TimeoutExpired as e:
  s=e.stdout;s=s.decode("utf-8","replace") if isinstance(s,bytes) else (s or "")
  er=e.stderr;er=er.decode("utf-8","replace") if isinstance(er,bytes) else (er or "")
  out=(s+"\n"+er).strip();ok=False
 except Exception as e:out=str(e);ok=False
 st=await funnel_status(authorization)
 return{"ok":ok,"enabled":st["enabled"],"domain":st["domain"],"out":out[:800]}

@app.get("/api/search")
async def api_search(q:str="",authorization:Optional[str]=Header(None)):
 verify_auth(authorization);q=q.strip().lower()
 if not q:return{"results":[]}
 res=[]
 for f in sorted(WORKSPACE_DIR.rglob("*")):
  if any(x in SKIP_DIRS for x in f.parts) or not f.is_file() or f.stat().st_size>300000:continue
  try:ls=f.read_text("utf-8","ignore").splitlines()
  except Exception:continue
  rel=str(f.relative_to(WORKSPACE_DIR))
  for i,ln in enumerate(ls,1):
   if q in ln.lower():
    res.append({"file":rel,"line":i,"text":ln.strip()[:120]})
    if len(res)>=60:return{"results":res}
 return{"results":res}
@app.get("/api/git/log")
async def api_git_log(authorization:Optional[str]=Header(None)):
 verify_auth(authorization)
 r=subprocess.run(["git","log","-n","25","--pretty=format:%h|%ad|%s","--date=format:%d.%m %H:%M"],cwd=WORKSPACE_DIR,capture_output=True,text=True)
 out=[]
 for ln in r.stdout.splitlines():
  p=ln.split("|",2)
  if len(p)==3:out.append({"hash":p[0],"date":p[1],"msg":p[2]})
 return{"commits":out}
@app.get("/api/git/diff")
async def api_git_diff(commit:str="",authorization:Optional[str]=Header(None)):
 verify_auth(authorization);c=commit.strip()
 cmd=["git","show","--stat","--patch",c] if c else ["git","diff"]
 r=subprocess.run(cmd,cwd=WORKSPACE_DIR,capture_output=True,text=True)
 return{"diff":(r.stdout or r.stderr or "Нет изменений")[:15000]}

_GH_CFG=PROJECTS_DIR/".gh_cfg.json"
class GhCfgReq(BaseModel):
 token:str=""
class GhCloneReq(BaseModel):
 repo:str
 name:str=""
class GhSyncReq(BaseModel):
 action:str="push"
 repo:str=""
 msg:str="Update from My Replit"
 create_repo:bool=False
 private:bool=True
def _gh_load():
 try:return json.loads(_GH_CFG.read_text("utf-8")) if _GH_CFG.exists() else {}
 except Exception:return {}
def _gh_norm(repo:str):
 r=repo.strip().rstrip("/")
 if r.endswith(".git"):r=r[:-4]
 if r.startswith("https://github.com/"):r=r[19:]
 elif r.startswith("http://github.com/"):r=r[18:]
 elif r.startswith("git@github.com:"):r=r[15:]
 return r.strip("/")
def _gh_run(args,cwd,tok=""):
 env={**os.environ,"GIT_TERMINAL_PROMPT":"0"}
 r=subprocess.run(args,cwd=cwd,capture_output=True,text=True,timeout=45,env=env)
 out=(r.stdout+"\n"+r.stderr).strip()
 if tok:out=out.replace(tok,"***")
 return r.returncode,out
def _ensure_gi(pdir:Path):
 gi=pdir/".gitignore"
 add=[".env",".sec_*.json",".db_*.json","__pycache__/","*.pyc","venv/",".venv/","node_modules/"]
 cur=gi.read_text("utf-8") if gi.exists() else ""
 ls=[x.strip() for x in cur.splitlines()]
 miss=[x for x in add if x not in ls]
 if miss:gi.write_text((cur.rstrip("\n")+"\n" if cur.strip() else "")+"\n".join(miss)+"\n","utf-8")
@app.get("/api/github/config")
async def gh_get(authorization:Optional[str]=Header(None)):
 verify_auth(authorization);c=_gh_load();tok=c.get("token","")
 rc,rem=_gh_run(["git","remote","get-url","origin"],WORKSPACE_DIR)
 rc2,br=_gh_run(["git","rev-parse","--abbrev-ref","HEAD"],WORKSPACE_DIR)
 return{"connected":bool(tok),"user":c.get("user",""),"masked":(tok[:4]+"..."+tok[-4:]) if len(tok)>8 else ("***" if tok else ""),"remote":rem if rc==0 else "","branch":br if rc2==0 else "main"}
@app.post("/api/github/config")
async def gh_set(req:GhCfgReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);tok=req.token.strip()
 if not tok:
  _GH_CFG.unlink(missing_ok=True);return{"ok":True,"connected":False,"user":""}
 usr=""
 try:
  async with httpx.AsyncClient(timeout=10.0) as cl:
   r=await cl.get("https://api.github.com/user",headers={"Authorization":f"token {tok}","Accept":"application/vnd.github+json"})
   if r.status_code==200:usr=r.json().get("login","")
   elif r.status_code==401:raise HTTPException(400,"Неверный GitHub токен")
 except HTTPException:raise
 except Exception:pass
 _GH_CFG.write_text(json.dumps({"token":tok,"user":usr},ensure_ascii=False),"utf-8")
 return{"ok":True,"connected":True,"user":usr}
@app.post("/api/github/clone")
async def gh_clone(req:GhCloneReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);slug=_gh_norm(req.repo)
 if "/" not in slug:raise HTTPException(400,"Укажи owner/repo или ссылку GitHub")
 raw_n=(req.name.strip() or slug.split("/")[-1])
 pname="".join(c if c.isalnum() or c in "-_" else "-" for c in raw_n).strip("-") or "gh-proj"
 dst=PROJECTS_DIR/pname
 if dst.exists():raise HTTPException(400,f"Проект {pname} уже существует")
 tok=_gh_load().get("token","")
 cu=f"https://{tok}@github.com/{slug}.git" if tok else f"https://github.com/{slug}.git"
 rc,out=_gh_run(["git","clone",cu,str(dst)],PROJECTS_DIR,tok)
 if rc!=0:
  shutil.rmtree(dst,ignore_errors=True);raise HTTPException(400,out or "Ошибка клонирования")
 _gh_run(["git","remote","set-url","origin",f"https://github.com/{slug}.git"],dst,tok)
 _ensure_gi(dst);_sw_proj(pname)
 return{"ok":True,"project":pname,"out":out}
@app.post("/api/github/sync")
async def gh_sync(req:GhSyncReq,authorization:Optional[str]=Header(None)):
 verify_auth(authorization);tok=_gh_load().get("token","")
 if not tok:raise HTTPException(400,"Сначала сохрани GitHub Token")
 slug=_gh_norm(req.repo)
 if req.create_repo:
  rname=(slug.split("/")[-1] if slug else WORKSPACE_DIR.name)
  async with httpx.AsyncClient(timeout=15.0) as cl:
   r=await cl.post("https://api.github.com/user/repos",headers={"Authorization":f"token {tok}","Accept":"application/vnd.github+json"},json={"name":rname,"private":req.private})
   if r.status_code in(200,201):slug=r.json().get("full_name",slug)
   elif r.status_code!=422:raise HTTPException(400,f"GitHub API: {r.text[:200]}")
 if slug:
  rc,_=_gh_run(["git","remote","get-url","origin"],WORKSPACE_DIR)
  cmd=["git","remote","set-url" if rc==0 else "add","origin",f"https://github.com/{slug}.git"]
  _gh_run(cmd,WORKSPACE_DIR)
 rc,rem=_gh_run(["git","remote","get-url","origin"],WORKSPACE_DIR)
 if rc!=0 or not rem:raise HTTPException(400,"Укажи репозиторий (owner/repo)")
 slug=_gh_norm(rem);clean_u=f"https://github.com/{slug}.git";auth_u=f"https://{tok}@github.com/{slug}.git"
 _ensure_gi(WORKSPACE_DIR)
 _gh_run(["git","config","user.email","bot@my-replit.local"],WORKSPACE_DIR)
 _gh_run(["git","config","user.name","My Replit"],WORKSPACE_DIR)
 _gh_run(["git","add","-A"],WORKSPACE_DIR)
 _gh_run(["git","commit","-m",req.msg.strip() or "Update"],WORKSPACE_DIR)
 _,br=_gh_run(["git","rev-parse","--abbrev-ref","HEAD"],WORKSPACE_DIR)
 br=br.strip() or "main"
 if br=="HEAD":br="main";_gh_run(["git","branch","-M","main"],WORKSPACE_DIR)
 _gh_run(["git","remote","set-url","origin",auth_u],WORKSPACE_DIR,tok)
 try:
  if req.action=="pull":rc,out=_gh_run(["git","pull","--rebase","origin",br],WORKSPACE_DIR,tok)
  else:rc,out=_gh_run(["git","push","-u","origin",br],WORKSPACE_DIR,tok)
 finally:
  _gh_run(["git","remote","set-url","origin",clean_u],WORKSPACE_DIR,tok)
 if rc!=0:raise HTTPException(400,out or "Ошибка Git")
 return{"ok":True,"out":out or "Успешно синхронизировано"}


@app.get("/sw.js")
async def _sw_v18():
 from fastapi.responses import Response as _Resp
 js='const C="mr-v18";self.addEventListener("install",e=>self.skipWaiting());self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(ks=>Promise.all(ks.map(k=>caches.delete(k)))).then(()=>self.clients.claim())));self.addEventListener("fetch",e=>{if(e.request.method!=="GET")return;e.respondWith(fetch(e.request,{cache:"no-store"}).catch(()=>caches.match(e.request)))});'
 return _Resp(content=js,media_type="application/javascript",headers={"Cache-Control":"no-store"})
@app.middleware("http")
async def _nocache_mw(request,call_next):
 from fastapi.responses import Response as _R
 p=request.url.path
 if p=="/sw.js":
  _sf=Path("/opt/my-replit/sw.js")
  _js=_sf.read_text("utf-8") if _sf.is_file() else "self.addEventListener('fetch',()=>{});"
  return _R(content=_js,media_type="application/javascript",headers={"Cache-Control":"no-store","Service-Worker-Allowed":"/"})
 resp=await call_next(request)
 if p in("/","/index.html","/manifest.json","/sw.js") or p.startswith("/cm/"):
  resp.headers["Cache-Control"]="no-store, no-cache, must-revalidate, max-age=0"
 return resp
@app.get("/reset")
async def _reset_sw():
 from fastapi.responses import HTMLResponse as _H
 html="<!doctype html><script>Promise.all([navigator.serviceWorker?navigator.serviceWorker.getRegistrations().then(r=>Promise.all(r.map(x=>x.unregister()))):0,window.caches?caches.keys().then(k=>Promise.all(k.map(x=>caches.delete(x)))):0]).finally(()=>location.replace('/?v=18'))</script>"
 return _H(html,headers={"Clear-Site-Data":"\"cache\"","Cache-Control":"no-store"})
@app.get("/ide18")
async def _ide18():
 from fastapi.responses import FileResponse as _FR
 return _FR("/opt/my-replit/index.html",headers={"Cache-Control":"no-store"})
@app.get("/s18")
async def _s18_ui():
 from fastapi.responses import FileResponse as _F
 return _F("/opt/my-replit/index.html",headers={"Cache-Control":"no-store"})
# === OPT_S20_START ===
import logging as _s20_lg
from fastapi.middleware.gzip import GZipMiddleware as _s20_GZ
class _S20HF(_s20_lg.Filter):
 def filter(self,r): return "GET /health" not in r.getMessage()
_s20_lg.getLogger("uvicorn.access").addFilter(_S20HF())
app.add_middleware(_s20_GZ,minimum_size=500)
# === OPT_S20_END ===
# === S21_ALL_START ===
import time as _s21_tm, contextvars as _s21_cv, subprocess as _s20_sp, shutil as _s20_sh, json as _s20_js, difflib as _s20_df, logging as _s21_lg
from fastapi import Request as _s20_Req
class _S21LF(_s21_lg.Filter):
 def filter(self,r): m=r.getMessage(); return "/api/agent/job" not in m and "/api/agent/progress" not in m
_s21_lg.getLogger("uvicorn.access").addFilter(_S21LF())
_S20_SB = __import__("pathlib").Path("/opt/my-replit/.sandboxes"); _S20_SB.mkdir(exist_ok=True)
_S20_SKIP = {".git", "__pycache__", "node_modules", ".venv", "venv"}
def _s20_ws():
 p = __import__("pathlib").Path("/opt/my-replit/workspace")
 return p.resolve() if p.exists() else __import__("pathlib").Path("/opt/my-replit/projects/main").resolve()
def _s20_sb_dir():
 ws = _s20_ws(); d = _S20_SB / ws.name; d.mkdir(parents=True, exist_ok=True); return ws, d
def _s20_cp(src, dst):
 c = 0
 for r, ds, fs in os.walk(src):
  ds[:] = [x for x in ds if x not in _S20_SKIP]
  rel = os.path.relpath(r, src); td = dst if rel == "." else dst / rel; td.mkdir(parents=True, exist_ok=True)
  for fn in fs:
   sf, df = __import__("pathlib").Path(r) / fn, td / fn
   if not df.exists() or sf.stat().st_mtime > df.stat().st_mtime + 0.01 or sf.stat().st_size != df.stat().st_size: _s20_sh.copy2(sf, df); c += 1
 return c
def _s20_snap(ws):
 sn = {}
 for r, ds, fs in os.walk(ws):
  ds[:] = [x for x in ds if x not in _S20_SKIP]
  for fn in fs:
   fp = __import__("pathlib").Path(r) / fn
   try: sn[str(fp)] = fp.read_bytes()
   except Exception: pass
 return sn
def _s20_link(tp):
 global WORKSPACE_DIR
 tmp = __import__("pathlib").Path("/opt/my-replit/.ws_lnk"); tmp.unlink(missing_ok=True); os.symlink(str(tp), str(tmp)); os.replace(str(tmp), "/opt/my-replit/workspace"); WORKSPACE_DIR = tp
@app.get("/api/sandbox/info")
async def _sb_info():
 ws, sb = _s20_sb_dir(); fs = [f for f in sb.rglob("*") if f.is_file() and not any(x in _S20_SKIP for x in f.parts)]
 if not fs: _s20_cp(ws, sb); fs = [f for f in sb.rglob("*") if f.is_file() and not any(x in _S20_SKIP for x in f.parts)]
 ch = sum(1 for f in fs if not (ws / f.relative_to(sb)).exists() or (ws / f.relative_to(sb)).read_bytes() != f.read_bytes())
 return {"project": ws.name, "files": len(fs), "changed": ch}
@app.get("/api/sandbox/diff")
async def _sb_diff():
 ws, sb = _s20_sb_dir()
 if not any(sb.iterdir()): _s20_cp(ws, sb)
 out = []; ch = 0
 for f in sorted(sb.rglob("*")):
  if not f.is_file() or any(x in _S20_SKIP for x in f.parts): continue
  rel = f.relative_to(sb); wf = ws / rel
  if not wf.exists():
   ch += 1; out.append(f"=== + Новый: {rel} ===")
   try: out.extend(["+ " + l for l in f.read_text("utf-8").splitlines()[:80]])
   except Exception: out.append("+ [бинарный]")
  elif wf.read_bytes() != f.read_bytes():
   ch += 1; out.append(f"=== Изменён: {rel} ===")
   try: out.extend(list(_s20_df.unified_diff(wf.read_text("utf-8").splitlines(), f.read_text("utf-8").splitlines(), lineterm=""))[2:120])
   except Exception: out.append("~ [бинарный]")
 return {"changed": ch, "diff": "\n".join(out)[:16000]}
@app.post("/api/sandbox/sync")
async def _sb_sync():
 ws, sb = _s20_sb_dir(); _s20_sh.rmtree(sb, ignore_errors=True); sb.mkdir(parents=True, exist_ok=True); return {"ok": True, "files": _s20_cp(ws, sb)}
@app.post("/api/sandbox/run")
async def _sb_run(request: _s20_Req):
 ws, sb = _s20_sb_dir()
 if not any(sb.iterdir()): _s20_cp(ws, sb)
 b = await request.json(); cmd = str(b.get("cmd", "")).strip()
 if not cmd: return {"code": 1, "out": "Пустая команда"}
 try:
  p = _s20_sp.run(cmd, shell=True, cwd=str(sb), capture_output=True, text=True, timeout=15)
  return {"code": p.returncode, "out": ((p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")).strip()[:8000]}
 except Exception as e: return {"code": 1, "out": str(e)}
@app.post("/api/sandbox/apply")
async def _sb_apply():
 ws, sb = _s20_sb_dir(); ap = 0
 for f in sb.rglob("*"):
  if f.is_file() and not any(x in _S20_SKIP for x in f.parts):
   wf = ws / f.relative_to(sb)
   if not wf.exists() or wf.read_bytes() != f.read_bytes(): wf.parent.mkdir(parents=True, exist_ok=True); _s20_sh.copy2(f, wf); ap += 1
 return {"ok": True, "applied": ap}
_s21_rid = _s21_cv.ContextVar("_s21_rid", default="")
_S21_PROG = {}; _S21_PROCS = {}
def _s21_init(rid, tg="", md=""):
 lbl = "🧪 Sandbox" if tg == "sandbox" else ("💬 Вопрос" if md == "ask" else "📁 Проект")
 _S21_PROG[rid] = {"status": "running", "t0": _s21_tm.monotonic(), "step": f"🚀 Запуск ({lbl})", "steps": [{"t": 0.0, "msg": f"Запуск ({lbl})"}], "result": None, "error": ""}
def _s21_step(msg):
 st = _S21_PROG.get(_s21_rid.get())
 if not st: return
 dt = round(_s21_tm.monotonic() - st["t0"], 1); st["step"] = msg
 if st["steps"] and "💭" in msg and "💭" in st["steps"][-1]["msg"]: st["steps"][-1] = {"t": dt, "msg": msg}
 else: st["steps"].append({"t": dt, "msg": msg})
 _s21_save(_s21_rid.get())
def _s21_save(rid):
 st = _S21_PROG.get(rid)
 if not st: return
 try:
  __import__("pathlib").Path("/tmp/agent_jobs").mkdir(parents=True, exist_ok=True)
  __import__("pathlib").Path(f"/tmp/agent_jobs/{rid}.json").write_text(__import__("json").dumps({"id": rid, "status": st["status"], "step": st["step"], "steps": st["steps"][-60:], "elapsed": round(_s21_tm.monotonic() - st["t0"], 1), "result": st.get("result"), "error": st.get("error", "")}, ensure_ascii=False), encoding="utf-8")
 except Exception: pass
def _s21_done():
 st = _S21_PROG.get(_s21_rid.get()); return st["steps"] if st else []
def _s21_elapsed():
 st = _S21_PROG.get(_s21_rid.get()); return round(_s21_tm.monotonic() - st["t0"], 1) if st else 0.0
async def _s21_run_oc(system_prompt, current_files, checkpoint, _hl, _hf, user_prompt):
 import asyncio, os, re, shutil
 os.makedirs("/tmp/oc-empty", exist_ok=True); env = os.environ.copy(); env["HOME"] = "/root"
 env["OPENCODE_API_KEY"] = "oc_sk_11148e89b987_qk9szjZdU-v0VbBMUNEgefVXZaNhpgL0"
 env["PATH"] = "/root/.opencode/bin:/root/.local/bin:/root/bin:/usr/local/bin:" + env.get("PATH", "")
 oc_bin = shutil.which("opencode", path=env["PATH"]) or "/root/.opencode/bin/opencode"
 _um = os.environ.get("LLM_MODEL", "").strip()
 models = ([_um if "/" in _um else f"opencode/{_um}"] if _um else []) + ["opencode/deepseek-v4.1-flash-free", "opencode/hy4-flash-free", "opencode/seaglass-alpha-free", "opencode/big-pickle"]
 raw_text = ""; used_model = ""; errs = []; rid = _s21_rid.get()
 for mdl in models:
  sm = mdl.split("/")[-1]; _s21_step(f"🧠 Запрос к модели {sm}...")
  try:
   proc = await asyncio.create_subprocess_exec(oc_bin, "run", "--model", mdl, "--format", "json", system_prompt, cwd="/tmp/oc-empty", env=env, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
   if rid: _S21_PROCS[rid] = proc
   chunks = []; m_err = ""; th_n = 0; s_rep = False; s_fl = set(); s_cmd = False; dl = _s21_tm.monotonic() + 75.0
   while True:
    rem = dl - _s21_tm.monotonic()
    if rem <= 0: proc.kill(); raise asyncio.TimeoutError()
    lb = await asyncio.wait_for(proc.stdout.readline(), timeout=rem)
    if not lb: break
    ln = lb.decode("utf-8", errors="replace").strip()
    if not ln.startswith("{"): continue
    try: ev = json.loads(ln)
    except Exception: continue
    et = ev.get("type", "")
    if et in ("reasoning", "thinking"):
     pt = ev.get("part", {}); th_n += len(pt.get("text", "") if isinstance(pt, dict) else str(ev.get("text", "")))
     _s21_step(f"💭 Продумываю решение ({th_n} симв.)...")
    elif et == "tool_use": _s21_step(f"🔧 Действие ИИ: {ev.get('tool', 'step')}")
    elif et == "text":
     chunks.append(ev.get("part", {}).get("text", "")); cs = "".join(chunks)
     if not s_rep and "reply" in cs: s_rep = True; _s21_step("📝 Формулирую план и описание...")
     if "\"files\"" in cs:
      for fn in re.findall("([a-zA-Z0-9_./-]+\\.[a-zA-Z0-9]{1,6})\\\" *:", cs.split("\"files\"", 1)[1]):
       if fn not in s_fl: s_fl.add(fn); _s21_step(f"{'✏️ Редактирую' if fn in current_files else '🆕 Создаю'} {fn}...")
     if not s_cmd and "\"command\"" in cs: s_cmd = True; _s21_step("⚡ Готовлю команду запуска...")
    elif et == "error": m_err = str(ev.get("error", ""))[:140]
   await asyncio.wait_for(proc.wait(), timeout=5.0); raw_text = "".join(chunks).strip()
   if raw_text: used_model = sm; _s21_step(f"📦 Ответ получен от {sm}"); break
   errs.append(f"{mdl}: {m_err or (await proc.stderr.read()).decode('utf-8', errors='replace')[:100]}")
  except Exception as ex: errs.append(f"{mdl}: {type(ex).__name__}")
 if not raw_text:
  _s21_step("⚠️ Модель не вернула ответ"); data = {"reply": "⚠️ OpenCode занят: " + " | ".join(errs), "files": {}, "command": ""}
 else:
  raw_text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.S).strip()
  if raw_text.startswith("```"): raw_text = raw_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
  if "{" in raw_text and "}" in raw_text: raw_text = raw_text[raw_text.index("{"):raw_text.rindex("}") + 1]
  try: data = json.loads(raw_text)
  except Exception: data = {"reply": raw_text, "files": {}, "command": ""}
 _hl.extend([{"role": "Пользователь", "text": user_prompt[:600]}, {"role": "Агент", "text": str(data.get("reply", ""))[:600]}])
 _hf.write_text(json.dumps(_hl[-8:], ensure_ascii=False), encoding="utf-8"); changed_files = []
 for rel_path, content in (data.get("files") or {}).items():
  target = safe_path(rel_path); old_l = len(target.read_text("utf-8", errors="replace").splitlines()) if target.exists() else None
  target.parent.mkdir(parents=True, exist_ok=True); ns = str(content); target.write_text(ns, encoding="utf-8"); nl = len(ns.splitlines()); changed_files.append(rel_path)
  if old_l is None: _s21_step(f"🆕 Записан {rel_path} ({nl} строк)")
  else: dl = nl - old_l; _s21_step(f"✍️ Записан {rel_path} ({nl} строк, {'+'+str(dl) if dl>=0 else dl})")
  if rel_path.endswith(".py"):
   ck = subprocess.run(["python3", "-m", "py_compile", str(target)], capture_output=True, text=True, timeout=8)
   _s21_step(f"✅ Синтаксис {rel_path} — ОК" if ck.returncode == 0 else f"⚠️ Ошибка {rel_path}: {(ck.stderr or ck.stdout).strip()[:70]}")
 cmd_output = ""; cmd = (data.get("command") or "").strip()
 if cmd:
  _s21_step(f"⚙️ Выполняю: {cmd[:50]}"); er = subprocess.run(cmd, shell=True, cwd=WORKSPACE_DIR, env=_proc_env(), capture_output=True, text=True, timeout=20)
  cmd_output = (er.stdout + er.stderr).strip(); _s21_step(f"📤 Команда завершена (код {er.returncode})")
 _s21_step("🏁 Разработка завершена")
 if used_model and isinstance(data.get("reply"), str): data["reply"] += f"\n\n[{used_model}]"
 return {"reply": data.get("reply", "Готово!"), "changed_files": changed_files, "checkpoint": checkpoint, "command": cmd, "command_output": cmd_output, "cmd_output": cmd_output, "steps": _s21_done(), "elapsed": _s21_elapsed(), "files": read_workspace_files()}
async def _s21_bg(jid, pr, md, tg, ml, auth):
 _s21_rid.set(jid); orig_ws = _s20_ws(); orig_cwd = os.getcwd(); swapped = False
 if tg == "sandbox" and md != "ask":
  _, sb = _s20_sb_dir()
  if not any(sb.iterdir()): _s20_cp(orig_ws, sb)
  _s20_link(sb); os.chdir(str(sb)); swapped = True
 sn = _s20_snap(_s20_ws()) if md == "ask" else None
 if md == "ask": pr = "[ASK MODE: Ответь на вопрос, НЕ меняй и НЕ создавай файлы.]\n" + pr
 oe = {k: os.environ.get(k) for k in ("LLM_MODEL", "OPENAI_MODEL", "DEEPSEEK_MODEL")}
 if ml and ml != "auto":
  for k in oe: os.environ[k] = ml
 try:
  res = await run_agent(AgentRequest(prompt=pr), auth)
  if _S21_PROG.get(jid, {}).get("status") == "running": _S21_PROG[jid]["status"] = "done"; _S21_PROG[jid]["result"] = res; _s21_save(jid)
 except Exception as e:
  if jid in _S21_PROG and _S21_PROG[jid].get("status") == "running": _S21_PROG[jid]["status"] = "error"; _S21_PROG[jid]["error"] = str(e); _s21_save(jid)
 finally:
  if ml and ml != "auto":
   for k, v in oe.items():
    if v is None: os.environ.pop(k, None)
    else: os.environ[k] = v
  if sn is not None:
   cur = _s20_snap(_s20_ws())
   for ps in cur:
    if ps not in sn:
     try: __import__("pathlib").Path(ps).unlink(missing_ok=True)
     except Exception: pass
   for ps, ct in sn.items():
    fp = __import__("pathlib").Path(ps)
    if not fp.exists() or fp.read_bytes() != ct: fp.parent.mkdir(parents=True, exist_ok=True); fp.write_bytes(ct)
  if swapped: _s20_link(orig_ws); os.chdir(orig_cwd)
@app.post("/api/agent/start")
async def _s21_start(request: _s20_Req, authorization: Optional[str] = Header(None)):
 verify_auth(authorization); b = await request.json(); pr = str(b.get("prompt", "")).strip()
 if not pr: raise HTTPException(400, "Empty prompt")
 md = str(b.get("mode") or request.headers.get("x-agent-mode", "code")).lower()
 tg = str(b.get("target") or request.headers.get("x-agent-target", "project")).lower()
 ml = str(b.get("model") or request.headers.get("x-agent-model", "auto")).strip()
 jid = "j" + str(int(_s21_tm.time() * 1000)); _s21_init(jid, tg, md)
 __import__("asyncio").create_task(_s21_bg(jid, pr, md, tg, ml, authorization))
 return {"job_id": jid}
@app.get("/api/agent/job")
async def _s21_job(id: str = "", authorization: Optional[str] = Header(None)):
 verify_auth(authorization); st = _S21_PROG.get(id)
 if st: return {"status": st["status"], "step": st["step"], "steps": st["steps"][-40:], "elapsed": round(_s21_tm.monotonic() - st["t0"], 1), "result": st.get("result"), "error": st.get("error", "")}
 fp = __import__("pathlib").Path(f"/tmp/agent_jobs/{id}.json")
 if fp.exists():
  try: return __import__("json").loads(fp.read_text("utf-8"))
  except Exception: pass
 return {"status": "error", "error": "Задача не найдена"}
@app.get("/api/agent/jobs")
async def _s21_jobs(authorization: Optional[str] = Header(None)):
 verify_auth(authorization); d = __import__("pathlib").Path("/tmp/agent_jobs")
 if not d.exists(): return {"jobs": []}
 items = []
 for f in sorted(d.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:8]:
  try: j = __import__("json").loads(f.read_text("utf-8")); items.append({"id": j.get("id"), "status": j.get("status"), "step": j.get("step"), "elapsed": j.get("elapsed", 0), "steps": j.get("steps", [])[-20:], "result": j.get("result")})
  except Exception: pass
 return {"jobs": items}
@app.post("/api/agent/cancel")
async def _s21_cancel(id: str = ""):
 pr = _S21_PROCS.pop(id, None)
 if pr and pr.returncode is None:
  try: pr.kill()
  except Exception: pass
 if id in _S21_PROG: _S21_PROG[id]["status"] = "cancelled"
 return {"ok": True}
# === S21_ALL_END ===
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model": GEMINI_MODEL,
        "cpu": psutil.cpu_percent(interval=0.1),
        "ram": psutil.virtual_memory().percent,
        "disk": psutil.disk_usage("/").percent,
    }


@app.get("/preview")
@app.get("/preview/{file_path:path}")
async def preview_file(file_path: str = "index.html"):
    target = safe_path(file_path or "index.html")
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден")
    return FileResponse(target)


@app.get("/api/files")
async def get_files(authorization: Optional[str] = Header(None)):
    verify_auth(authorization)
    tf=read_workspace_files();return {"files":tf,"assets":[x for x in _list_assets() if x not in tf]}


@app.post("/api/files")
async def save_file(req: FileSaveRequest, authorization: Optional[str] = Header(None)):
    verify_auth(authorization)
    target = safe_path(req.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(req.content, encoding="utf-8")
    return {"status": "saved", "path": req.path}


@app.post("/api/exec")
async def exec_command(req: ExecRequest, authorization: Optional[str] = Header(None)):
    verify_auth(authorization)
    try:
        res = subprocess.run(
            req.cmd,
            shell=True,
            cwd=WORKSPACE_DIR,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return {"stdout": res.stdout, "stderr": res.stderr, "code": res.returncode}
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": "Таймаут выполнения (30 сек)", "code": 124}


@app.post("/api/rollback")
async def rollback(req: RollbackRequest, authorization: Optional[str] = Header(None)):
    pathlib.Path(f"/opt/my-replit/projects/.hist_{WORKSPACE_DIR.name}.json").unlink(missing_ok=True)
    verify_auth(authorization)
    run_git("reset", "--hard", req.commit)
    run_git("clean", "-fd")
    return {"status": "rolled_back", "files": read_workspace_files()}


@app.post("/api/agent")
async def run_agent(req: AgentRequest, authorization: Optional[str] = Header(None)):
    verify_auth(authorization)

    run_git("add", "-A")
    run_git("commit", "--allow-empty", "-m", f"Before: {req.prompt[:40]}")
    checkpoint = run_git("rev-parse", "--short", "HEAD"); _s21_step(f"📸 Git-чекпоинт #{checkpoint}")

    current_files = read_workspace_files(); _s21_step(f"📖 Изучаю проект: {len(current_files)} файл(ов)")
    # HISTORY_PATCH
    from pathlib import Path as _HistPath
    _hf = _HistPath(f"/opt/my-replit/projects/.hist_{WORKSPACE_DIR.name}.json")
    _hl = json.loads(_hf.read_text(encoding="utf-8")) if _hf.exists() else []
    _hb = ("История последних сообщений:\n" + "\n".join(f"{m['role']}: {m['text']}" for m in _hl[-6:]) + "\n\n") if _hl else ""
    _sk=list(_load_secrets());_hb+=(f"Secrets(os.getenv):{chr(44).join(_sk)}{chr(10)*2}" if _sk else "")
    _hb+="Встроенная БД: from replit_db import db (dict-хранилище проекта)\n\n"
    system_prompt = (
        "Ты ИИ-агент для разработки внутри мобильной IDE. Отвечай на русском языке.\n"
        "Верни строго JSON без markdown-обертки формата:\n"
        '{"reply": "краткое объяснение что сделано", '
        '"files": {"имя_файла": "полное новое содержимое файла"}, '
        '"command": "опциональная bash-команда или пустая строка"}\n'
        "Включай в поле files только те файлы, которые нужно создать или изменить.\n\n"
        f"{_hb}Текущие файлы проекта:\n{json.dumps(current_files, ensure_ascii=False)}\n\n"
        f"Запрос пользователя: {req.prompt}"
    )

    # OPENCODE_PATCH
    return await _s21_run_oc(system_prompt, current_files, checkpoint, _hl, _hf, req.prompt)


@app.websocket("/ws/terminal")
async def ws_terminal(websocket: WebSocket, token: str = ""):
    if token != APP_TOKEN:
        await websocket.close(code=1008)
        return
    await websocket.accept()

    master_fd, slave_fd = pty.openpty()
    pid = os.fork()
    if pid == 0:
        os.setsid()
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        os.close(master_fd)
        os.close(slave_fd)
        os.chdir(WORKSPACE_DIR)
        env = os.environ.copy()
        env["TERM"] = "xterm-256color";env.update(_proc_env())
        os.execvpe("/bin/bash", ["/bin/bash", "-i"], env)

    os.close(slave_fd)
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Optional[bytes]] = asyncio.Queue()

    def on_read():
        try:
            chunk = os.read(master_fd, 4096)
            queue.put_nowait(chunk if chunk else None)
        except OSError:
            queue.put_nowait(None)

    loop.add_reader(master_fd, on_read)

    async def sender():
        while True:
            chunk = await queue.get()
            if chunk is None:
                break
            await websocket.send_text(chunk.decode("utf-8", errors="replace"))

    task = asyncio.create_task(sender())
    try:
        while True:
            msg = await websocket.receive_text()
            if msg.startswith("{") and '"resize"' in msg:
                try:
                    p = json.loads(msg)
                    if p.get("type") == "resize":
                        ws = struct.pack("HHHH", int(p["rows"]), int(p["cols"]), 0, 0)
                        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, ws)
                        continue
                except Exception:
                    pass
            os.write(master_fd, msg.encode("utf-8"))
    except WebSocketDisconnect:
        pass
    finally:
        loop.remove_reader(master_fd)
        task.cancel()
        try:
            os.close(master_fd)
        except OSError:
            pass
        try:
            os.kill(pid, signal.SIGTERM)
            os.waitpid(pid, os.WNOHANG)
        except OSError:
            pass

from fastapi.responses import Response
@app.get("/api/export-zip")
async def export_zip(token: str = "", authorization: Optional[str] = Header(None)):
    if token != APP_TOKEN: verify_auth(authorization)
    ws = WORKSPACE_DIR
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in ws.rglob("*"):
            if f.is_file() and ".git" not in f.parts:
                z.write(f, f.relative_to(ws))
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f"attachment; filename={WORKSPACE_DIR.name}.zip"})

@app.post("/api/new-project")
async def new_project(authorization: Optional[str] = Header(None)):
    verify_auth(authorization)
    ws = WORKSPACE_DIR
    bk = pathlib.Path("/opt/my-replit/backups"); bk.mkdir(exist_ok=True)
    files = [f for f in ws.rglob("*") if f.is_file() and ".git" not in f.parts]
    if files:
        with zipfile.ZipFile(bk / f"bk_{datetime.datetime.now():%Y%m%d_%H%M%S}.zip", "w") as z:
            for f in files: z.write(f, f.relative_to(ws))
    for x in ws.iterdir():
        if x.name != ".git": shutil.rmtree(x) if x.is_dir() else x.unlink()
    (ws / "index.html").write_text("<h1>New Project</h1>", "utf-8")
    pathlib.Path(f"/opt/my-replit/projects/.hist_{WORKSPACE_DIR.name}.json").unlink(missing_ok=True)
    return {"status": "ok"}
