"""Actor-independent pipeline: search → detail → normalise → snapshot diff → push."""

from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from . import config
from .clearance import summarize_terms, verdict_counts
from .euipo import EuipoAuthError, EuipoClient
from .http_client import HttpError, PoliteHttpClient
from .normalize import normalize_euipo, normalize_uspto, parse_date, utc_now_iso
from .queries import (
    build_euipo_rsql,
    build_uspto_lookup_body,
    build_uspto_search_body,
)
from .snapshot import diff_records
from .uspto import UsptoBlockedError, UsptoClient


class InputError(ValueError):
    """Invalid Actor input."""


def resolve_input(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = dict(raw or {})

    def _str_list(key: str) -> list[str]:
        value = raw.get(key) or []
        if isinstance(value, str):
            value = [value]
        out: list[str] = []
        for item in value:
            text = str(item).strip()
            if text and text not in out:
                out.append(text)
        return out

    def _int(key: str, default: int, minimum: int, maximum: int) -> int:
        value = raw.get(key, default)
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(maximum, value))

    def _bool(key: str, default: bool) -> bool:
        value = raw.get(key, default)
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)

    offices_raw = raw.get("offices")
    if offices_raw is None:
        offices_raw = ["USPTO"]
    if isinstance(offices_raw, str):
        offices_raw = [offices_raw]
    offices: list[str] = []
    for o in offices_raw:
        o_up = str(o).strip().upper()
        if o_up in ("USPTO", "EUIPO") and o_up not in offices:
            offices.append(o_up)

    inp: dict[str, Any] = {
        "searchTerms": _str_list("searchTerms"),
        "searchBy": str(raw.get("searchBy") or "wordmark").strip(),
        "wordmarkMatch": str(raw.get("wordmarkMatch") or "contains").strip(),
        "serialNumbers": _str_list("serialNumbers"),
        "registrationNumbers": _str_list("registrationNumbers"),
        "euipoNumbers": _str_list("euipoNumbers"),
        "offices": offices,
        "niceClasses": _str_list("niceClasses"),
        "statusFilter": str(raw.get("statusFilter") or "all").strip().lower(),
        "filedFrom": (str(raw.get("filedFrom")).strip() or None) if raw.get("filedFrom") else None,
        "filedTo": (str(raw.get("filedTo")).strip() or None) if raw.get("filedTo") else None,
        "maxResultsPerQuery": _int("maxResultsPerQuery", config.DEFAULT_MAX_RESULTS_PER_QUERY, 1, 2000),
        "includeDetails": _bool("includeDetails", True),
        "includeProsecutionHistory": _bool("includeProsecutionHistory", False),
        "sortBy": str(raw.get("sortBy") or "").strip().lower() or ("newest" if _bool("watchMode", False) else "relevance"),
        "watchMode": _bool("watchMode", False),
        "onlyChanges": _bool("onlyChanges", False),
        "stateKey": str(raw.get("stateKey") or config.DEFAULT_STATE_KEY).strip() or config.DEFAULT_STATE_KEY,
        "clearanceMode": _bool("clearanceMode", False),
        "includeClearRows": _bool("includeClearRows", True),
        "freeTierMaxResults": _int("freeTierMaxResults", config.FREE_TIER_DEFAULT_MAX_RESULTS, 1, 200),
        "requestDelayMs": _int("requestDelayMs", config.USPTO_DEFAULT_DELAY_MS, 0, 10_000),
        "maxRetries": _int("maxRetries", 4, 0, 10),
        "includeRaw": _bool("includeRaw", False),
        "euipoClientId": (str(raw.get("euipoClientId")).strip() if raw.get("euipoClientId") else None),
        "euipoClientSecret": (str(raw.get("euipoClientSecret")).strip() if raw.get("euipoClientSecret") else None),
        "euipoEnvironment": str(raw.get("euipoEnvironment") or "production").strip().lower(),
    }

    # validation
    valid_search_by = {"wordmark", "owner", "goodsServices", "all"}
    if inp["searchBy"] not in valid_search_by:
        raise InputError(f"searchBy must be one of {sorted(valid_search_by)}")
    if inp["wordmarkMatch"] not in {"contains", "exact", "starts_with"}:
        raise InputError("wordmarkMatch must be contains | exact | starts_with")
    if inp["statusFilter"] not in {"all", "live", "registered", "pending", "dead"}:
        raise InputError("statusFilter must be all | live | registered | pending | dead")
    if inp["sortBy"] not in {"relevance", "newest", "oldest"}:
        raise InputError("sortBy must be relevance | newest | oldest")
    for key in ("filedFrom", "filedTo"):
        if inp[key] and parse_date(inp[key]) is None:
            raise InputError(f"{key} must be a YYYY-MM-DD date")
    if not inp["offices"]:
        raise InputError("Select at least one office: USPTO or EUIPO")
    has_terms = bool(inp["searchTerms"])
    has_numbers = bool(inp["serialNumbers"] or inp["registrationNumbers"] or inp["euipoNumbers"])
    if not (has_terms or has_numbers):
        raise InputError(
            "Provide at least one searchTerm, or a serialNumber / registrationNumber / euipoNumber lookup."
        )
    if inp["onlyChanges"] and not inp["watchMode"]:
        inp["onlyChanges"] = False
    return inp


