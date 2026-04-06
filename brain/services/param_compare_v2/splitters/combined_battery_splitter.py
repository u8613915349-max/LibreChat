from __future__ import annotations

import re

from ..normalization.label_normalizer import normalize_text


_PACKAGE_LABEL_TOKENS = ("package includes", "csomag tartalma", "doboz tartalma", "tartozek")
_BATTERY_LABEL_TOKENS = ("akkumulator", "akku", "battery")


def parse_combined_battery(label: str, value: str) -> list[tuple[str, str]]:
    normalized_label = normalize_text(label)
    if any(token in normalized_label for token in _PACKAGE_LABEL_TOKENS):
        return []
    if not any(token in normalized_label for token in _BATTERY_LABEL_TOKENS):
        return []

    raw_text = f"{label} {value}"
    normalized_text = normalize_text(raw_text)
    pairs: list[tuple[str, str]] = []

    count_match = re.search(r"\b(\d+)\s*(?:db|x)\b", normalized_text, flags=re.IGNORECASE)
    if count_match:
        pairs.append(("battery_count", count_match.group(1)))

    voltage_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*v\b", raw_text, flags=re.IGNORECASE)
    if voltage_match:
        pairs.append(("operating_voltage_v", f"{voltage_match.group(1)} V"))

    deduped: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in pairs:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped
