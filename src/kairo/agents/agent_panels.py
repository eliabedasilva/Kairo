"""Phase 9: Panels Agent builder and 6-panel proposal/decision tools.

The agent is stateless by design: every chat turn rebuilds it from the persisted
artifacts, so no Agno session/database is required. The JSON artifacts are the
single source of truth.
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
        if item["status"] not in ("proposed", "confirmed", "discarded"):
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


def _persist_panels(state: _PanelsState) -> None:
    confirmed = [c for c in state.candidates if c["status"] == "confirmed"]
    ordered = sorted(confirmed, key=lambda c: (c["start_segment"], c["end_segment"]))
    _write_json(
        state.panels_path,
        [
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
        ],
    )


def _require_text(value: object, name: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{name} must not be empty")
    return cleaned


def _require_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer")
    return int(value)


def _require_cut(state: _PanelsState, cut_id: str) -> dict:
    if not state.cuts:
        raise ValueError(
            "no finalized cuts exist in cuts.json; finalize cuts with the Find Agent first"
        )
    cleaned = str(cut_id or "").strip()
    if cleaned not in state.cuts:
        raise ValueError(f"unknown cut_id: {cut_id}")
    return state.cuts[cleaned]


def _find_candidate(state: _PanelsState, cut_id: str) -> dict | None:
    cleaned = str(cut_id or "").strip()
    for candidate in state.candidates:
        if candidate["cut_id"] == cleaned:
            return candidate
    return None


def _require_candidate(state: _PanelsState, cut_id: str) -> dict:
    if not state.cuts:
        raise ValueError(
            "no finalized cuts exist in cuts.json; finalize cuts with the Find Agent first"
        )
    candidate = _find_candidate(state, cut_id)
    if candidate is None:
        raise ValueError(f"no panel candidate exists for cut_id: {cut_id}")
    return candidate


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
        lines.append("Existing panel proposals (DO NOT call `propose_panels` for these again):")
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
            f"Confirmed cut panel sets ready to finalize: {confirmed}. "
            "Use `update_panel` only on proposed cuts, `decide_panels` for the user's decision, "
            "and `finalize_panels` when the user agrees."
        )
    elif not state.cuts:
        lines.append(
            "No panel proposals can be created until `cuts.json` has finalized cuts from the Find Agent."
        )
    else:
        lines.append(
            "No panel proposals exist yet. Propose 6 panels per requested cut with "
            "`propose_panels` and wait for the user's decision."
        )
    return "\n".join(lines)


def build_panels_tools(
    transcript_path: str | Path,
    cuts_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
) -> tuple[dict[str, Callable[..., str]], str]:
    """Create the Panels Agent tools and dynamic context for one chat turn.

    Uses the reviewed transcript when it exists next to the original, loads the
    finalized cuts from `cuts.json`, and rehydrates the panel state from
    `panel_candidates.json` and `panels.json` so the agent can be rebuilt
    on every message.
    """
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

    state = _PanelsState(
        segments=segments,
        cuts=cuts,
        cut_order=cut_order,
        candidates_path=cand_resolved,
        panels_path=panels_resolved,
        candidates=candidates,
    )
    if not has_state:
        _persist_candidates(state)
    if not state.panels_path.is_file():
        _write_json(state.panels_path, [])

    def _persisted_panels_table() -> str:
        return format_panels_table(_load_panel_candidates(state.candidates_path))

    def propose_panels(cut_id: str, panel_ranges: list[list[int]], why: str) -> str:
        """Register a proposed 6-panel grid (P1-P6) for a finalized cut.

        WHEN TO USE:
        - When proposing the 6 ordered panels for a cut in `cuts.json` that does
          not yet appear in PANELS STATE.
        - Ensure P1 is the opening hook, P6 is the closing beat, each panel covers
          1 or at most 2 adjacent active segments from the same speaker, and
          2-segment panels have at most 20 words.

        WHEN NOT TO USE:
        - Never call `propose_panels` for a `cut_id` that already appears in
          PANELS STATE; use `update_panel` or `decide_panels` instead.
        - Never pick segments outside the cut's `[start_segment, end_segment]`.
        - Never mix two speakers inside a 2-segment panel.

        Args:
            cut_id: Cut identifier from `cuts.json`, for example 'C1'.
            panel_ranges: List of 6 `[start_segment, end_segment]` pairs (P1 to P6).
            why: Short note explaining the speaker turns and why these 6 beats work.
        """
        cut = _require_cut(state, cut_id)
        if _find_candidate(state, cut["id"]) is not None:
            raise ValueError(
                f"panels for cut {cut['id']} already exist; use update_panel or decide_panels"
            )
        cleaned_why = _require_text(why, "why")
        derived = _derive_panels(state, cut, panel_ranges)
        state.candidates.append(
            {
                "cut_id": cut["id"],
                "start_segment": cut["start_segment"],
                "end_segment": cut["end_segment"],
                "start": cut["start"],
                "end": cut["end"],
                "title": cut["title"],
                "why": cleaned_why,
                "panels": derived,
                "origin": "agent",
                "status": "proposed",
            }
        )
        state.finalized = False
        _persist_candidates(state)
        return (
            f"Proposed 6 panels for {cut['id']}\n\n"
            f"{_persisted_panels_table()}"
        )

    def update_panel(
        cut_id: str,
        panel_index: int,
        start_segment: int,
        end_segment: int,
        reason: str,
    ) -> str:
        """Adjust a single panel (1..6) of a proposed 6-panel grid.

        WHEN TO USE:
        - When the user asks to change the segment(s) of a specific panel P1-P6
          on a proposed cut.
        - If shifting a segment between two adjacent panels, shrink the neighbor
          panel first before expanding the target panel so the intermediate grid
          never overlaps.

        WHEN NOT TO USE:
        - Never adjust a cut whose panels are already confirmed or discarded;
          ask the user or reopen it first.
        - Never create an overlap or break the P1-P6 ordering.

        Args:
            cut_id: Cut identifier, for example 'C1'.
            panel_index: 1-based panel number (1 to 6).
            start_segment: New stable start `segment_id` for this panel.
            end_segment: New stable end `segment_id` for this panel (inclusive).
            reason: Why this panel changed.
        """
        cut = _require_cut(state, cut_id)
        candidate = _require_candidate(state, cut["id"])
        if candidate["status"] != "proposed":
            raise ValueError(f"panels for cut {cut['id']} are not proposed")
        idx = _require_int(panel_index, "panel_index")
        if not (1 <= idx <= PANELS_COUNT):
            raise ValueError(f"panel_index must be between 1 and {PANELS_COUNT}")
        cleaned_reason = _require_text(reason, "reason")

        new_ranges = [
            [p["start_segment"], p["end_segment"]] for p in candidate["panels"]
        ]
        new_ranges[idx - 1] = [
            _require_int(start_segment, "start_segment"),
            _require_int(end_segment, "end_segment"),
        ]
        derived = _derive_panels(state, cut, new_ranges)
        candidate["panels"] = derived
        candidate["decision_reason"] = cleaned_reason
        state.finalized = False
        _persist_candidates(state)
        updated = derived[idx - 1]
        return (
            f"Updated {cut['id']} P{idx} to segments "
            f"{updated['start_segment']}-{updated['end_segment']} ({cleaned_reason})\n\n"
            f"{_persisted_panels_table()}"
        )

    def decide_panels(cut_id: str, decision: str, reason: str) -> str:
        """Record the user's decision about a cut's 6-panel grid: confirmed or discarded.

        WHEN TO USE:
        - When the user explicitly approves or rejects the 6-panel grid for a cut.

        WHEN NOT TO USE:
        - Never confirm or discard on your own without an explicit user decision.

        Args:
            cut_id: Cut identifier, for example 'C1'.
            decision: Either 'confirmed' or 'discarded'.
            reason: The user's reason, if given, or a short factual note.
        """
        cleaned_decision = str(decision or "").strip().lower()
        if cleaned_decision not in ("confirmed", "discarded"):
            raise ValueError("decision must be 'confirmed' or 'discarded'")
        candidate = _require_candidate(state, cut_id)
        cleaned_reason = _require_text(reason, "reason")
        candidate["status"] = cleaned_decision
        candidate["decision_reason"] = cleaned_reason
        state.finalized = False
        _persist_candidates(state)
        return (
            f"{cleaned_decision.title()} panels for {candidate['cut_id']} "
            f"({cleaned_reason})\n\n{_persisted_panels_table()}"
        )

    def create_panels(cut_id: str, panel_ranges: list[list[int]], reason: str) -> str:
        """Register a confirmed 6-panel grid that the user explicitly specified.

        WHEN TO USE:
        - Only when the user directly specifies all 6 panel ranges for a cut.

        WHEN NOT TO USE:
        - Never use it to confirm an existing agent proposal; use `decide_panels`.
        - Never use it without an explicit user request.

        Args:
            cut_id: Cut identifier from `cuts.json`, for example 'C1'.
            panel_ranges: List of 6 `[start_segment, end_segment]` pairs (P1 to P6).
            reason: The user's request, recorded verbatim.
        """
        cut = _require_cut(state, cut_id)
        existing = _find_candidate(state, cut["id"])
        if existing is not None and existing["status"] != "discarded":
            raise ValueError(
                f"panels for cut {cut['id']} already exist; use update_panel or decide_panels"
            )
        cleaned_reason = _require_text(reason, "reason")
        derived = _derive_panels(state, cut, panel_ranges)
        entry = {
            "cut_id": cut["id"],
            "start_segment": cut["start_segment"],
            "end_segment": cut["end_segment"],
            "start": cut["start"],
            "end": cut["end"],
            "title": cut["title"],
            "why": "",
            "panels": derived,
            "origin": "user",
            "status": "confirmed",
            "decision_reason": cleaned_reason,
        }
        if existing is not None:
            existing.update(entry)
        else:
            state.candidates.append(entry)
        state.finalized = False
        _persist_candidates(state)
        return (
            f"Created and confirmed 6 panels for {cut['id']} as requested: "
            f"{cleaned_reason}\n\n{_persisted_panels_table()}"
        )

    def finalize_panels() -> str:
        """Write `panels.json` from the panel sets the user confirmed.

        WHEN TO USE:
        - After the user agrees with the confirmed panel sets and they are ready
          for rendering.
        - Again, if the user changes the selection after a previous finalize.

        WHEN NOT TO USE:
        - Never finalize without at least one confirmed cut panel set.
        """
        confirmed = [c for c in state.candidates if c["status"] == "confirmed"]
        if not confirmed:
            raise ValueError("no confirmed panel sets to finalize")
        _persist_panels(state)
        state.finalized = True
        ids = ", ".join(c["cut_id"] for c in sorted(confirmed, key=lambda c: c["start_segment"]))
        return (
            f"Finalized panels for {len(confirmed)} cut(s): {ids}\n\n"
            f"{_persisted_panels_table()}\n\n{NEXT_STEP_AFTER_PANELS}"
        )

    tools: dict[str, Callable[..., str]] = {
        "propose_panels": propose_panels,
        "update_panel": update_panel,
        "decide_panels": decide_panels,
        "create_panels": create_panels,
        "finalize_panels": finalize_panels,
    }
    return tools, format_panels_context(state)


def build_panels_agent(
    transcript_path: str | Path,
    cuts_path: str | Path | None = None,
    candidates_path: str | Path | None = None,
    panels_path: str | Path | None = None,
    *,
    provider: str | None = None,
    model_id: str | None = None,
) -> Agent:
    """Build the Phase 9 Panels Agent for a single chat turn.

    Stateless by design: call this again on every user message. The tools reload
    the panel state from `panel_candidates.json` and `panels.json`, and the
    injected context reflects the current state of the run.
    """
    tools, context = build_panels_tools(
        transcript_path,
        cuts_path=cuts_path,
        candidates_path=candidates_path,
        panels_path=panels_path,
    )
    return Agent(
        name=PANELS_AGENT_NAME,
        role=PANELS_AGENT_ROLE,
        model=build_model(provider, model_id=model_id),
        instructions=PANELS_AGENT_INSTRUCTIONS,
        additional_context=context,
        tools=[
            tools["propose_panels"],
            tools["update_panel"],
            tools["decide_panels"],
            tools["create_panels"],
            tools["finalize_panels"],
        ],
        telemetry=False,
    )
