from __future__ import annotations

import unittest

from services.param_compare.extractors.pdf_image_extractor import _select_page_indexes


class PDFImageExtractorTestCase(unittest.TestCase):
    def test_selects_all_pages_when_short_document(self) -> None:
        self.assertEqual(_select_page_indexes(total_pages=4, max_pages=6), [0, 1, 2, 3])

    def test_selects_evenly_spread_pages_for_long_document(self) -> None:
        indexes = _select_page_indexes(total_pages=19, max_pages=6)
        self.assertEqual(indexes[0], 0)
        self.assertEqual(indexes[-1], 18)
        self.assertEqual(len(indexes), 6)
        self.assertEqual(indexes, sorted(indexes))
        self.assertEqual(indexes[:3], [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
