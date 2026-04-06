from __future__ import annotations

import base64
import json
import os
import re
from typing import List

import fitz
from openai import OpenAI

from ..models import FieldRecord
from .pdf_text_extractor import select_pdf_page_indexes
from ..matcher.canonicalizer import infer_unit, infer_value_type, normalize_text, normalize_value_for_key, split_compound_value
from ..matcher.field_semantics import infer_field_family, is_technical_field


PROMPT = (
    "You are extracting product specification fields from a manual page image. "
    "Return a JSON array only. Each item must have keys: raw_name, raw_value. "
    "Keep only technical parameters and ignore declaration/certificate/importer/recycling/safety/parts list text. "
    "Prefer parameter-value pairs from tables."
)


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

    for idx in range(min(3, total_pages)):
        add(idx)

    anchor_indexes = [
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


def extract_pdf_image_fields(pdf_bytes: bytes, max_pages: int = 4) -> List[FieldRecord]:
    if os.getenv("PARAM_COMPARE_ENABLE_VISION", "1") != "1":
        return []

    client = OpenAI()
    model = os.getenv("PARAM_COMPARE_VISION_MODEL", "gpt-5.4")
    fields: List[FieldRecord] = []

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        selected_pages = select_pdf_page_indexes(doc, max_pages=max_pages)
        for page_index in selected_pages:
            pix = doc[page_index].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            png_bytes = pix.tobytes("png")
            b64 = base64.b64encode(png_bytes).decode("ascii")
            resp = client.responses.create(
                model=model,
                input=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": PROMPT},
                            {"type": "input_image", "image_url": f"data:image/png;base64,{b64}"},
                        ],
                    }
                ],
            )
            text = getattr(resp, "output_text", "") or ""
            match = re.search(r"\[.*\]", text, re.S)
            payload = json.loads(match.group(0) if match else text)

            for item in payload:
                raw_name = str(item.get("raw_name", "")).strip()
                raw_value = str(item.get("raw_value", "")).strip()
                if not raw_name or not raw_value:
                    continue
                if not is_technical_field(raw_name, raw_value, source_type="pdf"):
                    continue

                family = infer_field_family(raw_name, raw_value)
                split = split_compound_value(raw_name, raw_value)
                if split:
                    for canonical_key, value in split:
                        fields.append(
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
                                confidence=0.8,
                                notes="vision_fallback",
                            )
                        )
                    continue

                canonical_key = family
                fields.append(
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
                        confidence=0.76,
                        notes="vision_fallback",
                    )
                )

    uniq = []
    seen = set()
    for f in fields:
        key = (f.canonical_key or f.normalized_name, f.normalized_value)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    return uniq
