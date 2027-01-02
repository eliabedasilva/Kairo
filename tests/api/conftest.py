from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from kairo.api.app import create_app
from kairo.config.checks import CheckResult
from kairo.run.paths import RunPaths
from kairo.run.state import VideoInfo
from kairo.run.workspace import RunWorkspace


class FakeChatStore:
    """In-memory stand-in for the JsonDb-backed chat store."""

    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.cleared = 0
        self.session_id = "kairo"
        self.db = None

    def history(self) -> list[dict]:
        return list(self.messages)

    def set_initial_message(self, content: str) -> None:
        self.messages = [
            {"role": "assistant", "content": content, "created_at": None}
        ]

    def initial_message(self) -> str | None:
        if self.messages and self.messages[0].get("role") == "assistant":
            return str(self.messages[0].get("content") or "") or None
        return None

    def clear(self) -> bool:
        self.cleared += 1
        self.messages = []
        return True


@dataclass
class ApiHarness:
    client: TestClient
    app: FastAPI
    paths: RunPaths
    workspace: RunWorkspace
    chat: FakeChatStore
    settings_path: Path
    transcribe_calls: list[Path] = field(default_factory=list)


@pytest.fixture
def api(tmp_path: Path) -> ApiHarness:
    paths = RunPaths(root=tmp_path)
    calls: list[Path] = []
    settings_path = tmp_path / "settings.json"

    def fake_transcribe(video):
        calls.append(Path(video))
        return [{"start": 0.0, "end": 2.0, "text": "hello"}]

    def fake_probe(path):
        duration = 700.0 if Path(path).read_bytes() == b"long" else 42.0
        return VideoInfo(duration=float(duration), width=1280, height=720)

    workspace = RunWorkspace(
        paths,
        transcribe_fn=fake_transcribe,
        video_probe=fake_probe,
    )
    chat = FakeChatStore()

    def fake_run_turn(message, paths, chat_store):
        return {
            "reply": f"reply: {message}",
            "member": "Find Agent",
            "state": {"message": message},
            "duration_ms": 12400,
        }

    application = create_app(
        paths=paths,
        workspace=workspace,
        chat_store=chat,
        run_turn=fake_run_turn,
        settings_path=settings_path,
        connection_check=lambda settings: {
            "llm": CheckResult(True, "llm ok"),
            "transcription": CheckResult(True, "transcription ok"),
        },
    )
    return ApiHarness(
        client=TestClient(application),
        app=application,
        paths=paths,
        workspace=workspace,
        chat=chat,
        settings_path=settings_path,
        transcribe_calls=calls,
    )


def upload(
    api: ApiHarness,
    *,
    name: str = "clip.mp4",
    content: bytes = b"video",
    replace: bool = False,
):
    return api.client.post(
        "/api/video",
        files={"file": (name, content, "video/mp4")},
        data={"replace": "true" if replace else "false"},
    )
