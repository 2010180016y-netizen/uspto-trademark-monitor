# Pre-release Validation — Trademark Intelligence (USPTO + EUIPO official API) v2

> Validation snapshot: 2026-12-22. Local build and live USPTO validation only — no Apify account, billing or Store publish was performed.
> Related: `CHANGELOG.md`, `docs/LISTING_GUIDE.md`, `validation_report.json`

## 1. Data sources — access, blocking and terms (measured)

| Source | Keyless access | Blocking / auth | Terms assessment | Status |
|---|---|---|---|---|
| **USPTO Trademark Search** (`tmsearch.uspto.gov/prod-stage-v1-0-0/tmsearch`) | 200, no key | CloudFront/S3; WAF script loads but the API returns 200. 10 sequential calls at 0.4s had no 429/block; median 0.33s | U.S. federal public domain (17 U.S.C. §105). "high numbers of accesses … may be denied access" → 350ms sequential pacing, 10K window, attribution | **Adopted (default)** — endpoint discovered from `configuration.json` at runtime |
| **USPTO TSDR detail** (`tmsearch.uspto.gov/tsdr-api-v1-0-0/tsdr-api?serialNumber=`) | 200 | None (the old `tsdrapi.uspto.gov` needs a 401 key → not used) | Same public data | **Adopted (includeDetails=true)** |
| **USPTO Open Data Portal / Bulk** (`api.uspto.gov`, `developer.uspto.gov`) | 401 Unauthorized | Free API key required | Official API, not used in this version | Not adopted (future option) |
| **EUIPO eSearch unofficial backend** (`/copla/ctmsearch/json`, `/copla/trademark/data/{n}`) | 200 with cookie+Referer, 302/connection reset without | F5 ASM (TS cookie required) | **Explicitly disallowed**: `robots.txt` `disallow: /eSearch/`, Legal notices `TDM-RESERVATION: 1` | **Not adopted (terms risk)** |
| **EUIPO official Trademark Search API** (`api.euipo.europa.eu/trademark-search`) — **Beta** | OAuth2 client_credentials + `X-IBM-Client-Id` | Free EUIPO account → register app → subscribe to Trademark search (sandbox ~1 day, production up to 1 week+) | Official API, free. **Bring your own free official API key** | **Optional path (Beta)** when the user supplies Client ID/Secret |
| **TMview** (`www.tmdn.org`) | TCP 443 connection timeout (3 attempts, 20–60s) | Unreachable from the validation environment | — | **Marked not supported** (README, listing guide, actor.json) |

Summary: the default USPTO path is keyless, public-domain and unblocked; EUIPO is supported only through its official API with the user's own free key (Beta); TMview is declared not supported. The EUIPO official API could not be called live without credentials (OpenAPI 1.1.0 spec + MockTransport unit tests only).

## 2. Test results (v2)

### 2-1. Unit tests (no network)
- `python3 -m pytest tests -q` → **81 passed**
- 53 existing + 28 new v2 tests:
  - `tests/test_clearance.py` — similarity classes, 4 verdicts (CLEAR, CONFLICT, DEAD_ONLY, REVIEW), counts, `topConflicts` (max 5, sorted), `includeClearRows` on/off, summary fields, `disclaimer` ("not legal advice").
  - `tests/test_v2_plan_billing.py` — `detect_user_plan` (local/free/paid), `charge_event_for` / `count_charge_events` (CHANGED → `trademark-changed`; NEW, normal and clearance rows → `trademark-record`), `pricing.json` ↔ config consistency, input defaults (`maxResultsPerQuery` 20, `clearanceMode` false, `includeClearRows` true, `freeTierMaxResults` 15), pipeline multi-term clearance matching, **free-tier env simulation cap** (`APIFY_IS_AT_HOME=1` / `APIFY_USER_IS_PAYING=0`), paid/local uncapped, watch CHANGED billing.
  - `tests/test_v2_docs_assets.py` — actor.json title keywords, official Apify category IDs, 512×512 PNG icon, dataset 4 views (Clearance Summary added), README `## MCP usage` / EUIPO Beta / TMview not supported, listing guide, pre-release notes, CHANGELOG.
  - `tests/test_sample_output.py` — live scenarios (D2, F, G included) and `sample_clearance_output.json` schema validation.

