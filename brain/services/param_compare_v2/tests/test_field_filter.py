from __future__ import annotations

import unittest

from services.param_compare_v2.normalization.field_filter import (
    should_ignore_non_parameter_field,
    should_keep_parameter_claim,
)


class FieldFilterTestCase(unittest.TestCase):
    def test_non_parameter_filtered(self) -> None:
        self.assertTrue(should_ignore_non_parameter_field("Használati útmutató FONTOS!", "szöveg"))

    def test_prose_block_filtered(self) -> None:
        self.assertTrue(
            should_ignore_non_parameter_field(
                "A gép kapacitásának megfelelő átmérőjű ágak",
                "a fa fajtájától és állapotától függően",
            )
        )

    def test_valid_parameter_claim_kept(self) -> None:
        self.assertTrue(should_keep_parameter_claim("Max. aprítási átmérő", "45 mm"))

    def test_invalid_claim_not_kept(self) -> None:
        self.assertFalse(
            should_keep_parameter_claim(
                "Fontos biztonsági megjegyzés",
                "A készüléket csak rendeltetésszerűen használja",
            )
        )


if __name__ == "__main__":
    unittest.main()
