"""Local FastAPI shell for the Kairo web app."""

import json
import threading
import time
import webbrowser
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Thread
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from kairo.agents.chat_store import ChatStore
from kairo.api.errors import install_error_handlers
from kairo.api.routes import (
    chat_router,
    health_router,
    render_router,
    run_router,
    settings_router,
)
from kairo.api.routes.chat import run_chat_turn, run_chat_turn_stream
from kairo.config.checks import run_connection_checks
from kairo.config.settings import DEFAULT_SETTINGS_PATH
from kairo.run.paths import RunPaths
from kairo.run.workspace import RunWorkspace

PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
HOST = "127.0.0.1"
PORT = 8000

TurnRunner = Callable[[str, RunPaths, ChatStore], dict]
StreamTurnRunner = Callable[[str, RunPaths, ChatStore], Iterable[dict]]
ConnectionRunner = Callable[[object], dict]


def create_app(
    *,
    paths: RunPaths | None = None,
    workspace: RunWorkspace | None = None,
    chat_store: ChatStore | None = None,
    run_turn: TurnRunner | None = None,
    run_turn_stream: StreamTurnRunner | None = None,
    settings_path: str | Path | None = None,
    connection_check: ConnectionRunner | None = None,
) -> FastAPI:
    """Build the ASGI app: JSON routes first, then the built front-end."""
    active_paths = workspace.paths if workspace is not None else (paths or RunPaths())
    active_workspace = workspace or RunWorkspace(active_paths)
    active_chat = chat_store or ChatStore(active_paths.chat)

    application = FastAPI(title="Kairo")
    application.state.paths = active_paths
    application.state.workspace = active_workspace
    application.state.chat_store = active_chat
    application.state.run_turn = run_turn or run_chat_turn
    application.state.run_turn_stream = run_turn_stream or run_chat_turn_stream
    application.state.run_lock = threading.Lock()
    application.state.preview_job = {
        "active": False,
        "completed_panels": 0,
        "total_panels": 0,
        "started_at_ms": None,
    }
    application.state.preview_job_lock = threading.Lock()
    application.state.transcription_job = {"active": False, "started_at_ms": None}
    application.state.transcription_job_lock = threading.Lock()
    application.state.settings_path = (
        Path(settings_path) if settings_path is not None else DEFAULT_SETTINGS_PATH
    )
    application.state.connection_check = connection_check or run_connection_checks

    install_error_handlers(application)
    application.include_router(health_router)
    application.include_router(run_router)
    application.include_router(chat_router)
    application.include_router(settings_router)
    application.include_router(render_router)

    if FRONTEND_DIST.is_dir():
        application.mount(
            "/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend"
        )
    return application


app = create_app()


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
