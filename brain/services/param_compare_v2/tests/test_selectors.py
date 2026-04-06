from __future__ import annotations

import unittest

from services.param_compare_v2.selectors import extract_explicit_google_sheet_source, parse_chat_request


class SelectorsV2TestCase(unittest.TestCase):
    def test_apritogep_alias_maps_to_agaprito_sheet(self) -> None:
        selection_mode, selected_items = parse_chat_request("csináld meg az összes aprítógép adatellenőrzését")
        self.assertEqual(selection_mode, "sheet")
        self.assertEqual(selected_items, ["ágaprító"])

    def test_extracts_google_sheet_url_and_gid_without_breaking_sheet_selection(self) -> None:
        text = (
            "csináld meg az összes aprítógép adatellenőrzését "
            "https://docs.google.com/spreadsheets/d/1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8/edit#gid=123456"
        )

        source, gid = extract_explicit_google_sheet_source(text)
        selection_mode, selected_items = parse_chat_request(text)

        self.assertEqual(
            source,
            "https://docs.google.com/spreadsheets/d/1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8/edit#gid=123456",
        )
        self.assertEqual(gid, "123456")
        self.assertEqual(selection_mode, "sheet")
        self.assertEqual(selected_items, ["ágaprító"])

    def test_extracts_raw_google_sheet_id_without_breaking_sheet_selection(self) -> None:
        text = "csináld meg az összes aprítógép adatellenőrzését 1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8"

        source, gid = extract_explicit_google_sheet_source(text)
        selection_mode, selected_items = parse_chat_request(text)

        self.assertEqual(source, "1qtPNLhoaqXDzIdu19vEJhQKkgq28fThH71c8dRDljj8")
        self.assertIsNone(gid)
        self.assertEqual(selection_mode, "sheet")
        self.assertEqual(selected_items, ["ágaprító"])


if __name__ == "__main__":
    unittest.main()
