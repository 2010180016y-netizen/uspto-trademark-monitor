"""Normalisation of USPTO and EUIPO trademark records + data-driven risk flags."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import config

# --------------------------------------------------------------------------- #
# Status vocabulary
# --------------------------------------------------------------------------- #
DEAD_STATUS_GROUPS = {
    "ABANDONED",
    "CANCELLED",
    "EXPIRED",
    "WITHDRAWN",
    "REFUSED",
    "SURRENDERED",
    "REMOVED_FROM_REGISTER",
}
PENDING_STATUS_GROUPS = {"PENDING", "PUBLISHED_FOR_OPPOSITION", "OPPOSED", "APPEALED", "CANCELLATION_PENDING"}
ALL_STATUS_GROUPS = sorted(DEAD_STATUS_GROUPS | PENDING_STATUS_GROUPS | {"REGISTERED", "DEAD_OTHER"})

EUIPO_STATUS_GROUP = {
    "REGISTERED": "REGISTERED",
    "RECEIVED": "PENDING",
    "UNDER_EXAMINATION": "PENDING",
    "APPLICATION_PUBLISHED": "PUBLISHED_FOR_OPPOSITION",
    "REGISTRATION_PENDING": "PENDING",
    "ACCEPTANCE_PENDING": "PENDING",
    "ACCEPTED": "PENDING",
    "START_OF_OPPOSITION_PERIOD": "PUBLISHED_FOR_OPPOSITION",
    "APPEALABLE": "PENDING",
    "OPPOSITION_PENDING": "OPPOSED",
    "APPEALED": "APPEALED",
    "CANCELLATION_PENDING": "CANCELLATION_PENDING",
    "WITHDRAWN": "WITHDRAWN",
    "REFUSED": "REFUSED",
    "CANCELLED": "CANCELLED",
    "SURRENDERED": "SURRENDERED",
    "EXPIRED": "EXPIRED",
    "REMOVED_FROM_REGISTER": "REMOVED_FROM_REGISTER",
}

_OFFICE_ACTION_RE = re.compile(r"(OFFICE ACTION|NON[- ]FINAL ACTION|FINAL ACTION)", re.I)
_SUSPENSION_RE = re.compile(r"SUSPEND", re.I)
_INACTIVE_PROCEEDING = {"terminated", "closed", "dismissed", "decided", "abandoned", "withdrawn"}


def _proceeding_is_active(proceeding: dict[str, Any]) -> bool:
    return str(proceeding.get("status") or "").strip().lower() not in _INACTIVE_PROCEEDING


def _date_ordinal(value: Any) -> int | None:
    parsed = parse_date(value)
    return parsed.toordinal() if parsed else None


def _trim_proceeding(p: dict[str, Any]) -> dict[str, Any]:
    def names(key: str) -> list[str]:
        return [str(x.get("name")) for x in (p.get(key) or []) if isinstance(x, dict) and x.get("name")]

    return {
        "proceedingNumber": p.get("proceedingNumber"),
        "filingDate": date_iso(p.get("filingDate")),
        "status": p.get("status"),
        "statusDate": date_iso(p.get("statusDate")),
        "plaintiffs": names("plaintiffs"),
        "defendants": names("defendants"),
        "applicants": names("applicants"),
        "registrants": names("registrants"),
    }


# --------------------------------------------------------------------------- #
# Date helpers
# --------------------------------------------------------------------------- #
def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_date(value: Any) -> date | None:
    """Parse USPTO ISO strings, EUIPO epoch-milliseconds and plain dates into a date."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            seconds = float(value) / 1000.0 if abs(float(value)) > 1e11 else float(value)
            return datetime.fromtimestamp(seconds, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return parse_date(int(text))
    # ISO date or ISO datetime
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def date_iso(value: Any) -> str | None:
    parsed = parse_date(value)
    return parsed.isoformat() if parsed else None


def _days_until(target: date | None, today: date) -> int | None:
    if target is None:
        return None
    return (target - today).days


# --------------------------------------------------------------------------- #
# Status normalisation — USPTO
# --------------------------------------------------------------------------- #
def uspto_status_group(
    *,
    live: bool | None,
    registered: bool | None,
    status_detail: str | None,
    status_description: str | None,
    proceedings_count: int = 0,
) -> str:
    text = f"{status_detail or ''} {status_description or ''}".upper()
    if "ABANDON" in text:
        return "ABANDONED"
    if "CANCELL" in text or "CANCELED" in text:
        return "CANCELLED"
    if "EXPIRED" in text:
        return "EXPIRED"
    if "SURRENDER" in text:
        return "SURRENDERED"
    if live is True:
        if registered:
            return "REGISTERED"
        if "PUBLISHED FOR OPPOSITION" in text:
            return "PUBLISHED_FOR_OPPOSITION"
        if proceedings_count > 0 or "OPPOSITION" in text:
            return "OPPOSED"
        return "PENDING"
    if live is False:
        return "DEAD_OTHER"
    # Unknown liveness: infer from wording
    if "REGISTERED" in text or "REGISTRATION/Issued".upper() in text:
        return "REGISTERED"
    return "DEAD_OTHER"


# --------------------------------------------------------------------------- #
# Risk flags
# --------------------------------------------------------------------------- #
def compute_risk_flags(record: dict[str, Any], now: datetime | None = None) -> tuple[list[str], list[dict[str, Any]], str]:
    """Derive transparent, date-aware risk flags from confirmed register data only.

    Returns (flags, notes, level). Every flag has a human-readable note with the
    date or field it came from.
    """
    now = now or utc_now()
    today = now.date()
    flags: list[str] = []
    notes: list[dict[str, Any]] = []

    def add(code: str, reason: str, date_value: str | None = None) -> None:
        if code in flags:
            return
        flags.append(code)
        note: dict[str, Any] = {"code": code, "reason": reason}
        if date_value:
            note["date"] = date_value
        notes.append(note)

    group = record.get("statusGroup")
    text = f"{record.get('statusDetail') or ''} {record.get('statusDescription') or ''}".upper()
    live = record.get("statusLive")

    # --- life-cycle -------------------------------------------------------
    if group in DEAD_STATUS_GROUPS:
        add(str(group), record.get("statusDescription") or f"Status group {group}")
    elif group == "DEAD_OTHER":
        add("DEAD", record.get("statusDescription") or "Mark is not live")
    elif group == "REGISTERED":
        add("REGISTERED_ACTIVE", "Registered and active")
    elif group in ("PENDING", "PUBLISHED_FOR_OPPOSITION"):
        add("PENDING_APPLICATION", record.get("statusDetail") or record.get("statusDescription") or "Application pending")
    if group == "PUBLISHED_FOR_OPPOSITION" or "PUBLISHED FOR OPPOSITION" in text:
        add("PUBLISHED_FOR_OPPOSITION", "Published for opposition")
    if group == "OPPOSED" or "OPPOSITION" in text:
        add("OPPOSITION_PENDING", record.get("statusDescription") or "Opposition mentioned in status")
    if group == "APPEALED":
        add("APPEAL_PENDING", record.get("statusDescription") or "Appeal pending")
    if group == "CANCELLATION_PENDING":
        add("CANCELLATION_PENDING", record.get("statusDescription") or "Cancellation proceeding pending")
    if "SUSPEND" in text:
        add("SUSPENDED", record.get("statusDescription") or "Application suspended")
    if _OFFICE_ACTION_RE.search(text):
        add("OFFICE_ACTION", record.get("statusDescription") or "Office action mentioned in status")

    # --- prosecution history (USPTO detail) -------------------------------
    summary = record.get("prosecutionSummary") or {}
    last_event = str(summary.get("lastEvent") or "")
    last_event_date = parse_date(summary.get("lastEventDate"))
    if last_event:
        recent = last_event_date is not None and 0 <= (today - last_event_date).days <= config.OFFICE_ACTION_RECENT_DAYS
        if recent and _OFFICE_ACTION_RE.search(last_event):
            add(
                "OFFICE_ACTION",
                f"Latest file event: {last_event}",
                last_event_date.isoformat() if last_event_date else None,
            )
        if recent and _SUSPENSION_RE.search(last_event):
            add("SUSPENDED", f"Latest file event: {last_event}", last_event_date.isoformat() if last_event_date else None)
        if _OFFICE_ACTION_RE.search(last_event) is None and "NOTICE OF ALLOWANCE" in last_event.upper():
            add("NOTICE_OF_ALLOWANCE", f"Latest file event: {last_event}", last_event_date.isoformat() if last_event_date else None)
        if "STATEMENT OF USE" in last_event.upper():
            add("STATEMENT_OF_USE", f"Latest file event: {last_event}", last_event_date.isoformat() if last_event_date else None)

    # --- procedural fields -------------------------------------------------
    maintenance = record.get("maintenance") or {}
    if maintenance.get("responseToOfficeActionIsDue"):
        add("RESPONSE_DUE", "USPTO maintenance data flags a response to an office action as due")
    proceedings_count = int(record.get("proceedingsCount") or 0)
    if proceedings_count > 0:
        add("PROCEEDING_PENDING", f"{proceedings_count} active TTAB/proceeding record(s) on file")

    # --- deadlines ---------------------------------------------------------
    if live is not False:
        renewal_days = _days_until(parse_date(record.get("renewalDate")), today)
        if renewal_days is not None:
            if 0 <= renewal_days <= config.RENEWAL_SOON_DAYS:
                add(
                    "RENEWAL_DUE_SOON",
                    f"Next maintenance/renewal date in {renewal_days} day(s)",
                    record.get("renewalDate"),
                )
            elif renewal_days < 0:
                add("RENEWAL_OVERDUE", f"Maintenance/renewal date passed {abs(renewal_days)} day(s) ago", record.get("renewalDate"))
        hard_deadline = parse_date(record.get("maintenanceDeadlineWithFee"))
        if hard_deadline is not None and (hard_deadline - today).days < 0:
            add("MAINTENANCE_OVERDUE", "Sur-reply/maintenance deadline with fee has passed", hard_deadline.isoformat())

        expiry_days = _days_until(parse_date(record.get("expiryDate")), today)
        if expiry_days is not None and 0 <= expiry_days <= config.EXPIRY_SOON_DAYS:
            add("EXPIRY_SOON", f"Expiry date in {expiry_days} day(s)", record.get("expiryDate"))

    filed = parse_date(record.get("filingDate"))
    if filed is not None and 0 <= (today - filed).days <= config.NEW_FILING_DAYS:
        add("NEW_FILING", f"Filed {((today - filed).days)} day(s) ago", filed.isoformat())

    # --- register flags ----------------------------------------------------
    sflags = record.get("sourceFlags") or {}
    if sflags.get("section8"):
        add("SECTION_8_FILED", "USPTO record shows a Section 8 declaration entry")
    if sflags.get("section15"):
        add("SECTION_15_FILED", "USPTO record shows a Section 15 declaration entry")
    if sflags.get("section12c"):
        add("SECTION_12C_CLAIMED", "USPTO record shows a Section 12(c) claim")
    if sflags.get("assignmentRecorded"):
        add("ASSIGNMENT_RECORDED", "USPTO record shows a recorded assignment")
    if record.get("office") == "EUIPO":
        if record.get("renewalStatus") == "RENEWAL_PERIOD_OPEN":
            add("RENEWAL_PERIOD_OPEN", "EUIPO renewal period is open")
        if record.get("oppositionWindowOpen"):
            add("OPPOSITION_WINDOW_OPEN", "EUIPO opposition period is open", record.get("oppositionPeriodEndDate"))
    if record.get("internationalId") or record.get("internationalRegistrationNumber"):
        add("MADRID_PROTOCOL", "International (Madrid) registration linked")
    if len(record.get("niceClasses") or []) > 1:
        add("MULTI_CLASS", f"{len(record.get('niceClasses') or [])} Nice classes")

    # --- level -------------------------------------------------------------
    high = DEAD_STATUS_GROUPS | {"DEAD"}
    medium = {
        "RENEWAL_DUE_SOON",
        "EXPIRY_SOON",
        "RESPONSE_DUE",
        "OPPOSITION_PENDING",
        "TTAB_PROCEEDING",
        "PROCEEDING_PENDING",
        "OFFICE_ACTION",
        "SUSPENDED",
        "OPPOSITION_WINDOW_OPEN",
        "PUBLISHED_FOR_OPPOSITION",
        "RENEWAL_OVERDUE",
        "MAINTENANCE_OVERDUE",
        "CANCELLATION_PENDING",
        "APPEAL_PENDING",
    }
    if any(f in high for f in flags):
        level = "HIGH"
    elif any(f in medium for f in flags):
        level = "MEDIUM"
    elif flags:
        level = "LOW"
    else:
        level = "NONE"
    return flags, notes, level


# --------------------------------------------------------------------------- #
# USPTO normalisation
# --------------------------------------------------------------------------- #
def _clean_owner_name(raw: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(raw or "")).strip()


def _parse_owner_text(raw: str) -> dict[str, Any]:
    text = str(raw or "").strip()
    name = _clean_owner_name(text)
    entity = None
    match = re.search(r"\(([^)]*)\)", text)
    if match:
        entity = match.group(1).split(";")[0].strip() or None
    return {"name": name, "legalEntity": entity, "raw": text}


def _address_from_detail(ip_info: dict[str, Any]) -> dict[str, Any] | None:
    addresses = ((ip_info or {}).get("contactAddress") or {}).get("mailingAddresses") or []
    if not addresses:
        return None
    a = addresses[0] or {}
    return {
        "street": " ".join(x for x in [a.get("streetLineOne"), a.get("streetLineTwo")] if x) or None,
        "city": a.get("cityName"),
        "region": a.get("geographicRegionName"),
        "postalCode": a.get("postalCode"),
        "country": a.get("countryName"),
    }


def _split_class_from_gs(text: str) -> int | None:
    m = re.match(r"\s*IC\s*0*(\d{1,2})\b", str(text or ""))
    return int(m.group(1)) if m else None


def _prosecution_summary(history: list[dict[str, Any]]) -> dict[str, Any]:
    if not history:
        return {}
    dates = [parse_date(h.get("historyDate")) for h in history]
    dated = [(d, h) for d, h in zip(dates, history) if d is not None]
    dated.sort(key=lambda x: x[0], reverse=True)
    office_action = [h for h in history if _OFFICE_ACTION_RE.search(str(h.get("historyDescription") or ""))]
    suspensions = [h for h in history if _SUSPENSION_RE.search(str(h.get("historyDescription") or ""))]
    last = dated[0][1] if dated else history[0]
    return {
        "totalEvents": len(history),
        "lastEvent": last.get("historyDescription"),
        "lastEventDate": date_iso(last.get("historyDate")),
        "officeActionEvents": len(office_action),
        "suspensionEvents": len(suspensions),
    }


def normalize_uspto(
    source: dict[str, Any],
    detail: dict[str, Any] | None = None,
    *,
    search_term: str | None = None,
    search_by: str | None = None,
    matched_owner: str | None = None,
    include_history: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or utc_now()
    meta = (detail or {}).get("metadata") or {}
    tm5 = meta.get("tm5Status") or {}
    mark_details = meta.get("markDetails") or {}

    serial = str(source.get("id") or meta.get("serialNumber") or "").strip()
    registration_number = source.get("registrationId") or meta.get("registrationNumber") or None
    registration_number = str(registration_number) if registration_number else None

    name = source.get("wordmark") or meta.get("wordmark") or ""
    alive = source.get("alive")
    if alive is None and tm5.get("tm5LiveDead"):
        alive = str(tm5.get("tm5LiveDead")).upper() == "LIVE"
    registered = source.get("registered")
    if registered is None and tm5.get("tm5StatusDescriptor"):
        registered = "REGISTRATION" in str(tm5.get("tm5StatusDescriptor")).upper()

    status_detail = tm5.get("tm5StatusDescriptor") or None
    status_description = tm5.get("tm5StatusDescription") or source.get("statusDescription") or None
    status_code = tm5.get("tm5StatusCode") or (str(source.get("statusCode")) if source.get("statusCode") is not None else None)

    # owners
    owners: list[dict[str, Any]] = []
    if meta.get("owners"):
        for owner in meta.get("owners") or []:
            info = owner.get("ipInfo") or {}
            owners.append(
                {
                    "name": info.get("name"),
                    "legalEntity": info.get("legalEntityStatementTx"),
                    "address": _address_from_detail(info),
                    "citizenship": ((info.get("citizenship") or {}).get("countryName")),
                }
            )
    elif source.get("ownerName"):
        for raw in source.get("ownerName") or []:
            parsed = _parse_owner_text(raw)
            owners.append(
                {
                    "name": parsed["name"],
                    "legalEntity": parsed["legalEntity"],
                    "address": None,
                    "rawText": source.get("ownerFullText") or None,
                }
            )
    owner_names = [o["name"] for o in owners if o.get("name")]

    # attorney
    attorney_name = source.get("attorney") if isinstance(source.get("attorney"), str) else None
    attorney_email = None
    if meta.get("attorney"):
        att_info = (meta.get("attorney") or {}).get("ipInfo") or {}
        if att_info.get("name"):
            attorney_name = att_info.get("name")
        electronic = ((att_info.get("contactAddress") or {}).get("electronicAddresses"))
        if isinstance(electronic, str) and electronic.strip():
            attorney_email = electronic.strip()
        elif isinstance(electronic, list) and electronic:
            attorney_email = electronic[0]
    if not attorney_name and meta.get("tmAttorney"):
        attorney_name = meta.get("tmAttorney")

    # classes & goods/services
    nice_classes: list[int] = []
    gs_by_class: list[dict[str, Any]] = []
    if meta.get("classes"):
        for cls in meta.get("classes") or []:
            num_raw = str(cls.get("classNumber") or "").strip()
            num = int(num_raw) if num_raw.isdigit() else None
            if num is not None and num not in nice_classes:
                nice_classes.append(num)
            gs_by_class.append(
                {
                    "classNumber": num,
                    "goodsAndServices": cls.get("goodsAndServices"),
                    "firstUseAnywhereDate": _ymd(cls.get("firstUseAnywhereDate")),
                    "firstUseInCommerceDate": _ymd(cls.get("firstUseInCommerceDate")),
                }
            )
    else:
        for token in source.get("internationalClass") or []:
            m = re.search(r"(\d{1,3})", str(token))
            if m:
                num = int(m.group(1))
                if num not in nice_classes and 1 <= num <= 45:
                    nice_classes.append(num)
        for gs in source.get("goodsAndServices") or []:
            gs_by_class.append(
                {
                    "classNumber": _split_class_from_gs(gs),
                    "goodsAndServices": gs,
                    "firstUseAnywhereDate": date_iso(source.get("firstUseAnyDate")),
                    "firstUseInCommerceDate": date_iso(source.get("firstUseCommerceDate")),
                }
            )

    maintenance = (detail or {}).get("maintenance") or None
    deadline_no_fee = date_iso((maintenance or {}).get("latestDateWithoutFee"))
    deadline_with_fee = date_iso((maintenance or {}).get("latestDateWithFee"))
    next_maintenance = (
        date_iso((maintenance or {}).get("earliestDate"))
        or deadline_no_fee
        or date_iso(source.get("renewalDate"))
    )

    prosecution_history = (detail or {}).get("prosecutionHistory") or []
    summary = _prosecution_summary(prosecution_history)
    proceedings_all = (detail or {}).get("proceedings") or []
    proceedings_active = [p for p in proceedings_all if _proceeding_is_active(p)]
    proceedings_sorted = sorted(
        proceedings_active or proceedings_all,
        key=lambda p: (0 if _proceeding_is_active(p) else 1, -(_date_ordinal(p.get("filingDate")) or 0)),
    )
    proceedings = [_trim_proceeding(p) for p in proceedings_sorted[:5]]
    proceedings_count = len(proceedings_active)

    source_flags = {
        "section8": bool(
            source.get("applicationFormSection8Full6Year")
            or source.get("applicationFormSection8Partial10Year")
            or source.get("applicationFormSection8Full10Year")
        ),
        "section15": bool(source.get("applicationFormSection15")),
        "section12c": bool(source.get("applicationFormSection12C")),
        "assignmentRecorded": bool(source.get("assignmentRecorded")),
    }

    status_group = uspto_status_group(
        live=alive,
        registered=registered,
        status_detail=status_detail,
        status_description=status_description,
        proceedings_count=len(proceedings),
    )

    record: dict[str, Any] = {
        "recordType": "trademark",
        "office": "USPTO",
        "recordId": f"USPTO:{serial}",
        "snapshotKey": f"USPTO:{serial}",
        "trademarkName": name,
        "statusGroup": status_group,
        "statusLive": None if alive is None else bool(alive),
        "statusCode": status_code,
        "statusDetail": status_detail,
        "statusDescription": status_description,
        "serialNumber": serial,
        "applicationNumber": serial,
        "registrationNumber": registration_number,
        "filingDate": date_iso(source.get("filedDate") or meta.get("filingDate")),
        "registrationDate": date_iso(source.get("registrationDate") or meta.get("registrationDate")),
        "publicationDate": date_iso(source.get("publishForOppositionDate") or meta.get("publicationDate")),
        "priorityDate": date_iso(source.get("priorityDate")),
        "statusDate": date_iso(meta.get("statusDate")),
        "renewalDate": next_maintenance,
        "nextFormToFile": (maintenance or {}).get("nextFormToFile"),
        "maintenanceDeadlineWithoutFee": deadline_no_fee,
        "maintenanceDeadlineWithFee": deadline_with_fee,
        "expiryDate": None,
        "ownerNames": owner_names,
        "owners": owners,
        "attorneyName": attorney_name,
        "attorneyEmail": attorney_email,
        "niceClasses": sorted(nice_classes),
        "goodsAndServices": [g.get("goodsAndServices") for g in gs_by_class if g.get("goodsAndServices")],
        "goodsAndServicesByClass": gs_by_class,
        "markType": source.get("markType") or mark_details.get("markType") or None,
        "markDescription": " ".join(source.get("markDescription") or mark_details.get("markDescription") or []) or None,
        "designCodes": mark_details.get("designCodeDescription") or source.get("designCodeDescription") or None,
        "filingBasis": ((meta.get("tmFilingBasis") or {}).get("current") or source.get("currentBasis") or None),
        "drawingCodeDescription": source.get("drawingCodeDescription"),
        "standardCharacterClaim": source.get("standardCharacterClaim"),
        "markDisclaimer": source.get("disclaimer"),
        "firstUseAnywhereDate": date_iso(source.get("firstUseAnyDate")),
        "firstUseInCommerceDate": date_iso(source.get("firstUseCommerceDate")),
        "usClass": source.get("usClass") or None,
        "prosecutionSummary": summary or None,
        "proceedingsCount": proceedings_count,
        "proceedingsTotal": len(proceedings_all),
        "proceedings": proceedings or None,
        "maintenance": maintenance,
        "sourceFlags": source_flags,
        "internationalId": source.get("internationalId") or meta.get("internationalRegistrationNumber") or None,
        "detailEnriched": detail is not None,
        "sourceUrl": config.USPTO_CASE_URL.format(serial=serial),
        "uiUrl": config.USPTO_UI_URL.format(serial=serial),
        # v3: keyless public TSDR mark drawing image (verified 2026-12-22: HTTP 200
        # image/png; 404 when USPTO publishes no image for the serial).
        "markImageUrl": config.USPTO_MARK_IMAGE_URL.format(serial=serial) if serial else None,
        "dataSources": ["USPTO Trademark Search (tmsearch.uspto.gov)"]
        + (["USPTO TSDR detail (tsdr-api)"] if detail is not None else []),
        "searchTerm": search_term,
        "searchBy": search_by,
        "matchedOwner": matched_owner,
        "scrapedAt": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "disclaimer": config.DISCLAIMER,
    }
    if include_history and prosecution_history:
        record["prosecutionHistory"] = [
            {
                "date": date_iso(h.get("historyDate")),
                "description": h.get("historyDescription"),
            }
            for h in prosecution_history
        ]
    flags, notes, level = compute_risk_flags(record, now)
    record["riskFlags"] = flags
    record["riskNotes"] = notes
    record["riskLevel"] = level
    return record


def _ymd(part: dict[str, Any] | None) -> str | None:
    if not part:
        return None
    y, m, d = part.get("year"), part.get("month"), part.get("day")
    if not (y and m and d):
        return None
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# EUIPO normalisation
# --------------------------------------------------------------------------- #
def _euipo_gs_text(item: dict[str, Any]) -> str | None:
    descs = item.get("description") or []
    for d in descs:
        if str(d.get("language") or "").upper() == "EN":
            terms = d.get("terms") or []
            return "; ".join(str(t) for t in terms) if terms else None
    if descs:
        terms = descs[0].get("terms") or []
        return "; ".join(str(t) for t in terms) if terms else None
    return None


def normalize_euipo(
    item: dict[str, Any],
    detail: dict[str, Any] | None = None,
    *,
    search_term: str | None = None,
    search_by: str | None = None,
    matched_owner: str | None = None,
    include_history: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or utc_now()
    src = detail if detail is not None else item
    app_number = str(src.get("applicationNumber") or item.get("applicationNumber") or "").strip()
    verbal = ((src.get("wordMarkSpecification") or {}).get("verbalElement")
              or (item.get("wordMarkSpecification") or {}).get("verbalElement") or None)
    raw_status = str(src.get("status") or item.get("status") or "").upper() or None
    group = EUIPO_STATUS_GROUP.get(raw_status or "", "DEAD_OTHER" if raw_status else "PENDING")
    live = group not in DEAD_STATUS_GROUPS

    applicants = src.get("applicants") or item.get("applicants") or []
    owner_names = [str(a.get("name")).strip() for a in applicants if a.get("name")]
    representatives = src.get("representatives") or item.get("representatives") or []
    rep_names = [str(r.get("name")).strip() for r in representatives if r.get("name")]

    nice_classes_raw = src.get("niceClasses") or item.get("niceClasses") or []
    nice_classes: list[int] = []
    for c in nice_classes_raw:
        try:
            num = int(c)
            if 1 <= num <= 45 and num not in nice_classes:
                nice_classes.append(num)
        except (TypeError, ValueError):
            continue

    gs_by_class: list[dict[str, Any]] = []
    for entry in src.get("goodsAndServices") or []:
        cls_num = entry.get("classNumber")
        gs_by_class.append({"classNumber": cls_num, "goodsAndServices": _euipo_gs_text(entry)})
    gs_texts = [g["goodsAndServices"] for g in gs_by_class if g.get("goodsAndServices")]

    publications = src.get("publications") or []
    pub_date = None
    if src.get("publicationDate"):
        pub_date = date_iso(src.get("publicationDate"))
    elif publications:
        dates = [parse_date(p.get("publicationDate") or p.get("date")) for p in publications if (p.get("publicationDate") or p.get("date"))]
        dates = [d for d in dates if d]
        if dates:
            pub_date = max(dates).isoformat()

    opp_start = date_iso(src.get("oppositionPeriodStartDate") or src.get("oppositionStartDate"))
    opp_end = date_iso(src.get("oppositionPeriodEndDate") or src.get("oppositionEndDate"))
    opp_open = False
    if opp_start and opp_end:
        try:
            today = now.date()
            opp_open = date.fromisoformat(opp_start) <= today <= date.fromisoformat(opp_end)
        except ValueError:
            opp_open = False

    maintenance = None
    if detail is not None and src.get("renewalStatus"):
        maintenance = {"renewalStatus": src.get("renewalStatus")}

    record: dict[str, Any] = {
        "recordType": "trademark",
        "office": "EUIPO",
        "recordId": f"EUIPO:{app_number}",
        "snapshotKey": f"EUIPO:{app_number}",
        "trademarkName": verbal or "",
        "statusGroup": group,
        "statusLive": bool(live),
        "statusCode": raw_status,
        "statusDetail": raw_status,
        "statusDescription": raw_status,
        "serialNumber": None,
        "applicationNumber": app_number,
        "registrationNumber": app_number if group == "REGISTERED" else None,
        "filingDate": date_iso(src.get("applicationDate") or item.get("applicationDate")),
        "registrationDate": date_iso(src.get("registrationDate") or item.get("registrationDate")),
        "publicationDate": pub_date,
        "priorityDate": None,
        "statusDate": date_iso(src.get("statusDate")),
        "renewalDate": None,
        "nextFormToFile": None,
        "maintenanceDeadlineWithoutFee": None,
        "maintenanceDeadlineWithFee": None,
        "expiryDate": date_iso(src.get("expiryDate") or item.get("expiryDate")),
        "ownerNames": owner_names,
        "owners": [{"name": n} for n in owner_names],
        "attorneyName": None,
        "attorneyEmail": None,
        "representativeNames": rep_names,
        "niceClasses": sorted(nice_classes),
        "goodsAndServices": gs_texts,
        "goodsAndServicesByClass": gs_by_class,
        "markType": src.get("markFeature") or item.get("markFeature"),
        "markKind": src.get("markKind") or item.get("markKind"),
        "markDescription": src.get("description") if isinstance(src.get("description"), str) else None,
        "designCodes": None,
        "filingBasis": src.get("markBasis") or item.get("markBasis"),
        "drawingCodeDescription": None,
        "standardCharacterClaim": None,
        "markDisclaimer": src.get("disclaimer") if isinstance(src.get("disclaimer"), str) else None,
        "firstUseAnywhereDate": None,
        "firstUseInCommerceDate": None,
        "usClass": None,
        "prosecutionSummary": None,
        "proceedingsCount": 0,
        "proceedings": None,
        "maintenance": maintenance,
        "sourceFlags": {},
        "internationalId": (src.get("intregnumber") or None),
        "renewalStatus": src.get("renewalStatus"),
        "oppositionPeriodStartDate": opp_start,
        "oppositionPeriodEndDate": opp_end,
        "oppositionWindowOpen": opp_open,
        "oppositionsCount": len(src.get("oppositions") or []),
        "detailEnriched": detail is not None,
        "sourceUrl": config.EUIPO_UI_URL.format(application_number=app_number),
        "markImageUrl": None,  # mark image URL is only verified for USPTO TSDR
        "dataSources": ["EUIPO Trademark Search API (official)"],
        "searchTerm": search_term,
        "searchBy": search_by,
        "matchedOwner": matched_owner,
        "scrapedAt": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "disclaimer": config.DISCLAIMER,
    }
    if detail is not None and include_history and src.get("events"):
        record["prosecutionHistory"] = [
            {"date": date_iso(e.get("date")), "description": e.get("label")}
            for e in (src.get("events") or [])[:200]
        ]
    elif detail is not None and src.get("events"):
        events = src.get("events") or []
        dated = [(parse_date(e.get("date")), e) for e in events]
        dated = [(d, e) for d, e in dated if d]
        dated.sort(key=lambda x: x[0], reverse=True)
        if dated:
            record["prosecutionSummary"] = {
                "totalEvents": len(events),
                "lastEvent": dated[0][1].get("label"),
                "lastEventDate": dated[0][0].isoformat(),
                "officeActionEvents": sum(1 for e in events if _OFFICE_ACTION_RE.search(str(e.get("label") or ""))),
                "suspensionEvents": sum(1 for e in events if _SUSPENSION_RE.search(str(e.get("label") or ""))),
            }
    flags, notes, level = compute_risk_flags(record, now)
    record["riskFlags"] = flags
    record["riskNotes"] = notes
    record["riskLevel"] = level
    return record
