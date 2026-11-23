export type LlmProvider = "ollama" | "openrouter" | "groq";
export type TranscribeProvider = "local" | "groq";

export interface SettingsValues {
  transcribe_provider: TranscribeProvider;
  whisper_model: string;
  groq_whisper_model: string;
  language: string;
  render_candidate_count: number;
  render_preview_size: number;
  max_video_seconds: number;
  llm_provider: LlmProvider;
  ollama_model: string;
  openrouter_model: string;
  groq_model: string;
  ollama_host: string | null;
}

export interface KeyState {
  configured: boolean;
  source: "settings" | "env" | null;
}

export interface SettingsResponse {
  settings: SettingsValues;
  keys: Record<string, KeyState>;
}

export interface SettingsUpdate extends SettingsValues {
  openrouter_api_key?: string;
  groq_api_key?: string;
  clear_keys?: string[];
}

export type ConnectionDraft = Partial<SettingsValues> & {
  openrouter_api_key?: string;
  groq_api_key?: string;
};

export interface ConnectionCheck {
  ok: boolean;
  message: string;
}

export interface ConnectionTestResponse {
  llm: ConnectionCheck;
  transcription: ConnectionCheck;
}

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) {
    let code = "unknown_error";
    let message = `The request failed (${response.status}).`;
    try {
      const body = (await response.json()) as {
        error?: { code?: string; message?: string };
      };
      if (body.error?.code) {
        code = body.error.code;
      }
      if (body.error?.message) {
        message = body.error.message;
      }
    } catch {
      // Keep the fallback message when the body is not JSON.
    }
    throw new ApiRequestError(response.status, code, message);
  }
  return (await response.json()) as T;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export function getHealth(): Promise<{ status: string }> {
  return request<{ status: string }>("/api/health");
}

export function getSettings(): Promise<SettingsResponse> {
  return request<SettingsResponse>("/api/settings");
}

export function saveSettings(payload: SettingsUpdate): Promise<SettingsResponse> {
  return request<SettingsResponse>("/api/settings", jsonInit("PUT", payload));
}

export function testSettings(
  draft: ConnectionDraft,
): Promise<ConnectionTestResponse> {
  return request<ConnectionTestResponse>(
    "/api/settings/test",
    jsonInit("POST", draft),
  );
}
