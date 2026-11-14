# Kairo — Roadmap

## Direction

Kairo will be a local web app with its own front-end and back-end, designed for one person to use locally. The interface will provide two flows for generating image cuts:

1. **Chat-guided:** the user talks with an Agno agent team about the transcript, cuts, and ranking, and guides which cuts should be generated.
2. **Direct generation:** the user selects a video and its language, starts processing, follows its stages, and accesses the generated images to download them.

The Agno agent team will power both flows—chat-guided and direct generation—to deliver the expected output quality. Before composing the team, four specialized agents will be built or reworked in dedicated phases: transcript quality control and correction, cut discovery (`find`), cut ranking (`rank`), and 6-panel selection (`panels`). The earlier `agent_find`, `agent_rank`, and experimental Phase 7 implementations serve only as foundations and will be reworked and validated one agent per phase.

Phases 0–5 record the foundation already built. The following phases replace the former Streamlit demo plan. Each phase should end with a demonstrable artifact, without pre-empting details that belong in that phase's plan.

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

## Phase 4 — Rank Agent
**Goal:** candidates → ranking and suggested captions.
- [x] `src/kairo/agent_rank.py`: ranks cuts and provides a winner, reason, and six captions
- [x] fake-agent test and validation with real data
- **Done:** the first version ran with real data and produced output compatible with the renderer. The current implementation's quality will be reassessed and reworked in Phase 9.

## Phase 5 — Pipeline + CLI
**Goal:** connect transcription, selection, frame extraction, and rendering.
- [x] `src/kairo/pipeline.py`: runs the flow and allows selecting one or more cuts
- [x] `src/kairo/frames.py`: frame selection by window/score and crop for the grid
- [x] `cli.py` with `typer` and options for language, cut, and transcript
- [x] pipeline and frame tests with fake data
- [x] real-video output validation
- **Done:** the pipeline and CLI work and provide a foundation for the app flows.

## Phase 6 — Local App Specification and Foundation
**Goal:** align the specs with the new product and establish the local technical foundation.
- [x] update `mission.md` and `tech-stack.md` to reflect the local web app and its two flows
- [x] define the front-end/back-end architecture and technologies without assuming the current stack
- [x] define local API key configuration and provider setup
- [x] define shared contracts for execution, stages/progress, results, and back-end interaction
- [x] decide the role of the existing CLI in the replanned product
- **Done:** specs are aligned and the local front-end/back-end skeleton starts in a clean environment.

## Phase 7 — Transcript Quality Control and Correction Agent
**Goal:** review and correct raw transcription output before downstream agents process it.
- [ ] define the quality criteria, scope of corrections, and contracts in this phase's plan
- [ ] implement the transcript quality control and correction agent
- [ ] validate behavior with fake tests and real transcripts
- **Done:** raw transcripts are reviewed and corrected according to this phase's criteria while preserving segment alignment for downstream steps.

## Phase 8 — Find Agent Rework
**Goal:** rework the cut discovery agent to identify coherent story cuts from the transcript.
- [ ] define the diagnosis, quality criteria, and contracts in this phase's plan
- [ ] rework `agent_find` according to this phase's plan
- [ ] validate behavior with fake tests and real transcripts
- **Done:** `agent_find` reliably produces candidate cuts that meet this phase's quality criteria.

## Phase 9 — Rank Agent Rework
**Goal:** rework the ranking agent to evaluate and order candidate cuts.
- [ ] define the ranking criteria and contracts in this phase's plan
- [ ] rework `agent_rank` according to this phase's plan
- [ ] validate behavior with fake tests and real candidate cuts
- **Done:** `agent_rank` evaluates and orders cuts consistently against this phase's criteria.

## Phase 10 — Panels Agent
**Goal:** build the agent responsible for turning a selected cut into the six 2x3 grid panels and captions.
- [ ] define the panel selection criteria, caption rules, and contracts in this phase's plan
- [ ] implement and refine the panels agent according to this phase's plan
- [ ] validate behavior with fake tests and real cuts
- **Done:** the panels agent produces six timestamped panels with captions ready for rendering.

## Phase 11 — Agent Team
**Goal:** compose and validate the Agno agent team using the four validated agents to power both product flows.
- [ ] define team coordination, roles, tools, and shared context for both chat-guided and direct generation flows in this phase's plan
- [ ] implement the Agno team independently of the interface
- [ ] validate behavior with doubles/fakes, without model calls in automated tests
- [ ] validate both guided and autonomous execution with a real provider before integrating into the interface
- **Done:** the back-end can run the agent team in both chat-guided and direct-generation modes and return state/results for the interface.

## Phase 12 — Chat-Guided Flow
**Goal:** let the user talk with the agent team and guide generation.
- [ ] provide a chat interface accessible from the main navigation
- [ ] allow discussion of the transcript, cuts, ranking, and panels, and guidance on which cuts to generate
- [ ] present responses and flow results to the user
- **Done:** the user can guide a run through chat and access its resulting image cuts.

## Phase 13 — Direct Generation Flow
**Goal:** generate image cuts using the agent team without manual chat guidance.
- [ ] select a video and language and start generation powered by the agent team
- [ ] show progress feedback and the current processing stage
- [ ] show generated images and allow the user to download them
- **Done:** the user can start direct generation, follow its progress, and download the results.

## Phase 14 — Overall Quality and Local Delivery
**Goal:** make the experience complete, clear, and easy to run locally.
- [ ] complete loading, progress, success, empty, and error states for both flows
- [ ] validate the main paths with automated tests and a clean local run
- [ ] update the README with installation, local configuration, flow usage, API key storage, architecture, and limitations
- [ ] include demonstrable examples without large video files or secrets in the repository
- **Done:** one person can install, configure, and use both flows locally with clear documentation.

## Outside This Roadmap
- Multi-user cloud deployment, authentication, distributed queues, and scale requirements
- Direct YouTube/TikTok downloads, processing videos that are hours long, and folder batch processing
- Advanced visual editor and additional image styles beyond the scope defined in the phases
