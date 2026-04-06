from __future__ import annotations

import json
import unittest

from services.param_compare_v2.normalization.value_normalizer import normalize_claim, normalize_value
from services.param_compare_v2.types.evidence import RawClaim


class ValueNormalizerTestCase(unittest.TestCase):
    def test_voltage_freq_variants_normalize_to_same_structure(self) -> None:
        variants = [
            "230V / 50Hz",
            "230 V~ / 50 Hz",
            "230V~50Hz",
        ]
        normalized = [
            normalize_value("voltage_freq", raw, raw_label="Feszültség").normalized_value for raw in variants
        ]
        self.assertEqual(normalized[0], normalized[1])
        self.assertEqual(normalized[1], normalized[2])
        self.assertEqual(json.loads(normalized[0] or "{}"), {"frequency_hz": 50.0, "voltage_v": 230.0})

    def test_operating_voltage_normalizes_to_voltage_only(self) -> None:
        result = normalize_value("operating_voltage_v", "16 V", raw_label="Működési feszültség")
        self.assertEqual(result.numeric_value, 16.0)
        self.assertEqual(result.unit, "v")
        self.assertEqual(result.normalized_value, "16")
        self.assertEqual(result.structured_value, {"voltage_v": 16.0})

    def test_charger_frequency_normalizes_to_frequency_only(self) -> None:
        result = normalize_value("charger_frequency_hz", "50 Hz", raw_label="Töltési frekvencia")
        self.assertEqual(result.numeric_value, 50.0)
        self.assertEqual(result.unit, "hz")
        self.assertEqual(result.normalized_value, "50")
        self.assertEqual(result.structured_value, {"frequency_hz": 50.0})

    def test_voltage_and_frequency_normalize_when_unit_is_only_in_label(self) -> None:
        voltage = normalize_value("charger_input_voltage_v", "240", raw_label="Töltési feszültség bemenet (V)")
        frequency = normalize_value("charger_frequency_hz", "50", raw_label="Töltési frekvencia (Hz)")

        self.assertEqual(voltage.numeric_value, 240.0)
        self.assertEqual(voltage.unit, "v")
        self.assertEqual(voltage.normalized_value, "240")
        self.assertEqual(voltage.structured_value, {"voltage_v": 240.0})

        self.assertEqual(frequency.numeric_value, 50.0)
        self.assertEqual(frequency.unit, "hz")
        self.assertEqual(frequency.normalized_value, "50")
        self.assertEqual(frequency.structured_value, {"frequency_hz": 50.0})

    def test_battery_count_normalizes_to_count_only(self) -> None:
        result = normalize_value("battery_count", "2 db", raw_label="Akkumulátorok száma")
        self.assertEqual(result.numeric_value, 2.0)
        self.assertEqual(result.unit, "db")
        self.assertEqual(result.normalized_value, "2")

    def test_torque_normalizes_to_nm(self) -> None:
        result = normalize_value("torque_nm", "42 Nm", raw_label="Forgatónyomaték")
        self.assertEqual(result.numeric_value, 42.0)
        self.assertEqual(result.unit, "nm")
        self.assertEqual(result.normalized_value, "42")

    def test_torque_stage_count_uses_total_stage_count(self) -> None:
        result = normalize_value("torque_stage_count", "18+1 (fúrás)", raw_label="Nyomaték szabályzás")
        self.assertEqual(result.numeric_value, 19.0)
        self.assertEqual(result.unit, "stage")
        self.assertEqual((result.structured_value or {}).get("torque_stages"), 18)
        self.assertEqual((result.structured_value or {}).get("extra_stages"), 1)

    def test_motor_type_normalizes_semantically(self) -> None:
        result = normalize_value("motor_type", "Szénkefés", raw_label="Motor típus")
        self.assertEqual(result.normalized_value, "szenkefes")

    def test_baseplate_angle_variants(self) -> None:
        simple = normalize_value("baseplate_angle", "0-45°", raw_label="Alaplap eldöntés")
        simple_alt = normalize_value("baseplate_angle", "0-45º", raw_label="Alaplap eldöntés")
        bidir_a = normalize_value("baseplate_angle", "2x0-45°", raw_label="Alaplap eldöntés")
        bidir_b = normalize_value("baseplate_angle", "2X0-45º", raw_label="Alaplap eldöntés")

        self.assertEqual(simple.normalized_value, simple_alt.normalized_value)
        self.assertEqual(json.loads(simple.normalized_value or "{}"), {"bidirectional": False, "max_deg": 45.0, "min_deg": 0.0})
        self.assertEqual(json.loads(bidir_a.normalized_value or "{}"), {"bidirectional": True, "max_deg": 45.0, "min_deg": 0.0})
        self.assertEqual(bidir_a.normalized_value, bidir_b.normalized_value)

    def test_pendulum_orbital_setting_variants(self) -> None:
        plus = normalize_value("pendulum_orbital_setting", "0+3 fokozatú előtolás", raw_label="Fogásmélység")
        roman = normalize_value("pendulum_orbital_setting", "I-III fokozatú előtolás", raw_label="Fogásmélység")
        none_value = normalize_value("pendulum_orbital_setting", "előtolás nincs", raw_label="Fogásmélység")

        self.assertEqual(json.loads(plus.normalized_value or "{}"), {"levels": 3, "mode": "range"})
        self.assertEqual(json.loads(roman.normalized_value or "{}"), {"levels": 3, "mode": "range"})
        self.assertEqual(json.loads(none_value.normalized_value or "{}"), {"levels": 0, "mode": "none"})

    def test_noise_lpa_dba_variants(self) -> None:
        a = normalize_value("noise_lpa_dba", "84 dB(A)", raw_label="Lpa")
        b = normalize_value("noise_lpa_dba", "84 dB (A)", raw_label="Lpa")
        self.assertEqual(a.numeric_value, 84.0)
        self.assertEqual(a.unit, "dba")
        self.assertEqual(a.normalized_value, b.normalized_value)

    def test_weight_net_kg_variants(self) -> None:
        a = normalize_value("weight_net_kg", "19,2 kg", raw_label="Súly")
        b = normalize_value("weight_net_kg", "19.2kg", raw_label="Súly")
        self.assertEqual(a.numeric_value, 19.2)
        self.assertEqual(a.numeric_value, b.numeric_value)
        self.assertEqual(a.unit, "kg")

    def test_split_claim_preserves_canonical_family(self) -> None:
        claim = RawClaim(
            source="web",
            product_id="2235",
            raw_label="Súly nettó",
            raw_value="1.2",
            extra={"canonical_family": "weight_net_kg", "split_from": "Súly kg (nettó/bruttó)"},
        )
        normalized = normalize_claim(claim)
        self.assertEqual(normalized.canonical_family, "weight_net_kg")
        self.assertEqual(normalized.numeric_value, 1.2)

    def test_cut_depth_wood_mm_variants(self) -> None:
        a = normalize_value("cut_depth_wood_mm", "55mm", raw_label="Vágási mélység fába")
        b = normalize_value("cut_depth_wood_mm", "55 mm", raw_label="Vágási mélység fába")
        c = normalize_value("cut_depth_wood_mm", "Fa 55mm", raw_label="Vágási mélység")
        self.assertEqual(a.numeric_value, 55.0)
        self.assertEqual(a.numeric_value, b.numeric_value)
        self.assertEqual(b.numeric_value, c.numeric_value)
        self.assertEqual(a.unit, "mm")

    def test_collection_capacity_l_variants(self) -> None:
        a = normalize_value("collection_capacity_l", "50 L", raw_label="Gyűjtőtartály")
        b = normalize_value("collection_capacity_l", "50l", raw_label="Gyűjtőtartály")
        c = normalize_value("collection_capacity_l", "50 Liter", raw_label="Gyűjtőtartály")
        self.assertEqual(a.numeric_value, 50.0)
        self.assertEqual(a.numeric_value, b.numeric_value)
        self.assertEqual(b.numeric_value, c.numeric_value)
        self.assertEqual(a.unit, "l")

    def test_ip_rating_variants(self) -> None:
        a = normalize_value("ip_rating", "IPX4", raw_label="Védettség")
        b = normalize_value("ip_rating", "IP X4", raw_label="Védettség")
        c = normalize_value("ip_rating", "IP-X4", raw_label="Védettség")
        self.assertEqual(a.normalized_value, "IPX4")
        self.assertEqual(a.normalized_value, b.normalized_value)
        self.assertEqual(b.normalized_value, c.normalized_value)

    def test_blade_clamp_system_variants(self) -> None:
        a = normalize_value("blade_clamp_system", "Gyorskioldós", raw_label="Fűrészlap rögzítés")
        b = normalize_value("blade_clamp_system", "Gyorskioldású fűrészlap rögzítés", raw_label="Fűrészlap rögzítés")
        c = normalize_value("blade_clamp_system", "Önzáró fűrészlap tokmány", raw_label="Fűrészlap rögzítés")
        self.assertEqual(a.normalized_value, "gyorskioldos")
        self.assertEqual(a.normalized_value, b.normalized_value)
        self.assertEqual(c.normalized_value, "onzaro+tokmany")

    def test_protection_class_variants(self) -> None:
        a = normalize_value("protection_class", "I. osztály", raw_label="Védettségi osztály")
        b = normalize_value("protection_class", "I (földelt hálózathoz)", raw_label="Védettségi osztály")
        self.assertEqual(a.normalized_value, "CLASS_I")
        self.assertEqual(a.normalized_value, b.normalized_value)

    def test_shredding_mode_variants(self) -> None:
        a = normalize_value("shredding_mode", "forgókéssel", raw_label="Aprítás módja")
        b = normalize_value("shredding_mode", "forgókéses", raw_label="Aprítás módja")
        c = normalize_value("shredding_mode", "csillagkerekes", raw_label="Aprítás módja")
        self.assertEqual(a.normalized_value, "forgokeses")
        self.assertEqual(a.normalized_value, b.normalized_value)
        self.assertEqual(c.normalized_value, "csillagkerekes")

    def test_max_branch_diameter_mm_variants(self) -> None:
        a = normalize_value("max_branch_diameter_mm", "45 mm", raw_label="Maximális ág átmérő")
        b = normalize_value("max_branch_diameter_mm", "4,5 cm", raw_label="Maximális befogadó átmérő")
        self.assertEqual(a.numeric_value, 45.0)
        self.assertEqual(b.numeric_value, 45.0)

    def test_max_chuck_capacity_mm_variants(self) -> None:
        a = normalize_value("max_chuck_capacity_mm", "10 mm", raw_label="Befogható legnagyobb")
        b = normalize_value("max_chuck_capacity_mm", "10", raw_label="Befogató legnagyobb ∅ (mm)")
        c = normalize_value("max_chuck_capacity_mm", "10 mm", raw_label="Befogható legnagyobb Ø")
        self.assertEqual(a.numeric_value, 10.0)
        self.assertEqual(a.unit, "mm")
        self.assertEqual(a.numeric_value, b.numeric_value)
        self.assertEqual(b.numeric_value, c.numeric_value)

    def test_packaging_mm_variants(self) -> None:
        a = normalize_value("packaging_mm", "610X340X325", raw_label="Csomagolás (mm)")
        b = normalize_value("packaging_mm", "610x340x325 mm", raw_label="Dobozméret")
        self.assertEqual(a.normalized_value, "610x340x325")
        self.assertEqual(a.normalized_value, b.normalized_value)
        self.assertEqual((a.structured_value or {}).get("dimensions_mm"), [610.0, 340.0, 325.0])

    def test_structured_family_does_not_collapse_to_first_number(self) -> None:
        result = normalize_value("baseplate_angle", "2x0-45°", raw_label="Alaplap eldöntés")
        self.assertIsNotNone(result.structured_value)
        self.assertIn("max_deg", result.structured_value or {})
        self.assertNotEqual(result.normalized_value, "2")
        self.assertNotEqual(result.normalized_value, "0")


if __name__ == "__main__":
    unittest.main()
