# Phase 2 — Real Transcription

## Goal
Audio/video → timestamped segments via `faster-whisper`. Done for roadmap Phase 2.

## Context
- See `specs/mission.md` and `specs/tech-stack.md` (local `faster-whisper`).
- Locked decisions: `small` model, configurable language defaulting to `pt`, 2:30 real video in `data/videos/` + mock in CI.
- Real video: `data/videos/Breaking Bad - This Is Not Meth.mp4` (~2:30, 10MB, git-ignored). Also used in Phases 3/4.

## Tasks
- [x] 1. **Move to data/** — remove `examples/` (Phase 0), use `data/videos/`, `data/transcripts/`, `data/outputs/` (all git-ignored). Touches: `.gitignore`, `examples/`.
- [x] 2. **Transcribe contract** — `src/kairo/transcribe.py` with `transcribe(path, model="small", language="pt") -> list[{start, end, text}]`. Touches: `src/kairo/transcribe.py`.
- [x] 3. **Mocked test** — `tests/test_transcribe.py` injects a fake model (2 fixed segments), without downloading weights in CI. Touches: `tests/test_transcribe.py`.
- [x] 4. **Run on real video** — generate `data/transcripts/breaking-bad.json` + log duration, segment count, and opening excerpt. Touches: `data/transcripts/` (local).

## Validate
- `poetry run pytest tests/test_transcribe.py -q` → green
- `poetry run ruff check src tests`
- `data/transcripts/breaking-bad.json` exists with `start`/`end`/`text` and covers ~2:30

## Out of scope
- Heuristics, LLM, frames, final render, CLI, Streamlit.

## Open questions
- None. Video in English? If so, override `language` in the call and record it in the log.
