from __future__ import annotations

import re

from ..normalization.label_normalizer import normalize_text


_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")
_IP_RE = re.compile(r"\bip\s*[- ]?\s*[a-z0-9]{1,4}\b", flags=re.IGNORECASE)
_PROTECTION_CLASS_RE = re.compile(r"\b(i|ii|iii|iv|v)\.?\b", flags=re.IGNORECASE)
_VOLTAGE_FREQ_VALUE_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*v(?:olt)?\b.*\b\d+(?:[.,]\d+)?\s*hz\b",
    flags=re.IGNORECASE,
)


def _contains_any(text: str, tokens: tuple[str, ...]) -> bool:
    return any(token in text for token in tokens)


def _has_number(text: str) -> bool:
    return bool(_NUMBER_RE.search(text or ""))


def canonical_param_family(label: str, value: str = "") -> str | None:
    normalized_label = normalize_text(label)
    normalized_value = normalize_text(value)
    hay = normalize_text(f"{label} {value}")
    has_ip_pattern = bool(_IP_RE.search(f"{label} {value}"))

    if (
        _contains_any(normalized_label, ("teljesitmeny", "power"))
        and "w" in hay
        and not _contains_any(normalized_label, ("hangteljesitmeny", "zajteljesitmeny", "lwa", "lpa"))
    ):
        return "power_w"

    if _contains_any(normalized_label, ("feszultseg", "voltage", "motor")) and any(token in hay for token in ("v", "hz")):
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
            "maximalis ag atmero",
            "maximalis befogado atmero",
            "max befogado atmero",
            "maximalis ag vastagsag",
            "ag atmero",
            "befogado atmero",
            "agvastagsag",
        ),
    ) and (_has_number(hay) or "mm" in hay):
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
            "zsak",
        ),
    ) and (_has_number(hay) or _contains_any(hay, (" liter", " l", "ml"))):
        return "collection_capacity_l"

    if _contains_any(normalized_label, ("gyujto", "kapacitas", "tartaly")) and (_has_number(hay) and _contains_any(hay, ("l", "liter", "ml"))):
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

    if _contains_any(normalized_label, ("csomagolas", "dobozmeret", "csomagolasi meret")):
        return "packaging_mm"

    return None
