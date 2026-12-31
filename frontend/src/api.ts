export type LlmProvider = "ollama" | "openrouter" | "groq" | "google";
export type TranscribeProvider = "local" | "groq";

export interface SettingsValues {
  transcribe_provider: TranscribeProvider;
  whisper_model: string;
  groq_whisper_model: string;
  language: string;
  render_candidate_count: number;
  render_preview_size: number;
  max_video_seconds: number;
  autonomous_tool_call_limit: number;
  llm_provider: LlmProvider;
  ollama_model: string;
  openrouter_model: string;
  groq_model: string;
  google_model: string;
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
  google_api_key?: string;
  clear_keys?: string[];
}

export type ConnectionDraft = Partial<SettingsValues> & {
  openrouter_api_key?: string;
  groq_api_key?: string;
  google_api_key?: string;
};

export interface ConnectionCheck {
  ok: boolean;
  message: string;
}

export interface ConnectionTestResponse {
  llm: ConnectionCheck;
  transcription: ConnectionCheck;
}

export interface RunState {
  video: {
    path: string | null;
    exists: boolean;
    duration: number | null;
    width: number | null;
    height: number | null;
  };
  transcript: { path: string; exists: boolean; segments: number };
  review: {
    suggestions: boolean;
    reviewed: boolean;
    pending: number;
    applied: number;
    rejected: number;
    active_segments: number;
  };
  find: {
    candidates: number;
    cuts: number;
    proposed: number;
    confirmed: number;
    discarded: number;
  };
  panels: { finalized: number; cut_ids: string[] };
  render: { artifact: boolean; previews: number; outputs: string[] };
  chat: { path: string; exists: boolean; started: boolean };
}

export type RenderCutStatus =
  | "no_preview"
  | "ready"
  | "rendered"
  | "incomplete";

export interface RenderCandidate {
  index: number;
  timestamp: number;
  score: number;
  image: string;
}

export interface RenderPanel {
  panel_index: number;
  text: string;
  start: number;
  end: number;
  selected: number | null;
  candidates: RenderCandidate[];
}

export interface RenderCut {
  cut_id: string;
  title: string;
  start: number | null;
  end: number | null;
  status: RenderCutStatus;
  detail: string | null;
  output: string | null;
  download: string | null;
  panels: RenderPanel[];
}

export interface RenderState {
  previews: { exists: boolean; outdated: boolean };
  panels: { exists: boolean };
  video: { exists: boolean };
  transcript: { exists: boolean };
  cuts: RenderCut[];
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  created_at: number | null;
  member?: string | null;
}

export interface ChatHistoryResponse {
  messages: ChatMessage[];
}

export interface ChatTurnResponse {
  reply: string;
  member: string | null;
  state: unknown;
}

export interface ChatStartResponse {
  state: RunState;
}

export interface VideoResponse {
  video: string;
  state: RunState;
}

export interface TranscribeResponse {
  transcript: string;
  state: RunState;
}

export interface ClearResponse {
  removed: string[];
  state: RunState;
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

export function errorText(error: unknown): string {
  if (error instanceof ApiRequestError) {
    return error.message;
  }
  return "Something went wrong. Try again.";
}

async function readError(response: Response): Promise<ApiRequestError> {
  let code = "unknown_error";
  let message = `The request failed (${response.status}).`;
  let hasApiError = false;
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
    hasApiError = Boolean(body.error?.code || body.error?.message);
  } catch {
    // Keep the fallback message when the body is not JSON.
  }
  if ((response.status === 404 || response.status === 405) && !hasApiError) {
    message =
      "The local server does not support this action. Restart kairo-web and try again.";
  }
  return new ApiRequestError(response.status, code, message);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) {
    throw await readError(response);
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

export function getState(): Promise<RunState> {
  return request<RunState>("/api/state");
}

export function uploadVideo(file: File, replace: boolean): Promise<VideoResponse> {
  const body = new FormData();
  body.append("file", file);
  body.append("replace", replace ? "true" : "false");
  return request<VideoResponse>("/api/video", { method: "POST", body });
}

export function transcribeVideo(force = false): Promise<TranscribeResponse> {
  const query = force ? "?force=true" : "";
  return request<TranscribeResponse>(`/api/transcribe${query}`, { method: "POST" });
}

export function getChat(): Promise<ChatHistoryResponse> {
  return request<ChatHistoryResponse>("/api/chat");
}

export function startChat(): Promise<ChatStartResponse> {
  const language =
    typeof navigator !== "undefined" ? navigator.language : undefined;
  return request<ChatStartResponse>(
    "/api/chat/start",
    jsonInit("POST", { language }),
  );
}

export function sendChat(message: string): Promise<ChatTurnResponse> {
  return request<ChatTurnResponse>("/api/chat", jsonInit("POST", { message }));
}

export function clearChat(): Promise<ClearResponse> {
  return request<ClearResponse>("/api/clear", { method: "POST" });
}

export function getRenderState(): Promise<RenderState> {
  return request<RenderState>("/api/render");
}

export function generatePreviews(): Promise<RenderState> {
  return request<RenderState>("/api/render/previews", { method: "POST" });
}

export function selectCandidate(
  cutId: string,
  panelIndex: number,
  candidateIndex: number,
): Promise<RenderState> {
  return request<RenderState>(
    `/api/render/cuts/${encodeURIComponent(cutId)}/panels/${panelIndex}/selection`,
    jsonInit("PUT", { candidate_index: candidateIndex }),
  );
}

export function renderCut(cutId: string): Promise<RenderState> {
  return request<RenderState>(
    `/api/render/cuts/${encodeURIComponent(cutId)}/render`,
    { method: "POST" },
  );
}

export function renderDownloadUrl(cutIds: string[]): string {
  const ids = cutIds.map((id) => encodeURIComponent(id)).join(",");
  return `/api/render/download?cut_ids=${ids}`;
}

function downloadFilename(response: Response, cutIds: string[]): string {
  const disposition = response.headers?.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  if (match?.[1]) {
    return match[1].trim();
  }
  return cutIds.length === 1 ? `${cutIds[0]}.png` : "kairo-previews.zip";
}

/** Save a blob with the given filename through a temporary anchor. */
export function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/**
 * Fetch one PNG or a ZIP and hand it to the browser.
 *
 * A download cannot be a plain link: the API answers with JSON errors, and the
 * UI must show them instead of navigating to a raw error document.
 */
export async function downloadRender(cutIds: string[]): Promise<string> {
  const response = await fetch(renderDownloadUrl(cutIds));
  if (!response.ok) {
    throw await readError(response);
  }
  const filename = downloadFilename(response, cutIds);
  triggerDownload(await response.blob(), filename);
  return filename;
}
