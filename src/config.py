"""Static configuration for the Trademark Intelligence Actor.

All endpoints, limits and thresholds live here so that USPTO's versioned
trademark-search path and the risk-flag windows can be changed in one place.
"""

from __future__ import annotations

import os
from typing import Any, Mapping

ACTOR_NAME = "trademark-intelligence"
ACTOR_VERSION = "3.0.0"

# --------------------------------------------------------------------------- #
# User-Agent (courteous, identifiable). No browser spoofing: both USPTO and
# EUIPO identify callers by this header in their access logs.
# --------------------------------------------------------------------------- #
USER_AGENT = os.environ.get(
    "TRADEMARK_ACTOR_USER_AGENT",
    "ApifyTrademarkIntelligence/1.0 (+https://apify.com/; public-register-research)",
)

# --------------------------------------------------------------------------- #
# USPTO — public endpoints behind the official Trademark Search (tmsearch) UI
#
#   * configuration.json publishes the versioned search service path
#     ("serviceUrlSearchElastic") and the TSDR detail proxy template.
#   * The search service takes an Elasticsearch query body and is keyless.
#   * The TSDR detail proxy needs the serial number only.
#
# Neither is a formally documented developer API (see README & PRELAUNCH
# checklist); the Actor re-discovers both from configuration.json on every run
# so a path bump does not break it.
# --------------------------------------------------------------------------- #
USPTO_CONFIG_URL = "https://tmsearch.uspto.gov/configuration.json"
USPTO_FALLBACK_SEARCH_URL = "https://tmsearch.uspto.gov/prod-stage-v1-0-0/tmsearch"
USPTO_FALLBACK_DETAIL_URL = "https://tmsearch.uspto.gov/tsdr-api-v1-0-0/tsdr-api?serialNumber={serial}"
USPTO_CASE_URL = (
    "https://tsdr.uspto.gov/#caseNumber={serial}&caseSearchType=US_APPLICATION"
    "&caseType=DEFAULT&searchType=statusSearch"
)
USPTO_UI_URL = "https://tmsearch.uspto.gov/search/search-results/{serial}"
# Public TSDR mark drawing endpoint (keyless). Verified live 2026-12-22: HTTP 200
# image/png for 6/6 real serials (live and dead marks), 404 for unknown serials.
USPTO_MARK_IMAGE_URL = "https://tsdr.uspto.gov/img/{serial}/large"
USPTO_MAX_RESULT_WINDOW = 10_000  # Elasticsearch from+size ceiling observed on tmsearch
USPTO_MAX_PAGE_SIZE = 100  # tested: size=100 returns 100 hits (~265 KB)
USPTO_DEFAULT_DELAY_MS = 350  # polite pacing measured safe in burst test
USPTO_WAF_TOKEN_ENV = "USPTO_WAF_TOKEN"  # optional escape hatch (header aws-waf-token)
USPTO_ACKNOWLEDGEMENT = "Source: United States Patent and Trademark Office (USPTO), tmsearch.uspto.gov"

# Fields requested from tmsearch (_source filter). Keeps responses small.
USPTO_SOURCE_FIELDS = [
    "id",
    "wordmark",
    "wordmarkPseudoText",
    "registrationId",
    "registrationDate",
    "supplementalRegistrationDate",
    "filedDate",
    "statusCode",
    "statusDescription",
    "alive",
    "registered",
    "abandonDate",
    "cancelDate",
    "renewalDate",
    "renewalCount",
    "publishForOppositionDate",
    "priorityDate",
    "internationalClass",
    "goodsAndServices",
    "ownerName",
    "ownerFullText",
    "ownerCity",
    "ownerStateCountryAddress",
    "ownerEntity",
    "ownerCitizenship",
    "ownerDBA",
    "ownerType",
    "attorney",
    "markDescription",
    "markType",
    "designCode",
    "designCodeDescription",
    "drawingCode",
    "drawingCodeDescription",
    "standardCharacterClaim",
    "currentBasis",
    "originalBasis",
    "disclaimer",
    "translation",
    "transliteration",
    "usClass",
    "firstUseAnyDate",
    "firstUseCommerceDate",
    "assignmentRecorded",
    "applicationFormSection8Full6Year",
    "applicationFormSection8Partial10Year",
    "applicationFormSection8Full10Year",
    "applicationFormSection15",
    "applicationFormSection12C",
    "internationalId",
    "internationalUSRefNum",
    "priorRegistrationIds",
    "markName",
    "formerRegistration",
    "proceedings",
]

