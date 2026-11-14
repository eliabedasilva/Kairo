# Phase 7 — Transcript Quality Control and Correction Agent

## Goal
Replace `faster-whisper` with `openai-whisper` (local) and Groq ASR (cloud opt-in), and build the transcript quality control and correction agent (`agent_transcript`) to review, fix, and clean raw transcriptions before downstream agents process them. Done for roadmap Phase 7.

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 7.
- Experiments on real videos showed that raw ASR output contains phonetic/contextual word errors, hallucinated repetitions, and end-of-video artifacts (such as end-cards or music).
- Locked decisions for transcription (`transcribe.py`):
  1. Remove `faster-whisper` from project dependencies and `specs/tech-stack.md`.
  2. Adopt standard `openai-whisper` as the sole local transcription engine (`transcribe`).
  3. Add cloud transcription support via Groq (`provider="groq"`), following the same provider/env configuration pattern used in `src/kairo/providers.py` (`GROQ_API_KEY` and model id configurable via env).
- High-level direction for the Transcript QC and Correction Agent:
  1. Role: correct phonetic/truncated words using scene context, clean hallucinated repetitions, and remove non-story artifact segments (e.g., end-cards), preserving segment alignment for downstream steps.
  2. Output direction: cleaned `list[{start, end, text}]` ready for downstream agents plus a QC report/metadata of applied corrections.
  3. **Implementation gate:** detailed agent mechanics, prompts, schemas, and validation rules will be defined step-by-step with the owner during implementation rather than pre-locked up front. This workflow serves as the template for Phases 8, 9, and 10.

## Tasks
- [ ] 1. **Transcription engine & dependencies** — remove `faster-whisper` from `pyproject.toml` and update `specs/tech-stack.md`; make `openai-whisper` the standard local implementation in `src/kairo/transcribe.py` and add Groq cloud transcription support following the `providers.py` pattern; update `tests/test_transcribe.py`. Touches: `pyproject.toml`, `specs/tech-stack.md`, `src/kairo/transcribe.py`, `tests/test_transcribe.py`.
- [ ] 2. **Agent design & contracts (owner-guided)** — align with the owner on the exact input/output contracts, prompt strategy, and validation rules for the transcript QC and correction agent before coding it. Touches: `specs/phase-7-agent-transcript/plan.md`.
- [ ] 3. **Implement transcript agent** — build `src/kairo/agent_transcript.py` using Agno according to the owner-approved design from Task 2. Touches: `src/kairo/agent_transcript.py`.
- [ ] 4. **Automated fake tests** — cover `transcribe.py` (local and Groq mocked) and `agent_transcript.py` (with fake agents/doubles, no network or model downloads in CI). Touches: `tests/test_transcribe.py`, `tests/test_agent_transcript.py`.
- [ ] 5. **Real-data validation** — run transcription and the transcript QC agent on the real test videos/transcripts and review the corrected output with the owner. Touches: `data/transcripts/` (local).

## Validate
- `poetry run pytest -q` → green, with no model downloads or external API calls
- `poetry run ruff check src tests`
- `pyproject.toml` and `src/` contain no `faster-whisper` references
- Real transcripts reviewed and approved against the phase criteria

## Out of scope
- Cut discovery (`agent_find`, Phase 8), ranking (`agent_rank`, Phase 9), panels (`panels`, Phase 10), and the Agno team (Phase 11).
- Rewiring the full end-to-end video pipeline or web UI flows before the remaining agents are reworked.
