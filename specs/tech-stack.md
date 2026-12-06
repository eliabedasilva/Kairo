# Kairo — Tech Stack

## Runtime and Core

- Python >=3.12, Poetry, `src/` layout (`tool.poetry.packages = [{include="kairo", from="src"}]`).
- Development target: Windows + CPU. No GPU is required.

### Source layout
```
src/kairo/
  __init__.py
  api/                # FastAPI back-end (thin adapter over the core)
    __init__.py       #   re-exports `main` for the `kairo-web` entry point
    app.py            #   ASGI app factory, app state, static mount, launcher
    deps.py           #   non-blocking API mutation lock
    errors.py         #   stable JSON error contract + Phase 12 exception mapping
    schemas.py        #   Pydantic request/response models
    render_view.py    #   Previews read model: panels + render state -> API URLs
    routes/           #   one module per route group
      health.py
      run.py          #   state, video, transcribe, clear
      chat.py         #   persisted history, chat turn, default team runner
      settings.py     #   masked settings read/write + connection test
      render.py       #   preview, selection, final image, media, downloads
  agents/             # Agno agents, prompts, and the composed team
    agent_transcript.py
    agent_find.py
    agent_panels.py
    agent_team.py
    chat_store.py     #   Agno JsonDb store for the single chat session
    prompts.py
  run/                # (Phase 12) single-run state, fixed paths, lifecycle
    __init__.py
    paths.py          #   RunPaths and the fixed data layout
    state.py          #   RunState snapshot + OpenCV video probe
    workspace.py      #   start/replace, transcribe, clear artifacts, reset, lock
    errors.py         #   lifecycle exceptions for the API mapping
  transcript/         # audio -> timestamped segments
    transcribe.py
    segments.py       #   shared segment utilities used by the agents
  render/             # panels -> preview candidates -> final 2x3 image
    face.py           #   YuNet face detection + model download/cache
    frames.py         #   frame extraction, candidate sampling, panel crop
    preview.py        #   `render.json` builder + selection helpers
    compose.py        #   final grid composition from the selections
    grid.py           #   `render_grid` (2x3 + meme captions)
  config/             # local settings and provider factories
    settings.py
    providers.py
    checks.py         #   draft LLM/transcription connection checks
```

```text
frontend/src/
  App.tsx             # left-sidebar shell (three tabs), Clear, and themes
  api.ts              # typed fetch helpers and shared response types
  components/         # ConfirmDialog, StatusMessage, BusySteps, ErrorBoundary
  tabs/               # ChatTab, PreviewsTab (candidate grid), SettingsTab
  theme.ts            # dark/light theme persistence
  test/               # shared component-test fixtures
```

Rules of thumb: `api/` only adapts HTTP to the core; `run/` owns the single active run and the fixed artifact layout; `agents/` holds every Agno agent and their English prompts; `transcript/` and `render/` are pure core; `config/` is the only place that reads credentials or builds models. The tab modules stay thin and call `api.ts`; no router or global state library is planned for the local MVP.

### `openai-whisper` and Groq ASR — timestamped transcription
**Why:** standard `openai-whisper` is the local default (100% local, no API key or per-minute cost), while Groq ASR (`whisper-large-v3-turbo` by default) is supported as an opt-in cloud provider for fast cloud runs.
- Both providers return `segments: {start, end, text}`, the basis for selecting utterances and extracting frames.
- Audio is decoded/encoded to 16kHz mono via `ffmpeg` before transcription (avoiding large video uploads when calling Groq).
- **Rejected:** `faster-whisper` (removed after Phase 7 experiments due to instability and word-level errors on the target clips), `whisper.cpp` (C++ build complicates Windows setup).
- **Trade-off:** local `medium` weighs ~1.5 GB and runs on CPU; Groq requires `GROQ_API_KEY` and internet access.

