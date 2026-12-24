"""Single-step launcher for Structure AI backend (port 8000) and frontend (port 5500)."""

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"


def main():
    backend_cmd = [
        sys.executable, "-m", "uvicorn", "app:app",
        "--host", "127.0.0.1", "--port", "8000", "--reload",
    ]
    frontend_cmd = [sys.executable, str(ROOT / "serve_frontend.py"), "5500"]

    print("Starting Structure AI v2.0...")
    print("  Backend : http://127.0.0.1:8000")
    print("  Frontend: http://127.0.0.1:5500")

    p_back = subprocess.Popen(backend_cmd, cwd=str(BACKEND_DIR))
    p_front = subprocess.Popen(frontend_cmd, cwd=str(ROOT))

    try:
        while True:
            if p_back.poll() is not None or p_front.poll() is not None:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nShutting down Structure AI...")
    finally:
        for proc in (p_back, p_front):
            if proc.poll() is None:
                proc.terminate()
        for proc in (p_back, p_front):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
