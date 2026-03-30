from __future__ import annotations

from typing import Any

from ..types.evidence import RawClaim


def make_claim(
    source: str,
    product_id: str,
    raw_label: str,
    raw_value: Any,
    *,
    page: int | None = None,
    sheet: str | None = None,
    row_index: int | None = None,
    context: str | None = None,
    extra: dict[str, Any] | None = None,
) -> RawClaim:
    return RawClaim(
        source=source,
        product_id=product_id,
        raw_label=str(raw_label or "").strip(),
        raw_value=str(raw_value or "").strip(),
        page=page,
        sheet=sheet,
        row_index=row_index,
        context=context,
        extra=extra or {},
    )
