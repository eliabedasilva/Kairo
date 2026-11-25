"""Read model for the Previews tab, built from the fixed render artifacts.

The API never exposes raw file paths. Cut, panel, and candidate data come from
`panels.json` joined with the optional `render.json`, and every image is
referenced through a validated media URL.
"""

import json
import logging
from pathlib import Path
from urllib.parse import quote

from kairo.run.errors import RunError
from kairo.run.paths import PANELS_PER_CUT, RunPaths

__all__ = ["build_render_state"]

logger = logging.getLogger(__name__)


def _read_json_list(path: Path) -> list[dict] | None:
    """Read a JSON artifact list, or return None when it is missing/invalid."""
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("could not read render artifact: %s", path, exc_info=True)
        return None
    if not isinstance(raw, list):
        logger.warning("render artifact is not a list: %s", path)
        return None
    return [item for item in raw if isinstance(item, dict)]


def _cut_url(cut_id: str, suffix: str = "") -> str:
    return f"/api/render/cuts/{quote(cut_id, safe='')}{suffix}"


def _candidate_url(cut_id: str, panel_index: int, candidate_index: int) -> str:
    return _cut_url(
        cut_id,
        f"/panels/{panel_index}/candidates/{candidate_index}.png",
    )


def _normalize_source_cut(
    raw: dict,
) -> tuple[dict | None, str | None]:
    """Validate one cut from `panels.json`; return a normalized copy or a reason."""
    cut_id = str(raw.get("cut_id") or "").strip()
    if not cut_id:
        return None, "missing cut_id"
    if cut_id in {".", ".."} or "/" in cut_id or "\\" in cut_id:
        return None, "invalid cut_id"
    try:
        start = float(raw["start"])
        end = float(raw["end"])
    except (KeyError, TypeError, ValueError):
        return None, "missing or invalid cut start/end"

    raw_panels = raw.get("panels")
    if not isinstance(raw_panels, list) or len(raw_panels) != PANELS_PER_CUT:
        return None, f"expected {PANELS_PER_CUT} panels"

    panels: list[dict] = []
    for index, item in enumerate(raw_panels):
        if not isinstance(item, dict):
            return None, f"panel {index} is not an object"
        try:
            panel_index = int(item["panel_index"])
            panel_start = float(item["start"])
            panel_end = float(item["end"])
        except (KeyError, TypeError, ValueError):
            return None, f"panel {index} has invalid fields"
        text = item.get("text")
        if not isinstance(text, str):
            return None, f"panel {index} has invalid text"
        panels.append(
            {
                "panel_index": panel_index,
                "start": panel_start,
                "end": panel_end,
                "text": text,
            }
        )

    if sorted(panel["panel_index"] for panel in panels) != list(
        range(1, PANELS_PER_CUT + 1)
    ):
        return None, "panel_index must be 1..6"

    return {
        "cut_id": cut_id,
        "title": str(raw.get("title") or ""),
        "start": start,
        "end": end,
        "panels": panels,
    }, None


