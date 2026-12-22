import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src import config
from src.billing import count_charge_events
from src.pipeline import InputError, TrademarkPipeline, resolve_input

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _load(name):
    return json.loads((FIX / name).read_text())


def _hits(search_file):
    return _load(search_file)["hits"]["hits"]


class FakeUspto:
    def __init__(self, search_responses, details=None):
        self.search_responses = list(search_responses)
        self.details = details or {}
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
        return self.details.get(serial)


class FakeEuipo:
    def __init__(self, search_pages, details=None):
        self.search_pages = list(search_pages)
        self.details = details or {}
        self.search_calls = []

    def search(self, rsql, *, page=0, size=10, sort=None, fields=None):
        self.search_calls.append({"rsql": rsql, "page": page, "size": size, "sort": sort})
        return self.search_pages.pop(0)

    def get_trademark(self, application_number, *, language=None):
        return self.details.get(application_number)


def _run(inp, *, uspto_factory=None, euipo_factory=None, state=None, now=NOW, webhook_sender=None):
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
        uspto_client_factory=uspto_factory,
        euipo_client_factory=euipo_factory,
        webhook_sender=webhook_sender,
        now=now,
    )
    summary = asyncio.run(pipeline.run())
    return pushed, summary, state


def _hits_response(hits, total=None):
    return {"hits": {"totalValue": total if total is not None else len(hits), "hits": hits}}


# --------------------------------------------------------------------------- #
# Input resolution (v3 fields)
# --------------------------------------------------------------------------- #
def test_resolve_input_v3_defaults():
    inp = resolve_input({"searchTerms": ["NIKE"]})
    assert inp["firstRunMode"] == "emitAll"
    assert inp["notifyOnlyOnChanges"] is True
    assert inp["notifyIncludeDeadlines"] is True
    assert inp["notifyWebhookUrl"] is None
    assert inp["referenceMark"] is None
    assert inp["referenceNiceClasses"] == []  # falls back to niceClasses (empty here)
    assert inp["ownerName"] is None and inp["ownerNames"] == []
    assert inp["newFilingsDays"] is None

    inp2 = resolve_input({"searchTerms": ["NIKE"], "niceClasses": ["25", "9"]})
    assert inp2["referenceNiceClasses"] == ["25", "9"]
    inp3 = resolve_input({"searchTerms": ["NIKE"], "niceClasses": ["25"], "referenceNiceClasses": ["9"]})
    assert inp3["referenceNiceClasses"] == ["9"]


def test_resolve_input_v3_validation():
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "firstRunMode": "weird"})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "notifyWebhookUrl": "http://hooks.slack.com/hook"})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "notifyWebhookUrl": "https://127.0.0.1/hook"})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "notifyWebhookUrl": "file:///etc/passwd"})
    with pytest.raises(InputError):
        resolve_input({"searchTerms": ["NIKE"], "newFilingsDays": "abc"})
    # owner watchlist alone is a valid input (no searchTerms needed)
    inp = resolve_input({"ownerNames": ["Nike, Inc."]})
    assert inp["ownerNames"] == ["Nike, Inc."]
    # single ownerName is merged with ownerNames[] and de-duplicated in order
    inp2 = resolve_input({"ownerName": "Nike, Inc.", "ownerNames": ["Nike, Inc.", "OpenAI OpCo, LLC", " Nike, Inc. "]})
    assert inp2["ownerNames"] == ["Nike, Inc.", "OpenAI OpCo, LLC"]
    # days are clamped to 1..365
    assert resolve_input({"searchTerms": ["X"], "newFilingsDays": 0})["newFilingsDays"] == 1
    assert resolve_input({"searchTerms": ["X"], "newFilingsDays": 9999})["newFilingsDays"] == 365


