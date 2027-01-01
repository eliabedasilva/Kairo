"""Previews routes: read model, previews, selection, final render, media, download."""

import io
import logging
import threading
import time
import zipfile
from pathlib import Path

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, Response

from kairo.api.deps import mutation_lock
from kairo.api.errors import ApiError
from kairo.api.render_view import build_render_state
from kairo.api.schemas import (
    PreviewGenerationStatus,
    RenderStateResponse,
    SelectionRequest,
)
from kairo.render.compose import render_cut
from kairo.render.preview import build_preview, load_render_file, set_selection
from kairo.run.errors import RunError
from kairo.run.paths import PANELS_PER_CUT, RunPaths

__all__ = ["router"]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/render", tags=["render"])

_NO_STORE = {"Cache-Control": "no-store"}

_PREVIEW_JOB_DEFAULT = {
    "active": False,
    "completed_panels": 0,
    "total_panels": 0,
    "started_at_ms": None,
}


def _preview_job_state(request: Request) -> tuple[dict, threading.Lock]:
    state = getattr(request.app.state, "preview_job", None)
    if state is None:
        state = dict(_PREVIEW_JOB_DEFAULT)
        request.app.state.preview_job = state
    lock = getattr(request.app.state, "preview_job_lock", None)
    if lock is None:
        lock = threading.Lock()
        request.app.state.preview_job_lock = lock
    return state, lock


def _snapshot_preview_job(request: Request) -> dict:
    state, lock = _preview_job_state(request)
    with lock:
        return dict(state)


def _update_preview_job(request: Request, **updates: object) -> None:
    state, lock = _preview_job_state(request)
    with lock:
        state.update(updates)


def _paths(request: Request) -> RunPaths:
    return request.app.state.paths


def _video_path(paths: RunPaths) -> Path:
    try:
        video = paths.current_video
    except RunError as exc:
        raise ApiError(409, "invalid_run", str(exc)) from exc
    if video is None:
        raise ApiError(
            409,
            "missing_video",
            "Upload a video before generating previews.",
        )
    return video


def _require_preview_inputs(paths: RunPaths) -> Path:
    video = _video_path(paths)
    if not paths.transcript.is_file():
        raise ApiError(
            409,
            "missing_transcript",
            "Transcribe the video before generating previews.",
        )
    if not paths.panels.is_file():
        raise ApiError(
            409,
            "missing_panels",
            "Confirm the cuts and panels in the chat first.",
        )
    return video


def _load_artifact(paths: RunPaths) -> list[dict]:
    if not paths.render.is_file():
        raise ApiError(409, "missing_preview", "Generate the previews first.")
    try:
        return load_render_file(paths.render)
    except (OSError, TypeError, ValueError) as exc:
        logger.error("could not read render artifact (%s)", type(exc).__name__)
        raise ApiError(
            500, "internal_error", "The render artifact could not be read."
        ) from exc


def _find_cut(artifact: list[dict], cut_id: str) -> dict:
    cut = next(
        (item for item in artifact if str(item.get("cut_id")) == cut_id),
        None,
    )
    if cut is None:
        raise ApiError(404, "unknown_cut", f"Unknown cut: {cut_id}")
    return cut


def _find_panel(cut: dict, panel_index: int) -> dict:
    panels = cut.get("panels")
    if not isinstance(panels, list):
        raise ApiError(500, "internal_error", "The render artifact has no panels.")
    panel = next(
        (
            item
            for item in panels
            if str(item.get("panel_index")) == str(panel_index)
        ),
        None,
    )
    if panel is None:
        raise ApiError(
            404, "unknown_panel", f"Unknown panel {panel_index} for this cut."
        )
    return panel


def _output_path(paths: RunPaths, cut_id: str) -> Path:
    artifact = _load_artifact(paths)
    cut = _find_cut(artifact, cut_id)
    if not cut.get("output"):
        raise ApiError(
            409,
            "missing_output",
            "Generate the final image for this cut first.",
        )
    try:
        target = paths.output_for(cut_id)
    except ValueError as exc:
        raise ApiError(404, "unknown_cut", f"Unknown cut: {cut_id}") from exc
    if not target.is_file():
        raise ApiError(
            409,
            "missing_output",
            "The final image is missing; generate it again.",
        )
    return target


