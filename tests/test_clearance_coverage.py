"""Coverage guard: no negative verdict on incomplete or scoped registry queries."""
import pytest
from test_pipeline import FakeUspto, FakeEuipo, _run, _hits
from src.pipeline import resolve_input

def us_response(total=0, hits=None):
    return {"hits": {"totalValue": total, "hits": hits or []}}

def result(raw, us=None, eu=None):
    inp = resolve_input({"searchTerms": ["OPENAI"], "clearanceMode": True,
                         "includeDetails": False, "requestDelayMs": 0, **raw})
    pushed, summary, _ = _run(inp,
        uspto_factory=(lambda: FakeUspto(us)) if us is not None else None,
        euipo_factory=(lambda: FakeEuipo(eu)) if eu is not None else None)
    return [r for r in pushed if r["recordType"] == "clearance-summary"], summary

def test_complete_empty_keeps_clear():
    rows, _ = result({}, [us_response()])
    assert rows[0]["verdict"] == "CLEAR"

@pytest.mark.parametrize("raw", [
    {"filedFrom":"2025-01-01"}, {"filedTo":"2025-01-01"},
    {"newFilingsDays":30}, {"statusFilter":"dead"},
    {"niceClasses":["25"]}, {"wordmarkMatch":"exact"},
    {"searchBy":"owner"},
])
def test_scope_does_not_claim_clear(raw):
    rows, summary = result(raw, [us_response()])
    assert rows[0]["verdict"] == "REVIEW"
    assert rows[0]["riskLevel"] == "MEDIUM"
    assert "OPENAI" in summary["clearance"]["coverageIssues"]

def test_euipo_skipped_even_when_hide_clear_rows():
    rows, _ = result({"offices":["USPTO","EUIPO"], "includeClearRows":False},
                     [us_response()])
    assert rows[0]["verdict"] == "REVIEW"
    assert "EUIPO" in rows[0]["verdictReason"]

def test_only_euipo_skipped():
    rows, _ = result({"offices":["EUIPO"]})
    assert rows[0]["verdict"] == "REVIEW"

def test_empty_with_positive_reported_total():
    rows, _ = result({}, [us_response(11)])
    assert rows[0]["verdict"] == "REVIEW"

def test_missing_total():
    rows, _ = result({}, [{"hits":{"hits":[]}}])
    assert rows[0]["verdict"] == "REVIEW"

def test_conflict_still_visible_on_truncated_result():
    hit = _hits("uspto_search_openai.json")[0]
    rows, _ = result({"maxResultsPerQuery":1}, [us_response(11,[hit])])
    assert rows[0]["verdict"] == "CONFLICT"
    assert "Coverage limitations" in rows[0]["verdictReason"]

def test_euipo_complete_empty():
    rows, _ = result({"offices":["EUIPO"], "euipoClientId":"test",
                      "euipoClientSecret":"test"}, eu=[{"trademarks":[], "totalElements":0,"totalPages":0}])
    assert rows[0]["verdict"] == "CLEAR"

def test_euipo_partial_empty():
    rows, _ = result({"offices":["EUIPO"], "euipoClientId":"test",
                      "euipoClientSecret":"test"}, eu=[{"trademarks":[], "totalElements":4,"totalPages":1}])
    assert rows[0]["verdict"] == "REVIEW"

@pytest.mark.parametrize("extra", [{"timedOut":True}, {"shardsFailed":1}])
def test_unreliable_uspto_response(extra):
    rows, _ = result({}, [{**us_response(), **extra}])
    assert rows[0]["verdict"] == "REVIEW"

def test_lower_bound_hit_count_is_not_complete():
    rows, _ = result({}, [{"hits":{"hits":[], "totalValue":0, "totalRelation":"gte"}}])
    assert rows[0]["verdict"] == "REVIEW"

def test_euipo_unknown_status_does_not_mean_dead():
    hit = {"applicationNumber":"019000031", "status":"NEW_UNRECOGNIZED_STATUS",
           "wordMarkSpecification":{"verbalElement":"OPENAI"}}
    rows, _ = result({"offices":["EUIPO"], "euipoClientId":"test",
                      "euipoClientSecret":"test"}, eu=[{"trademarks":[hit],"totalElements":1,"totalPages":1}])
    assert rows[0]["verdict"] not in ("CLEAR", "DEAD_ONLY")
    assert "unrecognized status" in rows[0]["verdictReason"]
