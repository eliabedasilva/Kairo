# Phase 17 — Local Delivery and Quality

## Goal
Make Kairo reliable, clear, and easy to install and run locally: consistent loading/progress/success/empty/error states in all three tabs, a clean validated main path, real examples in the repository, and one complete README.

## Context
- Phases 12–16 built the single-run core, the run API, the persisted chat, and the three-tab app. The functional path works; the presentation layer is uneven.
- `README.md` is empty. `docs/` only holds mockups and review JSONs from earlier phases.
- State coverage today: `ChatTab` has load/error/retry and busy labels; `PreviewsTab` has empty/outdated/incomplete/per-cut errors but no status semantics, no live announcements, and a raw `<a download>`; `SettingsTab` has load/save/test feedback but no unsaved-changes protection. `App` only shows API health as a colored dot.
- Phase 16 deferred physical cleanup of a stale final PNG when a panel frame changes. That is part of this phase.
- `load_run_state` already exposes `transcript.segments` and `review.active_segments`, so success messages need no API change.

## Decisions (confirmed by the owner on 2026-11-26)
1. **Stale output cleanup:** `set_selection` deletes the previous final PNG when it clears `cut["output"]`. The path comes from the recorded `output` only when it resolves to a file directly inside the artifact's own directory; otherwise it falls back to the sibling `<cut_id>.png`. A cut id containing separators is rejected before touching the disk. Deletion is best-effort: a failure logs a warning and never fails the selection; the API already refuses to serve an output that is not recorded.
2. **Demonstrable examples:** `docs/examples/` holds a trimmed transcript and `panels.json` from the `breaking-bad` run plus one final 1080x1620 PNG; `docs/screenshots/` holds one capture per tab. No video (`*.mp4` is ignored), no key, no model, no runtime `data/`.
3. **Single README:** one English `README.md` at the root with every section (install, configuration, flow, key storage, architecture, examples, tests, limitations, troubleshooting). No second setup doc.
4. **Validation:** `pytest`, `vitest`, `tsc`/`vite build`, and `ruff` stay green, plus a recorded manual clean-run checklist. No Playwright or other new test dependency.
5. **Progress is indeterminate:** transcription stays a blocking request. The UI shows the current step (saving, transcribing, starting the chat), an animated indicator, and elapsed seconds. No percentage, job endpoint, or SSE.
6. **Unsaved Settings guard:** switching tabs or opening Clear with dirty Settings asks before discarding; closing the window uses `beforeunload`. Saving or reverting clears the guard. *Implementation note:* Clear does not touch Settings, so its confirmation only warns that the edits stay unsaved instead of asking twice.
7. **Download through fetch:** download becomes a button that fetches the file as a blob, shows "Preparing…", and surfaces `409`/`404` errors in the tab. Endpoints, headers, filenames, and ZIP behavior are unchanged.

## State matrix
Conventions: one `role="status"` per region for progress and success, `role="alert"` for failures, never both for the same event. Success messages are driven by server responses (never optimistic). Busy controls are disabled and `aria-busy` is set on the region that is changing. Every failure states what happened and the next action.

### App shell
| State | Behavior |
|---|---|
| Checking API | Dot with `aria-label="API status: checking"` (unchanged); no banner |
| API unavailable | Persistent banner above the tabs: server not responding + **Retry** (re-runs health) + hint to run `poetry run kairo-web` |
| Clear success | Polite announcement: chat cleared, video and transcript kept |
| Tab change | Polite announcement of the active tab; focus stays on the nav |
| Render crash | Error boundary with a short message and **Reload** instead of a blank page |

### Chat tab
| State | Behavior |
|---|---|
| Loading run | Status line (loading the run) |
| Load failure | Alert + **Try again** (exists) |
| Start screen, no video | Hero dropzone, accepted formats and max length hint, disabled stored-video action with reason |
| Save/replace | Step list **Saving → Transcribing → Starting chat** with the active step marked, elapsed seconds, dialog cannot be dismissed while busy; replacement warning lists what is deleted |
| Transcribe | Same step list from the current step; inputs disabled; `aria-busy` on the panel |
| Success | Green status: video saved and transcript ready with segment count, chat started. No success banner when merely reopening a stored run |
| Action failure | Alert mapped by error code (`invalid_video`, `video_too_long`, `busy`, transcription/provider failure); provider failures offer **Open Settings** |
| Sending | Pending user bubble + "Thinking…" with elapsed seconds; message log is `aria-live="polite"` and `aria-busy` while sending |
| Send failure | Alert, draft restored, **Try again** resends it |
| Empty conversation | Hint to ask about transcript, cuts, or panels (exists) |

