"""Pydantic request and response models for the local API."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "ChatHistoryResponse",
    "ChatMessage",
    "ChatRequest",
    "ChatResponse",
    "ChatStartRequest",
    "ChatStartResponse",
    "ClearResponse",
    "ConnectionCheck",
    "ConnectionTestRequest",
    "ConnectionTestResponse",
    "ErrorInfo",
    "ErrorResponse",
    "KeyState",
    "PreviewGenerationStatus",
    "RenderAvailability",
    "RenderCandidate",
    "RenderCut",
    "RenderPanel",
    "RenderPreviews",
    "RenderStateResponse",
    "SelectionRequest",
    "SettingsResponse",
    "SettingsUpdate",
    "TranscribeResponse",
    "TranscriptionStatus",
    "VideoResponse",
]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: int | None = None
    member: str | None = None
    duration_ms: int | None = None


class ChatHistoryResponse(BaseModel):
    messages: list[ChatMessage]


class ChatResponse(BaseModel):
    reply: str
    member: str | None = None
    state: dict
    duration_ms: int | None = None


class ChatStartRequest(BaseModel):
    language: str | None = Field(default=None, max_length=64)


class ChatStartResponse(BaseModel):
    state: dict


class VideoResponse(BaseModel):
    video: str
    state: dict


class TranscribeResponse(BaseModel):
    transcript: str
    state: dict


class ClearResponse(BaseModel):
    removed: list[str]
    state: dict


class RenderCandidate(BaseModel):
    index: int
    timestamp: float
    score: float
    image: str


class RenderPanel(BaseModel):
    panel_index: int
    text: str
    start: float
    end: float
    selected: int | None = None
    candidates: list[RenderCandidate]


class RenderCut(BaseModel):
    cut_id: str
    title: str
    start: float | None = None
    end: float | None = None
    status: Literal["no_preview", "ready", "rendered", "incomplete"]
    detail: str | None = None
    output: str | None = None
    download: str | None = None
    panels: list[RenderPanel]


class RenderPreviews(BaseModel):
    exists: bool
    outdated: bool


class RenderAvailability(BaseModel):
    exists: bool


class RenderStateResponse(BaseModel):
    previews: RenderPreviews
    panels: RenderAvailability
    video: RenderAvailability
    transcript: RenderAvailability
    cuts: list[RenderCut]


class PreviewGenerationStatus(BaseModel):
    active: bool = False
    completed_panels: int = 0
    total_panels: int = 0
    started_at_ms: int | None = None


class TranscriptionStatus(BaseModel):
    active: bool = False
    started_at_ms: int | None = None


class SelectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_index: int


class ErrorInfo(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorInfo


class KeyState(BaseModel):
    """Presence and origin of a secret setting; never the value itself."""

    configured: bool
    source: Literal["settings", "env"] | None = None


class SettingsResponse(BaseModel):
    settings: dict[str, Any]
    keys: dict[str, KeyState]


class SettingsUpdate(BaseModel):
    """Full non-secret payload; secrets are optional and empty means unchanged."""

    model_config = ConfigDict(extra="forbid")

    transcribe_provider: Any
    whisper_model: Any
    groq_whisper_model: Any
    language: Any
    render_candidate_count: Any
    render_preview_size: Any
    max_video_seconds: Any
    autonomous_tool_call_limit: Any = None
    llm_provider: Any
    ollama_model: Any
    openrouter_model: Any
    groq_model: Any
    google_model: Any
    ollama_host: Any = None
    openrouter_api_key: Any = None
    groq_api_key: Any = None
    google_api_key: Any = None
    clear_keys: list[str] = Field(default_factory=list)


class ConnectionTestRequest(BaseModel):
    """Optional draft values so the user can test before saving."""

    model_config = ConfigDict(extra="forbid")

    transcribe_provider: Any = None
    whisper_model: Any = None
    groq_whisper_model: Any = None
    language: Any = None
    render_candidate_count: Any = None
    render_preview_size: Any = None
    max_video_seconds: Any = None
    autonomous_tool_call_limit: Any = None
    llm_provider: Any = None
    ollama_model: Any = None
    openrouter_model: Any = None
    groq_model: Any = None
    google_model: Any = None
    ollama_host: Any = None
    openrouter_api_key: Any = None
    groq_api_key: Any = None
    google_api_key: Any = None


class ConnectionCheck(BaseModel):
    ok: bool
    message: str


class ConnectionTestResponse(BaseModel):
    llm: ConnectionCheck
    transcription: ConnectionCheck
