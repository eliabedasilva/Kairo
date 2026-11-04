# Phase 3 — Agente find (cortes candidatos)

## Goal
Transcript → cortes com assunto completo via `create_agent`, persistidos em JSON. Done do roadmap Fase 3.

## Contexto
- Ver `specs/mission.md` (gancho Q1 + fechamento Q6), `specs/tech-stack.md` (Ollama default ↔ OpenRouter opt-in) e `specs/roadmap.md` Fase 3.
- Decisões travadas com dono: 1) `create_agent` LangChain (suficiente, sem LangGraph full). 2) provider `OLLAMA` (`gpt-oss:120b-cloud`) default ↔ `OPENROUTER` (`nvidia/nemotron-3-ultra-550b-a55b:free`) opt-in via env. 3) heurística descartada, sem fallback. 4) tool `save_cuts_tool(cuts: list)` persiste JSON (aceita string c/ fallback). 5) curador qualidade>quantidade: 1-3 max, permitido 1 só, proibido filler/cobertura total e 1-fala isolada, mínimo ~20s. 6) leitura 2-pass global adiada p/ v2 (custo/latência + drift de grounding).
- Validação: `breaking-bad.json` (EN, 32 segs) → 3 cortes `[0-21]` cobrança, `[68-92]` twist, `[110-143]` conclusão; `mr-robot.json` (PT, 70 segs) → 3 cortes `[10-40]`, `[151-195]`, `[257-289]`, pulando gaps sem fala.

## Tasks
- [x] 1. **Deps agente** — adicionar `langchain`, `langchain-ollama`, `langchain-openai` (p/ OpenRouter) no `pyproject.toml` (create_agent não está em `langchain-core`). Toca: `pyproject.toml`.
- [x] 2. **Contrato find** — `src/kairo/agent_find.py` com `find_cuts(transcript, provider, output_path, agent) -> list[{id,start,end,text,reason}]` via `create_agent` + tool `save_cuts_tool(cuts: list)` que escreve JSON. Toca: `src/kairo/agent_find.py`.
- [x] 3. **Teste com fake** — `tests/test_agent_find.py` com agente fake (lista fixa de 2 cortes), sem LLM no CI. Checa contrato + JSON escrito. Toca: `tests/test_agent_find.py`.
- [x] 4. **Rodar no real (2 vídeos)** — `breaking-bad.json` → `docs/review/fase3_cuts.json` (3 cortes) e `mr-robot.json` (PT, 4min) → `docs/review/fase3_mrrobot_cuts.json` (3 cortes). Toca: `docs/review/`.

## Validar
- `poetry install`
- `poetry run pytest -q` → verde (9 passed, sem LLM no CI)
- `poetry run ruff check src tests`
- `docs/review/fase3_cuts.json` e `docs/review/fase3_mrrobot_cuts.json` existem com 1-3 cortes completos ~20-50s

## Fora de escopo
- Rank final + 6 legendas (Fase 4), frames, render final, pipeline/CLI, Streamlit.
- Download vídeo, vídeos 2h/chunking, face-detect.

## Dúvidas
- Nenhuma. Modelos travados: Ollama `gpt-oss:120b-cloud` (server local como proxy p/ cloud Ollama), OpenRouter `nvidia/nemotron-3-ultra-550b-a55b:free`.
