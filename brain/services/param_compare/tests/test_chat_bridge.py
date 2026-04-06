from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Optional
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.param_compare.chat_bridge import mount_param_compare_chat_bridge
from services.param_compare.models import StartRequest, WorkflowResult


class _FakeState:
    def get_active_waiting_run(self, conversation_id: str) -> None:
        return None

    def get_latest_run(self, conversation_id: str) -> SimpleNamespace | None:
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
            run_id="run-123",
            status="done",
            message="Elkészült a paraméter-összehasonlítás.",
            download_url="/param-compare/download/run-123",
            summary={
                "rows_total": 13,
                "mismatches": 0,
                "missing": 13,
            },
        )


class ChatBridgeTestCase(unittest.TestCase):
    def test_chat_bridge_starts_param_compare_without_attachments_and_returns_report_link(self) -> None:
        with patch("services.param_compare.chat_bridge.ParamCompareWorkflow", _FakeWorkflow):
            app = FastAPI()

            @app.post("/v1/chat/completions")
            async def fallback() -> dict[str, bool]:
                return {"fallback": True}

            mount_param_compare_chat_bridge(app)
            client = TestClient(app, base_url="http://127.0.0.1:8000")

            response = client.post(
                "/v1/chat/completions",
                json={
                    "messages": [
                        {
                            "role": "user",
                            "content": "csináld meg a 2213 paraméter összehasonlítását",
                        }
                    ],
                    "conversation_id": "conv-native-sheet",
                    "stream": False,
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["model"], "param-compare")

        content = payload["choices"][0]["message"]["content"]
        self.assertIn("Elkészült a paraméter-összehasonlítás.", content)
        self.assertIn("Riport letoltes:", content)
        self.assertIn("http://127.0.0.1:8000/param-compare/download/run-123", content)

        workflow = _FakeWorkflow.last_instance
        self.assertIsNotNone(workflow)
        self.assertIsNotNone(workflow.start_request)
        assert workflow is not None
        assert workflow.start_request is not None
        self.assertEqual(workflow.start_request.selection_mode, "sku")
        self.assertEqual(workflow.start_request.selected_items, ["2213"])
        self.assertEqual(workflow.start_request.attachments, [])
        self.assertIsNone(workflow.start_request.input_file_path)

    def test_chat_bridge_rerun_reuses_previous_param_compare_context(self) -> None:
        with patch("services.param_compare.chat_bridge.ParamCompareWorkflow", _FakeWorkflow):
            app = FastAPI()

            @app.post("/v1/chat/completions")
            async def fallback() -> dict[str, bool]:
                return {"fallback": True}

            mount_param_compare_chat_bridge(app)
            client = TestClient(app, base_url="http://127.0.0.1:8000")

            response = client.post(
                "/v1/chat/completions",
                json={
                    "messages": [
                        {
                            "role": "user",
                            "content": "csináld meg az összes dekopírfűrész paraméter összehasonlítását",
                        },
                        {
                            "role": "assistant",
                            "content": "Elkészült a paraméter-összehasonlítás.",
                        },
                        {
                            "role": "user",
                            "content": "csináld meg újra",
                        },
                    ],
                    "stream": False,
                },
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["model"], "param-compare")

        workflow = _FakeWorkflow.last_instance
        self.assertIsNotNone(workflow)
        self.assertIsNotNone(workflow.start_request)
        assert workflow is not None
        assert workflow.start_request is not None
        self.assertEqual(workflow.start_request.selection_mode, "sheet")
        self.assertEqual(workflow.start_request.selected_items, ["dekopírfűrész"])


if __name__ == "__main__":
    unittest.main()
