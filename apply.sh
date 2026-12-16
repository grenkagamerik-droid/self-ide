#!/bin/bash
set -e
B=/opt/my-replit
S=$B/projects/self-ide
BK=$B/backups/self_last
mkdir -p $BK/cm
python3 $S/pwa_patch.py
python3 -m py_compile $S/server.py
cp $B/server.py $B/index.html $B/sw.js $B/manifest.json $BK/ 2>/dev/null || true
cp $B/cm/*.js $BK/cm/ 2>/dev/null || true
cp $S/server.py $S/index.html $S/sw.js $S/manifest.json $B/
cp $S/cm/*.js $B/cm/ 2>/dev/null || true
nohup bash -c "sleep 2; systemctl restart my-replit; sleep 3; curl -sf http://127.0.0.1:8000/health >/dev/null || (cp $BK/server.py $BK/index.html $BK/sw.js $BK/manifest.json $B/; cp $BK/cm/*.js $B/cm/ 2>/dev/null; systemctl restart my-replit)" >/dev/null 2>&1 &
echo "OK: применено, перезапуск через 2 сек"
