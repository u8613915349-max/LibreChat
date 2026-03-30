from __future__ import annotations

import os
import tempfile
import unittest

import fitz
from openpyxl import load_workbook

from services.param_compare.models import ProductRow
from services.param_compare_v2.output.report_builder import build_report
from services.param_compare_v2.pipeline import run_pipeline


def _make_pdf(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 16
    payload = doc.tobytes()
    doc.close()
    return payload


class PipelineIntegrationTestCase(unittest.TestCase):
    def test_problematic_families_flow_end_to_end(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Gyűjtőtartály:",
            "D": "Védettségi fokozat:",
            "E": "Lwa:",
            "F": "Lpa:",
            "G": "K:",
            "H": "Súly nettó",
            "I": "Súly bruttó",
            "J": "Maximális ág átmérő",
        }
        product = ProductRow(
            sheet_name="Ágaprító",
            row_index=3,
            sku="2213",
            product_name="HYD-524A Elektromos ágaprító",
            profile={"headers": headers},
            row_values={
                "A": "2213",
                "B": "HYD-524A Elektromos ágaprító",
                "C": "50 L",
                "D": "IPX4",
                "E": "104,5 dB(A)",
                "F": "96,7 dB(A)",
                "G": "3 dB",
                "H": "17,0 kg",
                "I": "18,5 kg",
                "J": "40 mm",
            },
        )

        web_html = (
            "<table>"
            "<tr><th>Gyűjtődoboz</th><td>50 Liter</td></tr>"
            "<tr><th>Biztonsági besorolás</th><td>IP-X4</td></tr>"
            "<tr><th>Hangteljesítmény LWA</th><td>103.8 dB (A)</td></tr>"
            "<tr><th>Csomagolás (mm)</th><td>610X340X325</td></tr>"
            "</table>"
        )
        pdf_bytes = _make_pdf(
            [
                "Védettségi osztály I. osztály",
                "Biztonsági besorolás IP X4",
                "Hangteljesítmény LWA 103.8 dB (A)",
                "Hangnyomásszint LpA 95.5 dB (A)",
                "K 3 dB(A)",
                "Dobozméret 610x340x325 mm",
                "Gyűjtő zsák 50 Liter",
            ]
        )

        trace: dict[str, object] = {}
        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace=trace,
            trace_families={
                "collection_capacity_l",
                "ip_rating",
                "protection_class",
                "noise_lwa_dba",
                "packaging_mm",
                "weight_net_kg",
                "weight_gross_kg",
                "max_branch_diameter_mm",
            },
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertIn("ip_rating", by_family)
        self.assertIn("protection_class", by_family)
        self.assertIsNotNone(by_family["ip_rating"].web_value)
        self.assertIn("I.", by_family["protection_class"].pdf_value or "")

        self.assertIn("noise_lwa_dba", by_family)
        self.assertIsNotNone(by_family["noise_lwa_dba"].pdf_value)
        self.assertNotEqual(by_family["noise_lwa_dba"].status, "HIANYZIK_A_PDF_BOL")

        self.assertIn("packaging_mm", by_family)
        self.assertEqual(by_family["packaging_mm"].status, "HIANYZIK_AZ_EXCELBOL")

        self.assertIn("rows", trace)
        self.assertIn("normalized_claims", trace)
        self.assertIn("buckets", trace)

        for row in rows:
            row.sku = product.sku
            row.product_name = product.product_name

        with tempfile.TemporaryDirectory(prefix="v2_pipeline_integration_") as tmpdir:
            path = os.path.join(tmpdir, "report.xlsx")
            summary = {
                "rows_total": len(rows),
                "matches": sum(1 for row in rows if row.status == "EGYEZIK"),
                "mismatches": sum(1 for row in rows if row.status == "ELTERES"),
                "missing": sum(1 for row in rows if row.status.startswith("HIANYZIK")),
                "review": sum(1 for row in rows if row.status == "REVIEW"),
            }
            build_report(path, rows, summary)
            self.assertTrue(os.path.exists(path))

            workbook = load_workbook(path, data_only=True)
            worksheet = workbook[workbook.sheetnames[0]]
            content = [
                (worksheet.cell(index, 1).value, worksheet.cell(index, 2).value, worksheet.cell(index, 7).value)
                for index in range(1, worksheet.max_row + 1)
                if worksheet.cell(index, 1).value not in (None, "Cikkszam", "excel_mezo")
            ]
            # ip/protection must both survive into final report rows.
            self.assertGreaterEqual(len(content), 2)
            workbook.close()

    def test_pipeline_prefers_primary_specs_over_description_duplicates(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Gyűjtőtartály:",
            "D": "Lwa:",
            "E": "Lpa:",
            "F": "Működési feszültség:",
        }
        product = ProductRow(
            sheet_name="Ágaprító",
            row_index=3,
            sku="2213",
            product_name="HYD-524A Elektromos ágaprító",
            profile={"headers": headers},
            row_values={
                "A": "2213",
                "B": "HYD-524A Elektromos ágaprító",
                "C": "50 L",
                "D": "104,5 dB(A)",
                "E": "96,7 dB(A)",
                "F": "230 V / 50 Hz",
            },
        )

        web_html = """
        <div class="tab-content">
            <div id="parameterek" class="tab-pane fade">
                <div class="termektulajdonsag">
                    <ul>
                        <li>Zajszint - Lpa, Lwa, K (dB): 96,7/104,5/3</li>
                        <li>Gyűjtő doboz (l): 50</li>
                        <li>Motor: 230V / 50 Hz</li>
                    </ul>
                </div>
            </div>
            <div id="leiras" class="tab-pane fade">
                <div class="hosszuleiras">
                    <ul>
                        <li>Zajszint Lpa: 95,8 dB(A)</li>
                        <li>Zajszint Lwa: 103,37 dB(A)</li>
                    </ul>
                </div>
            </div>
        </div>
        """
        pdf_bytes = _make_pdf(
            [
                "Gy\x04jt\x05 zsák",
                "45 Liter",
                "230V~ / 50 Hz",
                "Hangteljesítmény LWA 103.8 dB (A)",
                "Hangnyomásszint LpA 95.5 dB (A)",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={
                "collection_capacity_l",
                "noise_lpa_dba",
                "noise_lwa_dba",
                "voltage_freq",
            },
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["collection_capacity_l"].status, "ELTERES")
        self.assertEqual(by_family["collection_capacity_l"].pdf_value, "45 Liter")
        self.assertEqual(by_family["noise_lpa_dba"].status, "ELTERES")
        self.assertEqual(by_family["noise_lwa_dba"].status, "ELTERES")
        self.assertEqual(by_family["voltage_freq"].status, "EGYEZIK")
        self.assertEqual(by_family["noise_lpa_dba"].web_value, "96,7")
        self.assertEqual(by_family["noise_lwa_dba"].web_value, "104,5")


if __name__ == "__main__":
    unittest.main()
