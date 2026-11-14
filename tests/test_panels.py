import json
from types import SimpleNamespace

import pytest

import kairo.retry as rmod
from kairo.panels import build_panels, load_panels, save_panels

TRANSCRIPT = [
    {"start": 0.0, "end": 2.0, "text": "Last week my boss called me into his office."},
    {"start": 2.0, "end": 4.0, "text": "I was sure I was getting fired for real now."},
    {"start": 4.0, "end": 6.0, "text": "Turns out he wanted to promote me instead."},
    {"start": 6.0, "end": 8.0, "text": "But there was a catch attached to it."},
    {"start": 8.0, "end": 10.0, "text": "The new role was in another country far away."},
    {"start": 10.0, "end": 12.0, "text": "I had three days to decide everything quickly."},
    {"start": 12.0, "end": 14.0, "text": "And I said yes before he finished the sentence."},
]


def _cut():
    return {
        "id": "C1",
        "sources": ["M1"],
        "start_segment": 0,
        "end_segment": 6,
        "reason": "arco",
        "start": 0.0,
        "end": 14.0,
        "duration": 14.0,
        "text": "full",
    }


def _raw_panels(ranges=((0, 0), (1, 1), (2, 2), (3, 3), (4, 5), (6, 6)), speakers=None):
    if speakers is None:
        speakers = {0: "A", 1: "A", 2: "B", 3: "A", 4: "B", 5: "B", 6: "B"}
    return {
        "turns": [
            {"segment": i, "speaker": speakers[i], "act": "fala"} for i in sorted(speakers)
        ],
        "panels": [{"start_segment": s, "end_segment": e} for s, e in ranges],
    }


class _FakeAgent:
    def __init__(self, raw):
        self._raw = raw

    def run(self, _payload):
        return SimpleNamespace(content=self._raw)


def test_build_panels_derives_and_accumulates(tmp_path):
    out = tmp_path / "panels.json"
    entry = build_panels(_cut(), TRANSCRIPT, agent=_FakeAgent(_raw_panels()), output_path=out)
    assert entry["cut_id"] == "C1"
    assert len(entry["panels"]) == 6
    first = entry["panels"][0]
    assert first["start"] == 0.0 and first["end"] == 2.0
    assert first["words"] == 9
    assert all("text" in panel for panel in entry["panels"])
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["C1"] == entry


def test_build_panels_accumulates_without_overwriting(tmp_path):
    out = tmp_path / "panels.json"
    out.write_text(json.dumps({"C9": {"cut_id": "C9", "panels": []}}), encoding="utf-8")
    build_panels(_cut(), TRANSCRIPT, agent=_FakeAgent(_raw_panels()), output_path=out)
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert set(saved) == {"C9", "C1"}


def test_build_panels_rejects_count(tmp_path):
    raw = _raw_panels(ranges=((0, 1),))
    raw["turns"] = [
        {"segment": i, "speaker": "A", "act": "fala"} for i in range(7)
    ]
    with pytest.raises(ValueError):
        build_panels(_cut(), TRANSCRIPT, agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_build_panels_rejects_overlap(tmp_path):
    ranges = ((0, 1), (1, 2), (3, 3), (4, 4), (5, 5), (6, 6))
    with pytest.raises(ValueError):
        build_panels(
            _cut(), TRANSCRIPT, agent=_FakeAgent(_raw_panels(ranges)), output_path=tmp_path / "x.json"
        )


def test_build_panels_rejects_out_of_cut(tmp_path):
    narrow = dict(_cut(), start_segment=0, end_segment=2)
    with pytest.raises(ValueError):
        build_panels(narrow, TRANSCRIPT, agent=_FakeAgent(_raw_panels()), output_path=tmp_path / "x.json")


def test_build_panels_rejects_long_panel(tmp_path, monkeypatch):
    import kairo.panels as pmod

    monkeypatch.setattr(pmod, "DEFAULT_MAX_PANEL_WORDS", 5)
    with pytest.raises(ValueError):
        build_panels(_cut(), TRANSCRIPT, agent=_FakeAgent(_raw_panels()), output_path=tmp_path / "x.json")


def test_build_panels_rejects_speaker_mix(tmp_path):
    speakers = {0: "A", 1: "A", 2: "B", 3: "A", 4: "A", 5: "B", 6: "B"}
    with pytest.raises(ValueError):
        build_panels(
            _cut(), TRANSCRIPT, agent=_FakeAgent(_raw_panels(speakers=speakers)), output_path=tmp_path / "x.json"
        )


def test_build_panels_rejects_incomplete_turns(tmp_path):
    speakers = {0: "A", 1: "A", 2: "B", 3: "A", 4: "B", 5: "B"}
    with pytest.raises(ValueError):
        build_panels(
            _cut(), TRANSCRIPT, agent=_FakeAgent(_raw_panels(speakers=speakers)), output_path=tmp_path / "x.json"
        )


def test_build_panels_rejects_empty_and_garbage(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod.time, "sleep", lambda _s: None)
    with pytest.raises(ValueError):
        build_panels({}, TRANSCRIPT, agent=_FakeAgent(_raw_panels()), output_path=tmp_path / "x.json")
    with pytest.raises(RuntimeError):
        build_panels(_cut(), TRANSCRIPT, agent=_FakeAgent(None), output_path=tmp_path / "x.json")


def test_load_panels_missing_and_invalid(tmp_path):
    assert load_panels(tmp_path / "nope.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("[]", encoding="utf-8")
    with pytest.raises(TypeError):
        load_panels(bad)
    with pytest.raises(TypeError):
        save_panels([], tmp_path / "x.json")
