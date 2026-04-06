from __future__ import annotations

import re

from ..normalization.label_normalizer import normalize_text


_CHARGER_LABEL_TOKENS = ("tolto", "toltesi", "tolt", "charger", "charging")


def parse_combined_charger(label: str, value: str) -> list[tuple[str, str]]:
    normalized_label = normalize_text(label)
    if not any(token in normalized_label for token in _CHARGER_LABEL_TOKENS):
        return []

    raw_text = f"{label} {value}"
    voltage_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*v\b", raw_text, flags=re.IGNORECASE)
    frequency_match = re.search(
        r"((?:-?\d+(?:[.,]\d+)?)\s*(?:/\s*-?\d+(?:[.,]\d+)?)?\s*hz)\b",
        raw_text,
        flags=re.IGNORECASE,
    )
    if not voltage_match or not frequency_match:
        return []

    return [
        ("charger_input_voltage_v", f"{voltage_match.group(1)}V"),
        ("charger_frequency_hz", re.sub(r"\s+", " ", frequency_match.group(1)).strip()),
    ]
