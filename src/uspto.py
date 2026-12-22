"""USPTO Trademark Search (tmsearch) + TSDR detail client (keyless public endpoints)."""

from __future__ import annotations

import json
import os
from typing import Any

from . import config
from .http_client import HttpError, PoliteHttpClient


class UsptoBlockedError(RuntimeError):
    """Raised when USPTO answers with a bot challenge / access denial (e.g. HTTP 403)."""


class UsptoClient:
    def __init__(self, http: PoliteHttpClient, *, delay_ms: int | None = None) -> None:
        self.http = http
        self.delay_ms = delay_ms
        self.search_url: str | None = None
        self.detail_url: str | None = None

    # ------------------------------------------------------------ discovery
    def discover(self) -> dict[str, str]:
        """Read tmsearch.uspto.gov/configuration.json to find the current service paths."""
        search_url = config.USPTO_FALLBACK_SEARCH_URL
        detail_url = config.USPTO_FALLBACK_DETAIL_URL
        try:
            resp = self.http.request(
                "GET",
                config.USPTO_CONFIG_URL,
                headers={"Accept": "application/json"},
                delay_ms=self.delay_ms,
            )
            data = json.loads(resp.text)
            base = str(data.get("serviceUrlSearchElastic") or "").rstrip("/")
            if base:
                search_url = f"{base}/tmsearch"
            details = str(data.get("detailsUrl") or "")
            if details and "%s" in details:
                detail_url = details
        except (HttpError, ValueError):
            # Fall back to the last known versioned paths.
            pass
        self.search_url = search_url
        self.detail_url = detail_url
        return {"searchUrl": search_url, "detailUrl": detail_url}

    # --------------------------------------------------------------- search
    def search(self, body: dict[str, Any]) -> dict[str, Any]:
        if not self.search_url:
            self.discover()
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        waf_token = os.environ.get(config.USPTO_WAF_TOKEN_ENV)
        if waf_token:
            # Escape hatch only: a token the operator obtained from a normal browser session.
            headers["aws-waf-token"] = waf_token
        try:
            resp = self.http.request(
                "POST",
                self.search_url or config.USPTO_FALLBACK_SEARCH_URL,
                json_body=body,
                headers=headers,
                delay_ms=self.delay_ms,
            )
        except HttpError as exc:
            if exc.status in (401, 403):
                raise UsptoBlockedError(
                    f"USPTO search blocked the request (HTTP {exc.status}). "
                    "USPTO may be presenting a bot challenge; retry later or use a proxy."
                ) from exc
            raise
        return json.loads(resp.text)

    # --------------------------------------------------------------- detail
    def get_detail(self, serial_number: str) -> dict[str, Any] | None:
        """Fetch the TSDR status record for one serial number.

        Returns None when USPTO has no record (empty metadata envelope).
        """
        if not self.detail_url:
            self.discover()
        template = self.detail_url or config.USPTO_FALLBACK_DETAIL_URL
        url = template.replace("%s", str(serial_number))
        try:
            resp = self.http.request(
                "GET",
                url,
                headers={"Accept": "application/json"},
                delay_ms=self.delay_ms,
            )
        except HttpError as exc:
            if exc.status in (401, 403):
                raise UsptoBlockedError(
                    f"USPTO TSDR detail blocked the request (HTTP {exc.status})."
                ) from exc
            raise
        try:
            data = json.loads(resp.text)
        except ValueError:
            return None
        metadata = data.get("metadata") or {}
        if not metadata.get("serialNumber"):
            return None
        return data
