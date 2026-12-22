import json
from datetime import datetime, timezone
from pathlib import Path

from src.normalize import compute_risk_flags, normalize_euipo, normalize_uspto
from src.snapshot import fingerprint, snapshot_fields

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)


def _load(name):
    return json.loads((FIX / name).read_text())


def _search_source(search_file, serial):
    data = _load(search_file)
    for hit in data["hits"]["hits"]:
        if str(hit["source"].get("id")) == serial:
            return hit["source"]
    raise AssertionError(f"serial {serial} not in {search_file}")


def test_registered_nike_with_detail():
    src = _search_source("uspto_search_nike.json", "99505727")
    detail = _load("uspto_detail_99505727.json")
    rec = normalize_uspto(src, detail, search_term="NIKE", search_by="wordmark", now=NOW)

    assert rec["office"] == "USPTO"
    assert rec["recordId"] == "USPTO:99505727"
    assert rec["trademarkName"] == "NIKE MIND"
    assert rec["statusGroup"] == "REGISTERED"
    assert rec["statusLive"] is True
    assert rec["statusCode"] == "8"
    assert rec["registrationNumber"] == "8427885"
    assert rec["filingDate"] == "2025-11-19"
    assert rec["registrationDate"] == "2026-09-01"
    assert rec["renewalDate"] == "2031-09-01"
    assert rec["maintenanceDeadlineWithoutFee"] == "2032-09-01"
    assert rec["maintenanceDeadlineWithFee"] == "2033-03-01"
    assert rec["ownerNames"] == ["Nike, Inc."]
    assert rec["owners"][0]["legalEntity"] == "CORPORATION"
    assert rec["niceClasses"] == [25]
    assert rec["goodsAndServices"] == ["IC 025: Footwear."]
    assert rec["attorneyName"] == "Jennifer M Reynolds"
    assert rec["attorneyEmail"] == "nike.trademark@nike.com"
    assert rec["detailEnriched"] is True
    assert "REGISTERED_ACTIVE" in rec["riskFlags"]
    assert rec["riskLevel"] == "LOW"
    assert "prosecutionHistory" not in rec  # summary only by default
    assert rec["prosecutionSummary"]["totalEvents"] == len(detail["prosecutionHistory"])
    assert rec["sourceUrl"].startswith("https://tsdr.uspto.gov/#caseNumber=99505727")
    assert rec["disclaimer"].startswith("Public register data")
    assert "USPTO TSDR detail (tsdr-api)" in rec["dataSources"]


def test_registered_without_detail_parses_search_fields():
    src = _search_source("uspto_search_nike.json", "99505727")
    rec = normalize_uspto(src, None, search_term="NIKE", search_by="wordmark", now=NOW)
    assert rec["statusGroup"] == "REGISTERED"
    assert rec["ownerNames"] == ["Nike, Inc."]
    assert rec["owners"][0]["legalEntity"] == "CORPORATION"
    assert rec["niceClasses"] == [25]  # zero-padded "IC 025" must not be read as 02
    assert rec["detailEnriched"] is False
    assert "RENEWAL_OVERDUE" not in rec["riskFlags"]
    assert rec["maintenanceDeadlineWithFee"] is None


def test_abandoned_openai_detail():
    src = _search_source("uspto_search_openai.json", "87178985")
    detail = _load("uspto_detail_87178985.json")
    rec = normalize_uspto(src, detail, search_term="OPENAI", search_by="wordmark", now=NOW)
    assert rec["statusGroup"] == "ABANDONED"
    assert rec["statusLive"] is False
    assert rec["statusCode"] == "10"
    assert "ABANDONED" in rec["riskFlags"]
    assert rec["riskLevel"] == "HIGH"
    assert any(n["code"] == "ABANDONED" for n in rec["riskNotes"])


def test_cancelled_section8_detail():
    src = _search_source("uspto_search_openai.json", "85916590")
    detail = _load("uspto_detail_85916590.json")
    rec = normalize_uspto(src, detail, search_term="OPENAI", search_by="wordmark", now=NOW)
    assert rec["statusGroup"] == "CANCELLED"
    assert rec["statusCode"] == "12"
    assert "CANCELLED" in rec["riskFlags"]
    assert rec["riskLevel"] == "HIGH"


