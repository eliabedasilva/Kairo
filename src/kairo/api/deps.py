"""Shared FastAPI helpers for serializing run mutations."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import Request

from kairo.api.errors import ApiError

__all__ = ["mutation_lock"]


@contextmanager
def mutation_lock(request: Request) -> Iterator[None]:
    """Serialize API mutations; a second operation receives a stable busy error."""
    lock: threading.Lock = request.app.state.run_lock
    if not lock.acquire(blocking=False):
        raise ApiError(409, "busy", "Another run operation is in progress.")
    try:
        yield
    finally:
        lock.release()
