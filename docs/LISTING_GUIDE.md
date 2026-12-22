# Apify Store Listing Guide — Trademark Intelligence (v3)

> Store metadata, SEO, pricing and listing checklist for the `trademark-intelligence` Actor (v3, 2026-12-22).
> v3 = reference-mark similarity scoring, new-filings feed with first-run baseline, Slack / webhook alerts, bulk owner watchlist, USPTO mark image URL and four vertical Quick Start presets. All v2 positioning is kept.

## 1. Name and title

- **Actor handle**: `trademark-intelligence` (Apify prefixes the user handle: `{user}/trademark-intelligence`)
  - If taken: `uspto-trademark-monitor`, `trademark-renewal-monitor`, `trademark-renewal-watch`
- **Title (`.actor/actor.json` `title`)**
  `USPTO Trademark Renewal, Office Action & Deadline Monitor (No API Key)`
- **SEO title (`seoTitle`)**
  `USPTO Trademark Renewal, Office Action & Deadline Monitor — Watch & Clearance (No API Key)`
- **SEO description (`seoDescription`)**
  `Monitor USPTO trademarks and deadlines without an API key: renewal and Section 8/15 deadlines, office action and opposition risk flags, daily NEW/CHANGED watch, new-filing feed, clearance verdict rows (CLEAR/CONFLICT), similarity scoring for a reference mark, bulk owner watchlist, Slack/webhook alerts and an MCP endpoint for AI agents. Not legal advice.`
- **Short Store card description (~250 chars)**
  > Monitor US trademarks with no API key: renewal & Section 8/15 deadlines, office action and opposition risk flags, daily NEW/CHANGED watch, a one-row CLEAR/CONFLICT clearance verdict per term, similarity scoring, owner watchlist and Slack alerts. EUIPO Beta (own free key). Not legal advice.
- **One-line value proposition**: not another USPTO search tool, but a **deadline & change watchtower** — Section 8/15, renewal, office action and opposition deadlines, plus only what changed since yesterday, with no API key. v3 adds look-alike scoring, new-filing feeds, Slack alerts, bulk owner watchlists and mark images.
- **Keywords to keep in title / summary / SEO**: `Monitor`, `Watch`, `Renewal`, `Office Action`, `Deadline`, `No API Key`, `USPTO`, `trademark clearance`, `CLEAR`, `CONFLICT`, `risk flags`, `MCP`
- **v3 keywords (description / README)**: `similarity score`, `Jaro-Winkler`, `Soundex`, `owner watchlist`, `Slack webhook`, `new filings`, `first-run baseline`, `mark image`, `Amazon Brand Registry`, `Etsy`, `KDP`

## 2. Categories, icon and tags

- **`.actor/actor.json` `categories`**:
  `["BRAND_MONITORING", "GOVERNMENT_AND_PUBLIC_DATA", "DEVELOPER_TOOLS", "MCP_SERVER"]`
  - `MCP_SERVER` is the current official ID (singular). `MCP_SERVERS` is a legacy Store API filter alias only and is not used.
  - Store use-case labels (`BRAND_MONITORING`, `GOVERNMENT_AND_PUBLIC_DATA`, `RUN`, ...) may also be applied automatically by Apify after publishing — verify in the Store API `categories` once published.
- **Icon**: `.actor/icon.png` — 512×512 PNG, minimal shield + clock ring + check (flat vector, no text, no gradient). SVG source: `.actor/icon.svg`; regenerate with `python3 scripts/make_icon.py`.
  - The Apify icon (`pictureUrl`) must be uploaded from the Console (not available through the Actor API).
- **Tags / keywords**: `uspto`, `trademark monitor`, `trademark watch`, `trademark renewal`, `office action`, `deadline`, `section 8`, `section 15`, `trademark deadline`, `trademark search`, `trademark status`, `trademark clearance`, `clearance verdict`, `similarity score`, `owner watchlist`, `brand protection`, `brand monitoring`, `watchlist`, `no api key`, `euipo`, `trademark`, `intellectual property`, `serial number lookup`, `registration number lookup`, `amazon brand registry`, `etsy`, `kdp`, `risk flags`, `mcp`

## 3. Pricing strategy (Pay-per-Event, `.actor/pricing.json`)

| Event | Price | Charged on |
|---|---|---|
| `trademark-record` (primary) | **$0.006 / record** ($6 / 1K) | Every trademark record (search, number lookup, NEW/UNCHANGED watch rows) **plus one clearance summary verdict row per search term** |
| `trademark-changed` | **$0.003 / record** ($3 / 1K) | Watch-mode records whose `changeType == "CHANGED"` (status, date, owner or class changed since the previous run) |
| `apify-actor-start` | Apify default | Standard Apify start event |

