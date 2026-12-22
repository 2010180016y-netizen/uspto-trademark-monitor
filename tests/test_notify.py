import json

import httpx
import pytest

from src.notify import (
    WebhookUrlError,
    build_payload,
    is_slack_webhook,
    post_webhook,
    upcoming_deadlines,
    validate_webhook_url,
)

SLACK_URL = "https://hooks.slack.com/services"
GENERIC_URL = "https://alerts.example.com/trademark-webhook"


@pytest.mark.parametrize(
    "url",
    [
        SLACK_URL,
        GENERIC_URL,
        "https://example.com:8443/hook?token=abc",
        "https://8.8.8.8/hook",
    ],
)
def test_validate_webhook_url_accepts_public_https(url):
    assert validate_webhook_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://example.com/hook",
        "ftp://example.com/hook",
        "file:///etc/passwd",
        "https://localhost/hook",
        "https://localhost:8443/hook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://172.16.1.2/hook",
        "https://192.168.1.2/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/hook",
        "https://0.0.0.0/hook",
        "https://2130706433/hook",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://printer.local/hook",
        "https://intranet.internal/hook",
        "https://user:pass@example.com/hook",
    ],
)
def test_validate_webhook_url_rejects_ssrf_and_non_https(url):
    with pytest.raises(WebhookUrlError):
        validate_webhook_url(url)


def test_is_slack_webhook():
    assert is_slack_webhook(SLACK_URL) is True
    assert is_slack_webhook(GENERIC_URL) is False
    assert is_slack_webhook("https://hooks.slack.com.evil.example/services/x") is False


def _summary():
    return {
        "actor": "trademark-intelligence",
        "actorVersion": "3.0.0",
        "startedAt": "2026-12-22T09:00:00Z",
        "finishedAt": "2026-12-22T09:00:05Z",
        "durationSeconds": 5.0,
        "offices": ["USPTO"],
        "counts": {"recordsEmitted": 3, "recordsMatched": 3, "new": 2, "changed": 1, "unchanged": 0},
        "clearance": {"verdicts": {}},
        "planLimits": {"freeTierCapApplied": False},
        "errors": [],
        "warnings": [],
    }


def _deadline_record():
    return {
        "recordType": "trademark",
        "recordId": "USPTO:99505727",
        "office": "USPTO",
        "trademarkName": "NIKE MIND",
        "statusGroup": "REGISTERED",
        "ownerNames": ["Nike, Inc."],
        "renewalDate": "2027-01-15",
        "maintenanceDeadlineWithoutFee": "2027-07-15",
        "maintenanceDeadlineWithFee": "2028-01-15",
        "expiryDate": None,
        "riskFlags": ["RENEWAL_DUE_SOON", "REGISTERED_ACTIVE"],
        "riskLevel": "MEDIUM",
        "sourceUrl": "https://tsdr.uspto.gov/#caseNumber=99505727",
    }


def test_upcoming_deadlines_filters_sorts_and_skips_clearance_rows():
    records = [
        dict(_deadline_record(), recordId="USPTO:2", renewalDate="2028-05-01", riskFlags=["RENEWAL_DUE_SOON"]),
        dict(_deadline_record(), recordId="clearance:NIKE", recordType="clearance-summary", riskFlags=["X"]),
        _deadline_record(),
        {"recordType": "trademark", "recordId": "USPTO:3", "riskFlags": ["REGISTERED_ACTIVE"], "renewalDate": "2027-01-01"},
    ]
    out = upcoming_deadlines(records, limit=10)
    assert [r["recordId"] for r in out] == ["USPTO:99505727", "USPTO:2"]
    assert out[0]["riskFlags"] == ["RENEWAL_DUE_SOON", "REGISTERED_ACTIVE"]
    assert len(upcoming_deadlines(records, limit=1)) == 1


def test_build_payload_generic_has_required_keys():
    payload = build_payload(
        GENERIC_URL,
        event="trademark-watch",
        summary=_summary(),
        new_count=2,
        changed_count=1,
        deadlines=[{"recordId": "USPTO:99505727"}],
    )
    assert payload["event"] == "trademark-watch"
    assert payload["changesCount"] == 3
    assert payload["newCount"] == 2
    assert payload["changedCount"] == 1
    assert payload["upcomingDeadlines"] == [{"recordId": "USPTO:99505727"}]
    assert payload["runSummary"]["recordsEmitted"] == 3
    assert payload["runSummary"]["actorVersion"] == "3.0.0"
    # include_deadlines=False drops the list
    no_deadlines = build_payload(
        GENERIC_URL, event="trademark-watch", summary=_summary(), new_count=1, changed_count=0,
        deadlines=[{"recordId": "x"}], include_deadlines=False,
    )
    assert no_deadlines["upcomingDeadlines"] == []


def test_build_payload_slack_uses_text_message():
    payload = build_payload(
        SLACK_URL,
        event="trademark-watch",
        summary=_summary(),
        new_count=2,
        changed_count=1,
        deadlines=[{
            "recordId": "USPTO:99505727",
            "office": "USPTO",
            "trademarkName": "NIKE MIND",
            "renewalDate": "2027-01-15",
            "maintenanceDeadlineWithFee": "2028-01-15",
            "expiryDate": None,
            "riskFlags": ["RENEWAL_DUE_SOON"],
        }],
    )
    assert set(payload) == {"text"}
    text = payload["text"]
    assert "trademark-watch" in text and "2 new" in text and "1 changed" in text
    assert "NIKE MIND" in text and "USPTO:99505727" in text and "renewal 2027-01-15" in text
    assert "not legal advice" in text.lower()


def test_post_webhook_success_with_mock_transport():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["method"] = request.method
        return httpx.Response(200, json={"ok": True})

    result = post_webhook(GENERIC_URL, {"event": "trademark-run"}, transport=httpx.MockTransport(handler))
    assert result == {"ok": True, "statusCode": 200, "error": None}
    assert seen["method"] == "POST"
    assert seen["url"] == GENERIC_URL
    assert seen["body"] == {"event": "trademark-run"}


def test_post_webhook_non_2xx_and_network_error_do_not_raise():
    def handler_500(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    res = post_webhook(GENERIC_URL, {"event": "x"}, transport=httpx.MockTransport(handler_500))
    assert res["ok"] is False and res["statusCode"] == 500 and "500" in res["error"]

    def handler_raise(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    res2 = post_webhook(GENERIC_URL, {"event": "x"}, transport=httpx.MockTransport(handler_raise))
    assert res2["ok"] is False and res2["statusCode"] is None and "ConnectTimeout" in res2["error"]


def test_post_webhook_rejects_unsafe_url_without_network_call():
    def handler(request: httpx.Request) -> httpx.Response:  # would fail the test if called
        raise AssertionError("network must not be touched for an unsafe URL")

    res = post_webhook("http://127.0.0.1/hook", {"event": "x"}, transport=httpx.MockTransport(handler))
    assert res["ok"] is False and "https" in res["error"]
