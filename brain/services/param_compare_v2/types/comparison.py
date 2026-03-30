from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class ComparisonRow:
    product_id: str
    canonical_family: str
    display_name: str
    sku: Optional[str] = None
    product_name: Optional[str] = None
    excel_label: Optional[str] = None
    excel_value: Optional[str] = None
    web_label: Optional[str] = None
    web_value: Optional[str] = None
    pdf_label: Optional[str] = None
    pdf_value: Optional[str] = None
    status: str = "REVIEW"
    confidence: float = 0.0
    note: Optional[str] = None
    review_action: str = "none"
