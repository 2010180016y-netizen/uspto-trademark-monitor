import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src import config
from src.billing import charge_event_for, count_charge_events
from src.pipeline import TrademarkPipeline, resolve_input

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _load(name):
    return json.loads((FIX / name).read_text())


def _hits(name):
    return _load(name)["hits"]["hits"]


def _resp(hits, total=None):
    return {"hits": {"totalValue": total if total is not None else len(hits), "hits": hits}}


class FakeUspto:
    def __init__(self, search_responses, details=None):
        self.search_responses = list(search_responses)
        self.details = details or {}
        self.search_calls = []
        self.detail_calls = []

    def discover(self):
        return {"searchUrl": "https://fake/tmsearch", "detailUrl": "https://fake/tsdr?serialNumber=%s"}

    def search(self, body):
        self.search_calls.append(body)
        return self.search_responses.pop(0)

    def get_detail(self, serial):
        self.detail_calls.append(serial)
        return self.details.get(serial)


def _run(inp, fake, state=None):
    pushed = []
    state = state if state is not None else {}

    async def push(record):
        pushed.append(record)

    async def kv_get(key):
        return state.get(key)

    async def kv_set(key, value):
        state[key] = value

    pipeline = TrademarkPipeline(
        inp,
        push_record=push,
        kv_get=kv_get,
        kv_set=kv_set,
        uspto_client_factory=lambda: fake,
        now=NOW,
    )
    summary = asyncio.run(pipeline.run())
    return pushed, summary


def test_detect_user_plan_tiers():
    assert config.detect_user_plan({})["tier"] == "local"
    assert config.detect_user_plan({})["isFreeTier"] is False

    free = config.detect_user_plan({"APIFY_IS_AT_HOME": "1", "APIFY_USER_IS_PAYING": "0"})
    assert free["tier"] == "free" and free["isFreeTier"] is True and free["isAtHome"] is True

    # APIFY_USER_IS_PAYING unset on the platform also means free plan
    free2 = config.detect_user_plan({"APIFY_IS_AT_HOME": "1"})
    assert free2["tier"] == "free" and free2["userIsPaying"] is None

    paid = config.detect_user_plan({"APIFY_IS_AT_HOME": "1", "APIFY_USER_IS_PAYING": "1"})
    assert paid["tier"] == "paid" and paid["isFreeTier"] is False and paid["userIsPaying"] is True

    # local simulation through the env vars alone (no APIFY_IS_AT_HOME)
    sim_free = config.detect_user_plan({"APIFY_USER_IS_PAYING": "0"})
    assert sim_free["tier"] == "free" and sim_free["isFreeTier"] is True
    assert sim_free["isAtHome"] is False and sim_free["simulated"] is True
    sim_paid = config.detect_user_plan({"APIFY_USER_IS_PAYING": "1"})
    assert sim_paid["tier"] == "paid" and sim_paid["isFreeTier"] is False
    # empty string behaves like unset -> local
    assert config.detect_user_plan({"APIFY_USER_IS_PAYING": ""})["tier"] == "local"


def test_charge_event_routing_and_counts():
    changed = {"recordType": "trademark", "changeType": "CHANGED"}
    new = {"recordType": "trademark", "changeType": "NEW"}
    unchanged = {"recordType": "trademark", "changeType": "UNCHANGED"}
    plain = {"recordType": "trademark"}
    summary = {"recordType": "clearance-summary", "verdict": "CLEAR"}

    assert charge_event_for(changed) == config.EVENT_CHANGED
    assert charge_event_for(new) == config.EVENT_RECORD
    assert charge_event_for(unchanged) == config.EVENT_RECORD
    assert charge_event_for(plain) == config.EVENT_RECORD
    assert charge_event_for(summary) == config.EVENT_RECORD  # clearance rows billed as trademark-record

    counts = count_charge_events([changed, new, unchanged, plain, summary])
    assert counts == {"trademark-changed": 1, "trademark-record": 4}


