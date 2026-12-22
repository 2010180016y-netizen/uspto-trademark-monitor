# Pre-release Validation — Trademark Intelligence (USPTO + EUIPO official API) v3

> Validation snapshot: 2026-12-22. Local build and live USPTO validation only — no Apify account, billing or Store publish was performed by this build.
> Related: `CHANGELOG.md`, `docs/LISTING_GUIDE.md`, `validation_report.json` (v2 scenarios A–G), `validation_report_v3.json` (v3 scenarios H–L)

## 1. Data sources — access, blocking and terms (measured)

| Source | Keyless access | Blocking / auth | Terms assessment | Status |
|---|---|---|---|---|
| **USPTO Trademark Search** (`tmsearch.uspto.gov/prod-stage-v1-0-0/tmsearch`) | 200, no key | CloudFront/S3; WAF script loads but the API returns 200. 10 sequential calls at 0.4s had no 429/block; median 0.33s | U.S. federal public domain (17 U.S.C. §105). "high numbers of accesses … may be denied access" → 350ms sequential pacing, 10K window, attribution | **Adopted (default)** — endpoint discovered from `configuration.json` at runtime |
| **USPTO TSDR detail** (`tmsearch.uspto.gov/tsdr-api-v1-0-0/tsdr-api?serialNumber=`) | 200 | None (the old `tsdrapi.uspto.gov` needs a 401 key → not used) | Same public data | **Adopted (includeDetails=true)** |
| **USPTO TSDR mark drawing image** (`tsdr.uspto.gov/img/{serial}/large`) — v3 | 200 `image/png`, no key | None (unknown serial → 404) | Same public USPTO data | **Adopted (`markImageUrl`, URL only — not fetched during a run)** — 2026-12-22: 6/6 real serials returned 200 PNG (live and dead), unknown serial 99999999 → 404 |
| **USPTO Open Data Portal / Bulk** (`api.uspto.gov`, `developer.uspto.gov`) | 401 Unauthorized | Free API key required | Official API, not used in this version | Not adopted (future option) |
| **EUIPO eSearch unofficial backend** (`/copla/ctmsearch/json`, `/copla/trademark/data/{n}`) | 200 with cookie+Referer, 302/connection reset without | F5 ASM (TS cookie required) | **Explicitly disallowed**: `robots.txt` `disallow: /eSearch/`, Legal notices `TDM-RESERVATION: 1` | **Not adopted (terms risk)** |
| **EUIPO official Trademark Search API** (`api.euipo.europa.eu/trademark-search`) — **Beta** | OAuth2 client_credentials + `X-IBM-Client-Id` | Free EUIPO account → register app → subscribe to Trademark search (sandbox ~1 day, production up to 1 week+) | Official API, free. **Bring your own free official API key** | **Optional path (Beta)** when the user supplies Client ID/Secret |
| **TMview** (`www.tmdn.org`) | TCP 443 connection timeout (3 attempts, 20–60s) | Unreachable from the validation environment | — | **Marked not supported** (README, listing guide, actor.json) |

Summary: the default USPTO path is keyless, public-domain and unblocked; EUIPO is supported only through its official API with the user's own free key (Beta); TMview is declared not supported. The EUIPO official API could not be called live without credentials (OpenAPI 1.1.0 spec + MockTransport unit tests only).

## 2. Test results (v3)

