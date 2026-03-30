from __future__ import annotations

import unittest

from openpyxl import Workbook

from services.param_compare_v2.output.excel_writer import write_rows
from services.param_compare_v2.types.comparison import ComparisonRow


class ExcelWriterTestCase(unittest.TestCase):
    def test_write_rows_strips_illegal_characters(self) -> None:
        workbook = Workbook()
        row = ComparisonRow(
            product_id="2213",
            canonical_family="collection_capacity_l",
            display_name="A ge\u0005p kapacitas",
            excel_label="Gyujtotartaly",
            excel_value="60 L",
            web_label="A\u0004g atmero",
            web_value="max 45 mm",
            status="REVIEW",
            confidence=0.5,
            note="Szoveg\u0001",
        )

        write_rows(workbook, [row])

        worksheet = workbook.active
        self.assertEqual(worksheet.title, "Osszehasonlitas")
        self.assertEqual(worksheet["A1"].value, "Cikkszam")
        self.assertEqual(worksheet["A2"].value, "excel_mezo")
        self.assertEqual(worksheet["A3"].value, "Gyujtotartaly")
        self.assertEqual(worksheet["C3"].value, "Ag atmero")

    def test_dedup_keeps_rows_with_different_canonical_family(self) -> None:
        workbook = Workbook()
        rows = [
            ComparisonRow(
                product_id="2213",
                canonical_family="ip_rating",
                display_name="Védettségi fokozat",
                excel_label="Védettségi fokozat",
                excel_value="IPX4",
                pdf_label=None,
                pdf_value=None,
                status="REVIEW",
                confidence=0.4,
            ),
            ComparisonRow(
                product_id="2213",
                canonical_family="protection_class",
                display_name="Védettségi osztály",
                excel_label="Védettségi fokozat",
                excel_value="IPX4",
                pdf_label=None,
                pdf_value=None,
                status="REVIEW",
                confidence=0.4,
            ),
        ]
        write_rows(workbook, rows)
        worksheet = workbook.active
        data_rows = [
            worksheet.cell(row=index, column=1).value
            for index in range(1, worksheet.max_row + 1)
            if worksheet.cell(row=index, column=1).value not in {None, "Cikkszam", "excel_mezo"}
        ]
        self.assertEqual(len(data_rows), 2)


if __name__ == "__main__":
    unittest.main()