def test_published_for_opposition_with_proceedings():
    src = _search_source("uspto_search_openai.json", "99419660")
    detail = _load("uspto_detail_99419660.json")
    rec = normalize_uspto(src, detail, search_term="OPENAI", search_by="wordmark", now=NOW)
    assert rec["statusGroup"] == "PUBLISHED_FOR_OPPOSITION"
    assert rec["proceedingsCount"] >= 1
    for flag in ("PENDING_APPLICATION", "PUBLISHED_FOR_OPPOSITION", "OPPOSITION_PENDING", "PROCEEDING_PENDING"):
        assert flag in rec["riskFlags"], flag
    assert rec["riskLevel"] == "MEDIUM"
    # proceedings are trimmed (no e-mail arrays / addresses)
    for p in rec["proceedings"]:
        assert set(p) == {"proceedingNumber", "filingDate", "status", "statusDate", "plaintiffs", "defendants", "applicants", "registrants"}


def test_suspended_mark_active_proceedings_only():
    src = _search_source("uspto_search_openai.json", "97238896")
    detail = _load("uspto_detail_97238896.json")
    rec = normalize_uspto(src, detail, search_term="OPENAI", search_by="wordmark", now=NOW)
    total = len(detail["proceedings"])
    active = sum(1 for p in detail["proceedings"] if p.get("status") != "Terminated")
    assert rec["proceedingsTotal"] == total
    assert rec["proceedingsCount"] == active
    assert rec["proceedingsCount"] < total  # Terminated ones are excluded
    assert "SUSPENDED" in rec["riskFlags"]
    assert "OFFICE_ACTION" in rec["riskFlags"]


def test_renewal_date_falls_back_to_deadline_without_fee():
    src = {
        "id": "87295796",
        "wordmark": "NIKE",
        "registrationId": "5275562",
        "filedDate": "2017-04-03T00:00:00",
        "registrationDate": "2018-08-28",
        "statusCode": 700,
        "statusDescription": "REGISTERED",
        "alive": True,
        "registered": True,
        "internationalClass": ["IC 041"],
        "goodsAndServices": ["IC 041: Educational services."],
        "ownerName": ["Nike, Inc. (CORPORATION; Oregon, USA)"],
    }
    detail = _load("uspto_detail_87295796.json")
    assert detail["maintenance"]["earliestDate"] is None
    rec = normalize_uspto(src, detail, now=NOW)
    assert rec["statusGroup"] == "REGISTERED"
    assert rec["renewalDate"] == "2027-08-30"
    assert rec["nextFormToFile"] == 89
    assert rec["maintenanceDeadlineWithFee"] == "2028-02-29"
    assert rec["proceedingsCount"] >= 1
    assert rec["proceedingsTotal"] > rec["proceedingsCount"]


def test_prosecution_history_included_when_requested():
    src = _search_source("uspto_search_nike.json", "99505727")
    detail = _load("uspto_detail_99505727.json")
    rec = normalize_uspto(src, detail, include_history=True, now=NOW)
    assert isinstance(rec["prosecutionHistory"], list)
    first = rec["prosecutionHistory"][0]
    assert set(first) == {"date", "description"}
    assert detail["prosecutionHistory"][0]["historyDescription"] == first["description"]


