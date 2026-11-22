# Kairo — Roadmap

## Direction

Kairo will be a local web app with its own front-end and back-end, designed for one person to use locally. The interface provides a single **chat-guided flow** for generating image cuts: the user talks with an Agno agent team about the transcript, cuts, and panels, reviews the agents' suggestions, and guides which cuts should be generated.

The Agno agent team powers this chat-guided flow. Before composing the team, three specialized agents will be built or reworked in dedicated phases: transcript review (`Transcript Review Agent`), cut discovery (`Find Agent`), and 6-panel selection (`Panels Agent`). Since the agents rarely have enough context to delete or rewrite transcript content safely, the first agent proposes changes and applies only those the user approves or requests in chat. The earlier `agent_find` and experimental Phase 7 implementations serve only as foundations and will be reworked and validated one agent per phase.

Rendering is **not** an agent task: it is a deterministic two-stage step — first a preview that produces cropped candidate frames per panel for the user to choose from, then the final 1080x1620 image composed from those choices.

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
- [ ] validate behavior with fake tests and real cuts from `breaking-bad` and `mr-robot`
- **Done:** a confirmed cut in `*.panels.json` produces `*.render.json` with cropped candidate frames and a 1080x1620 image rendered from the selected frames.

## Phase 12 — Chat-Guided Flow
**Goal:** let the user talk with the agent team and guide generation.
- [ ] provide a chat interface accessible from the main navigation
- [ ] allow discussion of the transcript, cuts, and panels, and guidance on which cuts to generate
- [ ] present responses and flow results to the user
- **Done:** the user can guide a run through chat and access its resulting image cuts.

## Phase 13 — Overall Quality and Local Delivery
**Goal:** make the experience complete, clear, and easy to run locally.
- [ ] complete loading, progress, success, empty, and error states for the chat-guided flow
- [ ] validate the main paths with automated tests and a clean local run
- [ ] update the README with installation, local configuration, flow usage, API key storage, architecture, and limitations
- [ ] include demonstrable examples without large video files or secrets in the repository
- **Done:** one person can install, configure, and use the chat-guided flow locally with clear documentation.

## Outside This Roadmap
- Multi-user cloud deployment, authentication, distributed queues, and scale requirements
- Direct YouTube/TikTok downloads, processing videos that are hours long, and folder batch processing
- Advanced visual editor and additional image styles beyond the scope defined in the phases
