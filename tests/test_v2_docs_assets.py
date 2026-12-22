import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).parent.parent

# Official Apify actor category IDs (apify-shared-js/packages/actor-categories/
# src/actor_categories.ts, checked 2026-12-22). Legacy keys (e.g. MCP_SERVERS)
# are accepted by the Store API filter but are not current IDs.
APIFY_CATEGORY_IDS = {
    # USE_CASE
    "OTHER", "GENERATE_LEADS", "RESEARCH_MARKETS_AND_COMPETITORS", "BRAND_MONITORING",
    "ANALYZE_SEO_AND_MARKETING", "TRACK_PRODUCTS_AND_PRICES", "COLLECT_AND_DISTRIBUTE_CONTENT",
    "DEVELOPER_TOOLS", "MONITOR_AND_ALERT_ON_WEBSITE_CHANGES",
    # INDUSTRY
    "SOCIAL_MEDIA", "ECOMMERCE", "TRAVEL_AND_HOSPITALITY", "REAL_ESTATE", "JOB_PLATFORMS",
    "NEWS_AND_ARTICLES", "MAPS_AND_LOCAL_BUSINESSES", "B2B_AND_COMPANY_DATA",
    "SEARCH_ENGINES_AND_SEO", "FINANCE_AND_CRYPTO", "REVIEW_SITES", "AI_AND_ML",
    "ENTERTAINMENT_AND_STREAMING", "GOVERNMENT_AND_PUBLIC_DATA", "AUTOMOTIVE",
    "CLASSIFIEDS_AND_PEER_TO_PEER", "DEVELOPER_AND_TECH", "GENERIC_SCRAPERS",
    # LABEL
    "OPEN_SOURCE", "AGENT", "AUTOMATION", "INTEGRATION", "MCP_SERVER", "MCP_CONNECTOR",
    "AI_TOOLS", "RUN", "SERVER_ACTOR", "MULTI_TENANT_SERVER", "SINGLE_TENANT_SERVER",
}


def _text(path):
    return (ROOT / path).read_text(encoding="utf-8")


def _json(path):
    return json.loads(_text(path))


def test_actor_json_v2_positioning_categories_icon():
    actor = _json(".actor/actor.json")
    title = actor["title"]
    for kw in ("USPTO", "Trademark", "Renewal", "Office Action", "Deadline", "Monitor", "No API Key"):
        assert kw in title, kw
    assert "Watch" in actor["seoTitle"] or "Monitor" in actor["seoTitle"]
    assert "No API Key" in actor["seoTitle"]

    cats = actor["categories"]
    assert len(cats) == 4
    assert all(c in APIFY_CATEGORY_IDS for c in cats), cats
    assert set(cats) == {"BRAND_MONITORING", "GOVERNMENT_AND_PUBLIC_DATA", "DEVELOPER_TOOLS", "MCP_SERVER"}
    # MCP_SERVERS is the legacy alias; the current official id is MCP_SERVER
    assert "MCP_SERVERS" not in cats

    assert actor["icon"] == "./icon.png"
    assert (ROOT / ".actor" / "icon.png").exists()
    assert (ROOT / ".actor" / "icon.svg").exists()
    assert (ROOT / ".actor" / actor["changelog"]).resolve().exists()
    assert actor["version"].startswith("3.")  # v3.0.0 (v2 test updated for the version bump)


def test_icon_is_512_square_png():
    path = ROOT / ".actor" / "icon.png"
    with Image.open(path) as im:
        assert im.format == "PNG"
        assert im.size == (512, 512)
        assert im.mode in ("RGBA", "RGB")
    assert path.stat().st_size > 3_000  # not an empty placeholder


def test_dataset_schema_keeps_three_views_and_adds_clearance_summary():
    schema = _json(".actor/dataset_schema.json")
    views = schema["views"]
    assert set(views) >= {"overview", "deadlines", "watch", "clearanceSummary"}
    assert views["clearanceSummary"]["title"] == "Clearance Summary"
    fields = schema["fields"]["properties"]
    for f in (
        "recordType", "query", "verdict", "verdictReason", "liveMatchesCount", "deadMatchesCount",
        "exactMatchesCount", "topConflicts", "disclaimer",
    ):
        assert f in fields, f
        assert f in views["clearanceSummary"]["transformation"]["fields"], f
    assert fields["verdict"]["enum"] == ["CLEAR", "CONFLICT", "DEAD_ONLY", "REVIEW", None]
    assert fields["recordType"]["enum"] == ["trademark", "clearance-summary"]
    out = _json(".actor/output_schema.json")
    assert out["properties"]["clearance"]["template"].endswith("view=clearanceSummary")


def test_readme_v2_positioning_mcp_and_honest_euipo():
    readme = _text("README.md")
    for kw in ("Monitor", "Watch", "Renewal", "Office Action", "Deadline", "No API Key"):
        assert kw in readme.split("## What you get")[0], kw
    assert "## MCP usage" in readme
    assert "mcp.apify.com" in readme
    assert "tools=" in readme
    assert "@apify/actors-mcp-server" in readme
    # EUIPO is honestly labelled Beta with bring-your-own free official API key
    low = readme.lower()
    assert "beta" in low and "bring your own" in low
    assert "tmview" in low and "not supported" in low
    # public data source + not legal advice kept
    assert "not legal advice" in readme.lower()
    assert "United States Patent and Trademark Office" in readme
    # clearance mode documented
    assert "clearanceMode" in readme and "CLEAR" in readme and "CONFLICT" in readme
    assert "DEAD_ONLY" in readme and "REVIEW" in readme
    # changed pricing documented
    assert "trademark-changed" in readme and "$0.003" in readme
    assert "freeTierMaxResults" in readme


def test_listing_guide_v2_seo_mcp_euipo():
    guide = _text("docs/LISTING_GUIDE.md")
    for kw in ("Monitor", "Watch", "Renewal", "Office Action", "Deadline", "No API Key"):
        assert kw in guide, kw
    assert "MCP" in guide
    assert "Beta" in guide
    assert "TMview" in guide
    assert "trademark-changed" in guide and "0.003" in guide
    assert "clearance" in guide.lower()
    for kw in ("similarityScore", "ownerNames", "notifyWebhookUrl", "markImageUrl", "firstRunMode"):
        assert kw in guide, kw


def test_prelaunch_checklist_v3_validation():
    checklist = _text("docs/PRELAUNCH_CHECKLIST.md")
    assert "145 passed" in checklist
    assert "$0.006" in checklist and "$0.003" in checklist
    assert "freeTierMaxResults" in checklist or "free-plan cap" in checklist.lower()
    assert "not legal advice" in checklist.lower()
    assert "TMview" in checklist and "Beta" in checklist
    # v3 live validation evidence is recorded in the public checklist
    for kw in ("validation_report_v3.json", "markImageUrl", "referenceMark", "firstRunMode",
               "notifyWebhookUrl", "ownerNames", "similarityScore"):
        assert kw in checklist, kw


def test_changelog_has_v2_entry():
    changelog = _text("CHANGELOG.md")
    assert "2.0" in changelog
    assert "clearance" in changelog.lower()
    assert "trademark-changed" in changelog
    assert "free" in changelog.lower() and "cap" in changelog.lower()
    assert "MCP" in changelog
    assert "icon" in changelog.lower()