# --------------------------------------------------------------------------- #
# EUIPO — official "Trademark Search" API (dev.euipo.europa.eu)
#   OAuth2 client_credentials, scope "uid", plus X-IBM-Client-Id header.
#   Free of charge, but requires an EUIPO account + app + approved subscription
#   (docs: ~1 day sandbox, up to a week+ production).
# --------------------------------------------------------------------------- #
EUIPO_PROD_TOKEN_URL = "https://euipo.europa.eu/cas-server-webapp/oidc/accessToken"
EUIPO_PROD_API_BASE = "https://api.euipo.europa.eu/trademark-search"
EUIPO_SANDBOX_TOKEN_URL = "https://auth-sandbox.euipo.europa.eu/oidc/accessToken"
EUIPO_SANDBOX_API_BASE = "https://api-sandbox.euipo.europa.eu/trademark-search"
EUIPO_SCOPE = "uid"
EUIPO_MAX_PAGE_SIZE = 100
EUIPO_DEFAULT_DELAY_MS = 1000
EUIPO_UI_URL = "https://euipo.europa.eu/eSearch/#details/trademarks/{application_number}"

# --------------------------------------------------------------------------- #
# Risk-flag windows (days)
# --------------------------------------------------------------------------- #
RENEWAL_SOON_DAYS = 180
EXPIRY_SOON_DAYS = 180
NEW_FILING_DAYS = 90
OFFICE_ACTION_RECENT_DAYS = 365

# --------------------------------------------------------------------------- #
# Limits / pricing defaults (v2 — free-plan defence)
# --------------------------------------------------------------------------- #
# Default per-query cap requested when the input does not say otherwise. Lowered
# from 50 to 20 so a default run does not burn unpaid compute on speculative rows.
DEFAULT_MAX_RESULTS_PER_QUERY = 20
# Apify does not pay developers for runs started by users on the free plan
# (official: profit = 0.8 x revenue - platform costs, free-plan runs excluded).
# When such a run is detected (APIFY_IS_AT_HOME=1 and APIFY_USER_IS_PAYING != 1)
# the run is hard-capped to this many rows (and the same per-query ceiling).
FREE_TIER_DEFAULT_MAX_RESULTS = 15

# --------------------------------------------------------------------------- #
# Clearance screening (v2 — Top 1)
# --------------------------------------------------------------------------- #
CLEARANCE_VERDICTS = ("CLEAR", "CONFLICT", "DEAD_ONLY", "REVIEW")
CLEARANCE_TOP_CONFLICTS_LIMIT = 5
# Risk flags that turn a live match into a caution candidate ("주의 플래그").
CLEARANCE_CAUTION_FLAGS = {
    "OFFICE_ACTION",
    "OPPOSITION_PENDING",
    "PROCEEDING_PENDING",
    "SUSPENDED",
    "RESPONSE_DUE",
    "CANCELLATION_PENDING",
    "APPEAL_PENDING",
    "PUBLISHED_FOR_OPPOSITION",
}
# Status groups that mean "in progress" (진행 중) for a live match.
CLEARANCE_PENDING_GROUPS = {
    "PENDING",
    "PUBLISHED_FOR_OPPOSITION",
    "OPPOSED",
    "APPEALED",
    "CANCELLATION_PENDING",
}
CLEARANCE_DISCLAIMER = (
    "Clearance screening verdict from public register data for information and research only — "
    "not legal advice. A CLEAR verdict is not a guarantee of registrability or freedom to use a name; "
    "similarity is a keyword heuristic (exact / leading-word / phrase / substring) and is not a "
    "likelihood-of-confusion analysis. Always have a trademark attorney review before filing or launching. "
    "USPTO data is a U.S. Government work in the public domain (17 U.S.C. §105); source acknowledged: "
    "United States Patent and Trademark Office (USPTO). EUIPO data via the official EUIPO Trademark Search API."
)

# --------------------------------------------------------------------------- #
# Similarity scoring (v3 — referenceMark / clearance topConflicts)
# --------------------------------------------------------------------------- #
# Composite score 0-100 = weighted mean of the components that are available:
#   Jaro-Winkler on the normalised mark text (0-1) · Soundex phonetic match (0/1) ·
#   Nice-class overlap Jaccard (0-1). Weights are re-normalised when a component
#   is unavailable (e.g. no reference classes, or a non-Latin mark has no Soundex).
SIMILARITY_WEIGHTS = {"jaroWinkler": 0.60, "phonetic": 0.20, "niceClass": 0.20}
SIMILARITY_BANDS = (("HIGH", 85), ("MEDIUM", 65))  # score >= 85 HIGH, >= 65 MEDIUM, else LOW

# --------------------------------------------------------------------------- #
# v3 — new-filing feed, first-run baseline, owner watchlist, notifications
# --------------------------------------------------------------------------- #
NEW_FILINGS_DAYS_MAX = 365
FIRST_RUN_MODES = ("emitAll", "baseline")
OWNER_NAMES_MAX = 100

# Webhook notifications (Slack incoming webhook or generic JSON POST).
NOTIFY_TIMEOUT_S = 10.0
NOTIFY_MAX_DEADLINES = 10
NOTIFY_SLACK_HOSTS = {"hooks.slack.com"}
# Risk flags that make an emitted record an "upcoming deadline" for the digest.
NOTIFY_DEADLINE_FLAGS = {
    "RENEWAL_DUE_SOON",
    "RENEWAL_OVERDUE",
    "MAINTENANCE_OVERDUE",
    "EXPIRY_SOON",
    "RESPONSE_DUE",
    "OFFICE_ACTION",
    "OPPOSITION_PENDING",
    "OPPOSITION_WINDOW_OPEN",
}

# --------------------------------------------------------------------------- #
# Storage / events
# --------------------------------------------------------------------------- #
EVENT_RECORD = "trademark-record"  # $0.006 / record — new records, full lookups, clearance rows
EVENT_CHANGED = "trademark-changed"  # $0.003 / record — CHANGED watch records only
RUN_SUMMARY_KEY = "RUN_SUMMARY"
DEFAULT_STATE_KEY = "trademark-watch-state"
SNAPSHOT_RETENTION_DAYS = 90
MAX_STATE_RECORDS = 50_000

DISCLAIMER = (
    "Public register data for information and research only — not legal advice. "
    "Verify with the official register before acting. "
    "USPTO data is a U.S. Government work in the public domain (17 U.S.C. §105); "
    "source acknowledged: United States Patent and Trademark Office (USPTO). "
    "EUIPO data via the official EUIPO Trademark Search API under EUIPO API Conditions of Use."
)


def detect_user_plan(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Detect the Apify plan of the user who started this run.

    Official platform environment variables
    (https://docs.apify.com/actors/development/programming-interface/environment-variables):

    * ``APIFY_IS_AT_HOME`` — ``1`` when the Actor runs on Apify servers (unset locally).
    * ``APIFY_USER_IS_PAYING`` — ``1`` when the user who started the run is on a paid plan
      (``0`` or unset on the platform = free plan). Runs on the free plan generate no
      developer revenue.

    Read on every call (not at import time) so the behaviour can be simulated with
    environment variables in local tests and local runs:

    * on the platform (``APIFY_IS_AT_HOME=1``): paid if ``APIFY_USER_IS_PAYING=1``, else free;
    * locally (no ``APIFY_IS_AT_HOME``): ``APIFY_USER_IS_PAYING=0`` simulates a free-plan
      user (cap applies), ``APIFY_USER_IS_PAYING=1`` simulates a paid user, unset = local
      development (no cap).
    """
    env = os.environ if env is None else env
    at_home = str(env.get("APIFY_IS_AT_HOME", "")).strip() == "1"
    paying_raw = env.get("APIFY_USER_IS_PAYING")
    if paying_raw is None or str(paying_raw).strip() == "":
        user_is_paying: bool | None = None
    else:
        user_is_paying = str(paying_raw).strip() == "1"
    if at_home:
        tier = "paid" if user_is_paying else "free"
    elif user_is_paying is False:
        tier = "free"  # local simulation: APIFY_USER_IS_PAYING=0
    elif user_is_paying is True:
        tier = "paid"  # local simulation: APIFY_USER_IS_PAYING=1
    else:
        tier = "local"
    return {
        "tier": tier,
        "isAtHome": at_home,
        "userIsPaying": user_is_paying,
        "simulated": (not at_home) and user_is_paying is not None,
        "isFreeTier": tier == "free",
    }
