"""Fixed paths for the single active run."""

from dataclasses import dataclass
from pathlib import Path

from kairo.config.settings import PROJECT_ROOT
from kairo.run.errors import RunError

__all__ = ["VIDEO_SUFFIXES", "RunPaths"]

VIDEO_SUFFIXES = (".mp4", ".mov", ".mkv", ".avi", ".webm")

PANELS_PER_CUT = 6


def _clean_cut_id(cut_id: str) -> str:
    """Return a cut id safe to use as a path segment."""
    cleaned = str(cut_id).strip()
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
        raise ValueError(f"invalid cut_id: {cut_id!r}")
    return cleaned


@dataclass(frozen=True)
class RunPaths:
    """All paths owned by the one active run.

    The app accepts one video at a time, so artifacts use fixed names instead
    of names derived from the video. Tests build `RunPaths(root=tmp_path)`.
    """

    root: Path = PROJECT_ROOT

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def videos_dir(self) -> Path:
        return self.data_dir / "videos"

    @property
    def transcripts_dir(self) -> Path:
        return self.data_dir / "transcripts"

    @property
    def outputs_dir(self) -> Path:
        return self.data_dir / "outputs"

    @property
    def current_video(self) -> Path | None:
        """Return the single `data/videos/current.*` file, if it exists."""
        candidates = sorted(self.videos_dir.glob("current.*"))
        if not candidates:
            return None
        if len(candidates) > 1:
            listed = ", ".join(str(path) for path in candidates)
            raise RunError(f"multiple active videos found: {listed}")
        return candidates[0]

    @property
    def transcript(self) -> Path:
        return self.transcripts_dir / "transcript.json"

    @property
    def suggestions(self) -> Path:
        return self.transcripts_dir / "suggestions.json"

    @property
    def reviewed(self) -> Path:
        return self.transcripts_dir / "reviewed.json"

    @property
    def candidates(self) -> Path:
        return self.transcripts_dir / "candidates.json"

    @property
    def cuts(self) -> Path:
        return self.transcripts_dir / "cuts.json"

    @property
    def panel_candidates(self) -> Path:
        return self.transcripts_dir / "panel_candidates.json"

    @property
    def panels(self) -> Path:
        return self.transcripts_dir / "panels.json"

    @property
    def render(self) -> Path:
        return self.outputs_dir / "render.json"

    @property
    def preview_dir(self) -> Path:
        return self.outputs_dir / "preview"

    @property
    def chat(self) -> Path:
        """Agno `JsonDb` directory for the single chat session."""
        return self.data_dir / "chat"

    @property
    def chat_started(self) -> Path:
        """Marker for an explicit chat started from the start screen."""
        return self.chat / "started"

    @property
    def settings(self) -> Path:
        return self.data_dir / "settings.json"

    def output_for(self, cut_id: str) -> Path:
        """Final PNG path for a cut id, rejecting path traversal."""
        return self.outputs_dir / f"{_clean_cut_id(cut_id)}.png"

    def preview_cut_dir(self, cut_id: str) -> Path:
        """Preview image directory for a cut id, rejecting path traversal."""
        return self.preview_dir / _clean_cut_id(cut_id)

    def preview_image(
        self, cut_id: str, panel_index: int, candidate_index: int
    ) -> Path:
        """Preview candidate PNG, rejecting path traversal and invalid indexes."""
        cleaned = _clean_cut_id(cut_id)
        panel = int(panel_index)
        candidate = int(candidate_index)
        if not 1 <= panel <= PANELS_PER_CUT:
            raise ValueError(
                f"panel_index must be between 1 and {PANELS_PER_CUT} "
                f"(got {panel_index})"
            )
        if candidate < 0:
            raise ValueError(
                f"candidate_index must be >= 0 (got {candidate_index})"
            )
        return self.preview_dir / cleaned / f"p{panel}_c{candidate}.png"

    def relative(self, path: str | Path) -> str:
        """Store paths relative to the project root when possible."""
        resolved = Path(path).resolve()
        try:
            return resolved.relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return resolved.as_posix()
