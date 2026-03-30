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

    def test_maps_unlabeled_voltage_frequency_value(self) -> None:
        self.assertEqual(canonical_param_family("230V~ /", "50 Hz"), "voltage_freq")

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
            ("Maximális ág vastagság", "4.5 cm"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "max_branch_diameter_mm")

    def test_maps_shredding_mode_variants(self) -> None:
        variants = [
            ("Aprítás módja", "forgókéssel"),
            ("Aprítás módja", "forgókéses"),
            ("Aprítás módja", "csillagkerekes"),
        ]
        for label, value in variants:
            self.assertEqual(canonical_param_family(label, value), "shredding_mode")

    def test_single_weight_goes_to_net(self) -> None:
        self.assertEqual(canonical_param_family("Súly", "19,2 kg"), "weight_net_kg")

    def test_weight_net_and_gross_stay_separate(self) -> None:
        self.assertEqual(canonical_param_family("Súly nettó", "19,2 kg"), "weight_net_kg")
        self.assertEqual(canonical_param_family("Súly bruttó", "21,0 kg"), "weight_gross_kg")


if __name__ == "__main__":
    unittest.main()
