# Kairo — Tech Stack

## Runtime and Core

- Python >=3.12, Poetry, `src/` layout (`tool.poetry.packages = [{include="kairo", from="src"}]`).
- Development target: Windows + CPU. No GPU is required.

### `openai-whisper` and Groq ASR — timestamped transcription
**Why:** standard `openai-whisper` is the local default (100% local, no API key or per-minute cost), while Groq ASR (`whisper-large-v3-turbo` by default) is supported as an opt-in cloud provider for fast cloud runs.
- Both providers return `segments: {start, end, text}`, the basis for selecting utterances and extracting frames.
- Audio is decoded/encoded to 16kHz mono via `ffmpeg` before transcription (avoiding large video uploads when calling Groq).
- **Rejected:** `faster-whisper` (removed after Phase 7 experiments due to instability and word-level errors on the target clips), `whisper.cpp` (C++ build complicates Windows setup).
- **Trade-off:** local `medium` weighs ~1.5 GB and runs on CPU; Groq requires `GROQ_API_KEY` and internet access.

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
- **Provider configuration:** centralized in `src/kairo/settings.py` with persistence in `data/settings.json` (git-ignored) and `.env` fallback loaded via `python-dotenv` (`load_dotenv`). Resolution precedence is `explicit argument > data/settings.json > environment variable (.env) > code default`. Plaintext at rest is an accepted trade-off for now; keys must not be returned to the front-end or written to logs.
- Cloud deployment, multi-user support, authentication, distributed queues, and scale architecture are out of scope.

## Agent Frameworks and Providers

- Agno is the agent framework for the four specialized agents (transcript quality control and correction, `agent_find`, `agent_rank`, and `panels`) and the Phase 11 agent team.
- Agents return Pydantic structured outputs; code validates contracts, derives transcript text/timestamps, and persists results. Persistence is not delegated to agent tools.
- Providers: Groq (`openai/gpt-oss-120b`), Ollama (`gpt-oss:120b-cloud`), and OpenRouter (`baidu/ernie-5.5-flash-preview:free`), with Groq as the default LLM provider. Active providers, model ids, default language (`en`), and credentials are configured through `src/kairo/settings.py` (`data/settings.json` with `.env` fallback).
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
