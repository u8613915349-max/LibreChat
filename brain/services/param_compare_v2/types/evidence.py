from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class RawClaim:
    source: str
    product_id: str
    raw_label: str
    raw_value: str
    page: Optional[int] = None
    sheet: Optional[str] = None
    row_index: Optional[int] = None
    context: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedClaim:
    source: str
    product_id: str
    raw_label: str
    raw_value: str
    canonical_family: Optional[str]
    normalized_value: Optional[str]
    numeric_value: Optional[float]
    unit: Optional[str]
    confidence: float
    structured_value: Optional[dict[str, Any]] = None
    ignored: bool = False
    review_needed: bool = False
    reason: Optional[str] = None
    context: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class SourceCoverage:
    source: str
    has_evidence: bool = False
    quality: str = "none"
    score: float = 0.0
    review_needed: bool = False
    note: Optional[str] = None


@dataclass
class EvidenceBucket:
    product_id: str
    canonical_family: str
    claims: list[NormalizedClaim] = field(default_factory=list)
    claims_by_source: dict[str, list[NormalizedClaim]] = field(default_factory=dict)
    selected_claim_by_source: dict[str, NormalizedClaim] = field(default_factory=dict)
    coverage_by_source: dict[str, SourceCoverage] = field(default_factory=dict)
    selection_reason_by_source: dict[str, str] = field(default_factory=dict)
    merge_notes: list[str] = field(default_factory=list)
    source_claim_counts: dict[str, int] = field(default_factory=dict)
