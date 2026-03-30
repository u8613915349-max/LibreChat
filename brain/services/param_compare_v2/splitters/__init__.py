from __future__ import annotations

from .combined_cut_depth_splitter import parse_combined_cut_depth
from .combined_noise_splitter import parse_combined_noise
from .combined_weight_splitter import parse_combined_weight


def split_combined_claims(claim):
    pairs = []
    pairs.extend(parse_combined_noise(claim.raw_label, claim.raw_value))
    pairs.extend(parse_combined_weight(claim.raw_label, claim.raw_value))
    pairs.extend(parse_combined_cut_depth(claim.raw_label, claim.raw_value))

    if not pairs:
        return [claim]

    from ..types.evidence import RawClaim

    split_claims = []
    for canonical_family, value in pairs:
        split_claims.append(
            RawClaim(
                source=claim.source,
                product_id=claim.product_id,
                raw_label=canonical_family,
                raw_value=value,
                page=claim.page,
                sheet=claim.sheet,
                row_index=claim.row_index,
                context=claim.context,
                extra={**claim.extra, "split_from": claim.raw_label},
            )
        )
    return split_claims
