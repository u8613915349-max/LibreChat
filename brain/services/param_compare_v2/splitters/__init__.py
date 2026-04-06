from __future__ import annotations

from .combined_battery_splitter import parse_combined_battery
from .combined_charger_splitter import parse_combined_charger
from .combined_cut_depth_splitter import parse_combined_cut_depth
from .combined_noise_splitter import parse_combined_noise
from .combined_weight_splitter import parse_combined_weight


_SPLIT_DISPLAY_LABELS = {
    "battery_count": "Akkumulátorok száma",
    "operating_voltage_v": "Működési feszültség",
    "charger_input_voltage_v": "Töltő feszültség bemenet",
    "charger_frequency_hz": "Töltő hálózati frekvencia",
    "noise_lpa_dba": "Lpa",
    "noise_lwa_dba": "Lwa",
    "noise_k_dba": "K",
    "weight_net_kg": "Súly nettó",
    "weight_gross_kg": "Súly bruttó",
}


def split_combined_claims(claim):
    pairs = []
    pairs.extend(parse_combined_battery(claim.raw_label, claim.raw_value))
    pairs.extend(parse_combined_charger(claim.raw_label, claim.raw_value))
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
                raw_label=_SPLIT_DISPLAY_LABELS.get(canonical_family, claim.raw_label),
                raw_value=value,
                page=claim.page,
                sheet=claim.sheet,
                row_index=claim.row_index,
                context=claim.context,
                extra={**claim.extra, "split_from": claim.raw_label, "canonical_family": canonical_family},
            )
        )
    return split_claims
