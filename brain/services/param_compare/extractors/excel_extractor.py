from __future__ import annotations

from typing import List

from ..models import FieldRecord, ProductRow
from ..matcher.canonicalizer import infer_unit, infer_value_type, normalize_text, normalize_value_for_key, split_compound_value
from ..matcher.field_semantics import classify_column, infer_field_family, is_technical_field


def extract_excel_fields(product: ProductRow) -> List[FieldRecord]:
    fields: List[FieldRecord] = []
    row_values = product.row_values

    headers = product.profile.get("headers", {})
    for col_letter, raw_value in row_values.items():
        if raw_value in (None, ""):
            continue

        raw_name = headers.get(col_letter) or col_letter
        column_type = classify_column(raw_name)
        if column_type != "TECHNICAL":
            continue
        if not is_technical_field(raw_name, raw_value, source_type="excel"):
            continue

        family = infer_field_family(raw_name, raw_value)
        split = split_compound_value(raw_name, raw_value)
        if split:
            for canonical_key, value in split:
                fields.append(
                    FieldRecord(
                        source_type="excel",
                        source_label="Excel",
                        raw_name=raw_name,
                        raw_value=str(raw_value),
                        normalized_name=normalize_text(raw_name),
                        normalized_value=normalize_value_for_key(raw_name, value, canonical_key=canonical_key),
                        canonical_key=canonical_key,
                        family=canonical_key,
                        unit=infer_unit(raw_name, value),
                        value_type="compound_split",
                        confidence=0.995,
                    )
                )
            continue

        canonical_key = family
        fields.append(
            FieldRecord(
                source_type="excel",
                source_label="Excel",
                raw_name=raw_name,
                raw_value=str(raw_value),
                normalized_name=normalize_text(raw_name),
                normalized_value=normalize_value_for_key(raw_name, raw_value, canonical_key=canonical_key),
                canonical_key=canonical_key,
                family=family,
                unit=infer_unit(raw_name, raw_value),
                value_type=infer_value_type(raw_value),
                confidence=0.99,
            )
        )
    return fields
