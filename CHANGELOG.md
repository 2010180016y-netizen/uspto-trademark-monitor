# Changelog — Trademark Intelligence (USPTO + EUIPO official API)

All notable changes to this Actor. Format follows Keep a Changelog; versions match `.actor/actor.json` `version`.

## [3.0.0] — 2026-12-22 — v3: similarity scoring, new-filings feed + first-run baseline, Slack/webhook alerts, bulk owner watchlist, mark images, 4 vertical presets

Major iteration closing the remaining high-score backlog of the 2026-12-22 strategic review (§6-2 #6–#10, #13): reference-mark similarity scoring, a new-filings feed with a first-run baseline, Slack / webhook alerts, a bulk owner watchlist, USPTO mark image URLs and four vertical Quick Start presets. All new features use the Python standard library plus the existing `httpx` client — no new dependency.

### Added — similarity scoring (backlog #10)

- New module `src/similarity.py`: `jaro_winkler`, `soundex` (American Soundex, Latin script), `nice_class_overlap` (Jaccard), `score_similarity` and `apply_similarity`.
- New inputs `referenceMark` (string, optional) and `referenceNiceClasses` (array, optional — empty reuses `niceClasses`). When `referenceMark` is set every trademark row gets `similarityScore` (0–100: Jaro-Winkler 60% · Soundex 20% · Nice-class overlap 20%, weights re-normalised over the available components), `similarityBand` (`HIGH` ≥ 85 / `MEDIUM` ≥ 65 / `LOW`), and `similarityDetail` (`jaroWinkler`, `phoneticMatch`, `soundexReference`, `soundexCandidate`, `niceClassOverlap`, normalised texts).
- `clearance.py`: every `topConflicts` entry now also carries a 0–100 `similarityScore` and `similarityBand` between the search term and the mark name (supplementary evidence). The `exact/contains/starts_with` search contract and the verdict logic are unchanged.
- New dataset view **Similarity ranking** (`?view=similarityRanking`) and `output_schema.json` link `similarity`; overview view gains `similarityScore` / `similarityBand`. `RUN_SUMMARY.similarity` reports the reference mark, classes, records scored and band counts.

### Added — new-filings feed + first-run baseline (backlog #7)

- New input `newFilingsDays` (1–365): sets `filedFrom` = today (UTC) − N days automatically; an explicit `filedFrom` wins. Sent to USPTO and EUIPO queries.
- New input `firstRunMode` (`emitAll` | `baseline`, default `emitAll`): with `watchMode: true` and no previous snapshot, `baseline` stores the snapshot only and emits/charges **0 rows**; `RUN_SUMMARY.firstRunBaseline: true`, `firstRunBaselineSavedCount` and `counts.rowsSkippedByFirstRunBaseline` report it. Without `watchMode` the mode is ignored with a warning.

### Added — Slack / webhook notifications (backlog #8)

- New module `src/notify.py` (pure `httpx`): `validate_webhook_url` (HTTPS only; rejects localhost, `*.local` / `*.internal`, private / loopback / link-local / reserved IP literals, numeric IP tricks, embedded credentials), `is_slack_webhook`, `upcoming_deadlines`, `build_payload`, `post_webhook`.
- New inputs `notifyWebhookUrl`, `notifyOnlyOnChanges` (default `true`), `notifyIncludeDeadlines` (default `true`). One POST after emission: Slack incoming webhook → `{"text": …}`; other endpoints → `{event, runSummary, changesCount, newCount, changedCount, upcomingDeadlines}` (top 10 deadline-bearing rows).
- 10 s timeout, no retries, no redirects; a failed notification is recorded in `RUN_SUMMARY.notification` and as a warning but never fails the run. The webhook URL is redacted from `RUN_SUMMARY.input`.

### Added — bulk owner portfolio watchlist (backlog #9)

- New inputs `ownerNames` (array, up to 100) and `ownerName` (single string, merged + de-duplicated). Each owner is queried in the owner field (USPTO `ownerName`, EUIPO `applicants.name`) in the same run; records are de-duplicated by serial / application number and tagged with `matchedOwner`. `RUN_SUMMARY.owners` reports `watchlist`, `queries` and `recordsByOwner`. Works with `watchMode` + `stateKey`.

### Added — USPTO mark image URL (backlog #13, live-verified)

- `markImageUrl` = `https://tsdr.uspto.gov/img/<serialNumber>/large` on every USPTO record (null for EUIPO). Live probe 2026-12-22: HTTP 200 `image/png` for 6/6 real serials (99505727, 87178985, 87295796, 85916590, 97238896, 99419660 — live and dead marks, keyless); unknown serial → HTTP 404; image content verified (e.g. serial 99505727 → "NIKE MIND" drawing, 260×108 PNG).

### Added — vertical presets & docs (backlog #6)

- README: new `## v3.0.0 features` section (similarity, newFilingsDays, firstRunMode, notifyWebhookUrl, ownerNames[], markImageUrl — usage + limits) and `## Vertical quick-start presets (v3)` with 4 copy-paste presets: Amazon Brand Registry check, Etsy/KDP product-name clearance, US portfolio renewal & office-action watchtower, small IP firm competitor watchlist.
- `examples/` with the 4 preset JSON files and `sample_v3_watch_webhook.json`; input reference, example output, pricing, limitations and local-development sections updated.
- `.actor/actor.json`: `version` → `3.0`, description/seoDescription mention similarity scoring, new-filings feed, owner watchlist and Slack/webhook alerts; title, categories and icon unchanged.
- `.actor/input_schema.json`: 9 new inputs (`ownerName`, `ownerNames`, `newFilingsDays`, `firstRunMode`, `referenceMark`, `referenceNiceClasses`, `notifyWebhookUrl`, `notifyOnlyOnChanges`, `notifyIncludeDeadlines`). `.actor/dataset_schema.json`: new fields `markImageUrl`, `matchedOwner`, `similarityScore`, `similarityBand`, `similarityDetail`, new view `similarityRanking`. `.actor/output_schema.json`: `similarity` link.
- Tests: `tests/test_similarity.py`, `tests/test_notify.py`, `tests/test_v3_features.py`; v2 docs/assets test updated for version 3 and v3 schema. Live validation script `tests/run_live_validation_v3.py` → `validation_report_v3.json`, `sample_v3_similarity_output.json`, `sample_v3_owner_watch.json`. `docs/PRELAUNCH_CHECKLIST.md` and `docs/LISTING_GUIDE.md` updated for v3.

### Unchanged (v2 regression)

- Clearance verdict rows (`CLEAR` / `CONFLICT` / `DEAD_ONLY` / `REVIEW`), free-plan cap (`freeTierMaxResults`, default 15 rows), `trademark-changed` ($0.003) vs `trademark-record` ($0.006) pay-per-event routing, MCP usage section, `categories`, 512×512 icon, EUIPO Beta (own free key) + "TMview not supported" notices.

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
