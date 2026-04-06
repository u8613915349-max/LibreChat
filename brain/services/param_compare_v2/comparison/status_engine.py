from __future__ import annotations

import json
import re
from typing import Callable, List

from ..matching.semantic_matcher import display_name_for_bucket
from ..normalization.label_normalizer import normalize_text
from ..types.comparison import ComparisonRow
from ..types.evidence import EvidenceBucket, NormalizedClaim, SourceCoverage
from .confidence_engine import bucket_confidence
from .conflict_detector import has_conflict


_PRIMARY_SOURCES = ("excel", "web", "pdf")
_STRUCTURED_COMPARE_FAMILIES = {
    "voltage_freq",
    "baseplate_angle",
    "pendulum_orbital_setting",
    "packaging_mm",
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
    "max_branch_diameter_mm",
    "cut_depth_wood_mm",
    "cut_depth_metal_mm",
    "noise_lpa_dba",
    "noise_lwa_dba",
    "noise_k_dba",
    "weight_net_kg",
    "weight_gross_kg",
    "vibration_m_s2",
    "collection_capacity_l",
}
_TEXTUAL_FAMILIES = {
    "motor_type",
    "ip_rating",
    "protection_class",
    "shredding_mode",
    "blade_clamp_system",
}
_NUMERIC_TOLERANCE = {
    "power_w": 1.0,
    "operating_voltage_v": 0.5,
    "battery_count": 0.01,
    "charger_input_voltage_v": 0.5,
    "charger_frequency_hz": 0.2,
    "rpm_per_min": 5.0,
    "torque_nm": 0.5,
    "torque_stage_count": 0.1,
    "max_chuck_capacity_mm": 0.2,
    "max_branch_diameter_mm": 0.2,
    "cut_depth_wood_mm": 0.1,
    "cut_depth_metal_mm": 0.1,
    "noise_lpa_dba": 0.2,
    "noise_lwa_dba": 0.2,
    "noise_k_dba": 0.2,
    "weight_net_kg": 0.02,
    "weight_gross_kg": 0.02,
    "vibration_m_s2": 0.05,
    "collection_capacity_l": 0.05,
}


def _join_notes(*notes: str | None) -> str | None:
    parts = [note for note in notes if note]
    if not parts:
        return None
    return " | ".join(parts)


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _all_close(values: list[float], tolerance: float) -> bool:
    if not values:
        return False
    baseline = values[0]
    return all(abs(value - baseline) <= tolerance for value in values[1:])


def _best_source_claim(claims: List[NormalizedClaim], source: str) -> NormalizedClaim | None:
    source_claims = [claim for claim in claims if claim.source == source]
    if not source_claims:
        return None
    return max(source_claims, key=lambda claim: claim.confidence)


def _claim_for_source(bucket: EvidenceBucket, source: str) -> NormalizedClaim | None:
    if bucket.selected_claim_by_source:
        return bucket.selected_claim_by_source.get(source)
    if bucket.claims_by_source.get(source):
        return _best_source_claim(bucket.claims_by_source[source], source)
    return _best_source_claim(bucket.claims, source)


def _coverage_for_source(bucket: EvidenceBucket, source: str, claim: NormalizedClaim | None) -> SourceCoverage:
    existing = bucket.coverage_by_source.get(source)
    if existing is not None:
        return existing

    if claim is None:
        return SourceCoverage(
            source=source,
            has_evidence=False,
            quality="none",
            score=0.0,
            review_needed=False,
            note="nincs_family_claim",
        )

    strong = claim.confidence >= 0.75 and not claim.review_needed
    return SourceCoverage(
        source=source,
        has_evidence=True,
        quality="strong" if strong else "weak",
        score=claim.confidence,
        review_needed=claim.review_needed or not strong,
        note="fallback_coverage",
    )


def _missing_status(missing_sources: List[str]) -> str:
    key = tuple(sorted(missing_sources))
    mapping = {
        ("excel",): "HIANYZIK_AZ_EXCELBOL",
        ("pdf",): "HIANYZIK_A_PDF_BOL",
        ("web",): "HIANYZIK_A_WEBROL",
        ("excel", "pdf"): "HIANYZIK_AZ_EXCELBOL_ES_PDF_BOL",
        ("excel", "web"): "HIANYZIK_AZ_EXCELBOL_ES_WEBROL",
        ("pdf", "web"): "HIANYZIK_A_WEBROL_ES_PDF_BOL",
    }
    return mapping.get(key, "HIANYZIK_MAS_FORRASBOL")


