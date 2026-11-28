# Example artifacts

Small, self-contained outputs from a local Kairo run. They show what the
pipeline produces without committing a video, a model, or any credential.

| File | Artifact | Notes |
|---|---|---|
| `transcript.json` | raw transcription | 41 segments with `start`, `end`, and `text` |
| `panels.json` | confirmed cut + six panels | one cut (`C1`) trimmed from a three-cut run; the title was shortened for the example |
| `C1.png` | final image | 1080x1620, six cropped frames with verbatim captions |

## Provenance

- Source: a short local test clip transcribed with the local Whisper `medium`
  model.
- Cuts and panels: proposed by the agent team and confirmed in the chat.
- Final image: rendered by the deterministic preview/final stage (Phase 11)
  from the frames selected in the Previews tab.
- The video itself is not in the repository (`*.mp4` is ignored), and no API
  key is present in these files.

## Reproduce

1. Put a short video at `data/videos/current.mp4` (MP4, MOV, MKV, AVI, or
   WebM; the default limit is 300 s).
2. In the Chat tab, drop the video, confirm save and transcription, and ask
   the team to review the transcript and propose cuts.
3. Confirm the cuts and panels you want.
4. In the Previews tab, generate previews, pick one frame per panel, generate
   the image, and download it.

`transcript.json` and `panels.json` can also be copied into
`data/transcripts/` to explore the Previews tab without calling a provider.
Preview candidate images still have to be generated from a real video, since
they are cropped frames.
