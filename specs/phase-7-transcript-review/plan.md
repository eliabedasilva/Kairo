# Phase 7 — Transcript Review Agent

## Goal
Build the Transcript Review Agent: review raw ASR transcripts, propose conservative corrections as suggestions, and apply only the changes the user approves or requests in chat. Done for roadmap Phase 7.

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 7.
- The product now has a single chat-guided flow; the direct-generation flow was removed during this replanning.
- Real-data validation of the earlier QC agent exposed two failure modes: it invented plausible replacement text for a garbled ASR phrase (`"it sold faster than $10 ass and TJ."` -> `"it sold faster than $10 a gram and THC."`), and it was simultaneously too conservative to fix real phonetic errors (`raquear`, `onio`) while missing obvious artifacts (`"Calma."` in an English clip). The owner concluded the agent rarely has enough context to decide on its own what to remove or rewrite.
- Locked decisions with the owner:
  1. **Name:** `Transcript Review Agent`. The phase deliverable is `build_transcript_review_agent(...) -> Agent`, following the standardized builder pattern. All roles and instructions live in `src/kairo/prompts.py` in English.
  2. **Propose -> user decides -> agent applies.** The agent NEVER applies a change without an explicit user decision in chat. There is no external HITL step: the agent itself applies changes through a tool, so it can also apply suggestions originated by the user.
  3. **Four tools (Variant A):** `propose_edit(segment_id, proposed_text, reason)`, `propose_deletion(segment_id, reason)`, `apply_change(segment_id, new_text, reason, source)` — the single apply tool, with `source='agent_suggestion:<id>'` or `source='user_request'`, `new_text=None` for deletion — and `reject_suggestion(suggestion_id)`.
  4. **Artifacts:** `<name>.suggestions.json` (`id`, `segment_id`, `type`, `proposed_text`, `reason`, `origin`, `status` = `pending|applied|rejected`) and `<name>.reviewed.json` (`[{start, end, text}]`). Both are created at builder time; the original `<name>.json` is never modified.
  5. **Deletion criteria:** (a) extreme, provable ASR artifacts (end-cards, watermarks, trailing noise, wrong-language segments) and (b) low-narrative segments that carry no story and would become weak captions in the 2x3 grid (isolated laughter, bare exclamations, empty interjections). Protected: genuine repeated dialogue such as `"Olá amigo."` x2 and `"Money up front."` x2.
  6. **Guardrails:** `apply_change` is the only writer, preserves `start`/`end`, keeps `segment_id`s stable across deletions, requires a valid `source`, and rejects empty text/no-op suggestions. `propose_edit` forbids merely plausible replacements when the exact spoken word is unknown.
  7. **Task 1 delivered:** `openai-whisper` (local) + Groq ASR (cloud) in `src/kairo/transcribe.py`, centralized `src/kairo/settings.py` (`data/settings.json`), and `src/kairo/providers.py` wired to settings.
  8. **Stateless agent (chosen after the first real-data run):** the agent is rebuilt from scratch on every chat message. `build_transcript_tools` rehydrates its state from `*.suggestions.json` and `*.reviewed.json`, and `additional_context` carries a dynamic `REVIEW STATE` block listing active `segment_id`s and existing suggestions. No Agno `session_id`/`db` is used; the JSON artifacts are the single source of truth. Stable `segment_id`s are recovered from `reviewed.json` by matching the immutable `(start, end)` pair against the original transcript, so the public `[{start, end, text}]` contract is preserved. If this approach still produces errors on the new run, an Agno session/database is the fallback to evaluate.
  9. **Simplified `apply_change` (chosen after the stateless run's Groq 400):** signature is `apply_change(segment_id, reason, source, new_text=None)`. For `source='agent_suggestion:<id>'` the tool applies the exact `proposed_text` already stored in the suggestion, so the model never re-types accented text. `new_text` is only needed for `user_request` edits (omit it for a deletion). A `new_text` that diverges from the stored `proposed_text` is rejected.
  10. **Default LLM provider switched to OpenRouter** (`baidu/ernie-5.5-flash-preview:free`): owner decision applied in `src/kairo/settings.py`, `.env.example`, `specs/tech-stack.md`, and `tests/test_settings.py`. Groq and Ollama remain opt-in.
- **Open decision (postponed):** the Find Agent (Phase 8) was confirmed to follow the propose/decide pattern; whether it also extends to Rank and Panels (Phases 9–10) is still undecided.

## Tasks
- [x] 1. **Transcription engine, centralized settings & dependencies** — remove `faster-whisper` from `pyproject.toml` and update `specs/tech-stack.md`; create `src/kairo/settings.py` (`data/settings.json` persistence with `arg > settings.json > env > default` precedence); wire `src/kairo/providers.py` and `src/kairo/transcribe.py` (`openai-whisper` local + Groq cloud ASR) to settings; update `tests/test_transcribe.py`, `tests/test_providers.py`, and add `tests/test_settings.py` and `.env.example`. Touches: `pyproject.toml`, `.env.example`, `specs/tech-stack.md`, `src/kairo/settings.py`, `src/kairo/providers.py`, `src/kairo/transcribe.py`, `tests/`.
- [x] 2. **Agent design & contracts (owner-guided)** — align the multi-agent builder pattern, the propose/apply workflow, the four tools, the artifact names, the deletion criteria, and the chat-only product direction. Touches: `specs/phase-7-transcript-review/plan.md`, `specs/roadmap.md`, `specs/mission.md`, `specs/tech-stack.md`, `specs/phase-6-app-foundation/plan.md`.
- [x] 3. **Implement transcript review agent** — create `src/kairo/prompts.py` (centralized English role and instructions) and `src/kairo/agent_transcript.py` (`build_transcript_review_agent`, `build_transcript_tools`, `propose_edit`, `propose_deletion`, `apply_change`, `reject_suggestion`, stable `segment_id`s, artifact persistence, stateless rehydration with a dynamic `REVIEW STATE` context, and simplified `apply_change` that reuses stored text). Touches: `src/kairo/prompts.py`, `src/kairo/agent_transcript.py`.
- [x] 4. **Automated fake tests** — cover tool guardrails, stable `segment_id`s across deletions, timestamp preservation, suggestion status lifecycle, `apply_change` with `source=user_request`, original-file immutability, stateless rebuild/rehydration, and builder wiring with a fake model. Touches: `tests/test_agent_transcript.py`, `tests/test_settings.py`, `tests/test_providers.py`, `tests/test_transcribe.py`.
- [x] 5. **Real-data validation** — run the full timed 2-turn chat on `breaking-bad` and `mr-robot` with the default OpenRouter provider, **rebuilding the agent on turn 2** as the stateless design requires: (turn 1) propose suggestions, (turn 2) approve some, reject the invented edit, and request a user-originated change; inspect `*.suggestions.json` and `*.reviewed.json` and review with the owner. Touches: `data/transcripts/` (local).

## Validate
- `poetry run pytest -q` → green, with no model downloads or external API calls
- `poetry run ruff check src tests`
- `git diff --check`
- Real transcripts reviewed and approved against the phase criteria: no invented plausible replacements, protected dialogue intact, low-narrative deletion suggestions present, user-requested changes applied literally, **and no orphan `pending` suggestions or duplicated proposals after the stateless rebuild**
- `specs/roadmap.md` contains no direct-generation flow and ends at Phase 13

## Out of scope
- Presenting/approving suggestions in the UI and the chat-guided flow itself (Phase 12).
- Composing the Agno team (Phase 11).
- Deciding whether the propose/apply pattern extends to Rank and Panels (Phases 9–10); the Find Agent (Phase 8) has already adopted it.
- Cut discovery (`agent_find`, Phase 8), ranking (`agent_rank`, Phase 9), panels (`panels`, Phase 10), and rewiring the full pipeline.
- Re-transcribing the real videos, rendering PNGs, or any direct-generation flow.

## Validation result (Task 5)
- Full timed run with the OpenRouter default: **101.77s total (1.70 min)**, 25.44s average per turn (`breaking-bad` turn 1 28.84s / turn 2 12.78s; `mr-robot` turn 1 47.92s / turn 2 12.22s).
- `breaking-bad`: 8 low-narrative deletion suggestions proposed and 8 applied; 1 user-originated edit applied; 42 -> 34 segments; no orphan `pending`.
- `mr-robot`: 5 loanword/phonetic edit suggestions proposed and 5 applied; 1 user-originated edit applied; 70 -> 70 segments; no orphan `pending`.
- No invented plausible replacements (segment 37 left untouched), protected repeated dialogue intact, original transcripts unchanged, no 429/400 or tool-call validation errors.
