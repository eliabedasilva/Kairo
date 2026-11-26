# Phase 16 — Previews Tab

## Goal
Turn a confirmed cut into selectable preview candidates and a downloadable 1080x1620 image from the Previews tab.

## Context
- Phase 11 provides the deterministic core: `build_preview` (candidates + `render.json`), `set_selection`, and `render_cut`/`render_all`.
- Phase 13 exposes the single-run state; Phase 15 ships the Chat tab. `PreviewsTab` is still a placeholder and no render routes exist.
- `panels.json` (Panels Agent) is the source of cuts; `data/outputs/render.json` is the preview, selection, and final state.

## Decisions (confirmed by the owner on 2026-11-25)
1. **Explicit previews:** a **Gerar previews** action builds all confirmed cuts when `render.json` is missing or outdated; no auto-generation.
2. **One cut at a time:** a cut list with a checkbox, title, and status; the active cut shows its 2x3 grid. All cuts start checked and the user unchecks what should not be generated.
3. **Candidate navigation:** each panel shows the selected candidate with `‹`/`›` arrows and an `n/N` counter; the highest-score candidate is the default. Every click persists immediately through `set_selection`.
4. **Caption overlay:** the candidate image is displayed with the caption overlaid at the bottom via CSS to approximate the final image. The final PNG remains the source of truth.
5. **Per-cut generation:** **Gerar imagens** renders only the checked cuts, one request per cut, so each cut has its own busy/error/ready status. The default frames can be generated without touching a panel.
6. **Download:** one generated cut downloads as a PNG; two or more download as a ZIP with `<cut_id>.png` entries.
7. **Selection invalidates output:** changing a candidate clears the cut's `output`, returning it to "not generated"; downloading requires a fresh render.
8. **Outdated previews:** when `panels.json` is newer than `render.json`, the tab shows a banner and asks to regenerate previews before generating. Regenerating resets the selections to the best candidate.
9. **Incomplete panels:** a cut without a valid six-panel set is flagged `incomplete` and cannot be generated. Because the core validates `panels.json` atomically, preview generation fails with `422 invalid_panels` and writes no partial artifacts.
10. **Media through the API:** candidate images and final PNGs are served by routes restricted to `data/outputs/`, with `Cache-Control: no-store`; nothing under `data/videos`, `data/chat`, or `data/settings.json` is exposed.

## API
| Method | Path | Use |
|---|---|---|
| `GET` | `/api/render` | read model: previews, cut statuses, panels, candidates, URLs |
| `POST` | `/api/render/previews` | build previews for every confirmed cut |
| `PUT` | `/api/render/cuts/{cut_id}/panels/{panel_index}/selection` | persist one panel selection |
| `POST` | `/api/render/cuts/{cut_id}/render` | render the final PNG for one cut |
| `GET` | `/api/render/cuts/{cut_id}/image` | final PNG for inline display |
| `GET` | `/api/render/cuts/{cut_id}/panels/{panel_index}/candidates/{candidate_index}.png` | candidate PNG |
| `GET` | `/api/render/cuts/{cut_id}/download` | single PNG download |
| `GET` | `/api/render/download?cut_ids=C1,C2` | ZIP for multiple cuts |

Read model shape (compact):

```json
{
  "previews": {"exists": true, "outdated": false},
  "panels": {"exists": true},
  "video": {"exists": true},
  "transcript": {"exists": true},
  "cuts": [
    {
      "cut_id": "C1",
      "title": "The Setup & Demand",
      "status": "ready|rendered|no_preview|incomplete",
      "output": "/api/render/cuts/C1/image",
      "panels": [
        {
          "panel_index": 1,
          "text": "It's your meeting.",
          "selected": 0,
          "candidates": [
            {
              "index": 0,
              "timestamp": 1.0,
              "score": 412.5,
              "image": "/api/render/cuts/C1/panels/1/candidates/0.png"
            }
          ]
        }
      ]
    }
  ]
}
```

Stable errors: `409 missing_video|missing_transcript|missing_panels|missing_input|missing_preview|previews_outdated|missing_output|busy|invalid_run`, `404 unknown_cut|unknown_panel|missing_candidate`, `422 invalid_candidate|invalid_panels|invalid_preview|invalid_download`.

## UI
- **Empty state:** no `panels.json` → point to the Chat tab; missing video/transcript → explain the prerequisite.
- **Header:** title, **Gerar previews** (when missing/outdated), and the outdated banner.
- **Cut list:** checkbox, id/title, status, duration; selecting a row opens its grid.
- **Grid:** six panel cards; each shows the candidate image with the caption overlay, `‹`/`›`, and `n/N`; disabled while previews are outdated.
- **Actions:** **Gerar imagens** for checked cuts, per-cut busy/error badges, then **Baixar** (PNG) or **Baixar selecionadas** (ZIP).

