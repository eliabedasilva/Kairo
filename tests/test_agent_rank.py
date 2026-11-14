import json
from types import SimpleNamespace

import pytest

from kairo.agent_rank import rank_cuts, save_rank


def _cuts():
    return [
        {"id": "C1", "start": 0.0, "end": 21.0, "text": "demanda e justificativa", "reason": "arco"},
        {"id": "C2", "start": 68.0, "end": 92.0, "text": "revelacao e reacao", "reason": "twist"},
        {"id": "C3", "start": 115.0, "end": 160.0, "text": "acordo final", "reason": "fechamento"},
    ]


def _raw_rank(order=("C2", "C1", "C3")):
    return {
        "ranking": [
            {"id": cut_id, "rank": rank, "reason": f"motivo {cut_id}"}
            for rank, cut_id in enumerate(order, start=1)
        ],
        "winner_id": order[0],
    }


class _FakeAgent:
    def __init__(self, raw):
        self._raw = raw

    def run(self, _payload):
        return SimpleNamespace(content=self._raw)


def test_rank_cuts_orders_and_persists(tmp_path):
    out = tmp_path / "rank.json"
    final = rank_cuts(_cuts(), agent=_FakeAgent(_raw_rank()), output_path=out)
    assert final["winner_id"] == "C2"
    assert [item["rank"] for item in final["ranking"]] == [1, 2, 3]
    assert json.loads(out.read_text(encoding="utf-8")) == final


def test_rank_cuts_single_cut(tmp_path):
    out = tmp_path / "rank.json"
    raw = {"ranking": [{"id": "C1", "rank": 1, "reason": "unico"}], "winner_id": "C1"}
    final = rank_cuts(_cuts()[:1], agent=_FakeAgent(raw), output_path=out)
    assert final["winner_id"] == "C1"


def test_save_rank_rejects_invalid(tmp_path):
    with pytest.raises(ValueError):
        save_rank({"ranking": []}, tmp_path / "x.json")
    with pytest.raises(ValueError):
        save_rank({"ranking": [{"id": "C1", "rank": 1, "reason": "x"}]}, tmp_path / "x.json")


def test_rank_cuts_rejects_partial_coverage(tmp_path):
    raw = {"ranking": [{"id": "C1", "rank": 1, "reason": "x"}], "winner_id": "C1"}
    with pytest.raises(ValueError):
        rank_cuts(_cuts(), agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_rank_cuts_rejects_bad_order(tmp_path):
    raw = {
        "ranking": [
            {"id": "C1", "rank": 1, "reason": "x"},
            {"id": "C2", "rank": 1, "reason": "y"},
            {"id": "C3", "rank": 3, "reason": "z"},
        ],
        "winner_id": "C1",
    }
    with pytest.raises(ValueError):
        rank_cuts(_cuts(), agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_rank_cuts_rejects_winner_not_first(tmp_path):
    raw = {
        "ranking": [
            {"id": "C1", "rank": 2, "reason": "x"},
            {"id": "C2", "rank": 1, "reason": "y"},
            {"id": "C3", "rank": 3, "reason": "z"},
        ],
        "winner_id": "C1",
    }
    with pytest.raises(ValueError):
        rank_cuts(_cuts(), agent=_FakeAgent(raw), output_path=tmp_path / "x.json")


def test_rank_cuts_rejects_empty_and_garbage(tmp_path):
    with pytest.raises(ValueError):
        rank_cuts([], agent=_FakeAgent(_raw_rank()), output_path=tmp_path / "x.json")
    with pytest.raises(RuntimeError):
        rank_cuts(_cuts(), agent=_FakeAgent(None), output_path=tmp_path / "x.json")