def test_pricing_json_matches_config():
    pricing = json.loads((Path(__file__).parent.parent / ".actor" / "pricing.json").read_text())
    assert pricing["pricingModel"] == "PAY_PER_EVENT"
    events = pricing["pricingPerEvent"]["actorChargeEvents"]
    assert set(events) == {config.EVENT_RECORD, config.EVENT_CHANGED}
    assert events[config.EVENT_RECORD]["eventPriceUsd"] == 0.006
    assert events[config.EVENT_RECORD]["isPrimaryEvent"] is True
    assert events[config.EVENT_CHANGED]["eventPriceUsd"] == 0.003
    assert events[config.EVENT_CHANGED]["isPrimaryEvent"] is False
    for event in events.values():
        assert event["eventTitle"] and event["eventDescription"]
    # the clearance-verdict charging policy is stated in the record event description
    assert "clearance" in events[config.EVENT_RECORD]["eventDescription"].lower()
    # main.py routes through billing.charge_event_for (no hard-coded event name in push_data)
    main_src = (Path(__file__).parent.parent / "src" / "main.py").read_text()
    assert "charge_event_for(record)" in main_src
    assert "charged_event_name=event_name" in main_src


def test_resolve_input_v2_defaults_and_clamps():
    inp = resolve_input({"searchTerms": ["NIKE"]})
    assert inp["maxResultsPerQuery"] == 20 == config.DEFAULT_MAX_RESULTS_PER_QUERY
    assert inp["clearanceMode"] is False
    assert inp["includeClearRows"] is True
    assert inp["freeTierMaxResults"] == 15 == config.FREE_TIER_DEFAULT_MAX_RESULTS

    clamp_low = resolve_input({"searchTerms": ["NIKE"], "freeTierMaxResults": 0})
    assert clamp_low["freeTierMaxResults"] == 1
    clamp_high = resolve_input({"searchTerms": ["NIKE"], "freeTierMaxResults": 9999})
    assert clamp_high["freeTierMaxResults"] == 200

    on = resolve_input({"searchTerms": ["NIKE"], "clearanceMode": True, "includeClearRows": False})
    assert on["clearanceMode"] is True and on["includeClearRows"] is False


def test_pipeline_clearance_mode_emits_verdict_rows_for_conflict_and_clear():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_resp(nike[:3], total=170), _resp([], total=0)])
    inp = resolve_input({
        "searchTerms": ["NIKE", "ZXQVK9921TEST"],
        "clearanceMode": True,
        "maxResultsPerQuery": 3,
        "includeDetails": False,
        "requestDelayMs": 0,
    })
    pushed, summary = _run(inp, fake)

    summaries = [r for r in pushed if r["recordType"] == "clearance-summary"]
    trades = [r for r in pushed if r["recordType"] == "trademark"]
    assert [r["query"] for r in summaries] == ["NIKE", "ZXQVK9921TEST"]
    assert summaries[0]["verdict"] == "CONFLICT"
    assert summaries[0]["liveMatchesCount"] + summaries[0]["deadMatchesCount"] == 3
    assert summaries[0]["topConflicts"]
    assert summaries[1]["verdict"] == "CLEAR"
    assert summaries[1]["liveMatchesCount"] == 0
    assert len(trades) == 3
    # summary rows are emitted first, then the trademark records
    assert pushed[0]["recordType"] == "clearance-summary"
    assert summary["clearance"]["enabled"] is True
    assert summary["clearance"]["queries"] == 2
    assert summary["clearance"]["rows"] == 2
    assert summary["clearance"]["verdicts"]["CONFLICT"] == 1
    assert summary["clearance"]["verdicts"]["CLEAR"] == 1
    assert summary["counts"]["clearanceRowsEmitted"] == 2
    assert summary["counts"]["recordsEmitted"] == 5  # 2 verdict rows + 3 trademark rows


