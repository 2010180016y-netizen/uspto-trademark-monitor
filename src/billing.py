"""Pay-per-event selection for emitted dataset rows.

Pricing (see ``.actor/pricing.json`` and README ``Pricing``):

* ``trademark-record``  — $0.006 per row ($6 / 1K). Every new trademark record,
  every record returned by a plain search / number lookup, and every clearance
  summary row (one verdict row per search term).
* ``trademark-changed`` — $0.003 per row ($3 / 1K). Only watch-mode records whose
  ``changeType`` is ``CHANGED`` (a field changed since the previous run), so a
  daily watch run pays half price for the deltas it was bought for.
* ``CLEAR`` verdict rows are ordinary ``trademark-record`` rows, not a separate
  event. There is no hidden fee for the verdict calculation itself.
"""

from __future__ import annotations

from typing import Any, Iterable

from . import config


def charge_event_for(record: dict[str, Any]) -> str:
    """Return the Apify pay-per-event name that applies to one emitted row."""
    if record.get("changeType") == "CHANGED":
        return config.EVENT_CHANGED
    return config.EVENT_RECORD


def count_charge_events(records: Iterable[dict[str, Any]]) -> dict[str, int]:
    """Count rows per chargeable event (useful for RUN_SUMMARY and tests)."""
    counts: dict[str, int] = {}
    for record in records:
        event = charge_event_for(record)
        counts[event] = counts.get(event, 0) + 1
    return counts
