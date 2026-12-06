"""Run the Autarch MVP server.

    python -m autarch.main          # http://127.0.0.1:8000

Works from any cwd: adds src/ to sys.path and starts uvicorn. The app
self-seeds the SQLite database on first boot, so no extra steps are needed.
"""
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parent.parent.parent  # -> autarch/
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    import uvicorn
    host = os.environ.get("AUTARCH_HOST", "127.0.0.1")
    port = int(os.environ.get("AUTARCH_PORT", "8000"))
    print(f"[autarch] starting on http://{host}:{port} "
          f"(db: {os.environ.get('AUTARCH_DB', ROOT / 'data' / 'autarch.db'})")
    uvicorn.run("autarch.api.app:app", host=host, port=port,
                log_level="info")
