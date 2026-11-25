"""Single-run lifecycle: start/replace, transcribe, clear, and reset."""

import json
import logging
import os
import shutil
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from kairo.config.settings import load_settings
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
from kairo.transcript.segments import load_transcript_file
from kairo.transcript.transcribe import transcribe

__all__ = ["RunWorkspace"]

logger = logging.getLogger(__name__)

_LOCKS: dict[Path, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(root: Path) -> threading.Lock:
    """Share one non-blocking lock per project root across workspace instances."""
    key = root.resolve()
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


class RunWorkspace:
    """Own the one active video and its fixed artifacts.

    Mutating operations are serialized per project root. Read-only `state`
    calls can run while nothing is being written.
    """

    def __init__(
        self,
        paths: RunPaths | None = None,
        *,
        transcribe_fn: Callable[..., list[dict]] = transcribe,
        video_probe: Callable[[str | Path], VideoInfo] = probe_video,
    ) -> None:
        self.paths = paths if paths is not None else RunPaths()
        self._transcribe_fn = transcribe_fn
        self._video_probe = video_probe
        self._lock = _lock_for(self.paths.root)

    def state(self) -> dict:
        """Return the read-only run snapshot."""
        return load_run_state(self.paths)

    def start_new_run(self, source: str | Path, *, replace: bool = False) -> Path:
        """Validate, stage, and commit a new active video.

        Validation and copying happen before the previous run is cleared, so a
        rejected upload leaves the current run untouched. `replace=True` is the
        user's confirmation to discard the active video and transcript.
        """
        source_path = Path(source)
        self._validate_source(source_path)
        suffix = source_path.suffix.lower()

        with self._mutation():
            active = self.paths.current_video
            if active is not None and not replace:
                raise ActiveRunError(
                    "an active video already exists; confirm replacement to start a new run"
                )

            self.paths.videos_dir.mkdir(parents=True, exist_ok=True)
            for stale in self.paths.videos_dir.glob(".upload-*"):
                stale.unlink(missing_ok=True)

            staging = self.paths.videos_dir / f".upload-{uuid.uuid4().hex}{suffix}"
            try:
                shutil.copy2(source_path, staging)
            except OSError as exc:
                staging.unlink(missing_ok=True)
                raise InvalidVideoError(f"could not copy video: {exc}") from exc

            try:
                self._reset_locked()
                target = self.paths.videos_dir / f"current{suffix}"
                os.replace(staging, target)
            except Exception:
                staging.unlink(missing_ok=True)
                raise
            return target

    def transcribe(self, *, force: bool = False) -> Path:
        """Transcribe the active video and write `transcript.json`.

        When the transcript already exists and `force=False`, this is
        idempotent. `force=True` replaces it only after the new transcription
        succeeds, then clears the chat and artifacts derived from the old one.
        """
        with self._mutation():
            return self._transcribe_locked(force=force)

    def clear_chat(self) -> list[Path]:
        """Delete the artifacts derived from the chat, preserving video/transcript."""
        with self._mutation():
            return self._clear_chat_locked()

    def start_chat(self) -> Path:
        """Start a clean chat on the stored video/transcript.

        The derived artifacts are discarded so the conversation begins from the
        transcript, and the started marker makes the mode survive a reload.
        """
        with self._mutation():
            self._clear_chat_locked()
            self.paths.chat_started.parent.mkdir(parents=True, exist_ok=True)
            self.paths.chat_started.write_text("", encoding="utf-8")
            return self.paths.chat_started

    def reset(self) -> list[Path]:
        """Delete the video, transcript, chat, and every derived artifact."""
        with self._mutation():
            return self._reset_locked()

    def _validate_source(self, source: Path) -> None:
        if not source.is_file():
            raise InvalidVideoError(f"video file not found: {source}")
        suffix = source.suffix.lower()
        if suffix not in VIDEO_SUFFIXES:
            supported = ", ".join(VIDEO_SUFFIXES)
            raise InvalidVideoError(
                f"unsupported video format '{suffix or source.suffix}'; supported: {supported}"
            )

        try:
            info = self._video_probe(source)
        except InvalidVideoError:
            raise
        except Exception as exc:
            raise InvalidVideoError(f"could not read video metadata: {exc}") from exc

        if info.duration is None:
            logger.warning("could not determine duration for %s", source)
            return

        max_seconds = int(load_settings().max_video_seconds)
        if max_seconds <= 0:
            raise RunError("max_video_seconds must be positive")
        if info.duration > max_seconds:
            raise VideoTooLongError(
                f"video is {info.duration:.1f}s; the maximum is {max_seconds}s"
            )

    def _transcribe_locked(self, *, force: bool) -> Path:
        video = self.paths.current_video
        if video is None:
            raise MissingVideoError("transcription requires an active video")

        transcript = self.paths.transcript
        if transcript.is_file() and not force:
            return transcript

        try:
            segments = self._transcribe_fn(video)
        except Exception as exc:
            raise TranscriptionError(f"transcription failed: {exc}") from exc
        if not isinstance(segments, list) or not segments:
            raise TranscriptionError("transcription returned no segments")

        self.paths.transcripts_dir.mkdir(parents=True, exist_ok=True)
        temp = self.paths.transcripts_dir / f".transcript-{uuid.uuid4().hex}.json"
        try:
            temp.write_text(
                json.dumps(segments, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            load_transcript_file(temp)
        except (OSError, TypeError, ValueError) as exc:
            temp.unlink(missing_ok=True)
            raise TranscriptionError(f"invalid transcription output: {exc}") from exc

        try:
            if force:
                self._clear_chat_locked()
            os.replace(temp, transcript)
        except OSError as exc:
            temp.unlink(missing_ok=True)
            raise TranscriptionError(f"could not write transcript: {exc}") from exc
        return transcript

    def _clear_chat_locked(self) -> list[Path]:
        removed: list[Path] = []
        for path in (
            self.paths.suggestions,
            self.paths.reviewed,
            self.paths.candidates,
            self.paths.cuts,
            self.paths.panel_candidates,
            self.paths.panels,
            self.paths.render,
            self.paths.preview_dir,
            self.paths.chat_started,
        ):
            self._remove(path, removed)

        if self.paths.outputs_dir.is_dir():
            for output in sorted(self.paths.outputs_dir.glob("*.png")):
                self._remove(output, removed)
        return removed

    def _reset_locked(self) -> list[Path]:
        removed = self._clear_chat_locked()
        self._remove(self.paths.transcript, removed)

        if self.paths.videos_dir.is_dir():
            for video in sorted(self.paths.videos_dir.glob("current.*")):
                self._remove(video, removed)
        if self.paths.transcripts_dir.is_dir():
            for stale in sorted(self.paths.transcripts_dir.glob(".transcript-*")):
                self._remove(stale, removed)
        return removed

    @staticmethod
    def _remove(path: Path, removed: list[Path]) -> None:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
            removed.append(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
            removed.append(path)

    @contextmanager
    def _mutation(self) -> Iterator[None]:
        if not self._lock.acquire(blocking=False):
            raise RunBusyError("another run operation is in progress")
        try:
            yield
        finally:
            self._lock.release()
