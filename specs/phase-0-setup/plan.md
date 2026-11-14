# Phase 0 — Base Setup

## Goal
A cloned repo runs `pytest` in 3 commands. Done for roadmap Phase 0.

## Context
- See `specs/mission.md` (MVP scope) and `specs/tech-stack.md` (locked dependencies).
- Current baseline: empty `pyproject.toml`, empty `src/kairo/__init__.py`, `specs/` with the project constitution.

## Tasks
- [x] 1. **Dependencies in pyproject** — add `faster-whisper`, `opencv-python`, `Pillow`, `typer`, `streamlit`, `langchain-core`, `pytest`. Touches: `pyproject.toml`.
- [x] 2. **Smoke test** — create `src/kairo/__init__.py` with `__version__` + `tests/test_smoke.py` that imports the package. Touches: `src/kairo/__init__.py`, `tests/test_smoke.py`.
- [x] 3. **Working directories** — create `examples/videos/.gitkeep`, `examples/transcripts/.gitkeep`, `docs/review/.gitkeep`. Touches: `examples/`, `docs/`.
- [x] 4. **Windows sanity check** — `poetry install && pytest` passes locally.

## Validate
- `poetry install`
- `pytest -q` → green
- `python -c "import kairo; print(kairo.__version__)"`

## Out of scope
- Downloading the Whisper model, render/transcribe code, Streamlit, CI.

## Open questions
- None. Linter: `ruff` (decided).
