# Phase 12 — Single-Run Core and Fixed Artifacts

## Goal

Make the core operate on **one active video** with **fixed artifact paths** and no HTTP dependency: save or replace the video, transcribe it on demand, clear the chat and its derived artifacts, reset the run for a new video, and expose one state snapshot for the future API. Done for roadmap Phase 12.

## Context

- See `specs/mission.md`, `specs/tech-stack.md`, and `specs/roadmap.md` Phase 12.
- The core pieces already exist and are validated:
  - `src/kairo/transcript/transcribe.py` turns a video/audio file into `[{start, end, text}]` with local `openai-whisper` or Groq ASR.
  - `src/kairo/agents/` contains the three specialist agents and the `Kairo Team`, all rebuilding their state from JSON artifacts.
  - `src/kairo/render/` contains the deterministic preview and final-image stages from Phase 11.
- The current paths are all derived from the transcript stem:
  - agents and team: `<name>.suggestions.json`, `<name>.reviewed.json`, `<name>.candidates.json`, `<name>.cuts.json`, `<name>.panel_candidates.json`, `<name>.panels.json`;
  - render: `data/outputs/<name>/preview/...`, `data/outputs/<name>/<cut_id>.png`, `<name>.render.json`;
  - video discovery: `data/videos/<stem>.{mp4,mov,mkv,...}`.
- There is no upload/transcription lifecycle in the core, no fixed layout, no single-run guard, and no run-level state snapshot.
- The app will have one active video and one chat. Phase 13 adds the HTTP API and Agno `JsonDb`; Phase 14–16 add the UI.
- Owner decisions for this replanning:
  1. One active video and one chat at a time; fixed artifact names instead of names derived from the video.
  2. Transcription is an explicit action (Transcribe button), not automatic on upload.
  3. **Clear** deletes the chat and the artifacts derived from it, but preserves the active video and `transcript.json`.
  4. A new upload replaces the video and transcript after confirmation and resets everything derived from the previous run.
  5. The back-end enforces a single run and refuses concurrent upload or generation.
  6. Rendering stays deterministic and outside the agent chat.
  7. Chat persistence is Phase 13 (Agno `JsonDb` at `data/chat/`).

## Approved Decisions

1. **One run at a time.** No multi-video, multi-chat, or batch mode. A new video is only accepted through an explicit replacement flow.
2. **Fixed artifact layout.** The target layout is:
   ```text
   data/videos/current.<ext>
   data/transcripts/transcript.json
   data/transcripts/suggestions.json
   data/transcripts/reviewed.json
   data/transcripts/candidates.json
   data/transcripts/cuts.json
   data/transcripts/panel_candidates.json
   data/transcripts/panels.json
   data/outputs/render.json
   data/outputs/preview/<cut_id>/p<n>_c<i>.png
   data/outputs/<cut_id>.png
   data/chat/
   data/settings.json
   ```
3. **Clear semantics.** The core Clear removes every chat-derived JSON artifact (`suggestions`, `reviewed`, `candidates`, `cuts`, `panel_candidates`, `panels`), `render.json`, preview images, and final PNGs. It preserves `transcript.json`, the active video, `data/settings.json`, and the YuNet model cache. Phase 13 owns clearing the persisted chat session through `ChatStore`.
4. **New upload semantics.** After the user confirms, the new upload deletes the active video, the transcript, the chat, and every derived artifact before committing the new video. Settings and the model cache are preserved.
5. **No HTTP or UI in this phase.** FastAPI routes, chat persistence, Settings, and React tabs belong to Phases 13–16.
6. **Render behavior is unchanged.** This phase only changes path resolution and lifecycle, not the preview/final algorithms or the 1080x1620 output.

## Contracts (approved in Task 1)

### `RunPaths`

Add `src/kairo/run/paths.py` with a frozen `RunPaths` dataclass that owns the fixed layout and is injectable for tests:

