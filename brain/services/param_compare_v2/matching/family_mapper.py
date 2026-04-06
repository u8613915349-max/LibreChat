from __future__ import annotations

import re

from ..normalization.label_normalizer import normalize_text


_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")
_IP_RE = re.compile(r"\bip\s*[- ]?\s*[a-z0-9]{1,4}\b", flags=re.IGNORECASE)
_PROTECTION_CLASS_RE = re.compile(r"\b(i|ii|iii|iv|v)\.?\b", flags=re.IGNORECASE)
_VOLTAGE_UNIT_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*v(?:olt)?\b", flags=re.IGNORECASE)
_FREQUENCY_UNIT_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*hz\b", flags=re.IGNORECASE)
_VOLTAGE_FREQ_VALUE_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*v(?:olt)?\b.*\b\d+(?:[.,]\d+)?\s*hz\b",
    flags=re.IGNORECASE,
)
_CAPACITY_UNIT_RE = re.compile(r"(?:\b\d+(?:[.,]\d+)?\s*(?:l|liter|ml)\b|\b(?:l|liter|ml)\b)", flags=re.IGNORECASE)
_DIMENSION_VALUE_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*[xX×]\s*\d+(?:[.,]\d+)?(?:\s*[xX×]\s*\d+(?:[.,]\d+)?)?\b",
    flags=re.IGNORECASE,
)
_PACKAGE_LABEL_RE = re.compile(
    r"\b(package includes|csomag tartalma|doboz tartalma|tartozek(?:ok)?|package contents)\b",
    flags=re.IGNORECASE,
)
_PACKAGING_LABEL_RE = re.compile(r"\b(csomagolas|packaging|dobozmeret|csomagolasi meret)\b", flags=re.IGNORECASE)


def _contains_any(text: str, tokens: tuple[str, ...]) -> bool:
    return any(token in text for token in tokens)


def _has_number(text: str) -> bool:
    return bool(_NUMBER_RE.search(text or ""))


def _has_capacity_unit(text: str) -> bool:
    return bool(_CAPACITY_UNIT_RE.search(text or ""))


def _has_voltage_unit(text: str) -> bool:
    return bool(_VOLTAGE_UNIT_RE.search(text or ""))


def _has_frequency_unit(text: str) -> bool:
    return bool(_FREQUENCY_UNIT_RE.search(text or ""))


def _label_declares_voltage_unit(label: str) -> bool:
    return bool(re.search(r"(?:\(\s*v\s*\)|\bvolt(?:age)?\b|\bv\b)", label or "", flags=re.IGNORECASE))


def _label_declares_frequency_unit(label: str) -> bool:
    return bool(re.search(r"(?:\(\s*hz\s*\)|\bhz\b|\bfrequency\b)", label or "", flags=re.IGNORECASE))


def _has_dimension_value(text: str) -> bool:
    return bool(_DIMENSION_VALUE_RE.search(text or ""))


def _looks_like_max_branch_diameter_label(normalized_label: str) -> bool:
    if not normalized_label:
        return False
    if "agvastagsag" in normalized_label:
        return True

    has_max_hint = _contains_any(normalized_label, ("max", "maximalis", "legnagyobb"))
    has_branch_hint = _contains_any(normalized_label, ("ag", "befogado", "branch", "intake"))
    has_diameter_hint = _contains_any(normalized_label, ("atmer", "diameter", "vastagsag"))
    return has_max_hint and has_branch_hint and has_diameter_hint


def _looks_like_package_or_accessory(label: str, value: str) -> bool:
    normalized_label = normalize_text(label)
    normalized_value = normalize_text(value)
    if _PACKAGE_LABEL_RE.search(normalized_label):
        return True
    if normalized_label in {"package", "package includes", "package contents"}:
        return True
    if _PACKAGING_LABEL_RE.search(normalized_label) and not (_has_dimension_value(value) or _has_number(value)):
        return True
    if normalized_label in {"akkumulator", "akku", "battery"}:
        has_battery_spec = bool(re.search(r"\b\d+(?:[.,]\d+)?\s*v\b", normalized_value, flags=re.IGNORECASE))
        has_capacity_spec = "mah" in normalized_value or bool(re.search(r"\b\d+(?:[.,]\d+)?\s*ah\b", normalized_value, flags=re.IGNORECASE))
        if has_battery_spec or has_capacity_spec:
            return False
        if any(token in normalized_value for token in ("mah", "db", "battery", "akku", "charger", "tolto")):
            return True
    return False


