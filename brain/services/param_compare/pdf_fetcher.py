from __future__ import annotations

import os
from typing import List, Tuple

import httpx

from .extractors.pdf_text_extractor import extract_pdf_text_fields
from .extractors.pdf_image_extractor import extract_pdf_image_fields
from .models import FieldRecord


class PDFFetcher:
    def __init__(self) -> None:
        self.timeout = float(os.getenv("PARAM_COMPARE_HTTP_TIMEOUT_S", "30"))
        self.max_pages = int(os.getenv("PARAM_COMPARE_MAX_PDF_PAGES", "6"))
        self.max_vision_pages = int(os.getenv("PARAM_COMPARE_MAX_PDF_VISION_PAGES", str(self.max_pages)))
        self.vision_merge_min_keys = int(os.getenv("PARAM_COMPARE_VISION_MERGE_MIN_KEYS", "8"))

    def fetch_bytes(self, url: str) -> bytes:
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            r = client.get(url)
            r.raise_for_status()
            return r.content

    def extract_fields(self, url: str) -> Tuple[List[FieldRecord], str]:
        pdf_bytes = self.fetch_bytes(url)
        text_fields = extract_pdf_text_fields(pdf_bytes, max_pages=self.max_pages)
        text_keys = {f.canonical_key or f.normalized_name for f in text_fields}
        if len(text_fields) >= 8 and len(text_keys) >= self.vision_merge_min_keys:
            return text_fields, "text"

        image_fields = extract_pdf_image_fields(
            pdf_bytes,
            max_pages=min(self.max_pages, self.max_vision_pages),
        )
        if len(text_fields) >= 8 and not image_fields:
            return text_fields, "text"
        if not image_fields:
            return text_fields, "text_insufficient"

        combined: List[FieldRecord] = []
        seen = set()
        for field in text_fields + image_fields:
            key = (field.canonical_key or field.normalized_name, field.normalized_value)
            if key in seen:
                continue
            seen.add(key)
            combined.append(field)
        if text_fields and image_fields:
            return combined, "text+vision"
        return image_fields, "vision"