# --------------------------------------------------------------------------- #
# newFilingsDays + firstRunMode
# --------------------------------------------------------------------------- #
def test_new_filings_days_sets_filed_from_unless_explicit():
    from src.normalize import utc_now

    inp = resolve_input({"searchTerms": ["NIKE"], "newFilingsDays": 30})
    expected = (utc_now().date() - __import__("datetime").timedelta(days=30)).isoformat()
    assert inp["filedFrom"] == expected
    assert inp["newFilingsDays"] == 30
    # explicit filedFrom wins over the computed value
    inp2 = resolve_input({"searchTerms": ["NIKE"], "newFilingsDays": 30, "filedFrom": "2026-01-15"})
    assert inp2["filedFrom"] == "2026-01-15"


def test_new_filings_days_reaches_the_uspto_query_body():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:2])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "newFilingsDays": 30, "maxResultsPerQuery": 2,
        "includeDetails": False, "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 2
    must = fake.search_calls[0]["query"]["bool"]["must"]
    ranges = [c for c in must if "range" in c]
    assert ranges and ranges[0]["range"]["filedDate"]["gte"] == inp["filedFrom"] + "T00:00:00"


def test_first_run_baseline_then_second_run_then_changed():
    nike = _hits("uspto_search_nike.json")
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False,
        "watchMode": True, "onlyChanges": True, "firstRunMode": "baseline", "requestDelayMs": 0,
    })
    state = {}

    # Run 1: baseline — snapshot saved, 0 rows emitted / charged
    fake1 = FakeUspto([_hits_response(nike[:2])])
    pushed1, summary1, state = _run(inp, uspto_factory=lambda: fake1, state=state)
    assert pushed1 == []
    assert summary1["firstRunBaseline"] is True
    assert summary1["firstRun"] is True
    assert summary1["firstRunBaselineSavedCount"] == 2
    assert summary1["counts"]["recordsEmitted"] == 0
    assert summary1["counts"]["rowsSkippedByFirstRunBaseline"] == 2
    assert summary1["counts"]["new"] == 2
    assert count_charge_events(pushed1) == {}
    assert len(state["trademark-watch-state"]["records"]) == 2
    assert any("firstRunMode=baseline" in w for w in summary1["warnings"])

    # Run 2: snapshot exists → normal watch diff; unchanged records are filtered by onlyChanges
    fake2 = FakeUspto([_hits_response(nike[:2])])
    pushed2, summary2, state = _run(inp, uspto_factory=lambda: fake2, state=state)
    assert pushed2 == []
    assert summary2["firstRunBaseline"] is False
    assert summary2["firstRun"] is False
    assert summary2["counts"]["unchanged"] == 2
    assert summary2["counts"]["new"] == 0

    # Run 3: a status change is emitted as CHANGED (billed trademark-changed)
    changed = json.loads(json.dumps(nike[:2]))
    changed[1]["source"]["alive"] = False
    changed[1]["source"]["registered"] = False
    changed[1]["source"]["statusDescription"] = "ABANDONED-FAILURE TO RESPOND"
    fake3 = FakeUspto([_hits_response(changed)])
    pushed3, summary3, _ = _run(inp, uspto_factory=lambda: fake3, state=state)
    assert len(pushed3) == 1
    assert pushed3[0]["changeType"] == "CHANGED"
    assert count_charge_events(pushed3) == {"trademark-changed": 1}


def test_first_run_emitall_default_is_backward_compatible():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:2])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False,
        "watchMode": True, "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake, state={})
    assert len(pushed) == 2
    assert [r["changeType"] for r in pushed] == ["NEW", "NEW"]
    assert summary["firstRunBaseline"] is False
    assert summary["firstRunBaselineSavedCount"] == 0


