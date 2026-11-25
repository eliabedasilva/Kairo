"""Agno `JsonDb`-backed store for the single Kairo chat session."""

from pathlib import Path
from typing import Any

from agno.db.base import SessionType
from agno.db.json import JsonDb

__all__ = ["DEFAULT_CHAT_SESSION_ID", "ChatStore"]

DEFAULT_CHAT_SESSION_ID = "kairo"


def _content(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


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

    def history(self) -> list[dict]:
        """Return normalized user/assistant messages from the persisted session.

        Agno stores one run for the team and one for the member that answered.
        Both carry the same input and reply, so only team-level runs are kept.
        """
        session = self.db.get_session(self.session_id, session_type=SessionType.TEAM)
        if session is None:
            return []

        runs = list(session.runs or [])
        team_runs = [run for run in runs if getattr(run, "team_id", None)]
        selected = team_runs or runs
        selected.sort(key=lambda run: getattr(run, "created_at", 0) or 0)

        messages: list[dict] = []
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
                messages.append(
                    {"role": "assistant", "content": reply, "created_at": created_at}
                )
        return messages

    def clear(self) -> bool:
        """Delete the single session; the JSON tables stay valid."""
        return bool(self.db.delete_session(self.session_id))

    def exists(self) -> bool:
        """Whether the persisted session exists."""
        return self.db.get_session(self.session_id, session_type=SessionType.TEAM) is not None
