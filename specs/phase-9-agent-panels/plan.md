# Phase 9 — Panels Agent

## Goal
Build the Panels Agent: read the reviewed transcript and finalized cuts, propose the 6-panel 2x3 grid for selected cuts, let the user adjust and confirm them in chat, and finalize the timestamped panels and captions ready for rendering. Done for roadmap Phase 9.

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 9.
- The product has a single chat-guided flow. The Panels Agent is the third specialized member of the Agno team, after the Transcript Review Agent (Phase 7) and the Find Agent (Phase 8). It consumes the reviewed transcript (`<name>.reviewed.json`, with fallback to `<name>.json`) and the finalized cuts (`<name>.cuts.json`).
- Diagnosis of the legacy `src/kairo/panels.py`: it was a one-shot `output_schema` call (`PanelsResult` with a mandatory `turns` array and `panels` list) with Portuguese instructions, a retry wrapper (`src/kairo/retry.py`), and list-based indexing (`transcript[i]`). Once Phase 7 introduced segment deletions in `<name>.reviewed.json` while keeping stable 0-based `segment_id`s in `<name>.cuts.json`, indexing `transcript[i]` broke alignment whenever segments were deleted (e.g., `breaking-bad` cut `C4` spans `0-6` with segment `3` deleted). Moreover, the one-shot call prevented the user from reviewing or tweaking individual panels in chat.
- Locked decisions with the owner:
  1. **Name and module:** `Panels Agent` (`PANELS_AGENT_NAME = "Panels Agent"` in `src/kairo/prompts.py`), implemented in `src/kairo/agent_panels.py` (`build_panels_agent(...) -> Agent`, `build_panels_tools`, `format_panels_context`), replacing the legacy `src/kairo/panels.py` to match `src/kairo/agent_transcript.py` and `src/kairo/agent_find.py`.
  2. **Pattern:** propose -> user decides -> agent finalizes, the same stateless chat-guided workflow as Phases 7 and 8. The agent never writes `<name>.panels.json` on its own.
  3. **Inputs and stable `segment_id`s:** the agent rehydrates active segments via `rehydrate_segments(original, reviewed)` from `src/kairo/segments.py` and loads confirmed cuts from `<name>.cuts.json`. All panel ranges reference stable `segment_id`s.
  4. **Five tools (mirroring Phase 8):**
     - `propose_panels(cut_id, panel_ranges, why)` — registers a proposed 6-panel grid (`status="proposed"`, `origin="agent"`) for a cut in `<name>.cuts.json`, where `panel_ranges` is a list of 6 `[start_segment, end_segment]` pairs (P1–P6).
     - `update_panel(cut_id, panel_index, start_segment, end_segment, reason)` — adjusts a single panel (`panel_index` 1..6) of a `proposed` entry and re-validates the 6-panel grid.
     - `decide_panels(cut_id, decision, reason)` with `decision` = `confirmed|discarded`.
     - `create_panels(cut_id, panel_ranges, reason)` — registers a 6-panel grid explicitly requested by the user (enters already `confirmed`, `origin="user"`).
     - `finalize_panels()` — writes `<name>.panels.json` from the confirmed panel sets.
  5. **Artifacts:** `<name>.panel_candidates.json` (`cut_id`, `start_segment`, `end_segment`, `start`, `end`, `title`, `why`, `panels`, `origin`, `status` = `proposed|confirmed|discarded`) and `<name>.panels.json` (`cut_id`, `start_segment`, `end_segment`, `start`, `end`, `title`, `reason`, `panels`). Each item in `panels` holds `panel_index` (1..6), `start_segment`, `end_segment`, `start`, `end`, `words`, and `text`. Neither the transcript nor `<name>.cuts.json` is modified.
  6. **Code owns text and time:** the LLM only passes `segment_id`s; `start`, `end`, `words`, and verbatim `text` are always derived by code from active `segment_id`s. The LLM never types or edits caption text or timestamps.
  7. **Panel selection and caption criteria:**
     - **6 panels in Z-order (P1–P6):** strictly ordered, non-overlapping, and all inside the cut's active `segment_id` range (`start_segment..end_segment`). P1 is the opening hook; P6 is the closing beat.
     - **1 to 2 adjacent active segments per panel:** each panel covers 1 active segment, or at most 2 consecutive active segments inside the cut (for example, to join a split sentence from the same speaker). Deleted segments may not be endpoints, and a panel may not span more than 2 active segments.
     - **Word limit (`DEFAULT_MAX_PANEL_WORDS = 20`):** target is 5–20 words per panel (`specs/mission.md`). Code rejects any 2-segment panel that exceeds 20 words (`words > 20`); a single active segment that already exceeds 20 words in the reviewed transcript is permitted on its own so a cut is never deadlocked.
     - **Speaker/turn awareness in prompt instructions:** the agent identifies speaker turns and speech acts (question, answer, reaction, statement) from dialogue cues and breaks panels at speaker changes so a 2-segment panel never mixes two speakers. Tool arguments remain flat (`panel_ranges` + `why`) with no nested `turns` schema, avoiding provider tool-call parse failures.
  8. **State transitions:** at most one candidate entry per `cut_id` in `<name>.cuts.json` (re-proposing an existing `cut_id` is rejected; use `update_panel` or `decide_panels`); `update_panel` only works on `proposed` entries; `decide_panels` can flip `confirmed <-> discarded`; `finalize_panels` requires at least one `confirmed` entry, can be re-run, and any subsequent change marks the state as not finalized.
  9. **Stateless:** rebuilt on every chat message, rehydrating from `*.panel_candidates.json` / `*.panels.json` and injecting the cut's active segments plus a dynamic `PANELS STATE` block into `additional_context`. No Agno session/database.
  10. **English prompts & Rank cleanup:** role and instructions centralized in `src/kairo/prompts.py` as `PANELS_AGENT_NAME`, `PANELS_AGENT_ROLE`, and `PANELS_AGENT_INSTRUCTIONS`, with `WHEN TO USE / WHEN NOT TO USE` docstrings on every tool. Also remove the 4 stale references to the deleted `Rank` agent in `src/kairo/prompts.py` and `src/kairo/agent_find.py`.
  11. **Legacy removal:** replace the one-shot `src/kairo/panels.py` (`build_panels`, `load_panels`, `save_panels`, `PanelsResult`, `Panel`, `SegmentTurn`) with `src/kairo/agent_panels.py` (`build_panels_agent`, `build_panels_tools`, `format_panels_context`), and delete `src/kairo/panels.py` and `src/kairo/retry.py` (which had no other callers).
  12. **Provider:** OpenRouter default (`baidu/ernie-5.5-flash-preview:free`), Groq/Ollama opt-in, through `src/kairo/settings.py`.
  13. **Validation scope:** Phase 9 ends at validated `*.panels.json` artifacts on real cuts (`breaking-bad` and `mr-robot`); PNG rendering is left for later phases.

