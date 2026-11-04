# Phase 4 — Agente rank (top-N + 6 legendas)

## Goal
Candidatos → rankeado + vencedor com 6 legendas prontas pro `render_grid`. Done do roadmap Fase 4.

## Contexto
- Ver `specs/mission.md` (output 2x3, 6 falas 5-20 palavras), `specs/roadmap.md` Fase 4 e `specs/phase-3-agent-find/plan.md`.
- Decisões travadas: 1) `create_agent` + Ollama default ↔ OpenRouter opt-in. 2) input `cuts.json` + transcript full como contexto. 3) output `{ranked_ids, winner_id, subtitles[6], reason}`. MVP renderiza só `winner`, `ranked_ids` permite gerar qualquer/todos depois.

## Tasks
- [ ] 1. **Contrato rank** — `src/kairo/agent_rank.py` com `rank_cuts(cuts, transcript) -> {ranked_ids, winner_id, subtitles[6], reason}`. Toca: `src/kairo/agent_rank.py`.
- [ ] 2. **Teste com fake** — `tests/test_agent_rank.py` com rank fake fixo, sem LLM. Checa 6 legendas + winner no topo. Toca: `tests/test_agent_rank.py`.
- [ ] 3. **Rodar no real** — rankear `docs/review/fase3_cuts.json` → `docs/review/fase4_winner.json`, validar gancho Q1 + fechamento Q6 humano. Toca: `docs/review/` (local).

## Validar
- `poetry run pytest tests/test_agent_rank.py -q` → verde
- `poetry run ruff check src tests`
- `docs/review/fase4_winner.json` tem 6 legendas 5-12 palavras com timestamps reais

## Fora de escopo
- Frames/pipeline/CLI (Fase 5), app/README (Fase 6).

## Dúvidas
- Nenhuma por agora. Critérios de rank (qualidade/chamativo/completo) serão refinados após Fase 3 real.