```python
@dataclass(frozen=True)
class RunPaths:
    root: Path = PROJECT_ROOT

    @property
    def data_dir(self) -> Path: ...
    @property
    def videos_dir(self) -> Path: ...
    @property
    def transcripts_dir(self) -> Path: ...
    @property
    def outputs_dir(self) -> Path: ...
    @property
    def current_video(self) -> Path | None: ...   # exactly one current.* or None
    @property
    def transcript(self) -> Path: ...
    # suggestions, reviewed, candidates, cuts, panel_candidates, panels
    @property
    def render(self) -> Path: ...
    @property
    def preview_dir(self) -> Path: ...
    @property
    def chat(self) -> Path: ...
    @property
    def settings(self) -> Path: ...
    def output_for(self, cut_id: str) -> Path: ...
```

Rules:
- `current_video` returns `None` when no `data/videos/current.*` exists and raises a clear `RunError` if more than one exists.
- Paths stored in JSON remain relative to the project root when possible, as in Phase 11.
- Tests build `RunPaths(root=tmp_path)`; production uses the project root.

### `RunWorkspace`

Add `src/kairo/run/workspace.py` with a `RunWorkspace` that owns the lifecycle:

```python
class RunWorkspace:
    def __init__(
        self,
        paths: RunPaths | None = None,
        *,
        transcribe_fn: Callable[..., list[dict]] = transcribe,
        video_probe: Callable[[Path], VideoInfo] = probe_video,
    ): ...

    def state(self) -> dict: ...
    def start_new_run(self, source: str | Path, *, replace: bool = False) -> Path: ...
    def transcribe(self, *, force: bool = False) -> Path: ...
    def clear_chat(self) -> list[Path]: ...
    def reset(self) -> list[Path]: ...
```

- **Single-run guard:** mutating methods acquire a non-blocking per-root lock. If another mutation is in progress, raise `RunBusyError`. The API must reuse one `RunWorkspace` instance (or the shared per-root lock) in Phase 13.
- **`start_new_run`:** validate the source extension and duration, copy it to a staging file inside `data/videos/`, then reset the previous run and atomically rename the staging file to `current.<ext>`. If validation fails, the previous run stays untouched.
- **`transcribe`:** require an active video. If `transcript.json` exists and `force=False`, return it without re-running. If `force=True`, transcribe to a temporary file first; only after success, clear the chat and derived artifacts and atomically replace `transcript.json`. A failed transcription leaves the previous transcript and artifacts intact.
- **`clear_chat`:** delete the chat file and every derived artifact, preserving the video, transcript, settings, and model cache. Safe to call when files are missing.
- **`reset`:** delete the video, transcript, chat, derived artifacts, and outputs. Used by the replacement flow; explicit Clear does **not** call it.
- **`state`:** read-only snapshot; no lock required. It must work when nothing exists yet.

### `load_run_state`

Add `src/kairo/run/state.py` with `load_run_state(paths) -> dict` returning a JSON-serializable snapshot:

```json
{
  "video": {
    "path": "data/videos/current.mp4",
    "exists": true,
    "duration": 42.1,
    "width": 1080,
    "height": 1920
  },
  "transcript": {
    "path": "data/transcripts/transcript.json",
    "exists": true,
    "segments": 34
  },
  "review": {
    "suggestions": true,
    "reviewed": true,
    "pending": 0,
    "applied": 8,
    "rejected": 0,
    "active_segments": 34
  },
  "find": {"candidates": 4, "cuts": 1},
  "panels": {"finalized": 1, "cut_ids": ["C1"]},
  "render": {
    "artifact": true,
    "previews": 30,
    "outputs": ["data/outputs/C1.png"]
  },
  "chat": {"path": "data/chat", "exists": true}
}
```

Missing files produce `false`, `0`, `null`, or empty lists. The snapshot is the contract Phase 13 exposes through `GET /api/state`.

### Video validation

