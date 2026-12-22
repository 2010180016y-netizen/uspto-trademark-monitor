import json
from pathlib import Path

from src.pipeline import resolve_input

ROOT = Path(__file__).parent.parent


def _text(path):
    return (ROOT / path).read_text(encoding="utf-8")


def _json(path):
    return json.loads(_text(path))


def test_readme_v3_features_and_vertical_presets():
    readme = _text("README.md")
    for kw in (
        "referenceMark", "referenceNiceClasses", "similarityScore", "similarityBand",
        "newFilingsDays", "firstRunMode", "baseline", "notifyWebhookUrl",
        "notifyOnlyOnChanges", "notifyIncludeDeadlines", "ownerNames", "matchedOwner", "markImageUrl",
    ):
        assert kw in readme, kw
    assert "## v3.0.0 features" in readme
    assert "## Vertical quick-start presets (v3)" in readme
    low = readme.lower()
    assert "amazon brand registry" in low
    assert "etsy" in low and "kdp" in low
    assert "portfolio" in low and "watchtower" in low
    assert "ip firm" in low and "competitor watchlist" in low
    assert "examples/" in readme and "sample_v3_watch_webhook.json" in readme
    # v3 limitations are documented honestly
    assert "jaro-winkler" in low and "soundex" in low
    assert "ssrf" in low and "https only" in low
    assert "not legal advice" in low


def test_changelog_has_v3_entry():
    changelog = _text("CHANGELOG.md")
    assert "## [3.0.0]" in changelog
    for kw in ("similarity", "newFilingsDays", "firstRunMode", "notifyWebhookUrl", "ownerNames", "markImageUrl"):
        assert kw in changelog, kw


def test_actor_json_v3_metadata():
    actor = _json(".actor/actor.json")
    assert actor["version"] == "3.0"
    desc = actor["description"]
    for kw in ("similarity scoring", "new-filings feed", "owner portfolio watchlist", "Slack/webhook"):
        assert kw in desc, kw
    # v2 discoverability basics are kept
    assert "No API Key" in actor["title"]
    assert set(actor["categories"]) == {
        "BRAND_MONITORING", "GOVERNMENT_AND_PUBLIC_DATA", "DEVELOPER_TOOLS", "MCP_SERVER",
    }
    assert "not legal advice" in desc.lower()


def test_examples_and_sample_v3_input_are_valid():
    files = sorted((ROOT / "examples").glob("*.json")) + [ROOT / "sample_v3_watch_webhook.json"]
    names = {p.name for p in files}
    assert {
        "01_amazon_brand_registry_check.json",
        "02_etsy_kdp_product_name_clearance.json",
        "03_us_portfolio_renewal_office_action_tower.json",
        "04_small_ip_firm_competitor_watchlist.json",
        "sample_v3_watch_webhook.json",
    } <= names
    for path in files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        inp = resolve_input(raw)  # must not raise InputError
        assert inp["offices"] == ["USPTO"]
    preset1 = resolve_input(json.loads(_text("examples/01_amazon_brand_registry_check.json")))
    assert preset1["clearanceMode"] is True and preset1["referenceMark"] == "BRANDNAME"
    preset3 = resolve_input(json.loads(_text("examples/03_us_portfolio_renewal_office_action_tower.json")))
    assert preset3["watchMode"] is True and preset3["firstRunMode"] == "baseline"
    preset4 = resolve_input(json.loads(_text("examples/04_small_ip_firm_competitor_watchlist.json")))
    assert len(preset4["ownerNames"]) == 3 and preset4["newFilingsDays"] == 30


def test_v3_live_samples_match_dataset_schema():
    schema = _json(".actor/dataset_schema.json")["fields"]["properties"]
    sim_records = _json("sample_v3_similarity_output.json")
    assert len(sim_records) >= 2
    for rec in sim_records:
        for key in rec:
            assert key in schema, f"field {key} not declared in dataset schema"
        assert isinstance(rec["similarityScore"], int) and 0 <= rec["similarityScore"] <= 100
        assert rec["similarityBand"] in ("HIGH", "MEDIUM", "LOW")
        assert rec["markImageUrl"] == f"https://tsdr.uspto.gov/img/{rec['serialNumber']}/large"
    assert max(r["similarityScore"] for r in sim_records) == 100
    nike_mind = next(r for r in sim_records if r["trademarkName"] == "NIKE MIND")
    assert nike_mind["similarityScore"] == 100 and nike_mind["similarityBand"] == "HIGH"

    owner_records = _json("sample_v3_owner_watch.json")
    assert len(owner_records) == 4
    for rec in owner_records:
        for key in rec:
            assert key in schema, f"field {key} not declared in dataset schema"
        assert rec["matchedOwner"] in ("Nike, Inc.", "OpenAI OpCo, LLC")
    assert len({r["matchedOwner"] for r in owner_records}) == 2
    assert len({r["serialNumber"] for r in owner_records}) == 4


def test_v3_live_validation_report():
    report = _json("validation_report_v3.json")
    sc = report["scenarios"]
    assert set(sc) == {
        "H_mark_image_url_probe",
        "I_reference_mark_similarity",
        "J_new_filings_baseline_watch",
        "K_owner_names_bulk_watchlist",
        "L_webhook_notification_mock_sender",
    }
    h = sc["H_mark_image_url_probe"]
    assert h["allReal200Png"] is True and h["unknownSerial404"] is True
    assert all(p["status"] == 200 and p["contentType"].startswith("image/png") for p in h["probes"] if p["serial"] != "99999999")

    i = sc["I_reference_mark_similarity"]
    assert i["allScored"] is True and i["records"] >= 2
    assert i["similarity"]["bands"]["HIGH"] >= 1
    assert any(s["similarityScore"] == 100 and s["similarityBand"] == "HIGH" for s in i["scores"])

    j = sc["J_new_filings_baseline_watch"]
    assert j["run1"]["firstRunBaseline"] is True and j["run1"]["recordsEmitted"] == 0
    assert j["run1"]["firstRunBaselineSavedCount"] >= 1 and j["run1"]["chargeEvents"] == {}
    assert j["run1"]["rowsSkippedByFirstRunBaseline"] == j["run1"]["firstRunBaselineSavedCount"]
    assert j["run2"]["firstRunBaseline"] is False and j["run2"]["firstRun"] is False
    assert j["run2"]["recordsEmitted"] == 0 and j["run2"]["unchanged"] >= 1

    k = sc["K_owner_names_bulk_watchlist"]
    assert k["bothOwnersPresent"] is True and k["uniqueSerials"] is True
    assert k["records"] == 4 and k["searchRequests"] == 2

    l = sc["L_webhook_notification_mock_sender"]
    assert l["externalPost"] is False and l["notification"]["sent"] is True
    assert l["notification"]["payloadKind"] == "slack"
    assert l["urlRedactedInSummary"] is True and l["urlNotInSummaryJson"] is True
    assert "text" in l["captured"][0]["payload"]
