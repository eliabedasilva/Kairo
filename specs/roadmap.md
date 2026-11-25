# Kairo — Roadmap

## Direction

Kairo is a local web app for one person, built around **one active video at a time**. The interface has three tabs:

- **Chat:** drop one short video and confirm that it should be saved and transcribed, then talk with the Agno agent team to review the transcript, confirm cuts, and build the six-panel grids. Replies render as markdown.
- **Previews:** turn a confirmed cut into deterministic candidate frames, choose one frame per panel, generate the final 1080x1620 image, and download it.
- **Settings:** configure the LLM and transcription providers, models, language, render options, and API keys.

The chat is a single conversation persisted with Agno's `JsonDb`. **Clear** deletes the conversation and the artifacts derived from it, while preserving the active video and the raw transcript. A new upload replaces the video and transcript after confirmation and resets everything derived from the previous run. Because only one run exists, artifacts use fixed names instead of names derived from the video.

The Agno agent team powers the chat-guided flow. Its three specialist agents (`Transcript Review Agent`, `Find Agent`, and `Panels Agent`) are already validated. Rendering is **not** an agent task: the Previews tab runs the deterministic preview and final-image stages built in Phase 11.

Phases 0–11 record the completed foundation: transcription, the specialist agents, the agent team, and the preview/final render core. Phases 12–17 build the app on top of that foundation. Each phase ends with a demonstrable artifact, without pre-empting details that belong in that phase's plan.

## Phase 0 — Base Setup
**Goal:** a fresh clone runs the tests in three commands.
- [x] `pyproject.toml` with dependencies: `faster-whisper`, `numpy`, `opencv-python`, `Pillow`, `typer`, `streamlit`, `langchain-core`, `pytest`, `ruff`
- [x] `pytest` passes with a smoke test in `src/kairo/`
- [x] ignored `data/videos/`, `data/transcripts/`, and `data/outputs/` folders + `docs/` for outputs
- **Done:** `poetry install && pytest` passes on a clean Windows setup.

## Phase 1 — Fake 2x3 Render
**Goal:** define the image-cut layout.
- [x] `src/kairo/render.py`: `render_grid(frames, subtitles, width=1080, height=1620, subtitle_color="yellow") -> Image`, a seamless 2x3 grid with outlined captions
- [x] fake script with six colors + six reference phrases → `docs/mockups/v1_render_fake.png`
- [x] visual review approved
- **Done:** fake image approved, with no video or model.

## Phase 2 — Transcription
**Goal:** audio → timestamped segments.
- [x] `src/kairo/transcribe.py` using `faster-whisper`
- [x] model-mocked test, with no model downloads in CI
- [x] real-video transcripts saved as JSON
- **Done:** transcription returns segments with `start`, `end`, and `text`.

## Phase 3 — Find Agent
**Goal:** transcript → candidate cuts.
- [x] `src/kairo/agent_find.py`: produces candidates with `id`, timestamps, text, and reason
- [x] integration with the selected providers and candidate persistence
- [x] validation with real transcripts and a fake-agent test
- **Done:** the first version ran on real videos. This does not validate the current implementation's quality; it will be reworked in Phase 8.

## Phase 4 — Rank Agent (removed)
**Status:** removed in the rank/CLI replanning. In the chat-guided flow the user reviews and confirms cuts directly, so a separate ranking agent is redundant. The implementation and its phase plan were deleted.

## Phase 5 — Pipeline + CLI (removed)
**Status:** the one-shot pipeline and the CLI were removed in the rank/CLI replanning; a chat-guided product cannot reproduce the approval loop in a single command. `src/kairo/frames.py` remains and is used by the Panels/render path.

## Phase 6 — Local App Specification and Foundation
**Goal:** align the specs with the new product and establish the local technical foundation.
- [x] update `mission.md` and `tech-stack.md` to reflect the local web app and its chat-guided flow
- [x] define the front-end/back-end architecture and technologies without assuming the current stack
- [x] define local API key configuration and provider setup
- [x] define shared contracts for execution, stages/progress, results, and back-end interaction
- [x] decide the role of the existing CLI in the replanned product (the CLI was later removed in the rank/CLI replanning)
- **Done:** specs are aligned and the local front-end/back-end skeleton starts in a clean environment.

## Phase 7 — Transcript Review Agent
**Goal:** review raw transcription output and propose conservative corrections that the user approves or overrides in chat, with the agent applying only the accepted changes.
- [x] define the suggestion/apply contracts, review criteria, and artifacts in this phase's plan
- [x] implement the transcript review agent
- [x] validate behavior with fake tests and real transcripts
- **Done:** the agent proposes review suggestions, applies only the changes the user approves or requests, and preserves segment alignment for downstream steps.

## Phase 8 — Find Agent
**Goal:** build the cut discovery agent that proposes coherent story cuts for the user to review and confirm.
- [x] define the propose/confirm contracts, quality criteria, and artifacts in this phase's plan
- [x] implement the Find Agent (builder + tools) according to this phase's plan
- [x] validate behavior with fake tests and real transcripts
- **Done:** the Find Agent proposes cuts, applies the user's selections, and finalizes cuts that meet this phase's quality criteria.

