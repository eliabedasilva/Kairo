# Phase 14 — App Shell and Settings

## Goal

Replace the health-check placeholder with the three-tab shell and a working Settings tab: masked read, validated write, and a connection test, all backed by the Phase 13 API conventions.

## Context

- Phase 13 provides the run/chat routes, the `{"error": {"code", "message"}}` contract, the injected app state, and the non-blocking mutation lock.
- `config/settings.py` already holds every editable field and the precedence `argument > data/settings.json > .env > default`; `config/providers.py` builds the LLM models.
- `api/routes/settings.py` is reserved in the tech stack but does not exist yet.
- The front-end is a single placeholder (`frontend/src/App.tsx`) that only polls `/api/health`.
- Chat and Previews tabs are Phases 15 and 16; this phase only ships their shell slots.
- `tech-stack.md` defers the Settings field layout and validation to this plan.

## Decisions (confirmed by the owner on 2026-11-23)

1. **No router and a fixed left sidebar:** the active tab is React state in the shell; each tab is its own module under `frontend/src/tabs/`. The shell follows the owner's sketch: a fixed left sidebar (independent of content scroll) with the three tab buttons, a collapse toggle, the theme switch, and the global Clear at the bottom, and the active tab in the content area. Collapsing hides the sidebar completely and leaves a three-line toggle in the top-left corner; below 720px the sidebar becomes a static top bar. Three tabs do not justify a router, and the URL will not reflect the tab (accepted trade-off).
2. **Placeholders:** Chat and Previews render a titled empty state that points to the next phases, so navigation is demonstrable without pre-empting their work.
3. **Global Clear is visible but disabled:** the shell renders the action with an explanation that it activates with the Chat tab (Phase 15). No `POST /api/clear` call from the UI in this phase.
4. **Masked read:** `GET /api/settings` returns every non-secret field plus, for each key, only a `configured` flag and its source (`settings` or `env`). No key value, fragment, length, or hash is ever returned.
5. **Write semantics:** `PUT /api/settings` sends the full non-secret payload; secrets are optional — empty keeps the stored value, and an explicit clear list removes a saved key. Saved values win over `.env`, matching the existing precedence.
6. **Validation in the model:** provider enums, candidate count 1–7, positive preview size, and `max_video_seconds` 1–300 are enforced by `Settings`; the API maps violations to `invalid_settings` (422).
7. **Connection test:** `POST /api/settings/test` accepts optional draft values so the user can test before saving, never persists, and reports per-check results (`llm`, `transcription`). LLM is one minimal completion with the draft provider/model/key; transcription reports local readiness or validates the Groq key. Failures stay generic and never echo a key.
8. **UI language:** English copy, consistent with the rest of the app.
9. **Theme:** dark is the default and light is available from the sidebar. The choice persists in `localStorage` (`kairo-theme`), applies before the first render, and is expressed with CSS variables on `data-theme`.
10. **Test approach:** route tests with `httpx` and injected fake checks; component tests with Vitest + Testing Library and `fetch` stubs. No provider calls and no model downloads in automated tests.

## API contract

| Method | Path | Input | Output |
|---|---|---|---|
| `GET` | `/api/settings` | none | non-secret settings + per-key `configured`/`source` |
| `PUT` | `/api/settings` | full non-secret payload, optional secrets, clear list | saved non-secret settings + key flags |
| `POST` | `/api/settings/test` | optional draft values (provider, model, host, key) | per-check `{ok, message}` without secrets |

Error codes: `invalid_settings` for values that pass HTTP validation but violate the settings rules, `invalid_request` for malformed bodies, plus the existing `provider_error`, `busy`, and `internal_error`. Both validation codes return `422`; a failed provider check is reported inside the 200 response body, not as an HTTP error.

## UI

- **Shell:** fixed sidebar with the product mark, the API status dot, three tab buttons with the active tab marked, a collapse toggle, a dark/light theme switch, and a global Clear action rendered disabled with a short reason.
- **Settings:** grouped fields — LLM (provider, model, Ollama host, keys), Transcription (provider, Whisper model, Groq model, language), Render (candidate count, preview size, max video seconds) — plus Save and Test connection, with pending, success, and error states.
- **Key inputs:** never prefilled; they show "configured" (with source) or "not set", and offer replace and clear.

## Tasks

- [x] 1. **Design & contracts (owner-guided)** — confirm the decisions, route shapes, error codes, and that no new dependency is needed.
- [x] 2. **Settings backend** — extend `Settings` validation, add the settings routes/schemas and a thin provider-check service, register the router, and cover masked read, write persistence and precedence, empty/clear secrets, validation errors, draft connection test with fakes, and absence of secrets in responses and logs. Touches: `src/kairo/config/`, `src/kairo/api/`, `tests/api/`, `tests/config/`.
- [x] 3. **App shell** — implement tab navigation, Chat/Previews placeholders, the disabled global Clear action, and typed `api.ts` helpers; cover navigation and the disabled Clear state with component tests. Touches: `frontend/src/`.
- [x] 4. **Settings tab** — build the form from `GET`, track dirty state, save via `PUT`, run the connection test, render masked key states and client-side validation, and cover load, save, test, and error paths with component tests. Touches: `frontend/src/tabs/`, `frontend/src/api.ts`.
- [x] 5. **Validation and close** — run the full Python and front-end suites, exercise the app locally, update `tech-stack.md` and `roadmap.md`, and record the validation result here.

## Validate

- `poetry run pytest -q`, `poetry run ruff check src tests`, `npm test --prefix frontend`, and `npm run build --prefix frontend` are green.
- `GET /api/settings` returns no secret value; an assertion on the raw response body confirms it.
- `PUT` persists to `data/settings.json`, a fresh `load_settings` sees the values, empty secrets keep the old key, and the clear list removes it.
- Invalid provider or out-of-range render values return the standard error body with `invalid_settings`.
- The connection test uses draft values without persisting, reports each check separately, and leaks no key on failure.
- The app opens with the three tabs, switching works, Clear is present but disabled, and Settings survives a reload.
- The existing health check and the built front-end served by `kairo-web` still work.

## Validation result

- `poetry run pytest -q` → **190 passed**; `poetry run ruff check src tests` clean.
- `npm test --prefix frontend` → **14 passed**; `npm run build --prefix frontend` clean.
- Manual run at `127.0.0.1:8000`: the fixed sidebar shows Chat, Previews, Settings, the theme switch, and the disabled Clear; collapsing hides the sidebar completely and leaves a three-line toggle in the top-left, the light theme applies and persists, Settings loads masked values, and the connection test reports the LLM as not configured (no key) and local Whisper as ready, with no console errors.
- The live run caught a real regression: the connection-test schema rejected `language` and the render fields, returning `invalid_request`. It now accepts the full form payload, and a route test sends the whole draft.
- No new dependency was needed. `Settings` validation, masked reads, and file writes live in `config/`; `api/routes/settings.py` only adapts HTTP.
- Saving was exercised against temporary paths in tests; the real `data/settings.json` was not modified during the manual run.

## Out of scope

- Chat and Previews tab contents, upload, and the Transcribe button.
- Enabling the global Clear and its confirmation flow (Phase 15).
- SSE/streaming, progress events, and cancellation.
- Key encryption, OS keychain, provider model discovery, or multi-user support.
