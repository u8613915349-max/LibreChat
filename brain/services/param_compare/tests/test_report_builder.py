from __future__ import annotations

import os
import tempfile
import unittest

import openpyxl

from services.param_compare.reports.excel_report_builder import build_report


class ReportBuilderTestCase(unittest.TestCase):
    def test_deduplicates_identical_display_rows(self) -> None:
        fd, path = tempfile.mkstemp(prefix="param_compare_report_", suffix=".xlsx")
        os.close(fd)
        matches = [
            {
                "sku": "1850",
                "product_name": "HYD-1107LA",
                "canonical_key": "electrical_input",
                "excel_mezo": "Működési feszültség:",
                "excel_ertek": "230V / 50Hz",
                "web_mezo": "Működési feszültség",
                "web_ertek": "230V∼50Hz",
                "pdf_mezo": "Feszültség",
                "pdf_ertek": "230V / 50Hz",
                "status": "MATCH",
            },
            {
                "sku": "1850",
                "product_name": "HYD-1107LA",
                "canonical_key": "frequency_hz",
                "excel_mezo": "Működési feszültség:",
                "excel_ertek": "230V / 50Hz",
                "web_mezo": "Működési feszültség",
                "web_ertek": "230V∼50Hz",
                "pdf_mezo": "Feszültség",
                "pdf_ertek": "230V / 50Hz",
                "status": "MATCH",
            },
        ]
        build_report(path, matches, [], [], {})
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb[wb.sheetnames[0]]

        rendered_rows = [
            row
            for row in ws.iter_rows(min_row=1, max_row=ws.max_row, values_only=True)
            if any(value not in (None, "") for value in row)
        ]
        self.assertEqual(len(rendered_rows), 3)

    def test_report_writer_strips_illegal_control_characters(self) -> None:
        fd, path = tempfile.mkstemp(prefix="param_compare_report_illegal_", suffix=".xlsx")
        os.close(fd)
        matches = [
            {
                "sku": "1796",
                "product_name": "HYD-415B-4",
                "canonical_key": "cutting_width_mm",
                "excel_mezo": "Vágási kör átméro\x04je",
                "excel_ertek": "255 mm",
                "web_mezo": "Vágókasza (mm)",
                "web_ertek": "480",
                "pdf_mezo": "Vágási kör átméro\x04je",
                "pdf_ertek": "255 mm",
                "status": "MISMATCH",
            }
        ]
        build_report(path, matches, [], [], {})
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb[wb.sheetnames[0]]
        self.assertEqual(ws.cell(row=3, column=1).value, "Vágási kör átméroje")


if __name__ == "__main__":
    unittest.main()
