# Apify Store Listing Guide — Trademark Intelligence (v2)

> Store metadata, SEO, pricing and listing checklist for the `trademark-intelligence` Actor (v2, 2026-12-22).
> v2 = clearance verdict rows, discoverability / MCP basics, free-plan cap and the `trademark-changed` price event.

## 1. Name and title

- **Actor handle**: `trademark-intelligence` (Apify prefixes the user handle: `{user}/trademark-intelligence`)
  - If taken: `uspto-trademark-monitor`, `trademark-renewal-monitor`, `trademark-renewal-watch`
- **Title (`.actor/actor.json` `title`)**
  `USPTO Trademark Renewal, Office Action & Deadline Monitor (No API Key)`
- **SEO title (`seoTitle`)**
  `USPTO Trademark Renewal, Office Action & Deadline Monitor — Watch & Clearance (No API Key)`
- **SEO description (`seoDescription`)**
  `Monitor USPTO trademarks and deadlines without an API key: renewal and Section 8/15 deadlines, office action and opposition risk flags, daily NEW/CHANGED watch, clearance verdict rows (CLEAR/CONFLICT) and an MCP endpoint for AI agents. Not legal advice.`
- **Short Store card description (~250 chars)**
  > Monitor US trademarks with no API key: renewal & Section 8/15 deadlines, office action and opposition risk flags, daily NEW/CHANGED watch, and a one-row CLEAR/CONFLICT clearance verdict per term. EUIPO Beta (own free key). Not legal advice.
- **One-line value proposition**: not another USPTO search tool, but a **deadline & change watchtower** — Section 8/15, renewal, office action and opposition deadlines, plus only what changed since yesterday, with no API key.
- **Keywords to keep in title / summary / SEO**: `Monitor`, `Watch`, `Renewal`, `Office Action`, `Deadline`, `No API Key`, `USPTO`, `trademark clearance`, `CLEAR`, `CONFLICT`, `risk flags`, `MCP`

## 2. Categories, icon and tags

- **`.actor/actor.json` `categories`**:
  `["BRAND_MONITORING", "GOVERNMENT_AND_PUBLIC_DATA", "DEVELOPER_TOOLS", "MCP_SERVER"]`
  - `MCP_SERVER` is the current official ID (singular). `MCP_SERVERS` is a legacy Store API filter alias only and is not used.
  - Store use-case labels (`BRAND_MONITORING`, `GOVERNMENT_AND_PUBLIC_DATA`, `RUN`, ...) may also be applied automatically by Apify after publishing — verify in the Store API `categories` once published.
- **Icon**: `.actor/icon.png` — 512×512 PNG, minimal shield + clock ring + check (flat vector, no text, no gradient). SVG source: `.actor/icon.svg`; regenerate with `python3 scripts/make_icon.py`.
  - The Apify icon (`pictureUrl`) must be uploaded from the Console (not available through the Actor API).
- **Tags / keywords**: `uspto`, `trademark monitor`, `trademark watch`, `trademark renewal`, `office action`, `deadline`, `section 8`, `section 15`, `trademark deadline`, `trademark search`, `trademark status`, `trademark clearance`, `clearance verdict`, `brand protection`, `brand monitoring`, `watchlist`, `no api key`, `euipo`, `trademark`, `intellectual property`, `serial number lookup`, `registration number lookup`, `amazon brand registry`, `risk flags`, `mcp`

## 3. Pricing strategy (Pay-per-Event, `.actor/pricing.json`)

| Event | Price | Charged on |
|---|---|---|
| `trademark-record` (primary) | **$0.006 / record** ($6 / 1K) | Every trademark record (search, number lookup, NEW/UNCHANGED watch rows) **plus one clearance summary verdict row per search term** |
| `trademark-changed` (new in v2) | **$0.003 / record** ($3 / 1K) | Watch-mode records whose `changeType == "CHANGED"` (status, date, owner or class changed since the previous run) |
| `apify-actor-start` | Apify default | Standard Apify start event |

- **Clearance verdict charging**: a `clearance-summary` row is a normal dataset row billed once as `trademark-record` ($0.006). There is no extra fee for computing the verdict. `CLEAR` rows are billed the same way (turn them off with `includeClearRows: false`).
- **Free-plan $0 defence (v2)**: when `APIFY_IS_AT_HOME=1` and `APIFY_USER_IS_PAYING != 1`, the Actor detects a free-plan user and caps the run at `freeTierMaxResults` rows (default **15**), also lowering the per-query ceiling to the same value. `RUN_SUMMARY.planLimits` records `freeTierCapApplied`, `rowsEmitted`, `rowsSkippedByCap` and `reason`; a warning is logged. Local and paid-plan runs are not capped (official docs: `APIFY_USER_IS_PAYING` is `1` for paying users).
- **`maxResultsPerQuery` default**: lowered from 50 to **20** to avoid unprofitable compute. Cost is still bounded by the input (one PPE charge per record).
- **Apify developer revenue policy**: `0.8 × revenue − platform costs`; runs by free-plan users generate $0 developer revenue. Documented transparently in the README Pricing / Free-plan cap sections.
- Note: actual per-record platform usage and PPE deduction should be measured in the Apify Console after publishing (unverified before publish).

## 4. Store page structure (README order)

1. One-line value (deadline & change watchtower) + "not legal advice" notice
2. Why this Actor — deadline & change watchtower (5 differentiators)
3. What you get (field table + status groups + riskFlags table)
4. Clearance mode (CLEAR / CONFLICT / DEAD_ONLY / REVIEW table + summary fields)
5. Quick start (USPTO search, clearance, owner, number lookup, daily watch, EUIPO Beta)
6. **`## MCP usage`** — `https://mcp.apify.com?tools=YOUR_USERNAME/trademark-intelligence`, `npx @apify/actors-mcp-server --tools ...`, three agent prompts
7. Input reference table (`clearanceMode`, `includeClearRows`, `freeTierMaxResults`, ...)
8. Example output JSON (trademark record + clearance summary row)
9. How it works
10. Pricing (event table + clearance-verdict policy + free-plan cap)
11. Limitations & notes (USPTO unofficial tmsearch contract, 10K window, EUIPO Beta, TMview not supported, not legal advice)
12. FAQ
13. Local development

## 5. Positioning highlights

| Gap in one-shot scrapers | This Actor |
|---|---|
| No change tracking | `watchMode` + `onlyChanges` + `changeType` / `changedFields` / `previousStatusGroup` with KV snapshots, changed rows at $3 / 1K |
| No normalized status or deadline risk | `statusGroup` (14 groups) + `riskFlags` / `riskNotes` / `riskLevel` (RENEWAL_DUE_SOON, OFFICE_ACTION, OPPOSED, MAINTENANCE_OVERDUE, ...) |
| No clearance summary | One `CLEAR` / `CONFLICT` / `DEAD_ONLY` / `REVIEW` row per search term with `topConflicts` and a Clearance Summary view |
| EU via unofficial scraping | Official EUIPO API with the user's own free key only (Beta); **TMview not supported**; no scraping |
| Multiple stacked price tiers | Single $6 / 1K record event + $3 / 1K changed-row event, predictable cost |

## 6. Pre-publish requirements

- Keep "not legal advice", "public register data", "EUIPO Beta — bring your own free official API key" and "TMview not supported" notices.
- Do not call it an "official USPTO API" — describe it as **"the public service behind USPTO's Trademark Search site + TSDR status"**.
- Do not add EUIPO eSearch scraping (terms-of-use issue), and state that TMview is not supported.
- Document the free-plan cap and the $0 free-plan revenue policy in the README.
- Upload `.actor/icon.png` (512×512) in the Apify Console.
- Register both `pricing.json` events (`trademark-record` $0.006 primary, `trademark-changed` $0.003) in Console Pay-per-Event.
