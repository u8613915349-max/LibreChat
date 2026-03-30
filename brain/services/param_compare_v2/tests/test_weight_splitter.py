from __future__ import annotations

import unittest

from services.param_compare_v2.splitters.combined_weight_splitter import parse_combined_weight


class WeightSplitterTestCase(unittest.TestCase):
    def test_single_weight_goes_to_net(self) -> None:
        self.assertEqual(parse_combined_weight("Súly", "2 kg"), [("weight_net_kg", "2")])


if __name__ == "__main__":
    unittest.main()