### 2-1. Unit tests (no network)
- `python3 -m pytest tests -q` → **145 passed**
- 81 tests through v2 + 64 new v3 tests:
  - `tests/test_similarity.py` — `normalize_mark`, Jaro-Winkler reference values (MARTHA/MARHTA 0.9611 …), Soundex reference examples (Robert/Rupert R163, Ashcraft A261, Tymczak T522, Pfister P236), Nice-class Jaccard overlap, HIGH/MEDIUM/LOW band boundaries (85 / 65), NIKE MIND vs NIKE → HIGH, identical → 100, Korean mark → phonetic null, empty input → 0, `apply_similarity` field attachment.
  - `tests/test_notify.py` — webhook URL validation (4 public https accepted; 18 rejected: http, ftp, file, localhost, 127.0.0.1, 10/172.16/192.168, 169.254.169.254, [::1], 0.0.0.0, 2130706433, metadata.google.internal, *.local, *.internal, embedded credentials), Slack detection, `upcoming_deadlines` filter/sort/limit, generic JSON and Slack payload keys (`event`, `runSummary`, `changesCount`, `newCount`, `changedCount`, `upcomingDeadlines`), `httpx.MockTransport` for 200 / 500 / timeout exception (never raises), unsafe URL → no network call.
  - `tests/test_v3_features.py` — v3 input defaults/validation; `newFilingsDays` auto `filedFrom`, explicit `filedFrom` precedence, USPTO query range; `firstRunMode=baseline` run 1 → 0 rows + snapshot saved, run 2 → UNCHANGED, run 3 → CHANGED (`trademark-changed` ×1); `emitAll` backward compatibility; empty baseline then normal emission; `referenceMark` scores and `referenceNiceClasses` override; clearance `topConflicts[].similarityScore`; `ownerNames[]` two owners, `matchedOwner`, duplicate serial de-duplication, `stateKey` watch, EUIPO `applicants.name`; `markImageUrl` (USPTO URL / EUIPO null); webhook sent, Slack payload, onlyChanges skip, sender exception still succeeds, URL redacted; dataset schema v3 fields, `similarityRanking` view, actor.json 3.0.
  - `tests/test_v3_docs_assets.py` — README v3 features and the 4 vertical presets, CHANGELOG `[3.0.0]`, actor.json v3 metadata, `examples/` + `sample_v3_watch_webhook.json` accepted by `resolve_input`, live samples match the dataset schema (scores, `matchedOwner`), `validation_report_v3.json` scenarios H–L.
  - The 81 v2 tests pass unchanged except the actor version assertion in `tests/test_v2_docs_assets.py`, updated from 2.x to 3.x. `test_sample_output.py` (v2 scenarios A–G, `validation_report.json`) is unchanged and passing.

### 2-2. Live validation — v2 scenarios (`python3 -m tests.run_live_validation` → `validation_report.json`, 2026-12-22, 25.3s)

| Scenario | Result | Time | HTTP |
|---|---|---|---|
| A. Wordmarks `NIKE` + `OPENAI`, 5 each + TSDR detail | **10 records**, 13 required fields 10/10 filled, riskLevel MEDIUM 5 / HIGH 4 / LOW 1 | 8.27s | 13/13 **200**, 0 retries |
| B. Serial lookups 99505727, 87178985 | **2 records** (REGISTERED / ABANDONED) | 1.83s | 4/4 200 |
| C. Owner "Nike, Inc." + Nice 25 + registered + newest | **3 records**, all REGISTERED, class 25 | 0.48s | 2/2 200 |
| D. Watch mode twice in a row (OPENAI, live) | run 1 NEW 3 → run 2 onlyChanges **0** (UNCHANGED 3, KV stores 3) | 5.89s | 200 |
| **D2. Watch CHANGED regression** (forced change in a stored snapshot) | onlyChanges emits **1 CHANGED**, billed as **`trademark-changed` ×1** | 2.08s | 200 |
| E. EUIPO selected without credentials | USPTO 1 record OK + EUIPO `skipped` with reason and warning | 0.77s | 200 |
| **F. Clearance mode** `NIKE` + `ZXQVK9921TEST` (5 each, with details) | **7 records** = 2 verdict rows + 5 trademark rows. `NIKE` → **CONFLICT**, `ZXQVK9921TEST` → **CLEAR** | 4.91s | 200 |
| **G. Free-plan env simulation cap** | matched 6 → **emitted 3 + 3 skipped**; `planLimits.freeTierCapApplied` true | 1.1s | 200 |

- Response codes: all 200; no 429/403/5xx; 0 retries.
- `sample_output.json` = A(10) + B(2) = **12 records** of real data. `sample_clearance_output.json` = F's **7 records**. `sample_run_summary.json` = RUN_SUMMARY of run A.

### 2-2b. Live validation — v3 scenarios (`python3 -m tests.run_live_validation_v3` → `validation_report_v3.json`, `sample_v3_similarity_output.json`, `sample_v3_owner_watch.json`, 2026-12-22)

