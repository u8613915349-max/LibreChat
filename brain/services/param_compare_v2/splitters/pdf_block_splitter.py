from __future__ import annotations

import re

from ..extractors.base import make_claim
from ..matching.family_mapper import canonical_param_family
from ..normalization.field_filter import is_parameter_label, is_parameter_value, should_keep_parameter_claim
from ..normalization.label_normalizer import normalize_text


_INLINE_MEASUREMENT_PATTERN = re.compile(
    r"^(.{2,90}?)\s+(-?\d[\d.,/xX+\- ]*\s*(?:v|hz|w|kw|kg|g|mm|cm|m|l|liter|db(?:\s*\(?\s*a\s*\)?)?|rpm|ford/?perc|/perc|ah|bar|m/s2|º|°|fok).*)$",
    flags=re.IGNORECASE,
)
_MEASUREMENT_IN_TEXT_PATTERN = re.compile(
    r"-?\d+(?:[.,]\d+)?\s*(?:v|hz|w|kw|kg|g|mm|cm|m|l|liter|db(?:\s*\(?\s*a\s*\)?)?|rpm|ford/?perc|/perc|ah|bar|m/s2|º|°|fok)\b",
    flags=re.IGNORECASE,
)
_PROTECTION_CLASS_INLINE_PATTERN = re.compile(
    r"^(.{2,90}?)\s+((?:I|II|III|IV|V)\.?(?:\s*(?:oszt[aá]ly|class))?(?:\s*\([^)]*\))?)$",
    flags=re.IGNORECASE,
)


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", str(line or "").strip(" \t-•·")).strip()


def _has_measurement(text: str) -> bool:
    return bool(_MEASUREMENT_IN_TEXT_PATTERN.search(text or ""))


def _split_inline_pair(line: str) -> tuple[str, str] | None:
    cleaned = _clean_line(line)
    if not cleaned:
        return None
    if cleaned[:1].isdigit() and _has_measurement(cleaned):
        return None

    for separator in (":", " - ", " = "):
        if separator in cleaned:
            left, right = cleaned.split(separator, 1)
            left = _clean_line(left)
            right = _clean_line(right)
            if left and right:
                return left, right

    match = _INLINE_MEASUREMENT_PATTERN.match(cleaned)
    if match:
        return _clean_line(match.group(1)), _clean_line(match.group(2))

    class_match = _PROTECTION_CLASS_INLINE_PATTERN.match(cleaned)
    if class_match:
        return _clean_line(class_match.group(1)), _clean_line(class_match.group(2))

    return None


def _is_cut_depth_heading(line: str) -> bool:
    normalized = normalize_text(line)
    return "fogasmelyseg" in normalized or "vagasi melyseg" in normalized or "elotolas" in normalized


def _extract_cut_depth_claims(product_id: str, block_lines: list[str], page: int | None) -> list:
    claims = []
    for raw_line in block_lines:
        line = _clean_line(raw_line)
        if not line:
            continue
        normalized = normalize_text(line)

        if "elotolas" in normalized:
            value = line
            if should_keep_parameter_claim("Fogásmélység", value):
                claims.append(make_claim("pdf", product_id, "Fogásmélység", value, page=page, context="pdf_block"))
            continue

        if "fa" in normalized and "mm" in normalized and should_keep_parameter_claim("Vágási mélység fába", line):
            claims.append(make_claim("pdf", product_id, "Vágási mélység fába", line, page=page, context="pdf_block"))
            continue
        if ("fem" in normalized or "metal" in normalized) and "mm" in normalized and should_keep_parameter_claim("Vágási mélység fémbe", line):
            claims.append(make_claim("pdf", product_id, "Vágási mélység fémbe", line, page=page, context="pdf_block"))
            continue

    return claims


def _append_if_new(claims: list, seen: set[tuple[str, str]], claim) -> None:
    signature = (claim.raw_label, claim.raw_value)
    if signature in seen:
        return
    seen.add(signature)
    claims.append(claim)


def split_pdf_parameter_block(product_id: str, lines: list[str], page: int | None = None) -> list:
    claims = []
    seen: set[tuple[str, str]] = set()
    cleaned_lines = [_clean_line(line) for line in lines if _clean_line(line)]
    index = 0

    while index < len(cleaned_lines):
        line = cleaned_lines[index]

        if _is_cut_depth_heading(line):
            block = cleaned_lines[index:index + 6]
            for claim in _extract_cut_depth_claims(product_id, block, page):
                _append_if_new(claims, seen, claim)
            index += max(1, len(block))
            continue

        pair = _split_inline_pair(line)
        if pair and should_keep_parameter_claim(pair[0], pair[1]):
            _append_if_new(claims, seen, make_claim("pdf", product_id, pair[0], pair[1], page=page, context="pdf_line"))
            index += 1
            continue

        if canonical_param_family(line, "") == "voltage_freq":
            _append_if_new(claims, seen, make_claim("pdf", product_id, "Feszültség", line, page=page, context="pdf_line_family"))
            index += 1
            continue

        if index + 1 < len(cleaned_lines):
            next_line = cleaned_lines[index + 1]
            # Do not consume the next line as a value if that line is already a self-contained pair.
            # This prevents cross-line mispairing like:
            # "Védettségi osztály I. osztály" + "Hangteljesítmény LWA 103.8 dB (A)".
            if _split_inline_pair(next_line):
                index += 1
                continue
            if (
                is_parameter_label(line)
                and not _has_measurement(line)
                and is_parameter_value(next_line)
                and should_keep_parameter_claim(line, next_line)
            ):
                _append_if_new(
                    claims,
                    seen,
                    make_claim("pdf", product_id, line, next_line, page=page, context="pdf_adjacent_line"),
                )
                index += 2
                continue

        index += 1

    return claims
