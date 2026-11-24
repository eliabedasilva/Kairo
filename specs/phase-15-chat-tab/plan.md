# Phase 15 — Chat Tab

## Goal

Make the Chat tab the working entry point of the app: upload one video with replace confirmation, transcribe it on demand (and re-transcribe after changing language/model), review the transcript, cuts, and panels in the persisted conversation, and Clear the chat while keeping the video and transcript.

## Context

- Phase 13 exposes the run lifecycle (`GET /api/state`, `POST /api/video`, `POST /api/transcribe`, `GET/POST /api/chat`, `POST /api/clear`) and persists the single chat with Agno `JsonDb`.
- Phase 14 ships the fixed sidebar, the Settings tab, and the Chat/Previews placeholders; the global Clear is rendered but disabled.
- `GET /api/state` already reports video metadata, transcript segments, review counts, cut counts, panel counts, render artifacts, and chat existence.
- `POST /api/chat` returns the reply, the member that answered, and the team state; turns are synchronous (no streaming yet).
- `RunWorkspace.transcribe(force=True)` already replaces `transcript.json` and clears the derived artifacts; the route only needs to expose it and clear the chat session.

## Decisions (confirmed by the owner on 2026-11-24)

1. **Upload:** a dropzone plus file picker, with a client-side extension check (`.mp4`, `.mov`, `.mkv`, `.avi`, `.webm`). Duration and format remain enforced by the server and its message is shown as-is. When `/api/state` reports an active video, the upload opens an inline confirmation before sending `replace=true`.
2. **Transcription keeps the saved transcript by default** and offers **Transcribe again** when one exists, so a language or model change in Settings can take effect. Re-transcribing requires an inline confirmation, replaces `transcript.json`, and clears the chat plus every derived artifact (review, cuts, panels, render); the video is preserved. The chat is cleared because it refers to the old text.
3. **Sending:** the user bubble appears immediately after Enter (Shift+Enter adds a line), with a pending indicator until the reply arrives. On failure the composer keeps the text, an error banner appears, and nothing is duplicated. Messages render as plain text, preserving line breaks.
4. **Run summary:** a compact card above the conversation, fed by `GET /api/state` only and refreshed after upload, transcribe, each turn, and Clear. It shows the video, transcript segments, review counts, finalized cuts, and finalized panels. The chat reply and member drive the assistant bubble only.
5. **Clear:** owned by the shell, which enables the sidebar action, asks for confirmation in an inline dialog, calls `POST /api/clear`, and signals the Chat tab to reload the conversation and state. Because the transcript is preserved, chatting stays available after Clear.
6. **Errors:** stable codes drive the UI — `active_run` opens the replace confirmation, `missing_transcript` explains the composer prerequisite, `busy` and `provider_error` show a banner, and `invalid_video`/`video_too_long` stay next to the upload.
7. **No polling:** state refreshes only after user actions; progress and automatic refresh belong to Phase 17.
8. **Shared pieces:** a small reusable confirmation dialog and run-summary component live under `frontend/src/components/` so Phase 16 can reuse them.
9. **Tests:** component and flow tests with `fetch` stubs (upload, transcribe, forced transcribe, chat, Clear, errors); no provider calls. Back-end behavior is covered with temporary run roots.

## API used

| Method | Path | Use |
|---|---|---|
| `GET` | `/api/state` | run summary after every action |
| `POST` | `/api/video` | upload, with `replace` after confirmation |
| `POST` | `/api/transcribe` | transcribe, or re-transcribe with `force` |
| `GET` | `/api/chat` | persisted conversation on mount and after Clear |
| `POST` | `/api/chat` | one turn, reply, member |
| `POST` | `/api/clear` | clear the chat and derived artifacts |

The only contract change is `force` on `POST /api/transcribe` (default `false`, so existing clients keep working).

## UI

- **Header of the tab:** video name, duration, and status chips (transcript, cuts, panels).
- **Conversation:** persisted messages with role styling; assistant messages show the responding member; a pending indicator while a turn runs.
- **Composer:** multiline input and send button, disabled with a clear hint until a transcript exists; shows the `missing_transcript` reason when relevant.
- **Upload/transcribe:** file picker/dropzone, Transcribe and Transcribe again buttons with their states, and inline errors.
- **Sidebar Clear:** enabled with an inline confirmation; after success the conversation is empty and the video/transcript remain.

## Tasks

- [x] 1. **Design & contracts (owner-guided)** — confirm the decisions above, the forced re-transcription semantics, the UI layout, and the Clear ownership.
- [ ] 2. **Forced re-transcription backend** — expose `force` on the transcribe route and clear the chat session after a successful forced transcription; cover the forced path (transcript replaced, artifacts and chat gone, video kept), the default idempotent path, and failures leaving the current state usable. Touches: `src/kairo/api/routes/run.py`, `tests/api/`.
- [ ] 3. **API client and types** — add typed helpers for state, upload, transcribe (with `force`), chat history/turn, and Clear, with error mapping. Touches: `frontend/src/api.ts`, `frontend/src/test/`.
- [ ] 4. **Upload and transcription** — build the dropzone/picker, replace and re-transcribe confirmations, Transcribe button states, and the run summary card; cover success, replace, forced re-transcription, invalid video, busy, and failure paths with component tests. Touches: `frontend/src/tabs/ChatTab.tsx`, `frontend/src/components/`.
- [ ] 5. **Conversation and Clear** — load and render persisted history, send turns with pending/error states, enable the sidebar Clear with confirmation and tab refresh, and cover the flow with component and integration tests using fakes. Touches: `frontend/src/tabs/ChatTab.tsx`, `frontend/src/App.tsx`, `frontend/src/components/`.
- [ ] 6. **Validation and close** — run the full Python and front-end suites, exercise the flow locally, update `tech-stack.md` and `roadmap.md`, and record the validation result here.

## Validate

- `poetry run pytest -q`, `poetry run ruff check src tests`, `npm test --prefix frontend`, and `npm run build --prefix frontend` are green.
- Uploading with an existing run asks for confirmation; declining leaves the run untouched, confirming starts a fresh run and an empty chat.
- Transcribe is available when a video exists; with a transcript, Transcribe again asks for confirmation, replaces the transcript, clears the chat and derived counts, and keeps the video.
- A failed forced transcription leaves the previous transcript, chat, and artifacts untouched.
- The chat loads persisted history after a reload and appends both the user turn and the reply; a failed turn keeps the typed text and shows a banner.
- The composer stays disabled with a hint until a transcript exists.
- Clear asks for confirmation, empties the conversation and the derived counts, and keeps the video and transcript usable.
- No provider is called by automated tests, and no secret appears in the UI or responses.

## Out of scope

- Previews tab content, render routes, and downloads (Phase 16).
- Streaming/SSE turns, cancellation, and progress events (Phase 17 and later).
- Editing messages, markdown rendering, and multiple runs or chats.
- Changes to the agent team or to the transcript review/find/panels contracts.
