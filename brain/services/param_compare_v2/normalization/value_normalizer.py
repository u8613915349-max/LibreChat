from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..matching.family_mapper import canonical_param_family
from ..types.evidence import NormalizedClaim, RawClaim
from .canonical_params import CANONICAL_PARAM_FAMILIES
from .field_filter import should_ignore_non_parameter_field
from .label_normalizer import normalize_text


_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")
_UNIT_NUMBER_RE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(kw|w|hz|v|kg|g|mm|cm|m|l|liter|ml|db|dba|rpm|ah|bar|m/s2)\b", flags=re.IGNORECASE)
_ROMAN_LEVEL_RE = re.compile(r"\b(i|ii|iii|iv|v)\s*[-/]\s*(i|ii|iii|iv|v)\b", flags=re.IGNORECASE)
_IP_RE = re.compile(r"\bip\s*[- ]?\s*([a-z0-9]{1,4})\b", flags=re.IGNORECASE)
_DBA_RE = re.compile(r"db\s*\(?\s*a\s*\)?", flags=re.IGNORECASE)
_PROTECTION_CLASS_RE = re.compile(r"\b(i|ii|iii|iv|v)\.?\b", flags=re.IGNORECASE)
_PACKAGING_DIMENSION_RE = re.compile(
    r"(-?\d+(?:[.,]\d+)?)\s*[xX×]\s*(-?\d+(?:[.,]\d+)?)\s*[xX×]\s*(-?\d+(?:[.,]\d+)?)",
    flags=re.IGNORECASE,
)


_ROMAN_TO_INT = {
    "i": 1,
    "ii": 2,
    "iii": 3,
    "iv": 4,
    "v": 5,
}


@dataclass
class ValueNormalizationResult:
    normalized_value: Optional[str]
    numeric_value: Optional[float]
    unit: Optional[str]
    structured_value: Optional[dict[str, Any]] = None


def _to_float(token: str) -> float:
    return float(str(token).replace(",", "."))


def _format_number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _stable_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _first_number(text: str) -> float | None:
    match = _NUMBER_RE.search(text or "")
    if not match:
        return None
    return _to_float(match.group(0))


def _measurement_candidates(text: str) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for match in _UNIT_NUMBER_RE.finditer(text or ""):
        out.append((_to_float(match.group(1)), match.group(2).lower()))
    return out


def _to_watts(value: float, unit: str) -> float:
    if unit == "kw":
        return value * 1000.0
    return value


def _to_kg(value: float, unit: str) -> float:
    if unit == "g":
        return value / 1000.0
    return value


def _to_mm(value: float, unit: str) -> float:
    if unit == "cm":
        return value * 10.0
    if unit == "m":
        return value * 1000.0
    return value


def _to_liters(value: float, unit: str) -> float:
    if unit == "ml":
        return value / 1000.0
    return value


