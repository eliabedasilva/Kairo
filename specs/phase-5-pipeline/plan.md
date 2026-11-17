# Phase 5 — Pipeline + CLI (removed)

> **Removed in the rank/CLI replanning.** The one-shot pipeline and the CLI no longer exist; `src/kairo/frames.py` remains and is used by the Panels/render path. This plan is kept as historical context only.

## Goal
Connect everything in 1 command: video → 2x3 PNG, with cut selection and face-aware crop. Done for roadmap Phase 5.

## Context
- See `specs/mission.md` (2x3 output), `specs/roadmap.md` Phase 5, and `specs/phase-3-agent-find/plan.md`.
- Locked decisions with the owner: 1) `run(video, grid=2x3, provider, cut=winner|id|all)`. 2) CLI default lists cuts + generates winner, `--cut <id>`, `--all`. 3) `frames.py` with built-in Haar face detection + center-crop fallback, no new dependencies. 4) `.env.example` with `KAIRO_OLLAMA_MODEL` / `OPENROUTER_API_KEY` / `KAIRO_OPENROUTER_MODEL`.

## Tasks
- [x] 1. **Face-aware frames** — `src/kairo/frames.py` with `extract_frame(video, timestamp)` + `square_crop(img)` via Haar (`cv2.data.haarcascades`) and center fallback. Touches: `src/kairo/frames.py`.
- [x] 2. **Frames test** — `tests/test_frames.py` with synthetic frames (no real video, no LLM). Checks square dimensions + fallback when no face is found. Touches: `tests/test_frames.py`.
- [x] 3. **Pipeline** — `src/kairo/pipeline.py` with `run(video, provider, cut)` (transcribe → find → rank → selection → frames → render). Accepts injected `find/rank` for testing. Touches: `src/kairo/pipeline.py`.
- [x] 4. **Pipeline test** — `tests/test_pipeline.py` with fake transcribe/find/rank. Checks 1080x1620 PNG + `cut=id/all`. Touches: `tests/test_pipeline.py`.
- [x] 5. **CLI** — `cli.py` with `typer`: `kairo video.mp4 -o out.png [--provider] [--cut] [--all] [--language] [--transcript]`. Touches: `cli.py`.
- [x] 6. **Run on real video** — `breaking-bad.mp4 --language en` → `docs/review/fase5_bb.png` (winner) + `--all` → `fase5_all.png`. Touches: `docs/review/` (local).
- [x] 7. **Best-frame window+score** — `list_candidates(start,end,n=5,margin=0.15)` + `score_frame` (Laplacian + face bonus 300 − exposure penalty) + `extract_best_frame(video,start,end)`; `pipeline.py` uses `start/end` instead of `mid`. Touches: `src/kairo/frames.py`, `src/kairo/pipeline.py`.
- [x] 8. **Headroom crop without new dependencies** — eyes at ~35% from the top, upper-third fallback for portraits, 1 final crop to a square cell. Touches: `src/kairo/frames.py: square_crop`.
- [x] 9. **New tests** — candidates, sharp+face score, best-frame, headroom; `test_pipeline` mocks `extract_best_frame`. Touches: `tests/test_frames.py`, `tests/test_pipeline.py`.

## Validate
- `poetry run pytest -q` → green (no LLM/model in CI)
- `poetry run ruff check src tests`
- `docs/review/fase5_bb.png` is legible on a phone, caption matches the frame

## Out of scope
- Streamlit app, examples/README (Phase 6). YouTube downloads, folder batching, extra styles (v2).

## Open questions
- None. Haar first; if face detection fails on dark videos, DNN is deferred to v2.
