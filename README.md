# USPTO Trademark Renewal, Office Action & Deadline Monitor (No API Key)

**Monitor** US trademarks without a login or API key: a **renewal, Section 8/15 and office-action deadline watchtower** on top of the public service behind USPTO's own Trademark Search site and the official TSDR status record. Every run returns one flat schema with **normalized status groups, date-aware risk flags, renewal/maintenance deadlines and a snapshot fingerprint for scheduled change watch** — add `watchMode: true` and a daily schedule and you only see what is **new or changed** since yesterday. Turn on **clearance mode** and each search term also gets a one-row **CLEAR / CONFLICT / DEAD_ONLY / REVIEW** screening verdict. AI agents can call it as a tool through the **Apify MCP server** (`## MCP usage` below).

**v3.0.0 adds:** reference-mark **similarity scoring** (`referenceMark` → `similarityScore` 0–100, Jaro-Winkler + Soundex + Nice-class overlap), a **new-filings feed** (`newFilingsDays`) with a **first-run baseline** (`firstRunMode: "baseline"`) so a fresh watch does not start with a charge spike, built-in **Slack / webhook notifications** (`notifyWebhookUrl`), a **bulk owner portfolio watchlist** (`ownerNames[]`), **USPTO mark image URLs** (`markImageUrl`), and four vertical **Quick Start presets**.

European Union trademarks can be added through the **official EUIPO Trademark Search API — Beta (bring your own free official API key)**. **TMview is not supported.**

Built for trademark attorneys and paralegals, brand-protection teams, Amazon Brand Registry sellers, IP researchers, and AI agents that need structured, citable register data.

> Public register data for information and research only — **not legal advice**. Verify with the official register before acting. USPTO data is a U.S. Government work in the public domain (17 U.S.C. §105) and is acknowledged as *Source: United States Patent and Trademark Office (USPTO)*. EUIPO data is read through the official EUIPO Trademark Search API under the EUIPO API Conditions of Use.

---

## Why this Actor — the deadline & change watchtower

A one-off search is free on the USPTO website. What the free site cannot do is **watch for you**:

* **Deadlines before they bite** — `renewalDate`, `maintenanceDeadlineWithoutFee`, `maintenanceDeadlineWithFee`, `nextFormToFile` and the `RENEWAL_DUE_SOON` / `RENEWAL_OVERDUE` / `MAINTENANCE_OVERDUE` / `EXPIRY_SOON` risk flags, all with a dated `riskNotes` entry.
* **Office action, opposition and suspension signals** — `OFFICE_ACTION`, `SUSPENDED`, `RESPONSE_DUE`, `OPPOSITION_PENDING`, `PROCEEDING_PENDING` (active TTAB proceedings only), `CANCELLATION_PENDING`, `APPEAL_PENDING`.
* **What changed since yesterday** — `watchMode` + `onlyChanges` compares the run with the stored snapshot and labels each record `NEW` / `CHANGED` / `UNCHANGED` with `changedFields` and `previousStatusGroup`. Changed records are billed at half price (`trademark-changed`, $3 / 1K).
* **One-row clearance screening** — `clearanceMode` adds a per-term `CLEAR` / `CONFLICT` / `DEAD_ONLY` / `REVIEW` verdict row with match counts and the top conflicts (each conflict now also carries a 0–100 `similarityScore`).
* **Look-alike ranking (v3)** — set `referenceMark` (and optional `referenceNiceClasses`) and every matched mark gets `similarityScore` (0–100) and `similarityBand` (`HIGH` / `MEDIUM` / `LOW`) from Jaro-Winkler text similarity, Soundex phonetic match and Nice-class overlap.
* **New-filings feed & first-run baseline (v3)** — `newFilingsDays: 30` follows the newest filings automatically, and `firstRunMode: "baseline"` saves the first snapshot without emitting or charging a single row.
* **Slack / webhook alerts (v3)** — `notifyWebhookUrl` POSTs a Slack message or structured JSON digest (NEW/CHANGED counts + upcoming deadlines) after the run.
* **Bulk owner watchlist (v3)** — `ownerNames[]` audits your portfolio and competitor brands in one run; each record carries `matchedOwner`.
* **Mark images (v3)** — `markImageUrl` links the public USPTO TSDR mark drawing image (HTTP 200 image/png, keyless).
* **Five ready-made dataset views** — **Trademarks overview**, **Renewals & deadlines**, **Watch changes**, **Clearance Summary** and **Similarity ranking**.

---

## What you get

One dataset row per trademark, with:

| Area | Fields |
|---|---|
| Identity | `recordType` (`trademark`), `office`, `recordId`, `snapshotKey`, `trademarkName`, `serialNumber`, `applicationNumber`, `registrationNumber` |
| Status | `statusGroup` (normalized), `statusLive`, `statusCode` (TM5 code / EUIPO enum), `statusDetail`, `statusDescription`, `statusDate` |
| Lifecycle dates | `filingDate`, `registrationDate`, `publicationDate`, `priorityDate`, `renewalDate`, `maintenanceDeadlineWithoutFee`, `maintenanceDeadlineWithFee`, `nextFormToFile`, `expiryDate`, `firstUseAnywhereDate`, `firstUseInCommerceDate` |
| People | `ownerNames`, `owners[]` (name, legal entity, address, citizenship), `attorneyName`, `attorneyEmail` (USPTO of record, public correspondence address), `representativeNames` (EUIPO) |
| Classes & goods | `niceClasses` (1–45), `goodsAndServices` (per class), `goodsAndServicesByClass[]` |
| Mark details | `markType`, `markDescription`, `designCodes`, `filingBasis`, `drawingCodeDescription`, `standardCharacterClaim`, `markDisclaimer`, `usClass` |
| Prosecution | `prosecutionSummary` (last event, counts), optional full `prosecutionHistory`, TTAB `proceedings` (active + total counts), `proceedingsCount`, `proceedingsTotal` |
| Signals | **`riskFlags`**, `riskNotes` (each flag with reason and date), `riskLevel` (HIGH / MEDIUM / LOW / NONE) |
| Monitoring | `changeType` (NEW / CHANGED / UNCHANGED), `changedFields`, `previousStatusGroup`, `fingerprint` |
| Watchlist & similarity (v3) | `matchedOwner` (owner watchlist attribution), `similarityScore` / `similarityBand` / `similarityDetail` (only when `referenceMark` is set) |
| Image (v3) | `markImageUrl` (USPTO TSDR mark drawing image; null for EUIPO) |
| Provenance | `sourceUrl` (official record), `uiUrl`, `dataSources`, `detailEnriched`, `searchTerm`, `searchBy`, `scrapedAt`, `disclaimer` |

