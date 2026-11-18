"""Health routes for the local back-end."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Report that the local API is ready."""
    return {"status": "ok"}
