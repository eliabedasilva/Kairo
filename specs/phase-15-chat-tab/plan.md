# Phase 15 — Chat Tab (revised flow)

## Goal

Rebuild the Chat tab as a two-mode experience: a simple start screen where the user drops a video and confirms “save and transcribe”, and an active chat screen with markdown replies and a rounded composer. Clear returns to the start screen while keeping the video and transcript, and a dedicated button starts a new chat from those stored artifacts.

## Context

- Phase 13 exposes upload, transcribe, chat history/turn, Clear, and `GET /api/state`; Phase 14 ships the sidebar and Settings.
- The first Chat tab implementation (run summary, inline dropzone, optimistic chat) works but does not match the intended flow and is replaced by this design.
- The forced re-transcription backend (`?force=true`) is already implemented.
- The one active run keeps `data/videos/current.*` and `data/transcripts/transcript.json` across Clear.

## Decisions (confirmed by the owner on 2026-11-24)

1. **Two modes:** the Chat tab shows either the start screen or the active conversation. The run summary, inline upload bar, and Transcribe buttons are removed from the conversation view.
2. **Upload and transcribe together:** choosing or dropping a video opens a small confirmation dialog (“save this video and start transcription”). Confirming uploads the file (with replacement warning when a run exists), transcribes it, and starts the chat. Failures stay on the start screen; if transcription fails, the video is kept and a retry action appears.
3. **Start screen actions:** a centered dropzone, a primary **Use Video and Transcript Stored** button (disabled with a hint when the pair is missing), and secondary actions when a stored video exists: **Transcribe stored video again** (with confirmation, clearing chat/artifacts) or **Transcribe video** when only the video is stored.
4. **Persisted mode:** a small marker in the chat directory (`data/chat/started`) is exposed as `chat.started` in `GET /api/state`. The start step writes it, Clear and forced re-transcription remove it. This makes a reload show the correct mode in any browser, independent of chat history.
5. **New route:** `POST /api/chat/start` requires a transcript, clears the chat session and derived artifacts, marks the chat as started, and returns the run state. The stored video and transcript are kept.
6. **Markdown:** assistant messages render with `react-markdown` plus `remark-gfm` (lists, tables, code, links). User messages render as plain text.
7. **Clear:** enabled only while a chat is started, confirmed in an inline dialog, and returns to the start screen. It removes the chat, the derived artifacts, and the started marker while keeping the video and transcript.
8. **Composer:** one rounded field with an embedded circular arrow button, Enter sends, Shift+Enter adds a line. It only exists in the conversation view, so it is always enabled for a started chat.
9. **Messages:** assistant rows show a small avatar and markdown content; user rows are right-aligned bubbles. Links open in a new tab.
10. **Tests:** route and workspace tests for the marker/start/Clear/force behavior; component tests with `fetch` stubs for both modes, upload confirmation, stored start, markdown rendering, errors, and Clear. No provider calls.

## API used

| Method | Path | Use |
|---|---|---|
| `GET` | `/api/state` | mode (`chat.started`), video/transcript availability |
| `POST` | `/api/video` | upload the chosen file, replacing after confirmation |
| `POST` | `/api/transcribe` | transcribe, or re-transcribe with `force` |
| `POST` | `/api/chat/start` | clear artifacts and mark the chat as started |
| `GET` | `/api/chat` | persisted conversation |
| `POST` | `/api/chat` | one turn |
| `POST` | `/api/clear` | remove chat/artifacts/marker, keep video and transcript |

Contract changes: `chat.started` in the state, the new start route, and the existing `force` flag on transcribe.

## UI

- **Start screen:** vertically centered content; a large rounded dropzone with an upload arrow and “Choose a file or drag it here”; the primary stored-start button and its secondary actions; inline errors; no title or run summary.
- **Confirmation dialog:** explains that the video will be saved and transcribed, and warns when it will replace the current run.
- **Conversation:** messages only, assistant with avatar and markdown, user right-aligned; pending indicator while a turn runs; empty state when the chat has no messages yet.
- **Composer:** rounded container, borderless textarea, circular arrow send button at the right.
- **Clear:** sidebar action enabled only for a started chat; after clearing, the tab returns to the start screen.

