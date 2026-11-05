"""Find agent: transcript -> candidate cuts persisted as JSON."""

import json
import os
from pathlib import Path

SYSTEM_PROMPT = """Você é o agente find do Kairo, curador, não segmentador.
Recebe transcrição com tempos [start-end] e texto. Leia como texto corrido primeiro para achar os picos, só depois mapeie para tempos.
Objetivo: qualidade, não quantidade. Retorne 1 a 3 cortes no máximo. Se só 1 presta, retorne só 1. É proibido cobrir a transcrição toda com fillers.
Critérios: completo (início-meio-fim ou setup+payoff), chamativo (twist, conflito, número, revelação), mínimo ~20s salvo punch auto-suficiente, proibido corte de 1 fala isolada.
Fronteira: priorize continuidade sobre pausas/gaps; junte blocos vizinhos mesmo com 4-8s de silêncio se a ideia continua; nunca separe setup do payoff.
Chame a tool save_cuts_tool uma vez com a lista final (parâmetro cuts).
Cada corte: id, start, end, text (junção fiel), reason (1 frase).
Responda em português nas reasons, preserve o texto original em inglês."""

DEFAULT_OLLAMA_MODEL = "gpt-oss:120b-cloud"
DEFAULT_OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


def _format_transcript(transcript: list[dict]) -> str:
    lines = []
    for i, seg in enumerate(transcript):
        lines.append(f"[{i}] {seg['start']:.1f}-{seg['end']:.1f}s: {seg['text']}")
    return "\n".join(lines)


def save_cuts(cuts: list[dict], output_path: str | Path = "data/outputs/cuts.json") -> str:
    """Validate and persist cuts as JSON. Returns the path."""
    if not isinstance(cuts, list) or not cuts:
        raise ValueError("cuts must be a non-empty list")
    for cut in cuts:
        for k in ("id", "start", "end", "text", "reason"):
            if k not in cut:
                raise ValueError(f"cut missing field {k}: {cut}")
        if not (float(cut["end"]) > float(cut["start"]) >= 0):
            raise ValueError(f"invalid time range: {cut}")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cuts, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out)


def _build_model(provider: str = "ollama"):
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        model = os.getenv("KAIRO_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
        return ChatOllama(model=model)
    if provider == "openrouter":
        from langchain_openai import ChatOpenAI

        api_key = os.getenv("OPENROUTER_API_KEY", "")
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is not set")
        model = os.getenv("KAIRO_OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
        return ChatOpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            model=model,
        )
    raise ValueError(f"unknown provider: {provider}")


def _build_agent(model, output_path: str | Path = "data/outputs/cuts.json"):
    from langchain.agents import create_agent
    from langchain_core.tools import tool

    out = str(output_path)

    @tool
    def save_cuts_tool(cuts: list) -> str:
        """Persist the final cut list. cuts: array of id,start,end,text,reason objects."""
        if isinstance(cuts, str):
            raw = cuts.strip()
            if raw.startswith("```"):
                raw = raw.strip("`").strip()
                if raw.lower().startswith("json"):
                    raw = raw[4:].strip()
            try:
                cuts = json.loads(raw)
            except ValueError:
                import ast

                cuts = ast.literal_eval(raw)
        return save_cuts(cuts, out)

    return create_agent(model, tools=[save_cuts_tool], system_prompt=SYSTEM_PROMPT)


def _parse_cuts_text(txt: str) -> list[dict] | None:
    t = txt.strip()
    if t.startswith("```"):
        t = t.strip("`").strip()
        if t.lower().startswith("json"):
            t = t[4:].strip()
    for parser in (json.loads, __import__("ast").literal_eval):
        try:
            data = parser(t)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("cuts"), list):
                return data["cuts"]
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            continue
    return None


def _extract_cuts(result) -> list[dict] | None:
    if isinstance(result, list):
        return result
    if isinstance(result, dict):
        if isinstance(result.get("cuts"), list):
            return result["cuts"]
        msgs = result.get("messages", [])
        for message in reversed(msgs if isinstance(msgs, list) else []):
            content = getattr(message, "content", message if isinstance(message, str) else "")
            if isinstance(content, list):
                content = " ".join(str(x) for x in content)
            if not isinstance(content, str) or not content.strip():
                continue
            parsed = _parse_cuts_text(content)
            if parsed is not None:
                return parsed
    return None


def find_cuts(
    transcript: list[dict],
    provider: str = "ollama",
    output_path: str | Path = "data/outputs/cuts.json",
    agent=None,
) -> list[dict]:
    """Find cuts via agent and persist as JSON."""
    if not transcript:
        raise ValueError("empty transcript")
    if agent is None:
        agent = _build_agent(_build_model(provider), output_path)
    prompt = _format_transcript(transcript)
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    cuts = _extract_cuts(result)
    if cuts is None:
        p = Path(output_path)
        if p.exists():
            cuts = json.loads(p.read_text(encoding="utf-8"))
    if cuts is None:
        raise RuntimeError("agent returned no cuts")
    save_cuts(cuts, output_path)
    return cuts
