from __future__ import annotations

import re
from typing import List, Optional, Tuple

import fitz

from ..models import FieldRecord
from ..matcher.canonicalizer import infer_unit, infer_value_type, normalize_text, normalize_value_for_key, split_compound_value
from ..matcher.field_semantics import infer_field_family, is_technical_field


TECHNICAL = "TECHNICAL"
DECLARATION = "DECLARATION"
PARTS_LIST = "PARTS_LIST"
SAFETY = "SAFETY"
MARKETING = "MARKETING"
WASTE = "WASTE"
CONTACT = "CONTACT"
IGNORE = "IGNORE"

_TECH_HEADERS = {
    "muszaki adatok",
    "technical data",
    "technical specification",
    "technical specifications",
    "specification",
    "specifications",
    "adatok",
}
_DECLARATION_HINTS = {
    "declaration",
    "certificate",
    "certificate no",
    "model no",
    "conformity",
    "megfelelosegi nyilatkozat",
}
_PARTS_HINTS = {
    "alkatresz",
    "parts list",
    "spare parts",
    "robbantott abra",
}
_SAFETY_HINTS = {
    "figyelmeztetes",
    "warning",
    "safety",
    "biztonsagi utasitas",
    "vedofelszereles",
}
_MARKETING_HINTS = {
    "termekelony",
    "promocio",
    "ajanlott",
    "application",
    "alkalmazas",
    "felhasznalas",
}
_WASTE_HINTS = {
    "weee",
    "hulladek",
    "ujrahasznositas",
    "recycling",
}
_CONTACT_HINTS = {
    "forgalmazo",
    "importer",
    "manufacturer",
    "service",
    "szerviz",
    "elerhetoseg",
    "weboldal",
    "email",
    "telefon",
}
_UNIT_PATTERN = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(v|hz|w|kw|kg|g|mm|cm|m|l|liter|db|db\(a\)|rpm|ford/?perc|/perc|ah|bar|m/s2|°)\b",
    re.IGNORECASE,
)


def _clean_line(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text).strip()


def _select_page_indexes(total_pages: int, max_pages: int) -> List[int]:
    if total_pages <= 0 or max_pages <= 0:
        return []
    if total_pages <= max_pages:
        return list(range(total_pages))
    if max_pages == 1:
        return [0]

    indexes: List[int] = []

    def add(idx: int) -> None:
        if idx < 0 or idx >= total_pages:
            return
        if idx in indexes:
            return
        if len(indexes) >= max_pages:
            return
        indexes.append(idx)

    anchor_indexes = [
        0,
        1,
        2,
        total_pages - 1,
        int(round((total_pages - 1) * 0.2)),
        int(round((total_pages - 1) * 0.45)),
        int(round((total_pages - 1) * 0.7)),
        int(round((total_pages - 1) * 0.85)),
        total_pages - 2,
    ]
    for idx in anchor_indexes:
        add(idx)

    remaining = max_pages - len(indexes)
    if remaining > 0:
        candidate_pool = [i for i in range(total_pages) if i not in indexes]
        if candidate_pool:
            if remaining >= len(candidate_pool):
                indexes.extend(candidate_pool)
            else:
                step = (len(candidate_pool) - 1) / max(1, remaining - 1)
                for i in range(remaining):
                    idx = candidate_pool[int(round(i * step))]
                    if idx not in indexes:
                        indexes.append(idx)
    return sorted(indexes[:max_pages])


def _mk(raw_name: str, raw_value: str, block_type: str) -> List[FieldRecord]:
    if not is_technical_field(raw_name, raw_value, source_type="pdf"):
        return []

    out: List[FieldRecord] = []
    family = infer_field_family(raw_name, raw_value)
    split = split_compound_value(raw_name, raw_value)
    if split:
        for canonical_key, value in split:
            out.append(
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name=raw_name,
                    raw_value=raw_value,
                    normalized_name=normalize_text(raw_name),
                    normalized_value=normalize_value_for_key(raw_name, value, canonical_key=canonical_key),
                    canonical_key=canonical_key,
                    family=canonical_key,
                    unit=infer_unit(raw_name, value),
                    value_type="compound_split",
                    confidence=0.9,
                    notes=f"pdf_block={block_type.lower()}",
                )
            )
        return out

    canonical_key = family
    out.append(
        FieldRecord(
            source_type="pdf",
            source_label="PDF",
            raw_name=raw_name,
            raw_value=raw_value,
            normalized_name=normalize_text(raw_name),
            normalized_value=normalize_value_for_key(raw_name, raw_value, canonical_key=canonical_key),
            canonical_key=canonical_key,
            family=family,
            unit=infer_unit(raw_name, raw_value),
            value_type=infer_value_type(raw_value),
            confidence=0.86,
            notes=f"pdf_block={block_type.lower()}",
        )
    )
    return out


