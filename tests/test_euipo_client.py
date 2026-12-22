import httpx
import pytest

from src.euipo import EuipoAuthError, EuipoClient
from src.http_client import PoliteHttpClient


def _make_client(handler):
    http = PoliteHttpClient("test-agent", request_delay_ms=0, max_retries=0, sleep_fn=lambda s: None)
    http._client = httpx.Client(transport=httpx.MockTransport(handler))
    client = EuipoClient(http, "cid-123", "secret-456", environment="production", delay_ms=0)
    return client


def test_token_then_search_with_required_headers():
    seen = {}

    def handler(request: httpx.Request):
        if request.url.host == "euipo.europa.eu":
            body = request.content.decode()
            seen["token_body"] = body
            return httpx.Response(200, json={"access_token": "tok-abc", "expires_in": 7200, "token_type": "bearer"})
        seen["path"] = request.url.path
        seen["query"] = dict(request.url.params)
        seen["auth"] = request.headers.get("authorization")
        seen["client_id"] = request.headers.get("x-ibm-client-id")
        return httpx.Response(200, json={"trademarks": [], "totalElements": 0, "totalPages": 0, "page": 0, "size": 10})

    client = _make_client(handler)
    result = client.search("wordMarkSpecification.verbalElement==*OPENAI*", page=0, size=10, sort="applicationDate:desc")
    assert result["totalElements"] == 0
    assert "grant_type=client_credentials" in seen["token_body"]
    assert "scope=uid" in seen["token_body"]
    assert "client_id=cid-123" in seen["token_body"]
    assert seen["path"] == "/trademark-search/trademarks"
    assert seen["query"]["query"] == "wordMarkSpecification.verbalElement==*OPENAI*"
    assert seen["query"]["sort"] == "applicationDate:desc"
    assert seen["auth"] == "Bearer tok-abc"
    assert seen["client_id"] == "cid-123"

    # second call re-uses the cached token
    client.search("wordMarkSpecification.verbalElement==*NIKE*")
    assert client._access_token == "tok-abc"


def test_detail_call_path():
    seen = {}

    def handler(request: httpx.Request):
        if request.url.host == "euipo.europa.eu":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        seen["path"] = request.url.path
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json={"applicationNumber": "018692868", "status": "REGISTERED"})

    client = _make_client(handler)
    d = client.get_trademark("018692868", language="en")
    assert d["applicationNumber"] == "018692868"
    assert seen["path"] == "/trademark-search/trademarks/018692868"
    assert seen["params"] == {"language": "en"}


def test_403_raises_auth_error_with_subscription_hint():
    def handler(request: httpx.Request):
        if request.url.host == "euipo.europa.eu":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        return httpx.Response(403, json={"message": "Forbidden"})

    client = _make_client(handler)
    with pytest.raises(EuipoAuthError) as info:
        client.search("wordMarkSpecification.verbalElement==*X*")
    assert "subscription" in str(info.value).lower()


def test_bad_credentials_raise_auth_error():
    def handler(request: httpx.Request):
        return httpx.Response(401, json={"error": "invalid_client"})

    client = _make_client(handler)
    with pytest.raises(EuipoAuthError):
        client.search("wordMarkSpecification.verbalElement==*X*")


def test_sandbox_urls():
    http = PoliteHttpClient("t", request_delay_ms=0, max_retries=0, sleep_fn=lambda s: None)
    c = EuipoClient(http, "a", "b", environment="sandbox")
    assert c.api_base == "https://api-sandbox.euipo.europa.eu/trademark-search"
    assert c.token_url == "https://auth-sandbox.euipo.europa.eu/oidc/accessToken"
