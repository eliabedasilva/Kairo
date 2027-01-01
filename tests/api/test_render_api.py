import io
import json
import os
import zipfile
from pathlib import Path

import kairo.api.routes.render as render_routes


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _panel(index: int) -> dict:
    return {
        "panel_index": index,
        "start_segment": index - 1,
        "end_segment": index - 1,
        "start": float(index),
        "end": float(index + 1),
        "text": f"line {index}",
    }


def _cut(cut_id: str = "C1", count: int = 6) -> dict:
    return {
        "cut_id": cut_id,
        "start_segment": 0,
        "end_segment": 5,
        "start": 0.0,
        "end": 6.0,
        "title": "The Setup",
        "panels": [_panel(i) for i in range(1, count + 1)],
    }


def _render_panel(index: int) -> dict:
    return {
        "panel_index": index,
        "start_segment": index - 1,
        "end_segment": index - 1,
        "start": float(index),
        "end": float(index + 1),
        "text": f"line {index}",
        "selected": 0,
        "selected_timestamp": 1.0,
        "candidates": [
            {
                "index": candidate,
                "timestamp": 1.0 + candidate,
                "score": 100.0 - candidate,
                "face_box": None,
                "crop_box": [0, 0, 10, 10],
                "fallback": True,
                "image": f"data/outputs/preview/{index}/p{index}_c{candidate}.png",
            }
            for candidate in range(3)
        ],
    }


def _render_cut(cut_id: str = "C1", output: str | None = None) -> dict:
    return {
        "cut_id": cut_id,
        "start_segment": 0,
        "end_segment": 5,
        "start": 0.0,
        "end": 6.0,
        "title": "The Setup",
        "output": output,
        "panels": [_render_panel(i) for i in range(1, 7)],
    }


def _write_video(api) -> None:
    api.paths.videos_dir.mkdir(parents=True, exist_ok=True)
    (api.paths.videos_dir / "current.mp4").write_bytes(b"video")


def _write_transcript(api) -> None:
    _write_json(
        api.paths.transcript,
        [{"start": 0.0, "end": 1.0, "text": "hello"}],
    )


def _write_panels(api, cuts: list[dict] | None = None) -> None:
    _write_json(api.paths.panels, cuts or [_cut()])


def _write_render(api, cuts: list[dict] | None = None) -> None:
    _write_json(api.paths.render, cuts or [_render_cut()])


def _write_output(api, cut_id: str) -> Path:
    target = api.paths.output_for(cut_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"png")
    return target


def test_render_state_returns_the_read_model(api):
    _write_panels(api)
    _write_render(api)

    response = api.client.get("/api/render")

    assert response.status_code == 200
    body = response.json()
    assert body["previews"] == {"exists": True, "outdated": False}
    assert body["cuts"][0]["status"] == "ready"
    assert body["cuts"][0]["panels"][0]["candidates"][0]["image"] == (
        "/api/render/cuts/C1/panels/1/candidates/0.png"
    )


def test_previews_status_is_idle_by_default(api):
    response = api.client.get("/api/render/previews/status")

    assert response.status_code == 200
    assert response.json() == {
        "active": False,
        "completed_panels": 0,
        "total_panels": 0,
        "started_at_ms": None,
    }


def test_previews_status_tracks_progress_and_clears_after_success(api, monkeypatch):
    _write_video(api)
    _write_transcript(api)
    _write_panels(api)
    observed: dict[str, object] = {}

    def fake_build(
        video,
        transcript,
        panels,
        render_path=None,
        *,
        output_dir=None,
        on_progress=None,
        **kwargs,
    ):
        assert on_progress is not None
        on_progress(1, 6)
        observed["mid"] = dict(api.app.state.preview_job)
        on_progress(2, 6)
        observed["later"] = dict(api.app.state.preview_job)
        _write_json(Path(render_path), [_render_cut()])
        return [_render_cut()]

    monkeypatch.setattr(render_routes, "build_preview", fake_build)

    response = api.client.post("/api/render/previews")

    assert response.status_code == 200
    mid = observed["mid"]
    assert isinstance(mid, dict)
    assert mid["active"] is True
    assert mid["completed_panels"] == 1
    assert mid["total_panels"] == 6
    assert isinstance(mid["started_at_ms"], int)
    later = observed["later"]
    assert isinstance(later, dict)
    assert later["completed_panels"] == 2
    assert api.client.get("/api/render/previews/status").json() == {
        "active": False,
        "completed_panels": 0,
        "total_panels": 0,
        "started_at_ms": None,
    }


