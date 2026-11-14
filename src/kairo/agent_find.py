"""Find pass 1: transcript -> candidate moments anchored in numbered blocks."""

import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from kairo.providers import build_model
from kairo.retry import run_with_retry

DEFAULT_PAUSE_THRESHOLD = 1.0
DEFAULT_MAX_BLOCK_WORDS = 35
DEFAULT_MAX_ATTEMPTS = 2
DEFAULT_RETRY_DELAY_SECONDS = 3.0


@dataclass(frozen=True)
class Block:
    id: str
    start_segment: int
    end_segment: int
    text: str


class CandidateMoment(BaseModel):
    id: str = Field(description="Identificador curto do candidato, por exemplo M1")
    summary: str = Field(description="Resumo do momento em português")
    why: str = Field(description="Por que o momento funciona como corte, em português")
    block_start: str = Field(description="ID do bloco onde o momento começa, por exemplo B3")
    block_end: str = Field(description="ID do bloco onde o momento termina, por exemplo B5")


class CandidateResult(BaseModel):
    analysis: str = Field(description="Análise do arco narrativo inteiro, escrita antes dos candidatos")
    candidates: list[CandidateMoment] = Field(description="Momentos candidatos, de 1 a 5")


INSTRUCTIONS = [
    "Você é o agente find do Kairo. Sua tarefa é encontrar momentos que funcionem como um corte independente de vídeo curto.",
    "Leia a transcrição inteira como uma história antes de decidir.",
    "Preencha analysis primeiro: personagens, situação inicial, conflito, viradas, payoff e o arco completo. Só depois escolha candidates.",
    "Um bom corte tem começo, desenvolvimento e fechamento próprios; faz sentido sozinho para quem não viu o resto; e tem um gancho que prende nos primeiros segundos.",
    "Priorize qualidade sobre quantidade: devolva de 1 a 5 candidatos. Se só um momento presta, devolva só um.",
    "Não proponha uma fala isolada, um filler ou um trecho sem payoff. Não tente cobrir a transcrição inteira.",
    "Candidatos podem se sobrepor; não precisam ser disjuntos.",
    "summary e why devem estar em português.",
    "Responda apenas com o JSON do schema solicitado.",
    "A transcrição chega em texto limpo dividido em blocos numerados [B1], [B2], ...",
    "Os blocos são partições técnicas e arbitrárias. Eles NÃO são unidades narrativas.",
    "Um bom corte pode começar ou terminar no meio de um bloco e atravessar vários blocos.",
    "Não alinhe as bordas do corte às bordas dos blocos por conveniência. Use block_start e block_end apenas para indicar o intervalo de blocos que contém o momento; o refinamento das bordas vem depois.",
    "block_start e block_end devem ser IDs de blocos existentes. Não mencione IDs de blocos em summary ou why.",
]


def build_blocks(
    transcript: list[dict],
    pause_threshold: float = DEFAULT_PAUSE_THRESHOLD,
    max_words: int = DEFAULT_MAX_BLOCK_WORDS,
) -> list[Block]:
    """Group transcript segments into numbered blocks by pause and size."""
    blocks: list[Block] = []
    start: int | None = None
    last: int | None = None
    texts: list[str] = []
    words = 0
    previous_end: float | None = None

    def flush() -> None:
        nonlocal start, last, texts, words
        if start is not None and last is not None:
            blocks.append(Block(f"B{len(blocks) + 1}", start, last, " ".join(texts)))
        start = None
        last = None
        texts = []
        words = 0

    for index, segment in enumerate(transcript):
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        segment_words = len(text.split())
        gap = None if previous_end is None else float(segment["start"]) - previous_end
        if start is not None and (
            (gap is not None and gap >= pause_threshold) or (words + segment_words > max_words)
        ):
            flush()
        if start is None:
            start = index
        texts.append(text)
        words += segment_words
        last = index
        previous_end = float(segment["end"])
    flush()
    return blocks


def format_blocks(blocks: list[Block]) -> str:
    return "\n".join(f"[{block.id}] {block.text}" for block in blocks)


