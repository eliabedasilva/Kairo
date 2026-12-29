"""Surgical invalidation of downstream artifacts after cut or panel changes."""

import json
import logging
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from kairo.run.paths import RunPaths

__all__ = [
    "DownstreamPaths",
    "downstream_paths_for_transcript",
    "downstream_paths_from_run_paths",
    "invalidate_cut_downstream",
    "invalidate_panels_downstream",
]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DownstreamPaths:
    """Paths touched when a cut or panel artifact changes."""

    panel_candidates: Path
    panels: Path
    render: Path
    preview_dir: Path
    outputs_dir: Path


def downstream_paths_from_run_paths(paths: RunPaths) -> DownstreamPaths:
    return DownstreamPaths(
        panel_candidates=paths.panel_candidates,
        panels=paths.panels,
        render=paths.render,
        preview_dir=paths.preview_dir,
        outputs_dir=paths.outputs_dir,
    )


def downstream_paths_for_transcript(transcript_path: str | Path) -> DownstreamPaths:
    """Resolve downstream paths using the run layout or a transcript-local fallback."""
    transcript_dir = Path(transcript_path).parent
    if transcript_dir.name == "transcripts" and transcript_dir.parent.name == "data":
        outputs_dir = transcript_dir.parent / "outputs"
    else:
        outputs_dir = transcript_dir / "outputs"
    return DownstreamPaths(
        panel_candidates=transcript_dir / "panel_candidates.json",
        panels=transcript_dir / "panels.json",
        render=outputs_dir / "render.json",
        preview_dir=outputs_dir / "preview",
        outputs_dir=outputs_dir,
    )


def _clean_cut_id(cut_id: object) -> str | None:
    cleaned = str(cut_id or "").strip()
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned:
        return None
    return cleaned


def _read_json_list(path: Path) -> list | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("could not read artifact for invalidation: %s", path, exc_info=True)
        return None
    if not isinstance(raw, list):
        logger.warning("artifact is not a list during invalidation: %s", path)
        return None
    return raw


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _filter_cut_entries(
    path: Path, cut_ids: set[str]
) -> list[dict]:
    """Remove entries for the given cut ids and return the removed entries."""
    raw = _read_json_list(path)
    if raw is None:
        return []
    kept: list = []
    removed: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            kept.append(item)
            continue
        item_cut_id = _clean_cut_id(item.get("cut_id"))
        if item_cut_id in cut_ids:
            removed.append(item)
        else:
            kept.append(item)
    if len(kept) != len(raw):
        _write_json(path, kept)
    return removed


def _safe_recorded_output(paths: DownstreamPaths, entry: dict) -> Path | None:
    recorded = entry.get("output")
    if not recorded:
        return None
    candidate = Path(str(recorded))
    if not candidate.is_absolute():
        return None
    try:
        resolved = candidate.resolve()
        outputs_root = paths.outputs_dir.resolve()
    except OSError:
        return None
    if resolved.parent != outputs_root:
        return None
    return resolved


def _remove_path(target: Path, removed: list[Path]) -> None:
    try:
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
            removed.append(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
            removed.append(target)
    except OSError:
        logger.warning("could not remove invalidated artifact: %s", target, exc_info=True)


def _remove_cut_files(
    paths: DownstreamPaths,
    cut_id: str,
    removed_entries: Iterable[dict],
    removed: list[Path],
) -> None:
    _remove_path(paths.preview_dir / cut_id, removed)
    _remove_path(paths.outputs_dir / f"{cut_id}.png", removed)
    for entry in removed_entries:
        recorded = _safe_recorded_output(paths, entry)
        if recorded is not None:
            _remove_path(recorded, removed)


def _keep_panels_newer_than_render(paths: DownstreamPaths) -> None:
    """Keep the mtime-based outdated check truthful without using future timestamps."""
    if not (paths.panels.is_file() and paths.render.is_file()):
        return
    try:
        panels_mtime = paths.panels.stat().st_mtime_ns
        render_stat = paths.render.stat()
        if panels_mtime <= render_stat.st_mtime_ns:
            os.utime(
                paths.render,
                ns=(render_stat.st_atime_ns, max(0, panels_mtime - 1_000_000)),
            )
    except OSError:
        logger.warning("could not backdate render artifact: %s", paths.render, exc_info=True)


def invalidate_cut_downstream(
    paths: DownstreamPaths, cut_id: str
) -> list[Path]:
    """Drop panels, previews, render entries, and final PNG linked to one cut."""
    cleaned = _clean_cut_id(cut_id)
    if cleaned is None:
        logger.warning("skipping invalidation for invalid cut id: %r", cut_id)
        return []

    target_ids = {cleaned}
    _filter_cut_entries(paths.panel_candidates, target_ids)
    _filter_cut_entries(paths.panels, target_ids)
    removed_entries = _filter_cut_entries(paths.render, target_ids)

    removed: list[Path] = []
    _remove_cut_files(paths, cleaned, removed_entries, removed)
    return removed


def invalidate_panels_downstream(
    paths: DownstreamPaths, cut_ids: Iterable[str]
) -> list[Path]:
    """Drop stale previews/renders for changed panels and mark previews outdated."""
    cleaned_ids = {
        cleaned
        for cleaned in (_clean_cut_id(cut_id) for cut_id in cut_ids)
        if cleaned is not None
    }
    if not cleaned_ids:
        return []

    removed_entries = _filter_cut_entries(paths.render, cleaned_ids)
    removed: list[Path] = []
    for cut_id in sorted(cleaned_ids):
        _remove_cut_files(paths, cut_id, removed_entries, removed)
    _keep_panels_newer_than_render(paths)
    return removed
