"""Rank agent: final cuts -> ordered ranking with a suggested winner."""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from kairo.providers import build_model
from kairo.retry import run_with_retry

INSTRUCTIONS = [
    "Você é o agente rank do Kairo. Sua única tarefa é ordenar cortes prontos por qualidade.",
    "Você recebe cortes finais com id, tempos, texto e motivo. Não crie, altere ou rejeite cortes.",
    "Ordene todos os cortes de entrada exatamente uma vez, do melhor (rank 1) ao pior.",
    "Critérios: arco completo (setup + virada + payoff), gancho na primeira fala, fechamento na última, autossuficiência.",
    "O winner_id deve ser o corte de rank 1; é só uma sugestão inicial, o usuário pode escolher qualquer um.",
    "Escreva reasons em português, uma frase por corte.",
    "Responda apenas com o JSON do schema solicitado.",
]


class RankedCut(BaseModel):
    id: str = Field(description="ID do corte")
    rank: int = Field(description="Posição no ranking, 1 é o melhor")
    reason: str = Field(description="Por que este corte está nesta posição, em português")


class RankResult(BaseModel):
    ranking: list[RankedCut] = Field(description="Todos os cortes de entrada ordenados")
    winner_id: str = Field(description="ID do melhor corte (rank 1)")


def _format_rank_input(cuts: list[dict]) -> str:
    lines = ["CORTES FINAIS:"]
    for cut in cuts:
        lines.append(
            f"- id={cut['id']} [{cut['start']:.1f}-{cut['end']:.1f}s]: "
            f"{cut['text']} (motivo: {cut.get('reason', '')})"
        )
    return "\n".join(lines)


def _build_rank_agent(provider: str = "ollama", model_id: str | None = None):
    from agno.agent import Agent

    return Agent(
        model=build_model(provider, model_id=model_id),
        instructions=INSTRUCTIONS,
        output_schema=RankResult,
        use_json_mode=True,
        telemetry=False,
    )


def _loads_json(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    return json.loads(text)


def _extract_rank(result) -> dict | None:
    content = getattr(result, "content", result)
    if isinstance(content, RankResult):
        return content.model_dump()
    if isinstance(content, dict):
        if isinstance(content.get("ranking"), list) and "winner_id" in content:
            return content
        return None
    if isinstance(content, str):
        try:
            return _extract_rank(_loads_json(content))
        except ValueError:
            return None
    return None


def _validate_ranking(ranking: list[dict], winner_id, cuts: list[dict]) -> None:
    ids = [cut["id"] for cut in cuts]
    ranked_ids = [item.get("id") for item in ranking]
    if sorted(map(str, ranked_ids)) != sorted(map(str, ids)) or len(set(map(str, ranked_ids))) != len(ids):
        raise ValueError(f"ranking must cover every input cut exactly once: {ranked_ids} vs {ids}")
    ranks = sorted(item.get("rank") for item in ranking)
    if ranks != list(range(1, len(ids) + 1)):
        raise ValueError(f"ranks must be 1..{len(ids)}: {ranks}")
    by_id = {str(item.get("id")): item for item in ranking}
    winner = by_id.get(str(winner_id))
    if winner is None or winner.get("rank") != 1:
        raise ValueError(f"winner_id must be rank 1: {winner_id}")
    for item in ranking:
        if not str(item.get("reason", "")).strip():
            raise ValueError(f"ranked cut missing reason: {item}")


def save_rank(result: dict, output_path: str | Path = "data/outputs/rank.json") -> str:
    """Validate shape and persist the rank. Returns the path."""
    if not isinstance(result, dict) or not isinstance(result.get("ranking"), list) or not result["ranking"]:
        raise ValueError("ranking must be a non-empty list")
    if "winner_id" not in result:
        raise ValueError("rank missing winner_id")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out)


def rank_cuts(
    cuts: list[dict],
    provider: str = "ollama",
    output_path: str | Path = "data/outputs/rank.json",
    agent=None,
    model_id: str | None = None,
) -> dict:
    """Rank final cuts and persist the ranking with a suggested winner."""
    if not cuts:
        raise ValueError("cuts must not be empty")
    if agent is None:
        agent = _build_rank_agent(provider, model_id=model_id)
    raw = run_with_retry(agent, _format_rank_input(cuts), _extract_rank)
    _validate_ranking(raw["ranking"], raw["winner_id"], cuts)
    final = {"ranking": raw["ranking"], "winner_id": raw["winner_id"]}
    save_rank(final, output_path)
    return final


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    cuts_path = sys.argv[1] if len(sys.argv) > 1 else "data/outputs/cuts.json"
    provider = sys.argv[2] if len(sys.argv) > 2 else "ollama"
    payload = json.loads(Path(cuts_path).read_text(encoding="utf-8"))
    items = payload["cuts"] if isinstance(payload, dict) and "cuts" in payload else payload
    ranked = rank_cuts(items, provider=provider)
    print(json.dumps(ranked, ensure_ascii=False, indent=2))
