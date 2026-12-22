import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.pipeline import InputError, TrademarkPipeline, resolve_input

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _load(name):
    return json.loads((FIX / name).read_text())


def _hits(search_file):
    return _load(search_file)["hits"]["hits"]


def _search_response(search_file, *, total=None):
    data = _load(search_file)
    hits = data["hits"]["hits"]
    return {"hits": {"totalValue": total if total is not None else len(hits), "hits": hits}}


class FakeUspto:
    def __init__(self, search_responses, details=None, detail_error_on=None):
        self.search_responses = list(search_responses)
        self.details = details or {}
        self.detail_error_on = detail_error_on or {}
        self.search_calls = []
        self.detail_calls = []
        self.discover_called = 0

    def discover(self):
        self.discover_called += 1
        return {"searchUrl": "https://fake/tmsearch", "detailUrl": "https://fake/tsdr?serialNumber=%s"}

    def search(self, body):
        self.search_calls.append(body)
        return self.search_responses.pop(0)

    def get_detail(self, serial):
        self.detail_calls.append(serial)
        if serial in self.detail_error_on:
            raise self.detail_error_on[serial]
        return self.details.get(serial)


class FakeEuipo:
    def __init__(self, search_pages, details=None):
        self.search_pages = list(search_pages)
        self.details = details or {}
        self.search_calls = []
        self.detail_calls = []

    def search(self, rsql, *, page=0, size=10, sort=None, fields=None):
        self.search_calls.append({"rsql": rsql, "page": page, "size": size, "sort": sort})
        return self.search_pages.pop(0)

    def get_trademark(self, application_number, *, language=None):
        self.detail_calls.append(application_number)
        return self.details.get(application_number)


def _run(inp, *, uspto_factory=None, euipo_factory=None, state=None, kv_sets=None, now=NOW):
    pushed = []
    state = state if state is not None else {}
    kv_sets = kv_sets if kv_sets is not None else {}

    async def push(record):
        pushed.append(record)

    async def kv_get(key):
        return state.get(key)

    async def kv_set(key, value):
        state[key] = value
        kv_sets[key] = value

    pipeline = TrademarkPipeline(
        inp,
        push_record=push,
        kv_get=kv_get,
        kv_set=kv_set,
        uspto_client_factory=uspto_factory,
        euipo_client_factory=euipo_factory,
        now=now,
    )
    summary = asyncio.run(pipeline.run())
    return pushed, summary, state


def test_resolve_input_defaults_and_validation():
    inp = resolve_input({"searchTerms": ["NIKE"]})
    assert inp["offices"] == ["USPTO"]
    assert inp["searchBy"] == "wordmark"
    assert inp["maxResultsPerQuery"] == 20  # v2 default lowered from 50
    assert inp["includeDetails"] is True
    assert inp["sortBy"] == "relevance"
    inp2 = resolve_input({"searchTerms": ["NIKE"], "watchMode": True})
    assert inp2["sortBy"] == "newest"

    with pytest.raises(InputError):
        resolve_input({})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "statusFilter": "weird"})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "filedFrom": "not-a-date"})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "offices": []})


def test_uspto_two_terms_dedupe_and_detail_cache():
    nike = _hits("uspto_search_nike.json")
    openai = _hits("uspto_search_openai.json")
    fake = FakeUspto(
        search_responses=[
            {"hits": {"totalValue": 170, "hits": nike[:2]}},
            {"hits": {"totalValue": 11, "hits": openai[:2] + nike[:1]}},  # 99505727 repeats
        ],
        details={
            "99505727": _load("uspto_detail_99505727.json"),
            "87178985": _load("uspto_detail_87178985.json"),
        },
    )
    inp = resolve_input({"searchTerms": ["NIKE", "OPENAI"], "maxResultsPerQuery": 2, "requestDelayMs": 0})
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)

    assert len(pushed) == 4
    assert pushed[0]["serialNumber"] == "99505727"
    assert len({r["recordId"] for r in pushed}) == 4
    assert fake.discover_called == 1
    # detail fetched once per unique serial
    assert sorted(fake.detail_calls) == sorted(set(fake.detail_calls))
    assert len(fake.detail_calls) == 4
    assert summary["uspto"]["searchRequests"] == 2
    assert summary["uspto"]["detailRequests"] == 4
    assert summary["counts"]["recordsEmitted"] == 4
    assert summary["counts"]["recordsMatched"] == 4
    # term meta is carried into records
    assert pushed[0]["searchTerm"] == "NIKE"
    assert pushed[1]["searchTerm"] == "NIKE"
    assert pushed[2]["searchTerm"] == "OPENAI"
    assert pushed[3]["searchTerm"] == "OPENAI"


def test_uspto_without_details():
    openai = _hits("uspto_search_openai.json")
    fake = FakeUspto(search_responses=[{"hits": {"totalValue": 11, "hits": openai[:3]}}])
    inp = resolve_input({"searchTerms": ["OPENAI"], "maxResultsPerQuery": 3, "includeDetails": False, "requestDelayMs": 0})
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 3
    assert fake.detail_calls == []
    assert all(r["detailEnriched"] is False for r in pushed)
    assert all(r["statusGroup"] for r in pushed)


