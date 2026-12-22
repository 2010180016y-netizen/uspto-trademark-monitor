from src.similarity import (
    apply_similarity,
    band_for_score,
    jaro,
    jaro_winkler,
    nice_class_overlap,
    normalize_mark,
    score_clearance_conflict,
    score_similarity,
    soundex,
)


def test_normalize_mark_uppercases_and_strips_punctuation():
    assert normalize_mark("Nike, Inc.") == "NIKEINC"
    assert normalize_mark("OPEN AI!") == "OPENAI"
    assert normalize_mark("  nike-mind  ") == "NIKEMIND"
    assert normalize_mark("나이키") == "나이키"
    assert normalize_mark(None) == ""


def test_soundex_standard_examples():
    assert soundex("Robert") == "R163"
    assert soundex("Rupert") == "R163"
    assert soundex("Rubin") == "R150"
    assert soundex("Ashcraft") == "A261"
    assert soundex("Tymczak") == "T522"
    assert soundex("Pfister") == "P236"
    assert soundex("NIKE MIND") == "N200"
    assert soundex("OPEN AI") == "O150"
    # non-Latin marks have no Soundex code
    assert soundex("나이키") is None
    assert soundex("") is None


def test_jaro_and_jaro_winkler_known_values():
    assert jaro("MARTHA", "MARTHA") == 1.0
    assert jaro("", "ABC") == 0.0
    assert abs(jaro_winkler("MARTHA", "MARHTA") - 0.96111) < 0.001
    assert abs(jaro_winkler("DIXON", "DICKSONX") - 0.81333) < 0.001
    # Winkler prefix bonus only applies above the 0.7 Jaro threshold
    assert jaro_winkler("ABC", "XYZ") == jaro("ABC", "XYZ")


def test_nice_class_overlap_is_jaccard():
    assert nice_class_overlap(["9", "25"], ["25", "42"]) == 1 / 3
    assert nice_class_overlap([25], [25]) == 1.0
    assert nice_class_overlap([9], [25]) == 0.0
    assert nice_class_overlap([], ["25"]) is None
    assert nice_class_overlap([25], None) is None
    assert nice_class_overlap(["IC 025", "009"], [25, 9]) == 1.0


def test_score_similarity_high_for_nike_mind_vs_nike():
    result = score_similarity("NIKE MIND", "NIKE", reference_classes=["25"], candidate_classes=[25])
    assert result["similarityScore"] >= 90
    assert result["similarityBand"] == "HIGH"
    detail = result["similarityDetail"]
    assert detail["jaroWinkler"] == 0.9
    assert detail["phoneticMatch"] == 1.0
    assert detail["niceClassOverlap"] == 1.0
    assert detail["soundexReference"] == detail["soundexCandidate"] == "N200"


def test_score_similarity_identical_is_100_and_phonetic():
    assert score_similarity("OPEN AI", "OPENAI")["similarityScore"] == 100
    # Robert / Rupert share the Soundex code R163 → phonetic boost despite spelling difference
    r = score_similarity("ROBERT", "RUPERT")
    assert r["similarityDetail"]["phoneticMatch"] == 1.0
    assert r["similarityDetail"]["soundexReference"] == "R163"
    # Different Soundex → phonetic component 0
    assert score_similarity("NIKE", "SPIKE")["similarityDetail"]["phoneticMatch"] == 0.0


def test_score_similarity_bands_low_medium_high():
    assert score_similarity("NIKE", "ADIDAS", reference_classes=[25], candidate_classes=[25])["similarityBand"] == "LOW"
    assert score_similarity("NIKE", "NIKE MIND", reference_classes=[25], candidate_classes=[25])["similarityBand"] == "HIGH"
    # classes differ → score drops below HIGH but remains MEDIUM
    mid = score_similarity("NIKE", "NIKE MIND", reference_classes=[9], candidate_classes=[25])
    assert mid["similarityBand"] in ("MEDIUM", "LOW")
    assert mid["similarityScore"] < 94
    assert band_for_score(100) == "HIGH"
    assert band_for_score(85) == "HIGH"
    assert band_for_score(84) == "MEDIUM"
    assert band_for_score(65) == "MEDIUM"
    assert band_for_score(64) == "LOW"
    assert band_for_score(0) == "LOW"


def test_score_similarity_handles_missing_and_korean_marks():
    empty = score_similarity("NIKE", "")
    assert empty["similarityScore"] == 0 and empty["similarityBand"] == "LOW" and empty["similarityDetail"] is None
    empty_ref = score_similarity(None, "NIKE")
    assert empty_ref["similarityScore"] == 0
    korean = score_similarity("나이키", "나이키")
    assert korean["similarityScore"] == 100 and korean["similarityBand"] == "HIGH"
    assert korean["similarityDetail"]["phoneticMatch"] is None
    assert score_clearance_conflict("NIKE", "NIKE MIND") == score_similarity("NIKE", "NIKE MIND")["similarityScore"]


def test_apply_similarity_attaches_fields_to_record():
    record = {"recordId": "USPTO:1", "trademarkName": "NIKE MIND", "niceClasses": [25]}
    out = apply_similarity(record, "NIKE", ["25"])
    assert out is record
    assert isinstance(record["similarityScore"], int)
    assert record["similarityBand"] == "HIGH"
    assert record["similarityDetail"]["niceClassOverlap"] == 1.0
