#!/usr/bin/env bash
# Autarch MVP launcher (Linux/macOS). For Windows use run.bat or: python run.py
set -e
cd "$(dirname "$0")"
python3 -c "import fastapi, uvicorn, httpx" 2>/dev/null || {
  echo "[autarch] Installing dependencies..."
  python3 -m pip install -r requirements.txt
}
echo "[autarch] Server starting — open http://127.0.0.1:8000 in your browser"
echo "           demo login: u_acme / acme123 — stop with Ctrl+C"
exec python3 run.py
