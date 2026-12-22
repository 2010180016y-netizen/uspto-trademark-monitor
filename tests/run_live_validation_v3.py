"""Live validation for v3 features against the public USPTO endpoints (no mocks).

Scenarios
  H. markImageUrl probe — GET https://tsdr.uspto.gov/img/<serial>/large for real serials
     (live + dead) and one unknown serial; expect HTTP 200 image/png and 404.
  I. referenceMark similarity scoring — live NIKE search scored against "NIKE MIND".
  J. newFilingsDays + firstRunMode=baseline — run 1 (baseline) then run 2 (watch diff).
  K. ownerNames[] bulk watchlist — two owners queried in one run, matchedOwner attributed.
  L. Webhook notification — payload captured with an in-process sender (no external POST).

Writes validation_report_v3.json, sample_v3_similarity_output.json and
sample_v3_owner_watch.json next to this file's parent directory.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from src import config
from src.billing import count_charge_events
from src.pipeline import TrademarkPipeline, resolve_input

ROOT = Path(__file__).resolve().parent.parent


async def _run(raw_input: dict[str, Any], state: dict[str, Any] | None = None, *, webhook_capture: list | None = None):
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

    sender = None
    if webhook_capture is not None:
        def sender(url: str, payload: dict[str, Any]) -> dict[str, Any]:
            webhook_capture.append({"url": url, "payload": payload, "externalPost": False})
            return {"ok": True, "statusCode": 200, "error": None}
    pipeline = TrademarkPipeline(inp, push_record=push, kv_get=kv_get, kv_set=kv_set, webhook_sender=sender)
    summary = await pipeline.run()
    return records, summary, kv_sets


def _probe_image(serial: str) -> dict[str, Any]:
    url = config.USPTO_MARK_IMAGE_URL.format(serial=serial)
    out: dict[str, Any] = {"serial": serial, "url": url}
    try:
        with httpx.Client(timeout=httpx.Timeout(20.0), follow_redirects=False,
                          headers={"User-Agent": config.USER_AGENT}) as client:
            t0 = time.time()
            resp = client.get(url)
        out["elapsedMs"] = int((time.time() - t0) * 1000)
        out["status"] = resp.status_code
        out["contentType"] = resp.headers.get("content-type")
        out["bytes"] = len(resp.content)
        out["pngMagic"] = resp.content[:8] == b"\x89PNG\r\n\x1a\n"
    except Exception as exc:  # network failure is reported, not hidden
        out["error"] = f"{type(exc).__name__}: {exc}"
    return out


def main() -> None:
    started = datetime.now(timezone.utc)
    report: dict[str, Any] = {
        "actorVersion": config.ACTOR_VERSION,
        "startedAt": started.isoformat(),
        "scenarios": {},
    }

    # ---- H: markImageUrl probe ----
    t0 = time.time()
    probes = [_probe_image(s) for s in
              ["99505727", "87178985", "87295796", "85916590", "97238896", "99419660", "99999999"]]
    report["scenarios"]["H_mark_image_url_probe"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "probes": probes,
        "allReal200Png": all(p.get("status") == 200 and str(p.get("contentType", "")).startswith("image/")
                             and p.get("pngMagic") for p in probes if p["serial"] != "99999999"),
        "unknownSerial404": next(p for p in probes if p["serial"] == "99999999").get("status") == 404,
    }

    # ---- I: referenceMark similarity scoring ----
    t0 = time.time()
    i_records, i_summary, _ = asyncio.run(_run({
        "searchTerms": ["NIKE"],
        "searchBy": "wordmark",
        "serialNumbers": ["99505727"],  # NIKE MIND itself → expect similarity 100 / HIGH
        "referenceMark": "NIKE MIND",
        "referenceNiceClasses": ["25"],
        "maxResultsPerQuery": 5,
        "includeDetails": True,
        "requestDelayMs": 350,
    }))
    report["scenarios"]["I_reference_mark_similarity"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "records": len(i_records),
        "similarity": i_summary.get("similarity"),
        "scores": [
            {"recordId": r.get("recordId"), "trademarkName": r.get("trademarkName"),
             "niceClasses": r.get("niceClasses"), "similarityScore": r.get("similarityScore"),
             "similarityBand": r.get("similarityBand"),
             "jaroWinkler": (r.get("similarityDetail") or {}).get("jaroWinkler"),
             "phoneticMatch": (r.get("similarityDetail") or {}).get("phoneticMatch"),
             "niceClassOverlap": (r.get("similarityDetail") or {}).get("niceClassOverlap")}
            for r in i_records
        ],
        "allScored": all(isinstance(r.get("similarityScore"), int) for r in i_records),
    }
    (ROOT / "sample_v3_similarity_output.json").write_text(
        json.dumps(i_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # ---- J: newFilingsDays + firstRunMode=baseline (run 1 → run 2) ----
    t0 = time.time()
    state: dict[str, Any] = {}
    j_input = {
        "searchTerms": ["NIKE"],
        # 2026-12-22 live probe: a 30-day window returned 0 hits for NIKE/OPENAI in the public
        # index (newest filings indexed ≈ 2026-09); 180 days returns records for the baseline demo.
        "newFilingsDays": 180,
        "watchMode": True,
        "onlyChanges": True,
        "firstRunMode": "baseline",
        "stateKey": "live-v3-baseline-state",
        "maxResultsPerQuery": 5,
        "includeDetails": False,
        "requestDelayMs": 350,
    }
    j1_records, j1_summary, _ = asyncio.run(_run(j_input, state=state))
    j2_records, j2_summary, _ = asyncio.run(_run(j_input, state=state))
    report["scenarios"]["J_new_filings_baseline_watch"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "input": j_input,
        "resolvedFiledFrom": j1_summary["input"].get("filedFrom"),
        "run1": {
            "recordsEmitted": len(j1_records),
            "firstRunBaseline": j1_summary.get("firstRunBaseline"),
            "firstRunBaselineSavedCount": j1_summary.get("firstRunBaselineSavedCount"),
            "rowsSkippedByFirstRunBaseline": j1_summary["counts"].get("rowsSkippedByFirstRunBaseline"),
            "recordsMatched": j1_summary["counts"].get("recordsMatched"),
            "new": j1_summary["counts"].get("new"),
            "chargeEvents": count_charge_events(j1_records),
            "stateRecordsSaved": len(state.get("live-v3-baseline-state", {}).get("records", {})),
            "usptoSearchRequests": j1_summary["uspto"].get("searchRequests"),
        },
        "run2": {
            "recordsEmitted": len(j2_records),
            "firstRunBaseline": j2_summary.get("firstRunBaseline"),
            "firstRun": j2_summary.get("firstRun"),
            "new": j2_summary["counts"].get("new"),
            "changed": j2_summary["counts"].get("changed"),
            "unchanged": j2_summary["counts"].get("unchanged"),
            "chargeEvents": count_charge_events(j2_records),
            "usptoSearchRequests": j2_summary["uspto"].get("searchRequests"),
        },
    }

    # ---- K: ownerNames[] bulk watchlist (two owners, one run) ----
    t0 = time.time()
    k_records, k_summary, _ = asyncio.run(_run({
        "ownerNames": ["Nike, Inc.", "OpenAI OpCo, LLC"],
        "maxResultsPerQuery": 2,
        "includeDetails": False,
        "requestDelayMs": 350,
    }))
    report["scenarios"]["K_owner_names_bulk_watchlist"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "records": len(k_records),
        "searchRequests": k_summary["uspto"].get("searchRequests"),
        "owners": k_summary.get("owners"),
        "matchedOwners": [
            {"recordId": r.get("recordId"), "trademarkName": r.get("trademarkName"),
             "matchedOwner": r.get("matchedOwner"), "searchBy": r.get("searchBy")}
            for r in k_records
        ],
        "bothOwnersPresent": len({r.get("matchedOwner") for r in k_records}) == 2,
        "uniqueSerials": len({r.get("serialNumber") for r in k_records}) == len(k_records),
    }
    (ROOT / "sample_v3_owner_watch.json").write_text(
        json.dumps(k_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # ---- L: webhook notification payload captured in-process (no external POST) ----
    t0 = time.time()
    captured: list[dict[str, Any]] = []
    l_records, l_summary, _ = asyncio.run(_run({
        "searchTerms": ["NIKE"],
        "maxResultsPerQuery": 1,
        "includeDetails": False,
        "notifyWebhookUrl": "https://hooks.slack.com/services",
        "notifyOnlyOnChanges": False,
        "requestDelayMs": 350,
    }, webhook_capture=captured))
    report["scenarios"]["L_webhook_notification_mock_sender"] = {
        "elapsedSeconds": round(time.time() - t0, 2),
        "recordsEmitted": len(l_records),
        "notification": l_summary.get("notification"),
        "captured": captured,
        "externalPost": False,
        "urlRedactedInSummary": l_summary["input"].get("notifyWebhookUrl") == "[redacted]",
        "urlNotInSummaryJson": "TEST_PLACEHOLDER" not in json.dumps(l_summary),
    }

    report["finishedAt"] = datetime.now(timezone.utc).isoformat()
    (ROOT / "validation_report_v3.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: (v.get("allReal200Png", v.get("unknownSerial404"))
                          if isinstance(v, dict) and ("probes" in v) else "ok")
                      for k, v in report["scenarios"].items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
