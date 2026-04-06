from __future__ import annotations

import unittest

from services.param_compare_v2.splitters.combined_cut_depth_splitter import parse_combined_cut_depth


class CutDepthSplitterTestCase(unittest.TestCase):
    def test_cut_depth_split(self) -> None:
        pairs = parse_combined_cut_depth("Vágási mélység", "Fa 55mm, Fém 6mm")
        self.assertIn(("cut_depth_wood_mm", "55"), pairs)
        self.assertIn(("cut_depth_metal_mm", "6"), pairs)


if __name__ == "__main__":
    unittest.main()