def test_pipeline_clearance_tracks_multi_term_matches():
    nike = _hits("uspto_search_nike.json")
    # term 1 returns serial A; term 2 returns serial A again (deduped) + serial B
    fake = FakeUspto([
        _resp(nike[:1], total=170),
        _resp(nike[:2], total=11),
        _resp([], total=11),  # exhausts pagination after a full page
    ])
    inp = resolve_input({
        "searchTerms": ["NIKE", "NIKE AIR"],
        "clearanceMode": True,
        "maxResultsPerQuery": 2,
        "includeDetails": False,
        "requestDelayMs": 0,
    })
    pushed, summary = _run(inp, fake)
    summaries = [r for r in pushed if r["recordType"] == "clearance-summary"]
    trades = [r for r in pushed if r["recordType"] == "trademark"]
    assert len(trades) == 2  # deduplicated across terms
    by_query = {r["query"]: r for r in summaries}
    assert by_query["NIKE"]["totalMatchesCount"] == 1
    assert by_query["NIKE AIR"]["totalMatchesCount"] == 2  # serial A was returned by both terms


def test_pipeline_clearance_include_clear_rows_false():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_resp(nike[:2], total=170), _resp([], total=0)])
    inp = resolve_input({
        "searchTerms": ["NIKE", "ZXQVK9921TEST"],
        "clearanceMode": True,
        "includeClearRows": False,
        "maxResultsPerQuery": 2,
        "includeDetails": False,
        "requestDelayMs": 0,
    })
    pushed, summary = _run(inp, fake)
    summaries = [r for r in pushed if r["recordType"] == "clearance-summary"]
    assert [r["query"] for r in summaries] == ["NIKE"]
    assert summary["clearance"]["rows"] == 1
    assert summary["clearance"]["verdicts"]["CLEAR"] == 0


def test_clearance_mode_off_has_no_summary_rows():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_resp(nike[:2], total=170)])
    inp = resolve_input({"searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False, "requestDelayMs": 0})
    pushed, summary = _run(inp, fake)
    assert all(r["recordType"] == "trademark" for r in pushed)
    assert summary["clearance"]["enabled"] is False
    assert summary["clearance"]["rows"] == 0


def test_free_tier_cap_applied_via_apify_env(monkeypatch):
    monkeypatch.setenv("APIFY_IS_AT_HOME", "1")
    monkeypatch.setenv("APIFY_USER_IS_PAYING", "0")
    nike = _hits("uspto_search_nike.json")
    openai = _hits("uspto_search_openai.json")
    # 2 hits per query are collected (4 in total), but the free cap allows only 2 rows
    fake = FakeUspto([_resp(nike[:3], total=170), _resp(openai[:3], total=11)])
    inp = resolve_input({
        "searchTerms": ["NIKE", "OPENAI"],
        "maxResultsPerQuery": 50,
        "freeTierMaxResults": 2,
        "includeDetails": False,
        "requestDelayMs": 0,
    })
    pushed, summary = _run(inp, fake)
    assert len(pushed) == 2
    assert summary["counts"]["recordsMatched"] == 4
    assert summary["counts"]["rowsSkippedByFreeTierCap"] == 2
    plan = summary["planLimits"]
    assert plan["tier"] == "free"
    assert plan["freeTierCapApplied"] is True
    assert plan["freeTierMaxResults"] == 2
    assert plan["requestedMaxResultsPerQuery"] == 50
    assert plan["effectiveMaxResultsPerQuery"] == 2  # per-query ceiling lowered to the cap
    assert plan["rowsEmitted"] == 2
    assert plan["rowsSkippedByCap"] == 2
    assert plan["capReached"] is True
    assert "Free-plan" in plan["reason"] or "free-plan" in plan["reason"]
    assert any("Free-plan cap applied" in w for w in summary["warnings"])
    # the per-query search body size was lowered too
    assert fake.search_calls[0]["size"] == 2


def test_free_tier_cap_respects_smaller_free_limit_only(monkeypatch):
    monkeypatch.setenv("APIFY_IS_AT_HOME", "1")
    monkeypatch.setenv("APIFY_USER_IS_PAYING", "0")
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_resp(nike[:5], total=170)])
    inp = resolve_input({
        "searchTerms": ["NIKE"],
        "maxResultsPerQuery": 3,      # below the free cap of 15
        "freeTierMaxResults": 15,
        "includeDetails": False,
        "requestDelayMs": 0,
    })
    pushed, summary = _run(inp, fake)
    assert len(pushed) == 3
    assert summary["counts"]["rowsSkippedByFreeTierCap"] == 0
    assert summary["planLimits"]["freeTierCapApplied"] is True
    assert summary["planLimits"]["effectiveMaxResultsPerQuery"] == 3
    assert summary["planLimits"]["capReached"] is False


