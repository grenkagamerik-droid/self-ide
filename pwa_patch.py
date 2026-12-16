#!/usr/bin/env python3
"""Idempotent PWA patch for the Self-IDE FastAPI server.

Keeps the original routes intact, but:
  * defines the Run-tab state (_bgc/_bgl) that /api/run/* expects;
  * serves /manifest.json from the real manifest file;
  * adds /icon512.png if the route is missing;
  * serves /sw.js from the real service-worker file (no more self-unregistering stub);
  * sends Service-Worker-Allowed: / so the worker can control the whole app.
"""
from pathlib import Path
import re
import sys

SERVER = Path(__file__).with_name("server.py")


def main() -> int:
    src = SERVER.read_text(encoding="utf-8")
    original = src

    # 0a. /api/run/start and /api/run/status read the module-level _bgc / _bgl,
    #     which were never defined -> NameError and a dead "Run" tab.
    #     The patch is inserted at the very top, before `from pathlib import Path`,
    #     so pathlib is imported through __import__ on purpose.
    if 'globals().setdefault("_bgc", "")' not in src:
        src = (
            'globals().setdefault("_bgc", "")\n'
            'globals().setdefault("_bgl", __import__("pathlib").Path("/tmp/mr_run.log"))\n'
        ) + src

    # 0b. _bgp is referenced by _sw_proj before it is assigned on some versions.
    if 'globals().setdefault("_bgp", None)' not in src:
        src = 'globals().setdefault("_bgp", None)\n' + src

    # 1. /icon512.png route (keep an existing one untouched).
    if '@app.get("/icon512.png")' not in src:
        icon_route = (
            '@app.get("/icon512.png")\n'
            'async def pwa_ico512():\n'
            ' _f=Path("/opt/my-replit/cm/icon512.png")\n'
            ' return FileResponse(_f if _f.is_file() else "/opt/my-replit/cm/icon.png",media_type="image/png")\n'
        )
        src = src.replace('@app.get("/manifest.json")', icon_route + '@app.get("/manifest.json")', 1)

    # 2. Serve the real manifest file, with a safe inline fallback.
    manifest_route = (
        '@app.get("/manifest.json")\n'
        'async def pwa_man():\n'
        ' _mf=Path("/opt/my-replit/manifest.json")\n'
        ' if _mf.is_file():\n'
        '  return FileResponse(_mf,media_type="application/manifest+json",headers={"Cache-Control":"no-store"})\n'
        ' return Response(json.dumps({"name":"My Replit — мобильная IDE","short_name":"My Replit","id":"/","scope":"/","start_url":"/","display":"standalone","orientation":"portrait","background_color":"#0b1120","theme_color":"#0b1120","lang":"ru","icons":[{"src":"/icon.png","sizes":"192x192","type":"image/png","purpose":"any"},{"src":"/icon512.png","sizes":"512x512","type":"image/png","purpose":"any"}]}),media_type="application/manifest+json",headers={"Cache-Control":"no-store"})\n'
    )
    src, n = re.subn(
        r'@app\.get\("/manifest\.json"\)\s*\nasync def pwa_man\(\):\s*\n(?:[ \t]+.*\n)+',
        manifest_route,
        src,
        count=1,
    )
    if n == 0 and 'pwa_man' not in src:
        src = src.replace('@app.get("/icon.png")', manifest_route + '@app.get("/icon.png")', 1)

    # 3. First /sw.js route should also serve the real worker, not a no-op.
    sw_route = (
        '@app.get("/sw.js")\n'
        'async def pwa_sw():\n'
        ' _sf=Path("/opt/my-replit/sw.js")\n'
        ' _js=_sf.read_text("utf-8") if _sf.is_file() else "self.addEventListener(\'fetch\',()=>{});"\n'
        ' return Response(_js,media_type="application/javascript",headers={"Cache-Control":"no-store","Service-Worker-Allowed":"/"})\n'
    )
    src, n = re.subn(
        r'@app\.get\("/sw\.js"\)\s*\nasync def pwa_sw\(\):return Response\(.*?\)\n',
        sw_route,
        src,
        count=1,
    )
    if n == 0 and 'async def pwa_sw' not in src:
        src = src.replace('@app.get("/icon.png")', '@app.get("/icon.png")\n' + sw_route, 1)

    # 4. The no-cache middleware used to return a worker that unregistered itself.
    #    Serve the real worker with the scope header instead.
    sw_middleware = (
        ' if p=="/sw.js":\n'
        '  _sf=Path("/opt/my-replit/sw.js")\n'
        '  _js=_sf.read_text("utf-8") if _sf.is_file() else "self.addEventListener(\'fetch\',()=>{});"\n'
        '  return _R(content=_js,media_type="application/javascript",headers={"Cache-Control":"no-store","Service-Worker-Allowed":"/"})\n'
    )
    src, n = re.subn(
        r' if p=="/sw\.js":\s*\n\s*js=.*?\n\s*return _R\(content=js,media_type="application/javascript",headers=\{"Cache-Control":"no-store"\}\)\n',
        sw_middleware,
        src,
        count=1,
        flags=re.S,
    )

    # 5. Do not cache the manifest / worker in intermediaries.
    if 'p in("/", "/index.html", "/manifest.json", "/sw.js")' not in src and 'p in("/","/index.html","/manifest.json","/sw.js")' not in src:
        src = src.replace(
            'if p in("/","/index.html") or p.startswith("/cm/"):',
            'if p in("/","/index.html","/manifest.json","/sw.js") or p.startswith("/cm/"):',
            1,
        )

    if src == original:
        print("PWA patch: already up to date")
        return 0

    SERVER.write_text(src, encoding="utf-8")
    print(f"PWA patch applied: {len(original)} -> {len(src)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
