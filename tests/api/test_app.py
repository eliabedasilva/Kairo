from io import BytesIO

from fastapi.testclient import TestClient

import kairo.api as api_package
import kairo.api.app as api_app

client = TestClient(api_app.app)


def test_health_endpoint_does_not_expose_api_keys(monkeypatch) -> None:
    secret = "test-only-api-key"
    monkeypatch.setenv("OPENROUTER_API_KEY", secret)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert secret not in response.text


def test_package_exposes_the_web_entrypoint() -> None:
    # `pyproject.toml` declares `kairo-web = "kairo.api:main"`.
    assert api_package.main is api_app.main
    assert api_package.create_app is api_app.create_app


def test_web_entrypoint_loads_local_config_and_starts_server(monkeypatch, tmp_path) -> None:
    (tmp_path / "index.html").touch()
    events = []

    class FakeThread:
        def __init__(self, target, args, daemon) -> None:
            events.append(("browser-thread", args, daemon))

        def start(self) -> None:
            events.append(("browser-start",))

    monkeypatch.setattr(api_app, "FRONTEND_DIST", tmp_path)
    monkeypatch.setattr(api_app, "load_dotenv", lambda path: events.append(("dotenv", path)))
    monkeypatch.setattr(api_app, "Thread", FakeThread)
    monkeypatch.setattr(
        api_app.uvicorn,
        "run",
        lambda application, **options: events.append(("server", application, options)),
    )

    api_app.main()

    assert events[0] == ("dotenv", api_app.PROJECT_ROOT / ".env")
    assert events[1] == ("browser-thread", ("http://127.0.0.1:8000",), True)
    assert events[2] == ("browser-start",)
    assert events[3][0] == "server"
    assert events[3][2] == {"host": "127.0.0.1", "port": 8000, "log_level": "info"}


def test_browser_opens_after_health_check_succeeds(monkeypatch) -> None:
    opened_urls = []
    monkeypatch.setattr(
        api_app, "urlopen", lambda *args, **kwargs: BytesIO(b'{"status":"ok"}')
    )
    monkeypatch.setattr(
        api_app.webbrowser, "open", lambda url: opened_urls.append(url) or True
    )

    api_app._open_browser_when_ready("http://127.0.0.1:8000")

    assert opened_urls == ["http://127.0.0.1:8000"]
