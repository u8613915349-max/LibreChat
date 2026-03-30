from __future__ import annotations

import unittest

from services.param_compare_v2.selectors import parse_chat_request


class SelectorsV2TestCase(unittest.TestCase):
    def test_apritogep_alias_maps_to_agaprito_sheet(self) -> None:
        selection_mode, selected_items = parse_chat_request("csináld meg az összes aprítógép adatellenőrzését")
        self.assertEqual(selection_mode, "sheet")
        self.assertEqual(selected_items, ["ágaprító"])


if __name__ == "__main__":
    unittest.main()
