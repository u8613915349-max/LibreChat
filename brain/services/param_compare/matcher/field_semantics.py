from __future__ import annotations

import re
from typing import Optional

from .canonicalizer import canonicalize_family_key, normalize_text


TECHNICAL = "TECHNICAL"
PACKAGING = "PACKAGING"
PICTOGRAM = "PICTOGRAM"
MARKETING = "MARKETING"
LINK = "LINK"
IGNORE = "IGNORE"


_IGNORE_KEYWORDS = {
    "weee",
    "piktogram",
    "hallasvedelem",
    "hallas vedelem",
    "vedoszemuveg",
    "vedo szemuveg",
    "vedokesztyu",
    "package",
    "kiemeles",
    "hasznalati utmutato",
    "hasznalati utmutatas",
    "kezelesi utmutato",
    "weboldal",
    "un jeloles",
    "licensed by",
    "importor",
    "importer",
    "forgalmazo",
    "gyarto",
    "manufacturer",
    "certificate",
    "declaration",
    "megfelelosegi nyilatkozat",
    "declaration of conformity",
    "doc",
    "model no",
    "certificate no",
    "ce kiadas",
    "kiadas helye",
    "kiadas datuma",
    "issue date",
    "issue place",
    "issued on",
    "issued at",
    "alairas",
    "signature",
    "cim",
    "address",
    "celelosseg",
    "felelosseg",
    "hulladekkezeles",
    "ujrahasznositas",
    "garancialis szerviz",
    "szervizpartner",
    "alkatreszlista",
    "robbantott abra",
    "biztonsagi utasitas",
    "figyelmeztetes",
    "megnevezes",
    "product_name",
    "tartozek",
    "rogzito",
    "csavar",
    "keszlet",
    "doboz tartalma",
    "zajszint jelzese",
}

_PACKAGING_KEYWORDS = {
    "csomagolas",
    "dobozmeret",
    "doboz meret",
    "csomagolasi meret",
    "package includes",
    "package size",
    "carton",
    "brutto tomeg",
    "nett tomeg",
}

_LINK_KEYWORDS = {
    "url",
    "link",
    "http",
    "https",
    "weboldal adat",
    "weboldal hasznalati",
    "hasznalati utmutato url",
    "pdf",
    "dokumentacio",
}

_MARKETING_KEYWORDS = {
    "alkalmas",
    "felhasznalas",
    "felhasznalasi terulet",
    "hasznalati hely",
    "ipari felhasznalas",
    "termek",
    "tipus",
    "modell",
    "markolat",
    "kerekek",
    "feldolgozhato anyag",
    "nyilvanos helyen hasznalat",
    "osszesen",
    "db x",
    "ft",
    "tovabb a penztarba",
    "ajanlott",
    "kiemelt",
    "termekelony",
    "promocio",
    "akcio",
    "leiras",
    "megnevezes",
    "nev",
}

_FAMILY_KEYS = {
    "electrical_input",
    "voltage_v",
    "frequency_hz",
    "power_input_w",
    "rpm_no_load",
    "collection_container_l",
    "max_branch_diameter_mm",
    "weight_net_kg",
    "weight_gross_kg",
    "weight_single_kg",
    "noise_lpa_db",
    "noise_lwa_db",
    "noise_k_db",
    "ip_rating",
    "protection_class",
    "shredding_method",
    "operation_mode",
    "cutting_depth_wood_mm",
    "cutting_depth_metal_mm",
    "baseplate_angle_deg",
    "vibration_m_s2",
    "machine_size_mm",
    "packaging_size_mm",
    "feed_depth_level",
    "engine_displacement_cc",
    "thread_size",
    "fuel_type",
    "fuel_mix_ratio",
    "fuel_tank_l",
    "cutting_width_mm",
    "cutting_width_line_mm",
    "cutting_width_blade_mm",
    "line_feed_mode",
    "line_spec",
}


def _contains_any(text: str, tokens: set[str]) -> bool:
    return any(token in text for token in tokens)


def should_ignore_non_parameter_field(raw_name: str, raw_value: object = "") -> bool:
    name = normalize_text(raw_name)
    value = normalize_text(raw_value)
    hay = f"{name} {value}".strip()
    if not hay:
        return True
    if _contains_any(name, _IGNORE_KEYWORDS):
        return True
    if _contains_any(value, _IGNORE_KEYWORDS):
        return True
    doc_patterns = (
        r"\b(model no|certificate no|declaration(?: of conformity)?|megfelelosegi nyilatkozat)\b",
        r"\b(importer|importor|manufacturer|gyarto|forgalmazo)\b",
        r"\b(issue date|issue place|issued on|issued at|kiadas helye|kiadas datuma)\b",
        r"\b(signature|alairas|address|cim)\b",
    )
    return any(re.search(pattern, hay) for pattern in doc_patterns)