## Tasks
- [x] 1. **Design & contracts (owner-guided)** — record the decisions above.
- [x] 2. **Read model and path helpers** — add the render read model (join `panels.json` + `render.json`, statuses, URLs, outdated by `mtime`), `RunPaths.preview_image(...)`, and API schemas; cover with unit tests. Touches: `src/kairo/run/paths.py`, `src/kairo/api/`, `tests/api/`, `tests/run/`.
- [x] 3. **Render routes** — preview generation, selection, per-cut final render, media, single download, and ZIP; stable errors and `mutation_lock`; clear `output` in `set_selection`; tests with fake preview/render functions and tiny PNG fixtures (no video, model, or provider). Touches: `src/kairo/api/routes/render.py`, `src/kairo/api/app.py`, `src/kairo/render/preview.py`, `tests/api/`, `tests/render/`.
- [x] 4. **Front-end API client** — types and fetch helpers for the render read model and actions. Touches: `frontend/src/api.ts`.
- [x] 5. **Previews tab** — cut list, 2x3 grid, arrows and counter, caption overlay, preview/generate/download flow, per-cut statuses, outdated/incomplete/empty states; component tests with `fetch` stubs. Touches: `frontend/src/tabs/PreviewsTab.tsx`, `frontend/src/tabs/PreviewsTab.test.tsx`, `frontend/src/app.css`.
- [x] 6. **Validation and close** — run both suites, exercise the flow locally with a fixture/real run, update `tech-stack.md` and `roadmap.md`, and record the result here.

## Validate
- `poetry run pytest -q`, `poetry run ruff check src tests`, `npm test --prefix frontend`, and `npm run build --prefix frontend` are green.
- No automated test downloads the YuNet model, reads a real video, or calls a provider.
- With no `panels.json`, the tab points to the Chat tab; with panels but no render, **Gerar previews** creates candidates and `render.json`.
- Arrows switch candidates, the counter and selection update, and a reload keeps the chosen frames.
- Unchecking cuts limits generation; each checked cut renders at 1080x1620 and shows its status.
- One generated cut downloads a PNG; two or more download a ZIP whose entries are `<cut_id>.png`.
- Changing a frame after generation returns that cut to "not generated" and denies download until regenerated; the old PNG remains on disk until overwritten or Clear (see Known limitation).
- Editing `panels.json` after previews shows the outdated banner and blocks generation until previews are rebuilt.
- An incomplete cut is flagged and preview generation returns `422 invalid_panels` without partial files.
- `panels.json`, the transcript, and the reviewed transcript remain unchanged; Clear removes `render.json`, previews, and final PNGs.

## Validation result

- `poetry run pytest -q` → **226 passed**; `poetry run ruff check src tests` clean.
- `npm test --prefix frontend` → **38 passed**; `npm run build --prefix frontend` clean.
- Automated tests cover the read model, route errors, media/download headers, ZIP contents, candidate navigation, per-cut generation, single/ZIP downloads, outdated previews, incomplete cuts, and render failures with fakes and tiny fixtures; no video, YuNet download, or provider call.
- Manual run on a temporary data root with the real `current.mp4` and a six-panel fixture cut: `GET /api/render` returned `no_preview`, preview generation wrote six candidates per panel, `PUT .../selection` selected candidate 2 and cleared `output`, `POST .../render` returned `rendered`, the PNG was served inline and as `attachment; filename="C1.png"`, and a missing candidate returned `404 missing_candidate`.
- The rendered 1080x1620 image was visually checked: seamless 2x3 grid, verbatim captions, and faces framed as expected.

## Follow-up (2026-11-25) — Regenerate previews

- Added a confirmed **Regenerate previews** action to the ready state. It uses the current `render_candidate_count` from Settings, resets the frame choices to the best candidate, and invalidates the final outputs; no backend route change.
- Raised the candidate limit from 7 to 10 in `render/frames.py`, `config/settings.py`, and the Settings tab validation.
- Validation: `poetry run pytest -q` → **226 passed**; `ruff` clean; `npm test --prefix frontend` → **40 passed**; `npm run build --prefix frontend` clean.

## Known limitation

- Changing a panel frame after a final render clears the cut's `output` in `render.json`, so the Previews UI treats it as not generated and the image/download routes reject it. The previous PNG remains at `data/outputs/<cut_id>.png` until a new render overwrites it or Clear removes it. Physical cleanup of stale outputs is deferred to Phase 17.

## Out of scope
- Free-form timestamps, advanced editor, new caption styles, and layout changes.
- SSE/streaming progress and the Phase 17 cross-tab loading/error polish.
- Agent, team, and `panels.json` ownership changes.
