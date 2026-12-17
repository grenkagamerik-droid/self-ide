import asyncio
import base64
import contextvars
import datetime
import difflib
import fcntl
import io
import json
import logging
import os
import pty
import re
import shutil
import signal
import struct
import termios
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

import httpx
import psutil
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel

load_dotenv("/opt/my-replit/.env")

APP_TOKEN = os.getenv("APP_TOKEN", "changeme")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OPENCODE_API_KEY = os.getenv("OPENCODE_API_KEY", "")

BASE_DIR = Path("/opt/my-replit")
PROJECTS_DIR = BASE_DIR / "projects"
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
BACKUPS_DIR = BASE_DIR / "backups"
BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
PUB_DIR = BASE_DIR / "published"
PUB_DIR.mkdir(parents=True, exist_ok=True)
PUB_CFG = PUB_DIR / ".config.json"
SANDBOX_ROOT = BASE_DIR / ".sandboxes"
SANDBOX_ROOT.mkdir(parents=True, exist_ok=True)
JOBS_DIR = Path("/tmp/agent_jobs")
JOBS_DIR.mkdir(parents=True, exist_ok=True)

WORKSPACE_DIR = (BASE_DIR / "workspace").resolve()
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv"}
BIN_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg",
    ".woff", ".woff2", ".ttf", ".mp3", ".mp4", ".zip", ".db", ".sqlite", ".pyc",
}
PROJ_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")
JOB_RE = re.compile(r"^j\d{10,20}$")

