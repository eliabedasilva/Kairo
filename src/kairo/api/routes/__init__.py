"""HTTP routes for the local FastAPI back-end."""

from kairo.api.routes.chat import router as chat_router
from kairo.api.routes.health import router as health_router
from kairo.api.routes.render import router as render_router
from kairo.api.routes.run import router as run_router
from kairo.api.routes.settings import router as settings_router

__all__ = [
    "chat_router",
    "health_router",
    "render_router",
    "run_router",
    "settings_router",
]
