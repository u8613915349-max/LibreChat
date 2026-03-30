from __future__ import annotations

from typing import List

from ..types.evidence import NormalizedClaim


def review_reason(claims: List[NormalizedClaim]) -> str | None:
    if any(claim.review_needed for claim in claims):
        return "bizonytalan claim"
    if len(claims) <= 1:
        return "kevés bizonyíték"
    return None
