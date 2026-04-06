from __future__ import annotations

import unittest
from unittest.mock import patch

from services.param_compare_v2.models import StartRequest, WorkflowResult
from services.param_compare_v2.workflow import ParamCompareV2Workflow


class _RecordingLegacy:
    def __init__(self) -> None:
        self.resolve_args = None
        self.resolve_kwargs = None

    def _resolve_input_file(self, *args, **kwargs):
        self.resolve_args = args
        self.resolve_kwargs = kwargs
        return {
            "source": "explicit_google_sheet",
            "source_type": "google_sheet",
            "file_id": "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
            "target_tabs": ["Ágaprító"],
            "tab_names": ["Ágaprító"],
        }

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
    def create_run(self, run) -> None:
        return None

    def replace_run(self, run) -> None:
        return None

    def get_active_waiting_run(self, conversation_id: str):
        return None

    def save_question(self, run_id: str, question) -> None:
        return None

    def append_event(self, run_id: str, event_type: str, payload) -> None:
        return None


class _FakeArtifacts:
    def save_input_file(self, run_id: str, source_path: str) -> str:
        return source_path

    def output_report_path(self, run_id: str) -> str:
        return f"/tmp/{run_id}.xlsx"

    def download_url(self, run_id: str) -> str:
        return f"/param-compare-v2/download/{run_id}"


class _CountingPDFFetcher:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch_bytes(self, url: str) -> bytes:
        self.calls.append(url)
        return b"%PDF-1.7"


class WorkflowDefaultSourceV2TestCase(unittest.TestCase):
    def test_start_uses_builtin_default_spreadsheet_source_for_normal_request(self) -> None:
        legacy = _RecordingLegacy()
        workflow = ParamCompareV2Workflow(
            legacy=legacy,
            state=_FakeState(),
            artifacts=_FakeArtifacts(),
        )

        with patch.object(
            workflow,
            "_process",
            return_value=WorkflowResult(run_id="run-v2-default", status="done", message="ok"),
        ):
            workflow.start(
                StartRequest(
                    conversation_id="conv-default-sheet",
                    user_request_text="csináld meg az összes aprítógép adatellenőrzését",
                )
            )

        self.assertIsNotNone(legacy.resolve_kwargs)
        assert legacy.resolve_kwargs is not None
        self.assertEqual(
            legacy.resolve_kwargs["explicit_spreadsheet_source"],
            "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
        )
        self.assertIsNone(legacy.resolve_kwargs["explicit_sheet_gid"])
        self.assertEqual(legacy.resolve_kwargs["selection_mode"], "sheet")
        self.assertEqual(legacy.resolve_kwargs["selected_items"], ["ágaprító"])

    def test_start_prefers_configured_default_spreadsheet_source_when_env_is_set(self) -> None:
        legacy = _RecordingLegacy()
        workflow = ParamCompareV2Workflow(
            legacy=legacy,
            state=_FakeState(),
            artifacts=_FakeArtifacts(),
        )

        with patch.dict("os.environ", {"PARAM_COMPARE_V2_DEFAULT_SPREADSHEET_ID": "1configuredSheetId01234567890123456"}):
            with patch.object(
                workflow,
                "_process",
                return_value=WorkflowResult(run_id="run-v2-default-env", status="done", message="ok"),
            ):
                workflow.start(
                    StartRequest(
                        conversation_id="conv-default-sheet-env",
                        user_request_text="csináld meg az összes aprítógép adatellenőrzését",
                    )
                )

        self.assertIsNotNone(legacy.resolve_kwargs)
        assert legacy.resolve_kwargs is not None
        self.assertEqual(
            legacy.resolve_kwargs["explicit_spreadsheet_source"],
            "1configuredSheetId01234567890123456",
        )

    def test_pdf_fetch_is_cached_only_within_a_single_run(self) -> None:
        pdf_fetcher = _CountingPDFFetcher()
        workflow = ParamCompareV2Workflow(
            legacy=_RecordingLegacy(),
            state=_FakeState(),
            artifacts=_FakeArtifacts(),
            pdf_fetcher=pdf_fetcher,
        )

        workflow._reset_fetch_cache()
        self.assertEqual(workflow._fetch_pdf_bytes("https://example.com/shared.pdf"), b"%PDF-1.7")
        self.assertEqual(workflow._fetch_pdf_bytes("https://example.com/shared.pdf"), b"%PDF-1.7")
        self.assertEqual(pdf_fetcher.calls, ["https://example.com/shared.pdf"])

        workflow._reset_fetch_cache()
        self.assertEqual(workflow._fetch_pdf_bytes("https://example.com/shared.pdf"), b"%PDF-1.7")
        self.assertEqual(
            pdf_fetcher.calls,
            ["https://example.com/shared.pdf", "https://example.com/shared.pdf"],
        )


if __name__ == "__main__":
    unittest.main()
