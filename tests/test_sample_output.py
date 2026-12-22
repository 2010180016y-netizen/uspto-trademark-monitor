import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _load(name):
    return json.loads((ROOT / name).read_text())


def test_sample_output_matches_dataset_schema_fields():
    records = _load("sample_output.json")
    schema = _load(".actor/dataset_schema.json")["fields"]["properties"]
    assert len(records) == 12
    seen_offices = set()
    for rec in records:
        seen_offices.add(rec["office"])
        for key in rec:
            assert key in schema, f"{rec['recordId']}: field {key} not declared in dataset schema"
        for required in (
            "recordId", "snapshotKey", "trademarkName", "statusGroup", "statusLive",
            "filingDate", "ownerNames", "niceClasses", "sourceUrl", "riskFlags", "riskLevel",
            "riskNotes", "scrapedAt", "disclaimer", "dataSources",
        ):
            assert rec.get(required) not in (None, "", [], {}), f"{rec['recordId']}: {required} empty"
        assert rec["snapshotKey"] == rec["recordId"]
        assert rec["riskLevel"] in ("HIGH", "MEDIUM", "LOW", "NONE")
        assert rec["disclaimer"].startswith("Public register data")
        assert rec["sourceUrl"].startswith(("https://tsdr.uspto.gov/", "https://euipo.europa.eu/"))
    assert seen_offices == {"USPTO"}

    by_id = {r["recordId"]: r for r in records}
    nike_mind = by_id["USPTO:99505727"]
    assert nike_mind["statusGroup"] == "REGISTERED"
    assert nike_mind["registrationNumber"] == "8427885"
    assert nike_mind["niceClasses"] == [25]
    assert nike_mind["renewalDate"] == "2031-09-01"
    assert nike_mind["riskLevel"] == "LOW"

    abandoned = by_id["USPTO:87178985"]
    assert abandoned["statusGroup"] == "ABANDONED"
    assert "ABANDONED" in abandoned["riskFlags"]
    assert abandoned["riskLevel"] == "HIGH"


def test_sample_run_summary_shape():
    summary = _load("sample_run_summary.json")
    assert summary["actor"] == "trademark-intelligence"
    assert summary["counts"]["recordsEmitted"] == 10
    assert summary["uspto"]["searchRequests"] == 2
    assert summary["uspto"]["detailRequests"] == 10
    assert summary["http"]["statusCounts"].get("200") == 13
    assert summary["uspto"]["endpoints"]["searchUrl"].endswith("/tmsearch")


def test_validation_report_all_scenarios():
    report = _load("validation_report.json")
    scenarios = report["scenarios"]
    assert set(scenarios) == {
        "A_wordmark_search",
        "B_serial_lookup",
        "C_owner_class_filter",
        "D_watch_mode",
        "D2_watch_changed_regression",
        "E_euipo_without_credentials",
        "F_clearance_mode",
        "G_free_plan_cap_env_simulation",
    }
    assert scenarios["A_wordmark_search"]["records"] == 10
    assert scenarios["B_serial_lookup"]["statuses"] == ["ABANDONED", "REGISTERED"]
    assert scenarios["C_owner_class_filter"]["allRegisteredInClass25"] is True
    assert scenarios["D_watch_mode"]["firstRunChangeTypes"] == ["NEW", "NEW", "NEW"]
    assert scenarios["D_watch_mode"]["secondRunEmittedWithOnlyChanges"] == 0
    # D2: forced CHANGED record is billed as trademark-changed, not trademark-record
    d2 = scenarios["D2_watch_changed_regression"]
    assert d2["changeTypes"] == ["CHANGED"]
    assert d2["changedFields"] == [["statusGroup"]]
    assert d2["chargeEvents"] == {"trademark-changed": 1}
    assert scenarios["E_euipo_without_credentials"]["euipo"]["skipped"] is True
    # F: clearance mode returns a CONFLICT verdict for NIKE and CLEAR for the random string
    f = scenarios["F_clearance_mode"]
    assert f["summaryRows"] == 2
    assert f["verdicts"] == [{"NIKE": "CONFLICT"}, {"ZXQVK9921TEST": "CLEAR"}]
    clear_row = f["clearanceSummary"][1]
    assert clear_row["liveMatchesCount"] == 0 and clear_row["deadMatchesCount"] == 0
    conflict_row = f["clearanceSummary"][0]
    assert conflict_row["liveMatchesCount"] >= 1
    assert conflict_row["topConflictNames"]
    # G: free-plan env simulation capped the run to freeTierMaxResults rows
    g = scenarios["G_free_plan_cap_env_simulation"]
    assert g["recordsEmitted"] == 3
    assert g["planLimits"]["tier"] == "free"
    assert g["planLimits"]["freeTierCapApplied"] is True
    assert g["planLimits"]["requestedMaxResultsPerQuery"] == 10
    assert g["planLimits"]["effectiveMaxResultsPerQuery"] == 3
    assert g["planLimits"]["rowsSkippedByCap"] == 3
    assert g["planLimits"]["capReached"] is True
    assert g["counts"]["rowsSkippedByFreeTierCap"] == 3
    assert g["counts"]["recordsMatched"] == 6


def test_sample_clearance_output_matches_schema():
    records = _load("sample_clearance_output.json")
    schema = _load(".actor/dataset_schema.json")["fields"]["properties"]
    summaries = [r for r in records if r.get("recordType") == "clearance-summary"]
    trades = [r for r in records if r.get("recordType") == "trademark"]
    assert len(summaries) == 2
    assert len(trades) >= 1
    for rec in records:
        for key in rec:
            assert key in schema, f"field {key} not declared in dataset schema"
    for row in summaries:
        assert row["verdict"] in ("CLEAR", "CONFLICT", "DEAD_ONLY", "REVIEW")
        assert "not legal advice" in row["disclaimer"].lower()
        assert len(row["topConflicts"]) <= 5
        for key in ("verdict", "liveMatchesCount", "deadMatchesCount", "exactMatchesCount", "topConflicts", "disclaimer"):
            assert key in row, key
        for conflict in row["topConflicts"]:
            for key in ("serialNumber", "trademarkName", "statusGroup", "niceClasses"):
                assert key in conflict, key
    by_query = {r["query"]: r for r in summaries}
    assert by_query["NIKE"]["verdict"] == "CONFLICT"
    assert by_query["ZXQVK9921TEST"]["verdict"] == "CLEAR"
    assert by_query["ZXQVK9921TEST"]["topConflicts"] == []
    for rec in trades:
        for required in ("recordId", "trademarkName", "statusGroup", "statusLive", "sourceUrl", "disclaimer"):
            assert rec.get(required) not in (None, "", [], {}), f"{rec['recordId']}: {required} empty"
