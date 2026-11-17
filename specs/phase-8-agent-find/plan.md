# Phase 8 — Find Agent

## Goal
Build the Find Agent: read the reviewed transcript, propose coherent story cuts, let the user adjust and confirm them in chat, and finalize the selected cuts for the Rank agent. Done for roadmap Phase 8.

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 8.
- The product has a single chat-guided flow. The Find Agent is the second member of the Agno team, after the Transcript Review Agent (Phase 7), and consumes the reviewed transcript when it exists (`<name>.reviewed.json`) with a fallback to the original `<name>.json`.
- Diagnosis of the experimental `agent_find` (PR #9, not a requirement): two passes over numbered blocks, automatic 5-segment expansion, candidate merging, and retry layers. It favored local peaks, made grounding harder than necessary, and the accumulated complexity produced new failure modes — on top of a transcription that was itself unreliable. The transcription is now reviewed first, and the user decides in chat, so those passes lost their purpose.
- Locked decisions with the owner:
  1. **Pattern:** propose -> user decides -> agent finalizes, the same spirit as Phase 7. Here "apply" means **confirming a cut selection**, not rewriting text. The agent never writes the final artifact on its own.
  2. **Single pass:** the agent reads the whole transcript once, using stable `segment_id`s. The two-pass block approach is dropped.
  3. **Five tools:** `propose_cut(start_segment, end_segment, title, hook, why, evidence)`, `update_cut(cut_id, start_segment, end_segment, reason)`, `decide_cut(cut_id, decision, reason)` with `decision` = `confirmed|discarded`, `create_cut(start_segment, end_segment, reason)` for a cut the user asks for (enters already `confirmed`, `origin=user`), and `finalize_cuts()`.
  4. **Artifacts:** `<name>.candidates.json` (`id`, `start_segment`, `end_segment`, `start`, `end`, `title`, `hook`, `why`, `evidence`, `origin`, `status` = `proposed|confirmed|discarded`) and `<name>.cuts.json` (`id`, `start_segment`, `end_segment`, `start`, `end`, `text`, `title`, `hook`, `reason`). The input transcript is never modified.
  5. **Code owns text and time:** titles, hooks, `why`, and `evidence` come from the agent; `start`, `end`, and `text` are always derived by code from `segment_id`s. The LLM never invents timestamps.
  6. **Quality criteria (inherited from PR #9, revisit only if validation reveals a problem):** complete arc (setup + twist + payoff), hook on the first line, closing on the last, natural boundaries with continuity above silence, self-contained cuts, fidelity to segments, preferred 20-60s, at least 6 segments per cut (the 2x3 grid needs 6 panels), overlap allowed as alternatives but no duplicates, rejection only in extreme cases with a reason.
  7. **Both operation modes:** full scan is the default (1-5 candidates, 3 as the target on short videos); the user can also ask for a focused cut about a specific moment or topic.
  8. **Stateless:** rebuilt on every chat message, rehydrating from `*.candidates.json` / `*.cuts.json` and injecting a dynamic `CANDIDATE STATE` block. No Agno session/database.
  9. **English prompts:** role and instructions centralized in `src/kairo/prompts.py` as `FIND_AGENT_*`, with `WHEN TO USE / WHEN NOT TO USE` docstrings on every tool, mirroring Phase 7.
  10. **Provider:** OpenRouter default (`baidu/ernie-5.5-flash-preview:free`), Groq/Ollama opt-in, through `src/kairo/settings.py`.
  11. **Anti-hallucination guardrail:** `evidence` is a list of `segment_id`s that must exist and fall inside the proposed range; the code rejects a cut whose evidence does not match, so an invented arc cannot be finalized silently.
  12. **Shared segment utilities (recommended, confirm in Task 1):** extract `load_transcript_file`, `format_numbered_transcript`, `rehydrate_segments`, `segment_text`, and `segment_times` into `src/kairo/segments.py`, consumed by `agent_transcript.py`, `agent_find.py`, and `panels.py`. Alternative: duplicate the helpers inside `agent_find.py`.
- Confirmed in Task 1:
  13. **`src/kairo/segments.py`** now owns `load_transcript_file`, `format_numbered_transcript`, `rehydrate_segments`, `resolve_transcript_path`, `active_ids`, `slice_segments`, `segment_text`, and `segment_times`; `agent_transcript.py`, `agent_find.py`, and `panels.py` consume it.
  14. **`evidence` is mandatory** (`list[int]`, non-empty) and every id must fall inside the proposed range.
  15. **Immediate validation:** `>= 6` active segments, inverted/invalid ranges, and duplicate ranges are rejected by `propose_cut` / `update_cut` / `create_cut`; duration 20-60s is only reported, never blocked.
  16. **State transitions:** `update_cut` only on `proposed`; `decide_cut` can flip `confirmed <-> discarded`; `finalize_cuts` can be re-run, and any change marks the run as not finalized.
  17. **Candidate hard cap of 5** enforced by `propose_cut` and `create_cut`.
  18. **Legacy find agent removed:** `find_candidates`, `find_cuts`, `build_blocks`, `save_candidates`, the two-pass schemas, and `tests/test_agent_find.py` were deleted. `pipeline.py`, `cli.py`, and `tests/test_pipeline.py` are intentionally left broken by owner decision and will be handled in future replannings.
- **Open decision (later phases):** whether the propose/decide pattern extends to Rank (Phase 9) and Panels (Phase 10).

## Tasks
- [x] 1. **Agent design & contracts (owner-guided)** — confirm the five tools' signatures, artifact fields, code-owned text/time rules, the `evidence` guardrail, and the shared `segments.py` extraction. Touches: `specs/phase-8-agent-find/plan.md`, `specs/roadmap.md`, `specs/tech-stack.md`, `specs/phase-7-transcript-review/plan.md`.
- [x] 2. **Implement Find Agent** — add `FIND_AGENT_*` to `src/kairo/prompts.py`; create `src/kairo/agent_find.py` with `build_find_agent`, `build_find_tools`, the five tools, artifact persistence, stateless rehydration, and the dynamic `CANDIDATE STATE` context; add the shared `src/kairo/segments.py` and rewire `agent_transcript.py` and `panels.py` to it; remove the legacy one-shot find implementation and its tests. Touches: `src/kairo/prompts.py`, `src/kairo/agent_find.py`, `src/kairo/segments.py`, `src/kairo/agent_transcript.py`, `src/kairo/panels.py`, `tests/test_agent_find.py` (deleted).
- [x] 3. **Automated fake tests** — cover tool guardrails (invalid/duplicate ranges, <6 segments, bad evidence), status lifecycle, `create_cut` as a user request, `finalize_cuts` only writing confirmed cuts, stateless rebuild without duplication, input immutability, reviewed-transcript preference, and builder wiring with a fake model. Touches: `tests/test_find_agent.py`, `tests/test_agent_transcript.py`.
- [x] 4. **Real-data validation** — run the timed chat scan on `breaking-bad` and `mr-robot` with the reviewed transcripts, rebuild the agent between turns, confirm/discard/adjust some cuts, finalize, and inspect `*.candidates.json` / `*.cuts.json`. Use Groq while the OpenRouter key is expired, and re-run with the default once the key is renewed. Touches: `data/transcripts/` (local).

## Validate
- `poetry run pytest -q --ignore=tests/test_pipeline.py` → green, with no model downloads or external API calls (`tests/test_pipeline.py` is intentionally broken until the pipeline replanning)
- `poetry run ruff check src tests`
- `git diff --check`
- `*.cuts.json` contains only confirmed cuts; every cut has >= 6 segments, valid `segment_id`s, ordered ranges, text matching the transcript verbatim, and no duplicate ranges
- Real cuts reviewed and approved against the phase criteria: complete arc, hook on the first line, closing on the last, 20-60s preferred, self-contained
- No invented timestamps or arcs; `evidence` only references existing segments inside the range
- No orphan `proposed` candidates after the stateless rebuild

## Out of scope
- Rank (Phase 9), Panels (Phase 10), team composition (Phase 11), and the chat UI (Phase 12).
- Re-transcribing the real videos, rendering PNGs, or 2-hour videos/chunking/batch processing.
- Revisiting the inherited quality criteria beyond what this phase's validation reveals.
- Legacy one-shot `pipeline.py` / `cli.py` and their tests; they are deferred to future replannings.

## Validation result (Task 4)
- Groq run with `provider='groq'` (OpenRouter key was expired): **524.63s total (8.74 min)**, 87.44s average per turn.
- `breaking-bad`: 3 proposals (19s / 32s / 32s); C1 trimmed to 1-7 and confirmed; C2/C3 discarded; user cut C4 (0-6) confirmed. Final `cuts.json`: C4 + C1. Original and reviewed transcripts unchanged.
- `mr-robot`: 3 proposals (30s / 73s / 29s, one 429 retried successfully); C1 trimmed to 9-14 and confirmed; C2/C3 discarded; user cut C4 (0-5) confirmed. Final `cuts.json`: C4 + C1. Original and reviewed unchanged.
- Owner accepted the result for now: the user can steer the agent to get the expected output in chat.
- Accepted caveats: the 20-60s duration is a preference and was not strictly followed (73s and 9-19s cuts); the script's user requests produced overlapping confirmed cuts; one Groq 400 `output_parse_failed` happened after `finalize_cuts` (the artifact was written correctly).
- The OpenRouter default will be re-run on `breaking-bad` once its API key is renewed (see follow-up run).
- Follow-up re-run on `breaking-bad` with the OpenRouter default: **62.00s total (1.03 min)**, 20.67s average per turn (35.62s / 15.56s / 10.80s). 3 proposals of 49s / 20s / 26s, all inside the 20-60s preference; C1 trimmed to 12-24 and confirmed; C2/C3 discarded; user cut C4 (0-6) confirmed. Final `cuts.json`: C4 + C1. No 429/400 or parse errors; original and reviewed transcripts unchanged.
- `tests/test_pipeline.py` remains intentionally broken until the pipeline replanning.
