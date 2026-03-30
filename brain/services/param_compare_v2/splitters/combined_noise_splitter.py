from __future__ import annotations

import re


def parse_combined_noise(label: str, value: str) -> list[tuple[str, str]]:
    text = f"{label} {value}".lower()
    nums = re.findall(r"-?\d+(?:[.,]\d+)?", text)
    if len(nums) >= 3 and any(token in text for token in ("lpa", "lwa", "zaj", "db")):
        return [
            ("noise_lpa_dba", nums[0]),
            ("noise_lwa_dba", nums[1]),
            ("noise_k_dba", nums[2]),
        ]
    return []
