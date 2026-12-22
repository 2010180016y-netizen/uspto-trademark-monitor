import httpx
import pytest

from src.http_client import HttpError, PoliteHttpClient


def _client_with_transport(handler, sleeps, *, max_retries=3, delay_ms=0):
    c = PoliteHttpClient(
        "test-agent",
        request_delay_ms=delay_ms,
        max_retries=max_retries,
        sleep_fn=sleeps.append,
        monotonic_fn=lambda: 0.0,
    )
    c._client = httpx.Client(transport=httpx.MockTransport(handler))
    return c


def test_retry_on_503_then_success():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json={"ok": True})

    sleeps = []
    c = _client_with_transport(handler, sleeps)
    resp = c.request("GET", "https://example.test/x")
    assert resp.status_code == 200
    assert calls["n"] == 3
    assert c.stats.requests == 3 and c.stats.retries == 2
    assert len(sleeps) == 2
    assert sleeps[0] < sleeps[1]  # exponential backoff


def test_retry_after_header_is_honoured_on_429():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"}, text="slow down")
        return httpx.Response(200, text="ok")

    sleeps = []
    c = _client_with_transport(handler, sleeps)
    assert c.request("GET", "https://example.test/x").status_code == 200
    assert sleeps and sleeps[0] >= 7.0


def test_4xx_not_retried_and_raises_http_error():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(404, text="missing")

    sleeps = []
    c = _client_with_transport(handler, sleeps)
    with pytest.raises(HttpError) as info:
        c.request("GET", "https://example.test/x")
    assert info.value.status == 404
    assert calls["n"] == 1 and sleeps == []


def test_network_error_retried_then_raised():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise httpx.ConnectTimeout("timeout", request=request)

    sleeps = []
    c = _client_with_transport(handler, sleeps, max_retries=2)
    with pytest.raises(HttpError) as info:
        c.request("GET", "https://example.test/x")
    assert info.value.status is None
    assert calls["n"] == 3  # 1 initial + 2 retries
    assert c.stats.retries == 2


def test_redirect_is_not_followed_and_raises():
    c = _client_with_transport(lambda r: httpx.Response(302, headers={"Location": "https://example.test/error"}), [])
    with pytest.raises(HttpError) as info:
        c.request("GET", "https://example.test/x")
    assert info.value.status == 302
    assert "error" in str(info.value)


def test_pacing_sleeps_between_calls_to_same_host():
    sleeps = []
    c = PoliteHttpClient("t", request_delay_ms=350, sleep_fn=sleeps.append, monotonic_fn=lambda: 100.0)
    c._client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="ok")))
    c.request("GET", "https://example.test/a")
    c.request("GET", "https://example.test/b")
    assert sleeps and abs(sleeps[0] - 0.35) < 0.01
