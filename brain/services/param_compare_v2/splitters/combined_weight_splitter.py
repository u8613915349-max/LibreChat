from __future__ import annotations

import re


def parse_combined_weight(label: str, value: str) -> list[tuple[str, str]]:
    text = f"{label} {value}".lower()
    nums = re.findall(r"-?\d+(?:[.,]\d+)?", text)
    if len(nums) >= 2 and any(token in text for token in ("nettó", "netto", "bruttó", "brutto", "kg")):
        return [
            ("weight_net_kg", nums[0]),
            ("weight_gross_kg", nums[1]),
        ]
    if len(nums) == 1 and "kg" in text:
        return [("weight_net_kg", nums[0])]
    return []
