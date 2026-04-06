from __future__ import annotations

import unittest
from unittest.mock import patch

from services.param_compare.models import FieldRecord
from services.param_compare.pdf_fetcher import PDFFetcher


def _field(source: str, name: str, value: str, key: str) -> FieldRecord:
    return FieldRecord(
        source_type=source,
        source_label=source.upper(),
        raw_name=name,
        raw_value=value,
        normalized_name=name.lower(),
        normalized_value=value.lower(),
        canonical_key=key,
        family=key,
        unit=None,
        value_type="text",
        confidence=0.8,
    )


class PDFFetcherTestCase(unittest.TestCase):
    @patch("services.param_compare.pdf_fetcher.extract_pdf_image_fields")
    @patch("services.param_compare.pdf_fetcher.extract_pdf_text_fields")
    @patch.object(PDFFetcher, "fetch_bytes")
    def test_merges_vision_when_text_has_few_unique_keys(self, mock_fetch_bytes, mock_text, mock_image) -> None:
        mock_fetch_bytes.return_value = b"%PDF-1.4"
        mock_text.return_value = [
            _field("pdf", "A", "1", "k1"),
            _field("pdf", "B", "2", "k1"),
            _field("pdf", "C", "3", "k2"),
            _field("pdf", "D", "4", "k2"),
            _field("pdf", "E", "5", "k3"),
            _field("pdf", "F", "6", "k3"),
            _field("pdf", "G", "7", "k4"),
            _field("pdf", "H", "8", "k4"),
        ]
        mock_image.return_value = [_field("pdf", "I", "9", "k5")]

        fetcher = PDFFetcher()
        fields, method = fetcher.extract_fields("http://example.com/test.pdf")

        self.assertEqual(method, "text+vision")
        keys = {f.canonical_key for f in fields}
        self.assertIn("k5", keys)

    @patch("services.param_compare.pdf_fetcher.extract_pdf_image_fields")
    @patch("services.param_compare.pdf_fetcher.extract_pdf_text_fields")
    @patch.object(PDFFetcher, "fetch_bytes")
    def test_keeps_text_only_when_unique_keys_are_enough(self, mock_fetch_bytes, mock_text, mock_image) -> None:
        mock_fetch_bytes.return_value = b"%PDF-1.4"
        mock_text.return_value = [
            _field("pdf", "A", "1", "k1"),
            _field("pdf", "B", "2", "k2"),
            _field("pdf", "C", "3", "k3"),
            _field("pdf", "D", "4", "k4"),
            _field("pdf", "E", "5", "k5"),
            _field("pdf", "F", "6", "k6"),
            _field("pdf", "G", "7", "k7"),
            _field("pdf", "H", "8", "k8"),
        ]
        mock_image.return_value = [_field("pdf", "I", "9", "k9")]

        fetcher = PDFFetcher()
        fields, method = fetcher.extract_fields("http://example.com/test.pdf")

        self.assertEqual(method, "text")
        self.assertEqual(len(fields), 8)
        self.assertEqual(mock_image.call_count, 0)


if __name__ == "__main__":
    unittest.main()