def test_first_run_baseline_with_zero_matches_is_still_a_baseline_once():
    openai = _hits("uspto_search_openai.json")
    inp = resolve_input({
        "searchTerms": ["OPENAI"], "maxResultsPerQuery": 1, "includeDetails": False,
        "watchMode": True, "onlyChanges": True, "firstRunMode": "baseline", "requestDelayMs": 0,
    })
    state = {}
    fake0 = FakeUspto([_hits_response([])])
    pushed0, summary0, state = _run(inp, uspto_factory=lambda: fake0, state=state)
    assert pushed0 == []
    assert summary0["firstRunBaseline"] is True
    assert summary0["firstRunBaselineSavedCount"] == 0
    assert state["trademark-watch-state"]["updatedAt"]  # snapshot written even when empty
    # the next run sees the saved (empty) snapshot → NOT a first run any more, emits NEW rows
    fake1 = FakeUspto([_hits_response(openai[:1])])
    pushed1, summary1, _ = _run(inp, uspto_factory=lambda: fake1, state=state)
    assert summary1["firstRunBaseline"] is False and summary1["firstRun"] is False
    assert len(pushed1) == 1 and pushed1[0]["changeType"] == "NEW"


def test_first_run_baseline_without_watch_mode_is_ignored():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:1])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 1, "includeDetails": False,
        "firstRunMode": "baseline", "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 1
    assert summary["firstRunBaseline"] is False
    assert any("only with watchMode=true" in w for w in summary["warnings"])


# --------------------------------------------------------------------------- #
# referenceMark similarity scoring
# --------------------------------------------------------------------------- #
def test_reference_mark_similarity_scoring_in_pipeline():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:4])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 4, "includeDetails": False,
        "referenceMark": "NIKE MIND", "niceClasses": ["25"], "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 4
    by_name = {r["trademarkName"]: r for r in pushed}
    for r in pushed:
        assert isinstance(r["similarityScore"], int) and 0 <= r["similarityScore"] <= 100
        assert r["similarityBand"] in ("HIGH", "MEDIUM", "LOW")
        assert set(r["similarityDetail"]) >= {"jaroWinkler", "phoneticMatch", "niceClassOverlap"}
    exact = by_name["NIKE MIND"]
    assert exact["similarityScore"] == 100 and exact["similarityBand"] == "HIGH"
    assert exact["similarityDetail"]["niceClassOverlap"] == 1.0
    assert by_name["NIKE ZOOMX"]["similarityScore"] < exact["similarityScore"]
    sim = summary["similarity"]
    assert sim["referenceMark"] == "NIKE MIND"
    assert sim["referenceNiceClasses"] == ["25"]
    assert sim["recordsScored"] == 4
    assert sum(sim["bands"].values()) == 4


def test_reference_nice_classes_override_affects_score():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:1])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 1, "includeDetails": False,
        "referenceMark": "NIKE MIND", "referenceNiceClasses": ["9"], "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert pushed[0]["niceClasses"] == [25]
    assert pushed[0]["similarityDetail"]["niceClassOverlap"] == 0.0
    assert pushed[0]["similarityScore"] < 100
    assert summary["similarity"]["referenceNiceClasses"] == ["9"]


def test_clearance_top_conflicts_include_similarity_score():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:4])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 4, "includeDetails": False,
        "clearanceMode": True, "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    rows = [r for r in pushed if r.get("recordType") == "clearance-summary"]
    assert len(rows) == 1 and rows[0]["verdict"] == "CONFLICT"
    conflicts = rows[0]["topConflicts"]
    assert conflicts
    for c in conflicts:
        assert isinstance(c["similarityScore"], int) and 0 <= c["similarityScore"] <= 100
        assert c["similarityBand"] in ("HIGH", "MEDIUM", "LOW")
    mind = next(c for c in conflicts if c["trademarkName"] == "NIKE MIND")
    assert mind["similarityScore"] >= 80 and mind["similarityBand"] == "HIGH"
    # search contract is intact: the clearance verdict fields are all still present
    for key in ("verdict", "verdictReason", "liveMatchesCount", "exactMatchesCount", "topConflicts", "disclaimer"):
        assert key in rows[0]