| Scenario | Result | Time |
|---|---|---|
| **H. `markImageUrl` probe** `https://tsdr.uspto.gov/img/{serial}/large` × 7 | 6/6 real serials (**99505727, 87178985, 87295796, 85916590, 97238896, 99419660**) → **HTTP 200 `image/png`** with PNG magic (2,513–6,741 bytes; live and dead marks); unknown 99999999 → **404** `text/html` | 3.2s |
| **I. `referenceMark` similarity scoring** (NIKE search ×5 + serial 99505727, referenceMark `NIKE MIND`, referenceNiceClasses [25]) | **6 records all scored**. `USPTO:99505727 NIKE MIND` → **100 / HIGH** (JW 1.0, phonetic 1.0, class 1.0); five NIKE marks in other classes → **74–77 / MEDIUM** (class 0–0.167). Bands HIGH 1, MEDIUM 5, LOW 0 | 1.4s |
| **J. `newFilingsDays` + `firstRunMode: baseline` run 1 / run 2** (NIKE, `newFilingsDays: 180` → filedFrom 2026-06-25, watch + onlyChanges) | run 1: **0 emitted, $0** (`firstRunBaseline:true`, `firstRunBaselineSavedCount:2`, `rowsSkippedByFirstRunBaseline:2`, snapshot 2 records, `chargeEvents:{}`) / run 2: not a baseline (`firstRun:false`), **UNCHANGED 2, CHANGED 0, 0 emitted** | 1.2s |
| **K. `ownerNames[]` two owners in one run** (`Nike, Inc.` + `OpenAI OpCo, LLC`, 2 each) | 2 searches → **4 records** (0 duplicate serials), `matchedOwner` Nike, Inc. 2 / OpenAI OpCo, LLC 2, `recordsByOwner` matches | 1.1s |
| **L. Webhook notification** (Slack URL, in-process mock sender — **0 external POSTs**) | Slack `{"text": …}` captured, `notification.sent:true`, `statusCode:200`, `payloadKind:"slack"`, `RUN_SUMMARY.input.notifyWebhookUrl == "[redacted]"`, token absent from the summary JSON | 0.6s |

- **Honest note**: on 2026-12-22 a 30-day window (`filedFrom` 2026-11-22) returned 0 hits for NIKE and OPENAI in the public tmsearch index (the newest indexed `filedDate` was observed around 2026-09); the baseline demonstration therefore uses a 180-day window (2 records). The 30-day example (`examples/04`) fills in as the index catches up.
- **Unverified**: no real external Slack / webhook delivery was performed (mock sender + MockTransport unit tests only). Failure handling (500 / timeout / exception) is covered by unit tests.

### 2-3. Local Actor E2E (`python3 -m src.main`)
- `APIFY_LOCAL_STORAGE_DIR=.local_storage python3 -m src.main` (sample_input.json) → "10 record(s) emitted | 2 USPTO search request(s) | 10 TSDR detail(s) | charges: trademark-record×10", exit 0.
- `APIFY_LOCAL_STORAGE_DIR=.local_storage_free APIFY_USER_IS_PAYING=0 python3 -m src.main` (2 terms × `maxResultsPerQuery:10`, details off) → **15 records emitted**, **free-plan cap 15/15 rows (5 skipped)**, exit 0.
- Note: the real `apify` SDK requires a platform run ID when `APIFY_IS_AT_HOME=1`, so local env simulation uses `APIFY_USER_IS_PAYING=0` and the `APIFY_IS_AT_HOME=1` + `APIFY_USER_IS_PAYING=0` combination is covered in unit tests and pipeline scenario G.

### 2-4. Unverified items (honest list)
- **EUIPO official API live call**: no credentials → not verified (spec + mock tests only). EUIPO `similarityScore` is therefore not live-tested.
- **Apify platform build/run/PPE deduction**: local runs only; Docker build and `apify push` happen first in the Apify Console.
- **Real platform behaviour of the free-plan cap**: implemented from official `APIFY_IS_AT_HOME` / `APIFY_USER_IS_PAYING` docs and env simulation; verify platform-injected values after publishing.
- **Real external Slack / webhook delivery**: not performed (mock sender / MockTransport only). The SSRF guard is hostname / IP-literal level; DNS rebinding is not defended against.
- **Similarity score**: transparent text heuristic (Jaro-Winkler + Soundex + Nice overlap), not a likelihood-of-confusion analysis. Soundex applies to Latin-script marks only.
- **`markImageUrl`**: a plain URL (not fetched during the run); some serials (e.g. some Madrid-based records) may return 404 when USPTO publishes no image.
- **`MCP_SERVER` category label**: in the official category list, but server-actor-only restrictions are unconfirmed (verify in the Store API after publishing). The legacy alias `MCP_SERVERS` is not used.
- **Icon upload**: `.actor/icon.png` (512×512) is ready; Apify icon (`pictureUrl`) upload is Console-only.
- **Per-record platform usage and margin**: measure in the Apify Console after publishing.
- **`trademark-intelligence` store name availability**: unconfirmed (alternatives listed in the listing guide).
- **TMview**: unreachable → marked not supported.