app = FastAPI(title="My Mobile Replit Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=500)


class _AccessFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return (
            "GET /health" not in msg
            and "/api/agent/job" not in msg
            and "/api/agent/progress" not in msg
        )


logging.getLogger("uvicorn.access").addFilter(_AccessFilter())


@app.middleware("http")
async def _nocache_mw(request: Request, call_next):
    resp = await call_next(request)
    p = request.url.path
    if p in ("/", "/index.html", "/manifest.json", "/sw.js") or p.startswith("/cm/"):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


async def _run_cmd(
    args,
    cwd: Optional[Path] = None,
    env: Optional[dict] = None,
    timeout: float = 30.0,
    shell: bool = False,
) -> tuple[int, str, str]:
    if shell:
        proc = await asyncio.create_subprocess_shell(
            args,
            cwd=str(cwd) if cwd else None,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    else:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd) if cwd else None,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return (
            proc.returncode or 0,
            out_b.decode("utf-8", errors="replace"),
            err_b.decode("utf-8", errors="replace"),
        )
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except Exception:
            pass
        return 124, "", f"Таймаут выполнения ({int(timeout)} сек)"


async def arun_git(*args: str, cwd: Optional[Path] = None, timeout: float = 30.0) -> tuple[int, str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    rc, out, err = await _run_cmd(["git", *args], cwd=cwd or WORKSPACE_DIR, env=env, timeout=timeout)
    return rc, (out or err).strip()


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
        import subprocess
        for cmd in (
            ["git", "init"],
            ["git", "config", "user.name", "ReplitAgent"],
            ["git", "config", "user.email", "agent@local"],
            ["git", "add", "-A"],
            ["git", "commit", "-m", "Initial commit"],
        ):
            subprocess.run(cmd, cwd=WORKSPACE_DIR, capture_output=True)


init_workspace()
psutil.cpu_percent(interval=None)


def verify_auth(authorization: Optional[str] = Header(None)):
    if not authorization or authorization != f"Bearer {APP_TOKEN}":
        raise HTTPException(status_code=403, detail="Неверный токен доступа")


def _check_frame_auth(request: Request, token: str = "") -> bool:
    auth = request.headers.get("authorization", "")
    if auth == f"Bearer {APP_TOKEN}":
        return True
    if token == APP_TOKEN:
        return True
    if request.cookies.get("mr_tok") == APP_TOKEN:
        return True
    raise HTTPException(status_code=403, detail="Неверный токен доступа")


def _attach_tok_cookie(resp: Response, token: str):
    if token == APP_TOKEN:
        resp.set_cookie("mr_tok", APP_TOKEN, httponly=True, samesite="lax", path="/")


def safe_path(rel_path: str, base: Optional[Path] = None) -> Path:
    root = (base or WORKSPACE_DIR).resolve()
    clean = rel_path.lstrip("/")
    target = (root / clean).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=400, detail="Недопустимый путь файла")
    return target


def read_workspace_files(base: Optional[Path] = None) -> Dict[str, str]:
    root = (base or WORKSPACE_DIR).resolve()
    files: Dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() not in BIN_EXTS and path.stat().st_size <= 60_000:
            rel = str(path.relative_to(root))
            try:
                files[rel] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                pass
    return files


def _list_assets(base: Optional[Path] = None) -> List[str]:
    root = (base or WORKSPACE_DIR).resolve()
    res = []
    for p in sorted(root.rglob("*")):
        if any(x in SKIP_DIRS for x in p.parts):
            continue
        if p.is_file():
            res.append(str(p.relative_to(root)))
    return res


def _sw_proj(n: str):
    global WORKSPACE_DIR
    d = (PROJECTS_DIR / n).resolve()
    tmp = BASE_DIR / ".ws_lnk"
    tmp.unlink(missing_ok=True)
    os.symlink(str(d), str(tmp))
    os.replace(str(tmp), str(BASE_DIR / "workspace"))
    WORKSPACE_DIR = d


# ------------------------------------------------------------------ Models
class FileSaveRequest(BaseModel):
    path: str
    content: str


class FPathReq(BaseModel):
    path: str


class FRenReq(BaseModel):
    old_path: str
    new_path: str


class FUpReq(BaseModel):
    path: str
    b64: str


class ExecRequest(BaseModel):
    cmd: str


class AgentRequest(BaseModel):
    prompt: str


class AutoAgentReq(BaseModel):
    prompt: str
    max_steps: int = 3


class RollbackRequest(BaseModel):
    commit: str


class ProjReq(BaseModel):
    name: str
    template: str = "web"


class SecReq(BaseModel):
    key: str
    value: str = ""


class DbReq(BaseModel):
    key: str = ""
    value: str = ""


class DepReq(BaseModel):
    mode: str = "static"
    port: int = 0


class BgReq(BaseModel):
    cmd: str = ""
    project: str = ""
    always_on: bool = False


class FunReq(BaseModel):
    enable: bool = True


class PkgReq(BaseModel):
    name: str
    manager: str = "pip"


class GhCfgReq(BaseModel):
    token: str = ""


class GhCloneReq(BaseModel):
    repo: str
    name: str = ""


class GhSyncReq(BaseModel):
    action: str = "push"
    repo: str = ""
    msg: str = "Update from My Replit"
    create_repo: bool = False
    private: bool = True


# ------------------------------------------------------------------ UI & PWA
@app.get("/")
@app.get("/ide18")
@app.get("/s18")
async def ui():
    return FileResponse(BASE_DIR / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/cm/{fp:path}")
async def cm_asset(fp: str):
    cm_root = (BASE_DIR / "cm").resolve()
    target = (cm_root / fp).resolve()
    try:
        target.relative_to(cm_root)
    except ValueError:
        raise HTTPException(404)
    if not target.is_file():
        raise HTTPException(404)
    return FileResponse(target)


@app.get("/icon.png")
async def pwa_ico():
    return FileResponse(BASE_DIR / "cm/icon.png", media_type="image/png")


@app.get("/icon512.png")
async def pwa_ico512():
    f = BASE_DIR / "cm/icon512.png"
    return FileResponse(f if f.is_file() else BASE_DIR / "cm/icon.png", media_type="image/png")


@app.get("/manifest.json")
async def pwa_man():
    mf = BASE_DIR / "manifest.json"
    if mf.is_file():
        return FileResponse(mf, media_type="application/manifest+json", headers={"Cache-Control": "no-store"})
    fallback = {
        "name": "My Replit — мобильная IDE",
        "short_name": "My Replit",
        "id": "/",
        "scope": "/",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b1120",
        "theme_color": "#0b1120",
        "lang": "ru",
        "icons": [
            {"src": "/icon.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/icon512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        ],
    }
    return Response(json.dumps(fallback), media_type="application/manifest+json", headers={"Cache-Control": "no-store"})


@app.get("/sw.js")
async def pwa_sw():
    sf = BASE_DIR / "sw.js"
    js = sf.read_text("utf-8") if sf.is_file() else "self.addEventListener('fetch',()=>{});"
    return Response(js, media_type="application/javascript", headers={"Cache-Control": "no-store", "Service-Worker-Allowed": "/"})


@app.get("/reset")
async def _reset_sw():
    html = (
        "<!doctype html><script>Promise.all(["
        "navigator.serviceWorker?navigator.serviceWorker.getRegistrations().then(r=>Promise.all(r.map(x=>x.unregister()))):0,"
        "window.caches?caches.keys().then(k=>Promise.all(k.map(x=>caches.delete(x)))):0"
        "]).finally(()=>location.replace('/?v=22'))</script>"
    )
    return HTMLResponse(html, headers={"Clear-Site-Data": '"cache"', "Cache-Control": "no-store"})


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model": GEMINI_MODEL,
        "cpu": psutil.cpu_percent(interval=None),
        "ram": psutil.virtual_memory().percent,
        "disk": psutil.disk_usage("/").percent,
    }


# ------------------------------------------------------------------ Projects
@app.get("/api/projects", dependencies=[Depends(verify_auth)])
async def list_projs():
    ps = sorted([p.name for p in PROJECTS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")])
    return {"current": WORKSPACE_DIR.name, "projects": ps}


@app.post("/api/projects/switch", dependencies=[Depends(verify_auth)])
async def sw_proj(req: ProjReq):
    n = req.name.strip()
    if not PROJ_RE.fullmatch(n) or not (PROJECTS_DIR / n).is_dir():
        raise HTTPException(400, "Проект не найден")
    _sw_proj(n)
    return {"current": n, "files": await asyncio.to_thread(read_workspace_files)}


@app.post("/api/projects/create", dependencies=[Depends(verify_auth)])
async def cr_proj(req: ProjReq):
    n = req.name.strip()
    if not PROJ_RE.fullmatch(n) or (PROJECTS_DIR / n).exists():
        raise HTTPException(400, "Недопустимое имя или проект уже существует")
    d = PROJECTS_DIR / n
    d.mkdir()
    tmpl = {
        "python": ("main.py", f"print({n!r})\n"),
        "bot": ("bot.py", f"import os\nprint({n!r})\n"),
        "tg": ("bot.py", f"import os\nprint({n!r})\n"),
    }
    fn, ct = tmpl.get(req.template, ("index.html", f"<h1>{n}</h1>\n"))
    (d / fn).write_text(ct, "utf-8")
    _sw_proj(n)
    await arun_git("init", cwd=d)
    await arun_git("config", "user.email", "agent@local", cwd=d)
    await arun_git("config", "user.name", "ReplitAgent", cwd=d)
    await arun_git("add", "-A", cwd=d)
    await arun_git("commit", "-m", "Initial commit", cwd=d)
    return {"current": n, "files": await asyncio.to_thread(read_workspace_files)}


@app.post("/api/projects/delete", dependencies=[Depends(verify_auth)])
async def del_proj(req: ProjReq):
    n = req.name.strip()
    ps = sorted([p.name for p in PROJECTS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")])
    if n not in ps or len(ps) < 2 or n == "main":
        raise HTTPException(400, "Нельзя удалить проект")
    d = PROJECTS_DIR / n
    zip_path = BACKUPS_DIR / f"del_{n}_{datetime.datetime.now():%Y%m%d_%H%M%S}.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        for f in d.rglob("*"):
            if f.is_file() and ".git" not in f.parts:
                z.write(f, f.relative_to(d))
    if WORKSPACE_DIR.name == n:
        _sw_proj([x for x in ps if x != n][0])
    shutil.rmtree(d)
    for prefix in (".hist_", ".sec_", ".db_"):
        (PROJECTS_DIR / f"{prefix}{n}.json").unlink(missing_ok=True)
    return {"current": WORKSPACE_DIR.name}


# ------------------------------------------------------------------ Secrets & DB
def _sec_f(proj: Optional[str] = None) -> Path:
    return PROJECTS_DIR / f".sec_{proj or WORKSPACE_DIR.name}.json"


def _load_secrets(proj: Optional[str] = None) -> Dict[str, str]:
    f = _sec_f(proj)
    try:
        return json.loads(f.read_text("utf-8")) if f.exists() else {}
    except Exception:
        return {}


def _db_f(proj: Optional[str] = None) -> Path:
    return PROJECTS_DIR / f".db_{proj or WORKSPACE_DIR.name}.json"


def _load_db(proj: Optional[str] = None) -> dict:
    f = _db_f(proj)
    try:
        return json.loads(f.read_text("utf-8")) if f.exists() else {}
    except Exception:
        return {}


def _env_for(proj: Optional[str] = None) -> dict:
    name = proj or WORKSPACE_DIR.name
    return {
        **os.environ,
        **_load_secrets(name),
        "MY_REPLIT_DB_FILE": str(_db_f(name)),
        "PYTHONPATH": "/opt/my-replit/lib:" + os.environ.get("PYTHONPATH", ""),
    }


@app.get("/api/secrets", dependencies=[Depends(verify_auth)])
async def get_sec():
    return {"secrets": _load_secrets()}


@app.post("/api/secrets", dependencies=[Depends(verify_auth)])
async def set_sec(req: SecReq):
    k = req.key.strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", k):
        raise HTTPException(400, "Некорректное имя ключа")
    d = _load_secrets()
    d[k] = req.value
    _sec_f().write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    return {"secrets": d}


@app.post("/api/secrets/delete", dependencies=[Depends(verify_auth)])
async def del_sec(req: SecReq):
    d = _load_secrets()
    d.pop(req.key.strip(), None)
    _sec_f().write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    return {"secrets": d}


@app.get("/api/db", dependencies=[Depends(verify_auth)])
async def api_db_get():
    return {"db": _load_db()}


@app.post("/api/db", dependencies=[Depends(verify_auth)])
async def api_db_set(req: DbReq):
    k = req.key.strip()
    if not k:
        raise HTTPException(400, "Empty key")
    d = _load_db()
    try:
        v = json.loads(req.value)
    except Exception:
        v = req.value
    d[k] = v
    _db_f().write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")
    return {"db": d}


@app.post("/api/db/delete", dependencies=[Depends(verify_auth)])
async def api_db_del(req: DbReq):
    d = {} if req.key == "__all__" else _load_db()
    if req.key != "__all__":
        d.pop(req.key.strip(), None)
    _db_f().write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")
    return {"db": d}


# ------------------------------------------------------------------ Files
@app.get("/api/files", dependencies=[Depends(verify_auth)])
async def get_files():
    tf = await asyncio.to_thread(read_workspace_files)
    all_a = await asyncio.to_thread(_list_assets)
    return {"files": tf, "assets": [x for x in all_a if x not in tf]}


@app.post("/api/files", dependencies=[Depends(verify_auth)])
async def save_file(req: FileSaveRequest):
    target = safe_path(req.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(req.content, encoding="utf-8")
    return {"status": "saved", "path": req.path}


@app.post("/api/files/delete", dependencies=[Depends(verify_auth)])
async def del_file(req: FPathReq):
    t = safe_path(req.path)
    if t.is_file():
        t.unlink()
    return {"status": "ok"}


@app.post("/api/files/rename", dependencies=[Depends(verify_auth)])
async def ren_file(req: FRenReq):
    s = safe_path(req.old_path)
    d = safe_path(req.new_path)
    if not s.is_file():
        raise HTTPException(404, "Файл не найден")
    d.parent.mkdir(parents=True, exist_ok=True)
    s.rename(d)
    return {"status": "ok"}


@app.post("/api/files/upload", dependencies=[Depends(verify_auth)])
async def up_file(req: FUpReq):
    t = safe_path(req.path)
    t.parent.mkdir(parents=True, exist_ok=True)
    t.write_bytes(base64.b64decode(req.b64))
    return {"status": "ok", "path": req.path}


@app.get("/api/export-zip")
async def export_zip(token: str = "", authorization: Optional[str] = Header(None)):
    if token != APP_TOKEN:
        verify_auth(authorization)
    ws = WORKSPACE_DIR
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in ws.rglob("*"):
            if f.is_file() and ".git" not in f.parts:
                z.write(f, f.relative_to(ws))
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={ws.name}.zip"},
    )


@app.post("/api/new-project", dependencies=[Depends(verify_auth)])
async def new_project():
    ws = WORKSPACE_DIR
    files = [f for f in ws.rglob("*") if f.is_file() and ".git" not in f.parts]
    if files:
        with zipfile.ZipFile(BACKUPS_DIR / f"bk_{datetime.datetime.now():%Y%m%d_%H%M%S}.zip", "w") as z:
            for f in files:
                z.write(f, f.relative_to(ws))
    for x in ws.iterdir():
        if x.name != ".git":
            shutil.rmtree(x) if x.is_dir() else x.unlink()
    (ws / "index.html").write_text("<h1>New Project</h1>\n", "utf-8")
    (PROJECTS_DIR / f".hist_{ws.name}.json").unlink(missing_ok=True)
    return {"status": "ok"}


# ------------------------------------------------------------------ Preview, Proxy & Deploy
@app.get("/preview")
@app.get("/preview/{file_path:path}")
async def preview_file(request: Request, file_path: str = "index.html", token: str = ""):
    _check_frame_auth(request, token)
    target = safe_path(file_path or "index.html")
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден")
    resp = FileResponse(target)
    _attach_tok_cookie(resp, token)
    return resp


@app.api_route("/proxy/{port}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.api_route("/proxy/{port}/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy_port(port: int, req: Request, path: str = "", token: str = ""):
    _check_frame_auth(req, token)
    if port < 1024 or port > 65535 or port == 8000:
        raise HTTPException(400, "Bad port")
    url = f"http://127.0.0.1:{port}/{path}" + (f"?{req.url.query}" if req.url.query else "")
    hdr = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "content-length", "accept-encoding", "cookie")}
    try:
        async with httpx.AsyncClient(follow_redirects=False, timeout=15.0) as cl:
            r = await cl.request(req.method, url, headers=hdr, content=await req.body())
    except Exception:
        resp = Response(
            f"<body style=background:#0b1120;color:#e2e8f0;font-family:sans-serif;padding:20px>"
            f"<h3>Порт {port} не отвечает</h3><p>Запустите сервер во вкладке Запуск</p></body>",
            status_code=502,
            media_type="text/html",
        )
        _attach_tok_cookie(resp, token)
        return resp
    rh = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length", "connection")}
    for k in list(rh):
        if k.lower() == "location" and rh[k].startswith("/"):
            rh[k] = f"/proxy/{port}{rh[k]}"
    resp = Response(content=r.content, status_code=r.status_code, headers=rh)
    _attach_tok_cookie(resp, token)
    return resp


def _pub_cfg() -> dict:
    try:
        return json.loads(PUB_CFG.read_text("utf-8")) if PUB_CFG.exists() else {}
    except Exception:
        return {}


@app.get("/api/deploy", dependencies=[Depends(verify_auth)])
async def api_dep_get():
    c = _pub_cfg()
    n = WORKSPACE_DIR.name
    return {"project": n, "active": n in c, "info": c.get(n)}


@app.post("/api/deploy", dependencies=[Depends(verify_auth)])
async def api_dep_set(req: DepReq):
    n = WORKSPACE_DIR.name
    c = _pub_cfg()
    if req.mode == "static":
        dst = PUB_DIR / n
        if dst.exists():
            shutil.rmtree(dst)
        dst.mkdir(parents=True, exist_ok=True)
        for f in WORKSPACE_DIR.rglob("*"):
            if any(x in SKIP_DIRS for x in f.parts) or not f.is_file():
                continue
            t = dst / f.relative_to(WORKSPACE_DIR)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)
    elif req.port < 1024 or req.port > 65535 or req.port == 8000:
        raise HTTPException(400, "Bad port")
    c[n] = {"mode": req.mode, "port": req.port, "ts": datetime.datetime.now().strftime("%d.%m %H:%M")}
    PUB_CFG.write_text(json.dumps(c, ensure_ascii=False), "utf-8")
    return {"ok": True, "url": f"/live/{n}/", "info": c[n]}


@app.post("/api/deploy/stop", dependencies=[Depends(verify_auth)])
async def api_dep_stop():
    n = WORKSPACE_DIR.name
    c = _pub_cfg()
    c.pop(n, None)
    PUB_CFG.write_text(json.dumps(c, ensure_ascii=False), "utf-8")
    shutil.rmtree(PUB_DIR / n, ignore_errors=True)
    return {"ok": True}


@app.api_route("/live/{proj}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.api_route("/live/{proj}/{fp:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def live_app(proj: str, req: Request, fp: str = ""):
    if not PROJ_RE.fullmatch(proj):
        raise HTTPException(404)
    info = _pub_cfg().get(proj)
    if not info:
        return Response(
            "<body style=background:#0b1120;color:#e2e8f0;font-family:sans-serif;padding:24px>"
            "<h3>Проект не опубликован</h3></body>",
            404,
            media_type="text/html",
        )
    if req.url.path == f"/live/{proj}":
        return RedirectResponse(f"/live/{proj}/", 307)
    if info.get("mode") == "port":
        pt = int(info["port"])
        u = f"http://127.0.0.1:{pt}/{fp}" + (f"?{req.url.query}" if req.url.query else "")
        hd = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "content-length", "accept-encoding")}
        try:
            async with httpx.AsyncClient(follow_redirects=False, timeout=15.0) as cl:
                r = await cl.request(req.method, u, headers=hd, content=await req.body())
        except Exception:
            return Response("<h3>Сервер проекта не запущен</h3>", 502, media_type="text/html")
        rh = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length", "connection")}
        for k in list(rh):
            if k.lower() == "location" and rh[k].startswith("/"):
                rh[k] = f"/live/{proj}{rh[k]}"
        return Response(r.content, r.status_code, rh)
    base = (PUB_DIR / proj).resolve()
    tg = (base / (fp or "index.html")).resolve()
    try:
        tg.relative_to(base)
    except ValueError:
        raise HTTPException(404)
    if not tg.is_file():
        raise HTTPException(404)
    return FileResponse(tg)


# ------------------------------------------------------------------ Background Processes & Tailscale
_bg_procs: Dict[str, dict] = {}
_AO_CFG = PROJECTS_DIR / ".always_on.json"


def _ao_load() -> dict:
    try:
        return json.loads(_AO_CFG.read_text("utf-8")) if _AO_CFG.exists() else {}
    except Exception:
        return {}


def _ao_save(d: dict):
    _AO_CFG.write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")


def _ports_for(p) -> List[int]:
    if not p or p.poll() is not None:
        return []
    try:
        pr = psutil.Process(p.pid)
        pids = {pr.pid} | {c.pid for c in pr.children(recursive=True)}
        return sorted({
            c.laddr.port
            for c in psutil.net_connections("inet")
            if c.status == "LISTEN" and c.pid in pids and c.laddr.port != 8000
        })
    except Exception:
        return []


def _bg_launch(proj: str, cmd: str):
    import subprocess
    old = _bg_procs.get(proj)
    if old and old["p"].poll() is None:
        try:
            os.killpg(os.getpgid(old["p"].pid), signal.SIGTERM)
        except Exception:
            pass
    pdir = PROJECTS_DIR / proj
    if not pdir.is_dir():
        raise HTTPException(404, "Project not found")
    lf = Path(f"/tmp/mr_bg_{proj}.log")
    with open(lf, "w", encoding="utf-8") as f:
        pr = subprocess.Popen(
            cmd,
            shell=True,
            cwd=pdir,
            stdout=f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=_env_for(proj),
        )
    _bg_procs[proj] = {"p": pr, "cmd": cmd, "log": lf}


@app.on_event("startup")
async def _ao_boot():
    for pr, cmd in _ao_load().items():
        if (PROJECTS_DIR / pr).is_dir() and cmd:
            try:
                _bg_launch(pr, cmd)
            except Exception:
                pass


@app.post("/api/bg/start", dependencies=[Depends(verify_auth)])
@app.post("/api/run/start", dependencies=[Depends(verify_auth)])
async def bg_start(req: BgReq):
    proj = req.project.strip() or WORKSPACE_DIR.name
    cmd = req.cmd.strip()
    if not cmd:
        raise HTTPException(400, "Empty cmd")
    _bg_launch(proj, cmd)
    ao = _ao_load()
    if req.always_on:
        ao[proj] = cmd
    else:
        ao.pop(proj, None)
    _ao_save(ao)
    return {"status": "started", "project": proj, "always_on": proj in ao}


@app.post("/api/bg/stop", dependencies=[Depends(verify_auth)])
@app.post("/api/run/stop", dependencies=[Depends(verify_auth)])
async def bg_stop(req: Optional[BgReq] = None):
    proj = (req.project.strip() if req else "") or WORKSPACE_DIR.name
    old = _bg_procs.get(proj)
    if old and old["p"].poll() is None:
        try:
            os.killpg(os.getpgid(old["p"].pid), signal.SIGTERM)
        except Exception:
            pass
    _bg_procs.pop(proj, None)
    ao = _ao_load()
    if proj in ao:
        ao.pop(proj, None)
        _ao_save(ao)
    return {"status": "stopped", "project": proj}


@app.get("/api/bg/status", dependencies=[Depends(verify_auth)])
@app.get("/api/run/status", dependencies=[Depends(verify_auth)])
async def bg_status():
    proj = WORKSPACE_DIR.name
    ao = _ao_load()
    cur = _bg_procs.get(proj)
    lf = Path(f"/tmp/mr_bg_{proj}.log")
    run = bool(cur and cur["p"].poll() is None)
    all_r = [
        {"project": k, "cmd": v["cmd"], "ports": _ports_for(v["p"]), "always_on": k in ao}
        for k, v in list(_bg_procs.items())
        if v["p"].poll() is None
    ]
    return {
        "project": proj,
        "running": run,
        "cmd": cur["cmd"] if cur else ao.get(proj, ""),
        "ports": _ports_for(cur["p"]) if run else [],
        "always_on": proj in ao,
        "logs": lf.read_text("utf-8", "replace")[-6000:] if lf.exists() else "",
        "all": all_r,
    }


async def _ts_domain() -> str:
    rc, out, _ = await _run_cmd(["tailscale", "status", "--json"], timeout=5.0)
    if rc != 0:
        return ""
    try:
        return (json.loads(out).get("Self", {}).get("DNSName", "") or "").rstrip(".")
    except Exception:
        return ""


@app.get("/api/funnel", dependencies=[Depends(verify_auth)])
async def funnel_status():
    rc, out, err = await _run_cmd(["tailscale", "funnel", "status"], timeout=5.0)
    raw = (out + "\n" + err).strip()
    on = rc == 0 and "/live" in raw and "funnel on" in raw.lower()
    return {"enabled": on, "domain": await _ts_domain(), "raw": raw[:600]}


@app.post("/api/funnel", dependencies=[Depends(verify_auth)])
async def funnel_toggle(req: FunReq):
    cmd = (
        ["tailscale", "funnel", "--bg", "--set-path=/live", "http://127.0.0.1:8000/live"]
        if req.enable
        else ["tailscale", "funnel", "--set-path=/live", "off"]
    )
    rc, out, err = await _run_cmd(cmd, timeout=8.0)
    st = await funnel_status()
    return {"ok": rc == 0, "enabled": st["enabled"], "domain": st["domain"], "out": (out + "\n" + err).strip()[:800]}


# ------------------------------------------------------------------ Packages, Exec, Search, Git
@app.post("/api/exec", dependencies=[Depends(verify_auth)])
async def exec_command(req: ExecRequest):
    rc, out, err = await _run_cmd(req.cmd, cwd=WORKSPACE_DIR, env=_env_for(), timeout=30.0, shell=True)
    return {"stdout": out, "stderr": err, "code": rc}


@app.get("/api/packages", dependencies=[Depends(verify_auth)])
async def list_pkgs():
    rf = WORKSPACE_DIR / "requirements.txt"
    req = [l.strip() for l in rf.read_text("utf-8").splitlines() if l.strip() and not l.startswith("#")] if rf.exists() else []
    pb = shutil.which("pip3") or "/opt/my-replit/venv/bin/pip"
    rc, out, _ = await _run_cmd([pb, "list", "--format=json"], timeout=15.0)
    try:
        pp = json.loads(out) if rc == 0 else []
    except Exception:
        pp = []
    pj = WORKSPACE_DIR / "package.json"
    np = list(json.loads(pj.read_text("utf-8")).get("dependencies", {}).keys()) if pj.exists() else []
    return {"pip": pp[:80], "req": req, "npm": np, "has_npm": bool(shutil.which("npm"))}


@app.post("/api/packages/install", dependencies=[Depends(verify_auth)])
async def inst_pkg(req: PkgReq):
    n = req.name.strip()
    if n != "__req__" and not re.fullmatch(r"[A-Za-z0-9_.@/\-\[\]=<>~]+", n):
        raise HTTPException(400, "Bad name")
    if req.manager == "npm":
        if not shutil.which("npm"):
            return {"ok": False, "out": "Установите Node: apt install -y nodejs npm"}
        cmd = ["npm", "install"] + ([] if n == "__req__" else [n])
    else:
        pb = shutil.which("pip3")
        base = [pb, "install", "--break-system-packages"] if pb else ["/opt/my-replit/venv/bin/pip", "install"]
        cmd = base + (["-r", "requirements.txt"] if n == "__req__" else [n])
    rc, out, err = await _run_cmd(cmd, cwd=WORKSPACE_DIR, timeout=120.0)
    if rc == 0 and req.manager == "pip" and n != "__req__":
        rf = WORKSPACE_DIR / "requirements.txt"
        ls = [x.strip() for x in rf.read_text("utf-8").splitlines() if x.strip()] if rf.exists() else []
        if n not in ls:
            ls.append(n)
            rf.write_text("\n".join(ls) + "\n", "utf-8")
    return {"ok": rc == 0, "out": (out + "\n" + err).strip()[-2500:]}


@app.post("/api/packages/uninstall", dependencies=[Depends(verify_auth)])
async def uninst_pkg(req: PkgReq):
    n = req.name.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.@/\-]+", n):
        raise HTTPException(400, "Bad name")
    pb = shutil.which("pip3")
    cmd = (
        ["npm", "uninstall", n]
        if req.manager == "npm"
        else ([pb, "uninstall", "-y", "--break-system-packages", n] if pb else ["/opt/my-replit/venv/bin/pip", "uninstall", "-y", n])
    )
    rc, out, err = await _run_cmd(cmd, cwd=WORKSPACE_DIR, timeout=60.0)
    rf = WORKSPACE_DIR / "requirements.txt"
    if rc == 0 and req.manager == "pip" and rf.exists():
        ls = [x for x in rf.read_text("utf-8").splitlines() if x.strip().split("==")[0].lower() != n.lower()]
        rf.write_text("\n".join(ls) + ("\n" if ls else ""), "utf-8")
    return {"ok": rc == 0, "out": (out + "\n" + err).strip()[-1500:]}


def _search_sync(ws: Path, q: str) -> List[dict]:
    res = []
    for f in sorted(ws.rglob("*")):
        if any(x in SKIP_DIRS for x in f.parts) or not f.is_file() or f.stat().st_size > 300_000:
            continue
        try:
            ls = f.read_text("utf-8", "ignore").splitlines()
        except Exception:
            continue
        rel = str(f.relative_to(ws))
        for i, ln in enumerate(ls, 1):
            if q in ln.lower():
                res.append({"file": rel, "line": i, "text": ln.strip()[:120]})
                if len(res) >= 60:
                    return res
    return res


async def _search_rg(ws: Path, q: str, regex: bool = False) -> Optional[List[dict]]:
    rg = shutil.which("rg")
    if not rg:
        return None
    cmd = [rg, "--json", "--ignore-case", "--max-count", "10", "--max-filesize", "300K", "--glob", "!.git", "--glob", "!node_modules", "--glob", "!__pycache__", "--glob", "!venv", "--glob", "!.venv"]
    if not regex:
        cmd.append("--fixed-strings")
    cmd.extend(["--", q, "."])
    rc, out, _ = await _run_cmd(cmd, cwd=ws, timeout=10.0)
    if rc not in (0, 1):
        return None
    res = []
    for ln in out.splitlines():
        try:
            ev = json.loads(ln)
        except Exception:
            continue
        if ev.get("type") != "match":
            continue
        d = ev.get("data", {})
        fp = d.get("path", {}).get("text", "")
        if fp.startswith("./"):
            fp = fp[2:]
        txt = (d.get("lines", {}).get("text") or "").strip()[:120]
        res.append({"file": fp, "line": int(d.get("line_number", 1)), "text": txt})
        if len(res) >= 80:
            break
    return res


@app.get("/api/search", dependencies=[Depends(verify_auth)])
async def api_search(q: str = "", regex: bool = False):
    qs = q.strip()
    if not qs:
        return {"results": [], "engine": "none", "ms": 0}
    t0 = time.monotonic()
    res = await _search_rg(WORKSPACE_DIR, qs, regex=regex)
    engine = "rg"
    if res is None:
        engine = "py"
        res = await asyncio.to_thread(_search_sync, WORKSPACE_DIR, qs.lower())
    return {"results": res, "engine": engine, "ms": round((time.monotonic() - t0) * 1000, 1)}


@app.get("/api/git/log", dependencies=[Depends(verify_auth)])
async def api_git_log():
    _, out = await arun_git("log", "-n", "25", "--pretty=format:%h|%ad|%s", "--date=format:%d.%m %H:%M")
    commits = []
    for ln in out.splitlines():
        p = ln.split("|", 2)
        if len(p) == 3:
            commits.append({"hash": p[0], "date": p[1], "msg": p[2]})
    return {"commits": commits}


@app.get("/api/git/diff", dependencies=[Depends(verify_auth)])
async def api_git_diff(commit: str = ""):
    c = commit.strip()
    if c and not re.fullmatch(r"[0-9a-fA-F]{4,40}", c):
        raise HTTPException(400, "Invalid commit hash")
    args = ("show", "--stat", "--patch", c) if c else ("diff",)
    _, out = await arun_git(*args)
    return {"diff": (out or "Нет изменений")[:15000]}


@app.post("/api/rollback", dependencies=[Depends(verify_auth)])
async def rollback(req: RollbackRequest):
    c = req.commit.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{4,40}", c):
        raise HTTPException(400, "Invalid commit hash")
    (PROJECTS_DIR / f".hist_{WORKSPACE_DIR.name}.json").unlink(missing_ok=True)
    await arun_git("reset", "--hard", c)
    await arun_git("clean", "-fd")
    return {"status": "rolled_back", "files": await asyncio.to_thread(read_workspace_files)}


# ------------------------------------------------------------------ GitHub Sync
_GH_CFG = PROJECTS_DIR / ".gh_cfg.json"


def _gh_load() -> dict:
    try:
        return json.loads(_GH_CFG.read_text("utf-8")) if _GH_CFG.exists() else {}
    except Exception:
        return {}


def _gh_norm(repo: str) -> str:
    r = repo.strip().rstrip("/")
    if r.endswith(".git"):
        r = r[:-4]
    for prefix in ("https://github.com/", "http://github.com/", "git@github.com:"):
        if r.startswith(prefix):
            r = r[len(prefix):]
            break
    return r.strip("/")


def _gh_auth_args(tok: str) -> List[str]:
    if not tok:
        return []
    b64 = base64.b64encode(f"x-access-token:{tok}".encode("utf-8")).decode("ascii")
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {b64}"]


async def _gh_run(args: List[str], cwd: Path, tok: str = "", timeout: float = 45.0) -> tuple[int, str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    rc, out, err = await _run_cmd(args, cwd=cwd, env=env, timeout=timeout)
    res = (out + "\n" + err).strip()
    if tok:
        res = res.replace(tok, "***")
    return rc, res


def _ensure_gi(pdir: Path):
    gi = pdir / ".gitignore"
    add = [".env", ".sec_*.json", ".db_*.json", "__pycache__/", "*.pyc", "venv/", ".venv/", "node_modules/"]
    cur = gi.read_text("utf-8") if gi.exists() else ""
    ls = [x.strip() for x in cur.splitlines()]
    miss = [x for x in add if x not in ls]
    if miss:
        gi.write_text((cur.rstrip("\n") + "\n" if cur.strip() else "") + "\n".join(miss) + "\n", "utf-8")


@app.get("/api/github/config", dependencies=[Depends(verify_auth)])
async def gh_get():
    c = _gh_load()
    tok = c.get("token", "")
    rc, rem = await _gh_run(["git", "remote", "get-url", "origin"], WORKSPACE_DIR)
    rc2, br = await _gh_run(["git", "rev-parse", "--abbrev-ref", "HEAD"], WORKSPACE_DIR)
    return {
        "connected": bool(tok),
        "user": c.get("user", ""),
        "masked": (tok[:4] + "..." + tok[-4:]) if len(tok) > 8 else ("***" if tok else ""),
        "remote": rem if rc == 0 else "",
        "branch": br if rc2 == 0 else "main",
    }


@app.post("/api/github/config", dependencies=[Depends(verify_auth)])
async def gh_set(req: GhCfgReq):
    tok = req.token.strip()
    if not tok:
        _GH_CFG.unlink(missing_ok=True)
        return {"ok": True, "connected": False, "user": ""}
    usr = ""
    try:
        async with httpx.AsyncClient(timeout=10.0) as cl:
            r = await cl.get(
                "https://api.github.com/user",
                headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
            )
            if r.status_code == 200:
                usr = r.json().get("login", "")
            elif r.status_code == 401:
                raise HTTPException(400, "Неверный GitHub токен")
    except HTTPException:
        raise
    except Exception:
        pass
    _GH_CFG.write_text(json.dumps({"token": tok, "user": usr}, ensure_ascii=False), "utf-8")
    return {"ok": True, "connected": True, "user": usr}


@app.post("/api/github/clone", dependencies=[Depends(verify_auth)])
async def gh_clone(req: GhCloneReq):
    slug = _gh_norm(req.repo)
    if "/" not in slug:
        raise HTTPException(400, "Укажи owner/repo или ссылку GitHub")
    raw_n = req.name.strip() or slug.split("/")[-1]
    pname = "".join(c if c.isalnum() or c in "-_" else "-" for c in raw_n).strip("-") or "gh-proj"
    dst = PROJECTS_DIR / pname
    if dst.exists():
        raise HTTPException(400, f"Проект {pname} уже существует")
    tok = _gh_load().get("token", "")
    url = f"https://github.com/{slug}.git"
    rc, out = await _gh_run(["git", *_gh_auth_args(tok), "clone", url, str(dst)], PROJECTS_DIR, tok)
    if rc != 0:
        shutil.rmtree(dst, ignore_errors=True)
        raise HTTPException(400, out or "Ошибка клонирования")
    _ensure_gi(dst)
    _sw_proj(pname)
    return {"ok": True, "project": pname, "out": out}


@app.post("/api/github/sync", dependencies=[Depends(verify_auth)])
async def gh_sync(req: GhSyncReq):
    tok = _gh_load().get("token", "")
    if not tok:
        raise HTTPException(400, "Сначала сохрани GitHub Token")
    ws = WORKSPACE_DIR
    slug = _gh_norm(req.repo)
    if req.create_repo:
        rname = slug.split("/")[-1] if slug else ws.name
        async with httpx.AsyncClient(timeout=15.0) as cl:
            r = await cl.post(
                "https://api.github.com/user/repos",
                headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                json={"name": rname, "private": req.private},
            )
            if r.status_code in (200, 201):
                slug = r.json().get("full_name", slug)
            elif r.status_code != 422:
                raise HTTPException(400, f"GitHub API: {r.text[:200]}")
    if slug:
        rc, _ = await _gh_run(["git", "remote", "get-url", "origin"], ws)
        await _gh_run(["git", "remote", "set-url" if rc == 0 else "add", "origin", f"https://github.com/{slug}.git"], ws)
    rc, rem = await _gh_run(["git", "remote", "get-url", "origin"], ws)
    if rc != 0 or not rem:
        raise HTTPException(400, "Укажи репозиторий (owner/repo)")
    slug = _gh_norm(rem)
    clean_u = f"https://github.com/{slug}.git"
    await _gh_run(["git", "remote", "set-url", "origin", clean_u], ws)
    _ensure_gi(ws)
    await _gh_run(["git", "config", "user.email", "bot@my-replit.local"], ws)
    await _gh_run(["git", "config", "user.name", "My Replit"], ws)
    await _gh_run(["git", "add", "-A"], ws)
    await _gh_run(["git", "commit", "-m", req.msg.strip() or "Update"], ws)
    _, br = await _gh_run(["git", "rev-parse", "--abbrev-ref", "HEAD"], ws)
    br = br.strip() or "main"
    if br == "HEAD":
        br = "main"
        await _gh_run(["git", "branch", "-M", "main"], ws)
    auth_args = _gh_auth_args(tok)
    if req.action == "pull":
        rc, out = await _gh_run(["git", *auth_args, "pull", "--rebase", "origin", br], ws, tok)
    else:
        rc, out = await _gh_run(["git", *auth_args, "push", "-u", "origin", br], ws, tok)
    if rc != 0:
        raise HTTPException(400, out or "Ошибка Git")
    return {"ok": True, "out": out or "Успешно синхронизировано"}


# ------------------------------------------------------------------ Sandbox
def _sb_dir_for(ws: Path) -> Path:
    d = SANDBOX_ROOT / ws.name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sync_copy(src: Path, dst: Path) -> int:
    c = 0
    for r, ds, fs in os.walk(src):
        ds[:] = [x for x in ds if x not in SKIP_DIRS]
        rel = os.path.relpath(r, src)
        td = dst if rel == "." else dst / rel
        td.mkdir(parents=True, exist_ok=True)
        for fn in fs:
            sf, df = Path(r) / fn, td / fn
            if not df.exists() or sf.stat().st_mtime > df.stat().st_mtime + 0.01 or sf.stat().st_size != df.stat().st_size:
                shutil.copy2(sf, df)
                c += 1
    return c


@app.get("/api/sandbox/info", dependencies=[Depends(verify_auth)])
async def _sb_info():
    ws = WORKSPACE_DIR
    sb = _sb_dir_for(ws)
    fs = [f for f in sb.rglob("*") if f.is_file() and not any(x in SKIP_DIRS for x in f.parts)]
    if not fs:
        await asyncio.to_thread(_sync_copy, ws, sb)
        fs = [f for f in sb.rglob("*") if f.is_file() and not any(x in SKIP_DIRS for x in f.parts)]
    ch = sum(
        1
        for f in fs
        if not (ws / f.relative_to(sb)).exists() or (ws / f.relative_to(sb)).read_bytes() != f.read_bytes()
    )
    return {"project": ws.name, "files": len(fs), "changed": ch}


@app.get("/api/sandbox/diff", dependencies=[Depends(verify_auth)])
async def _sb_diff():
    ws = WORKSPACE_DIR
    sb = _sb_dir_for(ws)
    if not any(sb.iterdir()):
        await asyncio.to_thread(_sync_copy, ws, sb)
    out = []
    ch = 0
    for f in sorted(sb.rglob("*")):
        if not f.is_file() or any(x in SKIP_DIRS for x in f.parts):
            continue
        rel = f.relative_to(sb)
        wf = ws / rel
        if not wf.exists():
            ch += 1
            out.append(f"=== + Новый: {rel} ===")
            try:
                out.extend(["+ " + l for l in f.read_text("utf-8").splitlines()[:80]])
            except Exception:
                out.append("+ [бинарный]")
        elif wf.read_bytes() != f.read_bytes():
            ch += 1
            out.append(f"=== Изменён: {rel} ===")
            try:
                out.extend(list(difflib.unified_diff(wf.read_text("utf-8").splitlines(), f.read_text("utf-8").splitlines(), lineterm=""))[2:120])
            except Exception:
                out.append("~ [бинарный]")
    return {"changed": ch, "diff": "\n".join(out)[:16000]}


@app.post("/api/sandbox/sync", dependencies=[Depends(verify_auth)])
async def _sb_sync():
    ws = WORKSPACE_DIR
    sb = _sb_dir_for(ws)
    shutil.rmtree(sb, ignore_errors=True)
    sb.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "files": await asyncio.to_thread(_sync_copy, ws, sb)}


@app.post("/api/sandbox/run", dependencies=[Depends(verify_auth)])
async def _sb_run(req: ExecRequest):
    ws = WORKSPACE_DIR
    sb = _sb_dir_for(ws)
    if not any(sb.iterdir()):
        await asyncio.to_thread(_sync_copy, ws, sb)
    cmd = req.cmd.strip()
    if not cmd:
        return {"code": 1, "out": "Пустая команда"}
    rc, out, err = await _run_cmd(cmd, cwd=sb, env=_env_for(ws.name), timeout=15.0, shell=True)
    return {"code": rc, "out": (out + ("\n" + err if err else "")).strip()[:8000]}


@app.post("/api/sandbox/apply", dependencies=[Depends(verify_auth)])
async def _sb_apply():
    ws = WORKSPACE_DIR
    sb = _sb_dir_for(ws)
    ap = 0
    for f in sb.rglob("*"):
        if f.is_file() and not any(x in SKIP_DIRS for x in f.parts):
            wf = ws / f.relative_to(sb)
            if not wf.exists() or wf.read_bytes() != f.read_bytes():
                wf.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, wf)
                ap += 1
    return {"ok": True, "applied": ap}


# ------------------------------------------------------------------ AI Agent (Async Jobs + OpenCode)
_s21_rid: contextvars.ContextVar[str] = contextvars.ContextVar("_s21_rid", default="")
_S21_PROG: Dict[str, dict] = {}
_S21_PROCS: Dict[str, asyncio.subprocess.Process] = {}


def _cleanup_jobs():
    if len(_S21_PROG) > 40:
        for k in list(_S21_PROG.keys())[:-25]:
            _S21_PROG.pop(k, None)
    try:
        files = sorted(JOBS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)
        for old_f in files[30:]:
            old_f.unlink(missing_ok=True)
    except Exception:
        pass


def _s21_init(rid: str, tg: str = "", md: str = ""):
    _cleanup_jobs()
    lbl = "🧪 Sandbox" if tg == "sandbox" else ("💬 Вопрос" if md == "ask" else "📁 Проект")
    _S21_PROG[rid] = {
        "status": "running",
        "t0": time.monotonic(),
        "step": f"🚀 Запуск ({lbl})",
        "steps": [{"t": 0.0, "msg": f"Запуск ({lbl})"}],
        "result": None,
        "error": "",
    }
    _s21_save(rid)


def _s21_step(msg: str):
    rid = _s21_rid.get()
    st = _S21_PROG.get(rid)
    if not st:
        return
    dt = round(time.monotonic() - st["t0"], 1)
    st["step"] = msg
    if st["steps"] and "💭" in msg and "💭" in st["steps"][-1]["msg"]:
        st["steps"][-1] = {"t": dt, "msg": msg}
    else:
        st["steps"].append({"t": dt, "msg": msg})
    _s21_save(rid)


def _s21_save(rid: str):
    st = _S21_PROG.get(rid)
    if not st:
        return
    try:
        payload = {
            "id": rid,
            "status": st["status"],
            "step": st["step"],
            "steps": st["steps"][-60:],
            "elapsed": round(time.monotonic() - st["t0"], 1),
            "result": st.get("result"),
            "error": st.get("error", ""),
        }
        (JOBS_DIR / f"{rid}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _s21_done() -> list:
    st = _S21_PROG.get(_s21_rid.get())
    return st["steps"] if st else []


def _s21_elapsed() -> float:
    st = _S21_PROG.get(_s21_rid.get())
    return round(time.monotonic() - st["t0"], 1) if st else 0.0


async def _run_agent_core(
    user_prompt: str,
    ws: Path,
    proj_name: str,
    model_override: str = "",
    mode: str = "code",
) -> dict:
    checkpoint = ""
    if mode != "ask":
        await arun_git("add", "-A", cwd=ws)
        await arun_git("commit", "--allow-empty", "-m", f"Before: {user_prompt[:40]}", cwd=ws)
        _, checkpoint = await arun_git("rev-parse", "--short", "HEAD", cwd=ws)
        _s21_step(f"📸 Git-чекпоинт #{checkpoint}")

    current_files = await asyncio.to_thread(read_workspace_files, ws)
    _s21_step(f"📖 Изучаю проект: {len(current_files)} файл(ов)")

    hf = PROJECTS_DIR / f".hist_{proj_name}.json"
    try:
        hl = json.loads(hf.read_text(encoding="utf-8")) if hf.exists() else []
    except Exception:
        hl = []

    hb = (
        "История последних сообщений:\n"
        + "\n".join(f"{m['role']}: {m['text']}" for m in hl[-6:])
        + "\n\n"
        if hl
        else ""
    )
    sk = list(_load_secrets(proj_name))
    if sk:
        hb += f"Secrets(os.getenv):{','.join(sk)}\n\n"
    hb += "Встроенная БД: from replit_db import db (dict-хранилище проекта)\n\n"

    ask_rule = (
        "РЕЖИМ ВОПРОСА: ответь на вопрос пользователя, поле files оставь пустым {}, command оставь пустым \"\".\n"
        if mode == "ask"
        else "Включай в поле files только те файлы, которые нужно создать или изменить.\n"
    )

    system_prompt = (
        "Ты ИИ-агент для разработки внутри мобильной IDE. Отвечай на русском языке.\n"
        "Верни строго JSON без markdown-обертки формата:\n"
        '{"reply": "краткое объяснение что сделано", '
        '"files": {"имя_файла": "полное новое содержимое файла"}, '
        '"command": "опциональная bash-команда или пустая строка"}\n'
        f"{ask_rule}\n"
        f"{hb}Текущие файлы проекта:\n{json.dumps(current_files, ensure_ascii=False)}\n\n"
        f"Запрос пользователя: {user_prompt}"
    )

    os.makedirs("/tmp/oc-empty", exist_ok=True)
    env = os.environ.copy()
    env["HOME"] = "/root"
    if OPENCODE_API_KEY:
        env["OPENCODE_API_KEY"] = OPENCODE_API_KEY
    env["PATH"] = "/root/.opencode/bin:/root/.local/bin:/root/bin:/usr/local/bin:" + env.get("PATH", "")
    oc_bin = shutil.which("opencode", path=env["PATH"]) or "/root/.opencode/bin/opencode"

    um = (model_override or os.environ.get("LLM_MODEL", "")).strip()
    if um == "auto":
        um = ""
    models = ([um if "/" in um else f"opencode/{um}"] if um else []) + [
        "opencode/deepseek-v4.1-flash-free",
        "opencode/hy4-flash-free",
        "opencode/seaglass-alpha-free",
        "opencode/big-pickle",
    ]

    raw_text = ""
    used_model = ""
    errs = []
    rid = _s21_rid.get()

    for mdl in models:
        sm = mdl.split("/")[-1]
        _s21_step(f"🧠 Запрос к модели {sm}...")
        try:
            proc = await asyncio.create_subprocess_exec(
                oc_bin, "run", "--model", mdl, "--format", "json", system_prompt,
                cwd="/tmp/oc-empty",
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            if rid:
                _S21_PROCS[rid] = proc
            chunks = []
            m_err = ""
            th_n = 0
            s_rep = False
            s_fl = set()
            s_cmd = False
            dl = time.monotonic() + 75.0
            while True:
                rem = dl - time.monotonic()
                if rem <= 0:
                    proc.kill()
                    raise asyncio.TimeoutError()
                lb = await asyncio.wait_for(proc.stdout.readline(), timeout=rem)
                if not lb:
                    break
                ln = lb.decode("utf-8", errors="replace").strip()
                if not ln.startswith("{"):
                    continue
                try:
                    ev = json.loads(ln)
                except Exception:
                    continue
                et = ev.get("type", "")
                if et in ("reasoning", "thinking"):
                    pt = ev.get("part", {})
                    th_n += len(pt.get("text", "") if isinstance(pt, dict) else str(ev.get("text", "")))
                    _s21_step(f"💭 Продумываю решение ({th_n} симв.)...")
                elif et == "tool_use":
                    _s21_step(f"🔧 Действие ИИ: {ev.get('tool', 'step')}")
                elif et == "text":
                    chunks.append(ev.get("part", {}).get("text", ""))
                    cs = "".join(chunks)
                    if not s_rep and "reply" in cs:
                        s_rep = True
                        _s21_step("📝 Формулирую план и описание...")
                    if '"files"' in cs:
                        for fn in re.findall(r'([a-zA-Z0-9_./-]+\.[a-zA-Z0-9]{1,6})"\s*:', cs.split('"files"', 1)[1]):
                            if fn not in s_fl:
                                s_fl.add(fn)
                                _s21_step(f"{'✏️ Редактирую' if fn in current_files else '🆕 Создаю'} {fn}...")
                    if not s_cmd and '"command"' in cs:
                        s_cmd = True
                        _s21_step("⚡ Готовлю команду запуска...")
                elif et == "error":
                    m_err = str(ev.get("error", ""))[:140]
            await asyncio.wait_for(proc.wait(), timeout=5.0)
            raw_text = "".join(chunks).strip()
            if raw_text:
                used_model = sm
                _s21_step(f"📦 Ответ получен от {sm}")
                break
            err_tail = (await proc.stderr.read()).decode("utf-8", errors="replace")[:100]
            errs.append(f"{mdl}: {m_err or err_tail}")
        except Exception as ex:
            errs.append(f"{mdl}: {type(ex).__name__}")
        finally:
            if rid:
                _S21_PROCS.pop(rid, None)

    if not raw_text:
        _s21_step("⚠️ Модель не вернула ответ")
        data = {"reply": "⚠️ OpenCode занят: " + " | ".join(errs), "files": {}, "command": ""}
    else:
        raw_text = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.S).strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        if "{" in raw_text and "}" in raw_text:
            raw_text = raw_text[raw_text.index("{"):raw_text.rindex("}") + 1]
        try:
            data = json.loads(raw_text)
        except Exception:
            data = {"reply": raw_text, "files": {}, "command": ""}

    hl.extend([
        {"role": "Пользователь", "text": user_prompt[:600]},
        {"role": "Агент", "text": str(data.get("reply", ""))[:600]},
    ])
    hf.write_text(json.dumps(hl[-8:], ensure_ascii=False), encoding="utf-8")

    changed_files = []
    diff_chunks = []
    diff_add = 0
    diff_del = 0
    cmd_output = ""
    cmd = ""

    if mode != "ask":
        for rel_path, content in (data.get("files") or {}).items():
            target = safe_path(rel_path, ws)
            old_text = target.read_text("utf-8", errors="replace") if target.exists() else None
            old_lines = old_text.splitlines() if old_text is not None else []
            old_l = len(old_lines) if old_text is not None else None
            target.parent.mkdir(parents=True, exist_ok=True)
            ns = str(content)
            target.write_text(ns, encoding="utf-8")
            new_lines = ns.splitlines()
            nl = len(new_lines)
            changed_files.append(rel_path)
            if old_text is None:
                diff_add += nl
                diff_chunks.append(f"=== + Новый: {rel_path} ===")
                diff_chunks.extend(["+ " + l for l in new_lines[:100]])
                if nl > 100:
                    diff_chunks.append(f"... (+ ещё {nl - 100} строк)")
            else:
                ud = list(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{rel_path}", tofile=f"b/{rel_path}", lineterm="", n=2))
                if ud:
                    diff_chunks.append(f"=== Изменён: {rel_path} ===")
                    for uln in ud[2:]:
                        if uln.startswith("+") and not uln.startswith("+++"):
                            diff_add += 1
                        elif uln.startswith("-") and not uln.startswith("---"):
                            diff_del += 1
                    diff_chunks.extend(ud[2:140])
                    if len(ud) > 140:
                        diff_chunks.append(f"... (ещё {len(ud) - 140} строк diff)")
            if old_l is None:
                _s21_step(f"🆕 Записан {rel_path} ({nl} строк)")
            else:
                dl = nl - old_l
                _s21_step(f"✍️ Записан {rel_path} ({nl} строк, {'+' + str(dl) if dl >= 0 else dl})")
            if rel_path.endswith(".py"):
                rc_c, out_c, err_c = await _run_cmd(["python3", "-m", "py_compile", str(target)], timeout=8.0)
                _s21_step(
                    f"✅ Синтаксис {rel_path} — ОК"
                    if rc_c == 0
                    else f"⚠️ Ошибка {rel_path}: {(err_c or out_c).strip()[:70]}"
                )

        cmd = (data.get("command") or "").strip()
        if cmd:
            _s21_step(f"⚙️ Выполняю: {cmd[:50]}")
            rc_e, out_e, err_e = await _run_cmd(cmd, cwd=ws, env=_env_for(proj_name), timeout=20.0, shell=True)
            cmd_output = (out_e + err_e).strip()
            _s21_step(f"📤 Команда завершена (код {rc_e})")

    _s21_step("🏁 Разработка завершена")
    if used_model and isinstance(data.get("reply"), str):
        data["reply"] += f"\n\n[{used_model}]"

    return {
        "reply": data.get("reply", "Готово!"),
        "changed_files": changed_files,
        "diff": "\n".join(diff_chunks)[:14000],
        "diff_stat": {"add": diff_add, "del": diff_del},
        "checkpoint": checkpoint,
        "command": cmd,
        "command_output": cmd_output,
        "cmd_output": cmd_output,
        "steps": _s21_done(),
        "elapsed": _s21_elapsed(),
        "files": await asyncio.to_thread(read_workspace_files, ws),
    }


@app.post("/api/agent", dependencies=[Depends(verify_auth)])
async def run_agent(req: AgentRequest):
    ws = WORKSPACE_DIR
    return await _run_agent_core(req.prompt, ws, ws.name)


@app.post("/api/agent/auto", dependencies=[Depends(verify_auth)])
async def run_agent_auto(req: AutoAgentReq):
    ws = WORKSPACE_DIR
    st = max(1, min(req.max_steps, 4))
    cp = ""
    af = []
    rp = []
    lo = ""
    pr = req.prompt
    for i in range(1, st + 1):
        res = await _run_agent_core(pr, ws, ws.name)
        if not cp:
            cp = res.get("checkpoint", "")
        cf = res.get("changed_files") or []
        for f in cf:
            if f not in af:
                af.append(f)
        out = (res.get("cmd_output") or "").strip()
        rp.append(f"Шаг {i}: {res.get('reply', '')}")
        er = []
        for f in cf:
            if f.endswith(".py") and (ws / f).is_file():
                rc_c, out_c, err_c = await _run_cmd(["python3", "-m", "py_compile", f], cwd=ws, timeout=10.0)
                if rc_c != 0:
                    er.append((err_c or out_c).strip())
        if out and re.search(r"(Traceback|SyntaxError|ModuleNotFoundError|ImportError|NameError|TypeError|Error:|FAILED)", out):
            er.append(out[-1200:])
        lo = "\n".join(er) if er else out
        if not er or i == st:
            if not er and i > 1:
                rp.append("✅ Автопроверка пройдена")
            break
        pr = f"Автопроверка на шаге {i} нашла ошибку:\n{lo[:1400]}\nИсправь код."
    return {"reply": "\n\n".join(rp), "changed_files": af, "checkpoint": cp, "cmd_output": lo}


async def _s21_bg(jid: str, pr: str, md: str, tg: str, ml: str, orig_ws: Path):
    _s21_rid.set(jid)
    target_ws = orig_ws
    if tg == "sandbox" and md != "ask":
        sb = _sb_dir_for(orig_ws)
        if not any(sb.iterdir()):
            await asyncio.to_thread(_sync_copy, orig_ws, sb)
        target_ws = sb
    try:
        res = await _run_agent_core(pr, target_ws, orig_ws.name, model_override=ml, mode=md)
        if _S21_PROG.get(jid, {}).get("status") == "running":
            _S21_PROG[jid]["status"] = "done"
            _S21_PROG[jid]["result"] = res
            _s21_save(jid)
    except Exception as e:
        if jid in _S21_PROG and _S21_PROG[jid].get("status") == "running":
            _S21_PROG[jid]["status"] = "error"
            _S21_PROG[jid]["error"] = str(e)
            _s21_save(jid)


@app.post("/api/agent/start", dependencies=[Depends(verify_auth)])
async def _s21_start(request: Request):
    b = await request.json()
    pr = str(b.get("prompt", "")).strip()
    if not pr:
        raise HTTPException(400, "Empty prompt")
    md = str(b.get("mode") or request.headers.get("x-agent-mode", "code")).lower()
    tg = str(b.get("target") or request.headers.get("x-agent-target", "project")).lower()
    ml = str(b.get("model") or request.headers.get("x-agent-model", "auto")).strip()
    jid = "j" + str(int(time.time() * 1000))
    _s21_init(jid, tg, md)
    asyncio.create_task(_s21_bg(jid, pr, md, tg, ml, WORKSPACE_DIR))
    return {"job_id": jid}


@app.get("/api/agent/job", dependencies=[Depends(verify_auth)])
async def _s21_job(id: str = ""):
    if not JOB_RE.fullmatch(id):
        raise HTTPException(400, "Invalid job id")
    st = _S21_PROG.get(id)
    if st:
        return {
            "status": st["status"],
            "step": st["step"],
            "steps": st["steps"][-40:],
            "elapsed": round(time.monotonic() - st["t0"], 1),
            "result": st.get("result"),
            "error": st.get("error", ""),
        }
    fp = JOBS_DIR / f"{id}.json"
    if fp.is_file():
        try:
            return json.loads(fp.read_text("utf-8"))
        except Exception:
            pass
    return {"status": "error", "error": "Задача не найдена"}


@app.get("/api/agent/jobs", dependencies=[Depends(verify_auth)])
async def _s21_jobs():
    items = []
    for f in sorted(JOBS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:8]:
        try:
            j = json.loads(f.read_text("utf-8"))
            items.append({
                "id": j.get("id"),
                "status": j.get("status"),
                "step": j.get("step"),
                "elapsed": j.get("elapsed", 0),
                "steps": j.get("steps", [])[-20:],
                "result": j.get("result"),
            })
        except Exception:
            pass
    return {"jobs": items}


@app.post("/api/agent/cancel", dependencies=[Depends(verify_auth)])
async def _s21_cancel(id: str = ""):
    if id and not JOB_RE.fullmatch(id):
        raise HTTPException(400, "Invalid job id")
    pr = _S21_PROCS.pop(id, None)
    if pr and pr.returncode is None:
        try:
            pr.kill()
        except Exception:
            pass
    if id in _S21_PROG:
        _S21_PROG[id]["status"] = "cancelled"
        _s21_save(id)
    return {"ok": True}


# ------------------------------------------------------------------ WebSocket PTY Terminal
def _reap_pid(pid: int):
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(10):
            wpid, _ = os.waitpid(pid, os.WNOHANG)
            if wpid != 0:
                return
            time.sleep(0.05)
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    except OSError:
        pass


@app.websocket("/ws/terminal")
async def ws_terminal(websocket: WebSocket, token: str = ""):
    if token != APP_TOKEN:
        await websocket.close(code=1008)
        return
    await websocket.accept()

    ws_cwd = WORKSPACE_DIR
    proc_env = _env_for(ws_cwd.name)
    master_fd, slave_fd = pty.openpty()
    pid = os.fork()
    if pid == 0:
        os.setsid()
        os.dup2(slave_fd, 0)
        os.dup2(slave_fd, 1)
        os.dup2(slave_fd, 2)
        os.close(master_fd)
        os.close(slave_fd)
        os.chdir(ws_cwd)
        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env.update(proc_env)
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
                        ws_sz = struct.pack("HHHH", int(p["rows"]), int(p["cols"]), 0, 0)
                        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, ws_sz)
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
        await asyncio.to_thread(_reap_pid, pid)
