from __future__ import annotations

from difflib import SequenceMatcher
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple

from .models import ProductRow


def _clean_header(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _build_headers(ws, header_row: int, data_start_row: int) -> Dict[str, str]:
    headers: Dict[str, str] = {}
    max_col = ws.max_column or 0

    row1 = {get_column_letter(c): _clean_header(ws.cell(header_row, c).value) for c in range(1, max_col + 1)}
    row2_index = header_row + 1
    row2_enabled = row2_index < data_start_row
    row2 = {
        get_column_letter(c): _clean_header(ws.cell(row2_index, c).value) if row2_enabled else ""
        for c in range(1, max_col + 1)
    }

    current_parent = ""
    for c in range(1, max_col + 1):
        letter = get_column_letter(c)
        h1 = row1[letter]
        h2 = row2[letter]

        if h1:
            current_parent = h1

        effective_parent = h1 or (current_parent if h2 else "")

        if effective_parent and h2:
            headers[letter] = f"{effective_parent} {h2}".strip()
        elif effective_parent:
            headers[letter] = effective_parent
        elif h2:
            headers[letter] = h2
        else:
            headers[letter] = letter

    return headers


def _normalize_label(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.strip().lower())
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_only)
    return re.sub(r"\s+", " ", cleaned).strip()


def _find_header_column(headers: Dict[str, str], target_labels: List[str]) -> Optional[str]:
    normalized_targets = {_normalize_label(label) for label in target_labels if label}
    if not normalized_targets:
        return None

    for column_letter, header in headers.items():
        normalized_header = _normalize_label(header)
        if normalized_header in normalized_targets:
            return column_letter

    return None


def _resolve_link_columns(profile: Dict[str, Any], headers: Dict[str, str]) -> tuple[Optional[str], Optional[str]]:
    detected_web_col = _find_header_column(
        headers,
        ["Weboldal adat", "Web adat", "Termekoldal", "Termékoldal"],
    )
    detected_pdf_col = _find_header_column(
        headers,
        ["Weboldal használati", "Weboldal hasznalati", "Használati útmutató", "Hasznalati utmutato"],
    )

    configured_web_col = profile.get("web_col")
    configured_pdf_col = profile.get("pdf_col")

    resolved_web_col = detected_web_col or (str(configured_web_col) if configured_web_col else None)
    resolved_pdf_col = detected_pdf_col or (str(configured_pdf_col) if configured_pdf_col else None)
    return resolved_web_col, resolved_pdf_col


def _cell_link_target(cell: Any) -> Optional[str]:
    hyperlink = getattr(cell, "hyperlink", None)
    target = getattr(hyperlink, "target", None)
    if isinstance(target, str) and target.strip():
        return target.strip()

    value = getattr(cell, "value", None)
    if isinstance(value, str) and value.strip().startswith(("http://", "https://")):
        return value.strip()
    return None


def _normalize_resource_links(
    web_url: Optional[str],
    pdf_url: Optional[str],
    web_value: Any,
    pdf_value: Any,
) -> tuple[Optional[str], Optional[str]]:
    resolved_web_url = web_url
    resolved_pdf_url = pdf_url

    if (
        isinstance(resolved_web_url, str)
        and resolved_web_url.lower().endswith(".pdf")
        and not resolved_pdf_url
    ):
        resolved_pdf_url = resolved_web_url
        resolved_web_url = None

    if not resolved_pdf_url and isinstance(pdf_value, str) and pdf_value.strip().startswith(("http://", "https://")):
        resolved_pdf_url = pdf_value.strip()

    if not resolved_web_url and isinstance(web_value, str) and web_value.strip().startswith(("http://", "https://")):
        resolved_web_url = web_value.strip()

    return resolved_web_url, resolved_pdf_url


class _GridHyperlink:
    def __init__(self, target: str | None) -> None:
        self.target = target


class _GridCell:
    def __init__(self, value: Any, hyperlink: str | None = None) -> None:
        self.value = value
        self.hyperlink = _GridHyperlink(hyperlink) if hyperlink else None