def _coverage_note(sources: List[str], coverage_by_source: dict[str, SourceCoverage]) -> str:
    display = {"excel": "Excel", "web": "Web", "pdf": "PDF"}
    parts: list[str] = []
    for source in sources:
        coverage = coverage_by_source.get(source)
        if coverage is None:
            parts.append(f"{display.get(source, source)}: none")
            continue
        detail = f"{display.get(source, source)}: {coverage.quality} (score={coverage.score:.2f})"
        if coverage.note:
            detail += f", {coverage.note}"
        parts.append(detail)
    return "Bizonytalan family coverage: " + ", ".join(parts)


def _single_source_review_note(present_claims: List[NormalizedClaim], missing_sources: List[str]) -> str | None:
    if len(present_claims) != 1:
        return None
    source_display = {"excel": "Excel", "web": "Web", "pdf": "PDF"}
    present_source = source_display.get(present_claims[0].source, present_claims[0].source)
    missing_label = ", ".join(source_display.get(source, source) for source in missing_sources)
    return f"Csak a(z) {present_source} forrásban lett felismerve; a hiány nem dönthető el biztonsággal. Ellenőrizendő: {missing_label}"


def _review_action(
    status: str,
    present_claims: List[NormalizedClaim],
    uncertain_coverage_sources: List[str],
) -> str:
    if status != "REVIEW":
        return "none"
    if uncertain_coverage_sources:
        return "auto"
    if len(present_claims) <= 1:
        return "auto"
    if any(claim.review_needed for claim in present_claims):
        return "auto"
    return "ask_user"


def _structured_dict(claim: NormalizedClaim) -> dict | None:
    if claim.structured_value:
        return claim.structured_value
    text = str(claim.normalized_value or "").strip()
    if not text.startswith("{"):
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(parsed, dict):
        return parsed
    return None


def _extract_numeric(claim: NormalizedClaim) -> float | None:
    if claim.numeric_value is not None:
        return claim.numeric_value
    data = _structured_dict(claim)
    if not data:
        return None
    for key in ("value_w", "max_rpm", "rpm", "value_mm", "value_db", "value_m_s2", "value_kg", "value_l"):
        value = _safe_float(data.get(key))
        if value is not None:
            return value
    for value in data.values():
        parsed = _safe_float(value)
        if parsed is not None:
            return parsed
    return None