def _candidate_path(
    paths: RunPaths,
    cut_id: str,
    panel_index: int,
    candidate_index: int,
) -> Path:
    if not 1 <= panel_index <= PANELS_PER_CUT:
        raise ApiError(404, "unknown_panel", f"Unknown panel {panel_index}.")
    if candidate_index < 0:
        raise ApiError(404, "invalid_candidate", "Invalid candidate index.")
    try:
        target = paths.preview_image(cut_id, panel_index, candidate_index)
    except ValueError as exc:
        raise ApiError(404, "unknown_cut", f"Unknown cut: {cut_id}") from exc
    if not target.is_file():
        raise ApiError(404, "missing_candidate", "The candidate image is missing.")
    return target


@router.get("", response_model=RenderStateResponse)
def get_render(request: Request) -> dict:
    """Return the Previews read model for the active run."""
    return build_render_state(_paths(request))


@router.get("/previews/status", response_model=PreviewGenerationStatus)
def get_previews_status(request: Request) -> dict:
    """Return whether preview generation is running and its panel progress."""
    return _snapshot_preview_job(request)


@router.post("/previews", response_model=RenderStateResponse)
def generate_previews(request: Request) -> dict:
    """Build candidate frames for every confirmed cut and persist the artifact."""
    paths = _paths(request)

    with mutation_lock(request):
        video = _require_preview_inputs(paths)
        started_at_ms = int(time.time() * 1000)
        _update_preview_job(
            request,
            active=True,
            completed_panels=0,
            total_panels=0,
            started_at_ms=started_at_ms,
        )

        def on_progress(completed: int, total: int) -> None:
            _update_preview_job(
                request,
                completed_panels=completed,
                total_panels=total,
            )

        try:
            try:
                build_preview(
                    video,
                    paths.transcript,
                    paths.panels,
                    render_path=paths.render,
                    output_dir=paths.preview_dir,
                    on_progress=on_progress,
                )
            except FileNotFoundError as exc:
                raise ApiError(409, "missing_input", str(exc)) from exc
            except ValueError as exc:
                raise ApiError(
                    422,
                    "invalid_panels",
                    "The confirmed panels or render settings are invalid.",
                ) from exc
            except Exception as exc:
                logger.exception(
                    "preview generation failed (%s)", type(exc).__name__
                )
                raise ApiError(
                    500, "internal_error", "Preview generation failed."
                ) from exc
        finally:
            _update_preview_job(request, **_PREVIEW_JOB_DEFAULT)

    return build_render_state(paths)


@router.put(
    "/cuts/{cut_id}/panels/{panel_index}/selection",
    response_model=RenderStateResponse,
)
def select_candidate(
    request: Request,
    cut_id: str,
    panel_index: int,
    payload: SelectionRequest,
) -> dict:
    """Persist one panel candidate selection and invalidate the final image."""
    paths = _paths(request)

    with mutation_lock(request):
        artifact = _load_artifact(paths)
        cut = _find_cut(artifact, cut_id)
        panel = _find_panel(cut, panel_index)
        candidates = panel.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ApiError(
                409,
                "missing_preview",
                "Regenerate the previews for this panel.",
            )
        if not 0 <= payload.candidate_index < len(candidates):
            raise ApiError(
                422,
                "invalid_candidate",
                f"candidate_index must be between 0 and {len(candidates) - 1}.",
            )
        try:
            set_selection(
                paths.render, cut_id, panel_index, payload.candidate_index
            )
        except (OSError, TypeError, ValueError) as exc:
            logger.exception(
                "selection failed (%s)", type(exc).__name__
            )
            raise ApiError(
                500, "internal_error", "The selection could not be saved."
            ) from exc

    return build_render_state(paths)


