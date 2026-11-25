"""Run lifecycle routes: state, upload/replace, transcribe, and Clear."""

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile

from kairo.api.deps import mutation_lock
from kairo.api.errors import ApiError
from kairo.api.schemas import ClearResponse, TranscribeResponse, VideoResponse

__all__ = ["router"]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["run"])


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


@router.post("/transcribe", response_model=TranscribeResponse)
def transcribe_video(
    request: Request, force: bool = False
) -> TranscribeResponse:
    """Transcribe the active video, or replace a stale transcript when forced."""
    workspace = request.app.state.workspace
    with mutation_lock(request):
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
