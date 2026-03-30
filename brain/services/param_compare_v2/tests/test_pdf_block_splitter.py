from __future__ import annotations

import unittest

from services.param_compare_v2.splitters.pdf_block_splitter import split_pdf_parameter_block


class PdfBlockSplitterTestCase(unittest.TestCase):
    def test_fogasmelyseg_block_split(self) -> None:
        claims = split_pdf_parameter_block(
            "2213",
            [
                "Fogásmélység",
                "Előtolás: I-III fokozat",
                "Fa: 55 mm",
                "Fém: 6 mm",
            ],
            page=1,
        )
        labels = {(claim.raw_label, claim.raw_value) for claim in claims}
        self.assertIn(("Fogásmélység", "Előtolás: I-III fokozat"), labels)
        self.assertIn(("Vágási mélység fába", "Fa: 55 mm"), labels)
        self.assertIn(("Vágási mélység fémbe", "Fém: 6 mm"), labels)

    def test_ignores_prose_lines_without_parameter_signal(self) -> None:
        claims = split_pdf_parameter_block(
            "1397",
            [
                "A gép kapacitásának megfelelő átmérőjű ágak",
                "a fa fajtájától és állapotától függően",
                "Fontos biztonsági figyelmeztetés",
            ],
            page=2,
        )
        self.assertEqual(claims, [])

    def test_parses_adjacent_label_value_pair(self) -> None:
        claims = split_pdf_parameter_block(
            "2213",
            [
                "Névleges teljesítmény",
                "2500 W",
            ],
            page=1,
        )
        labels = {(claim.raw_label, claim.raw_value) for claim in claims}
        self.assertIn(("Névleges teljesítmény", "2500 W"), labels)

    def test_does_not_cross_pair_two_self_contained_lines(self) -> None:
        claims = split_pdf_parameter_block(
            "2213",
            [
                "Védettségi osztály I. osztály",
                "Hangteljesítmény LWA 103.8 dB (A)",
            ],
            page=1,
        )
        labels = {(claim.raw_label, claim.raw_value) for claim in claims}
        self.assertIn(("Védettségi osztály", "I. osztály"), labels)
        self.assertIn(("Hangteljesítmény LWA", "103.8 dB (A)"), labels)
        self.assertNotIn(("Védettségi osztály I. osztály", "Hangteljesítmény LWA 103.8 dB (A)"), labels)

    def test_parses_db_a_with_space_variant(self) -> None:
        claims = split_pdf_parameter_block(
            "2213",
            [
                "Hangnyomásszint LpA 95.5 dB (A)",
            ],
            page=1,
        )
        labels = {(claim.raw_label, claim.raw_value) for claim in claims}
        self.assertIn(("Hangnyomásszint LpA", "95.5 dB (A)"), labels)


if __name__ == "__main__":
    unittest.main()
