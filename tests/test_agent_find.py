import json

import pytest

import kairo.agent_find as fmod
from kairo.agent_find import find_cuts, save_cuts


class _FakeAgent:
    def __init__(self, cuts):
        self._cuts = cuts

    def invoke(self, _payload):
        return {"cuts": self._cuts}


FAKE_CUTS = [
    {"id": "CUT-A", "start": 2.0, "end": 21.0, "text": "cobranca 50k", "reason": "setup completo"},
    {"id": "CUT-B", "start": 49.0, "end": 83.0, "text": "this is not meth", "reason": "twist completo"},
]


def test_save_cuts_writes_json(tmp_path):
    out = tmp_path / "cuts.json"
    path = save_cuts(FAKE_CUTS, out)
    assert path == str(out)
    assert json.loads(out.read_text(encoding="utf-8")) == FAKE_CUTS


def test_save_cuts_rejects_invalid(tmp_path):
    with pytest.raises(ValueError):
        save_cuts([], tmp_path / "x.json")
    with pytest.raises(ValueError):
        save_cuts([{"id": "bad"}], tmp_path / "x.json")


def test_find_cuts_uses_agent_and_persists(tmp_path):
    out = tmp_path / "cuts.json"
    cuts = find_cuts(
        [{"start": 0.0, "end": 2.0, "text": "hi"}],
        agent=_FakeAgent(FAKE_CUTS),
        output_path=out,
    )
    assert cuts == FAKE_CUTS
    assert json.loads(out.read_text(encoding="utf-8")) == FAKE_CUTS


def test_find_cuts_rejects_empty_transcript(tmp_path):
    with pytest.raises(ValueError):
        find_cuts([], agent=_FakeAgent(FAKE_CUTS), output_path=tmp_path / "x.json")


def test_build_model_unknown_provider():
    with pytest.raises(ValueError):
        fmod._build_model("invalido")
