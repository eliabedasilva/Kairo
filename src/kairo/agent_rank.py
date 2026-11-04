"""Rank agent: candidates + transcript -> ranked cuts with 6 subtitles each."""

import json
import os
from pathlib import Path

SYSTEM_PROMPT = """Você é o agente rank do Kairo.
Recebe candidatos [{id,start,end,text,reason}] + transcrição completa com tempos.
Tarefa: ordenar por qualidade e fatiar CADA corte em 6 legendas prontas pro render 2x3.
Critério A: Completude 40% (setup+payoff internos, sem cliffhanger órfão) + Gancho 30% (Q1 prende: pergunta, número, conflito) + Fechamento 30% (Q6 conclui, não corta no meio).
winner_id é só sugestão inicial; a UI deixa escolher qualquer ranked_ids.
Chame a tool save_rank_tool uma vez com o resultado final (parâmetro rank).
Formato: {ranked_ids:[...], winner_id, reason, subtitles:[{text,start,end}x6 do winner], details:[{id, reason, subtitles:[{text,start,end}x6]}]}.
Regras: details um por corte, na ordem do ranked_ids; cada subtitles tem 6 itens, 5-12 palavras cada, sem cortar ideia, texto fiel às falas (EN original), 1 timestamp real por legenda dentro do corte, ordem Q1-Q6 com gancho no 1 e fechamento no 6; subtitles top-level = details do winner.
Responda reasons em português."""

DEFAULT_OLLAMA_MODEL = "gpt-oss:120b-cloud"
DEFAULT_OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


def _check_subs(subs: list, ctx: str) -> None:
    if not isinstance(subs, list) or len(subs) != 6:
        raise ValueError(f"{ctx}: subtitles must have 6 items")
    for s in subs:
        for k in ("text", "start", "end"):
            if k not in s:
                raise ValueError(f"{ctx}: subtitle missing {k}: {s}")
        n = len(str(s["text"]).split())
        if not 5 <= n <= 12:
            raise ValueError(f"{ctx}: subtitle outside 5-12 words ({n}): {s['text']}")
        if not (float(s["end"]) > float(s["start"])):
            raise ValueError(f"{ctx}: invalid time range: {s}")


def save_rank(result: dict, output_path: str | Path = "docs/review/fase4_winner.json") -> str:
    """Validate and persist the rank. Returns the path."""
    if not isinstance(result, dict):
        raise TypeError("rank must be dict")
    for k in ("ranked_ids", "winner_id", "subtitles", "reason", "details"):
        if k not in result:
            raise ValueError(f"rank missing field {k}")
    _check_subs(result["subtitles"], "winner")
    if result["winner_id"] not in result["ranked_ids"]:
        raise ValueError("winner_id not in ranked_ids")
    details = result["details"]
    if not isinstance(details, list) or len(details) != len(result["ranked_ids"]):
        raise ValueError("details must cover all ranked_ids")
    if [d.get("id") for d in details] != list(result["ranked_ids"]):
        raise ValueError("details out of ranked_ids order")
    for d in details:
        for k in ("id", "reason", "subtitles"):
            if k not in d:
                raise ValueError(f"detail missing {k}: {d}")
        _check_subs(d["subtitles"], f"cut {d.get('id')}")
    w = next(d for d in details if d["id"] == result["winner_id"])
    if w["subtitles"] != result["subtitles"]:
        raise ValueError("top-level subtitles diverge from winner details")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out)


def _build_model(provider: str = "ollama"):
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(model=os.getenv("KAIRO_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL))
    if provider == "openrouter":
        from langchain_openai import ChatOpenAI

        api_key = os.getenv("OPENROUTER_API_KEY", "")
        if not api_key:
            raise ValueError("OPENROUTER_API_KEY is not set")
        return ChatOpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            model=os.getenv("KAIRO_OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
        )
    raise ValueError(f"unknown provider: {provider}")


def _build_agent(model, output_path: str | Path = "docs/review/fase4_winner.json"):
    from langchain.agents import create_agent
    from langchain_core.tools import tool

    out = str(output_path)

    @tool
    def save_rank_tool(rank: dict) -> str:
        """Persist the final rank. rank: {ranked_ids, winner_id, reason, subtitles[6], details:[{id,reason,subtitles[6]}]}."""
        try:
            if isinstance(rank, str):
                rank = json.loads(rank)
            return save_rank(rank, out)
        except (ValueError, TypeError) as e:
            return f"Validation ERROR: {e}. Fix (6 subtitles per cut, 5-12 words each, real timestamps) and call again."

    return create_agent(model, tools=[save_rank_tool], system_prompt=SYSTEM_PROMPT)


def _format_input(cuts: list[dict], transcript: list[dict]) -> str:
    lines = ["CANDIDATOS:"]
    for c in cuts:
        lines.append(f"- id={c['id']} [{c['start']}-{c['end']}] {c['text']} (why: {c.get('reason','')})")
    lines.append("TRANSCRIPT:")
    for s in transcript:
        lines.append(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}")
    return "\n".join(lines)


def _extract_rank(result) -> dict | None:
    if isinstance(result, dict):
        if "ranked_ids" in result and "details" in result:
            return result
        msgs = result.get("messages", [])
        for m in reversed(msgs if isinstance(msgs, list) else []):
            content = getattr(m, "content", m if isinstance(m, str) else "")
            if isinstance(content, list):
                content = " ".join(str(x) for x in content)
            if not isinstance(content, str) or not content.strip():
                continue
            txt = content.strip()
            if txt.startswith("```"):
                txt = txt.strip("`").strip()
                if txt.lower().startswith("json"):
                    txt = txt[4:].strip()
            for parser in (json.loads, __import__("ast").literal_eval):
                try:
                    data = parser(txt)
                    if isinstance(data, dict) and "ranked_ids" in data:
                        return data
                except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                    continue
    return None


def rank_cuts(
    cuts: list[dict],
    transcript: list[dict],
    provider: str = "ollama",
    output_path: str | Path = "docs/review/fase4_winner.json",
    agent=None,
) -> dict:
    """Rank cuts and split each one into 6 subtitles."""
    if not cuts or not transcript:
        raise ValueError("cuts and transcript must not be empty")
    if agent is None:
        agent = _build_agent(_build_model(provider), output_path)
    result = agent.invoke({"messages": [{"role": "user", "content": _format_input(cuts, transcript)}]})
    rank = _extract_rank(result)
    if rank is None:
        p = Path(output_path)
        if p.exists():
            rank = json.loads(p.read_text(encoding="utf-8"))
    if rank is None:
        raise RuntimeError("agent returned no rank")
    save_rank(rank, output_path)
    return rank
