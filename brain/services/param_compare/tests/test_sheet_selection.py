from __future__ import annotations

import json
import os
import tempfile
import unittest

from openpyxl import Workbook

from services.param_compare.excel_reader import WorkbookReader
from services.param_compare.selectors import parse_chat_request


class SheetSelectionTestCase(unittest.TestCase):
    def _make_profiles(self) -> str:
        fd, path = tempfile.mkstemp(prefix="param_compare_profiles_", suffix=".json")
        os.close(fd)
        profiles = {
            "Mosó": {
                "header_row": 1,
                "data_start_row": 3,
                "sku_col": "A",
                "brand_col": "B",
                "name_col": "C",
                "web_col": None,
                "pdf_col": None,
                "skip": True,
            },
            "Fúrócsavarozó": {
                "header_row": 1,
                "data_start_row": 3,
                "sku_col": "A",
                "brand_col": "B",
                "name_col": "C",
                "web_col": "D",
                "pdf_col": "E",
                "skip": False,
            },
            "Ágaprító": {
                "header_row": 1,
                "data_start_row": 3,
                "sku_col": "A",
                "brand_col": "B",
                "name_col": "C",
                "web_col": None,
                "pdf_col": None,
                "skip": False,
            },
            "Dekopírfűrész": {
                "header_row": 1,
                "data_start_row": 3,
                "sku_col": "A",
                "brand_col": "B",
                "name_col": "C",
                "web_col": None,
                "pdf_col": None,
                "skip": False,
            },
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(profiles, f, ensure_ascii=False)
        return path

    def _make_workbook(self) -> str:
        fd, path = tempfile.mkstemp(prefix="param_compare_sheet_", suffix=".xlsx")
        os.close(fd)

        wb = Workbook()
        ws = wb.active
        ws.title = "Mosó"
        ws["A1"] = "sku"
        ws["B1"] = "brand"
        ws["C1"] = "product_name"
        ws["A3"] = "2284"
        ws["B3"] = "Hyundai"
        ws["C3"] = "Mosó 1"
        ws["A4"] = "2285"
        ws["B4"] = "Hyundai"
        ws["C4"] = "Mosó 2"

        ws2 = wb.create_sheet("Fúrócsavarozó")
        ws2["A1"] = "sku"
        ws2["B1"] = "brand"
        ws2["C1"] = "product_name"
        ws2["A3"] = "4101"
        ws2["B3"] = "Hyundai"
        ws2["C3"] = "Fúrócsavarozó 1"

        ws3 = wb.create_sheet("Ágaprító")
        ws3["A1"] = "sku"
        ws3["B1"] = "brand"
        ws3["C1"] = "product_name"
        ws3["A3"] = "2213"
        ws3["B3"] = "Hyundai"
        ws3["C3"] = "Ágaprító 1"

        ws4 = wb.create_sheet("Dekopírfűrész")
        ws4["A1"] = "sku"
        ws4["B1"] = "brand"
        ws4["C1"] = "product_name"
        ws4["A3"] = "5101"
        ws4["B3"] = "Hyundai"
        ws4["C3"] = "Dekopírfűrész 1"

        wb.save(path)
        return path

    def test_parse_chat_request_supports_generic_all_sheet_name(self) -> None:
        mode, selected_items, _ = parse_chat_request("csináld meg az összes fúrócsavarozó paraméter összehasonlítását")
        self.assertEqual(mode, "sheet")
        self.assertEqual(len(selected_items), 1)
        self.assertIn("fúrócsavarozó", selected_items[0])

    def test_parse_chat_request_all_mode_when_only_osszes_requested(self) -> None:
        mode, selected_items, _ = parse_chat_request("az összes kell")
        self.assertEqual(mode, "all")
        self.assertEqual(selected_items, [])

    def test_sheet_resolution_supports_accent_and_suffix_variants(self) -> None:
        profiles_path = self._make_profiles()
        workbook_path = self._make_workbook()
        reader = WorkbookReader(profiles_path)

        moso_rows = reader.iter_products(workbook_path, "sheet", ["mosot"])
        self.assertEqual({row.sheet_name for row in moso_rows}, {"Mosó"})
        self.assertEqual({row.sku for row in moso_rows}, {"2284", "2285"})

        furo_rows = reader.iter_products(workbook_path, "sheet", ["furocsavarozot"])
        self.assertEqual({row.sheet_name for row in furo_rows}, {"Fúrócsavarozó"})
        self.assertEqual({row.sku for row in furo_rows}, {"4101"})

    def test_sheet_resolution_supports_minor_typos(self) -> None:
        profiles_path = self._make_profiles()
        workbook_path = self._make_workbook()
        reader = WorkbookReader(profiles_path)

        typo_rows = reader.iter_products(workbook_path, "sheet", ["dekpírfűrész"])

        self.assertEqual({row.sheet_name for row in typo_rows}, {"Dekopírfűrész"})
        self.assertEqual({row.sku for row in typo_rows}, {"5101"})

    def test_iter_products_from_native_sheet_payloads_preserves_hyperlinks(self) -> None:
        profiles_path = self._make_profiles()
        reader = WorkbookReader(profiles_path)

        sheets = [
            {
                "title": "Fúrócsavarozó",
                "rows": [
                    [
                        {"value": "sku"},
                        {"value": "brand"},
                        {"value": "product_name"},
                        {"value": "web"},
                        {"value": "pdf"},
                    ],
                    [{}, {}, {}, {}, {}],
                    [
                        {"value": "4101"},
                        {"value": "Hyundai"},
                        {"value": "Fúrócsavarozó 1"},
                        {"value": "Termékoldal", "hyperlink": "https://example.com/product"},
                        {"value": "Manual", "hyperlink": "https://example.com/manual.pdf"},
                    ],
                ],
            }
        ]

        rows = reader.iter_products_from_sheet_payloads(sheets, "sheet", ["furocsavarozot"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].sheet_name, "Fúrócsavarozó")
        self.assertEqual(rows[0].sku, "4101")
        self.assertEqual(rows[0].web_url, "https://example.com/product")
        self.assertEqual(rows[0].pdf_url, "https://example.com/manual.pdf")

    def test_iter_products_from_native_sheet_payloads_moves_pdf_links_out_of_web_column(self) -> None:
        profiles_path = self._make_profiles()
        reader = WorkbookReader(profiles_path)

        sheets = [
            {
                "title": "Fúrócsavarozó",
                "rows": [
                    [
                        {"value": "sku"},
                        {"value": "brand"},
                        {"value": "product_name"},
                        {"value": "web"},
                        {"value": "pdf"},
                    ],
                    [{}, {}, {}, {}, {}],
                    [
                        {"value": "4101"},
                        {"value": "Hyundai"},
                        {"value": "Fúrócsavarozó 1"},
                        {"value": "Manual", "hyperlink": "https://example.com/manual.pdf"},
                        {"value": None},
                    ],
                ],
            }
        ]

        rows = reader.iter_products_from_sheet_payloads(sheets, "sheet", ["furocsavarozot"])

        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0].web_url)
        self.assertEqual(rows[0].pdf_url, "https://example.com/manual.pdf")

    def test_iter_products_prefers_header_discovered_link_columns_over_profile_columns(self) -> None:
        fd, profiles_path = tempfile.mkstemp(prefix="param_compare_profiles_", suffix=".json")
        os.close(fd)
        profiles = {
            "Fúrócsavarozó": {
                "header_row": 1,
                "data_start_row": 3,
                "sku_col": "A",
                "brand_col": "B",
                "name_col": "C",
                "web_col": "Z",
                "pdf_col": "AA",
                "skip": False,
            }
        }
        with open(profiles_path, "w", encoding="utf-8") as f:
            json.dump(profiles, f, ensure_ascii=False)

        reader = WorkbookReader(profiles_path)
        sheets = [
            {
                "title": "Fúrócsavarozó",
                "rows": [
                    [
                        {"value": "sku"},
                        {"value": "brand"},
                        {"value": "product_name"},
                        {"value": "Weboldal adat"},
                        {"value": "Weboldal használati"},
                    ],
                    [{}, {}, {}, {}, {}],
                    [
                        {"value": "4101"},
                        {"value": "Hyundai"},
                        {"value": "Fúrócsavarozó 1"},
                        {"value": "Termékoldal", "hyperlink": "https://example.com/product"},
                        {"value": "Manual", "hyperlink": "https://example.com/manual.pdf"},
                    ],
                ],
            }
        ]

        rows = reader.iter_products_from_sheet_payloads(sheets, "sheet", ["furocsavarozot"])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].web_url, "https://example.com/product")
        self.assertEqual(rows[0].pdf_url, "https://example.com/manual.pdf")


if __name__ == "__main__":
    unittest.main()
