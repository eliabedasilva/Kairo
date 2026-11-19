"""HTTP routes for the local FastAPI back-end."""

from kairo.api.routes.health import router as health_router

__all__ = ["health_router"]