def test_paid_plan_is_not_capped(monkeypatch):
    monkeypatch.setenv("APIFY_IS_AT_HOME", "1")
    monkeypatch.setenv("APIFY_USER_IS_PAYING", "1")
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_resp(nike[:5], total=170)])
    inp = resolve_input({
        "searchTerms": ["NIKE"],
        "maxResultsPerQuery": 5,
        "freeTierMaxResults": 2,
        "includeDetails": False,
        "requestDelayMs": 0,
    })
    pushed, summary = _run(inp, fake)
    assert len(pushed) == 5
    assert summary["planLimits"]["tier"] == "paid"
    assert summary["planLimits"]["freeTierCapApplied"] is False
    assert summary["planLimits"]["maxRowsPerRun"] is None
    assert summary["counts"]["rowsSkippedByFreeTierCap"] == 0


def test_local_run_without_env_is_not_capped(monkeypatch):
    monkeypatch.delenv("APIFY_IS_AT_HOME", raising=False)
    monkeypatch.delenv("APIFY_USER_IS_PAYING", raising=False)
    openai = _hits("uspto_search_openai.json")
    fake = FakeUspto([_resp(openai[:4], total=11)])
    inp = resolve_input({"searchTerms": ["OPENAI"], "maxResultsPerQuery": 4, "freeTierMaxResults": 1,
                         "includeDetails": False, "requestDelayMs": 0})
    pushed, summary = _run(inp, fake)
    assert len(pushed) == 4
    assert summary["planLimits"]["tier"] == "local"
    assert summary["planLimits"]["freeTierCapApplied"] is False


def test_watch_changed_record_is_billed_as_trademark_changed():
    openai = _hits("uspto_search_openai.json")
    inp = resolve_input({"searchTerms": ["OPENAI"], "maxResultsPerQuery": 2, "includeDetails": False,
                         "watchMode": True, "onlyChanges": True, "requestDelayMs": 0})
    state = {}
    fake1 = FakeUspto([_resp(openai[:2], total=11)])
    pushed1, _ = _run(inp, fake1, state=state)
    assert [r["changeType"] for r in pushed1] == ["NEW", "NEW"]
    assert count_charge_events(pushed1) == {"trademark-record": 2}

    changed_hits = json.loads(json.dumps(openai[:2]))
    changed_hits[1]["source"]["alive"] = False
    changed_hits[1]["source"]["registered"] = False
    changed_hits[1]["source"]["statusDescription"] = "ABANDONED-FAILURE TO RESPOND OR LATE RESPONSE"
    fake2 = FakeUspto([_resp(changed_hits, total=11)])
    pushed2, _ = _run(inp, fake2, state=state)
    assert len(pushed2) == 1 and pushed2[0]["changeType"] == "CHANGED"
    assert count_charge_events(pushed2) == {"trademark-changed": 1}
    assert charge_event_for(pushed2[0]) == config.EVENT_CHANGED

    # unchanged run emits nothing and charges nothing
    fake3 = FakeUspto([_resp(openai[:2], total=11)])
    state2 = dict(state)
    state2 = {}
    # rebuild state from a NEW run, then rerun with the same hits
    fake4 = FakeUspto([_resp(openai[:2], total=11)])
    _run(inp, fake4, state=state2)
    fake5 = FakeUspto([_resp(openai[:2], total=11)])
    pushed5, summary5 = _run(inp, fake5, state=state2)
    assert pushed5 == []
    assert summary5["counts"]["unchanged"] == 2
    assert count_charge_events(pushed5) == {}
