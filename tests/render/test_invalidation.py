import json
import os
from pathlib import Path

from kairo.agents.agent_find import build_find_tools
from kairo.agents.agent_panels import build_panels_tools
from kairo.api.render_view import build_render_state
from kairo.render.invalidation import (
    DownstreamPaths,
    downstream_paths_for_transcript,
    invalidate_cut_downstream,
    invalidate_panels_downstream,
)
from kairo.run.paths import RunPaths
from kairo.run.state import load_run_state


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_transcript(paths: RunPaths, count: int = 8) -> None:
    segments = [
        {
            "start": float(i) * 2.0,
            "end": float(i) * 2.0 + 2.0,
            "text": f"short line number {i} here",
        }
        for i in range(count)
    ]
    _write_json(paths.transcript, segments)


def _seed_two_cuts_and_panels(paths: RunPaths) -> None:
    _write_transcript(paths)
    find_tools, _ = build_find_tools(paths.transcript)
    find_tools["write_cut"](
        0, 7, "First", "short line number 0 here", "arc one", "confirmed", "approved", [0, 7]
    )
    find_tools["write_cut"](
        1, 7, "Second", "short line number 1 here", "arc two", "confirmed", "approved", [1, 7]
    )
    panel_tools, _ = build_panels_tools(paths.transcript)
    panel_tools["write_panels"](
        "C1",
        [[0, 0], [1, 1], [2, 2], [3, 3], [4, 4], [5, 6]],
        "confirmed",
        "approved C1",
        "six beats",
    )
    panel_tools["write_panels"](
        "C2",
        [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 7]],
        "confirmed",
        "approved C2",
        "six beats",
    )


def _render_entry(panel_entry: dict, output: str | None = None) -> dict:
    panels = []
    for panel in panel_entry["panels"]:
        panels.append(
            {
                **panel,
                "selected": 0,
                "selected_timestamp": float(panel["start"]) + 0.5,
                "candidates": [
                    {
                        "index": 0,
                        "timestamp": float(panel["start"]) + 0.5,
                        "score": 100.0,
                        "face_box": None,
                        "crop_box": [0, 0, 10, 10],
                        "fallback": True,
                        "image": (
                            f"data/outputs/preview/{panel_entry['cut_id']}/"
                            f"p{panel['panel_index']}_c0.png"
                        ),
                    }
                ],
            }
        )
    return {
        "cut_id": panel_entry["cut_id"],
        "start_segment": panel_entry["start_segment"],
        "end_segment": panel_entry["end_segment"],
        "start": panel_entry["start"],
        "end": panel_entry["end"],
        "title": panel_entry["title"],
        "output": output,
        "panels": panels,
    }


def _seed_render_and_images(paths: RunPaths) -> None:
    panel_entries = _load(paths.panels)
    _write_json(
        paths.render,
        [
            _render_entry(panel_entry, output=f"data/outputs/{panel_entry['cut_id']}.png")
            for panel_entry in panel_entries
        ],
    )
    for cut_id in ("C1", "C2"):
        preview = paths.preview_image(cut_id, 1, 0)
        preview.parent.mkdir(parents=True, exist_ok=True)
        preview.write_bytes(b"png")
        paths.output_for(cut_id).parent.mkdir(parents=True, exist_ok=True)
        paths.output_for(cut_id).write_bytes(b"png")
    # Ensure the freshly written render artifact is not older than panels.json.
    os.utime(paths.render, None)


