from __future__ import annotations

import unittest

from services.param_compare_v2.matching.family_mapper import canonical_param_family


class FamilyMapperTestCase(unittest.TestCase):
    def test_maps_collection_capacity_variants(self) -> None:
        variants = [
            ("Gyűjtő doboz", "60 L"),
            ("Gyűjtődoboz", "55 liter"),
            ("Gyűjtő zsák", "50 L"),
            ("Gyűjtőzsák", "45 l"),
            ("Gyűjtőtartály", "60"),
            ("Gy\x04jt\x05 zsák", "45 Liter"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "collection_capacity_l")

    def test_collection_capacity_does_not_match_parts_list_numbers(self) -> None:
        self.assertIsNone(canonical_param_family("Gyűjtőláda", "5"))
        self.assertIsNone(canonical_param_family("Gyűjtőláda zárószerkezet", "7"))

    def test_maps_unlabeled_voltage_frequency_value(self) -> None:
        self.assertEqual(canonical_param_family("230V~ /", "50 Hz"), "voltage_freq")

    def test_maps_operating_voltage_separately(self) -> None:
        self.assertEqual(canonical_param_family("Működési feszültség", "16 V"), "operating_voltage_v")

    def test_maps_charger_input_voltage_separately(self) -> None:
        self.assertEqual(canonical_param_family("Töltő feszültség bemenet", "230V"), "charger_input_voltage_v")
        self.assertEqual(canonical_param_family("Töltési feszültség bemenet (V)", "240"), "charger_input_voltage_v")

    def test_maps_charger_frequency_separately(self) -> None:
        self.assertEqual(canonical_param_family("Töltési frekvencia", "50 Hz"), "charger_frequency_hz")
        self.assertEqual(canonical_param_family("Töltési frekvencia (Hz)", "50"), "charger_frequency_hz")

    def test_maps_battery_count_from_explicit_count_label(self) -> None:
        self.assertEqual(canonical_param_family("Akkumulátorok száma", "2 db"), "battery_count")

    def test_maps_torque_variants(self) -> None:
        self.assertEqual(canonical_param_family("Forgatónyomaték", "42 Nm"), "torque_nm")

    def test_maps_torque_stage_variants(self) -> None:
        self.assertEqual(canonical_param_family("Nyomaték szabályzás", "18+1 (fúrás)"), "torque_stage_count")
        self.assertEqual(canonical_param_family("Nyomaték", "16+1 (a fúrás)"), "torque_stage_count")

    def test_maps_motor_type(self) -> None:
        self.assertEqual(canonical_param_family("Motor típus", "Szénkefés"), "motor_type")
        self.assertEqual(canonical_param_family("Motor", "Szénkefés"), "motor_type")

    def test_maps_ip_rating_variants(self) -> None:
        variants = [
            ("IP X4", ""),
            ("IPX4", ""),
            ("Biztonsági besorolás", "IP X4"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "ip_rating")

    def test_maps_protection_class_without_mixing_ip(self) -> None:
        variants = [
            ("Védettségi osztály", "I (földelt hálózathoz)"),
            ("Védettségi osztály", "I. osztály"),
            ("Biztonsági besorolás", "I. osztály"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "protection_class")

    def test_maps_noise_lwa_variants(self) -> None:
        variants = [
            ("Hangteljesítmény LWA", "94 dB(A)"),
            ("Hangteljesítmény LWA", "103.8 dB (A)"),
            ("Lwa", "101 dB(A)"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "noise_lwa_dba")

    def test_maps_max_branch_diameter_variants(self) -> None:
        variants = [
            ("Maximális ág átmérő", "45 mm"),
            ("Maximális befogadó átmérő", "45mm"),
            ("Max befogadó átmér", "45 mm"),
            ("Maximális befogadó átmér\x05", "45 mm"),
            ("Maximális ág vastagság", "4.5 cm"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "max_branch_diameter_mm")

    def test_maps_max_chuck_capacity_variants(self) -> None:
        variants = [
            ("Befogható legnagyobb", "10 mm"),
            ("Befogató legnagyobb", "10 mm"),
            ("Befogható legnagyobb Ø", "10 mm"),
            ("Befogató legnagyobb ø (mm)", "10"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "max_chuck_capacity_mm")

    def test_maps_shredding_mode_variants(self) -> None:
        variants = [
            ("Aprítás módja", "forgókéssel"),
            ("Aprítás módja", "forgókéses"),
            ("Aprítás módja", "csillagkerekes"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "shredding_mode")

    def test_package_rows_do_not_map_to_voltage_frequency(self) -> None:
        self.assertIsNone(
            canonical_param_family(
                "PACKAGE INCLUDES",
                "2 × 16 V / 1500 mAh Li-ion battery\n1 × 230 V / 50Hz charger",
            )
        )

    def test_packaging_type_does_not_map_to_packaging_mm(self) -> None:
        self.assertIsNone(canonical_param_family("Csomagolás", "Koffer"))

    def test_raw_battery_package_variants_do_not_map_directly(self) -> None:
        self.assertIsNone(canonical_param_family("Akkumulátor", "16V/1500mAh"))
        self.assertIsNone(canonical_param_family("Akkumulátor", "2db/16V/1500mAh"))

    def test_single_weight_goes_to_net(self) -> None:
        self.assertEqual(canonical_param_family("Súly", "19,2 kg"), "weight_net_kg")

    def test_weight_net_and_gross_stay_separate(self) -> None:
        self.assertEqual(canonical_param_family("Súly nettó", "19,2 kg"), "weight_net_kg")
        self.assertEqual(canonical_param_family("Súly bruttó", "21,0 kg"), "weight_gross_kg")


if __name__ == "__main__":
    unittest.main()
