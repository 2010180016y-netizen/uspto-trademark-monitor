from datetime import datetime, timedelta, timezone

from src.snapshot import diff_records, empty_state, fingerprint, snapshot_fields

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _record(serial="1", **overrides):
    rec = {
        "office": "USPTO",
        "recordId": f"USPTO:{serial}",
        "snapshotKey": f"USPTO:{serial}",
        "trademarkName": "ACME",
        "statusGroup": "PENDING",
        "statusCode": "2",
        "statusDetail": "LIVE/APPLICATION/Under Examination",
        "statusDescription": "Under examination",
        "registrationNumber": None,
        "registrationDate": None,
        "renewalDate": None,
        "maintenanceDeadlineWithFee": None,
        "expiryDate": None,
        "ownerNames": ["Acme Corp"],
        "niceClasses": [9],
        "riskFlags": ["PENDING_APPLICATION"],
    }
    rec.update(overrides)
    return rec


def test_new_then_unchanged_then_changed():
    state = empty_state()
    records = [_record("1")]
    out, state, counts = diff_records(records, state, now=NOW)
    assert out[0]["changeType"] == "NEW" and out[0]["changedFields"] == []
    assert counts == {"new": 1, "changed": 0, "unchanged": 0}

    records2 = [_record("1")]
    out2, state2, counts2 = diff_records(records2, state, now=NOW + timedelta(days=1))
    assert out2[0]["changeType"] == "UNCHANGED"
    assert counts2 == {"new": 0, "changed": 0, "unchanged": 1}
    assert state2["records"]["USPTO:1"]["firstSeenAt"] == "2026-12-22T09:00:00Z"

    records3 = [_record("1", statusGroup="REGISTERED", statusCode="8", statusDescription="Registered",
                        registrationNumber="1234567", registrationDate="2026-12-23")]
    out3, state3, counts3 = diff_records(records3, state2, now=NOW + timedelta(days=2))
    rec = out3[0]
    assert rec["changeType"] == "CHANGED"
    assert set(rec["changedFields"]) == {"statusGroup", "statusCode", "statusDescription", "registrationNumber", "registrationDate"}
    assert rec["previousStatusGroup"] == "PENDING"
    assert counts3 == {"new": 0, "changed": 1, "unchanged": 0}
    assert rec["fingerprint"] == fingerprint(snapshot_fields(rec))


def test_new_record_added_and_old_entries_retained():
    state = empty_state()
    _, state, _ = diff_records([_record("1")], state, now=NOW)
    out, state2, counts = diff_records([_record("1"), _record("2", trademarkName="BETA")], state, now=NOW)
    assert [r["changeType"] for r in out] == ["UNCHANGED", "NEW"]
    assert counts == {"new": 1, "changed": 0, "unchanged": 1}
    assert set(state2["records"]) == {"USPTO:1", "USPTO:2"}


def test_stale_entries_pruned():
    state = empty_state()
    _, state, _ = diff_records([_record("1")], state, now=NOW)
    _, state2, _ = diff_records([], state, now=NOW + timedelta(days=120))
    assert "USPTO:1" not in state2["records"]
    assert state2["records"] == {}
    assert state2["updatedAt"].startswith("2027-04-")


def test_risk_flag_changes_do_not_mark_record_changed():
    state = empty_state()
    _, state, _ = diff_records([_record("1", riskFlags=[])], state, now=NOW)
    out, _, counts = diff_records([_record("1", riskFlags=["NEW_FILING"])], state, now=NOW)
    assert out[0]["changeType"] == "UNCHANGED"
    assert counts["changed"] == 0
