from __future__ import annotations

from typing import List

from ..normalization.label_normalizer import normalize_text


def has_conflict(values: List[str]) -> bool:
    normalized = [normalize_text(value) for value in values if value and str(value).strip()]
    return len(set(normalized)) > 1