## Tasks
- [x] 1. **Agent design & contracts (owner-guided)** — confirm the `Panels Agent` naming (`src/kairo/agent_panels.py`), the propose/adjust/finalize workflow, the five tools' signatures, the two artifact schemas (`*.panel_candidates.json` and `*.panels.json`), the 1–2 active segment and 20-word rules, prompt-guided turn separation, and removal of the legacy one-shot `panels.py` and `retry.py`. Touches: `specs/phase-9-agent-panels/plan.md`, `specs/roadmap.md`, `specs/tech-stack.md`, `specs/phase-7-transcript-review/plan.md`, `specs/phase-8-agent-find/plan.md`.
- [x] 2. **Implement Panels Agent** — add `PANELS_AGENT_*` to `src/kairo/prompts.py` and clean up residual `Rank` mentions in `src/kairo/prompts.py` and `src/kairo/agent_find.py`; create `src/kairo/agent_panels.py` with `build_panels_agent`, `build_panels_tools`, `format_panels_context`, the five tools, artifact persistence, and stateless rehydration; delete legacy `src/kairo/panels.py` and unused `src/kairo/retry.py`. Touches: `src/kairo/prompts.py`, `src/kairo/agent_find.py`, `src/kairo/agent_panels.py`, `src/kairo/panels.py` (deleted), `src/kairo/retry.py` (deleted).
- [x] 3. **Automated fake tests** — replace `tests/test_panels.py` with `tests/test_panels_agent.py` to cover tool guardrails (unknown `cut_id`, wrong panel count, unordered/overlapping panels, out-of-cut or deleted endpoint segments, >2 active segments per panel, >20 words on multi-segment panels vs allowed >20-word single segment, duplicate proposals), `update_panel` on a single panel, `decide_panels` transitions, `create_panels` as a user request, `finalize_panels` writing only confirmed cuts, stateless rebuild without duplication, input immutability, reviewed-transcript preference with deleted segments, and builder wiring with a fake model. Touches: `tests/test_panels_agent.py`, `tests/test_panels.py` (deleted).
- [x] 4. **Real-data validation** — run a timed multi-turn chat on `breaking-bad` and `mr-robot` consuming `*.reviewed.json` and `*.cuts.json`, rebuilding the agent between turns: (turn 1) propose 6 panels for the cuts, (turn 2) adjust a panel with `update_panel`, confirm/discard with `decide_panels`, and call `finalize_panels`; inspect `*.panel_candidates.json` and `*.panels.json` with the owner. Touches: `data/transcripts/` (local).

