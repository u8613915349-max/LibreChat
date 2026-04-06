from __future__ import annotations

import unittest

import fitz

from services.param_compare.extractors.pdf_text_extractor import (
    _extract_inferred_pairs_from_value_line,
    _extract_pairs_from_neighbor_lines,
    _select_page_indexes,
    extract_pdf_text_fields,
    select_pdf_page_indexes,
)


class PdfTextExtractorTestCase(unittest.TestCase):
    def _make_pdf(self) -> bytes:
        doc = fitz.open()
        page = doc.new_page()

        declaration_block = "\n".join(
            [
                "Megfeleloségi nyilatkozat",
                "Model No: HYD-1850",
                "Certificate No: CERT-12345",
                "Forgalmazo: Teszt Kft.",
            ]
        )
        technical_block = "\n".join(
            [
                "Muszaki adatok",
                "Feszultseg 230V / 50Hz",
                "Fordulatszam 0-2800 ford/perc",
                "Teljesitmeny felvetel 800 W",
                "Gepsuly 2 kg",
            ]
        )

        page.insert_textbox(fitz.Rect(40, 40, 560, 180), declaration_block, fontsize=10)
        page.insert_textbox(fitz.Rect(40, 220, 560, 420), technical_block, fontsize=10)

        return doc.tobytes()

    def _make_pdf_with_late_spec_table(self) -> bytes:
        doc = fitz.open()
        intro_pages = [
            "Biztonsági utasítások\nMindig viseljen védőszemüveget.\nFigyelmeztetés.",
            "Összeszerelés\nKövesse a szerelési lépéseket.",
            "Használat\nA gépet csak száraz környezetben használja.",
            "Marketing oldal\nKiemelkedő teljesítmény és egyszerű kezelés.",
            "Alkatrészlista\n1. csavar\n2. anya\n3. távtartó",
        ]
        for text in intro_pages:
            page = doc.new_page()
            page.insert_textbox(fitz.Rect(40, 40, 560, 760), text, fontsize=10)

        late_spec_page = doc.new_page()
        late_spec_block = "\n".join(
            [
                "Dobozméret",
                "610x340x325 mm",
                "Motor",
                "230 V / 50 Hz",
                "Teljesítmény",
                "2500 W",
                "Súly",
                "8.9 kg",
            ]
        )
        late_spec_page.insert_textbox(fitz.Rect(40, 40, 560, 760), late_spec_block, fontsize=10)

        closing_page = doc.new_page()
        closing_page.insert_textbox(fitz.Rect(40, 40, 560, 760), "Megfelelőségi nyilatkozat\nCertificate No: 12345", fontsize=10)
        return doc.tobytes()

    def test_extracts_technical_block_and_ignores_declaration_noise(self) -> None:
        pdf_bytes = self._make_pdf()
        fields = extract_pdf_text_fields(pdf_bytes, max_pages=2)
        names = {f.normalized_name for f in fields}

        self.assertTrue(any("feszultseg" in name for name in names))
        self.assertTrue(any("fordulatszam" in name for name in names))
        self.assertTrue(any("teljesitmeny" in name for name in names))

        self.assertFalse(any("model no" in name for name in names))
        self.assertFalse(any("certificate no" in name for name in names))
        self.assertFalse(any("forgalmazo" in name for name in names))
        self.assertFalse(any(name.startswith("230v") for name in names))

    def test_extracts_neighbor_line_pairs_for_stacked_rows(self) -> None:
        lines = [
            "Vagasi kor atmeroje",
            "380 mm",
            "Vagoszal vastagsaga",
            "2 mm",
            "Max. fordulatszam",
            "7300 ford/perc",
        ]
        pairs = _extract_pairs_from_neighbor_lines(lines)
        self.assertEqual(
            pairs,
            [
                ("Vagasi kor atmeroje", "380 mm"),
                ("Vagoszal vastagsaga", "2 mm"),
                ("Max. fordulatszam", "7300 ford/perc"),
            ],
        )

    def test_select_page_indexes_spreads_across_document(self) -> None:
        indexes = _select_page_indexes(total_pages=32, max_pages=6)
        self.assertEqual(indexes[0], 0)
        self.assertEqual(indexes[-1], 31)
        self.assertEqual(len(indexes), 6)
        self.assertEqual(indexes[:3], [0, 1, 2])

    def test_select_pdf_page_indexes_prioritizes_late_technical_table(self) -> None:
        with fitz.open(stream=self._make_pdf_with_late_spec_table(), filetype="pdf") as doc:
            indexes = select_pdf_page_indexes(doc, max_pages=2)
        self.assertIn(5, indexes)

    def test_extracts_technical_fields_from_late_untitled_table(self) -> None:
        fields = extract_pdf_text_fields(self._make_pdf_with_late_spec_table(), max_pages=2)
        keys = {f.canonical_key for f in fields}
        self.assertIn("electrical_input", keys)
        self.assertIn("power_input_w", keys)

    def test_infers_power_and_rpm_from_value_only_line(self) -> None:
        pairs = _extract_inferred_pairs_from_value_line("1.5 kW 7000 ford/perc")
        self.assertEqual(
            pairs,
            [("Teljesítmény", "1.5 kW"), ("Fordulatszám", "7000 ford/perc")],
        )

    def test_neighbor_pairing_skips_digit_heavy_key_lines(self) -> None:
        lines = [
            "Tengely M10x1,25 (bal menet)",
            "L3",
            "Vagasi kor atmeroje",
            "380 mm",
        ]
        pairs = _extract_pairs_from_neighbor_lines(lines)
        self.assertEqual(pairs, [("Vagasi kor atmeroje", "380 mm")])


if __name__ == "__main__":
    unittest.main()
