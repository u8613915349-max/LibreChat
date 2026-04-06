from __future__ import annotations

import unittest

from services.param_compare_v2.comparison.status_engine import compare_bucket
from services.param_compare_v2.types.evidence import EvidenceBucket, NormalizedClaim, SourceCoverage


class StatusEngineTestCase(unittest.TestCase):
    def _claim(
        self,
        *,
        source: str,
        family: str,
        label: str,
        raw_value: str,
        normalized_value: str | None,
        numeric_value: float | None,
        unit: str | None,
        confidence: float,
        structured_value: dict | None = None,
        review_needed: bool = False,
    ) -> NormalizedClaim:
        return NormalizedClaim(
            source=source,
            product_id="2213",
            raw_label=label,
            raw_value=raw_value,
            canonical_family=family,
            normalized_value=normalized_value,
            numeric_value=numeric_value,
            unit=unit,
            confidence=confidence,
            structured_value=structured_value,
            review_needed=review_needed,
        )

    def _bucket(
        self,
        *,
        family: str,
        selected_by_source: dict[str, NormalizedClaim | None],
        coverage_by_source: dict[str, SourceCoverage] | None = None,
    ) -> EvidenceBucket:
        selected = {source: claim for source, claim in selected_by_source.items() if claim is not None}
        claims = list(selected.values())
        if coverage_by_source is None:
            coverage_by_source = {}
            for source in ("excel", "web", "pdf"):
                claim = selected_by_source.get(source)
                if claim is None:
                    coverage_by_source[source] = SourceCoverage(source=source, has_evidence=False, quality="none", score=0.0)
                else:
                    coverage_by_source[source] = SourceCoverage(source=source, has_evidence=True, quality="strong", score=claim.confidence)

        return EvidenceBucket(
            product_id="2213",
            canonical_family=family,
            claims=claims,
            claims_by_source={source: [claim] for source, claim in selected.items()},
            selected_claim_by_source=selected,
            coverage_by_source=coverage_by_source,
        )

    def test_voltage_freq_structured_compare_matches(self) -> None:
        family = "voltage_freq"
        structured = {"voltage_v": 230.0, "frequency_hz": 50.0}
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(
                    source="excel",
                    family=family,
                    label="Feszültség",
                    raw_value="230V / 50Hz",
                    normalized_value="230V / 50Hz",
                    numeric_value=None,
                    unit="v_hz",
                    confidence=0.91,
                    structured_value=structured,
                ),
                "web": self._claim(
                    source="web",
                    family=family,
                    label="Voltage",
                    raw_value="230 V~ / 50 Hz",
                    normalized_value="230 V~ / 50 Hz",
                    numeric_value=None,
                    unit="v_hz",
                    confidence=0.88,
                    structured_value=structured,
                ),
                "pdf": self._claim(
                    source="pdf",
                    family=family,
                    label="Motor",
                    raw_value="230V~50Hz",
                    normalized_value="230V~50Hz",
                    numeric_value=None,
                    unit="v_hz",
                    confidence=0.86,
                    structured_value=structured,
                ),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_baseplate_angle_rule_detects_bidirectional_difference(self) -> None:
        family = "baseplate_angle"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(
                    source="excel",
                    family=family,
                    label="Alaplap eldöntés",
                    raw_value="0-45°",
                    normalized_value='{"bidirectional":false,"max_deg":45.0,"min_deg":0.0}',
                    numeric_value=45.0,
                    unit="deg",
                    confidence=0.9,
                    structured_value={"min_deg": 0.0, "max_deg": 45.0, "bidirectional": False},
                ),
                "web": self._claim(
                    source="web",
                    family=family,
                    label="Vágási szög",
                    raw_value="2x0-45°",
                    normalized_value='{"bidirectional":true,"max_deg":45.0,"min_deg":0.0}',
                    numeric_value=45.0,
                    unit="deg",
                    confidence=0.87,
                    structured_value={"min_deg": 0.0, "max_deg": 45.0, "bidirectional": True},
                ),
                "pdf": self._claim(
                    source="pdf",
                    family=family,
                    label="Alaplap",
                    raw_value="2X0-45º",
                    normalized_value='{"bidirectional":true,"max_deg":45.0,"min_deg":0.0}',
                    numeric_value=45.0,
                    unit="deg",
                    confidence=0.86,
                    structured_value={"min_deg": 0.0, "max_deg": 45.0, "bidirectional": True},
                ),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "ELTERES")

    def test_pendulum_structured_compare_not_raw_string(self) -> None:
        family = "pendulum_orbital_setting"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(
                    source="excel",
                    family=family,
                    label="Előtolás",
                    raw_value="0+3 fokozatú előtolás",
                    normalized_value="0+3 fokozatú előtolás",
                    numeric_value=3.0,
                    unit="level",
                    confidence=0.9,
                    structured_value={"mode": "range", "levels": 3},
                ),
                "web": self._claim(
                    source="web",
                    family=family,
                    label="Orbital",
                    raw_value="I-III fokozatú előtolás",
                    normalized_value="I-III fokozatú előtolás",
                    numeric_value=3.0,
                    unit="level",
                    confidence=0.88,
                    structured_value={"mode": "range", "levels": 3},
                ),
                "pdf": self._claim(
                    source="pdf",
                    family=family,
                    label="Előtolás",
                    raw_value="I-III fokozatú előtolás",
                    normalized_value="I-III fokozatú előtolás",
                    numeric_value=3.0,
                    unit="level",
                    confidence=0.84,
                    structured_value={"mode": "range", "levels": 3},
                ),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_ip_rating_canonical_compare(self) -> None:
        family = "ip_rating"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(source="excel", family=family, label="IP", raw_value="IPX4", normalized_value="IPX4", numeric_value=None, unit=None, confidence=0.9),
                "web": self._claim(source="web", family=family, label="IP", raw_value="IP X4", normalized_value="IP X4", numeric_value=None, unit=None, confidence=0.86),
                "pdf": self._claim(source="pdf", family=family, label="IP", raw_value="IP-X4", normalized_value="IP-X4", numeric_value=None, unit=None, confidence=0.84),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_blade_clamp_semantic_compare(self) -> None:
        family = "blade_clamp_system"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(
                    source="excel",
                    family=family,
                    label="Fűrészlap rögzítés",
                    raw_value="Gyorskioldós",
                    normalized_value="gyorskioldos",
                    numeric_value=None,
                    unit=None,
                    confidence=0.9,
                    structured_value={"features": ["gyorskioldos"]},
                ),
                "web": self._claim(
                    source="web",
                    family=family,
                    label="Rögzítés",
                    raw_value="Gyorskioldású fűrészlap rögzítés",
                    normalized_value="gyorskioldos",
                    numeric_value=None,
                    unit=None,
                    confidence=0.88,
                    structured_value={"features": ["gyorskioldos"]},
                ),
                "pdf": self._claim(
                    source="pdf",
                    family=family,
                    label="Tokmány",
                    raw_value="Önzáró fűrészlap tokmány",
                    normalized_value="onzaro+tokmany",
                    numeric_value=None,
                    unit=None,
                    confidence=0.85,
                    structured_value={"features": ["onzaro", "tokmany"]},
                ),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_shredding_mode_inflected_wording_does_not_become_review(self) -> None:
        family = "shredding_mode"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(
                    source="excel",
                    family=family,
                    label="Aprítás módja",
                    raw_value="forgókéses",
                    normalized_value="forgokeses",
                    numeric_value=None,
                    unit=None,
                    confidence=0.9,
                    structured_value={"mode": "forgokeses"},
                ),
                "web": self._claim(
                    source="web",
                    family=family,
                    label="Aprítás módja",
                    raw_value="forgókéssel",
                    normalized_value="forgokessel",
                    numeric_value=None,
                    unit=None,
                    confidence=0.88,
                    structured_value={"mode": "forgokeses"},
                ),
                "pdf": self._claim(
                    source="pdf",
                    family=family,
                    label="Aprítási mód",
                    raw_value="forgókéssel",
                    normalized_value="forgokessel",
                    numeric_value=None,
                    unit=None,
                    confidence=0.86,
                    structured_value={"mode": "forgokeses"},
                ),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_numeric_family_equal_with_format_difference(self) -> None:
        family = "weight_net_kg"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(source="excel", family=family, label="Súly", raw_value="19,2 kg", normalized_value="19.2", numeric_value=19.2, unit="kg", confidence=0.9),
                "web": self._claim(source="web", family=family, label="Weight", raw_value="19.20kg", normalized_value="19.2", numeric_value=19.2, unit="kg", confidence=0.88),
                "pdf": self._claim(source="pdf", family=family, label="Súly", raw_value="19.200 kg", normalized_value="19.2", numeric_value=19.2, unit="kg", confidence=0.86),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_uncertain_coverage_stays_review(self) -> None:
        family = "collection_capacity_l"
        excel = self._claim(source="excel", family=family, label="Gyűjtőtartály", raw_value="60 L", normalized_value="60", numeric_value=60.0, unit="l", confidence=0.9)
        web = self._claim(source="web", family=family, label="Capacity", raw_value="60l", normalized_value="60", numeric_value=60.0, unit="l", confidence=0.87)
        bucket = self._bucket(
            family=family,
            selected_by_source={"excel": excel, "web": web, "pdf": None},
            coverage_by_source={
                "excel": SourceCoverage(source="excel", has_evidence=True, quality="strong", score=0.9),
                "web": SourceCoverage(source="web", has_evidence=True, quality="strong", score=0.87),
                "pdf": SourceCoverage(source="pdf", has_evidence=False, quality="weak", score=0.35, review_needed=True, note="nincs_eleg_eros_primary"),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "REVIEW")

    def test_real_missing_source_gets_missing_status(self) -> None:
        family = "power_w"
        excel = self._claim(source="excel", family=family, label="Teljesítmény", raw_value="2500 W", normalized_value="2500", numeric_value=2500.0, unit="w", confidence=0.9)
        web = self._claim(source="web", family=family, label="Power", raw_value="2500W", normalized_value="2500", numeric_value=2500.0, unit="w", confidence=0.88)
        bucket = self._bucket(
            family=family,
            selected_by_source={"excel": excel, "web": web, "pdf": None},
            coverage_by_source={
                "excel": SourceCoverage(source="excel", has_evidence=True, quality="strong", score=0.9),
                "web": SourceCoverage(source="web", has_evidence=True, quality="strong", score=0.88),
                "pdf": SourceCoverage(source="pdf", has_evidence=False, quality="none", score=0.0),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "HIANYZIK_A_PDF_BOL")

    def test_weak_selected_evidence_cannot_be_match(self) -> None:
        family = "power_w"
        excel = self._claim(source="excel", family=family, label="Teljesítmény", raw_value="2500 W", normalized_value="2500", numeric_value=2500.0, unit="w", confidence=0.9)
        web = self._claim(source="web", family=family, label="Power", raw_value="2500W", normalized_value="2500", numeric_value=2500.0, unit="w", confidence=0.52)
        pdf = self._claim(source="pdf", family=family, label="Power", raw_value="2500W", normalized_value="2500", numeric_value=2500.0, unit="w", confidence=0.9)
        bucket = self._bucket(
            family=family,
            selected_by_source={"excel": excel, "web": web, "pdf": pdf},
            coverage_by_source={
                "excel": SourceCoverage(source="excel", has_evidence=True, quality="strong", score=0.9),
                "web": SourceCoverage(source="web", has_evidence=True, quality="weak", score=0.52, review_needed=True, note="gyenge_selected"),
                "pdf": SourceCoverage(source="pdf", has_evidence=True, quality="strong", score=0.9),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "REVIEW")
        self.assertNotEqual(row.status, "EGYEZIK")

    def test_collection_capacity_with_strong_conflict_is_elteres_not_review(self) -> None:
        family = "collection_capacity_l"
        excel = self._claim(source="excel", family=family, label="Gyűjtőtartály", raw_value="60 L", normalized_value="60", numeric_value=60.0, unit="l", confidence=0.9)
        web = self._claim(source="web", family=family, label="Gyűjtődoboz", raw_value="55", normalized_value="55", numeric_value=55.0, unit="l", confidence=0.88)
        pdf = self._claim(source="pdf", family=family, label="Gyűjtő zsák", raw_value="55 Liter", normalized_value="55", numeric_value=55.0, unit="l", confidence=0.86)
        bucket = self._bucket(family=family, selected_by_source={"excel": excel, "web": web, "pdf": pdf})

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "ELTERES")

    def test_max_branch_diameter_can_form_missing_status_when_excel_absent(self) -> None:
        family = "max_branch_diameter_mm"
        web = self._claim(source="web", family=family, label="Maximális ág átmérő", raw_value="45 mm", normalized_value="45", numeric_value=45.0, unit="mm", confidence=0.88)
        pdf = self._claim(source="pdf", family=family, label="Max befogadó átmérő", raw_value="45 mm", normalized_value="45", numeric_value=45.0, unit="mm", confidence=0.86)
        bucket = self._bucket(
            family=family,
            selected_by_source={"excel": None, "web": web, "pdf": pdf},
            coverage_by_source={
                "excel": SourceCoverage(source="excel", has_evidence=False, quality="none", score=0.0),
                "web": SourceCoverage(source="web", has_evidence=True, quality="strong", score=0.88),
                "pdf": SourceCoverage(source="pdf", has_evidence=True, quality="strong", score=0.86),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "HIANYZIK_AZ_EXCELBOL")

    def test_protection_class_canonical_compare(self) -> None:
        family = "protection_class"
        bucket = self._bucket(
            family=family,
            selected_by_source={
                "excel": self._claim(source="excel", family=family, label="Védettségi osztály", raw_value="I. osztály", normalized_value="CLASS_I", numeric_value=None, unit=None, confidence=0.9),
                "web": self._claim(source="web", family=family, label="Protection class", raw_value="I", normalized_value="CLASS_I", numeric_value=None, unit=None, confidence=0.86),
                "pdf": self._claim(source="pdf", family=family, label="Védettségi osztály", raw_value="I (földelt hálózathoz)", normalized_value="CLASS_I", numeric_value=None, unit=None, confidence=0.84),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_packaging_mm_format_variants_with_missing_excel_get_missing_status(self) -> None:
        family = "packaging_mm"
        web = self._claim(
            source="web",
            family=family,
            label="Csomagolás (mm)",
            raw_value="610X340X325",
            normalized_value="610x340x325",
            numeric_value=610.0,
            unit="mm3",
            confidence=0.88,
            structured_value={"dimensions_mm": [610.0, 340.0, 325.0]},
        )
        pdf = self._claim(
            source="pdf",
            family=family,
            label="Dobozméret",
            raw_value="610x340x325 mm",
            normalized_value="610x340x325",
            numeric_value=610.0,
            unit="mm3",
            confidence=0.86,
            structured_value={"dimensions_mm": [610.0, 340.0, 325.0]},
        )
        bucket = self._bucket(
            family=family,
            selected_by_source={"excel": None, "web": web, "pdf": pdf},
            coverage_by_source={
                "excel": SourceCoverage(source="excel", has_evidence=False, quality="none", score=0.0),
                "web": SourceCoverage(source="web", has_evidence=True, quality="strong", score=0.88),
                "pdf": SourceCoverage(source="pdf", has_evidence=True, quality="strong", score=0.86),
            },
        )

        row = compare_bucket(bucket)
        self.assertEqual(row.status, "HIANYZIK_AZ_EXCELBOL")


if __name__ == "__main__":
    unittest.main()