### `opencv-python` — frame extraction and face detection
- `VideoCapture.set(timestamp)` → retrieve a frame at a video timestamp.
- Includes ffmpeg, so installing `ffmpeg.exe` separately on Windows is unnecessary.
- Face detection uses **YuNet (DNN)** through `cv2.FaceDetectorYN`, not Haar cascades: `opencv-python` 5.x removed `cv2.CascadeClassifier` and no longer ships the cascade XMLs, which silently disabled the old detector (`find_face_box` always returned `None`). The YuNet ONNX (~227 KB, MIT) is downloaded on first use into `models/yunet/` (git-ignored), cached in memory, and if it is unavailable the render falls back to fixed framing **with an explicit warning**.
- Panel crop rule: square with `side = min(width, height)`; `x` from the detected face-box center (clamped to the frame); `y = 0` on landscape frames and vertically centered only when the frame is taller than it is wide. No extra headroom.
- `moviepy` and manually invoking the `ffmpeg` binary were rejected for the current core (weight/complexity and Windows portability, respectively).

### Render pipeline (Phase 11) — preview artifacts + final image
Two deterministic stages, no LLM involved:
1. **Preview:** reads a confirmed cut from `data/transcripts/panels.json`, samples `render_candidate_count` (default 5, clamped to 1–10) candidate timestamps per panel with `list_candidates`, scores each with `score_frame` (sharpness + face bonus − exposure), crops every candidate with the panel crop rule, and writes them as `render_preview_size` (default 540x540) PNGs plus `data/outputs/render.json`.
2. **Final:** re-extracts the selected timestamp of each panel at native resolution, applies the same crop rule, and composes the 1080x1620 grid with `render_grid`.

`data/outputs/render.json` is the single state artifact: per cut, the six panels with verbatim text, the candidate list (`timestamp`, `score`, `face_box`, `fallback`, `image`), the selected index/timestamp, and the final `output` path. It never modifies `panels.json`, the transcript, or the reviewed transcript.

Outputs go to `data/outputs/preview/<cut_id>/p<n>_c<i>.png` (540x540) and `data/outputs/<cut_id>.png` (1080x1620). The video is passed explicitly to the render functions; a helper falls back to the single `data/videos/current.*` file.

### Single-run artifacts and Clear (Phase 12)
The app has one active video, so artifacts use fixed names instead of names derived from the video:

```text
data/videos/current.<ext>
data/transcripts/transcript.json
data/transcripts/suggestions.json
data/transcripts/reviewed.json
data/transcripts/candidates.json
data/transcripts/cuts.json
data/transcripts/panels.json
data/outputs/render.json
data/outputs/preview/<cut_id>/p<n>_c<i>.png
data/outputs/<cut_id>.png
data/chat/
data/settings.json
```

Clear semantics:
- **Clear (API):** deletes the persisted chat session from `data/chat/` with Agno's `delete_session` and then calls `RunWorkspace.clear_chat()` for the derived artifacts (`suggestions`, `reviewed`, `candidates`, `cuts`, `panels`, `render`, and `outputs`), while preserving the active video and `transcript.json`. The core workspace does not delete the chat store itself.
- A **new upload**, after confirmation, replaces the video and transcript, clears the derived artifacts, and clears the chat session after the upload succeeds.
- `data/settings.json` and the YuNet model cache are never cleared.
- The video keeps its original extension; only one `current.*` file exists at a time.
- Uploads are validated against `.mp4`, `.mov`, `.mkv`, `.avi`, and `.webm`, and against `max_video_seconds` (default 600, max 600, `KAIRO_MAX_VIDEO_SECONDS`). The limit is configurable through the same settings precedence as the render options.

### `Pillow` — image assembly and captions
- Pixel-perfect 1080x1620 2x3 grid, joined with no gaps.
- Meme captions require `draw.text(..., stroke_width, stroke_fill)` plus centered wrapping.
- Division of responsibilities: `OpenCV = captures frames / Pillow = assembles + captions`.

## Local Web App (approved)

