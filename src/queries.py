"""Query builders for the USPTO trademark-search backend and the EUIPO official API.

USPTO (tmsearch Elasticsearch DSL)
    Field tags observed in the official Trademark Search web app bundle:
      WM  wordmark          ON  owner name            GS  goods & services
      SN  serial number     RN  registration number   IC  Nice class
      LD  live/dead flag
    The web app itself queries: wordmark, ownerName, goodsAndServices, markDescription.

EUIPO (official Trademark Search API, RSQL)
    Fields per the published OpenAPI spec (dev.euipo.europa.eu):
      wordMarkSpecification.verbalElement, applicants.name, niceClasses,
      status, applicationDate, registrationDate, expiryDate, applicationNumber.
"""

from __future__ import annotations

from typing import Any, Iterable

from . import config


def normalize_nice_classes(values: Iterable[str | int]) -> list[str]:
    """Return USPTO class tokens like ``['IC 009', 'IC 025']`` from 9/'9'/'009'."""
    tokens: list[str] = []
    for raw in values or []:
        if raw is None:
            continue
        text = str(raw).strip().upper()
        if not text:
            continue
        if text.startswith("IC"):
            text = text.replace("IC", "").strip()
        digits = "".join(ch for ch in text if ch.isdigit())
        if not digits:
            continue
        number = int(digits)
        if 1 <= number <= 45:
            token = f"IC {number:03d}"
            if token not in tokens:
                tokens.append(token)
    return tokens


def _status_clause(status_filter: str) -> dict[str, Any] | None:
    value = (status_filter or "all").lower()
    if value == "live":
        return {"term": {"alive": True}}
    if value == "dead":
        return {"term": {"alive": False}}
    if value == "registered":
        return {"term": {"registered": True}}
    if value == "pending":
        return {
            "bool": {
                "must": [
                    {"term": {"alive": True}},
                    {"term": {"registered": False}},
                ]
            }
        }
    return None


def _date_bounds(filed_from: str | None, filed_to: str | None) -> dict[str, str] | None:
    bounds: dict[str, str] = {}
    if filed_from:
        bounds["gte"] = f"{filed_from}T00:00:00"
    if filed_to:
        bounds["lte"] = f"{filed_to}T23:59:59"
    return bounds or None


def uspto_term_clause(term: str, search_by: str = "wordmark", wordmark_match: str = "contains") -> dict[str, Any]:
    term = (term or "").strip()
    if search_by == "owner":
        return {"match": {"ownerName": {"query": term, "operator": "and"}}}
    if search_by == "goodsServices":
        return {"match": {"goodsAndServices": {"query": term, "operator": "and"}}}
    if search_by == "all":
        return {
            "bool": {
                "should": [
                    {"match": {"wordmark": {"query": term, "operator": "and"}}},
                    {"match": {"ownerName": {"query": term, "operator": "and"}}},
                    {"match": {"goodsAndServices": {"query": term, "operator": "and"}}},
                    {"match": {"markDescription": {"query": term, "operator": "and"}}},
                ],
                "minimum_should_match": 1,
            }
        }
    # default: wordmark
    if wordmark_match == "exact":
        return {"match_phrase": {"wordmark": term}}
    if wordmark_match == "starts_with":
        # phrase-prefix: last word is treated as a prefix of the phrase
        return {"match_phrase_prefix": {"wordmark": term}}
    return {"match": {"wordmark": {"query": term, "operator": "and"}}}


def _uspto_sort(sort_by: str) -> list[dict[str, Any]] | None:
    key = (sort_by or "relevance").lower()
    if key == "newest":
        return [{"filedDate": {"order": "desc"}}, {"id": {"order": "asc"}}]
    if key == "oldest":
        return [{"filedDate": {"order": "asc"}}, {"id": {"order": "asc"}}]
    return None


def build_uspto_search_body(
    *,
    term: str,
    search_by: str = "wordmark",
    wordmark_match: str = "contains",
    nice_classes: Iterable[str | int] | None = None,
    status_filter: str = "all",
    filed_from: str | None = None,
    filed_to: str | None = None,
    page_from: int = 0,
    page_size: int = 100,
    sort_by: str = "relevance",
    include_source: bool = True,
) -> dict[str, Any]:
    must: list[dict[str, Any]] = [uspto_term_clause(term, search_by, wordmark_match)]

    classes = normalize_nice_classes(nice_classes or [])
    if classes:
        must.append({"terms": {"internationalClassExact": classes}})

    status_clause = _status_clause(status_filter)
    if status_clause is not None:
        must.append(status_clause)

    bounds = _date_bounds(filed_from, filed_to)
    if bounds:
        must.append({"range": {"filedDate": bounds}})

    body: dict[str, Any] = {
        "from": max(0, int(page_from)),
        "size": max(1, min(int(page_size), config.USPTO_MAX_PAGE_SIZE)),
        "track_total_hits": True,
        "query": {"bool": {"must": must}},
    }
    if include_source:
        body["_source"] = config.USPTO_SOURCE_FIELDS
    sort = _uspto_sort(sort_by)
    if sort:
        body["sort"] = sort
    return body


