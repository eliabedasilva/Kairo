"""Stable API error contract and Phase 12 exception mapping."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from kairo.run.errors import (
    ActiveRunError,
    InvalidVideoError,
    MissingVideoError,
    RunBusyError,
    RunError,
    TranscriptionError,
    VideoTooLongError,
)

__all__ = ["ApiError", "install_error_handlers"]

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """An error that already knows its HTTP status and stable code."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def _map_run_error(exc: RunError) -> tuple[int, str, str]:
    if isinstance(exc, VideoTooLongError):
        return 400, "video_too_long", str(exc)
    if isinstance(exc, InvalidVideoError):
        return 400, "invalid_video", str(exc)
    if isinstance(exc, ActiveRunError):
        return 409, "active_run", str(exc)
    if isinstance(exc, RunBusyError):
        return 409, "busy", str(exc)
    if isinstance(exc, MissingVideoError):
        return 409, "missing_video", str(exc)
    if isinstance(exc, TranscriptionError):
        logger.error("transcription failed (%s)", type(exc).__name__)
        return (
            502,
            "transcription_failed",
            "Transcription failed. Check the provider settings and try again.",
        )
    logger.error("run operation failed (%s)", type(exc).__name__)
    return 500, "internal_error", "The run operation failed."


def install_error_handlers(app: FastAPI) -> None:
    """Register the JSON error contract on the app."""

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RunError)
    async def run_error_handler(request: Request, exc: RunError) -> JSONResponse:
        status_code, code, message = _map_run_error(exc)
        return _error(status_code, code, message)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error(422, "invalid_request", "The request body is invalid.")

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled API error (%s)", type(exc).__name__)
        return _error(500, "internal_error", "The server could not complete the request.")
