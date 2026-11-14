# Phase 7 — Find and rank agent rework

## Goal
Replace the legacy find and rank implementations with Agno agents built to explicit quality criteria, ready for evaluation in the Phase 8 team. Done for roadmap Phase 7.

## Context
- See `specs/mission.md` (2x3 output, 6 lines of 5-20 words), `specs/tech-stack.md` (Agno), and `specs/roadmap.md` Phase 7.
- Legacy diagnosis (not a requirement): find did comprehension + grounding in one pass over timestamped text, favored local peaks, and invented times; persistence went through a tool with silent fallbacks. Rank duplicated `subtitles` at the top level and inside `details`, generated free-form timestamps, and required 5-12 words (the mission allows 5-20).
- Local experiment (git-ignored): prose+blocks had deterministic grounding and higher stability on the longer video (0.72 vs 0.22); prose+quotes had tighter boundaries but unstable candidates. Blocks were chosen.
- Locked quality criteria: complete arc (setup + twist + payoff), hook on the first line, closing on the last, natural boundaries with continuity above silence, self-contained cuts, fidelity to segments, preferred 20-60s duration, stability across runs, user choice preserved, and rejection only in extreme cases.
- Locked decisions with the owner:
  1. Agno replaces LangChain; Pydantic structured output; the agent never persists, the code validates and writes.
  2. Two-pass find: pass 1 reads clean text in numbered blocks (no timestamps); pass 2 takes the segmented transcript plus candidate windows.
  3. Pass 2 returns final cuts as segment indices, expands at most 5 segments, merges candidates, and rejects only in extreme cases. Silence is never a reason to cut. Each final cut must cover at least 6 segments (panels need 6 slots); expand within ±5 when sensible, reject with reason when impossible.
  4. Rank only ranks the final cuts or the chosen subset: input `{id,start,end,text,reason}`, output `{ranking:[{id,rank,reason}], winner_id}`. No full transcript, no changes to cuts.
  5. The 6 panels leave rank and become a separate step (`build_panels`): input is the cut plus its segments, output is 6 segment ranges (5-20 words, Q1 hook/Q6 closing); code derives text and times.
  6. Providers: Ollama default (`gpt-oss:120b-cloud`) ↔ OpenRouter/Groq opt-in via env. Model ids in `KAIRO_OLLAMA_MODEL`/`KAIRO_OPENROUTER_MODEL`/`KAIRO_GROQ_MODEL`.
  7. Remove `langchain*` from `pyproject.toml` and install `agno[ollama,openai]`.

## Tasks
- [x] 1. **Agno deps** — `langchain*` and `streamlit` removed; plain `agno` plus `ollama` and `openai` clients as direct deps; `python-dotenv` kept. Touches: `pyproject.toml`.
- [x] 2. **Find pass 1** — `src/kairo/agent_find.py` with a deterministic block builder (pause + word limit), schema `analysis + candidates[{id,summary,why,block_start,block_end}]`, `find_candidates(transcript, provider, output_path)`, block validation and block→segment mapping. Touches: `src/kairo/agent_find.py`.
- [x] 3. **Find pass 2** — `find_cuts(candidates, transcript, provider, output_path)` with cuts as `{id,sources,start_segment,end_segment,reason}`, max 5-segment expansion, merge, rare rejection, text/time derivation, and bounds/duration validation. Touches: `src/kairo/agent_find.py`.
- [x] 4. **Rank** — `src/kairo/agent_rank.py` with `rank_cuts(cuts, provider, output_path)` taking final cuts as input and returning `{ranking:[{id,rank,reason}], winner_id}`; validates coverage, order, and winner. Touches: `src/kairo/agent_rank.py`.
- [x] 5. **Panels** — separate step `src/kairo/panels.py` with `build_panels(cut, transcript, provider, output_path)` → 6 segment ranges inside the cut; validates 6 items, 5-20 words, order, and derived timestamps. Touches: `src/kairo/panels.py`.
- [ ] 6. **Pipeline/CLI** — rewire `pipeline.py` and `cli.py` to find pass 1 → pass 2 → rank → panels → frames → render; keep the `winner|id|all` choice. Touches: `src/kairo/pipeline.py`, `cli.py`.
- [ ] 7. **Fake tests** — update `tests/test_pipeline.py` and create find/rank/panel tests with fake agents (no LLM); cover validators (blocks, segments, expansion, ranking, 6 panels). Touches: `tests/`.
- [ ] 8. **Real validation** — run on both real transcripts (`breaking-bad`, `mr-robot`), save candidates/cuts/rank/panels, and generate PNGs in `docs/review/`; assess Q1 hook, Q6 closing, duration, and legibility. Touches: `docs/review/` (local).

## Validate
- `poetry run pytest -q` → green, no LLM/model in CI
- `poetry run ruff check src tests`
- `pyproject.toml` and `src/` contain no LangChain references
- `docs/review/fase7_*.json` and `fase7_*.png` exist; cuts have complete arcs, ~20-60s, 5-20-word panels, and captions matching the frame

## Out of scope
- Agno team and chat flow (Phases 8-9), direct flow/UI (Phase 10), README/polish (Phase 11).
- 2-hour videos, chunking, batch, external downloads.
- Numeric guardrail on pass 1 (candidate cap of 60s/6 blocks with one retry carrying the violation feedback): approved idea, implementation deferred.

## Open questions
- None. Blocks were chosen by the experiment; rank only ranks and panels stay in a separate step.
