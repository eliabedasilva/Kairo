# Phase 2 — Transcribe real

## Goal
Áudio/vídeo → segmentos com tempo via faster-whisper. Done do roadmap Fase 2.

## Contexto
- Ver `specs/mission.md` e `specs/tech-stack.md` (faster-whisper local).
- Decisões travadas: modelo `small`, língua fixa `pt` parametrizável, vídeo real 2:30 em `data/videos/` + mock no CI.
- Vídeo real: `data/videos/Breaking Bad - This Is Not Meth.mp4` (~2:30, 10MB, ignorado no git). Serve também para Fase 3/4.

## Tasks
- [x] 1. **Mover para data/** — remover `examples/` (Fase 0), usar `data/videos/`, `data/transcripts/`, `data/outputs/` (tudo ignorado). Toca: `.gitignore`, `examples/`.
- [x] 2. **Contrato transcribe** — `src/kairo/transcribe.py` com `transcribe(path, model="small", language="pt") -> list[{start, end, text}]`. Toca: `src/kairo/transcribe.py`.
- [x] 3. **Teste com mock** — `tests/test_transcribe.py` injeta modelo fake (2 segmentos fixos), sem baixar peso no CI. Toca: `tests/test_transcribe.py`.
- [x] 4. **Rodar no vídeo real** — gerar `data/transcripts/breaking-bad.json` + logar duração, nº segmentos, trecho inicial. Toca: `data/transcripts/` (local).

## Validar
- `poetry run pytest tests/test_transcribe.py -q` → verde
- `poetry run ruff check src tests`
- `data/transcripts/breaking-bad.json` existe com start/end/text e cobre ~2:30

## Fora de escopo
- Heurística, LLM, frames, render final, CLI, Streamlit.

## Dúvidas
- Nenhuma. Vídeo em inglês? Se for, trocar `language` na chamada e registrar no log.