## Tasks

- [x] 1. **Design & contracts (owner-guided)** — confirm the two modes, the persisted `chat.started` marker, the start route, markdown, stored-start behavior, and the Clear/retranscribe placement.
- [x] 2. **Chat-active marker and start route** — add `RunPaths.chat_started`, write it in a new `RunWorkspace.start_chat()`, remove it in Clear/force/reset, expose `chat.started` in the state, add `POST /api/chat/start`, and cover the route and marker lifecycle with tests. Touches: `src/kairo/run/`, `src/kairo/api/`, `tests/run/`, `tests/api/`.
- [x] 3. **Front-end dependencies and API client** — add `react-markdown` and `remark-gfm`, update lockfiles, add the start-chat helper and `chat.started` to the state type. Touches: `frontend/package.json`, `frontend/src/api.ts`.
- [x] 4. **Start screen** — build the centered dropzone, confirmation dialog, upload→transcribe→start sequence, stored-start button with disabled hint, retry and re-transcribe actions, and their tests. Touches: `frontend/src/tabs/ChatTab.tsx`, `frontend/src/components/`.
- [x] 5. **Conversation view** — markdown messages with avatar, user bubbles, pending state, rounded composer with arrow send, and the two-mode switch after start/Clear. Touches: `frontend/src/tabs/ChatTab.tsx`, `frontend/src/App.tsx`, `frontend/src/app.css`.
- [x] 6. **Shell Clear wiring** — enable Clear only when `chat.started`, keep the confirmation dialog, and return the tab to the start screen after success; cover the flow. Touches: `frontend/src/App.tsx`, `frontend/src/tabs/ChatTab.tsx`.
- [x] 7. **Validation and close** — run both suites, exercise the flow locally, update `tech-stack.md` and `roadmap.md`, and record the result here.

## Validate

- `poetry run pytest -q`, `poetry run ruff check src tests`, `npm test --prefix frontend`, and `npm run build --prefix frontend` are green.
- Fresh state: the Chat tab shows the start screen, “Use Video and Transcript Stored” is disabled with a hint, and Clear is disabled.
- Choosing/dropping a video opens the confirmation; cancelling leaves everything untouched; confirming uploads, transcribes, marks the chat started, and shows the conversation.
- With an existing run, the dialog warns about replacement; confirming replaces video and transcript and starts a clean chat.
- A transcription failure keeps the uploaded video and offers a retry on the start screen.
- Reloading a started chat returns to the conversation; reloading after Clear returns to the start screen.
- Clear removes the chat, artifacts, and marker, keeps the video/transcript, and enables “Use Video and Transcript Stored”.
- Stored start opens an empty conversation and preserves video/transcript; re-transcribe from the start screen asks for confirmation and restarts the chat.
- Assistant messages render markdown (bold, lists, code) and links open in a new tab; no raw HTML is injected.
- No provider is called by automated tests.

## Validation result

- `poetry run pytest -q` → **199 passed**; `poetry run ruff check src tests` clean.
- `npm test --prefix frontend` → **28 passed**; `npm run build --prefix frontend` clean.
- Backend tests cover the started marker lifecycle: start route, Clear, forced re-transcription, video replacement, missing transcript, and the `chat.started` snapshot.
- Manual run against a temporary data root (port 8001): the start screen shows the dropzone, enables “Use Video and Transcript Stored”, offers re-transcription, and keeps Clear disabled. Dropping a file opens the save-and-transcribe dialog with the replacement warning, and cancelling sends no request. “Use Video and Transcript Stored” switches to the conversation with the rounded composer and enables Clear; Clear returns to the start screen with the marker removed and the video/transcript kept.
- Component tests cover both modes, the upload confirmation, the transcription-failure retry, stored start, forced re-transcription, markdown (bold, list, link with `target="_blank"`), pending replies, and errors. No provider or Whisper model was run.
- New dependencies: `react-markdown` and `remark-gfm`.

## Out of scope

- Previews tab content, render routes, and downloads (Phase 16).
- Streaming/SSE turns, cancellation, and progress events (Phase 17 and later).
- Editing messages, multiple runs or chats, and changes to the agent team contracts.