class _GridWorksheet:
    def __init__(self, title: str, rows: List[List[Dict[str, Any]]]) -> None:
        self.title = title
        self._rows = rows
        self.max_row = len(rows)
        self.max_column = max((len(row) for row in rows), default=0)

    def cell(self, row: int, column: int) -> _GridCell:
        if row <= 0 or column <= 0:
            return _GridCell(None)
        if row > len(self._rows):
            return _GridCell(None)

        row_values = self._rows[row - 1]
        if column > len(row_values):
            return _GridCell(None)

        payload = row_values[column - 1] or {}
        return _GridCell(payload.get("value"), payload.get("hyperlink"))

    def __getitem__(self, ref: str) -> _GridCell:
        row, column = coordinate_to_tuple(ref)
        return self.cell(row, column)


class _GridWorkbook:
    def __init__(self, sheets: List[Dict[str, Any]]) -> None:
        self._worksheets = {
            str(sheet.get("title") or ""): _GridWorksheet(str(sheet.get("title") or ""), sheet.get("rows") or [])
            for sheet in sheets
            if sheet.get("title")
        }
        self.sheetnames = list(self._worksheets.keys())

    def __getitem__(self, sheet_name: str) -> _GridWorksheet:
        return self._worksheets[sheet_name]


def _best_fuzzy_sheet_key(normalized_sheet_keys: List[str], target: str) -> str | None:
    if len(target) < 5:
        return None

    target_first_token = target.split(" ")[0]
    scored_candidates: List[tuple[float, float, str]] = []

    for key in normalized_sheet_keys:
        length_delta = abs(len(key) - len(target))
        if length_delta > max(3, len(target) // 3):
            continue

        raw_score = SequenceMatcher(None, target, key).ratio()
        if raw_score < 0.72:
            continue

        key_first_token = key.split(" ")[0]
        sort_score = raw_score + (0.03 if target_first_token and target_first_token == key_first_token else 0.0)
        scored_candidates.append((sort_score, raw_score, key))

    if not scored_candidates:
        return None

    scored_candidates.sort(reverse=True)
    best_sort_score, best_raw_score, best_key = scored_candidates[0]
    next_best_sort_score = scored_candidates[1][0] if len(scored_candidates) > 1 else 0.0

    if best_raw_score < 0.84:
        return None
    if next_best_sort_score and best_sort_score - next_best_sort_score < 0.04:
        return None

    return best_key


def _resolve_sheet_targets(sheet_names: List[str], selected_items: List[str]) -> List[str]:
    normalized_to_sheets: Dict[str, List[str]] = {}
    for sheet_name in sheet_names:
        key = _normalize_label(sheet_name)
        if not key:
            continue
        normalized_to_sheets.setdefault(key, []).append(sheet_name)

    resolved: List[str] = []
    seen = set()

    def append_unique(items: List[str]) -> None:
        for item in items:
            if item in seen:
                continue
            seen.add(item)
            resolved.append(item)

    for raw_item in selected_items:
        target = _normalize_label(str(raw_item))
        if not target:
            continue

        direct = normalized_to_sheets.get(target)
        if direct:
            append_unique(direct)
            continue

        partial_keys = [k for k in normalized_to_sheets if target in k or k in target]
        if len(partial_keys) == 1:
            append_unique(normalized_to_sheets[partial_keys[0]])
            continue

        if len(partial_keys) > 1:
            token_target = target.split(" ")[0]
            token_candidates = [k for k in partial_keys if token_target and token_target == k.split(" ")[0]]
            if len(token_candidates) == 1:
                append_unique(normalized_to_sheets[token_candidates[0]])
                continue

        fuzzy_key = _best_fuzzy_sheet_key(list(normalized_to_sheets.keys()), target)
        if fuzzy_key:
            append_unique(normalized_to_sheets[fuzzy_key])

    return resolved


class WorkbookReader:
    def __init__(self, profiles_path: str) -> None:
        self.profiles_path = Path(profiles_path)
        self.profiles: Dict[str, Dict] = json.loads(self.profiles_path.read_text(encoding="utf-8"))

    def profile_sheet_names(self) -> List[str]:
        return list(self.profiles.keys())

    def resolve_sheet_targets(self, sheet_names: List[str], selected_items: List[str]) -> List[str]:
        return _resolve_sheet_targets(sheet_names, selected_items)

    def iter_products(self, input_path: str, selection_mode: str, selected_items: List[str]) -> List[ProductRow]:
        wb = openpyxl.load_workbook(input_path, data_only=False)
        return self._iter_products_from_workbook(wb, selection_mode, selected_items)

    def iter_products_from_sheet_payloads(
        self,
        sheets: List[Dict[str, Any]],
        selection_mode: str,
        selected_items: List[str],
    ) -> List[ProductRow]:
        workbook = _GridWorkbook(sheets)
        return self._iter_products_from_workbook(workbook, selection_mode, selected_items)

    def _iter_products_from_workbook(self, wb: Any, selection_mode: str, selected_items: List[str]) -> List[ProductRow]:
        products: List[ProductRow] = []
        selected_items_norm = [str(x).strip() for x in selected_items]
        selected_sheet_targets = _resolve_sheet_targets(wb.sheetnames, selected_items_norm) if selection_mode == "sheet" else []
        selected_sheet_set = set(selected_sheet_targets)

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            profile = self.profiles.get(sheet_name) or {}
            is_explicit_sheet_selection = selection_mode == "sheet" and sheet_name in selected_sheet_set
            if profile.get("skip") and not is_explicit_sheet_selection:
                continue

            header_row = int(profile.get("header_row", 1))
            data_start_row = int(profile.get("data_start_row", 3))
            headers = _build_headers(ws, header_row, data_start_row)
            profile = {**profile, "headers": headers}

            sku_col = profile.get("sku_col", "A")
            brand_col = profile.get("brand_col", "B")
            name_col = profile.get("name_col", "C")
            web_col, pdf_col = _resolve_link_columns(profile, headers)

            for row_idx in range(data_start_row, ws.max_row + 1):
                sku_cell = ws[f"{sku_col}{row_idx}"]
                name_cell = ws[f"{name_col}{row_idx}"]
                web_cell = ws[f"{web_col}{row_idx}"] if web_col else None
                pdf_cell = ws[f"{pdf_col}{row_idx}"] if pdf_col else None

                sku = sku_cell.value
                name = name_cell.value
                if sku in (None, "") or name in (None, ""):
                    continue

                sku_str = str(int(sku)) if isinstance(sku, float) and sku.is_integer() else str(sku)
                web_url = _cell_link_target(web_cell) if web_cell else None
                pdf_url = _cell_link_target(pdf_cell) if pdf_cell else None
                web_url, pdf_url = _normalize_resource_links(
                    web_url=web_url,
                    pdf_url=pdf_url,
                    web_value=web_cell.value if web_cell else None,
                    pdf_value=pdf_cell.value if pdf_cell else None,
                )

                if selection_mode == "sku" and sku_str not in selected_items_norm:
                    continue
                if selection_mode == "sku_list" and sku_str not in selected_items_norm:
                    continue
                if selection_mode == "sheet" and sheet_name not in selected_sheet_set:
                    continue

                row_values = {}
                for c in range(1, ws.max_column + 1):
                    row_values[get_column_letter(c)] = ws.cell(row_idx, c).value

                products.append(ProductRow(
                    sheet_name=sheet_name,
                    row_index=row_idx,
                    sku=sku_str,
                    brand=str(ws[f"{brand_col}{row_idx}"].value) if brand_col and ws[f"{brand_col}{row_idx}"].value is not None else None,
                    product_name=str(name),
                    web_url=web_url,
                    pdf_url=pdf_url,
                    profile=profile,
                    row_values=row_values,
                ))
        return products
