from __future__ import annotations

import unittest

from services.param_compare_v2.comparison.status_engine import compare_bucket
from services.param_compare_v2.matching.evidence_merger import merge_evidence
from services.param_compare_v2.normalization.value_normalizer import normalize_claim
from services.param_compare_v2.splitters.pdf_block_splitter import split_pdf_parameter_block
from services.param_compare_v2.types.evidence import NormalizedClaim


class RegressionsTestCase(unittest.TestCase):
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
        review_needed: bool = False,
        structured_value: dict | None = None,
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
            review_needed=review_needed,
            structured_value=structured_value,
        )

    def test_missing_pdf_is_not_marked_from_weak_pdf_candidate(self) -> None:
        family = "collection_capacity_l"
        excel = self._claim(
            source="excel",
            family=family,
            label="Gyűjtőtartály",
            raw_value="60 L",
            normalized_value="60",
            numeric_value=60.0,
            unit="l",
            confidence=0.88,
        )
        web = self._claim(
            source="web",
            family=family,
            label="Collector capacity",
            raw_value="60l",
            normalized_value="60",
            numeric_value=60.0,
            unit="l",
            confidence=0.84,
        )
        weak_pdf = self._claim(
            source="pdf",
            family=family,
            label="Fontos",
            raw_value="adat",
            normalized_value=None,
            numeric_value=None,
            unit=None,
            confidence=0.72,
            review_needed=True,
        )

        bucket = merge_evidence(
            [excel, web, weak_pdf],
            source_claim_counts={"excel": 12, "web": 13, "pdf": 44},
        )[0]
        row = compare_bucket(bucket)

        self.assertEqual(row.status, "REVIEW")
        self.assertIn("Bizonytalan family coverage", row.note or "")

    def test_status_is_built_from_selected_evidence_after_merge(self) -> None:
        family = "power_w"
        excel = self._claim(
            source="excel",
            family=family,
            label="Teljesítmény",
            raw_value="2500 W",
            normalized_value="2500",
            numeric_value=2500.0,
            unit="w",
            confidence=0.9,
        )
        web_primary = self._claim(
            source="web",
            family=family,
            label="Power",
            raw_value="2500W",
            normalized_value="2500",
            numeric_value=2500.0,
            unit="w",
            confidence=0.82,
        )
        web_secondary = self._claim(
            source="web",
            family=family,
            label="Power fallback",
            raw_value="2800W",
            normalized_value="2800",
            numeric_value=2800.0,
            unit="w",
            confidence=0.69,
            review_needed=True,
        )

        bucket = merge_evidence([excel, web_primary, web_secondary])[0]
        row = compare_bucket(bucket)

        self.assertEqual(row.status, "HIANYZIK_A_PDF_BOL")

    def test_voltage_freq_structured_variants_do_not_become_false_mismatch(self) -> None:
        family = "voltage_freq"
        excel = self._claim(
            source="excel",
            family=family,
            label="Feszültség",
            raw_value="230V / 50Hz",
            normalized_value="230V / 50Hz",
            numeric_value=None,
            unit="v_hz",
            confidence=0.9,
            structured_value={"voltage_v": 230.0, "frequency_hz": 50.0},
        )
        web = self._claim(
            source="web",
            family=family,
            label="Voltage",
            raw_value="230 V~ / 50 Hz",
            normalized_value="230 V~ / 50 Hz",
            numeric_value=None,
            unit="v_hz",
            confidence=0.88,
            structured_value={"voltage_v": 230.0, "frequency_hz": 50.0},
        )
        pdf = self._claim(
            source="pdf",
            family=family,
            label="Motor",
            raw_value="230V~50Hz",
            normalized_value="230V~50Hz",
            numeric_value=None,
            unit="v_hz",
            confidence=0.86,
            structured_value={"voltage_v": 230.0, "frequency_hz": 50.0},
        )

        bucket = merge_evidence([excel, web, pdf])[0]
        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_baseplate_angle_bidirectional_difference_does_not_become_false_match(self) -> None:
        family = "baseplate_angle"
        excel = self._claim(
            source="excel",
            family=family,
            label="Alaplap eldöntés",
            raw_value="0-45°",
            normalized_value='{"bidirectional":false,"max_deg":45.0,"min_deg":0.0}',
            numeric_value=45.0,
            unit="deg",
            confidence=0.9,
            structured_value={"min_deg": 0.0, "max_deg": 45.0, "bidirectional": False},
        )
        web = self._claim(
            source="web",
            family=family,
            label="Vágási szög",
            raw_value="2x0-45°",
            normalized_value='{"bidirectional":true,"max_deg":45.0,"min_deg":0.0}',
            numeric_value=45.0,
            unit="deg",
            confidence=0.87,
            structured_value={"min_deg": 0.0, "max_deg": 45.0, "bidirectional": True},
        )
        pdf = self._claim(
            source="pdf",
            family=family,
            label="Alaplap",
            raw_value="2X0-45º",
            normalized_value='{"bidirectional":true,"max_deg":45.0,"min_deg":0.0}',
            numeric_value=45.0,
            unit="deg",
            confidence=0.86,
            structured_value={"min_deg": 0.0, "max_deg": 45.0, "bidirectional": True},
        )

        bucket = merge_evidence([excel, web, pdf])[0]
        row = compare_bucket(bucket)
        self.assertEqual(row.status, "ELTERES")

    def test_ip_and_protection_class_remain_separate_families(self) -> None:
        ip_claim = self._claim(
            source="pdf",
            family="ip_rating",
            label="Biztonsági besorolás",
            raw_value="IP X4",
            normalized_value="IPX4",
            numeric_value=None,
            unit=None,
            confidence=0.9,
        )
        class_claim = self._claim(
            source="pdf",
            family="protection_class",
            label="Védettségi osztály",
            raw_value="I (földelt hálózathoz)",
            normalized_value="CLASS_I",
            numeric_value=None,
            unit=None,
            confidence=0.9,
        )

        buckets = merge_evidence([ip_claim, class_claim])
        families = {bucket.canonical_family for bucket in buckets}
        self.assertEqual(families, {"ip_rating", "protection_class"})

    def test_single_source_protection_class_becomes_missing_not_review(self) -> None:
        class_claim = self._claim(
            source="pdf",
            family="protection_class",
            label="Védettségi osztály",
            raw_value="I (földelt hálózathoz)",
            normalized_value="CLASS_I",
            numeric_value=None,
            unit=None,
            confidence=0.8,
            structured_value={"protection_class": "I"},
        )

        bucket = merge_evidence([class_claim])[0]
        row = compare_bucket(bucket)

        self.assertEqual(row.canonical_family, "protection_class")
        self.assertEqual(row.status, "HIANYZIK_AZ_EXCELBOL_ES_WEBROL")

    def test_noise_lwa_is_not_false_missing_when_pdf_claim_exists(self) -> None:
        family = "noise_lwa_dba"
        excel = self._claim(source="excel", family=family, label="LWA", raw_value="94 dB(A)", normalized_value="94", numeric_value=94.0, unit="dba", confidence=0.9)
        web = self._claim(source="web", family=family, label="Lwa", raw_value="94 dB(A)", normalized_value="94", numeric_value=94.0, unit="dba", confidence=0.88)
        pdf = self._claim(source="pdf", family=family, label="Hangteljesítmény LWA", raw_value="94 dB(A)", normalized_value="94", numeric_value=94.0, unit="dba", confidence=0.86)

        bucket = merge_evidence([excel, web, pdf])[0]
        row = compare_bucket(bucket)
        self.assertEqual(row.status, "EGYEZIK")

    def test_family_union_keeps_single_source_technical_family(self) -> None:
        claim = self._claim(
            source="web",
            family="max_branch_diameter_mm",
            label="Maximális ág átmérő",
            raw_value="45 mm",
            normalized_value="45",
            numeric_value=45.0,
            unit="mm",
            confidence=0.88,
        )

        buckets = merge_evidence([claim])
        self.assertEqual(len(buckets), 1)
        row = compare_bucket(buckets[0])
        self.assertEqual(row.canonical_family, "max_branch_diameter_mm")

    def test_noise_lwa_pdf_like_chain_does_not_result_in_false_missing_pdf(self) -> None:
        pdf_raw_claims = split_pdf_parameter_block("2213", ["Hangteljesítmény LWA 94 dB(A)"], page=1)
        self.assertEqual(len(pdf_raw_claims), 1)
        pdf_normalized = normalize_claim(pdf_raw_claims[0])

        excel = self._claim(
            source="excel",
            family="noise_lwa_dba",
            label="LWA",
            raw_value="94 dB(A)",
            normalized_value="94",
            numeric_value=94.0,
            unit="dba",
            confidence=0.9,
        )
        web = self._claim(
            source="web",
            family="noise_lwa_dba",
            label="Lwa",
            raw_value="94 dB(A)",
            normalized_value="94",
            numeric_value=94.0,
            unit="dba",
            confidence=0.88,
        )

        bucket = merge_evidence([excel, web, pdf_normalized])[0]
        row = compare_bucket(bucket)
        self.assertEqual(pdf_normalized.canonical_family, "noise_lwa_dba")
        self.assertEqual(row.status, "EGYEZIK")

    def test_weight_families_do_not_disappear_from_family_union(self) -> None:
        net_claim = self._claim(
            source="excel",
            family="weight_net_kg",
            label="Súly nettó",
            raw_value="19,2 kg",
            normalized_value="19.2",
            numeric_value=19.2,
            unit="kg",
            confidence=0.9,
        )
        gross_claim = self._claim(
            source="pdf",
            family="weight_gross_kg",
            label="Súly bruttó",
            raw_value="21,0 kg",
            normalized_value="21",
            numeric_value=21.0,
            unit="kg",
            confidence=0.88,
        )

        buckets = merge_evidence([net_claim, gross_claim])
        families = {bucket.canonical_family for bucket in buckets}
        self.assertIn("weight_net_kg", families)
        self.assertIn("weight_gross_kg", families)


if __name__ == "__main__":
    unittest.main()
