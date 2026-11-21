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
    app.py            #   ASGI app, static mount, `kairo-web` launcher
    routes/           #   one module per route group
      health.py
  agents/             # Agno agents, prompts, and the composed team
    agent_transcript.py
    agent_find.py
    agent_panels.py
    agent_team.py
    prompts.py
  transcript/         # audio -> timestamped segments
    transcribe.py
    segments.py       #   shared segment utilities used by the agents
  render/             # panels -> preview candidates -> final 2x3 image
    face.py           #   YuNet face detection + model download/cache
    frames.py         #   frame extraction, candidate sampling, panel crop
    preview.py        #   `*.render.json` builder + selection helpers
    compose.py        #   final grid composition from the selections
    grid.py           #   `render_grid` (2x3 + meme captions)
  config/             # local settings and provider factories
    settings.py
    providers.py
```
Rules of thumb: `api/` only adapts HTTP to the core; `agents/` holds every Agno agent and their English prompts; `transcript/` and `render/` are pure core; `config/` is the only place that reads credentials or builds models.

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
1. **Preview:** reads a confirmed cut from `<name>.panels.json`, samples `render_candidate_count` (default 5, clamped to 1–7) candidate timestamps per panel with `list_candidates`, scores each with `score_frame` (sharpness + face bonus − exposure), crops every candidate with the panel crop rule, and writes them as `render_preview_size` (default 540x540) PNGs plus `<name>.render.json`.
2. **Final:** re-extracts the selected timestamp of each panel at native resolution, applies the same crop rule, and composes the 1080x1620 grid with `render_grid`.

`<name>.render.json` is the single state artifact: per cut, the six panels with verbatim text, the candidate list (`timestamp`, `score`, `face_box`, `fallback`, `image`), the selected index/timestamp, and the final `output` path. It never modifies `*.panels.json`, the transcript, or the reviewed transcript.

Outputs go to `data/outputs/<name>/preview/<cut_id>/p<n>_c<i>.png` (540x540) and `data/outputs/<name>/<cut_id>.png` (1080x1620). The video is passed explicitly to the render functions; a helper falls back to `data/videos/<name>.mp4|mov|mkv`.

### `Pillow` — image assembly and captions
- Pixel-perfect 1080x1620 2x3 grid, joined with no gaps.
- Meme captions require `draw.text(..., stroke_width, stroke_fill)` plus centered wrapping.
- Division of responsibilities: `OpenCV = captures frames / Pillow = assembles + captions`.

## Local Web App (approved)

- **Front-end:** React + TypeScript + Vite in `frontend/`, using npm with Node.js.
- **Back-end:** FastAPI in the thin adapter `src/kairo/api/app.py`, reusing the existing Python core; Uvicorn serves the ASGI app.
- **Local launch:** the separate `kairo-web` command starts the app; the back-end serves the built front-end and opens the default browser.
- **Development:** run Vite and Uvicorn as separate servers to retain front-end hot reload.
- **Provider configuration:** centralized in `src/kairo/config/settings.py` with persistence in `data/settings.json` (git-ignored) and `.env` fallback loaded via `python-dotenv` (`load_dotenv`). Resolution precedence is `explicit argument > data/settings.json > environment variable (.env) > code default`. Plaintext at rest is an accepted trade-off for now; keys must not be returned to the front-end or written to logs. Render settings (`render_candidate_count`, `render_preview_size`) follow the same precedence.
- Cloud deployment, multi-user support, authentication, distributed queues, and scale architecture are out of scope.

## Agent Frameworks and Providers

- Agno is the agent framework for the three specialized agents (`agents/agent_transcript.py`, `agents/agent_find.py`, and `agents/agent_panels.py`) and the Phase 10 agent team.
- Each agent phase (Phases 7–10) delivers an Agno agent builder (`build_*_agent -> Agent`) with dedicated tools that consume and persist standardized JSON artifacts, and all agent roles and instructions are centralized in `src/kairo/agents/prompts.py` in English.
- Providers: OpenRouter (`baidu/ernie-5.5-flash-preview:free`, default LLM provider), Groq (`openai/gpt-oss-120b`), and Ollama (`gpt-oss:120b-cloud`). Active providers, model ids, default language (`en`), and credentials are configured through `src/kairo/config/settings.py` (`data/settings.json` with `.env` fallback).
- Phases 7–9 define the individual agent contracts and quality criteria (transcript review in Phase 7, find in Phase 8, and panels in Phase 9); Phase 10 defines the team coordination, roles, tools, and shared context.
- The Phase 7 Transcript Review Agent proposes corrections as suggestions and applies only the changes the user approves or requests in chat, through a single apply tool. The original transcript is never modified. The agent is stateless: it is rebuilt on every chat message from `*.suggestions.json` / `*.reviewed.json` (no Agno session/database), with the current review state injected as context. The Phase 8 Find Agent and the Phase 9 Panels Agent follow the same stateless propose/decide/finalize pattern (proposing cuts and 6-panel grids instead of rewriting text).
- The Phase 10 `Kairo Team` (`src/kairo/agents/agent_team.py`) pairs a stateful session coordinator (`InMemoryDb` with `add_history_to_context=True` and `add_team_history_to_members=True` for conversational continuity) with an uncached callable `members` factory (`cache_callables=False`) that rebuilds the three specialist agents and refreshes `PIPELINE STATE` from the JSON artifacts on every turn. It powers the chat-guided flow (Phase 12).
- The legacy LangChain prototype was removed and is not a dependency or reference for the reworked agents.

## Quality

- `pytest` for the Python core, with fake fixtures and no model downloads/calls in automated tests.
- `ruff` for Python linting.
- Vitest + React Testing Library with jsdom for initial front-end component/interaction tests; consider browser end-to-end tests when the user flow is implemented.
- `httpx` as a development dependency for testing FastAPI endpoints.

## Local Runtime

- The built front-end is served by the local FastAPI back-end; one documented command launches the app and opens the browser.
- No Docker, cloud hosting, database, or distributed queue is planned for the local MVP.
