"""Snapshot diffing for scheduled monitoring runs (NEW / CHANGED / UNCHANGED)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from . import config

# Fields that define a record's state for change detection. Deliberately
# excludes time-relative risk flags (e.g. NEW_FILING, RENEWAL_DUE_SOON) so a
# record does not look "changed" merely because a day passed.
SNAPSHOT_FIELDS = [
    "trademarkName",
    "statusGroup",
    "statusCode",
    "statusDetail",
    "statusDescription",
    "registrationNumber",
    "registrationDate",
    "renewalDate",
    "maintenanceDeadlineWithFee",
    "expiryDate",
    "ownerNames",
    "niceClasses",
]


def snapshot_fields(record: dict[str, Any]) -> dict[str, Any]:
    return {field: record.get(field) for field in SNAPSHOT_FIELDS}


def fingerprint(fields: dict[str, Any]) -> str:
    canonical = json.dumps(fields, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:16]


def empty_state() -> dict[str, Any]:
    return {"version": 1, "updatedAt": None, "records": {}}


def diff_records(
    records: list[dict[str, Any]],
    state: dict[str, Any] | None,
    *,
    now: datetime | None = None,
    retention_days: int = config.SNAPSHOT_RETENTION_DAYS,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, int]]:
    """Annotate records with changeType/changedFields and return the merged state."""
    now = now or datetime.now(timezone.utc)
    now_iso = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    state = dict(state or empty_state())
    prev_records: dict[str, Any] = dict(state.get("records") or {})
    merged: dict[str, Any] = dict(prev_records)

    counts = {"new": 0, "changed": 0, "unchanged": 0}
    for record in records:
        key = record.get("snapshotKey") or record.get("recordId")
        fields = snapshot_fields(record)
        fp = fingerprint(fields)
        prev = prev_records.get(key)
        if prev is None:
            change_type = "NEW"
            changed_fields: list[str] = []
            first_seen = now_iso
            counts["new"] += 1
        elif prev.get("fingerprint") != fp:
            change_type = "CHANGED"
            prev_fields = prev.get("fields") or {}
            changed_fields = [f for f in SNAPSHOT_FIELDS if prev_fields.get(f) != fields.get(f)]
            first_seen = prev.get("firstSeenAt") or now_iso
            counts["changed"] += 1
        else:
            change_type = "UNCHANGED"
            changed_fields = []
            first_seen = prev.get("firstSeenAt") or now_iso
            counts["unchanged"] += 1

        record["changeType"] = change_type
        record["changedFields"] = changed_fields
        record["fingerprint"] = fp
        if prev is not None and change_type == "CHANGED":
            record["previousStatusGroup"] = (prev.get("fields") or {}).get("statusGroup")
            record["previousStatusDescription"] = (prev.get("fields") or {}).get("statusDescription")

        merged[key] = {
            "fingerprint": fp,
            "fields": fields,
            "trademarkName": record.get("trademarkName"),
            "office": record.get("office"),
            "firstSeenAt": first_seen,
            "lastSeenAt": now_iso,
        }

    # Prune stale entries and enforce the cap.
    cutoff = now - timedelta(days=retention_days)

    def _is_fresh(entry: dict[str, Any]) -> bool:
        try:
            last = str(entry.get("lastSeenAt") or "")
            return datetime.fromisoformat(last.replace("Z", "+00:00")) >= cutoff
        except ValueError:
            return True

    merged = {k: v for k, v in merged.items() if _is_fresh(v)}
    if len(merged) > config.MAX_STATE_RECORDS:
        ordered = sorted(merged.items(), key=lambda kv: str(kv[1].get("lastSeenAt") or ""), reverse=True)
        merged = dict(ordered[: config.MAX_STATE_RECORDS])

    new_state = {"version": 1, "updatedAt": now_iso, "records": merged}
    return records, new_state, counts
