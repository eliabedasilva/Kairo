import type {
  ChatHistoryResponse,
  RunState,
  SettingsResponse,
  SettingsValues,
} from "../api";

export const defaultSettings: SettingsValues = {
  transcribe_provider: "local",
  whisper_model: "medium",
  groq_whisper_model: "whisper-large-v3-turbo",
  language: "en",
  render_candidate_count: 5,
  render_preview_size: 540,
  max_video_seconds: 300,
  llm_provider: "openrouter",
  ollama_model: "gpt-oss:120b-cloud",
  openrouter_model: "baidu/ernie-5.5-flash-preview:free",
  groq_model: "openai/gpt-oss-120b",
  ollama_host: null,
};

export const settingsResponse: SettingsResponse = {
  settings: defaultSettings,
  keys: {
    openrouter_api_key: { configured: true, source: "settings" },
    groq_api_key: { configured: false, source: null },
  },
};

export function jsonResponse(body: unknown, ok = true): Response {
  return { ok, json: async () => body } as Response;
}

export const emptyState: RunState = {
  video: { path: null, exists: false, duration: null, width: null, height: null },
  transcript: {
    path: "data/transcripts/transcript.json",
    exists: false,
    segments: 0,
  },
  review: {
    suggestions: false,
    reviewed: false,
    pending: 0,
    applied: 0,
    rejected: 0,
    active_segments: 0,
  },
  find: {
    candidates: 0,
    cuts: 0,
    proposed: 0,
    confirmed: 0,
    discarded: 0,
  },
  panels: { finalized: 0, cut_ids: [] },
  render: { artifact: false, previews: 0, outputs: [] },
  chat: { path: "data/chat", exists: false, started: false },
};

export const videoOnlyState: RunState = {
  ...emptyState,
  video: {
    path: "data/videos/current.mp4",
    exists: true,
    duration: 42.4,
    width: 1280,
    height: 720,
  },
};

export const readyState: RunState = {
  ...videoOnlyState,
  transcript: {
    path: "data/transcripts/transcript.json",
    exists: true,
    segments: 12,
  },
  review: {
    suggestions: true,
    reviewed: true,
    pending: 2,
    applied: 5,
    rejected: 0,
    active_segments: 10,
  },
  find: {
    candidates: 4,
    cuts: 1,
    proposed: 1,
    confirmed: 1,
    discarded: 2,
  },
  panels: { finalized: 1, cut_ids: ["C1"] },
  chat: { path: "data/chat", exists: true, started: true },
};

export const storedState: RunState = {
  ...videoOnlyState,
  transcript: {
    path: "data/transcripts/transcript.json",
    exists: true,
    segments: 12,
  },
  chat: { path: "data/chat", exists: true, started: false },
};

export const chatHistory: ChatHistoryResponse = {
  messages: [
    { role: "user", content: "Review the transcript", created_at: 1 },
    { role: "assistant", content: "I found three deletions.", created_at: 1 },
  ],
};
