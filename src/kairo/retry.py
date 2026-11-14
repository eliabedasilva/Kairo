"""Shared retry helper for agent calls."""

import time

DEFAULT_MAX_ATTEMPTS = 2
DEFAULT_RETRY_DELAY_SECONDS = 3.0


def run_with_retry(
    agent,
    prompt: str,
    extract,
    attempts: int = DEFAULT_MAX_ATTEMPTS,
    delay: float = DEFAULT_RETRY_DELAY_SECONDS,
):
    """Run the agent and extract usable output, retrying once before failing.

    Retries both provider errors and empty/unparseable responses (some
    providers swallow transient failures into empty content instead of raising).
    Validation of the extracted data stays outside and keeps failing fast.
    """
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            result = agent.run(prompt)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        else:
            data = extract(result)
            if data is not None:
                return data
            last_error = RuntimeError("agent returned no usable output")
        if attempt < attempts:
            time.sleep(delay)
    raise RuntimeError(f"agent failed after {attempts} attempts: {last_error}") from last_error
