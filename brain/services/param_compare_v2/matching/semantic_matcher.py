from __future__ import annotations

from ..types.evidence import EvidenceBucket


def display_name_for_bucket(bucket: EvidenceBucket) -> str:
    selected_claims = list(bucket.selected_claim_by_source.values())
    if selected_claims:
        best_claim = max(selected_claims, key=lambda claim: claim.confidence)
        return best_claim.raw_label or bucket.canonical_family
    if not bucket.claims:
        return bucket.canonical_family
    best_claim = max(bucket.claims, key=lambda claim: claim.confidence)
    return best_claim.raw_label or bucket.canonical_family