def classify_column(raw_name: str) -> str:
    name = normalize_text(raw_name)
    if not name:
        return IGNORE
    if name in {"sku", "cikkszam", "product name", "product_name", "marka", "brand"}:
        return IGNORE
    if "piktogram" in name or "weee" in name:
        return PICTOGRAM
    if should_ignore_non_parameter_field(raw_name):
        return IGNORE
    if _contains_any(name, _LINK_KEYWORDS):
        return LINK
    if _contains_any(name, _PACKAGING_KEYWORDS):
        return PACKAGING
    if _contains_any(name, _IGNORE_KEYWORDS):
        return IGNORE
    if _contains_any(name, _MARKETING_KEYWORDS):
        return MARKETING
    return TECHNICAL


def _looks_like_currency(value: str) -> bool:
    return bool(re.search(r"\b(ft|huf|eur|usd)\b", value))


def _has_alpha(text: str) -> bool:
    return bool(re.search(r"[a-z]", text))


def is_technical_field(raw_name: str, raw_value: object, source_type: str = "excel") -> bool:
    if should_ignore_non_parameter_field(raw_name, raw_value):
        return False
    category = classify_column(raw_name)
    if category != TECHNICAL:
        return False

    name = normalize_text(raw_name)
    value = normalize_text(raw_value)
    if not name or not value:
        return False
    if not _has_alpha(name):
        return False

    if _contains_any(name, _IGNORE_KEYWORDS | _PACKAGING_KEYWORDS | _MARKETING_KEYWORDS):
        return False
    if _contains_any(value, _IGNORE_KEYWORDS):
        return False

    if source_type != "excel" and len(value) > 180:
        return False

    if _looks_like_currency(value) and "fordulatszam" not in name:
        return False

    value_has_measurement = bool(re.search(r"\b\d+(?:[.,]\d+)?\s*(v|hz|w|kw|kg|g|mm|cm|l|liter|db|dba|rpm|perc|ah|bar|m/s2)\b", value))
    name_has_technical_hint = bool(
        re.search(
            r"\b(feszultseg|teljesitmeny|fordulatszam|suly|hangnyomas|hangteljesitmeny|zaj|vedettseg|atmero|melyseg|szog|vibracio|motor|nyomatek|kapacitas)\b|vagasi melyseg|fogasmelyseg",
            name,
        )
    )
    inferred_family = infer_field_family(raw_name, raw_value)
    if source_type in {"pdf", "web"} and not (name_has_technical_hint or inferred_family):
        return False

    if re.fullmatch(r"\d+(?:\.\d+)?\s*(v|hz|w|kw|kg|g|mm|cm|l|db|rpm|ah|bar|m/s2)?", name.replace(" ", "")):
        return False

    if source_type in {"pdf", "web"} and value_has_measurement and len(name.split()) > 5 and not inferred_family:
        return False

    return True


def has_electrical_signature(raw_value: object) -> bool:
    value = normalize_text(raw_value)
    has_voltage = bool(re.search(r"\b\d+(?:\.\d+)?\s*v\b", value))
    has_frequency = bool(re.search(r"\b\d+(?:\.\d+)?\s*hz\b", value))
    if has_voltage and has_frequency:
        return True
    return bool(re.search(r"\b\d+(?:\.\d+)?\s*v\s*/\s*\d+(?:\.\d+)?\s*hz\b", value))


