# Phase 7 — Transcript Quality Control and Correction Agent

## Goal
Replace `faster-whisper` with `openai-whisper` (local) and Groq ASR (cloud opt-in), and build the transcript quality control and correction agent (`agent_transcript`) to review, fix, and clean raw transcriptions before downstream agents process them. Done for roadmap Phase 7.

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 7.
- Experiments on real videos showed that raw ASR output contains phonetic/contextual word errors, hallucinated repetitions, and end-of-video artifacts (such as end-cards or music).
- Locked decisions for transcription and settings (`settings.py`, `transcribe.py`, `providers.py`):
  1. Remove `faster-whisper` from project dependencies and `specs/tech-stack.md`.
  2. Adopt standard `openai-whisper` as the sole local transcription engine (`transcribe(..., provider="local")`).
  3. Add cloud transcription support via Groq (`provider="groq"`), encoding audio to 16kHz mono WAV via `ffmpeg` in memory and calling Groq's `verbose_json` segment transcription API.
  4. Centralize runtime configuration (transcription provider/models/language, LLM provider/models, and optional API keys/host) in `src/kairo/settings.py` persisted in `data/settings.json` (git-ignored), with resolution precedence `explicit argument > data/settings.json > environment variable (.env) > default`.
- High-level direction for the Transcript QC and Correction Agent:
  1. Role: correct phonetic/truncated words using scene context, clean hallucinated repetitions, and remove non-story artifact segments (e.g., end-cards), preserving segment alignment for downstream steps.
  2. Output direction: cleaned `list[{start, end, text}]` ready for downstream agents plus a QC report/metadata of applied corrections.
  3. **Implementation gate:** detailed agent mechanics, prompts, schemas, and validation rules will be defined step-by-step with the owner during implementation rather than pre-locked up front. This workflow serves as the template for Phases 8, 9, and 10.

## Tasks
- [x] 1. **Transcription engine, centralized settings & dependencies** — remove `faster-whisper` from `pyproject.toml` and update `specs/tech-stack.md`; create `src/kairo/settings.py` (`data/settings.json` persistence with `arg > settings.json > env > default` precedence); wire `src/kairo/providers.py` and `src/kairo/transcribe.py` (`openai-whisper` local + Groq cloud ASR) to `settings.py`; update `tests/test_transcribe.py`, `tests/test_providers.py`, and add `tests/test_settings.py`. Touches: `pyproject.toml`, `specs/tech-stack.md`, `src/kairo/settings.py`, `src/kairo/providers.py`, `src/kairo/transcribe.py`, `tests/test_settings.py`, `tests/test_providers.py`, `tests/test_transcribe.py`.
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
