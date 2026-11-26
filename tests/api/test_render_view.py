import json
import os
from pathlib import Path

from kairo.api.render_view import build_render_state
from kairo.api.schemas import RenderStateResponse
from kairo.run.paths import RunPaths


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _panel(index: int, **overrides) -> dict:
    panel = {
        "panel_index": index,
        "start_segment": index - 1,
        "end_segment": index - 1,
        "start": float(index),
        "end": float(index + 1),
        "text": f"line {index}",
    }
    panel.update(overrides)
    return panel


def _cut(cut_id: str = "C1", panels: list[dict] | None = None) -> dict:
    return {
        "cut_id": cut_id,
        "start_segment": 0,
        "end_segment": 5,
        "start": 0.0,
        "end": 6.0,
        "title": "The Setup",
        "panels": panels if panels is not None else [_panel(i) for i in range(1, 7)],
    }


def _render_panel(index: int, selected: int = 0) -> dict:
    return {
        "panel_index": index,
        "start_segment": index - 1,
        "end_segment": index - 1,
        "start": float(index),
        "end": float(index + 1),
        "text": f"line {index}",
        "selected": selected,
        "selected_timestamp": 1.0,
        "candidates": [
            {
                "index": candidate,
                "timestamp": 1.0 + candidate,
                "score": 100.0 - candidate,
                "face_box": None,
                "crop_box": [0, 0, 10, 10],
                "fallback": True,
                "image": f"data/outputs/preview/C1/p{index}_c{candidate}.png",
            }
            for candidate in range(3)
        ],
    }


def _render_cut(
    cut_id: str = "C1",
    *,
    output: str | None = None,
    panels: list[dict] | None = None,
) -> dict:
    return {
        "cut_id": cut_id,
        "start_segment": 0,
        "end_segment": 5,
        "start": 0.0,
        "end": 6.0,
        "title": "The Setup",
        "output": output,
        "panels": panels
        if panels is not None
        else [_render_panel(i) for i in range(1, 7)],
    }


def test_empty_run_reports_no_artifacts(tmp_path: Path):
    state = build_render_state(RunPaths(root=tmp_path))

    assert state == {
        "previews": {"exists": False, "outdated": False},
        "panels": {"exists": False},
        "video": {"exists": False},
        "transcript": {"exists": False},
        "cuts": [],
    }


def test_panels_without_preview_list_plain_panels(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(paths.panels, [_cut()])

    state = build_render_state(paths)

    assert state["panels"] == {"exists": True}
    assert state["previews"] == {"exists": False, "outdated": False}
    cut = state["cuts"][0]
    assert cut["status"] == "no_preview"
    assert cut["title"] == "The Setup"
    assert cut["start"] == 0.0
    assert cut["output"] is None
    assert [panel["panel_index"] for panel in cut["panels"]] == [1, 2, 3, 4, 5, 6]
    assert cut["panels"][0]["selected"] is None
    assert cut["panels"][0]["candidates"] == []


def test_render_artifact_exposes_candidates_and_selection(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(paths.panels, [_cut()])
    _write_json(paths.render, [_render_cut()])

    state = build_render_state(paths)

    assert state["previews"] == {"exists": True, "outdated": False}
    cut = state["cuts"][0]
    assert cut["status"] == "ready"
    assert cut["output"] is None
    assert cut["download"] is None
    assert cut["panels"][1]["selected"] == 0
    assert cut["panels"][1]["candidates"][2] == {
        "index": 2,
        "timestamp": 3.0,
        "score": 98.0,
        "image": "/api/render/cuts/C1/panels/2/candidates/2.png",
    }


def test_existing_output_marks_the_cut_rendered(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    output = paths.output_for("C1")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"png")
    _write_json(paths.panels, [_cut()])
    _write_json(paths.render, [_render_cut(output="data/outputs/C1.png")])

    cut = build_render_state(paths)["cuts"][0]

    assert cut["status"] == "rendered"
    assert cut["output"] == "/api/render/cuts/C1/image"
    assert cut["download"] == "/api/render/cuts/C1/download"


def test_output_reference_without_the_png_stays_ready(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(paths.panels, [_cut()])
    _write_json(paths.render, [_render_cut(output="data/outputs/C1.png")])

    cut = build_render_state(paths)["cuts"][0]

    assert cut["status"] == "ready"
    assert cut["output"] is None


def test_panels_newer_than_render_marks_previews_outdated(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(paths.render, [_render_cut()])
    _write_json(paths.panels, [_cut()])

    os.utime(paths.render, ns=(1_000_000_000, 1_000_000_000))
    os.utime(paths.panels, ns=(2_000_000_000, 2_000_000_000))
    assert build_render_state(paths)["previews"]["outdated"] is True

    os.utime(paths.panels, ns=(3_000_000_000, 3_000_000_000))
    os.utime(paths.render, ns=(4_000_000_000, 4_000_000_000))
    assert build_render_state(paths)["previews"]["outdated"] is False


def test_incomplete_cut_is_flagged_without_hiding_other_cuts(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(
        paths.panels,
        [
            _cut(panels=[_panel(i) for i in range(1, 6)]),
            _cut("C2"),
        ],
    )

    cuts = build_render_state(paths)["cuts"]

    assert [cut["cut_id"] for cut in cuts] == ["C1", "C2"]
    assert cuts[0] == {
        "cut_id": "C1",
        "title": "The Setup",
        "start": None,
        "end": None,
        "status": "incomplete",
        "detail": "expected 6 panels",
        "output": None,
        "download": None,
        "panels": [],
    }
    assert cuts[1]["status"] == "no_preview"


def test_invalid_render_entry_falls_back_to_no_preview(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    panels = [_render_panel(i) for i in range(1, 7)]
    panels[2]["candidates"] = []
    _write_json(paths.panels, [_cut()])
    _write_json(paths.render, [_render_cut(panels=panels)])

    cut = build_render_state(paths)["cuts"][0]

    assert cut["status"] == "no_preview"
    assert cut["panels"][2]["candidates"] == []


def test_cut_urls_encode_the_cut_id(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(paths.panels, [_cut("C 1")])
    _write_json(paths.render, [_render_cut("C 1")])

    cut = build_render_state(paths)["cuts"][0]

    assert (
        cut["panels"][0]["candidates"][0]["image"]
        == "/api/render/cuts/C%201/panels/1/candidates/0.png"
    )


def test_read_model_matches_the_response_schema(tmp_path: Path):
    paths = RunPaths(root=tmp_path)
    _write_json(
        paths.panels,
        [
            _cut(),
            _cut("C2", panels=[_panel(i) for i in range(1, 6)]),
        ],
    )
    _write_json(paths.render, [_render_cut()])

    parsed = RenderStateResponse.model_validate(build_render_state(paths))

    assert [cut.status for cut in parsed.cuts] == ["ready", "incomplete"]