## Validate
- `poetry run pytest -q` → green, with no model downloads or external API calls
- `poetry run ruff check src tests`
- `git diff --check`
- `*.panels.json` contains only confirmed cuts; every entry has 6 ordered, non-overlapping panels (`panel_index` 1..6) inside the cut's active `segment_id`s, 1–2 active segments per panel, verbatim text and exact timestamps from the reviewed transcript, and multi-segment panels `<= 20` words
- Real panels reviewed and approved against the phase criteria: hook in P1, closing beat in P6, natural speaker-turn boundaries, self-contained 6-panel story
- No orphan `proposed` candidates or duplicated proposals after stateless rebuilds, and original/reviewed transcripts and `*.cuts.json` remain unchanged

## Out of scope
- Extracting video frames (`frames.py`) or rendering 2x3 PNGs (`render.py`) during this phase.
- Composing the Agno agent team (Phase 10) and building the chat UI (Phase 11).
- Re-transcribing videos or re-running Phases 7–8 on the real transcripts.

## Validation result (Task 4)
- Full timed 4-turn run with the OpenRouter default (`baidu/ernie-5.5-flash-preview:free`): **92.76s total (1.55 min)**, 23.19s average per turn (`breaking-bad` turn 1 30.79s / turn 2 24.28s; `mr-robot` turn 1 29.05s / turn 2 8.63s).
- `breaking-bad`: Turn 1 proposed 6 panels for `C4` (`0, 1, 2, 4, 5, 6`, skipping deleted segment 3) and `C1` (`12-13, 14, 16-17, 18, 21, 23-24`, respecting speaker turns between Tuco and Walt). Turn 2 (stateless rebuild) shifted segment 16 from P3 into P2 (`update_panel` shrunk P3 to `17-17` first, then expanded P2 to `14-16`), confirmed both `C4` and `C1`, and wrote `breaking-bad.panels.json` with both cuts.
- `mr-robot`: Turn 1 proposed 6 panels for `C4` (`0..5`) and `C1` (`9..14`). Turn 2 (stateless rebuild) discarded `C4`, confirmed `C1`, and wrote `mr-robot.panels.json` containing only `C1`.
- An earlier run where the user asked to expand P2 to `14-16` without mentioning P3 confirmed that the non-overlap guardrail catches overlapping edits immediately, and adding the "shrink neighbor first before expanding" instruction enabled the agent to complete adjacent-panel boundary shifts cleanly in a single turn.
- Original transcripts, `*.reviewed.json`, and `*.cuts.json` remained untouched; no orphan `proposed` entries or 400/429 errors.