Clearance mode adds one extra row per search term (`recordType: "clearance-summary"`) — see [Clearance mode](#clearance-mode--one-verdict-row-per-search-term).

Five ready-made dataset views: **Trademarks overview**, **Renewals & deadlines**, **Watch changes**, **Clearance Summary** (the clearance verdict rows) and **Similarity ranking** (records ordered by `similarityScore`).

### Normalized status groups

`REGISTERED` · `PENDING` · `PUBLISHED_FOR_OPPOSITION` · `OPPOSED` · `APPEALED` · `CANCELLATION_PENDING` · `ABANDONED` · `CANCELLED` · `EXPIRED` · `WITHDRAWN` · `REFUSED` · `SURRENDERED` · `REMOVED_FROM_REGISTER` · `DEAD_OTHER`

### Risk flags (derived only from confirmed register data)

| Flag | Meaning | Source of truth |
|---|---|---|
| `REGISTERED_ACTIVE` | Registered and active | status / `registered` |
| `PENDING_APPLICATION` | Live application, not yet registered | status |
| `PUBLISHED_FOR_OPPOSITION` | Published for opposition | TM5 descriptor / EUIPO status |
| `OPPOSITION_PENDING` | Opposition / proceeding pending | status wording, TTAB proceedings |
| `PROCEEDING_PENDING` | Active TTAB proceeding(s) on file (terminated ones excluded) | TSDR `proceedings` |
| `OFFICE_ACTION` | Office action is the current status or latest file event (≤ 365 days) | status description / prosecution history |
| `SUSPENDED` | Application suspended | status description / prosecution history |
| `RESPONSE_DUE` | USPTO flags a response to an office action as due | maintenance block |
| `RENEWAL_DUE_SOON` | Next maintenance/renewal date ≤ 180 days away | `maintenance.earliestDate` / `latestDateWithoutFee` |
| `RENEWAL_OVERDUE` / `MAINTENANCE_OVERDUE` | Deadline has passed | maintenance block |
| `EXPIRY_SOON` | EUIPO expiry ≤ 180 days away | `expiryDate` |
| `NEW_FILING` | Filed within the last 90 days | `filingDate` |
| `ABANDONED` / `CANCELLED` / `EXPIRED` / `WITHDRAWN` / `REFUSED` / `SURRENDERED` / `REMOVED_FROM_REGISTER` / `DEAD` | Dead side of the lifecycle | status |
| `SECTION_8_FILED`, `SECTION_15_FILED`, `SECTION_12C_CLAIMED`, `ASSIGNMENT_RECORDED`, `MADRID_PROTOCOL`, `MULTI_CLASS`, `STATEMENT_OF_USE`, `NOTICE_OF_ALLOWANCE` | Register / prosecution facts | USPTO source flags, history |
| `RENEWAL_PERIOD_OPEN`, `OPPOSITION_WINDOW_OPEN` | EUIPO specific windows | EUIPO detail |

Each flag comes with a `riskNotes` entry like `{"code": "RENEWAL_DUE_SOON", "reason": "Next maintenance/renewal date in 24 day(s)", "date": "2027-01-15"}`, so a human (or an LLM) can verify it against the official record.

---

## Clearance mode — one verdict row per search term

Set `clearanceMode: true` and the Actor adds **one `clearance-summary` row per search term** (default `includeClearRows: true`; turn it off to drop `CLEAR` rows). Underlying trademark records are still emitted, so the dataset holds both the verdict rows and the evidence behind them.

| Verdict | Meaning |
|---|---|
| `CLEAR` | No matching marks found for the term (0 live, 0 dead). |
| `CONFLICT` | At least one **live** (registered or pending) mark is **identical** or **closely similar** — the term appears on a word boundary (`NIKE` → `NIKE AIR`), as a leading-word prefix (`NIKE` → `NIKEWEAR`), as a phrase/token subset (`NIKE AIR` → `NIKE`), or is an exact match. |
| `DEAD_ONLY` | Marks exist but **all of them are dead** (abandoned, cancelled, expired, refused, withdrawn…) — historical only. Leave `statusFilter: "all"` (the default) so dead marks can be recognised. |
| `REVIEW` | Live candidates exist but only as **weak or other-field matches** (substring inside a word, owner/goods search hit) — a human should look. |

Every summary row carries: `verdict`, `verdictReason`, `liveMatchesCount`, `deadMatchesCount`, `exactMatchesCount`, `exactLiveMatchesCount`, `strongSimilarLiveCount`, `weakSimilarLiveCount`, `cautionFlagCount`, `pendingLiveMatchesCount`, `totalMatchesCount`, **`topConflicts`** (up to 5 — `recordId`, `serialNumber`, `trademarkName`, `statusGroup`, `statusDescription`, `statusLive`, `niceClasses`, `filingDate`, `riskFlags`, `riskLevel`, `similarity`, **`similarityScore`** (0–100 term-vs-mark), **`similarityBand`**, `sourceUrl`) and a `disclaimer` (**not legal advice**).

The similarity test is a transparent keyword heuristic on the mark text — **not** a likelihood-of-confusion analysis and **not legal advice**. Have a trademark attorney review before filing or launching.

```json
{
  "searchTerms": ["NIKE", "ZXQVK9921TEST"],
  "clearanceMode": true,
  "includeClearRows": true,
  "maxResultsPerQuery": 5
}
```

---

## v3.0.0 features — similarity, new-filings feed, baseline, webhook, owner watchlist, mark images

### Similarity scoring — `referenceMark`

Give a `referenceMark` (your brand or a candidate name) and every matched trademark row is annotated with:

| Field | Meaning |
|---|---|
| `similarityScore` | **0–100** composite: weighted mean of Jaro-Winkler text similarity (60%), Soundex phonetic match (20%) and Nice-class overlap (20%); weights are re-normalised when a component is unavailable (e.g. no reference classes, or a non-Latin mark with no Soundex). |
| `similarityBand` | `HIGH` (≥ 85), `MEDIUM` (≥ 65), `LOW` (< 65). |
| `similarityDetail` | `jaroWinkler` (0–1), `phoneticMatch` (`true`/`false`/`null`), `soundexReference`, `soundexCandidate`, `niceClassOverlap` (0–1/`null`), `normalizedReference`, `normalizedCandidate`. |

`referenceNiceClasses` sets the reference Nice classes for the overlap component; when it is empty the `niceClasses` filter is reused. The search contract (`contains` / `exact` / `starts_with`, status, class and date filters) is **unchanged** — similarity is a post-scoring step on the returned rows. In clearance mode every `topConflicts` entry also carries `similarityScore` / `similarityBand` between the search term and the mark name. Open the **Similarity ranking** view to sort by score.

```json
{
  "searchTerms": ["NIKE"],
  "searchBy": "wordmark",
  "referenceMark": "NIKE MIND",
  "referenceNiceClasses": ["25"],
  "maxResultsPerQuery": 20,
  "includeDetails": false
}
```

> The score is a transparent text heuristic (Jaro-Winkler + Soundex + Nice overlap) — **not** a likelihood-of-confusion analysis and **not legal advice**. Soundex applies to Latin-script wordmarks only.

### New-filings feed — `newFilingsDays`

Set `newFilingsDays` (1–365) instead of a fixed `filedFrom`: every run computes `filedFrom = today (UTC) − N days`, so a scheduled watch always follows the newest filings. An explicit `filedFrom` always wins. Applies to USPTO and EUIPO.

```json
{
  "searchTerms": ["OPENAI"],
  "newFilingsDays": 7,
  "statusFilter": "live",
  "watchMode": true,
  "onlyChanges": true,
  "firstRunMode": "baseline",
  "sortBy": "newest",
  "maxResultsPerQuery": 100
}
```

### First-run baseline — `firstRunMode`

`firstRunMode` (`emitAll` | `baseline`, default `emitAll`) controls the first `watchMode` run when no previous snapshot exists under `stateKey`:

* `emitAll` — previous behaviour: the first run labels every record `NEW`, emits them and bills them.
* `baseline` — the first run **only saves the snapshot** and emits/charges **0 rows**. `RUN_SUMMARY.firstRunBaseline` is `true`, `firstRunBaselineSavedCount` reports how many records were saved (also `counts.rowsSkippedByFirstRunBaseline`), and a warning explains it. The next run diffs against that baseline and emits only `NEW` / `CHANGED` rows.

### Slack / webhook notifications — `notifyWebhookUrl`

After the rows are emitted, one HTTPS `POST` is sent to `notifyWebhookUrl`:

* **Slack incoming webhook** (`hooks.slack.com`) → `{"text": "..."}` with NEW/CHANGED counts and the deadline lines.
* **Any other public HTTPS endpoint** → structured JSON: `event` (`trademark-watch` | `trademark-run`), `runSummary`, `changesCount`, `newCount`, `changedCount`, `upcomingDeadlines` (top 10 deadline-bearing rows: `recordId`, `office`, `trademarkName`, `statusGroup`, `ownerNames`, `renewalDate`, `maintenanceDeadlineWithoutFee`, `maintenanceDeadlineWithFee`, `expiryDate`, `riskFlags`, `riskLevel`, `sourceUrl`).

| Input | Default | Meaning |
|---|---|---|
| `notifyWebhookUrl` | – | HTTPS URL only. `http`, `file`, `localhost`, `*.local` / `*.internal` and private / loopback / link-local IPs are rejected (SSRF guard); redirects are not followed. |
| `notifyOnlyOnChanges` | `true` | Skip the notification when the run has 0 NEW / CHANGED records. |
| `notifyIncludeDeadlines` | `true` | Include up to 10 deadline-bearing rows (`RENEWAL_DUE_SOON`, `RENEWAL_OVERDUE`, `MAINTENANCE_OVERDUE`, `EXPIRY_SOON`, `RESPONSE_DUE`, `OFFICE_ACTION`, `OPPOSITION_PENDING`, `OPPOSITION_WINDOW_OPEN`). |

Timeout is 10 seconds with no retries. A failed notification is recorded in `RUN_SUMMARY.notification` (and a warning) and **never fails the run**. The URL is a bearer secret: it is redacted in `RUN_SUMMARY.input` and never echoed in `notification`.

### Bulk owner portfolio watchlist — `ownerNames[]`

`ownerNames` takes one or more owner / applicant names (your own portfolio and competitor brands) and queries each in the owner field in one run. The single `ownerName` field is merged into the list with duplicates removed. Results are de-duplicated by serial / application number across owners, and every record matched by an owner query carries **`matchedOwner`**. Works with `watchMode` + `stateKey`; `RUN_SUMMARY.owners` lists `watchlist`, `queries` and `recordsByOwner`. Combine `ownerNames` with `searchTerms` if you also want wordmark searches in the same run.

```json
{
  "ownerNames": ["Nike, Inc.", "OpenAI OpCo, LLC"],
  "statusFilter": "live",
  "maxResultsPerQuery": 50,
  "includeDetails": true
}
```

### Mark image URL — `markImageUrl`

Every USPTO record now carries `markImageUrl` = `https://tsdr.uspto.gov/img/<serialNumber>/large` — the public, keyless TSDR mark drawing endpoint (verified live 2026-12-22: HTTP 200 `image/png` for live and dead marks; HTTP 404 when USPTO publishes no image for the serial). It is a plain URL (no extra request during the run); `null` for EUIPO records.

---

## Quick start

### 1. Search wordmarks in the US (no setup)

```json
{
  "searchTerms": ["NIKE", "OPENAI"],
  "searchBy": "wordmark",
  "offices": ["USPTO"],
  "maxResultsPerQuery": 20,
  "includeDetails": true
}
```

### 2. Clearance check — verdict rows per term (class 9, live marks)

```json
{
  "searchTerms": ["OPENAI"],
  "wordmarkMatch": "exact",
  "niceClasses": ["9"],
  "statusFilter": "all",
  "clearanceMode": true,
  "maxResultsPerQuery": 50
}
```

Keep `statusFilter: "all"` in clearance mode: filtering to `live` would hide `DEAD_ONLY` and understate the dead counts.

### 3. Portfolio audit by owner (registered marks only, newest first)

```json
{
  "searchTerms": ["Nike, Inc."],
  "searchBy": "owner",
  "statusFilter": "registered",
  "sortBy": "newest",
  "maxResultsPerQuery": 200
}
```

### 4. Exact lookups by number

```json
{
  "serialNumbers": ["99505727", "87178985"],
  "registrationNumbers": ["8427885"]
}
```

### 5. Daily watch for new filings / status changes

Schedule the Actor (e.g. every day at 07:00) with:

```json
{
  "searchTerms": ["OPENAI"],
  "statusFilter": "live",
  "filedFrom": "2026-01-01",
  "watchMode": true,
  "onlyChanges": true,
  "sortBy": "newest",
  "maxResultsPerQuery": 100
}
```

The first run labels everything `NEW` and stores a snapshot under the key-value store record `trademark-watch-state` (change `stateKey` to keep several watchlists). Later runs emit only `NEW` or `CHANGED` records, with `changedFields` and `previousStatusGroup` (e.g. `PENDING → REGISTERED`, `REGISTERED → ABANDONED`). You can also connect the Actor result to a webhook or an Apify task schedule.

### 6. Add EU trademarks (Beta — official EUIPO API, bring your own free key)

```json
{
  "searchTerms": ["OPENAI"],
  "offices": ["USPTO", "EUIPO"],
  "euipoClientId": "YOUR_EUIPO_CLIENT_ID",
  "euipoClientSecret": "YOUR_EUIPO_CLIENT_SECRET",
  "maxResultsPerQuery": 20
}
```

EUIPO support is **Beta** and uses the official EUIPO Trademark Search API with **your own free official API key**. Credentials are free:
1. Create an EUIPO account and sign in at <https://dev.euipo.europa.eu>.
2. Under **Apps**, register an app → you get a Client ID and Client Secret.
3. Subscribe the app to the **Trademark search** product (approval: ~1 day sandbox, up to a week+ production).
4. Paste the Client ID / Secret into `euipoClientId` / `euipoClientSecret`.

Without credentials the Actor still runs USPTO only and notes `EUIPO requested but no credentials supplied — skipped` in `RUN_SUMMARY`. **TMview is not supported** (the TMview host is not reachable from this Actor's runtime and we do not scrape EUIPO eSearch — see Limitations).

---

## Vertical quick-start presets (v3) — copy, paste, run

Ready-to-paste inputs for the four jobs buyers actually bring; the same files live in [`examples/`](./examples).

### 1) Amazon Brand Registry check (is my brand name usable in my product classes?)

One clearance verdict per candidate name across the classes your products sit in, plus look-alike scores against your reference mark.

```json
{
  "searchTerms": ["BRANDNAME"],
  "searchBy": "wordmark",
  "wordmarkMatch": "contains",
  "statusFilter": "all",
  "niceClasses": ["18", "25", "28"],
  "clearanceMode": true,
  "includeClearRows": true,
  "referenceMark": "BRANDNAME",
  "maxResultsPerQuery": 50,
  "includeDetails": true
}
```

Read the **Clearance Summary** view (`verdict`: `CLEAR` / `CONFLICT` / `DEAD_ONLY` / `REVIEW`) and the `topConflicts[].similarityScore`. File: [`examples/01_amazon_brand_registry_check.json`](./examples/01_amazon_brand_registry_check.json).

### 2) Etsy / KDP product-name clearance (batch of candidate titles)

Screen many book or product titles in one run — fast (no detail calls), one row per term, `CLEAR` rows kept so the batch stays complete.

```json
{
  "searchTerms": ["COZY CROCHET GUIDE", "PIXEL SUDOKU BOOK", "TINY GARDEN PLANNER"],
  "searchBy": "wordmark",
  "wordmarkMatch": "contains",
  "statusFilter": "all",
  "niceClasses": ["9", "16", "41"],
  "clearanceMode": true,
  "includeClearRows": true,
  "includeDetails": false,
  "maxResultsPerQuery": 20
}
```

File: [`examples/02_etsy_kdp_product_name_clearance.json`](./examples/02_etsy_kdp_product_name_clearance.json).

### 3) US portfolio renewal & office-action watchtower (daily scheduled watch)

Watch your own portfolio: deadlines, office actions and status changes. The first run stores a baseline at $0; later runs emit only what changed, and Slack gets the digest with upcoming deadlines.

```json
{
  "ownerNames": ["Your Company, Inc."],
  "statusFilter": "live",
  "includeDetails": true,
  "watchMode": true,
  "onlyChanges": true,
  "firstRunMode": "baseline",
  "sortBy": "newest",
  "maxResultsPerQuery": 200,
  "stateKey": "my-portfolio-watch",
  "notifyWebhookUrl": "https://hooks.slack.com/services/REPLACE_WITH_YOUR_WEBHOOK_PATH",
  "notifyOnlyOnChanges": true,
  "notifyIncludeDeadlines": true
}
```

Read the **Renewals & deadlines** and **Watch changes** views and `riskFlags` (`RENEWAL_DUE_SOON`, `OFFICE_ACTION`, `RESPONSE_DUE`, `OPPOSITION_PENDING`, …). File: [`examples/03_us_portfolio_renewal_office_action_tower.json`](./examples/03_us_portfolio_renewal_office_action_tower.json).

### 4) Small IP firm competitor watchlist (bulk owners, newest filings)

One scheduled run monitors several competitor owners and only the last 30 days of filings; each record carries `matchedOwner` so the report can be split per brand.

```json
{
  "ownerNames": ["Competitor One, Inc.", "Competitor Two LLC", "Rival Brands GmbH"],
  "statusFilter": "live",
  "newFilingsDays": 30,
  "watchMode": true,
  "onlyChanges": true,
  "firstRunMode": "baseline",
  "sortBy": "newest",
  "maxResultsPerQuery": 100,
  "stateKey": "competitor-watchlist",
  "notifyWebhookUrl": "https://alerts.example.com/trademark-webhook",
  "notifyOnlyOnChanges": true,
  "notifyIncludeDeadlines": true
}
```

File: [`examples/04_small_ip_firm_competitor_watchlist.json`](./examples/04_small_ip_firm_competitor_watchlist.json). The combined v3 watch + webhook input is [`sample_v3_watch_webhook.json`](./sample_v3_watch_webhook.json).

---

## MCP usage

This Actor works as a tool for AI agents (Claude, Cursor, VS Code, any MCP client) through the **Apify MCP server** — no custom server to deploy. Every Actor you name in the `tools` parameter becomes its own MCP tool (`{username}--{actor-name}`), so an agent can run a watch or clearance check and read the structured rows back.

**1. Remote MCP server (Streamable HTTP, recommended).** Add the Actor to your MCP client config (Claude Desktop / Cursor / VS Code `mcpServers`):

```json
{
  "mcpServers": {
    "apify-trademark": {
      "url": "https://mcp.apify.com?tools=YOUR_APIFY_USERNAME/trademark-intelligence",
      "headers": {
        "Authorization": "Bearer <YOUR_APIFY_TOKEN>"
      }
    }
  }
}
```

Replace `YOUR_APIFY_USERNAME` with the Store username and `<YOUR_APIFY_TOKEN>` with your Apify API token (or omit the header and sign in with OAuth on first connection).

**2. Local stdio server (alternative).**

```json
{
  "mcpServers": {
    "apify-trademark": {
      "command": "npx",
      "args": ["-y", "@apify/actors-mcp-server", "--tools", "YOUR_APIFY_USERNAME/trademark-intelligence"],
      "env": { "APIFY_TOKEN": "<YOUR_APIFY_TOKEN>" }
    }
  }
}
```

**3. Example agent prompts.**

- *"Watch NIKE in Nice class 25 daily and tell me if anything changed in status."* → the agent calls the tool with `searchTerms: ["NIKE"]`, `niceClasses: ["25"]`, `watchMode: true`, `onlyChanges: true` and summarises `changeType` / `changedFields`.
- *"Is the name OPENAI free in class 9? Give me a CLEAR/CONFLICT row."* → `clearanceMode: true`, `wordmarkMatch: "exact"`, `niceClasses: ["9"]`, `statusFilter: "all"`; read the `clearance-summary` row (`verdict`, `topConflicts`).
- *"Which of my Openai marks have a renewal or office-action deadline soon?"* → search by owner, then read the `Renewals & deadlines` view / `riskFlags` (`RENEWAL_DUE_SOON`, `OFFICE_ACTION`, `RESPONSE_DUE`).
- *"How close is my name NIKE MIND to existing marks in class 25?"* → `searchTerms: ["NIKE"]`, `referenceMark: "NIKE MIND"`, `referenceNiceClasses: ["25"]`; read `similarityScore` / `similarityBand` (Similarity ranking view).
- *"What did my competitors file in the last 30 days?"* → `ownerNames: ["Competitor One, Inc.", "Competitor Two LLC"]`, `newFilingsDays: 30`, `watchMode: true`, `firstRunMode: "baseline"`.

Every row carries `sourceUrl`, `dataSources`, `scrapedAt` and `disclaimer` so the agent can cite the official record and say *not legal advice*.

---

## Input reference

| Field | Type | Default | Description |
|---|---|---|---|
| `searchTerms` | string[] | `["NIKE"]` (prefill) | Words or phrases to search; each term is a separate query. |
| `searchBy` | `wordmark` \| `owner` \| `goodsServices` \| `all` | `wordmark` | Field matched by the search terms. |
| `wordmarkMatch` | `contains` \| `exact` \| `starts_with` | `contains` | Wordmark matching mode. |
| `serialNumbers` | string[] | – | USPTO 8-digit serial numbers (exact lookup). |
| `registrationNumbers` | string[] | – | USPTO registration numbers (exact lookup). |
| `ownerName` | string | – | Single owner / applicant name to watch (merged with `ownerNames[]`). |
| `ownerNames` | string[] | – | Bulk owner portfolio watchlist (up to 100 owners); queried in the owner field, de-duplicated by serial / application number, attributed via `matchedOwner`. |
| `niceClasses` | string[] | – | Nice classes 1–45. |
| `statusFilter` | `all` \| `live` \| `registered` \| `pending` \| `dead` | `all` | Status filter (keep `all` in clearance mode to see dead-only marks). |
| `filedFrom`, `filedTo` | YYYY-MM-DD | – | Filing/application date range. |
| `newFilingsDays` | int 1–365 | – | Auto-sets `filedFrom` = today (UTC) − N days (explicit `filedFrom` wins). |
| `offices` | `USPTO`, `EUIPO` | `["USPTO"]` | Which registers to search. EUIPO is Beta and needs your own free official API key. |
| `maxResultsPerQuery` | int 1–2000 | `20` | Cost ceiling per term (one PPE charge per emitted record). Lowered from 50 in v2. USPTO exposes at most 10,000 results per query. |
| `includeDetails` | bool | `true` | Fetch the detail record (TM5 status, maintenance, prosecution summary, proceedings / EUIPO goods & services). |
| `includeProsecutionHistory` | bool | `false` | Include the full dated history array. |
| `sortBy` | `relevance` \| `newest` \| `oldest` | `relevance` | Result order (watch mode defaults to `newest`). |
| `includeRaw` | bool | `false` | Attach the raw source payloads (`rawSource`, `rawDetail`). |
| `watchMode` | bool | `false` | Compare with the previous run (NEW / CHANGED / UNCHANGED). |
| `onlyChanges` | bool | `false` | Emit only NEW / CHANGED records (watch mode). |
| `stateKey` | string | `trademark-watch-state` | Key-value store record that keeps the snapshot. |
| `firstRunMode` | `emitAll` \| `baseline` | `emitAll` | Watch mode first run: emit everything (`emitAll`) or only save the snapshot with 0 emitted / 0 charged rows (`baseline`). |
| `clearanceMode` | bool | `false` | Add one `clearance-summary` verdict row per search term (CLEAR / CONFLICT / DEAD_ONLY / REVIEW). |
| `includeClearRows` | bool | `true` | In clearance mode, still write a verdict row for terms with no matches (verdict `CLEAR`). |
| `referenceMark` | string | – | Score every matched mark against this reference (Jaro-Winkler + Soundex + Nice overlap → `similarityScore` 0–100, `similarityBand`). |
| `referenceNiceClasses` | string[] | `niceClasses` | Reference Nice classes for the similarity overlap (empty = reuse `niceClasses`). |
| `notifyWebhookUrl` | string (https) | – | Slack incoming webhook or generic HTTPS webhook POSTed after the run (SSRF-guarded, 10 s timeout, never fails the run). |
| `notifyOnlyOnChanges` | bool | `true` | Send the notification only when the run has NEW / CHANGED rows. |
| `notifyIncludeDeadlines` | bool | `true` | Include up to 10 deadline-bearing rows in the notification. |
| `freeTierMaxResults` | int 1–200 | `15` | Row cap applied automatically when the Apify platform reports a free-plan user (`APIFY_IS_AT_HOME=1`, `APIFY_USER_IS_PAYING!=1`). |
| `euipoClientId`, `euipoClientSecret` | string | – | Your free EUIPO App credentials (Beta). |
| `euipoEnvironment` | `production` \| `sandbox` | `production` | EUIPO API environment. |
| `euipoNumbers` | string[] | – | EUIPO application numbers (exact lookup, requires credentials). |
| `requestDelayMs` | int | `350` | Pause between requests to the same host (EUIPO always ≥ 1000 ms). |
| `maxRetries` | int | `4` | Retries on 429 / 5xx / network errors with exponential backoff. |

---

## Example output record (real run, 2026-12-22)

```json
{
  "recordType": "trademark",
  "office": "USPTO",
  "recordId": "USPTO:99505727",
  "snapshotKey": "USPTO:99505727",
  "trademarkName": "NIKE MIND",
  "statusGroup": "REGISTERED",
  "statusLive": true,
  "statusCode": "8",
  "statusDetail": "LIVE/REGISTRATION/Issued and Active",
  "statusDescription": "Registered.  The registration date is used to determine when post-registration maintenance documents are due.",
  "serialNumber": "99505727",
  "applicationNumber": "99505727",
  "registrationNumber": "8427885",
  "filingDate": "2025-11-19",
  "registrationDate": "2026-09-01",
  "publicationDate": "2026-04-28",
  "statusDate": "2026-09-01",
  "renewalDate": "2031-09-01",
  "nextFormToFile": 8,
  "maintenanceDeadlineWithoutFee": "2032-09-01",
  "maintenanceDeadlineWithFee": "2033-03-01",
  "ownerNames": ["Nike, Inc."],
  "owners": [
    {
      "name": "Nike, Inc.",
      "legalEntity": "CORPORATION",
      "address": {
        "street": "One Bowerman Drive",
        "city": "Beaverton",
        "region": "OREGON",
        "postalCode": "970056453",
        "country": "UNITED STATES"
      },
      "citizenship": "UNITED STATES OF AMERICA"
    }
  ],
  "attorneyName": "Jennifer M Reynolds",
  "attorneyEmail": "nike.trademark@nike.com",
  "niceClasses": [25],
  "goodsAndServices": ["IC 025: Footwear."],
  "goodsAndServicesByClass": [
    {
      "classNumber": 25,
      "goodsAndServices": "IC 025: Footwear.",
      "firstUseAnywhereDate": "2026-01-08",
      "firstUseInCommerceDate": "2026-01-08"
    }
  ],
  "markType": ["TRADEMARK"],
  "filingBasis": ["1(a)"],
  "prosecutionSummary": {
    "totalEvents": 16,
    "lastEvent": "NOTICE OF REGISTRATION CONFIRMATION EMAILED",
    "lastEventDate": "2026-09-01",
    "officeActionEvents": 1,
    "suspensionEvents": 0
  },
  "proceedingsCount": 0,
  "proceedingsTotal": 0,
  "riskFlags": ["REGISTERED_ACTIVE"],
  "riskNotes": [{"code": "REGISTERED_ACTIVE", "reason": "Registered and active"}],
  "riskLevel": "LOW",
  "detailEnriched": true,
  "sourceUrl": "https://tsdr.uspto.gov/#caseNumber=99505727&caseSearchType=US_APPLICATION&caseType=DEFAULT&searchType=statusSearch",
  "markImageUrl": "https://tsdr.uspto.gov/img/99505727/large",
  "dataSources": ["USPTO Trademark Search (tmsearch.uspto.gov)", "USPTO TSDR detail (tsdr-api)"],
  "searchTerm": "NIKE",
  "searchBy": "wordmark",
  "matchedOwner": null,
  "scrapedAt": "2026-12-22T08:35:08Z",
  "disclaimer": "Public register data for information and research only — not legal advice. ..."
}
```

With `referenceMark` set, the same record also carries (example: `referenceMark: "NIKE MIND"`, `referenceNiceClasses: ["25"]`):

```json
{
  "similarityScore": 100,
  "similarityBand": "HIGH",
  "similarityDetail": {
    "jaroWinkler": 1.0,
    "phoneticMatch": 1.0,
    "niceClassOverlap": 1.0,
    "soundexReference": "N200",
    "soundexCandidate": "N200",
    "normalizedReference": "NIKEMIND",
    "normalizedCandidate": "NIKEMIND"
  }
}
```

A clearance verdict row looks like this (fields from the `Clearance Summary` view):

```json
{
  "recordType": "clearance-summary",
  "office": "USPTO",
  "recordId": "clearance:NIKE",
  "query": "NIKE",
  "verdict": "CONFLICT",
  "verdictReason": "1 live mark(s) are identical or closely similar (exact 0, leading-word/phrase similar 1); 3 live and 0 dead matches in total.",
  "liveMatchesCount": 3,
  "deadMatchesCount": 0,
  "exactMatchesCount": 0,
  "strongSimilarLiveCount": 1,
  "topConflicts": [
    {
      "recordId": "USPTO:...",
      "serialNumber": "...",
      "trademarkName": "NIKE ...",
      "statusGroup": "REGISTERED",
      "statusDescription": "...",
      "niceClasses": [25],
      "riskFlags": ["REGISTERED_ACTIVE"],
      "riskLevel": "LOW",
      "similarity": "strong",
      "similarityScore": 94,
      "similarityBand": "HIGH",
      "sourceUrl": "https://tsdr.uspto.gov/#caseNumber=..."
    }
  ],
  "disclaimer": "Clearance screening verdict from public register data for information and research only — not legal advice. ..."
}
```

A full 12-record sample is in [`sample_output.json`](./sample_output.json) (5 NIKE + 5 OPENAI wordmark results + 2 serial lookups, collected live on 2026-12-22). The live clearance run (NIKE → `CONFLICT`, `ZXQVK9921TEST` → `CLEAR`) is in [`sample_clearance_output.json`](./sample_clearance_output.json). v3 live samples (referenceMark similarity scoring, ownerNames[] multi‑owner watch, markImageUrl probes, baseline first run) are in `sample_v3_similarity_output.json`, `sample_v3_owner_watch.json` and `validation_report_v3.json`.

---

## How it works (and why it stays stable)

* **USPTO Trademark Search backend** — `POST https://tmsearch.uspto.gov/prod-stage-v1-0-0/tmsearch` with an Elasticsearch query body. The versioned path is **discovered at run time** from `https://tmsearch.uspto.gov/configuration.json` (`serviceUrlSearchElastic`), so a path bump does not break the Actor. No login, no API key, no proxy, no browser.
* **USPTO TSDR detail** — `GET …/tsdr-api-v1-0-0/tsdr-api?serialNumber=<SN>` (also from `configuration.json` → `detailsUrl`). Adds the TM5 status code/descriptor, maintenance/renewal deadlines, prosecution history and TTAB proceedings.
* **EUIPO Trademark Search API (official, Beta)** — OAuth2 `client_credentials` (scope `uid`) against `https://euipo.europa.eu/cas-server-webapp/oidc/accessToken`, then `GET https://api.euipo.europa.eu/trademark-search/trademarks?query=<RSQL>` with `X-IBM-Client-Id` + Bearer token. RSQL filters are built from your input; total results cap at 100 per page (the API maximum).
* **Politeness** — sequential requests, 350 ms default gap for USPTO (≥ 1 000 ms for EUIPO), exponential backoff on 429/5xx/timeouts, `Retry-After` honoured. USPTO's Terms of Use ask users not to burden its systems; the Actor never exceeds ~3 requests/second even at the minimum delay.
* **Resilience** — retries per request; a failed detail lookup does not drop the search record (the record is emitted with `detailEnriched: false` and the error is recorded in `RUN_SUMMARY`); a blocked/challenged USPTO response fails the run with a clear message instead of emitting empty data.

---

## Pricing

Pay-per-event (`.actor/pricing.json`):

| Event | Price | Charged when |
|---|---|---|
| `trademark-record` (primary) | **$0.006 / record ($6 per 1K)** | Every emitted trademark row — search results, number lookups, `NEW` / `UNCHANGED` watch rows — **and every clearance summary verdict row** (one per search term). |
| `trademark-changed` | **$0.003 / record ($3 per 1K)** | Watch mode only: records whose `changeType` is **`CHANGED`** (a status, date, owner or class changed since the previous run). |
| `apify-actor-start` | platform default | Standard Apify start event. |

**Charging policy for clearance verdicts:** a `clearance-summary` row is an ordinary dataset row billed once as `trademark-record` ($0.006). There is no separate event and no hidden fee for the verdict calculation; a `CLEAR` row is billed like any other row (turn `includeClearRows` off if you don't want them). `trademark-changed` applies only to `CHANGED` watch records — `NEW` records and non-watch lookups are billed as `trademark-record`.

**v3 notes:** similarity scoring (`referenceMark`), owner watchlist attribution, `markImageUrl` and notifications add **no charge**. A `firstRunMode: "baseline"` first run emits 0 rows, so it is billed **$0** (start event only); notification POSTs are free and a failed notification never fails the run.

Example: 100 wordmark matches with details = 100 × $0.006 = **$0.60** + start event. A daily watch run where 2 marks changed = 2 × $0.003 = **$0.006**.

### Free-plan cap

Apify does not pay developers for runs started by users on the free plan (`profit = 0.8 × revenue − platform costs`; free-plan usage is excluded). When the platform reports a free-plan user (`APIFY_IS_AT_HOME=1` and `APIFY_USER_IS_PAYING != 1`), the Actor **automatically caps the run to `freeTierMaxResults` rows (default 15)** and lowers the per-query ceiling to the same value, so a free run stays a preview and not a bulk export. The cap is recorded in `RUN_SUMMARY.planLimits` (`freeTierCapApplied`, `rowsEmitted`, `rowsSkippedByCap`, `reason`) and a warning is logged. Local runs and paid-plan runs are not capped; set `APIFY_USER_IS_PAYING=0` locally (or `APIFY_IS_AT_HOME=1 APIFY_USER_IS_PAYING=0` in tests) to simulate a free-plan user.

---

## Limitations & notes (please read)

* **Not legal advice.** Public-register data can lag or contain office errors; always confirm against the official record before filing, opposing or enforcing. The clearance verdict is a keyword heuristic (exact / leading-word / phrase / substring), **not** a likelihood-of-confusion analysis.
* **USPTO endpoint contract** — the Trademark Search service is the public backend of USPTO's own search site. It is keyless and public-domain data, but it is not a formally documented developer API. The Actor discovers the current path every run; if USPTO introduces a WAF challenge for your IP, the run fails with an explicit error (you can pass a browser-obtained token through the `USPTO_WAF_TOKEN` environment variable as an escape hatch, or use a proxy).
* **Result window** — USPTO's public index returns at most 10,000 hits per query (Elasticsearch `from + size` ceiling). Narrow the query (class, dates, status) for exhaustive digs.
* **Search semantics** — `wordmark` and `owner` are tokenized full-text matches (all words must match); `exact` is a phrase match; `starts_with` is a phrase-prefix match. Class and status filters are applied server-side.
* **EUIPO is Beta (bring your own free official API key)** — the official EUIPO API is free but requires your own Client ID/Secret and an approved subscription; it does not offer a goods-and-services text search (that mode is USPTO-only), and applicant names are withheld by EUIPO until the filing fee is paid. The EUIPO path is implemented against the published OpenAPI 1.1.0 spec but was not executed against a live EUIPO subscription in this build (no credentials were available). **TMview is not supported** — we do not scrape EUIPO eSearch (its legal notice reserves TDM rights).
* **Detail enrichment** — `includeDetails` makes one extra request per record (USPTO TSDR detail); it is the slow part of a large run. Turn it off for fast bulk screening.
* **Data provenance** — every record carries `dataSources`, `sourceUrl`, `scrapedAt` and `disclaimer`.
* **Similarity score is a heuristic (v3)** — `similarityScore` is a weighted text score (Jaro-Winkler 60% · Soundex 20% · Nice-class overlap 20%, re-normalised when a component is unavailable). Soundex works on Latin-script wordmarks only (non-Latin marks are scored on text + classes). It is **not** a likelihood-of-confusion analysis and **not legal advice**.
* **Mark image URL (v3)** — `markImageUrl` points to the public USPTO TSDR image endpoint (`https://tsdr.uspto.gov/img/<serial>/large`), verified HTTP 200 `image/png` on 2026-12-22; USPTO returns 404 when a serial has no published image (for example some Madrid-based records) and the URL is not fetched during the run. EUIPO records have `null`.
* **Webhook notifications (v3)** — HTTPS only, public hostnames only (localhost, `*.local` / `*.internal`, private / loopback / link-local / reserved IP literals and embedded credentials are rejected before any network call), 10 s timeout, no retries, redirects not followed. Hostname-level filtering only: DNS rebinding is not defended against. The URL is a bearer secret and is redacted from `RUN_SUMMARY`.
* **First-run baseline (v3)** — `firstRunMode: "baseline"` requires `watchMode: true` (ignored with a warning otherwise) and a key-value store snapshot; the first run saves the snapshot and emits 0 rows, later runs emit only NEW / CHANGED rows.

---

## FAQ

**Do I need an API key?** No for USPTO. Only EUIPO data (Beta) needs your own free official EUIPO app credentials.

**Can I search by owner or goods & services?** Yes on USPTO (`searchBy: "owner"` / `"goodsServices"`). EUIPO supports owner (`applicants.name`) and wordmark, not goods-and-services text.

**How do I monitor a brand daily?** Schedule the Actor with `watchMode: true`, `onlyChanges: true` and any filters you like. Check the `Watch changes` view. `CHANGED` records are billed at half price (`trademark-changed`).

**How do I get a clearance verdict?** Turn on `clearanceMode: true` and open the `Clearance Summary` view: one row per term with `verdict`, `liveMatchesCount`, `deadMatchesCount`, `exactMatchesCount` and `topConflicts`.

**How do I use it from Claude / Cursor?** See [`## MCP usage`](#mcp-usage) — add `https://mcp.apify.com?tools=YOUR_APIFY_USERNAME/trademark-intelligence` to your MCP client config.

**How do I get CSV/Excel?** Apify dataset export supports CSV, JSON, Excel, XML from the same view fields.

**Is data from an official source?** USPTO: the public Trademark Search service + TSDR status record of the USPTO (public domain, 17 U.S.C. §105). EUIPO: the official EUIPO Trademark Search API (Beta).

---

## Local development

```bash
pip install -r requirements.txt
python -m pytest tests -q                       # unit tests (no network needed)
python -m tests.run_live_validation              # v2 live USPTO run → sample_output.json, sample_clearance_output.json, validation_report.json
python -m tests.run_live_validation_v3           # v3 live USPTO run → sample_v3_*.json, validation_report_v3.json
python3 scripts/make_icon.py                     # re-render .actor/icon.png + icon.svg (512x512)

# Run the Actor locally with Apify's local storage
mkdir -p .local_storage/key_value_stores/default
cp sample_input.json .local_storage/key_value_stores/default/INPUT.json
APIFY_LOCAL_STORAGE_DIR="$PWD/.local_storage" python -m src.main

# Simulate a free-plan user (free-tier cap) locally — APIFY_USER_IS_PAYING=0
APIFY_LOCAL_STORAGE_DIR="$PWD/.local_storage" APIFY_USER_IS_PAYING=0 python -m src.main
```

Source layout:

```
.actor/            actor.json, input_schema.json, dataset_schema.json, output_schema.json,
                   key_value_store_schema.json, pricing.json, icon.png, icon.svg
src/
  config.py        endpoints, limits, thresholds, plan detection, charge events
  http_client.py   polite HTTP client (pacing, retry, backoff, Retry-After)
  uspto.py         USPTO tmsearch + TSDR detail client (endpoint discovery)
  euipo.py         EUIPO official API client (OAuth2 client credentials)
  queries.py       Elasticsearch query builder + EUIPO RSQL builder
  normalize.py     normalization, status groups, risk flags (USPTO + EUIPO)
  clearance.py     clearance verdict rows (CLEAR / CONFLICT / DEAD_ONLY / REVIEW)
  similarity.py    reference-mark similarity scoring (Jaro-Winkler · Soundex · Nice overlap)
  notify.py        Slack / webhook notifications (SSRF guard, payload builder, single POST)
  billing.py       pay-per-event routing (trademark-record / trademark-changed)
  snapshot.py      watch-mode diff (NEW / CHANGED / UNCHANGED, state pruning)
  pipeline.py      orchestration (input validation → plan cap → search → detail → normalize → similarity → clearance → diff → push → notify)
  main.py          Apify Actor entry point
scripts/
  make_icon.py     512x512 icon renderer (Pillow 4x supersampling + SVG source)
examples/          v3 vertical Quick Start presets (Amazon Brand Registry, Etsy/KDP, portfolio tower, IP-firm competitor watchlist)
tests/             unit tests + fixtures (real USPTO responses captured 2026-12-22)
docs/              LISTING_GUIDE.md (Store listing copy, SEO, pricing) and
                   PRELAUNCH_CHECKLIST.md (data-source review, validation, publish steps)
```
