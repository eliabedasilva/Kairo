from pathlib import Path

from PIL import Image

import kairo.frames as frames_mod
import kairo.pipeline as pmod
import kairo.render as render_mod
from kairo.pipeline import _select, run


def _subs(start=0.0):
    texts = [
        "one two three four five six",
        "seven eight nine ten eleven twelve",
        "alpha beta gamma delta epsilon zeta",
        "this is not meth my friend",
        "what the fuck is happening here",
        "money up front now please sir",
    ]
    return [{"text": t, "start": start + i, "end": start + i + 1.0} for i, t in enumerate(texts)]


def _rank():
    return {
        "ranked_ids": [2, 1],
        "winner_id": 2,
        "reason": "x",
        "subtitles": _subs(10.0),
        "details": [
            {"id": 2, "reason": "best", "subtitles": _subs(10.0)},
            {"id": 1, "reason": "second", "subtitles": _subs(0.0)},
        ],
    }


def test_select_winner_id_all():
    r = _rank()
    assert [d["id"] for d in _select(r, "winner")] == [2]
    assert [d["id"] for d in _select(r, 1)] == [1]
    assert [d["id"] for d in _select(r, "all")] == [2, 1]


def test_run_uses_fakes(tmp_path, monkeypatch):
    monkeypatch.setattr(pmod, "transcribe", lambda v, **k: [{"start": 0.0, "end": 1.0, "text": "t"}])
    monkeypatch.setattr(pmod, "find_cuts", lambda t, provider="ollama", **k: [{"id": 2, "start": 0, "end": 6, "text": "t", "reason": "r"}])
    monkeypatch.setattr(pmod, "rank_cuts", lambda c, t, provider="ollama", **k: _rank())
    monkeypatch.setattr(frames_mod, "extract_best_frame", lambda v, s, e, **k: Image.new("RGB", (200, 200), (9, 9, 9)))
    monkeypatch.setattr(render_mod, "render_grid", lambda f, s, **k: Image.new("RGB", (1080, 1620), (1, 2, 3)))
    out = tmp_path / "kairo.png"
    paths = run("fake.mp4", output=out, cut="winner")
    assert paths == [str(out)]
    assert Path(paths[0]).exists()
    paths_all = run("fake.mp4", output=out, cut="all")
    assert len(paths_all) == 2
