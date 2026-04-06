from __future__ import annotations

import os
import tempfile
import unittest
import uuid

from openpyxl import Workbook

from services.param_compare.models import StartRequest
from services.param_compare.selectors import parse_chat_request
from services.param_compare.workflow import ParamCompareWorkflow


class ChatStart2213IntegrationTestCase(unittest.TestCase):
    def _make_workbook(self) -> str:
        fd, path = tempfile.mkstemp(prefix="param_compare_2213_", suffix=".xlsx")
        os.close(fd)

        wb = Workbook()
        ws = wb.active
        ws.title = "Ágaprító"
        ws["A1"] = "sku"
        ws["B1"] = "brand"
        ws["C1"] = "product_name"
        ws["D1"] = "Teljesítmény"

        ws["A3"] = "1397"
        ws["B3"] = "Hyundai"
        ws["C3"] = "HYD-728"
        ws["D3"] = "2800 W"

        ws["A4"] = "2213"
        ws["B4"] = "Hyundai"
        ws["C4"] = "HYD-524A"
        ws["D4"] = "2500 W"

        wb.save(path)
        return path

    def test_chat_text_starts_2213_run_and_processes_only_2213(self) -> None:
        workflow = ParamCompareWorkflow()
        try:
            workbook_path = self._make_workbook()
            conversation_id = f"param-compare-test-2213-{uuid.uuid4()}"
            user_text = "csináld meg a 2213-as gép paraméterösszehasonlítását"

            mode, selected_items, _ = parse_chat_request(user_text)
            self.assertEqual(mode, "sku")
            self.assertEqual(selected_items, ["2213"])

            result = workflow.start(
                StartRequest(
                    conversation_id=conversation_id,
                    user_request_text=user_text,
                    selection_mode=None,
                    selected_items=[],
                    input_file_path=workbook_path,
                )
            )
            self.assertEqual(result.status, "done")

            run = workflow.state.get_run(result.run_id)
            self.assertIsNotNone(run)
            skus = {str(row.get("sku")) for row in run.processed_results if row.get("sku")}
            self.assertEqual(skus, {"2213"})
        finally:
            workflow.state.client.close()


if __name__ == "__main__":
    unittest.main()