### 2-2. Live validation (`python3 -m tests.run_live_validation` → `validation_report.json`, 2026-12-22, 25.3s)

| Scenario | Result | Time | HTTP |
|---|---|---|---|
| A. Wordmarks `NIKE` + `OPENAI`, 5 each + TSDR detail | **10 records**, 13 required fields 10/10 filled, riskLevel MEDIUM 5 / HIGH 4 / LOW 1 | 8.27s | 13/13 **200**, 0 retries |
| B. Serial lookups 99505727, 87178985 | **2 records** (REGISTERED / ABANDONED) | 1.83s | 4/4 200 |
| C. Owner "Nike, Inc." + Nice 25 + registered + newest | **3 records**, all REGISTERED, class 25 | 0.48s | 2/2 200 |
| D. Watch mode twice in a row (OPENAI, live) | run 1 NEW 3 → run 2 onlyChanges **0** (UNCHANGED 3, KV stores 3) | 5.89s | 200 |
| **D2. Watch CHANGED regression** (forced change in a stored snapshot) | onlyChanges emits **1 CHANGED** (`changedFields:["statusGroup"]`, `previousStatusGroup:"OPPOSED"`), billed as **`trademark-changed` ×1** | 2.08s | 200 |
| E. EUIPO selected without credentials | USPTO 1 record OK + EUIPO `skipped` with reason and warning | 0.77s | 200 |
| **F. Clearance mode** `NIKE` + `ZXQVK9921TEST` (5 each, with details) | **7 records** = 2 verdict rows + 5 trademark rows. `NIKE` → **CONFLICT** (live 2, dead 3, exact 5, topConflicts 5: 75977720, 87295796, 72384625, 74449159, 75187260); `ZXQVK9921TEST` → **CLEAR** (0/0/0, topConflicts []) | 4.91s | 200 |
| **G. Free-plan env simulation cap** (`APIFY_IS_AT_HOME=1`, `APIFY_USER_IS_PAYING=0`, `maxResultsPerQuery=10`, `freeTierMaxResults=3`, 2 terms) | matched 6 → **emitted 3 + 3 skipped**. `planLimits`: tier free, freeTierCapApplied true, effectiveMaxResultsPerQuery 3, rowsSkippedByCap 3, capReached true + warning | 1.1s | 200 |

- Response codes: all 200; no 429/403/5xx; 0 retries.
- `sample_output.json` = A(10) + B(2) = **12 records** of real data (`recordType:"trademark"` added).
- `sample_clearance_output.json` = F's **7 records** (2 verdict + 5 trademarks).
- `sample_run_summary.json` = RUN_SUMMARY of run A.
- Local Actor E2E: `APIFY_LOCAL_STORAGE_DIR=.local_storage python3 -m src.main` (sample_input.json) → exit 0; free-plan env simulation (`APIFY_IS_AT_HOME=1 APIFY_USER_IS_PAYING=0`) → exit 0.
- **v2 checks**: (1) 4 clearance verdicts — unit tests + live CONFLICT/CLEAR; (2) free-plan cap — unit + live env simulation; (3) `trademark-changed` billing count — unit + live D2; (4) schema/category validity — unit tests (4 views, category IDs, 512×512 icon).

### 2-3. Local Actor E2E (`python3 -m src.main`)
- `APIFY_LOCAL_STORAGE_DIR=.local_storage python3 -m src.main` (sample_input.json) → "10 record(s) emitted | 2 USPTO search request(s) | 10 TSDR detail(s) | charges: trademark-record×10", exit 0. RUN_SUMMARY: `planLimits.tier="local"`, `freeTierCapApplied=false`, `chargeEvents={"trademark-record":10}`.
- `APIFY_LOCAL_STORAGE_DIR=.local_storage_free APIFY_USER_IS_PAYING=0 python3 -m src.main` (2 terms × `maxResultsPerQuery:10`, details off) → **15 records emitted** | 2 search requests | 0 TSDR details | **free-plan cap 15/15 rows (5 skipped)** | charges: trademark-record×15, exit 0. RUN_SUMMARY: `planLimits.tier="free"`, `freeTierCapApplied=true`, `rowsSkippedByCap=5`, `capReached=true`, `recordsMatched=20`.
- Note: the real `apify` SDK requires a platform run ID when `APIFY_IS_AT_HOME=1`, so local env simulation uses `APIFY_USER_IS_PAYING=0` and the `APIFY_IS_AT_HOME=1` + `APIFY_USER_IS_PAYING=0` combination is covered in unit tests and pipeline scenario G.