## 3. Publish steps (Apify Console)

1. **Sign in to Apify Console** (existing account; a paid plan is not required to publish — developer revenue comes from runs by paying Apify users).
2. **Create the Actor**: Console → Actors → **Create new** → empty/Python template, name `trademark-intelligence`.
   - Source option A (recommended): connect this GitHub repository via Actor → **Source → Git integration** (or `apify push`). `.dockerignore` already excludes `tests/`, samples and docs from the image.
   - Source option B: paste `.actor/`, `src/`, `scripts/`, `Dockerfile`, `requirements.txt`, `README.md`, `CHANGELOG.md` in the Console Source editor.
3. **Settings**: copy Title / Description / SEO fields from `docs/LISTING_GUIDE.md` §1; verify categories (`BRAND_MONITORING`, `GOVERNMENT_AND_PUBLIC_DATA`, `DEVELOPER_TOOLS`, `MCP_SERVER`); **upload `.actor/icon.png` (512×512) in the Console**.
4. **Pricing → Pay per event** (match `.actor/pricing.json`):
   - `trademark-record` = **$0.006 / record** (primary; optional volume tiers: BRONZE/FREE $0.006, SILVER $0.0055, GOLD $0.005)
   - `trademark-changed` = **$0.003 / record** (watch CHANGED only)
   - `apify-actor-start` = Apify default
   - Clearance summary rows are billed as `trademark-record` (no separate event). v3 features (similarity, owner watchlist, mark image URL, notifications) add no charge; a `firstRunMode: "baseline"` first run emits 0 rows and bills $0.
5. **Test run**: paste `sample_input.json` as Input and Run. Expected: 10 records, 2 searches + 10 details, success. Check `Trademarks overview` and `Renewals & deadlines` dataset views and RUN_SUMMARY.
   - **Clearance run**: `{"searchTerms":["NIKE","ZXQVK9921TEST"],"clearanceMode":true,"maxResultsPerQuery":5}` → 7 rows; `Clearance Summary` view shows NIKE=`CONFLICT`, ZXQVK9921TEST=`CLEAR`, and `topConflicts[].similarityScore` is present.
   - **Watch run**: `{"searchTerms":["OPENAI"],"watchMode":true,"onlyChanges":true}` twice → run 1 NEW, run 2 0 rows.
   - **v3 run**: paste `sample_v3_watch_webhook.json` (replace the Slack URL placeholder) — run 1 saves a baseline with 0 rows, or paste `examples/01_amazon_brand_registry_check.json` — records carry `similarityScore` / `similarityBand`, `markImageUrl`, and the `Similarity ranking` view is populated.
6. **Publish to Store**: final README check ("not legal advice", "public service behind USPTO's Trademark Search site", EUIPO **Beta / bring your own free official API key**, **TMview not supported**, free-plan cap) → publish.
7. **(Optional) Observation schedule**: a daily watch run (`watchMode:true, onlyChanges:true, firstRunMode:"baseline", searchTerms:["OPENAI"]`) for 14 days to collect success rate and errors.

## 4. Post-publish checks

- Confirm the first platform build succeeds and a test run returns 10 records.
- Confirm PPE events `trademark-record` and `trademark-changed` appear in the run's event log and billing.
- Confirm the MCP endpoint `https://mcp.apify.com?tools=YOUR_USERNAME/trademark-intelligence` lists the Actor tools.
- Confirm the free-plan cap behaviour with a free-plan test account (`RUN_SUMMARY.planLimits.tier = "free"`).
- Confirm the `Similarity ranking` view and `topConflicts[].similarityScore` render in the Apify dataset UI.
- Verify the `MCP_SERVER` category and the icon appear on the Store page.
