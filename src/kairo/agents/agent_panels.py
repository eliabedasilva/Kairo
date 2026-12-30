"""Panels Agent builder and flexible 6-panel grid tools.

The agent is stateless by design: every chat turn rebuilds it from the persisted
artifacts, so no Agno session/database is required. The JSON artifacts are the
single source of truth. Panel grids can be written, edited, or deleted in any
status; `panels.json` is regenerated automatically from confirmed grids and
downstream previews/final images of the affected cut are invalidated.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from agno.agent import Agent

from kairo.agents.formatters import format_panels_table
from kairo.agents.prompts import (
    NEXT_STEP_AFTER_PANELS,
    PANELS_AGENT_INSTRUCTIONS,
    PANELS_AGENT_NAME,
    PANELS_AGENT_ROLE,
)
from kairo.config.providers import build_model
from kairo.render.invalidation import (
    DownstreamPaths,
    downstream_paths_for_transcript,
    invalidate_panels_downstream,
)
from kairo.transcript.segments import (
    active_ids,
    format_numbered_transcript,
    load_transcript_file,
    rehydrate_segments,
    resolve_transcript_path,
)

__all__ = [
    "DEFAULT_MAX_PANEL_WORDS",
    "PANELS_COUNT",
    "PANELS_MAX_SEGMENTS_PER_PANEL",
    "build_panels_agent",
    "build_panels_tools",
    "format_panels_context",
]

PANELS_COUNT = 6
PANELS_MAX_SEGMENTS_PER_PANEL = 2
DEFAULT_MAX_PANEL_WORDS = 20
_PANEL_STATUSES = ("proposed", "confirmed", "discarded")

_CUT_REQUIRED_FIELDS = {"id", "start_segment", "end_segment", "start", "end"}
_PANEL_ITEM_FIELDS = {
    "panel_index",
    "start_segment",
    "end_segment",
    "start",
    "end",
    "words",
    "text",
}
_PANEL_CANDIDATE_FIELDS = {
    "cut_id",
    "start_segment",
    "end_segment",
    "start",
    "end",
    "title",
    "why",
    "panels",
    "origin",
    "status",
}


@dataclass
class _PanelsState:
    segments: dict[int, dict]
    cuts: dict[str, dict]
    cut_order: list[str]
    candidates_path: Path
    panels_path: Path
    downstream_paths: DownstreamPaths
    candidates: list[dict] = field(default_factory=list)
    finalized: bool = False


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _panels_artifact_paths(
    transcript_path: Path,
    cuts_path: str | Path | None,
    candidates_path: str | Path | None,
    panels_path: str | Path | None,
) -> tuple[Path, Path, Path]:
    default_dir = transcript_path.parent
    cuts = Path(cuts_path) if cuts_path is not None else default_dir / "cuts.json"
    candidates = (
        Path(candidates_path)
        if candidates_path is not None
        else default_dir / "panel_candidates.json"
    )
    panels = (
        Path(panels_path)
        if panels_path is not None
        else default_dir / "panels.json"
    )
    return cuts, candidates, panels


def _load_cuts(path: Path, segments: dict[int, dict]) -> tuple[dict[str, dict], list[str]]:
    if not path.is_file():
        return {}, []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"cuts file must contain a list of cuts: {path}")
    if not raw:
        return {}, []

    cuts: dict[str, dict] = {}
    order: list[str] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict) or not _CUT_REQUIRED_FIELDS.issubset(item):
            raise ValueError(f"invalid cut at index {idx}: {item}")
        cut_id = str(item["id"]).strip()
        if not cut_id or cut_id in cuts:
            raise ValueError(f"invalid or duplicate cut_id at index {idx}: {item}")
        start_seg = int(item["start_segment"])
        end_seg = int(item["end_segment"])
        ids = active_ids(segments, start_seg, end_seg)
        if len(ids) < PANELS_COUNT:
            raise ValueError(
                f"cut {cut_id} must cover at least {PANELS_COUNT} active segments (got {len(ids)})"
            )
        cuts[cut_id] = {
            "id": cut_id,
            "start_segment": start_seg,
            "end_segment": end_seg,
            "start": float(item["start"]),
            "end": float(item["end"]),
            "title": str(item.get("title") or "").strip(),
            "hook": str(item.get("hook") or "").strip(),
            "reason": str(item.get("reason") or "").strip(),
        }
        order.append(cut_id)
    return cuts, order


def _load_panel_candidates(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"panel candidates file must contain a list: {path}")
    for idx, item in enumerate(raw):
        if not isinstance(item, dict) or not _PANEL_CANDIDATE_FIELDS.issubset(item):
            raise ValueError(f"invalid panel candidate at index {idx}: {item}")
        if item["status"] not in _PANEL_STATUSES:
            raise ValueError(f"invalid panel candidate status at index {idx}: {item['status']}")
        panels = item["panels"]
        if not isinstance(panels, list) or len(panels) != PANELS_COUNT:
            raise ValueError(f"candidate {item['cut_id']} must hold {PANELS_COUNT} panels")
        for p_idx, panel in enumerate(panels):
            if not isinstance(panel, dict) or not _PANEL_ITEM_FIELDS.issubset(panel):
                raise ValueError(
                    f"invalid panel at candidate {idx} panel {p_idx}: {panel}"
                )
    return raw


def _persist_candidates(state: _PanelsState) -> None:
    _write_json(state.candidates_path, state.candidates)


def _confirmed_panels_payload(state: _PanelsState) -> list[dict]:
    confirmed = [c for c in state.candidates if c["status"] == "confirmed"]
    ordered = sorted(confirmed, key=lambda c: (c["start_segment"], c["end_segment"]))
    return [
        {
            "cut_id": c["cut_id"],
            "start_segment": c["start_segment"],
            "end_segment": c["end_segment"],
            "start": c["start"],
            "end": c["end"],
            "title": c.get("title") or "",
            "reason": c.get("decision_reason") or c.get("why") or "",
            "panels": c["panels"],
        }
        for c in ordered
    ]


def _persist_panels(state: _PanelsState) -> None:
    payload = _confirmed_panels_payload(state)
    _write_json(state.panels_path, payload)
    state.finalized = bool(payload)


def _read_panels_state(
    transcript_path: Path,
    cuts_path: str | Path | None,
    candidates_path: str | Path | None,
    panels_path: str | Path | None,
    downstream_paths: DownstreamPaths | None,
) -> tuple[_PanelsState, bool]:
    """Load the panel state from persisted artifacts (fresh read)."""
    source_path = Path(transcript_path)
    original = load_transcript_file(source_path)
    resolved = resolve_transcript_path(source_path)
    reviewed = original if resolved == source_path else load_transcript_file(resolved)
    segments = rehydrate_segments(original, reviewed)
    cuts_resolved, cand_resolved, panels_resolved = _panels_artifact_paths(
        source_path, cuts_path, candidates_path, panels_path
    )
    cuts, cut_order = _load_cuts(cuts_resolved, segments)
    has_state = cand_resolved.is_file()
    candidates = _load_panel_candidates(cand_resolved) if has_state else []
    default_downstream = downstream_paths_for_transcript(source_path)
    downstream = downstream_paths or DownstreamPaths(
        panel_candidates=cand_resolved,
        panels=panels_resolved,
        render=default_downstream.render,
        preview_dir=default_downstream.preview_dir,
        outputs_dir=default_downstream.outputs_dir,
    )
    state = _PanelsState(
        segments=segments,
        cuts=cuts,
        cut_order=cut_order,
        candidates_path=cand_resolved,
        panels_path=panels_resolved,
        downstream_paths=downstream,
        candidates=candidates,
        finalized=any(c["status"] == "confirmed" for c in candidates),
    )
    return state, has_state


def _require_text(value: object, name: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _require_status(value: object) -> str:
    cleaned = str(value or "").strip().lower()
    if cleaned not in _PANEL_STATUSES:
        raise ValueError("status must be 'proposed', 'confirmed', or 'discarded'")
    return cleaned


def _require_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer")
    return int(value)


def _find_candidate(state: _PanelsState, cut_id: str) -> dict | None:
    cleaned = str(cut_id or "").strip()
    for candidate in state.candidates:
        if candidate["cut_id"] == cleaned:
            return candidate
    return None


def _coerce_pair(item: object, panel_index: int) -> tuple[int, int]:
    if isinstance(item, dict) and "start_segment" in item and "end_segment" in item:
        return (
            _require_int(item["start_segment"], f"panel {panel_index} start_segment"),
            _require_int(item["end_segment"], f"panel {panel_index} end_segment"),
        )
    if isinstance(item, (list, tuple)) and len(item) == 2:
        return (
            _require_int(item[0], f"panel {panel_index} start_segment"),
            _require_int(item[1], f"panel {panel_index} end_segment"),
        )
    raise ValueError(
        f"panel {panel_index} must be a [start_segment, end_segment] pair: {item}"
    )


def _outside_cut_panel(
    cut: dict, panel_ranges: object
) -> tuple[int, int, int] | None:
    """Return (panel_index, start, end) for the first panel outside the cut, if any."""
    if not isinstance(panel_ranges, (list, tuple)):
        return None
    cut_start = int(cut["start_segment"])
    cut_end = int(cut["end_segment"])
    for idx, raw_pair in enumerate(panel_ranges, start=1):
        try:
            start_segment, end_segment = _coerce_pair(raw_pair, idx)
        except (TypeError, ValueError):
            continue
        if end_segment < start_segment:
            continue
        if not (cut_start <= start_segment <= end_segment <= cut_end):
            return idx, start_segment, end_segment
    return None


def _derive_panels(state: _PanelsState, cut: dict, panel_ranges: object) -> list[dict]:
    if not isinstance(panel_ranges, (list, tuple)) or len(panel_ranges) != PANELS_COUNT:
        count = len(panel_ranges) if isinstance(panel_ranges, (list, tuple)) else "non-list"
        raise ValueError(f"panel_ranges must have exactly {PANELS_COUNT} items (got {count})")

    cut_start = int(cut["start_segment"])
    cut_end = int(cut["end_segment"])
    previous_end: int | None = None
    derived: list[dict] = []

    for idx, raw_pair in enumerate(panel_ranges, start=1):
        start_segment, end_segment = _coerce_pair(raw_pair, idx)
        if end_segment < start_segment:
            raise ValueError(
                f"end_segment must be >= start_segment in panel {idx}: "
                f"{start_segment}-{end_segment}"
            )
        if not (cut_start <= start_segment <= end_segment <= cut_end):
            raise ValueError(
                f"panel {idx} ({start_segment}-{end_segment}) is outside cut "
                f"{cut['id']} ({cut_start}-{cut_end})"
            )
        if start_segment not in state.segments or end_segment not in state.segments:
            raise ValueError(
                f"panel {idx} touches a deleted segment: {start_segment}-{end_segment}"
            )
        if previous_end is not None and start_segment <= previous_end:
            raise ValueError(
                f"panels must be ordered and non-overlapping at panel {idx}: "
                f"{start_segment}-{end_segment}"
            )
        ids = active_ids(state.segments, start_segment, end_segment)
        if len(ids) > PANELS_MAX_SEGMENTS_PER_PANEL:
            raise ValueError(
                f"panel {idx} covers {len(ids)} active segments; each panel may cover at most "
                f"{PANELS_MAX_SEGMENTS_PER_PANEL}"
            )
        text = " ".join(str(state.segments[i]["text"]).strip() for i in ids).strip()
        words = len(text.split())
        if len(ids) > 1 and words > DEFAULT_MAX_PANEL_WORDS:
            raise ValueError(
                f"panel {idx} has {words} words across {len(ids)} segments "
                f"(max {DEFAULT_MAX_PANEL_WORDS})"
            )
        start = float(state.segments[ids[0]]["start"])
        end = float(state.segments[ids[-1]]["end"])
        derived.append(
            {
                "panel_index": idx,
                "start_segment": start_segment,
                "end_segment": end_segment,
                "start": start,
                "end": end,
                "words": words,
                "text": text,
            }
        )
        previous_end = end_segment

    return derived


def format_panels_context(state: _PanelsState) -> str:
    """Build the dynamic context injected on every Panels Agent rebuild."""
    lines: list[str] = [
        "FINALIZED CUTS AND ACTIVE CUT SEGMENTS (only pick `segment_id`s inside each cut):",
    ]
    if not state.cut_order:
        lines.append(
            "No finalized cuts exist in cuts.json yet. "
            "The Find Agent must finalize cuts before panels can be proposed."
        )
    for cut_id in state.cut_order:
        cut = state.cuts[cut_id]
        ids = active_ids(state.segments, cut["start_segment"], cut["end_segment"])
        title_note = f" | title={cut['title']!r}" if cut["title"] else ""
        lines.append(
            f"\nCut {cut_id} [segments {cut['start_segment']}-{cut['end_segment']}] "
            f"({cut['start']:.2f}s - {cut['end']:.2f}s, {len(ids)} active segments)"
            f"{title_note} | reason={cut['reason']!r}:"
        )
        for seg_id in ids:
            seg = state.segments[seg_id]
            words = len(str(seg["text"]).split())
            lines.append(
                f"  [segment_id={seg_id}] ({float(seg['start']):.2f}s - "
                f"{float(seg['end']):.2f}s, {words}w): {str(seg['text']).strip()}"
            )

    lines.extend(
        [
            "",
            "FULL REVIEWED TRANSCRIPT (scene context only — NEVER pick segments outside a cut):",
            format_numbered_transcript(state.segments),
            "",
            "PANELS STATE (rebuilt from the persisted JSON artifacts — authoritative):",
            f"Finalized: {state.finalized}",
            f"Cuts with panel candidates: {len(state.candidates)}/{len(state.cuts)}",
        ]
    )

    if state.candidates:
        lines.append("Existing panel sets (all statuses are editable):")
        for c in state.candidates:
            lines.append(
                f"- {c['cut_id']} | segments {c['start_segment']}-{c['end_segment']} | "
                f"status={c['status']} | origin={c['origin']} | why={c['why']!r}"
            )
            for p in c["panels"]:
                lines.append(
                    f"    P{p['panel_index']}: segments {p['start_segment']}-{p['end_segment']} "
                    f"({p['start']:.2f}s-{p['end']:.2f}s, {p['words']}w) -> {p['text']!r}"
                )
        lines.extend(
            [
                "",
                "PANELS TABLE (present this exact markdown table when the user asks to see the panels):",
                format_panels_table(state.candidates),
            ]
        )
        confirmed = sum(1 for c in state.candidates if c["status"] == "confirmed")
        lines.append(
            f"Confirmed cut panel sets saved automatically for rendering: {confirmed}. "
            "Use write_panels to create or replace a grid, edit_panel to adjust one panel "
            "or change status, and delete_panels to remove a grid. Never confirm, discard, "
            "or delete without the user's request or explicit decision."
        )
    elif not state.cuts:
        lines.append(
            "No panel proposals can be created until `cuts.json` has finalized cuts from the Find Agent."
        )
    else:
        lines.append(
            "No panel proposals exist yet. Create 6 panels per requested cut with "
            "write_panels(status='proposed') and wait for the user's decision."
        )
    return "\n".join(lines)


def build_panels_tools(
    transcript_path: str | Path,
    cuts_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    *,
    downstream_paths: DownstreamPaths | None = None,
) -> tuple[dict[str, Callable[..., str]], str]:
    """Create the flexible Panels Agent tools and dynamic context for one turn.

    Uses the reviewed transcript when it exists next to the original, loads the
    finalized cuts from `cuts.json`, and rehydrates the panel state from
    `panel_candidates.json` and `panels.json` so the agent can be rebuilt on
    every message. Confirmed grids are persisted automatically and downstream
    previews/final images of affected cuts are invalidated.
    """
    source_path = Path(transcript_path)
    default_downstream = downstream_paths_for_transcript(source_path)
    downstream = downstream_paths or default_downstream
    state, has_state = _read_panels_state(
        source_path, cuts_path, candidates_path, panels_path, downstream
    )
    if not has_state:
        _persist_candidates(state)
    if not state.panels_path.is_file():
        _write_json(state.panels_path, [])

    def _refresh_state() -> None:
        fresh, _has = _read_panels_state(
            source_path, cuts_path, candidates_path, panels_path, downstream
        )
        state.segments = fresh.segments
        state.cuts = fresh.cuts
        state.cut_order = fresh.cut_order
        state.candidates = fresh.candidates
        state.finalized = fresh.finalized

    def _persisted_panels_table() -> str:
        return format_panels_table(_load_panel_candidates(state.candidates_path))

    def _persist_after_mutation(
        old_status: str | None, new_status: str | None, cut_id: str
    ) -> None:
        _persist_candidates(state)
        if old_status == "confirmed" or new_status == "confirmed":
            _persist_panels(state)
            invalidate_panels_downstream(state.downstream_paths, {cut_id})

    def _resolve_cut(cut_id: str | None) -> tuple[dict | None, str | None]:
        cleaned = str(cut_id or "").strip()
        if not cleaned:
            return None, (
                "cut_id is required: pass an existing finalized cut id (for example "
                "'C1'); no change was made.\n\n" + _persisted_panels_table()
            )
        if not state.cuts:
            return None, (
                "No finalized cuts exist yet; confirm cuts with the Find Agent "
                "before working on panels.\n\n" + _persisted_panels_table()
            )
        cut = state.cuts.get(cleaned)
        if cut is None:
            return None, (
                f"Cut {cleaned} is not a finalized cut; use an existing finalized "
                "cut id from the context; no change was made.\n\n"
                + _persisted_panels_table()
            )
        return cut, None

    def write_panels(
        cut_id: str | None = None,
        panel_ranges: list[list[int]] | None = None,
        status: str = "",
        reason: str = "",
        why: str = "",
    ) -> str:
        """Create or replace the 6-panel grid for a finalized cut in any status.

        WHEN TO USE:
        - To register a proposed grid (`status='proposed'`) or write a grid the
          user explicitly requested/approved (`status='confirmed'`) for a cut in
          `cuts.json`.
        - Ensure P1 is the opening hook, P6 is the closing beat, each panel covers
          1 or at most 2 adjacent active segments, and 2-segment panels have at
          most 20 words.

        WHEN NOT TO USE:
        - Never pick segments outside the cut's `[start_segment, end_segment]`:
          a panel outside the cut returns a clear message and saves nothing, so
          ask the Find Agent to expand the cut instead of retrying.
        - Never confirm, discard, or overwrite a grid without the user's request
          or explicit decision.
        """
        _refresh_state()
        cut, error = _resolve_cut(cut_id)
        if error is not None or cut is None:
            return error or ""
        cleaned_status = _require_status(status)
        cleaned_reason = _require_text(reason, "reason")
        cleaned_why = str(why or "").strip()
        if panel_ranges is None:
            return (
                "panel_ranges is required: provide 6 [start_segment, end_segment] "
                f"pairs; no panels were saved.\n\n{_persisted_panels_table()}"
            )
        outside = _outside_cut_panel(cut, panel_ranges)
        if outside is not None:
            idx, start_segment, end_segment = outside
            return (
                f"Panel {idx} ({start_segment}-{end_segment}) is outside cut "
                f"{cut['id']} ({cut['start_segment']}-{cut['end_segment']}); pick "
                "segments inside the cut or ask the Find Agent to expand the cut "
                f"first. No panels were saved.\n\n{_persisted_panels_table()}"
            )
        derived = _derive_panels(state, cut, panel_ranges)
        existing = _find_candidate(state, cut["id"])
        old_status = existing["status"] if existing is not None else None
        origin = existing["origin"] if existing is not None else "agent"
        entry = {
            "cut_id": cut["id"],
            "start_segment": cut["start_segment"],
            "end_segment": cut["end_segment"],
            "start": cut["start"],
            "end": cut["end"],
            "title": cut["title"],
            "why": cleaned_why,
            "panels": derived,
            "origin": origin,
            "status": cleaned_status,
            "decision_reason": cleaned_reason,
        }
        if existing is not None:
            existing.update(entry)
        else:
            state.candidates.append(entry)
        _persist_after_mutation(old_status, cleaned_status, cut["id"])
        message = (
            f"Saved 6 panels for {cut['id']} [status={cleaned_status}]\n\n"
            f"{_persisted_panels_table()}"
        )
        if cleaned_status == "confirmed":
            message += f"\n\n{NEXT_STEP_AFTER_PANELS}"
        return message

    def edit_panel(
        cut_id: str | None = None,
        panel_index: int | None = None,
        reason: str = "",
        start_segment: int | None = None,
        end_segment: int | None = None,
        status: str | None = None,
    ) -> str:
        """Adjust one panel (1..6) and/or the grid status in any current status.

        Works on proposed, confirmed, and discarded grids. If the grid is (or
        becomes) confirmed, `panels.json` is updated automatically and the
        affected previews/final image are invalidated. Missing `cut_id` or
        `panel_index`, a grid that does not exist, or a panel outside the cut
        return a clear message instead of raising. To avoid overlaps while
        shifting segments between neighbors, shrink the neighbor panel first.
        """
        _refresh_state()
        cut, error = _resolve_cut(cut_id)
        if error is not None or cut is None:
            return error or ""
        candidate = _find_candidate(state, cut["id"])
        if candidate is None:
            return (
                f"No panel grid exists yet for cut {cut['id']}; create it with "
                f"write_panels first; no change was made.\n\n"
                f"{_persisted_panels_table()}"
            )
        if panel_index is None:
            return (
                "panel_index is required (1..6); no change was made.\n\n"
                f"{_persisted_panels_table()}"
            )
        old_status = candidate["status"]
        idx = _require_int(panel_index, "panel_index")
        if not (1 <= idx <= PANELS_COUNT):
            raise ValueError(f"panel_index must be between 1 and {PANELS_COUNT}")
        cleaned_reason = _require_text(reason, "reason")
        if start_segment is None and end_segment is None and status is None:
            return (
                f"No change applied: provide start_segment, end_segment, or status "
                f"to update {cut['id']} P{idx}.\n\n{_persisted_panels_table()}"
            )
        cleaned_status = _require_status(status) if status is not None else old_status

        new_ranges = [
            [p["start_segment"], p["end_segment"]] for p in candidate["panels"]
        ]
        current_start, current_end = new_ranges[idx - 1]
        new_start = (
            current_start
            if start_segment is None
            else _require_int(start_segment, "start_segment")
        )
        new_end = (
            current_end
            if end_segment is None
            else _require_int(end_segment, "end_segment")
        )
        new_ranges[idx - 1] = [new_start, new_end]
        outside = _outside_cut_panel(cut, new_ranges)
        if outside is not None:
            out_idx, out_start, out_end = outside
            return (
                f"Panel {out_idx} ({out_start}-{out_end}) is outside cut "
                f"{cut['id']} ({cut['start_segment']}-{cut['end_segment']}); pick "
                "segments inside the cut or ask the Find Agent to expand the cut "
                f"first. No change was made to {cut['id']}.\n\n"
                f"{_persisted_panels_table()}"
            )
        derived = _derive_panels(state, cut, new_ranges)
        candidate["panels"] = derived
        candidate["decision_reason"] = cleaned_reason
        candidate["status"] = cleaned_status
        _persist_after_mutation(old_status, cleaned_status, cut["id"])
        updated = derived[idx - 1]
        message = (
            f"Updated {cut['id']} P{idx} to segments "
            f"{updated['start_segment']}-{updated['end_segment']} "
            f"({cleaned_reason}) [status={cleaned_status}]\n\n"
            f"{_persisted_panels_table()}"
        )
        if cleaned_status == "confirmed":
            message += f"\n\n{NEXT_STEP_AFTER_PANELS}"
        return message

    def delete_panels(cut_id: str | None = None, reason: str = "") -> str:
        """Delete a cut's panel grid regardless of status and invalidate downstream.

        Missing/unknown `cut_id` (including deleting an already removed grid) is
        a safe no-op with a clear message, so repeated calls never raise.
        """
        _refresh_state()
        cleaned_cut_id = str(cut_id or "").strip()
        if not cleaned_cut_id:
            return (
                "cut_id is required: pass the existing cut id (for example 'C1'); "
                f"nothing was deleted.\n\n{_persisted_panels_table()}"
            )
        candidate = _find_candidate(state, cleaned_cut_id)
        if candidate is None:
            return (
                f"No panel grid exists for cut {cleaned_cut_id}; nothing to "
                f"delete.\n\n{_persisted_panels_table()}"
            )
        _require_text(reason, "reason")
        old_status = candidate["status"]
        state.candidates.remove(candidate)
        _persist_after_mutation(old_status, None, candidate["cut_id"])
        return (
            f"Deleted panels for {candidate['cut_id']}\n\n"
            f"{_persisted_panels_table()}"
        )

    tools: dict[str, Callable[..., str]] = {
        "write_panels": write_panels,
        "edit_panel": edit_panel,
        "delete_panels": delete_panels,
    }
    return tools, format_panels_context(state)


def build_panels_agent(
    transcript_path: str | Path,
    cuts_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    *,
    downstream_paths: DownstreamPaths | None = None,
    provider: str | None = None,
    model_id: str | None = None,
) -> Agent:
    """Build the Panels Agent for a single chat turn.

    Stateless by design: call this again on every user message. The tools reload
    the panel state, finalized cuts, and reviewed transcript on every call, and
    a pre-hook refreshes the injected context before each delegation so a
    long-lived member sees cuts written earlier in the same turn.
    """
    source_path = Path(transcript_path)
    resolved_downstream = downstream_paths or downstream_paths_for_transcript(source_path)
    tools, context = build_panels_tools(
        transcript_path,
        cuts_path=cuts_path,
        candidates_path=candidates_path,
        panels_path=panels_path,
        downstream_paths=resolved_downstream,
    )

    def _refresh_context(agent: Agent) -> None:
        fresh, _has = _read_panels_state(
            source_path,
            cuts_path,
            candidates_path,
            panels_path,
            resolved_downstream,
        )
        agent.additional_context = format_panels_context(fresh)

    return Agent(
        name=PANELS_AGENT_NAME,
        role=PANELS_AGENT_ROLE,
        model=build_model(provider, model_id=model_id),
        instructions=PANELS_AGENT_INSTRUCTIONS,
        additional_context=context,
        tools=[tools["write_panels"], tools["edit_panel"], tools["delete_panels"]],
        pre_hooks=[_refresh_context],
        telemetry=False,
    )
