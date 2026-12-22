"""Polite HTTP client: per-host pacing, exponential backoff, transparent stats."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class HttpError(Exception):
    """Raised when a request fails after all retries (or with a fatal status)."""

    def __init__(self, message: str, *, url: str, status: int | None = None, body: str | None = None) -> None:
        super().__init__(message)
        self.url = url
        self.status = status
        self.body = body


@dataclass
class HttpStats:
    requests: int = 0
    retries: int = 0
    bytes_received: int = 0
    status_counts: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "retries": self.retries,
            "bytesReceived": self.bytes_received,
            "statusCounts": dict(self.status_counts),
        }


class PoliteHttpClient:
    """Synchronous httpx wrapper used by both office clients.

    * one request at a time, with a minimum gap per host (``request_delay_ms``)
    * retries 429 / 5xx / timeouts / connection resets with exponential backoff
    * honours ``Retry-After`` on 429
    * never retries 400/401/403/404 (fatal for that call, surfaced to caller)
    """

    def __init__(
        self,
        user_agent: str,
        *,
        request_delay_ms: int = 350,
        max_retries: int = 4,
        timeout_s: float = 40.0,
        sleep_fn=time.sleep,
        monotonic_fn=time.monotonic,
    ) -> None:
        self.user_agent = user_agent
        self.base_delay_s = max(0.0, request_delay_ms / 1000.0)
        self.max_retries = max(0, int(max_retries))
        self.timeout_s = timeout_s
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._last_request_at: dict[str, float] = {}
        self.stats = HttpStats()
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_s),
            follow_redirects=False,
            headers={"User-Agent": user_agent, "Accept": "*/*"},
        )

    # ------------------------------------------------------------------ utils
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteHttpClient":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _pace(self, host: str, delay_s: float | None) -> None:
        delay = self.base_delay_s if delay_s is None else max(0.0, delay_s)
        last = self._last_request_at.get(host)
        if last is not None and delay > 0:
            wait = delay - (self._monotonic() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request_at[host] = self._monotonic()

    def _record_status(self, status: int | None) -> None:
        key = str(status) if status is not None else "network_error"
        self.stats.status_counts[key] = self.stats.status_counts.get(key, 0) + 1

    # ---------------------------------------------------------------- request
    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | list[tuple[str, Any]] | None = None,
        json_body: Any = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        delay_ms: int | None = None,
        max_retries: int | None = None,
    ) -> httpx.Response:
        host = urlsplit(url).netloc
        delay_s = None if delay_ms is None else max(0.0, delay_ms / 1000.0)
        retries_left = self.max_retries if max_retries is None else max(0, int(max_retries))

        attempt = 0
        while True:
            attempt += 1
            self._pace(host, delay_s)
            self.stats.requests += 1
            retry_after: float | None = None
            try:
                resp = self._client.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    data=data,
                    headers=headers,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                self._record_status(None)
                if retries_left > 0:
                    retries_left -= 1
                    self.stats.retries += 1
                    self._sleep(self._backoff(attempt))
                    continue
                raise HttpError(
                    f"{method} {url} failed after {attempt} attempt(s): {type(exc).__name__}: {exc}",
                    url=url,
                ) from exc

            self._record_status(resp.status_code)
            self.stats.bytes_received += len(resp.content or b"")

            if resp.status_code in RETRYABLE_STATUS:
                if resp.status_code == 429:
                    retry_after = self._parse_retry_after(resp.headers.get("retry-after"))
                if retries_left > 0:
                    retries_left -= 1
                    self.stats.retries += 1
                    wait = self._backoff(attempt)
                    if retry_after is not None:
                        wait = max(wait, min(retry_after, 60.0))
                    self._sleep(wait)
                    continue
                raise HttpError(
                    f"{method} {url} returned HTTP {resp.status_code} after {attempt} attempt(s)",
                    url=url,
                    status=resp.status_code,
                    body=(resp.text or "")[:2000],
                )

            if resp.status_code >= 300:
                # We never follow redirects: a 3xx here is an unexpected gate/block page.
                location = resp.headers.get("location")
                raise HttpError(
                    f"{method} {url} returned HTTP {resp.status_code}"
                    + (f" → {location}" if location else ""),
                    url=url,
                    status=resp.status_code,
                    body=(resp.text or "")[:2000],
                )

            return resp

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _parse_retry_after(value: str | None) -> float | None:
        if not value:
            return None
        try:
            return float(value.strip())
        except ValueError:
            return None

    @staticmethod
    def _backoff(attempt: int) -> float:
        # 1.5s, 3s, 6s, 12s ... plus up to 0.75s jitter
        base = 1.5 * (2 ** (attempt - 1))
        return min(base + random.uniform(0, 0.75), 30.0)
