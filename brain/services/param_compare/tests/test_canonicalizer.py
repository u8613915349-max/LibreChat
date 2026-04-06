from __future__ import annotations

import unittest

from services.param_compare.matcher.canonicalizer import compare_normalized_values, normalize_value_for_key, parse_combined_noise, split_compound_value


class CanonicalizerTestCase(unittest.TestCase):
    def test_kw_and_w_are_normalized_to_same_power_unit(self) -> None:
        left = normalize_value_for_key("Teljesítmény", "2500 W", canonical_key="power_input_w")
        right = normalize_value_for_key("Teljesítmény", "2,5 kilowatt", canonical_key="power_input_w")
        self.assertEqual(left, "2500w")
        self.assertEqual(right, "2500w")

    def test_weight_pair_is_split_to_net_and_gross(self) -> None:
        pair = split_compound_value("Súly (kg)", "9,6/10,9")
        self.assertEqual(pair, [("weight_net_kg", "9.6"), ("weight_gross_kg", "10.9")])

    def test_weight_pair_brutto_netto_order(self) -> None:
        pair = split_compound_value("Súly bruttó/nettó", "9,8 / 8,9")
        self.assertEqual(pair, [("weight_gross_kg", "9.8"), ("weight_net_kg", "8.9")])

    def test_noise_triplet_split(self) -> None:
        triplet = split_compound_value("Zajszint - Lpa, Lwa, K", "84/94/3")
        self.assertEqual(
            triplet,
            [("noise_lpa_db", "84"), ("noise_lwa_db", "94"), ("noise_k_db", "3")],
        )

    def test_parse_combined_noise_handles_commas_and_spacing(self) -> None:
        triplet = parse_combined_noise("Lpa, Lwa, K (dB)", "96,7 / 104,5 / 3")
        self.assertEqual(
            triplet,
            [("noise_lpa_db", "96.7"), ("noise_lwa_db", "104.5"), ("noise_k_db", "3")],
        )

    def test_electrical_input_is_normalized_in_single_canonical_form(self) -> None:
        value = normalize_value_for_key("Működési feszültség", "230V / 50Hz", canonical_key="electrical_input")
        self.assertEqual(value, "230v/50hz")

    def test_rpm_variants_normalize_to_same_value(self) -> None:
        left = normalize_value_for_key("Fordulatszám", "4500/perc", canonical_key="rpm_no_load")
        right = normalize_value_for_key("Fordulatszám", "4500 ford/perc", canonical_key="rpm_no_load")
        self.assertEqual(left, "4500rpm")
        self.assertEqual(right, "4500rpm")

    def test_electrical_with_tilde_separator_normalizes(self) -> None:
        value = normalize_value_for_key("Működési feszültség", "230V∼50Hz", canonical_key="electrical_input")
        self.assertEqual(value, "230v/50hz")

    def test_cutting_depth_pair_split(self) -> None:
        split = split_compound_value("Vágási mélység fába, fémbe", "80mm/10mm")
        self.assertEqual(split, [("cutting_depth_wood_mm", "80"), ("cutting_depth_metal_mm", "10")])

    def test_single_weight_does_not_auto_split_to_net_and_gross(self) -> None:
        split = split_compound_value("Gépsúly", "2 kg")
        self.assertIsNone(split)

    def test_feed_depth_value_normalization(self) -> None:
        left = normalize_value_for_key("Fogásmélység", "0+3 fokozatú előtolás", canonical_key="feed_depth_level")
        right = normalize_value_for_key("Fogásmélység", "I-III fokozatú előtolás", canonical_key="feed_depth_level")
        self.assertEqual(left, "0+3")
        self.assertEqual(right, "0+3")

    def test_baseplate_angle_normalization(self) -> None:
        left = normalize_value_for_key("Alaplap elfordítása", "2X0-45º", canonical_key="baseplate_angle_deg")
        right = normalize_value_for_key("Döntés szöge jobbra-balra", "45 fok", canonical_key="baseplate_angle_deg")
        self.assertEqual(left, "2x0-45deg")
        self.assertEqual(right, "2x0-45deg")

    def test_noise_pair_split_to_lpa_lwa(self) -> None:
        split = split_compound_value("Zajszint - Lpa, Lwa, (dB)", "103.5/110")
        self.assertEqual(split, [("noise_lpa_db", "103.5"), ("noise_lwa_db", "110")])

    def test_rpm_range_normalization(self) -> None:
        left = normalize_value_for_key("Fordulatszám", "5500–7500 ford/perc", canonical_key="rpm_no_load")
        right = normalize_value_for_key("Fordulatszám", "5500-7500", canonical_key="rpm_no_load")
        self.assertEqual(left, "5500-7500rpm")
        self.assertEqual(right, "5500-7500rpm")

    def test_dual_battery_voltage_normalization(self) -> None:
        value = normalize_value_for_key("Működési feszültség", "2X20V", canonical_key="electrical_input")
        self.assertEqual(value, "40v")

    def test_fuel_mix_ratio_normalization(self) -> None:
        value = normalize_value_for_key("Üzemanyag keverék", "01:25:00", canonical_key="fuel_mix_ratio")
        self.assertEqual(value, "1:25")

    def test_ambiguous_weight_sentence_prefers_gross_only(self) -> None:
        split = split_compound_value("Súly", "6 kg és 3.3 kg (9.3 kg)")
        self.assertEqual(split, [("weight_gross_kg", "9.3")])

    def test_fuel_type_normalization_collapses_benzin_variants(self) -> None:
        value = normalize_value_for_key("Üzemanyag", "benzin + 2T olaj keverék", canonical_key="fuel_type")
        self.assertEqual(value, "benzin")

    def test_ip_rating_normalization(self) -> None:
        left = normalize_value_for_key("Védettségi fokozat", "IPX4", canonical_key="ip_rating")
        right = normalize_value_for_key("Biztonsági besorolás", "IP X4", canonical_key="ip_rating")
        self.assertEqual(left, "ipx4")
        self.assertEqual(right, "ipx4")

    def test_shredding_mode_synonyms_normalize_to_same_value(self) -> None:
        left = normalize_value_for_key("Aprítás módja", "forgókéses", canonical_key="shredding_method")
        right = normalize_value_for_key("Aprítás módja", "forgókéssel", canonical_key="shredding_method")
        self.assertEqual(left, "forgokeses")
        self.assertEqual(right, "forgokeses")

    def test_shredding_mode_daralo_synonyms_normalize_to_same_value(self) -> None:
        left = normalize_value_for_key("Aprítás módja", "darálókéses", canonical_key="shredding_method")
        right = normalize_value_for_key("Aprítás módja", "darálókéssel", canonical_key="shredding_method")
        self.assertEqual(left, "daralokeses")
        self.assertEqual(right, "daralokeses")

    def test_collection_capacity_numeric_match_uses_normalized_liters(self) -> None:
        self.assertTrue(compare_normalized_values("collection_container_l", ["50l", "50l"]))
        self.assertFalse(compare_normalized_values("collection_container_l", ["50l", "45l"]))

    def test_noise_values_with_different_numbers_do_not_match(self) -> None:
        self.assertFalse(compare_normalized_values("noise_lpa_db", ["96.7", "95.5"]))


if __name__ == "__main__":
    unittest.main()
