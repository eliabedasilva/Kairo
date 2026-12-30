"""Settings routes: masked read, validated write, and connection test."""

import logging

from fastapi import APIRouter, Request
from pydantic import ValidationError

from kairo.api.errors import ApiError
from kairo.api.schemas import (
    ConnectionCheck,
    ConnectionTestRequest,
    ConnectionTestResponse,
    KeyState,
    SettingsResponse,
    SettingsUpdate,
)
from kairo.config.checks import CheckResult, resolve_draft
from kairo.config.settings import (
    SECRET_FIELDS,
    Settings,
    key_sources,
    load_settings,
    public_settings,
    update_settings,
)

__all__ = ["router"]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _settings_path(request: Request):
    return request.app.state.settings_path


def _invalid_settings(exc: ValidationError) -> ApiError:
    fields = sorted({str(error["loc"][0]) for error in exc.errors() if error.get("loc")})
    logger.warning("invalid settings fields: %s", ", ".join(fields) or "unknown")
    return ApiError(422, "invalid_settings", "One or more settings are invalid.")


def _masked_response(settings: Settings, path) -> SettingsResponse:
    sources = key_sources(path)
    return SettingsResponse(
        settings=public_settings(settings),
        keys={
            field: KeyState(configured=source is not None, source=source)
            for field, source in sources.items()
        },
    )


@router.get("", response_model=SettingsResponse)
def read_settings(request: Request) -> SettingsResponse:
    """Return the effective settings with secrets reduced to presence flags."""
    path = _settings_path(request)
    return _masked_response(load_settings(path), path)


@router.put("", response_model=SettingsResponse)
def write_settings(request: Request, payload: SettingsUpdate) -> SettingsResponse:
    """Persist the full non-secret payload, keeping untouched secrets."""
    path = _settings_path(request)
    data = payload.model_dump()
    if data.get("autonomous_tool_call_limit") is None:
        data.pop("autonomous_tool_call_limit", None)
    clear_keys = data.pop("clear_keys", [])
    secrets = {field: data.pop(field) for field in SECRET_FIELDS if field in data}

    try:
        settings = update_settings(
            data,
            secrets=secrets,
            clear_keys=clear_keys,
            path=path,
        )
    except ValidationError as exc:
        raise _invalid_settings(exc) from exc
    except ValueError as exc:
        raise ApiError(
            422, "invalid_settings", "One or more settings are invalid."
        ) from exc

    return _masked_response(settings, path)


@router.post("/test", response_model=ConnectionTestResponse)
def test_settings(
    request: Request, payload: ConnectionTestRequest
) -> ConnectionTestResponse:
    """Test draft settings against the providers without persisting anything."""
    path = _settings_path(request)

    try:
        draft = resolve_draft(load_settings(path), payload.model_dump(exclude_none=True))
    except ValidationError as exc:
        raise _invalid_settings(exc) from exc

    try:
        results = request.app.state.connection_check(draft)
        llm = results["llm"]
        transcription = results["transcription"]
    except Exception as exc:
        logger.error("connection test failed (%s)", type(exc).__name__)
        raise ApiError(
            502, "provider_error", "The connection test could not run."
        ) from exc

    def _check(result: CheckResult) -> ConnectionCheck:
        if isinstance(result, ConnectionCheck):
            return result
        if isinstance(result, dict):
            return ConnectionCheck(**result)
        return ConnectionCheck(ok=bool(result.ok), message=str(result.message))

    return ConnectionTestResponse(llm=_check(llm), transcription=_check(transcription))
