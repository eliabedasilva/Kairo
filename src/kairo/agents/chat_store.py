"""Agno `JsonDb`-backed store for the single Kairo chat session."""

import json
import time
from pathlib import Path
from typing import Any

from agno.db.base import SessionType
from agno.db.json import JsonDb

__all__ = ["DEFAULT_CHAT_SESSION_ID", "ChatStore"]

DEFAULT_CHAT_SESSION_ID = "kairo"
INITIAL_MESSAGE_FILENAME = "initial_message.json"
TURN_DURATIONS_FILENAME = "turn_durations.json"


def _content(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _member_from_run(run: object) -> str | None:
    """Return the single specialist that answered a team run, when unambiguous."""
    names: list[str] = []
    for member_run in getattr(run, "member_responses", None) or []:
        name = getattr(member_run, "agent_name", None) or getattr(
            member_run, "team_name", None
        )
        if name and str(name) not in names:
            names.append(str(name))
    if not names:
        for tool in getattr(run, "tools", None) or []:
            tool_args = getattr(tool, "tool_args", None)
            if isinstance(tool_args, dict) and tool_args.get("member_id"):
                name = str(tool_args["member_id"])
                if name not in names:
                    names.append(name)
    if len(names) == 1:
        return names[0]
    return None


class ChatStore:
    """Own the single persisted conversation in `data/chat/`."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        session_id: str = DEFAULT_CHAT_SESSION_ID,
    ) -> None:
        self.db_path = Path(db_path)
        self.session_id = session_id
        self.db = JsonDb(db_path=str(self.db_path))

    @property
    def _initial_message_path(self) -> Path:
        return self.db_path / INITIAL_MESSAGE_FILENAME

    @property
    def _turn_durations_path(self) -> Path:
        return self.db_path / TURN_DURATIONS_FILENAME

    def _load_turn_durations(self) -> dict[str, int]:
        path = self._turn_durations_path
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(payload, dict):
            return {}
        durations: dict[str, int] = {}
        for run_id, duration_ms in payload.items():
            if (
                isinstance(run_id, str)
                and run_id
                and isinstance(duration_ms, int)
                and not isinstance(duration_ms, bool)
                and duration_ms >= 0
            ):
                durations[run_id] = duration_ms
        return durations

    def record_turn_duration(self, run_id: str, duration_ms: int) -> None:
        """Persist the elapsed time of one assistant turn keyed by Agno run id."""
        cleaned_run_id = str(run_id or "").strip()
        if not cleaned_run_id:
            return
        if not isinstance(duration_ms, int) or isinstance(duration_ms, bool):
            duration_ms = int(duration_ms)
        duration_ms = max(duration_ms, 0)
        durations = self._load_turn_durations()
        durations[cleaned_run_id] = duration_ms
        self.db_path.mkdir(parents=True, exist_ok=True)
        self._turn_durations_path.write_text(
            json.dumps(durations, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_initial_message(self, content: str) -> None:
        """Persist the deterministic assistant message shown when chat starts."""
        cleaned = str(content or "").strip()
        if not cleaned:
            raise ValueError("initial message must not be empty")
        self.db_path.mkdir(parents=True, exist_ok=True)
        payload = {
            "role": "assistant",
            "content": cleaned,
            "created_at": int(time.time()),
        }
        self._initial_message_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _initial_messages(self) -> list[dict]:
        path = self._initial_message_path
        if not path.is_file():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(payload, dict) or payload.get("role") != "assistant":
            return []
        content = _content(payload.get("content"))
        if not content:
            return []
        created_at = payload.get("created_at")
        if not isinstance(created_at, int):
            created_at = None
        return [{"role": "assistant", "content": content, "created_at": created_at}]

    def initial_message(self) -> str | None:
        """Return the persisted deterministic opening message shown in the chat."""
        messages = self._initial_messages()
        if not messages:
            return None
        return str(messages[0]["content"])

    def history(self) -> list[dict]:
        """Return normalized user/assistant messages from the persisted session.

        Agno stores one run for the team and one for the member that answered.
        Both carry the same input and reply, so only team-level runs are kept.
        """
        messages = self._initial_messages()
        durations = self._load_turn_durations()
        session = self.db.get_session(self.session_id, session_type=SessionType.TEAM)
        if session is None:
            return messages

        runs = list(session.runs or [])
        team_runs = [run for run in runs if getattr(run, "team_id", None)]
        selected = team_runs or runs
        selected.sort(key=lambda run: getattr(run, "created_at", 0) or 0)

        for run in selected:
            created_at = getattr(run, "created_at", None)
            user_input = getattr(getattr(run, "input", None), "input_content", None)
            user_text = _content(user_input)
            if user_text:
                messages.append(
                    {"role": "user", "content": user_text, "created_at": created_at}
                )
            reply = _content(getattr(run, "content", None))
            if reply:
                assistant_message = {
                    "role": "assistant",
                    "content": reply,
                    "created_at": created_at,
                }
                member = _member_from_run(run)
                if member:
                    assistant_message["member"] = member
                run_id = getattr(run, "run_id", None)
                if isinstance(run_id, str) and run_id in durations:
                    assistant_message["duration_ms"] = durations[run_id]
                messages.append(assistant_message)
        return messages

    def clear(self) -> bool:
        """Delete the single session, duration sidecar and initial message."""
        removed = bool(self.db.delete_session(self.session_id))
        initial = self._initial_message_path
        if initial.is_file():
            initial.unlink()
            removed = True
        durations = self._turn_durations_path
        if durations.is_file():
            durations.unlink()
            removed = True
        return removed

    def exists(self) -> bool:
        """Whether the persisted session or initial message exists."""
        return (
            bool(self._initial_messages())
            or self.db.get_session(self.session_id, session_type=SessionType.TEAM)
            is not None
        )