### Previews tab
| State | Behavior |
|---|---|
| Loading | Status line; keep the previous grid visible while refreshing |
| Missing prerequisite (severity order) | No video → upload in Chat; video without transcript → transcribe in Chat; transcript without `panels.json` → confirm cuts in Chat; panels with zero cuts → no cuts confirmed; previews missing → generation CTA |
| Generating previews | Busy button, region `aria-busy`, other actions disabled; success status names the number of cuts and frames |
| Preview failure | Alert with the code meaning (`invalid_panels`, `missing_*`, `busy`, `internal_error`) and the recovery step |
| Selecting a frame | Arrow shows a busy state, selection persists, failure keeps the previous frame and shows an alert |
| Generating images | Per-cut busy/failed badges (exists) plus a polite summary (n of m generated); failed cuts get a per-cut **Retry** |
| Download | Button with **Preparing…**; blob saved with the existing filename; failure shows an alert instead of opening raw JSON; disabled while generating |
| Broken candidate image | Placeholder "Frame unavailable" via `onError` instead of the browser's broken-image icon |
| Outdated / incomplete | Banners and blocked actions (exists), wording says how to fix it |

### Settings tab
| State | Behavior |
|---|---|
| Loading | Status line (exists) |
| Load failure | Alert + **Try again** (exists) |
| Editing | "Unsaved changes" badge next to the title; navigation/Clear guard as decided |
| Save | Busy label, success status, error alert (exists); guard clears only after a successful save |
| Test connection | Busy label and per-check results (exists); results are cleared when the form changes |
| Key fields | Masked value by default; hint states whether the key comes from `.env` or `data/settings.json`; never render the value |

## Tasks
- [x] 1. **Design & contracts (owner-guided):** record the decisions and the state matrix above.
- [x] 2. **Core stale-output cleanup:** clear the recorded final PNG in `set_selection` (derived sibling path, best-effort, warning on failure); cover selection with and without an output, repeated selection, and an unwritable/absent file. Touches: `src/kairo/render/preview.py`, `tests/render/test_preview.py`, `tests/api/test_render_api.py`.
- [x] 3. **Shared UI state primitives:** add `StatusMessage` (status/alert/success, optional retry and action), `BusySteps` (step list + elapsed seconds + `aria-busy`), `ErrorBoundary`, and a `downloadBlob` helper; add the CSS for busy steps, notices, badge, and unavailable banner. Touches: `frontend/src/components/`, `frontend/src/api.ts`, `frontend/src/app.css`.
- [x] 4. **App shell states:** API-unavailable banner with retry, Clear success announcement, tab announcements, error boundary, and the dirty-Settings guard plumbing (`onDirtyChange` + pending navigation). Touches: `frontend/src/App.tsx`, `frontend/src/App.test.tsx`.
- [x] 5. **Chat tab states:** step list and elapsed time for save/transcribe, success notice with segment count, error-code guidance with **Open Settings**, send retry, `aria-busy` and live region on the log. Touches: `frontend/src/tabs/ChatTab.tsx`, `frontend/src/tabs/ChatTab.test.tsx`.
- [x] 6. **Previews tab states:** loading/status semantics, prerequisite precedence, generation and download announcements, per-cut retry, selection busy, image fallback, and blob download (no `<a download>`). Touches: `frontend/src/tabs/PreviewsTab.tsx`, `frontend/src/tabs/PreviewsTab.test.tsx`, `frontend/src/api.ts`.
- [x] 7. **Settings tab states:** unsaved badge, guard integration, dirty reset on success, provider/key hints, and test-result invalidation on edit. Touches: `frontend/src/tabs/SettingsTab.tsx`, `frontend/src/tabs/SettingsTab.test.tsx`, `frontend/src/App.tsx`.
- [x] 8. **Examples:** trim a real run into `docs/examples/transcript.json` and `docs/examples/panels.json`, add the final `docs/examples/C1.png`, and capture `docs/screenshots/{chat,previews,settings}.png` locally with masked keys. Add `docs/examples/notes.md` with the provenance and how to reproduce.
- [x] 9. **README:** installation (Python 3.12, Poetry, Node, front-end build), run with `kairo-web`, configuration through Settings vs `.env`, key storage and masking, the three-tab flow, `data/` layout and artifacts, architecture (core, API, agents, render), examples, test commands, limitations, and troubleshooting.
- [x] 10. **Clean-run validation and close:** run all suites and `ruff`, execute the checklist below on a clean data root, update `tech-stack.md` and `roadmap.md`, and record the results here.

