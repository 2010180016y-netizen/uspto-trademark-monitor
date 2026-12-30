"""Clearance screening mode: one verdict row per search term.

When ``clearanceMode`` is on, the pipeline adds one ``clearance-summary`` row
per searched term on top of the matched trademark records:

* ``CLEAR``      — no matches at all (0 identical, 0 live conflicts).
* ``CONFLICT``   — at least one live (registered or pending) mark is identical
  to the term or closely similar (term appears on a word boundary / phrase /
  leading-word prefix / same token set).
* ``DEAD_ONLY``  — marks exist but all of them are dead (abandoned, cancelled,
  expired, …): historical only.
* ``REVIEW``     — live candidates exist but only as weak/other-field matches
  (substring inside a word, owner/goods search hit) — a human should review.

The similarity test is a transparent keyword heuristic, **not** a
likelihood-of-confusion analysis and **not legal advice** (see
``config.CLEARANCE_DISCLAIMER``).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from . import config
from .normalize import utc_now
from .similarity import score_similarity

_SIMILARITY_RANK = {"exact": 0, "strong": 1, "weak": 2, None: 3}
_RISK_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "NONE": 3}


def normalize_mark_text(text: Any) -> str:
    """Upper-case and collapse everything that is not a letter or digit to a space."""
    return re.sub(r"[^0-9A-Z]+", " ", str(text or "").upper()).strip()


def similarity(term: str, name: str) -> str | None:
    """Classify how similar a mark name is to the searched term.

    Returns ``"exact"``, ``"strong"``, ``"weak"`` or ``None``.
    """
    t = normalize_mark_text(term)
    n = normalize_mark_text(name)
    if not t or not n:
        return None
    if t == n:
        return "exact"
    tt = t.split()
    nt = n.split()
    # Whole term on a word boundary inside the name ("NIKE" vs "NIKE AIR").
    if f" {t} " in f" {n} " or n.startswith(t + " ") or n.endswith(" " + t):
        return "strong"
    # Name is a leading/trailing phrase of the term ("NIKE AIR" vs "NIKE").
    if t.startswith(n + " ") or t.endswith(" " + n):
        return "strong"
    # One token set contains the other ("NIKE AIR" vs "AIR").
    if set(nt) <= set(tt) or set(tt) <= set(nt):
        return "strong"
    # Leading-word prefix ("NIKE" vs "NIKEWEAR").
    if n.startswith(t):
        return "strong"
    # Substring inside a longer token ("AIR" vs "PAIR").
    if t in n or n in t:
        return "weak"
    return None


def _is_live(record: dict[str, Any]) -> bool:
    """Live unless the register explicitly says dead (unknown counts as live — conservative)."""
    return record.get("statusLive") is not False


def _conflict_entry(record: dict[str, Any], sim: str | None, similarity_score: int | None = None, similarity_band: str | None = None) -> dict[str, Any]:
    return {
        "recordId": record.get("recordId"),
        "office": record.get("office"),
        "serialNumber": record.get("serialNumber"),
        "applicationNumber": record.get("applicationNumber"),
        "registrationNumber": record.get("registrationNumber"),
        "trademarkName": record.get("trademarkName"),
        "statusGroup": record.get("statusGroup"),
        "statusDescription": record.get("statusDescription"),
        "statusLive": record.get("statusLive"),
        "niceClasses": record.get("niceClasses") or [],
        "filingDate": record.get("filingDate"),
        "registrationDate": record.get("registrationDate"),
        "riskFlags": record.get("riskFlags") or [],
        "riskLevel": record.get("riskLevel"),
        "similarity": sim,
        "similarityScore": similarity_score,
        "similarityBand": similarity_band,
        "sourceUrl": record.get("sourceUrl"),
    }


def summarize_term(
    term: str,
    records: list[dict[str, Any]],
    *,
    search_by: str = "wordmark",
    offices: list[str] | None = None,
    now: datetime | None = None,
    top_limit: int = config.CLEARANCE_TOP_CONFLICTS_LIMIT,
) -> dict[str, Any]:
    """Build the one-row clearance verdict for a single search term."""
    now = now or utc_now()
    offices = list(offices or ["USPTO"])

    sims = {id(r): similarity(term, r.get("trademarkName") or "") for r in records}
    # v3: supplementary 0-100 similarity score (Jaro-Winkler + Soundex) between the
    # search term and each matched mark name — evidence only, not a verdict input.
    scores = {id(r): score_similarity(term, r.get("trademarkName") or "") for r in records}
    live = [r for r in records if _is_live(r)]
    dead = [r for r in records if not _is_live(r)]
    exact_all = [r for r in records if sims[id(r)] == "exact"]
    exact_live = [r for r in live if sims[id(r)] == "exact"]
    strong_live = [r for r in live if sims[id(r)] == "strong"]
    weak_live = [r for r in live if sims[id(r)] not in ("exact", "strong")]

    caution_live = [
        r for r in live
        if set(r.get("riskFlags") or []) & config.CLEARANCE_CAUTION_FLAGS
    ]
    pending_live = [
        r for r in live
        if r.get("statusGroup") in config.CLEARANCE_PENDING_GROUPS
    ]

    if not records:
        verdict = "CLEAR"
        reason = "No matching marks found for this term (0 live, 0 dead)."
    elif not live:
        verdict = "DEAD_ONLY"
        reason = (
            f"Only dead marks matched ({len(dead)} dead, 0 live) — "
            "historical registrations/applications only; no live conflict found."
        )
    elif exact_live or strong_live:
        verdict = "CONFLICT"
        reason = (
            f"{len(exact_live) + len(strong_live)} live mark(s) are identical or closely similar "
            f"(exact {len(exact_live)}, leading-word/phrase similar {len(strong_live)}); "
            f"{len(live)} live and {len(dead)} dead matches in total."
        )
    else:
        verdict = "REVIEW"
        reason = (
            f"{len(live)} live candidate(s) matched without an identical or closely similar mark — "
            "manual review recommended."
        )
        if search_by != "wordmark":
            reason += f" Search field was '{search_by}', not the wordmark, so name similarity was not assessed."
        if caution_live:
            reason += f" {len(caution_live)} live match(es) carry caution flags (office action, opposition, suspension…)."

    # topConflicts: live first (identical / strong / weak), then dead ones.
    def _sort_key(record: dict[str, Any]) -> tuple:
        sim = sims[id(record)]
        return (
            0 if _is_live(record) else 1,
            _SIMILARITY_RANK.get(sim, 3),
            _RISK_RANK.get(str(record.get("riskLevel") or "NONE"), 3),
            str(record.get("filingDate") or ""),
            str(record.get("recordId") or ""),
        )

    ordered = sorted(records, key=_sort_key)
    top_conflicts = [
        _conflict_entry(
            r,
            sims[id(r)],
            scores[id(r)]["similarityScore"],
            scores[id(r)]["similarityBand"],
        )
        for r in ordered[: max(0, int(top_limit))]
    ]

    office_value = offices[0] if len(offices) == 1 else "MULTI"
    slug = re.sub(r"[^0-9A-Z]+", "-", str(term or "").upper()).strip("-") or "TERM"
    now_iso = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")

    record: dict[str, Any] = {
        "recordType": "clearance-summary",
        "office": office_value,
        "recordId": f"clearance:{slug}",
        "query": term,
        "searchTerm": term,
        "searchBy": search_by,
        "offices": offices,
        "verdict": verdict,
        "verdictReason": reason,
        "totalMatchesCount": len(records),
        "liveMatchesCount": len(live),
        "deadMatchesCount": len(dead),
        "exactMatchesCount": len(exact_all),
        "exactLiveMatchesCount": len(exact_live),
        "strongSimilarLiveCount": len(strong_live),
        "weakSimilarLiveCount": len(weak_live),
        "cautionFlagCount": len(caution_live),
        "pendingLiveMatchesCount": len(pending_live),
        "topConflicts": top_conflicts,
        "riskFlags": [],
        "riskNotes": [],
        "riskLevel": "HIGH" if verdict == "CONFLICT" else ("MEDIUM" if verdict == "REVIEW" else "NONE"),
        "scrapedAt": now_iso,
        "generatedAt": now_iso,
        "dataSources": ["USPTO Trademark Search (tmsearch.uspto.gov)"] if "USPTO" in offices else
        ["EUIPO Trademark Search API (official)"],
        "disclaimer": config.CLEARANCE_DISCLAIMER,
    }
    if "USPTO" in offices and "EUIPO" in offices:
        record["dataSources"] = [
            "USPTO Trademark Search (tmsearch.uspto.gov)",
            "EUIPO Trademark Search API (official)",
        ]
    return record


def summarize_terms(
    terms: list[str],
    records_by_term: dict[str, list[dict[str, Any]]],
    *,
    search_by: str = "wordmark",
    offices: list[str] | None = None,
    include_clear_rows: bool = True,
    coverage_issues: dict[str, list[str]] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build one verdict row per term, optionally dropping CLEAR rows."""
    rows: list[dict[str, Any]] = []
    for term in terms:
        row = summarize_term(
            term,
            records_by_term.get(term, []),
            search_by=search_by,
            offices=offices,
            now=now,
        )
        issues = (coverage_issues or {}).get(term, [])
        if issues:
            if row["verdict"] in ("CLEAR", "DEAD_ONLY"):
                row["verdict"] = "REVIEW"
                row["riskLevel"] = "MEDIUM"
                row["verdictReason"] = "Negative conclusion withheld; manual review required. " + "; ".join(issues) + "."
            else:
                row["verdictReason"] += " Coverage limitations: " + "; ".join(issues) + "."
        if row["verdict"] == "CLEAR" and not include_clear_rows:
            continue
        rows.append(row)
    return rows


def verdict_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {verdict: 0 for verdict in config.CLEARANCE_VERDICTS}
    for row in rows:
        verdict = row.get("verdict")
        if verdict in counts:
            counts[verdict] += 1
    return counts
