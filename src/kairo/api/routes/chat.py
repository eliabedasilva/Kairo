"""Chat routes and the default team turn runner."""

import logging
from pathlib import Path

from fastapi import APIRouter, Request

from kairo.agents.agent_team import build_kairo_team, run_team_turn
from kairo.agents.chat_store import ChatStore
from kairo.agents.formatters import format_transcript_table
from kairo.api.deps import mutation_lock
from kairo.api.errors import ApiError
from kairo.api.schemas import (
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    ChatStartRequest,
    ChatStartResponse,
)
from kairo.run.errors import RunError
from kairo.run.paths import RunPaths
from kairo.transcript.segments import load_transcript_file

__all__ = [
    "build_initial_transcript_message",
    "router",
    "run_chat_turn",
]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])

INITIAL_TRANSCRIPT_TEXTS = {
    "pt": {
        "intro": "Esta é a transcrição atual:",
        "question": (
            "Deseja que eu procure erros de transcrição (ASR) e segmentos de baixo "
            "impacto para propor correções ou exclusões?"
        ),
    },
    "en": {
        "intro": "Here is the current transcript:",
        "question": (
            "Would you like me to look for ASR errors and low-impact segments to "
            "propose corrections or deletions?"
        ),
    },
}
INITIAL_TRANSCRIPT_LANGUAGE_FALLBACK = "en"


def resolve_initial_language(language: str | None) -> str:
    """Map a browser language tag to a supported initial-message template."""
    normalized = str(language or "").strip().lower().replace("_", "-")
    if normalized.startswith("pt"):
        return "pt"
    if normalized.startswith("en"):
        return "en"
    return INITIAL_TRANSCRIPT_LANGUAGE_FALLBACK


def build_initial_transcript_message(
    transcript_path: str | Path,
    language: str | None = None,
) -> str:
    """Build the deterministic assistant message shown when a chat starts."""
    segments = load_transcript_file(transcript_path)
    texts = INITIAL_TRANSCRIPT_TEXTS[resolve_initial_language(language)]
    return (
        f"{texts['intro']}\n\n"
        f"{format_transcript_table(segments)}\n\n"
        f"{texts['question']}"
    )


def run_chat_turn(message: str, paths: RunPaths, chat_store: ChatStore) -> dict:
    """Build the team for one turn with the persisted session and run it."""
    team_kwargs: dict[str, object] = {
        "db": chat_store.db,
        "session_id": chat_store.session_id,
    }
    initial_message = chat_store.initial_message()
    if initial_message:
        team_kwargs["initial_message"] = initial_message
    team = build_kairo_team(paths.transcript, **team_kwargs)
    return run_team_turn(message, paths.transcript, team=team)


@router.post("/chat/start", response_model=ChatStartResponse)
def start_chat(
    request: Request,
    payload: ChatStartRequest | None = None,
) -> ChatStartResponse:
    """Start a clean chat on the stored video and transcript."""
    workspace = request.app.state.workspace
    chat_store = request.app.state.chat_store

    with mutation_lock(request):
        if not workspace.paths.transcript.is_file():
            raise ApiError(
                409,
                "missing_transcript",
                "Transcribe a video before starting a chat.",
            )
        try:
            chat_store.clear()
            workspace.start_chat()
            chat_store.set_initial_message(
                build_initial_transcript_message(
                    workspace.paths.transcript,
                    language=payload.language if payload is not None else None,
                )
            )
        except ApiError:
            raise
        except Exception as exc:
            logger.error("chat start failed (%s)", type(exc).__name__)
            raise ApiError(
                500, "internal_error", "The chat could not be started."
            ) from exc

    return ChatStartResponse(state=workspace.state())


@router.get(
    "/chat", response_model=ChatHistoryResponse, response_model_exclude_none=True
)
def get_chat(request: Request) -> ChatHistoryResponse:
    """Return the persisted conversation."""
    return ChatHistoryResponse(messages=request.app.state.chat_store.history())


@router.post("/chat", response_model=ChatResponse)
def post_chat(request: Request, payload: ChatRequest) -> ChatResponse:
    """Run one chat turn and return the reply plus the team state."""
    workspace = request.app.state.workspace
    message = payload.message.strip()
    if not message:
        raise ApiError(400, "invalid_request", "The message must not be empty.")

    with mutation_lock(request):
        if not workspace.paths.transcript.is_file():
            raise ApiError(
                409,
                "missing_transcript",
                "Transcribe the active video before chatting.",
            )
        try:
            result = request.app.state.run_turn(
                message,
                workspace.paths,
                request.app.state.chat_store,
            )
        except RunError:
            raise
        except Exception as exc:
            logger.error("chat turn failed (%s)", type(exc).__name__)
            raise ApiError(
                502,
                "provider_error",
                "The chat provider failed. Check Settings and try again.",
            ) from exc

    return ChatResponse(
        reply=str(result.get("reply", "")),
        member=result.get("member"),
        state=result.get("state", {}),
    )
