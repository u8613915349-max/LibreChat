from __future__ import annotations

import unittest

from services.param_compare_v2.extractors.pdf_extractor import _is_technical_candidate_block


class PdfExtractorTestCase(unittest.TestCase):
    def test_prose_block_is_not_technical_candidate(self) -> None:
        lines = [
            "A gép kapacitásának megfelelő átmérőjű ágak",
            "a fa fajtájától és állapotától függően",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_gfci_block_is_not_technical_candidate(self) -> None:
        lines = [
            "GFCI protected outlet required",
            "For safety reasons always use protective equipment",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_manual_warning_block_is_not_technical_candidate(self) -> None:
        lines = [
            "Használati útmutató FONTOS!",
            "A készüléket csak rendeltetésszerűen használja.",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_short_technical_block_is_technical_candidate(self) -> None:
        lines = [
            "Névleges teljesítmény",
            "2500 W",
        ]
        self.assertTrue(_is_technical_candidate_block(lines))

    def test_fogasmelyseg_block_is_technical_candidate(self) -> None:
        lines = [
            "Fogásmélység",
            "Előtolás: I-III fokozat",
            "Fa: 55 mm",
            "Fém: 6 mm",
        ]
        self.assertTrue(_is_technical_candidate_block(lines))


if __name__ == "__main__":
    unittest.main()
