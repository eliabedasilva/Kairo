"""Pydantic request and response models for the local API."""

from typing import Literal

from pydantic import BaseModel, Field

__all__ = [
    "ChatHistoryResponse",
    "ChatMessage",
    "ChatRequest",
    "ChatResponse",
    "ClearResponse",
    "ErrorInfo",
    "ErrorResponse",
    "TranscribeResponse",
    "VideoResponse",
]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    created_at: int | None = None


class ChatHistoryResponse(BaseModel):
    messages: list[ChatMessage]


class ChatResponse(BaseModel):
    reply: str
    member: str | None = None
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


class ErrorInfo(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorInfo
