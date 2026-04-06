from __future__ import annotations

import unittest

from services.param_compare.extractors.web_extractor import extract_web_fields


class WebExtractorTestCase(unittest.TestCase):
    def test_extracts_short_colon_lines_from_plain_text_fallback(self) -> None:
        html = """
        <html><body>
          <div>Menet (bal): M10x1.25</div>
          <div>Hengerűrtartalom: 52 cm3</div>
          <div>Ne helyezze a terméket a háztartási szemetesbe! Olvassa el a használati utasítást! Tartsa a terméket gyermekektől elzárva!</div>
        </body></html>
        """
        fields = extract_web_fields(html)
        names = {field.normalized_name for field in fields}
        values = {field.normalized_value for field in fields}

        self.assertTrue(any("menet" in name for name in names))
        self.assertTrue(any("hengerurtartalom" in name for name in names))
        self.assertIn("m10x1.25", values)
        self.assertIn("52cc", values)


if __name__ == "__main__":
    unittest.main()
