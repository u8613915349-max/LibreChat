from __future__ import annotations

import re
from typing import List

from bs4 import BeautifulSoup

from ..models import FieldRecord
from ..matcher.canonicalizer import infer_unit, infer_value_type, normalize_text, normalize_value_for_key, split_compound_value
from ..matcher.field_semantics import infer_field_family, is_technical_field


def _mk(raw_name: str, raw_value: str) -> List[FieldRecord]:
    if not is_technical_field(raw_name, raw_value, source_type="web"):
        return []

    out: List[FieldRecord] = []
    family = infer_field_family(raw_name, raw_value)
    split = split_compound_value(raw_name, raw_value)
    if split:
        for canonical_key, value in split:
            out.append(
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name=raw_name,
                    raw_value=raw_value,
                        normalized_name=normalize_text(raw_name),
                        normalized_value=normalize_value_for_key(raw_name, value, canonical_key=canonical_key),
                        canonical_key=canonical_key,
                        family=canonical_key,
                        unit=infer_unit(raw_name, value),
                        value_type="compound_split",
                        confidence=0.9,
                    )
                )
        return out

    canonical_key = family
    out.append(
        FieldRecord(
            source_type="web",
            source_label="Web",
            raw_name=raw_name,
            raw_value=raw_value,
            normalized_name=normalize_text(raw_name),
            normalized_value=normalize_value_for_key(raw_name, raw_value, canonical_key=canonical_key),
            canonical_key=canonical_key,
            family=family,
            unit=infer_unit(raw_name, raw_value),
            value_type=infer_value_type(raw_value),
            confidence=0.86,
        )
    )
    return out


def _split_inline_pair(text: str) -> tuple[str, str] | None:
    compact = re.sub(r"\s+", " ", text.strip())
    if not compact:
        return None

    with_colon = re.match(r"^(.{2,90}?)\s*:\s*(.{1,220})$", compact)
    if with_colon:
        left = with_colon.group(1).strip()
        right = with_colon.group(2).strip()
        if re.match(r"^\d", left):
            return None
        return left, right

    by_unit = re.match(
        r"^(.{2,90}?)\s+(-?\d[\d.,/xX+\- ]*\s*(?:v|hz|w|kw|kg|g|mm|cm|l|liter|db|db\(a\)|rpm|ford/?perc|/perc|ah|bar|m/s2|º|°|fok).*)$",
        compact,
        flags=re.IGNORECASE,
    )
    if by_unit:
        left = by_unit.group(1).strip()
        right = by_unit.group(2).strip()
        if not left or not right or re.match(r"^\d", left):
            return None
        return left, right

    return None


def extract_web_fields(html: str) -> List[FieldRecord]:
    soup = BeautifulSoup(html, "html.parser")
    fields: List[FieldRecord] = []

    for tr in soup.select("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.select("th,td")]
        if len(cells) < 2:
            continue
        if not cells[0] or not cells[1]:
            continue
        if len(cells[0]) > 90 or len(cells[1]) > 220:
            continue
        fields.extend(_mk(cells[0], cells[1]))

    for dt in soup.select("dt"):
        dd = dt.find_next_sibling("dd")
        if not dd:
            continue
        left = dt.get_text(" ", strip=True)
        right = dd.get_text(" ", strip=True)
        if left and right:
            fields.extend(_mk(left, right))

    for tag in soup.select("li,p,span,div"):
        text = tag.get_text(" ", strip=True)
        if not text or len(text) > 140:
            continue
        pair = _split_inline_pair(text)
        if not pair:
            continue
        left, right = pair
        if len(left) > 90 or len(right) > 220:
            continue
        fields.extend(_mk(left, right))

    # fallback: parse short "key: value" lines from flattened document text
    for line in soup.get_text("\n", strip=True).splitlines():
        text = line.strip()
        if not text or len(text) > 140 or ":" not in text:
            continue
        pair = _split_inline_pair(text)
        if not pair:
            continue
        left, right = pair
        if len(left) > 90 or len(right) > 220:
            continue
        fields.extend(_mk(left, right))

    uniq = []
    seen = set()
    for f in fields:
        key = (f.canonical_key or f.normalized_name, f.normalized_value)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    return uniq
