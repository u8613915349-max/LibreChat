from __future__ import annotations

import unittest

from services.param_compare_v2.splitters.combined_weight_splitter import parse_combined_weight


class WeightSplitterTestCase(unittest.TestCase):
    def test_single_weight_goes_to_net(self) -> None:
        self.assertEqual(parse_combined_weight("Súly", "2 kg"), [("weight_net_kg", "2")])

    def test_two_weights_split_to_net_and_gross(self) -> None:
        self.assertEqual(
            parse_combined_weight("Súly nettó/bruttó", "17,0 kg / 18,5 kg"),
            [("weight_net_kg", "17,0"), ("weight_gross_kg", "18,5")],
        )

    def test_two_weights_split_to_gross_and_net_when_label_order_is_gross_first(self) -> None:
        self.assertEqual(
            parse_combined_weight("Súly bruttó/nettó", "9,8 kg / 8,9 kg"),
            [("weight_gross_kg", "9,8"), ("weight_net_kg", "8,9")],
        )

    def test_single_gross_weight_stays_gross(self) -> None:
        self.assertEqual(parse_combined_weight("Súly bruttó", "2,1 kg"), [("weight_gross_kg", "2,1")])

    def test_meta_description_does_not_become_weight_rows(self) -> None:
        self.assertEqual(
            parse_combined_weight(
                "Meta leírás",
                "A Hyundai HYD-10,8V akkus fúró-csavarozó 20Nm nyomatékkal és mindössze 1 kg tömeggel.",
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
