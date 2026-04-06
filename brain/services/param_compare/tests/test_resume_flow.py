from __future__ import annotations

import os
import tempfile
import unittest
import uuid
from unittest.mock import patch

from openpyxl import Workbook

from services.param_compare.models import MatchRow, QuestionPayload, ResumeRequest, StartRequest
from services.param_compare.workflow import ParamCompareWorkflow


class ResumeFlowTestCase(unittest.TestCase):
    def _make_workbook(self) -> str:
        fd, path = tempfile.mkstemp(prefix="param_compare_resume_", suffix=".xlsx")
        os.close(fd)

        wb = Workbook()
        ws = wb.active
        ws.title = "Ágaprító"
        ws["A1"] = "sku"
        ws["B1"] = "brand"
        ws["C1"] = "product_name"
        ws["D1"] = "Teljesítmény"
        ws["A3"] = "2213"
        ws["B3"] = "Hyundai"
        ws["C3"] = "HYD-524A"
        ws["D3"] = "2500 W"
        wb.save(path)
        return path

    def test_resume_continues_same_run_after_yes_and_save_synonym(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            workbook_path = self._make_workbook()
            conversation_id = f"param-compare-test-resume-{uuid.uuid4()}"

            call_counter = {"n": 0}

            def fake_process_product(run, product):
                call_counter["n"] += 1
                if call_counter["n"] == 1:
                    question = QuestionPayload(
                        run_id=run.run_id,
                        sku=product.sku,
                        product_name=product.product_name,
                        left_source="Excel",
                        left_name="Súly: Nettó/kg:",
                        left_value="9.6",
                        right_source="Web",
                        right_name="Súly (kg)",
                        right_value="9,6/10,9",
                        prompt="Test question",
                    )
                    return [], question

                row = MatchRow(
                    sku=product.sku,
                    product_name=product.product_name,
                    canonical_key="weight_net_kg",
                    excel_mezo="Súly: Nettó/kg:",
                    excel_ertek="9.6",
                    web_mezo="Súly (kg)",
                    web_ertek="9,6/10,9",
                    status="MATCH",
                    confidence=0.99,
                    decision_source="auto",
                )
                return [row], None

            with patch.object(workflow, "_process_product", side_effect=fake_process_product):
                start_result = workflow.start(
                    StartRequest(
                        conversation_id=conversation_id,
                        user_request_text="hasonlítsd össze a 2213-as gépet",
                        selection_mode="sku",
                        selected_items=["2213"],
                        input_file_path=workbook_path,
                    )
                )

                self.assertEqual(start_result.status, "waiting_for_user")
                run_id = start_result.run_id
                self.assertIsNotNone(run_id)

                before_count = workflow.state.db.param_compare_runs.count_documents(
                    {"conversation_id": conversation_id}
                )

                resume_result = workflow.resume(
                    ResumeRequest(
                        conversation_id=conversation_id,
                        user_request_text="igen és mentsd szinonimának",
                        decision="yes_and_save_synonym",
                    )
                )

                after_count = workflow.state.db.param_compare_runs.count_documents(
                    {"conversation_id": conversation_id}
                )
                self.assertEqual(before_count, after_count)
                self.assertEqual(resume_result.run_id, run_id)
                self.assertEqual(resume_result.status, "done")
        finally:
            workflow.state.client.close()

    def test_resume_accepts_short_yes_and_save_form(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            workbook_path = self._make_workbook()
            conversation_id = f"param-compare-test-resume-short-{uuid.uuid4()}"
            call_counter = {"n": 0}

            def fake_process_product(run, product):
                call_counter["n"] += 1
                if call_counter["n"] == 1:
                    question = QuestionPayload(
                        run_id=run.run_id,
                        sku=product.sku,
                        product_name=product.product_name,
                        left_source="Excel",
                        left_name="Súly: Nettó/kg:",
                        left_value="9.6",
                        right_source="Web",
                        right_name="Súly (kg)",
                        right_value="9,6/10,9",
                        prompt="Test question",
                    )
                    return [], question
                row = MatchRow(
                    sku=product.sku,
                    product_name=product.product_name,
                    canonical_key="weight_net_kg",
                    excel_mezo="Súly: Nettó/kg:",
                    excel_ertek="9.6",
                    web_mezo="Súly (kg)",
                    web_ertek="9,6/10,9",
                    status="MATCH",
                    confidence=0.99,
                    decision_source="auto",
                )
                return [row], None

            with patch.object(workflow, "_process_product", side_effect=fake_process_product):
                start_result = workflow.start(
                    StartRequest(
                        conversation_id=conversation_id,
                        user_request_text="hasonlítsd össze a 2213-as gépet",
                        selection_mode="sku",
                        selected_items=["2213"],
                        input_file_path=workbook_path,
                    )
                )
                self.assertEqual(start_result.status, "waiting_for_user")
                resume_result = workflow.resume(
                    ResumeRequest(
                        conversation_id=conversation_id,
                        user_request_text="igen és mentsd",
                        decision=None,
                    )
                )
                self.assertEqual(resume_result.run_id, start_result.run_id)
                self.assertEqual(resume_result.status, "done")
        finally:
            workflow.state.client.close()


if __name__ == "__main__":
    unittest.main()