## Validate
- Every state in the matrix is reachable in the app and asserted by a component test where it is deterministic; async failures are covered with `fetch` stubs.
- `pytest -q` and `npm test --prefix frontend` pass; `npm run build --prefix frontend` and `ruff check src tests` are clean.
- Changing a panel frame after a final render removes `data/outputs/<cut_id>.png`; a second change is a no-op; a missing file does not fail the request.
- Downloading a missing or stale output shows an alert and never opens a raw JSON tab; ZIP and single-PNG filenames are unchanged.
- Switching tabs or opening Clear with modified Settings asks before discarding; saving clears the badge; closing the window prompts.
- No screen exposes a secret value: Settings shows only presence/origin; screenshots are captured with masked keys.
- Clean run: fresh clone (or moved `data/`), install, build, `kairo-web`, upload a short video, transcribe, chat through cuts and panels, generate previews, pick frames, generate, download. All steps show their state without a blank screen.
- Repository contains no video, key, or runtime artifact: examples are JSON/PNG only, and `git status` stays clean after a manual run.

## Results

- **Python:** `pytest -q` → **230 passed**; `ruff check src tests` → clean.
- **Front-end:** `npm test --prefix frontend` → **69 passed at close; 74 after
  the toast addendum** (9 files); `npm run build --prefix frontend`
  (`tsc --noEmit` + Vite) → clean.
- **Examples:** `docs/examples/` contains the 41-segment transcript, one
  six-panel cut, and the 1080x1620 `C1.png`; `docs/screenshots/` has one
  capture per tab, produced against a throwaway data root with the keys unset
  (only presence is displayed).
- **Clean local run** on a fresh temporary data root with the real 175.7 s clip
  and a confirmed `panels.json` (3 cuts, 6 panels each):
  - `GET /api/state` → video and 41-segment transcript present, chat not started.
  - `POST /api/render/previews` → 3 ready cuts, 180 candidate frames in 38.2 s,
    `previews.outdated=false`.
  - `PUT .../C2/panels/1/selection` → persisted; `POST .../C2/render` → rendered
    in 1.2 s; `data/outputs/C2.png` = 983,317 bytes.
  - Image route → `200 image/png` with `Cache-Control: no-store`; download route →
    `attachment; filename="C2.png"`.
  - Changing the frame again cleared the output and **deleted** `C2.png`; a
    missing output returned `409 missing_output`.
  - Invalid upload (`.txt`) → `400 invalid_video`; ZIP download of two cuts →
    `kairo-previews.zip` with `C1.png` and `C2.png`; `/api/settings` returned key
    presence only; `/` served the built front-end with `200`.
- **Screenshots:** captured headlessly at 1440 px from the same code path; cut
  titles were normalized for the demo data, and no key or video is included.
- **Docs:** `README.md` rewritten; `.env.example` gained
  `KAIRO_MAX_VIDEO_SECONDS`; `tech-stack.md` updated for the stale-output
  cleanup, the state conventions, and the no-browser-e2e decision.

## Addendum (2026-11-28)

Owner request after close: show progress while previews are generated.

- `PreviewsTab` renders `BusySteps` ("Generating candidate frames" plus
  elapsed seconds) in the generation CTA, in the outdated banner, and in the
  regenerate dialog while the request runs.
- No API change: the request stays blocking and only one honest stage is shown,
  because the back-end does not report per-cut progress.
- Added a component test with a deferred `POST /api/render/previews` that
  asserts the step, the elapsed counter, the disabled action, and the success
  notice for the completed generation. `npm test` → **69 passed**.

## Addendum 2 (2026-11-28) — Toast feedback

Owner request: move success/confirmation feedback from inline banners to toasts
across the front-end.

- Added `ToastProvider` + `useToast`: bottom-right stack, at most 3, 5 s
  auto-dismiss, hover/focus pause, dismiss button, and a polite live region.
  Without a provider the hook is a no-op so tabs stay renderable in isolation.
- Success/confirmation messages now use toasts: Clear, video/transcript ready,
  previews ready, all images generated, download complete, and Settings saved.
- Failures and contextual warnings stay inline: load errors with retry,
  provider errors with **Open Settings**, download/selection errors, outdated
  or incomplete panels, and per-cut failures.
- Partial generation ("Generated 1 of 2 images…") stays inline because it
  carries the failure path; a fully successful generation becomes a toast.
- Tests: new `ToastProvider` suite covers show/dismiss, the 5 s timer, hover
  pause, the three-toast limit, and the no-provider fallback; tab tests render
  with the provider. `npm test` → **74 passed**; `npm run build` clean.

## Known limitations
- Progress is indeterminate by design; a real percentage would require a job/SSE contract.
- Transcription and team replies cannot be cancelled from the UI; they run to completion or error.
- The `beforeunload` prompt is browser-controlled and only appears once the user has interacted with the page.
- Screenshots are documentation, not automated visual regression tests.

## Out of scope
- Playwright or browser-based end-to-end automation.
- Streaming progress, cancellation, and background jobs.
- New providers, models, render styles, or layout changes.
- Multi-user, cloud, authentication, or packaging into an executable/installer.