- Accepted suffixes: `.mp4`, `.mov`, `.mkv`, `.avi`, `.webm` (same as the current render helper).
- Add `max_video_seconds` to `src/kairo/config/settings.py`, default **300**, with `KAIRO_MAX_VIDEO_SECONDS` env fallback. Reject longer videos with `VideoTooLongError`.
- Probe duration, width, and height with OpenCV (`cv2.VideoCapture`). Return a `VideoInfo(duration: float | None, width: int | None, height: int | None)`. If duration cannot be determined, accept the file with `duration=None` and a warning instead of rejecting a potentially valid container.
- Invalid or missing source: `InvalidVideoError`.

### Error types

Add a small exception hierarchy in `src/kairo/run/errors.py` so Phase 13 can map errors to HTTP codes:

- `RunError` (base)
- `ActiveRunError` (upload without replacement confirmation)
- `RunBusyError`
- `InvalidVideoError`
- `VideoTooLongError`
- `MissingVideoError`
- `TranscriptionError` (wraps ASR failures with context)

### Agent, team, and render migration

- Default sibling artifacts become fixed names in the transcript directory: `suggestions.json`, `reviewed.json`, `candidates.json`, `cuts.json`, `panel_candidates.json`, `panels.json`.
- `resolve_transcript_path` prefers `reviewed.json` next to the source transcript.
- `build_kairo_team`, `load_team_state`, and `run_team_turn` keep their signatures; only their default path resolution changes. Explicit path arguments remain supported for tests and advanced use.
- `agent_team.__main__` defaults to `data/transcripts/transcript.json`.
- `render/preview.py`:
  - `render_path_for(outputs_dir=None)` → `data/outputs/render.json`;
  - `resolve_video_path(videos_dir=None)` → the single `data/videos/current.*`;
  - default preview output → `data/outputs/preview`;
  - `__main__` defaults to the fixed transcript, panels, video, and render paths.
- `render/compose.py`:
  - `render_output_path` → `data/outputs/<cut_id>.png`;
  - `__main__` defaults to the fixed render and video paths.
- Existing local `data/transcripts/<name>.json` samples are **not** deleted, renamed, or rewritten by the implementation. Tests use temporary roots.

## Confirmed Decisions

1. **Max video duration:** approved `max_video_seconds=300` with `KAIRO_MAX_VIDEO_SECONDS` env fallback.
2. **Re-transcription:** approved `force=False` idempotent behavior, with `force=True` available in the core but not exposed in the Phase 15 UI.
3. **`RunWorkspace` name and API:** approved the proposed class and method names above.
4. **Legacy local artifacts:** approved leaving `data/transcripts/<name>.*` and `data/outputs/<name>/` untouched; no migration or cleanup.

Confirmed by the owner on 2026-11-23.

## Tasks

- [x] 1. **Design & contracts (owner-guided)** — confirm the fixed layout, `RunPaths`/`RunWorkspace` API, `load_run_state` schema, error types, max duration, re-transcription behavior, and no legacy cleanup. Touches: `specs/phase-12-single-run/plan.md`, `specs/tech-stack.md` (only if a contract changes).
- [x] 2. **Run paths, state, and workspace** — add `src/kairo/run/` with `RunPaths`, `RunWorkspace`, `load_run_state`, `probe_video`, atomic JSON/file helpers, the per-root lock, and the error hierarchy; add `max_video_seconds` to settings. Touches: `src/kairo/run/`, `src/kairo/config/settings.py`, `tests/run/`, `tests/config/test_settings.py`.
- [x] 3. **Migrate agents and team to fixed paths** — replace stem-derived defaults in `agent_transcript.py`, `agent_find.py`, `agent_panels.py`, `agent_team.py`, and `transcript/segments.py`; update their `__main__` defaults and tests to the fixed sibling names. Touches: `src/kairo/agents/`, `src/kairo/transcript/segments.py`, `tests/agents/`.
- [ ] 4. **Migrate render to fixed paths** — update `render/preview.py` and `render/compose.py` path helpers, default output directories, and `__main__` defaults; keep the preview/final algorithms unchanged. Touches: `src/kairo/render/`, `tests/render/`.
- [x] 5. **Fake tests and real-layout smoke check** — cover `start_new_run` (new, replacement, rejected active run, invalid/too-long source), `transcribe` (idempotent, force, failure rollback), `clear_chat` (preserves video/transcript), `reset`, the state snapshot, and the single-run guard with fakes and `tmp_path`; update the existing agent/render tests; run a local smoke check with a real transcript and video copied into a temporary run root, without provider calls. Touches: `tests/run/`, `tests/agents/`, `tests/render/`, `data/` (local copies only), `specs/phase-12-single-run/plan.md`.

