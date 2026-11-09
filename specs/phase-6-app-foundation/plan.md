# Phase 6 — Local App Specification and Foundation

## Goal
Align the source-of-truth specs with the local web app direction and establish a minimal, runnable front-end/back-end foundation, including approved local API key configuration and handling.

## Context
- Follow `specs/mission.md`, `specs/tech-stack.md`, and Phase 6 in `specs/roadmap.md`; update the first two where the old CLI/Streamlit MVP conflicts with the approved product direction.
- Product direction confirmed by the owner: a locally run web app with its own front-end and back-end, designed for a single local user.
- The app will have a chat-guided flow and a direct-generation flow. User-facing features for both flows are out of scope for this foundation phase.
- Agno is planned for the chat team's later phase. Agent roles, implementation details, and the direct flow's agent strategy remain for their respective phases.
- The existing core and CLI are available; the CLI is retained as a technical tool for development and advanced use, while the web app is the primary product experience.

## Approved Decisions
- Front-end: React + TypeScript + Vite.
- Back-end: FastAPI, reusing the existing Python core.
- ASGI server: Uvicorn.
- Local launch: the separate `kairo-web` command starts the app, the back-end serves the built front-end, and the default browser opens; the existing video CLI remains unchanged.
- Source layout: React app in `frontend/`; the thin FastAPI adapter in `src/kairo/api.py`.
- Development mode: Vite and Uvicorn run as separate servers to provide front-end hot reload.
- Front-end package manager: npm.
- Front-end tests: Vitest + React Testing Library initially; consider browser end-to-end tests when the user flows are implemented.
- DOM test environment: jsdom; FastAPI endpoint tests use httpx as a development dependency.
- CLI: retain it as a technical tool for development and advanced use; the web app is the primary product experience.
- API keys: load them from a project-root `.env` file with `python-dotenv`'s `load_dotenv`; plaintext at rest is accepted for now. The existing `.gitignore` excludes `.env`, and `.env.example` provides a safe template.
- Direct-generation jobs use a REST API with polling by job ID.
- Progress feedback includes the current stage and elapsed time; provide an approximate remaining time only when there is a reasonable basis, with no invented percentage.
- `POST /api/jobs` receives the video and language and returns a job ID; the front-end polls the job status and receives result metadata with a local URL for each image preview/download.
- Keep job state in memory; save generated files in `data/outputs/`. Do not provide an in-app history or recover job state after an app restart; output cleanup is manual.

## Decision gates
- The owner approved the front-end/back-end stack above. Obtain approval before introducing additional frameworks or dependencies.
- Do not add encryption or OS-keyring storage for API keys in this phase; the owner accepted plaintext `.env` storage for now.
- Keep `.env` out of version control and avoid returning API keys to the browser or writing them to application logs.

## Tasks
- [x] Propose front-end/back-end architecture and local startup options; record the owner's approved choices.
- [x] Decide and document whether the existing CLI remains a supported interface, a developer tool, or is retired.
- [x] Compare local API key storage options, obtain approval, and document the chosen configuration and handling contract.
- [x] Update `specs/mission.md` and `specs/tech-stack.md` to match the approved product scope and technical decisions.
- [x] Define the minimal back-end payload contracts for starting work, reporting stage/progress, and returning generated results; defer chat-specific contracts to the chat phase.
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
- Implementing or migrating `agent_find` / `agent_rank`; see Phase 7.
- Designing or implementing the Agno team; see Phase 8.
- Implementing the chat-guided or direct-generation user flows.
- Deciding the direct flow's agent strategy; see Phase 10.
- Authentication, multi-user support, cloud deployment, distributed queues, or scale architecture.

## Done
- `mission.md` and `tech-stack.md` reflect approved decisions for the local app.
- The selected front-end and back-end start together in a clean local environment.
- API keys use the owner-approved `.env` configuration, remain out of source control, and are not returned to the browser or written to application logs; plaintext at rest is an accepted trade-off for now.
- Automated tests and lint pass without real credentials or model calls.