def build_uspto_lookup_body(
    *,
    serial_numbers: Iterable[str] | None = None,
    registration_numbers: Iterable[str] | None = None,
    page_from: int = 0,
    page_size: int = 100,
) -> dict[str, Any]:
    """Exact lookups by serial (SN) and/or registration number (RN)."""
    serials = [str(s).strip() for s in (serial_numbers or []) if str(s).strip()]
    regs = [str(r).strip() for r in (registration_numbers or []) if str(r).strip()]
    should: list[dict[str, Any]] = []
    if serials:
        should.append({"terms": {"SN": serials}})
    if regs:
        should.append({"terms": {"RN": regs}})
    if not should:
        raise ValueError("build_uspto_lookup_body requires at least one serial or registration number")
    query: dict[str, Any] = {"bool": {"should": should, "minimum_should_match": 1}}
    body: dict[str, Any] = {
        "from": max(0, int(page_from)),
        "size": max(1, min(int(page_size), config.USPTO_MAX_PAGE_SIZE)),
        "track_total_hits": True,
        "query": query,
        "_source": config.USPTO_SOURCE_FIELDS,
    }
    return body


# --------------------------------------------------------------------------- #
# EUIPO official API (RSQL)
# --------------------------------------------------------------------------- #
EUIPO_LIVE_STATUSES = (
    "RECEIVED",
    "UNDER_EXAMINATION",
    "APPLICATION_PUBLISHED",
    "REGISTRATION_PENDING",
    "REGISTERED",
    "OPPOSITION_PENDING",
    "APPEALED",
    "CANCELLATION_PENDING",
    "ACCEPTANCE_PENDING",
    "ACCEPTED",
    "START_OF_OPPOSITION_PERIOD",
    "APPEALABLE",
)
EUIPO_PENDING_STATUSES = (
    "RECEIVED",
    "UNDER_EXAMINATION",
    "APPLICATION_PUBLISHED",
    "REGISTRATION_PENDING",
    "ACCEPTANCE_PENDING",
    "ACCEPTED",
    "START_OF_OPPOSITION_PERIOD",
    "APPEALABLE",
)
EUIPO_DEAD_STATUSES = (
    "WITHDRAWN",
    "REFUSED",
    "CANCELLED",
    "SURRENDERED",
    "EXPIRED",
    "REMOVED_FROM_REGISTER",
)


def _rsql_quote(value: str) -> str:
    """RSQL value: quote when it contains characters outside the unreserved set."""
    text = value.strip()
    if any(ch in text for ch in ' \t"\'();,=!<>~*') or text == "":
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def _rsql_wildcard(value: str) -> str:
    text = value.strip()
    if any(ch in text for ch in ' \t"\'();,=!<>~'):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"*{escaped}*"'
    return f"*{text}*"


def euipo_status_clause(status_filter: str) -> str | None:
    value = (status_filter or "all").lower()
    if value == "live":
        return f"status=in=({','.join(EUIPO_LIVE_STATUSES)})"
    if value == "registered":
        return "status==REGISTERED"
    if value == "pending":
        return f"status=in=({','.join(EUIPO_PENDING_STATUSES)})"
    if value == "dead":
        return f"status=in=({','.join(EUIPO_DEAD_STATUSES)})"
    return None


def build_euipo_rsql(
    *,
    term: str | None = None,
    search_by: str = "wordmark",
    wordmark_match: str = "contains",
    nice_classes: Iterable[str | int] | None = None,
    status_filter: str = "all",
    filed_from: str | None = None,
    filed_to: str | None = None,
    application_numbers: Iterable[str] | None = None,
) -> str:
    """Compose an RSQL filter string for GET /trademark-search/trademarks?query=..."""
    clauses: list[str] = []

    numbers = [str(n).strip() for n in (application_numbers or []) if str(n).strip()]
    if numbers:
        clauses.append("applicationNumber=in=(" + ",".join(numbers) + ")")

    if term and term.strip():
        if search_by == "owner":
            clauses.append(f"applicants.name=={_rsql_wildcard(term)}")
        elif search_by == "goodsServices":
            # EUIPO's official query language has no goods-and-services text field.
            raise ValueError("EUIPO official API does not support goodsServices search; use USPTO for that.")
        else:  # wordmark / all -> verbal element
            if wordmark_match == "exact":
                clauses.append(f"wordMarkSpecification.verbalElement=={_rsql_quote(term)}")
            else:
                clauses.append(f"wordMarkSpecification.verbalElement=={_rsql_wildcard(term)}")

    classes = [str(int("".join(ch for ch in str(c) if ch.isdigit()))) for c in (nice_classes or []) if str(c).strip()]
    classes = [c for c in classes if c.isdigit() and 1 <= int(c) <= 45]
    if classes:
        clauses.append(f"niceClasses=all=({','.join(classes)})")

    status_clause = euipo_status_clause(status_filter)
    if status_clause:
        clauses.append(status_clause)

    if filed_from:
        clauses.append(f"applicationDate>={filed_from}")
    if filed_to:
        clauses.append(f"applicationDate<={filed_to}")

    if not clauses:
        raise ValueError("EUIPO query needs at least one criterion")
    return " and ".join(clauses)
