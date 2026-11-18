# Phase 10 — Agent Team

## Goal
Compose and validate the Agno agent team (`Kairo Team`) from the three validated agents (`Transcript Review Agent`, `Find Agent`, and `Panels Agent`) to power the stateless chat-guided flow, returning the reply and a structured state snapshot of the artifacts for the back-end and UI. Done for roadmap Phase 10.

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 10.
- The three specialist agents were built and validated in Phases 7–9:
  - `Transcript Review Agent` (`src/kairo/agents/agent_transcript.py`): reads `<name>.json`, writes `<name>.suggestions.json` and `<name>.reviewed.json`.
  - `Find Agent` (`src/kairo/agents/agent_find.py`): reads `<name>.reviewed.json` (fallback `<name>.json`), writes `<name>.candidates.json` and `<name>.cuts.json`.
  - `Panels Agent` (`src/kairo/agents/agent_panels.py`): reads `<name>.reviewed.json` (fallback `<name>.json`) and `<name>.cuts.json`, writes `<name>.panel_candidates.json` and `<name>.panels.json`.
- All three members follow the stateless propose -> user decides -> agent applies/finalizes workflow, rehydrating state from the JSON artifacts on every turn with no Agno database or session persistence.
- Locked decisions with the owner:
  1. **Team coordination mode (`TeamMode.route`):** the Agno `Team` (`KAIRO_TEAM_NAME = "Kairo Team"` in `src/kairo/agents/prompts.py`) runs in `TeamMode.route` (`respond_directly=True`, `determine_input_for_members=False`, `add_member_tools_to_context=True`). On each user message, the leader routes the user's message directly to the appropriate specialist member (`Transcript Review Agent`, `Find Agent`, or `Panels Agent`) and returns the member's reply without an extra synthesis LLM call. If real-data validation reveals a limitation with `TeamMode.route`, we will evaluate switching to `TeamMode.coordinate`.
  2. **All three members always present (relax empty `cuts.json` in `agent_panels.py`):** `_load_cuts` in `src/kairo/agents/agent_panels.py` is relaxed so a missing or empty `<name>.cuts.json` (`[]`) returns `({}, [])` instead of raising `FileNotFoundError` / `ValueError`. When no cuts are finalized yet, `format_panels_context` clearly states that no finalized cuts exist in `cuts.json` and the Find Agent must finalize cuts first, and the panel tools fail fast with a clear message (`no finalized cuts exist in cuts.json; finalize cuts with the Find Agent first`). This allows `build_kairo_team` to instantiate all three specialist members on every turn from turn 1.
  3. **JSON artifacts only in Phase 10 (no PNG rendering yet):** Phase 10 works exclusively with the JSON artifacts (`*.suggestions.json`, `*.reviewed.json`, `*.candidates.json`, `*.cuts.json`, `*.panel_candidates.json`, `*.panels.json`). Frame extraction and 2x3 PNG rendering (`frames.py` / `render.py`) are out of scope for Phase 10 (the owner plans a roadmap replanning regarding rendering).
  4. **Public module contract (`src/kairo/agents/agent_team.py`):**
     - `build_kairo_team(transcript_path, *, suggestions_path=None, reviewed_path=None, candidates_path=None, cuts_path=None, panel_candidates_path=None, panels_path=None, provider=None, model_id=None) -> Team` — builds the stateless Agno `Team` for a single chat turn, injecting a compact `PIPELINE STATE` summary into the leader's `additional_context`.
     - `format_team_context(state) -> str` — formats the `PIPELINE STATE` block showing counts of active/total transcript segments, review suggestions (`pending`/`applied`/`rejected`), cut candidates (`proposed`/`confirmed`/`discarded`), finalized cuts in `cuts.json`, panel candidates (`proposed`/`confirmed`/`discarded`), and finalized panel sets in `panels.json`.
     - `load_team_state(transcript_path, ...) -> dict` — reads the persisted JSON artifacts and returns a structured snapshot (`transcript`, `review`, `find`, `panels`) ready for the back-end/UI.
     - `run_team_turn(message, transcript_path, ...) -> dict` — rebuilds the stateless team, runs one chat turn (`team.run(message)`), and returns `{"reply": ..., "member": ..., "state": load_team_state(...)}`.
  5. **Centralized English prompts:** add `KAIRO_TEAM_NAME`, `KAIRO_TEAM_ROLE`, and `KAIRO_TEAM_INSTRUCTIONS` to `src/kairo/agents/prompts.py`, defining clear routing rules across the three stages (Stage 1: transcript review & edits/deletions -> `Transcript Review Agent`; Stage 2: story cut discovery, border updates, cut decisions & `finalize_cuts` -> `Find Agent`; Stage 3: 6-panel 2x3 grid selection, panel updates, panel decisions & `finalize_panels` -> `Panels Agent`) and stage prerequisites (cannot propose panels until `cuts.json` has finalized cuts).
  6. **Provider:** OpenRouter default (`baidu/ernie-5.5-flash-preview:free`), Groq/Ollama opt-in, configured via `src/kairo/config/settings.py`.