def _compare_voltage_freq(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    if len(claims) <= 1:
        return "REVIEW", "family_rule=voltage_freq; kevés bizonyíték"

    voltages: list[float] = []
    frequencies: list[float] = []
    for claim in claims:
        data = _structured_dict(claim)
        if not data:
            return "REVIEW", "family_rule=voltage_freq; hianyzo structured_value"
        voltage = _safe_float(data.get("voltage_v"))
        frequency = _safe_float(data.get("frequency_hz"))
        if voltage is None or frequency is None:
            return "REVIEW", "family_rule=voltage_freq; hianyos feszultseg/frekvencia"
        voltages.append(voltage)
        frequencies.append(frequency)

    if _all_close(voltages, 0.5) and _all_close(frequencies, 0.2):
        return "EGYEZIK", "family_rule=voltage_freq_structured"
    return "ELTERES", "family_rule=voltage_freq_structured; feszultseg/frekvencia elteres"


def _compare_baseplate_angle(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    if len(claims) <= 1:
        return "REVIEW", "family_rule=baseplate_angle; kevés bizonyíték"

    mins: list[float] = []
    maxs: list[float] = []
    bidirectional: list[bool] = []
    for claim in claims:
        data = _structured_dict(claim)
        if not data:
            return "REVIEW", "family_rule=baseplate_angle; hianyzo structured_value"
        min_deg = _safe_float(data.get("min_deg"))
        max_deg = _safe_float(data.get("max_deg"))
        direction = data.get("bidirectional")
        if min_deg is None or max_deg is None or not isinstance(direction, bool):
            return "REVIEW", "family_rule=baseplate_angle; hianyos szog-struktura"
        mins.append(min_deg)
        maxs.append(max_deg)
        bidirectional.append(direction)

    if _all_close(mins, 0.5) and _all_close(maxs, 0.5) and len(set(bidirectional)) == 1:
        return "EGYEZIK", "family_rule=baseplate_angle_structured"
    if _all_close(mins, 0.5) and _all_close(maxs, 0.5) and len(set(bidirectional)) > 1:
        return "ELTERES", "family_rule=baseplate_angle_structured; ketiranyu kulonbseg"
    return "ELTERES", "family_rule=baseplate_angle_structured; szogtartomany elteres"


def _compare_pendulum_orbital(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    if len(claims) <= 1:
        return "REVIEW", "family_rule=pendulum_orbital; kevés bizonyíték"

    values: list[tuple[str, int]] = []
    for claim in claims:
        data = _structured_dict(claim)
        if not data:
            return "REVIEW", "family_rule=pendulum_orbital; hianyzo structured_value"
        mode = str(data.get("mode") or "").strip().lower()
        levels_raw = data.get("levels")
        levels = int(levels_raw) if isinstance(levels_raw, (int, float)) else None
        if not mode or levels is None:
            return "REVIEW", "family_rule=pendulum_orbital; hianyos mode/levels"
        values.append((mode, levels))

    if len(set(values)) == 1:
        return "EGYEZIK", "family_rule=pendulum_orbital_structured"
    return "ELTERES", "family_rule=pendulum_orbital_structured; fokozat/mod elteres"


def _compare_packaging_mm(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    if len(claims) <= 1:
        return "REVIEW", "family_rule=packaging_mm; kevés bizonyíték"

    dimensions: list[tuple[float, float, float]] = []
    fallback_text: list[str] = []
    for claim in claims:
        data = _structured_dict(claim)
        dim = data.get("dimensions_mm") if data else None
        if isinstance(dim, list) and len(dim) >= 3:
            parsed = (_safe_float(dim[0]), _safe_float(dim[1]), _safe_float(dim[2]))
            if all(value is not None for value in parsed):
                dimensions.append((float(parsed[0]), float(parsed[1]), float(parsed[2])))
                continue
        text = normalize_text(claim.normalized_value or claim.raw_value)
        if text:
            fallback_text.append(text)

    if dimensions:
        baseline = dimensions[0]
        if all(all(abs(current[index] - baseline[index]) <= 1.0 for index in range(3)) for current in dimensions[1:]):
            return "EGYEZIK", "family_rule=packaging_mm_structured"
        return "ELTERES", "family_rule=packaging_mm_structured; meret elteres"

    if len(fallback_text) <= 1:
        return "REVIEW", "family_rule=packaging_mm; hianyos strukturalt adat"
    if len(set(fallback_text)) == 1:
        return "EGYEZIK", "family_rule=packaging_mm_text"
    return "ELTERES", "family_rule=packaging_mm_text; meret elteres"


def _compare_numeric_family(family: str, claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    numbers = [value for value in (_extract_numeric(claim) for claim in claims) if value is not None]
    if len(numbers) <= 1:
        return "REVIEW", f"family_rule={family}; kevés numerikus bizonyíték"
    tolerance = _NUMERIC_TOLERANCE.get(family, 0.01)
    if _all_close(numbers, tolerance):
        return "EGYEZIK", f"family_rule={family}; numeric_tolerance={tolerance}"
    return "ELTERES", f"family_rule={family}; numeric_tolerance={tolerance}"


def _canonical_ip(value: str) -> str:
    upper = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    if not upper:
        return ""
    if upper.startswith("IP"):
        return upper
    return f"IP{upper}"


def _canonical_protection_class(value: str) -> str:
    text = normalize_text(value)
    match = re.search(r"\b(i|ii|iii|iv|v)\b", text, flags=re.IGNORECASE)
    if not match:
        return ""
    return f"CLASS_{match.group(1).upper()}"


def _compare_ip_rating(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    values = [_canonical_ip(claim.normalized_value or claim.raw_value) for claim in claims]
    values = [value for value in values if value]
    if len(values) <= 1:
        return "REVIEW", "family_rule=ip_rating; kevés bizonyíték"
    if len(set(values)) == 1:
        return "EGYEZIK", "family_rule=ip_rating_canonical"
    return "ELTERES", "family_rule=ip_rating_canonical; vedettseg elteres"


def _compare_protection_class(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    values = [_canonical_protection_class(claim.normalized_value or claim.raw_value) for claim in claims]
    values = [value for value in values if value]
    if len(values) <= 1:
        return "REVIEW", "family_rule=protection_class; kevés bizonyíték"
    if len(set(values)) == 1:
        return "EGYEZIK", "family_rule=protection_class_canonical"
    return "ELTERES", "family_rule=protection_class_canonical; osztaly elteres"


def _canonical_shredding_mode(value: str) -> str:
    text = normalize_text(value)
    if "forgokes" in text:
        return "forgokeses"
    if "csillagkerek" in text:
        return "csillagkerekes"
    return text


def _compare_shredding_mode(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    values = [_canonical_shredding_mode(claim.normalized_value or claim.raw_value) for claim in claims]
    values = [value for value in values if value]
    if len(values) <= 1:
        return "REVIEW", "family_rule=shredding_mode; kevés bizonyíték"
    if len(set(values)) == 1:
        return "EGYEZIK", "family_rule=shredding_mode_canonical"
    return "ELTERES", "family_rule=shredding_mode_canonical; mod elteres"


def _blade_feature_tokens(claim: NormalizedClaim) -> set[str]:
    tokens: set[str] = set()
    data = _structured_dict(claim) or {}
    features = data.get("features")
    if isinstance(features, list):
        for feature in features:
            if isinstance(feature, str) and feature.strip():
                tokens.add(normalize_text(feature))

    text = normalize_text(claim.normalized_value or claim.raw_value)
    for token in re.split(r"[+\s,;/_-]+", text):
        token = token.strip()
        if token:
            tokens.add(token)

    canonical: set[str] = set()
    for token in tokens:
        if "gyorskiold" in token or token in {"onzaro", "quicklock", "quickrelease"}:
            canonical.add("quick_lock")
            continue
        canonical.add(token)
    return canonical


def _compare_blade_clamp_system(claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    token_sets = [tokens for tokens in (_blade_feature_tokens(claim) for claim in claims) if tokens]
    if len(token_sets) <= 1:
        return "REVIEW", "family_rule=blade_clamp_system; kevés bizonyíték"

    exact_keys = {tuple(sorted(tokens)) for tokens in token_sets}
    if len(exact_keys) == 1:
        return "EGYEZIK", "family_rule=blade_clamp_semantic_exact"

    if all("quick_lock" in tokens for tokens in token_sets):
        return "EGYEZIK", "family_rule=blade_clamp_semantic_quick_lock"

    return "ELTERES", "family_rule=blade_clamp_semantic; rogzitesi mod elteres"


def _compare_text_family(family: str, claims: List[NormalizedClaim]) -> tuple[str, str | None]:
    text_values = [normalize_text(claim.normalized_value or claim.raw_value) for claim in claims]
    text_values = [value for value in text_values if value]
    if len(text_values) <= 1:
        return "REVIEW", f"family_rule={family}; kevés szöveges bizonyíték"
    if len(set(text_values)) == 1:
        return "EGYEZIK", f"family_rule={family}; normalized_text"
    if has_conflict(text_values):
        return "ELTERES", f"family_rule={family}; textual_conflict"
    return "REVIEW", f"family_rule={family}; bizonytalan szoveges coverage"


def compare_family_values(
    family: str | None,
    claims_by_source: dict[str, NormalizedClaim | None],
    coverage_by_source: dict[str, SourceCoverage],
) -> tuple[str, str | None]:
    _ = coverage_by_source
    present_claims = [claim for claim in claims_by_source.values() if claim is not None]
    if not present_claims:
        return "REVIEW", "nincs kiválasztott family evidence"
    if any(claim.review_needed for claim in present_claims):
        return "REVIEW", "selected evidence review-needed"

    dispatch: dict[str, Callable[[List[NormalizedClaim]], tuple[str, str | None]]] = {
        "voltage_freq": _compare_voltage_freq,
        "baseplate_angle": _compare_baseplate_angle,
        "pendulum_orbital_setting": _compare_pendulum_orbital,
        "packaging_mm": _compare_packaging_mm,
        "ip_rating": _compare_ip_rating,
        "protection_class": _compare_protection_class,
        "shredding_mode": _compare_shredding_mode,
        "blade_clamp_system": _compare_blade_clamp_system,
    }

    if family in dispatch:
        return dispatch[family](present_claims)
    if family in _NUMERIC_FAMILIES:
        return _compare_numeric_family(str(family), present_claims)
    if family in _TEXTUAL_FAMILIES:
        return _compare_text_family(str(family), present_claims)
    return _compare_text_family(str(family or "unknown"), present_claims)


def compare_normalized_values(family: str | None, claims: List[NormalizedClaim]) -> tuple[str, float, str | None]:
    claims_by_source = {f"source_{index}": claim for index, claim in enumerate(claims)}
    coverage_by_source = {
        source: SourceCoverage(
            source=source,
            has_evidence=True,
            quality="strong" if not claim.review_needed else "weak",
            score=claim.confidence,
            review_needed=claim.review_needed,
        )
        for source, claim in claims_by_source.items()
    }
    status, note = compare_family_values(family, claims_by_source, coverage_by_source)
    confidence = 0.4 if status == "REVIEW" else 0.9
    return status, confidence, note


def compare_bucket(bucket: EvidenceBucket) -> ComparisonRow:
    selected_by_source = {
        source: _claim_for_source(bucket, source)
        for source in _PRIMARY_SOURCES
    }
    coverage_by_source = {
        source: _coverage_for_source(bucket, source, selected_by_source[source])
        for source in _PRIMARY_SOURCES
    }

    excel_claim = selected_by_source["excel"]
    web_claim = selected_by_source["web"]
    pdf_claim = selected_by_source["pdf"]
    present_claims = [claim for claim in (excel_claim, web_claim, pdf_claim) if claim is not None]
    missing_sources = [source for source in _PRIMARY_SOURCES if selected_by_source[source] is None]
    status, note = compare_family_values(bucket.canonical_family, selected_by_source, coverage_by_source)

    uncertain_coverage_sources = [
        source
        for source, coverage in coverage_by_source.items()
        if coverage.review_needed
    ]
    weak_selected_sources = [
        source
        for source, coverage in coverage_by_source.items()
        if coverage.has_evidence and coverage.quality != "strong"
    ]

    if not present_claims:
        status = "REVIEW"
        note = _join_notes(note, "nincs kiválasztott family evidence")
    elif uncertain_coverage_sources:
        status = "REVIEW"
        note = _join_notes(note, _coverage_note(uncertain_coverage_sources, coverage_by_source))
    elif weak_selected_sources and status == "EGYEZIK":
        status = "REVIEW"
        note = _join_notes(note, _coverage_note(weak_selected_sources, coverage_by_source))
    elif len(present_claims) == 1 and missing_sources:
        present_source = present_claims[0].source
        present_coverage = coverage_by_source.get(present_source)
        if present_coverage and present_coverage.quality == "strong" and not present_coverage.review_needed:
            status = _missing_status(missing_sources)
            note = _join_notes(note, "hiany_status=erős_egyforrasos_evidence")
        else:
            status = "REVIEW"
            note = _join_notes(note, _single_source_review_note(present_claims, missing_sources))
    elif len(missing_sources) == 1 and status == "EGYEZIK":
        missing = missing_sources[0]
        missing_coverage = coverage_by_source.get(missing)
        present_strong = all(
            coverage_by_source[source].quality == "strong"
            for source in _PRIMARY_SOURCES
            if source not in missing_sources and selected_by_source[source] is not None
        )
        if missing_coverage and (missing_coverage.review_needed or missing_coverage.quality == "weak"):
            status = "REVIEW"
            note = _join_notes(note, _coverage_note([missing], coverage_by_source))
        elif present_strong:
            status = _missing_status(missing_sources)
            note = _join_notes(note, "hiany_status=erős_ketforrasos_egyezes")
        else:
            status = "REVIEW"
            uncertain = [source for source in _PRIMARY_SOURCES if coverage_by_source[source].quality != "strong"]
            note = _join_notes(note, _coverage_note(uncertain, coverage_by_source))
    elif len(missing_sources) > 1 and status == "EGYEZIK":
        status = "REVIEW"
        note = _join_notes(note, _single_source_review_note(present_claims, missing_sources))

    confidence = bucket_confidence(present_claims, status)
    review_action = _review_action(status, present_claims, uncertain_coverage_sources)
    return ComparisonRow(
        product_id=bucket.product_id,
        canonical_family=bucket.canonical_family,
        display_name=display_name_for_bucket(bucket),
        excel_label=excel_claim.raw_label if excel_claim else None,
        excel_value=excel_claim.raw_value if excel_claim else None,
        web_label=web_claim.raw_label if web_claim else None,
        web_value=web_claim.raw_value if web_claim else None,
        pdf_label=pdf_claim.raw_label if pdf_claim else None,
        pdf_value=pdf_claim.raw_value if pdf_claim else None,
        status=status,
        confidence=confidence,
        note=note,
        review_action=review_action,
    )