def test_risk_flag_windows():
    base = {
        "office": "USPTO",
        "statusGroup": "REGISTERED",
        "statusLive": True,
        "statusDetail": "LIVE/REGISTRATION/Issued and Active",
        "statusDescription": "Registered",
        "filingDate": "2015-01-01",
        "renewalDate": None,
        "maintenanceDeadlineWithFee": None,
        "expiryDate": None,
        "sourceFlags": {},
        "niceClasses": [25],
        "proceedingsCount": 0,
    }
    soon = dict(base, renewalDate="2027-01-15")  # 24 days ahead
    flags, notes, level = compute_risk_flags(soon, NOW)
    assert "RENEWAL_DUE_SOON" in flags and level == "MEDIUM"
    assert any(n["code"] == "RENEWAL_DUE_SOON" and n["date"] == "2027-01-15" for n in notes)

    far = dict(base, renewalDate="2028-06-01")
    flags, _, _ = compute_risk_flags(far, NOW)
    assert "RENEWAL_DUE_SOON" not in flags

    overdue = dict(base, renewalDate="2026-01-01", maintenanceDeadlineWithFee="2026-06-01")
    flags, _, level = compute_risk_flags(overdue, NOW)
    assert "RENEWAL_OVERDUE" in flags and "MAINTENANCE_OVERDUE" in flags and level == "MEDIUM"

    new = dict(base, statusGroup="PENDING", statusLive=True, filingDate="2026-12-01", renewalDate=None)
    flags, _, _ = compute_risk_flags(new, NOW)
    assert "NEW_FILING" in flags and "PENDING_APPLICATION" in flags

    eu = dict(base, office="EUIPO", expiryDate="2027-01-31", renewalDate=None, renewalStatus="RENEWAL_PERIOD_OPEN",
              oppositionWindowOpen=True, oppositionPeriodEndDate="2027-01-01")
    flags, _, _ = compute_risk_flags(eu, NOW)
    assert {"EXPIRY_SOON", "RENEWAL_PERIOD_OPEN", "OPPOSITION_WINDOW_OPEN"} <= set(flags)


def test_euipo_normalization_with_detail():
    payload = _load("euipo_search_openai.json")
    item = payload["trademarks"][0]
    detail = _load("euipo_detail_018692868.json")
    rec = normalize_euipo(item, detail, search_term="OPENAI", search_by="wordmark", now=NOW)
    assert rec["office"] == "EUIPO"
    assert rec["recordId"] == "EUIPO:018692868"
    assert rec["trademarkName"] == "OPENAI"
    assert rec["statusGroup"] == "REGISTERED"
    assert rec["statusLive"] is True
    assert rec["statusCode"] == "REGISTERED"
    assert rec["applicationNumber"] == "018692868"
    assert rec["registrationNumber"] == "018692868"
    assert rec["filingDate"] == "2023-05-04"
    assert rec["registrationDate"] == "2024-01-10"
    assert rec["expiryDate"] == "2033-05-04"
    assert rec["publicationDate"] == "2024-03-01"
    assert rec["ownerNames"] == ["OpenAI OpCo, LLC"]
    assert rec["niceClasses"] == [9, 42]
    assert rec["goodsAndServices"] == ["Software for artificial intelligence", "Providing online non-downloadable software"]
    assert rec["goodsAndServicesByClass"][0]["classNumber"] == 9
    assert rec["oppositionWindowOpen"] is False
    assert rec["oppositionPeriodEndDate"] == "2024-06-01"
    assert "REGISTERED_ACTIVE" in rec["riskFlags"] and "MULTI_CLASS" in rec["riskFlags"]
    assert rec["prosecutionSummary"]["totalEvents"] == 2
    assert rec["sourceUrl"] == "https://euipo.europa.eu/eSearch/#details/trademarks/018692868"


def test_euipo_normalization_search_item_only():
    payload = _load("euipo_search_openai.json")
    item = payload["trademarks"][1]
    rec = normalize_euipo(item, None, search_term="OPENAI", search_by="wordmark", now=NOW)
    assert rec["statusGroup"] == "PENDING"
    assert rec["statusLive"] is True
    assert "PENDING_APPLICATION" in rec["riskFlags"]
    assert rec["detailEnriched"] is False
    assert rec["goodsAndServices"] == []


def test_fingerprint_ignores_time_relative_flags():
    src = _search_source("uspto_search_nike.json", "99505727")
    detail = _load("uspto_detail_99505727.json")
    rec = normalize_uspto(src, detail, now=NOW)
    rec["riskFlags"] = ["NEW_FILING", "RENEWAL_DUE_SOON"]
    fp1 = fingerprint(snapshot_fields(rec))
    rec["riskFlags"] = []
    rec["scrapedAt"] = "2030-01-01T00:00:00Z"
    fp2 = fingerprint(snapshot_fields(rec))
    assert fp1 == fp2
    rec["statusDescription"] = "Something changed"
    assert fingerprint(snapshot_fields(rec)) != fp1