def canonical_param_family(label: str, value: str = "") -> str | None:
    raw_hay = f"{label} {value}"
    normalized_label = normalize_text(label)
    normalized_value = normalize_text(value)
    hay = normalize_text(raw_hay)
    has_ip_pattern = bool(_IP_RE.search(raw_hay))
    charger_hint = _contains_any(normalized_label, ("toltesi", "tolto", "tolt", "charger", "charging"))
    frequency_hint = _contains_any(normalized_label, ("frekvencia", "frequency", "hz"))
    voltage_hint = _contains_any(normalized_label, ("feszultseg", "voltage", "bemenet", "input"))
    label_declares_voltage = _label_declares_voltage_unit(label)
    label_declares_frequency = _label_declares_frequency_unit(label)
    bare_numeric_value = _has_number(normalized_value) and not (_has_voltage_unit(value) or _has_frequency_unit(value))

    if _looks_like_package_or_accessory(label, value):
        return None

    if (
        _contains_any(normalized_label, ("teljesitmeny", "power"))
        and "w" in hay
        and not _contains_any(normalized_label, ("hangteljesitmeny", "zajteljesitmeny", "lwa", "lpa"))
    ):
        return "power_w"

    if (
        _contains_any(normalized_label, ("toltesi frekvencia", "tolto frekvencia", "tolt frekvencia", "charger frequency", "charging frequency"))
        or (charger_hint and frequency_hint)
    ) and (_has_frequency_unit(hay) or (label_declares_frequency and bare_numeric_value)) and not _has_voltage_unit(value):
        return "charger_frequency_hz"

    if (
        _contains_any(
            normalized_label,
            ("toltesi feszultseg", "tolto feszultseg", "tolt feszultseg", "charger input voltage", "charging voltage", "bemeneti feszultseg"),
        )
        or (charger_hint and voltage_hint)
    ) and (_has_voltage_unit(hay) or (label_declares_voltage and bare_numeric_value)) and not _has_frequency_unit(value):
        return "charger_input_voltage_v"

    if _contains_any(
        normalized_label,
        ("akkumulatorok szama", "akkuk szama", "battery count"),
    ) and _has_number(hay):
        return "battery_count"

    if _contains_any(
        normalized_label,
        ("mukodesi feszultseg", "uzemi feszultseg", "akku feszultseg", "akkumulator feszultseg", "battery voltage"),
    ) and (_has_voltage_unit(hay) or (label_declares_voltage and bare_numeric_value)) and not _has_frequency_unit(value):
        return "operating_voltage_v"

    if _contains_any(
        normalized_label,
        ("nyomatekfokozat", "nyomatek szabalyzas", "nyomatek szabalyzas", "torque stage", "torque setting"),
    ) and _has_number(hay):
        return "torque_stage_count"

    if _contains_any(normalized_label, ("nyomatek", "torque")) and re.search(r"\b\d+\s*\+\s*\d+\b", raw_hay, flags=re.IGNORECASE) and "nm" not in hay:
        return "torque_stage_count"

    if _contains_any(
        normalized_label,
        ("forgatonyomatek", "forgato nyomatek", "torque"),
    ) and (_has_number(hay) or "nm" in hay):
        return "torque_nm"

    if (
        _contains_any(normalized_label, ("motor tipus", "motor type"))
        or normalized_label == "motor"
    ) and normalized_value and not (_has_voltage_unit(hay) or _has_frequency_unit(hay)):
        return "motor_type"

    if _contains_any(normalized_label, ("feszultseg", "voltage")) and (_has_voltage_unit(hay) or (label_declares_voltage and bare_numeric_value)) and not _has_frequency_unit(value):
        return "operating_voltage_v"

    if _contains_any(normalized_label, ("feszultseg", "voltage", "motor")) and (_has_voltage_unit(hay) or _has_frequency_unit(hay)):
        return "voltage_freq"
    if _VOLTAGE_FREQ_VALUE_RE.search(hay):
        return "voltage_freq"

    if _contains_any(normalized_label, ("fordulatszam", "rpm", "ford perc", "f perc")):
        return "rpm_per_min"

    if _contains_any(normalized_label, ("fogasmelyseg", "elotolas", "orbital", "pendulum")):
        return "pendulum_orbital_setting"

    if _contains_any(normalized_label, ("alaplap eldontes", "alaplap elforditas", "vagasi szog", "dontes")):
        return "baseplate_angle"

    if _contains_any(
        normalized_label,
        (
            "befoghato legnagyobb",
            "befogato legnagyobb",
            "max chuck capacity",
            "maximum chuck capacity",
            "max clamp capacity",
            "maximum clamp capacity",
            "chuck capacity",
            "clamp capacity",
        ),
    ) and (_has_number(hay) or "mm" in hay):
        return "max_chuck_capacity_mm"

    if _looks_like_max_branch_diameter_label(normalized_label) and (_has_number(hay) or "mm" in hay):
        return "max_branch_diameter_mm"

    if _contains_any(normalized_label, ("vagasi melyseg faba", "fa", "wood")) and "mm" in hay:
        return "cut_depth_wood_mm"

    if _contains_any(normalized_label, ("vagasi melyseg fembe", "fem", "metal")) and "mm" in hay:
        return "cut_depth_metal_mm"

    if _contains_any(hay, ("hangteljesitmeny",)) and "lwa" in hay:
        return "noise_lwa_dba"

    if _contains_any(normalized_label, ("lpa", "uresjarati zajszint", "hangnyomas")):
        return "noise_lpa_dba"

    if _contains_any(normalized_label, ("lwa", "zajteljesitmeny")):
        return "noise_lwa_dba"

    if re.fullmatch(r"k[:\s]*", normalized_label) or " k " in f" {normalized_label} ":
        return "noise_k_dba"

    if _contains_any(normalized_label, ("suly netto", "netto suly")):
        return "weight_net_kg"

    if _contains_any(normalized_label, ("suly brutto", "brutto suly")):
        return "weight_gross_kg"

    if _contains_any(normalized_label, ("suly", "gepsuly")):
        return "weight_net_kg"

    if _contains_any(
        normalized_label,
        (
            "gyujto doboz",
            "gyujtodoboz",
            "gyujto zsak",
            "gyujtozsak",
            "gyujtotartaly",
            "gyujto tartaly",
            "gyujtokapacitas",
        ),
    ) and _has_number(hay):
        return "collection_capacity_l"

    if "zsak" in normalized_label and (_has_number(hay) and _has_capacity_unit(hay)):
        return "collection_capacity_l"

    if _contains_any(normalized_label, ("gyujto", "kapacitas", "tartaly")) and (_has_number(hay) and _has_capacity_unit(hay)):
        return "collection_capacity_l"

    if _contains_any(hay, ("forgokeses", "forgokessel", "csillagkerekes")) or (
        _contains_any(normalized_label, ("apritas modja", "apritasi mod", "apritas"))
        and _contains_any(hay, ("forgokes", "csillagkerek"))
    ):
        return "shredding_mode"

    if _contains_any(normalized_label, ("gyorskiold", "fureszlap rogzites", "tokmany", "onzaro")):
        return "blade_clamp_system"

    if has_ip_pattern or ("biztonsagi besorolas" in normalized_label and "ip" in hay):
        return "ip_rating"

    if _contains_any(normalized_label, ("vedettsegi osztaly", "erintesvedelmi osztaly", "protection class")) and (
        _PROTECTION_CLASS_RE.search(hay) or _contains_any(hay, ("foldelt halozathoz", "double insulated", "class i", "class ii"))
    ):
        return "protection_class"

    if "biztonsagi besorolas" in normalized_label and _PROTECTION_CLASS_RE.search(normalized_value):
        return "protection_class"

    if _contains_any(normalized_label, ("rezges", "vibracio")):
        return "vibration_m_s2"

    if _contains_any(normalized_label, ("csomagolas", "dobozmeret", "csomagolasi meret")) and (_has_dimension_value(hay) or "mm" in hay or "cm" in hay):
        return "packaging_mm"

    return None
