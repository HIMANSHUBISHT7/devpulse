"""Read-only connector framework.

Design rules (enforced by tests):
* Only HTTP GET is ever issued. There is no write path to any external platform.
* Transient failures (network errors, 5xx, 429) are retried with exponential backoff.
* Rate-limit headers are honoured; a connector raises RateLimited rather than hammering.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)


class ConnectorError(Exception):
    pass


class NotFound(ConnectorError):
    pass


class RateLimited(ConnectorError):
    def __init__(self, retry_after: float | None = None):
        super().__init__(f"rate limited (retry after {retry_after}s)")
        self.retry_after = retry_after


class Transient(ConnectorError):
    """Retryable failure."""


@dataclass
class VerifyResult:
    ok: bool
    platform: str
    username: str
    detail: str = ""
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class ReadOnlyConnector:
    platform = "unknown"
    base_url = ""
    max_attempts = 3

    def __init__(self, token: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        headers = {"User-Agent": "devpulse-readonly", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(
            base_url=self.base_url, headers=headers, transport=transport, timeout=15.0
        )
        self.authenticated = bool(token)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, **params):
        @retry(
            retry=retry_if_exception_type(Transient),
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential(multiplier=0.2, max=5),
            reraise=True,
        )
        async def attempt():
            try:
                r = await self._client.get(path, params=params or None)
            except httpx.TransportError as e:
                raise Transient(str(e)) from e
            if r.status_code == 404:
                raise NotFound(path)
            if r.status_code in (403, 429) and (
                r.headers.get("x-ratelimit-remaining") == "0" or r.status_code == 429
            ):
                ra = r.headers.get("retry-after")
                raise RateLimited(float(ra) if ra and ra.isdigit() else None)  # may be a date
            if r.status_code >= 500:
                raise Transient(f"{r.status_code} from {path}")
            if r.status_code == 401 and self.authenticated:
                raise ConnectorError("401: the stored token was rejected, add a new one")
            if r.status_code >= 400:
                raise ConnectorError(f"{r.status_code} from {path}")
            try:
                return r.json()
            except ValueError as e:
                raise ConnectorError(f"answer from {path} is not JSON") from e

        return await attempt()

    async def verify(self, username: str) -> VerifyResult:  # pragma: no cover - interface
        raise NotImplementedError
