from __future__ import annotations

from difflib import SequenceMatcher

from .canonicalizer import normalize_text


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


def combined_score(
    name_score: float,
    unit_match: bool,
    value_shape_match: bool,
    exact_value_match: bool,
    family_match: bool = False,
) -> float:
    score = name_score
    if family_match:
        score += 0.20
    if unit_match:
        score += 0.08
    if value_shape_match:
        score += 0.06
    if exact_value_match:
        score += 0.06
    return min(score, 1.0)