def infer_field_family(raw_name: str, raw_value: object = "") -> Optional[str]:
    name = normalize_text(raw_name)
    value = normalize_text(raw_value)
    raw_value_text = "" if raw_value is None else str(raw_value)

    if should_ignore_non_parameter_field(raw_name, raw_value):
        return None

    if "csomagolasi meret" in name or "dobozmeret" in name:
        return "packaging_size_mm"
    if "gepmeret" in name or "meret" in name and "csomagolas" not in name:
        return "machine_size_mm"

    if "hangnyomasszint" in name or "zajszint lpa" in name or " lpa" in f" {name}":
        return "noise_lpa_db"
    if "hangnyomas" in name and ("szint" in name or "zajszint" in name):
        return "noise_lpa_db"
    if "hangteljesitmeny" in name or "zajszint lwa" in name or " lwa" in f" {name}":
        return "noise_lwa_db"
    if "hangteljesitmeny" in name or ("terheles alatt" in name and "zajszint" in name):
        return "noise_lwa_db"
    if name == "k" or "zajbizonytalansag" in name or "zajszint k" in name:
        return "noise_k_db"

    if "suly" in name:
        if "netto" in name:
            return "weight_net_kg"
        if "brutto" in name:
            return "weight_gross_kg"
        return "weight_single_kg"

    if "teljesitmeny" in name:
        return "power_input_w"

    if "vibracio" in name:
        return "vibration_m_s2"

    if "hengerurtartalom" in name:
        return "engine_displacement_cc"
    if "loketterfogat" in name:
        return "engine_displacement_cc"
    if "menet" in name:
        return "thread_size"
    if "uzemanyag keverek" in name:
        return "fuel_mix_ratio"
    if "uzemanyagtartaly" in name:
        return "fuel_tank_l"
    if "uzemanyag" in name and re.search(r"\b\d+\s*[:/]\s*\d+\b", raw_value_text):
        return "fuel_mix_ratio"
    if "uzemanyag" in name:
        return "fuel_type"
    if "vagas damilfejjel" in name or "damil" in name and "vagas" in name:
        return "cutting_width_line_mm"
    if "vagas bozotvagoval" in name or "vagokes" in name:
        return "cutting_width_blade_mm"
    if "vagokasza" in name:
        nums = [float(x) for x in re.findall(r"\d+(?:[.,]\d+)?", str(raw_value).replace(",", "."))]
        if nums and max(nums) > 320:
            return "cutting_width_line_mm"
        return "cutting_width_blade_mm"
    if "vagoszelesseg" in name:
        return "cutting_width_line_mm"
    if "damil adagolasa" in name:
        return "line_feed_mode"
    if name.startswith("damil"):
        return "line_spec"

    if "feszultseg" in name or "halozati" in name:
        return "electrical_input"
    if "motor" in name and has_electrical_signature(value):
        return "electrical_input"
    if "voltage" in name:
        return "electrical_input"
    if "frequency" in name:
        return "frequency_hz"

    if "fordulatszam" in name:
        return "rpm_no_load"

    if "gyujtotartaly" in name or "gyujto doboz" in name or "gyujtodoboz" in name or "gyujto zsak" in name:
        return "collection_container_l"
    if "collection box" in name or "bag volume" in name or "tank volume" in name:
        return "collection_container_l"

    if "maximalis ag" in name or "ag vastagsag" in name or "max befogado atmero" in name or "maximalis befogado atmero" in name:
        return "max_branch_diameter_mm"

    if "vagasi melyseg faba" in name or ("vagasi melyseg" in name and "fa" in name):
        return "cutting_depth_wood_mm"
    if "vagasi melyseg fembe" in name or ("vagasi melyseg" in name and "fem" in name):
        return "cutting_depth_metal_mm"
    if "fa vagas" in name:
        return "cutting_depth_wood_mm"
    if "fem vagas" in name:
        return "cutting_depth_metal_mm"
    if name in {"faba", "faba max", "faba max mm"}:
        return "cutting_depth_wood_mm"
    if name in {"fembe", "fembe max", "fembe max mm"}:
        return "cutting_depth_metal_mm"

    if (
        "alaplap eldontes" in name
        or "alaplap elforditas" in name
        or ("szog" in name and "alaplap" in name)
        or "dontes szoge" in name
        or "dontesi szog" in name
    ):
        return "baseplate_angle_deg"

    if "fogasmelyseg" in name:
        return "feed_depth_level"

    if "vedettsegi fokozat" in name or "biztonsagi besorolas" in name:
        return "ip_rating"
    if name.startswith("ip"):
        return "ip_rating"

    if "erintesvedelmi osztaly" in name or ("vedettsegi osztaly" in name and "ip" not in name):
        return "protection_class"

    if "apritas modja" in name:
        return "shredding_method"
    if ("aprit" in name and "mod" in name) or ("rendszer" in name and ("kes" in value or "forgo" in value)):
        return "shredding_method"

    if "mukodtetes" in name:
        return "operation_mode"

    return None


def canonical_param_family(raw_name: str, raw_value: object = "") -> Optional[str]:
    return canonicalize_family_key(infer_field_family(raw_name, raw_value))


def is_family_key(value: str) -> bool:
    return value in _FAMILY_KEYS
