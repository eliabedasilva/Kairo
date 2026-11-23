"""Single-run state, fixed paths, and lifecycle for the local Kairo app."""

from kairo.run.errors import (
    ActiveRunError,
    InvalidVideoError,
    MissingVideoError,
    RunBusyError,
    RunError,
    TranscriptionError,
    VideoTooLongError,
)
from kairo.run.paths import VIDEO_SUFFIXES, RunPaths
from kairo.run.state import VideoInfo, load_run_state, probe_video
from kairo.run.workspace import RunWorkspace

__all__ = [
    "VIDEO_SUFFIXES",
    "ActiveRunError",
    "InvalidVideoError",
    "MissingVideoError",
    "RunBusyError",
    "RunError",
    "RunPaths",
    "RunWorkspace",
    "TranscriptionError",
    "VideoInfo",
    "VideoTooLongError",
    "load_run_state",
    "probe_video",
]