def test_previews_requires_video_transcript_and_panels(api):
    assert api.client.post("/api/render/previews").json()["error"]["code"] == (
        "missing_video"
    )

    _write_video(api)
    assert api.client.post("/api/render/previews").json()["error"]["code"] == (
        "missing_transcript"
    )

    _write_transcript(api)
    assert api.client.post("/api/render/previews").json()["error"]["code"] == (
        "missing_panels"
    )


def test_previews_builds_the_artifact_with_the_fixed_paths(api, monkeypatch):
    _write_video(api)
    _write_transcript(api)
    _write_panels(api)
    calls = []

    def fake_build(
        video,
        transcript,
        panels,
        render_path=None,
        *,
        output_dir=None,
        **kwargs,
    ):
        calls.append(
            (
                Path(video),
                Path(transcript),
                Path(panels),
                Path(render_path),
                Path(output_dir),
            )
        )
        _write_json(Path(render_path), [_render_cut()])
        return [_render_cut()]

    monkeypatch.setattr(render_routes, "build_preview", fake_build)

    response = api.client.post("/api/render/previews")

    assert response.status_code == 200
    assert response.json()["previews"]["exists"] is True
    assert calls == [
        (
            api.paths.current_video,
            api.paths.transcript,
            api.paths.panels,
            api.paths.render,
            api.paths.preview_dir,
        )
    ]


def test_previews_maps_invalid_panels_and_missing_inputs(api, monkeypatch):
    _write_video(api)
    _write_transcript(api)
    _write_panels(api)

    def fail_value(*args, **kwargs):
        raise ValueError("bad panels")

    monkeypatch.setattr(render_routes, "build_preview", fail_value)
    response = api.client.post("/api/render/previews")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_panels"
    assert api.client.get("/api/render/previews/status").json()["active"] is False

    def fail_missing(*args, **kwargs):
        raise FileNotFoundError("gone")

    monkeypatch.setattr(render_routes, "build_preview", fail_missing)
    response = api.client.post("/api/render/previews")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_input"
    assert api.client.get("/api/render/previews/status").json()["active"] is False


def test_selection_persists_and_invalidates_the_output(api):
    _write_panels(api)
    _write_render(api, [_render_cut(output="data/outputs/C1.png")])
    output = _write_output(api, "C1")

    response = api.client.put(
        "/api/render/cuts/C1/panels/2/selection",
        json={"candidate_index": 2},
    )

    assert response.status_code == 200
    cut = response.json()["cuts"][0]
    assert cut["status"] == "ready"
    assert cut["output"] is None
    assert cut["panels"][1]["selected"] == 2
    assert not output.exists()
    saved = json.loads(api.paths.render.read_text(encoding="utf-8"))
    assert saved[0]["output"] is None
    assert saved[0]["panels"][1]["selected"] == 2