@router.post(
    "/cuts/{cut_id}/render",
    response_model=RenderStateResponse,
)
def render_final(request: Request, cut_id: str) -> dict:
    """Render the final 1080x1620 PNG for one cut."""
    paths = _paths(request)

    with mutation_lock(request):
        video = _video_path(paths)
        state = build_render_state(paths)
        if not state["previews"]["exists"]:
            raise ApiError(409, "missing_preview", "Generate the previews first.")
        if state["previews"]["outdated"]:
            raise ApiError(
                409,
                "previews_outdated",
                "The panels changed. Regenerate the previews first.",
            )
        cut = next(
            (item for item in state["cuts"] if item["cut_id"] == cut_id),
            None,
        )
        if cut is None:
            raise ApiError(404, "unknown_cut", f"Unknown cut: {cut_id}")
        if cut["status"] == "incomplete":
            raise ApiError(
                422,
                "invalid_panels",
                "This cut does not have six valid panels.",
            )
        if cut["status"] == "no_preview":
            raise ApiError(
                409,
                "missing_preview",
                "Generate the previews for this cut first.",
            )

        try:
            render_cut(
                video,
                paths.render,
                cut_id,
                output_dir=paths.outputs_dir,
            )
        except FileNotFoundError as exc:
            raise ApiError(409, "missing_preview", str(exc)) from exc
        except ValueError as exc:
            raise ApiError(
                422,
                "invalid_preview",
                "The preview state is invalid; regenerate the previews.",
            ) from exc
        except Exception as exc:
            logger.exception(
                "final render failed (%s)", type(exc).__name__
            )
            raise ApiError(
                500, "internal_error", "Final image rendering failed."
            ) from exc

    return build_render_state(paths)


@router.get("/cuts/{cut_id}/image")
def get_cut_image(request: Request, cut_id: str) -> FileResponse:
    """Serve the final PNG for inline display."""
    target = _output_path(_paths(request), cut_id)
    return FileResponse(
        target, media_type="image/png", headers=_NO_STORE
    )


@router.get("/cuts/{cut_id}/panels/{panel_index}/candidates/{candidate_index}.png")
def get_candidate_image(
    request: Request,
    cut_id: str,
    panel_index: int,
    candidate_index: int,
) -> FileResponse:
    """Serve one cropped candidate frame."""
    target = _candidate_path(
        _paths(request), cut_id, panel_index, candidate_index
    )
    return FileResponse(
        target, media_type="image/png", headers=_NO_STORE
    )


@router.get("/cuts/{cut_id}/download")
def download_cut(request: Request, cut_id: str) -> FileResponse:
    """Download one final PNG as an attachment."""
    target = _output_path(_paths(request), cut_id)
    return FileResponse(
        target,
        media_type="image/png",
        filename=target.name,
        headers=_NO_STORE,
    )


@router.get("/download")
def download_cuts(
    request: Request,
    cut_ids: str = Query(description="Comma-separated cut ids"),
) -> Response:
    """Download one PNG, or a ZIP when more than one cut is requested."""
    paths = _paths(request)
    clean_ids = [
        cut_id.strip()
        for cut_id in cut_ids.split(",")
        if cut_id.strip()
    ]
    unique_ids = list(dict.fromkeys(clean_ids))
    if not unique_ids:
        raise ApiError(
            422, "invalid_download", "Select at least one cut to download."
        )

    files = [
        (cut_id, _output_path(paths, cut_id))
        for cut_id in unique_ids
    ]
    if len(files) == 1:
        cut_id, target = files[0]
        return FileResponse(
            target,
            media_type="image/png",
            filename=target.name,
            headers=_NO_STORE,
        )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for cut_id, target in files:
            archive.write(target, arcname=f"{cut_id}.png")
    buffer.seek(0)
    headers = {
        "Content-Disposition": 'attachment; filename="kairo-previews.zip"',
        "Cache-Control": "no-store",
    }
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers=headers,
    )