def _line_score_for_table(line: str) -> int:
    stripped = line.strip()
    if not stripped:
        return 0
    score = 0
    if ":" in stripped:
        score += 1
    if _UNIT_PATTERN.search(stripped):
        score += 2
    if re.search(r"\s{2,}", stripped):
        score += 1
    if re.search(r"[A-Za-zÁ-ű].*\d", stripped):
        score += 1
    return score


def _classify_block(lines: List[str]) -> str:
    normalized_lines = [normalize_text(line) for line in lines if normalize_text(line)]
    if not normalized_lines:
        return IGNORE

    block_text = " ".join(normalized_lines)
    if any(token in block_text for token in _DECLARATION_HINTS):
        return DECLARATION
    if any(token in block_text for token in _PARTS_HINTS):
        return PARTS_LIST
    if any(token in block_text for token in _SAFETY_HINTS):
        return SAFETY
    if any(token in block_text for token in _MARKETING_HINTS):
        return MARKETING
    if any(token in block_text for token in _WASTE_HINTS):
        return WASTE
    if any(token in block_text for token in _CONTACT_HINTS):
        return CONTACT

    header_bonus = 1 if any(header in block_text for header in _TECH_HEADERS) else 0
    table_score = sum(_line_score_for_table(line) for line in lines)
    unit_hits = len([line for line in lines if _UNIT_PATTERN.search(line)])
    if header_bonus + table_score + unit_hits >= 6:
        return TECHNICAL
    if unit_hits >= 2 and table_score >= 3:
        return TECHNICAL
    return IGNORE


def _split_blocks_from_page(page: fitz.Page) -> List[List[str]]:
    blocks: List[List[str]] = []
    raw_blocks = page.get_text("blocks")
    for block in raw_blocks:
        if len(block) < 5:
            continue
        text = str(block[4] or "")
        lines = []
        for line in text.splitlines():
            cleaned = _clean_line(line)
            if cleaned:
                lines.append(cleaned)
        if lines:
            blocks.append(lines)
    return blocks


def _split_pair_by_colon(line: str) -> Optional[Tuple[str, str]]:
    if ":" not in line:
        return None
    left, right = line.split(":", 1)
    left = left.strip(" -\t")
    right = right.strip(" -\t")
    if not left or not right:
        return None
    if len(left) > 90 or len(right) > 220:
        return None
    if re.match(r"^\d", left):
        return None
    return left, right


def _split_pair_by_columns(line: str) -> Optional[Tuple[str, str]]:
    compact = re.sub(r"\s+", " ", line.strip())
    if not compact:
        return None

    two_col = re.match(r"^(.{2,90}?)\s{2,}(.{1,220})$", line.strip())
    if two_col:
        left = two_col.group(1).strip(" -\t")
        right = two_col.group(2).strip(" -\t")
        if left and right and _looks_like_key_line(left) and _looks_like_value_line(right):
            return left, right

    unit_split = re.match(
        r"^(.{2,90}?)\s+(-?\d[\d.,/xX+\- ]*\s*(?:v|hz|w|kw|kg|g|mm|cm|l|liter|db|db\(a\)|rpm|ford/?perc|/perc|ah|bar|m/s2|°).*)$",
        compact,
        re.IGNORECASE,
    )
    if unit_split:
        left = unit_split.group(1).strip(" -\t")
        right = unit_split.group(2).strip(" -\t")
        if left and right and len(left) <= 90 and len(right) <= 220 and _looks_like_key_line(left):
            return left, right

    return None


def _extract_pairs_from_line(line: str) -> List[Tuple[str, str]]:
    pair = _split_pair_by_colon(line)
    if pair:
        return [pair]
    pair = _split_pair_by_columns(line)
    if pair:
        return [pair]
    return []


def _extract_inferred_pairs_from_value_line(line: str) -> List[Tuple[str, str]]:
    compact = line.strip()
    if not compact:
        return []

    power = re.search(r"(\d+(?:[.,]\d+)?)\s*(kw|w)\b", compact, re.IGNORECASE)
    rpm = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:ford/?perc|rpm)\b", compact, re.IGNORECASE)
    if power and rpm:
        power_value = f"{power.group(1)} {power.group(2)}"
        rpm_value = f"{rpm.group(1)} ford/perc"
        return [("Teljesítmény", power_value), ("Fordulatszám", rpm_value)]

    return []


def _looks_like_value_line(text: str) -> bool:
    compact = text.strip()
    if not compact:
        return False
    if len(compact) > 120:
        return False
    if re.search(r"^\s*[<>~±+-]?\s*\d", compact):
        return True
    if re.search(
        r"\b\d+(?:[.,]\d+)?\s*(v|hz|w|kw|kg|g|mm|cm|m|l|liter|db|rpm|ford/?perc|ah|bar|m/s2|nm|%)\b",
        normalize_text(compact),
    ):
        return True
    if re.search(r"\b(igen|nem|yes|no)\b", normalize_text(compact)):
        return True
    return False


