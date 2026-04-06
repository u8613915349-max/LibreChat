from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from services.param_compare.models import ProductRow

from .comparison.status_engine import compare_bucket
from .extractors.excel_extractor import extract_excel_claims
from .extractors.pdf_extractor import extract_pdf_claims
from .extractors.web_extractor import extract_web_claims
from .matching.evidence_merger import merge_evidence
from .normalization.value_normalizer import normalize_claim
from .splitters import split_combined_claims
from .types.comparison import ComparisonRow
from .types.evidence import RawClaim


def _serialize_raw_claim(claim: RawClaim) -> Dict[str, Any]:
    return {
        "source": claim.source,
        "label": claim.raw_label,
        "value": claim.raw_value,
        "context": claim.context,
        "page": claim.page,
    }


def _serialize_normalized_claim(claim) -> Dict[str, Any]:
    return {
        "source": claim.source,
        "label": claim.raw_label,
        "value": claim.raw_value,
        "canonical_family": claim.canonical_family,
        "normalized_value": claim.normalized_value,
        "numeric_value": claim.numeric_value,
        "unit": claim.unit,
        "structured_value": claim.structured_value,
        "confidence": claim.confidence,
        "review_needed": claim.review_needed,
        "reason": claim.reason,
    }


def _family_allowed(family: str | None, trace_families: Set[str] | None) -> bool:
    if trace_families is None:
        return True
    if family is None:
        return False
    return family in trace_families


def run_pipeline(
    product: ProductRow,
    web_html: Optional[str] = None,
    pdf_bytes: Optional[bytes] = None,
    trace: Dict[str, Any] | None = None,
    trace_families: Set[str] | None = None,
) -> List[ComparisonRow]:
    raw_claims: List[RawClaim] = []
    source_notes: Dict[str, str] = {}
    raw_claims.extend(extract_excel_claims(product))
    raw_claims.extend(extract_web_claims(product.sku, web_html) if web_html else [])
    pdf_diagnostics: Dict[str, Any] = {}
    raw_claims.extend(extract_pdf_claims(product.sku, pdf_bytes, diagnostics=pdf_diagnostics) if pdf_bytes else [])
    if pdf_diagnostics.get("reason"):
        source_notes["pdf"] = str(pdf_diagnostics["reason"])
    if trace is not None:
        trace["product_id"] = str(product.sku)
        trace["raw_claims"] = [_serialize_raw_claim(claim) for claim in raw_claims]
        if pdf_diagnostics:
            trace["pdf_diagnostics"] = dict(pdf_diagnostics)

    split_claims: List[RawClaim] = []
    for claim in raw_claims:
        split_claims.extend(split_combined_claims(claim))
    if trace is not None:
        trace["split_claims"] = [_serialize_raw_claim(claim) for claim in split_claims]

    normalized_claims = [normalize_claim(claim) for claim in split_claims]
    if trace is not None:
        trace["normalized_claims"] = [
            _serialize_normalized_claim(claim)
            for claim in normalized_claims
            if _family_allowed(claim.canonical_family, trace_families)
        ]
    filtered_claims = [claim for claim in normalized_claims if not claim.ignored]
    if trace is not None:
        trace["filtered_claims"] = [
            _serialize_normalized_claim(claim)
            for claim in filtered_claims
            if _family_allowed(claim.canonical_family, trace_families)
        ]
    source_claim_counts = {
        "excel": sum(1 for claim in filtered_claims if claim.source == "excel"),
        "web": sum(1 for claim in filtered_claims if claim.source == "web"),
        "pdf": sum(1 for claim in filtered_claims if claim.source == "pdf"),
    }
    if trace is not None:
        trace["source_claim_counts"] = dict(source_claim_counts)
    buckets = merge_evidence(filtered_claims, source_claim_counts=source_claim_counts, source_notes=source_notes)
    if trace is not None:
        trace["buckets"] = [
            {
                "canonical_family": bucket.canonical_family,
                "claims_by_source": {source: len(source_claims) for source, source_claims in bucket.claims_by_source.items()},
                "selected_claim_by_source": {
                    source: _serialize_normalized_claim(claim)
                    for source, claim in bucket.selected_claim_by_source.items()
                },
                "coverage_by_source": {
                    source: {
                        "has_evidence": coverage.has_evidence,
                        "quality": coverage.quality,
                        "score": coverage.score,
                        "review_needed": coverage.review_needed,
                        "note": coverage.note,
                    }
                    for source, coverage in bucket.coverage_by_source.items()
                },
                "merge_notes": list(bucket.merge_notes),
            }
            for bucket in buckets
            if _family_allowed(bucket.canonical_family, trace_families)
        ]

    rows = [compare_bucket(bucket) for bucket in buckets]
    if trace is not None:
        trace["rows"] = [
            {
                "canonical_family": row.canonical_family,
                "display_name": row.display_name,
                "excel_label": row.excel_label,
                "excel_value": row.excel_value,
                "web_label": row.web_label,
                "web_value": row.web_value,
                "pdf_label": row.pdf_label,
                "pdf_value": row.pdf_value,
                "status": row.status,
                "note": row.note,
            }
            for row in rows
            if _family_allowed(row.canonical_family, trace_families)
        ]
    return rows
