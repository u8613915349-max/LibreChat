from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, List

from ..normalization.label_normalizer import normalize_text
from ..types.evidence import EvidenceBucket, NormalizedClaim, SourceCoverage


_DEFAULT_SOURCES = ("excel", "web", "pdf")
_STRUCTURED_FAMILIES = {
    "voltage_freq",
    "baseplate_angle",
    "pendulum_orbital_setting",
}
_NUMERIC_FAMILIES = {
    "power_w",
    "operating_voltage_v",
    "battery_count",
    "charger_input_voltage_v",
    "charger_frequency_hz",
    "rpm_per_min",
    "torque_nm",
    "torque_stage_count",
    "max_chuck_capacity_mm",
    "cut_depth_wood_mm",
    "cut_depth_metal_mm",
    "noise_lpa_dba",
    "noise_lwa_dba",
    "noise_k_dba",
    "vibration_m_s2",
    "weight_net_kg",
    "weight_gross_kg",
    "collection_capacity_l",
}
_TEXTUAL_FAMILIES = {
    "motor_type",
    "blade_clamp_system",
    "ip_rating",
    "protection_class",
    "shredding_mode",
}
_GENERIC_LABEL_TOKENS = {
    "adat",
    "ertek",
    "parameter",
    "parameterek",
    "jellemzo",
    "specifikacio",
    "muszaki",
    "tulajdonsag",
}
_FAMILY_LABEL_HINTS = {
    "power_w": ("teljesitmeny", "power", "w"),
    "voltage_freq": ("feszultseg", "voltage", "hz"),
    "operating_voltage_v": ("mukodesi", "feszultseg", "akku", "voltage"),
    "battery_count": ("akku", "akkumulator", "battery", "db"),
    "charger_input_voltage_v": ("tolto", "toltesi", "bemenet", "voltage"),
    "charger_frequency_hz": ("tolto", "toltesi", "frekvencia", "hz"),
    "rpm_per_min": ("fordulatszam", "rpm", "ford"),
    "torque_nm": ("nyomatek", "torque", "nm"),
    "torque_stage_count": ("nyomatek", "fokozat", "szabaly", "torque"),
    "max_chuck_capacity_mm": ("befoghato", "befogato", "tokmany", "chuck", "clamp", "mm"),
    "motor_type": ("motor", "tipus", "type"),
    "pendulum_orbital_setting": ("elotolas", "fogas", "orbital", "pendulum"),
    "baseplate_angle": ("alaplap", "vagasi", "szog", "dontes"),
    "cut_depth_wood_mm": ("fa", "wood", "melyseg"),
    "cut_depth_metal_mm": ("fem", "metal", "melyseg"),
    "noise_lpa_dba": ("lpa", "zaj"),
    "noise_lwa_dba": ("lwa", "zaj"),
    "noise_k_dba": ("k", "zaj"),
    "vibration_m_s2": ("vibracio", "rezges"),
    "weight_net_kg": ("suly", "netto", "kg"),
    "weight_gross_kg": ("suly", "brutto", "kg"),
    "collection_capacity_l": ("gyujto", "tartaly", "kapacitas", "l"),
    "ip_rating": ("ip", "vedettseg"),
    "protection_class": ("vedettsegi", "osztaly", "class"),
    "shredding_mode": ("apritas", "forgokes", "csillagkerek"),
    "blade_clamp_system": ("rogzites", "tokmany", "gyorskiold", "onzaro"),
}
_MIN_PRIMARY_SCORE = 0.58
_STRONG_SCORE = 0.78
_COMPETING_SCORE = 0.72
_EXPLICIT_BATTERY_COUNT_LABELS = {
    "akkumulatorok szama",
    "akkuk szama",
    "battery count",
}


