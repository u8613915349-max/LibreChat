from __future__ import annotations

from typing import Dict, Iterable, List

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..types.comparison import ComparisonRow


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
    "EGYEZIK": "Egyezik",
    "ELTERES": "Elteres",
    "HIANYZIK_AZ_EXCELBOL": "Hianyzik az Excelbol",
    "HIANYZIK_A_WEBROL": "Hianyzik a webrol",
    "HIANYZIK_A_PDF_BOL": "Hianyzik a PDF-bol",
    "HIANYZIK_AZ_EXCELBOL_ES_PDF_BOL": "Hianyzik az Excelbol es a PDF-bol",
    "HIANYZIK_AZ_EXCELBOL_ES_WEBROL": "Hianyzik az Excelbol es a webrol",
    "HIANYZIK_A_WEBROL_ES_PDF_BOL": "Hianyzik a webrol es a PDF-bol",
    "HIANYZIK_MAS_FORRASBOL": "Hianyzik mas forrasbol",
    "REVIEW": "Review",
}

STATUS_FILL = {
    "EGYEZIK": PatternFill(fill_type="solid", fgColor="E2F0D9"),
    "ELTERES": PatternFill(fill_type="solid", fgColor="F4CCCC"),
    "REVIEW": PatternFill(fill_type="solid", fgColor="FCE5CD"),
}

MISSING_FILL = PatternFill(fill_type="solid", fgColor="FFF2CC")

DATA_HEADERS = [
    "excel_mezo",
    "excel_ertek",
    "web_mezo",
    "web_ertek",
    "pdf_mezo",
    "pdf_ertek",
    "status",
]


def _sanitize_cell(value: object) -> object:
    if not isinstance(value, str):
        return value
    return ILLEGAL_CHARACTERS_RE.sub("", value)


def _status_text(status: str) -> str:
    return STATUS_DISPLAY.get(status, status)


def _status_fill(status: str) -> PatternFill:
    if status.startswith("HIANYZIK"):
        return MISSING_FILL
    return STATUS_FILL.get(status, PatternFill(fill_type="solid", fgColor="FFFFFF"))


def _auto_width(ws, min_width: int = 12, max_width: int = 46) -> None:
    for col_idx, col_cells in enumerate(ws.columns, start=1):
        letter = get_column_letter(col_idx)
        max_len = max(len(str(cell.value or "")) for cell in col_cells)
        ws.column_dimensions[letter].width = min(max(max_len + 2, min_width), max_width)


def _write_block_title(ws, row_idx: int, sku: str, product_name: str) -> None:
    product_type = sku
    if product_name:
        product_type = str(product_name).split(" ", 1)[0] or sku

    ws.cell(row=row_idx, column=1, value=_sanitize_cell("Cikkszam"))
    ws.cell(row=row_idx, column=2, value=_sanitize_cell(sku))
    ws.cell(row=row_idx, column=3, value=_sanitize_cell("Tipus"))
    ws.cell(row=row_idx, column=4, value=_sanitize_cell(product_type))
    ws.cell(row=row_idx, column=5, value=_sanitize_cell("Megnevezes"))
    ws.cell(row=row_idx, column=6, value=_sanitize_cell(product_name))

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
        cell = ws.cell(row=row_idx, column=col_idx, value=_sanitize_cell(header))
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _group_rows(rows: Iterable[ComparisonRow]) -> List[Dict[str, object]]:
    groups: List[Dict[str, object]] = []
    by_key: Dict[str, int] = {}

    for row in rows:
        sku = str(row.sku or row.product_id or "")
        product_name = str(row.product_name or row.product_id or "")
        key = f"{sku}|{product_name}"
        if key not in by_key:
            by_key[key] = len(groups)
            groups.append({"sku": sku, "product_name": product_name, "rows": []})
        groups[by_key[key]]["rows"].append(row)

    for group in groups:
        deduped: List[ComparisonRow] = []
        seen = set()
        for row in group["rows"]:
            signature = (
                row.canonical_family,
                row.excel_label,
                row.excel_value,
                row.web_label,
                row.web_value,
                row.pdf_label,
                row.pdf_value,
                row.status,
            )
            if signature in seen:
                continue
            seen.add(signature)
            deduped.append(row)
        group["rows"] = deduped

    return groups


def _write_group(ws, start_row: int, group: Dict[str, object]) -> int:
    sku = str(group.get("sku") or "")
    product_name = str(group.get("product_name") or "")
    _write_block_title(ws, start_row, sku, product_name)
    header_row = start_row + 1
    _write_block_header(ws, header_row)

    row_idx = header_row + 1
    for row in group.get("rows", []):
        status = str(row.status or "")
        row_values = [
            row.excel_label or row.display_name,
            row.excel_value,
            row.web_label,
            row.web_value,
            row.pdf_label,
            row.pdf_value,
            _status_text(status),
        ]
        for col_idx, value in enumerate(row_values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=_sanitize_cell(value))
            cell.fill = _status_fill(status)
            cell.border = THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        row_idx += 1

    return row_idx + 1


def write_rows(workbook: Workbook, rows: Iterable[ComparisonRow]) -> None:
    worksheet = workbook.active
    worksheet.title = SHEET_NAME
    groups = _group_rows(rows)
    if not groups:
        worksheet.cell(row=1, column=1, value=_sanitize_cell("Nincs megjelenitheto osszehasonlitasi sor."))
        return

    current_row = 1
    for group in groups:
        current_row = _write_group(worksheet, current_row, group)
    _auto_width(worksheet, max_width=46)