def resolve_block_range(blocks: list[Block], start_id, end_id) -> tuple[int, int] | None:
    by_id = {block.id: block for block in blocks}
    start = by_id.get(str(start_id).strip().upper())
    end = by_id.get(str(end_id).strip().upper())
    if start is None or end is None or start.start_segment > end.end_segment:
        return None
    return start.start_segment, end.end_segment


def segment_text(transcript: list[dict], start_segment: int, end_segment: int) -> str:
    return " ".join(
        str(segment.get("text", "")).strip() for segment in transcript[start_segment : end_segment + 1]
    )


def segment_times(transcript: list[dict], start_segment: int, end_segment: int) -> tuple[float, float]:
    return float(transcript[start_segment]["start"]), float(transcript[end_segment]["end"])


def save_candidates(candidates: list[dict], output_path: str | Path = "data/outputs/candidates.json") -> str:
    """Validate and persist candidates as JSON. Returns the path."""
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("candidates must be a non-empty list")
    for candidate in candidates:
        for k in (
            "id",
            "summary",
            "why",
            "block_start",
            "block_end",
            "start_segment",
            "end_segment",
            "start",
            "end",
            "text",
        ):
            if k not in candidate:
                raise ValueError(f"candidate missing field {k}: {candidate}")
        if not (float(candidate["end"]) > float(candidate["start"]) >= 0):
            raise ValueError(f"invalid time range: {candidate}")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out)