@dataclass
class _ScoredClaim:
    claim: NormalizedClaim
    score: float
    reason: str


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def _structured_key(claim: NormalizedClaim) -> str:
    if not claim.structured_value:
        return ""
    return json.dumps(claim.structured_value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _claim_signature(claim: NormalizedClaim) -> str:
    numeric = "" if claim.numeric_value is None else f"{claim.numeric_value:.6f}"
    return "|".join(
        [
            claim.source,
            claim.canonical_family or "",
            claim.normalized_value or "",
            numeric,
            claim.unit or "",
            _structured_key(claim),
        ]
    )


def _is_explicit_battery_count_claim(claim: NormalizedClaim) -> bool:
    return normalize_text(claim.raw_label or "") in _EXPLICIT_BATTERY_COUNT_LABELS


def _is_inferred_battery_count_claim(claim: NormalizedClaim) -> bool:
    split_from = normalize_text(str(claim.extra.get("split_from") or ""))
    return split_from in {"akkumulator", "akku", "battery"}


def _label_quality(claim: NormalizedClaim, family: str) -> tuple[float, str]:
    label = normalize_text(claim.raw_label or "")
    if not label:
        return -0.14, "ures_label"

    tokens = [token for token in label.split() if token]
    score = 0.0
    reasons: list[str] = []
    if any(token in _GENERIC_LABEL_TOKENS for token in tokens):
        score -= 0.08
        reasons.append("generikus_label")
    if len(tokens) >= 2:
        score += 0.04
        reasons.append("reszletes_label")
    hints = _FAMILY_LABEL_HINTS.get(family, ())
    if hints and any(hint in label for hint in hints):
        score += 0.08
        reasons.append("family_hint")
    elif hints:
        score -= 0.04
        reasons.append("gyenge_family_hint")
    return score, ",".join(reasons) if reasons else "semleges_label"


def _family_quality_score(claim: NormalizedClaim, family: str) -> _ScoredClaim:
    score = claim.confidence * 0.72
    reasons: list[str] = [f"base={claim.confidence:.2f}"]

    has_normalized = claim.normalized_value not in (None, "", "None")
    if has_normalized:
        score += 0.14
        reasons.append("normalized_value")
    else:
        score -= 0.24
        reasons.append("hianyzo_normalized_value")

    if claim.review_needed:
        score -= 0.22
        reasons.append("review_needed")

    if claim.reason:
        score -= 0.08
        reasons.append(f"reason={claim.reason}")

    if family in _STRUCTURED_FAMILIES:
        if claim.structured_value:
            score += 0.24
            reasons.append("structured_bonus")
        else:
            score -= 0.24
            reasons.append("structured_missing")
    elif family in _NUMERIC_FAMILIES:
        if claim.numeric_value is not None:
            score += 0.21
            reasons.append("numeric_bonus")
        else:
            score -= 0.22
            reasons.append("numeric_missing")
        if claim.unit:
            score += 0.04
            reasons.append("unit_bonus")
        else:
            score -= 0.04
            reasons.append("unit_missing")
    elif family in _TEXTUAL_FAMILIES:
        text = normalize_text(claim.normalized_value or "")
        if len(text) >= 4:
            score += 0.11
            reasons.append("text_quality")
        else:
            score -= 0.08
            reasons.append("text_short")
        if claim.structured_value:
            score += 0.05
            reasons.append("text_structured")

    label_score, label_reason = _label_quality(claim, family)
    score += label_score
    reasons.append(f"label={label_reason}")

    return _ScoredClaim(claim=claim, score=_clamp(score), reason=";".join(reasons))


def _claims_conflict(a: NormalizedClaim, b: NormalizedClaim) -> bool:
    if a.numeric_value is not None and b.numeric_value is not None:
        return round(a.numeric_value, 6) != round(b.numeric_value, 6)
    if a.normalized_value and b.normalized_value:
        return a.normalized_value != b.normalized_value
    return False


def _dedupe_scored_claims(scored_claims: list[_ScoredClaim]) -> tuple[list[_ScoredClaim], list[str]]:
    deduped: dict[str, _ScoredClaim] = {}
    notes: list[str] = []
    for scored in scored_claims:
        signature = _claim_signature(scored.claim)
        existing = deduped.get(signature)
        if existing is None:
            deduped[signature] = scored
            continue
        if scored.score > existing.score:
            deduped[signature] = scored
            notes.append(f"dedup_replace:{scored.claim.source}:{scored.claim.raw_label}")
        else:
            notes.append(f"dedup_drop:{scored.claim.source}:{scored.claim.raw_label}")
    ordered = sorted(deduped.values(), key=lambda item: (item.score, item.claim.confidence), reverse=True)
    return ordered, notes


def _source_selection(
    family: str,
    source: str,
    source_claims: list[NormalizedClaim],
    source_note: str | None = None,
) -> tuple[NormalizedClaim | None, SourceCoverage, str, list[str], list[NormalizedClaim]]:
    if not source_claims:
        coverage = SourceCoverage(
            source=source,
            has_evidence=False,
            quality="weak" if source_note else "none",
            score=0.0,
            review_needed=bool(source_note),
            note=source_note or "nincs_family_claim",
        )
        return None, coverage, "no_claims", [], []

    working_claims = list(source_claims)
    prefilter_notes: list[str] = []
    if family == "battery_count" and any(_is_explicit_battery_count_claim(claim) for claim in working_claims):
        filtered_claims = [claim for claim in working_claims if not _is_inferred_battery_count_claim(claim)]
        dropped = len(working_claims) - len(filtered_claims)
        if filtered_claims and dropped:
            working_claims = filtered_claims
            prefilter_notes.append(f"explicit_battery_count_preferred:{dropped}")

    scored = [_family_quality_score(claim, family) for claim in working_claims]
    deduped_scored, dedupe_notes = _dedupe_scored_claims(scored)
    deduped_claims = [entry.claim for entry in deduped_scored]
    best = deduped_scored[0]

    competing = [
        entry
        for entry in deduped_scored[1:]
        if (
            entry.score >= _COMPETING_SCORE
            and not entry.claim.review_needed
            and _claims_conflict(best.claim, entry.claim)
        )
    ]
    best_acceptable = best.score >= _MIN_PRIMARY_SCORE
    selected = best.claim if best_acceptable else None

    quality = "strong" if best.score >= _STRONG_SCORE and not best.claim.review_needed else "weak"
    has_evidence = selected is not None
    review_needed = False
    note_parts: list[str] = []
    if selected is None:
        quality = "weak"
        review_needed = True
        note_parts.append("nincs_eleg_eros_primary")
    if best.claim.review_needed:
        review_needed = True
        note_parts.append("best_claim_review_needed")
    if competing:
        review_needed = True
        note_parts.append("versengo_claim_ellentmondas")
    if family in _STRUCTURED_FAMILIES and best.claim.structured_value is None:
        review_needed = True
        note_parts.append("hianyzik_structured_value")
    if family in _NUMERIC_FAMILIES and best.claim.numeric_value is None:
        review_needed = True
        note_parts.append("hianyzik_numeric_value")

    reason = f"score={best.score:.2f};{best.reason}"
    if note_parts:
        reason += f";flags={','.join(note_parts)}"

    coverage = SourceCoverage(
        source=source,
        has_evidence=has_evidence,
        quality="strong" if has_evidence and quality == "strong" else ("weak" if working_claims else "none"),
        score=best.score,
        review_needed=review_needed,
        note=";".join(note_parts) if note_parts else None,
    )
    return selected, coverage, reason, prefilter_notes + dedupe_notes, deduped_claims


def merge_evidence(
    claims: List[NormalizedClaim],
    source_claim_counts: Dict[str, int] | None = None,
    source_notes: Dict[str, str] | None = None,
) -> List[EvidenceBucket]:
    buckets: Dict[tuple[str, str], EvidenceBucket] = {}
    for claim in claims:
        if not claim.canonical_family:
            continue
        key = (claim.product_id, claim.canonical_family)
        if key not in buckets:
            buckets[key] = EvidenceBucket(
                product_id=claim.product_id,
                canonical_family=claim.canonical_family,
                source_claim_counts=dict(source_claim_counts or {}),
            )
        buckets[key].claims.append(claim)
        buckets[key].claims_by_source.setdefault(claim.source, []).append(claim)

    for bucket in buckets.values():
        sources = sorted(
            set(_DEFAULT_SOURCES)
            | set(bucket.claims_by_source.keys())
            | set(bucket.source_claim_counts.keys()),
        )
        for source in sources:
            source_claims = bucket.claims_by_source.get(source, [])
            selected, coverage, reason, dedupe_notes, deduped_claims = _source_selection(
                bucket.canonical_family,
                source,
                source_claims,
                source_notes.get(source) if source_notes else None,
            )
            bucket.claims_by_source[source] = deduped_claims
            bucket.coverage_by_source[source] = coverage
            bucket.selection_reason_by_source[source] = reason
            bucket.merge_notes.extend(dedupe_notes)
            if selected is not None:
                bucket.selected_claim_by_source[source] = selected

    merged = list(buckets.values())
    merged.sort(key=lambda bucket: (bucket.product_id, bucket.canonical_family))
    return merged
