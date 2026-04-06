from __future__ import annotations

import re
from typing import Any, Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


SHEET_NAME = "Osszehasonlitas"

BLOCK_TITLE_FILL = PatternFill(fill_type="solid", fgColor="1F4E78")
BLOCK_TITLE_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill(fill_type="solid", fgColor="2F75B5")
HEADER_FONT = Font(bold=True, color="FFFFFF")
THIN_BORDER = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)

STATUS_DISPLAY = {
    "MATCH": "Egyezik",
    "MISMATCH": "Elteres",
    "MISSING_IN_EXCEL": "Hianyzik az Excelbol",
    "MISSING_IN_WEB": "Hianyzik a webrol",
    "MISSING_IN_PDF": "Hianyzik a PDF-bol",
    "USER_CONFIRMED_NO_MATCH": "Kezileg elutasitott par",
    "USER_CONFIRMED_MATCH": "Kezileg jovahagyott par",
}

STATUS_FILL = {
    "MATCH": PatternFill(fill_type="solid", fgColor="E2F0D9"),
    "MISMATCH": PatternFill(fill_type="solid", fgColor="F4CCCC"),
    "MISSING_IN_EXCEL": PatternFill(fill_type="solid", fgColor="FFF2CC"),
    "MISSING_IN_WEB": PatternFill(fill_type="solid", fgColor="FFF2CC"),
    "MISSING_IN_PDF": PatternFill(fill_type="solid", fgColor="FFF2CC"),
    "USER_CONFIRMED_NO_MATCH": PatternFill(fill_type="solid", fgColor="F4CCCC"),
    "USER_CONFIRMED_MATCH": PatternFill(fill_type="solid", fgColor="E2F0D9"),
}

DATA_HEADERS = [
    "excel_mezo",
    "excel_ertek",
    "web_mezo",
    "web_ertek",
    "pdf_mezo",
    "pdf_ertek",
    "status",
]


_ILLEGAL_XLSX_CHARS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")


def _safe_excel_value(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, str):
        return _ILLEGAL_XLSX_CHARS.sub("", value)
    return value


def _status_text(status: str) -> str:
    return STATUS_DISPLAY.get(status, status)


def _status_fill(status: str) -> PatternFill:
    return STATUS_FILL.get(status, PatternFill(fill_type="solid", fgColor="FFFFFF"))


def _auto_width(ws, min_width: int = 12, max_width: int = 42) -> None:
    for col_idx, col_cells in enumerate(ws.columns, start=1):
        letter = get_column_letter(col_idx)
        max_len = max(len(str(cell.value or "")) for cell in col_cells)
        ws.column_dimensions[letter].width = min(max(max_len + 2, min_width), max_width)


def _write_block_title(ws, row_idx: int, sku: str, product_name: str) -> None:
    product_type = sku
    if product_name:
        product_type = str(product_name).split(" ", 1)[0] or sku

    ws.cell(row=row_idx, column=1, value=_safe_excel_value("Cikkszam"))
    ws.cell(row=row_idx, column=2, value=_safe_excel_value(sku))
    ws.cell(row=row_idx, column=3, value=_safe_excel_value("Tipus"))
    ws.cell(row=row_idx, column=4, value=_safe_excel_value(product_type))
    ws.cell(row=row_idx, column=5, value=_safe_excel_value("Megnevezes"))
    ws.cell(row=row_idx, column=6, value=_safe_excel_value(product_name))

    for col_idx in range(1, 7):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = BLOCK_TITLE_FILL
        cell.font = BLOCK_TITLE_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = THIN_BORDER

    for col_idx in range(7, len(DATA_HEADERS) + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = BLOCK_TITLE_FILL
        cell.border = THIN_BORDER


def _write_block_header(ws, row_idx: int) -> None:
    for col_idx, header in enumerate(DATA_HEADERS, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=_safe_excel_value(header))
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _group_matches(matches: List[dict]) -> List[Dict[str, Any]]:
    groups: List[Dict[str, Any]] = []
    index_by_key: Dict[str, int] = {}

    for row in matches:
        sku = str(row.get("sku") or "")
        product_name = str(row.get("product_name") or "")
        group_key = f"{sku}|{product_name}"

        if group_key not in index_by_key:
            index_by_key[group_key] = len(groups)
            groups.append({"sku": sku, "product_name": product_name, "rows": []})

        groups[index_by_key[group_key]]["rows"].append(row)

    for group in groups:
        deduped_rows: List[dict] = []
        seen = set()
        for row in group["rows"]:
            signature = (
                row.get("excel_mezo"),
                row.get("excel_ertek"),
                row.get("web_mezo"),
                row.get("web_ertek"),
                row.get("pdf_mezo"),
                row.get("pdf_ertek"),
                row.get("status"),
            )
            if signature in seen:
                continue
            seen.add(signature)
            deduped_rows.append(row)
        group["rows"] = deduped_rows

    return groups


def _write_group(ws, start_row: int, group: Dict[str, Any]) -> int:
    _write_block_title(ws, start_row, group["sku"], group["product_name"])

    header_row = start_row + 1
    _write_block_header(ws, header_row)

    row_idx = header_row + 1
    for row in group["rows"]:
        status = str(row.get("status") or "")
        row_values = [
            row.get("excel_mezo"),
            row.get("excel_ertek"),
            row.get("web_mezo"),
            row.get("web_ertek"),
            row.get("pdf_mezo"),
            row.get("pdf_ertek"),
            _status_text(status),
        ]

        for col_idx, value in enumerate(row_values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=_safe_excel_value(value))
            cell.fill = _status_fill(status)
            cell.border = THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)

        row_idx += 1

    return row_idx + 1


def build_report(output_path: str, matches: List[dict], questions: List[dict], decisions: List[dict], summary: Dict[str, int]) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME

    groups = _group_matches(matches)
    if not groups:
        ws.cell(row=1, column=1, value=_safe_excel_value("Nincs megjelenitheto osszehasonlitasi sor."))
        wb.save(output_path)
        return output_path

    current_row = 1
    for group in groups:
        current_row = _write_group(ws, current_row, group)

    _auto_width(ws, max_width=46)
    wb.save(output_path)
    return output_path
