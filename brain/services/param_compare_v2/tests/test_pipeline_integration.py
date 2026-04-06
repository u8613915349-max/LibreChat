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

    def test_meta_description_can_resolve_shredding_mode_review(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Aprítás módja",
        }
        product = ProductRow(
            sheet_name="Ágaprító",
            row_index=3,
            sku="1397",
            product_name="HYD-728 Elektromos ágaprító",
            profile={"headers": headers},
            row_values={
                "A": "1397",
                "B": "HYD-728 Elektromos ágaprító",
                "C": "Csillagkerekes",
            },
        )

        web_html = """
        <html>
            <head>
                <meta name="description" content="A Hyundai HYD-728 ágaprító csillagkerekes önbehúzó mechanizmussal, 44 mm átmérőig és 55 literes gyűjtődobozzal." />
            </head>
            <body></body>
        </html>
        """

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=None,
            trace={},
            trace_families={"shredding_mode"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["shredding_mode"].web_label, "Meta leírás")
        self.assertEqual(by_family["shredding_mode"].status, "HIANYZIK_A_PDF_BOL")

    def test_pipeline_recovers_real_drill_rows_without_reintroducing_package_noise(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
            "D": "Forgatónyomaték:",
            "E": "Nyomatékfokozatok száma:",
            "F": "Súly: Nettó/kg:",
            "G": "Súly: Bruttó/kg:",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2235",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2235",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "16 V",
                "D": "30 Nm",
                "E": "18+1",
                "F": "1,15",
                "G": "2,1",
            },
        )

        web_html = """
        <table>
            <tr><th>Akkumulátor</th><td>2db/16V/1500mAh</td></tr>
            <tr><th>Nyomaték szabályzás</th><td>18+1 (fúrás)</td></tr>
            <tr><th>Forgatónyomaték (Nm)</th><td>42</td></tr>
            <tr><th>Motor típus</th><td>Szénkefés</td></tr>
            <tr><th>Súly kg (nettó/bruttó)</th><td>1.2/2.05</td></tr>
            <tr><th>PACKAGE INCLUDES</th><td>2 × 16 V / 1500 mAh Li-ion battery, charger</td></tr>
        </table>
        """
        pdf_bytes = _make_pdf(
            [
                "Töltő feszültség bemenet 230V",
                "Töltési frekvencia 50 Hz",
                "Súly (akkumulátorral együtt): 1,2 kg",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={
                "operating_voltage_v",
                "battery_count",
                "charger_input_voltage_v",
                "charger_frequency_hz",
                "torque_nm",
                "torque_stage_count",
                "weight_net_kg",
                "weight_gross_kg",
                "motor_type",
            },
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["operating_voltage_v"].web_value, "16 V")
        self.assertEqual(by_family["battery_count"].web_value, "2")
        self.assertEqual(by_family["torque_nm"].excel_value, "30 Nm")
        self.assertEqual(by_family["torque_nm"].web_value, "42")
        self.assertEqual(by_family["torque_stage_count"].excel_value, "18+1")
        self.assertEqual(by_family["torque_stage_count"].web_value, "18+1 (fúrás)")
        self.assertEqual(by_family["motor_type"].web_value, "Szénkefés")
        self.assertEqual(by_family["weight_net_kg"].web_value, "1.2")
        self.assertEqual(by_family["weight_gross_kg"].web_value, "2.05")
        self.assertEqual(by_family["charger_frequency_hz"].pdf_value, "50 Hz")
        self.assertNotIn("PACKAGE INCLUDES", {row.display_name for row in rows})

    def test_pipeline_recovers_max_chuck_capacity_from_excel_web_and_pdf(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Befogható legnagyobb:",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2234",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2234",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "10 mm",
            },
        )

        web_html = """
        <div id="parameterek" class="tab-pane fade">
            <div class="tulajdonsagok hosszuleiras">
                <div class="col-xs-12 col-sm-10">
                    <ul class="termektulajdonsag top10">
                        <div class="col-xs-12 nomargin nopadding"><li>Befogató legnagyobb ∅ (mm): 10</li></div>
                        <div class="col-xs-12 nomargin nopadding"><li>Tartozékok: 6+1befogó,töltő+akku</li></div>
                    </ul>
                </div>
            </div>
        </div>
        """
        pdf_bytes = _make_pdf(
            [
                "Forgatónyomaték:",
                "42 Nm",
                "Befogató legnagyobb Ø:",
                "10 mm",
                "Üresjárati fordulatszám:",
                "0-400/0-1400 ford./perc",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={"max_chuck_capacity_mm"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertIn("max_chuck_capacity_mm", by_family)
        self.assertEqual(by_family["max_chuck_capacity_mm"].excel_value, "10 mm")
        self.assertEqual(by_family["max_chuck_capacity_mm"].web_value, "10")
        self.assertEqual(by_family["max_chuck_capacity_mm"].pdf_value, "10 mm")
        self.assertEqual(by_family["max_chuck_capacity_mm"].status, "EGYEZIK")
        self.assertNotIn("Tartozékok", {row.display_name for row in rows})

    def test_packaging_type_is_excluded_and_voltage_families_stay_split(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2235",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2235",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "16 V",
            },
        )

        web_html = (
            "<table>"
            "<tr><th>Csomagolás</th><td>Koffer</td></tr>"
            "<tr><th>Töltési feszültség bemenet (V)</th><td>240</td></tr>"
            "<tr><th>Töltési frekvencia (Hz)</th><td>50</td></tr>"
            "</table>"
        )
        pdf_bytes = _make_pdf(
            [
                "Töltő feszültség bemenet",
                "230V",
                "Töltő frekvencia",
                "50 Hz",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={"operating_voltage_v", "charger_input_voltage_v", "charger_frequency_hz", "packaging_mm"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertNotIn("packaging_mm", by_family)
        self.assertEqual(by_family["operating_voltage_v"].excel_value, "16 V")
        self.assertIsNone(by_family["operating_voltage_v"].web_value)
        self.assertIsNone(by_family["operating_voltage_v"].pdf_value)
        self.assertIsNone(by_family["charger_input_voltage_v"].excel_value)
        self.assertEqual(by_family["charger_input_voltage_v"].web_value, "240")
        self.assertEqual(by_family["charger_input_voltage_v"].pdf_value, "230V")
        self.assertIsNone(by_family["charger_frequency_hz"].excel_value)
        self.assertEqual(by_family["charger_frequency_hz"].web_value, "50")
        self.assertEqual(by_family["charger_frequency_hz"].pdf_value, "50 Hz")

    def test_battery_spec_row_recovers_operating_voltage_and_meta_weight_noise_is_ignored(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
            "D": "Súly: Nettó/kg:",
            "E": "Súly: Bruttó/kg:",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2288",
            product_name="HYD-10,8V akkumukátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2288",
                "B": "HYD-10,8V akkumukátoros fúró-csavarozó",
                "C": "10,8 V",
                "D": "0,95",
                "E": "1,25",
            },
        )

        web_html = """
        <html>
            <head>
                <meta name="description" content="A Hyundai HYD-10,8V akkus fúró-csavarozó 20Nm nyomatékkal és mindössze 1 kg tömeggel." />
            </head>
            <body>
                <table>
                    <tr><th>Akkumulátor</th><td>10.8 V / 1500 mAh Li-ion</td></tr>
                    <tr><th>Súly kg (nettó/bruttó)</th><td>0,95/1,25</td></tr>
                </table>
            </body>
        </html>
        """

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=None,
            trace={},
            trace_families={"operating_voltage_v", "weight_net_kg", "weight_gross_kg"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["operating_voltage_v"].web_value, "10.8 V")
        self.assertEqual(by_family["weight_net_kg"].web_value, "0,95")
        self.assertEqual(by_family["weight_gross_kg"].web_value, "1,25")
        self.assertNotEqual(by_family["weight_net_kg"].web_value, "-10,8")
        self.assertNotEqual(by_family["weight_gross_kg"].web_value, "20")

    def test_sibling_variant_battery_rows_stay_distinct(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
        }
        product_one = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2234",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2234",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "16 V",
            },
        )
        product_two = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=4,
            sku="2235",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2235",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "16 V",
            },
        )

        rows_one = run_pipeline(
            product_one,
            web_html="<table><tr><th>Akkumulátor</th><td>1db/16V/1500mAh</td></tr></table>",
            pdf_bytes=None,
            trace={},
            trace_families={"battery_count", "operating_voltage_v"},
        )
        rows_two = run_pipeline(
            product_two,
            web_html="<table><tr><th>Akkumulátor</th><td>2db/16V/1500mAh</td></tr></table>",
            pdf_bytes=None,
            trace={},
            trace_families={"battery_count", "operating_voltage_v"},
        )

        by_family_one = {row.canonical_family: row for row in rows_one}
        by_family_two = {row.canonical_family: row for row in rows_two}

        self.assertEqual(by_family_one["battery_count"].web_value, "1")
        self.assertEqual(by_family_two["battery_count"].web_value, "2")
        self.assertEqual(by_family_one["operating_voltage_v"].web_value, "16 V")
        self.assertEqual(by_family_two["operating_voltage_v"].web_value, "16 V")

    def test_explicit_battery_count_stays_with_current_row_when_battery_spec_conflicts(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2234",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2234",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "16 V",
            },
        )

        web_html = """
        <table>
            <tr><th>Akkumulátorok száma</th><td>1</td></tr>
            <tr><th>Akkumulátor</th><td>2db/16V/1500mAh</td></tr>
        </table>
        """

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=None,
            trace={},
            trace_families={"battery_count", "operating_voltage_v"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["battery_count"].web_value, "1")
        self.assertEqual(by_family["operating_voltage_v"].web_value, "16 V")

    def test_pdf_battery_spec_recovers_operating_voltage_and_keeps_charger_frequency_split(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2234",
            product_name="HYD-16V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2234",
                "B": "HYD-16V Akkumulátoros fúró-csavarozó",
                "C": "16 V",
            },
        )

        pdf_bytes = _make_pdf(
            [
                "Akkumulátor",
                "16V / 1500 mAh Li-ion",
                "Töltő hálózati frekvencia",
                "50/60 Hz",
                "Töltő feszültség bemenet",
                "230V",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=None,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={"operating_voltage_v", "charger_input_voltage_v", "charger_frequency_hz"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["operating_voltage_v"].pdf_value, "16 V")
        self.assertEqual(by_family["charger_input_voltage_v"].pdf_value, "230V")
        self.assertEqual(by_family["charger_frequency_hz"].pdf_value, "50/60 Hz")

    def test_pdf_motor_torque_stage_and_combined_charger_rows_reach_final_output(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Működési feszültség:",
            "D": "Nyomatékfokozatok száma:",
            "E": "Motor típus",
        }
        product = ProductRow(
            sheet_name="Fúró-csavarozó",
            row_index=3,
            sku="2288",
            product_name="HYD-10,8V Akkumulátoros fúró-csavarozó",
            profile={"headers": headers},
            row_values={
                "A": "2288",
                "B": "HYD-10,8V Akkumulátoros fúró-csavarozó",
                "C": "10,8 V",
                "D": "16+1",
                "E": "Szénkefés",
            },
        )

        pdf_bytes = _make_pdf(
            [
                "Akkumulátor",
                "10,8 V 1500 mAh Li-ion",
                "Töltő feszültség, frekvencia",
                "230V / 50/60 Hz",
                "Nyomaték",
                "16+1 (a fúrás)",
                "Motor",
                "Szénkefés",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=None,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={
                "operating_voltage_v",
                "charger_input_voltage_v",
                "charger_frequency_hz",
                "torque_stage_count",
                "motor_type",
            },
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["operating_voltage_v"].pdf_value, "10,8 V")
        self.assertEqual(by_family["charger_input_voltage_v"].pdf_value, "230V")
        self.assertEqual(by_family["charger_frequency_hz"].pdf_value, "50/60 Hz")
        self.assertEqual(by_family["torque_stage_count"].pdf_value, "16+1 (a fúrás)")
        self.assertEqual(by_family["motor_type"].pdf_value, "Szénkefés")
        self.assertNotIn("Töltő feszültség, frekvencia", {row.display_name for row in rows})

    def test_shredder_pdf_rows_recover_diameter_weight_order_and_protection_class(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Maximális ág vastagság:",
            "D": "Védettségi fokozat:",
            "E": "Súly nettó",
            "F": "Súly bruttó",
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
                "C": "45 mm",
                "D": "IPX4",
                "E": "9,6",
                "F": "10,9",
            },
        )

        web_html = (
            "<table>"
            "<tr><th>Max befogadó átmérő (mm)</th><td>45</td></tr>"
            "<tr><th>Súly nettó</th><td>9,6</td></tr>"
            "<tr><th>Súly bruttó</th><td>10,9</td></tr>"
            "<tr><th>Tartozékok</th><td>Tolófa</td></tr>"
            "</table>"
        )
        pdf_bytes = _make_pdf(
            [
                "Maximális befogadó átmér\x05",
                "45 mm",
                "Súly bruttó/nettó",
                "9,8 / 8,9 kg",
                "Biztonsági besorolás",
                "IP X4",
                "Védettségi osztály",
                "I (földelt hálózathoz)",
            ]
        )

        rows = run_pipeline(
            product,
            web_html=web_html,
            pdf_bytes=pdf_bytes,
            trace={},
            trace_families={
                "max_branch_diameter_mm",
                "weight_net_kg",
                "weight_gross_kg",
                "ip_rating",
                "protection_class",
            },
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["max_branch_diameter_mm"].pdf_value, "45 mm")
        self.assertEqual(by_family["max_branch_diameter_mm"].status, "EGYEZIK")
        self.assertEqual(by_family["weight_gross_kg"].pdf_value, "9,8")
        self.assertEqual(by_family["weight_net_kg"].pdf_value, "8,9")
        self.assertEqual(by_family["protection_class"].pdf_value, "I (földelt hálózathoz)")
        self.assertEqual(by_family["protection_class"].status, "HIANYZIK_AZ_EXCELBOL_ES_WEBROL")
        self.assertIn("ip_rating", by_family)
        self.assertNotIn("Tartozékok", {row.display_name for row in rows})

    def test_text_poor_pdf_reason_is_reported_explicitly(self) -> None:
        headers = {
            "A": "Cikkszám",
            "B": "Terméknév",
            "C": "Aprítás módja",
        }
        product = ProductRow(
            sheet_name="Ágaprító",
            row_index=3,
            sku="1397",
            product_name="HYD-728 Elektromos ágaprító",
            profile={"headers": headers},
            row_values={
                "A": "1397",
                "B": "HYD-728 Elektromos ágaprító",
                "C": "Csillagkerekes",
            },
        )

        pdf_bytes = _make_pdf([[]])
        trace: dict[str, object] = {}
        rows = run_pipeline(
            product,
            web_html=None,
            pdf_bytes=pdf_bytes,
            trace=trace,
            trace_families={"shredding_mode"},
        )
        by_family = {row.canonical_family: row for row in rows}

        self.assertEqual(by_family["shredding_mode"].status, "REVIEW")
        self.assertIn("szövegrétege", by_family["shredding_mode"].note or "")
        self.assertTrue(bool(trace.get("pdf_diagnostics")))


if __name__ == "__main__":
    unittest.main()
