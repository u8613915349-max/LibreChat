from __future__ import annotations

import unittest

import fitz

from services.param_compare_v2.extractors.pdf_extractor import _is_technical_candidate_block, extract_pdf_claims
from services.param_compare_v2.normalization.label_normalizer import normalize_text


def _make_pdf(pages: list[list[str]]) -> bytes:
    document = fitz.open()
    for lines in pages:
        page = document.new_page()
        y = 72
        for line in lines:
            page.insert_text((72, y), line, fontsize=11)
            y += 16
    payload = document.tobytes()
    document.close()
    return payload


class PdfExtractorTestCase(unittest.TestCase):
    def test_prose_block_is_not_technical_candidate(self) -> None:
        lines = [
            "A gép kapacitásának megfelelő átmérőjű ágak",
            "a fa fajtájától és állapotától függően",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_gfci_block_is_not_technical_candidate(self) -> None:
        lines = [
            "GFCI protected outlet required",
            "For safety reasons always use protective equipment",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_manual_warning_block_is_not_technical_candidate(self) -> None:
        lines = [
            "Használati útmutató FONTOS!",
            "A készüléket csak rendeltetésszerűen használja.",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_short_technical_block_is_technical_candidate(self) -> None:
        lines = [
            "Névleges teljesítmény",
            "2500 W",
        ]
        self.assertTrue(_is_technical_candidate_block(lines))

    def test_fogasmelyseg_block_is_technical_candidate(self) -> None:
        lines = [
            "Fogásmélység",
            "Előtolás: I-III fokozat",
            "Fa: 55 mm",
            "Fém: 6 mm",
        ]
        self.assertTrue(_is_technical_candidate_block(lines))

    def test_parts_list_block_is_not_technical_candidate(self) -> None:
        lines = [
            "1",
            "Adagoló torok",
            "17",
            "Kerék",
        ]
        self.assertFalse(_is_technical_candidate_block(lines))

    def test_later_page_technical_data_is_extracted(self) -> None:
        pdf_bytes = _make_pdf(
            [
                ["Használati útmutató", "Általános biztonsági tudnivalók"],
                ["Fontos", "Mindig viseljen védőfelszerelést."],
                ["Maximális ág vastagság", "44 mm"],
            ]
        )

        claims = extract_pdf_claims("sku-1", pdf_bytes)
        pairs = {(claim.raw_label, claim.raw_value, claim.page) for claim in claims}

        self.assertIn(("Maximális ág vastagság", "44 mm", 3), pairs)

    def test_battery_spec_and_charger_frequency_blocks_are_extracted(self) -> None:
        pdf_bytes = _make_pdf(
            [
                ["Használati útmutató", "Általános biztonsági tudnivalók"],
                ["Akkumulátor", "16V / 1500 mAh Li-ion"],
                ["Töltő hálózati frekvencia", "50/60 Hz"],
            ]
        )

        claims = extract_pdf_claims("sku-1", pdf_bytes)
        pairs = {(normalize_text(claim.raw_label), claim.raw_value, claim.page) for claim in claims}

        self.assertIn(("akkumulator", "16V / 1500 mAh Li-ion", 2), pairs)
        self.assertTrue(
            any(
                label.startswith("tolt")
                and "halozati frekvencia" in label
                and value == "50/60 Hz"
                and page == 3
                for label, value, page in pairs
            )
        )

    def test_motor_torque_stage_and_combined_charger_blocks_are_extracted(self) -> None:
        pdf_bytes = _make_pdf(
            [
                ["Motor", "Szénkefés"],
                ["Nyomaték", "16+1 (a fúrás)"],
                ["Töltő feszültség, frekvencia", "230V / 50/60 Hz"],
            ]
        )

        claims = extract_pdf_claims("sku-1", pdf_bytes)
        pairs = {(normalize_text(claim.raw_label), claim.raw_value, claim.page) for claim in claims}

        self.assertIn(("motor", "Szénkefés", 1), pairs)
        self.assertIn(("nyomatek", "16+1 (a fúrás)", 2), pairs)
        self.assertTrue(
            any(
                label.startswith("tolt")
                and "feszultseg frekvencia" in label
                and value == "230V / 50/60 Hz"
                and page == 3
                for label, value, page in pairs
            )
        )

    def test_max_chuck_capacity_block_is_extracted(self) -> None:
        pdf_bytes = _make_pdf(
            [
                [
                    "Forgatónyomaték:",
                    "42 Nm",
                    "Befogható legnagyobb Ø:",
                    "10 mm",
                    "Üresjárati fordulatszám:",
                    "0-400/0-1400 ford./perc",
                ],
            ]
        )

        claims = extract_pdf_claims("sku-1", pdf_bytes)
        pairs = {(normalize_text(claim.raw_label), claim.raw_value, claim.page) for claim in claims}

        self.assertIn(("befoghato legnagyobb", "10 mm", 1), pairs)

    def test_heading_free_technical_block_with_measurements_is_extracted(self) -> None:
        pdf_bytes = _make_pdf(
            [
                ["Kezelőszervek", "Leírás"],
                ["Gyűjtőzsák", "55 Liter", "Súly", "17 kg"],
            ]
        )

        claims = extract_pdf_claims("sku-1", pdf_bytes)
        pairs = {(normalize_text(claim.raw_label), claim.raw_value) for claim in claims}

        self.assertTrue(any(value == "55 Liter" and "zsak" in label for label, value in pairs))
        self.assertIn(("suly", "17 kg"), pairs)

    def test_text_poor_pdf_is_reported_explicitly(self) -> None:
        pdf_bytes = _make_pdf([[]])
        diagnostics: dict[str, object] = {}

        claims = extract_pdf_claims("sku-1", pdf_bytes, diagnostics=diagnostics)

        self.assertEqual(claims, [])
        self.assertTrue(diagnostics.get("text_poor"))
        self.assertIn("szövegrétege", str(diagnostics.get("reason")))


if __name__ == "__main__":
    unittest.main()
