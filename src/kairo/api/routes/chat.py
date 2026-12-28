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

INITIAL_TRANSCRIPT_QUESTION = (
    "Deseja que eu procure erros de transcrição (ASR) e segmentos de baixo impacto "
    "para propor correções ou exclusões?"
)


def build_initial_transcript_message(transcript_path: str | Path) -> str:
    """Build the deterministic assistant message shown when a chat starts."""
    segments = load_transcript_file(transcript_path)
    return (
        "Esta é a transcrição atual:\n\n"
        f"{format_transcript_table(segments)}\n\n"
        f"{INITIAL_TRANSCRIPT_QUESTION}"
    )


def run_chat_turn(message: str, paths: RunPaths, chat_store: ChatStore) -> dict:
    """Build the team for one turn with the persisted session and run it."""
    team = build_kairo_team(
        paths.transcript,
        db=chat_store.db,
        session_id=chat_store.session_id,
    )
    return run_team_turn(message, paths.transcript, team=team)


@router.post("/chat/start", response_model=ChatStartResponse)
def start_chat(request: Request) -> ChatStartResponse:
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
                build_initial_transcript_message(workspace.paths.transcript)
            )
        except ApiError:
            raise
        except Exception as exc:
            logger.error("chat start failed (%s)", type(exc).__name__)
            raise ApiError(
                500, "internal_error", "The chat could not be started."
            ) from exc

    return ChatStartResponse(state=workspace.state())


@router.get("/chat", response_model=ChatHistoryResponse)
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
