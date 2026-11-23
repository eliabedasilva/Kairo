# Phase 13 — Run API and Persisted Chat

## Goal

Expose the Phase 12 single-run core and a persisted chat over HTTP so the future UI can upload, transcribe, converse, and Clear.

## Context

- Phase 12 provides `RunWorkspace`, fixed paths, `RunState`, and the mutation guard.
- FastAPI currently exposes only `/api/health` and serves the built front-end.
- The `Kairo Team` already accepts `db` and `session_id`, and Agno 3.1.12 ships `JsonDb`.
- The front-end, Settings, and Previews belong to later phases.

## Decisions to confirm

1. **Transport:** synchronous POST for transcription and chat; no SSE or streaming in this phase. Simple and testable, but long turns only show a pending state in the UI.
2. **Chat history:** a separate `GET /api/chat`; `GET /api/state` stays a compact run snapshot.
3. **Upload confirmation:** `POST /api/video` receives the file plus a `replace` flag. Without it, an existing run returns `409 active_run`.
4. **Chat ownership:** one `JsonDb` at `data/chat.json` with the fixed session `kairo`. The team is rebuilt per chat request with that db/session. `RunWorkspace` stops deleting `chat.json`; the API orchestrates chat clear.
5. **Chat lock:** a chat turn uses the same run lock as upload/transcribe/Clear, so artifacts cannot change during a team turn. The trade-off is that the user waits for the turn to finish.
6. **Chat prerequisite:** `POST /api/chat` returns `409 missing_transcript` until a transcript exists.
7. **Error contract:** `{"error": {"code", "message"}}` with stable codes for the UI.
8. **New dependency:** `python-multipart`, required by FastAPI for multipart uploads.
9. **App factory:** `create_app(paths=...)` with injectable workspace, chat store, and team runner, so tests use temporary roots and never call a provider.
10. **Provider config:** use the existing settings; no per-request provider or model override.

## Proposed API

| Method | Path | Input | Output |
|---|---|---|---|
| `GET` | `/api/state` | none | run snapshot |
| `POST` | `/api/video` | multipart file, `replace` | `{video, state}` |
| `POST` | `/api/transcribe` | none | `{transcript, state}` |
| `GET` | `/api/chat` | none | normalized persisted messages |
| `POST` | `/api/chat` | `{message}` | `{reply, member, state}` |
| `POST` | `/api/clear` | none | `{removed, state}` |

Error codes: `active_run`, `busy`, `invalid_video`, `video_too_long`, `missing_video`, `transcription_failed`, `missing_transcript`, `provider_error`, `internal_error`.

HTTP mapping: `400` for `invalid_video`/`video_too_long`, `409` for `active_run`/`busy`/`missing_transcript`/`missing_video`, `502` for `transcription_failed`/`provider_error`, and `500` for `internal_error`.

`GET /api/chat` returns normalized `{role, content, created_at}` messages. `POST /api/chat` returns the existing team state (`review`, `find`, `panels`) alongside the reply.

## Architecture

- `api/app.py`: app factory, `app.state` holding the workspace and chat store, router registration, and exception handlers.
- `api/routes/run.py`: state, video, transcribe, and Clear.
- `api/routes/chat.py`: history and chat turns.
- `api/schemas.py`: request/response models.
- `api/errors.py`: mapping from Phase 12 exceptions to the error contract.
- A small chat store around Agno `JsonDb` for history, append, and `delete_session`; its module name is defined during implementation.
- Chat turns run under the same run lock as `RunWorkspace` mutations. Clear calls `ChatStore.clear()` and `RunWorkspace.clear_chat()`; replacing the video clears the chat session after a successful upload.

## Tasks

- [ ] 1. **Design & contracts (owner-guided)** — confirm the decisions above, the API shapes, the error codes, and the `python-multipart` dependency.
- [ ] 2. **API foundation** — add the app factory, app state, schemas, error handlers, `ChatStore`, and the public operation lock used by chat turns; add `python-multipart`. Touches: `src/kairo/api/`, `src/kairo/agents/` (chat store), `pyproject.toml`, `tests/api/`.
- [ ] 3. **Run routes** — implement state, video upload/replace, transcribe, and Clear with the Phase 12 workspace and the error contract; cover success, confirmation, busy, invalid video, and missing transcript paths with httpx and fakes. Touches: `src/kairo/api/routes/run.py`, `tests/api/`.
- [ ] 4. **Chat routes and persistence** — implement history and message routes, wire the team per request with `JsonDb` and session `kairo`, and verify persistence across a new app/store instance with a fake team runner. Touches: `src/kairo/api/routes/chat.py`, `src/kairo/agents/` (chat store), `tests/api/`.
- [ ] 5. **Validation and close** — run the full suite, verify Clear and video replacement, confirm no API keys or secrets appear in responses, update `tech-stack.md` if a contract changed, and mark the phase in `roadmap.md`.

## Validate

- `poetry run pytest -q` and `poetry run ruff check src tests` are green; `git diff --check` is clean.
- With a temporary `RunPaths` root and fake transcriber/team runner: upload, transcribe, multi-turn chat, Clear, and replacement work through HTTP.
- `GET /api/state` reflects the run after each operation.
- A new app or chat store instance reads the persisted conversation from the same `data/chat.json`.
- Clear removes the chat and derived artifacts while preserving the video and transcript.
- Upload without confirmation returns `409 active_run`; upload with `replace=true` starts a fresh run.
- No provider key or secret appears in an API response, error body, or log.
- The existing front-end health check still works.

## Out of scope

- React tabs, upload UI, Transcribe button, Settings, Previews, and download.
- SSE/streaming responses, cancellation, and progress events.
- Multi-user support, multiple chats, concurrent runs, and a database server.
- Changes to agent prompts, team routing, preview logic, or the 1080x1620 render.
