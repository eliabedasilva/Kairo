"""Kairo's local FastAPI back-end.

`kairo-web` (see `pyproject.toml`) resolves to `kairo.api:main`, so the launcher
stays importable from the package root. The ASGI app itself lives in
`kairo.api.app`; it is intentionally not re-exported here so that
`kairo.api.app` keeps pointing at the module.
"""

from kairo.api.app import create_app, main

__all__ = ["create_app", "main"]
