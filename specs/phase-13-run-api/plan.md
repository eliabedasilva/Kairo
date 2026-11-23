# Phase 13 — Run API and Persisted Chat

## Goal

Expose the Phase 12 single-run core and a persisted chat over HTTP so the future UI can upload, transcribe, converse, and Clear.

## Context

- Phase 12 provides `RunWorkspace`, fixed paths, `RunState`, and the mutation guard.
- FastAPI currently exposes only `/api/health` and serves the built front-end.
- The `Kairo Team` already accepts `db` and `session_id`, and Agno 3.1.12 ships `JsonDb`.
- The front-end, Settings, and Previews belong to later phases.

## Decisions (confirmed)

Confirmed by the owner on 2026-11-23.

1. **Transport:** synchronous POST for transcription and chat; no SSE or streaming in this phase. Simple and testable, but long turns only show a pending state in the UI.
2. **Chat history:** a separate `GET /api/chat`; `GET /api/state` stays a compact run snapshot.
3. **Upload confirmation:** `POST /api/video` receives the file plus a `replace` flag. Without it, an existing run returns `409 active_run`.
4. **Chat ownership:** one `JsonDb` at `data/chat/` with the fixed session `kairo`. The team is rebuilt per chat request with that db/session. `RunWorkspace` stops deleting the chat store; the API orchestrates chat clear. Agno's `JsonDb` stores its tables in a directory, so the earlier `data/chat.json` assumption is replaced by `data/chat/`.
5. **Chat lock:** the API uses one non-blocking mutation lock around upload, transcription, chat, and Clear, so artifacts cannot change during a team turn. The workspace keeps its own lock for direct core calls.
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

Error codes: `active_run`, `busy`, `invalid_request`, `invalid_video`, `video_too_long`, `missing_video`, `transcription_failed`, `missing_transcript`, `provider_error`, `internal_error`.

HTTP mapping: `400` for `invalid_video`/`video_too_long`, `409` for `active_run`/`busy`/`missing_transcript`/`missing_video`, `422` for `invalid_request`, `502` for `transcription_failed`/`provider_error`, and `500` for `internal_error`.

`GET /api/chat` returns normalized `{role, content, created_at}` messages. `POST /api/chat` returns the existing team state (`review`, `find`, `panels`) alongside the reply.

## Architecture

- `api/app.py`: app factory, `app.state` holding the workspace, chat store, team runner, and mutation lock; router registration and exception handlers.
- `api/routes/run.py`: state, video, transcribe, and Clear.
- `api/routes/chat.py`: history and chat turns.
- `api/schemas.py`: request/response models.
- `api/errors.py`: mapping from Phase 12 exceptions to the error contract.
- `api/deps.py`: non-blocking mutation lock used by upload/transcribe/chat/Clear.
- `agents/chat_store.py`: `ChatStore` around Agno `JsonDb` for history, `delete_session`, and existence checks.
- Clear calls `ChatStore.clear()` and `RunWorkspace.clear_chat()`; replacing the video clears the chat session after a successful upload.

## Tasks

- [x] 1. **Design & contracts (owner-guided)** — confirm the decisions above, the API shapes, the error codes, and the `python-multipart` dependency.
- [x] 2. **API foundation** — add the app factory, app state, schemas, error handlers, `ChatStore`, and the API mutation lock; add `python-multipart`. Touches: `src/kairo/api/`, `src/kairo/agents/chat_store.py`, `pyproject.toml`, `tests/api/`, `tests/agents/`.
- [x] 3. **Run routes** — implement state, video upload/replace, transcribe, and Clear with the Phase 12 workspace and the error contract; cover success, confirmation, busy, invalid video, and missing transcript paths with httpx and fakes. Touches: `src/kairo/api/routes/run.py`, `tests/api/`.
- [x] 4. **Chat routes and persistence** — implement history and message routes, wire the team per request with `JsonDb` and session `kairo`, and verify persistence across a new app/store instance with a fake team runner and a fake model. Touches: `src/kairo/api/routes/chat.py`, `src/kairo/agents/chat_store.py`, `tests/api/`, `tests/agents/`.
- [x] 5. **Validation and close** — run the full suite, verify Clear and video replacement, confirm no API keys or secrets appear in responses, update `tech-stack.md` and `roadmap.md`, and record the validation result.

## Validate

- `poetry run pytest -q` and `poetry run ruff check src tests` are green; `git diff --check` is clean.
- With a temporary `RunPaths` root and fake transcriber/team runner: upload, transcribe, multi-turn chat, Clear, and replacement work through HTTP.
- `GET /api/state` reflects the run after each operation.
- A new app or chat store instance reads the persisted conversation from the same `data/chat/`.
- Clear removes the chat session and the derived artifacts while preserving the video and transcript.
- Upload without confirmation returns `409 active_run`; upload with `replace=true` starts a fresh run.
- No provider key or secret appears in an API response, error body, or log.
- The existing front-end health check still works.

## Validation result (Tasks 2-5)

- `poetry run pytest -q` → **154 passed**; `poetry run ruff check src tests` clean; `git diff --check` clean.
- API tests cover empty state, upload/replace confirmation, invalid and too-long video, transcription idempotence, missing video, Clear preserving video/transcript, empty Clear, and the non-blocking busy response.
- Chat tests cover persisted history, `missing_transcript`, reply/member/state, empty messages, provider failure without secret leakage, busy, and chat clearing on upload.
- `ChatStore` tests seed and read a real `JsonDb` session, survive a new store instance, and clear only the session.
- A real `Kairo Team` with fake model, `JsonDb`, and session `kairo` persisted a two-turn conversation across team/store instances without a provider call.
- `python-multipart` was added as the only new dependency. Agno `JsonDb` uses the `data/chat/` directory (`agno_sessions.json`, `agno_runs.json`) rather than a single `data/chat.json` file.
- API keys are never included in response bodies; provider and transcription failures return generic messages and log only the exception type.

## Out of scope

- React tabs, upload UI, Transcribe button, Settings, Previews, and download.
- SSE/streaming responses, cancellation, and progress events.
- Multi-user support, multiple chats, concurrent runs, and a database server.
- Changes to agent prompts, team routing, preview logic, or the 1080x1620 render.
