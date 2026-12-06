#!/usr/bin/env python3
"""Universal launcher for the Autarch MVP — works on Windows, macOS, Linux.

    python run.py            -> http://127.0.0.1:8000

Handles: dependencies check, src path, first-boot auto-seed (the app also
self-seeds), and prints the URL to open in your browser.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def ensure_deps() -> None:
    missing = []
    for mod in ("fastapi", "uvicorn", "httpx", "pydantic"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print(f"[autarch] Installing missing dependencies: {', '.join(missing)}")
        subprocess.check_call([sys.executable, "-m", "pip", "install",
                               "-r", str(ROOT / "requirements.txt")])


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    ensure_deps()
    import uvicorn  # noqa: E402
    print("[autarch] Server starting — open http://127.0.0.1:8000 in your browser")
    print("           (demo login: u_acme / acme123 — stop with Ctrl+C)")
    uvicorn.run("autarch.api.app:app", host="127.0.0.1", port=8000,
                log_level="info")
