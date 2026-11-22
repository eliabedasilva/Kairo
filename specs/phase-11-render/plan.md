# Phase 11 — Render: Preview and Final Image

## Goal
Turn a confirmed cut into the final 1080x1620 2x3 image in two deterministic stages: a **preview** stage that extracts N cropped candidate frames per panel (so the user can later swap the frame of each panel) and a **final** stage that composes the grid from the user's selections. Done for roadmap Phase 11 (formerly the chat phase, now Phase 12).

## Context
- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 11.
- Current state: `src/kairo/render/frames.py` (extraction + crop) and `src/kairo/render/grid.py` (`render_grid`) exist and are tested, but **nothing connects `*.panels.json` to a PNG**. There is also no notion of "chosen frame per panel", and no video associated with a transcript.
- Diagnosis of the frame path (`experiments/face_check/check_face.py`, `data/Walter.jpg` 615x400):
  - `opencv-python` 5.0.0.93 removed `cv2.CascadeClassifier` and `cv2.data.haarcascades` ships no XMLs. `_load_cascades()` catches `AttributeError`/`cv2.error` and returns `[]`, so `find_face_box()` **always** returns `None`, `square_crop()` always uses the fixed fallback, and `score_frame()` never applies its +300 face bonus — the face bonus also stops influencing *which frame* `extract_best_frame` picks.
  - Measured: pipeline center `(307, 200)` → crop `(107, 0, 507, 400)`, which cuts part of the ear and keeps half the frame as empty sky; YuNet finds the face at `[146, 83, 164, 238]` (score 0.896) → crop `(28, 0, 428, 400)`, with the head intact and horizontally centered.
  - Portrait branch checked with a synthetic 400x615 frame: `side = 400`, `x = 0` (clamped), `y = 215` (clamped) → crop `(0, 215, 400, 615)`, face fully inside.
- Locked decisions with the owner:
  1. **Detector: YuNet (DNN), not Haar.** `cv2.FaceDetectorYN` with the `face_detection_yunet_2023mar.onnx` model (~227 KB, MIT, OpenCV Zoo). The model is downloaded on first use into `models/yunet/` (git-ignored, Git LFS media URL) and cached in memory for the process. If it is unavailable (offline, download failure, missing `FaceDetectorYN`), the render degrades to fixed framing **with an explicit warning** — never silently. OpenCV stays on 5.x; `CASCADE_FILES`, `_load_cascades`, `_load_cascade`, the profile cascade, and `find_face_box` are removed.
  2. **Panel crop rule (owner-approved):** square with `side = min(width, height)`; `center_x` = center of the detected face box (image center when there is no face); `x = clamp(round(center_x - side / 2), 0, width - side)`; `y = 0` on landscape frames; when `height > width`, `y = clamp(round(center_y - side / 2), 0, height - side)`. **No extra headroom** — the vertical framing is the source frame's own.
  3. **Two-stage render, no LLM involved:** preview artifacts + final composition. Rendering is deterministic code, not an agent task.
  4. **Candidates per panel:** `list_candidates(start, end, n, margin=0.15)` over the panel's `[start, end]`, `n = render_candidate_count` (default 5, clamped to 1–7 like today). Each candidate is scored with `score_frame` (sharpness + face bonus − exposure) so the ordering is meaningful.
  5. **Preview images are already cropped** at `render_preview_size` (default 540x540, the final panel cell), written to `data/outputs/<name>/preview/<cut_id>/p<panel>_c<index>.png`.
  6. **Single state artifact `<name>.render.json`** (never modifies `*.panels.json`, the transcript, or the reviewed transcript). Schema:
     ```json
     [
       {
         "cut_id": "C1",
         "start_segment": 0,
         "end_segment": 8,
         "start": 0.0,
         "end": 21.0,
         "title": "The Setup & Demand",
         "output": "data/outputs/breaking-bad/C1.png",
         "panels": [
           {
             "panel_index": 1,
             "start_segment": 0,
             "end_segment": 0,
             "start": 0.0,
             "end": 2.0,
             "text": "It's your meeting.",
             "selected": 0,
             "selected_timestamp": 1.0,
             "candidates": [
               {
                 "index": 0,
                 "timestamp": 1.0,
                 "score": 412.5,
                 "face_box": [146, 83, 164, 238],
                 "crop_box": [28, 0, 428, 400],
                 "fallback": false,
                 "image": "data/outputs/breaking-bad/preview/C1/p1_c0.png"
               }
             ]
           }
         ]
       }
     ]
     ```
     Paths are stored relative to the project root. `output` is `null` until the final render runs.
  7. **Selection:** the highest-score candidate is pre-selected (the same frame `extract_best_frame` would pick today). `selected` is the candidate index and `selected_timestamp` is the exact timestamp the final render uses, so changing `render_candidate_count` later cannot silently change an already rendered frame.
  8. **Final stage:** re-extracts `selected_timestamp` at native resolution, applies the same crop rule, composes with `render_grid(frames, captions, 1080, 1620)`, and writes `data/outputs/<name>/<cut_id>.png`. Requires all six panels to be selected; re-running is allowed and overwrites the PNG.
  9. **Video is explicit:** render functions take `video_path`; a helper falls back to `data/videos/<stem>.{mp4,mov,mkv}`. Video upload/ingestion and a persisted transcript↔video link stay out of this phase (Phase 12).
  10. **Testability:** the detector is injectable and `extract_frame` is monkeypatched in tests, so automated tests never download the model, touch a real video, or call a provider. The model path is a parameter.
  11. **Rejected alternatives:** keeping Haar and pinning `opencv<5` (leaves a dead code path and worse accuracy, and blocks the 5.x DNN API); free-form timestamp picking by the user (belongs to the advanced editor, out of scope, and breaks determinism); storing candidates only in JSON without images (the preview needs files to serve).
  12. **Modules:** `render/face.py` (detector, model download/cache, `Face`), `render/frames.py` (extraction, candidate sampling, `crop_panel`, scoring), `render/preview.py` (artifact builder + selection helper), `render/compose.py` (final grid), `render/grid.py` (unchanged).

