from datetime import datetime, timezone

from src.clearance import (
    normalize_mark_text,
    similarity,
    summarize_term,
    summarize_terms,
    verdict_counts,
)

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _rec(name, *, live=True, group=None, serial="90000001", risk=None, classes=None, desc=None):
    return {
        "recordType": "trademark",
        "office": "USPTO",
        "recordId": f"USPTO:{serial}",
        "serialNumber": serial,
        "applicationNumber": serial,
        "registrationNumber": None,
        "trademarkName": name,
        "statusGroup": group or ("REGISTERED" if live else "ABANDONED"),
        "statusDescription": desc or ("Registered" if live else "Abandoned"),
        "statusLive": live,
        "niceClasses": classes or [25],
        "filingDate": "2024-01-01",
        "riskFlags": risk or [],
        "riskLevel": "LOW" if live else "HIGH",
        "sourceUrl": f"https://tsdr.uspto.gov/#caseNumber={serial}",
    }


def test_similarity_levels():
    assert normalize_mark_text("  Nike, Inc. ") == "NIKE INC"
    assert similarity("NIKE", "nike") == "exact"
    assert similarity("NIKE", "NIKE AIR") == "strong"       # word boundary
    assert similarity("NIKE", "NIKEWEAR") == "strong"       # leading-word prefix
    assert similarity("NIKE AIR", "NIKE") == "strong"       # name is a phrase of the term
    assert similarity("NIKE AIR", "AIR") == "strong"        # token set subset
    assert similarity("AIR", "PAIR") == "weak"              # substring inside a token
    assert similarity("ZZZQQQ", "NIKE") is None
    assert similarity("NIKE", "") is None


def test_verdict_clear_when_no_matches():
    row = summarize_term("ZXQVK9921TEST", [], search_by="wordmark", offices=["USPTO"], now=NOW)
    assert row["recordType"] == "clearance-summary"
    assert row["verdict"] == "CLEAR"
    assert row["liveMatchesCount"] == 0
    assert row["deadMatchesCount"] == 0
    assert row["exactMatchesCount"] == 0
    assert row["topConflicts"] == []
    assert row["disclaimer"].lower().startswith("clearance screening")
    assert "not legal advice" in row["disclaimer"].lower()
    assert row["office"] == "USPTO"
    assert row["recordId"] == "clearance:ZXQVK9921TEST"


def test_verdict_conflict_on_live_exact_and_similar():
    records = [
        _rec("NIKE", serial="1"),
        _rec("NIKE AIR", serial="2"),
        _rec("NIKE OLD", live=False, serial="3"),
    ]
    row = summarize_term("NIKE", records, now=NOW)
    assert row["verdict"] == "CONFLICT"
    assert row["totalMatchesCount"] == 3
    assert row["liveMatchesCount"] == 2
    assert row["deadMatchesCount"] == 1
    assert row["exactMatchesCount"] == 1
    assert row["exactLiveMatchesCount"] == 1
    assert row["strongSimilarLiveCount"] == 1
    assert row["weakSimilarLiveCount"] == 0
    # top conflicts ordered: live exact first, then live similar, then dead
    names = [c["trademarkName"] for c in row["topConflicts"]]
    assert names == ["NIKE", "NIKE AIR", "NIKE OLD"]
    for conflict in row["topConflicts"]:
        for key in ("serialNumber", "trademarkName", "statusGroup", "statusDescription",
                    "niceClasses", "similarity", "sourceUrl"):
            assert key in conflict, key
    assert row["topConflicts"][0]["similarity"] == "exact"
    assert row["topConflicts"][1]["similarity"] == "strong"
    assert "identical or closely similar" in row["verdictReason"]


def test_verdict_dead_only():
    records = [_rec("NIKE DEAD", live=False, serial="4")]
    row = summarize_term("NIKE", records, now=NOW)
    assert row["verdict"] == "DEAD_ONLY"
    assert row["liveMatchesCount"] == 0
    assert row["deadMatchesCount"] == 1
    assert len(row["topConflicts"]) == 1


def test_verdict_review_on_weak_or_caution_candidates():
    weak = [_rec("PAIR", serial="5")]  # "AIR" is only a substring inside PAIR
    row = summarize_term("AIR", weak, now=NOW)
    assert row["verdict"] == "REVIEW"
    assert row["weakSimilarLiveCount"] == 1
    assert row["strongSimilarLiveCount"] == 0

    caution = [_rec("AIRPORT", serial="6", risk=["OFFICE_ACTION"], group="PENDING")]
    row2 = summarize_term("AIRPORT", caution, now=NOW)
    # exact live mark -> still CONFLICT (stronger than the caution flag)
    assert row2["verdict"] == "CONFLICT"
    assert row2["cautionFlagCount"] == 1
    assert row2["pendingLiveMatchesCount"] == 1

    owner = [_rec("Nike, Inc.", serial="7")]
    row3 = summarize_term("Nike, Inc.", owner, search_by="owner", now=NOW)
    assert row3["verdict"] == "CONFLICT"  # name identical to the owner string
    row4 = summarize_term("apparel", owner, search_by="goodsServices", now=NOW)
    assert row4["verdict"] == "REVIEW"
    assert "wordmark" in row4["verdictReason"]


def test_top_conflicts_capped_at_five():
    records = [_rec(f"NIKE {i}", serial=str(100 + i)) for i in range(9)]
    row = summarize_term("NIKE", records, now=NOW)
    assert len(row["topConflicts"]) == 5
    assert row["liveMatchesCount"] == 9


def test_include_clear_rows_and_verdict_counts():
    by_term = {"NIKE": [_rec("NIKE", serial="1")], "ZXQVK9921TEST": []}
    rows = summarize_terms(["NIKE", "ZXQVK9921TEST"], by_term, include_clear_rows=True, now=NOW)
    assert [r["verdict"] for r in rows] == ["CONFLICT", "CLEAR"]
    assert verdict_counts(rows) == {"CLEAR": 1, "CONFLICT": 1, "DEAD_ONLY": 0, "REVIEW": 0}

    rows_no_clear = summarize_terms(["NIKE", "ZXQVK9921TEST"], by_term, include_clear_rows=False, now=NOW)
    assert [r["verdict"] for r in rows_no_clear] == ["CONFLICT"]
    assert verdict_counts(rows_no_clear) == {"CLEAR": 0, "CONFLICT": 1, "DEAD_ONLY": 0, "REVIEW": 0}
