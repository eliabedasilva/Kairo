"""Panels step: one final cut -> 6 panel ranges for the 2x3 grid."""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from kairo.agent_find import segment_text, segment_times
from kairo.providers import build_model
from kairo.retry import run_with_retry

DEFAULT_MAX_PANEL_WORDS = 20


class Panel(BaseModel):
    start_segment: int = Field(description="Segmento inicial do painel (índice)")
    end_segment: int = Field(description="Segmento final do painel (índice)")


class SegmentTurn(BaseModel):
    segment: int = Field(description="Índice do segmento")
    speaker: str = Field(description="Rótulo do interlocutor (A, B...), consistente no corte")
    act: str = Field(description="Ato de fala: pergunta, resposta, reação, afirmação")


class PanelsResult(BaseModel):
    turns: list[SegmentTurn] = Field(description="Mapa de turnos, um item por segmento do corte, preenchido antes dos painéis")
    panels: list[Panel] = Field(description="Exatamente 6 painéis, na ordem Q1-Q6")


INSTRUCTIONS = [
    "Você é o agente de painéis do Kairo. Sua habilidade principal é perceber QUEM fala em cada trecho de um diálogo.",
    "Você recebe: o CORTE (id, janela, texto, motivo), os SEGMENTOS DO CORTE (único lugar de onde você pode escolher, pelos IDs) e o TRANSCRIPT completo (só contexto, para entender a conversa).",
    "Nunca escolha um segmento fora da seção SEGMENTOS DO CORTE, mesmo que o transcript mostre um momento melhor em outro lugar.",
    "Preencha `turns` primeiro: um item por segmento do corte, marcando o provável interlocutor (A, B...) e o ato de fala (pergunta, resposta, reação, afirmação). Só depois monte `panels`.",
    "Para mapear, use estes sinais. Troca de interlocutor: pergunta seguida de resposta direta; vocativos e pronomes de tratamento; reações curtas (Oh, What, Pardon me); mudança de intenção (acusar, justificar, ameaçar, negociar).",
    "Mesmo interlocutor: continuação sintática entre segmentos (frase partida na fronteira, continuação com 'and', 'but', 'because').",
    "Cada painel deve conter segmentos de UM interlocutor só, segundo o seu próprio mapa. Quebre exatamente nas trocas de turno.",
    "Cada painel cita 1 segmento, ou no máximo 2 vizinhos do mesmo interlocutor (inclusive para juntar frase partida).",
    "Os 6 painéis saem ordenados, sem sobreposição, todos dentro do corte. Q1 é o gancho mais forte; Q6 é o fechamento.",
    "Alvo de 5-20 palavras por painel; falas curtas e certeiras valem como painel.",
    "Devolva apenas IDs de segmento, nunca texto de legenda. Responda apenas com o JSON do schema solicitado.",
]


def _format_panels_input(cut: dict, transcript: list[dict]) -> str:
    lines = [
        "CORTE:",
        f"- id={cut['id']} [{cut['start_segment']}-{cut['end_segment']}] "
        + f"{cut['start']:.1f}-{cut['end']:.1f}s",
        f"- motivo: {cut.get('reason', '')}",
        "",
        "SEGMENTOS DO CORTE (única fonte dos painéis, cite pelos IDs):",
    ]
    for i in range(int(cut["start_segment"]), int(cut["end_segment"]) + 1):
        segment = transcript[i]
        lines.append(f"[S{i}] {segment['start']:.1f}-{segment['end']:.1f}s: {segment['text']}")
    lines.append("")
    lines.append("TRANSCRIPT (apenas contexto, NÃO escolha daqui):")
    for i, segment in enumerate(transcript):
        lines.append(f"[S{i}] {segment['start']:.1f}-{segment['end']:.1f}s: {segment['text']}")
    return "\n".join(lines)