def test_downstream_paths_follow_production_layout(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    resolved = downstream_paths_for_transcript(paths.transcript)
    assert resolved.panel_candidates == paths.panel_candidates
    assert resolved.panels == paths.panels
    assert resolved.render == paths.render
    assert resolved.preview_dir == paths.preview_dir
    assert resolved.outputs_dir == paths.outputs_dir


def test_editing_and_deleting_confirmed_cuts_invalidates_only_affected_downstream(
    tmp_path: Path,
):
    paths = RunPaths(root=tmp_path)
    _seed_two_cuts_and_panels(paths)
    _seed_render_and_images(paths)
    assert build_render_state(paths)["previews"] == {"exists": True, "outdated": False}
    assert [cut["cut_id"] for cut in _load(paths.panels)] == ["C1", "C2"]

    find_tools, _ = build_find_tools(paths.transcript)
    find_tools["edit_cut"](
        "C1",
        "user widened confirmed cut",
        start_segment=0,
        end_segment=6,
    )

    assert [c["id"] for c in _load(paths.candidates)] == ["C1", "C2"]
    assert _load(paths.cuts)[0]["end_segment"] == 6
    assert [c["cut_id"] for c in _load(paths.panel_candidates)] == ["C2"]
    assert [p["cut_id"] for p in _load(paths.panels)] == ["C2"]
    assert [r["cut_id"] for r in _load(paths.render)] == ["C2"]
    assert not paths.preview_cut_dir("C1").exists()
    assert paths.preview_cut_dir("C2").is_dir()
    assert not paths.output_for("C1").exists()
    assert paths.output_for("C2").is_file()

    find_tools["delete_cut"]("C2", "user removed confirmed cut")
    assert [c["id"] for c in _load(paths.candidates)] == ["C1"]
    assert [cut["id"] for cut in _load(paths.cuts)] == ["C1"]
    assert _load(paths.panel_candidates) == []
    assert _load(paths.panels) == []
    assert _load(paths.render) == []
    assert not paths.preview_cut_dir("C2").exists()
    assert not paths.output_for("C2").exists()


def test_panel_edit_and_delete_on_confirmed_grid_marks_previews_outdated_and_removes_outputs(
    tmp_path: Path,
):
    paths = RunPaths(root=tmp_path)
    _seed_two_cuts_and_panels(paths)
    _seed_render_and_images(paths)
    before = build_render_state(paths)
    assert before["previews"] == {"exists": True, "outdated": False}
    assert [cut["status"] for cut in before["cuts"]] == ["rendered", "rendered"]

    panel_tools, _ = build_panels_tools(paths.transcript)
    panel_tools["edit_panel"](
        "C1",
        6,
        "user adjusted confirmed panel",
        start_segment=6,
        end_segment=7,
    )

    assert _load(paths.panels)[0]["panels"][5]["end_segment"] == 7
    assert [r["cut_id"] for r in _load(paths.render)] == ["C2"]
    assert not paths.preview_cut_dir("C1").exists()
    assert paths.preview_cut_dir("C2").is_dir()
    assert not paths.output_for("C1").exists()
    assert paths.output_for("C2").is_file()
    after = build_render_state(paths)
    assert after["previews"] == {"exists": True, "outdated": True}
    statuses = {cut["cut_id"]: cut["status"] for cut in after["cuts"]}
    assert statuses == {"C1": "no_preview", "C2": "rendered"}
    run_state = load_run_state(paths)
    assert run_state["panels"]["finalized"] == 2
    assert run_state["render"]["previews"] == 1
    assert run_state["render"]["outputs"] == ["data/outputs/C2.png"]
    # A newly written render artifact is newer than panels without future timestamps.
    _write_json(paths.render, [])
    assert paths.render.stat().st_mtime_ns > paths.panels.stat().st_mtime_ns
    assert build_render_state(paths)["previews"]["outdated"] is False

    panel_tools["delete_panels"]("C2", "user removed confirmed panels")
    assert [c["cut_id"] for c in _load(paths.panel_candidates)] == ["C1"]
    assert [p["cut_id"] for p in _load(paths.panels)] == ["C1"]
    assert _load(paths.render) == []
    assert not paths.preview_cut_dir("C2").exists()
    assert not paths.output_for("C2").exists()
    assert build_render_state(paths)["previews"]["outdated"] is True
    after_delete = load_run_state(paths)
    assert after_delete["panels"]["finalized"] == 1
    assert after_delete["render"]["previews"] == 0
    assert after_delete["render"]["outputs"] == []


def test_invalidation_preserves_recorded_output_outside_outputs_dir(tmp_path: Path):
    downstream = DownstreamPaths(
        panel_candidates=tmp_path / "panel_candidates.json",
        panels=tmp_path / "panels.json",
        render=tmp_path / "outputs" / "render.json",
        preview_dir=tmp_path / "outputs" / "preview",
        outputs_dir=tmp_path / "outputs",
    )
    outside = tmp_path / "elsewhere" / "C1.png"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"png")
    _write_json(
        downstream.render,
        [{"cut_id": "C1", "output": str(outside)}],
    )
    _write_json(downstream.panels, [{"cut_id": "C1"}])
    _write_json(
        downstream.panel_candidates,
        [{"cut_id": "C1"}, {"cut_id": "C2"}],
    )

    invalidate_cut_downstream(downstream, "C1")

    assert outside.is_file()
    assert [item["cut_id"] for item in _load(downstream.panel_candidates)] == ["C2"]
    assert _load(downstream.panels) == []
    assert _load(downstream.render) == []


def test_invalid_cut_id_is_ignored_and_panel_invalidation_with_no_ids_is_noop(
    tmp_path: Path,
):
    paths = RunPaths(root=tmp_path)
    downstream = downstream_paths_for_transcript(paths.transcript)
    _write_json(downstream.panels, [{"cut_id": "C1"}])
    assert invalidate_cut_downstream(downstream, "../escape") == []
    assert invalidate_panels_downstream(downstream, []) == []
    assert _load(downstream.panels) == [{"cut_id": "C1"}]
