from src.queries import (
    build_euipo_rsql,
    build_uspto_lookup_body,
    build_uspto_search_body,
    normalize_nice_classes,
    uspto_term_clause,
)


def test_normalize_nice_classes():
    assert normalize_nice_classes(["9", "025", "IC 042", 25]) == ["IC 009", "IC 025", "IC 042"]
    assert normalize_nice_classes(["0", "46", "abc"]) == []


def test_wordmark_contains_clause():
    clause = uspto_term_clause("NIKE AIR", "wordmark", "contains")
    assert clause == {"match": {"wordmark": {"query": "NIKE AIR", "operator": "and"}}}


def test_wordmark_exact_and_starts_with():
    assert uspto_term_clause("NIKE", "wordmark", "exact") == {"match_phrase": {"wordmark": "NIKE"}}
    assert uspto_term_clause("OPEN", "wordmark", "starts_with") == {"match_phrase_prefix": {"wordmark": "OPEN"}}


def test_owner_goods_all_clauses():
    assert uspto_term_clause("Nike, Inc.", "owner") == {"match": {"ownerName": {"query": "Nike, Inc.", "operator": "and"}}}
    assert uspto_term_clause("software", "goodsServices") == {"match": {"goodsAndServices": {"query": "software", "operator": "and"}}}
    all_clause = uspto_term_clause("OPENAI", "all")
    assert all_clause["bool"]["minimum_should_match"] == 1
    assert len(all_clause["bool"]["should"]) == 4


def test_search_body_filters():
    body = build_uspto_search_body(
        term="NIKE",
        nice_classes=["9", "25"],
        status_filter="registered",
        filed_from="2025-01-01",
        filed_to="2026-12-31",
        page_from=100,
        page_size=500,
        sort_by="newest",
    )
    assert body["from"] == 100
    assert body["size"] == 100  # clamped to the tested page size
    must = body["query"]["bool"]["must"]
    assert {"terms": {"internationalClassExact": ["IC 009", "IC 025"]}} in must
    assert {"term": {"registered": True}} in must
    assert {"range": {"filedDate": {"gte": "2025-01-01T00:00:00", "lte": "2026-12-31T23:59:59"}}} in must
    assert body["sort"] == [{"filedDate": {"order": "desc"}}, {"id": {"order": "asc"}}]
    assert "_source" in body and "wordmark" in body["_source"]


def test_search_body_pending_status():
    body = build_uspto_search_body(term="OPENAI", status_filter="pending", sort_by="relevance")
    must = body["query"]["bool"]["must"]
    pending = [c for c in must if c.get("bool", {}).get("must")]
    assert pending and {"term": {"alive": True}} in pending[0]["bool"]["must"]
    assert "sort" not in body


def test_lookup_body():
    body = build_uspto_lookup_body(serial_numbers=["99505727"], registration_numbers=["8427885"], page_size=10)
    should = body["query"]["bool"]["should"]
    assert {"terms": {"SN": ["99505727"]}} in should
    assert {"terms": {"RN": ["8427885"]}} in should
    assert body["size"] == 10


def test_euipo_rsql_wordmark_and_filters():
    rsql = build_euipo_rsql(
        term="Open AI",
        nice_classes=["9", 42],
        status_filter="registered",
        filed_from="2023-01-01",
        filed_to="2024-12-31",
    )
    assert 'wordMarkSpecification.verbalElement=="*Open AI*"' in rsql
    assert "niceClasses=all=(9,42)" in rsql
    assert "status==REGISTERED" in rsql
    assert "applicationDate>=2023-01-01" in rsql
    assert "applicationDate<=2024-12-31" in rsql
    assert rsql.count(" and ") == 4


def test_euipo_rsql_exact_owner_numbers_and_errors():
    assert build_euipo_rsql(term="OPENAI", wordmark_match="exact") == "wordMarkSpecification.verbalElement==OPENAI"
    assert build_euipo_rsql(term="OpenAI") == "wordMarkSpecification.verbalElement==*OpenAI*"
    assert build_euipo_rsql(term="OpenAI", search_by="owner") == "applicants.name==*OpenAI*"
    assert build_euipo_rsql(application_numbers=["018000001", "018000002"]) == "applicationNumber=in=(018000001,018000002)"
    assert "status=in=(" in build_euipo_rsql(term="x", status_filter="dead")
    try:
        build_euipo_rsql(term="x", search_by="goodsServices")
    except ValueError as exc:
        assert "goodsServices" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError for EUIPO goodsServices search")
