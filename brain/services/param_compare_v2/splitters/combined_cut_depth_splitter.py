from __future__ import annotations

import re


def parse_combined_cut_depth(label: str, value: str) -> list[tuple[str, str]]:
    text = f"{label} {value}".lower()
    wood = re.search(r"(fa|wood)\s*:?\s*(-?\d+(?:[.,]\d+)?)\s*mm", text)
    metal = re.search(r"(f[eé]m|metal)\s*:?\s*(-?\d+(?:[.,]\d+)?)\s*mm", text)
    out: list[tuple[str, str]] = []
    if wood:
        out.append(("cut_depth_wood_mm", wood.group(2)))
    if metal:
        out.append(("cut_depth_metal_mm", metal.group(2)))
    if out:
        return out

    nums = re.findall(r"-?\d+(?:[.,]\d+)?", text)
    if len(nums) == 2 and any(token in text for token in ("fa", "fém", "fem", "wood", "metal")):
        return [
            ("cut_depth_wood_mm", nums[0]),
            ("cut_depth_metal_mm", nums[1]),
        ]
    return []