def _build_panels_agent(provider: str = "ollama", model_id: str | None = None):
    from agno.agent import Agent

    return Agent(
        model=build_model(provider, model_id=model_id),
        instructions=INSTRUCTIONS,
        output_schema=PanelsResult,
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


def _extract_panels(result) -> dict | None:
    content = getattr(result, "content", result)
    if isinstance(content, PanelsResult):
        return content.model_dump()
    if isinstance(content, dict):
        if isinstance(content.get("panels"), list) and isinstance(content.get("turns"), list):
            return content
        return None
    if isinstance(content, str):
        try:
            return _extract_panels(_loads_json(content))
        except ValueError:
            return None
    return None


def _validate_turns(turns: list[dict], cut: dict, panels: list[dict]) -> dict[int, str]:
    """Validate the turn map and return segment -> speaker. Checks panels against the map."""
    cut_segments = set(range(int(cut["start_segment"]), int(cut["end_segment"]) + 1))
    mapped: list[int] = []
    by_segment: dict[int, str] = {}
    for item in turns:
        segment = int(item["segment"])
        speaker = str(item.get("speaker", "")).strip()
        act = str(item.get("act", "")).strip()
        if segment in by_segment:
            raise ValueError(f"duplicate turn for segment {segment}: {item}")
        if segment not in cut_segments:
            raise ValueError(f"turn outside the cut: {item}")
        if not speaker or not act:
            raise ValueError(f"turn missing speaker/act: {item}")
        mapped.append(segment)
        by_segment[segment] = speaker
    if sorted(mapped) != sorted(cut_segments):
        raise ValueError("turns must cover exactly the cut segments")
    for panel in panels:
        speakers = {
            by_segment[s]
            for s in range(int(panel["start_segment"]), int(panel["end_segment"]) + 1)
        }
        if len(speakers) != 1:
            raise ValueError(f"panel mixes speakers per the turn map: {panel}")
    return by_segment


def _validate_panels(panels: list[dict], cut: dict, transcript: list[dict]) -> None:
    if len(panels) != 6:
        raise ValueError(f"panels must have exactly 6 items, got {len(panels)}")
    cut_start, cut_end = int(cut["start_segment"]), int(cut["end_segment"])
    previous_end: int | None = None
    for panel in panels:
        start_segment, end_segment = int(panel["start_segment"]), int(panel["end_segment"])
        if not (cut_start <= start_segment <= end_segment <= cut_end):
            raise ValueError(f"panel outside the cut: {panel}")
        if previous_end is not None and start_segment <= previous_end:
            raise ValueError(f"panels must be ordered and non-overlapping: {panel}")
        previous_end = end_segment


def _derive_panels(panels: list[dict], transcript: list[dict]) -> list[dict]:
    derived = []
    for panel in panels:
        start_segment, end_segment = int(panel["start_segment"]), int(panel["end_segment"])
        text = segment_text(transcript, start_segment, end_segment)
        words = len(text.split())
        if words > DEFAULT_MAX_PANEL_WORDS:
            raise ValueError(f"panel above {DEFAULT_MAX_PANEL_WORDS} words ({words}): {panel}")
        start, end = segment_times(transcript, start_segment, end_segment)
        derived.append(
            {
                "start_segment": start_segment,
                "end_segment": end_segment,
                "start": start,
                "end": end,
                "words": words,
                "text": text,
            }
        )
    return derived


def load_panels(output_path: str | Path = "data/outputs/panels.json") -> dict:
    path = Path(output_path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"panels file must hold an object: {output_path}")
    return data


def save_panels(panels_by_cut: dict, output_path: str | Path = "data/outputs/panels.json") -> str:
    """Persist panels keyed by cut id. Returns the path."""
    if not isinstance(panels_by_cut, dict):
        raise TypeError("panels_by_cut must be a dict")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(panels_by_cut, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(out)


def build_panels(
    cut: dict,
    transcript: list[dict],
    provider: str = "ollama",
    output_path: str | Path = "data/outputs/panels.json",
    agent=None,
    model_id: str | None = None,
) -> dict:
    """Choose 6 panels for one cut and accumulate them in panels.json."""
    if not cut or not transcript:
        raise ValueError("cut and transcript must not be empty")
    for k in ("id", "start_segment", "end_segment", "start", "end"):
        if k not in cut:
            raise ValueError(f"cut missing field {k}: {cut}")
    if agent is None:
        agent = _build_panels_agent(provider, model_id=model_id)
    raw = run_with_retry(agent, _format_panels_input(cut, transcript), _extract_panels)
    _validate_panels(raw["panels"], cut, transcript)
    _validate_turns(raw.get("turns", []), cut, raw["panels"])
    entry = {
        "cut_id": cut["id"],
        "panels": _derive_panels(raw["panels"], transcript),
        "turns": raw["turns"],
    }
    panels_by_cut = load_panels(output_path)
    panels_by_cut[str(cut["id"])] = entry
    save_panels(panels_by_cut, output_path)
    return entry


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    transcript_path = sys.argv[1] if len(sys.argv) > 1 else "data/transcripts/breaking-bad.json"
    cut_id = sys.argv[2] if len(sys.argv) > 2 else ""
    provider = sys.argv[3] if len(sys.argv) > 3 else "ollama"
    transcript_data = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
    payload = json.loads(Path("data/outputs/cuts.json").read_text(encoding="utf-8"))
    items = payload["cuts"] if isinstance(payload, dict) and "cuts" in payload else payload
    matches = [c for c in items if str(c.get("id")) == cut_id]
    if not matches:
        available = [str(c.get("id")) for c in items]
        raise SystemExit(f"cut not found: {cut_id!r} (available: {available})")
    built = build_panels(matches[0], transcript_data, provider=provider)
    print(json.dumps(built, ensure_ascii=False, indent=2))
