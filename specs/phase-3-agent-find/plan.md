# Phase 3 — Find Agent (candidate cuts)

## Goal
Transcript → self-contained topic cuts via `create_agent`, persisted as JSON. Done for roadmap Phase 3.

## Context
- See `specs/mission.md` (Q1 hook + Q6 closing), `specs/tech-stack.md` (Ollama default ↔ OpenRouter opt-in), and `specs/roadmap.md` Phase 3.
- Locked decisions with the owner: 1) LangChain `create_agent` (sufficient, no full LangGraph). 2) `OLLAMA` provider (`gpt-oss:120b-cloud`) default ↔ `OPENROUTER` (`nvidia/nemotron-3-ultra-550b-a55b:free`) opt-in via env. 3) heuristics discarded, no fallback. 4) `save_cuts_tool(cuts: list)` tool persists JSON (accepts string with fallback). 5) quality > quantity curation: 1–3 max, single cut allowed, filler/full-coverage and isolated single-line cuts forbidden, ~20s minimum. 6) global 2-pass reading deferred to v2 (cost/latency + grounding drift).
- Validation: `breaking-bad.json` (EN, 32 segs) → 3 cuts `[0-21]` confrontation, `[68-92]` twist, `[110-143]` conclusion; `mr-robot.json` (PT, 70 segs) → 3 cuts `[10-40]`, `[151-195]`, `[257-289]`, skipping silent gaps.

## Tasks
- [x] 1. **Agent dependencies** — add `langchain`, `langchain-ollama`, `langchain-openai` (for OpenRouter) to `pyproject.toml` (`create_agent` is not in `langchain-core`). Touches: `pyproject.toml`.
- [x] 2. **Find contract** — `src/kairo/agent_find.py` with `find_cuts(transcript, provider, output_path, agent) -> list[{id,start,end,text,reason}]` via `create_agent` + `save_cuts_tool(cuts: list)` tool that writes JSON. Touches: `src/kairo/agent_find.py`.
- [x] 3. **Fake test** — `tests/test_agent_find.py` with a fake agent (fixed list of 2 cuts), no LLM in CI. Checks contract + written JSON. Touches: `tests/test_agent_find.py`.
- [x] 4. **Run on real data (2 videos)** — `breaking-bad.json` → `docs/review/fase3_cuts.json` (3 cuts) and `mr-robot.json` (PT, 4 min) → `docs/review/fase3_mrrobot_cuts.json` (3 cuts). Touches: `docs/review/`.

## Validate
- `poetry install`
- `poetry run pytest -q` → green (9 passed, no LLM in CI)
- `poetry run ruff check src tests`
- `docs/review/fase3_cuts.json` and `docs/review/fase3_mrrobot_cuts.json` exist with 1–3 complete cuts of ~20–50s

## Out of scope
- Final ranking + 6 captions (Phase 4, later removed), frames, final render, pipeline/CLI, Streamlit.
- Video download, 2-hour videos/chunking, face detection.

## Open questions
- None. Locked models: Ollama `gpt-oss:120b-cloud` (local server acting as proxy to Ollama cloud), OpenRouter `nvidia/nemotron-3-ultra-550b-a55b:free`.
