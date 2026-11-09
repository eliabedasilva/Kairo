"""Local FastAPI shell for the Kairo web app."""

import json
import time
import webbrowser
from pathlib import Path
from threading import Thread
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
HOST = "127.0.0.1"
PORT = 8000

app = FastAPI(title="Kairo")


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Report that the local API is ready."""
    return {"status": "ok"}


if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")


def _open_browser_when_ready(url: str, timeout: float = 15.0) -> None:
    """Open the app once this Kairo server responds to its health check."""
    health_url = f"{url}/api/health"
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        try:
            with urlopen(health_url, timeout=0.5) as response:
                payload = json.load(response)
            if payload.get("status") == "ok":
                webbrowser.open(url)
                return
        except (OSError, URLError, ValueError):
            time.sleep(0.1)


def main() -> None:
    """Load local configuration and run the web app."""
    index_file = FRONTEND_DIST / "index.html"
    if not index_file.is_file():
        raise SystemExit(
            "The front-end build is missing. Run `npm ci --prefix frontend` and "
            "`npm run build --prefix frontend` before `kairo-web`."
        )

    load_dotenv(PROJECT_ROOT / ".env")
    url = f"http://{HOST}:{PORT}"
    Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