def test_pagination_stops_at_max_results():
    template = _hits("uspto_search_openai.json")[0]

    def synthetic_hits(start, count):
        out = []
        for i in range(start, start + count):
            hit = json.loads(json.dumps(template))
            hit["source"]["id"] = f"{90000000 + i:08d}"
            hit["source"]["wordmark"] = f"OPENAI TEST {i}"
            out.append(hit)
        return out

    page1 = {"hits": {"totalValue": 150, "hits": synthetic_hits(0, 100)}}
    page2 = {"hits": {"totalValue": 150, "hits": synthetic_hits(100, 50)}}
    fake = FakeUspto(search_responses=[page1, page2])
    inp = resolve_input({"searchTerms": ["OPENAI"], "maxResultsPerQuery": 150, "includeDetails": False,
                         "requestDelayMs": 0})
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 150
    assert len(fake.search_calls) == 2
    assert fake.search_calls[0]["from"] == 0 and fake.search_calls[0]["size"] == 100
    assert fake.search_calls[1]["from"] == 100 and fake.search_calls[1]["size"] == 100


def test_watch_mode_new_then_unchanged_only_changes():
    openai = _hits("uspto_search_openai.json")
    inp = resolve_input({"searchTerms": ["OPENAI"], "maxResultsPerQuery": 2, "includeDetails": False,
                         "watchMode": True, "requestDelayMs": 0})
    state = {}
    fake1 = FakeUspto(search_responses=[{"hits": {"totalValue": 11, "hits": openai[:2]}}])
    pushed1, summary1, state = _run(inp, uspto_factory=lambda: fake1, state=state)
    assert [r["changeType"] for r in pushed1] == ["NEW", "NEW"]
    assert "trademark-watch-state" in state
    assert state["trademark-watch-state"]["records"]

    fake2 = FakeUspto(search_responses=[{"hits": {"totalValue": 11, "hits": openai[:2]}}])
    inp_changes = dict(inp, onlyChanges=True)
    pushed2, summary2, state = _run(inp_changes, uspto_factory=lambda: fake2, state=state)
    assert pushed2 == []
    assert summary2["counts"]["unchanged"] == 2
    assert summary2["counts"]["new"] == 0

    # mutate one record's status in the search response -> CHANGED
    changed_hits = json.loads(json.dumps(openai[:2]))
    changed_hits[1]["source"]["alive"] = False
    changed_hits[1]["source"]["registered"] = False
    changed_hits[1]["source"]["statusDescription"] = "ABANDONED-FAILURE TO RESPOND OR LATE RESPONSE"
    fake3 = FakeUspto(search_responses=[{"hits": {"totalValue": 11, "hits": changed_hits}}])
    pushed3, summary3, _ = _run(inp_changes, uspto_factory=lambda: fake3, state=state)
    assert len(pushed3) == 1
    assert pushed3[0]["changeType"] == "CHANGED"
    assert "ABANDONED" in pushed3[0]["riskFlags"]
    assert pushed3[0]["previousStatusGroup"] in ("PENDING", "PUBLISHED_FOR_OPPOSITION", "OPPOSED")


def test_euipo_skipped_without_credentials():
    openai = _hits("uspto_search_openai.json")
    fake = FakeUspto(search_responses=[{"hits": {"totalValue": 11, "hits": openai[:1]}}])
    inp = resolve_input({"searchTerms": ["OPENAI"], "offices": ["USPTO", "EUIPO"],
                         "maxResultsPerQuery": 1, "includeDetails": False, "requestDelayMs": 0})
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 1
    assert summary["euipo"]["skipped"] is True
    assert "euipoClientId" in summary["euipo"]["reason"]
    assert any("EUIPO requested but no credentials" in w for w in summary["warnings"])


def test_euipo_with_fake_client():
    euipo_search = _load("euipo_search_openai.json")
    pages = [euipo_search, dict(euipo_search, trademarks=[])]
    fake_euipo = FakeEuipo(
        search_pages=pages,
        details={"018692868": _load("euipo_detail_018692868.json")},
    )
    inp = resolve_input({"searchTerms": ["OPENAI"], "offices": ["EUIPO"], "maxResultsPerQuery": 2,
                         "includeDetails": True, "requestDelayMs": 0,
                         "euipoClientId": "cid", "euipoClientSecret": "sec"})
    pushed, summary, _ = _run(inp, euipo_factory=lambda: fake_euipo)
    assert len(pushed) == 2
    assert pushed[0]["office"] == "EUIPO"
    assert pushed[0]["statusGroup"] == "REGISTERED"
    assert pushed[1]["statusGroup"] == "PENDING"
    assert fake_euipo.search_calls[0]["rsql"] == "wordMarkSpecification.verbalElement==*OPENAI*"
    assert fake_euipo.search_calls[0]["size"] == 10  # EUIPO requires size >= 10 even for maxResults=2
    assert fake_euipo.detail_calls == ["018692868", "019000002"]
    assert summary["euipo"]["searchRequests"] == 1  # second page not needed: got maxResults=2


def test_euipo_goods_services_warns_and_skips():
    euipo_search = _load("euipo_search_openai.json")
    fake_euipo = FakeEuipo(search_pages=[])
    inp = resolve_input({"searchTerms": ["OPENAI"], "offices": ["EUIPO"], "searchBy": "goodsServices",
                         "includeDetails": False, "requestDelayMs": 0,
                         "euipoClientId": "cid", "euipoClientSecret": "sec"})
    pushed, summary, _ = _run(inp, euipo_factory=lambda: fake_euipo)
    assert pushed == []
    assert summary["euipo"].get("skippedGoodsServices") is True
    assert fake_euipo.search_calls == []


def test_lookup_body_used_for_numbers():
    openai = _hits("uspto_search_openai.json")
    fake = FakeUspto(search_responses=[{"hits": {"totalValue": 1, "hits": openai[:1]}}])
    inp = resolve_input({"serialNumbers": ["87178985"], "includeDetails": False, "requestDelayMs": 0})
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 1
    body = fake.search_calls[0]
    assert body["query"]["bool"]["should"] == [{"terms": {"SN": ["87178985"]}}]
    assert pushed[0]["searchBy"] == "numberLookup"
