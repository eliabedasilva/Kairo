# Phase 4 — Rank Agent (top-N + 6 captions)

## Goal
Candidates → ranked list + winner with 6 captions ready for `render_grid`. Done for roadmap Phase 4.

## Context
- See `specs/mission.md` (2x3 output, 6 utterances of 5–20 words), `specs/roadmap.md` Phase 4, and `specs/phase-3-agent-find/plan.md`.
- Locked decisions: 1) `create_agent` + Ollama (`gpt-oss:120b-cloud`) default ↔ OpenRouter (`nvidia/nemotron-3-ultra-550b-a55b:free`) opt-in. 2) input `cuts.json` + full transcript as context. 3) output `{ranked_ids, winner_id, subtitles[6], reason}`. `winner` is an initial suggestion; the CLI/App lets the user pick any cut from `ranked_ids` (Phase 5/6). 4) ranking Option A: Completeness 40% + Hook 30% + Closing 30%. 5) captions of 5–12 words, 1 real timestamp per caption, no invented text.

## Tasks
- [x] 1. **Rank contract** — `src/kairo/agent_rank.py` with `rank_cuts(cuts, transcript) -> {ranked_ids, winner_id, subtitles[6], reason}` via `create_agent` (criterion A 40/30/30, 5–12 word captions). Touches: `src/kairo/agent_rank.py`.
- [x] 2. **Fake test** — `tests/test_agent_rank.py` with a fixed fake ranking, no LLM. Checks 6 captions + winner at the top. Touches: `tests/test_agent_rank.py`.
- [x] 3. **Run on real data** — rank `docs/review/fase3_cuts.json` → `docs/review/fase4_winner.json`, human validation of Q1 hook + Q6 closing. Touches: `docs/review/` (local).

## Validate
- `poetry install`
- `poetry run pytest -q` → green (14 passed, no LLM in CI)
- `poetry run ruff check src tests`
- `docs/review/fase4_winner.json` with per-cut `details` (6 captions of 5–12 words each), `ranked_ids` + `winner_id` + winner `subtitles`

## Out of scope
- Frames/pipeline/CLI (Phase 5), app/README (Phase 6).

## Open questions
- None. Criterion A locked with the owner; global 2-pass deferred to v2.