## Validate

- `poetry run pytest -q` → green, with no model download, video access outside fixtures, or provider call.
- `poetry run ruff check src tests`
- `git diff --check`
- No stem-derived default artifact paths remain in `src/`; a search for `.{stem}.` / `f"{stem}.` in artifact helpers returns nothing.
- `start_new_run` writes exactly one `data/videos/current.<ext>`, and replacing a run removes the old video, transcript, chat, and derived artifacts.
- `transcribe` writes `data/transcripts/transcript.json` atomically; a failed fake transcription leaves the previous transcript and artifacts intact.
- `clear_chat` preserves the video and transcript, removes every derived JSON artifact and output, and is safe on an empty run.
- `reset` removes the video, transcript, chat, derived artifacts, and outputs, but preserves `data/settings.json` and the YuNet cache.
- `load_run_state` reports accurate paths, existence flags, counts, and final outputs before and after each lifecycle step.
- The real-layout smoke check uses a temporary `RunPaths` root with a real transcript/video copy and confirms the fixed layout end to end without modifying `data/`.

## Validation result (Task 5)

- Automated suite: `poetry run pytest -q` → **132 passed**; `poetry run ruff check src tests` clean; `git diff --check` clean.
- Fake coverage includes `RunPaths` layout and traversal rejection, empty/populated snapshots, video probing and probe-failure tolerance, `start_new_run` (new, replacement, rejected active run, invalid/too-long source, orphan cleanup), `transcribe` (fixed path, idempotent, force clear, failure rollback), `clear_chat` (preserves video/transcript/settings), `reset`, and the non-blocking single-run guard.
- Real-layout smoke check (temporary root, no provider call): `Breaking Bad - This Is Not Meth.mp4` (175.72s, 1280x720) staged as `current.mp4`; 42 transcript segments, 9 applied suggestions, 2 finalized cuts (`C4`, `C1`), 2 panel sets, 1 preview image and `C1.png`. Clear preserved the video and transcript and removed the derived artifacts; reset removed the run and preserved `data/settings.json`.
- The real file is 175.72s, comfortably below the configured 300s limit; no rejection occurred.

## Out of Scope

- FastAPI routes, request/response contracts, and error-code mapping (Phase 13).
- Agno `JsonDb` chat persistence and `delete_session` (Phase 13).
- React tabs, upload UI, Transcribe button, Settings, Previews, and download (Phases 14–16).
- Changes to agent prompts, team routing, preview candidates, crop rules, or the 1080x1620 render.
- Multi-video, batch processing, or concurrent runs.
- Migration or cleanup of existing local `data/transcripts/<name>.*` and `data/outputs/<name>/` samples.

## Risks

- The path migration touches many tests and defaults; keep explicit path arguments working and update tests in the same task.
- A process-level lock only protects one process; Phase 13 must reuse a single `RunWorkspace` (or the shared per-root lock) across requests.
- Deleting the outputs directory while a preview render is running must be prevented by the same lock.
- OpenCV duration probing can be unreliable for some containers; the unknown-duration fallback avoids false rejections.
- Phase 13 uses `delete_session` on the `data/chat/` store; the core no longer deletes the chat store, so `clear_chat` is responsible only for derived artifacts.