- **Front-end:** React + TypeScript + Vite in `frontend/`, using npm with Node.js. Assistant replies render with `react-markdown` + `remark-gfm`. The shell is a fixed left sidebar with Chat, Previews, and Settings, a three-line toggle that hides the sidebar completely, a dark/light theme switch persisted in `localStorage`, and the global Clear at the bottom. Tab state lives in React; no router or state library is planned for the local MVP.
- **Back-end:** FastAPI in the thin adapter `src/kairo/api/app.py`, reusing the existing Python core; Uvicorn serves the ASGI app. Route groups cover health, run, chat, settings, and render.
- **API contract:** synchronous JSON routes with a stable `{"error": {"code", "message"}}` body. `python-multipart` handles video uploads. The Phase 13 routes are `GET /api/state`, `POST /api/video`, `POST /api/transcribe`, `GET /api/chat`, `POST /api/chat`, and `POST /api/clear`. Phase 14 adds `GET /api/settings`, `PUT /api/settings`, and `POST /api/settings/test`. Phase 15 adds the optional `force` flag to `POST /api/transcribe` and `POST /api/chat/start`. Phase 16 adds `GET /api/render`, `POST /api/render/previews`, `PUT /api/render/cuts/{cut_id}/panels/{panel_index}/selection`, `POST /api/render/cuts/{cut_id}/render`, candidate and final image routes, a single PNG download, and a ZIP download for multiple cuts.
- **Local launch:** the separate `kairo-web` command starts the app; the back-end serves the built front-end and opens the default browser.
- **Development:** run Vite and Uvicorn as separate servers to retain front-end hot reload.
- **Provider configuration:** centralized in `src/kairo/config/settings.py` with persistence in `data/settings.json` (git-ignored) and `.env` fallback loaded via `python-dotenv` (`load_dotenv`). The Settings tab edits the same values. Resolution precedence is `explicit argument > data/settings.json > environment variable (.env) > code default`. Plaintext at rest is an accepted trade-off for now; keys must not be returned to the front-end or written to logs. Render settings (`render_candidate_count`, `render_preview_size`) and `max_video_seconds` follow the same precedence. Phase 14 adds masked key reads (`configured` + source only), a validated write that keeps an empty secret and clears only listed keys without copying `.env` secrets into the file, and a non-persisted connection test (`config/checks.py`) that runs one minimal LLM completion and reports transcription readiness. Invalid values return `422 invalid_settings`; malformed bodies remain `422 invalid_request`.
- **Single run and chat persistence:** one active video and one chat. `ChatStore` wraps Agno's native `JsonDb` at `data/chat/` with the fixed session `kairo`. The team is rebuilt per chat request with that db/session. `ChatStore.history()` keeps only team-level runs (Agno also stores a member run with the same input/reply) and orders them chronologically, so each turn appears once. Clear calls `delete_session` and then clears the derived artifacts; the core workspace does not delete the chat store. `data/chat/started` is a marker owned by the workspace: `start_chat()` writes it after clearing the derived artifacts, and Clear/force/reset remove it, so `GET /api/state` can report `chat.started` and the tab can restore the right mode after a reload. `JsonDb` ships with Agno 3.1.12 and needs no additional dependency.
- **Chat tab (Phase 15, revised):** two modes. The start screen centers a dropzone and the **Use Video and Transcript Stored** action; choosing or dropping a video opens an inline confirmation, then the tab uploads (replacing with confirmation), transcribes, and calls `POST /api/chat/start`. The active conversation shows markdown assistant replies with an avatar, right-aligned user bubbles, and a rounded composer with an embedded send arrow. Clear is enabled only while `chat.started`, confirms, and returns to the start screen. Re-transcription (`force=true`) and the retry after a failed transcription live on the start screen and restart the chat.
- **Previews tab (Phase 16):** an explicit **Generate previews** action builds candidates for every confirmed cut; no auto-generation. Once previews exist, **Regenerate previews** rebuilds them with the current **Candidate frames per panel** value from Settings after confirmation, resetting the frame choices and final outputs. The tab shows one cut at a time from a checkbox list (all cuts checked by default) and a 2x3 grid. Each panel displays the selected candidate with `‹`/`›` arrows, an `n/N` counter, and a CSS caption overlay; every click persists through `set_selection`, clears the cut's final `output`, and deletes the old PNG immediately. **Generate images** renders only the checked cuts one request at a time, and the download is a single PNG or a ZIP when more than one cut is generated, fetched as a blob so API errors stay in the app. A `panels.json` newer than `render.json` shows an outdated banner and blocks generation; incomplete cuts are flagged and cannot be generated. Media routes resolve files under `data/outputs/` only and send `Cache-Control: no-store`.
- **State conventions (Phase 17):** status messages use one `role="status"` for progress/success and `role="alert"` for failures, with no optimistic success. Shared primitives (`StatusMessage`, `BusySteps`, `ToastProvider`, `ErrorBoundary`) keep the three tabs consistent; success/confirmation feedback is delivered through the app-wide toast queue (bottom-right, 5 s, max 3) while failures and contextual warnings stay inline. Blocking transcription and preview generation show steps plus elapsed seconds (no percentage or cancel). Settings guards unsaved changes on tab switch and on window close, and downloads fetch the file as a blob so API errors are shown in the app.
- Cloud deployment, multi-user support, authentication, distributed queues, and scale architecture are out of scope.

