@echo off
REM Autarch MVP launcher for Windows
REM Start: double-click run.bat (or run it from cmd) -> open http://127.0.0.1:8000

cd /d "%~dp0"
where python >nul 2>nul || (echo [autarch] python not found in PATH & exit /b 1)

python -c "import fastapi, uvicorn, httpx" 2>nul || (
  echo [autarch] Installing dependencies...
  python -m pip install -r requirements.txt
)

echo [autarch] Server starting - open http://127.0.0.1:8000 in your browser
echo            demo login: u_acme / acme123 - stop with Ctrl+C
python run.py
