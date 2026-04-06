from __future__ import annotations

import unittest
import tempfile
from unittest.mock import Mock, patch

from services.drive_connector.client import DriveConnectorError, DriveConnectorNotConfigured
from services.param_compare.models import FieldRecord
from services.param_compare.models import StartRequest
from services.param_compare.workflow import ParamCompareWorkflow, _clone_pdf_fields_as_web, _is_web_snapshot_pdf_url


class WorkflowSourcesTestCase(unittest.TestCase):
    def _workflow(self) -> ParamCompareWorkflow:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        env_patch = patch.dict("os.environ", {"PARAM_COMPARE_DATA_ROOT": temp_dir.name}, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        workflow = ParamCompareWorkflow()
        self.addCleanup(workflow.state.client.close)
        return workflow

    def test_detects_web_snapshot_pdf_urls(self) -> None:
        self.assertTrue(
            _is_web_snapshot_pdf_url(
                "https://barkacsgep.com/feltoltesek/hasznalati/Web-HYD-524A-apritogep-nyomtatasra.pdf"
            )
        )
        self.assertTrue(
            _is_web_snapshot_pdf_url(
                "https://barkacsgep.com/feltoltesek/hasznalati/Web-HYD-728-apritogep%20-%20G.pdf"
            )
        )
        self.assertFalse(
            _is_web_snapshot_pdf_url(
                "https://barkacsgep.com/feltoltesek/hasznalati/HYD-525A-hasznalati-utasitas.pdf"
            )
        )

    def test_clones_pdf_fields_as_web_fields(self) -> None:
        pdf_fields = [
            FieldRecord(
                source_type="pdf",
                source_label="PDF",
                raw_name="Teljesítmény",
                raw_value="2,5 kilowatt",
                normalized_name="teljesitmeny",
                normalized_value="2500w",
                canonical_key="power_input_w",
                family="power_input_w",
                confidence=0.76,
            )
        ]

        cloned = _clone_pdf_fields_as_web(pdf_fields)

        self.assertEqual(len(cloned), 1)
        self.assertEqual(cloned[0].source_type, "web")
        self.assertEqual(cloned[0].source_label, "Web PDF")
        self.assertEqual(cloned[0].raw_name, "Teljesítmény")
        self.assertEqual(cloned[0].raw_value, "2,5 kilowatt")
        self.assertEqual(cloned[0].canonical_key, "power_input_w")

    def test_start_returns_drive_network_error_instead_of_missing_file_message(self) -> None:
        workflow = self._workflow()

        with patch(
            "services.param_compare.workflow.get_drive_connector_client",
            side_effect=DriveConnectorError("Google Drive API request failed: [Errno 101] Network is unreachable"),
        ):
            result = workflow.start(
                StartRequest(
                    conversation_id="conv-drive-error",
                    user_request_text="csináld meg az összes ágaprító paraméterösszehasonlítását",
                    selection_mode="sheet",
                    selected_items=["ágaprító"],
                    attachments=[],
                )
            )

        self.assertEqual(result.status, "error")
        assert result.message is not None
        self.assertIn("Google Drive", result.message)
        self.assertIn("brain", result.message)
        self.assertNotIn("Nem találom a feltöltött forrás", result.message)

    def test_start_keeps_missing_file_message_for_real_missing_file(self) -> None:
        workflow = self._workflow()

        with patch("services.param_compare.workflow.get_drive_connector_client", side_effect=DriveConnectorNotConfigured()):
            result = workflow.start(
                StartRequest(
                    conversation_id="conv-no-drive",
                    user_request_text="csináld meg az összes ágaprító paraméterösszehasonlítását",
                    selection_mode="sheet",
                    selected_items=["ágaprító"],
                    attachments=[],
                )
            )

        self.assertEqual(result.status, "error")
        self.assertEqual(
            result.message,
            "Nem találtam a Google Drive-ban olyan Google Sheet forrást, ami tartalmazza a kiválasztott lapot: ágaprító.",
        )

    def test_sheet_selection_does_not_fall_back_to_recent_excel(self) -> None:
        workflow = self._workflow()

        with patch("services.param_compare.workflow.get_drive_connector_client", side_effect=DriveConnectorNotConfigured()):
            with patch.object(workflow, "_resolve_recent_user_excel", return_value={"path": "/tmp/fallback.xlsx", "source": "recent"}):
                result = workflow.start(
                    StartRequest(
                        conversation_id="conv-sheet-no-fallback",
                        user_request_text="csináld meg az összes dekopírfűrész paraméterösszehasonlítását",
                        selection_mode="sheet",
                        selected_items=["dekopírfűrész"],
                        attachments=[],
                        user_id="user-1",
                    )
                )

        self.assertEqual(result.status, "error")
        self.assertEqual(
            result.message,
            "Nem találtam a Google Drive-ban olyan Google Sheet forrást, ami tartalmazza a kiválasztott lapot: dekopírfűrész.",
        )

    def test_sheet_selection_stops_after_first_matching_google_sheet(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_google_sheets.return_value = [
            {"id": "sheet-1", "name": "elso"},
            {"id": "sheet-2", "name": "masodik"},
            {"id": "sheet-3", "name": "harmadik"},
        ]
        build_google_sheet_ref = Mock(
            side_effect=[
                {},
                {
                    "source": "drive_google_sheet",
                    "source_type": "google_sheet",
                    "file_id": "sheet-2",
                    "name": "masodik",
                    "score": 390,
                },
                AssertionError("A keresésnek meg kellett volna állnia az első jó találatnál."),
            ]
        )

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            with patch.object(workflow, "_build_google_sheet_ref", build_google_sheet_ref):
                result = workflow._resolve_google_sheet_input(
                    selection_mode="sheet",
                    selected_items=["ágaprító"],
                )

        self.assertEqual(result["file_id"], "sheet-2")
        self.assertEqual(build_google_sheet_ref.call_count, 2)

    def test_sheet_selection_limits_google_sheet_candidate_count(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_google_sheets.return_value = []

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            result = workflow._resolve_google_sheet_input(
                selection_mode="sheet",
                selected_items=["ágaprító"],
            )

        self.assertEqual(result, {})
        fake_client.list_google_sheets.assert_called_once_with(max_results=5)

    def test_explicit_google_sheet_url_bypasses_discovery_by_name(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_google_sheets.side_effect = AssertionError("Az explicit URL útvonal nem hívhat broad discovery-t.")
        fake_client.list_spreadsheet_tabs.return_value = {
            "file": {
                "id": "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
                "name": "Doboz_muszaki_adatok_",
                "mimeType": "application/vnd.google-apps.spreadsheet",
                "webViewLink": "https://docs.google.com/spreadsheets/d/1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8/edit",
            },
            "tabs": [
                {"title": "Ágaprító", "sheet_id": 12},
                {"title": "Fúró", "sheet_id": 13},
            ],
        }

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            result = workflow._resolve_input_file(
                direct_path=None,
                attachments=[],
                selection_mode="sheet",
                selected_items=["ágaprító"],
                explicit_spreadsheet_source=(
                    "https://docs.google.com/spreadsheets/d/"
                    "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8/edit#gid=12"
                ),
            )

        self.assertEqual(result["file_id"], "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8")
        self.assertEqual(result["target_tabs"], ["Ágaprító"])
        fake_client.list_google_sheets.assert_not_called()
        fake_client.list_spreadsheet_tabs.assert_called_once_with("1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8")

    def test_explicit_google_sheet_id_bypasses_discovery_by_name(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_google_sheets.side_effect = AssertionError("Az explicit Spreadsheet ID útvonal nem hívhat broad discovery-t.")
        fake_client.list_spreadsheet_tabs.return_value = {
            "file": {
                "id": "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
                "name": "Doboz_muszaki_adatok_",
                "mimeType": "application/vnd.google-apps.spreadsheet",
                "webViewLink": "https://docs.google.com/spreadsheets/d/1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8/edit",
            },
            "tabs": [
                {"title": "Ágaprító", "sheet_id": 12},
                {"title": "Fúró", "sheet_id": 13},
            ],
        }

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            result = workflow._resolve_input_file(
                direct_path=None,
                attachments=[],
                selection_mode="sheet",
                selected_items=["ágaprító"],
                explicit_spreadsheet_source="1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
            )

        self.assertEqual(result["file_id"], "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8")
        self.assertEqual(result["target_tabs"], ["Ágaprító"])
        fake_client.list_google_sheets.assert_not_called()
        fake_client.list_spreadsheet_tabs.assert_called_once_with("1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8")

    def test_explicit_spreadsheet_id_selects_matching_tab_without_gid_and_reads_only_that_tab(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_spreadsheet_tabs.return_value = {
            "file": {
                "id": "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
                "name": "Doboz_muszaki_adatok_",
                "mimeType": "application/vnd.google-apps.spreadsheet",
                "webViewLink": "https://docs.google.com/spreadsheets/d/1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8/edit",
            },
            "tabs": [
                {"title": "Ágaprító", "sheet_id": 12},
                {"title": "Fúró", "sheet_id": 13},
            ],
        }
        fake_client.get_google_sheet_grid.return_value = {"sheets": [{"title": "Ágaprító", "rows": []}]}

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            input_ref = workflow._resolve_input_file(
                direct_path=None,
                attachments=[],
                selection_mode="sheet",
                selected_items=["ágaprító"],
                explicit_spreadsheet_source="1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
            )
            with patch.object(workflow.reader, "iter_products_from_sheet_payloads", return_value=[]):
                workflow._iter_products_from_input_ref(input_ref, "sheet", ["ágaprító"])

        fake_client.get_google_sheet_grid.assert_called_once_with(
            file_id="1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8",
            sheet_names=["Ágaprító"],
        )

    def test_explicit_spreadsheet_returns_clarification_for_ambiguous_tabs(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_spreadsheet_tabs.return_value = {
            "file": {"id": "1sheetAmbiguous01234567890123456789", "name": "Ambiguous sheet"},
            "tabs": [
                {"title": "Ágaprító régi", "sheet_id": 12},
                {"title": "Ágaprító új", "sheet_id": 13},
            ],
        }

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            result = workflow.start(
                StartRequest(
                    conversation_id="conv-explicit-ambiguous",
                    user_request_text="csináld meg az összes ágaprító paraméterösszehasonlítását",
                    selection_mode="sheet",
                    selected_items=["ágaprító"],
                    explicit_spreadsheet_source="1sheetAmbiguous01234567890123456789",
                    attachments=[],
                )
            )

        self.assertEqual(result.status, "error")
        self.assertIn("több lehetséges lap", result.message)
        self.assertIn("Ágaprító régi", result.message)
        self.assertIn("Ágaprító új", result.message)

    def test_explicit_spreadsheet_returns_fast_error_for_invalid_id(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_spreadsheet_tabs.side_effect = DriveConnectorError("404 not found")

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            result = workflow.start(
                StartRequest(
                    conversation_id="conv-explicit-invalid",
                    user_request_text="csináld meg az összes ágaprító paraméterösszehasonlítását",
                    selection_mode="sheet",
                    selected_items=["ágaprító"],
                    explicit_spreadsheet_source="1invalidSheetId01234567890123456789",
                    attachments=[],
                )
            )

        self.assertEqual(result.status, "error")
        self.assertIn("megadott Google Sheetet", result.message)
        fake_client.list_spreadsheet_tabs.assert_called_once_with("1invalidSheetId01234567890123456789")

    def test_explicit_spreadsheet_returns_fast_error_when_no_matching_tab_exists(self) -> None:
        workflow = self._workflow()
        fake_client = Mock()
        fake_client.list_spreadsheet_tabs.return_value = {
            "file": {"id": "1sheetNoMatch01234567890123456789012", "name": "No match sheet"},
            "tabs": [
                {"title": "Fúró", "sheet_id": 12},
                {"title": "Láncfűrész", "sheet_id": 13},
            ],
        }

        with patch("services.param_compare.workflow.get_drive_connector_client", return_value=fake_client):
            result = workflow.start(
                StartRequest(
                    conversation_id="conv-explicit-no-match",
                    user_request_text="csináld meg az összes ágaprító paraméterösszehasonlítását",
                    selection_mode="sheet",
                    selected_items=["ágaprító"],
                    explicit_spreadsheet_source="1sheetNoMatch01234567890123456789012",
                    attachments=[],
                )
            )

        self.assertEqual(result.status, "error")
        self.assertIn("nem találtam a kéréshez illő lapot", result.message)


if __name__ == "__main__":
    unittest.main()
