from __future__ import annotations

import re
from typing import List

import fitz

from ..normalization.field_filter import is_parameter_label, is_parameter_value, should_ignore_non_parameter_field, should_keep_parameter_claim
from ..normalization.label_normalizer import normalize_text
from ..splitters.pdf_block_splitter import split_pdf_parameter_block


_NEGATIVE_BLOCK_CUES = (
    "hasznalati utmutato",
    "user manual",
    "manual",
    "fontos",
    "figyelmeztet",
    "warning",
    "caution",
    "declaration of conformity",
    "certificate",
    "importor",
    "gyarto",
    "weboldal",
    "gfci",
)

_POSITIVE_BLOCK_CUES = (
    "teljesitmeny",
    "feszultseg",
    "fordulatszam",
    "rpm",
    "fogas",
    "vagasi",
    "elotolas",
    "zaj",
    "lpa",
    "lwa",
    "rezges",
    "suly",
    "kapacitas",
    "atmero",
    "melyseg",
    "motor",
    "ip",
    "power",
    "voltage",
    "weight",
    "noise",
    "vibration",
    "depth",
    "diameter",
)

_MEASUREMENT_PATTERN = re.compile(
    r"-?\d+(?:[.,]\d+)?\s*(?:v|hz|w|kw|kg|g|mm|cm|m|l|liter|db|dba|rpm|ah|bar|m/s2|°|fok)\b",
    flags=re.IGNORECASE,
)


def _selected_page_indexes(total_pages: int, max_pages: int) -> List[int]:
    return list(range(min(total_pages, max_pages)))


def _inline_pair(line: str) -> tuple[str, str] | None:
    cleaned = re.sub(r"\s+", " ", str(line or "").strip(" \t-•·")).strip()
    if not cleaned:
        return None

    for separator in (":", " - ", " = "):
        if separator in cleaned:
            left, right = cleaned.split(separator, 1)
            left = left.strip()
            right = right.strip()
            if left and right:
                return left, right

    match = re.match(
        r"^(.{2,90}?)\s+(-?\d[\d.,/xX+\- ]*\s*(?:v|hz|w|kw|kg|g|mm|cm|m|l|liter|db|db\(a\)|rpm|ford/?perc|/perc|ah|bar|m/s2|º|°|fok).*)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if match:
        return match.group(1).strip(), match.group(2).strip()

    return None


def _is_technical_candidate_block(lines: List[str]) -> bool:
    if not lines:
        return False

    normalized_lines = [normalize_text(line) for line in lines if line and line.strip()]
    if not normalized_lines:
        return False

    block_text = " ".join(normalized_lines)
    if any(cue in block_text for cue in _NEGATIVE_BLOCK_CUES):
        return False
    if should_ignore_non_parameter_field(block_text, ""):
        return False

    positive_cue_hit = any(cue in block_text for cue in _POSITIVE_BLOCK_CUES)
    measurement_hit = any(_MEASUREMENT_PATTERN.search(line) for line in normalized_lines)

    direct_claim_hits = 0
    for raw_line in lines:
        pair = _inline_pair(raw_line)
        if pair and should_keep_parameter_claim(pair[0], pair[1]):
            direct_claim_hits += 1

    for idx in range(len(lines) - 1):
        left = str(lines[idx] or "").strip()
        right = str(lines[idx + 1] or "").strip()
        if is_parameter_label(left) and is_parameter_value(right) and should_keep_parameter_claim(left, right):
            direct_claim_hits += 1

    if direct_claim_hits > 0:
        return True

    return positive_cue_hit and measurement_hit


def extract_pdf_claims(product_id: str, pdf_bytes: bytes, max_pages: int = 6) -> List:
    claims = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
        for page_index in _selected_page_indexes(document.page_count, max_pages):
            page = document.load_page(page_index)
            for block in page.get_text("blocks"):
                if len(block) < 5:
                    continue
                lines = [line.strip() for line in str(block[4] or "").splitlines() if line.strip()]
                if not lines:
                    continue
                if not _is_technical_candidate_block(lines):
                    continue
                claims.extend(split_pdf_parameter_block(product_id, lines, page=page_index + 1))
    return claims
