from __future__ import annotations

import unittest

from services.param_compare.matcher.field_semantics import (
    IGNORE,
    MARKETING,
    PACKAGING,
    PICTOGRAM,
    TECHNICAL,
    canonical_param_family,
    classify_column,
    infer_field_family,
    is_technical_field,
    should_ignore_non_parameter_field,
)


class FieldSemanticsTestCase(unittest.TestCase):
    def test_classifies_non_technical_columns(self) -> None:
        self.assertEqual(classify_column("WEEE piktogram"), PICTOGRAM)
        self.assertEqual(classify_column("Felhasználási terület"), MARKETING)
        self.assertEqual(classify_column("Csomagolási méret"), PACKAGING)
        self.assertEqual(classify_column("SKU"), IGNORE)
        self.assertEqual(classify_column("Teljesítmény"), TECHNICAL)

    def test_infers_family_for_core_parameter_names(self) -> None:
        self.assertEqual(infer_field_family("Működési feszültség", "230 V / 50 Hz"), "electrical_input")
        self.assertEqual(infer_field_family("Gyűjtő doboz", "55 L"), "collection_container_l")
        self.assertEqual(infer_field_family("Üresjárati fordulatszám", "4500/perc"), "rpm_no_load")
        self.assertEqual(infer_field_family("Fa vágás", "(max) 65mm"), "cutting_depth_wood_mm")
        self.assertEqual(infer_field_family("Döntés szöge jobbra-balra", "45 fok"), "baseplate_angle_deg")
        self.assertEqual(infer_field_family("Fogásmélység", "0+3"), "feed_depth_level")
        self.assertEqual(infer_field_family("Hengerűrtartalom", "52 cm3"), "engine_displacement_cc")
        self.assertEqual(infer_field_family("Menet", "M10x1,25"), "thread_size")
        self.assertEqual(infer_field_family("Üzemanyag", "1:25 keverék"), "fuel_mix_ratio")
        self.assertEqual(infer_field_family("Üresjárati zajszint (hangnyomás szint)", "103.5 dB(A)"), "noise_lpa_db")
        self.assertEqual(infer_field_family("Vágás damilfejjel", "480 mm"), "cutting_width_line_mm")
        self.assertEqual(infer_field_family("Vágás bozótvágóval", "250 mm"), "cutting_width_blade_mm")
        self.assertEqual(infer_field_family("Súly (kg)", "9.6"), "weight_single_kg")

    def test_is_technical_field_filters_marketing_noise(self) -> None:
        self.assertFalse(is_technical_field("Felhasználási terület", "kerti munkákra"))
        self.assertFalse(is_technical_field("Csomagolás", "610x340x325"))
        self.assertFalse(is_technical_field("Megnevezés", "HYD-1107LA Dekopírfűrész"))
        self.assertFalse(is_technical_field("Model No", "HYD-2213", source_type="pdf"))
        self.assertFalse(is_technical_field("230V /", "50Hz", source_type="pdf"))
        self.assertFalse(is_technical_field("Hyundai HYD-1107LA Lézeres dekopírfűrész", "1050W", source_type="web"))
        self.assertTrue(is_technical_field("Teljesítmény", "2500 W"))

    def test_doc_fields_are_ignored(self) -> None:
        self.assertTrue(should_ignore_non_parameter_field("Certificate No", "CERT-123"))
        self.assertTrue(should_ignore_non_parameter_field("CE kiadás dátuma", "2026-03-01"))
        self.assertTrue(should_ignore_non_parameter_field("Gyártó", "Teszt Kft."))
        self.assertFalse(should_ignore_non_parameter_field("Teljesítmény", "2500 W"))
        self.assertIsNone(canonical_param_family("Declaration of Conformity", "Budapest"))


if __name__ == "__main__":
    unittest.main()