def _looks_like_key_line(text: str) -> bool:
    compact = text.strip()
    if not compact:
        return False
    if len(compact) > 100:
        return False
    if re.match(r"^\d", compact):
        return False
    if re.search(r"\d", compact):
        return False
    normalized = normalize_text(compact)
    if not normalized:
        return False
    if normalized in _TECH_HEADERS:
        return False
    words = normalized.split()
    if len(words) > 10:
        return False
    return bool(re.search(r"[a-z]", normalized))


def _extract_pairs_from_neighbor_lines(lines: List[str]) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    used_indexes: set[int] = set()
    for idx in range(len(lines) - 1):
        if idx in used_indexes or idx + 1 in used_indexes:
            continue
        left = lines[idx].strip()
        right = lines[idx + 1].strip()
        if not _looks_like_key_line(left):
            continue
        if not _looks_like_value_line(right):
            continue
        if _extract_pairs_from_line(left):
            continue
        pairs.append((left, right))
        used_indexes.add(idx)
        used_indexes.add(idx + 1)
    return pairs


def _count_candidate_pairs(lines: List[str]) -> int:
    pairs: set[Tuple[str, str]] = set()
    for line in lines:
        pairs.update(_extract_pairs_from_line(line))
        pairs.update(_extract_inferred_pairs_from_value_line(line))
    pairs.update(_extract_pairs_from_neighbor_lines(lines))
    return len(pairs)


def _technical_block_score(lines: List[str]) -> int:
    normalized_lines = [normalize_text(line) for line in lines if normalize_text(line)]
    if not normalized_lines:
        return 0

    block_text = " ".join(normalized_lines)
    if any(token in block_text for token in _DECLARATION_HINTS | _PARTS_HINTS | _SAFETY_HINTS | _MARKETING_HINTS | _WASTE_HINTS | _CONTACT_HINTS):
        return 0

    block_type = _classify_block(lines)
    header_bonus = 4 if any(header in block_text for header in _TECH_HEADERS) else 0
    table_score = sum(_line_score_for_table(line) for line in lines)
    unit_hits = len([line for line in lines if _UNIT_PATTERN.search(line)])
    pair_hits = _count_candidate_pairs(lines)

    score = table_score + (unit_hits * 2) + (pair_hits * 4) + header_bonus
    if block_type == TECHNICAL:
        score += 6
    if pair_hits >= 2:
        score += 3
    if unit_hits >= 3:
        score += 2
    return score


def select_pdf_page_indexes(doc: fitz.Document, max_pages: int) -> List[int]:
    total_pages = len(doc)
    fallback_indexes = _select_page_indexes(total_pages=total_pages, max_pages=max_pages)
    if total_pages <= max_pages or max_pages <= 0:
        return fallback_indexes

    scored_pages: List[Tuple[int, int]] = []
    for page_index in range(total_pages):
        blocks = _split_blocks_from_page(doc[page_index])
        page_score = sum(_technical_block_score(lines) for lines in blocks)
        scored_pages.append((page_index, page_score))

    prioritized = [
        page_index
        for page_index, score in sorted(scored_pages, key=lambda item: (-item[1], item[0]))
        if score > 0
    ]

    indexes: List[int] = []
    for page_index in prioritized + fallback_indexes:
        if page_index in indexes:
            continue
        indexes.append(page_index)
        if len(indexes) >= max_pages:
            break
    return sorted(indexes[:max_pages])


def extract_pdf_text_fields(pdf_bytes: bytes, max_pages: int = 6) -> List[FieldRecord]:
    fields: List[FieldRecord] = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        selected_pages = select_pdf_page_indexes(doc, max_pages=max_pages)
        for page_index in selected_pages:
            page = doc[page_index]
            blocks = _split_blocks_from_page(page)
            for lines in blocks:
                block_type = _classify_block(lines)
                if block_type != TECHNICAL:
                    continue
                for line in lines:
                    for left, right in _extract_pairs_from_line(line):
                        fields.extend(_mk(left, right, block_type=block_type))
                    for left, right in _extract_inferred_pairs_from_value_line(line):
                        fields.extend(_mk(left, right, block_type=block_type))
                for left, right in _extract_pairs_from_neighbor_lines(lines):
                    fields.extend(_mk(left, right, block_type=block_type))

    uniq: List[FieldRecord] = []
    seen = set()
    for field in fields:
        key = (field.canonical_key or field.normalized_name, field.normalized_value)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(field)
    return uniq
