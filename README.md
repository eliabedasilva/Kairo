# Kairo

Local web app that turns one short video into a six-panel 2x3 image with meme
captions. You drop a video, confirm the cuts and panels in a chat with an Agno
agent team, pick one frame per panel, and download the 1080x1620 PNG.

![Previews tab](docs/screenshots/previews.png)

## What it does

Kairo keeps **one active run** at a time:

1. **Chat** — drop a short video, confirm that it should be saved and
   transcribed, then talk to the agent team to review the transcript, confirm
   cuts, and build the six panels. Replies render as markdown.
2. **Previews** — generate candidate frames for every confirmed cut, choose one
   frame per panel, render the final 1080x1620 image, and download it.
3. **Settings** — providers, models, language, render options, and API keys.

Success confirmations appear as toasts in the bottom-right corner; errors and
contextual warnings stay inline with their retry actions.

Rendering is deterministic and LLM-free: OpenCV extracts the frames, YuNet
finds faces, and Pillow composes the grid. The agent team only proposes
transcript fixes, cuts, and panels.

**Clear** deletes the conversation and everything derived from it while keeping
the video and the raw transcript. Uploading a new video replaces the active run
after confirmation and resets everything derived from the previous one.

## Requirements

- Windows 10/11 (tested), or another OS with the same tools on `PATH`
- Python 3.12+
- [Poetry](https://python-poetry.org/)
- Node.js 20+ and npm (to build the front-end)
- [FFmpeg](https://ffmpeg.org/) available as `ffmpeg` (audio extraction for
  transcription)
- Optional: [Ollama](https://ollama.com/) if you want a local LLM instead of
  OpenRouter, Groq, or Google AI Studio
- Internet on the first run: Whisper downloads its model when you transcribe,
  and the YuNet face model is downloaded when previews are first generated

## Install

```powershell
poetry install
npm ci --prefix frontend
npm run build --prefix frontend
```

`kairo-web` serves the built front-end from `frontend/dist`; it refuses to start
without that build.

## Run

```powershell
poetry run kairo-web
```

The server listens on `http://127.0.0.1:8000` and opens the app in your browser.
Keep the terminal open; `Ctrl+C` stops it.

## First configuration

Open **Settings**. Everything there is saved to `data/settings.json`:

| Area | Options |
|---|---|
| LLM | OpenRouter, Groq, Google AI Studio, or Ollama; the model per provider |
| Transcription | Local Whisper (CPU) or Groq; model and language |
| Render | Candidate frames per panel (1–10), preview size (64–1080 px), maximum video length (1–600 s) |

Use **Test connection** to check the LLM and transcription providers with the
draft values before saving.

### Keys

- Keys typed in Settings are written to `data/settings.json`, which is
  gitignored. They are stored as plain text on your machine.
- Keys can also come from `.env` (see `.env.example`). Copy it to `.env` and
  fill in `OPENROUTER_API_KEY`, `GROQ_API_KEY`, or `GOOGLE_API_KEY`.
- Google AI Studio uses Gemini through the Google AI Studio API key. Free-tier
  quotas vary by model and are shown in AI Studio; the default
  `gemini-3.5-flash-lite` model is suitable for low-volume testing.
- Precedence: `data/settings.json` > environment/`.env` > defaults. A key from
  `.env` is reported as such and is never copied into the settings file.
- The API never returns a key: Settings only shows whether a key is configured
  and where it comes from.
- Ollama needs no API key; set the host only if it is not the default.

`.env` variables (all optional):

| Variable | Default |
|---|---|
| `KAIRO_TRANSCRIBE_PROVIDER` | `local` |
| `KAIRO_WHISPER_MODEL` | `medium` |
| `KAIRO_GROQ_WHISPER_MODEL` | `whisper-large-v3-turbo` |
| `KAIRO_LANGUAGE` | `en` |
| `KAIRO_RENDER_CANDIDATE_COUNT` | `5` |
| `KAIRO_RENDER_PREVIEW_SIZE` | `540` |
| `KAIRO_MAX_VIDEO_SECONDS` | `600` |
| `KAIRO_LLM_PROVIDER` | `openrouter` |
| `KAIRO_OLLAMA_MODEL` | `gpt-oss:120b-cloud` |
| `KAIRO_OPENROUTER_MODEL` | `baidu/ernie-5.5-flash-preview:free` |
| `KAIRO_GROQ_MODEL` | `openai/gpt-oss-120b` |
| `KAIRO_GOOGLE_MODEL` | `gemini-3.5-flash-lite` |
| `OLLAMA_HOST` | Ollama default |
| `OPENROUTER_API_KEY` | unset |
| `GROQ_API_KEY` | unset |
| `GOOGLE_API_KEY` | unset |

## The flow

### Chat

1. Drop an MP4, MOV, MKV, AVI, or WebM file (or choose it) and confirm. Kairo
   validates the duration and format, saves it as `data/videos/current.*`,
   transcribes it, and starts the chat.
2. Ask the team to review the transcript. It proposes conservative corrections
   and applies only what you approve.
3. Ask for cuts, discuss them, and confirm the ones you want.
4. Ask for the six panels of a cut. Each panel gets a timestamp and a verbatim
   caption.

The chat is one persisted conversation; reloading the page keeps it. **Use
Video and Transcript Stored** starts a clean conversation from the stored video
and transcript. **Transcribe stored video again** replaces the transcript (with
a confirmation) and clears everything derived from it.

### Previews

1. **Generate previews** builds up to ten cropped candidate frames per panel for
   every confirmed cut. While it runs, the tab shows the current step and the
   elapsed time.
2. Check the cuts you want, pick a frame per panel with `‹` / `›`, and use
   **Generate images**.
3. **Download image** saves one PNG; with several cuts selected it downloads a
   ZIP with `<cut_id>.png` entries.

Changing a frame after generating invalidates that cut's image, deletes the old
PNG, and asks you to generate it again. When `panels.json` is newer than the
previews, the tab asks you to regenerate them first.

### Clear

**Clear** in the sidebar deletes the chat, transcript review, cuts, panels,
previews, and final images. The video and raw transcript stay, so you can start
a new chat from them.

## Example artifacts

- `docs/examples/transcript.json` — raw transcription excerpt
- `docs/examples/panels.json` — one confirmed cut with six panels
- `docs/examples/C1.png` — final 1080x1620 image
- `docs/examples/notes.md` — provenance and how to reproduce

Screenshots: [Chat](docs/screenshots/chat.png),
[Previews](docs/screenshots/previews.png),
[Settings](docs/screenshots/settings.png).

## Data layout

Everything lives under `data/` (gitignored except when you copy examples out):

| Path | Content |
|---|---|
| `data/videos/current.<ext>` | the single active video |
| `data/transcripts/transcript.json` | raw segments: `start`, `end`, `text` |
| `data/transcripts/suggestions.json` | transcript review suggestions |
| `data/transcripts/reviewed.json` | approved/rejected review decisions |
| `data/transcripts/candidates.json` | proposed cuts |
| `data/transcripts/cuts.json` | confirmed cuts |
| `data/transcripts/panel_candidates.json` | proposed panels |
| `data/transcripts/panels.json` | final six panels per confirmed cut |
| `data/outputs/render.json` | previews, candidates, and selections per cut |
| `data/outputs/preview/<cut_id>/pN_cM.png` | candidate frames |
| `data/outputs/<cut_id>.png` | final 1080x1620 images |
| `data/chat/` | Agno `JsonDb` session, runs, and the chat-started marker |
| `data/settings.json` | saved settings and keys |
| `models/yunet/` | downloaded YuNet ONNX model |

## Architecture

```
React + Vite (front-end)
  |  fetch JSON + media
FastAPI (src/kairo/api)
  |  single-run lifecycle, chat, settings, render routes
Kairo core (src/kairo)
  |-- run/        fixed paths, run state, save/replace/transcribe/clear
  |-- transcript/ openai-whisper (local) or Groq, segment handling
  |-- agents/     Transcript Review, Find, Panels + Agno team, chat store
  `-- render/     frame extraction, YuNet crop, preview, 2x3 grid
```

- One process, one user, one active run; no cloud services beyond the LLM and
  transcription providers you configure.
- The chat is a single Agno session persisted with `JsonDb` in `data/chat/`.
- Previews and the final image are deterministic; the same selections produce
  the same PNG.

## Tests

```powershell
poetry run pytest -q
poetry run ruff check src tests
npm test --prefix frontend
npm run build --prefix frontend
```

Python tests use fake videos, fake providers, and tiny PNG fixtures: no model
download and no provider call. Front-end tests stub `fetch` and use jsdom.

## Limitations

- Single user, local only; no authentication, multi-user, or cloud deployment.
- One active video; a new upload replaces the run and its artifacts.
- Maximum video length is 600 s by default and cannot exceed 600 s in Settings.
  Longer transcripts also mean more tokens for the agent team; very long videos
  can be slow to transcribe and expensive to review.
- Transcription and preview generation are blocking requests: the UI shows the
  step and elapsed time, but there is no percentage and no cancel button.
- The agent quality depends on the configured model; provider outages appear as
  errors with a link back to Settings. Google AI Studio free tier has low daily
  request limits; prefer Flash-Lite for repeated tests.
- The first local transcription loads/downloads a Whisper model and runs on CPU,
  which can take a while for `medium`.
- If the YuNet model cannot be downloaded, face detection degrades to fixed
  framing (a warning is logged) instead of failing the render.
- Output is fixed to the 1080x1620 2x3 grid with yellow outlined captions.
- Changing a frame deletes that cut's old final PNG, but a file locked by another
  process may remain until it is unlocked.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `The front-end build is missing.` | `npm ci --prefix frontend` then `npm run build --prefix frontend` |
| App says the local server is not responding | Start `poetry run kairo-web`; use **Retry** in the banner |
| `ffmpeg` not found or transcription fails immediately | Install FFmpeg and make sure `ffmpeg` is on `PATH` |
| `video is …s; the maximum is …s` | Shorten the clip or raise **Maximum video length** (up to 600 s) |
| `unsupported video format` | Use MP4, MOV, MKV, AVI, or WebM |
| `Transcription failed. Check the provider settings` | Fix the model/key in Settings and run **Test connection** |
| `The chat provider failed` | Check the LLM provider, model, key, and `OLLAMA_HOST`; then retry |
| Port 8000 already in use | Stop the other process or free the port, then start `kairo-web` again |
| First preview or transcription is slow | The model is being downloaded/loaded; later runs reuse it |

## Repository layout

```
frontend/        React + Vite app and tests
src/kairo/       core, agents, API, and render pipeline
tests/           Python tests with fakes and fixtures
specs/           mission, tech stack, roadmap, and phase plans
docs/            mockups, examples, screenshots, and review artifacts
data/            local runtime data (ignored)
models/          downloaded face model (ignored)
```

## Status

Phases 0–17 of `specs/roadmap.md` are implemented: transcription, specialist
agents, agent team, deterministic render, single-run core, run API, the
three-tab app, and local delivery.
