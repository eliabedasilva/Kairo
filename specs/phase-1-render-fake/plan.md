# Phase 1 — Fake 2x3 Render

## Goal
Generate a 2x3 image with reference-style captions (stroked text drawn directly onto the frame). Done for roadmap Phase 1.

## Context
- See `specs/mission.md` (2x3 output) and `specs/tech-stack.md` (Pillow).
- Locked decisions with the owner: 1) configurable dimensions, default 1080x1620. 2) reference-style caption (direct stroke, no background bar). 3) configurable color, default yellow. 4) Arial Bold + centered wrap. 5) strict 6+6 contract.

## Tasks
- [x] 1. **Render contract** — `src/kairo/render.py` with `render_grid(frames, subtitles, width=1080, height=1620, subtitle_color="yellow") -> Image`. Validates 6+6, raises `ValueError` otherwise. Touches: `src/kairo/render.py`.
- [x] 2. **Meme text** — centered wrap, Arial Bold font with fallback, black `stroke_width`, max 2 lines per panel. Touches: `src/kairo/render.py`.
- [x] 3. **Unit test** — `tests/test_render.py` with 6 solid-color images + 6 phrases; checks output size, RGB mode, and `ValueError` with 5 frames. No real video. Touches: `tests/test_render.py`.
- [x] 4. **Visual fake** — script generates `docs/mockups/v1_render_fake.png` with 6 colors + 6 reference phrases for mobile validation. Touches: `docs/mockups/v1_render_fake.png`.

## Validate
- `poetry run pytest tests/test_render.py -q` → green
- `poetry run ruff check src tests`
- Open `docs/mockups/v1_render_fake.png` on a phone: legible? matches the reference?

## Out of scope
- Extracting frames from real video, transcription, LLM, CLI, Streamlit.

## Open questions
- None. Single yellow color across all 6 panels for the MVP; per-panel variation (yellow hook / white rest) is deferred to v2 if needed.
