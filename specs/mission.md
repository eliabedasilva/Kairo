# Kairo — Mission

## Name
**Kairo**, from *Kairós* (καιρός): the opportune moment—the right time. Unlike *chronos* (elapsed time).
The project captures a decisive moment in a video and freezes it into an image.

## Problem
Clip creators working with podcasts, livestreams, TikTok, Reels, and Shorts spend hours finding 30–60 seconds with a complete story and turning it into postable content.
Current tools (Opus Clip, Vizard, Captions, Cortfy) focus on **vertical video clips in 9:16**.

There is a parallel viral format that is often overlooked: the **image cut** — one image made of N joined frames with a burned-in caption, telling a micro-story on its own. It is common in TikTok photo mode, Instagram carousels, Facebook, and YouTube posts.

There is no simple open-source tool that automates this format.

## Vision
> Drop in one short video (30–90 seconds) and get one ready-to-post image that tells a story with a beginning, middle, and partial ending.

The flow is chat-guided: the user drops one video and confirms that it should be saved and transcribed, then reviews the transcript and cuts with the agent team, and chooses the final frames in the Previews tab.

Real reference example: `docs/mockups/` plus a screenshot of the creator's feed (a 2-column by 3-row grid, joined frames, meme-style captions with a black stroke, read in the order 1–2 / 3–4 / 5–6).

## Locked Output (MVP)
- One vertical image at **1080x1620**, a **seamless 2x3 grid with no gaps**
- Six panels: a clean video frame + a burned-in meme-style caption (white/yellow, black outline, bottom-aligned and centered)
- No header, title, or watermark. Captions are the only text.
- Z-shaped reading order: 1–2 on top, 3–4 in the middle, 5–6 on the bottom.
- Each panel contains one short utterance (5–20 words) with a real video timestamp.

Alignment mockups:
- `docs/mockups/mockup_C_grade2x2_limpa.png` (rejected: too little content)
- `docs/mockups/mockup_D_grade2x3_padrao.png` (adopted as the standard)

## Users
1. **Content creators:** podcasters, clip channels, social media managers — they need volume without manual editing.
2. **Developers:** refer to the project as an open-source transcription → review → cut → panels pipeline.

## MVP Scope
Deliverables:
1. **Local web app:** React + TypeScript + Vite front-end with a FastAPI back-end, launched locally with one command that opens the browser. The app has three tabs:
   - **Chat:** drop one video and confirm that it should be saved and transcribed, then discuss the transcript, cuts, and panels with the Agno team; replies render as markdown. The user reviews and approves or overrides the agents' suggestions and guides which cuts are generated.
   - **Previews:** inspect each confirmed cut, choose one candidate frame per panel, generate the 1080x1620 image, and download it.
   - **Settings:** configure providers, models, language, render options, and API keys.
   - **Single run:** one active video and one chat at a time. Clear deletes the chat and the artifacts derived from it, but preserves the video and raw transcript, and returns the Chat tab to its start screen, where the stored video and transcript can start a new conversation. A new upload replaces the video and transcript after confirmation and resets the previous run.
2. **Provider configuration:** API keys can be edited in Settings; saved keys persist in `data/settings.json`, with a project-root `.env` file loaded via `load_dotenv` as fallback. `.env` and `data/settings.json` are excluded from version control, and keys are not returned to the front-end or written to logs. Plaintext at rest is accepted for now.
3. **Examples and README:** input/output examples plus installation, local configuration, usage, architecture, limitations, and roadmap.

Out of scope for the MVP:
- YouTube/TikTok downloads, 2-hour videos, authentication, database server, queue, multi-user support, multiple active videos or chats, advanced visual editor, multi-tenant/cloud deployment, mobile app.

## Success Criteria
- [ ] Three test videos produce three 2x3 images that are legible on a phone
- [ ] The caption matches the frame timestamp (±0.5s)
- [ ] The story has a hook in panel 1 and a closing beat in panel 6 (human evaluation)
- [ ] A clean local setup can launch the app with one command and open the browser
- [ ] The chat-guided flow lets the user drop one video, confirm save and transcription, discuss the transcript, cuts, and panels in markdown, approve or override the agents' suggestions, and guide which cuts are generated
- [ ] The Previews tab shows candidate frames per panel and produces a downloadable 1080x1620 image
- [ ] Clear removes the chat and its derived artifacts without deleting the video or transcript, and a new upload resets the run after confirmation
- [ ] Provider keys load from `.env` or Settings on the back-end, stay out of version control, and are not exposed in front-end responses or logs
- [ ] The README documents installation, local configuration, the chat-guided flow, output, and architecture

## Principles
1. The core is pure and testable; the UI is a thin shell.
2. Local-first and free by default. Cloud/paid LLM use is opt-in.
3. Automatic with manual override. AI suggests; the human adjusts. Agents propose changes; the user decides which ones are applied.
4. Make trade-offs explicit in the README. Honesty over hype.
5. Spec-driven: nothing is coded without a spec in `specs/`.
6. One active run at a time. A single video, a single chat, and fixed artifacts keep the local flow simple.
