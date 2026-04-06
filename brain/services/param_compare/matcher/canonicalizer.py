from __future__ import annotations

import re
import unicodedata
from typing import Optional


UNIT_PATTERNS = [
    (r"\b(db(?:\(a\))?)\b", "dB"),
    (r"\b(mm)\b", "mm"),
    (r"\b(kg)\b", "kg"),
    (r"\b(l|liter|litre)\b", "L"),
    (r"\b(v)\b", "V"),
    (r"\b(hz)\b", "Hz"),
    (r"\b(w|kw|kilowatt)\b", "W"),
    (r"\b(ah)\b", "Ah"),
    (r"\b(m3/h)\b", "m3/h"),
]

_CANONICAL_KEY_ALIASES = {
    "weight_pair_kg": "weight_single_kg",
}
_NOISE_KEYS = {"noise_lpa_db", "noise_lwa_db", "noise_k_db"}
_EXACT_MATCH_KEYS = {
    "collection_container_l",
    "weight_net_kg",
    "weight_gross_kg",
    "weight_single_kg",
    "rpm_no_load",
    "noise_lpa_db",
    "noise_lwa_db",
    "noise_k_db",
    "ip_rating",
    "protection_class",
    "shredding_method",
    "operation_mode",
    "max_branch_diameter_mm",
    "electrical_input",
    "voltage_v",
    "frequency_hz",
}


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def normalize_text(value: object) -> str:
    text = "" if value is None else str(value)
    text = strip_accents(text).lower()
    text = text.replace("–", "-").replace("—", "-").replace("~", " ")
    text = text.replace("×", "x")
    text = re.sub(r"[_/]+", " ", text)
    text = re.sub(r"[^a-z0-9.\-+ ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_param_name(raw_name: object) -> str:
    return normalize_text(raw_name)


def _measurement_text(value: object) -> str:
    text = "" if value is None else str(value)
    text = strip_accents(text).lower()
    text = text.replace("–", "-").replace("—", "-").replace("×", "x")
    text = text.replace(",", ".")
    text = re.sub(r"[^a-z0-9./+\- ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _format_number(value: float) -> str:
    rounded = round(value, 6)
    if float(rounded).is_integer():
        return str(int(rounded))
    return f"{rounded:.6f}".rstrip("0").rstrip(".")


def _extract_first_number(text: str) -> Optional[float]:
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _extract_numbers(text: str) -> list[float]:
    matches = re.findall(r"(\d+(?:\.\d+)?)", text)
    out: list[float] = []
    for item in matches:
        try:
            out.append(float(item))
        except ValueError:
            continue
    return out


def _normalize_ip(value: str) -> Optional[str]:
    match = re.search(r"\bip\s*x?\s*(\d+[a-z]?)\b", value)
    if not match:
        return None
    return f"ipx{match.group(1)}"


def _normalize_electrical(value: str) -> Optional[str]:
    multi_voltage = re.search(r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*v\b", value)
    if multi_voltage:
        total_v = float(multi_voltage.group(1)) * float(multi_voltage.group(2))
        if "hz" in value:
            hz = _normalize_frequency(value)
            if hz:
                return f"{_format_number(total_v)}v/{hz}"
        return f"{_format_number(total_v)}v"

    voltages = re.findall(r"(\d+(?:\.\d+)?)\s*v\b", value)
    frequencies = re.findall(r"(\d+(?:\.\d+)?)\s*hz\b", value)
    if voltages and frequencies:
        voltage = _format_number(float(voltages[0]))
        freq = _format_number(float(frequencies[0]))
        return f"{voltage}v/{freq}hz"
    if voltages:
        return f"{_format_number(float(voltages[0]))}v"
    return None


def _normalize_voltage(value: str) -> Optional[str]:
    match = re.search(r"(\d+(?:\.\d+)?)\s*v\b", value)
    if not match:
        return None
    return f"{_format_number(float(match.group(1)))}v"


def _normalize_frequency(value: str) -> Optional[str]:
    match = re.search(r"(\d+(?:\.\d+)?)\s*hz\b", value)
    if not match:
        return None
    return f"{_format_number(float(match.group(1)))}hz"


def _normalize_rpm(value: str) -> Optional[str]:
    numbers = _extract_numbers(value)
    if not numbers:
        return None
    if len(numbers) >= 2 and re.search(r"[-–]", value):
        low = _format_number(min(numbers))
        high = _format_number(max(numbers))
        return f"{low}-{high}rpm"
    return f"{_format_number(max(numbers))}rpm"


def _normalize_liters(value: str) -> Optional[str]:
    if " liter" not in value and not re.search(r"\b\d+(?:\.\d+)?\s*l\b", value):
        return None
    num = _extract_first_number(value)
    if num is None:
        return None
    return f"{_format_number(num)}l"


def _normalize_power_to_w(value: str) -> Optional[str]:
    if "kw" in value or "kilowatt" in value:
        num = _extract_first_number(value)
        if num is None:
            return None
        return f"{_format_number(num * 1000)}w"
    if "le" in value or "hp" in value:
        num = _extract_first_number(value)
        if num is None:
            return None
        return f"{_format_number(num * 735.499)}w"
    if re.search(r"\b\d+(?:\.\d+)?\s*w\b", value):
        num = _extract_first_number(value)
        if num is None:
            return None
        return f"{_format_number(num)}w"
    return None


def _normalize_shredding_mode(value: str) -> Optional[str]:
    normalized = normalize_text(value)
    if not normalized:
        return None
    compact = normalized.replace(" ", "")
    if compact.endswith("kessel"):
        compact = f"{compact[:-6]}keses"
    return compact or normalized


def _normalize_numeric_value(value: str) -> Optional[str]:
    number = _extract_first_number(_measurement_text(value))
    if number is None:
        return None
    return _format_number(number)


def canonicalize_family_key(canonical_key: Optional[str]) -> Optional[str]:
    if canonical_key is None:
        return None
    return _CANONICAL_KEY_ALIASES.get(canonical_key, canonical_key)


def _roman_to_int(token: str) -> Optional[int]:
    mapping = {"i": 1, "v": 5, "x": 10}
    token = token.strip().lower()
    if not token or any(ch not in mapping for ch in token):
        return None
    total = 0
    prev = 0
    for ch in reversed(token):
        val = mapping[ch]
        if val < prev:
            total -= val
        else:
            total += val
            prev = val
    return total if total > 0 else None


def _normalize_feed_depth(value: str) -> Optional[str]:
    pair = re.search(r"0\s*\+\s*(\d+)", value)
    if pair:
        return f"0+{int(pair.group(1))}"

    roman_range = re.search(r"\b([ivx]+)\s*-\s*([ivx]+)\b", value)
    if roman_range:
        left = _roman_to_int(roman_range.group(1))
        right = _roman_to_int(roman_range.group(2))
        if left == 1 and right is not None:
            return f"0+{right}"

    num = re.search(r"(\d+)\s*fokozat", value)
    if num:
        return f"0+{int(num.group(1))}"
    return None


def _normalize_baseplate_angle(value: str) -> Optional[str]:
    pair = re.search(r"(\d+)\s*x\s*0\s*-\s*(\d+(?:\.\d+)?)", value)
    if pair:
        sides = int(pair.group(1))
        deg = _format_number(float(pair.group(2)))
        return f"{sides}x0-{deg}deg"

    single = re.search(r"0\s*-\s*(\d+(?:\.\d+)?)", value)
    if single:
        deg = _format_number(float(single.group(1)))
        if "jobbra" in value and "balra" in value:
            return f"2x0-{deg}deg"
        return f"1x0-{deg}deg"

    only = re.search(r"(\d+(?:\.\d+)?)\s*(fok|deg|º|°)", value)
    if only and "jobbra" in value and "balra" in value:
        deg = _format_number(float(only.group(1)))
        return f"2x0-{deg}deg"
    return None


def normalize_value_for_key(raw_name: str, value: object, canonical_key: Optional[str] = None) -> str:
    canonical_key = canonicalize_family_key(canonical_key)
    text = _measurement_text(value)
    name = normalize_param_name(raw_name)

    ip_value = _normalize_ip(text)
    if ip_value and (canonical_key == "ip_rating" or "ip" in name or "vedettseg" in name or "besorolas" in name):
        return ip_value

    if canonical_key in {"electrical_input", "voltage_v", "frequency_hz"} or "feszultseg" in name or "motor" in name:
        electrical = _normalize_electrical(text)
        if electrical:
            return electrical
        if canonical_key == "voltage_v":
            voltage = _normalize_voltage(text)
            if voltage:
                return voltage
        if canonical_key == "frequency_hz":
            frequency = _normalize_frequency(text)
            if frequency:
                return frequency

    if canonical_key in {"power_input_w"} or "teljesitmeny" in name:
        power = _normalize_power_to_w(text)
        if power:
            return power
        only_number = _extract_first_number(text)
        if only_number is not None and canonical_key == "power_input_w":
            return f"{_format_number(only_number)}w"

    if canonical_key in {"collection_container_l", "weight_net_kg", "weight_gross_kg", "weight_single_kg"} or "suly" in name or "gyujto" in name:
        liters = _normalize_liters(text)
        if liters and ("gyujto" in name or canonical_key == "collection_container_l"):
            return liters
        if canonical_key in {"weight_net_kg", "weight_gross_kg", "weight_single_kg"} or "suly" in name:
            num = _extract_first_number(text)
            if num is not None:
                return _format_number(num)
        if "kg" in text:
            num = _extract_first_number(text)
            if num is not None:
                return _format_number(num)

    if canonical_key in {"rpm_no_load"} or "fordulatszam" in name:
        rpm = _normalize_rpm(text)
        if rpm:
            return rpm

    if canonical_key in {"noise_lpa_db", "noise_lwa_db", "noise_k_db"}:
        num = _extract_first_number(text)
        if num is not None:
            return _format_number(num)

    if canonical_key == "shredding_method" or ("aprit" in name and "mod" in name):
        mode = _normalize_shredding_mode(text or name)
        if mode:
            return mode

    if canonical_key in {"max_branch_diameter_mm"} and "mm" in text:
        num = _extract_first_number(text)
        if num is not None:
            return f"{_format_number(num)}mm"
    if canonical_key in {"max_branch_diameter_mm"}:
        num = _extract_first_number(text)
        if num is not None:
            return f"{_format_number(num)}mm"

    if canonical_key in {"cutting_depth_wood_mm", "cutting_depth_metal_mm"}:
        numbers = _extract_numbers(text)
        if numbers:
            return f"{_format_number(max(numbers))}mm"

    if canonical_key == "baseplate_angle_deg":
        angle = _normalize_baseplate_angle(f"{name} {text}")
        if angle:
            return angle

    if canonical_key == "vibration_m_s2":
        num = _extract_first_number(text)
        if num is not None:
            return _format_number(num)

    if canonical_key == "feed_depth_level" or "fogasmelyseg" in name:
        depth = _normalize_feed_depth(text)
        if depth:
            return depth

    if canonical_key == "engine_displacement_cc":
        num = _extract_first_number(text)
        if num is not None:
            return f"{_format_number(num)}cc"

    if canonical_key == "thread_size":
        compact = re.sub(r"\s+", "", text)
        return compact

    if canonical_key == "fuel_mix_ratio":
        ratio = re.search(r"\b(\d+)\s*[:/]\s*(\d+)\b", text)
        if ratio:
            return f"{int(ratio.group(1))}:{int(ratio.group(2))}"
        numbers = re.findall(r"\d+", text)
        if len(numbers) >= 2:
            return f"{int(numbers[0])}:{int(numbers[1])}"
        return text

    if canonical_key == "fuel_tank_l":
        liters = _normalize_liters(text)
        if liters:
            return liters

    if canonical_key in {"cutting_width_mm", "cutting_width_line_mm", "cutting_width_blade_mm"}:
        numbers = _extract_numbers(text)
        if numbers:
            return f"{_format_number(max(numbers))}mm"

    if canonical_key == "fuel_type":
        normalized = normalize_text(text)
        if "benzin" in normalized:
            return "benzin"
        if "diesel" in normalized or "dizel" in normalized:
            return "dizel"
        if "elektromos" in normalized:
            return "elektromos"
        return normalized

    if canonical_key in {"line_feed_mode", "line_spec"}:
        return normalize_text(text)

    return text


def normalize_value(value: object) -> str:
    return normalize_value_for_key("", value, None)


def infer_unit(name: str, value: object) -> Optional[str]:
    hay = f"{normalize_text(name)} {normalize_text(value)}"
    for pattern, unit in UNIT_PATTERNS:
        if re.search(pattern, hay):
            return unit
    return None


def infer_value_type(value: object) -> str:
    text = normalize_value(value)
    if re.fullmatch(r"\d+(?:\.\d+)?/\d+(?:\.\d+)?/\d+(?:\.\d+)?", text):
        return "compound_triplet"
    if re.fullmatch(r"\d+(?:\.\d+)?/\d+(?:\.\d+)?", text):
        return "compound_pair"
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return "number"
    if text in {"igen", "nem", "true", "false"}:
        return "bool"
    return "text"


def _split_numeric_tokens(text: str, expected_parts: int) -> Optional[list[str]]:
    compact = re.sub(r"\s+", "", text).replace(",", ".")
    if "/" not in compact and ";" not in compact:
        return None
    parts = re.findall(r"\d+(?:\.\d+)?", compact)
    if len(parts) != expected_parts:
        return None
    normalized: list[str] = []
    for part in parts:
        normalized.append(_format_number(float(part)))
    return normalized


def _split_voltage_frequency(text: str) -> Optional[list[tuple[str, str]]]:
    match = re.search(r"(\d+(?:\.\d+)?)\s*v(?:\s*(?:/|~|∼|-)\s*|\s+)(\d+(?:\.\d+)?)\s*hz", text)
    if not match:
        return None
    voltage = _format_number(float(match.group(1)))
    frequency = _format_number(float(match.group(2)))
    return [
        ("voltage_v", f"{voltage}v"),
        ("frequency_hz", f"{frequency}hz"),
    ]


def parse_combined_noise(raw_name: str, raw_value: object) -> Optional[list[tuple[str, str]]]:
    name = normalize_param_name(raw_name)
    text = _measurement_text(raw_value)
    has_noise_hint = any(token in name for token in ("zaj", "lpa", "lwa", "hangnyomas", "hangteljesitmeny")) or name == "k"
    if not has_noise_hint:
        return None

    noise_parts = _split_numeric_tokens(text, expected_parts=3)
    if noise_parts:
        lpa, lwa, k = noise_parts
        return [
            ("noise_lpa_db", lpa),
            ("noise_lwa_db", lwa),
            ("noise_k_db", k),
        ]

    noise_pair = _split_numeric_tokens(text, expected_parts=2)
    if noise_pair:
        lpa, lwa = noise_pair
        return [
            ("noise_lpa_db", lpa),
            ("noise_lwa_db", lwa),
        ]
    return None


def split_compound_value(raw_name: str, raw_value: object) -> Optional[list[tuple[str, str]]]:
    name = normalize_param_name(raw_name)
    text = _measurement_text(raw_value)

    noise_parts = parse_combined_noise(raw_name, raw_value)
    if noise_parts:
        return noise_parts

    weight_text = re.sub(r"\bkg\b", "", text).strip()
    weight_parts = _split_numeric_tokens(weight_text, expected_parts=2)
    if "suly" in name and weight_parts:
        left_n, right_n = weight_parts
        if "brutto netto" in name or "brutto/netto" in name:
            return [("weight_gross_kg", left_n), ("weight_net_kg", right_n)]
        return [("weight_net_kg", left_n), ("weight_gross_kg", right_n)]

    if "suly" in name and "/" not in text:
        nums = _extract_numbers(text)
        if len(nums) >= 2 and ("(" in text or ")" in text or " es " in text or "+" in text):
            gross = _format_number(max(nums))
            return [("weight_gross_kg", gross)]

    cutting_parts = _split_numeric_tokens(text, expected_parts=2)
    if cutting_parts and "vagasi melyseg" in name and "fa" in name and "fem" in name:
        wood, metal = cutting_parts
        return [("cutting_depth_wood_mm", wood), ("cutting_depth_metal_mm", metal)]

    return None


def compare_normalized_values(canonical_key: Optional[str], values: list[str]) -> bool:
    canonical_key = canonicalize_family_key(canonical_key)
    non_empty_values = [value for value in values if value]
    if len(non_empty_values) < 2:
        return True
    if len(set(non_empty_values)) == 1:
        return True

    if canonical_key == "power_input_w":
        power_values: list[float] = []
        for value in non_empty_values:
            match = re.fullmatch(r"(\d+(?:\.\d+)?)w", value)
            if not match:
                return False
            power_values.append(float(match.group(1)))
        baseline = max(max(power_values), 1.0)
        span = max(power_values) - min(power_values)
        return (span / baseline) <= 0.03

    if canonical_key in _EXACT_MATCH_KEYS:
        return False

    numeric_values: list[str] = []
    for value in non_empty_values:
        normalized = _normalize_numeric_value(value)
        if normalized is None:
            return False
        numeric_values.append(normalized)
    return len(set(numeric_values)) == 1


def pair_key(a: str, b: str) -> str:
    a_n = normalize_text(a)
    b_n = normalize_text(b)
    return "|".join(sorted([a_n, b_n]))
