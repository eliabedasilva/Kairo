"""Run lifecycle routes: state, upload/replace, transcribe, and Clear."""

import logging
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile

from kairo.api.deps import mutation_lock
from kairo.api.errors import ApiError
from kairo.api.schemas import (
    ClearResponse,
    TranscribeResponse,
    TranscriptionStatus,
    VideoResponse,
)

__all__ = ["router"]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["run"])

_TRANSCRIPTION_JOB_DEFAULT = {"active": False, "started_at_ms": None}


def _transcription_job_state(
    request: Request,
) -> tuple[dict, threading.Lock]:
    state = getattr(request.app.state, "transcription_job", None)
    if state is None:
        state = dict(_TRANSCRIPTION_JOB_DEFAULT)
        request.app.state.transcription_job = state
    lock = getattr(request.app.state, "transcription_job_lock", None)
    if lock is None:
        lock = threading.Lock()
        request.app.state.transcription_job_lock = lock
    return state, lock


def _snapshot_transcription_job(request: Request) -> dict:
    state, lock = _transcription_job_state(request)
    with lock:
        return dict(state)


def _update_transcription_job(request: Request, **updates: object) -> None:
    state, lock = _transcription_job_state(request)
    with lock:
        state.update(updates)


@router.get("/state")
def get_state(request: Request) -> dict:
    """Return the current run snapshot."""
    return request.app.state.workspace.state()


@router.post("/video", response_model=VideoResponse)
def upload_video(
    request: Request,
    file: Annotated[UploadFile, File()],
    replace: Annotated[bool, Form()] = False,
) -> VideoResponse:
    """Upload a video, optionally replacing the active run after confirmation."""
    workspace = request.app.state.workspace
    suffix = Path(file.filename or "").suffix
    temp_path: Path | None = None

    with mutation_lock(request):
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp:
                temp_path = Path(temp.name)
                shutil.copyfileobj(file.file, temp)
            target = workspace.start_new_run(temp_path, replace=replace)
            try:
                request.app.state.chat_store.clear()
            except Exception as exc:
                logger.error("chat clear after upload failed (%s)", type(exc).__name__)
                raise ApiError(
                    500,
                    "internal_error",
                    "The video was replaced, but the previous chat could not be cleared.",
                ) from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            file.file.close()

    return VideoResponse(
        video=workspace.paths.relative(target),
        state=workspace.state(),
    )


@router.get("/transcribe/status", response_model=TranscriptionStatus)
def get_transcribe_status(request: Request) -> dict:
    """Return whether a transcription is running and when it started."""
    return _snapshot_transcription_job(request)


@router.post("/transcribe", response_model=TranscribeResponse)
def transcribe_video(
    request: Request, force: bool = False
) -> TranscribeResponse:
    """Transcribe the active video, or replace a stale transcript when forced."""
    workspace = request.app.state.workspace
    tracked = False
    try:
        with mutation_lock(request):
            _update_transcription_job(
                request,
                active=True,
                started_at_ms=int(time.time() * 1000),
            )
            tracked = True
            transcript = workspace.transcribe(force=force)
            if force:
                try:
                    request.app.state.chat_store.clear()
                except Exception as exc:
                    logger.error(
                        "chat clear after re-transcription failed (%s)",
                        type(exc).__name__,
                    )
                    raise ApiError(
                        500,
                        "internal_error",
                        "The transcript was replaced, but the previous chat could not be cleared.",
                    ) from exc
    finally:
        if tracked:
            _update_transcription_job(request, **_TRANSCRIPTION_JOB_DEFAULT)
    return TranscribeResponse(
        transcript=workspace.paths.relative(transcript),
        state=workspace.state(),
    )


@router.post("/clear", response_model=ClearResponse)
def clear_run(request: Request) -> ClearResponse:
    """Clear the chat and its derived artifacts, preserving video and transcript."""
    workspace = request.app.state.workspace
    chat_store = request.app.state.chat_store

    with mutation_lock(request):
        try:
            chat_store.clear()
            removed = workspace.clear_chat()
        except ApiError:
            raise
        except Exception as exc:
            logger.error("clear failed (%s)", type(exc).__name__)
            raise ApiError(500, "internal_error", "Clear failed.") from exc

    return ClearResponse(
        removed=[workspace.paths.relative(path) for path in removed],
        state=workspace.state(),
    )