# --------------------------------------------------------------------------- #
# ownerNames[] bulk portfolio watchlist
# --------------------------------------------------------------------------- #
def test_owner_names_bulk_watchlist_two_owners():
    nike = _hits("uspto_search_nike.json")
    openai = _hits("uspto_search_openai.json")
    fake = FakeUspto([_hits_response(nike[:2]), _hits_response(openai[:2])])
    inp = resolve_input({
        "ownerNames": ["Nike, Inc.", "OpenAI OpCo, LLC"], "maxResultsPerQuery": 2,
        "includeDetails": False, "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(fake.search_calls) == 2
    q1 = fake.search_calls[0]["query"]["bool"]["must"][0]
    q2 = fake.search_calls[1]["query"]["bool"]["must"][0]
    assert q1 == {"match": {"ownerName": {"query": "Nike, Inc.", "operator": "and"}}}
    assert q2 == {"match": {"ownerName": {"query": "OpenAI OpCo, LLC", "operator": "and"}}}
    assert len(pushed) == 4
    assert [r["matchedOwner"] for r in pushed] == ["Nike, Inc.", "Nike, Inc.", "OpenAI OpCo, LLC", "OpenAI OpCo, LLC"]
    assert all(r["searchBy"] == "owner" for r in pushed)
    assert summary["owners"]["watchlist"] == ["Nike, Inc.", "OpenAI OpCo, LLC"]
    assert summary["owners"]["queries"] == 2
    assert summary["owners"]["recordsByOwner"] == {"Nike, Inc.": 2, "OpenAI OpCo, LLC": 2}


def test_owner_names_dedupe_and_watch_state():
    nike = _hits("uspto_search_nike.json")
    openai = _hits("uspto_search_openai.json")
    # 2nd owner query repeats one serial from the 1st owner query → de-duplicated by serial
    # (the duplicate does not count toward maxResultsPerQuery, so page 2 is requested and empty)
    fake = FakeUspto([_hits_response(nike[:2]), _hits_response([nike[0], openai[2]]), _hits_response([])])
    inp = resolve_input({
        "ownerName": "Nike, Inc.", "ownerNames": ["Nike, Inc.", "OpenAI OpCo, LLC"],
        "maxResultsPerQuery": 2, "includeDetails": False, "requestDelayMs": 0,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake)
    assert len(pushed) == 3
    assert [r["serialNumber"] for r in pushed] == ["99505727", "99271384", "87178985"]
    assert pushed[0]["matchedOwner"] == "Nike, Inc."  # first owner that matched keeps attribution
    assert pushed[2]["matchedOwner"] == "OpenAI OpCo, LLC"
    assert summary["owners"]["recordsByOwner"] == {"Nike, Inc.": 2, "OpenAI OpCo, LLC": 1}

    # watch mode + stateKey keeps a stable snapshot across multi-owner runs
    inp_watch = resolve_input({
        "ownerNames": ["Nike, Inc.", "OpenAI OpCo, LLC"], "maxResultsPerQuery": 2,
        "includeDetails": False, "watchMode": True, "onlyChanges": True,
        "stateKey": "my-owner-watch", "requestDelayMs": 0,
    })
    state = {}
    fake1 = FakeUspto([_hits_response(nike[:2]), _hits_response(openai[:2])])
    pushed1, summary1, state = _run(inp_watch, uspto_factory=lambda: fake1, state=state)
    assert len(pushed1) == 4
    assert "my-owner-watch" in state and len(state["my-owner-watch"]["records"]) == 4
    fake2 = FakeUspto([_hits_response(nike[:2]), _hits_response(openai[:2])])
    pushed2, summary2, _ = _run(inp_watch, uspto_factory=lambda: fake2, state=state)
    assert pushed2 == []
    assert summary2["counts"]["unchanged"] == 4


def test_owner_watchlist_with_euipo_uses_applicants_name():
    euipo_search = _load("euipo_search_openai.json")
    fake_euipo = FakeEuipo(search_pages=[euipo_search, dict(euipo_search, trademarks=[])])
    inp = resolve_input({
        "offices": ["EUIPO"], "ownerNames": ["OpenAI OpCo, LLC"], "maxResultsPerQuery": 2,
        "includeDetails": False, "requestDelayMs": 0, "euipoClientId": "cid", "euipoClientSecret": "sec",
    })
    pushed, summary, _ = _run(inp, euipo_factory=lambda: fake_euipo)
    assert fake_euipo.search_calls[0]["rsql"] == 'applicants.name=="*OpenAI OpCo, LLC*"'
    assert len(pushed) == 2
    assert all(r["matchedOwner"] == "OpenAI OpCo, LLC" for r in pushed)
    assert summary["owners"]["queries"] == 1


# --------------------------------------------------------------------------- #
# markImageUrl
# --------------------------------------------------------------------------- #
def test_mark_image_url_added_for_uspto():
    nike = _hits("uspto_search_nike.json")
    fake = FakeUspto([_hits_response(nike[:2])])
    inp = resolve_input({"searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False, "requestDelayMs": 0})
    pushed, _, _ = _run(inp, uspto_factory=lambda: fake)
    assert pushed[0]["markImageUrl"] == "https://tsdr.uspto.gov/img/99505727/large"
    assert pushed[1]["markImageUrl"] == "https://tsdr.uspto.gov/img/99271384/large"
    assert pushed[0]["matchedOwner"] is None


def test_mark_image_url_is_null_for_euipo():
    euipo_search = _load("euipo_search_openai.json")
    fake_euipo = FakeEuipo(
        search_pages=[euipo_search, dict(euipo_search, trademarks=[])],
        details={"018692868": _load("euipo_detail_018692868.json")},
    )
    inp = resolve_input({
        "searchTerms": ["OPENAI"], "offices": ["EUIPO"], "maxResultsPerQuery": 1,
        "includeDetails": True, "requestDelayMs": 0, "euipoClientId": "cid", "euipoClientSecret": "sec",
    })
    pushed, _, _ = _run(inp, euipo_factory=lambda: fake_euipo)
    assert len(pushed) == 1
    assert pushed[0]["office"] == "EUIPO" and pushed[0]["markImageUrl"] is None


# --------------------------------------------------------------------------- #
# Slack / webhook notification
# --------------------------------------------------------------------------- #
def test_webhook_notification_sent_and_url_redacted():
    nike = _hits("uspto_search_nike.json")
    sent = []

    def sender(url, payload):
        sent.append((url, payload))
        return {"ok": True, "statusCode": 200, "error": None}

    fake = FakeUspto([_hits_response(nike[:2])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False, "requestDelayMs": 0,
        "notifyWebhookUrl": "https://alerts.example.com/hook", "notifyOnlyOnChanges": False,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake, webhook_sender=sender)
    assert len(sent) == 1
    url, payload = sent[0]
    assert url == "https://alerts.example.com/hook"
    assert payload["event"] == "trademark-run"
    assert payload["newCount"] == 2 and payload["changedCount"] == 0 and payload["changesCount"] == 2
    assert payload["runSummary"]["recordsEmitted"] == 2
    assert isinstance(payload["upcomingDeadlines"], list)
    note = summary["notification"]
    assert note["attempted"] is True and note["sent"] is True and note["statusCode"] == 200
    assert note["payloadKind"] == "json"
    # the webhook URL is a bearer secret — it must not leak into RUN_SUMMARY
    assert summary["input"]["notifyWebhookUrl"] == "[redacted]"
    assert "alerts.example.com" not in json.dumps(summary)


def test_webhook_slack_payload_and_deadlines():
    nike = _hits("uspto_search_nike.json")
    sent = []
    slack = "https://hooks.slack.com/services"

    def sender(url, payload):
        sent.append(payload)
        return {"ok": True, "statusCode": 200, "error": None}

    fake = FakeUspto([_hits_response(nike[:2])])
    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False, "requestDelayMs": 0,
        "notifyWebhookUrl": slack, "notifyOnlyOnChanges": False,
    })
    pushed, summary, _ = _run(inp, uspto_factory=lambda: fake, webhook_sender=sender)
    assert set(sent[0]) == {"text"}
    assert "2 new" in sent[0]["text"]
    assert summary["notification"]["payloadKind"] == "slack"
    assert summary["notification"]["deadlinesIncluded"] == 0  # these two marks carry no deadline flag


def test_webhook_only_on_changes_skips_quiet_runs_and_fails_safely():
    nike = _hits("uspto_search_nike.json")
    sent = []

    def sender(url, payload):
        sent.append(payload)
        return {"ok": True, "statusCode": 200, "error": None}

    inp = resolve_input({
        "searchTerms": ["NIKE"], "maxResultsPerQuery": 2, "includeDetails": False, "requestDelayMs": 0,
        "watchMode": True, "onlyChanges": True, "notifyWebhookUrl": "https://alerts.example.com/hook",
    })
    state = {}
    fake1 = FakeUspto([_hits_response(nike[:2])])
    _, summary1, state = _run(inp, uspto_factory=lambda: fake1, state=state, webhook_sender=sender)
    assert len(sent) == 1 and summary1["notification"]["sent"] is True
    assert summary1["notification"]["event"] == "trademark-watch"

    # 2nd run: nothing changed → notification skipped, sender not called
    fake2 = FakeUspto([_hits_response(nike[:2])])
    _, summary2, _ = _run(inp, uspto_factory=lambda: fake2, state=state, webhook_sender=sender)
    assert len(sent) == 1
    assert summary2["notification"]["skipped"] is True and summary2["notification"]["attempted"] is False

    # sender failure never fails the run — it is recorded as a warning
    def broken_sender(url, payload):
        raise RuntimeError("socket hang up")

    changed = json.loads(json.dumps(nike[:2]))
    changed[0]["source"]["statusDescription"] = "ABANDONED-FAILURE TO RESPOND"
    changed[0]["source"]["alive"] = False
    changed[0]["source"]["registered"] = False
    fake3 = FakeUspto([_hits_response(changed)])
    pushed3, summary3, _ = _run(inp, uspto_factory=lambda: fake3, state=state, webhook_sender=broken_sender)
    assert len(pushed3) == 1
    assert summary3["notification"]["attempted"] is True and summary3["notification"]["sent"] is False
    assert "socket hang up" in summary3["notification"]["error"]
    assert any("Webhook notification failed" in w for w in summary3["warnings"])


# --------------------------------------------------------------------------- #
# Schema wiring
# --------------------------------------------------------------------------- #
def test_dataset_schema_has_v3_fields_and_similarity_view():
    schema = json.loads((Path(__file__).parent.parent / ".actor" / "dataset_schema.json").read_text())
    fields = schema["fields"]["properties"]
    for f in ("markImageUrl", "matchedOwner", "similarityScore", "similarityBand", "similarityDetail"):
        assert f in fields, f
    views = schema["views"]
    assert set(views) >= {"overview", "deadlines", "watch", "clearanceSummary", "similarityRanking"}
    listed = views["similarityRanking"]["transformation"]["fields"]
    for f in ("recordId", "trademarkName", "similarityScore", "similarityBand", "similarityDetail"):
        assert f in listed
    assert "markImageUrl" in views["overview"]["transformation"]["fields"]
    assert "matchedOwner" in views["overview"]["transformation"]["fields"]
    assert "similarityScore" in views["overview"]["transformation"]["fields"]
    out = json.loads((Path(__file__).parent.parent / ".actor" / "output_schema.json").read_text())
    assert out["properties"]["similarity"]["template"].endswith("view=similarityRanking")
    # actor.json bumped to v3
    actor = json.loads((Path(__file__).parent.parent / ".actor" / "actor.json").read_text())
    assert actor["version"] == "3.0"