- **Clearance verdict charging**: a `clearance-summary` row is a normal dataset row billed once as `trademark-record` ($0.006). There is no extra fee for computing the verdict. `CLEAR` rows are billed the same way (turn them off with `includeClearRows: false`).
- **v3 additions are free**: similarity scoring (`referenceMark`), owner watchlist attribution (`ownerNames[]`), `markImageUrl` and notifications (`notifyWebhookUrl`) add no charge. A `firstRunMode: "baseline"` first run emits 0 rows, so it bills **$0** (start event only).
- **Free-plan $0 defence**: when `APIFY_IS_AT_HOME=1` and `APIFY_USER_IS_PAYING != 1`, the Actor detects a free-plan user and caps the run at `freeTierMaxResults` rows (default **15**), also lowering the per-query ceiling to the same value. `RUN_SUMMARY.planLimits` records `freeTierCapApplied`, `rowsEmitted`, `rowsSkippedByCap` and `reason`; a warning is logged. Local and paid-plan runs are not capped (official docs: `APIFY_USER_IS_PAYING` is `1` for paying users).
- **`maxResultsPerQuery` default**: lowered from 50 to **20** to avoid unprofitable compute. Cost is still bounded by the input (one PPE charge per record).
- **Apify developer revenue policy**: `0.8 × revenue − platform costs`; runs by free-plan users generate $0 developer revenue. Documented transparently in the README Pricing / Free-plan cap sections.
- Note: actual per-record platform usage and PPE deduction should be measured in the Apify Console after publishing (unverified before publish).

## 4. Store page structure (README order)

1. One-line value (deadline & change watchtower) + v3 additions + "not legal advice" notice
2. Why this Actor — deadline & change watchtower
3. What you get (field table + status groups + riskFlags table)
4. Clearance mode (CLEAR / CONFLICT / DEAD_ONLY / REVIEW table + summary fields)
4b. **v3.0.0 features** (similarity, `newFilingsDays`, `firstRunMode`, `notifyWebhookUrl`, `ownerNames[]`, `markImageUrl`)
4c. **Vertical quick-start presets (v3)** — Amazon Brand Registry, Etsy/KDP, US portfolio tower, small IP firm competitor watchlist
5. Quick start (USPTO search, clearance, owner, number lookup, daily watch, EUIPO Beta)
6. **`## MCP usage`** — `https://mcp.apify.com?tools=YOUR_USERNAME/trademark-intelligence`, `npx @apify/actors-mcp-server --tools ...`, agent prompts
7. Input reference table (`ownerNames`, `newFilingsDays`, `firstRunMode`, `referenceMark`, `notifyWebhookUrl`, …)
8. Example output JSON (trademark record + similarity fields + clearance summary row)
9. How it works
10. Pricing (event table + clearance-verdict policy + free-plan cap + v3 notes)
11. Limitations & notes (USPTO unofficial tmsearch contract, 10K window, EUIPO Beta, TMview not supported, similarity heuristic, webhook SSRF guard, not legal advice)
12. FAQ
13. Local development

## 5. Positioning highlights

| Gap in competing Actors | This Actor |
|---|---|
| No change tracking | `watchMode` + `onlyChanges` + `changeType` / `changedFields` / `previousStatusGroup` with KV snapshots, changed rows at $3 / 1K |
| First watch run bills every row | `firstRunMode: "baseline"` — run 1 saves the snapshot with **0 rows emitted / $0** |
| No normalized status or deadline risk | `statusGroup` (14 groups) + `riskFlags` / `riskNotes` / `riskLevel` (RENEWAL_DUE_SOON, OFFICE_ACTION, OPPOSED, MAINTENANCE_OVERDUE, ...) |
| No clearance summary | One `CLEAR` / `CONFLICT` / `DEAD_ONLY` / `REVIEW` row per search term with `topConflicts` and a Clearance Summary view |
| Fuzzy look-alike score missing (dltik only) | `referenceMark` → `similarityScore` 0–100 (Jaro-Winkler 60% · Soundex 20% · Nice-class overlap 20%), `similarityBand` HIGH/MEDIUM/LOW, Similarity ranking view; `topConflicts[].similarityScore` in clearance mode |
| Competitor watchlists need one search per owner | `ownerNames[]` queries many owners in one run, de-duplicated by serial, attributed via `matchedOwner` |
| Alerts only through Apify webhooks | `notifyWebhookUrl` built in — Slack `text` or structured JSON (`event`, `runSummary`, `changesCount`, `newCount`, `changedCount`, `upcomingDeadlines`), SSRF-guarded, failure never fails the run |
| Image URLs only in some competitors | `markImageUrl` — public USPTO TSDR mark drawing endpoint (verified 200 `image/png`), `null` for EUIPO |
| EU via unofficial scraping | Official EUIPO API with the user's own free key only (Beta); **TMview not supported**; no scraping |
| Multiple stacked price tiers | Single $6 / 1K record event + $3 / 1K changed-row event, predictable cost |

## 6. Pre-publish requirements

- Keep "not legal advice", "public register data", "EUIPO Beta — bring your own free official API key" and "TMview not supported" notices.
- Do not call it an "official USPTO API" — describe it as **"the public service behind USPTO's Trademark Search site + TSDR status"**.
- Do not add EUIPO eSearch scraping (terms-of-use issue), and state that TMview is not supported.
- Present `similarityScore` honestly as a text heuristic (Jaro-Winkler + Soundex + Nice overlap) — not a likelihood-of-confusion analysis; Soundex is Latin-script only.
- Document the webhook security model (HTTPS public hosts only, no redirects, 10 s timeout, URL redacted from RUN_SUMMARY).
- Document the free-plan cap and the $0 free-plan revenue policy in the README.
- Upload `.actor/icon.png` (512×512) in the Apify Console.
- Register both `pricing.json` events (`trademark-record` $0.006 primary, `trademark-changed` $0.003) in Console Pay-per-Event.
