"""Errors raised by the single-run core."""

__all__ = [
    "ActiveRunError",
    "InvalidVideoError",
    "MissingVideoError",
    "RunBusyError",
    "RunError",
    "TranscriptionError",
    "VideoTooLongError",
]


class RunError(Exception):
    """Base class for run lifecycle errors."""


class ActiveRunError(RunError):
    """A new video was submitted without replacing the active run."""


class RunBusyError(RunError):
    """Another run mutation is already in progress."""


class InvalidVideoError(RunError):
    """The uploaded file is missing or is not a supported video."""


class VideoTooLongError(InvalidVideoError):
    """The video exceeds the configured maximum duration."""


class MissingVideoError(RunError):
    """An operation requires an active video, but none exists."""


class TranscriptionError(RunError):
    """Transcription failed or returned invalid segments."""
