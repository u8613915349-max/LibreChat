from __future__ import annotations

import unittest
from unittest.mock import patch

from services.param_compare.models import FieldRecord, RunState, RunStatus
from services.param_compare.workflow import ParamCompareWorkflow


class MatchStatusTestCase(unittest.TestCase):
    def _run_product(self):
        return RunState(
            run_id="status-test",
            conversation_id="status-test-conv",
            user_request_text="status-test",
            input_file_ref={"path": "/tmp/dummy.xlsx"},
            selection_mode="sku",
            selected_items=["1"],
            status=RunStatus.RUNNING,
        )

    def _product(self):
        return type("P", (), {"sku": "1", "product_name": "Test product"})()

    def test_mismatch_has_priority_over_missing_pdf(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()

            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Teljesítmény",
                    raw_value="2500 W",
                    normalized_name="teljesitmeny",
                    normalized_value="2500w",
                    canonical_key="power_input_w",
                    family="power_input_w",
                    unit="W",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Teljesítmény (W)",
                    raw_value="2000",
                    normalized_name="teljesitmeny w",
                    normalized_value="2000w",
                    canonical_key="power_input_w",
                    family="power_input_w",
                    unit="W",
                    value_type="number",
                    confidence=1.0,
                )
            ]

            with patch.object(workflow, "_find_question", return_value=None):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, [])

            self.assertIsNone(question)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].status, "MISMATCH")
        finally:
            workflow.state.client.close()

    def test_power_values_match_with_small_unit_conversion_delta(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            left = FieldRecord(
                source_type="excel",
                source_label="Excel",
                raw_name="Teljesítmény",
                raw_value="2,5 LE",
                normalized_name="teljesitmeny",
                normalized_value="1838.7475w",
                canonical_key="power_input_w",
                family="power_input_w",
                unit="W",
                value_type="number",
                confidence=1.0,
            )
            right = FieldRecord(
                source_type="web",
                source_label="Web",
                raw_name="Teljesítmény",
                raw_value="1,85 kW / 2,5 LE",
                normalized_name="teljesitmeny",
                normalized_value="1850w",
                canonical_key="power_input_w",
                family="power_input_w",
                unit="W",
                value_type="number",
                confidence=1.0,
            )
            self.assertTrue(workflow._values_match([left, right]))
        finally:
            workflow.state.client.close()

    def test_ambiguous_pdf_candidates_are_treated_as_missing(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()

            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Súly: Bruttó/kg:",
                    raw_value="10",
                    normalized_name="suly brutto kg",
                    normalized_value="10",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Súly (kg)",
                    raw_value="8.3/10",
                    normalized_name="suly kg",
                    normalized_value="10",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="compound_split",
                    confidence=1.0,
                )
            ]
            pdf_fields = [
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Fűkasza súlya",
                    raw_value="8.07 kg",
                    normalized_name="fukasza sulya",
                    normalized_value="8.07",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                ),
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Magassági ágfűrész súlya",
                    raw_value="7.76 kg",
                    normalized_name="magassagi agfuresz sulya",
                    normalized_value="7.76",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                ),
            ]

            with patch.object(workflow, "_find_question", return_value=None):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, pdf_fields)

            self.assertIsNone(question)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].status, "MISSING_IN_PDF")
        finally:
            workflow.state.client.close()

    def test_weight_values_with_different_numbers_do_not_match(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            left = FieldRecord(
                source_type="excel",
                source_label="Excel",
                raw_name="Súly: Nettó/kg:",
                raw_value="8.3",
                normalized_name="suly netto kg",
                normalized_value="8.3",
                canonical_key="weight_net_kg",
                family="weight_net_kg",
                unit="kg",
                value_type="number",
                confidence=1.0,
            )
            right = FieldRecord(
                source_type="pdf",
                source_label="PDF",
                raw_name="Fűszegélynyíró súlya",
                raw_value="8.21 kg",
                normalized_name="fuszegelynyiro sulya",
                normalized_value="8.21",
                canonical_key="weight_net_kg",
                family="weight_net_kg",
                unit="kg",
                value_type="number",
                confidence=1.0,
            )
            self.assertFalse(workflow._values_match([left, right]))
        finally:
            workflow.state.client.close()

    def test_single_weight_does_not_pair_with_gross_weight(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()
            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Súly (kg)",
                    raw_value="9.6",
                    normalized_name="suly kg",
                    normalized_value="9.6",
                    canonical_key="weight_single_kg",
                    family="weight_single_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Súly: Bruttó/kg:",
                    raw_value="10.9",
                    normalized_name="suly brutto kg",
                    normalized_value="10.9",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            with patch.object(workflow, "_find_question", return_value=None):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, [])

            self.assertIsNone(question)
            self.assertEqual({row.canonical_key for row in rows}, {"weight_single_kg", "weight_gross_kg"})
            self.assertEqual({row.status for row in rows}, {"MISSING_IN_WEB", "MISSING_IN_EXCEL"})
        finally:
            workflow.state.client.close()

    def test_single_weight_auto_pairs_with_net_weight(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()
            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Súly (kg)",
                    raw_value="9.6",
                    normalized_name="suly kg",
                    normalized_value="9.6",
                    canonical_key="weight_single_kg",
                    family="weight_single_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Súly: Nettó/kg:",
                    raw_value="9.6",
                    normalized_name="suly netto kg",
                    normalized_value="9.6",
                    canonical_key="weight_net_kg",
                    family="weight_net_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            with patch.object(workflow, "_find_question", wraps=workflow._find_question):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, [])

            self.assertIsNone(question)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].canonical_key, "weight_net_kg")
            self.assertEqual(rows[0].status, "MISSING_IN_PDF")
            self.assertEqual(rows[0].excel_ertek, "9.6")
            self.assertEqual(rows[0].web_ertek, "9.6")
        finally:
            workflow.state.client.close()

    def test_single_weight_from_pdf_merges_into_existing_net_group(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()
            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Súly: Nettó/kg:",
                    raw_value="19,2",
                    normalized_name="suly netto kg",
                    normalized_value="19.2",
                    canonical_key="weight_net_kg",
                    family="weight_net_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                ),
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Súly: Bruttó/kg:",
                    raw_value="22,6",
                    normalized_name="suly brutto kg",
                    normalized_value="22.6",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                ),
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Súly (kg)",
                    raw_value="19.2/22.6",
                    normalized_name="suly kg",
                    normalized_value="19.2",
                    canonical_key="weight_net_kg",
                    family="weight_net_kg",
                    unit="kg",
                    value_type="compound_split",
                    confidence=1.0,
                ),
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Súly (kg)",
                    raw_value="19.2/22.6",
                    normalized_name="suly kg",
                    normalized_value="22.6",
                    canonical_key="weight_gross_kg",
                    family="weight_gross_kg",
                    unit="kg",
                    value_type="compound_split",
                    confidence=1.0,
                ),
            ]
            pdf_fields = [
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Súly",
                    raw_value="19,2 kg",
                    normalized_name="suly",
                    normalized_value="19.2",
                    canonical_key="weight_single_kg",
                    family="weight_single_kg",
                    unit="kg",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            with patch.object(workflow, "_find_question", wraps=workflow._find_question):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, pdf_fields)

            self.assertIsNone(question)
            status_by_key = {row.canonical_key: row.status for row in rows}
            self.assertEqual(status_by_key["weight_net_kg"], "MATCH")
            self.assertEqual(status_by_key["weight_gross_kg"], "MISSING_IN_PDF")
            self.assertNotIn("weight_single_kg", status_by_key)
        finally:
            workflow.state.client.close()

    def test_hyd_524a_noise_values_are_mismatches(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()
            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Lpa:",
                    raw_value="96,7 dB(A)",
                    normalized_name="lpa",
                    normalized_value="96.7",
                    canonical_key="noise_lpa_db",
                    family="noise_lpa_db",
                    unit="dB",
                    value_type="number",
                    confidence=1.0,
                ),
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Lwa:",
                    raw_value="104,5 dB(A)",
                    normalized_name="lwa",
                    normalized_value="104.5",
                    canonical_key="noise_lwa_db",
                    family="noise_lwa_db",
                    unit="dB",
                    value_type="number",
                    confidence=1.0,
                ),
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Zajszint - Lpa, Lwa, K (dB)",
                    raw_value="96,7/104,5/3",
                    normalized_name="zajszint lpa lwa k db",
                    normalized_value="96.7",
                    canonical_key="noise_lpa_db",
                    family="noise_lpa_db",
                    unit="dB",
                    value_type="compound_split",
                    confidence=1.0,
                ),
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Zajszint - Lpa, Lwa, K (dB)",
                    raw_value="96,7/104,5/3",
                    normalized_name="zajszint lpa lwa k db",
                    normalized_value="104.5",
                    canonical_key="noise_lwa_db",
                    family="noise_lwa_db",
                    unit="dB",
                    value_type="compound_split",
                    confidence=1.0,
                ),
            ]
            pdf_fields = [
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Hangnyomásszint LpA",
                    raw_value="95.5 dB (A)",
                    normalized_name="hangnyomasszint lpa",
                    normalized_value="95.5",
                    canonical_key="noise_lpa_db",
                    family="noise_lpa_db",
                    unit="dB",
                    value_type="number",
                    confidence=1.0,
                ),
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Hangteljesítmény LWA",
                    raw_value="103.8 dB (A)",
                    normalized_name="hangteljesitmeny lwa",
                    normalized_value="103.8",
                    canonical_key="noise_lwa_db",
                    family="noise_lwa_db",
                    unit="dB",
                    value_type="number",
                    confidence=1.0,
                ),
            ]

            with patch.object(workflow, "_find_question", return_value=None):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, pdf_fields)

            self.assertIsNone(question)
            status_by_key = {row.canonical_key: row.status for row in rows}
            self.assertEqual(status_by_key["noise_lpa_db"], "MISMATCH")
            self.assertEqual(status_by_key["noise_lwa_db"], "MISMATCH")
        finally:
            workflow.state.client.close()

    def test_hyd_525a_shredding_mode_synonyms_match(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()
            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Aprítás módja:",
                    raw_value="forgókéses",
                    normalized_name="apritas modja",
                    normalized_value="forgokeses",
                    canonical_key="shredding_method",
                    family="shredding_method",
                    unit=None,
                    value_type="text",
                    confidence=1.0,
                )
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Aprítás módja",
                    raw_value="forgókéssel",
                    normalized_name="apritas modja",
                    normalized_value="forgokeses",
                    canonical_key="shredding_method",
                    family="shredding_method",
                    unit=None,
                    value_type="text",
                    confidence=1.0,
                )
            ]
            pdf_fields = [
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Aprítás módja",
                    raw_value="forgó késsel",
                    normalized_name="apritas modja",
                    normalized_value="forgokeses",
                    canonical_key="shredding_method",
                    family="shredding_method",
                    unit=None,
                    value_type="text",
                    confidence=1.0,
                )
            ]

            with patch.object(workflow, "_find_question", return_value=None):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, pdf_fields)

            self.assertIsNone(question)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].canonical_key, "shredding_method")
            self.assertEqual(rows[0].status, "MATCH")
        finally:
            workflow.state.client.close()

    def test_hyd_525a_lpa_is_mismatch(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            run = self._run_product()
            product = self._product()
            excel_fields = [
                FieldRecord(
                    source_type="excel",
                    source_label="Excel",
                    raw_name="Lpa:",
                    raw_value="96,7 dB(A)",
                    normalized_name="lpa",
                    normalized_value="96.7",
                    canonical_key="noise_lpa_db",
                    family="noise_lpa_db",
                    unit="dB",
                    value_type="number",
                    confidence=1.0,
                )
            ]
            web_fields = [
                FieldRecord(
                    source_type="web",
                    source_label="Web",
                    raw_name="Zajszint - Lpa, Lwa, K (dB)",
                    raw_value="96,7/104,5/3",
                    normalized_name="zajszint lpa lwa k db",
                    normalized_value="96.7",
                    canonical_key="noise_lpa_db",
                    family="noise_lpa_db",
                    unit="dB",
                    value_type="compound_split",
                    confidence=1.0,
                )
            ]
            pdf_fields = [
                FieldRecord(
                    source_type="pdf",
                    source_label="PDF",
                    raw_name="Hangnyomásszint LpA",
                    raw_value="95,2 dB(A)",
                    normalized_name="hangnyomasszint lpa",
                    normalized_value="95.2",
                    canonical_key="noise_lpa_db",
                    family="noise_lpa_db",
                    unit="dB",
                    value_type="number",
                    confidence=1.0,
                )
            ]

            with patch.object(workflow, "_find_question", return_value=None):
                rows, question = workflow._match_fields(run, product, excel_fields, web_fields, pdf_fields)

            self.assertIsNone(question)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].canonical_key, "noise_lpa_db")
            self.assertEqual(rows[0].status, "MISMATCH")
        finally:
            workflow.state.client.close()


if __name__ == "__main__":
    unittest.main()
