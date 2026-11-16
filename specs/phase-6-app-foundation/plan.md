# Phase 6 — Local App Specification and Foundation

## Goal
Align the source-of-truth specs with the local web app direction and establish a minimal, runnable front-end/back-end foundation, including approved local API key configuration and handling.

## Context
- Follow `specs/mission.md`, `specs/tech-stack.md`, and Phase 6 in `specs/roadmap.md`; update the first two where the old CLI/Streamlit MVP conflicts with the approved product direction.
- Product direction confirmed by the owner: a locally run web app with its own front-end and back-end, designed for a single local user.
- The app has a single **chat-guided flow**. The direct-generation flow that was planned in this phase was removed by the owner during the Phase 7 replanning; see the superseded note under Approved Decisions.
- Agno is planned for the chat team's later phase (Phase 11). Agent roles and implementation details belong to their respective agent phases.
- The existing core and CLI are available; the CLI is retained as a technical tool for development and advanced use, while the web app is the primary product experience.

## Approved Decisions
- Front-end: React + TypeScript + Vite.
- Back-end: FastAPI, reusing the existing Python core.
- ASGI server: Uvicorn.
- Local launch: the separate `kairo-web` command starts the app, the back-end serves the built front-end, and the default browser opens; the existing video CLI remains unchanged.
- Source layout: React app in `frontend/`; the thin FastAPI adapter in `src/kairo/api.py`.
- Development mode: Vite and Uvicorn run as separate servers to provide front-end hot reload.
- Front-end package manager: npm.
- Front-end tests: Vitest + React Testing Library initially; consider browser end-to-end tests when the user flow is implemented.
- DOM test environment: jsdom; FastAPI endpoint tests use httpx as a development dependency.
- CLI: retain it as a technical tool for development and advanced use; the web app is the primary product experience.
- API keys: load them from a project-root `.env` file with `python-dotenv`'s `load_dotenv`; plaintext at rest is accepted for now. The existing `.gitignore` excludes `.env`, and `.env.example` provides a safe template.
- **Superseded in the Phase 7 replanning:** the direct-generation job design approved here (REST `POST /api/jobs` with polling by job ID, current stage/elapsed time with approximate remaining time, per-image result URLs, in-memory job state, and files in `data/outputs/` with manual cleanup) was dropped when the owner removed the direct-generation flow. Kairo now has a single chat-guided flow; no job/polling API is planned and chat-specific contracts are deferred to the chat phase.

## Decision gates
- The owner approved the front-end/back-end stack above. Obtain approval before introducing additional frameworks or dependencies.
- Do not add encryption or OS-keyring storage for API keys in this phase; the owner accepted plaintext `.env` storage for now.
- Keep `.env` out of version control and avoid returning API keys to the browser or writing them to application logs.

## Tasks
- [x] Propose front-end/back-end architecture and local startup options; record the owner's approved choices.
- [x] Decide and document whether the existing CLI remains a supported interface, a developer tool, or is retired.
- [x] Compare local API key storage options, obtain approval, and document the chosen configuration and handling contract.
- [x] Update `specs/mission.md` and `specs/tech-stack.md` to match the approved product scope and technical decisions.
- [x] Define the minimal back-end payload contracts for app startup and health; defer chat-specific contracts to the chat phase.
- [x] Present options and obtain approval for the front-end package manager and test tooling before adding those dependencies.
- [x] Decide and document the front-end directory and FastAPI adapter module boundary.
- [x] Approve the DOM test environment and HTTP client for FastAPI tests.
- [x] Build the smallest local front-end/back-end skeleton using the approved stack, with a documented startup command and no agent or generation-flow implementation.
- [x] Add focused tests for app startup/health and API key handling, using fake credentials only.

## Validate
- `poetry run pytest -q`
- `poetry run ruff check src tests`
- `npm --prefix frontend test`
- `npm --prefix frontend run build`
- Start the app from a clean Windows development environment and verify the front-end can reach the local back-end.
- Verify API keys are not committed, exposed in browser responses, or written to logs.

## Out of scope
- Implementing or migrating `agent_find` / `agent_rank`; see Phases 8 and 9.
- Designing or implementing the Agno team; see Phase 11.
- Implementing the chat-guided user flow; see Phase 12.
- Authentication, multi-user support, cloud deployment, distributed queues, or scale architecture.

## Done
- `mission.md` and `tech-stack.md` reflect approved decisions for the local app.
- The selected front-end and back-end start together in a clean local environment.
- API keys use the owner-approved `.env` configuration, remain out of source control, and are not returned to the browser or written to application logs; plaintext at rest is an accepted trade-off for now.
- Automated tests and lint pass without real credentials or model calls.
