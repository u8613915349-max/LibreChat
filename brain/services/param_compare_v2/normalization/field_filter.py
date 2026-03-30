from __future__ import annotations

import re

from .label_normalizer import normalize_text


IGNORE_LABEL_PATTERNS = [
    r"haszn[aá]lati.*[uú]tmutat",
    r"user manual",
    r"manual",
    r"important",
    r"fontos",
    r"figyelmeztet",
    r"declaration of conformity",
    r"certificate no",
    r"model no",
    r"\bce\b",
    r"gy[aá]rt[oó]",
    r"import[oő]r",
    r"weboldal",
    r"link",
]


_PARAMETER_HINT_PATTERNS = [
    r"teljesitmeny",
    r"feszultseg",
    r"fordulat",
    r"rpm",
    r"vagasi",
    r"fogas",
    r"elotolas",
    r"zaj",
    r"lpa",
    r"lwa",
    r"rezges",
    r"suly",
    r"brutto",
    r"netto",
    r"gyujto",
    r"tartaly",
    r"kapacitas",
    r"nyomas",
    r"atmero",
    r"melyseg",
    r"hossz",
    r"szelesseg",
    r"magassag",
    r"motor",
    r"ip",
    r"voltage",
    r"power",
    r"weight",
    r"capacity",
    r"noise",
    r"vibration",
    r"depth",
    r"diameter",
]

_MEASUREMENT_PATTERN = re.compile(
    r"-?\d+(?:[.,]\d+)?\s*(?:v|hz|w|kw|kg|g|mm|cm|m|l|liter|db|dba|rpm|ah|bar|m/s2|°|fok)\b",
    flags=re.IGNORECASE,
)

_PROSE_STOPWORDS = {
    "a",
    "az",
    "es",
    "hogy",
    "vagy",
    "amely",
    "amelyek",
    "fugg",
    "fuggvenyeben",
    "szukseges",
    "kell",
    "must",
    "should",
    "with",
    "without",
}


def _has_parameter_hint(text: str) -> bool:
    return any(re.search(pattern, text) for pattern in _PARAMETER_HINT_PATTERNS)


def _has_measurement(text: str) -> bool:
    return bool(_MEASUREMENT_PATTERN.search(text or ""))


def _looks_like_prose(text: str) -> bool:
    normalized = normalize_text(text)
    if not normalized:
        return False
    words = normalized.split()
    if len(words) < 8:
        return False
    stopword_hits = sum(1 for word in words if word in _PROSE_STOPWORDS)
    return stopword_hits >= 2


def should_ignore_non_parameter_field(label: str, value: str | None = None) -> bool:
    text = normalize_text(f"{label or ''} {value or ''}")
    if not text:
        return True
    if any(re.search(pattern, text) for pattern in IGNORE_LABEL_PATTERNS):
        return True
    if _looks_like_prose(text) and not _has_measurement(text):
        return True
    return False


def is_parameter_label(label: str) -> bool:
    normalized = normalize_text(label)
    if not normalized:
        return False
    if should_ignore_non_parameter_field(label, None):
        return False
    if _has_parameter_hint(normalized):
        return True
    words = normalized.split()
    return len(words) <= 4 and not _looks_like_prose(normalized)


def is_parameter_value(value: str) -> bool:
    normalized = normalize_text(value)
    if not normalized:
        return False
    if _has_measurement(normalized):
        return True
    if re.fullmatch(r"(?:i|ii|iii|iv|v)(?:\s*[-/]\s*(?:i|ii|iii|iv|v))?", normalized):
        return True
    if re.fullmatch(r"[a-z0-9+\-/. ]{1,32}", normalized) and not _looks_like_prose(normalized):
        return True
    return False


def should_keep_parameter_claim(label: str, value: str | None = None) -> bool:
    label_text = str(label or "").strip()
    value_text = str(value or "").strip()
    if not label_text:
        return False
    if should_ignore_non_parameter_field(label_text, value_text):
        return False
    if not is_parameter_label(label_text):
        return False
    if not value_text:
        return False
    return is_parameter_value(value_text) or _has_measurement(f"{label_text} {value_text}")