def _build_agent(provider: str = "ollama", model_id: str | None = None):
    from agno.agent import Agent

    return Agent(
        model=build_model(provider, model_id=model_id),
        instructions=INSTRUCTIONS,
        output_schema=CandidateResult,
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


def _extract_candidates(result) -> dict | None:
    content = getattr(result, "content", result)
    if isinstance(content, CandidateResult):
        return content.model_dump()
    if isinstance(content, dict):
        if isinstance(content.get("candidates"), list):
            return content
        return None
    if isinstance(content, str):
        try:
            return _extract_candidates(_loads_json(content))
        except ValueError:
            return None
    return None


def _resolve_candidates(raw: dict, blocks: list[Block], transcript: list[dict]) -> list[dict]:
    resolved = []
    for item in raw.get("candidates", []):
        span = resolve_block_range(blocks, item.get("block_start"), item.get("block_end"))
        if span is None:
            raise ValueError(f"invalid block range: {item}")
        start_segment, end_segment = span
        start, end = segment_times(transcript, start_segment, end_segment)
        resolved.append(
            {
                "id": item.get("id"),
                "summary": item.get("summary"),
                "why": item.get("why"),
                "block_start": str(item.get("block_start")).strip().upper(),
                "block_end": str(item.get("block_end")).strip().upper(),
                "start_segment": start_segment,
                "end_segment": end_segment,
                "start": start,
                "end": end,
                "text": segment_text(transcript, start_segment, end_segment),
            }
        )
    return resolved


def find_candidates(
    transcript: list[dict],
    provider: str = "ollama",
    output_path: str | Path = "data/outputs/candidates.json",
    agent=None,
    model_id: str | None = None,
    pause_threshold: float = DEFAULT_PAUSE_THRESHOLD,
    max_words: int = DEFAULT_MAX_BLOCK_WORDS,
) -> list[dict]:
    """Find candidate moments via agent and persist them with segment windows."""
    if not transcript:
        raise ValueError("empty transcript")
    blocks = build_blocks(transcript, pause_threshold, max_words)
    if agent is None:
        agent = _build_agent(provider, model_id=model_id)
    raw = run_with_retry(
        agent,
        "TRANSCRIÇÃO EM TEXTO LIMPO DIVIDIDA EM BLOCOS TÉCNICOS:\n\n" + format_blocks(blocks),
        _extract_candidates,
    )
    candidates = _resolve_candidates(raw, blocks, transcript)
    save_candidates(candidates, output_path)
    return candidates


DEFAULT_MAX_EXPANSION = 5
MIN_CUT_SEGMENTS = 6
MIN_CUT_SECONDS = 5.0
MAX_CUT_SECONDS = 120.0


class FinalCut(BaseModel):
    id: str = Field(description="Identificador do corte final, por exemplo C1")
    sources: list[str] = Field(description="IDs dos candidatos usados neste corte")
    start_segment: int = Field(description="Segmento inicial (índice)")
    end_segment: int = Field(description="Segmento final (índice)")
    reason: str = Field(description="O que foi ajustado e por quê, em português")


class RejectedCandidate(BaseModel):
    candidate_id: str = Field(description="ID do candidato rejeitado")
    reason: str = Field(description="Motivo concreto da rejeição, em português")


class CutResult(BaseModel):
    cuts: list[FinalCut] = Field(description="Cortes finais")
    rejected: list[RejectedCandidate] = Field(default_factory=list, description="Candidatos rejeitados (raro)")


PASS2_INSTRUCTIONS = [
    "Você é o agente find do Kairo, passo 2: refinamento.",
    "Você recebe candidatos (janelas aproximadas) e a transcrição completa com tempos e IDs de segmento.",
    "Use as janelas dos candidatos como atenção, não como verdade. Você pode encurtar, expandir, fundir e, só em caso extremo, rejeitar.",
    "Ajuste as bordas no nível do segmento: comece e termine em fronteiras naturais de fala.",
    "Continuidade acima de silêncio: pausas não são motivo de corte. Se a ideia continua, mantenha o silêncio dentro do corte.",
    "Expansão máxima: 5 segmentos antes ou depois da janela original do candidato.",
    "Cada corte final deve cobrir no mínimo 6 segmentos, pois os painéis precisam de 6 casas; se a janela for menor, expanda dentro do ±5; se nem expandindo fecha 6 com sentido, rejeite com esse motivo.",
    "Funda candidatos sobrepostos ou vizinhos que contam a mesma história; liste todos em sources.",
    "Rejeite só em caso extremo: sem arco coerente mesmo com expansão, dependência total de contexto fora do alcance, ou intervalo inválido. O padrão é manter o corte e deixar o usuário escolher.",
    "Prefira cortes de 20 a 60 segundos, mas duração sozinha nunca é motivo de rejeição.",
    "Dê a cada corte um id C1, C2, ... Devolva apenas segmentos existentes; reasons em português.",
    "Responda apenas com o JSON do schema solicitado.",
]


def _format_pass2_input(candidates: list[dict], transcript: list[dict]) -> str:
    lines = ["CANDIDATOS (janelas aproximadas):"]
    for candidate in candidates:
        lines.append(
            f"- id={candidate['id']} janela=[{candidate['start_segment']}-{candidate['end_segment']}] "
            f"{candidate['start']:.1f}-{candidate['end']:.1f}s: {candidate['text']} "
            f"(resumo: {candidate.get('summary', '')})"
        )
    lines.append("TRANSCRIPT:")
    for i, segment in enumerate(transcript):
        lines.append(f"[S{i}] {segment['start']:.1f}-{segment['end']:.1f}s: {segment['text']}")
    return "\n".join(lines)


def _build_pass2_agent(provider: str = "ollama", model_id: str | None = None):
    from agno.agent import Agent

    return Agent(
        model=build_model(provider, model_id=model_id),
        instructions=PASS2_INSTRUCTIONS,
        output_schema=CutResult,
        use_json_mode=True,
        telemetry=False,
    )


def _extract_cut_result(result) -> dict | None:
    content = getattr(result, "content", result)
    if isinstance(content, CutResult):
        return content.model_dump()
    if isinstance(content, dict):
        if isinstance(content.get("cuts"), list):
            data = dict(content)
            data.setdefault("rejected", [])
            return data
        return None
    if isinstance(content, str):
        try:
            return _extract_cut_result(_loads_json(content))
        except ValueError:
            return None
    return None


def save_cuts(result: dict, output_path: str | Path = "data/outputs/cuts.json") -> str:
    """Validate and persist the final cuts object. Returns the path."""
    if not isinstance(result, dict) or not isinstance(result.get("cuts"), list) or not result["cuts"]:
        raise ValueError("cuts must be a non-empty list")
    for cut in result["cuts"]:
        for k in ("id", "sources", "start_segment", "end_segment", "reason", "start", "end", "text"):
            if k not in cut:
                raise ValueError(f"cut missing field {k}: {cut}")
    if not isinstance(result.get("rejected", []), list):
        raise TypeError("rejected must be a list")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out)


