# Changelog — Trademark Intelligence (USPTO + EUIPO official API)

All notable changes to this Actor. Format follows Keep a Changelog; versions match `.actor/actor.json` `version`.

## [2.0.0] — 2026-12-22 — v2: clearance verdict, free-plan cap, MCP-ready ("deadline & change watchtower" positioning)

Major iteration focused on an asymmetric "deadline & change watchtower" positioning: clearance verdict rows, free-plan $0 defence, and MCP-ready discoverability.

### Added — Clearance mode (one verdict row per search term)

- New input fields: `clearanceMode` (boolean, default `false`, backward compatible) and `includeClearRows` (boolean, default `true`).
- New module `src/clearance.py`: per-term verdict `CLEAR` (no matches) / `CONFLICT` (identical or closely similar live mark) / `DEAD_ONLY` (dead marks only) / `REVIEW` (live weak/other-field candidates or caution flags).
- Summary fields: `verdict`, `verdictReason`, `liveMatchesCount`, `deadMatchesCount`, `exactMatchesCount`, `exactLiveMatchesCount`, `strongSimilarLiveCount`, `weakSimilarLiveCount`, `cautionFlagCount`, `pendingLiveMatchesCount`, `totalMatchesCount`, `topConflicts` (up to 5: serial / name / status / classes / similarity / sourceUrl), `disclaimer` ("not legal advice", heuristic — not a likelihood-of-confusion analysis).
- New row kind `recordType` (`trademark` | `clearance-summary`); summary rows are emitted first, then the matching trademark records.
- Multi-term match tracking: a record returned by several search terms is counted for each of those terms (USPTO and EUIPO).
- Dataset schema: new **Clearance Summary** view (existing 3 views kept: overview, deadlines, watch) + 16 new fields; `output_schema.json` gains a `clearance` link (`?view=clearanceSummary`).
- Live evidence: `sample_clearance_output.json` — `NIKE` → `CONFLICT`, `ZXQVK9921TEST` → `CLEAR`.

### Changed — discoverability basics + honest positioning

- Title: **"USPTO Trademark Renewal, Office Action & Deadline Monitor (No API Key)"** (was "Trademark Search & Monitor — USPTO (+ EUIPO official API)"); added `seoTitle` / `seoDescription`.
- `.actor/actor.json`: `categories` = `["BRAND_MONITORING", "GOVERNMENT_AND_PUBLIC_DATA", "DEVELOPER_TOOLS", "MCP_SERVER"]`. Validated against the official Apify category list (`apify-shared-js` `actor_categories.ts`); `MCP_SERVERS` is a legacy alias accepted only by the Store API filter — the current official ID `MCP_SERVER` is used instead. Icon reference `icon: "./icon.png"` added.
- New 512×512 flat-vector icon `.actor/icon.png` (white shield + clock ring + amber check; Pillow 4× supersampling) with SVG source `.actor/icon.svg` and generator `scripts/make_icon.py`.
- `README.md` / `docs/LISTING_GUIDE.md`: repositioned around Monitor / Watch / Renewal / Office Action / Deadline / No API Key; added **`## MCP usage`** (remote `https://mcp.apify.com?tools=USERNAME/trademark-intelligence`, local `npx @apify/actors-mcp-server --tools ...`, agent prompts); EUIPO relabelled **Beta (Bring Your Own Free Official API Key)**; **TMview not supported** stated; USPTO public-data source and "not legal advice" notice kept.

### Changed — free-plan $0 defence + pricing events

- Plan detection from official Apify env vars (`APIFY_IS_AT_HOME`, `APIFY_USER_IS_PAYING`) in `config.detect_user_plan()`: a free-plan user (`APIFY_IS_AT_HOME=1`, `APIFY_USER_IS_PAYING != 1`) is automatically capped to `freeTierMaxResults` rows (new input, default **15**) and the per-query ceiling is lowered to the same value. The cap is reported in `RUN_SUMMARY.planLimits` (`tier`, `freeTierCapApplied`, `rowsEmitted`, `rowsSkippedByCap`, `capReached`, `reason`) and as a warning. Local/paid runs are not capped; testable via env simulation.
- `maxResultsPerQuery` default lowered **50 → 20**.
- New `.actor/pricing.json` (PAY_PER_EVENT) and `src/billing.py`: added low-price **`trademark-changed`** event ($0.003 / $3 per 1K) for watch `CHANGED` records; `NEW`, full lookups and clearance verdict rows are billed as `trademark-record` ($0.006 / $6 per 1K). `src/main.py` routes every push through `charge_event_for(record)` and records `chargeEvents` in `RUN_SUMMARY`.
- Clearance-verdict charging policy documented: one `clearance-summary` row = one `trademark-record` charge, no separate/hidden event.

### Changed — docs & validation

- `docs/PRELAUNCH_CHECKLIST.md`: data-source terms review, v2 checks, live validation results, publish steps and post-publish checks.
- Tests: new `tests/test_clearance.py`, `tests/test_v2_plan_billing.py`, `tests/test_v2_docs_assets.py`; updated schema/sample tests. Live validation script adds scenario **F (clearance)**, **G (free-plan env cap)** and **D2 (forced CHANGED → trademark-changed regression)**.

## [1.0.0] — 2026-12-22 — initial build

- USPTO Trademark Search (tmsearch, endpoint discovery) + TSDR detail, optional EUIPO official API client.
- Normalized status groups (14), risk flags with dated `riskNotes`, renewal/maintenance deadlines, TTAB proceedings, watch mode (`watchMode` / `onlyChanges` / `stateKey`), dataset views overview / deadlines / watch.
- 53 unit tests, live validation scenarios A–E, `sample_output.json` (12 records).
