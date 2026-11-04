# Phase 4 — Agente rank (top-N + 6 legendas)

## Goal
Candidatos → rankeado + vencedor com 6 legendas prontas pro `render_grid`. Done do roadmap Fase 4.

## Contexto
- Ver `specs/mission.md` (output 2x3, 6 falas 5-20 palavras), `specs/roadmap.md` Fase 4 e `specs/phase-3-agent-find/plan.md`.
- Decisões travadas: 1) `create_agent` + Ollama (`gpt-oss:120b-cloud`) default ↔ OpenRouter (`nvidia/nemotron-3-ultra-550b-a55b:free`) opt-in. 2) input `cuts.json` + transcript full como contexto. 3) output `{ranked_ids, winner_id, subtitles[6], reason}`. `winner` é sugestão inicial; CLI/App deixa escolher qualquer `ranked_ids` (Fase 5/6). 4) rank Opção A: Completude 40% + Gancho 30% + Fechamento 30%. 5) legendas 5-12 palavras, 1 timestamp real por legenda, sem inventar texto.

## Tasks
- [x] 1. **Contrato rank** — `src/kairo/agent_rank.py` com `rank_cuts(cuts, transcript) -> {ranked_ids, winner_id, subtitles[6], reason}` via `create_agent` (critério A 40/30/30, legendas 5-12 palavras). Toca: `src/kairo/agent_rank.py`.
- [x] 2. **Teste com fake** — `tests/test_agent_rank.py` com rank fake fixo, sem LLM. Checa 6 legendas + winner no topo. Toca: `tests/test_agent_rank.py`.
- [x] 3. **Rodar no real** — rankear `docs/review/fase3_cuts.json` → `docs/review/fase4_winner.json`, validar gancho Q1 + fechamento Q6 humano. Toca: `docs/review/` (local).

## Validar
- `poetry install`
- `poetry run pytest -q` → verde (14 passed, sem LLM no CI)
- `poetry run ruff check src tests`
- `docs/review/fase4_winner.json` com `details` por corte (6 legendas 5-12 palavras cada), `ranked_ids` + `winner_id` + `subtitles` do winner

## Fora de escopo
- Frames/pipeline/CLI (Fase 5), app/README (Fase 6).

## Dúvidas
- Nenhuma. Critério A travado com dono; 2-pass global adiado p/ v2.