## Phase 9 — Panels Agent
**Goal:** build the agent responsible for turning a selected cut into the six 2x3 grid panels and captions.
- [x] define the panel selection criteria, caption rules, and contracts in this phase's plan
- [x] implement and refine the panels agent according to this phase's plan
- [x] validate behavior with fake tests and real cuts
- **Done:** the panels agent produces six timestamped panels with captions ready for rendering.

## Phase 10 — Agent Team
**Goal:** compose and validate the Agno agent team using the three validated agents to power the chat-guided flow.
- [x] define team coordination, roles, tools, and shared context for the chat-guided flow in this phase's plan
- [x] implement the Agno team independently of the interface
- [x] validate behavior with doubles/fakes, without model calls in automated tests
- [x] validate the guided interaction with a real provider before integrating it into the interface
- **Done:** the back-end can run the agent team in chat-guided mode and return state/results for the interface.

## Phase 11 — Render: Preview and Final Image
**Goal:** turn a confirmed cut into the final 2x3 image, through a preview stage where the user can pick one of the candidate frames for each panel.
- [x] define the preview/final contracts, candidate rules, face detector, and crop decisions in this phase's plan
- [x] implement YuNet face detection and the panel crop rule, replacing the dead Haar cascade
- [x] implement the preview artifacts (N cropped candidates per panel + selection) from `*.panels.json`
- [x] implement the final 2x3 render from the user's selections
- [x] validate behavior with fake tests and a real cut from `breaking-bad`
- **Done:** a confirmed cut in `*.panels.json` produces `*.render.json` with cropped candidate frames and a 1080x1620 image rendered from the selected frames.

## Phase 12 — Single-Run Core and Fixed Artifacts
**Goal:** make the core operate on one active video, with fixed artifact paths and no HTTP dependency.
- [x] define the fixed `data/` layout and the run state/paths contract
- [x] implement save/replace video, transcribe, clear chat artifacts, and full reset in the core
- [x] migrate the agents, team, and render from video-name paths to fixed paths
- [x] validate video format/duration and enforce a single active run
- **Done:** a core test/script saves a video, transcribes it, writes fixed artifacts, clears the chat artifacts while preserving the video and transcript, and a new upload resets everything.

## Phase 13 — Run API and Persisted Chat
**Goal:** expose the single-run lifecycle and the persisted chat over HTTP.
- [x] persist the single chat with Agno `JsonDb` (`data/chat/`, fixed session)
- [x] add `GET /api/state`, `POST /api/video`, `POST /api/transcribe`, `GET /api/chat`, `POST /api/chat`, and `POST /api/clear`
- [x] make Clear reset the session and derived artifacts while preserving the video and transcript
- [x] add the single-run guard and standardized errors
- **Done:** the API supports upload, transcription, multi-turn chat, and Clear; the conversation survives a restart; Clear preserves the video and transcript.

## Phase 14 — App Shell and Settings
**Goal:** replace the placeholder with the three-tab shell and a working Settings tab.
- [x] add Chat, Previews, and Settings navigation plus the global Clear action
- [x] implement Settings for providers, models, language, render options, masked keys, save, and connection test
- [x] add the settings routes (masked read, write, test)
- [x] cover the shell and Settings with component tests
- **Done:** the app opens with the three tabs, settings persist, keys are never returned to the front-end, and the connection test works.

## Phase 15 — Chat Tab
**Goal:** drop a video, confirm save and transcription, and guide the pipeline through the single chat.
- [x] add the start screen with a video dropzone and a confirmation that saves the video and starts transcription
- [x] render the persisted markdown conversation and send messages to the team
- [x] add the stored video/transcript start action and persist whether a chat is active
- [x] make Clear return to the start screen while preserving the video and transcript
- [x] cover both modes with component and integration tests using fakes
- **Done:** the user drops a video, confirms save and transcription, discusses the transcript, cuts, and panels in markdown, and clears back to the start screen where the stored artifacts can start a new chat.

## Phase 16 — Previews Tab
**Goal:** turn a confirmed cut into preview candidates and a downloadable final image.
- [x] add preview, candidate, selection, final render, and download routes
- [x] add the cut view, 2x3 grid, per-panel candidate selection, generation, and download
- [x] handle incomplete panels and per-cut status
- [x] cover the flow with fixture-based tests
- **Done:** a confirmed cut produces previews, the user picks one frame per panel, generates the 1080x1620 image, and downloads it.

## Phase 17 — Local Delivery and Quality
**Goal:** make the app reliable, clear, and easy to run locally.
- [ ] complete loading, progress, success, empty, and error states across the three tabs
- [ ] validate the main path with automated tests and a clean local run
- [ ] update the README with installation, local configuration, chat flow, key storage, architecture, and limitations
- [ ] include demonstrable examples without large videos or secrets in the repository
- **Done:** one person can install, configure, and use the app locally with clear documentation.

## Outside This Roadmap
- Multi-user cloud deployment, authentication, distributed queues, and scale requirements
- Multiple simultaneous videos, chats, or concurrent runs
- Direct YouTube/TikTok downloads, processing videos that are hours long, and folder batch processing
- Advanced visual editor and additional image styles beyond the scope defined in the phases
