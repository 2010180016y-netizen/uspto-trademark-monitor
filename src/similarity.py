"""Pure-Python trademark similarity scoring (v3 — Jaro-Winkler · Soundex · Nice overlap).

No third-party packages: only the standard library. The score is a transparent
text heuristic to rank/flag possible look-alikes — **not** a likelihood-of-
confusion analysis and **not legal advice**.

Components
----------
* ``jaroWinkler``  — Jaro-Winkler similarity (0–1) of the normalised mark text
  (upper-cased, alphanumerics only, spaces removed).
* ``phonetic``     — Soundex code equality for Latin-script marks (0 or 1).
  Marks without ASCII letters (e.g. Korean wordmarks) have no Soundex code and
  the phonetic component is skipped (weights re-normalised).
* ``niceClass``    — Jaccard overlap of the Nice class sets (0–1) when both the
  reference and the candidate carry classes.
* ``similarityScore`` — weighted mean of the available components × 100 (0–100).
* ``similarityBand``  — ``HIGH`` (≥ 85), ``MEDIUM`` (≥ 65), otherwise ``LOW``.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from . import config

_SOUNDEX_MAP = {
    "B": "1", "F": "1", "P": "1", "V": "1",
    "C": "2", "G": "2", "J": "2", "K": "2", "Q": "2", "S": "2", "X": "2", "Z": "2",
    "D": "3", "T": "3",
    "L": "4",
    "M": "5", "N": "5",
    "R": "6",
}


def normalize_mark(text: Any) -> str:
    """Upper-case and keep only letters/digits (Unicode-aware), collapsed to one string."""
    raw = str(text or "").upper()
    return re.sub(r"[^0-9A-Z\u00c0-\u024f\uac00-\ud7a3]+", "", raw)


def jaro(s1: str, s2: str) -> float:
    """Jaro similarity (0–1) for two already-normalised strings."""
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if not len1 or not len2:
        return 0.0
    match_distance = max(len1, len2) // 2 - 1
    if match_distance < 0:
        match_distance = 0
    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0
    for i in range(len1):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = True
            s2_matches[j] = True
            matches += 1
            break
    if matches == 0:
        return 0.0
    # Count transpositions among the matched characters.
    t = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            t += 1
        k += 1
    transpositions = t / 2.0
    return (matches / len1 + matches / len2 + (matches - transpositions) / matches) / 3.0


def jaro_winkler(s1: str, s2: str, *, prefix_scale: float = 0.1, max_prefix: int = 4) -> float:
    """Jaro-Winkler similarity (0–1) with the standard Winkler prefix bonus."""
    j = jaro(s1, s2)
    if j <= 0.7:
        return j
    prefix = 0
    for a, b in zip(s1, s2):
        if a != b or prefix >= max_prefix:
            break
        prefix += 1
    return min(1.0, j + prefix * prefix_scale * (1.0 - j))


def soundex(text: Any) -> str | None:
    """American Soundex code (letter + 3 digits) for the first Latin word, or None.

    Vowels (A E I O U) and H, W, Y act as separators: they reset the previous
    code so double consonants separated by a vowel are not collapsed. Two
    adjacent letters with the same code are collapsed.
    """
    raw = str(text or "").upper()
    words = re.findall(r"[A-Z]+", raw)
    if not words:
        return None
    word = words[0]
    first = word[0]
    digits: list[str] = []
    prev_code = _SOUNDEX_MAP.get(first, "")
    for ch in word[1:]:
        if ch in _SOUNDEX_MAP:
            code = _SOUNDEX_MAP[ch]
            if code != prev_code:
                digits.append(code)
            prev_code = code
        elif ch in "HW":
            # H and W are ignored (they do not separate equal codes)
            continue
        else:
            # vowels (A E I O U Y) separate equal codes
            prev_code = ""
    return (first + "".join(digits) + "000")[:4]


def _to_class_set(values: Iterable[Any] | None) -> set[int]:
    out: set[int] = set()
    for value in values or []:
        if value is None:
            continue
        digits = "".join(ch for ch in str(value) if ch.isdigit())
        if digits:
            num = int(digits)
            if 1 <= num <= 45:
                out.add(num)
    return out


def nice_class_overlap(reference_classes: Iterable[Any] | None, candidate_classes: Iterable[Any] | None) -> float | None:
    """Jaccard overlap of two Nice class sets (0–1), or None when either side is empty."""
    ref = _to_class_set(reference_classes)
    cand = _to_class_set(candidate_classes)
    if not ref or not cand:
        return None
    inter = len(ref & cand)
    union = len(ref | cand)
    return inter / union if union else None


def band_for_score(score: float) -> str:
    """Map a 0–100 score to HIGH / MEDIUM / LOW."""
    for name, threshold in config.SIMILARITY_BANDS:
        if score >= threshold:
            return name
    return "LOW"


def score_similarity(
    reference_mark: Any,
    candidate_mark: Any,
    *,
    reference_classes: Iterable[Any] | None = None,
    candidate_classes: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Score how similar a candidate mark is to a reference mark.

    Returns a dict: ``similarityScore`` (int 0–100), ``similarityBand``
    (HIGH/MEDIUM/LOW) and the components in ``similarityDetail``. When either
    mark is empty the score is 0 / LOW with no components.
    """
    ref_norm = normalize_mark(reference_mark)
    cand_norm = normalize_mark(candidate_mark)
    if not ref_norm or not cand_norm:
        return {
            "similarityScore": 0,
            "similarityBand": "LOW",
            "similarityDetail": None,
        }

    jw = jaro_winkler(ref_norm, cand_norm)
    ref_soundex = soundex(reference_mark)
    cand_soundex = soundex(candidate_mark)
    phonetic: float | None = None
    if ref_soundex and cand_soundex:
        phonetic = 1.0 if ref_soundex == cand_soundex else 0.0
    class_overlap = nice_class_overlap(reference_classes, candidate_classes)

    components: dict[str, float] = {"jaroWinkler": jw}
    if phonetic is not None:
        components["phonetic"] = phonetic
    if class_overlap is not None:
        components["niceClass"] = class_overlap

    weights = {k: float(config.SIMILARITY_WEIGHTS.get(k, 0.0)) for k in components}
    total_weight = sum(weights.values()) or 1.0
    weighted = sum(components[k] * weights[k] for k in components) / total_weight
    score = int(round(max(0.0, min(1.0, weighted)) * 100))

    detail = {
        "jaroWinkler": round(jw, 4),
        "phoneticMatch": phonetic,
        "niceClassOverlap": class_overlap,
        "soundexReference": ref_soundex,
        "soundexCandidate": cand_soundex,
        "normalizedReference": ref_norm,
        "normalizedCandidate": cand_norm,
    }
    return {
        "similarityScore": score,
        "similarityBand": band_for_score(score),
        "similarityDetail": detail,
    }


def score_clearance_conflict(term: Any, candidate_name: Any) -> int:
    """Compact 0–100 similarity score between a clearance search term and a mark name."""
    return int(score_similarity(term, candidate_name)["similarityScore"])


def apply_similarity(
    record: dict[str, Any],
    reference_mark: str,
    reference_classes: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Attach similarityScore / similarityBand / similarityDetail to a trademark record."""
    result = score_similarity(
        reference_mark,
        record.get("trademarkName"),
        reference_classes=reference_classes,
        candidate_classes=record.get("niceClasses"),
    )
    record["similarityScore"] = result["similarityScore"]
    record["similarityBand"] = result["similarityBand"]
    record["similarityDetail"] = result["similarityDetail"]
    return record