## Tasks
- [x] 1. **Design & contracts (owner-guided)** — confirm the two-stage split, the YuNet + model-download decision, the panel crop rule, the single `*.render.json` schema, the pre-selection of the best candidate, the 540x540 preview size, and the explicit `video_path` contract. Touches: `specs/phase-11-render/plan.md`, `specs/roadmap.md`, `specs/tech-stack.md`.
- [x] 2. **Face detection and panel crop** — add `src/kairo/render/face.py` (`Face`, `detect_face`, model path/download/cache, one-time warning on degradation); rewrite the relevant parts of `src/kairo/render/frames.py` (`crop_panel` implementing the approved rule, `extract_candidates`, `extract_best_frame` built on top of it, cascade code removed); add `render_candidate_count` and `render_preview_size` to `src/kairo/config/settings.py` with env fallbacks (`KAIRO_RENDER_CANDIDATE_COUNT`, `KAIRO_RENDER_PREVIEW_SIZE`). Touches: `src/kairo/render/face.py`, `src/kairo/render/frames.py`, `src/kairo/config/settings.py`, `tests/render/`.
- [x] 3. **Preview stage** — add `src/kairo/render/preview.py` with `build_preview(video_path, transcript_path, panels_path, render_path=None, *, candidate_count=None, preview_size=None, output_dir=None) -> dict` (writes candidate PNGs + `*.render.json`), `set_selection(render_path, cut_id, panel_index, candidate_index) -> dict`, and `resolve_video_path(transcript_path) -> Path` (explicit path wins; otherwise `data/videos/<stem>`). Add a `__main__` for manual runs (`python -m kairo.render.preview --video ... --panels ...`). Touches: `src/kairo/render/preview.py`, `tests/render/`.
- [x] 4. **Final composition** — add `src/kairo/render/compose.py` with `render_cut(video_path, render_path, cut_id) -> Path` and `render_all(video_path, render_path) -> list[Path]`, re-extracting at native resolution, reusing the crop rule and `render_grid`, and updating `output` in the artifact. Touches: `src/kairo/render/compose.py`, `tests/render/`.
- [x] 5. **Fake tests and real validation** — add `tests/render/test_face.py`, `tests/render/test_preview.py`, and `tests/render/test_compose.py` with an injected detector, monkeypatched `extract_frame`, and no network; then run preview + final render on the real `breaking-bad` cuts and review the PNGs against the phase criteria. Closed by owner decision: `mr-robot` was dropped (not the best case for this project, and the provider quota could block the run) and the `breaking-bad` validation was accepted as sufficient. Touches: `tests/render/`, `data/` (local).

## Validate
- `poetry run pytest -q` → green, with no model download, video access, or provider call
- `poetry run ruff check src tests`
- `git diff --check`
- `*.render.json` lists every confirmed cut from `*.panels.json`, with six panels per cut, `render_candidate_count` candidates per panel, candidate timestamps inside the panel's `[start, end]`, and existing 540x540 preview images
- Every panel has a valid `selected` index and `selected_timestamp`, and the default selection is the highest-score candidate
- Final PNG is 1080x1620, seamless 2x3, captions verbatim from `*.panels.json`, and re-rendering the same selection is deterministic
- Face detection succeeds on the real clip (recorded in `face_box`) and any fallback is visible in the artifact (`fallback: true`), never silent
- `*.panels.json`, the transcript, and the reviewed transcript remain unchanged
- Real previews and final images reviewed with the owner: head intact, face horizontally centered, no unintended second crop

## Validation result (Task 5)
- Automated suite: `poetry run pytest -q` → **107 passed** (16 face, 15 frames, 9 preview, 8 compose), no network, no model download, no video access; `ruff` and `git diff --check` clean.
- Preview on the real `breaking-bad` cuts (C4 + C1, explicit video path, default settings): **21.2s**, 60 preview PNGs (2 cuts × 6 panels × 5 candidates) and `data/transcripts/breaking-bad.render.json` (31 KB). All 12 panels had a valid selection, `selected` matched the highest score in 12/12, `selected_timestamp` matched the selected candidate, and `face_box` was recorded in 57/60 candidates (the 3 misses were genuine no-face frames, all marked `fallback: true`).
- Final render: **7.9s**, `data/outputs/breaking-bad/C4.png` and `C1.png` at 1080x1620, with `output` written back to the artifact. Visual review: seamless 2x3 grid, captions verbatim and legible, faces framed as intended (the C1 P1 forehead crop comes from the source frame — the YuNet box starts at `y=-10` — not from the panel crop).
- `mr-robot` was dropped by owner decision (weak case for this project; provider quota risk). The `breaking-bad` evidence was accepted as sufficient for the phase.

## Out of scope
- Chat UI, chat endpoints, and panel-switching controls (Phase 12).
- Video upload/ingestion and persisting a transcript↔video link (Phase 12).
- Any agent, prompt, or team change; `*.panels.json` stays owned by the Panels Agent.
- Free-form frame picking, advanced visual editor, new caption styles, or layout changes to `render_grid`.
