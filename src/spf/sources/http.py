"""A small, polite HTTP client shared by all data sources.

Every request carries a User-Agent with the repository URL, waits so that each
host sees at most one request per ``min_seconds_between_requests``, and retries
transient failures (network errors and 5xx) a couple of times.
"""

from __future__ import annotations

import logging
import time
from types import TracebackType
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from spf.config import settings

log = logging.getLogger(__name__)

# httpx logs every request URL at INFO level. ENTSO-E URLs carry the security
# token, so keep those loggers quiet whatever level the application uses.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

RETRIES = 2
RETRY_BACKOFF_SECONDS = 5.0


class HttpGetter(Protocol):
    """Anything that can GET a URL; ``PoliteClient`` in production, a fake in tests."""

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response: ...


class PoliteClient:
    """GET-only HTTP client with per-host rate limiting and simple retries."""

    def __init__(self, min_interval: float | None = None, timeout: float | None = None) -> None:
        cfg = settings()["http"]
        self._min_interval = (
            cfg["min_seconds_between_requests"] if min_interval is None else min_interval
        )
        self._client = httpx.Client(
            headers={"User-Agent": cfg["user_agent"]},
            timeout=cfg["timeout_seconds"] if timeout is None else timeout,
            follow_redirects=True,
        )
        self._last_request: dict[str, float] = {}

    def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        """GET ``url``; returns the response for any status code below 500.

        Raises ``httpx.HTTPError`` if the request still fails after the retries.
        Callers must not pass secrets in ``params`` unless they also keep them
        out of anything they log or store.
        """
        host = urlsplit(url).netloc
        for attempt in range(RETRIES + 1):
            self._wait_for(host)
            try:
                response = self._client.get(url, params=params)
                if response.status_code < 500:
                    return response
                error: Exception = httpx.HTTPStatusError(
                    f"server error {response.status_code}",
                    request=response.request,
                    response=response,
                )
            except httpx.TransportError as exc:
                error = exc
            finally:
                self._last_request[host] = time.monotonic()
            if attempt < RETRIES:
                log.warning("%s failed (%s), retrying", host, type(error).__name__)
                time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
        raise error

    def _wait_for(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            delay = last + self._min_interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)

    def close(self) -> None:
        """Close the underlying connection pool."""
        self._client.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
