import type { SettingsResponse, SettingsValues } from "../api";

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
