"""Built-in Slack / webhook notifications (v3) — no external dependencies.

One HTTPS POST per run (after the dataset rows are emitted):

* Slack incoming webhook (host ``hooks.slack.com``) → ``{"text": ...}`` payload.
* Any other public HTTPS endpoint → structured JSON payload with ``event``,
  ``runSummary``, ``changesCount``, ``newCount``, ``changedCount`` and
  ``upcomingDeadlines`` (top N).

Safety guards
-------------
* Only ``https`` URLs to public hosts are accepted. ``http``, ``file``, ``ftp``,
  localhost, ``*.local`` / ``*.internal`` and private / loopback / link-local /
  reserved IP literals are rejected (SSRF guard). Redirects are not followed.
* 10 second timeout, no retries; a failed notification is recorded in
  ``RUN_SUMMARY.notification`` and never fails the Actor run.
"""

from __future__ import annotations

import ipaddress
from typing import Any, Iterable
from urllib.parse import urlsplit

import httpx

from . import config


class WebhookUrlError(ValueError):
    """Invalid or unsafe webhook URL (rejected before any network call)."""


_BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".home.arpa",
    ".lan",
    ".intranet",
)
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "metadata", "metadata.google.internal"}


def validate_webhook_url(url: Any) -> str:
    """Return the cleaned URL or raise :class:`WebhookUrlError` (SSRF guard)."""
    text = str(url or "").strip()
    if not text:
        raise WebhookUrlError("notifyWebhookUrl is empty")
    if len(text) > 2048:
        raise WebhookUrlError("notifyWebhookUrl is too long")
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise WebhookUrlError(f"notifyWebhookUrl is not a valid URL: {exc}") from exc
    scheme = parts.scheme.lower()
    if scheme != "https":
        raise WebhookUrlError(f"notifyWebhookUrl must use https (got scheme {scheme or 'none'!r})")
    if parts.username or parts.password:
        raise WebhookUrlError("notifyWebhookUrl must not contain embedded credentials")
    host = (parts.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise WebhookUrlError("notifyWebhookUrl has no host")
    if host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise WebhookUrlError(f"notifyWebhookUrl host {host!r} is a local/internal name (not allowed)")
    # IP literal (IPv4 / IPv6) — only globally routable addresses are allowed.
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not ip.is_global or ip.is_multicast or ip.is_unspecified:
            raise WebhookUrlError(f"notifyWebhookUrl IP {host!r} is not a public address (not allowed)")
        return text
    # Numeric-only host such as 2130706433 or 0177.0.0.1 (integer IPv4 tricks).
    host_no_dots = host.replace(".", "")
    if host_no_dots.isdigit():
        raise WebhookUrlError(f"notifyWebhookUrl host {host!r} looks like a numeric IP address (not allowed)")
    if ":" in host:  # IPv6 literal that ipaddress could not parse
        raise WebhookUrlError(f"notifyWebhookUrl host {host!r} is not a valid address")
    return text


def is_slack_webhook(url: str) -> bool:
    """True for a Slack incoming webhook URL (hooks.slack.com)."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return host in config.NOTIFY_SLACK_HOSTS


def upcoming_deadlines(records: Iterable[dict[str, Any]], *, limit: int = config.NOTIFY_MAX_DEADLINES) -> list[dict[str, Any]]:
    """Deadline-bearing trademark records from the emitted rows, nearest date first."""
    out: list[dict[str, Any]] = []
    for record in records:
        if record.get("recordType") == "clearance-summary":
            continue
        flags = set(record.get("riskFlags") or [])
        if not (flags & config.NOTIFY_DEADLINE_FLAGS):
            continue
        out.append(
            {
                "recordId": record.get("recordId"),
                "office": record.get("office"),
                "trademarkName": record.get("trademarkName"),
                "statusGroup": record.get("statusGroup"),
                "ownerNames": record.get("ownerNames") or [],
                "renewalDate": record.get("renewalDate"),
                "maintenanceDeadlineWithoutFee": record.get("maintenanceDeadlineWithoutFee"),
                "maintenanceDeadlineWithFee": record.get("maintenanceDeadlineWithFee"),
                "expiryDate": record.get("expiryDate"),
                "riskFlags": record.get("riskFlags") or [],
                "riskLevel": record.get("riskLevel"),
                "sourceUrl": record.get("sourceUrl"),
            }
        )
    out.sort(
        key=lambda r: (
            str(r.get("renewalDate") or r.get("maintenanceDeadlineWithoutFee") or r.get("expiryDate") or "9999-99-99"),
            str(r.get("recordId") or ""),
        )
    )
    return out[: max(0, int(limit))]


def _trim_run_summary(summary: dict[str, Any], *, new_count: int, changed_count: int) -> dict[str, Any]:
    counts = summary.get("counts") or {}
    clearance = summary.get("clearance") or {}
    plan = summary.get("planLimits") or {}
    return {
        "actor": summary.get("actor"),
        "actorVersion": summary.get("actorVersion"),
        "startedAt": summary.get("startedAt"),
        "finishedAt": summary.get("finishedAt"),
        "durationSeconds": summary.get("durationSeconds"),
        "offices": summary.get("offices") or [],
        "recordsEmitted": counts.get("recordsEmitted", 0),
        "recordsMatched": counts.get("recordsMatched", 0),
        "newCount": new_count,
        "changedCount": changed_count,
        "unchangedCount": counts.get("unchanged", 0),
        "clearanceVerdicts": clearance.get("verdicts") or {},
        "freeTierCapApplied": bool(plan.get("freeTierCapApplied")),
        "errorCount": len(summary.get("errors") or []),
        "warningCount": len(summary.get("warnings") or []),
    }


def _slack_text(
    *,
    event: str,
    new_count: int,
    changed_count: int,
    records_emitted: int,
    deadlines: list[dict[str, Any]],
) -> str:
    lines = [
        f":shield: *Trademark Intelligence — {event}*",
        f"{records_emitted} row(s) emitted · {new_count} new · {changed_count} changed",
    ]
    for d in deadlines:
        name = d.get("trademarkName") or d.get("recordId")
        date_bits = []
        if d.get("renewalDate"):
            date_bits.append(f"renewal {d['renewalDate']}")
        if d.get("maintenanceDeadlineWithFee"):
            date_bits.append(f"deadline {d['maintenanceDeadlineWithFee']}")
        if d.get("expiryDate"):
            date_bits.append(f"expiry {d['expiryDate']}")
        flags = ", ".join(d.get("riskFlags") or [])
        detail = " · ".join(x for x in [", ".join(date_bits), flags] if x)
        lines.append(f"• {name} ({d.get('office')}:{d.get('recordId')}) — {detail}")
    lines.append("_Public register data — not legal advice._")
    return "\n".join(lines)


def build_payload(
    url: str,
    *,
    event: str,
    summary: dict[str, Any],
    new_count: int,
    changed_count: int,
    deadlines: list[dict[str, Any]],
    include_deadlines: bool = True,
) -> dict[str, Any]:
    """Build the Slack or generic JSON payload for one run."""
    records_emitted = int((summary.get("counts") or {}).get("recordsEmitted", 0))
    shown_deadlines = deadlines if include_deadlines else []
    if is_slack_webhook(url):
        return {
            "text": _slack_text(
                event=event,
                new_count=new_count,
                changed_count=changed_count,
                records_emitted=records_emitted,
                deadlines=shown_deadlines,
            )
        }
    return {
        "event": event,
        "generatedAt": summary.get("finishedAt") or summary.get("startedAt"),
        "runSummary": _trim_run_summary(summary, new_count=new_count, changed_count=changed_count),
        "changesCount": new_count + changed_count,
        "newCount": new_count,
        "changedCount": changed_count,
        "upcomingDeadlines": shown_deadlines,
    }


def post_webhook(
    url: str,
    payload: dict[str, Any],
    *,
    timeout_s: float | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """POST the payload once (no redirects). Never raises — returns a result dict."""
    result: dict[str, Any] = {"ok": False, "statusCode": None, "error": None}
    try:
        safe_url = validate_webhook_url(url)
    except WebhookUrlError as exc:
        result["error"] = str(exc)
        return result
    timeout = httpx.Timeout(config.NOTIFY_TIMEOUT_S if timeout_s is None else timeout_s)
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            headers={"User-Agent": config.USER_AGENT, "Accept": "application/json, */*"},
        ) as client:
            resp = client.post(safe_url, json=payload)
        result["statusCode"] = resp.status_code
        if 200 <= resp.status_code < 300:
            result["ok"] = True
        else:
            result["error"] = f"webhook answered HTTP {resp.status_code}"
    except Exception as exc:  # network error, timeout, etc. — never fail the run
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result
