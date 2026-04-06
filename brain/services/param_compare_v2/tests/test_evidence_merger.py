from __future__ import annotations

import unittest

from services.param_compare_v2.matching.evidence_merger import merge_evidence
from services.param_compare_v2.types.evidence import NormalizedClaim


class EvidenceMergerTestCase(unittest.TestCase):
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
        reason: str | None = None,
        extra: dict | None = None,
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
            reason=reason,
            extra=extra or {},
        )

    def test_stronger_claim_is_selected_per_source(self) -> None:
        family = "collection_capacity_l"
        weak = self._claim(
            source="pdf",
            family=family,
            label="Gyűjtő",
            raw_value="kapacitás",
            normalized_value=None,
            numeric_value=None,
            unit=None,
            confidence=0.9,
            review_needed=True,
        )
        strong = self._claim(
            source="pdf",
            family=family,
            label="Gyűjtőtartály",
            raw_value="60 L",
            normalized_value="60",
            numeric_value=60.0,
            unit="l",
            confidence=0.75,
        )

        buckets = merge_evidence([weak, strong], source_claim_counts={"excel": 12, "web": 9, "pdf": 30})
        bucket = buckets[0]
        selected = bucket.selected_claim_by_source.get("pdf")

        self.assertIsNotNone(selected)
        self.assertEqual(selected.raw_value, "60 L")
        self.assertEqual(bucket.coverage_by_source["pdf"].quality, "strong")

    def test_global_source_claim_count_does_not_fake_family_coverage(self) -> None:
        family = "collection_capacity_l"
        weak_pdf = self._claim(
            source="pdf",
            family=family,
            label="Specifikáció",
            raw_value="adat",
            normalized_value=None,
            numeric_value=None,
            unit=None,
            confidence=0.65,
            review_needed=True,
        )
        excel = self._claim(
            source="excel",
            family=family,
            label="Gyűjtőtartály",
            raw_value="50 L",
            normalized_value="50",
            numeric_value=50.0,
            unit="l",
            confidence=0.86,
        )

        buckets = merge_evidence([excel, weak_pdf], source_claim_counts={"excel": 8, "web": 41, "pdf": 57})
        bucket = buckets[0]
        pdf_coverage = bucket.coverage_by_source["pdf"]

        self.assertFalse(pdf_coverage.has_evidence)
        self.assertNotEqual(pdf_coverage.quality, "strong")
        self.assertTrue(pdf_coverage.review_needed)

    def test_structured_value_wins_in_structured_family(self) -> None:
        family = "voltage_freq"
        raw_text = self._claim(
            source="web",
            family=family,
            label="Motor",
            raw_value="230",
            normalized_value="230",
            numeric_value=230.0,
            unit="v",
            confidence=0.9,
            structured_value=None,
        )
        structured = self._claim(
            source="web",
            family=family,
            label="Feszültség / Frekvencia",
            raw_value="230V / 50Hz",
            normalized_value='{"frequency_hz":50.0,"voltage_v":230.0}',
            numeric_value=None,
            unit="v_hz",
            confidence=0.82,
            structured_value={"frequency_hz": 50.0, "voltage_v": 230.0},
        )

        bucket = merge_evidence([raw_text, structured])[0]
        selected = bucket.selected_claim_by_source["web"]

        self.assertEqual(selected.raw_value, "230V / 50Hz")
        self.assertIsNotNone(selected.structured_value)

    def test_weak_claim_does_not_fill_primary_slot(self) -> None:
        family = "power_w"
        weak = self._claim(
            source="web",
            family=family,
            label="Műszaki adat",
            raw_value="n/a",
            normalized_value=None,
            numeric_value=None,
            unit=None,
            confidence=0.4,
            review_needed=True,
            reason="missing_canonical_family",
        )

        bucket = merge_evidence([weak])[0]
        self.assertNotIn("web", bucket.selected_claim_by_source)
        self.assertFalse(bucket.coverage_by_source["web"].has_evidence)
        self.assertTrue(bucket.coverage_by_source["web"].review_needed)

    def test_duplicate_claims_are_deduplicated(self) -> None:
        family = "weight_net_kg"
        first = self._claim(
            source="excel",
            family=family,
            label="Súly",
            raw_value="19,2 kg",
            normalized_value="19.2",
            numeric_value=19.2,
            unit="kg",
            confidence=0.81,
        )
        duplicate = self._claim(
            source="excel",
            family=family,
            label="Gépsúly",
            raw_value="19,2 kg",
            normalized_value="19.2",
            numeric_value=19.2,
            unit="kg",
            confidence=0.75,
        )

        bucket = merge_evidence([first, duplicate])[0]
        self.assertEqual(len(bucket.claims_by_source["excel"]), 1)
        self.assertTrue(any(note.startswith("dedup_drop:excel") for note in bucket.merge_notes))

    def test_competing_good_claims_mark_source_for_review(self) -> None:
        family = "power_w"
        a = self._claim(
            source="web",
            family=family,
            label="Power",
            raw_value="2000 W",
            normalized_value="2000",
            numeric_value=2000.0,
            unit="w",
            confidence=0.9,
        )
        b = self._claim(
            source="web",
            family=family,
            label="Teljesítmény",
            raw_value="2500 W",
            normalized_value="2500",
            numeric_value=2500.0,
            unit="w",
            confidence=0.89,
        )

        bucket = merge_evidence([a, b])[0]
        self.assertTrue(bucket.coverage_by_source["web"].review_needed)
        self.assertIn("versengo_claim_ellentmondas", bucket.selection_reason_by_source["web"])

    def test_explicit_battery_count_wins_over_split_battery_inference(self) -> None:
        explicit = self._claim(
            source="web",
            family="battery_count",
            label="Akkumulátorok száma",
            raw_value="1",
            normalized_value="1",
            numeric_value=1.0,
            unit="db",
            confidence=0.95,
            structured_value={"count": 1.0},
        )
        inferred = self._claim(
            source="web",
            family="battery_count",
            label="Akkumulátorok száma",
            raw_value="2",
            normalized_value="2",
            numeric_value=2.0,
            unit="db",
            confidence=0.95,
            structured_value={"count": 2.0},
            extra={"split_from": "Akkumulátor"},
        )

        bucket = merge_evidence([explicit, inferred])[0]

        self.assertEqual(bucket.selected_claim_by_source["web"].raw_value, "1")
        self.assertTrue(any(note.startswith("explicit_battery_count_preferred") for note in bucket.merge_notes))

    def test_irrelevant_weak_claim_cannot_become_primary(self) -> None:
        family = "blade_clamp_system"
        relevant = self._claim(
            source="pdf",
            family=family,
            label="Fűrészlap rögzítés",
            raw_value="Gyorskioldós",
            normalized_value="gyorskioldos",
            numeric_value=None,
            unit=None,
            confidence=0.79,
            structured_value={"features": ["gyorskioldos"]},
        )
        irrelevant = self._claim(
            source="pdf",
            family=family,
            label="Szín",
            raw_value="Piros",
            normalized_value="piros",
            numeric_value=None,
            unit=None,
            confidence=0.91,
            review_needed=True,
            reason="weak_family_assignment",
        )

        bucket = merge_evidence([relevant, irrelevant])[0]
        self.assertEqual(bucket.selected_claim_by_source["pdf"].normalized_value, "gyorskioldos")


if __name__ == "__main__":
    unittest.main()