def _validate_cuts(cuts: list[dict], rejected: list[dict], candidates: list[dict], transcript: list[dict]) -> None:
    windows = {c["id"]: c for c in candidates}
    seen: set[str] = set()
    used_sources: set[str] = set()
    last_segment = len(transcript) - 1
    for cut in cuts:
        cut_id = cut.get("id")
        if not cut_id or cut_id in seen:
            raise ValueError(f"invalid or duplicate cut id: {cut}")
        seen.add(cut_id)
        sources = cut.get("sources")
        if not sources or any(s not in windows for s in sources):
            raise ValueError(f"cut with unknown sources: {cut}")
        start_segment, end_segment = int(cut["start_segment"]), int(cut["end_segment"])
        if not (0 <= start_segment <= end_segment <= last_segment):
            raise ValueError(f"cut outside transcript segments: {cut}")
        if end_segment - start_segment + 1 < MIN_CUT_SEGMENTS:
            raise ValueError(f"cut below minimum {MIN_CUT_SEGMENTS} segments: {cut}")
        lo = min(windows[s]["start_segment"] for s in sources) - DEFAULT_MAX_EXPANSION
        hi = max(windows[s]["end_segment"] for s in sources) + DEFAULT_MAX_EXPANSION
        if start_segment < lo or end_segment > hi:
            raise ValueError(f"cut exceeds max expansion: {cut}")
        if not str(cut.get("reason", "")).strip():
            raise ValueError(f"cut missing reason: {cut}")
        used_sources.update(sources)
    for item in rejected:
        candidate_id = item.get("candidate_id")
        if candidate_id not in windows:
            raise ValueError(f"rejection of unknown candidate: {item}")
        if candidate_id in used_sources:
            raise ValueError(f"rejected candidate also used in a cut: {item}")
        if not str(item.get("reason", "")).strip():
            raise ValueError(f"rejection missing reason: {item}")


def find_cuts(
    candidates: list[dict],
    transcript: list[dict],
    provider: str = "ollama",
    output_path: str | Path = "data/outputs/cuts.json",
    agent=None,
    model_id: str | None = None,
) -> dict:
    """Refine candidates into final cuts and persist cuts + rejected."""
    if not candidates or not transcript:
        raise ValueError("candidates and transcript must not be empty")
    if agent is None:
        agent = _build_pass2_agent(provider, model_id=model_id)
    raw = run_with_retry(agent, _format_pass2_input(candidates, transcript), _extract_cut_result)
    _validate_cuts(raw["cuts"], raw.get("rejected", []), candidates, transcript)
    cuts = []
    for cut in raw["cuts"]:
        start, end = segment_times(transcript, int(cut["start_segment"]), int(cut["end_segment"]))
        duration = round(end - start, 2)
        if not (MIN_CUT_SECONDS <= duration <= MAX_CUT_SECONDS):
            raise ValueError(f"cut outside {MIN_CUT_SECONDS}-{MAX_CUT_SECONDS}s: {cut}")
        cuts.append(
            {
                "id": cut["id"],
                "sources": list(cut["sources"]),
                "start_segment": int(cut["start_segment"]),
                "end_segment": int(cut["end_segment"]),
                "reason": cut["reason"],
                "start": start,
                "end": end,
                "duration": duration,
                "text": segment_text(transcript, int(cut["start_segment"]), int(cut["end_segment"])),
            }
        )
    final = {"cuts": cuts, "rejected": list(raw.get("rejected", []))}
    save_cuts(final, output_path)
    return final


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    transcript_path = sys.argv[1] if len(sys.argv) > 1 else "data/transcripts/breaking-bad.json"
    provider = sys.argv[2] if len(sys.argv) > 2 else "ollama"
    transcript_data = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
    found = find_candidates(transcript_data, provider=provider)
    print("## CANDIDATES")
    print(json.dumps(found, ensure_ascii=False, indent=2))
    final = find_cuts(found, transcript_data, provider=provider)
    print("## CUTS")
    print(json.dumps(final, ensure_ascii=False, indent=2))
