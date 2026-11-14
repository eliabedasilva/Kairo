# Kairo — Tech Stack

## Runtime and Core

- Python >=3.12, Poetry, `src/` layout (`tool.poetry.packages = [{include="kairo", from="src"}]`).
- Development target: Windows + CPU. No GPU is required.

### `faster-whisper` — timestamped transcription
**Why:** a Whisper reimplementation using CTranslate2, 3–4x faster than `openai-whisper` and runs on CPU with `int8`.
- 100% local, with no API key, per-minute cost, or data sent to third parties.
- Directly returns `segments: {start, end, text}`, the basis for selecting utterances and extracting frames.

**Rejected:** original `openai-whisper` (slow on CPU), `whisper.cpp` (fast, but its C++ build complicates setup), Whisper API / AssemblyAI (recurring cost, API key, and internet required).

**Trade-off:** `small` is fast but can miss slang and names. `medium` is more accurate and weighs about 1.5 GB. The current pipeline uses `medium` with a flag to change it.

### `opencv-python` — frame extraction
- `VideoCapture.set(timestamp)` → retrieve a frame at a video timestamp.
- Includes ffmpeg, so installing `ffmpeg.exe` separately on Windows is unnecessary.
- The existing frame pipeline uses a built-in Haar cascade (`cv2.data.haarcascades`) and a center-crop fallback when no face is found.
- `moviepy` and manually invoking the `ffmpeg` binary were rejected for the current core (weight/complexity and Windows portability, respectively).

### `Pillow` — image assembly and captions
- Pixel-perfect 1080x1620 2x3 grid, joined with no gaps.
- Meme captions require `draw.text(..., stroke_width, stroke_fill)` plus centered wrapping.
- Division of responsibilities: `OpenCV = captures frames / Pillow = assembles + captions`.

## Local Web App (approved)

- **Front-end:** React + TypeScript + Vite in `frontend/`, using npm with Node.js.
- **Back-end:** FastAPI in the thin adapter `src/kairo/api.py`, reusing the existing Python core; Uvicorn serves the ASGI app.
- **Local launch:** the separate `kairo-web` command starts the app; the back-end serves the built front-end and opens the default browser. The existing video CLI remains unchanged.
- **Development:** run Vite and Uvicorn as separate servers to retain front-end hot reload.
- **Direct-generation jobs:** `POST /api/jobs` accepts a video and language and returns a job ID; the front-end polls for status. Progress includes the current stage and elapsed time, with approximate remaining time only when reasonably available (no fabricated percentage). Results include a local URL per image for preview/download. Job state is in memory, while generated files remain in `data/outputs/`; there is no in-app history or recovery after restart.
- **Provider configuration:** approved runtime dependency `python-dotenv`, using `load_dotenv` to load a project-root `.env` file. `.env` is ignored by Git and `.env.example` contains placeholders. Plaintext at rest is an accepted trade-off for now; keys must not be returned to the front-end or written to logs.
- Cloud deployment, multi-user support, authentication, distributed queues, and scale architecture are out of scope.

## Agent Frameworks and Providers

- Agno is the agent framework for the four specialized agents (transcript quality control and correction, `agent_find`, `agent_rank`, and `panels`) and the Phase 11 agent team.
- Agents return Pydantic structured outputs; code validates contracts, derives transcript text/timestamps, and persists results. Persistence is not delegated to agent tools.
- Providers: Ollama is the default (local or cloud models) and OpenRouter/Groq are opt-in via environment variables. Model ids are configurable through environment variables.
- Phases 7–10 define the individual agent contracts and quality criteria (transcript QC/correction in Phase 7, find in Phase 8, rank in Phase 9, and panels in Phase 10); Phase 11 defines the team coordination, roles, tools, and shared context.
- The Agno agent team powers both the chat-guided flow (Phase 12) and the direct-generation flow (Phase 13).
- The legacy LangChain prototype was removed and is not a dependency or reference for the reworked agents.

## CLI

- `typer` remains as a technical/advanced interface, not the primary product experience.
- Existing command shape: `kairo video.mp4 -o saida.png --grid 2x3 --provider ollama|openrouter|off`.
- Type hints generate `--help` automatically. `argparse` and direct `click` usage were previously rejected in favor of Typer.

## Quality

- `pytest` for the Python core, with fake fixtures and no model downloads/calls in automated tests.
- `ruff` for Python linting.
- Vitest + React Testing Library with jsdom for initial front-end component/interaction tests; consider browser end-to-end tests when the user flows are implemented.
- `httpx` as a development dependency for testing FastAPI endpoints.

## Local Runtime

- The built front-end is served by the local FastAPI back-end; one documented command launches the app and opens the browser.
- No Docker, cloud hosting, database, or distributed queue is planned for the local MVP.