## Tasks
- [x] 1. **Team design & contracts (owner-guided)** — confirm `TeamMode.route`, relaxing empty `cuts.json` in `agent_panels.py` so all three agents are always in the team, keeping Phase 10 focused on JSON artifacts (no PNG rendering), and the `src/kairo/agents/agent_team.py` contract (`build_kairo_team`, `format_team_context`, `load_team_state`, `run_team_turn`). Touches: `specs/phase-10-agent-team/plan.md`.
- [x] 2. **Implement Agno Agent Team & relax empty `cuts.json`** — add `KAIRO_TEAM_*` prompts to `src/kairo/agents/prompts.py`; update `src/kairo/agents/agent_panels.py` to allow missing/empty `cuts.json` at build time while failing fast in panel tools when no cuts exist; create `src/kairo/agents/agent_team.py` with `build_kairo_team`, `format_team_context`, `load_team_state`, and `run_team_turn`. Touches: `src/kairo/agents/prompts.py`, `src/kairo/agents/agent_panels.py`, `src/kairo/agents/agent_team.py`.
- [x] 3. **Automated fake tests** — update `tests/agents/test_agent_panels.py` for empty/missing `cuts.json` behavior and add `tests/agents/test_agent_team.py` covering team builder wiring (`TeamMode.route`, members, tools, stateless flags, `PIPELINE STATE` context), `load_team_state` snapshots across all stages, and multi-turn `run_team_turn` routing across Transcript Review -> Find -> Panels using fakes/doubles with no external model calls. Touches: `tests/agents/test_agent_panels.py`, `tests/agents/test_agent_team.py`.
- [ ] 4. **Real-data validation** — run a timed multi-turn chat through the composed `Kairo Team` with the real provider on `breaking-bad` (and/or `mr-robot`), verifying that the team leader routes review, cut discovery, and 6-panel selection requests to the right specialist agent across stateless rebuilds and produces valid state snapshots and JSON artifacts. Touches: `data/transcripts/` (local), `specs/phase-10-agent-team/plan.md`, `specs/roadmap.md`.
- [x] 5. **Source layout refactor (owner-guided)** — reorganize `src/kairo/` into domain packages: `agents/` (the three agents, the team, and prompts), `transcript/` (`transcribe.py` + shared `segments.py`), `render/` (`frames.py` + `grid.py`, formerly `render.py`), `config/` (`settings.py` + `providers.py`), and `api/` (FastAPI package with `app.py` + `routes/health.py`). Keep the `agent_*` module prefixes, mirror the layout in `tests/`, keep the `kairo-web = kairo.api:main` entry point working, and document the layout in `specs/tech-stack.md`. Historical phase plans keep their original paths as records. Touches: `src/kairo/**`, `tests/**`, `specs/tech-stack.md`, `specs/phase-10-agent-team/plan.md`.

## Validate
- `poetry run pytest -q` → green, with no model downloads or external API calls
- `poetry run ruff check src tests`
- `git diff --check`
- `build_kairo_team` builds on turn 1 even when `*.cuts.json` does not exist or is empty (`[]`), with all three members registered
- `load_team_state` and `run_team_turn` return accurate artifact snapshots after each turn without modifying original `<name>.json` transcripts
- Real-provider multi-turn validation routes requests to `Transcript Review Agent`, `Find Agent`, and `Panels Agent` and persists valid artifacts

## Out of scope
- Frame extraction (`src/kairo/render/frames.py`) and 2x3 PNG rendering (`src/kairo/render/grid.py`).
- FastAPI chat endpoints and React chat interface (Phase 11).
- Agno session databases or persistent memory outside the JSON artifacts.

## Partial validation result (Task 4 — paused by OpenRouter daily free limit)
- Ran the multi-turn team chat on `breaking-bad.json` with the default OpenRouter provider (`baidu/ernie-5.5-flash-preview:free`) via `run_team_turn(...)`:
  - **Turn 1 (33.78s):** routed to `Transcript Review Agent`; proposed 8 low-narrative deletions (`S1`–`S8`, `pending=8`, `active_segments=42/42`).
  - **Turn 2 (30.70s):** stateless rebuild routed `"Approve all pending suggestions and apply them."` to `Transcript Review Agent`; applied all 8 deletions (`pending=0, applied=8`, `active_segments=34/42`).
  - **Turn 3 (54.91s):** stateless rebuild routed `"Find and propose the best story cuts in the reviewed transcript."` to `Find Agent` and completed the member run.
  - A subsequent re-run hit OpenRouter's daily free tier quota (`429 Rate limit exceeded: free-models-per-day`). Remaining turns (Find confirm/finalize + Panels propose/confirm/finalize) are pending quota reset or key renewal.