def test_selection_rejects_unknown_targets_and_bad_indexes(api):
    response = api.client.put(
        "/api/render/cuts/C1/panels/1/selection",
        json={"candidate_index": 0},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_preview"

    _write_panels(api)
    _write_render(api)
    response = api.client.put(
        "/api/render/cuts/C9/panels/1/selection",
        json={"candidate_index": 0},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_cut"

    response = api.client.put(
        "/api/render/cuts/C1/panels/9/selection",
        json={"candidate_index": 0},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_panel"

    for value in (3, -1):
        response = api.client.put(
            "/api/render/cuts/C1/panels/1/selection",
            json={"candidate_index": value},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_candidate"

    response = api.client.put(
        "/api/render/cuts/C1/panels/1/selection",
        json={"candidate_index": 0, "extra": True},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_final_render_uses_the_selected_timestamp(api, monkeypatch):
    _write_video(api)
    _write_panels(api)
    _write_render(api)
    calls = []

    def fake_render(video, render_path, cut_id, *, output_dir=None, **kwargs):
        calls.append((Path(video), Path(render_path), cut_id, Path(output_dir)))
        target = Path(output_dir) / f"{cut_id}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"png")
        artifact = json.loads(Path(render_path).read_text(encoding="utf-8"))
        artifact[0]["output"] = f"data/outputs/{cut_id}.png"
        _write_json(Path(render_path), artifact)
        return target

    monkeypatch.setattr(render_routes, "render_cut", fake_render)

    response = api.client.post("/api/render/cuts/C1/render")

    assert response.status_code == 200
    cut = response.json()["cuts"][0]
    assert cut["status"] == "rendered"
    assert cut["output"] == "/api/render/cuts/C1/image"
    assert cut["download"] == "/api/render/cuts/C1/download"
    assert calls == [
        (
            api.paths.current_video,
            api.paths.render,
            "C1",
            api.paths.outputs_dir,
        )
    ]


def test_final_render_requires_video_preview_and_fresh_panels(api):
    _write_panels(api)
    _write_render(api)
    assert api.client.post("/api/render/cuts/C1/render").json()["error"][
        "code"
    ] == "missing_video"

    _write_video(api)
    api.paths.render.unlink()
    assert api.client.post("/api/render/cuts/C1/render").json()["error"][
        "code"
    ] == "missing_preview"

    _write_render(api)
    os.utime(api.paths.render, ns=(1_000_000_000, 1_000_000_000))
    os.utime(api.paths.panels, ns=(2_000_000_000, 2_000_000_000))
    response = api.client.post("/api/render/cuts/C1/render")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "previews_outdated"


def test_final_render_rejects_unknown_incomplete_and_unpreviewed_cuts(api):
    _write_video(api)
    _write_panels(api, [_cut("C1"), _cut("C2", count=5)])
    _write_render(api, [_render_cut("C1")])

    response = api.client.post("/api/render/cuts/C9/render")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_cut"

    response = api.client.post("/api/render/cuts/C2/render")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_panels"

    _write_panels(api, [_cut("C1"), _cut("C3")])
    _write_render(api, [_render_cut("C1")])
    response = api.client.post("/api/render/cuts/C3/render")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_preview"


def test_final_render_maps_core_errors(api, monkeypatch):
    _write_video(api)
    _write_panels(api)
    _write_render(api)

    def fail_value(*args, **kwargs):
        raise ValueError("bad state")

    monkeypatch.setattr(render_routes, "render_cut", fail_value)
    response = api.client.post("/api/render/cuts/C1/render")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_preview"

    def fail_runtime(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(render_routes, "render_cut", fail_runtime)
    response = api.client.post("/api/render/cuts/C1/render")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"


def test_candidate_images_are_served_without_cache(api):
    image = api.paths.preview_image("C1", 1, 0)
    image.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"png")

    response = api.client.get(
        "/api/render/cuts/C1/panels/1/candidates/0.png"
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"


def test_candidate_image_rejects_bad_targets(api):
    response = api.client.get(
        "/api/render/cuts/C1/panels/1/candidates/0.png"
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "missing_candidate"

    response = api.client.get(
        "/api/render/cuts/C1/panels/0/candidates/0.png"
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_panel"

    response = api.client.get(
        "/api/render/cuts/C1/panels/1/candidates/-1.png"
    )
    assert response.status_code == 404


def test_final_image_and_download_require_an_output(api):
    _write_panels(api)
    _write_render(api, [_render_cut(output="data/outputs/C1.png")])
    assert api.client.get("/api/render/cuts/C1/image").status_code == 409

    _write_output(api, "C1")
    response = api.client.get("/api/render/cuts/C1/image")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"

    response = api.client.get("/api/render/cuts/C1/download")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]

    _write_render(api, [_render_cut()])
    response = api.client.get("/api/render/cuts/C1/image")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "missing_output"


def test_download_returns_a_png_for_one_cut_and_a_zip_for_many(api):
    _write_panels(api, [_cut("C1"), _cut("C2")])
    _write_render(
        api,
        [
            _render_cut("C1", output="data/outputs/C1.png"),
            _render_cut("C2", output="data/outputs/C2.png"),
        ],
    )
    _write_output(api, "C1")
    _write_output(api, "C2")

    response = api.client.get("/api/render/download?cut_ids=C1")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"

    response = api.client.get("/api/render/download?cut_ids=C1,C2")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == ["C1.png", "C2.png"]

    response = api.client.get("/api/render/download?cut_ids=C1,C9")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_cut"

    response = api.client.get("/api/render/download?cut_ids=,")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_download"
