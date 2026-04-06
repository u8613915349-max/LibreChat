from __future__ import annotations

import re

from ..normalization.label_normalizer import normalize_text


_WEIGHT_LABEL_TOKENS = ("suly", "weight", "gepsuly")


def parse_combined_weight(label: str, value: str) -> list[tuple[str, str]]:
    normalized_label = normalize_text(label)
    if not any(token in normalized_label for token in _WEIGHT_LABEL_TOKENS):
        return []

    raw_text = f"{label} {value}".lower()
    normalized_text = normalize_text(f"{label} {value}")
    nums = re.findall(r"-?\d+(?:[.,]\d+)?", raw_text)
    if len(nums) >= 2 and any(token in normalized_text for token in ("netto", "brutto", "kg")):
        gross_index = normalized_text.find("brutto")
        net_index = normalized_text.find("netto")
        if gross_index != -1 and net_index != -1 and gross_index < net_index:
            return [
                ("weight_gross_kg", nums[0]),
                ("weight_net_kg", nums[1]),
            ]
        return [
            ("weight_net_kg", nums[0]),
            ("weight_gross_kg", nums[1]),
        ]
    if len(nums) == 1 and "kg" in normalized_text:
        if "brutto" in normalized_text:
            return [("weight_gross_kg", nums[0])]
        return [("weight_net_kg", nums[0])]
    return []
