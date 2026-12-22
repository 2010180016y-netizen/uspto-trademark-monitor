"""Apify Actor entry point for Trademark Intelligence (USPTO + EUIPO official API)."""

from __future__ import annotations

import asyncio
from typing import Any

from apify import Actor

from . import config
from .billing import charge_event_for
from .pipeline import InputError, TrademarkPipeline, resolve_input


async def main() -> None:
    await Actor.init()
    try:
        raw_input: dict[str, Any] = await Actor.get_input() or {}
        try:
            inp = resolve_input(raw_input)
        except InputError as exc:
            Actor.log.error(f"Invalid input: {exc}")
            await Actor.exit(exit_code=1, status_message=f"Invalid input: {exc}")
            return

        spending_limit_reached = False
        charge_events: dict[str, int] = {}

        async def push_record(record: dict[str, Any]) -> None:
            nonlocal spending_limit_reached
            if spending_limit_reached:
                return
            # Pay-per-event routing (v2):
            #   CHANGED watch records → `trademark-changed` ($0.003 / $3 per 1K)
            #   everything else (NEW records, full lookups, clearance rows) → `trademark-record`
            event_name = charge_event_for(record)
            result = await Actor.push_data(record, charged_event_name=event_name)
            charge_events[event_name] = charge_events.get(event_name, 0) + 1
            if getattr(result, "event_charge_limit_reached", False):
                spending_limit_reached = True
                Actor.log.warning("Pay-per-event spending limit reached — stopping emissions.")

        async def kv_get(key: str) -> Any:
            return await Actor.get_value(key)

        async def kv_set(key: str, value: Any) -> None:
            await Actor.set_value(key, value)

        pipeline = TrademarkPipeline(
            inp,
            push_record=push_record,
            kv_get=kv_get,
            kv_set=kv_set,
            log=lambda m: Actor.log.info(m),
        )
        summary = await pipeline.run()
        summary["spendingLimitReached"] = spending_limit_reached
        summary["chargeEvents"] = charge_events
        await Actor.set_value(config.RUN_SUMMARY_KEY, summary)

        counts = summary["counts"]
        parts = [
            f"{counts['recordsEmitted']} record(s) emitted",
            f"{summary['uspto']['searchRequests']} USPTO search request(s)",
            f"{summary['uspto']['detailRequests']} TSDR detail(s)",
        ]
        if inp["watchMode"]:
            parts.append(f"watch: {counts['new']} new / {counts['changed']} changed / {counts['unchanged']} unchanged")
        clearance = summary.get("clearance") or {}
        if clearance.get("enabled") and clearance.get("rows"):
            verdicts = ", ".join(f"{k} {v}" for k, v in (clearance.get("verdicts") or {}).items() if v)
            parts.append(f"clearance: {verdicts}")
        plan = summary.get("planLimits") or {}
        if plan.get("freeTierCapApplied"):
            parts.append(
                f"free-plan cap: {plan['rowsEmitted']}/{plan['freeTierMaxResults']} rows"
                + (f" ({plan['rowsSkippedByCap']} skipped)" if plan.get("rowsSkippedByCap") else "")
            )
        if charge_events:
            parts.append("charges: " + ", ".join(f"{k}×{v}" for k, v in sorted(charge_events.items())))
        if summary.get("errors"):
            parts.append(f"{len(summary['errors'])} error(s) — see RUN_SUMMARY")
        message = " | ".join(parts)
        Actor.log.info(message)
        await Actor.exit(exit_code=0, status_message=message)
    except Exception as exc:  # unexpected failure: mark run failed with the reason
        Actor.log.exception(f"Actor failed: {exc}")
        await Actor.fail(exception=exc, status_message=f"Actor failed: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
