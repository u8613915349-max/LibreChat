from __future__ import annotations

import unittest
from typing import Optional
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.param_compare_v2.chat_bridge import mount_param_compare_v2_chat_bridge
from services.param_compare_v2.models import ReviewQuestionPayload, StartRequest, WorkflowResult


class _FakeState:
    def get_active_waiting_run(self, conversation_id: str):
        return None


class _FakeWorkflow:
    last_instance: Optional["_FakeWorkflow"] = None

    def __init__(self) -> None:
        self.state = _FakeState()
        self.start_request: Optional[StartRequest] = None
        _FakeWorkflow.last_instance = self

    def start(self, req: StartRequest) -> WorkflowResult:
        self.start_request = req
        return WorkflowResult(
            run_id="run-v2-123",
            status="done",
            message="Elkészült az adatellenőrzés.",
            download_url="/param-compare-v2/download/run-v2-123",
            summary={"rows_total": 10, "matches": 6, "mismatches": 1, "missing": 2, "review": 1},
        )


class ChatBridgeV2TestCase(unittest.TestCase):
    def test_v2_bridge_intercepts_adatellenorzes_request(self) -> None:
        with patch("services.param_compare_v2.chat_bridge.ParamCompareV2Workflow", _FakeWorkflow):
            app = FastAPI()

            @app.post("/v1/chat/completions")
            async def fallback() -> dict[str, bool]:
                return {"fallback": True}

            mount_param_compare_v2_chat_bridge(app)
            client = TestClient(app, base_url="http://127.0.0.1:8000")

            response = client.post(
                "/v1/chat/completions",
                json={
                    "messages": [
                        {
                            "role": "user",
                            "content": "csináld meg az összes aprítógép adatellenőrzését",
                        }
                    ],
                    "stream": False,
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["model"], "param-compare-v2")
        workflow = _FakeWorkflow.last_instance
        self.assertIsNotNone(workflow)
        self.assertIsNotNone(workflow.start_request)
        assert workflow is not None
        assert workflow.start_request is not None
        self.assertEqual(workflow.start_request.selection_mode, "sheet")
        self.assertEqual(workflow.start_request.selected_items, ["ágaprító"])

    def test_v2_bridge_resumes_waiting_review(self) -> None:
        class _WaitingState:
            def get_active_waiting_run(self, conversation_id: str):
                return object()

        class _ResumeWorkflow(_FakeWorkflow):
            def __init__(self) -> None:
                super().__init__()
                self.state = _WaitingState()

            def resume(self, req):
                return WorkflowResult(
                    run_id="run-v2-waiting",
                    status="waiting_for_user",
                    message="Review szükséges",
                    question=ReviewQuestionPayload(
                        run_id="run-v2-waiting",
                        product_id="2213",
                        canonical_family="power_w",
                        display_name="Teljesítmény",
                        prompt="Review szükséges",
                    ),
                )

        with patch("services.param_compare_v2.chat_bridge.ParamCompareV2Workflow", _ResumeWorkflow):
            app = FastAPI()

            @app.post("/v1/chat/completions")
            async def fallback() -> dict[str, bool]:
                return {"fallback": True}

            mount_param_compare_v2_chat_bridge(app)
            client = TestClient(app, base_url="http://127.0.0.1:8000")

            response = client.post(
                "/v1/chat/completions",
                json={
                    "messages": [
                        {
                            "role": "user",
                            "content": "igen",
                        }
                    ],
                    "conversation_id": "conv-waiting",
                    "stream": False,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["model"], "param-compare-v2")


if __name__ == "__main__":
    unittest.main()
