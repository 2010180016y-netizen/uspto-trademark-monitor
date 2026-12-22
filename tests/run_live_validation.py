"""Live validation against the public USPTO endpoints.

Runs these scenarios through the real pipeline (live HTTP, no mocks):
  A. wordmark search for NIKE + OPENAI, 5 records each, with TSDR detail
  B. exact serial-number lookup (99505727, 87178985)
  C. filtered search (owner + Nice class + registered only)
  D. watch mode: two consecutive runs (NEW -> UNCHANGED, onlyChanges) + forced CHANGED regression
  E. EUIPO without credentials (must be skipped gracefully)
  F. clearance mode (v2): NIKE (CONFLICT) + ZXQVK9921TEST (CLEAR) verdict rows
  G. free-plan env simulation (v2): APIFY_IS_AT_HOME=1 / APIFY_USER_IS_PAYING=0 hard row cap

Writes sample_output.json, sample_clearance_output.json, sample_run_summary.json and
validation_report.json next to this file's parent directory.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src import config
from src.billing import count_charge_events
from src.pipeline import TrademarkPipeline, resolve_input

ROOT = Path(__file__).resolve().parent.parent


async def _run(raw_input: dict[str, Any], state: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    inp = resolve_input(raw_input)
    records: list[dict[str, Any]] = []
    kv_sets: dict[str, Any] = {}

    async def push(rec: dict[str, Any]) -> None:
        records.append(rec)

    async def kv_get(key: str) -> Any:
        return (state or {}).get(key)

    async def kv_set(key: str, value: Any) -> None:
        kv_sets[key] = value
        if state is not None and key != config.RUN_SUMMARY_KEY:
            state[key] = value

    pipeline = TrademarkPipeline(inp, push_record=push, kv_get=kv_get, kv_set=kv_set)
    summary = await pipeline.run()
    return records, summary, kv_sets


def _completeness(records: list[dict[str, Any]]) -> dict[str, Any]:
    fields = [
        "office", "recordId", "trademarkName", "statusGroup", "statusCode", "statusDetail",
        "filingDate", "ownerNames", "niceClasses", "goodsAndServices", "sourceUrl", "riskFlags", "riskLevel",
    ]
    out: dict[str, Any] = {"records": len(records), "nonEmpty": {}}
    for f in fields:
        out["nonEmpty"][f] = sum(1 for r in records if r.get(f) not in (None, "", [], {}))
    out["registeredWithRegistrationNumber"] = sum(
        1 for r in records if r.get("statusGroup") == "REGISTERED" and r.get("registrationNumber")
    )
    out["registeredTotal"] = sum(1 for r in records if r.get("statusGroup") == "REGISTERED")
    out["detailEnriched"] = sum(1 for r in records if r.get("detailEnriched"))
    out["withRenewalDate"] = sum(1 for r in records if r.get("renewalDate"))
    out["withRiskFlags"] = sum(1 for r in records if r.get("riskFlags"))
    out["riskLevelCounts"] = {}
    for r in records:
        out["riskLevelCounts"][r.get("riskLevel")] = out["riskLevelCounts"].get(r.get("riskLevel"), 0) + 1
    return out


def main() -> None:
    started = datetime.now(timezone.utc)
    report: dict[str, Any] = {"startedAt": started.isoformat(), "scenarios": {}}

    # ---- A: wordmark search NIKE + OPENAI, 5 each, details ----
    t0 = time.time()
    a_records, a_summary, _ = asyncio.run(_run({
        "searchTerms": ["NIKE", "OPENAI"],
        "searchBy": "wordmark",
        "offices": ["USPTO"],
        "maxResultsPerQuery": 5,
        "includeDetails": True,
        "sortBy": "relevance",
        "requestDelayMs": 350,
    }))
    report["scenarios"]["A_wordmark_search"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "records": len(a_records),
        "summary": a_summary,
        "completeness": _completeness(a_records),
    }

    # ---- B: exact serial lookup ----
    t0 = time.time()
    b_records, b_summary, _ = asyncio.run(_run({
        "serialNumbers": ["99505727", "87178985"],
        "offices": ["USPTO"],
        "includeDetails": True,
        "requestDelayMs": 350,
    }))
    report["scenarios"]["B_serial_lookup"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "records": len(b_records),
        "serials": [r.get("serialNumber") for r in b_records],
        "statuses": [r.get("statusGroup") for r in b_records],
        "completeness": _completeness(b_records),
        "summary": b_summary,
    }

    # ---- C: owner + nice class + registered filter ----
    t0 = time.time()
    c_records, c_summary, _ = asyncio.run(_run({
        "searchTerms": ["Nike, Inc."],
        "searchBy": "owner",
        "niceClasses": ["25"],
        "statusFilter": "registered",
        "offices": ["USPTO"],
        "maxResultsPerQuery": 3,
        "includeDetails": False,
        "sortBy": "newest",
        "requestDelayMs": 350,
    }))
    report["scenarios"]["C_owner_class_filter"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "records": len(c_records),
        "allRegisteredInClass25": all(
            r.get("statusGroup") == "REGISTERED" and 25 in (r.get("niceClasses") or []) for r in c_records
        ),
        "owners": [r.get("ownerNames") for r in c_records],
        "completeness": _completeness(c_records),
        "summary": c_summary,
    }

    # ---- D: watch mode, two runs ----
    state: dict[str, Any] = {}
    t0 = time.time()
    d1_records, d1_summary, _ = asyncio.run(_run({
        "searchTerms": ["OPENAI"],
        "statusFilter": "live",
        "offices": ["USPTO"],
        "maxResultsPerQuery": 3,
        "includeDetails": True,
        "watchMode": True,
        "requestDelayMs": 350,
    }, state=state))
    d2_records, d2_summary, _ = asyncio.run(_run({
        "searchTerms": ["OPENAI"],
        "statusFilter": "live",
        "offices": ["USPTO"],
        "maxResultsPerQuery": 3,
        "includeDetails": True,
        "watchMode": True,
        "onlyChanges": True,
        "requestDelayMs": 350,
    }, state=state))
    report["scenarios"]["D_watch_mode"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "firstRunChangeTypes": [r.get("changeType") for r in d1_records],
        "secondRunEmittedWithOnlyChanges": len(d2_records),
        "secondRunCounts": d2_summary["counts"],
        "stateKeyPresent": "trademark-watch-state" in state,
        "stateRecords": len((state.get("trademark-watch-state") or {}).get("records") or {}),
    }

    # ---- D2: forced CHANGED regression (watch + trademark-changed billing) ----
    t0 = time.time()
    forced_state = json.loads(json.dumps(state))
    saved = (forced_state.get("trademark-watch-state") or {}).get("records") or {}
    if saved:
        first_key = sorted(saved)[0]
        prev_fields = saved[first_key].setdefault("fields", {})
        current_group = prev_fields.get("statusGroup")
        prev_fields["statusGroup"] = "OPPOSED" if current_group != "OPPOSED" else "REGISTERED"
        saved[first_key]["fingerprint"] = "0000000000000000"
    d3_records, d3_summary, _ = asyncio.run(_run({
        "searchTerms": ["OPENAI"],
        "statusFilter": "live",
        "offices": ["USPTO"],
        "maxResultsPerQuery": 3,
        "includeDetails": True,
        "watchMode": True,
        "onlyChanges": True,
        "requestDelayMs": 350,
    }, state=forced_state))
    report["scenarios"]["D2_watch_changed_regression"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "emittedByOnlyChanges": len(d3_records),
        "changeTypes": [r.get("changeType") for r in d3_records],
        "changedFields": [r.get("changedFields") for r in d3_records],
        "previousStatusGroups": [r.get("previousStatusGroup") for r in d3_records],
        "chargeEvents": count_charge_events(d3_records),
        "counts": d3_summary["counts"],
    }

    # ---- F: clearance mode (v2) — NIKE CONFLICT vs random string CLEAR ----
    t0 = time.time()
    f_records, f_summary, _ = asyncio.run(_run({
        "searchTerms": ["NIKE", "ZXQVK9921TEST"],
        "searchBy": "wordmark",
        "offices": ["USPTO"],
        "clearanceMode": True,
        "includeClearRows": True,
        "maxResultsPerQuery": 5,
        "includeDetails": True,
        "sortBy": "relevance",
        "requestDelayMs": 350,
    }))
    f_summaries = [r for r in f_records if r.get("recordType") == "clearance-summary"]
    f_trademarks = [r for r in f_records if r.get("recordType") == "trademark"]
    report["scenarios"]["F_clearance_mode"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "records": len(f_records),
        "summaryRows": len(f_summaries),
        "trademarkRows": len(f_trademarks),
        "verdicts": [{r["query"]: r["verdict"]} for r in f_summaries],
        "clearanceSummary": [
            {
                "query": r["query"],
                "verdict": r["verdict"],
                "liveMatchesCount": r["liveMatchesCount"],
                "deadMatchesCount": r["deadMatchesCount"],
                "exactMatchesCount": r["exactMatchesCount"],
                "topConflictNames": [c.get("trademarkName") for c in r["topConflicts"]],
                "topConflictSerials": [c.get("serialNumber") for c in r["topConflicts"]],
            }
            for r in f_summaries
        ],
        "summary": f_summary["clearance"],
    }

    # ---- G: free-plan env simulation (v2) ----
    t0 = time.time()
    os.environ["APIFY_IS_AT_HOME"] = "1"
    os.environ["APIFY_USER_IS_PAYING"] = "0"
    try:
        g_records, g_summary, _ = asyncio.run(_run({
            "searchTerms": ["NIKE", "OPENAI"],
            "offices": ["USPTO"],
            "maxResultsPerQuery": 10,
            "freeTierMaxResults": 3,
            "includeDetails": False,
            "requestDelayMs": 350,
        }))
    finally:
        os.environ.pop("APIFY_IS_AT_HOME", None)
        os.environ.pop("APIFY_USER_IS_PAYING", None)
    report["scenarios"]["G_free_plan_cap_env_simulation"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "recordsEmitted": len(g_records),
        "planLimits": g_summary["planLimits"],
        "warnings": g_summary["warnings"],
        "counts": g_summary["counts"],
    }

    # ---- E: EUIPO without credentials ----
    t0 = time.time()
    e_records, e_summary, _ = asyncio.run(_run({
        "searchTerms": ["OPENAI"],
        "offices": ["USPTO", "EUIPO"],
        "maxResultsPerQuery": 1,
        "includeDetails": False,
        "requestDelayMs": 350,
    }))
    report["scenarios"]["E_euipo_without_credentials"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "usptoRecords": len(e_records),
        "euipo": e_summary.get("euipo"),
        "warnings": e_summary.get("warnings"),
    }

    # ---- save deliverables ----
    sample_records = a_records + b_records
    (ROOT / "sample_output.json").write_text(json.dumps(sample_records, ensure_ascii=False, indent=2))
    (ROOT / "sample_clearance_output.json").write_text(json.dumps(f_records, ensure_ascii=False, indent=2))
    (ROOT / "sample_run_summary.json").write_text(json.dumps(a_summary, ensure_ascii=False, indent=2))
    report["finishedAt"] = datetime.now(timezone.utc).isoformat()
    report["sampleOutputRecords"] = len(sample_records)
    report["sampleOutputFile"] = "sample_output.json"
    report["sampleClearanceOutputRecords"] = len(f_records)
    report["sampleClearanceOutputFile"] = "sample_clearance_output.json"
    (ROOT / "validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "scenarios"}, ensure_ascii=False, indent=1))
    for name, sc in report["scenarios"].items():
        print(name, json.dumps({k: v for k, v in sc.items() if k not in ("summary", "completeness")}, ensure_ascii=False)[:400])


if __name__ == "__main__":
    main()