### 2-4. Unverified items (honest list)
- **EUIPO official API live call**: no credentials → not verified (spec + mock tests only).
- **Apify platform build/run/PPE deduction**: local runs only; Docker build and `apify push` happen first in the Apify Console.
- **Real platform behaviour of the free-plan cap**: implemented from official `APIFY_IS_AT_HOME` / `APIFY_USER_IS_PAYING` docs and env simulation; verify platform-injected values after publishing.
- **`MCP_SERVER` category label**: in the official category list, but server-actor-only restrictions are unconfirmed (verify in the Store API after publishing). The legacy alias `MCP_SERVERS` is not used.
- **Icon upload**: `.actor/icon.png` (512×512) is ready; Apify icon (`pictureUrl`) upload is Console-only.
- **Per-record platform usage and margin**: measure in the Apify Console after publishing.
- **`trademark-intelligence` store name availability**: unconfirmed (alternatives listed in the listing guide).
- **TMview**: unreachable → marked not supported.

## 3. Publish steps (Apify Console)

1. **Sign in to Apify Console** (existing account; a paid plan is not required to publish — developer revenue comes from runs by paying Apify users).
2. **Create the Actor**: Console → Actors → **Create new** → empty/Python template, name `trademark-intelligence`.
   - Source option A (recommended): connect this GitHub repository via Actor → **Source → Git integration** (or `apify push`). `.dockerignore` already excludes `_research/`, `tests/`, samples and docs from the image.
   - Source option B: paste `.actor/`, `src/`, `scripts/`, `Dockerfile`, `requirements.txt`, `README.md`, `CHANGELOG.md` in the Console Source editor.
3. **Settings**: copy Title / Description / SEO fields from `docs/LISTING_GUIDE.md` §1; verify categories (`BRAND_MONITORING`, `GOVERNMENT_AND_PUBLIC_DATA`, `DEVELOPER_TOOLS`, `MCP_SERVER`); **upload `.actor/icon.png` (512×512) in the Console**.
4. **Pricing → Pay per event** (match `.actor/pricing.json`):
   - `trademark-record` = **$0.006 / record** (primary; optional volume tiers: BRONZE/FREE $0.006, SILVER $0.0055, GOLD $0.005)
   - `trademark-changed` = **$0.003 / record** (watch CHANGED only)
   - `apify-actor-start` = Apify default
   - Clearance summary rows are billed as `trademark-record` (no separate event).
5. **Test run**: paste `sample_input.json` as Input and Run. Expected: 10 records, 2 searches + 10 details, success. Check `Trademarks overview` and `Renewals & deadlines` dataset views and RUN_SUMMARY.
   - **Clearance run**: `{"searchTerms":["NIKE","ZXQVK9921TEST"],"clearanceMode":true,"maxResultsPerQuery":5}` → 7 rows (2 verdicts + 5 trademarks); `Clearance Summary` view shows NIKE=`CONFLICT`, ZXQVK9921TEST=`CLEAR`.
   - **Watch run**: `{"searchTerms":["OPENAI"],"watchMode":true,"onlyChanges":true}` twice → run 1 NEW, run 2 0 rows.
6. **Publish to Store**: final README check ("not legal advice", "public service behind USPTO's Trademark Search site", EUIPO **Beta / bring your own free official API key**, **TMview not supported**, free-plan cap) → publish.
7. **(Optional) Observation schedule**: a daily watch run (`watchMode:true, onlyChanges:true, searchTerms:["OPENAI"]`) for 14 days to collect success rate and errors.

## 4. Post-publish checks

- Confirm the first platform build succeeds and a test run returns 10 records.
- Confirm PPE events `trademark-record` and `trademark-changed` appear in the run's event log and billing.
- Confirm the MCP endpoint `https://mcp.apify.com?tools=YOUR_USERNAME/trademark-intelligence` lists the Actor tools.
- Confirm the free-plan cap behaviour with a free-plan test account (`RUN_SUMMARY.planLimits.tier = "free"`).
- Verify the `MCP_SERVER` category and the icon appear on the Store page.