def _normalize_power_w(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    candidates = [(num, unit) for num, unit in _measurement_candidates(text) if unit in {"w", "kw"}]
    if candidates:
        value, unit = candidates[0]
        watts = _to_watts(value, unit)
        return ValueNormalizationResult(_format_number(watts), watts, "w", {"value_w": watts})
    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    return ValueNormalizationResult(_format_number(number), number, "w", {"value_w": number})


def _normalize_voltage_freq(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    voltage_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*v\b", text, flags=re.IGNORECASE)
    freq_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*hz\b", text, flags=re.IGNORECASE)
    voltage = _to_float(voltage_match.group(1)) if voltage_match else None
    freq = _to_float(freq_match.group(1)) if freq_match else None
    if voltage is None or freq is None:
        return ValueNormalizationResult(None, None, None, None)

    structured = {"voltage_v": voltage, "frequency_hz": freq}
    return ValueNormalizationResult(_stable_json(structured), None, "v_hz", structured)


def _normalize_voltage_only(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    voltage_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*v\b", text, flags=re.IGNORECASE)
    if voltage_match:
        voltage = _to_float(voltage_match.group(1))
    else:
        label_has_voltage_unit = bool(re.search(r"(?:\(\s*v\s*\)|\bvolt(?:age)?\b|\bv\b)", raw_label or "", flags=re.IGNORECASE))
        fallback = _first_number(raw_value)
        if not label_has_voltage_unit or fallback is None:
            return ValueNormalizationResult(None, None, None, None)
        voltage = fallback
    structured = {"voltage_v": voltage}
    return ValueNormalizationResult(_format_number(voltage), voltage, "v", structured)


def _normalize_battery_count(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    match = re.search(r"\b(\d+)\s*(?:db|x)\b", text, flags=re.IGNORECASE)
    if match:
        count = float(match.group(1))
        return ValueNormalizationResult(_format_number(count), count, "db", {"count": count})

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)

    return ValueNormalizationResult(_format_number(number), number, "db", {"count": number})


def _normalize_frequency_only(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    freq_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*hz\b", text, flags=re.IGNORECASE)
    if freq_match:
        frequency = _to_float(freq_match.group(1))
    else:
        label_has_frequency_unit = bool(re.search(r"(?:\(\s*hz\s*\)|\bhz\b|\bfrequency\b)", raw_label or "", flags=re.IGNORECASE))
        fallback = _first_number(raw_value)
        if not label_has_frequency_unit or fallback is None:
            return ValueNormalizationResult(None, None, None, None)
        frequency = fallback
    structured = {"frequency_hz": frequency}
    return ValueNormalizationResult(_format_number(frequency), frequency, "hz", structured)


def _normalize_rpm(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    range_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*[-/]\s*(-?\d+(?:[.,]\d+)?)\s*(rpm|ford/?perc|/perc)?", text, flags=re.IGNORECASE)
    if range_match:
        min_rpm = _to_float(range_match.group(1))
        max_rpm = _to_float(range_match.group(2))
        structured = {"min_rpm": min_rpm, "max_rpm": max_rpm}
        return ValueNormalizationResult(_stable_json(structured), max_rpm, "rpm", structured)

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    structured = {"rpm": number}
    return ValueNormalizationResult(_stable_json(structured), number, "rpm", structured)


def _normalize_torque_nm(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*nm\b", text, flags=re.IGNORECASE)
    if match:
        torque = _to_float(match.group(1))
        return ValueNormalizationResult(_format_number(torque), torque, "nm", {"value_nm": torque})

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)

    return ValueNormalizationResult(_format_number(number), number, "nm", {"value_nm": number})


def _normalize_torque_stage_count(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}"
    plus_match = re.search(r"(\d+)\s*\+\s*(\d+)", text, flags=re.IGNORECASE)
    if plus_match:
        torque_stages = int(plus_match.group(1))
        extra_stages = int(plus_match.group(2))
        total = float(torque_stages + extra_stages)
        structured = {
            "torque_stages": torque_stages,
            "extra_stages": extra_stages,
            "total_stages": total,
        }
        return ValueNormalizationResult(_format_number(total), total, "stage", structured)

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)

    structured = {"torque_stages": int(number), "total_stages": float(number)}
    return ValueNormalizationResult(_format_number(number), number, "stage", structured)


def _normalize_pendulum_orbital(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    raw = f"{raw_label} {raw_value}"
    text = normalize_text(raw)
    if any(token in text for token in ("nincs", "none", "no orbital", "no pendulum")):
        structured = {"mode": "none", "levels": 0}
        return ValueNormalizationResult(_stable_json(structured), 0.0, "level", structured)

    plus_match = re.search(r"(\d+)\s*\+\s*(\d+)", raw, flags=re.IGNORECASE)
    if plus_match:
        levels = int(plus_match.group(2))
        structured = {"mode": "range", "levels": levels}
        return ValueNormalizationResult(_stable_json(structured), float(levels), "level", structured)

    roman_match = _ROMAN_LEVEL_RE.search(raw)
    if roman_match:
        end = _ROMAN_TO_INT.get(roman_match.group(2).lower())
        if end is not None:
            structured = {"mode": "range", "levels": end}
            return ValueNormalizationResult(_stable_json(structured), float(end), "level", structured)

    digit_range = re.search(r"(\d+)\s*[-/]\s*(\d+)", text)
    if digit_range:
        end = int(digit_range.group(2))
        structured = {"mode": "range", "levels": end}
        return ValueNormalizationResult(_stable_json(structured), float(end), "level", structured)

    single = re.search(r"\b(\d+)\b", text)
    if single:
        levels = int(single.group(1))
        structured = {"mode": "fixed", "levels": levels}
        return ValueNormalizationResult(_stable_json(structured), float(levels), "level", structured)

    return ValueNormalizationResult(None, None, None, None)


def _normalize_baseplate_angle(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}"
    bidirectional = bool(re.search(r"(^|\D)2\s*[xX]\s*\d", text))
    range_match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*[-–]\s*(-?\d+(?:[.,]\d+)?)\s*(?:°|º|fok)?", text)
    if range_match:
        min_deg = _to_float(range_match.group(1))
        max_deg = _to_float(range_match.group(2))
        structured = {
            "min_deg": min_deg,
            "max_deg": max_deg,
            "bidirectional": bidirectional,
        }
        return ValueNormalizationResult(_stable_json(structured), max_deg, "deg", structured)

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)

    structured = {
        "min_deg": 0.0,
        "max_deg": number,
        "bidirectional": bidirectional,
    }
    return ValueNormalizationResult(_stable_json(structured), number, "deg", structured)


def _normalize_depth_mm(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    candidates = [(num, unit) for num, unit in _measurement_candidates(text) if unit in {"mm", "cm", "m"}]
    if candidates:
        value, unit = candidates[0]
        mm = _to_mm(value, unit)
        structured = {"value_mm": mm}
        return ValueNormalizationResult(_format_number(mm), mm, "mm", structured)

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    structured = {"value_mm": number}
    return ValueNormalizationResult(_format_number(number), number, "mm", structured)


def _normalize_packaging_mm(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}"
    dimension_match = _PACKAGING_DIMENSION_RE.search(text)
    if dimension_match:
        values = [_to_float(dimension_match.group(1)), _to_float(dimension_match.group(2)), _to_float(dimension_match.group(3))]
        structured = {
            "dimensions_mm": values,
        }
        normalized = "x".join(_format_number(value) for value in values)
        return ValueNormalizationResult(normalized, max(values), "mm3", structured)

    candidates = [(num, unit) for num, unit in _measurement_candidates(text.lower()) if unit in {"mm", "cm", "m"}]
    if candidates:
        mm_values = [_to_mm(num, unit) for num, unit in candidates[:3]]
        structured = {"dimensions_mm": mm_values}
        normalized = "x".join(_format_number(value) for value in mm_values)
        return ValueNormalizationResult(normalized, max(mm_values), "mm3", structured)

    return _normalize_textual_default(raw_value, raw_label)


def _normalize_noise(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    weighting = "A" if _DBA_RE.search(text) else "none"
    unit = "dba" if weighting == "A" else "db"
    structured = {"value_db": number, "weighting": weighting}
    return ValueNormalizationResult(_stable_json(structured), number, unit, structured)


def _normalize_vibration(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    structured = {"value_m_s2": number}
    return ValueNormalizationResult(_format_number(number), number, "m/s2", structured)


def _normalize_weight_kg(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    candidates = [(num, unit) for num, unit in _measurement_candidates(text) if unit in {"kg", "g"}]
    if candidates:
        value, unit = candidates[0]
        kg = _to_kg(value, unit)
        structured = {"value_kg": kg}
        return ValueNormalizationResult(_format_number(kg), kg, "kg", structured)

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    structured = {"value_kg": number}
    return ValueNormalizationResult(_format_number(number), number, "kg", structured)


def _normalize_motor_type(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = normalize_text(f"{raw_label} {raw_value}")
    if "szenkefes" in text:
        return ValueNormalizationResult("szenkefes", None, None, {"motor_type": "szenkefes"})
    if "kefenelkuli" in text or "brushless" in text:
        return ValueNormalizationResult("kefenelkuli", None, None, {"motor_type": "kefenelkuli"})
    if not text:
        return ValueNormalizationResult(None, None, None, None)
    return ValueNormalizationResult(text, None, None, {"motor_type": text})


def _normalize_collection_capacity_l(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".lower()
    candidates = [(num, unit) for num, unit in _measurement_candidates(text) if unit in {"l", "liter", "ml"}]
    if candidates:
        value, unit = candidates[0]
        liters = _to_liters(value, unit)
        structured = {"value_l": liters}
        return ValueNormalizationResult(_format_number(liters), liters, "l", structured)

    number = _first_number(text)
    if number is None:
        return ValueNormalizationResult(None, None, None, None)
    structured = {"value_l": number}
    return ValueNormalizationResult(_format_number(number), number, "l", structured)


def _normalize_ip_rating(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = f"{raw_label} {raw_value}".upper()
    match = _IP_RE.search(text)
    if not match:
        return ValueNormalizationResult(None, None, None, None)
    rating = f"IP{match.group(1).upper()}"
    structured = {"rating": rating}
    return ValueNormalizationResult(rating, None, None, structured)


def _normalize_protection_class(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = normalize_text(f"{raw_label} {raw_value}")
    match = _PROTECTION_CLASS_RE.search(text)
    if not match:
        return ValueNormalizationResult(None, None, None, None)
    class_value = match.group(1).upper()
    normalized = f"CLASS_{class_value}"
    structured = {"protection_class": class_value}
    return ValueNormalizationResult(normalized, None, None, structured)


def _normalize_shredding_mode(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = normalize_text(f"{raw_label} {raw_value}")
    if "forgokes" in text:
        structured = {"mode": "forgokeses"}
        return ValueNormalizationResult("forgokeses", None, None, structured)
    if "csillagkerek" in text:
        structured = {"mode": "csillagkerekes"}
        return ValueNormalizationResult("csillagkerekes", None, None, structured)
    if not text:
        return ValueNormalizationResult(None, None, None, None)
    structured = {"mode": text}
    return ValueNormalizationResult(text, None, None, structured)


def _normalize_blade_clamp(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    text = normalize_text(f"{raw_label} {raw_value}")
    features: list[str] = []
    if "gyorskiold" in text:
        features.append("gyorskioldos")
    if "onzaro" in text:
        features.append("onzaro")
    if "tokmany" in text:
        features.append("tokmany")
    if not features and not text:
        return ValueNormalizationResult(None, None, None, None)
    if not features:
        features = [text]
    normalized = "+".join(sorted(features))
    structured = {"features": sorted(features)}
    return ValueNormalizationResult(normalized, None, None, structured)


def _normalize_textual_default(raw_value: str, raw_label: str) -> ValueNormalizationResult:
    normalized = normalize_text(raw_value or raw_label)
    if not normalized:
        return ValueNormalizationResult(None, None, None, None)
    return ValueNormalizationResult(normalized, None, None, {"text": normalized})


def _family_dispatch() -> dict[str, Callable[[str, str], ValueNormalizationResult]]:
    return {
        "power_w": _normalize_power_w,
        "voltage_freq": _normalize_voltage_freq,
        "battery_count": _normalize_battery_count,
        "rpm_per_min": _normalize_rpm,
        "torque_nm": _normalize_torque_nm,
        "torque_stage_count": _normalize_torque_stage_count,
        "max_chuck_capacity_mm": _normalize_depth_mm,
        "pendulum_orbital_setting": _normalize_pendulum_orbital,
        "baseplate_angle": _normalize_baseplate_angle,
        "cut_depth_wood_mm": _normalize_depth_mm,
        "cut_depth_metal_mm": _normalize_depth_mm,
        "max_branch_diameter_mm": _normalize_depth_mm,
        "packaging_mm": _normalize_packaging_mm,
        "noise_lpa_dba": _normalize_noise,
        "noise_lwa_dba": _normalize_noise,
        "noise_k_dba": _normalize_noise,
        "operating_voltage_v": _normalize_voltage_only,
        "charger_input_voltage_v": _normalize_voltage_only,
        "charger_frequency_hz": _normalize_frequency_only,
        "vibration_m_s2": _normalize_vibration,
        "weight_net_kg": _normalize_weight_kg,
        "weight_gross_kg": _normalize_weight_kg,
        "collection_capacity_l": _normalize_collection_capacity_l,
        "motor_type": _normalize_motor_type,
        "ip_rating": _normalize_ip_rating,
        "protection_class": _normalize_protection_class,
        "shredding_mode": _normalize_shredding_mode,
        "blade_clamp_system": _normalize_blade_clamp,
    }


def normalize_value(
    family: str | None,
    raw_value: str,
    raw_label: str | None = None,
    context: dict[str, Any] | None = None,
) -> ValueNormalizationResult:
    _ = context
    label = str(raw_label or "")
    value = str(raw_value or "")
    if not family:
        return _normalize_textual_default(value, label)
    parser = _family_dispatch().get(family)
    if parser is None:
        return _normalize_textual_default(value, label)
    return parser(value, label)


def normalize_claim(claim: RawClaim) -> NormalizedClaim:
    if should_ignore_non_parameter_field(claim.raw_label, claim.raw_value):
        return NormalizedClaim(
            source=claim.source,
            product_id=claim.product_id,
            raw_label=claim.raw_label,
            raw_value=claim.raw_value,
            canonical_family=None,
            normalized_value=None,
            numeric_value=None,
            unit=None,
            confidence=0.1,
            structured_value=None,
            ignored=True,
            reason="ignored_non_parameter",
            context=claim.context,
            extra=dict(claim.extra),
        )

    preset_family = claim.extra.get("canonical_family")
    if isinstance(preset_family, str) and preset_family in CANONICAL_PARAM_FAMILIES:
        family = preset_family
    elif claim.raw_label in CANONICAL_PARAM_FAMILIES:
        family = claim.raw_label
    else:
        family = canonical_param_family(claim.raw_label, claim.raw_value)
    result = normalize_value(family, claim.raw_value, raw_label=claim.raw_label, context=claim.extra)
    review_needed = family is None or result.normalized_value is None

    confidence = 0.55
    if family:
        confidence += 0.2
    if result.numeric_value is not None:
        confidence += 0.1
    if result.unit:
        confidence += 0.05
    if result.structured_value:
        confidence += 0.05
    if review_needed:
        confidence -= 0.15

    return NormalizedClaim(
        source=claim.source,
        product_id=claim.product_id,
        raw_label=claim.raw_label,
        raw_value=claim.raw_value,
        canonical_family=family,
        normalized_value=result.normalized_value,
        numeric_value=result.numeric_value,
        unit=result.unit,
        confidence=max(0.05, min(confidence, 0.99)),
        structured_value=result.structured_value,
        review_needed=review_needed,
        reason=None if family else "missing_canonical_family",
        context=claim.context,
        extra=dict(claim.extra),
    )
