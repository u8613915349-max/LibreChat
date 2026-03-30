from __future__ import annotations

from typing import List

from services.param_compare.models import ProductRow

from .base import make_claim


def extract_excel_claims(product: ProductRow) -> List:
    claims = []
    headers = product.profile.get("headers", {})
    skip_headers = {"sku", "cikkszam", "product_name", "termeknev", "brand", "marka"}

    for col_letter, raw_value in product.row_values.items():
        if raw_value in (None, ""):
            continue

        raw_label = str(headers.get(col_letter) or col_letter).strip()
        if raw_label.lower() in skip_headers:
            continue

        claims.append(
            make_claim(
                "excel",
                product.sku,
                raw_label,
                raw_value,
                sheet=product.sheet_name,
                row_index=product.row_index,
                context=f"column={col_letter}",
                extra={"column": col_letter},
            )
        )
    return claims