def _normalize_render_cut(raw: dict | None, cut_id: str) -> dict | None:
    """Validate a render artifact entry; return its normalized panels or None."""
    if not isinstance(raw, dict):
        return None
    if str(raw.get("cut_id") or "").strip() != cut_id:
        return None

    raw_panels = raw.get("panels")
    if not isinstance(raw_panels, list) or len(raw_panels) != PANELS_PER_CUT:
        return None

    panels: list[dict] = []
    for item in raw_panels:
        if not isinstance(item, dict):
            return None
        try:
            panel_index = int(item["panel_index"])
            panel_start = float(item["start"])
            panel_end = float(item["end"])
            selected = int(item["selected"])
        except (KeyError, TypeError, ValueError):
            return None
        text = item.get("text")
        if not isinstance(text, str):
            return None

        raw_candidates = item.get("candidates")
        if not isinstance(raw_candidates, list) or not raw_candidates:
            return None

        candidates: list[dict] = []
        for candidate in raw_candidates:
            if not isinstance(candidate, dict):
                return None
            try:
                candidate_index = int(candidate["index"])
                timestamp = float(candidate["timestamp"])
                score = float(candidate["score"])
            except (KeyError, TypeError, ValueError):
                return None
            if candidate_index < 0:
                return None
            candidates.append(
                {
                    "index": candidate_index,
                    "timestamp": timestamp,
                    "score": score,
                    "image": _candidate_url(cut_id, panel_index, candidate_index),
                }
            )

        if len({candidate["index"] for candidate in candidates}) != len(candidates):
            return None
        if not 0 <= selected < len(candidates):
            return None

        panels.append(
            {
                "panel_index": panel_index,
                "start": panel_start,
                "end": panel_end,
                "text": text,
                "selected": selected,
                "candidates": candidates,
            }
        )

    if sorted(panel["panel_index"] for panel in panels) != list(
        range(1, PANELS_PER_CUT + 1)
    ):
        return None

    return {"has_output": bool(raw.get("output")), "panels": panels}


def _plain_panels(panels: list[dict]) -> list[dict]:
    """Panels without a render artifact: text/timestamps only."""
    return [
        {
            "panel_index": panel["panel_index"],
            "start": panel["start"],
            "end": panel["end"],
            "text": panel["text"],
            "selected": None,
            "candidates": [],
        }
        for panel in panels
    ]


def _incomplete_cut(raw: dict, reason: str) -> dict:
    return {
        "cut_id": str(raw.get("cut_id") or "").strip(),
        "title": str(raw.get("title") or ""),
        "start": None,
        "end": None,
        "status": "incomplete",
        "detail": reason,
        "output": None,
        "download": None,
        "panels": [],
    }


def _cut_view(
    paths: RunPaths,
    raw: dict,
    render_by_id: dict[str, dict],
) -> dict:
    source, reason = _normalize_source_cut(raw)
    if source is None:
        return _incomplete_cut(raw, reason or "invalid cut")

    cut_id = source["cut_id"]
    rendered = _normalize_render_cut(render_by_id.get(cut_id), cut_id)
    if rendered is None:
        return {
            "cut_id": cut_id,
            "title": source["title"],
            "start": source["start"],
            "end": source["end"],
            "status": "no_preview",
            "detail": None,
            "output": None,
            "download": None,
            "panels": _plain_panels(source["panels"]),
        }

    status = "ready"
    output = None
    download = None
    if rendered["has_output"] and paths.output_for(cut_id).is_file():
        status = "rendered"
        output = _cut_url(cut_id, "/image")
        download = _cut_url(cut_id, "/download")

    return {
        "cut_id": cut_id,
        "title": source["title"],
        "start": source["start"],
        "end": source["end"],
        "status": status,
        "detail": None,
        "output": output,
        "download": download,
        "panels": rendered["panels"],
    }


def build_render_state(paths: RunPaths) -> dict:
    """Return the Previews read model for the active run."""
    panels = _read_json_list(paths.panels)
    render = _read_json_list(paths.render)
    render_by_id = {
        str(item.get("cut_id") or "").strip(): item
        for item in render or []
        if str(item.get("cut_id") or "").strip()
    }

    try:
        video_exists = paths.current_video is not None
    except RunError:
        logger.warning("multiple active videos; reporting no active video", exc_info=True)
        video_exists = False

    outdated = False
    if paths.panels.is_file() and paths.render.is_file():
        try:
            outdated = (
                paths.panels.stat().st_mtime_ns > paths.render.stat().st_mtime_ns
            )
        except OSError:
            outdated = False

    return {
        "previews": {"exists": render is not None, "outdated": outdated},
        "panels": {"exists": paths.panels.is_file()},
        "video": {"exists": video_exists},
        "transcript": {"exists": paths.transcript.is_file()},
        "cuts": [
            _cut_view(paths, item, render_by_id)
            for item in panels or []
        ],
    }
