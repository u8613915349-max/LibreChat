from __future__ import annotations

import re

from ..normalization.label_normalizer import normalize_text


def parse_combined_noise(label: str, value: str) -> list[tuple[str, str]]:
    normalized_label = normalize_text(label)
    text = f"{label} {value}".lower()
    nums = re.findall(r"-?\d+(?:[.,]\d+)?", text)
    if len(nums) >= 3 and (
        ("lpa" in normalized_label and "lwa" in normalized_label)
        or "zaj" in normalized_label
        or "hang" in normalized_label
    ):
        return [
            ("noise_lpa_dba", nums[0]),
            ("noise_lwa_dba", nums[1]),
            ("noise_k_dba", nums[2]),
        ]
    return []
