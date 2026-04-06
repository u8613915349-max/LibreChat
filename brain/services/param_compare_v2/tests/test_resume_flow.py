from __future__ import annotations

import unittest
from unittest.mock import patch

from services.param_compare_v2.models import StartRequest, ResumeRequest
from services.param_compare_v2.types.comparison import ComparisonRow
from services.param_compare_v2.workflow import ParamCompareV2Workflow


class _FakeLegacy:
    def _resolve_input_file(self, *args, **kwargs):
        return {"path": "/tmp/input.xlsx", "source": "direct_path"}

    def _iter_products_from_input_ref(self, input_file_ref, selection_mode, selected_items):
        class _Product:
            sku = "2213"
            sheet_name = "Ágaprító"
            row_index = 3
            product_name = "HYD-524A"
            web_url = None
            pdf_url = None
            profile = {"headers": {"D": "Teljesítmény"}}
            row_values = {"D": "2500 W"}

        return [_Product()]


class _FakeState:
    def __init__(self) -> None:
        self.runs = {}
        self.feedback = {}

    def create_run(self, run) -> None:
        self.runs[run.run_id] = run.model_copy(deep=True)

    def get_active_waiting_run(self, conversation_id: str):
        for run in self.runs.values():
            if run.conversation_id == conversation_id and run.status.value == "WAITING_USER_DECISION":
                return run.model_copy(deep=True)
        return None

    def replace_run(self, run) -> None:
        self.runs[run.run_id] = run.model_copy(deep=True)

    def save_question(self, run_id: str, question) -> None:
        return None

    def append_event(self, run_id: str, event_type: str, payload) -> None:
        return None

    def upsert_feedback(self, signature: str, status: str) -> None:
        self.feedback[signature] = status

    def get_feedback(self, signature: str):
        return self.feedback.get(signature)


class _FakeArtifacts:
    def output_report_path(self, run_id: str) -> str:
        return f"/tmp/{run_id}.xlsx"

    def download_url(self, run_id: str) -> str:
        return f"/param-compare-v2/download/{run_id}"

    def save_input_file(self, run_id: str, source_path: str) -> str:
        return source_path


class ResumeFlowV2TestCase(unittest.TestCase):
    def test_review_row_can_be_resumed_with_manual_decision(self) -> None:
        workflow = ParamCompareV2Workflow(
            legacy=_FakeLegacy(),
            state=_FakeState(),
            artifacts=_FakeArtifacts(),
        )

        with patch(
            "services.param_compare_v2.workflow.run_pipeline",
            return_value=[
                ComparisonRow(
                    product_id="2213",
                    canonical_family="power_w",
                    display_name="Teljesítmény",
                    excel_value="2500 W",
                    web_value="2500W",
                    status="REVIEW",
                    confidence=0.4,
                    review_action="ask_user",
                ),
                ComparisonRow(
                    product_id="2213",
                    canonical_family="weight_net_kg",
                    display_name="Súly",
                    excel_value="2 kg",
                    web_value="2 kg",
                    status="EGYEZIK",
                    confidence=0.95,
                ),
            ],
        ):
            result = workflow.start(
                StartRequest(
                    conversation_id="conv-v2-review",
                    user_request_text="csináld meg az összes ágaprító adatellenőrzését",
                    input_file_path="/tmp/input.xlsx",
                )
            )

            self.assertEqual(result.status, "waiting_for_user")
            self.assertIsNotNone(result.question)

            resumed = workflow.resume(
                ResumeRequest(
                    conversation_id="conv-v2-review",
                    user_request_text="eltérés",
                    decision="mismatch",
                )
            )

        self.assertEqual(resumed.status, "done")
        self.assertEqual(resumed.summary["mismatches"], 1)
        self.assertEqual(resumed.summary["matches"], 1)


if __name__ == "__main__":
    unittest.main()