## Agent Frameworks and Providers

- Agno is the agent framework for the three specialized agents (`agents/agent_transcript.py`, `agents/agent_find.py`, and `agents/agent_panels.py`) and the Phase 10 agent team.
- Each agent phase (Phases 7–10) delivers an Agno agent builder (`build_*_agent -> Agent`) with dedicated tools that consume and persist standardized JSON artifacts, and all agent roles and instructions are centralized in `src/kairo/agents/prompts.py` in English.
- Providers: OpenRouter (`baidu/ernie-5.5-flash-preview:free`, default LLM provider), Groq (`openai/gpt-oss-120b`), and Ollama (`gpt-oss:120b-cloud`). Active providers, model ids, default language (`en`), and credentials are configured through `src/kairo/config/settings.py` (`data/settings.json` with `.env` fallback).
- Phases 7–9 define the individual agent contracts and quality criteria (transcript review in Phase 7, find in Phase 8, and panels in Phase 9); Phase 10 defines the team coordination, roles, tools, and shared context.
- The Phase 7 Transcript Review Agent proposes corrections as suggestions and applies only the changes the user approves or requests in chat, through a single apply tool. The original transcript is never modified. The agent is stateless: it is rebuilt on every chat message from the fixed `suggestions.json` / `reviewed.json` artifacts (no Agno session/database of its own), with the current review state injected as context. The Phase 8 Find Agent and the Phase 9 Panels Agent follow the same stateless propose/decide/finalize pattern (proposing cuts and 6-panel grids instead of rewriting text).
- The Phase 10 `Kairo Team` (`src/kairo/agents/agent_team.py`) pairs a stateful session coordinator (Agno `JsonDb` at `data/chat/`, keeping `add_history_to_context=True` and `add_team_history_to_members=True` for conversational continuity) with an uncached callable `members` factory (`cache_callables=False`) that rebuilds the three specialist agents and refreshes `PIPELINE STATE` from the fixed JSON artifacts on every turn. It powers the Chat tab (Phase 15). Clear deletes the persisted session and the derived artifacts.
- The legacy LangChain prototype was removed and is not a dependency or reference for the reworked agents.

## Quality

- `pytest` for the Python core, with fake fixtures and no model downloads/calls in automated tests.
- `ruff` for Python linting.
- Vitest + React Testing Library with jsdom for front-end component/interaction tests; browser end-to-end tests are not used (Phase 17 relies on the automated suites plus a recorded manual checklist).
- `httpx` as a development dependency for testing FastAPI endpoints.
- `Vitest` + React Testing Library cover the shell, Settings, Chat, and Previews flows with `fetch` stubs, including the forced re-transcription confirmation, Clear, candidate navigation, per-cut generation, downloads, render errors, blocking steps, unsaved-settings guards, and download failures.
- The main path (upload → transcribe → chat → preview → final) is covered with fakes/doubles in Phase 13 (API) and Phase 17 (end-to-end states and manual clean run), including removal of stale final images.

## Local Runtime

- The built front-end is served by the local FastAPI back-end; one documented command launches the app and opens the browser.
- The app's local data lives in `data/` (`videos/`, `transcripts/`, `outputs/`, `chat/`, and `settings.json`); `data/` is git-ignored except for documented examples.
- No Docker, cloud hosting, database server, or distributed queue is planned for the local MVP.

## Deferred to Phase Plans

- Chat transport is synchronous request/response in Phase 13; SSE/streaming remains a later option.
- Previews refinements beyond the one-cut-at-a-time layout and arrow navigation remain for later.
- Settings field layout and validation in Phase 14.
- Loading, progress, and error-state details across the three tabs, completed in Phase 17.