class TrademarkPipeline:
    def __init__(
        self,
        inp: dict[str, Any],
        *,
        push_record: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        kv_get: Callable[[str], Awaitable[Any]] | None = None,
        kv_set: Callable[[str, Any], Awaitable[None]] | None = None,
        log: Callable[[str], None] | None = None,
        uspto_client_factory: Callable[[], UsptoClient] | None = None,
        euipo_client_factory: Callable[[], EuipoClient] | None = None,
        now=None,
    ) -> None:
        self.inp = inp
        self.push_record = push_record
        self.kv_get = kv_get
        self.kv_set = kv_set
        self.log = log or (lambda msg: None)
        self._now = now
        self.http = PoliteHttpClient(
            config.USER_AGENT,
            request_delay_ms=inp["requestDelayMs"],
            max_retries=inp["maxRetries"],
        )
        self._uspto_factory = uspto_client_factory
        self._euipo_factory = euipo_client_factory
        self.now = now or None
        # Effective per-query cap. Replaced in run() when the free-plan cap applies.
        self.effective_max_results = inp["maxResultsPerQuery"]
        # recordId -> list of search terms that matched it (for clearance summaries).
        self._record_terms: dict[str, list[str]] = {}

        self.summary: dict[str, Any] = {
            "actor": config.ACTOR_NAME,
            "actorVersion": config.ACTOR_VERSION,
            "startedAt": utc_now_iso(),
            "input": {k: v for k, v in inp.items() if k not in ("euipoClientSecret",)},
            "offices": list(inp["offices"]),
            "errors": [],
            "warnings": [],
            "uspto": {"searchRequests": 0, "hitsSeen": 0, "detailRequests": 0, "detailErrors": 0, "endpoints": None},
            "euipo": {"enabled": "EUIPO" in inp["offices"], "searchRequests": 0, "hitsSeen": 0, "detailRequests": 0},
            "counts": {
                "recordsEmitted": 0,
                "recordsMatched": 0,
                "clearanceRowsEmitted": 0,
                "rowsSkippedByFreeTierCap": 0,
                "new": 0,
                "changed": 0,
                "unchanged": 0,
            },
            "clearance": {"enabled": bool(inp.get("clearanceMode")), "queries": 0, "rows": 0, "verdicts": {}},
            "planLimits": None,
        }

    # ------------------------------------------------------------------ USPTO
    def _uspto_client(self) -> UsptoClient:
        if self._uspto_factory is not None:
            return self._uspto_factory()
        return UsptoClient(self.http)

    def _collect_uspto(self, client: UsptoClient | None = None) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        """Return (ordered source docs, per-serial meta {searchTerm, searchBy})."""
        inp = self.inp
        client = client or self._uspto_client()
        endpoints = client.discover()
        self.summary["uspto"]["endpoints"] = endpoints

        docs: list[dict[str, Any]] = []
        meta: dict[str, dict[str, Any]] = {}
        seen: set[str] = set()
        max_results = self.effective_max_results
        page_size = min(config.USPTO_MAX_PAGE_SIZE, max_results)

        def _run_query(build_body: Callable[[int, int], dict[str, Any]], term: str | None, search_by: str | None) -> None:
            page_from = 0
            added_for_query = 0
            while added_for_query < max_results:
                if page_from + page_size > config.USPTO_MAX_RESULT_WINDOW:
                    self.summary["warnings"].append(
                        f"USPTO result window (10,000) reached for query {term!r}; narrow the search."
                    )
                    break
                body = build_body(page_from, page_size)
                resp = client.search(body)
                self.summary["uspto"]["searchRequests"] += 1
                hits_obj = resp.get("hits") or {}
                hits = hits_obj.get("hits") or []
                total = hits_obj.get("totalValue")
                if page_from == 0:
                    self.summary["uspto"]["hitsSeen"] += int(total or 0)
                if not hits:
                    break
                for hit in hits:
                    src = hit.get("source") or {}
                    serial = str(src.get("id") or hit.get("id") or "")
                    if not serial:
                        continue
                    if serial in seen:
                        # Already collected: remember that this term matched it too
                        # (used by clearance mode to count per-term matches).
                        if term and serial in meta:
                            terms = meta[serial].setdefault("matchedTerms", [])
                            if term not in terms:
                                terms.append(term)
                        continue
                    seen.add(serial)
                    docs.append(src)
                    meta[serial] = {
                        "searchTerm": term,
                        "searchBy": search_by,
                        "matchedTerms": [term] if term else [],
                    }
                    added_for_query += 1
                    if added_for_query >= max_results:
                        break
                if len(hits) < page_size:
                    break
                page_from += page_size

        # 1) exact number lookups (one batch query)
        if inp["serialNumbers"] or inp["registrationNumbers"]:
            def _lookup_body(page_from: int, size: int) -> dict[str, Any]:
                return build_uspto_lookup_body(
                    serial_numbers=inp["serialNumbers"],
                    registration_numbers=inp["registrationNumbers"],
                    page_from=page_from,
                    page_size=size,
                )

            _run_query(_lookup_body, None, "numberLookup")

        # 2) term searches
        for term in inp["searchTerms"]:
            self.summary["uspto"].setdefault("terms", []).append(term)

            def _search_body(page_from: int, size: int, _term: str = term) -> dict[str, Any]:
                return build_uspto_search_body(
                    term=_term,
                    search_by=inp["searchBy"],
                    wordmark_match=inp["wordmarkMatch"],
                    nice_classes=inp["niceClasses"],
                    status_filter=inp["statusFilter"],
                    filed_from=inp["filedFrom"],
                    filed_to=inp["filedTo"],
                    page_from=page_from,
                    page_size=size,
                    sort_by=inp["sortBy"],
                )

            _run_query(_search_body, term, inp["searchBy"])
        return docs, meta

    # ------------------------------------------------------------------ EUIPO
    def _euipo_creds(self) -> tuple[str, str] | None:
        cid = self.inp.get("euipoClientId")
        sec = self.inp.get("euipoClientSecret")
        if cid and sec:
            return cid, sec
        return None

    def _collect_euipo(self) -> list[dict[str, Any]]:
        inp = self.inp
        creds = self._euipo_creds()
        if creds is None:
            self.summary["euipo"].update(
                {
                    "skipped": True,
                    "reason": "EUIPO official API needs a free EUIPO Client ID/Secret (dev.euipo.europa.eu). "
                    "Provide euipoClientId and euipoClientSecret to include EU trademarks.",
                }
            )
            self.summary["warnings"].append("EUIPO requested but no credentials supplied — skipped.")
            return []

        if self._euipo_factory is not None:
            client = self._euipo_factory()
        else:
            client = EuipoClient(
                self.http,
                creds[0],
                creds[1],
                environment=inp.get("euipoEnvironment") or "production",
                delay_ms=max(inp["requestDelayMs"], config.EUIPO_DEFAULT_DELAY_MS),
            )

        items: list[dict[str, Any]] = []
        seen: dict[str, dict[str, Any]] = {}
        max_results = self.effective_max_results
        # EUIPO API requires 10 <= size <= 100 per page; we still stop at max_results.
        page_size = min(config.EUIPO_MAX_PAGE_SIZE, max(10, max_results))
        sort = None
        if inp["sortBy"] == "newest":
            sort = "applicationDate:desc"
        elif inp["sortBy"] == "oldest":
            sort = "applicationDate:asc"

        def _collect(rsql: str, term: str | None, search_by: str | None) -> None:
            page = 0
            got = 0
            while got < max_results:
                resp = client.search(rsql, page=page, size=page_size, sort=sort)
                self.summary["euipo"]["searchRequests"] += 1
                tm_list = resp.get("trademarks") or []
                if page == 0:
                    self.summary["euipo"]["hitsSeen"] += int(resp.get("totalElements") or 0)
                if not tm_list:
                    break
                for item in tm_list:
                    app_no = str(item.get("applicationNumber") or "").strip()
                    if not app_no:
                        continue
                    if app_no in seen:
                        if term:
                            terms = seen[app_no].setdefault("_matchedTerms", [])
                            if term not in terms:
                                terms.append(term)
                        continue
                    item = dict(item)
                    item["_searchTerm"] = term
                    item["_searchBy"] = search_by
                    item["_matchedTerms"] = [term] if term else []
                    seen[app_no] = item
                    items.append(item)
                    got += 1
                    if got >= max_results:
                        break
                total_pages = resp.get("totalPages")
                page += 1
                if total_pages is not None and page >= int(total_pages):
                    break
                if len(tm_list) < page_size:
                    break

        if inp["euipoNumbers"]:
            rsql = build_euipo_rsql(application_numbers=inp["euipoNumbers"])
            _collect(rsql, None, "numberLookup")

        for term in inp["searchTerms"]:
            if inp["searchBy"] == "goodsServices":
                self.summary["euipo"]["skippedGoodsServices"] = True
                self.summary["warnings"].append(
                    "EUIPO official API has no goods-and-services text search — EUIPO term search skipped for goodsServices mode."
                )
                continue
            rsql = build_euipo_rsql(
                term=term,
                search_by=inp["searchBy"],
                wordmark_match=inp["wordmarkMatch"],
                nice_classes=inp["niceClasses"],
                status_filter=inp["statusFilter"],
                filed_from=inp["filedFrom"],
                filed_to=inp["filedTo"],
            )
            _collect(rsql, term, inp["searchBy"])
        return items

    # ------------------------------------------------------------------- run
    async def run(self) -> dict[str, Any]:
        started = time.time()
        inp = self.inp
        records: list[dict[str, Any]] = []

        # ---- plan detection & free-tier cap (v2) ----
        # Official Apsify platform variables (read at run time so tests can mock them):
        # APIFY_IS_AT_HOME=1 → on Apify servers; APIFY_USER_IS_PAYING!=1 → free plan.
        # Free-plan runs generate no developer revenue, so they are capped to a
        # preview (freeTierMaxResults rows and the same per-query ceiling).
        plan = config.detect_user_plan()
        requested_max = int(inp["maxResultsPerQuery"])
        free_limit = int(inp["freeTierMaxResults"])
        free_cap_applied = bool(plan["isFreeTier"])
        self.effective_max_results = min(requested_max, free_limit) if free_cap_applied else requested_max
        max_rows_per_run = free_limit if free_cap_applied else None
        plan_source = (
            "simulated locally with APIFY_USER_IS_PAYING=0"
            if plan.get("simulated")
            else "detected on the Apify platform (APIFY_IS_AT_HOME=1, APIFY_USER_IS_PAYING != 1)"
        )
        plan_limits: dict[str, Any] = {
            "tier": plan["tier"],
            "isAtHome": plan["isAtHome"],
            "userIsPaying": plan["userIsPaying"],
            "simulated": bool(plan.get("simulated")),
            "freeTierCapApplied": free_cap_applied,
            "freeTierMaxResults": free_limit,
            "requestedMaxResultsPerQuery": requested_max,
            "effectiveMaxResultsPerQuery": self.effective_max_results,
            "maxRowsPerRun": max_rows_per_run,
            "rowsEmitted": 0,
            "rowsSkippedByCap": 0,
            "reason": (
                f"Free-plan user ({plan_source}): free-plan runs generate no developer revenue "
                f"(Apify pays developers only for paid-plan runs), so output is capped to {free_limit} row(s) "
                f"and the per-query ceiling is lowered to {self.effective_max_results}. "
                "Upgrade to a paid Apify plan for full-size runs."
                if free_cap_applied
                else "No free-tier cap (local development run, or the user who started the run is on a paid Apify plan)."
            ),
        }
        self.summary["planLimits"] = plan_limits
        if free_cap_applied:
            self.summary["warnings"].append(
                "Free-plan cap applied: output limited to "
                f"{free_limit} row(s) and per-query cap {self.effective_max_results} ({plan_source})."
            )

        # ---- USPTO ----
        uspto_client: UsptoClient | None = None
        if "USPTO" in inp["offices"]:
            try:
                uspto_client = self._uspto_client()
                docs, meta = self._collect_uspto(uspto_client)
            except UsptoBlockedError as exc:
                self.summary["errors"].append({"office": "USPTO", "error": str(exc), "fatal": True})
                raise
            except HttpError as exc:
                self.summary["errors"].append({"office": "USPTO", "error": str(exc), "fatal": True})
                raise

            client = uspto_client
            detail_cache: dict[str, dict[str, Any] | None] = {}
            for src in docs:
                serial = str(src.get("id") or "")
                detail = None
                if inp["includeDetails"] and serial:
                    if serial in detail_cache:
                        detail = detail_cache[serial]
                    else:
                        try:
                            detail = client.get_detail(serial)
                            self.summary["uspto"]["detailRequests"] += 1
                        except UsptoBlockedError as exc:
                            self.summary["errors"].append({"office": "USPTO", "serial": serial, "error": str(exc)})
                            detail = None
                        except HttpError as exc:
                            self.summary["uspto"]["detailErrors"] += 1
                            self.summary["errors"].append({"office": "USPTO", "serial": serial, "error": str(exc)})
                            detail = None
                        detail_cache[serial] = detail
                info = meta.get(serial, {})
                record = normalize_uspto(
                    src,
                    detail,
                    search_term=info.get("searchTerm"),
                    search_by=info.get("searchBy"),
                    include_history=inp["includeProsecutionHistory"],
                    now=self.now,
                )
                matched_terms = list(info.get("matchedTerms") or [])
                if info.get("searchTerm") and info["searchTerm"] not in matched_terms:
                    matched_terms.append(info["searchTerm"])
                self._record_terms[record["recordId"]] = matched_terms
                if inp["includeRaw"]:
                    record["rawSource"] = src
                    if detail is not None:
                        record["rawDetail"] = detail
                records.append(record)

        # ---- EUIPO ----
        if "EUIPO" in inp["offices"]:
            try:
                euipo_items = self._collect_euipo()
            except EuipoAuthError as exc:
                self.summary["euipo"]["error"] = str(exc)
                self.summary["errors"].append({"office": "EUIPO", "error": str(exc), "fatal": False})
                self.summary["warnings"].append(f"EUIPO skipped: {exc}")
                euipo_items = []
            except HttpError as exc:
                self.summary["euipo"]["error"] = str(exc)
                self.summary["errors"].append({"office": "EUIPO", "error": str(exc), "fatal": False})
                euipo_items = []

            if euipo_items:
                creds = self._euipo_creds()
                assert creds is not None
                if self._euipo_factory is not None:
                    eclient = self._euipo_factory()
                else:
                    eclient = EuipoClient(
                        self.http,
                        creds[0],
                        creds[1],
                        environment=inp.get("euipoEnvironment") or "production",
                        delay_ms=max(inp["requestDelayMs"], config.EUIPO_DEFAULT_DELAY_MS),
                    )
                for item in euipo_items:
                    app_no = str(item.get("applicationNumber") or "")
                    detail = None
                    if inp["includeDetails"] and app_no:
                        try:
                            detail = eclient.get_trademark(app_no)
                            self.summary["euipo"]["detailRequests"] += 1
                        except (EuipoAuthError, HttpError) as exc:
                            self.summary["errors"].append({"office": "EUIPO", "number": app_no, "error": str(exc)})
                            detail = None
                    record = normalize_euipo(
                        item,
                        detail,
                        search_term=item.get("_searchTerm"),
                        search_by=item.get("_searchBy"),
                        include_history=inp["includeProsecutionHistory"],
                        now=self.now,
                    )
                    matched_terms = list(item.get("_matchedTerms") or [])
                    if item.get("_searchTerm") and item["_searchTerm"] not in matched_terms:
                        matched_terms.append(item["_searchTerm"])
                    self._record_terms[record["recordId"]] = matched_terms
                    if inp["includeRaw"]:
                        record["rawSource"] = {k: v for k, v in item.items() if not k.startswith("_")}
                        if detail is not None:
                            record["rawDetail"] = detail
                    records.append(record)

        self.summary["counts"]["recordsMatched"] = len(records)

        # ---- clearance screening rows (v2 — one verdict row per term) ----
        clearance_rows: list[dict[str, Any]] = []
        if inp["clearanceMode"] and inp["searchTerms"]:
            records_by_term: dict[str, list[dict[str, Any]]] = {term: [] for term in inp["searchTerms"]}
            for record in records:
                for term in self._record_terms.get(record["recordId"], []):
                    records_by_term.setdefault(term, []).append(record)
            clearance_rows = summarize_terms(
                inp["searchTerms"],
                records_by_term,
                search_by=inp["searchBy"],
                offices=inp["offices"],
                include_clear_rows=inp["includeClearRows"],
                now=self.now,
            )
            self.summary["clearance"] = {
                "enabled": True,
                "queries": len(inp["searchTerms"]),
                "rows": len(clearance_rows),
                "includeClearRows": bool(inp["includeClearRows"]),
                "verdicts": verdict_counts(clearance_rows),
                "method": "keyword heuristic on trademarkName (exact / leading-word / phrase / substring) — not legal advice",
            }

        # ---- watch-mode diff ----
        if inp["watchMode"]:
            state = None
            if self.kv_get is not None:
                state = await self.kv_get(inp["stateKey"])
            records, new_state, diff_counts = diff_records(records, state, now=self.now)
            self.summary["counts"].update(diff_counts)
            if inp["onlyChanges"]:
                records = [r for r in records if r.get("changeType") in ("NEW", "CHANGED")]
            if self.kv_set is not None:
                await self.kv_set(inp["stateKey"], new_state)

        # ---- emit (clearance verdict rows first, then trademark records) ----
        emission = clearance_rows + records
        for record in emission:
            if max_rows_per_run is not None and self.summary["counts"]["recordsEmitted"] >= max_rows_per_run:
                self.summary["counts"]["rowsSkippedByFreeTierCap"] += 1
                continue
            if self.push_record is not None:
                await self.push_record(record)
            self.summary["counts"]["recordsEmitted"] += 1
            if record.get("recordType") == "clearance-summary":
                self.summary["counts"]["clearanceRowsEmitted"] += 1

        plan_limits["rowsEmitted"] = self.summary["counts"]["recordsEmitted"]
        plan_limits["rowsSkippedByCap"] = self.summary["counts"]["rowsSkippedByFreeTierCap"]
        plan_limits["capReached"] = self.summary["counts"]["rowsSkippedByFreeTierCap"] > 0

        self.summary["finishedAt"] = utc_now_iso()
        self.summary["durationSeconds"] = round(time.time() - started, 2)
        self.summary["http"] = self.http.stats.as_dict()
        if self.kv_set is not None:
            await self.kv_set(config.RUN_SUMMARY_KEY, self.summary)
        self.http.close()
        return self.summary
