from __future__ import annotations

from typing import Dict, List

from openpyxl import Workbook

from ..types.comparison import ComparisonRow
from .excel_writer import write_rows


def build_report(output_path: str, rows: List[ComparisonRow], summary: Dict[str, int]) -> str:
    workbook = Workbook()
    write_rows(workbook, rows)
    workbook.save(output_path)
    return output_path
