from __future__ import annotations

from typing import List

from ..types.evidence import NormalizedClaim


def bucket_confidence(claims: List[NormalizedClaim], status: str) -> float:
    if not claims:
        return 0.1
    base = sum(claim.confidence for claim in claims) / len(claims)
    if status == "REVIEW":
        return max(0.2, min(base - 0.15, 0.75))
    if status.startswith("HIANYZIK"):
        return max(0.5, min(base, 0.9))
    if status == "EGYEZIK":
        return max(0.75, min(base + 0.1, 0.98))
    if status == "ELTERES":
        return max(0.75, min(base + 0.05, 0.98))
    return max(0.1, min(base, 0.95))
