"""EUIPO official Trademark Search API client (OAuth2 client-credentials).

This is the *supported* way to read EU trade mark data programmatically.
It is free of charge, but the caller must:
  1. create an EUIPO account and sign in at https://dev.euipo.europa.eu
  2. register an App there -> Client ID + Client Secret
  3. subscribe the App to the "Trademark search" product (approval: ~1 day
     sandbox, up to a week+ production)
  4. put the Client ID / Secret into the Actor input (euipoClientId / euipoClientSecret)

Docs: https://dev.euipo.europa.eu/product/trademark-search_110
      https://dev.euipo.europa.eu/security
"""

from __future__ import annotations

import time
from typing import Any

from . import config
from .http_client import HttpError, PoliteHttpClient


class EuipoAuthError(RuntimeError):
    """Invalid client credentials, missing subscription, or token endpoint failure."""


class EuipoClient:
    def __init__(
        self,
        http: PoliteHttpClient,
        client_id: str,
        client_secret: str,
        *,
        environment: str = "production",
        delay_ms: int | None = None,
    ) -> None:
        self.http = http
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.environment = (environment or "production").lower()
        if self.environment == "sandbox":
            self.token_url = config.EUIPO_SANDBOX_TOKEN_URL
            self.api_base = config.EUIPO_SANDBOX_API_BASE
        else:
            self.token_url = config.EUIPO_PROD_TOKEN_URL
            self.api_base = config.EUIPO_PROD_API_BASE
        self.delay_ms = delay_ms
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0
        self._monotonic = time.monotonic

    # ------------------------------------------------------------------ auth
    def _obtain_token(self) -> str:
        try:
            resp = self.http.request(
                "POST",
                self.token_url,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "grant_type": "client_credentials",
                    "scope": config.EUIPO_SCOPE,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
                delay_ms=self.delay_ms,
                max_retries=2,
            )
        except HttpError as exc:
            raise EuipoAuthError(
                f"EUIPO token request failed (HTTP {exc.status}). Check euipoClientId/euipoClientSecret."
            ) from exc
        try:
            data = resp.json()
        except ValueError as exc:
            raise EuipoAuthError("EUIPO token endpoint returned non-JSON content") from exc
        token = data.get("access_token")
        if not token:
            raise EuipoAuthError(f"EUIPO token endpoint returned no access_token: {str(data)[:300]}")
        expires_in = data.get("expires_in") or 3600
        try:
            expires_in = float(expires_in)
        except (TypeError, ValueError):
            expires_in = 3600.0
        self._access_token = str(token)
        self._token_expires_at = self._monotonic() + max(60.0, expires_in - 60.0)
        return self._access_token

    def token(self) -> str:
        if self._access_token and self._monotonic() < self._token_expires_at:
            return self._access_token
        return self._obtain_token()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token()}",
            "X-IBM-Client-Id": self.client_id,
            "Accept": "application/json",
        }

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.api_base}{path}"
        try:
            resp = self.http.request("GET", url, params=params, headers=self._headers(), delay_ms=self.delay_ms)
        except HttpError as exc:
            if exc.status in (401, 403):
                raise EuipoAuthError(
                    f"EUIPO API refused the call (HTTP {exc.status}). The app may be missing an approved "
                    "subscription to the Trademark Search product, or the credentials are not valid."
                ) from exc
            raise
        try:
            return resp.json()
        except ValueError as exc:
            raise EuipoAuthError("EUIPO API returned non-JSON content") from exc

    # ---------------------------------------------------------------- calls
    def search(
        self,
        rsql: str,
        *,
        page: int = 0,
        size: int = config.EUIPO_MAX_PAGE_SIZE,
        sort: str | None = None,
        fields: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "query": rsql,
            "page": max(0, int(page)),
            "size": max(1, min(int(size), config.EUIPO_MAX_PAGE_SIZE)),
        }
        if sort:
            params["sort"] = sort
        if fields:
            params["fields"] = fields
        return self._get("/trademarks", params)

    def get_trademark(self, application_number: str, *, language: str | None = None) -> dict[str, Any]:
        params = {"language": language} if language else None
        return self._get(f"/trademarks/{application_number}", params)
